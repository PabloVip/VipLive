"""Voz limpia con Mel-Band RoFormer («Kim Vocal 2», de Kimberley Jensen; pesos con
licencia MIT desde la revisión fijada en models.KIM_REVISION).

En el banco de pruebas Multisong de MVSEP la voz pasa de 8,3 dB de SDR (htdemucs_ft) a
11,0, y el instrumental de 14,6 a 17,3: a capelas con muchos menos restos de
instrumentos. Demucs se sigue usando para la batería y el bajo (separation.py).

Se procesa en trozos de 8 s (los del entrenamiento) que se solapan 1 s con un fundido:
con el solape de 4 s de las herramientas habituales tarda el doble y la diferencia
queda a −27 dB (no se oye).
"""
from __future__ import annotations

import threading
from typing import Callable

import numpy as np

SR = 44100
CHUNK = 352800                 # 8 s
STEP = CHUNK - SR              # 1 s de solape
BATCH = 4

# configs/KimberleyJensen/config_vocals_mel_band_roformer_kj.yaml (ZFTurbo, MIT)
CONFIG = dict(
    dim=384, depth=6, stereo=True, num_stems=1, time_transformer_depth=1,
    freq_transformer_depth=1, num_bands=60, dim_head=64, heads=8, attn_dropout=0,
    ff_dropout=0, flash_attn=True, dim_freqs_in=1025, sample_rate=44100, stft_n_fft=2048,
    stft_hop_length=441, stft_win_length=2048, stft_normalized=False,
    mask_estimator_depth=2, multi_stft_resolution_loss_weight=1.0,
    multi_stft_resolutions_window_sizes=(4096, 2048, 1024, 512, 256),
    multi_stft_hop_size=147, multi_stft_normalized=False)

_model = None
_lock = threading.Lock()


def _load(device: str):
    global _model
    import torch
    from . import models as M
    from .mbr.mel_band_roformer import MelBandRoformer
    with _lock:
        if _model is None:
            path = M.kim_file().local()
            if path is None:
                raise RuntimeError("Falta el modelo de voz")
            m = MelBandRoformer(**CONFIG)
            sd = torch.load(str(path), map_location="cpu", weights_only=True)
            if isinstance(sd, dict) and "state_dict" in sd:
                sd = sd["state_dict"]
            m.load_state_dict(sd)
            _model = m.eval()
        return _model.to(device)


def window(n: int, fade: int) -> np.ndarray:
    """Plana con rampas de `fade` muestras a los lados (nunca 0: siempre se divide)."""
    w = np.ones(n, np.float32)
    r = np.linspace(0, 1, fade, dtype=np.float32)
    w[:fade], w[-fade:] = r, r[::-1]
    return w + 1e-3


def overlap_add(mix: np.ndarray, fn: Callable[[np.ndarray], np.ndarray],
                chunk: int = CHUNK, step: int = STEP, batch: int = BATCH,
                progress: Callable[[float], None] | None = None) -> np.ndarray:
    """Aplica fn (lote de trozos (b, 2, chunk) → (b, 2, chunk)) con solape y fundido, y
    devuelve el resultado con la longitud de mix."""
    n = mix.shape[1]
    pad = chunk - step
    x = np.pad(mix.astype(np.float32, copy=False), ((0, 0), (pad, pad + chunk)))
    win = window(chunk, max(1, min(pad, chunk // 2)))
    out = np.zeros_like(x)
    wsum = np.zeros(x.shape[1], np.float32)
    starts = list(range(0, x.shape[1] - chunk + 1, step))
    for i in range(0, len(starts), batch):
        ss = starts[i:i + batch]
        yb = fn(np.stack([x[:, s:s + chunk] for s in ss]))
        for s, y in zip(ss, yb):
            out[:, s:s + chunk] += y * win
            wsum[s:s + chunk] += win
        if progress:
            progress(min(1.0, (i + len(ss)) / len(starts)))
    return np.ascontiguousarray(out[:, pad:pad + n] / np.maximum(wsum[pad:pad + n], 1e-6))


def separate_vocals(mix: np.ndarray, progress: Callable[[float], None] | None = None,
                    devices: tuple[str, ...] | None = None) -> np.ndarray:
    """La voz de mix (2, n) float32. En la GPU del Mac (MPS) y, si falla, en la CPU."""
    import torch
    if devices is None:
        devices = (("mps",) if torch.backends.mps.is_available() else ()) + ("cpu",)
    err = None
    for dev in devices:
        try:
            m = _load(dev)

            def fn(xb):
                with torch.inference_mode():
                    y = m(torch.from_numpy(xb).to(dev)).float().cpu().numpy()
                return y[:, 0] if y.ndim == 4 else y
            return overlap_add(mix, fn, progress=progress)
        except Exception as e:          # p. ej. MPS sin memoria: se repite en la CPU
            err = e
    raise err

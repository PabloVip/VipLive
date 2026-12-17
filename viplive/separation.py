"""Separación en pistas (voz, batería, bajo, melodía), con caché en disco: la voz con el
modelo de voz (voice.py) si está, y Demucs para el resto."""

from __future__ import annotations

import hashlib
import os
import shutil
import time
from pathlib import Path
from typing import Callable

import numpy as np

from .audio import SR

STEMS = ("vocals", "drums", "bass", "other")
CACHE_DIR = Path.home() / "Library" / "Caches" / "VipLive"
CACHE_LIMIT_GB = 8.0
Progress = Callable[[str, float], None]


def file_key(path: str, model: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    h.update(model.encode())
    return h.hexdigest()[:20]


def cache_dir(path: str, model: str) -> Path:
    return CACHE_DIR / file_key(path, model)


def has_stems(cdir: Path) -> bool:
    return all((cdir / f"{s}.flac").exists() for s in STEMS)


def load_cached(cdir: Path) -> dict[str, np.ndarray] | None:
    """Las pistas guardadas en la caché, o None si alguna no se puede leer (a medio
    escribir, disco con errores…): entonces se borran para volver a separar."""
    import soundfile as sf
    try:
        out = {}
        for s in STEMS:
            data, _ = sf.read(cdir / f"{s}.flac", dtype="float32", always_2d=True)
            out[s] = np.ascontiguousarray(data.T)
        return out
    except Exception:
        for s in STEMS:
            (cdir / f"{s}.flac").unlink(missing_ok=True)
        return None


def _device() -> str:
    import torch
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


_models: dict = {}

# La voz sale del modelo de voz (voice.py) si está descargado; se apunta en voice.txt de
# la caché de la canción. Una canción separada antes solo con Demucs rehace la voz (y la
# melodía, que es lo que queda) la próxima vez: conserva su análisis y su rejilla.
VOICE_TAG = "kim-mbr-ac9b0614"


def vocals_ok(cdir: Path) -> bool:
    """La voz guardada ya es la del modelo de voz (o no hay modelo de voz que usar)."""
    try:
        return (cdir / "voice.txt").read_text().strip() == VOICE_TAG
    except OSError:
        return False


def voice_ready() -> bool:
    """Se puede separar la voz con el modelo de voz (pesos descargados y torch)."""
    try:
        from . import models as M
        import torch  # noqa: F401
        return M.kim_file().local() is not None
    except Exception:
        return False


def _write(cdir: Path, stems: dict[str, np.ndarray], names=STEMS) -> None:
    import soundfile as sf
    cdir.mkdir(parents=True, exist_ok=True)
    for s in names:
        # a un temporal y luego al nombre final: nunca queda una pista a medias con el
        # nombre que da la caché por buena
        tmp = cdir / f".{s}.{os.getpid()}.part.flac"
        try:
            sf.write(tmp, stems[s].T, SR, subtype="PCM_24")
            os.replace(tmp, cdir / f"{s}.flac")
        finally:
            tmp.unlink(missing_ok=True)


def _kim(audio: np.ndarray, progress: Progress, lo: float, hi: float) -> np.ndarray:
    from . import voice
    progress("Separando la voz…", lo)
    return voice.separate_vocals(
        audio, lambda f: progress("Separando la voz…", lo + (hi - lo) * min(f, 0.999)))


def _upgrade(cdir: Path, audio: np.ndarray, stems: dict[str, np.ndarray],
             progress: Progress) -> dict[str, np.ndarray]:
    """Pistas de Demucs guardadas antes: la voz pasa a ser la del modelo de voz y la
    melodía, lo que queda (así las cuatro siguen sumando la canción). Si algo falla, se
    quedan como estaban."""
    try:
        v = _kim(audio, progress, 0.0, 1.0)
    except Exception:
        import traceback
        traceback.print_exc()
        return stems
    out = dict(stems)
    out["vocals"] = v.astype(np.float32)
    out["other"] = np.ascontiguousarray(audio - v - stems["drums"] - stems["bass"],
                                        dtype=np.float32)
    _write(cdir, out, ("vocals", "other"))
    (cdir / "voice.txt").write_text(VOICE_TAG)
    return out


def separate(path: str, audio: np.ndarray, model_name: str = "htdemucs_ft",
             progress: Progress | None = None) -> dict[str, np.ndarray]:
    progress = progress or (lambda m, p: None)
    cdir = cache_dir(path, model_name)
    cached = load_cached(cdir) if has_stems(cdir) else None
    if cached is not None:
        if not vocals_ok(cdir) and voice_ready():
            cached = _upgrade(cdir, audio, cached, progress)
        progress("Pistas en caché", 1.0)
        (cdir / "last_used").touch()
        return cached

    vocals = None
    if voice_ready():
        try:
            vocals = _kim(audio, progress, 0.0, 0.6)
        except Exception:
            import traceback
            traceback.print_exc()
    if vocals is not None:
        # Demucs sobre el instrumental, solo con sus modelos de batería y bajo; la
        # melodía es lo que queda (las cuatro pistas suman la canción)
        inst = np.ascontiguousarray(audio - vocals, dtype=np.float32)
        d = _demucs(model_name, inst, progress, 0.6, 1.0, only=("drums", "bass"))
        stems = {"vocals": vocals.astype(np.float32), "drums": d["drums"], "bass": d["bass"],
                 "other": np.ascontiguousarray(inst - d["drums"] - d["bass"], dtype=np.float32)}
    else:
        stems = _demucs(model_name, audio, progress, 0.0, 1.0)
    _write(cdir, stems)
    if vocals is not None:
        (cdir / "voice.txt").write_text(VOICE_TAG)
    (cdir / "source.txt").write_text(str(path))
    (cdir / "last_used").touch()
    progress("Separación terminada", 1.0)
    clean_cache(keep=cdir, model=model_name)
    return stems


def _demucs(model_name: str, audio: np.ndarray, progress: Progress, lo: float, hi: float,
            only: tuple[str, ...] | None = None) -> dict[str, np.ndarray]:
    """Demucs sobre audio. `only`: solo los modelos de la «bolsa» de esas pistas (htdemucs_ft
    tiene uno por pista), y solo esas pistas son fiables en lo que devuelve."""
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    import torch
    from demucs import apply as dapply
    from demucs.pretrained import get_model

    progress("Cargando el modelo de separación…", lo)
    if model_name not in _models:
        from . import models as M
        # desde la caché local, sin red; si falta algo, Demucs lo descarga a su manera
        m = M.load_demucs(model_name) or get_model(model_name)
        m.eval()
        _models[model_name] = m
    model = _models[model_name]
    if only and getattr(model, "weights", None):
        from demucs.apply import BagOfModels
        idx = [model.sources.index(s) for s in only]
        keep = [k for k, w in enumerate(model.weights) if any(w[i] > 0 for i in idx)]
        if keep and len(keep) < len(model.models):
            # cada modelo vale para sus pistas; el resto de pistas, a partes iguales
            # (no se usan, pero así no se divide por cero)
            ws = [[w if (j in idx) else 1.0 for j, w in enumerate(model.weights[k])]
                  for k in keep]
            model = BagOfModels([model.models[k] for k in keep], ws)   # segmento: el de cada modelo
    n_models = len(getattr(model, "models", [model]))

    wav = torch.from_numpy(np.ascontiguousarray(audio, dtype=np.float32))
    ref = wav.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    wav = (wav - mean) / std

    state = {"model": 0}

    class _Tqdm:  # Demucs informa del avance con tqdm: lo usamos para la barra
        def __init__(self, iterable, **kw):
            self.items = list(iterable)

        def __iter__(self):
            n = len(self.items)
            for i, it in enumerate(self.items):
                frac = (state["model"] + i / max(n, 1)) / n_models
                progress("Separando batería, bajo y melodía…" if only else
                         "Separando voz, batería, bajo y melodía…",
                         lo + (hi - lo) * min(frac, 0.999))
                yield it
            state["model"] += 1

    real = dapply.tqdm
    dapply.tqdm = type("M", (), {"tqdm": _Tqdm})
    try:
        out = None
        for dev in dict.fromkeys([_device(), "cpu"]):
            try:
                state["model"] = 0
                with torch.no_grad():
                    out = dapply.apply_model(model, wav[None], device=dev, shifts=1, split=True,
                                             overlap=0.25, progress=True)[0]
                break
            except Exception:
                if dev == "cpu":
                    raise
                progress("Reintentando en CPU…", lo)
    finally:
        dapply.tqdm = real

    out = out * std + mean
    return {name: np.ascontiguousarray(out[i].cpu().numpy(), dtype=np.float32)
            for i, name in enumerate(model.sources)}


# Canciones de la lista abierta (lo rellena el controlador): su caché no se borra nunca,
# aunque lleven horas sin tocarse; si no, al abrirlas habría que volver a separarlas.
IN_USE: Callable[[], list[str]] = lambda: []
MODEL = "htdemucs_ft"


def _protected(model: str) -> set[str]:
    """Nombres de las carpetas de caché de las canciones en uso."""
    out = set()
    try:
        paths = list(IN_USE())
    except Exception:
        paths = []
    for p in paths:
        try:
            out.add(file_key(p, model))
        except OSError:
            pass
    return out


def clean_cache(keep: Path | None = None, limit_gb: float = CACHE_LIMIT_GB,
                model: str = MODEL) -> None:
    """Borra las canciones menos usadas cuando la caché pasa del límite (nunca una de
    la lista abierta)."""
    if not CACHE_DIR.is_dir():
        return
    in_use = None
    entries = []
    for d in CACHE_DIR.iterdir():
        if d.is_dir():
            size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
            lu = d / "last_used"
            entries.append((lu.stat().st_mtime if lu.exists() else d.stat().st_mtime, size, d))
    total = sum(e[1] for e in entries)
    for _, size, d in sorted(entries):
        if total <= limit_gb * 1e9:
            break
        if keep is not None and d == keep:
            continue
        if time.time() - (d / "last_used").stat().st_mtime < 3600 if (d / "last_used").exists() else False:
            continue
        if in_use is None:
            in_use = _protected(model)
        if d.name in in_use:
            continue
        shutil.rmtree(d, ignore_errors=True)
        total -= size


def cache_size_gb() -> float:
    if not CACHE_DIR.is_dir():
        return 0.0
    return sum(f.stat().st_size for f in CACHE_DIR.rglob("*") if f.is_file()) / 1e9

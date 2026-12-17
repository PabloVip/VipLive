"""Entrada y salida de audio: decodificar, exportar con etiquetas y carátula,
volumen (LUFS) y limitador de picos reales."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 44100
FORMATS = {".mp3": "MP3 320 kbps", ".wav": "WAV 24 bits", ".aiff": "AIFF 24 bits",
           ".flac": "FLAC"}


def _ffmpeg() -> str:
    """Ruta de ffmpeg. Las apps abiertas desde el Finder no heredan el PATH de la terminal,
    así que también se busca en las carpetas de Homebrew."""
    import shutil
    found = shutil.which("ffmpeg")
    if found:
        return found
    for d in ("/opt/homebrew/bin", "/usr/local/bin"):
        if os.path.exists(f"{d}/ffmpeg"):
            return f"{d}/ffmpeg"
    raise RuntimeError("No encuentro ffmpeg. Instálalo con: brew install ffmpeg")


def decode(path: str | os.PathLike) -> np.ndarray:
    """Cualquier formato que entienda ffmpeg → float32 (2, N) a 44,1 kHz."""
    cmd = [_ffmpeg(), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-f", "f32le",
           "-acodec", "pcm_f32le", "-ac", "2", "-ar", str(SR), "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    audio = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).T
    if audio.shape[1] < SR:
        raise ValueError("El archivo no tiene audio o dura menos de un segundo")
    return np.ascontiguousarray(audio)


# --------------------------------------------------------------------------- etiquetas

@dataclass
class Tags:
    title: str
    artist: str
    key: str | None = None       # tonalidad escrita en el archivo, si la hay
    bpm: str | None = None       # BPM escrito en el archivo (texto tal cual), si lo hay


def read_tags(path: str) -> Tags:
    stem = Path(path).stem
    title, artist, key, bpm = None, None, None, None
    try:
        import mutagen
        m = mutagen.File(path, easy=True)
        if m and m.tags:
            title = (m.tags.get("title") or [None])[0]
            artist = (m.tags.get("artist") or [None])[0]
        raw = mutagen.File(path)
        if raw and raw.tags:
            for k in ("TKEY", "----:com.apple.iTunes:initialkey", "initialkey", "INITIALKEY"):
                if k in raw.tags:
                    v = raw.tags[k]
                    v = v.text[0] if hasattr(v, "text") else (v[0] if isinstance(v, list) else v)
                    key = v.decode() if isinstance(v, bytes) else str(v)
                    break
            for k in ("TBPM", "tmpo", "----:com.apple.iTunes:BPM", "bpm", "BPM"):
                if k in raw.tags:
                    v = raw.tags[k]
                    v = v.text[0] if hasattr(v, "text") else (v[0] if isinstance(v, list) else v)
                    bpm = v.decode() if isinstance(v, bytes) else str(v)
                    break
    except Exception:
        pass
    if not title:
        # «Artista - Título» en el nombre del archivo
        parts = stem.split(" - ", 1)
        artist, title = (parts[0], parts[1]) if len(parts) == 2 else (artist or "", stem)
    return Tags(title=title.strip(), artist=(artist or "").strip(), key=key, bpm=bpm)


def safe_name(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", s).strip()


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(1, 1000):
        p = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not p.exists():
            return p
    return path


# --------------------------------------------------------------------------- exportar

def encode(audio: np.ndarray, out_path: str | os.PathLike, source: str | None = None,
           title: str | None = None, bpm: float | None = None, key: str | None = None,
           artist: str | None = None) -> None:
    """Escribe (2, N) float32. El formato sale de la extensión. Conserva etiquetas y
    carátula del original (MP3 y FLAC)."""
    out_path = str(out_path)
    ext = Path(out_path).suffix.lower()
    codec = {".mp3": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3",
                      # sin cabecera Xing: todos los reproductores (y rekordbox) ven el
                      # mismo arranque, así los cues del XML caen exactos
                      "-write_xing", "0"],
             ".wav": ["-c:a", "pcm_s24le"],
             ".aiff": ["-c:a", "pcm_s24be", "-write_id3v2", "1"],
             ".flac": ["-c:a", "flac", "-sample_fmt", "s32"]}.get(ext)
    if codec is None:
        raise ValueError(f"Formato no soportado: {ext}")
    cmd = [_ffmpeg(), "-v", "error", "-nostdin", "-y",
           "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-"]
    if source:
        cmd += ["-i", str(source), "-map", "0:a", "-map_metadata", "1"]
        if ext in (".mp3", ".flac"):
            cmd += ["-map", "1:v?", "-c:v", "copy", "-disposition:v", "attached_pic"]
    else:
        cmd += ["-map", "0:a"]
    if title:
        cmd += ["-metadata", f"title={title}"]
    if artist:
        cmd += ["-metadata", f"artist={artist}"]
    if bpm:
        cmd += ["-metadata", f"TBPM={round(bpm)}"]
    if key:
        cmd += ["-metadata", f"TKEY={key}"]
    cmd += codec + [out_path]
    data = np.ascontiguousarray(np.clip(audio, -1, 1).T, dtype=np.float32).tobytes()
    r = subprocess.run(cmd, input=data, capture_output=True)
    if r.returncode != 0 and source:
        # carátula rara o metadatos que el formato no admite: reintenta sin ellos
        encode(audio, out_path, None, title, bpm, key, artist)
    elif r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="ignore")[-500:])


def measure_lag(rendered: np.ndarray, exported: str) -> float:
    """Segundos de retardo que añade el códec (el MP3 mete ~25 ms de silencio al
    principio). Se mide correlando el archivo exportado con el audio original."""
    if not exported.lower().endswith(".mp3"):
        return 0.0
    try:
        dec = decode(exported).mean(0)
        ref = rendered.mean(0)
        win, hop = 4 * SR, SR // 2
        if len(ref) < win + 8000:
            return 0.0
        e = [np.sum(ref[i:i + win] ** 2) for i in range(0, len(ref) - win, hop)]
        i0 = int(np.argmax(e)) * hop
        a = ref[i0:i0 + win]
        b = dec[i0:i0 + win + 6000]
        n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
        xc = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)
        lag = int(np.argmax(xc[:6000]))
        return lag / SR
    except Exception:
        return 0.0


# --------------------------------------------------------------------------- volumen

def lufs(audio: np.ndarray) -> float:
    import pyloudnorm as pyln
    return float(pyln.Meter(SR).integrated_loudness(audio.T.astype(np.float64)))


def normalize_lufs(audio: np.ndarray, target: float) -> np.ndarray:
    cur = lufs(audio)
    if not np.isfinite(cur):
        return audio
    gain = np.clip(target - cur, -12, 10)
    return audio * np.float32(10 ** (gain / 20))


TP_CHUNK = 1 << 17      # muestras por trozo al buscar el pico real (~3 s)
TP_HALO = 64            # muestras de más a cada lado: el filtro de ×4 abarca ~20


def _block_true_peaks(pad: np.ndarray, blk: int) -> np.ndarray:
    """Pico real (sobremuestreo ×4) de cada bloque de `blk` muestras de pad (2, nb·blk).
    Por trozos y en varios hilos (scipy suelta el GIL): da exactamente lo mismo que
    sobremuestrear la canción entera, pero sin los ~700 MB de golpe y en 1/4 del tiempo."""
    from concurrent.futures import ThreadPoolExecutor
    from scipy.signal import resample_poly
    n = pad.shape[1]
    nb = n // blk
    peaks = np.empty(nb, dtype=np.float32)
    step = TP_CHUNK - TP_CHUNK % blk

    def one(a: int):
        b = min(a + step, n)
        lo, hi = max(a - TP_HALO, 0), min(b + TP_HALO, n)
        y = resample_poly(pad[:, lo:hi], 4, 1, axis=1)[:, 4 * (a - lo):4 * (b - lo)]
        peaks[a // blk:b // blk] = np.abs(y).max(0).reshape(-1, blk * 4).max(1)

    starts = range(0, n, step)
    if len(starts) == 1:
        one(0)
    else:
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as ex:
            list(ex.map(one, starts))
    return peaks


def true_peak_limit(audio: np.ndarray, ceiling_db: float = -1.0) -> np.ndarray:
    """Limitador con anticipación sobre el pico real (sobremuestreo ×4), para que el
    MP3 no sature al decodificarse. Ataque ~1,5 ms, recuperación 80 ms."""
    from scipy.signal import resample_poly
    ceil = 10 ** (ceiling_db / 20)
    blk = 64
    n = audio.shape[1]
    nb = int(np.ceil(n / blk))
    pad = np.zeros((2, nb * blk), dtype=np.float32)
    pad[:, :n] = audio
    peaks = _block_true_peaks(pad, blk)
    if peaks.max() <= ceil:
        return audio
    g = np.minimum(1.0, ceil / np.maximum(peaks, 1e-9))
    g = np.minimum.reduce([g, np.roll(g, 1), np.roll(g, -1)])  # anticipación ±1 bloque
    rel = np.exp(-blk / (0.08 * SR))
    out_g = np.empty_like(g)
    cur = 1.0
    for i in range(nb):              # ~70 000 bloques en 3 min: rápido
        cur = g[i] if g[i] < cur else g[i] + (cur - g[i]) * rel
        out_g[i] = cur
    centers = (np.arange(nb) + 0.5) * blk
    gain = np.interp(np.arange(n), centers, out_g).astype(np.float32)
    return audio * gain

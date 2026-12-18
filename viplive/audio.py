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
        # «Artista - Título» en el nombre del archivo (sin el número de pista, la
        # tonalidad de delante ni lo que añaden las pools: «085 - », «4A - », «[None]»)
        from .filehints import clean_name
        stem = clean_name(stem)
        parts = stem.split(" - ", 1)
        artist, title = (parts[0], parts[1]) if len(parts) == 2 else (artist or "", stem)
    return Tags(title=title.strip(), artist=(artist or "").strip(), key=key, bpm=bpm)


# macOS admite nombres de hasta 255 bytes (UTF-8); se deja sitio para « (12)» de
# unique_path
NAME_BYTES = 240


def safe_name(s: str) -> str:
    """Nombre de archivo válido: sin «/:*?"<>|\\» ni caracteres de control, sin espacios
    ni puntos al principio (un «.» delante lo ocultaría en el Finder) ni al final."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", s)
    return s.strip().lstrip(".").strip().rstrip(".").strip()


def fit_name(base: str, tail: str, ext: str, limit: int = NAME_BYTES) -> str:
    """safe_name(base + tail) + ext sin pasar de limit bytes: si no cabe se acorta base
    (el nombre de la canción) y se conservan tail («(Live Mashup) [94] [4A]») y ext."""
    base, tail = safe_name(base), safe_name(" " + tail) if tail.strip() else ""
    room = limit - len(ext.encode()) - len((" " + tail if tail else "").encode())
    while base and len(base.encode()) > room:
        base = base[:-1]
    base = base.rstrip(" .-_,(") or "cancion"
    return (f"{base} {tail}" if tail else base) + ext


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(1, 1000):
        p = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not p.exists():
            return p
    return path


# --------------------------------------------------------------------------- exportar

class ExportError(RuntimeError):
    """Error al exportar con un mensaje para el DJ (en español, sin jerga)."""


class FolderError(ExportError):
    """La carpeta de destino no vale (no existe, sin permiso, disco desconectado): las
    demás canciones de la tanda fallarían igual."""


def _tilde(path: str) -> str:
    return str(path).replace(str(Path.home()), "~", 1)


def os_error_message(e: BaseException, where: str) -> str:
    """Mensaje claro para un fallo de disco al exportar en la carpeta where."""
    import errno
    w = _tilde(where)
    code = getattr(e, "errno", None)
    text = str(e).lower()
    if code == errno.ENOSPC or "no space left" in text:
        return f"No queda espacio en el disco de «{w}». Libera espacio o elige otra carpeta."
    if code == errno.EROFS or "read-only file system" in text:
        return f"La carpeta «{w}» es de solo lectura. Elige otra carpeta para exportar."
    if code in (errno.EACCES, errno.EPERM) or "permission denied" in text or \
            "operation not permitted" in text:
        return f"No hay permiso para escribir en «{w}». Elige otra carpeta para exportar."
    if code == errno.ENOENT or "no such file or directory" in text:
        return (f"La carpeta «{w}» no existe o no está disponible (¿está conectado el disco?)."
                " Elige otra carpeta para exportar.")
    if code == errno.ENAMETOOLONG or "name too long" in text:
        return f"El nombre del archivo es demasiado largo para «{w}»."
    return f"No se pudo guardar en «{w}»: {e}"


def ensure_dir(d: str | os.PathLike) -> None:
    """Crea la carpeta de destino o explica por qué no se puede. Una carpeta en un disco
    externo que no está conectado (/Volumes/…) no se crea: se avisa."""
    d = Path(d)
    if d.is_dir():
        if not os.access(d, os.W_OK):
            raise FolderError(os_error_message(PermissionError(13, "Permission denied"), str(d)))
        return
    parts = d.parts
    if len(parts) >= 3 and parts[1] == "Volumes" and not Path(*parts[:3]).is_dir():
        raise FolderError(f"El disco «{parts[2]}» no está conectado: no se puede exportar en "
                          f"«{_tilde(str(d))}». Conéctalo o elige otra carpeta.")
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise FolderError(os_error_message(e, str(d))) from e


# etiquetas del original que ya no valen para la versión: duración, datos de gapless y
# de volumen de iTunes, ReplayGain (el volumen cambia), BPM y tono escritos con otro
# nombre y datos de la grabación WAV/M4A original
STALE_TAGS = ("TLEN", "LENGTH", "iTunSMPB", "iTunNORM", "iTunPGAP",
              "REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK", "REPLAYGAIN_ALBUM_GAIN",
              "REPLAYGAIN_ALBUM_PEAK", "REPLAYGAIN_REFERENCE_LOUDNESS",
              "time_reference", "umid", "coding_history", "major_brand", "minor_version",
              "compatible_brands", "creation_time")
# Lo que ponen las DJ pools y no es de la versión: el comentario (su URL en el 35 % de la
# biblioteca del DJ, o la tonalidad y energía de Mixed In Key del original), el «Mix
# Name» de rekordbox (TIT3: «www.boxremixes.com») y cualquier etiqueta cuyo valor sea una
# URL (álbum, sello, «URL»…). rekordbox enseña el comentario: se deja vacío.
POOL_TAGS = ("comment", "TIT3", "description", "subtitle", "synopsis", "purl", "url",
             "www", "website")
_URL = re.compile(r"(?:https?://|www\.|\b[\w-]+\.(?:com|net|org|biz|es|info|io|me)\b)", re.I)


def _ffprobe() -> str | None:
    import shutil
    found = shutil.which("ffprobe")
    if found:
        return found
    try:
        cand = os.path.join(os.path.dirname(_ffmpeg()), "ffprobe")
    except RuntimeError:
        return None
    return cand if os.path.exists(cand) else None


def pool_tags(source: str) -> list[str]:
    """Las etiquetas del original que no deben pasar a la versión (ver POOL_TAGS): las
    de esa lista, las que llevan «comment» en el nombre («ID3v1 Comment») y las que
    son una URL, salvo el título y el artista (se escriben aparte)."""
    import json
    keys = list(POOL_TAGS)
    probe = _ffprobe()
    if not probe:
        return keys
    try:
        r = subprocess.run([probe, "-v", "error", "-show_entries", "format_tags:stream_tags",
                            "-of", "json", str(source)], capture_output=True, timeout=20)
        data = json.loads(r.stdout or b"{}")
    except Exception:
        return keys
    tags: dict[str, str] = dict(data.get("format", {}).get("tags", {}))
    for st in data.get("streams", []):
        tags.update(st.get("tags", {}))
    low = {k.lower() for k in keys}
    for k, v in tags.items():
        if k.lower() in low or k.lower() in ("title", "artist"):
            continue
        if "=" not in k and ("comment" in k.lower() or _URL.search(str(v))):
            keys.append(k)
            low.add(k.lower())
    return keys


def encode(audio: np.ndarray, out_path: str | os.PathLike, source: str | None = None,
           title: str | None = None, bpm: float | None = None, key: str | None = None,
           artist: str | None = None, drop: tuple[str, ...] = ()) -> None:
    """Escribe (2, N) float32. El formato sale de la extensión. Conserva etiquetas y
    carátula del original (MP3, AIFF y FLAC), sin las que ya no valen (STALE_TAGS ni
    las de drop).

    Se escribe a un archivo temporal en la misma carpeta y luego se cambia de nombre:
    si falla (disco lleno, se desconecta el USB…) no queda un archivo a medias y, al
    reemplazar, el anterior sigue entero."""
    out_path = str(out_path)
    ext = Path(out_path).suffix.lower()
    if ext not in (".mp3", ".wav", ".aiff", ".flac"):
        raise ValueError(f"Formato no soportado: {ext}")
    import uuid
    tmp = str(Path(out_path).with_name(f".viplive-{uuid.uuid4().hex[:8]}{ext}"))
    try:
        err = _encode_to(audio, tmp, ext, source, title, bpm, key, artist, drop)
        if err is not None and source:
            # carátula rara o metadatos que el formato no admite: reintenta sin ellos
            err = _encode_to(audio, tmp, ext, None, title, bpm, key, artist, drop)
        if err is not None:
            low = err.lower()
            if any(m in low for m in ("no space left", "permission denied", "read-only",
                                      "operation not permitted", "no such file")):
                raise ExportError(os_error_message(OSError(err), str(Path(out_path).parent)))
            raise RuntimeError(err[-500:])
        try:
            os.replace(tmp, out_path)
        except OSError as e:
            raise ExportError(os_error_message(e, str(Path(out_path).parent))) from e
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _encode_to(audio, out_path: str, ext: str, source, title, bpm, key, artist,
               drop=()) -> str | None:
    """Una pasada de ffmpeg. Devuelve None si fue bien o el error de ffmpeg."""
    codec = {".mp3": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3",
                      # sin cabecera Xing: todos los reproductores (y rekordbox) ven el
                      # mismo arranque, así los cues del XML caen exactos
                      "-write_xing", "0"],
             ".wav": ["-c:a", "pcm_s24le"],
             ".aiff": ["-c:a", "pcm_s24be", "-write_id3v2", "1"],
             ".flac": ["-c:a", "flac", "-sample_fmt", "s32"]}[ext]
    cmd = [_ffmpeg(), "-v", "error", "-nostdin", "-y",
           "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-"]
    if source:
        cmd += ["-i", str(source), "-map", "0:a", "-map_metadata", "1"]
        if ext in (".mp3", ".flac", ".aiff"):
            cmd += ["-map", "1:v?", "-c:v", "copy", "-disposition:v", "attached_pic"]
        for k in STALE_TAGS + tuple(pool_tags(source)) + tuple(drop):
            cmd += ["-metadata", f"{k}="]          # vacío = se quita
    else:
        cmd += ["-map", "0:a"]
    if title:
        cmd += ["-metadata", f"title={title}"]
    if artist:
        cmd += ["-metadata", f"artist={artist}"]
    # BPM y tono: en ID3 (MP3, AIFF) son TBPM y TKEY; en FLAC (Vorbis) BPM e INITIALKEY,
    # los nombres que leen rekordbox, Serato, Traktor y Mixed In Key. Las claves de
    # ffmpeg no distinguen mayúsculas: «BPM=» quita también un «bpm» del original.
    bpm_k, key_k, other = ("BPM", "INITIALKEY", ("TBPM", "TKEY", "KEY")) if ext == ".flac" \
        else ("TBPM", "TKEY", ("BPM", "INITIALKEY", "KEY"))
    if bpm:
        cmd += ["-metadata", f"{other[0]}=", "-metadata", f"{bpm_k}={round(bpm)}"]
    if key:
        cmd += ["-metadata", f"{other[1]}=", "-metadata", f"{other[2]}=",
                "-metadata", f"{key_k}={key}"]
    cmd += codec + ["-f", {".mp3": "mp3", ".wav": "wav", ".aiff": "aiff",
                           ".flac": "flac"}[ext], out_path]
    data = np.ascontiguousarray(np.clip(audio, -1, 1).T, dtype=np.float32).tobytes()
    try:
        r = subprocess.run(cmd, input=data, capture_output=True)
    except BrokenPipeError:
        return "ffmpeg se cerró antes de tiempo"
    if r.returncode != 0:
        return r.stderr.decode(errors="ignore") or f"ffmpeg terminó con código {r.returncode}"
    return None


# Retardo del MP3 sin cabecera Xing tal como lo decodifican ffmpeg y rekordbox: el de
# LAME (576 muestras) más el del decodificador (529). Medido igual en todas las
# versiones exportadas; se usa si no se puede medir (audio muy corto o silencioso).
MP3_LAG = (576 + 529) / SR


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
            return MP3_LAG
        e = [np.sum(ref[i:i + win] ** 2) for i in range(0, len(ref) - win, hop)]
        i0 = int(np.argmax(e)) * hop
        a = ref[i0:i0 + win]
        b = dec[i0:i0 + win + 6000]
        if not np.any(a):
            return MP3_LAG
        n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
        xc = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)
        lag = int(np.argmax(xc[:6000]))
        # un tono muy repetitivo puede dar el máximo un periodo más allá: si el retardo
        # conocido correla casi igual de bien, es ese
        k = int(round(MP3_LAG * SR))
        if lag != k and xc[k] >= 0.98 * xc[lag]:
            lag = k
        return lag / SR
    except Exception:
        return MP3_LAG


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


def _padded_peaks(audio: np.ndarray, blk: int = 64) -> np.ndarray:
    n = audio.shape[1]
    nb = int(np.ceil(n / blk))
    pad = np.zeros((2, nb * blk), dtype=np.float32)
    pad[:, :n] = audio
    return _block_true_peaks(pad, blk)


def true_peak(audio: np.ndarray) -> float:
    """Pico real (sobremuestreo ×4) de todo el audio, en amplitud lineal."""
    return float(_padded_peaks(audio).max()) if audio.shape[1] else 0.0


def true_peak_limit(audio: np.ndarray, ceiling_db: float = -1.0) -> np.ndarray:
    """Limitador con anticipación sobre el pico real (sobremuestreo ×4), para que el
    MP3 no sature al decodificarse. Ataque ~1,5 ms, recuperación 80 ms."""
    gain = true_peak_gain(audio, ceiling_db)
    return audio if gain is None else audio * gain


# Desde este volumen (el −8 de los packs) se compensa lo que baja el limitador. Los de
# antes (−9, −11, −14) siguen como siempre: normalizar y limitar.
LOUD_FROM = -8.5


def master(audio: np.ndarray, target: float | None = None, ceiling_db: float = -1.0,
           makeup: bool | None = None) -> np.ndarray:
    """Normaliza a target LUFS (si hay) y limita el pico real a ceiling_db. El limitador
    baja el volumen de lo que tiene picos (una versión llevada a −8 LUFS se quedaba en
    −9,4 tras el limitador): con target ≥ LOUD_FROM, si queda más de 0,2 dB por debajo,
    se sube lo que falta y se vuelve a limitar (como mucho tres veces y +4 dB en total).
    Los packs de las pools llegan a −8 a costa de picos por encima de 0 dB; aquí el techo
    sigue en −1 dBTP. makeup: compensar lo que baja el limitador también por debajo de
    LOUD_FROM (True) o nunca (False); None: según LOUD_FROM."""
    if target is None:
        return true_peak_limit(audio, ceiling_db)
    x = normalize_lufs(audio, target)
    out = true_peak_limit(x, ceiling_db)
    if not (target >= LOUD_FROM if makeup is None else makeup):
        return out
    extra = 0.0
    for _ in range(3):
        cur = lufs(out)
        short = target - cur
        if not np.isfinite(cur) or short <= 0.2 or extra >= 4.0:
            break
        extra = min(extra + short * 1.4, 4.0)
        out = true_peak_limit(x * np.float32(10 ** (extra / 20)), ceiling_db)
    return out


def true_peak_gain(audio: np.ndarray, ceiling_db: float = -1.0) -> np.ndarray | None:
    """La ganancia (una por muestra) del limitador de true_peak_limit, o None si no hace
    falta limitar. Sirve para aplicar el mismo limitador a varias pistas que suman una
    mezcla (las pistas separadas): así siguen sumando la mezcla limitada."""
    ceil = 10 ** (ceiling_db / 20)
    blk = 64
    n = audio.shape[1]
    nb = int(np.ceil(n / blk))
    peaks = _padded_peaks(audio, blk)
    if peaks.max() <= ceil:
        return None
    g = np.minimum(1.0, ceil / np.maximum(peaks, 1e-9))
    g = np.minimum.reduce([g, np.roll(g, 1), np.roll(g, -1)])  # anticipación ±1 bloque
    rel = np.exp(-blk / (0.08 * SR))
    out_g = np.empty_like(g)
    cur = 1.0
    for i in range(nb):              # ~70 000 bloques en 3 min: rápido
        cur = g[i] if g[i] < cur else g[i] + (cur - g[i]) * rel
        out_g[i] = cur
    centers = (np.arange(nb) + 0.5) * blk
    return np.interp(np.arange(n), centers, out_g).astype(np.float32)

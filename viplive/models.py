"""Modelos de IA que se descargan la primera vez (unos 1,35 GB en total).

Los bajamos nosotros, con avance en la interfaz, al mismo sitio donde los buscan las
librerías, para que luego los encuentren sin conectarse:

- Separación (Demucs htdemucs_ft): 4 × 84 MB (.safetensors) y un .yaml del repositorio
  adefossez/HTDemucs-ft de Hugging Face → caché de Hugging Face
  (~/.cache/huggingface/hub, o HF_HOME / HF_HUB_CACHE).
- Voz limpia (Mel-Band RoFormer «Kim Vocal 2», voice.py): 913 MB del repositorio
  KimberleyJSN/melbandroformer, fijado a la revisión en la que pasó a licencia MIT →
  caché de Hugging Face. Opcional: sin él la voz sale de Demucs, como antes.
- Pulsos y «1» del compás (beat_this, final0): 81 MB desde cloud.cp.jku.at →
  caché de torch hub (~/.cache/torch/hub/checkpoints/beat_this-final0.ckpt, o TORCH_HOME).
- Partes de la canción (All-In-One MLX, harmonix-fold0…7): 8 × 1,3 MB (.npz + .yaml)
  desde raw.githubusercontent.com → ~/.cache/all-in-one-mlx/weights (con su sha256).

La separación es imprescindible; si fallan los otros dos se sigue (el análisis usa sus
propios métodos), como ya pasaba antes."""

from __future__ import annotations

import hashlib
import os
import shutil
import ssl
import threading
import time
import traceback
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# Hugging Face: sin telemetría, sin barras en la consola (el avance va a la interfaz) y
# sin el aviso que manda el servidor («You are sending unauthenticated requests…»): los
# modelos son públicos y no hace falta cuenta. Tiene que estar antes de importar
# huggingface_hub, que lee estas variables al cargarse.
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")

ERROR_RED = "No se pudieron descargar los modelos: revisa la conexión a internet"
DOWNLOAD_PREFIX = "Descargando modelos"
Progress = Callable[[str, float], None]

DEMUCS_SIZE = 84_025_440          # cada uno de los 4 modelos de htdemucs_ft
BEAT_THIS_SIZE = 81_058_141
ALLIN1_SIZE = 1_263_400           # cada .npz de harmonix-foldN


class ModelDownloadError(RuntimeError):
    """Fallo al descargar un modelo imprescindible (el mensaje ya va en español)."""


def _fix_ssl_certs() -> None:
    """En la app empaquetada, Python busca los certificados donde estaban en el Mac en
    que se creó (p. ej. /opt/homebrew/etc/openssl@3): si ahí no hay nada, usamos los
    de certifi para que urllib (torch hub, All-In-One) pueda descargar por https."""
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return
    p = ssl.get_default_verify_paths()
    if (p.cafile and os.path.isfile(p.cafile)) or (p.capath and os.path.isdir(p.capath)
                                                    and os.listdir(p.capath)):
        return
    try:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    except Exception:
        pass


_fix_ssl_certs()


# --------------------------------------------------------------------------- archivos

@dataclass(frozen=True)
class ModelFile:
    label: str                 # para qué sirve («separación», «ritmo», «partes»)
    url: str                   # de dónde se descarga
    size: int                  # tamaño aproximado en bytes (para el porcentaje global)
    dest: Path | None = None   # dónde lo busca la librería (None = caché de Hugging Face)
    repo: str = ""             # Hugging Face: repositorio…
    filename: str = ""         # …y archivo
    sha256: str = ""
    required: bool = True
    revision: str | None = None    # Hugging Face: versión fija (None = la última)

    def local(self) -> Path | None:
        """El archivo ya descargado, o None si falta."""
        if self.repo:
            p = _hf_cached(self.repo, self.filename, self.revision)
            return Path(p) if p else None
        return self.dest if self.dest is not None and self.dest.is_file() else None

    def fetch(self, report: Callable[[int, int], None]) -> None:
        """Lo descarga llamando a report(bytes hechos, bytes totales) de vez en cuando."""
        if self.repo:
            _hf_download(self.repo, self.filename, report, self.revision)
        else:
            _fetch_url(self.url, self.dest, report, self.sha256)


HF_CACHE: str | None = None     # None = la caché normal de Hugging Face (las pruebas la cambian)


def _hf_cached(repo: str, filename: str, revision: str | None = None) -> str | None:
    from huggingface_hub import try_to_load_from_cache
    p = try_to_load_from_cache(repo, filename, cache_dir=HF_CACHE, revision=revision)
    return p if isinstance(p, str) and os.path.isfile(p) else None


def _hf_download(repo: str, filename: str, report: Callable[[int, int], None],
                 revision: str | None = None) -> None:
    from huggingface_hub import hf_hub_download
    hf_hub_download(repo, filename, cache_dir=HF_CACHE, revision=revision,
                    tqdm_class=_bar_class(report))


def _bar_class(report: Callable[[int, int], None]):
    """Clase «tqdm» que huggingface_hub usa para informar del avance (tanto la descarga
    normal como la de Xet): en vez de pintar en la consola, llama a report."""
    from tqdm import tqdm

    class _Bar(tqdm):
        def __init__(self, *a, **kw):
            kw.pop("name", None)
            kw["file"] = _Null()
            kw["disable"] = False
            super().__init__(*a, **kw)
            self.net = 0

        def _report(self):
            total = int(self.total or 0)
            done = max(int(self.n), self.net)
            report(min(done, total) if total else done, total)

        def update(self, n=1):
            r = super().update(n)
            self._report()
            return r

        # Xet cuenta aparte los bytes que llegan por la red, que avanzan de continuo,
        # mientras que los escritos en el disco llegan casi de golpe al final del archivo
        def update_transfer(self, n=1):
            self.net += n
            self._report()

        def set_transfer_postfix_str(self, *a, **kw):
            pass

    return _Bar


class _Null:
    def write(self, s):
        pass

    def flush(self):
        pass


def _ssl_context() -> ssl.SSLContext:
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return ssl.create_default_context()
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _fetch_url(url: str, dest: Path, report: Callable[[int, int], None], sha256: str = "",
               timeout: float = 60) -> None:
    """Descarga a un temporal junto al destino y lo mueve al terminar (y comprobar el
    sha256, si lo hay): nunca queda un archivo a medias donde lo busca la librería."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.part")
    req = urllib.request.Request(url, headers={"User-Agent": "VipLive"})
    try:
        h = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r, \
                open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while chunk := r.read(1 << 16):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                report(done, total)
        if total and done != total:
            raise OSError(f"descarga incompleta ({done} de {total} bytes)")
        if sha256 and h.hexdigest() != sha256:
            raise OSError(f"el archivo descargado no coincide (sha256 de {dest.name})")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------- qué hace falta

KIM_REPO = "KimberleyJSN/melbandroformer"
KIM_REVISION = "ac9b0614ab3cd7f77219e18ba494dfd93956c348"     # 22-4-2026: licencia MIT
KIM_SIZE = 913_106_900


def kim_file() -> ModelFile:
    """Los pesos del modelo de voz (voice.py). Opcional: sin ellos, la voz de Demucs."""
    return ModelFile("voz", f"https://huggingface.co/{KIM_REPO}/resolve/{KIM_REVISION}/"
                     "MelBandRoformer.ckpt", KIM_SIZE, repo=KIM_REPO,
                     filename="MelBandRoformer.ckpt", required=False, revision=KIM_REVISION)


def demucs_files(name: str) -> list[ModelFile]:
    """El .yaml y los pesos de Demucs, tal y como los pide demucs.hf.get_hf_model."""
    from demucs.hf import DEFAULT_NAMESPACE, hf_repo_name
    repo = f"{DEFAULT_NAMESPACE}/{hf_repo_name(name)}"
    base = f"https://huggingface.co/{repo}/resolve/main/"
    out = [ModelFile("separación", base + f"{name}.yaml", 200, repo=repo,
                     filename=f"{name}.yaml")]
    out += [ModelFile("separación", base + f"{sig}.safetensors", DEMUCS_SIZE, repo=repo,
                      filename=f"{sig}.safetensors") for sig in _demucs_sigs(name)]
    return out


def _demucs_sigs(name: str) -> list[str]:
    """Los modelos de la «bolsa»: del .yaml que trae Demucs (o del ya descargado)."""
    import yaml
    import demucs
    cands = [Path(demucs.__file__).parent / "remote" / f"{name}.yaml"]
    try:
        from demucs.hf import DEFAULT_NAMESPACE, hf_repo_name
        p = _hf_cached(f"{DEFAULT_NAMESPACE}/{hf_repo_name(name)}", f"{name}.yaml")
        if p:
            cands.insert(0, Path(p))
    except Exception:
        pass
    for c in cands:
        try:
            return list(yaml.safe_load(c.read_text())["models"])
        except Exception:
            continue
    return []


def torch_hub_dir() -> Path:
    import torch.hub
    return Path(torch.hub.get_dir())


def beat_this_files(checkpoint: str = "final0") -> list[ModelFile]:
    """Igual que beat_this.inference.load_checkpoint con un nombre corto."""
    from beat_this.inference import CHECKPOINT_URL
    dest = torch_hub_dir() / "checkpoints" / f"beat_this-{checkpoint}.ckpt"
    return [ModelFile("ritmo", f"{CHECKPOINT_URL}/{checkpoint}.ckpt", BEAT_THIS_SIZE, dest=dest,
                      required=False)]


def allin1_files(model: str = "harmonix-all") -> list[ModelFile]:
    """Igual que allin1_mlx.models.loaders_mlx._resolve_fallback_model."""
    from allin1_mlx.models import loaders_mlx as L
    out = []
    for sub in L.ENSEMBLE_MODELS.get(model, [model]):
        for fname, sha in L._FALLBACK_FILES[sub]:
            out.append(ModelFile("partes", f"{L._FALLBACK_BASE_URL}/{fname}",
                                 ALLIN1_SIZE if fname.endswith(".npz") else 2_000,
                                 dest=L._FALLBACK_CACHE_DIR / fname, sha256=sha,
                                 required=False))
    return out


def files(model: str, separation: bool = True, analysis: bool = True,
          voice: bool | None = None) -> list[ModelFile]:
    """Los archivos que hacen falta para separar (Demucs y la voz) y/o analizar
    (beat_this y All-In-One). Si una librería no está, se omite (el análisis ya sigue
    sin ella). `voice`: el modelo de voz (por defecto, si se separa)."""
    out: list[ModelFile] = []
    voice = separation if voice is None else voice
    groups = ([lambda: demucs_files(model)] if separation else []) + \
             ([lambda: [kim_file()]] if voice else []) + \
             ([beat_this_files, allin1_files] if analysis else [])
    for g in groups:
        try:
            out += g()
        except Exception:
            traceback.print_exc()
    return out


def missing(fs: list[ModelFile]) -> list[ModelFile]:
    return [f for f in fs if f.local() is None]


def total_mb(fs: list[ModelFile]) -> int:
    return max(1, round(sum(f.size for f in fs) / 1e6))


def progress_text(frac: float) -> str:
    return f"{DOWNLOAD_PREFIX} (1.ª vez) · {int(frac * 100)} %"


# --------------------------------------------------------------------------- descarga

_lock = threading.Lock()


def download(fs: list[ModelFile], progress: Progress | None = None,
             min_interval: float = 0.25) -> list[ModelFile]:
    """Descarga los archivos que falten con un porcentaje global. Si falla uno
    imprescindible lanza ModelDownloadError; los opcionales se saltan. Devuelve los que
    no se pudieron descargar."""
    progress = progress or (lambda m, f: None)
    with _lock:                       # otro hilo puede haberlos bajado mientras esperábamos
        todo = missing(fs)
        if not todo:
            return []
        _check_space(todo)
        total = sum(f.size for f in todo)
        state = {"base": 0, "pct": -1, "t": 0.0}

        def emit(frac: float, force: bool = False):
            pct = int(frac * 100)
            now = time.monotonic()
            if force or (pct != state["pct"] and now - state["t"] >= min_interval):
                state["pct"], state["t"] = pct, now
                progress(progress_text(frac), frac)

        emit(0.0, force=True)
        failed = []
        for f in todo:
            def report(done: int, tot: int, f=f):
                part = min(done / tot, 1.0) if tot else 0.0
                emit(min((state["base"] + part * f.size) / total, 0.999))
            try:
                f.fetch(report)
            except Exception as e:
                traceback.print_exc()
                if f.required:
                    raise ModelDownloadError(_explain(e)) from e
                failed.append(f)
            state["base"] += f.size
            emit(min(state["base"] / total, 0.999))
        emit(1.0, force=True)
        return failed


def _explain(e: Exception) -> str:
    if isinstance(e, OSError) and getattr(e, "errno", None) == 28:     # ENOSPC
        return "No se pudieron descargar los modelos: no queda espacio en el disco"
    return ERROR_RED


def _check_space(fs: list[ModelFile]) -> None:
    need = sum(f.size for f in fs) * 1.1 + 100e6
    where = next((f.dest for f in fs if f.dest is not None), None) or Path.home()
    while not where.exists() and where != where.parent:
        where = where.parent
    try:
        free = shutil.disk_usage(where).free
    except OSError:
        return
    if free < need:
        raise ModelDownloadError(f"No hay espacio para descargar los modelos: hacen falta "
                                 f"unos {need / 1e6:.0f} MB libres en el disco")


def ensure(model: str, separation: bool = True, analysis: bool = True,
           progress: Progress | None = None) -> list[ModelFile]:
    return download(files(model, separation, analysis), progress)


# --------------------------------------------------------------------------- cargar sin red

def load_demucs(name: str):
    """Carga Demucs desde la caché local, sin preguntar a Hugging Face (así no hay
    peticiones ni avisos en cada arranque y funciona sin conexión). None si falta algo."""
    try:
        import yaml
        from demucs.apply import BagOfModels
        from demucs.hf import load_safetensors_model
        fs = demucs_files(name)
        paths = [f.local() for f in fs]
        if not fs or any(p is None for p in paths) or len(fs) < 2:
            return None
        bag = yaml.safe_load(paths[0].read_text())
        by_name = {f.filename: p for f, p in zip(fs, paths)}
        models = [load_safetensors_model(by_name[f"{sig}.safetensors"]) for sig in bag["models"]]
        return BagOfModels(models, bag.get("weights"), bag.get("segment"))
    except Exception:
        traceback.print_exc()
        return None


def beat_this_checkpoint(checkpoint: str = "final0") -> str:
    """La ruta local del modelo de beat_this si ya está; si no, el nombre corto."""
    try:
        p = beat_this_files(checkpoint)[0].local()
        return str(p) if p else checkpoint
    except Exception:
        return checkpoint

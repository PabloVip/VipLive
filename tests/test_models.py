"""Pruebas de la descarga de modelos de la primera vez, sin red: qué falta, el porcentaje
que llega a la interfaz y los errores (sin internet, sin espacio)."""

import hashlib
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import models as M  # noqa: E402

PCT = M.DOWNLOAD_PREFIX + " (1.ª vez) · "


def hf_cache(root: Path, repo: str, files: dict[str, bytes], rev: str = "a" * 40) -> None:
    """Una caché de Hugging Face de juguete con la misma estructura que la real."""
    d = root / ("models--" + repo.replace("/", "--"))
    (d / "refs").mkdir(parents=True, exist_ok=True)
    (d / "refs" / "main").write_text(rev)
    snap = d / "snapshots" / rev
    snap.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (snap / name).write_bytes(data)


@pytest.fixture
def fake_hf(tmp_path, monkeypatch):
    cache = tmp_path / "hf"
    cache.mkdir()
    monkeypatch.setattr(M, "HF_CACHE", str(cache))
    return cache


def test_missing_mira_cache_hf_y_rutas(tmp_path, fake_hf):
    hf_cache(fake_hf, "org/Modelo", {"m.yaml": b"models: [x]"})
    a = M.ModelFile("separación", "u", 10, repo="org/Modelo", filename="m.yaml")
    b = M.ModelFile("separación", "u", 10, repo="org/Modelo", filename="x.safetensors")
    c = M.ModelFile("ritmo", "u", 10, dest=tmp_path / "torch" / "beat.ckpt", required=False)
    d = M.ModelFile("partes", "u", 10, dest=tmp_path / "a1" / "f0.npz", required=False)
    d.dest.parent.mkdir()
    d.dest.write_bytes(b"x")
    assert a.local() is not None and d.local() == d.dest
    assert M.missing([a, b, c, d]) == [b, c]


def test_archivos_de_las_librerias():
    """Los nombres y destinos son los que buscan Demucs, beat_this y All-In-One."""
    for mod in ("demucs", "beat_this", "allin1_mlx"):   # no están en el CI (Linux, sin MLX)
        pytest.importorskip(mod)
    fs = M.files("htdemucs_ft")
    sep = [f for f in fs if f.label == "separación"]
    assert sep[0].repo == "adefossez/HTDemucs-ft" and sep[0].filename == "htdemucs_ft.yaml"
    assert len(sep) == 5 and all(f.required for f in sep)
    bt = [f for f in fs if f.label == "ritmo"]
    assert bt[0].dest.name == "beat_this-final0.ckpt" and bt[0].dest.parent.name == "checkpoints"
    a1 = [f for f in fs if f.label == "partes"]
    assert len(a1) == 16 and all(len(f.sha256) == 64 for f in a1)
    assert 380 < M.total_mb([f for f in fs if f.label != "voz"]) < 480
    voz = [f for f in fs if f.label == "voz"]
    assert len(voz) == 1 and not voz[0].required and voz[0].revision == M.KIM_REVISION
    assert 1290 < M.total_mb(fs) < 1400
    assert M.files("htdemucs_ft", separation=False, analysis=False) == []


def fake_fetchers(monkeypatch, fail: set[str] = frozenset()):
    """Descargas falsas: avanzan en 4 trozos y crean el archivo."""
    def url(url, dest, report, sha256=""):
        if dest.name in fail:
            raise OSError("sin red")
        for i in range(1, 5):
            report(i * 25, 100)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"ok")

    def hf(repo, filename, report, revision=None):
        if filename in fail:
            raise OSError("sin red")
        for i in range(1, 5):
            report(i * 10, 40)
        hf_cache(Path(M.HF_CACHE), repo, {filename: b"ok"})

    monkeypatch.setattr(M, "_fetch_url", url)
    monkeypatch.setattr(M, "_hf_download", hf)


def test_descarga_con_porcentaje(tmp_path, fake_hf, monkeypatch):
    fake_fetchers(monkeypatch)
    fs = [M.ModelFile("separación", "u", 300, repo="org/M", filename="w.safetensors"),
          M.ModelFile("ritmo", "u", 100, dest=tmp_path / "b.ckpt", required=False)]
    msgs = []
    assert M.download(fs, lambda m, f: msgs.append((m, f)), min_interval=0) == []
    assert M.missing(fs) == []
    fr = [f for _, f in msgs]
    assert fr[0] == 0 and fr[-1] == 1 and fr == sorted(fr)
    assert all(m == f"{PCT}{int(f * 100)} %" for m, f in msgs)
    assert (f"{PCT}75 %", 0.75) in msgs            # el primero (300 de 400) entero
    # ya están: no se vuelve a descargar nada ni se avisa
    msgs.clear()
    assert M.download(fs, lambda m, f: msgs.append(m)) == [] and msgs == []


def test_sin_internet(tmp_path, fake_hf, monkeypatch):
    fake_fetchers(monkeypatch, fail={"w.safetensors", "b.ckpt"})
    opt = M.ModelFile("ritmo", "u", 100, dest=tmp_path / "b.ckpt", required=False)
    ok = M.ModelFile("partes", "u", 100, dest=tmp_path / "c.npz", required=False)
    # un opcional que falla se salta y se sigue con los demás
    assert M.download([opt, ok]) == [opt]
    assert ok.local() is not None
    req = M.ModelFile("separación", "u", 300, repo="org/M", filename="w.safetensors")
    with pytest.raises(M.ModelDownloadError) as e:
        M.download([req, opt])
    assert str(e.value) == M.ERROR_RED
    assert isinstance(e.value, RuntimeError)       # AnalyzeWorker muestra el texto tal cual


def test_sin_espacio(tmp_path, fake_hf, monkeypatch):
    fake_fetchers(monkeypatch)

    class Du:
        free = 10e6
    monkeypatch.setattr(M.shutil, "disk_usage", lambda p: Du)
    f = M.ModelFile("separación", "u", 300e6, repo="org/M", filename="w.safetensors")
    with pytest.raises(M.ModelDownloadError, match="espacio"):
        M.download([f])


def test_fetch_url_comprueba_y_no_deja_restos(tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(os.urandom(300_000))
    sha = hashlib.sha256(src.read_bytes()).hexdigest()
    dest = tmp_path / "cache" / "w.npz"
    seen = []
    M._fetch_url(src.as_uri(), dest, lambda d, t: seen.append((d, t)), sha)
    assert dest.read_bytes() == src.read_bytes()
    assert seen[-1] == (300_000, 300_000) and len(seen) > 2
    bad = tmp_path / "cache" / "x.npz"
    with pytest.raises(OSError):
        M._fetch_url(src.as_uri(), bad, lambda d, t: None, "0" * 64)
    assert not bad.exists() and sorted(p.name for p in dest.parent.iterdir()) == ["w.npz"]


def test_barra_hf_normal_y_xet():
    """La clase de avance que se pasa a huggingface_hub, usada como la usa él."""
    from huggingface_hub.utils._xet_progress_reporting import XetDownloadProgressReporter
    from huggingface_hub.utils.tqdm import _get_progress_bar_context

    seen = []
    cls = M._bar_class(lambda d, t: seen.append((d, t)))
    with _get_progress_bar_context(desc="w", log_level=30, total=1000, tqdm_class=cls) as bar:
        for n in (400, 600):          # así lo llama http_get con cada trozo
            bar.update(n)
            bar.update_transfer(n)
    assert seen[-1] == (1000, 1000) and (400, 1000) in seen
    assert [d for d, _ in seen] == sorted(d for d, _ in seen)

    class Rep:   # informe de grupo de Xet: bytes escritos y recibidos
        def __init__(self, done, net):
            self.total_bytes_completed, self.total_transfer_bytes_completed = done, net
            self.total_bytes, self.total_bytes_completion_rate = 2000, 1.0
            self.total_transfer_bytes_completion_rate = 1.0

    seen.clear()
    with XetDownloadProgressReporter(reconstruction_desc="w", total=2000, log_level=30,
                                     tqdm_class=cls) as rep:
        rep.update_progress(Rep(0, 700))       # llegan bytes por la red, aún sin escribir
        rep.update_progress(Rep(500, 1500))
        rep.update_progress(Rep(2000, 2100))
    assert seen[0] == (700, 2000) and seen[-1] == (2000, 2000)
    assert all(d <= 2000 for d, _ in seen)
    assert [d for d, _ in seen] == sorted(d for d, _ in seen)


def test_load_demucs_sin_modelos(fake_hf):
    assert M.load_demucs("htdemucs_ft") is None


def test_worker_avisa_una_vez(tmp_path, fake_hf, monkeypatch):
    pytest.importorskip("PySide6")
    from viplive import workers as W
    fake_fetchers(monkeypatch)
    f1 = M.ModelFile("ritmo", "u", 100, dest=tmp_path / "b.ckpt", required=False)
    asked = []

    def files(model, separation=True, analysis=True, voice=None):
        asked.append((separation, analysis))
        return [f1]
    monkeypatch.setattr(M, "files", files)
    monkeypatch.setattr(W.S, "cache_dir", lambda p, m: tmp_path / "song")
    w = W.AnalyzeWorker([], "htdemucs_ft")
    notes, msgs = [], []
    w.notice.connect(notes.append)
    w.get_models("x.mp3", lambda m, f: msgs.append(m))
    w.get_models("y.mp3", lambda m, f: msgs.append(m))
    assert asked == [(True, True), (True, True)]
    assert len(notes) == 1 and "MB" in notes[0]
    assert msgs[0] == f"{PCT}0 %" and msgs[-1] == f"{PCT}100 %"
    # canción ya separada y analizada: no pide modelos
    song = tmp_path / "song"
    song.mkdir()
    for s in ("vocals", "drums", "bass", "other"):
        (song / f"{s}.flac").write_bytes(b"")
    (song / "analysis.json").write_text("{}")
    w.get_models("z.mp3", lambda m, f: None)
    assert asked[-1] == (False, False)

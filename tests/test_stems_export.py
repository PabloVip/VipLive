"""Exportar las pistas separadas (voz, batería, bajo y melodía) de la canción entera:
suman la canción (misma ganancia y mismo limitador en las cuatro), llevan el tempo de
la versión, sus nombres van juntos en «<canción> (Stems)/» y cada una entra en el XML de
rekordbox con la rejilla."""

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import rekordbox as RB  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402

SR = AU.SR
FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FFMPEG, reason="hace falta ffmpeg")
CEIL = 10 ** (-1 / 20)


def _decode(path) -> np.ndarray:
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2",
                          "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).T


def _song(scale=1.0, offset=1.0):
    mix, st, beat, off = synth_song(bars=16, vocal_bars=(4, 12), drums_from=2, offset=offset)
    st = {k: (v * np.float32(scale)).astype(np.float32) for k, v in st.items()}
    return (sum(st.values()), st, beat, off)


@pytest.fixture(scope="module")
def quiet():
    """Sin picos que limitar: las pistas suman exactamente la canción × la ganancia."""
    return _song(0.3)


@pytest.fixture(scope="module")
def loud():
    """Con picos por encima de −1 dB: hace falta el limitador."""
    return _song(1.0)


def _tracks(xml) -> dict:
    root = ET.parse(xml).getroot()
    return {tr.get("Name"): tr for tr in root.find("COLLECTION").findall("TRACK")}


def test_names_folder_and_sum(quiet, tmp_path):
    t = make_track(quiet)
    target = AU.lufs(t.mix) - 3.0                      # bajar 3 dB: nada que limitar
    p = R.LiveParams(lufs=target)
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav")
    outs = X.export_stems(t, p, o)
    folder = tmp_path / "synth (Stems)"
    assert [q.name for q in outs] == [f"synth ({n}) [100].wav"
                                      for n in ("Vocals", "Drums", "Bass", "Melody")]
    assert all(q.parent == folder and q.exists() for q in outs)
    dec = [_decode(q) for q in outs]
    n = t.mix.shape[1]
    assert all(d.shape[1] == n for d in dec)
    # la misma ganancia en las cuatro: la que lleva la mezcla a p.lufs
    g = 10 ** (-3.0 / 20)
    assert abs(AU.lufs(sum(dec)) - target) < 0.05
    for d, k in zip(dec, X.STEMS):
        assert np.max(np.abs(d - g * t.stems[k])) < 1e-4
    assert np.max(np.abs(sum(dec) - g * t.mix)) < 2e-4
    # rekordbox: cuatro entradas con la rejilla (primer pulso ≥ 0 y su número en el compás)
    tr = _tracks(tmp_path / X.XML_NAME)
    assert set(tr) == {f"synth ({n})" for n in ("Vocals", "Drums", "Bass", "Melody")}
    first, beat_no = RB.first_beat(t.analysis.bar_times[0], t.analysis.grid.bpm)
    for v in tr.values():
        te = v.findall("TEMPO")
        assert len(te) == 1 and te[0].get("Bpm") == "100.00"
        assert float(te[0].get("Inizio")) == pytest.approx(first, abs=0.001)
        assert te[0].get("Battito") == str(beat_no) == "4"      # el «1» a 1 s: pulso 4
        assert not v.findall("POSITION_MARK")
        loc = unquote(v.get("Location")[len("file://localhost"):])
        assert Path(loc).parent == folder and Path(loc).exists()


def test_loud_song_same_limiter_in_all(loud, tmp_path):
    """Con picos: el limitador de la mezcla, el mismo en las cuatro; siguen sumando la
    mezcla limitada y ninguna pasa de −1 dB de pico real."""
    t = make_track(loud)
    xs, g = X.stems_audio(t, R.LiveParams())
    assert g <= 1.0
    lim = AU.true_peak_limit(t.mix * np.float32(g), -1.0)
    s = sum(xs.values())
    assert np.max(np.abs(s - lim)) < 1e-4
    assert AU.true_peak(s) <= CEIL + 1e-3
    assert all(AU.true_peak(x) <= CEIL + 1e-3 for x in xs.values())
    # sin limitar donde no hace falta: antes de que entre la batería, la ganancia es g
    q = slice(0, 3 * SR)
    assert np.any(t.stems["other"][:, q])
    assert np.allclose(xs["other"][:, q], g * t.stems["other"][:, q], atol=1e-5)


def test_version_tempo_and_key(quiet, tmp_path):
    """Con el tempo y el tono de la versión: duran original / rate, el BPM y la rejilla
    del XML son los nuevos, los golpes caen en la rejilla nueva y juntas suenan como la
    canción estirada (muestra a muestra no: el estirado no conserva la fase)."""
    pytest.importorskip("python_stretch")
    from viplive import stretch as ST
    t = make_track(quiet)
    p = R.LiveParams(target_bpm=104.0, semitones=1)
    rate = R.tempo_rate(t.analysis, p)
    assert rate == pytest.approx(1.04)
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".flac")
    outs = X.export_stems(t, p, o)
    assert all("[104]" in q.name for q in outs)
    dec = [_decode(q) for q in outs]
    n = int(round(t.mix.shape[1] / rate))
    assert all(d.shape[1] == n for d in dec)
    ref = ST.stretch(t.mix, rate, 1)
    s = sum(dec)
    h = SR // 10
    m = n // h * h
    env = lambda x: np.sqrt((x[:, :m] ** 2).mean(0).reshape(-1, h).mean(1))
    e1, e2 = env(s), env(ref)
    on = e2 > 0.01
    assert np.median(np.abs(20 * np.log10(e1[on] / e2[on]))) < 0.5
    # el bombo de la batería, en su sitio con el tempo nuevo (±3 ms)
    a, dr = t.analysis, np.abs(dec[1].mean(0))
    beat = a.grid.beat
    for k in range(8, 40, 4):
        exp = (a.grid.t0 + k * beat) / rate
        i0 = int((exp - 0.05) * SR)
        seg = dr[i0:i0 + int(0.1 * SR)]
        hit = (i0 + int(np.argmax(seg > 0.3 * seg.max()))) / SR
        assert abs(hit - exp) < 0.003
    for v in _tracks(tmp_path / X.XML_NAME).values():
        te = v.findall("TEMPO")[0]
        assert te.get("Bpm") == "104.00" and float(v.get("AverageBpm")) == 104.0
        first, beat_no = RB.first_beat(t.analysis.bar_times[0] / rate, 104.0)
        assert float(te.get("Inizio")) == pytest.approx(first, abs=0.001)
        assert te.get("Battito") == str(beat_no)


def test_mp3_grid_includes_codec_delay(quiet, tmp_path):
    t = make_track(quiet)
    outs = X.export_stems(t, R.LiveParams(), X.ExportOptions(out_dir=str(tmp_path)))
    assert all(q.suffix == ".mp3" for q in outs)
    first, _ = RB.first_beat(t.analysis.bar_times[0] + AU.MP3_LAG, t.analysis.grid.bpm)
    for v in _tracks(tmp_path / X.XML_NAME).values():
        assert float(v.find("TEMPO").get("Inizio")) == pytest.approx(first, abs=0.002)


def test_unique_names_keep_the_set_together(quiet, tmp_path):
    t = make_track(quiet)
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav", write_xml=False)
    first = X.export_stems(t, None, o)
    first[1].unlink()                          # solo falta una: las cuatro con « (1)»
    second = X.export_stems(t, None, o)
    assert [q.name for q in second] == [q.stem + " (1).wav" for q in first]
    third = X.export_stems(t, None, o)
    assert all(q.stem.endswith(" (2)") for q in third)
    again = X.export_stems(t, None, X.ExportOptions(out_dir=str(tmp_path), ext=".wav",
                                                    write_xml=False, overwrite=True))
    assert again == first


def test_export_option(quiet, tmp_path):
    """Con la opción, la versión sale con sus pistas; sin ella, nada más que la versión
    (y con «también la Extended», las pistas no se repiten)."""
    t = make_track(quiet)
    p = R.default_params(t, "Live Mashup (como tus ejemplos)")
    r = R.render(t, p)
    X.export(t, p, X.ExportOptions(out_dir=str(tmp_path / "a"), ext=".wav"), result=r)
    assert not (tmp_path / "a" / "synth (Stems)").exists()
    o = X.ExportOptions(out_dir=str(tmp_path / "b"), ext=".wav", stems=True,
                        also_extended=True)
    X.export(t, p, o, result=r)
    assert len(list((tmp_path / "b" / "synth (Stems)").iterdir())) == 4
    assert len(_tracks(tmp_path / "b" / X.XML_NAME)) == 6      # live, extended y 4 pistas


def test_worker_stems_job(quiet, tmp_path):
    """«Separar en pistas»: en la cola de exportación, sin marcar la canción como
    exportada."""
    pytest.importorskip("PySide6")
    from viplive import workers as W
    t = make_track(quiet)

    class Cache:
        def get(self, it, model):
            return t

    it = W.Item("synth.wav")
    w = W.ExportWorker([(it, R.LiveParams(), "stems")], Cache(), "m",
                       X.ExportOptions(out_dir=str(tmp_path), ext=".wav"), "x", None)
    done, finished = [], []
    w.item_done.connect(lambda *a: done.append(a))
    w.finished_all.connect(finished.append)
    w.run()
    assert finished == [1] and not done and w.n_stems == 1
    assert w.stems_dir == str(tmp_path / "synth (Stems)")
    assert len(list(Path(w.stems_dir).iterdir())) == 4


@pytest.mark.parametrize("preset", ["Extended", "Short Edit", "Open Show"])
def test_keep_level_kinds_stems_at_original_level(quiet, loud, preset):
    """Con una versión que se queda al volumen del original (extended, corta, open
    show), las pistas también: sin la ganancia a LUFS (antes se normalizaban aunque la
    versión no) y con el techo en el pico real del original, así juntas siguen sumando
    la canción tal cual. Con un live, a p.lufs como antes."""
    from dataclasses import replace
    t = make_track(quiet)
    p = replace(R.default_params(t, preset), lufs=-8.0)
    assert R.keeps_level(p)
    xs, g = X.stems_audio(t, p)
    assert g == 1.0
    s = sum(xs.values())
    assert np.max(np.abs(s - t.mix)) < 1e-5
    # el live sí sube a −8 LUFS
    xl, gl = X.stems_audio(t, replace(R.LiveParams(), lufs=-8.0))
    assert gl > 1.5 and AU.lufs(sum(xl.values())) > AU.lufs(s) + 3
    # alto (picos por encima de −1 dBTP): el techo es el pico del original, no −1
    tl = make_track(loud)
    xs, g = X.stems_audio(tl, replace(p, lufs=-14.0))
    s = sum(xs.values())
    assert g == 1.0
    assert AU.true_peak(s) <= AU.true_peak(tl.mix) * 1.001
    assert AU.true_peak(s) > CEIL
    assert abs(AU.lufs(s) - AU.lufs(tl.mix)) < 0.1

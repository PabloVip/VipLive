"""Cambiar el BPM y el tono de la versión: todo lo que va detrás (partes, cues, rejilla,
XML de rekordbox, nombre y etiquetas, a capela e instrumental, A/B con el original) sigue
al audio. Sin cambios, la versión sale idéntica a la de siempre."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

pytest.importorskip("python_stretch")

from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import rekordbox  # noqa: E402
from viplive import stretch as ST  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402
from test_tempo_variable import _kick_offsets, synth_ramp, variable_track  # noqa: E402

SR = AU.SR
PRESETS = ["Hype (con efectos)", "Extended", "Short Edit"]


@pytest.fixture(scope="module")
def song():
    return synth_song()


@pytest.fixture(scope="module")
def track(song):
    t = make_track(song)
    t.analysis.key, t.analysis.camelot = "Am", "8A"
    return t


def _xml_track(tmp_path, name_part=""):
    trs = ET.parse(tmp_path / X.XML_NAME).getroot().find("COLLECTION").findall("TRACK")
    return [tr for tr in trs if name_part in tr.get("Name")]


# --------------------------------------------------------------------------- tempo

def test_tempo_rate_range_and_octaves(track):
    a = track.analysis                                      # 100 BPM
    lp = lambda **k: R.LiveParams(**k)
    assert R.tempo_rate(a, lp()) == 1.0
    assert R.tempo_rate(a, lp(target_bpm=100.0)) == 1.0
    assert R.tempo_rate(a, lp(target_bpm=106)) == pytest.approx(1.06)
    assert R.tempo_rate(a, lp(target_bpm=94)) == pytest.approx(0.94)
    # doblar o partir no es cambiar el tempo: 212 es 106 contado al doble
    assert R.tempo_rate(a, lp(target_bpm=200)) == 1.0
    assert R.tempo_rate(a, lp(target_bpm=212)) == pytest.approx(1.06)
    assert R.tempo_rate(a, lp(target_bpm=53)) == pytest.approx(1.06)
    # fuera de ±12 % (p. ej. «todas a 128» en una de 100) se deja como está y se avisa
    assert R.tempo_rate(a, lp(target_bpm=128)) == 1.0
    assert R.tempo_warnings(a, lp(target_bpm=128))
    assert R.tempo_warnings(a, lp(target_bpm=110))          # +10 %: puede sonar artificial
    assert not R.tempo_warnings(a, lp(target_bpm=105))
    assert R.version_bpm(a, lp(target_bpm=106)) == pytest.approx(106)


def test_default_is_identical(track, monkeypatch):
    """Sin tocar el tempo ni el tono no se pasa por el stretch: la versión es la misma
    muestra a muestra (también con el BPM objetivo igual al del original)."""
    base = {pr: R.render(track, R.default_params(track, pr)) for pr in PRESETS}
    monkeypatch.setattr(ST, "stretch", lambda *a, **k: pytest.fail("no debería estirar"))
    for pr in PRESETS:
        p = R.default_params(track, pr)
        for q in (p, R.replace(p, target_bpm=track.analysis.grid.bpm, semitones=0)):
            r = R.render(track, q)
            assert np.array_equal(r.audio, base[pr].audio)
            assert r.cues == base[pr].cues and r.bar_times == base[pr].bar_times
            assert [s.out_start for s in r.sections] == [s.out_start for s in base[pr].sections]


@pytest.mark.parametrize("preset", PRESETS)
@pytest.mark.parametrize("target", [106.0, 95.0])
def test_tempo_scales_every_time(track, preset, target):
    p = R.replace(R.default_params(track, preset), build="none")
    r1 = R.render(track, p, master=False)
    r2 = R.render(track, R.replace(p, target_bpm=target), master=False)
    rate = target / track.analysis.grid.bpm
    assert r2.audio.shape[1] == int(round(r1.audio.shape[1] / rate))
    assert r2.bar_len == pytest.approx(r1.bar_len / rate)
    assert np.allclose(r2.bar_times, np.array(r1.bar_times) / rate)
    assert [c[:2] for c in r2.cues] == [c[:2] for c in r1.cues]
    assert np.allclose([c[2] for c in r2.cues], [c[2] / rate for c in r1.cues])
    for s1, s2 in zip(r1.sections, r2.sections):
        assert s2.out_start == pytest.approx(s1.out_start / rate)
        assert s2.length == pytest.approx(s1.length / rate)
        assert (s2.src_start, s2.src_end) == (s1.src_start, s1.src_end)
        # versión ↔ original: el mismo momento de la canción
        mid = s1.src_start + 0.37 * (s1.src_end - s1.src_start)
        assert s2.to_src(s2.to_out(mid)) == pytest.approx(mid)
        assert s2.to_out(mid) == pytest.approx(s1.to_out(mid) / rate)
    # la rejilla de la onda (compases de la versión) también llega antes
    assert np.allclose(R.output_bars(track.analysis.bar_times, r2.sections),
                       np.array(r1.bar_times[:-1]) / rate)
    # y los bombos del audio estirado caen en esas líneas (las que tienen bombo en el
    # original: en una línea sin batería, el ataque del bajo estirado se adelanta y no
    # dice nada de la rejilla)
    lines = np.array(r2.bar_times[:-1])
    lines = lines[lines < r2.audio.shape[1] / SR - 0.2]

    def kick_here(x):
        s = next((s for s in r2.sections if s.out_start - 1e-3 <= x < s.out_start + s.length), None)
        if s is None or not ("drums" in s.stems or s.stems == ("mix",)):
            return False
        a0 = int(s.to_src(x) * SR)
        return np.abs(track.stems["drums"][:, max(a0 - 400, 0):a0 + 2000]).max() > 0.05
    off = _kick_offsets(r2.audio, lines)
    ok = off[np.isfinite(off) & np.array([kick_here(x) for x in lines])]
    assert len(ok) >= 8
    assert np.abs(ok).max() < 10, f"bombo a {np.abs(ok).max():.1f} ms de la línea"


def test_tempo_no_clicks_at_joins(track):
    from scipy.ndimage import uniform_filter1d
    p = R.replace(R.default_params(track, "Live Mashup (como tus ejemplos)"), target_bpm=104)
    r = R.render(track, p)
    m = r.audio.mean(0)
    d = np.abs(np.diff(m))
    loc = np.sqrt(np.maximum(uniform_filter1d(d ** 2, 441), 0))
    for s in r.sections[1:]:
        j = int(round(s.out_start * SR))
        w = slice(max(j - 600, 0), j + 600)
        assert not ((d[w] > 10 * loc[w]) & (d[w] > 0.03)).any(), f"clic en {s.kind}"


def test_export_tempo_in_xml_name_and_tags(track, tmp_path):
    p = R.replace(R.default_params(track, "Hype (con efectos)"), target_bpm=106)
    r = R.render(track, p)
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav", key_in_name=True)
    out = X.export(track, p, o, result=r)
    assert "[106]" in out.name and "[8A]" in out.name
    tr, = _xml_track(tmp_path)
    assert tr.get("AverageBpm") == "106.00"
    tempo, = tr.findall("TEMPO")
    assert tempo.get("Bpm") == "106.00"
    lag = float(tempo.get("Inizio"))
    marks = [float(m.get("Start")) for m in tr.findall("POSITION_MARK") if m.get("Num") != "-1"]
    assert np.allclose(marks, [round(c[2] + lag, 3) for c in r.cues[:8]], atol=1e-3)
    # la rejilla del XML (Inizio + k × compás a 106) cae en los compases de la versión
    bl = 240 / 106
    for b in r.bar_times[:-1]:
        k = round((b + lag - lag) / bl)
        assert abs(lag + k * bl - (b + lag)) < 0.002
    # etiquetas del archivo (MP3): el BPM y la tonalidad de la versión
    mp3 = X.export(track, R.replace(p, semitones=2), X.ExportOptions(
        out_dir=str(tmp_path / "mp3"), ext=".mp3", write_xml=False), result=r)
    tags = AU.read_tags(str(mp3))
    if tags.bpm is not None:                 # (sin mutagen no se leen)
        assert tags.bpm == "106" and tags.key == "Bm"


def test_variable_tempo_grid_scales(tmp_path):
    """Con tempo variable, cada compás de la rejilla se escala igual y las marcas de
    tempo del XML van al nuevo tempo."""
    ramp = synth_ramp()
    t, *_ = variable_track(ramp)
    assert t.analysis.variable
    p = R.replace(R.default_params(t, "Live Mashup (como tus ejemplos)"), build="none")
    rate = 1.05
    p2 = R.replace(p, target_bpm=t.analysis.grid.bpm * rate)
    r1 = R.render(t, p, master=False)
    r2 = R.render(t, p2, master=False)
    assert r2.variable
    assert np.allclose(r2.bar_times, np.array(r1.bar_times) / rate)
    off = _kick_offsets(r2.audio, r2.bar_times[:-1])
    ok = off[np.isfinite(off)]
    assert len(ok) >= 8 and np.abs(ok).max() < 10
    r = R.render(t, p2)
    X.export(t, p2, X.ExportOptions(out_dir=str(tmp_path), ext=".wav"), result=r)
    tr, = _xml_track(tmp_path)
    tempos = tr.findall("TEMPO")
    starts = np.array([float(x.get("Inizio")) for x in tempos])
    bpms = np.array([float(x.get("Bpm")) for x in tempos])
    b1 = np.array([b for _, b in rekordbox.tempo_marks(r1.bar_times)])
    assert bpms.min() == pytest.approx(b1.min() * rate, abs=0.05)
    assert bpms.max() == pytest.approx(b1.max() * rate, abs=0.05)
    lag = starts[0] - r.bar_times[0]
    for b in r.bar_times[:-1]:
        i = np.searchsorted(starts, b + lag + 1e-4) - 1
        k = round((b + lag - starts[i]) / (240 / bpms[i]))
        assert abs(starts[i] + k * 240 / bpms[i] - (b + lag)) < 0.002


# --------------------------------------------------------------------------- tono

def test_transpose_key():
    assert A.transpose_key("Am", 0) == ("Am", "8A")
    assert A.transpose_key("Am", 1) == ("Bbm", "3A")
    assert A.transpose_key("Am", -2) == ("Gm", "6A")
    assert A.transpose_key("C", 7) == ("G", "9B")
    assert A.transpose_key(None, 3) == (None, None)
    # ida y vuelta con la rueda de Camelot
    for st in range(-5, 7):
        assert ST.semitones_between("8A", A.transpose_key("Am", st)[1]) == st


def _peak_hz(x):
    m = x.mean(0)
    f = np.fft.rfftfreq(len(m), 1 / SR)
    return float(f[np.argmax(np.abs(np.fft.rfft(m)))])


def test_semitones_change_key_and_pitch(track, tmp_path):
    p = R.replace(R.default_params(track, "Hype (con efectos)"), semitones=1)
    r0 = R.render(track, R.replace(p, semitones=0), master=False)
    r = R.render(track, p, master=False)
    assert r.audio.shape == r0.audio.shape                  # el tono no cambia la duración
    assert r.bar_times == r0.bar_times and r.cues == r0.cues
    assert R.version_key(track.analysis, p) == ("Bbm", "3A")
    # una «voz» de 440 Hz sube medio tono (466 Hz)
    v = track.stems["vocals"]
    tone = np.where(np.abs(v) > 0, 0.2 * np.sin(2 * np.pi * 440 * np.arange(v.shape[1]) / SR),
                    0).astype(np.float32)
    t2 = R.Track(track.path, track.mix, {**track.stems, "vocals": tone}, track.analysis)
    q = R.replace(p, clean_vocals=False)
    assert _peak_hz(X.extras_audio(t2, R.replace(q, semitones=0))["acapella"]) == \
        pytest.approx(440, abs=2)
    assert _peak_hz(X.extras_audio(t2, q)["acapella"]) == pytest.approx(440 * 2 ** (1 / 12), abs=3)
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav", key_in_name=True)
    out = X.export(track, p, o)
    assert "[3A]" in out.name and "[100]" in out.name
    tr, = _xml_track(tmp_path)
    assert tr.get("Tonality") == "Bbm"


def test_tempo_and_key_together_with_extras(track, tmp_path):
    """Las exportaciones de a capela, instrumental y extended llevan el mismo tempo y
    tono que la versión."""
    p = R.replace(R.default_params(track, "Hype (con efectos)"), target_bpm=94, semitones=-2)
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav", key_in_name=True, extras=True,
                        also_extended=True)
    X.export(track, p, o)
    names = sorted(f.name for f in tmp_path.iterdir() if f.suffix == ".wav")
    assert len(names) == 4 and all("[94]" in n and "[6A]" in n for n in names), names
    trs = _xml_track(tmp_path)
    assert len(trs) == 4
    rate = 0.94
    for tr in trs:
        assert tr.get("AverageBpm") == "94.00" and tr.get("Tonality") == "Gm"
    ex = X.extras_audio(track, p)
    assert ex["acapella"].shape[1] == int(round(track.mix.shape[1] / rate))
    # el «1» de los extras: el primer compás del original, llevado al nuevo tempo
    inst, = [tr for tr in trs if "(Instrumental)" in tr.get("Name")]
    first = next(b for b in track.analysis.bar_times if b >= 0) / rate
    assert float(inst.find("TEMPO").get("Inizio")) == pytest.approx(first, abs=0.03)


# --------------------------------------------------------------------------- interfaz

def test_ab_mapping_with_tempo(track):
    """A/B: el mismo momento de la canción en la versión con otro tempo y en el
    original."""
    pytest.importorskip("PySide6")
    from viplive.controller import Controller
    p = R.replace(R.default_params(track, "Hype (con efectos)"), target_bpm=106)
    r = R.render(track, p)
    full = next(s for s in r.sections if s.kind == R.FULL)
    t_src = full.src_start + 10.0
    v = Controller._s2v_with(r, t_src)
    assert v == pytest.approx(full.out_start + 10.0 / 1.06)


def test_tempo_key_info(track):
    pytest.importorskip("PySide6")
    from viplive.controller import tempo_key_info
    d = tempo_key_info(track.analysis, R.LiveParams(target_bpm=106, semitones=1))
    assert d["bpmText"] == "106" and d["tempoChanged"] and d["pctText"] == "+6 %"
    assert d["key"] == "3A · Bbm" and d["origKey"] == "8A · Am" and d["keyChanged"]
    assert 100 in d["quick"] or 105 in d["quick"]
    assert {k["semitones"] for k in d["keys"]} == set(range(-5, 7))
    d0 = tempo_key_info(track.analysis, R.LiveParams())
    assert not d0["tempoChanged"] and not d0["keyChanged"] and d0["bpmText"] == "100"

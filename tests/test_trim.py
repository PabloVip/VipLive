"""Inicio y Fin de la versión (recorte en líneas de compás): partes, cues y rejilla se
mueven con el audio, sin clics en los bordes, y sin recorte la versión no cambia."""

import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402

from test_core import make_track, synth_song  # noqa: E402

SR = AU.SR


@pytest.fixture(scope="module")
def track():
    return make_track(synth_song())


@pytest.fixture(scope="module")
def hype(track):
    p = R.default_params(track, "Hype (con efectos)")
    return p, R.render(track, p)


def _bars(r):
    return R.version_bars(r.bar_times)


def _check_consistent(t, r, full, t0):
    """Lo recortado es lo mismo que la versión entera desde t0: partes (y su sitio en
    el original), compases y duración."""
    # las partes recolocadas dan justo la rejilla del recorte
    ob = R.output_bars(t.analysis.bar_times, r.sections, end=True)
    assert np.allclose(ob, r.bar_times, atol=1e-6)
    assert r.sections[0].out_start == pytest.approx(0.0, abs=1e-9)
    for a, b in zip(r.sections, r.sections[1:]):
        assert b.out_start == pytest.approx(a.out_start + a.length, abs=1e-6)
        assert a.src_end == pytest.approx(t.analysis.bar_times[a.b1], abs=1e-6)
        assert a.src_start == pytest.approx(t.analysis.bar_times[a.b0], abs=1e-6)
    # cada momento suena donde sonaba en la versión entera (A/B)
    for s in r.sections:
        x = s.out_start + s.length / 2
        f = next(q for q in full.sections if q.out_start <= x + t0 < q.out_start + q.length)
        assert s.kind == f.kind and s.to_src(x) == pytest.approx(f.to_src(x + t0), abs=1e-6)


def test_untouched_without_trim(track, hype):
    p, r = hype
    assert R.LiveParams().trim_start is None and R.LiveParams().trim_end is None
    assert not R.has_trim(p) and R.untrimmed(p) is p
    assert R.trim_result(r, p) is r
    assert R.trim_result(r, R.replace(p, trim_start=0)) is r        # 0 = sin Inicio
    again = R.render(track, R.replace(p, trim_start=0, trim_end=None))
    assert np.array_equal(again.audio, r.audio)
    assert again.bar_times == r.bar_times and again.cues == r.cues


def test_trim_moves_sections_cues_and_bars(track, hype):
    p, full = hype
    bt = _bars(full)
    n = len(bt) - 1
    q = R.replace(p, trim_start=3, trim_end=2)
    r = R.render(track, q)
    t0, t1 = bt[3], bt[n - 2]
    assert R.trim_span(full.bar_times, full.audio.shape[1] / SR, 3, 2) == (t0, t1)
    assert r.audio.shape[1] == int(round(t1 * SR)) - int(round(t0 * SR))
    assert np.allclose(r.bar_times, [b - t0 for b in bt[3:n - 1]], atol=1e-9)
    assert len(r.bar_times) - 1 == n - 5
    # el audio es el de la versión entera (salvo los bordes)
    s0 = int(round(t0 * SR))
    mid = slice(SR, r.audio.shape[1] - SR)
    assert np.array_equal(r.audio[:, mid], full.audio[:, s0 + mid.start:s0 + mid.stop])
    _check_consistent(track, r, full, t0)
    # la intro (8 compases, 3 fuera) queda en 5 y su cue sigue en el compás 1
    assert r.sections[0].kind == R.INTRO and r.sections[0].b1 - r.sections[0].b0 == 5
    assert r.cues[0] == ("intro", "Intro", 0.0)
    want = [(k, nm, x - t0) for k, nm, x in full.cues if t0 <= x < t1]
    assert [c[:2] for c in r.cues[1:]] == [c[:2] for c in want]
    assert np.allclose([c[2] for c in r.cues[1:]], [c[2] for c in want])
    # el final a capela (8 compases, 2 fuera) se acorta; la cola del eco no está
    assert r.sections[-1].kind == R.OUTRO
    assert r.sections[-1].b1 - r.sections[-1].b0 == 6


def test_trim_at_part_boundary_drops_parts_and_cues(track, hype):
    """Inicio donde entra la voz y Fin donde empieza el final a capela: la intro y el
    final desaparecen (con sus cues) y la versión empieza con la voz."""
    p, full = hype
    bt = _bars(full)
    n = len(bt) - 1
    voice = next(s for s in full.sections if s.kind == R.ACAPELLA).out_start
    outro = next(s for s in full.sections if s.kind == R.OUTRO).out_start
    i0, i1 = bt.index(voice), bt.index(outro)
    r = R.render(track, R.replace(p, trim_start=i0, trim_end=n - i1))
    assert {s.kind for s in r.sections} == {R.ACAPELLA, R.FULL}
    assert [c[1] for c in r.cues] == ["Voz", "Entra el tema"]
    assert r.cues[0][2] == 0.0
    assert r.audio.shape[1] / SR == pytest.approx(outro - voice, abs=1 / SR)
    _check_consistent(track, r, full, voice)


def test_inside_a_part_keeps_no_wrong_cue(track, hype):
    """Inicio a mitad del tema: el cue «Entra el tema» se queda al principio (es la parte
    que suena); el de un estribillo no se lleva al principio."""
    p, full = hype
    bt = _bars(full)
    drop = next(s for s in full.sections if s.kind == R.FULL)
    i = bt.index(drop.out_start) + 4
    r = R.render(track, R.replace(p, trim_start=i))
    assert r.cues[0] == ("full", "Entra el tema", 0.0)
    assert R.trim_result(full, R.replace(p, trim_start=i)).cues == r.cues
    # sin Fin la cola sigue entera
    assert r.audio.shape[1] == full.audio.shape[1] - int(round(bt[i] * SR))


def test_no_clicks_at_the_edges(track, hype):
    p, full = hype
    bt = _bars(full)
    n = len(bt) - 1
    # en pleno tema (con batería): los peores sitios para cortar
    drop = bt.index(next(s for s in full.sections if s.kind == R.FULL).out_start)
    r = R.render(track, R.replace(p, trim_start=drop + 3, trim_end=n - (drop + 9)))
    x = r.audio
    assert np.abs(x[:, 0]).max() < 1e-3
    d = np.abs(np.diff(x, axis=1)).max(0)
    music = d[2000:20000].max()
    assert d[:64].max() <= music * 1.05          # el fundido no salta más que la música
    tail = x[:, -R.TRIM_CUT:]
    assert np.abs(tail).max() == 0                # acaba 12 ms antes del «1» siguiente
    fade = d[-R.TRIM_CUT - R.TRIM_FADE - 2:]
    assert fade.max() <= music * 1.05
    assert np.abs(x[:, -R.TRIM_CUT - 1]).max() < 1e-3
    # el «1» del Inicio no se come: el golpe sigue ahí
    assert np.abs(x[:, :2000]).max() > 0.5 * np.abs(full.audio[:, int(bt[drop + 3] * SR):][:, :2000]).max()


def test_trim_clamps_when_the_version_gets_shorter(track, hype):
    p, full = hype
    n = len(_bars(full)) - 1
    assert R.trim_bars(full.bar_times, 999, None) == (n - 1, None)
    assert R.trim_bars(full.bar_times, 10, n - 5) == (10, 11)      # al menos un compás
    assert R.trim_bars(full.bar_times, None, n + 4) == (0, 1)
    assert R.trim_bars(full.bar_times, 0, None) is None
    assert R.trim_bars([], 3, 2) is None
    # con menos compases de intro, el Fin (contado desde el final) sigue en su sitio
    q = R.replace(p, intro_bars=4, trim_start=2, trim_end=8)
    r = R.render(track, q)
    assert r.sections[-1].kind == R.FULL                # el final a capela fuera entero
    assert r.cues[-1][1] != "Final a capela"


def test_end_zero_cuts_only_the_tail(track, hype):
    p, full = hype
    bt = _bars(full)
    r = R.render(track, R.replace(p, trim_end=0))
    assert full.audio.shape[1] / SR > bt[-1] + 1             # el eco del final
    assert r.audio.shape[1] == int(round(bt[-1] * SR))
    assert r.sections == full.sections and r.cues == full.cues


@pytest.mark.parametrize("preset", ["Extended", "Short Edit"])
def test_trim_other_kinds(track, preset):
    p = R.default_params(track, preset)
    full = R.render(track, p)
    bt = _bars(full)
    n = len(bt) - 1
    r = R.render(track, R.replace(p, trim_start=2, trim_end=3))
    assert r.audio.shape[1] / SR == pytest.approx(bt[n - 3] - bt[2], abs=1 / SR)
    _check_consistent(track, r, full, bt[2])


def test_trim_with_lufs_is_renormalized(track):
    from viplive.audio import lufs
    p = R.replace(R.default_params(track, "Hype (con efectos)"), lufs=-14.0)
    full = R.render(track, p)
    n = len(_bars(full)) - 1
    r = R.trim_result(full, R.replace(p, trim_start=12, trim_end=n - 30))
    assert lufs(r.audio) == pytest.approx(-14.0, abs=0.6)
    assert np.abs(r.audio).max() <= 10 ** (-1 / 20) + 1e-3


def test_trim_after_tempo_change(track):
    pytest.importorskip("python_stretch")
    from viplive import stretch as ST
    if not ST.available():
        pytest.skip("sin python-stretch")
    p = R.replace(R.default_params(track, "Hype (con efectos)"), target_bpm=106)
    full = R.render(track, p)
    bt = _bars(full)
    r = R.render(track, R.replace(p, trim_start=4, trim_end=4))
    assert np.allclose(r.bar_times, [b - bt[4] for b in bt[4:len(bt) - 4]], atol=1e-9)
    _check_consistent(track, r, full, bt[4])
    assert all(abs(s.rate - 1.06) < 1e-9 for s in r.sections)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="hace falta ffmpeg")
def test_xml_grid_and_cues_follow_the_trim(track, hype, tmp_path):
    from viplive import export as X
    from viplive import rekordbox as RB
    p, full = hype
    n = len(_bars(full)) - 1
    q = R.replace(p, trim_start=5, trim_end=3)
    r = R.render(track, q)
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav")
    out = X.export(track, q, o, result=r)
    tr = ET.parse(tmp_path / X.XML_NAME).getroot().find("COLLECTION/TRACK")
    lag = AU.measure_lag(r.audio, str(out))
    tempo = tr.find("TEMPO")
    first, beat_no = RB.first_beat(r.bar_times[0] + lag, track.analysis.grid.bpm)
    assert r.bar_times[0] == 0.0
    assert float(tempo.get("Inizio")) == pytest.approx(first, abs=0.0015)
    assert tempo.get("Battito") == str(beat_no)
    hot = [m for m in tr.findall("POSITION_MARK") if m.get("Num") != "-1"]
    assert [m.get("Name") for m in hot] == [c[1] for c in r.cues[:8]]
    for m, (_, _, s) in zip(hot, r.cues):
        assert float(m.get("Start")) == pytest.approx(s + lag, abs=0.0015)
    assert int(tr.get("TotalTime")) == round(r.audio.shape[1] / SR)
    bt = _bars(full)
    assert r.audio.shape[1] / SR == pytest.approx(bt[n - 3] - bt[5], abs=1 / SR)
    # el archivo dura lo recortado
    import soundfile as sf
    assert sf.info(str(out)).frames == pytest.approx(r.audio.shape[1], abs=2)


def test_cached_render_is_trimmed_without_rendering_again(track, monkeypatch):
    pytest.importorskip("PySide6")
    from viplive import workers as W
    p = R.default_params(track, "Live Mashup (como tus ejemplos)")
    full = W.render_cached(track, p)
    calls = []
    monkeypatch.setattr(R, "render", lambda *a, **k: calls.append(a) or pytest.fail("montó"))
    q = R.replace(p, trim_start=2, trim_end=1)
    r = W.render_cached(track, q)
    assert not calls and W.last_result(track, q).audio.shape == r.audio.shape
    assert r.audio.shape[1] < full.audio.shape[1]
    assert W.last_result(track, p) is full


def test_ab_mapping_after_trim(track, hype):
    pytest.importorskip("PySide6")
    from viplive.controller import Controller
    p, full = hype
    bt = _bars(full)
    r = R.render(track, R.replace(p, trim_start=6))
    f = next(s for s in full.sections if s.kind == R.FULL)
    src = f.src_start + 7.0
    v_full = Controller._s2v_with(full, src)
    assert Controller._s2v_with(r, src) == pytest.approx(v_full - bt[6], abs=1e-6)


@pytest.mark.parametrize("tempo", ["b", "a"])
def test_trim_mashup(tempo):
    """En el mashup también (con el tempo de la voz, la base se estira: escala ≠ 1)."""
    pytest.importorskip("python_stretch")
    from test_mashup import synth_track
    from viplive import mashup as MX
    ta = synth_track(100, 44, (4, 40), [12, 28], "8A", title="Voz")
    tb = synth_track(94, 64, (8, 56), [16, 32, 48], "10A", offset=0.4, voice_hz=330,
                     seed=1, title="Base")
    p = MX.MashParams(tempo=tempo, clean_vocals=False)
    full = MX.render(ta, tb, p)
    bt = _bars(full)
    n = len(bt) - 1
    q = R.replace(p, trim_start=4, trim_end=6)
    r = MX.render(ta, tb, q)
    t0, t1 = bt[4], bt[n - 6]
    assert r.audio.shape[1] == int(round(t1 * SR)) - int(round(t0 * SR))
    assert np.allclose(r.bar_times, [b - t0 for b in bt[4:n - 5]], atol=1e-6)
    # las partes (en el tiempo de B) dan la misma rejilla, escalada
    ob = R.output_bars(tb.analysis.bar_times, r.sections, end=True) * full.scale
    assert np.allclose(ob, [b for b in r.bar_times if b >= -1e-6], atol=1e-6)
    ds = r.display_sections()
    assert ds[0]["start"] == 0.0
    assert ds[-1]["start"] + ds[-1]["length"] == pytest.approx(t1 - t0, abs=1e-6)
    assert all(0 <= c[2] < t1 - t0 for c in r.cues)
    assert r.cues[0][2] == 0.0                      # sigue habiendo cue en el compás 1

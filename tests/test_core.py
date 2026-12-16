"""Pruebas con audio sintético (no necesitan canciones ni modelos):
rejilla, «1» del compás, montaje alineado a compás y sin clics, efectos,
limitador, nombres y XML de rekordbox."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402
from viplive import fx, rekordbox  # noqa: E402
from viplive.export import clean_stem  # noqa: E402

SR = AU.SR


def synth_song(bpm=100.0, offset=0.3, bars=48, vocal_bars=(8, 40), drums_from=12):
    """Canción de juguete: bombo en cada pulso (más fuerte en el 1), bajo en el 1,
    acordes que cambian cada compás y «voz» (tono modulado) en unos compases."""
    beat = 60 / bpm
    n = int((offset + bars * 4 * beat + 1) * SR)
    t = np.arange(n) / SR
    drums = np.zeros(n, np.float32)
    bass = np.zeros(n, np.float32)
    kick = np.sin(2 * np.pi * 60 * np.arange(int(0.15 * SR)) / SR) * \
        np.exp(-np.arange(int(0.15 * SR)) / (0.03 * SR))
    hat = np.random.default_rng(0).standard_normal(int(0.03 * SR)) * \
        np.exp(-np.arange(int(0.03 * SR)) / (0.005 * SR)) * 0.2
    for k in range(bars * 4):
        s = int((offset + k * beat) * SR)
        if k // 4 >= drums_from:
            drums[s:s + len(kick)] += kick * (1.0 if k % 4 == 0 else 0.6)
            h = int((offset + (k + 0.5) * beat) * SR)
            drums[h:h + len(hat)] += hat
        if k % 4 == 0:
            L = int(beat * 3 * SR)
            bass[s:s + L] += 0.3 * np.sin(2 * np.pi * [55, 73.4, 65.4, 49][(k // 4) % 4] *
                                          np.arange(L) / SR)
    other = np.zeros(n, np.float32)
    roots = [220, 293.7, 261.6, 196]
    for b in range(bars):
        s, e = int((offset + b * 4 * beat) * SR), int((offset + (b + 1) * 4 * beat) * SR)
        f = roots[b % 4]
        tt = t[s:e]
        other[s:e] = 0.1 * (np.sin(2 * np.pi * f * tt) + np.sin(2 * np.pi * f * 1.25 * tt) +
                            np.sin(2 * np.pi * f * 1.5 * tt))
    vocals = np.zeros(n, np.float32)
    v0, v1 = vocal_bars
    s, e = int((offset + v0 * 4 * beat) * SR), int((offset + v1 * 4 * beat) * SR)
    tt = t[s:e]
    vocals[s:e] = 0.2 * np.sin(2 * np.pi * (440 + 30 * np.sin(2 * np.pi * 5 * tt)) * tt)
    st = {k: np.stack([v, v]).astype(np.float32) for k, v in
          dict(vocals=vocals, drums=drums, bass=bass, other=other).items()}
    mix = sum(st.values())
    return mix, st, beat, offset


@pytest.fixture(scope="module")
def song():
    return synth_song()


def test_tempo_and_kick_alignment(song):
    mix, st, beat, offset = song
    period, t0, _ = A.comb_grid(st)
    period = A.snap_bpm(period)
    assert abs(60 / period - 100) < 0.05
    t0 = A.fix_half_beat(st, period, t0, None)
    t0, hits = A.refine_to_kicks(st["drums"], mix, period, t0, mix.shape[1] / SR)
    assert hits >= 24
    err = ((t0 - offset) / period) % 1
    err = min(err, 1 - err) * period
    assert err < 0.004, f"la rejilla está a {err * 1000:.1f} ms del bombo"


def test_downbeat(song):
    mix, st, beat, offset = song
    probs = A.downbeat_votes(st, beat, offset, None, None)
    assert int(np.argmax(probs)) == 0


def make_track(song):
    mix, st, beat, offset = song
    g = A.Grid(bpm=60 / beat, t0=offset)
    a = A.Analysis(version=A.ANALYSIS_VERSION, duration=mix.shape[1] / SR, grid=g, auto_grid=g,
                   rb_grid=None, rb_dynamic=False, key=None, camelot=None, key_from_tags=False,
                   tempo_variable=False, tempo_range=None, segments=[], hooks=[],
                   vocal_env=A.vocal_envelope(st["vocals"]))
    a.rebuild_bars()
    return R.Track("synth.wav", mix, st, a)


def test_vocal_detection(song):
    t = make_track(song)
    # la «voz» va del compás 8 al 40 de la canción; el compás 0 del análisis puede
    # ser la anacrusa anterior a t=0
    first = t.analysis.bar_times[t.analysis.first_vocal_bar]
    assert abs(first - (song[3] + 8 * 4 * song[2])) < 0.01


@pytest.mark.parametrize("preset", list(R.PRESETS))
def test_render_presets(song, preset):
    t = make_track(song)
    p = R.default_params(t, preset)
    r = R.render(t, p)
    assert r.audio.shape[0] == 2 and r.audio.shape[1] > SR
    assert np.isfinite(r.audio).all()
    assert np.abs(r.audio).max() <= 10 ** (-1 / 20) + 1e-3      # limitador a -1 dB
    for s in r.sections:   # todas las partes empiezan en una línea de compás
        k = s.out_start / r.bar_len
        assert abs(k - round(k)) < 1e-6
    cues = [c[2] for c in r.cues]
    assert cues == sorted(cues) and len(cues) <= 8


def test_structure_classic(song):
    t = make_track(song)
    p = R.default_params(t, "Live Mashup (como tus ejemplos)")
    secs, _ = R.make_sections(t, p)
    kinds = [s.kind for s in secs]
    assert kinds[0] == R.INTRO and kinds[-1] == R.OUTRO and R.FULL in kinds
    acap = [s for s in secs if s.kind == R.ACAPELLA]
    assert acap and "drums" not in acap[0].stems and "vocals" in acap[0].stems
    # el tema completo entra donde entra la batería del original (compás 12)
    full = next(s for s in secs if s.kind == R.FULL)
    assert full.b0 == t.analysis.bar_at(song[3] + 12 * 4 * song[2])


def test_no_clicks_at_joins(song):
    from scipy.signal import butter, sosfilt
    t = make_track(song)
    r = R.render(t, R.default_params(t, "Live Mashup (como tus ejemplos)"))
    hp = sosfilt(butter(4, 6000, "highpass", fs=SR, output="sos"), r.audio.mean(0))
    e = np.abs(hp)
    for s in r.sections[1:]:
        j = int(s.out_start * SR)
        near = e[j - 300:j + 300].max()
        ctx = np.percentile(e[max(j - SR, 0):j + SR], 99.5) + 1e-6
        assert near / ctx < 2.5, f"clic en {s.kind} ({near / ctx:.1f}×)"


def test_effects_shapes():
    x = (np.random.default_rng(1).standard_normal((2, SR * 2)) * 0.1).astype(np.float32)
    assert fx.sweep(x, "lp", 250, 20000).shape == x.shape
    assert fx.clean_vocal(x).shape == x.shape
    assert fx.echo_out(x, 0.5).shape[1] > SR
    assert fx.riser(SR).shape == (2, SR)
    assert np.isfinite(fx.reverb(x)).all()


def test_limiter_true_peak():
    x = np.zeros((2, SR), np.float32)
    x[:, SR // 2] = 1.5
    y = AU.true_peak_limit(x, -1.0)
    assert np.abs(y).max() <= 10 ** (-1 / 20) + 1e-3


def test_keys():
    assert A.camelot(0, False) == "8B" and A.camelot(9, True) == "8A"
    assert A.camelot(7, False) == "9B" and A.camelot(4, True) == "9A"
    assert A.parse_key_tag("Am") == ("Am", "8A")
    assert A.parse_key_tag("8A") == ("Am", "8A")
    assert A.parse_key_tag("Ebm")[1] == "2A"
    assert A.parse_key_tag("F#m")[1] == "11A"


def test_clean_stem():
    assert clean_stem("Te Como la Cara (Live Mashup) [81] [10B]") == "Te Como la Cara (Live Mashup)"
    assert clean_stem("(12B) UNA HOE (Urban Zone)") == "UNA HOE (Urban Zone)"
    assert clean_stem("Aitana - LAS BABYS") == "Aitana - LAS BABYS"


def test_rekordbox_xml(tmp_path):
    f = tmp_path / "Canción con espacios [128].mp3"
    f.write_bytes(b"\0" * 100)
    xmlp = tmp_path / "out.xml"
    for _ in range(2):   # escribir dos veces la misma pista la sustituye, no la duplica
        rekordbox.write_xml(str(xmlp), str(f), "Título", "Artista", 128.0, 0.025,
                            [("intro", "Intro", 0.025), ("full", "Entra el tema", 30.0)], 180,
                            key="Am")
    root = ET.parse(xmlp).getroot()
    tracks = root.find("COLLECTION").findall("TRACK")
    assert len(tracks) == 1
    tr = tracks[0]
    assert tr.get("Location").startswith("file://localhost/") and "//Users" not in tr.get("Location")
    assert "%20" in tr.get("Location") and "%C3%B3" in tr.get("Location")
    assert tr.find("TEMPO").get("Bpm") == "128.00"
    hot = [m for m in tr.findall("POSITION_MARK") if m.get("Num") != "-1"]
    mem = [m for m in tr.findall("POSITION_MARK") if m.get("Num") == "-1"]
    assert len(hot) == 2 and len(mem) == 2
    assert root.find("PLAYLISTS/NODE/NODE").get("Entries") == "1"

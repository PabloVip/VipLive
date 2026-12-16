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


def test_vocal_end(song):
    """La voz acaba en el compás 40: el último compás con voz es el 39 (la envolvente
    tiene que leerse con su paso real, si no se desplaza al final de la canción)."""
    t = make_track(song)
    a = t.analysis
    last_end = a.bar_times[a.last_vocal_bar + 1]
    assert abs(last_end - (song[3] + 40 * 4 * song[2])) < 0.01


def _rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


@pytest.mark.parametrize("build", [k for k in R.BUILDS if k != "none"])
def test_build_effects(song, build):
    """Cada preparación cambia el último compás antes del tema, y no toca el tema."""
    t = make_track(song)
    p = R.replace(R.default_params(t, "Hype (con efectos)"), impact=False, gap=False)
    base = R.render(t, R.replace(p, build="none"), master=False)
    r = R.render(t, R.replace(p, build=build, build_bars=2), master=False)
    d = int(next(s.out_start for s in r.sections if s.kind == R.FULL) * SR)
    bar = int(r.bar_len * SR)
    diff = np.abs(r.audio[:, d - bar:d - int(0.03 * SR)] - base.audio[:, d - bar:d - int(0.03 * SR)])
    assert diff.max() > 0.01, f"{build} no cambia nada"
    np.testing.assert_allclose(r.audio[:, d + 10:d + bar], base.audio[:, d + 10:d + bar], atol=1e-5)
    if build == "roll":   # el redoble tiene que oírse
        b = int(r.bar_len / 4 * SR)
        assert _rms_db(r.audio[:, d - b:d]) > _rms_db(base.audio[:, d - b:d]) + 2


def test_gap_and_impact(song):
    t = make_track(song)
    p = R.replace(R.default_params(t, "Hype (con efectos)"), build="none", impact=False, gap=False)
    base = R.render(t, p, master=False)
    d = int(next(s.out_start for s in base.sections if s.kind == R.FULL) * SR)
    b = int(base.bar_len / 4 * SR)
    g = R.render(t, R.replace(p, gap=True), master=False)
    assert _rms_db(g.audio[:, d - b + 512:d - int(0.02 * SR)]) < _rms_db(base.audio[:, d - b:d]) - 30
    im = R.render(t, R.replace(p, impact=True), master=False)
    top = np.abs(base.audio[:, d:d + b]).max()
    assert np.abs(im.audio[:, d:d + b]).max() <= top * 1.25 + 1e-4     # sin disparar picos
    assert _rms_db(im.audio[:, d:d + b]) > _rms_db(base.audio[:, d:d + b]) + 0.5
    hpf = lambda x: fx.highpass(x, 3000)              # y se nota sobre todo en agudos
    assert _rms_db(hpf(im.audio[:, d:d + b])) > _rms_db(hpf(base.audio[:, d:d + b])) + 2


@pytest.mark.parametrize("ending", list(R.ENDINGS))
def test_endings(song, ending):
    t = make_track(song)
    p = R.replace(R.default_params(t, "Hype (con efectos)"), ending=ending)
    r = R.render(t, p)
    o = next(s for s in r.sections if s.kind == R.OUTRO)
    end = o.out_start + o.length
    assert r.audio.shape[1] / SR > end + 0.2           # algo suena tras el último compás
    tail = r.audio[:, -int(0.01 * SR):]
    assert np.abs(tail).max() < 0.05                   # y acaba en silencio, sin corte


def test_new_fx_shapes():
    x = np.random.default_rng(1).standard_normal((2, SR)).astype(np.float32) * 0.1
    assert fx.drum_roll(x, 0.5, SR).shape == (2, SR)
    assert fx.stutter(x[:, :SR // 2], 0.5, SR).shape == (2, SR)
    assert fx.tape_stop(x, SR).shape == (2, SR)
    assert fx.stop_consumed(SR) < SR
    assert fx.synth_snare(1000).shape == (2, 1000)


def test_balance_lifts_quiet_parts(song):
    """La intro (solo melodía) no puede quedar mucho más baja que el tema completo."""
    t = make_track(song)
    p = R.replace(R.default_params(t, "Live Mashup (como tus ejemplos)"), intro_drums="none")
    on = R.render(t, p, master=False)
    off = R.render(t, R.replace(p, balance=False), master=False)

    def part(r, kind):
        s = next(s for s in r.sections if s.kind == kind)
        o = int(s.out_start * SR)
        return r.audio[:, o:o + int(s.length * SR)]
    full = AU.lufs(part(on, R.FULL))
    assert AU.lufs(part(on, R.INTRO)) > AU.lufs(part(off, R.INTRO)) + 1
    assert AU.lufs(part(on, R.INTRO)) >= full - 5.5
    # el tema completo no se toca
    assert abs(AU.lufs(part(off, R.FULL)) - full) < 0.1


def test_instrumental_and_short_songs():
    """Un instrumental avisa de que no hay voz; una canción corta no rompe el montaje."""
    t = make_track(synth_song(vocal_bars=(0, 0)))
    assert not t.analysis.has_vocals
    r = R.render(t, R.default_params(t, "Live Mashup (como tus ejemplos)"))
    assert any("voz" in w for w in r.warnings)
    t = make_track(synth_song(bars=3, vocal_bars=(0, 2), drums_from=1))
    r = R.render(t, R.default_params(t, "Hype (con efectos)"))
    assert r.audio.shape[1] > 0 and np.isfinite(r.audio).all()


def test_export_extras(song, tmp_path):
    """A capela e instrumental: la canción entera, cada uno con su parte y en el XML."""
    from viplive import export as X
    t = make_track(song)
    p = R.default_params(t, "Hype (con efectos)")
    ex = X.extras_audio(t, p)
    mix = song[0]
    assert ex["acapella"].shape == ex["instrumental"].shape == mix.shape
    # la voz solo está en los compases 8-40: antes, el a capela está en silencio
    pre = int((song[3] + 4 * 4 * song[2]) * SR)
    assert np.abs(ex["acapella"][:, :pre]).max() < 1e-3
    assert np.abs(ex["instrumental"][:, :pre]).max() > 0.05
    o = X.ExportOptions(out_dir=str(tmp_path), ext=".wav", extras=True)
    X.export(t, p, o)
    names = sorted(f.name for f in tmp_path.iterdir())
    assert any("(Acapella)" in n for n in names) and any("(Instrumental)" in n for n in names)
    root = ET.parse(tmp_path / X.XML_NAME).getroot()
    assert len(root.find("COLLECTION").findall("TRACK")) == 3


@pytest.mark.parametrize("mode", ["half", "all"])
def test_intro_drums(song, mode):
    """Batería en la intro: suena donde toca, la intro no se descuadra y no hay clics."""
    t = make_track(song)
    p = R.replace(R.default_params(t, "Live Mashup (como tus ejemplos)"), intro_drums=mode)
    on = R.render(t, p, master=False)
    off = R.render(t, R.replace(p, intro_drums="none"), master=False)
    assert [(s.kind, s.b0, s.b1) for s in on.sections] == [(s.kind, s.b0, s.b1) for s in off.sections]
    bar = int(on.bar_len * SR)
    low = lambda x: _rms_db(fx.lowpass(x, 120))
    first_half = on.audio[:, bar:3 * bar]
    second_half = on.audio[:, 5 * bar:7 * bar]
    assert low(second_half) > low(off.audio[:, 5 * bar:7 * bar]) + 6     # se oye el bombo
    if mode == "half":
        assert low(first_half) < low(off.audio[:, bar:3 * bar]) + 1       # aún sin batería
    else:
        assert low(first_half) > low(off.audio[:, bar:3 * bar]) + 6
    # la batería se va justo cuando entra la voz
    ac = next(s for s in on.sections if s.kind == R.ACAPELLA)
    o = int(ac.out_start * SR)
    assert low(on.audio[:, o + 2048:o + bar]) < low(on.audio[:, o - bar:o - 2048]) - 6
    # sin clics en las vueltas del bucle ni al irse la batería
    from scipy.signal import butter, sosfilt
    e = np.abs(sosfilt(butter(4, 6000, "highpass", fs=SR, output="sos"), on.audio.mean(0)))
    for k in range(5, 9):                 # vueltas del bucle (hay batería) y entrada de la voz
        j = k * bar
        near = e[j - 300:j + 300].max()
        ctx = np.percentile(e[max(j - SR, 0):j + SR], 99.5) + 1e-6
        assert near / ctx < 2.5, f"clic en el compás {k} ({near / ctx:.1f}×)"


def test_extended(song, tmp_path):
    """Extended: intro con el ritmo del tema (1.er compás solo batería), la canción desde
    que canta y final instrumental; sin voz fuera de la canción y con « (Extended)»."""
    from viplive import export as X
    t = make_track(song)
    p = R.default_params(t, "Extended")
    r = R.render(t, p, master=False)
    kinds = [s.kind for s in r.sections]
    assert kinds[0] == R.BEAT_INTRO and R.FULL in kinds and kinds[-1] == R.BEAT_OUTRO
    assert r.sections[0].stems == ("drums",) and r.sections[0].b1 - r.sections[0].b0 == 1
    intro = [s for s in r.sections if s.kind == R.BEAT_INTRO]
    outro = [s for s in r.sections if s.kind == R.BEAT_OUTRO]
    full = next(s for s in r.sections if s.kind == R.FULL)
    assert sum(s.b1 - s.b0 for s in intro) == 8 and sum(s.b1 - s.b0 for s in outro) == 8
    assert full.b0 == p.start_bar and full.b1 == p.end_bar
    assert all("vocals" not in s.stems for s in intro + outro)
    # la batería del ritmo suena en la intro (la de la canción no empieza hasta el compás 12)
    bar = int(r.bar_len * SR)
    assert _rms_db(fx.lowpass(r.audio[:, 2 * bar:6 * bar], 120)) > -40
    # acaba apagándose, sin cortar en seco
    assert np.abs(r.audio[:, -64:]).max() < 0.02
    # con 0 compases se quedan la intro y el final originales
    r0 = R.render(t, R.replace(p, intro_bars=0, outro_bars=0), master=False)
    assert [(s.kind, s.b0, s.b1) for s in r0.sections] == [(R.FULL, 0, len(t.analysis.bar_times) - 1)]
    out = X.export(t, p, X.ExportOptions(out_dir=str(tmp_path), ext=".wav", write_xml=False))
    assert "(Extended)" in out.name


def test_extended_keeps_original_intro_and_also_export(song, tmp_path):
    """Si antes de la voz ya hay 8 compases con batería, el extended deja la intro del
    original; y «También la versión Extended» exporta las dos a la vez."""
    from viplive import export as X
    t = make_track(song)
    p = R.replace(R.default_params(t, "Extended"), start_bar=24)   # batería desde el 12
    secs, _ = R.make_sections(t, p)
    assert (secs[0].kind, secs[0].b0, secs[0].b1, secs[0].stems) == (R.BEAT_INTRO, 16, 24, ("mix",))
    live = R.default_params(t, "Live Mashup (como tus ejemplos)")
    X.export(t, live, X.ExportOptions(out_dir=str(tmp_path), ext=".wav", write_xml=False,
                                      also_extended=True))
    names = sorted(f.name for f in tmp_path.iterdir())
    assert len(names) == 2 and any("(Extended)" in n for n in names) \
        and any("(Live Mashup)" in n for n in names)


def synth_structured(bpm=100.0, offset=0.3):
    """Canción con estructura de radio: intro 0-8, estrofa 8-16, estribillo 16-24, estrofa
    24-32, estribillo 32-40, puente 40-48, estribillo 48-56 y final 56-64. Cada parte con
    sus acordes (el estribillo, 8 distintos); voz del 8 al 56 y batería desde el 4. Las
    etiquetas de All-In-One ponen el último estribillo un compás antes (en el 47)."""
    beat = 60 / bpm
    bars = 64
    n = int((offset + bars * 4 * beat + 1) * SR)
    t = np.arange(n) / SR
    mix, st, _, _ = synth_song(bpm, offset, bars, vocal_bars=(8, 56), drums_from=4)
    verse = [220, 246.9, 261.6, 196]
    chorus = [174.6, 196, 220, 246.9, 261.6, 293.7, 329.6, 349.2]
    bridge = [185, 207.7, 233.1, 277.2]
    other = np.zeros(n, np.float32)
    for b in range(bars):
        part = [verse, verse, chorus, verse, chorus, bridge, chorus, verse][b // 8]
        f = part[(b % 8) % len(part)]
        s, e = int((offset + b * 4 * beat) * SR), int((offset + (b + 1) * 4 * beat) * SR)
        tt = t[s:e]
        other[s:e] = 0.1 * (np.sin(2 * np.pi * f * tt) + np.sin(2 * np.pi * f * 1.25 * tt) +
                            np.sin(2 * np.pi * f * 1.5 * tt))
    st["other"] = np.stack([other, other]).astype(np.float32)
    mix = sum(st.values())
    bt = lambda b: offset + b * 4 * beat
    segs = [("intro", 0.0, bt(8)), ("verse", bt(8), bt(16)), ("chorus", bt(16), bt(24)),
            ("verse", bt(24), bt(32)), ("chorus", bt(32), bt(40)), ("bridge", bt(40), bt(47)),
            ("chorus", bt(47), bt(56)), ("outro", bt(56), bt(64))]
    tr = make_track((mix, st, beat, offset))
    tr.analysis.segments = segs
    return tr, bt


@pytest.fixture(scope="module")
def structured():
    return synth_structured()


def test_short_edit(structured, tmp_path):
    """Versión corta: intro con ritmo, estrofa 1 y estribillo 1, salto al último
    estribillo (justo en su «1», aunque la etiqueta esté un compás antes), final
    instrumental; frases cuadradas, sin clics y con « (Short Edit)»."""
    from scipy.signal import butter, sosfilt

    from viplive import export as X
    t, bt = structured
    a = t.analysis
    bar = lambda b: a.bar_at(bt(b))          # compás del análisis de un compás de la canción
    p = R.default_params(t, "Short Edit")
    r = R.render(t, p, master=False)
    kinds = [s.kind for s in r.sections]
    assert kinds[0] == R.BEAT_INTRO and kinds[-1] == R.BEAT_OUTRO
    full = next(s for s in r.sections if s.kind == R.FULL)
    hook = next(s for s in r.sections if s.kind == R.LAST_HOOK)
    assert (full.b0, full.b1) == (bar(8), bar(24))          # estrofa 1 + estribillo 1
    assert (hook.b0, hook.b1) == (bar(48), bar(56))         # el último estribillo, en su «1»
    intro = [s for s in r.sections if s.kind == R.BEAT_INTRO]
    outro = [s for s in r.sections if s.kind == R.BEAT_OUTRO]
    assert sum(s.b1 - s.b0 for s in intro) == 8 and sum(s.b1 - s.b0 for s in outro) == 8
    assert all("vocals" not in s.stems for s in intro + outro)
    # todas las partes en frases de 4 compases y más corta que el original
    for s in r.sections:
        if s.kind != R.BEAT_INTRO or s is intro[0]:
            k = s.out_start / r.bar_len
            assert abs(k - round(k)) < 1e-6
    assert round(hook.out_start / r.bar_len) % 4 == 0
    assert r.audio.shape[1] < t.mix.shape[1]
    assert any(c[1] == "Último estribillo" for c in r.cues)
    # sin clics en los empalmes
    e = np.abs(sosfilt(butter(4, 6000, "highpass", fs=SR, output="sos"), r.audio.mean(0)))
    for s in r.sections[1:]:
        j = int(s.out_start * SR)
        near = e[j - 300:j + 300].max()
        ctx = np.percentile(e[max(j - SR, 0):j + SR], 99.5) + 1e-6
        assert near / ctx < 2.5, f"clic en {s.kind} ({near / ctx:.1f}×)"
    # acaba apagándose
    assert np.abs(r.audio[:, -64:]).max() < 0.02
    out = X.export(t, p, X.ExportOptions(out_dir=str(tmp_path), ext=".wav", write_xml=False))
    assert "(Short Edit)" in out.name


def test_short_edit_choruses(structured):
    """Con 1 estribillo, de la estrofa 1 al último; con 3, solo se quita el puente; sin
    estribillos conocidos no hay salto (y se avisa)."""
    t, bt = structured
    a = t.analysis
    bar = lambda b: a.bar_at(bt(b))
    base = R.default_params(t, "Short Edit")
    spans = lambda p: [(s.kind, s.b0, s.b1) for s in R.make_sections(t, p)[0]
                       if s.kind in (R.FULL, R.LAST_HOOK)]
    assert spans(R.replace(base, choruses=1)) == [(R.FULL, bar(8), bar(16)),
                                                  (R.LAST_HOOK, bar(48), bar(56))]
    assert spans(R.replace(base, choruses=3)) == [(R.FULL, bar(8), bar(40)),
                                                  (R.LAST_HOOK, bar(48), bar(56))]
    # sin intro ni final: empieza cantando y acaba con el último estribillo
    r = R.render(t, R.replace(base, intro_bars=0, outro_bars=0), master=False)
    assert [s.kind for s in r.sections] == [R.FULL, R.LAST_HOOK]
    assert np.abs(r.audio[:, -64:]).max() < 0.02
    # sin partes de All-In-One ni estribillos: solo se acortan la intro y el final
    segs = a.segments
    try:
        a.segments = []
        secs, warn = R.make_sections(t, base)
        assert R.LAST_HOOK not in [s.kind for s in secs] and warn
    finally:
        a.segments = segs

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
    if R.keeps_level(p):
        # extended, corta y open show: al volumen del original (lo nuevo, como mucho a
        # su pico; el tema, intacto)
        assert np.abs(r.audio).max() <= np.abs(t.mix).max() * 1.05 + 1e-3
    else:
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
    # E = Intro (compás 1), A = Entra el tema; una sola memory cue, en el compás 1
    assert {m.get("Num"): m.get("Name") for m in hot} == {"4": "Intro", "0": "Entra el tema"}
    assert len(mem) == 1 and mem[0].get("Start") == "0.025"
    live = root.find("PLAYLISTS/NODE/NODE[@Name='VipLive']/NODE[@Name='LIVE']")
    assert live.get("Entries") == "1"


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


@pytest.mark.parametrize("ending", ["echo", "reverb"])
def test_outro_cut_without_click(song, ending):
    """El final a capela con eco o reverb corta la voz en la línea de compás: si la voz
    sigue sonando ahí, se funde en 6 ms (antes, un clic justo antes de la cola)."""
    t = make_track(song)
    t.stems = dict(t.stems)
    v = np.zeros_like(t.stems["vocals"])                # una voz limpia (un tono)
    bt = t.analysis.bar_times
    a0, a1 = int(bt[8] * SR), int(bt[40] * SR)
    v[:, a0:a1] = 0.2 * np.sin(2 * np.pi * 300 * np.arange(a1 - a0) / SR)
    t.stems["vocals"] = v
    p = R.replace(R.default_params(t, "Live Mashup (como tus ejemplos)"), ending=ending,
                  end_bar=36, vocal_space=0.0)        # la voz sigue hasta el compás 40
    r = R.render(t, p, master=False)
    o = next(s for s in r.sections if s.kind == R.OUTRO)
    e = int(round((o.out_start + o.length) * SR))
    d = np.abs(np.diff(r.audio.mean(0)))
    jump = d[e - 130:e + 130].max()
    ctx = d[e - int(0.06 * SR):e - int(0.02 * SR)].max()
    assert jump < 2 * ctx, f"clic al cortar la voz ({jump:.3f} frente a {ctx:.3f})"


def test_no_click_at_the_very_end(song):
    """Si la versión acaba con el final del tema (sin final a capela), el último trozo se
    funde: el archivo no acaba en seco aunque el original lo haga."""
    t = make_track(song)
    e = int(t.analysis.bar_times[-1] * SR)
    t.mix = np.pad(t.mix, ((0, 0), (0, max(e + SR - t.mix.shape[1], 0))))
    t.mix[:, e - 3 * SR:] = 0.3                         # el original sigue sonando
    r = R.render(t, R.default_params(t, "Solo entrada a capela"), master=False)
    assert np.abs(r.audio[:, -8:]).max() < 0.02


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


def test_intro_drums_until_the_voice_sings(song):
    """Si la voz empieza tarde en su primer compás (aquí en el 3.er pulso) y ahí no suena
    nada más, la batería de la intro sigue hasta que canta y se va: antes quedaban dos
    pulsos en silencio al entrar la voz."""
    t = make_track(song)
    bt = t.analysis.bar_times
    beat = t.analysis.grid.beat
    v0 = bt[t.analysis.first_vocal_bar]
    a0, a1 = int(v0 * SR), int((v0 + 2 * beat) * SR)
    t.stems = {k: v.copy() for k, v in t.stems.items()}
    for k in ("vocals", "other"):
        t.stems[k][:, a0:a1] = 0
    t.mix = sum(t.stems.values())
    p = R.default_params(t, "Live Mashup (como tus ejemplos)")
    assert p.intro_drums == "half" and p.drums_out == 0
    r = R.render(t, p, master=False)
    ac = next(s for s in r.sections if s.kind == R.ACAPELLA)
    o = int(ac.out_start * SR)
    b = int(beat * SR)
    low = lambda x: _rms_db(fx.lowpass(x, 120))
    before = low(r.audio[:, o - 2 * b:o])
    gap = low(r.audio[:, o + 400:o + 2 * b - 2000])
    sung = low(r.audio[:, o + 2 * b + 2000:o + 4 * b])
    assert gap > before - 3, (before, gap)          # la batería sigue en esos dos pulsos
    assert sung < before - 12, (before, sung)       # y se va cuando canta (entrada seca)


@pytest.mark.parametrize("preset", ["Live Mashup (como tus ejemplos)", "Extended"])
def test_own_intro_does_not_start_silent(song, preset):
    """Si la intro original empieza en un compás que casi no suena (el compás 0 suele
    empezar antes que el archivo), en su lugar va el de 4 compases después: la versión
    no empieza con segundos de silencio. Sigue durando 8 compases."""
    t = make_track(song)
    bt = t.analysis.bar_times
    sb = 9 if preset == "Extended" else t.analysis.first_vocal_bar
    b0 = sb - 8
    t.stems = {k: v.copy() for k, v in t.stems.items()}
    t.stems["drums"][:, :int(bt[sb] * SR)] = t.stems["drums"][:, int(bt[12] * SR):
                                                               int(bt[12] * SR) + int(bt[sb] * SR)]
    beat = int(t.analysis.grid.beat * SR)
    for v in t.stems.values():                            # el 1.er compás de la intro: mudo
        v[:, :int(bt[b0] * SR) + 3 * beat] = 0            # salvo su último pulso
    t.mix = sum(t.stems.values())
    p = R.replace(R.default_params(t, preset), start_bar=sb)
    r = R.render(t, p, master=False)
    intro = [s for s in r.sections if s.kind in (R.INTRO, R.BEAT_INTRO)]
    assert intro[0].note == "intro original" and intro[0].b0 == b0 + 4
    assert sum(s.b1 - s.b0 for s in intro) == 8
    assert _rms_db(r.audio[:, 400:2 * beat]) > -45


def test_extended(song, tmp_path):
    """Extended: intro con el ritmo del tema (todo con batería, bajo y melodía, sin
    compás de batería sola), la canción desde que canta hasta su propio final; sin voz
    en la intro y con « (Extended)». Con outro_bars > 0, el final instrumental de antes."""
    from viplive import export as X
    t = make_track(song)
    nb = len(t.analysis.bar_times) - 1
    p = R.default_params(t, "Extended")
    assert p.outro_bars == 0
    r = R.render(t, p, master=False)
    kinds = [s.kind for s in r.sections]
    assert kinds[0] == R.BEAT_INTRO and R.FULL in kinds and kinds[-1] == R.FULL
    intro = [s for s in r.sections if s.kind == R.BEAT_INTRO]
    assert all(s.stems == R.INSTRUMENTAL for s in intro)
    full = [s for s in r.sections if s.kind == R.FULL]
    assert sum(s.b1 - s.b0 for s in intro) == 8
    assert full[0].b0 == p.start_bar and full[-1].b1 == nb       # hasta su final
    assert all("vocals" not in s.stems for s in intro)
    # final de DJ (como antes): la canción hasta que acaba la voz y 8 de instrumental
    r8 = R.render(t, R.replace(p, outro_bars=8), master=False)
    outro = [s for s in r8.sections if s.kind == R.BEAT_OUTRO]
    full8 = next(s for s in r8.sections if s.kind == R.FULL)
    assert sum(s.b1 - s.b0 for s in outro) == 8 and r8.sections[-1].kind == R.BEAT_OUTRO
    assert full8.b0 == p.start_bar and full8.b1 == p.end_bar
    assert all("vocals" not in s.stems for s in outro)
    assert np.abs(r8.audio[:, -64:]).max() < 0.02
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


def test_beat_outro_loops_bars_with_drums(song):
    """Final instrumental: si al acabar la voz el tema ya se está apagando (aquí la
    batería se va 4 compases antes), el bucle sale de los últimos compases con batería,
    no de los que ya no la tienen (antes el final quedaba con huecos o mudo)."""
    t = make_track(song)
    bt = t.analysis.bar_times
    a0 = int(bt[36] * SR)
    t.stems = {k: v.copy() for k, v in t.stems.items()}
    t.stems["drums"][:, a0:] = 0
    t.mix = sum(t.stems.values())
    lev, ref = R._drum_levels(t)
    for preset in ("Extended", "Short Edit con salto"):
        p = R.replace(R.default_params(t, preset), end_bar=40, outro_bars=8)
        r = R.render(t, p, master=False)
        outro = [s for s in r.sections if s.kind == R.BEAT_OUTRO]
        assert sum(s.b1 - s.b0 for s in outro) == 8
        assert all(lev[i] > ref - 10 for s in outro for i in range(s.b0, s.b1)), \
            [(s.b0, s.b1) for s in outro]
        o0 = int(outro[0].out_start * SR)
        o1 = int((outro[-1].out_start + outro[-1].length) * SR)
        assert _rms_db(fx.lowpass(r.audio[:, o0:o1], 120)) > -40     # suena el bombo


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


# --------------------------------------------------------------------------- lo que dice el archivo

@pytest.mark.parametrize("name, bpm, key", [
    ("Aaron Sevilla, Les Castizos - Ilusiones (Extended Mix) [123] [2B].mp3", 123, "2B"),
    ("Chantaje (F3LY Live Mashup) [102 Bpm] [1A].mp3", 102, "1A"),
    ("Paquito El Chocolatero (F3LY Extended) [116 Bpm].mp3", 116, None),
    ("Fanatica Sensual (Open Show) (Extende Latino) 82 Bpm.mp3", 82, None),
    ("Conmigo (Javi Aguilar Extended 110Bpm).mp3", 110, None),
    ("(12B) UNA HOE (Urban Zone Live Mashup).mp3", None, "12B"),
    ("(10A) BbY WOW (Urban Zone Live Mashup).mp3", None, "10A"),
    ("Te Como la Cara (Live Mashup) [81] [10B].mp3", 81, "10B"),
    ("(9A) El Alfa Remix x Hugel - Panti Colale 2.0 x Tik Tak (Complet Edit 127Bpm).wav.m4a",
     127, "9A"),
    ("Aprendiendo el sexo (Ivanmi Hype Intro) (100bpm).mp3", 100, None),
    ("Caviar x Percocet Remix (Ivanmi Mashup) (125 BPM).mp3", 125, None),
    ("Killy_Gypsy_X_Mueve_Ese_Culo_Lewis_Menez_Mashup_Edit_147_Bpm (1).mp3", 147, None),
    ("No Ando Solo x Suave Remix (Arba Mashup) 130bpm.mp3.mp3", 130, None),
    ("Tito El Bambino, Randy - Siente El Boom (Latin Box Extended) 95.mp3", 95, None),
    ("Papa Dios Me Dijo ( Intro DannySapy EXCLUSICO) Secreto el Biberon - 120BPM.mp3", 120, None),
    ("Tu Principe X Camuflaje Remix - 94 Bpm (Nicoguerra Mashup) 2.mp3", 94, None),
    ("La Chapa Que Vibran (Try it Mashup ) [Dembow] [128] [3B].mp3", 128, "3B"),
    ("Bad Bunny - Solo De Mi X Eoo (90 102 Arba Mashup) 90 Bpm.mp3", 90, None),
    ("La Purga (Intro Halloween 2026 Vacio) [100 Bpm].mp3", 100, None),
    ("8A - 128 - Artista - Tema.mp3", 128, "8A"),
    ("11A - Artista - Tema.mp3", None, "11A"),
    ("Tema (Edit) [Ebm].mp3", None, "2A"),
    ("Tema (Edit) [F#m] [96].mp3", 96, "11A"),
    # trampas: no son ni BPM ni tonalidad
    ("127. Open Show Halloween - El Alfa X Bulin 47 - Panti Colale 2.0 X Dame Hombro.m4a",
     None, None),
    ("01 REC-2026-05-18.wav", None, None),
    ("Nyno Vargas, Los Yakis - Saca La Botella 2.0 (Juanmi Sanchez Extended).mp3", None, None),
    ("Master V4_SEXO Y SUDOR - Caldey & Kito 44khz 16.wav", None, None),
    ("CLASSY 101 master low riser (encuentra la diferencia) .wav", None, None),
    ("Hot In This X Niggas In Paris (Dle Mashup) 1.mp3", None, None),
    ("Boooom Bass Bbmin (3).mp3", None, None),
    ("Rels B X Charly Black - Tu Vas Sin X Party Animal.mp3", None, None),
    ("Grandes Exitos Vol 2 (Remastered 2019).mp3", None, None),
    ("Tema (Remix) (C).mp3", None, None),
    ("Blink 182 - All The Small Things.mp3", None, None),
    # rangos y transiciones: el tempo cambia, no hay un BPM único
    ("Si Te Pillara x LA GRACIOSA (Try It Mashup 100-110Bpm).mp3", None, None),
    ("Mas Cara X Muevelo (Nicoguerra Mashup 100 - 118 Bpm) 2.mp3", None, None),
    ("Vamo a Dar una Vuelta (Danny Sapy Remix Transicion) (130-86BPM).mp3", None, None),
    ("Color Caramelo X CALENTON  (Hector Andreu Mashup) 134-100.mp3", None, None),
    ("Cuando No Era Cantante Vs Es Un Secreto (Murper 90-95 Transition).mp3", None, None),
    # dos valores distintos: no fiarse
    ("Tema [128] [2A] (Edit 100 Bpm) [5B].mp3", None, None),
])
def test_file_name_hints(name, bpm, key):
    from viplive import filehints as FH
    assert FH.name_bpm(name) == bpm
    k = FH.name_key(name)
    assert (A.parse_key_tag(k)[1] if k else None) == key


def test_file_tag_hints():
    from viplive import filehints as FH
    assert FH.tag_key("11A") == ("F#m", "11A")
    assert FH.tag_key("Ebm") == ("Ebm", "2A")
    assert FH.tag_key("D#m") == ("Ebm", "2A")
    assert FH.tag_key("08A") == ("Am", "8A")
    assert FH.tag_key("11A/F#m")[1] == "11A"
    assert FH.tag_key("1m")[1] == "8A" and FH.tag_key("1d")[1] == "8B"   # Open Key
    assert FH.tag_key("7m")[1] == "2A"
    assert FH.tag_key("Bbmin")[1] == "3A" and FH.tag_key("A minor")[1] == "8A"
    assert FH.tag_key("") is None and FH.tag_key("13A") is None and FH.tag_key("11A/5B") is None
    assert FH.tag_bpm("82.000000") == 82 and FH.tag_bpm("146.09") == 146.09
    assert FH.tag_bpm(128) == 128 and FH.tag_bpm("0") is None and FH.tag_bpm("abc") is None
    # la etiqueta manda; el nombre completa el BPM si dice otra cosa
    h = FH.gather("Tema [128] [2B].mp3", key_tag="Ebm", bpm_tag="64")
    assert (h.camelot, h.key_source) == ("2A", "etiqueta")
    assert h.bpms == [(64.0, "etiqueta"), (128.0, "nombre")]
    h = FH.gather("Tema [128] [2B].mp3")
    assert (h.key, h.camelot, h.key_source, h.bpms) == ("F#", "2B", "nombre", [(128.0, "nombre")])
    h = FH.gather("Tema.mp3", key_tag="raro", bpm_tag=None)
    assert h.camelot is None and h.bpms == []


def _plain_analysis(bpm=75.0, t0=0.4, source="auto", dur=200.0):
    g = A.Grid(bpm, t0, source)
    a = A.Analysis(version=A.ANALYSIS_VERSION, duration=dur, grid=g, auto_grid=A.Grid(bpm, t0),
                   rb_grid=None, rb_dynamic=False, key="C", camelot="8B", key_from_tags=False,
                   tempo_variable=False, tempo_range=(74.5, 75.5), segments=[], hooks=[],
                   vocal_env=[0.0] * int(dur / A.ENV_STEP))
    a.rebuild_bars()
    return a


def test_octave_factor():
    assert A.octave_factor(75.0, 150) == 2 and A.octave_factor(150.0, 75.5) is None
    # partir o doblar fuera de 76–152 no vale (un trap a 140 etiquetado «70» sigue a 140),
    # salvo sin plegar
    assert A.octave_factor(140.0, 70) is None and A.octave_factor(140.0, 70, fold=False) == 0.5
    assert A.octave_factor(100.0, 50) is None and A.octave_factor(152.0, 76) == 0.5
    assert A.octave_factor(119.95, 120) == 1 and A.octave_factor(88.0, 81) is None
    assert A.octave_factor(103.0, 80) is None and A.octave_factor(100.0, 103.5) is None
    assert A.octave_factor(100.0, None) is None


def test_file_hints_fix_half_tempo_and_key():
    from viplive import filehints as FH
    a = _plain_analysis(75.0)
    nbars = len(a.bar_times)
    h = FH.gather("Tema (Try It Mashup 150Bpm) [3B].mp3")
    A.apply_file_hints(a, h)
    assert a.grid.bpm == 150 and a.auto_grid.bpm == 150 and a.grid.t0 == 0.4
    assert a.grid.source == "auto" and a.bpm_fix == 2 and a.file_bpm == 150
    assert a.tempo_range == (149.0, 151.0)
    assert np.allclose(np.diff(a.bar_times), 1.6) and len(a.bar_times) > 1.9 * nbars
    assert (a.camelot, a.key, a.key_from_tags, a.key_source) == ("3B", "C#", True, "nombre")
    # idempotente: al volver a cargar no se dobla otra vez
    A.apply_file_hints(a, h)
    assert a.grid.bpm == 150
    # lo transitorio sobrevive a cambiar la rejilla pero no se guarda en la caché
    b = a.shift_downbeat(1)
    assert b.bpm_fix == 2 and b.key_source == "nombre"
    d = __import__("json").loads(a.to_json())
    assert "bpm_fix" not in d and "key_source" not in d and d["grid"]["bpm"] == 150
    c = A.Analysis.from_json(a.to_json())
    assert c.bpm_fix == 1.0 and c.camelot == "3B"
    # una caché de una versión más nueva con campos que no conocemos sigue cargando
    d["campo_futuro"] = 1
    assert A.Analysis.from_json(__import__("json").dumps(d)).grid.bpm == 150


def test_file_hints_respect_manual_grid_and_mismatch():
    from viplive import filehints as FH
    a = _plain_analysis(75.0, source="manual")
    A.apply_file_hints(a, FH.gather("Tema [150].mp3"))
    assert a.auto_grid.bpm == 150 and a.grid.bpm == 75 and a.grid.source == "manual"
    # el BPM del nombre no cuadra (otra versión del tema): no se toca nada
    a = _plain_analysis(103.0)
    A.apply_file_hints(a, FH.gather("AL GOLPITO (Latin Box Extended) [80] [7B].mp3"))
    assert a.grid.bpm == 103 and a.auto_grid.bpm == 103 and a.bpm_fix == 1
    assert a.file_bpm == 80 and a.camelot == "7B"
    # si cuadra a ×1 tampoco se redondea: la rejilla medida va pegada al bombo
    a = _plain_analysis(115.96)
    A.apply_file_hints(a, FH.gather("Paquito (F3LY Extended) [116 Bpm].mp3"))
    assert a.grid.bpm == 115.96 and a.file_bpm == 116
    # sin nada en el archivo se queda la tonalidad detectada (aproximada)
    a = _plain_analysis(100.0)
    A.apply_file_hints(a, FH.gather("Aitana - LAS BABYS.mp3"))
    assert (a.camelot, a.key_from_tags, a.file_bpm) == ("8B", False, None)


def test_cached_analysis_gets_file_hints(tmp_path, monkeypatch):
    """Las canciones ya analizadas (caché) también usan lo que dice el archivo, sin
    reanalizar y sin tocar una rejilla puesta a mano."""
    from viplive import separation as S
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    f = tmp_path / "Tema (Try It Mashup 150Bpm) [3B].mp3"
    f.write_bytes(b"no es audio")
    cfile = S.cache_dir(str(f), "m") / "analysis.json"
    cfile.parent.mkdir(parents=True)
    cfile.write_text(_plain_analysis(75.0).to_json())
    boom = lambda *a, **k: pytest.fail("no debería reanalizar")
    monkeypatch.setattr(A, "analyze", boom)
    a = A.load_or_analyze(str(f), None, None, "m")
    assert (a.grid.bpm, a.camelot, a.key_from_tags, a.bpm_fix) == (150, "3B", True, 2)
    cfile.write_text(_plain_analysis(75.0, source="manual").to_json())
    a = A.load_or_analyze(str(f), None, None, "m")
    assert (a.grid.bpm, a.grid.source, a.auto_grid.bpm) == (75, "manual", 150)


def test_drums_out_after_vocal_entry(song):
    """Hype: la batería de la intro sigue al entrar la voz y se apaga en 2 compases con un
    paso bajo (los agudos se van antes que el bombo), sin mover las partes ni hacer clics."""
    t = make_track(song)
    p = R.default_params(t, "Hype (con efectos)")
    assert p.drums_out == 2 and not p.intro_filter
    p = R.replace(p, build="none", impact=False)
    on = R.render(t, p, master=False)
    off = R.render(t, R.replace(p, drums_out=0), master=False)
    assert [(s.kind, s.b0, s.b1) for s in on.sections] == [(s.kind, s.b0, s.b1) for s in off.sections]
    ac = next(s for s in on.sections if s.kind == R.ACAPELLA)
    o, bar = int(ac.out_start * SR), int(on.bar_len * SR)
    low = lambda x: _rms_db(fx.lowpass(x, 120))
    extra = on.audio - off.audio                        # solo la batería que sigue
    np.testing.assert_allclose(on.audio[:, :o - 2048], off.audio[:, :o - 2048], atol=1e-5)
    b1, b2 = extra[:, o:o + bar], extra[:, o + bar:o + 2 * bar]
    assert low(b1) > low(off.audio[:, o:o + bar]) + 6          # el bombo sigue sonando
    assert low(b1) > low(b2) + 4                               # y se va apagando
    assert np.abs(extra[:, o + 2 * bar + 1024:]).max() < 1e-4  # a los 2 compases, nada
    hi = lambda x: _rms_db(fx.highpass(x, 3000))
    assert hi(b2) - low(b2) < hi(b1) - low(b1) - 6             # se cierra un paso bajo
    from scipy.signal import butter, sosfilt
    e = np.abs(sosfilt(butter(4, 6000, "highpass", fs=SR, output="sos"), on.audio.mean(0)))
    for j in (o, o + 2 * bar):
        near = e[j - 300:j + 300].max()
        ctx = np.percentile(e[max(j - SR, 0):j + SR], 99.5) + 1e-6
        assert near / ctx < 2.5, f"clic en {j / SR:.2f} s ({near / ctx:.1f}×)"
    # con una parte a capela corta, la batería no llega a la preparación del tema
    short = R.replace(p, acapella_bars=2)
    secs, _ = R.make_sections(t, short)
    assert R.drums_out_bars(secs, short) == 1


def test_roll_crescendo():
    """El redoble casi no se oye al principio y crece al final, como en las referencias."""
    drums = synth_song()[1]["drums"]
    beat, n = 0.6, int(8 * 0.6 * SR)
    r = fx.drum_roll(drums[:, int(0.3 * SR):int(0.3 * SR) + n], beat, n)
    q = n // 4
    assert _rms_db(r[:, -q:]) > _rms_db(r[:, :2 * q]) + 15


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
    p = R.default_params(t, "Short Edit con salto")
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
    base = R.default_params(t, "Short Edit con salto")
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


def test_wave_zoom_resolution_and_grid(song):
    """La onda guarda detalle para el zoom (unas 345 columnas por segundo), la vista
    junta columnas con el máximo y la rejilla de compases cae donde toca."""
    pytest.importorskip("PySide6")
    from viplive import waveitem, workers
    t = make_track(song)
    r = R.render(t, R.default_params(t, "Live Mashup (como tus ejemplos)"))
    b = workers.band_peaks(r.audio)
    dur = r.audio.shape[1] / SR
    assert b.shape[0] == 3 and b.dtype == np.float32
    assert abs(b.shape[1] / workers.PEAK_RATE - dur) < 0.05
    assert 0 <= b.min() and b.max() <= 1

    # compases de la versión: empiezan en cada parte y van de compás en compás
    bars = workers.bar_grid(t.analysis.bar_times, r.sections)
    for s in r.sections:
        assert np.min(np.abs(bars - s.out_start)) < 1e-3
    assert np.allclose(np.diff(bars), r.bar_len, atol=0.02)

    waveitem.set_wave(b, workers.PEAK_RATE, bars)
    pad = waveitem.BANDS["data"]
    # vista entera: cada columna es el máximo de su tramo
    v = waveitem.column_peaks(pad, workers.PEAK_RATE, 0, dur, 100)
    k = b.shape[1] / 100
    assert np.isclose(v[0, 10], b[0, int(10 * k):int(11 * k)].max(), atol=1e-6)
    # fuera de la canción no hay onda
    assert waveitem.column_peaks(pad, workers.PEAK_RATE, -10, -5, 50).max() == 0

    # 4 compases en 800 px: se ve la rejilla justo en el compás
    t0 = bars[10] - 0.5
    img = waveitem.render_rgba(t0, t0 + 4 * r.bar_len, 800, 100, 1.0)
    assert img.shape == (100, 800)
    x = int(round(0.5 / (4 * r.bar_len) * 800))
    rgba = img.view(np.uint8).reshape(100, 800, 4)
    assert rgba[2, x, 3] > 0                       # arriba, donde no llega la onda
    assert rgba[2, x + 40, 3] == 0
    # toda la canción en 800 px: sin rejilla (no cabe)
    img = waveitem.render_rgba(0, dur, 800, 100, 1.0)
    waveitem.set_wave(b, workers.PEAK_RATE, None)
    assert np.array_equal(img, waveitem.render_rgba(0, dur, 800, 100, 1.0))


def test_no_silent_gap_after_intro(song):
    """Si la parte que sigue a la intro empieza con silencio en el original (el compás 1
    del archivo suele traer un respiro), la intro sigue sonando hasta que entra la música:
    nada de hueco vacío después de la intro."""
    t = make_track(song)
    bt = t.analysis.bar_times
    beat = t.analysis.grid.beat
    # el compás 12 del original empieza con dos pulsos en silencio
    a0, a1 = int(bt[12] * SR), int((bt[12] + 2 * beat) * SR)
    t.mix = t.mix.copy(); t.mix[:, a0:a1] = 0
    t.stems = {k: v.copy() for k, v in t.stems.items()}
    for v in t.stems.values():
        v[:, a0:a1] = 0
    for preset in ("Extended", "Live Mashup (como tus ejemplos)"):
        p = R.replace(R.default_params(t, preset), start_bar=12)
        r = R.render(t, p, master=False)
        nxt = next(s for s in r.sections if s.kind in (R.FULL, R.ACAPELLA))
        o = int(nxt.out_start * SR)
        for k in range(2):        # los dos pulsos que en el original son silencio
            seg = r.audio[:, o + int(k * beat * SR) + 400:o + int((k + 1) * beat * SR) - 400]
            assert _rms_db(seg) > -45, (preset, k, _rms_db(seg))
        assert R._silent_head(np.zeros((2, SR), np.float32)) == SR


def test_no_silent_bar_after_intro(song):
    """La versión corta y la extended pueden empezar la canción en un compás que no suena
    (el compás 0 suele empezar antes que el archivo): antes quedaba un compás entero en
    silencio tras la intro; ahora la intro sigue sonando hasta que entra la música."""
    t = make_track(song)
    bt = t.analysis.bar_times
    beat = t.analysis.grid.beat
    a0, a1 = int(bt[12] * SR), int(bt[13] * SR)
    t.mix = t.mix.copy(); t.mix[:, a0:a1] = 0
    t.stems = {k: v.copy() for k, v in t.stems.items()}
    for v in t.stems.values():
        v[:, a0:a1] = 0
    for preset in ("Extended", "Short Edit"):
        p = R.replace(R.default_params(t, preset), start_bar=12)
        r = R.render(t, p, master=False)
        nxt = next(s for s in r.sections if s.kind == R.FULL)
        o = int(nxt.out_start * SR)
        for k in range(4):        # el compás entero, que en el original es silencio
            seg = r.audio[:, o + int(k * beat * SR) + 400:o + int((k + 1) * beat * SR) - 400]
            assert _rms_db(seg) > -45, (preset, k, _rms_db(seg))


def test_voice_alone_at_entry(song):
    """Hype: al entrar la voz suena sola un compás (sin melodía ni bajo), como en las
    Hype Intro de referencia; con 0 no cambia nada."""
    t = make_track(song)
    p = R.default_params(t, "Hype (con efectos)")
    assert p.voice_alone == 1 and not p.impact and not p.intro_filter
    secs, _ = R.make_sections(t, p)
    acap = [s for s in secs if s.kind == R.ACAPELLA]
    assert acap[0].stems == ("vocals",) and acap[0].b1 - acap[0].b0 == 1
    assert acap[1].b0 == acap[0].b1 and "other" in acap[1].stems
    secs0, _ = R.make_sections(t, R.replace(p, voice_alone=0))
    assert all(s.stems != ("vocals",) for s in secs0 if s.kind == R.ACAPELLA)
    r = R.render(t, p, master=False)
    assert np.isfinite(r.audio).all()


def test_voice_alone_bar_without_melody_fill(song):
    """Hype («voz sola»): si la voz empieza tarde en su compás, el relleno de huecos no
    deja la melodía de la intro sonando hasta que canta (en la voz sola la melodía se
    va en la línea de compás); lo que sigue es la batería de drums_out, sin hueco."""
    from scipy.signal import butter, sosfilt
    t = make_track(song)
    bt = t.analysis.bar_times
    beat = t.analysis.grid.beat
    v0 = bt[t.analysis.first_vocal_bar]
    a0, a1 = int(v0 * SR), int((v0 + 2 * beat) * SR)
    t.stems = {k: v.copy() for k, v in t.stems.items()}
    for k in ("vocals", "other"):
        t.stems[k][:, a0:a1] = 0
    t.mix = sum(t.stems.values())
    p = R.default_params(t, "Hype (con efectos)")
    assert p.voice_alone == 1 and p.drums_out > 0
    r = R.render(t, p, master=False)
    s = next(s for s in r.sections if s.stems == ("vocals",))
    o, b = int(s.out_start * SR), int(beat * SR)
    band = lambda x: _rms_db(sosfilt(butter(4, [180, 400], "bandpass", fs=SR, output="sos"), x))
    intro = band(r.audio[:, o - 2 * b:o - 400])
    alone = band(r.audio[:, o + 1500:o + 2 * b - 400])
    assert alone < intro - 20, (intro, alone)                  # la melodía ya no suena
    assert _rms_db(r.audio[:, o + 400:o + 2 * b - 400]) > -35  # pero no hay hueco (batería)


def test_first_kick_keeps_its_attack(song):
    """El compás 1 empieza en el inicio del ataque del bombo: el fundido del principio es
    de 0,7 ms y no le quita pegada al primer golpe (con 6 ms perdía unos 3,5 dB en sus
    primeros 6 ms)."""
    t = make_track(song)
    r = R.render(t, R.default_params(t, "Short Edit con salto"), master=False)
    s0 = r.sections[0]
    assert s0.stems == ("drums",)                        # «batería sola»: el golpe tal cual
    a = int(round(s0.src_start * SR))
    ref = _rms_db(t.stems["drums"][:, a:a + 256])
    first = _rms_db(r.audio[:, :256])
    assert first > ref - 0.5, (first, ref)
    assert np.abs(r.audio[:, 0]).max() < 1e-3             # y empieza desde 0 (sin clic)


def test_far_tempo_warning_uses_comma():
    """El aviso de BPM fuera de alcance lleva coma decimal, como el resto de la app."""
    a = _plain_analysis(98.0)
    w = R.tempo_warnings(a, R.LiveParams(target_bpm=112.64))
    assert w and w[0].startswith("112,64 BPM queda muy lejos"), w
    w = R.tempo_warnings(a, R.LiveParams(target_bpm=120.0))
    assert w[0].startswith("120 BPM"), w


def test_melody_loop_intro_does_not_start_silent(song):
    """Si la voz entra ya en el primer compás y ahí la melodía no suena (el compás 0
    suele empezar antes que el archivo), la intro «melodía en bucle» sale de 4 compases
    después: la versión no empieza en silencio."""
    t = make_track(song)
    bt = t.analysis.bar_times
    sb = t.analysis.first_vocal_bar
    t.stems = {k: v.copy() for k, v in t.stems.items()}
    t.stems["other"][:, int(bt[sb] * SR):int(bt[sb + 1] * SR)] = 0
    t.mix = sum(t.stems.values())
    p = R.replace(R.default_params(t, "Live Mashup (como tus ejemplos)"), intro_drums="none")
    secs, _ = R.make_sections(t, R.replace(p, start_bar=sb))
    intro = [s for s in secs if s.kind == R.INTRO]
    if intro[0].note == "intro original":          # (con intro propia no aplica)
        p = R.replace(p, intro_bars=sb + 1)
        secs, _ = R.make_sections(t, p)
        intro = [s for s in secs if s.kind == R.INTRO]
    assert intro[0].note == "melodía en bucle" and intro[0].b0 == sb + 4
    r = R.render(t, p, master=False)
    beat = int(t.analysis.grid.beat * SR)
    assert _rms_db(r.audio[:, 400:2 * beat]) > -45

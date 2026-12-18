"""Extended y Corta como las de las pools (lo medido en el USB del DJ), dónde empieza a
cantar y el volumen del original. Audio sintético (sin modelos)."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402
from viplive import partdrag as PD  # noqa: E402

from test_core import make_track, synth_song, synth_structured  # noqa: E402

SR = AU.SR


@pytest.fixture(scope="module")
def structured():
    return synth_structured()


def _with_drums_cut(t, bt, b0, b1=None):
    """La misma canción sin batería entre los compases b0 y b1 de la canción."""
    t2 = replace(t, stems={k: v.copy() for k, v in t.stems.items()}, _loud={})
    a0 = int(bt(b0) * SR)
    a1 = int(bt(b1) * SR) if b1 is not None else None
    t2.stems["drums"][:, a0:a1] = 0
    t2.mix = sum(t2.stems.values())
    return t2


# --------------------------------------------------------------------------- extended

def test_extended_pro_recipe(structured):
    """8 compases de intro con el instrumental (batería, bajo y melodía) de un estribillo,
    sin compás de batería sola; la voz entra en el compás 8 como en el original y la
    canción sigue entera hasta su propio final (sin final de DJ)."""
    t, bt = structured
    a = t.analysis
    nb = len(a.bar_times) - 1
    p = R.default_params(t, "Extended")
    assert p.outro_bars == 0 and p.start_bar == a.first_vocal_bar
    secs, _ = R.make_sections(t, p)
    intro = [s for s in secs if s.kind == R.BEAT_INTRO]
    assert sum(s.b1 - s.b0 for s in intro) == 8
    assert all(s.stems == R.INSTRUMENTAL for s in intro)          # nada de batería sola
    runs = R.chorus_runs(a)
    assert all(any(r[0] <= s.b0 and s.b1 <= r[1] for r in runs) for s in intro)
    assert intro[0].b0 >= a.bar_at(bt(40))                         # del último estribillo
    body = [s for s in secs if s.kind != R.BEAT_INTRO]
    assert [(s.kind, s.b0, s.b1) for s in body] == [(R.FULL, p.start_bar, nb)]
    r = R.render(t, p, master=False)
    full = next(s for s in r.sections if s.kind == R.FULL)
    assert round(full.out_start / r.bar_len) == 8                  # la voz en el compás 8
    # dura lo que el original menos lo que había antes de la voz, más 8 compases
    dur = r.audio.shape[1] / SR
    assert dur == pytest.approx(a.bar_times[nb] - a.bar_times[p.start_bar] + 8 * r.bar_len,
                                abs=r.bar_len / 2)


def test_extended_adds_beat_only_when_ending_has_no_drums(structured):
    """Si tras la última voz quedan menos de 4 compases con batería, se repiten 4 de
    ritmo justo después (en la frase) y sigue el final propio del tema; si hay batería
    de sobra, nada."""
    t, bt = structured
    nb = len(t.analysis.bar_times) - 1
    secs, _ = R.make_sections(t, R.default_params(t, "Extended"))
    assert R.BEAT_OUTRO not in [s.kind for s in secs]
    t2 = _with_drums_cut(t, bt, 57)            # la voz acaba en el 56: queda 1 compás con batería
    a = t2.analysis
    p = R.default_params(t2, "Extended")
    secs, _ = R.make_sections(t2, p)
    kinds = [(s.kind, s.b0, s.b1) for s in secs if s.kind != R.BEAT_INTRO]
    x = a.bar_at(bt(56))
    assert kinds == [(R.FULL, p.start_bar, x), (R.BEAT_OUTRO, x - 4, x), (R.FULL, x, nb)]
    loop = next(s for s in secs if s.kind == R.BEAT_OUTRO)
    assert loop.stems == R.INSTRUMENTAL
    r = R.render(t2, p, master=False)
    assert any(c[1] == "Final instrumental" for c in r.cues)
    # recortado a mano antes del final: sin bucle y se apaga
    q = replace(p, body_end=x - 8)
    secs, _ = R.make_sections(t2, q)
    assert [(s.kind, s.b1) for s in secs if s.kind != R.BEAT_INTRO] == [(R.FULL, x - 8)]
    r = R.render(t2, q, master=False)
    assert np.abs(r.audio[:, -64:]).max() < 0.02


def test_extended_edges_own_ending(structured):
    """Con el final propio, el borde derecho del tema solo se puede acortar (body_end);
    con final instrumental (outro_bars > 0) los bordes de antes."""
    t, bt = structured
    nb = len(t.analysis.bar_times) - 1
    p = R.default_params(t, "Extended")
    r = R.render(t, p, master=False)
    es = {e.id: e for e in PD.edges(r, p, t.analysis)}
    assert set(es) == {"intro_end", "tema_start", "tema_end"}
    assert es["tema_end"].hi == 0 and es["tema_end"].lo < -8
    assert es["tema_end"].apply(-4) == {"body_end": nb - 4}
    q = replace(p, **es["tema_end"].apply(-4))
    assert R.make_sections(t, q)[0][-1].b1 == nb - 4
    p8 = replace(p, outro_bars=8)
    r8 = R.render(t, p8, master=False)
    es8 = {e.id for e in PD.edges(r8, p8, t.analysis)}
    assert es8 == {"intro_end", "tema_start", "tema_end", "final_start", "final_end"}


# --------------------------------------------------------------------------- corta de pool

def test_pool_short_is_one_block(structured):
    """La corta de serie: 8 compases de batería y bajo, un bloque seguido de 28–40
    compases (sin salto) desde donde el tema está a tope, y 8 de batería y bajo."""
    t, bt = structured
    a = t.analysis
    p = R.default_params(t, "Short Edit")
    assert p.short_style == "pool"
    secs, _ = R.make_sections(t, p)
    body = [s for s in secs if s.kind in (R.FULL, R.LAST_HOOK)]
    assert len(body) == 1 and body[0].kind == R.FULL
    assert 28 <= body[0].b1 - body[0].b0 <= 40
    assert body[0].b0 == a.first_vocal_bar
    assert body[0].b1 == a.bar_at(bt(40))                 # acaba con el 2.º estribillo
    intro = [s for s in secs if s.kind == R.BEAT_INTRO]
    outro = [s for s in secs if s.kind == R.BEAT_OUTRO]
    assert sum(s.b1 - s.b0 for s in intro) == 8 and sum(s.b1 - s.b0 for s in outro) == 8
    assert all(s.stems == R.DRUMS_BASS for s in intro + outro)
    total = sum(s.b1 - s.b0 for s in secs)
    assert 44 <= total <= 56
    r = R.render(t, p, master=False)
    assert r.audio.shape[1] < 0.8 * t.mix.shape[1]
    assert np.abs(r.audio[:, -64:]).max() < 0.02


def test_pool_short_ends_before_a_break(structured):
    """El bloque acaba justo antes de una bajada (el compás siguiente pierde el bombo)."""
    t, bt = structured
    t2 = _with_drums_cut(t, bt, 44, 48)
    a = t2.analysis
    secs, _ = R.make_sections(t2, R.default_params(t2, "Short Edit"))
    body = next(s for s in secs if s.kind == R.FULL)
    assert body.b1 == a.bar_at(bt(44))


def test_jump_short_still_available(structured):
    """La corta de antes (con salto al último estribillo) sigue como estilo aparte, y el
    borde del final de lo cantado vale en las dos."""
    t, bt = structured
    p = R.default_params(t, "Short Edit con salto")
    secs, _ = R.make_sections(t, p)
    assert R.LAST_HOOK in [s.kind for s in secs]
    for name in ("Short Edit", "Short Edit con salto"):
        q = R.default_params(t, name)
        r = R.render(t, q, master=False)
        es = {e.id: e for e in PD.edges(r, q, t.analysis)}
        end = [s for s in r.sections if s.kind in (R.FULL, R.LAST_HOOK)][-1].b1
        assert es["body_end"].apply(-4) == {"body_end": end - 4}
        q2 = replace(q, **es["body_end"].apply(-4))
        assert [s for s in R.make_sections(t, q2)[0]
                if s.kind in (R.FULL, R.LAST_HOOK)][-1].b1 == end - 4


# --------------------------------------------------------------------------- dónde empieza a cantar

def _vocal_track(levels_db: dict[int, float], bars=24, bpm=100.0, offset=0.3):
    """Canción de juguete con la voz a distintos niveles por compás (dB relativos)."""
    mix, st, beat, off = synth_song(bpm, offset, bars, vocal_bars=(0, 0), drums_from=0)
    n = st["vocals"].shape[1]
    tt = np.arange(n) / SR
    v = np.zeros(n, np.float32)
    for b, db in levels_db.items():
        s, e = int((off + b * 4 * beat) * SR), int((off + (b + 1) * 4 * beat) * SR)
        v[s:e] = 0.2 * 10 ** (db / 20) * np.sin(2 * np.pi * 440 * tt[s:e])
    st["vocals"] = np.stack([v, v])
    mix = sum(st.values())
    return mix, st, beat, off


def _analysis(st, mix, beat, off, levels=True):
    g = A.Grid(bpm=60 / beat, t0=off)
    a = A.Analysis(version=A.ANALYSIS_VERSION, duration=mix.shape[1] / SR, grid=g, auto_grid=g,
                   rb_grid=None, rb_dynamic=False, key=None, camelot=None, key_from_tags=False,
                   tempo_variable=False, tempo_range=None, segments=[], hooks=[],
                   vocal_env=A.vocal_envelope(st["vocals"]),
                   vocal_db=A.vocal_levels(st["vocals"]) if levels else [])
    a.rebuild_bars()
    return a


def test_first_vocal_bar_needs_level_and_two_bars():
    """Un susurro o la sangría de otra pista (a −20 dB) no es empezar a cantar, ni un
    compás suelto: cuenta el primero de dos compases seguidos con la voz a su nivel
    (como en Columbia: −37/−20/−9/−14 dB en los compases 0–3 y la voz en el 4)."""
    lv = {1: 0.0, 2: -20.0, 3: -20.0}
    lv.update({b: 0.0 for b in range(6, 20)})
    mix, st, beat, off = _vocal_track(lv)
    a = _analysis(st, mix, beat, off)
    bar = lambda b: a.bar_at(off + b * 4 * beat)
    assert a.first_vocal_bar == bar(6)
    old = _analysis(st, mix, beat, off, levels=False)            # sin nivel: como antes
    assert old.first_vocal_bar == bar(1)
    assert a.last_vocal_bar == old.last_vocal_bar                 # el final no cambia
    assert a.last_vocal_strong == bar(19)
    assert A.vocal_bars([0.5, 0.5, 0.1], [-10.0, -30.0, -10.0], 12.0) == [True, False, False]


def test_old_analysis_gets_vocal_levels_and_keeps_manual_grid(tmp_path, monkeypatch):
    """Un análisis guardado antes (sin vocal_db) se completa al cargarlo con las pistas,
    sin volver a analizar y sin perder la rejilla puesta a mano."""
    from viplive import separation as S
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path)
    lv = {b: (-20.0 if b < 4 else 0.0) for b in range(2, 20)}
    mix, st, beat, off = _vocal_track(lv)
    song = tmp_path / "song.wav"
    song.write_bytes(b"no es audio, solo la clave de la cache")
    a = _analysis(st, mix, beat, off, levels=False)
    a = a.with_grid(A.Grid(bpm=60 / beat, t0=off + beat, source="manual"))
    old_first = a.first_vocal_bar
    d = __import__("json").loads(a.to_json())
    d.pop("vocal_db")
    d.pop("vocal_rev")
    cfile = S.cache_dir(str(song), "m") / "analysis.json"
    cfile.parent.mkdir(parents=True)
    cfile.write_text(__import__("json").dumps(d))
    monkeypatch.setattr(A, "analyze", lambda *k, **kw: pytest.fail("no debería reanalizar"))
    b = A.load_or_analyze(str(song), mix, st, "m", hints=type("H", (), {"camelot": None, "bpms": []})())
    assert b.grid.source == "manual" and b.grid.t0 == pytest.approx(off + beat)
    assert b.vocal_rev == A.VOCAL_REV and b.vocal_db
    assert b.first_vocal_bar > old_first
    saved = A.Analysis.from_json(cfile.read_text())
    assert saved.vocal_db and saved.grid.source == "manual"


# --------------------------------------------------------------------------- volumen

def test_extended_keeps_original_level(structured):
    """Extended, corta y open show: el tema suena tal cual el original (sin normalizar ni
    bajarlo con el limitador, aunque pase de 0 dBTP) y lo nuevo, como mucho al pico del
    original (entre −1 y 0 dBTP). Los live siguen con el limitador a −1 dB y LUFS."""
    t, bt = structured
    hot = replace(t, mix=t.mix * np.float32(1.4), stems={k: v * np.float32(1.4) for k, v in
                                                          t.stems.items()}, _loud={})
    tp = 20 * np.log10(AU.true_peak(hot.mix))
    assert tp > 0.5
    for name in ("Extended", "Short Edit", "Open Show"):
        p = replace(R.default_params(hot, name), lufs=-14.0)        # (se ignora)
        r = R.render(hot, p)
        body = [s for s in r.sections if s.kind == R.FULL]
        s = max(body, key=lambda s: s.length)
        o0 = int(round(s.out_start * SR)) + 4096
        a0 = int(round(s.src_start * SR)) + 4096
        n = min(int(s.length * SR) - 8192, hot.mix.shape[1] - a0, r.audio.shape[1] - o0)
        assert np.array_equal(r.audio[:, o0:o0 + n], hot.mix[:, a0:a0 + n]), name
        new = [x for x in r.sections if x.kind not in (R.FULL, R.LAST_HOOK)]
        for x in new:
            seg = r.audio[:, int(x.out_start * SR):int((x.out_start + x.length) * SR) - 2048]
            assert 20 * np.log10(AU.true_peak(seg) + 1e-9) <= 0.3, (name, x.kind)
    live = R.render(hot, R.default_params(hot, "Live Mashup (como tus ejemplos)"))
    assert np.abs(live.audio).max() <= 10 ** (-1 / 20) + 1e-3

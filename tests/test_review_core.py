"""Revisión de la lógica central: casos límite e interacciones entre funciones que se
añadieron por separado (rejilla editada, cachés, etiquetas de tonalidad, cachés en
disco a medio escribir…). Solo audio sintético: no hacen falta modelos ni Qt."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_core import make_track, synth_song  # noqa: E402
from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402

SR = 44100


@pytest.fixture(scope="module")
def song():
    return synth_song()


def test_gains_follow_grid_changes(song):
    """Los volúmenes de cada parte se guardan en el Track para no medirlos en cada
    montaje; si se cambia la rejilla (×2, mover el «1»), los mismos números de compás
    son otro trozo de audio y no puede valer lo medido antes."""
    t = make_track(song)
    p = R.default_params(t, "Live Mashup (como tus ejemplos)")
    secs, _ = R.make_sections(t, p)
    R.section_gains(t, secs, p)                       # llena la caché con la rejilla de antes
    for a2 in (t.analysis.set_bpm(t.analysis.grid.bpm * 2), t.analysis.shift_downbeat(2)):
        t.analysis = a2
        secs2, _ = R.make_sections(t, p)
        fresh = R.Track(t.path, t.mix, t.stems, a2)
        assert R.section_gains(t, secs2, p) == pytest.approx(R.section_gains(fresh, secs2, p))


def _half_write(monkeypatch):
    """Simula el disco lleno (o la app que se cierra) a mitad de escribir un archivo."""
    real = Path.write_text

    def half(self, data, *a, **k):
        real(self, data[:len(data) // 2], *a, **k)
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(Path, "write_text", half)


def test_interrupted_grid_save_keeps_previous_analysis(song, tmp_path, monkeypatch):
    """Si guardar la rejilla se corta a medias (disco lleno), analysis.json no puede
    quedar cortado: al volver a abrir la canción se perdería todo el análisis (y la
    rejilla puesta a mano) y habría que reanalizar."""
    from viplive import separation as S
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    f = tmp_path / "tema.mp3"
    f.write_bytes(b"no es audio")
    t = make_track(song)
    manual = t.analysis.shift_downbeat(1)
    S.cache_dir(str(f), "m").mkdir(parents=True)
    A.save_grid(str(f), "m", manual)
    _half_write(monkeypatch)
    with pytest.raises(OSError):
        A.save_grid(str(f), "m", manual.set_bpm(manual.grid.bpm * 2))
    monkeypatch.undo()
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(A, "analyze", lambda *a, **k: pytest.fail("no debería reanalizar"))
    from viplive.filehints import FileHints
    a = A.load_or_analyze(str(f), None, None, "m", hints=FileHints())
    assert a.grid == manual.grid


def test_broken_stem_cache_is_not_a_dead_end(tmp_path, monkeypatch):
    """Una pista separada a medio escribir (la app se cerró mientras se guardaba) no
    puede dejar la canción imposible de abrir: se descarta y se vuelve a separar."""
    import soundfile as sf

    from viplive import separation as S
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    f = tmp_path / "tema.mp3"
    f.write_bytes(b"no es audio")
    cdir = S.cache_dir(str(f), "m")
    cdir.mkdir(parents=True)
    x = np.zeros((SR, 2), np.float32)
    for s in S.STEMS:
        sf.write(cdir / f"{s}.flac", x, SR, subtype="PCM_24")
    good = (cdir / "other.flac").read_bytes()
    (cdir / "other.flac").write_bytes(good[:len(good) // 3])     # cortado
    assert S.has_stems(cdir)
    assert S.load_cached(cdir) is None
    assert not S.has_stems(cdir)                                 # se separará otra vez
    for s in S.STEMS:
        sf.write(cdir / f"{s}.flac", x, SR, subtype="PCM_24")
    st = S.load_cached(cdir)
    assert set(st) == set(S.STEMS) and st["vocals"].shape == (2, SR)


@pytest.mark.parametrize("tag,want", [
    ("A Minor", ("Am", "8A")), ("C Major", ("C", "8B")), ("F# MAJOR", ("F#", "2B")),
    ("Eb MIN", ("Ebm", "2A")), ("Cb", ("B", "1B")), ("Fb", ("E", "12B")),
    ("E#m", ("Fm", "4A")), ("B#", ("C", "8B")), ("Abm", ("Abm", "1A")),
    ("G#m", ("Abm", "1A")), ("8a", ("Am", "8A")), ("1m", ("Am", "8A")),
])
def test_key_tag_spellings(tag, want):
    """Las etiquetas de tonalidad como las escriben otros programas: «A Minor», «C
    Major» (mayúsculas) y las enarmonías raras (Cb = B, E# = F). «A Minor» se leía
    como La mayor (11B): se partía por el espacio y quedaba solo la «A»."""
    from viplive import filehints as FH
    assert A.parse_key_tag(tag) == want
    assert FH.tag_key(tag) == want


def test_no_key_without_harmony():
    """Sin nada armónico (silencio, o el resto casi inaudible que deja la separación en
    una pista de batería sola) no hay tonalidad: antes salía «C» (8B) y con ella se
    elegía el tono de un mashup o se marcaba en rekordbox."""
    rng = np.random.default_rng(0)
    assert A.detect_key(np.zeros((2, 5 * SR), np.float32)) == (None, None)
    hiss = (1e-4 * rng.standard_normal((2, 5 * SR))).astype(np.float32)
    assert A.detect_key(hiss) == (None, None)
    mix, st, beat, off = synth_song(bars=8, drums_from=0)
    assert A.detect_key(st["other"] + st["bass"])[0] is not None


def test_render_ignores_grid_change_while_rendering(song, monkeypatch):
    """Los montajes van en hilos aparte (ver, exportar, escuchar la mezcla) sobre el mismo
    Track, y al tocar el ritmo la interfaz cambia Track.analysis en ese momento. Un montaje
    a medias no puede mezclar compases de las dos rejillas: sigue con la que empezó."""
    t = make_track(song)
    p = R.default_params(t, "Hype (con efectos)")
    want = R.render(t, p, master=False)
    a0 = t.analysis
    real = R.make_sections

    def edit_meanwhile(tt, pp):
        out = real(tt, pp)
        t.analysis = a0.set_bpm(a0.grid.bpm / 2)      # el usuario pulsa ÷2 justo ahora
        return out
    monkeypatch.setattr(R, "make_sections", edit_meanwhile)
    got = R.render(t, p, master=False)
    assert got.audio.shape == want.audio.shape
    assert np.allclose(got.audio, want.audio, atol=1e-5)


def test_mashup_ignores_grid_change_while_rendering(monkeypatch):
    from test_mashup import synth_track

    from viplive import mashup as MX
    ta = synth_track(100, 44, (4, 40), [12, 28], "8A")
    tb = synth_track(94, 64, (8, 56), [16, 32, 48], "10A", offset=0.4)
    p = MX.MashParams()
    want = MX.render(ta, tb, p, master=False)
    b0 = tb.analysis
    real = MX.plan

    def edit_meanwhile(*args):
        out = real(*args)
        tb.analysis = b0.set_bpm(b0.grid.bpm / 2)
        return out
    monkeypatch.setattr(MX, "plan", edit_meanwhile)
    got = MX.render(ta, tb, p, master=False)
    assert got.audio.shape == want.audio.shape
    assert np.allclose(got.audio, want.audio, atol=1e-5)


@pytest.mark.parametrize("target", [None, 106])
def test_ab_in_the_final_tail(song, target):
    """A/B en la cola del final (el eco que sigue tras el último compás): el original
    sigue donde acaba la última parte, no en el mismo minuto de la canción."""
    pytest.importorskip("PySide6")
    from types import SimpleNamespace

    from viplive.controller import Controller
    t = make_track(song)
    r = R.render(t, R.replace(R.default_params(t, "Hype (con efectos)"), target_bpm=target))
    last = r.sections[-1]
    end = last.out_start + last.length
    assert r.audio.shape[1] / SR > end + 0.5                  # hay cola
    me = SimpleNamespace(result=r, track=t)
    v = end + 0.5
    assert Controller._v2s(me, v) == pytest.approx(last.to_src(v), abs=1e-6)


def test_save_grid_after_cache_eviction(song, tmp_path, monkeypatch):
    """La caché borra las canciones menos usadas al pasar de 8 GB (clean_cache), también
    las que siguen en la lista. Corregir luego la rejilla de una de ellas no puede fallar
    al guardar: se vuelve a crear su carpeta."""
    import shutil

    from viplive import separation as S
    from viplive.filehints import FileHints
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    f = tmp_path / "tema.mp3"
    f.write_bytes(b"no es audio")
    a = make_track(song).analysis
    S.cache_dir(str(f), "m").mkdir(parents=True)
    A.save_grid(str(f), "m", a)
    shutil.rmtree(S.cache_dir(str(f), "m"))                # la ha borrado clean_cache
    manual = a.shift_downbeat(1)
    A.save_grid(str(f), "m", manual)
    monkeypatch.setattr(A, "analyze", lambda *a, **k: pytest.fail("no debería reanalizar"))
    assert A.load_or_analyze(str(f), None, None, "m", hints=FileHints()).grid == manual.grid


def test_failed_grid_update_leaves_analysis_as_it_was(song, tmp_path, monkeypatch):
    """Si poner al día un análisis de antes falla a mitad (p. ej. en variable_grid), no
    puede quedar a medias: marcado como de la revisión nueva pero con la rejilla vieja
    (y, al guardar luego una rejilla a mano, ya nunca se pondría al día)."""
    from viplive import separation as S
    from viplive.filehints import FileHints
    mix, st, beat, off = song
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    f = tmp_path / "tema.mp3"
    f.write_bytes(b"no es audio")
    old = make_track(song).analysis
    old.grid_rev, old.kick_lead = 0, 0.0
    cfile = S.cache_dir(str(f), "m") / "analysis.json"
    cfile.parent.mkdir(parents=True)
    cfile.write_text(old.to_json())
    beats = off + beat * np.arange(int(mix.shape[1] / SR / beat) - 1)
    monkeypatch.setattr(A, "run_beat_this", lambda audio: (beats, None))
    monkeypatch.setattr(A, "variable_grid", lambda *a, **k: 1 / 0)
    got = A.load_or_analyze(str(f), mix, st, "m", hints=FileHints())
    assert got.grid_rev == 0 and got.kick_lead == 0.0 and got.refine_hits == old.refine_hits
    assert got.grid == old.grid and got.auto_grid == old.auto_grid


def test_old_rekordbox_grid_is_reread(monkeypatch):
    """Un análisis con la rejilla de rekordbox de antes (rb_rev 0) la vuelve a leer y, si
    era la elegida, la elegida pasa a ser la nueva."""
    from types import SimpleNamespace
    from viplive import analysis as A
    old = A.Grid(bpm=100.0, t0=0.5, source="rekordbox")
    a = SimpleNamespace(rb_grid=old, grid=old, auto_grid=A.Grid(bpm=100.0, t0=0.48, source="auto"),
                        rb_dynamic=False, rb_rev=0, duration=60.0, rebuilt=0)
    a.rebuild_bars = lambda: setattr(a, "rebuilt", a.rebuilt + 1)
    from viplive import rekordbox
    monkeypatch.setattr(rekordbox, "find_grid", lambda p, d: SimpleNamespace(
        bpm=100.0, first_downbeat=0.474, dynamic=False))
    assert A.refresh_rb_grid(a, "x.mp3")
    assert a.rb_rev == A.RB_REV and a.rb_grid.t0 == 0.474 and a.grid.t0 == 0.474 and a.rebuilt == 1

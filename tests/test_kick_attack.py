"""La línea de pulso cae donde empieza el golpe del bombo, no donde sube su grave.

Los bombos con barrido de tono (808, techno, reguetón) empiezan agudos y su grave
(< 200 Hz) llega 10–40 ms después: la rejilla, ajustada a la subida del grave, quedaba
tarde (≈ 30 ms en «Acid Techno y Perreo» y «Follow The Leader») y los cortes se comían
el ataque. Con audio sintético: silencio al principio, bombo con barrido y patrón
sincopado; los pulsos de beat_this se simulan (en las pruebas no hay modelos)."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import analysis as A  # noqa: E402
from viplive import arrange as R  # noqa: E402
from viplive import audio as AU  # noqa: E402

SR = AU.SR
BPM = 150.0
OFFSET = 1.737          # silencio antes del primer golpe (no cae en ningún múltiplo bonito)


def swept_kick(dur=0.25, tau=0.008):
    """Bombo de 808/techno: el tono baja de 1500 a 50 Hz en unos 20 ms (el grave llega
    tarde) y empieza en seco en la muestra 0."""
    t = np.arange(int(dur * SR)) / SR
    f = 50 + 1450 * np.exp(-t / tau)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return (np.sin(ph) * np.exp(-t / 0.12)).astype(np.float32)


def synth(bars=40, syncopated=True):
    """Bombo en cada pulso y, si `syncopated`, otro más flojo a ¾ del 2 y del 4 (como el
    dembow); charles en las corcheas a contratiempo, bajo y acordes."""
    beat = 60 / BPM
    n = int((OFFSET + bars * 4 * beat + 1) * SR)
    drums, bass, other = (np.zeros(n, np.float32) for _ in range(3))
    kick = swept_kick()
    hat = np.random.default_rng(1).standard_normal(int(0.03 * SR)) * \
        np.exp(-np.arange(int(0.03 * SR)) / (0.004 * SR)) * 0.25
    onsets = []
    for k in range(bars * 4):
        s = int(round((OFFSET + k * beat) * SR))
        drums[s:s + len(kick)] += kick * (1.0 if k % 4 == 0 else 0.8)
        onsets.append(s / SR)
        if syncopated and k % 2 == 1:
            x = int(round((OFFSET + (k + 0.75) * beat) * SR))
            drums[x:x + len(kick)] += 0.6 * kick[:min(len(kick), n - x)]
        h = int(round((OFFSET + (k + 0.5) * beat) * SR))
        drums[h:h + len(hat)] += hat
        if k % 4 == 0:
            L = int(beat * 3 * SR)
            bass[s:s + L] += 0.25 * np.sin(2 * np.pi * [55, 73.4, 65.4, 49][(k // 4) % 4] *
                                           np.arange(L) / SR)
    t = np.arange(n) / SR
    for b in range(bars):
        s, e = int((OFFSET + b * 4 * beat) * SR), int((OFFSET + (b + 1) * 4 * beat) * SR)
        f = [220, 293.7, 261.6, 196][b % 4]
        other[s:e] = 0.08 * (np.sin(2 * np.pi * f * t[s:e]) + np.sin(2 * np.pi * 1.5 * f * t[s:e]))
    st = {k: np.stack([v, v]).astype(np.float32) for k, v in
          dict(vocals=np.zeros(n, np.float32), drums=drums, bass=bass, other=other).items()}
    return sum(st.values()), st, np.array(onsets)


@pytest.fixture(scope="module")
def song():
    return synth()


def _err(t, period, ref=OFFSET):
    """Distancia (s, con signo) de una rejilla t0 + k·period al golpe más cercano."""
    return ((t - ref) / period + 0.5) % 1 * period - period / 2


def test_line_on_attack_not_on_sub(song):
    mix, st, onsets = song
    dur = mix.shape[1] / SR
    period, t0, hits, lead = A.fixed_grid(st, mix, None, dur)
    assert abs(60 / period - BPM) < 0.05 and hits >= 24
    # la subida del grave (criterio de antes) cae bastante después del golpe…
    assert _err(t0, period) > 0.010, f"grave a {_err(t0, period) * 1000:.1f} ms"
    # …y la línea, donde empieza el golpe (no en el bombo sincopado)
    line = t0 - lead
    assert abs(_err(line, period)) < 0.003, f"línea a {_err(line, period) * 1000:+.1f} ms"


def test_kick_without_sweep_barely_moves():
    """Con un bombo normal (el de test_core, sin barrido) el ajuste es de pocos ms."""
    from test_core import synth_song
    mix, st, beat, offset = synth_song()
    period, t0, _, lead = A.fixed_grid(st, mix, None, mix.shape[1] / SR)
    assert 0 <= lead < 0.006
    assert abs(_err(t0 - lead, period, offset)) < 0.003


def test_analysis_grid_xml_and_wave_use_attack(song, tmp_path, monkeypatch):
    """analyze(): la rejilla automática, las líneas de compás de la onda y el Inizio del
    XML de rekordbox caen en el inicio del golpe."""
    mix, st, onsets = song
    monkeypatch.setattr(A, "run_beat_this", lambda audio: None)
    monkeypatch.setattr(A, "run_allin1", lambda path, model: ([], None))
    a = A.analyze(str(tmp_path / "x.wav"), mix, st, "m")
    assert a.grid_rev == A.GRID_REV and a.kick_lead > 0.010
    assert abs(_err(a.grid.t0, a.grid.beat)) < 0.003
    lines = np.array(a.bar_times)               # lo que dibuja la onda (workers.bar_grid)
    inside = lines[(lines > OFFSET - 0.01) & (lines < onsets[-1])]
    assert len(inside) > 30
    assert max(abs(_err(x, a.grid.beat)) for x in inside) < 0.003
    # XML (a capela e instrumental: la canción entera con su rejilla)
    from viplive import export as X
    t = R.Track(str(tmp_path / "x.wav"), mix, st, a)
    p = R.default_params(t, "Hype (con efectos)")
    X.export_extras(t, p, X.ExportOptions(out_dir=str(tmp_path), ext=".wav"))
    for tr in ET.parse(tmp_path / X.XML_NAME).getroot().find("COLLECTION").findall("TRACK"):
        inizio = float(tr.find("TEMPO").get("Inizio"))
        lag = inizio - next(b for b in a.bar_times if b >= 0)
        assert abs(lag) < 0.002                   # wav: sin retardo del codificador
        assert abs(_err(inizio - lag, a.grid.beat)) < 0.003


def test_mark_one_snaps_to_attack(song):
    mix, st, onsets = song
    k = onsets[40]
    for guess in (k - 0.03, k + 0.02, k + 0.05):
        assert abs(A.snap_to_kick(st["drums"], guess, 0.07) - k) < 0.002


def test_kick_phase_out_of_refine_range():
    """Rejilla en los charles una semicorchea antes del bombo (¼ de pulso, más de lo que
    corrige refine_to_kicks): se corrige si beat_this lo confirma; si no, no se toca."""
    from test_core import synth_song
    mix, st, beat, offset = synth_song()
    dur = mix.shape[1] / SR
    wrong = offset - beat / 4
    real = offset + beat * np.arange(48 * 4)
    t1 = A.kick_phase(st["drums"], mix, beat, wrong, np.round(real / 0.02) * 0.02)
    t1, _ = A.refine_to_kicks(st["drums"], mix, beat, t1, dur)
    assert abs(_err(t1, beat, offset)) < 0.004
    assert A.kick_phase(st["drums"], mix, beat, wrong, None) == wrong
    # beat_this dice que la rejilla está bien: bombos «sincopados», no se mueve
    assert A.kick_phase(st["drums"], mix, beat, wrong, real - beat / 4) == wrong
    # y una rejilla ya en el bombo tampoco se mueve
    assert A.kick_phase(st["drums"], mix, beat, offset, real) == offset


def test_old_cached_grid_is_realigned(song, tmp_path, monkeypatch):
    """Un análisis guardado con la rejilla de antes (75 ms tarde, como «Acid Techno y
    Perreo») se reajusta al cargarlo, sin reanalizar y con el mismo «1»; una rejilla
    puesta a mano no se toca."""
    from viplive import separation as S
    mix, st, onsets = song
    dur = mix.shape[1] / SR
    beat = 60 / BPM
    monkeypatch.setattr(S, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(A, "analyze", lambda *a, **k: pytest.fail("no debería reanalizar"))
    f = tmp_path / "song.wav"
    f.write_bytes(b"no es audio")
    cfile = S.cache_dir(str(f), "m") / "analysis.json"
    cfile.parent.mkdir(parents=True)
    down = OFFSET + 8 * 4 * beat                   # un «1» (compás 8)
    late = A.Grid(BPM, down + 0.075)

    def old_json(grid):
        a = A.Analysis(version=A.ANALYSIS_VERSION, duration=dur, grid=grid, auto_grid=late,
                       rb_grid=None, rb_dynamic=False, key=None, camelot=None,
                       key_from_tags=False, tempo_variable=False, tempo_range=None,
                       segments=[], hooks=[], vocal_env=A.vocal_envelope(st["vocals"]))
        d = __import__("json").loads(a.to_json())
        for k in ("grid_rev", "kick_lead", "var_beats", "var_checked"):
            d.pop(k)                               # como los guardados de antes
        return __import__("json").dumps(d)

    cfile.write_text(old_json(late))
    monkeypatch.setattr(A, "run_beat_this", lambda audio: None)       # sin modelo: igual
    got = A.load_or_analyze(str(f), mix, st, "m", hints=None)
    assert got.grid.t0 == late.t0 and got.grid_rev == 0
    beats = np.round((OFFSET + beat * np.arange(160)) / 0.02) * 0.02
    monkeypatch.setattr(A, "run_beat_this", lambda audio: (beats, None))
    got = A.load_or_analyze(str(f), mix, st, "m", hints=None)
    assert got.grid_rev == A.GRID_REV and got.grid.source == "auto"
    assert abs(_err(got.grid.t0, beat)) < 0.003
    assert abs(got.grid.t0 - down) < beat / 2      # el mismo «1»
    saved = A.Analysis.from_json(cfile.read_text())
    assert saved.grid_rev == A.GRID_REV and saved.grid.t0 == got.grid.t0
    # rejilla a mano: se queda; la automática sí se corrige
    manual = A.Grid(BPM, down + 0.075, "manual")
    cfile.write_text(old_json(manual))
    got = A.load_or_analyze(str(f), mix, st, "m", hints=None)
    assert got.grid == manual and abs(_err(got.auto_grid.t0, beat)) < 0.003

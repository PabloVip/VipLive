"""Vista de pistas (estilo FL Studio): qué parte va en cada fila, dónde suena cada stem
y las capas de efectos, con versiones de mentira (live, extended, corta y mashup) y una
montada de verdad con audio sintético."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import arrange as R  # noqa: E402
from viplive import lanes as LN  # noqa: E402
from viplive.audio import SR  # noqa: E402

BAR = 2.0


def fake_result(parts, tail=0.0, scale=1.0, labels=None, cls=R.Result):
    """parts: (tipo, compases, stems). Compases de 2 s, una parte tras otra."""
    secs, b, t = [], 0, 0.0
    for kind, n, stems in parts:
        s = R.Section(kind, b, b + n, tuple(stems))
        s.src_start, s.src_end, s.out_start = b * BAR, (b + n) * BAR, t
        secs.append(s)
        b += n
        t += n * BAR
    bars = [k * BAR * scale for k in range(b + 1)]
    audio = np.zeros((2, int((t * scale + tail) * SR)), np.float32)
    kw = dict(labels=labels or {}, scale=scale) if cls is not R.Result else {}
    return cls(audio, secs, [], BAR * scale, [], bars, False, **kw)


def lane(d, key):
    return next(x for x in d["lanes"] if x["key"] == key)


def stem(d, key):
    return next(x for x in d["stems"] if x["key"] == key)


def spans(blocks, fx=None):
    return [(round(b["start"], 3), round(b["start"] + b["length"], 3))
            for b in blocks if fx is None or b["fx"] == fx]


LIVE = [(R.INTRO, 4, ("other",)), (R.INTRO, 4, ("other",)),
        (R.ACAPELLA, 1, ("vocals",)), (R.ACAPELLA, 3, ("vocals", "other")),
        (R.ACAPELLA, 4, ("vocals", "other", "bass")),
        (R.FULL, 32, ("mix",)), (R.OUTRO, 8, ("vocals",))]


def test_live_lanes_and_stems():
    r = fake_result(LIVE, tail=3.0)
    d = LN.lanes_for(r, None, {R.INTRO: "#111111"})
    assert [x["key"] for x in d["lanes"]] == ["intro", "voz", "tema", "final"]
    assert [x["name"] for x in d["lanes"]] == ["Intro", "Voz", "Tema", "Final"]
    intro = lane(d, "intro")["clips"]
    # las dos vueltas del bucle de la intro, un solo clip
    assert len(intro) == 1 and intro[0]["bars"] == 8 and intro[0]["length"] == 16
    assert intro[0]["color"] == "#111111" and lane(d, "intro")["color"] == "#111111"
    voz = lane(d, "voz")["clips"]
    assert len(voz) == 1 and voz[0]["start"] == 16 and voz[0]["bars"] == 8
    assert voz[0]["stems"] == ["vocals", "bass", "other"]
    assert lane(d, "tema")["clips"][0]["label"] == "Tema completo"
    assert lane(d, "final")["clips"][0]["start"] == 96
    # la voz: desde que entra hasta el final a capela, y su cola (eco)
    assert spans(stem(d, "vocals")["blocks"], False) == [(16, 112)]
    assert spans(stem(d, "vocals")["blocks"], True) == [(112, 115)]
    assert spans(stem(d, "drums")["blocks"]) == [(32, 96)]        # solo con el tema
    assert spans(stem(d, "bass")["blocks"]) == [(24, 96)]         # 2.ª mitad de la voz
    assert spans(stem(d, "other")["blocks"]) == [(0, 16), (18, 96)]   # voz sola: sin melodía
    assert d["bars"][0] == 0 and d["bars"][-1] == 112 and len(d["bars"]) == 57
    assert d["duration"] == pytest.approx(115) and not d["mashup"]


def test_live_effect_layers_from_params():
    r = fake_result(LIVE)
    p = R.LiveParams(intro_drums="half", drums_out=2, build="roll", build_bars=2)
    d = LN.lanes_for(r, p)
    fx = [(round(b["start"]), round(b["start"] + b["length"]), b["note"])
          for b in stem(d, "drums")["blocks"] if b["fx"]]
    # batería en la 2.ª mitad de la intro, 2 compases más bajo la voz apagándose y el
    # redoble en los 2 compases antes del tema
    assert fx == [(8, 16, "Batería de la intro"), (16, 20, "La batería se apaga"),
                  (28, 32, "Redoble")]
    # «toda» la intro y sin redoble
    d = LN.lanes_for(r, R.LiveParams(intro_drums="all", drums_out=0, build="riser"))
    assert spans(stem(d, "drums")["blocks"], True) == [(0, 16)]
    # sin ajustes, ninguna capa
    assert spans(stem(LN.lanes_for(r), "drums")["blocks"], True) == []


def test_drums_out_never_longer_than_half_the_acapella():
    r = fake_result(LIVE)
    d = LN.lanes_for(r, R.LiveParams(intro_drums="all", drums_out=8))
    fx = [b for b in stem(d, "drums")["blocks"] if b["note"] == "La batería se apaga"]
    assert len(fx) == 1 and fx[0]["length"] == pytest.approx(4 * BAR)   # 8 de voz → 4


def test_extended_has_no_voice_lane():
    r = fake_result([(R.BEAT_INTRO, 1, ("drums",)), (R.BEAT_INTRO, 7, R.INSTRUMENTAL),
                     (R.FULL, 40, ("mix",)), (R.BEAT_OUTRO, 8, R.INSTRUMENTAL)], tail=0.5)
    d = LN.lanes_for(r, R.LiveParams(kind="extended"))
    assert [x["key"] for x in d["lanes"]] == ["intro", "tema", "final"]
    assert lane(d, "intro")["clips"][0]["label"] == "Intro con ritmo"
    assert spans(stem(d, "drums")["blocks"], False) == [(0, 112)]
    assert spans(stem(d, "vocals")["blocks"], False) == [(16, 96)]
    assert spans(stem(d, "other")["blocks"], False) == [(2, 112)]    # 1.er compás: batería sola
    assert spans(stem(d, "drums")["blocks"], True) == [(112, 112.5)]


def test_short_edit_goes_in_the_song_lane():
    r = fake_result([(R.BEAT_INTRO, 8, R.INSTRUMENTAL), (R.FULL, 24, ("mix",)),
                     (R.LAST_HOOK, 16, ("mix",)), (R.BEAT_OUTRO, 8, R.INSTRUMENTAL)])
    d = LN.lanes_for(r)
    clips = lane(d, "tema")["clips"]
    assert [c["kind"] for c in clips] == [R.FULL, R.LAST_HOOK]
    assert clips[0]["label"] == "Estrofa y estribillo" and clips[1]["short"] == "Estribillo"
    assert clips[1]["start"] == 64 and clips[1]["bars"] == 16


def test_without_intro_the_lane_is_still_there():
    r = fake_result([(R.FULL, 32, ("mix",)), (R.OUTRO, 8, ("vocals",))])
    d = LN.lanes_for(r, R.LiveParams(intro_drums="all", build="roll"))
    assert [x["key"] for x in d["lanes"]] == ["intro", "tema", "final"]
    assert lane(d, "intro")["clips"] == []
    assert spans(stem(d, "drums")["blocks"], True) == []      # sin intro ni entrada


def test_mashup_lanes_scale_and_voice_of_a():
    from viplive import mashup as MX
    labels = {MX.BEAT_INTRO: ("Intro", "Intro"), MX.MASH: ("Voz de Aitana", "Voz"),
              MX.MASH_B: ("Entra Plan B", "Entra B"), MX.BEAT_OUTRO: ("Final instrumental", "Final")}
    r = fake_result([(R.BEAT_INTRO, 8, R.INSTRUMENTAL), (MX.MASH, 16, R.INSTRUMENTAL),
                     (MX.MASH, 16, R.INSTRUMENTAL), (MX.MASH_B, 40, ("mix",))],
                    scale=1.1, labels=labels, cls=MX.MashResult)
    d = LN.lanes_for(r, MX.MashParams(), {MX.MASH: "#c084fc"})
    assert d["mashup"]
    assert [x["name"] for x in d["lanes"]] == ["Intro", "Voz de A", "Entra B", "Final"]
    voz = lane(d, "voz")["clips"]
    assert len(voz) == 1 and voz[0]["label"] == "Voz de Aitana" and voz[0]["bars"] == 32
    assert voz[0]["start"] == pytest.approx(16 * 1.1) and voz[0]["length"] == pytest.approx(64 * 1.1)
    assert lane(d, "tema")["clips"][0]["label"] == "Entra Plan B"
    assert lane(d, "final")["clips"] == []
    # la voz de A encima de la base y después la de B: seguido
    assert spans(stem(d, "vocals")["blocks"]) == [(round(16 * 1.1, 3), round(160 * 1.1, 3))]
    assert d["bars"][-1] == pytest.approx(160 * 1.1)


def test_empty():
    assert LN.lanes_for(None)["lanes"] == []
    r = R.Result(np.zeros((2, SR), np.float32), [], [], 2.0, [])
    d = LN.lanes_for(r)
    assert [x["clips"] for x in d["lanes"]] == [[], [], []]
    assert all(not s["blocks"] for s in d["stems"])


def test_real_render_hype():
    """Con una versión montada de verdad: los clips cubren la versión sin huecos, las
    filas siguen el orden y la batería de la intro sale donde la pone el montaje."""
    from test_core import make_track, synth_song
    t = make_track(synth_song())
    p = R.default_params(t, "Hype (con efectos)")
    r = R.render(t, p)
    d = LN.lanes_for(r, p)
    clips = sorted((c for ln in d["lanes"] for c in ln["clips"]), key=lambda c: c["start"])
    assert clips[0]["start"] == 0
    for a, b in zip(clips, clips[1:]):
        assert b["start"] == pytest.approx(a["start"] + a["length"], abs=1e-6)
    assert sum(c["bars"] for c in clips) == len(d["bars"]) - 1
    assert clips[-1]["start"] + clips[-1]["length"] <= d["duration"] + 1e-6
    notes = {b["note"] for b in stem(d, "drums")["blocks"] if b["fx"]}
    assert {"Batería de la intro", "La batería se apaga", "Redoble"} <= notes
    # el bucle de la intro con batería, que está en el audio: donde dice la fila
    lay = R.intro_drum_layer(t, r.sections, p)
    first = next(b for b in stem(d, "drums")["blocks"] if b["note"] == "Batería de la intro")
    assert first["start"] == 0 and lay is not None


def test_live_without_voice_keeps_its_lane():
    """Live con la voz arrastrada a 0 compases (intro y tema seguidos): la fila de la voz
    sigue (vacía), con su borde para sacarla otra vez; el extended no la tiene."""
    r = fake_result([(R.INTRO, 8, R.INSTRUMENTAL), (R.FULL, 32, ("mix",)), (R.OUTRO, 8, ("vocals",))])
    d = LN.lanes_for(r, R.LiveParams(acapella_bars=0))
    assert [x["key"] for x in d["lanes"]] == ["intro", "voz", "tema", "final"]
    assert lane(d, "voz")["clips"] == []
    d = LN.lanes_for(r, R.LiveParams(kind="extended", acapella_bars=0))
    assert "voz" not in [x["key"] for x in d["lanes"]]

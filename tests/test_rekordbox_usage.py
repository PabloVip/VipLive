"""Lo que se exporta encaja con cómo usa el DJ sus pistas en rekordbox y el XDJ (sus
hot cues, listas y nombres en el USB): pads A y E, una sola memory cue en el compás 1,
listas por tipo y por fecha, nombres sin lo que añaden las pools, tonalidad en el
nombre de los Live si es fiable y sin el comentario ni las URL del original."""

import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from viplive import audio as AU  # noqa: E402
from viplive import export as X  # noqa: E402
from viplive import rekordbox as RB  # noqa: E402
from viplive.filehints import clean_name  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
A, B, C, D, E = 0, 1, 2, 3, 4


def pads(cues, start=0.0, bpm=100.0):
    return {pad: (name, t) for pad, _, name, t in RB.assign_pads(cues, start, bpm)}


# --------------------------------------------------------------------------- pads

def test_pads_live():
    """Live: E = Intro (compás 1), A = Voz (fin de la intro), luego Entra el tema, el
    1.er estribillo y el final a capela."""
    cues = [("intro", "Intro", 0.0), ("acapella", "Voz", 19.2),
            ("full", "Entra el tema", 38.4), ("full", "Estribillo", 50.0),
            ("full", "Estribillo", 80.0), ("outro", "Final a capela", 115.2)]
    p = pads(cues)
    assert p[E] == ("Intro", 0.0) and p[A] == ("Voz", 19.2)
    assert [p[k][0] for k in (B, C, D)] == ["Entra el tema", "Estribillo", "Final a capela"]
    assert p[C][1] == 50.0 and len(p) == 5


def test_pads_extended_short_and_mashup():
    ext = [("beat_intro", "Intro", 0.0), ("full", "Entra el tema", 19.2),
           ("full", "Estribillo", 40.0), ("full", "Estribillo", 70.0),
           ("full", "Estribillo", 100.0), ("beat_outro", "Final instrumental", 134.4)]
    p = pads(ext)
    assert p[E][0] == "Intro" and p[A] == ("Entra el tema", 19.2)
    assert [p[k] for k in (B, C, D)] == [("Estribillo", 40.0), ("Estribillo", 70.0),
                                         ("Final instrumental", 134.4)]
    short = [("beat_intro", "Intro", 0.0), ("full", "Entra el tema", 19.2),
             ("last_hook", "Último estribillo", 57.6), ("beat_outro", "Final instrumental", 76.8)]
    p = pads(short)
    assert p[A][0] == "Entra el tema" and p[B][0] == "Último estribillo"
    assert p[C][0] == "Final instrumental" and D not in p
    mash = [("beat_intro", "Intro", 0.0), ("acapella", "Voz", 20.4),
            ("full", "Estribillo", 40.9), ("last_hook", "Entra Base", 61.3),
            ("full", "Estribillo", 102.1), ("full", "Estribillo", 143.0),
            ("beat_outro", "Final instrumental", 160.0)]
    p = pads(mash)
    assert p[E][0] == "Intro" and p[A][0] == "Voz"
    assert [p[k][0] for k in (B, C, D)] == ["Estribillo", "Entra Base", "Final instrumental"]


def test_pads_without_intro():
    """Sin intro (o con el Inicio después de ella) la entrada es el compás 1: A y E ahí.
    Si el recorte no dejó cue en el compás 1, E es «Inicio» y nunca un estribillo."""
    p = pads([("acapella", "Voz", 0.0), ("full", "Entra el tema", 19.2),
              ("outro", "Final a capela", 96.0)])
    assert p[E] == p[A] == ("Voz", 0.0) and p[B][0] == "Entra el tema"
    p = pads([("full", "Entra el tema", 0.0), ("outro", "Final a capela", 117.6)])
    assert p[E] == p[A] == ("Entra el tema", 0.0) and p[B][0] == "Final a capela"
    p = pads([("full", "Estribillo", 15.3), ("last_hook", "Entra Base", 35.7),
              ("full", "Estribillo", 76.6)], start=0.02)
    assert p[E] == p[A] == (RB.START_NAME, 0.02)
    assert p[B][0] == "Estribillo" and p[C][0] == "Entra Base"
    # el cue del compás 1 se reconoce aunque el códec lo mueva unos ms
    p = pads([("intro", "Intro", 0.025), ("acapella", "Voz", 19.2)], start=0.0)
    assert p[E] == ("Intro", 0.025) and p[A][0] == "Voz"


def test_pads_never_more_than_five_nor_chorus_on_e():
    cues = [("intro", "Intro", 0.0), ("acapella", "Voz", 10.0)] + \
        [("full", "Estribillo", 20.0 + 10 * i) for i in range(8)] + \
        [("full", "Entra el tema", 15.0), ("outro", "Final a capela", 200.0)]
    out = RB.assign_pads(cues, 0.0, 100.0)
    assert len(out) == 5 and sorted(p for p, *_ in out) == [A, B, C, D, E]
    assert [x[3] for x in out] == sorted(x[3] for x in out)
    p = {pad: name for pad, _, name, _ in out}
    assert p[E] == "Intro" and p[B] == "Entra el tema" and p[D] == "Final a capela"


# --------------------------------------------------------------------------- XML

def _marks(tr):
    hot = {int(m.get("Num")): m for m in tr.findall("POSITION_MARK") if m.get("Num") != "-1"}
    mem = [m for m in tr.findall("POSITION_MARK") if m.get("Num") == "-1"]
    return hot, mem


def test_xml_pads_and_single_memory_cue(tmp_path):
    f = tmp_path / "a.mp3"
    f.write_bytes(b"\0" * 10)
    xmlp = tmp_path / "x.xml"
    cues = [("intro", "Intro", 0.026), ("acapella", "Voz", 19.226),
            ("full", "Entra el tema", 38.426), ("outro", "Final a capela", 115.226)]
    RB.write_xml(str(xmlp), str(f), "T (Live Mashup)", "A", 100.0, 0.026, cues, 130)
    tr = ET.parse(xmlp).getroot().find("COLLECTION/TRACK")
    hot, mem = _marks(tr)
    assert hot[E].get("Name") == "Intro" and hot[E].get("Start") == "0.026"
    assert hot[A].get("Name") == "Voz" and hot[A].get("Start") == "19.226"
    assert [hot[k].get("Name") for k in (B, C)] == ["Entra el tema", "Final a capela"]
    assert D not in hot
    assert len(mem) == 1 and mem[0].get("Start") == "0.026"     # compás 1
    # en el XML van en orden de tiempo (E antes que A) y la memory cue la primera
    starts = [float(m.get("Start")) for m in tr.findall("POSITION_MARK")]
    assert starts == sorted(starts)
    # sin cues (a capela, instrumental, pistas separadas): ni hot cues ni memory cue
    RB.write_xml(str(xmlp), str(f), "T (Acapella)", "A", 100.0, 0.026, [], 130)
    assert not ET.parse(xmlp).getroot().find("COLLECTION/TRACK").findall("POSITION_MARK")


def _lists(root):
    folder = root.find("PLAYLISTS/NODE/NODE")
    assert folder.get("Name") == RB.FOLDER and folder.get("Type") == "0"
    out = {}
    for n in folder.findall("NODE"):
        if n.get("Type") == "1":
            out[n.get("Name")] = [t.get("Key") for t in n.findall("TRACK")]
            assert n.get("Entries") == str(len(out[n.get("Name")]))
    dates = {}
    fd = folder.find(f"NODE[@Name='{RB.DATES_FOLDER}']")
    if fd is not None:
        assert fd.get("Type") == "0"
        dates = {n.get("Name"): [t.get("Key") for t in n.findall("TRACK")]
                 for n in fd.findall("NODE")}
    assert folder.get("Count") == str(len(out) + (1 if dates else 0))
    return out, dates


def test_xml_playlists_by_type_and_date(tmp_path):
    xmlp = tmp_path / X.XML_NAME
    files = {}
    for name in ("a (Live Mashup)", "b (Extended)", "c (Short Edit)", "x (Mashup)",
                 "a (Acapella)", "a (Vocals)"):
        f = tmp_path / f"{name}.wav"
        f.write_bytes(b"\0" * 10)
        files[name] = f
    pl = {"a (Live Mashup)": "LIVE", "b (Extended)": "EXTENDED", "c (Short Edit)": "CORTA",
          "x (Mashup)": "MASHUP", "a (Acapella)": "ACAPELLA", "a (Vocals)": "STEMS"}
    for i, (name, f) in enumerate(files.items()):
        RB.write_xml(str(xmlp), str(f), name, "", 100.0, 0.0, [], 60, playlist=pl[name],
                     date="2026-12-16" if i < 2 else "2026-12-17")
    root = ET.parse(xmlp).getroot()
    ids = {t.get("Name"): t.get("TrackID") for t in root.find("COLLECTION").findall("TRACK")}
    lists, dates = _lists(root)
    assert list(lists) == ["LIVE", "EXTENDED", "CORTA", "MASHUP", "ACAPELLA", "STEMS"]
    assert all(lists[pl[n]] == [ids[n]] for n in files)
    assert list(dates) == ["17-12-2026", "16-12-2026"]          # la más reciente arriba
    assert len(dates["17-12-2026"]) == 4 and len(dates["16-12-2026"]) == 2
    assert root.find("COLLECTION/TRACK").get("DateAdded") == "2026-12-16"
    # volver a exportar la misma pista: la sustituye, sin duplicarla en ninguna lista
    RB.write_xml(str(xmlp), str(files["b (Extended)"]), "b (Extended)", "", 100.0, 0.0, [],
                 60, playlist="EXTENDED", date="2026-12-17")
    root = ET.parse(xmlp).getroot()
    lists2, dates2 = _lists(root)
    assert len(root.find("COLLECTION").findall("TRACK")) == 6
    assert sum(len(v) for v in lists2.values()) == 6 and len(lists2["EXTENDED"]) == 1
    assert len(dates2["17-12-2026"]) == 5 and len(dates2["16-12-2026"]) == 1
    # las demás conservan su lista aunque su sufijo no la diga (la manda playlist)
    assert lists2["STEMS"] == lists["STEMS"]


def test_xml_old_flat_playlist_is_migrated(tmp_path):
    """Un XML de antes (una sola lista «VipLive», sin fechas) pasa a las listas por tipo
    según el sufijo de cada pista."""
    root = RB._new_root()
    coll = root.find("COLLECTION")
    for i, name in enumerate(("Vieja (Live Mashup)", "Vieja (Extended)"), 1):
        ET.SubElement(coll, "TRACK", TrackID=str(i), Name=name,
                      Location=f"file://localhost/x/{i}.mp3")
    pls = ET.SubElement(root, "PLAYLISTS")
    r = ET.SubElement(pls, "NODE", Type="0", Name="ROOT", Count="1")
    n = ET.SubElement(r, "NODE", Name="VipLive", Type="1", KeyType="0", Entries="2")
    for i in (1, 2):
        ET.SubElement(n, "TRACK", Key=str(i))
    xmlp = tmp_path / X.XML_NAME
    ET.ElementTree(root).write(xmlp, encoding="UTF-8", xml_declaration=True)
    f = tmp_path / "Nueva (Mashup).wav"
    f.write_bytes(b"\0" * 10)
    RB.write_xml(str(xmlp), str(f), "Nueva (Mashup)", "", 100.0, 0.0, [], 60,
                 playlist="MASHUP", date="2026-12-17")
    lists, dates = _lists(ET.parse(xmlp).getroot())
    assert lists == {"LIVE": ["1"], "EXTENDED": ["2"], "MASHUP": ["3"]}
    assert dates == {"17-12-2026": ["3"]}


# --------------------------------------------------------------------------- nombres

@pytest.mark.parametrize("raw, clean", [
    # lo de siempre: BPM y tonalidad del original
    ("Te Como la Cara (Live Mashup) [81] [10B]", "Te Como la Cara (Live Mashup)"),
    ("(12B) UNA HOE (Urban Zone)", "UNA HOE (Urban Zone)"),
    # lo que añaden las pools y los renombradores
    ("Reggaeton Lento (Extended) - CNCO [Reggaeton] [87] [11B]", "Reggaeton Lento (Extended) - CNCO"),
    ("Lolo Og - Azote (Dj Santi Garcia Extended) [None] [100]", "Lolo Og - Azote (Dj Santi Garcia Extended)"),
    ("Que va x Lumbra (Dirty Sou Mashup) [None] [96-129]", "Que va x Lumbra (Dirty Sou Mashup)"),
    ("Jangueo X La Toxica Remix (Pablo Maggio Mashup) (Boxremixes)", "Jangueo X La Toxica Remix (Pablo Maggio Mashup)"),
    ("[LOW-QL] Myke Towers - Funeral (Live Mashup Ismael Tebar)", "Myke Towers - Funeral (Live Mashup Ismael Tebar)"),
    ("4A - Folele (Myke Live Mashup)", "Folele (Myke Live Mashup)"),
    ("8A - 128 - Artista - Tema", "Artista - Tema"),
    ("157. Arcangel x Noro$t - Pa Que la Pases Bien [Complet Edit] - 9A",
     "Arcangel x Noro$t - Pa Que la Pases Bien [Complet Edit]"),
    ("085 - Bad Bunny - Titi Me Pregunto", "Bad Bunny - Titi Me Pregunto"),
    ("Calle 13 - Atrevete (Complet Live Mashup 88Bpm)", "Calle 13 - Atrevete (Complet Live Mashup)"),
    ("Lorna - Papi Chulo 160 o 80BPM", "Lorna - Papi Chulo"),
    ("Lorna - Papi Chulo (160 o 80 Bpm)", "Lorna - Papi Chulo"),
    ("Pitbull - Guantanamera (Live Mashup 120 Bpm)", "Pitbull - Guantanamera (Live Mashup)"),
    ("Pelele x Desesperados (73-90Bpm) (Try It Mashup)", "Pelele x Desesperados (Try It Mashup)"),
    ("Wegue Wegue (Dion Dobbe Hype Intro) [Afro]", "Wegue Wegue (Dion Dobbe Hype Intro)"),
    ("Hielo x Balenciaga (Manu Vulcán Mashup) 80 [None]", "Hielo x Balenciaga (Manu Vulcán Mashup)"),
    ("Sech Otro Trago (F3LY Live Mashup) [88 Bpm] [7A] V2", "Sech Otro Trago (F3LY Live Mashup) V2"),
    ("Nickzzy - Colalé (Extended) @manrique.dj [None]", "Nickzzy - Colalé (Extended)"),
    ("Mareels - Tití Me Preguntó (Edit) (320kbps)", "Mareels - Tití Me Preguntó (Edit)"),
    ("Hombres G - Devuelveme (Rework) (Clean) [(86)Latin] [86]", "Hombres G - Devuelveme (Rework) (Clean)"),
    ("Pont Aeri - Flying Free (Rmx) [www.extasisdance.es] [86] [3B]", "Pont Aeri - Flying Free (Rmx)"),
    ("Lisa x FINA (Try It Mashup) -  Young Miko -  95bpm - DJTOOLSVIP",
     "Lisa x FINA (Try It Mashup) - Young Miko - DJTOOLSVIP"),
    # lo que es del título se queda
    ("Aitana - LAS BABYS", "Aitana - LAS BABYS"),
    ("Despacito (Remix) (feat. Justin Bieber)", "Despacito (Remix) (feat. Justin Bieber)"),
    ("Daft Punk - One More Time (Original Mix)", "Daft Punk - One More Time (Original Mix)"),
    ("Voz x Base", "Voz x Base"),
    ("311 - Amber", "311 - Amber"),
    ("50 Cent - In Da Club", "50 Cent - In Da Club"),
    ("Blink-182 - All The Small Things", "Blink-182 - All The Small Things"),
    ("Kernkraft 400 (Open Show)", "Kernkraft 400 (Open Show)"),
    ("[None] [100]", "cancion"),
])
def test_clean_name(raw, clean):
    assert clean_name(raw) == clean == X.clean_stem(raw)


def test_read_tags_without_tags_splits_after_cleaning(tmp_path):
    """Sin etiquetas, «Artista - Título» sale del nombre ya limpio: el número de pista
    o la tonalidad de delante no se toman por el artista."""
    for name in ("085 - Bad Bunny - Titi [None] [96].wav", "4A - Bad Bunny - Titi.wav"):
        f = tmp_path / name
        f.write_bytes(b"\0" * 10)
        t = AU.read_tags(str(f))
        assert (t.artist, t.title) == ("Bad Bunny", "Titi")


def _stub(key_from_tags: bool, path="/x/4A - Bad Bunny - Titi [None] [96].mp3"):
    from viplive import analysis as AN
    from viplive import arrange as R
    g = AN.Grid(bpm=96.0, t0=0.1)
    a = AN.Analysis(version=AN.ANALYSIS_VERSION, duration=200.0, grid=g, auto_grid=g,
                    rb_grid=None, rb_dynamic=False, key="Am", camelot="8A",
                    key_from_tags=key_from_tags, tempo_variable=False, tempo_range=None,
                    segments=[], hooks=[], vocal_env=np.zeros(10, np.float32))
    a.rebuild_bars()
    return R.Track(path, np.zeros((2, 1), np.float32), {}, a, "", "")


def test_key_in_live_names_only_when_reliable(tmp_path):
    """Los live mashup llevan la Camelot en el nombre si la tonalidad viene del archivo;
    con la detectada, no (salvo con «Tonalidad en el nombre»). La extended, el a capela
    y las pistas separadas no la llevan si no se pide."""
    from viplive import arrange as R
    o = X.ExportOptions(out_dir=str(tmp_path))
    t = _stub(True)
    live = R.LiveParams(start_bar=0, end_bar=40)
    ext = R.replace(live, kind="extended")
    assert X.out_name(t, o, X.suffix_for(live), live) == "Bad Bunny - Titi (Live Mashup) [96] [8A].mp3"
    assert "[8A]" not in X.out_name(t, o, X.suffix_for(ext), ext)
    assert "[8A]" not in X.out_name(t, o, X.EXTRAS["acapella"], live)
    assert "[8A]" not in X.out_name(t, o, X.STEMS["vocals"], None)
    det = _stub(False)
    assert "[8A]" not in X.out_name(det, o, X.suffix_for(live), live)
    on = X.ExportOptions(out_dir=str(tmp_path), key_in_name=True)
    assert "[8A]" in X.out_name(det, on, X.suffix_for(live), live)
    assert "[8A]" in X.out_name(t, on, X.suffix_for(ext), ext)
    off = X.ExportOptions(out_dir=str(tmp_path), key_if_reliable=False)
    assert "[8A]" not in X.out_name(t, off, X.suffix_for(live), live)
    # con el tono cambiado, la de la versión
    up = R.replace(live, semitones=2)
    assert "[10A]" in X.out_name(t, o, X.suffix_for(up), up)
    assert X.song_title(t) == "Bad Bunny - Titi"


# --------------------------------------------------------------------------- etiquetas

def _probe(path) -> dict:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format_tags", "-of", "json",
                        str(path)], capture_output=True, check=True)
    return {k.lower(): v for k, v in json.loads(r.stdout)["format"].get("tags", {}).items()}


@pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="hacen falta ffmpeg y ffprobe")
@pytest.mark.parametrize("ext", [".mp3", ".flac"])
def test_encode_drops_pool_comment_and_urls(tmp_path, ext):
    """La versión no hereda el comentario, el Mix Name (TIT3) ni las URL de la pool; sí
    el título, el artista, el álbum y el género, y lleva el BPM y la tonalidad nuevos."""
    src = tmp_path / f"orig{ext}"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=330:d=2", "-ac", "2",
                    "-metadata", "title=Azote", "-metadata", "artist=Lolo",
                    "-metadata", "album=Mi Disco", "-metadata", "genre=Reggaeton",
                    "-metadata", "comment=www.boxremixes.com",
                    "-metadata", "TIT3=www.boxremixes.com",
                    "-metadata", "publisher=toolsdj.biz",
                    "-metadata", "URL=https://prodjpool.com/x",
                    "-metadata", "TKEY=4A", "-metadata", "TBPM=128", str(src)], check=True)
    assert "comment" in _probe(src)
    out = tmp_path / f"version{ext}"
    x = (0.1 * np.random.default_rng(0).standard_normal((2, AU.SR * 2))).astype(np.float32)
    AU.encode(x, out, source=str(src), title="Azote (Live Mashup)", bpm=96.0, key="Am")
    tags = _probe(out)
    assert tags["title"] == "Azote (Live Mashup)" and tags["artist"] == "Lolo"
    assert tags["album"] == "Mi Disco" and tags["genre"] == "Reggaeton"
    for k in ("comment", "tit3", "publisher", "url"):
        assert k not in tags, (k, tags)
    assert not any("boxremixes" in v or "pool" in v or "toolsdj" in v for v in tags.values())
    bpm_k, key_k = ("bpm", "initialkey") if ext == ".flac" else ("tbpm", "tkey")
    assert tags[bpm_k] == "96" and tags[key_k] == "Am"
    # el audio no cambia por las etiquetas
    plain = tmp_path / f"plain{ext}"
    AU.encode(x, plain)
    dec = lambda p: subprocess.run([FFMPEG, "-v", "error", "-i", str(p), "-f", "f32le", "-"],
                                   capture_output=True, check=True).stdout
    assert dec(out) == dec(plain)

"""Autoprueba del motor completo sin ventana, para comprobar la app empaquetada:
   VipLive --selftest canción.mp3 carpeta_de_salida"""

from __future__ import annotations

import sys
import time


def run(path: str, out_dir: str) -> int:
    from . import analysis as A
    from . import arrange as R
    from . import audio as AU
    from . import export as X
    from . import models as M
    from . import filehints as FH
    from . import separation as S
    t0 = time.time()
    step = lambda m: print(f"[{time.time() - t0:5.1f} s] {m}", flush=True)
    need = M.missing(M.files("htdemucs_ft"))
    if need:
        step(f"faltan {len(need)} archivos de modelos (~{M.total_mb(need)} MB)")
        failed = M.download(need, lambda m, f: step(m))
        step("modelos listos" + (f" (sin {len(failed)} opcionales)" if failed else ""))
    beats = A.run_beat_this(mix := AU.decode(path))
    print("beat_this:", "bien" if beats is not None else "FALLA", flush=True)
    step(f"audio: {mix.shape[1] / AU.SR:.0f} s")
    stems = S.separate(path, mix, "htdemucs_ft")
    step("pistas: " + ", ".join(stems))
    tags = AU.read_tags(path)
    a = A.load_or_analyze(path, mix, stems, "htdemucs_ft", FH.from_file(path, tags))
    step(f"análisis: {a.grid.bpm:.2f} BPM, {a.camelot}, voz {a.first_vocal_bar}-"
         f"{a.last_vocal_bar}, estribillos {a.hook_bars()[:4]}, partes {len(a.segments)}")
    t = R.Track(path, mix, stems, a, tags.title, tags.artist)
    p = R.default_params(t, "Hype (con efectos)")
    out = X.export(t, p, X.ExportOptions(out_dir=out_dir, extras=True))
    step(f"exportado: {out}")
    # cambio de tempo y tono (python-stretch): que la librería vaya dentro de la app
    from dataclasses import replace
    r = R.render(t, replace(p, target_bpm=round(a.grid.bpm * 1.03), semitones=1))
    step(f"tempo y tono: {r.audio.shape[1] / AU.SR:.1f} s a {round(a.grid.bpm * 1.03)} BPM, +1 st")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1], sys.argv[2]))

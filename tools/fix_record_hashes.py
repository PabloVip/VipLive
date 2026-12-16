"""Tras firmar la app, las librerías nativas ya no coinciden con el hash de su RECORD
(la firma las modifica) y algunos paquetes, como mlx_audio_io, se niegan a cargarlas.
Este paso actualiza esos hashes dentro del paquete."""

import base64
import csv
import hashlib
import io
import sys
from pathlib import Path


def fix(app: Path) -> int:
    n = 0
    seen = set()
    for rec in sorted(app.rglob("*.dist-info/RECORD")):
        real = rec.resolve()
        if real in seen:
            continue
        seen.add(real)
        base = rec.parent.parent
        rows = list(csv.reader(io.StringIO(real.read_text())))
        changed = False
        for row in rows:
            if len(row) < 3 or not row[1].startswith("sha256=") or \
                    not row[0].endswith((".so", ".dylib")):
                continue
            f = (base / row[0])
            if not f.exists():
                continue
            data = f.resolve().read_bytes()
            h = "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()) \
                .decode().rstrip("=")
            if row[1] != h:
                row[1], row[2] = h, str(len(data))
                changed = True
                n += 1
        if changed:
            out = io.StringIO()
            csv.writer(out, lineterminator="\n").writerows(rows)
            real.write_text(out.getvalue())
    return n


if __name__ == "__main__":
    print("hashes actualizados:", fix(Path(sys.argv[1])))

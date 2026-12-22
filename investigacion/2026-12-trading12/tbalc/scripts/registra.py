"""Anota un plan en PREREGISTROS.tsv con su hora UTC y su sha256. Uso: registra.py D.md [A.md ...]"""

from __future__ import annotations

import sys
from datetime import UTC, datetime

from lib import AQUI, sha256

RUTA = AQUI / "PREREGISTROS.tsv"
if not RUTA.exists():
    RUTA.write_text("UTC\tfichero\tsha256\n", encoding="utf-8")
with open(RUTA, "a", encoding="utf-8") as f:
    for nombre in sys.argv[1:]:
        ahora = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        f.write(f"{ahora}\tpreregistro/{nombre}\t{sha256(AQUI / 'preregistro' / nombre)}\n")
        print(ahora, nombre)

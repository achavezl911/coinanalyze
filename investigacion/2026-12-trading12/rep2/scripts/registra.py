"""Apunta un plan en PREREGISTROS.tsv: hora UTC y sha256. `registra.py preregistro/REP2.md`. No borra ni cambia lo apuntado."""
from __future__ import annotations

import hashlib
import sys
from datetime import UTC, datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
lista = AQUI / "PREREGISTROS.tsv"
sha = hashlib.sha256((AQUI / sys.argv[1]).read_bytes()).hexdigest()
if not lista.exists():
    lista.write_text("UTC\tfichero\tsha256\n", encoding="utf-8")
with lista.open("a", encoding="utf-8") as f:
    f.write(f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}\t{sys.argv[1]}\t{sha}\n")
print(lista.read_text(encoding="utf-8"))

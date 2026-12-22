"""Anota en PREREGISTROS.tsv el sha256 y la hora UTC de un preregistro o del codigo que lo mide, ANTES de medir. Uso: registra.py NOTA FICHERO..."""
from __future__ import annotations

import hashlib
import sys
from datetime import UTC, datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]


def main() -> None:
    t = AQUI / "PREREGISTROS.tsv"
    if not t.exists():
        t.write_text("utc\tfichero\tsha256\tnota\n")
    nota, *ficheros = sys.argv[1:]
    ahora = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with t.open("a") as f:
        for x in ficheros:
            f.write(f"{ahora}\t{x}\t{hashlib.sha256((AQUI / x).read_bytes()).hexdigest()}\t{nota}\n")


if __name__ == "__main__":
    main()

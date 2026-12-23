"""HASHES.tsv: sha256 de cada fichero de esta carpeta y de lo que se leyo de fuera.

De la cinta y de los ficheros publicos va una huella por carpeta (sha256 de «ruta tamano» de cada fichero, en orden), que no lee los GB.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from compara import escribe
from prepara import AQUI, COMMITS

CINTA, VISION = Path("/datos/derivados/v2"), Path("/datos/externo/binance-vision")


def carpeta(raiz: Path, patron: str) -> tuple[int, int, str]:
    fs = sorted(p for p in raiz.glob(patron) if p.is_file())
    h = hashlib.sha256()
    for p in fs:
        h.update(f"{p.relative_to(raiz)} {p.stat().st_size}\n".encode())
    return len(fs), sum(p.stat().st_size for p in fs), h.hexdigest()


def main() -> None:
    filas = [["commit", e, "", "", c[0]] for e, c in COMMITS.items()]
    for p in sorted((CINTA / "_control").glob("*.tsv")):
        filas.append(["leido", str(p), 1, p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()])
    for raiz, patron in ((CINTA, "velas_1m/**/*.parquet"), (CINTA, "histograma/**/*.parquet"), (CINTA, "grandes/**/*.parquet"),
                         (VISION, "klines/*.zip"), (VISION, "metrics/*.zip"), (VISION, "funding/*.zip")):
        n, b, h = carpeta(raiz, patron)
        filas.append(["leido (rutas y tamanos)", f"{raiz}/{patron}", n, b, h])
    for p in sorted(AQUI.rglob("*")):
        if p.is_file() and p.name != "HASHES.tsv" and "__pycache__" not in p.parts and not p.name.startswith("."):
            filas.append(["escrito", str(p.relative_to(AQUI)), 1, p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()])
    escribe("HASHES.tsv", ["que", "ruta", "ficheros", "bytes", "sha256"], filas)
    print(len(filas), "filas")


if __name__ == "__main__":
    main()

"""HASHES.tsv: sha256 de cada entrada, guion, prueba, tabla y documento. Con --comprueba no escribe: dice que ha cambiado y sale con 1.

Los ficheros crudos no se copian: la base de 1 min (numpy, fuera del repo) es lo que lee todo lo demas, y su huella vale por la de ellos.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pandas as pd
from base import SALIDA

AQUI = Path(__file__).resolve().parents[1]


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while x := f.read(1 << 22):
            h.update(x)
    return h.hexdigest()


def main() -> None:
    dentro = sorted(p for p in AQUI.rglob("*") if p.is_file() and p.name != "HASHES.tsv" and "__pycache__" not in p.parts and not p.name.startswith("."))
    fuera = sorted((SALIDA / "base").glob("*.npy"))
    t = pd.DataFrame([{"fichero": str(p.relative_to(AQUI)), "bytes": p.stat().st_size, "sha256": sha(p)} for p in dentro]
                     + [{"fichero": f"base/{p.name} (fuera del repo)", "bytes": p.stat().st_size, "sha256": sha(p)} for p in fuera])
    s = AQUI / "HASHES.tsv"
    if "--comprueba" in sys.argv[1:]:
        v = pd.read_csv(s, sep="\t")
        m = v.merge(t, on="fichero", how="outer", suffixes=("_antes", "_ahora"))
        mal = m[m["sha256_antes"] != m["sha256_ahora"]]
        print("todo igual" if mal.empty else mal[["fichero"]].to_string(index=False))
        sys.exit(int(not mal.empty))
    t.to_csv(s, sep="\t", index=False)
    print(len(t), "ficheros en HASHES.tsv")


if __name__ == "__main__":
    main()

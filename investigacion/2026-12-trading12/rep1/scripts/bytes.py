"""Las dos corridas enteras, desde la cinta, dan los mismos bytes: base y tablas de la primera contra la segunda. Escribe tablas/DOS_CORRIDAS.tsv."""
from __future__ import annotations

import hashlib
import sys

import pandas as pd
import rep


def sha(f) -> str:
    h = hashlib.sha256()
    with f.open("rb") as g:
        while x := g.read(1 << 22):
            h.update(x)
    return h.hexdigest()


def main() -> int:
    pares = [(rep.DATOS / "nuevo/base", rep.DATOS / "nuevo-2/base", "*.npy"), (rep.DATOS / "nuevo/base", rep.DATOS / "nuevo-2/base", "*.parquet")]
    pares += [(rep.DATOS / "tablas" / b, rep.DATOS / "tablas-2" / b, "*.tsv") for b in ("nuevo", "foto", "mes90")]
    filas = []
    for a, b, patron in pares:
        nombres = sorted({f.name for d in (a, b) for f in d.glob(patron)})
        for n in nombres:
            x, y = (sha(d / n) if (d / n).exists() else "no esta" for d in (a, b))
            filas.append({"que": f"{a.parent.name}/{a.name}/{n}", "sha256": x, "iguales": int(x == y)})
    d = pd.DataFrame(filas)
    d.to_csv(rep.REP / "tablas/DOS_CORRIDAS.tsv", sep="\t", index=False)
    print(int(d["iguales"].sum()), "de", len(d), "ficheros iguales byte a byte")
    print(d[d["iguales"] == 0].to_string())
    return 0 if d["iguales"].all() else 1


if __name__ == "__main__":
    sys.exit(main())

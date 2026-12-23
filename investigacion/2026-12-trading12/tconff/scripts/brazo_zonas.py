"""C35 y C36 en la seleccion con tres bases, para saber de donde sale su cambio: la publicada (cinta de antes), la reparada SIN la regla del OI (la de REP-1) y la de aqui.

REP-1 no repitio las zonas, asi que su cifra publicada es todavia la de la cinta de antes. Escribe tablas/ZONAS_BRAZOS.tsv.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

DATOS = Path(os.environ.get("TCONFF_DATOS", "/datos/investigacion/trading12/tconff"))
for k in [k for k in os.environ if k.startswith("TFLU_")]:
    del os.environ[k]
AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI.parent / "tfluc/scripts"))

import confirma as K  # noqa: E402
import pandas as pd  # noqa: E402

BRAZOS = {"cinta de antes, sin la regla (publicada)": Path("/datos/investigacion/trading12/tfluc"), "cinta reparada, sin la regla": Path("/datos/investigacion/trading12/rep1/nuevo"),
          "cinta reparada, con la regla": DATOS / "estudio"}


def main() -> None:
    todo, zonas = [], {}
    for n, (nom, origen) in enumerate(BRAZOS.items()):
        d = DATOS / f"brazo{n}"
        (d / "tablas").mkdir(parents=True, exist_ok=True)
        if not (d / "base").exists():
            (d / "base").symlink_to(origen / "base")
        env = {"TFLU_SALIDA": str(d), "TFLU_TABLAS": str(d / "tablas"), "TFLU_FUTURO": "2024-01-01,2025-07-01", "TFLU_MESES": "2024-03"}
        K.corre([("zonas",), ("gq", "futuro"), ("r", "futuro")], env)
        x = K.tablas(d / "tablas")
        todo.append(x[x["familia"].isin(["T58-Q", "R2"])].assign(brazo=nom))
        g = pd.read_parquet(d / "gq_casos.parquet")
        a = K.V.ORIGEN
        t = a + pd.to_timedelta(g["e"], unit="min")
        g["tramo"] = "seleccion"
        g.loc[t < pd.Timestamp("2024-01-01", tz="UTC"), "tramo"] = "ajuste"
        g.loc[t >= pd.Timestamp("2025-07-01", tz="UTC"), "tramo"] = "usado"
        zonas[nom] = {(s, tr): set(zip(h["e"], h["z"].round(6), strict=True)) for (s, tr), h in g[g["juego"] == 0].groupby(["s", "tramo"])}
    q = K.congelado()[["id", *K.CLAVE]]
    d = q.merge(pd.concat(todo), on=K.CLAVE)[["id", "brazo", "n", "n_ef", "valor", "control", "efecto", "li", "ls", "p"]]
    d.to_csv(AQUI / "tablas/ZONAS_BRAZOS.tsv", sep="\t", index=False, float_format="%.6g")
    print(d.to_string())
    nombres = list(zonas)
    for x, y in ((0, 1), (1, 2)):
        a, b = zonas[nombres[x]], zonas[nombres[y]]
        print(f"zonas distintas entre «{nombres[x]}» y «{nombres[y]}»:", {k: (len(a[k] ^ b[k]), len(a[k])) for k in sorted(a)})


if __name__ == "__main__":
    main()

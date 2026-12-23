"""El ensayo de confirma.py (la seleccion por la maquinaria del futuro) sobre la base propia: las 34 celdas tienen que dar lo que publico REP-1.

`confirma.py ensayo` compara con ../tfluc/tablas, que son las cifras de la cinta de antes; aqui, con las columnas `_ahora` de ../rep1/tablas/ANTES_AHORA.tsv
(una celda que REP-1 no repitio conserva la publicada). Una celda que falte, sobre o cambie es un fallo. Escribe tablas/ENSAYO.tsv.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

DATOS = Path(os.environ.get("TCONFF_DATOS", "/datos/investigacion/trading12/tconff"))
BASE = DATOS / "estudio"
for k in [k for k in os.environ if k.startswith("TFLU_")]:
    del os.environ[k]
os.environ["TFLU_SALIDA"] = str(BASE)
AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI.parent / "tfluc/scripts"))

import confirma as K  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

CIFRAS = ["n", "n_ef", "valor", "control", "efecto", "li", "ls", "p"]
CELDAS = 34


def esperadas() -> pd.DataFrame:
    d = pd.read_csv(AQUI.parent / "rep1/tablas/ANTES_AHORA.tsv", sep="\t")
    d = d[d["tramo"] == "seleccion"]
    repetida = d["n_ahora"].notna()
    out = d[K.CLAVE].assign(repetida=repetida)
    for c in CIFRAS:
        out[c] = d[f"{c}_ahora"].where(repetida, d[f"{c}_antes"])
    return out


def compara(q: pd.DataFrame, mias: pd.DataFrame, pub: pd.DataFrame) -> pd.DataFrame:
    """q: lo congelado para el futuro. Una fila por celda, con `igual` falso si falta en un lado."""
    if len(q) != CELDAS or q["id"].duplicated().any():
        raise SystemExit(f"hay {len(q)} celdas congeladas y tienen que ser {CELDAS}")
    m = q.merge(mias, on=K.CLAVE, how="left").merge(pub, on=K.CLAVE, how="left", suffixes=("", "_pub"), validate="1:1")
    m["igual"] = np.isclose(m[CIFRAS].to_numpy(float), m[[c + "_pub" for c in CIFRAS]].to_numpy(float), rtol=2e-5, atol=1e-9).all(1)
    return m


def main() -> int:
    tab = DATOS / "ensayo-tablas"
    tab.mkdir(parents=True, exist_ok=True)
    env = {"TFLU_SALIDA": str(BASE), "TFLU_TABLAS": str(tab)}
    if not (BASE / "gc_SOL.parquet").exists():
        K.corre([("zonas",)], env)
    K.corre([(g, "futuro") for g in ("e", "e2", "eq", "f", "gq", "r")], env | {"TFLU_FUTURO": "2024-01-01,2025-07-01", "TFLU_MESES": "2024-03,2024-09,2025-03"})
    q = K.congelado()
    m = compara(q[q["lectura"] != "usado"], K.tablas(tab), esperadas())
    v = K.veredicto(m[["signo", *K.CLAVE, "efecto", "p"]])["veredicto"].value_counts().to_dict()
    (AQUI / "tablas").mkdir(exist_ok=True)
    m[["id", *K.CLAVE, "repetida", "n", "n_pub", "efecto", "efecto_pub", "p", "p_pub", "igual"]].to_csv(AQUI / "tablas/ENSAYO.tsv", sep="\t", index=False, float_format="%.6g")
    print(f"ensayo: {int(m['igual'].sum())} de {len(m)} celdas dan la cifra publicada por REP-1 en la seleccion;", v)
    print(m.loc[~m["igual"], ["id", "celda", *CIFRAS, *(c + "_pub" for c in CIFRAS)]].to_string())
    return 0 if m["igual"].all() else 1


if __name__ == "__main__":
    sys.exit(main())

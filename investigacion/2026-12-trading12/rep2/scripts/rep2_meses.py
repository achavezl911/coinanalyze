"""Los meses que la cinta reparada no tiene (`_control/meses_sin_dato.tsv`), como mascara de celdas desde 2020-01-01T00:00Z.

`prepara.py` copia este fichero junto a los guiones de cada estudio: es lo unico nuevo que importan. Un mes de la lista sale del
periodo para esa moneda y ese mercado; si la cuenta suma las tres bolsas, sale para las tres (la bolsa que falta no es un 0).

REP2_MESES: 0 no quita nada; 1 (lo decidido) quita la moneda y el mercado de cada fila; 2 quita el mes a las tres monedas del mercado.
"""
from __future__ import annotations

import csv
import os

import numpy as np

V2 = os.environ.get("REP2_V2", "/datos/derivados/v2")
MODO = int(os.environ.get("REP2_MESES", "1"))
DIA_MES = (np.datetime64("2020-01-01") + np.arange(4000)).astype("datetime64[M]").astype(str)


def lista() -> list[dict]:
    with open(f"{V2}/_control/meses_sin_dato.tsv", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def meses(activo: str, mercado: str, bolsa: str | None = None, modo: int | None = None) -> set[str]:
    """Meses fuera para (moneda, mercado). Sin `bolsa`, los de cualquiera de las tres: es lo que pide una suma de las tres."""
    modo = MODO if modo is None else modo
    if modo == 0:
        return set()
    return {x["mes"] for x in lista() if x["mercado"] == mercado and (modo == 2 or x["simbolo"] == activo) and bolsa in (None, x["bolsa"])}


def fuera(activo: str, mercado: str, n: int, minutos: int, bolsa: str | None = None, modo: int | None = None) -> np.ndarray:
    """True en las celdas de `minutos` minutos (la celda i empieza en 2020-01-01 + i * minutos) cuyo comienzo cae en un mes de la lista."""
    dia = np.isin(DIA_MES, sorted(meses(activo, mercado, bolsa, modo)))
    return dia[np.arange(n) * minutos // 1440]

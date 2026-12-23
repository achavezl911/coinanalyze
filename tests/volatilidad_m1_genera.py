"""T24-A · hace tests/fixtures/volatilidad_m1.json: lo que da m1.py, importado tal cual, sobre la cinta pública.

Se corre a mano donde están la cinta y duckdb (no en la CI):  python tests/volatilidad_m1_genera.py [--todo]
La prueba (tests/test_volatilidad.py) compara app/volatilidad.py con ese fichero. Con --todo no escribe nada: compara
aquí mismo la historia entera de la cinta, desde los cierres, y dice el error relativo mayor de cada cifra."""

from __future__ import annotations

import json
import sys
from datetime import UTC
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "investigacion/2026-12-revision/scripts"), str(RAIZ / "scripts"), str(RAIZ)]
import m1  # noqa: E402
import volatilidad_congela as vc  # noqa: E402

FICHERO = RAIZ / "tests/fixtures/volatilidad_m1.json"
DESDE = "2025-07-01"  # los 469 días fuera de muestra del estudio
CIERRES = ("2025-08-28", "2025-08-30")  # dos días enteros y, en medio, uno corto: 283 retornos, la bolsa no cruzó nada


def _pesos(rv: pd.Series, dias: pd.DatetimeIndex) -> dict[str, list[float]]:
    """Los de cada mes en m1.modelo (que no los devuelve): los de las filas anteriores a su primer día."""
    x, z, d = vc.filas_del_ajuste(rv)
    primeros = {f"{t:%Y-%m}": t for t in reversed(dias)}
    return {mes: np.linalg.lstsq(x[d < t], z[d < t], rcond=None)[0].tolist() for mes, t in sorted(primeros.items())}


def _nulo(v: float) -> float | None:
    return float(v) if np.isfinite(v) else None


def genera() -> dict:
    activos = {}
    for s in vc.ACTIVOS:
        c = vc.cierres(s)
        rv = m1.dias((np.log(c / c.shift())) ** 2)
        m = m1.modelo(rv).dropna().loc[DESDE:]
        z = np.log(rv.where(rv > 0))
        primero = m.index[0] - pd.Timedelta("30D")
        trozo = c.loc[str(pd.Timestamp(CIERRES[0]) - pd.Timedelta("5min")):CIERRES[1] + " 23:55"]
        activos[s] = {
            "primer_dia": str(primero.date()), "varianzas": [_nulo(v) for v in rv.loc[primero:m.index[-1]]],
            "ewma_previa": float(z.ewm(alpha=.1, adjust=False, ignore_na=True).mean().loc[primero - pd.Timedelta("1D")]),
            "pesos": _pesos(rv, m.index), "pesos_con_todo": _pesos(rv, pd.DatetimeIndex([rv.index[-1] + pd.Timedelta("1D")])).popitem()[1],
            "m1": [[str(t.date()), *map(float, f)] for t, f in zip(m.index, m[["HAR", "v3", "v9", "ayer", "EWMA"]].values, strict=True)],
            "cierres_desde": str(trozo.index[0]), "cierres": [_nulo(v) for v in trozo],
            "varianza_de_los_cierres": {str(t.date()): _nulo(rv[t]) for t in pd.date_range(*CIERRES)},
        }
    return {"columnas_m1": ["dia", "HAR", "v3", "v9", "ayer", "EWMA"], "activos": activos}


def todo() -> None:
    from app import volatilidad as v

    for s in vc.ACTIVOS:
        c = vc.cierres(s)
        rv = m1.dias((np.log(c / c.shift())) ** 2)
        cierres = {t.replace(tzinfo=UTC): x for t, x in zip(c.index.to_pydatetime(), c.to_numpy().tolist(), strict=True) if x == x}
        mias = {t: v.varianza_dia(cierres, t.date()) for t in rv.index}
        validas = rv.index[rv.notna()]
        assert [t for t in rv.index if mias[t][1] == 288] == list(validas)
        logs = {t: v.log_usable(*mias[t], v.ESTUDIO) for t in rv.index}
        m = m1.modelo(rv).dropna()
        pesos, estado, peor = _pesos(rv, m.index), None, dict.fromkeys(("varianza", "HAR", "v3", "v9", "ayer", "EWMA"), 0.0)
        for i, t in enumerate(rv.index):
            if t in m.index:
                f = v.camino([logs[u] for u in rv.index[i - 30:i]], pesos[f"{t:%Y-%m}"], v.ESTUDIO)
                da = {"HAR": f[0], "v3": v.sigma(f, 3) ** 2, "v9": v.sigma(f, 9) ** 2, "ayer": np.exp(logs[rv.index[i - 1]]), "EWMA": np.exp(estado)}
                for k, x in da.items():
                    peor[k] = max(peor[k], abs(x / m.at[t, k] - 1))
            if t in validas:
                peor["varianza"] = max(peor["varianza"], abs(mias[t][0] / rv[t] - 1))
            estado = v.ewma_log([logs[t]], estado)
        print(s, len(m), "días pronosticados,", len(validas), "varianzas; error relativo mayor:", {k: f"{x:.1e}" for k, x in peor.items()})


if __name__ == "__main__":
    if "--todo" in sys.argv:
        todo()
    else:
        FICHERO.write_text(json.dumps(genera()) + "\n", encoding="utf-8")
        print(FICHERO, FICHERO.stat().st_size)

"""CONFIRMACION con lo congelado (preregistro/CONGELADO.md). No elige nada: las hipotesis, los signos, las fechas y el criterio estan fijos aqui.

  confirma.py ensayo              la maquina sobre `seleccion`: tiene que devolver las cifras ya publicadas. No mira nada nuevo.
  confirma.py usado               UNA mirada al tramo ya usado (2025-07-01..2026-12-15). Si ya se hizo, se niega.
  confirma.py futuro lectura_1    datos desde 2026-12-23T00:00Z hasta 2027-07-01 (solo las colas).
  confirma.py futuro lectura_2    hasta 2028-01-01 (las demas). El carry, el primer 1 de enero o de julio en que tenga 30 casos.

Para `futuro` hace falta la base de 1 min alargada con los mismos ficheros publicos y propios: TDISC_SALIDA=<carpeta nueva>
TDISC_FIN=<dia siguiente al ultimo> py.sh base.py y, con las mismas variables, t52.py avisos. Antes de la fecha se niega; despues, una sola vez.
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime

import comun as C
import numpy as np
import pandas as pd
import t52
import t53
import t57

INICIO = "2026-12-23"
LECTURAS = {"lectura_1": "2027-07-01", "lectura_2": "2028-01-01"}
CARRY = ["2028-01-01", "2028-07-01", "2029-01-01", "2029-07-01", "2030-01-01", "2030-07-01", "2031-01-01"]
MODELO = {"1h": "sigma_hora", "4h": "sigma_hora", "1d": "sigma"}  # el de mejor Brier medio en ajuste entre los que valen a ese plazo (T53.md)
# hipotesis congelada -> (signo que tiene que salir, lectura)
CONGELADO = {"cola_1h": (-1, "lectura_1"), "cola_4h": (-1, "lectura_1"), "cola_1d": (-1, "lectura_1"), "Q1b_mas_alla": (-1, "lectura_2"), "Q2a_cascada_SOL-BTC": (-1, "lectura_2"),
             "Q4a_24h": (-1, "lectura_2"), "Q3_contradicciones": (1, "lectura_2"), "carry_7d_neto": (1, "carry")}
CLASES_T52 = ["tendencia_1h", "tendencia_4h", "tendencia_1d", "ballena", "pasivo_1h", "pasivo_4h", "pasivo_8h", "divergencia_1h", "divergencia_4h", "rango_rompe"]


def colas(precios: dict, tramo: str) -> tuple[list[dict], pd.DataFrame]:
    d = t53.con_modelos(t53.tabla_casos(precios, ("ajuste", tramo)), t53.X_DECIDE, tramo)
    todos, filas, sesgo = C.bloques(tramo), [], []
    for h, m in MODELO.items():
        g = d[d["h"] == h]
        r = C.media(((g[m] - g["y"]) ** 2 - (g["base"] - g["y"]) ** 2).to_numpy(), C.mes_de(g["e"]), todos)
        filas.append({"hipotesis": f"cola_{h}", "unidad": f"Brier, {m} - frecuencia pasada", "n_ef": C.n_efectivo(g["e"], t53.HORIZONTES[h]), **r})
        for t, w in g[g["ter"] >= 0].groupby("ter"):
            r = C.media((w["y"] - w[m]).to_numpy(), C.mes_de(w["e"]), todos)
            sesgo.append({"tramo": tramo, "h": h, "X": t53.X_DECIDE[h], "modelo": m, "tercil": t53.TERCIL[t], "n": r["n"], "n_ef": C.n_efectivo(w["e"], t53.HORIZONTES[h]), "dicho": w[m].mean(),
                          "visto": w["y"].mean(), "visto-dicho": r["x"], "li": r["li"], "ls": r["ls"], "calibrada": "si" if r["li"] <= 0 <= r["ls"] else "no"})
    return filas, pd.DataFrame(sesgo)


def mide(tramo: str, cuales: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Solo lo congelado: las demas cifras que calculan de paso las funciones de cada tarea se tiran sin mirarlas ni escribirlas."""
    escribe, C.escribe = C.escribe, lambda *a, **k: None
    try:
        reg, filas, sesgo = C.Registro("CONFIRMA"), [], pd.DataFrame()
        precios = {s: C.Precio(s) for s in C.ACTIVOS} if set(cuales) & {"cola_1h", "Q1b_mas_alla", "Q2a_cascada_SOL-BTC", "Q4a_24h"} else {}
        if "cola_1h" in cuales:
            filas, sesgo = colas(precios, tramo)
        for hip, f in (("Q1b_mas_alla", t53.q1), ("Q2a_cascada_SOL-BTC", t53.q2), ("Q4a_24h", t53.q4)):
            if hip in cuales:
                f(precios, reg, (tramo,))
        if "Q3_contradicciones" in cuales:
            t52.q3(t52.avisos(tuple(C.TRAMOS)), CLASES_T52, reg, (tramo,))  # todos los tramos: cada clase empieza a contar en su primer aviso
        if "carry_7d_neto" in cuales:
            t57.carry({s: t57.Mercado(s) for s in C.ACTIVOS}, reg, (tramo,))
    finally:
        C.escribe = escribe
    for x in reg.filas:
        if x["hipotesis"] in cuales:
            filas.append({"hipotesis": x["hipotesis"], "unidad": x["unidad"], "n_ef": x["n_ef"], "n": x["n"], "nc": x["n_control"], "x": x["efecto"], "li": x["li"], "ls": x["ls"], "p": x["p"], "control": x["control"]})
    d = pd.DataFrame(filas).rename(columns={"x": "efecto", "nc": "n_control"})
    d.insert(0, "tramo", tramo)
    d.loc[d["n_ef"] < 30, "p"] = np.nan
    d["holm"] = C.holm(d["p"])
    signo = d["hipotesis"].map({k: v[0] for k, v in CONGELADO.items()})
    d["veredicto"] = np.select([d["n_ef"] < 30, (d["holm"] < 0.05) & (np.sign(d["efecto"]) == signo), (d["holm"] < 0.05), np.sign(d["efecto"]) == signo],
                               ["SIN CALIBRAR", "SE MANTIENE", "AL REVES", "mismo signo, sin prueba"], "no se mantiene")
    return d, sesgo


def frecuencias(tramo: str) -> pd.DataFrame:
    """Avisos por semana y moneda de cada clase que quedo: la regla era no pasar de 10."""
    a, z = (C.a_minuto(x) for x in C.TRAMOS[tramo])
    d = pd.read_parquet(t52.AVISOS)
    d = d[(d["e"] >= a) & (d["e"] < z) & (d["clase"] != "rafaga")]
    t = (d.groupby(["clase", "s"]).size() / ((z - a) / 10080)).unstack(fill_value=0).reset_index()
    t["pasa_de_10"] = np.where(t[C.ACTIVOS].max(axis=1) > t52.TOPE_SEMANA, "si", "no")
    return t


def una_vez(nombre: str, d: pd.DataFrame, sesgo: pd.DataFrame) -> None:
    C.escribe(d, f"CONFIRMA_{nombre}")
    if len(sesgo):
        C.escribe(sesgo, f"CONFIRMA_{nombre}_sesgo", 4)
    print(d.to_string())
    print(sesgo.to_string())


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("ensayo", "usado", "futuro"):
        sys.exit(__doc__)
    que = sys.argv[1]
    if que == "ensayo":
        una_vez("ensayo", *mide("seleccion", list(CONGELADO)))
        return
    if que == "usado":
        if (C.TABLAS / "CONFIRMA_usado.tsv").exists():
            sys.exit("el tramo usado ya se miro: esta en tablas/CONFIRMA_usado.tsv")
        una_vez("usado", *mide("usado", list(CONGELADO)))
        C.escribe(frecuencias("usado"), "CONFIRMA_usado_frecuencia", 3)
        return
    cual = sys.argv[2] if len(sys.argv) > 2 else ""
    ahora = datetime.now(UTC).strftime("%Y-%m-%d")
    if cual in LECTURAS:
        fin, hip = LECTURAS[cual], [k for k, v in CONGELADO.items() if v[1] == cual]
    elif cual in CARRY:
        fin, hip = cual, ["carry_7d_neto"]
    else:
        sys.exit(f"di que lectura: {', '.join([*LECTURAS, *CARRY])}")
    if ahora < fin:
        sys.exit(f"{cual}: no se mira antes del {fin} (hoy es {ahora})")
    if (C.TABLAS / f"CONFIRMA_{cual}.tsv").exists():
        sys.exit(f"{cual} ya se leyo: tablas/CONFIRMA_{cual}.tsv")
    n = len(C.carga("BTC", ["c"])["c"])
    if n < C.a_minuto(fin):
        sys.exit(f"la base acaba el {C.a_fecha([n])[0]:%Y-%m-%d}: alargala hasta el {fin}")
    C.TRAMOS["futuro"] = (INICIO, fin)
    if cual in CARRY:  # se decide por el numero de casos, sin ver el resultado
        d, _ = mide("futuro", hip)
        if d["n_ef"].iloc[0] < 30:
            sys.exit(f"carry: {d['n_ef'].iloc[0]} casos que no se pisan, hacen falta 30. No se ensena la cifra; prueba en la fecha siguiente")
        una_vez(cual, d, pd.DataFrame())
        return
    una_vez(cual, *mide("futuro", hip))
    C.escribe(frecuencias("futuro"), f"CONFIRMA_{cual}_frecuencia", 3)


if __name__ == "__main__":
    main()

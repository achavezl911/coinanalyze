"""EXPLORATORIO: el micro rango que puso de ejemplo el dueno (2026-12-06 06:00 CDMX en adelante) con la captura propia, y que
habria dicho la definicion de B.md en aquellos dias. El precio es el medio de cada minuto: el alto y el bajo salen algo cortos."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np
from a_explora import FLUJO, T1, conexion, propio
from lib import ACTIVOS, SEMILLA, T0, TRAMOS, carga, escribe_tsv, remuestrea, rv_diaria, sigma_m1
from rango import confirma, salida, vueltas
from sucesos import DIA, Serie
from t39 import BLOQUE, PURGA


def cuando(m: int) -> str:
    return (datetime.fromtimestamp(T1 * 60, UTC) + timedelta(minutes=int(m))).strftime("%Y-%m-%dT%H:%MZ")


def calma() -> list[dict]:
    """¿Dura mas el micro rango por ser rango, o porque las ultimas 24 h fueron tranquilas? La misma cuenta de B9 con las bandas al azar
    escaladas por la volatilidad REAL de las 24 h previas de cada instante, no por la prevista."""
    out = []
    for t in ("ajuste", "seleccion"):
        a_, b_ = TRAMOS[t]
        y, bl = [], []
        for a in ACTIVOS:
            S, rng = Serie(a, "perpetuo"), np.random.default_rng(SEMILLA + 400 + ACTIVOS.index(a))
            r2 = np.nan_to_num(np.diff(S.c[4::5], prepend=np.nan)) ** 2
            ac = np.concatenate([[0.0], np.cumsum(r2)])

            def real(m: int) -> float:
                return float(np.sqrt(ac[m // 5] - ac[m // 5 - 288]))  # noqa: B023

            for r in confirma(S, 24):
                if not a_ <= r["t"] < b_ - PURGA["micro"]:
                    continue
                p, s0, x = float(S.c[r["t"] - 1]), real(r["t"]), []
                for d in rng.permutation(np.arange(a_ // DIA + 2, (b_ - PURGA["micro"]) // DIA)):
                    u = int(d) * DIA + r["t"] % DIA
                    if abs(u - r["t"]) >= DIA and np.isfinite(S.c[u - 1]) and real(u) > 0:
                        q, k = float(S.c[u - 1]), real(u) / s0
                        x.append(np.log((salida(S, u, q + (r["lo"] - p) * k, q + (r["hi"] - p) * k, 24)[0] - u) / 60))
                    if len(x) == 20:
                        break
                y.append(np.log((r["fin"] - r["t"]) / 60) - np.mean(x)), bl.append(r["t"] // BLOQUE["micro"])
        out.append({"tramo": t, "que": "micro rango: ln(horas hasta salir) - bandas al azar a escala de la volatilidad real de las 24 h previas",
                    **remuestrea(np.array(y), np.array(bl))})
    return out


def main() -> None:
    q = calma()
    escribe_tsv("B_EXPLORATORIO.tsv", q, ["tramo", "que", "n", "n_ef", "bloques", "efecto", "lo", "hi", "p"])
    print(q)
    con = conexion()
    o = propio(con, "BTC")
    c = np.log(o["px"])
    d0 = T1 // 1440 - int(T0.timestamp()) // 86400  # dia de la rejilla en que empieza la captura propia
    rv = np.concatenate([rv_diaria(carga("BTC", "cierre"))[:d0], rv_diaria(o["px"])])
    s, _ = sigma_m1(np.append(rv, np.nan))
    S = SimpleNamespace(c=c, h=c, l=c, sig=s[d0:])
    filas = []
    for L, nom in ((24, "micro"), (48, "micro de 48 h (solo aqui)")):
        for r in confirma(S, L):
            if r["t"] >= 26 * 1440:
                filas.append({"que": nom, "confirmado": cuando(r["t"]), "bajo": np.exp(r["lo"]), "alto": np.exp(r["hi"]), "ancho_pct": 100 * (r["hi"] - r["lo"]),
                              "ancho_sigmas": (r["hi"] - r["lo"]) / (r["s"] * np.sqrt(L / 24)), "posicion": r["x"], "sale": {1: "arriba", -1: "abajo", 0: "no"}[r["sale"]],
                              "salida": cuando(r["fin"])})
    # la ventana del dueno, tal cual
    i, f = (int((datetime(2026, 12, *q, tzinfo=UTC).timestamp()) // 60 - T1) for q in ((6, 12, 0), (9, 7, 30)))
    x = c[i:f]
    lo, hi = np.nanmin(x), np.nanmax(x)
    sg = s[d0 + f // 1440]
    r = con.execute(f"SELECT venue LIKE '%spot%' AS sp, sum(cu - vu), sum(cu + vu), count(DISTINCT venue) FROM {FLUJO} WHERE symbol LIKE 'BTC%' AND "
                    f"epoch(minuto)::BIGINT // 60 - {T1} BETWEEN {i} AND {f - 1} GROUP BY 1 ORDER BY 1").fetchall()
    nota = "; ".join(f"{'spot' if a else 'futuros'}: neto {b / 1e6:+.0f} M USD de {g / 1e9:.1f} mil M ({100 * b / g:+.2f} %), {n} bolsas" for a, b, g, n in r)
    w = slice(i // 5, f // 5)
    with np.errstate(invalid="ignore"):
        p = o["ok"][w] & (o["ab"][w] > 0) & (o["ab"][w] >= o["Q"][w])
    lados = -np.sign(o["D"][w][p])
    nota += f"; puntos en futuros: {int((lados > 0).sum())} de compra pasiva y {int((lados < 0).sum())} de venta pasiva; minutos medidos {100 * np.isfinite(x).mean():.0f} %"
    filas.append({"que": "la ventana del dueno", "confirmado": cuando(i), "bajo": np.exp(lo), "alto": np.exp(hi), "ancho_pct": 100 * (hi - lo),
                  "ancho_sigmas": (hi - lo) / (sg * np.sqrt((f - i) / 1440)), "posicion": (x[np.isfinite(x)][-1] - lo) / (hi - lo), "sale": f"vueltas: {vueltas(x[4::5], lo, hi)}",
                  "salida": cuando(f), "nota": nota})
    escribe_tsv("B_EJEMPLO.tsv", filas, ["que", "confirmado", "bajo", "alto", "ancho_pct", "ancho_sigmas", "posicion", "sale", "salida", "nota"])
    for q in filas:
        print({k: (round(float(v), 3) if isinstance(v, float) else v) for k, v in q.items()})


if __name__ == "__main__":
    main()

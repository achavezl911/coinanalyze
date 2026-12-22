"""EXPLORATORIO: el micro rango que puso de ejemplo el dueno (2026-12-06 06:00 CDMX en adelante) con la captura propia, y que
habria dicho la definicion de B.md en aquellos dias. El precio es el medio de cada minuto: el alto y el bajo salen algo cortos."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np
from a_explora import FLUJO, T1, conexion, propio
from lib import T0, carga, escribe_tsv, rv_diaria, sigma_m1
from rango import confirma, vueltas


def cuando(m: int) -> str:
    return (datetime.fromtimestamp(T1 * 60, UTC) + timedelta(minutes=int(m))).strftime("%Y-%m-%dT%H:%MZ")


def main() -> None:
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

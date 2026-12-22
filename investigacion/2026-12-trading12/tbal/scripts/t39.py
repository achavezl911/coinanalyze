"""Familia B: ¿la etiqueta de compra o venta de un micro rango acierta por donde sale? (preregistro/B.md)"""

from __future__ import annotations

import numpy as np
from a_ballena import media
from lib import (
    ACTIVOS,
    COSTE_PB,
    ESTRES_PB,
    FRICCION_PB,
    SEMILLA,
    TRAMOS,
    escribe_tsv,
    exige_preregistro,
    holm,
    remuestrea,
)
from rango import LIMITE, TAM, E, confirma, entradas, etiquetas, salida
from sucesos import DIA, Serie

TR = ("ajuste", "seleccion")
PURGA = {"micro": 5 * DIA, "rango": 35 * DIA}
BLOQUE = {"micro": 14 * DIA, "rango": 42 * DIA}


def junta() -> list[dict]:
    """Todos los rangos de los dos tramos con sus etiquetas, su salida, su dinero y la duracion de sus bandas al azar."""
    out = []
    for a in ACTIVOS:
        P, X, oi, fund = entradas(a)
        fc = np.concatenate([[0.0], np.cumsum(np.nan_to_num(fund))])
        rng = np.random.default_rng(SEMILLA + 300 + ACTIVOS.index(a))
        for tam, L in TAM.items():
            for r in confirma(P, L):
                tr = next((t for t in TR if TRAMOS[t][0] <= r["t"] < TRAMOS[t][1] - PURGA[tam]), None)
                if tr is None:
                    continue
                ret = 1e4 * (float(P.c[r["fin"] - 1]) - float(P.c[r["t"] - 1]))
                out.append(r | etiquetas(P, X, r, oi, fund) | {
                    "activo": a, "tam": tam, "tramo": tr, "bl": r["t"] // BLOQUE[tam], "ret": ret, "fund": 1e4 * (fc[r["fin"]] - fc[r["t"]]),
                    "dura": np.log((r["fin"] - r["t"]) / 60), "durac": banda(P, r, tr, tam, rng)})
    return out


def banda(P: Serie, r: dict, tr: str, tam: str, rng: np.random.Generator) -> float:
    """Media de ln(horas hasta salir) de 20 bandas al azar a las mismas distancias en sigmas. Sin salida = el limite, en los dos lados."""
    a, b = TRAMOS[tr]
    p = float(P.c[r["t"] - 1])
    x = []
    for d in rng.permutation(np.arange(a // DIA, (b - PURGA[tam]) // DIA)):
        t = int(d) * DIA + r["t"] % DIA
        if t < 1 or not np.isfinite(P.sig[d]) or not np.isfinite(P.c[t - 1]) or abs(t - r["t"]) < DIA:
            continue
        q, k = float(P.c[t - 1]), float(P.sig[d]) / r["s"]
        x.append(np.log((salida(P, t, q + (r["lo"] - p) * k, q + (r["hi"] - p) * k, r["L"])[0] - t) / 60))
        if len(x) == 20:
            break
    return float(np.mean(x)) if x else np.nan


def acierto(rs: list[dict], et: str) -> dict:
    """Por rango con etiqueta y salida: acierto y dinero menos los de sus 20 vecinos por posicion, con el mismo lado."""
    v = [r for r in rs if r["sale"]]
    x, s, ret = (np.array([r[k] for r in v], float) for k in ("x", "sale", "ret"))
    o = {k: [] for k in ("ac", "acc", "pb", "pbc", "neto", "bl")}
    for i, r in enumerate(v):
        lado = r[et]
        if not lado:
            continue
        d = np.abs(x - x[i])
        d[i] = np.inf
        k = np.argsort(d, kind="stable")[:20]
        o["ac"].append(float(s[i] == lado)), o["acc"].append(float((s[k] == lado).mean()))
        o["pb"].append(lado * ret[i]), o["pbc"].append(float((lado * ret[k]).mean()))
        o["neto"].append(lado * ret[i] - COSTE_PB - FRICCION_PB - lado * r["fund"]), o["bl"].append(r["bl"])
    return {k: np.array(y) for k, y in o.items()}


def main() -> None:
    exige_preregistro("B.md")
    R = junta()
    filas = []
    for t in TR:
        for i, (tam, et) in enumerate([("micro", e) for e in (*E, "CONJUNTO")] + [("rango", "CONJUNTO")]):
            rs = [r for r in R if r["tramo"] == t and r["tam"] == tam]
            o = acierto(rs, et)
            z = remuestrea(o["ac"] - o["acc"], o["bl"])
            z["media"], z["control"] = o["ac"].mean(), o["acc"].mean()
            n, g = remuestrea(o["neto"], o["bl"]), remuestrea(o["pb"] - o["pbc"], o["bl"])
            filas.append({"contraste": f"B{i + 1}", "tramo": t, "que": f"{tam}: {et} acierta la salida - control por posicion", **z,
                          "bruto_pb": o["pb"].mean(), "neto_pb": n["efecto"], "neto_lo": n["lo"], "neto_hi": n["hi"], "neto_estres_pb": n["efecto"] - ESTRES_PB,
                          "contra_control_pb": g["efecto"], "nota": f"etiqueta de compra en el {100 * np.mean([r[et] > 0 for r in rs if r[et]]):.0f} %"})
        for i, tam in enumerate(TAM):
            rs = [r for r in R if r["tramo"] == t and r["tam"] == tam]
            z = remuestrea(np.array([r["dura"] - r["durac"] for r in rs]), np.array([r["bl"] for r in rs]))
            z["media"], z["control"] = np.exp(np.mean([r["dura"] for r in rs])), np.exp(media(r["durac"] for r in rs))
            x = np.array([r["x"] for r in rs if r["sale"]])
            s = np.array([r["sale"] for r in rs if r["sale"]])
            pos = ", ".join(f"{n} {100 * np.mean(s[k] > 0):.0f} % (n {k.sum()})" for n, k in (("abajo", x < 1 / 3), ("medio", (x >= 1 / 3) & (x <= 2 / 3)), ("arriba", x > 2 / 3)))
            filas.append({"contraste": f"B{9 + i}", "tramo": t, "que": f"{tam}: ln(horas hasta salir) - bandas al azar (media y control en horas)", **z,
                          "nota": f"sin salida en {LIMITE} L: {sum(not r['sale'] for r in rs)} de {len(rs)}; ancho mediano {100 * np.median([r['hi'] - r['lo'] for r in rs]):.1f} %; "
                                  f"sale hacia arriba segun donde estaba el precio: {pos}"})
        g = [x for x in filas if x["tramo"] == t]
        assert len(g) == 10
        for x, p in zip(g, holm([x["p"] for x in g]), strict=True):
            x["p_holm"] = p
    cab = ["contraste", "tramo", "que", "n", "n_ef", "bloques", "media", "control", "efecto", "lo", "hi", "p", "p_holm", "bruto_pb", "neto_pb", "neto_lo", "neto_hi",
           "neto_estres_pb", "contra_control_pb", "nota"]
    escribe_tsv("T39_RANGOS.tsv", filas, cab)
    for x in filas:
        print("\t".join(f"{x.get(k, ''):.3g}" if isinstance(x.get(k), float) else str(x.get(k, "")) for k in cab if k != "bloques"))


if __name__ == "__main__":
    main()

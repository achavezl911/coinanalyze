"""El protocolo cerrado de preregistro/CONGELADO.md. `confirma.py usado` (ya corrido, una vez) o `confirma.py futuro`.

Para el futuro: ampliar la cinta de V2, y con TBAL_FIN y TBAL_DATOS nuevos correr rejilla.py, d1_umbral.py y esto.
Antes de la fecha de cada medida no da cifras; despues, solo mira hasta esa fecha.
"""

from __future__ import annotations

import csv
import sys

import numpy as np
from a_ballena import BLOQUE, media
from d1_umbral import cola, histogramas, reglas
from lib import (
    ACTIVOS,
    AQUI,
    N_MIN,
    SEMILLA,
    TRAMOS,
    carga,
    escribe_tsv,
    exige_preregistro,
    holm,
    minuto,
    remuestrea,
    sha256,
)
from rango import confirma
from sucesos import DIA, Serie, azar, eventos, magnitud
from t39 import PURGA, banda

HASTA = {"F1": "2027-04-01", "F2": "2027-09-01", "F3": "2028-07-01"}  # excluido
SIGNO = {"F1": -1, "F2": 1, "F3": 1}
USA = ("lib.py", "puntos.py", "sucesos.py", "rango.py", "d1_umbral.py", "a_ballena.py", "t39.py", "confirma.py")


def intacto() -> None:
    """El codigo es el congelado: mismo sha que en HASHES.tsv."""
    with open(AQUI / "HASHES.tsv", encoding="utf-8") as f:
        h = {x["fichero"]: x["sha256"] for x in csv.DictReader(f, delimiter="\t")}
    mal = [u for u in USA if h.get(f"scripts/{u}") != sha256(AQUI / "scripts" / u)]
    if mal:
        raise SystemExit(f"codigo distinto del congelado: {mal}")


def f1(t: str) -> list[dict]:
    out = []
    hs = histogramas()
    a_, b_ = (x // DIA for x in TRAMOS[t])
    for m in ("perpetuo", "spot"):
        y, bl = [], []
        for a in ACTIVOS:
            dia, tr, _ = hs[a, m]
            u = reglas(dia)
            for d in range(a_, b_):
                if tr[d].sum() > 0 and np.isfinite(u["V1"][d]) and np.isfinite(u["V3"][d]):
                    e = [abs(np.log(max(cola(tr[d], u[v][d]) / tr[d].sum(), 1e-6) / 0.10)) for v in ("V3", "V1")]
                    y.append(e[0] - e[1]), bl.append(d // 30)
        out.append({"medida": "F1", "tipo": m, "que": "umbral diario - semanal, error de cuota", **remuestrea(np.array(y), np.array(bl))})
    return out


def f2(t: str) -> list[dict]:
    out = []
    for m in ("perpetuo", "spot"):
        y, bl = [], []
        for a in ACTIVOS:
            S = Serie(a, m)
            evs = eventos(S, t)
            for e, c in zip(evs, azar(S, evs, t), strict=True):
                y.append(magnitud(S, e["t"]) - media(magnitud(S, x["t"]) for x in c)), bl.append(e["t"] // BLOQUE)
        out.append({"medida": "F2", "tipo": m, "que": "magnitud 4 h tras un punto - AZAR (sigmas)", **remuestrea(np.array(y), np.array(bl))})
    return out


def f3(t: str) -> list[dict]:
    y, bl = [], []
    for a in ACTIVOS:
        P, rng = Serie(a, "perpetuo"), np.random.default_rng(SEMILLA + 300 + ACTIVOS.index(a))
        for r in confirma(P, 24):
            if TRAMOS[t][0] <= r["t"] < TRAMOS[t][1] - PURGA["micro"]:
                y.append(np.log((r["fin"] - r["t"]) / 60) - banda(P, r, t, "micro", rng)), bl.append(r["t"] // BLOQUE)
    return [{"medida": "F3", "tipo": "perpetuo", "que": "micro rango: ln(horas hasta salir) - bandas al azar", **remuestrea(np.array(y), np.array(bl))}]


def main() -> None:
    modo = sys.argv[1] if len(sys.argv) > 1 else ""
    if modo not in ("usado", "futuro"):
        raise SystemExit("confirma.py usado | futuro")
    exige_preregistro("CONGELADO.md")
    filas = []
    if modo == "usado":
        filas = f2("usado") + f3("usado")
        for x, p in zip(filas, holm([x["p"] for x in filas]), strict=True):
            x["p_holm"] = p
    else:
        intacto()
        for k, f in (("F1", f1), ("F2", f2), ("F3", f3)):
            if minuto(HASTA[k]) > N_MIN:
                print(f"{k}: todavia no; hacen falta datos hasta {HASTA[k]} (excluido)")
                continue
            TRAMOS["futuro"] = (minuto("2026-12-23"), minuto(HASTA[k]))
            cob = min(np.isfinite(carga(a, "cierre")[slice(*TRAMOS["futuro"])]).mean() for a in ACTIVOS)
            if cob < 0.95:
                print(f"{k}: cobertura {100 * cob:.1f} %, por debajo del 95 %: no se mide")
                continue
            filas += f("futuro")
        for x in filas:  # Holm sobre los 5 contrastes del protocolo aunque aun falten medidas: lo prudente
            x["p_holm"] = min(1.0, 5 * x["p"])
            x["confirma"] = "si" if x["p_holm"] < 0.05 and np.sign(x["efecto"]) == SIGNO[x["medida"]] else "no"
        if not filas:
            return
    for x in filas:
        x["tramo"] = "tramo ya usado" if modo == "usado" else "futuro"
    cab = ["medida", "tramo", "tipo", "que", "n", "n_ef", "bloques", "efecto", "lo", "hi", "p", "p_holm", "confirma"]
    escribe_tsv(f"CONFIRMA_{modo.upper()}.tsv", filas, cab)
    for x in filas:
        print({k: (round(float(v), 4) if isinstance(v, float) else v) for k, v in x.items() if k in cab})


if __name__ == "__main__":
    main()

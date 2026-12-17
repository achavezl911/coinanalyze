"""Holm por familia y HIPOTESIS.tsv. uso: ensambla.py --fase desarrollo|sellado
desarrollo: Holm sobre DESARROLLO; escribe tablas/a_confirmar.tsv (lista congelada antes de abrir el sellado).
sellado: Holm entre las que pasaron (por familia); decision final; escribe HIPOTESIS.tsv completo."""
import glob
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib_mt32 import PUB, escribe_tsv, lee_tsv

fase = sys.argv[sys.argv.index("--fase") + 1]
sal = f"{PUB}/tablas"
SIEMPRE = ("A", "C3")
SIN_HOLM = ("A", "B-sec")


def holm(p):
    p = np.asarray(p, dtype=float)
    m, orden, aj, previo = len(p), np.argsort(p), np.empty(len(p)), 0.0
    for rango, i in enumerate(orden):
        previo = max(previo, min(1.0, (m - rango) * p[i]))
        aj[i] = previo
    return aj


def num(x):
    return float("nan") if x in ("NA", "") else float(x)


def carga(f):
    filas = lee_tsv(f"{sal}/pruebas_AB_{f}.tsv") + lee_tsv(f"{sal}/pruebas_CD_{f}.tsv")
    for r in filas:
        for k in ("valor", "ic95_inf", "ic95_sup", "se", "p_bruta"):
            r[k] = num(r[k])
    return filas


dev = carga("desarrollo")
fams = sorted({r["familia"] for r in dev})
for fam in fams:
    fs = [r for r in dev if r["familia"] == fam]
    if fam in SIN_HOLM:
        for r in fs:
            r["p_holm"] = float("nan")
    else:
        ph = holm([r["p_bruta"] if np.isfinite(r["p_bruta"]) else 1.0 for r in fs])
        for r, v in zip(fs, ph):
            r["p_holm"] = float(v)
for r in dev:
    fam = r["familia"]
    if fam == "A":
        r["decision"] = "equivalente" if "equivalente=SI" in r["nota"] else "NO equivalente"
        r["pasa"] = True
    elif fam == "B-sec":
        r["decision"] = "secundaria (fuera de Holm)"
        r["pasa"] = False
    else:
        sig = r["p_holm"] < 0.05
        if fam.startswith("C3"):
            sig = sig and r["ic95_inf"] > 0
        r["pasa"] = sig or fam in SIEMPRE
        r["decision"] = ("rechaza H0 en desarrollo; pasa a confirmacion" if sig else
                         ("no rechaza H0; se confirma igualmente (principal)" if fam in SIEMPRE else "no rechaza H0 (Holm)"))

print("familia  n  rechazan_Holm  min_p_holm")
for fam in fams:
    fs = [r for r in dev if r["familia"] == fam]
    ns = sum(1 for r in fs if r["decision"].startswith("rechaza"))
    print(fam, len(fs), ns, min((r["p_holm"] for r in fs if np.isfinite(r["p_holm"])), default=float("nan")))
    if fam in ("C1", "D3", "B", "D1", "D2"):
        for r in sorted(fs, key=lambda r: r["p_bruta"])[:6]:
            print("   ", r["variante"], "| val", round(r["valor"], 4), "[", round(r["ic95_inf"], 4), round(r["ic95_sup"], 4), "] p", f"{r['p_bruta']:.2g}", "holm", f"{r['p_holm']:.2g}")

if fase == "desarrollo":
    escribe_tsv(f"{sal}/a_confirmar.tsv", [{"id": r["id"], "familia": r["familia"], "signo_desarrollo": int(np.sign(r["valor"])),
                                            "p_holm_desarrollo": r["p_holm"]} for r in dev if r["pasa"]])
    print("a confirmar:", sum(r["pasa"] for r in dev))
    sys.exit(0)

lista = {r["id"]: r for r in lee_tsv(f"{sal}/a_confirmar.tsv")}
sel = carga("sellado")
por_id = {r["id"]: r for r in sel}
for fam in fams:
    fs = [r for r in sel if r["familia"] == fam and r["id"] in lista and fam not in SIN_HOLM]
    if fs:
        ph = holm([r["p_bruta"] if np.isfinite(r["p_bruta"]) else 1.0 for r in fs])
        for r, v in zip(fs, ph):
            r["p_holm"] = float(v)
print("SELLADO: familia  llevadas  confirmadas")
for fam in fams:
    nl = nc = 0
    for r in [r for r in sel if r["familia"] == fam]:
        if fam == "A":
            r["p_holm"] = float("nan")
            r["decision"] = "CONFIRMADA: equivalente" if "equivalente=SI" in r["nota"] else "NO equivalente en el sellado"
            nl += 1
            nc += r["decision"].startswith("CONF")
        elif r["id"] in lista and "p_holm" in r:
            nl += 1
            mismo = int(np.sign(r["valor"])) == int(lista[r["id"]]["signo_desarrollo"])
            ok = r["p_holm"] < 0.05 and mismo and (not fam.startswith("C3") or r["ic95_inf"] > 0)
            if fam.startswith("C3") and not (r["ic95_inf"] > 0):
                ok = False
            r["decision"] = "CONFIRMADA en el sellado" if ok else "NO CONFIRMADA en el sellado" + ("" if mismo else " (signo contrario)")
            nc += ok
        else:
            r["p_holm"] = float("nan")
            r["decision"] = "descriptivo en el sellado (NO CONFIRMATORIO)"
    print(fam, nl, nc)
    if fam in ("B", "D1", "D2", "D3", "C1"):
        for r in [r for r in sel if r["familia"] == fam and r["decision"].startswith(("CONF", "NO CONF"))][:60]:
            d = [x for x in dev if x["id"] == r["id"]][0]
            print("   ", r["variante"], "| dev", round(d["valor"], 4), "| sell", round(r["valor"], 4), "[", round(r["ic95_inf"], 4), round(r["ic95_sup"], 4), "]", f"{r['p_holm']:.2g}", r["decision"][:13])

todas = []
for r in dev + sel:
    todas.append({"id": r["id"] + ("@D" if r["muestra"].startswith(("DESARROLLO", "seleccion")) else "@S"), "modulo": "mercados-t32", "familia": r["familia"],
                  "hipotesis": r["hipotesis"], "variante": r["variante"], "muestra": r["muestra"], "n_efectivo": r["n_efectivo"],
                  "estadistico": r["estadistico"], "valor": r["valor"], "ic95_inf": r["ic95_inf"], "ic95_sup": r["ic95_sup"],
                  "p_bruta": r["p_bruta"], "p_holm": r["p_holm"], "decision": r["decision"], "preregistrada": "SI",
                  "nota": (r["nota"] + "; " if r["nota"] else "") + f"bloques={r['bloques']}; pruebas en la familia={sum(1 for x in dev if x['familia'] == r['familia'])}"})
for f in sorted(glob.glob(f"{sal}/pruebas_EXP_*.tsv")):
    for r in lee_tsv(f):
        todas.append({"id": r["id"], "modulo": "mercados-t32", "familia": r["familia"], "hipotesis": r["hipotesis"], "variante": r["variante"],
                      "muestra": r["muestra"], "n_efectivo": r["n_efectivo"], "estadistico": r["estadistico"], "valor": r["valor"],
                      "ic95_inf": r["ic95_inf"], "ic95_sup": r["ic95_sup"], "p_bruta": r["p_bruta"], "p_holm": "NA",
                      "decision": "EXPLORATORIO: no decide nada", "preregistrada": "EXPLORATORIO", "nota": r["nota"]})
escribe_tsv(f"{PUB}/HIPOTESIS.tsv", todas)
print("HIPOTESIS.tsv filas", len(todas))

"""HIPOTESIS.tsv: todo lo probado, tambien lo descartado y lo exploratorio, con su clase. Con --hashes, ademas HASHES.tsv."""

from __future__ import annotations

import csv
import sys

import numpy as np
from lib import AQUI, escribe_tsv, sha256

CAB = ["id", "origen", "plan", "tipo", "hipotesis", "control", "tramo", "n", "n_ef", "efecto", "lo", "hi", "p", "p_holm", "neto_pb", "clase", "nota"]
CONTROL = {"D1": "regla semanal de produccion (V5: frente a V3)", "A1": "AZAR: 20 instantes, mismas sigmas", "A2": "el mismo reparto en AZAR", "A3": "FLUJO: 5 ventanas igual de grandes que movieron el precio",
           "A4m": "AZAR", "A5": "FLUJO", "A6": "el tamano mas repetido a la misma hora del dia anterior", "C": "nivel al azar a la misma distancia", "T48-Q1": "AZAR de cada moneda", "T48-Q2": "mismo volumen, repartido",
           "T48-Q3": "AZAR del mismo tramo de edad", "T48-Q4": "AZAR", "T48-Q5": "envejecer el mapa 120 min", "T49-Q1": "AZAR", "T49-Q2": "flujo barajado", "T49-Q3": "encoger el flujo en la misma proporcion",
           "T49-Q4": "AZAR", "T49-Q5": "las mismas horas fuera de minimos", "B": "20 rangos de posicion parecida", "B9": "bandas al azar a las mismas sigmas", "B10": "bandas al azar a las mismas sigmas",
           "E1": "AZAR", "E3": "la misma huella ANTES de la compra"}
PERO = {"A6": "el mismo tamano sale igual ANTES de la compra y en las compras: es un tamano corriente, no una entidad (A_EXPLORATORIO.tsv)",
        "A4m": "contra un flujo igual de grande que si movio el precio no pasa (A3)", "B9": "desaparece a escala de la volatilidad real de las 24 h previas (B_EXPLORATORIO.tsv): es calma que dura",
        "T49-Q2": "al azar saldrian MAS puntos, no menos", "D1 V0-V1": "el umbral fijo es peor"}


def lee(nombre: str) -> list[dict]:
    with open(AQUI / nombre, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def num(v) -> float:
    return float(v) if v not in ("", None) else np.nan


def clase(xs: list[dict]) -> str:
    """La clase de un contraste con sus dos tramos. CANDIDATA (preregistro/B.md y E.md): pasa Holm con efecto a favor en ajuste Y
    seleccion, y ademas el neto de costes es > 0 con un IC que no toca el 0 en los dos. Sin neto medido no puede serlo."""
    if min(num(x["n"]) for x in xs) < 30:
        return "SIN CALIBRAR"
    ef = [num(x["efecto"]) for x in xs]
    if not (all(num(x["p_holm"]) < 0.05 for x in xs) and np.sign(ef[0]) == np.sign(ef[1])):
        return "RUIDO"
    gana = min(ef) > 0 and all(num(x["neto_pb"]) > 0 and num(x.get("neto_lo")) > 0 for x in xs)
    return "CANDIDATA" if gana else "DESCRIPTOR"


def filas() -> list[dict]:
    out = []

    def pon(i, origen, plan, tipo, hip, control, x, prim=True, **mas):
        out.append({"id": i, "origen": origen, "plan": plan, "tipo": tipo, "hipotesis": hip, "control": control, "tramo": x["tramo"], "n": x.get("n", x.get("n_dias", "")),
                    "n_ef": x.get("n_ef", ""), "efecto": x.get("efecto", x.get("efecto_L", "")), "lo": x["lo"], "hi": x["hi"], "p": x["p"], "p_holm": x.get("p_holm", "") if prim else "",
                    "neto_pb": x.get("neto_pb", ""), "neto_lo": x.get("neto_lo", ""), "clase": "" if prim else "EXPLORATORIO", "nota": "", **mas})

    for x in lee("D1_CONTRASTES.tsv"):
        pon(f"D1 {x['contraste']}", "D1_CONTRASTES.tsv", "D.md", x["tipo"], f"umbral de orden grande: {x['contraste']}, error de la cuota", CONTROL["D1"], x)
    for x in lee("A_CONTRASTES.tsv"):
        pon(x["contraste"], "A_CONTRASTES.tsv", "A.md", x["tipo"], x["que"], CONTROL[x["contraste"]], x)
    for x in lee("T49_PREGUNTAS.tsv"):
        pon(x["pregunta"], "T49_PREGUNTAS.tsv", "A.md", x["tipo"], x["que"], CONTROL[x["pregunta"]], x, x["primario"] == "1")
    for x in lee("T48_MAPAS.tsv"):
        pon(x["familia"], "T48_MAPAS.tsv", "C.md", "perpetuo", x["que"], CONTROL[x["familia"] if "Q" in x["familia"] else "C"], x, x["primario"] == "1")
    for x in lee("T39_RANGOS.tsv"):
        pon(x["contraste"], "T39_RANGOS.tsv", "B.md", "perpetuo", x["que"], CONTROL.get(x["contraste"], CONTROL["B"]), x)
    for x in lee("E_CONTRASTES.tsv"):
        pon(x["contraste"], "E_CONTRASTES.tsv", "E.md", x["tipo"], x["que"], CONTROL["E1" if x["contraste"] in ("E1", "E2") else "E3"], x)
    for x in lee("E_ESCALERAS.tsv"):
        out.append({"id": "E exp.", "origen": "E_ESCALERAS.tsv", "plan": "E.md", "tipo": x["tipo"], "hipotesis": f"escaleras de ordenes iguales en el libro, {x['activo']}: % de fotos con escalera",
                    "control": "los mismos niveles con tamanos sacados de otros minutos de su bolsa", "tramo": "libro propio 12-06..12-21", "n": x["fotos_por_lado"],
                    "efecto": f"{float(x['pct_con_escalera']) - float(x['pct_azar']):.6g}", "clase": "SIN CALIBRAR", "nota": f"{x['pct_con_escalera']} % frente a {x['pct_azar']} % al azar"})
    for f in ("A_EXPLORATORIO.tsv", "B_EXPLORATORIO.tsv"):
        for x in lee(f):
            pon(f[0] + " exp.", f, "", x.get("tipo", "perpetuo"), x["que"], "el dicho en la frase", x, False)
    for x in lee("CONFIRMA_USADO.tsv"):
        pon(x["medida"], "CONFIRMA_USADO.tsv", "CONGELADO.md", x["tipo"], x["que"], "el de su familia", x | {"tramo": "usado"})
    # clase de cada contraste preregistrado: la deciden ajuste y seleccion juntos
    g = {}
    for x in out:
        if x["clase"] != "EXPLORATORIO" and x["tramo"] in ("ajuste", "seleccion"):
            g.setdefault((x["id"], x["tipo"], x["hipotesis"]), []).append(x)
    for (i, _, _), xs in g.items():
        assert len(xs) == 2, (i, len(xs))
        k = clase(xs)
        for x in xs:
            x["clase"], x["nota"] = k, PERO.get(i, "") if k in ("DESCRIPTOR", "CANDIDATA") else ""
    # las filas que cambiaron al quitar los OI a 0 llevan al lado su primera version (corrige_oi.py)
    antes = {(x["contraste"], x["tramo"]): x["primera_version"] for x in lee("OI_CORREGIDO.tsv") if x["cambia"] == "si"}
    for x in out:
        if x["origen"] in ("A_CONTRASTES.tsv", "T39_RANGOS.tsv") and (x["id"], x["tramo"]) in antes:
            x["nota"] = antes[x["id"], x["tramo"]]
    for x in out:
        if x["tramo"] == "usado":
            x["clase"], x["nota"] = "DESCRIPTOR", "tramo ya usado: no decide"
        elif x["tramo"].startswith("libro"):
            x["clase"] = "SIN CALIBRAR"
    return out


def main() -> None:
    f = filas()
    escribe_tsv("HIPOTESIS.tsv", f, CAB)
    pre = [x for x in f if x["clase"] not in ("EXPLORATORIO",) and x["tramo"] in ("ajuste", "seleccion")]
    print("contrastes preregistrados:", len(pre) // 2, "x 2 tramos =", len(pre), "| en el tramo usado:", sum(x["tramo"] == "usado" for x in f),
          "| exploratorios:", len(f) - len(pre) - sum(x["tramo"] == "usado" for x in f), "| filas:", len(f))
    for c in ("DESCRIPTOR", "RUIDO", "SIN CALIBRAR", "CANDIDATA"):
        print(c, sorted({f"{x['id']} {x['tipo']}" for x in pre if x["clase"] == c}))
    if "--hashes" in sys.argv:
        fs = sorted(p for p in AQUI.rglob("*") if p.is_file() and p.name != "HASHES.tsv" and "__pycache__" not in p.parts)
        escribe_tsv("HASHES.tsv", [{"fichero": str(p.relative_to(AQUI)), "sha256": sha256(p)} for p in fs])
        print("HASHES:", len(fs))


if __name__ == "__main__":
    main()

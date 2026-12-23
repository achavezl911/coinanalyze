"""T52-A · app/cambios_medido.json: lo que se midio de cada clase de cambio y los pesos de la sigma del dia, desde sus tablas.

    python tools/genera_cambios_medido.py --escribe     lo rehace
    python tools/genera_cambios_medido.py --comprueba   sale con 1 si el fichero no es el que dan las tablas

Las tablas son las del estudio T52 (investigacion/2026-12-trading12/tdisc/tablas, auditadas) y la del ajuste de la sigma con las
velas de 4 h (.../t52a/tablas/SIGMA4H.tsv, scripts/cinta.py sigma). Las cifras servidas son las del segundo tramo del estudio."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "app" / "cambios_medido.json"
DIR = "investigacion/2026-12-trading12/"
TABLAS = {n: f"{DIR}tdisc/tablas/{n}.tsv" for n in ("T52_frecuencia", "T52_contrastes", "T52_valor", "T52_Q4", "T52_Q5", "T52_huecos")}
TABLAS["SIGMA4H"] = f"{DIR}t52a/tablas/SIGMA4H.tsv"
TRAMO, PERIODO = "seleccion", "2024-01-01..2025-06-30"
N_MINIMO = 30  # casos que no se pisan; con menos, SIN CALIBRAR
CLASES = {  # la de la app -> la del estudio
    **{c: c for c in ("tendencia_1h", "tendencia_4h", "tendencia_1d", "ballena", "pasivo_1h", "pasivo_4h", "pasivo_8h", "divergencia_1h",
                      "divergencia_4h", "regimen_vol", "salto_oi", "empuja")},
    "rango_entra": "rango_entra", "rango_sale": "rango_rompe",
    "funding_signo": "funding_signo_binance", "funding_extremo": "funding_extremo_binance",
}
NOTAS = {
    "tendencia": "Medido con la regla del estudio (el patrón se repite en dos cierres). El registro de tendencias usa su definición E, "
                 "que además pide que el cierre no haya perdido el último extremo.",
    "ballena": "Medido con ejecuciones sueltas; aquí se cuentan órdenes (lo ejecutado en el mismo milisegundo), con el umbral de los "
               "siete días que acaban antes de ayer.",
}


def filas(tabla: str) -> list[dict[str, str]]:
    with (RAIZ / TABLAS[tabla]).open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def intervalo(contraste: dict[str, str] | None) -> dict[str, float] | None:
    return None if contraste is None else {k: round(float(contraste[o]), 3) for k, o in (("valor", "efecto"), ("li", "li"), ("ls", "ls"))}


def genera() -> dict[str, Any]:
    frec = {(f["clase"], f["moneda"]): round(float(f["por_semana"]), 2) for f in filas("T52_frecuencia") if f["tramo"] == TRAMO}
    contra = {f["hipotesis"]: f for f in filas("T52_contrastes") if f["tramo"] == TRAMO}
    valor = {f["clase"]: f for f in filas("T52_valor") if f["tramo"] == TRAMO}
    clases: dict[str, Any] = {}
    for clase, suya in CLASES.items():
        mag, direccion, v = contra.get(f"MAG_{suya}"), contra.get(f"DIR_{suya}"), valor[suya]
        calibra = int(v["n_ef"]) >= N_MINIMO
        dicen = {x["clase"] for x in (mag, direccion) if x is not None}
        clases[clase] = {
            "clase_medida": " / ".join(sorted(dicen)) if calibra and dicen else "SIN CALIBRAR",
            "periodo": PERIODO, "n": int(v["n"]), "n_efectivo": int(v["n_ef"]),
            "por_semana": {m: frec[suya, m] for m in ("BTC", "ETH", "SOL") if (suya, m) in frec},
            "recorrido_24h_sigmas": intervalo(mag) if calibra else None,
            "direccion_24h_sigmas": intervalo(direccion) if calibra else None,
        }
        nota = NOTAS.get(clase.split("_")[0])
        if nota:
            clases[clase]["nota"] = nota
    huecos = filas("T52_huecos")
    clases["hueco"] = {"clase_medida": "HECHO", "periodo": "2026-11-19..2026-12-15", "n": sum(int(f["huecos"]) for f in huecos if f["moneda"] == "BTC"),
                       "por_semana_y_bolsa": {f["bolsa"]: round(float(f["por_semana"]), 2) for f in huecos if f["moneda"] == "BTC"}}
    clases["funding_intervalo"] = {"clase_medida": "SIN CALIBRAR", "periodo": PERIODO, "n": 0, "n_efectivo": 0, "por_semana": {},
                                   "recorrido_24h_sigmas": None, "direccion_24h_sigmas": None,
                                   "nota": "Es un hecho de la bolsa: en el periodo del estudio no cambió ni una vez en estas monedas y no se midió nada detrás."}
    q5 = next(f for f in filas("T52_Q5") if f["tramo"] == TRAMO and f["que"] == "los tres marcos")
    q4 = [f for f in filas("T52_Q4") if f["tramo"] == TRAMO and f["estado_nuevo"] == "los dos"]
    sigma = filas("SIGMA4H")
    return {
        "que_es": "Generado por tools/genera_cambios_medido.py --escribe desde las tablas del estudio T52. No se edita a mano.",
        "fuentes": {r: hashlib.sha256((RAIZ / r).read_bytes()).hexdigest() for r in TABLAS.values()},
        "clases": clases,
        "cifras": {
            "pasivo_largo_en_rango": {"neto_pb": float(q5["neto_pb"]), "n": int(q5["n"]), "periodo": PERIODO,
                                      "que": "largo al salir el aviso de acumulación dentro de un rango, objetivo y stop a media sigma del día, 24 h, con costes"},
            "empuja_horas_mediana": {"valor": round(sum(float(f["horas_mediana"]) * int(f["n"]) for f in q4) / sum(int(f["n"]) for f in q4)),
                                     "n": sum(int(f["n"]) for f in q4), "periodo": PERIODO,
                                     "que": "horas que dura el estado nuevo: la mediana de los que siguen a otro cambio en 24 h y la de los que no, ponderadas"},
        },
        "sigma": {
            "que_es": "ln(varianza del día) = w0 + w1·ayer + w7·media de 7 días + w30·media de 30, con la varianza de Garman-Klass de las velas de 4 h",
            "ajuste": "2020-01-31..2023-12-31",
            "pesos": {f["moneda"]: [round(float(f[w]), 6) for w in ("w0", "w1", "w7", "w30")] for f in sigma if f["tramo"] == "ajuste"},
            "qlike": {t: {f["moneda"]: round(float(f["qlike"]), 3) for f in sigma if f["tramo"] == t} for t in ("ajuste", "seleccion")},
        },
    }


def main(argv: list[str]) -> int:
    if argv not in (["--escribe"], ["--comprueba"]):
        print(__doc__)
        return 2
    texto = json.dumps(genera(), ensure_ascii=False, indent=1) + "\n"
    if argv == ["--escribe"]:
        DESTINO.write_text(texto, encoding="utf-8")
        return 0
    igual = DESTINO.is_file() and DESTINO.read_text(encoding="utf-8") == texto
    print("VERDE" if igual else "ROJO: app/cambios_medido.json no es el que dan sus tablas (--escribe lo rehace)")
    return 0 if igual else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

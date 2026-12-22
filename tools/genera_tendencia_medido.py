#!/usr/bin/env python3
"""T32-A · escribe app/tendencia_medido.json: lo que se midio de cada etiqueta de tendencia, para /api/tendencia.

    python tools/genera_tendencia_medido.py              dice si el fichero es el que sale de las tablas (rc 1 si no)
    python tools/genera_tendencia_medido.py --escribe    lo regenera

NADIE TECLEA UNA CIFRA: todas salen de las tablas del estudio T47 (investigacion/2026-12-trading12/tdivc), que se copian
al repo byte a byte y cuya sha256 queda en el fichero generado. Van los DOS periodos del estudio, no el mejor.

De donde sale cada cosa:
  misma etiqueta 10 velas despues, por azar, IC y n   tablas/F7.tsv: persiste, persiste_azar, S1_li, S1_ls, n
  cambios medidos y los que no se pisan (efectivos)   tablas/F7.tsv: avisos, n_ef
  recorrido desde el extremo al saberse el cambio     tablas/F7_descriptivo.tsv: retraso_pct_mediana, por moneda. Es
      100 x ln(cierre / extremo) y los dos periodos juntos (el estudio no lo parte): la misma cifra en las dos filas
  la n y las fechas de ese recorrido, y cada periodo  t32ar/recorrido_n.tsv: lo escribe recorrido_n.py con los guiones del
      estudio; aqui se exige otra vez que su mediana de los dos periodos juntos sea, cifra a cifra, la del estudio
  clase                                               HIPOTESIS.tsv, familia F7: S1 (la etiqueta) y S2 (el precio)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
ESTUDIO = "investigacion/2026-12-trading12/tdivc"
TABLAS = (f"{ESTUDIO}/tablas/F7.tsv", f"{ESTUDIO}/tablas/F7_descriptivo.tsv", f"{ESTUDIO}/HIPOTESIS.tsv",
          "investigacion/2026-12-trading12/t32ar/recorrido_n.tsv")
SALIDA = "app/tendencia_medido.json"
MONEDAS = ("BTC", "ETH", "SOL")
MARCOS = ("3m", "9m", "15m", "1h", "4h", "8h", "1d", "3d", "9d")
# Los tramos del estudio (scripts/lib.py, TRAMOS: el final no entra). La etiqueta se mide en todo el tramo; los CAMBIOS
# necesitan 365 dias previos de volatilidad, asi que los del primero empiezan en 2021-02 en BTC y ETH y en 2021-10 en
# SOL (preregistro/00-comun.md:15-16).
PERIODOS = {
    "ajuste": {"etiqueta": "2020-01-01..2023-12-31", "cambios": "2021-02..2023-12 (SOL, desde 2021-10)"},
    "seleccion": {"etiqueta": "2024-01-01..2025-06-30", "cambios": "2024-01..2025-06"},
}


def _filas(raiz: Path, tabla: str) -> list[dict[str, str]]:
    with (raiz / tabla).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def _num(x: str, por: float = 1.0) -> float | None:
    """La cifra con un decimal; NA (el estudio no la tiene) es null, nunca 0."""
    return None if x in ("NA", "") else round(float(x) * por, 1)


def _es(x: float | int | None) -> str:
    """Como lo lee el dueno: coma decimal."""
    return "sin dato" if x is None else f"{x}".replace(".", ",")


def _texto(clase: str, tramos: dict[str, Any]) -> str:
    a, s = tramos["ajuste"], tramos["seleccion"]
    n = f"{a['cambios_efectivos']} y {s['cambios_efectivos']} cambios que no se pisan (2021-2023 y 2024-2025)"
    if clase == "SIN CALIBRAR":
        return f"SIN CALIBRAR: solo hay {n}; no alcanza para decir cuánto dura la etiqueta ni qué hace el precio después."
    return (f"10 velas después la etiqueta era la misma el {_es(a['sigue_igual_10_velas_pct'])} % de las veces en 2020-2023 y el "
            f"{_es(s['sigue_igual_10_velas_pct'])} % en 2024-2025; por azar, el {_es(a['por_azar_pct'])} % y el {_es(s['por_azar_pct'])} %. "
            + ("En los dos periodos dura menos de lo que duraría por azar. "
               if clase == "DESCRIPTOR" and all(t["sigue_igual_10_velas_pct"] < t["por_azar_pct"] for t in (a, s)) else "")
            + f"Medido con {n}: no hay prueba de que el precio siga después del cambio.")


def _recorrido(muestras: dict[tuple[str, str], dict[str, str]], del_estudio: dict[str, str]) -> dict[str, Any]:
    """Cada mediana con su n y sus fechas: por moneda, los dos periodos juntos y cada uno."""
    fuera: dict[str, Any] = {}
    for t, periodo in (("juntos", "2020-01-01..2025-06-30"), *((t, p["etiqueta"]) for t, p in PERIODOS.items())):
        por_moneda = {}
        for s in MONEDAS:
            f = muestras[s, t]
            assert t != "juntos" or f["retraso_pct_mediana"] == del_estudio[s], (s, f, del_estudio[s])
            assert (int(f["n"]) == 0) == (f["retraso_pct_mediana"] == "NA"), f
            por_moneda[s] = {"mediana": _num(f["retraso_pct_mediana"]), "cambios": int(f["n"]),
                             "primero": None if f["primero"] == "NA" else f["primero"], "ultimo": None if f["ultimo"] == "NA" else f["ultimo"]}
        fuera[t] = {"periodo": periodo, "por_moneda": por_moneda}
    for s in MONEDAS:  # las dos partes hacen el total
        assert int(muestras[s, "juntos"]["n"]) == sum(int(muestras[s, t]["n"]) for t in PERIODOS), s
    return fuera


def genera(raiz: Path = RAIZ) -> dict[str, Any]:
    f7 = {(f["variante"], f["marco"], f["tramo"]): f for f in _filas(raiz, TABLAS[0])}
    desc = _filas(raiz, TABLAS[1])
    muestras: dict[tuple[str, str], dict[tuple[str, str], dict[str, str]]] = {}
    for f in _filas(raiz, TABLAS[3]):
        muestras.setdefault((f["variante"], f["marco"]), {})[f["moneda"], f["tramo"]] = f
    clases: dict[tuple[str, str, str], set[str]] = {}
    for f in _filas(raiz, TABLAS[2]):
        if f["familia"] == "F7":
            clases.setdefault((f["variante"], f["marco"], f["hipotesis"]), set()).add(f["clase"])
    fuera: dict[str, Any] = {}
    for d in ("D", "E"):
        for m in MARCOS:
            tramos = {}
            for t, periodo in PERIODOS.items():
                f = f7[d, m, t]
                tramos[t] = {
                    "periodo": periodo["etiqueta"],
                    "sigue_igual_10_velas_pct": _num(f["persiste"], 100),
                    "por_azar_pct": _num(f["persiste_azar"], 100),
                    "diferencia_ic95_puntos": [_num(f["S1_li"], 100), _num(f["S1_ls"], 100)],
                    "velas": int(f["n"]),
                    "periodo_cambios": periodo["cambios"],
                    "cambios": int(f["avisos"]),
                    "cambios_efectivos": int(f["n_ef"]),
                }
            # La moneda es la misma en los dos tramos: una sola lectura, y se comprueba.
            por_moneda: dict[str, set[str]] = {}
            for f in desc:
                if (f["variante"], f["marco"]) == (d, m):
                    por_moneda.setdefault(f["moneda"], set()).add(f["retraso_pct_mediana"])
            assert set(por_moneda) == set(MONEDAS) and all(len(x) == 1 for x in por_moneda.values()), (d, m, por_moneda)
            recorrido = {s: next(iter(x)) for s, x in por_moneda.items()}
            hay = [float(x) for x in recorrido.values() if x != "NA"]
            c1, c2 = clases[d, m, "S1"], clases[d, m, "S2"]
            assert len(c1) == len(c2) == 1, (d, m, c1, c2)
            clase = next(iter(c1))
            fuera.setdefault(d, {})[m] = {
                "clase": clase,
                "clase_del_precio_tras_el_cambio": next(iter(c2)),
                "texto": _texto(clase, tramos),
                "tramos": tramos,
                "recorrido_ln_pct_al_saberse": {
                    "periodo": "2020-01-01..2025-06-30",
                    "cambios": sum(int(muestras[d, m][s, "juntos"]["n"]) for s in MONEDAS),
                    "mediana_de_las_monedas": round(statistics.median(hay), 1),
                    "por_moneda": {s: _num(x) for s, x in sorted(recorrido.items())},
                    "muestras": _recorrido(muestras[d, m], recorrido),
                },
            }
    return {
        "que_es": "Generado por tools/genera_tendencia_medido.py --escribe desde las tablas del estudio T47. No se edita a mano.",
        "monedas": "BTC, ETH y SOL juntas, perpetuos de Binance",
        "fuentes": {t: hashlib.sha256((raiz / t).read_bytes()).hexdigest() for t in TABLAS},
        "definiciones": fuera,
    }


def texto(raiz: Path = RAIZ) -> str:
    return json.dumps(genera(raiz), ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--escribe", action="store_true")
    sale, destino = texto(), RAIZ / SALIDA
    if a.parse_args().escribe:
        destino.write_text(sale, encoding="utf-8")
        print(f"escrito {SALIDA}")
        return 0
    igual = destino.is_file() and destino.read_text(encoding="utf-8") == sale
    print(f"{SALIDA}: {'es el que sale de las tablas' if igual else 'NO es el que sale de las tablas (--escribe)'}")
    return 0 if igual else 1


if __name__ == "__main__":
    sys.exit(main())

"""Lo congelado, leido de UN fichero que es del estudio (estudio/tfluc.json): huellas, celdas, fechas y minimos. Aqui no hay ninguno escrito.

  estudio.py sella    escribe ese fichero desde el estudio; lo corre quien congela, nunca el envoltorio
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parents[1]
FICHERO = AQUI / "estudio/tfluc.json"
CAMPOS = ["id", "familia", "hipotesis", "celda", "signo", "lectura", "guion"]
FUERA_DE_CODIGO = ["scripts/confirma.py", "scripts/libro.py", "scripts/py.sh"]  # corren en la lectura y confirma.py no los mira


def sha(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as g:
        while x := g.read(1 << 22):
            h.update(x)
    return h.hexdigest()


def carga(fichero: Path | None = None) -> dict:
    e = json.loads((fichero or FICHERO).read_text())
    e["raiz"] = (AQUI / e["carpeta"]).resolve()
    return e


def celdas(e: dict, lectura: str | None = None) -> pd.DataFrame:
    d = pd.DataFrame(e["celdas"])
    return d if lectura is None else d[d["lectura"] == lectura].reset_index(drop=True)


def distintos(e: dict) -> list[str]:
    """Por que el estudio que hay en disco no es el sellado (vacio = es el mismo). Se mira ANTES de importar nada suyo."""
    mal = [f"{f}: otra huella" if (e["raiz"] / f).exists() else f"{f}: no esta" for f, h in e["ficheros"].items()
           if not (e["raiz"] / f).exists() or sha(e["raiz"] / f) != h]
    if mal:
        return mal
    q = pd.read_csv(e["raiz"] / "preregistro/CONGELADO.tsv", sep="\t")
    q = q[q["lectura"].isin(e["lecturas"])][CAMPOS].reset_index(drop=True)
    if not q.astype(str).equals(celdas(e)[CAMPOS].astype(str)):
        mal.append("la tabla de celdas no es la de preregistro/CONGELADO.tsv")
    return mal


def entorno(e: dict, lectura: str, salida: Path, tablas: Path) -> dict[str, str]:
    """Las variables con que confirma.py llama a sus guiones, todas dichas: un TFLU_MESES suelto en la consola cambiaria la lectura."""
    x = e["lecturas"][lectura]
    return {"TFLU_SALIDA": str(salida), "TFLU_TABLAS": str(tablas), "TFLU_FIN": x["hasta"], "TFLU_FUTURO": f"{e['desde']},{x['hasta']}", "TFLU_LECTURA": lectura,
            "TFLU_MESES": ",".join(x["segundos"]), "TFLU_REJILLAS": str(salida / "s1")}


def importa(e: dict, env: dict[str, str]):
    """El confirma.py congelado, como modulo y con su entorno puesto. Un proceso = una lectura."""
    for k in [k for k in os.environ if k.startswith("TFLU_")]:
        del os.environ[k]
    os.environ.update(env)
    sys.path.insert(0, str(e["raiz"] / "scripts"))
    import confirma

    mal = [f"{f}: no es lo ultimo registrado en PREREGISTROS.tsv" for f in confirma.cambiados()]
    dice = {k: v["hasta"] for k, v in e["lecturas"].items()}
    if (e["desde"], e["cobertura"], dice) != (confirma.DESDE, confirma.CUBRE, confirma.FIN_DATO):
        mal.append("las fechas o la cobertura no son las de confirma.py")
    if mal:
        raise SystemExit("NO SE LEE: " + "; ".join(mal))
    return confirma


def sella() -> None:
    viejo = json.loads(FICHERO.read_text()) if FICHERO.exists() else {}
    carpeta = viejo.get("carpeta", "../tfluc")
    raiz = (AQUI / carpeta).resolve()
    sys.path.insert(0, str(raiz / "scripts"))
    import confirma as K
    import e2

    if K.cambiados():
        raise SystemExit(f"no se sella: sin registrar {K.cambiados()}")
    minimo = viejo.get("minimo", {"n": 30, "n_ef": 30, "de": "preregistro/00-comun.md, clases: SIN CALIBRAR con n < 30 o n_ef < 30"})
    q = pd.read_csv(raiz / "preregistro/CONGELADO.tsv", sep="\t")
    q = q[q["lectura"].isin(K.FIN_DATO)]
    e = {"estudio": "tfluc", "carpeta": carpeta, "desde": K.DESDE, "cobertura": K.CUBRE, "minimo": minimo,
         "mirada_atras_dias": viejo.get("mirada_atras_dias", 31), "mirada_de": "30 dias de la prevision de volatilidad y de los percentiles del libro, 7 de las lambdas y del mapa de zonas, y uno de margen",
         "lecturas": {k: {"hasta": v, "segundos": e2.MESES["futuro"] if "e2" in set(q.loc[q["lectura"] == k, "guion"]) else []} for k, v in K.FIN_DATO.items()},
         "ficheros": {f: sha(raiz / f) for f in [*K.CODIGO, *FUERA_DE_CODIGO]},
         "celdas": [{**{c: (int(f[c]) if c == "signo" else f[c]) for c in CAMPOS}, "minimo_n": minimo["n"], "minimo_n_ef": minimo["n_ef"]} for f in q.to_dict("records")]}
    FICHERO.parent.mkdir(exist_ok=True)
    cab = json.dumps({k: v for k, v in e.items() if k != "celdas"}, ensure_ascii=False, indent=1)[:-2]
    FICHERO.write_text(cab + ',\n "celdas": [\n' + ",\n".join("  " + json.dumps(c, ensure_ascii=False) for c in e["celdas"]) + "\n ]\n}\n")
    print(FICHERO, len(e["celdas"]), "celdas,", len(e["ficheros"]), "ficheros")


if __name__ == "__main__":
    if sys.argv[1:] != ["sella"]:
        raise SystemExit(__doc__)
    sella()

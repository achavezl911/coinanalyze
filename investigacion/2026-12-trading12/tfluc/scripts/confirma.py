"""Confirmacion con datos FUTUROS de lo congelado (preregistro/Z-confirmacion.md y CONGELADO.tsv). Cada lectura se hace UNA vez.

  confirma.py              dice que lecturas tocan ya y cuales no (no calcula nada)
  confirma.py lee FECHA    hace la lectura con esa fecha si ya toca, si no se ha hecho y si el dato cubre la ventana
  confirma.py ensayo       pasa la seleccion por la maquinaria del futuro y exige las cifras publicadas; no confirma nada
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import vara as V
from comun import ACTIVOS, AQUI, MERCADOS, SALIDA, congelado

DESDE = "2026-12-23"
FIN_DATO = {"2027-09-24": "2027-09-24", "2028-12-24": "2028-12-24"}  # primer minuto que ya NO entra
LEIDO = AQUI / "preregistro/LEIDO.tsv"
PAREJA = {"F1": "R1", "T58-Q": "R2", "E2": "R3"}  # solo se confirma si pasa tambien su prueba de robustez
CUBRE = 0.95
CODIGO = ["preregistro/CONGELADO.tsv", *(f"scripts/{x}.py" for x in ("base", "comun", "vara", "empuje", "e", "e2", "eq", "f", "zonas", "g", "gq", "r"))]
CLAVE = ["familia", "hipotesis", "celda"]


def puede(lectura: str, hoy: str, leidas: list[str]) -> str:
    """Cadena vacia si se puede leer; si no, por que no."""
    if lectura not in FIN_DATO:
        return f"no existe la lectura {lectura}; hay {', '.join(FIN_DATO)}"
    if lectura in leidas:
        return f"la lectura {lectura} ya se hizo; no hay segunda"
    if hoy < lectura:
        return f"la lectura {lectura} no toca hasta ese dia (hoy es {hoy})"
    return ""


def cambiados(aqui: Path = AQUI) -> list[str]:
    """Ficheros de la cuenta cuyo sha256 no es el ultimo anotado en PREREGISTROS.tsv."""
    reg = pd.read_csv(aqui / "PREREGISTROS.tsv", sep="\t").groupby("fichero")["sha256"].last()
    return [f for f in CODIGO if hashlib.sha256((aqui / f).read_bytes()).hexdigest() != reg.get(f)]


def veredicto(x: pd.DataFrame) -> pd.DataFrame:
    """x: las filas de una lectura con `signo`. Holm sobre todas; signo previsto; y la pareja de robustez de la misma celda."""
    x = x.copy()
    x["p_holm"] = V.holm(x["p"].fillna(1).to_numpy())  # una celda sin dato sigue contando en la familia
    pasa = (x["p_holm"] < 0.05) & (np.sign(x["efecto"]) == x["signo"])
    solo = dict(zip(zip(x["familia"], x["celda"], strict=True), pasa, strict=True))
    con = [bool(p) and bool(solo.get((PAREJA.get(f, f), c), False)) for p, f, c in zip(pasa, x["familia"], x["celda"], strict=True)]
    x["veredicto"] = np.where(con, "CONFIRMADA", "NO CONFIRMADA")
    return x


def cobertura(base: Path, fin: str) -> dict[str, float]:
    """Fraccion de minutos con dato en la ventana futura, serie a serie."""
    from comun import a_minuto
    a, z = a_minuto(DESDE), a_minuto(fin)
    out = {}
    for s in ACTIVOS:
        for k in ["c", "sc", "oi", *("d_" + m for m in MERCADOS)]:
            x = np.load(base / f"{s}_{k}.npy", mmap_mode="r")[a:z]
            v = np.isfinite(x)
            if k == "oi":  # llega cada 5 minutos
                v = np.array([v[i: i + 5].any() for i in range(0, len(v), 5)])
            out[f"{s}_{k}"] = float(v.sum()) / ((z - a) if k != "oi" else (z - a) // 5)
    t = pd.read_parquet(base / "prof_BTC.parquet", columns=["t"])["t"].to_numpy()
    out["prof_BTC"] = len(np.unique(t[(t >= a * 60) & (t < z * 60)] // 60)) / (z - a)
    return out


def corre(guiones: list[tuple[str, ...]], entorno: dict[str, str]) -> None:
    for g in guiones:
        print("corre", *g, flush=True)
        subprocess.run(["bash", str(AQUI / "scripts/py.sh"), str(AQUI / "scripts" / f"{g[0]}.py"), *g[1:]], check=True, env=os.environ | entorno, stdout=subprocess.DEVNULL)


def tablas(d: Path) -> pd.DataFrame:
    x = pd.concat([pd.read_csv(f, sep="\t") for f in sorted(d.glob("*_futuro.tsv")) if "hipotesis" in f.open().readline()], ignore_index=True)
    return x[x["tramo"] == "futuro"]


def lee(lectura: str) -> int:
    hoy = datetime.now(UTC).strftime("%Y-%m-%d")
    leidas = pd.read_csv(LEIDO, sep="\t")["lectura"].tolist() if LEIDO.exists() else []
    if no := puede(lectura, hoy, leidas):
        print("NO SE LEE:", no)
        return 2
    if otros := cambiados():
        print("NO SE LEE: no son los ficheros registrados:", ", ".join(otros))
        return 2
    sha = hashlib.sha256((AQUI / "preregistro/CONGELADO.tsv").read_bytes()).hexdigest()
    datos = SALIDA.parent / f"tfluc-futuro-{lectura}"
    tab = AQUI / f"tablas/confirma-{lectura}"
    tab.mkdir(parents=True, exist_ok=True)
    env = {"TFLU_SALIDA": str(datos), "TFLU_TABLAS": str(tab), "TFLU_FIN": FIN_DATO[lectura], "TFLU_FUTURO": f"{DESDE},{FIN_DATO[lectura]}", "TFLU_LECTURA": lectura}
    corre([("base", "prof", *ACTIVOS)], env)
    falta = {k: round(v, 3) for k, v in cobertura(datos / "base", FIN_DATO[lectura]).items() if v < CUBRE}
    if falta:
        print("NO SE LEE (y no se gasta): sin dato bastante en", falta)
        return 2
    q = congelado()
    q = q[q["lectura"] == lectura]
    guiones = [(g, "futuro") for g in ("e", "e2", "eq", "f", "gq", "r") if g in set(q["guion"])]
    corre(([("zonas",)] if "gq" in set(q["guion"]) else []) + guiones, env)
    with LEIDO.open("a") as f:
        if f.tell() == 0:
            f.write("lectura\tutc\tsha_congelado\n")
        f.write(f"{lectura}\t{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}\t{sha}\n")
    x = veredicto(q.merge(tablas(tab).drop(columns=["estado"]), on=CLAVE, how="left"))
    x.to_csv(tab / "VEREDICTO.tsv", sep="\t", index=False, float_format="%.6g")
    print(x[["id", *CLAVE, "n", "efecto", "li", "ls", "p_holm", "veredicto"]].to_string())
    return 0


def ensayo() -> int:
    datos, tab = SALIDA / "tmp/ensayo", SALIDA / "tmp/ensayo-tablas"
    for d in (datos, tab):
        d.mkdir(parents=True, exist_ok=True)
    for f in ["base", *(f"gc_{s}.parquet" for s in ACTIVOS)]:
        if not (datos / f).exists():
            (datos / f).symlink_to(SALIDA / f)
    corre([(g, "futuro") for g in ("e", "e2", "eq", "f", "gq", "r")],
          {"TFLU_SALIDA": str(datos), "TFLU_TABLAS": str(tab), "TFLU_FUTURO": "2024-01-01,2025-07-01", "TFLU_MESES": "2024-03,2024-09,2025-03"})
    q = congelado()
    q = q[q["lectura"] != "usado"]
    pub = pd.concat([pd.read_csv(AQUI / f"tablas/{t}.tsv", sep="\t") for t in ("E1", "E2", "E4", "E5", "T50Q", "F1", "T58Q", "R")], ignore_index=True)
    col = ["n", "n_ef", "valor", "control", "efecto", "li", "ls", "p"]
    m = q.merge(tablas(tab), on=CLAVE, how="left").merge(pub.loc[pub["tramo"] == "seleccion", CLAVE + col], on=CLAVE, how="left", suffixes=("", "_pub"))
    igual = np.isclose(m[col].to_numpy(float), m[[c + "_pub" for c in col]].to_numpy(float), rtol=2e-5, atol=1e-9).all(1)
    print(f"ensayo: {igual.sum()} de {len(m)} celdas congeladas dan la cifra publicada de la seleccion")
    print(m.loc[~igual, ["id", *CLAVE, "efecto", "efecto_pub"]].to_string())
    print(veredicto(m[["signo", *CLAVE, "efecto", "p"]])["veredicto"].value_counts().to_dict())
    return 0 if igual.all() else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["lee"] and len(sys.argv) == 3:
        sys.exit(lee(sys.argv[2]))
    if sys.argv[1:] == ["ensayo"]:
        sys.exit(ensayo())
    for k in FIN_DATO:
        print(k, puede(k, datetime.now(UTC).strftime("%Y-%m-%d"), pd.read_csv(LEIDO, sep="\t")["lectura"].tolist() if LEIDO.exists() else []) or "ya se puede leer")

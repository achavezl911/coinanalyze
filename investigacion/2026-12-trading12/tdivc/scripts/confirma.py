"""Protocolo CERRADO de confirmacion de lo congelado (CONGELADO.md, C1..C7) con datos que hoy no existen.

QUE. Las siete hipotesis congeladas, con el MISMO codigo que las midio: este fichero no define ninguna metrica, solo cambia el tramo.
CON QUE. Velas de 1 min del perpetuo USDT de Binance de BTC, ETH y SOL desde 2026-12-16T00:00Z (los siete primeros dias solo calientan la
  sigma y los pivotes). Un fichero parquet o csv con las columnas simbolo (BTC/ETH/SOL), ts (inicio del minuto, UTC), o, h, l, c, v. Mejor el
  fichero publico diario, que es con lo que se midio: produccion no guarda tantos dias de velas de 1 min.
CUANDO. Dos cierres, cada uno UNA vez y con su tramo entero, desde 2026-12-23T00:00Z:
  cierre 1, C1-C5: hasta 2027-03-24T00:00Z (13 semanas);  cierre 2, C6 y C7: hasta 2027-12-22T00:00Z (52 semanas).
  Antes se niega; si ya se hizo, se niega. Si falta mas del 0,5 % de los minutos, se niega.
CONTRASTE. Bloques de una semana, 10.000 replicas, semilla 32052, p bilateral, Holm al 5 % dentro de cada cierre.
VEREDICTO de cada una, con el signo congelado (negativo):
  CONFIRMA      p de Holm < 0,05 y signo negativo.
  REFUTA        el IC 95 % deja fuera la mitad de lo que se vio en seleccion (extremo de abajo mayor que esa mitad).
  INCONCLUSO    lo demas. No se alarga el tramo ni se repite: se dice y se cierra.
  C6 exige ademas el mismo signo contra A y contra B, como en su preregistro.
QUE NO DICE. Ninguna de las siete es una entrada: C1-C5 y C7 dicen que la etiqueta de tendencia dura MENOS que por azar en 3m-1h, y C6 que tras un
  choch de 3m el precio recorre algo menos. Confirmarlas sirve para el texto de la pantalla, no para operar. Nadie concede SENAL aqui.

Uso:  confirma.py CIERRE FICHERO   la de verdad, con CIERRE 1 o 2 (escribe tablas/confirma_CIERRE.tsv)
      confirma.py --ensayo         las siete sobre 13 semanas de seleccion, con la base que ya hay: comprueba la maquinaria y no decide nada
      confirma.py --huella         escribe tablas/confirma_huella.tsv (sha256 del codigo congelado); solo al cerrar el protocolo
"""
from __future__ import annotations

import hashlib
import sys
from multiprocessing import get_context
from pathlib import Path

import base as B
import lib as L
import mide as M
import mide_f7 as F7
import mide_f56 as F56
import numpy as np
import pandas as pd
import universo as U

CALIENTA, INICIO = "2026-12-16", "2026-12-23"
ENSAYO = ("2025-03-26", "2025-06-25")
CODIGO = ["base.py", "lib.py", "familias.py", "perfil.py", "universo.py", "mide.py", "mide_f7.py", "mide_f56.py", "confirma.py"]
HUELLA = M.AQUI / "tablas" / "confirma_huella.tsv"
CONGELADO = [("C1", "E", "3m"), ("C2", "E", "9m"), ("C3", "E", "15m"), ("C4", "D", "3m"), ("C5", "D", "9m"), ("C6", "choch", "3m"), ("C7", "E", "1h")]
CIERRES = {"1": ("2027-03-24", CONGELADO[:5]), "2": ("2027-12-22", CONGELADO[5:])}
FALTA_MAX = 0.005


def semana(e: np.ndarray, m: int) -> np.ndarray:
    """Semanas de 7 dias contadas desde el origen de la base."""
    return np.asarray(e) // 10080


def huella() -> pd.DataFrame:
    d = Path(__file__).resolve().parent
    return pd.DataFrame([{"fichero": f, "sha256": hashlib.sha256((d / f).read_bytes()).hexdigest()} for f in CODIGO])


def lee(ruta: Path) -> pd.DataFrame:
    d = pd.read_parquet(ruta) if ruta.suffix == ".parquet" else pd.read_csv(ruta)
    faltan = {"simbolo", "ts", "o", "h", "l", "c", "v"} - set(d.columns)
    if faltan:
        sys.exit(f"al fichero le faltan columnas: {sorted(faltan)}")
    d["i"] = B.minuto(d["ts"])
    if d.duplicated(["simbolo", "i"]).any():
        sys.exit("hay minutos repetidos en el fichero")
    return d


def prepara(nuevo: pd.DataFrame | None, fin: str) -> None:
    """La base historica mas los minutos nuevos, en una carpeta aparte; sigma y universo de los tres marcos que hacen falta."""
    viejo, L.SALIDA = B.SALIDA, B.SALIDA / ("ensayo" if nuevo is None else "confirma")
    (L.SALIDA / "base").mkdir(parents=True, exist_ok=True)
    (L.SALIDA / "universo").mkdir(exist_ok=True)
    n = L.a_minuto(fin)
    for s in L.ACTIVOS:
        for k in ("o", "h", "l", "c", "v", "fund"):
            x = np.full(n, np.nan)
            y = np.load(viejo / "base" / f"{s}_{k}.npy", mmap_mode="r")[:n]
            x[: len(y)] = y
            if nuevo is not None and k != "fund":  # el funding no entra en ninguna de las siete: queda sin dato
                d = nuevo[(nuevo["simbolo"] == s) & (nuevo["i"] >= L.a_minuto(CALIENTA)) & (nuevo["i"] < n)]
                x[d["i"].to_numpy(dtype=int)] = d[k].to_numpy(dtype=float)
                falta = 1 - np.isfinite(x[L.a_minuto(CALIENTA):]).mean()
                if falta > FALTA_MAX:
                    sys.exit(f"{s} {k}: falta el {100 * falta:.2f} % de los minutos; el protocolo no corre con huecos")
            np.save(L.SALIDA / "base" / f"{s}_{k}.npy", x)
    B.SALIDA = L.SALIDA
    for s in L.ACTIVOS:
        np.save(L.SALIDA / "base" / f"{s}_sigma.npy", L.sigma_m1(L.carga(s, series=["c"])["c"]))


def mide(tramo: tuple[str, str], cuales: list[tuple[str, str, str]]) -> pd.DataFrame:
    L.TRAMOS = {**L.TRAMOS, "futuro": tramo}  # el ultimo manda si se pisan (solo en el ensayo)
    L.bloque_de = semana
    M.ABIERTOS = F7.ABIERTOS = ("futuro",)
    marcos = sorted({k for _, _, k in cuales})
    with get_context("fork").Pool(5) as p:  # fork: los hijos heredan el tramo y la carpeta de arriba
        p.map(U.hace, [(s, k) for k in marcos for s in L.ACTIVOS], chunksize=1)
        r = p.map(F7.trabajo, [(s, k) for k in sorted({k for _, d, k in cuales if d != "choch"}) for s in L.ACTIVOS], chunksize=1)
    antes = {(x["variante"], x["marco"]): x for f in ("F7", "F5") for x in
             pd.read_csv(M.AQUI / "tablas" / f"{f}.tsv", sep="\t").query("tramo == 'seleccion'").to_dict("records")}
    filas = []
    for c, d, k in cuales:
        if d == "choch":
            y = next(x for x in F56._f5(k)[0] if x["variante"] == d)
            f = {"n": y["n"], "x": y["mag_A"], "li": y["mag_A_li"], "ls": y["mag_A_ls"], "p": y["p_mag"], "x_B": y["mag_B"], "visto": antes[d, k]["mag_A"]}
        else:
            y = F7.s1([x for x in r if x["marco"] == k], d, "futuro")
            f = {"n": y["n"], "x": y["S1"], "li": y["S1_li"], "ls": y["S1_ls"], "p": y["p_s1"], "x_B": np.nan, "visto": antes[d, k]["S1"]}
        filas.append({"id": c, "variante": d, "marco": k, "desde": tramo[0], "hasta": tramo[1], **f})
    t = pd.DataFrame(filas)
    t["holm"] = L.holm(t["p"].to_numpy())
    t["veredicto"] = [veredicto(*x) for x in t[["x", "li", "holm", "x_B", "visto"]].to_numpy()]
    return t


def veredicto(x: float, li: float, holm: float, x_b: float, visto: float) -> str:
    if holm < 0.05 and x < 0 and not x_b > 0:
        return "CONFIRMA"
    return "REFUTA" if li > visto / 2 else "INCONCLUSO"


def main() -> None:
    if sys.argv[1:] == ["--huella"]:
        return M.escribe(huella(), "confirma_huella")
    if sys.argv[1:] == ["--ensayo"]:
        prepara(None, ENSAYO[1])
        t = mide(ENSAYO, CONGELADO)
        print("ENSAYO sobre seleccion: no decide nada")
        return M.escribe(t.drop(columns=["veredicto"]), "confirma_ensayo")
    if len(sys.argv) != 3 or sys.argv[1] not in CIERRES:
        sys.exit(__doc__)
    fin, cuales = CIERRES[sys.argv[1]]
    if (M.AQUI / "tablas" / f"confirma_{sys.argv[1]}.tsv").exists():
        sys.exit("cada cierre se hace UNA vez y este ya se hizo")
    if not huella().equals(pd.read_csv(HUELLA, sep="\t")):
        sys.exit("el codigo no es el que se congelo (tablas/confirma_huella.tsv)")
    if pd.Timestamp.now(tz="UTC") < pd.Timestamp(fin, tz="UTC"):
        sys.exit(f"todavia no: el tramo acaba el {fin}")
    prepara(lee(Path(sys.argv[2])), fin)
    t = mide((INICIO, fin), cuales)
    M.escribe(t, f"confirma_{sys.argv[1]}")
    print(t.to_string())
    return None


if __name__ == "__main__":
    main()

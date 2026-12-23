"""Protocolo CERRADO de confirmacion de lo congelado (CONGELADO.md, C1..C5) con datos que hoy no existen.

CON QUE. Velas publicas de 1 min del perpetuo USDT de Binance de BTC, ETH y SOL desde 2026-12-16 (ficheros {S}USDT-1m-AAAA-MM[-DD].zip) en una carpeta; al lado,
  si estan, los de funding ({S}USDT-fundingRate-AAAA-MM.zip): sin ellos, el neto sale NaN y las cinco hipotesis se leen igual, porque no lo usan.
CUANDO. UNA vez, el 2029-07-01 o despues, con el tramo entero 2026-12-23..2029-07-01. Antes se niega; si ya se hizo, se niega; si falta mas del 0,5 % de los minutos, se niega;
  si el codigo no es el que se congelo, se niega.
COMO. El MISMO codigo que midio ajuste y seleccion (construye.tablas y contrastes): este fichero solo cambia el tramo y no define ninguna metrica.

Uso:  confirma.py CARPETA   la de verdad (escribe tablas/confirma.tsv)
      confirma.py --ensayo  las cinco sobre seleccion, con la base que ya hay: tiene que dar lo publicado, y no decide nada
      confirma.py --huella  escribe tablas/confirma_huella.tsv (sha256 del codigo congelado); solo al cerrar el protocolo
"""
from __future__ import annotations

import hashlib
import re
import sys
import zipfile
from multiprocessing import get_context
from pathlib import Path

import base as B
import climax as X
import construye as K
import contrastes as C
import lib as L
import numpy as np
import pandas as pd

INICIO, FIN = "2026-12-23", "2029-07-01"
CODIGO = ["base.py", "lib.py", "construye.py", "contrastes.py", "fases.py", "climax.py", "confirma.py"]
HUELLA = C.AQUI / "tablas" / "confirma_huella.tsv"
SALE = C.AQUI / "tablas" / "confirma.tsv"
TOPE = {"C1": 0.19, "C2": 0.24, "C3": 0.19, "C4": 0.33, "C5": 0.24}  # por debajo de esto, el IC refuta
FALTA_MAX = 0.005


def cinco(al: pd.DataFrame, ct: pd.DataFrame, cl: pd.DataFrame, base: pd.DataFrame) -> pd.DataFrame:
    """C1..C5 sobre las alertas, los controles, los climax de 1h y la tasa base de 1h de UN tramo."""
    al = al[al["orden"] == 1]
    s, u = (al[al["lado"] == q] for q in (1, -1))
    cs, cu = (ct[ct["lado"] == q] for q in (1, -1))
    d1, c1 = (x[(x["definicion"] == "D1") & (x["marco"] == "1h")] for x in (u, cu))
    filas = [("C1", C.contra_azar(s, cs, "r12", "mes"), s), ("C2", C.contra_azar(u, cu, "r12", "mes"), u),
             ("C3", C.parte(al, None, al["vrel"] < 0, None, al["vrel"].notna(), None, "r12", "mes"), al[al["vrel"] < 0]), ("C4", C.contra_azar(d1, c1, "r12"), d1)]
    k = cl[cl["tipo"] == "climax"]
    filas.append(("C5", {**C.contra_base(k, base, "r12"), "n_ef": C.n_ef(k, "r12")}, k.assign(neto=k["sigue_neto"])))
    out = []
    for nom, r, casos in filas:
        n = L.media(casos["neto"], casos["mes"], np.unique(casos["mes"]))
        out.append({"id": nom, **{k: r[k] for k in ("n", "n_ef", "x", "li", "ls", "p")}, "neto_pb": n["x"], "neto_li": n["li"], "neto_ls": n["ls"], "n_neto": n["n"]})
    t = pd.DataFrame(out)
    t["holm"] = L.holm(t["p"].to_numpy())
    t["veredicto"] = [veredicto(*x) for x in zip(t["id"], t["x"], t["li"], t["ls"], t["holm"], strict=True)]
    return t


def veredicto(que: str, x: float, li: float, ls: float, holm: float) -> str:
    if que == "C5":  # la unica cuyo signo esperado es negativo: el precio sigue, no gira
        x, ls = -x, -li
    if holm < 0.05 and x > 0:
        return "CONFIRMA"
    return "REFUTA" if ls < TOPE[que] else "INCONCLUSO"


def huella() -> pd.DataFrame:
    d = Path(__file__).resolve().parent
    return pd.DataFrame([{"fichero": f, "sha256": hashlib.sha256((d / f).read_bytes()).hexdigest()} for f in CODIGO])


def prepara(carpeta: Path, fin: str) -> None:
    """La base historica del perpetuo mas los minutos nuevos, en una carpeta aparte. El contado y el OI no entran en C1..C5: quedan sin dato."""
    n, viejo, desde = L.a_minuto(fin), B.N, L.a_minuto("2026-12-22")
    nueva = B.SALIDA / "confirma"
    (nueva / "base").mkdir(parents=True, exist_ok=True)
    B.N = n
    for s in B.ACTIVOS:
        x = {k: np.full(n, np.nan) for k in B.SERIES}
        for k in (*B.PERP, "fund"):
            x[k][:viejo] = np.load(B.SALIDA / "base" / f"{s}_{k}.npy")
        for f in sorted(carpeta.glob(f"{s}USDT-1m-*.zip")):
            with zipfile.ZipFile(f) as z:
                i, d, _ = B.lee_velas(z.read(z.namelist()[0]))
            ok = (i >= desde) & (i < n)
            for k, col in zip(B.PERP[:5], range(5), strict=True):
                x[k][i[ok]] = d[ok, col]
            x["d"][i[ok]] = 2 * d[ok, 5] - d[ok, 4]
        falta = 1 - np.isfinite(x["c"][desde:]).mean()
        if falta > FALTA_MAX:
            sys.exit(f"{s}: falta el {100 * falta:.2f} % de los minutos; el protocolo no corre con huecos")
        pagos = [f for f in sorted(carpeta.glob(f"{s}USDT-fundingRate-*.zip")) if re.search(r"-(\d{4}-\d\d)\.zip$", f.name)]
        if pagos:
            ult = L.a_minuto("2026-12-01")
            for f in pagos:
                with zipfile.ZipFile(f) as z:
                    p = pd.read_csv(z.open(z.namelist()[0]))
                i = ((p.iloc[:, 0].to_numpy(dtype=float) - B.ORIGEN.value / 1e6 + 30_000) // 60_000).astype(int)
                ok = (i >= L.a_minuto("2026-12-01")) & (i < n)
                x["fund"][i[ok]] = p.iloc[:, -1].to_numpy(dtype=float)[ok]
                ult = max(ult, int(i[ok].max()) + 1 if ok.any() else ult)
            hueco = np.isnan(x["fund"][:ult]) & (np.arange(ult) >= L.a_minuto("2026-12-01"))
            x["fund"][:ult][hueco] = 0.0  # entre pagos conocidos no hay pago; despues del ultimo, no se sabe
        for k in B.SERIES:
            np.save(nueva / "base" / f"{s}_{k}.npy", x[k])
    B.SALIDA = nueva


def _uno(x: tuple[str, str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    t = K.construye(*x)
    a, c, b = (t[k].assign(moneda=x[0], marco=x[1]) for k in ("alertas", "alertas_c", "base"))
    if x[1] != "1h":
        return a, c, pd.DataFrame(), pd.DataFrame()
    return a, c, X.casos(*x), b[b["tramo"] != ""]


def mide(tramo: tuple[str, str]) -> pd.DataFrame:
    viejo, L.TRAMOS = L.TRAMOS, {"futuro": tramo}
    with get_context("fork").Pool(5) as p:  # fork: los hijos heredan el tramo y la carpeta
        r = p.map(_uno, [(s, k) for k in L.MARCOS for s in B.ACTIVOS], chunksize=1)
    L.TRAMOS = viejo
    return cinco(*(pd.concat([q[i] for q in r], ignore_index=True) for i in range(4)))


def main() -> None:
    if sys.argv[1:] == ["--huella"]:
        return C.escribe(huella(), "confirma_huella")
    if sys.argv[1:] == ["--ensayo"]:
        t = mide(L.TRAMOS["seleccion"]).drop(columns="veredicto")
        print("ENSAYO sobre seleccion: no decide nada\n", t.to_string())
        return C.escribe(t, "confirma_ensayo")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if SALE.exists():
        sys.exit("la confirmacion se hace UNA vez y ya se hizo")
    if pd.Timestamp.now(tz="UTC") < pd.Timestamp(FIN, tz="UTC"):
        sys.exit(f"todavia no: el tramo acaba el {FIN}")
    if not huella().equals(pd.read_csv(HUELLA, sep="\t")):
        sys.exit("el codigo no es el que se congelo (tablas/confirma_huella.tsv)")
    prepara(Path(sys.argv[1]), FIN)
    t = mide((INICIO, FIN))
    C.escribe(t, "confirma")
    print(t.to_string())
    return None


if __name__ == "__main__":
    main()

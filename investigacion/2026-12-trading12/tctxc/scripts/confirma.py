"""Confirmacion con datos FUTUROS de lo congelado en preregistro/CONGELADO.tsv. Protocolo: preregistro/Z-confirmacion.md.

  confirma.py            lee lo que ya tenga su fecha cumplida; del resto solo dice cuando toca (no calcula ni ensena el efecto)
  confirma.py --ensayo   la misma maquinaria sobre el tramo ya usado: tiene que dar las cifras ya publicadas, y no confirma nada

Antes hay que alargar la rejilla: TCTX_DIAS y TCTX_DATOS a una carpeta nueva y correr base.py con las fuentes al dia.
"""
import csv
import datetime as dt
import os
import subprocess
import sys

import numpy as np
from a_eventos import diferencias
from avisos import Vista
from b_estacional import NOMBRES, ganancia, razon, variables
from c_correl import c1, corr, dif2, externas, filas_c4
from eventos_lib import Precio
from lib import (
    AQUI,
    DATOS,
    FIN_USADO,
    RESULTADOS,
    SALIDA,
    SIMBOLOS,
    T0,
    N,
    boot_fun,
    boot_media,
    carga,
    desfase_ny,
    idx,
    mes,
)
from q56 import q1, q4, q5

DESDE = "2026-12-23"
LIBRO = os.path.join(AQUI, "confirmacion.tsv")
CAB = ["leido_utc", "grupo", "celda", "desde", "hasta", "n", "bloques", "est", "lo", "hi", "p", "p_ajustada", "referencia", "veredicto"]


def congelado():
    with open(f"{AQUI}/preregistro/CONGELADO.tsv", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def en_ventana(t, a, b, purga):
    t = np.asarray(t)
    return (t >= a + purga) & (t < b - purga)


def mide(t, filas, a, b, purga, fun=None):
    t, filas = np.asarray(t), np.asarray(filas, float)
    q = en_ventana(t, a, b, purga) & (np.isfinite(filas) if filas.ndim == 1 else np.isfinite(filas).all(1))
    return boot_media(filas[q], mes(t[q])) if fun is None else boot_fun(filas[q], mes(t[q]), fun)


def medidas(celdas, a, b, anio_perfil=None):
    """{(grupo, celda): resultado} con la definicion EXACTA del estudio y datos en [a, b)."""
    out = {}
    pide = {g: [c for gg, c in celdas if gg == g] for g in ("A1", "C1", "Q56", "B1", "C4")}
    precios = {}
    for c in pide["A1"]:
        tipo, s, v = c.split("|")
        p = precios.setdefault(s, Precio(s))
        t, d, _ = diferencias(p, tipo, *map(int, v.split("..")))
        out["A1", c] = mide(t, d, a, b, 1440)
    if pide["C1"] or pide["Q56"] or pide["C4"]:
        vv = {}
        for s in SIMBOLOS:
            z = carga(s, "c", "h", "l", "oi", "pv", "pc", "sv", "sc")
            vv[s] = Vista(z)
            vv[s].lh, vv[s].ll = np.log(z["h"]), np.log(z["l"])
    if pide["C1"]:
        ce = c1(vv)
        for c in pide["C1"]:
            out["C1", c] = mide(*ce[c], a, b, 1440)
    if pide["Q56"]:
        ce = {}
        if any("Q1" in c for c in pide["Q56"]):
            ce |= q1(vv, desfase_ny())
        if any("Q4" in c for c in pide["Q56"]):
            ce |= q4(vv, vv["BTC"].tercil())
        if any("Q5" in c for c in pide["Q56"]):
            ce |= q5(vv)
        for c in pide["Q56"]:
            out["Q56", c] = mide(*ce[c], a, b, 0)
    if pide["C4"]:
        x = filas_c4(vv["BTC"].c, externas())
        x = x[(x[:, 6] >= a) & (x[:, 6] < b)] if anio_perfil is None else x  # el ensayo usa la muestra entera: no hubo otra
        bajan = ((x[:, 1] < 0) & (x[:, 2] < 0)).astype(float)
        for c in pide["C4"]:
            f, fun = {"C4a": (x[:, [3, 1]], corr), "C4b": (x[:, [4, 2]], corr), "C4c": (np.stack([x[:, 3] * 1e4, bajan], 1), dif2)}[c]
            f = f[np.isfinite(f).all(1)]
            out["C4", c] = boot_fun(f, np.arange(len(f)) // 20, fun)
    i = np.arange(N // 60) * 60
    anio = (T0 + i * np.timedelta64(1, "m")).astype("datetime64[Y]").astype(int) + 1970
    grupo = {"hora": ((i // 60) % 24, 24), "dia": ((i // 1440 + 2) % 7, 7)}
    var = {}
    for c in pide["B1"]:
        _, s, nombre, reloj = c.split("|")
        if s not in var:
            var[s] = variables(s)[0]
        y, (g, k) = var[s][{v: q for q, v in NOMBRES.items()}[nombre]], grupo[reloj]
        ts, fs = [], []
        q = en_ventana(i, a, b, 0)
        for aa in np.unique(anio[q]):  # siempre el perfil del ano natural anterior
            prueba = q & (anio == aa)
            d, e = ganancia(y, g, k, None, anio == (anio_perfil or aa - 1), prueba)
            w = np.isfinite(d)
            u, inv = np.unique(i[prueba][w] // 1440, return_inverse=True)
            ts.append(u * 1440)
            fs.append(np.stack([np.bincount(inv, d[w]), np.bincount(inv, e[w])], 1))
        out["B1", c] = mide(np.concatenate(ts), np.concatenate(fs), a, b, 0, razon)
    return out


def ensayo(cong):
    r = medidas([(c["grupo"], c["celda"]) for c in cong], idx("2025-07-01T00:00"), FIN_USADO, anio_perfil=2024)
    mal = 0
    for c in cong:
        x = r[c["grupo"], c["celda"]]
        publicado = float(c["est_usado"] if c["est_usado"] != "NA" else c["est_ajuste"])
        bien = abs(x["est"] - publicado) <= 1e-4 * max(1, abs(publicado))
        mal += not bien
        print("igual" if bien else "DISTINTO", c["grupo"], c["celda"], x["n"], f"{x['est']:.6g}", f"{publicado:.6g}")
    print("ENSAYO sobre el tramo ya usado: no confirma nada.", len(cong) - mal, "de", len(cong), "iguales")
    return mal


def lee(cong, fecha):
    """Lectura unica de lo que vence en `fecha`, con datos hasta esa fecha (aunque hoy haya mas)."""
    a, b = idx(DESDE + "T00:00"), idx(fecha + "T00:00")
    assert b == N, "la rejilla tiene que cortarse en la fecha de lectura"
    for s in SIMBOLOS:
        hay = np.isfinite(carga(s, "c")["c"][a:b])
        if hay.size < b - a or hay.mean() < 0.95:
            print(f"{fecha}: faltan velas de {s}; no se lee")
            return
    toca = [c for c in cong if c["fecha_lectura"] == fecha]
    r = medidas([(c["grupo"], c["celda"]) for c in toca], a, b)
    nuevo = not os.path.exists(LIBRO)
    with open(LIBRO, "a", encoding="utf-8") as f:
        if nuevo:
            f.write("\t".join(CAB) + "\n")
        for c in toca:
            x, m = r[c["grupo"], c["celda"]], sum(k["grupo"] == c["grupo"] for k in cong)
            pa, ref = min(1.0, x["p"] * m), float(c["referencia"])
            v = "SIN DATO" if not np.isfinite(x["p"]) else "CONFIRMA" if pa < 0.05 and x["est"] * ref > 0 else "NO CONFIRMA"
            f.write("\t".join(map(str, [f"{dt.datetime.now(dt.UTC):%Y-%m-%dT%H:%M:%SZ}", c["grupo"], c["celda"], DESDE, fecha, x["n"],
                                        x["bloques"], *(f"{x[k]:.6g}" for k in ("est", "lo", "hi", "p")), f"{pa:.6g}", ref, v])) + "\n")
            print(c["grupo"], c["celda"], x["n"], v)


def main():
    cong = congelado()
    if "TCTX_SALIDA" not in os.environ:  # las piezas del estudio escriben tablas: que no pisen las publicadas
        d = os.path.join(DATOS, "confirma")
        os.makedirs(d, exist_ok=True)
        os.environ["TCTX_SALIDA"] = d
        os.execv(sys.executable, [sys.executable, *sys.argv])
    assert os.path.realpath(SALIDA) != os.path.realpath(RESULTADOS)
    if "--ensayo" in sys.argv:
        return ensayo(cong)
    if "--lee" in sys.argv:
        return lee(cong, sys.argv[sys.argv.index("--lee") + 1])
    hechas = set()
    if os.path.exists(LIBRO):
        with open(LIBRO, encoding="utf-8") as f:
            hechas = {(r["grupo"], r["celda"]) for r in csv.DictReader(f, delimiter="\t")}
    hoy = dt.datetime.now(dt.UTC).date().isoformat()
    for fecha in sorted({c["fecha_lectura"] for c in cong}):
        toca = [c for c in cong if c["fecha_lectura"] == fecha]
        if any((c["grupo"], c["celda"]) in hechas for c in toca):
            print(fecha, "ya leida: una sola vez")
        elif fecha > hoy:
            print(fecha, "todavia no toca:", len(toca), "celdas")
        else:
            dias = idx(fecha + "T00:00") // 1440
            subprocess.run([sys.executable, __file__, "--lee", fecha], env=os.environ | {"TCTX_DIAS": str(dias)}, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

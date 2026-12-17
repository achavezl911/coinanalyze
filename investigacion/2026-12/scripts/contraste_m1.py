"""Contraste del principal de la cifra clave de M1 con codigo propio (lib_medidas), desde las velas, sin leer la salida del modulo.
uso: python contraste_m1.py <dir comun>"""
import sys

import numpy as np

import lib_medidas as lm

k = dict(np.load(f"{sys.argv[1]}/k1m_BTCUSDT.npz"))
b = lm.barras(k["t"], k["o"], k["h"], k["l"], k["c"], 300)
dias, rv, _ = lm.rv_diaria(b["t"], b["c"])
L = np.log(rv)
p = lm.har_expansivo(L, dias)
tr = lm.tramo_de_dia(dias)
sel = (tr == 2) & np.isfinite(p["har"])
print("QLIKE seleccion BTC n=%d: har %.4f · har+Jensen %.4f · ayer %.4f · ewma %.4f" % (
    sel.sum(), lm.qlike(rv[sel], np.exp(p["har"][sel])).mean(), lm.qlike(rv[sel], np.exp(p["har"][sel] + p["s2"][sel] / 2)).mean(),
    lm.qlike(rv[sel], np.exp(p["ayer"][sel])).mean(), lm.qlike(rv[sel], np.exp(p["ewma"][sel])).mean()))
se = (tr == 3) & np.isfinite(p["har"])
print("media RV/f sellado BTC n=%d: har %.3f · har+Jensen %.3f" % (se.sum(), (rv[se] / np.exp(p["har"][se])).mean(),
                                                                  (rv[se] / np.exp(p["har"][se] + p["s2"][se] / 2)).mean()))

"""Medianas entre las 12 series principales de las tablas de resultados (para RESULTADOS.md)."""
import sys

import pandas as pd

D = sys.argv[1]
pd.set_option("display.width", 300)
pd.set_option("display.max_columns", 40)
PER = ["ajuste+seleccion", "sellado"]


def lee(n):
    t = pd.read_csv(f"{D}/{n}.tsv", sep="\t")
    t = t[(t["bolsa"] == "binance") | (t["mercado"] == "perpetuo")]
    return t[t["periodo"].isin(PER)]


e = lee("estabilidad_umbral")
e = e[e["tipo"] == "grupo_1ms"]
e["defi"] = e["defi"].str.slice(0, 3).str.strip()
print("## estabilidad del umbral (M), mediana de series")
print(e.groupby(["periodo", "defi"])[["semanas", "pct_semanas_con_cambio", "cv_umbral", "salto_max_factor", "max_sobre_min"]].median().round(2).to_string())
h = lee("horas_c")
print("## horas de c, mediana de series y rango")
c = ["pct_ausente", "pct_no_medible_lt50k", "pct_absurdo_lt10k", "pct_absurdo_gt10M", "pct_medibles_sin_evento", "ev_dia_equiv",
     "umbral_p5", "umbral_p50", "umbral_p95"]
print(h.groupby(["periodo", "variante"])[c].median().round(2).to_string())
print(h.groupby(["periodo", "variante"])["pct_no_medible_lt50k"].agg(["min", "max"]).round(1).to_string())
print(h[(h["variante"] == "c1")].groupby(["periodo", "simbolo"])[["pct_no_medible_lt50k", "pct_absurdo_lt10k"]].median().round(1).to_string())
r = lee("regimenes")
print("## regimenes (M), mediana de series de la razon tercil alto / bajo")
print(r.groupby(["periodo", "regimen", "defi"])[["razon_ev_alto_bajo", "razon_pct_alto_bajo"]].median().round(2).unstack(0).to_string())
s = lee("s_frente_m")
print("## S frente a M: razon de eventos M/S por bolsa-mercado (mediana de simbolos)")
s["bm"] = s["bolsa"] + " " + s["mercado"]
print(s[s["defi"].isin(["a", "d", "e"])].groupby(["periodo", "defi", "bm"])[["razon_ev_M_S", "pct_vol_S", "pct_vol_M"]].median().round(2).unstack(0).to_string())
k = lee("criterios")
k = k[k["tipo"] == "grupo_1ms"]
print("## criterios (M): series que cumplen (i) >=95 % medible, (ii) <5 % dias cero, (iii) razon anual pct_vol < 2")
k["i"], k["ii"], k["iii"] = k["pct_medible"] >= 95, k["pct_dias_cero"] < 5, k["razon_anual_pct_vol"] < 2
k["todas"] = k["i"] & k["ii"] & k["iii"]
print(k.groupby(["periodo", "defi"])[["i", "ii", "iii", "todas"]].sum().unstack(0).to_string())
k2 = pd.read_csv(f"{D}/criterios.tsv", sep="\t")
k2 = k2[((k2["bolsa"] == "binance") | (k2["mercado"] == "perpetuo")) & (k2["tipo"] == "ejecucion") & k2["periodo"].isin(PER)]
print("## criterios (S), mediana de series")
print(k2.groupby(["periodo", "defi"])[["pct_medible", "pct_dias_cero", "ev_dia", "pct_vol", "cv_n", "cv_pct", "razon_anual_pct_vol"]].median().round(2).to_string())
b = pd.read_csv(f"{D}/bybit_sin_grupos.tsv", sep="\t")
print(b[["simbolo", "periodo", "dias_validos", "dias_con_grupos", "ev_dia_a_S", "ev_dia_a_M", "ev_dia_e_S", "ev_dia_e_M", "pct_vol_e_S"]].round(2).to_string(index=False))
n = pd.read_csv(f"{D}/lado_nulo.tsv", sep="\t")
print(n.round(2).to_string(index=False))

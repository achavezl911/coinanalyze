"""Imprime un resumen corto de las tablas agregadas (para redactar RESULTADOS.md). No mide nada."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib_mt32 import PUB, lee_tsv

sal = f"{PUB}/tablas"
r3 = lambda x: x if x in ("NA", "") else f"{float(x):.3g}"
for f in lee_tsv(f"{sal}/A_precio_sellado.tsv"):
    if f["periodo"] == "SELLADO":
        print("PRECIO", f["simbolo"], f["mercado"], f["bolsa"], f["n_min"], *(r3(f[k]) for k in ("media_pb", "media_abs_pb", "p50_abs_pb", "p95_abs_pb", "p99_abs_pb")))
for fase in ("desarrollo", "sellado"):
    for f in lee_tsv(f"{sal}/A_precio_{fase}.tsv"):
        if f["simbolo"] == "BTC" and f["mercado"] == "perpetuo" and f["periodo"].isdigit():
            print("PRECIO-ANIO", fase, f["bolsa"], f["periodo"], *(r3(f[k]) for k in ("media_pb", "p50_abs_pb", "p95_abs_pb", "p99_abs_pb")))
    for f in lee_tsv(f"{sal}/A_rv_{fase}.tsv"):
        if f["simbolo"] == "BTC" and f["mercado"] == "perpetuo" and f["periodo"].isdigit():
            print("RV-ANIO", fase, f["bolsa"], f["periodo"], f["n_dias"], *(r3(f[k]) for k in ("media_L", "p50_abs_L", "p95_abs_L", "corr_lnRV")))
for f in lee_tsv(f"{sal}/A_volumen_sellado.tsv"):
    if f["periodo"] == "SELLADO":
        print("VOL", f["simbolo"], f["mercado"], f["dias_comunes"], *(r3(f[k]) for k in ("cuota_binance_pct", "cuota_bybit_pct", "cuota_okx_pct")))
lid = lee_tsv(f"{sal}/B_liderazgo_sellado.tsv")
print("pico en 0 (sellado):", sum(f["pico_en_0"] == "SI" for f in lid), "de", len(lid),
      "| desarrollo:", sum(f["pico_en_0"] == "SI" for f in lee_tsv(f"{sal}/B_liderazgo_desarrollo.tsv")), "de", len(lee_tsv(f"{sal}/B_liderazgo_desarrollo.tsv")))
for f in lid:
    if f["escala_min"] == "1" and f["variante"] == "todos":
        print("LID-S", f["simbolo"], f["par"], f["n_cubos"], *(r3(f[k]) for k in ("c_menos1", "c_0", "c_mas1", "asim", "asim_inf", "asim_sup")))
for f in lee_tsv(f"{sal}/B_liderazgo_desarrollo.tsv"):
    if f["simbolo"] == "BTC" and f["par"] == "perp Binance-Bybit" and f["escala_min"] == "1" and f["variante"] == "todos" and f["muestra"] in ("ajuste", "seleccion"):
        print("CLAVE", f["muestra"], f["n_cubos"], f["dias"], *(f[k] for k in ("c_menos1", "c_menos1_inf", "c_menos1_sup", "c_0", "c_mas1", "c_mas1_inf", "c_mas1_sup", "asim", "asim_inf", "asim_sup")))
for fase in ("desarrollo", "sellado"):
    for f in lee_tsv(f"{sal}/D_transiciones_{fase}.tsv"):
        if f["simbolo"] == "BTC" and f["muestra"] in ("DESARROLLO", "SELLADO"):
            print("TRANS", f["regimen"], f["estado"], f["muestra"], f["n_horas"], *(r3(f[k]) for k in list(f.keys())[5:]))
    for f in lee_tsv(f"{sal}/D_posterior_{fase}.tsv"):
        if f["muestra"] in ("DESARROLLO", "SELLADO") and ((f["familia"] == "D2" and f["H"] in ("4", "24")) or (f["familia"] == "D3" and f["N"] == "72" and f["H"] == "4")):
            print(f["familia"], f["simbolo"], "H" + f["H"], f["muestra"][:4], f["estadistico"][:30], f["n"], r3(f["valor"]), r3(f["inf"]), r3(f["sup"]))
    cel = lee_tsv(f"{sal}/C_celdas_{fase}.tsv")
    for sim in ("BTC",):
        for H in ("1", "4"):
            fs = [f for f in cel if f["simbolo"] == sim and f["celda"] == "hora" and f["H"] == H and f["variable"] == "rv" and f["muestra"] in ("DESARROLLO", "SELLADO")]
            print("PERFIL-RV", sim, "H" + H, fase, " ".join(f"{2.718281828 ** float(f['valor']):.2f}" for f in fs))
    for sim in ("BTC", "ETH", "SOL"):
        fs = [f for f in cel if f["simbolo"] == sim and f["celda"] == "dia" and f["H"] == "24" and f["variable"] == "rv" and f["muestra"] in ("DESARROLLO", "SELLADO")]
        print("DIA-RV", sim, fase, " ".join(f"{2.718281828 ** float(f['valor']):.2f}" for f in fs))
hip = lee_tsv(f"{PUB}/HIPOTESIS.tsv")
for f in hip:
    if f["familia"] in ("C3", "C3-sec") and f["id"].endswith("@S"):
        print("C3", f["variante"], r3(f["valor"]), r3(f["ic95_inf"]), r3(f["ic95_sup"]), r3(f["p_holm"]), f["decision"][:14], f["nota"].split(";")[1])
c1 = sorted([f for f in hip if f["familia"] == "C1" and f["id"].endswith("@S")], key=lambda f: float(f["p_bruta"]))[:3]
for f in c1:
    print("C1-S", f["variante"], r3(f["valor"]), r3(f["ic95_inf"]), r3(f["ic95_sup"]), r3(f["p_bruta"]))
ids = ("C1-ETH-hora-01h-H4", "C1-BTC-hora-01h-H4")
for f in hip:
    if f["id"][:-2] in ids:
        print("C1-rep", f["id"], r3(f["valor"]), r3(f["ic95_inf"]), r3(f["ic95_sup"]), r3(f["p_bruta"]))

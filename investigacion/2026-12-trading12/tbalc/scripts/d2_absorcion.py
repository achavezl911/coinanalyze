"""D2 · el tamano de la ballena pasiva por moneda, mercado, ano y regimen, y si «1 M en 100 USD» es raro (D.md)."""

from __future__ import annotations

import numpy as np
from d1_umbral import sigmas
from lib import ACTIVOS, DATOS, N_DIA, T0, TRAMOS, escribe_tsv, exige_preregistro, tercil_previo
from puntos import VD, episodios, ventanas

exige_preregistro("D.md")
anio = np.array([(T0.toordinal() + d) for d in range(N_DIA)])
anio = np.array([type(T0).fromordinal(int(x)).year for x in anio])
U = np.load(DATOS / "d1_u.npz")
sg = sigmas()
filas, ejemplo, hoy = [], [], []
for a in ACTIVOS:
    ter = tercil_previo(sg[a][0])
    for m in ("perpetuo", "spot"):
        v = ventanas(a, m)
        d = np.arange(len(v["D"])) // VD
        p = v["punto"] != 0
        con_q = np.isfinite(v["Q"]) & v["valido"]
        zona = v["alto"] - v["bajo"]
        ini = np.zeros(len(d), bool)
        ini[[e["j"] for e in episodios(v)]] = True
        u = U[f"{a}_{m}_V3"]
        s7 = p & (d >= N_DIA - 28)
        hoy.append({"activo": a, "tipo": m, "dia": "2026-11-12", "U_orden_grande_usd": round(float(u[-1])),
                    "Q_ballena_pasiva_usd": round(float(v["Q"][np.isfinite(v["Q"])][-1])), "puntos_28_dias": int(s7.sum()),
                    "zona_p50_usd_28_dias": float(np.median(zona[s7])) if s7.any() else ""})
        grupos = [("ano", y, anio[d] == y) for y in range(2020, 2027)]
        grupos += [("tercil 2020-01..2025-06", t, (ter[d] == t) & (d * 1440 < TRAMOS["seleccion"][1])) for t in (0, 1, 2)]
        for corte, valor, g in grupos:
            k = g & con_q
            if k.sum() < VD * 30:
                continue
            dias = k.sum() / VD
            s = g & p
            filas.append({"activo": a, "tipo": m, "corte": corte, "valor": valor, "dias": round(dias, 1), "puntos": int(s.sum()),
                          "puntos_dia": s.sum() / dias, "episodios_dia": (ini & g).sum() / dias,
                          "pct_compra_pasiva": 100 * (v["punto"][s] > 0).mean(), "Q_p50_usd": np.median(v["Q"][k]),
                          "U_p50_usd": np.nanmedian(u[np.unique(d[k])]), "Q_en_U": np.nanmedian(v["Q"][k] / u[d[k]]),
                          "zona_p50_usd": np.median(zona[s]), "zona_p50_pb": 1e4 * np.median(zona[s] / v["cierre"][s]),
                          "pct_abs_en_puntos": 100 * v["absorbido"][s].sum() / v["absorbido"][k].sum()})
        if a == "BTC":
            for y in range(2023, 2027):
                k = (anio[d] == y) & v["valido"]
                dias = k.sum() / VD
                z = k & (v["absorbido"] > 0) & (zona <= 100)
                ejemplo.append({"tipo": m, "ano": y, "dias": round(dias, 1), "ventanas_dia_1M_en_100usd": (z & (v["absorbido"] >= 1e6)).sum() / dias,
                                "ventanas_dia_1M_cualquier_zona": (k & (v["absorbido"] >= 1e6)).sum() / dias,
                                "ventanas_dia_zona_100usd": (k & (zona <= 100)).sum() / dias,
                                "Q_p50_usd": np.nanmedian(v["Q"][k]), "precio_p50": np.nanmedian(v["cierre"][k])})
escribe_tsv("D2_TAMANOS.tsv", filas)
escribe_tsv("D2_EJEMPLO_1M.tsv", ejemplo)
escribe_tsv("D2_VIGENTES.tsv", hoy)
for x in filas + ejemplo + hoy:
    print("\t".join(f"{y:.4g}" if isinstance(y, float) else str(y) for y in x.values()))

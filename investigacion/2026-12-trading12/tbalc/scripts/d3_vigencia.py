"""D3 · descriptivo: cuanto saltan los umbrales fijos de hoy en la cinta publica y si la regla de produccion llega a tener
sus 7 dias completos (cobertura propia 2026-11-18..12-14: antes de esa fecha el corte solo conserva los minutos
INCOMPLETOS, la poda quita los buenos, y contar ahi daria un cero falso). No decide nada: acompana al inventario de BALLENA.md."""

from __future__ import annotations

import duckdb
import numpy as np
from d1_umbral import cola, histogramas
from lib import ACTIVOS, DATOS, N_DIA, TRAMOS, escribe_tsv, minuto

FIJOS = {"whale_threshold_usd (spot, app/config.py:33-46)": ("spot", {"BTC": 5e6, "ETH": 1e6, "SOL": 2e5}),
         "large_trade_threshold_usd (perpetuo, app/config.py:33-46)": ("perpetuo", {"BTC": 1e6, "ETH": 4e5, "SOL": 1.5e5}),
         "GRANDE_100K (perpetuo, app/anatomia.py:50)": ("perpetuo", dict.fromkeys(ACTIVOS, 1e5)),
         "GRANDE_100K (spot, app/anatomia.py:50)": ("spot", dict.fromkeys(ACTIVOS, 1e5)),
         "GRANDE_1M (perpetuo, app/anatomia.py:51)": ("perpetuo", dict.fromkeys(ACTIVOS, 1e6)),
         "GRANDE_1M (spot, app/anatomia.py:51)": ("spot", dict.fromkeys(ACTIVOS, 1e6))}
hs = histogramas()
dias = np.arange(N_DIA)
a0, b0 = (x // 1440 for x in TRAMOS["seleccion"])
k = (dias >= a0) & (dias < b0)
u = np.load(DATOS / "d1_u.npz")
filas = []
for nombre, (m, us) in FIJOS.items():
    for a in ACTIVOS:
        _, tr, nt = hs[a, m]
        h, n = tr[k].sum(axis=0), nt[k].sum(axis=0)
        filas.append({"umbral": nombre, "activo": a, "tipo": m, "usd": us[a], "ordenes_dia": cola(n, us[a]) / k.sum() * 24 / 22,
                      "pct_volumen": 100 * cola(h, us[a]) / h.sum(), "veces_U": us[a] / np.median(u[f"{a}_{m}_V3"][k])})
        print(filas[-1])
escribe_tsv("D3_FIJOS.tsv", filas)

con = duckdb.connect()
con.execute("SET memory_limit='4GB'; SET threads=4; SET TimeZone='UTC'")
f = "/datos/corte-produccion-20261215/orderflow_cobertura.csv.gz"
print(con.execute(f"DESCRIBE SELECT * FROM read_csv('{f}')").fetchall())
r = con.execute(f"""
    WITH v AS (SELECT symbol, venue, date_trunc('day', ts) AS dia, sum(segundos) AS s FROM read_csv('{f}') GROUP BY 1, 2, 3),
         d AS (SELECT symbol, dia, count(*) AS venues, min(s) / 86400.0 AS peor FROM v GROUP BY 1, 2)
    SELECT symbol, dia::DATE::VARCHAR, venues, peor FROM d ORDER BY 1, 2""").fetchall()
out = []
for a in ACTIVOS:
    x = [(d, n, p) for s, d, n, p in r if s == a and "2026-11-18" <= d <= "2026-12-14"]
    for minimo in (1.0, 0.99, 0.95, 0.90):
        ok = np.array([n == 9 and p >= minimo for _, n, p in x])
        sem = [ok[i:i + 7].all() for i, (d, _, _) in enumerate(x) if (minuto(d) // 1440 + 2) % 7 == 0 and i + 7 <= len(x)]
        mov = [ok[i - 7:i].all() for i in range(7, len(x) + 1)]
        ult = [ok[max(0, i - 14):i].sum() >= 7 for i in range(7, len(x) + 1)]  # 7 validos entre los 14 ultimos
        out.append({"activo": a, "minimo_cobertura": minimo, "dias": len(x), "dias_completos": int(ok.sum()), "semanas": len(sem),
                    "semanas_con_7_dias": int(np.sum(sem)), "dias_con_7_previos_completos": int(np.sum(mov)),
                    "dias_con_7_validos_en_14": int(np.sum(ult)), "dias_mirados": len(mov)})
        print(out[-1])
escribe_tsv("D3_COBERTURA.tsv", out)

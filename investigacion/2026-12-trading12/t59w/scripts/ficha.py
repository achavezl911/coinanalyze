"""La ficha que hoy calcula app/wyckoff.py, dia a dia con lo que se sabia cada dia: cuanto dura su fase y su lectura. Exploratorio.

Se llama al codigo de la aplicacion TAL CUAL (wyckoff_auto_read) con hasta 730 velas diarias publicas. Dos diferencias con produccion, dichas aqui: el flujo de
contado va por dia UTC (alli, por sesion de Nueva York) y sale solo de Binance. No se mira que hizo el precio despues; el tramo ya usado no entra.
"""
from __future__ import annotations

import sys
from collections import Counter
from multiprocessing import get_context
from pathlib import Path

import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, carga
from contrastes import escribe

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))  # la raiz del repositorio
from app.wyckoff import wyckoff_auto_read  # noqa: E402

PLAZOS = (1, 5, 20, 40)


def lecturas(s: str, dias: list[int] | None = None) -> pd.DataFrame:
    b = carga(s, L.a_minuto(L.TRAMOS["seleccion"][1]))
    v = L.velas(b, 1440)
    n = len(v["c"])
    fecha = [L.a_fecha(i * 1440).date() for i in range(n)]
    velas = [{"ts": fecha[i], "open": v["o"][i], "high": v["h"][i], "low": v["l"][i], "close": v["c"][i], "volume": v["v"][i], "buy_volume": (v["v"][i] + v["d"][i]) / 2} for i in range(n)]
    con = [{"session_date": fecha[i], "cvd_spot_usd": v["sd"][i] * v["sc"][i], "oi_close": None, "fr_avg": None} for i in range(n)]
    filas = []
    for d in dias if dias is not None else range(100, n):
        x = wyckoff_auto_read(velas[max(0, d - 729): d + 1], con[max(0, d - 729): d + 1])
        f = {"moneda": s, "dia": d, "hay": bool(x.get("available"))}
        if f["hay"]:
            f |= {"fase": x["phase"]["code"], "lectura": x["bias"]["reading"], "suelo": x["range"]["low"], "techo": x["range"]["high"], "desde": x["range"]["from"]}
            f |= {"v_" + q["key"]: q["value"] for q in x["bias"]["components"]}
        filas.append(f)
    return pd.DataFrame(filas)


def _trozo(x: tuple[str, list[int]]) -> pd.DataFrame:
    return lecturas(*x)


def main() -> None:
    n = L.a_minuto(L.TRAMOS["seleccion"][1]) // 1440
    tareas = [(s, list(range(k, min(k + 100, n)))) for s in ACTIVOS for k in range(100 if s != "SOL" else 360, n, 100)]
    with get_context("fork").Pool(5) as p:
        t = pd.concat(p.map(_trozo, tareas, chunksize=1), ignore_index=True)
    filas = []
    for s in [*ACTIVOS, "todas"]:
        partes = [g for m, g in t.groupby("moneda") if s in (m, "todas")]
        for k in ("fase", "lectura"):
            for valor in ["cualquiera", *sorted(t[k].dropna().unique())]:
                f = {"moneda": s, "que": k, "valor": valor, "dias": 0, **{f"igual_{h}": 0 for h in PLAZOS}, **{f"con_{h}": 0 for h in PLAZOS}}
                for g in partes:
                    y = g[k].where(g["hay"]).to_numpy(dtype=object)
                    si = np.array([isinstance(q, str) and valor in (q, "cualquiera") for q in y])
                    f["dias"] += int(si.sum())
                    for h in PLAZOS:
                        i = np.flatnonzero(si[:-h])
                        f[f"con_{h}"] += len(i)
                        f[f"igual_{h}"] += int(sum(y[a] == y[a + h] for a in i))
                filas.append({**{k2: v2 for k2, v2 in f.items() if not k2.startswith(("igual", "con"))}, **{f"sigue_igual_{h}d": f[f"igual_{h}"] / max(1, f[f"con_{h}"]) for h in PLAZOS}})
    r = pd.DataFrame(filas)
    escribe(r, "ficha_app")
    print(r[r["moneda"] == "todas"].round(3).to_string())
    y = t[t["hay"]].sort_values(["moneda", "dia"])
    # ¿por que casi nunca dice acumulacion? El signo medio de cada uno de los cinco votos
    v = pd.DataFrame([{"voto": q[2:], "medio": y[q].mean(), "vota_comprador": (y[q] > 0.1).mean(), "vota_vendedor": (y[q] < -0.1).mean()} for q in y if q.startswith("v_")])
    escribe(v, "ficha_app_votos")
    print(v.round(3).to_string())
    salto = y.groupby("moneda")[["suelo", "techo"]].pct_change().abs().max(axis=1) > 0.01
    print("dias con ficha", len(y), "de", len(t), "; parte de dias en que el suelo o el techo se mueven mas del 1 % de un dia a otro", round(float(salto.mean()), 3))
    escribe(pd.DataFrame([{"dias": len(t), "con_ficha": len(y), "borde_cambia_mas_1pct": float(salto.mean()), "fases": str(dict(Counter(y["fase"])))}]), "ficha_app_resumen")


if __name__ == "__main__":
    main()

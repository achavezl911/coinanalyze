"""M2 · resuelve con operaciones reales (aggTrades del perpetuo de Binance) las ventanas ambiguas a 1 min.

Lee /datos/investigacion/fable-1216/m2/ambiguas_1min*.tsv, y para cada (simbolo, horizonte, sigma, esquema, entrada)
distinta mira, dentro del minuto ambiguo, que barrera se toca antes. Escribe el detalle en privado y un recuento.
"""
import datetime as dt
import math
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "/home/impl/wt-fable-investigacion")
from investigacion.historia import fuentes  # noqa: E402

PRIV = "/datos/investigacion/fable-1216/m2"
COMUN = "/datos/investigacion/fable-1216/comun"
VAR = ("A", "AJ", "D", "DH", "I", "E")
ESQ = {"L11": (1, 1, 1), "C11": (1, 1, -1), "L21": (2, 1, 1), "C21": (2, 1, -1)}

amb = pd.concat([pd.read_csv(f"{PRIV}/{n}", sep="\t") for n in ("ambiguas_1min.tsv", "ambiguas_1min_sellado.tsv")])
amb = amb.drop_duplicates(["simbolo", "horizonte", "sigma", "esquema", "entrada"])
filas = []
for (sim, ent), g in amb.groupby(["simbolo", "entrada"]):
    z = np.load(f"{COMUN}/k1m_{sim}.npz")
    det = np.load(f"{PRIV}/detalle_{sim}.npz")
    p = int(np.searchsorted(z["t"], ent))
    e = float(z["o"][p])
    ops = None
    for r in g.itertuples():
        u, d, lado = ESQ[r.esquema]
        off = (ent % 86400) // 3600
        pre = f"{off}_{r.horizonte}_"
        i = int(np.searchsorted(det[pre + "a"], ent))
        sg = math.sqrt(float(det[pre + "sig2"][VAR.index(r.sigma), i]))
        idx = det[pre + "idx"][VAR.index(r.sigma), i]
        minuto = int(idx[2] if (u == 2 and lado > 0) else idx[0]) if lado > 0 else int(idx[3] if u == 2 else idx[1])
        t0 = dt.datetime.fromtimestamp(int(ent) + 60 * minuto, dt.UTC)
        if ops is None or ops[0] != t0:
            ops = (t0, fuentes.leer_operaciones("binance", "perpetuo", sim[:3], t0, t0 + dt.timedelta(minutes=1)))
        o = ops[1]
        arriba = e * math.exp((u if lado > 0 else d) * sg)      # largo: TP arriba; corto: SL arriba
        abajo = e * math.exp(-(d if lado > 0 else u) * sg)
        ta = o.t_us[o.precio >= arriba].min() if (o.precio >= arriba).any() else None
        tb = o.t_us[o.precio <= abajo].min() if (o.precio <= abajo).any() else None
        if ta is None or tb is None:
            res = "las operaciones no tocan las dos barreras"
        elif ta == tb:
            res = "mismo instante"
        else:
            primero_arriba = ta < tb
            res = "TP" if (primero_arriba == (lado > 0)) else "SL"
        filas.append([sim, r.horizonte, r.sigma, r.esquema, t0.strftime("%Y-%m-%dT%H:%MZ"), len(o), f"{e:.2f}", f"{arriba:.2f}", f"{abajo:.2f}",
                      f"{o.precio.max():.2f}" if len(o) else "", f"{o.precio.min():.2f}" if len(o) else "",
                      "" if ta is None else str(int(ta)), "" if tb is None else str(int(tb)), res])
sal = pd.DataFrame(filas, columns=["simbolo", "horizonte", "sigma", "esquema", "minuto", "n_operaciones", "entrada", "barrera_arriba",
                                   "barrera_abajo", "max_operaciones", "min_operaciones", "t_us_arriba", "t_us_abajo", "primero"])
sal.to_csv(f"{PRIV}/ambiguas_resueltas.tsv", sep="\t", index=False)
print(sal.drop(columns=["t_us_arriba", "t_us_abajo"]).to_string(index=False))
print("separacion en ms:", [(int(a) - int(b)) // 1000 for a, b in zip(sal.t_us_arriba, sal.t_us_abajo) if a and b])

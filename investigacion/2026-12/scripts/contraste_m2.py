"""Contraste del principal para M2 (C1, C2, C3 de m2/RESULTADOS.md) con codigo propio: lib_medidas y los minutos comunes.
No lee ninguna salida del modulo."""
import numpy as np

import lib_medidas as lm

k = dict(np.load("/datos/investigacion/fable-1216/comun/k1m_BTCUSDT.npz"))
b = lm.barras(k["t"], k["o"], k["h"], k["l"], k["c"], 300)
dias, rv, _ = lm.rv_diaria(b["t"], b["c"])
L = np.log(rv)
p1 = lm.har_expansivo(L, dias)
p3 = lm.har_expansivo(L, dias, horizonte=3)
D0, D1 = 20270, 20270 + 530            # 2025-07-01 .. 2026-12-13
assert np.datetime64("1970-01-01") + np.timedelta64(D0, "D") == np.datetime64("2025-07-01")
pos = {int(d): i for i, d in enumerate(dias)}
qa, qd, mes = [], [], []
for d in range(D0, D1 + 1):
    i = pos[d]
    assert int(dias[i + 2]) == d + 2
    rv3 = rv[i:i + 3].sum()
    xa = rv3 / (3 * np.exp(p1["har"][i]))
    xd = rv3 / (3 * np.exp(p3["har"][i] + p3["s2"][i] / 2))
    qa.append(xa - np.log(xa) - 1)
    qd.append(xd - np.log(xd) - 1)
    mes.append(int(lm.mes_de_dia(np.array([d]))[0]))
qa, qd, mes = np.array(qa), np.array(qd), np.array(mes)
dif = qd - qa
um = np.unique(mes)
s = np.array([dif[mes == m].sum() for m in um])
c = np.array([(mes == m).sum() for m in um])
rng = np.random.default_rng(lm.SEMILLA)
idx = rng.integers(0, len(um), size=(lm.N_BOOT, len(um)))
boot = s[idx].sum(1) / c[idx].sum(1)
print(f"m2 · C1 QLIKE A 3 d BTC sellado: {qa.mean():.4f} (n={len(qa)}) · C2 QLIKE D: {qd.mean():.4f} · D-A {dif.mean():+.4f} "
      f"[{np.percentile(boot, 2.5):+.4f}; {np.percentile(boot, 97.5):+.4f}] ({len(um)} bloques de mes)")

toca = tp = sl = amb = n = 0
for d in range(D0, D0 + 532):           # hasta 2026-12-14
    i = pos.get(d)
    a, z = np.searchsorted(k["t"], d * lm.DIA), np.searchsorted(k["t"], (d + 1) * lm.DIA)
    if i is None or z - a != 1440 or not np.isfinite(p1["har"][i]):
        continue
    n += 1
    e, sg = k["o"][a], np.sqrt(np.exp(p1["har"][i]))
    arriba = np.log(k["h"][a:z] / e) >= sg
    abajo = np.log(k["l"][a:z] / e) <= -sg
    ia = np.argmax(arriba) if arriba.any() else 10 ** 9
    ib = np.argmax(abajo) if abajo.any() else 10 ** 9
    if min(ia, ib) < 10 ** 9:
        toca += 1
        amb += ia == ib
        tp += ia < ib
        sl += ib <= ia
print(f"m2 · C3 BTC 1 d sellado sigma A: ventanas {n} · toca {toca} ({100 * toca / n:.2f} %) · TP primero {tp} ({100 * tp / n:.2f} %) · SL primero {sl} ({100 * sl / n:.2f} %) · ambiguas {amb}")

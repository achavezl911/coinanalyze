"""Diagnostico (no es hipotesis): a que instante se refiere la marca del OI de 5 min de Binance.

Si la marca T es la foto en T, el cambio oi[T] - oi[T - 5] se parece al volumen de [T - 5, T); si fuera el cierre del cubo que
empieza en T, al de [T, T + 5). Se usa |cambio| contra volumen (Spearman) y se escribe la lectura.
"""
import numpy as np
from lib import SALIDA, acumula, carga, escribe, idx, suma
from scipy.stats import spearmanr


def main():
    filas = []
    for s in ("BTC", "ETH", "SOL"):
        z = carga(s, "oi", "pv")
        vol = acumula(z["pv"].astype(float))
        for a, b in (("2021-12-01T00:00", "2024-01-01T00:00"), ("2024-01-01T00:00", "2025-07-01T00:00")):
            m = np.arange(idx(a) + 60, idx(b) - 60, 5)
            d = np.abs(np.log(z["oi"][m] / z["oi"][m - 5]))
            for k in (-10, -5, 0, 5):
                v = suma(vol, m + k, m + k + 5)
                q = np.isfinite(d) & np.isfinite(v)
                filas.append([s, a[:7], f"[T{k:+d}, T{k + 5:+d})", int(q.sum()), float(spearmanr(d[q], v[q]).statistic)])
    escribe(f"{SALIDA}/diag_oi.tsv", ["activo", "desde", "volumen_de", "n", "spearman"], filas)
    for f in filas:
        print(*f)


if __name__ == "__main__":
    main()

"""Insumos comunes: velas de 1 min de Binance Vision (perpetuo) a .npz y RV diaria + prevision HAR/ayer/EWMA fuera de
muestra (definicion de #33/#34a) a .tsv. Imprime el nivel B de la replica de #33/#34a (MAE de ln RV por tramo).
uso: python construye_comun.py <dir de zips> <dir de salida> SIMBOLO [SIMBOLO...]"""
import sys

import numpy as np

import lib_medidas as lm


def main(origen: str, destino: str, simbolos: list[str]) -> None:
    for s in simbolos:
        k = lm.lee_klines(origen, s, "1m")
        t = k["t"]
        hueco = np.diff(t)
        print(f"{s}: minutos={len(t)} desde={np.datetime64(int(t[0]), 's')} hasta={np.datetime64(int(t[-1]), 's')} "
              f"duplicados={k['duplicados']} huecos>1min={int((hueco > 60).sum())} mayor_hueco_min={int(hueco.max() // 60)} "
              f"minutos_ausentes={int((hueco // 60 - 1).sum())}")
        np.savez(f"{destino}/k1m_{s}.npz", **{c: k[c] for c in ("t", "o", "h", "l", "c", "v", "tb")})
        b = lm.barras(t, k["o"], k["h"], k["l"], k["c"], 300)
        dias, rv, n = lm.rv_diaria(b["t"], b["c"])
        L = np.log(rv)
        p = lm.har_expansivo(L, dias)
        tr = lm.tramo_de_dia(dias)
        with open(f"{destino}/har_{s}.tsv", "w") as f:
            f.write("dia\tfecha\tn_ret5\trv\tln_rv\tf_har\tf_ayer\tf_ewma\ts2_resid\ttramo\n")
            for i in range(len(dias)):
                f.write(f"{dias[i]}\t{np.datetime64(int(dias[i]), 'D')}\t{n[i]}\t{rv[i]:.12g}\t{L[i]:.10f}\t{p['har'][i]:.10f}\t"
                        f"{p['ayer'][i]:.10f}\t{p['ewma'][i]:.10f}\t{p['s2'][i]:.10f}\t{tr[i]}\n")
        print(f"  dias validos={len(dias)} ({np.datetime64(int(dias[0]), 'D')}..{np.datetime64(int(dias[-1]), 'D')}) "
              f"con prevision={int(np.isfinite(p['har']).sum())}")
        meses = lm.mes_de_dia(dias)
        for cod, nombre in lm.TRAMOS.items():
            m = (tr == cod) & np.isfinite(p["har"])
            if not m.any():
                continue
            err = {q: np.abs(L[m] - p[q][m]) for q in ("har", "ayer", "ewma")}
            linea = f"  {nombre:9s} n={int(m.sum())} MAE har={err['har'].mean():.4f} ayer={err['ayer'].mean():.4f} ewma={err['ewma'].mean():.4f}"
            base, reps = lm.bootstrap_bloques(meses[m], lambda i: np.array([np.mean(err["har"][i] - err["ayer"][i]), np.mean(err["har"][i] - err["ewma"][i])]))
            lo, hi = lm.ic95(reps)
            print(linea + f" | har-ayer {base[0]:+.4f} [{lo[0]:+.4f},{hi[0]:+.4f}] har-ewma {base[1]:+.4f} [{lo[1]:+.4f},{hi[1]:+.4f}]")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])

"""M1 · construye las series diarias de RV (BV y cinta real v2) y las guarda en la carpeta privada.
Definiciones en preregistro.md. Un dato ausente nunca vale 0: dia no valido = NaN."""
import os

import duckdb
import numpy as np

DIA = 86400
COMUN = "/datos/investigacion/fable-1216/comun/"
OUT = "/datos/investigacion/fable-1216/m1/"
V2 = "/datos/derivados/v2/velas_1m/"
os.makedirs(OUT, exist_ok=True)


def rejilla(t, c, cov=None):
    """Precio por minuto en rejilla de dias UTC completos (NaN = sin precio) y cobertura (0 si no hay fila)."""
    t0 = (int(t[0]) // DIA) * DIA
    n = ((int(t[-1]) // DIA) + 1) * 1440 - t0 // 60
    p = np.full(n, np.nan)
    k = (t - t0) // 60
    p[k] = c
    cb = np.zeros(n, dtype=bool)
    cb[k] = True if cov is None else (cov > 0)
    return t0, p, cb


def cierres(p, m):
    """Cierre de cada cubo de m minutos = ultimo precio no nulo del cubo (NaN si no hay ninguno)."""
    M = p.reshape(-1, m)
    c = np.full(len(M), np.nan)
    for j in range(m):
        ok = ~np.isnan(M[:, j])
        c[ok] = M[ok, j]
    return c


def arrastra(c, completo):
    """Tratamiento B: cubo sin precio pero totalmente cubierto hereda el ultimo precio; uno no cubierto corta."""
    n = len(c)
    i = np.arange(n)
    hay = ~np.isnan(c)
    ult = np.maximum.accumulate(np.where(hay, i, -1))
    corte = np.maximum.accumulate(np.where(~hay & ~completo, i, -1))
    out = c.copy()
    pon = ~hay & (ult >= 0) & (ult > corte)
    out[pon] = c[ult[pon]]
    return out


def rv_dia(c, m, min_n):
    """RV diaria de cierres de cubos de m minutos consecutivos; (rv con NaN si n < min_n, n)."""
    nd = len(c) * m // 1440
    r = np.log(c[1:] / c[:-1])
    ok = ~np.isnan(r)
    d = (np.arange(1, len(c)) * m) // 1440
    rv = np.bincount(d[ok], weights=r[ok] ** 2, minlength=nd)
    n = np.bincount(d[ok], minlength=nd)
    rv = np.where(n >= min_n, rv, np.nan)
    return rv, n


con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='10GB'")


def cinta(bolsa, sim):
    q = (f"SELECT epoch(ts)::BIGINT AS t, cierre, coalesce(cobertura,0)::INTEGER AS cob "
         f"FROM read_parquet('{V2}bolsa={bolsa}/mercado=perpetuo/simbolo={sim}/mes=*/datos.parquet') ORDER BY 1")
    r = con.execute(q).fetchnumpy()
    t = np.asarray(r["t"], dtype=np.int64)
    c = np.ma.filled(np.ma.asarray(r["cierre"], dtype=float), np.nan)
    cob = np.asarray(np.ma.filled(r["cob"], 0), dtype=np.int64)
    assert (np.diff(t) > 0).all(), "minutos repetidos o desordenados"
    c[c <= 0] = np.nan
    return t, c, cob


for sim in ("BTC", "ETH", "SOL"):
    z = np.load(COMUN + f"k1m_{sim}USDT.npz")
    t0, p, cb = rejilla(z["t"].astype(np.int64), z["c"].astype(float))
    d0 = t0 // DIA
    rv5, n5 = rv_dia(cierres(p, 5), 5, 250)
    rv1, n1 = rv_dia(p, 1, 1250)
    rv15, n15 = rv_dia(cierres(p, 15), 15, 84)
    dias = d0 + np.arange(len(rv5))
    np.savez(OUT + f"bv_{sim}.npz", dia=dias, rv5=rv5, n5=n5, rv1=rv1, rv15=rv15)
    # cotejo con comun/har_*.tsv
    h = np.genfromtxt(COMUN + f"har_{sim}USDT.tsv", delimiter="\t", names=True, usecols=(0, 3))
    hd = h["dia"].astype(np.int64)
    mio = dict(zip(dias[~np.isnan(rv5)], rv5[~np.isnan(rv5)]))
    dif = max(abs(np.log(mio[d] / v)) for d, v in zip(hd, h["rv"]))
    print(f"BV {sim}: dias {len(dias)} validos rv5 {int((~np.isnan(rv5)).sum())} (tsv {len(hd)}) rv1 "
          f"{int((~np.isnan(rv1)).sum())} rv15 {int((~np.isnan(rv15)).sum())} max|dif ln rv5 vs tsv| {dif:.2e}")
    for bolsa in ("binance", "bybit"):
        try:
            t, c, cob = cinta(bolsa, sim)
        except Exception as e:  # la otra bolsa es opcional
            print(f"cinta {bolsa} {sim}: NO DISPONIBLE ({type(e).__name__}: {str(e)[:120]})")
            continue
        t0c, pc, cov = rejilla(t, c, cob)
        d0c = t0c // DIA
        c5 = cierres(pc, 5)
        comp5 = cov.reshape(-1, 5).all(axis=1)
        a5, na5 = rv_dia(c5, 5, 250)
        b5, nb5 = rv_dia(arrastra(c5, comp5), 5, 250)
        a1, na1 = rv_dia(pc, 1, 1250)
        b1, nb1 = rv_dia(arrastra(pc, cov), 1, 1250)
        nocob = (~cov).reshape(-1, 1440).sum(axis=1)
        sinop = (cov & np.isnan(pc)).reshape(-1, 1440).sum(axis=1)
        dc = d0c + np.arange(len(a5))
        np.savez(OUT + f"cinta_{bolsa}_{sim}.npz", dia=dc, rv5A=a5, n5A=na5, rv5B=b5, n5B=nb5, rv1A=a1, rv1B=b1,
                 nocob=nocob, sinop=sinop)
        print(f"cinta {bolsa} {sim}: dias {len(dc)} ({np.datetime64(int(dc[0]), 'D')}..{np.datetime64(int(dc[-1]), 'D')}) "
              f"validos 5A {int((~np.isnan(a5)).sum())} 5B {int((~np.isnan(b5)).sum())} 1A {int((~np.isnan(a1)).sum())} "
              f"dias con min no cubiertos {int((nocob > 0).sum())} (enteros {int((nocob == 1440).sum())}) "
              f"min sin operaciones total {int(sinop.sum())}")

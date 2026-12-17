"""T41 · extraccion (preregistro.md, secciones 1 y 2). Tres pasos, por serie (bolsa, mercado, simbolo):
  paso 1  velas por hora, histograma por dia y cubo, `grandes` por dia y escalon del codigo (k = floor(2 log2 usd))
  umbrales  c1, c24 (hora), d y dg (semana, emulando recalcula_umbrales), e (dia, P99,9 de los 7 previos)
  paso 2  eventos por hora, tipo y definicion (n, usd, usd compra, usd venta)
Escribe solo en /datos/investigacion/fable-1216/t41/ (privado; agregados por hora, nada por evento).
uso: extrae.py [paso1] [paso2]   (sin argumentos: los dos)"""
import math
import os
import sys
import time

import duckdb
import numpy as np
import pandas as pd

R = "/datos/derivados/v2"
OUT = "/datos/investigacion/fable-1216/t41"
SERIES = [(b, m, s) for b in ("binance", "bybit", "okx") for m in ("perpetuo", "spot") for s in ("BTC", "ETH", "SOL")]
TIPOS = ("ejecucion", "grupo_1ms")
D0 = 18262                       # 2020-01-01 en dias desde 1970
ND = 2520                        # hasta 2026-11-24, de sobra
K0, NK = 32, 48                  # escalones exactos con `grandes`: k >= 32 (borde 65.536)
C0, NC = 120, 341                # indice de cubo = cubo + 120
FRACCION = 0.10                  # NIVELES['grande'] (app/orderflow.py:292)
SUELO = 50_000.0


def nombre(s):
    return "_".join(s)


def ruta(tabla, s):
    return f"{R}/{tabla}/bolsa={s[0]}/mercado={s[1]}/simbolo={s[2]}/*/datos.parquet"


def conecta():
    con = duckdb.connect()
    con.execute("SET threads=4; SET memory_limit='10GB'; SET TimeZone='UTC'")
    return con


def paso1():
    con = conecta()
    os.makedirs(f"{OUT}/p1", exist_ok=True)
    for s in SERIES:
        t0 = time.time()
        n = nombre(s)
        con.execute(f"""COPY (SELECT CAST(epoch(ts) AS BIGINT) // 3600 AS h, cobertura, cierre, volumen_usd, compra_usd,
            venta_usd FROM read_parquet('{ruta('velas_1h', s)}') ORDER BY 1) TO '{OUT}/p1/{n}_velas.parquet' (FORMAT parquet)""")
        con.execute(f"""COPY (SELECT CAST(epoch(ts) AS BIGINT) // 86400 AS d, tipo, cubo, sum(n) AS n, sum(usd) AS usd
            FROM read_parquet('{ruta('histograma', s)}') GROUP BY 1, 2, 3) TO '{OUT}/p1/{n}_hist.parquet' (FORMAT parquet)""")
        con.execute(f"""COPY (SELECT ts_ms // 86400000 AS d, tipo, CAST(floor(2 * log2(usd)) AS INTEGER) AS k,
            count(*) AS n, sum(usd) AS usd, count(*) FILTER (lado IS NULL) AS n_nulo,
            coalesce(sum(usd) FILTER (lado IS NULL), 0) AS usd_nulo, min(usd) AS usd_min
            FROM read_parquet('{ruta('grandes', s)}') GROUP BY 1, 2, 3) TO '{OUT}/p1/{n}_esc.parquet' (FORMAT parquet)""")
        print("paso1", n, round(time.time() - t0, 1), "s", flush=True)
    s = SERIES[0]
    print("lados:", con.execute(f"SELECT tipo, lado, count(*) FROM read_parquet('{ruta('grandes', s)}') "
                                "WHERE mes = '2021-01' GROUP BY 1, 2 ORDER BY 1, 2").fetchall())
    print("lados hist:", con.execute(f"SELECT DISTINCT tipo, lado FROM read_parquet('{ruta('histograma', s)}') "
                                     "WHERE mes = '2021-01' ORDER BY 1, 2").fetchall())


def carga(s):
    """Matrices por dia de una serie: valido, escalones (usd), histograma (n y usd por cubo), por tipo."""
    n = nombre(s)
    v = pd.read_parquet(f"{OUT}/p1/{n}_velas.parquet")
    v["di"] = v["h"] // 24 - D0
    completos = v[v["cobertura"] == 1].groupby("di").size()
    valido = np.zeros(ND, bool)
    valido[completos.index[(completos == 24) & (completos.index >= 0) & (completos.index < ND)]] = True
    hist = pd.read_parquet(f"{OUT}/p1/{n}_hist.parquet")
    esc = pd.read_parquet(f"{OUT}/p1/{n}_esc.parquet")
    m = {"velas": v, "valido": valido}
    for t in TIPOS:
        E = np.zeros((ND, NK))
        e = esc[(esc["tipo"] == t) & (esc["k"] >= K0)]
        np.add.at(E, (e["d"].to_numpy() - D0, np.minimum(e["k"].to_numpy() - K0, NK - 1)), e["usd"].to_numpy())
        HN = np.zeros((ND, NC))
        HU = np.zeros((ND, NC))
        x = hist[hist["tipo"] == t]
        ci = np.clip(x["cubo"].to_numpy() + C0, 0, NC - 1)
        np.add.at(HN, (x["d"].to_numpy() - D0, ci), x["n"].to_numpy().astype(float))
        np.add.at(HU, (x["d"].to_numpy() - D0, ci), x["usd"].to_numpy())
        m[t] = (E, HN, HU)
    return m


LO = 10 ** ((np.arange(NC) - C0) / 20)       # borde inferior de cada cubo
HI = 10 ** ((np.arange(NC) - C0 + 1) / 20)


def umbral_de(e, hu):
    """Emula umbral_de (app/orderflow.py:1584): el escalon mas ALTO cuyo volumen (el y los de encima) llega a la
    fraccion del total. e = usd por escalon k >= 32 (exacto), hu = usd por cubo del histograma (total y k < 32)."""
    total = hu.sum()
    if total <= 0:
        return None, ""
    encima = e[::-1].cumsum()[::-1]
    ok = np.flatnonzero(encima >= FRACCION * total)
    if len(ok):
        return K0 + int(ok[-1]), "exacto"
    for k in range(K0 - 1, -1, -1):
        b = 2 ** (k / 2)
        parte = np.clip((np.log(HI) - math.log(b)) / (np.log(HI) - np.log(LO)), 0, 1)
        if (hu * parte).sum() >= FRACCION * total:
            return k, "histograma"
    return 0, "histograma"


def semanal(partes):
    """partes: lista de (valido, E, HU) de las series que se juntan. Devuelve k vigente por dia (nan sin umbral),
    y la tabla de semanas (lunes, k calculado o nan, origen, series que entran)."""
    vig = np.full(ND, np.nan)
    filas = []
    k_vig = np.nan
    for di in range(ND):
        if (di + D0) % 7 == 4 and di >= 7:      # lunes
            e = np.zeros(NK)
            hu = np.zeros(NC)
            entran = 0
            for valido, E, HU in partes:
                if valido[di - 7:di].all() and HU[di - 7:di].sum() > 0:
                    e += E[di - 7:di].sum(0)
                    hu += HU[di - 7:di].sum(0)
                    entran += 1
            k, origen = umbral_de(e, hu) if entran else (None, "")
            if k is not None:
                k_vig = k
            filas.append((di + D0, np.nan if k is None else k, origen, entran))
        vig[di] = k_vig
    return vig, pd.DataFrame(filas, columns=["lunes", "k", "origen", "series"])


def p999(valido, HN):
    """Cubo (indice) que contiene el P99,9 por numero en los 7 dias previos; nan si no hay 7 validos o no hay datos."""
    out = np.full(ND, np.nan)
    for di in range(7, ND):
        if not valido[di - 7:di].all():
            continue
        n = HN[di - 7:di].sum(0)
        tot = n.sum()
        if tot <= 0:
            continue
        out[di] = np.searchsorted(n.cumsum(), 0.999 * tot) - C0
    return out


def umbrales():
    os.makedirs(f"{OUT}/p2", exist_ok=True)
    M = {s: carga(s) for s in SERIES}
    dias = {}
    for s in SERIES:
        m = M[s]
        d = pd.DataFrame({"d": np.arange(ND) + D0, "valido": m["valido"]})
        sem = []
        for t, c in zip(TIPOS, ("S", "M")):
            E, HN, HU = m[t]
            vig, w = semanal([(m["valido"], E, HU)])
            d["k_d" + c] = vig
            w["tipo"], w["defi"] = t, "d"
            sem.append(w)
            d["cubo_e" + c] = p999(m["valido"], HN)
            d["hist_n" + c] = HN.sum(1)
            d["hist_usd" + c] = HU.sum(1)
        dias[s] = (d, sem)
    for mercado in ("perpetuo", "spot"):
        for sim in ("BTC", "ETH", "SOL"):
            grupo = [s for s in SERIES if s[1] == mercado and s[2] == sim]
            for t, c in zip(TIPOS, ("S", "M")):
                vig, w = semanal([(M[s]["valido"], M[s][t][0], M[s][t][2]) for s in grupo])
                w["tipo"], w["defi"] = t, "dg"
                for s in grupo:
                    dias[s][0]["k_dg" + c] = vig
                    dias[s][1].append(w)
    for s in SERIES:
        n = nombre(s)
        d, sem = dias[s]
        d.to_parquet(f"{OUT}/p2/{n}_dias.parquet")
        pd.concat(sem).to_parquet(f"{OUT}/p2/{n}_semanas.parquet")
        v = M[s]["velas"]
        h = pd.DataFrame({"h": np.arange(v["h"].min(), v["h"].max() + 1)}).merge(v.drop(columns="di"), on="h", how="left")
        delta = (h["compra_usd"] - h["venta_usd"]).where(h["cobertura"] == 1)
        h["delta"] = delta
        h["c1"] = 0.01 * delta.abs().shift(1)
        h["c24"] = 0.01 * delta.abs().rolling(24, min_periods=12).median().shift(1)
        h.to_parquet(f"{OUT}/p2/{n}_horas.parquet")
    return dias


def paso2():
    dias = umbrales()
    con = conecta()
    defs = ("a", "b", "c1", "c24", "d", "dg")
    for s in SERIES:
        t0 = time.time()
        n = nombre(s)
        d = dias[s][0]
        h = pd.read_parquet(f"{OUT}/p2/{n}_horas.parquet")[["h", "c1", "c24"]]
        h["d"] = h["h"] // 24
        th = h.merge(d[["d", "k_dS", "k_dM", "k_dgS", "k_dgM"]], on="d", how="left")
        for c in ("dS", "dM", "dgS", "dgM"):
            th[c] = np.round(2.0 ** (th["k_" + c] / 2))          # borde_usd (app/orderflow.py:1579)
        for c in ("c1", "c24", "dS", "dM", "dgS", "dgM"):          # bajo el suelo de `grandes`: no medible
            th[c] = th[c].where(th[c] >= SUELO)
        th = th[["h", "c1", "c24", "dS", "dM", "dgS", "dgM"]]
        te = pd.concat([pd.DataFrame({"d": d["d"], "tipo": t, "cubo": d["cubo_e" + c]}) for t, c in zip(TIPOS, ("S", "M"))])
        te = te.dropna()
        te["cubo"] = te["cubo"].astype(int)
        con.register("th", th)
        con.register("te", te)
        cond = {"a": "g.usd >= 1000000", "b": "g.usd >= 500000", "c1": "g.usd >= th.c1", "c24": "g.usd >= th.c24",
                "d": "g.usd >= CASE WHEN g.tipo = 'ejecucion' THEN th.dS ELSE th.dM END",
                "dg": "g.usd >= CASE WHEN g.tipo = 'ejecucion' THEN th.dgS ELSE th.dgM END"}
        cols = []
        for x in defs:
            f = cond[x]
            cols += [f"count(*) FILTER ({f}) AS n_{x}", f"coalesce(sum(g.usd) FILTER ({f}), 0) AS u_{x}",
                     f"coalesce(sum(g.usd) FILTER ({f} AND g.lado = 'compra'), 0) AS uc_{x}",
                     f"coalesce(sum(g.usd) FILTER ({f} AND g.lado = 'venta'), 0) AS uv_{x}"]
        ev = con.execute(f"""SELECT g.ts_ms // 3600000 AS h, g.tipo, {', '.join(cols)},
            count(*) FILTER (g.usd >= 1000000 AND g.lado IS NULL) AS n_a_nulo
            FROM read_parquet('{ruta('grandes', s)}') g LEFT JOIN th ON th.h = g.ts_ms // 3600000
            GROUP BY 1, 2""").df()
        eh = con.execute(f"""SELECT CAST(epoch(x.ts) AS BIGINT) // 3600 AS h, x.tipo,
            coalesce(sum(x.n) FILTER (x.cubo >= te.cubo), 0) AS n_e, coalesce(sum(x.usd) FILTER (x.cubo >= te.cubo), 0) AS u_e,
            coalesce(sum(x.usd) FILTER (x.cubo >= te.cubo AND x.lado = 'compra'), 0) AS uc_e,
            coalesce(sum(x.usd) FILTER (x.cubo >= te.cubo AND x.lado = 'venta'), 0) AS uv_e,
            coalesce(sum(x.n) FILTER (x.cubo >= 120), 0) AS n_ah, coalesce(sum(x.usd) FILTER (x.cubo >= 120), 0) AS u_ah,
            sum(x.n) AS n_tot, sum(x.usd) AS u_tot
            FROM read_parquet('{ruta('histograma', s)}') x
            LEFT JOIN te ON te.d = CAST(epoch(x.ts) AS BIGINT) // 86400 AND te.tipo = x.tipo
            GROUP BY 1, 2""").df()
        ev.merge(eh, on=["h", "tipo"], how="outer").to_parquet(f"{OUT}/p2/{n}_eventos.parquet")
        con.unregister("th")
        con.unregister("te")
        print("paso2", n, len(ev), len(eh), round(time.time() - t0, 1), "s", flush=True)


if __name__ == "__main__":
    pasos = sys.argv[1:] or ["paso1", "paso2"]
    if "paso1" in pasos:
        paso1()
    if "paso2" in pasos:
        paso2()

"""Segunda cuenta de doce cifras nuevas (tres por estudio), elegidas en preregistro/REP2.md antes de verlas.

No importa nada de los estudios ni de rep2: lee la cinta y las velas publicas con sus propias consultas y rehace las reglas a partir de los planes.
Compara con las tablas que dejo cada programa en el arbol de su brazo. Escribe CUENTA2.tsv.
"""
from __future__ import annotations

import csv
import glob
import io
import os
import sys
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parents[1]
ARBOL = Path(os.environ.get("REP2_ARBOL", "/home/impl/scripts-rep2/arbol"))
T12 = "investigacion/2026-12-trading12"
CINTA = "/datos/derivados/v2"
CERO = pd.Timestamp("2020-01-01", tz="UTC")
TRES = ("BTC", "ETH", "SOL")
F24, J25 = pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2025-07-01", tz="UTC")
DIAS = (pd.Timestamp("2026-11-13", tz="UTC") - CERO).days
con = duckdb.connect()
con.execute("SET memory_limit='4GB'; SET threads=4; SET TimeZone='UTC'")
FILAS: list[list] = []
CAJONES = (1, 3, 7)  # dias


def tabla(brazo: str, ruta: str) -> list[dict]:
    with open(ARBOL / brazo / T12 / ruta, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def una(filas: list[dict], **k) -> dict:
    x = [r for r in filas if all(r[a] == b for a, b in k.items())]
    assert len(x) == 1, (k, len(x))
    return x[0]


def anota(estudio: str, cifra: str, publicado: str, mia: float, cuenta: bool = False) -> None:
    p = float(publicado)
    bien = p == mia if cuenta else abs(mia - p) <= max(1e-3 * abs(p), 1e-6)
    FILAS.append([estudio, cifra, f"{p:.6g}", f"{mia:.6g}", "si" if bien else "NO"])
    print(*FILAS[-1], sep=" | ", flush=True)


FALTAN = con.sql(f"SELECT bolsa, mercado, simbolo, mes FROM read_csv('{CINTA}/_control/meses_sin_dato.tsv', delim='\t', header=true, all_varchar=true)").df()


def sin_mes(s: str, mercado: str, bolsa: str | None = None) -> set[str]:
    q = FALTAN[(FALTAN.simbolo == s) & (FALTAN.mercado == mercado) & ((FALTAN.bolsa == bolsa) if bolsa else True)]
    return set(q.mes)


def dias_buenos(s: str, mercado: str) -> np.ndarray:
    d = pd.date_range(CERO, periods=DIAS, freq="D").strftime("%Y-%m")
    return ~np.isin(d, sorted(sin_mes(s, mercado)))


# ---------------------------------------------------------------- D1
def umbral(h: np.ndarray, parte: float = 0.1) -> float:
    """h: USD por cubo de 1/20 de decada. Se baja desde arriba hasta juntar la parte."""
    quiere, junto = parte * h.sum(), 0.0
    for k in range(len(h) - 1, -1, -1):
        if h[k] > 0 and junto + h[k] >= quiere:
            return 10 ** ((k + 1 - (quiere - junto) / h[k]) / 20)
        junto += h[k]
    return np.nan


def encima(h: np.ndarray, u: float) -> float:
    pos = 20 * np.log10(u)
    borde = np.arange(len(h))
    return float((h * np.clip(borde + 1 - pos, 0, 1)).sum())


def d1() -> dict:
    out, efecto, dias = {}, [], 0
    for s, m in (("BTC", "spot"), ("ETH", "spot"), ("SOL", "spot"), ("BTC", "perpetuo")):
        q = con.sql(f"""SELECT date_diff('day', TIMESTAMPTZ '2020-01-01 00:00:00+00', date_trunc('day', ts)) AS d, CASE WHEN cubo < 0 THEN 0 ELSE cubo END AS k,
            sum(usd) AS todo, sum(CASE WHEN extract(hour FROM ts) >= 2 THEN usd ELSE 0 END) AS tarde
            FROM read_parquet('{CINTA}/histograma/*/mercado={m}/simbolo={s}/*/*.parquet', hive_partitioning=0) WHERE tipo = 'grupo_1ms' GROUP BY 1, 2""").df()
        q = q[(q.d >= 0) & (q.d < DIAS) & (q.k < 200)]
        T, L = np.zeros((DIAS, 200)), np.zeros((DIAS, 200))
        T[q.d, q.k], L[q.d, q.k] = q.todo, q.tarde
        malos = ~dias_buenos(s, m)
        T[malos], L[malos] = 0, 0
        hay = T.sum(1) > 0
        diario, semanal, pone = np.full(DIAS, np.nan), np.full(DIAS, np.nan), np.nan
        for d in range(DIAS):
            if d >= 7 and hay[d - 7:d].all():
                diario[d] = umbral(T[d - 7:d].sum(0))
                if (CERO + pd.Timedelta(days=d)).weekday() == 0:
                    pone = 2 ** (np.floor(2 * np.log2(diario[d])) / 2)
            semanal[d] = pone
        c = {}
        for n, u in (("V3", diario), ("V1", semanal)):
            c[n] = np.array([encima(L[d], u[d]) / L[d].sum() if L[d].sum() > 0 and np.isfinite(u[d]) else np.nan for d in range(DIAS)])
        fit = np.arange(DIAS) < (F24 - CERO).days
        out[s, m] = (diario, c["V3"][fit])
        if m == "spot":
            e = (np.abs(np.log(np.maximum(c["V3"], 1e-6) * 10)) - np.abs(np.log(np.maximum(c["V1"], 1e-6) * 10)))[fit]
            efecto.append(np.nansum(e))
            dias += int(np.isfinite(e).sum())
    niv, ctr, hoy = tabla("nuevo", "tbalc/D1_NIVELES.tsv"), tabla("nuevo", "tbalc/D1_CONTRASTES.tsv"), tabla("nuevo", "tbalc/D2_VIGENTES.tsv")
    p = una(niv, activo="BTC", tipo="spot", regla="V3", tramo="ajuste", tercil="todos")
    x = out["BTC", "spot"][1]
    anota("D1", "BTC spot, V3, ajuste: dias", p["n_dias"], int(np.isfinite(x).sum()), True)
    anota("D1", "BTC spot, V3, ajuste: cuota media (%)", p["cuota_media_pct"], 100 * np.nanmean(x))
    p = una(ctr, tramo="ajuste", tipo="spot", contraste="V3-V1")
    anota("D1", "spot, ajuste, V3-V1: dias-moneda", p["n_dias"], dias, True)
    anota("D1", "spot, ajuste, V3-V1: efecto en L", p["efecto_L"], sum(efecto) / dias)
    anota("D1", "BTC perpetuo, U del 2026-11-12 (USD)", una(hoy, activo="BTC", tipo="perpetuo")["U_orden_grande_usd"], round(out["BTC", "perpetuo"][0][-1]))
    return out


# ---------------------------------------------------------------- T49 y T48
def velas(s: str, bolsa: str, mercado: str, cols: str) -> pd.DataFrame:
    q = con.sql(f"""SELECT date_diff('minute', TIMESTAMPTZ '2020-01-01 00:00:00+00', ts) AS i, {cols}
        FROM read_parquet('{CINTA}/velas_1m/bolsa={bolsa}/mercado={mercado}/simbolo={s}/*/*.parquet')""").df()
    return q.set_index("i").reindex(range(DIAS * 1440))


def sigma_har(cierre: pd.Series) -> np.ndarray:
    """HAR en ln de la varianza de 5 min: ayer, media de 7 y de 30 dias; reajuste cada 30 dias con todo lo anterior; antes de 365 filas, EWMA 0,9."""
    c5 = np.log(cierre.to_numpy()[4::5])
    r = np.concatenate([[np.nan], c5[1:] - c5[:-1]]).reshape(-1, 288)
    y = np.log((r**2).sum(1))
    y[~np.isfinite(y)] = np.nan
    s = pd.Series(np.append(y, np.nan))
    X = np.column_stack([np.ones(len(s)), s.shift(1), s.shift(1).rolling(7, min_periods=6).mean(), s.shift(1).rolling(30, min_periods=25).mean()])
    X[:30] = np.nan
    media, ew = np.nan, np.full(len(s), np.nan)
    for d, v in enumerate(s):
        ew[d] = media if d >= 30 else np.nan
        if np.isfinite(v):
            media = v if not np.isfinite(media) else 0.9 * media + 0.1 * v
    out, b = np.exp(0.5 * ew), None
    for d in range(len(s)):
        if d % 30 == 0:
            k = np.isfinite(X[:d]).all(1) & np.isfinite(s.to_numpy()[:d])
            if k.sum() >= 365:
                b = np.linalg.solve(X[:d][k].T @ X[:d][k], X[:d][k].T @ s.to_numpy()[:d][k])
        if b is not None and np.isfinite(X[d]).all():
            out[d] = np.exp(0.5 * X[d] @ b)
    return out


def puntos_spot() -> None:
    reales = dias = 0
    for s in TRES:
        D = pd.Series(0.0, range(DIAS * 288))
        hay = pd.Series(0, D.index)
        for b in ("binance", "bybit", "okx"):
            v = velas(s, b, "spot", "compra_usd, venta_usd")
            g = v.groupby(v.index // 5).agg(["sum", "count"])
            ok = (g["compra_usd"]["count"] == 5) & (g["venta_usd"]["count"] == 5)
            D += (g["compra_usd"]["sum"] - g["venta_usd"]["sum"]).where(ok, 0)
            hay += ok
        c = velas(s, "binance", "spot", "cierre")["cierre"].to_numpy()[4::5]
        r = np.r_[np.nan, np.diff(np.log(c))]
        val = (hay > 0).to_numpy() & np.isfinite(r) & np.repeat(dias_buenos(s, "spot"), 288)
        d = D.to_numpy()
        absorbe = np.where(val & (d * r <= 0), np.abs(d), 0.0)
        q = np.full(DIAS, np.nan)
        for k in range(7, DIAS):
            w = slice((k - 7) * 288, k * 288)
            if val[w].mean() >= 0.9:
                x = np.sort(absorbe[w][absorbe[w] > 0])[::-1]
                q[k] = x[np.argmax(np.cumsum(x) >= 0.1 * x.sum())]
        rige = np.repeat(q, 288)
        for k in range(DIAS):  # de 00:00 a 01:15 rige el de ayer
            rige[k * 288:k * 288 + 15] = q[k - 1] if k else np.nan
        mide = val & (rige > 0)
        punto = mide & (np.abs(d) >= rige) & (d * r <= 0) & (d != 0)
        dia = np.arange(len(d)) // 288
        buenos = np.bincount(dia, mide) >= 0.9 * 288
        fit = buenos & (np.arange(DIAS) < (F24 - CERO).days)
        reales += int(np.bincount(dia, punto)[fit].sum())
        dias += int(fit.sum())
    p = una(tabla("nuevo", "tbalc/T49_PREGUNTAS.tsv"), pregunta="T49-Q2", tramo="ajuste", tipo="spot", que="puntos por dia y activo: reales - flujo barajado")
    anota("T49", "Q2 spot, ajuste: dias-moneda", p["n"], dias, True)
    anota("T49", "Q2 spot, ajuste: puntos por dia y moneda", p["media"], reales / dias)


def compras_en_minimos(D1: dict) -> None:
    minimos, resto = [], []
    for s in TRES:
        u = D1[s, "spot"][0]
        q = con.sql(f"""SELECT date_diff('hour', TIMESTAMPTZ '2020-01-01 00:00:00+00', ts) AS h, lado, usd_desde AS a, usd_hasta AS b, sum(usd) AS usd
            FROM read_parquet('{CINTA}/histograma/*/mercado=spot/simbolo={s}/*/*.parquet', hive_partitioning=0) WHERE tipo = 'grupo_1ms' GROUP BY ALL""").df()
        q = q[(q.h >= 0) & (q.h < DIAS * 24)]
        q = q[dias_buenos(s, "spot")[q.h // 24]]
        rige = u[q.h // 24].copy()
        noche = (q.h % 24 < 2).to_numpy()
        rige[noche] = np.r_[np.nan, u[:-1]][q.h[noche] // 24]
        gran = q.usd * np.clip(np.log(q.b / rige) / np.log(q.b / q.a), 0, 1) * (q.lado == "compra")
        G, T = np.bincount(q.h, np.nan_to_num(gran), DIAS * 24), np.bincount(q.h, q.usd, DIAS * 24)
        baja = np.log(velas(s, "binance", "spot", "minimo")["minimo"])
        lo = baja.groupby(baja.index // 60).min()  # una hora sin ningun minuto no tiene minimo
        antes = lo.shift(1).rolling(24, min_periods=1).min()
        sg = pd.Series(np.repeat(sigma_har(velas(s, "binance", "perpetuo", "cierre")["cierre"])[:DIAS], 24))
        uh = np.repeat(u, 24)
        uh[np.arange(DIAS * 24) % 24 < 2] = np.repeat(np.r_[np.nan, u[:-1]], 24)[np.arange(DIAS * 24) % 24 < 2]
        t = pd.date_range(CERO, periods=DIAS * 24, freq="h")
        ok = np.isfinite(uh) & (T > 0) & np.isfinite(sg) & np.isfinite(lo) & np.isfinite(antes) & (t >= F24) & (t < J25) & (t.dayofweek >= 5)
        en = lo <= antes + 0.25 * sg
        minimos.append(G[ok & en].sum() / T[ok & en].sum())
        resto.append(G[ok & ~en].sum() / T[ok & ~en].sum())
    p = una(tabla("nuevo", "tbalc/T49_PREGUNTAS.tsv"), pregunta="T49-Q5", tramo="seleccion", que="ln(cuota de compra grande en minimos / fuera): fin de semana")
    anota("T49", "Q5 fin de semana, seleccion: % de compra grande en minimos", p["media"], 100 * np.mean(minimos))
    anota("T49", "Q5 fin de semana, seleccion: % de compra grande fuera", p["control"], 100 * np.mean(resto))


def zona_cargada() -> None:
    """T48-Q1, BTC, ajuste: parte de las veces que la zona mas cargada aguanta, entre los toques que tienen pareja al azar (plan de T48)."""
    v = velas("BTC", "binance", "perpetuo", "cierre, maximo, minimo, compra_usd + venta_usd AS vol")
    c, h, m = (np.log(v[k].to_numpy()) for k in ("cierre", "maximo", "minimo"))
    vol, sg = v["vol"].to_numpy(), sigma_har(v["cierre"])
    fin = (F24 - CERO).days * 1440
    dias = np.arange(7, fin // 1440 - 14)
    laborable = np.array([(CERO + pd.Timedelta(days=int(d))).weekday() < 5 for d in dias])
    azar = np.random.default_rng(32052 + 100)  # el mismo sorteo que declara el plan: 20 dias del mismo tipo (laborable o no)

    def toca(t: int, zl: float, zh: float, s: float) -> tuple | None:
        """(por arriba, edad en cajones, aguanta) del primer toque viniendo de 0,25 s; aguanta = None si no se resuelve en 24 h."""
        sep, z = 0.25 * s, np.arange(t - 1, min(t + 14 * 1440, fin))
        lejos = z[(c[z] >= zh + sep) | (c[z] <= zl - sep)]
        if not len(lejos):
            return None
        arriba = c[lejos[0]] >= zh + sep
        z = np.arange(lejos[0] + 1, min(t + 14 * 1440, fin))
        z = z[(m[z] <= zh) if arriba else (h[z] >= zl)]
        if not len(z):
            return None
        q = np.arange(z[0], min(z[0] + 1440, fin))
        rompe = q[(m[q] <= zl - sep) if arriba else (h[q] >= zh + sep)]
        vuelve = q[(h[q] >= zh + sep) if arriba else (m[q] <= zl - sep)]
        vuelve = vuelve[vuelve > z[0]]
        fallo = None if not len(rompe) and not len(vuelve) else len(vuelve) > 0 and (not len(rompe) or vuelve[0] < rompe[0])
        return bool(arriba), int(np.digitize((z[0] - t) / 1440, CAJONES)), fallo

    resueltos, con_pareja = [], []
    for d in dias:
        t = int(d) * 1440
        a = slice(t - 7 * 1440, t)
        s, p = sg[d], c[t - 1]
        ok = np.isfinite(m[a]) & np.isfinite(h[a]) & np.isfinite(vol[a])
        if not (np.isfinite(s) and np.isfinite(p)) or ok.mean() < 0.95:
            continue
        lo, hi, w, cubo = m[a][ok], h[a][ok], vol[a][ok], 0.05 * s
        n = int(np.ceil(max(hi.max() - p, p - lo.min()) / cubo)) + 3
        x = p + (np.arange(-n, n + 2) - 0.5) * cubo
        carga = np.zeros(len(x) - 1)
        for l1, h1, w1 in zip(lo, np.maximum(hi, lo + 1e-9), w, strict=True):  # minuto a minuto, repartido por igual entre su minimo y su maximo
            i, j = int((l1 - x[0]) / cubo), int((h1 - x[0]) / cubo)
            k = np.arange(max(i - 1, 0), min(j + 2, len(carga)))
            carga[k] += w1 * np.clip(np.minimum(h1, x[k + 1]) - np.maximum(l1, x[k]), 0, None) / (h1 - l1)
        tres = carga[:-2] + carga[1:-1] + carga[2:]
        k = int(np.argmax(tres)) + 1
        zl, zh = x[k - 1], x[k + 2]
        otros = [int(u) for u in azar.permutation(dias[(laborable == laborable[d - 7]) & (dias != d)]) if np.isfinite(sg[u]) and np.isfinite(c[u * 1440 - 1])][:20]
        e = toca(t, zl, zh, s)
        if e is None or e[2] is None:
            continue
        resueltos.append(e[2])
        for u in otros:
            pu, su = c[u * 1440 - 1], sg[u]
            f = toca(u * 1440, pu + (zl - p) / s * su, pu + (zh - p) / s * su, su)
            if f and f[2] is not None and f[:2] == e[:2]:
                con_pareja.append(e[2])
                break
    p = una(tabla("nuevo", "tbalc/T48_MAPAS.tsv"), familia="T48-Q1", tramo="ajuste", que="aguanta - AZAR, BTC")
    print("T48: resueltos antes de pedir pareja:", len(resueltos), np.mean(resueltos))
    anota("T48", "Q1 BTC, ajuste: veces que se resolvio (con pareja al azar)", p["n"], len(con_pareja), True)
    anota("T48", "Q1 BTC, ajuste: parte que aguanta", p["media"], float(np.mean(con_pareja)))


# ---------------------------------------------------------------- velas publicas y T52
def publicas(s: str) -> pd.DataFrame:
    trozos = []
    for f in sorted(glob.glob(f"/datos/externo/binance-vision/klines/{s}USDT-1m-*.zip")):
        with zipfile.ZipFile(f) as z:
            b = z.read(z.namelist()[0])
        trozos.append(pd.read_csv(io.BytesIO(b), header=None, skiprows=0 if b[:1].isdigit() else 1, usecols=[0, 1, 4, 8], names=["t", "o", "c", "n"]))
    d = pd.concat(trozos)
    ms = np.where(d.t > 1e14, d.t // 1000, d.t)
    d.index = ((ms - CERO.value // 10**6) // 60000).astype(int)
    return d[~d.index.duplicated(keep="last")].reindex(range((pd.Timestamp("2026-12-16", tz="UTC") - CERO).days * 1440))


def dispara(z: np.ndarray, e: np.ndarray) -> list[tuple[int, int]]:
    out, espera, libre = [], False, 0
    for x, t in zip(z, e, strict=True):
        if not np.isfinite(x):
            continue
        if espera and abs(x) < 2 and t >= libre:
            espera = False
        if not espera and abs(x) >= 4:
            out.append((int(t), 1 if x > 0 else -1))
            espera, libre = True, t + 240
    return out


def sigma_mensual(c: pd.Series) -> np.ndarray:
    """La M1 de TDIS: como la HAR de arriba, con los 7 y 30 dias completos, reajuste al cambiar el mes y nada antes de 365 filas."""
    c5 = np.log(c.to_numpy()[4::5])
    r = np.concatenate([[np.nan], c5[1:] - c5[:-1]]).reshape(-1, 288)
    y = np.log((r**2).sum(1))
    s = pd.Series(np.append(np.where(np.isfinite(y), y, np.nan), np.nan))
    X = np.column_stack([np.ones(len(s)), s.shift(1), s.shift(1).rolling(7).mean(), s.shift(1).rolling(30).mean()])
    out, b, mes = np.full(len(s), np.nan), None, None
    fecha = pd.date_range(CERO, periods=len(s), freq="D")
    for d in range(len(s)):
        if not np.isfinite(X[d]).all():
            continue
        if mes != (fecha[d].year, fecha[d].month):
            k = np.isfinite(X[:d]).all(1) & np.isfinite(s.to_numpy()[:d])
            if k.sum() < 365:
                continue
            b, mes = np.linalg.lstsq(X[:d][k], s.to_numpy()[:d][k], rcond=None)[0], (fecha[d].year, fecha[d].month)
        out[d] = np.exp(0.5 * X[d] @ b)
    return out


def t52() -> None:
    pub = tabla("nuevo", "tdisc/tablas/T52_frecuencia.tsv")
    a, z = ((x - CERO).total_seconds() // 60 for x in (F24, J25))
    suma = n = 0
    for s in TRES:
        g = con.sql(f"""SELECT date_diff('hour', TIMESTAMPTZ '2020-01-01 00:00:00+00', ts) AS h, cubo, sum(n) AS n, sum(CASE lado WHEN 'compra' THEN usd ELSE -usd END) AS neto
            FROM read_parquet('{CINTA}/histograma/bolsa=binance/mercado=perpetuo/simbolo={s}/*/*.parquet', hive_partitioning=0)
            WHERE tipo = 'ejecucion' AND lado IS NOT NULL GROUP BY 1, 2""").df()
        num, neto = (g.pivot(index="h", columns="cubo", values=k).reindex(range(int(g.h.min()), int(g.h.max()) + 1)).fillna(0) for k in ("n", "neto"))
        previo = num.rolling(168).sum().shift(1)
        cola = previo.iloc[:, ::-1].cumsum(axis=1).iloc[:, ::-1].div(previo.sum(axis=1), axis=0)
        corte = (cola <= 0.001).to_numpy()
        flujo = pd.Series(np.where(corte.any(1), (neto.to_numpy() * (np.cumsum(corte, 1) > 0)).sum(1), neto.to_numpy().sum(1)), num.index)
        flujo[previo.isna().any(axis=1)] = np.nan
        mal = pd.Series(np.isin((CERO + pd.to_timedelta(num.index, unit="h")).strftime("%Y-%m"), sorted(sin_mes(s, "perpetuo", "binance"))), num.index)
        flujo[mal | (mal.astype(int).rolling(168, min_periods=1).sum().shift(1) > 0)] = np.nan
        w = dispara((flujo / flujo.shift(1).rolling(720, min_periods=360).std()).to_numpy(), (num.index.to_numpy() + 1) * 60)
        for tramo, lo, hi in (("ajuste", 0, a), ("seleccion", a, z)):
            anota("T52", f"avisos de ballena, {s}, {tramo}", una(pub, clase="ballena", tramo=tramo, moneda=s)["avisos"], sum(lo <= e < hi for e, _ in w), True)
        k = publicas(s)
        sg = sigma_mensual(k.c)
        for e, lado in w:
            if e + 1440 <= a:
                y = lado * (k.c[e + 1435:e + 1440].ffill().iloc[-1] / k.o[e] - 1) / sg[e // 1440]
                if np.isfinite(y):
                    suma, n = suma + y, n + 1
        oi = velas(s, "binance", "perpetuo", "CASE WHEN cobertura = 1 AND oi_base > 0 THEN oi_base END AS oi")["oi"].to_numpy()[4::5]
        d = pd.Series(np.r_[np.full(12, np.nan), np.log(oi[12:] / oi[:-12])])
        w = dispara((d / d.shift(1).rolling(8640, min_periods=4320).std()).to_numpy(), 5 * (np.arange(len(d)) + 1))
        for tramo, lo, hi in (("ajuste", 0, a), ("seleccion", a, z)):
            anota("T52", f"saltos de OI, {s}, {tramo}", una(pub, clase="salto_oi", tramo=tramo, moneda=s)["avisos"], sum(lo <= e < hi for e, _ in w), True)
    p = una(tabla("nuevo", "tdisc/tablas/T52_valor.tsv"), clase="ballena", tramo="ajuste")
    anota("T52", "ballena, ajuste: retorno a 24 h desde el lado del aviso (sigmas)", p["DIR"], suma / n)


# ---------------------------------------------------------------- TCTX con el OI de la cinta
def tctx() -> None:
    oi = {}
    for s in ("BTC", "SOL"):
        q = con.sql(f"""SELECT date_diff('minute', TIMESTAMPTZ '2020-01-01 00:00:00+00', ts) + 1 AS cierra, oi_base AS oi
            FROM read_parquet('{CINTA}/velas_1m/bolsa=binance/mercado=perpetuo/simbolo={s}/*/*.parquet') WHERE oi_base > 0""").df()
        oi[s] = q.set_index("cierra").oi  # lo que ya se sabia al cerrar ese minuto
    k = {s: publicas(s) for s in ("BTC", "SOL")}
    z = {}
    for s, x in k.items():
        lc = np.log(x.c.where(x.n > 0))
        var = (lc.diff()**2).rolling(1440, min_periods=1152).mean()
        z[s] = ((lc - lc.shift(60)) / np.sqrt(60 * var)).iloc[59::60]  # al cierre de cada hora
        z[s].index = z[s].index + 1
    i = z["SOL"].index.to_numpy()
    da = oi["SOL"].reindex(i).to_numpy() / oi["SOL"].reindex(i - 60).to_numpy() - 1
    sube = (z["SOL"] >= 1).to_numpy() & np.isfinite(da)
    juntas, solas = sube & (z["BTC"] >= 1).to_numpy(), sube & (z["BTC"].abs() < 0.5).to_numpy()
    pub = una(tabla("con", "tctxc/resultados/q56_5_sol.tsv"), activo="SOL", medida="oi_cae")
    anota("TCTX", "T56-Q5 SOL: subidas juntas con OI", pub["subidas_juntas"], int(juntas.sum()), True)
    anota("TCTX", "T56-Q5 SOL: subidas solas con OI", pub["subidas_solas"], int(solas.sum()), True)
    dec = i < (J25 - CERO).total_seconds() / 60
    ok = np.isfinite(da) & dec
    anota("TCTX", "T56-Q5 SOL: parte de todas las horas en que cae el OI", pub["todas_las_horas"], float((da[ok] < 0).mean()))
    h = np.arange((pd.Timestamp("2026-12-16", tz="UTC") - CERO).days * 24)
    y = (oi["BTC"].reindex((h + 1) * 60).to_numpy() / oi["BTC"].reindex(h * 60).to_numpy() - 1) * 100
    y[np.abs(y) > 50] = np.nan
    d = pd.DataFrame({"y": y, "h": h % 24, "t": CERO + pd.to_timedelta(h, unit="h")})
    perfil = d[d.t.dt.year == 2023]
    p = d[(d.t >= F24) & (d.t < J25)].dropna()
    e0, e1 = (p.y - perfil.y.mean())**2, (p.y - p.h.map(perfil.groupby("h").y.mean()))**2
    pub = una(tabla("con", "tctxc/resultados/b_familia.tsv"), celda="B1|BTC|cambio_oi_pct|hora")
    anota("TCTX", "B1 BTC, OI por hora, seleccion: error que quita el perfil", pub["est_se"], float((e0 - e1).sum() / e0.sum()))


def main() -> None:
    quiere = sys.argv[1:] or ["tbal", "t48", "t52", "tctx"]
    if "tbal" in quiere:
        D1 = d1()
        puntos_spot()
        compras_en_minimos(D1)
    for n, f in (("t48", zona_cargada), ("t52", t52), ("tctx", tctx)):
        if n in quiere:
            f()
    if not sys.argv[1:]:
        with open(AQUI / "CUENTA2.tsv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["estudio", "cifra", "programa_del_estudio", "segunda_cuenta", "coincide"])
            w.writerows(FILAS)


if __name__ == "__main__":
    main()

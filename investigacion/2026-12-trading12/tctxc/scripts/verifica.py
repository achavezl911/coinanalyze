"""R0: replica de las cifras principales con otro codigo y otra fuente. No importa ninguna pieza del estudio.

Precio, volumen y flujo salen de las velas hechas con la cinta publica (derivados/v2); la rejilla del estudio usa las velas publicadas por
Binance. El calendario de la Fed esta escrito a mano. Escribe resultados/v_replica.tsv, v_fuentes.tsv y v_dias.tsv.
"""
import csv
import datetime as dt
import glob
import os
import sys
import zipfile
from zoneinfo import ZoneInfo

import duckdb
import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(AQUI, "resultados")
SALIDA = os.environ.get("TCTX_SALIDA", RES)
REJILLA = os.environ.get("TCTX_DATOS", "/datos/investigacion/trading12/tctx")
INSUMOS = os.environ.get("TCTX_INSUMOS", "/home/impl/insumos/trading12")
NY, UTC = ZoneInfo("America/New_York"), dt.UTC
INI = pd.Timestamp("2020-01-01", tz="UTC")
CORTE1, CORTE2 = pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2025-07-01", tz="UTC")
FED = """2020-01-29 2020-04-29 2020-06-10 2020-07-29 2020-09-16 2020-11-05 2020-12-16 2021-01-27 2021-03-17 2021-04-28 2021-06-16 2021-07-28
2021-09-22 2021-11-03 2021-12-15 2022-01-26 2022-03-16 2022-05-04 2022-06-15 2022-07-27 2022-09-21 2022-11-02 2022-12-14 2023-02-01 2023-03-22
2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13 2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07
2024-12-18 2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-09-17 2025-10-29 2025-12-10 2026-01-28 2026-03-18 2026-04-29 2026-06-17
2026-07-29 2026-09-16 2026-10-28 2026-12-09"""


def trae(s, mercado="perpetuo"):
    con = duckdb.connect()
    con.execute("SET memory_limit='4GB'; SET threads=4; SET TimeZone='UTC'")
    d = con.sql(f"""SELECT epoch_ms(ts) // 60000 - {INI.value // 60_000_000_000} AS i, cierre, maximo, minimo, volumen_usd AS vol, compra_usd AS com, oi_base AS oi
        FROM read_parquet('/datos/derivados/v2/velas_1m/bolsa=binance/mercado={mercado}/simbolo={s}/*/*.parquet')
        WHERE cobertura = 1 ORDER BY 1""").df()
    return d.set_index("i").reindex(range(0, int(d.i.max()) + 1))


def minuto(t):
    return int((t - INI).total_seconds() // 60)


def calendario():
    ev = {}
    with open(f"{INSUMOS}/calendario/bls-2020-2027.tsv", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            ev.setdefault(r["event_key"].split("-")[1].upper(), []).append(pd.Timestamp(r["event_at_utc"]))
    ev["FOMC"] = [pd.Timestamp(f"{d} 14:00", tz=NY).tz_convert("UTC") for d in FED.split()]
    vto = []
    for m in pd.date_range("2020-01-01", "2026-12-01", freq="MS"):
        d = m + pd.offsets.MonthEnd(0)
        while d.weekday() != 4:
            d -= pd.Timedelta(days=1)
        vto.append(pd.Timestamp(d.date(), tz="UTC") + pd.Timedelta(hours=8))
    ev["VTO"] = vto
    return ev


def controles(t, ev_todos, a, b, semanas=8):
    """Mismo dia de la semana y reloj de Nueva York, sin ningun evento de la lista en [t + a, t + b)."""
    loc = t.tz_convert(NY)
    out = []
    for k in range(-semanas, semanas + 1):
        d = loc.date() + dt.timedelta(days=7 * k)
        x = pd.Timestamp(dt.datetime(d.year, d.month, d.day, loc.hour, loc.minute), tz=NY).tz_convert("UTC")
        if k and not ((ev_todos >= x + pd.Timedelta(minutes=a)) & (ev_todos < x + pd.Timedelta(minutes=b))).any() and minuto(x) + a >= 0:
            out.append(minuto(x))
    return out


def solo(t, ev_todos, a, b):
    """Este evento es el unico de la lista en la ventana."""
    return ((ev_todos >= t + pd.Timedelta(minutes=a)) & (ev_todos < t + pd.Timedelta(minutes=b))).sum() <= (1 if a <= 0 < b else 0)


def tramo(t):
    """1 ajuste, 2 seleccion, 0 fuera, con un dia de purga en los cambios."""
    dia = pd.Timedelta(days=1)
    if t < CORTE1 - dia:
        return 1
    return 2 if CORTE1 + dia <= t < CORTE2 - dia else 0


class Serie:
    def __init__(self, d):
        self.c, self.h, self.l = (d[k].to_numpy(float) for k in ("cierre", "maximo", "minimo"))
        self.r = np.r_[np.nan, np.diff(np.log(self.c))]

    def px(self, i):
        """Ultimo cierre conocido al empezar el minuto i (como mucho 5 minutos viejo)."""
        for k in range(1, 6):
            if 0 <= i - k < self.c.size and np.isfinite(self.c[i - k]):
                return self.c[i - k]
        return np.nan

    def rv(self, a, b):
        x = self.r[a:b]
        q = np.isfinite(x)
        return np.sqrt(np.mean(x[q]**2) * (b - a)) if a >= 0 and b <= self.r.size and q.mean() >= 0.95 else np.nan


def lee(n):
    with open(f"{RES}/{n}.tsv", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


FILAS = []


def anota(que, publicado, lo, hi, replica, n_pub, n_rep, dentro=False, cota=None):
    """dentro = el metodo no es identico (otro emparejado): se exige caer en el IC publicado.

    cota = (min, max) posibles de la replica segun lo que hubieran sido los eventos que faltan en la cinta."""
    publicado, lo, hi = float(publicado), float(lo), float(hi)
    if cota is not None:
        lo, hi = cota
        vale = lo - 1e-5 * max(1, abs(lo)) <= publicado <= hi + 1e-5 * max(1, abs(hi))  # lo publicado lleva 6 cifras
    elif np.isfinite(lo) and np.isfinite(hi) and hi > lo:
        vale = lo <= replica <= hi if dentro else abs(replica - publicado) <= (hi - lo) / 8
    else:
        vale = abs(replica - publicado) <= 0.02 * max(abs(publicado), 1e-9)
    FILAS.append([que, n_pub, publicado, lo, hi, n_rep, float(replica), "coincide" if vale else "NO COINCIDE"])
    print(*FILAS[-1], sep=" | ", flush=True)


def cota_mediana(x):
    """Mediana de lo que hay, y entre que valores quedaria si los que faltan fueran los menores o los mayores."""
    x = np.asarray(x, float)
    v, k = x[np.isfinite(x)], int((~np.isfinite(x)).sum())
    return np.median(v), (np.median(np.r_[v, [-1e9] * k]), np.median(np.r_[v, [1e9] * k])) if k else None


def dias_raros(datos):
    """Dias en que la cinta y las velas publicadas no suman el mismo volumen (mas del 2 %), en los dos mercados."""
    filas = []
    for s, d in datos.items():
        with np.load(f"{REJILLA}/m1_{s}.npz") as z:
            velas = {"perpetuo": z["pv"][:len(d)].astype(float)}
        sp = trae(s, "spot")["vol"].to_numpy(float)
        sp = sp[:sp.size // 5 * 5].reshape(-1, 5).sum(1)  # NaN si falta algun minuto
        v = np.full(sp.size, np.nan)
        for ruta in sorted(glob.glob(f"/datos/externo/binance-vision/spot-klines/{s}USDT-5m-*.zip")):
            with zipfile.ZipFile(ruta) as z, z.open(z.namelist()[0]) as f:
                k = pd.read_csv(f, header=None, usecols=[0, 7], dtype=str)
            k = k[k[0].str.isdigit()].astype(float)
            i = ((np.where(k[0] > 1e14, k[0] // 1000, k[0]) - INI.value / 1e6) // 300000).astype(int)
            q = (i >= 0) & (i < v.size)
            v[i[q]] = k[7].to_numpy()[q]
        velas["spot"] = v
        for mercado, x, y, largo in (("perpetuo", velas["perpetuo"], d["vol"].to_numpy(float), 1440), ("spot", velas["spot"], sp, 288)):
            q = np.isfinite(x) & np.isfinite(y)
            dia = np.arange(x.size) // largo
            a, b, n = np.bincount(dia[q], x[q], dia[-1] + 1), np.bincount(dia[q], y[q], dia[-1] + 1), np.bincount(dia[q], minlength=dia[-1] + 1)
            r = b / np.where(a > 0, a, np.nan)
            raros = np.flatnonzero(np.abs(r - 1) > 0.02)
            filas.append([s, mercado, "todos los dias comparados", int((n > 0).sum()), float(np.nanmedian(r))])
            filas += [[s, mercado, str((INI + pd.Timedelta(days=int(k))).date()), int(n[k]), float(r[k])] for k in raros]
    with open(f"{SALIDA}/v_dias.tsv", "w", encoding="utf-8") as f:
        f.write("activo\tmercado\tdia\tdias_minutos_o_bloques_de_5min\tvolumen_cinta_entre_velas\n")
        for r in filas:
            f.write("\t".join(f"{x:.4g}" if isinstance(x, float) else str(x) for x in r) + "\n")
            print(*r, flush=True)


def fuentes(datos):
    """La rejilla del estudio contra la cinta, minuto a minuto; y las barras de segundo sumadas a minuto contra la rejilla."""
    filas = []
    for s, d in datos.items():
        with np.load(f"{REJILLA}/m1_{s}.npz") as z:
            g = {k: z[k][:len(d)] for k in ("c", "h", "l", "pv", "pc")}
        for k, col in (("c", "cierre"), ("h", "maximo"), ("l", "minimo"), ("pv", "vol"), ("pc", "com")):
            x, y = g[k].astype(float), d[col].to_numpy(float)
            q = np.isfinite(x) & np.isfinite(y)
            rel = np.abs(x[q] / np.where(y[q] == 0, np.nan, y[q]) - 1)
            filas.append([s, f"1 min {col}", int(q.sum()), int((np.isfinite(x) & ~np.isfinite(y)).sum()), int((~np.isfinite(x) & np.isfinite(y)).sum()),
                          float(np.nanmean(rel > 1e-4)), float(np.nanquantile(rel, 0.9999))])
        for ruta in sorted(glob.glob(f"{REJILLA}/s1_futuros_{s}_*.npz")):
            mm = ruta[-11:-4]
            a = minuto(pd.Timestamp(mm + "-01", tz="UTC"))
            with np.load(ruta) as z:
                p, v = z["p"], z["v"]
            n = p.size // 60
            if a + n > len(d):
                continue
            v1 = v.astype(float).reshape(n, 60).sum(1)
            j = np.maximum.accumulate(np.where(np.isfinite(p), np.arange(p.size), -1))[59::60]
            c1 = np.where(j >= np.arange(n) * 60, p[np.maximum(j, 0)], np.nan).astype(float)
            for nom, x, y in (("volumen", v1, d["vol"].to_numpy(float)[a:a + n]), ("cierre", c1, d["cierre"].to_numpy(float)[a:a + n])):
                q = np.isfinite(x) & np.isfinite(y) & (y > 0)
                rel = np.abs(x[q] / y[q] - 1)
                filas.append([s, f"1 s de {mm} {nom}", int(q.sum()), int((np.isfinite(x) & ~np.isfinite(y)).sum()),
                              int((~np.isfinite(x) & np.isfinite(y)).sum()), float((rel > 1e-4).mean()), float(np.quantile(rel, 0.9999))])
    with open(f"{SALIDA}/v_fuentes.tsv", "w", encoding="utf-8") as f:
        f.write("activo\tserie\tminutos_comunes\tsolo_en_el_estudio\tsolo_en_la_cinta\tparte_que_difiere_mas_de_1e-4\tdiferencia_relativa_p99.99\n")
        for r in filas:
            f.write("\t".join(f"{x:.3g}" if isinstance(x, float) else str(x) for x in r) + "\n")
    print("fuentes", len(filas), "peor parte que difiere", max(r[5] for r in filas), flush=True)


def eventos(b, ev, todos):
    pub = {r["celda"]: r for r in lee("a1_volatilidad")}
    for tipo in ("CPI", "NFP", "FOMC"):
        for fin in (15, 60):
            d = {1: [], 2: []}
            for t in ev[tipo]:
                i = minuto(t)
                if not tramo(t) or not solo(t, todos, 0, fin):
                    continue
                y = [b.rv(x, x + fin) for x in controles(t, todos, 0, fin)]
                y = [q for q in y if np.isfinite(q)]
                x = b.rv(i, i + fin)
                if len(y) >= 4 and np.isfinite(x):
                    d[tramo(t)].append(np.log(x) - np.mean(np.log(y)))
            p = pub[f"{tipo}|BTC|0..{fin}"]
            anota(f"A1 {tipo} BTC 0-{fin} min, ajuste", p["est_aj"], p["lo_aj"], p["hi_aj"], np.mean(d[1]), p["n_aj"], len(d[1]))
            anota(f"A1 {tipo} BTC 0-{fin} min, seleccion", p["est_se"], p["lo_se"], p["hi_se"], np.mean(d[2]), p["n_se"], len(d[2]))
    mov = {(r["tipo"], r["minutos"]): r for r in lee("a_movimiento") if r["activo"] == "BTC"}
    for tipo in ("CPI", "NFP", "FOMC"):
        e, c, sube = [], [], []
        for t in ev[tipo]:
            i = minuto(t)
            if tramo(t) and solo(t, todos, 0, 60):
                e.append(abs(np.log(b.px(i + 60) / b.px(i))) * 1e4)
                sube.append(np.sign(b.px(i + 60) - b.px(i)))
                c += [abs(np.log(b.px(x + 60) / b.px(x))) * 1e4 for x in controles(t, todos, 0, 60)]
        r = mov[tipo, "60"]
        med, cota = cota_mediana(e)
        sube = np.array(sube)
        n, k = len(sube), int(np.isnan(sube).sum())
        anota(f"Movimiento mediano a 60 min, {tipo} BTC (pb)", r["evento_mediana_pb"], "nan", "nan", med, r["n"], n - k, cota=cota)
        anota(f"Lo mismo en las fechas de control, {tipo} (pb)", r["control_mediana_pb"], "nan", "nan", np.nanmedian(c), "", len(c))
        anota(f"Fraccion que sube a 60 min, {tipo} BTC", r["fraccion_sube"], "nan", "nan", (sube > 0).sum() / (n - k), r["n"], n - k,
              cota=((sube > 0).sum() / n, ((sube > 0).sum() + k) / n))


def stop_cpi(b, ev, todos):
    r2 = b.r**2
    tocan = {0: [], 1: []}
    for t0 in ev["CPI"]:
        if not solo(t0, todos, -60, 1440):
            continue
        grupo = [(minuto(t0), 1)] + [(x, 0) for x in controles(t0, todos, -60, 1440)]
        for t, es in grupo:
            if not tramo(INI + pd.Timedelta(minutes=t)) or t - 1440 - 10080 < 0:
                continue
            for horas in (24, 18, 12, 6):
                a = t - 60 * horas
                x = r2[a - 10080:a]
                if np.isfinite(x).mean() < 0.8:
                    continue
                sig, p0 = np.sqrt(np.nanmean(x) * 1440), b.px(a)
                sube = np.flatnonzero(np.log(b.h[a:t + 1440] / p0) >= sig)
                baja = np.flatnonzero(np.log(b.l[a:t + 1440] / p0) <= -sig)
                sube, baja = (int(q[0]) if q.size else 10**9 for q in (sube, baja))
                if min(sube, baja) < t - 60 - a:
                    continue  # cerrada antes de decidir
                for stop, meta in ((baja, sube), (sube, baja)):  # largo y corto
                    tocan[es].append(stop <= meta and stop < 10**9 and a + stop < t + 60)
    r = next(q for q in lee("q54_2_aguantar") if q["activo"] == "BTC" and q["tramo"] == "ambas" and q["medida"].startswith("stop_entre"))
    anota("T54-Q2 stop tocado en +-60 min de CPI, menos control", r["dif"], r["lo"], r["hi"], np.mean(tocan[1]) - np.mean(tocan[0]), r["posiciones_cpi"], len(tocan[1]))
    n = int(r["posiciones_cpi"])
    anota("T54-Q2 stop tocado en CPI", r["cpi_valor"], "nan", "nan", np.mean(tocan[1]), n, len(tocan[1]),
          cota=(sum(tocan[1]) / n, (sum(tocan[1]) + n - len(tocan[1])) / n))


def rupturas(b, ev, todos):
    cuenta = {0: [0, []], 1: [0, []]}
    for tipo in ("CPI", "NFP", "FOMC"):
        for t0 in ev[tipo]:
            if not solo(t0, todos, 0, 300):
                continue
            for t, es in [(minuto(t0), 1)] + [(x, 0) for x in controles(t0, todos, 0, 300)]:
                if not tramo(INI + pd.Timedelta(minutes=t)):
                    continue
                cuenta[es][0] += 1
                h, w = b.h[max(t - 1440, 0):t], b.l[max(t - 1440, 0):t]
                if h.size < 1440 or np.isfinite(h).mean() < 0.95:
                    continue
                hi, lo = np.nanmax(h), np.nanmin(w)
                for j in range(t, t + 60):
                    if b.c[j] > hi or b.c[j] < lo:
                        fin = b.px(j + 241)
                        cuenta[es][1].append(fin < hi if b.c[j] > hi else fin > lo)
                        break
    r = next(q for q in lee("q54_5_trampas") if q["activo"] == "BTC")
    e, c = cuenta[1], cuenta[0]
    anota("T54-Q5 trampas en evento menos control", r["dif"], r["lo"], r["hi"], np.mean(e[1]) - np.mean(c[1]), r["rupturas_evento"], len(e[1]))
    anota("T54-Q5 frecuencia de ruptura en evento", r["frecuencia_ruptura_evento"], "nan", "nan", len(e[1]) / e[0], r["eventos"], e[0])
    anota("T54-Q5 frecuencia de ruptura en control", r["frecuencia_ruptura_control"], "nan", "nan", len(c[1]) / c[0], r["horas_control"], c[0])


def cinco(b):
    """Rendimientos de 5 min: ultimo cierre conocido de cada cubo."""
    n = b.c.size // 5 * 5
    p = pd.DataFrame(b.c[:n].reshape(-1, 5)).ffill(axis=1)[4].to_numpy()
    return np.r_[np.nan, np.diff(np.log(p))]


def correlacion(b, e):
    x, y = cinco(b), cinco(e)
    d = pd.DataFrame({"x": x, "y": y, "dia": np.arange(x.size) // 288}).dropna()
    g = d.groupby("dia")
    z = np.arctanh(g.apply(lambda q: q.x.corr(q.y) if len(q) >= 270 else np.nan, include_groups=False)).reindex(range(x.size // 288)).to_numpy()
    dif, lab = [], []
    for k in range(90, z.size - 7, 7):
        fut, cerca = z[k:k + 7], z[k - 30:k]
        if np.isfinite(fut).sum() >= 6 and np.isfinite(cerca).sum() >= 25:
            m = np.nanmean(fut)
            dif.append(abs(m - np.nanmean(cerca)) - abs(m - np.nanmean(z[:k])))
            lab.append(tramo(INI + pd.Timedelta(days=k)))
    dif, lab = np.array(dif), np.array(lab)
    r = next(q for q in lee("c1_familia") if q["celda"] == "C1|BTC-ETH")
    anota("C1 BTC-ETH, ajuste", r["est_aj"], r["lo_aj"], r["hi_aj"], dif[lab == 1].mean(), r["n_aj"], int((lab == 1).sum()))
    anota("C1 BTC-ETH, seleccion", r["est_se"], r["lo_se"], r["hi_se"], dif[lab == 2].mean(), r["n_se"], int((lab == 2).sum()))


def completa(b, e):
    """T56-Q1: tras 3 sigmas de BTC en 15 min, ¿ETH recorre lo que le falta en 60 min? Y lo mismo al reves."""
    n = b.c.size
    r2 = pd.Series(b.r**2)
    var = r2.rolling(1440, min_periods=1152).mean().to_numpy()  # var[i - 1] = hasta el minuto i - 1 incluido
    vare = pd.Series(e.r**2).rolling(1440, min_periods=1152).mean().to_numpy()
    lb, le = np.log(b.c), np.log(e.c)
    x5, y5 = cinco(b), cinco(e)
    q = np.isfinite(x5) & np.isfinite(y5)
    p = pd.DataFrame({"x": np.where(q, x5, np.nan), "y": np.where(q, y5, np.nan)})
    ro = p.rolling(2016, min_periods=1613)
    beta = (ro.cov().xs("y", level=1)["x"] / ro.var()["x"]).to_numpy()
    ult, si, no, ya, tot = -10**9, [], [], 0, 0
    lab = []
    for i in range(1441 + 15, n - 60):
        r = lb[i - 1] - lb[i - 16]
        if not (abs(r) >= 3 * np.sqrt(15 * var[i - 1])) or i - ult < 60:
            continue
        ult = i
        k = i // 5 - 1
        if i <= 86400 or k < 0:
            continue
        s = np.sign(r)
        hueco = s * (beta[k] * r - (le[i - 1] - le[i - 16]))
        tr = tramo(INI + pd.Timedelta(minutes=i))
        if not np.isfinite(hueco) or not tr:
            continue
        tot += 1
        if hueco <= 0:
            ya += 1
            continue
        arriba, abajo = np.log(e.h[i:i + 60]), np.log(e.l[i:i + 60])
        if np.isfinite(arriba).sum() < 54:
            continue
        sube, baja = np.nanmax(arriba) - le[i - 1] >= hueco, le[i - 1] - np.nanmin(abajo) >= hueco
        si.append(sube if s > 0 else baja)
        no.append(baja if s > 0 else sube)
        lab.append(tr)
    assert vare.size == n
    r = next(q for q in lee("q56_1_completa") if q["activo"] == "ETH" and q["sesion"] == "todas")
    anota("T56-Q1 ETH ya lo habia hecho", r["ya_lo_hizo"], "nan", "nan", ya / tot, r["avisos"], tot)
    anota("T56-Q1 ETH completa en 60 min", r["completa_60min"], "nan", "nan", np.mean(si), r["con_hueco"], len(si))
    anota("T56-Q1 ETH recorre lo mismo al reves", r["espejo"], "nan", "nan", np.mean(no), r["con_hueco"], len(no))


def por_hora(d, col):
    x = d[col].to_numpy(float)
    n = x.size // 60
    x = x[:n * 60].reshape(n, 60)
    q = np.isfinite(x)
    with np.errstate(invalid="ignore"):
        return np.where(q.mean(1) >= 0.95, np.nansum(x, 1) * 60 / np.maximum(q.sum(1), 1), np.nan)


def rafaga(db, b, e):
    v = pd.Series(por_hora(db, "vol"))
    n = len(v)
    es, vale = np.zeros(n, bool), np.zeros(n, bool)
    for h in range(720, n):
        p = v.iloc[h - 720:h:24].dropna()
        if len(p) >= 24 and np.isfinite(v[h]):
            vale[h], es[h] = True, v[h] >= p.quantile(0.9)
    x, y = b.r[:n * 60].reshape(n, 60), e.r[:n * 60].reshape(n, 60)
    q = np.isfinite(x) & np.isfinite(y)
    xx, yy = np.where(q, x, np.nan), np.where(q, y, np.nan)
    with np.errstate(all="ignore"):
        ax, ay = xx - np.nanmean(xx, 1, keepdims=True), yy - np.nanmean(yy, 1, keepdims=True)
        co = np.nansum(ax * ay, 1) / np.sqrt(np.nansum(ax**2, 1) * np.nansum(ay**2, 1))
        z, rv = np.arctanh(np.clip(co, -0.9999, 0.9999)), np.log(np.nansum(x**2, 1))
    bien = vale & (q.sum(1) >= 55) & np.isfinite(z) & np.isfinite(rv)
    lim = [minuto(CORTE1) // 60, minuto(CORTE2) // 60]
    calmas = np.flatnonzero(bien & ~es)
    d = {1: [], 2: []}
    for h in np.flatnonzero(bien & es):
        if h >= lim[1]:
            continue
        c = calmas[np.searchsorted(calmas, h - 720):np.searchsorted(calmas, h + 721)]
        j = c[np.argmin(np.abs(rv[c] - rv[h]))] if c.size else -1
        if j >= 0 and abs(rv[j] - rv[h]) <= np.log(1.2):
            d[1 if h < lim[0] else 2].append(z[h] - z[j])
    r = next(q for q in lee("q56_familia") if q["celda"] == "T56-Q4|BTC-ETH")
    anota("T56-Q4 correlacion en rafaga menos pareja, ajuste", r["est_aj"], r["lo_aj"], r["hi_aj"], np.mean(d[1]), r["n_aj"], len(d[1]), True)
    anota("T56-Q4 correlacion en rafaga menos pareja, seleccion", r["est_se"], r["lo_se"], r["hi_se"], np.mean(d[2]), r["n_se"], len(d[2]), True)


def sube_junta(b, s):
    """T56-Q5 con el OI de las metricas publicas leido aparte; emparejado con reemplazo."""
    trozos = []
    for ruta in sorted(glob.glob("/datos/externo/binance-vision/metrics/SOLUSDT-metrics-*.zip")):
        with zipfile.ZipFile(ruta) as z, z.open(z.namelist()[0]) as f:
            t = pd.read_csv(f)
        trozos.append(t[["create_time", "sum_open_interest"]] if "create_time" in t else pd.read_csv(ruta, header=None, usecols=[0, 2],
                                                                                                 names=["create_time", "sum_open_interest"]))
    t = pd.concat(trozos)
    i = ((pd.to_datetime(t.create_time, utc=True) - INI).dt.total_seconds() // 60).astype(int)
    v = pd.to_numeric(t.sum_open_interest, errors="coerce")
    oi = pd.Series(v.to_numpy(), index=i.to_numpy())
    oi = oi[(oi > 0) & (oi.index % 60 == 0)]
    oi = oi[~oi.index.duplicated(keep="last")]
    n = min(b.c.size, s.c.size) // 60
    zs = {}
    for k, x in (("b", b), ("s", s)):
        lc = np.log(x.c)
        i = np.arange(25, n) * 60
        var = pd.Series(x.r**2).rolling(1440, min_periods=1152).mean().to_numpy()
        zs[k] = pd.Series((lc[i - 1] - lc[i - 61]) / np.sqrt(60 * var[i - 1]), index=i)
    d = pd.DataFrame(zs)
    d["cae"] = (oi.reindex(d.index).to_numpy() / oi.reindex(d.index - 60).to_numpy() - 1)
    d = d.dropna()
    d["t"] = [1 if i < minuto(CORTE1) else 2 if i < minuto(CORTE2) else 0 for i in d.index]
    r = next(q for q in lee("q56_familia") if q["celda"] == "T56-Q5|SOL")
    for k, nom in ((1, "aj"), (2, "se")):
        q = d[d.t == k]
        juntas, solas = q[(q.s >= 1) & (q.b >= 1)], q[(q.s >= 1) & (q.b.abs() < 0.5)]
        dif = []
        for zz, cae in zip(solas.s, solas.cae, strict=True):  # al reves que el estudio: cada subida sola busca su junta
            j = (juntas.s - zz).abs()
            if j.min() <= 0.25:
                dif.append((juntas.cae[j.idxmin()] < 0) * 1.0 - (cae < 0))
        anota(f"T56-Q5 OI de SOL cae, juntas menos solas, {'ajuste' if k == 1 else 'seleccion'}", r[f"est_{nom}"], r[f"lo_{nom}"], r[f"hi_{nom}"],
              np.mean(dif), r[f"n_{nom}"], len(dif), True)


def perfil(db):
    v = pd.Series(por_hora(db, "vol"))
    y = np.log(v / v.rolling(720, min_periods=576).mean().shift(1))
    t = INI + pd.to_timedelta(np.arange(len(v)), unit="h")
    d = pd.DataFrame({"y": y.to_numpy(), "h": t.hour, "a": t.year}).replace([np.inf, -np.inf], np.nan).dropna()
    num = den = 0.0
    for a in (2021, 2022, 2023):
        p, q = d[d.a == a - 1], d[d.a == a]
        e0, e1 = (q.y - p.y.mean())**2, (q.y - q.h.map(p.groupby("h").y.mean()))**2
        num, den = num + (e0 - e1).sum(), den + e0.sum()
    r = next(q for q in lee("b_familia") if q["celda"] == "B1|BTC|volumen|hora")
    anota("B1 volumen de BTC por hora, ajuste", r["est_aj"], r["lo_aj"], r["hi_aj"], num / den, r["n_aj"], int((d.a.between(2021, 2023)).sum() / 24))


def velas_finales():
    """BTC por minuto desde 2026-11-13, donde acaba la cinta: velas publicas leidas aqui otra vez."""
    trozos = []
    for ruta in sorted(glob.glob("/datos/externo/binance-vision/klines/BTCUSDT-1m-2026-1[12]*.zip")):
        with zipfile.ZipFile(ruta) as z, z.open(z.namelist()[0]) as f:
            t = pd.read_csv(f, header=None, usecols=[0, 4], dtype=str)
        t = t[t[0].str.isdigit()].astype(float)
        trozos.append(t)
    t = pd.concat(trozos)
    ms = np.where(t[0] > 1e14, t[0] // 1000, t[0])
    return pd.Series(t[4].to_numpy(), index=((ms - INI.value / 1e6) // 60000).astype(int)).groupby(level=0).last()


def externo(b):
    fin = velas_finales()
    c = np.full(max(b.c.size, int(fin.index.max()) + 1), np.nan)
    c[:b.c.size] = b.c
    nuevos = fin[fin.index >= b.c.size]
    c[nuevos.index] = nuevos.to_numpy()
    d = pd.read_csv(f"{INSUMOS}/external_macro_observation.psv", sep="|", header=None, usecols=[0, 1, 2], names=["s", "dia", "v"])
    p = d.pivot(index="dia", columns="s", values="v")

    def btc(dia, hora):
        t = minuto(pd.Timestamp(f"{dia} {hora}:00", tz=NY))
        return np.log(c[t - 1]) if t <= c.size else np.nan

    def cambios(serie, hora):
        q = p[serie].dropna()
        b0 = np.array([btc(k, hora) for k in q.index])
        return pd.DataFrame({"x": np.diff(np.log(q)), "y": np.diff(b0)}, index=q.index[1:])

    nq, us = cambios("nasdaq", 16), cambios("usd_broad", 12)
    j = nq.rename(columns={"x": "xn", "y": "yn"}).join(us.rename(columns={"x": "xu", "y": "yu"}), how="inner").dropna()
    pub = {r["prueba"][:3]: r for r in lee("c4_externo")}
    dos = (j.xn < 0) & (j.xu < 0)
    for k, valor in (("C4a", j.xn.corr(j.yn)), ("C4b", j.xu.corr(j.yu)), ("C4c", (j.yn[dos].mean() - j.yn[~dos].mean()) * 1e4)):
        anota(f"{k} dolar y Nasdaq, mismo dia", pub[k]["est"], pub[k]["lo"], pub[k]["hi"], valor, pub[k]["n"], len(j))


def main():
    np.seterr(invalid="ignore", divide="ignore")
    ev = calendario()
    with open(f"{RES}/eventos.tsv", encoding="utf-8") as f:
        suyo = {r["utc"] for r in csv.DictReader(f, delimiter="\t") if r["tipo"] == "FOMC" and r["utc"] < "2026-12-16"}
    mio = {f"{t:%Y-%m-%dT%H:%MZ}" for t in ev["FOMC"]}
    print("Fed: solo en el estudio", sorted(suyo - mio), "solo en la lista a mano", sorted(mio - suyo), len(mio))
    assert suyo == mio
    todos = pd.DatetimeIndex(sorted(t for v in ev.values() for t in v))
    datos = {s: trae(s) for s in ("BTC", "ETH", "SOL")}
    fuentes(datos)
    dias_raros(datos)
    b, e, s = (Serie(datos[k]) for k in ("BTC", "ETH", "SOL"))
    eventos(b, ev, todos)
    stop_cpi(b, ev, todos)
    rupturas(b, ev, todos)
    correlacion(b, e)
    completa(b, e)
    rafaga(datos["BTC"], b, e)
    sube_junta(b, s)
    perfil(datos["BTC"])
    externo(b)
    with open(f"{SALIDA}/v_replica.tsv", "w", encoding="utf-8") as f:
        f.write("cifra\tn_publicado\tpublicado\tlo_o_cota\thi_o_cota\tn_replica\treplica\tlectura\n")
        for r in FILAS:
            f.write("\t".join("NA" if isinstance(x, float) and not np.isfinite(x) else f"{x:.6g}" if isinstance(x, float) else str(x) for x in r) + "\n")
    malas = [r[0] for r in FILAS if r[-1] != "coincide"]
    print(len(FILAS), "cifras;", len(malas), "no coinciden:", malas)
    return 0


if __name__ == "__main__":
    sys.exit(main())

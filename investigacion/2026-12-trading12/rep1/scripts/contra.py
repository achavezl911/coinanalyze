"""Cinco cifras contadas otra vez SIN nada del estudio: ni sus modulos, ni su base, ni sus sumas. SQL sobre la cinta y las velas publicadas,
minimos cuadrados de statsmodels y la definicion escrita en ../tfluc/preregistro. Escribe tablas/CONTRA.tsv y falla si alguna se separa.

Tolerancia, escrita antes: 0,05 puntos de porcentaje, o el 0,1 % en las que no son porcentajes; los n, exactos.
"""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm

CINTA = "/datos/derivados/v2/velas_1m"
VELAS = Path("/datos/externo/binance-vision/klines")
AQUI = Path(__file__).resolve().parents[1]
UTC = "UTC"


def velas_publicadas(s: str, hasta: str) -> pd.Series:
    """Cierre de 1 minuto del perpetuo, por instante de apertura, solo de ficheros anteriores a `hasta` (AAAA-MM)."""
    partes = []
    for f in sorted(VELAS.glob(f"{s}USDT-1m-*.zip")):
        if f.name.split("-1m-")[1][:7] >= hasta:
            continue
        with zipfile.ZipFile(f) as z:
            t = z.read(z.namelist()[0]).decode()
        x = pd.read_csv(io.StringIO(t), header=None, usecols=[0, 4], names=["t", "c"], skiprows=int(t[0].isalpha()))
        partes.append(x)
    d = pd.concat(partes)
    u = np.where(d["t"] > 1e14, d["t"] // 1000, d["t"])
    return pd.Series(d["c"].to_numpy(float), index=pd.to_datetime(u, unit="ms", utc=True)).sort_index()


def minutos(con, s: str) -> pd.DataFrame:
    """Un renglon por minuto de 2023: precio medio, empuje de futuros y de contado (nulo si falta uno de los tres mercados)."""
    con.register("fut", velas_publicadas(s, "2024-01").rename("pf").rename_axis("ts").reset_index())
    return con.execute(f"""
        with reloj as (select unnest(generate_series(timestamptz '2022-12-01 00:00+00', timestamptz '2023-12-31 23:59+00', interval 1 minute)) ts),
        m as (select ts, cierre, compra_usd - venta_usd d, bolsa, mercado from read_parquet('{CINTA}/*/*/simbolo={s}/*/*.parquet', hive_partitioning = 1)
              where cobertura = 1 and ts >= timestamptz '2022-12-01 00:00+00' and ts < timestamptz '2024-01-01 00:00+00'),
        g as (select ts, sum(d) filter (mercado = 'perpetuo') / 1e6 f, count(d) filter (mercado = 'perpetuo') nf,
                     sum(d) filter (mercado = 'spot') / 1e6 c, count(d) filter (mercado = 'spot') nc,
                     max(cierre) filter (mercado = 'spot' and bolsa = 'binance') pc from m group by ts),
        j as (select r.ts, ln(fut.pf) lf, ln(g.pc) lc, if(nf = 3, f, null) f, if(nc = 3, c, null) c
              from reloj r left join g using (ts) left join fut on fut.ts = r.ts),
        k as (select ts, f, c, (last_value(lf ignore nulls) over w + last_value(lc ignore nulls) over w) / 2 p
              from j window w as (order by ts rows between 5 preceding and current row))
        select ts, f, c, p, p - lag(p) over (order by ts) r from k order by ts""").df()


def velas(con, m: pd.DataFrame, minutos_vela: int) -> pd.DataFrame:
    """Velas con el 95 % de sus minutos; el cambio va de cierre a cierre."""
    con.register("m", m)
    d = con.execute(f"""
        with v as (select time_bucket(interval {minutos_vela} minute, ts, timestamptz '2020-01-01 00:00+00') t, sum(f) f, sum(c) c, arg_max(coalesce(p, 'nan'::double), ts) p,
                          count(*) filter (f is not null and c is not null and r is not null) n from m group by 1)
        select *, p - lag(p) over (order by t) r from v order by t""").df()
    d = d[(d["n"] >= 0.95 * minutos_vela) & (d["t"] >= pd.Timestamp("2023-01-01", tz=UTC))]
    return d[np.isfinite(d["r"])]


def r2(y, *x) -> float:
    return sm.OLS(y, sm.add_constant(np.column_stack(x))).fit().rsquared


def parte_de_futuros(d: pd.DataFrame) -> float:
    mes = d["t"].dt.tz_convert(UTC).dt.strftime("%Y-%m")
    y, f, c = (((d[k] - d.groupby(mes)[k].transform("mean")) / d.groupby(mes)[k].transform("std")).to_numpy() for k in ("r", "f", "c"))
    solo_f, solo_c, juntos = r2(y, f), r2(y, c), r2(y, f, c)
    return 100 * (solo_f + juntos - solo_c) / 2 / juntos


def sigma_dia(c: pd.Series) -> pd.Series:
    """Prevision HAR de la volatilidad de cada dia: ln de la varianza de 5 min contra ayer, 7 y 30 dias; se reajusta el primer dia util de cada mes."""
    c = c.reindex(pd.date_range(pd.Timestamp("2020-01-01", tz=c.index.tz), c.index.max(), freq="1min"))
    r = np.log(c[c.index.minute % 5 == 4]).diff()
    dia = (r ** 2).groupby(r.index.floor("D")).agg(["sum", "count"])
    lv = np.log(dia["sum"].where((dia["count"] == 288) & (dia["sum"] > 0)))
    lv.loc[lv.index.max() + pd.Timedelta(days=1)] = np.nan
    x = pd.DataFrame({k: lv.shift(1).rolling(n).mean() for k, n in (("d", 1), ("w", 7), ("m", 30))})
    out, modelo, de = {}, None, None
    for t in x.index[x.notna().all(axis=1)]:
        if de != (t.year, t.month):
            q = (x.index < t) & x.notna().all(axis=1) & lv.notna()
            if q.sum() < 365:
                continue
            modelo, de = sm.OLS(lv[q], sm.add_constant(x[q])).fit().params, (t.year, t.month)
        out[t] = float(np.exp((modelo["const"] + x.loc[t] @ modelo[["d", "w", "m"]]) / 2))
    return pd.Series(out)


def proporciones(con) -> dict[str, tuple[int, float]]:
    """T50-Q3 en el ajuste: horas de 2020-09 a 2023 con OI a la baja, segun suba o este quieta y sea domingo u horario de EE. UU."""
    todo = []
    for s in ("BTC", "ETH", "SOL"):
        c = velas_publicadas(s, "2024-01")
        oi = con.execute(f"select ts + interval 1 minute t, oi_base from read_parquet('{CINTA}/bolsa=binance/mercado=perpetuo/simbolo={s}/*/*.parquet')"
                         " where cobertura = 1 and oi_base > 0 and ts < timestamptz '2024-01-01 00:00+00' order by ts").df()
        oi = pd.Series(oi["oi_base"].to_numpy(), index=pd.DatetimeIndex(oi["t"]).tz_convert(UTC))  # t = cuando se sabe
        if s == "BTC":
            oi = oi[(oi.index < pd.Timestamp("2021-05-22 05:20", tz=UTC)) | (oi.index > pd.Timestamp("2021-05-22 05:40", tz=UTC))]
        h = pd.date_range("2020-09-01", "2023-12-31 23:00", freq="1h", tz=UTC)
        un = pd.Timedelta(minutes=1)
        r = np.log(c.reindex(h + 59 * un).to_numpy() / c.reindex(h - un).to_numpy()) / (sigma_dia(c).reindex(h.floor("D")).to_numpy() * np.sqrt(1 / 24))
        d = np.log(oi.reindex(h + 60 * un).to_numpy() / oi.reindex(h).to_numpy())
        ny = h.tz_convert("America/New_York")
        eeuu = (h.dayofweek < 5) & (ny.hour * 60 + ny.minute >= 570) & (ny.hour < 16)
        todo.append(pd.DataFrame({"r": r, "baja": d < 0, "vale": np.isfinite(r) & np.isfinite(d), "ses": np.select([h.dayofweek == 6, eeuu], ["domingo", "eeuu"], "")}))
    d = pd.concat(todo)
    d = d[d["vale"]]
    out = {}
    for k, q in (("sube", d["r"] >= 1), ("quieta", d["r"].abs() < 1)):
        for ses in ("domingo", "eeuu"):
            x = d[q & (d["ses"] == ses)]
            out[f"{k}-{ses}"] = (len(x), 100 * x["baja"].mean())
    return out


def horas_con_dato(m: pd.DataFrame, sigma: pd.Series, cinco: pd.DataFrame) -> int:
    """E5: horas en punto de 2023 con 54 de los 60 minutos, volatilidad prevista y el 80 % de las velas de 5 min de los 7 dias anteriores."""
    ok = m.set_index("ts")[["f", "c", "r"]].notna().all(axis=1)
    ok.index = ok.index.tz_convert(UTC)
    n60 = ok.astype(int).rolling(60).sum()
    v = pd.Series(1, index=pd.DatetimeIndex(cinco["t"]).tz_convert(UTC))
    v = v.reindex(pd.date_range("2022-12-01", "2023-12-31 23:55", freq="5min", tz=UTC), fill_value=0).rolling(2016).sum()
    h = pd.date_range("2023-01-01 01:00", "2023-12-31 23:00", freq="1h", tz=UTC)
    a = n60.reindex(h - pd.Timedelta(minutes=1)).to_numpy() >= 54
    b = v.reindex(h - pd.Timedelta(minutes=5)).to_numpy() >= 0.8 * 2016
    return int((a & b & np.isfinite(sigma.reindex(h.floor("D")).to_numpy())).sum())


def todas_las_velas(con, m: pd.DataFrame, k: int) -> pd.DataFrame:
    """Como `velas` pero tambien diciembre de 2022, que hace falta para los 7 dias anteriores al 1 de enero."""
    con.register("m", m)
    d = con.execute(f"""select time_bucket(interval {k} minute, ts, timestamptz '2020-01-01 00:00+00') t, count(*) filter (f is not null and c is not null and r is not null) n
                        from m group by 1 order by 1""").df()
    return d[d["n"] >= 0.95 * k]


def main() -> int:
    tablas = Path(sys.argv[1])
    con = duckdb.connect()
    con.execute("SET memory_limit='4GB'; SET threads=4; SET TimeZone='UTC'")
    pub = pd.concat([pd.read_csv(tablas / f"{t}.tsv", sep="\t") for t in ("E1", "E4", "E5", "T50Q")])
    pub = pub[pub["tramo"] == "ajuste"]
    filas = []

    def junta(que, mio, suyo, tol):
        filas.append({"cifra": que, "recuento_aparte": mio, "estudio": suyo, "diferencia": mio - suyo, "tolerancia": tol, "pasa": int(abs(mio - suyo) <= tol)})

    for s in ("ETH", "BTC"):
        m = minutos(con, s)
        v = velas(con, m, 60)
        x = pub[(pub["familia"] == "E1") & (pub["celda"] == f"{s} 1h precio=medio")].iloc[0]
        junta(f"E1 {s} 1 h ajuste, parte de futuros (%)", parte_de_futuros(v), x["valor"], 0.05)
        junta(f"E1 {s} 1 h ajuste, n", len(v), x["n"], 0)
        if s == "BTC":
            v = velas(con, m, 5)
            b = sm.OLS(v["r"].to_numpy(), sm.add_constant(v[["f", "c"]].to_numpy())).fit().params
            x = pub[pub["familia"].eq("E4") & pub["celda"].eq("BTC 5m")].iloc[0]
            junta("E4 BTC ajuste, ln(impacto contado / futuros)", float(np.log(b[2] / b[1])), x["efecto"], abs(x["efecto"]) * 1e-3)
            junta("E4 BTC ajuste, n", len(v), x["n"], 0)
        else:
            x = pub[pub["familia"].eq("E5") & pub["celda"].eq("ETH")].iloc[0]
            junta("E5 ETH ajuste, horas con dato", horas_con_dato(m, sigma_dia(velas_publicadas(s, "2024-01")), todas_las_velas(con, m, 5)), x["n"], 0)
    nota = pub.loc[pub["hipotesis"].str.startswith("Q3"), "nota"].iloc[0]
    q3 = proporciones(con)
    suma = 0.0
    for k, (n, p) in q3.items():
        t = nota.split(f"{k}: ")[1].split(";")[0]  # «48 % (n 1032)»
        junta(f"T50-Q3 ajuste, {k}, n", n, int(t.split("n ")[1].rstrip(")")), 0)
        suma += p * (1 if k in ("sube-domingo", "quieta-eeuu") else -1)
    junta("T50-Q3 ajuste, efecto (puntos)", suma, float(pub.loc[pub["hipotesis"].str.startswith("Q3"), "efecto"].iloc[0]), 0.05)
    d = pd.DataFrame(filas)
    d.to_csv(AQUI / "tablas/CONTRA.tsv", sep="\t", index=False, float_format="%.6g")
    print(d.to_string())
    return 0 if d["pasa"].all() else 1


if __name__ == "__main__":
    sys.exit(main())

"""Rejilla de 1 minuto por activo (2020-01-01..2026-12-15 UTC) a partir de fuentes publicas y captura propia.

Salida: <DATOS>/m1_<activo>.npz. Todo indice i es el minuto [T0 + i, T0 + i + 1): su cierre se conoce en i + 1.
Dato ausente = NaN, nunca 0. Un minuto sin operaciones de Binance perpetuo no tiene precio (NaN) aunque el fichero
publico repita el cierre anterior.
"""
import glob
import gzip
import io
import os
import sys
import zipfile

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.csv as pc
from lib import DATOS, SIMBOLOS, T0_MS, N

BV = "/datos/externo/binance-vision/"
V2 = "/datos/derivados/v2/velas_1m"
CORTE = "/datos/corte-produccion-20261215/"
FLUJO = "/datos/externo/libro-produccion/copia-dato/flujo-minuto/"
LIQ = "/datos/externo/libro-produccion/liq-evento/"
COLS_K = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "count",
          "taker_buy_volume", "taker_buy_quote_volume", "ignore"]


def lee_zip(ruta, cols, tipos):
    with zipfile.ZipFile(ruta) as z, z.open(z.namelist()[0]) as f:
        cuerpo = f.read()
    cab = cuerpo[:40].decode().split(",")[0]
    salto = 0 if cab.replace(".", "").isdigit() else 1
    return pc.read_csv(io.BytesIO(cuerpo), read_options=pc.ReadOptions(column_names=cols, skip_rows=salto),
                       convert_options=pc.ConvertOptions(column_types=tipos))


def perp(s):
    arr = {k: np.full(N, np.nan, np.float64) for k in ("o", "h", "l", "c")}
    arr |= {k: np.full(N, np.nan, np.float32) for k in ("pv", "pc")}
    tipos = {c: pa.float64() for c in COLS_K} | {"open_time": pa.int64()}
    for ruta in sorted(glob.glob(f"{BV}klines/{s}USDT-1m-*.zip")):
        t = lee_zip(ruta, COLS_K, tipos)
        ms = t["open_time"].to_numpy()
        ms = np.where(ms > 10**14, ms // 1000, ms)
        i = (ms - T0_MS) // 60000
        bien = (i >= 0) & (i < N) & (t["count"].to_numpy() > 0)
        i = i[bien]
        for k, col in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"), ("pv", "quote_volume"),
                       ("pc", "taker_buy_quote_volume")):
            arr[k][i] = t[col].to_numpy()[bien]
    return arr


def cinta(con, s):
    """Volumen y compra agresora por mercado en USD: Binance spot (sv, sc) y suma de las tres bolsas desde 2023."""
    out = {}

    def trae(bolsa, mercado):
        ruta = f"{V2}/bolsa={bolsa}/mercado={mercado}/simbolo={s}/*/*.parquet"
        r = con.sql(f"""SELECT (epoch_ms(ts) - {T0_MS}) // 60000 AS i, volumen_usd AS v, compra_usd AS c,
                            cierre AS p FROM read_parquet('{ruta}') WHERE cobertura = 1""").to_arrow_table()
        i = r["i"].to_numpy()
        bien = (i >= 0) & (i < N)
        dev = []
        for k in ("v", "c", "p"):
            a = np.full(N, np.nan, np.float64 if k == "p" else np.float32)
            a[i[bien]] = r[k].to_numpy(zero_copy_only=False)[bien]
            dev.append(a)
        return dev

    out["sv"], out["sc"], out["sp"] = trae("binance", "spot")
    for mercado, pre in (("perpetuo", "p3"), ("spot", "s3")):
        sv = sc = None
        for bolsa in ("binance", "bybit", "okx"):
            v, c, _ = trae(bolsa, mercado)
            sv, sc = (v, c) if sv is None else (sv + v, sc + c)  # NaN si falta una bolsa: no se suma a medias
        corte = (1672531200000 - T0_MS) // 60000  # 2023-01-01
        sv[:corte] = np.nan
        sc[:corte] = np.nan
        out[pre + "v"], out[pre + "c"] = sv, sc
    return out


def cols(n):
    """Esquema explicito: el fichero del 2026-11-17 esta vacio (hueco) y adivinar columnas falla."""
    return "{" + ", ".join(f"'column{k}': '{'TIMESTAMPTZ' if k == 0 else 'VARCHAR'}'" for k in range(n)) + "}"


def spot_propio(con, s, out):
    """Del 2026-11-13 en adelante la cinta publica no llega: Binance spot sale de la captura propia por minuto."""
    r = con.sql(f"""SELECT (epoch_ms(column0) - {T0_MS}) // 60000 AS i, column3::DOUBLE AS c, column4::DOUBLE AS v
        FROM read_csv('{FLUJO}*.psv.gz', delim='|', header=false, auto_detect=false, columns={cols(10)})
        WHERE column1 = 'binance_spot' AND column2 = '{s}'""").to_arrow_table()
    i = r["i"].to_numpy()
    c, v = r["c"].to_numpy(), r["v"].to_numpy()
    ini = (1794528000000 - T0_MS) // 60000  # 2026-11-13
    bien = (i >= ini) & (i < N)
    out["sv"][i[bien]] = (c + v)[bien]
    out["sc"][i[bien]] = c[bien]


def oi(s):
    """OI en contratos (base) cada 5 min. La marca de la fuente se toma como inicio del cubo: se conoce 5 min despues.
    oi[i] = valor cuya marca es el minuto i (NaN en los demas); quien lo use en vivo suma 5 min."""
    a = np.full(N, np.nan, np.float64)
    cols = ["create_time", "symbol", "oi", "oiv", "a", "b", "c", "d"]
    for ruta in sorted(glob.glob(f"{BV}metrics/{s}USDT-metrics-*.zip")):
        t = lee_zip(ruta, cols, {"create_time": pa.timestamp("s"), "oi": pa.float64(), "symbol": pa.string()}
                    | {c: pa.string() for c in ("oiv", "a", "b", "c", "d")})
        ms = t["create_time"].to_numpy().astype("datetime64[ms]").astype(np.int64)
        i = (ms - T0_MS) // 60000
        v = t["oi"].to_numpy(zero_copy_only=False)
        bien = (i >= 0) & (i < N) & (i % 5 == 0) & (v > 0)
        a[i[bien]] = v[bien]
    b = np.full(N, np.nan, np.float64)
    t = pc.read_csv(f"/datos/externo/oficiales/bybit_oi_5min_{s}USDT.csv")
    i = (t["ts_ms"].to_numpy() - T0_MS) // 60000
    v = t["open_interest"].to_numpy().astype(float)
    bien = (i >= 0) & (i < N) & (i % 5 == 0) & (v > 0)
    b[i[bien]] = v[bien]
    return a, b


def liquidaciones(con, s):
    """Tres fuentes que no se mezclan: publica del dia 1 (Binance+Bybit), agregada de 5 min y propia por evento."""
    out = {}
    for lado in ("largos", "cortos"):
        tot = None
        for bolsa in ("binance", "bybit"):
            r = con.sql(f"""SELECT (epoch_ms(ts) - {T0_MS}) // 60000 AS i, liq_{lado}_usd AS v FROM
                read_parquet('{V2}/bolsa={bolsa}/mercado=perpetuo/simbolo={s}/*/*.parquet')
                WHERE cobertura_liq = 1 AND liq_{lado}_usd IS NOT NULL""").to_arrow_table()
            a = np.full(N, np.nan, np.float32)
            i = r["i"].to_numpy()
            bien = (i >= 0) & (i < N)
            a[i[bien]] = r["v"].to_numpy(zero_copy_only=False)[bien]
            out[f"liqd1_{bolsa}_{lado}"] = a
            tot = a if tot is None else tot + a
    r = con.sql(f"""SELECT (epoch_ms(ts::TIMESTAMPTZ) - {T0_MS}) // 60000 AS i, long_liq::DOUBLE AS l,
        short_liq::DOUBLE AS k FROM read_csv('{CORTE}liquidations.csv.gz', header=true)
        WHERE symbol = '{s}USDT_PERP.A' AND "interval" = '5min'""").to_arrow_table()
    for k, col in (("liq5_largos", "l"), ("liq5_cortos", "k")):
        a = np.full(N, np.nan, np.float32)
        i = r["i"].to_numpy()
        bien = (i >= 0) & (i < N)
        a[i[bien]] = r[col].to_numpy()[bien]
        out[k] = a
    for lado, k in (("long", "liqe_largos"), ("short", "liqe_cortos")):
        a = np.zeros(N, np.float32)
        r = con.sql(f"""SELECT (epoch_ms(column0) - {T0_MS}) // 60000 AS i, sum(column4::DOUBLE) AS v
            FROM read_csv('{LIQ}*.psv.gz', delim='|', header=false, auto_detect=false, columns={cols(9)},
            null_padding=true) WHERE column1 = '{s}USDT_PERP.A' AND column3 = '{lado}' GROUP BY 1""").to_arrow_table()
        i = r["i"].to_numpy()
        bien = (i >= 0) & (i < N)
        a[i[bien]] = r["v"].to_numpy()[bien]
        ini = (1794196800000 - T0_MS) // 60000  # 2026-11-09T04:00Z
        a[:ini] = np.nan
        for x, y in HUECOS_PROPIOS:  # un minuto sin eventos es 0 solo si la captura estaba viva
            a[x:y] = np.nan
        out[k] = a
    return out


def _i(iso):
    return int((np.datetime64(iso, "m") - np.datetime64("2020-01-01T00:00", "m")).astype(int))


HUECOS_PROPIOS = [(_i("2026-11-16T15:30"), _i("2026-11-18T02:06")), (_i("2026-12-05T00:00"), _i("2026-12-06T00:00")),
                  (_i("2026-12-19T19:02"), _i("2026-12-19T22:02"))]


def main():
    os.makedirs(DATOS, exist_ok=True)
    pa.set_cpu_count(2)
    pa.set_io_thread_count(2)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='4GB'; SET threads=5; SET temp_directory='{DATOS}/duck'; SET TimeZone='UTC'")
    for s in SIMBOLOS:
        a = perp(s)
        print(s, "velas", flush=True)
        a |= cinta(con, s)
        spot_propio(con, s, a)
        print(s, "cinta", flush=True)
        a["oi"], a["oi_by"] = oi(s)
        print(s, "oi", flush=True)
        a |= liquidaciones(con, s)
        np.savez(f"{DATOS}/m1_{s}.npz", **a)
        for k, v in a.items():
            bien = np.flatnonzero(np.isfinite(v))
            print(s, k, bien.size, np.datetime64("2020-01-01T00:00", "m") + bien[0] if bien.size else "-",
                  np.datetime64("2020-01-01T00:00", "m") + bien[-1] if bien.size else "-", flush=True)


if __name__ == "__main__":
    with gzip.open(glob.glob(LIQ + "*.psv.gz")[0]):  # falla pronto si no hay permiso
        pass
    sys.exit(main())

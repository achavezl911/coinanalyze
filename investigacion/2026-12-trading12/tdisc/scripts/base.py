"""Base de 1 minuto de TDIS (T51, T52, T53 y T57): una matriz por serie y moneda, indice = minutos desde 2020-01-01T00:00Z.

Los lectores de velas y de derivados v2 son los de `tdiv/scripts/base.py` (T47), recortados a lo que hace falta aqui; se anade el
cierre de contado, el flujo de grandes por hora, los pagos de funding de cada bolsa y las liquidaciones propias por minuto.

Fuentes (solo lectura):
- Perpetuo de Binance: velas publicas de 1 min hasta 2026-12-15.
- Contado de Binance y las tres bolsas: derivados v2, hasta 2026-11-12.
- OI en MONEDAS: Binance y Bybit, derivados v2; Binance, ademas, los ficheros diarios de metricas hasta 12-15.
- Funding: Binance (derivados v2 y ficheros mensuales publicos), Bybit (historia oficial, hasta 2026-12-16). OKX: no hay ni un pago.
- Liquidaciones propias por evento, 2026-11-09..12-21.
Un dato ausente es NaN, nunca 0. El OI del minuto i es el que ya se conocia al CIERRE de ese minuto.
"""
from __future__ import annotations

import io
import json
import os
import sys
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

VISION = Path("/datos/externo/binance-vision")
OFICIALES = Path("/datos/externo/oficiales")
PROPIO = Path("/datos/externo/libro-produccion")
V2 = Path("/datos/derivados/v2")
SALIDA = Path(os.environ.get("TDISC_SALIDA", "/datos/investigacion/trading12/tdisc"))
ACTIVOS = ["BTC", "ETH", "SOL"]
ORIGEN = pd.Timestamp("2020-01-01", tz="UTC")
ORIGEN_MS = ORIGEN.value // 1_000_000
FIN = pd.Timestamp(os.environ.get("TDISC_FIN", "2026-12-16"), tz="UTC")
N = int((FIN - ORIGEN).total_seconds() // 60)
SERIES = ["o", "h", "l", "c", "v", "dperp", "cspot", "vspot", "dspot", "vperp3", "dperp3", "vspot3", "dspot3", "oi", "oi_bybit"]


def conexion():
    (SALIDA / "tmp").mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='4GB'; SET threads=6; SET temp_directory='{SALIDA}/tmp'; SET TimeZone='UTC'")
    return con


def _csv(ruta: Path) -> pd.DataFrame:
    with zipfile.ZipFile(ruta) as z:
        crudo = z.read(z.namelist()[0])
    return pd.read_csv(io.BytesIO(crudo), header=0 if crudo[:1].isalpha() else None)


def _velas_perpetuo(s: str) -> dict[str, np.ndarray]:
    out = {k: np.full(N, np.nan) for k in ["o", "h", "l", "c", "v", "dperp"]}
    for f in sorted((VISION / "klines").glob(f"{s}USDT-1m-*.zip")):
        d = _csv(f).to_numpy(dtype=float)
        t = np.where(d[:, 0] > 1e14, d[:, 0] / 1000, d[:, 0])
        i = ((t - ORIGEN_MS) // 60_000).astype(int)
        ok = (i >= 0) & (i < N)
        i, d = i[ok], d[ok]
        for k, col in zip(["o", "h", "l", "c", "v"], [1, 2, 3, 4, 5], strict=True):
            out[k][i] = d[:, col]
        out["dperp"][i] = 2 * d[:, 9] - d[:, 5]
    return out


def _lee_v2(con, s: str, bolsa: str, mercado: str, cols: str) -> pd.DataFrame:
    ruta = V2 / "velas_1m" / f"bolsa={bolsa}" / f"mercado={mercado}" / f"simbolo={s}" / "*" / "*.parquet"
    return con.execute(f"select (epoch_ms(ts) - {ORIGEN_MS}) // 60000 as i, {cols} from read_parquet('{ruta}') where cobertura = 1").df()


def _pon(df: pd.DataFrame, col: str) -> np.ndarray:
    a = np.full(N, np.nan)
    a[df["i"].to_numpy(dtype=int)] = df[col].to_numpy(dtype=float)
    return a


def sin_ceros(x: np.ndarray) -> np.ndarray:
    """OI: un 0 publicado es una averia de la fuente, no que no haya posiciones."""
    return np.where(x > 0, x, np.nan)


def construye(con, s: str) -> tuple[dict, pd.DataFrame]:
    b = _velas_perpetuo(s)
    delta = "compra_base - venta_base as d, volumen_base as v"
    spot = _lee_v2(con, s, "binance", "spot", delta + ", cierre")
    b["cspot"], b["vspot"], b["dspot"] = _pon(spot, "cierre"), _pon(spot, "v"), _pon(spot, "d")
    for mercado, nombre in [("perpetuo", "perp3"), ("spot", "spot3")]:  # solo los minutos con las tres bolsas
        partes = [_lee_v2(con, s, x, mercado, delta) for x in ["binance", "bybit", "okx"]]
        b["d" + nombre] = sum(_pon(p, "d") for p in partes)
        b["v" + nombre] = sum(_pon(p, "v") for p in partes)
    oi = _lee_v2(con, s, "binance", "perpetuo", "oi_base, funding_tasa, epoch_ms(funding_ts) as pago")
    b["oi"] = _pon(oi, "oi_base")
    fin_v2 = int(oi["i"].max()) + 1
    for f in sorted((VISION / "metrics").glob(f"{s}USDT-metrics-2026-1[12]-*.zip")):
        d = _csv(f)
        t = pd.DatetimeIndex(pd.to_datetime(d["create_time"], utc=True)).as_unit("ms").asi8
        i = (t - ORIGEN_MS) // 60_000 + 4  # inicio del cubo de 5 min: se conoce al cierre, como en v2
        ok = (i >= fin_v2) & (i < N)
        b["oi"][i[ok]] = d["sum_open_interest"].to_numpy(dtype=float)[ok]
    b["oi_bybit"] = _pon(_lee_v2(con, s, "bybit", "perpetuo", "oi_base"), "oi_base")
    b["oi"], b["oi_bybit"] = sin_ceros(b["oi"]), sin_ceros(b["oi_bybit"])
    # pagos de funding: minuto del pago (redondeado) y tasa del periodo, por bolsa
    pagos = []
    p = oi.dropna(subset=["funding_tasa"])
    vistos = {}
    for t, r in zip(p["pago"].to_numpy(dtype=float), p["funding_tasa"].to_numpy(dtype=float), strict=True):
        vistos[int((t - ORIGEN_MS + 30_000) // 60_000)] = r
    for f in sorted((VISION / "funding").glob(f"{s}USDT-fundingRate-2026-1[12].zip")):
        for fila in _csv(f).to_numpy():
            vistos.setdefault(int((float(fila[0]) - ORIGEN_MS + 30_000) // 60_000), float(fila[-1]))
    pagos += [("binance", i, r) for i, r in sorted(vistos.items())]
    d = pd.read_csv(OFICIALES / f"bybit_funding_{s}USDT.csv").drop_duplicates("ts_ms").sort_values("ts_ms")
    pagos += [("bybit", int((t - ORIGEN_MS + 30_000) // 60_000), float(r)) for t, r in d.to_numpy()]
    return b, pd.DataFrame(pagos, columns=["bolsa", "i", "tasa"])


def grandes_por_hora(con) -> pd.DataFrame:
    """Histograma horario de ejecuciones del perpetuo de Binance: por hora, lado y cubo de tamano, n y USD."""
    ruta = V2 / "histograma" / "bolsa=binance" / "mercado=perpetuo" / "*" / "*" / "*.parquet"
    return con.execute(
        f"select simbolo, (epoch_ms(ts) - {ORIGEN_MS}) // 3600000 as hora, lado, cubo, sum(n)::bigint as n, sum(usd) as usd"
        f" from read_parquet('{ruta}', hive_partitioning = 1) where tipo = 'ejecucion' and lado is not null group by all order by all"
    ).df()


def liquidaciones_propias(con) -> pd.DataFrame:
    """Liquidaciones propias por minuto, moneda, bolsa y lado liquidado (largo o corto)."""
    cols = {"ts": "varchar", "symbol": "varchar", "exchange": "varchar", "side": "varchar", "usd": "double", "precio": "double",
            "qty": "double", "id": "varchar", "medio": "varchar"}
    return con.execute(
        f"select symbol[1:3] as activo, exchange as bolsa, side as lado, (epoch_ms(ts::timestamptz) - {ORIGEN_MS}) // 60000 as i,"
        f" sum(usd) as usd, count(*) as n from read_csv('{PROPIO}/liq-evento/*.psv.gz', delim = '|', header = false,"
        f" auto_detect = false, quote = '', escape = '', columns = {cols}) group by all order by all"
    ).df()


def carga(s: str, series: list[str] | None = None, hasta: int | None = None) -> dict[str, np.ndarray]:
    """Series de una moneda, opcionalmente CORTADAS en el minuto `hasta` (excluido): asi se prueba R1."""
    return {k: np.array(np.load(SALIDA / "base" / f"{s}_{k}.npy", mmap_mode="r")[:hasta]) for k in series or SERIES}


def pagos_de(s: str, bolsa: str) -> pd.DataFrame:
    """Pagos de una bolsa con su intervalo REAL en horas (desde el pago anterior) y la tasa equivalente a 8 h."""
    p = pd.read_parquet(SALIDA / "base" / f"{s}_pagos.parquet")
    p = p[p["bolsa"] == bolsa].sort_values("i").reset_index(drop=True)
    h = p["i"].diff() / 60
    p["horas"] = h.where(h <= 8.01)  # mas de 8 h entre dos pagos es un hueco de la fuente: intervalo sin saber
    p["f8"] = p["tasa"] * 8 / p["horas"]
    return p


def main() -> None:
    (SALIDA / "base").mkdir(parents=True, exist_ok=True)
    con = conexion()
    resumen = {}
    for s in sys.argv[1:] or ACTIVOS:
        b, pagos = construye(con, s)
        pagos.to_parquet(SALIDA / "base" / f"{s}_pagos.parquet")
        resumen[s] = {"pagos": pagos.groupby("bolsa")["i"].agg(["size", "min", "max"]).to_dict("index")}
        for k in SERIES:
            np.save(SALIDA / "base" / f"{s}_{k}.npy", b[k])
            v = np.isfinite(b[k])
            resumen[s][k] = [int(v.sum()), str(ORIGEN + pd.Timedelta(minutes=int(np.argmax(v)))),
                             str(ORIGEN + pd.Timedelta(minutes=int(N - np.argmax(v[::-1]))))]
        print(s, json.dumps(resumen[s], default=int), flush=True)
    grandes_por_hora(con).to_parquet(SALIDA / "base" / "grandes_hora.parquet")
    liquidaciones_propias(con).to_parquet(SALIDA / "base" / "liq_propias.parquet")
    (SALIDA / "base" / "resumen.json").write_text(json.dumps(resumen, indent=1, default=int))
    print("hecho", flush=True)


if __name__ == "__main__":
    main()

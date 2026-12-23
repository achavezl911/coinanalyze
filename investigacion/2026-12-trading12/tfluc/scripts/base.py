"""Base de TFLU en /datos/investigacion/trading12/tfluc/base: una matriz por serie y moneda, indice = minutos desde 2020-01-01Z.

- o,h,l,c: perpetuo USDT de Binance, velas publicas de 1 min (hasta 2026-12-15). sc: cierre del contado de Binance (v2).
- d_* y v_*: flujo neto agresor y volumen en USD por minuto de seis mercados (derivados v2, hasta 2026-11-12).
- propio_{S}.npz: lo mismo de nuestra captura (nueve mercados, 2026-11-09..12-21); solo esa ventana, desde el minuto `ini`.
- oi, oi_bybit: contratos en monedas, conocidos al CIERRE del minuto. fund: tasa en el minuto del pago.
- rcta: cuentas largas entre cortas de Binance (5 min) y rcta_byb: fraccion de cuentas largas de Bybit (1 h), en el minuto en que se saben.
- liq.parquet: liquidaciones una a una, publicas (dia 1 de cada mes) y propias (2026-11-09..12-21).
- prof_BTC.parquet: profundidad publica por bandas del perpetuo BTC (cada ~30 s, desde 2023).
Un dato ausente es NaN; nunca 0.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from comun import (
    ACTIVOS,
    MERCADOS,
    OFICIAL,
    PROPIA,
    PROPIO,
    SALIDA,
    V2,
    VISION,
    N,
    a_minuto,
    conexion,
)
from vara import ORIGEN

O_MS = ORIGEN.value // 1_000_000
BASE = SALIDA / "base"
INI_PROPIA = a_minuto(PROPIA[0])
LIQ_PUBLICAS = os.environ.get("LIQ", "")  # carpeta con las liquidaciones publicas del dia 1 de cada mes (la ruta va en la entrega)
PROPIOS = ["binance_usdm", "bybit_linear", "okx_swap", "bitget_usdt", "deribit_perp", "binance_spot", "bybit_spot", "okx_spot", "coinbase_spot"]


def _psv(ruta: str, n: int) -> str:
    """Lector de los .psv.gz del operador: n columnas de texto; se saltan los dias vacios (gz de 20 bytes)."""
    ruta = Path(ruta)
    ficheros = [str(f) for f in sorted(ruta.parent.glob(ruta.name)) if f.stat().st_size > 60]
    cols = ", ".join(f"'column{i}': 'VARCHAR'" for i in range(n))
    return f"read_csv({ficheros}, delim='|', header=false, auto_detect=false, columns={{{cols}}})"


def _csv(ruta: Path) -> pd.DataFrame | None:
    try:
        with zipfile.ZipFile(ruta) as z:
            crudo = z.read(z.namelist()[0])
    except zipfile.BadZipFile:
        return None  # el proveedor no lo tenia: se guarda en el recuento de ausentes
    return pd.read_csv(io.BytesIO(crudo), header=0 if crudo[:1].isalpha() else None)


def _pon(i, x) -> np.ndarray:
    a = np.full(N, np.nan)
    i, x = np.asarray(i, dtype=np.int64), np.asarray(x, dtype=float)
    ok = (i >= 0) & (i < N)
    a[i[ok]] = x[ok]
    return a


def minuto(ts) -> np.ndarray:
    t = pd.DatetimeIndex(pd.to_datetime(ts, utc=True, format="ISO8601")).as_unit("ms").asi8
    return (t - O_MS) // 60_000


def velas(s: str) -> dict:
    out = {k: np.full(N, np.nan) for k in "ohlc"}
    for f in sorted((VISION / "klines").glob(f"{s}USDT-1m-*.zip")):
        d = _csv(f).to_numpy(dtype=float)
        t = np.where(d[:, 0] > 1e14, d[:, 0] / 1000, d[:, 0])
        i = ((t - O_MS) // 60_000).astype(int)
        for k, col in zip("ohlc", range(1, 5), strict=True):
            out[k][i] = d[:, col]
    return out


def flujos(con, s: str) -> dict:
    """Enmienda 1: OI y funding se leen de su propia fila, tenga ese minuto las operaciones que tenga; precio y flujos, solo con cobertura 1."""
    out = {}
    for m in MERCADOS:
        bolsa = {"bin": "binance", "byb": "bybit", "okx": "okx"}[m[:3]]
        merc = {"perp": "perpetuo", "spot": "spot"}[m[4:]]
        ruta = V2 / "velas_1m" / f"bolsa={bolsa}" / f"mercado={merc}" / f"simbolo={s}" / "*" / "*.parquet"
        extra = ", oi_base" if merc == "perpetuo" and bolsa != "okx" else ""
        extra += ", funding_tasa, epoch_ms(funding_ts) pago" if m == "bin_perp" else ""
        todas = con.execute(f"select (epoch_ms(ts) - {O_MS}) // 60000 i, cobertura, cierre, compra_usd - venta_usd d, volumen_usd v{extra}"
                            f" from read_parquet('{ruta}')").df()
        d = todas[todas["cobertura"] == 1]
        out["d_" + m], out["v_" + m] = _pon(d["i"], d["d"]), _pon(d["i"], d["v"])
        if m == "bin_spot":
            out["sc"] = _pon(d["i"], d["cierre"])
        if "oi_base" in todas:
            out["oi" if m == "bin_perp" else "oi_bybit"] = _pon(todas["i"], todas["oi_base"])
        if m == "bin_perp":
            fin_v2 = int(d["i"].max()) + 1
            pagos = {int((t - O_MS + 30_000) // 60_000): r for t, r in todas.dropna(subset=["funding_tasa"])[["pago", "funding_tasa"]].to_numpy()}
    for f in sorted((VISION / "funding").glob(f"{s}USDT-fundingRate-2026-1[12].zip")):
        for fila in _csv(f).to_numpy():
            pagos.setdefault(int((float(fila[0]) - O_MS + 30_000) // 60_000), float(fila[-1]))
    fu = np.zeros(N)
    for i, r in pagos.items():
        if 0 <= i < N:
            fu[i] = r
    fu[: max(min(pagos), 0)] = np.nan
    fu[max(pagos) + 480:] = np.nan
    out["fund"] = fu
    return out | {"_fin_v2": fin_v2}


def limpia_oi(s: str, x: np.ndarray) -> np.ndarray:
    """Un OI <= 0 es un fallo de la fuente, no un dato. El 2021-05-22, tras diez ceros, el de BTC vuelve con cinco lecturas a medias
    (2.772, 4.413... hasta 25.848, entre 26.168 y 28.197): fuera por fecha, sin inventar un umbral."""
    x = np.where(x > 0, x, np.nan)
    if s == "BTC":
        x[a_minuto("2021-05-22 05:19"): a_minuto("2021-05-22 05:40")] = np.nan
    return x


def metricas(s: str, b: dict) -> None:
    """OI de Binance despues de v2 y ratio de cuentas (cubo de 5 min: se sabe al cerrar, 5 min despues de su marca)."""
    fin, r = b.pop("_fin_v2"), np.full(N, np.nan)
    for f in sorted((VISION / "metrics").glob(f"{s}USDT-metrics-*.zip")):
        d = _csv(f)
        if d is None or not len(d):
            continue
        i = minuto(d["create_time"]) + 4
        ok = (i >= 0) & (i < N)
        r[i[ok]] = pd.to_numeric(d["count_long_short_ratio"], errors="coerce").to_numpy(float)[ok]
        ok &= i >= fin
        b["oi"][i[ok]] = d["sum_open_interest"].to_numpy(float)[ok]
    b["oi"], b["oi_bybit"] = limpia_oi(s, b["oi"]), limpia_oi("", b["oi_bybit"])
    b["rcta"] = r
    d = pd.read_csv(OFICIAL / f"bybit_ratio_cuentas_1h_{s}USDT.csv")
    col = next(c for c in d.columns if "buy" in c.lower() or "larg" in c.lower())
    b["rcta_byb"] = _pon((d["ts_ms"].to_numpy(np.int64) - O_MS) // 60_000 + 59, d[col])  # marca = inicio de la hora (supuesto prudente)


def propios(con) -> dict:
    """d_ (compra menos venta) y v_ (suma) por bolsa y minuto, recortadas a la ventana PROPIA. Minuto sin fila = NaN."""
    f = str(PROPIO / "copia-dato/flujo-minuto/flujo-minuto-*.psv.gz")
    d = con.execute(f"select column0::timestamptz t, column1 ve, column2 s, column3::double c, column4::double v"
                    f" from {_psv(f, 10)}").df()
    d["i"] = minuto(d["t"])
    out = {s: {"ini": INI_PROPIA} for s in ACTIVOS}
    for (s, ve), g in d.groupby(["s", "ve"]):
        assert ve in PROPIOS, ve
        for k, x in (("d", g["c"] - g["v"]), ("v", g["c"] + g["v"])):
            out[s][f"{k}_{ve}"] = _pon(g["i"], x)[INI_PROPIA:].astype("float32")
    return out


def liquidaciones(con) -> pd.DataFrame:
    """lado = el LIQUIDADO (largo o corto). precio = el de la orden forzada; ejec = donde se ejecuto (solo Binance propia)."""
    assert LIQ_PUBLICAS, "falta LIQ=carpeta de las liquidaciones publicas"
    partes = []
    for f in sorted(Path(LIQ_PUBLICAS).glob("*_liquidations_*.csv.gz")):
        m = re.match(r"(binance|bybit).*_(\w+)USDT\.csv\.gz$", f.name)
        if f.stat().st_size < 60 or not m:
            continue
        d = pd.read_csv(f)
        partes.append(pd.DataFrame({"t": d["timestamp"] / 1000, "s": m[2].split("_")[-1], "bolsa": m[1], "origen": "publica",
                                    "lado": np.where(d["side"] == "sell", 1, -1), "precio": d["price"], "usd": d["price"] * d["amount"], "ejec": np.nan}))
    f = str(PROPIO / "liq-evento/liq-evento-*.psv.gz")
    d = con.execute(f"select epoch_us(column0::timestamptz) / 1000.0 t, left(column1, 3) s, column2 bolsa, 'propia' origen,"
                    f" if(column3 = 'long', 1, -1) lado, column5::double precio, column4::double usd, try_cast(column8 as double) ejec"
                    f" from {_psv(f, 9)}").df()
    partes.append(d)
    d = pd.concat(partes, ignore_index=True)
    d["i"] = ((d["t"] - O_MS) // 60_000).astype(int)
    return d.sort_values(["s", "t"], kind="stable", ignore_index=True)


def profundidad() -> tuple[pd.DataFrame, dict]:
    filas, malos, primera = [], [], {}
    for f in sorted((VISION / "bookdepth").glob("BTCUSDT-bookDepth-*.zip")):
        d = _csv(f)
        if d is None:
            malos.append(f.name[18:28])
            continue
        d["percentage"] = d["percentage"].astype(float)
        for p in d["percentage"].abs().unique():
            primera.setdefault(float(p), f.name[18:28])
        t = pd.to_datetime(d["timestamp"], utc=True)
        x = d.assign(t=(t.astype("datetime64[ms, UTC]").astype("int64") - O_MS) / 1000).pivot_table(index="t", columns="percentage", values="notional")
        x.columns = [("c" if c < 0 else "v") + f"{abs(c):g}".replace(".", "") for c in x.columns]
        filas.append(x.astype("float32"))
    d = pd.concat(filas).sort_index().reset_index()
    return d[~d["t"].duplicated()], {"ausentes": malos, "primera_fecha_por_banda": primera, "filas": len(d)}


def main() -> None:
    BASE.mkdir(parents=True, exist_ok=True)
    con, res = conexion(), {}
    if "propio" in sys.argv[1:] or len(sys.argv) == 1:
        for s, z in propios(con).items():
            np.savez_compressed(BASE / f"propio_{s}.npz", **z)
            res[f"propio_{s}"] = {k: int(np.isfinite(x).sum()) for k, x in z.items() if k.startswith("v_")}
        d = liquidaciones(con)
        d.to_parquet(BASE / "liq.parquet")
        res["liq"] = d.groupby(["origen", "bolsa", "s"]).agg(n=("usd", "size"), usd=("usd", "sum"), dias=("i", lambda i: int((i // 1440).nunique()))).reset_index().to_dict("records")
    if len(sys.argv) == 1 or {"propio", "prof"} & set(sys.argv[1:]):
        p, r = profundidad()
        p.to_parquet(BASE / "prof_BTC.parquet")
        res["prof"] = r
    for s in [x for x in sys.argv[1:] if x in ACTIVOS] or ([] if len(sys.argv) > 1 else ACTIVOS):
        b = velas(s) | flujos(con, s)
        metricas(s, b)
        for k, x in b.items():
            np.save(BASE / f"{s}_{k}.npy", x if k in "ohlcsc" or k.startswith(("oi", "fund")) else x.astype("float32"))
            v = np.isfinite(x)
            res[f"{s}_{k}"] = [int(v.sum()), str(ORIGEN + pd.Timedelta(minutes=int(np.argmax(v)))), str(ORIGEN + pd.Timedelta(minutes=int(N - np.argmax(v[::-1]))))]
        print(s, "hecho", flush=True)
    f = BASE / "resumen.json"
    previo = json.loads(f.read_text()) if f.exists() else {}
    f.write_text(json.dumps(previo | res, indent=1))
    print(json.dumps(res, indent=0)[:9000])


if __name__ == "__main__":
    main()

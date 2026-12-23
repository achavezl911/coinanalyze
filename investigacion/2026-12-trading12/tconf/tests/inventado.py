"""El futuro inventado: dias de 2023-11-24 en adelante movidos 1.085 dias (155 semanas justas, asi el lunes sigue siendo lunes).

  inventado.py crudo DESTINO    los ficheros de origen, para que corra el base.py de verdad (hasta 2027-09-24)
  inventado.py base DESTINO FIN la base ya hecha, por recorte de la del estudio (hasta FIN)

Todo lo real termina el 2026-11-12: desde el 2026-11-13 es inventado, para que la mirada atras de 30 dias tambien tenga dato. Ni un dia real posterior.
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parents[1] / "tfluc/scripts"))
import comun as C  # noqa: E402

DIAS = 1085
CORTE = "2026-11-13"
FIN1 = "2027-09-24"
ESTUDIO = Path(os.environ.get("TCONF_ESTUDIO", "/datos/investigacion/trading12/tconff/estudio/base"))  # la rehecha por ../../tconff
if os.environ.get("TCONF_VISION"):  # binance-vision con los dias de metricas vueltos a publicar en lugar de los malos
    C.VISION = Path(os.environ["TCONF_VISION"])
REJILLAS = Path("/datos/investigacion/trading12/tctx")
MESES = {"2027-03": "2024-03", "2027-06": "2024-09"}  # solo la forma: 31 y 30 dias de segundos
MS = DIAS * 86_400_000


def enlaza(origen: Path, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    if not destino.exists():
        destino.symlink_to(origen)


def segundos(destino: Path) -> None:
    for nuevo, viejo in MESES.items():
        for k in ("futuros", "spot"):
            enlaza(REJILLAS / f"s1_{k}_BTC_{viejo}.npz", destino / f"s1_{k}_BTC_{nuevo}.npz")


def _zip(ruta: Path, texto: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.writestr(ruta.stem + ".csv", texto)


def _lee(ruta: Path) -> pd.DataFrame:
    with zipfile.ZipFile(ruta) as z:
        crudo = z.read(z.namelist()[0])
    return pd.read_csv(io.BytesIO(crudo), header=0 if crudo[:1].isalpha() else None)


def crudo(d: Path) -> None:
    import duckdb

    con = duckdb.connect()
    con.execute(f"SET memory_limit='5GB'; SET threads=6; SET temp_directory='{d}/tmp'; SET TimeZone='UTC'")
    for s in C.ACTIVOS:
        for m in C.MERCADOS:
            r = Path(f"bolsa={ {'bin': 'binance', 'byb': 'bybit', 'okx': 'okx'}[m[:3]] }") / f"mercado={ {'perp': 'perpetuo', 'spot': 'spot'}[m[4:]] }" / f"simbolo={s}"
            ruta = C.V2 / "velas_1m" / r / "*" / "*.parquet"
            sale = d / "v2/velas_1m" / r / "anio=0"
            sale.mkdir(parents=True, exist_ok=True)
            # solo las columnas que base.py lee: la historia entera con todas pasaria de 4 GB
            fijas = "cierre, compra_usd, venta_usd, volumen_usd, cobertura" + (", oi_base" if m[4:] == "perp" and m[:3] != "okx" else "") + (", funding_tasa" if m == "bin_perp" else "")
            pago = [", funding_ts", f", funding_ts + interval {DIAS} day as funding_ts"] if m == "bin_perp" else ["", ""]
            cols = f"ts + interval {DIAS} day as ts, {fijas}{pago[1]}"
            # dos trozos: lo real hasta el corte y lo movido
            con.execute(f"copy (select ts, {fijas}{pago[0]} from read_parquet('{ruta}', hive_partitioning=false) where ts < '{CORTE}') to '{sale}/real.parquet' (format parquet)")
            con.execute(f"copy (select {cols} from read_parquet('{ruta}', hive_partitioning=false) where ts >= timestamptz '{CORTE}' - interval {DIAS} day"
                        f" and ts < timestamptz '{FIN1}' - interval {DIAS} day) to '{sale}/movido.parquet' (format parquet)")
        partes = []
        for f in sorted((C.VISION / "klines").glob(f"{s}USDT-1m-*.zip")):
            mes = f.stem.split("-1m-")[1]
            if mes < CORTE[:7]:
                enlaza(f, d / "vision/klines" / f.name)
            if "2023-11" <= mes[:7] <= "2024-10" or mes[:7] == CORTE[:7]:
                x = _lee(f)
                t = np.where(x.iloc[:, 0] > 1e14, x.iloc[:, 0] // 1000, x.iloc[:, 0]).astype(np.int64)
                real = mes[:7] == CORTE[:7]
                t2 = t if real else t + MS
                corte, fin = (int(pd.Timestamp(q, tz="UTC").value // 1_000_000) for q in (CORTE, FIN1))
                q = t2 < corte if real else (t2 >= corte) & (t2 < fin)
                partes.append(pd.DataFrame({0: t2, **{j: x.iloc[:, j].to_numpy() for j in range(1, 5)}})[q])
        x = pd.concat(partes).drop_duplicates(0).sort_values(0)
        _zip(d / "vision/klines" / f"{s}USDT-1m-{CORTE[:7]}-inventado.zip", x.to_csv(index=False, header=False))
        for f in (C.VISION / "metrics").glob(f"{s}USDT-metrics-*.zip"):
            if f.stem[-10:] < CORTE:
                enlaza(f, d / "vision/metrics" / f.name)
        r = pd.read_csv(C.OFICIAL / f"bybit_ratio_cuentas_1h_{s}USDT.csv")
        (d / "oficiales").mkdir(exist_ok=True)
        r[r["ts_ms"] < pd.Timestamp(CORTE, tz="UTC").value // 1_000_000].to_csv(d / f"oficiales/bybit_ratio_cuentas_1h_{s}USDT.csv", index=False)
        print(s, "hecho", flush=True)
    (d / "vision/funding").mkdir(parents=True, exist_ok=True)
    for f in sorted((C.VISION / "bookdepth").glob("BTCUSDT-bookDepth-*.zip")):
        dia = f.stem[-10:]
        if dia < CORTE:
            enlaza(f, d / "vision/bookdepth" / f.name)
        nuevo = (pd.Timestamp(dia) + pd.Timedelta(days=DIAS)).strftime("%Y-%m-%d")
        if CORTE <= nuevo < FIN1:
            try:
                x = _lee(f)
            except zipfile.BadZipFile:
                continue
            x["timestamp"] = (pd.to_datetime(x["timestamp"]) + pd.Timedelta(days=DIAS)).dt.strftime("%Y-%m-%d %H:%M:%S")
            _zip(d / "vision/bookdepth" / f"BTCUSDT-bookDepth-{nuevo}.zip", x.to_csv(index=False))
    segundos(d / "s1")


def mueve(x: np.ndarray, n: int) -> np.ndarray:
    """La serie del estudio hasta el corte y, desde ahi, la misma 1.085 dias antes, hasta el minuto n."""
    c = C.a_minuto(CORTE)
    y = np.full(n, np.nan, dtype=x.dtype)
    y[:c], y[c:] = x[:c], x[c - DIAS * 1440: n - DIAS * 1440]
    return y


def base(d: Path, fin: str) -> None:
    n = C.a_minuto(fin)
    (d / "base").mkdir(parents=True, exist_ok=True)
    for s in C.ACTIVOS:
        for k in ["o", "h", "l", "c", "sc", "oi", "fund", *("d_" + m for m in C.MERCADOS)]:
            np.save(d / "base" / f"{s}_{k}.npy", mueve(np.load(ESTUDIO / f"{s}_{k}.npy", mmap_mode="r"), n))
    p = pd.read_parquet(ESTUDIO / "prof_BTC.parquet")
    c = C.a_minuto(CORTE) * 60
    q = p[(p["t"] >= c - DIAS * 86400) & (p["t"] < (n - DIAS * 1440) * 60)]
    pd.concat([p[p["t"] < c], q.assign(t=q["t"] + DIAS * 86400)], ignore_index=True).to_parquet(d / "base/prof_BTC.parquet")
    segundos(d / "s1")


if __name__ == "__main__":
    os.umask(0o022)
    {"crudo": crudo, "base": base}[sys.argv[1]](Path(sys.argv[2]), *sys.argv[3:])

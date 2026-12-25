"""SES-1 · un mercado plantado para scripts/sesiones_repone.py: los ficheros publicos de cada dia, y las filas viejas que habria de el."""
from __future__ import annotations

import csv
import hashlib
import io
import math
import urllib.error
import zipfile
from datetime import UTC, date, datetime, timedelta
from functools import cache

from app import daily_agg
from app.config import FUTURES_PAIR_MAP
from app.metrics import session_bounds
from scripts import sesiones_repone as T

BTC, ETH, SOL = FUTURES_PAIR_MAP
UN_DIA, MIN, CINCO = timedelta(days=1), timedelta(minutes=1), timedelta(minutes=5)


def medianoche(dia: date) -> datetime:
    return datetime(dia.year, dia.month, dia.day, tzinfo=UTC)


def precio(symbol: str, i: int) -> float:
    """La apertura del minuto i de la epoca. Se mueve lo bastante para que una ventana corrida se note."""
    base = {BTC: 60_000.0, ETH: 1_600.0, SOL: 75.0}[symbol]
    return round(base * (1 + 0.03 * math.sin(i * 0.0021) + 0.002 * math.sin(i * 0.31)), 4)


@cache
def velas(symbol: str, dia: date) -> dict[datetime, T.Vela]:
    ini, hechas = medianoche(dia), {}
    m = int(ini.timestamp()) // 60
    for i in range(1440):
        o, c = precio(symbol, m + i), precio(symbol, m + i + 1)
        volumen = 100 + 50 * math.sin(i * 0.05)
        hechas[ini + i * MIN] = (o, max(o, c) * 1.0005, min(o, c) * 0.9995, c, round(volumen, 3),
                                 round(volumen * (0.5 + 0.2 * math.sin((m + i) * 0.004)), 3))
    return hechas


def contratos(ts: datetime) -> float:
    return round(1e5 * (1 + 0.05 * math.sin(ts.timestamp() / 40_000)), 3)


def _zip(nombre: str, cabecera: str, filas: list) -> bytes:
    texto = io.StringIO()
    csv.writer(texto, lineterminator="\n").writerows([cabecera.split(","), *filas])
    crudo = io.BytesIO()
    with zipfile.ZipFile(crudo, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo(nombre.replace(".zip", ".csv")), texto.getvalue())  # sin hora: los mismos bytes cada vez
    return crudo.getvalue()


def fichero_velas(symbol: str, dia: date, nombre: str, minutos=range(1440)) -> bytes:
    todas = list(velas(symbol, dia).items())
    return _zip(nombre, "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore",
                [[int(ts.timestamp() * 1000), *v[:5], int(ts.timestamp() * 1000) + 59_999, 1, 900, v[5], 1, 0]
                 for ts, v in (todas[i] for i in minutos)])


def fichero_fotos(symbol: str, dia: date, nombre: str, minutos=range(0, 1440, 5)) -> bytes:
    par, filas = FUTURES_PAIR_MAP[symbol], []
    for i in minutos:
        ts = medianoche(dia) + i * MIN
        q = contratos(ts)
        filas.append([f"{ts:%Y-%m-%d %H:%M:%S}", par, q, q * precio(symbol, int(ts.timestamp()) // 60), 1, 1, 1, 1])
    return _zip(nombre, "create_time,symbol,sum_open_interest,sum_open_interest_value,a,b,c,d", filas)


class Red:
    """data.binance.vision: hace cada fichero cuando se lo piden y apunta la peticion. `otros`: nombre -> bytes o codigo de error."""

    def __init__(self) -> None:
        self.pedido: list[str] = []
        self.otros: dict[str, bytes | int] = {}
        self.frenados: set[str] = set()

    def _abre(self, url: str) -> io.BytesIO:
        nombre = url.rsplit("/", 1)[1]
        self.pedido.append(nombre)
        if isinstance(codigo := self.otros.get(nombre), int):
            if codigo in T.S.FRENO:
                self.frenados.add("data.binance.vision")
            raise urllib.error.HTTPError(url, codigo, "no", {}, None)
        if nombre in self.otros:
            return io.BytesIO(self.otros[nombre])
        zip_ = nombre.removesuffix(".CHECKSUM")
        datos = self.otros.get(zip_) if isinstance(self.otros.get(zip_), bytes) else None
        if datos is None:
            par, que, dia = zip_.removesuffix(".zip").split("-", 2)
            symbol = next(s for s, p in FUTURES_PAIR_MAP.items() if p == par)
            datos = (fichero_velas if que == "1m" else fichero_fotos)(symbol, date.fromisoformat(dia), zip_)
        return io.BytesIO(datos if nombre == zip_ else f"{hashlib.sha256(datos).hexdigest()}  {zip_}\n".encode())


def tramo(symbol: str, ini: datetime, fin: datetime) -> list[tuple[datetime, T.Vela]]:
    return [(ts, v) for d in range((fin - ini).days + 2) for ts, v in velas(symbol, ini.date() + d * UN_DIA).items() if ini <= ts < fin]


def cifras(symbol: str, ini: datetime, fin: datetime) -> dict:
    """Las de una ventana cualquiera, por la definicion de compute_session."""
    v = [x for _, x in tramo(symbol, ini, fin)]
    return {"price_open": v[0][0], "price_close": v[-1][3], "price_high": max(x[1] for x in v), "price_low": min(x[2] for x in v),
            "volume_usd": sum(x[4] * x[3] for x in v), "cvd_fut_usd": sum((2 * x[5] - x[4]) * x[3] for x in v)}


def barras(symbol: str, ini: datetime, fin: datetime) -> list[tuple]:
    """(ts, open, high, low, close) de open_interest, como las guarda produccion."""
    hechas, ts = [], ini
    while ts < fin:
        p = precio(symbol, int(ts.timestamp()) // 60 + 5)
        a, c = contratos(ts) * p, contratos(ts + CINCO) * p
        hechas.append((ts, a, max(a, c), min(a, c), c))
        ts += CINCO
    return hechas


async def inserta(c, symbol: str, sesion: date, **valores) -> None:
    fila = {"symbol": symbol, "session_date": sesion} | valores
    await c.execute(f"INSERT INTO daily_session_agg({','.join(fila)}) VALUES ({','.join(f'${i + 1}' for i in range(len(fila)))})",
                    *fila.values())


async def vieja(c, symbol: str, sesion: date, **otros) -> None:
    """La fila del dia UTC: la tasa de las 16:00Z como fr_avg, los contratos de la apertura por el precio del cierre, y un contado."""
    ini = medianoche(sesion)
    f = cifras(symbol, ini, ini + UN_DIA)
    oi = barras(symbol, ini, ini + UN_DIA)
    await inserta(c, symbol, sesion, **({
        **f, "oi_open": contratos(ini) * f["price_close"], "oi_close": oi[-1][4], "fr_avg": 0.004253,
        "cvd_spot_usd": 1.1e8 / 3, "inst_delta_usd": -2.2e7 / 3} | otros))


async def nueva(c, symbol: str, sesion: date, version: int | None = None, **otros) -> None:
    """La fila de session_bounds. Sin version, como las del 2026-06-29 al 08-09; con ella, como las de compute_session."""
    ini, fin = session_bounds(sesion)
    oi = barras(symbol, ini, fin)
    minutos = int((fin - ini) / MIN)
    cuentas = {} if version is None else {
        "session_coverage_version": version, "session_expected_minutes": minutos, "session_expected_5m_samples": minutos // 5,
        "futures_ohlcv_minutes": minutos, "spot_2v_minutes": minutos, "inst_2v_minutes": minutos, "cvd_fut_2v_minutes": minutos,
        "oi_5m_samples": minutos // 5, "funding_5m_samples": minutos // 5, "updated_at": fin + timedelta(hours=1), "cvd_fut_2v_usd": 5.5e7 / 7}
    await inserta(c, symbol, sesion, **({
        **cifras(symbol, ini, fin), "oi_open": oi[0][1], "oi_close": oi[-1][4], "oi_high": max(b[2] for b in oi),
        "oi_low": min(b[3] for b in oi), "fr_avg": 0.0036589375, "cvd_spot_usd": 1.3e7 / 9, "inst_delta_usd": 7e6 / 11, "tx_count": 1234,
        **cuentas} | otros))


async def en_ohlcv(c, symbol: str, ini: datetime, fin: datetime, parte: float = 1.0) -> None:
    """Las velas y las barras en nuestras tablas. `parte` < 1: velas cortas, como las que dejo una respuesta a medias."""
    await c.executemany(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,'1min',$3,$4,$5,$6,$7,$8,9,4)",
        [(ts, symbol, *v[:4], v[4] * parte, v[5] * parte) for ts, v in tramo(symbol, ini, fin)])
    await c.executemany("INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) VALUES($1,$2,'5min',$3,$4,$5,$6)",
                        [(b[0], symbol, *b[1:]) for b in barras(symbol, ini, fin)])


FUENTES = ("ohlcv", "futures_trades_agg", "spot_trades_agg", "open_interest", "liquidations", "funding_rate", "pipeline_heartbeat",
           "data_gap")


async def compute(c, symbol: str, sesion: date) -> None:
    assert await daily_agg.compute_session(c, symbol, daily_agg.WS_SYMBOL_MAP[symbol], sesion)


async def filas(c) -> dict[tuple[str, date], str]:
    """Cada fila, byte a byte."""
    return {(r[0], r[1]): r[2] for r in await c.fetch("SELECT symbol, session_date, row_to_json(d)::text FROM daily_session_agg d ORDER BY 2, 1")}

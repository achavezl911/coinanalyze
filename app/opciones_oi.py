"""T34 · el OI de las opciones de Deribit por vencimiento y strike, una foto por hora.

Es el unico dato externo que no se recupera despues (P22): Deribit no publica la historia del OI por instrumento.
Tres llamadas a la API publica (sin clave) por foto: get_book_summary_by_currency con currency=BTC, ETH (inversas,
liquidadas en la moneda) y USDC (lineales; de ahi solo BTC_USDC, ETH_USDC y SOL_USDC).

Unidades, medidas contra la fuente el 2026-12-10 (get_instruments y los resumenes): open_interest ya va en monedas del
subyacente tambien en las lineales (SOL_USDC tiene contract_size 10 = min_trade_amount, y sus 401 OI > 0 eran todos
multiplos de 10), asi que oi_base = open_interest y el contract_size NO multiplica. mark_price va por 1 moneda: en las
inversas en la moneda (x subyacente para USD), en las lineales en USDC (SOL_USDC-26MAR27-60-C: 9.46 contra 9.457 de
Black-Scholes por 1 SOL). USDC se toma por USD.

Corre como tarea propia del servicio de ingesta (app/ingest.py), fuera de las criticas: si la fuente falla se registra
en opciones_oi_foto y se sigue; /api/healthz no la ve (pipeline_heartbeat no se toca)."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import asyncpg
import httpx

from app.config import Settings
from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction
from app.partitioning import apply_temporal_retention

LOGGER = logging.getLogger(__name__)

VENUE = "deribit"  # el exchange de opciones del perpetuo deribit_perp (app/orderflow.py)
URL = "https://www.deribit.com/api/v2/public/get_book_summary_by_currency"
USER_AGENT = "CoinalyzeOperatorDashboard/1.5.0 (options-oi; contact: local-operator)"
CADENCIA_S = 3600
MINUTO_FOTO = 5  # la foto de cada hora va al minuto 5 (offset de run_aligned_feed)
TIMEOUT_S = 20.0
# SES-1: nadie da despues una foto que falto (12 en 13 dias). Dentro de su hora se vuelve a pedir lo que no llego: cuatro intentos
# en total, con esta espera antes de cada uno de los tres ultimos (a los minutos 5, 6, 9 y 19). A un freno no se le insiste.
ESPERAS_S = (60.0, 180.0, 600.0)
FRENO = (403, 418, 429)
FRENADA_RE = re.compile(r"HTTPStatusError: Client error '(?:403|418|429) ")  # el detalle que deja una foto que acabo en un freno
# CAP-2 (SES1-P): hasta que minuto se toma, al arrancar, la foto que le falta a la hora en curso. Desde el :50, la siguiente esta a diez.
MINUTO_TOPE = 50
# currency de la peticion -> (liquidacion, {prefijo del nombre: symbol}). Lo que no esta aqui no va (C2).
GRUPOS: dict[str, tuple[str, dict[str, str]]] = {
    "BTC": ("inversa", {"BTC": "BTC"}),
    "ETH": ("inversa", {"ETH": "ETH"}),
    "USDC": ("usdc", {"BTC_USDC": "BTC", "ETH_USDC": "ETH", "SOL_USDC": "SOL"}),
}
MESES = {m: i for i, m in enumerate(
    ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), start=1)}
# BTC-18DEC26-50000-C · ETH-5JAN27-1460-P · TRX_USDC-11DEC26-0d265-P (la «d» es el punto decimal)
NOMBRE_RE = re.compile(r"^([A-Z]+(?:_USDC)?)-(\d{1,2})([A-Z]{3})(\d{2})-(\d+(?:d\d+)?)-([CP])$")

INSERT_SQL = """
INSERT INTO opciones_oi(ts, venue, symbol, liquidacion, instrumento, vencimiento, strike, tipo, oi_base, oi_usd,
                        marca_usd, iv_marca, subyacente, volumen_usd)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14)"""
# Repetir la foto de una hora la reescribe por grupo; un reintento que falla entero no pisa una foto buena.
FOTO_SQL = """
INSERT INTO opciones_oi_foto(ts, estado, filas, saltadas, segundos, detalle) VALUES ($1, $2, $3, $4, $5, $6)
ON CONFLICT (ts) DO UPDATE SET estado = EXCLUDED.estado, filas = EXCLUDED.filas, saltadas = EXCLUDED.saltadas,
       segundos = EXCLUDED.segundos, detalle = EXCLUDED.detalle, hecha = now()
 WHERE EXCLUDED.estado <> 'error' OR opciones_oi_foto.estado = 'error'"""


def parse_nombre(nombre: str) -> tuple[str, datetime, Decimal, str] | None:
    """(prefijo, vencimiento a las 08:00 UTC, strike, 'C'|'P'), o None si el nombre no tiene la forma."""
    m = NOMBRE_RE.match(nombre)
    if m is None or m.group(3) not in MESES:
        return None
    prefijo, dia, mes, anio, strike, tipo = m.groups()
    try:
        vence = datetime(2000 + int(anio), MESES[mes], int(dia), 8, tzinfo=UTC)
    except ValueError:
        return None
    valor = Decimal(strike.replace("d", "."))
    if valor <= 0:
        return None
    return prefijo, vence, valor, tipo


def _num(valor: Any) -> float | None:
    if isinstance(valor, bool) or not isinstance(valor, int | float) or not math.isfinite(valor):
        return None
    return float(valor)


def filas_de(resumen: Iterable[Any], currency: str, ts: datetime) -> tuple[list[tuple[Any, ...]], int]:
    """Las filas de opciones_oi de un resumen y cuantas se saltaron (nombre o cifras mal formados). Lo que no es de
    los prefijos del grupo se ignora sin contar; OI 0 tambien."""
    liquidacion, prefijos = GRUPOS[currency]
    filas: list[tuple[Any, ...]] = []
    saltadas = 0
    for x in resumen:
        nombre = x.get("instrument_name") if isinstance(x, Mapping) else None
        if not isinstance(nombre, str):
            saltadas += 1
            continue
        if nombre.split("-", 1)[0] not in prefijos:
            continue
        oi = _num(x.get("open_interest"))
        if oi == 0:
            continue
        partes = parse_nombre(nombre)
        marca, sub = _num(x.get("mark_price")), _num(x.get("underlying_price"))
        if partes is None or oi is None or oi < 0 or marca is None or marca < 0 or sub is None or sub <= 0:
            saltadas += 1
            continue
        prefijo, vence, strike, tipo = partes
        iv, vol = _num(x.get("mark_iv")), _num(x.get("volume_usd"))
        marca_usd = marca * sub if liquidacion == "inversa" else marca
        filas.append((ts, VENUE, prefijos[prefijo], liquidacion, nombre, vence, strike, tipo, oi, oi * sub,
                      marca_usd, iv, sub, vol if vol is not None and vol >= 0 else None))
    return filas, saltadas


class SinEscribir(Exception):
    """La foto llego y la base no la guardo (la causa va en __cause__)."""


def hora_de_foto(ahora: datetime) -> datetime:
    """El ts de la foto: la hora en curso y su minuto de foto. Un reintento en la misma hora cae en el mismo ts."""
    return ahora.astimezone(UTC).replace(minute=0, second=0, microsecond=0) + timedelta(minutes=MINUTO_FOTO)


def _es_freno(r: Any) -> bool:
    return isinstance(r, httpx.HTTPStatusError) and r.response.status_code in FRENO


async def _baja(client: httpx.AsyncClient, currency: str) -> list[Any]:
    r = await client.get(URL, params={"currency": currency, "kind": "option"})
    r.raise_for_status()
    resultado = json.loads(r.text)["result"]
    if not isinstance(resultado, list):
        raise ValueError("result no es una lista")
    return resultado


async def foto(
    pool: asyncpg.Pool,
    settings: Settings,
    *,
    ownership: ServiceOwnership | None = None,
    ahora: datetime | None = None,
    client: httpx.AsyncClient | None = None,
    previa: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Una foto: baja los tres grupos de uno en uno, reescribe en UNA transaccion las filas de esa hora de los grupos que
    llegaron y deja la fila de opciones_oi_foto. Un grupo que falla no tumba a los demas ni lanza; tras un freno de la
    fuente no se pide ninguno mas. Un grupo que llega sin una sola fila util es un grupo que fallo (CAP-9). `previa`: lo que
    devolvio el intento anterior de esta hora; solo se pide lo que le falto, y la fila de la foto cuenta los dos."""
    t0 = time.perf_counter()
    ts = hora_de_foto(ahora or datetime.now(UTC))
    propio = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        faltan = previa["faltan"] if previa else list(GRUPOS)
        resultados: list[Any] = []
        for c in faltan:
            if any(_es_freno(r) for r in resultados):
                resultados.append(resultados[-1])  # no se pide: el motivo es el mismo freno
                continue
            resultados += await asyncio.gather(_baja(client, c), return_exceptions=True)
    finally:
        if propio:
            await client.aclose()
    filas: list[tuple[Any, ...]] = []
    hechos: list[tuple[str, list[str]]] = []
    errores: list[str] = []
    saltadas = 0
    sin: list[str] = []
    for currency, res in zip(faltan, resultados, strict=True):
        if isinstance(res, BaseException):
            sin.append(currency)
            errores.append(f"{currency}: {type(res).__name__}: {res}"[:160])
            continue
        f, s = filas_de(res, currency, ts)
        if not f:  # CAP-9: BTC, ETH y las lineales tienen OI siempre: sin una fila util no es una foto, se vuelve a pedir
            sin.append(currency)
            errores.append(f"{currency}: ninguna fila util ({len(res)} recibidas, {s} ilegibles)")
            continue
        filas.extend(f)
        saltadas += s
        liquidacion, prefijos = GRUPOS[currency]
        hechos.append((liquidacion, sorted(set(prefijos.values()))))
    estado = "error" if len(sin) == len(GRUPOS) else ("parcial" if errores else "ok")
    en_total = len(filas) + (previa["filas"] if previa else 0)
    saltadas += previa["saltadas"] if previa else 0
    detalle = "; ".join(errores)[:500]
    freno = any(_es_freno(r) for r in resultados)
    try:
        async with pool.acquire() as conn:
            async with fenced_transaction(conn, ownership):
                for liquidacion, symbols in hechos:
                    await conn.execute("DELETE FROM opciones_oi WHERE ts = $1 AND liquidacion = $2 AND symbol = ANY($3)",
                                       ts, liquidacion, symbols)
                if filas:
                    await conn.executemany(INSERT_SQL, filas)
                segundos = time.perf_counter() - t0
                await conn.execute(FOTO_SQL, ts, estado, en_total, saltadas, segundos, detalle)
    except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
        if freno:
            raise  # a un freno no se le insiste, tampoco porque fallara la base
        raise SinEscribir from exc
    resultado = {"ts": ts, "estado": estado, "filas": en_total, "saltadas": saltadas,
                 "segundos": round(segundos, 3), "errores": errores, "faltan": sin,
                 "freno": freno}
    if estado == "ok":
        LOGGER.info("opciones_oi_foto ts=%s filas=%d saltadas=%d segundos=%.2f", ts, en_total, saltadas, segundos)
    else:
        LOGGER.warning("opciones_oi_foto_failed ts=%s estado=%s filas=%d errores=%s", ts, estado, en_total, errores)
    return resultado


async def foto_de_la_hora(
    pool: asyncpg.Pool,
    settings: Settings,
    *,
    ownership: ServiceOwnership | None = None,
    client: httpx.AsyncClient | None = None,
    reloj: Callable[[], datetime] = lambda: datetime.now(UTC),
    espera: Callable[[float], Awaitable[None]] = asyncio.sleep,
    tope: int = 60,
) -> dict[str, Any]:
    """La foto de la hora en curso, con sus reintentos. El ts es siempre el de la hora en que se tomo: si al volver ya es otra
    hora no se pide, porque seria una foto de esta puesta con la hora de aquella. `hecha` dice el instante de verdad. `tope`: desde ese
    minuto no se reintenta. Si lo que fallo fue la base (CAP-9), se repite igual: esa hora no la da nadie despues, y escribirla dos veces
    la deja igual."""
    ahora = reloj()
    ts, r, fallo = hora_de_foto(ahora), None, None
    for segundos in (*ESPERAS_S, None):
        try:
            r, fallo = await foto(pool, settings, ownership=ownership, ahora=ahora, client=client, previa=r), None
        except SinEscribir as exc:
            fallo = exc
            LOGGER.warning("opciones_oi_foto_sin_escribir ts=%s error_type=%s", ts, type(exc.__cause__).__name__)
        if segundos is None or r and not fallo and (not r["faltan"] or r["freno"]):
            break
        await espera(segundos)
        ahora = reloj()
        if hora_de_foto(ahora) != ts or ahora.minute >= tope:
            break
    if fallo:
        raise fallo.__cause__
    return r


async def al_arrancar(
    pool: asyncpg.Pool,
    settings: Settings,
    *,
    ownership: ServiceOwnership | None = None,
    client: httpx.AsyncClient | None = None,
    reloj: Callable[[], datetime] = lambda: datetime.now(UTC),
    espera: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """La foto de la hora en curso, si no la tiene (SES1-P): con todo parado a las :05 esa hora se perdia, y arrancando entre las :00 y las
    :05 tambien, porque la primera vuelta de run_aligned_feed es ya la de la hora siguiente. Antes de las :05 espera a su minuto; desde
    MINUTO_TOPE, nada. Va antes que la vuelta de cada hora y en su misma tarea: nunca hay dos a la vez. Una foto a medias es una foto, y
    si la de esta hora acabo en un freno de la fuente no se le insiste por haber arrancado otra vez."""
    try:
        ahora = reloj()
        if ahora.minute >= MINUTO_TOPE:
            return
        ts = hora_de_foto(ahora)
        while (falta := (ts - reloj()).total_seconds()) > 0:
            await espera(falta)
        async with pool.acquire() as conn:
            hay = await conn.fetchrow("SELECT estado, detalle FROM opciones_oi_foto WHERE ts = $1", ts)
        if hay is None or hay["estado"] == "error" and not FRENADA_RE.search(hay["detalle"]):
            await foto_de_la_hora(pool, settings, ownership=ownership, client=client, reloj=reloj, espera=espera, tope=MINUTO_TOPE)
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("opciones_oi_failed paso=al_arrancar")


async def poda(pool: asyncpg.Pool, settings: Settings, *, ownership: ServiceOwnership | None = None) -> None:
    """La retencion: las particiones de opciones_oi por apply_temporal_retention y las filas de opciones_oi_foto."""
    dias = settings.OPCIONES_OI_RETENTION_DAYS
    try:
        async with pool.acquire() as conn:
            r = await apply_temporal_retention(conn, "opciones_oi", dias * 24,
                                               transaccion=lambda: fenced_transaction(conn, ownership))
            async with fenced_transaction(conn, ownership):
                await conn.execute("DELETE FROM opciones_oi_foto WHERE ts < now() - make_interval(days => $1)", dias)
    except asyncpg.exceptions.LockNotAvailableError as exc:
        # T34 R1, como daily_agg.retencion_o_aplazar: un bloqueo momentaneo (el DDL pide ACCESS EXCLUSIVE sobre la
        # madre) se aplaza a la vuelta siguiente; cualquier otro fallo sigue siendo ERROR. No se toca el lock_timeout.
        LOGGER.warning("opciones_oi_retention_aplazada reason=lock_timeout detail=%s", exc)
        return
    LOGGER.info("opciones_oi_retention tiradas=%d borradas=%d completa=%s", r.tiradas, r.borradas, r.completa)


async def vuelta(pool: asyncpg.Pool, settings: Settings, *, ownership: ServiceOwnership | None = None) -> None:
    """La pasada de cada hora: la foto y despues la poda, cada una con su try."""
    for nombre, paso in (("foto", foto_de_la_hora), ("poda", poda)):
        try:
            await paso(pool, settings, ownership=ownership)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("opciones_oi_failed paso=%s", nombre)

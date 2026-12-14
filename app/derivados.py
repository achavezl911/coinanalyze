"""T30a (fase 2, PR 9) · DERIVADOS EN VIVO: `python -m app.derivados`.

El OI, el precio de marca, el indice, el funding previsto y la hora del proximo funding de Binance USD-M y Bybit lineal
para BTC, ETH y SOL (6 series), por REST publico sin clave; guardados en derivados_vivo y publicados por NOTIFY (canal
CANAL) para que la API los difunda (PR 15).

SONDEO (12-14, hechos.tsv OPERADOR.OI-CADENCIA: el OI de Binance cambia cada 3,1 s de mediana, el de Bybit cada 9,3 s):
Binance cada 2 s (openInterest y premiumIndex por activo), Bybit cada 5 s (tickers lineal por activo).

UNA MUESTRA es la lectura completa de una serie en una vuelta. En Binance, OI y prima de la MISMA vuelta: si una de las
dos falla, la vuelta no da muestra (nunca un OI viejo junto a una marca nueva). Su ts es el reloj del exchange: en
Binance la hora mas reciente de las dos (el OI trae la del dato: 5-6 s antes de la respuesta el 12-14; la prima, la de
la marca); en Bybit la de la respuesta, que no da otra. Una respuesta que no se entiende (Rota) no da muestra.

UNA FILA por serie como mucho cada FILA_S, con su ultima muestra, SOLO si la muestra es nueva desde la fila anterior y
algun valor cambio: un valor que no cambio no se escribe, ni con la ts del sondeo ni con ninguna. oi_base en monedas
del activo (Bybit: openInterest, el de su /v5/market/open-interest); oi_usd = oi_base x marca en centimos, en los dos
venues (en Bybit casa con su openInterestValue).

VENUE CAIDO: la edad de una serie es lo que va desde que se recibio su ultima muestra. Pasado VIEJO_S la serie esta
`viejo` (el latido sale degradado y la ruta lo dice); pasado HUECO_S se declara en data_gap desde esa recepcion y el
hueco se alarga mientras dure; al volver, se cierra en la recepcion de la primera muestra nueva. Nunca se repite un valor.
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import asyncpg
import httpx

from app.config import get_settings
from app.db import (
    ServiceOwnership,
    ServiceOwnershipLost,
    acquire_service_lock,
    create_pool,
    fenced_transaction,
    heartbeat_owned,
    monitor_service_lock,
    wait_for_stop_or_lock_loss,
)
from app.guardian import Guardian, base_contesta
from app.logging_setup import configure_logging
from app.partitioning import apply_temporal_retention

LOGGER = logging.getLogger(__name__)
SERVICIO = "derivados"
CANAL = "derivados"  # NOTIFY: el ultimo valor de cada serie hacia la API
ACTIVOS = ("BTC", "ETH", "SOL")
VENUES = ("binance_usdm", "bybit_linear")
PAR = {a: f"{a}USDT" for a in ACTIVOS}
SONDEO_S = {"binance_usdm": 2.0, "bybit_linear": 5.0}
FILA_S = 5
CORTE_S = 2.5  # el corte de cada cubo de FILA_S va a mitad, lejos de los sondeos (que caen en el borde)
VIEJO_S = 15.0
HUECO_S = 20.0  # Bybit: cuatro sondeos seguidos sin muestra; Binance: diez
AVISO_S = 1.0  # como mucho un NOTIFY por serie y segundo
TIMEOUT_S = 3.0
FRENO_S = 60.0  # un 418/429 para el venue entero este tiempo (o el Retry-After si lo da)
MINUTOS_TOPE = 30  # filas sin escribir que se guardan en memoria si la base no acepta; las demas se declaran
PENDIENTES_TOPE = MINUTOS_TOPE * 60 // FILA_S * len(ACTIVOS) * len(VENUES)
CENTIMO = Decimal("0.01")
BINANCE = "https://fapi.binance.com"
BYBIT = "https://api.bybit.com"


# --------------------------------------------------------------------------------------------- nucleo puro
class Rota(ValueError):
    """Una respuesta que no se entiende: no da muestra."""


@dataclass(frozen=True)
class Muestra:
    venue: str
    symbol: str
    ts_ms: int  # reloj del exchange
    recibido: float  # reloj del colector (epoch, s)
    oi_base: Decimal
    marca: Decimal
    indice: Decimal
    funding_previsto: Decimal
    funding_proximo_ms: int

    @property
    def oi_usd(self) -> Decimal:
        return (self.oi_base * self.marca).quantize(CENTIMO)

    def valores(self) -> tuple[Any, ...]:
        return self.oi_base, self.marca, self.indice, self.funding_previsto, self.funding_proximo_ms

    def fila(self) -> tuple[Any, ...]:
        return (_dt(self.ts_ms), datetime.fromtimestamp(self.recibido, UTC), self.venue, self.symbol, self.oi_base,
                self.oi_usd, self.marca, self.indice, self.funding_previsto, _dt(self.funding_proximo_ms))

    def carga(self) -> str:
        return json.dumps({
            "venue": self.venue, "symbol": self.symbol, "ts": self.ts_ms, "recibido": int(self.recibido * 1000),
            "oi_base": str(self.oi_base), "oi_usd": str(self.oi_usd), "marca": str(self.marca),
            "indice": str(self.indice), "funding_previsto": str(self.funding_previsto),
            "funding_proximo": self.funding_proximo_ms,
        }, separators=(",", ":"))


def _dt(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, UTC)


def _num(x: dict[str, Any], campo: str, minimo: Decimal | None = None, estricto: bool = False) -> Decimal:
    valor = x.get(campo)
    if not isinstance(valor, str) or not valor:
        raise Rota(f"{campo}: {valor!r}")
    try:
        d = Decimal(valor)
    except InvalidOperation as exc:
        raise Rota(f"{campo}: {valor!r}") from exc
    if not d.is_finite() or (minimo is not None and (d <= minimo if estricto else d < minimo)):
        raise Rota(f"{campo}: {valor!r}")
    return d


def _ms(x: dict[str, Any], campo: str) -> int:
    valor = x.get(campo)
    if isinstance(valor, str) and valor.isdigit():
        valor = int(valor)
    if not isinstance(valor, int) or isinstance(valor, bool) or valor <= 0:
        raise Rota(f"{campo}: {valor!r}")
    return valor


def _dict(x: Any, que: str) -> dict[str, Any]:
    if not isinstance(x, dict):
        raise Rota(f"{que}: no es un objeto")
    return x


def binance(oi: Any, prima: Any, activo: str, recibido: float) -> Muestra:
    """openInterest + premiumIndex de UN simbolo, de la misma vuelta."""
    oi, prima = _dict(oi, "openInterest"), _dict(prima, "premiumIndex")
    for x in (oi, prima):
        if x.get("symbol") != PAR[activo]:
            raise Rota(f"symbol {x.get('symbol')!r}, se esperaba {PAR[activo]}")
    return Muestra("binance_usdm", activo, max(_ms(oi, "time"), _ms(prima, "time")), recibido,
                   _num(oi, "openInterest", Decimal(0)), _num(prima, "markPrice", Decimal(0), True),
                   _num(prima, "indexPrice", Decimal(0), True), _num(prima, "lastFundingRate"),
                   _ms(prima, "nextFundingTime"))


def bybit(resp: Any, activo: str, recibido: float) -> Muestra:
    """tickers?category=linear&symbol=<par>."""
    resp = _dict(resp, "tickers")
    if resp.get("retCode") != 0:
        raise Rota(f"retCode {resp.get('retCode')!r}: {str(resp.get('retMsg'))[:80]}")
    lista = _dict(resp.get("result"), "result").get("list")
    if not isinstance(lista, list) or len(lista) != 1:
        raise Rota("list: se esperaba un ticker")
    t = _dict(lista[0], "ticker")
    if t.get("symbol") != PAR[activo]:
        raise Rota(f"symbol {t.get('symbol')!r}, se esperaba {PAR[activo]}")
    return Muestra("bybit_linear", activo, _ms(resp, "time"), recibido, _num(t, "openInterest", Decimal(0)),
                   _num(t, "markPrice", Decimal(0), True), _num(t, "indexPrice", Decimal(0), True),
                   _num(t, "fundingRate"), _ms(t, "nextFundingTime"))


# --------------------------------------------------------------------------------------------- el colector
@dataclass
class Serie:
    venue: str
    symbol: str
    muestra: Muestra | None = None
    cortada: Muestra | None = None  # la ultima muestra que paso por un corte
    escrita: tuple[Any, ...] | None = None  # los valores de la ultima fila
    avisada: Muestra | None = None
    aviso_t: float = float("-inf")
    hueco_desde: float | None = None
    fallos: int = 0
    motivo: str = ""


class Frena(Exception):
    def __init__(self, segundos: float) -> None:
        super().__init__(f"frena {segundos:.0f} s")
        self.segundos = segundos


class Colector:
    """El estado de las 6 series y lo pendiente de escribir. Sin reloj propio: cada paso recibe `ahora` (P7)."""

    def __init__(self, cliente: httpx.AsyncClient, inicio: float, *, binance_url: str = BINANCE,
                 bybit_url: str = BYBIT) -> None:
        self.cliente = cliente
        self.inicio = inicio
        self.binance_url, self.bybit_url = binance_url, bybit_url
        self.series = {(v, a): Serie(v, a) for v in VENUES for a in ACTIVOS}
        self.filas: list[tuple[Any, ...]] = []
        # (venue, activo, desde) -> (hasta, evidencia, motivo): los huecos por declarar o alargar
        self.huecos: dict[tuple[str, str, float], tuple[float, str, str]] = {}
        self.frena: dict[str, float] = dict.fromkeys(VENUES, 0.0)
        self.escritas = 0
        self.descartadas = 0

    async def _json(self, url: str, params: dict[str, str]) -> Any:
        r = await self.cliente.get(url, params=params, timeout=TIMEOUT_S)
        if r.status_code in (418, 429):
            espera = r.headers.get("Retry-After", "")
            raise Frena(float(espera) if espera.isdigit() else FRENO_S)
        r.raise_for_status()
        return r.json()

    async def _uno(self, venue: str, activo: str, reloj: Any) -> None:
        s = self.series[(venue, activo)]
        try:
            if venue == "binance_usdm":
                oi, prima = await asyncio.gather(
                    self._json(f"{self.binance_url}/fapi/v1/openInterest", {"symbol": PAR[activo]}),
                    self._json(f"{self.binance_url}/fapi/v1/premiumIndex", {"symbol": PAR[activo]}))
                m = binance(oi, prima, activo, reloj())
            else:
                m = bybit(await self._json(f"{self.bybit_url}/v5/market/tickers",
                                           {"category": "linear", "symbol": PAR[activo]}), activo, reloj())
        except Frena as exc:
            self.frena[venue] = reloj() + exc.segundos
            s.fallos, s.motivo = s.fallos + 1, str(exc)
            return
        except (httpx.HTTPError, ValueError) as exc:  # Rota y el JSON roto son ValueError
            s.fallos, s.motivo = s.fallos + 1, f"{type(exc).__name__}: {exc}"[:160]
            return
        if s.muestra is None or m.ts_ms >= s.muestra.ts_ms:  # una respuesta mas vieja que la que ya hay no entra
            s.muestra = m

    async def sondea(self, venue: str, reloj: Any = time.time) -> None:
        """Una vuelta de un venue: sus tres activos a la vez."""
        if reloj() < self.frena[venue]:
            return
        await asyncio.gather(*(self._uno(venue, a, reloj) for a in ACTIVOS))

    def corte(self, ahora: float) -> None:
        """El paso de cada FILA_S: la fila de cada serie (regla de D1) y sus huecos."""
        for s in self.series.values():
            m = s.muestra
            if m is not None and m is not s.cortada:
                s.cortada = m
                if m.valores() != s.escrita:
                    s.escrita = m.valores()
                    self.filas.append(m.fila())
            ultima = m.recibido if m is not None else self.inicio
            if ahora - ultima > HUECO_S:
                if s.hueco_desde is None:
                    s.hueco_desde = ultima
                self.huecos[(s.venue, s.symbol, s.hueco_desde)] = (
                    ahora, "source_failure",
                    f"derivados: {s.venue} {s.symbol} sin muestra nueva desde hace {ahora - ultima:.0f} s"
                    f" ({s.motivo or 'sin motivo'})")
            elif s.hueco_desde is not None and m is not None:
                self.huecos[(s.venue, s.symbol, s.hueco_desde)] = (
                    m.recibido, "source_failure", f"derivados: {s.venue} {s.symbol} sin muestra nueva ({s.motivo})")
                s.hueco_desde = None

    def avisos(self, ahora: float) -> list[str]:
        cargas = []
        for s in self.series.values():
            m = s.muestra
            if m is None or m is s.avisada or ahora - s.aviso_t < AVISO_S:
                continue
            if s.avisada is None or m.valores() != s.avisada.valores():
                s.aviso_t = ahora
                cargas.append(m.carga())
            s.avisada = m
        return cargas

    def estados(self, ahora: float) -> dict[tuple[str, str], tuple[str, float | None]]:
        out: dict[tuple[str, str], tuple[str, float | None]] = {}
        for k, s in self.series.items():
            if s.muestra is None:
                out[k] = ("sin_dato", None)
            else:
                edad = ahora - s.muestra.recibido
                out[k] = ("viejo" if edad > VIEJO_S else "ok", edad)
        return out

    def recorta(self) -> None:
        """La base no acepta y lo pendiente pasa del tope: lo mas viejo se tira y se declara (queue_full)."""
        sobra = len(self.filas) - PENDIENTES_TOPE
        if sobra <= 0:
            return
        tramos: dict[tuple[str, str], list[float]] = {}
        for f in self.filas[:sobra]:
            r = f[1].timestamp()
            t = tramos.setdefault((f[2], f[3]), [r, r])
            t[0], t[1] = min(t[0], r), max(t[1], r)
        del self.filas[:sobra]
        self.descartadas += sobra
        for (v, a), (desde, hasta) in tramos.items():
            self.huecos[(v, a, desde)] = (hasta + FILA_S, "queue_full",
                                          "derivados: filas tiradas de la memoria porque la base no aceptaba")


# --------------------------------------------------------------------------------------------- la base
FILA_SQL = """INSERT INTO derivados_vivo(ts,recibido,venue,symbol,oi_base,oi_usd,marca,indice,funding_previsto,
                                         funding_proximo)
              VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) ON CONFLICT DO NOTHING"""
# Un hueco abierto se alarga en su misma fila (la clave es su inicio); si no esta, se inserta.
GAP_SQL = """
WITH ext AS (
  UPDATE data_gap SET end_ts=greatest(end_ts, $5)
   WHERE feed='derivados' AND exchange=$1 AND market='perp' AND symbol=$2 AND granularity='5s'
     AND evidence_type=$3 AND detection_source='app.derivados' AND start_ts=$4
  RETURNING id
)
INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                     detection_reason,detection_source,status,resolved_at,resolution_reason,recovery_metadata)
SELECT 'derivados','event_stream',$1,'perp',$2,'5s',$4,$5,$3,$6,'app.derivados','unrecoverable',now(),
       'decision T30a: un derivado en vivo que no se leyo no se rellena (el REST solo da el valor de ahora)',
       '{"method": "derivados_sin_muestra", "tabla": "derivados_vivo"}'::jsonb
 WHERE NOT EXISTS (SELECT 1 FROM ext) AND $4 < $5
ON CONFLICT DO NOTHING
"""


def _ts(segundos: float) -> datetime:
    return datetime.fromtimestamp(segundos, UTC)


async def escribe(pool: asyncpg.Pool, own: ServiceOwnership | None, col: Colector) -> None:
    """Lo pendiente, en UNA transaccion; si no entra, sigue pendiente. Sin nada que escribir tambien confirma el ciclo
    (un exchange callado no es una base caida: P15)."""
    filas, huecos = col.filas[:], dict(col.huecos)
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, own):
            if filas:
                await conn.executemany(FILA_SQL, filas)
            for (v, a, desde), (hasta, evidencia, motivo) in huecos.items():
                await conn.execute(GAP_SQL, v, a, evidencia, _ts(desde), _ts(hasta), motivo[:500])
    del col.filas[:len(filas)]
    for k, valor in huecos.items():
        if col.huecos.get(k) == valor:
            del col.huecos[k]
    col.escritas += len(filas)


async def declara_parada_anterior(pool: asyncpg.Pool, own: ServiceOwnership | None, inicio: float) -> int:
    """Al arrancar: de la ultima fila de cada serie a este arranque no leyo nadie (collector_outage)."""
    declarados = 0
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, own):
            for v in VENUES:
                for a in ACTIVOS:
                    ultimo = await conn.fetchval(
                        "SELECT max(ts) FROM derivados_vivo WHERE symbol = $1 AND venue = $2", a, v)
                    if ultimo is not None and inicio - ultimo.timestamp() > HUECO_S:
                        await conn.execute(GAP_SQL, v, a, "collector_outage", ultimo, _ts(inicio),
                                           "derivados: el servicio no corria; nadie leyo esta serie")
                        declarados += 1
    return declarados


# --------------------------------------------------------------------------------------------- las tareas
async def _hasta(cada: float, desfase: float = 0.0) -> float:
    ahora = time.time()
    espera = (desfase - ahora) % cada or cada
    await asyncio.sleep(espera)
    return ahora + espera


async def sondeo(col: Colector, venue: str) -> None:
    while True:
        await _hasta(SONDEO_S[venue])
        await col.sondea(venue)


async def cortador(col: Colector) -> None:
    while True:
        col.corte(await _hasta(FILA_S, CORTE_S))


async def escritor(pool: asyncpg.Pool, own: ServiceOwnership | None, col: Colector, guardia: Guardian) -> None:
    while True:
        await _hasta(FILA_S, CORTE_S + 0.5)
        try:
            await escribe(pool, own, col)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("derivados_flush_failed pendientes=%d", len(col.filas))
            col.recorta()
            guardia.intento(await base_contesta(pool, "derivados_flush"), bool(col.filas))
            continue
        guardia.progreso()
        guardia.intento(True, False)


async def relevo(pool: asyncpg.Pool, col: Colector, salud: dict[str, int]) -> None:
    while True:
        await asyncio.sleep(AVISO_S)
        cargas = col.avisos(time.time())
        if not cargas:
            continue
        try:
            async with pool.acquire() as conn:
                await conn.execute(f"SELECT pg_notify('{CANAL}', x) FROM unnest($1::text[]) AS x", cargas)
            salud["avisos"] += len(cargas)
        except Exception:  # noqa: BLE001 - el relevo no para el colector
            salud["avisos_fallidos"] += len(cargas)
            LOGGER.exception("derivados_relevo_fallo avisos=%d", len(cargas))


def estado(col: Colector, salud: dict[str, int], ahora: float) -> tuple[str, str]:
    malas = [f"{v}:{a}={e}" + ("" if edad is None else f"({edad:.0f}s)")
             for (v, a), (e, edad) in col.estados(ahora).items() if e != "ok"]
    detail = (f"series={len(col.series) - len(malas)}/{len(col.series)} filas={col.escritas} "
              f"pendientes={len(col.filas)} descartadas={col.descartadas} "
              f"fallos={sum(s.fallos for s in col.series.values())} avisos={salud['avisos']} "
              f"avisos_fallidos={salud['avisos_fallidos']}{' mal=' + ','.join(malas) if malas else ''}")
    atrasado = len(col.filas) > 2 * len(col.series)  # mas de dos cortes sin escribir
    return ("ok" if not malas and not atrasado else "degraded"), detail[:500]


async def latido(pool: asyncpg.Pool, own: ServiceOwnership, col: Colector, salud: dict[str, int]) -> None:
    while True:
        await asyncio.sleep(20)
        try:
            status, detail = estado(col, salud, time.time())
            async with pool.acquire() as conn:
                await heartbeat_owned(conn, own, SERVICIO, status=status, detail=detail)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("derivados_heartbeat_failed")


async def poda(pool: asyncpg.Pool, own: ServiceOwnership) -> None:
    """La retencion, cada hora: derivados_vivo por apply_temporal_retention (DERIVADOS_RETENTION_DAYS)."""
    dias = get_settings().DERIVADOS_RETENTION_DAYS
    while True:
        await asyncio.sleep(60)
        try:
            async with pool.acquire() as conn:
                await apply_temporal_retention(conn, "derivados_vivo", dias * 24,
                                               transaccion=lambda: fenced_transaction(conn, own))  # noqa: B023
        except ServiceOwnershipLost:
            raise
        except asyncpg.exceptions.LockNotAvailableError as exc:
            LOGGER.warning("derivados_retention_aplazada reason=lock_timeout detail=%s", exc)
        except Exception:
            LOGGER.exception("derivados_retention_failed")
        await asyncio.sleep(3540)


async def run() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    # httpx registra cada peticion a INFO: ~3,6 por segundo aqui (medido en la corrida de 143). Solo lo que falla.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # El guardian comun, ANTES del cerrojo y del pool. MINUTOS_TOPE de filas en memoria: el tope del guardian.
    guardia = Guardian(SERVICIO, topes={SERVICIO: MINUTOS_TOPE * 60.0}).arranca()
    try:
        await _corre(settings, guardia)
    finally:
        guardia.cierra()


async def _corre(settings: Any, guardia: Guardian) -> None:
    own = await acquire_service_lock(settings, SERVICIO)
    pool = await create_pool(settings, application_name="coinalyze-derivados", ownership=own)
    inicio = time.time()
    try:
        declarados = await declara_parada_anterior(pool, own, inicio)
        LOGGER.info("derivados_start sondeo_s=%s fila_s=%d parada_anterior_declarada=%d", SONDEO_S, FILA_S,
                    declarados)
    except BaseException:
        await pool.close()
        await own.close()
        raise
    cliente = httpx.AsyncClient(headers={"User-Agent": "coinalyze-derivados"})
    col = Colector(cliente, inicio)
    salud = {"avisos": 0, "avisos_fallidos": 0}
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    lock_monitor = asyncio.create_task(monitor_service_lock(own), name="service-lock")
    tareas = [
        *(asyncio.create_task(sondeo(col, v), name=v) for v in VENUES),
        asyncio.create_task(cortador(col), name="cortador"),
        asyncio.create_task(escritor(pool, own, col, guardia), name="escritor"),
        asyncio.create_task(relevo(pool, col, salud), name="relevo"),
        asyncio.create_task(latido(pool, own, col, salud), name="latido"),
        asyncio.create_task(poda(pool, own), name="poda"),
    ]
    try:
        await wait_for_stop_or_lock_loss(stop, lock_monitor, critical_tasks=tuple(tareas))
    finally:
        for tarea in tareas:
            tarea.cancel()
        lock_monitor.cancel()
        await asyncio.gather(*tareas, lock_monitor, return_exceptions=True)
        await cliente.aclose()
        try:
            await escribe(pool, own, col)  # lo pendiente; el proximo arranque declara lo que nadie leyo desde aqui
        except Exception:
            LOGGER.exception("derivados_drain_failed pendientes=%d", len(col.filas))
        await pool.close()
        await own.close()


if __name__ == "__main__":
    asyncio.run(run())

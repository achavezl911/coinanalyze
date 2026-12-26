"""VEL-3 · la vela de 1 minuto que el proveedor dio corta, corregida sola con las operaciones de la bolsa.

POR QUE. Al proveedor de `ohlcv` se le escapan operaciones. Las respuestas de los 40 minutos siguientes vienen igual de cortas y despues
nadie vuelve a preguntar: el minuto se queda asi para siempre. Del 2026-12-18 al 24, 12 velas en 4 minutos, las tres monedas a la vez, con
del 2 al 45 % del volumen de menos. El 24 a las 19:17Z la de ETH decia 1.600,028 y nuestras dos capturas oyeron las dos 2.216,33.

QUIEN Y CUANDO. Una tarea de la ingesta (app/ingest.py, en `extras`, fuera de critical_tasks), cada CADA_S. Vive ahi porque ohlcv tiene un solo
proceso que la escribe y su testigo (fenced_transaction) es el de la ingesta. Si va lenta, falla o la bolsa la frena, el ciclo de las velas,
su latido y las metricas siguen igual: no comparten nada mas que el pool.

QUE MIRA. Los minutos cerrados hace mas de FIRME y de menos de MIRA que estan guardados y nadie ha repuesto. Uno que FALTA no es suyo: es de
scripts/recupera_huecos.py. Es candidato el que dice menos de CORTA de lo que hubo:
  sin preguntar   lo que oyeron orderflow y scalp en ese minuto, si los dos lo oyeron entero (60 s, definitivo) y lo mismo (IGUALES). Es la
                  cuenta de K137, que condena por debajo del 99 %. En las horas que orderflow aun no ha sumado, de sus celdas.
  preguntando     si no, contra la vela publica de Binance: una peticion por moneda para todo el tramo. Lo ya comparado se recuerda en memoria;
                  un reinicio vuelve a compararlo, de una vez.

COMO CORRIGE. Con las ordenes agregadas de ese minuto (GET /fapi/v1/aggTrades: por hora para saber donde empieza, y despues por numero) y la misma
cuenta de los ocho campos que tools/archivo/repone_velas.py, que la toma de aqui (abre, suma, cierra). Solo escribe lo PROBADO:
  - los numeros van seguidos desde la ultima orden de antes del minuto hasta la primera de despues, y entre dos seguidas no faltan mas de SALTO
    operaciones sueltas (el agujero de la propia bolsa del 2026-10-27);
  - el volumen que suman es, a menos de CUADRA, el que oyeron las dos capturas o el de la vela publica.
Y CUANDO NO ESCRIBE, aunque este probado: si la guardada ya no es corta (el proveedor la corrigio antes), si ya no esta, si alguien la repuso
(tambien si se deshizo: un minuto se corrige solo UNA vez), o si no cabe en la nueva: a una vela a la que solo le faltan operaciones no le puede
sobrar maximo, minimo, volumen de compra o de venta, ni cuenta. Esa se cuenta (`contradicen`) y la dice K137.
Lo que no se puede probar no se escribe, se cuenta, y se vuelve a pedir a los 10 minutos, a los 20, a los 40... hasta que cumple MIRA.

QUE ESCRIBE. En una transaccion con testigo: la marca que deja repone_velas (data_gap, recovered, y dentro la fila de antes entera, la de 1min y
la de 5min, y las dos como quedan), la vela de 1min y la de 5min que la contiene, sumada otra vez (ohlcv.rollup_5m). La marca hace que la siguiente
respuesta del proveedor no la deshaga (ohlcv.UPSERT_SQL). Las de 4hour y daily no se tocan. Como se deshace una: docs/OPERATIONS.md.

LA CUOTA. Produccion, sus capturas y otras maquinas salen a internet por la misma direccion. Una peticion cada PAUSA_S, de una en una, y PESO_MAX
de peso en VENTANA_S; la cuenta esta en la base (external_api_rate_event) y sobrevive a un reinicio. Con un 403, 418 o 429 para PARADA_S, o lo
que diga Retry-After si es mas, y la parada tambien esta en la base. Sin clave, sin otra direccion y sin seguir redirecciones.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

import asyncpg
import httpx

from app import ratio_posiciones
from app.coinalyze import PostgresSlidingWindowRateLimiter
from app.config import FUTURES_PAIR_MAP, WS_SYMBOL_MAP
from app.datos import data_gap, ohlcv
from app.db import (
    ServiceOwnership,
    ServiceOwnershipLost,
    fenced_transaction,
    heartbeat,
    retira_latido,
)

LOGGER = logging.getLogger(__name__)

CADA_S, DESFASE_S = 600, 230  # a los 3:50, 13:50...: lejos del ciclo de las velas (+5 s), de las metricas (+15 s) y de las otras fuentes
FIRME, MIRA = timedelta(minutes=5), timedelta(hours=48)  # la bolsa no da por numero lo de hace mas de 48 h
CORTA = 0.995  # K137 condena por debajo de 0,99
IGUALES = 0.001  # CAPTURAS de K137
CUADRA = 0.0005
SALTO = 500  # el de scripts/orderflow_repone.py
FUENTE = "tools.archivo.repone_velas"  # la marca que ya entienden ohlcv.UPSERT_SQL, K04 y la propia orden
QUIEN = "app.vela_contraste"
RAZON = "corregida sola con las ordenes agregadas que da la bolsa, fila entera"

BOLSA = "https://fapi.binance.com"
ORDENES, VELAS = "/fapi/v1/aggTrades", "/fapi/v1/klines"
USER_AGENT = "CoinalyzeOperatorDashboard/1.5.0 (candle-check; contact: local-operator)"
PROVEEDOR = "binance_velas"  # su cuenta en external_api_rate_event
PESO_MAX, VENTANA_S = 300, 300.0
PESO_ORDENES = 20
PAUSA_S = 2.0
PLAZO_S = 10.0
TOPE_BYTES = 2 * 1024 * 1024  # 1.000 ordenes son 130 KB, y 1.500 velas, 270 KB
PARADA_S, PARADA_MAX_S = 1800.0, 7 * 86_400.0
PAGINA, PAGINAS_MAX = 1000, 120  # el minuto con mas ordenes de la muestra tiene 48.763
VELAS_MAX = 1500
ANTES_MS, DESPUES_MS = 2_000, 240_000

PASADA_S = 540.0  # pasado esto no se empieza otro minuto: el resto, a la siguiente
ESPERA = timedelta(minutes=10)
CERROJO_S = 1  # el ciclo de las velas espera 3 s (app/db.py): no cae ninguno por esperar a este
INTENTOS_ESCRIBE, ENTRE_INTENTOS_S = 3, 2.0

LATIDO, LATIDO_CADA_S, LATIDO_DESFASE_S = "ingest:velas", 120, 40
DESPIDE_S = 5.0

Clave = tuple[str, datetime]
Fila = tuple[float, float, float, float, float, float, int, int]  # open, high, low, close, volume, buy_volume, tx, btx
CAMPOS = ("open", "high", "low", "close", "volume", "buy_volume", "tx", "btx")


# ------------------------------------------------------------------------ la vela de unas ordenes agregadas (y la de repone_velas)
def abre(precio: float) -> list[Any]:
    return [precio, precio, precio, precio, [], [], 0, 0]


def suma(m: list[Any], precio: float, cantidad: float, compra: bool) -> None:
    """La siguiente orden del minuto, por su numero. `compra`: la agrede el comprador."""
    if precio > m[1]:
        m[1] = precio
    elif precio < m[2]:
        m[2] = precio
    m[3] = precio
    m[4].append(cantidad)
    m[6] += 1
    if compra:
        m[5].append(cantidad)
        m[7] += 1


def cierra(m: list[Any]) -> Fila:
    # ocho decimales: mas de los que publica la bolsa; la suma exacta de sus cantidades
    return (*m[:4], round(math.fsum(m[4]), 8), round(math.fsum(m[5]), 8), m[6], m[7])


# ----------------------------------------------------------------------------------------------------------------- la bolsa
class Frenada(Exception):
    """La bolsa pidio parar."""

    def __init__(self, estado: int, segundos: float) -> None:
        super().__init__(f"HTTP {estado}, parada de {segundos:.0f} s")
        self.segundos = segundos


class Enferma(Exception):
    """No contesta, o no contesta lo suyo: no se le pide nada mas en esta pasada."""


class SinProbar(Exception):
    """Contesta, pero lo que da no prueba el minuto."""


@dataclass(frozen=True)
class Orden:
    numero: int
    primera: int  # operaciones sueltas que junta, de la primera a la ultima
    ultima: int
    ms: int
    precio: float
    cantidad: float
    compra: bool


def _orden(x: Any) -> Orden:
    numero, primera, ultima, ms, vende = x["a"], x["f"], x["l"], x["T"], x["m"]
    if any(type(n) is not int or n < 0 for n in (numero, primera, ultima, ms)) or type(vende) is not bool:
        raise ValueError("un numero, una hora o un lado que no lo es")
    if type(x["p"]) is not str or type(x["q"]) is not str:
        raise ValueError("un precio o una cantidad que no viene en texto")
    precio, cantidad = float(x["p"]), float(x["q"])
    if not (0 < precio < math.inf and 0 < cantidad < math.inf):
        raise ValueError("un precio o una cantidad que no lo es")
    return Orden(numero, primera, ultima, ms, precio, cantidad, not vende)


def _vela(x: Any) -> tuple[int, float]:
    ms, volumen = x[0], float(x[5])
    if type(ms) is not int or ms < 0 or ms % 60_000 or type(x[5]) is not str or not 0 <= volumen < math.inf:
        raise ValueError("una vela que no lo es")
    return ms, volumen


def espera_pedida(cabecera: str | None, ahora: datetime) -> float:
    """Los segundos de una parada: los de Retry-After (segundos o fecha), nunca menos de PARADA_S. Ilegible, PARADA_S."""
    pedidos = 0.0
    if cabecera:
        try:
            pedidos = float(cabecera)
        except ValueError:
            try:
                fecha = parsedate_to_datetime(cabecera)
                pedidos = (fecha.replace(tzinfo=fecha.tzinfo or UTC) - ahora).total_seconds()
            except (ValueError, TypeError, OverflowError):
                pedidos = 0.0
    return min(max(pedidos, PARADA_S), PARADA_MAX_S) if math.isfinite(pedidos) else PARADA_S


def peso_velas(cuantas: int) -> int:
    return 1 if cuantas < 100 else 2 if cuantas < 500 else 5 if cuantas <= 1000 else 10


class Bolsa:
    """Las dos preguntas a la API publica de futuros de Binance, de una en una."""

    def __init__(self, limite: PostgresSlidingWindowRateLimiter) -> None:
        self.limite = limite
        self.cliente: httpx.AsyncClient | None = None
        self.siguiente = 0.0
        self.peticiones = self.peso = 0

    async def cierra(self) -> None:
        cliente, self.cliente = self.cliente, None
        if cliente is not None:
            await cliente.aclose()

    async def _pide(self, ruta: str, params: dict[str, Any], peso: int) -> list[Any]:
        await self.limite.acquire(peso)
        await asyncio.sleep(max(self.siguiente - time.monotonic(), 0.0))
        if self.cliente is None:  # sin proxy del entorno y sin comprimir: el tope de bytes es el de la respuesta entera
            self.cliente = httpx.AsyncClient(timeout=PLAZO_S, follow_redirects=False, trust_env=False, headers={
                "User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Encoding": "identity"})
        self.peticiones, self.peso = self.peticiones + 1, self.peso + peso
        try:
            async with asyncio.timeout(PLAZO_S), self.cliente.stream("GET", BOLSA + ruta, params=params) as r:
                if r.status_code in (403, 418, 429):
                    raise Frenada(r.status_code, espera_pedida(r.headers.get("Retry-After"), datetime.now(UTC)))
                if r.status_code != 200:
                    raise (Enferma if r.status_code >= 500 or r.status_code < 400 else SinProbar)(f"HTTP {r.status_code}")
                if r.headers.get("Content-Encoding", "identity") != "identity":
                    raise Enferma("contesto comprimido sin pedirselo")
                crudo = bytearray()
                async for trozo in r.aiter_raw():
                    crudo += trozo
                    if len(crudo) > TOPE_BYTES:
                        raise Enferma(f"contesto mas de {TOPE_BYTES} bytes")
            datos = json.loads(crudo)
        except (httpx.HTTPError, OSError, TimeoutError) as e:
            raise Enferma(f"no contesto entera ({type(e).__name__})") from e
        except (ValueError, RecursionError) as e:
            raise Enferma("contesto algo que no es JSON") from e
        finally:
            self.siguiente = time.monotonic() + PAUSA_S
        if not isinstance(datos, list):
            raise Enferma("contesto algo que no es una lista")
        return datos

    async def ordenes(self, par: str, **desde: int) -> list[Orden]:
        """Una pagina de ordenes agregadas, por su numero y sin repetir."""
        datos = await self._pide(ORDENES, {"symbol": par, **desde, "limit": PAGINA}, PESO_ORDENES)
        try:
            return sorted({o.numero: o for o in map(_orden, datos)}.values(), key=lambda o: o.numero)
        except (KeyError, TypeError, ValueError) as e:
            raise Enferma("contesto ordenes con otra forma") from e

    async def velas(self, par: str, desde_ms: int, cuantas: int) -> dict[int, float]:
        """ms del minuto -> volumen, de `cuantas` minutos seguidos."""
        datos = await self._pide(VELAS, {"symbol": par, "interval": "1m", "startTime": desde_ms,
                                         "endTime": desde_ms + cuantas * 60_000 - 1, "limit": cuantas}, peso_velas(cuantas))
        try:
            return dict(map(_vela, datos))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise Enferma("contesto velas con otra forma") from e


@dataclass(frozen=True)
class Lectura:
    fila: Fila
    antes: int  # el numero de la ultima orden de antes del minuto, y el de la primera de despues
    despues: int


async def lee_minuto(bolsa: Bolsa, par: str, ini: int) -> Lectura:
    """La vela de las ordenes de [ini, ini + 60 s), leidas sin que falte un numero desde la ultima de antes hasta la primera de despues. A una que
    no viene se la pide dos veces; si no llega, SinProbar."""
    fin, por_hora = ini + 60_000, {"startTime": ini - ANTES_MS, "endTime": ini + 60_000 + DESPUES_MS - 1}
    lote = await bolsa.ordenes(par, **por_hora) or await bolsa.ordenes(par, **por_hora)
    if not lote:
        raise SinProbar("la bolsa no da ninguna orden alrededor de ese minuto")
    m: list[Any] | None = None
    antes, despues = lote[0], None
    if antes.ms >= ini:  # nadie opero en los ANTES_MS de antes: la de antes, por su numero
        lote = await bolsa.ordenes(par, fromId=max(lote[0].numero - 1, 0))
        if not lote or lote[0].numero != antes.numero - 1 or lote[0].ms >= ini:
            raise SinProbar("la bolsa no da la orden de antes de ese minuto")
        antes = lote[0]
    base, pedida, veces = antes.numero, -1, 0
    for _ in range(PAGINAS_MAX):
        for o in lote:
            if m is None and o.ms < ini:  # lo de antes no cuenta: solo hace falta la ultima
                antes, base = o, o.numero
                continue
            if o.numero <= antes.numero:
                continue
            if o.numero != antes.numero + 1:
                break
            if despues is None and o.primera - antes.ultima - 1 > SALTO:
                raise SinProbar(f"entre la orden {antes.numero} y la {o.numero} faltan {o.primera - antes.ultima - 1} operaciones sueltas")
            antes = o
            if ini <= o.ms < fin:  # cada orden, por su hora: una de antes con el numero de una del minuto no es suya
                m = abre(o.precio) if m is None else m
                suma(m, o.precio, o.cantidad, o.compra)
            elif o.ms >= fin and despues is None:
                despues = o.numero
        if despues is not None:  # la pagina se acaba de leer: una del minuto con el numero de una de despues tambien es suya
            if m is None:
                raise SinProbar("la bolsa no tiene ninguna orden en ese minuto")
            return Lectura(cierra(m), base, despues)
        falta = antes.numero + 1
        veces = veces + 1 if falta == pedida else 0
        if veces == 2:
            raise SinProbar(f"la orden {falta}, pedida dos veces, no viene")
        pedida = falta
        lote = await bolsa.ordenes(par, fromId=falta)
    raise SinProbar(f"mas de {PAGINAS_MAX * PAGINA} ordenes en un minuto")


# ---------------------------------------------------------------------------------------------------------------- lo guardado
# Los minutos guardados de [$2, $3] que hay que mirar: los que las dos capturas oyeron enteros e iguales y dicen menos (`oido`), y los que no
# oyeron asi (NULL). Un minuto entero SIN ninguna operacion es una conexion muda antes que calma: tambien se pregunta. Las horas van como limite
# de cada tabla (particiones). Un minuto con la marca de una reposicion no sale nunca, tampoco si se deshizo.
MIRAR_SQL = """
SELECT * FROM (
  SELECT o.symbol, o.ts, o.volume::float8 AS volume,
         CASE WHEN abs(f.buy_vol_usd + f.sell_vol_usd - coalesce(m.usd, x.usd)) <= $6::float8 * coalesce(m.usd, x.usd)
              THEN coalesce(m.base, x.base) END AS oido
    FROM ohlcv o
    JOIN unnest($1::text[], $4::text[]) AS s(symbol, activo) ON s.symbol = o.symbol
    LEFT JOIN orderflow_cobertura c ON c.symbol = s.activo AND c.venue = 'binance_usdm' AND c.ts = o.ts AND c.segundos = 60 AND c.definitivo
                                   AND c.operaciones > 0 AND c.ts >= $2 AND c.ts <= $3
    LEFT JOIN futures_trades_agg f ON f.symbol = o.symbol AND f.exchange = 'binance' AND f.interval = '1min' AND f.ts = c.ts
                                  AND f.covered_seconds = 60 AND f.ts >= $2 AND f.ts <= $3
    LEFT JOIN LATERAL (SELECT (t.compra_base + t.venta_base)::float8 AS base, (t.compra_usd + t.venta_usd)::float8 AS usd
                         FROM orderflow_minuto t WHERE t.symbol = s.activo AND t.venue = 'binance_usdm' AND t.ts = f.ts
                          AND t.ts >= $2 AND t.ts <= $3) m ON true
    LEFT JOIN LATERAL (SELECT sum(z.compra_base + z.venta_base)::float8 AS base, sum(z.compra_usd + z.venta_usd)::float8 AS usd
                         FROM orderflow_celda z WHERE m.base IS NULL AND z.symbol = s.activo AND z.venue = 'binance_usdm' AND z.ts = f.ts
                          AND z.ts >= $2 AND z.ts <= $3
                       HAVING sum(z.compras + z.ventas) = c.operaciones) x ON true
   WHERE o.interval = '1min' AND o.ts >= $2 AND o.ts <= $3 AND o.ts = date_trunc('minute', o.ts)
     AND NOT EXISTS (SELECT 1 FROM data_gap g WHERE g.feed = 'ohlcv_1min' AND g.exchange = 'binance' AND g.market = 'perpetual'
                        AND g.symbol = o.symbol AND g.granularity = '1min' AND g.start_ts > o.ts - interval '24 hours'
                        AND g.start_ts <= o.ts AND g.end_ts > o.ts AND g.status = 'recovered' AND g.detection_source = $7)
) v WHERE oido IS NULL OR volume < $5::float8 * oido ORDER BY ts DESC, symbol"""

# La vela de 5min que puso repone_velas del fichero de la bolsa ya esta entera. La misma marca que miran ohlcv.UPSERT_SQL y quita().
REPUESTA_5M_SQL = """
SELECT EXISTS (SELECT 1 FROM data_gap g WHERE g.feed = 'ohlcv_5min' AND g.exchange = 'binance' AND g.market = 'perpetual' AND g.symbol = $1
   AND g.granularity = '5min' AND g.start_ts > $2::timestamptz - interval '24 hours' AND g.start_ts <= $2 AND g.end_ts > $2
   AND g.status = 'recovered' AND g.detection_source = $3)"""

GUARDADA_SQL = "SELECT o.*, to_jsonb(o)::text AS entera FROM ohlcv o WHERE o.symbol = $1 AND o.interval = $2 AND o.ts = $3"

CORREGIDAS_SQL = """
SELECT count(*) FROM data_gap WHERE status = 'recovered' AND detected_at > now() - interval '24 hours' AND feed = 'ohlcv_1min'
   AND detection_source = $1 AND recovery_metadata->'repone'->>'quien' = $2 AND NOT recovery_metadata->'repone' ? 'deshecha'"""


def cabe(vieja: Any, nueva: Any) -> bool:
    """Si a `vieja` solo le pueden faltar operaciones de `nueva`: nada suyo pasa de lo de ella (los volumenes, con el redondeo de sumar)."""
    v, n = {c: vieja[c] for c in CAMPOS}, {c: nueva[c] for c in CAMPOS}
    poco = 1e-6 * n["volume"]
    return (v["high"] <= n["high"] and v["low"] >= n["low"] and v["tx"] <= n["tx"] and v["btx"] <= n["btx"]
            and v["tx"] - v["btx"] <= n["tx"] - n["btx"] and v["volume"] <= n["volume"] + poco and v["buy_volume"] <= n["buy_volume"] + poco
            and v["volume"] - v["buy_volume"] <= n["volume"] - n["buy_volume"] + poco)


def _texto(fila: Any) -> str:
    return "/".join(f"{fila[c]:.12g}" for c in CAMPOS)


@dataclass
class Candidata:
    symbol: str
    ts: datetime
    guardado: float
    oido: float | None  # lo que oyeron las dos capturas, si lo oyeron entero e igual
    vela: float | None = None  # el volumen de la vela publica, si se pidio


@dataclass
class Cuenta:
    """Lo que hizo la ultima pasada, para el latido."""
    acabada: datetime | None = None
    pendientes: int = 0
    sin_probar: int = 0
    contradicen: int = 0
    corregidas: int = 0
    peticiones: int = 0
    peso: int = 0
    fallo: str = ""


@dataclass
class Espera:
    veces: int
    hasta: datetime
    por: str


class _YaRepuesta(Exception):
    """Otro acaba de reponer ese minuto: no se escribe nada."""


class _CincoMenor(Exception):
    """La de 5min sumada otra vez diria menos que la guardada: se queda como estaba."""


@dataclass
class Contraste:
    pool: asyncpg.Pool
    symbols: list[str]
    ownership: ServiceOwnership | None = None
    vistos: set[Clave] = field(default_factory=set)  # comparados con la vela publica, y bien
    esperas: dict[Clave, Espera] = field(default_factory=dict)
    cuenta: Cuenta = field(default_factory=Cuenta)

    def __post_init__(self) -> None:
        self.symbols = [s for s in self.symbols if s in FUTURES_PAIR_MAP]
        self.limite = PostgresSlidingWindowRateLimiter(
            self.pool, PESO_MAX, provider=PROVEEDOR, window_seconds=VENTANA_S, ownership=self.ownership)
        self.bolsa = Bolsa(self.limite)
        self.parada_hasta = 0.0  # monotonic: la de la base, si no se pudo guardar

    # ------------------------------------------------------------------------------------------------------- una pasada
    async def pasada(self) -> Cuenta:
        """Mira lo guardado, pregunta lo que no se sabe y corrige lo probado, lo mas nuevo primero."""
        empieza, ahora, cuenta = time.monotonic(), datetime.now(UTC), Cuenta()
        antes_de = (self.bolsa.peticiones, self.bolsa.peso)
        desde, hasta = ahora - MIRA, ahora - FIRME - timedelta(minutes=1)
        self.vistos = {k for k in self.vistos if k[1] >= desde}
        try:
            async with self.pool.acquire() as conn:
                filas = await conn.fetch(MIRAR_SQL, self.symbols, desde, hasta, [WS_SYMBOL_MAP[s] for s in self.symbols], CORTA, IGUALES, FUENTE)
            siguen = {(f["symbol"], f["ts"]) for f in filas}  # la que el proveedor o la orden arreglaron ya no espera nada
            self.esperas = {k: e for k, e in self.esperas.items() if k in siguen}
            cortas = [Candidata(f["symbol"], f["ts"], f["volume"], f["oido"]) for f in filas if f["oido"] is not None]
            cuenta.pendientes = len(cortas)
            if await self.quedan_parada() > 0:
                return cuenta
            sin_oir = [f for f in filas if f["oido"] is None and (f["symbol"], f["ts"]) not in self.vistos]
            cortas += await self._contra_la_bolsa(sin_oir, ahora)
            cuenta.pendientes = len(cortas)
            for c in sorted(cortas, key=lambda c: (-c.ts.timestamp(), c.symbol)):
                if time.monotonic() - empieza > PASADA_S:
                    break
                if self._espera(c.symbol, c.ts, ahora):
                    continue
                try:
                    hecho = await self._corrige(c)
                except SinProbar as e:
                    self._aplaza([(c.symbol, c.ts)], str(e))
                    continue
                except Enferma as e:
                    self._aplaza([(c.symbol, c.ts)], str(e))
                    raise
                cuenta.corregidas += hecho
                cuenta.pendientes -= hecho
        except Enferma as e:
            cuenta.fallo = str(e)
            LOGGER.warning("vela_contraste_sin_bolsa error=%s", e)
        except Frenada as e:
            cuenta.fallo = str(e)
            await self._para(e)
        finally:
            await self.bolsa.cierra()
            cuenta.sin_probar = len(self.esperas)
            cuenta.contradicen = sum(e.por.startswith("no cabe") for e in self.esperas.values())
            cuenta.peticiones, cuenta.peso = (b - a for a, b in zip(antes_de, (self.bolsa.peticiones, self.bolsa.peso), strict=True))
            cuenta.acabada = datetime.now(UTC)
            self.cuenta = cuenta
        return cuenta

    async def _contra_la_bolsa(self, filas: list[Any], ahora: datetime) -> list[Candidata]:
        """Los que no oyeron las dos capturas, contra la vela publica: una peticion por moneda para todo su tramo."""
        cortas = []
        for symbol in self.symbols:
            suyas = {f["ts"]: f["volume"] for f in filas if f["symbol"] == symbol and not self._espera(symbol, f["ts"], ahora)}
            while suyas:
                primero = min(suyas)
                tramo = {t: v for t, v in suyas.items() if t < primero + timedelta(minutes=VELAS_MAX)}
                suyas = {t: v for t, v in suyas.items() if t not in tramo}
                try:
                    velas = await self.bolsa.velas(FUTURES_PAIR_MAP[symbol], _ms(primero), (_ms(max(tramo)) - _ms(primero)) // 60_000 + 1)
                except (SinProbar, Enferma) as e:
                    self._aplaza([(symbol, t) for t in tramo], str(e))
                    if isinstance(e, Enferma):
                        raise
                    continue
                for t, volumen in tramo.items():
                    vela = velas.get(_ms(t))
                    if vela is None:
                        self._aplaza([(symbol, t)], "la bolsa no da su vela publica")
                    elif volumen < CORTA * vela:
                        cortas.append(Candidata(symbol, t, volumen, None, vela))
                    else:
                        self.vistos.add((symbol, t))
                        self.esperas.pop((symbol, t), None)
        return cortas

    def _espera(self, symbol: str, ts: datetime, ahora: datetime) -> bool:
        espera = self.esperas.get((symbol, ts))
        return espera is not None and espera.hasta > ahora

    def _aplaza(self, claves: list[Clave], por: str) -> None:
        """10 minutos, 20, 40... Cada fallo, y no cada pasada, dobla la espera de su minuto."""
        for clave in claves:
            veces = self.esperas[clave].veces + 1 if clave in self.esperas else 1
            # la pasada va cada CADA_S: un minuto menos, para que la siguiente que le toca no llegue unos segundos antes de tiempo
            self.esperas[clave] = Espera(veces, datetime.now(UTC) + ESPERA * 2 ** (veces - 1) - timedelta(minutes=1), por)
        LOGGER.info("vela_sin_probar minutos=%d desde=%s@%s motivo=%s", len(claves), claves[0][0], f"{claves[0][1]:%Y-%m-%dT%H:%MZ}", por)

    # ----------------------------------------------------------------------------------------------------------- un minuto
    async def _corrige(self, c: Candidata) -> bool:
        """Si la vela de `c` quedo corregida."""
        par = FUTURES_PAIR_MAP[c.symbol]
        leido = await lee_minuto(self.bolsa, par, _ms(c.ts))
        volumen = leido.fila[4]
        if c.oido is None and c.guardado >= CORTA * volumen:
            # la vela publica reparte entre dos minutos la orden que cae en el cambio, y la guardada no: contra las ordenes no es corta
            self.vistos.add((c.symbol, c.ts))
            self.esperas.pop((c.symbol, c.ts), None)
            return False
        if c.oido is not None and abs(volumen - c.oido) <= CUADRA * c.oido:
            prueba = {"capturas": c.oido}
        else:
            if c.vela is None:
                c.vela = (await self.bolsa.velas(par, _ms(c.ts), 1)).get(_ms(c.ts))
            if c.vela is None or abs(volumen - c.vela) > CUADRA * c.vela:
                raise SinProbar(f"las ordenes suman {volumen:.10g}, la vela publica dice {c.vela} y las capturas {c.oido}")
            prueba = {"vela_publica": c.vela}
        for intento in range(1, INTENTOS_ESCRIBE + 1):
            try:
                return await self._escribe(c, leido, prueba)
            except asyncpg.LockNotAvailableError:
                if intento < INTENTOS_ESCRIBE:
                    await asyncio.sleep(ENTRE_INTENTOS_S)
        raise SinProbar("la tabla estaba ocupada")

    async def _escribe(self, c: Candidata, leido: Lectura, prueba: dict[str, float]) -> bool:
        """La marca, la vela de 1min y la de 5min que la contiene, todo o nada. Lo guardado se vuelve a leer con la tabla cerrada a otros: el
        proveedor, otra pasada o repone_velas pueden haber llegado antes."""
        nueva = dict(zip(CAMPOS, leido.fila, strict=True))
        cinco = c.ts.replace(minute=c.ts.minute - c.ts.minute % 5)
        async with self.pool.acquire() as conn:
            async with fenced_transaction(conn, self.ownership):
                await conn.execute(f"SET LOCAL lock_timeout = '{CERROJO_S}s'")
                await ohlcv.cerrojo(conn)
                vieja = await conn.fetchrow(GUARDADA_SQL, c.symbol, "1min", c.ts)
                if vieja is None or vieja["volume"] >= CORTA * nueva["volume"]:
                    self.esperas.pop((c.symbol, c.ts), None)
                    return False
                if not cabe(vieja, nueva):
                    raise SinProbar(f"no cabe en la de la bolsa: {_texto(vieja)} contra {_texto(nueva)}")
                vieja_5m = await conn.fetchrow(GUARDADA_SQL, c.symbol, "5min", cinco)
                meta = {"lote": QUIEN, "quien": QUIEN, "fuente": BOLSA + ORDENES, "ordenes": [leido.antes, leido.despues], "prueba": prueba,
                        "antes": {"1min": json.loads(vieja["entera"]), "5min": json.loads(vieja_5m["entera"]) if vieja_5m else None}}
                try:
                    async with conn.transaction():
                        await ohlcv.repone(conn, [(c.ts, c.symbol, "1min", *leido.fila)])
                        await self._suma_la_de_cinco(conn, c.symbol, cinco, vieja_5m)
                        # Lo que deja, para que al deshacer se sepa que sigue siendo lo suyo (VEL3-N10).
                        quedan = {k: await conn.fetchrow(GUARDADA_SQL, c.symbol, k, t) for k, t in (("1min", c.ts), ("5min", cinco))}
                        meta["puesto"] = {k: {x: f[x] for x in CAMPOS} if f else None for k, f in quedan.items()}
                        if not await data_gap.marca_velas(conn, "ohlcv_1min", c.symbol, "1min", c.ts, c.ts + timedelta(minutes=1), FUENTE,
                                                          json.dumps(meta), RAZON):
                            raise _YaRepuesta
                except _YaRepuesta:
                    return False
        self.esperas.pop((c.symbol, c.ts), None)
        LOGGER.info("vela_corregida symbol=%s minuto=%s antes=%s despues=%s prueba=%s", c.symbol, f"{c.ts:%Y-%m-%dT%H:%MZ}", _texto(vieja),
                    _texto(nueva), next(iter(prueba)))
        return True

    async def _suma_la_de_cinco(self, conn: Any, symbol: str, cinco: datetime, vieja: Any) -> None:
        """La de 5min, de sus cinco minutos guardados. Sin los cinco se queda como estaba; si diria menos que ahora, tambien; y la que puso
        repone_velas del fichero no se toca: ya esta entera, y su lote no se deja deshacer si cambia un solo byte."""
        if await conn.fetchval(REPUESTA_5M_SQL, symbol, cinco, FUENTE):
            return
        try:
            async with conn.transaction():
                await ohlcv.rollup_5m(conn, [symbol], int(cinco.timestamp()), int(cinco.timestamp()) + 299, False)
                if vieja is not None and not cabe(vieja, await conn.fetchrow(GUARDADA_SQL, symbol, "5min", cinco)):
                    raise _CincoMenor
        except _CincoMenor:
            LOGGER.warning("vela_de_cinco_sin_tocar symbol=%s tramo=%s", symbol, f"{cinco:%Y-%m-%dT%H:%MZ}")

    # ---------------------------------------------------------------------------------------------------- la parada y el latido
    async def quedan_parada(self) -> float:
        """Los segundos que faltan para poder preguntar: la parada de esta pasada, en memoria y en la base, y la que la misma bolsa le pidio a
        ratio_posiciones, que sale por la misma direccion."""
        paradas = [0.0, self.parada_hasta - time.monotonic(), ratio_posiciones._pausa_hasta - time.monotonic()]
        if (guardada := await self.limite.quedan_frenado()) is not None:
            paradas.append(guardada)
        return max(paradas)

    async def _para(self, e: Frenada) -> None:
        self.parada_hasta = time.monotonic() + e.segundos
        LOGGER.warning("vela_contraste_parada %s: no se le pide nada a la bolsa hasta %s", e,
                       f"{datetime.now(UTC) + timedelta(seconds=e.segundos):%Y-%m-%dT%H:%MZ}")
        await self.limite.frena(e.segundos)

    async def pasada_segura(self) -> None:
        """La pasada para run_aligned_feed: lo que falle se dice y se intenta en la siguiente."""
        try:
            await self.pasada()
        except ServiceOwnershipLost:
            raise
        except Exception as e:
            self.cuenta.fallo = type(e).__name__
            LOGGER.exception("vela_contraste_failed")

    async def late(self) -> None:
        """`ingest:velas`, siempre `ok`: healthz juzga todas las filas de latido y cualquier otra palabra seria un mensaje del vigia. Lo que hay
        que saber va en su texto; si queda una vela mal, la dice K137."""
        try:
            parada, c = await self.quedan_parada(), self.cuenta
            async with self.pool.acquire() as conn:
                corregidas = await conn.fetchval(CORREGIDAS_SQL, FUENTE, QUIEN)
                partes = [f"corregidas_24h={corregidas}", f"pendientes={c.pendientes}", f"sin_probar={c.sin_probar}", f"contradicen={c.contradicen}",
                          f"ultima_pasada={c.acabada:%H:%M}Z peticiones={c.peticiones} peso={c.peso}" if c.acabada else "ultima_pasada=ninguna"]
                if parada > 0:
                    partes.append(f"parada hasta {datetime.now(UTC) + timedelta(seconds=parada):%m-%d %H:%M}Z: la bolsa pidio parar")
                if c.fallo:
                    partes.append(f"fallo={c.fallo}")
                async with fenced_transaction(conn, self.ownership):
                    await heartbeat(conn, LATIDO, detail=" ".join(partes)[:500])
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("vela_contraste_latido_failed")


async def despide(pool: asyncpg.Pool, ownership: ServiceOwnership | None) -> None:
    """Quita el latido al parar. Solo lo escribe esta version: si detras arranca la anterior, la fila se quedaria vieja para siempre y healthz
    diria degraded sin que nadie la pudiera curar."""
    try:
        async with asyncio.timeout(DESPIDE_S), pool.acquire() as conn, fenced_transaction(conn, ownership):
            await retira_latido(conn, LATIDO)
    except Exception as e:
        LOGGER.warning("vela_contraste_latido_sin_retirar error=%s", type(e).__name__)


def _ms(t: datetime) -> int:
    return int(t.timestamp()) * 1000

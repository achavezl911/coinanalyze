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
CAP-9: tampoco si una de las dos de Binance trae una hora de mas de OI_ATRAS_S (OI_ATRAS_TRIM_S en un trimestral) antes que la
otra: su motor contesta pero ya no actualiza ese dato. Lo dice la HORA del dato, no que la cifra se repita. Sin hora no hay muestra.

UNA FILA por serie como mucho cada FILA_S, con su ultima muestra, SOLO si la muestra es nueva desde la fila anterior y
algun valor cambio: un valor que no cambio no da otra fila. Las dos horas de la fila dicen cosas distintas (REV-3): `ts`, cuando
cambio; `recibido`, la ultima vez que la bolsa contesto con esos valores. Si contesta lo mismo, solo se mueve `recibido` de esa
fila: sin eso, una bolsa sana y quieta mas de VIEJO_S salia `viejo`. Son como mucho las mismas escrituras: una por serie y corte.
oi_base en monedas
del activo (Bybit: openInterest, el de su /v5/market/open-interest); oi_usd = oi_base x marca en centimos, en los dos
venues (en Bybit casa con su openInterestValue).

VENUE CAIDO: la edad de una serie es lo que va desde que se recibio su ultima muestra. Pasado VIEJO_S la serie esta
`viejo` (el latido sale degradado y la ruta lo dice); pasado HUECO_S se declara en data_gap desde esa recepcion y el
hueco se alarga mientras dure; al volver, se cierra en la recepcion de la primera muestra nueva. Una interrupcion que
empieza y acaba entre dos cortes se declara igual, al llegar esa muestra (L44). Nunca se repite una fila.

LOS MOTIVOS DE UN HUECO (LG2-U): la fila guarda en recovery_metadata.motivos todos los que tuvo, en orden y con sus segundos:
[[25.0, "Rota: ..."], [600.2, "HTTPStatusError: ..."]]. Cada lectura fallida explica el rato que va de la anterior a ella, y como
mucho paso_s: lo que pase de ahi es que nadie pregunto (RV.SIN_PEDIR: el proceso parado). Una lectura buena los borra: el motivo
de un fallo que ya paso no es el del hueco siguiente. detection_reason sigue llevando el primero, como siempre.

TRIMESTRALES (L68): marca, indice y OI del contrato vigente y del siguiente de cada activo (Binance USD-M; Bybit lineal
e inverso), una vez por minuto, en la misma tabla con el simbolo del venue (BTCUSDT_260327) y sin funding (NULL: no
tienen). Van aparte de los perpetuos en todo: colector, cliente HTTP, tarea, plazos, transaccion y latido
(SERVICIO_TRIM); no salen por el NOTIFY. Que contratos hay lo dice la lista del venue, leida al arrancar, cada hora y
al vencer uno. Al vencer, el vigente deja de pedirse y el siguiente, que ya se leia, pasa a serlo. Uno que falta en la
lista antes de su fecha se sigue pidiendo y el latido lo dice.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import signal
import time
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import asyncpg
import httpx

from app import conexiones
from app import respuestas_venue as RV
from app.config import get_settings
from app.datos import data_gap as DG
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
# CAP-9: lo mas que el OI puede ir por detras de su marca, por las horas de Binance. En 24 h de 140 el OI de los perpetuos cambia cada ~5 s y
# nunca paso de 14 s quieto, y su hora va 5-6 s por detras de la respuesta: 20 s es lo peor visto y aqui caben tres veces. La hora del OI
# de Binance es la de la ultima operacion del contrato mas 5 s (medido el 2026-12-25), y en un trimestral se para con todo sano: en diez
# contratos de BTC y ETH (19,3 millones de operaciones, 2025-09 a 2026-12) hubo 69 ratos de mas de 30 min sin ninguna, casi todos en
# fin de semana, y el peor fue de 7.258 s: en tres horas caben todos. Un motor parado lo dice antes el perpetuo de su moneda. La marca se
# calcula cada segundo, opere alguien o no.
OI_ATRAS_S, OI_ATRAS_TRIM_S, MARCA_ATRAS_S = 60.0, 10_800.0, 60.0
AVISO_S = 1.0  # como mucho un NOTIFY por serie y segundo
TIMEOUT_S = 3.0
FRENO_S = 60.0  # un «pides de mas» o un veto (RV.TABLA) para el venue entero este tiempo (o el Retry-After si lo da)
MINUTOS_TOPE = 30  # filas sin escribir que se guardan en memoria si la base no acepta; las demas se declaran
PENDIENTES_TOPE = MINUTOS_TOPE * 60 // FILA_S * len(ACTIVOS) * len(VENUES)
CENTIMO = Decimal("0.01")
BINANCE = "https://fapi.binance.com"
BYBIT = "https://api.bybit.com"

# Los trimestrales (L68)
SERVICIO_TRIM = "derivados:trimestrales"  # informativo en /api/healthz por su prefijo, como los perpetuos
VENUES_TRIM = ("binance_usdm", "bybit_linear", "bybit_inverse")
POR_GRUPO = 2  # el vigente y el siguiente
SONDEO_TRIM_S = 60.0
DESFASE_TRIM_S = 31.0  # segundo impar y fuera del multiplo de 5: ni con un sondeo de los perpetuos ni con su corte
HUECO_TRIM_S = 150.0  # dos muestras seguidas perdidas; una sola deja 120 s
LISTA_S = 3600.0
PLAZO_TRIM_S = 10.0  # un contrato entero (sus dos peticiones en Binance), aunque la respuesta gotee
PLAZO_LISTA_S = 20.0
PLAZO_BASE_S = 10.0  # la escritura y el latido, cada uno: con los cuatro plazos, una vuelta cabe en su minuto
PENDIENTES_TOPE_TRIM = 720
FECHA_MIN_MS, FECHA_MAX_MS = 1_577_836_800_000, 4_102_444_800_000  # 2020 y 2100: segundos o microsegundos no pasan
SIMBOLO_TRIM = re.compile(r"(BTC|ETH|SOL)[A-Z0-9_-]{1,36}")  # el CHECK de la tabla, sin el perpetuo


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
    funding_previsto: Decimal | None  # None en un trimestral: no tiene funding
    funding_proximo_ms: int | None

    @property
    def oi_usd(self) -> Decimal:
        return (self.oi_base * self.marca).quantize(CENTIMO)

    def valores(self) -> tuple[Any, ...]:
        return self.oi_base, self.marca, self.indice, self.funding_previsto, self.funding_proximo_ms

    def fila(self) -> tuple[Any, ...]:
        return (_dt(self.ts_ms), datetime.fromtimestamp(self.recibido, UTC), self.venue, self.symbol, self.oi_base,
                self.oi_usd, self.marca, self.indice, self.funding_previsto,
                None if self.funding_proximo_ms is None else _dt(self.funding_proximo_ms))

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


def _hora(oi: dict[str, Any], prima: dict[str, Any], tope_s: float) -> int:
    """La ts de la muestra: la mas reciente de las dos, si ninguna es de otro momento. El texto no lleva los segundos: con ellos cada
    lectura seria un motivo distinto y los de un hueco no se juntarian (RV.suma_motivo)."""
    t_oi, t_marca = _ms(oi, "time"), _ms(prima, "time")
    if t_marca - t_oi > tope_s * 1000:
        raise Rota(f"el OI de la respuesta es de mas de {tope_s:.0f} s antes que su marca")
    if t_oi - t_marca > MARCA_ATRAS_S * 1000:
        raise Rota(f"la marca de la respuesta es de mas de {MARCA_ATRAS_S:.0f} s antes que su OI")
    return max(t_oi, t_marca)


def binance(oi: Any, prima: Any, activo: str, recibido: float) -> Muestra:
    """openInterest + premiumIndex de UN simbolo, de la misma vuelta."""
    oi, prima = _dict(oi, "openInterest"), _dict(prima, "premiumIndex")
    for x in (oi, prima):
        if x.get("symbol") != PAR[activo]:
            raise Rota(f"symbol {x.get('symbol')!r}, se esperaba {PAR[activo]}")
    return Muestra("binance_usdm", activo, _hora(oi, prima, OI_ATRAS_S), recibido,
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


@dataclass(frozen=True)
class Contrato:
    venue: str
    symbol: str
    activo: str
    liquidacion: str  # la moneda en que se liquida: USDT, USDC o el propio activo
    vence_ms: int

    @property
    def clave(self) -> tuple[str, str]:
        return self.venue, self.symbol


def _contrato(venue: str, x: dict[str, Any], activo: str, liquidacion: str, campo_fecha: str) -> Contrato:
    symbol, vence_ms = x.get("symbol"), _ms(x, campo_fecha)
    if not isinstance(symbol, str) or not SIMBOLO_TRIM.fullmatch(symbol) or not symbol.startswith(activo):
        raise Rota("symbol no reconocido")
    if not FECHA_MIN_MS <= vence_ms <= FECHA_MAX_MS:
        raise Rota(f"{campo_fecha}: {vence_ms} no es una fecha en ms")
    return Contrato(venue, symbol, activo, str(x.get(liquidacion)), vence_ms)


def lista_binance(resp: Any) -> tuple[list[Contrato], list[str]]:
    """exchangeInfo -> los trimestrales en negociacion de ACTIVOS y lo que no se entendio de ellos."""
    simbolos = _dict(resp, "exchangeInfo").get("symbols")
    if not isinstance(simbolos, list) or not simbolos:
        raise Rota("symbols: se esperaba la lista de contratos")
    buenos, malos = [], []
    for x in simbolos:
        if (not isinstance(x, dict) or x.get("contractType") not in ("CURRENT_QUARTER", "NEXT_QUARTER")
                or x.get("baseAsset") not in ACTIVOS or x.get("status") != "TRADING"):
            continue
        try:
            buenos.append(_contrato("binance_usdm", x, x["baseAsset"], "marginAsset", "deliveryDate"))
        except Rota as exc:
            malos.append(f"{x.get('symbol')}: {exc}"[:120])
    return buenos, malos


def lista_bybit(resp: Any, venue: str) -> tuple[list[Contrato], list[str]]:
    """instruments-info de una categoria -> sus trimestrales en negociacion. Bybit no dice cual es trimestral (tambien
    lista semanales y mensuales): lo es el ultimo que vence en los siete ultimos dias de marzo, junio, septiembre o
    diciembre."""
    resp = _dict(resp, "instruments-info")
    if resp.get("retCode") != 0:
        raise Rota(f"retCode {resp.get('retCode')!r}: {str(resp.get('retMsg'))[:80]}")
    resultado = _dict(resp.get("result"), "result")
    lista = resultado.get("list")
    if not isinstance(lista, list):
        raise Rota("list: se esperaba la lista de contratos")
    if resultado.get("nextPageCursor") and len(lista) >= 1000:
        raise Rota("list: la lista no cabe en una pagina")
    tipo = {"bybit_linear": "LinearFutures", "bybit_inverse": "InverseFutures"}[venue]
    trimestre: dict[tuple[str, str, int, int], Contrato] = {}
    malos = []
    for x in lista:
        if (not isinstance(x, dict) or x.get("contractType") != tipo or x.get("baseCoin") not in ACTIVOS
                or x.get("status") != "Trading"):
            continue
        try:
            c = _contrato(venue, x, x["baseCoin"], "settleCoin", "deliveryTime")
        except Rota as exc:
            malos.append(f"{x.get('symbol')}: {exc}"[:120])
            continue
        vence = _dt(c.vence_ms)
        if vence.month % 3 == 0 and (vence + timedelta(days=7)).month != vence.month:
            k = (c.activo, c.liquidacion, vence.year, vence.month)
            if k not in trimestre or trimestre[k].vence_ms < c.vence_ms:
                trimestre[k] = c
    return list(trimestre.values()), malos


def _de_contrato(c: Contrato, ts_ms: int, recibido: float, oi_base: Decimal, precios: dict[str, Any]) -> Muestra:
    if ts_ms >= c.vence_ms:
        raise Rota("respuesta posterior al vencimiento")
    return Muestra(c.venue, c.symbol, ts_ms, recibido, oi_base, _num(precios, "markPrice", Decimal(0), True),
                   _num(precios, "indexPrice", Decimal(0), True), None, None)


def binance_contrato(oi: Any, prima: Any, c: Contrato, recibido: float) -> Muestra:
    """Las mismas dos respuestas que binance(), de un trimestral: su funding viene vacio y no se lee."""
    oi, prima = _dict(oi, "openInterest"), _dict(prima, "premiumIndex")
    for x in (oi, prima):
        if x.get("symbol") != c.symbol:
            raise Rota(f"symbol {x.get('symbol')!r}, se esperaba {c.symbol}")
    return _de_contrato(c, _hora(oi, prima, OI_ATRAS_TRIM_S), recibido,
                        _num(oi, "openInterest", Decimal(0)), prima)


def bybit_contrato(resp: Any, c: Contrato, recibido: float) -> Muestra:
    """tickers de un trimestral. En el inverso openInterest viene en USD: oi_base es ese importe entre la marca."""
    resp = _dict(resp, "tickers")
    if resp.get("retCode") != 0:
        raise Rota(f"retCode {resp.get('retCode')!r}: {str(resp.get('retMsg'))[:80]}")
    lista = _dict(resp.get("result"), "result").get("list")
    if not isinstance(lista, list) or len(lista) != 1:
        raise Rota("list: se esperaba un ticker")
    t = _dict(lista[0], "ticker")
    if t.get("symbol") != c.symbol:
        raise Rota(f"symbol {t.get('symbol')!r}, se esperaba {c.symbol}")
    oi = _num(t, "openInterest", Decimal(0))
    if c.venue == "bybit_inverse":
        oi = (oi / _num(t, "markPrice", Decimal(0), True)).quantize(Decimal("1E-8"))
    return _de_contrato(c, _ms(resp, "time"), recibido, oi, t)


# --------------------------------------------------------------------------------------------- el colector
@dataclass
class Serie:
    venue: str
    symbol: str
    inicio: float  # desde cuando se pide: de ahi cuenta su edad mientras no llegue la primera muestra
    muestra: Muestra | None = None
    cortada: Muestra | None = None  # la ultima muestra que paso por un corte
    escrita: Muestra | None = None  # la de la ultima fila: sus valores y cuando cambiaron
    avisada: Muestra | None = None
    aviso_t: float = float("-inf")
    hueco_desde: float | None = None
    fallos: int = 0
    motivo: str = ""  # el del ultimo fallo desde la ultima lectura buena; vacio si no hubo ninguno
    motivos: list[list[Any]] = field(default_factory=list)  # [[segundos, motivo], ...] desde esa lectura buena
    contado: float | None = None  # hasta cuando explican los motivos; None: aun no fallo ninguna

    @property
    def ultima(self) -> float:
        return self.muestra.recibido if self.muestra is not None else self.inicio


class Frena(Exception):
    def __init__(self, segundos: float, que: str = "") -> None:
        super().__init__(f"frena {segundos:.0f} s" + (f": {que}" if que else ""))
        self.segundos = segundos


class Colector:
    """El estado de las 6 series y lo pendiente de escribir. Sin reloj propio: cada paso recibe `ahora` (P7)."""

    viejo_s, hueco_s, fila_s, tope = VIEJO_S, HUECO_S, float(FILA_S), PENDIENTES_TOPE
    mercado, granularidad = "perp", "5s"  # los de sus filas de data_gap
    paso_s = 15.0  # lo mas que tarda en fallar una lectura desde la anterior: el sondeo mas lento (5 s) y sus plazos (TIMEOUT_S)

    def __init__(self, cliente: httpx.AsyncClient, inicio: float, *, binance_url: str = BINANCE,
                 bybit_url: str = BYBIT) -> None:
        self.cliente = cliente
        self.inicio = inicio
        self.binance_url, self.bybit_url = binance_url, bybit_url
        self.series = {(v, a): Serie(v, a, inicio) for v in VENUES for a in ACTIVOS}
        self.filas: list[tuple[Any, ...]] = []
        # (venue, activo, desde) -> (hasta, evidencia, motivo): los huecos por declarar o alargar
        self.huecos: dict[tuple[str, str, float], tuple[float, str, str]] = {}
        self.motivos: dict[tuple[str, str, float], list[list[Any]]] = {}  # los de cada hueco de `huecos`
        self.frena: dict[str, float] = dict.fromkeys(VENUES, 0.0)
        self.frenado_en: dict[str, float] = {}  # venue -> cuando se freno
        self.causa: dict[str, str] = {}  # venue -> lo que respondio cuando se freno
        self.escritas = 0
        self.descartadas = 0

    def _pon_freno(self, venue: str, ahora: float, exc: Frena) -> None:
        self.frenado_en[venue], self.frena[venue], self.causa[venue] = ahora, ahora + exc.segundos, str(exc)

    def _reloj_atras(self, ahora: float) -> None:
        """CAP-9: el freno se mide con el reloj de pared. Si ahora es antes de cuando se puso, el reloj retrocedio y el freno se va con el:
        sin esto, un paso de una hora dejaba la fuente una hora mas sin pedir."""
        for venue, puesto in self.frenado_en.items():
            if ahora < puesto:
                self.frena[venue] -= puesto - ahora
                self.frenado_en[venue] = ahora

    async def _json(self, url: str, params: dict[str, str], limite: float = TIMEOUT_S) -> Any:
        r = await self.cliente.get(url, params=params, timeout=limite)
        casa = "binance" if url.startswith(self.binance_url) else "bybit"
        if RV.frena(casa, http=r.status_code):
            espera = r.headers.get("Retry-After", "")
            raise Frena(float(espera) if espera.isdigit() else FRENO_S, f"HTTP {r.status_code}")
        r.raise_for_status()
        cuerpo = r.json()
        if isinstance(cuerpo, dict) and RV.frena(casa, retcode=cuerpo.get("retCode")):
            raise Frena(FRENO_S, f"retCode {cuerpo['retCode']}")
        return cuerpo

    async def _oi_y_prima(self, par: str) -> tuple[Any, Any]:
        oi, prima = await asyncio.gather(
            self._json(f"{self.binance_url}/fapi/v1/openInterest", {"symbol": par}),
            self._json(f"{self.binance_url}/fapi/v1/premiumIndex", {"symbol": par}))
        return oi, prima

    async def _ticker(self, categoria: str, par: str) -> Any:
        return await self._json(f"{self.bybit_url}/v5/market/tickers", {"category": categoria, "symbol": par})

    async def _pide(self, venue: str, activo: str, reloj: Any) -> Muestra:
        if venue == "binance_usdm":
            oi, prima = await self._oi_y_prima(PAR[activo])
            return binance(oi, prima, activo, reloj())
        return bybit(await self._ticker("linear", PAR[activo]), activo, reloj())

    async def _uno(self, venue: str, activo: str, reloj: Any) -> None:
        s = self.series[(venue, activo)]
        try:
            m = await self._pide(venue, activo, reloj)
        except Frena as exc:
            self._pon_freno(venue, reloj(), exc)
            s.fallos += 1
            self._anota(s, reloj(), str(exc))
            return
        except (httpx.HTTPError, ValueError) as exc:  # Rota y el JSON roto son ValueError
            s.fallos += 1
            self._anota(s, reloj(), f"{type(exc).__name__}: {exc}"[:160])
            return
        if s.muestra is None or m.ts_ms >= s.muestra.ts_ms:
            self._recibe(s, m)
        else:  # una respuesta mas vieja que la que ya hay no entra
            self._anota(s, reloj(), "la respuesta trae una hora anterior a la que ya hay")

    def _anota(self, s: Serie, t: float, motivo: str) -> None:
        """Una lectura que no dio muestra en `t`: su motivo es el del rato desde la anterior, hasta paso_s."""
        rato = t - (s.ultima if s.contado is None else s.contado)
        RV.suma_motivo(s.venue, s.motivos, rato - self.paso_s, RV.SIN_PEDIR)
        RV.suma_motivo(s.venue, s.motivos, min(rato, self.paso_s), motivo)
        s.motivo, s.contado = motivo, t

    def _declara(self, s: Serie, desde: float, hasta: float, como: str) -> None:
        """El hueco de `desde` a `hasta` con todos sus motivos. Lo que va de la ultima lectura fallida a `hasta` es aun de su
        motivo, hasta paso_s; lo demas, y todo si no fallo ninguna, es que nadie pregunto."""
        motivos = [list(m) for m in s.motivos]
        rato = hasta - (s.ultima if s.contado is None else s.contado)
        suyo = 0.0 if s.contado is None else min(rato, self.paso_s)
        RV.suma_motivo(s.venue, motivos, suyo, s.motivo)
        RV.suma_motivo(s.venue, motivos, rato - suyo, RV.SIN_PEDIR)
        k = (s.venue, s.symbol, desde)
        self.huecos[k] = (hasta, "source_failure",
                          f"derivados: {s.venue} {s.symbol} sin muestra nueva{como} ({s.motivo or 'sin motivo'})")
        self.motivos[k] = [[round(segundos, 3), motivo] for segundos, motivo in motivos]

    def _recibe(self, s: Serie, m: Muestra) -> None:
        """Entra la muestra nueva y acaba el hueco que hubiera: el que abrio un corte o el que ninguno vio (L44: 22 s
        callado entre dos cortes). Se mide aqui porque al sustituir la muestra se pierde la recepcion anterior."""
        if s.hueco_desde is not None or m.recibido - s.ultima > self.hueco_s:
            self._declara(s, s.ultima if s.hueco_desde is None else s.hueco_desde, m.recibido, "")
            s.hueco_desde = None
        s.muestra = m
        s.motivo, s.motivos, s.contado = "", [], None

    async def sondea(self, venue: str, reloj: Any = time.time) -> None:
        """Una vuelta de un venue: sus tres activos a la vez."""
        ahora = reloj()
        self._reloj_atras(ahora)
        if ahora < self.frena[venue]:
            for a in ACTIVOS:
                self._anota(self.series[(venue, a)], ahora, f"venue frenado ({self.causa.get(venue, 'sin motivo')})")
            return
        await asyncio.gather(*(self._uno(venue, a, reloj) for a in ACTIVOS))

    def corte(self, ahora: float) -> None:
        """El paso de cada FILA_S: la fila de cada serie (regla de D1), o la misma con la hora en que volvio a contestar (REV-3), y
        sus huecos en curso (los cierra _recibe)."""
        for s in self.series.values():
            m = s.muestra
            if m is not None and m is not s.cortada:
                s.cortada = m
                if s.escrita is None or m.valores() != s.escrita.valores():
                    s.escrita = m
                self.filas.append(replace(s.escrita, recibido=m.recibido).fila())
            if ahora - s.ultima > self.hueco_s:
                if s.hueco_desde is None:
                    s.hueco_desde = s.ultima
                self._declara(s, s.hueco_desde, ahora, f" desde hace {ahora - s.ultima:.0f} s")

    def avisos(self, ahora: float) -> list[str]:
        cargas = []
        for s in self.series.values():
            m = s.muestra
            if m is None or m is s.avisada or 0 <= ahora - s.aviso_t < AVISO_S:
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
                out[k] = ("viejo" if edad > self.viejo_s else "ok", edad)
        return out

    def recorta(self) -> None:
        """La base no acepta y lo pendiente pasa del tope: lo mas viejo se tira y se declara (queue_full)."""
        sobra = len(self.filas) - self.tope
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
            self.motivos.pop((v, a, desde), None)
            self.huecos[(v, a, desde)] = (hasta + self.fila_s, "queue_full",
                                          "derivados: filas tiradas de la memoria porque la base no aceptaba")


class Trimestrales(Colector):
    """Los contratos trimestrales. Las mismas reglas de fila y de hueco que los perpetuos, con cadencia de un minuto; las
    series no son fijas: salen de la ultima lista leida de cada fuente."""

    viejo_s, hueco_s, fila_s, tope = HUECO_TRIM_S, HUECO_TRIM_S, SONDEO_TRIM_S, PENDIENTES_TOPE_TRIM
    mercado, granularidad = "trimestral", "1min"
    paso_s = SONDEO_TRIM_S + PLAZO_TRIM_S + 1.0
    # Una fuente es una peticion de lista: Binance da todos sus contratos de una vez; Bybit, por categoria y activo.
    FUENTES = (("binance_usdm", ""), *((v, a) for v in ("bybit_linear", "bybit_inverse") for a in ACTIVOS))

    def __init__(self, cliente: httpx.AsyncClient, inicio: float, perpetuos: Colector, **urls: str) -> None:
        super().__init__(cliente, inicio, **urls)
        self.perpetuos = perpetuos  # solo se leen sus frenos: el limite del venue es por IP
        self.series = {}
        self.frena = dict.fromkeys(VENUES_TRIM, 0.0)
        self.contratos: dict[tuple[str, str], Contrato] = {}  # los de la ultima lista, sin vencer
        self.fuera: dict[tuple[str, str], Contrato] = {}  # estaban en la lista y faltan antes de su fecha
        self.proxima = dict.fromkeys(self.FUENTES, float("-inf"))
        self.leidas: set[tuple[str, str]] = set()  # las fuentes que han dado una lista alguna vez
        self.lista_mal: dict[tuple[str, str], str] = {}  # las que fallaron en su ultimo intento
        self.ilegibles: dict[tuple[str, str], list[str]] = {}  # contratos que no se entendieron, por fuente
        self.sin_declarar: set[tuple[str, str]] = set()  # series nuevas: falta mirar si hubo una parada antes

    def frenado(self, venue: str, ahora: float) -> bool:
        casa = venue.split("_")[0]
        self._reloj_atras(ahora)
        self.perpetuos._reloj_atras(ahora)
        return any(ahora < hasta for frenos in (self.frena, self.perpetuos.frena)
                   for v, hasta in frenos.items() if v.split("_")[0] == casa)

    # ---- la lista
    async def _lista(self, fuente: tuple[str, str], reloj: Any) -> None:
        venue, activo = fuente
        ahora = reloj()
        try:
            async with asyncio.timeout(PLAZO_LISTA_S):
                if venue == "binance_usdm":
                    buenos, malos = lista_binance(
                        await self._json(f"{self.binance_url}/fapi/v1/exchangeInfo", {}, PLAZO_TRIM_S))
                else:
                    buenos, malos = lista_bybit(await self._json(
                        f"{self.bybit_url}/v5/market/instruments-info",
                        {"category": venue.removeprefix("bybit_"), "baseCoin": activo, "limit": "1000"},
                        PLAZO_TRIM_S), venue)
        except Frena as exc:
            self._pon_freno(venue, reloj(), exc)
            self.lista_mal[fuente] = str(exc)
            return
        except Exception as exc:  # noqa: BLE001 - vale la lista anterior; se repite en la vuelta siguiente
            self.lista_mal[fuente] = f"{type(exc).__name__}: {exc}"[:120]
            return
        self._adopta(fuente, buenos, malos, reloj())
        self.lista_mal.pop(fuente, None)
        self.leidas.add(fuente)
        self.proxima[fuente] = ahora + LISTA_S - SONDEO_TRIM_S / 2  # media vuelta de margen: que no la salte

    @staticmethod
    def _de_fuente(c: Contrato, fuente: tuple[str, str]) -> bool:
        return c.venue == fuente[0] and fuente[1] in ("", c.activo)

    def _adopta(self, fuente: tuple[str, str], buenos: list[Contrato], malos: list[str], ahora: float) -> None:
        nueva = {c.clave: c for c in buenos if self._de_fuente(c, fuente) and c.vence_ms > ahora * 1000}
        antes = {k: c for k, c in (self.fuera | self.contratos).items()
                 if self._de_fuente(c, fuente) and c.vence_ms > ahora * 1000}
        for k, c in antes.items():
            self.contratos.pop(k, None)
            if k in nueva:
                self.fuera.pop(k, None)
            elif k not in self.fuera:
                self.fuera[k] = c
                LOGGER.error("derivados_trimestral_fuera_de_lista venue=%s symbol=%s vence=%s", c.venue, c.symbol,
                             _dt(c.vence_ms).isoformat())
        self.contratos |= nueva
        self.ilegibles[fuente] = malos

    def _vence(self, ahora: float) -> None:
        """Fuera los vencidos; y su lista se vuelve a leer ya: el venue pone uno nuevo cuando vence el vigente."""
        for conocidos in (self.contratos, self.fuera):
            for c in [c for c in conocidos.values() if c.vence_ms <= ahora * 1000]:
                del conocidos[c.clave]
                self._cierra(c)
                for fuente in self.FUENTES:
                    if self._de_fuente(c, fuente):
                        self.proxima[fuente] = float("-inf")

    def _cierra(self, c: Contrato) -> None:
        """Acaba la serie en su vencimiento; si llegaba sin muestra, su hueco va hasta ahi y no mas."""
        self.sin_declarar.discard(c.clave)
        s, fin = self.series.pop(c.clave, None), c.vence_ms / 1000
        if s is None:
            return
        if s.hueco_desde is not None or fin - s.ultima > self.hueco_s:
            self._declara(s, s.ultima if s.hueco_desde is None else s.hueco_desde, fin, " hasta su vencimiento")

    def vigentes(self) -> dict[tuple[str, str], Contrato]:
        """Los dos primeros por vencer de cada activo y moneda de liquidacion."""
        grupos: dict[tuple[str, str, str], list[Contrato]] = {}
        for c in self.contratos.values():
            grupos.setdefault((c.venue, c.activo, c.liquidacion), []).append(c)
        return {c.clave: c for g in grupos.values()
                for c in sorted(g, key=lambda c: (c.vence_ms, c.symbol))[:POR_GRUPO]}

    # ---- la muestra
    async def _pide(self, venue: str, activo: str, reloj: Any) -> Muestra:
        c = self.contratos.get((venue, activo)) or self.fuera[(venue, activo)]
        if venue == "binance_usdm":
            oi, prima = await self._oi_y_prima(c.symbol)
            return binance_contrato(oi, prima, c, reloj())
        return bybit_contrato(await self._ticker(venue.removeprefix("bybit_"), c.symbol), c, reloj())

    async def _uno(self, venue: str, activo: str, reloj: Any) -> None:
        s = self.series[(venue, activo)]
        ahora = reloj()
        if self.frenado(venue, ahora):
            causas = [col.causa.get(v, "") for col in (self, self.perpetuos) for v, hasta in col.frena.items()
                      if ahora < hasta and v.split("_")[0] == venue.split("_")[0]]
            self._anota(s, ahora, f"venue frenado ({max(causas) or 'sin motivo'})")
            return
        try:
            async with asyncio.timeout(PLAZO_TRIM_S):
                await super()._uno(venue, activo, reloj)
        except Exception as exc:  # noqa: BLE001 - un contrato que falla no quita la muestra a los demas
            s.fallos += 1
            self._anota(s, reloj(), f"{type(exc).__name__}: {exc}"[:160])

    async def _muestrea(self, claves: Iterable[tuple[str, str]], reloj: Any) -> None:
        await asyncio.gather(*(self._uno(*k, reloj) for k in claves))

    async def vuelta(self, reloj: Any = time.time) -> None:
        """La de cada minuto: los contratos que ya se leen y, a la vez, las listas que tocan; despues, los nuevos."""
        ahora = reloj()
        self._vence(ahora)
        tocan = [f for f in self.FUENTES if ahora >= self.proxima[f] and not self.frenado(f[0], ahora)]
        await asyncio.gather(self._muestrea(list(self.series), reloj), *(self._lista(f, reloj) for f in tocan))
        self._vence(reloj())  # uno pudo vencer mientras se pedia
        nuevos = [k for k in self.vigentes() if k not in self.series]
        for k in nuevos:
            self.series[k] = Serie(*k, reloj())
            self.sin_declarar.add(k)
        await self._muestrea(nuevos, reloj)
        self.corte(reloj())


# --------------------------------------------------------------------------------------------- la base
FILA_SQL = """INSERT INTO derivados_vivo(ts,recibido,venue,symbol,oi_base,oi_usd,marca,indice,funding_previsto,
                                         funding_proximo)
              VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
              ON CONFLICT (symbol, ts, venue) DO UPDATE SET recibido = excluded.recibido
               WHERE derivados_vivo.recibido < excluded.recibido
                 AND (derivados_vivo.oi_base, derivados_vivo.marca, derivados_vivo.indice, derivados_vivo.funding_previsto,
                      derivados_vivo.funding_proximo)
                     IS NOT DISTINCT FROM (excluded.oi_base, excluded.marca, excluded.indice, excluded.funding_previsto,
                                           excluded.funding_proximo)"""


def _ts(segundos: float) -> datetime:
    return datetime.fromtimestamp(segundos, UTC)


async def escribe(pool: asyncpg.Pool, own: ServiceOwnership | None, col: Colector) -> None:
    """Lo pendiente, en UNA transaccion; si no entra, sigue pendiente. Sin nada que escribir tambien confirma el ciclo
    (un exchange callado no es una base caida: P15)."""
    filas, huecos, motivos = col.filas[:], dict(col.huecos), dict(col.motivos)
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, own):
            if filas:
                await conn.executemany(FILA_SQL, filas)
            for (v, a, desde), (hasta, evidencia, motivo) in huecos.items():
                await DG.declara_hueco_derivados(conn, v, a, evidencia, _ts(desde), _ts(hasta), motivo[:500],
                                                 col.mercado, col.granularidad, motivos.get((v, a, desde)))
    del col.filas[:len(filas)]
    for k, valor in huecos.items():
        if col.huecos.get(k) == valor:
            del col.huecos[k]
            col.motivos.pop(k, None)
    col.escritas += len(filas)


async def declara_parada_anterior(pool: asyncpg.Pool, own: ServiceOwnership | None, inicio: float,
                                  series: Iterable[tuple[str, str]] = tuple((v, a) for v in VENUES for a in ACTIVOS),
                                  clase: type[Colector] = Colector) -> int:
    """Al arrancar: de la ultima respuesta de cada serie (`recibido`, REV-3) a este arranque no leyo nadie (collector_outage)."""
    declarados = 0
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, own):
            for v, a in series:
                ultimo = await conn.fetchval(
                    "SELECT recibido FROM derivados_vivo WHERE symbol = $1 AND venue = $2 ORDER BY ts DESC LIMIT 1", a, v)
                if ultimo is not None and inicio - ultimo.timestamp() > clase.hueco_s:
                    await DG.declara_hueco_derivados(conn, v, a, "collector_outage", ultimo, _ts(inicio),
                                                     "derivados: el servicio no corria; nadie leyo esta serie",
                                                     clase.mercado, clase.granularidad)
                    declarados += 1
    return declarados


async def guarda_trimestrales(pool: asyncpg.Pool, own: ServiceOwnership | None, tri: Trimestrales) -> None:
    """La parada anterior de las series nuevas ANTES de su primera fila (despues ya no se veria), y lo pendiente."""
    for k in sorted(tri.sin_declarar):
        await declara_parada_anterior(pool, own, tri.series[k].inicio, (k,), Trimestrales)
        tri.sin_declarar.discard(k)
    await escribe(pool, own, tri)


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


def estado_trimestrales(tri: Trimestrales, ahora: float) -> tuple[str, str]:
    errores = [f"{c.venue} {c.symbol} ya no sale en negociacion en su lista y vence el {_dt(c.vence_ms):%Y-%m-%dT%H:%MZ}"
               for c in tri.fuera.values()]
    errores += [f"contrato ilegible en la lista de {v}: {m}" for (v, _), malos in tri.ilegibles.items() for m in malos]
    for v in VENUES_TRIM:
        fuentes = [f for f in tri.FUENTES if f[0] == v]
        errores += [f"lista de {v}{' ' + a if a else ''}: {tri.lista_mal.get((v, a), 'sin leer')}"
                    for _, a in fuentes if (v, a) in tri.lista_mal or (v, a) not in tri.leidas]
        if tri.leidas.issuperset(fuentes) and not any(k[0] == v for k in tri.series):
            errores.append(f"{v} no lista ningun trimestral")
    malas = [f"{v}:{c}={e}" + ("" if edad is None else f"({edad:.0f}s)")
             for (v, c), (e, edad) in tri.estados(ahora).items() if e != "ok"]
    if malas:
        errores.append("mal=" + ",".join(malas))
    # Lo que falla va delante: K05 y el despliegue enseñan solo el principio del texto.
    detail = (f"{'; '.join(errores)}{' · ' if errores else ''}contratos={len(tri.series) - len(malas)}/{len(tri.series)} "
              f"filas={tri.escritas} pendientes={len(tri.filas)} descartadas={tri.descartadas} "
              f"fallos={sum(s.fallos for s in tri.series.values())}")
    atrasado = len(tri.filas) > 2 * len(tri.series)
    return ("degraded" if errores or atrasado else "ok"), detail[:500]


async def trimestrales(pool: asyncpg.Pool, own: ServiceOwnership, tri: Trimestrales) -> None:
    """La tarea de los trimestrales: vuelta, escritura y latido, cada paso con su plazo. No es critica para el servicio:
    nada de lo que falle aqui sale de aqui (la perdida del cerrojo la ven su monitor y el escritor)."""
    while True:
        try:
            await tri.vuelta()
        except Exception:
            LOGGER.exception("derivados_trimestrales_vuelta_failed")
        try:
            async with asyncio.timeout(PLAZO_BASE_S):
                await guarda_trimestrales(pool, own, tri)
        except Exception:
            LOGGER.exception("derivados_trimestrales_flush_failed pendientes=%d", len(tri.filas))
            tri.recorta()
        try:
            status, detail = estado_trimestrales(tri, time.time())
            async with asyncio.timeout(PLAZO_BASE_S), pool.acquire() as conn:
                await heartbeat_owned(conn, own, SERVICIO_TRIM, status=status, detail=detail)
        except Exception:
            LOGGER.exception("derivados_trimestrales_heartbeat_failed")
        await _hasta(SONDEO_TRIM_S, DESFASE_TRIM_S)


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
    cliente_trim = httpx.AsyncClient(headers={"User-Agent": "coinalyze-derivados"})
    tri = Trimestrales(cliente_trim, inicio, col)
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
    aparte = asyncio.create_task(trimestrales(pool, own, tri), name="trimestrales")  # no critica
    try:
        await wait_for_stop_or_lock_loss(stop, lock_monitor, critical_tasks=tuple(tareas))
    finally:
        conexiones.empieza_la_parada(pool)
        for tarea in (*tareas, aparte):
            tarea.cancel()
        lock_monitor.cancel()
        await asyncio.gather(*tareas, aparte, lock_monitor, return_exceptions=True)
        await cliente.aclose()
        await cliente_trim.aclose()
        try:
            await escribe(pool, own, col)  # lo pendiente; el proximo arranque declara lo que nadie leyo desde aqui
        except Exception:
            LOGGER.exception("derivados_drain_failed pendientes=%d", len(col.filas))
        try:
            async with asyncio.timeout(PLAZO_BASE_S):
                await guarda_trimestrales(pool, own, tri)
        except Exception:
            LOGGER.exception("derivados_trimestrales_drain_failed pendientes=%d", len(tri.filas))
        await pool.close()
        await own.close()


if __name__ == "__main__":
    asyncio.run(run())

"""T57 · LOS PAGOS DE FUNDING YA COBRADOS, por bolsa y con su intervalo real: Binance, Bybit y OKX; BTC, ETH y SOL.

La historia publica de cada bolsa, sin clave, a la tabla funding_pago (solo anadir). La pasada corre DENTRO de
coinalyze-derivados (app/derivados.py la arranca como tarea no critica): ese servicio ya habla por REST con dos de las tres
bolsas, ya tiene el cerrojo `derivados` con el que se escribe aqui y ya lee el freno (418/429) de cada una, que va por IP.

CUANDO: a los PASADA_S segundos de cada hora en punto (los pagos caen siempre en una hora en punto, cada 8, 4, 2 o 1 h) y al
arrancar; si una bolsa no contesta o un pago que tocaba no ha llegado (tambien dentro de GRACIA, cuando aun no falta), cada
REINTENTO_S, contados desde que empezo la pasada. Cada pasada vuelve a pedir los ultimos REPASO, o desde el ultimo pago guardado si es mas viejo (el servicio estuvo parado).

EL INTERVALO sale de los pagos, no de una constante: las horas desde el pago anterior (`intervalos`). Sube (4 h -> 8 h) y no
se sabe si la bolsa cambio o si falta un pago: queda sin saber hasta que el pago siguiente lo confirma. Mas de 8 h no es un
intervalo: falta algun pago. En la tabla queda lo que se sabia al recibir la fila; quien lee completa lo que entonces
faltaba con la misma funcion (app/funding_bolsas.py).

UN PAGO QUE TOCABA Y NO LLEGA es un hueco de data_gap (feed `funding_pago`, la hora del pago), nunca una tasa 0. Se cierra si
el pago aparece en la tabla (present_in_table) o, cuando la bolsa da ya el pago de antes y el de despues y ninguno en medio,
como ausencia en la fuente (source_response_absence, la prueba que K04 rehace). Si la bolsa no contesta se queda abierto.

SI LA BOLSA CORRIGE una tasa que ya esta guardada, la tabla no cambia: la nueva va a funding_pago_correccion (solo anadir, una
fila cada vez que dice otra cosa), el latido queda degradado mientras el pago se vuelve a pedir (REPASO) y las rutas lo dicen
mientras el pago este en su ventana.

LA PRIMERA CARGA es del operador y va en seco si no se dice otra cosa:
    python -m app.funding_pago --historia [--desde AAAA-MM-DD] [--venue V] [--symbol S] [--escribe]
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import asyncpg
import httpx

from app.config import get_settings
from app.datos import data_gap as DG
from app.db import ServiceOwnership, fenced_transaction, heartbeat_owned

LOGGER = logging.getLogger(__name__)
FEED = "funding_pago"
FUENTE = "app.funding_pago"
SERVICIO_FUNDING = "derivados:funding"  # informativo en /api/healthz por su prefijo
ACTIVOS = ("BTC", "ETH", "SOL")
VENUES = ("binance_usdm", "bybit_linear", "okx_swap")
NOMBRE = {"binance_usdm": "Binance", "bybit_linear": "Bybit", "okx_swap": "OKX"}
BINANCE, BYBIT, OKX = "https://fapi.binance.com", "https://api.bybit.com", "https://www.okx.com"

HORA = timedelta(hours=1)
INTERVALO_MAX_H = 8
REPASO = timedelta(days=3)
PASADA_S = 90.0  # tras la hora en punto: la bolsa ya ha publicado el pago
REINTENTO_S = 300.0
GRACIA = timedelta(minutes=10)  # un pago que tocaba hace menos de esto aun no falta
ADELANTO = timedelta(seconds=30)  # el reloj de la bolsa puede ir por delante del nuestro; un pago mas alla no es un pago
TICK_S = 60.0
TIMEOUT_S = 10.0  # cada lectura
PLAZO_S = 10.0  # la llamada entera, aunque la respuesta gotee
FRENO_S = 60.0
PLAZO_BASE_S = 20.0
PAGINA = {"binance_usdm": 1000, "bybit_linear": 200, "okx_swap": 100}
PAGINAS_VIVO, PAGINAS_HISTORIA = 5, 120
PAUSA_S = 0.25  # entre paginas de la carga: por debajo del limite publico de las tres
EPOCA = datetime(2019, 9, 1, tzinfo=UTC)  # antes de los tres primeros perpetuos: la carga entera


class Rota(ValueError):
    """Una respuesta que no se entiende: no da ningun pago."""


class SinAcabar(ValueError):
    """La bolsa no acabo de contestar en PLAZO_S: no da ningun pago."""


class Frenada(Exception):
    def __init__(self, segundos: float) -> None:
        super().__init__(f"la bolsa pide esperar {segundos:.0f} s")
        self.segundos = segundos


# ------------------------------------------------------------------------------------------------ nucleo puro
Pago = tuple[datetime, Decimal]  # (hora del pago al minuto, tasa en fraccion)


def _pago(ms: Any, tasa: Any) -> Pago:
    if isinstance(ms, str) and ms.isdigit():
        ms = int(ms)
    if not isinstance(ms, int) or isinstance(ms, bool) or not 1_500_000_000_000 <= ms <= 4_102_444_800_000:
        raise Rota(f"hora del pago: {ms!r}")
    if not isinstance(tasa, str) or not tasa:
        raise Rota(f"tasa: {tasa!r}")
    try:
        d = Decimal(tasa)
    except InvalidOperation as exc:
        raise Rota(f"tasa: {tasa!r}") from exc
    if not d.is_finite() or abs(d) >= 1:
        raise Rota(f"tasa: {tasa!r}")
    return datetime.fromtimestamp((ms + 30_000) // 60_000 * 60, UTC), d


def _unicos(pagos: list[Pago]) -> list[Pago]:
    """En orden y sin repetidos. Dos tasas para el mismo pago en una respuesta: no se sabe cual es."""
    por_hora: dict[datetime, Decimal] = {}
    for ts, tasa in pagos:
        if por_hora.setdefault(ts, tasa) != tasa:
            raise Rota(f"dos tasas para el pago de {ts:%Y-%m-%dT%H:%MZ}")
    return sorted(por_hora.items())


def _lista(x: Any, que: str) -> list[dict[str, Any]]:
    if not isinstance(x, list) or not all(isinstance(f, dict) for f in x):
        raise Rota(f"{que}: se esperaba una lista de pagos")
    return x


def lee(venue: str, resp: Any, activo: str) -> list[Pago]:
    """La respuesta de la historia de una bolsa -> sus pagos, en orden."""
    if venue == "binance_usdm":  # /fapi/v1/fundingRate
        filas, simbolo, campos = _lista(resp, "fundingRate"), f"{activo}USDT", ("symbol", "fundingTime", "fundingRate")
    else:
        codigo = "retCode" if venue == "bybit_linear" else "code"
        if not isinstance(resp, dict) or str(resp.get(codigo)) != "0":
            motivo = resp if not isinstance(resp, dict) else (resp.get(codigo), resp.get("retMsg") or resp.get("msg"))
            raise Rota(f"respuesta de error: {str(motivo)[:80]}")
        if venue == "bybit_linear":  # /v5/market/funding/history
            resultado = resp.get("result")
            filas = _lista(resultado.get("list") if isinstance(resultado, dict) else None, "list")
            simbolo, campos = f"{activo}USDT", ("symbol", "fundingRateTimestamp", "fundingRate")
        else:  # /api/v5/public/funding-rate-history: realizedRate es la que se pago; fundingRate, la prevista
            filas = _lista(resp.get("data"), "data")
            simbolo, campos = f"{activo}-USDT-SWAP", ("instId", "fundingTime", "realizedRate")
    for f in filas:
        if f.get(campos[0]) != simbolo:
            raise Rota(f"simbolo {f.get(campos[0])!r}, se esperaba {simbolo}")
    return _unicos([_pago(f.get(campos[1]), f.get(campos[2])) for f in filas])


def intervalos(horas: Sequence[datetime]) -> list[int | None]:
    """Las horas reales de cada pago, desde el anterior; None si no se sabe (ver la cabecera). `horas`, en orden."""
    saltos: list[int | None] = [None]
    for antes, ts in zip(horas, horas[1:], strict=False):
        h, resto = divmod(ts - antes, HORA)
        saltos.append(h if not resto and 1 <= h <= INTERVALO_MAX_H else None)
    fuera: list[int | None] = []
    vigente: int | None = None  # el ultimo intervalo sabido
    for k, h in enumerate(saltos[:len(horas)]):
        sabido = h is not None and (vigente is None or h <= vigente
                                    or saltos[k - 1] == h or (k + 1 < len(saltos) and saltos[k + 1] == h))
        fuera.append(h if sabido else None)
        vigente = h if sabido else vigente
    return fuera


def faltan(horas: Sequence[datetime], ahora: datetime, gracia: timedelta = GRACIA) -> list[tuple[datetime, int]]:
    """Los pagos que tocaban y no estan: (hora, cada cuantas horas tocaban). Entre dos pagos, los que caben al ritmo que
    habia; detras del ultimo, los que ya pasaron hace mas de `gracia`."""
    fuera: list[tuple[datetime, int]] = []
    ritmo = INTERVALO_MAX_H
    for k, (ts, h) in enumerate(zip(horas, intervalos(horas), strict=True)):
        if h is not None:
            ritmo = h
        elif k:
            toca = horas[k - 1] + ritmo * HORA
            while toca < ts:
                fuera.append((toca, ritmo))
                toca += ritmo * HORA
    if horas:
        toca = horas[-1] + ritmo * HORA
        while toca + gracia <= ahora:
            fuera.append((toca, ritmo))
            toca += ritmo * HORA
    return fuera


# ------------------------------------------------------------------------------------------------ las tres bolsas
def _ms(ts: datetime) -> int:
    return int(ts.timestamp() * 1000)


class Historia:
    """La historia publica de pagos. `frenos` son los de los demas colectores del proceso (solo se leen)."""

    def __init__(self, cliente: httpx.AsyncClient, frenos: Callable[[], list[dict[str, float]]] = list, *,
                 urls: dict[str, str] | None = None, pausa_s: float = 0.0) -> None:
        self.cliente, self.frenos, self.pausa_s = cliente, frenos, pausa_s
        self.urls = {"binance_usdm": BINANCE, "bybit_linear": BYBIT, "okx_swap": OKX, **(urls or {})}
        self.frena = dict.fromkeys(VENUES, 0.0)

    def frenada(self, venue: str, ahora: float) -> float:
        """Los segundos que quedan de freno, propio o de otro colector de la misma casa."""
        casa = venue.split("_")[0]
        return max((hasta - ahora for frenos in (self.frena, *self.frenos()) for v, hasta in frenos.items()
                    if v.split("_")[0] == casa), default=0.0)

    async def _pagina(self, venue: str, activo: str, desde: datetime, hasta: datetime) -> list[Pago]:
        limite = str(PAGINA[venue])
        if venue == "binance_usdm":  # de la mas vieja a la mas nueva
            camino, q = "/fapi/v1/fundingRate", {"symbol": f"{activo}USDT", "startTime": str(_ms(desde)),
                                                 "endTime": str(_ms(hasta)), "limit": limite}
        elif venue == "bybit_linear":  # de la mas nueva a la mas vieja
            camino, q = "/v5/market/funding/history", {"category": "linear", "symbol": f"{activo}USDT", "limit": limite,
                                                       "startTime": str(_ms(desde)), "endTime": str(_ms(hasta))}
        else:  # de la mas nueva a la mas vieja; `after`, los anteriores a esa hora, sin ella
            camino, q = "/api/v5/public/funding-rate-history", {"instId": f"{activo}-USDT-SWAP", "limit": limite,
                                                                "after": str(_ms(hasta) + 1)}
        try:
            async with asyncio.timeout(PLAZO_S):
                r = await self.cliente.get(self.urls[venue] + camino, params=q, timeout=TIMEOUT_S)
        except TimeoutError as exc:
            raise SinAcabar(f"no acabo de contestar en {PLAZO_S:.0f} s") from exc
        if r.status_code in (418, 429):
            espera = r.headers.get("Retry-After", "")
            raise Frenada(float(espera) if espera.isdigit() else FRENO_S)
        r.raise_for_status()
        return lee(venue, r.json(), activo)

    async def pide(self, venue: str, activo: str, desde: datetime, hasta: datetime, paginas: int) -> tuple[list[Pago], bool]:
        """Los pagos de [desde, hasta] que la bolsa da, y si se corto por el tope de paginas."""
        todos: list[Pago] = []
        a, z = desde, hasta
        for n in range(paginas):
            if n and self.pausa_s:
                await asyncio.sleep(self.pausa_s)
            pagina = await self._pagina(venue, activo, a, z)
            todos += pagina
            dentro = [ts for ts, _ in pagina if a <= ts <= z]
            if len(pagina) < PAGINA[venue] or not dentro:  # una pagina que no avanza no se repite
                break
            if venue == "binance_usdm":
                a = dentro[-1] + timedelta(minutes=1)
            else:
                z = dentro[0] - timedelta(minutes=1)
            if a > z:
                break
        else:
            return [p for p in _unicos(todos) if desde <= p[0] <= hasta], True
        return [p for p in _unicos(todos) if desde <= p[0] <= hasta], False


# ------------------------------------------------------------------------------------------------ la base
PAGO_SQL = """INSERT INTO funding_pago(venue, symbol, ts, tasa, intervalo_h, recibido)
              VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING"""
ULTIMO_SQL = "SELECT max(ts) FROM funding_pago WHERE venue = $1 AND symbol = $2"
# Los de la ventana y unos cuantos de antes: con ellos se sabe el ritmo que habia al empezar.
CONOCIDOS_SQL = """
SELECT ts, tasa FROM funding_pago WHERE venue = $1 AND symbol = $2 AND ts >= $3
UNION ALL (SELECT ts, tasa FROM funding_pago WHERE venue = $1 AND symbol = $2 AND ts < $3 ORDER BY ts DESC LIMIT 6)
ORDER BY ts"""
CORRECCION_SQL = """INSERT INTO funding_pago_correccion(venue, symbol, ts, tasa_guardada, tasa_nueva, visto)
                    VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING"""
CORRECCIONES_SQL = """SELECT DISTINCT ON (ts) ts, tasa_nueva FROM funding_pago_correccion
                       WHERE venue = $1 AND symbol = $2 ORDER BY ts, visto DESC"""
HUECOS_SQL = """
SELECT id, status, start_ts, end_ts, recovery_metadata->>'method' AS method FROM data_gap
 WHERE feed = 'funding_pago' AND exchange = $1 AND symbol = $2"""


@dataclass
class Resultado:
    nuevos: int = 0
    ultimo: datetime | None = None
    faltan: list[datetime] = field(default_factory=list)  # tocaban, no estan y su hueco sigue abierto
    espera: bool = False  # el siguiente ya tocaba y no ha llegado, aunque aun no falte (GRACIA)
    corregidos: list[str] = field(default_factory=list)


async def guarda(conn: asyncpg.Connection, venue: str, activo: str, pagos: list[Pago] | None, desde: datetime,
                 ahora: datetime) -> Resultado:
    """Lo que la bolsa dio (None: no contesto) y los huecos que quedan. En la transaccion del llamador."""
    antes = {f["ts"]: f["tasa"] for f in await conn.fetch(CONOCIDOS_SQL, venue, activo, desde)}
    pagos = pagos if pagos is None else [p for p in pagos if p[0] <= ahora + ADELANTO]
    dados = dict(pagos or ())
    r = Resultado(corregidos=[f"{venue} {activo} {ts:%Y-%m-%dT%H:%MZ}: guardado {antes[ts]:f}, ahora dice {tasa:f}"
                              for ts, tasa in dados.items() if ts in antes and antes[ts] != tasa])
    dice = {f["ts"]: f["tasa_nueva"] for f in await conn.fetch(CORRECCIONES_SQL, venue, activo)}  # lo ultimo que se le oyo
    cambios = [(venue, activo, ts, antes[ts], tasa, ahora) for ts, tasa in dados.items()
               if ts in antes and tasa != dice.get(ts, antes[ts])]
    if cambios:
        await conn.executemany(CORRECCION_SQL, cambios)
    horas = sorted({*antes, *dados})
    nuevos = [(venue, activo, ts, dados[ts], h, ahora)
              for ts, h in zip(horas, intervalos(horas), strict=True) if ts not in antes]
    if nuevos:
        await conn.executemany(PAGO_SQL, nuevos)
    r.nuevos, r.ultimo = len(nuevos), horas[-1] if horas else None
    r.espera = any(ts > horas[-1] for ts, _ in faltan(horas, ahora, timedelta(0)))
    presentes = set(horas)
    huecos = {f["start_ts"]: dict(f) for f in await conn.fetch(HUECOS_SQL, venue, activo)}
    for ts, ritmo in faltan(horas, ahora):
        if ts not in huecos and ts >= desde:
            gid = await DG.registra(
                conn, FEED, "cadence", venue, "perp", activo, "pago", ts, ts + HORA, ritmo * HORA, "missing_interval",
                f"funding: {NOMBRE[venue]} {activo} no dio el pago de {ts:%Y-%m-%dT%H:%MZ}, que tocaba cada {ritmo} h", FUENTE)
            huecos[ts] = {"id": gid, "status": "unresolved", "start_ts": ts, "end_ts": ts + HORA, "method": None}
    llegaron = [(h["id"], h["status"], h["method"]) for ts, h in huecos.items() if ts in presentes
                and (h["status"] == "unresolved" or h["method"] == "source_response_absence")]
    if llegaron:
        await DG.recupera_en_tabla(conn, llegaron, FUENTE, "funding_pago")
    for ts, h in sorted(huecos.items()):
        if h["status"] != "unresolved" or ts in presentes:
            continue
        if dados and min(dados) < ts and max(dados) >= h["end_ts"]:  # la bolsa da el de antes y el de despues, y este no
            await DG.archiva_ausencia_por_id(
                conn, h["id"], "la bolsa da el pago anterior y el siguiente y ninguno a esta hora: o no lo hubo (cambio de"
                " intervalo) o no lo publica", FUENTE, min(dados), max(dados), 0, len(dados))
        else:
            r.faltan.append(ts)
    return r


# ------------------------------------------------------------------------------------------------ la pasada
def proxima_pasada(ahora: float, pendiente: bool) -> float:
    en_punto = (ahora - PASADA_S) // 3600 * 3600 + 3600 + PASADA_S
    return min(en_punto, ahora + REINTENTO_S) if pendiente else en_punto


class Pagos:
    """El estado de la tarea. Sin reloj propio: cada paso recibe `reloj`."""

    def __init__(self, historia: Historia) -> None:
        self.historia = historia
        self.proxima = float("-inf")
        self.mal: dict[tuple[str, str], str] = {}  # la bolsa no contesto, o la base no acepto
        self.series: dict[tuple[str, str], Resultado] = {}
        self.escritos = 0

    async def _serie(self, pool: Any, own: ServiceOwnership | None, venue: str, activo: str, reloj: Any) -> None:
        k = (venue, activo)
        ahora = datetime.fromtimestamp(reloj(), UTC)
        async with asyncio.timeout(PLAZO_BASE_S), pool.acquire() as conn:
            ultimo = await conn.fetchval(ULTIMO_SQL, venue, activo)
        desde = min(ahora - REPASO, ultimo or ahora)
        pagos, motivo = None, ""
        queda = self.historia.frenada(venue, ahora.timestamp())
        if queda > 0:
            motivo = f"venue frenado (418/429), {queda:.0f} s"
        else:
            try:
                pagos, _ = await self.historia.pide(venue, activo, desde, ahora + ADELANTO, PAGINAS_VIVO)
                motivo = "" if pagos else "contesto sin ningun pago"
            except Frenada as exc:
                self.historia.frena[venue] = reloj() + exc.segundos
                motivo = str(exc)
            except (httpx.HTTPError, ValueError) as exc:  # Rota, SinAcabar y el JSON roto son ValueError
                motivo = f"{type(exc).__name__}: {exc}"[:160]
        async with asyncio.timeout(PLAZO_BASE_S), pool.acquire() as conn, fenced_transaction(conn, own):
            r = await guarda(conn, venue, activo, pagos, desde, ahora)
        self.series[k] = r
        self.escritos += r.nuevos
        for c in r.corregidos:
            LOGGER.error("funding_pago_corregido %s", c)
        if motivo:
            self.mal[k] = motivo
        else:
            self.mal.pop(k, None)

    async def vuelta(self, pool: Any, own: ServiceOwnership | None, reloj: Any = time.time) -> None:
        """Las nueve series, una detras de otra: son nueve peticiones cortas y una sola conexion de la base."""
        inicio = reloj()
        for venue in VENUES:
            for activo in ACTIVOS:
                try:
                    await self._serie(pool, own, venue, activo, reloj)
                except Exception as exc:  # noqa: BLE001 - una serie que falla no quita las demas; el latido lo dice
                    LOGGER.exception("funding_pago_serie_failed venue=%s symbol=%s", venue, activo)
                    self.mal[(venue, activo)] = f"{type(exc).__name__}: {exc}"[:160]
        self.proxima = proxima_pasada(inicio, bool(self.mal) or any(r.faltan or r.espera for r in self.series.values()))

    def estado(self) -> tuple[str, str]:
        errores = [f"{v} {a}: {m}" for (v, a), m in self.mal.items()]
        errores += [f"{v} {a}: falta el pago de {', '.join(f'{ts:%m-%dT%H:%MZ}' for ts in r.faltan[:3])}"
                    for (v, a), r in self.series.items() if r.faltan]
        errores += [f"corregido por la bolsa: {c}" for r in self.series.values() for c in r.corregidos]
        ultimos = [r.ultimo for r in self.series.values() if r.ultimo]
        esperan = sum(1 for r in self.series.values() if r.espera and not r.faltan)
        return ("degraded" if errores else "ok"), (
            f"{'; '.join(errores)}{' · ' if errores else ''}series={sum(1 for r in self.series.values() if r.ultimo)}/"
            f"{len(VENUES) * len(ACTIVOS)} escritos={self.escritos} "
            f"ultimo={f'{max(ultimos):%Y-%m-%dT%H:%MZ}' if ultimos else 'sin dato'}{f' esperan={esperan}' if esperan else ''}")[:500]


async def tarea(pool: Any, own: ServiceOwnership, pagos: Pagos) -> None:
    """La tarea dentro de coinalyze-derivados. No es critica: nada de lo que falle aqui sale de aqui (la perdida del
    cerrojo la ven su monitor y el escritor)."""
    while True:
        try:
            if time.time() >= pagos.proxima:
                await pagos.vuelta(pool, own)
        except Exception:
            LOGGER.exception("funding_pago_vuelta_failed")
        try:
            status, detail = pagos.estado()
            async with asyncio.timeout(PLAZO_BASE_S), pool.acquire() as conn:
                await heartbeat_owned(conn, own, SERVICIO_FUNDING, status=status, detail=detail)
        except Exception:
            LOGGER.exception("funding_pago_heartbeat_failed")
        await asyncio.sleep(min(TICK_S, max(1.0, pagos.proxima - time.time())))


# ------------------------------------------------------------------------------------------------ la primera carga
async def carga(historia: Historia, conn: asyncpg.Connection | None, desde: datetime, series: list[tuple[str, str]],
                ahora: datetime, di: Callable[[str], None] = print) -> int:
    """La historia que cada bolsa sirve todavia. Con `conn` la escribe (una transaccion por serie); sin ella solo cuenta.
    Repetirla no cambia nada: lo que ya esta se queda. Devuelve cuantas series no se pudieron leer enteras."""
    mal = 0
    for venue, activo in series:
        try:
            pagos, cortada = await historia.pide(venue, activo, desde, ahora, PAGINAS_HISTORIA)
        except (Frenada, httpx.HTTPError, ValueError) as exc:
            mal += 1
            di(f"{venue}\t{activo}\tNO LEIDA\t{type(exc).__name__}: {exc}"[:200])
            continue
        horas = [ts for ts, _ in pagos]
        saltos = intervalos(horas)
        cuenta = {h: saltos.count(h) for h in sorted({x for x in saltos if x is not None})}
        linea = (f"{venue}\t{activo}\tpagos={len(pagos)}\tdesde={horas[0]:%Y-%m-%dT%H:%MZ}\thasta={horas[-1]:%Y-%m-%dT%H:%MZ}"
                 f"\tintervalos_h={cuenta}\tsin_intervalo={saltos.count(None)}\tfaltan={len(faltan(horas, ahora))}"
                 if pagos else f"{venue}\t{activo}\tpagos=0")
        if cortada:
            mal += 1
            linea += f"\tCORTADA en {PAGINAS_HISTORIA} paginas"
        if conn is not None and pagos:
            async with conn.transaction():
                r = await guarda(conn, venue, activo, pagos, horas[0], ahora)
            linea += f"\tescritos={r.nuevos}\tcorregidos={len(r.corregidos)}\thuecos_abiertos={len(r.faltan)}"
        di(linea)
    return mal


def _dia(texto: str) -> datetime:
    dia = datetime.strptime(texto, "%Y-%m-%d").replace(tzinfo=UTC)
    if not EPOCA <= dia <= datetime.now(UTC):
        raise argparse.ArgumentTypeError(f"entre {EPOCA:%Y-%m-%d} y hoy")
    return dia


async def _historia(args: argparse.Namespace) -> int:
    series = [(v, a) for v in args.venue or VENUES for a in args.symbol or ACTIVOS]
    conn = None
    if args.escribe:
        conn = await asyncpg.connect(get_settings().pg_dsn, server_settings={"timezone": "UTC"})
    else:
        print("EN SECO: no se escribe nada (--escribe para guardar)")
    try:
        async with httpx.AsyncClient() as cliente:
            mal = await carga(Historia(cliente, pausa_s=PAUSA_S), conn, args.desde, series, datetime.now(UTC))
    finally:
        if conn is not None:
            await conn.close()
    return 1 if mal else 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.funding_pago", description="Pagos de funding: la primera carga.")
    p.add_argument("--historia", action="store_true", required=True)
    p.add_argument("--desde", type=_dia, default=EPOCA)
    p.add_argument("--venue", action="append", choices=VENUES)
    p.add_argument("--symbol", action="append", choices=ACTIVOS)
    p.add_argument("--escribe", action="store_true")
    return asyncio.run(_historia(p.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())

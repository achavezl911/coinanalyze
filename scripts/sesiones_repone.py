"""SES-1 · deja daily_session_agg en UNA definicion: la de compute_session, desde los ficheros publicos diarios de Binance.

USO (en 140, por la puerta: coin-op repone-sesiones ...; el programa corre como el servicio y toma su base):
  coin-op repone-sesiones --desde AAAA-MM-DD --hasta AAAA-MM-DD [--sha256 HUELLA] [--escribe]
                                                                     sesiones por su nombre; la de --hasta no entra
  coin-op repone-sesiones --recibe --sha256 HUELLA < CARPETA.tar     los ficheros ya bajados, para que ensayo y escritura no bajen nada
  coin-op repone-sesiones --desde AAAA-MM-DD --hasta AAAA-MM-DD --flujo [--escribe]
                                                                     solo cvd_fut_2v_usd, desde orderflow (CAP-6), e inst_delta_usd,
                                                                     desde nuestro contado (REV4-N1), con sus cuentas de minutos
  coin-op repone-sesiones --deshace LOTE [--escribe]
Y en otra maquina, sin base: sesiones_repone.py --baja CARPETA --desde ... --hasta ... deja CARPETA.tar y dice su huella.
Sin --escribe hace lo mismo, bajadas incluidas, menos escribir. Cada linea dice campo=lo_nuestro/lo_nuevo; «-» es sin dato.

QUE HABIA. Hasta la sesion del 2026-06-28 (metrics.ULTIMA_SESION_DIA_UTC) la fila es del dia UTC, no lleva session_coverage_version, su
fr_avg es una tasa suelta (la de las 16:00Z hasta el 04-15) y su oi_open son los contratos de la apertura por el precio del cierre. Las
siguientes son de session_bounds (09:30 a 09:30 de Nueva York), y en unas pocas faltaban minutos.

LA VENTANA ES UNA PARA TODA LA SERIE, session_bounds: es la que compute_session usa para cualquier fecha, la del nombre de la sesion en
las lecturas por zona, que la dan por cerrada a las 09:30, y la de las filas que se escriben hoy.

DOS CLASES DE FILA.
  - rehace: la que es del dia UTC. Se calcula entera y pasa a la version 1 (cobertura medida, sin certificado de liquidaciones).
    Lo que no se puede calcular queda en NULL, nunca una cifra parecida con el mismo nombre (SIN_FUENTE dice por que de cada una).
  - corrige: la que ya es de session_bounds y su precio, su volumen o su CVD de futuros no salen de las velas publicadas, o (solo si
    no lleva version) su interes abierto de las fotos. Cambia ese grupo entero y nada mas; la version no cambia. Si su apertura o su
    cierre son de otra hora faltaba parte de la ventana, y el contado, que sale de la misma captura, tampoco la cubre: queda en NULL
    salvo que el volumen guardado diga que estaba el 95 % (12 filas: 06-29, 06-30, 07-28 y 07-29).
La que ya cuadra no se toca. Cuadrar es estar dentro de MARGEN: el proveedor hace sus velas con aggTrades y difieren un poco.

LA FUENTE. data.binance.vision: velas de 1 min y metrics (interes abierto), cada fichero contra su CHECKSUM, de una en una y con pausa
(spot_repone.Despacio). La barra de interes abierto es la de tools/archivo/repone_oi.py, con su desfase de etiqueta. Un fichero vale
entero o no vale: la sesion que lo necesita se queda como estaba, se dice y la salida es 2. A la primera negativa del servidor se para.
Con --sha256 salen del fichero recibido y no se pide nada a la red: ensayo y escritura leen los mismos bytes, con el mismo CHECKSUM.
NO LEE ohlcv, open_interest NI funding_rate: da lo mismo antes o despues de que otra herramienta repare velas.

LO QUE NO TOCA. Las sesiones que la pasada diaria todavia puede rehacer (DAILY_LOOKBACK_DAYS): las volveria a escribir desde ohlcv, y si
esas velas son cortas volveria la cifra vieja. Se dicen y se quedan; primero se reparan sus velas.

UN MES, UN LOTE, UNA TRANSACCION, del mes mas nuevo al mas viejo: cortada en cualquiera, lo rehecho queda pegado a lo de hoy y ninguna
lectura salta de un mes a otro lejano (macro_context mide el retorno a 7 sesiones contando filas). La misma orden sigue. Antes de confirmar se guarda en disco LOTE.json.gz (y su .sha256) con cada fila entera como estaba y
como queda. --deshace las devuelve byte a byte, o ninguna si alguna ya no es la que dejo el lote.

--flujo (CAP-6) · LO QUE SALE DE futures_trades_agg: cvd_fut_2v_usd, cvd_fut_2v_minutes y, sola, cvd_diff_2v_usd (GENERATED). Ninguna otra
columna sale de esos minutos. La pata de Binance de esa tabla perdio rafagas durante semanas y sus sesiones pasaban por enteras: con el
99,5 % de los segundos les faltaba el 5 % del volumen. La sesion se vuelve a sumar con la cuenta de cada hora, daily_agg.flujo_de_sesion:
la fila de la tabla si aun esta y es entera, y si no el total del minuto de orderflow (orderflow_minuto, 400 dias) si esta probado. No baja
nada de la red, y no toca ninguna otra cifra.
  - Una cifra guardada solo se cambia si lo que ninguna de las dos capturas tiene entero no pasa del 1 % del volumen de la sesion (PESO,
    con las velas de 1 min). Si no, se queda como esta y se dice que minutos son: se reponen con repone-cinta y se repite la orden. Donde
    no habia cifra, entra con la regla de siempre, el 95 % de los segundos.
  - Y solo si acierta mas que la guardada. Lo dice un tercero: las velas de 1 min de Binance (las de la bolsa) mas lo de Bybit en orderflow.
    De noviembre hay sesiones que se sumaron con la tabla entera y orderflow corto: rehacerlas las empeoraba. Se cambia si esa suma queda
    del lado de la nueva aun quitandole lo que le puede faltar (DUDA y los minutos de Bybit sin probar). Si no, se queda y se dice.
  - La que la pasada de cada hora todavia rehace (las dos ultimas, y las que tienen algo sin dato) no se escribe aqui: la deja ella con esta
    misma cuenta, y volveria a cambiarla despues de la copia. Se dice.
  - futures_trades_agg vive SCALP_MINUTE_RETENTION_HOURS (168 h). Los minutos cortos que le quedan de esas sesiones, hasta hace una hora, se
    rehacen con la funcion del colector (app/minuto_entero.py, CAP-4), y van en la copia del mismo lote.
  - inst_delta_usd e inst_2v_minutes (REV4-N1): las compras y ventas grandes del contado, sumadas otra vez de spot_trades_agg. Al reponer un
    minuto, si a otro de la sesion solo lo tenia orderflow, la fila se quedaba con la suma de antes. Se cambia si no falta ninguno de los
    minutos con los que se sumo; si la retencion ya se los llevo, se queda y se dice.
  - El hueco abierto de futures_trades cuyos minutos estan ya todos enteros, y cuenta en la cifra de sus sesiones, pasa a repuesto (CAB-2):
    abierto, /api/daily deja la cifra en blanco. El de las ultimas 24 h no: tapa tambien las ventanas cortas.
  Antes van las reposiciones de la cinta: de un minuto que dice 60 s y es corto en orderflow, aqui sale corto.

Salida: 0 hecho o nada que hacer; 1 no se puede (sin copia, el lote no vale, la tabla ocupada); 2 alguna sesion queda sin mirar o sin
reponer, y se dice cual y por que.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import io
import json
import os
import re
import sys
import tarfile
import tempfile
import urllib.error
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg

RAIZ = Path(__file__).resolve().parents[1]
for _p in (str(RAIZ), str(RAIZ / "tools/archivo")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import repone_oi as ro  # noqa: E402

from app import daily_agg, minuto_entero  # noqa: E402
from app.config import FUTURES_PAIR_MAP, WS_SYMBOL_MAP  # noqa: E402
from app.data_gaps import BLOQUEA_SQL, DOS_MERCADOS  # noqa: E402
from app.datos import data_gap  # noqa: E402
from app.metrics import ULTIMA_SESION_DIA_UTC, session_bounds  # noqa: E402
from scripts import orderflow_repone as R  # noqa: E402
from scripts import spot_repone as S  # noqa: E402

CARPETA_COPIAS = Path("/var/lib/coinalyze/repone-sesiones")
LOTE = re.compile(r"repone-sesiones-\d{8}T\d{12}Z-(\d{4}-\d\d-\d\d)", re.ASCII)
UN_DIA, UN_MINUTO = timedelta(days=1), timedelta(minutes=1)
CERROJO_S = 3
VUELTAS = 5
TOPE_FICHERO = 8 * 1024 * 1024            # una vela diaria de 1 min son 60 kB; metrics, 10
CABECERA_FICHEROS = b"ficheros de repone-sesiones\n"   # la primera linea del fichero de --baja; detras, un tar (la misma en coin-op)
VERSION_REHECHA = 1                        # la 2 promete ademas el certificado de liquidaciones, que aqui no hay

DE_CAPTURA = ("cvd_spot_usd", "inst_delta_usd")
FUTUROS = ("price_open", "price_close", "price_high", "price_low", "volume_usd", "cvd_fut_usd")
OI = ("oi_open", "oi_close", "oi_high", "oi_low")
# Hasta donde una fila cuadra. Medido en la muestra (15 sesiones de diciembre y 18 de OI): precio 0,0002 %, volumen 0,36 %, CVD 0,06 % del
# volumen, OI 0,13 %. Lo mas pequeno que la comparacion de 2026-12-23 dio por malo: precio 0,12 %, volumen 1,3 %.
MARGEN = {**dict.fromkeys(FUTUROS[:4], 0.0005), "volume_usd": 0.01, "cvd_fut_usd": 0.01, **dict.fromkeys(OI, ro.P99_MAXIMO / 100)}
SIN_FUENTE = {
    "cvd_spot_usd": "es de los dos mercados de contado y no se baja la cinta de Bybit",
    "inst_delta_usd": "igual que cvd_spot_usd",
    "fr_avg": "es la media de 288 cierres de 5 min del proveedor; lo publicado es la tasa pagada cada 8 h, que es otra cuenta",
    "tx_count": "cuenta operaciones agregadas; la vela publicada cuenta las sueltas",
    "cvd_fut_2v_usd": "sale de nuestra captura, que no existia",
    "long_liq_usd": "nadie publica las liquidaciones",
    "short_liq_usd": "nadie publica las liquidaciones",
}
# Lo que una fila rehecha no lleva: las siete de arriba y el certificado.
A_NULL = (*SIN_FUENTE, "liquidation_coverage_version", "liquidation_observed_at", "liquidation_source_start_at",
          "liquidation_source_cutoff_at")
GENERADAS = ("cvd_diff_usd", "price_chg_pct", "oi_chg_usd", "cvd_diff_2v_usd")
MIRADAS = (*FUTUROS, *OI, "fr_avg", "cvd_spot_usd", "inst_delta_usd", "cvd_fut_2v_usd", "long_liq_usd", "short_liq_usd", "tx_count",
           "session_coverage_version", "futures_ohlcv_minutes", "oi_5m_samples")

Clave = tuple[str, date]
Vela = tuple[float, float, float, float, float, float]   # open, high, low, close, volumen, volumen comprador

FILAS_SQL = """
SELECT symbol, session_date, row_to_json(d)::text AS fila FROM daily_session_agg d
 WHERE symbol = ANY($1::text[]) AND session_date >= $2 AND session_date < $3 ORDER BY session_date, symbol"""
CLAVES_SQL = """
SELECT symbol, session_date, row_to_json(d)::text AS fila FROM daily_session_agg d
 WHERE (symbol, session_date) IN (SELECT * FROM unnest($1::text[], $2::date[])) ORDER BY session_date, symbol"""


PESO = 0.01                                # lo que pueden llevar los minutos sin probar para cambiar una cifra guardada
DUDA = 0.0002                              # del volumen de la sesion: lo que la vela y una suma entera se separan (medido, hasta 0,01 %)
VELAS_SQL = f"""
WITH v AS MATERIALIZED (SELECT ts, volume * close AS usd, delta * (open + high + low + close) / 4 AS cvd
             FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts >= $3 AND ts < $4),
     b AS MATERIALIZED (SELECT * FROM ({minuto_entero.oido_sql("$2", minuto_entero.FUTUROS, "$3", "$4", "$5::timestamptz")}) o WHERE exchange = 'bybit')
SELECT count(*)::int AS velas, count(*) FILTER (WHERE ts = ANY($6::timestamptz[]))::int AS con_vela, sum(v.usd) AS binance_usd,
       coalesce(sum(v.usd) FILTER (WHERE ts = ANY($6::timestamptz[])), 0) AS sin_usd, sum(v.cvd) + sum(b.compra - b.venta) AS cvd,
       sum(b.compra + b.venta) AS bybit_usd, coalesce(sum(v.usd) FILTER (WHERE b.seg IS DISTINCT FROM 60), 0) AS dudoso_usd
  FROM v LEFT JOIN b USING (ts)"""
MARGEN_VIVO = timedelta(hours=1)           # lo mas nuevo que toca aqui: de ahi en adelante lo rehace el colector (minuto_entero.MIRA_S)


class NoVale(Exception):
    """Un fichero que no esta o no vale: la sesion que lo necesita no se toca."""


# ---------------------------------------------------------------------------------------------------- lo publicado
class Recibidos:
    """Los ficheros que dejo --baja (o repone_velas.py --junta, con su cabecera), con la forma de la red: cada uno se pide por su nombre y
    el que no esta es un 404. Se leen de dentro del tar: nada se extrae a ninguna ruta."""

    frenados: frozenset[str] = frozenset()

    def __init__(self, ruta: Path, sha256: str, cabecera: bytes = CABECERA_FICHEROS) -> None:
        try:
            self.crudo = ruta.open("rb")
            if hashlib.file_digest(self.crudo, "sha256").hexdigest() != sha256:
                raise R.SinCopia(f"el sha256 de {ruta.name} no es el pedido")
            self.crudo.seek(0)
            if self.crudo.readline(len(cabecera)) != cabecera:
                raise R.SinCopia(f"{ruta.name} no empieza con «{cabecera.decode().strip()}»")
            self.tar = tarfile.open(fileobj=self.crudo, mode="r:")  # noqa: SIM115 (vive lo que la corrida)
            self.dentro = {m.name: m for m in self.tar if m.isfile()}
            if not self.dentro:
                raise R.SinCopia(f"{ruta.name} no trae ningun fichero")
        except (OSError, tarfile.TarError) as e:
            raise R.SinCopia(f"no se puede leer {ruta.name} ({type(e).__name__})") from e

    def _abre(self, url: str) -> Any:
        dentro = self.dentro.get(url.rsplit("/", 1)[1])
        if dentro is None:
            raise urllib.error.HTTPError(url, 404, "no esta en el fichero recibido", {}, None)
        return self.tar.extractfile(dentro)


class Publico:
    """Los ficheros de un dia UTC, bajados una sola vez a una carpeta que muere con el mes, y lo que se lee de ellos."""

    def __init__(self, red: Any, carpeta: Path) -> None:
        self.red, self.carpeta = red, carpeta
        self._velas: dict[tuple[str, date], dict[datetime, Vela] | NoVale] = {}
        self._fotos: dict[tuple[str, date], ro.DiaPublico | NoVale] = {}

    def _baja(self, symbol: str, dia: date, que: str) -> list[str]:
        """Los nombres (huella, zip) de «1m» o de «metrics», ya en la carpeta."""
        pedidos = {n: u for n, u in ro.ficheros("open_interest", FUTURES_PAIR_MAP[symbol], dia).items() if f"-{que}-" in n}
        for nombre, url in pedidos.items():
            if (self.carpeta / nombre).exists():
                continue
            try:
                R._cabe(self.carpeta, TOPE_FICHERO, "la bajada")
                with R._o_pendiente(), self.red._abre(url) as r:
                    datos = r.read(TOPE_FICHERO + 1)
            except (R.Pendiente, R.SinCopia) as e:
                raise NoVale(f"{nombre}: {e}") from e
            if len(datos) > TOPE_FICHERO:
                raise NoVale(f"{nombre}: pasa de {TOPE_FICHERO} bytes")
            (self.carpeta / nombre).write_bytes(datos)
        return list(pedidos)

    def _lee_velas(self, symbol: str, dia: date) -> dict[datetime, Vela]:
        nombres = self._baja(symbol, dia, "1m")
        crudos = {n: (self.carpeta / n).read_bytes() for n in nombres}
        inicio, velas = datetime(dia.year, dia.month, dia.day, tzinfo=UTC), {}
        try:
            for f in csv.reader(io.StringIO(ro._del_zip(crudos, nombres[1])), strict=True):
                if f[0] == "open_time":
                    continue
                ts = datetime.fromtimestamp(int(f[0]) / 1000, UTC)
                if ts in velas or not inicio <= ts < inicio + UN_DIA or (ts - inicio) % UN_MINUTO:
                    raise ValueError(f"el minuto {f[0]} se repite o no es del dia")
                o, h, lo, c = map(ro._numero, f[1:5])
                volumen, compra = float(f[5]), float(f[9])
                if not 0 <= compra <= volumen < float("inf") or not lo <= min(o, c) <= max(o, c) <= h:
                    raise ValueError(f"la vela de {f[0]} no es posible")
                velas[ts] = (o, h, lo, c, volumen, compra)
        except Exception as e:  # el zip cortado, el CHECKSUM de otro, una columna de menos: nada de ese fichero vale
            raise NoVale(f"{nombres[1]}: {type(e).__name__}: {e}") from e
        if len(velas) != 1440:
            raise NoVale(f"{nombres[1]}: trae {len(velas)} minutos de 1440")
        return velas

    def _lee_fotos(self, symbol: str, dia: date) -> ro.DiaPublico:
        self.velas(symbol, dia)                                          # su precio dice de que instante es cada foto
        self._baja(symbol, dia, "metrics")
        try:
            return ro.dia_publico(self.carpeta, "open_interest", symbol, dia)
        except ro.Para as e:
            raise NoVale(str(e)) from e

    def _una_vez(self, hechos: dict, clave: tuple[str, date], lee: Callable[[str, date], Any]) -> Any:
        if clave not in hechos:
            try:
                hechos[clave] = lee(*clave)
            except NoVale as e:
                hechos[clave] = e
        if isinstance(hechos[clave], NoVale):
            raise hechos[clave]
        return hechos[clave]

    def velas(self, symbol: str, dia: date) -> dict[datetime, Vela]:
        return self._una_vez(self._velas, (symbol, dia), self._lee_velas)

    def fotos(self, symbol: str, dia: date) -> ro.DiaPublico:
        return self._una_vez(self._fotos, (symbol, dia), self._lee_fotos)

    def suelta(self, hasta: date) -> None:
        """Lo de antes de `hasta` ya no lo necesita ninguna sesion: fuera de la memoria."""
        for hechos in (self._velas, self._fotos):
            for clave in [c for c in hechos if c[1] < hasta]:
                del hechos[clave]


def _dias(inicio: datetime, fin: datetime) -> list[date]:
    ultimo = (fin - UN_MINUTO).date()
    return [inicio.date() + timedelta(days=i) for i in range((ultimo - inicio.date()).days + 1)]


def futuros(publico: Publico, symbol: str, sesion: date) -> dict[str, Any]:
    """El grupo de ohlcv de SESSION_QUERY (app/daily_agg.py), de las velas publicadas."""
    inicio, fin = session_bounds(sesion)
    velas = [v for dia in _dias(inicio, fin) for ts, v in sorted(publico.velas(symbol, dia).items()) if inicio <= ts < fin]
    return {"price_open": velas[0][0], "price_close": velas[-1][3], "price_high": max(v[1] for v in velas),
            "price_low": min(v[2] for v in velas), "volume_usd": sum(v[4] * v[3] for v in velas),
            "cvd_fut_usd": sum((2 * v[5] - v[4]) * v[3] for v in velas), "futures_ohlcv_minutes": len(velas)}


def interes(publico: Publico, symbol: str, sesion: date) -> tuple[dict[str, Any], str | None]:
    """El grupo de open_interest de SESSION_QUERY, con su regla de cobertura, y por que falta si falta."""
    inicio, fin = session_bounds(sesion)
    dias = [publico.fotos(symbol, dia) for dia in _dias(inicio, fin)]
    fotos = {ts: f for d in dias for ts, f in d.fotos.items()}
    esperadas = daily_agg._expected_session_samples(inicio, fin, 300)
    barras = [b for i in range(esperadas) if (b := ro.barra(fotos, inicio + i * ro.CINCO)) is not None]
    if not daily_agg._coverage_complete(len(barras), esperadas):
        porque = "; ".join(d.desfase for d in dias if isinstance(d.desfase, str)) or f"{len(barras)} barras de {esperadas}"
        return {**dict.fromkeys(OI), "oi_5m_samples": len(barras)}, porque
    return {"oi_open": barras[0][0], "oi_high": max(b[1] for b in barras), "oi_low": min(b[2] for b in barras),
            "oi_close": barras[-1][3], "oi_5m_samples": len(barras)}, None


# ---------------------------------------------------------------------------------------------------- que cambia
def cuadra(nuestra: dict[str, Any], nueva: dict[str, Any], campo: str) -> bool:
    a, b = nuestra[campo], nueva[campo]
    if a is None or b is None:
        return a is b
    return abs(a - b) <= MARGEN[campo] * abs(nueva["volume_usd"] if campo == "cvd_fut_usd" else b)


def _a_medias(fila: dict[str, Any], nueva: dict[str, Any]) -> bool:
    """La fila es de un trozo de su sesion: abre o cierra a otra hora, y nada dice que estuviera el 95 % de lo negociado."""
    guardado = fila["volume_usd"]
    return (not all(cuadra(fila, nueva, c) for c in ("price_open", "price_close"))
            and (guardado is None or guardado < daily_agg.SESSION_MIN_COVERAGE_RATIO * nueva["volume_usd"]))


def planea(fila: dict[str, Any], publico: Publico) -> tuple[str, dict[str, Any], str | None]:
    """(clase, los campos que cambian, por que falta el interes abierto). Sin campos: la fila se queda como esta."""
    symbol, sesion, version = fila["symbol"], date.fromisoformat(fila["session_date"]), fila["session_coverage_version"]
    nueva = futuros(publico, symbol, sesion)
    minutos, porque = nueva["futures_ohlcv_minutes"], None
    if version is None and sesion <= ULTIMA_SESION_DIA_UTC:
        oi, porque = interes(publico, symbol, sesion)
        inicio, fin = session_bounds(sesion)
        nueva |= oi | dict.fromkeys(A_NULL) | {
            "session_coverage_version": VERSION_REHECHA, "spot_2v_minutes": 0, "inst_2v_minutes": 0, "cvd_fut_2v_minutes": 0,
            "funding_5m_samples": 0,
            "session_expected_minutes": daily_agg._expected_session_samples(inicio, fin, 60),
            "session_expected_5m_samples": daily_agg._expected_session_samples(inicio, fin, 300)}
        return "rehace", nueva, porque
    cambios: dict[str, Any] = {}
    if not all(cuadra(fila, nueva, c) for c in FUTUROS):
        cambios = {c: nueva[c] for c in FUTUROS} | {"tx_count": None}    # contaba los minutos que habia, no estos
        if version is None and _a_medias(fila, nueva):
            cambios |= dict.fromkeys(DE_CAPTURA)
        if version is not None:
            cambios["futures_ohlcv_minutes"] = minutos
    if version is None:
        oi, porque = interes(publico, symbol, sesion)
        if porque is None and not all(cuadra(fila, oi, c) for c in OI):
            cambios |= {c: oi[c] for c in OI}
    return "corrige", {c: v for c, v in cambios.items() if fila[c] != v}, porque


def _di(valor: Any) -> str:
    return "-" if valor is None else f"{valor:.10g}" if isinstance(valor, float) else str(valor)


# ---------------------------------------------------------------------------------------------------- la base
async def _lee(conn: Any, claves: list[Clave], bloquea: str = "") -> dict[Clave, str]:
    filas = await conn.fetch(CLAVES_SQL + bloquea, [c[0] for c in claves], [c[1] for c in claves])
    return {(f["symbol"], f["session_date"]): f["fila"] for f in filas}


def _misma(a: str | None, b: str | None) -> bool:
    """La misma fila. Una copia de antes de una columna no la trae, y es como traerla sin dato (REV4-N1: inst_2v_minutes)."""
    return a == b or None not in (a, b) and _dichas(a) == _dichas(b)


def _dichas(fila: str) -> dict[str, Any]:
    return {c: v for c, v in json.loads(fila).items() if v is not None}


async def _cerrojos(conn: Any, claves: list[Clave]) -> dict[Clave, str]:
    """Las filas bloqueadas SIN esperar: el ciclo diario las toca en una transaccion larga y no se le puede hacer cola."""
    await conn.execute(f"SET LOCAL lock_timeout = '{CERROJO_S}s'")
    if not await conn.fetchval("SELECT pg_try_advisory_xact_lock(hashtext('repone_sesiones'))"):
        raise S.Cambio("hay otra repone-sesiones escribiendo")
    return await _lee(conn, claves, " FOR UPDATE NOWAIT")


async def escribe(conn: Any, vistas: dict[Clave, str], planes: dict[Clave, dict[str, Any]], carpeta: Path, lote: str) -> None:
    """Todas las filas del lote o ninguna, con la copia en disco antes de confirmar."""
    async with conn.transaction():
        claves = sorted(planes)
        antes = await _cerrojos(conn, claves)
        if any(antes.get(c) != vistas[c] for c in claves):
            raise S.Cambio("la fila cambio entre mirar y escribir")
        en = (await conn.fetchval("SELECT clock_timestamp()")).isoformat()
        for c in claves:
            await daily_agg.pon_sesion(conn, *c, json.dumps(json.loads(antes[c]) | planes[c] | {"updated_at": en}))
        despues = await _lee(conn, claves)
        S._guarda(carpeta / f"{lote}.json.gz", {"lote": lote, "filas": [[c[0], str(c[1]), antes[c], despues[c]] for c in claves]})


async def _minutos_del_lote(conn: Any, lote: list, retencion_h: int) -> tuple[list[tuple], dict]:
    """(los minutos de futuros del lote, con lo de antes y lo que dejo; los que hay ahora). Lo que la retencion ya se llevo no cuenta."""
    limite = await conn.fetchval("SELECT now() - make_interval(hours => $1)", retencion_h)
    todos = [((s, x, t), a, z) for s, x, t, a, z in lote]
    hay = await minuto_entero.filas_de(conn, minuto_entero.FUTUROS, sorted({(k[0], datetime.fromisoformat(k[2])) for k, _, _ in todos}))
    return [m for m in todos if m[0] in hay or datetime.fromisoformat(m[0][2]) >= limite], hay


async def deshace(conn: Any, ruta: Path, *, escribe: bool, retencion_h: int = 168, log: Callable[[str], None] = print) -> int:
    """Cuantas sesiones vuelven a estar como antes del lote, byte a byte, y con ellas los minutos de futuros que rehizo. Todo o nada."""
    lote = S._lee_lote(ruta)
    filas = {(s, date.fromisoformat(d)): (a, z) for s, d, a, z in lote["filas"]}
    async with conn.transaction():
        ahora = await (_cerrojos(conn, sorted(filas)) if escribe else _lee(conn, sorted(filas)))
        minutos, hay = await _minutos_del_lote(conn, lote.get("minutos", []), retencion_h)
        huecos = [(json.loads(a)["id"], a, z) for a, z in lote.get("huecos", [])]
        estan = {i: await conn.fetchval(FILA_HUECO_SQL + (" FOR UPDATE NOWAIT" if escribe else ""), i) for i, _, _ in huecos}
        if (all(_misma(ahora.get(c), a) for c, (a, _) in filas.items()) and all(hay.get(k) == a for k, a, _ in minutos)
                and all(estan[i] == a for i, a, _ in huecos)):
            return 0                                                     # no llego a confirmarse, o ya se deshizo
        if otros := [k for k, _, z in minutos if hay.get(k) != z]:
            raise R.NoDeshace(f"{len(otros)} minutos de futuros ya no son los que dejo este lote (el primero, {otros[0][0]} {otros[0][2]}); "
                              "no se deshace nada")
        if otras := [c for c, (_, z) in filas.items() if not _misma(ahora.get(c), z)]:
            raise R.NoDeshace(f"{len(otras)} sesiones ya no son las que dejo este lote (la primera, {otras[0][0]} {otras[0][1]}); no se "
                              "deshace ninguna")
        if otros := [i for i, _, z in huecos if estan[i] != z]:
            raise R.NoDeshace(f"{len(otros)} huecos ya no son como los dejo este lote (el primero, {otros[0]}); no se deshace nada")
        if escribe:
            for _, a, _ in huecos:
                await data_gap.reabre_repuesto(conn, a, json.dumps(json.loads(a)["recovery_metadata"]))
            for c, (a, _) in filas.items():
                await daily_agg.pon_sesion(conn, *c, a)
            if minutos:
                await minuto_entero.devuelve(conn, minuto_entero.FUTUROS, [(k[0], k[1], datetime.fromisoformat(k[2])) for k, _, _ in minutos],
                                             [a for _, a, _ in minutos if a is not None])
            _, hay = await _minutos_del_lote(conn, lote.get("minutos", []), retencion_h)
            quedan = await _lee(conn, sorted(filas))
            if (not all(_misma(quedan.get(c), a) for c, (a, _) in filas.items()) or any(hay.get(k) != a for k, a, _ in minutos)
                    or [await conn.fetchval(FILA_HUECO_SQL, i) for i, _, _ in huecos] != [a for _, a, _ in huecos]):
                raise R.NoDeshace("lo devuelto no es lo de la copia; no se deshace nada")
    if minutos:
        log(f"minutos de futuros {'devueltos' if escribe else 'que volverian'}={len(minutos)}")
    if huecos:
        log(f"huecos de futuros {'abiertos otra vez' if escribe else 'que se abririan otra vez'}={len(huecos)}")
    return len(filas)


# ---------------------------------------------------------------------------------------------------- el flujo de futuros (CAP-6)
def _colector() -> minuto_entero.Rehace:
    """La tarea de CAP-4 del colector de futuros, con las tres monedas: sus sentencias, su umbral y su regla."""
    from app import scalp_collector

    tarea = scalp_collector.minutos_enteros()
    tarea.activos = dict(WS_SYMBOL_MAP)
    tarea.umbral = scalp_collector.LARGE_TRADE_THRESHOLD_MAP.__getitem__
    return tarea


async def _velas(conn: Any, symbol: str, sesion: date, sin: list[datetime], podado: datetime) -> tuple[float | None, float | None, float]:
    """(peso, referencia, duda) segun las velas de 1 min de Binance: que parte del volumen llevan los minutos `sin`; la suma de la sesion por
    las velas y lo de Bybit en orderflow; y cuanto puede fallar esa suma. None, lo que no se puede decir por falta de velas."""
    ini, fin = session_bounds(sesion)
    v = await conn.fetchrow(VELAS_SQL, symbol, WS_SYMBOL_MAP[symbol], ini, fin, podado, sin)
    esperadas = daily_agg._expected_session_samples(ini, fin, 60)
    peso = 0.0 if not sin else None if v["con_vela"] != len(sin) or not v["binance_usd"] or not daily_agg._coverage_complete(
        v["velas"], esperadas) else v["sin_usd"] / v["binance_usd"]
    if v["velas"] != esperadas or v["cvd"] is None or not v["binance_usd"]:
        return peso, None, 0.0
    # A un minuto de Bybit sin probar le puede faltar, como mucho, lo que Bybit negocia de normal con esa vela de Binance.
    return peso, v["cvd"], DUDA * (v["binance_usd"] + v["bybit_usd"]) + v["dudoso_usd"] * v["bybit_usd"] / v["binance_usd"]


def acierta_mas(antes: float, nueva: float, referencia: float, duda: float) -> bool:
    """Si la referencia, movida `duda` hacia la guardada, sigue mas cerca de la nueva."""
    return (referencia - (antes + nueva) / 2) * (1 if nueva > antes else -1) > duda


async def _planea_flujo(conn: Any, symbol: str, sesion: date, fila: dict[str, Any], podado: datetime,
                        ultima: date, revisa: int) -> tuple[dict[str, Any], str]:
    """(los campos que cambian, lo que se dice). Sin campos la fila se queda como esta; el texto empieza por «sin probar» si es porque faltan
    minutos, y por «se queda» si no esta claro que la nueva acierte mas."""
    if fila["session_coverage_version"] not in (1, 2):
        return {}, "sin probar: la fila es de antes de contar la cobertura"
    f = await daily_agg.flujo_de_sesion(conn, symbol, sesion, podado)
    antes, minutos = fila["cvd_fut_2v_usd"], f"{f['de_orderflow']} minutos de orderflow"
    peso, referencia, duda = await _velas(conn, symbol, sesion, f["sin"], podado)
    if f["sin"]:
        lleva = "sin velas para decir cuanto volumen llevan" if peso is None else f"llevan el {peso * 100:.2f} % del volumen"
        cuales = " ".join(f"{a:%m-%dT%H:%M}" + (f"-{b - UN_MINUTO:%H:%M}" if b - a > UN_MINUTO else "") for a, b in R._tramos(f["sin"])[:12])
        minutos += f"; {len(f['sin'])} que ninguna captura prueba enteros, {lleva} ({cuales}{' ...' if len(R._tramos(f['sin'])) > 12 else ''})"
    if f["cvd"] is not None and antes is not None and abs(antes - f["cvd"]) < 0.01:
        return {}, ""
    sin_probar = f"sin probar: cvd_fut_2v_usd={_di(antes)} se queda; daria {_di(f['cvd'])}: {minutos}"
    if f["cvd"] is None:
        return {}, sin_probar
    dice = (f"cvd_fut_2v_usd={_di(antes)}/{_di(f['cvd'])} cvd_fut_2v_minutes={_di(fila['cvd_fut_2v_minutes'])}/{f['minutos']}: {minutos}")
    if (ultima - sesion).days < revisa and await daily_agg._por_rehacer(conn, symbol, sesion, (ultima - sesion).days) and (
            antes is None or f["minutos"] >= (fila["cvd_fut_2v_minutes"] or 0)          # con menos minutos que los guardados, no la cambia
            and not (f["de_orderflow"] and await daily_agg.futuros_podados(conn, symbol, session_bounds(sesion)[0]))):
        return {}, f"la rehace la pasada de cada hora: {dice}"
    if antes is not None and (peso is None or peso > PESO):
        return {}, sin_probar
    if antes is not None and (referencia is None or not acierta_mas(antes, f["cvd"], referencia, duda)):
        return {}, (f"se queda: cvd_fut_2v_usd={_di(antes)}; daria {_di(f['cvd'])}, y no esta claro que acierte mas: "
                    + ("faltan velas de Binance" if referencia is None else f"las velas de Binance y Bybit suman {_di(referencia)}, con {_di(duda)} de duda")
                    + f"; {minutos}")
    return {"cvd_fut_2v_usd": f["cvd"], "cvd_fut_2v_minutes": f["minutos"]}, dice


async def _planea_institucional(conn: Any, symbol: str, sesion: date, fila: dict[str, Any], ultima: date, revisa: int) -> tuple[dict[str, Any], str]:
    """REV4-N1: inst_delta_usd se quedaba con la suma de antes de reponer un minuto de contado si a otro solo lo tenia orderflow. Lo mismo que
    _planea_flujo: (los campos que cambian, lo que se dice)."""
    if fila["session_coverage_version"] not in (1, 2):
        return {}, ""
    f = await daily_agg.institucional_de_sesion(conn, symbol, sesion)
    antes, cuantos = fila["inst_delta_usd"], fila["inst_2v_minutes"]
    if f["inst"] is None or antes is not None and abs(antes - f["inst"]) < 0.01:
        return {}, ""
    dice = f"inst_delta_usd={_di(antes)}/{_di(f['inst'])} inst_2v_minutes={_di(cuantos)}/{f['minutos']}"
    # Sin nada podado, los minutos de ahora son los de entonces y los que se hayan repuesto; con la cuenta guardada, lo dice ella.
    if antes is not None and (f["podado"] if cuantos is None else f["minutos"] < cuantos):
        return {}, f"se queda: {dice}: ya no estan todos los minutos con los que se sumo"
    if (ultima - sesion).days < revisa and await daily_agg._por_rehacer(conn, symbol, sesion, (ultima - sesion).days):
        return {}, f"la rehace la pasada de cada hora: {dice}"
    return {"inst_delta_usd": f["inst"], "inst_2v_minutes": f["minutos"]}, dice


FUENTE_FLUJO = "scripts.sesiones_repone --flujo"
FIRME_HUECO = timedelta(days=1)            # lo de hoy tapa tambien las ventanas de 4 h, que se suman de las filas de 5 s: esas no se rehacen
HUECOS_FLUJO_SQL = f"""
SELECT id, exchange, symbol, start_ts, end_ts, row_to_json(g)::text AS fila FROM data_gap g
 WHERE feed = 'futures_trades' AND market = 'perpetual' AND exchange = ANY($1::text[]) AND symbol = ANY($2::text[]) AND {BLOQUEA_SQL}
   AND start_ts < $4 AND end_ts > $3 ORDER BY symbol, start_ts, exchange, id"""  # noqa: S608 -- constantes
FILA_HUECO_SQL = "SELECT row_to_json(g)::text FROM data_gap g WHERE id = $1"


def sesiones_de(a: datetime, b: datetime) -> list[date]:
    """Los nombres de las sesiones que tocan [a, b)."""
    dias = (a.date() + timedelta(days=i) for i in range(-1, (b.date() - a.date()).days + 2))
    return [d for d in dias if session_bounds(d)[0] < b and session_bounds(d)[1] > a]


async def _huecos_enteros(conn: Any, ini: date, fin: date, vistas: dict[Clave, str], planes: dict[Clave, dict[str, Any]], podado: datetime,
                          ahora: datetime) -> tuple[list[Any], list[str]]:
    """CAB-2 (CAP6-N5) · (los huecos de operaciones de futuros que ya no lo son, lo que se dice de cada uno). Abierto, /api/daily deja en blanco
    una cifra entera. Pasa a repuesto si una de las dos capturas prueba entero cada uno de sus minutos y la cifra de todas las sesiones que toca,
    guardada o de este lote, es la suma que los incluye."""
    suyos, dice, flujos = [], [], {}
    for g in await conn.fetch(HUECOS_FLUJO_SQL, list(DOS_MERCADOS), list(FUTURES_PAIR_MAP), session_bounds(ini)[0], session_bounds(fin - UN_DIA)[1]):
        a, b = g["start_ts"].replace(second=0, microsecond=0), g["end_ts"]
        quien = f"hueco {g['id']} {g['symbol'].split('USDT')[0]} {g['exchange']} {a:%Y-%m-%dT%H:%M} a {b:%Y-%m-%dT%H:%M}Z"
        minutos = {a + i * UN_MINUTO for i in range(-((a - b) // UN_MINUTO))}
        sesiones = sesiones_de(a, b)
        motivo = "es de las ultimas 24 h" if b > ahora - FIRME_HUECO else ""
        for clave in [(g["symbol"], d) for d in sesiones] if not motivo else ():
            if clave not in vistas:
                motivo = f"toca la sesion {clave[1]}, que no esta en este mes del tramo"
                break
            if clave not in flujos:
                flujos[clave] = await daily_agg.flujo_de_sesion(conn, *clave, podado)
            f, hay = flujos[clave], (json.loads(vistas[clave]) | planes.get(clave, {}))["cvd_fut_2v_usd"]
            if sin := minutos & set(f["sin"]):
                motivo = f"{len(sin)} de sus minutos no los prueba enteros ninguna captura"
                break
            if f["cvd"] is None or hay is None or abs(hay - f["cvd"]) >= 0.01:
                motivo = f"la cifra de la sesion {clave[1]} no es la suma que los incluye"
                break
        if not motivo:
            suyos.append(g)
        dice.append(f"{quien}: " + (f"se queda: {motivo}" if motivo else f"sus {len(minutos)} minutos estan enteros, a repuesto"))
    return suyos, dice


async def _escribe_flujo(conn: Any, vistas: dict[Clave, str], planes: dict[Clave, dict[str, Any]], tarea: Any, tramo: tuple[datetime, datetime] | None,
                         carpeta: Path, lote: str, huecos: Iterable[Any] = ()) -> int:
    """Las sesiones y los minutos del lote o nada, con la copia en disco antes de confirmar. Cuantas filas de minuto cambiaron."""
    async with conn.transaction():
        claves = sorted(planes)
        antes = await _cerrojos(conn, claves)
        if any(antes.get(c) != vistas[c] for c in claves):
            raise S.Cambio("la fila cambio entre mirar y escribir")
        minutos: list[list[Any]] = []
        if tramo:
            plan = await tarea.mira(conn, *tramo)
            tocados = sorted(plan.tocados)
            habia = await minuto_entero.filas_de(conn, minuto_entero.FUTUROS, tocados)
            await tarea.pon(conn, plan)
            hay = await minuto_entero.filas_de(conn, minuto_entero.FUTUROS, tocados)
            minutos = [[*k, habia.get(k), hay[k]] for k in sorted(hay) if hay[k] != habia.get(k)]
        cerrados: list[list[str]] = []
        for g in huecos:
            if await conn.fetchval(FILA_HUECO_SQL + " FOR UPDATE NOWAIT", g["id"]) != g["fila"]:
                raise S.Cambio("un hueco cambio entre mirar y escribir")
            meta = {**json.loads(g["fila"])["recovery_metadata"], "flujo": {"lote": lote, "prueba": "todos sus minutos enteros en futures_trades_agg o en orderflow"}}
            await data_gap.marca_recuperado(conn, g["id"], FUENTE_FLUJO, json.dumps(meta))
            cerrados.append([g["fila"], await conn.fetchval(FILA_HUECO_SQL, g["id"])])
        if not (planes or minutos or cerrados):
            return 0
        en = (await conn.fetchval("SELECT clock_timestamp()")).isoformat()
        for c in claves:
            await daily_agg.pon_sesion(conn, *c, json.dumps(json.loads(antes[c]) | planes[c] | {"updated_at": en}))
        despues = await _lee(conn, claves)
        S._guarda(carpeta / f"{lote}.json.gz", {"lote": lote, "filas": [[c[0], str(c[1]), antes[c], despues[c]] for c in claves],
                                               "minutos": minutos, "huecos": cerrados})
    return len(minutos)


async def repone_flujo(conn: Any, desde: date, hasta: date, *, escribe_: bool, revisa: int, celdas_d: int, minutos_h: int,
                       copias: Path | None = None, log: Callable[[str], None] = print, ahora: datetime | None = None) -> int:
    """`revisa`: DAILY_LOOKBACK_DAYS; `celdas_d`: ORDERFLOW_CELL_RETENTION_DAYS; `minutos_h`: SCALP_MINUTE_RETENTION_HOURS."""
    ahora = ahora or datetime.now(UTC)
    ultima, sale, total, tarea = daily_agg.latest_closed_session_date(ahora), 0, 0, _colector()
    corrida = f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}Z"
    if escribe_:
        R._cabe(copias)
    for ini, fin in reversed(list(meses(desde, hasta))):
        # La primera hora que la retencion se esta llevando ya no se rehace: su fila duraria minutos.
        a = max(session_bounds(ini)[0], ahora.replace(second=0, microsecond=0) - timedelta(hours=minutos_h - 1))
        b = min(session_bounds(fin - UN_DIA)[1] - UN_MINUTO, ahora.replace(second=0, microsecond=0) - MARGEN_VIVO)
        tramo = (a, b) if a <= b else None
        lote, hecho, filas = f"repone-sesiones-{corrida}-{ini}", False, 0
        for vuelta in range(VUELTAS):
            dichas, planes, sin, pasada, iguales, quedan = [], {}, 0, 0, 0, 0
            vistas = {(f["symbol"], f["session_date"]): f["fila"] for f in await conn.fetch(FILAS_SQL, list(FUTURES_PAIR_MAP), ini, fin)}
            for (symbol, sesion), texto in vistas.items():
                fila = json.loads(texto)
                cambios, dice = await _planea_flujo(conn, symbol, sesion, fila, ahora - timedelta(days=celdas_d), ultima, revisa)
                suyos, inst = await _planea_institucional(conn, symbol, sesion, fila, ultima, revisa)
                if cambios | suyos:
                    planes[symbol, sesion] = cambios | suyos
                sin, pasada = sin + dice.startswith("sin probar"), pasada + any(x.startswith("la rehace") for x in (dice, inst))
                iguales, quedan = iguales + (not (dice or inst)), quedan + any(x.startswith("se queda") for x in (dice, inst))
                dichas += [f"{sesion} {symbol.split('USDT')[0]} {x}" for x in (dice, inst) if x]
            plan = await tarea.mira(conn, *tramo) if tramo else minuto_entero.Plan()
            for r in plan.rehechos:
                dichas.append("minuto " + tarea._dice(r))
            huecos, de_huecos = await _huecos_enteros(conn, ini, fin, vistas, planes, ahora - timedelta(days=celdas_d), ahora)
            dichas += de_huecos
            dichas += ["minuto sin rehacer, oimos mas que orderflow: " + tarea._dice(r) for r in plan.no]
            if not (escribe_ and (planes or plan.tocados or huecos)):
                break
            try:
                filas = await _escribe_flujo(conn, vistas, planes, tarea, tramo, copias, lote, huecos)
                hecho = bool(planes or filas or huecos)
                break
            except (S.Cambio, asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
                if vuelta == VUELTAS - 1:
                    dichas.append(f"{ini:%Y-%m} sin escribir: la tabla esta ocupada")
                    sin, planes, huecos = sin + len(planes) + bool(huecos), {}, []
                await asyncio.sleep(vuelta + 1)
        for linea in dichas:
            log(linea)
        log(f"{ini:%Y-%m} sesiones={len(vistas)} {'cambiadas' if hecho else 'cambiarian'}={len(planes)} iguales={iguales} se_quedan={quedan} sin_probar={sin} "
            f"de_la_pasada={pasada} minutos={len(plan.rehechos)}" + (f" huecos={len(huecos)}" if huecos else "") + (f" filas={filas} lote={lote}" if hecho else "" if escribe_ else " ensayo"))
        total += len(planes)
        sale = max(sale, 2 * bool(sin))
    log(f"total {'cambiadas' if escribe_ else 'cambiarian'}={total}")
    return sale


# ---------------------------------------------------------------------------------------------------- la corrida
def meses(desde: date, hasta: date) -> Iterable[tuple[date, date]]:
    """[desde, hasta) partido por meses."""
    while desde < hasta:
        fin = min(hasta, (desde.replace(day=1) + timedelta(days=32)).replace(day=1))
        yield desde, fin
        desde = fin


def mira(vistas: dict[Clave, str], publico: Publico, limite: date, log: Callable[[str], None]) -> tuple[dict[Clave, dict], int]:
    """(lo que cambia de cada fila, cuantas se quedan sin mirar), y lo dice linea a linea."""
    planes: dict[Clave, dict[str, Any]] = {}
    sin = 0
    for (symbol, sesion), texto in vistas.items():
        quien = f"{sesion} {symbol.split('USDT')[0]}"
        if sesion > limite:
            log(f"{quien} sin mirar: la pasada diaria aun puede rehacerla desde ohlcv; primero, sus velas")
            sin += 1
            continue
        if getattr(publico.red, "frenados", None):
            log(f"{quien} sin mirar: el servidor freno las peticiones; esperar 30 minutos")
            sin += 1
            continue
        publico.suelta(sesion - UN_DIA)
        fila = json.loads(texto)
        try:
            clase, cambios, porque = planea(fila, publico)
        except NoVale as e:
            log(f"{quien} sin mirar: {e}")
            sin += 1
            continue
        if cambios:
            planes[symbol, sesion] = cambios
            log(f"{quien} {clase} " + " ".join(f"{c}={_di(fila[c])}/{_di(cambios[c])}" for c in MIRADAS
                                               if c in cambios and cambios[c] != fila[c]))
        if porque:
            log(f"{quien} sin interes abierto: {porque}")
    return planes, sin


async def repone(conn: Any, red: Any, desde: date, hasta: date, *, escribe_: bool, revisa: int, copias: Path | None = None,
                 log: Callable[[str], None] = print) -> int:
    """`revisa`: DAILY_LOOKBACK_DAYS, las sesiones que el ciclo diario todavia mira."""
    limite, sale, total = daily_agg.latest_closed_session_date() - timedelta(days=revisa), 0, 0
    corrida = f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}Z"
    if escribe_:
        R._cabe(copias)
    for ini, fin in reversed(list(meses(desde, hasta))):
        lote, hecho = f"repone-sesiones-{corrida}-{ini}", False
        with tempfile.TemporaryDirectory(prefix="repone-sesiones-", dir=R.CARPETA_BAJADAS) as tmp:
            for vuelta in range(VUELTAS):
                dichas: list[str] = []
                vistas = {(f["symbol"], f["session_date"]): f["fila"] for f in await conn.fetch(FILAS_SQL, list(FUTURES_PAIR_MAP), ini, fin)}
                planes, sin = mira(vistas, Publico(red, Path(tmp)), limite, dichas.append)
                if not (escribe_ and planes):
                    break
                try:
                    await escribe(conn, vistas, planes, copias, lote)
                    hecho = True
                    break
                except (S.Cambio, asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
                    if vuelta == VUELTAS - 1:
                        dichas.append(f"{ini:%Y-%m} sin escribir: la tabla esta ocupada")
                        sin, planes = sin + len(planes), {}
                    await asyncio.sleep(vuelta + 1)
        for linea in dichas:
            log(linea)
        log(f"{ini:%Y-%m} sesiones={len(vistas)} {'cambiadas' if hecho else 'cambiarian'}={len(planes)} "
            f"iguales={len(vistas) - len(planes) - sin} sin_mirar={sin}" + (f" lote={lote}" if hecho else "" if escribe_ else " ensayo"))
        total += len(planes)
        sale = max(sale, 2 * bool(sin))
        if getattr(red, "frenados", None):
            break
    if total:
        for campo, motivo in SIN_FUENTE.items():
            log(f"sin dato en lo rehecho: {campo}: {motivo}")
    log(f"total {'cambiadas' if escribe_ else 'cambiarian'}={total}")
    return sale


def baja(red: Any, carpeta: Path, desde: date, hasta: date, log: Callable[[str], None] = print) -> int:
    """Sin base: deja en CARPETA, comprobado, lo que piden las sesiones [desde, hasta), y todo junto en CARPETA.tar. Lo que ya esta no se
    vuelve a pedir: la misma orden sigue por donde iba."""
    carpeta.mkdir(parents=True, exist_ok=True)
    publico, malos, nombres = Publico(red, carpeta), 0, []
    for dia in _dias(session_bounds(desde)[0], session_bounds(hasta - UN_DIA)[1]):
        publico.suelta(dia)
        for symbol, par in FUTURES_PAIR_MAP.items():
            for que, lee in (("1m", publico.velas), ("metrics", publico.fotos)):
                suyos = [n for n in ro.ficheros("open_interest", par, dia) if f"-{que}-" in n]
                if getattr(red, "frenados", None):
                    log("el servidor freno las peticiones; esperar 30 minutos y repetir la misma orden")
                    return 2
                try:
                    lee(symbol, dia)
                    nombres += suyos
                except NoVale as e:
                    log(f"{dia} {symbol.split('USDT')[0]}: {e}")
                    malos += 1
                    for n in suyos:
                        if que in str(e):                                # el de velas puede ser bueno aunque falle el de metrics
                            (carpeta / n).unlink(missing_ok=True)
    junto = carpeta.with_name(carpeta.name + ".tar")
    with junto.open("wb") as f:
        f.write(CABECERA_FICHEROS)
        with tarfile.open(fileobj=f, mode="w") as t:
            for n in nombres:
                t.add(carpeta / n, arcname=n)
    with junto.open("rb") as f:
        log(f"{junto} ficheros={len(nombres)} bytes={junto.stat().st_size} no_valen={malos} "
            f"sha256={hashlib.file_digest(f, 'sha256').hexdigest()}")
    return 2 * bool(malos)


async def _corre(args: argparse.Namespace) -> int:
    from app.config import get_settings

    carpeta = Path(os.environ.get("STATE_DIRECTORY") or CARPETA_COPIAS)
    async with R._conexion(args.dsn) as conn:
        try:
            if args.flujo:
                s = get_settings()
                return await repone_flujo(conn, args.desde, args.hasta, escribe_=args.escribe, revisa=s.DAILY_LOOKBACK_DAYS,
                                          celdas_d=s.ORDERFLOW_CELL_RETENTION_DAYS, minutos_h=s.SCALP_MINUTE_RETENTION_HOURS, copias=carpeta)
            if not args.deshace:
                red = Recibidos(args.ficheros, args.sha256) if args.ficheros else S.Despacio()
                return await repone(conn, red, args.desde, args.hasta, escribe_=args.escribe,
                                    revisa=get_settings().DAILY_LOOKBACK_DAYS, copias=carpeta)
            cuantas = await deshace(conn, carpeta / f"{args.deshace}.json.gz", escribe=args.escribe,
                                    retencion_h=get_settings().SCALP_MINUTE_RETENTION_HOURS)
            print(f"sesiones={cuantas} {'deshecho' if args.escribe else 'ensayo'}")
            return 0
        except (R.SinCopia, R.NoDeshace) as e:
            print(f"NO: {e}")
        except (S.Cambio, asyncpg.LockNotAvailableError):
            print("NO: la tabla esta ocupada; no se ha tocado nada")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("--dsn", help="por defecto, el del servicio")
    ap.add_argument("--desde", type=S._fecha, help="AAAA-MM-DD, nombre de la sesion; entra")
    ap.add_argument("--hasta", type=S._fecha, help="igual; no entra")
    ap.add_argument("--deshace", metavar="LOTE")
    ap.add_argument("--ficheros", type=Path, metavar="FICHERO", help="lo que dejo --baja, en vez de la red; con su --sha256")
    ap.add_argument("--sha256", metavar="HUELLA")
    ap.add_argument("--baja", type=Path, metavar="CARPETA", help="sin base: bajar los ficheros a CARPETA y juntarlos en CARPETA.tar")
    ap.add_argument("--flujo", action="store_true", help="solo cvd_fut_2v_usd y sus minutos, desde orderflow, sin red")
    ap.add_argument("--escribe", action="store_true")
    S.R.TR.argumento(ap)
    args = ap.parse_args(argv)
    S.R.TR.instala(args.techo)
    if args.deshace:
        if args.desde or args.hasta or args.ficheros or args.sha256 or args.baja or args.flujo or not LOTE.fullmatch(args.deshace):
            ap.error("--deshace va solo, con el nombre de un lote")
    elif not (args.desde and args.hasta and args.desde < args.hasta):
        ap.error("faltan --desde y --hasta (posterior)")
    if args.flujo and (args.ficheros or args.sha256 or args.baja):
        ap.error("--flujo no lee ningun fichero")
    if bool(args.ficheros) != bool(args.sha256) or (args.baja and (args.ficheros or args.escribe)):
        ap.error("--ficheros va con su --sha256, y --baja, sin ninguno de los dos ni --escribe")
    if args.baja:
        return baja(S.Despacio(), args.baja, args.desde, args.hasta)
    return asyncio.run(_corre(args))


if __name__ == "__main__":
    sys.exit(main())

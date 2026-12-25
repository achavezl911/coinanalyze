"""LR10 · repone en spot_trades_agg los minutos que perdieron los cortes, desde los ficheros publicos diarios.

USO (en 140, por la puerta: coin-op repone-spot ...; el programa corre como el servicio y toma su base):
  coin-op repone-spot --desde AAAA-MM-DD --hasta AAAA-MM-DD [--enteros] [--escribe]
                                                                    dias enteros UTC; el de --hasta no entra
  coin-op repone-spot --deshace LOTE [--escribe]
Sin --escribe hace lo mismo, bajadas y contraste incluidos, menos escribir.

LA FUENTE. Un fichero por dia, moneda y mercado: aggTrades de contado de Binance (data.binance.vision, con su sha256) y operaciones de
contado de Bybit (public.bybit.com, que no publica huella). Ninguna API. El colector escucha @aggTrade y publicTrade: son esas
operaciones, una a una. Los formatos y sus comprobaciones son los de tools/archivo/publico_spot.py; la bajada, el disco y la copia, los de
scripts/orderflow_repone.py. Un fichero vale entero o no vale: huella, cortado, otro dia, un numero de operacion que falta o se
repite. De uno que no esta o no vale no se escribe nada, se dice y la salida es 2.

EL MINUTO LO HACE EL COLECTOR: Bucket.add de app/ws_collector.py con sus umbrales, en el orden de los numeros de operacion. La
combinada, la misma sentencia del vivo (COMBINADA_SQL): solo si estan los dos mercados, o si el vivo ya la tenia. Un minuto
sin operaciones en el fichero no deja fila, como en el vivo.

QUE MINUTOS. Los que no tienen fila, y los que el vivo dejo a medias (covered_seconds distinto de 60) si el fichero prueba que son
cortos: mas operaciones, y en cada importe tanto o mas. Si el vivo tiene algo que el fichero no trae, no se toca y se dice. Un minuto que
dice 60 no se toca sin --enteros. Tampoco uno mas viejo que lo que guarda la tabla (HARD_DATA_RETENTION_DAYS).

CON --enteros, ademas de lo anterior y en el mismo lote, dos clases de minutos que el vivo escribio (LR10-R):
  - el que dice 60 y es corto. La prueba es la de arriba, mas el contraste: menos operaciones que el fichero, ningun importe por
    encima, y cinco iguales a cada lado. Se escribe entero. El dueno de la tabla lo recibe aparte y solo lo cambia si la fila sigue
    siendo, cifra a cifra, la que se comparo.
  - el que no dice cuantos segundos cubre (NULL: todo lo de antes del 2026-08-26 23:12Z) y sale igual que el fichero: pasa a decir
    60 y sus cifras no cambian. Si el fichero lo prueba corto se escribe entero, como siempre.
Al que tiene algo que el fichero no trae no se le toca, y se dice a que hora esta. Se miran asi los 1440 minutos: hacen falta los
ficheros de los dos mercados y las tres monedas de cada dia.

EL CONTRASTE, hueco a hueco. A cada lado, los CERCA minutos enteros del vivo mas cercanos (en otro dia si hace falta, hasta
VENTANA) tienen que salir iguales del fichero: la misma cuenta y los mismos importes, salvo el ultimo digito de la suma
(publico_spot.REDONDEO). Uno que tenga algo que el fichero no trae, o que no haya cinco, y ese hueco no se escribe. Uno que el fichero
prueba corto (el ultimo antes de un corte dice 60 y a veces lo es) ni cuenta ni estorba: se salta, no se toca, y se busca mas lejos. Los
repuestos no sirven de contraste. Las filas de antes de que existiera covered_seconds (NULL) no dicen si estan enteras: sirven las que
el fichero confirma.

LA MARCA. Cada tramo repuesto deja una fila en data_gap (feed spot_trades, del mercado y la moneda), ya cerrada, con el lote, el
fichero y su sha256 en recovery_metadata.repone. Un hueco que ya estuviera declarado se cierra cuando todos sus minutos estan.
La de un tramo que pasa de NULL a 60 lleva solo_segundos: esos minutos son del vivo y siguen sirviendo de contraste.

LAS CIFRAS GUARDADAS que salen de esos minutos: cvd_spot_usd, inst_delta_usd y sus dos cuentas en daily_session_agg (y con ellas las
generadas cvd_diff_usd y cvd_diff_2v_usd). Las rehace compute_session, en la misma transaccion. Las fotos de lo que se publico en su
momento (metrics_snapshot, daily_verdict_snapshot, signal_observation...) no se tocan.

UN DIA, UN LOTE, UNA TRANSACCION. Antes de confirmar se guarda en disco LOTE.json.gz (y su .sha256) con cada fila como estaba y como
queda. Si la corrida muere, el dia esta entero o no esta. --deshace lo devuelve todo, o nada si algo ya no es lo que el lote dejo: un lote
posterior comparte sesion con el del dia de antes, asi que se deshacen del ultimo al primero.

Salida: 0 hecho o nada que hacer; 1 no se puede (sin copia, el lote no vale); 2 algo queda sin reponer, y se dice que dia y por que.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg

RAIZ = Path(__file__).resolve().parents[1]
for _p in (str(RAIZ), str(RAIZ / "tools/archivo")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import publico_spot as ps  # noqa: E402

from app import daily_agg  # noqa: E402
from app.config import WS_SYMBOL_MAP  # noqa: E402
from app.data_gaps import BLOQUEA_SQL  # noqa: E402
from app.datos import data_gap, spot_trades_agg  # noqa: E402
from app.metrics import session_bounds  # noqa: E402
from app.ws_collector import WHALE_TRADE_THRESHOLD, Bucket  # noqa: E402
from scripts import orderflow_repone as R  # noqa: E402

FUENTE = "scripts.spot_repone"
CARPETA_COPIAS = Path("/var/lib/coinalyze/repone-spot")
CERCA = 5                                  # minutos enteros del vivo que tienen que cuadrar a cada lado de un hueco
VENTANA = timedelta(days=2)                # hasta donde se buscan
CERROJO_S = 3                              # lo que se espera por la tabla: mas, y detras esperaria el vivo
VUELTAS = 5
# La maquina sale a internet por la misma direccion que la captura: de una en una, despacio, y al primer freno se para.
PAUSA_S = {"data.binance.vision": 2.0, "public.bybit.com": 5.0}
FRENO = (403, 418, 429)
INTENTOS = 3
LOTE = re.compile(r"repone-spot-\d{8}T\d{12}Z-(\d{4}-\d\d-\d\d)", re.ASCII)
COLUMNAS = ("ts", "symbol", "exchange", *ps.IMPORTES, "trade_count", "covered_seconds")
PIERNA = tuple[str, str]                   # (moneda, mercado)

FILAS_SQL = f"SELECT {', '.join(COLUMNAS)} FROM spot_trades_agg WHERE interval='1min' AND ts >= $1 AND ts < $2"  # noqa: S608 -- constantes
# Todo lo que un lote puede cambiar de un dia, fila a fila y con todas sus cifras.
DIA_SQL = """
SELECT symbol, exchange, extract(epoch FROM ts)::bigint AS t, row_to_json(s)::text AS fila FROM spot_trades_agg s
 WHERE interval='1min' AND ts >= $1 AND ts < $2"""
MARCAS_SQL = """
SELECT symbol, exchange, start_ts, end_ts FROM data_gap
 WHERE feed='spot_trades' AND detection_source=$1 AND start_ts < $3 AND end_ts > $2
   AND recovery_metadata->'repone'->'solo_segundos' IS NULL"""
HUECOS_SQL = f"""
SELECT id, symbol, exchange, start_ts, end_ts, recovery_metadata, row_to_json(g)::text AS fila FROM data_gap g
 WHERE feed='spot_trades' AND market='spot' AND symbol=$1 AND exchange=$2 AND start_ts < $4 AND end_ts > $3 AND {BLOQUEA_SQL}
 ORDER BY id FOR UPDATE NOWAIT"""  # noqa: S608 -- BLOQUEA_SQL es una constante del modulo
SESIONES_SQL = """
SELECT symbol, session_date, cvd_spot_usd, inst_delta_usd, spot_2v_minutes, inst_2v_minutes, updated_at FROM daily_session_agg
 WHERE symbol = ANY($1::text[]) AND session_date = ANY($2::date[]) ORDER BY symbol, session_date"""
SIMBOLO = {activo: symbol for symbol, activo in WS_SYMBOL_MAP.items()}


class Cambio(Exception):
    """Entre mirar y escribir, la base cambio (o no dio el cerrojo): se vuelve a mirar."""


# ---------------------------------------------------------------------------------------------------- los ficheros
class Despacio(R.Red):
    """La red de orderflow_repone, de una en una, con pausa por servidor, y sin insistir a uno que frena."""

    def __init__(self) -> None:
        super().__init__(INTENTOS)
        self.ultima: dict[str, float] = {}

    def _abre(self, url: str) -> Any:
        req = urllib.request.Request(url, headers={"User-Agent": "python-urllib"})
        if req.host in self.frenados:
            raise R.Pendiente(f"{req.host} freno las peticiones: no se le pide nada mas; esperar 30 minutos")
        for i in range(self.intentos):
            time.sleep(max(0.0, self.ultima.get(req.host, float("-inf")) + PAUSA_S.get(req.host, 0.0) - time.monotonic()))
            try:
                self.peticiones += 1
                return urllib.request.urlopen(req, timeout=60)
            except urllib.error.HTTPError as e:
                if e.code in FRENO:
                    self.frenados.add(req.host)
                if e.code < 500 or i == self.intentos - 1:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if i == self.intentos - 1:
                    raise
            finally:
                self.ultima[req.host] = time.monotonic()
        raise RuntimeError("inalcanzable")


@dataclass
class Dia:
    nombre: str
    sha256: str
    minutos: dict[int, Bucket]             # segundo UTC en que empieza -> lo que habria sumado el colector


def _lineas(f: Path) -> Iterator[str]:
    if f.suffix == ".zip":
        with zipfile.ZipFile(f) as z:
            if z.namelist() != [f.stem + ".csv"]:
                raise ps.Malo(f"{f.name}: no trae {f.stem}.csv y nada mas")
            with z.open(f.stem + ".csv") as crudo:
                yield from io.TextIOWrapper(crudo, encoding="ascii")
    else:
        with gzip.open(f, "rt", encoding="ascii") as texto:
            yield from texto


def _minutos(carpeta: Path, venue: str, activo: str, dia: date) -> dict[int, Bucket]:
    """Los minutos de un fichero ya bajado, sumados segun se lee: el de BTC entero en memoria pide mas de 700 MB. Las comprobaciones son
    las de publico_spot.operaciones; si algo no cuadra a la primera (tambien si solo esta desordenado), lo lee y lo juzga ella."""
    f, umbral, ini = ps.ruta(carpeta, venue, activo, dia), WHALE_TRADE_THRESHOLD[activo], ps._inicio_ms(dia)
    convierte = ps._op_binance if venue == "binance" else ps._op_bybit
    hechos: dict[int, Bucket] = {}
    antes: int | None = None
    primera = ultima = 0
    try:
        for n, linea in enumerate(csv.reader(_lineas(f))):
            if n == 0 and not linea[0].isdigit():
                if venue == "bybit" and linea[:5] != ["id", "timestamp", "price", "volume", "side"]:
                    raise ValueError
                continue
            num, ms, precio, cantidad, compra = convierte(linea)
            if not (ini <= ms < ini + ps.DIA_MS and 0 < precio < float("inf") and 0 < cantidad < float("inf")):
                raise ValueError
            if antes is None:
                primera, ultima = ms, ms
                if venue == "bybit" and num != 1:
                    raise ValueError
            elif num != antes + 1:
                raise ValueError
            antes, primera, ultima = num, min(primera, ms), max(ultima, ms)
            t = ms // 60_000 * 60
            if t not in hechos:
                hechos[t] = Bucket()
            hechos[t].add(precio * cantidad, compra, umbral)
        if antes is None or venue == "bybit" and max(primera - ini, ini + ps.DIA_MS - ultima) > ps.BORDE_MS:
            raise ValueError
        return hechos
    except (OSError, EOFError, ValueError, IndexError, csv.Error, zlib.error, zipfile.BadZipFile):
        hechos = {}
        for _, ms, precio, cantidad, compra in ps.operaciones(carpeta, venue, activo, dia):
            hechos.setdefault(ms // 60_000 * 60, Bucket()).add(precio * cantidad, compra, umbral)
        return hechos


class Ficheros:
    """Los ficheros de una corrida: cada uno se baja una vez, a una carpeta que se borra, y de el quedan sus 1440 minutos."""

    def __init__(self, red: Any) -> None:
        self.red = red
        self.hechos: dict[tuple[str, str, date], Dia | str] = {}

    def dia(self, venue: str, activo: str, dia: date) -> Dia | str:
        """El dia, o por que no se puede usar."""
        clave = (venue, activo, dia)
        if clave not in self.hechos:
            try:
                self.hechos[clave] = self._trae(venue, activo, dia)
            except (R.Pendiente, ps.Malo) as e:
                self.hechos[clave] = str(e)
        return self.hechos[clave]

    def _trae(self, venue: str, activo: str, dia: date) -> Dia:
        if dia >= datetime.now(UTC).date():
            raise R.Pendiente(f"fichero del {dia}: el dia no ha acabado")
        with tempfile.TemporaryDirectory(dir=R.CARPETA_BAJADAS, prefix="repone-spot-") as c:
            destino = ps.ruta(Path(c), venue, activo, dia)
            url = ps.URL[venue].format(par=ps.par_de(venue, activo), fichero=destino.name)
            suma = ""
            for f in [destino.with_name(destino.name + ".CHECKSUM"), destino] if venue == "binance" else [destino]:
                with f.open("wb") as sitio:
                    suma = self.red.baja(url + f.name.removeprefix(destino.name), sitio)
                if suma is None:
                    raise R.Pendiente(f"{destino.name}: sin publicar")
            if venue == "binance":
                sello = destino.with_name(destino.name + ".CHECKSUM").read_text(encoding="ascii", errors="replace").split()
                if sello != [suma, destino.name]:
                    raise ps.Malo(f"{destino.name}: su sha256 no es el del CHECKSUM")
            return Dia(destino.name, suma, _minutos(Path(c), venue, activo, dia))

    def suelta(self, antes_de: date) -> None:
        self.hechos = {k: x for k, x in self.hechos.items() if k[2] >= antes_de}


# ---------------------------------------------------------------------------------------------------- que se repone
@dataclass
class Fila:
    cubo: Bucket
    cubiertos: int | None


@dataclass
class Plan:
    dia: date
    faltan: int = 0                                                      # minutos de un mercado sin fila que el fichero si tiene
    cortos: int = 0
    cortos_de_60: int = 0
    pone: dict[PIERNA, dict[int, Bucket]] = field(default_factory=dict)
    de_60: dict[PIERNA, dict[int, Bucket]] = field(default_factory=dict)  # los que dicen 60 y son cortos, como los trae el fichero
    sin_segundos: dict[PIERNA, set[int]] = field(default_factory=dict)   # NULL e iguales que el fichero
    ficheros: dict[PIERNA, Dia] = field(default_factory=dict)            # de los mercados con algo que escribir
    combina: set[tuple[str, int]] = field(default_factory=set)           # (moneda, minuto) cuya combinada se rehace
    sin: dict[tuple[str, str, str], list[int]] = field(default_factory=dict)         # (moneda, mercado, motivo) -> minutos
    sesiones: list[tuple[dict, dict]] = field(default_factory=list)      # las que cambio el lote: (antes, despues)

    @property
    def minutos(self) -> int:
        return len(self.combina)

    def deja(self, activo: str, venue: str, motivo: str, minutos: Iterable[int]) -> None:
        self.sin.setdefault((activo, venue, motivo), []).extend(minutos)


def _seg(t: datetime) -> int:
    return int(t.timestamp())


def _hora(t: int) -> datetime:
    return datetime.fromtimestamp(t, UTC)


def _dia_de(t: int) -> date:
    return _hora(t).date()


def juzga(m: Bucket, p: Bucket | None) -> str:
    """Un minuto del vivo que no consta entero, contra el fichero: "igual", "corto", o por que no se sabe."""
    if p is None:
        return "el vivo tiene operaciones que el fichero no trae"
    if ps.compara(m, p)[0] in ("exacto", "al redondeo"):
        return "igual"
    cabe = all(getattr(m, c) <= getattr(p, c) * (1 + ps.REDONDEO) for c in ps.IMPORTES)
    return "corto" if cabe and m.trade_count < p.trade_count else "el vivo tiene operaciones que el fichero no trae"


def _contraste(filas: dict[int, Fila], repuestos: set[int], fichero: Callable[[date], Dia | str], desde: int, paso: int,
               tope: int) -> str | None:
    """None si los CERCA minutos enteros del vivo mas cercanos a ese lado cuadran; si no, por que. `desde` ya es de fuera del hueco.
    Al que el fichero prueba corto se le salta."""
    vistos, t = 0, desde
    while vistos < CERCA:
        if (t - tope) * paso >= 0:
            return f"no hay {CERCA} minutos enteros a cada lado"
        m = filas.get(t)
        if m is not None and t not in repuestos and m.cubiertos in (60, None):
            d = fichero(_dia_de(t))
            if isinstance(d, str):
                return f"contraste: {d}"
            dice = juzga(m.cubo, d.minutos.get(t))
            if dice not in ("igual", "corto") and m.cubiertos == 60:
                return "un minuto entero de al lado no cuadra"
            vistos += dice == "igual"
        t += 60 * paso
    return None


def _de_un_dia(dia: date) -> tuple[int, int]:
    ini = _seg(datetime(dia.year, dia.month, dia.day, tzinfo=UTC))
    return ini, ini + 86_400


def planea(dia: date, filas: dict[tuple[str, str], dict[int, Fila]], repuestos: dict[PIERNA, set[int]], ficheros: Ficheros,
           limite: datetime, enteros: bool = False) -> Plan:
    plan, (ini, fin) = Plan(dia), _de_un_dia(dia)
    minutos = [t for t in range(ini, fin, 60) if t >= _seg(limite)]
    margen = int(VENTANA.total_seconds())
    for activo in SIMBOLO:
        for venue in ps.VENUES:
            suyas, pierna = filas.get((activo, venue), {}), (activo, venue)
            dudosos = [t for t in minutos if enteros or t not in suyas or suyas[t].cubiertos != 60]
            if not dudosos:
                continue
            d = ficheros.dia(venue, activo, dia)
            if isinstance(d, str):
                plan.deja(activo, venue, d, dudosos)
                continue
            pone: dict[int, Bucket] = {}
            sin_segundos: set[int] = set()
            for t in dudosos:
                publico = d.minutos.get(t)
                if t in suyas:
                    dice = juzga(suyas[t].cubo, publico)
                    if dice == "corto":
                        plan.cortos_de_60 += suyas[t].cubiertos == 60
                        plan.cortos += suyas[t].cubiertos != 60
                    elif dice != "igual":
                        plan.deja(activo, venue, dice, [t])
                    elif enteros and suyas[t].cubiertos is None:
                        sin_segundos.add(t)
                    if dice != "corto":
                        continue
                elif publico is None:                    # sin operaciones: el vivo tampoco deja fila
                    continue
                else:
                    plan.faltan += 1
                pone[t] = publico
            for a, b in R._tramos([_hora(t) for t in sorted(pone)]):
                desde, hasta = _seg(a), _seg(b)
                mal = None
                for lado in ((desde - 60, -1, ini - margen), (hasta, 1, fin + margen)):
                    mal = mal or _contraste(suyas, repuestos.get(pierna, set()),
                                            lambda x, v=venue, s=activo: ficheros.dia(v, s, x), *lado)
                if mal:
                    plan.deja(activo, venue, mal, range(desde, hasta, 60))
                    for t in range(desde, hasta, 60):
                        del pone[t]
            de_60 = {t: pone.pop(t) for t in list(pone) if t in suyas and suyas[t].cubiertos == 60}
            for donde, que in ((plan.pone, pone), (plan.de_60, de_60), (plan.sin_segundos, sin_segundos)):
                if que:
                    donde[pierna], plan.ficheros[pierna] = que, d
        hay = [set(filas.get((activo, v), {})) | set(plan.pone.get((activo, v), {})) for v in ps.VENUES]
        nuevos = {t for v in ps.VENUES for que in (plan.pone, plan.de_60, plan.sin_segundos) for t in que.get((activo, v), ())}
        combinadas = set(filas.get((activo, "combined"), {}))
        # Con los dos mercados y sin combinada tampoco lo ve ningun lector: es el mismo minuto que falta.
        plan.combina |= {(activo, t) for t in minutos if t in hay[0] & hay[1] and (t in nuevos or t not in combinadas)}
        # La combinada de un minuto en que el otro mercado callo (COMB1) tiene solo la fila de uno: si esa cambia, la suma tambien.
        plan.combina |= {(activo, t) for t in nuevos & combinadas}
    return plan


# ---------------------------------------------------------------------------------------------------- escribir un dia
def _sesiones(plan: Plan) -> list[tuple[str, date]]:
    """Las sesiones que leen alguna combinada tocada."""
    tocadas = set()
    for s in (plan.dia, plan.dia + timedelta(days=1)):
        a, b = map(_seg, session_bounds(s))
        tocadas |= {(SIMBOLO[activo], s) for activo, t in plan.combina if a <= t < b}
    return sorted(tocadas)


async def _filas_del_dia(conn: Any, dia: date) -> dict[tuple[str, str, int], str]:
    return {(f["symbol"], f["exchange"], f["t"]): f["fila"] for f in await conn.fetch(DIA_SQL, *map(_hora, _de_un_dia(dia)))}


async def _lee_sesiones(conn: Any, claves: Iterable[tuple[str, date]], bloquea: str = "") -> dict[tuple[str, date], dict]:
    claves = set(claves)
    filas = await conn.fetch(SESIONES_SQL + bloquea, sorted({s for s, _ in claves}), sorted({d for _, d in claves}))
    return {(f["symbol"], f["session_date"]): {**dict(f), "session_date": str(f["session_date"]), "updated_at": f["updated_at"].isoformat()}
            for f in filas if (f["symbol"], f["session_date"]) in claves}


async def _cierra_huecos(conn: Any, plan: Plan, pierna: PIERNA, meta: dict, ahora: dict) -> list[tuple[int, str]]:
    """Los huecos declarados de ese mercado con TODOS sus minutos ya en la tabla y enteros (o sin operaciones en el fichero)."""
    cerrados = []
    ini, fin = _de_un_dia(plan.dia)
    for g in await conn.fetch(HUECOS_SQL, *pierna, _hora(ini), _hora(fin)):
        enteros = {t for (s, v, t), f in ahora.items() if (s, v) == pierna and json.loads(f)["covered_seconds"] == 60}
        desde, hasta = _seg(g["start_ts"]) // 60 * 60, g["end_ts"].timestamp()
        if desde < ini or hasta > fin:
            enteros |= {_seg(f["ts"]) for f in await conn.fetch(FILAS_SQL + " AND symbol=$3 AND exchange=$4 AND covered_seconds=60",
                                                                _hora(desde), g["end_ts"], *pierna)}
        calma = {t for t in range(ini, fin, 60) if t not in plan.ficheros[pierna].minutos}
        if all(t in enteros or t in calma for t in range(desde, int(-(-hasta // 1)), 60)):
            await data_gap.marca_recuperado(conn, g["id"], FUENTE, json.dumps({**json.loads(g["recovery_metadata"]), "repone": meta}))
            cerrados.append((g["id"], g["fila"]))
    return cerrados


async def escribe_dia(conn: Any, plan: Plan, antes: dict[tuple[str, str, int], str], carpeta: Path, lote: str) -> int:
    """El dia entero en una transaccion; la copia, en disco antes de confirmar. Devuelve cuantas filas puso o cambio."""
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{CERROJO_S}s'")
        # Las sesiones primero y sin esperar: el ciclo diario las escribe y despues borra de esta tabla.
        sesiones = await _lee_sesiones(conn, _sesiones(plan), " FOR UPDATE NOWAIT")
        await spot_trades_agg.cerrojo(conn)
        if await _filas_del_dia(conn, plan.dia) != antes:
            raise Cambio("la tabla cambio mientras se miraba")
        records = [(_hora(t), activo, venue, *(getattr(p, c) for c in ps.IMPORTES), p.trade_count)
                   for (activo, venue), pone in sorted(plan.pone.items()) for t, p in sorted(pone.items())]
        de_60 = [(activo, venue, _hora(t), antes[activo, venue, t], *(getattr(p, c) for c in ps.IMPORTES), p.trade_count)
                 for (activo, venue), pone in sorted(plan.de_60.items()) for t, p in sorted(pone.items())]
        sin_segundos = [(activo, venue, _hora(t), antes[activo, venue, t])
                        for (activo, venue), cuales in sorted(plan.sin_segundos.items()) for t in sorted(cuales)]
        if (de_60 and await spot_trades_agg.repone_cortos_de_60(conn, de_60) != len(de_60)
                or sin_segundos and await spot_trades_agg.da_por_enteros(conn, sin_segundos) != len(sin_segundos)):
            raise Cambio("un minuto ya no es el que se comparo")
        # Donde ya habia combinada, el mercado sin fila era un callado probado por el vivo, y sigue contando como cero.
        callados = {(activo, _hora(t)): list(ps.VENUES) for activo, t in plan.combina if (activo, "combined", t) in antes}
        await spot_trades_agg.repone(conn, records, [(activo, _hora(t)) for activo, t in sorted(plan.combina)], callados)
        ahora = await _filas_del_dia(conn, plan.dia)
        marcas, huecos = [], []
        for (activo, venue), f in sorted(plan.ficheros.items()):
            repuestos = sorted({**plan.pone.get((activo, venue), {}), **plan.de_60.get((activo, venue), {})})
            meta = {"lote": lote, "fuente": ps.URL[venue].split("{")[0], "fichero": f.nombre, "sha256": f.sha256}
            huecos += await _cierra_huecos(conn, plan, (activo, venue), meta, ahora)
            for a, b in R._tramos([_hora(t) for t in repuestos]):
                marcas.append(await data_gap.marca_spot(conn, venue, activo, a, b, FUENTE,
                                                        json.dumps({**meta, "minutos": int((b - a) / R.MINUTO)})))
            for a, b in R._tramos([_hora(t) for t in sorted(plan.sin_segundos.get((activo, venue), ()))]):
                marcas.append(await data_gap.marca_spot(
                    conn, venue, activo, a, b, FUENTE, json.dumps({**meta, "minutos": int((b - a) / R.MINUTO), "solo_segundos": True}),
                    data_gap.MOTIVO_SPOT_SIN_SEGUNDOS))
        for symbol, dia in sorted(sesiones):
            await daily_agg.rehace_spot_de_sesion(conn, symbol, dia)
        hechas = await _lee_sesiones(conn, sesiones)
        plan.sesiones = [(sesiones[k], hechas[k]) for k in sorted(sesiones) if sesiones[k] != hechas[k]]
        cambiadas = sorted(k for k in ahora if ahora[k] != antes.get(k))
        _guarda(carpeta / f"{lote}.json.gz", {
            "v": 1, "lote": lote, "dia": str(plan.dia), "marcas": marcas, "huecos": huecos,
            "minutos": [[*k, antes.get(k), ahora[k]] for k in cambiadas],
            "sesiones": plan.sesiones})
    return len(cambiadas)


def _guarda(ruta: Path, copia: dict) -> None:
    datos = gzip.compress(json.dumps(copia).encode(), mtime=0)
    try:
        R._cabe(ruta.parent, len(datos))
        R._a_disco(ruta, datos)
        R._a_disco(R._sha256(ruta), f"{hashlib.sha256(datos).hexdigest()}  {ruta.name}\n".encode())      # lo ultimo: la da por buena
    except OSError as e:
        raise R.SinCopia(f"no se puede guardar la copia en {ruta.parent} ({type(e).__name__})") from e


# ---------------------------------------------------------------------------------------------------- deshacer
def _lee_lote(ruta: Path) -> dict:
    try:
        datos = ruta.read_bytes()
        suma = R._sha256(ruta).read_text(encoding="ascii").split()[0]
    except (OSError, UnicodeError, IndexError) as e:
        raise R.NoDeshace(f"no se puede leer {ruta.name} o su .sha256 ({type(e).__name__}); sin los dos no llego a escribirse nada") from e
    if hashlib.sha256(datos).hexdigest() != suma:
        raise R.NoDeshace(f"{ruta.name} no esta entero: su sha256 no es el suyo")
    return json.loads(gzip.decompress(datos))


async def deshace(conn: Any, ruta: Path, *, escribe: bool, retencion: int) -> tuple[date, int, int]:
    """(dia, minutos, filas) que vuelven a estar como antes del lote. Todo o nada. Lo que la retencion ya se llevo no cuenta."""
    copia = _lee_lote(ruta)
    dia, cifras = date.fromisoformat(copia["dia"]), daily_agg.SPOT_DE_SESION
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{CERROJO_S}s'")
        claves = [(d["symbol"], date.fromisoformat(d["session_date"])) for _, d in copia["sesiones"]]
        sesiones = await _lee_sesiones(conn, claves, " FOR UPDATE NOWAIT" if escribe else "")
        if escribe:
            await spot_trades_agg.cerrojo(conn)
        limite = _seg(await conn.fetchval("SELECT now() - make_interval(days => $1)", retencion))
        ahora = await _filas_del_dia(conn, dia)
        minutos = [(tuple(k), a, d) for *k, a, d in copia["minutos"] if tuple(k) in ahora or k[2] >= limite]
        if all(ahora.get(k) == a for k, a, _ in minutos):
            return dia, 0, 0                                             # no llego a confirmarse, o ya se deshizo
        if any(ahora.get(k) != d for k, _, d in minutos):
            raise R.NoDeshace(f"{dia}: hay minutos que ya no son los que dejo este lote; no se deshace ninguno")
        for clave, (_, d) in zip(claves, copia["sesiones"], strict=True):
            s = sesiones.get(clave)
            if s is not None and any(s[c] != d.get(c) for c in cifras):  # un lote de antes de inst_2v_minutes no la trae: no se sabia
                raise R.NoDeshace(f"{dia}: la sesion {clave[1]} ya no es la que dejo este lote; si hay un lote de un dia posterior, "
                                  "se deshace antes. No se deshace nada")
        if escribe:
            await spot_trades_agg.devuelve(conn, [(s, v, _hora(t)) for (s, v, t), _, _ in minutos],
                                           "[" + ",".join(a for _, a, _ in minutos if a is not None) + "]")
            await data_gap.quita_marcas_spot(conn, copia["marcas"], FUENTE)
            for _, fila in copia["huecos"]:
                await data_gap.reabre_repuesto(conn, fila, json.dumps(json.loads(fila)["recovery_metadata"]))
            for clave, (a, d) in zip(claves, copia["sesiones"], strict=True):
                if clave in sesiones:                                    # si el ciclo diario la repaso despues, la hora es la suya
                    en = a if sesiones[clave]["updated_at"] == d["updated_at"] else sesiones[clave]
                    await daily_agg.pon_spot_de_sesion(conn, *clave, *(a.get(c) for c in cifras), datetime.fromisoformat(en["updated_at"]))
            ahora = await _filas_del_dia(conn, dia)
            if any(ahora.get(k) != a for k, a, _ in minutos):
                raise R.NoDeshace(f"{dia}: lo devuelto no es lo de la copia; no se deshace nada")
    return dia, len({(k[0], k[2]) for k, _, _ in minutos}), len(minutos)


# ---------------------------------------------------------------------------------------------------- la corrida
async def _mira(conn: Any, dia: date) -> tuple[dict, dict, dict]:
    """(las filas en minutos alrededor del dia, los minutos repuestos, las filas del dia tal cual), de una sola foto de la base."""
    ini, fin = map(_hora, _de_un_dia(dia))
    filas: dict[tuple[str, str], dict[int, Fila]] = {}
    repuestos: dict[PIERNA, set[int]] = {}
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        for f in await conn.fetch(FILAS_SQL, ini - VENTANA, fin + VENTANA):
            cubo = Bucket(**{c: f[c] for c in ps.IMPORTES}, trade_count=f["trade_count"])
            filas.setdefault((f["symbol"], f["exchange"]), {})[_seg(f["ts"])] = Fila(cubo, f["covered_seconds"])
        for g in await conn.fetch(MARCAS_SQL, FUENTE, ini - VENTANA, fin + VENTANA):
            repuestos.setdefault((g["symbol"], g["exchange"]), set()).update(range(_seg(g["start_ts"]), _seg(g["end_ts"]), 60))
        antes = await _filas_del_dia(conn, dia)
    return filas, repuestos, antes


def _horas(minutos: Iterable[int]) -> str:
    """12:05 14:56-15:10, el ultimo incluido."""
    return " ".join(f"{a:%H:%M}" + (f"-{b - R.MINUTO:%H:%M}" if b - a > R.MINUTO else "")
                    for a, b in R._tramos([_hora(t) for t in sorted(minutos)]))


def _di_sesiones(plan: Plan, log: Callable[[str], None]) -> None:
    """Las sesiones que cambio el lote, cifra a cifra; primero las que cambian de signo."""
    lineas = []
    for a, d in plan.sesiones:
        gira = any(a[c] is not None and d[c] is not None and a[c] * d[c] < 0 for c in daily_agg.SPOT_DE_SESION)
        cifras = " ".join(f"{c}={a[c]}->{d[c]}" for c in daily_agg.SPOT_DE_SESION if a[c] != d[c])
        lineas.append((not gira, f"{plan.dia} sesion {a['symbol']} {a['session_date']} {'CAMBIA DE SIGNO ' * gira}{cifras}"))
    for _, linea in sorted(lineas):
        log(linea)


async def repone(conn: Any, red: Any, desde: date, hasta: date, *, escribe: bool, retencion: int, copias: Path | None = None,
                 log: Callable[[str], None] = print, enteros: bool = False) -> int:
    ficheros, sale = Ficheros(red), 0
    corrida = f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}Z"
    if escribe:
        R._cabe(copias)
    for dia in (desde + timedelta(days=i) for i in range((hasta - desde).days)):
        ficheros.suelta(dia - VENTANA)
        lote, filas = f"repone-spot-{corrida}-{dia}", 0
        for vuelta in range(VUELTAS):
            limite = await conn.fetchval("SELECT now() - make_interval(days => $1)", retencion)
            propias, repuestos, antes = await _mira(conn, dia)
            plan = planea(dia, propias, repuestos, ficheros, limite, enteros)
            if not (escribe and (plan.combina or plan.ficheros)):
                break
            try:
                filas = await escribe_dia(conn, plan, antes, copias, lote)
                break
            except (Cambio, asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
                if vuelta == VUELTAS - 1:
                    log(f"{dia} sin escribir: la tabla esta ocupada")
                    plan, sale = Plan(dia), 2
                await asyncio.sleep(vuelta + 1)
        log(f"{dia} faltaban={plan.faltan} cortos={plan.cortos} "
            + (f"cortos_de_60={plan.cortos_de_60} sin_segundos={sum(map(len, plan.sin_segundos.values()))} " if enteros else "")
            + f"minutos={plan.minutos} "
            + (f"filas={filas}" + (f" lote={lote}" if filas else "") if escribe else "ensayo"))
        for (activo, venue, motivo), cuales in sorted(plan.sin.items()):
            log(f"{dia} sin reponer {activo} {venue} {len(cuales)}: {motivo}" + (f" ({_horas(cuales)})" if enteros else ""))
            sale = 2
        if enteros:
            _di_sesiones(plan, log)
    return sale


def _fecha(texto: str) -> date:
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", texto, re.ASCII):
        raise argparse.ArgumentTypeError("AAAA-MM-DD")
    return date.fromisoformat(texto)


async def _corre(args: argparse.Namespace) -> int:
    from app.config import get_settings

    retencion = get_settings().HARD_DATA_RETENTION_DAYS
    carpeta = Path(os.environ.get("STATE_DIRECTORY") or CARPETA_COPIAS)
    async with R._conexion(args.dsn) as conn:
        try:
            if not args.deshace:
                return await repone(conn, Despacio(), args.desde, args.hasta, escribe=args.escribe, retencion=retencion, copias=carpeta,
                                    enteros=args.enteros)
            dia, minutos, filas = await deshace(conn, carpeta / f"{args.deshace}.json.gz", escribe=args.escribe, retencion=retencion)
            print(f"{dia} minutos={minutos} filas={filas} {'deshecho' if args.escribe else 'ensayo'}")
            return 0
        except (R.SinCopia, R.NoDeshace) as e:
            print(f"NO: {e}")
        except asyncpg.LockNotAvailableError:
            print("NO: la tabla esta ocupada; no se ha tocado nada")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("--dsn", help="por defecto, el del servicio")
    ap.add_argument("--desde", type=_fecha, help="AAAA-MM-DD, UTC; entra")
    ap.add_argument("--hasta", type=_fecha, help="igual; no entra")
    ap.add_argument("--enteros", action="store_true", help="mira tambien los minutos que dicen 60 segundos y los que no dicen cuantos")
    ap.add_argument("--deshace", metavar="LOTE")
    ap.add_argument("--escribe", action="store_true")
    R.TR.argumento(ap)
    args = ap.parse_args(argv)
    R.TR.instala(args.techo)
    if args.deshace:
        if args.desde or args.hasta or args.enteros or not LOTE.fullmatch(args.deshace):
            ap.error("--deshace va solo, con el nombre de un lote")
    elif not (args.desde and args.hasta and args.desde < args.hasta):
        ap.error("faltan --desde y --hasta (posterior)")
    return asyncio.run(_corre(args))


if __name__ == "__main__":
    sys.exit(main())

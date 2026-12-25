"""VEL-1 · compara las velas guardadas (ohlcv) con las de la bolsa y pone enteras las que faltan o estan mal.

USO (en 140, por la puerta: coin-op repone-velas ...; el programa corre como el servicio y toma su base):
  coin-op repone-velas --desde AAAA-MM-DD --hasta AAAA-MM-DD --intervalo 1min|5min|4hour|daily|ratio [--sha256 HUELLA] [--escribe]
                                                                    dias enteros UTC; el de --hasta no entra
  coin-op repone-velas --recibe --sha256 HUELLA < CARPETA.tar       lo ya leido en otra maquina; con --sha256 sale de ahi
  coin-op repone-velas --prueba FICHERO.zip --sha256 HUELLA         baja y lee aqui ese, y lo compara con lo recibido byte a byte
  coin-op repone-velas --desde ... --hasta ... --intervalo 1min|5min [--sha256 HUELLA] --certifica [--escribe]
                                                                    cierra los huecos declarados de lo que la bolsa no tiene
  coin-op repone-velas --deshace LOTE [--escribe]
Sin --escribe hace lo mismo, bajadas incluidas, menos escribir. Y en otra maquina, sin base ni red:
  repone_velas.py --lee ZIP... --en CARPETA                         lo leido de cada fichero de aggTrades o de trades, a CARPETA
  repone_velas.py --junta CARPETA                                   todo junto en CARPETA.tar, y dice su huella

LA FUENTE. Los ficheros publicos de futuros USD-M de Binance (data.binance.vision), cada uno contra su CHECKSUM; ninguna API. Son
los de aggTrades y no los de velas, porque la vela del proveedor es la de aggTrades: del 1 de octubre al 12 de noviembre de 2026, 185.422
de 185.663 velas de 1 min salen iguales en sus ocho campos, y las otras 241 tienen menos operaciones que el fichero o la misma cuenta con
menos volumen, nunca mas operaciones. El fichero de velas de la bolsa no sirve para la fila entera: su `count` cuenta operaciones
sueltas (tx es de 0,14 a 0,37 de el), no trae btx, y reparte entre dos minutos las ordenes que caen en el cambio: una de cada diez
velas de 1 min no coincide.

QUE ES IGUAL, campo a campo:
  open, high, low, close   la misma cifra: el precio de la primera, la mayor, la menor y la ultima orden agregada, por su numero
  volume, buy_volume       en monedas; buy_volume, las que agrede el comprador. Menos de media milesima (MEDIO_PASO) de diferencia: la
                           cantidad mas fina que publica la bolsa en BTC y ETH es 0,001 (SOL, 0,01). Lo de menos es la suma de flotantes
  tx, btx                  cuantas ordenes agregadas, y cuantas compran: el mismo entero
QUE ESTA MAL, de lo que no es igual: el maximo o el minimo no son los suyos, el volumen o el volumen comprador se apartan mas del 1 % del
volumen de la vela (VOLUMEN), o la apertura o el cierre mas del 0,05 % (APERTURA). Es la misma vara con que K137 se pone rojo. Esa fila se
cambia entera, nunca un campo. Lo demas que no es igual (`parecida`) se dice campo a campo y se queda: el proveedor pierde alguna orden suelta.
Una que la bolsa no tiene se dice y no se borra. Una que falta se pone si es posterior a la primera guardada de su serie y la
retencion no se la llevaria.

UN FICHERO vale entero o no vale: huella, zip cortado, otro mes, una fila que no se entiende, un numero de orden que se repite o
baja. De uno que no esta o no vale no se escribe nada, se dice, y la salida es 2. Si el numero salta (dentro o de un fichero al
siguiente), si entre dos ordenes seguidas faltan mas de R.SALTO operaciones sueltas, o si el fichero empieza o acaba a mas de BORDE_MS de su medianoche, las velas de ese tramo no se juzgan: al fichero le
faltan ordenes. Un mes cerrado y entero en el tramo se baja de una vez (el fichero del mes; si no esta o no cabe, los de sus
dias); lo demas, por dias. Un minuto sin operaciones no tiene vela en 1min, y en las demas no estorba.
LO QUE LOS aggTrades NO TIENEN, DEL FICHERO trades (VEL-2). El 2026-10-27, de 00:02:46 a 00:30:05, los ficheros de aggTrades de las tres
monedas no traen ninguna orden, con los numeros seguidos y 38.458 operaciones sueltas de menos en BTC. El de velas si trae esos minutos,
pero no tx ni btx, y la tabla no admite una vela sin ellos. El `trades` del mismo dia trae cada operacion, y de ahi salen: solo los
minutos que toca un agujero de los aggTrades, y solo si a alguna vela de ese rato le hace falta (no esta, se aparta de la que publica la
bolsa mas de lo que admite la vara de arriba, tiene un hueco declarado, o ya la puso esta orden). Si no hace falta, no se pide nada mas.
  JUNTAR       una orden agregada son las operaciones seguidas del fichero con el mismo precio y el mismo lado hasta JUNTA_MS despues de la
               primera, los 100 incluidos, y es del minuto de la primera. Medido ese dia, en las tres monedas y fuera del agujero: 1.411 de
               1.411 minutos iguales en sus ocho campos, y las 1.904.634 ordenes iguales una a una. Que los numeros de operacion sigan NO es
               parte de la regla: una orden agregada pasa por encima de los que faltan (exigirlo parte 1.793, en uno de cada cinco minutos)
  VALE         el minuto en que: su volumen, su cuenta y su volumen comprador son los de la vela que publica la bolsa, exactos: es la prueba de que
               esta entero, y con una operacion de menos no sale; ese dia juntar da los aggTrades en CASAN_TRADES de los minutos enteros de
               fuera del agujero; y entre la ultima operacion de antes y la primera de despues no faltan mas de SIN_NUMERO numeros seguidos.
               Que falten sueltos es lo normal (el 2026-10-27, de 7.891 a 12.120 en el dia, cinco seguidos como mucho): los aggTrades
               saltan los mismos y la vela publicada no los cuenta. Si algo falla se queda sin juzgar, y se dice que. El primer minuto del
               dia y el ultimo no tienen con que probar su borde
  ENTERO       el minuto que el agujero corta (00:02 y 00:30) sale todo del `trades`, nunca mezclado. La vela mayor suma los minutos de los
               dos ficheros, y si uno de los suyos no vale tampoco ella

--certifica NO PONE NINGUNA VELA. Mira los huecos sin resolver de esa serie, y cierra (unrecoverable, source_response_absence, la prueba
que K04 vuelve a derivar) el que solo espera velas que el fichero de la bolsa no puede dar enteras: no hay ninguna orden, o las que hay
se cortan en un agujero de la propia bolsa. Que falten ahi no quiere decir que la bolsa no tenga la vela: se mira tambien su fichero de
velas de un minuto, y la que ese trae con alguna operacion no se cierra (AUD-CAB2: es el caso del 2026-10-27, minuto 00:03; esa la pone
la orden sin --certifica, de su fichero `trades`). La fila guarda la pregunta, los ficheros con su sha256, cuando se miro y que contesto. No vale
de prueba un fichero al que le saltan los numeros de orden (esas ordenes existen), que empieza tarde o acaba pronto, ni uno sin publicar;
y si el fichero trae la vela, se dice y se pone con la orden de siempre. Un hueco con parte de sus velas en la tabla se parte, como hace
recupera_huecos.py --parte: por eso no lo cerraba nadie. Las filas dobles (los dos detectores de la ingesta miran cada tramo, uno la
respuesta y otro la tabla, y el detector entra en la clave) se cierran las dos.

--intervalo ratio es long_short_ratio (5 min), desde los ficheros `metrics`. El proveedor da long_pct = 100·x/(1+x) con dos decimales, el
resto hasta 100 y su cociente con cuatro; con x = count_long_short_ratio sale igual hasta la ultima cifra (4.190 de 4.190 filas del 8 al
12 de diciembre, tres monedas). Solo pone las que faltan; una guardada que no sale igual se dice y se queda. Binance ha publicado dias con la etiqueta 5 min atrasada: el instante de cada dia
lo dicen las filas guardadas de ese dia, que tienen que salir iguales, el 99 % (CASAN), con uno de los
dos desfases (y al menos CONTRASTE_MINIMO).

LA MARCA. Cada tramo puesto deja una fila cerrada en data_gap, de un dia como mucho, con el lote, los ficheros y su sha256, y si alguno de
sus minutos salio del `trades`, cuales, con ese fichero y el de velas que lo prueba (los demas son de los aggTrades). La lee
app/datos/ohlcv.py: el proveedor vuelve a dar cada hora sus ultimos 3 dias de daily y 7 de 4hour, y la fila puesta se queda. Un hueco
declarado de esas series se cierra cuando estan todas sus filas.

UN LOTE es un dia (1min, 5min, ratio) o un mes (4hour, daily), en una transaccion. Antes de confirmar se guarda en disco LOTE.json.gz (y su
.sha256) con cada fila como estaba y como queda. --deshace lo devuelve todo, o nada si algo ya no es lo que dejo.

LO YA LEIDO. Un mes de ETH pasa de 1 GB y cuesta minutos de procesador; sus minutos son 1 MB. Los de cada fichero de aggTrades o de trades quedan en
la carpeta `leidos`, junto a las copias: la segunda vez solo se pide su CHECKSUM, y si no es el mismo se baja y se lee otra vez. Con --sha256
salen de lo recibido, y entonces no se baja ningun fichero de ordenes: el que no venga o no valga deja sus velas sin juzgar, y se dice cual.
Lo leido lleva el nombre del fichero, sus dias, su sha256, el lector que lo hizo (LECTOR) y sus sumas. No vale si algo de eso no es lo que se
pide, si sus minutos no suman lo que dice o si su sha256 no es el que la bolsa publica hoy. Que las sumas sean las del fichero solo lo
sabe quien lo lee: para eso esta --prueba.

Salida: 0 hecho o nada que hacer; 1 no se puede (sin copia, el lote no vale); 2 algo queda sin mirar o sin poner, y se dice que.
"""
from __future__ import annotations

import argparse
import asyncio
import calendar
import contextlib
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import tarfile
import tempfile
import urllib.error
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import asyncpg

RAIZ = Path(__file__).resolve().parents[2]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from app import daily_agg  # noqa: E402
from app.config import FUTURES_PAIR_MAP, get_settings  # noqa: E402
from app.data_gaps import (  # noqa: E402
    BLOQUEA_SQL,
    PARTITION_DETECTION_SOURCE,
    archive_source_response_absence,
    close_partitioned_gap,
    partition_gap_by_source_coverage,
    partition_runs,
)
from app.datos import data_gap, long_short_ratio, ohlcv  # noqa: E402
from scripts import orderflow_repone as R  # noqa: E402
from scripts import sesiones_repone as SES  # noqa: E402
from scripts import spot_repone as S  # noqa: E402

FUENTE = "tools.archivo.repone_velas"          # app/datos/ohlcv.py la lleva escrita
CARPETA_COPIAS = Path("/var/lib/coinalyze/repone-velas")
VISION = "https://data.binance.vision/data/futures/um/"
UN_DIA = timedelta(days=1)
SEGUNDOS = {"1min": 60, "5min": 300, "4hour": 14_400, "daily": 86_400, "ratio": 300}
VELA = ("open", "high", "low", "close", "volume", "buy_volume", "tx", "btx")
RATIO = ("long_pct", "short_pct", "ratio")
MEDIO_PASO = 0.0005
APERTURA, VOLUMEN = 0.0005, 0.01               # las de harness/checks/K137-velas.py
CASAN = 0.99
BORDE_MS = 120_000                             # como FIN_FICHERO_MS de scripts/orderflow_repone.py
LECTOR = 1                                     # sube si cambia lo que lee_ordenes saca de un fichero: lo leido con otro no vale
TOPE_LEIDO = 64 * 1024 * 1024                  # lo leido de un fichero, sin comprimir; un mes son 5 MB
CABECERA_LEIDOS = b"ficheros de repone-velas\n"   # la primera linea de lo que deja --junta; detras, un tar (la misma en coin-op)
CONTRASTE_MINIMO = 12                          # filas de long_short_ratio guardadas en el dia: una hora
CERROJO_S = 2                                  # menos que lo que espera el vivo (3 s, app/db.py): no cae ninguno por esperar a este
VUELTAS = 5
CABECERA = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker"
ESPERA_CERTIFICA = timedelta(days=9)           # el proveedor aun puede dar lo de las ultimas 192 h (scripts/recupera_huecos.py HORIZONTE)
CABECERA_TRADES = "id,price,qty,quote_qty,time,is_buyer_maker"
JUNTA_MS = 100                                 # hasta cuanto despues de la primera se junta otra operacion en la misma orden (VEL-2)
SIN_NUMERO = 5                                 # cuantos numeros seguidos pueden faltar en un minuto que vale: lo mas visto en un dia bueno
CASAN_TRADES = Decimal("0.995")                # de los minutos enteros de fuera del agujero, los que tienen que salir iguales al juntar
AGUJERO = "al fichero le faltan ordenes en ese tramo"
ZIP = re.compile(r"([A-Z]+)-(?:aggTrades-(\d{4}-\d\d)(-\d\d)?|trades-(\d{4}-\d\d)(-\d\d))\.zip", re.ASCII)
LOTE = re.compile(r"repone-velas-\d{8}T\d{12}Z-(?:1min|5min|4hour|daily|ratio|sesiones)-(\d{4}-\d\d-\d\d)", re.ASCII)
MAYORES = ("5min", "4hour", "daily")           # las velas que contienen minutos (CAB-2)

Clave = tuple[str, int]                        # (symbol, segundo UTC en que empieza)
Tramo = tuple[date, date]
Fila = tuple[float, ...]                       # en el orden de VELA o de RATIO


class Malo(Exception):
    """El fichero no vale."""


NO_VALE = (OSError, EOFError, ValueError, KeyError, TypeError, csv.Error, zlib.error, zipfile.BadZipFile)


def _seg(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp())


def _hora(t: float) -> datetime:
    return datetime.fromtimestamp(t, UTC)


def _dice(t: float) -> str:
    return f"{_hora(t):%Y-%m-%dT%H:%MZ}"


# ---------------------------------------------------------------------------------------------------- los ficheros
@dataclass
class Ordenes:
    """Un fichero de aggTrades ya leido: sus minutos, y los tramos en que le faltan ordenes."""
    minutos: dict[int, Fila]
    primera: tuple[int, int, int]              # (numero, ms, su primera operacion suelta)
    ultima: tuple[int, int, int]               # (numero, ms, su ultima operacion suelta)
    faltas: list[tuple[int, int]]              # ms, los dos dentro
    # Solo de un fichero trades (VEL-2): minuto -> (volumen, operaciones, volumen comprador, los numeros que mas faltan entre dos seguidas,
    # contando la ultima de antes y la primera de despues), por la hora de cada operacion; y cuantos numeros le faltan en todo el dia.
    sueltas: dict[int, tuple[float, int, float, int]] | None = None
    sin_numero: int = 0


def lee_ordenes(z: zipfile.ZipFile, dentro: str, ini: int, fin: int) -> Ordenes:
    """El fichero entero, segun se lee. ini y fin, en segundos: lo de fuera es de otro mes."""
    if z.namelist() != [dentro]:
        raise ValueError(f"no trae {dentro} y nada mas")
    hechos: dict[int, list[Any]] = {}
    faltas: list[tuple[int, int]] = []
    antes = despues = ms = suelta = 0
    primera: tuple[int, int, int] | None = None
    desde, hasta, m, minuto = ini * 1000, fin * 1000, [], -1
    with io.TextIOWrapper(z.open(dentro), encoding="ascii", newline="") as texto:
        for n, linea in enumerate(texto, 1):
            if n == 1 and not linea[:1].isdigit():           # los de antes de 2023 no llevan cabecera
                if linea.rstrip("\r\n") != CABECERA:
                    raise ValueError(f"cabecera inesperada {linea.strip()[:100]!r}")
                continue
            a, p, q, x, y, ts, maker = linea.rstrip("\r\n").split(",")
            numero, precio, cantidad, despues, venta = int(a), float(p), float(q), int(ts), maker.lower()
            if not (desde <= despues < hasta and 0 < precio < math.inf and 0 < cantidad < math.inf and venta in ("true", "false")):
                raise ValueError(f"fila {n}: {linea.strip()[:100]!r}")
            if primera is None:
                primera = (numero, despues, int(x))
            elif R.salto((antes, suelta), (numero, int(x))):
                if numero <= antes:
                    raise ValueError(f"fila {n}: la orden {numero} no sigue a la {antes}")
                faltas.append((min(ms, despues), max(ms, despues)))
            antes, ms, suelta = numero, despues, int(y)
            if despues // 60_000 != minuto:
                if m:                                        # el minuto que se deja, ya sumado: guardar cada orden de un mes son 3,6 GB
                    m[4], m[5] = [math.fsum(m[4])], [math.fsum(m[5])]
                minuto = despues // 60_000
                m = hechos.setdefault(minuto * 60, [precio, precio, precio, precio, [], [], 0, 0])
            if precio > m[1]:
                m[1] = precio
            elif precio < m[2]:
                m[2] = precio
            m[3] = precio
            m[4].append(cantidad)
            m[6] += 1
            if venta == "false":
                m[5].append(cantidad)
                m[7] += 1
    if primera is None:
        raise ValueError("no trae ninguna orden")
    if primera[1] - desde > BORDE_MS:
        faltas.append((desde, primera[1]))
    if hasta - ms > BORDE_MS:
        faltas.append((ms, hasta - 1))
    return Ordenes({t: _cierra(v) for t, v in hechos.items()}, primera, (antes, ms, suelta), faltas)


def lee_trades(z: zipfile.ZipFile, dentro: str, ini: int, fin: int) -> Ordenes:
    """VEL-2 · El fichero trades de un dia, segun se lee: sus operaciones, juntas en ordenes agregadas (JUNTAR, arriba) y sumadas por minuto, y
    las mismas sin juntar. En memoria, dos minutos."""
    if z.namelist() != [dentro]:
        raise ValueError(f"no trae {dentro} y nada mas")
    hechos: dict[int, list[Any]] = {}
    sueltas: dict[int, list[Any]] = {}
    desde, hasta, antes, ms, sin_numero = ini * 1000, fin * 1000, 0, 0, 0
    primera: tuple[int, int, int] | None = None
    de, minuto, suyo, empieza = 0.0, 0, -1, 0                   # la orden abierta: su precio, su minuto y la hora de su primera; `suyo`: el de la suelta
    lado, m, s = "", [], []
    with io.TextIOWrapper(z.open(dentro), encoding="ascii", newline="") as texto:
        for n, linea in enumerate(texto, 1):
            if n == 1 and not linea[:1].isdigit():
                if linea.rstrip("\r\n") != CABECERA_TRADES:
                    raise ValueError(f"cabecera inesperada {linea.strip()[:100]!r}")
                continue
            i, p, q, _, ts, maker = linea.rstrip("\r\n").split(",")
            numero, precio, cantidad, ahora, venta = int(i), float(p), float(q), int(ts), maker.lower()
            if not (desde <= ahora < hasta and 0 < precio < math.inf and 0 < cantidad < math.inf and venta in ("true", "false")):
                raise ValueError(f"fila {n}: {linea.strip()[:100]!r}")
            es = ahora // 60_000 * 60
            if primera is None:
                primera = (numero, ahora, numero)
            elif numero <= antes:
                raise ValueError(f"fila {n}: la operacion {numero} no sigue a la {antes}")
            if es != suyo or numero != antes + 1:
                falta = numero - antes - 1 if suyo >= 0 else 0
                sin_numero += falta
                for t in range(min(es, suyo), max(es, suyo) + 60, 60) if suyo >= 0 else (es,):
                    x = sueltas.setdefault(t, [[], 0, [], 0])
                    x[3] = max(x[3], falta)
                    x[0], x[2] = [math.fsum(x[0])], [math.fsum(x[2])]
                suyo, s = es, sueltas[es]
            s[0].append(cantidad)
            s[1] += 1
            if not (precio == de and venta == lado and ahora - empieza <= JUNTA_MS):
                if es != minuto or not m:
                    if m:
                        m[4], m[5] = [math.fsum(m[4])], [math.fsum(m[5])]
                    minuto = es
                    m = hechos.setdefault(es, [precio, precio, precio, precio, [], [], 0, 0])
                de, lado, empieza = precio, venta, ahora
                m[1], m[2], m[3] = max(m[1], precio), min(m[2], precio), precio
                m[6] += 1
                m[7] += venta == "false"
            m[4].append(cantidad)
            if venta == "false":
                m[5].append(cantidad)
                s[2].append(cantidad)
            antes, ms = numero, ahora
    if primera is None:
        raise ValueError("no trae ninguna operacion")
    return Ordenes({t: _cierra(v) for t, v in hechos.items()}, primera, (antes, ms, antes), [], {
        t: (round(math.fsum(x[0]), 8), x[1], round(math.fsum(x[2]), 8), x[3]) for t, x in sorted(sueltas.items())}, sin_numero)


def _cierra(m: list[Any]) -> Fila:
    # ocho decimales: mas de los que publica la bolsa; la suma exacta de sus cantidades
    return (*m[:4], round(math.fsum(m[4]), 8), round(math.fsum(m[5]), 8), m[6], m[7])


def lee_razones(z: zipfile.ZipFile, dentro: str, par: str, ini: int, fin: int) -> dict[int, Fila | None]:
    """etiqueta -> fila de long_short_ratio, o None si la bolsa no trae cifra. Las filas vienen en cualquier orden."""
    if z.namelist() != [dentro]:
        raise ValueError(f"no trae {dentro} y nada mas")
    hechas: dict[int, Fila | None] = {}
    with io.TextIOWrapper(z.open(dentro), encoding="ascii", newline="") as texto:
        for f in csv.DictReader(texto, strict=True):
            t = int(datetime.fromisoformat(f["create_time"]).replace(tzinfo=UTC).timestamp())
            if f["symbol"] != par or not ini <= t < fin or t % 300 or t in hechas:
                raise ValueError(f"fila de {f['symbol']} {f['create_time']}")
            hechas[t] = razon(f["count_long_short_ratio"])
    if not hechas:
        raise ValueError("no trae ninguna fila")
    return hechas


def razon(texto: str) -> Fila | None:
    """(long_pct, short_pct, ratio) como los da el proveedor, o None: sin cifra no hay dato, y un cero tampoco lo es."""
    try:
        x = Decimal(texto)
    except InvalidOperation:
        return None
    if not x.is_finite() or x <= 0:
        return None
    largos = (100 * x / (1 + x)).quantize(Decimal("0.01"))
    cortos = 100 - largos
    if not cortos:
        return None
    return float(largos), float(cortos), float((largos / cortos).quantize(Decimal("0.0001")))


def tramo_de(nombre: str) -> tuple[str, date, date]:
    """(par, desde, hasta) de un fichero de aggTrades, por su nombre: el de un mes o el de un dia. De trades, solo el de un dia."""
    try:
        par, *suyo = ZIP.fullmatch(nombre).groups()                      # type: ignore[union-attr]
        mes, dia = suyo[:2] if suyo[0] else suyo[2:]
        desde = date.fromisoformat(mes + (dia or "-01"))
        if par in FUTURES_PAIR_MAP.values():
            return par, desde, desde + UN_DIA if dia else fin_de_mes(desde)
    except (AttributeError, ValueError):
        pass
    raise Malo(f"{nombre}: no es el nombre de un fichero de aggTrades ni de trades de los nuestros")


def _lector(nombre: str) -> Callable[[zipfile.ZipFile, str, int, int], Ordenes]:
    return lee_trades if "-trades-" in nombre else lee_ordenes


def _sumas(minutos: dict[int, Fila]) -> list[float]:
    """Ordenes, las que compran, volumen y volumen comprador."""
    o, c, v, bv = zip(*((f[6], f[7], f[4], f[5]) for f in minutos.values()), strict=True)
    return [sum(o), sum(c), round(math.fsum(v), 8), round(math.fsum(bv), 8)]


def a_leido(nombre: str, o: Ordenes, suma: str) -> bytes:
    """Lo leido de un fichero, atado a el. Las mismas ordenes dan los mismos bytes en cualquier maquina."""
    _, a, b = tramo_de(nombre)
    suelto = {} if o.sueltas is None else {"sin_numero": o.sin_numero, "sueltas": [[t, *x] for t, x in o.sueltas.items()]}
    return json.dumps({"lector": LECTOR, "fichero": nombre, "tramo": [_seg(a), _seg(b)], "sha256": suma, "sumas": _sumas(o.minutos),
                       "primera": o.primera, "ultima": o.ultima, "faltas": o.faltas, "minutos": [[t, *f] for t, f in o.minutos.items()],
                       **suelto}).encode()


def de_leido(crudo: bytes, nombre: str) -> tuple[Ordenes, dict[str, str]]:
    """Malo, y por que, si no es de ese fichero, es de otro lector o no cuadra consigo mismo."""
    _, a, b = tramo_de(nombre)
    ini, fin = _seg(a), _seg(b)
    try:
        dice = json.loads(_abierto(crudo), parse_constant=int)           # int("NaN") es un ValueError
        suyo = dice["lector"], dice["fichero"], dice["tramo"]
        minutos = {t: tuple(f) for t, *f in dice["minutos"]}
        hecho = Ordenes(minutos, tuple(dice["primera"]), tuple(dice["ultima"]), [tuple(x) for x in dice["faltas"]])
        validas = len(minutos) == len(dice["minutos"]) and all(
            ini <= t < fin and t % 60 == 0 and len(f) == 8 and 0 < f[2] <= min(f[0], f[3]) and max(f[0], f[3]) <= f[1]
            and 0 <= f[5] <= f[4] + MEDIO_PASO and 0 <= f[7] <= f[6] for t, f in minutos.items())
        sumas, numeros = _sumas(minutos), hecho.ultima[0] - hecho.primera[0] + 1
        cierran = sumas == dice["sumas"] and (sumas[0] == numeros or bool(hecho.faltas) and sumas[0] < numeros)
        if _lector(nombre) is lee_trades:
            hecho.sueltas, hecho.sin_numero = {t: tuple(x) for t, *x in dice["sueltas"]}, int(dice["sin_numero"])
            v, n, bv, falta = zip(*hecho.sueltas.values(), strict=True)
            validas = validas and hecho.minutos.keys() <= hecho.sueltas.keys() and all(ini <= t < fin and t % 60 == 0 for t in hecho.sueltas)
            cierran = (sumas == dice["sumas"] and sum(n) + hecho.sin_numero == numeros and max(falta) <= hecho.sin_numero
                       and all(son_iguales("volume", math.fsum(x), y) for x, y in ((v, sumas[2]), (bv, sumas[3]))))
        huella = {nombre: str(dice["sha256"])}
    except (OSError, EOFError, ValueError, TypeError, KeyError, IndexError, zlib.error) as e:
        raise Malo(f"{nombre}: lo leido no se entiende ({type(e).__name__})") from None
    if suyo[0] != LECTOR:
        raise Malo(f"{nombre}: lo leido es del lector {suyo[0]!r}, y el de aqui es el {LECTOR}")
    if suyo[1:] != (nombre, [ini, fin]):
        raise Malo(f"{nombre}: lo leido es de otro fichero o de otros dias ({suyo[1]!r}, {suyo[2]!r})")
    if not validas:
        raise Malo(f"{nombre}: lo leido trae minutos de otros dias, repetidos o que no son una vela")
    if not cierran:
        raise Malo(f"{nombre}: lo leido no cierra: sus minutos suman {sumas} y dice {dice['sumas']}, con {numeros} numeros de orden")
    return hecho, huella


def _abierto(crudo: bytes) -> bytes:
    with gzip.open(io.BytesIO(crudo)) as z:
        return z.read(TOPE_LEIDO)


def _guarda_leido(carpeta: Path, nombre: str, o: Ordenes, suma: str) -> None:
    carpeta.mkdir(mode=0o750, exist_ok=True)
    nuevo = carpeta / f".{nombre}.{os.getpid()}"
    nuevo.write_bytes(gzip.compress(a_leido(nombre, o, suma), 6, mtime=0))
    nuevo.replace(carpeta / f"{nombre}.json.gz")


def lee_aqui(zips: list[Path], carpeta: Path) -> int:
    """--lee: lo leido de ficheros de aggTrades o de trades ya bajados. Uno que no vale se dice, y se sigue con los demas."""
    sale = 0
    for f in zips:
        try:
            _, a, b = tramo_de(f.name)
            with f.open("rb") as crudo, zipfile.ZipFile(f) as z:
                suma = hashlib.file_digest(crudo, "sha256").hexdigest()
                _guarda_leido(carpeta, f.name, _lector(f.name)(z, f.stem + ".csv", _seg(a), _seg(b)), suma)
            print(f.name, suma, flush=True)
        except (Malo, *NO_VALE) as e:
            print(f"{f.name}: no vale ({type(e).__name__}: {e})", flush=True)
            sale = 2
    return sale


def junta(carpeta: Path) -> int:
    """--junta: lo leido que hay en CARPETA, comprobado uno a uno, en CARPETA.tar. Lo mismo dentro da los mismos bytes."""
    junto, hay = carpeta.with_name(carpeta.name + ".tar"), sorted(carpeta.glob("*.zip.json.gz"))
    nuevo = junto.with_name(junto.name + ".nuevo")
    try:
        if not hay:
            raise Malo(f"{carpeta} no tiene nada leido")
        with nuevo.open("wb") as f:
            f.write(CABECERA_LEIDOS)
            with tarfile.open(fileobj=f, mode="w") as t:
                for x in hay:
                    crudo, dentro = x.read_bytes(), tarfile.TarInfo(x.name)
                    de_leido(crudo, x.name.removesuffix(".json.gz"))
                    dentro.size = len(crudo)
                    t.addfile(dentro, io.BytesIO(crudo))
        nuevo.replace(junto)
    except Malo as e:
        nuevo.unlink(missing_ok=True)
        print(f"NO: {e}")
        return 1
    with junto.open("rb") as f:
        print(f"{junto} ficheros={len(hay)} bytes={junto.stat().st_size} sha256={hashlib.file_digest(f, 'sha256').hexdigest()}")
    return 0


class Ficheros:
    """Los de una corrida, cada uno bajado una vez a una carpeta que se borra. Por moneda se guarda lo del ultimo lote."""

    def __init__(self, red: Any, leidos: Path | None = None, recibidos: SES.Recibidos | None = None) -> None:
        self.red, self.leidos, self.recibidos = red, leidos, recibidos
        self.memo: dict[str, Any] | None = None              # lo ya leido, mientras dura el mes (CAB-2)

    def _trae(self, ruta: str, lee: Callable[[zipfile.ZipFile, str], Any]) -> tuple[Any, dict[str, str]] | None:
        """(lo leido, {fichero: sha256}); None si no esta publicado."""
        nombre = ruta.rsplit("/", 1)[1]
        with tempfile.TemporaryDirectory(dir=R.CARPETA_BAJADAS, prefix="repone-velas-") as c:
            sello, zip_ = Path(c, nombre + ".CHECKSUM"), Path(c, nombre)
            with sello.open("wb") as sitio:
                if self.red.baja(f"{VISION}{ruta}.CHECKSUM", sitio) is None:
                    return None
            with zip_.open("wb") as sitio:
                suma = self.red.baja(VISION + ruta, sitio)
            if suma is None:
                return None
            if sello.read_text(encoding="ascii", errors="replace").split() != [suma, nombre]:
                raise Malo(f"{nombre}: su sha256 no es el del CHECKSUM")
            try:
                with zipfile.ZipFile(zip_) as z:
                    return lee(z, nombre.removesuffix(".zip") + ".csv"), {nombre: suma}
            except NO_VALE as e:
                raise Malo(f"{nombre}: no vale ({type(e).__name__}: {e})") from None

    def ordenes(self, par: str, desde: date, hasta: date) -> tuple[Any, dict[str, str]] | None:
        cual, cuando = ("monthly", f"{desde:%Y-%m}") if hasta - desde > UN_DIA else ("daily", str(desde))
        return self.una_vez(f"{cual}/aggTrades/{par}/{par}-aggTrades-{cuando}.zip", self._ordenes)

    def trades(self, par: str, dia: date) -> tuple[Any, dict[str, str]] | None:
        """Las operaciones sueltas de un dia (VEL-2)."""
        return self.una_vez(f"daily/trades/{par}/{par}-trades-{dia}.zip", self._ordenes)

    def una_vez(self, ruta: str, trae: Callable[[str], Any]) -> Any:
        if self.memo is None:
            return trae(ruta)
        if ruta not in self.memo:
            self.memo[ruta] = trae(ruta)
        return self.memo[ruta]

    def _ordenes(self, ruta: str) -> tuple[Any, dict[str, str]] | None:
        nombre = ruta.rsplit("/", 1)[1]
        _, desde, hasta = tramo_de(nombre)
        if self.recibidos:
            return self._de_lo_recibido(ruta, nombre)
        if self.leidos:
            with contextlib.suppress(OSError, Malo):                     # la carpeta es nuestra: lo que ahi no vale es como si no estuviera
                ya = de_leido((self.leidos / f"{nombre}.json.gz").read_bytes(), nombre)
                if (es := self._es_el_de_hoy(ruta, nombre, ya)) is not False:
                    return ya if es else None                            # sin CHECKSUM no esta publicado
        x = self._trae(ruta, lambda z, dentro: _lector(nombre)(z, dentro, _seg(desde), _seg(hasta)))
        if x and self.leidos:
            with contextlib.suppress(OSError):                           # sin sitio para guardarlo, la proxima vez se baja otra vez
                _guarda_leido(self.leidos, nombre, x[0], x[1][nombre])
        return x

    def _es_el_de_hoy(self, ruta: str, nombre: str, ya: tuple[Ordenes, dict[str, str]]) -> bool | None:
        """¿Lo leido es del fichero que la bolsa publica hoy? None: no publica ninguno."""
        sello = io.BytesIO()
        if self.red.baja(f"{VISION}{ruta}.CHECKSUM", sello) is None:
            return None
        return sello.getvalue().decode("ascii", "replace").split() == [ya[1][nombre], nombre]

    def recibido(self, nombre: str) -> bytes:
        try:
            with self.recibidos._abre(f"/{nombre}.json.gz") as f:        # type: ignore[union-attr]
                return f.read(TOPE_LEIDO)
        except urllib.error.HTTPError:
            raise R.Pendiente(f"{nombre}: no viene en lo recibido") from None

    def _de_lo_recibido(self, ruta: str, nombre: str) -> tuple[Any, dict[str, str]]:
        """Nada de aqui baja un fichero de ordenes: el que falta es un Pendiente (de un mes se prueban sus dias), y el que no vale, Malo."""
        ya = de_leido(self.recibido(nombre), nombre)
        try:
            if self._es_el_de_hoy(ruta, nombre, ya):
                return ya
        except R.Pendiente as e:
            raise Malo(f"{nombre}: sin su CHECKSUM no se usa lo recibido ({e})") from None
        raise Malo(f"{nombre}: lo recibido no es del fichero que publica la bolsa: su sha256 no es el del CHECKSUM, o no lo hay")

    def razones(self, par: str, dia: date) -> tuple[Any, dict[str, str]] | None:
        return self._trae(f"daily/metrics/{par}/{par}-metrics-{dia}.zip",
                          lambda z, dentro: lee_razones(z, dentro, par, _seg(dia), _seg(dia + UN_DIA)))


def prueba(red: Any, recibidos: SES.Recibidos, nombre: str, log: Callable[[str], None] = print) -> int:
    """--prueba: baja y lee aqui UN fichero de los recibidos, y compara lo que sale con lo que vino, byte a byte."""
    try:
        par, a, b = tramo_de(nombre)
        vino = Ficheros(red, recibidos=recibidos).recibido(nombre)
        suyo, _ = de_leido(vino, nombre)
        x = Ficheros(red).trades(par, a) if _lector(nombre) is lee_trades else Ficheros(red).ordenes(par, a, b)
    except Malo as e:
        log(f"NO: {e}")
        return 1
    except R.Pendiente as e:
        log(f"sin probar: {e}")
        return 2
    if not x:
        log(f"sin probar: {nombre} no esta publicado")
        return 2
    if a_leido(nombre, x[0], x[1][nombre]) == _abierto(vino):
        log(f"{nombre}: igual byte a byte: {len(suyo.minutos)} minutos, {_sumas(suyo.minutos)[0]} ordenes, sha256 {x[1][nombre]}")
        return 0
    otros = sorted(t for t in x[0].minutos.keys() | suyo.minutos.keys() if x[0].minutos.get(t) != suyo.minutos.get(t))
    log(f"NO: {nombre}: lo recibido no es lo que sale aqui: {len(otros)} minutos distintos"
        + (f", el primero {_dice(otros[0])}: {suyo.minutos.get(otros[0])} y aqui {x[0].minutos.get(otros[0])}" if otros else ""))
    return 1


@dataclass
class Bolsa:
    """Lo que dice la bolsa de una moneda en un tramo de dias."""
    filas: dict[int, Fila | None] = field(default_factory=dict)          # None: la bolsa no tiene esa fila
    sin: dict[int, str] = field(default_factory=dict)                    # las que no se pueden juzgar, y por que
    ficheros: dict[date, dict[str, str]] = field(default_factory=dict)   # dia -> los suyos
    # VEL-2, solo si a los aggTrades les falta algo: sus agujeros y sus minutos; lo que se saco del fichero trades, y con cuales
    faltas: list[tuple[int, int]] = field(default_factory=list)
    minutos: dict[int, Fila] = field(default_factory=dict)
    de_trades: dict[int, list[int]] = field(default_factory=dict)        # vela -> sus minutos que salen de el
    trades: dict[date, dict[str, str]] = field(default_factory=dict)


def velas(minutos: dict[int, Fila], t: int, segundos: int) -> Fila | None:
    suyos = [minutos[x] for x in range(t, t + segundos, 60) if x in minutos]
    if not suyos:
        return None
    return (suyos[0][0], max(x[1] for x in suyos), min(x[2] for x in suyos), suyos[-1][3],
            round(math.fsum(x[4] for x in suyos), 8), round(math.fsum(x[5] for x in suyos), 8),
            sum(x[6] for x in suyos), sum(x[7] for x in suyos))


def _dias(desde: date, hasta: date) -> list[date]:
    return [desde + timedelta(days=i) for i in range((hasta - desde).days)]


def fin_de_mes(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1]) + UN_DIA


def bolsa_de_velas(ficheros: Ficheros, par: str, desde: date, hasta: date, segundos: int, hoy: date) -> Bolsa:
    """Las velas de [desde, hasta), que cae en un solo mes natural."""
    dice, leidos, minutos, faltas = Bolsa(), [], {}, []
    trozos = [(d, d + UN_DIA) for d in _dias(desde, hasta)]
    if desde.day == 1 and hasta == fin_de_mes(desde) and hasta <= hoy:
        try:
            if x := ficheros.ordenes(par, desde, hasta):
                leidos, trozos = [(desde, hasta, *x)], []
        except R.Pendiente:
            pass                                                         # no cabe o no contesta: por dias, que dicen el suyo
        except Malo as e:
            trozos = []
            dice.sin.update(dict.fromkeys(range(_seg(desde), _seg(hasta), segundos), str(e)))
    for a, b in trozos:
        motivo = f"fichero del {a}: sin publicar"
        try:
            x = None
            if a >= hoy:
                motivo = f"fichero del {a}: el dia no ha acabado"
            else:
                x = ficheros.ordenes(par, a, b)
        except (R.Pendiente, Malo) as e:
            x, motivo = None, str(e)
        if x:
            leidos.append((a, b, *x))
        else:
            dice.sin.update(dict.fromkeys(range(_seg(a), _seg(b), segundos), motivo))
    for i, (a, b, o, suyos) in enumerate(leidos):
        minutos.update(o.minutos)
        faltas += o.faltas
        dice.ficheros.update(dict.fromkeys(_dias(a, b), suyos))
        if i and leidos[i - 1][1] == a:
            (numero, ms, suelta), (n, despues, x) = leidos[i - 1][2].ultima, o.primera
            if R.salto((numero, suelta), (n, x)):
                faltas.append((ms, despues))
    for t in range(_seg(desde), _seg(hasta), segundos):
        if t in dice.sin:
            continue
        if _tocan(faltas, t, segundos):
            dice.sin[t] = AGUJERO
            dice.faltas, dice.minutos = faltas, minutos
        else:
            dice.filas[t] = velas(minutos, t, segundos)
    return dice


def _tocan(faltas: list[tuple[int, int]], t: int, segundos: int) -> bool:
    return any(x // 1000 < t + segundos and y // 1000 >= t for x, y in faltas)


# ---------------------------------------------------------------------------------------------------- lo que falta, del trades (VEL-2)
def de_trades(minutos: dict[int, Fila], cortados: list[int], dia: date, o: Ordenes, publicadas: dict[int, tuple[Any, ...]]) -> tuple[
        dict[int, Fila | None], dict[int, str], str]:
    """(los minutos cortados que valen, por que no valen los otros, lo que se dice del dia). VALE, en la cabecera del modulo."""
    sueltas, aparte = o.sueltas or {}, set(cortados)
    fuera = [t for t in range(_seg(dia), _seg(dia + UN_DIA), 60) if t not in aparte and (t in minutos or t in o.minutos)]
    iguales = sum(t in minutos and t in o.minutos and all(map(son_iguales, VELA, minutos[t], o.minutos[t])) for t in fuera)
    valen: dict[int, Fila | None] = {}
    no: dict[int, str] = {}
    for t in cortados:
        suyo = sueltas.get(t)
        if not fuera or iguales < CASAN_TRADES * len(fuera):
            no[t] = f"al juntar las operaciones del fichero trades solo {iguales} de {len(fuera)} minutos de ese dia salen como los del de ordenes"
        elif suyo is None or not o.primera[1] // 60_000 * 60 < t < o.ultima[1] // 60_000 * 60:
            no[t] = "el fichero trades no trae una operacion de antes y otra de despues de ese minuto"
        elif suyo[3] > SIN_NUMERO:
            no[t] = f"en el fichero trades faltan {suyo[3]} numeros de operacion seguidos en ese minuto"
        elif t not in publicadas:
            no[t] = "el fichero de velas de la bolsa no habla de ese minuto"
        elif suyo[:3] != publicadas[t][:3]:
            no[t] = "las operaciones del fichero trades no suman lo que dice la vela de la bolsa"
        else:
            valen[t] = o.minutos.get(t)
    return valen, no, (f"minutos_cortados={len(cortados)} valen={len(valen)} al_juntar_iguales={iguales}/{len(fuera)}"
                       f" numeros_que_faltan_seguidos={max((sueltas[t][3] for t in cortados if t in sueltas), default=0)}")


HACEN_FALTA_SQL = """
SELECT extract(epoch FROM start_ts)::bigint AS a, extract(epoch FROM end_ts)::bigint AS b FROM data_gap
 WHERE feed = $1 AND exchange = 'binance' AND market = 'perpetual' AND symbol = $2 AND granularity = $3 AND start_ts < $5 AND end_ts > $4
   AND (status = 'unresolved' OR recovered_by = $6)"""


async def rellena(conn: Any, ficheros: Ficheros, serie: Serie, symbol: str, dice: Bolsa, guardadas: dict[Clave, Fila], nace: float,
                  solo: set[Clave] | None, a: int, b: int, log: Callable[[str], None]) -> None:
    """Las velas de [a, b) que un agujero de los aggTrades deja sin juzgar, del fichero trades de su dia, si a alguna de ese dia le hace falta."""
    par, por_dia = FUTURES_PAIR_MAP[symbol], defaultdict(list)
    for t in (t for t in range(a, b, serie.segundos) if dice.sin.get(t) == AGUJERO):
        por_dia[_hora(t).date()].append(t)
    if not por_dia:
        return
    tramos = await conn.fetch(HACEN_FALTA_SQL, serie.feed, symbol, serie.intervalo, _hora(a), _hora(b), FUENTE)
    for dia, suyas in por_dia.items():
        cortados = [t for t in range(_seg(dia), _seg(dia + UN_DIA), 60) if _tocan(dice.faltas, t, 60)]
        valen: dict[int, Fila | None] = {}
        try:
            publicadas, de_velas = las_publicadas(ficheros, par, dia)
            suya = {t: (*x[3:], x[0], x[2], 0, 0) for t, x in publicadas.items() if x[1]}
            falta = False
            for t in suyas:
                nuestra, v = guardadas.get((symbol, t)), velas(suya, t, serie.segundos)
                if solo is not None:
                    falta |= (symbol, t) in solo
                elif nuestra is None:                                    # sin ninguna operacion no hay vela, y no falta
                    falta |= t >= nace and (v is not None or any(m not in publicadas for m in range(t, t + serie.segundos, 60)))
                else:
                    falta |= v is not None and esta_mal(VELA, nuestra, v) or any(g["a"] < t + serie.segundos and g["b"] > t for g in tramos)
            if not falta:
                continue
            x = ficheros.trades(par, dia)
            if x is None:
                raise Malo("el fichero trades de ese dia no esta publicado")
            valen, no, dicho = de_trades(dice.minutos, cortados, dia, x[0], publicadas)
            log(f"del fichero trades {symbol} {serie.intervalo} {dia}: {dicho}")
            dice.trades[dia] = {**x[1], **de_velas}
        except (R.Pendiente, Malo) as e:
            no = dict.fromkeys(cortados, str(e))
        for t in suyas:
            suyos = [m for m in cortados if t <= m < t + serie.segundos]
            if malo := next((no[m] for m in suyos if m in no), None):
                dice.sin[t] = f"{AGUJERO}; {malo}"
                continue
            de_los_dos = {m: valen[m] if m in valen else dice.minutos.get(m) for m in range(t, t + serie.segundos, 60)}   # cada uno, de uno
            dice.filas[t] = velas({m: f for m, f in de_los_dos.items() if f is not None}, t, serie.segundos)
            dice.de_trades[t] = [m for m in suyos if valen[m] is not None]
            del dice.sin[t]


def bolsa_de_razones(ficheros: Ficheros, par: str, dia: date, guardadas: dict[int, Fila], hoy: date) -> Bolsa:
    """Las de un dia. Con la etiqueta atrasada, su primera fila esta en el fichero de la vispera: no se juzga."""
    dice, todas = Bolsa(), range(_seg(dia), _seg(dia + UN_DIA), 300)
    motivo = f"fichero del {dia}: sin publicar"
    try:
        x = None
        if dia >= hoy:
            motivo = f"fichero del {dia}: el dia no ha acabado"
        else:
            x = ficheros.razones(par, dia)
    except (R.Pendiente, Malo) as e:
        x, motivo = None, str(e)
    if x:
        mejor = -1
        for paso in (0, 300):
            suyas = {t + paso: f for t, f in x[0].items()}
            comunes = [t for t in guardadas if suyas.get(t)]
            iguales = sum(suyas[t] == guardadas[t] for t in comunes)
            if len(comunes) < CONTRASTE_MINIMO:
                motivo = motivo if mejor >= 0 or paso else f"solo {len(comunes)} filas guardadas ese dia con que comparar; hacen falta {CONTRASTE_MINIMO}"
            elif iguales >= CASAN * len(comunes):
                dice.filas = {t: suyas[t] for t in todas if t in suyas}
                dice.sin = {t: "la bolsa no trae esa fila en el fichero de ese dia" for t in todas if t not in suyas}
                dice.ficheros[dia] = x[1]
                return dice
            elif iguales > mejor:
                mejor, motivo = iguales, f"solo {iguales} de {len(comunes)} filas guardadas ese dia salen iguales del fichero"
    dice.sin = dict.fromkeys(todas, motivo)
    return dice


# ---------------------------------------------------------------------------------------------------- comparar
@dataclass
class Plan:
    iguales: int = 0
    distintas: dict[Clave, tuple[Fila, Fila]] = field(default_factory=dict)      # (la nuestra, la suya)
    parecidas: dict[Clave, tuple[Fila, Fila]] = field(default_factory=dict)      # no son iguales, y no estan mal: se quedan
    faltan: dict[Clave, Fila] = field(default_factory=dict)
    sobran: list[Clave] = field(default_factory=list)                            # guardadas que la bolsa no tiene
    sin: dict[tuple[str, str], list[int]] = field(default_factory=dict)          # (symbol, motivo) -> sin juzgar
    viejas: int = 0                                                              # no estan, y son de antes de la serie o de la poda
    abiertas: int = 0
    ficheros: dict[tuple[str, date], dict[str, str]] = field(default_factory=dict)
    de_trades: dict[Clave, tuple[list[int], dict[str, str]]] = field(default_factory=dict)   # sus minutos del fichero trades, y de cual (VEL-2)

    @property
    def pone(self) -> dict[Clave, Fila]:
        return {**{k: suya for k, (_, suya) in self.distintas.items()}, **self.faltan}


def son_iguales(campo: str, nuestra: float, suya: float) -> bool:
    return abs(nuestra - suya) < MEDIO_PASO if campo in ("volume", "buy_volume") else nuestra == suya


def esta_mal(campos: tuple[str, ...], nuestra: Fila, suya: Fila) -> bool:
    """Lo que no es igual, ¿hay que cambiarlo? De long_short_ratio, nunca: solo se ponen las que faltan."""
    if campos != VELA:
        return False
    o, h, m, c, v, bv, *_ = (abs(a - b) for a, b in zip(nuestra, suya, strict=True))
    return h > 0 or m > 0 or o > APERTURA * suya[0] or c > APERTURA * suya[3] or max(v, bv) > VOLUMEN * suya[4]


def planea(bolsas: dict[str, Bolsa], guardadas: dict[Clave, Fila], nace: dict[str, float], campos: tuple[str, ...], segundos: int,
           ahora: float, solo: set[Clave] | None = None) -> Plan:
    """`nace`: symbol -> desde cuando una fila que no esta es una fila que falta. `ahora`, el reloj de la base. Con `solo` (CAB-2) se miran
    esas y nada mas, y la que no es igual esta mal por poco que se aparte."""
    plan = Plan()
    for symbol, dice in bolsas.items():
        plan.ficheros.update({(symbol, d): f for d, f in dice.ficheros.items()})
        plan.de_trades.update({(symbol, t): (m, dice.trades[_hora(t).date()]) for t, m in dice.de_trades.items() if m})
        suyas = {t for s, t in guardadas if s == symbol}
        for t in sorted(suyas | dice.filas.keys() | dice.sin.keys()):
            clave, nuestra, suya = (symbol, t), guardadas.get((symbol, t)), dice.filas.get(t)
            if solo is not None and clave not in solo:
                continue
            if t + segundos > ahora:
                plan.abiertas += 1
            elif nuestra is None and t < nace.get(symbol, math.inf):
                plan.viejas += 1
            elif t in dice.sin:
                plan.sin.setdefault((symbol, dice.sin[t]), []).append(t)
            elif suya is None:
                if nuestra is not None:
                    plan.sobran.append(clave)
            elif nuestra is None:
                plan.faltan[clave] = suya
            elif all(map(son_iguales, campos, nuestra, suya)):
                plan.iguales += 1
            else:
                (plan.distintas if solo is not None or esta_mal(campos, nuestra, suya) else plan.parecidas)[clave] = (nuestra, suya)
    return plan


# ---------------------------------------------------------------------------------------------------- la base
@dataclass(frozen=True)
class Serie:
    """Lo que cambia entre ohlcv y long_short_ratio."""
    tabla: str
    intervalo: str
    segundos: int
    feed: str
    campos: tuple[str, ...]
    dueno: Any

    def filas_sql(self) -> str:
        return (f"SELECT symbol, extract(epoch FROM ts)::bigint AS t, row_to_json(x)::text AS fila FROM {self.tabla} x"  # noqa: S608
                " WHERE symbol = ANY($1::text[]) AND interval = $2 AND ts >= $3 AND ts < $4")

    def huecos_sql(self) -> str:
        """Los declarados que tocan el tramo y ya tienen todas sus filas."""
        return f"""
            SELECT g.id, g.recovery_metadata, row_to_json(g)::text AS fila FROM data_gap g
             WHERE g.feed = $1 AND g.exchange = 'binance' AND g.market = 'perpetual' AND g.symbol = $2 AND g.granularity = $3
               AND g.start_ts < $5 AND g.end_ts > $4 AND {BLOQUEA_SQL}
               AND (SELECT count(*) FROM {self.tabla} x WHERE x.symbol = g.symbol AND x.interval = $3 AND x.ts >= g.start_ts
                       AND x.ts < g.end_ts) >= extract(epoch FROM g.end_ts - g.start_ts) / {self.segundos}
             ORDER BY g.id FOR UPDATE OF g NOWAIT"""  # noqa: S608 -- constantes del modulo


def serie_de(intervalo: str) -> Serie:
    if intervalo == "ratio":
        return Serie("long_short_ratio", "5min", 300, "long_short_ratio", RATIO, long_short_ratio)
    return Serie("ohlcv", intervalo, SEGUNDOS[intervalo], f"ohlcv_{intervalo}", VELA, ohlcv)


async def _filas(conn: Any, serie: Serie, symbols: Iterable[str], desde: int, hasta: int) -> dict[Clave, str]:
    return {(f["symbol"], f["t"]): f["fila"]
            for f in await conn.fetch(serie.filas_sql(), sorted(symbols), serie.intervalo, _hora(desde), _hora(hasta))}


def _valores(serie: Serie, filas: dict[Clave, str]) -> dict[Clave, Fila]:
    return {k: tuple(json.loads(f)[c] for c in serie.campos) for k, f in filas.items()}


async def _pon(conn: Any, serie: Serie, filas: dict[Clave, Fila]) -> None:
    records = [(_hora(t), symbol, serie.intervalo, *f) for (symbol, t), f in sorted(filas.items())]
    await (ohlcv.repone if serie.dueno is ohlcv else long_short_ratio.upsert)(conn, records)


def _tramos(claves: Iterable[Clave], segundos: int) -> list[tuple[str, int, int]]:
    """Tramos seguidos de una moneda, cortados en cada medianoche."""
    hechos: list[tuple[str, int, int]] = []
    for symbol, t in sorted(claves):
        if hechos and hechos[-1][0] == symbol and hechos[-1][2] == t and t % 86_400:
            hechos[-1] = (symbol, hechos[-1][1], t + segundos)
        else:
            hechos.append((symbol, t, t + segundos))
    return hechos


async def escribe_lote(conn: Any, serie: Serie, plan: Plan, antes: dict[Clave, str], symbols: Iterable[str], desde: date, hasta: date,
                       carpeta: Path, lote: str) -> int:
    """El lote entero en una transaccion; la copia, en disco antes de confirmar."""
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{CERROJO_S}s'")
        await serie.dueno.cerrojo(conn)
        if await _filas(conn, serie, symbols, _seg(desde), _seg(hasta)) != antes:
            raise S.Cambio("la tabla cambio mientras se miraba")
        await _pon(conn, serie, plan.pone)
        ahora = await _filas(conn, serie, symbols, _seg(desde), _seg(hasta))
        marcas, huecos = [], []
        for symbol, a, b in _tramos(plan.pone, serie.segundos):
            meta = {"lote": lote, "fuente": VISION, "ficheros": plan.ficheros[symbol, _hora(a).date()], "filas": (b - a) // serie.segundos}
            if de := [plan.de_trades[symbol, t] for t in range(a, b, serie.segundos) if (symbol, t) in plan.de_trades]:
                meta["trades"] = {"ficheros": de[0][1], "minutos": [_dice(m) for suyos, _ in de for m in suyos]}
            puesta = await data_gap.marca_velas(conn, serie.feed, symbol, serie.intervalo, _hora(a), _hora(b), FUENTE, json.dumps(meta))
            marcas += [puesta] if puesta else []
        for symbol in sorted({s for s, _ in plan.pone}):
            for g in await conn.fetch(serie.huecos_sql(), serie.feed, symbol, serie.intervalo, _hora(_seg(desde)), _hora(_seg(hasta))):
                await data_gap.marca_recuperado(conn, g["id"], FUENTE, json.dumps({**json.loads(g["recovery_metadata"]), "repone": {"lote": lote}}))
                huecos.append((g["id"], g["fila"]))
        S._guarda(carpeta / f"{lote}.json.gz", {
            "v": 1, "lote": lote, "intervalo": "ratio" if serie.campos is RATIO else serie.intervalo, "marcas": marcas, "huecos": huecos,
            "filas": [[*k, antes.get(k), ahora[k]] for k in sorted(plan.pone)]})
    return len(plan.pone)


async def deshace(conn: Any, ruta: Path, *, escribe: bool, retencion: dict[str, int]) -> int:
    """Cuantas filas vuelven a estar como antes del lote. Todo o nada. Las que la retencion ya se llevo no cuentan."""
    copia = S._lee_lote(ruta)
    if "certifica" in copia:
        return await deshace_certificado(conn, copia, escribe=escribe)
    if "intervalo" not in copia:                                         # las sesiones: su copia es la de repone-sesiones (CAB-2)
        return await SES.deshace(conn, ruta, escribe=escribe)
    serie = serie_de(copia["intervalo"])
    claves = [(s, t) for s, t, _, _ in copia["filas"]]
    symbols, desde, hasta = {s for s, _ in claves}, min(t for _, t in claves), max(t for _, t in claves) + 1
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{CERROJO_S}s'")
        if escribe:
            await serie.dueno.cerrojo(conn)
        limite = await _limite(conn, copia["intervalo"], retencion)
        hay = await _filas(conn, serie, symbols, desde, hasta)
        filas = [((s, t), a, d) for s, t, a, d in copia["filas"] if (s, t) in hay or t >= limite]
        if all(hay.get(k) == a for k, a, _ in filas):
            return 0                                                     # no llego a confirmarse, o ya se deshizo
        if any(hay.get(k) != d for k, _, d in filas):
            raise R.NoDeshace("hay filas que ya no son las que dejo este lote; no se deshace ninguna")
        if escribe:
            await data_gap.quita_marcas_velas(conn, copia["marcas"], FUENTE)  # antes que las filas: con la marca no se quitan
            await _pon(conn, serie, _valores(serie, {k: a for k, a, _ in filas if a is not None}))
            fuera = [k for k, a, _ in filas if a is None]
            if serie.dueno is ohlcv:
                for symbol, t in fuera:
                    await ohlcv.quita(conn, symbol, serie.intervalo, _hora(t))
            else:
                await long_short_ratio.quita(conn, [(s, _hora(t)) for s, t in fuera])
            for _, fila in copia["huecos"]:
                await data_gap.reabre_repuesto(conn, fila, json.dumps(json.loads(fila)["recovery_metadata"]))
            hay = await _filas(conn, serie, symbols, desde, hasta)
            if any(hay.get(k) != a for k, a, _ in filas):
                raise R.NoDeshace("lo devuelto no es lo de la copia; no se deshace nada")
    return len(filas)


# ---------------------------------------------------------------------------------------------------- certificar (CAB-2)
CERTIFICA = f"{FUENTE} --certifica"


def lee_publicadas(z: zipfile.ZipFile, dentro: str) -> dict[int, tuple[Any, ...]]:
    """El fichero de velas de un minuto de la bolsa: segundo en que empieza cada una -> (volumen, operaciones sueltas, volumen comprador,
    apertura, maximo, minimo, cierre)."""
    if z.namelist() != [dentro]:
        raise ValueError(f"no trae {dentro} y nada mas")
    with io.TextIOWrapper(z.open(dentro), encoding="ascii", newline="") as texto:
        filas = [x.rstrip("\r\n").split(",") for x in texto if x[:1].isdigit()]
    return {int(f[0]) // 1000: (float(f[5]), int(f[8]), float(f[9]), *map(float, f[1:5])) for f in filas}


def las_publicadas(ficheros: Ficheros, par: str, dia: date) -> tuple[dict[int, tuple[Any, ...]], dict[str, str]]:
    x = ficheros.una_vez(f"daily/klines/{par}/1m/{par}-1m-{dia}.zip", lambda ruta: ficheros._trae(ruta, lee_publicadas))
    if x is None:
        raise Malo("el fichero de velas de la bolsa no esta publicado")
    return x


def la_bolsa_la_tiene(no: Iterable[int], publicadas: dict[int, tuple[Any, ...]], segundos: int) -> dict[int, str]:
    """AUD-CAB2: de las velas que el fichero de ordenes no da enteras, las que no se pueden cerrar como «la bolsa no la tiene», y por que. Solo
    vale la que su fichero de velas da con cero operaciones en todos sus minutos; de la que no habla no se sabe."""
    tiene = {}
    for t in no:
        suyas = [x and x[:2] for x in (publicadas.get(m) for m in range(t, t + segundos, 60))]
        if None in suyas:
            tiene[t] = "el fichero de velas de la bolsa no habla de ella"
        elif any(v > 0 or n > 0 for v, n in suyas):  # type: ignore[misc]
            tiene[t] = (f"la bolsa si la publica en su fichero de velas ({sum(n for _, n in suyas)} operaciones sueltas, volumen "  # type: ignore[misc]
                        f"{math.fsum(v for v, _ in suyas):g}) aunque el de ordenes no la trae entera: se puede sacar de su fichero trades")  # type: ignore[misc]
    return tiene


def lo_que_no_tiene(o: Ordenes, dia: date, segundos: int) -> tuple[dict[int, str], tuple[int, int, int]]:
    """(vela -> por que la bolsa no la da; cuantas da enteras, y la primera y la ultima con alguna orden) de un dia. Malo si el fichero no prueba nada: con los numeros de orden
    saltados faltan ordenes que existen, y uno que empieza tarde o acaba pronto no llega a hablar de ese rato."""
    ini, fin = _seg(dia), _seg(dia + UN_DIA)
    if sum(f[6] for f in o.minutos.values()) != o.ultima[0] - o.primera[0] + 1:
        raise Malo("al fichero le faltan ordenes: sus numeros saltan")
    if any(a <= ini * 1000 or b >= fin * 1000 - 1 for a, b in o.faltas):
        raise Malo("el fichero no llega de medianoche a medianoche")
    no: dict[int, str] = {}
    enteras = 0
    for t in range(ini, fin, segundos):
        corta = next(((a, b) for a, b in o.faltas if a // 1000 < t + segundos and b // 1000 >= t), None)
        if velas(o.minutos, t, segundos) is None:
            no[t] = "ninguna orden"
        elif corta:
            no[t] = f"solo una parte: la bolsa no tiene ninguna orden entre {_ms(corta[0])} y {_ms(corta[1])}"
        else:
            enteras += 1
    con = o.minutos.keys()
    return no, (enteras, min(con) // segundos * segundos, max(con) // segundos * segundos)


def _ms(ms: int) -> str:
    return f"{_hora(ms / 1000):%Y-%m-%dT%H:%M:%S.%f}"[:-3] + "Z"


HUECOS_DEL_DIA_SQL = """
    SELECT g.id, g.status, g.feed_class, g.start_ts, g.end_ts, g.detection_source, row_to_json(g)::text AS fila FROM data_gap g
     WHERE g.feed = $1 AND g.exchange = 'binance' AND g.market = 'perpetual' AND g.symbol = $2 AND g.granularity = $3
       AND g.start_ts < $5 AND g.end_ts > $4 ORDER BY g.id"""


async def _del_dia(conn: Any, serie: Serie, symbol: str, dia: date, cola: str = "") -> list[Any]:
    return await conn.fetch(HUECOS_DEL_DIA_SQL + cola, serie.feed, symbol, serie.intervalo, _hora(_seg(dia)), _hora(_seg(dia + UN_DIA)))


def _esperan(g: Any, hay: set[int], segundos: int, esta: bool = False) -> list[int]:
    """Las velas del hueco que no estan en la tabla (o, con `esta`, las que si)."""
    return [t for t in range(int(g["start_ts"].timestamp()), int(g["end_ts"].timestamp()), segundos) if (t in hay) is esta]


def _por_que_no(g: Any, huecos: list[Any], hay: set[int], no: dict[int, str], serie: Serie, dia: date, limite: datetime,
                tiene: dict[int, str]) -> str:
    """Por que este hueco no se puede cerrar aqui, o ""."""
    esperan = _esperan(g, hay, serie.segundos)
    if g["end_ts"] > limite:
        return f"el proveedor aun puede darla; se mira a los {ESPERA_CERTIFICA.days} dias"
    if g["start_ts"] < _hora(_seg(dia)) or g["end_ts"] > _hora(_seg(dia + UN_DIA)):
        return "cruza la medianoche, y se mira dia a dia"
    if not esperan:
        return "ya tiene todas sus velas: lo cierra la recuperacion sola"
    if trae := [t for t in esperan if t not in no]:
        return f"el fichero de la bolsa trae {len(trae)} de las que faltan, desde {_dice(trae[0])}: se ponen con la misma orden sin --certifica"
    if suya := next((t for t in esperan if t in tiene), None):
        return f"{_dice(suya)} {tiene[suya]}"
    hijos = {(h["start_ts"], h["end_ts"]) for h in huecos if h["detection_source"] == PARTITION_DETECTION_SOURCE
             and h["start_ts"] < g["end_ts"] and h["end_ts"] > g["start_ts"] and h["id"] != g["id"]}
    return "ya se partio de otra manera" if hijos and hijos != {(a, b) for a, b, _ in _trozos(g, hay, serie.segundos)} else ""


def _trozos(g: Any, hay: set[int], segundos: int) -> tuple[tuple[datetime, datetime, bool], ...]:
    return partition_runs(g["start_ts"], g["end_ts"], timedelta(seconds=segundos), [_hora(t) for t in _esperan(g, hay, segundos, True)])


async def _cierra_hueco(conn: Any, serie: Serie, symbol: str, dia: date, g: Any, hay: set[int], prueba: str,
                        contesta: tuple[int, int, int]) -> None:
    """Cierra una fila sin resolver; si tiene velas dentro, la parte y cierra sus trozos. La gemela encuentra los trozos ya hechos."""
    trozos = _trozos(g, hay, serie.segundos)
    de_antes = {(h["start_ts"], h["end_ts"]) for h in await _del_dia(conn, serie, symbol, dia)
                if h["detection_source"] == PARTITION_DETECTION_SOURCE and h["id"] != g["id"]}
    if len(trozos) > 1 and trozos[0][:2] not in de_antes:
        await partition_gap_by_source_coverage(conn, gap_id=g["id"], proof_source=CERTIFICA,
                                               present_buckets=[_hora(t) for t in _esperan(g, hay, serie.segundos, True)])
    for a, b, esta in trozos:
        if not esta:
            await archive_source_response_absence(
                conn, feed=serie.feed, exchange="binance", market="perpetual", symbol=symbol, granularity=serie.intervalo, window_start=a,
                window_end=b, response_first_bucket=_hora(contesta[1]), response_last_bucket=_hora(contesta[2]), window_returned_rows=0,
                response_returned_rows=contesta[0], proof_source=CERTIFICA)
            await data_gap.adjunta_prueba(conn, serie.feed, symbol, serie.intervalo, a, b, CERTIFICA, prueba)
            continue
        for h in await _del_dia(conn, serie, symbol, dia):
            if (h["start_ts"], h["end_ts"], h["detection_source"], h["status"]) == (a, b, PARTITION_DETECTION_SOURCE, "unresolved"):
                await data_gap.recupera_por_cadencia(conn, h["id"], a, b, CERTIFICA)
    if len(trozos) > 1:
        await close_partitioned_gap(conn, gap_id=g["id"], proof_source=CERTIFICA)


async def _certifica_dia(conn: Any, serie: Serie, dia: date, sabe: dict[str, Any], *, escribe: bool, copias: Path | None, lote: str,
                         log: Callable[[str], None]) -> tuple[int, int, int]:
    """(huecos que se cierran, filas que cambian, los que se quedan abiertos) de un dia, en una transaccion y con su copia antes de confirmar."""
    limite = await conn.fetchval("SELECT now() - $1::interval", ESPERA_CERTIFICA)
    cierra, cambios, fuera = 0, [], 0
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{CERROJO_S}s'")
        if escribe:
            await serie.dueno.cerrojo(conn)
        for symbol, (o, suyos, no, contesta, tiene, de_velas) in sabe.items():
            antes = await _del_dia(conn, serie, symbol, dia, " FOR UPDATE OF g NOWAIT" if escribe else "")
            hay = {t for _, t in await _filas(conn, serie, [symbol], _seg(dia), _seg(dia + UN_DIA))}
            (nombre, suma), = suyos.items()
            for g in antes:
                if g["status"] != "unresolved" or g["feed_class"] != "cadence":
                    continue
                que = f"{g['id']} {symbol} {serie.intervalo} {_dice(g['start_ts'].timestamp())} a {_dice(g['end_ts'].timestamp())}"
                if motivo := _por_que_no(g, antes, hay, no, serie, dia, limite, tiene):
                    log(f"se queda abierto {que}: {motivo}")
                    fuera += 1
                    continue
                dicho = {_dice(t): no[t] for t in _esperan(g, hay, serie.segundos)}
                log(f"la bolsa no la tiene {que} ({g['detection_source']}): " + "; ".join(f"{t} {x}" for t, x in dicho.items()))
                cierra += 1
                if escribe:
                    await _cierra_hueco(conn, serie, symbol, dia, g, hay, json.dumps({"prueba": {
                        "pregunta": f"las velas de {serie.intervalo} que faltan de {symbol}, en el fichero de ordenes de la bolsa de ese dia",
                        "fichero": f"{VISION}daily/aggTrades/{FUTURES_PAIR_MAP[symbol]}/{nombre}", "sha256": suma, "velas": de_velas,
                        "visto": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}", "ordenes": [o.primera[0], o.ultima[0]],
                        "agujeros": [[_ms(a), _ms(b)] for a, b in o.faltas], "contesta": dicho, "lote": lote}}), contesta)
            if escribe:
                eran = {g["id"]: g["fila"] for g in antes}
                cambios += [[g["id"], eran.get(g["id"]), g["fila"]] for g in await _del_dia(conn, serie, symbol, dia) if eran.get(g["id"]) != g["fila"]]
        if cambios:
            S._guarda(copias / f"{lote}.json.gz", {"v": 1, "lote": lote, "intervalo": serie.intervalo, "certifica": cambios})  # type: ignore[operator]
    return cierra, len(cambios), fuera


async def certifica(conn: Any, red: Any, desde: date, hasta: date, intervalo: str, *, escribe: bool, copias: Path | None = None,
                    symbols: Iterable[str] = tuple(FUTURES_PAIR_MAP), log: Callable[[str], None] = print,
                    recibidos: SES.Recibidos | None = None) -> int:
    """Los huecos sin resolver de [desde, hasta) cuyas velas la bolsa no tiene. Solo se pide el fichero del dia que tenga alguno."""
    ficheros = Ficheros(red, copias / "leidos" if copias and copias.is_dir() else None, recibidos)
    serie, corrida, sale, total = serie_de(intervalo), f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}Z", 0, 0
    if escribe:
        R._cabe(copias)
    for dia in _dias(desde, hasta):
        sabe: dict[str, Any] = {}
        for symbol in sorted(symbols):
            if not any(g["status"] == "unresolved" and g["feed_class"] == "cadence" for g in await _del_dia(conn, serie, symbol, dia)):
                continue
            try:
                x = ficheros.ordenes(FUTURES_PAIR_MAP[symbol], dia, dia + UN_DIA)
                if x is None:
                    raise Malo("el fichero no esta publicado")
                no, contesta = lo_que_no_tiene(x[0], dia, serie.segundos)
                publicadas, de_velas = las_publicadas(ficheros, FUTURES_PAIR_MAP[symbol], dia)
                sabe[symbol] = (*x, no, contesta, la_bolsa_la_tiene(no, publicadas, serie.segundos), de_velas)
            except (R.Pendiente, Malo) as e:
                log(f"sin mirar {symbol} {intervalo} {dia}: {e}")
                sale = 2
        if not sabe:
            continue
        lote = f"repone-velas-{corrida}-{intervalo}-{dia}"
        try:
            cierra, filas, fuera = await _certifica_dia(conn, serie, dia, sabe, escribe=escribe, copias=copias, lote=lote, log=log)
        except (asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
            log(f"{dia} sin escribir: la tabla esta ocupada")
            sale = 2
            continue
        except ValueError as e:                                          # el fichero no rodea el hueco: archive_source_response_absence no lo admite
            log(f"{dia} sin escribir: {e}")
            sale = 2
            continue
        total, sale = total + cierra, 2 if fuera else sale
        log(f"{dia} {intervalo} huecos={cierra} abiertos={fuera}" + (f" filas={filas}" + (f" lote={lote}" if filas else "") if escribe else " ensayo"))
    log(f"TOTAL {intervalo} certificados={total}")
    return sale


async def deshace_certificado(conn: Any, copia: dict[str, Any], *, escribe: bool) -> int:
    """Las filas de data_gap como estaban, byte a byte, y fuera los trozos que abrio el lote. Todo o nada."""
    cambios = copia["certifica"]
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{CERROJO_S}s'")
        hay = {f["id"]: f["fila"] for f in await conn.fetch(
            "SELECT id, row_to_json(g)::text AS fila FROM data_gap g WHERE id = ANY($1::bigint[])" + (" FOR UPDATE NOWAIT" if escribe else ""),
            [i for i, _, _ in cambios])}
        if all(hay.get(i) == a for i, a, _ in cambios):
            return 0                                                     # no llego a confirmarse, o ya se deshizo
        if any(hay.get(i) != d for i, _, d in cambios):
            raise R.NoDeshace("hay filas que ya no son las que dejo este lote; no se deshace ninguna")
        if escribe:
            await data_gap.quita_marcas_velas(conn, [i for i, a, _ in cambios if a is None], PARTITION_DETECTION_SOURCE)
            for _, a, _ in cambios:
                if a is not None:
                    await data_gap.devuelve(conn, a)
    return len(cambios)


# ---------------------------------------------------------------------------------------------------- la corrida
async def _limite(conn: Any, intervalo: str, retencion: dict[str, int]) -> float:
    """Lo mas viejo que la retencion deja, en segundos: `daily` no se poda (app/datos/ohlcv.py RETENCION_SQL)."""
    dias = retencion.get(intervalo)
    return -math.inf if dias is None else (await conn.fetchval("SELECT now() - make_interval(days => $1)", dias)).timestamp()


def lotes_de(desde: date, hasta: date, intervalo: str) -> list[Tramo]:
    hechos = []
    while desde < hasta:
        fin = min(hasta, fin_de_mes(desde)) if intervalo in ("4hour", "daily") else desde + UN_DIA
        hechos.append((desde, fin))
        desde = fin
    return hechos


def _cifra(x: float) -> str:
    return f"{x:.8f}".rstrip("0").rstrip(".")


def _di(plan: Plan, serie: Serie, log: Callable[[str], None]) -> None:
    for que, cuales in (("distinta", plan.distintas), ("parecida, se queda", plan.parecidas)):
        for (symbol, t), (nuestra, suya) in sorted(cuales.items()):
            log(f"{que} {symbol} {serie.intervalo} {_dice(t)} " + " ".join(
                f"{c}={_cifra(a)}->{_cifra(b)}" for c, a, b in zip(serie.campos, nuestra, suya, strict=True) if not son_iguales(c, a, b)))
    for que, claves in (("falta", plan.faltan), ("la bolsa no la tiene, se queda", plan.sobran)):
        for symbol, a, b in _tramos(claves, serie.segundos):
            log(f"{que} {symbol} {serie.intervalo} {_dice(a)} a {_dice(b)}: {(b - a) // serie.segundos}")
    for (symbol, motivo), cuales in sorted(plan.sin.items()):
        log(f"sin juzgar {symbol} {serie.intervalo} {len(cuales)} desde {_dice(cuales[0])}: {motivo}")


MARCADOS_SQL = """
SELECT symbol, extract(epoch FROM start_ts)::bigint AS a, extract(epoch FROM end_ts)::bigint AS b FROM data_gap
 WHERE feed = 'ohlcv_1min' AND exchange = 'binance' AND market = 'perpetual' AND recovered_by = $1 AND start_ts < $3 AND end_ts > $2"""


class Contienen:
    """CAB-2 (CAP6-N3) · Los minutos que esta orden cambia, o que cambio en otra corrida (los dice su marca de data_gap): la vela de 5 min, de
    4 horas y del dia, y la sesion, que los contienen se quedaban con la suma vieja si se apartaba menos del uno por ciento."""

    def __init__(self, ficheros: Ficheros) -> None:
        self.ficheros = ficheros
        self.del_mes: set[Clave] = set()
        self.todos: set[Clave] = set()
        self.puestos: dict[Clave, Fila] = {}                             # lo que quedaria: en un ensayo la base aun no lo tiene
        self.probados: set[date] = set()                                 # los dias en que todos los minutos se han podido juzgar

    async def apunta(self, conn: Any, plan: Plan, a: date, b: date) -> None:
        suyos = set(plan.pone)
        for f in await conn.fetch(MARCADOS_SQL, FUENTE, _hora(_seg(a)), _hora(_seg(b))):
            suyos |= {(f["symbol"], t) for t in range(max(f["a"], _seg(a)), min(f["b"], _seg(b)), 60)}
        self.del_mes |= suyos
        self.todos |= suyos
        self.puestos |= plan.pone
        if not plan.sin and not plan.abiertas:
            self.probados |= set(_dias(a, b))

    def de(self, segundos: int) -> set[Clave]:
        return {(s, t - t % segundos) for s, t in self.del_mes}


def _sesion(velas_: list[tuple[int, Fila]]) -> dict[str, Any]:
    """El grupo `fut` de SESSION_QUERY (app/daily_agg.py) sobre esas velas de un minuto."""
    v = [f for _, f in sorted(velas_)]
    return {"price_open": v[0][0], "price_close": v[-1][3], "price_high": max(f[1] for f in v), "price_low": min(f[2] for f in v),
            "volume_usd": math.fsum(f[4] * f[3] for f in v), "cvd_fut_usd": math.fsum((2 * f[5] - f[4]) * f[3] for f in v),
            "tx_count": sum(f[6] for f in v), "futures_ohlcv_minutes": len(v)}


async def _planea_sesion(conn: Any, symbol: str, sesion: date, fila: dict[str, Any], minutos: Contienen) -> tuple[dict[str, Any], str, bool]:
    """(lo que cambia, lo que se dice, si se queda sin mirar)."""
    ini, fin = (int(x.timestamp()) for x in SES.session_bounds(sesion))
    ultima = daily_agg.latest_closed_session_date(await conn.fetchval("SELECT now()"))
    if sesion > ultima:
        return {}, "", False                                             # sin cerrar: la escribe la pasada de cada hora
    if fila["session_coverage_version"] is None and sesion <= SES.ULTIMA_SESION_DIA_UTC:
        return {}, "sin mirar: su fila es del dia UTC; coin-op repone-sesiones la rehace entera", True
    dias = {_hora(ini).date(), _hora(fin - 60).date()}
    if not dias <= minutos.probados:
        return {}, f"sin mirar: tiene minutos fuera de lo que se ha comprobado; pide del {min(dias)} al {max(dias) + UN_DIA}", True
    serie = serie_de("1min")
    velas_ = _valores(serie, await _filas(conn, serie, [symbol], ini, fin)) | {k: f for k, f in minutos.puestos.items() if k[0] == symbol and ini <= k[1] < fin}
    if len(velas_) != (fin - ini) // 60:
        return {}, f"sin mirar: tiene {len(velas_)} velas de {(fin - ini) // 60}", True
    nueva = _sesion([(t, f) for (_, t), f in velas_.items()])
    cambios = {c: v for c, v in nueva.items() if fila[c] is None or not math.isclose(fila[c], v, rel_tol=1e-9, abs_tol=0.005)}
    dice = " ".join(f"{c}={SES._di(fila[c])}/{SES._di(v)}" for c, v in cambios.items())
    if cambios and (ultima - sesion).days < get_settings().DAILY_LOOKBACK_DAYS and await daily_agg._por_rehacer(
            conn, symbol, sesion, (ultima - sesion).days):
        return {}, f"la rehace la pasada de cada hora: {dice}", False
    return cambios, dice, False


async def _sesiones(conn: Any, minutos: Contienen, *, escribe: bool, copias: Path | None, corrida: str, log: Callable[[str], None]) -> int:
    """Las sesiones cerradas que contienen a esos minutos, con la suma de las velas que quedan. Un lote, con la copia de repone-sesiones."""
    claves = sorted({(s, d) for s, t in minutos.todos for d in SES.sesiones_de(_hora(t), _hora(t + 60))})
    lote, sin, hecho, planes = f"repone-velas-{corrida}-sesiones-{claves[0][1]}", 0, False, {}
    for vuelta in range(VUELTAS):
        vistas, planes, dichas, sin = await SES._lee(conn, claves), {}, [], 0
        for (symbol, sesion), texto in vistas.items():
            cambios, dice, sin_mirar = await _planea_sesion(conn, symbol, sesion, json.loads(texto), minutos)
            sin += sin_mirar
            if cambios:
                planes[symbol, sesion] = cambios
            if dice:
                dichas.append(f"sesion {sesion} {symbol} {dice}")
        if not (escribe and planes):
            break
        try:
            await SES.escribe(conn, vistas, planes, copias, lote)
            hecho = True
            break
        except (S.Cambio, asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
            if vuelta == VUELTAS - 1:
                dichas.append("sesiones sin escribir: la tabla esta ocupada")
                sin, planes = sin + len(planes), {}
            await asyncio.sleep(vuelta + 1)
    for linea in dichas:
        log(linea)
    log(f"sesiones que los contienen={len(vistas)} {'cambiadas' if hecho else 'cambiarian'}={len(planes)} sin_mirar={sin}"
        + (f" lote={lote}" if hecho else "" if escribe else " ensayo"))
    return 2 * bool(sin)


async def repone(conn: Any, red: Any, desde: date, hasta: date, intervalo: str, *, escribe: bool, retencion: dict[str, int],
                 copias: Path | None = None, symbols: Iterable[str] = tuple(FUTURES_PAIR_MAP), log: Callable[[str], None] = print,
                 recibidos: SES.Recibidos | None = None, contienen: Contienen | None = None) -> int:
    """`contienen`: los minutos cambiados, cuando lo que se mira son las velas que los contienen (CAB-2)."""
    ficheros = contienen.ficheros if contienen else Ficheros(red, copias / "leidos" if copias and copias.is_dir() else None, recibidos)
    minutos = Contienen(ficheros) if intervalo == "1min" else None
    serie, sale, total = serie_de(intervalo), 0, defaultdict(int)
    symbols, corrida = sorted(symbols), f"{datetime.now(UTC):%Y%m%dT%H%M%S%f}Z"
    if escribe:
        R._cabe(copias)
    # Los ficheros de un mes entero sirven a todos sus dias: 1min y 5min los leen una vez y se reparten.
    for mes in lotes_de(desde, hasta, "daily") if intervalo != "ratio" else lotes_de(desde, hasta, intervalo):
        ahora = (await conn.fetchval("SELECT now()")).timestamp()
        hoy, bolsas = _hora(ahora).date(), {}
        if minutos:
            ficheros.memo = {}
        if intervalo != "ratio":
            bolsas = {s: bolsa_de_velas(ficheros, FUTURES_PAIR_MAP[s], *mes, serie.segundos, hoy) for s in symbols}
        for a, b in lotes_de(*mes, intervalo):
            lote, n = f"repone-velas-{corrida}-{intervalo}-{a}", 0
            for vuelta in range(VUELTAS):
                antes = await _filas(conn, serie, symbols, _seg(a), _seg(b))
                guardadas, limite = _valores(serie, antes), await _limite(conn, intervalo, retencion)
                if intervalo == "ratio" and not vuelta:
                    bolsas = {s: bolsa_de_razones(ficheros, FUTURES_PAIR_MAP[s], a, {t: f for (x, t), f in guardadas.items() if x == s}, hoy)
                              for s in symbols}
                primeras = await conn.fetch(f"SELECT s, (SELECT min(ts) FROM {serie.tabla} WHERE symbol = s AND interval = $2) AS ts"  # noqa: S608
                                            " FROM unnest($1::text[]) s", symbols, serie.intervalo)
                nace = {f["s"]: max(limite, f["ts"].timestamp()) for f in primeras if f["ts"]}
                solo = contienen.de(serie.segundos) if contienen else None
                for s in symbols:
                    await rellena(conn, ficheros, serie, s, bolsas[s], guardadas, nace.get(s, math.inf), solo, _seg(a), _seg(b), log)
                suyo = {s: Bolsa({t: f for t, f in x.filas.items() if _seg(a) <= t < _seg(b)},
                                 {t: m for t, m in x.sin.items() if _seg(a) <= t < _seg(b)}, x.ficheros,
                                 de_trades=x.de_trades, trades=x.trades) for s, x in bolsas.items()}
                plan = planea(suyo, guardadas, nace, serie.campos, serie.segundos, ahora, solo)
                if not (escribe and plan.pone):
                    break
                try:
                    n = await escribe_lote(conn, serie, plan, antes, symbols, a, b, copias, lote)
                    break
                except (S.Cambio, asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
                    if vuelta == VUELTAS - 1:
                        log(f"{a} sin escribir: la tabla esta ocupada")
                        sale = 2
                    await asyncio.sleep(vuelta + 1)
            _di(plan, serie, log)
            cuenta = {"iguales": plan.iguales, "distintas": len(plan.distintas), "faltan": len(plan.faltan), "sobran": len(plan.sobran),
                      "sin_juzgar": sum(map(len, plan.sin.values())), "anteriores": plan.viejas, "abiertas": plan.abiertas,
                      "parecidas": len(plan.parecidas), "filas": n}
            for k, x in cuenta.items():
                total[k] += x
            sale = 2 if plan.sin else sale
            if minutos:
                await minutos.apunta(conn, plan, a, b)
            log(f"{a} a {b} {intervalo} " + " ".join(f"{k}={x}" for k, x in cuenta.items() if k != "filas")
                + (f" filas={n}" + (f" lote={lote}" if n else "") if escribe else " ensayo"))
        for mayor in MAYORES if minutos and minutos.del_mes else ():
            sale = max(sale, await repone(conn, red, *mes, mayor, escribe=escribe, retencion=retencion, copias=copias, symbols=symbols, log=log,
                                          contienen=minutos))
        if minutos:
            minutos.del_mes, ficheros.memo = set(), None
    if minutos and minutos.todos:
        sale = max(sale, await _sesiones(conn, minutos, escribe=escribe, copias=copias, corrida=corrida, log=log))
    log(f"TOTAL {intervalo} " + " ".join(f"{k}={x}" for k, x in total.items()))
    return sale


async def _corre(args: argparse.Namespace) -> int:
    ajustes = get_settings()
    retencion = {"1min": ajustes.HARD_DATA_RETENTION_DAYS, "5min": ajustes.HTF_DATA_RETENTION_DAYS,
                 "4hour": ajustes.HTF_DATA_RETENTION_DAYS, "ratio": ajustes.HARD_DATA_RETENTION_DAYS}
    carpeta = Path(os.environ.get("STATE_DIRECTORY") or CARPETA_COPIAS)
    async with R._conexion(args.dsn) as conn:
        try:
            if args.certifica:
                return await certifica(conn, S.Despacio(), args.desde, args.hasta, args.intervalo, escribe=args.escribe, copias=carpeta,
                                       symbols=set(ajustes.SYMBOLS) & set(FUTURES_PAIR_MAP),
                                       recibidos=SES.Recibidos(args.ficheros, args.sha256, CABECERA_LEIDOS) if args.ficheros else None)
            if not args.deshace:
                return await repone(conn, S.Despacio(), args.desde, args.hasta, args.intervalo, escribe=args.escribe, retencion=retencion,
                                    copias=carpeta, symbols=set(ajustes.SYMBOLS) & set(FUTURES_PAIR_MAP),
                                    recibidos=SES.Recibidos(args.ficheros, args.sha256, CABECERA_LEIDOS) if args.ficheros else None)
            filas = await deshace(conn, carpeta / f"{args.deshace}.json.gz", escribe=args.escribe, retencion=retencion)
            print(f"filas={filas} {'deshecho' if args.escribe else 'ensayo'}")
            return 0
        except (R.SinCopia, R.NoDeshace) as e:
            print(f"NO: {e}")
        except asyncpg.LockNotAvailableError:
            print("NO: la tabla esta ocupada; no se ha tocado nada")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("--dsn", help="por defecto, el del servicio")
    ap.add_argument("--desde", type=S._fecha, help="AAAA-MM-DD, UTC; entra")
    ap.add_argument("--hasta", type=S._fecha, help="igual; no entra")
    ap.add_argument("--intervalo", choices=tuple(SEGUNDOS))
    ap.add_argument("--certifica", action="store_true", help="con un tramo de 1min o 5min: cierra los huecos de lo que la bolsa no tiene")
    ap.add_argument("--deshace", metavar="LOTE")
    ap.add_argument("--escribe", action="store_true")
    ap.add_argument("--ficheros", type=Path, metavar="FICHERO", help="lo que dejo --junta, en vez de bajar los de ordenes; con su --sha256")
    ap.add_argument("--sha256", metavar="HUELLA")
    ap.add_argument("--prueba", metavar="ZIP", help="baja y lee aqui ese fichero, y lo compara con el de --ficheros")
    ap.add_argument("--lee", nargs="+", type=Path, metavar="ZIP", help="sin base: deja en --en lo leido de esos ficheros de aggTrades o de trades")
    ap.add_argument("--en", type=Path, metavar="CARPETA")
    ap.add_argument("--junta", type=Path, metavar="CARPETA", help="sin base: lo de --lee, junto en CARPETA.tar")
    R.TR.argumento(ap)
    args = ap.parse_args(argv)
    R.TR.instala(args.techo)
    tramo = args.desde or args.hasta or args.intervalo
    if sum(map(bool, (tramo, args.deshace, args.prueba, args.lee or args.en, args.junta))) != 1:
        ap.error("una cosa cada vez: --desde, --hasta e --intervalo; --deshace; --prueba; --lee y --en; o --junta")
    if args.deshace and not LOTE.fullmatch(args.deshace):
        ap.error("--deshace lleva el nombre de un lote")
    if tramo and not (args.desde and args.hasta and args.desde < args.hasta and args.intervalo):
        ap.error("faltan --desde, --hasta (posterior) o --intervalo")
    if args.certifica and args.intervalo not in ("1min", "5min"):
        ap.error("--certifica va con --desde, --hasta y --intervalo 1min o 5min")
    if bool(args.lee) != bool(args.en) or args.escribe and not (tramo or args.deshace):
        ap.error("--lee va con --en, y --escribe, con un tramo o con --deshace")
    if (bool(args.ficheros) != bool(args.sha256) or args.prueba and not args.ficheros
            or args.ficheros and not (args.prueba or tramo and args.intervalo != "ratio")):
        ap.error("--ficheros va con su --sha256, en --prueba o en un tramo de velas")
    if args.lee:
        return lee_aqui(args.lee, args.en)
    if args.junta:
        return junta(args.junta)
    if args.prueba:
        try:
            return prueba(S.Despacio(), SES.Recibidos(args.ficheros, args.sha256, CABECERA_LEIDOS), args.prueba)
        except R.SinCopia as e:
            print(f"NO: {e}")
            return 1
    return asyncio.run(_corre(args))


if __name__ == "__main__":
    sys.exit(main())

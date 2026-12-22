"""L63-OI · repone barras de 5 min de open_interest (Binance) y oi_bybit que faltan, desde lo que publica cada bolsa.

    repone_oi.py extrae --desde T --hasta T --publico CARPETA [--baja] --vecinos TABLA=CSV ... --salida FICHERO
    repone_oi.py repone FICHERO --sha256 H [--escribe] [--dsn DSN]
    repone_oi.py repone --deshace LOTE [--escribe] [--dsn DSN]

LA BARRA (medida contra 2.015 barras por moneda y bolsa, del 2026-12-07 al 12-14). El proveedor guarda dolares, y lo publico
es una foto cada 5 min: contratos y precio. Su oi_close del bucket T es la foto de T+5, y su oi_open son los contratos de la
foto de T por el precio de la de T+5 (toda la barra lleva UN precio: app/data_gaps.py, «LA FORMULA DEL PROVEEDOR»). El maximo
y el minimo de dentro no los publica nadie, y las dos tablas no admiten NULL (sql/schema.sql): se ponen el mayor y el menor
de apertura y cierre. Por eso apertura, maximo y minimo van marcados «aproximado».

EXTRAE no toca ninguna base. Las filas guardadas de 48 h antes y 48 h despues (--vecinos, un COPY) dicen que buckets faltan y
juzgan la fuente: si el campo que mejor casa no es oi_close con la foto de T+5, o su p99 pasa del 0,5 % en una moneda, esa
bolsa no sale. Binance va contra su CHECKSUM; Bybit no publica huella y se apunta la de lo que contesto.

REPONE solo INSERTA lo que falta: lo que ya esta ni se cambia ni es un error, se cuenta. En la misma transaccion rehace los
resumenes de esos dias (open_interest_daily y el OI de daily_session_agg) con las funciones del job diario, cierra los huecos
de data_gap que quedan enteros y lo apunta todo en reparacion_diaria. Sin --escribe solo mira. Un resumen que ya se midio con
todas sus muestras no se cambia: si un dia lo tiene, no se escribe nada.

--deshace LOTE borra las filas que siguen valiendo lo que puso el lote, rehace los resumenes con lo que queda y devuelve los
huecos a como estaban. Las que otro cambio despues se quedan, y dice cuales.

rc: 0 bien · 1 base ocupada o error, sin escribir nada · 2 fichero o argumentos malos · 3 algo no es lo esperado ·
4 la conexion se perdio AL CONFIRMAR: no se sabe si escribio (el mensaje dice que orden lo contesta).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import csv
import hashlib
import io
import json
import math
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg

AQUI = Path(__file__).resolve()
for _p in (str(AQUI.parent), str(AQUI.parents[2])):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import repara_diario as rd  # noqa: E402

from app.config import FUTURES_PAIR_MAP  # noqa: E402

Para, Cambio = rd.Para, rd.Cambio
CINCO = timedelta(minutes=5)
VECINDAD = timedelta(hours=48)
P99_MAXIMO = 0.5  # % entre lo guardado y lo publico; por encima, el nivel haria un escalon en los bordes del hueco
VECINOS_MINIMOS = 144  # por lado: medio dia. Con menos, un p99 no dice nada
CAMPOS = ("oi_open", "oi_high", "oi_low", "oi_close")
# tabla -> (bolsa en data_gap, source en open_interest_daily, de donde sale)
TABLAS = {
    "open_interest": ("binance", "coinalyze", "data.binance.vision metrics"),
    "oi_bybit": ("bybit", "bybit", "api.bybit.com open-interest x kline"),
}
FEED, MERCADO, GRANO = "open_interest_5min", "perpetual", "5min"  # identidad de los huecos (app/ingest.py BARRIDO_CADENCIA)
METODO = "public_history"
APROXIMADO = "aproximado"
CABECERA = ("tabla", "clave", *CAMPOS, "fuente", "sha256_origen")
RESUMEN_DIA = ("oi_open", "oi_high", "oi_low", "oi_close", "samples")
RESUMEN_SESION = (*CAMPOS, "oi_5m_samples")
CLAVE_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d[05]:00Z")
ORIGEN = re.compile(r"[0-9a-f]{64}(,[0-9a-f]{64})*")
VISION = "https://data.binance.vision/data/futures/um/daily/metrics/{par}/{fichero}"
BYBIT = "https://api.bybit.com/v5/market/"

Serie = tuple[str, str]  # (tabla, symbol)


@dataclass(frozen=True)
class Foto:
    contratos: float
    usd: float
    origen: tuple[str, ...]


@dataclass(frozen=True)
class Barra:
    linea: int
    tabla: str
    symbol: str
    ts: datetime
    valores: tuple[float, float, float, float]  # en el orden de CAMPOS
    fuente: str
    origen: str

    @property
    def clave(self) -> str:
        return clave_de(self.symbol, self.ts)


def clave_de(symbol: str, ts: datetime) -> str:
    return f"{symbol}/{ts.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"


def de_clave(clave: str) -> tuple[str, datetime]:
    symbol, _, ts = clave.partition("/")
    if symbol not in rd.SIMBOLOS:
        raise ValueError(f"simbolo fuera de la lista: {symbol!r}")
    if not CLAVE_TS.fullmatch(ts):
        raise ValueError(f"no es el inicio de un bucket de 5 min en UTC: {ts!r}")
    return symbol, datetime.fromisoformat(ts)


# ----------------------------------------------------------------- lo publico


def _pide(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 - las direcciones fijas de arriba
        return r.read()


def ficheros(tabla: str, par: str, dia: date) -> dict[str, str]:
    """nombre -> direccion de lo que hace falta para las fotos de un dia. En orden: la huella de Binance, antes."""
    if tabla == "open_interest":
        zip_ = f"{par}-metrics-{dia}.zip"
        return {n: VISION.format(par=par, fichero=n) for n in (zip_ + ".CHECKSUM", zip_)}
    inicio = int(datetime(dia.year, dia.month, dia.day, tzinfo=UTC).timestamp()) * 1000
    medio = 43_200_000  # la respuesta trae 200 fotos como mucho: dos mitades de 144
    pedidos = {f"bybit-oi-{par}-{dia}-{i + 1}.json": ("open-interest", {
        "category": "linear", "symbol": par, "intervalTime": "5min", "startTime": inicio + i * medio,
        "endTime": inicio + (i + 1) * medio - 1, "limit": 200}) for i in range(2)}
    pedidos[f"bybit-vela5-{par}-{dia}.json"] = ("kline", {
        "category": "linear", "symbol": par, "interval": 5, "start": inicio, "end": inicio + 2 * medio - 1, "limit": 1000})
    return {n: f"{BYBIT}{que}?{urllib.parse.urlencode(q)}" for n, (que, q) in pedidos.items()}


def _lista_bybit(crudo: bytes, par: str) -> list[Any]:
    r = json.loads(crudo)
    if r["retCode"] != 0 or r["result"]["symbol"] != par or r["result"]["category"] != "linear":
        raise ValueError(f"no es la respuesta de {par} (retCode={r['retCode']} {r['retMsg']})")
    return r["result"]["list"]


def baja(carpeta: Path, series: Iterable[Serie], dias: Iterable[date], pide=_pide, espera=time.sleep) -> int:
    """Lo que falte, cada fichero con su nombre solo cuando esta entero. Bybit contesta a veces un error con un 200: se
    pide otra vez, y lo que no es una respuesta buena no se guarda."""
    n = 0
    for tabla, symbol in series:
        par = FUTURES_PAIR_MAP[symbol]
        for dia in dias:
            for nombre, url in ficheros(tabla, par, dia).items():
                if (carpeta / nombre).exists():
                    continue
                for intento in range(5):
                    try:
                        crudo = pide(url)
                        if nombre.endswith(".json"):
                            _lista_bybit(crudo, par)
                        break
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        if intento == 4 or (isinstance(exc, urllib.error.HTTPError) and exc.code == 404):
                            raise Para(2, f"{nombre}: no se pudo bajar ({exc})") from None
                        espera(2 * (intento + 1))
                a_medias = carpeta / (nombre + ".parte")
                a_medias.write_bytes(crudo)
                a_medias.replace(carpeta / nombre)
                n += 1
    return n


def _numero(texto: Any) -> float:
    """Mayor que cero y finito: un OI de 0 es una foto que fallo, no un interes abierto nulo."""
    x = float(texto)
    if not math.isfinite(x) or x <= 0:
        raise ValueError(f"no es una cantidad: {texto!r}")
    return x


def _cantidad(texto: Any) -> float | None:
    """La misma cifra, o None si no lo es: esa foto falta, y con ella sus dos barras."""
    try:
        return _numero(texto)
    except ValueError:
        return None


def _apunta(fotos: dict[datetime, Any], ts: datetime, valor: Any) -> None:
    if fotos.setdefault(ts, valor) != valor:
        raise ValueError(f"dos valores distintos para {ts:%Y-%m-%dT%H:%MZ}")


def fotos_de(carpeta: Path, tabla: str, symbol: str, dia: date) -> dict[datetime, Foto]:
    """Las fotos de un dia UTC (de 00:00 a 23:55), en cualquier orden. La que no trae cantidad no sale; la que cae fuera del
    dia o de la rejilla de 5 min para el fichero entero."""
    par = FUTURES_PAIR_MAP[symbol]
    nombres = list(ficheros(tabla, par, dia))
    nombre = nombres[0]
    contratos: dict[datetime, float] = {}
    usd: dict[datetime, float] = {}
    try:
        crudos = {}
        for nombre in nombres:
            crudos[nombre] = (carpeta / nombre).read_bytes()
        huellas = tuple(hashlib.sha256(c).hexdigest() for n, c in crudos.items() if not n.endswith(".CHECKSUM"))
        if tabla == "open_interest":
            if crudos[nombres[0]].decode("ascii").split() != [huellas[0], nombres[1]]:
                raise ValueError("su sha256 no es el del CHECKSUM")
            with zipfile.ZipFile(io.BytesIO(crudos[nombres[1]])) as z:
                dentro, = z.namelist()
                texto = z.read(dentro).decode("ascii")
            for f in csv.DictReader(io.StringIO(texto), strict=True):
                if f["symbol"] != par:
                    raise ValueError(f"trae {f['symbol']!r}")
                ts = datetime.fromisoformat(f["create_time"]).replace(tzinfo=UTC)
                cantidad, valor = _cantidad(f["sum_open_interest"]), _cantidad(f["sum_open_interest_value"])
                if cantidad is not None and valor is not None:
                    _apunta(contratos, ts, cantidad)
                    _apunta(usd, ts, valor)
        else:
            for nombre in nombres[:2]:
                for f in _lista_bybit(crudos[nombre], par):
                    ts = datetime.fromtimestamp(int(f["timestamp"]) / 1000, UTC)
                    if (cantidad := _cantidad(f["openInterest"])) is not None:  # y no singleOpenInterest, que es la mitad
                        _apunta(contratos, ts, cantidad)
            nombre = nombres[2]
            precios: dict[datetime, float] = {}
            for f in _lista_bybit(crudos[nombre], par):  # el precio de la foto de T es la apertura de la vela que empieza en T
                _apunta(precios, datetime.fromtimestamp(int(f[0]) / 1000, UTC), _numero(f[1]))
            usd = {ts: q * precios[ts] for ts, q in contratos.items() if ts in precios}
        inicio = datetime(dia.year, dia.month, dia.day, tzinfo=UTC)
        if fuera := [ts for ts in contratos if not inicio <= ts < inicio + timedelta(days=1) or (ts - inicio) % CINCO]:
            raise ValueError(f"trae una foto de {fuera[0]:%Y-%m-%dT%H:%M:%SZ}")
    except (OSError, EOFError, ValueError, KeyError, TypeError, csv.Error, zipfile.BadZipFile) as exc:
        raise Para(2, f"{nombre}: no vale ({type(exc).__name__}: {exc})") from None
    return {ts: Foto(contratos[ts], usd[ts], huellas) for ts in sorted(contratos) if ts in usd}


def barra(fotos: dict[datetime, Foto], ts: datetime) -> tuple[float, float, float, float] | None:
    """La barra de [ts, ts + 5 min), o None si falta alguna de sus dos fotos."""
    antes, despues = fotos.get(ts), fotos.get(ts + CINCO)
    if antes is None or despues is None:
        return None
    cierre = despues.usd
    apertura = antes.contratos * (despues.usd / despues.contratos)
    return apertura, max(apertura, cierre), min(apertura, cierre), cierre


# ----------------------------------------------------------------- lo guardado contra lo publico


def contrasta(guardadas: dict[datetime, dict[str, float]], fotos: dict[datetime, Foto]) -> dict[tuple[str, int], tuple]:
    """(campo, buckets de desfase) -> (mediana %, p99 %, cuantas) de la diferencia entre lo guardado y la foto."""
    salida = {}
    for campo in ("oi_open", "oi_close"):
        for paso in (-1, 0, 1, 2):
            difs = sorted(abs(v[campo] / fotos[ts + paso * CINCO].usd - 1) * 100
                          for ts, v in guardadas.items() if ts + paso * CINCO in fotos)
            if difs:
                salida[campo, paso] = (statistics.median(difs), difs[math.ceil(len(difs) * 0.99) - 1], len(difs))
    return salida


def _motivo_de_parar(contraste: dict[tuple[str, int], tuple], por_lado: tuple[int, int]) -> str | None:
    if min(por_lado) < VECINOS_MINIMOS:
        return f"solo hay {por_lado[0]} barras guardadas antes y {por_lado[1]} despues que comparar; hacen falta {VECINOS_MINIMOS}"
    mejor = min(contraste, key=lambda k: contraste[k][0])
    if mejor != ("oi_close", 1):
        return f"lo que mejor casa es {mejor[0]} con la foto de {mejor[1] * 5:+d} min, y tenia que ser oi_close con la de +5"
    if contraste[mejor][1] > P99_MAXIMO:
        return f"el p99 es {contraste[mejor][1]:.3f} % y el tope {P99_MAXIMO} %"
    return None


def lee_vecinos(tabla: str, fichero: Path) -> dict[str, dict[datetime, dict[str, float]]]:
    """symbol -> ts -> barra, de un COPY ... TO STDOUT CSV HEADER de la tabla."""
    columnas, filas = rd.lee_csv(fichero)
    if falta := {"ts", "symbol", "interval", *CAMPOS} - set(columnas):
        raise Para(2, f"{fichero.name}: faltan columnas: {', '.join(sorted(falta))}")
    salida: dict[str, dict[datetime, dict[str, float]]] = defaultdict(dict)
    try:
        for f in filas:
            ts = datetime.fromisoformat(f["ts"])
            if ts.tzinfo is None or f["interval"] != GRANO:
                raise ValueError(f"no es una barra de 5 min con su zona: {f['ts']!r} {f['interval']!r}")
            _apunta(salida[f["symbol"]], ts.astimezone(UTC), {c: _numero(f[c]) for c in CAMPOS})
    except ValueError as exc:
        raise Para(2, f"{fichero.name}: {exc}") from None
    return salida


def extrae(args: argparse.Namespace, *, pide=_pide) -> int:
    desde, hasta, hoy = args.desde, args.hasta, datetime.now(UTC).date()  # el fichero de un dia sale cuando se cierra
    vecinos = {t: lee_vecinos(t, f) for t, f in args.vecinos}
    series = [(t, s) for t in vecinos for s in rd.SIMBOLOS]
    lineas: list[str] = []
    paradas: dict[str, list[str]] = defaultdict(list)
    huecos: Counter = Counter()
    for tabla, symbol in series:
        guardadas = {ts: v for ts, v in vecinos[tabla].get(symbol, {}).items() if desde - VECINDAD <= ts < hasta + VECINDAD}
        faltan = [ts for i in range((hasta - desde) // CINCO) if (ts := desde + i * CINCO) not in guardadas]
        dias = sorted({t.date() for ts in (*guardadas, *faltan) for t in (ts, ts + CINCO) if t.date() < hoy})
        if args.baja and (n := baja(args.publico, [(tabla, symbol)], dias, pide)):
            print(f"{tabla} {symbol}: {n} ficheros bajados a {args.publico}")
        fotos = {ts: f for dia in dias for ts, f in fotos_de(args.publico, tabla, symbol, dia).items()}
        fuera = {ts: v for ts, v in guardadas.items() if not desde <= ts < hasta and ts + CINCO in fotos}
        contraste = contrasta(fuera, fotos)
        for (campo, paso), (mediana, p99, n) in sorted(contraste.items(), key=lambda x: x[1][0])[:3]:
            print(f"{tabla} {symbol}: {campo} con la foto de {paso * 5:+d} min: mediana={mediana:.4f} % p99={p99:.4f} % n={n}")
        if motivo := _motivo_de_parar(contraste, (sum(ts < desde for ts in fuera), sum(ts >= hasta for ts in fuera))):
            paradas[tabla].append(f"{symbol}: {motivo}")
        hechas = {ts: b for ts in faltan if (b := barra(fotos, ts)) is not None}
        huecos[tabla, "sin foto"] += len(faltan) - len(hechas)
        print(f"{tabla} {symbol}: faltan {len(faltan)} barras en el tramo; {len(hechas)} con sus dos fotos")
        for ts, b in hechas.items():
            origen = ",".join(dict.fromkeys((*fotos[ts].origen, *fotos[ts + CINCO].origen)))
            lineas.append("\t".join((tabla, clave_de(symbol, ts), *map(repr, b),
                                     f"{TABLAS[tabla][2]} {FUTURES_PAIR_MAP[symbol]}", origen)))
    for tabla, motivos in paradas.items():
        lineas = [x for x in lineas if not x.startswith(tabla + "\t")]
        print(f"PARA {tabla}: no sale ninguna fila suya. {'; '.join(motivos)}")
    if n := sum(huecos.values()):
        print(f"{n} barras se quedan sin dato: falta alguna de sus fotos")
    if not lineas:
        print("ninguna fila que reponer: no se escribe el fichero")
        return 3 if paradas else 0
    contenido = "\n".join(["\t".join(CABECERA), *lineas]) + "\n"
    barras_de(contenido, args.salida.name)  # lo que no leeria repone no se escribe
    with args.salida.open("x", encoding="utf-8", newline="") as f:
        f.write(contenido)
    print(f"{args.salida}: {len(lineas)} filas; sha256={hashlib.sha256(contenido.encode()).hexdigest()}")
    return 3 if paradas else 0


# ----------------------------------------------------------------- el fichero


def _barra(n: int, linea: str) -> Barra:
    campos = linea.split("\t")
    if len(campos) != len(CABECERA):
        raise ValueError(f"{len(campos)} campos en vez de {len(CABECERA)}")
    tabla, clave, *numeros, fuente, origen = campos
    if tabla not in TABLAS:
        raise ValueError(f"tabla fuera de la lista: {tabla!r}")
    symbol, ts = de_clave(clave)
    o, h, l_, c = valores = tuple(_numero(rd.valor(k, x)) for k, x in zip(CAMPOS, numeros, strict=True))
    if (h, l_) != (max(o, c), min(o, c)):
        raise ValueError("el maximo y el minimo no se conocen: solo valen el mayor y el menor de apertura y cierre")
    if not fuente.strip() or not fuente.isprintable():
        raise ValueError("fuente vacia o con caracteres de control")
    if not ORIGEN.fullmatch(origen):
        raise ValueError(f"sha256 del origen invalido: {origen[:80]!r}")
    return Barra(n, tabla, symbol, ts, valores, fuente, origen)


def barras_de(contenido: str, nombre: str) -> list[Barra]:
    """Todas las lineas o ninguna. El orden da igual; una clave repetida, no."""
    lineas = contenido.split("\n")
    if lineas.pop() != "":
        raise Para(2, f"{nombre}: la ultima linea esta cortada (no acaba en salto de linea)")
    if not lineas or tuple(lineas[0].split("\t")) != CABECERA:
        raise Para(2, f"{nombre}:1: la cabecera no es {' '.join(CABECERA)}")
    barras: list[Barra] = []
    vistas: dict[tuple[str, str], int] = {}
    for n, linea in enumerate(lineas[1:], 2):
        try:
            b = _barra(n, linea)
        except ValueError as exc:
            raise Para(2, f"{nombre}:{n}: {exc}") from None
        if (antes := vistas.setdefault((b.tabla, b.clave), n)) != n:
            raise Para(2, f"{nombre}:{n}: {b.tabla} {b.clave} ya esta en la linea {antes}")
        barras.append(b)
    if not barras:
        raise Para(2, f"{nombre}: ninguna fila")
    return sorted(barras, key=lambda b: (b.tabla, b.symbol, b.ts))


def lee(fichero: Path, sha256: str) -> list[Barra]:
    if not rd.SHA256.fullmatch(sha256):
        raise Para(2, f"--sha256 no es una huella: {sha256[:80]!r}")
    crudo = rd._crudo(fichero)
    if (suya := hashlib.sha256(crudo).hexdigest()) != sha256:
        raise Para(2, f"{fichero}: el sha256 es {suya} y se pidio {sha256}")
    try:
        return barras_de(crudo.decode("utf-8"), fichero.name)
    except UnicodeDecodeError as exc:
        raise Para(2, f"{fichero}: no es UTF-8 ({exc.reason} en el byte {exc.start})") from None


# ----------------------------------------------------------------- la base

Buckets = dict[Serie, set[datetime]]


def _por_serie(claves: Iterable[tuple[str, str, datetime]]) -> Buckets:
    salida: Buckets = defaultdict(set)
    for tabla, symbol, ts in claves:
        salida[tabla, symbol].add(ts)
    return salida


async def _guardadas(conn: asyncpg.Connection, tabla: str, symbol: str, desde: datetime, hasta: datetime) -> dict[datetime, tuple]:
    consulta = ("SELECT ts, oi_open, oi_high, oi_low, oi_close FROM open_interest WHERE symbol=$1 AND interval='5min' "
                "AND ts >= $2 AND ts < $3")
    if tabla == "oi_bybit":
        consulta = ("SELECT ts, oi_open, oi_high, oi_low, oi_close FROM oi_bybit WHERE symbol=$1 AND interval='5min' "
                    "AND ts >= $2 AND ts < $3")
    return {f["ts"]: tuple(f[c] for c in CAMPOS) for f in await conn.fetch(consulta, symbol, desde, hasta)}


async def _tiene(conn: asyncpg.Connection, buckets: Buckets) -> dict[Serie, dict[datetime, tuple]]:
    """De esos buckets, los que estan en su tabla, con lo que valen."""
    return {(t, s): {ts: v for ts, v in (await _guardadas(conn, t, s, min(ts_), max(ts_) + CINCO)).items() if ts in ts_}
            for (t, s), ts_ in buckets.items()}


def _escritor(tabla: str):
    from app.datos import oi_bybit, open_interest

    return {"open_interest": open_interest, "oi_bybit": oi_bybit}[tabla]


def _clave_dia(tabla: str, symbol: str, dia: date) -> str:
    return f"{symbol}/{TABLAS[tabla][1]}/{dia}"


def _dias(buckets: Buckets) -> dict[str, tuple[str, str, datetime, datetime]]:
    """clave de open_interest_daily -> (tabla, symbol, inicio, fin) de los dias UTC de esos buckets."""
    salida = {}
    for (tabla, symbol), ts_ in buckets.items():
        for dia in sorted({ts.astimezone(UTC).date() for ts in ts_}):
            inicio = datetime(dia.year, dia.month, dia.day, tzinfo=UTC)
            salida[_clave_dia(tabla, symbol, dia)] = (tabla, symbol, inicio, inicio + timedelta(days=1))
    return salida


def _sesiones(buckets: Buckets) -> dict[str, tuple[str, str, datetime, datetime]]:
    """Lo mismo con las sesiones de daily_session_agg, que solo leen open_interest."""
    from app.daily_agg import session_bounds

    salida = {}
    for (tabla, symbol), ts_ in buckets.items():
        if tabla != "open_interest":
            continue
        for ts in sorted(ts_):
            for sesion in (ts.date(), ts.date() + timedelta(days=1)):
                inicio, fin = session_bounds(sesion)
                if inicio <= ts < fin:
                    salida[f"{symbol}/{sesion}"] = (tabla, symbol, inicio, fin)
    return salida


async def _resumenes(conn: asyncpg.Connection, dias: Iterable[str], sesiones: Iterable[str], *, bloquea: bool,
                     ) -> dict[str, dict[str, dict[str, Any]]]:
    """tabla de resumen -> clave -> fila. Al escribir la bloquea sin esperar, como repara_diario.py."""
    final = "ORDER BY 1 FOR UPDATE NOWAIT" if bloquea else "ORDER BY 1"
    return {
        "open_interest_daily": {f["clave"]: dict(f) for f in await conn.fetch(
            f"SELECT {rd.CLAVE_SQL['open_interest_daily']} AS clave, oi_open, oi_high, oi_low, oi_close, samples, "
            "expected_samples FROM open_interest_daily "
            f"WHERE {rd.CLAVE_SQL['open_interest_daily']} = ANY($1::text[]) {final}", sorted(dias))},
        "daily_session_agg": {f["clave"]: dict(f) for f in await conn.fetch(
            f"SELECT {rd.CLAVE_SQL['daily_session_agg']} AS clave, oi_open, oi_high, oi_low, oi_close, "
            "COALESCE(oi_5m_samples, 0) AS oi_5m_samples, session_expected_5m_samples FROM daily_session_agg "
            f"WHERE {rd.CLAVE_SQL['daily_session_agg']} = ANY($1::text[]) {final}", sorted(sesiones))},
    }


async def _oi_de_sesion(conn: asyncpg.Connection, clave: str) -> dict[str, Any]:
    """El OI que da compute_session con lo que hay ahora en la tabla. La fila se queda como estaba: la funcion tambien
    escribe las demas cifras de la sesion, y esas no son de esta herramienta."""
    from app import daily_agg as d

    symbol, dia = clave.split("/")
    prueba = conn.transaction()
    await prueba.start()
    try:
        await rd._pon(conn, [Cambio(0, "daily_session_agg", clave, c, None, 0 if c == "oi_5m_samples" else None, "")
                             for c in RESUMEN_SESION], "nuevo")
        await d.compute_session(conn, symbol, d.WS_SYMBOL_MAP[symbol], date.fromisoformat(dia))
        return (await _resumenes(conn, (), (clave,), bloquea=False))["daily_session_agg"][clave]
    finally:
        await prueba.rollback()


def _cambios(tabla: str, clave: str, viejo: dict | None, nuevo: dict, columnas: tuple[str, ...], fuente: str) -> list[Any]:
    return [Cambio(0, tabla, clave, c, viejo[c] if viejo else None, nuevo[c], fuente)
            for c in columnas if nuevo[c] is not None and (viejo is None or viejo[c] != nuevo[c])]


async def _huecos(conn: asyncpg.Connection, tabla: str, symbol: str, ts_: set[datetime], *, estados: tuple[str, ...],
                  bloquea: bool) -> list[tuple[asyncpg.Record, set[datetime]]]:
    """(fila de data_gap, sus buckets) de los huecos de cadencia que pisan esos buckets."""
    filas = await conn.fetch(
        "SELECT d.id, d.start_ts, d.end_ts, d.expected_cadence, d.recovery_metadata->>'method' AS metodo, "
        "row_to_json(d)::text AS entera FROM data_gap d WHERE d.feed=$1 AND d.exchange=$2 AND d.market=$3 AND d.symbol=$4 "
        "AND d.granularity=$5 AND d.feed_class='cadence' AND d.evidence_type='missing_interval' "
        "AND d.start_ts < $7 AND d.end_ts > $6 AND d.status = ANY($8::text[]) ORDER BY d.id" + (" FOR UPDATE" if bloquea else ""),
        FEED, TABLAS[tabla][0], MERCADO, symbol, GRANO, min(ts_), max(ts_) + CINCO, list(estados))
    salida = []
    for f in filas:
        suyos = {f["start_ts"] + i * f["expected_cadence"]
                 for i in range(math.ceil((f["end_ts"] - f["start_ts"]) / f["expected_cadence"]))}
        if suyos & ts_:
            salida.append((f, suyos))
    return salida


async def _huecos_enteros(conn: asyncpg.Connection, nuevas: Buckets, *, bloquea: bool) -> list[tuple[Serie, Any, set[datetime]]]:
    """Los huecos sin cerrar, o cerrados sin dato (tambien por provider_horizon_exhausted), a los que ya no les falta nada."""
    salida = []
    for (tabla, symbol), ts_ in nuevas.items():
        for fila, suyos in await _huecos(conn, tabla, symbol, ts_, estados=("unresolved", "unrecoverable"), bloquea=bloquea):
            if suyos <= ts_ | (await _guardadas(conn, tabla, symbol, min(suyos), max(suyos) + CINCO)).keys():
                salida.append(((tabla, symbol), fila, suyos & ts_))
    return salida


async def _candado(conn: asyncpg.Connection) -> None:
    """El de toda reparacion, y el del relleno con nuestra captura: nadie mira que falta mientras se inserta."""
    from app.data_gaps import SERIES_CAPTURA, _candado_captura

    await rd._cerrojo(conn)
    await _candado_captura(conn, SERIES_CAPTURA["open_interest"])


def _cuenta(verbo: str, nuevas: Buckets, otras: Buckets, dicho: str) -> None:
    for tabla, symbol in sorted(nuevas.keys() | otras.keys()):
        print(f"{tabla} {symbol}\t{verbo}={len(nuevas.get((tabla, symbol), ()))}\t{dicho}={len(otras.get((tabla, symbol), ()))}")


async def repone(conn: asyncpg.Connection, barras: list[Barra], sha256: str, *, escribe: bool) -> int:
    """Una transaccion; Para la deshace entera."""
    from app import daily_agg as d
    from app.datos import data_gap

    print(f"fichero sha256={sha256} filas={len(barras)} "
          f"{'ESCRIBE' if escribe else 'solo muestra (sin --escribe no se escribe nada)'}")
    lote, cambios = None, []
    async with rd._transaccion(conn, escribe=escribe, pregunta="la misma orden sin --escribe: «repondria: 0 filas» es que se "
                               "escribio entero; cualquier otro numero, que no se escribio nada"):
        if escribe:
            await _candado(conn)
        hoy = (await conn.fetchval("SELECT now()")).astimezone(UTC).date()
        if abiertas := [b for b in barras if b.ts.date() >= hoy]:
            raise Para(2, f"linea {abiertas[0].linea}: {abiertas[0].clave} es de un dia UTC sin cerrar")
        estan = await _tiene(conn, _por_serie((b.tabla, b.symbol, b.ts) for b in barras))
        nuevas = [b for b in barras if b.ts not in estan[b.tabla, b.symbol]]
        # el dia y la sesion se miran ANTES de insertar: con todas sus muestras, el job los cambiaria en su pasada siguiente
        faltan = _por_serie((b.tabla, b.symbol, b.ts) for b in nuevas)
        dias, sesiones = _dias(faltan), _sesiones(faltan)
        antes = await _resumenes(conn, dias, sesiones, bloquea=escribe)
        enteros = [f"{t} {k}" for t, m, e in (("open_interest_daily", "samples", "expected_samples"),
                                              ("daily_session_agg", "oi_5m_samples", "session_expected_5m_samples"))
                   for k, f in antes[t].items() if f[e] is not None and f[m] >= f[e]]
        if enteros:
            for caso in enteros[:rd.MAX_CASOS]:
                print(f"{caso}: su resumen ya tiene todas sus muestras")
            raise Para(3, f"{len(enteros)} resumenes se midieron enteros y estas filas los cambiarian: no se escribe ninguna")
        if escribe and nuevas:
            puestas = set()
            for tabla in TABLAS:
                suyas = [b for b in nuevas if b.tabla == tabla]
                puestas |= {(tabla, f["symbol"], f["ts"]) for f in await _escritor(tabla).repone(
                    conn, [(b.ts, b.symbol, *b.valores) for b in suyas])}
            nuevas = [b for b in nuevas if (b.tabla, b.symbol, b.ts) in puestas]  # la que entro entretanto ya estaba
        buckets = _por_serie((b.tabla, b.symbol, b.ts) for b in nuevas)
        dias, sesiones = _dias(buckets), _sesiones(buckets)
        cerrados = await _huecos_enteros(conn, buckets, bloquea=escribe)
        for b in nuevas:
            fuente = f"{b.fuente}; origen sha256={b.origen}"
            cambios += [Cambio(b.linea, b.tabla, b.clave, c, None, v, fuente if c == "oi_close" else f"{APROXIMADO}: {b.fuente}")
                        for c, v in zip(CAMPOS, b.valores, strict=True)]
        if escribe and nuevas:
            await d.rollup_open_interest_daily(conn)
            hechos = await _resumenes(conn, dias, (), bloquea=False)
            for clave in dias:
                cambios += _cambios("open_interest_daily", clave, antes["open_interest_daily"].get(clave),
                                    hechos["open_interest_daily"][clave], RESUMEN_DIA, "rollup_open_interest_daily")
            for clave, viejo in antes["daily_session_agg"].items():
                if clave in sesiones:
                    suyos = _cambios("daily_session_agg", clave, viejo, await _oi_de_sesion(conn, clave), RESUMEN_SESION,
                                     "compute_session")
                    await rd._pon(conn, suyos, "nuevo")
                    cambios += suyos
            lote = await rd._apunta_lote(conn, sha256, cambios)
            for (tabla, _), hueco, suyos in cerrados:
                await data_gap.marca_recuperado(conn, hueco["id"], f"historico.publico@{TABLAS[tabla][0]}", json.dumps({
                    "method": METODO, "source": TABLAS[tabla][2], "lote": lote, "file_sha256": sha256, "buckets": len(suyos),
                    "approximate": ["oi_open", "oi_high", "oi_low"], "previous": json.loads(hueco["entera"])}))
    _cuenta("repuestas" if escribe else "repondria", buckets,
            _por_serie((b.tabla, b.symbol, b.ts) for b in barras if b.ts not in buckets.get((b.tabla, b.symbol), ())), "ya_estaban")
    print(f"resumenes: {len(dias)} filas de open_interest_daily y {sum(k in sesiones for k in antes['daily_session_agg'])} de "
          f"daily_session_agg; huecos de data_gap que {'se cerraron' if escribe else 'se cerrarian'}: {len(cerrados)}")
    print(f"{'repuestas' if escribe else 'repondria'}: {len(nuevas)} filas"
          + (f"; lote={lote} (se deshace con --deshace {lote})" if lote else ""))
    return 0


async def _deshaz_resumenes(conn: asyncpg.Connection, quitadas: Buckets, guardado: dict[tuple[str, str], dict[str, Any]]) -> None:
    """Las filas de esos dias y sesiones, rehechas con lo que queda en la tabla. Si queda MENOS de lo que tenia el resumen
    antes del lote (la purga se llevo parte), vuelve el valor guardado, que no se podria medir otra vez."""
    from app import daily_agg as d

    dias, sesiones = _dias(quitadas), _sesiones(quitadas)
    ahora = await _resumenes(conn, dias, sesiones, bloquea=True)

    async def quedan(tramo: tuple[str, str, datetime, datetime]) -> int:
        return len(await _guardadas(conn, *tramo))

    def vuelta(tabla: str, clave: str) -> list[Any]:
        return [Cambio(0, tabla, clave, c, v, None, "") for c, v in guardado.get((tabla, clave), {}).items()]

    rehacer = []
    for clave, tramo in dias.items():
        viejas = guardado.get(("open_interest_daily", clave), {}).get("samples")
        if viejas is not None and await quedan(tramo) < viejas:
            await rd._pon(conn, vuelta("open_interest_daily", clave), "viejo")
        else:
            rehacer.append(clave)
    await d.rehace_open_interest_daily(conn, rehacer)
    for clave, tramo in sesiones.items():
        fila, n = ahora["daily_session_agg"].get(clave), await quedan(tramo)
        viejas = guardado.get(("daily_session_agg", clave), {}).get("oi_5m_samples")
        if fila is None or fila["oi_5m_samples"] <= n:
            continue
        if viejas is not None and n < viejas:
            await rd._pon(conn, vuelta("daily_session_agg", clave), "viejo")
        else:
            hecha = await _oi_de_sesion(conn, clave)
            await rd._pon(conn, [Cambio(0, "daily_session_agg", clave, c, None, hecha[c], "") for c in RESUMEN_SESION], "nuevo")


async def _reabre_huecos(conn: asyncpg.Connection, quitadas: Buckets) -> int:
    """Todo hueco recuperado al que le vuelve a faltar algo: el que cerro esta herramienta vuelve a como estaba; el que cerro
    otro contando estas filas, a «sin resolver»."""
    from app.datos import data_gap

    n = 0
    for (tabla, symbol), ts_ in quitadas.items():
        for fila, suyos in await _huecos(conn, tabla, symbol, ts_, estados=("recovered",), bloquea=True):
            if suyos <= (await _guardadas(conn, tabla, symbol, min(suyos), max(suyos) + CINCO)).keys():
                continue
            n += 1
            if fila["metodo"] == METODO:
                previa = json.loads(fila["entera"])["recovery_metadata"]["previous"]
                await data_gap.reabre_repuesto(conn, json.dumps(previa), json.dumps(previa["recovery_metadata"]))
            else:
                await data_gap.reabre(conn, fila["id"])
    return n


async def deshace(conn: asyncpg.Connection, lote: int, *, escribe: bool) -> int:
    print(f"deshace lote={lote} {'ESCRIBE' if escribe else 'solo muestra (sin --escribe no se escribe nada)'}")
    async with rd._transaccion(conn, escribe=escribe, pregunta=f"--deshace {lote} sin --escribe: «quitaria: 0 filas» es que se "
                               "deshizo; cualquier otro numero, que no"):
        if escribe:
            await _candado(conn)
        guardadas = await conn.fetch("SELECT * FROM reparacion_diaria WHERE lote = $1 ORDER BY tabla, clave, columna", lote)
        if not guardadas:
            raise Para(2, f"no hay ningun lote {lote}")
        if not any(g["tabla"] in TABLAS for g in guardadas):
            raise Para(2, f"el lote {lote} no es de repone_oi.py: es de repara_diario.py")
        vivas = [g for g in guardadas if g["deshecha_en"] is None]
        encima = await conn.fetch(
            "SELECT DISTINCT p.lote FROM reparacion_diaria p JOIN reparacion_diaria r USING (tabla, clave) WHERE r.lote = $1 "
            "AND r.deshecha_en IS NULL AND p.lote > r.lote AND p.deshecha_en IS NULL ORDER BY 1 DESC", lote)
        if encima:
            raise Para(3, "antes hay que deshacer, en este orden: " + ", ".join(f"lote {p['lote']}" for p in encima)
                          + " (cambian los mismos dias o las mismas filas)")
        puestas: dict[tuple[str, str, datetime], dict[str, float]] = defaultdict(dict)
        resumenes: dict[tuple[str, str], dict[str, Any]] = defaultdict(dict)
        for g in vivas:
            if g["tabla"] in TABLAS:
                puestas[g["tabla"], *de_clave(g["clave"])][g["columna"]] = rd.valor(g["columna"], g["valor_nuevo"])
            else:
                resumenes[g["tabla"], g["clave"]][g["columna"]] = (
                    None if g["valor_viejo"] is None else rd.valor(g["columna"], g["valor_viejo"]))
        hay = await _tiene(conn, _por_serie(puestas))
        vuelven, cambiadas, ya_no = [], [], []
        for (tabla, symbol, ts), valores in puestas.items():
            fila = hay[tabla, symbol].get(ts)
            (ya_no if fila is None else vuelven if fila == tuple(valores[c] for c in CAMPOS) else cambiadas).append((tabla, symbol, ts))
        if escribe and (vuelven or ya_no):
            for tabla in TABLAS:
                suyas = [(ts, s, *(puestas[tabla, s, ts][c] for c in CAMPOS)) for t, s, ts in vuelven if t == tabla]
                if len(await _escritor(tabla).quita(conn, suyas)) != len(suyas):
                    raise Para(1, f"{tabla}: alguna fila cambio mientras se deshacia; repite")
            quitadas = _por_serie(vuelven + ya_no)
            await _deshaz_resumenes(conn, quitadas, resumenes)
            reabiertos = await _reabre_huecos(conn, quitadas)
            quietas = _por_serie(cambiadas)
            siguen = {*((t, clave_de(s, ts)) for t, s, ts in cambiadas), *(("open_interest_daily", k) for k in _dias(quietas)),
                      *(("daily_session_agg", k) for k in _sesiones(quietas))}
            await rd._marca_deshechas(conn, lote, [(g["tabla"], g["clave"], g["columna"]) for g in vivas
                                                   if (g["tabla"], g["clave"]) not in siguen])
    _cuenta("quitadas" if escribe else "quitaria", _por_serie(vuelven), _por_serie(cambiadas), "cambiadas_despues")
    for tabla, symbol, ts in cambiadas[:rd.MAX_CASOS]:
        print(f"no se quita {tabla} {clave_de(symbol, ts)}: ya no vale lo que puso el lote")
    print(f"{'quitadas' if escribe else 'quitaria'}: {len(vuelven)} filas; ya_no_estaban={len(ya_no)} "
          f"no_se_quitan={len(cambiadas)}" + (f"; huecos de data_gap reabiertos: {reabiertos}" if escribe and (vuelven or ya_no) else ""))
    return 3 if cambiadas else 0


# ----------------------------------------------------------------- la linea de ordenes


def _bucket(texto: str) -> datetime:
    try:
        return de_clave(f"{rd.SIMBOLOS[0]}/{texto if texto.count(':') == 2 else texto.replace('Z', ':00Z')}")[1]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{exc} (AAAA-MM-DDTHH:MMZ)") from None


def argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ordenes = p.add_subparsers(dest="orden", required=True)
    e = ordenes.add_parser("extrae", allow_abbrev=False, help="monta el fichero con lo publico; no toca ninguna base")
    e.add_argument("--desde", required=True, type=_bucket, help="primer bucket que falta, AAAA-MM-DDTHH:MMZ")
    e.add_argument("--hasta", required=True, type=_bucket, help="el bucket siguiente al ultimo que falta (no entra)")
    e.add_argument("--publico", required=True, type=Path, metavar="CARPETA", help="donde estan los ficheros de las bolsas")
    e.add_argument("--baja", action="store_true", help="bajar a CARPETA los que falten")
    e.add_argument("--vecinos", required=True, action="append", type=rd._par(tuple(TABLAS)), metavar="TABLA=CSV",
                   help="lo guardado de 48 h antes a 48 h despues; las bolsas que no se nombran no se miran")
    e.add_argument("--salida", required=True, type=Path)
    r = ordenes.add_parser("repone", allow_abbrev=False, help="mira y, con --escribe, inserta lo que falta; o deshace un lote")
    r.add_argument("fichero", nargs="?", type=Path)
    r.add_argument("--sha256", help="huella del fichero")
    r.add_argument("--deshace", type=rd._lote, metavar="LOTE")
    r.add_argument("--escribe", action="store_true", help="escribir; sin el, solo muestra")
    r.add_argument("--dsn", default=None, help="por omision, la base de la configuracion (PG_*)")
    args = p.parse_args(argv)
    if args.orden == "extrae":
        if args.desde >= args.hasta:
            e.error("--hasta tiene que ser posterior a --desde")
        if len({t for t, _ in args.vecinos}) < len(args.vecinos):
            e.error("una tabla dos veces")
    elif (args.deshace is None) == (args.fichero is None):
        r.error("hace falta un fichero o --deshace LOTE, y no los dos")
    elif (args.fichero is None) != (args.sha256 is None):
        r.error("--sha256 va con el fichero, y solo con el")
    return args


async def corre(args: argparse.Namespace) -> int:
    dsn = args.dsn
    barras = lee(args.fichero, args.sha256) if args.fichero else []
    if dsn is None:
        from app.config import get_settings

        dsn = get_settings().pg_dsn
    conn = await asyncpg.connect(dsn, server_settings={
        "timezone": "UTC", "statement_timeout": "300s", "lock_timeout": "3s",
        "idle_in_transaction_session_timeout": "60s", "application_name": "repone_oi"})
    try:
        if args.deshace is not None:
            return await deshace(conn, args.deshace, escribe=args.escribe)
        return await repone(conn, barras, args.sha256, escribe=args.escribe)
    finally:
        with contextlib.suppress(TimeoutError, *rd.SIN_CONEXION):  # si ya no hay conexion, cerrarla no es otro error
            await conn.close(timeout=10)


def main(argv: list[str] | None = None) -> int:
    args = argumentos(argv)
    try:
        return extrae(args) if args.orden == "extrae" else asyncio.run(corre(args))
    except Para as exc:
        print(f"PARA: {exc}" if exc.rc == 4 else f"PARA sin escribir nada: {exc}")
        return exc.rc
    except (asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
        print("PARA sin escribir nada: otra transaccion tiene alguna de estas filas (la pasada de daily dura minutos); repite")
        return 1
    except rd.SIN_CONEXION as exc:
        print(f"PARA sin escribir nada: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

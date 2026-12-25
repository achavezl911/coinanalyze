"""L63-OI · repone barras de 5 min de open_interest (Binance) y oi_bybit que faltan, desde lo que publica cada bolsa.

    repone_oi.py extrae --desde T --hasta T --publico CARPETA [--baja] --vecinos TABLA=CSV ... --salida FICHERO
    repone_oi.py repone FICHERO --sha256 H [--escribe] [--dsn DSN]
    repone_oi.py repone --deshace LOTE [--escribe] [--dsn DSN]
    repone_oi.py extrae-historia [--desde DIA] --hasta DIA --publico CARPETA [--baja] --propias CARPETA --sesiones CSV --salida CARPETA
    repone_oi.py repone-historia FICHERO --sha256 H [--lotes N] [--escribe] [--dsn DSN]
    repone_oi.py repone-historia --deshace LOTE [--escribe] [--dsn DSN]

LA BARRA (medida contra 2.015 barras por moneda y bolsa, del 2026-12-07 al 12-14). El proveedor guarda dolares, y lo publico
es una foto cada 5 min: contratos y precio. Su oi_close del bucket T es la foto de T+5, y su oi_open son los contratos de la
foto de T por el precio de la de T+5 (toda la barra lleva UN precio: app/data_gaps.py, «LA FORMULA DEL PROVEEDOR»). El maximo
y el minimo de dentro no los publica nadie, y las dos tablas no admiten NULL (sql/schema.sql): se ponen el mayor y el menor
de apertura y cierre. Por eso apertura, maximo y minimo van marcados «aproximado».

EL INSTANTE de una lectura de Binance no siempre es el de su etiqueta: del 2026-07-21 (BTC, 07-22) al 11-15 la que dice T es de
T+5 min. No hay tabla de fechas: cada dia y moneda se decide con su precio implicito (dolares entre contratos) contra la vela
de 1 min de la misma bolsa, en T y en T+5 (`desfase_de`). Sin un ganador claro el dia no sale, y se dice por que.

EXTRAE no toca ninguna base. Las filas guardadas de 48 h antes y 48 h despues (--vecinos, un COPY) dicen que buckets faltan y
juzgan la fuente: si el campo que mejor casa no es oi_close con la foto de T+5, o su p99 pasa del 0,5 % en una moneda, esa
bolsa no sale. Binance va contra su CHECKSUM; Bybit no publica huella y se apunta la de lo que contesto.

REPONE solo INSERTA lo que falta: lo que ya esta ni se cambia ni es un error, se cuenta. En la misma transaccion rehace los
resumenes de esos dias (open_interest_daily y el OI de daily_session_agg) con las funciones del job diario, cierra los huecos
de data_gap que quedan enteros y lo apunta todo en reparacion_diaria. Sin --escribe solo mira. Un resumen que ya se midio con
todas sus muestras no se cambia: si un dia lo tiene, no se escribe nada.

--deshace LOTE borra las filas que siguen valiendo lo que puso el lote, rehace los resumenes con lo que queda y devuelve los
huecos a como estaban. Las que otro cambio despues se quedan, y dice cuales.

LA HISTORIA (L77) es lo mismo por dias UTC enteros y muchos: lo de antes de que empezara la tabla. Va del dia mas nuevo al mas
viejo, en lotes de DIAS_LOTE dias, cada uno con su transaccion, su tope de tiempo y su numero para deshacerlo. Se corta y se
sigue con la misma orden. Donde estan las barras que medimos (--propias: el espejo y el archivo horario) van esas, valor por
valor; lo publico, solo donde no las hay. Un resumen ya medido no se cambia: si el que sale de las barras no es identico al
guardado, ese dia no se escribe y se dice. Con eso la pasada horaria lo rehace igual, y no hace falta ninguna marca. Solo se
completa el que se quedo a medias: el de las barras que siguen vivas, o el de las ultimas del dia cuando la poda ya se las
llevo. El dia sin resumen sale de las barras nuevas, con las funciones del job. No pasa de lo que borraria la poda, menos
MARGEN_PODA dias. La fuente se juzga trimestre a trimestre contra los cierres diarios que produccion ya tenia, cada uno en su
instante: hasta la sesion del 2026-06-28 son del dia UTC, y despues, de la sesion de Nueva York. Y barra a barra contra las
que medimos. Bybit no tiene cierres guardados antes de julio: vale si su formula da nuestras barras y su cociente con Binance
no da ningun salto; el trimestre del salto y los anteriores no salen.

rc: 0 bien · 1 base ocupada o error, sin escribir nada · 2 fichero o argumentos malos · 3 algo no es lo esperado ·
4 la conexion se perdio AL CONFIRMAR: no se sabe si escribio (el mensaje dice que orden lo contesta).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import csv
import functools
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
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import asyncpg

AQUI = Path(__file__).resolve()
for _p in (str(AQUI.parent), str(AQUI.parents[2])):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import prepara_reparacion as pr  # noqa: E402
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
# --- la historia (L77)
BUCKETS_DIA = 288
CABECERA_DIA = ("tabla", "dia", "barras", "fuente", "sha256_origen")
DE_FUENTE = {fuente: tabla for tabla, (_, fuente, _) in TABLAS.items()}
AVERIA = timedelta(hours=2)  # a cada lado de una lectura a cero; el 2026-10-15 las parciales llegan a 1 h 40 min de la primera
REFERENCIAS_MINIMAS = 5  # cierres guardados por trimestre: de una semana, pueden faltar dos
MEZCLA = 0.7  # la dispersion en su instante, contra la de los dos de al lado: con 7 cierres acepta 99,7 de cada 100 y no se cuela ninguno
# Las filas de daily_session_agg hasta esta son del dia UTC, y no de la sesion de 09:30 a 09:30 de Nueva York: precio y OI. Las
# siguientes las escribio compute_session, que siempre ha usado session_bounds y solo mira DAILY_LOOKBACK_DAYS (60 como mucho).
ULTIMA_SESION_UTC = date(2026, 6, 28)
# Una de esas con version la rehizo scripts/sesiones_repone.py: es de 09:30 a 09:30 y su OI sale de los ficheros publicos. No es de aqui.
NO_REHECHA_SQL = "NOT (session_date <= DATE '2026-06-28' AND session_coverage_version IS NOT NULL)"
SESION_LLENA = "compute_session, o las barras del dia UTC hasta la del 2026-06-28"
DIAS_LOTE = 3
TOPE_LOTE_S = 2.5  # menos que el lock_timeout de los colectores (3 s, app/db.py): ninguno llega a caer esperando a un lote
PAUSA_S = 0.5  # entre lotes
PODA_DIAS = 365  # HARD_DATA_RETENTION_DAYS de produccion (harness/checks/K104-tablas.tsv); extrae-historia corre fuera y no la puede leer
MARGEN_PODA = 14  # dias entre lo mas viejo que se pone y lo que la poda borraria hoy
DIAS_VIVOS = 60  # mas reciente que esto lo escriben la ingesta, nuestra captura y el job diario (DAILY_LOOKBACK_DAYS, tope 60)
PAUSA_BYBIT_S = 2.0  # entre llamadas: a tres cada dos segundos contesto con su limite tras 1.137 (2026-12-22)
TOPE_FICHERO = 4 * 1024 * 1024 - 200  # TOPE_DIARIO de deploy/140/coin-op, menos la cabecera
GANA = 0.5  # el desfase que gana deja como mucho la mitad del error del otro; en 1.596 dias de una moneda (2025-07 a 2026-12) el peor es 0,26
CONTRARIA = 1.5  # y en ninguna hora gana el otro por esto: la peor de 25.848 horas da 1,27
ESCALON = math.log(1.25)  # Bybit entre Binance, de un dia a otro: el mayor de 2026 es del 17 % (SOL); una cuenta en otra unidad seria del 100 %
LECTURAS_MINIMAS = 144  # medio dia
CLAVE_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d[05]:00Z")
NADIE = "0" * 64  # el origen de un dia que no se escribe
ORIGEN = re.compile(r"[0-9a-f]{64}(,[0-9a-f]{64})*")
VISION = "https://data.binance.vision/data/futures/um/daily/metrics/{par}/{fichero}"
VISION_VELAS = "https://data.binance.vision/data/futures/um/daily/klines/{par}/1m/{fichero}"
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
        return {n: de.format(par=par, fichero=n) for de, zip_ in ((VISION, f"{par}-metrics-{dia}.zip"), (VISION_VELAS, f"{par}-1m-{dia}.zip"))
                for n in (zip_ + ".CHECKSUM", zip_)}
    inicio = int(datetime(dia.year, dia.month, dia.day, tzinfo=UTC).timestamp()) * 1000
    medio = 43_200_000  # la respuesta trae 200 fotos como mucho: dos mitades de 144
    pedidos = {f"bybit-oi-{par}-{dia}-{i + 1}.json": ("open-interest", {
        "category": "linear", "symbol": par, "intervalTime": "5min", "startTime": inicio + i * medio,
        "endTime": inicio + (i + 1) * medio - 1, "limit": 200}) for i in range(2)}
    pedidos[f"bybit-vela5-{par}-{dia}.json"] = ("kline", {
        "category": "linear", "symbol": par, "interval": 5, "start": inicio, "end": inicio + 2 * medio - 1, "limit": 1000})
    return {n: f"{BYBIT}{que}?{urllib.parse.urlencode(q)}" for n, (que, q) in pedidos.items()}


def _lista_bybit(crudo: bytes, par: str, nombre: str) -> list[Any]:
    """Las lecturas de una pagina ENTERA de `ficheros` (L63O-N3). Con retCode 0 puede venir media y nada en ella lo dice: se cuentan.
    Las 1.604 de interes abierto y las 800 de velas bajadas el 2026-12-22 y 23 traen todas las suyas: corta no es un hueco de la bolsa."""
    r = json.loads(crudo)
    if r["retCode"] != 0 or r["result"]["symbol"] != par or r["result"]["category"] != "linear":
        raise ValueError(f"no es la respuesta de {par} (retCode={r['retCode']} {r['retMsg']})")
    lista = r["result"]["list"]
    vienen = len({str(f["timestamp"] if isinstance(f, dict) else f[0]) for f in lista})
    if vienen < (son := 288 if "-vela5-" in nombre else 144):
        raise ValueError(f"trae {vienen} de sus {son} lecturas")
    return lista


def _ya_esta(fichero: Path, par: str) -> bool:
    """Si no hay que pedirlo: esta y, si es una pagina de Bybit, entera (una corrida de antes pudo dejar media)."""
    if not fichero.exists():
        return False
    try:
        return not fichero.name.endswith(".json") or bool(_lista_bybit(fichero.read_bytes(), par, fichero.name))
    except (ValueError, KeyError, TypeError):
        return False


def baja(carpeta: Path, series: Iterable[Serie], dias: Iterable[date], pide=_pide, espera=time.sleep) -> int:
    """Lo que falte, cada fichero con su nombre solo cuando esta entero. Bybit contesta a veces un error con un 200: se
    pide otra vez, y lo que no es una respuesta buena y entera no se guarda: a la quinta, Para."""
    n = 0
    for tabla, symbol in series:
        par = FUTURES_PAIR_MAP[symbol]
        for dia in dias:
            for nombre, url in ficheros(tabla, par, dia).items():
                if _ya_esta(carpeta / nombre, par):
                    continue
                for intento in range(5):
                    try:
                        crudo = pide(url)
                        if nombre.endswith(".json"):
                            _lista_bybit(crudo, par, nombre)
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


def _del_zip(crudos: dict[str, bytes], nombre: str) -> str:
    """El unico fichero de un zip de Binance, si es el de su CHECKSUM."""
    if crudos[nombre + ".CHECKSUM"].decode("ascii").split() != [hashlib.sha256(crudos[nombre]).hexdigest(), nombre]:
        raise ValueError("su sha256 no es el del CHECKSUM")
    with zipfile.ZipFile(io.BytesIO(crudos[nombre])) as z:
        dentro, = z.namelist()
        return z.read(dentro).decode("ascii")


def desfase_de(precios: dict[datetime, float], velas: dict[datetime, float]) -> timedelta | str:
    """Cuanto va la etiqueta de un dia por detras de su instante: 0 o 5 min. O por que no se puede decir.

    `precios`: etiqueta -> dolares entre contratos. `velas`: minuto -> apertura. Solo cuentan las etiquetas con las dos velas: las
    dos cuentas salen de las mismas lecturas. Gana el de menor mediana, y ninguna hora puede decir lo contrario: seria un
    cambio a mitad del dia."""
    ceros = timedelta(0)
    errores = {ts: tuple(abs(p / velas[ts + k] - 1) * 100 for k in (ceros, CINCO)) for ts, p in precios.items()
               if ts in velas and ts + CINCO in velas}
    if len(errores) < LECTURAS_MINIMAS:
        return f"solo {len(errores)} lecturas con sus velas de 1 min; hacen falta {LECTURAS_MINIMAS} para saber su instante"
    medianas = [statistics.median(e[i] for e in errores.values()) for i in (0, 1)]
    gana = int(medianas[1] < medianas[0])
    if medianas[gana] > GANA * medianas[1 - gana]:
        return f"su precio no dice de que instante es: {medianas[0]:.4f} % con +0 min y {medianas[1]:.4f} % con +5"
    horas: dict[datetime, list[tuple[float, float]]] = defaultdict(list)
    for ts, e in errores.items():
        horas[ts.replace(minute=0)].append(e)
    for hora, es in sorted(horas.items()):
        suya, otra = (statistics.median(e[i] for e in es) for i in (gana, 1 - gana))
        if len(es) >= 6 and suya > CONTRARIA * otra:
            return f"la etiqueta cambia de instante dentro del dia: +{gana * 5} min gana en el dia y +{5 - gana * 5} a las {hora:%H:%MZ}"
    return CINCO * gana


def fotos_de(carpeta: Path, tabla: str, symbol: str, dia: date) -> dict[datetime, Foto]:
    return dia_publico(carpeta, tabla, symbol, dia).fotos


@dataclass(frozen=True)
class DiaPublico:
    """Las 288 lecturas de un fichero, cada una en SU instante: con la etiqueta 5 min atrasada van de las 00:05 a las 24:00."""

    fotos: dict[datetime, Foto]
    malas: list[datetime]  # las que no traen cantidad
    desfase: timedelta | str  # o por que ese dia no vale


def dia_publico(carpeta: Path, tabla: str, symbol: str, dia: date) -> DiaPublico:
    """Lo publicado de un dia UTC (etiquetas de 00:00 a 23:55), en cualquier orden. Una etiqueta de fuera del dia o de la rejilla de
    5 min para el fichero entero."""
    par = FUTURES_PAIR_MAP[symbol]
    nombres = list(ficheros(tabla, par, dia))
    nombre = nombres[0]
    contratos: dict[datetime, float] = {}
    usd: dict[datetime, float] = {}
    malas: list[datetime] = []
    desfase: timedelta | str = timedelta(0)  # la de Bybit es la de su instante: su precio ES la vela que empieza en T
    try:
        crudos = {}
        for nombre in nombres:
            crudos[nombre] = (carpeta / nombre).read_bytes()
        if tabla == "open_interest":
            nombre = nombres[1]
            huellas: tuple[str, ...] = (hashlib.sha256(crudos[nombre]).hexdigest(),)
            for f in csv.DictReader(io.StringIO(_del_zip(crudos, nombre)), strict=True):
                if f["symbol"] != par:
                    raise ValueError(f"trae {f['symbol']!r}")
                ts = datetime.fromisoformat(f["create_time"]).replace(tzinfo=UTC)
                cantidad, valor = _cantidad(f["sum_open_interest"]), _cantidad(f["sum_open_interest_value"])
                if cantidad is not None and valor is not None:
                    _apunta(contratos, ts, cantidad)
                    _apunta(usd, ts, valor)
                else:
                    malas.append(ts)
            nombre = nombres[3]
            velas = {datetime.fromtimestamp(int(f[0]) / 1000, UTC): _numero(f[1])
                     for f in csv.reader(io.StringIO(_del_zip(crudos, nombre)), strict=True) if f[0] != "open_time"}
            desfase = desfase_de({ts: v / contratos[ts] for ts, v in usd.items()}, velas)
            nombre = nombres[1]
        else:
            huellas = tuple(hashlib.sha256(c).hexdigest() for c in crudos.values())
            for nombre in nombres[:2]:
                for f in _lista_bybit(crudos[nombre], par, nombre):
                    ts = datetime.fromtimestamp(int(f["timestamp"]) / 1000, UTC)
                    if (cantidad := _cantidad(f["openInterest"])) is not None:  # y no singleOpenInterest, que es la mitad
                        _apunta(contratos, ts, cantidad)
                    else:
                        malas.append(ts)
            nombre = nombres[2]
            precios: dict[datetime, float] = {}
            for f in _lista_bybit(crudos[nombre], par, nombre):  # el precio de la foto de T es la apertura de la vela que empieza en T
                _apunta(precios, datetime.fromtimestamp(int(f[0]) / 1000, UTC), _numero(f[1]))
            usd = {ts: q * precios[ts] for ts, q in contratos.items() if ts in precios}
        inicio = datetime(dia.year, dia.month, dia.day, tzinfo=UTC)
        if fuera := [ts for ts in contratos if not inicio <= ts < inicio + timedelta(days=1) or (ts - inicio) % CINCO]:
            raise ValueError(f"trae una foto de {fuera[0]:%Y-%m-%dT%H:%M:%SZ}")
    except (OSError, EOFError, ValueError, KeyError, TypeError, csv.Error, zipfile.BadZipFile) as exc:
        raise Para(2, f"{nombre}: no vale ({type(exc).__name__}: {exc})") from None
    if isinstance(desfase, str):
        return DiaPublico({}, [], desfase)
    return DiaPublico({ts + desfase: Foto(contratos[ts], usd[ts], huellas) for ts in sorted(contratos) if ts in usd},
                      [ts + desfase for ts in malas], desfase)


def dice_desfases(serie: str, dias: dict[date, timedelta | str]) -> list[str]:
    """Los tramos de dias con el mismo desfase, y los dias sin el."""
    tramos: list[list[Any]] = []
    for dia, k in sorted(dias.items()):
        if isinstance(k, str):
            tramos.append([f"{serie}: {dia} no vale: {k}", dia, None])
        elif tramos and tramos[-1][2] == k:
            tramos[-1][1] = dia
        else:
            tramos.append([dia, dia, k])
    return [a if k is None else f"{serie}: del {a} al {z}, cada lectura es de {k // timedelta(minutes=1):+d} min de su etiqueta" for a, z, k in tramos]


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
    """(campo, buckets de desfase) -> (mediana %, p99 %, cuantas, BAILE %) de la diferencia entre lo guardado y la foto. El baile es la
    mediana de lo que se aparta cada una de su mediana: un escalon fijo no cuenta."""
    salida = {}
    for campo in ("oi_open", "oi_close"):
        for paso in (-1, 0, 1, 2):
            razones = [(v[campo] / fotos[ts + paso * CINCO].usd - 1) * 100 for ts, v in guardadas.items() if ts + paso * CINCO in fotos]
            if razones:
                difs, centro = sorted(map(abs, razones)), statistics.median(razones)
                salida[campo, paso] = (statistics.median(difs), difs[math.ceil(len(difs) * 0.99) - 1], len(difs),
                                       statistics.median(abs(x - centro) for x in razones))
    return salida


def _motivo_de_parar(contraste: dict[tuple[str, int], tuple], por_lado: tuple[int, int]) -> str | None:
    if min(por_lado) < VECINOS_MINIMOS:
        return f"solo hay {por_lado[0]} barras guardadas antes y {por_lado[1]} despues que comparar; hacen falta {VECINOS_MINIMOS}"
    # por el baile y no por la mediana: lo de ETH va un 0,077 % por encima de lo publicado, siempre lo mismo, y con ese escalon la
    # mediana de oi_open sale menor que la de oi_close (7.222 barras nuestras de julio y agosto: 0,0761 y 0,0768)
    mejor = min(contraste, key=lambda k: contraste[k][3])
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
    sin_instante = False
    for tabla, symbol in series:
        guardadas = {ts: v for ts, v in vecinos[tabla].get(symbol, {}).items() if desde - VECINDAD <= ts < hasta + VECINDAD}
        faltan = [ts for i in range((hasta - desde) // CINCO) if (ts := desde + i * CINCO) not in guardadas]
        dias = sorted({t.date() for ts in (*guardadas, *faltan) for t in (ts, ts + CINCO) if t.date() < hoy})
        if args.baja and (n := baja(args.publico, [(tabla, symbol)], dias, pide)):
            print(f"{tabla} {symbol}: {n} ficheros bajados a {args.publico}")
        publicos = {dia: dia_publico(args.publico, tabla, symbol, dia) for dia in dias}
        fotos = {ts: f for p in publicos.values() for ts, f in p.fotos.items()}
        for x in dice_desfases(f"{tabla} {symbol}", {dia: p.desfase for dia, p in publicos.items()}):
            print(x)
        sin_instante |= any(isinstance(p.desfase, str) for p in publicos.values())
        fuera = {ts: v for ts, v in guardadas.items() if not desde <= ts < hasta and ts + CINCO in fotos}
        contraste = contrasta(fuera, fotos)
        for (campo, paso), (mediana, p99, n, baile) in sorted(contraste.items(), key=lambda x: x[1][3])[:3]:
            print(f"{tabla} {symbol}: {campo} con la foto de {paso * 5:+d} min: mediana={mediana:.4f} % p99={p99:.4f} % n={n} baile={baile:.4f} %")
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
        return 3 if paradas or sin_instante else 0
    contenido = "\n".join(["\t".join(CABECERA), *lineas]) + "\n"
    barras_de(contenido, args.salida.name)  # lo que no leeria repone no se escribe
    with args.salida.open("x", encoding="utf-8", newline="") as f:
        f.write(contenido)
    print(f"{args.salida}: {len(lineas)} filas; sha256={hashlib.sha256(contenido.encode()).hexdigest()}")
    return 3 if paradas or sin_instante else 0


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


def lee(fichero: Path, sha256: str, de=barras_de) -> list[Any]:
    if not rd.SHA256.fullmatch(sha256):
        raise Para(2, f"--sha256 no es una huella: {sha256[:80]!r}")
    crudo = rd._crudo(fichero)
    if (suya := hashlib.sha256(crudo).hexdigest()) != sha256:
        raise Para(2, f"{fichero}: el sha256 es {suya} y se pidio {sha256}")
    try:
        return de(crudo.decode("utf-8"), fichero.name)
    except UnicodeDecodeError as exc:
        raise Para(2, f"{fichero}: no es UTF-8 ({exc.reason} en el byte {exc.start})") from None


# ----------------------------------------------------------------- la base

Buckets = dict[Serie, set[datetime]]


def _por_serie(claves: Iterable[tuple[str, str, datetime]]) -> Buckets:
    salida: Buckets = defaultdict(set)
    for tabla, symbol, ts in claves:
        salida[tabla, symbol].add(ts)
    return salida


async def _falsas(conn: asyncpg.Connection, tramos: dict[str, tuple[str, str, datetime, datetime]], cuentas: dict[str, tuple[int, int]],
                  ) -> set[str]:
    """REV4-N4: de los resumenes que dicen tener todas sus muestras, los que no las tienen. Su cuenta (`cuentas`: las que dice y las que
    tocan) sale de las filas que hay en la tabla, y entre ellas las hay a deshora: en punto son menos. Con parte del dia ya purgado las
    filas no llegan a la cuenta guardada, y entonces el resumen, que se midio antes, es bueno."""
    malas = set()
    for clave, (dice, tocan) in cuentas.items():
        tabla, symbol, desde, hasta = tramos[clave]
        consulta = ("SELECT count(*) AS todas, count(*) FILTER (WHERE ts = date_bin('5 minutes', ts, 'epoch')) AS en_punto FROM open_interest "
                    "WHERE symbol=$1 AND interval='5min' AND ts >= $2 AND ts < $3")
        if tabla == "oi_bybit":
            consulta = ("SELECT count(*) AS todas, count(*) FILTER (WHERE ts = date_bin('5 minutes', ts, 'epoch')) AS en_punto FROM oi_bybit "
                        "WHERE symbol=$1 AND interval='5min' AND ts >= $2 AND ts < $3")
        f = await conn.fetchrow(consulta, symbol, desde, hasta)
        if f["en_punto"] < tocan and f["todas"] >= dice:
            malas.add(clave)
    return malas


async def _guardadas(conn: asyncpg.Connection, tabla: str, symbol: str, desde: datetime, hasta: datetime) -> dict[datetime, tuple]:
    consulta = ("SELECT ts, oi_open, oi_high, oi_low, oi_close FROM open_interest WHERE symbol=$1 AND interval='5min' "
                "AND ts >= $2 AND ts < $3 AND ts = date_bin('5 minutes', ts, 'epoch')")
    if tabla == "oi_bybit":
        consulta = ("SELECT ts, oi_open, oi_high, oi_low, oi_close FROM oi_bybit WHERE symbol=$1 AND interval='5min' "
                    "AND ts >= $2 AND ts < $3 AND ts = date_bin('5 minutes', ts, 'epoch')")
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
    """Lo mismo con las sesiones de daily_session_agg, que solo leen open_interest: cada una con su ventana, que es la de su precio."""
    salida = {}
    for (tabla, symbol), ts_ in buckets.items():
        if tabla != "open_interest":
            continue
        for ts in sorted(ts_):
            for sesion in (ts.date(), ts.date() + timedelta(days=1)):
                inicio, fin = ventana_de(sesion)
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
            f"WHERE {rd.CLAVE_SQL['daily_session_agg']} = ANY($1::text[]) AND {NO_REHECHA_SQL} {final}", sorted(sesiones))},
    }


async def _oi_de_sesion(conn: asyncpg.Connection, clave: str) -> dict[str, Any]:
    """El OI que da compute_session con lo que hay ahora en la tabla. La fila se queda como estaba: la funcion tambien
    escribe las demas cifras de la sesion, y esas no son de esta herramienta."""
    from app import daily_agg as d

    symbol, dia = clave.split("/")
    if (sesion := date.fromisoformat(dia)) <= ULTIMA_SESION_UTC:  # compute_session le pondria la de Nueva York, y su precio es del dia UTC
        r = resume(await _guardadas(conn, "open_interest", symbol, *ventana_de(sesion)))
        return dict(zip(RESUMEN_SESION, r.values(), strict=True)) if r else dict.fromkeys(CAMPOS) | {"oi_5m_samples": 0}
    prueba = conn.transaction()
    await prueba.start()
    try:
        await rd._pon(conn, [Cambio(0, "daily_session_agg", clave, c, None, 0 if c == "oi_5m_samples" else None, "")
                             for c in RESUMEN_SESION], "nuevo")
        await d.compute_session(conn, symbol, d.WS_SYMBOL_MAP[symbol], date.fromisoformat(dia))
        return (await _resumenes(conn, (), (clave,), bloquea=False))["daily_session_agg"][clave]
    finally:
        await prueba.rollback()


def _cambios(tabla: str, clave: str, viejo: dict | None, nuevo: dict, columnas: tuple[str, ...], fuente: str, falso: bool = False) -> list[Any]:
    """`falso`: con el, tambien lo que queda igual. Su cuenta mala puede salir la misma, y al deshacer la fila vuelve entera."""
    return [Cambio(0, tabla, clave, c, viejo[c] if viejo else None, nuevo[c], fuente)
            for c in columnas if nuevo[c] is not None and (viejo is None or falso or viejo[c] != nuevo[c])]


async def _huecos(conn: asyncpg.Connection, tabla: str, symbol: str, ts_: set[datetime], *, estados: tuple[str, ...],
                  bloquea: bool) -> list[tuple[asyncpg.Record, set[datetime]]]:
    """(fila de data_gap, sus buckets) de los huecos de cadencia que pisan esos buckets."""
    filas = await conn.fetch(
        "SELECT d.id, d.start_ts, d.end_ts, d.expected_cadence, d.recovery_metadata->>'method' AS metodo, "
        "d.recovery_metadata->>'lote' AS lote, "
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
        enteros, falsos = [], {}
        for t, m, e, tramos in (("open_interest_daily", "samples", "expected_samples", dias),
                                ("daily_session_agg", "oi_5m_samples", "session_expected_5m_samples", sesiones)):
            llenos = {k: (f[m], f[e]) for k, f in antes[t].items() if f[e] is not None and f[m] >= f[e]}
            falsos[t] = await _falsas(conn, tramos, llenos)
            enteros += [f"{t} {k}" for k in llenos if k not in falsos[t]]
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
            # el que contaba muestras a deshora no encoge solo: fuera, y la pasada lo hace otra vez con las que hay en punto
            await d.quita_open_interest_daily(conn, sorted(falsos["open_interest_daily"] & dias.keys()))
            await d.rollup_open_interest_daily(conn)
            hechos = await _resumenes(conn, dias, (), bloquea=False)
            for clave in dias:
                cambios += _cambios("open_interest_daily", clave, antes["open_interest_daily"].get(clave),
                                    hechos["open_interest_daily"][clave], RESUMEN_DIA, "rollup_open_interest_daily",
                                    clave in falsos["open_interest_daily"])
            for clave, viejo in antes["daily_session_agg"].items():
                if clave in sesiones:
                    suyos = _cambios("daily_session_agg", clave, viejo, await _oi_de_sesion(conn, clave), RESUMEN_SESION,
                                     "compute_session", clave in falsos["daily_session_agg"])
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


async def _reabre_huecos(conn: asyncpg.Connection, quitadas: Buckets, *, de_lote: int | None = None) -> int:
    """Todo hueco recuperado al que le vuelve a faltar algo: el que cerro esta herramienta vuelve a como estaba; el que cerro
    otro contando estas filas, a «sin resolver». Con `de_lote`, solo los que cerro ese: en la historia hay huecos recuperados
    hace meses cuyas barras se llevo la poda, y no son de nadie."""
    from app.datos import data_gap

    n = 0
    for (tabla, symbol), ts_ in quitadas.items():
        for fila, suyos in await _huecos(conn, tabla, symbol, ts_, estados=("recovered",), bloquea=True):
            if suyos <= (await _guardadas(conn, tabla, symbol, min(suyos), max(suyos) + CINCO)).keys():
                continue
            if de_lote is not None and fila["lote"] != str(de_lote):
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
        if any(g["columna"] == "barras" for g in guardadas):
            return await _deshace_historia(conn, lote, vivas, escribe=escribe)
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


# ----------------------------------------------------------------- la historia (L77): lo publico, por dias enteros


@dataclass(frozen=True)
class Dia:
    """Las barras de un dia UTC de una serie; la que no se puede montar no esta."""

    linea: int
    tabla: str
    symbol: str
    dia: date
    barras: dict[datetime, tuple[float, float, float, float]]
    fuente: str
    origen: str

    @property
    def clave(self) -> str:
        return f"{self.symbol}/{self.dia}"


class Crudo(str):
    """Texto que va a la marca tal cual: repara_diario.py guarda el repr de cada valor."""

    __repr__ = str.__str__


def _medianoche(dia: date) -> datetime:
    return datetime(dia.year, dia.month, dia.day, tzinfo=UTC)


def primer_dia(hoy: date, poda_dias: int) -> date:
    """El mas viejo que se escribe."""
    return hoy - timedelta(days=poda_dias - MARGEN_PODA)


def _trimestre(dia: date) -> str:
    return f"{dia.year}-T{(dia.month + 2) // 3}"


def escribe_barras(dia: date, barras: dict[datetime, tuple[float, ...]]) -> str:
    """«apertura:cierre» de los 288 buckets del dia, en orden, si el maximo y el minimo son los de los dos; si no,
    «apertura:maximo:minimo:cierre». «-» es el que no esta."""
    inicio = _medianoche(dia)

    def una(b: tuple[float, ...] | None) -> str:
        if b is None:
            return "-"
        return ":".join(map(repr, (b[0], b[3]) if b[1:3] == (max(b[0], b[3]), min(b[0], b[3])) else b))
    return " ".join(una(barras.get(inicio + i * CINCO)) for i in range(BUCKETS_DIA))


def lee_barras(dia: date, texto: str) -> dict[datetime, tuple[float, float, float, float]]:
    trozos = texto.split(" ")
    if len(trozos) != BUCKETS_DIA:
        raise ValueError(f"{len(trozos)} barras en vez de {BUCKETS_DIA}")
    inicio, salida = _medianoche(dia), {}
    for i, trozo in enumerate(trozos):
        if trozo != "-":
            v = [_numero(rd.valor("oi_open", x)) for x in trozo.split(":")]
            if len(v) not in (2, 4):
                raise ValueError(f"barra {i}: {trozo[:40]!r}")
            o, c = v[0], v[-1]
            alto, bajo = v[1:3] if len(v) == 4 else (max(o, c), min(o, c))
            if alto < max(o, c) or bajo > min(o, c):
                raise ValueError(f"barra {i}: el maximo o el minimo no cubren la apertura y el cierre")
            salida[inicio + i * CINCO] = (o, alto, bajo, c)
    return salida


def sin_averias(fotos: dict[datetime, Foto], malas: Iterable[datetime]) -> dict[datetime, Foto]:
    """Sin las fotos a AVERIA o menos de una lectura a cero: la bolsa publica entre medias totales a los que les falta una
    parte (2026-10-15, ETH: 14 de sus fotos entre el 11:40 y el 12:35 un 18 % por debajo de las de al lado, sin ser cero)."""
    fuera = {m + i * CINCO for m in set(malas) for i in range(-(AVERIA // CINCO), AVERIA // CINCO + 1)}
    return {ts: f for ts, f in fotos.items() if ts not in fuera}


@dataclass(frozen=True)
class Propia:
    """Una barra que medimos, con sus cuatro cifras, y de que lista de huellas sale."""

    valores: tuple[float, float, float, float]
    de: str
    origen: str


def lee_propias(entradas: Path) -> dict[Serie, dict[datetime, Propia]]:
    """El espejo del 2026-08-13 y el archivo horario, como los lee prepara_reparacion.py: con sus huellas, y donde coinciden
    tienen que decir lo mismo."""
    prod = pr.comprueba(entradas)
    salida: dict[Serie, dict[datetime, Propia]] = {}
    for tabla, carpeta in (("open_interest", "oi"), ("oi_bybit", "oi-bybit")):
        espejo = pr.lee_serie([prod / f"esp-{tabla}.tsv.gz"], pr.COL_OI, sep="\t", cabecera=True)
        nodo = pr.lee_serie(pr.horas_del_nodo(entradas / carpeta, tabla), pr.COL_OI, sep="\t", cabecera=False)
        for (symbol, segundo), f in pr.une(espejo, nodo).items():
            del_espejo = (symbol, segundo) in espejo
            donde = prod if del_espejo else entradas
            try:
                if f["interval"] != GRANO or symbol not in rd.SIMBOLOS or segundo % 300:
                    raise ValueError(f"no es una barra de 5 min: {f}")
                valores = tuple(_numero(f[c]) for c in CAMPOS)
            except ValueError as exc:
                raise Para(2, f"{entradas}: {tabla}: {exc}") from None
            salida.setdefault((tabla, symbol), {})[datetime.fromtimestamp(segundo, UTC)] = Propia(
                valores, "espejo del 2026-08-13" if del_espejo else "archivo horario", _huella_de(donde / "SHA256SUMS"))
    return salida


@functools.cache
def _huella_de(fichero: Path) -> str:
    return hashlib.sha256(fichero.read_bytes()).hexdigest()


def con_calma(pide, espera=time.sleep):
    """La historia de Bybit son nueve llamadas por dia: van espaciadas, y a la primera respuesta de limite se para del todo. Lo
    bajado se queda en la carpeta: la misma orden, mas tarde, sigue por donde iba."""
    def _pide(url: str) -> bytes:
        if not url.startswith(BYBIT):
            return pide(url)
        espera(PAUSA_BYBIT_S)
        try:
            crudo = pide(url)
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429):
                raise Para(2, f"Bybit pide parar (HTTP {exc.code}): la misma orden, mas tarde, sigue por donde iba") from None
            raise
        with contextlib.suppress(ValueError, AttributeError):  # lo que no es un JSON lo juzga baja()
            if json.loads(crudo).get("retCode") == 10006:
                raise Para(2, "Bybit pide parar (retCode 10006, limite de llamadas): la misma orden, mas tarde, sigue por donde iba")
        return crudo
    return _pide


def ventana_de(sesion: date) -> tuple[datetime, datetime]:
    """De cuando a cuando va una fila de daily_session_agg."""
    from app.daily_agg import session_bounds

    if sesion <= ULTIMA_SESION_UTC:
        return _medianoche(sesion), _medianoche(sesion + timedelta(days=1))
    return session_bounds(sesion)


def _referencias(sesiones: Path | None, dias: Path | None) -> dict[Serie, dict[tuple[str, datetime], float]]:
    """serie -> (que cifra guardada es, instante de su foto) -> lo que vale en produccion. El cierre es el de su ultima barra: la
    foto del final de la sesion o del dia."""
    salida: dict[Serie, dict[tuple[str, datetime], float]] = defaultdict(dict)
    try:
        for fichero, que in ((sesiones, "session_date"), (dias, "day")):
            for f in rd.lee_csv(fichero)[1] if fichero else ():
                dia = date.fromisoformat(f[que])
                tabla = "open_interest" if que == "session_date" else DE_FUENTE[f["source"]]
                fin = ventana_de(dia)[1] if que == "session_date" else _medianoche(dia + timedelta(days=1))
                salida[tabla, f["symbol"]][que, fin] = _numero(f["oi_close"])
    except (KeyError, ValueError) as exc:
        raise Para(2, f"{fichero.name}: no vale ({type(exc).__name__}: {exc})") from None
    return salida


def juzga(guardado: dict[tuple[str, datetime], float], fotos: dict[datetime, Foto], trimestres: Iterable[str],
          *, exige: bool) -> tuple[list[str], str | None]:
    """(lineas que decir, motivo de no fiarse o None): lo guardado contra la foto de su instante, trimestre a trimestre.

    Dos cosas: ningun cierre a mas de P99_MAXIMO, y que sean de ESE instante y no del de al lado. Lo segundo lo dice la
    dispersion alrededor de su mediana, no la mediana: lo de ETH lleva un escalon fijo del 0,077 %, tan grande como lo que se
    mueve en 5 min, y con siete cierres la etiqueta corrida pasaba por suerte."""
    dichas, motivos = [], []
    por_trimestre: dict[str, list[tuple[float, datetime]]] = defaultdict(list)
    for (_, ts), v in guardado.items():
        por_trimestre[_trimestre((ts - CINCO).date())].append((v, ts))
    for t in sorted({*trimestres, *por_trimestre}):
        # solo los cierres con sus tres fotos: las tres cuentas, de los mismos
        razones = {paso: [(v / fotos[ts + paso * CINCO].usd - 1) * 100 for v, ts in por_trimestre[t]
                          if all(ts + p * CINCO in fotos for p in (-1, 0, 1))] for paso in (-1, 0, 1)}
        difs = {paso: sorted(map(abs, x)) for paso, x in razones.items()}
        if len(difs[0]) < REFERENCIAS_MINIMAS:
            dichas.append(f"{t}: solo {len(difs[0])} cierres guardados con que comparar")
            if exige and t in trimestres:
                motivos.append(f"{t}: hacen falta {REFERENCIAS_MINIMAS} cierres guardados y hay {len(difs[0])}")
            continue
        baile = {paso: math.sqrt(statistics.fmean((y - statistics.median(x)) ** 2 for y in x)) for paso, x in razones.items()}
        dichas.append(f"{t}: mediana={statistics.median(difs[0]):.4f} % peor={difs[0][-1]:.4f} % n={len(difs[0])}; dispersion={baile[0]:.4f} %, "
                      f"y con las fotos de al lado {baile[-1]:.4f} y {baile[1]:.4f}")
        if baile[0] > MEZCLA * min(baile[-1], baile[1]):
            motivos.append(f"{t}: lo guardado no casa mejor con la foto de su instante que con las de al lado")
        elif difs[0][-1] > P99_MAXIMO:
            motivos.append(f"{t}: la peor diferencia es {difs[0][-1]:.3f} % y el tope {P99_MAXIMO} %")
    return dichas, "; ".join(motivos) or None


def juzga_propias(propias: dict[datetime, Propia], fotos: dict[datetime, Foto]) -> tuple[list[str], str | None]:
    """Lo publico contra las barras que medimos, una a una: la formula es la del proveedor y la etiqueta, la de su instante."""
    contraste = contrasta({ts: dict(zip(CAMPOS, p.valores, strict=True)) for ts, p in propias.items()}, fotos)
    dichas = [f"contra las nuestras, {campo} con la foto de {paso * 5:+d} min: mediana={mediana:.4f} % p99={p99:.4f} % n={n} baile={baile:.4f} %"
              for (campo, paso), (mediana, p99, n, baile) in sorted(contraste.items(), key=lambda x: x[1][3])[:2]]
    n = contraste.get(("oi_close", 1), (0, 0, 0))[2]
    motivo = _motivo_de_parar(contraste, (n, n))
    return dichas, motivo and f"contra las barras que medimos, {motivo}"


def escalon(bybit: dict[datetime, Foto], binance: dict[datetime, Foto], dias: Iterable[date]) -> tuple[list[str], str | None]:
    """(lineas, el trimestre mas nuevo que no vale o None): el OI de Bybit entre el de Binance en cada cierre de dia, del mas nuevo al
    mas viejo. Lo mas nuevo esta juzgado con nuestras barras; hasta un salto, lo demas es lo mismo. Del salto hacia atras, no se sabe."""
    razones = [(dia, bybit[fin].usd / binance[fin].usd) for dia in sorted(dias, reverse=True)
               if (fin := _medianoche(dia + timedelta(days=1))) in bybit and fin in binance]
    if len(razones) < 2:
        return ["sin cierres de dia de las dos bolsas con que comparar"], _trimestre(max(dias))
    saltos = [(abs(math.log(a / b)), viejo, a, b) for (_, a), (viejo, b) in pairwise(razones)]
    peor = max(saltos)
    dichas = [f"Bybit entre Binance en {len(razones)} cierres de dia: de {min(r for _, r in razones):.3f} a {max(r for _, r in razones):.3f}; el mayor "
              f"salto de un dia a otro, {math.expm1(peor[0]) * 100:.1f} % ({peor[1]})"]
    malo = next((_trimestre(viejo) for salto, viejo, _, _ in saltos if salto > ESCALON), None)
    return dichas, malo


def extrae_historia(args: argparse.Namespace, *, pide=_pide) -> int:
    if args.salida.exists() or not args.salida.parent.is_dir():  # se crea al final: bajar y juzgar un anio dura horas
        raise Para(2, f"--salida {args.salida}: tiene que ser una carpeta que no exista, dentro de una que si")
    dias = [args.desde + timedelta(days=i) for i in range((args.hasta - args.desde).days + 1)]
    guardado = _referencias(args.sesiones, args.dias)
    nuestras = lee_propias(args.propias)
    lineas: dict[tuple[date, str, str], str] = {}
    parada = False
    trimestres = {_trimestre(d) for d in dias}
    hoy = datetime.now(UTC).date()

    def trae(tabla: str, symbol: str, piden: set[date]) -> tuple[dict[date, DiaPublico], dict[datetime, Foto]]:
        cerrados = sorted(d for d in piden if d < hoy)
        if args.baja and (n := baja(args.publico, [(tabla, symbol)], cerrados, con_calma(pide))):
            print(f"{tabla} {symbol}: {n} ficheros bajados a {args.publico}")
        publicos = {dia: dia_publico(args.publico, tabla, symbol, dia) for dia in cerrados}
        fotos = {ts: f for p in publicos.values() for ts, f in p.fotos.items()}
        malas = [ts for p in publicos.values() for ts in p.malas]
        limpias = sin_averias(fotos, malas)
        for x in dice_desfases(f"{tabla} {symbol}", {dia: p.desfase for dia, p in publicos.items()}):
            print(x)
        print(f"{tabla} {symbol}: {len(malas)} lecturas a cero o rotas; {len(fotos) - len(limpias)} fotos apartadas a su lado")
        return publicos, limpias

    con_la_vispera = {*dias, args.desde - timedelta(days=1), args.hasta + timedelta(days=1)}
    de_binance: dict[str, dict[datetime, Foto]] = {}
    for tabla in args.tabla or TABLAS:
        motivos, suyas, sin_foto = [], {}, 0
        fuera: list[str] = []
        escalones: list[str] = []
        for symbol in rd.SIMBOLOS:
            referencias = {k: v for k, v in guardado.get((tabla, symbol), {}).items()  # los demas no juzgan nada de esto, y habria que bajarlos
                           if _trimestre((k[1] - CINCO).date()) in trimestres}
            juzgan = {(ts + paso * CINCO - atras).date() for _, ts in referencias for paso in (-1, 0, 1) for atras in (timedelta(0), CINCO)}
            publicos, limpias = trae(tabla, symbol, juzgan | (con_la_vispera if tabla == "open_interest" else con_la_vispera - {args.desde - timedelta(days=1)}))
            propias = nuestras.get((tabla, symbol), {})
            juicios = [juzga(referencias, limpias, trimestres, exige=tabla == "open_interest"), juzga_propias(propias, limpias)]
            if tabla == "open_interest":
                de_binance[symbol] = limpias
            else:  # antes de lo nuestro, Bybit no tiene ningun cierre guardado
                if symbol not in de_binance:
                    de_binance[symbol] = trae("open_interest", symbol, con_la_vispera)[1]
                dichas, malo = escalon(limpias, de_binance[symbol], dias)
                juicios.append((dichas, None))
                escalones += [malo] if malo else []
            for dichas, motivo in juicios:
                for x in dichas:
                    print(f"{tabla} {symbol}: {x}")
                if motivo:
                    motivos.append(f"{symbol}: {motivo}")
            for dia in dias:
                buckets = [_medianoche(dia) + i * CINCO for i in range(BUCKETS_DIA)]
                medidas = {ts: p for ts in buckets if (p := propias.get(ts))}
                publicas = {ts: b for ts in buckets if ts not in medidas and (b := barra(limpias, ts)) is not None}
                if len(medidas) < BUCKETS_DIA and isinstance(motivo_dia := publicos[dia].desfase, str):
                    fuera.append(f"{symbol} {dia}: {motivo_dia}")  # con las fotos del dia de al lado saldria alguna de su borde
                    suyas[dia, tabla, symbol] = "\t".join((tabla, f"{symbol}/{dia}", escribe_barras(dia, {}), f"no se escribe: {motivo_dia}", NADIE))
                    continue
                sin_foto += (faltan := BUCKETS_DIA - len(medidas) - len(publicas))
                if faltan and faltan < BUCKETS_DIA:
                    print(f"{tabla} {symbol}: {dia}, {faltan} barras sin dato: falta alguna de sus fotos")
                de = [f"{n} propias ({que})" for que, n in Counter(p.de for p in medidas.values()).items()]
                if publicas:
                    de.append(f"{len(publicas)} con apertura, maximo y minimo {APROXIMADO}s, {TABLAS[tabla][2]} {FUTURES_PAIR_MAP[symbol]} "
                              f"{publicos[dia].desfase // timedelta(minutes=1):+d} min")
                    if medidas:
                        print(f"{tabla} {symbol}: {dia}, {len(publicas)} barras que no medimos salen de lo publico")
                origen = ",".join(dict.fromkeys([*(p.origen for p in medidas.values()),
                                                 *(h for ts in publicas for t_ in (ts, ts + CINCO) for h in limpias[t_].origen)]))
                suyas[dia, tabla, symbol] = "\t".join((tabla, f"{symbol}/{dia}", escribe_barras(
                    dia, {ts: p.valores for ts, p in medidas.items()} | publicas), "; ".join(de), origen)) if medidas or publicas else ""
        if escalones:  # el trimestre del salto y lo que hay detras, que sin el quedaria suelto
            malo = max(escalones)
            suyas = {k: x for k, x in suyas.items() if _trimestre(k[0]) > malo}
            parada = True
            print(f"{tabla}: Bybit entre Binance da un salto en {malo}: ese trimestre y los anteriores se quedan fuera")
            if not suyas:
                motivos.append("no queda ningun trimestre")
        vacios = [k for k, x in suyas.items() if not x]
        if vacios:
            motivos.append(f"{len(vacios)} dias sin ninguna barra; el primero, {min(vacios)[0]}")
        print(f"{tabla}: {len(suyas)} dias de {len(rd.SIMBOLOS)} series; {sin_foto} barras sin dato")
        for x in fuera:
            print(f"{tabla} no se escribe {x}")
        parada |= bool(fuera)
        if motivos:  # las tres monedas o ninguna: el barrido de huecos empieza en la barra mas vieja de la TABLA (app/ingest.py)
            parada = True
            print(f"PARA {tabla}: no sale ninguna fila suya. {'; '.join(motivos)}")
        else:
            lineas |= suyas
    if not lineas:
        print("ninguna fila que reponer: no se escribe ningun fichero")
        return 3
    # del dia mas nuevo al mas viejo, y dentro de lo que admite coin-op, sin partir un dia entre dos ficheros
    trozos: list[list[str]] = [[]]
    peso = 0
    for dia in sorted({k[0] for k in lineas}, reverse=True):
        suyas_ = [lineas[k] for k in sorted(lineas) if k[0] == dia]
        n = sum(len(x) + 1 for x in suyas_)
        if trozos[-1] and peso + n > TOPE_FICHERO:
            trozos.append([])
            peso = 0
        trozos[-1] += suyas_
        peso += n
    args.salida.mkdir()
    for i, trozo in enumerate(trozos, 1):
        contenido = "\n".join(["\t".join(CABECERA_DIA), *trozo]) + "\n"
        leidos = dias_de(contenido, "lo que se iba a escribir")  # lo que no leeria repone-historia no se escribe
        fichero = args.salida / f"historia-{i:02d}.tsv"
        fichero.write_text(contenido, encoding="utf-8", newline="")
        print(f"{fichero}: del {max(x.dia for x in leidos)} al {min(x.dia for x in leidos)}, {sum(len(x.barras) for x in leidos)} barras; "
              f"sha256={hashlib.sha256(contenido.encode()).hexdigest()}")
    return 3 if parada else 0


def _un_dia(n: int, linea: str) -> Dia:
    campos = linea.split("\t")
    if len(campos) != len(CABECERA_DIA):
        raise ValueError(f"{len(campos)} campos en vez de {len(CABECERA_DIA)}")
    tabla, clave, barras, fuente, origen = campos
    if tabla not in TABLAS:
        raise ValueError(f"tabla fuera de la lista: {tabla!r}")
    symbol, _, dia = clave.partition("/")
    if symbol not in rd.SIMBOLOS or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia):
        raise ValueError(f"no es symbol/AAAA-MM-DD: {clave!r}")
    if not fuente.strip() or not fuente.isprintable():
        raise ValueError("fuente vacia o con caracteres de control")
    if not ORIGEN.fullmatch(origen):
        raise ValueError(f"sha256 del origen invalido: {origen[:80]!r}")
    fecha = date.fromisoformat(dia)
    return Dia(n, tabla, symbol, fecha, lee_barras(fecha, barras), fuente, origen)


def dias_de(contenido: str, nombre: str) -> list[Dia]:
    """Todas las lineas o ninguna, y de cada tabla los mismos dias seguidos en las tres monedas."""
    lineas = contenido.split("\n")
    if lineas.pop() != "":
        raise Para(2, f"{nombre}: la ultima linea esta cortada (no acaba en salto de linea)")
    if not lineas or tuple(lineas[0].split("\t")) != CABECERA_DIA:
        raise Para(2, f"{nombre}:1: la cabecera no es {' '.join(CABECERA_DIA)}")
    vistos: dict[tuple[str, str, date], Dia] = {}
    for n, linea in enumerate(lineas[1:], 2):
        try:
            x = _un_dia(n, linea)
        except ValueError as exc:
            raise Para(2, f"{nombre}:{n}: {exc}") from None
        if (antes := vistos.setdefault((x.tabla, x.symbol, x.dia), x)) is not x:
            raise Para(2, f"{nombre}:{n}: {x.tabla} {x.clave} ya esta en la linea {antes.linea}")
    if not vistos:
        raise Para(2, f"{nombre}: ninguna fila")
    for tabla in {k[0] for k in vistos}:
        suyos = {s: {k[2] for k in vistos if k[:2] == (tabla, s)} for s in rd.SIMBOLOS}
        todos = suyos[rd.SIMBOLOS[0]]
        if any(d != todos for d in suyos.values()):
            raise Para(2, f"{nombre}: {tabla} no trae los mismos dias en las tres monedas")
        if (max(todos) - min(todos)).days + 1 != len(todos):
            raise Para(2, f"{nombre}: {tabla} se salta algun dia entre {min(todos)} y {max(todos)}")
    return list(vistos.values())


@dataclass
class Cuenta:
    """Lo que hizo, o haria, un lote."""

    filas: Counter  # (tabla, symbol) -> barras puestas
    estaban: int = 0
    sin_dato: int = 0
    hechos: int = 0  # dias de open_interest_daily que no tenian resumen y salen de las barras nuevas
    identicos: int = 0  # los que ya lo tenian, y las barras dan el mismo
    completados: int = 0  # los que lo tenian de las barras vivas, o de las ultimas antes de la poda, y ganan las que les faltaban
    rechazados: dict[str, str] = field(default_factory=dict)  # «tabla symbol/dia» -> por que no se escribe
    sesiones: int = 0
    huecos: int = 0
    lote: int | None = None


async def _dias_guardados(conn: asyncpg.Connection, claves: Iterable[str], *, bloquea: bool = False) -> dict[str, dict[str, Any]]:
    """clave de open_interest_daily -> su fila entera, con built_at."""
    return {f["clave"]: dict(f) for f in await conn.fetch(
        f"SELECT {rd.CLAVE_SQL['open_interest_daily']} AS clave, oi_open, oi_high, oi_low, oi_close, samples, expected_samples, "
        f"built_at FROM open_interest_daily WHERE {rd.CLAVE_SQL['open_interest_daily']} = ANY($1::text[]) ORDER BY 1"
        + (" FOR UPDATE NOWAIT" if bloquea else ""), sorted(claves))}


async def _sesiones_guardadas(conn: asyncpg.Connection, claves: Iterable[str], *, bloquea: bool = False) -> dict[str, dict[str, Any]]:
    """Lo mismo de daily_session_agg. La cuenta de muestras, como esta: una fila vieja la tiene NULL, y NULL vuelve."""
    return {f["clave"]: dict(f) for f in await conn.fetch(
        f"SELECT {rd.CLAVE_SQL['daily_session_agg']} AS clave, oi_open, oi_high, oi_low, oi_close, oi_5m_samples "
        f"FROM daily_session_agg WHERE {rd.CLAVE_SQL['daily_session_agg']} = ANY($1::text[]) AND {NO_REHECHA_SQL} ORDER BY 1"
        + (" FOR UPDATE NOWAIT" if bloquea else ""), sorted(claves))}


def resume(barras: dict[datetime, tuple[float, ...]]) -> dict[str, Any] | None:
    """El resumen de esas barras, como rollup_open_interest_daily: ninguna cifra se suma, asi que sale el mismo bit."""
    if not barras:
        return None
    v = [barras[ts] for ts in sorted(barras)]
    return dict(zip(RESUMEN_DIA, (v[0][0], max(x[1] for x in v), min(x[2] for x in v), v[-1][3], len(v)), strict=True))


def _entera(cuantas: int, de: int) -> bool:
    """La regla con la que el job da por medido el OI de una sesion."""
    from app.daily_agg import _coverage_complete

    return _coverage_complete(cuantas, de)


async def _pegado(conn: asyncpg.Connection, lote: list[Dia], por_delante: Buckets) -> None:
    """Lo que hay justo despues del lote tiene que estar ya. El barrido horario (app/ingest.py, ventana_barrido_cadencia) apunta
    como hueco todo lo que falte desde la barra mas vieja de la tabla, y un hueco calla el OI de las sesiones que toca."""
    for tabla, symbol in dict.fromkeys((x.tabla, x.symbol) for x in lote):
        fin = _medianoche(max(x.dia for x in lote if (x.tabla, x.symbol) == (tabla, symbol)) + timedelta(days=1))
        if fin not in por_delante.get((tabla, symbol), ()) and fin not in await _guardadas(conn, tabla, symbol, fin, fin + CINCO):
            raise Para(3, f"{tabla} {symbol}: falta la barra de {fin:%Y-%m-%dT%H:%MZ}, la siguiente al lote. Se pone de lo mas nuevo a "
                          "lo mas viejo, sin dejar nada en medio")


async def _un_lote(conn: asyncpg.Connection, lote: list[Dia], sha256: str, por_delante: Buckets, *, escribe: bool) -> Cuenta:
    """Dentro de una transaccion: las barras que faltan de esos dias, sus resumenes y lo que hace falta para deshacerlo."""
    from app import daily_agg as d
    from app.datos import data_gap

    if escribe:
        # No coge el candado del relleno con nuestra captura (el de _candado): la ingesta lo pide cada 5 min, y ni ella ni el
        # relleno escriben a mas de DIAS_VIVOS. Con otra reparacion a mano, si.
        await rd._cerrojo(conn)
    cuenta, cambios = Cuenta(Counter()), []
    primero, ultimo = min(x.dia for x in lote), max(x.dia for x in lote)
    # la barra que la foto de despues trae a cero no se pudo montar: los dias del fichero ya vistos cuentan como puestos
    await _pegado(conn, lote, por_delante)
    viejas = {serie: await _guardadas(conn, *serie, _medianoche(primero), _medianoche(ultimo + timedelta(days=1)))
              for serie in dict.fromkeys((x.tabla, x.symbol) for x in lote)}
    hay: Buckets = {serie: set(v) for serie, v in viejas.items()}
    # Un resumen guardado manda: o las barras dan ese mismo, o es el de una parte de ellas que se conoce y gana las que le faltaban
    # (la pasada horaria haria lo mismo). Si no, el dia no se escribe: esa pasada lo cambiaria por otro
    resumen = {id(x): _clave_dia(x.tabla, x.symbol, x.dia) for x in lote}
    antes = await _dias_guardados(conn, resumen.values())
    caben = []
    for x in lote:
        vivas = {ts: v for ts, v in viejas[x.tabla, x.symbol].items() if ts.date() == x.dia}
        entran = {ts for ts in x.barras if ts not in vivas}
        f = antes.get(resumen[id(x)])
        suyo = f and {c: f[c] for c in RESUMEN_DIA}
        if not entran or f is None or suyo == resume(vivas | {ts: x.barras[ts] for ts in entran}):
            cuenta.identicos += bool(entran and f)
            cuenta.hechos += bool(entran and not f)
        # o el de sus N ultimas barras, cuando la poda ya no ha dejado ninguna: el 2026-07-23 se resumio con 10 muestras, de las
        # 23:10Z a las 23:55Z, y esas barras ya no estan en la tabla. Es nuestro si sale identico de las N ultimas del fichero, que
        # ahi son las que medimos: lo publico no trae el recorrido de dentro. Si baila una cifra o las N son otras, no se escribe
        elif suyo == resume(vivas) or (not vivas and suyo == resume(dict(sorted(x.barras.items())[-f["samples"]:]))):
            cuenta.completados += 1
        else:
            cuenta.rechazados[f"{x.tabla} {x.clave}"] = f"el resumen guardado ({f['samples']} muestras) no es el que sale de sus barras"
            continue
        caben.append(x)
    todos, lote = lote, caben
    nuevas = {id(x): {ts: v for ts, v in x.barras.items() if ts not in hay[x.tabla, x.symbol]} for x in lote}
    if escribe:
        for tabla in TABLAS:
            filas = [(ts, x.symbol, *v) for x in lote if x.tabla == tabla for ts, v in nuevas[id(x)].items()]
            puestas = {(f["symbol"], f["ts"]) for f in await _escritor(tabla).repone(conn, filas)} if filas else set()
            for x in lote:
                if x.tabla == tabla:  # la que entro entretanto se queda como entro
                    nuevas[id(x)] = {ts: v for ts, v in nuevas[id(x)].items() if (x.symbol, ts) in puestas}
    for x in lote:
        cuenta.filas[x.tabla, x.symbol] += len(nuevas[id(x)])
        de_hoy = {ts for ts in hay[x.tabla, x.symbol] if ts.date() == x.dia}
        cuenta.estaban += len(de_hoy)
        cuenta.sin_dato += BUCKETS_DIA - len(de_hoy | x.barras.keys())
    for x in todos:
        if x not in lote:
            cuenta.filas[x.tabla, x.symbol] += 0
    tocados = [x for x in lote if nuevas[id(x)]]
    if not tocados:
        return cuenta

    por_hacer = [resumen[id(x)] for x in tocados]
    if escribe and await _dias_guardados(conn, por_hacer, bloquea=True) != {k: antes[k] for k in por_hacer if k in antes}:
        raise Para(1, "algun resumen de estos dias cambio mientras se miraba; repite")
    for x in tocados:
        cambios.append(Cambio(x.linea, x.tabla, x.clave, "barras", None, Crudo(escribe_barras(x.dia, nuevas[id(x)])),
                              f"{x.fuente}; origen sha256={x.origen}"))

    # las sesiones sin OI que con estas barras llegan a la regla del job
    puestas_ = {s: hay[s] | {ts for x in tocados if (x.tabla, x.symbol) == s for ts in nuevas[id(x)]} | por_delante.get(s, set())
                for s in hay}
    sesiones = _sesiones({s: {ts for x in tocados if (x.tabla, x.symbol) == s for ts in nuevas[id(x)]} for s in hay})
    vacias = {k: f for k, f in (await _sesiones_guardadas(conn, sesiones)).items() if f["oi_open"] is None and f["oi_close"] is None}
    listas = {}
    for clave, f in vacias.items():
        tabla, symbol, inicio, fin = sesiones[clave]
        n = len(await _guardadas(conn, tabla, symbol, inicio, fin)) if escribe else sum(inicio <= ts < fin for ts in puestas_[tabla, symbol])
        if _entera(n, (fin - inicio) // CINCO):
            listas[clave] = f
    cuenta.sesiones = len(listas)
    buckets = _por_serie((x.tabla, x.symbol, ts) for x in tocados for ts in nuevas[id(x)])
    cerrados = await _huecos_enteros(conn, buckets, bloquea=escribe)
    cuenta.huecos = len(cerrados)
    if not escribe:
        return cuenta

    for dia in sorted({x.dia for x in tocados}):  # dia a dia: entre dos puede haber uno que no se escribe
        await d.rollup_open_interest_daily(conn, (dia, dia))
    ahora = await _dias_guardados(conn, por_hacer)
    for clave in por_hacer:
        cambios += [Cambio(0, "open_interest_daily", clave, c, antes[clave][c] if clave in antes else None, ahora[clave][c],
                           "rollup_open_interest_daily") for c in (*RESUMEN_DIA, "built_at")]
    await _sesiones_guardadas(conn, listas, bloquea=True)
    for clave, f in listas.items():
        hecha = await _oi_de_sesion(conn, clave)
        suyos = [Cambio(0, "daily_session_agg", clave, c, f[c], hecha[c], SESION_LLENA) for c in RESUMEN_SESION]
        await rd._pon(conn, suyos, "nuevo")
        cambios += suyos
    cuenta.lote = await rd._apunta_lote(conn, sha256, cambios)
    for (tabla, _), hueco, suyos_ in cerrados:
        await data_gap.marca_recuperado(conn, hueco["id"], f"historico.publico@{TABLAS[tabla][0]}", json.dumps({
            "method": METODO, "source": TABLAS[tabla][2], "lote": cuenta.lote, "file_sha256": sha256, "buckets": len(suyos_),
            "approximate": ["oi_open", "oi_high", "oi_low"], "previous": json.loads(hueco["entera"])}))
    return cuenta


async def repone_historia(conn: asyncpg.Connection, dias: list[Dia], sha256: str, *, escribe: bool, lotes: int | None = None,
                          poda_dias: int, espera=asyncio.sleep) -> int:
    """Lote a lote, cada uno en su transaccion, del dia mas nuevo al mas viejo. Se puede cortar en cualquier momento: el lote a
    medias se deshace solo y la misma orden sigue por donde iba."""
    hoy = (await conn.fetchval("SELECT now()")).astimezone(UTC).date()
    corte, vivo = primer_dia(hoy, poda_dias), hoy - timedelta(days=DIAS_VIVOS)
    print(f"fichero sha256={sha256} dias={len({x.dia for x in dias})} barras={sum(len(x.barras) for x in dias)} "
          f"{'ESCRIBE' if escribe else 'solo muestra (sin --escribe no se escribe nada)'}")
    print(f"la poda borra a los {poda_dias} dias (HARD_DATA_RETENTION_DAYS): entra desde el {corte}, con {MARGEN_PODA} de margen")
    if recientes := [x for x in dias if x.dia > vivo]:
        raise Para(2, f"linea {recientes[0].linea}: {recientes[0].dia} es de los ultimos {DIAS_VIVOS} dias; ahi escriben la ingesta y el "
                      "job diario: para un hueco reciente esta `repone`")
    fuera = {x.dia for x in dias if x.dia < corte}
    entran = sorted({x.dia for x in dias} - fuera, reverse=True)
    if fuera:
        print(f"{len(fuera)} dias no entran, del {min(fuera)} al {max(fuera)}: estan a menos de {MARGEN_PODA} de lo que borra la poda")
    vacios = [x for x in dias if x.dia in entran and not x.barras]
    suma, puestos, por_delante, peor = Cuenta(Counter()), 0, defaultdict(set), 0.0
    for i in range(0, len(entran), DIAS_LOTE):
        if lotes is not None and puestos >= lotes:
            print(f"se para en {lotes} lotes; la misma orden sigue por el {entran[i]}")
            break
        suyos = set(entran[i:i + DIAS_LOTE])
        lote = [x for x in dias if x.dia in suyos]
        nombre = f"del {max(suyos)} al {min(suyos)}"
        empieza = time.monotonic()
        try:
            async with rd._transaccion(conn, escribe=escribe, pregunta=f"la misma orden sin --escribe: si el lote {nombre} dice "
                                       "repondria=0, se escribio entero; si no, no se escribio nada suyo"):
                try:
                    async with asyncio.timeout(TOPE_LOTE_S):
                        c = await _un_lote(conn, lote, sha256, por_delante, escribe=escribe)
                except TimeoutError:
                    raise Para(1, f"el lote {nombre} pasa de {TOPE_LOTE_S} s: se deshace para no hacer esperar a la ingesta") from None
        except BaseException:
            print(f"parado en el lote {nombre}; escritos antes, en esta corrida: {puestos if escribe else 0} lotes")
            raise
        tarda = time.monotonic() - empieza
        peor = max(peor, tarda)
        for x in lote:  # las barras de un dia que no se escribe no llenan la sesion que comparte con el de antes (FIN1-N9)
            por_delante[x.tabla, x.symbol] |= {_medianoche(x.dia)} | (set() if f"{x.tabla} {x.clave}" in c.rechazados else x.barras.keys())
        suma.filas += c.filas
        suma.rechazados |= c.rechazados
        for campo in ("estaban", "sin_dato", "hechos", "identicos", "completados", "sesiones", "huecos"):
            setattr(suma, campo, getattr(suma, campo) + getattr(c, campo))
        filas = c.filas.total()
        puestos += bool(filas)
        print(f"lote {nombre}: {'repuestas' if escribe else 'repondria'}={filas} ya_estaban={c.estaban} sin_dato={c.sin_dato} "
              f"resumenes={c.hechos} identicos={c.identicos} completados={c.completados} sesiones={c.sesiones} huecos={c.huecos}"
              + (f" NO_SE_ESCRIBEN={len(c.rechazados)}" if c.rechazados else "")
              + (f" lote={c.lote} en {tarda:.2f} s" if c.lote else ""), flush=True)
        if escribe and filas:
            await espera(PAUSA_S)
    for (tabla, symbol), n in sorted(suma.filas.items()):
        print(f"{tabla} {symbol}\t{'repuestas' if escribe else 'repondria'}={n}")
    print(f"{'repuestas' if escribe else 'repondria'}: {suma.filas.total()} filas en {puestos} lotes; ya_estaban={suma.estaban} "
          f"sin_dato={suma.sin_dato}; resumenes diarios nuevos={suma.hechos}, identicos={suma.identicos}, completados={suma.completados}; sesiones "
          f"sin OI que se llenan={suma.sesiones}; huecos cerrados={suma.huecos}" + (f"; el lote mas largo, {peor:.2f} s" if escribe else ""))
    sin_escribir = [f"{que}: {por}" for que, por in suma.rechazados.items()] + [f"{x.tabla} {x.clave}: {x.fuente}" for x in vacios]
    for x in sin_escribir:
        print(f"NO SE ESCRIBE {x}")
    if sin_escribir:
        print(f"{len(sin_escribir)} dias sin escribir. Si se escribe algo mas viejo quedan en medio: el barrido horario los declarara hueco, y un "
              "hueco calla el OI de las sesiones que toca")
    return 3 if sin_escribir else 0  # los de la poda no son un fallo: el fichero se saco otro dia, y el borde avanza uno por dia


async def _deshace_historia(conn: asyncpg.Connection, lote: int, vivas: list[asyncpg.Record], *, escribe: bool) -> int:
    """El lote de repone-historia: fuera las barras que siguen como las puso y, a su sitio, lo que habia en cada resumen."""
    from app import daily_agg as d

    puestas = {(g["tabla"], *g["clave"].split("/")): lee_barras(date.fromisoformat(g["clave"].split("/")[1]), g["valor_nuevo"])
               for g in vivas if g["columna"] == "barras"}
    todas = {(t, s, ts): v for (t, s, _), barras in puestas.items() for ts, v in barras.items()}
    buckets = _por_serie(todas)
    # una sesion que lleno otro lote contando con estas barras se quedaria sin ellas: primero, ese
    if despues := await conn.fetch(
            "SELECT DISTINCT lote FROM reparacion_diaria WHERE tabla = 'daily_session_agg' AND columna = 'oi_close' AND lote <> $1 "
            "AND fuente = $3 AND deshecha_en IS NULL AND clave = ANY($2::text[]) ORDER BY 1 DESC", lote, list(_sesiones(buckets)), SESION_LLENA):
        raise Para(3, "antes hay que deshacer, en este orden: " + ", ".join(f"lote {p['lote']}" for p in despues)
                      + " (llenaron una sesion con barras de este)")
    hay = await _tiene(conn, buckets)
    vuelven, cambiadas, ya_no = [], [], []
    for (tabla, symbol, ts), valores in todas.items():
        fila = hay[tabla, symbol].get(ts)
        (ya_no if fila is None else vuelven if fila == valores else cambiadas).append((tabla, symbol, ts))
    siguen = {(t, f"{s}/{ts.date()}") for t, s, ts in cambiadas}
    quietas = _por_serie(cambiadas)
    siguen |= {("open_interest_daily", k) for k in _dias(quietas)} | {("daily_session_agg", k) for k in _sesiones(quietas)}

    guardado: dict[tuple[str, str], dict[str, tuple[Any, Any]]] = defaultdict(dict)
    for g in vivas:
        if g["tabla"] not in TABLAS:
            guardado[g["tabla"], g["clave"]][g["columna"]] = tuple(
                None if g[v] is None else rd.valor(g["columna"], g[v]) for v in ("valor_viejo", "valor_nuevo"))
    ahora = {"open_interest_daily": await _dias_guardados(conn, [k for t, k in guardado if t == "open_interest_daily"], bloquea=escribe),
             "daily_session_agg": await _sesiones_guardadas(conn, [k for t, k in guardado if t == "daily_session_agg"], bloquea=escribe)}
    borrar, poner = [], []
    for (tabla, clave), columnas in guardado.items():
        fila = ahora[tabla].get(clave)
        if fila is None or any(fila[c] != nuevo for c, (_, nuevo) in columnas.items() if c != "built_at"):
            siguen.add((tabla, clave))
        elif (tabla, clave) in siguen:
            continue
        elif tabla == "open_interest_daily" and columnas["samples"][0] is None:
            borrar.append(clave)
        else:
            poner += [Cambio(0, tabla, clave, c, viejo, None, "") for c, (viejo, _) in columnas.items()]
    otros = sorted((t, k) for t, k in siguen if t not in TABLAS)
    reabiertos = 0
    if escribe:
        for tabla in TABLAS:
            suyas = [(ts, s, *todas[t, s, ts]) for t, s, ts in vuelven if t == tabla]
            if suyas and len(await _escritor(tabla).quita(conn, suyas)) != len(suyas):
                raise Para(1, f"{tabla}: alguna fila cambio mientras se deshacia; repite")
        await d.quita_open_interest_daily(conn, borrar)
        await rd._pon(conn, poner, "viejo")
        reabiertos = await _reabre_huecos(conn, _por_serie(vuelven + ya_no), de_lote=lote)
        await rd._marca_deshechas(conn, lote, [(g["tabla"], g["clave"], g["columna"]) for g in vivas
                                               if (g["tabla"], g["clave"]) not in siguen])
    _cuenta("quitadas" if escribe else "quitaria", _por_serie(vuelven), quietas, "cambiadas_despues")
    for tabla, clave in otros[:rd.MAX_CASOS]:
        print(f"se queda como esta {tabla} {clave}: ya no vale lo que puso el lote, o le queda alguna barra suya")
    print(f"{'quitadas' if escribe else 'quitaria'}: {len(vuelven)} filas; ya_no_estaban={len(ya_no)} no_se_quitan={len(cambiadas)}; "
          f"resumenes que vuelven={len({c.clave for c in poner if c.tabla == 'open_interest_daily'})} y se borran={len(borrar)}; sesiones que "
          f"vuelven={len({c.clave for c in poner if c.tabla == 'daily_session_agg'})}"
          + (f"; huecos de data_gap reabiertos: {reabiertos}" if escribe else ""))
    return 3 if cambiadas or otros else 0


# ----------------------------------------------------------------- la linea de ordenes


def _dia_utc(texto: str) -> date:
    try:
        return date.fromisoformat(texto)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{exc} (AAAA-MM-DD)") from None


def _cuantos(texto: str) -> int:
    if not re.fullmatch(r"[1-9]\d{0,3}", texto):
        raise argparse.ArgumentTypeError(f"no es un numero de 1 a 9999: {texto!r}")
    return int(texto)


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
    x = ordenes.add_parser("extrae-historia", allow_abbrev=False, help="lo mismo por dias enteros; no toca ninguna base")
    x.add_argument("--desde", type=_dia_utc, help="el dia UTC mas viejo, AAAA-MM-DD (entra); por omision, lo que la poda borraria hoy mas "
                   f"{MARGEN_PODA} dias")
    x.add_argument("--poda", type=_cuantos, default=PODA_DIAS, metavar="DIAS", help=f"HARD_DATA_RETENTION_DAYS de la base; por omision, {PODA_DIAS}")
    x.add_argument("--hasta", required=True, type=_dia_utc, help="el mas nuevo (entra): el primero que la tabla ya tiene a medias")
    x.add_argument("--publico", required=True, type=Path, metavar="CARPETA", help="donde estan los ficheros de las bolsas")
    x.add_argument("--baja", action="store_true", help="bajar a CARPETA los que falten")
    x.add_argument("--propias", required=True, type=Path, metavar="CARPETA", help="las barras que medimos: el espejo de agosto y el "
                   "archivo horario, con sus SHA256SUMS (la carpeta de prepara_reparacion.py)")
    x.add_argument("--sesiones", type=Path, metavar="CSV", help="COPY de daily_session_agg: session_date, symbol, oi_close")
    x.add_argument("--dias", type=Path, metavar="CSV", help="COPY de open_interest_daily: day, symbol, source, oi_close")
    x.add_argument("--tabla", action="append", choices=tuple(TABLAS), help="solo esta; por omision, las dos")
    x.add_argument("--salida", required=True, type=Path, metavar="CARPETA", help="una carpeta que no exista")
    ordenes_de_escribir = [
        ordenes.add_parser("repone", allow_abbrev=False, help="mira y, con --escribe, inserta lo que falta; o deshace un lote"),
        ordenes.add_parser("repone-historia", allow_abbrev=False, help="lo mismo por lotes de dias enteros")]
    for r in ordenes_de_escribir:
        r.add_argument("fichero", nargs="?", type=Path)
        r.add_argument("--sha256", help="huella del fichero")
        r.add_argument("--deshace", type=rd._lote, metavar="LOTE")
        r.add_argument("--escribe", action="store_true", help="escribir; sin el, solo muestra")
        r.add_argument("--dsn", default=None, help="por omision, la base de la configuracion (PG_*)")
    ordenes_de_escribir[1].add_argument("--lotes", type=_cuantos, metavar="N", help="parar despues de N lotes")
    args = p.parse_args(argv)
    if args.orden == "extrae-historia":
        borde = primer_dia(datetime.now(UTC).date(), args.poda)
        if args.desde is None:
            args.desde = borde
            print(f"--desde {borde}: la poda borra a los {args.poda} dias, y {MARGEN_PODA} de margen")
        if args.desde > args.hasta:
            x.error("--hasta no puede ser anterior a --desde")
        if args.hasta >= datetime.now(UTC).date() - timedelta(days=1):
            x.error("--hasta tiene que ser un dia cerrado, y el siguiente tambien: su ultima barra usa la foto de las 00:00")
        return args
    if args.orden == "repone-historia" and args.lotes is not None and args.deshace is not None:
        ordenes_de_escribir[1].error("--lotes va con el fichero")
    if args.orden != "extrae":
        r = ordenes_de_escribir[args.orden == "repone-historia"]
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
    from app.config import get_settings

    dsn, historia = args.dsn, args.orden == "repone-historia"
    barras = lee(args.fichero, args.sha256, dias_de if historia else barras_de) if args.fichero else []
    if dsn is None:
        dsn = get_settings().pg_dsn
    conn = await asyncpg.connect(dsn, server_settings={
        "timezone": "UTC", "statement_timeout": "300s", "lock_timeout": "3s",
        "idle_in_transaction_session_timeout": "60s", "application_name": "repone_oi"})
    try:
        if args.deshace is not None:
            return await deshace(conn, args.deshace, escribe=args.escribe)
        if historia:
            return await repone_historia(conn, barras, args.sha256, escribe=args.escribe, lotes=args.lotes,
                                         poda_dias=get_settings().HARD_DATA_RETENTION_DAYS)
        return await repone(conn, barras, args.sha256, escribe=args.escribe)
    finally:
        with contextlib.suppress(TimeoutError, *rd.SIN_CONEXION):  # si ya no hay conexion, cerrarla no es otro error
            await conn.close(timeout=10)


def main(argv: list[str] | None = None) -> int:
    args = argumentos(argv)
    nada = "PARA sin escribir nada" + (" de este lote" if args.orden == "repone-historia" else "")
    try:
        if args.orden in ("extrae", "extrae-historia"):
            return extrae(args) if args.orden == "extrae" else extrae_historia(args)
        return asyncio.run(corre(args))
    except Para as exc:
        print(f"PARA: {exc}" if exc.rc == 4 else f"{nada}: {exc}")
        return exc.rc
    except (asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
        print(f"{nada}: otra transaccion tiene alguna de estas filas (la pasada de daily dura minutos); repite")
        return 1
    except rd.SIN_CONEXION as exc:
        print(f"{nada}: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

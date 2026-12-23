"""T32-A · la tendencia de cada marco con velas cerradas: el estado, la hora del ultimo cambio y lo que se midio de ella.

DOS DEFINICIONES, dos lecturas. No son dos votos: ningun campo las junta y no hay nota por marco.
  D (desplazamiento)  z = ln(cierre / cierre de hace 20 velas) / (desviacion de los ultimos 50 retornos x raiz(20)).
                      sube si z > 1, baja si z < -1; si no, sin tendencia. Pide 51 cierres seguidos.
  E (estructura)      con los dos ultimos maximos y los dos ultimos minimos CONFIRMADOS (pivote de 3 velas a cada lado):
                      sube si los dos suben y el cierre no ha perdido el ultimo minimo; baja, al reves.
Son las del estudio T47 (investigacion/2026-12-trading12/tdivc, scripts/familias.py: tendencia_desplazamiento,
tendencia_estructura y giros), copiadas para que lo que se midio valga para lo que se sirve. Un CAMBIO es la primera
vela cuyo estado es el contrario del ultimo estado con signo; su hora es el cierre de esa vela, nunca la del extremo.

QUE ES UNA VELA CERRADA. Las de 3m y 9m salen de las de 1min, las de 15m a 8h de las de 5min y las de 1d, 3d y 9d de
las diarias (dia UTC). Todas arrancan en 2020-01-01T00:00Z, como se midio: la de 3 dias no se mueve con el dia que se
mira. Vale con el 90 % de sus piezas, la regla del estudio (en 3m, 9m, 15m, 3d y 9d eso son todas); con menos, no hay
vela, y no se rellena. La recien cerrada tiene GRACIA para que lleguen sus piezas: hasta entonces, si le falta alguna,
se sirve el estado de la anterior y `cerrada_hasta` lo dice.

LA MEMORIA (Lector). El estado vale hasta el siguiente cierre, pero ohlcv se reescribe (la ingesta repite los ultimos
40 minutos cada minuto; recupera_huecos y el barrido llegan mas atras). estructura_cerrada no guarda nada y relee
siempre; aqui, antes de servir lo guardado se compara la huella de las velas que lo hicieron (max, min, cierre y hora de
cada una) con la de ahora: si una cambio, falta o aparecio, se calcula de nuevo. La huella que se guarda sale de las
mismas sentencias que las velas: no puede ser de otras.
  La ruta mira en cada llamada las velas de los dos ultimos dias (COLA) y la ventana entera al cerrar cada vela del marco
  o cada hora, lo que antes llegue: releer la de 8h entera en cada llamada, unas 41.000 filas si su ultimo cambio es
  viejo, era casi todo el tiempo de la respuesta. Una vela de hace MAS de dos dias que se repara tarda en verse, como
  mucho, una hora (en 15m, un cuarto): `ventana_leida_at` dice, por marco, cuando se leyo entera por ultima vez. El
  registro (app/tendencia_registro.py) la mira entera en cada vuelta.
  De dos peticiones que se cruzan se queda en la memoria la que leyo DESPUES, acabe cuando acabe (Lector._guarda). El
  orden lo da la base: la foto (snapshot) con que cada sentencia vio las velas.

No lee filas de operaciones del dueno y no dice que hacer: describe lo que ya paso."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from functools import reduce
from operator import xor
from pathlib import Path
from typing import Any

import asyncpg
from fastapi import HTTPException

from app.config import WS_SYMBOL_MAP
from app.datos.ohlcv import finales

ORIGEN = datetime(2020, 1, 1, tzinfo=UTC)
MARCOS: dict[str, tuple[int, str]] = {  # minutos de la vela, y de que velas guardadas sale
    "3m": (3, "1min"), "9m": (9, "1min"),
    "15m": (15, "5min"), "1h": (60, "5min"), "4h": (240, "5min"), "8h": (480, "5min"),
    "1d": (1440, "daily"), "3d": (4320, "daily"), "9d": (12960, "daily"),
}
BASE_MIN = {"1min": 1, "5min": 5, "daily": 1440}
PIEZA = {"1min": "de 1 minuto", "5min": "de 5 minutos", "daily": "diarias"}
MINIMO_PIEZAS = 0.9
GRACIA = timedelta(seconds=180)  # la edad a la que el latido de la ingesta de 1 min ya es viejo (app/db.py, ohlcv_1m)
K = 3  # velas a cada lado de un pivote
N, S = 20, 50  # D: velas del desplazamiento y retornos de su desviacion
CIERRES_D = S + 1
# Velas que se miran: 120 de cambios y las 51 que D necesita antes. Si ahi no esta el ultimo cambio se mira mas atras:
# un cambio visto en la ventana es el mismo que se veria con toda la historia (el estado de una vela no depende de lo
# que hay antes de sus pivotes confirmados o de sus 51 cierres).
VENTANA, AMPLIA, TOPE = 171, 4, 2736
COLA = timedelta(days=2)
MEDIDO = json.loads(Path(__file__).with_name("tendencia_medido.json").read_text(encoding="utf-8"))
NOMBRE = {1: "sube", 0: "sin_tendencia", -1: "baja"}

DEFINICIONES = {
    "D": {
        "nombre": "desplazamiento",
        "texto": "Sube si en 20 velas cerradas el cierre se movió hacia arriba más de lo normal en 20 velas (una desviación, "
                 "calculada con las 50 últimas); baja si se movió hacia abajo; si no, sin tendencia.",
    },
    "E": {
        "nombre": "máximos y mínimos",
        "texto": "Sube si los dos últimos máximos y los dos últimos mínimos confirmados son cada vez más altos y el cierre no ha "
                 "perdido el último mínimo; baja si son cada vez más bajos y no ha superado el último máximo; si no, sin tendencia. "
                 "Un máximo o un mínimo se confirma tres velas después.",
    },
}
AVISO = ("Son dos lecturas distintas de lo que ya pasó, cada una con lo que se midió de ella. No dicen qué hará el precio. "
         "La hora de un cambio es la del cierre de la vela en que se supo, no la del máximo o el mínimo.")
METODO_LECTURA = ("ventana_leida_at es la hora en que se leyeron por última vez todas las velas de ese marco: una vela de hace más de dos "
                  "días que se repare después se ve en la siguiente lectura entera, como mucho una hora más tarde (en 15m, un cuarto de hora).")


# ------------------------------------------------------------------------------------------------ funciones puras
@dataclass(frozen=True)
class Velas:
    """Rejilla seguida de velas de un marco, de la mas vieja a la ultima cerrada. None = no hay vela."""

    marco: str
    desde: datetime
    alto: list[float | None]
    bajo: list[float | None]
    cierre: list[float | None]
    piezas: list[int]
    en_gracia: bool = False  # la ultima cerrada aun espera piezas y se sirve la anterior

    @property
    def paso(self) -> timedelta:
        return timedelta(minutes=MARCOS[self.marco][0])

    def cierra(self, j: int) -> datetime:
        return self.desde + (j + 1) * self.paso


@dataclass(frozen=True)
class Cambio:
    j: int
    a: int  # +1 sube, -1 baja; el estado con signo anterior era el contrario
    extremo: float | None  # ultimo pivote confirmado del lado contrario al saberse el cambio
    extremo_j: int | None
    tras_hueco: bool  # entre el ultimo estado con signo y este hubo velas sin estado


@dataclass(frozen=True)
class Lectura:
    estados: list[int | None]
    cambios: list[Cambio]
    falta: str | None  # por que el ultimo estado es None
    falta_historia: bool = False  # se arregla mirando mas atras
    firme_desde: int | None = None  # desde esta vela, los cambios son los que se verian con toda la historia
    usa_desde: int = 0  # la primera vela que lee el estado de ahora: de ahi a la ultima, un hueco le importa


def piezas_de(marco: str) -> int:
    minutos, base = MARCOS[marco]
    return minutos // BASE_MIN[base]


def abre_la_que_corre(marco: str, ahora: datetime) -> datetime:
    """El limite cerrado en `ahora`: apertura de la vela en curso y cierre de la ultima cerrada."""
    paso = timedelta(minutes=MARCOS[marco][0])
    return ORIGEN + (ahora - ORIGEN) // paso * paso


def rejilla(marco: str, filas: Any, desde: datetime, hasta: datetime, ahora: datetime) -> Velas:
    """Las velas de [desde, hasta) con las filas agregadas (abre, piezas, alto, bajo, cierre), en cualquier orden."""
    paso = timedelta(minutes=MARCOS[marco][0])
    todas = piezas_de(marco)
    n = max((hasta - desde) // paso, 0)
    alto: list[float | None] = [None] * n
    bajo, cierre, piezas = list(alto), list(alto), [0] * n
    for abre, hay, h, lo, c in filas:
        i = (abre - desde) // paso
        if 0 <= i < n:
            piezas[i] = hay
            if hay >= MINIMO_PIEZAS * todas:
                alto[i], bajo[i], cierre[i] = h, lo, c
    en_gracia = n > 0 and piezas[-1] < todas and ahora - hasta < GRACIA
    if en_gracia:
        for x in (alto, bajo, cierre, piezas):
            x.pop()
    return Velas(marco, desde, alto, bajo, cierre, piezas, en_gracia)


def pivotes(x: list[float | None], signo: int = 1) -> list[int]:
    """Maximos fractales (minimos con signo=-1): mayor que las K velas anteriores y no menor que las K siguientes. El
    pivote de p solo EXISTE al cierre de p + K. Con una vela ausente en la ventana no hay pivote."""
    fuera = []
    for p in range(K, len(x) - K):
        w = x[p - K : p + K + 1]
        if None in w:
            continue
        w = [signo * y for y in w]  # type: ignore[operator]
        if w[K] > max(w[:K]) and w[K] >= max(w[K + 1 :]):
            fuera.append(p)
    return fuera


def estados_d(cierre: list[float | None]) -> list[int | None]:
    fuera: list[int | None] = [None] * len(cierre)
    x = [None if c is None else math.log(c) for c in cierre]
    seguidos = 0
    for j, y in enumerate(x):
        seguidos = 0 if y is None else seguidos + 1
        if seguidos < CIERRES_D:
            continue
        w: list[float] = x[j - S : j + 1]  # type: ignore[assignment]
        r = [b - a for a, b in zip(w, w[1:], strict=False)]
        media = sum(r) / S
        desv = math.sqrt(sum((q - media) ** 2 for q in r) / (S - 1))
        if desv == 0:  # precio clavado: no hay movimiento normal con que comparar
            continue
        z = (w[-1] - w[-1 - N]) / (desv * math.sqrt(N))
        fuera[j] = 1 if z > 1 else -1 if z < -1 else 0
    return fuera


def _confirmados(p: list[int], n: int) -> list[int]:
    """Por vela, cuantos pivotes de la lista estan ya confirmados a su cierre."""
    fuera, q = [], 0
    for j in range(n):
        while q < len(p) and p[q] + K <= j:
            q += 1
        fuera.append(q)
    return fuera


def estados_e(v: Velas, altos: list[int], bajos: list[int], ca: list[int], cb: list[int]) -> list[int | None]:
    fuera: list[int | None] = []
    for j, c in enumerate(v.cierre):
        if c is None or ca[j] < 2 or cb[j] < 2:
            fuera.append(None)
            continue
        h1, h2 = (v.alto[altos[ca[j] - i]] for i in (2, 1))
        l1, l2 = (v.bajo[bajos[cb[j] - i]] for i in (2, 1))
        fuera.append(1 if h2 > h1 and l2 > l1 and c >= l2 else -1 if h2 < h1 and l2 < l1 and c <= h2 else 0)  # type: ignore[operator]
    return fuera


def _cambios(v: Velas, estados: list[int | None], altos: list[int], bajos: list[int], ca: list[int], cb: list[int]) -> list[Cambio]:
    fuera, previo, hueco = [], None, False
    for j, e in enumerate(estados):
        if e is None:
            hueco = True
            continue
        if e == 0:
            continue
        if previo is not None and e != previo:
            pivote, cuantos, serie = (bajos, cb[j], v.bajo) if e > 0 else (altos, ca[j], v.alto)
            i = pivote[cuantos - 1] if cuantos else None
            fuera.append(Cambio(j, e, None if i is None else serie[i], i, hueco))
        previo, hueco = e, False
    return fuera


def _hora(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M")


def _falta_vela(v: Velas, j: int) -> str:
    base = MARCOS[v.marco][1]
    return (f"falta la vela de {_hora(v.cierra(j) - v.paso)} a {_hora(v.cierra(j))} UTC: hay {v.piezas[j]} de sus "
            f"{piezas_de(v.marco)} velas {PIEZA[base]}")


def _falta_d(v: Velas) -> tuple[str, bool]:
    n = len(v.cierre)
    malas = [j for j in range(max(0, n - CIERRES_D), n) if v.cierre[j] is None]
    primera = next((j for j, c in enumerate(v.cierre) if c is not None), n)
    if n < CIERRES_D or primera > n - CIERRES_D:
        return f"hay {sum(c is not None for c in v.cierre)} velas cerradas y hacen falta {CIERRES_D} seguidas", True
    if malas:
        vuelve = v.cierra(malas[-1] + CIERRES_D)
        return (f"{_falta_vela(v, malas[-1])}. Hacen falta {CIERRES_D} cierres seguidos y faltan {len(malas)}: si no se repone, "
                f"vuelve a haber dato el {_hora(vuelve)} UTC"), False
    return f"el precio no se movió en {S} velas: no hay movimiento normal con que comparar", False


def lee(v: Velas) -> dict[str, Lectura]:
    """Las dos lecturas de una rejilla. Nada de lo que dice de la vela j usa una vela posterior a j."""
    n = len(v.cierre)
    altos, bajos = pivotes(v.alto), pivotes(v.bajo, -1)
    ca, cb = _confirmados(altos, n), _confirmados(bajos, n)
    primera = next((j for j, c in enumerate(v.cierre) if c is not None), n)
    # D lee sus 51 cierres. E, desde el mas viejo de sus cuatro pivotes, con las K velas de antes que lo hacen pivote; si no
    # tiene los cuatro, los ha buscado en todo lo que hay.
    usa = {"D": max(n - CIERRES_D, primera),
           "E": min(altos[ca[-1] - 2], bajos[cb[-1] - 2]) - K if n and ca[-1] >= 2 and cb[-1] >= 2 else primera}
    fuera = {}
    for d, estados in (("D", estados_d(v.cierre)), ("E", estados_e(v, altos, bajos, ca, cb))):
        falta, historia = None, False
        if not n or estados[-1] is None:
            if not any(c is not None for c in v.cierre):
                falta, historia = "no hay ninguna vela cerrada en la ventana que se mira", True
            elif v.cierre[-1] is None:
                falta = _falta_vela(v, n - 1)
            elif d == "D":
                falta, historia = _falta_d(v)
            else:
                hay = sum(c is not None for c in v.cierre)
                falta, historia = (f"hay {ca[-1]} máximos y {cb[-1]} mínimos confirmados en {hay} velas cerradas y hacen "
                                   "falta 2 y 2"), True
        firme = next((j for j, e in enumerate(estados) if e and ca[j] and cb[j]), None)
        fuera[d] = Lectura(estados, _cambios(v, estados, altos, bajos, ca, cb), falta, historia, firme, usa[d])
    return fuera


# ------------------------------------------------------------------------------------------------ el lector
_VELAS = """
SELECT date_bin($3::interval, ts, '2020-01-01T00:00:00Z'::timestamptz) AS abre, count(*)::int AS piezas, max(high) AS alto,
       min(low) AS bajo, (array_agg(close ORDER BY ts DESC))[1] AS cierre,
       bit_xor(hash_record_extended(ROW(ts, high, low, close), 0)) AS huella, pg_current_snapshot() AS foto
FROM ohlcv
WHERE symbol=$1 AND interval=$2 AND ts >= $4 AND ts < $5
  AND ts = date_bin($6::interval, ts, '2020-01-01T00:00:00Z'::timestamptz)
GROUP BY 1
"""
# De una sola pasada para todos los marcos de una base: las ventanas se solapan (la de 8h contiene las otras), asi que se
# parte por sus limites y cada marco junta sus tramos.
_HUELLAS = """
SELECT width_bucket(ts, $5::timestamptz[]) AS tramo, count(*) AS piezas,
       bit_xor(hash_record_extended(ROW(ts, high, low, close), 0)) AS huella, pg_current_snapshot() AS foto
FROM ohlcv
WHERE symbol=$1 AND interval=$2 AND ts >= $3 AND ts < $4
  AND ts = date_bin($6::interval, ts, '2020-01-01T00:00:00Z'::timestamptz)
GROUP BY 1
"""
_HAY_ANTES = "SELECT EXISTS(SELECT 1 FROM ohlcv WHERE symbol=$1 AND interval=$2 AND ts < $3)"
_ULTIMO_APUNTADO = """
SELECT de, a, conocido_ts, cierre, extremo, extremo_ts
FROM (SELECT DISTINCT ON (conocido_ts) * FROM tendencia_giro
      WHERE symbol=$1 AND marco=$2 AND definicion=$3 AND conocido_ts <= $4
      ORDER BY conocido_ts DESC, version DESC) t
WHERE vale ORDER BY conocido_ts DESC LIMIT 1
"""


async def _dias(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> list[tuple]:
    """Los dias UTC cerrados y definitivos (la regla, en app/datos/ohlcv.py finales). Son una fila por dia: se leen todos.
    En segundos y no «1 day»: ese suma 23 o 25 horas el dia del cambio de hora de la sesion."""
    return [tuple(f) for f in await conn.fetch(
        f"""
        SELECT ts, high, low, close
        FROM (SELECT symbol,interval,ts,open,high,low,close,volume,buy_volume,delta FROM ohlcv {finales('$1', 'daily', '$2')}) ohlcv
        WHERE ts >= $3 AND ts + interval '86400 seconds' <= $2 AND ts = date_bin('1 day', ts, '2020-01-01T00:00:00Z'::timestamptz)
        ORDER BY ts
        """,
        symbol, ahora, ORIGEN)]


def _junta_huellas(filas: Any) -> tuple[int, int | None]:
    return sum(f["piezas"] for f in filas), reduce(xor, (f["huella"] for f in filas)) if filas else None


Foto = tuple[int, int]


def _fotos(sentencias: list[Any]) -> tuple[Foto, Foto] | None:
    """La foto mas vieja y la mas nueva de las sentencias de una lectura; None si no se sabe (alguna no trajo filas, o son
    las diarias). Cada transaccion que acaba sube el primer numero sin repartir (xmax) o deja una menos de las que corrian
    por debajo de el: el par ordena las fotos como se tomaron."""
    if not sentencias or not all(sentencias):
        return None
    fotos = [(xmax, -len(corren)) for _, xmax, corren in (filas[0]["foto"] for filas in sentencias)]
    return min(fotos), max(fotos)


def _junta_dias(marco: str, dias: list[tuple]) -> list[tuple]:
    paso = timedelta(minutes=MARCOS[marco][0])
    grupos: dict[datetime, list[tuple]] = {}
    for f in dias:
        grupos.setdefault(ORIGEN + (f[0] - ORIGEN) // paso * paso, []).append(f)
    return [(abre, len(g), max(x[1] for x in g), min(x[2] for x in g), max(g)[3]) for abre, g in grupos.items()]


@dataclass(frozen=True)
class Marco:
    """Lo calculado de un marco. `nueva` = esta llamada lo calculo (no salio de la memoria)."""

    velas: Velas
    lecturas: dict[str, Lectura]
    limite: datetime
    huella: Any
    cola_desde: datetime  # lo que se mira en cada llamada, y su huella
    cola: Any
    revisado: datetime | None  # la hora en que se miro la ventana entera; None = la proxima llamada la mira
    leida: datetime  # el corte de la llamada que la leyo entera: lo reparado antes de ese instante esta dentro
    fotos: tuple[Foto, Foto] | None  # entre que fotos de la base se leyo entera
    nueva: bool = True


@dataclass
class Lector:
    """El lector de /api/tendencia y de la pasada que apunta los cambios; cada uno tiene el suyo."""

    siempre_entera: bool = False  # mirar la ventana entera en cada llamada, y no solo la cola
    memoria: dict[tuple[str, str], Marco] = field(default_factory=dict)

    async def leer(self, conn: asyncpg.Connection, symbol: str, marcos: tuple[str, ...], ahora: datetime,
                   ventana: int = VENTANA) -> dict[str, Marco]:
        """Los marcos pedidos con un corte unico, `ahora`. Con una ventana mayor que la normal no se usa la memoria."""
        limites = {m: abre_la_que_corre(m, ahora) for m in marcos}
        dias = await _dias(conn, symbol, ahora) if any(MARCOS[m][1] == "daily" for m in marcos) else []
        de_los_dias = hash(tuple(dias))
        vivos, vistas = {}, {m: self.memoria.get((symbol, m)) for m in marcos}
        for m in marcos:
            r = vistas[m] if ventana == VENTANA else None
            if r and r.limite == limites[m] and not (r.velas.en_gracia and ahora - limites[m] >= GRACIA):
                vivos[m] = r
        hora = abre_la_que_corre("1h", ahora)
        # Si la cola ya es toda la ventana (las diarias, y la de 3m casi siempre), cada llamada la lee entera
        enteras = {m for m, r in vivos.items() if self.siempre_entera or r.revisado != hora or r.cola_desde == r.velas.desde}
        guardados = {m: r.velas.desde if m in enteras else r.cola_desde for m, r in vivos.items() if MARCOS[m][1] != "daily"}
        ahora_son, fotos = await self._huellas(conn, symbol, guardados, limites)
        fuera = {}
        for m in marcos:
            r = vivos.get(m)
            if r and (r.huella if m in enteras else r.cola) == ahora_son.get(m, de_los_dias):
                fuera[m] = replace(r, nueva=False)
                if m in enteras:
                    fuera[m] = replace(fuera[m], revisado=hora, leida=ahora, fotos=fotos.get(m))
                    self._guarda((symbol, m), r, fuera[m])
                continue
            fuera[m] = await self._calcula(conn, symbol, m, limites[m], ahora, ventana, dias, de_los_dias)
            if ventana == VENTANA:
                self._guarda((symbol, m), vistas[m], fuera[m])
        return fuera

    def _guarda(self, clave: tuple[str, str], vista: Marco | None, mia: Marco) -> None:
        """Guarda `mia` salvo que otra peticion haya dejado, mientras esta leia, algo leido despues. `vista` = lo que habia al
        empezar: si sigue ahi, es de antes. Si no se sabe cual leyo despues, o las lecturas se solapan (mirar mas atras son
        varias sentencias), se queda esta y la proxima llamada mira la ventana entera."""
        otra = self.memoria.get(clave)
        if otra is not None and otra is not vista:
            a, b = mia.fotos, otra.fotos
            if a is None or b is None:
                mia = replace(mia, revisado=None, fotos=None)
            elif a[0] < b[1]:
                if a[1] <= b[0]:
                    return
                mia = replace(mia, revisado=None, fotos=(min(a[0], b[0]), max(a[1], b[1])))
        self.memoria[clave] = mia

    async def _huellas(self, conn: asyncpg.Connection, symbol: str, desde: dict[str, datetime],
                       limites: dict[str, datetime]) -> tuple[dict[str, tuple[int, int | None]], dict[str, tuple[Foto, Foto] | None]]:
        fuera, fotos = {}, {}
        for base in ("1min", "5min"):
            ms = [m for m in desde if MARCOS[m][1] == base]
            if not ms:
                continue
            cortes = sorted({desde[m] for m in ms} | {limites[m] for m in ms})
            filas = await conn.fetch(_HUELLAS, symbol, base, cortes[0], cortes[-1], cortes, timedelta(minutes=BASE_MIN[base]))
            tramos = {f["tramo"]: f for f in filas}
            for m in ms:
                suyos = [tramos[k] for k in range(cortes.index(desde[m]) + 1, cortes.index(limites[m]) + 1) if k in tramos]
                fuera[m], fotos[m] = _junta_huellas(suyos), _fotos([filas])
        return fuera, fotos

    async def _calcula(self, conn: asyncpg.Connection, symbol: str, marco: str, limite: datetime, ahora: datetime,
                       ventana: int, dias: list[tuple], de_los_dias: int) -> Marco:
        minutos, base = MARCOS[marco]
        paso, sentencias, leido_desde = timedelta(minutes=minutos), [], limite
        while True:
            desde = max(limite - ventana * paso, ORIGEN)
            if base == "daily":
                cola_desde = desde
                huella: Any = de_los_dias
                cola: Any = huella
                filas = _junta_dias(marco, dias)
            else:
                sentencias.append(await conn.fetch(_VELAS, symbol, base, paso, desde, leido_desde, timedelta(minutes=BASE_MIN[base])))
                leido_desde, leidas = desde, [f for filas in sentencias for f in filas]
                filas = [tuple(f)[:5] for f in leidas]
                huella = _junta_huellas(leidas)
                cola_desde = max(desde, abre_la_que_corre(marco, limite - COLA))
                cola = _junta_huellas([f for f in leidas if f["abre"] >= cola_desde])
            v = rejilla(marco, filas, desde, limite, ahora)
            lecturas = lee(v)
            # Mas atras solo si sirve de algo: falta historia, o hay estado y no se ve su ultimo cambio con su extremo.
            corta = any(x.falta_historia or (x.falta is None and (not x.cambios or x.cambios[-1].extremo is None))
                        for x in lecturas.values())
            if corta and ventana < TOPE and (dias[0][0] < desde if base == "daily" and dias else
                                             await conn.fetchval(_HAY_ANTES, symbol, base, desde)):
                ventana *= AMPLIA
                continue
            return Marco(v, lecturas, limite, huella, cola_desde, cola, abre_la_que_corre("1h", ahora), ahora, _fotos(sentencias))


# ------------------------------------------------------------------------------------------------ la respuesta
def _iso(t: datetime | None) -> str | None:
    return None if t is None else t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _recorrido(a: int, cierre: float, extremo: float | None) -> dict[str, float | None]:
    """Lo que el precio llevaba andado desde el extremo: simple, y en logaritmo para compararlo con lo medido."""
    if extremo is None:
        return {"recorrido_pct": None, "recorrido_ln_pct": None}
    return {"recorrido_pct": round(100 * a * (cierre / extremo - 1), 2), "recorrido_ln_pct": round(100 * a * math.log(cierre / extremo), 2)}


async def _ultimo_cambio(conn: asyncpg.Connection, symbol: str, d: str, v: Velas, x: Lectura) -> dict[str, Any] | None:
    if x.cambios:
        c = x.cambios[-1]
        cierre = v.cierre[c.j]
        assert cierre is not None
        return {"de": NOMBRE[-c.a], "a": NOMBRE[c.a], "conocido_ts": _iso(v.cierra(c.j)), "cierre": cierre, "extremo": c.extremo,
                "extremo_ts": None if c.extremo_j is None else _iso(v.cierra(c.extremo_j) - v.paso),
                **_recorrido(c.a, cierre, c.extremo), "tras_hueco": c.tras_hueco, "fuente": "velas"}
    # Ni con TOPE velas: el registro, si su ultimo cambio va hacia el lado del ultimo estado con signo que se ve.
    hasta = v.cierra(len(v.cierre) - 1 if x.firme_desde is None else x.firme_desde)
    f = await conn.fetchrow(_ULTIMO_APUNTADO, symbol, v.marco, d, hasta)
    signo = next((e for e in reversed(x.estados) if e), None)
    if f is None or (signo is not None and NOMBRE[signo] != f["a"]):
        return None
    a = 1 if f["a"] == "sube" else -1
    return {"de": f["de"], "a": f["a"], "conocido_ts": _iso(f["conocido_ts"]), "cierre": f["cierre"], "extremo": f["extremo"],
            "extremo_ts": _iso(f["extremo_ts"]), **_recorrido(a, f["cierre"], f["extremo"]), "tras_hueco": None, "fuente": "registro"}


def _vela(v: Velas, j: int | None) -> dict[str, Any] | None:
    if j is None:
        return None
    return {"abre": _iso(v.cierra(j) - v.paso), "cierra": _iso(v.cierra(j)), "piezas": v.piezas[j], "de": piezas_de(v.marco)}


def _cuenta(v: Velas, desde: int) -> dict[str, Any]:
    """Las velas de `desde` a la ultima: cuantas hay, cuantas faltan, cuantas valen con piezas de menos y la ultima de cada."""
    todas, js = piezas_de(v.marco), range(desde, len(v.cierre))
    ausentes = [j for j in js if v.cierre[j] is None]
    incompletas = [j for j in js if v.cierre[j] is not None and v.piezas[j] < todas]
    return {
        "desde": _iso(v.cierra(desde) - v.paso) if js else None,
        "n": len(js) - len(ausentes),
        "ausentes": len(ausentes),
        "ultima_ausente": _vela(v, max(ausentes, default=None)),
        "incompletas": len(incompletas),
        "ultima_incompleta": _vela(v, max(incompletas, default=None)),
    }


async def _definicion(conn: asyncpg.Connection, symbol: str, d: str, m: Marco) -> dict[str, Any]:
    v, x = m.velas, m.lecturas[d]
    estado = x.estados[-1] if x.estados else None
    # Sin estado no hay ultimo cambio que dar: pudo haber otro en lo que falta.
    cambio = None if estado is None else await _ultimo_cambio(conn, symbol, d, v, x)
    sin_cambio = None
    if estado is not None and cambio is None:
        sin_cambio = f"en las {sum(c is not None for c in v.cierre)} velas cerradas que hay no se ve ningún cambio de tendencia"
    return {
        "estado": None if estado is None else NOMBRE[estado],
        "falta": x.falta,
        "velas_del_estado": _cuenta(v, x.usa_desde),
        "ultimo_cambio": cambio,
        "velas_desde_el_cambio": None if cambio is None else
        (v.cierra(len(v.cierre) - 1) - datetime.fromisoformat(cambio["conocido_ts"])) // v.paso,
        "falta_ultimo_cambio": sin_cambio,
        "medido": MEDIDO["definiciones"][d][v.marco],
    }


def marcos_pedidos(texto: str) -> tuple[str, ...]:
    pedidos = tuple(texto.split(","))
    if any(m not in MARCOS for m in pedidos) or len(set(pedidos)) != len(pedidos):
        raise HTTPException(status_code=422, detail=f"Marcos admitidos, sin repetir: {','.join(MARCOS)}")
    return pedidos


LECTOR = Lector()  # el de la ruta: una entrada por simbolo y marco


async def leer(conn: asyncpg.Connection, symbol: str, marcos: str, ahora: datetime, lector: Lector = LECTOR) -> dict[str, Any]:
    fuera = {}
    for marco, m in (await lector.leer(conn, symbol, marcos_pedidos(marcos), ahora)).items():
        v = m.velas
        ultima = next((j for j in range(len(v.cierre) - 1, -1, -1) if v.cierre[j] is not None), None)
        cerrada = None if ultima is None else v.cierra(ultima)
        primera = next((j for j, c in enumerate(v.cierre) if c is not None), len(v.cierre))
        fuera[marco] = {
            "cerrada_hasta": _iso(cerrada),
            "edad_s": None if cerrada is None else int((ahora - cerrada).total_seconds()),
            "fuente": f"ohlcv {MARCOS[marco][1]}",
            # Todo lo que se leyo, tambien para buscar el ultimo cambio. Lo que le importa a cada estado, en su velas_del_estado
            "ventana_leida": _cuenta(v, primera),
            "ventana_leida_at": _iso(m.leida),
            "D": await _definicion(conn, symbol, "D", m),
            "E": await _definicion(conn, symbol, "E", m),
        }
    return {
        "symbol": WS_SYMBOL_MAP[symbol],
        "generado": _iso(ahora),
        "aviso": AVISO,
        "metodo_lectura": METODO_LECTURA,
        "definiciones": DEFINICIONES,
        "medido_fuente": {"monedas": MEDIDO["monedas"], "tablas": MEDIDO["fuentes"]},
        "marcos": fuera,
    }

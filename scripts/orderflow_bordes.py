"""LR6: busca en lo guardado los minutos del order-flow que dicen 60 s justo antes de un corte declarado y los compara con el
historico publico de su venue. Hasta LR6 el servicio contaba los segundos con su reloj: si leia con retraso, el ultimo minuto
antes del corte salia entero sin las operaciones que se quedaron en el socket (LR2-N3).
Busca tambien los minutos huecos: 60 s y ni una operacion en ninguno de los activos de un venue, haya o no un corte detras.

USO (en 140, como scripts/orderflow_repone.py, del que toma las fuentes; sin --dsn, la base del servicio):
  .venv/bin/python scripts/orderflow_bordes.py [--dsn DSN] --desde 2026-12-04 --hasta 2026-12-06 [--venue binance_usdm ...] [--escribe]
  .venv/bin/python scripts/orderflow_bordes.py --dia 2026-11-23 [--venue binance_usdm ...] [--escribe]
  .venv/bin/python scripts/orderflow_bordes.py --lista FICHERO [--escribe]
  .venv/bin/python scripts/orderflow_bordes.py --todo --desde 2026-12-04 --hasta 2026-12-06 [--venue binance_usdm ...] [--escribe]

  --desde, --hasta  los cortes que empiezan en [desde, hasta), y los minutos huecos de ahi, en UTC
  --dia             ese dia entero y ninguno mas. Es la unica forma de escribir en un dia de SOLO_LISTA (2026-11-23): dentro
                    de un --desde/--hasta se lista y no se toca. Dice ademas, de cada minuto hueco que se queda como esta, por que
  --lista           esos minutos y ninguno mas (CIN-1): «venue<tab>AAAA-MM-DDTHH:MM», como la de orderflow_repone.py --lista, y de cada
                    uno los tres activos, haya o no un corte cerca. Se juzga como siempre, con su testigo hacia atras: un vecino corto que
                    no este en la lista se dice y no se toca. Escribirlo en la lista vale por pedir su dia por su nombre. Si el testigo no
                    esta en los ATRAS de antes se busca el minuto entero mas cercano, a los dos lados, hasta LEJOS minutos y dentro del mismo
                    fichero (CIN1-R); la salida dice a cuantos minutos esta. Sin ninguno, no se escribe
  --todo            todos los minutos de 60 s de [desde, hasta) contra el fichero de su dia, como se hace con OKX: los venues que
                    publican uno (orderflow_repone.CON_FICHERO)
  sin --escribe     lista lo que encuentra y no toca nada
  --escribe         de cada minuto corto, y solo de esos, baja `segundos` y declara su hueco (app.orderflow.rebaja_minuto). No
                    repone nada: eso es scripts/orderflow_repone.py, que ya vera el hueco.

COMO SE JUZGA. Se mira el minuto anterior al corte y, si no coincide con la fuente, el anterior a ese, hasta dar con uno que
coincide celda a celda y tiene operaciones: el testigo. Sin testigo en ATRAS minutos no se escribe ninguno: puede que la fuente
cuente otra cosa. Un minuto es corto si todo lo guardado cabe, celda a celda, en la fuente y a la fuente le sobran operaciones; se
oyo hasta la primera, en el orden de la fuente, que ya no cabe en las celdas guardadas, y esos son sus segundos. Si hay algo
guardado que la fuente no trae, no se toca y se dice. UN MINUTO HUECO no tiene nada guardado que comparar: si el de antes ya esta
repuesto desde el historico no puede hacer de testigo, y lo hace el propio minuto que publica la bolsa: con volumen, no se oyo, y
baja; con volumen 0 no opero nadie, y se queda como esta. Un minuto repuesto desde el historico no se mira. Uno que la fuente no prueba que haya dado entero (LR8-D: le falta un numero de
operacion, o no suma lo que publica su vela) queda sin comparar, con su motivo: no es corto, ni hueco, ni testigo.

UN MINUTO SIN CELDAS (CIN1-R). Las celdas duran 30 dias; su total por lado (orderflow_minuto), 400. Un minuto podado se compara por ese total: compra
y venta, en base y en USD, y el numero de operaciones (en OKX solo el volumen). Es corto si la fuente trae mas en algun lado y menos en
ninguno; si lo guardado es mas en alguno no se toca, y se dicen las dos cifras. Sin fila tampoco en orderflow_minuto, y con operaciones en la
fuente, se perdio entero: 0 s. Sus segundos son los de la primera operacion que falta si lo que falta es un trozo seguido de la fuente que
suma exactamente la diferencia; si no se puede probar, 0. El motivo del hueco dice que se juzgo por su total. Si a un minuto le quedan celdas
manda lo de siempre, y se decide una vez: las celdas y el total se leen en la misma sentencia. De una hora que orderflow_minuto no tiene
sumada solo se sabe el numero de operaciones de su cobertura: se lista y no se escribe.

UN MINUTO SIN FILA (--lista y --todo). Hasta el 2026-11-21 18:00Z el servicio solo escribia la fila de los cortos, y quien lee toma por
entero el que no tiene fila ni hueco. Si es corto se le pone la fila y el hueco de un corte (app.orderflow.declara_sin_fila), y la
reposicion ya lo ve. Si es entero se queda como esta. Se juzga entre la primera y la ultima celda guardada de su venue y, ya podadas,
desde su primer minuto de orderflow_minuto, en las horas que esa tabla tiene sumadas. Antes no se juzga ninguno.

LA COPIA. Con --lista y --todo, lo que se baja se guarda antes de TODOS los venues, y se deshace como lo de OKX.

OKX SE COMPARA POR EL VOLUMEN (orderflow_repone.SIN_CUENTA): su fichero diario no cuenta las operaciones como el vivo. Se miran TODOS
los minutos de 60 s oidos en vivo de [desde, hasta), no solo los de un borde: el que tiene celdas con menos volumen que el fichero es
corto. El testigo es otro minuto del mismo fichero con el volumen exacto. Con --escribe se guarda antes una copia, como la de la
reposicion y en su carpeta, y se deshace igual: scripts/orderflow_repone.py --deshace <copia> --escribe.

Salida: 0 todo comparado; 1 algo guardado no esta en su fuente, o no hay testigo; 2 nada de eso, pero la fuente no pudo dar algun
minuto (el fichero de un dia sale al siguiente). La ultima linea lleva la cuenta.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import orderflow_repone as R  # noqa: E402

from app import orderflow as OF  # noqa: E402

ATRAS = 5  # minutos hacia atras, contando el del borde, en los que se busca el testigo
LEJOS = 30  # con --lista, si no esta ahi: hasta donde, a los dos lados
SOLO_LISTA = frozenset({date(2026, 11, 23)})  # decision del operador (2026-12-23): solo se escribe si se pide por su nombre (--dia)
# El primer minuto de cada hueco que declaro el servicio por la conexion, y el de antes si dice 60. Los repuestos, no.
BORDES_SQL = """
SELECT DISTINCT c.venue, c.symbol, c.ts
  FROM data_gap g
  JOIN orderflow_cobertura c ON c.symbol = g.symbol AND c.venue = g.exchange AND c.ts = g.start_ts - interval '1 minute'
 WHERE g.feed = 'orderflow' AND g.detection_source = 'app.orderflow' AND g.evidence_type IN ('disconnect', 'collector_outage')
   AND g.exchange = ANY($1::text[]) AND g.start_ts >= $2 AND g.start_ts < $3 AND c.segundos = 60 AND c.definitivo
 ORDER BY 1, 2, 3"""
REPUESTO = """EXISTS (
         SELECT 1 FROM data_gap r WHERE r.feed = 'orderflow' AND r.exchange = c.venue AND r.symbol = c.symbol
                                    AND r.start_ts <= c.ts AND r.end_ts > c.ts AND r.recovery_metadata ? 'repone')"""
# Ni una operacion en todo el venue y algun activo que dice 60 s. Un activo suelto sin operaciones es que estaba quieto. Lo
# repuesto no cuenta: que se haya repuesto uno de los tres no esconde a los otros dos.
VACIOS_SQL = f"""
WITH m AS (SELECT venue, ts FROM orderflow_cobertura
            WHERE symbol = ANY($4::text[]) AND venue = ANY($1::text[]) AND ts >= $2 AND ts < $3
            GROUP BY 1, 2 HAVING bool_or(segundos = 60 AND operaciones = 0 AND definitivo)),
     c AS (SELECT c.venue, c.symbol, c.ts, c.segundos = 60 AND c.definitivo AS entero, c.operaciones
             FROM m JOIN orderflow_cobertura c ON c.symbol = ANY($4::text[]) AND c.ts = m.ts AND c.venue = m.venue
            WHERE NOT {REPUESTO}),
     v AS (SELECT venue, ts FROM c GROUP BY 1, 2 HAVING sum(operaciones) = 0)
SELECT venue, symbol, ts FROM c JOIN v USING (venue, ts) WHERE entero ORDER BY 1, 2, 3"""
MINUTO_SQL = f"""
SELECT c.segundos, c.operaciones, {REPUESTO} AS repuesto
  FROM orderflow_cobertura c WHERE c.symbol = $1 AND c.ts = $2 AND c.venue = $3 AND c.definitivo"""

# Los que dicen 60 s oidos en vivo, haya o no un corte detras.
ENTEROS_SQL = f"""
SELECT c.ts, c.operaciones FROM orderflow_cobertura c
 WHERE c.symbol = $1 AND c.venue = $2 AND c.ts >= $3 AND c.ts < $4 AND c.segundos = 60 AND c.definitivo AND NOT {REPUESTO} ORDER BY 1"""

# CIN-1: los que se toman por enteros, con fila de 60 s o sin fila ni hueco. Entre la primera y la ultima celda del venue: antes no se sabe, y lo
# de despues lo declara el servicio al volver. CIN1-R: y los de una hora sumada en orderflow_minuto, desde el primero que tiene de el.
# $1 activo, $2 venue, [$3, $4).
TODOS_SQL = f"""
WITH suyas AS MATERIALIZED (SELECT min(ts) AS primera, max(ts) AS ultima FROM orderflow_celda WHERE symbol = $1 AND venue = $2),
     sumados AS MATERIALIZED (SELECT min(ts) AS primero FROM orderflow_minuto WHERE symbol = $1 AND venue = $2)
{ENTEROS_SQL.strip().removesuffix("ORDER BY 1").replace("c.operaciones FROM", "c.operaciones, true AS fila FROM")}
UNION ALL
SELECT m.ts, (SELECT coalesce(sum(d.compras + d.ventas), 0) FROM orderflow_celda d WHERE d.symbol = $1 AND d.ts = m.ts AND d.venue = $2), false
  FROM suyas s, sumados u, generate_series($3::timestamptz, $4::timestamptz - interval '1 minute', interval '1 minute') AS m(ts)
 WHERE (m.ts BETWEEN s.primera AND s.ultima
        OR m.ts >= u.primero AND EXISTS (SELECT 1 FROM orderflow_minuto_hecha h WHERE h.symbol = $1 AND h.ts = date_trunc('hour', m.ts, 'UTC')))
   AND {R.SIN_FILA.format(activo="$1::text", venue="$2::text", ts="m.ts")} ORDER BY 1"""


@dataclass
class Juicio:
    """Lo que sale de un minuto. `que`: igual, corto, vacio (cero operaciones en los dos), distinto, pendiente, ya (no dice 60 s),
    repuesto o aparte (de OKX, sin celdas). `hueco`: corto sin nada guardado, y la bolsa publica volumen."""
    que: str
    segundos: int = 60
    texto: str = ""
    sin_celdas: bool = False
    hueco: bool = False
    fila: bool = True            # False: no tenia fila de cobertura, y sus celdas suman `guardadas` operaciones
    guardadas: int = 0           # operaciones guardadas: las de sus celdas o las de su total


def _caben(ops: Iterable[OF.Op], filas: list, paso: Decimal, minuto: datetime, cuenta: bool = True) -> tuple[int, int]:
    """(cuantas operaciones de la fuente, en orden, caben en las celdas guardadas; el segundo de la primera que no). Sin `cuenta`, solo por el volumen."""
    libre = {Decimal(f["nivel"]): [f["compra_base"], f["venta_base"], f["compra_usd"], f["venta_usd"], f["compras"], f["ventas"]]
             for f in filas}
    n = 0
    for op in ops:
        c, k = libre.get(OF.nivel_de(op.precio, paso)), 0 if op.compra else 1
        if c is None or c[k] < op.base or c[k + 2] < op.usd or cuenta and c[k + 4] < 1:
            return n, min(59, op.ts_ms // 1000 - int(minuto.timestamp()))
        c[k], c[k + 2], c[k + 4], n = c[k] - op.base, c[k + 2] - op.usd, c[k + 4] - 1, n + 1
    return n, 59


SALTA = timedelta(minutes=10)     # volver a abrir el fichero y llegar hasta el minuto cuesta menos que interpretar esto


def _por_tramos(grupo: list[datetime]) -> Iterator[list[datetime]]:
    """CER-1 · los minutos de un dia, juntos solo si entre uno y el siguiente hay SALTA o menos. De un fichero con indice (DiasUsdm._ops) lo de
    en medio se salta sin entenderlo; leido seguido, de dos minutos sueltos se interpretaba todo el dia. Medido con el de ETH del
    2026-12-19 (1,07 millones de operaciones) y seis minutos sueltos: 32,7 s de procesador antes y 6,5 asi, con lo mismo leido."""
    a = 0
    for i in range(1, len(grupo)):
        if grupo[i] - grupo[i - 1] > SALTA:
            yield grupo[a:i]
            a = i
    yield grupo[a:]


def _de_la_fuente(red: Any, dias: R.DiasUsdm, venue: str, activo: str, minutos: list[datetime], paso: Decimal,
                  ahora: datetime, fichero: bool = False) -> Iterator[tuple[datetime, R.Acum, list[OF.Op]]]:
    """Los minutos pedidos, con sus operaciones en orden. De un fichero diario se lee cada dia una vez; de una API, minuto a minuto.
    `fichero`: del fichero diario, aunque la API de su venue tambien los tenga."""
    api = not fichero and venue not in R.URL_BYBIT and venue not in R.SIN_CUENTA and (venue != "binance_usdm" or minutos[0] >= ahora - R.API_USDM)
    quiere = set(minutos)
    # El de Bybit no tiene indice, y cada lectura lo vuelve a bajar: ese dia, de una vez
    grupos = [[m] for m in minutos] if api else R._por_dias(minutos, venue)
    for grupo in grupos if api or venue in R.URL_BYBIT else (t for g in grupos for t in _por_tramos(g)):
        suyas: dict[int, list[OF.Op]] = {int(m.timestamp()): [] for m in grupo}

        def anota(ops: Iterable[OF.Op | R.Nota], suyas: dict[int, list[OF.Op]] = suyas) -> Iterator[OF.Op | R.Nota]:
            for op in ops:
                if not isinstance(op, R.Nota) and (de := suyas.get(op.ts_ms // 60_000 * 60)) is not None:
                    de.append(op)
                yield op

        a, b = grupo[0], grupo[-1] + R.MINUTO
        lee = R.del_fichero(venue, dias) if fichero else R.fuente_de(venue, a if api else minutos[0], ahora, dias)       # la que tiene ese minuto
        ops = anota(lee(red, venue, activo, R._ms(a), R._ms(b)))
        for s, acc in R.por_minuto(ops, int(a.timestamp()), int(b.timestamp()), paso, Decimal("Infinity"), venue):
            m = datetime.fromtimestamp(s, UTC)
            if m in quiere:
                vistos: set[str] = set()
                yield m, acc, [op for op in suyas.pop(s) if op.id in acc.ids and not (op.id in vistos or vistos.add(op.id))]


def juzga(acc: R.Acum, ops: list[OF.Op], filas: list, guardadas: int, paso: Decimal, minuto: datetime) -> Juicio:
    if not filas and guardadas:                              # sus celdas ya se podaron
        if acc.ops == guardadas:
            return Juicio("igual", sin_celdas=True, texto=f"{guardadas} operaciones en los dos (solo la cuenta: ya no tiene celdas)")
        if acc.ops < guardadas:
            return Juicio("distinto", sin_celdas=True, texto=f"{guardadas} operaciones guardadas y {acc.ops} en la fuente")
        seg = min(59, ops[guardadas].ts_ms // 1000 - int(minuto.timestamp()))
        return Juicio("corto", seg, f"{guardadas} de las {acc.ops} operaciones (solo la cuenta: ya no tiene celdas)", True)
    if R._cuadra(acc, filas) is None:
        return Juicio("igual" if acc.ops else "vacio", texto=f"{acc.ops} operaciones, celda a celda")
    if motivo := R._contiene(acc, filas):
        return Juicio("distinto", texto=f"hay algo guardado que la fuente no trae: {motivo}")
    n, seg = _caben(ops, filas, paso, minuto)
    if not filas:
        volumen = sum((op.base for op in ops), Decimal(0))
        return Juicio("corto", seg, f"0 de las {acc.ops} operaciones de la fuente (volumen {volumen.normalize():f})",
                      hueco=volumen > 0)
    en_orden = "" if n == guardadas else f"; las primeras {n}, seguidas"
    return Juicio("corto", seg, f"{guardadas} de las {acc.ops} operaciones de la fuente{en_orden}")


def juzga_total(acc: R.Acum, g: R.Guardado, minuto: datetime, venue: str) -> Juicio:
    """CIN1-R · un minuto que ya no tiene celdas, por su total de orderflow_minuto."""
    mas, menos, texto = R.compara_total(acc, g.total, venue)
    if menos:
        return Juicio("distinto", texto=f"lo guardado es mas que la fuente en algun lado: {texto} (por su total: ya no tiene celdas)")
    if not mas:
        return Juicio("igual" if acc.ops else "vacio", texto=f"{texto} (por su total: ya no tiene celdas)")
    if not any(g.total):
        return Juicio("corto", 0, f"nada guardado, y la fuente trae {acc.ops} operaciones ({texto}); juzgado por su total, sin celdas", hueco=True)
    trozos = R.trozos_que_faltan(acc, g.total, venue)
    seg = min((min(59, acc.seguidas[i].ts_ms // 1000 - int(minuto.timestamp())) for i, _ in trozos), default=0)
    return Juicio("corto", seg, f"{texto}; juzgado por su total, sin celdas" + (
        "" if trozos else ": lo que falta no es un trozo seguido, y no se sabe hasta cuando se oyo"))


def juzga_volumen(acc: R.Acum, ops: list[OF.Op], filas: list, guardadas: int, paso: Decimal, minuto: datetime, venue: str) -> Juicio:
    """El juicio de un minuto de SIN_CUENTA: lo unico comparable es el volumen de cada celda, nunca la cuenta de operaciones."""
    if not filas and guardadas:
        return Juicio("aparte", texto="ya no tiene celdas, y su cuenta no se puede comparar", sin_celdas=True)
    if R._cuadra_volumen(acc, filas):
        return Juicio("igual" if acc.ops else "vacio")
    if motivo := R._contiene(acc, filas, venue):
        return Juicio("distinto", texto=f"hay volumen guardado que la fuente no trae: {motivo}")
    _, seg = _caben(ops, filas, paso, minuto, cuenta=False)
    hay = {Decimal(f["nivel"]): [f["compra_base"], f["venta_base"], f["compra_usd"], f["venta_usd"]] for f in filas}
    cortas = sum(hay.get(n) != x[:4] for n, x in acc.celdas.items())
    falta = sum(x[2] + x[3] for x in acc.celdas.values()) - sum(x[2] + x[3] for x in hay.values())
    return Juicio("corto", seg, f"{cortas} de los {len(acc.celdas)} niveles de su fichero con menos volumen, {falta:.0f} USD en total")


async def _entero(db: Any, red: Any, venue: str, pasos: dict[str, Decimal], desde: datetime, hasta: datetime, ahora: datetime, *,
                  escribe: bool, dia: date | None, copias: Path | None, cuenta: Counter, log: Callable[[str], None], todo: bool = False) -> None:
    """Todos los minutos de 60 s de un venue oidos en vivo, un dia de fichero cada vez: los de SIN_CUENTA, por el volumen de cada celda.
    `todo`: los de cualquiera de CON_FICHERO, y ademas los que no tienen fila."""
    bajar: dict[str, dict[datetime, Juicio]] = {}
    if todo:                                                 # uno que aun esta abierto no se mira
        hasta = min(hasta, _cerrados(ahora))
    with contextlib.closing(R.dias_de(venue, ahora)) as dias:
        for activo in sorted(OF.ACTIVOS):
            filas = await db.fetch(TODOS_SQL if todo else ENTEROS_SQL, activo, venue, desde, hasta)
            guardado, sin_fila = {f["ts"]: f["operaciones"] for f in filas}, {f["ts"] for f in filas if todo and not f["fila"]}
            for grupo in R._por_dias(list(guardado), venue):
                hechos: dict[datetime, Juicio] = {}
                resto = Juicio("pendiente", texto="la fuente no llega a ese minuto")
                try:
                    for m, acc, ops in _de_la_fuente(red, dias, venue, activo, grupo, pasos[activo], ahora, fichero=True):
                        g = await R.guardado_de(db, venue, activo, m)
                        hechos[m] = _juicio(acc, ops, g, guardado[m], pasos[activo], m, venue)
                        hechos[m].fila = m not in sin_fila
                except R.Pendiente as p:
                    resto = Juicio("pendiente", texto=str(p))
                except (R.Invalido, RuntimeError) as e:
                    resto = Juicio("distinto", texto=f"la fuente no vale: {e}")
                cortos = _dice_okx(venue, activo, R._dia_de(grupo[0], venue), {m: hechos.get(m, resto) for m in grupo}, escribe, dia,
                                   cuenta, log)
                bajar.setdefault(activo, {}).update(cortos)
    if escribe:
        await _baja(db, venue, bajar, copias, cuenta, log)


def _juicio(acc: R.Acum, ops: list[OF.Op], g: R.Guardado, guardadas: int, paso: Decimal, m: datetime, venue: str) -> Juicio:
    if acc.sin_probar:
        ya_no = "fills-history ya no da ninguna operacion de ese minuto; no se juzga ni se toca. " if venue == "bitget_usdt" and not acc.ops else ""
        return Juicio("pendiente", texto=f"{ya_no}sin probar que la fuente lo de entero: {acc.sin_probar}")
    if g.total is not None:
        j, guardadas = juzga_total(acc, g, m, venue), g.operaciones()
    elif venue in R.SIN_CUENTA:
        j = juzga_volumen(acc, ops, g.filas, guardadas, paso, m, venue)
    else:
        j = juzga(acc, ops, g.filas, guardadas, paso, m)
    j.guardadas = guardadas
    return j


def _cerrados(ahora: datetime) -> datetime:
    """Donde acaban los minutos que el servicio ya dio por definitivos."""
    return (ahora - timedelta(seconds=OF.REESCRIBE_S)).replace(second=0, microsecond=0)


async def _escribe(db: Any, venue: str, activo: str, m: datetime, j: Juicio) -> bool:
    """El minuto corto, a sus segundos y con su hueco. Si no tenia fila, con la suya. False si cambio entre tanto."""
    motivo = f"orderflow: minuto con {j.segundos} s de 60 cubiertos por la conexion de {venue}, y no 60: tiene {j.texto}"
    if j.fila:
        return await OF.rebaja_minuto(db, venue, activo, int(m.timestamp()), 60, j.segundos, "disconnect", motivo)
    return await OF.declara_sin_fila(db, venue, activo, int(m.timestamp()), j.guardadas, j.segundos, "disconnect", motivo)


async def _baja(db: Any, venue: str, bajar: dict[str, dict[datetime, Juicio]], copias: Path | None, cuenta: Counter,
                log: Callable[[str], None]) -> None:
    """Los cortos de un venue, con su copia hecha antes de tocar el primero. Sin copia no se baja ninguno."""
    elegidos = {a: sorted(x) for a, x in bajar.items() if x}
    if not elegidos:
        return
    try:
        if copias is None:
            raise R.SinCopia(f"{venue}: no se ha dicho donde guardar la copia")
        guardada = await R._copia(db, copias, f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}", venue, elegidos, log, baja=True)
    except R.SinCopia as e:
        cuenta["fallidos"] += sum(map(len, elegidos.values()))
        log(f"NO se escribe: {e}")
        return
    for activo, ms in elegidos.items():
        for m in ms:
            j = bajar[activo][m]
            async with db.transaction():
                if hecho := await _escribe(db, venue, activo, m, j):
                    guardada[m.date()].apunta(activo, m, (await R._huellas(db, venue, [(activo, m)]))[activo, m], [])
            cuenta["bajados"] += hecho
            log(f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: "
                + ("bajado y declarado" if hecho else "no se toca: cambio entre tanto"))
    for c in guardada.values():
        c.cierra()


def _dice_okx(venue: str, activo: str, fichero: date, hechos: dict[datetime, Juicio], escribe: bool, dia: date | None, cuenta: Counter,
              log: Callable[[str], None]) -> dict[datetime, Juicio]:
    """Cuenta y dice los de un fichero: los iguales, en una linea; los que no se pudieron comparar, por motivo. Devuelve los que se bajan."""
    testigo = any(j.que == "igual" and not j.sin_celdas for j in hechos.values())
    cuantos = Counter(j.que for j in hechos.values())
    exactos = cuantos["igual"] + cuantos["vacio"]
    cuenta.update({"okx" if venue in R.SIN_CUENTA else "del_fichero": len(hechos)}, enteros=exactos, cortos=cuantos["corto"], pendientes=cuantos["pendiente"],
                  fallidos=cuantos["distinto"] + (0 if testigo else cuantos["corto"]))
    sin_fila = sum(not j.fila for j in hechos.values())
    log(f"{venue} {activo}, fichero del {fichero}: {len(hechos)} minutos de 60 s, {exactos} con el volumen exacto celda a celda, "
        f"{cuantos['corto']} cortos" + (f"; {sin_fila} no tienen fila de cobertura" if sin_fila else ""))
    bajan, motivos = {}, dict[tuple[str, str], list[datetime]]()
    for m, j in hechos.items():
        if j.que == "corto":
            texto = f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: CORTO, {j.segundos} s y no 60; {j.texto}"
            if not testigo:
                texto += ". Sin testigo (ningun minuto de ese fichero sale igual): no se escribe"
            elif j.sin_celdas:
                texto += ". Sin celdas no se escribe"
            elif m.date() in SOLO_LISTA and m.date() != dia:
                texto += f". Ese dia solo se lista: para escribir, --dia {m:%Y-%m-%d}"
            else:
                bajan[m] = j
            log(texto)
        elif j.que not in ("igual", "vacio"):
            motivos.setdefault((j.que, j.texto), []).append(m)
    for (que, texto), ms in motivos.items():
        log(f"{venue} {activo} {ms[0]:%Y-%m-%dT%H:%MZ}" + (f" .. {ms[-1]:%Y-%m-%dT%H:%MZ} ({len(ms)} minutos)" if len(ms) > 1 else "")
            + f": {que}, {texto}")
    return bajan


async def busca(db: Any, red: Any, venues: Iterable[str], desde: datetime, hasta: datetime, *, escribe: bool,
                ahora: datetime | None = None, dia: date | None = None, copias: Path | None = None, log: Callable[[str], None] = print) -> Counter:
    """`dia`: el que se pidio por su nombre, unico de SOLO_LISTA en el que se escribe. `copias`: la carpeta de las de OKX."""
    venues = list(venues)
    de_okx, venues = [v for v in venues if v in R.SIN_CUENTA], [v for v in venues if v not in R.SIN_CUENTA]
    ahora, cuenta = ahora or datetime.now(UTC), Counter(bordes=0, enteros=0, cortos=0, bajados=0, pendientes=0, fallidos=0)
    pasos = {f["symbol"]: Decimal(f["paso"]) for f in await db.fetch(R.PASOS_SQL)}
    suyos: dict[tuple[str, str], list[datetime]] = {}
    huecos = await db.fetch(VACIOS_SQL, list(venues), desde, hasta, list(OF.ACTIVOS))
    por_decir = {tuple(f) for f in huecos if dia}
    for f in [*await db.fetch(BORDES_SQL, list(venues), desde, hasta), *huecos]:
        if f["ts"] not in (ya := suyos.setdefault((f["venue"], f["symbol"]), [])):
            ya.append(f["ts"])
    dias = R.DiasUsdm()
    try:
        for (venue, activo), bordes in sorted(suyos.items()):
            hechos: dict[datetime, Juicio] = {}
            for borde, cadena in await _cadenas(db, red, dias, venue, activo, bordes, pasos[activo], ahora, hechos):
                await _dice(db, venue, activo, borde, [(m, hechos[m]) for m in cadena], escribe, dia, cuenta, log)
                for m in reversed(cadena):                        # los cortos ya llevan su motivo en su linea
                    if (venue, activo, m) in por_decir and hechos[m].que != "corto":
                        log(f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: minuto hueco, se queda con sus 60 s: {_por_que(hechos[m])}")
    finally:
        dias.close()
    for venue in de_okx:
        await _entero(db, red, venue, pasos, desde, hasta, ahora, escribe=escribe, dia=dia, copias=copias, cuenta=cuenta, log=log)
    return cuenta


async def busca_todo(db: Any, red: Any, venues: Iterable[str], desde: datetime, hasta: datetime, *, escribe: bool, ahora: datetime | None = None,
                     copias: Path | None = None, log: Callable[[str], None] = print) -> Counter:
    """CIN-1: todos los minutos que se toman por enteros en [desde, hasta), contra el fichero de su dia."""
    ahora, cuenta = ahora or datetime.now(UTC), Counter(bordes=0, enteros=0, cortos=0, bajados=0, pendientes=0, fallidos=0)
    pasos = {f["symbol"]: Decimal(f["paso"]) for f in await db.fetch(R.PASOS_SQL)}
    for venue in venues:
        await _entero(db, red, venue, pasos, desde, hasta, ahora, escribe=escribe, dia=None, copias=copias, cuenta=cuenta, log=log, todo=True)
    return cuenta


async def busca_lista(db: Any, red: Any, lista: dict[str, list[datetime]], *, escribe: bool, ahora: datetime | None = None,
                      copias: Path | None = None, log: Callable[[str], None] = print) -> Counter:
    """CIN-1: esos minutos y ninguno mas, cada uno con su cadena hacia atras hasta el testigo, como los de un borde."""
    ahora, cuenta = ahora or datetime.now(UTC), Counter(bordes=0, enteros=0, cortos=0, bajados=0, pendientes=0, fallidos=0)
    pasos = {f["symbol"]: Decimal(f["paso"]) for f in await db.fetch(R.PASOS_SQL)}
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    for venue, pedidos in lista.items():
        bajar: dict[str, dict[datetime, Juicio]] = {}
        with contextlib.closing(R.dias_de(venue, ahora) if venue in R.CON_FICHERO else R.DiasUsdm()) as dias:
            for activo in sorted(OF.ACTIVOS):
                hechos: dict[datetime, Juicio] = {}
                fichero = set()
                if venue in R.CON_FICHERO:                   # de una vez lo que cada dia puede necesitar; el de hoy aun no ha salido
                    listados = [m for m in pedidos if venue in R.SIN_CUENTA or m < hoy]
                    fichero = {m - i * R.MINUTO for m in listados for i in range(ATRAS)
                               if R._dia_de(m - i * R.MINUTO, venue) == R._dia_de(m, venue)}
                    for grupo in R._por_dias(sorted(fichero), venue):
                        await _mira(db, red, dias, venue, activo, grupo, pasos[activo], ahora, hechos, todo=True, fichero=True)
                cadenas = await _cadenas(db, red, dias, venue, activo, pedidos, pasos[activo], ahora, hechos, todo=True)
                huerfanos = sorted({m for _, c in cadenas for m in c if m in pedidos and hechos[m].que == "corto" and not _con_testigo(hechos, m, c)})
                lejos = await _testigos_lejos(db, red, dias, venue, activo, pasos[activo], ahora, hechos, huerfanos, fichero)
                for borde, cadena in cadenas:
                    bajar.setdefault(activo, {}).update(
                        _dice_lista(venue, activo, borde, [(m, hechos[m]) for m in cadena], set(pedidos), lejos, cuenta, log))
        if escribe:
            await _baja(db, venue, bajar, copias, cuenta, log)
    return cuenta


def _con_testigo(hechos: dict[datetime, Juicio], m: datetime, cadena: list[datetime]) -> bool:
    ultimo = hechos[cadena[-1]]
    return ultimo.que == "igual" or hechos[m].hueco and ultimo.que == "repuesto"


async def _testigos_lejos(db: Any, red: Any, dias: R.DiasUsdm, venue: str, activo: str, paso: Decimal, ahora: datetime,
                          hechos: dict[datetime, Juicio], huerfanos: list[datetime], en_fichero: set[datetime]) -> dict[datetime, datetime]:
    """CIN1-R · {minuto corto sin testigo en su cadena: el minuto entero mas cercano, el de antes si hay dos}, a LEJOS minutos como mucho y del
    mismo dia de fichero. Un fichero se lee una vez, con todos; a una API se le pide de uno en uno, del mas cercano al mas lejano."""
    def a(m: datetime, d: int) -> list[datetime]:
        return [x for x in (m - d * R.MINUTO, m + d * R.MINUTO) if R._dia_de(x, venue) == R._dia_de(m, venue)]

    juntos = {x for m in huerfanos if m in en_fichero for d in range(1, LEJOS + 1) for x in a(m, d)} - hechos.keys()
    for grupo in R._por_dias(sorted(juntos), venue):
        await _mira(db, red, dias, venue, activo, grupo, paso, ahora, hechos, todo=True, fichero=True)
    out = {}
    for m in huerfanos:
        for d in range(1, LEJOS + 1):
            for x in a(m, d):
                if x not in hechos:
                    await _mira(db, red, dias, venue, activo, [x], paso, ahora, hechos, todo=True)
                if m not in out and hechos[x].que == "igual" and not hechos[x].sin_celdas:
                    out[m] = x
            if m in out:
                break
    return out


async def _cadenas(db: Any, red: Any, dias: R.DiasUsdm, venue: str, activo: str, bordes: Iterable[datetime], paso: Decimal, ahora: datetime,
                   hechos: dict[datetime, Juicio], todo: bool = False) -> list[tuple[datetime, list[datetime]]]:
    """De cada borde, los minutos mirados hacia atras hasta el primero que no es corto ni vacio; en orden. Lo que sale va a `hechos`."""
    cadenas = {b: [b] for b in sorted(bordes)}               # borde -> los minutos mirados, hacia atras
    faltan = list(cadenas)
    for vuelta in range(ATRAS):
        mirar = sorted({m for m in faltan if m not in hechos})
        await _mira(db, red, dias, venue, activo, mirar, paso, ahora, hechos, todo=todo)
        faltan = []
        for cadena in cadenas.values():
            if hechos[cadena[-1]].que in ("corto", "vacio") and vuelta < ATRAS - 1 and len(cadena) == vuelta + 1:
                cadena.append(cadena[-1] - R.MINUTO)
                faltan.append(cadena[-1])
        if not faltan:
            break
    # Un hueco que ya salio en la cadena de uno posterior no se mira otra vez por su cuenta.
    vistos: set[datetime] = set()
    propias = [b for b in reversed(cadenas) if b not in vistos and not vistos.update(cadenas[b])]
    return [(b, cadenas[b]) for b in reversed(propias)]


async def _mira(db: Any, red: Any, dias: R.DiasUsdm, venue: str, activo: str, minutos: list[datetime], paso: Decimal,
                ahora: datetime, hechos: dict[datetime, Juicio], todo: bool = False, fichero: bool = False) -> None:
    """`todo`: tambien los que se toman por enteros sin tener fila (TODOS_SQL)."""
    guardado: dict[datetime, int] = {}
    sin_fila: set[datetime] = set()
    for m in minutos:
        f = await db.fetchrow(MINUTO_SQL, activo, m, venue)
        if f is not None and f["repuesto"]:
            hechos[m] = Juicio("repuesto", texto="desde el historico")
        elif todo and m >= _cerrados(ahora):
            hechos[m] = Juicio("pendiente", texto="aun esta abierto: el servicio lo puede reescribir")
        elif todo and f is None and (g := await db.fetch(TODOS_SQL, activo, venue, m, m + R.MINUTO)):
            guardado[m] = g[0]["operaciones"]
            sin_fila.add(m)
        elif f is None or f["segundos"] < 60:
            hechos[m] = Juicio("ya", texto="no tiene 60 s oidos en vivo")
        else:
            guardado[m] = f["operaciones"]
        if m in guardado and (motivo_ya := R.aun_no(venue, m, ahora)):
            del guardado[m]
            hechos[m] = Juicio("pendiente", texto=motivo_ya)
    try:
        if guardado:
            fichero = fichero or venue in R.SIN_CUENTA
            for m, acc, ops in _de_la_fuente(red, dias, venue, activo, list(guardado), paso, ahora, fichero=fichero):
                g = await R.guardado_de(db, venue, activo, m)
                hechos[m] = _juicio(acc, ops, g, guardado[m], paso, m, venue)
                hechos[m].fila = m not in sin_fila
    except R.Pendiente as p:
        motivo = Juicio("pendiente", texto=str(p))
    except (R.Invalido, RuntimeError) as e:
        motivo = Juicio("distinto", texto=f"la fuente no vale: {e}")
    else:
        motivo = Juicio("pendiente", texto="la fuente no llega a ese minuto")
    for m in guardado:
        hechos.setdefault(m, motivo)


def _dice_lista(venue: str, activo: str, borde: datetime, cadena: list[tuple[datetime, Juicio]], pedidos: set[datetime],
                lejos: dict[datetime, datetime], cuenta: Counter, log: Callable[[str], None]) -> dict[datetime, Juicio]:
    """Cuenta y dice una cadena de --lista, con las reglas de _dice. `lejos`: los testigos de fuera de ella. Devuelve los que se bajan."""
    ultimo, bajan = cadena[-1][1], {}
    cortos = [(m, j) for m, j in cadena if j.que == "corto" and m in pedidos]
    cuenta["bordes"] += 1
    cuenta["cortos"] += len(cortos)
    solos = ultimo.que == "repuesto" and all(j.hueco for _, j in cortos)
    if cortos and all(m in lejos for m, _ in cortos):
        pass
    elif ultimo.que == "pendiente":
        cuenta["pendientes"] += 1
    elif ultimo.que == "distinto" or (cortos and ultimo.que != "igual" and not solos):
        cuenta["fallidos"] += 1
    elif not cortos:
        cuenta["enteros"] += ultimo.que in ("igual", "vacio")
    if not cortos:
        log(f"{venue} {activo} {borde:%Y-%m-%dT%H:%MZ}: {ultimo.que}" + (f", {ultimo.texto}" if ultimo.texto else ""))
    for m, j in reversed(cadena):
        if j.que != "corto":
            continue
        texto = (f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: CORTO, {j.segundos} s y no 60; {j.texto}"
                 + ("" if j.fila else ". No tiene fila de cobertura ni hueco"))
        if m not in pedidos:
            texto += ". No esta en la lista: no se toca"
        elif m not in lejos and ultimo.que != "igual" and not (j.hueco and ultimo.que == "repuesto"):
            texto += (f". Sin testigo ({cadena[-1][0]:%H:%MZ}: {ultimo.que}, {ultimo.texto}; y ningun minuto entero de su fichero a {LEJOS} minutos "
                      "o menos): no se escribe")
        elif j.sin_celdas or (m not in lejos and ultimo.sin_celdas and not j.hueco):
            texto += ". Sin celdas no se escribe"
        else:
            bajan[m] = j
            if testigo := lejos.get(m) or (cadena[-1][0] if ultimo.que == "igual" else None):
                texto += f". Testigo: {testigo:%H:%MZ}, a {abs(testigo - m) // R.MINUTO} minutos"
        log(texto)
    return bajan


async def _dice(db: Any, venue: str, activo: str, borde: datetime, cadena: list[tuple[datetime, Juicio]], escribe: bool,
                dia: date | None, cuenta: Counter, log: Callable[[str], None]) -> None:
    ultimo, cortos = cadena[-1][1], [(m, j) for m, j in cadena if j.que == "corto"]
    cuenta["bordes"] += 1
    cuenta["cortos"] += len(cortos)
    solos = ultimo.que == "repuesto" and all(j.hueco for _, j in cortos)       # cada hueco es testigo de si mismo
    if ultimo.que == "pendiente":
        cuenta["pendientes"] += 1
    elif ultimo.que == "distinto" or (cortos and ultimo.que != "igual" and not solos):
        cuenta["fallidos"] += 1
    elif not cortos:
        cuenta["enteros"] += 1
    if not cortos:
        log(f"{venue} {activo} {borde:%Y-%m-%dT%H:%MZ}: {ultimo.que}, {ultimo.texto}")
        return
    for m, j in reversed(cortos):
        texto = f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: CORTO, {j.segundos} s y no 60; {j.texto}"
        if ultimo.que != "igual" and not (j.hueco and ultimo.que == "repuesto"):
            log(f"{texto}. Sin testigo ({cadena[-1][0]:%H:%MZ}: {ultimo.que}, {ultimo.texto}): no se escribe")
        elif j.sin_celdas or (ultimo.sin_celdas and not j.hueco):
            log(f"{texto}. Sin celdas no se escribe")
        elif m.date() in SOLO_LISTA and m.date() != dia:
            log(f"{texto}. Ese dia solo se lista: para escribir, --dia {m:%Y-%m-%d}")
        elif not escribe:
            log(texto)
        else:
            async with db.transaction():
                hecho = await _escribe(db, venue, activo, m, j)
            cuenta["bajados"] += hecho
            log(f"{texto}. {'Bajado y declarado' if hecho else 'No se toca: cambio entre tanto'}")


def _por_que(j: Juicio) -> str:
    """Por que no se baja un minuto hueco que no salio corto."""
    if j.que == "vacio":
        return "la fuente tampoco trae ninguna operacion"
    return f"no se pudo comparar: {j.texto}"


def codigo(cuenta: Counter) -> int:
    return 1 if cuenta["fallidos"] else 2 if cuenta["pendientes"] else 0


async def _main(args: argparse.Namespace) -> int:
    comun = {"escribe": args.escribe, "copias": Path(os.environ.get("STATE_DIRECTORY") or R.CARPETA_COPIAS) if args.escribe else None}
    if getattr(args, "lista", None):
        try:
            lista = R.abre_lista(args)
        except R.MalaLista as e:
            print(f"la lista no vale, no se hace nada: {e}")
            return 1
        async with R._conexion(args.dsn) as db:
            cuenta = await busca_lista(db, R.Red(), lista, **comun)
    else:
        dia = date.fromisoformat(d) if (d := getattr(args, "dia", None)) else None
        desde, hasta = R._momento(d or args.desde), None if dia else R._momento(args.hasta)
        async with R._conexion(args.dsn) as db:
            if getattr(args, "todo", False):
                cuenta = await busca_todo(db, R.Red(), args.venue or R.CON_FICHERO, desde, hasta, **comun)
            else:
                cuenta = await busca(db, R.Red(), args.venue or OF.VENUES_CELDA, desde, hasta or desde + timedelta(days=1), dia=dia, **comun)
    print(f"bordes {cuenta['bordes']}, enteros {cuenta['enteros']}, minutos cortos {cuenta['cortos']}, bajados {cuenta['bajados']}, "
          f"sin comparar {cuenta['pendientes']}, fallidos {cuenta['fallidos']}"
          + (f", de OKX {cuenta['okx']} minutos por su volumen" if cuenta["okx"] else "")
          + (f", contra el fichero de su dia {cuenta['del_fichero']} minutos" if cuenta["del_fichero"] else "") + ("" if args.escribe else " (sin --escribe: nada tocado)"))
    return codigo(cuenta)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", help="por defecto el del servicio: app.config.get_settings().pg_dsn (su EnvironmentFile)")
    ap.add_argument("--desde", help="AAAA-MM-DD, o AAAA-MM-DDTHH:MM (UTC); entra")
    ap.add_argument("--hasta", help="igual; no entra")
    ap.add_argument("--dia", help="AAAA-MM-DD (UTC): ese dia entero, pedido por su nombre")
    ap.add_argument("--lista", type=Path, metavar="FICHERO", help="solo esos minutos: venue<tab>AAAA-MM-DDTHH:MM, uno por linea")
    ap.add_argument("--sha256", help="con --lista: la huella que tiene que tener ese fichero")
    ap.add_argument("--todo", action="store_true", help="todos los minutos de 60 s de --desde/--hasta, contra el fichero de su dia")
    ap.add_argument("--venue", action="append", choices=sorted(OF.VENUES_CELDA), help="uno o varios; por defecto los nueve")
    ap.add_argument("--escribe", action="store_true")
    R.TR.argumento(ap)
    args = ap.parse_args()
    R.TR.instala(args.techo)
    try:
        with R.una_orden(R.de_la_orden(args), "bordes-cinta"):
            return _corre(ap, args)
    except R.Ocupada as e:
        print(e)
        return 1


def _corre(ap: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if args.lista:
        if args.dia or args.desde or args.hasta or args.venue or args.todo:
            ap.error("--lista va sola: los venues y los minutos los dice ella")
        return asyncio.run(_main(args))
    if args.todo and (args.dia or set(args.venue or ()) - set(R.CON_FICHERO)):
        ap.error("--todo va con --desde y --hasta, y con los venues que publican un fichero de cada dia: " + ", ".join(R.CON_FICHERO))
    if bool(args.dia) == bool(args.desde or args.hasta) or bool(args.desde) != bool(args.hasta):
        ap.error("hace falta --desde y --hasta, o --dia")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    sys.exit(main())

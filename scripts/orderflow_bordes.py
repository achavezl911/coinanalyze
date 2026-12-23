"""LR6: busca en lo guardado los minutos del order-flow que dicen 60 s justo antes de un corte declarado y los compara con el
historico publico de su venue. Hasta LR6 el servicio contaba los segundos con su reloj: si leia con retraso, el ultimo minuto
antes del corte salia entero sin las operaciones que se quedaron en el socket (LR2-N3).
Busca tambien los minutos huecos: 60 s y ni una operacion en ninguno de los activos de un venue, haya o no un corte detras.

USO (en 140, como scripts/orderflow_repone.py, del que toma las fuentes; sin --dsn, la base del servicio):
  .venv/bin/python scripts/orderflow_bordes.py [--dsn DSN] --desde 2026-12-04 --hasta 2026-12-06 [--venue binance_usdm ...] [--escribe]
  .venv/bin/python scripts/orderflow_bordes.py --dia 2026-11-23 [--venue binance_usdm ...] [--escribe]

  --desde, --hasta  los cortes que empiezan en [desde, hasta), y los minutos huecos de ahi, en UTC
  --dia             ese dia entero y ninguno mas. Es la unica forma de escribir en un dia de SOLO_LISTA (2026-11-23): dentro
                    de un --desde/--hasta se lista y no se toca. Dice ademas, de cada minuto hueco que se queda como esta, por que
  sin --escribe     lista lo que encuentra y no toca nada
  --escribe         de cada minuto corto, y solo de esos, baja `segundos` y declara su hueco (app.orderflow.rebaja_minuto). No
                    repone nada: eso es scripts/orderflow_repone.py, que ya vera el hueco.

COMO SE JUZGA. Se mira el minuto anterior al corte y, si no coincide con la fuente, el anterior a ese, hasta dar con uno que
coincide celda a celda y tiene operaciones: el testigo. Sin testigo en ATRAS minutos no se escribe ninguno: puede que la fuente
cuente otra cosa. Un minuto es corto si todo lo guardado cabe, celda a celda, en la fuente y a la fuente le sobran operaciones; se
oyo hasta la primera, en el orden de la fuente, que ya no cabe en las celdas guardadas, y esos son sus segundos. Si hay algo
guardado que la fuente no trae, no se toca y se dice. UN MINUTO HUECO no tiene nada guardado que comparar: si el de antes ya esta
repuesto desde el historico no puede hacer de testigo, y lo hace el propio minuto que publica la bolsa: con volumen, no se oyo, y
baja; con volumen 0 no opero nadie, y se queda como esta. Un minuto sin celdas (podadas) se compara solo por su numero de operaciones: se lista y no
se escribe. Un minuto repuesto desde el historico no se mira. Uno que la fuente no prueba que haya dado entero (LR8-D: le falta un numero de
operacion, o no suma lo que publica su vela) queda sin comparar, con su motivo: no es corto, ni hueco, ni testigo.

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


@dataclass
class Juicio:
    """Lo que sale de un minuto. `que`: igual, corto, vacio (cero operaciones en los dos), distinto, pendiente, ya (no dice 60 s),
    repuesto o aparte (de OKX, sin celdas). `hueco`: corto sin nada guardado, y la bolsa publica volumen."""
    que: str
    segundos: int = 60
    texto: str = ""
    sin_celdas: bool = False
    hueco: bool = False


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


def _de_la_fuente(red: Any, dias: R.DiasUsdm, venue: str, activo: str, minutos: list[datetime], paso: Decimal,
                  ahora: datetime) -> Iterator[tuple[datetime, R.Acum, list[OF.Op]]]:
    """Los minutos pedidos, con sus operaciones en orden. De un fichero diario se lee cada dia una vez; de una API, minuto a minuto."""
    api = venue not in R.URL_BYBIT and venue not in R.SIN_CUENTA and (venue != "binance_usdm" or minutos[0] >= ahora - R.API_USDM)
    quiere = set(minutos)
    for grupo in [[m] for m in minutos] if api else R._por_dias(minutos, venue):
        suyas: dict[int, list[OF.Op]] = {int(m.timestamp()): [] for m in grupo}

        def anota(ops: Iterable[OF.Op | R.Nota], suyas: dict[int, list[OF.Op]] = suyas) -> Iterator[OF.Op | R.Nota]:
            for op in ops:
                if not isinstance(op, R.Nota) and (de := suyas.get(op.ts_ms // 60_000 * 60)) is not None:
                    de.append(op)
                yield op

        a, b = grupo[0], grupo[-1] + R.MINUTO
        lee = R.fuente_de(venue, a if api else minutos[0], ahora, dias)       # la que tiene ese minuto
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


async def _okx(db: Any, red: Any, venue: str, pasos: dict[str, Decimal], desde: datetime, hasta: datetime, ahora: datetime, *,
               escribe: bool, dia: date | None, copias: Path | None, cuenta: Counter, log: Callable[[str], None]) -> None:
    """Un venue de SIN_CUENTA: todos sus minutos de 60 s oidos en vivo, un dia de fichero cada vez, por el volumen de cada celda."""
    bajar: dict[str, dict[datetime, Juicio]] = {}
    with contextlib.closing(R.DiasOkx(ahora)) as dias:
        for activo in sorted(OF.ACTIVOS):
            guardado = {f["ts"]: f["operaciones"] for f in await db.fetch(ENTEROS_SQL, activo, venue, desde, hasta)}
            for grupo in R._por_dias(list(guardado), venue):
                hechos: dict[datetime, Juicio] = {}
                resto = Juicio("pendiente", texto="la fuente no llega a ese minuto")
                try:
                    for m, acc, ops in _de_la_fuente(red, dias, venue, activo, grupo, pasos[activo], ahora):
                        filas = await db.fetch(R.CELDAS_LEE_SQL, activo, m, venue)
                        hechos[m] = Juicio("pendiente", texto=f"sin probar que la fuente lo de entero: {acc.sin_probar}") \
                            if acc.sin_probar else juzga_volumen(acc, ops, filas, guardado[m], pasos[activo], m, venue)
                except R.Pendiente as p:
                    resto = Juicio("pendiente", texto=str(p))
                except (R.Invalido, RuntimeError) as e:
                    resto = Juicio("distinto", texto=f"la fuente no vale: {e}")
                cortos = _dice_okx(venue, activo, R._dia_de(grupo[0], venue), {m: hechos.get(m, resto) for m in grupo}, escribe, dia,
                                   cuenta, log)
                bajar.setdefault(activo, {}).update(cortos)
    elegidos = {a: sorted(x) for a, x in bajar.items() if x}
    if not (escribe and elegidos):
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
                hecho = await OF.rebaja_minuto(
                    db, venue, activo, int(m.timestamp()), 60, j.segundos, "disconnect",
                    f"orderflow: minuto con {j.segundos} s de 60 cubiertos por la conexion de {venue}, y no 60: tiene {j.texto}")
                if hecho:
                    guardada[m.date()].apunta(activo, m, (await R._huellas(db, venue, [(activo, m)]))[activo, m], [])
            cuenta["bajados"] += hecho
            log(f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: "
                + ("bajado y declarado" if hecho else "no se toca: cambio entre tanto, o ya esta declarado por su cinta"))
    for c in guardada.values():
        c.cierra()


def _dice_okx(venue: str, activo: str, fichero: date, hechos: dict[datetime, Juicio], escribe: bool, dia: date | None, cuenta: Counter,
              log: Callable[[str], None]) -> dict[datetime, Juicio]:
    """Cuenta y dice los de un fichero: los iguales, en una linea; los que no se pudieron comparar, por motivo. Devuelve los que se bajan."""
    testigo = any(j.que == "igual" for j in hechos.values())
    cuantos = Counter(j.que for j in hechos.values())
    exactos = cuantos["igual"] + cuantos["vacio"]
    cuenta.update(okx=len(hechos), enteros=exactos, cortos=cuantos["corto"], pendientes=cuantos["pendiente"],
                  fallidos=cuantos["distinto"] + (0 if testigo else cuantos["corto"]))
    log(f"{venue} {activo}, fichero del {fichero}: {len(hechos)} minutos de 60 s, {exactos} con el volumen exacto celda a celda, "
        f"{cuantos['corto']} cortos")
    bajan, motivos = {}, dict[tuple[str, str], list[datetime]]()
    for m, j in hechos.items():
        if j.que == "corto":
            texto = f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: CORTO, {j.segundos} s y no 60; {j.texto}"
            if not testigo:
                texto += ". Sin testigo (ningun minuto de ese fichero sale igual): no se escribe"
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
            cadenas = {b: [b] for b in sorted(bordes)}               # borde -> los minutos mirados, hacia atras
            faltan = list(bordes)
            for vuelta in range(ATRAS):
                await _mira(db, red, dias, venue, activo, sorted({m for m in faltan if m not in hechos}), pasos[activo], ahora, hechos)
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
            for borde, cadena in ((b, cadenas[b]) for b in reversed(propias)):
                await _dice(db, venue, activo, borde, [(m, hechos[m]) for m in cadena], escribe, dia, cuenta, log)
                for m in reversed(cadena):                        # los cortos ya llevan su motivo en su linea
                    if (venue, activo, m) in por_decir and hechos[m].que != "corto":
                        log(f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: minuto hueco, se queda con sus 60 s: {_por_que(hechos[m])}")
    finally:
        dias.close()
    for venue in de_okx:
        await _okx(db, red, venue, pasos, desde, hasta, ahora, escribe=escribe, dia=dia, copias=copias, cuenta=cuenta, log=log)
    return cuenta


async def _mira(db: Any, red: Any, dias: R.DiasUsdm, venue: str, activo: str, minutos: list[datetime], paso: Decimal,
                ahora: datetime, hechos: dict[datetime, Juicio]) -> None:
    guardado = {}
    for m in minutos:
        f = await db.fetchrow(MINUTO_SQL, activo, m, venue)
        if f is not None and f["repuesto"]:
            hechos[m] = Juicio("repuesto", texto="desde el historico")
        elif f is None or f["segundos"] < 60:
            hechos[m] = Juicio("ya", texto="no tiene 60 s oidos en vivo")
        else:
            guardado[m] = f["operaciones"]
        if m in guardado and (motivo_ya := R.aun_no(venue, m, ahora)):
            del guardado[m]
            hechos[m] = Juicio("pendiente", texto=motivo_ya)
    try:
        if guardado:
            for m, acc, ops in _de_la_fuente(red, dias, venue, activo, list(guardado), paso, ahora):
                filas = await db.fetch(R.CELDAS_LEE_SQL, activo, m, venue)
                hechos[m] = Juicio("pendiente", texto=f"sin probar que la fuente lo de entero: {acc.sin_probar}") if acc.sin_probar \
                    else juzga(acc, ops, filas, guardado[m], paso, m)
    except R.Pendiente as p:
        motivo = Juicio("pendiente", texto=str(p))
    except (R.Invalido, RuntimeError) as e:
        motivo = Juicio("distinto", texto=f"la fuente no vale: {e}")
    else:
        motivo = Juicio("pendiente", texto="la fuente no llega a ese minuto")
    for m in guardado:
        hechos.setdefault(m, motivo)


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
                hecho = await OF.rebaja_minuto(
                    db, venue, activo, int(m.timestamp()), 60, j.segundos, "disconnect",
                    f"orderflow: minuto con {j.segundos} s de 60 cubiertos por la conexion de {venue}, y no 60: tiene {j.texto}")
            cuenta["bajados"] += hecho
            log(f"{texto}. {'Bajado y declarado' if hecho else 'No se toca: cambio entre tanto, o ya esta declarado por su cinta'}")


def _por_que(j: Juicio) -> str:
    """Por que no se baja un minuto hueco que no salio corto."""
    if j.que == "vacio":
        return "la fuente tampoco trae ninguna operacion"
    return f"no se pudo comparar: {j.texto}"


def codigo(cuenta: Counter) -> int:
    return 1 if cuenta["fallidos"] else 2 if cuenta["pendientes"] else 0


async def _main(args: argparse.Namespace) -> int:
    dia = date.fromisoformat(d) if (d := getattr(args, "dia", None)) else None
    desde, hasta = R._momento(d or args.desde), None if dia else R._momento(args.hasta)
    async with R._conexion(args.dsn) as db:
        cuenta = await busca(db, R.Red(), args.venue or OF.VENUES_CELDA, desde, hasta or desde + timedelta(days=1),
                             escribe=args.escribe, dia=dia,
                             copias=Path(os.environ.get("STATE_DIRECTORY") or R.CARPETA_COPIAS) if args.escribe else None)
    print(f"bordes {cuenta['bordes']}, enteros {cuenta['enteros']}, minutos cortos {cuenta['cortos']}, bajados {cuenta['bajados']}, "
          f"sin comparar {cuenta['pendientes']}, fallidos {cuenta['fallidos']}"
          + (f", de OKX {cuenta['okx']} minutos por su volumen" if cuenta["okx"] else "") + ("" if args.escribe else " (sin --escribe: nada tocado)"))
    return codigo(cuenta)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", help="por defecto el del servicio: app.config.get_settings().pg_dsn (su EnvironmentFile)")
    ap.add_argument("--desde", help="AAAA-MM-DD, o AAAA-MM-DDTHH:MM (UTC); entra")
    ap.add_argument("--hasta", help="igual; no entra")
    ap.add_argument("--dia", help="AAAA-MM-DD (UTC): ese dia entero, pedido por su nombre")
    ap.add_argument("--venue", action="append", choices=sorted(OF.VENUES_CELDA), help="uno o varios; por defecto los nueve")
    ap.add_argument("--escribe", action="store_true")
    args = ap.parse_args()
    if bool(args.dia) == bool(args.desde or args.hasta) or bool(args.desde) != bool(args.hasta):
        ap.error("hace falta --desde y --hasta, o --dia")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    sys.exit(main())

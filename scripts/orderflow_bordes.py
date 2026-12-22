"""LR6: busca en lo guardado los minutos del order-flow que dicen 60 s justo antes de un corte declarado y los compara con el
historico publico de su venue. Hasta LR6 el servicio contaba los segundos con su reloj: si leia con retraso, el ultimo minuto
antes del corte salia entero sin las operaciones que se quedaron en el socket (LR2-N3).

USO (en 140, como scripts/orderflow_repone.py, del que toma las fuentes; sin --dsn, la base del servicio):
  .venv/bin/python scripts/orderflow_bordes.py [--dsn DSN] --desde 2026-12-04 --hasta 2026-12-06 [--venue binance_usdm ...] [--escribe]

  --desde, --hasta  los cortes que empiezan en [desde, hasta), en UTC
  sin --escribe     lista lo que encuentra y no toca nada
  --escribe         de cada minuto corto, y solo de esos, baja `segundos` y declara su hueco (app.orderflow.rebaja_minuto). No
                    repone nada: eso es scripts/orderflow_repone.py, que ya vera el hueco.

COMO SE JUZGA. Se mira el minuto anterior al corte y, si no coincide con la fuente, el anterior a ese, hasta dar con uno que
coincide celda a celda y tiene operaciones: el testigo. Sin testigo en ATRAS minutos no se escribe ninguno: puede que la fuente
cuente otra cosa. Un minuto es corto si todo lo guardado cabe, celda a celda, en la fuente y a la fuente le sobran operaciones; se
oyo hasta la primera, en el orden de la fuente, que ya no cabe en las celdas guardadas, y esos son sus segundos. Si hay algo
guardado que la fuente no trae, no se toca y se dice. Un minuto sin celdas (podadas) se compara solo por su numero de operaciones: se lista y no
se escribe. Un minuto repuesto desde el historico no se mira.

Salida: 0 todo comparado; 1 algo guardado no esta en su fuente, o no hay testigo; 2 nada de eso, pero la fuente no pudo dar algun
minuto (el fichero de un dia sale al siguiente). La ultima linea lleva la cuenta.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import orderflow_repone as R  # noqa: E402

from app import orderflow as OF  # noqa: E402

ATRAS = 5  # minutos hacia atras, contando el del borde, en los que se busca el testigo
# El primer minuto de cada hueco que declaro el servicio por la conexion, y el de antes si dice 60. Los repuestos, no.
BORDES_SQL = """
SELECT DISTINCT c.venue, c.symbol, c.ts
  FROM data_gap g
  JOIN orderflow_cobertura c ON c.symbol = g.symbol AND c.venue = g.exchange AND c.ts = g.start_ts - interval '1 minute'
 WHERE g.feed = 'orderflow' AND g.detection_source = 'app.orderflow' AND g.evidence_type IN ('disconnect', 'collector_outage')
   AND g.exchange = ANY($1::text[]) AND g.start_ts >= $2 AND g.start_ts < $3 AND c.segundos = 60 AND c.definitivo
 ORDER BY 1, 2, 3"""
MINUTO_SQL = """
SELECT c.segundos, c.operaciones, EXISTS (
         SELECT 1 FROM data_gap r WHERE r.feed = 'orderflow' AND r.exchange = $3 AND r.symbol = $1 AND r.start_ts <= $2
                                    AND r.end_ts > $2 AND r.recovery_metadata ? 'repone') AS repuesto
  FROM orderflow_cobertura c WHERE c.symbol = $1 AND c.ts = $2 AND c.venue = $3 AND c.definitivo"""


@dataclass
class Juicio:
    """Lo que sale de un minuto. `que`: igual, corto, vacio (cero operaciones en los dos), distinto o pendiente."""
    que: str
    segundos: int = 60
    texto: str = ""
    sin_celdas: bool = False


def _caben(ops: Iterable[OF.Op], filas: list, paso: Decimal, minuto: datetime) -> tuple[int, int]:
    """(cuantas operaciones de la fuente, en orden, caben en las celdas guardadas; el segundo de la primera que no)."""
    libre = {Decimal(f["nivel"]): [f["compra_base"], f["venta_base"], f["compra_usd"], f["venta_usd"], f["compras"], f["ventas"]]
             for f in filas}
    n = 0
    for op in ops:
        c, k = libre.get(OF.nivel_de(op.precio, paso)), 0 if op.compra else 1
        if c is None or c[k] < op.base or c[k + 2] < op.usd or c[k + 4] < 1:
            return n, min(59, op.ts_ms // 1000 - int(minuto.timestamp()))
        c[k], c[k + 2], c[k + 4], n = c[k] - op.base, c[k + 2] - op.usd, c[k + 4] - 1, n + 1
    return n, 59


def _de_la_fuente(red: Any, dias: R.DiasUsdm, venue: str, activo: str, minutos: list[datetime], paso: Decimal,
                  ahora: datetime) -> Iterator[tuple[datetime, R.Acum, list[OF.Op]]]:
    """Los minutos pedidos, con sus operaciones en orden. De un fichero diario se lee cada dia una vez; de una API, minuto a minuto."""
    api = venue not in R.URL_BYBIT and (venue != "binance_usdm" or minutos[0] >= ahora - R.API_USDM)
    lee = R.FUENTES[venue] if venue != "binance_usdm" or api else dias.ops
    quiere = set(minutos)
    for grupo in [[m] for m in minutos] if api else R._por_dias(minutos):
        suyas: dict[int, list[OF.Op]] = {int(m.timestamp()): [] for m in grupo}

        def anota(ops: Iterable[OF.Op], suyas: dict[int, list[OF.Op]] = suyas) -> Iterator[OF.Op]:
            for op in ops:
                if (de := suyas.get(op.ts_ms // 60_000 * 60)) is not None:
                    de.append(op)
                yield op

        a, b = grupo[0], grupo[-1] + R.MINUTO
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
    en_orden = "" if n == guardadas else f"; las primeras {n}, seguidas"
    return Juicio("corto", seg, f"{guardadas} de las {acc.ops} operaciones de la fuente{en_orden}")


async def busca(db: Any, red: Any, venues: Iterable[str], desde: datetime, hasta: datetime, *, escribe: bool,
                ahora: datetime | None = None, log: Callable[[str], None] = print) -> Counter:
    ahora, cuenta = ahora or datetime.now(UTC), Counter(bordes=0, enteros=0, cortos=0, bajados=0, pendientes=0, fallidos=0)
    pasos = {f["symbol"]: Decimal(f["paso"]) for f in await db.fetch(R.PASOS_SQL)}
    suyos: dict[tuple[str, str], list[datetime]] = {}
    for f in await db.fetch(BORDES_SQL, list(venues), desde, hasta):
        suyos.setdefault((f["venue"], f["symbol"]), []).append(f["ts"])
    dias = R.DiasUsdm()
    try:
        for (venue, activo), bordes in suyos.items():
            hechos: dict[datetime, Juicio] = {}
            cadenas = {b: [b] for b in bordes}               # borde -> los minutos mirados, hacia atras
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
            for borde, cadena in cadenas.items():
                await _dice(db, venue, activo, borde, [(m, hechos[m]) for m in cadena], escribe, cuenta, log)
    finally:
        dias.close()
    return cuenta


async def _mira(db: Any, red: Any, dias: R.DiasUsdm, venue: str, activo: str, minutos: list[datetime], paso: Decimal,
                ahora: datetime, hechos: dict[datetime, Juicio]) -> None:
    guardado = {}
    for m in minutos:
        f = await db.fetchrow(MINUTO_SQL, activo, m, venue)
        if f is None or f["segundos"] < 60 or f["repuesto"]:
            hechos[m] = Juicio("ya", texto="no tiene 60 s oidos en vivo")
        else:
            guardado[m] = f["operaciones"]
    try:
        if guardado:
            for m, acc, ops in _de_la_fuente(red, dias, venue, activo, list(guardado), paso, ahora):
                hechos[m] = juzga(acc, ops, await db.fetch(R.CELDAS_LEE_SQL, activo, m, venue), guardado[m], paso, m)
    except R.Pendiente as p:
        motivo = Juicio("pendiente", texto=str(p))
    except (R.Invalido, RuntimeError) as e:
        motivo = Juicio("distinto", texto=f"la fuente no vale: {e}")
    else:
        motivo = Juicio("pendiente", texto="la fuente no llega a ese minuto")
    for m in guardado:
        hechos.setdefault(m, motivo)


async def _dice(db: Any, venue: str, activo: str, borde: datetime, cadena: list[tuple[datetime, Juicio]], escribe: bool,
                cuenta: Counter, log: Callable[[str], None]) -> None:
    ultimo, cortos = cadena[-1][1], [(m, j) for m, j in cadena if j.que == "corto"]
    cuenta["bordes"] += 1
    cuenta["cortos"] += len(cortos)
    if ultimo.que == "pendiente":
        cuenta["pendientes"] += 1
    elif ultimo.que == "distinto" or (cortos and ultimo.que != "igual"):
        cuenta["fallidos"] += 1
    elif not cortos:
        cuenta["enteros"] += 1
    if not cortos:
        log(f"{venue} {activo} {borde:%Y-%m-%dT%H:%MZ}: {ultimo.que}, {ultimo.texto}")
        return
    for m, j in reversed(cortos):
        texto = f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: CORTO, {j.segundos} s y no 60; {j.texto}"
        if ultimo.que != "igual":
            log(f"{texto}. Sin testigo ({cadena[-1][0]:%H:%MZ}: {ultimo.que}, {ultimo.texto}): no se escribe")
        elif j.sin_celdas or ultimo.sin_celdas:
            log(f"{texto}. Sin celdas no se escribe")
        elif not escribe:
            log(texto)
        else:
            async with db.transaction():
                hecho = await OF.rebaja_minuto(
                    db, venue, activo, int(m.timestamp()), 60, j.segundos, "disconnect",
                    f"orderflow: minuto con {j.segundos} s de 60 cubiertos por la conexion de {venue}, y no 60: tiene {j.texto}")
            cuenta["bajados"] += hecho
            log(f"{texto}. {'Bajado y declarado' if hecho else 'No se toca: cambio entre tanto, o ya esta declarado por su cinta'}")


def codigo(cuenta: Counter) -> int:
    return 1 if cuenta["fallidos"] else 2 if cuenta["pendientes"] else 0


async def _main(args: argparse.Namespace) -> int:
    async with R._conexion(args.dsn) as db:
        cuenta = await busca(db, R.Red(), args.venue or OF.VENUES_CELDA, R._momento(args.desde), R._momento(args.hasta),
                             escribe=args.escribe)
    print(f"bordes {cuenta['bordes']}, enteros {cuenta['enteros']}, minutos cortos {cuenta['cortos']}, bajados {cuenta['bajados']}, "
          f"sin comparar {cuenta['pendientes']}, fallidos {cuenta['fallidos']}" + ("" if args.escribe else " (sin --escribe: nada tocado)"))
    return codigo(cuenta)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", help="por defecto el del servicio: app.config.get_settings().pg_dsn (su EnvironmentFile)")
    ap.add_argument("--desde", required=True, help="AAAA-MM-DD, o AAAA-MM-DDTHH:MM (UTC); entra")
    ap.add_argument("--hasta", required=True, help="igual; no entra")
    ap.add_argument("--venue", action="append", choices=sorted(R.FUENTES), help="uno o varios; por defecto los nueve")
    ap.add_argument("--escribe", action="store_true")
    return asyncio.run(_main(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())

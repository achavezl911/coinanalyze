#!/usr/bin/env python3
"""Repaso: volver a pedirle a la fuente las ventanas de los huecos historicos.

POR QUE HACE FALTA. reconcile_cadence_coverage solo clasifica lo que la ingesta le
pone delante, y la ingesta solo pide ventanas recientes: la ventana response24h. Los
huecos que se quedaron atras no los vuelve a mirar nadie nunca. Medido el 2026-08-25
en 140: los 23 archivados eran del 24-25 de agosto y se marcaron en UNA sola pasada,
mientras 502 unresolved del 10 al 24 seguian intactos.

QUE HACE. Por cada identidad (feed/exchange/market/symbol/granularity) con huecos sin
resolver, recorre sus ventanas y se las vuelve a pedir a la fuente. Lo que la fuente
devuelve SE GUARDA -por eso 'recovered' no miente: el dato esta- y lo que no devuelve
lo clasifica el MISMO clasificador de siempre, con la misma prueba y el mismo motivo.
Aqui no hay una segunda verdad: solo se le da de comer al clasificador lo que la
ingesta no le da.

EL TECHO, Y ES REAL. La fuente sirve long_short_ratio 5min hasta 200 h atras y ohlcv
1min entre 24 y 48 h. Mas alla no contesta, y sin respuesta reconcile_cadence_coverage
SE ABSTIENE, que es lo correcto: no contestar no es lo mismo que no tenerlo. Para esa
parte esta --archive-exhausted, que exige la otra prueba: ventana vacia MAS un control
reciente de la misma identidad que SI devuelve serie. Sin control positivo no archiva
nada, y eso es lo que impide que una caida del proveedor barra el atraso entero. Las dos
respuestas se leen con `marcas_de` (scripts/archive_beyond_horizon.py, L76A-N7): la que nombra
otro simbolo o trae filas ilegibles no prueba que falte nada, ni sirve de control.

    scripts/resweep_cadence_gaps.py --feed long_short_ratio --dry-run
    scripts/resweep_cadence_gaps.py --feed ohlcv_1min --archive-exhausted
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import asyncpg  # noqa: E402

from app.coinalyze import CoinalyzeClient, PostgresSlidingWindowRateLimiter  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.data_gaps import (  # noqa: E402
    archive_beyond_source_horizon,
    reconcile_cadence_coverage,
)
from app.db import create_pool  # noqa: E402
from app.ingest import (  # noqa: E402
    source_response_buckets,
    upsert_long_short,
    upsert_ohlcv,
)
from scripts.archive_beyond_horizon import SinRespuesta, marcas_de  # noqa: E402

RESWEEP_DETECTION_SOURCE = "historical_resweep_cadence_v1"
CONTROL_HOURS = 6


class FeedPlan:
    """Como se le pide a la fuente este feed y donde se guarda lo que devuelve."""

    def __init__(self, endpoint: str, interval: str, cadence: timedelta, chunk: timedelta):
        self.endpoint = endpoint
        self.interval = interval
        self.cadence = cadence
        self.chunk = chunk

    async def store(self, conn, payload, symbol_map, start_ts, end_ts, observed) -> int:
        raise NotImplementedError

    async def almacenado(self, conn, ident, inicio, fin) -> set[datetime]:
        """Los buckets de esta ventana que YA estan en el almacenamiento canonico.

        La tabla se declara por plan y no se deduce del feed: deducirla seria inventarse
        donde vive el dato, y una tabla equivocada devolveria el conjunto vacio -- que aqui
        es indistinguible de 'no tenemos nada' y volveria a declarar huecos falsos, esta
        vez en silencio.
        """
        raise NotImplementedError

    async def _almacenado_en(self, conn, tabla, intervalo, ident, inicio, fin) -> set[datetime]:
        filas = await conn.fetch(
            f"SELECT ts FROM {tabla} "  # noqa: S608 - tabla es una constante del plan
            "WHERE symbol=$1 AND interval=$2 AND ts >= $3 AND ts < $4",
            ident["symbol"], intervalo, inicio, fin,
        )
        return {fila["ts"] for fila in filas}


class LongShortPlan(FeedPlan):
    async def store(self, conn, payload, symbol_map, start_ts, end_ts, observed) -> int:
        return await upsert_long_short(
            conn, payload, symbol_map, start_ts, end_ts, observed=observed
        )

    async def almacenado(self, conn, ident, inicio, fin) -> set[datetime]:
        return await self._almacenado_en(
            conn, "long_short_ratio", "5min", ident, inicio, fin
        )


class Ohlcv1mPlan(FeedPlan):
    async def store(self, conn, payload, symbol_map, start_ts, end_ts, observed) -> int:
        return await upsert_ohlcv(
            conn, payload, symbol_map, start_ts, end_ts, "1min", observed=observed
        )

    async def almacenado(self, conn, ident, inicio, fin) -> set[datetime]:
        return await self._almacenado_en(conn, "ohlcv", "1min", ident, inicio, fin)


class Ohlcv5mPlan(FeedPlan):
    async def store(self, conn, payload, symbol_map, start_ts, end_ts, observed) -> int:
        return await upsert_ohlcv(
            conn, payload, symbol_map, start_ts, end_ts, "5min", observed=observed
        )

    async def almacenado(self, conn, ident, inicio, fin) -> set[datetime]:
        return await self._almacenado_en(conn, "ohlcv", "5min", ident, inicio, fin)


PLANS: dict[tuple[str, str], FeedPlan] = {
    ("long_short_ratio", "5min"): LongShortPlan(
        "long-short-ratio-history", "5min", timedelta(minutes=5), timedelta(hours=24)
    ),
    ("ohlcv_1min", "1min"): Ohlcv1mPlan(
        "ohlcv-history", "1min", timedelta(minutes=1), timedelta(hours=6)
    ),
    ("ohlcv_5min", "5min"): Ohlcv5mPlan(
        "ohlcv-history", "5min", timedelta(minutes=5), timedelta(hours=24)
    ),
}


async def _identities(conn: asyncpg.Connection, feed: str | None) -> list[asyncpg.Record]:
    return await conn.fetch(
        """
        SELECT feed,exchange,market,symbol,granularity,
               min(start_ts) AS desde, max(end_ts) AS hasta, count(*) AS pendientes
        FROM data_gap
        WHERE status='unresolved' AND feed_class='cadence'
          AND ($1::text IS NULL OR feed=$1)
        GROUP BY 1,2,3,4,5
        ORDER BY count(*) DESC
        """,
        feed,
    )


def _windows(
    desde: datetime, hasta: datetime, chunk: timedelta, cadence: timedelta
) -> list[tuple[datetime, datetime]]:
    """Trocea con SOLAPE hacia atras, y el solape no es un detalle.

    Un hueco pegado al principio de su ventana no se puede probar: para archivarlo hace
    falta que la fuente haya contestado ANTES de el, y no hay nada antes del principio.
    Sin solape, cada corte deja un hueco que ninguna pasada podra clasificar jamas, o
    sea un residuo permanente del troceado. Medido en 140 el 2026-08-25: la pasada con
    ventanas contiguas dejo 12 asi.

    Con dos buckets de solape, ese hueco cae dentro de la ventana anterior y queda
    probado. El unico que se sigue absteniendo es el del borde inicial del atraso
    entero, y ese se abstiene con razon: no tenemos nada antes.
    """
    solape = cadence * 2
    ventanas: list[tuple[datetime, datetime]] = []
    cursor = desde
    while cursor < hasta:
        fin = min(cursor + chunk, hasta)
        ventanas.append((max(desde, cursor - solape), fin))
        cursor = fin
    return ventanas


async def observaciones_conocidas(
    conn, plan: FeedPlan, ident, inicio: datetime, fin: datetime, aceptados: set[datetime]
) -> set[datetime]:
    """Lo que SABEMOS que existe para esta ventana, que es lo que decide si hay hueco.

    Un hueco es un dato que NO TENEMOS. Que la fuente no lo mande en ESTA pasada no lo
    convierte en hueco si ya esta guardado: eso es una propiedad de la respuesta, no del
    dato. Por eso lo aceptado en la pasada se une con lo que el almacenamiento canonico
    ya tiene, que es la otra mitad de la misma pregunta.
    """
    return set(aceptados) | await plan.almacenado(conn, ident, inicio, fin)


async def _pendientes_en(conn, ident, inicio, fin) -> int:
    """Huecos sin resolver que TOCAN la ventana, no los que caben enteros en ella.

    Con 'caben enteros' (start_ts >= inicio AND end_ts <= fin) un hueco de mas de un trozo,
    o uno que cruza la rejilla, no cabia en ninguna ventana y no se pedia NUNCA: los casos
    B, D y E de fable-f6 (tests/test_recupera_huecos_postgres.py).
    """
    return await conn.fetchval(
        """
        SELECT count(*) FROM data_gap
        WHERE status='unresolved' AND feed_class='cadence'
          AND feed=$1 AND exchange=$2 AND market=$3 AND symbol=$4 AND granularity=$5
          AND start_ts < $7 AND end_ts > $6
        """,
        ident["feed"], ident["exchange"], ident["market"], ident["symbol"],
        ident["granularity"], inicio, fin,
    )


async def huecos_que_tocan(conn, ident, inicio: datetime, fin: datetime) -> list[tuple[datetime, datetime]]:
    """Los huecos sin resolver de la identidad que tocan [inicio, fin), FUNDIDOS: la misma ausencia vista por dos
    detectores son dos filas (detection_source va en la clave), y se reconcilia una vez."""
    filas = await conn.fetch(
        """
        SELECT start_ts, end_ts FROM data_gap
        WHERE status='unresolved' AND feed_class='cadence' AND evidence_type='missing_interval'
          AND feed=$1 AND exchange=$2 AND market=$3 AND symbol=$4 AND granularity=$5
          AND start_ts < $7 AND end_ts > $6
        ORDER BY start_ts, end_ts
        """,
        ident["feed"], ident["exchange"], ident["market"], ident["symbol"],
        ident["granularity"], inicio, fin,
    )
    fundidos: list[tuple[datetime, datetime]] = []
    for fila in filas:
        if fundidos and fila["start_ts"] <= fundidos[-1][1]:
            fundidos[-1] = (fundidos[-1][0], max(fundidos[-1][1], fila["end_ts"]))
        else:
            fundidos.append((fila["start_ts"], fila["end_ts"]))
    return fundidos


async def reconcilia_hueco_entero(
    conn, plan: FeedPlan, ident, inicio: datetime, fin: datetime, detection_source: str
):
    """UN reconcile sobre el hueco ENTERO, con lo que hay guardado. Hace falta porque reconcile_cadence_coverage solo
    recupera un hueco que cabe entero en su ventana: pedido en trozos, ningun trozo lo contiene y se quedaba unresolved
    con todas sus velas dentro (el caso F de fable-f6). Sin source_response_buckets, a proposito: el almacen no prueba
    nada de la fuente, asi que esto recupera o se abstiene, NUNCA archiva. Y con omitir_ya_declarados, para no apuntar
    otra vez lo que la fila de otro detector ya tiene apuntado."""
    return await reconcile_cadence_coverage(
        conn,
        observations=await plan.almacenado(conn, ident, inicio, fin),
        feed=ident["feed"], exchange=ident["exchange"], market=ident["market"],
        symbol=ident["symbol"], granularity=ident["granularity"],
        start=inicio, end=fin, cadence=plan.cadence,
        detection_source=detection_source,
        omitir_ya_declarados=True,
    )


async def _control(client, plan: FeedPlan, symbol: str) -> tuple[int, datetime, datetime]:
    """Una ventana RECIENTE de la misma identidad. Si esta vacia, la fuente esta muda
    y no se puede archivar nada: no sabriamos distinguir 'ya no lo sirve' de 'caida'.
    Una respuesta que no habla de lo pedido cuenta como muda: 0 filas (L76A-N7)."""
    fin = datetime.now(UTC)
    inicio = fin - timedelta(hours=CONTROL_HOURS)
    start_ts, end_ts = int(inicio.timestamp()), int(fin.timestamp())
    payload = await client.history(plan.endpoint, [symbol], interval=plan.interval, start_ts=start_ts, end_ts=end_ts)
    try:
        return len(marcas_de(payload, symbol, start_ts, end_ts)), inicio, fin
    except SinRespuesta as exc:
        print(f"control de {symbol}: {exc}", file=sys.stderr)
        return 0, inicio, fin


async def run(feed: str | None, limit: int, dry_run: bool, archive_exhausted: bool) -> dict:
    settings = get_settings()
    pool = await create_pool(settings, application_name="coinalyze-resweep-gaps")
    limiter = PostgresSlidingWindowRateLimiter(pool, settings.COINALYZE_RATE_LIMIT_UNITS)
    permitidos = frozenset(settings.SYMBOLS)
    resumen = {
        "identidades": 0, "ventanas_pedidas": 0, "ventanas_vacias": 0,
        "filas_guardadas": 0, "huecos_recuperados": 0, "huecos_archivados_ausencia": 0,
        "huecos_archivados_horizonte": 0, "sin_plan": [], "control_mudo": 0,
    }
    try:
        async with CoinalyzeClient(
            settings.COINALYZE_BASE_URL, settings.API_KEY, limiter
        ) as client:
            async with pool.acquire() as conn:
                for ident in await _identities(conn, feed):
                    plan = PLANS.get((ident["feed"], ident["granularity"]))
                    if plan is None:
                        resumen["sin_plan"].append(f"{ident['feed']}/{ident['granularity']}")
                        continue
                    if ident["symbol"] not in permitidos:
                        continue
                    resumen["identidades"] += 1
                    mapa = {ident["symbol"]: ident["symbol"]}
                    guardadas: list[tuple[datetime, datetime]] = []

                    for inicio, fin in _windows(
                        ident["desde"], ident["hasta"], plan.chunk, plan.cadence
                    ):
                        if resumen["ventanas_pedidas"] >= limit:
                            break
                        if await _pendientes_en(conn, ident, inicio, fin) == 0:
                            continue
                        resumen["ventanas_pedidas"] += 1
                        payload = await client.history(
                            plan.endpoint, [ident["symbol"]], interval=plan.interval,
                            start_ts=int(inicio.timestamp()), end_ts=int(fin.timestamp()),
                        )
                        devueltos = source_response_buckets(
                            payload, mapa, int(inicio.timestamp()), int(fin.timestamp())
                        ).get(ident["symbol"], set())

                        if not devueltos:
                            resumen["ventanas_vacias"] += 1
                            if not archive_exhausted or dry_run:
                                continue
                            try:
                                marcas_de(payload, ident["symbol"], int(inicio.timestamp()), int(fin.timestamp()))
                            except SinRespuesta as exc:  # no habla de lo pedido: no es una ventana vacia
                                print(f"{ident['feed']} {ident['symbol']} {inicio.isoformat()}: no se archiva, {exc}",
                                      file=sys.stderr)
                                continue
                            filas, c_ini, c_fin = await _control(client, plan, ident["symbol"])
                            if filas <= 0:
                                # La fuente esta muda: no se archiva NADA. Ver el docstring.
                                resumen["control_mudo"] += 1
                                continue
                            resumen["huecos_archivados_horizonte"] += (
                                await archive_beyond_source_horizon(
                                    conn,
                                    feed=ident["feed"], exchange=ident["exchange"],
                                    market=ident["market"], symbol=ident["symbol"],
                                    granularity=ident["granularity"],
                                    window_start=inicio, window_end=fin,
                                    control_start=c_ini, control_end=c_fin,
                                    control_returned_rows=filas,
                                )
                            )
                            continue

                        if dry_run:
                            continue
                        # Lo que la fuente devuelve SE GUARDA antes de clasificar nada. Asi
                        # 'recovered' significa que el dato esta, no que lo vimos pasar.
                        aceptados: dict[str, set[datetime]] = {}
                        resumen["filas_guardadas"] += await plan.store(
                            conn, payload, mapa,
                            int(inicio.timestamp()), int(fin.timestamp()), aceptados,
                        )
                        cobertura = await reconcile_cadence_coverage(
                            conn,
                            observations=await observaciones_conocidas(
                                conn, plan, ident, inicio, fin,
                                aceptados.get(ident["symbol"], set()),
                            ),
                            feed=ident["feed"], exchange=ident["exchange"],
                            market=ident["market"], symbol=ident["symbol"],
                            granularity=ident["granularity"],
                            start=inicio, end=fin, cadence=plan.cadence,
                            detection_source=RESWEEP_DETECTION_SOURCE,
                            source_response_buckets=devueltos,
                        )
                        resumen["huecos_recuperados"] += cobertura.recovered_gaps
                        resumen["huecos_archivados_ausencia"] += cobertura.archived_gaps
                        guardadas.append((inicio, fin))

                    # Lo pedido en trozos se juzga por hueco entero: ver reconcilia_hueco_entero.
                    if guardadas:
                        for h_ini, h_fin in await huecos_que_tocan(
                            conn, ident, guardadas[0][0], guardadas[-1][1]
                        ):
                            cobertura = await reconcilia_hueco_entero(
                                conn, plan, ident, h_ini, h_fin, RESWEEP_DETECTION_SOURCE
                            )
                            resumen["huecos_recuperados"] += cobertura.recovered_gaps

            async with pool.acquire() as conn:
                resumen["unresolved_restantes"] = await conn.fetchval(
                    "SELECT count(*) FROM data_gap WHERE status='unresolved'"
                )
        return resumen
    finally:
        await pool.close()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--feed", help="solo este feed; por defecto todos")
    p.add_argument("--limit", type=int, default=200, help="tope de ventanas a pedir")
    p.add_argument("--dry-run", action="store_true", help="pide y cuenta, no escribe")
    p.add_argument(
        "--archive-exhausted", action="store_true",
        help="archiva lo que quede fuera del horizonte, con control positivo obligatorio",
    )
    return p.parse_args()


def main() -> None:
    a = parse_args()
    print(json.dumps(asyncio.run(run(a.feed, a.limit, a.dry_run, a.archive_exhausted)),
                     sort_keys=True, default=str))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Recuperador: pedirle a la fuente lo que falta de los huecos de cadencia MIENTRAS aun lo sirve.

POR QUE HACE FALTA. La fuente sirve ohlcv 1min unas 24 h hacia atras (long_short_ratio 5min, 200 h).
El repaso (resweep_cadence_gaps.py) se lanza a mano: un apagon de la ingesta de una noche se queda en
huecos 'unresolved' que nadie pide hasta que el reloj de la fuente se los lleva (fable-f6, R2).

QUE HACE, cada vez que lo lanza coinalyze-recupera.timer:
  0. Cierra (recovered, present_in_table) toda fila que bloquea cuyos buckets estan todos en su tabla, haya guardado
     algo esta corrida o no (L4: Z2-06, Z5-03). Ver `concilia`.
  1. Lee los huecos de cadencia sin resolver que aun estan dentro del horizonte de su fuente, y funde
     los de la misma identidad (dos detectores apuntan la misma ausencia como dos filas).
  2. Recorta cada hueco al horizonte y pide SOLO lo que falta en el almacen, en trozos cortados del
     propio hueco (nunca de una rejilla fija: ese era el defecto del repaso). Lo mas viejo, primero:
     es lo que antes se pierde. Con un tope de peticiones por corrida.
  3. Guarda lo devuelto y corre UN reconcile sobre el hueco entero, con lo que hay guardado.
  4. Lo que la fuente no da y tenemos capturado (OI y funding previsto de Binance) se rellena con lo nuestro, y la fila
     del hueco lo dice en recovered_by (L62). Ver `rellena_con_lo_nuestro`. Las liquidaciones no: por sucesos y otros venues.
     Una respuesta VACIA no es «no lo da»: el hueco espera, aunque nuestra captura este entera, hasta las 192 h.
     Y las velas y los largos y cortos de Binance, con lo que publica la bolsa (nuestra cinta, su fichero diario, su API), cuando al
     hueco le queda menos de un cuarto de su plazo (PROV-1). Ver `rellena_de_lo_publico`. RECUPERA_PUBLICO=0 lo quita. El funding
     pagado y el interes abierto de Bybit no: lo publicado no es la misma cifra (docs/HALLAZGOS.tsv, caida-proveedor-*).
  5. Una vez al dia cierra (unrecoverable, con su prueba) lo que la fuente ya no sirve y las liquidaciones en que no hubo
     nada que perder (L76-A). Ver `archiva_lo_agotado`. RECUPERA_ARCHIVA=0 en el entorno lo quita.
  6. Escribe un latido (hora, pedidas, pendientes y el pendiente con menos reloj) que lee la vigia.

LO QUE NO HACE, a proposito: dentro del horizonte no archiva por silencio. Que la fuente no conteste ahora no prueba nada
(puede estar caida). Fuera de el tampoco basta: hace falta la pregunta ancha vacia y un control reciente que si conteste.
Un hueco con parte de sus buckets en la tabla no se cierra entero: sigue 'unresolved' hasta que alguien corre --parte.
La excepcion es --parte, a mano y nunca en el timer: ver el bloque "--parte" (recupera-r1).

    scripts/recupera_huecos.py                         # una corrida; el latido en $RECUPERA_LATIDO
    scripts/recupera_huecos.py --parte --seco [--gap ID ... | --desde T --hasta T]   # cuenta, no escribe
    scripts/recupera_huecos.py --parte [--gap ID ... | --desde T --hasta T]          # parte, concilia, cierra
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import io
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

import asyncpg
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.coinalyze import CoinalyzeClient, CoinalyzeError, PostgresSlidingWindowRateLimiter  # noqa: E402
from app.config import FUTURES_PAIR_MAP, WS_SYMBOL_MAP, get_settings  # noqa: E402
from app.data_gaps import (  # noqa: E402
    AGGTRADES_POR,
    BLOQUEA_SQL,
    CINTA_POR,
    CUENTAS_POR,
    DE_MINUTOS_POR,
    METRICS_POR,
    PARTITION_DETECTION_SOURCE,
    PUBLICO_POR,
    SERIES_CAPTURA,
    SERIES_PUBLICAS,
    AdaptadorCaptura,
    DataGap,
    RecoveryObservation,
    _guardadas,
    _igual,
    archive_beyond_source_horizon,
    archive_source_response_absence,
    buckets_de_captura,
    buckets_que_faltan,
    close_partitioned_gap,
    como_estaba,
    concilia_contra_tabla,
    expected_buckets,
    missing_cadence_windows,
    partition_runs,
    record_data_gap,
    rellena_buckets,
    rellena_de_captura,
)
from app.datos import data_gap as DG  # noqa: E402
from app.db import create_pool  # noqa: E402
from app.ingest import (  # noqa: E402
    BARRIDO_CADENCIA,
    LIQUIDATION_HISTORY_LOOKBACK_HOURS,
    Devueltos,
    source_response_buckets,
    upsert_long_short,
    upsert_ohlc_metric,
    upsert_ohlcv,
)
from app.liq_canal_mudo import CORTE_SQL, LATIDO_AGREGADO  # noqa: E402
from app.respuestas_venue import frena  # noqa: E402
from scripts import orderflow_repone as OR  # noqa: E402
from scripts.archive_beyond_horizon import (  # noqa: E402
    CONTROL_RETRASO,
    CONTROL_SPAN,
    MARGEN_ANCHO,
    SinRespuesta,
    Sondeo,
    _sondea_ancho,
    decidir,
    marcas_de,
    simbolo_de_proveedor,
)
from scripts.archive_beyond_horizon import pide_marcas as _marcas  # noqa: E402
from scripts.recover_gaps import PLANES_METRICA, PlanMetrica  # noqa: E402
from scripts.resweep_cadence_gaps import PLANS, FeedPlan, _control, reconcilia_hueco_entero  # noqa: E402

RECUPERA_DETECTION_SOURCE = "recupera_v1"
# Hasta donde contesta la fuente, por plan. El de ohlcv 1min es el SUELO medido (24-48 h, ver el
# docstring del repaso): pedir mas atras no devuelve nada y solo gasta cupo.
# El de ohlcv 5min NO esta medido: es CITA. harness/hechos.tsv:261 (2026-08-25) dice que el 1min
# «NO son 8-9 dias como en 5min», y el dueno lo relleno con backfill_ohlcv.py en esa misma
# ventana tras el apagon de 11-16. Se toma el SUELO de esos 8-9 dias: pedir dentro de 192 h no
# gasta cupo en vano, y lo que quede entre 192 h y el borde real lo coge la ingesta o --parte.
HORIZONTE_OHLCV_5MIN = timedelta(hours=192)
HORIZONTE: dict[tuple[str, str], timedelta] = {
    ("ohlcv_1min", "1min"): timedelta(hours=24),
    ("long_short_ratio", "5min"): timedelta(hours=200),
    ("ohlcv_5min", "5min"): HORIZONTE_OHLCV_5MIN,
}
# Las cuatro series de metricas de 5 min (OI de las dos bolsas, funding y funding previsto; L5-R): la ingesta las vuelve a
# pedir 24 h y despues no lo hacia nadie. Su horizonte tampoco esta medido: se toma el mismo suelo que el de ohlcv 5min
# (mismo proveedor y misma granularidad). Lo que quede fuera sigue abierto, no se archiva. Si el horizonte real es mas
# corto, el proveedor contesta VACIO por lo que ya no sirve, y eso no cuenta como respuesta: el hueco espera bloqueado hasta
# las 192 h, a dos peticiones por corrida, aunque nuestra captura lo tenga entero (AUD-L62, punto 5 del operador).
HORIZONTE_METRICAS = HORIZONTE_OHLCV_5MIN
# Lo de los ultimos minutos es de la ingesta en vivo: no se le disputa.
FRESCO = timedelta(minutes=10)
LIMITE_PETICIONES = 60
# Lo que guarda derivados_vivo (DERIVADOS_RETENTION_DAYS; run() pasa el valor vivo) y cuanto antes de perderlo se deja de
# esperar a la fuente (L62).
RETENCION_CAPTURA = timedelta(days=90)
APURO_CAPTURA = timedelta(hours=6)
# ohlcv 1min es la unica fuente que caduca en 24 h: mientras le falte algo dentro de su reloj, la mitad del cupo es suya
# (30 de las 60; con las siete fuentes atrasadas, a partes iguales se quedaba en 9: AUD-L62, N1).
FUENTE_24H = ("ohlcv_1min", "1min", None)
CAIDAS_SEGUIDAS = 2  # tantas fuentes distintas dando error seguidas, sin una respuesta en medio: es el proveedor entero
LATIDO = Path(os.environ.get("RECUPERA_LATIDO", "/var/lib/coinalyze-recupera/latido.json"))
SALTO_PROOF = "recupera_huecos salto"
# El conciliador contra la tabla (L4): en cada corrida, haya guardado o no, el horizonte entero; y la historia anterior
# por tramos de 7 dias con un tope de 60 s por corrida, desde donde lo dejo la anterior (el cursor va en el latido).
# Cuando la historia llega al borde del horizonte queda "completa" y las corridas siguientes solo miran el horizonte.
HORIZONTE_CONCILIA = max(HORIZONTE.values())
TRAMO_CONCILIA = timedelta(days=7)
TOPE_CONCILIA_S = 60.0
# LA CORRIDA ENTERA cabe en los 20 min de la unidad (TimeoutStartSec), que es menos que la media hora hasta la siguiente. Al proveedor no
# se le empieza otra peticion pasado TOPE_PROVEEDOR_S (mudo del todo, sus dos fuentes acaban antes, en 280 s): lo que falte, en la corrida
# siguiente, como al acabarse el cupo. Y el archivo, que va el ultimo, se queda con lo que sobre hasta TOPE_CORRIDA_S.
TOPE_PROVEEDOR_S = 300.0
TOPE_CORRIDA_S = 1080.0
SERIES_CADENCIA = tuple((tabla, feed, exchange, interval) for tabla, feed, exchange, interval, _, _ in BARRIDO_CADENCIA)


def _techo(t: datetime, cadence: timedelta) -> datetime:
    """El primer bucket >= t (los buckets van alineados a la cadencia desde la epoca)."""
    paso = int(cadence.total_seconds())
    s = int(t.timestamp())
    return datetime.fromtimestamp(-(-s // paso) * paso, UTC)


class MetricaPlan(FeedPlan):
    """Una serie de metricas de 5 min, con lo que ya declara PLANES_METRICA (recover_gaps): endpoint, tabla y unidad."""

    def __init__(self, metrica: PlanMetrica) -> None:
        super().__init__(metrica.endpoint, "5min", timedelta(minutes=5), timedelta(hours=24))
        self.metrica = metrica

    async def store(self, conn, payload, symbol_map, start_ts, end_ts, observed) -> int:
        async with conn.transaction():
            return await upsert_ohlc_metric(conn, self.metrica.table, self.metrica.prefix, payload, symbol_map, start_ts,
                                            end_ts, observed=observed)

    async def almacenado(self, conn, ident, inicio, fin) -> set[datetime]:
        return await self._almacenado_en(conn, self.metrica.table, "5min", ident, inicio, fin)


def _fuentes() -> list[dict]:
    """Las series que se piden: las de PLANS con horizonte y, detras, las de metricas (dos bolsas con el mismo feed)."""
    fuentes = [{"clave": key, "exchange": None, "plan": plan, "horizonte": HORIZONTE[key], "extra": {}}
               for key, plan in PLANS.items() if key in HORIZONTE]
    for m in PLANES_METRICA:
        extra = {} if m.convert_to_usd is None else {"convert_to_usd": m.convert_to_usd}
        fuentes.append({"clave": (m.feed, "5min"), "exchange": m.exchange, "plan": MetricaPlan(m),
                        "horizonte": HORIZONTE_METRICAS, "extra": extra})
    return fuentes


async def _huecos(conn, plan_key, desde: datetime, permitidos, exchange: str | None = None) -> list[dict]:
    """Huecos sin resolver de un plan que aun tocan el horizonte, fundidos por identidad."""
    filas = await conn.fetch(
        """
        SELECT feed, exchange, market, symbol, granularity, start_ts, end_ts FROM data_gap
        WHERE status='unresolved' AND feed_class='cadence' AND evidence_type='missing_interval'
          AND feed=$1 AND granularity=$2 AND end_ts > $3 AND symbol = ANY($4::text[])
          AND ($5::text IS NULL OR exchange=$5)
        ORDER BY exchange, market, symbol, start_ts, end_ts
        """,
        plan_key[0], plan_key[1], desde, sorted(permitidos), exchange,
    )
    uniones: list[dict] = []
    for f in filas:
        ident = {k: f[k] for k in ("feed", "exchange", "market", "symbol", "granularity")}
        if uniones and uniones[-1]["ident"] == ident and f["start_ts"] <= uniones[-1]["fin"]:
            uniones[-1]["fin"] = max(uniones[-1]["fin"], f["end_ts"])
        else:
            uniones.append({"ident": ident, "ini": f["start_ts"], "fin": f["end_ts"]})
    return uniones


async def _faltan(conn, plan, u) -> list[tuple[datetime, datetime]]:
    if u["lo"] >= u["hi"]:
        return []
    guardado = await plan.almacenado(conn, u["ident"], u["lo"], u["hi"])
    return missing_cadence_windows(guardado, start=u["lo"], end=u["hi"], cadence=plan.cadence)


async def cierra_padres_teselados(conn, permitidos, ids: list[int] | None = None) -> dict:
    """Cierra cada padre sin resolver que ya tiene hijos de particion encima (huecos-r1, H-01 y N2). Que cierre o no lo
    decide close_partitioned_gap contra la tabla: si los hijos lo TESELAN se cierra, aunque alguno siga abierto (ese
    bloquea su tramo solo). No pide nada a la fuente ni archiva nada: por eso va tambien en el timer."""
    filas = await conn.fetch(
        """
        SELECT g.id FROM data_gap g
        WHERE g.status='unresolved' AND g.feed_class='cadence' AND g.detection_source <> $1
          AND g.symbol = ANY($2::text[]) AND ($3::bigint[] IS NULL OR g.id = ANY($3::bigint[]))
          AND EXISTS (SELECT 1 FROM data_gap h
                       WHERE h.detection_source=$1 AND h.feed=g.feed AND h.exchange=g.exchange AND h.market=g.market
                         AND h.symbol=g.symbol AND h.granularity=g.granularity
                         AND h.start_ts < g.end_ts AND h.end_ts > g.start_ts)
        ORDER BY g.id
        """,
        PARTITION_DETECTION_SOURCE, sorted(permitidos), ids,
    )
    cerrados, abiertos = 0, 0
    for f in filas:
        try:
            if await close_partitioned_gap(conn, gap_id=f["id"], proof_source=PARTE_PROOF) == "unrecoverable":
                cerrados += 1
        except ValueError:
            abiertos += 1
    return {"padres_cerrados": cerrados, "padres_abiertos": abiertos}


async def _archiva_saltos(conn, plan, ident, devueltos: Devueltos, ini: datetime, fin: datetime, saltados: set) -> int:
    """Los buckets de [ini, fin) que la respuesta no trajo van a `saltados` (no dan reloj). Cada tramo seguido de ellos
    con sus DOS vecinos en esa misma respuesta es ausencia probada: se archivan las filas que caben enteras en el tramo,
    con archive_source_response_absence, que vuelve a exigir el straddle. Un tramo en el borde de la respuesta no.
    Una respuesta VACIA no es un salto -la fuente muda contesta igual-: ni se apunta ni se archiva. Y una con filas
    ilegibles tampoco (L5-R): el bucket que falta puede ser el de la fila nula. Se sigue pidiendo mientras haya reloj, y
    despues la fila queda 'unresolved': de aqui no sale 'unrecoverable' sin una respuesta limpia que lo rodee."""
    if not devueltos or devueltos.ilegibles:
        return 0
    tramos: list[list[datetime]] = []
    t = ini
    while t < fin:
        if t not in devueltos:
            saltados.add((tuple(ident.values()), t))
            if tramos and tramos[-1][1] == t:
                tramos[-1][1] = t + plan.cadence
            else:
                tramos.append([t, t + plan.cadence])
        t += plan.cadence
    archivadas = 0
    for r0, r1 in tramos:
        if r0 - plan.cadence in devueltos and r1 in devueltos:
            archivadas += await archive_source_response_absence(
                conn, **ident, window_start=r0, window_end=r1,
                response_first_bucket=min(devueltos), response_last_bucket=max(devueltos),
                window_returned_rows=0, response_returned_rows=len(devueltos), proof_source=SALTO_PROOF,
            )
    return archivadas


async def _tramo(conn, desde: datetime, hasta: datetime, solo_horizonte: bool = False) -> dict | None:
    """Un tramo del conciliador, entero o nada. Si otra conexion retiene una fila mas que el lock_timeout, None: el
    tramo se aplaza a la corrida siguiente y esta sigue con lo suyo (L4-R2). Cualquier otro error sube."""
    try:
        async with conn.transaction():
            return await concilia_contra_tabla(conn, series=SERIES_CADENCIA, desde=desde, hasta=hasta,
                                               proof_source=RECUPERA_DETECTION_SOURCE, solo_horizonte=solo_horizonte)
    except asyncpg.exceptions.LockNotAvailableError as e:
        print(f"recupera_huecos: conciliacion ({desde.isoformat()}, {hasta.isoformat()}] aplazada: {e}", file=sys.stderr)
        return None


async def concilia(conn, *, ahora: datetime, historia: str | None, tope_s: float = TOPE_CONCILIA_S) -> dict:
    """El hueco contra la tabla (L4). ``historia`` es el cursor de la corrida anterior: None (nunca se recorrio),
    un ISO (recorrida hasta ahi, por end_ts) o "completa". No pide nada a la fuente: va antes que las peticiones.
    Un tramo aplazado por un candado para la conciliacion de esta corrida con el cursor ANTES de el y deja el aviso
    "concilia_aplazada" en el resumen (y en el latido).
    Con la historia completa, lo cerrado porque la fuente ya no lo servia se mira entero en cada corrida (L63O-N2): solo lo
    rellena otra via, cuando sea. Con lo que se cerro asi en todo 2026 son unas pocas lecturas por indice."""
    borde = ahora - HORIZONTE_CONCILIA
    t0 = time.monotonic()
    hecho = await _tramo(conn, borde, ahora + FRESCO)
    if hecho is None:
        return {"conciliados_en_tabla": 0, "miradas_en_tabla": 0, "historia_conciliada": historia,
                "concilia_aplazada": "lock_timeout"}
    miradas, cerradas = hecho["miradas"], hecho["cerradas"]
    sin_cadencia = hecho.get("sin_cadencia", 0)
    aviso = None
    if historia != "completa":
        cursor = datetime.fromisoformat(historia) if historia else None
        if cursor is None:
            primero = await conn.fetchval("SELECT min(end_ts) FROM data_gap WHERE feed_class='cadence'")
            cursor = borde if primero is None or primero > borde else primero - timedelta(microseconds=1)
        while cursor < borde:  # un tramo como minimo por corrida: el tope no deja la historia sin avanzar
            fin = min(cursor + TRAMO_CONCILIA, borde)
            hecho = await _tramo(conn, cursor, fin)
            if hecho is None:
                aviso = "lock_timeout"
                break
            miradas, cerradas, cursor = miradas + hecho["miradas"], cerradas + hecho["cerradas"], fin
            sin_cadencia += hecho.get("sin_cadencia", 0)
            if time.monotonic() - t0 > tope_s:
                break
        historia = "completa" if cursor >= borde else cursor.isoformat()
    if historia == "completa":
        hecho = await _tramo(conn, datetime(2000, 1, 1, tzinfo=UTC), borde, solo_horizonte=True)
        if hecho is None:
            aviso = "lock_timeout"
        else:
            miradas, cerradas = miradas + hecho["miradas"], cerradas + hecho["cerradas"]
    resumen = {"conciliados_en_tabla": cerradas, "miradas_en_tabla": miradas, "historia_conciliada": historia}
    if aviso:
        resumen["concilia_aplazada"] = aviso
    if sin_cadencia:  # filas que no se pueden juzgar (L62): se cuentan, no se cierran; los ids van al registro
        resumen["sin_cadencia"] = sin_cadencia
    return resumen


async def _pide(conn, client, u, resumen: dict, saltados: set):
    """Las peticiones de una union, de una en una: cede ANTES de cada peticion y la hace cuando `_reparte` la reanuda. Si
    no se reanuda, lo ya guardado queda (u["guardo"]) y no se ha pedido nada de mas."""
    plan, ident = u["plan"], u["ident"]
    mapa = {u["pedido"]: ident["symbol"]}

    async def pregunta(ini: datetime, fin: datetime):
        s, e = int(ini.timestamp()), int(fin.timestamp())
        resumen["pedidas"] += 1
        payload = await client.history(plan.endpoint, [u["pedido"]], interval=plan.interval, start_ts=s, end_ts=e, **u["extra"])
        devueltos = source_response_buckets(payload, mapa, s, e).get(ident["symbol"], Devueltos())
        if devueltos:  # hasta donde llego la respuesta: de ahi para dentro, lo que no quede guardado es que no lo dio (L62)
            u["contestados"].add((min(devueltos), max(devueltos)))
        return payload, s, e, devueltos

    for a, b in await _faltan(conn, plan, u):
        cursor, vino = a, False
        while cursor < b:
            fin = min(cursor + plan.chunk, b)
            yield
            payload, s, e, devueltos = await pregunta(cursor, fin)
            if devueltos:
                async with conn.transaction():  # el candado de sin_pisar_captura dura lo que la transaccion
                    resumen["filas"] += await plan.store(conn, payload, mapa, s, e, {})
                u["guardo"] = vino = True
                resumen["archivados_salto"] += await _archiva_saltos(conn, plan, ident, devueltos, cursor, fin, saltados)
            cursor = fin
        # El salto AISLADO: pedido solo, vuelve vacio y no prueba nada (la fuente muda contesta igual), y se re-pedia
        # en cada corrida (R2b B3). Se pide UNA vez con un bucket de margen a cada lado: si la MISMA respuesta trae los
        # dos vecinos y no el salto, la fuente lo cubrio y no lo publica, y se archiva con esa prueba. Si no, nada.
        if not vino and b - a + 2 * plan.cadence <= plan.chunk:
            yield
            payload, s, e, devueltos = await pregunta(a - plan.cadence, b + plan.cadence)
            if any(a <= t < b for t in devueltos):
                async with conn.transaction():
                    resumen["filas"] += await plan.store(conn, payload, mapa, s, e, {})
                u["guardo"] = True
            resumen["archivados_salto"] += await _archiva_saltos(conn, plan, ident, devueltos, a, b, saltados)


async def _reparte(conn, client, uniones: list[dict], limite: int, resumen: dict, saltados: set) -> dict:
    """El cupo de la corrida, por fuente (L62). FUENTE_24H, si tiene trabajo, se queda con la mitad (L62-R) y las demas se
    reparten el resto a partes iguales; sin ella, todo a partes iguales. Dentro de la vuelta se atiende por urgencia, como
    siempre. Lo que una fuente no gasta se vuelve a repartir igual entre las que siguen pidiendo: una fuente muda con mucho
    atraso ya no deja a las demas sin pedir, y si el cupo sobra el orden es el de antes.

    Una fuente que da ERROR se deja para la corrida siguiente y las otras siguen; con CAIDAS_SEGUIDAS sin una respuesta en
    medio no se pide mas. Devuelve {fuente: error}: quien llama termina lo suyo y lo vuelve a lanzar (sin latido)."""
    cola = [(u, _pide(conn, client, u, resumen, saltados)) for u in uniones]
    cupo, seguidas, caidas = limite, 0, {}
    plazo = time.monotonic() + TOPE_PROVEEDOR_S

    async def acaba(u, trabajo) -> None:
        await trabajo.aclose()
        if u["guardo"]:
            cobertura = await reconcilia_hueco_entero(conn, u["plan"], u["ident"], u["ini"], u["fin"], RECUPERA_DETECTION_SOURCE)
            resumen["recuperados"] += cobertura.recovered_gaps

    while cola:
        fuentes = {u["fuente"] for u, _ in cola}
        demas = len(fuentes - {FUENTE_24H})
        # lo que las demas no pueden tocar en esta vuelta; hacia arriba: con una sola peticion, para la que caduca antes
        reserva = 0 if FUENTE_24H not in fuentes else (cupo + 1) // 2 if demas else cupo
        parte = dict.fromkeys(fuentes, max(1, (cupo - reserva) // max(1, demas))) | {FUENTE_24H: reserva}
        gasto: Counter = Counter()
        siguen = []
        for u, trabajo in cola:
            f = u["fuente"]
            if f in caidas or seguidas >= CAIDAS_SEGUIDAS:
                await acaba(u, trabajo)
                continue
            try:
                if "espera" not in u:  # hasta su primera peticion; si no le falta nada, acaba aqui
                    u["espera"] = await anext(trabajo, StopAsyncIteration) is not StopAsyncIteration
                while (u["espera"] and gasto[f] < parte[f] and time.monotonic() < plazo
                       and cupo > (0 if f == FUENTE_24H else reserva - gasto[FUENTE_24H])):
                    cupo, gasto[f] = cupo - 1, gasto[f] + 1
                    u["espera"] = await anext(trabajo, StopAsyncIteration) is not StopAsyncIteration
                    seguidas = 0
            except CoinalyzeError as exc:
                caidas[f], seguidas = exc, seguidas + 1
                print(f"recupera_huecos: {'@'.join(x for x in f if x)} da error y se deja para la corrida siguiente: {exc}",
                      file=sys.stderr)
                u["espera"] = False
            if u["espera"]:
                siguen.append((u, trabajo))
            else:
                await acaba(u, trabajo)
        cola = siguen
        if cupo <= 0 or time.monotonic() >= plazo:
            break
    resumen["cortado_por_tope"] = bool(cola)
    for u, trabajo in cola:
        await acaba(u, trabajo)
    return caidas


async def _guarda_captura(conn, tabla: str, symbol: str, filas: list[dict]) -> int:
    prefijo = next(m.prefix for m in PLANES_METRICA if m.table == tabla)
    return await upsert_ohlc_metric(conn, tabla, prefijo, {symbol: filas}, {symbol: symbol}, filas[0]["t"], filas[-1]["t"])


async def rellena_con_lo_nuestro(conn, uniones: list[dict], *, ahora: datetime, permitidos, retencion: timedelta) -> dict:
    """Los huecos que la fuente no da, desde derivados_vivo (L62). Va detras de las peticiones: lo que la fuente dio en esta
    corrida ya esta en la tabla y no se toca. Un bucket nos toca si la fuente contesto sin el (en esta corrida, o la fila
    quedo archivada por eso), si ya salio de su horizonte, o si a nuestra captura le quedan menos de APURO_CAPTURA para
    podarse. Mientras la fuente calla o da error, se espera. Una respuesta vacia es callar: no basta con que nuestra
    captura este entera, hay que llegar a uno de esos tres casos."""
    resumen: Counter = Counter()
    borde = _techo(ahora - HORIZONTE_METRICAS, timedelta(minutes=5))
    for serie in SERIES_CAPTURA.values():
        tramos = [(u["ident"]["symbol"], a, b) for u in uniones for a, b in u["contestados"]
                  if u["fuente"] == (serie.feed, serie.granularity, serie.exchange)]

        def toca(symbol: str, t: datetime, archivado: bool, tramos=tramos) -> bool:
            return (archivado or t < borde or t + retencion - ahora < APURO_CAPTURA
                    or any(s == symbol and a <= t <= b for s, a, b in tramos))

        rellenados, aplazados = await rellena_de_captura(conn, serie, simbolos=permitidos, desde=ahora - retencion,
                                                         hasta=ahora - FRESCO, toca=toca, guarda=_guarda_captura)
        resumen.update(rellenados_captura=rellenados, captura_aplazada=aplazados)
    return {k: n for k, n in resumen.items() if n}  # sin nada que rellenar, el resumen es el de siempre


# --- LO QUE PUBLICA LA BOLSA, SI EL PROVEEDOR CALLA (PROV-1) ----------------------------------------------------------
# Detras de todo lo anterior: el proveedor va siempre primero. Lo nuestro entra en una fila ABIERTA a la que le queda menos de un
# cuarto de su plazo, o a la que se le acabo sin que nadie la archivase. Solo las series cuya cuenta sale igual que la suya
# (SERIES_PUBLICAS en app/data_gaps.py, con la medida); de las otras dos lo dice docs/HALLAZGOS.tsv.
# DE DONDE, por orden: 1) nuestra tabla (orderflow_cinta, para las velas; hoy y ayer); 2) el fichero diario de data.binance.vision, que
# sale al dia siguiente y no gasta cupo; 3) la API publica de Binance, solo largos y cortos: para las velas no hay (su klines es otra
# cifra). Cada fila lo dice en recovered_by y, con los buckets, en recovery_metadata. Nada guardado se sustituye, y si el proveedor da
# despues otra cifra la nuestra se queda (sin_pisar_captura) y la diferencia se cuenta en el latido (`contraste_publico`).
# LO ARCHIVADO (CER-1). De largos y cortos el proveedor no publica a SOL uno de cada diez buckets, ni 26 h despues; se archivaban a los
# 5 minutos (source_response_absence) y nada volvia a mirarlos, aunque el fichero diario los trae. Cuando ese dia ya ha cerrado son
# candidatos, sin esperar al cuarto del plazo -el proveedor ya contesto sin ellos- y solo con el fichero, nunca con la API. Como mucho
# INTENTOS_FICHERO veces cada fila, separadas ESPERA_MALO; despues se queda archivada, con el motivo en recovery_metadata.fichero_publico.
# LA RED: esta maquina sale por la misma direccion que la captura en vivo, y un veto ahi pierde mas de lo que esto repara. Una peticion
# cada PAUSA_PUBLICO_S, sin reintentos, y al primer 403, 418 o 429 no se pide mas hasta la corrida siguiente.
PARTE_DEL_PLAZO = 4
PAUSA_PUBLICO_S = 2.0
PETICIONES_PUBLICO = 30  # por corrida; un dia de una moneda son dos: el sha256 y el fichero
OCTETOS_PUBLICO = 400 * 2**20  # por corrida; caben dos dias como el peor de BTC (158 MB el 2026-12-05): el suyo y el de antes
TOPE_PUBLICO_S = 240.0  # desde la primera: pasado esto no se empieza otra. Lo que tarde antes el proveedor no cuenta
ESPERA_MALO = timedelta(hours=6)  # un fichero que no vale, o al que le faltan operaciones, no se vuelve a bajar cada media hora
ARCHIVADOS_POR_CORRIDA = 10  # ficheros; con dos peticiones cada uno, dejan sitio a las filas abiertas y no gastan el presupuesto entero
SIN_SALIR = timedelta(days=3)  # un fichero que no esta tres dias despues de su dia cuenta como intento; antes, aun puede salir
MIRA_CINTA = timedelta(days=3)  # orderflow_cinta guarda hoy y ayer (UTC)
MARGEN_CINTA = timedelta(minutes=5)  # a cada lado, para dar con la operacion de antes y la de despues
URL_METRICS = "https://data.binance.vision/data/futures/um/daily/metrics/{p}/{p}-metrics-{d}.zip"
URL_CUENTAS = "https://fapi.binance.com/futures/data/globalLongShortAccountRatio"
PAGINA_CUENTAS = 500
# LA HORA DEL FICHERO `metrics` SE PRUEBA CADA VEZ: en 2026 Binance ha publicado dias con la etiqueta corrida 5 min (L77). El testigo es
# la columna de al lado, sum_toptrader_long_short_ratio, que ya capturamos aparte (ratio_posiciones_grandes): del 12-07 al 12-14 casan a
# 0,01 puntos las 6.039 de 6.039 en su hora, y de 9 a 13 de cada 100 con la etiqueta corrida.
TESTIGO_MINIMO = 144  # medio dia
TESTIGO_ACIERTO = 0.99
TESTIGO_TOLERANCIA = Decimal("0.01")
# La API no se ha medido contra el proveedor (el encargo no dejaba llamarla): se prueba sola en cada pagina, con las filas que el
# proveedor si dio al lado del hueco. Tantas como estas, y ninguna distinta; si no, no se usa.
VECINOS_CUENTAS = 12
DIEZMIL = Decimal("0.0001")
MINUTO, CINCO = timedelta(minutes=1), timedelta(minutes=5)
VELAS_1M, VELAS_5M, CUENTAS = (SERIES_PUBLICAS[k] for k in (("ohlcv", "1min"), ("ohlcv", "5min"), ("long_short_ratio", "5min")))
CAMPOS_PUBLICOS = {"ohlcv": ("o", "h", "l", "c", "v", "bv", "tx", "btx"), "long_short_ratio": ("l", "s", "r")}
Barras = dict[datetime, tuple]  # bucket -> los valores de su fila, en el orden de CAMPOS_PUBLICOS

# La vela de cada minuto con lo que hace falta para probar que esta entera: agg_trade_id sube de uno en uno. Con venue y compra va por el
# indice parcial (orderflow_cinta_liq_lado_ts_idx): por (symbol, ts) leeria las nueve bolsas.
CINTA_SQL = """
SELECT date_trunc('minute', ts) AS minuto, (array_agg(precio ORDER BY id::bigint))[1] AS o, max(precio) AS h, min(precio) AS l,
       (array_agg(precio ORDER BY id::bigint DESC))[1] AS c, sum(base) AS v, coalesce(sum(base) FILTER (WHERE compra), 0) AS bv,
       count(*) AS tx, count(*) FILTER (WHERE compra) AS btx,
       min(id::bigint) AS primera, max(id::bigint) AS ultima, count(DISTINCT id) AS distintas
  FROM orderflow_cinta
 WHERE symbol=$1 AND venue='binance_usdm' AND compra = ANY('{true,false}'::boolean[]) AND ts >= $2 AND ts < $3
 GROUP BY 1 ORDER BY 1"""


def publico_activado() -> bool:
    """RECUPERA_PUBLICO en el entorno: puesto salvo que diga no."""
    return os.environ.get("RECUPERA_PUBLICO", "1").strip().lower() not in {"0", "no", "off", "false"}


class RedPublica(OR.Red):
    """La de orderflow_repone (temporal sin nombre, bajada cortada = pendiente) con el presupuesto de una corrida y sin insistir."""

    def __init__(self, *, pausa_s: float = PAUSA_PUBLICO_S, peticiones: int = PETICIONES_PUBLICO, octetos: int = OCTETOS_PUBLICO,
                 tope_s: float = TOPE_PUBLICO_S, duerme=time.sleep, reloj=time.monotonic) -> None:
        super().__init__(intentos=1)
        self.pausa_s, self.tope, self.octetos, self.tope_s = pausa_s, peticiones, octetos, tope_s
        self.duerme, self.reloj = duerme, reloj
        self.empieza: float | None = None  # la hora de la primera peticion
        self.ultima: float | None = None
        self.agotado = False

    @property
    def parada(self) -> bool:
        return self.agotado or bool(self.frenados)

    def _agota(self, que: str) -> OR.Pendiente:
        self.agotado = True
        return OR.Pendiente(f"presupuesto de la corrida: {que}")

    def _abre(self, url: str):
        if self.frenados:
            raise OR.Pendiente("binance dijo que no se le pida mas; hasta la corrida siguiente")
        if self.peticiones >= self.tope:
            raise self._agota(f"{self.tope} peticiones")
        if self.empieza is None:
            self.empieza = self.reloj()
        if self.reloj() - self.empieza > self.tope_s:
            raise self._agota(f"{self.tope_s:.0f} s")
        if self.ultima is not None and (espera := self.ultima + self.pausa_s - self.reloj()) > 0:
            self.duerme(espera)
        self.peticiones += 1
        try:
            r = urllib.request.urlopen(url, timeout=60)  # noqa: S310 - las direcciones fijas de arriba
        except urllib.error.HTTPError as e:
            if frena("binance", e.code):
                self.frenados.add("binance")
            raise
        finally:
            self.ultima = self.reloj()
        if (r.length or 0) > self.octetos:
            r.close()
            raise self._agota("no cabe otro fichero")
        self.octetos -= r.length or 0
        return r

    def primera(self, url: str) -> str | None:
        """Del fichero del dia siguiente solo se lee el principio: no gasta su tamano entero."""
        antes = self.octetos
        try:
            return super().primera(url)
        finally:
            self.octetos = antes - 2**16


@dataclass
class Publico:
    """Lo que una corrida lleva para pedirle a la bolsa. `malos`: que fichero no vale y desde cuando; `contraste`: el del latido."""

    red: RedPublica = field(default_factory=RedPublica)
    dias: OR.DiasUsdm = field(default_factory=OR.DiasUsdm)
    malos: dict[str, str] = field(default_factory=dict)
    contraste: dict | None = None

    def es_malo(self, clave: str, ahora: datetime) -> bool:
        try:
            return ahora - datetime.fromisoformat(self.malos[clave]) < ESPERA_MALO
        except (KeyError, TypeError, ValueError):
            return False


class AdaptadorPublico(AdaptadorCaptura):
    """El relleno de L62 con las barras ya hechas de un simbolo. `prueba`: lo que se guarda en recovery_metadata."""

    def __init__(self, conn, serie, symbol: str, por: str, barras: Barras, prueba: dict) -> None:
        super().__init__(conn, serie, self._guarda)
        self.name, self.symbol, self.barras, self.prueba = por, symbol, barras, prueba

    async def _guarda(self, conn, tabla: str, symbol: str, filas: list[dict]) -> int:
        """Con las validaciones de lo del proveedor, y por su mismo escritor."""
        a, b, mapa = filas[0]["t"], filas[-1]["t"], {symbol: symbol}
        if tabla == "long_short_ratio":
            return await upsert_long_short(conn, {symbol: filas}, mapa, a, b)
        return await upsert_ohlcv(conn, {symbol: filas}, mapa, a, b, self.serie.granularity)

    async def fetch(self, gap: DataGap) -> list[RecoveryObservation]:
        s = self.serie
        return [RecoveryObservation(
            timestamp=t, key=f"{gap.symbol}:{s.granularity}:{int(t.timestamp())}", feed=s.feed, exchange=s.exchange, market=s.market,
            symbol=gap.symbol, granularity=s.granularity, payload=dict(zip(CAMPOS_PUBLICOS[s.tabla], v, strict=True)))
            for t, v in sorted(self.barras.items()) if gap.symbol == self.symbol and gap.start <= t < gap.end]

    def valores(self, observacion: RecoveryObservation) -> dict:
        return {k: v if k in ("tx", "btx") else float(v) for k, v in observacion.payload.items()}

    def meta(self, barras: list[RecoveryObservation], fila) -> str:
        meta = {"method": "exchange_publication", **self.prueba, "buckets": [b.timestamp.isoformat() for b in barras]}
        return json.dumps(meta if fila is None else {**meta, "previous": como_estaba(fila)})


def vela_de_cinco(t: datetime, minutos: Barras) -> tuple | None:
    """La de 5 min de sus cinco de 1, como rollup_5m (app/datos/ohlcv.py): las sumas, en orden de minuto. Sin los cinco, None."""
    m = [minutos.get(t + i * MINUTO) for i in range(5)]
    if any(x is None for x in m):
        return None
    return (m[0][0], max(x[1] for x in m), min(x[2] for x in m), m[4][3], *(sum(x[i] for x in m) for i in range(4, 8)))


async def velas_de_cinta(conn, activo: str, desde: datetime, hasta: datetime) -> Barras:
    """Las velas de [desde, hasta) que nuestra cinta tiene ENTERAS: sus numeros son seguidos y siguen al del minuto de antes y al del de
    despues. Sin vecino que lo pruebe, no sale. La cinta no guarda las operaciones sueltas (OR.SALTO): si entre medias hay un minuto sin
    ninguna, puede ser un agujero de la bolsa aunque los numeros sigan, y lo decide el fichero."""
    filas = await conn.fetch(CINTA_SQL, activo, desde - MARGEN_CINTA, hasta + MARGEN_CINTA)
    return {f["minuto"]: tuple(f)[1:9] for antes, f, luego in zip(filas, filas[1:], filas[2:], strict=False)
            if desde <= f["minuto"] < hasta and f["tx"] == f["distintas"] == f["ultima"] - f["primera"] + 1
            and antes["ultima"] + 1 == f["primera"] and f["ultima"] + 1 == luego["primera"]
            and luego["minuto"] - f["minuto"] == f["minuto"] - antes["minuto"] == MINUTO}


def velas_del_fichero(dias: OR.DiasUsdm, red: RedPublica, symbol: str, dia: date, minutos: set[datetime]) -> Barras:
    """Las velas de `minutos`, todos de `dia` (UTC), con los aggTrades publicados. DiasUsdm valida el fichero ENTERO antes (sha256, dia,
    orden, numeros); un minuto que toca un salto (OR.salto), o el final de un fichero que acaba antes de tiempo, no sale."""
    quiere = {int(m.timestamp()) // 60 for m in minutos}
    a, b, ini_dia = min(quiere), max(quiere), int(datetime(dia.year, dia.month, dia.day, tzinfo=UTC).timestamp()) * 1000
    faltas: list = []
    x = dias._con_bordes(red, WS_SYMBOL_MAP[symbol], FUTURES_PAIR_MAP[symbol], dia, a * 60_000, (b + 1) * 60_000, ini_dia, faltas)
    if ini_dia + 86_400_000 - x.ultima > OR.FIN_FICHERO_MS:
        faltas.append((x.ultima, ini_dia + 86_400_000, "acaba antes de tiempo"))
    quiere = {m for m in quiere if not any(f // 60_000 <= m <= h // 60_000 for f, h, _ in faltas)}
    velas: dict[int, list] = {}
    sitio = next((s for m, s in x.indice.items() if m >= a), None)
    if sitio is None or not quiere:
        return {}
    with x.zip.open(x.zip.namelist()[0]) as crudo:
        while sitio and (salta := crudo.read(min(sitio, 2**20))):
            sitio -= len(salta)
        for linea in io.TextIOWrapper(crudo, encoding="ascii"):
            _, p, q, _, _, ts, vende = linea.rstrip().split(",")
            m = int(ts) // 60_000
            if m > b:
                break
            if m not in quiere:
                continue
            p, q = Decimal(p), Decimal(q)
            compra = vende == "false"
            if (v := velas.get(m)) is None:
                v = velas[m] = [p, p, p, p, Decimal(0), Decimal(0), 0, 0]
            v[1], v[2], v[3] = max(v[1], p), min(v[2], p), p
            v[4] += q
            v[6] += 1
            if compra:
                v[5] += q
                v[7] += 1
    return {datetime.fromtimestamp(m * 60, UTC): tuple(v) for m, v in velas.items()}


def cuenta_lc(razon: Decimal) -> tuple[Decimal, Decimal, Decimal] | None:
    """(largo %, corto %, razon) como los da el proveedor, de la razon que publica Binance con ocho decimales: el largo a cuatro
    decimales, el corto lo que falta para uno, y la razon entre esos dos. None si no es una razon."""
    if not razon.is_finite() or razon <= 0:
        return None
    largo = (razon / (1 + razon)).quantize(DIEZMIL, ROUND_HALF_UP)
    corto = 1 - largo
    return (largo * 100, corto * 100, (largo / corto).quantize(DIEZMIL, ROUND_HALF_UP)) if 0 < largo < 1 else None


def lee_metrics(crudo: bytes, sello: bytes, par: str, dia: date) -> dict[datetime, tuple]:
    """{hora: (largos y cortos, posiciones grandes)} de un fichero diario, cada una como cuenta_lc o None si esa lectura no vino. ValueError
    si el fichero no es ese: otro sha256, otro dia, otra moneda, partido o con dos lecturas distintas a la misma hora."""
    nombre = f"{par}-metrics-{dia}"
    if sello.decode("ascii", "replace").split() != [hashlib.sha256(crudo).hexdigest(), f"{nombre}.zip"]:
        raise ValueError("su sha256 no es el de su .CHECKSUM")
    try:
        with zipfile.ZipFile(io.BytesIO(crudo)) as z:
            if z.namelist() != [f"{nombre}.csv"]:
                raise ValueError(f"no trae {nombre}.csv y nada mas")
            filas = list(csv.DictReader(io.StringIO(z.read(f"{nombre}.csv").decode("ascii"))))
    except (zipfile.BadZipFile, UnicodeError, EOFError, zlib.error) as e:
        raise ValueError(f"no se puede leer entero ({type(e).__name__})") from e
    lecturas: dict[datetime, tuple] = {}
    for n, f in enumerate(filas, 1):
        try:
            t = datetime.fromisoformat(f["create_time"]).replace(tzinfo=UTC)
            valores = tuple(cuenta_lc(Decimal(f[k])) if f[k] else None
                            for k in ("count_long_short_ratio", "sum_toptrader_long_short_ratio"))
        except (KeyError, TypeError, ValueError, InvalidOperation) as e:
            raise ValueError(f"no se entiende la fila {n}") from e
        if f["symbol"] != par or t.date() != dia or t.timestamp() % 300:
            raise ValueError(f"la fila {n} no es de {par} ese dia")
        if lecturas.setdefault(t, valores) != valores:
            raise ValueError(f"dos lecturas distintas de las {t:%H:%MZ}")
    return lecturas


async def _testigo(conn, symbol: str, dia: date, lecturas: dict[datetime, tuple]) -> str:
    """Por que no se puede creer la hora de ese fichero, o ""."""
    ini = datetime(dia.year, dia.month, dia.day, tzinfo=UTC)
    casan = [abs(Decimal(str(f["pct_largo"])) - lecturas[f["ts"]][1][0]) <= TESTIGO_TOLERANCIA for f in await conn.fetch(
        "SELECT ts, pct_largo FROM ratio_posiciones_grandes WHERE symbol=$1 AND venue='binance_usdm' AND ts >= $2 AND ts < $3",
        symbol, ini, ini + timedelta(days=1)) if lecturas.get(f["ts"], (None, None))[1]]
    if len(casan) < TESTIGO_MINIMO:
        return f"solo {len(casan)} lecturas nuestras para probar su hora; hacen falta {TESTIGO_MINIMO}"
    if sum(casan) < TESTIGO_ACIERTO * len(casan):
        return f"su hora no es la nuestra: casan {sum(casan)} de {len(casan)}"
    return ""


async def _cuentas_de_api(conn, red: RedPublica, symbol: str, faltan: set[datetime]) -> Barras:
    """Una pagina de la API que empieza un poco antes del primer bucket que falta. Vale si repite, sin una sola diferencia,
    VECINOS_CUENTAS filas del proveedor que ya tenemos."""
    ini = min(faltan) - 2 * VECINOS_CUENTAS * CINCO
    fin = ini + (PAGINA_CUENTAS - 1) * CINCO
    lista = await asyncio.to_thread(red.json, URL_CUENTAS, {
        "symbol": FUTURES_PAIR_MAP[symbol], "period": "5m", "limit": PAGINA_CUENTAS,
        "startTime": int(ini.timestamp()) * 1000, "endTime": int(fin.timestamp()) * 1000})
    if not isinstance(lista, list):
        raise ValueError(f"la API no contesto con una lista: {str(lista)[:100]}")
    barras: Barras = {}
    try:
        for f in lista:
            t = datetime.fromtimestamp(int(f["timestamp"]) / 1000, UTC)
            v = (Decimal(f["longAccount"]) * 100, Decimal(f["shortAccount"]) * 100, Decimal(f["longShortRatio"]))
            if f["symbol"] != FUTURES_PAIR_MAP[symbol] or t.timestamp() % 300 or not ini <= t <= fin or barras.setdefault(t, v) != v:
                raise ValueError(f"la API contesto otra cosa: {str(f)[:100]}")
    except (KeyError, TypeError, InvalidOperation) as e:
        raise ValueError(f"la API contesto una fila que no se entiende ({type(e).__name__})") from e
    propios = (await buckets_de_captura(conn, CUENTAS, [symbol], ini, fin + CINCO)).get(symbol, set())
    vecinos = [tuple(f)[2:] == tuple(float(x) for x in barras[f["ts"]]) for f in await _guardadas(conn, CUENTAS, [symbol], ini, fin + CINCO)
               if f["ts"] in barras and f["ts"] not in propios]
    if len(vecinos) < VECINOS_CUENTAS or not all(vecinos):
        raise ValueError(f"la API repite {sum(vecinos)} de {len(vecinos)} filas del proveedor; hacen falta {VECINOS_CUENTAS} y ninguna distinta")
    return {t: v for t, v in barras.items() if t in faltan}


async def _rehace_sesiones(conn, minutos: dict[str, set[datetime]], ahora: datetime) -> int:
    """El resumen diario rehace solo las dos ultimas sesiones, y las de antes si les falta algun campo: con el 95 % de los minutos una
    sesion ya no le falta ninguno, y lo que entra tarde no llegaba a su resumen. Se rehacen aqui, con su misma cuenta. La fila anterior a
    la cuenta de cobertura no se toca, como en DA.rehace_spot_de_sesion."""
    if not minutos:
        return 0
    from app import daily_agg as DA  # aqui: el resto de las corridas no lo carga

    ultima, hechas = DA.latest_closed_session_date(ahora), 0
    for symbol, ts in sorted(minutos.items()):
        for dia in sorted({(t.astimezone(DA.NY) + timedelta(hours=14, minutes=30)).date() for t in ts}):
            if ultima - dia >= timedelta(days=2) and await conn.fetchval(
                    "SELECT session_coverage_version IN (1,2) FROM daily_session_agg WHERE symbol=$1 AND session_date=$2", symbol, dia):
                async with conn.transaction():
                    hechas += await DA.compute_session(conn, symbol, WS_SYMBOL_MAP[symbol], dia)
    return hechas


async def rellena_de_lo_publico(conn, pub: Publico, *, ahora: datetime, permitidos) -> dict:
    """Las tres series, una corrida a la vez: con otra dentro no se hace nada (ni se le pide lo mismo dos veces a la bolsa)."""
    clave = "hashtextextended(current_schema() || ':recupera:publico', 0)"
    if not await conn.fetchval(f"SELECT pg_try_advisory_lock({clave})"):  # noqa: S608 -- constante
        return {"publico_ocupado": True}
    try:
        return await _publico(conn, pub, ahora=ahora, permitidos=permitidos)
    finally:
        await conn.fetchval(f"SELECT pg_advisory_unlock({clave})")  # noqa: S608 -- constante


async def _publico(conn, pub: Publico, *, ahora: datetime, permitidos) -> dict:
    cuenta: Counter = Counter()
    avisos: list[str] = []
    hechos: dict[str, set[datetime]] = {}
    desde, hasta = ahora - RETENCION_CAPTURA, ahora - FRESCO

    async def faltan(serie, propio=None) -> dict[str, set[datetime]]:
        h = HORIZONTE[(serie.feed, serie.granularity)]
        return await buckets_que_faltan(conn, serie, simbolos=permitidos, desde=desde, hasta=hasta, toca=lambda s, t, archivado: (
            not archivado and (t + h - ahora < h / PARTE_DEL_PLAZO or bool(propio and propio(s, t)))))

    async def archivados(serie) -> list[tuple[date, str, set[datetime]]]:
        """Lo que el proveedor no publico y aun se puede mirar en el fichero de su dia: (dia, simbolo, buckets), lo mas nuevo primero."""
        por: dict[tuple[date, str], set[datetime]] = {}
        for symbol, buckets in (await buckets_que_faltan(conn, serie, simbolos=permitidos, desde=desde, hasta=hasta,
                                                         toca=lambda _s, t, archivado: archivado and t.date() < ahora.date())).items():
            for t in buckets:
                por.setdefault((t.date(), symbol), set()).add(t)
        return [(dia, symbol, por[dia, symbol]) for dia, symbol in sorted(por, reverse=True)]

    async def no_esta(serie, symbol: str, dia: date, clave: str, motivo: str) -> None:
        """Un intento gastado de las filas archivadas de ese dia. Con el fichero apuntado como malo, el siguiente es dentro de ESPERA_MALO."""
        ini = datetime(dia.year, dia.month, dia.day, tzinfo=UTC)
        await DG.apunta_intento_fichero(conn, serie.feed, serie.exchange, serie.market, symbol, serie.granularity, ini,
                                        ini + timedelta(days=1), motivo)
        pub.malos[clave] = ahora.isoformat()

    async def pon(serie, symbol: str, por: str, quiere: set[datetime], barras: Barras, **prueba) -> None:
        """Lo de `quiere` que esta en `barras`, a su tabla; y lo quita de `quiere`."""
        barras = {t: v for t, v in barras.items() if t in quiere}
        if not barras:
            return
        n, aplazados = await rellena_buckets(conn, AdaptadorPublico(conn, serie, symbol, por, barras, prueba), {symbol: set(barras)})
        cuenta.update({f"rellenados:{serie.feed}:{por}": n, "publico_aplazado": aplazados})
        if serie is VELAS_1M:
            hechos.setdefault(symbol, set()).update(barras)
        quiere.difference_update(barras)  # `-=` con unas claves de dict haria otro conjunto, y se pediria lo ya puesto

    async def del_fichero(serie, symbol: str, quiere: set[datetime], archivado: bool = False) -> None:
        paso = serie.cadencia // MINUTO
        for dia in sorted({t.date() for t in quiere}):
            clave = f"{symbol} aggTrades {dia}"
            if dia >= ahora.date() or pub.red.parada or pub.es_malo(clave, ahora):
                continue
            suyos = {t for t in quiere if t.date() == dia}
            try:
                minutos = await asyncio.to_thread(velas_del_fichero, pub.dias, pub.red, symbol, dia, {
                    t + i * MINUTO for t in suyos for i in range(paso)})
            except OR.Pendiente as e:
                avisos.append(f"{clave}: {e}")
                if archivado and "sin publicar" in str(e) and ahora.date() - dia > SIN_SALIR:
                    await no_esta(serie, symbol, dia, clave, str(e))
                continue
            except OR.Invalido as e:
                avisos.append(f"{clave}: {e}")
                pub.malos[clave] = ahora.isoformat()
                if archivado:
                    await no_esta(serie, symbol, dia, clave, str(e))
                continue
            barras = minutos if paso == 1 else {t: v for t in suyos if (v := vela_de_cinco(t, minutos))}
            await pon(serie, symbol, AGGTRADES_POR, suyos, barras, source=OR.URL_USDM.format(i=FUTURES_PAIR_MAP[symbol], d=dia))
            if suyos - barras.keys():
                avisos.append(f"{clave}: {len(suyos - barras.keys())} vela(s) sin todas sus operaciones")
                pub.malos[clave] = ahora.isoformat()
                if archivado:
                    await no_esta(serie, symbol, dia, clave, "al fichero le faltan operaciones de esas velas")

    async def de_metrics(symbol: str, dia: date, quiere: set[datetime], archivado: bool = False) -> None:
        """Los largos y cortos de `quiere` que trae el fichero `metrics` de ese dia, si su hora se puede creer."""
        par = FUTURES_PAIR_MAP[symbol]
        clave, url = f"{symbol} metrics {dia}", URL_METRICS.format(p=par, d=dia)
        if dia >= ahora.date() or pub.red.parada or pub.es_malo(clave, ahora):
            return
        sello, crudo = io.BytesIO(), io.BytesIO()
        try:
            for u, sitio in ((url + ".CHECKSUM", sello), (url, crudo)):
                if await asyncio.to_thread(pub.red.baja, u, sitio) is None:
                    raise OR.Pendiente("sin publicar")
            lecturas = lee_metrics(crudo.getvalue(), sello.getvalue(), par, dia)
        except (OR.Pendiente, ValueError) as e:
            avisos.append(f"{clave}: {e}")
            if isinstance(e, ValueError):
                pub.malos[clave] = ahora.isoformat()
            if archivado and (isinstance(e, ValueError) or "sin publicar" in str(e) and ahora.date() - dia > SIN_SALIR):
                await no_esta(CUENTAS, symbol, dia, clave, str(e))
            return
        if motivo := await _testigo(conn, symbol, dia, lecturas):
            avisos.append(f"{clave}: {motivo}")
            if archivado:
                await no_esta(CUENTAS, symbol, dia, clave, motivo)
            return
        await pon(CUENTAS, symbol, METRICS_POR, quiere, {t: v[0] for t, v in lecturas.items() if v[0]}, source=url)
        if archivado and quiere:
            await no_esta(CUENTAS, symbol, dia, clave, "el fichero de ese dia tampoco trae esas lecturas")

    for symbol, quiere in (await faltan(VELAS_1M)).items():
        en_cinta = sorted(t for t in quiere if t >= ahora - MIRA_CINTA)
        for hora in sorted({t.replace(minute=0) for t in en_cinta}):  # de hora en hora: una consulta corta
            await pon(VELAS_1M, symbol, CINTA_POR, quiere, await velas_de_cinta(
                conn, WS_SYMBOL_MAP[symbol], hora, hora + timedelta(hours=1)), source="orderflow_cinta", venue="binance_usdm")
        await del_fichero(VELAS_1M, symbol, quiere)

    # La de 5 min, en cuanto alguno de sus cinco minutos es nuestro: el resumen horario la haria igual, pero sin decir de donde sale.
    propios = await buckets_de_captura(conn, VELAS_1M, permitidos, desde, hasta)
    for symbol, quiere in (await faltan(VELAS_5M, lambda s, t: any(t + i * MINUTO in propios.get(s, ()) for i in range(5)))).items():
        minutos = {f["ts"]: tuple(f)[2:] for f in await _guardadas(conn, VELAS_1M, [symbol], min(quiere), max(quiere) + CINCO)}
        await pon(VELAS_5M, symbol, DE_MINUTOS_POR, quiere, {t: v for t in quiere if (v := vela_de_cinco(t, minutos))}, source="ohlcv 1min")
        h = HORIZONTE[("ohlcv_5min", "5min")]
        await del_fichero(VELAS_5M, symbol, {t for t in quiere if t + h - ahora < h / PARTE_DEL_PLAZO})

    for symbol, quiere in (await faltan(CUENTAS)).items():
        for dia in sorted({t.date() for t in quiere}):
            await de_metrics(symbol, dia, quiere)
        clave = f"{symbol} API"
        if quiere and not pub.red.parada and not pub.es_malo(clave, ahora):
            try:
                await pon(CUENTAS, symbol, CUENTAS_POR, quiere, await _cuentas_de_api(conn, pub.red, symbol, quiere), source=URL_CUENTAS)
            except (OR.Pendiente, ValueError) as e:
                avisos.append(f"{clave}: {e}")
                if isinstance(e, ValueError):
                    pub.malos[clave] = ahora.isoformat()

    # Detras de lo abierto, que es lo que caduca: lo que el proveedor no publico nunca.
    quedan = ARCHIVADOS_POR_CORRIDA
    for serie in (VELAS_1M, VELAS_5M, CUENTAS):
        for dia, symbol, quiere in (await archivados(serie))[:quedan]:
            quedan -= 1
            await (de_metrics(symbol, dia, quiere, True) if serie is CUENTAS else del_fichero(serie, symbol, quiere, True))

    cuenta["sesiones_rehechas"] = await _rehace_sesiones(conn, hechos, ahora)
    for aviso in avisos:
        print(f"recupera_huecos: de lo publicado, {aviso}", file=sys.stderr)
    resumen: dict = {k: n for k, n in cuenta.items() if n}
    if avisos:
        resumen["publico_avisos"] = avisos[:10]
    if pub.red.frenados:
        resumen["publico_frenado"] = True
    return resumen


async def contrasta_lo_publico(conn, client, *, ahora: datetime, permitidos, quedan: int, previo: dict | None) -> dict:
    """El proveedor ha vuelto y aun sirve buckets que pusimos nosotros: se le piden UNA vez y se cuentan los que dan otra cifra. La
    nuestra se queda. `previo` es lo del latido anterior: cuentas acumuladas y las filas ya miradas."""
    previo = previo if isinstance(previo, dict) else {}
    iguales, difieren, vistos = (previo.get(k) or d for k, d in (("iguales", 0), ("difieren", 0), ("vistos", [])))
    vivas: set[int] = set()
    for serie in SERIES_PUBLICAS.values():
        clave = (serie.feed, serie.granularity)
        plan, borde = PLANS[clave], _techo(ahora - HORIZONTE[clave], serie.cadencia)
        nuestros: dict[tuple, set[int]] = {}
        for f in await conn.fetch(
                "SELECT g.id, g.symbol, b.ts::timestamptz AS ts FROM data_gap g"
                " CROSS JOIN LATERAL jsonb_array_elements_text(g.recovery_metadata->'buckets') AS b(ts)"
                " WHERE g.feed=$1 AND g.exchange=$2 AND g.market=$3 AND g.granularity=$4 AND g.symbol = ANY($5::text[])"
                " AND g.status='recovered' AND g.recovered_by = ANY($6::text[]) AND g.end_ts > $7",
                serie.feed, serie.exchange, serie.market, serie.granularity, sorted(permitidos), list(PUBLICO_POR), borde):
            if f["ts"] >= borde:
                vivas.add(f["id"])
                if f["id"] not in vistos:
                    nuestros.setdefault((f["symbol"], f["ts"]), set()).add(f["id"])
        while nuestros and quedan > 0:
            symbol, ini = min(nuestros)
            fin = ini + plan.chunk
            tanda = {t: nuestros.pop((s, t)) for s, t in sorted(nuestros) if s == symbol and t < fin}
            quedan -= 1
            a, b = int(ini.timestamp()), int((max(tanda) + serie.cadencia).timestamp())
            suyas = {}
            for f in (await client.history(plan.endpoint, [symbol], interval=plan.interval, start_ts=a, end_ts=b)).get(symbol, ()):
                try:
                    suyas[datetime.fromtimestamp(int(f["t"]), UTC)] = tuple(float(f[k]) for k in CAMPOS_PUBLICOS[serie.tabla])
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
            for f in await _guardadas(conn, serie, [symbol], ini, max(tanda) + serie.cadencia):
                if f["ts"] not in tanda or f["ts"] not in suyas:
                    continue
                igual = _igual(serie, tuple(float(x) for x in tuple(f)[2:]), suyas[f["ts"]])
                iguales, difieren = iguales + igual, difieren + (not igual)
                vistos = [*vistos, *(tanda[f["ts"]] - set(vistos))]
    vistos = sorted(vivas.intersection(vistos))
    return {"contraste_publico": {"iguales": iguales, "difieren": difieren, "vistos": vistos}} if iguales or difieren else {}


async def recupera(conn, client, *, ahora: datetime, permitidos, limite: int = LIMITE_PETICIONES,
                   historia: str | None = None, retencion_captura: timedelta = RETENCION_CAPTURA,
                   publico: Publico | None = None) -> dict:
    resumen: dict = {"pedidas": 0, "filas": 0, "recuperados": 0, "archivados_salto": 0, "cortado_por_tope": False}
    resumen.update(await concilia(conn, ahora=ahora, historia=historia))
    resumen.update(await cierra_padres_teselados(conn, permitidos))
    # Buckets que la fuente NO trae en una respuesta que SI trae otros: es su salto, no un pendiente nuestro. No se
    # archivan (eso pide la prueba del repaso), pero tampoco cuentan como recuperables para el reloj de la vigia.
    saltados: set[tuple] = set()
    uniones: list[dict] = []
    for f in _fuentes():
        plan, h = f["plan"], f["horizonte"]
        desde = _techo(ahora - h, plan.cadence)
        for u in await _huecos(conn, f["clave"], desde, permitidos, f["exchange"]):
            u.update(plan=plan, horizonte=h, lo=max(u["ini"], desde), hi=min(u["fin"], ahora - FRESCO), extra=f["extra"],
                     fuente=(*f["clave"], f["exchange"]), guardo=False, contestados=set(),
                     pedido=simbolo_de_proveedor(u["ident"]["feed"], u["ident"]["exchange"], u["ident"]["symbol"]))
            uniones.append(u)
    # El cupo, por lo que le QUEDA a cada union antes de su horizonte (R2b B3): por `lo` a secas, una union de 200 h de
    # reloj se llevaba el cupo de una de 24 h que vence antes, aunque empezase mas tarde.
    uniones.sort(key=lambda u: u["lo"] + u["horizonte"])

    caidas = await _reparte(conn, client, uniones, limite, resumen, saltados)
    resumen.update(await rellena_con_lo_nuestro(conn, uniones, ahora=ahora, permitidos=permitidos, retencion=retencion_captura))
    if publico is not None:
        resumen.update(await rellena_de_lo_publico(conn, publico, ahora=ahora, permitidos=permitidos))
        if not caidas:
            try:
                resumen.update(await contrasta_lo_publico(conn, client, ahora=ahora, permitidos=permitidos,
                                                          quedan=0 if resumen["cortado_por_tope"] else limite - resumen["pedidas"],
                                                          previo=publico.contraste))
            except CoinalyzeError as exc:  # lo de esta corrida ya esta hecho: el contraste espera a la siguiente
                print(f"recupera_huecos: contraste de lo publicado, para la corrida siguiente: {exc}", file=sys.stderr)
                resumen.update({"contraste_publico": publico.contraste} if publico.contraste else {})

    # Lo que sigue pendiente y aun se puede pedir, y cuanto reloj le queda: lo que vigila la vigia.
    pendientes, urgente = 0, None
    for u in uniones:
        primero = None
        for a, b in await _faltan(conn, u["plan"], u):
            t = a
            while t < b and primero is None:
                if (tuple(u["ident"].values()), t) not in saltados:
                    primero = t
                t += u["plan"].cadence
            if primero is not None:
                break
        if primero is None:
            continue
        pendientes += 1
        vence = primero + u["horizonte"]
        if urgente is None or vence < urgente["vence"]:
            urgente = {"feed": u["ident"]["feed"], "symbol": u["ident"]["symbol"], "inicio": u["ini"], "fin": u["fin"], "vence": vence}
    if caidas:  # sin latido, como siempre que la fuente falla: la vigia ve que deja de latir
        print(json.dumps(resumen, sort_keys=True), file=sys.stderr)
        raise next(iter(caidas.values()))
    resumen["pendientes"] = pendientes
    resumen["saltados_por_la_fuente"] = len(saltados)
    resumen["urgente"] = None if urgente is None else {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in urgente.items()}
    return resumen


# --- LO QUE LA FUENTE YA NO SIRVE (L76-A, MED-6 punto 20) --------------------------------------------------------------
# Hasta aqui nada archivaba solo: 794 filas llevaban mas de 24 h sin resolver y sin un solo intento, y cada apagon
# anadia mas. Una pasada al dia, detras de recuperar, cierra lo que la fuente ya no sirve con la MISMA prueba que
# scripts/archive_beyond_horizon.py (la pregunta ancha y un control reciente, y su `decidir`), agrupada por serie y dia.
# La pasada va por id con un cursor en el latido: MAX_ARCHIVO huecos o TOPE_ARCHIVO_S por corrida, y sigue en la
# siguiente. Acabada, no se vuelve a preguntar por lo que no se pudo cerrar hasta PASADA_CADA.
# Un error de red, un 429 que no cede, un control vacio o una respuesta que no habla de lo pedido (`marcas_de`, L76-A-R)
# NO cierran nada. Nunca se borra ni se escribe un dato: solo cambia el estado del hueco, y 'unrecoverable' tapa su tramo igual que 'unresolved' (BLOQUEA_SQL).
MAX_ARCHIVO = 300
TOPE_ARCHIVO_S = 480.0  # la unidad da 20 min a toda la corrida (TimeoutStartSec)
TOPE_GRUPO_S = 240.0  # y un grupo no pasa de aqui: cada 429 puede esperar 60 s y cada hueco suelto es otra peticion
# Un grupo con mas de unas 73 preguntas sueltas no cabe (L76A-N8): se deja de preguntar a esta parte del tope, lo preguntado se
# cierra en lo que queda y el cursor se para delante del primer hueco sin preguntar. A 3,2 s, unas 65 por corrida.
PARTE_PREGUNTAS = 0.9
PASADA_CADA = timedelta(hours=24)
RITMO_S = 3.2  # entre dos peticiones: caben 19 en un minuto, por debajo de las 20 del operador
ARCHIVO_PROOF = "recupera_huecos.archiva_lo_agotado"

CANDIDATOS_SQL = """
SELECT g.id, g.feed, g.feed_class, g.exchange, g.market, g.symbol, g.granularity, g.start_ts, g.end_ts,
       g.expected_cadence, g.status
  FROM data_gap g
  LEFT JOIN unnest($3::text[], $4::text[], $5::text[], $6::timestamptz[]) AS s(feed, exchange, granularity, borde)
    ON g.feed_class='cadence' AND g.evidence_type='missing_interval'
   AND s.feed=g.feed AND s.exchange=g.exchange AND s.granularity=g.granularity
 WHERE g.id > $1 AND g.symbol = ANY($2::text[])
   AND (g.status='unresolved' AND (g.end_ts <= s.borde OR (g.feed='liquidations' AND g.feed_class='event_stream'))
        -- cerradas «sin eventos» con el cero del agregado de OTRA bolsa: no lo prueba, y se vuelven a juzgar
        OR g.status='unrecoverable' AND g.feed='liquidations' AND g.exchange <> $8
           AND g.recovery_metadata->>'method' = 'liquidaciones_sin_eventos')
 ORDER BY g.id LIMIT $7"""

# Lo que tarda en apuntarse el suceso con que vuelve la captura. En 140, de los 234 huecos abiertos el 2026-12-24 solo seis tienen un
# suceso dentro, y es ese: a 1,069 s del final (12-19) y a 0,051 s (12-22). El limite es el doble del mayor.
COLA_OIDA = timedelta(seconds=2)

# Lo que se sabe de cada hueco de liquidaciones. Los eventos son del VENUE, de cualquier simbolo; el agregado, de su
# simbolo y de todo cubo de 5 min que toque el intervalo. Las cuatro marcas de alrededor dicen que las dos tablas llegan
# ahi: una tabla podada tambien tiene cero filas dentro. Las de eventos se buscan simbolo a simbolo, que es como esta el
# indice; y sin JIT, que compilaba una vez por particion diaria. Medido con 404 particiones y 301 huecos: 27 s con max() y
# JIT, 0,7 s asi; la conexion corta a los 20 (statement_timeout) y la corrida moriria sin latido.
# `oido_desde`: el suceso con que volvio la captura lleva la hora de la bolsa, y el hueco acaba cuando se apunto, un poco despues. Si
# es el UNICO de dentro y cae a COLA_OIDA o menos del final, se juzga el tramo hasta el: de ahi en adelante ya se oia.
# `sin_preguntar_hasta` (OPE1-N3): la ingesta pide el agregado de las ultimas 74 h, y un cubo que falta es «no se pregunto» o «no hubo
# nada». Cada pasada suya deja su hora en metrics_snapshot: si entre dos pasan mas de 74 h, por lo de en medio no pregunto nadie
# hasta 74 h antes de la segunda. Sin pasadas guardadas a los dos lados, manda lo que dura el hueco.
VENTANA_AGREGADO = f"interval '{LIQUIDATION_HISTORY_LOOKBACK_HOURS} hours'"
LIQUIDACIONES_SQL = f"""
SELECT g.id, g.exchange, g.symbol, g.start_ts, g.end_ts, g.evidence_type,
       d.eventos, o.oido_desde,
       (SELECT max(x.ts) FROM symbols s CROSS JOIN LATERAL (
           SELECT e.ts FROM liquidations_realtime e WHERE e.symbol=s.symbol AND e.exchange=g.exchange
              AND e.ts < g.start_ts AND e.ts >= g.start_ts - interval '7 days' ORDER BY e.ts DESC LIMIT 1) x) AS evento_antes,
       (SELECT min(x.ts) FROM symbols s CROSS JOIN LATERAL (
           SELECT e.ts FROM liquidations_realtime e WHERE e.symbol=s.symbol AND e.exchange=g.exchange
              AND e.ts >= g.end_ts AND e.ts < g.end_ts + interval '7 days' ORDER BY e.ts LIMIT 1) x) AS evento_despues,
       (SELECT coalesce(sum(a.long_liq + a.short_liq), 0) FROM liquidations a WHERE a.symbol=g.symbol
           AND a.interval='5min' AND a.ts > g.start_ts - interval '5 minutes' AND a.ts < coalesce(o.oido_desde, g.end_ts)) AS agregado_usd,
       (SELECT max(a.ts) FROM liquidations a WHERE a.symbol=g.symbol AND a.interval='5min'
           AND a.ts <= g.start_ts - interval '5 minutes' AND a.ts >= g.start_ts - interval '1 day') AS agregado_antes,
       (SELECT min(a.ts) FROM liquidations a WHERE a.symbol=g.symbol AND a.interval='5min'
           AND a.ts >= g.end_ts AND a.ts < g.end_ts + interval '1 day') AS agregado_despues,
       (SELECT coalesce(jsonb_agg(jsonb_build_array(to_char(a.ts AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"'), a.long_liq, a.short_liq)
                                  ORDER BY a.ts), '[]') FROM liquidations a WHERE a.symbol=g.symbol AND a.interval='5min'
           AND a.ts > g.start_ts - interval '5 minutes' AND a.ts < coalesce(o.oido_desde, g.end_ts) AND a.long_liq + a.short_liq > 0) AS cubos,
       CASE WHEN EXISTS (SELECT 1 FROM metrics_snapshot WHERE ts < g.start_ts) AND EXISTS (SELECT 1 FROM metrics_snapshot WHERE ts >= g.end_ts)
            THEN (SELECT max(p.ts) - {VENTANA_AGREGADO} FROM (
                    SELECT r.ts, lag(r.ts) OVER (ORDER BY r.ts) AS antes FROM (
                      SELECT max(ts) AS ts FROM metrics_snapshot WHERE ts < g.start_ts UNION ALL
                      SELECT DISTINCT ts FROM metrics_snapshot
                       WHERE ts >= g.start_ts AND ts <= (SELECT min(ts) FROM metrics_snapshot WHERE ts >= g.end_ts)) r) p
                   WHERE p.ts - p.antes > {VENTANA_AGREGADO} AND p.ts - {VENTANA_AGREGADO} > g.start_ts)
            WHEN g.end_ts - g.start_ts > {VENTANA_AGREGADO} THEN g.end_ts - {VENTANA_AGREGADO} END AS sin_preguntar_hasta
  FROM data_gap g
 CROSS JOIN LATERAL (SELECT count(*) AS eventos, min(e.ts) AS primero FROM liquidations_realtime e
                      WHERE e.exchange=g.exchange AND e.ts >= g.start_ts AND e.ts < g.end_ts) d
 CROSS JOIN LATERAL (SELECT CASE WHEN d.eventos = 1 AND d.primero > g.start_ts AND d.primero >= g.end_ts - interval '{COLA_OIDA.total_seconds()} seconds'
                                 THEN d.primero END AS oido_desde) o
 WHERE g.id = ANY($1::bigint[]) ORDER BY g.start_ts, g.id"""

# L76A-N2. De que bolsa es el agregado `liquidations`: sus simbolos (*_PERP.A) son los perpetuos de Binance. Medido el 2026-12-23 en la
# muestra de siete dias: su total diario es el de nuestros sucesos de Binance (44,64 contra 44,66 M USD) y los de Bybit van aparte. De
# otra bolsa no dice nada, ni un importe ni un cero: su hueco se cierra sin cifra (SIN_IMPORTE), nunca con las pruebas de esta.
AGREGADO_DE = "binance"
ESPERA_SUCESOS = timedelta(days=9)  # antes de eso, un suceso que falta aun puede llegar


class Ritmo:
    """El limitador de la casa con RITMO_S entre dos peticiones, reintentos del cliente incluidos."""

    def __init__(self, dentro, *, duerme=asyncio.sleep, reloj=time.monotonic) -> None:
        self.dentro, self.duerme, self.reloj, self.ultima = dentro, duerme, reloj, None

    async def acquire(self, units: int) -> None:
        if self.ultima is not None and (espera := self.ultima + RITMO_S - self.reloj()) > 0:
            await self.duerme(espera)
        await self.dentro.acquire(units)
        self.ultima = self.reloj()


def archiva_activado() -> bool:
    """RECUPERA_ARCHIVA en el entorno: puesto salvo que diga no."""
    return os.environ.get("RECUPERA_ARCHIVA", "1").strip().lower() not in {"0", "no", "off", "false"}


def toca_archivar(previo: dict | None, ahora: datetime) -> bool:
    """A medias, se sigue; acabada, cada PASADA_CADA; sin estado legible, desde el principio."""
    try:
        return bool(previo["cursor"]) or ahora - datetime.fromisoformat(previo["pasada"]) >= PASADA_CADA
    except (KeyError, TypeError, ValueError):
        return True


def _sondeo(gap: DataGap, marcas: list[datetime]) -> Sondeo:
    """El mismo Sondeo que daria la pregunta ancha de ESE hueco, sacado de la respuesta del grupo."""
    suyas = [m for m in marcas if gap.start - MARGEN_ANCHO <= m < gap.end + MARGEN_ANCHO]
    return Sondeo(sum(1 for m in suyas if gap.start <= m < gap.end), len(suyas), suyas[0] if suyas else None,
                  suyas[-1] if suyas else None)


async def _archiva_serie(conn, client, plan, gaps: list[DataGap], cuenta: Counter, quedan: int, tope_s: float,
                         sin_mirar: list[int]) -> str:
    """Un grupo: los huecos de una serie que empiezan el mismo dia, con UNA pregunta ancha y UN control. Primero se pregunta
    todo y despues se cierra: si algo de lo que contesta no vale de respuesta, del grupo no se cierra nada (L76-A-R).
    Lo que no da tiempo a preguntar va a `sin_mirar`, por id: es la cola del grupo (L76A-N8). Devuelve el control para el registro."""
    reloj = asyncio.get_running_loop().time
    plazo = reloj() + tope_s * PARTE_PREGUNTAS
    pendientes = []
    for g in gaps:  # con buckets nuestros dentro, cerrarlo entero los taparia sin remedio: eso lo parte --parte
        if await plan.almacenado(conn, {"symbol": g.symbol}, g.start, g.end):
            cuenta["con_dato_dentro"] += 1
        else:
            pendientes.append(g)
    if not pendientes:
        return "sin pedir"
    marcas = await _marcas(client, pendientes[0], min(g.start for g in pendientes) - MARGEN_ANCHO,
                           max(g.end for g in pendientes) + MARGEN_ANCHO)
    c_fin = datetime.now(UTC).replace(microsecond=0) - CONTROL_RETRASO
    c_ini = c_fin - CONTROL_SPAN
    control = len(await _marcas(client, pendientes[0], c_ini, c_fin))
    sondeos = [_sondeo(g, marcas) for g in pendientes]
    # La respuesta del grupo trae otras horas y nada cerca de estos huecos: si viniera cortada se leeria igual. Solo entonces se
    # le pregunta a cada uno solo. La primera no mira el plazo: sin ella el grupo no avanzaria, y si no acaba es un error.
    sueltas = [k for k, x in enumerate(sondeos) if control and marcas and not x.ancha_filas]
    sin_preguntar: set[int] = set()
    for n, k in enumerate(sueltas):
        try:
            async with asyncio.timeout_at(plazo if n else None) as queda:
                if n and reloj() >= plazo:
                    raise TimeoutError
                sondeos[k] = await _sondea_ancho(client, pendientes[k])
        except TimeoutError:
            if not n or not (queda.expired() or reloj() >= plazo):
                raise
            sin_preguntar = set(sueltas[n:])
            sin_mirar += [pendientes[j].id for j in sueltas[n:]]
            break
    for k, (g, sondeo) in enumerate(zip(pendientes, sondeos, strict=True)):
        if k in sin_preguntar:
            continue
        accion = decidir(g, sondeo=sondeo, filas_control=control).accion
        if accion == "rechazar":
            cuenta["la_fuente_lo_sirve" if sondeo.filas_dentro else "control_vacio" if not control else "en_la_frontera"] += 1
            continue
        ident = {"feed": g.feed, "exchange": g.exchange, "market": g.market, "symbol": g.symbol, "granularity": g.granularity}
        dentro = await conn.fetchval(
            "SELECT count(*) FROM data_gap WHERE feed=$1 AND exchange=$2 AND market=$3 AND symbol=$4 AND granularity=$5"
            " AND feed_class='cadence' AND start_ts >= $6 AND end_ts <= $7"
            " AND (status='unresolved' OR (status='unrecoverable' AND recovery_metadata->>'method' IS NULL))",
            *ident.values(), g.start, g.end)
        if cuenta["horizonte"] + cuenta["ausencia"] + dentro > quedan:  # el archivador cierra tambien las anidadas
            cuenta["sin_sitio"] += 1
            continue
        try:
            if accion == "archivar_horizonte":
                cuenta["horizonte"] += await archive_beyond_source_horizon(
                    conn, **ident, window_start=g.start, window_end=g.end, control_start=c_ini, control_end=c_fin,
                    control_returned_rows=control)
            else:
                cuenta["ausencia"] += await archive_source_response_absence(
                    conn, **ident, window_start=g.start, window_end=g.end, response_first_bucket=sondeo.primera,
                    response_last_bucket=sondeo.ultima, window_returned_rows=sondeo.filas_dentro,
                    response_returned_rows=sondeo.ancha_filas, proof_source=ARCHIVO_PROOF)
        except asyncpg.exceptions.LockNotAvailableError:
            cuenta["aplazada"] += 1
    return str(control)


def decide_liquidaciones(f, corte: datetime | None, ahora: datetime) -> str:
    """'' si no hubo nada que perder; PERDIDOS si lo hubo y no se puede volver a pedir; SIN_IMPORTE si ademas nadie dice cuanto; si no, por
    que sigue abierto. `corte`: hasta donde certifica el agregado la ingesta."""
    if f["evidence_type"] == "queue_full":
        return "evento_tirado"  # un evento concreto se perdio: que no este en la tabla es el hueco, no su prueba
    if f["eventos"] and f["oido_desde"] is None:
        return "no_concuerdan"
    sin_agregado = f["exchange"] != AGREGADO_DE
    if (sin_agregado or f["agregado_usd"]) and ahora - f["end_ts"] <= ESPERA_SUCESOS:
        return "aun_puede_llegar"
    if sin_agregado:
        return "sin_tabla_ahi" if f["evento_antes"] is None else "aun_no" if f["evento_despues"] is None else SIN_IMPORTE
    if f["evento_antes"] is None or f["agregado_antes"] is None:
        return "sin_tabla_ahi"  # podada o sin empezar: cero filas no dice nada
    if f["sin_preguntar_hasta"] is not None:
        return "sin_preguntar"  # un importe seria corto y un «no hubo nada», inventado. Cerrado no se vuelve a mirar: sigue abierto
    fin = _techo(f["end_ts"], timedelta(minutes=5)) if f["agregado_usd"] else f["end_ts"]  # el importe, del ultimo cubo entero
    if corte is None or corte < fin or f["evento_despues"] is None or f["agregado_despues"] is None:
        return "aun_no"
    return PERDIDOS if f["agregado_usd"] else ""


PERDIDOS, SIN_IMPORTE = "sucesos_perdidos", "perdidas_sin_importe"
NO_VUELVEN = "ninguna bolsa publica sus liquidaciones pasadas: no se pueden volver a pedir"


def _usd(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".") + " USD" if x >= 1 or x == 0 else "menos de 1 USD"


def _perdidos(f) -> tuple[dict, str]:
    """(la prueba, el motivo) de un hueco en que faltan los sucesos y se sabe el importe."""
    cubos = json.loads(f["cubos"])
    largos, cortos = (math.fsum(c[i] for c in cubos) for i in (1, 2))
    return ({"agregado_de": AGREGADO_DE, "largos_usd": largos, "cortos_usd": cortos, "cubos": cubos, "agregado_usd": largos + cortos},
            f"faltan sucesos: el proveedor da {_usd(largos + cortos)} en ese tramo (largos {_usd(largos)}, cortos {_usd(cortos)}), en "
            + (f"el cubo de 5 min de {cubos[0][0]}" if len(cubos) == 1 else f"{len(cubos)} cubos de 5 min, de {cubos[0][0]} a {cubos[-1][0]}")
            + "; " + NO_VUELVEN)


def _sin_importe(f) -> tuple[dict, str]:
    """(la prueba, el motivo) de un hueco de una bolsa que el agregado no cubre: ni un importe, tampoco un cero, ni si hubo alguno."""
    return {}, (f"sucesos perdidos, importe desconocido: no se oyo a {f['exchange']} en ese tramo y el agregado del proveedor es solo de "
                f"{AGREGADO_DE}, asi que no se sabe cuantos hubo ni de cuanto; {NO_VUELVEN}")


def _prueba(f, motivo: str) -> tuple[dict, str]:
    """Lo que guarda la fila y lo que dice, segun lo que decidio decide_liquidaciones."""
    marcas = ("evento_antes", "evento_despues", *(() if motivo == SIN_IMPORTE else ("agregado_antes", "agregado_despues")))
    suya, razon = _perdidos(f) if motivo == PERDIDOS else _sin_importe(f) if motivo else ({"agregado_usd": 0}, "")
    prueba = {"eventos": 0} | suya | {k: f[k].isoformat() for k in marcas}
    if f["oido_desde"] is not None:
        prueba["oido_desde"] = f["oido_desde"].isoformat()
        razon += (f"; hasta {f['oido_desde']:%Y-%m-%dT%H:%M:%S.%f}Z, el suceso con que volvio la captura, "
                  f"{(f['end_ts'] - f['oido_desde']).total_seconds():.3f} s antes del final")
    return prueba, razon


async def _archiva_liquidaciones(conn, ids: list[int], cuenta: Counter, ahora: datetime) -> list[int]:
    """Las de un venue y un dia. Devuelve los ids que siguen abiertos porque los eventos y el agregado no dicen lo mismo; los que solo
    esperan, y los que nadie pregunto enteros al proveedor, van en la cuenta y no en esa lista."""
    corte = await conn.fetchval(CORTE_SQL, LATIDO_AGREGADO)
    tx = conn.transaction(readonly=True)
    await tx.start()
    try:
        await conn.execute("SET LOCAL jit = off")
        filas = await conn.fetch(LIQUIDACIONES_SQL, ids)
    finally:
        await tx.rollback()  # y no commit: el controlador puede dejar jit cambiado en la sesion (app/flujo_neto.py)
    abiertos = []
    for f in filas:
        motivo = decide_liquidaciones(f, corte, ahora)
        if motivo and motivo not in (PERDIDOS, SIN_IMPORTE):
            cuenta[motivo] += 1
            if motivo == "no_concuerdan":
                abiertos.append(int(f["id"]))
            continue
        prueba, razon = _prueba(f, motivo)
        try:
            if motivo:
                hecho = await DG.archiva_sucesos_perdidos(conn, f["id"], json.dumps(prueba, sort_keys=True), razon, f"liquidaciones_{motivo}")
            else:
                hecho = await DG.archiva_sin_eventos(conn, f["id"], json.dumps(prueba, sort_keys=True), razon)
            cuenta[motivo or "sin_eventos"] += int(hecho.split()[-1])
        except asyncpg.exceptions.LockNotAvailableError:
            cuenta["aplazada"] += 1
    return abiertos


async def archiva_lo_agotado(conn, client, *, ahora: datetime, permitidos, previo: dict | None = None,
                             maximo: int = MAX_ARCHIVO, tope_s: float = TOPE_ARCHIVO_S,
                             tope_grupo_s: float = TOPE_GRUPO_S) -> dict:
    """La pasada (o su siguiente trozo). Devuelve lo que va al latido: cursor (0 = acabada), pasada y las cuentas."""
    t0 = time.monotonic()
    cursor = int((previo or {}).get("cursor") or 0)
    planes = {(f["clave"][0], f["exchange"] or "binance", f["clave"][1]): f for f in _fuentes()}
    filas = await conn.fetch(
        CANDIDATOS_SQL, cursor, sorted(permitidos), [k[0] for k in planes], [k[1] for k in planes], [k[2] for k in planes],
        [ahora - f["horizonte"] for f in planes.values()], maximo + 1, AGREGADO_DE)
    sobran, filas = len(filas) > maximo, filas[:maximo]
    grupos: dict[tuple, list] = {}
    for f in filas:
        dia = f["start_ts"].astimezone(UTC).date().isoformat()
        clave = (f["feed"], f["exchange"], "" if f["feed"] == "liquidations" else f["symbol"], f["granularity"], dia)
        grupos.setdefault(clave, []).append(f)
    total: Counter = Counter(mirados=0)
    discrepan: list[int] = []
    seguidas, sin_mirar = 0, []
    for (feed, exchange, symbol, granularity, dia), suyos in grupos.items():  # el primero es el del id mas bajo
        if seguidas >= CAIDAS_SEGUIDAS or time.monotonic() - t0 > tope_s:
            sin_mirar += [int(f["id"]) for f in suyos]
            continue
        cuenta: Counter = Counter()
        listados, control = [], "no lleva"
        en_cola: list[int] = []  # los de este grupo que no dio tiempo a preguntar
        try:
            if feed == "liquidations":
                listados = await _archiva_liquidaciones(conn, [f["id"] for f in suyos], cuenta, ahora)
            else:
                cerrados = sum(total[k] for k in ("horizonte", "ausencia", "sin_eventos"))
                async with asyncio.timeout(tope_grupo_s):
                    control = await _archiva_serie(conn, client, planes[(feed, exchange, granularity)]["plan"],
                                                   [DataGap.from_record(f) for f in suyos], cuenta, maximo - cerrados, tope_grupo_s, en_cola)
                seguidas = 0 if control != "sin pedir" else seguidas
        except (CoinalyzeError, httpx.HTTPError, TimeoutError, ValueError, KeyError) as exc:
            # SinRespuesta es un ValueError: cuenta como fallo del proveedor. Lo ya cerrado en el grupo tenia su prueba
            # entera (se cierra despues de la ultima pregunta); lo demas, abierto. httpx.HTTPError: una conexion que el
            # proveedor corta a medias no pasa por CoinalyzeError, y sin esto tiraba la corrida y su latido.
            seguidas += 1
            cuenta["error"] += 1
            control = f"error: {str(exc)[:160] or type(exc).__name__}"
        sin_mirar += en_cola
        total["mirados"] += len(suyos) - len(en_cola)
        total.update(cuenta)
        discrepan += listados
        print(f"recupera_huecos: archivo {feed}@{exchange} {symbol or 'todos'} {dia}: {len(suyos)} hueco(s), "
              + (", ".join(f"{k} {n}" for k, n in sorted(cuenta.items())) or "nada que cerrar") + f"; control {control}"
              + (f"; siguen abiertos {listados}" if listados else "")
              + (f"; {len(en_cola)} sin preguntar, para la corrida siguiente" if en_cola else ""), file=sys.stderr)
    cursor = min(sin_mirar) - 1 if sin_mirar else int(filas[-1]["id"]) if sobran else 0
    estado = {"cursor": cursor, "pasada": ahora.isoformat(), **{k: n for k, n in total.items() if n}}
    if discrepan:
        estado["liquidaciones_que_no_concuerdan"] = discrepan
    return estado


# --- --parte: el hueco que CRUZA el reloj de la fuente (recupera-r1) -------------------------------------------------
# El apagon del 2026-11-16 dejo padres de 34 h con las ultimas ~24 h ya en la base. reconcile solo recupera una fila con
# TODOS sus buckets, asi que el padre no se recupera nunca y tapa los minutos que si estan. Este modo lo PARTE: hijos
# sobre una rejilla COMUN a todas las filas anidadas de la union (si cada padre se partiese por su cuenta los hijos se
# solaparian y K04 condenaria), cortada en los bordes de cada fila, donde cambia la presencia en la base y en el borde
# del reloj. Los hijos presentes se recuperan con la base; los ausentes se piden a la fuente; los ausentes MAS ALLA del
# reloj que vuelven vacios pasan a 'unrecoverable' con provider_horizon_exhausted y su control (la prueba que K04
# re-deriva), y SOLO con control positivo: sin el, se quedan 'unresolved' y bloquean SU tramo, nada mas (huecos-r1).
# El padre se cierra con close_partitioned_gap, que lo verifica contra la tabla. PARTIR no va en el timer: archiva
# 'unrecoverable', y eso es una decision que se toma mirando primero el modo en seco. CERRAR un padre ya teselado si va.
PARTE_PROOF = "recupera_huecos --parte"


async def _uniones_parte(conn, plan_key, permitidos, gaps, desde, hasta) -> list[dict]:
    """Uniones de filas sin resolver de un plan, con sus filas. Se filtra DESPUES de fundir: pedir un gap id trae
    tambien las filas anidadas de otros detectores, que tienen que entrar en la misma rejilla."""
    filas = await conn.fetch(
        """
        SELECT id, feed, exchange, market, symbol, granularity, start_ts, end_ts FROM data_gap
        WHERE status='unresolved' AND feed_class='cadence' AND evidence_type='missing_interval'
          AND feed=$1 AND granularity=$2 AND symbol = ANY($3::text[])
        ORDER BY exchange, market, symbol, start_ts, end_ts
        """,
        plan_key[0], plan_key[1], sorted(permitidos),
    )
    uniones: list[dict] = []
    for f in filas:
        ident = {k: f[k] for k in ("feed", "exchange", "market", "symbol", "granularity")}
        fila = (int(f["id"]), f["start_ts"], f["end_ts"])
        if uniones and uniones[-1]["ident"] == ident and f["start_ts"] <= uniones[-1]["fin"]:
            uniones[-1]["fin"] = max(uniones[-1]["fin"], f["end_ts"])
            uniones[-1]["filas"].append(fila)
        else:
            uniones.append({"ident": ident, "ini": f["start_ts"], "fin": f["end_ts"], "filas": [fila]})

    def elegida(u) -> bool:
        if gaps and not any(i in gaps for i, _, _ in u["filas"]):
            return False
        if desde is not None and u["fin"] <= desde:
            return False
        return hasta is None or u["ini"] < hasta

    return [u for u in uniones if elegida(u)]


def _cuenta(presentes: set[datetime], ini: datetime, fin: datetime, cadence: timedelta) -> tuple[int, int]:
    """(esperados, presentes) de [ini, fin)."""
    esperados = expected_buckets(ini, fin, cadence)
    return esperados, sum(1 for t in presentes if ini <= t < fin)


async def parte(
    conn, client, *, ahora: datetime, permitidos, limite: int = LIMITE_PETICIONES, seco: bool = True,
    gaps: frozenset[int] = frozenset(), desde: datetime | None = None, hasta: datetime | None = None,
) -> dict:
    resumen: dict = {"seco": seco, "pedidas": 0, "cortado_por_tope": False, "uniones": []}
    controles: dict[tuple, tuple[int, datetime, datetime]] = {}
    for key, plan in PLANS.items():
        h = HORIZONTE.get(key)
        if h is None:
            continue
        borde = _techo(ahora - h, plan.cadence)
        for u in await _uniones_parte(conn, key, permitidos, gaps, desde, hasta):
            ident, ini, fin = u["ident"], u["ini"], u["fin"]
            info: dict = {"feed": ident["feed"], "symbol": ident["symbol"], "inicio": ini.isoformat(),
                          "fin": fin.isoformat(), "filas": len(u["filas"]), "borde_reloj": borde.isoformat()}
            resumen["uniones"].append(info)
            if ini >= borde:
                info["salta"] = "dentro_del_reloj"  # eso lo pide la corrida normal
                continue
            if fin > ahora - FRESCO:
                info["salta"] = "en_vivo"
                continue
            presentes = await plan.almacenado(conn, ident, ini, fin)
            tramos = partition_runs(ini, fin, plan.cadence, presentes)
            esperados, hay = _cuenta(presentes, ini, fin, plan.cadence)
            mixtos = [i for i, s, e in u["filas"] if 0 < _cuenta(presentes, s, e, plan.cadence)[1] < expected_buckets(s, e, plan.cadence)]
            viejos = sum(expected_buckets(a, min(b, borde), plan.cadence) for a, b, x in tramos if not x and a < borde)
            info.update(minutos_en_base=hay, minutos_sin_dato=esperados - hay, sin_dato_fuera_del_reloj=viejos,
                        padres_mixtos=mixtos)
            if not mixtos:
                info["salta"] = "sin_padre_mixto"  # todo presente lo recupera la corrida normal; todo ausente no se parte
                continue
            if seco:
                # Lo que destaparia si todos los padres cierran: lo presente que no tapa NINGUNA otra fila que bloquee.
                otras = await conn.fetch(
                    f"SELECT start_ts, end_ts FROM data_gap WHERE feed=$1 AND exchange=$2 AND market=$3 AND symbol=$4"
                    f" AND granularity=$5 AND {BLOQUEA_SQL} AND start_ts < $7 AND end_ts > $6"  # noqa: S608 -- constante
                    " AND NOT id = ANY($8::bigint[])",
                    *ident.values(), ini, fin, [i for i, _, _ in u["filas"]],
                )
                info["destaparia"] = sum(1 for t in presentes if not any(r["start_ts"] <= t < r["end_ts"] for r in otras))
                resumen["destaparia"] = resumen.get("destaparia", 0) + info["destaparia"]
                continue

            cortes = {ini, fin, borde} | {s for _, s, _ in u["filas"]} | {e for _, _, e in u["filas"]}
            cortes |= {a for a, _, _ in tramos}
            cortes = sorted(c for c in cortes if ini <= c <= fin)
            hijos = [(a, b, a in presentes) for a, b in zip(cortes, cortes[1:], strict=False)]
            previos = {
                (r["start_ts"], r["end_ts"]) for r in await conn.fetch(
                    "SELECT start_ts, end_ts FROM data_gap WHERE feed=$1 AND exchange=$2 AND market=$3 AND symbol=$4"
                    " AND granularity=$5 AND detection_source=$6 AND start_ts < $8 AND end_ts > $7",
                    *ident.values(), PARTITION_DETECTION_SOURCE, ini, fin,
                )
            }
            if previos and previos != {(a, b) for a, b, _ in hijos}:
                # Partir otra vez solaparia hijos (K04 condena); saltarlo sin mas lo dejaba abierto PARA SIEMPRE (N2).
                info["salta"] = "particion_previa_distinta"
                info.update(await cierra_padres_teselados(conn, permitidos, [i for i, _, _ in u["filas"]]))
                continue
            async with conn.transaction():
                for a, b, x in hijos:
                    await record_data_gap(
                        conn, feed=ident["feed"], feed_class="cadence", exchange=ident["exchange"],
                        market=ident["market"], symbol=ident["symbol"], granularity=ident["granularity"],
                        start=a, end=b, evidence_type="missing_interval",
                        detection_reason=(
                            f"{PARTE_PROOF}: coverage measured in the store, {'present' if x else 'absent'} run; "
                            f"source horizon border {borde.isoformat()}; parents {mixtos}"
                        ),
                        detection_source=PARTITION_DETECTION_SOURCE, expected_cadence=plan.cadence,
                    )
            info["hijos"] = len(hijos)
            await reconcilia_hueco_entero(conn, plan, ident, ini, fin, RECUPERA_DETECTION_SOURCE)

            # Los ausentes, a la fuente, en tramos que no cruzan el borde: el de fuera vacio es la prueba de horizonte.
            ausentes: list[list] = []
            for a, b, x in hijos:
                if x:
                    continue
                if ausentes and ausentes[-1][1] == a and (a < borde) == (ausentes[-1][0] < borde):
                    ausentes[-1][1] = b
                else:
                    ausentes.append([a, b, 0, True])  # inicio, fin, filas devueltas, pedido entero
            mapa = {ident["symbol"]: ident["symbol"]}
            for run in ausentes:
                cursor = run[0]
                while cursor < run[1]:
                    if resumen["pedidas"] >= limite:
                        resumen["cortado_por_tope"] = True
                        run[3] = False
                        break
                    tope = min(cursor + plan.chunk, run[1])
                    s, e = int(cursor.timestamp()), int(tope.timestamp())
                    resumen["pedidas"] += 1
                    payload = await client.history(plan.endpoint, [ident["symbol"]], interval=plan.interval, start_ts=s, end_ts=e)
                    devueltos = source_response_buckets(payload, mapa, s, e).get(ident["symbol"], set())
                    if devueltos:
                        await plan.store(conn, payload, mapa, s, e, {})
                        run[2] += len(devueltos)
                    try:
                        marcas_de(payload, ident["symbol"], s, e)
                    except SinRespuesta:  # no habla de lo pedido: el tramo no queda preguntado entero (L76-A-R)
                        run[3] = False
                    cursor = tope
            if any(run[2] for run in ausentes):
                await reconcilia_hueco_entero(conn, plan, ident, ini, fin, RECUPERA_DETECTION_SOURCE)

            archivados = 0
            for a, b, devueltas, entero in ausentes:
                if b > borde or devueltas or not entero:
                    continue
                clave = tuple(ident.values())
                if clave not in controles:
                    resumen["pedidas"] += 1
                    controles[clave] = await _control(client, plan, ident["symbol"])
                filas_control, c_ini, c_fin = controles[clave]
                if filas_control <= 0:
                    info["fuente_muda"] = True  # sin control no hay prueba: se queda unresolved
                    continue
                archivados += await archive_beyond_source_horizon(
                    conn, **ident, window_start=a, window_end=b,
                    control_start=c_ini, control_end=c_fin, control_returned_rows=filas_control,
                )
            info["archivados_fuera_del_reloj"] = archivados

            cerrados, abiertos = 0, 0
            for gap_id in mixtos:
                try:
                    if await close_partitioned_gap(conn, gap_id=gap_id, proof_source=PARTE_PROOF) == "unrecoverable":
                        cerrados += 1
                except ValueError:
                    abiertos += 1
            info.update(padres_cerrados=cerrados, padres_abiertos=abiertos)
            tapan = await conn.fetch(
                f"SELECT start_ts, end_ts FROM data_gap WHERE feed=$1 AND exchange=$2 AND market=$3 AND symbol=$4"
                f" AND granularity=$5 AND {BLOQUEA_SQL} AND start_ts < $7 AND end_ts > $6",  # noqa: S608 -- constante
                *ident.values(), ini, fin,
            )
            presentes = await plan.almacenado(conn, ident, ini, fin)
            info["minutos_destapados"] = sum(1 for t in presentes if not any(r["start_ts"] <= t < r["end_ts"] for r in tapan))
            resumen["destapados"] = resumen.get("destapados", 0) + info["minutos_destapados"]
    return resumen


def escribe_latido(path: Path, datos: dict) -> None:
    """Entero o nada: la vigia nunca lee un latido a medio escribir."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(datos, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def archivo_del_latido(path: Path) -> dict | None:
    """Donde quedo la pasada que cierra lo agotado; sin latido legible, None (empieza otra: cerrar es idempotente)."""
    try:
        previo = json.loads(Path(path).read_text(encoding="utf-8")).get("archivo")
        return previo if isinstance(previo, dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def contraste_del_latido(path: Path) -> dict | None:
    """Lo que llevaba contado el contraste de lo publicado; sin latido legible, None (se vuelve a contar desde cero)."""
    try:
        previo = json.loads(Path(path).read_text(encoding="utf-8")).get("contraste_publico")
        return previo if isinstance(previo, dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def lee_malos(path: Path) -> dict[str, str]:
    """Los ficheros publicos que no valieron, y cuando. Aparte del latido: con el proveedor caido no se escribe ninguno."""
    try:
        malos = json.loads(Path(path).read_text(encoding="utf-8"))
        return malos if isinstance(malos, dict) else {}
    except (OSError, ValueError):
        return {}


def historia_del_latido(path: Path) -> str | None:
    """El cursor del conciliador que dejo la corrida anterior; sin latido legible, None (se recorre otra vez entera:
    cerrar es idempotente, solo cuesta tiempo)."""
    try:
        h = json.loads(Path(path).read_text(encoding="utf-8")).get("historia_conciliada")
        if h != "completa" and datetime.fromisoformat(h).tzinfo is None:
            return None
        return h
    except (OSError, ValueError, TypeError, AttributeError):
        return None


async def run(limite: int, opciones: dict | None = None) -> dict:
    empieza, settings = time.monotonic(), get_settings()
    pool = await create_pool(settings, application_name="coinalyze-recupera")
    limiter = PostgresSlidingWindowRateLimiter(pool, settings.COINALYZE_RATE_LIMIT_UNITS)
    f_malos, publico = LATIDO.with_name("publico-malos.json"), None
    if opciones is None and publico_activado():
        publico = Publico(malos=lee_malos(f_malos), contraste=contraste_del_latido(LATIDO))
    try:
        async with CoinalyzeClient(settings.COINALYZE_BASE_URL, settings.API_KEY, limiter) as client:
            async with pool.acquire() as conn:
                ahora = datetime.now(UTC)
                permitidos = frozenset(settings.SYMBOLS)
                if opciones is None:
                    resumen = await recupera(conn, client, ahora=ahora, permitidos=permitidos, limite=limite,
                                             historia=historia_del_latido(LATIDO),
                                             retencion_captura=timedelta(days=settings.DERIVADOS_RETENTION_DAYS),
                                             publico=publico)
                    previo = archivo_del_latido(LATIDO)
                    # Con un relleno nuestro aplazado por un candado no se cierra nada: una fila cerrada por horizonte ya no
                    # es candidata a rellenarse de la captura, y ese dato lo tenemos.
                    # Lo mismo si a la bolsa no se le pudo pedir todo en esta corrida (presupuesto, o un freno suyo).
                    if archiva_activado() and toca_archivar(previo, ahora) and not (
                            resumen.get("captura_aplazada") or resumen.get("publico_aplazado") or resumen.get("publico_ocupado")
                            or publico is not None and publico.red.parada):
                        async with CoinalyzeClient(settings.COINALYZE_BASE_URL, settings.API_KEY, Ritmo(limiter)) as lento:
                            queda = TOPE_CORRIDA_S - TOPE_GRUPO_S - (time.monotonic() - empieza)  # negativo: a la siguiente
                            resumen["archivo"] = await archiva_lo_agotado(conn, lento, ahora=ahora, permitidos=permitidos,
                                                                          previo=previo, tope_s=min(TOPE_ARCHIVO_S, queda))
                    elif previo is not None:
                        resumen["archivo"] = previo  # el latido se escribe entero: sin esto se perderia el cursor
                elif opciones["seco"]:
                    # En seco ni pregunta a la fuente ni escribe: la transaccion de solo lectura lo garantiza.
                    async with conn.transaction(readonly=True):
                        resumen = await parte(conn, client, ahora=ahora, permitidos=permitidos, limite=limite, **opciones)
                else:
                    resumen = await parte(conn, client, ahora=ahora, permitidos=permitidos, limite=limite, **opciones)
        resumen["ts"] = ahora.isoformat()
        return resumen
    finally:
        if publico is not None:
            publico.dias.close()
            vivos = {k: t for k, t in publico.malos.items() if publico.es_malo(k, datetime.now(UTC))}
            if vivos or f_malos.exists():
                escribe_latido(f_malos, vivos)
        await pool.close()


def _utc(texto: str) -> datetime:
    t = datetime.fromisoformat(texto)
    if t.tzinfo is None:
        raise argparse.ArgumentTypeError(f"{texto!r} sin zona: escribelo con Z o +00:00")
    return t.astimezone(UTC)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--limite", type=int, default=LIMITE_PETICIONES, help="peticiones a la fuente por corrida")
    p.add_argument("--parte", action="store_true", help="partir los huecos que cruzan el reloj de la fuente (recupera-r1)")
    p.add_argument("--seco", action="store_true", help="con --parte: solo cuenta lo que destaparia; no escribe ni pide")
    p.add_argument("--gap", type=int, action="append", default=[], help="con --parte: solo la union que contiene este id")
    p.add_argument("--desde", type=_utc, help="con --parte: solo uniones que acaban despues (ISO con zona)")
    p.add_argument("--hasta", type=_utc, help="con --parte: solo uniones que empiezan antes (ISO con zona)")
    OR.TR.argumento(p)
    a = p.parse_args()
    OR.TR.instala(a.techo)  # lo que pide a la bolsa; al proveedor no se le baja ningun fichero
    if not a.parte:
        if a.seco or a.gap or a.desde or a.hasta:
            p.error("--seco, --gap, --desde y --hasta van con --parte")
        resumen = asyncio.run(run(a.limite))
        # El latido solo si la corrida acabo: si falla, la vigia ve que deja de latir.
        escribe_latido(LATIDO, resumen)
    else:
        # --parte es a mano y no escribe latido: el de la vigia es el de la corrida normal.
        opciones = {"seco": a.seco, "gaps": frozenset(a.gap), "desde": a.desde, "hasta": a.hasta}
        resumen = asyncio.run(run(a.limite, opciones))
    print(json.dumps(resumen, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

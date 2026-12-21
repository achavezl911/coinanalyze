"""Las SERIES de mercado (fase 2, PR 25 · T16b): /api/ohlcv, /api/cvd, /api/cvd/spot, /api/cvd/divergence,
/api/oi, /api/liquidations y /api/whale/delta, con su sobre (declared_series_response). Movidas de app/api.py
sin cambiar ninguna respuesta; app/api.py las monta con include_router."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, HTTPException, Query, Request

from app import orderflow_lectura
from app.config import WHALE_THRESHOLD_MAP, WS_SYMBOL_MAP
from app.data_gaps import align_down, coverage_entry, declared_gap_windows, expected_buckets
from app.rutas.comun import (
    GAP_STATUS_CLEAN,
    GAP_STATUS_DECLARED,
    GAP_STATUS_NO_DATA,
    mask_gapped_series_rows,
    records,
    validate_symbol,
)

router = APIRouter()


HISTORICAL_INTERVALS = {
    "1min": timedelta(minutes=1),
    "3min": timedelta(minutes=3),
    "5min": timedelta(minutes=5),
    "15min": timedelta(minutes=15),
    # 18min no existe en Coinalyze (la API responde 400: solo 1min/5min/15min/30min/1hour/
    # 2hour/4hour/6hour/12hour/daily), asi que se construye resampleando 1min. La cuenta sale
    # exacta: 1440/18 = 80 velas por dia UTC, y como date_bin ancla en 1970-01-01T00:00:00Z
    # cada medianoche UTC cae justo en un limite de vela. No hay bucket a caballo entre dias.
    "18min": timedelta(minutes=18),
    "30min": timedelta(minutes=30),
    "1hour": timedelta(hours=1),
    "4hour": timedelta(hours=4),
}


def historical_interval_value(interval: str) -> timedelta:
    value = HISTORICAL_INTERVALS.get(interval)
    if value is None:
        raise HTTPException(status_code=422, detail="Invalid interval for historical endpoint")
    return value


OHLC_KEYS = ("open", "high", "low", "close")


def unpriced_candles_are_not_covered(rows: list[dict[str, Any]]) -> None:
    """Una vela sin precio no esta completa ni cubierta, aunque haya filas de 1 min debajo.

    Medido en 140 el 2026-11-18 (BTC, 5 min, apagon 11-16 15:30Z -> 11-18 01:25Z): 278 cubos
    salian con OHLC nulo (el hueco declarado los enmascara) y a la vez is_complete=true y
    coverage_pct=100, porque sample_count se cuenta antes de enmascarar. Un lector que se fia
    de la cobertura los tomaba por velas cerradas y buenas. Aqui la cobertura es la del precio
    SERVIDO: sin precio, 0 muestras, 0 % e incompleta.
    """
    for row in rows:
        if any(row.get(key) is None for key in OHLC_KEYS):
            row["sample_count"] = 0
            row["is_complete"] = False
            row["coverage_pct"] = Decimal("0.0")


GAP_STATUS_UNDECLARED = "undeclared"
# Tope de la comprobacion bucket a bucket. Con los limites de los endpoints la ventana
# mas larga son 96 000 buckets (/api/oi con 2000 velas de 4hour, contadas en sus cubos
# nativos de 5 min); si alguna vez sale de aqui es que una fila trae un bucket absurdo, y
# entonces se devuelven las cuentas sin el detalle en vez de barrer un millon de instantes.
MAX_BUCKET_SWEEP = 100_000
# EL RETRASO NORMAL DE CADA FEED (M-03 paso 2, P08). La ventana PEDIDA acaba en el ultimo cubo
# cerrado, y un feed sano llega tarde: sus ultimos cubos cerrados aun no tienen fila. Medido en
# 140 por el operador (sobre servido cada 60 s, 2026-11-24 05:27Z a 11-25 04:22Z, 1367
# muestras por ruta, BTC): ohlcv y cvd 1min edad p99 36-37 s, max 94 s, sin declarar max 1;
# cvd/spot y whale/delta 1min edad p99 161-166 s, max 215 s, sin declarar max 4;
# liquidations 1hour (rala, con latido) edad max 279 s, sin declarar 0; oi pedido a 1min edad
# 395-814 s (su cubo nativo es de 5 min y se publica hasta ~574 s despues de cerrar).
# Tolerancia, decision del operador con margen sobre lo medido: 120 s (ohlcv_1min) y 300 s
# (spot_trades). Las de liquidations (300 s, su max medido 279 s; los ceros los sigue dando su
# latido) y open_interest_5min (600 s) son de SOBRE R2. Se pasan a cubos por arriba,
# ceil(s / cubo): a 1min dan 2 y 5; a 1hour, 1 (la ultima hora, que el barrido o el ultimo
# minuto aun no cubren entera, puede no tener fila sin que falte nada). El sobre deja de decir clean/complete cuando la ventana pedida tiene MAS
# cubos sin fila que esos. Un feed fuera de esta tabla se juzga como antes: solo lo servido.
RETRASO_TOLERADO = {
    "ohlcv_1min": 120,
    "spot_trades": 300,
    "liquidations": 300,
    "open_interest_5min": 600,
}
# La cadencia a la que EXISTE el dato. Pedido mas fino, cuatro de cada cinco cubos de 1min del
# OI no pueden tener fila: no es una perdida, asi que el sobre se juzga en el cubo nativo. Y
# pedido mas grueso, una vela de 15min con 2 de sus 3 muestras tiene fila y le falta un dato:
# /api/oi pasa las horas de sus muestras y se cuentan esas, no las velas (Z4-09).
CADENCIA_NATIVA = {"open_interest_5min": timedelta(minutes=5)}


def cubos_tolerados(feed: str, paso: timedelta) -> int | None:
    """Cuantos cubos de ``paso`` puede llevar de retraso un feed sano. None: no se juzga."""
    segundos = RETRASO_TOLERADO.get(feed)
    if segundos is None:
        return None
    return -(-segundos // int(paso.total_seconds()))


def minutos_de_las_filas(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Lo que el sobre tiene que decir sobre los MINUTOS que sus filas declaran ausentes.

    EL SOBRE Y LA FILA HABLAN DE COSAS DISTINTAS CON LA MISMA PALABRA, y hasta el 2026-09-10
    la unidad habia que adivinarla: `coverage.served_window.complete` cuenta CUBOS -estan los
    384 que se esperaban- y `missing_minutes` de cada fila cuenta MINUTOS dentro de SU cubo
    -14 de 15-. Las dos afirmaciones son ciertas a la vez y no se contradicen. Por eso el sobre
    declara ahora su `unit` y, al lado, cuantos cubos traen minutos ausentes y cuantos minutos
    son en total. `complete` NO cambia de significado: sigue siendo cosa de cubos.

    LOS TRES ESTADOS DEL CONTADOR POR FILA, medidos en 140 el 2026-09-10 sobre las 576 filas de
    /api/whale/delta?interval=5min: 573 traen un entero 0, 1 trae un entero 1, y **2 traen
    NULO** -los dos cubos mas recientes, que todavia se estan llenando-. Un NULO NO es un cero:
    es «no se pudo medir», y sumarlo como cero seria inventar un dato tranquilizador justo en
    los cubos donde menos se sabe. Se cuenta aparte y se declara.
    """
    con_falta = minutos = sin_medir = 0
    declaran = False
    for fila in rows:
        if "missing_minutes" not in fila:
            continue
        declaran = True
        valor = fila["missing_minutes"]
        if valor is None:
            sin_medir += 1
        elif valor > 0:
            con_falta += 1
            minutos += valor
    if not declaran:
        # La serie no publica minutos por fila. Se dice la unidad igual: el que lee no tiene
        # por que saber de antemano en que habla este bloque.
        return {"unit": "bucket"}
    return {
        "unit": "bucket",
        "buckets_con_minutos_incompletos": con_falta,
        "missing_minutes_total": minutos,
        "buckets_con_minutos_sin_medir": sin_medir,
    }


def tramo_certificado(barrido: dict[str, Any] | None) -> tuple[datetime, datetime] | None:
    """[desde, hasta) que el ultimo barrido certifica, solo si acabo ok. Fuera de ahi, sin fila no es cero."""
    if barrido and barrido.get("estado") == "ok" and barrido.get("desde") and barrido.get("hasta"):
        return barrido["desde"], barrido["hasta"]
    return None


def cubos_sin_fila(
    inicio: datetime,
    cubos: int,
    paso: timedelta,
    presentes: set[datetime],
    declared: list[dict[str, Any]],
    certificado: tuple[datetime, datetime] | None,
) -> tuple[int, int, int] | None:
    """Los cubos de ``[inicio, inicio + cubos x paso)`` que no traen fila: (faltan, sin declarar, ceros).

    Es la MISMA cuenta para la ventana servida y para la pedida (Z4-17): un cubo sin fila que cae entero
    en lo certificado por el barrido es un cero medido y no falta; los demas faltan, y son «sin declarar»
    los que no toca ningun hueco declarado. None: la ventana pasa de MAX_BUCKET_SWEEP y no se recorre.
    """
    if cubos > MAX_BUCKET_SWEEP:
        return None
    ventanas = [
        (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]))
        for item in declared
    ]
    faltan = sin_declarar = ceros = 0
    for n in range(cubos):
        cubo = inicio + n * paso
        final = cubo + paso
        if cubo in presentes:
            continue
        if certificado and certificado[0] <= cubo and final <= certificado[1]:
            ceros += 1
            continue
        faltan += 1
        if not any(a < final and b > cubo for a, b in ventanas):
            sin_declarar += 1
    return faltan, sin_declarar, ceros


async def lo_pedido(
    conn: asyncpg.Connection,
    starts: list[datetime],
    *,
    bucket: timedelta,
    paso: timedelta,
    limit: int | None,
    ahora: datetime | None,
    barrido: dict[str, Any] | None,
    feed: str,
    exchanges: tuple[str, ...],
    market: str,
    symbol: str,
    corte: datetime | None = None,
) -> dict[str, Any]:
    """La EDAD del sobre y la ventana PEDIDA, al lado de la servida (M-03).

    La ventana servida sale de las filas: si el proveedor se para, la ultima fila se queda
    atras, la ventana con ella, y el hueco del final queda FUERA de lo que se mira. Por eso
    aqui se dice de cuando es lo ultimo servido (`as_of`, `age_seconds`) y se cuentan los
    cubos de lo que se PIDIO -[fin - limit x bucket, fin), con fin el ultimo cubo cerrado-
    que no traen fila ni hueco declarado; el cubo en formacion no cuenta. El veredicto lo
    pone `declared_series_response` con `cubos_tolerados` (P08). `_faltan` son los cubos
    sin fila, declarados o no; no sale en el sobre. ``starts`` son los comienzos de lo servido y
    ``paso`` el cubo en que se cuentan: el de la vela, o el nativo del feed cuando es el que
    manda (el OI, a cualquier escala: `undeclared_buckets` cuenta cubos de 5 min). ``corte`` es
    donde el limite de velas corto lo servido: lo de antes no se pidio y no puede faltar.

    ``barrido`` es el latido de una serie RALA (/api/liquidations: sin fila = cero, pero
    solo donde el latido `ingest:liquidations_history` lo certifica con estado ok). Ahi la
    edad es la del barrido y un cubo sin fila dentro de lo certificado no falta.
    """
    ahora = ahora or datetime.now(UTC)
    certificado = tramo_certificado(barrido)
    finales = [m for m in (starts[-1] + paso if starts else None, certificado and certificado[1]) if m]
    # El cubo en curso acaba en el futuro: lo servido llega, como mucho, hasta ahora.
    as_of = min(max(finales), ahora) if finales else None
    bloque: dict[str, Any] = {
        "as_of": as_of.isoformat() if as_of else None,
        "age_seconds": int((ahora - as_of).total_seconds()) if as_of else None,
        "requested_window": None,
        "_faltan": None,
    }
    if limit is None or limit <= 0:
        return bloque
    pasos = -(-(limit * bucket) // paso)
    fin = align_down(ahora, paso)
    inicio = fin - pasos * paso
    if corte and inicio < corte < fin:
        inicio = corte
        pasos = expected_buckets(inicio, fin, paso)
    declared = await declared_gap_windows(
        conn, feed=feed, exchanges=exchanges, market=market, symbol=symbol, start=inicio, end=fin
    )
    presentes = {align_down(s, paso) for s in starts}
    cuenta = cubos_sin_fila(inicio, pasos, paso, presentes, declared, certificado)
    faltan, undeclared, _ = cuenta or (None, None, 0)
    bloque["requested_window"] = {
        "window_start": inicio.isoformat(),
        "window_end": fin.isoformat(),
        "limit": limit,
        "declared": declared,
        "undeclared_buckets": undeclared,
    }
    bloque["_faltan"] = faltan
    return bloque


async def declared_series_response(
    conn: asyncpg.Connection,
    rows: list[dict[str, Any]],
    *,
    interval: str,
    bucket: timedelta,
    feed: str,
    exchanges: tuple[str, ...],
    market: str,
    symbol: str,
    gap_symbol: str | None = None,
    limit: int | None = None,
    ahora: datetime | None = None,
    rala: bool = False,
    nativos: list[datetime] | None = None,
) -> dict[str, Any]:
    """El sobre de una serie: las filas, la cobertura de su ventana y sus huecos.

    ``gap_symbol`` es la identidad con la que se apunto el hueco cuando no coincide con
    el simbolo pedido: las series de spot se guardan con el simbolo de websocket.
    ``limit`` y ``ahora`` van a `lo_pedido`: la edad y la ventana pedida. ``rala`` es
    /api/liquidations: sin fila = cero solo donde lo certifica el latido de su historia.
    ``nativos`` son las horas de las muestras que hay detras de las filas, para un feed con
    CADENCIA_NATIVA: con ellas la cobertura no depende de la escala a la que se dibuja.
    """
    barrido = await orderflow_lectura._barrido_liquidaciones(conn) if rala else None
    identidad = gap_symbol or symbol
    starts = sorted(
        row["bucket"].astimezone(UTC) for row in rows if isinstance(row.get("bucket"), datetime)
    )
    # Pedido mas fino que su cadencia nativa (el OI a 1min), la ventana servida tambien se
    # cuenta en cubos nativos: los cuatro minutos sin fila de cada cinco no faltan.
    paso = max(bucket, CADENCIA_NATIVA.get(feed, bucket))
    corte = None
    if nativos is not None:
        paso = CADENCIA_NATIVA[feed]
        # Desde el primer cubo nativo que cabe en la primera vela: si es el que falta, se ve.
        primero = align_down(starts[0] + paso - timedelta(microseconds=1), paso) if starts else None
        starts = sorted(m.astimezone(UTC) for m in nativos)
        # Con la vela en curso servida, la mas antigua de las pedidas ya no cabe en el limite: sus
        # muestras nativas no faltan. A 5min o menos no hay vela partida y no hace falta.
        if limit is not None and len(rows) >= limit and bucket > paso:
            corte = primero
    pedido = await lo_pedido(
        conn,
        starts,
        bucket=bucket,
        paso=paso,
        limit=limit,
        ahora=ahora,
        barrido=barrido,
        feed=feed,
        exchanges=exchanges,
        market=market,
        symbol=identidad,
        corte=corte,
    )
    if not starts:
        return {
            "symbol": symbol,
            "interval": interval,
            "rows": rows,
            # served_window a null y la unidad dicha igual: la ausencia de ventana no
            # convierte el bloque en mudo sobre en que habla.
            "coverage": {"served_window": None, "unit": "bucket"},
            "data_gaps": {
                "feed": feed,
                "exchanges": list(exchanges),
                "market": market,
                "symbol": identidad,
                "window_start": None,
                "window_end": None,
                "status": GAP_STATUS_NO_DATA,
                "declared": [],
                "undeclared_buckets": None,
                "as_of": pedido["as_of"],
                "age_seconds": pedido["age_seconds"],
                "requested_window": pedido["requested_window"],
            },
        }
    starts = sorted({align_down(s, paso) for s in starts})
    window_start = starts[0] if nativos is None else primero
    window_end = starts[-1] + paso
    esperados = expected_buckets(window_start, window_end, paso)
    declared = await declared_gap_windows(
        conn,
        feed=feed,
        exchanges=exchanges,
        market=market,
        symbol=identidad,
        start=window_start,
        end=window_end,
    )
    cuenta = cubos_sin_fila(
        window_start, esperados, paso, set(starts), declared, tramo_certificado(barrido)
    )
    _, undeclared, ceros = cuenta or (None, None, 0)
    if undeclared:
        # Faltan buckets que NADIE apunto. Es el caso de /api/whale/delta: spot_trades_agg
        # pierde minutos y no hay detector que los escriba en data_gap, asi que "no hay
        # huecos declarados" no significa "no falta nada" y aqui se dice cual de las dos.
        status = GAP_STATUS_UNDECLARED
    elif declared:
        status = GAP_STATUS_DECLARED
    else:
        status = GAP_STATUS_CLEAN
    # P08: lo servido puede estar entero y llegar 8 h tarde. Si la ventana PEDIDA tiene mas
    # cubos sin fila que el retraso normal de su feed, el sobre no dice clean ni complete:
    # undeclared si lo que sobra no lo apunto nadie, declared si lo tapa un hueco declarado.
    tolerados = cubos_tolerados(feed, paso)
    sin_fila = pedido["_faltan"]
    sin_declarar = (pedido["requested_window"] or {}).get("undeclared_buckets")
    atrasada = tolerados is not None and sin_fila is not None and sin_fila > tolerados
    if atrasada and sin_declarar is not None and sin_declarar > tolerados:
        status = GAP_STATUS_UNDECLARED
    elif atrasada and status == GAP_STATUS_CLEAN:
        status = GAP_STATUS_DECLARED
    # Un cero certificado es un cubo observado: se midio y no hubo nada.
    servida = coverage_entry(
        window_start, window_end, sources=((feed, esperados, len(starts) + ceros),)
    )
    if atrasada:
        servida["complete"] = False
    return {
        "symbol": symbol,
        "interval": interval,
        "rows": rows,
        "coverage": {"served_window": servida | minutos_de_las_filas(rows)},
        "data_gaps": {
            "feed": feed,
            "exchanges": list(exchanges),
            "market": market,
            "symbol": identidad,
            "window_start": window_start.isoformat(),
            "window_end": window_end.isoformat(),
            "status": status,
            "declared": declared,
            "undeclared_buckets": undeclared,
            "as_of": pedido["as_of"],
            "age_seconds": pedido["age_seconds"],
            "requested_window": pedido["requested_window"],
        },
    }


@router.get("/api/ohlcv")
async def ohlcv(
    request: Request,
    symbol: str,
    interval: str = "5min",
    limit: Annotated[int, Query(ge=10, le=2000)] = 288,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    bucket = historical_interval_value(interval)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            -- inicio de cada barra con filas, de la ultima hacia atras: un salto por la clave primaria. La sonda va por
            -- (symbol, interval, ts) < (...) y ORDER BY de la clave entera, que solo sirve ese indice: con symbol = $1 el plan
            -- puede bajar por el de ts, y donde ya no hay velas del simbolo lo recorre entero. El CASE: la fila es de otro.
            WITH RECURSIVE r(n, lo) AS (
              SELECT 1, date_bin($2::interval, (SELECT CASE WHEN symbol=$1 AND interval='1min' THEN ts END FROM ohlcv WHERE (symbol, interval, ts) <= ($1, '1min', 'infinity') ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1),
                                 '1970-01-01'::timestamptz)
              UNION ALL SELECT n + 1, date_bin($2::interval, (SELECT CASE WHEN symbol=$1 AND interval='1min' THEN ts END FROM ohlcv WHERE (symbol, interval, ts) < ($1, '1min', r.lo) ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1),
                                               '1970-01-01'::timestamptz) FROM r WHERE n < $3 AND lo IS NOT NULL
            ), grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                (array_agg(open ORDER BY ts))[1] AS open,
                MAX(high) AS high, MIN(low) AS low,
                (array_agg(close ORDER BY ts DESC))[1] AS close,
                SUM(volume * close) AS volume_usd,
                -- La cobertura cuenta muestras CON precio: una fila de 1 min sin OHLC no es un minuto.
                COUNT(*) FILTER (WHERE open IS NOT NULL AND high IS NOT NULL
                                   AND low IS NOT NULL AND close IS NOT NULL)::int AS sample_count,
                $4::int AS expected_count,
                MAX(ts) AS last_sample
              FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts >= (SELECT min(lo) FROM r)  -- cota de tiempo
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            )
            SELECT *,
              -- Una vela derivada no es una vela cerrada. Sin estos campos, un bucket con
              -- 2 de 5 minutos (o el que esta abriendose ahora) era indistinguible de uno
              -- completo y alimentaba ATR, estructura, rupturas y perfiles.
              (sample_count = expected_count) AS is_complete,
              (bucket + $2::interval <= now()) AS is_closed,
              round(sample_count::numeric * 100 / expected_count, 1) AS coverage_pct
            FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
            int(bucket.total_seconds() // 60),
        )
        result = records(rows)
        # Un bucket con hueco declarado no puede seguir devolviendo precios como si
        # nada: sample_count y coverage_pct son material para ADIVINAR la cobertura,
        # y adivinar es justo lo que el panel no debe tener que hacer. Aqui la vela
        # entera se pone a null, que es una afirmacion y no una pista.
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            value_keys=("open", "high", "low", "close", "volume_usd"),
        )
        unpriced_candles_are_not_covered(result)
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            limit=limit,
        )


@router.get("/api/cvd")
async def cvd(
    request: Request,
    symbol: str,
    interval: str = "5min",
    limit: Annotated[int, Query(ge=10, le=3000)] = 576,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    bucket = historical_interval_value(interval)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            -- inicio de cada barra con filas, de la ultima hacia atras: un salto por la clave primaria. La sonda va por
            -- (symbol, interval, ts) < (...) y ORDER BY de la clave entera, que solo sirve ese indice: con symbol = $1 el plan
            -- puede bajar por el de ts, y donde ya no hay velas del simbolo lo recorre entero. El CASE: la fila es de otro.
            WITH RECURSIVE r(n, lo) AS (
              SELECT 1, date_bin($2::interval, (SELECT CASE WHEN symbol=$1 AND interval='1min' THEN ts END FROM ohlcv WHERE (symbol, interval, ts) <= ($1, '1min', 'infinity') ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1),
                                 '1970-01-01'::timestamptz)
              UNION ALL SELECT n + 1, date_bin($2::interval, (SELECT CASE WHEN symbol=$1 AND interval='1min' THEN ts END FROM ohlcv WHERE (symbol, interval, ts) < ($1, '1min', r.lo) ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1),
                                               '1970-01-01'::timestamptz) FROM r WHERE n < $3 AND lo IS NOT NULL
            ), grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     -- ORDER BY ts: una suma de flotantes depende del orden; en el de ts (no en el de la tabla
                     -- ni en el del plan) el ultimo bit no cambia de una llamada a otra
                     SUM(delta * close ORDER BY ts) AS delta_usd
              FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts >= (SELECT min(lo) FROM r)  -- cota de tiempo
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            )
            SELECT bucket,delta_usd,SUM(delta_usd) OVER (ORDER BY bucket) AS cvd
            FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
        )
        result = records(rows)
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            value_keys=("delta_usd",),
            cumulative_keys=("cvd",),
        )
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            limit=limit,
        )


# MARGEN DE ASENTAMIENTO de spot_trades_agg, en minutos. Un cubo no declara minutos ausentes
# hasta que ha terminado Y ha pasado este margen, porque el colector escribe con retraso y su
# ultimo minuto tarda en aparecer.
#
# MEDIDO, no elegido: `now() - max(ts)` en cinco muestras separadas 20 s el 2026-09-08T21:1xZ dio
# 3.34, 3.68, 4.02, 3.36 y 3.70 minutos, y las TRES monedas dieron exactamente el mismo valor en
# cada muestra -mismo colector, mismo volcado-. Diez minutos son mas del doble del peor caso.
#
# Si el colector se cae y el frente se retrasa mas de esto, los cubos de esa franja SI saldran
# con hueco. Es lo correcto: entonces el dato falta de verdad y quien lea la serie tiene que
# saberlo.
MINUTOS_DE_ASENTAMIENTO = 10

@router.get("/api/cvd/spot")
async def cvd_spot(
    request: Request,
    symbol: str,
    interval: str = "5min",
    limit: Annotated[int, Query(ge=10, le=3000)] = 576,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    ws_symbol = WS_SYMBOL_MAP[selected]
    bucket = historical_interval_value(interval)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(buy_vol_usd-sell_vol_usd) AS delta_usd,
                     -- LAS MISMAS CUATRO QUE /api/whale/delta, y por el mismo motivo: esta
                     -- ruta lee spot_trades_agg con el MISMO WHERE que ella, o sea la unica
                     -- tabla -con futures_trades_agg- que declara cobertura por segundo. Sin
                     -- esto, un cubo construido sobre minutos cortos es indistinguible de uno
                     -- completo, y `spot_trades` no tiene detector de huecos que lo delate por
                     -- otra via: data_gap no tiene ni una fila suya (medido en 140).
                     -- Publicarlo en una ruta y no en la otra era que la misma pregunta
                     -- tuviera dos respuestas segun por donde entres.
                     MIN(covered_seconds) AS covered_seconds_min,
                     count(*) FILTER (WHERE covered_seconds < 60) AS short_minutes,
                     -- los NULOS aparte: `covered_seconds < 60` no los satisface, y sin esta
                     -- linea un cubo de legado saldria min=null short=0, IDENTICO a uno
                     -- completo de verdad. "No falta nada" y "no lo se" no son lo mismo.
                     count(*) FILTER (WHERE covered_seconds IS NULL) AS unknown_minutes,
                     -- y las tres de arriba solo saben de minutos PRESENTES: el minuto que no
                     -- llega a existir como 'combined' no suma en ninguna.
                     -- K52c/2026-09-08: LOS MINUTOS QUE NO ESTAN. Las tres cuentas de
                     -- arriba son agregados SOBRE LAS FILAS DEL CUBO, y ningun agregado puede
                     -- ver una fila que no esta en el grupo. No estan mal calculadas: contestan
                     -- otra pregunta. Para ver un minuto AUSENTE hace falta un ESPERADO, y el
                     -- esperado no esta en los datos: esta en el ancho del cubo.
                     --
                     -- SALE DE $2 Y NO DE UNA CONSTANTE: /api/whale/delta sirve cubos de 15 min
                     -- y /api/cvd/spot de 5, asi que un numero fijo seria correcto en una ruta
                     -- y falso en la otra.
                     (EXTRACT(EPOCH FROM $2::interval) / 60)::int AS minutes_expected,
                     -- Y SOLO SI EL CUBO YA TERMINO Y SE ASENTO. El ultimo cubo de CADA
                     -- respuesta tiene menos minutos de los que tendra -aun no han pasado- y
                     -- contarlo como hueco sacaria un falso positivo en el 100 % de las
                     -- respuestas. El criterio es TEMPORAL y no posicional: «el ultimo no
                     -- cuenta» se cae con otro limit, otro interval o si el orden cambia; esto
                     -- vale igual sea cual sea la posicion de la fila.
                     -- NULL significa «todavia no se puede decir», que NO es cero.
                     CASE WHEN date_bin($2::interval, ts, '1970-01-01'::timestamptz) + $2::interval
                               <= now() - make_interval(mins => $4)
                          THEN GREATEST((EXTRACT(EPOCH FROM $2::interval) / 60)::int - count(*), 0)
                     END AS missing_minutes,
                     count(*) AS minutes_present
              FROM spot_trades_agg
              WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND interval='1min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            )
            -- LAS SEIS SE ARRASTRAN POR EL SELECT EXTERIOR A MANO. whale/delta hace
            -- `SELECT * FROM grouped` y aqui el exterior enumera columnas porque necesita la
            -- ventana del acumulado, asi que una copia ciega de su SQL las habria perdido
            -- justo aqui, sin error y sin aviso.
            SELECT bucket,delta_usd,SUM(delta_usd) OVER (ORDER BY bucket) AS cvd,
                   covered_seconds_min,short_minutes,unknown_minutes,minutes_present,
                   -- LAS DOS NUEVAS, A MANO Y AQUI: el comentario de arriba avisa de que este
                   -- SELECT enumera columnas, asi que añadirlas solo al WITH las habria perdido
                   -- en esta ruta sin error y sin aviso, y la misma pregunta habria tenido dos
                   -- respuestas segun por donde entres. Que es justo lo que este bloque existe
                   -- para impedir.
                   minutes_expected,missing_minutes
            FROM grouped ORDER BY bucket
            """,
            ws_symbol,
            bucket,
            limit,
            MINUTOS_DE_ASENTAMIENTO,
        )
        result = records(rows)
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=ws_symbol,
            value_keys=("delta_usd",),
            cumulative_keys=("cvd",),
        )
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=selected,
            gap_symbol=ws_symbol,
            limit=limit,
        )


# Lo que deja de saberse en /api/cvd/divergence cuando a una pata le falta algo: su acumulado y la diferencia. Es la
# misma lista para el hueco declarado en data_gap y para el minuto ausente que nadie apunto.
ACUMULADOS_FUT = ("cvd_fut", "cvd_diff")
ACUMULADOS_SPOT = ("cvd_spot", "cvd_diff")


def anula_desde_el_minuto_ausente(rows: list[dict[str, Any]], bucket: timedelta) -> dict[str, int]:
    """El minuto que falta en una pata se trata como un hueco declarado, este o no en data_gap (Z4-08).

    Un acumulado al que le falta un minuto no se recupera: vale null desde el cubo del minuto ausente hasta el final
    de lo servido, igual que hace mask_gapped_series_rows con ``cumulative_keys``. Cada fila trae cuantos minutos
    vio cada pata desde el principio de la ventana (`fut_vistos`, `spot_vistos`); si son menos que los que caben,
    falta alguno. Las dos cuentas se quitan de la fila -no salen en la respuesta- y se devuelven las de la ventana
    entera, que son los minutos observados de `coverage`.
    """
    vistos = {"fut_vistos": 0, "spot_vistos": 0}
    for row in rows:
        esperados = expected_buckets(rows[0]["bucket"], row["bucket"] + bucket, timedelta(minutes=1))
        for cuenta, acumulados in (("fut_vistos", ACUMULADOS_FUT), ("spot_vistos", ACUMULADOS_SPOT)):
            vistos[cuenta] = int(row.pop(cuenta))
            if vistos[cuenta] < esperados:
                for clave in acumulados:
                    row[clave] = None
    return vistos


@router.get("/api/cvd/divergence")
async def cvd_divergence(
    request: Request,
    symbol: str,
    interval: str = "5min",
    limit: Annotated[int, Query(ge=10, le=3000)] = 576,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    ws_symbol = WS_SYMBOL_MAP[selected]
    bucket = historical_interval_value(interval)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH bounds AS (
              SELECT LEAST(
                (SELECT MAX(ts)+interval '1 minute' FROM ohlcv
                 WHERE symbol=$1 AND interval='1min'),
                (SELECT MAX(ts)+interval '1 minute' FROM spot_trades_agg
                 WHERE symbol=$2 AND exchange='combined' AND venue_count=2 AND interval='1min')
              ) AS complete_until
            ), fut AS (
              -- count(*) son MINUTOS: la clave primaria deja una sola fila de 1min por instante
              SELECT date_bin($3::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(delta*close) AS value, count(*) AS minutos
              FROM ohlcv WHERE symbol=$1 AND interval='1min'
              GROUP BY 1
            ), spot AS (
              -- OJO al repetir esta consulta a mano: el simbolo de la pata de contado es el de websocket
              -- ('BTC'), no el de derivados ('BTCUSDT_PERP.A'). Con el de derivados da 0 filas y la pata
              -- parece muerta cuando esta sana.
              SELECT date_bin($3::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(buy_vol_usd-sell_vol_usd) AS value, count(*) AS minutos
              FROM spot_trades_agg
              WHERE symbol=$2 AND exchange='combined' AND venue_count=2 AND interval='1min'
              GROUP BY 1
            ), joined AS (
              SELECT bucket
              FROM fut JOIN spot USING(bucket),bounds
              WHERE bucket+$3::interval <= bounds.complete_until
              ORDER BY bucket DESC LIMIT $4
            ), ventana AS (
              SELECT min(bucket) AS ini,max(bucket) AS fin FROM joined
            ), fut_acumulado AS (
              -- cada pata acumula TODOS sus cubos de la ventana, tambien el que no llega a ser fila porque le
              -- falta entero a la otra: ni su volumen ni sus minutos se pierden en los cubos de detras. Los
              -- minutos van en esta misma consulta para que uno que llega entre dos lecturas no salga ausente
              -- en la suma y presente en la cobertura.
              SELECT bucket,SUM(value) OVER (ORDER BY bucket) AS cvd_fut,
                     SUM(minutos) OVER (ORDER BY bucket) AS fut_vistos
              FROM fut,ventana WHERE bucket BETWEEN ini AND fin
            ), spot_acumulado AS (
              SELECT bucket,SUM(value) OVER (ORDER BY bucket) AS cvd_spot,
                     SUM(minutos) OVER (ORDER BY bucket) AS spot_vistos
              FROM spot,ventana WHERE bucket BETWEEN ini AND fin
            )
            SELECT bucket,cvd_fut,cvd_spot,cvd_spot-cvd_fut AS cvd_diff,fut_vistos,spot_vistos
            FROM joined JOIN fut_acumulado USING(bucket) JOIN spot_acumulado USING(bucket) ORDER BY bucket
            """,
            selected,
            ws_symbol,
            bucket,
            limit,
        )
        result = records(rows)
        vistos = anula_desde_el_minuto_ausente(result, bucket)
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            cumulative_keys=ACUMULADOS_FUT,
        )
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=ws_symbol,
            cumulative_keys=ACUMULADOS_SPOT,
        )
        # K43 · esta ruta servia un ARRAY PELADO: no tenia donde declarar su ventana, que es
        # justo lo que la familia SERIE promete. Ahora va en sobre. La cobertura lleva las DOS
        # patas por separado porque la serie es un JOIN de futuros y contado: un minuto falta
        # si falta en CUALQUIERA de los dos, y con una sola cifra no se sabria cual fallo.
        # Se cuentan MINUTOS, la cadencia a la que existen los dos feeds, y no cubos: un cubo de
        # 5 min con 4 minutos salia entero (Z4-08). Los observados salen de las tablas FUENTE y no
        # de las filas servidas: las filas ya vienen enmascaradas, o sea que contarlas diria que
        # esta todo mientras se pinta un null.
        cobertura = None
        if result:
            ventana_ini = result[0]["bucket"]
            ventana_fin = result[-1]["bucket"] + bucket
            esperados = expected_buckets(ventana_ini, ventana_fin, timedelta(minutes=1))
            cobertura = coverage_entry(
                ventana_ini,
                ventana_fin,
                sources=(
                    ("ohlcv_1min", esperados, vistos["fut_vistos"]),
                    ("spot_trades", esperados, vistos["spot_vistos"]),
                ),
            )
    return {
        "symbol": selected,
        "interval": interval,
        "rows": result,
        "coverage": {"served_window": cobertura, "status": None if result else "no_data"},
    }


@router.get("/api/oi")
async def oi(
    request: Request,
    symbol: str,
    interval: str = "15min",
    limit: Annotated[int, Query(ge=10, le=2000)] = 384,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    bucket = historical_interval_value(interval)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     (array_agg(oi_close ORDER BY ts DESC))[1] AS oi,
                     -- las horas de las muestras de la vela: con ellas se cuenta la cobertura; no se sirven
                     array_agg(ts) AS muestras
              FROM open_interest WHERE symbol=$1 AND interval='5min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            ) SELECT * FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
        )
        result = records(rows)
        nativos = [ts for row in result for ts in row.pop("muestras")]
        # open_interest sale de la fuente binance (upsert_ohlc_metric con la clave
        # "oi"); la de bybit va a su propia tabla y no la sirve este endpoint, asi
        # que enmascarar por bybit aqui bloquearia por un hueco que no afecta al dato
        # que se esta devolviendo.
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="open_interest_5min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            value_keys=("oi",),
        )
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="open_interest_5min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            limit=limit,
            nativos=nativos,
        )


@router.get("/api/liquidations")
async def liquidation_series(
    request: Request,
    symbol: str,
    interval: str = "1hour",
    limit: Annotated[int, Query(ge=10, le=1000)] = 336,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    bucket = historical_interval_value(interval)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(long_liq) AS long_liq,SUM(short_liq) AS short_liq
              FROM liquidations WHERE symbol=$1 AND interval='5min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            ) SELECT * FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
        )
        result = records(rows)
        # Las liquidaciones son un flujo de EVENTOS, y su hueco se apunta como
        # event_stream desde scalp_collector.safe_liq_put (queue_full) en binance y
        # bybit. Una suma a la que le falta un evento no es una suma menor: es una
        # suma que no se sabe. Los dos exchanges cuentan porque el endpoint suma los
        # dos, asi que perder uno ya invalida el bucket.
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="liquidations",
            exchanges=("binance", "bybit"),
            market="perpetual",
            symbol=selected,
            value_keys=("long_liq", "short_liq"),
        )
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="liquidations",
            exchanges=("binance", "bybit"),
            market="perpetual",
            symbol=selected,
            limit=limit,
            rala=True,
        )


def declarar_tramo_no_medible(
    payload: dict[str, Any], ws_symbol: str, brutos: list[float]
) -> None:
    """EL CERO NO ES UNA RESPUESTA.

    `coverage` y `data_gaps` hablan del FEED y dicen la verdad -llega entero-, pero de ahi un
    consumidor deducia "medido, y no hubo manos grandes". Es lo contrario: el umbral exige UNA
    OPERACION SUELTA de `whale_threshold_usd` -5 000 000 USD en BTC- y en spot eso no pasa nunca.

    MEDIDO el 2026-09-07 contra 140, en 7 dias: BTC 0 de 20 118 minutos con tramo, ETH 3 de
    20 117, SOL 65 de 20 118. Y en metrics_snapshot, 24 h: BTC 0 de 1727 filas con
    whale_intensity, SOL 1727 de 1727.

    EL CONTROL QUE DECIDE es el FUTURO DEL MISMO BTC en los mismos 7 dias: su umbral es
    `large_trade_threshold_usd` = 1 000 000 -CINCO VECES MENOR- y dispara 117 de 4 340 minutos.
    Mismo activo, mismos dias, misma idea de «una operacion grande»: el futuro la ve 117 veces
    y el spot ninguna. No es que no haya manos grandes; es que este umbral no llega.

    NO SE INVENTA UN UMBRAL. Cual seria el bueno NO SE PUEDE calcular con lo que se guarda: la
    casa solo tiene agregados por minuto. El unico proxy de operacion suelta -los cubos con
    trade_count=1- da OCHO casos en toda la historia (2026-07-28..2026-09-06, mayor 7 004 USD,
    mediana 78), y ocho observaciones no describen ninguna distribucion. ESO es el hallazgo, y
    se publica junto con lo que haria falta para medirlo.

    Y se CALCULA, no se decreta: 0 de N cubos con tramo lo enciende, 1 de N lo apaga. Por eso
    SOL, cuyo umbral si se alcanza, no lo lleva. El control se mueve solo, dentro del producto.

    ``brutos`` son, cubo a cubo, las compras MAS las ventas que pasaron el umbral. El neto no
    sirve para decir si las hubo: seis millones comprados y seis vendidos dan un delta de cero
    con dos operaciones grandes a la vista (Z4-19).
    """
    servidas = payload.get("rows") or []
    con_tramo = sum(1 for bruto in brutos if bruto > 0)
    if not servidas or con_tramo:
        return
    payload["tramo_no_medible"] = {
        "medido": False,
        "que_pasa": (
            f"El tramo de operaciones grandes vale cero en los {len(servidas)} cubos servidos. "
            f"NO significa que no haya manos grandes: significa que con este umbral no se ven."
        ),
        "umbral_usd": WHALE_THRESHOLD_MAP[ws_symbol],
        "umbral_es_por": "UNA OPERACION SUELTA, no el volumen del cubo",
        "cubos_con_tramo": con_tramo,
        "cubos_servidos": len(servidas),
        "para_poder_medirlo": (
            "haria falta guardar el tamaño de cada operacion -aunque fuese un histograma-; hoy "
            "solo se guardan agregados por minuto, asi que el umbral correcto NO SE PUEDE "
            "calcular con los datos que hay."
        ),
        "no_vota": (
            "este tramo no participa en el regimen: whale_classification se abstiene (K59) y "
            "compute_regime renormaliza sobre los componentes medidos."
        ),
    }
    return payload


@router.get("/api/whale/delta")
async def whale_delta(
    request: Request,
    symbol: str,
    interval: str = "15min",
    limit: Annotated[int, Query(ge=10, le=2000)] = 384,
) -> dict[str, Any]:
    selected = validate_symbol(symbol)
    ws_symbol = WS_SYMBOL_MAP[selected]
    bucket = historical_interval_value(interval)
    async with request.app.state.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(inst_buy_usd-inst_sell_usd) AS whale_delta,
                     -- las dos caras sumadas: dice si HUBO operaciones grandes; no se sirve
                     SUM(inst_buy_usd+inst_sell_usd) AS bruto,
                     -- K52: el minuto que contiene un arranque del colector se escribe
                     -- CORTO. Sin esto la fila es indistinguible de una completa y quien
                     -- lee el delta no puede saber que le faltan segundos de mercado.
                     MIN(covered_seconds) AS covered_seconds_min,
                     count(*) FILTER (WHERE covered_seconds < 60) AS short_minutes,
                     -- K52b: y los NULOS hay que contarlos APARTE. Un filtro
                     -- covered_seconds < 60 no los satisface, asi que sin esta linea un
                     -- bucket de legado salia covered_seconds_min=null short_minutes=0,
                     -- IDENTICO a uno completo de verdad. "No falta nada" y "no lo se"
                     -- no pueden ser la misma respuesta: es la regla de K03 aplicada a
                     -- una columna nueva, y la incumplio el codigo que la anadio.
                     count(*) FILTER (WHERE covered_seconds IS NULL) AS unknown_minutes,
                     -- K52c: las tres cuentas de arriba solo saben de minutos PRESENTES.
                     -- El minuto que no llega a EXISTIR como 'combined' -un arranque a
                     -- las 05:20:58 deja a bybit sin operar en el resto del minuto, y
                     -- ws_collector.py:288 exige los dos venues para emitirlo- no suma en
                     -- ninguna de las tres, y el bucket sale IDENTICO a uno completo.
                     -- count(*) es exacto: la PK (symbol,exchange,interval,ts) hace que
                     -- cada minuto aparezca una sola vez bajo este WHERE.
                     -- K52c/2026-09-08: LOS MINUTOS QUE NO ESTAN. Las tres cuentas de
                     -- arriba son agregados SOBRE LAS FILAS DEL CUBO, y ningun agregado puede
                     -- ver una fila que no esta en el grupo. No estan mal calculadas: contestan
                     -- otra pregunta. Para ver un minuto AUSENTE hace falta un ESPERADO, y el
                     -- esperado no esta en los datos: esta en el ancho del cubo.
                     --
                     -- SALE DE $2 Y NO DE UNA CONSTANTE: /api/whale/delta sirve cubos de 15 min
                     -- y /api/cvd/spot de 5, asi que un numero fijo seria correcto en una ruta
                     -- y falso en la otra.
                     (EXTRACT(EPOCH FROM $2::interval) / 60)::int AS minutes_expected,
                     -- Y SOLO SI EL CUBO YA TERMINO Y SE ASENTO. El ultimo cubo de CADA
                     -- respuesta tiene menos minutos de los que tendra -aun no han pasado- y
                     -- contarlo como hueco sacaria un falso positivo en el 100 % de las
                     -- respuestas. El criterio es TEMPORAL y no posicional: «el ultimo no
                     -- cuenta» se cae con otro limit, otro interval o si el orden cambia; esto
                     -- vale igual sea cual sea la posicion de la fila.
                     -- NULL significa «todavia no se puede decir», que NO es cero.
                     CASE WHEN date_bin($2::interval, ts, '1970-01-01'::timestamptz) + $2::interval
                               <= now() - make_interval(mins => $4)
                          THEN GREATEST((EXTRACT(EPOCH FROM $2::interval) / 60)::int - count(*), 0)
                     END AS missing_minutes,
                     count(*) AS minutes_present
              FROM spot_trades_agg
              WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND interval='1min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            ) SELECT * FROM grouped ORDER BY bucket
            """,
            ws_symbol,
            bucket,
            limit,
            MINUTOS_DE_ASENTAMIENTO,
        )
        # LA MARCA NO ES UN FACTOR DE ESCALA, y quien la use para "reparar" el volumen se
        # pasa. Medido sobre los 21 arranques del 2026-08-26 con bucket presente: la
        # fraccion DECLARADA -covered_seconds/60- tiene mediana 0.367 y la fraccion de
        # VOLUMEN observada contra los vecinos, 0.182; la razon entre las dos es 0.452 y
        # 17 de 21 quedan por debajo de lo declarado. Los primeros segundos tras
        # reconectar no son productivos. covered_seconds dice QUE falta, no CUANTO.
        #
        # Aqui NO se enmascara -y es deliberado-: spot_trades_agg no tiene detector que
        # escriba sus huecos en data_gap (COLA.md), asi que no hay identidad de hueco que
        # consultar y llamar a mask_gapped_series_rows seria una llamada hueca. Pero la
        # cobertura SI se puede medir contra la cadencia, y por eso este endpoint es el que
        # sale con status "undeclared": faltan buckets y nadie los ha apuntado. Es la
        # diferencia entre "no falta nada" y "no lo estamos mirando".
        result = records(rows)
        brutos = [row.pop("bruto") for row in result]
        payload = await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=selected,
            gap_symbol=ws_symbol,
            limit=limit,
        )
        declarar_tramo_no_medible(payload, ws_symbol, brutos)
        return payload

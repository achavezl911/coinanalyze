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


# Los intervalos de HISTORICAL_INTERVALS cuya vela publica el proveedor y daily_agg guarda en ohlcv. El '5min' de esa
# tabla lo hace rollup_5m con nuestros mismos minutos: no es una segunda fuente.
INTERVALOS_CON_NATIVA = frozenset({"4hour"})
FUENTE_NATIVA = "nativa"
# Lo que puede saltar el precio entre el cierre de una vela nativa y la apertura de la siguiente. Medido en 140 sobre
# 7308 parejas guardadas: 1,86 pb como mucho.
CONTINUIDAD_PB = 3


async def sirve_velas_nativas(
    conn: asyncpg.Connection,
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    interval: str,
    bucket: timedelta,
    limit: int,
) -> list[datetime]:
    """Pone el OHLC del proveedor en las velas que el hueco declarado dejo sin precio y anade las cerradas que no tienen
    NINGUN minuto nuestro. Cambia `rows` y devuelve los inicios de las nativas que quedan en ella.

    Que nos falte un minuto NO prueba que el proveedor lo tenga: medido en 140 (2026-08-18 a 12-21), 11 de las 26 velas
    enmascaradas con nativa son nuestra vela a medias, con el mismo OHLC, volumen y operaciones. Por eso la nativa solo
    entra si demuestra que trae MAS que lo guardado: su volumen base es mayor que la suma de nuestros minutos. Con los
    minutos completos el hueco es viejo y no hay mas que traer: entra si es igual a ellos (OHLC y volumen), y si no, no.
    Un minuto guardado siempre tiene volumen (`ohlcv.volume` es NOT NULL): el que falta es una fila que falta.
    La comparacion es exacta en milesimas, sin margen: el volumen guardado es una suma de flotantes del proveedor
    (38475.956999998954 por 38475.957) y en crudo 121 de 123 velas enteras de la muestra salen distintas de sus minutos,
    71 de ellas «mayores»; en milesimas, el paso mas fino de los tres contratos, son iguales las 123.

    SIN NINGUN MINUTO no hay volumen con que comparar: se le pide continuidad con las nativas de al lado. Abre a
    CONTINUIDAD_PB o menos del cierre de la anterior y cierra a CONTINUIDAD_PB o menos de la apertura de la siguiente; sin
    una de las dos no se sirve, y sigue sin fila. Las vecinas son las nativas y no las nuestras porque junto a un apagon
    la nuestra suele estar a medias. Se buscan desde nuestra primera fila hasta la ultima vela cerrada; antes de la
    primera no: ahi no falta nada, es que aun no guardabamos. Con ellas la lista no pasa de `limit`: salen las mas viejas.

    La vela lleva `fuente` = nativa; lo que se cuenta con minutos no cambia: `volume_usd` (suma por minuto de volumen
    por cierre; con la nativa solo saldria aproximado, hasta 177 pb) sigue nulo, y la cobertura sigue a cero.

    CERRADA: ohlcv no guarda cuando se escribio una fila y daily_agg reescribe la vela en curso cada hora, asi que una
    nativa pasada puede ser una foto a medias. Solo se usa si ya existe la SIGUIENTE: la respuesta que trajo esa
    se pidio con la nuestra terminada, y su ventana (7 dias) trae las dos.
    """
    if interval not in INTERVALOS_CON_NATIVA:
        return []
    sin_precio = {
        row["bucket"]: row
        for row in rows
        if row.get("is_closed") and any(row.get(key) is None for key in OHLC_KEYS)
    }
    con_fila = {row["bucket"] for row in rows}
    sin_fila: set[datetime] = set()
    if rows:
        primera = rows[0]["bucket"]
        fin = max(rows[-1]["bucket"], align_down(datetime.now(UTC), bucket) - bucket)
        sin_fila = {primera + k * bucket for k in range(1, (fin - primera) // bucket + 1)} - con_fila
    if not sin_precio and not sin_fila:
        return []
    velas = await conn.fetch(
        """
        SELECT n.ts, n.open, n.high, n.low, n.close
        FROM ohlcv n
        JOIN ohlcv s ON s.symbol = $1 AND s.interval = $2 AND s.ts = n.ts + $4::interval
        LEFT JOIN ohlcv a ON a.symbol = $1 AND a.interval = $2 AND a.ts = n.ts - $4::interval
        CROSS JOIN LATERAL (
          SELECT count(*) AS minutos, sum(round(m.volume::numeric, 3)) AS volumen,
                 (array_agg(m.open ORDER BY m.ts))[1] AS open, max(m.high) AS high, min(m.low) AS low,
                 (array_agg(m.close ORDER BY m.ts DESC))[1] AS close
          FROM ohlcv m
          WHERE m.symbol = $1 AND m.interval = '1min' AND m.ts >= n.ts AND m.ts < n.ts + $4::interval
        ) p
        WHERE n.symbol = $1 AND n.interval = $2 AND n.ts = ANY($3::timestamptz[])
          AND CASE WHEN p.minutos = 0
                   THEN abs(n.open::numeric - a.close::numeric) * 10000 <= $6 * a.close::numeric
                        AND abs(s.open::numeric - n.close::numeric) * 10000 <= $6 * n.close::numeric
                   WHEN p.minutos < $5
                   THEN round(n.volume::numeric, 3) > p.volumen
                   ELSE (n.open, n.high, n.low, n.close, round(n.volume::numeric, 3))
                        = (p.open, p.high, p.low, p.close, p.volumen) END
        ORDER BY n.ts
        """,
        symbol,
        interval,
        [*sin_precio, *sin_fila],
        bucket,
        bucket // timedelta(minutes=1),
        CONTINUIDAD_PB,
    )
    if not velas:
        return []
    vacia = dict.fromkeys(rows[0]) | {"expected_count": rows[0]["expected_count"], "is_closed": True}
    unpriced_candles_are_not_covered([vacia])
    for vela in velas:
        row = sin_precio.get(vela["ts"])
        if row is None:
            row = vacia | {"bucket": vela["ts"]}
            rows.append(row)
        row.update({key: vela[key] for key in OHLC_KEYS}, fuente=FUENTE_NATIVA)
    rows.sort(key=lambda row: row["bucket"])
    del rows[:-limit]
    return [row["bucket"] for row in rows if "fuente" in row]


GAP_STATUS_UNDECLARED = "undeclared"
# Tope de la comprobacion bucket a bucket. Con los limites de los endpoints la ventana
# mas larga son 3000 buckets; si alguna vez sale de aqui es que una fila trae un bucket
# absurdo, y entonces se devuelven las cuentas sin el detalle en vez de barrer un millon
# de instantes.
MAX_BUCKET_SWEEP = 20000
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
# OI no pueden tener fila: no es una perdida, asi que el sobre se juzga en el cubo nativo.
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


async def lo_pedido(
    conn: asyncpg.Connection,
    starts: list[datetime],
    *,
    bucket: timedelta,
    limit: int | None,
    ahora: datetime | None,
    barrido: dict[str, Any] | None,
    feed: str,
    exchanges: tuple[str, ...],
    market: str,
    symbol: str,
) -> dict[str, Any]:
    """La EDAD del sobre y la ventana PEDIDA, al lado de la servida (M-03).

    La ventana servida sale de las filas: si el proveedor se para, la ultima fila se queda
    atras, la ventana con ella, y el hueco del final queda FUERA de lo que se mira. Por eso
    aqui se dice de cuando es lo ultimo servido (`as_of`, `age_seconds`) y se cuentan los
    cubos de lo que se PIDIO -[fin - limit x bucket, fin), con fin el ultimo cubo cerrado-
    que no traen fila ni hueco declarado; el cubo en formacion no cuenta. El veredicto lo
    pone `declared_series_response` con `cubos_tolerados` (P08). `_faltan` son los cubos
    sin fila, declarados o no; no sale en el sobre. Pedido mas fino que la CADENCIA_NATIVA
    del feed, se juzga en la nativa: `undeclared_buckets` cuenta cubos de 5 min en el OI.

    ``barrido`` es el latido de una serie RALA (/api/liquidations: sin fila = cero, pero
    solo donde el latido `ingest:liquidations_history` lo certifica con estado ok). Ahi la
    edad es la del barrido y un cubo sin fila dentro de lo certificado no falta.
    """
    ahora = ahora or datetime.now(UTC)
    paso = max(bucket, CADENCIA_NATIVA.get(feed, bucket))
    certificado: tuple[datetime, datetime] | None = None
    if barrido and barrido.get("estado") == "ok" and barrido.get("desde") and barrido.get("hasta"):
        certificado = (barrido["desde"], barrido["hasta"])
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
    declared = await declared_gap_windows(
        conn, feed=feed, exchanges=exchanges, market=market, symbol=symbol, start=inicio, end=fin
    )
    ventanas = [
        (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]))
        for item in declared
    ]
    presentes = {align_down(s, paso) for s in starts}
    undeclared: int | None = 0
    faltan: int | None = 0
    if pasos > MAX_BUCKET_SWEEP:
        undeclared = faltan = None
    else:
        for n in range(pasos):
            cubo = inicio + n * paso
            final = cubo + paso
            if cubo in presentes:
                continue
            if certificado and certificado[0] <= cubo and final <= certificado[1]:
                continue
            faltan += 1
            if not any(a < final and b > cubo for a, b in ventanas):
                undeclared += 1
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
) -> dict[str, Any]:
    """El sobre de una serie: las filas, la cobertura de su ventana y sus huecos.

    ``gap_symbol`` es la identidad con la que se apunto el hueco cuando no coincide con
    el simbolo pedido: las series de spot se guardan con el simbolo de websocket.
    ``limit`` y ``ahora`` van a `lo_pedido`: la edad y la ventana pedida. ``rala`` es
    /api/liquidations: sin fila = cero solo donde lo certifica el latido de su historia.
    """
    barrido = await orderflow_lectura._barrido_liquidaciones(conn) if rala else None
    identidad = gap_symbol or symbol
    starts = sorted(
        row["bucket"].astimezone(UTC) for row in rows if isinstance(row.get("bucket"), datetime)
    )
    pedido = await lo_pedido(
        conn,
        starts,
        bucket=bucket,
        limit=limit,
        ahora=ahora,
        barrido=barrido,
        feed=feed,
        exchanges=exchanges,
        market=market,
        symbol=identidad,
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
    # Pedido mas fino que su cadencia nativa (el OI a 1min), la ventana servida tambien se
    # cuenta en cubos nativos: los cuatro minutos sin fila de cada cinco no faltan.
    paso = max(bucket, CADENCIA_NATIVA.get(feed, bucket))
    starts = sorted({align_down(s, paso) for s in starts})
    window_start, window_end = starts[0], starts[-1] + paso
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
    ventanas = [
        (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]))
        for item in declared
    ]
    presentes = set(starts)
    undeclared: int | None = 0
    if esperados > MAX_BUCKET_SWEEP:
        undeclared = None
    else:
        instante = window_start
        while instante < window_end:
            fin = instante + paso
            if instante not in presentes and not any(
                inicio < fin and final > instante for inicio, final in ventanas
            ):
                undeclared += 1
            instante = fin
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
    servida = coverage_entry(window_start, window_end, sources=((feed, esperados, len(starts)),))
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
        respuesta = await declared_series_response(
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
        # Detras del sobre: `coverage` y `data_gaps` cuentan NUESTROS cubos, y al que se sirve nativo le siguen faltando
        # los minutos. `respuesta["rows"]` es esta misma lista.
        nativas = await sirve_velas_nativas(
            conn, result, symbol=selected, interval=interval, bucket=bucket, limit=limit
        )
        # Solo cuando hay alguna: sin velas nativas la respuesta es la de siempre, byte a byte. Por eso las derivadas
        # no llevan `fuente` y la lista dice cuales no lo son.
        if nativas:
            respuesta["nativas"] = nativas
        return respuesta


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
              SELECT date_bin($3::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(delta*close) AS value
              FROM ohlcv WHERE symbol=$1 AND interval='1min'
              GROUP BY 1
            ), spot AS (
              SELECT date_bin($3::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(buy_vol_usd-sell_vol_usd) AS value
              FROM spot_trades_agg
              WHERE symbol=$2 AND exchange='combined' AND venue_count=2 AND interval='1min'
              GROUP BY 1
            ), joined AS (
              SELECT fut.bucket,fut.value AS fut_delta,spot.value AS spot_delta
              FROM fut JOIN spot USING(bucket),bounds
              WHERE fut.bucket+$3::interval <= bounds.complete_until
              ORDER BY fut.bucket DESC LIMIT $4
            ), cumulative AS (
              SELECT bucket,
                SUM(fut_delta) OVER (ORDER BY bucket) AS cvd_fut,
                SUM(spot_delta) OVER (ORDER BY bucket) AS cvd_spot
              FROM joined
            )
            SELECT bucket,cvd_fut,cvd_spot,cvd_spot-cvd_fut AS cvd_diff
            FROM cumulative ORDER BY bucket
            """,
            selected,
            ws_symbol,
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
            cumulative_keys=("cvd_fut", "cvd_diff"),
        )
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=ws_symbol,
            cumulative_keys=("cvd_spot", "cvd_diff"),
        )
        # K43 · esta ruta servia un ARRAY PELADO: no tenia donde declarar su ventana, que es
        # justo lo que la familia SERIE promete. Ahora va en sobre. La cobertura lleva las DOS
        # patas por separado porque la serie es un JOIN de futuros y contado: un bucket falta
        # si falta en CUALQUIERA de los dos, y con una sola cifra no se sabria cual fallo.
        # Los observados se cuentan contra las tablas FUENTE y no contra las filas servidas:
        # las filas ya vienen enmascaradas por el hueco declarado, o sea que contarlas diria
        # que esta todo mientras se pinta un null.
        cobertura = None
        if result:
            ventana_ini = result[0]["bucket"]
            ventana_fin = result[-1]["bucket"] + bucket
            esperados = expected_buckets(ventana_ini, ventana_fin, bucket)
            patas = await conn.fetchrow(
                """
                SELECT (SELECT count(DISTINCT date_bin($3::interval, ts, '1970-01-01'::timestamptz))
                          FROM ohlcv WHERE symbol=$1 AND interval='1min'
                           AND ts >= $4 AND ts < $5) AS fut,
                       -- OJO al repetir esta consulta a mano: el simbolo de la pata de
                       -- contado es el de websocket ('BTC'), no el de derivados
                       -- ('BTCUSDT_PERP.A'). Con el de derivados devuelve 0 y la pata
                       -- parece muerta cuando esta sana.
                       (SELECT count(DISTINCT date_bin($3::interval, ts, '1970-01-01'::timestamptz))
                          FROM spot_trades_agg
                         WHERE symbol=$2 AND exchange='combined' AND venue_count=2
                           AND interval='1min' AND ts >= $4 AND ts < $5) AS spot
                """,
                selected,
                ws_symbol,
                bucket,
                ventana_ini,
                ventana_fin,
            )
            cobertura = coverage_entry(
                ventana_ini,
                ventana_fin,
                sources=(
                    ("ohlcv_1min", esperados, int(patas["fut"])),
                    ("spot_trades", esperados, int(patas["spot"])),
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
                     (array_agg(oi_close ORDER BY ts DESC))[1] AS oi
              FROM open_interest WHERE symbol=$1 AND interval='5min'
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            ) SELECT * FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
        )
        result = records(rows)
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


def declarar_tramo_no_medible(payload: dict[str, Any], ws_symbol: str) -> None:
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
    """
    servidas = payload.get("rows") or []
    con_tramo = sum(1 for fila in servidas if (fila.get("whale_delta") or 0) != 0)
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
        payload = await declared_series_response(
            conn,
            records(rows),
            interval=interval,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=selected,
            gap_symbol=ws_symbol,
            limit=limit,
        )
        declarar_tramo_no_medible(payload, ws_symbol)
        return payload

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
from app.cutoffs import ENTREGA_TARDIA, tramo_certificado
from app.data_gaps import (
    GapRequirement,
    align_down,
    blocking_requirement_keys,
    coverage_entry,
    declared_gap_windows,
    expected_buckets,
)
from app.metrics import cobertura_suficiente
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
    "liquidations_history": 300,  # la tabla del historico de 5 min, no el canal en directo (feed «liquidations»)
    "open_interest_5min": 600,
}
# La cadencia a la que EXISTE el dato. Pedido mas fino, cuatro de cada cinco cubos de 1min del
# OI no pueden tener fila: no es una perdida, asi que el sobre se juzga en el cubo nativo. Y
# pedido mas grueso, una vela de 15min con 2 de sus 3 muestras tiene fila y le falta un dato:
# /api/oi pasa las horas de sus muestras y se cuentan esas, no las velas (Z4-09).
CADENCIA_NATIVA = {"open_interest_5min": timedelta(minutes=5)}
CADENCIA_LIQUIDACIONES = timedelta(minutes=5)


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


def une_tramos(tramos: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """Los tramos [desde, hasta) fundidos: dos que se tocan son uno solo, y un cubo a caballo de los dos esta cubierto."""
    unidos: list[tuple[datetime, datetime]] = []
    for desde, hasta in sorted(tramos):
        if unidos and desde <= unidos[-1][1]:
            unidos[-1] = (unidos[-1][0], max(unidos[-1][1], hasta))
        else:
            unidos.append((desde, hasta))
    return unidos


def cubierto(desde: datetime, hasta: datetime, tramos: list[tuple[datetime, datetime]]) -> bool:
    """Si [desde, hasta) cabe entero en uno de los ``tramos`` ya fundidos."""
    return any(a <= desde and hasta <= b for a, b in tramos)


async def barridos_de_sesion(
    conn: asyncpg.Connection, symbol: str, desde: datetime
) -> list[tuple[datetime, datetime]]:
    """Los barridos del historico de liquidaciones que certificaron una sesion y acaban despues de ``desde``.

    El latido solo guarda el ULTIMO barrido (74 h). El que cerro cada sesion queda en su fila de daily_session_agg
    con su ventana entera, y es la misma prueba, con el mismo margen al final (ENTREGA_TARDIA): dentro de ella, un cubo
    de 5 min sin fila es un cero medido.
    """
    filas = await conn.fetch(
        """
        SELECT liquidation_source_start_at AS desde, liquidation_source_cutoff_at AS hasta
        FROM daily_session_agg
        WHERE symbol=$1 AND liquidation_coverage_version IS NOT NULL
          AND liquidation_source_start_at IS NOT NULL AND liquidation_source_cutoff_at > $2
        """,
        symbol,
        desde,
    )
    return [(fila["desde"], hasta) for fila in filas if fila["desde"] < (hasta := fila["hasta"] - ENTREGA_TARDIA)]


def anula_sin_barrido(
    rows: list[dict[str, Any]],
    muestras: list[list[datetime]],
    bucket: timedelta,
    certificados: list[tuple[datetime, datetime]],
    ahora: datetime,
) -> frozenset[datetime]:
    """Pone a null las liquidaciones del cubo al que le falta un punto de 5 min, y devuelve esos cubos.

    El proveedor no publica el cubo de 5 min sin liquidaciones, asi que un punto sin fila es un cero SOLO si cae en
    ``certificados``. Fuera de ahi no se sabe, y una suma a la que le falta un punto no es una suma menor. ``muestras``
    son los puntos que cada fila tiene detras. El que cerro hace RETRASO_TOLERADO o menos aun no toca: no falta.
    """
    limite = ahora - timedelta(seconds=RETRASO_TOLERADO["liquidations_history"])
    paso = CADENCIA_LIQUIDACIONES
    anulados = set()
    for fila, presentes in zip(rows, muestras, strict=True):
        inicio, fin = fila["bucket"], fila["bucket"] + bucket
        if cubierto(inicio, fin, certificados):
            continue
        estan = set(presentes)
        punto = align_down(inicio + paso - timedelta(microseconds=1), paso)
        while punto < fin and punto + paso < limite:
            if punto not in estan and not cubierto(punto, punto + paso, certificados):
                fila["long_liq"] = fila["short_liq"] = None
                anulados.add(inicio)
                break
            punto += paso
    return frozenset(anulados)


def cubos_sin_fila(
    inicio: datetime,
    cubos: int,
    paso: timedelta,
    presentes: set[datetime],
    declared: list[dict[str, Any]],
    certificados: list[tuple[datetime, datetime]],
) -> tuple[int, int, int] | None:
    """Los cubos de ``[inicio, inicio + cubos x paso)`` que no traen fila: (faltan, sin declarar, ceros).

    Es la MISMA cuenta para la ventana servida y para la pedida (Z4-17): un cubo sin fila que cae entero
    en lo certificado por un barrido es un cero medido y no falta; los demas faltan, y son «sin declarar»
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
        if cubierto(cubo, final, certificados):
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
    certificados: list[tuple[datetime, datetime]],
    feed: str,
    exchanges: tuple[str, ...],
    market: str,
    symbol: str,
    corte: datetime | None = None,
    hasta: datetime | None = None,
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
    donde el limite de velas corto lo servido: lo de antes no se pidio y no puede faltar. ``hasta`` es
    donde acaba lo guardado cuando se sabe al minuto: el ultimo cubo de ``starts`` puede estar a medias.

    ``barrido`` es el latido de una serie RALA (/api/liquidations: sin fila = cero, pero
    solo donde el latido `ingest:liquidations_history` lo certifica con estado ok). Ahi la
    edad es la del barrido. ``certificados`` son todos los barridos que valen, el del latido y los de cada
    sesion: un cubo sin fila dentro de ellos no falta.
    """
    ahora = ahora or datetime.now(UTC)
    certificado = tramo_certificado(barrido)
    finales = [m for m in (hasta or (starts[-1] + paso if starts else None), certificado and certificado[1]) if m]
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
    cuenta = cubos_sin_fila(inicio, pasos, paso, presentes, declared, certificados)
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
    muestras: list[list[datetime]] | None = None,
    nativos: list[datetime] | None = None,
    sin_dato: frozenset[datetime] = frozenset(),
) -> dict[str, Any]:
    """El sobre de una serie: las filas, la cobertura de su ventana y sus huecos.

    ``gap_symbol`` es la identidad con la que se apunto el hueco cuando no coincide con
    el simbolo pedido: las series de spot se guardan con el simbolo de websocket.
    ``limit`` y ``ahora`` van a `lo_pedido`: la edad y la ventana pedida. ``rala`` es
    /api/liquidations: sin fila = cero solo donde lo certifica un barrido de su historia, el del latido o el que
    cerro cada sesion. ``muestras`` son los puntos de 5 min que hay detras de cada una de sus filas: con ellas, la
    fila a la que le falta un punto que nadie certifica sale a null y cuenta como cubo no observado.
    ``nativos`` son las horas de las muestras que hay detras de las filas, para un feed con
    CADENCIA_NATIVA: con ellas la cobertura no depende de la escala a la que se dibuja.
    ``sin_dato`` son los cubos que van en las filas con su null y sin ningun dato detras: estan en la
    ventana servida y no cuentan como observados.
    """
    ahora = ahora or datetime.now(UTC)
    barrido = (
        orderflow_lectura.barrido_del_simbolo(await orderflow_lectura._barrido_liquidaciones(conn), symbol) if rala else None
    )
    certificados = [tramo] if (tramo := tramo_certificado(barrido)) else []
    if rows and muestras:
        primer_punto = min(min(puntos) for puntos in muestras)
        sesiones = await barridos_de_sesion(conn, symbol, rows[0]["bucket"])
        if limit is None or len(rows) < limit:
            # Servida toda la historia que queda: antes de su primera fila puede haber actuado la retencion, y ahi
            # un barrido viejo ya no prueba que no hubiera nada.
            sesiones = [(max(desde, primer_punto), hasta) for desde, hasta in sesiones if hasta > primer_punto]
        certificados = une_tramos(certificados + sesiones)
        sin_dato = anula_sin_barrido(rows, muestras, bucket, certificados, ahora)
    identidad = gap_symbol or symbol
    starts = sorted(
        row["bucket"].astimezone(UTC)
        for row in rows
        if isinstance(row.get("bucket"), datetime) and row["bucket"] not in sin_dato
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
        certificados=certificados,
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
    window_start = min([starts[0], *sin_dato]) if nativos is None else primero
    window_end = max([starts[-1], *sin_dato]) + paso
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
        window_start, esperados, paso, set(starts), declared, certificados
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
            WITH RECURSIVE
            -- inicio de cada barra con filas, de la ultima hacia atras: un salto por la clave primaria. La sonda va por
            -- (symbol, interval, ts) < (...) y ORDER BY de la clave entera, que solo sirve ese indice: con symbol = $1 el plan
            -- puede bajar por el de ts, y donde ya no hay velas del simbolo lo recorre entero. El CASE: la fila es de otro.
            r(n, lo) AS (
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
            WITH
            -- la ventana es la de los $3 ultimos cubos de la rejilla, sin pasar del primero con filas; se lee solo ella. Las
            -- cotas comparan (interval, ts) y no ts: asi solo sirve el indice de la clave primaria (ver /api/cvd/divergence)
            ventana AS MATERIALIZED (
              SELECT GREATEST(date_bin($2::interval, primera, '1970-01-01'::timestamptz), fin-($3::int-1)*$2::interval) AS ini, fin
              FROM (SELECT (SELECT ts FROM ohlcv WHERE symbol=$1 AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                             ORDER BY symbol, interval, ts LIMIT 1) AS primera,
                           date_bin($2::interval, (SELECT ts FROM ohlcv WHERE symbol=$1 AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                             ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1), '1970-01-01'::timestamptz) AS fin OFFSET 0) e
              WHERE fin IS NOT NULL
            ), grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     -- ORDER BY ts: una suma de flotantes depende del orden; en el de ts (no en el de la tabla
                     -- ni en el del plan) el ultimo bit no cambia de una llamada a otra
                     SUM(usd ORDER BY ts) AS delta_usd, count(usd) AS minutos, array_agg(ts) FILTER (WHERE usd IS NOT NULL) AS instantes,
                     -- asentado: acabo hace mas que el retraso normal del feed. Antes, un minuto sin fila aun puede llegar
                     date_bin($2::interval, ts, '1970-01-01'::timestamptz) + $2::interval <= now() - make_interval(secs => $4) AS asentado
              FROM (
                -- la rejilla no suma nada: hace fila del cubo que falta ENTERO, con sus null
                SELECT generate_series(ini,fin,$2::interval) AS ts,NULL::float8 AS usd FROM ventana
                UNION ALL
                SELECT ts,delta*close FROM ohlcv
                WHERE symbol=$1 AND (interval, ts) >= ('1min', (SELECT ini FROM ventana)) AND (interval, ts) < ('1min', (SELECT fin+$2::interval FROM ventana))
              ) m GROUP BY date_bin($2::interval, ts, '1970-01-01'::timestamptz)
            )
            SELECT bucket,delta_usd,NULL::float8 AS cvd,minutos,
                   CASE WHEN asentado AND minutos <> $5 THEN COALESCE(instantes,'{}') END AS presentes
            FROM grouped WHERE minutos > 0 OR asentado ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
            RETRASO_TOLERADO["ohlcv_1min"],
            bucket // MINUTO,
        )
        result = records(rows)
        minutos = [(row["delta_usd"], row.pop("presentes"), row.pop("minutos")) for row in result]
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            value_keys=("delta_usd",),
        )
        payload = await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="ohlcv_1min",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            limit=limit,
            sin_dato=cubos_sin_dato(result, minutos),
        )
        payload["tramos"] = acumula_por_tramos(result, "fut", bucket, minutos, payload["data_gaps"]["declared"])
        return payload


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
            WITH
            -- la ventana es la de los $3 ultimos cubos de la rejilla, sin pasar del primero con filas; se lee solo ella. Las
            -- cotas comparan (interval, ts) y no ts: asi solo sirve el indice de la clave primaria (ver /api/cvd/divergence)
            ventana AS MATERIALIZED (
              SELECT GREATEST(date_bin($2::interval, primera, '1970-01-01'::timestamptz), fin-($3::int-1)*$2::interval) AS ini, fin
              FROM (SELECT (SELECT ts FROM spot_trades_agg WHERE symbol=$1 AND exchange='combined' AND venue_count=2
                               AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                             ORDER BY symbol, exchange, interval, ts LIMIT 1) AS primera,
                           date_bin($2::interval, (SELECT ts FROM spot_trades_agg WHERE symbol=$1 AND exchange='combined' AND venue_count=2
                               AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                             ORDER BY symbol DESC, exchange DESC, interval DESC, ts DESC LIMIT 1), '1970-01-01'::timestamptz) AS fin OFFSET 0) e
              WHERE fin IS NOT NULL
            ), grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(usd) AS delta_usd, array_agg(ts) FILTER (WHERE usd IS NOT NULL) AS instantes,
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
                     count(usd) FILTER (WHERE covered_seconds IS NULL) AS unknown_minutes,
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
                     -- Y ESTE es el que corta la suma: sin asentar, un minuto sin fila no es un hueco.
                     CASE WHEN date_bin($2::interval, ts, '1970-01-01'::timestamptz) + $2::interval
                               <= now() - make_interval(mins => $4)
                          THEN GREATEST((EXTRACT(EPOCH FROM $2::interval) / 60)::int - count(usd), 0)
                     END AS missing_minutes,
                     count(usd) AS minutes_present
              FROM (
                -- la rejilla no suma nada: hace fila del cubo que falta ENTERO, con sus null
                SELECT generate_series(ini,fin,$2::interval) AS ts,NULL::float8 AS usd,NULL::int AS covered_seconds FROM ventana
                UNION ALL
                SELECT ts,buy_vol_usd-sell_vol_usd,covered_seconds FROM spot_trades_agg
                WHERE symbol=$1 AND exchange='combined' AND venue_count=2
                  AND (interval, ts) >= ('1min', (SELECT ini FROM ventana)) AND (interval, ts) < ('1min', (SELECT fin+$2::interval FROM ventana))
              ) m GROUP BY date_bin($2::interval, ts, '1970-01-01'::timestamptz)
            )
            -- LAS SEIS SE ARRASTRAN POR EL SELECT EXTERIOR A MANO. whale/delta hace
            -- `SELECT * FROM grouped` y aqui el exterior enumera columnas porque el acumulado
            -- va en medio (lo pone acumula_por_tramos), asi que una copia ciega de su SQL las
            -- habria perdido justo aqui, sin error y sin aviso.
            SELECT bucket,delta_usd,NULL::float8 AS cvd,
                   covered_seconds_min,short_minutes,unknown_minutes,minutes_present,
                   -- LAS DOS NUEVAS, A MANO Y AQUI: el comentario de arriba avisa de que este
                   -- SELECT enumera columnas, asi que añadirlas solo al WITH las habria perdido
                   -- en esta ruta sin error y sin aviso, y la misma pregunta habria tenido dos
                   -- respuestas segun por donde entres. Que es justo lo que este bloque existe
                   -- para impedir.
                   minutes_expected,missing_minutes,
                   CASE WHEN missing_minutes > 0 THEN COALESCE(instantes,'{}') END AS presentes
            FROM grouped WHERE minutes_present > 0 OR missing_minutes > 0 ORDER BY bucket
            """,
            ws_symbol,
            bucket,
            limit,
            MINUTOS_DE_ASENTAMIENTO,
        )
        result = records(rows)
        minutos = [(row["delta_usd"], row.pop("presentes"), row["minutes_present"]) for row in result]
        await mask_gapped_series_rows(
            conn,
            result,
            bucket=bucket,
            feed="spot_trades",
            exchanges=("binance", "bybit", "combined"),
            market="spot",
            symbol=ws_symbol,
            value_keys=("delta_usd",),
        )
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
            sin_dato=cubos_sin_dato(result, minutos),
        )
        payload["tramos"] = acumula_por_tramos(result, "spot", bucket, minutos, payload["data_gaps"]["declared"])
        return payload


MINUTO = timedelta(minutes=1)


def minutos_que_faltan(
    inicio: datetime,
    cuantos: int,
    presentes: list[datetime] | None,
    huecos: list[tuple[datetime, datetime]],
) -> list[datetime]:
    """Los minutos de un cubo que una pata no tiene o que caen en un hueco declarado: es la misma falta.

    ``presentes`` None es que estan todos. ``huecos`` son los [desde, hasta) de data_gap que bloquean.
    """
    tocan = [(a, b) for a, b in huecos if a < inicio + cuantos * MINUTO and b > inicio]
    if presentes is None and not tocan:
        return []
    estan = None if presentes is None else set(presentes)
    minutos = (inicio + k * MINUTO for k in range(cuantos))
    return [
        m
        for m in minutos
        if (estan is not None and m not in estan) or any(a < m + MINUTO and b > m for a, b in tocan)
    ]


def suma_por_tramos(
    cubos: list[dict[str, Any]],
    bucket: timedelta,
    huecos: dict[str, list[tuple[datetime, datetime]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """La suma de cada cubo y los tramos de las tres series de CVD. Un minuto que falta CORTA la suma, no borra lo que sigue.

    La regla, una sola para el minuto ausente y para el hueco declarado (L34-R1): el cubo al que le falta un
    minuto en una pata vale null en el acumulado de esa pata, y el siguiente cubo completo empieza otra suma
    desde 0. Las patas son las claves de ``huecos``: una en /api/cvd y /api/cvd/spot, dos en la divergencia.
    Cada pata corta solo por lo suyo (`propia`); `pareja` son las sumas que cortan por cualquiera y empiezan a
    la vez, None en un cubo cortado.

    `tramo` numera los de `pareja` desde 0, y todos los cubos lo llevan: el que vale null lleva el del
    tramo que abre su hueco. Si el hueco llega al final, ese tramo sale con 0 cubos y sin `start` ni `end`:
    asi todo minuto que falta esta una vez en `tramos`, en rangos [start, end) con su pata.
    """
    sumas: list[dict[str, Any]] = []
    tramos: list[dict[str, Any]] = []
    propia: dict[str, float | None] = dict.fromkeys(huecos)  # la suma de cada pata, en sus tramos
    pareja = dict(propia)
    for cubo in cubos:
        inicio = cubo["bucket"]
        faltan = {
            pata: minutos_que_faltan(inicio, bucket // MINUTO, cubo[f"{pata}_presentes"], huecos[pata])
            for pata in propia
        }
        corte = any(faltan.values())
        if not tramos or (corte and tramos[-1]["bars"]):
            tramos.append({"start": None, "end": None, "bars": 0, "missing_minutes": []})
            pareja = dict.fromkeys(pareja)
        tramo = tramos[-1]
        for pata, minutos in faltan.items():
            valor = cubo[pata]
            propia[pata] = None if minutos else valor if propia[pata] is None else propia[pata] + valor
            if not corte:
                pareja[pata] = valor if pareja[pata] is None else pareja[pata] + valor
            for minuto in minutos:
                ultimo = next((r for r in reversed(tramo["missing_minutes"]) if r["leg"] == pata), None)
                if ultimo and ultimo["end"] == minuto:
                    ultimo["end"] += MINUTO
                    ultimo["minutes"] += 1
                else:
                    tramo["missing_minutes"].append(
                        {"leg": pata, "start": minuto, "end": minuto + MINUTO, "minutes": 1}
                    )
        if not corte:
            tramo["start"] = tramo["start"] or inicio
            tramo["end"] = inicio + bucket
            tramo["bars"] += 1
        sumas.append({"propia": dict(propia), "pareja": None if corte else dict(pareja), "tramo": len(tramos) - 1})
    return sumas, tramos


def divergencia_por_tramos(
    cubos: list[dict[str, Any]],
    bucket: timedelta,
    huecos: dict[str, list[tuple[datetime, datetime]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Las filas y los tramos de /api/cvd/divergence (la regla, en `suma_por_tramos`).

    La diferencia corta por las dos patas y resta dos sumas que empiezan en el mismo cubo, asi que detras de
    un corte de una sola NO es `cvd_spot - cvd_fut` de la fila.
    """
    sumas, tramos = suma_por_tramos(cubos, bucket, huecos)
    filas = [
        {
            "bucket": cubo["bucket"],
            "cvd_fut": suma["propia"]["fut"],
            "cvd_spot": suma["propia"]["spot"],
            "cvd_diff": None if suma["pareja"] is None else suma["pareja"]["spot"] - suma["pareja"]["fut"],
            "tramo": suma["tramo"],
        }
        for cubo, suma in zip(cubos, sumas, strict=True)
    ]
    return filas, tramos


def cubos_sin_dato(filas: list[dict[str, Any]], minutos: list[tuple]) -> frozenset[datetime]:
    """Los cubos que son fila sin tener ni un minuto detras. ``minutos`` como en `acumula_por_tramos`."""
    return frozenset(fila["bucket"] for fila, (_, _, cuantos) in zip(filas, minutos, strict=True) if not cuantos)


def acumula_por_tramos(
    filas: list[dict[str, Any]],
    pata: str,
    bucket: timedelta,
    minutos: list[tuple[float | None, list[datetime] | None, int]],
    declarados: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Pone `cvd` y `tramo` en las filas de una serie de una sola pata y devuelve sus tramos.

    ``minutos`` lleva, fila a fila, el delta antes de enmascararlo, los minutos presentes si al cubo le falta
    alguno (None si no falta o aun no se puede decir) y cuantos hay. ``declarados`` son los huecos del sobre.
    """
    huecos = [(datetime.fromisoformat(h["start"]), datetime.fromisoformat(h["end"])) for h in declarados]
    cubos = [
        {"bucket": fila["bucket"], pata: delta, f"{pata}_presentes": presentes}
        for fila, (delta, presentes, _) in zip(filas, minutos, strict=True)
    ]
    sumas, tramos = suma_por_tramos(cubos, bucket, {pata: huecos})
    for fila, suma in zip(filas, sumas, strict=True):
        fila["cvd"], fila["tramo"] = suma["propia"][pata], suma["tramo"]
    return tramos


def _reloj() -> datetime:
    return datetime.now(UTC)


# FIN1-N2 · Lo que cada pata tiene en lo PEDIDO y fuera de lo servido (sus dos lados), por cubos, y su ultimo minuto. Las cotas,
# por (interval, ts) y con OFFSET 0, como en la consulta de la ruta: solo sirve la clave, y con las dos vivas son unos minutos.
PATAS_HASTA_AHORA_SQL = """
WITH lados(a, b) AS (VALUES ($4::timestamptz, $5::timestamptz), ($6::timestamptz, $7::timestamptz))
SELECT 'fut' AS pata, date_bin($3::interval, ts, '1970-01-01'::timestamptz) AS bucket, NULL::timestamptz AS ultimo
  FROM lados CROSS JOIN LATERAL (SELECT ts FROM ohlcv WHERE symbol=$1 AND (interval, ts) >= ('1min', a) AND (interval, ts) < ('1min', b) OFFSET 0) m
 GROUP BY 2
UNION ALL
SELECT 'spot', date_bin($3::interval, ts, '1970-01-01'::timestamptz), NULL
  FROM lados CROSS JOIN LATERAL (SELECT ts FROM spot_trades_agg WHERE symbol=$2 AND exchange='combined' AND venue_count=2
                                    AND (interval, ts) >= ('1min', a) AND (interval, ts) < ('1min', b) OFFSET 0) m
 GROUP BY 2
UNION ALL
SELECT 'fut', NULL, (SELECT ts FROM ohlcv WHERE symbol=$1 AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                      ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1)
UNION ALL
SELECT 'spot', NULL, (SELECT ts FROM spot_trades_agg WHERE symbol=$2 AND exchange='combined' AND venue_count=2
                         AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                       ORDER BY symbol DESC, exchange DESC, interval DESC, ts DESC LIMIT 1)"""


async def patas_hasta_ahora(
    conn: asyncpg.Connection,
    rows: list[Any],
    patas: tuple[tuple[str, str, tuple[str, ...], str, str], ...],
    *,
    bucket: timedelta,
    limit: int,
    ahora: datetime,
) -> tuple[dict[str, Any], bool]:
    """El bloque `data_gaps` de /api/cvd/divergence, medido hasta AHORA y pata a pata, y si alguna no llega (FIN1-N2).

    Las filas acaban donde acaba la pata que antes se para: las horas que la otra tiene detras no son una divergencia y se
    declaran, no se sirven (estan en /api/cvd y /api/cvd/spot). Una pata esta PARADA cuando su ultimo minuto acabo hace mas
    que el retraso normal de su feed (RETRASO_TOLERADO, que sale como `max_age_seconds`). Lo demas es la cuenta de
    `declared_series_response`: a la ventana pedida le faltan mas cubos que los de ese retraso.
    """
    fin = align_down(ahora, bucket)
    inicio = fin - limit * bucket
    servido = (rows[0]["bucket"], rows[-1]["bucket"] + bucket) if rows else (inicio, inicio)
    lados = (inicio, servido[0], max(inicio, servido[1]), fin + bucket)
    fuera = await conn.fetch(PATAS_HASTA_AHORA_SQL, patas[0][4], patas[1][4], bucket, *lados)
    bloques = []
    incompleta = False
    for pata, feed, exchanges, market, identidad in patas:
        starts = {row["bucket"] for row in rows if row[f"{pata}_minutos"]} | {f["bucket"] for f in fuera if f["pata"] == pata and f["bucket"]}
        ultimo = next((f["ultimo"] for f in fuera if f["pata"] == pata and f["ultimo"]), None)
        pedido = await lo_pedido(
            conn, sorted(s.astimezone(UTC) for s in starts), bucket=bucket, paso=bucket, limit=limit, ahora=ahora, barrido=None,
            certificados=[], feed=feed, exchanges=exchanges, market=market, symbol=identidad,
            hasta=ultimo.astimezone(UTC) + MINUTO if ultimo else None,
        )
        faltan, ventana, edad = pedido.pop("_faltan"), pedido["requested_window"], pedido["age_seconds"]
        tolerados = cubos_tolerados(feed, bucket)
        parada = edad is None or edad > RETRASO_TOLERADO[feed]
        if edad is None:
            status = GAP_STATUS_NO_DATA
        elif parada:
            apuntada = any(datetime.fromisoformat(h["end"]) > datetime.fromisoformat(pedido["as_of"]) for h in ventana["declared"])
            status = GAP_STATUS_DECLARED if apuntada else GAP_STATUS_UNDECLARED
        elif ventana["undeclared_buckets"] > tolerados:
            status = GAP_STATUS_UNDECLARED
        else:
            status = GAP_STATUS_DECLARED if faltan > tolerados or ventana["declared"] else GAP_STATUS_CLEAN
        incompleta = incompleta or parada or faltan > tolerados
        bloques.append({"leg": pata, "feed": feed, "exchanges": list(exchanges), "market": market, "symbol": identidad, "status": status,
                        "max_age_seconds": RETRASO_TOLERADO[feed], **pedido})
    peor = (GAP_STATUS_NO_DATA, GAP_STATUS_UNDECLARED, GAP_STATUS_DECLARED, GAP_STATUS_CLEAN)
    edades = [b["age_seconds"] for b in bloques]
    return {
        "status": min((b["status"] for b in bloques), key=peor.index),
        # Lo que se compara llega hasta donde llega la pata que va detras.
        "as_of": None if None in edades else min(b["as_of"] for b in bloques),
        "age_seconds": None if None in edades else max(edades),
        "requested_window": {"window_start": inicio.isoformat(), "window_end": fin.isoformat(), "limit": limit},
        "legs": bloques,
    }, incompleta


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
            WITH RECURSIVE
            -- PRIMERO LA VENTANA, y luego se agrega solo ella: agrupar los 125 dias guardados para servir 48 h costaba 1,5 s
            -- (array_agg sobre todo el historico, y el JIT que ese coste enciende). Las cotas comparan (interval, ts) y no ts:
            -- asi solo sirve el indice de la clave, que no lee filas de otro simbolo ni de otra casa, y el coste estimado no
            -- crece con lo guardado. Las dos patas van en un UNION y no en un JOIN por lo mismo: no hay plan que elegir.
            ultimos AS (
              SELECT (SELECT ts FROM ohlcv WHERE symbol=$1 AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                       ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1) AS fut,
                     (SELECT ts FROM spot_trades_agg WHERE symbol=$2 AND exchange='combined' AND venue_count=2
                         AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                       ORDER BY symbol DESC, exchange DESC, interval DESC, ts DESC LIMIT 1) AS spot
            ), comun(bucket) AS (
              -- el primer cubo que tienen LAS DOS patas: se salta al siguiente de cada una hasta que coinciden (lo normal, a
              -- la primera). NULL si una se acaba antes: no hay ninguno.
              SELECT '-infinity'::timestamptz
              UNION ALL
              SELECT s.bucket FROM comun CROSS JOIN LATERAL (
                SELECT CASE WHEN fut IS NOT NULL AND spot IS NOT NULL
                            THEN date_bin($3::interval, GREATEST(fut, spot), '1970-01-01'::timestamptz) END AS bucket
                FROM (SELECT (SELECT ts FROM ohlcv WHERE symbol=$1 AND (interval, ts) >= ('1min', comun.bucket) AND (interval, ts) <= ('1min', 'infinity')
                               ORDER BY symbol, interval, ts LIMIT 1) AS fut,
                             (SELECT ts FROM spot_trades_agg WHERE symbol=$2 AND exchange='combined' AND venue_count=2
                                 AND (interval, ts) >= ('1min', comun.bucket) AND (interval, ts) <= ('1min', 'infinity')
                               ORDER BY symbol, exchange, interval, ts LIMIT 1) AS spot OFFSET 0) p OFFSET 0
              ) s WHERE comun.bucket IS NOT NULL AND s.bucket IS DISTINCT FROM comun.bucket
            ), ventana AS MATERIALIZED (
              -- los $4 ultimos cubos CERRADOS de la rejilla, sin pasar del primero que tienen las dos patas
              SELECT GREATEST(primero, fin-($4::int-1)*$3::interval) AS ini, fin
              FROM (SELECT date_bin($3::interval, complete_until-$3::interval, '1970-01-01'::timestamptz) AS fin
                      FROM (SELECT LEAST(fut, spot)+interval '1 minute' AS complete_until FROM ultimos) u) f
              CROSS JOIN (SELECT CASE WHEN bool_and(bucket IS NOT NULL) THEN max(bucket) END AS primero FROM comun) c
              WHERE primero <= fin
            )
            -- La rejilla (sus filas no suman nada) y no el cruce de las dos patas: el cubo que le falta ENTERO a una (a 1min,
            -- cada minuto ausente) es una fila con su null; sin ella la grafica uniria con una recta dos sumas que no se
            -- pueden comparar. `_presentes` son los minutos de un cubo incompleto; NULL, que tiene los $5. Va en esta consulta,
            -- y no en otra, para que un minuto que llega entre dos lecturas no falte en la suma y este en la cuenta.
            SELECT date_bin($3::interval, ts, '1970-01-01'::timestamptz) AS bucket,SUM(fut) AS fut,SUM(spot) AS spot,
                   -- son MINUTOS: la clave primaria deja una sola fila de 1min por instante
                   count(fut) AS fut_minutos,count(spot) AS spot_minutos,
                   CASE WHEN count(fut) <> $5 THEN COALESCE(array_agg(ts) FILTER (WHERE fut IS NOT NULL),'{}') END AS fut_presentes,
                   CASE WHEN count(spot) <> $5 THEN COALESCE(array_agg(ts) FILTER (WHERE spot IS NOT NULL),'{}') END AS spot_presentes,
                   -- los segundos que NO se oyeron de los minutos de contado que si estan (CAP-7: el que se corta en un reinicio tiene
                   -- fila), y cuales se oyeron enteros
                   SUM(sordos)::int AS spot_sordos,
                   CASE WHEN SUM(sordos) > 0 THEN COALESCE(array_agg(ts) FILTER (WHERE sordos = 0),'{}') END AS spot_enteros
            FROM (
              SELECT generate_series(ini,fin,$3::interval) AS ts,NULL::float8 AS fut,NULL::float8 AS spot,NULL::int AS sordos FROM ventana
              UNION ALL
              SELECT ts,delta*close,NULL,NULL FROM ohlcv
              WHERE symbol=$1 AND (interval, ts) >= ('1min', (SELECT ini FROM ventana)) AND (interval, ts) < ('1min', (SELECT fin+$3::interval FROM ventana))
              UNION ALL
              -- OJO al repetir esta consulta a mano: el simbolo de la pata de contado es el de websocket
              -- ('BTC'), no el de derivados ('BTCUSDT_PERP.A'). Con el de derivados da 0 filas y la pata
              -- parece muerta cuando esta sana.
              SELECT ts,NULL,buy_vol_usd-sell_vol_usd,60-LEAST(COALESCE(covered_seconds,0),60) FROM spot_trades_agg
              WHERE symbol=$2 AND exchange='combined' AND venue_count=2
                AND (interval, ts) >= ('1min', (SELECT ini FROM ventana)) AND (interval, ts) < ('1min', (SELECT fin+$3::interval FROM ventana))
            ) minutos
            GROUP BY 1 ORDER BY 1
            """,
            selected,
            ws_symbol,
            bucket,
            limit,
            bucket // MINUTO,
        )
        huecos: dict[str, list[tuple[datetime, datetime]]] = {"fut": [], "spot": []}
        patas = (
            ("fut", "ohlcv_1min", ("binance",), "perpetual", selected),
            ("spot", "spot_trades", ("binance", "bybit", "combined"), "spot", ws_symbol),
        )
        if rows:
            ini, fin = rows[0]["bucket"], rows[-1]["bucket"] + bucket
            # Una pregunta para las dos patas; las ventanas, solo de la que tenga algun hueco.
            con_hueco = await blocking_requirement_keys(
                conn,
                [
                    GapRequirement(pata, feed, exchange, market, identidad, ini, fin)
                    for pata, feed, exchanges, market, identidad in patas
                    for exchange in exchanges
                ],
            )
            for pata, feed, exchanges, market, identidad in patas:
                if pata in con_hueco:
                    declarados = await declared_gap_windows(
                        conn, feed=feed, exchanges=exchanges, market=market, symbol=identidad, start=ini, end=fin
                    )
                    huecos[pata] = [
                        (datetime.fromisoformat(h["start"]), datetime.fromisoformat(h["end"])) for h in declarados
                    ]
        cubos = records(rows)
        segundos = bucket.total_seconds()
        for cubo in cubos:
            # CAP7-N3 · V-12: con menos del 98 % de los segundos oidos el cubo no tiene cifra, como si le faltaran sus minutos cortos
            if cubo["spot_sordos"] and not cobertura_suficiente(segundos - cubo["spot_sordos"], segundos):
                cubo["spot_presentes"] = cubo["spot_enteros"]
        result, tramos = divergencia_por_tramos(cubos, bucket, huecos)
        # FIN1-N2 · con una pata parada las dos curvas acaban ahi, y la ventana servida, que va de fila a fila, salia entera.
        data_gaps, incompleta = await patas_hasta_ahora(conn, rows, patas, bucket=bucket, limit=limit, ahora=_reloj())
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
            esperados = expected_buckets(ventana_ini, ventana_fin, MINUTO)
            cobertura = coverage_entry(
                ventana_ini,
                ventana_fin,
                sources=(
                    ("ohlcv_1min", esperados, sum(row["fut_minutos"] for row in rows)),
                    ("spot_trades", esperados, sum(row["spot_minutos"] for row in rows)),
                ),
            )
            # El hueco declarado cuyos minutos si estan en la tabla no baja la cuenta, pero corta: tampoco es completa.
            if incompleta or any(tramo["missing_minutes"] for tramo in tramos):
                cobertura["complete"] = False
    return {
        "symbol": selected,
        "interval": interval,
        "rows": result,
        "tramos": tramos,
        "coverage": {"served_window": cobertura, "status": None if result else "no_data"},
        "data_gaps": data_gaps,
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
            WITH RECURSIVE
            -- inicio de cada cubo con filas, del ultimo hacia atras, y luego se agrega solo desde el mas antiguo. Las cotas
            -- comparan (interval, ts) y no ts: asi solo sirve el indice de la clave primaria (ver /api/cvd/divergence)
            r(n, lo) AS (
              SELECT 1, date_bin($2::interval, (SELECT ts FROM open_interest WHERE symbol=$1 AND (interval, ts) >= ('5min', '-infinity') AND (interval, ts) <= ('5min', 'infinity')
                                                 ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1), '1970-01-01'::timestamptz)
              UNION ALL
              SELECT n + 1, date_bin($2::interval, (SELECT ts FROM open_interest WHERE symbol=$1 AND (interval, ts) >= ('5min', '-infinity') AND (interval, ts) < ('5min', r.lo)
                                                     ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1), '1970-01-01'::timestamptz)
              FROM r WHERE n < $3 AND lo IS NOT NULL
            ), grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     (array_agg(oi_close ORDER BY ts DESC))[1] AS oi,
                     -- las horas de las muestras de la vela: con ellas se cuenta la cobertura; no se sirven
                     array_agg(ts) AS muestras
              FROM open_interest WHERE symbol=$1
               AND (interval, ts) >= ('5min', (SELECT min(lo) FROM r)) AND (interval, ts) < ('5min', 'infinity')  -- cota de tiempo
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
            WITH RECURSIVE
            -- inicio de cada cubo con filas, del ultimo hacia atras, y luego se agrega solo desde el mas antiguo. Las cotas
            -- comparan (interval, ts) y no ts: asi solo sirve el indice de la clave primaria (ver /api/cvd/divergence)
            r(n, lo) AS (
              SELECT 1, date_bin($2::interval, (SELECT ts FROM liquidations WHERE symbol=$1 AND (interval, ts) >= ('5min', '-infinity') AND (interval, ts) <= ('5min', 'infinity')
                                                 ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1), '1970-01-01'::timestamptz)
              UNION ALL
              SELECT n + 1, date_bin($2::interval, (SELECT ts FROM liquidations WHERE symbol=$1 AND (interval, ts) >= ('5min', '-infinity') AND (interval, ts) < ('5min', r.lo)
                                                     ORDER BY symbol DESC, interval DESC, ts DESC LIMIT 1), '1970-01-01'::timestamptz)
              FROM r WHERE n < $3 AND lo IS NOT NULL
            ), grouped AS (
              SELECT date_bin($2::interval, ts, '1970-01-01'::timestamptz) AS bucket,
                     SUM(long_liq) AS long_liq,SUM(short_liq) AS short_liq,
                     -- los puntos de 5 min que hay detras de la suma: dicen cual falta; no se sirven
                     array_agg(ts) AS muestras
              FROM liquidations WHERE symbol=$1
               AND (interval, ts) >= ('5min', (SELECT min(lo) FROM r)) AND (interval, ts) < ('5min', 'infinity')  -- cota de tiempo
              GROUP BY 1 ORDER BY 1 DESC LIMIT $3
            ) SELECT * FROM grouped ORDER BY bucket
            """,
            selected,
            bucket,
            limit,
        )
        result = records(rows)
        # Lo que falta se juzga en SU tabla. `liquidations` es el historico de 5 min del proveedor (binance), y los
        # huecos «liquidations» de data_gap son del canal en directo (liquidations_realtime, scalp_collector y
        # liq_canal_mudo): con ellos esta serie callaba velas con su cifra guardada. Aqui una suma se calla cuando le
        # falta un punto de 5 min que ningun barrido certifica (anula_sin_barrido).
        muestras = [row.pop("muestras") for row in result]
        return await declared_series_response(
            conn,
            result,
            interval=interval,
            bucket=bucket,
            feed="liquidations_history",
            exchanges=("binance",),
            market="perpetual",
            symbol=selected,
            limit=limit,
            rala=True,
            muestras=muestras,
        )


def declarar_tramo_no_medible(
    payload: dict[str, Any], ws_symbol: str, brutos: list[float]
) -> None:
    """EL CERO NO ES UNA RESPUESTA.

    `coverage` y `data_gaps` hablan del FEED y dicen la verdad -llega entero-, pero de ahi un
    consumidor deducia "medido, y no hubo manos grandes". Es lo contrario: el umbral exige UNA
    OPERACION SUELTA de `whale_threshold_usd` -5 000 000 USD en BTC- y en spot eso pasa muy pocas veces.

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
            WITH RECURSIVE
            -- inicio de cada cubo con filas, del ultimo hacia atras, y luego se agrega solo desde el mas antiguo. Las cotas
            -- comparan (interval, ts) y no ts: asi solo sirve el indice de la clave primaria (ver /api/cvd/divergence)
            r(n, lo) AS (
              SELECT 1, date_bin($2::interval, (SELECT ts FROM spot_trades_agg WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) <= ('1min', 'infinity')
                                                 ORDER BY symbol DESC, exchange DESC, interval DESC, ts DESC LIMIT 1), '1970-01-01'::timestamptz)
              UNION ALL
              SELECT n + 1, date_bin($2::interval, (SELECT ts FROM spot_trades_agg WHERE symbol=$1 AND exchange='combined' AND venue_count=2 AND (interval, ts) >= ('1min', '-infinity') AND (interval, ts) < ('1min', r.lo)
                                                     ORDER BY symbol DESC, exchange DESC, interval DESC, ts DESC LIMIT 1), '1970-01-01'::timestamptz)
              FROM r WHERE n < $3 AND lo IS NOT NULL
            ), grouped AS (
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
              WHERE symbol=$1 AND exchange='combined' AND venue_count=2
                AND (interval, ts) >= ('1min', (SELECT min(lo) FROM r)) AND (interval, ts) < ('1min', 'infinity')  -- cota de tiempo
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

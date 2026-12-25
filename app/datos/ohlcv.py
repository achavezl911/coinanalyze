"""Las escrituras de ohlcv, y la regla de cuando una vela nativa de 4hour o daily es definitiva (finales).

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid
(salvo los dos de rollup_5m: el barrido historico lee por indice y los dos cuentan solo marcas en punto, _VELAS_5M).
La logica, las validaciones y los registros siguen en los llamadores. finales() no lee: compone texto SQL; rehechas() lee.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import asyncpg

# ------------------------------------------------------------------------------------------------ app/ingest.py
# VEL-1: el proveedor vuelve a dar cada hora sus ultimos 3 dias de daily y 7 de 4hour, y cualquier relleno a mano pasa por
# aqui. La marca es la fila cerrada de data_gap que deja la reposicion: de un dia como mucho, asi que se busca por la clave
# unica en un tramo de 24 horas (un «1 day» depende de la zona de la sesion). La leen esta sentencia y quita(); las de rollup_5m no, porque la viva solo mira 40 min (el
# fichero de un dia sale horas despues de acabar) y el barrido no toca lo que ya esta.
# Y una vela no se cambia por otra con menos volumen: es una respuesta mas corta, no una correccion (4.534 de 1min quedaron asi). Si el
# proveedor corrige a la baja de verdad, la nuestra se queda, K137 la dice al dia siguiente y la pone tools/archivo/repone_velas.py.
UPSERT_SQL = """
        INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low, close=EXCLUDED.close,
          volume=EXCLUDED.volume, buy_volume=EXCLUDED.buy_volume,
          tx=EXCLUDED.tx, btx=EXCLUDED.btx
          WHERE EXCLUDED.volume >= ohlcv.volume
            AND NOT EXISTS (  -- lo que repuso tools/archivo/repone_velas.py desde el fichero de la bolsa se queda
            SELECT 1 FROM data_gap g WHERE g.feed = 'ohlcv_' || EXCLUDED.interval AND g.exchange = 'binance' AND g.market = 'perpetual'
               AND g.symbol = EXCLUDED.symbol AND g.granularity = EXCLUDED.interval AND g.start_ts > EXCLUDED.ts - interval '24 hours'
               AND g.start_ts <= EXCLUDED.ts AND g.end_ts > EXCLUDED.ts AND g.status = 'recovered'
               AND g.detection_source = 'tools.archivo.repone_velas')
        """

# REV4-N3: la vela cerrada que `daily_agg.asienta` rehace con TODOS nuestros minutos. La regla del volumen protege a una vela entera de una
# respuesta mas corta; la que se quedo a medias puede traer mas volumen que nuestra suma (el del proveedor se aparta del nuestro hasta un 4,2 %)
# y pasaba por definitiva con el cierre de una hora antes. Que la guardada es de las terminadas lo dice ella: cierra como nuestro ultimo minuto
# -las 2.676 de 4 h y de un dia que se podian comparar en produccion, exactas- y nuestro recorrido cabe en el suyo. A esa se le aplica lo de
# siempre, el volumen; a la que no, la nuestra le gana aunque traiga menos. La repuesta del fichero de la bolsa se queda en los dos casos.
REHECHA_SQL = """
        INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low, close=EXCLUDED.close,
          volume=EXCLUDED.volume, buy_volume=EXCLUDED.buy_volume, tx=EXCLUDED.tx, btx=EXCLUDED.btx
          WHERE (EXCLUDED.volume >= ohlcv.volume OR ohlcv.close <> EXCLUDED.close
                 OR ohlcv.high < EXCLUDED.high OR ohlcv.low > EXCLUDED.low)
            AND NOT EXISTS (  -- lo que repuso tools/archivo/repone_velas.py desde el fichero de la bolsa se queda
            SELECT 1 FROM data_gap g WHERE g.feed = 'ohlcv_' || EXCLUDED.interval AND g.exchange = 'binance' AND g.market = 'perpetual'
               AND g.symbol = EXCLUDED.symbol AND g.granularity = EXCLUDED.interval AND g.start_ts > EXCLUDED.ts - interval '24 hours'
               AND g.start_ts <= EXCLUDED.ts AND g.end_ts > EXCLUDED.ts AND g.status = 'recovered'
               AND g.detection_source = 'tools.archivo.repone_velas')
        RETURNING 1
        """

# El unico eje que cambia entre la pasada viva y el barrido de recuperacion. Se elige de
# este diccionario y NUNCA se compone con texto de fuera: la consulta es una sola y por
# tanto la guarda de los cinco minutos es la MISMA para los dos caminos. Ese es el punto
# del diseno y no un detalle de estilo -- dos consultas serian dos guardas, y la segunda
# es la que algun dia se olvida.
_CONFLICTO_5M = {
    # Pasada viva: el bucket en curso cambia segun llegan minutos, asi que se reescribe.
    False: """ON CONFLICT(symbol,interval,ts) DO UPDATE SET
            open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low,
            close=EXCLUDED.close, volume=EXCLUDED.volume,
            buy_volume=EXCLUDED.buy_volume, tx=EXCLUDED.tx, btx=EXCLUDED.btx""",
    # Barrido historico: lo cerrado ya no cambia. Reescribir 31473 filas cada hora con
    # los mismos valores solo produce tuplas muertas y WAL, y el thin pool del nodo no
    # tiene margen para eso (VFree 4.00 MiB el 2026-08-30).
    True: "ON CONFLICT(symbol,interval,ts) DO NOTHING",
}

# Y LO QUE SE AGREGA, por el mismo eje. La pasada viva agrega sus 40 min de minutos. El barrido historico cubre
# HARD_DATA_RETENTION_DAYS + 1 dias, o sea TODO el 1min: agregarlo entero para que DO NOTHING tire lo que ya existia
# leia ~390 k filas cada hora y las ordenaba en disco (140, 12-14..12-16: 59 llamadas, 3,0 GB temporales). Recorre
# las ranuras de 5 min de la ventana que aun no tienen vela de 5min y agrega cada una por la clave primaria: entran
# las mismas filas (una ranura con su vela de 5min daba conflicto y no contaba) y la guarda es la misma, 5 de 5,
# escrita en las dos (test_duenos_tabla_2 las compara con el texto de antes, la de 4 de 5 incluida).
#
# LOS CINCO INSTANTES, no cinco filas (L54, Z2-19): la clave admite 12:03:00 y 12:03:30. Las dos leen solo marcas en
# punto de minuto; con la clave unica por ts, cinco de esas en una ranura son sus cinco minutos, y una fila a media
# marca ni cuenta ni suma.
_VELAS_5M = {
    False: """
          SELECT
            date_bin('5 minutes'::interval, ts, TIMESTAMPTZ '1970-01-01') AS bucket,
            symbol,
            (array_agg(open ORDER BY ts))[1] AS open,
            max(high) AS high,
            min(low) AS low,
            (array_agg(close ORDER BY ts DESC))[1] AS close,
            sum(volume) AS volume,
            sum(buy_volume) AS buy_volume,
            sum(tx)::bigint AS tx,
            sum(btx)::bigint AS btx
          FROM ohlcv
          WHERE interval = '1min'
            AND symbol = ANY($1::text[])
            AND ts >= to_timestamp($2)
            AND ts <= to_timestamp($3)
            AND ts = date_trunc('minute', ts)
          GROUP BY bucket, symbol
          -- Una vela de 5 min exige sus 5 minutos. Sin esto se persistian velas de 2 o 3
          -- minutos (incluida la del bucket en curso) indistinguibles de una vela cerrada:
          -- menos volumen, menos rango y un delta que alimentaba ATR, estructura y perfiles.
          HAVING COUNT(*) = 5
        """,
    True: """
          SELECT k.bucket, k.symbol, v.open, v.high, v.low, v.close, v.volume, v.buy_volume, v.tx, v.btx
          FROM (SELECT s.symbol, c.bucket
                FROM (SELECT DISTINCT unnest($1::text[]) AS symbol) s
                CROSS JOIN LATERAL generate_series(date_bin('5 minutes'::interval, to_timestamp($2), TIMESTAMPTZ '1970-01-01'),
                                                   to_timestamp($3), '5 minutes'::interval) AS c(bucket)
                LEFT JOIN LATERAL (SELECT true AS hay FROM ohlcv f  -- la ranura ya tiene su vela de 5min: una sonda
                                   WHERE f.symbol = s.symbol AND f.interval = '5min' AND f.ts = c.bucket LIMIT 1) e ON true
                WHERE e.hay IS NULL OFFSET 0) k  -- OFFSET 0: se descartan ANTES de agregar
          CROSS JOIN LATERAL (
            SELECT (array_agg(open ORDER BY ts))[1] AS open, max(high) AS high, min(low) AS low,
                   (array_agg(close ORDER BY ts DESC))[1] AS close, sum(volume ORDER BY ts) AS volume,
                   sum(buy_volume ORDER BY ts) AS buy_volume,  -- flotantes: en orden de ts, como la vela de antes
                   sum(tx)::bigint AS tx, sum(btx)::bigint AS btx, count(*) AS n
            FROM ohlcv
            WHERE symbol = k.symbol AND interval = '1min'
              AND ts >= greatest(k.bucket, to_timestamp($2)) AND ts < k.bucket + '5 minutes'::interval
              AND ts <= to_timestamp($3) AND ts = date_trunc('minute', ts)
          ) v
          WHERE v.n = 5  -- la vela de 5 min exige sus 5 minutos, como la pasada viva
        """,
}

# --------------------------------------------------------------------------------------------- app/daily_agg.py
# 'daily' no se purga a proposito: son 3 filas por dia y sostienen market_memory_2y.
RETENCION_SQL = (
    "DELETE FROM ohlcv WHERE "
    "(interval='1min' AND ts < now() - make_interval(days => $1)) OR "
    "(interval='5min' AND ts < now() - make_interval(days => $2)) OR "
    "(interval='4hour' AND ts < now() - make_interval(days => $2))"
)


# ------------------------------------------------------------------------- las lectoras de velas de 4hour y daily
DURACION = {"4hour": timedelta(hours=4), "daily": timedelta(days=1)}

# {s} simbolo, {t} corte, {iv} intervalo, {d} su duracion y {hasta} el ultimo limite cerrado en el corte. Entera y sin
# trocear: ARQUITECTURA/ lee las constantes literales, y de un trozo tomaria los CTE por tablas. Los minutos se leen por
# un tramo de la clave primaria con LIMIT o por sus marcas (= ANY): con «ts >= a AND ts < b» iba por ohlcv_ts_idx (todos
# los simbolos) y, con la estimacion inflada, saltaba el JIT (+120 ms por lectura).
_FINALES = """WHERE symbol={s} AND interval='{iv}'
        AND (ts + {d} > {t}
             OR ts < (SELECT least(ts, {hasta}) - {d} FROM ohlcv WHERE symbol={s} AND interval='{iv}' ORDER BY ts DESC LIMIT 1))
      UNION ALL (
        WITH ultima AS MATERIALIZED (
          SELECT ts, least(ts, {hasta}) - {d} AS desde FROM ohlcv WHERE symbol={s} AND interval='{iv}' ORDER BY ts DESC LIMIT 1
        ), firmes AS MATERIALIZED (  -- la que se comprueba, si tiene lo de nuestros minutos; la ultima guardada, cerrada, nunca
          SELECT v.* FROM (  -- OFFSET 0: primero ESA fila y despues la prueba; sin el, segun las estadisticas, se probaban todas
            SELECT o.ts, o.open, o.high, o.low, o.close, o.volume, o.buy_volume, o.delta
            FROM ultima u JOIN ohlcv o ON o.symbol={s} AND o.interval='{iv}' AND o.ts = u.desde AND o.ts < u.ts OFFSET 0) v
          WHERE coalesce({prueba}, true)  -- sin ningun minuto nuestro (el spot) no hay con que comparar
        ), faltan AS MATERIALIZED (  -- las cerradas desde ahi que no son firmes: a medias, mal o sin fila
          SELECT g AS ts FROM ultima u, generate_series(u.desde, {hasta} - {d}, {d}) g
          WHERE g >= u.desde AND g < {hasta} AND g NOT IN (SELECT ts FROM firmes)
        ), de_5min AS MATERIALIZED (
          SELECT f.ts, n.* FROM faltan f CROSS JOIN LATERAL (
            SELECT (array_agg(open ORDER BY ts))[1] AS open, max(high) AS high, min(low) AS low,
                   (array_agg(close ORDER BY ts DESC))[1] AS close, sum(volume ORDER BY ts) AS volume,
                   sum(buy_volume ORDER BY ts) AS buy_volume
            FROM ohlcv WHERE symbol={s} AND interval='5min' AND ts = ANY(ARRAY(
              SELECT generate_series(f.ts, f.ts + {d} - interval '5 minutes', interval '5 minutes')))
            HAVING count(*) = {n5}) n
        ), de_1min AS MATERIALIZED (  -- solo de las que no tienen todas las de 5min
          SELECT f.ts, n.* FROM (SELECT ts FROM faltan WHERE ts NOT IN (SELECT ts FROM de_5min) OFFSET 0) f CROSS JOIN LATERAL (
            SELECT (array_agg(open ORDER BY ts))[1] AS open, max(high) AS high, min(low) AS low,
                   (array_agg(close ORDER BY ts DESC))[1] AS close, sum(volume ORDER BY ts) AS volume,
                   sum(buy_volume ORDER BY ts) AS buy_volume
            FROM ohlcv WHERE symbol={s} AND interval='1min' AND ts = ANY(ARRAY(
              SELECT generate_series(f.ts, f.ts + {d} - interval '1 minute', interval '1 minute')))
            HAVING count(*) = {n1}) n
        )
        SELECT {s},'{iv}',ts,open,high,low,close,volume,buy_volume,delta FROM (
          SELECT * FROM firmes
          UNION ALL SELECT ts,open,high,low,close,volume,buy_volume,2*buy_volume-volume FROM de_5min
          UNION ALL SELECT ts,open,high,low,close,volume,buy_volume,2*buy_volume-volume FROM de_1min) v
      )"""


# La prueba de que la vela v es definitiva: nuestro ultimo tramo de 5min -o, si falta, nuestro ultimo minuto- tiene su mismo
# cierre y cabe en su maximo y su minimo. NULL si no tenemos ninguno de los dos.
_PRUEBA = """(SELECT m.close = v.close AND m.high <= v.high AND m.low >= v.low FROM ohlcv m
              WHERE m.symbol={s} AND m.interval='5min' AND m.ts = v.ts + {d} - interval '5 minutes'),
            (SELECT m.close = v.close AND m.high <= v.high AND m.low >= v.low FROM ohlcv m
              WHERE m.symbol={s} AND m.interval='1min' AND m.ts = v.ts + {d} - interval '1 minute')"""
# Contra TODOS nuestros tramos de 5min, volumen incluido (el del proveedor se aparta del nuestro hasta un 4,2 %: de ahi el 0,95):
# false si no caben en ella; NULL si caben o no hay. Cuesta de 0,5 a 1,1 ms por vela. La pasada de `daily` la mira siempre; una
# lectora, solo si nos faltan el ultimo tramo y el ultimo minuto: entonces vale la del proveedor si lo que si tenemos cabe.
_CABEN = """(SELECT false FROM (SELECT * FROM ohlcv WHERE (symbol, interval, ts) >= ({s}, '5min', v.ts)
                                               AND (symbol, interval, ts) < ({s}, '5min', v.ts + {d})
                                  ORDER BY symbol, interval, ts LIMIT 2 * {n5}) m
              WHERE m.ts = date_bin('5 minutes', m.ts, 'epoch')
              HAVING max(m.high) > v.high OR min(m.low) < v.low OR 0.95 * sum(m.volume) > v.volume)"""


def finales(simbolo: str, intervalo: str, corte: str, *, entera: bool = False) -> str:
    """L39-P y L39-Q: lo que sigue a «SELECT symbol,interval,ts,open,high,low,close,volume,buy_volume,delta FROM ohlcv» para
    leer las velas de 4hour o daily de un simbolo sin tomar por cerrada una a la que le falta su final.

    `daily_agg` reescribe la vela en curso una vez por hora, a los 45 s: a las 04:00:31 la de 00:00-04:00 ya ha cerrado y
    guarda lo de las 03:01. La ULTIMA fila guardada, si ya cerro, esta a medias: una pasada empezada despues de su cierre
    habria escrito la siguiente (`valid_ts` rechaza una vela posterior al inicio de la pasada). El latido de `daily` no
    sirve: dice ok aunque el proveedor falle.

    Que detras haya otra NO la hace definitiva (L39P-N3): el proveedor pudo dar esa mal y la siguiente bien, o un relleno
    a mano pedido antes del cierre pudo escribirla despues. La prueba sale de la vela, contra nuestros minutos (_PRUEBA);
    sin el ultimo vale si lo demas nuestro cabe en ella (_CABEN): lo que el proveedor dejo a medias ya lo quito `asienta`.

    Se comprueba la que acaba de cerrar en `corte` -o, si lo guardado se queda antes, la anterior a la ultima-, y basta: un
    relleno a mano solo puede estropear la que estaba en curso al pedirlo, y lo que el proveedor deje a medias al entrar una
    posterior lo arregla `daily_agg.asienta` en la misma transaccion. Va por el corte y no por lo ultimo guardado para que la
    respuesta de un corte pasado no dependa de lo que llego despues. Comprobar la serie entera costaba +16 ms por lectura
    (300 dias de 4hour).

    Las cerradas desde esa que no son definitivas, o que no tienen fila, se rehacen con nuestras velas de 5min (48 de 48; 288
    de 288 la diaria) o, si no estan todas, con las de 1min (240; 1440); sin ninguna de las dos completas no hay fila: vela
    ausente. Lo demas, incluida la vela en curso, sale tal cual, y el que llama sigue filtrando por su corte. Una sola
    sentencia, una sola foto.

    `simbolo` y `corte` son texto SQL del codigo ($1, $4...), nunca un dato de fuera; `intervalo`, '4hour' o 'daily'.
    `entera`: _CABEN siempre, y primero; solo la pasada de `daily`."""
    segundos = int(DURACION[intervalo].total_seconds())
    c = {"s": f"{simbolo}::text", "t": f"{corte}::timestamptz", "iv": intervalo, "d": f"interval '{segundos} seconds'",
         "n5": segundos // 300, "n1": segundos // 60}
    c["hasta"] = f"date_bin({c['d']}, {c['t']}, 'epoch')"
    return _FINALES.format(prueba=", ".join((_CABEN, _PRUEBA) if entera else (_PRUEBA, _CABEN)).format(**c), **c)


def tabla_finales(simbolo: str, intervalo: str, corte: str, *, entera: bool = False) -> str:
    """finales() entera, para una consulta que elige su origen: va donde iria «ohlcv», con su mismo nombre."""
    return ("(SELECT symbol,interval,ts,open,high,low,close,volume,buy_volume,delta FROM ohlcv"
            f" {finales(simbolo, intervalo, corte, entera=entera)}) ohlcv")


async def rehechas(conn: asyncpg.Connection, symbol: str, interval: str, corte: datetime) -> tuple[Any, list[Any]]:
    """(marca de la ultima vela guardada o None, filas para upsert() de las cerradas en `corte`, desde la anterior a esa, que
    no son definitivas o faltan y nuestros minutos completan). Lee; no escribe."""
    ultima = await conn.fetchval("SELECT max(ts) FROM ohlcv WHERE symbol=$1 AND interval=$2", symbol, interval)
    if ultima is None:
        return None, []
    filas = await conn.fetch(
        f"""
        SELECT ts, symbol, interval, open, high, low, close, volume, buy_volume, n.tx, n.btx
        FROM {tabla_finales('$1', interval, '$3', entera=True)}
        CROSS JOIN LATERAL (
          SELECT sum(m.tx)::bigint AS tx, sum(m.btx)::bigint AS btx FROM ohlcv m
          WHERE m.symbol=$1 AND m.interval IN ('5min', '1min') AND m.ts >= ohlcv.ts AND m.ts < ohlcv.ts + $5::interval
            AND m.ts = date_bin(CASE m.interval WHEN '5min' THEN interval '5 minutes' ELSE interval '1 minute' END, m.ts, 'epoch')
          GROUP BY m.interval HAVING count(*) = extract(epoch FROM $5::interval) / CASE m.interval WHEN '5min' THEN 300 ELSE 60 END
          ORDER BY m.interval DESC LIMIT 1) n
        WHERE ts >= $4 AND ts + $5::interval <= $3
          AND NOT EXISTS (SELECT 1 FROM ohlcv o WHERE o.symbol=$1 AND o.interval=$2 AND o.ts = ohlcv.ts AND o.ts = $4
                             AND (o.high, o.low, o.close, o.volume) = (ohlcv.high, ohlcv.low, ohlcv.close, ohlcv.volume))
        ORDER BY ts
        """,
        symbol, interval, corte, ultima - DURACION[interval], DURACION[interval],
    )
    return ultima, [tuple(f) for f in filas]


async def pon_rehechas(conn: asyncpg.Connection, filas: list[Any]) -> list[Any]:
    """Escribe las de rehechas() que ganan a lo guardado (REHECHA_SQL) y devuelve esas: las que de verdad entraron."""
    return [f for f in filas if await conn.fetchval(REHECHA_SQL, *f)]


async def entraron(conn: asyncpg.Connection, records: list[tuple[object, ...]]) -> set[tuple[str, datetime]]:
    """(simbolo, marca) de las filas, todas de un intervalo, que estan guardadas despues de upsert(): tal cual, o rechazadas solo por el
    volumen con una guardada que cierra igual y en la que caben. Esa es la misma vela ya terminada, y `asienta` no la quita ni la rehace; la
    que cierra en otro sitio, o se queda corta de recorrido, no."""
    filas = await conn.fetch(
        """
        SELECT o.symbol, o.ts, o.open, o.high, o.low, o.close, o.volume, o.buy_volume, o.tx, o.btx FROM ohlcv o
        JOIN (SELECT DISTINCT * FROM unnest($1::text[], $2::timestamptz[])) AS k(symbol, ts) ON o.symbol = k.symbol AND o.ts = k.ts
        WHERE o.interval = $3
        """, [r[1] for r in records], [r[0] for r in records], records[0][2])
    dichas: dict[tuple[object, object], list[tuple[Any, ...]]] = {}
    for r in records:
        dichas.setdefault((r[1], r[0]), []).append(r[3:])
    return {(f["symbol"], f["ts"]) for f in filas for d in dichas[f["symbol"], f["ts"]]
            if tuple(f)[2:] == d or (f["close"] == d[3] and f["high"] >= d[1] and f["low"] <= d[2] and f["volume"] > d[4])}


async def terminada(conn: asyncpg.Connection, symbol: str, interval: str, ts: datetime) -> bool:
    """Si nuestros minutos prueban que la guardada es definitiva, con la misma prueba que piden las lectoras (finales, `entera`). Sin nuestro
    ultimo tramo, o sin ninguno, no lo prueban."""
    c = {"s": "$1::text", "d": f"interval '{int(DURACION[interval].total_seconds())} seconds'", "n5": DURACION[interval] // timedelta(minutes=5)}
    prueba = f"{_CABEN}, {_PRUEBA}".format(**c)
    return bool(await conn.fetchval(
        f"SELECT coalesce({prueba}, false) FROM ohlcv v WHERE v.symbol=$1 AND v.interval=$2 AND v.ts=$3", symbol, interval, ts))


async def quita(conn: asyncpg.Connection, symbol: str, interval: str, ts: datetime) -> Any:
    """Quita una vela que cerro sin que nadie la completara: ausente es verdad; a medias, no. La repuesta esta entera."""
    return await conn.execute("""
        DELETE FROM ohlcv WHERE symbol=$1 AND interval=$2 AND ts=$3
          AND NOT EXISTS (  -- lo que repuso tools/archivo/repone_velas.py desde el fichero de la bolsa se queda
            SELECT 1 FROM data_gap g WHERE g.feed = 'ohlcv_' || $2 AND g.exchange = 'binance' AND g.market = 'perpetual'
               AND g.symbol = $1 AND g.granularity = $2 AND g.start_ts > $3 - interval '24 hours'
               AND g.start_ts <= $3 AND g.end_ts > $3 AND g.status = 'recovered'
               AND g.detection_source = 'tools.archivo.repone_velas')""", symbol, interval, ts)


# ------------------------------------------------------------------------------------- tools/archivo/repone_velas.py
REPONE_SQL = """
        INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low, close=EXCLUDED.close,
          volume=EXCLUDED.volume, buy_volume=EXCLUDED.buy_volume, tx=EXCLUDED.tx, btx=EXCLUDED.btx
        """


async def cerrojo(conn: asyncpg.Connection) -> None:
    """Nadie mas escribe la tabla hasta que acabe la transaccion del llamador, que pone su lock_timeout. Con el, quien espere
    ve la marca al entrar: su foto es de despues."""
    await conn.execute("LOCK TABLE ohlcv IN SHARE ROW EXCLUSIVE MODE")


async def repone(conn: asyncpg.Connection, records: list[tuple[object, ...]]) -> Any:
    """La vela entera de la bolsa (o, al deshacer, la de antes), sea cual sea la que hay."""
    return await conn.executemany(REPONE_SQL, records)


async def upsert(conn: asyncpg.Connection, records: list[tuple[object, ...]]) -> Any:
    return await conn.executemany(UPSERT_SQL, records)


async def rollup_5m(conn: asyncpg.Connection, symbols: list[str], start_ts: int, end_ts: int,
                    only_missing: bool) -> Any:
    """Velas de 5min a partir de las de 1min guardadas. Devuelve cuantas se insertaron o reescribieron."""
    return await conn.fetchval(
        f"""
        WITH bars AS ({_VELAS_5M[only_missing]}), upserted AS (
          INSERT INTO ohlcv(
            ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx
          )
          SELECT bucket,symbol,'5min',open,high,low,close,volume,buy_volume,tx,btx
          FROM bars
          {_CONFLICTO_5M[only_missing]}
          RETURNING 1
        )
        SELECT count(*) FROM upserted
        """,
        symbols,
        start_ts,
        end_ts,
    )


async def retencion(conn: asyncpg.Connection, hard_days: int, htf_days: int) -> str:
    """1min a hard_days; 5min y 4hour a htf_days; daily nunca."""
    return await conn.execute(RETENCION_SQL, hard_days, htf_days)

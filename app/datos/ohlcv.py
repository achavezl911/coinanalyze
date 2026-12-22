"""Las escrituras de ohlcv, y la regla de cuando una vela nativa de 4hour o daily es definitiva (finales).

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid
(salvo los dos de rollup_5m: el barrido historico lee por indice y los dos cuentan solo marcas en punto, _VELAS_5M).
La logica, las validaciones y los registros siguen en los llamadores. finales() no lee: compone texto SQL.
"""

from __future__ import annotations

from typing import Any

import asyncpg

# ------------------------------------------------------------------------------------------------ app/ingest.py
UPSERT_SQL = """
        INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
        ON CONFLICT(symbol,interval,ts) DO UPDATE SET
          open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low, close=EXCLUDED.close,
          volume=EXCLUDED.volume, buy_volume=EXCLUDED.buy_volume,
          tx=EXCLUDED.tx, btx=EXCLUDED.btx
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
# {s} simbolo, {t} corte, {iv} intervalo, {d} su duracion y {hasta} el ultimo limite cerrado en el corte. Entera y sin
# trocear: ARQUITECTURA/ lee las constantes literales, y de un trozo tomaria los CTE por tablas.
_FINALES = """WHERE symbol={s} AND interval='{iv}'
        AND ts <> (SELECT CASE WHEN ts + {d} <= {t} THEN ts ELSE 'infinity' END
                   FROM (SELECT ts FROM ohlcv WHERE symbol={s} AND interval='{iv}' ORDER BY ts DESC LIMIT 1) u)
      UNION ALL (
        WITH dudosa AS MATERIALIZED (  -- sin filas si la ultima guardada sigue en curso: entonces no se lee nada mas
          SELECT ts AS desde FROM (SELECT ts FROM ohlcv WHERE symbol={s} AND interval='{iv}' ORDER BY ts DESC LIMIT 1) u
          WHERE ts + {d} <= {t}
        ), de_5min AS MATERIALIZED (
          SELECT date_bin({d}, ts, 'epoch') AS ts, (array_agg(open ORDER BY ts))[1] AS open, max(high) AS high,
                 min(low) AS low, (array_agg(close ORDER BY ts DESC))[1] AS close, sum(volume ORDER BY ts) AS volume,
                 sum(buy_volume ORDER BY ts) AS buy_volume
          FROM ohlcv
          WHERE symbol={s} AND interval='5min' AND ts >= (SELECT desde FROM dudosa) AND ts < {hasta}
            AND ts = date_bin('5 minutes', ts, 'epoch')
          GROUP BY 1 HAVING count(*) = {n5}
        ), de_1min AS MATERIALIZED (  -- solo se leen si a alguna le faltan las de 5min
          SELECT date_bin({d}, ts, 'epoch') AS ts, (array_agg(open ORDER BY ts))[1] AS open, max(high) AS high,
                 min(low) AS low, (array_agg(close ORDER BY ts DESC))[1] AS close, sum(volume ORDER BY ts) AS volume,
                 sum(buy_volume ORDER BY ts) AS buy_volume
          FROM ohlcv
          WHERE symbol={s} AND interval='1min' AND ts >= (SELECT desde FROM dudosa) AND ts < {hasta}
            AND ts = date_bin('1 minute', ts, 'epoch')
            AND (SELECT count(de_5min.ts) * {d} + desde < {hasta} FROM dudosa LEFT JOIN de_5min ON true GROUP BY desde)
          GROUP BY 1 HAVING count(*) = {n1}
        )
        SELECT {s},'{iv}',ts,open,high,low,close,volume,buy_volume,2*buy_volume-volume FROM (
          SELECT * FROM de_5min UNION ALL SELECT * FROM de_1min WHERE ts NOT IN (SELECT ts FROM de_5min)) v
      )"""


def finales(simbolo: str, intervalo: str, corte: str) -> str:
    """L39-P: lo que sigue a «SELECT symbol,interval,ts,open,high,low,close,volume,buy_volume,delta FROM ohlcv» para leer
    las velas de 4hour o daily de un simbolo sin tomar por cerrada una a la que le falta su ultima hora.

    `daily_agg` reescribe la vela en curso una vez por hora, a los 45 s: a las 04:00:31 la de 00:00-04:00 ya ha cerrado y
    guarda lo de las 03:01. Es DEFINITIVA cuando la pasada que la escribio EMPEZO despues de su cierre, y el testigo es
    la fila siguiente: `valid_ts` rechaza la vela con ts > inicio de la pasada, asi que una fila con ts >= cierre solo la
    escribe una pasada empezada despues, con respuesta del proveedor para ESE simbolo y ESE intervalo, y en la misma
    transaccion que las anteriores. El latido de `daily` no sirve: dice ok aunque el proveedor falle
    (daily_ohlcv_refresh_failed solo se registra), su hora es la del final de la pasada y no distingue simbolos.

    Solo la ULTIMA fila guardada puede, pues, estar cerrada en `corte` sin ser definitiva. Si lo esta, ella y las
    cerradas que falten detras se rehacen con nuestras velas de 5min (48 de 48; 288 de 288 la diaria) o, si no estan
    todas, con las de 1min (240; 1440); sin ninguna de las dos completas no hay fila: vela ausente. Lo demas, incluida la
    vela en curso, sale tal cual, y el que llama sigue filtrando por su corte. Una sola sentencia, una sola foto.

    `simbolo` y `corte` son texto SQL del codigo ($1, $4...), nunca un dato de fuera; `intervalo`, '4hour' o 'daily'."""
    segundos = {"4hour": 14400, "daily": 86400}[intervalo]
    t, d = f"{corte}::timestamptz", f"interval '{segundos} seconds'"
    return _FINALES.format(s=f"{simbolo}::text", t=t, iv=intervalo, d=d, hasta=f"date_bin({d}, {t}, 'epoch')",
                           n5=segundos // 300, n1=segundos // 60)


def tabla_finales(simbolo: str, intervalo: str, corte: str) -> str:
    """finales() entera, para una consulta que elige su origen: va donde iria «ohlcv», con su mismo nombre."""
    return ("(SELECT symbol,interval,ts,open,high,low,close,volume,buy_volume,delta FROM ohlcv"
            f" {finales(simbolo, intervalo, corte)}) ohlcv")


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

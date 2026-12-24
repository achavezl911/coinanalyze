"""Las escrituras de spot_trades_agg, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza sus sentencias con el mismo
metodo y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su
queryid. La logica, las validaciones y los registros siguen en los llamadores.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import asyncpg

# ------------------------------------------------------------------------------------ app/ws_collector.py
# Un minuto guardado no encoge: el proceso que arranco despues solo tiene las operaciones rezagadas de ese minuto
# (covered_seconds 0) y su trozo no pisa el total del que lo escucho.
# CAP-7: entre dos procesos que oyeron cada uno un trozo del mismo minuto queda el que oyo mas segundos, aunque el otro moviera mas: el
# que se va escribe el suyo al parar. Un proceso escribe cada minuto una vez, cuando ya no puede llegarle nada: el trozo de una rezagada
# nunca dice mas segundos que la fila.
MINUTO_SQL = """
                        INSERT INTO spot_trades_agg(
                          ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,
                          inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,
                          retail_buy_usd,retail_sell_usd,trade_count,covered_seconds
                        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                        ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET
                          buy_vol_usd=EXCLUDED.buy_vol_usd,
                          sell_vol_usd=EXCLUDED.sell_vol_usd,
                          inst_buy_usd=EXCLUDED.inst_buy_usd,
                          inst_sell_usd=EXCLUDED.inst_sell_usd,
                          mid_buy_usd=EXCLUDED.mid_buy_usd,
                          mid_sell_usd=EXCLUDED.mid_sell_usd,
                          retail_buy_usd=EXCLUDED.retail_buy_usd,
                          retail_sell_usd=EXCLUDED.retail_sell_usd,
                          trade_count=EXCLUDED.trade_count,
                          covered_seconds=EXCLUDED.covered_seconds
                        WHERE COALESCE(spot_trades_agg.covered_seconds,0) <= COALESCE(EXCLUDED.covered_seconds,0)
                          AND (spot_trades_agg.covered_seconds < EXCLUDED.covered_seconds
                            OR (spot_trades_agg.trade_count <= EXCLUDED.trade_count
                              AND spot_trades_agg.buy_vol_usd <= EXCLUDED.buy_vol_usd
                              AND spot_trades_agg.sell_vol_usd <= EXCLUDED.sell_vol_usd))
                        """

# La fila combinada exige los dos venues: cada uno, con su fila o entre los callados ($3), que cuentan cero sin tener fila. Callado es
# el que se oyo el minuto entero y no opero (app/escucha.py Totales); un corte no lo es, y entonces no se escribe.
# Su covered_seconds es el minimo de los dos, y NULL si alguno no lo sabe: MIN a secas se salta los NULL y daria por
# escuchado el minuto con los segundos del otro. El callado tiene 60: el minimo es el del que opero.
COMBINADA_SQL = """
                        INSERT INTO spot_trades_agg(
                          ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,
                          inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,
                          retail_buy_usd,retail_sell_usd,trade_count,covered_seconds
                        )
                        SELECT ts,symbol,'combined',2,'1min',
                          SUM(buy_vol_usd),SUM(sell_vol_usd),SUM(inst_buy_usd),SUM(inst_sell_usd),
                          SUM(mid_buy_usd),SUM(mid_sell_usd),SUM(retail_buy_usd),SUM(retail_sell_usd),
                          SUM(trade_count)::integer,
                          CASE WHEN COUNT(covered_seconds)=COUNT(*) THEN MIN(covered_seconds) END
                        FROM spot_trades_agg
                        WHERE symbol=$1 AND ts=$2 AND exchange IN ('binance','bybit')
                        GROUP BY ts,symbol
                        HAVING COUNT(DISTINCT exchange)=2 OR array_agg(exchange) || $3::text[] @> ARRAY['binance','bybit']
                        ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET
                          venue_count=EXCLUDED.venue_count,
                          buy_vol_usd=EXCLUDED.buy_vol_usd,
                          sell_vol_usd=EXCLUDED.sell_vol_usd,
                          inst_buy_usd=EXCLUDED.inst_buy_usd,
                          inst_sell_usd=EXCLUDED.inst_sell_usd,
                          mid_buy_usd=EXCLUDED.mid_buy_usd,
                          mid_sell_usd=EXCLUDED.mid_sell_usd,
                          retail_buy_usd=EXCLUDED.retail_buy_usd,
                          retail_sell_usd=EXCLUDED.retail_sell_usd,
                          trade_count=EXCLUDED.trade_count,
                          covered_seconds=EXCLUDED.covered_seconds
                        """

# --------------------------------------------------------------------------------------- scripts/spot_repone.py
# El vivo espera con sus minutos en memoria (app/ws_collector.py flush_minute los retiene y reintenta) y los lectores no se
# enteran. Sin este cerrojo, dos transacciones que pusieran cada una un mercado del mismo minuto no verian la fila de la
# otra y la combinada no naceria.
CERROJO_SQL = "LOCK TABLE spot_trades_agg IN SHARE ROW EXCLUSIVE MODE"

# Un minuto de un mercado, entero, desde el fichero publico. El que el vivo escucho entero no se toca, diga lo que diga quien llama.
REPONE_SQL = """
                        INSERT INTO spot_trades_agg(
                          ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,
                          inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,
                          retail_buy_usd,retail_sell_usd,trade_count,covered_seconds
                        ) VALUES($1,$2,$3,1,'1min',$4,$5,$6,$7,$8,$9,$10,$11,$12,60)
                        ON CONFLICT(symbol,exchange,interval,ts) DO UPDATE SET
                          venue_count=EXCLUDED.venue_count,
                          buy_vol_usd=EXCLUDED.buy_vol_usd,
                          sell_vol_usd=EXCLUDED.sell_vol_usd,
                          inst_buy_usd=EXCLUDED.inst_buy_usd,
                          inst_sell_usd=EXCLUDED.inst_sell_usd,
                          mid_buy_usd=EXCLUDED.mid_buy_usd,
                          mid_sell_usd=EXCLUDED.mid_sell_usd,
                          retail_buy_usd=EXCLUDED.retail_buy_usd,
                          retail_sell_usd=EXCLUDED.retail_sell_usd,
                          trade_count=EXCLUDED.trade_count,
                          covered_seconds=EXCLUDED.covered_seconds
                        WHERE spot_trades_agg.covered_seconds IS DISTINCT FROM 60
                        """

# Los dos que siguen (LR10-R) tocan un minuto que el vivo escribio, y solo si sigue siendo, cifra a cifra, el que se comparo con el
# fichero: `visto` es su row_to_json de entonces. Aqui, el que dice 60 y es corto; nunca con las mismas operaciones o menos.
CORTO_DE_60_SQL = """
UPDATE spot_trades_agg s
   SET buy_vol_usd=n.buy_vol_usd, sell_vol_usd=n.sell_vol_usd, inst_buy_usd=n.inst_buy_usd, inst_sell_usd=n.inst_sell_usd,
       mid_buy_usd=n.mid_buy_usd, mid_sell_usd=n.mid_sell_usd, retail_buy_usd=n.retail_buy_usd, retail_sell_usd=n.retail_sell_usd,
       trade_count=n.trade_count
  FROM unnest($1::text[], $2::text[], $3::timestamptz[], $4::text[], $5::float8[], $6::float8[], $7::float8[], $8::float8[],
              $9::float8[], $10::float8[], $11::float8[], $12::float8[], $13::integer[])
       AS n(symbol, exchange, ts, visto, buy_vol_usd, sell_vol_usd, inst_buy_usd, inst_sell_usd, mid_buy_usd, mid_sell_usd,
            retail_buy_usd, retail_sell_usd, trade_count)
 WHERE s.symbol = n.symbol AND s.exchange = n.exchange AND s.interval = '1min' AND s.ts = n.ts
   AND s.covered_seconds = 60 AND s.trade_count < n.trade_count AND row_to_json(s)::text = n.visto
RETURNING 1"""

# El que no dice cuantos segundos cubre y el fichero prueba entero: cambia eso y ni una cifra.
SIN_SEGUNDOS_SQL = """
UPDATE spot_trades_agg s SET covered_seconds = 60
  FROM unnest($1::text[], $2::text[], $3::timestamptz[], $4::text[]) AS n(symbol, exchange, ts, visto)
 WHERE s.symbol = n.symbol AND s.exchange = n.exchange AND s.interval = '1min' AND s.ts = n.ts
   AND s.covered_seconds IS NULL AND row_to_json(s)::text = n.visto
RETURNING 1"""

QUITA_SQL = """
DELETE FROM spot_trades_agg s USING unnest($1::text[], $2::text[], $3::timestamptz[]) AS k(symbol, exchange, ts)
 WHERE s.symbol = k.symbol AND s.exchange = k.exchange AND s.interval = '1min' AND s.ts = k.ts"""
DEVUELVE_SQL = "INSERT INTO spot_trades_agg SELECT f.* FROM json_populate_recordset(NULL::spot_trades_agg, $1::json) f"

# --------------------------------------------------------------------------------------------- app/daily_agg.py
RETENCION_SQL = "DELETE FROM spot_trades_agg WHERE ts < now() - make_interval(days => $1)"


Callados = dict[tuple[str, datetime], list[str]]  # (symbol, ts) -> los venues sin fila que cuentan como cero


def _con_callados(minutos: list[tuple[str, datetime]], callados: Callados | None) -> list[tuple[str, datetime, list[str]]]:
    return [(symbol, ts, (callados or {}).get((symbol, ts), [])) for symbol, ts in minutos]


async def escribe_minuto(conn: asyncpg.Connection, records: list[tuple[object, ...]],
                         minutos: list[tuple[str, datetime]], callados: Callados | None = None) -> Any:
    """Las filas por venue y, despues, la combinada de cada (symbol, ts) tocado. En la transaccion del llamador."""
    await conn.executemany(MINUTO_SQL, records)
    return await conn.executemany(COMBINADA_SQL, _con_callados(minutos, callados))


async def cerrojo(conn: asyncpg.Connection) -> None:
    """Nadie mas escribe la tabla hasta que acabe la transaccion del llamador, que pone su lock_timeout."""
    await conn.execute(CERROJO_SQL)


async def repone(conn: asyncpg.Connection, records: list[tuple[object, ...]],
                 minutos: list[tuple[str, datetime]], callados: Callados | None = None) -> None:
    """Los minutos repuestos de cada mercado y, con la misma sentencia que el vivo, la combinada de cada (symbol, ts)."""
    await conn.executemany(REPONE_SQL, records)
    await conn.executemany(COMBINADA_SQL, _con_callados(minutos, callados))


async def repone_cortos_de_60(conn: asyncpg.Connection, filas: list[tuple[object, ...]]) -> int:
    """(symbol, exchange, ts, visto, los ocho importes, trade_count) de minutos que decian 60 y el fichero prueba cortos. Cuantos
    entraron: uno que ya no es `visto` no entra. La combinada, despues, con `repone`."""
    return len(await conn.fetch(CORTO_DE_60_SQL, *map(list, zip(*filas, strict=True))))


async def da_por_enteros(conn: asyncpg.Connection, filas: list[tuple[object, ...]]) -> int:
    """(symbol, exchange, ts, visto) de minutos sin covered_seconds que el fichero prueba enteros. Cuantos entraron, como arriba."""
    return len(await conn.fetch(SIN_SEGUNDOS_SQL, *map(list, zip(*filas, strict=True))))


async def devuelve(conn: asyncpg.Connection, claves: list[tuple[str, str, datetime]], filas: str) -> None:
    """Esas claves (symbol, exchange, ts), como estaban: fuera lo que haya y dentro `filas`, una lista JSON de filas enteras."""
    await conn.execute(QUITA_SQL, *([c[i] for c in claves] for i in range(3)))
    await conn.execute(DEVUELVE_SQL, filas)


async def retencion(conn: asyncpg.Connection, hard_days: int) -> str:
    return await conn.execute(RETENCION_SQL, hard_days)

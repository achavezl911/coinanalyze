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
                        WHERE spot_trades_agg.trade_count <= EXCLUDED.trade_count
                          AND spot_trades_agg.buy_vol_usd <= EXCLUDED.buy_vol_usd
                          AND spot_trades_agg.sell_vol_usd <= EXCLUDED.sell_vol_usd
                          AND COALESCE(spot_trades_agg.covered_seconds,0) <= COALESCE(EXCLUDED.covered_seconds,0)
                        """

# La fila combinada exige los dos venues: con uno solo no se escribe.
# Su covered_seconds es el minimo de los dos, y NULL si alguno no lo sabe: MIN a secas se salta los NULL y daria por
# escuchado el minuto con los segundos del otro.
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
                        HAVING COUNT(DISTINCT exchange)=2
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

# --------------------------------------------------------------------------------------------- app/daily_agg.py
RETENCION_SQL = "DELETE FROM spot_trades_agg WHERE ts < now() - make_interval(days => $1)"


async def escribe_minuto(conn: asyncpg.Connection, records: list[tuple[object, ...]],
                         minutos: list[tuple[str, datetime]]) -> Any:
    """Las filas por venue y, despues, la combinada de cada (symbol, ts) tocado. En la transaccion del llamador."""
    await conn.executemany(MINUTO_SQL, records)
    return await conn.executemany(COMBINADA_SQL, minutos)


async def retencion(conn: asyncpg.Connection, hard_days: int) -> str:
    return await conn.execute(RETENCION_SQL, hard_days)

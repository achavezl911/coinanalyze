"""Las escrituras de metrics_snapshot, y solo ellas.

Cada funcion recibe el conn del llamador (no abre conexion ni transaccion) y lanza UNA sentencia con el mismo metodo
y los mismos parametros, en el mismo orden, que tenia su llamador. Los textos son los de antes: conservan su queryid.
La logica, las validaciones y los registros siguen en los llamadores.
"""

from __future__ import annotations

import asyncpg

# ------------------------------------------------------------------------------------------------ app/metrics.py
# clock_timestamp() is read when the statement executes, not when the transaction
# began (now()/CURRENT_TIMESTAMP are frozen at BEGIN). Combined with the exclusive
# advisory lock in publish_snapshot(), this keeps `ts` ordering equal to real
# publication order across both the OHLCV and metrics cycles.
INSERTA_SQL = """
        INSERT INTO metrics_snapshot(
          ts, symbol, price, oi, oi_chg_24h_pct, oi_vol_24h_ratio, vol_24h,
          delta_3min, cvd_session, cvd_nyse_session, cvd_spot_24h,
          cvd_spot_session, oi_bybit, liq_ratio_24h, cvd_diff_24h,
          cvd_diff_ses, fr_avg, pfr_avg, long_liq_24h, short_liq_24h,
          whale_intensity, whale_label, regime_score, regime_label, price_dir_1h,
          btr_15m, btr_1h, btr_24h, pfr_fr_div, price_cutoff_at,
          metrics_cutoff_at, spot_vol_24h, cvd_spot_imbalance_24h,
          cvd_fut_imbalance_24h, regime_logic_version
        ) VALUES (
          clock_timestamp(), $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,
          $18,$19,$20,$21,$22,$23,$24,$25,$26,$27,$28,$29,$30,$31,$32,$33,$34
        )
        """

# --------------------------------------------------------------------------------------------- app/daily_agg.py
RETENCION_SQL = "DELETE FROM metrics_snapshot WHERE ts < now() - make_interval(days => $1)"


async def inserta(conn: asyncpg.Connection, *valores: object) -> str:
    """Los 34 valores en el orden de las columnas, de symbol a regime_logic_version."""
    return await conn.execute(INSERTA_SQL, *valores)


async def retencion(conn: asyncpg.Connection, snapshot_days: int) -> str:
    return await conn.execute(RETENCION_SQL, snapshot_days)

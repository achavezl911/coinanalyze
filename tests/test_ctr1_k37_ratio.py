"""CTR1-N9 · K37 juzga los largos y cortos hasta el ultimo dia que ya tiene el fichero diario de Binance. El de ayer sale entre las 06:47 y las
07:40Z y la comprobacion corre a las 06:20Z: con ayer dentro, SOL media de 0,9 a 1,6 % segun la noche, a los dos lados del techo; y la
excepcion de 10 %, de cuando nadie rellenaba esos huecos, ponia el control en rojo por sobrar en cuanto la semana salia entera."""

from __future__ import annotations

import asyncio

import pytest
from banco_checks import arnes, corre, esquema

TABLAS = ("long_short_ratio", "funding_rate", "open_interest", "oi_bybit", "predicted_funding_rate", "ohlcv", "spot_trades_agg", "futures_trades_agg",
          "liquidations")


@pytest.mark.parametrize("faltan, dias_atras, sobre_techo", [
    (0, 1, False),    # la semana entera: ni rojo ni «esa excepcion sobra»
    (32, 1, False),   # ayer sin sus 32 de SOL (lo mas que ha faltado): su fichero aun no ha salido
    (32, 2, True),    # lo mismo anteayer: su fichero ya salio y nadie los relleno
    (17, 7, False),   # 0,98 % en el primer dia de la ventana
    (18, 7, True),    # 1,04 %
    (288, 8, False),  # fuera de la ventana
])
async def test_los_largos_y_cortos_se_juzgan_cuando_el_dia_ya_tiene_su_fichero(tmp_path, faltan, dias_atras, sobre_techo):
    async with esquema(*TABLAS) as (con, dsn):
        for moneda in ("BTC", "ETH", "SOL"):
            await con.execute("INSERT INTO long_short_ratio(ts,symbol,interval,long_pct,short_pct,ratio) SELECT t,$1,'5min',50,50,1 FROM "
                              "generate_series(date_trunc('day', now(), 'UTC') - interval '29 days', now(), interval '5 min') t", f"{moneda}USDT_PERP.A")
        await con.execute("DELETE FROM long_short_ratio WHERE symbol='SOLUSDT_PERP.A' AND ts >= date_trunc('day', now(), 'UTC') - make_interval(days => $1)"
                          " AND ts < date_trunc('day', now(), 'UTC') - make_interval(days => $1) + make_interval(mins => 5 * $2)", dias_atras, faltan)
        arnes(tmp_path)
        _, sale = await asyncio.to_thread(corre, tmp_path, "K37-tasa-de-perdida.sh", dsn=dsn)
    assert ("long_short_ratio/SOLUSDT_PERP.A" in sale) == sobre_techo, sale[:700]
    assert "ya no hacen falta" not in sale, sale[:700]
    assert "long_short_ratio no mira aun 1 dia(s)" in sale, sale[:700]

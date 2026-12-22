"""MED-6 item 6 · K68 busca primero lo que falta y mira data_gap solo para eso. Contra Postgres, con su SQL tal cual.

La falta que escaparia: que el conjunto de lo que falta saliera vacio por un error seria un VERDE sin sujeto. Se planta
la resta rota, un hueco sin fila (ROJO), los bordes de una fila que lo cubre a medias y una serie de 388.800 buckets, que
antes cancelaba a los 60 s."""

from __future__ import annotations

import re

import pytest
from banco_checks import SQL_DE_VERDAD, arnes, corre, ejecutable, esquema

K68 = "K68-perdida-muda.sh"
SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
# La serie se planta respecto al now() de la base, parado al sembrarla: borrar y declarar cuentan desde la misma hora.
INSERTA = ("INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, expected_cadence, "
           "evidence_type, detection_reason, detection_source)")
MIN = "date_trunc('hour', now()) - interval '{} min'"


async def _serie(con, reloj, dias: float = 1) -> None:
    await reloj.en(con)
    for intervalo, paso in (("1min", 1), ("5min", 5)):
        await con.execute(
            "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
            f"SELECT g, s, '{intervalo}', 1, 1, 1, 1, 1, 1, 1, 1 FROM unnest($1::text[]) s, "
            f"generate_series(date_trunc('hour', now()) - $2 * interval '1 day', now(), interval '{paso} min') g",
            list(SIMBOLOS), dias)


async def _borra(con, desde_min: int, minutos: int, symbol: str = SIMBOLOS[0], intervalo: str = "1min") -> None:
    a = MIN.format(desde_min)
    await con.execute(f"DELETE FROM ohlcv WHERE symbol=$1 AND interval=$2 AND ts >= {a} AND ts < {a} + $3 * interval '1 min'",
                      symbol, intervalo, minutos)


async def _hueco(con, desde_min: int, minutos: float, feed: str = "ohlcv_1min", symbol: str = SIMBOLOS[0]) -> None:
    a = MIN.format(desde_min)
    await con.execute(
        f"{INSERTA} VALUES ($1, 'cadence', 'coinalyze', 'futures', $2, split_part($1, '_', 2), {a}, "
        f"{a} + $3 * interval '1 min', split_part($1, '_', 2)::interval, 'missing_interval', 'prueba', 'prueba')",
        feed, symbol, minutos)


async def test_una_serie_entera_es_verde_y_lo_dice(tmp_path, reloj):
    arnes(tmp_path)
    async with esquema("ohlcv", "data_gap") as (con, dsn):
        await _serie(con, reloj)
        rc, sale = corre(tmp_path, K68, dsn=dsn)
    assert rc == 0 and "SIN NI UNA discontinuidad" in sale, sale


async def test_un_hueco_con_su_fila_es_verde_y_uno_sin_fila_es_rojo(tmp_path, reloj):
    arnes(tmp_path)
    async with esquema("ohlcv", "data_gap") as (con, dsn):
        await _serie(con, reloj)
        await _borra(con, 300, 7)
        await _hueco(con, 300, 7)
        rc, sale = corre(tmp_path, K68, dsn=dsn)
        assert rc == 0 and "7 discontinuidades" in sale and "0 mudas" in sale, sale
        await _borra(con, 200, 2, SIMBOLOS[2])  # EL ROJO PLANTADO: perdida muda, en otro simbolo
        rc, sale = corre(tmp_path, K68, dsn=dsn)
    assert rc == 1 and "2 buckets MUDOS" in sale and "2 de ohlcv 1min y 0 de ohlcv 5min" in sale, sale


@pytest.mark.parametrize(("desde", "minutos", "mudos"), [(300, 7, 0), (300, 6, 1), (299, 6, 1), (300, 6.5, 0), (299.5, 7, 1)])
async def test_los_bordes_de_la_fila_que_cubre(tmp_path, reloj, desde, minutos, mudos):
    """[start, end): el bucket de start esta cubierto; el de end, no. Un minuto de menos por cada lado deja uno mudo."""
    arnes(tmp_path)
    async with esquema("ohlcv", "data_gap") as (con, dsn):
        await _serie(con, reloj)
        await _borra(con, 300, 7)
        await _hueco(con, desde, minutos)
        rc, sale = corre(tmp_path, K68, dsn=dsn)
    assert rc == (1 if mudos else 0), sale
    if mudos:
        assert f"{mudos} buckets MUDOS" in sale, sale


async def test_filas_repetidas_solapadas_y_de_otro_feed(tmp_path, reloj):
    """La misma fila dos veces y otra encima no cubren de mas; la de otro feed o de otro simbolo no cubre nada."""
    arnes(tmp_path)
    async with esquema("ohlcv", "data_gap") as (con, dsn):
        await _serie(con, reloj)
        await _borra(con, 300, 7)
        await _hueco(con, 298, 5)
        await _hueco(con, 300, 4)
        rc, sale = corre(tmp_path, K68, dsn=dsn)
        assert rc == 0 and "7 discontinuidades" in sale, sale
        await _borra(con, 200, 1)
        await _hueco(con, 200, 1, symbol=SIMBOLOS[1])
        await _hueco(con, 200, 5, feed="ohlcv_5min")
        rc, sale = corre(tmp_path, K68, dsn=dsn)
    assert rc == 1 and "1 buckets MUDOS" in sale, sale


async def test_lo_que_se_reconstruye_en_local_se_cuenta_aparte(tmp_path, reloj):
    arnes(tmp_path)
    async with esquema("ohlcv", "data_gap") as (con, dsn):
        await _serie(con, reloj)
        await _borra(con, 300, 5, intervalo="5min")
        await _borra(con, 240, 5, intervalo="5min")
        await _borra(con, 240, 1)
        rc, sale = corre(tmp_path, K68, dsn=dsn)
    assert rc == 1 and "3 buckets MUDOS" in sale and "1 de ohlcv 1min y 2 de ohlcv 5min" in sale, sale
    assert "de los de 5min, 1 se reconstruyen en local" in sale and "y 1 necesitan al proveedor" in sale, sale


async def test_una_resta_rota_es_no_medido_y_nunca_verde(tmp_path, reloj):
    """La falta que escaparia. Un canal que devuelve «0 ausentes» con minutos de menos no aprueba: no suman."""
    h = arnes(tmp_path)
    async with esquema("ohlcv", "data_gap") as (con, dsn):
        await _serie(con, reloj)
        await _borra(con, 300, 7)
        roto = SQL_DE_VERDAD.replace('-c "$1"', '-c "$(printf \'%s\' "$1" | sed \'s/SELECT symbol, ts FROM todos '
                                     'EXCEPT SELECT symbol, ts FROM pres/SELECT symbol, ts FROM todos WHERE false/\')"')
        ejecutable(h / "bin/prodsql", roto)
        rc, sale = corre(tmp_path, K68, dsn=dsn)
    assert rc == 2 and "que no suman los" in sale, sale


async def test_filas_que_solapan_y_no_cubren_nada_es_no_medido(tmp_path, reloj):
    """El control positivo de siempre: una fila de 30 s entre dos minutos solapa la ventana y no cubre ningun bucket."""
    arnes(tmp_path)
    async with esquema("ohlcv", "data_gap") as (con, dsn):
        await _serie(con, reloj)
        await _hueco(con, 299.75, 0.5)
        rc, sale = corre(tmp_path, K68, dsn=dsn)
    assert rc == 2 and "0 buckets salen cubiertos" in sale, sale


async def test_noventa_dias_de_serie_no_llegan_al_tope_de_140(tmp_path, reloj):
    """El tamano que cancelaba cada noche: ~388.800 buckets de 1 min. El doble corta a los 60 s, como 140."""
    arnes(tmp_path)
    async with esquema("ohlcv", "data_gap") as (con, dsn):
        await _serie(con, reloj, 90)
        await con.execute("ANALYZE ohlcv")
        for k in range(120):
            await _borra(con, 1000 + 60 * k, 13)
            await _hueco(con, 1000 + 60 * k, 13)
        rc, sale = corre(tmp_path, K68, dsn=dsn)
    assert rc == 0, sale
    juzgados = int(re.search(r"en (\d+) buckets juzgados", sale)[1])
    assert "1560 discontinuidades" in sale and juzgados > 460_000, sale

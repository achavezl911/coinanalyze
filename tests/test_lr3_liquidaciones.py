"""LR3 · /api/liquidations sale de `liquidations`, el historico de 5 min del proveedor, y se callaba con los huecos del canal
   en directo. Ahora se calla solo por lo que falta en su tabla: un punto de 5 min sin fila que ningun barrido certifica.

Contra Postgres y con el esquema del repo. El reloj de la ruta se planta.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
import test_l34_series as l34

from app.rutas import series

T, MIN, HORA, PERP = l34.T, l34.MIN, l34.HORA, l34.PERP
PUNTO, SEG, US = 5 * MIN, timedelta(seconds=1), timedelta(microseconds=1)
esquema = l34.esquema


@pytest.fixture
def reloj(monkeypatch):
    """La hora con la que se juzga la respuesta entera: lo pedido y lo que ya tendria que haber llegado."""
    original = series.declared_series_response

    def pon(ahora):
        async def con_hora(*args, **kwargs):
            return await original(*args, **kwargs, ahora=ahora)
        monkeypatch.setattr(series, "declared_series_response", con_hora)
    return pon


@pytest.fixture
async def conn(esquema):
    """La conexion de L34 dentro de una transaccion: un now() para toda la prueba y nada queda guardado."""
    c = await l34.asyncpg.connect(l34._dsn())
    await c.execute(f'SET search_path TO "{esquema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    tr = c.transaction()
    await tr.start()
    for tabla in (*l34.TABLAS, "daily_session_agg"):
        await c.execute(f"DELETE FROM {tabla}")
    try:
        yield c
    finally:
        await tr.rollback()
        await c.close()


async def hueco_en_directo(conn, inicio, fin, exchange="binance", *, estado="unresolved", fuente="scalp_collector.reconnect",
                           symbol=PERP) -> None:
    await conn.execute(
        """INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
             detection_reason,detection_source,status,resolved_at,recovered_at)
           VALUES('liquidations','event_stream',$1,'perpetual',$2,'event',$3,$4,'source_failure','plantado',$5,$6::text,
             CASE WHEN $6::text<>'unresolved' THEN now() END, CASE WHEN $6::text='recovered' THEN now() END)""",
        exchange, symbol, inicio, fin, fuente, estado)


# ---- 1 · /api/liquidations ------------------------------------------------------------------------------------------
async def puntos(conn, *cuales, usd=1000.0) -> None:
    """Filas de 5 min: el punto k empieza en T + k x 5 min."""
    await conn.executemany(
        "INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',$3,7)"
        " ON CONFLICT (symbol,interval,ts) DO UPDATE SET long_liq=EXCLUDED.long_liq", [(T + k * PUNTO, PERP, usd) for k in cuales])


async def sesion_certificada(conn, dia: date, desde: datetime, hasta: datetime, version=1) -> None:
    await conn.execute(
        """INSERT INTO daily_session_agg(session_date,symbol,long_liq_usd,short_liq_usd,liquidation_coverage_version,
             liquidation_observed_at,liquidation_source_start_at,liquidation_source_cutoff_at) VALUES($1,$2,1,1,$3,$5,$4,$5)""",
        dia, PERP, version, desde, hasta)


async def pide(conn, interval="1hour", limit=10) -> dict:
    return await series.liquidation_series(l34.peticion(conn), l34.ACTIVO, interval, limit)


def cifras(r) -> dict:
    return {(f["bucket"] - T) / HORA: (f["long_liq"], f["short_liq"]) for f in r["rows"]}


async def test_un_hueco_del_canal_en_directo_no_calla_la_serie_del_historico(conn, reloj) -> None:
    """Medido en 140: 28 velas de 5 min, 8 de 1 h y 17 de 4 h de BTC en null con su cifra guardada."""
    reloj(T + 10 * HORA)
    await puntos(conn, *range(0, 120, 3))  # rala, como la del proveedor
    await l34.barrido(conn, T, T + 10 * HORA)
    antes = await pide(conn)
    assert set(cifras(antes).values()) == {(4000.0, 28.0)}
    for venue in ("binance", "bybit"):
        await hueco_en_directo(conn, T + 2 * HORA, T + 5 * HORA, venue)
        await hueco_en_directo(conn, T + 7 * HORA, T + 7 * HORA + US, venue, estado="unrecoverable")
    assert await pide(conn) == antes
    g = antes["data_gaps"]
    assert (g["feed"], g["exchanges"], g["status"], g["declared"]) == ("liquidations_history", ["binance"], "clean", [])
    assert set(antes["rows"][0]) == {"bucket", "long_liq", "short_liq"}, "las horas de los puntos no se sirven"


@pytest.mark.parametrize("desde,hasta,estado,callada", [
    (0, 3 * HORA, "ok", False),  # el barrido cubre todo
    (HORA + 15 * MIN, 3 * HORA, "ok", False),  # empieza justo en el punto que falta
    (HORA + 15 * MIN + SEG, 3 * HORA, "ok", True),  # un segundo despues
    (0, HORA + 20 * MIN, "ok", False),  # acaba justo con el
    (0, HORA + 20 * MIN - SEG, "ok", True),  # un segundo antes
    (0, 3 * HORA, "degraded", True),  # un barrido que no acabo bien no certifica
])
async def test_un_punto_sin_fila_es_cero_solo_si_lo_cubre_un_barrido(conn, reloj, desde, hasta, estado, callada) -> None:
    reloj(T + 3 * HORA)
    await puntos(conn, *(k for k in range(36) if k != 15))  # falta el de 13:15 a 13:20
    await l34.barrido(conn, T + (desde or timedelta(0)), T + hasta, estado)
    r = await pide(conn, limit=10)
    assert cifras(r)[1] == ((None, None) if callada else (11000.0, 77.0))
    assert cifras(r)[0] == cifras(r)[2] == (12000.0, 84.0), "las horas enteras no dependen del barrido"
    v = r["coverage"]["served_window"]
    assert (v["expected_buckets"], v["observed_buckets"], v["complete"]) == (3, 3 - callada, not callada and v["complete"])
    assert r["data_gaps"]["undeclared_buckets"] == int(callada)
    if callada:
        assert r["data_gaps"]["status"] == "undeclared"


async def test_sin_ningun_barrido_ni_una_cifra_a_medias(conn, reloj) -> None:
    reloj(T + 3 * HORA)
    await puntos(conn, 0, 15, 30)
    r = await pide(conn)
    assert set(cifras(r).values()) == {(None, None)} and len(r["rows"]) == 3
    assert r["data_gaps"]["status"] == "no_data" and r["coverage"]["served_window"] is None
    assert r["data_gaps"]["requested_window"]["undeclared_buckets"] == 10


async def test_el_barrido_que_llega_tarde_calla_la_vela_y_luego_la_devuelve(conn, reloj) -> None:
    """La vela en curso con el barrido al dia sirve lo que lleva; si el barrido se para, deja de saberse."""
    await puntos(conn, *range(0, 28, 2))  # hasta las 14:10; el barrido acaba a las 14:20
    await l34.barrido(conn, T, T + 2 * HORA + 20 * MIN)
    reloj(T + 2 * HORA + 30 * MIN)  # el punto 14:20-14:25 cerro hace 300 s justos: aun no toca
    assert cifras(await pide(conn))[2] == (2000.0, 14.0)
    reloj(T + 2 * HORA + 30 * MIN + US)
    r = await pide(conn)
    assert cifras(r)[2] == (None, None) and cifras(r)[1] == (6000.0, 42.0)
    assert r["coverage"]["served_window"]["window_end"] == (T + 3 * HORA).isoformat()
    assert r["data_gaps"]["as_of"] == (T + 2 * HORA + 20 * MIN).isoformat()
    assert await pide(conn) == r, "la misma pregunta, la misma respuesta"
    await l34.barrido(conn, T, T + 2 * HORA + 30 * MIN)
    assert cifras(await pide(conn))[2] == (2000.0, 14.0)


async def test_el_barrido_que_cerro_una_sesion_vale_cuando_el_latido_ya_no_llega(conn, reloj) -> None:
    reloj(T + 100 * 24 * HORA)
    await puntos(conn, *range(0, 120, 3))
    assert set(cifras(await pide(conn)).values()) == {(None, None)}
    await sesion_certificada(conn, T.date(), T - HORA, T + 4 * HORA)
    r = await pide(conn)
    assert [h for h, (x, _) in cifras(r).items() if x is not None] == [0, 1, 2, 3]
    # dos barridos que se tocan son uno: la vela de 4 h a caballo de los dos se sirve
    await sesion_certificada(conn, T.date() + timedelta(days=1), T + 4 * HORA, T + 10 * HORA)
    assert cifras(await pide(conn, "4hour")) == {0: (16000.0, 112.0), 4: (16000.0, 112.0), 8: (None, None)}
    # y si entre los dos queda un segundo sin cubrir, la hora que lo contiene no
    await conn.execute("UPDATE daily_session_agg SET liquidation_source_start_at=$1 WHERE session_date=$2",
                       T + 4 * HORA + 5 * MIN + SEG, T.date() + timedelta(days=1))
    assert [h for h, (x, _) in cifras(await pide(conn)).items() if x is None] == [4]


async def test_un_barrido_viejo_no_prueba_nada_de_lo_que_la_retencion_pudo_borrar(conn, reloj) -> None:
    reloj(T + 100 * 24 * HORA)
    await puntos(conn, *range(6, 36))  # la tabla empieza a las 12:30
    await sesion_certificada(conn, T.date(), T - 24 * HORA, T + 3 * HORA)
    assert cifras(await pide(conn)) == {0: (None, None), 1: (12000.0, 84.0), 2: (12000.0, 84.0)}


async def test_a_5_min_el_cubo_sin_fila_se_cuenta_y_no_se_inventa(conn, reloj) -> None:
    reloj(T + 50 * MIN)
    await puntos(conn, *(k for k in range(10) if k not in (3, 8)))
    await l34.barrido(conn, T + 20 * MIN, T + 50 * MIN)  # certifica el 8 y no el 3
    r = await pide(conn, "5min")
    assert len(r["rows"]) == 8 and all(f["long_liq"] == 1000.0 for f in r["rows"])
    v, g = r["coverage"]["served_window"], r["data_gaps"]
    assert (v["expected_buckets"], v["observed_buckets"], g["status"], g["undeclared_buckets"]) == (10, 9, "undeclared", 1)

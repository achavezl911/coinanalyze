"""CAP-4 · el minuto cerrado que un colector dejo corto se rehace con lo que oyo orderflow (app/minuto_entero.py), con Postgres de
verdad y las tareas de verdad de los dos colectores."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest
from base_l61 import base_propia  # noqa: F401
from test_db import _test_settings

from app import minuto_entero as me
from app import scalp_collector as sc
from app import ws_collector as ws
from app.db import ServiceOwnershipLost, acquire_service_lock
from app.escucha import Escucha

M = datetime(2026, 12, 23, 14, 24, tzinfo=UTC)
A_TIEMPO = M + timedelta(seconds=190)
FUT, SPOT = "BTCUSDT_PERP.A", "BTC"
TABLAS = "futures_trades_agg, futures_trades_realtime, spot_trades_agg, orderflow_celda, orderflow_cinta, orderflow_cobertura"
# (compra, usd) de cada operacion que oyo orderflow: 4 de compra y 3 de venta
OPS = ((True, 1_000_000.0), (True, 999_999.5), (True, 10_000.0), (True, 9_999.75), (False, 1_500_000.0), (False, 300.25), (False, 20_000.0))
COMPRA, VENTA = 2_019_999.25, 1_520_300.25


@pytest.fixture
async def pool(base_propia, monkeypatch):  # noqa: F811
    p = await asyncpg.create_pool(base_propia, min_size=1, max_size=4, server_settings={"timezone": "UTC"})
    await p.execute(f"TRUNCATE {TABLAS}")
    # M es una fecha fija: el esquema solo parte de ayer en adelante, y sin esto la prueba caducaba a los dos dias
    for t in ("orderflow_celda", "orderflow_cinta", "futures_trades_realtime", "spot_trades_realtime"):
        await p.execute(f"CREATE TABLE IF NOT EXISTS {t}_cap4 PARTITION OF {t} DEFAULT")
    monkeypatch.setattr(sc, "TRADE_STORE", type(sc.TRADE_STORE)())
    monkeypatch.setattr(ws, "STORE", type(ws.STORE)())
    monkeypatch.setattr(sc, "ESCUCHA", {v: Escucha(v) for v in ("binance", "bybit")})
    monkeypatch.setattr(sc, "ACTIVE_SYMBOLS", (FUT,))
    yield p
    await p.close()


def fut() -> me.Rehace:
    return sc.minutos_enteros()


def spot() -> me.Rehace:
    return ws.minutos_enteros((FUT,))


async def oye(p, venue: str, ops=OPS, *, t=M, segundos=60, definitivo=True, dice: int | None = None, cinta: int | None = None,
              sigue: tuple[int, bool] | None = (60, True)) -> None:
    """Lo que orderflow deja de ese minuto. `dice`: las operaciones de la cobertura si no son esas; `cinta`: cuantas guarda; `sigue`:
    los segundos del minuto de despues, y si es definitivo. A ETH se la oye por la misma conexion."""
    await p.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES($1,$2,'ETH',60,1,true) ON CONFLICT DO NOTHING",
                    t, venue)
    if sigue is not None:
        await p.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES($1,$2,'BTC',$3,1,$4) "
                        "ON CONFLICT DO NOTHING", t + timedelta(minutes=1), venue, *sigue)
    await p.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES($1,$2,'BTC',$3,$4,$5) "
                    "ON CONFLICT(symbol,ts,venue) DO UPDATE SET segundos=EXCLUDED.segundos, definitivo=EXCLUDED.definitivo",
                    t, venue, segundos, len(ops) if dice is None else dice, definitivo)
    for i, (compra, usd) in enumerate(ops):
        await p.execute("INSERT INTO orderflow_celda VALUES($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9)", t, venue, 81_000 + i,
                        1 if compra else 0, 0 if compra else 1, usd if compra else 0, 0 if compra else usd, int(compra), int(not compra))
    for i, (compra, usd) in enumerate(ops[:cinta]):
        await p.execute("INSERT INTO orderflow_cinta VALUES($1,$2,'BTC',81000,1,$3,$4,$5)",
                        t + timedelta(seconds=59.999 if i else 0), venue, usd, compra, str(i))


async def fila(p, exchange: str, cubre, compra=1_000.0, venta=2_000.0, n=5, *, tabla="futures_trades_agg", symbol=FUT, t=M) -> None:
    grandes = ("large_buy_usd,large_sell_usd", "$9,0") if tabla[0] == "f" else (
        "inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd", "$9,0,0,0,0,0")
    await p.execute(f"INSERT INTO {tabla}(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,trade_count,covered_seconds,"
                    f"{grandes[0]}) VALUES($1,$2,$3,$4,'1min',$5,$6,$7,$8,{grandes[1]})",
                    t, symbol, exchange, 2 if exchange == "combined" else 1, compra, venta, n, cubre, 100.0)


async def lee(p, tabla="futures_trades_agg", t=M) -> dict:
    return {r["exchange"]: dict(r) for r in await p.fetch(f"SELECT * FROM {tabla} WHERE ts = $1", t)}


def dice(f: dict) -> tuple:
    return f["covered_seconds"], f["buy_vol_usd"], f["sell_vol_usd"], f["trade_count"]


# ----------------------------------------------------------------------------------------- lo que cambia
async def test_futuros_el_corto_se_rehace_y_la_combinada_se_vuelve_a_sumar(pool, caplog):
    caplog.set_level(logging.INFO, logger="app.minuto_entero")
    await fila(pool, "binance", 48, n=5)
    await fila(pool, "bybit", 60, 10.0, 30.0, 2)
    await fila(pool, "combined", 48, 1_010.0, 2_030.0, 7)
    await oye(pool, "binance_usdm")
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    r = await lee(pool)
    # CAP-5: Binance cuenta lo mismo en los dos sitios. La cuenta y las grandes son las de orderflow, como en Bybit
    assert dice(r["binance"]) == (60, COMPRA, VENTA, 7)
    assert (r["binance"]["large_buy_usd"], r["binance"]["large_sell_usd"]) == (1_000_000.0, 1_500_000.0)
    assert dice(r["bybit"]) == (60, 10.0, 30.0, 2)
    assert dice(r["combined"]) == (60, COMPRA + 10, VENTA + 30, 9) and r["combined"]["venue_count"] == 2
    lineas = [x.getMessage() for x in caplog.records]
    assert lineas == ["minuto_rehecho tabla=futures_trades_agg binance BTCUSDT_PERP.A 12-23T14:24Z: 48 s, compra y venta 1000/2000 USD; "
                      "orderflow, entero, 2019999/1520300"]
    assert await fut().pasada(pool, None, A_TIEMPO + timedelta(minutes=5)) == 0 and await lee(pool) == r


async def test_futuros_de_bybit_misma_cuenta_y_las_grandes_de_la_cinta_con_su_borde(pool):
    await fila(pool, "bybit", 0)
    await oye(pool, "bybit_linear")
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    r = (await lee(pool))["bybit"]
    assert dice(r) == (60, COMPRA, VENTA, 7)
    assert (r["large_buy_usd"], r["large_sell_usd"]) == (1_000_000.0, 1_500_000.0)  # el umbral justo entra; medio dolar menos, no


async def test_futuros_de_bybit_sin_la_cinta_entera_deja_las_grandes_que_oyo(pool):
    await fila(pool, "bybit", 30)
    await oye(pool, "bybit_linear", cinta=6)
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    r = (await lee(pool))["bybit"]
    assert dice(r) == (60, COMPRA, VENTA, 7) and (r["large_buy_usd"], r["large_sell_usd"]) == (100.0, 0.0)


@pytest.mark.parametrize("exchange", ["binance", "bybit"])
async def test_contado_los_tres_tramos_salen_de_la_cinta_y_suman_el_volumen(pool, exchange):
    await fila(pool, exchange, 59, tabla="spot_trades_agg", symbol=SPOT)
    ops = ((True, 250_000.0), (True, 249_999.75), (True, 10_000.0), (False, 9_999.5), (False, 400_000.0), (False, 20_000.0))
    grande = ws.WHALE_TRADE_THRESHOLD["BTC"]
    await oye(pool, f"{exchange}_spot", ops)
    assert await spot().pasada(pool, None, A_TIEMPO) == 1
    r = (await lee(pool, "spot_trades_agg"))[exchange]
    esperado = [sum(u for c, u in ops if c is lado and dentro(u)) for dentro in (
        lambda u: u >= grande, lambda u: 10_000 <= u < grande, lambda u: u < 10_000) for lado in (True, False)]
    assert [r[c] for c in ("inst_buy_usd", "inst_sell_usd", "mid_buy_usd", "mid_sell_usd", "retail_buy_usd", "retail_sell_usd")] == esperado
    assert dice(r) == (60, 509_999.75, 429_999.5, 6) and esperado[2] and esperado[5]


async def test_contado_sin_la_cinta_entera_no_se_toca(pool, caplog):
    await fila(pool, "binance", 40, tabla="spot_trades_agg", symbol=SPOT)
    await oye(pool, "binance_spot", cinta=6)
    antes, tarea = await lee(pool, "spot_trades_agg"), spot()
    assert [await tarea.pasada(pool, None, A_TIEMPO) for _ in range(3)] == [0, 0, 0] and await lee(pool, "spot_trades_agg") == antes
    assert [x.getMessage().split()[0] for x in caplog.records] == ["minuto_sin_rehacer"]  # una vez y no tres


async def test_el_minuto_que_no_esta_se_escribe_y_el_mercado_callado_cuenta_cero(pool):
    await oye(pool, "binance_usdm")
    await oye(pool, "bybit_linear", ())
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    r = await lee(pool)
    assert set(r) == {"binance", "combined"} and dice(r["binance"]) == dice(r["combined"]) == (60, COMPRA, VENTA, 7)


async def test_con_su_fila_entera_y_el_otro_callado_segun_orderflow_nace_la_combinada(pool):
    await fila(pool, "binance", 60)
    await oye(pool, "bybit_linear", ())
    assert await fut().pasada(pool, None, A_TIEMPO) == 0
    r = await lee(pool)
    assert set(r) == {"binance", "combined"} and dice(r["combined"]) == dice(r["binance"])


# ----------------------------------------------------------------------------------------- lo que no se toca
@pytest.mark.parametrize("k", [{"segundos": 59}, {"definitivo": False}, {"dice": 8}, {"dice": 6}, None])
async def test_si_orderflow_no_lo_prueba_no_se_toca_nada(pool, k):
    await fila(pool, "binance", 48)
    await fila(pool, "binance", 48, tabla="spot_trades_agg", symbol=SPOT)
    if k is not None:
        await oye(pool, "binance_usdm", **k)
        await oye(pool, "binance_spot", **k)
    antes = await lee(pool), await lee(pool, "spot_trades_agg")
    assert (await fut().pasada(pool, None, A_TIEMPO), await spot().pasada(pool, None, A_TIEMPO)) == (0, 0)
    assert (await lee(pool), await lee(pool, "spot_trades_agg")) == antes


@pytest.mark.parametrize("sigue", [(59, True), (0, True), (60, False), None])
async def test_si_orderflow_corto_en_el_minuto_de_despues_no_se_cree_su_60(pool, sigue):
    """Produccion, 2026-12-21 a las 17:11Z: orderflow decia 60 s y tenia el 55 % del volumen; el de las 17:12 decia 58."""
    for t, s, v in (("futures_trades_agg", FUT, "binance_usdm"), ("spot_trades_agg", SPOT, "bybit_spot")):
        await fila(pool, v.split("_")[0], 28, tabla=t, symbol=s)
        await oye(pool, v, sigue=sigue)
    antes = await lee(pool), await lee(pool, "spot_trades_agg")
    assert (await fut().pasada(pool, None, A_TIEMPO), await spot().pasada(pool, None, A_TIEMPO)) == (0, 0)
    assert (await lee(pool), await lee(pool, "spot_trades_agg")) == antes
    if sigue is not None:  # cerrado entero, vale: el de antes no tiene que estarlo
        await pool.execute("UPDATE orderflow_cobertura SET segundos = 60, definitivo = true WHERE ts = $1", M + timedelta(minutes=1))
        assert (await fut().pasada(pool, None, A_TIEMPO), await spot().pasada(pool, None, A_TIEMPO)) == (1, 1)


@pytest.mark.parametrize("cubre", [60, None])
async def test_el_que_dice_60_y_el_que_no_dice_cuantos_no_se_tocan(pool, cubre):
    await fila(pool, "binance", cubre)
    await fila(pool, "bybit", cubre, tabla="spot_trades_agg", symbol=SPOT)
    for venue in ("binance_usdm", "bybit_spot"):
        await oye(pool, venue)
    antes = await lee(pool), await lee(pool, "spot_trades_agg")
    assert (await fut().pasada(pool, None, A_TIEMPO), await spot().pasada(pool, None, A_TIEMPO)) == (0, 0)
    assert (await lee(pool), await lee(pool, "spot_trades_agg")) == antes


async def test_la_escritura_misma_no_pisa_un_60_que_entro_mientras_se_miraba(pool):
    for exchange, cubre in (("binance", 60), ("bybit", None)):
        await fila(pool, exchange, cubre)
    antes = await lee(pool)
    async with pool.acquire() as conn:
        await sc._write_enteros(conn, [(M, FUT, e, COMPRA, VENTA, 0.0, 0.0, 7) for e in antes])
    assert await lee(pool) == antes


@pytest.mark.parametrize(("compra", "entra"), [(COMPRA * 1.0009, 1), (COMPRA * 1.0011, 0)])
@pytest.mark.parametrize("donde", ["minuto", "cinco"])
async def test_si_oimos_mas_que_orderflow_no_se_sabe_cual_falla(pool, compra, entra, donde):
    await fila(pool, "binance", 48, compra if donde == "minuto" else 1.0, 5.0)
    if donde == "cinco":
        await pool.execute("INSERT INTO futures_trades_realtime(ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,large_buy_usd,"
                           "large_sell_usd,trade_count,last_px,last_event_ms) VALUES($1,$2,'binance',1,$3,0,0,0,1,1,1)", M, FUT, compra)
    await oye(pool, "binance_usdm")
    assert await fut().pasada(pool, None, A_TIEMPO) == entra


@pytest.mark.parametrize(("a_los", "entra"), [(189.9, 0), (190, 1), (190 + 3600, 1), (190 + 3660, 0)])
async def test_ni_antes_de_que_nadie_lo_toque_ni_pasada_la_hora(pool, a_los, entra):
    await fila(pool, "binance", 48)
    await oye(pool, "binance_usdm")
    assert await fut().pasada(pool, None, M + timedelta(seconds=a_los)) == entra


async def test_en_una_hora_normal_esta_antes_de_tres_minutos_del_cierre():
    assert me.FIRME_S + me.CADA_S + 5 - 60 <= 180 and me.FIRME_S >= 60 + sc.LATE_TRADE_GRACE_SECONDS + 5 == 60 + ws.LATE_TRADE_GRACE_SECONDS + 5


@pytest.mark.parametrize("quien", ["binance", "bybit"])
async def test_lo_que_el_colector_aun_no_ha_escrito_espera(pool, quien):
    """Una base caida retiene los minutos en memoria: rehacer entonces y escribirlo despues serian dos escrituras de lo mismo."""
    await oye(pool, "binance_usdm")
    await oye(pool, "binance_spot")
    epoca = int(M.timestamp())
    sc.TRADE_STORE.minute[FUT, quien, epoca] = sc.TradeBucket()
    ws.STORE.minute[SPOT, quien, epoca] = ws.Bucket()
    assert (await fut().pasada(pool, None, A_TIEMPO), await spot().pasada(pool, None, A_TIEMPO)) == (0, 0)
    sc.TRADE_STORE.minute.clear()
    ws.STORE.minute.clear()
    assert (await fut().pasada(pool, None, A_TIEMPO), await spot().pasada(pool, None, A_TIEMPO)) == (1, 1)


# ----------------------------------------------------------------------------------------- tarde, repetido, a la vez
async def test_orderflow_llega_diez_minutos_tarde(pool):
    await fila(pool, "binance", 48)
    await oye(pool, "binance_usdm", segundos=48)
    assert await fut().pasada(pool, None, A_TIEMPO) == 0
    await pool.execute("UPDATE orderflow_cobertura SET segundos = 60")
    assert await fut().pasada(pool, None, A_TIEMPO + timedelta(minutes=10)) == 1
    assert dice((await lee(pool))["binance"])[:3] == (60, COMPRA, VENTA)


@pytest.mark.parametrize(("n", "cubre"), [(1, 0), (500, 59), (500, 0)])
async def test_ni_una_rezagada_ni_el_proceso_que_arranca_despues_lo_encogen(pool, n, cubre, monkeypatch):
    for t, s, v in (("futures_trades_agg", FUT, "binance_usdm"), ("spot_trades_agg", SPOT, "binance_spot")):
        await fila(pool, "binance", 48, tabla=t, symbol=s)
        await oye(pool, v)
    await fut().pasada(pool, None, A_TIEMPO)
    await spot().pasada(pool, None, A_TIEMPO)
    antes = await lee(pool), await lee(pool, "spot_trades_agg")
    monkeypatch.setattr(sc, "segundos_cubiertos", lambda *_a, **_k: cubre)
    b = sc.TradeBucket(buy_vol_usd=9e9, sell_vol_usd=9e9, trade_count=n)
    async with pool.acquire() as conn:
        await sc._write_trade_rows(conn, "futures_trades_agg", [((FUT, "binance", int(M.timestamp())), b)], realtime=False)
        await sc._write_combined_minute(conn, [((FUT, "binance", int(M.timestamp())), b)])
        await ws.spot_trades_agg.escribe_minuto(conn, [(M, SPOT, "binance", 1, "1min", *[9e9] * 4, *[0.0] * 4, n, cubre)], [(SPOT, M)])
    assert (await lee(pool), await lee(pool, "spot_trades_agg")) == antes


async def test_un_corte_a_mitad_no_deja_nada_a_medias_y_la_siguiente_lo_acaba(pool):
    await fila(pool, "binance", 48)
    await fila(pool, "bybit", 60)
    await fila(pool, "combined", 48)
    await oye(pool, "binance_usdm")
    antes, tarea = await lee(pool), fut()

    async def se_corta(*_a) -> None:
        raise ConnectionResetError
    combina, tarea.combina = tarea.combina, se_corta
    with pytest.raises(ConnectionResetError):
        await tarea.pasada(pool, None, A_TIEMPO)
    assert await lee(pool) == antes
    assert await fut().pasada(pool, None, A_TIEMPO + timedelta(minutes=2)) == 1  # otro proceso, sin memoria
    assert dice((await lee(pool))["combined"])[0] == 60 and combina is sc._combina_enteros


async def test_dos_a_la_vez_dejan_lo_mismo_que_una(pool):
    for t, s, v in (("futures_trades_agg", FUT, "usdm"), ("spot_trades_agg", SPOT, "spot")):
        await fila(pool, "binance", 48, tabla=t, symbol=s)
        await fila(pool, "bybit", 60, tabla=t, symbol=s)
        await oye(pool, f"binance_{v}")
    await asyncio.gather(*(x().pasada(pool, None, A_TIEMPO) for x in (fut, spot, fut, spot)))
    f, s = await lee(pool), await lee(pool, "spot_trades_agg")
    assert dice(f["binance"]) == (60, COMPRA, VENTA, 7) and dice(f["combined"]) == (60, COMPRA + 1_000, VENTA + 2_000, 12)
    assert dice(s["binance"]) == (60, COMPRA, VENTA, 7) and dice(s["combined"]) == (60, COMPRA + 1_000, VENTA + 2_000, 12)


@pytest.mark.parametrize("otro", [50, 59])
async def test_con_el_otro_mercado_corto_la_combinada_espera_a_los_dos(pool, otro):
    await fila(pool, "binance", 48)
    await fila(pool, "bybit", otro, 10.0, 30.0, 2)
    await fila(pool, "combined", 48, 1_010.0, 2_030.0, 7)
    await oye(pool, "binance_usdm")
    antes = (await lee(pool))["combined"]
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    assert (await lee(pool))["combined"] == antes  # sigue diciendo 48
    await oye(pool, "bybit_linear")
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    assert dice((await lee(pool))["combined"]) == (60, 2 * COMPRA, 2 * VENTA, 14)


# ----------------------------------------------------------------------------------------- la cuenta y CAP-3
@pytest.mark.parametrize("exchange", ["binance", "bybit"])
@pytest.mark.parametrize(("oidas", "falta", "n"), [
    (0, True, 7), (5, True, 7), (6, True, 7), (7, False, 7),  # lo de siempre: las de orderflow, exactas
    (20, True, 21), (20, False, 20)])  # solo en Binance y en lo escrito antes de CAP-5: ejecuciones sueltas
async def test_la_cuenta_de_un_minuto_de_futuros(pool, exchange, oidas, falta, n):
    await fila(pool, exchange, 48, *((1_000.0, 2_000.0) if falta else (COMPRA, VENTA)), n=oidas)
    await oye(pool, me.FUTUROS.venues[exchange])
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    assert (await lee(pool))[exchange]["trade_count"] == n


async def test_con_la_regla_de_cap3_el_minuto_rehecho_usa_el_total_y_no_las_filas_de_5_s(pool):
    """app/flujo_ventana.py (CAP-3) usa las filas de 5 s de un minuto si hay 12 y entre todas suman las operaciones del total. Aqui estan las
    12, de antes de CAP-5: con mas ejecuciones que operaciones cuenta orderflow y con menos volumen. Con su cuenta las volveria a usar."""
    await fila(pool, "binance", 48, n=33_000)
    for i in range(12):
        await pool.execute("INSERT INTO futures_trades_realtime(ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,large_buy_usd,"
                           "large_sell_usd,trade_count,last_px,last_event_ms) VALUES($1,$2,'binance',1,100,50,30,20,3000,1,1)",
                           M + timedelta(seconds=5 * i), FUT)
    await oye(pool, "binance_usdm")
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    r = (await lee(pool))["binance"]
    assert r["trade_count"] == 36_001 > len(OPS) and (r["large_buy_usd"], r["large_sell_usd"]) == (1_000_000.0, 1_500_000.0)


# ----------------------------------------------------------------------------------------- la tarea
async def test_un_fallo_no_para_la_tarea_y_perder_el_cerrojo_si(monkeypatch, caplog):
    tarea, veces = fut(), []

    async def pasada(*_a) -> int:
        veces.append(1)
        raise OSError("base caida") if len(veces) < 3 else ServiceOwnershipLost("otro la tiene")
    monkeypatch.setattr(me, "CADA_S", 0.001)
    monkeypatch.setattr(tarea, "pasada", pasada)
    with pytest.raises(ServiceOwnershipLost):
        await asyncio.wait_for(tarea.siempre(None, None), 5)
    assert len(veces) == 3 and [r.getMessage() for r in caplog.records] == ["minuto_rehecho_failed tabla=futures_trades_agg"] * 2


async def test_el_colector_que_perdio_el_cerrojo_no_escribe_y_el_que_lo_tiene_si(pool, base_propia):  # noqa: F811
    """Con el relevo hecho, la tarea del proceso viejo no puede tocar la tabla que ya es de otro (fenced_transaction)."""
    ajustes, servicio = _test_settings(base_propia), "cap4-relevo"
    await fila(pool, "binance", 48)
    await oye(pool, "binance_usdm")
    antes, viejo, nuevo = await lee(pool), None, None
    try:
        viejo = await acquire_service_lock(ajustes, servicio)
        assert await pool.fetchval("SELECT pg_terminate_backend($1, 5000)", viejo.connection.get_server_pid())
        nuevo = await acquire_service_lock(ajustes, servicio)
        with pytest.raises(ServiceOwnershipLost):
            await fut().pasada(pool, viejo, A_TIEMPO)
        assert await lee(pool) == antes
        assert await fut().pasada(pool, nuevo, A_TIEMPO) == 1
    finally:
        for dueno in (viejo, nuevo):
            if dueno is not None and not dueno.connection.is_closed():
                await dueno.connection.close()


def test_los_dos_colectores_la_lanzan():
    assert "create_task(minutos_enteros().siempre(pool, service_lock))" in inspect.getsource(sc)
    assert "create_task(minutos_enteros(symbols).siempre(pool, service_lock)" in inspect.getsource(ws)


@pytest.mark.parametrize("modo", ["force_custom_plan", "force_generic_plan"])
@pytest.mark.parametrize("mercado", [me.FUTUROS, me.CONTADO], ids=["futuros", "contado"])
async def test_la_busqueda_no_lee_la_tabla_entera_con_ningun_plan(pool, mercado, modo):
    """Una semana de filas, como en produccion: cada pasada, cada 20 s, solo mira su hora."""
    activos = {FUT: "BTC"} if mercado is me.FUTUROS else {SPOT: "BTC"}
    tramos = "large_buy_usd,large_sell_usd" if mercado is me.FUTUROS else (
        "inst_buy_usd,inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd")
    await pool.execute(
        f"INSERT INTO {mercado.tabla}(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,trade_count,covered_seconds,"
        f"{tramos}) SELECT t, $1, e, CASE e WHEN 'combined' THEN 2 ELSE 1 END, '1min', 1, 1, 1, 60{', 0' * (1 + tramos.count(','))} FROM "
        "generate_series($2::timestamptz - interval '7 days', $2, interval '1 minute') t, unnest(ARRAY['binance','bybit','combined']) e", next(iter(activos)), M)
    await pool.execute(
        "INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) SELECT t, v, 'BTC', 60, 0, true "
        "FROM generate_series($1::timestamptz - interval '7 days', $1, interval '1 minute') t, unnest($2::text[]) v", M, list(mercado.venues.values()))
    await pool.execute(f"ANALYZE {mercado.tabla}, orderflow_cobertura")
    pedido = []

    class Apunta:
        async def fetch(self, *a):
            pedido.extend(a)
            return []
    await me.busca(Apunta(), mercado, activos, M - timedelta(hours=1), M)
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(f"SET LOCAL plan_cache_mode = {modo}")
        plan = "\n".join(r[0] for r in await conn.fetch("EXPLAIN " + pedido[0], *pedido[1:]))
    assert f"Seq Scan on {mercado.tabla}" not in plan and "Seq Scan on orderflow_cobertura" not in plan, plan


async def test_con_la_tabla_cerrada_se_rinde_a_los_2_s_y_no_escribe(pool):
    await fila(pool, "binance", 48)
    await oye(pool, "binance_usdm")
    async with pool.acquire() as otro:
        async with otro.transaction():
            await otro.execute("LOCK TABLE futures_trades_agg IN SHARE ROW EXCLUSIVE MODE")
            with pytest.raises(asyncpg.LockNotAvailableError):
                await asyncio.wait_for(fut().pasada(pool, None, A_TIEMPO), 4)
    with contextlib.suppress(asyncpg.PostgresError):
        assert await fut().pasada(pool, None, A_TIEMPO) == 1
    assert dice((await lee(pool))["binance"])[0] == 60

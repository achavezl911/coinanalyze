"""LR5 · el canal mudo de binance se sabe por un cubo de 5 min del proveedor, sin esperar a que cierre la hora.

Con la hora (app/liq_canal_mudo.py, C2) el 0 falso duraba hasta 2 h 10 min. El cubo da el mismo hueco, el mismo aviso y la
misma reconexion. Contra Postgres, cada prueba en su transaccion; el reloj es un argumento.
"""

from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from test_f2_pr1_liquidaciones import SIMBOLOS, _certifica, _hora_actual, _huecos, _Pool, _Ws
from test_lr3_liquidaciones import conn, esquema  # noqa: F401 -- un esquema por fichero y cada prueba en su transaccion

import app.liq_canal_mudo as mudo
import app.scalp_collector as scalp
from app import scalp_logic
from app.data_gaps import record_event_stream_loss

MIN, SEG, US = timedelta(minutes=1), timedelta(seconds=1), timedelta(microseconds=1)
CUBO = 5 * MIN
BTC, ETH, SOL = SIMBOLOS


def _c() -> object:
    """Un cubo de la hora anterior, lejos de sus bordes."""
    return _hora_actual() - timedelta(hours=1) + 20 * MIN


async def proveedor(conn, cubo, *usd: float) -> None:  # noqa: F811
    """La fila de 5 min de cada simbolo, como la deja la ingesta: repetida, se queda la ultima."""
    for s, x in zip(SIMBOLOS, usd, strict=False):
        await conn.execute(
            "INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',$3,$4)"
            " ON CONFLICT (symbol,interval,ts) DO UPDATE SET long_liq=EXCLUDED.long_liq, short_liq=EXCLUDED.short_liq",
            cubo, s, x * 0.75, x * 0.25)


async def evento(conn, ts, venue="binance", symbol=BTC) -> None:  # noqa: F811
    await conn.execute(
        "INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id)"
        " VALUES($1,$2,$3,'long',1000,100000,0.01,md5(random()::text))", ts, symbol, venue)


async def vuelta(conn, ahora, symbols=SIMBOLOS) -> set[str]:  # noqa: F811
    return await mudo.vuelta(conn, ahora=ahora, symbols=symbols)


async def tramos(conn) -> set[tuple]:  # noqa: F811
    return {(f["exchange"], f["symbol"], f["start_ts"], f["end_ts"], f["evidence_type"], f["detection_source"])
            for f in await _huecos(conn)}


def fila(cubo, *symbols) -> set[tuple]:
    return {("binance", s, cubo, cubo + CUBO, "source_failure", "liq_canal_mudo") for s in symbols or SIMBOLOS}


@pytest.fixture
async def base(conn):  # noqa: F811
    """El canal traia datos una hora antes; ningun barrido certifica nada."""
    await evento(conn, _c() - timedelta(hours=1))
    return conn


@pytest.mark.parametrize("usd,muda", [((24_999.0,), False), ((25_000.0,), True), ((25_001.0,), True),
                                      ((8_333.0, 8_333.0, 8_333.0), False), ((8_334.0, 8_333.0, 8_333.0), True)])
async def test_el_umbral_y_los_tres_simbolos_juntos(base, usd, muda) -> None:
    c = _c()
    await proveedor(base, c, *usd)
    assert await vuelta(base, c + 10 * MIN) == ({"binance"} if muda else set())
    assert await tramos(base) == (fila(c) if muda else set())
    if muda:
        motivo = (await _huecos(base))[0]["detection_reason"]
        assert f"{sum(usd):.0f} USD in the bucket (3 symbols" in motivo and ">= 25000 with 0 binance" in motivo


@pytest.mark.parametrize("ts,muda", [
    (-61 * SEG, True), (-60 * SEG - US, True), (-60 * SEG, False), (-59 * SEG, False),  # el minuto de antes
    (2 * MIN, False),
    (CUBO + 59 * SEG, False), (CUBO + 60 * SEG - US, False), (CUBO + 60 * SEG, True), (CUBO + 61 * SEG, True),  # el de despues
])
@pytest.mark.parametrize("symbol", [BTC, SOL])
async def test_un_evento_un_segundo_a_cada_lado_del_margen(base, ts, muda, symbol) -> None:
    c = _c()
    await proveedor(base, c, 90_000.0)
    await evento(base, c + ts, symbol=symbol)
    reconecta = await vuelta(base, c + 10 * MIN)
    assert await tramos(base) == (fila(c) if muda else set())
    assert reconecta == ({"binance"} if muda and ts < MIN else set()), "si despues ya llego algo, el canal no sigue mudo"


async def test_no_se_juzga_hasta_que_pasa_el_minuto_de_despues(base) -> None:
    c = _c()
    await proveedor(base, c, 90_000.0)
    assert await vuelta(base, c + 6 * MIN - US) == set() and await tramos(base) == set()
    assert await vuelta(base, c + 6 * MIN) == {"binance"}
    assert await tramos(base) == fila(c)


async def test_el_evento_de_bybit_no_prueba_nada_de_binance_ni_al_reves(base) -> None:
    c = _c()
    await proveedor(base, c, 90_000.0)
    await evento(base, c + MIN, "bybit")
    assert await vuelta(base, c + 10 * MIN) == {"binance"} and await tramos(base) == fila(c)
    d = c + 15 * MIN  # binance trae y bybit no: de bybit un cubo no dice nada, por mucho que sea
    await proveedor(base, d, 9_000_000.0)
    await evento(base, d + MIN)
    assert await vuelta(base, d + 10 * MIN) == set() and await tramos(base) == fila(c)


async def test_los_dos_canales_mudos_solo_declara_binance(base) -> None:
    c = _c()
    await proveedor(base, c, 90_000.0)
    assert await vuelta(base, c + 10 * MIN) == {"binance"}
    assert {t[0] for t in await tramos(base)} == {"binance"}


async def test_el_proveedor_que_llega_tarde_lo_declara_la_vuelta_que_lo_ve(base) -> None:
    c = _c()
    assert await vuelta(base, c + 10 * MIN) == set() and await tramos(base) == set()  # sin fila no se sabe nada
    await proveedor(base, c, 24_000.0)
    assert await vuelta(base, c + 20 * MIN) == set() and await tramos(base) == set()
    await proveedor(base, c, 24_000.0, 5_000.0)  # llega otro simbolo
    assert await vuelta(base, c + 30 * MIN) == {"binance"} and await tramos(base) == fila(c)


async def test_repetido_ni_otra_fila_ni_otra_reconexion(base) -> None:
    c = _c()
    await proveedor(base, c, 90_000.0)
    assert await vuelta(base, c + 10 * MIN) == {"binance"}
    antes = await _huecos(base)
    for k in (10, 20, 30):
        await proveedor(base, c, 90_000.0)
        assert await vuelta(base, c + k * MIN) == set()
    assert await _huecos(base) == antes and len(antes) == 3


async def test_fuera_de_orden_cada_cubo_su_fila(base) -> None:
    c = _c()
    for k in (3, 0, 2):  # los cubos 0, 2 y 3; el 1 no llega nunca
        await proveedor(base, c + k * CUBO, 90_000.0)
        await vuelta(base, c + 30 * MIN)
    assert await tramos(base) == fila(c) | fila(c + 2 * CUBO) | fila(c + 3 * CUBO)


@pytest.mark.parametrize("estado", ["degraded", "error"])
async def test_un_null_del_proveedor_en_un_simbolo_no_ciega_a_los_otros(base, estado) -> None:
    """El null no se guarda y deja el barrido sin certificar: lo que si llego ya pasa del umbral, y falta en vez de ser 0."""
    c = _c()
    await _certifica(base, c + 10 * MIN, status=estado)
    await proveedor(base, c, 12_000.0, 12_999.0)  # el de SOL vino null
    assert await vuelta(base, c + 10 * MIN) == set()
    await proveedor(base, c, 12_000.0, 13_000.0)
    assert await vuelta(base, c + 10 * MIN) == {"binance"} and await tramos(base) == fila(c)


async def test_binance_mudo_y_el_proveedor_parado_no_dice_nada(base) -> None:
    """Sin la otra fuente no hay prueba: esta regla calla, y no vuelve a hablar de lo de antes de pararse."""
    c = _c()
    await proveedor(base, c - 30 * MIN, 90_000.0)
    await evento(base, c - 27 * MIN)
    for k in range(6):
        assert await vuelta(base, c + k * 10 * MIN) == set()
    assert await tramos(base) == set()


@pytest.mark.parametrize("de,a,tapa", [(-CUBO, timedelta(0), False), (-CUBO, US, True), (CUBO - US, CUBO, True),
                                       (CUBO, 2 * CUBO, False)])
async def test_lo_ya_declarado_no_se_declara_otra_vez(base, de, a, tapa) -> None:
    c = _c()
    await proveedor(base, c, 90_000.0)
    await record_event_stream_loss(
        base, feed="liquidations", exchange="binance", market="perpetual", symbol=ETH, start=c + de, end=c + a,
        evidence_type="collector_outage", detection_reason="plantado", detection_source="scalp_collector.reconnect")
    assert await vuelta(base, c + 10 * MIN) == (set() if tapa else {"binance"})
    assert len(await _huecos(base)) == (1 if tapa else 4)


@pytest.mark.parametrize("estado,juzga", [("ok", True), ("degraded", False), ("error", False)])
async def test_con_el_venue_desconectado_lo_declara_su_reconexion(base, estado, juzga) -> None:
    c = _c()
    await proveedor(base, c, 90_000.0)
    await base.execute("INSERT INTO market_feed_health(feed,exchange,status) VALUES('liquidations','binance',$1)", estado)
    assert await vuelta(base, c + 10 * MIN) == ({"binance"} if juzga else set())
    assert await tramos(base) == (fila(c) if juzga else set())
    await base.execute("UPDATE market_feed_health SET status='ok'")
    await vuelta(base, c + 20 * MIN)
    assert await tramos(base) == fila(c), "la vuelta siguiente lo vuelve a mirar"


async def test_un_cubo_mudo_no_tapa_su_hora(base, reloj) -> None:
    """El cubo avisa a los 10 min; si la hora entera fue muda, al cerrar se declara entera, como siempre."""
    c = _c()
    hora = _hora_actual() - timedelta(hours=1)
    await proveedor(base, c, 300_000.0)
    await evento(base, hora + 30 * MIN, "bybit")
    assert await vuelta(base, c + 10 * MIN) == {"binance"} and await tramos(base) == fila(c)
    await _certifica(base, _hora_actual())
    assert await vuelta(base, _hora_actual() + 10 * MIN) == {"binance"}
    entera = {(*t[:2], hora, hora + timedelta(hours=1), *t[4:]) for t in fila(c)}
    assert await tramos(base) == fila(c) | entera
    assert await vuelta(base, _hora_actual() + 20 * MIN) == set() and await tramos(base) == fila(c) | entera


async def test_antes_del_primer_evento_guardado_no_hay_canal(conn) -> None:  # noqa: F811
    c = _c()
    await proveedor(conn, c, 90_000.0)
    assert await vuelta(conn, c + 10 * MIN) == set()
    await evento(conn, c + 20 * MIN)
    assert await vuelta(conn, c + 30 * MIN) == set() and await tramos(conn) == set()


async def test_cada_proceso_juzga_y_declara_sus_simbolos(base) -> None:
    c = _c()
    await proveedor(base, c, 30_000.0, 30_000.0)
    await evento(base, c + MIN, symbol=ETH)
    assert await vuelta(base, c + 10 * MIN, (ETH,)) == set()
    assert await vuelta(base, c + 10 * MIN, (BTC,)) == {"binance"}
    assert await tramos(base) == fila(c, BTC)


async def test_el_colector_avisa_y_cierra_el_websocket_de_binance(base, monkeypatch, caplog) -> None:
    """El mismo camino que la hora: la linea de aviso y el cierre del websocket, aqui con la hora aun sin certificar."""
    ws = {"binance": _Ws(), "bybit": _Ws()}
    monkeypatch.setattr(scalp, "LIQ_WS", dict(ws))
    monkeypatch.setattr(scalp, "ACTIVE_SYMBOLS", SIMBOLOS)
    await proveedor(base, _c(), 90_000.0)
    with caplog.at_level(logging.WARNING):
        assert await scalp.vigila_canal_mudo(_Pool(base)) == {"binance"}
    assert (ws["binance"].cerrado, ws["bybit"].cerrado) == (1, 0)
    assert any("exchange=binance cubo=" in r.getMessage() and "agregado_usd=90000" in r.getMessage() for r in caplog.records)


async def test_la_rafaga_deja_de_decir_0_en_cuanto_se_declara(base) -> None:
    ahora = await base.fetchval("SELECT now()")
    c = mudo._hora(ahora) + (ahora - mudo._hora(ahora)) // CUBO * CUBO - 2 * CUBO
    for v in mudo.VENUES:
        await base.execute("INSERT INTO market_feed_health(feed,exchange,status,healthy_since,updated_at)"
                           " VALUES('liquidations',$1,'ok',now()-interval '1 day',now())", v)
    await proveedor(base, c, 90_000.0)
    assert (await scalp_logic.liquidation_burst(base, BTC))["total"] == 0.0
    assert await vuelta(base, ahora) == {"binance"}
    r = await scalp_logic.liquidation_burst(base, BTC)
    assert (r["available"], r["total"]) == (False, None) and r["reason"].endswith("min (solo binance)")
    await evento(base, c + CUBO + 2 * MIN, symbol=ETH)  # vuelve a traer datos
    assert await vuelta(base, ahora) == set()

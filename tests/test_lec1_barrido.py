"""LEC-1 · REV2-N6: el ultimo barrido de liquidaciones solo certifica la hora de las monedas que pidio. PostgreSQL de
verdad; el latido, con el detalle que escribe la ingesta."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from base_barrido import BTC, ETH, SOL, detalle
from test_f2_pr1_liquidaciones import _eventos, _hora_actual, conn, esquema  # noqa: F401

import app.liq_canal_mudo as mudo

TODAS = (BTC, ETH, SOL)


async def _agregado(c, moneda: str, inicio: datetime, usd: float) -> None:
    for i in (11, *range(12), 0):  # fuera de orden y repetido
        await c.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',$3,$3) ON CONFLICT DO NOTHING",
                        inicio + timedelta(minutes=5 * i), moneda, usd / 24)


async def _mudas(c, agregados: dict, pedidos=TODAS, respondidos=None, hasta=None) -> list[tuple]:
    """Las horas mudas de Binance, con Bybit contando eventos (el canal comun esta sano)."""
    ahora = _hora_actual()
    h = ahora - timedelta(hours=1)
    estado, det = detalle(ahora - timedelta(hours=74), hasta or ahora, pedidos, respondidos)
    await c.execute("INSERT INTO pipeline_heartbeat(service,updated_at,status,detail) VALUES($1,now(),$2,$3) ON CONFLICT (service) DO UPDATE"
                    " SET updated_at=now(), status=EXCLUDED.status, detail=EXCLUDED.detail", mudo.LATIDO_AGREGADO, estado, det)
    for i in (2, 1):
        await _eventos(c, ahora - timedelta(hours=i), "bybit", 9)
    for moneda, usd in agregados.items():
        await _agregado(c, moneda, h, usd)
    return [(m.exchange, round(m.usd), m.hora) for m in await mudo.horas_mudas(c, desde=h, hasta=ahora, symbols=TODAS, ahora=ahora)]


U = mudo.UMBRAL_AGREGADO_USD


async def test_pedidas_todas_es_lo_de_siempre(conn):  # noqa: F811
    h = _hora_actual() - timedelta(hours=1)
    assert await _mudas(conn, {BTC: U / 2, ETH: U}) == [("binance", round(1.5 * U), h)]


@pytest.mark.parametrize(("usd", "muda"), [(U, True), (U - 24, False)])
async def test_solo_cuenta_lo_de_las_monedas_que_pidio(conn, usd, muda):  # noqa: F811
    """El borde de la vara, con lo de ETH -que este barrido no pidio- de sobra para pasarla."""
    hay = await _mudas(conn, {BTC: usd, ETH: 9 * U}, pedidos=(BTC, SOL))
    assert [(x, usd_) for x, usd_, _ in hay] == ([("binance", round(U))] if muda else [])


async def test_de_ninguna_de_las_suyas_no_certifica_nada(conn):  # noqa: F811
    assert await _mudas(conn, {BTC: 9 * U}, pedidos=("DOGEUSDT_PERP.A",)) == []


async def test_sin_respuesta_de_una_no_certifica(conn):  # noqa: F811
    assert await _mudas(conn, {BTC: 9 * U}, respondidos=(BTC, ETH)) == []


async def test_un_detalle_sin_listas_no_dice_de_quien_es(conn):  # noqa: F811
    await _mudas(conn, {BTC: 9 * U})
    await conn.execute("UPDATE pipeline_heartbeat SET detail = (detail::jsonb - 'requested_symbol_names')::text WHERE service=$1", mudo.LATIDO_AGREGADO)
    ahora = _hora_actual()
    assert await mudo.horas_mudas(conn, desde=ahora - timedelta(hours=1), hasta=ahora, symbols=TODAS, ahora=ahora) == []


@pytest.mark.parametrize(("falta_s", "muda"), [(0, True), (1, False)])
async def test_el_barrido_tiene_que_llegar_al_final_de_la_hora(conn, falta_s, muda):  # noqa: F811
    assert bool(await _mudas(conn, {BTC: 9 * U}, hasta=_hora_actual() - timedelta(seconds=falta_s))) is muda


async def test_el_motivo_del_hueco_dice_de_cuantas_es_la_suma(conn):  # noqa: F811
    await _mudas(conn, {BTC: 2 * U}, pedidos=(BTC, SOL))
    ahora = _hora_actual()
    muda, = await mudo.horas_mudas(conn, desde=ahora - timedelta(hours=1), hasta=ahora, symbols=TODAS, ahora=ahora)
    await mudo.escribe_hora(conn, muda, TODAS)
    motivos = await conn.fetch("SELECT symbol, detection_reason FROM data_gap WHERE feed='liquidations' AND exchange='binance'")
    assert {f["symbol"] for f in motivos} == set(TODAS) and all("(2 symbols" in f["detection_reason"] for f in motivos)

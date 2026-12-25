"""L61 punto 2 (Z2-13): cada shard declara y juzga SUS simbolos; el hueco de uno no tapa la hora muda de otro."""
from __future__ import annotations

from datetime import timedelta

import pytest
from base_l61 import BTC, ETH, SIMBOLOS, SOL, Base, base_propia, con_base, reparto  # noqa: F401

from app import ingest
from app import liq_canal_mudo as mudo
from app import scalp_collector as sc
from app.data_gaps import record_event_stream_loss
from app.datos import liquidations_realtime
from app.sharding import assigned_symbols

HORA, US = timedelta(hours=1), timedelta(microseconds=1)
UNO, DOS, TRES = [assigned_symbols(SIMBOLOS, i, 3) for i in range(3)]


async def _hora_muda(b: Base):
    """La hora recien cerrada: 300.000 USD de agregado por simbolo y ni un evento en directo. Devuelve (ahora, hora)."""
    ahora = await b.conn.fetchval("SELECT clock_timestamp()")
    fin = mudo._hora(ahora)
    hora = fin - HORA
    eventos = {s: [{"t": int(hora.timestamp()), "l": 300000, "s": 0}] for s in SIMBOLOS}
    await liquidations_realtime.inserta(b.conn, [
        (hora - timedelta(minutes=5), s, "binance", "long", 100, 100, 1, s, None) for s in SIMBOLOS])
    desde = fin - timedelta(hours=74)
    n = await ingest.upsert_liquidations(b.conn, eventos, {s: s for s in SIMBOLOS}, int(desde.timestamp()),
                                         int(fin.timestamp()) - 1)
    estado, detalle = ingest._liquidation_history_observation(
        eventos, SIMBOLOS, accepted_rows=n, source_start=desde, source_cutoff=fin)
    await ingest.heartbeat(b.conn, mudo.LATIDO_AGREGADO, status=estado, detail=detalle)
    return ahora, hora


async def _hueco(b: Base, symbol: str, desde, hasta, venue: str = "binance") -> None:
    await record_event_stream_loss(
        b.conn, feed="liquidations", exchange=venue, market="perpetual", symbol=symbol, start=desde, end=hasta,
        evidence_type="collector_outage", detection_reason="prueba", detection_source="prueba")


async def _mudos(b: Base) -> list[tuple[str, str]]:
    return [tuple(f) for f in await b.conn.fetch(
        "SELECT symbol, exchange FROM data_gap WHERE detection_source=$1 ORDER BY 1, 2", mudo.FUENTE)]


def test_el_reparto_de_tres_da_un_simbolo_a_cada_uno():
    assert (UNO, DOS, TRES) == ((BTC,), (ETH,), (SOL,))


def test_los_que_caen_juntos_declaran_y_reconectan_los_dos(con_base):  # noqa: F811
    """La prueba original de Z2-13, y ademas repetida y con el tercero."""
    async def caso(b: Base) -> None:
        ahora, _ = await _hora_muda(b)
        for quien in (UNO, DOS):
            assert await mudo.vuelta(b.conn, ahora=ahora, symbols=quien) == set(mudo.VENUES)
        assert await _mudos(b) == [(s, v) for s in (BTC, ETH) for v in mudo.VENUES]
        for quien in (UNO, DOS):  # repetido: ni otra fila ni otra reconexion
            assert await mudo.vuelta(b.conn, ahora=ahora, symbols=quien) == set()
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=TRES) == set(mudo.VENUES)
        assert len(await _mudos(b)) == 6
    con_base(caso)


def test_uno_cae_y_el_otro_despues(con_base):  # noqa: F811
    """El segundo estaba sano cuando cayo el primero; cuando enmudece se juzga por lo suyo."""
    async def caso(b: Base) -> None:
        ahora, hora = await _hora_muda(b)
        await liquidations_realtime.inserta(b.conn, [
            (hora + timedelta(minutes=1), ETH, v, "long", 1, 1, 1, f"e{v}", None) for v in mudo.VENUES])
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=UNO) == set(mudo.VENUES)
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=DOS) == set()
        await b.conn.execute("DELETE FROM liquidations_realtime WHERE symbol=$1 AND ts>=$2", ETH, hora)
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=DOS) == set(mudo.VENUES)
    con_base(caso)


@pytest.mark.parametrize(("desde", "hasta", "tapa"), [
    (-HORA, 0 * HORA, False), (-HORA, US, False), (HORA - US, HORA, False), (HORA, HORA + US, False),
    (0 * HORA, HORA, True), (-HORA, HORA + US, True), (US, HORA, False), (0 * HORA, HORA - US, False)])
def test_solo_tapa_un_hueco_propio_y_dentro_de_la_hora(con_base, desde, hasta, tapa):  # noqa: F811
    """OJO3-03: tapa el que cubre la hora ENTERA; antes bastaba un microsegundo dentro de ella."""
    async def caso(b: Base) -> None:
        ahora, hora = await _hora_muda(b)
        await _hueco(b, BTC, hora + desde, hora + hasta)
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=UNO) == ({"bybit"} if tapa else {"binance", "bybit"})
        assert len(await b.conn.fetch("SELECT 1 FROM data_gap WHERE detection_source=$1 AND exchange='binance'"
                                      " AND end_ts - start_ts = $2", mudo.FUENTE, HORA)) == (0 if tapa else 1)
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=DOS) == set(mudo.VENUES)  # el ajeno nunca tapa
    con_base(caso)


def test_un_solo_proceso_juzga_moneda_a_moneda(con_base):  # noqa: F811
    """OJO3-03: con todos los simbolos en un proceso, el hueco de uno ya no tapa la hora de los otros, aunque sea entero."""
    async def caso(b: Base) -> None:
        ahora, hora = await _hora_muda(b)
        await _hueco(b, SOL, hora, hora + HORA)
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=SIMBOLOS) == {"binance", "bybit"}
        assert await _mudos(b) == [(s, v) for s in SIMBOLOS for v in mudo.VENUES]
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=SIMBOLOS) == set()
    con_base(caso)


def test_los_huecos_de_todos_a_trozos_que_se_tocan_tapan_la_hora(con_base):  # noqa: F811
    async def caso(b: Base) -> None:
        ahora, hora = await _hora_muda(b)
        for s in SIMBOLOS:
            await _hueco(b, s, hora - HORA, hora + mudo.CUBO)
            await _hueco(b, s, hora + mudo.CUBO, hora + HORA)
        assert await mudo.vuelta(b.conn, ahora=ahora, symbols=SIMBOLOS) == {"bybit"}
    con_base(caso)


def test_sin_agregado_certificado_no_se_juzga_la_hora(con_base):  # noqa: F811
    """LR5: el cubo de 5 min de binance si: la fila que ya esta pasa del umbral, y lo que falte solo puede sumar."""
    async def caso(b: Base) -> None:
        ahora, hora = await _hora_muda(b)
        await b.conn.execute("DELETE FROM pipeline_heartbeat")
        assert await mudo.horas_mudas(b.conn, desde=hora, hasta=ahora, ahora=ahora, symbols=SIMBOLOS) == []
        for quien in (UNO, DOS):
            assert await mudo.vuelta(b.conn, ahora=ahora, symbols=quien) == {"binance"}
        assert [tuple(f) for f in await b.conn.fetch("SELECT symbol, exchange, start_ts, end_ts FROM data_gap ORDER BY 1")] == [
            (s, "binance", hora, hora + mudo.CUBO) for s in (BTC, ETH)]
    con_base(caso)


@pytest.mark.parametrize("juntos", [True, False])
def test_la_desconexion_de_un_shard_declara_solo_sus_simbolos(con_base, reparto, juntos):  # noqa: F811
    """Dos shards de tres pierden binance, a la vez o uno detras de otro; el tercero no cae y no declara."""
    async def cae(b: Base, i: int, hace: int):
        reparto(i, 3)
        await sc._write_liquidation_health(b.conn, "binance", "ok", "x")
        await sc._write_liquidation_health(b.conn, "binance", "degraded", "x")
        return await b.conn.fetchval(
            "UPDATE market_feed_health_shard SET updated_at=now()-make_interval(secs=>$1) "
            "WHERE exchange='binance' AND shard_index=$2 RETURNING updated_at", hace, i)

    async def vuelve(b: Base, i: int) -> None:
        reparto(i, 3)
        sc.LIQ_HEARTBEAT_BROKEN["binance"] = True
        await sc._write_liquidation_health(b.conn, "binance", "ok", "x")

    async def caso(b: Base) -> None:
        cortes = {}
        if juntos:
            cortes = {BTC: await cae(b, 0, 300), ETH: await cae(b, 1, 300)}
            await vuelve(b, 0)
            await vuelve(b, 1)
        else:
            for i, (s, hace) in enumerate(((BTC, 400), (ETH, 200))):
                cortes[s] = await cae(b, i, hace)
                await vuelve(b, i)
        reparto(2, 3)
        await sc._write_liquidation_health(b.conn, "binance", "ok", "x")
        huecos = await b.huecos("liquidations")
        assert [(f[0], f[1], f[2]) for f in huecos] == [(s, "binance", cortes[s]) for s in (BTC, ETH)]
    con_base(caso)

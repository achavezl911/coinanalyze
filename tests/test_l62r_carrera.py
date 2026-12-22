"""L62-R, N2 · un barrido que leyo ANTES de que el relleno confirmase no reabre la fila rellena.

Dos conexiones de verdad y una pausa: el barrido (reconcile_cadence_coverage) se para donde se dice, el relleno confirma por
la otra conexion, y el barrido sigue con lo que habia leido. En L62 reabria la fila: recovered_by se perdia, la corrida
siguiente la cerraba como present_in_table y el proveedor podia sustituir el valor.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from l62_apoyo import BTC, P5, Proveedor, conecta, corre, esquema_nuevo, fila, hueco
from test_l62_captura_propia import ENTERA, _captura, _muestras, _oi

import app.data_gaps as G
from app.data_gaps import CAPTURA_POR, reconcile_cadence_coverage
from app.ingest import upsert_ohlc_metric

T = datetime(2026, 12, 20, 12, tzinfo=UTC)
B = T - timedelta(hours=3)
TARDE = B + timedelta(hours=192, minutes=5)  # fuera del horizonte: el relleno no pregunta a nadie


@pytest.fixture
async def base():
    """(conexion del barrido, conexion del relleno)."""
    async with esquema_nuevo() as (conn, esquema):
        await conn.execute("SELECT ensure_temporal_partitions($1, 12, 3)", T)
        await _captura(conn, _muestras())
        G._DIFERENCIAS.clear()
        otra = await conecta(esquema)
        try:
            yield conn, otra
        finally:
            await otra.close()


async def _barre(conn, observa, *, fuente="barrido", ini=B - P5, fin=B + 2 * P5):
    return await reconcile_cadence_coverage(
        conn, observations=observa, feed="open_interest_5min", exchange="binance", market="perpetual", symbol=BTC,
        granularity="5min", start=ini, end=fin, cadence=P5, detection_source=fuente)


def _pausa(monkeypatch, nombre: str, victima, *, antes: bool):
    """Para a `victima` antes o despues de su primera llamada a app.data_gaps.<nombre>. Devuelve (llego, sigue)."""
    real, llego, sigue, hecho = getattr(G, nombre), asyncio.Event(), asyncio.Event(), []

    async def con_pausa(conn, *a, **k):
        para = conn is victima and not hecho
        if para:
            hecho.append(1)
        if para and antes:
            llego.set()
            await sigue.wait()
        r = await real(conn, *a, **k)
        if para and not antes:
            llego.set()
            await sigue.wait()
        return r

    monkeypatch.setattr(G, nombre, con_pausa)
    return llego, sigue


async def _comprueba_que_sigue_siendo_nuestro(conn, gid: int) -> None:
    f = await fila(conn, gid)
    assert (f["status"], f["recovered_by"]) == ("recovered", CAPTURA_POR)
    await corre(conn, Proveedor(), TARDE)  # la corrida siguiente no la convierte en otra cosa
    assert await fila(conn, gid) == f
    s = int(B.timestamp())  # y si el proveedor publica otro valor, se queda el nuestro
    async with conn.transaction():
        await upsert_ohlc_metric(conn, "open_interest", "oi", {BTC: [{"t": s, "o": 5, "h": 5, "l": 5, "c": 5}]}, {BTC: BTC}, s, s)
    assert (await _oi(conn))[B] == ENTERA


@pytest.mark.parametrize("nombre,antes", [("buckets_de_captura", False), ("buckets_de_captura", True),
                                          ("record_data_gap", True)],
                         ids=["leidos_los_propios", "antes_de_leer_los_propios", "antes_de_apuntar"])
async def test_el_relleno_confirma_mientras_el_barrido_mira(base, monkeypatch, nombre, antes) -> None:
    barrido, relleno = base
    gid = await hueco(barrido, B, fuente="barrido")
    llego, sigue = _pausa(monkeypatch, nombre, barrido, antes=antes)
    tarea = asyncio.create_task(_barre(barrido, [B - P5, B + P5]))
    await asyncio.wait_for(llego.wait(), 30)
    assert (await corre(relleno, Proveedor(), TARDE))["rellenados_captura"] == 1
    sigue.set()
    cobertura = await tarea
    assert (cobertura.missing_buckets, cobertura.recovered_gaps) == (1, 0)  # lo que vio el barrido no cambia
    await _comprueba_que_sigue_siendo_nuestro(relleno, gid)


async def test_el_relleno_llega_con_la_fila_cogida_por_el_barrido_y_la_espera(base, monkeypatch) -> None:
    """Entre apuntar y reabrir no cabe nadie: el relleno espera a que el barrido confirme y luego la cierra."""
    barrido, relleno = base
    gid = await hueco(barrido, B, fuente="barrido")
    llego, sigue = _pausa(monkeypatch, "record_data_gap", barrido, antes=False)
    tarea = asyncio.create_task(_barre(barrido, [B - P5, B + P5]))
    await asyncio.wait_for(llego.wait(), 30)
    corrida = asyncio.create_task(corre(relleno, Proveedor(), TARDE))
    await asyncio.sleep(1.0)
    assert not corrida.done() and await _oi(barrido) == {}
    sigue.set()
    await tarea
    assert (await corrida)["rellenados_captura"] == 1
    await _comprueba_que_sigue_siendo_nuestro(relleno, gid)


async def test_lo_que_ya_estaba_cerrado_cuando_leyo_se_reabre_como_siempre(base) -> None:
    """Un bucket del proveedor que se recupero y vuelve a faltar bloquea otra vez, y repetir el barrido no cambia mas."""
    conn, _ = base
    await _barre(conn, [B - P5, B + P5])
    gid = await conn.fetchval("SELECT id FROM data_gap")
    assert (await _barre(conn, [B - P5, B, B + P5])).recovered_gaps == 1
    assert (await fila(conn, gid))["recovered_by"] == "cadence_reconciliation"
    for _ in range(2):
        await _barre(conn, [B - P5, B + P5])
        f = await fila(conn, gid)
        assert (f["status"], f["recovered_by"], f["recovery_attempts"]) == ("unresolved", None, 1)
    assert await conn.fetchval("SELECT count(*) FROM data_gap") == 1


async def test_una_fila_archivada_que_el_relleno_cierra_mientras_el_barrido_mira(base, monkeypatch) -> None:
    """La leyo `unrecoverable` (la fuente la salto) y al apuntar ya es nuestra: tampoco se reabre."""
    barrido, relleno = base
    gid = await hueco(barrido, B, fuente="barrido")
    await corre(barrido, Proveedor(mudos={"open-interest-history"}), T)
    await G.archive_source_response_absence(
        barrido, feed="open_interest_5min", exchange="binance", market="perpetual", symbol=BTC, granularity="5min",
        window_start=B, window_end=B + P5, response_first_bucket=B - P5, response_last_bucket=B + P5,
        window_returned_rows=0, response_returned_rows=2, proof_source="prueba")
    assert (await fila(barrido, gid))["status"] == "unrecoverable"
    llego, sigue = _pausa(monkeypatch, "buckets_de_captura", barrido, antes=False)
    tarea = asyncio.create_task(_barre(barrido, [B - P5, B + P5]))
    await asyncio.wait_for(llego.wait(), 30)
    await corre(relleno, Proveedor(), T)
    sigue.set()
    await tarea
    await _comprueba_que_sigue_siendo_nuestro(relleno, gid)


async def test_la_cerrada_al_leer_que_otro_reabre_y_el_relleno_cierra_no_se_reabre(base, monkeypatch) -> None:
    """LR5 (AUD-L62R, 6): el barrido la leyo cerrada por el proveedor. Mientras mira, otro barrido la reabre y el relleno la
    cierra. Esta entre las leidas y vuelve a estar `recovered`, pero ya no es la que leyo: reabrirla borraba recovered_by."""
    barrido, relleno = base
    await _barre(barrido, [B - P5, B + P5])
    gid = await barrido.fetchval("SELECT id FROM data_gap")
    assert (await _barre(barrido, [B - P5, B, B + P5])).recovered_gaps == 1
    leida = await fila(barrido, gid)
    assert (leida["status"], leida["recovered_by"]) == ("recovered", "cadence_reconciliation")
    llego, sigue = _pausa(monkeypatch, "record_data_gap", barrido, antes=True)  # ya ha leido y aun no ha apuntado
    tarea = asyncio.create_task(_barre(barrido, [B - P5, B + P5]))
    await asyncio.wait_for(llego.wait(), 30)
    await _barre(relleno, [B - P5, B + P5])
    assert (await fila(relleno, gid))["status"] == "unresolved"
    assert (await corre(relleno, Proveedor(), TARDE))["rellenados_captura"] == 1
    sigue.set()
    await tarea
    await _comprueba_que_sigue_siendo_nuestro(relleno, gid)

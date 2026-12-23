"""LR7 (LR5-N1) · los ultimos 5 min del barrido de liquidaciones no estan medidos: ni en el indicador de
/api/orderflow/indicadores ni en las sumas de 24 h de la foto. La regla es la de /api/liquidations, una sola funcion."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from test_cobertura_minima_despliegues import PERP, T, _mercado

from app import metrics
from app import orderflow_lectura as lec
from app.rutas import series

MIN, SEG, HORA = timedelta(minutes=1), timedelta(seconds=1), timedelta(hours=1)
CINCO, DIA = 5 * MIN, 24 * HORA
SIMBOLOS = {"BTC": PERP, "ETH": "ETHUSDT_PERP.A", "SOL": "SOLUSDT_PERP.A"}


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL no configurada")
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = c.transaction()
    await tx.start()
    try:
        await c.execute("DELETE FROM liquidations")
        yield c
    finally:
        await tx.rollback()
        await c.close()


async def barrido(c, desde, hasta, estado="ok", simbolo=PERP) -> None:
    detalle = {"source_start_ts": int(desde.timestamp()), "source_cutoff_ts": int(hasta.timestamp()),
               "requested_symbols": 1, "observed_symbols": 1, "requested_symbol_names": [simbolo],
               "observed_symbol_names": [simbolo], "missing_symbols": [], "returned_rows": 0, "accepted_rows": 0,
               "reason": "complete_observation"}
    await c.execute(
        "INSERT INTO pipeline_heartbeat(service,updated_at,status,detail) VALUES ('ingest:liquidations_history',$1,$2,$3) "
        "ON CONFLICT (service) DO UPDATE SET updated_at=EXCLUDED.updated_at, status=EXCLUDED.status, detail=EXCLUDED.detail",
        hasta + 4 * SEG, estado, json.dumps(detalle))


async def liquida(c, *puntos, simbolo=PERP) -> None:
    await c.executemany(
        "INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES ($1,$2,'5min',$3,1) "
        "ON CONFLICT (ts,symbol,interval) DO UPDATE SET long_liq=EXCLUDED.long_liq",
        [(ts, simbolo, usd) for ts, usd in puntos])


async def foto(c, corte=T) -> tuple:
    s = await metrics.compute_snapshot(c, PERP, "BTC", corte + 20 * SEG, price_cutoff=corte, metrics_cutoff=corte)
    return s["long_liq_24h"], s["short_liq_24h"], s["regime_score"] is not None


# (la que solo cuenta con el corte 5 min antes, dos de dentro, la que puede no haber llegado)
PUNTOS = ((T - DIA - CINCO, 1000.0), (T - DIA, 20.0), (T - 2 * CINCO, 10.0), (T - CINCO, 500.0))


def test_una_sola_regla_para_los_tres_sitios() -> None:
    reglas = {getattr(m, "tramo_certificado", None) for m in (series, lec, metrics)}
    assert len(reglas) == 1 and None not in reglas


async def test_las_24_h_acaban_donde_el_barrido_certifica(conn) -> None:
    await _mercado(conn)
    await liquida(conn, *reversed(PUNTOS))  # en desorden
    assert await foto(conn) == (1030.0, 3.0, True), "[T-24h05, T-5min): el ultimo punto aun no esta medido"
    for _ in range(2):  # el que llega tarde, y dos veces, no mueve la foto de este barrido
        await liquida(conn, (T - CINCO, 900_000.0))
        assert await foto(conn) == (1030.0, 3.0, True)
    await conn.execute("DELETE FROM liquidations WHERE ts=$1", T - CINCO)  # ausente: no se cuenta como cero
    assert await foto(conn) == (1030.0, 3.0, True)


@pytest.mark.parametrize("extra,suma", [(CINCO, 530.0), (CINCO - SEG, 1030.0), (CINCO + SEG, 530.0)])
async def test_con_el_barrido_siguiente_la_ventana_es_la_de_siempre(conn, extra, suma) -> None:
    await _mercado(conn)
    await liquida(conn, *PUNTOS)
    await barrido(conn, T - 74 * HORA, T + extra)
    s = await metrics.compute_snapshot(conn, PERP, "BTC", T + extra + 20 * SEG, price_cutoff=T, metrics_cutoff=T)
    assert s["long_liq_24h"] == suma  # un segundo antes, el punto de T-5min aun no cuenta


@pytest.mark.parametrize("desde,medida", [(T - DIA - CINCO, True), (T - DIA - CINCO + SEG, False), (T - DIA, False)])
async def test_el_principio_del_barrido_tambien_cubre_la_ventana_corrida(conn, desde, medida) -> None:
    await _mercado(conn)
    await barrido(conn, desde, T)
    assert await foto(conn) == ((0.0, 0.0, True) if medida else (None, None, False))


@pytest.mark.parametrize("activo", SIMBOLOS)
async def test_el_indicador_no_da_por_cero_el_ultimo_punto_del_barrido(conn, monkeypatch, activo) -> None:
    s = SIMBOLOS[activo]
    await liquida(conn, (T - 3 * CINCO, 7.0), simbolo=s)
    await barrido(conn, T - 2 * HORA, T, simbolo=s)

    async def cubos(ahora):
        monkeypatch.setattr(lec, "_ahora", lambda: ahora)
        d = await lec.indicadores(conn, symbol=activo, desde=lec.iso(T - 3 * CINCO), hasta=lec.iso(T), marco="5m")
        return [(c["estado"], c["ceros"], c["valores"] and c["valores"]["largos"])
                for c in d["series"]["liquidaciones"]["cubos"]]

    assert await cubos(T + 20 * SEG) == [("completo", 0, "7"), ("completo", 1, "0"), ("pendiente", 0, None)]
    # la espera del punto (15 min) es de la ruta y no cambia; con la ingesta parada, falta
    assert (await cubos(T + 10 * MIN - SEG))[-1] == ("pendiente", 0, None)
    assert (await cubos(T + 80 * HORA))[-1] == ("hueco", 0, None)
    for corte, ultimo in ((T + CINCO - SEG, ("hueco", 0, None)), (T + CINCO, ("completo", 1, "0"))):
        await barrido(conn, T - 2 * HORA, corte, simbolo=s)
        assert (await cubos(T + 80 * HORA))[-1] == ultimo
    await liquida(conn, (T - CINCO, 900.0), simbolo=s)  # llega tarde
    await barrido(conn, T - 2 * HORA, T, simbolo=s)
    assert (await cubos(T + 80 * HORA))[-1] == ("completo", 0, "900")


async def test_la_regla_servida_dice_hasta_donde_vale_el_barrido(conn) -> None:
    d = await lec.indicadores(conn, symbol="BTC", desde=lec.iso(T - CINCO), hasta=lec.iso(T), marco="5m")
    assert "5 min antes de source_cutoff_ts" in d["liquidaciones_barrido"]["regla"]


@pytest.mark.parametrize("tarde", [timedelta(), CINCO], ids=["ciclo-de-metricas", "ciclo-de-velas"])
async def test_el_sobre_dice_donde_acaban_las_liquidaciones_de_la_foto(conn, tarde) -> None:
    """La hora que dice es la del ultimo punto que de verdad suma la foto, en los dos ciclos que la hacen (F9 H6)."""
    await _mercado(conn)
    await liquida(conn, *PUNTOS)
    await conn.execute("DELETE FROM open_interest WHERE ts >= $1", T)

    async def hazla() -> dict:
        corte = await metrics.certified_metrics_cutoff(conn, T + tarde)
        assert corte == T
        return await metrics.compute_snapshot(conn, PERP, "BTC", T + tarde + 20 * SEG, price_cutoff=T, metrics_cutoff=corte)

    s = await hazla()
    assert s["metrics_cutoff_at"] == T - CINCO and s["long_liq_24h"] == 1030.0
    texto = metrics.corte_de_las_liquidaciones(s)
    ultimo = datetime.fromisoformat(re.search(r"es el de las (\S+); ", texto).group(1))
    assert ultimo == T - 2 * CINCO and texto.endswith(f"el de metrics_cutoff_at, el de las {(T - CINCO).isoformat()}")
    await liquida(conn, (ultimo + CINCO, 900_000.0))
    assert (await hazla())["long_liq_24h"] == 1030.0, "el de despues no se suma"
    await liquida(conn, (ultimo, 11.0))
    assert (await hazla())["long_liq_24h"] == 1031.0, "el que dice, si"


@pytest.mark.parametrize("falta", ["metrics_cutoff_at", "long_liq_24h", "short_liq_24h"])
def test_sin_corte_o_sin_sumas_el_sobre_dice_la_regla_y_no_inventa_la_hora(falta) -> None:
    foto = {"metrics_cutoff_at": T, "long_liq_24h": 1.0, "short_liq_24h": 0.0}
    assert "ultimo punto" in metrics.corte_de_las_liquidaciones(foto)
    texto = metrics.corte_de_las_liquidaciones(foto | {falta: None})
    assert "acaban 5 min antes" in texto and "ultimo punto" not in texto
    assert metrics.corte_de_las_liquidaciones(None) == ""


def test_el_manual_lo_dice_en_sus_dos_sitios() -> None:
    raiz = Path(__file__).resolve().parents[1]
    for fichero in ("docs/MANUAL_INTERPRETACION.md", "static/manual.html"):
        texto = " ".join((raiz / fichero).read_text(encoding="utf-8").split())
        assert "Esas 24 h acaban 5 minutos antes que las de las demás cifras" in texto, fichero

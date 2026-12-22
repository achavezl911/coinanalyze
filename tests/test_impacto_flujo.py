"""T33 · La lambda de futuros y spot (app/impacto_flujo.py): series hechas a mano con la respuesta conocida, y la lectura
sobre minutos, marcas, coberturas, velas y huecos plantados."""

from __future__ import annotations

import os
import random
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from app import impacto_flujo as I
from app.orderflow import VENUES_CELDA, VENUES_SPOT

MIN = timedelta(minutes=1)
US = timedelta(microseconds=1)
FIN = datetime(2026, 11, 20, 14, tzinfo=UTC)
AHORA = FIN + timedelta(minutes=20)
RUTA = "/" + "api" + "/impacto-flujo"
PERP = "BTCUSDT_PERP.A"
N = I.BLOQUES_DIA




def ruidosa(semilla, lam=0.5, lam_spot=3.0, ordenada=0.0, n=N, rho=0.4):
    """Movimiento = ordenada + lam·futuros + lam_spot·spot + ruido con memoria entre bloques."""
    a = random.Random(semilla)
    f, s = [a.gauss(0, 20) for _ in range(n)], [a.gauss(0, 2) for _ in range(n)]
    e, bp = 0.0, []
    for x, y in zip(f, s, strict=True):
        e = rho * e + a.gauss(0, 6)
        bp.append(ordenada + lam * x + lam_spot * y + e)
    return f, s, bp


# ---------------------------------------------------------------------------------------------- la regresion


















# ------------------------------------------------------------------------------------------- umbrales y comparacion
def test_borde_del_70_por_ciento():
    assert not I.basta(201, N) and I.basta(202, N) and I.basta(7, 10) and not I.basta(0, 0)






# ---------------------------------------------------------------------------------------------------- absorcion








# ---------------------------------------------------------------------------------------------- la lectura, en Postgres
@pytest.fixture
async def base(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        for t in ("orderflow_minuto", "orderflow_minuto_hecha", "orderflow_hora_hecha", "orderflow_cobertura", "ohlcv", "data_gap"):
            await conn.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING ALL)")
        yield conn
    finally:
        await conn.close()


async def siembra(conn, semilla=21, fin=FIN, lam=0.5, lam_spot=3.0, reves=False):
    """24 h de nueve venues, cobertura, velas y marcas. El flujo de cada bloque va en dos venues y dos minutos."""
    f, s, bp = ruidosa(semilla, lam, lam_spot)
    minutos, oidos, velas, precio = [], [], [], 50_000.0
    for i in range(N * 5):
        ts, b = fin - I.DIA + i * MIN, i // 5
        for v in VENUES_CELDA:
            x = {("binance_usdm", 0): 0.75 * f[b], ("deribit_perp", 4): 0.25 * f[b], ("coinbase_spot", 1): 1.5 * s[b],
                 ("okx_spot", 3): -0.5 * s[b]}.get((v, i % 5), 0.0) * 1e6
            minutos.append((ts, v, "BTC", max(x, 0) + 1000, max(-x, 0) + 1000, 1, 1, 1, 1, 0, 0, 0, 0, None))
            oidos.append((ts, v, "BTC", 60, 2, True))
        abre = precio * (1 + bp[b] / 1e4 * (i % 5) / 5)
        cierra = precio * (1 + bp[b] / 1e4 * (i % 5 + 1) / 5)
        velas.append((ts, PERP, "1min", abre, max(abre, cierra), min(abre, cierra), cierra, 10.0, 5.0, 2, 1))
        if i % 5 == 4:
            precio = cierra
    orden = -1 if reves else 1
    await conn.copy_records_to_table("orderflow_minuto", records=minutos[::orden])
    await conn.copy_records_to_table("orderflow_cobertura", records=oidos[::orden],
                                     columns=["ts", "venue", "symbol", "segundos", "operaciones", "definitivo"])
    await conn.copy_records_to_table("ohlcv", records=velas[::orden], columns=[
        "ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx"])
    await conn.executemany("INSERT INTO orderflow_minuto_hecha(ts, symbol, hecha, filas) VALUES ($1, 'BTC', $2, 540)", [
        (fin - I.DIA + h * I.HORA, fin - I.DIA + h * I.HORA + timedelta(minutes=71)) for h in range(24)][::orden])
    return f, s, bp






TARDE = FIN + timedelta(minutes=80)




async def test_un_bloque_oido_entero_y_sin_operaciones_es_flujo_cero(base):
    await siembra(base)
    t = FIN - timedelta(hours=5)
    await base.execute("DELETE FROM orderflow_minuto WHERE venue = ANY ($1) AND ts >= $2 AND ts < $3", list(VENUES_SPOT), t, t + I.BLOQUE)
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, TARDE)
    assert c["bloques_validos"] == N and v[19 * 12]["spot"] == 0 and v[19 * 12]["futuros"] != 0


async def test_pasada_la_poda_vale_el_minuto_sin_fila_de_cobertura(base):
    """La poda solo borra las filas de 60 s: la que queda, de 59, sigue dejando fuera su bloque."""
    await siembra(base)
    limite = FIN - timedelta(hours=10)
    ahora = limite + timedelta(days=30)
    await base.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE venue = 'okx_spot' AND ts = $1", FIN - timedelta(hours=20))
    await base.execute("DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < $1", limite)
    await base.execute("DELETE FROM orderflow_minuto WHERE venue = 'okx_spot' AND ts = $1", FIN - timedelta(hours=15))
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, ahora)
    assert N - len(v) == c["fuera"]["total"] == c["fuera"]["por_venue"]["okx_spot"] == 2
    await base.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", limite)  # el primer minuto aun en plazo
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, ahora)
    assert N - len(v) == 3


















def test_los_nueve_venues_se_reparten_en_futuros_y_spot():
    assert set(VENUES_CELDA) > VENUES_SPOT and len(set(VENUES_CELDA) - VENUES_SPOT) == 5

"""SL-C-R · zone_analysis lee las referencias de todas sus visitas de una vez y no una consulta por visita, y cada visita
recibe EXACTAMENTE lo que le daba su propia consulta (la de SL-C, copiada aqui como vara)."""

from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime, timedelta

import pytest
from slc_base import DIA, S, mercado

from app import scalp_logic
from app.metrics import current_nyse_start

VELA = timedelta(hours=4)
INICIO = datetime(2026, 1, 5, tzinfo=UTC)

# app/scalp_logic.py de 419d6148, por visita: $2 el cierre de su ultima vela, $3 su ultima sesion cerrada
MEDIANAS = """
SELECT
  (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(cvd_spot_usd))
     FROM daily_session_agg WHERE symbol=$1 AND session_date <= $3) AS median_abs_cvd_spot,
  (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY volume*close)
     FROM ohlcv WHERE symbol=$1 AND interval='4hour' AND ts >= $2::timestamptz - interval '90 days'
       AND ts + interval '4 hours' <= $2) AS median_bar_volume_usd,
  (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(2*buy_volume - volume) / volume)
     FROM ohlcv WHERE symbol=$1 AND interval='4hour' AND volume > 0 AND ts + interval '4 hours' <= $2) AS effort_scale
"""
FUNDING = ("SELECT fr_avg FROM daily_session_agg WHERE symbol=$1 AND fr_avg IS NOT NULL AND session_date <= $2 "
           "ORDER BY session_date DESC LIMIT 365")
SESIONES = """
SELECT count(*)::int AS count, CASE WHEN COUNT(cvd_spot_usd)=COUNT(*) THEN SUM(cvd_spot_usd) END AS cvd_spot_usd,
       (array_agg(oi_close ORDER BY session_date) FILTER (WHERE oi_close IS NOT NULL))[1] AS oi_first,
       (array_agg(oi_close ORDER BY session_date DESC) FILTER (WHERE oi_close IS NOT NULL))[1] AS oi_last,
       AVG(fr_avg) AS funding_avg
  FROM daily_session_agg WHERE symbol=$1 AND session_date BETWEEN $2 AND $3
"""


class Cuenta:
    """La conexion, contando lo que se le pregunta."""

    def __init__(self, conn) -> None:
        self.conn, self.n = conn, 0

    def __getattr__(self, nombre):
        async def llama(*a):
            self.n += 1
            return await getattr(self.conn, nombre)(*a)

        return llama


async def siembra(c, visitas: int, semilla: int, dias: int = 330, sin_volumen: float = 0.0, faltan: float = 0.0,
                  sin_sesiones: bool = False) -> datetime:
    """Una serie de 4 h que entra `visitas` veces en 99-101 y sus sesiones; con velas sin volumen, sesiones ausentes y
    fr_avg u oi_close sin medir. Las filas entran revueltas."""
    r = random.Random(semilla)
    n, velas = dias * 6, []
    for i in range(n):
        p = (100 if visitas and i % -(-n // visitas) < 14 else 130) + r.uniform(-0.5, 0.5)
        v = 0.0 if r.random() < sin_volumen else r.uniform(10, 9000)
        velas.append((INICIO + i * VELA, S, "4hour", p, p + 1.1, p - 1.1, p + r.uniform(-0.5, 0.5), v, v * r.uniform(0.2, 0.8), 3, 1))
    ses = [((INICIO + d * DIA).date(), S, r.gauss(0, 3e8), None if r.random() < faltan else r.gauss(0.004, 0.006),
            None if r.random() < faltan else 5e9 + r.gauss(0, 3e8)) for d in range(-80, dias + 2) if r.random() >= faltan]
    r.shuffle(velas)
    r.shuffle(ses)
    await c.copy_records_to_table("ohlcv", records=velas, columns=[
        "ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx"])
    if not sin_sesiones:
        await c.copy_records_to_table("daily_session_agg", records=ses, columns=[
            "session_date", "symbol", "cvd_spot_usd", "fr_avg", "oi_close"])
    return INICIO + n * VELA


@pytest.mark.parametrize("visitas", [0, 1, 4, 12])
def test_las_consultas_no_crecen_con_las_visitas(visitas):
    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin = await siembra(c, visitas, 1)
            cuenta = Cuenta(c)
            r = await scalp_logic.zone_analysis(cuenta, S, 99, 101, 365, None, fin)
            return r["visit_count"], cuenta.n

    vistas, consultas = asyncio.run(caso())
    assert vistas == visitas
    assert consultas <= 3, f"{consultas} consultas con {visitas} visitas"


@pytest.mark.parametrize("visitas, semilla, mas", [
    (1, 2, {}), (3, 3, {"sin_volumen": 0.2, "faltan": 0.3}), (7, 4, {"faltan": 0.9}), (12, 5, {"sin_volumen": 0.5}),
    (4, 6, {"sin_volumen": 1.0}), (5, 7, {"sin_sesiones": True})])
def test_cada_visita_recibe_lo_que_le_daba_su_consulta(monkeypatch, visitas, semilla, mas):
    """Bit a bit: medianas, muestra de funding (y su orden) y sesiones, contra la consulta por visita."""
    recibido = []
    monkeypatch.setattr(scalp_logic, "zone_character_read", lambda v, b: recibido.append((v, b)) or {"available": False})

    async def caso():
        async with mercado("ohlcv", "daily_session_agg") as c:
            fin_serie = await siembra(c, visitas, semilla, **mas)
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, fin_serie)
            assert len(recibido) == visitas
            for v, b in recibido:
                fin = v["bars"][-1]["ts"] + VELA
                cerrada = current_nyse_start(fin).date()
                esperado = dict(await c.fetchrow(MEDIANAS, S, fin, cerrada))
                esperado["funding_sample"] = [f["fr_avg"] for f in await c.fetch(FUNDING, S, cerrada)]
                assert b == esperado
                assert v["sessions"] == dict(await c.fetchrow(SESIONES, S, v["from"], min(v["to"], cerrada)))
                if mas.get("sin_sesiones"):  # ausente no es 0
                    assert b["median_abs_cvd_spot"] is None and b["funding_sample"] == []
                    assert v["sessions"]["count"] == 0 and v["sessions"]["cvd_spot_usd"] is None
                if mas.get("sin_volumen") == 1.0:
                    assert b["effort_scale"] is None

    asyncio.run(caso())


def test_el_borde_de_los_90_dias_entra_y_un_microsegundo_antes_no(monkeypatch):
    recibido = []
    monkeypatch.setattr(scalp_logic, "zone_character_read", lambda v, b: recibido.append(b) or {"available": False})
    ultima = datetime(2026, 9, 1, 8, tzinfo=UTC)
    borde = ultima + VELA - timedelta(days=90)

    async def caso(ts: datetime):
        async with mercado("ohlcv", "daily_session_agg") as c:
            for t, p, v in ((ultima, 100, 1.0), (ts, 130, 7.0)):
                await c.execute("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
                                " VALUES ($1, $2, '4hour', $3, $3, $3, $3, $4, 0, 1, 0)", t, S, p, v)
            await scalp_logic.zone_analysis(c, S, 99, 101, 365, None, ultima + VELA)

    for ts in (borde, borde - timedelta(microseconds=1)):
        asyncio.run(caso(ts))
    assert [b["median_bar_volume_usd"] for b in recibido] == [(100 + 910) / 2, 100]


def test_la_mediana_es_la_de_postgres():
    r = random.Random(9)
    listas = [[r.uniform(-1, 1) * 10 ** r.randint(-9, 9) for _ in range(n)] for n in (0, 1, 2, 3, 4, 7, 50, 51) for _ in range(20)]

    async def caso():
        async with mercado() as c:
            return [await c.fetchval("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY x) FROM unnest($1::float8[]) x", v)
                    for v in listas]

    assert [scalp_logic._mediana_sql(v) for v in listas] == asyncio.run(caso())

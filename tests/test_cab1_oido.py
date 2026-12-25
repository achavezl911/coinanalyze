"""CAP7-N3 · quien suma o cuenta minutos de flujo mira cuantos segundos se oyeron: con menos del 98 % (V-12) no hay cifra."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest import mock

import pytest
from ojo11_base import base, dsn  # noqa: F401 (las fixtures)
from sla_base import CONTADO, FUTUROS, MIN, S, W, mercado, minutos
from test_fin1_divergencia import AHORA, conn, pide, siembra  # noqa: F401
from test_l38_rango_empate_y_cierre import conn as conn_rango  # noqa: F401

from app import metrics, rango, scalp_logic
from app.bot import seguimiento as seg

# ruff: noqa: F811 - las fixtures se piden por su nombre
T = datetime(2026, 9, 2, 16, tzinfo=UTC)


async def corto(c, ts, segundos, tabla="spot_trades_agg", venue=None):
    """El minuto `ts` se oyo `segundos` (None: no se sabe), en una bolsa y en el total, o en las tres filas."""
    await c.execute(f"UPDATE {tabla} SET covered_seconds=$2 WHERE ts=$1 AND ($3::text IS NULL OR exchange IN ($3,'combined'))", ts, segundos, venue)


# ---------------------------------------------------------------- 1 · /api/cvd/divergence
@pytest.mark.parametrize(("segundos", "corta"), [(12, True), (53, True), (54, False), (None, True), (0, True)])
async def test_divergencia_el_cubo_que_no_se_oyo_no_tiene_cifra_y_corta(conn, segundos, corta):
    """En 5 minutos se perdonan 6 segundos; con uno mas la fila va a null, la suma vuelve a empezar y el tramo dice que minuto fue."""
    await siembra(conn, 0, 0, horas=6)
    malo = AHORA - 63 * MIN
    await corto(conn, malo, segundos)
    r, _ = await pide(conn, limit=48)
    fila = next(f for f in r["rows"] if f["bucket"] <= malo < f["bucket"] + 5 * MIN)
    otra, siguiente = r["rows"][0], r["rows"][r["rows"].index(fila) + 1]
    assert (fila["cvd_spot"] is None and fila["cvd_diff"] is None) is corta
    assert otra["cvd_spot"] == 50.0 and siguiente["cvd_spot"] == (50.0 if corta else 50.0 * (r["rows"].index(siguiente) + 1))
    faltan = [m for t in r["tramos"] for m in t["missing_minutes"]]
    assert faltan == ([{"leg": "spot", "start": malo, "end": malo + MIN, "minutes": 1}] if corta else [])
    assert r["coverage"]["served_window"]["complete"] is not corta
    assert fila["cvd_fut"] is not None  # la otra pata sigue


async def test_divergencia_con_todo_oido_es_la_de_siempre(conn):
    await siembra(conn, 0, 0, horas=6)
    r, _ = await pide(conn, limit=48)
    assert [f["cvd_spot"] for f in r["rows"]] == [50.0 * (k + 1) for k in range(48)] and len(r["tramos"]) == 1


# ---------------------------------------------------------------- 2 · /api/rango/estructura
@pytest.mark.parametrize(("cortos", "segundos", "venue", "cifra"), [
    (0, 60, None, True), (1, 0, None, True), (3, 24, None, True), (3, 23, None, False), (2, 0, "bybit", False), (2, None, None, False)])
async def test_rango_sin_el_98_por_ciento_del_contado_no_hay_cvd(cortos, segundos, venue, cifra):
    """90 minutos: se perdonan 108 segundos, oidos a las DOS bolsas."""
    async with mercado() as c:
        await c.execute("CREATE TEMP TABLE funding_rate (LIKE public.funding_rate INCLUDING ALL); CREATE TEMP TABLE liquidations (LIKE public.liquidations INCLUDING ALL)")
        await minutos(c, T - 90 * MIN, T, 100, 40, CONTADO)
        for k in range(cortos):
            await corto(c, T - (10 + k) * MIN, segundos, venue=venue)
        v = await rango._ventana(c, S, W, T - 90 * MIN, T)
        pruebas = {p["prueba"]: p for p in rango._pruebas(v, v)}
    assert v["minutos_spot"] == 180
    assert (v["cvd_spot_usd"], v["ballena_spot_usd"]) == ((180 * 60.0, 0.0) if cifra else (None, None))
    p = pruebas["cvd_spot"]
    assert p["vota"] == ("alcista" if cifra else None) and (p["cifra"] == "N/D") is not cifra
    if not cifra:
        assert "no se oyo entero" in p["dice"] and "de 90" in p["no_vota_porque"] and "sin minutos" not in pruebas["ballena_spot"]["dice"]


@pytest.mark.parametrize(("faltan", "cifra"), [(3, True), (4, True), (7, False)])
async def test_rango_hasta_ahora_no_pide_los_minutos_que_aun_no_se_han_escrito(faltan, cifra):
    """El minuto llega a la tabla a los 185 s: una ventana viva de una hora no se queda sin cifra por eso, y por un corte de verdad si."""
    async with mercado() as c:
        ahora = datetime.now(UTC)
        fin = ahora.replace(second=0, microsecond=0) - faltan * MIN + MIN
        await c.execute("CREATE TEMP TABLE funding_rate (LIKE public.funding_rate INCLUDING ALL); CREATE TEMP TABLE liquidations (LIKE public.liquidations INCLUDING ALL)")
        await minutos(c, fin - 90 * MIN, fin, 100, 40, CONTADO)
        v = await rango._ventana(c, S, W, ahora - 60 * MIN, ahora)
    assert (v["cvd_spot_usd"] is not None) is cifra, (v, v.oidos_s, v.pedidos_s)


# ---------------------------------------------------------------- 3 · el seguimiento del bot
def _filas(segundos, x=1000.0):
    return [(100, "binance", x, 300), (100, "bybit", x, segundos), (100, "combined", 2 * x, segundos)]


@pytest.mark.parametrize(("segundos", "hay"), [(300, True), (294, True), (293, False), (60, False), (0, False), (None, False)])
def test_bot_un_bloque_a_medias_no_es_un_bloque(segundos, hay):
    assert seg._por_bloque(_filas(segundos)) == ({100: 2000.0} if hay else {})


def test_bot_sin_el_total_no_se_sabe_si_se_oyo_a_las_dos():
    assert seg._por_bloque(_filas(300)[:2]) == {}


@pytest.mark.parametrize("segundos", [20, None])
async def test_bot_las_dos_consultas_traen_los_segundos_del_bloque(segundos):
    async with mercado() as c:
        ini = datetime(2026, 9, 2, 12, tzinfo=UTC)
        m = int(ini.timestamp() // 60)
        for pata, sql, simbolo in ((CONTADO, seg.SQL_FLUJO_CONT, W), (FUTUROS, seg.SQL_FLUJO_PERP, S)):
            await minutos(c, ini, ini + 10 * MIN, 100, 40, pata)
            await corto(c, ini + 6 * MIN, segundos, f"{pata[0]}_trades_agg", "bybit")
            assert seg._por_bloque(await c.fetch(sql, simbolo, m, m + 10)) == {m: 600.0}


def test_bot_la_vara_es_la_de_la_web():
    assert seg.COBERTURA_MINIMA == metrics.COBERTURA_MINIMA


# ---------------------------------------------------------------- 4 · el CVD de 4 h de las barreras
@pytest.mark.parametrize(("cortos", "sabido"), [(0, True), (4, True), (5, False), (120, False)])
async def test_barreras_un_giro_sin_su_flujo_oido_no_dice_si_se_absorbio(cortos, sabido):
    """240 minutos: con 4 sin oir hay el 98,3 %; con 5, el 97,9 %."""
    async with mercado() as c:
        await minutos(c, T - timedelta(hours=8), T, 100, 40, CONTADO)
        for k in range(cortos):
            await corto(c, T - (100 + k) * MIN, 0)
        barras = [{"bucket": T - timedelta(hours=h), "high": 1.0, "low": 1.0, "close": 1.0, "volume_usd": 1.0} for h in (8, 4)] * 60
        vistas = []
        await c.execute("CREATE TEMP TABLE daily_session_agg (LIKE public.daily_session_agg INCLUDING ALL)")
        with (mock.patch.object(scalp_logic, "_resample_highs_lows", return_value=barras),
              mock.patch.object(scalp_logic, "price_barrier_read", lambda _d, b, *_: vistas.append(b) or {})):
            await scalp_logic.price_barriers(c, S)
    por_hora = {b["bucket"]: b["cvd_spot_usd"] for b in vistas[0]}
    assert por_hora == {T - timedelta(hours=8): 240 * 60.0, T - timedelta(hours=4): 240 * 60.0 if sabido else None}


# ---------------------------------------------------------------- 5 · los puestos por volumen
@pytest.mark.parametrize(("segundos", "mide"), [(60, True), (59, True), (58, False), (None, False)])
async def test_el_volumen_de_un_minuto_corto_no_dice_que_era_flojo(segundos, mide):
    """El minuto que le falta a las velas se pesa con su contado: si ese se oyo a medias, vale como si faltara en las dos (el mas fuerte)."""
    async with mercado() as c:
        await minutos(c, T, T + 60 * MIN, 100, 40, CONTADO)
        await c.execute("UPDATE spot_trades_agg SET buy_vol_usd=900 WHERE ts=$1", T + 30 * MIN)
        await corto(c, T + 5 * MIN, segundos)
        sesion = {"donde": {"spot_trades": set(), "ohlcv_1min": {T + 5 * MIN}}, "sesion": T.date()}
        v, = await metrics._volumenes(c, S, W, [sesion])
    assert v["ohlcv_1min", T + 5 * MIN] == ((140.0, 2) if mide else (940.0, None))

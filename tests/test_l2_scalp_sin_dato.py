"""L2 · senal de scalp sin dato inventado (Z3-02, Z3-03, Z3-06).

- Sin volumen de futuros no hay flujo normalizado: la divergencia spot-futuros es None y sale
  del peso (antes valia spot/2 y votaba).
- La ventana de 3 min cuenta sus cubos de 5 s: por debajo de SCALP_VENTANA_3M_CUBOS_MIN,
  movimiento y absorcion son None (antes una sola fila daba movimiento 0 y absorcion).
- El precio del resumen solo toma el realtime de futuros si esa pata esta fresca (antes un
  precio de 90 s invertia el voto del VWAP).
- Con la pata combinada de futuros caida la senal no es accionable y el motivo lo dice.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import asyncpg
import httpx
import pytest

from app import api, scalp_collector
from app.bot import servicio as bot_servicio
from app.config import SCALP_VENTANA_3M_CUBOS_MIN
from app.metrics import current_nyse_start
from app.scalp_logic import compute_scalp_summary, scalp_context
from app.signal_ledger import classify_signal_observation, select_reference_price
from app.signal_replay import SCALP_SIGNAL_LOGIC_VERSION, replay_signal_observation

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
SIMBOLO = "BTCUSDT_PERP.A"
CUBO = timedelta(seconds=5)


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


async def _esquema() -> tuple[asyncpg.Connection, str]:
    nombre = f"l2_scalp_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(_dsn())
    await conn.execute(f'CREATE SCHEMA "{nombre}"')
    await conn.execute(f'SET search_path TO "{nombre}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    return conn, nombre


async def _borra(conn: asyncpg.Connection, nombre: str) -> None:
    await conn.execute("SET search_path TO public")
    await conn.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
    await conn.close()


async def _corte(conn: asyncpg.Connection) -> tuple[datetime, datetime]:
    """(corte, base): base = el cubo de 5 s que contiene el corte; el corte cae 3 s despues.

    El cubo `base` sigue abierto en el corte (su ultimo evento llega a base+4 s > corte).
    Si la sesion NYSE acaba de empezar, el corte retrocede para que las velas caigan dentro.
    """
    ahora = await conn.fetchval("SELECT clock_timestamp()")
    if ahora - current_nyse_start(ahora) < timedelta(minutes=10):
        ahora -= timedelta(minutes=15)
    base = datetime.fromtimestamp(int(ahora.timestamp()) // 5 * 5, UTC) - CUBO
    return base + timedelta(seconds=3), base


async def _futuros(
    conn: asyncpg.Connection,
    ts: datetime,
    *,
    px: float = 100.0,
    compra: float = 60.0,
    venta: float = 40.0,
    evento: datetime | None = None,
) -> None:
    evento_ms = int(((evento or ts + timedelta(seconds=4))).timestamp() * 1000)
    await conn.execute(
        """
        INSERT INTO futures_trades_realtime(
          ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,
          large_buy_usd,large_sell_usd,trade_count,last_px,last_event_ms
        ) VALUES($1,$2,'combined',2,$3,$4,0,0,1,$5,$6)
        """,
        ts, SIMBOLO, compra, venta, px, evento_ms,
    )


async def _spot(conn: asyncpg.Connection, ts: datetime, *, compra: float, venta: float) -> None:
    evento_ms = int((ts + timedelta(seconds=4)).timestamp() * 1000)
    await conn.execute(
        """
        INSERT INTO spot_trades_realtime(
          ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,
          inst_buy_usd,inst_sell_usd,trade_count,last_px,last_event_ms
        ) VALUES($1,'BTC','combined',2,$2,$3,0,0,1,100,$4)
        """,
        ts, compra, venta, evento_ms,
    )


async def _libro(conn: asyncpg.Connection, ts: datetime, imbalance_l5: float) -> None:
    await conn.execute(
        """
        INSERT INTO orderbook_snapshot(
          ts,symbol,exchange,venue_count,bid_px,ask_px,mid_px,spread_bps,imbalance_l5
        ) VALUES($1,$2,'combined',2,99.99,100.01,100,2,$3)
        """,
        ts, SIMBOLO, imbalance_l5,
    )


async def _velas(conn: asyncpg.Connection, corte: datetime, cierres: list[float]) -> None:
    minuto = corte.replace(second=0, microsecond=0)
    for i, cierre in enumerate(cierres):
        await conn.execute(
            """
            INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
            VALUES($1,$2,'1min',$3,$3,$3,$3,10,5,1,1)
            """,
            minuto - timedelta(minutes=len(cierres) - i), SIMBOLO, cierre,
        )


def _ctx_puro(**cambios: object) -> dict[str, object]:
    """Contexto sin base: futuros, spot, libro, ventana de 3 min y VWAP medidos, todo alcista."""
    ahora_ms = datetime(2026, 12, 20, 12, 0, tzinfo=UTC).timestamp() * 1000
    ctx: dict[str, object] = {
        "now_ms": ahora_ms,
        "fut_event_ms": ahora_ms - 5_000,
        "fut_price": 100.2,
        "price": 100.2,
        "fut_delta_1m": 600.0, "fut_volume_1m": 1_000.0,
        "fut_delta_3m": 900.0, "fut_volume_3m": 3_000.0,
        "spot_delta_3m": 400.0, "spot_volume_3m": 500.0,
        "first_px_3m": 100.0, "last_px_3m": 100.2, "fut_buckets_3m": 36,
        "imbalance_l5": 0.9, "book_status": "ok", "spread_bps": 1.0,
        "session_vwap": 100.0,
    }
    ctx.update(cambios)
    return ctx


# ---------------- (a) regresion: las tres pruebas de reproduccion ----------------


def test_z3_02_divergencia_exige_las_dos_patas() -> None:
    # Libro (20), OI (10) y VWAP (5). No hay operaciones de futuros en 3 min.
    ctx = dict(book_status="ok", imbalance_l5=0.75,
               oi_start=100, oi_now=100, oi_px_start=10, oi_px_now=10, oi_window_status="complete",
               first_px_15m=100, last_px_15m=100, bars_15m=15,
               price=100, session_vwap=100, spot_delta_3m=800, spot_volume_3m=1000,
               fut_delta_3m=None, fut_volume_3m=None)
    control = compute_scalp_summary(dict(ctx, spot_delta_3m=None, spot_volume_3m=None))
    assert control["evidence_coverage_pct"] == 35
    s = compute_scalp_summary(ctx)
    assert s["diff_3m"] is None
    assert (s["spot_fut_divergence_norm"], s["evidence_coverage_pct"],
            s["state"], classify_signal_observation(s)) == (
        None, 35, "Sin datos suficientes", ("not_evaluable", "unavailable", False)
    )


@pytest.mark.asyncio
async def test_z3_03_un_solo_precio_no_mide_absorcion_en_tres_minutos() -> None:
    conn, esquema = await _esquema()
    try:
        corte, base = await _corte(conn)
        # Tras un hueco llega un unico cubo: compras 750, ventas 250, ultimo precio 100.
        await _futuros(conn, base - CUBO, compra=750, venta=250)
        await _libro(conn, corte - timedelta(seconds=1), 0.1)
        ctx = await scalp_context(conn, SIMBOLO, as_of=corte)
    finally:
        await _borra(conn, esquema)
    s = compute_scalp_summary(ctx)
    assert s["book_status"] == "ok"
    assert (s["price_move_3m_pct"], s["absorption"], s["state"]) == (
        None, "No evaluable", "Sin datos suficientes"
    )
    assert s["fut_buckets_3m"] == 1


@pytest.mark.asyncio
async def test_z3_06_un_precio_caducado_no_invierte_el_voto_del_vwap() -> None:
    conn, esquema = await _esquema()
    try:
        corte, _ = await _corte(conn)
        await _velas(conn, corte, [100, 100, 100, 101])
        viejo = corte - timedelta(seconds=90)
        await _futuros(conn, viejo, px=99, compra=50, venta=50, evento=viejo)
        ctx = await scalp_context(conn, SIMBOLO, as_of=corte)
    finally:
        await _borra(conn, esquema)
    s = compute_scalp_summary(ctx)
    assert s["basis_detail"]["fut_age_seconds"] == 90
    assert select_reference_price(ctx, s)[0] == 101
    assert s["session_vwap"] == pytest.approx(100.25)
    # El unico precio reciente esta por encima del VWAP: el voto no puede salir negativo.
    assert s["vwap_dist_pct"] == pytest.approx((101 - 100.25) / 100.25 * 100)
    assert ctx["price"] == 101


# ---------------- (b) ausente: pata de futuros caida con el spot vivo ----------------


@pytest.mark.asyncio
async def test_pata_de_futuros_caida_tres_minutos_con_spot_vivo_no_es_accionable() -> None:
    conn, esquema = await _esquema()
    try:
        corte, base = await _corte(conn)
        # Futuros: cubos hasta 3 min y 5 s antes del corte, luego nada. Spot y libro vivos.
        for k in range(38, 120):
            await _futuros(conn, base - k * CUBO, compra=90, venta=10)
        for k in range(1, 37):
            await _spot(conn, base - k * CUBO, compra=25, venta=3)
        await _libro(conn, corte - timedelta(seconds=1), 0.75)
        await _velas(conn, corte, [100, 100, 100, 100])
        ctx = await scalp_context(conn, SIMBOLO, as_of=corte)
    finally:
        await _borra(conn, esquema)
    s = compute_scalp_summary(ctx)
    assert ctx["fut_volume_3m"] is None and ctx["spot_volume_3m"] > 0
    assert s["fut_leg_status"] == "caida"
    assert (s["spot_fut_divergence_norm"], s["diff_3m"], s["absorption"]) == (
        None, None, "No evaluable"
    )
    assert {"fut_delta", "spot_fut_divergence", "absorption"} <= set(s["missing_components"])
    assert s["state"] == "Sin datos suficientes"
    assert s["reason"].startswith("pata de futuros caida, ")
    assert classify_signal_observation(s) == ("not_evaluable", "unavailable", False)


def test_pata_de_futuros_vieja_no_es_accionable_aunque_la_cobertura_pase() -> None:
    vivo = compute_scalp_summary(_ctx_puro())
    assert vivo["fut_leg_status"] == "ok"
    assert classify_signal_observation(vivo)[2] is True
    # Ultima operacion de futuros hace 40 s (limite 30): el resto sigue igual de medido.
    ctx = _ctx_puro()
    ctx["fut_event_ms"] = float(ctx["now_ms"]) - 40_000  # type: ignore[arg-type]
    viejo = compute_scalp_summary(ctx)
    assert viejo["evidence_coverage_pct"] >= 50
    assert viejo["fut_leg_status"] == "caida"
    assert viejo["state"] == "Sin datos suficientes"
    assert viejo["reason"].startswith("pata de futuros caida, ")
    assert classify_signal_observation(viejo) == ("not_evaluable", "unavailable", False)


# ---------------- (c) tardio y (d) borde: cobertura de la ventana de 3 min ----------------


async def _ventana(cubos_recientes: int, *, hueco_antes: bool) -> dict[str, Any]:
    """`cubos_recientes` cubos de 5 s cerrados hasta el corte, precio subiendo 0,01 por cubo."""
    conn, esquema = await _esquema()
    try:
        corte, base = await _corte(conn)
        if hueco_antes:
            # Pata viva hasta hace 10 min y luego reconexion: el hueco cae fuera de la ventana.
            for k in range(120, 160):
                await _futuros(conn, base - k * CUBO, px=99.0)
        for k in range(1, cubos_recientes + 1):
            await _futuros(conn, base - k * CUBO, px=100 + 0.01 * (cubos_recientes - k),
                           compra=90, venta=10)
        await _libro(conn, corte - timedelta(seconds=1), 0.5)
        return await scalp_context(conn, SIMBOLO, as_of=corte)
    finally:
        await _borra(conn, esquema)


@pytest.mark.asyncio
@pytest.mark.parametrize("cubos", [1, 2, 6])
async def test_tras_una_reconexion_los_primeros_cubos_no_dan_absorcion(cubos: int) -> None:
    ctx = await _ventana(cubos, hueco_antes=True)
    s = compute_scalp_summary(ctx)
    assert s["fut_buckets_3m"] == cubos
    assert s["fut_leg_status"] == "ok"
    assert (s["price_move_3m_pct"], s["absorption"]) == (None, "No evaluable")
    assert "absorption" in s["missing_components"]


@pytest.mark.asyncio
async def test_cobertura_justo_en_el_minimo_mide_y_uno_menos_no() -> None:
    assert SCALP_VENTANA_3M_CUBOS_MIN == 24
    ctx = await _ventana(SCALP_VENTANA_3M_CUBOS_MIN, hueco_antes=False)
    justo = compute_scalp_summary(ctx)
    assert justo["fut_buckets_3m"] == 24
    assert justo["price_move_3m_pct"] == pytest.approx((100.23 - 100) / 100 * 100)
    # CAP-3: el precio se mide, pero 24 cubos de 36 sin un total que diga el resto no son la suma de la ventana: no hay flujo que juzgar
    assert (justo["fut_delta_3m"], justo["absorption"]) == (None, "No evaluable")
    con_suma = compute_scalp_summary({**ctx, "fut_delta_3m": 24 * 80.0, "fut_volume_3m": 24 * 100.0})
    assert con_suma["absorption"] != "No evaluable"
    assert "absorption" not in con_suma["missing_components"]
    falta = compute_scalp_summary(await _ventana(SCALP_VENTANA_3M_CUBOS_MIN - 1, hueco_antes=False))
    assert falta["fut_buckets_3m"] == 23
    assert (falta["price_move_3m_pct"], falta["absorption"]) == (None, "No evaluable")


# ---------------- (e) mirada adelante: el corte de last_event_ms se mantiene ----------------


@pytest.mark.asyncio
async def test_el_cubo_abierto_y_el_futuro_no_cuentan_como_cobertura() -> None:
    conn, esquema = await _esquema()
    try:
        corte, base = await _corte(conn)
        for k in range(1, SCALP_VENTANA_3M_CUBOS_MIN):
            await _futuros(conn, base - k * CUBO, px=100.0)
        # El cubo abierto (ts <= corte, ultimo evento corte+1 s) y uno posterior al corte.
        await _futuros(conn, base, px=150.0)
        await _futuros(conn, base + CUBO, px=150.0)
        ctx = await scalp_context(conn, SIMBOLO, as_of=corte)
    finally:
        await _borra(conn, esquema)
    s = compute_scalp_summary(ctx)
    assert ctx["fut_buckets_3m"] == SCALP_VENTANA_3M_CUBOS_MIN - 1
    assert ctx["last_px_3m"] == 100.0 and ctx["fut_price"] == 100.0 and ctx["price"] == 100.0
    assert (s["price_move_3m_pct"], s["absorption"]) == (None, "No evaluable")


# ---------------- (f) consumidores con los campos en None ----------------


async def _planta_pata_caida(conn: asyncpg.Connection) -> None:
    """Futuros callados desde hace 3 min y 10 s; spot, libro y velas vivos (reloj de la base)."""
    ahora = await conn.fetchval("SELECT clock_timestamp()")
    base = datetime.fromtimestamp(int(ahora.timestamp()) // 5 * 5, UTC) - CUBO
    for k in range(38, 120):
        await _futuros(conn, base - k * CUBO, compra=90, venta=10)
    for k in range(1, 37):
        await _spot(conn, base - k * CUBO, compra=25, venta=3)
    await _libro(conn, ahora, 0.75)
    await _velas(conn, ahora, [100, 100, 100, 100])


@pytest.mark.asyncio
async def test_colector_ledger_y_repeticion_con_la_pata_caida(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    conn, esquema = await _esquema()
    try:
        await _planta_pata_caida(conn)
        vueltas = {"n": 0}

        class _Fin(Exception):
            pass

        async def _duerme(_segundos: float) -> None:
            vueltas["n"] += 1
            if vueltas["n"] > 1:
                raise _Fin

        class _Pool:
            def acquire(self) -> Any:
                class _Ctx:
                    async def __aenter__(self) -> asyncpg.Connection:
                        return conn

                    async def __aexit__(self, *_exc: object) -> bool:
                        return False

                return _Ctx()

        monkeypatch.setattr(scalp_collector, "asyncio", SimpleNamespace(sleep=_duerme))
        monkeypatch.setattr(scalp_collector, "ACTIVE_SYMBOLS", (SIMBOLO,))
        monkeypatch.setattr(scalp_collector, "owns_global_cleanup", lambda _i: False)
        caplog.set_level(logging.ERROR)
        with pytest.raises(_Fin):
            await scalp_collector.persist_scalp_signals(_Pool())  # type: ignore[arg-type]
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR], caplog.text

        foto = await conn.fetchrow(
            "SELECT state,reason,spot_fut_divergence_norm,diff_3m,absorption "
            "FROM scalp_signal_snapshot WHERE symbol=$1", SIMBOLO)
        assert foto["state"] == "Sin datos suficientes"
        assert foto["reason"].startswith("pata de futuros caida, ")
        assert (foto["spot_fut_divergence_norm"], foto["diff_3m"], foto["absorption"]) == (
            None, None, "No evaluable")
        obs = await conn.fetchrow(
            "SELECT o.observation_id,o.logic_version,o.actionable,o.evidence,f.context "
            "FROM signal_observation o JOIN signal_replay_frame f USING(observation_id) "
            "WHERE o.symbol=$1", SIMBOLO)
        assert obs["logic_version"] == SCALP_SIGNAL_LOGIC_VERSION == "scalp-summary-v3"
        assert obs["actionable"] is False
        evidencia, marco = json.loads(obs["evidence"]), json.loads(obs["context"])
        assert evidencia["spot_fut_divergence_norm"] is None
        assert evidencia["fut_leg_status"] == "caida"
        # El marco congela el volumen de 3 min y los cubos: de ahi sale la lista de afectadas.
        assert marco["fut_volume_3m"] is None and marco["fut_buckets_3m"] == 0
        repeticion = await replay_signal_observation(conn, obs["observation_id"])
        assert repeticion.evidence_match is True
    finally:
        await _borra(conn, esquema)


@pytest.mark.asyncio
async def test_rutas_y_bot_con_la_pata_caida(monkeypatch: pytest.MonkeyPatch) -> None:
    conn, esquema = await _esquema()
    pool = None
    try:
        await _planta_pata_caida(conn)
        pool = await asyncpg.create_pool(
            _dsn(), min_size=1, max_size=4,
            server_settings={"search_path": f'"{esquema}",public', "TimeZone": "UTC"},
        )
        monkeypatch.setattr(api, "SETTINGS",
                            SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
        monkeypatch.setattr(api.app.state, "pool", pool, raising=False)
        respuestas: dict[str, Any] = {}
        transporte = httpx.ASGITransport(app=api.app)
        async with httpx.AsyncClient(transport=transporte, base_url="http://localhost") as c:
            for ruta in ("scalp/summary", "desk/state", "ai/context"):
                r = await c.get(f"/api/{ruta}", params={"symbol": SIMBOLO},
                                headers={"X-Internal-Token": "t"})
                assert r.status_code == 200, (ruta, r.text[:500])
                respuestas[ruta] = r.json()
    finally:
        if pool is not None:
            await pool.close()
        await _borra(conn, esquema)
    resumen = respuestas["scalp/summary"]
    assert resumen["fut_leg_status"] == "caida"
    assert resumen["spot_fut_divergence_norm"] is None
    assert resumen["state"] == "Sin datos suficientes"
    assert respuestas["desk/state"]["components"]["scalp"]["state"] == "Sin datos suficientes"
    sobre = respuestas["ai/context"]
    assert sobre["scalp"]["state"] == "Sin datos suficientes"
    # El bot recorta el sobre a los bloques de su tarea y lo serializa: sin excepcion.
    for tarea in bot_servicio.BLOQUES:
        texto = bot_servicio.mensaje(tarea, dec={}, ctx=sobre)
        assert '"scalp":' in texto


# ---------------- L2-R1 · fut_price de la salida pasa la misma puerta de edad ----------------


async def _rutas_con_futuros(desde_cubo: int) -> dict[str, Any]:
    """Futuros con volumen en 3 min cuyo ultimo evento cae ~desde_cubo*5 s antes del reloj."""
    conn, esquema = await _esquema()
    pool = None
    try:
        ahora = await conn.fetchval("SELECT clock_timestamp()")
        base = datetime.fromtimestamp(int(ahora.timestamp()) // 5 * 5, UTC) - CUBO
        for k in range(desde_cubo, desde_cubo + 30):
            await _futuros(conn, base - k * CUBO, px=100.0)
        await _libro(conn, ahora, 0.2)
        await _velas(conn, ahora, [99, 99, 99, 99])
        pool = await asyncpg.create_pool(
            _dsn(), min_size=1, max_size=4,
            server_settings={"search_path": f'"{esquema}",public', "TimeZone": "UTC"},
        )
        respuestas: dict[str, Any] = {}
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(api, "SETTINGS",
                       SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
            mp.setattr(api.app.state, "pool", pool, raising=False)
            transporte = httpx.ASGITransport(app=api.app)
            async with httpx.AsyncClient(transport=transporte, base_url="http://localhost") as c:
                for ruta in ("scalp/summary", "scalp/execution-cost"):
                    r = await c.get(f"/api/{ruta}", params={"symbol": SIMBOLO},
                                    headers={"X-Internal-Token": "t"})
                    assert r.status_code == 200, (ruta, r.text[:500])
                    respuestas[ruta] = r.json()
        return respuestas
    finally:
        if pool is not None:
            await pool.close()
        await _borra(conn, esquema)


@pytest.mark.asyncio
async def test_l2r1_fut_price_viejo_es_none_y_execution_cost_no_lo_usa_de_entrada() -> None:
    # Ultimo evento de futuros hace >= 36 s (limite 30), con volumen dentro de los 3 min.
    viejo = await _rutas_con_futuros(9)
    assert viejo["scalp/summary"]["fut_leg_status"] == "caida"
    assert viejo["scalp/summary"]["fut_price"] is None
    evaluacion = viejo["scalp/execution-cost"]["assessment"]
    assert evaluacion["inputs"]["entry"] is None
    assert "entrada" in evaluacion["missing_inputs"]
    assert evaluacion["status"] == "SIN EVALUAR"

    # Pata fresca: el precio realtime sale y es la entrada por defecto, como antes.
    fresco = await _rutas_con_futuros(1)
    assert fresco["scalp/summary"]["fut_leg_status"] == "ok"
    assert fresco["scalp/summary"]["fut_price"] == 100.0
    evaluacion = fresco["scalp/execution-cost"]["assessment"]
    assert evaluacion["inputs"]["entry"] == 100.0
    assert "entrada" not in evaluacion["missing_inputs"]


def test_l2r1_fut_price_de_la_salida_con_la_puerta_de_edad() -> None:
    assert compute_scalp_summary(_ctx_puro())["fut_price"] == 100.2
    ctx = _ctx_puro()
    ctx["fut_event_ms"] = float(ctx["now_ms"]) - 40_000  # type: ignore[arg-type]
    assert compute_scalp_summary(ctx)["fut_price"] is None

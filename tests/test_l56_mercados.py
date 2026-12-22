"""L56 · Z3-18: entrada, salida y referencia de una simulacion de ejecucion salen del MISMO mercado.

Solo se guarda el cierre de Binance: Bybit no tiene neto («sin cierre del mismo mercado»). La diferencia entre
mercados se publica aparte y no entra en ningun resultado."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_signal_execution_postgres import (
    _connect_schema,
    _curve,
    _drop_schema,
    _insert_evaluated_outcome,
    _insert_frame,
    _insert_manual_observation,
    _insert_snapshot,
    _quarter_hour_anchor,
    _schema_name,
)

from app import signal_execution as ex
from app import signal_walk_forward as wf

T = datetime(2026, 9, 1, 12, tzinfo=UTC)
COSTE = 1.0  # medio diferencial de 0,01 sobre 100: un punto basico por lado


def _libro(mercado: str, medio: float, *, ts: datetime = T, medio_dif: float = 0.01) -> dict:
    libro = ex.execution_snapshot_record(exchange=mercado, observed_at=T, row=dict(
        ts=ts, levels=1, bids=[[medio - medio_dif, 1e6]], asks=[[medio + medio_dif, 1e6]]))
    assert libro["status"] == ("valid" if ts == T else "stale")
    return libro


def _solo_costes(libro: dict, direccion: str) -> float:
    compra, venta = libro["best_ask_px"], libro["best_bid_px"]
    return ((venta / compra - 1.0) if direccion == "long" else (venta - compra) / venta) * 10_000.0


def _fila(direccion: str, *, referencia: float, cierre: float | None, i: int = 1) -> dict:
    signo = 1.0 if direccion == "long" else -1.0
    bruto = None if cierre is None else signo * (cierre / referencia - 1.0) * 100.0
    return dict(observation_id=i, symbol="BTC", direction=direccion, actionable=True, usable=True, status="evaluated",
                horizon_minutes=1, observed_minute=T + timedelta(minutes=i), reference_price=referencia,
                end_price=cierre, directional_return_pct=bruto)


def _mide(fila: dict, libro: dict, comision: float | None = None) -> dict:
    return wf._execution_measure(fila, libro, size_usd=1000.0, fee_bps_per_side=comision)


# --- dos mercados quietos con una diferencia constante -------------------------------------------------------


@pytest.mark.parametrize("direccion", ["long", "short"])
@pytest.mark.parametrize("bybit", [99.90, 99.99, 100.0, 100.01, 100.10])
@pytest.mark.parametrize("referencia_de", ["binance", "bybit"])
def test_dos_mercados_quietos_el_neto_son_solo_los_costes(direccion, bybit, referencia_de):
    libros = {"binance": _libro("binance", 100.0), "bybit": _libro("bybit", bybit)}
    # La referencia de la senal es el ultimo cruce de cualquiera de los dos; el cierre guardado, el de Binance.
    fila = _fila(direccion, referencia={"binance": 100.0, "bybit": bybit}[referencia_de], cierre=100.0)

    propio = _mide(fila, libros["binance"], 5.0)
    neto = _solo_costes(libros["binance"], direccion)
    assert -2.01 < neto < -1.99
    assert propio["symmetric_market_net_bps"] == pytest.approx(neto, abs=1e-3)
    assert propio["modeled_net_after_fees_bps"] == pytest.approx(neto - 10.0, abs=1e-3)
    assert propio["entry_only_market_net_bps"] == pytest.approx(-COSTE, abs=1e-3)

    ajeno = _mide(fila, libros["bybit"], 5.0)
    for campo in ("symmetric_market_net_bps", "entry_only_market_net_bps", "modeled_net_after_fees_bps"):
        assert ajeno[campo] is None, campo
    # Lo que si es suyo se mide: su coste de entrada, contra su propio punto medio y sin la diferencia dentro.
    for medida in (propio, ajeno):
        assert medida["cost_evaluable"] is True
        assert medida["entry_market_cost_bps"] == pytest.approx(COSTE, abs=2e-3)
        assert medida["entry_implementation_shortfall_bps"] == medida["entry_market_cost_bps"]

    assert ex.cross_market_difference_bps(libros, "binance") is None
    assert ex.cross_market_difference_bps(libros, "bybit") == pytest.approx((bybit / 100.0 - 1.0) * 1e4, abs=1e-9)


@pytest.mark.parametrize("direccion,signo", [("long", 1), ("short", -1)])
def test_un_paso_de_precio_en_el_mercado_propio_si_entra_en_el_neto(direccion, signo):
    libro = _libro("binance", 100.0)
    quieto, sube, baja = (
        _mide(_fila(direccion, referencia=100.0, cierre=c), libro)["symmetric_market_net_bps"]
        for c in (100.0, 100.01, 99.99))
    assert (sube - quieto) * signo == pytest.approx(1.0, abs=1e-3)
    assert (baja - quieto) * signo == pytest.approx(-1.0, abs=1e-3)


def test_lo_que_falta_no_es_cero():
    binance, bybit = _libro("binance", 100.0), _libro("bybit", 99.9)
    viejo = _libro("binance", 100.0, ts=T - timedelta(hours=1))
    assert ex.cross_market_difference_bps({"bybit": bybit}, "bybit") is None
    assert ex.cross_market_difference_bps({"binance": viejo, "bybit": bybit}, "bybit") is None
    assert ex.cross_market_difference_bps({"binance": binance}, "bybit") is None
    sin_cierre = _mide(_fila("long", referencia=100.0, cierre=None), binance, 5.0)
    assert sin_cierre["symmetric_market_net_bps"] is None and sin_cierre["modeled_net_after_fees_bps"] is None
    sin_nombre = _mide(_fila("long", referencia=100.0, cierre=100.0), {**binance, "exchange": None})
    assert sin_nombre["symmetric_market_net_bps"] is None  # sin saber el mercado no se sabe si es el mismo


# --- el veredicto de ejecucion del walk-forward --------------------------------------------------------------


def _vistas(filas: list[dict], libros: dict) -> dict:
    opciones = wf.WalkForwardManifestOptions(horizons=(1,), sizes_usd=(1000.0,), min_group_n=1,
                                             fee_bps_per_side=(("binance", 5.0), ("bybit", 5.0)))
    fotos = {f["observation_id"]: libros for f in filas}
    vistas = wf._build_execution_views(discovery_grid=filas, test_grid=filas, discovery_snapshots=fotos,
                                       test_snapshots=fotos, options=opciones, fold_state="ready_by_clock")
    return {v["exchange"]: v for v in vistas}


def test_la_diferencia_entre_mercados_no_da_un_veredicto_positivo():
    libros = {"binance": _libro("binance", 100.0), "bybit": _libro("bybit", 99.9)}
    v = _vistas([_fila("long", referencia=100.0, cierre=100.0, i=i) for i in (1, 2, 3)], libros)

    assert v["binance"]["label"] == "non_positive_after_market_cost_both"
    assert v["binance"]["positive_market_cost_oos_gate_passed"] is False
    assert v["binance"]["discovery"]["cross_market_difference_mean_bps"] is None

    bybit = v["bybit"]
    assert (bybit["label"], bybit["positive_market_cost_oos_gate_passed"]) == ("no_same_market_close", None)
    assert bybit["base_inconclusive_reason"] == "sin cierre del mismo mercado"
    assert bybit["net_expectancy_diff_bps"] is None
    for lado in ("discovery", "test"):
        d = bybit[lado]
        assert d["n_evaluated_actionable"] == 3 and d["n_cost_evaluable"] == 0 and d["meets_min_group_n"] is False
        assert d["symmetric_market_net_expectancy_bps"] is None and d["symmetric_market_net_hit_rate_pct"] is None
        assert d["modeled_net_after_fees_n"] == 0
        assert d["entry_market_cost_mean_bps"] == pytest.approx(COSTE, abs=2e-3)
        assert d["cross_market_difference_mean_bps"] == pytest.approx(-10.0, abs=1e-6)
    assert wf._count_execution_oos_gates([{"execution_views": {"m": list(v.values())}}]) == (0, 1, 1)


def test_un_binance_que_si_gana_conserva_su_veredicto():
    libros = {"binance": _libro("binance", 100.0), "bybit": _libro("bybit", 99.9)}
    v = _vistas([_fila("long", referencia=100.0, cierre=101.0, i=i) for i in (1, 2, 3)], libros)
    assert v["binance"]["label"] == "positive_market_cost_generalization_observed"
    assert v["binance"]["positive_market_cost_oos_gate_passed"] is True


# --- la consulta agregada (analyze_execution_costs.py) -------------------------------------------------------


def _curva_en(medio: float, coste: float) -> dict:
    curva = json.loads(json.dumps(_curve(buy_cost_bps=coste, sell_cost_bps=coste)))
    for pata in curva["1000"].values():
        pata["avg_price"] *= medio / 100.0
    return curva


@pytest.mark.asyncio
@pytest.mark.parametrize("direccion", ["long", "short"])
async def test_el_informe_de_costes_no_cruza_mercados(direccion):
    esquema = _schema_name()
    conn = await _connect_schema(esquema)
    try:
        ancla = _quarter_hour_anchor()
        for i in range(3):
            t = ancla + timedelta(minutes=i, seconds=30)
            obs = await _insert_manual_observation(
                conn, observed_at=t, direction=direccion, state="Long Momentum" if direccion == "long" else "Short Momentum")
            await _insert_frame(conn, obs, t)
            # Fuera de orden a proposito: en la segunda, Bybit se guarda antes que Binance.
            libros = [("binance", 100.0), ("bybit", 100.0 + 0.1 * (1 if direccion == "short" else -1))]
            for mercado, medio in libros if i != 1 else reversed(libros):
                await _insert_snapshot(conn, observation_id=obs, observed_at=t, exchange=mercado,
                                       curve=_curva_en(medio, {"binance": 2.0, "bybit": 3.0}[mercado]))
            await _insert_evaluated_outcome(conn, observation_id=obs, observed_at=t, directional_return_pct=0.0)

        opciones = ex.ExecutionCostOptions(
            horizons=(15,), sizes_usd=(1000.0,), sampling_modes=(ex.DENSE_PERIODIC,), min_group_n=3,
            fee_bps_per_side=(("binance", 5.0), ("bybit", 5.0)))
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            informe = await ex.build_execution_cost_report(conn, opciones)
        filas = informe["views"][ex.DENSE_PERIODIC]["execution_by_symbol_venue_size_horizon"]
        v = {f["exchange"]: f for f in filas}

        # Mercados quietos: el neto de Binance son sus costes, y el de Bybit (que antes salia a +4) no existe.
        assert v["binance"]["symmetric_market_net_expectancy_bps"] == pytest.approx(-4.0, abs=2e-3)
        assert v["binance"]["modeled_net_after_fees_expectancy_bps"] == pytest.approx(-14.0, abs=2e-3)
        assert v["binance"]["market_net_absent_reason"] is None
        assert v["binance"]["cross_market_difference_median_bps"] is None
        assert v["binance"]["meets_min_group_n"] is True and v["binance"]["fee_model_meets_min_group_n"] is True

        bybit = v["bybit"]
        assert bybit["market_net_absent_reason"] == "sin cierre del mismo mercado"
        for campo in ("entry_only_market_net_expectancy_bps", "symmetric_market_net_expectancy_bps",
                      "symmetric_market_net_hit_rate_pct", "modeled_net_after_fees_expectancy_bps",
                      "modeled_net_after_fees_hit_rate_pct", "gross_positive_survives_market_cost_pct",
                      "break_even_fee_per_side_median_bps"):
            assert bybit[campo] is None, campo
        assert bybit["modeled_net_after_fees_n"] == 0
        assert bybit["meets_min_group_n"] is False and bybit["fee_model_meets_min_group_n"] is False
        assert bybit["cost_evaluable_n"] == 3 and bybit["entry_market_cost_median_bps"] == pytest.approx(3.0)
        assert bybit["entry_implementation_shortfall_median_bps"] == pytest.approx(3.0)
        assert bybit["cross_market_difference_median_bps"] == pytest.approx(
            10.0 if direccion == "short" else -10.0, abs=1e-6)

        # Un informe anterior a la correccion se distingue por su version.
        assert (informe["report_version"], informe["execution_cost_model_version"]) == (2, 2)
        assert informe["execution_contract"]["round_trip_market_model"].startswith("symmetric_entry_book_same_market_v2")
    finally:
        await _drop_schema(conn, esquema)

"""L26 · Z3-12: lo que no se midio no pesa.

``trend_matrix`` dice «mixto» y ``passive_flow`` dice «neutral» tambien cuando no tienen ni un dato.
``compute_swing_score`` los leia como conflicto medido (15) y neutralidad medida (10): una base vacia
publicaba NEUTRAL con 25 % de evidencia. Ahora esas dos etiquetas pesan solo si algun marco o alguna
ventana de su bloque se midio; una neutralidad MEDIDA conserva su peso.
"""

from __future__ import annotations

import copy
import os
from datetime import UTC, datetime, timedelta
from itertools import combinations

import asyncpg
import pytest

from app import scalp_logic
from app.scalp_logic import compute_swing_score, passive_flow, swing_score, trend_matrix

SIMBOLO = "BTCUSDT_PERP.A"
CORTE = datetime(2026, 9, 1, 16, tzinfo=UTC)
PESOS = {
    "Estructura 1d/3d": 25,
    "Alineacion 4h/8h/1d": 15,
    "CVD spot de fondo": 20,
    "Manos silenciosas": 10,
    "Funding (posicionamiento)": 15,
    "CVD spot vs 1 anio": 10,
    "Fuerza relativa vs BTC": 5,
}
# Las formas EXACTAS que publican trend_matrix y passive_flow sin un solo dato.
MARCO_VACIO = {"structure": None, "cvd_diff": None, "cvd_spot": None, "flow_state": "sin_datos",
               "momentum_pct": None, "bias": "neutral", "votes_up": 0, "votes_down": 0}
VENTANA_VACIA = {"fut_delta_usd": None, "spot_delta_usd": None, "price_move_pct": None,
                 "absorption": "ninguna", "reading": "neutral", "coverage_status": "partial"}
VENTANA_MEDIDA = {"fut_delta_usd": 0, "spot_delta_usd": 0, "price_move_pct": 0.0,
                  "absorption": "ninguna", "reading": "neutral", "coverage_status": "complete"}


def _bloques(sin=(), estructura="mixed"):
    """Todo medido y todo NEUTRAL, salvo los componentes de `sin`, que no tienen dato."""
    def hay(nombre):
        return nombre not in sin

    e = estructura if hay("Estructura 1d/3d") else None
    marcos = {t: dict(MARCO_VACIO) for t in ("15m", "1h", "4h", "8h", "1d", "3d")}
    if hay("Alineacion 4h/8h/1d"):
        marcos["4h"].update(flow_state="una_pata_plana", momentum_pct=0.0)
    if hay("CVD spot de fondo"):
        marcos["3d"].update(cvd_spot=0, flow_state="cvd_spot_plano")
    metricas = []
    for clave, nombre in (("fr_avg", "Funding (posicionamiento)"),
                          ("cvd_spot_usd", "CVD spot vs 1 anio")):
        # La fila real trae la cifra y su percentil: PAN-1 mira las dos para votar.
        medido = hay(nombre)
        metricas.append({"key": clave, "percentile": 50.0 if medido else None, "value": 0.01 if medido else None})
    ventana = VENTANA_MEDIDA if hay("Manos silenciosas") else VENTANA_VACIA
    return {
        "structure_detail": {"horizons": {"1d": {"state": e}, "3d": {"state": e}}},
        "macro_context": {"metrics": metricas},
        "cross_asset": {"relative_strength_vs_base_pct": {
            "4h": 0.0 if hay("Fuerza relativa vs BTC") else None}},
        "passive_flow": {"summary": "neutral", "location": "en_valor", "horizons": {
            h: dict(ventana) for h in ("15m", "1h", "4h", "8h")}},
        "trend_matrix": {"medium_term_alignment": "mixto", "timeframes": marcos},
    }


def _estados(r):
    return {c["name"]: c["status"] for c in r["components"]}


# AUSENTE: cada componente solo, todas las parejas y todos a la vez -------------------------------
def test_todo_medido_y_neutral_conserva_todo_el_peso():
    r = compute_swing_score(_bloques())
    assert {c["name"]: c["weight"] for c in r["components"]} == PESOS
    assert (r["bias"], r["score"], r["evidence_coverage_pct"]) == ("NEUTRAL", 0, 100.0)


FALTAS = [f for n in (1, 2) for f in combinations(PESOS, n)]


@pytest.mark.parametrize("faltan", FALTAS, ids=" + ".join)
def test_lo_que_falta_no_pesa_y_lo_demas_si(faltan):
    r = compute_swing_score(_bloques(faltan))
    assert r["measured_weight"] == 100 - sum(PESOS[f] for f in faltan)
    assert r["evidence_coverage_pct"] == r["measured_weight"]
    assert {n for n, s in _estados(r).items() if s == "unavailable"} == set(faltan)
    assert (r["bias"], r["score"]) == ("NEUTRAL", 0)


def test_cada_componente_solo_pesa_lo_suyo():
    for nombre, peso in PESOS.items():
        r = compute_swing_score(_bloques([n for n in PESOS if n != nombre]))
        assert (r["bias"], r["measured_weight"]) == ("NEUTRAL", peso), nombre


def test_sin_nada_medido_es_sin_datos():
    r = compute_swing_score(_bloques(PESOS))
    assert (r["bias"], r["conviction"], r["evidence_coverage_pct"], r["measured_weight"]) == (
        "SIN_DATOS", "sin datos", 0, 0)
    assert r["conflicts"] == [] and set(_estados(r).values()) == {"unavailable"}
    assert r["score"] is None and r["neutral_share_pct"] is None  # L75: ni un 0 ni «100 % neutral» de lo que no se midio


# BORDE: la menor medicion que cuenta ---------------------------------------------------------------
@pytest.mark.parametrize("marco", ["4h", "8h", "1d"])
@pytest.mark.parametrize("dato", [{"structure": "mixed"}, {"flow_state": "una_pata_plana"},
                                  {"flow_state": "cvd_spot_plano"}, {"momentum_pct": 0.0}])
def test_un_solo_dato_de_un_marco_de_la_alineacion_basta(marco, dato):
    b = _bloques(PESOS)
    b["trend_matrix"]["timeframes"][marco].update(dato)
    r = compute_swing_score(b)
    assert _estados(r)["Alineacion 4h/8h/1d"] == "conflict" and r["measured_weight"] == 15


@pytest.mark.parametrize("marco", ["15m", "1h", "3d"])
def test_un_marco_ajeno_a_la_alineacion_no_la_mide(marco):
    b = _bloques(PESOS)
    b["trend_matrix"]["timeframes"][marco].update(structure="mixed", momentum_pct=0.0)
    assert compute_swing_score(b)["bias"] == "SIN_DATOS"


@pytest.mark.parametrize("falta", ["fut_delta_usd", "spot_delta_usd", "price_move_pct"])
def test_la_ventana_pasiva_pide_sus_tres_datos(falta):
    b = _bloques(PESOS)
    b["passive_flow"]["horizons"]["4h"] = dict(VENTANA_MEDIDA)
    assert compute_swing_score(b)["measured_weight"] == 10
    b["passive_flow"]["horizons"]["4h"][falta] = None
    assert compute_swing_score(b)["bias"] == "SIN_DATOS"


@pytest.mark.parametrize(
    ("absorcion", "sitio", "peso"),
    [("ventas", "en_valor", 10), ("ninguna", "s/d", 10), ("ventas", "s/d", 0)],
)
def test_una_absorcion_sin_area_de_valor_no_se_pudo_leer(absorcion, sitio, peso):
    b = _bloques(PESOS)
    b["passive_flow"].update(location=sitio, horizons={
        "1h": {**VENTANA_MEDIDA, "absorption": absorcion}})
    assert compute_swing_score(b)["measured_weight"] == peso


def test_las_etiquetas_con_direccion_no_cambian():
    b = _bloques(PESOS)
    b["trend_matrix"]["medium_term_alignment"] = "bajista"
    b["passive_flow"]["summary"] = "reacumulacion_silenciosa"
    r = compute_swing_score(b)
    assert (r["score"], r["measured_weight"]) == (-5, 25)


def test_es_pura():
    b = _bloques()
    copia = copy.deepcopy(b)
    compute_swing_score(b)
    assert b == copia


# CON LA BASE DE DATOS ------------------------------------------------------------------------------
@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)  # la base ya trae el esquema (conftest); todo se deshace al salir
    t = c.transaction()
    await t.start()
    try:
        await c.execute("DELETE FROM ohlcv")
        await c.execute("DELETE FROM daily_session_agg")
        yield c
    finally:
        await t.rollback()
        await c.close()


async def _velas(c, n, hasta=CORTE):
    await c.executemany(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
        "VALUES($1,$2,'1min',100,100,100,100,1,1,1,1)",
        [(hasta - timedelta(minutes=i + 1), SIMBOLO) for i in range(n)],
    )


# (a) REGRESION: la prueba original de Z3-12, con el esquema de verdad.
@pytest.mark.asyncio
async def test_a_sin_una_sola_fila_no_hay_cobertura_swing(conn):
    r = await swing_score(conn, SIMBOLO, as_of=CORTE)
    assert (r["bias"], r["evidence_coverage_pct"]) == ("SIN_DATOS", 0)
    # L75: la distincion viaja tambien en la respuesta de los dos bloques, no solo en el peso.
    assert (await trend_matrix(conn, SIMBOLO, CORTE))["medium_term_alignment"] is None
    assert (await passive_flow(conn, SIMBOLO, CORTE))["summary"] is None


@pytest.mark.asyncio
async def test_un_precio_plano_medido_si_pesa_y_el_flujo_ausente_no(conn):
    await _velas(conn, 9 * 60)
    r = await swing_score(conn, SIMBOLO, as_of=CORTE)
    assert (r["bias"], r["measured_weight"]) == ("NEUTRAL", 15)  # momentum 0 % de 4h y 8h, medido
    assert _estados(r)["Manos silenciosas"] == "unavailable"


@pytest.mark.asyncio
@pytest.mark.parametrize("completo", [True, False])
async def test_la_pasiva_neutral_pesa_solo_con_flujo_completo(conn, monkeypatch, completo):
    async def futuros(*_a):
        return {"complete": completo, "delta": 0.0, "volume": 10.0}

    async def spot(*_a):
        return {h: {"combined": {"complete": completo, "delta": 0.0, "volume": 10.0}}
                for h in ("15m", "1h", "4h", "8h")}

    monkeypatch.setattr(scalp_logic, "_realtime_flow", futuros)
    monkeypatch.setattr(scalp_logic, "spot_flow_windows", spot)
    await _velas(conn, 30)
    pf = await passive_flow(conn, SIMBOLO, CORTE)
    assert pf["summary"] == ("neutral" if completo else None)  # L75: sin flujo completo no hay lectura
    r = compute_swing_score({"passive_flow": pf})
    assert (r["bias"], r["measured_weight"]) == (("NEUTRAL", 10) if completo else ("SIN_DATOS", 0))

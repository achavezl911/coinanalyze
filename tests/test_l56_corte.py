"""L56 · Z3-01: al corte de un periodo cada resultado esta evaluado, aun es recuperable o quedo FUERA.

FUERA (vencio, pero su resultado no se conocia al corte) es definitivo: se cuenta, no bloquea el veredicto y el
resultado tardio no entra nunca. El corte no se mueve."""

import asyncio
import random
from datetime import UTC, datetime, timedelta

import pytest

from app import signal_walk_forward as wf
from app.signal_outcomes import MAX_OUTSIDE_CUTOFF_PCT, outside_cutoff_excess

CORTE = datetime(2026, 8, 20, 12, tzinfo=UTC)
SEG = timedelta(seconds=1)
MIN = timedelta(minutes=1)
DIA = timedelta(days=1)


def _opciones(version: int) -> wf.WalkForwardManifestOptions:
    # La especificacion 2 fija su logic_version; la 1 exige la viva.
    extra = {} if version == 1 else {"logic_version": wf.SPEC_V2_SUPPORTED_LOGIC_VERSION, "evidence_version": 6,
                                     "research_visibility_version": 1}
    opciones = wf.WalkForwardManifestOptions(
        spec_version=version, horizons=(1,), min_group_n=1, sampling_modes=(wf.DENSE_PERIODIC,),
        fee_bps_per_side=(("binance", 5.0), ("bybit", 5.0)), **extra)
    wf.validate_manifest_options(opciones)
    return opciones


def _fila(i: int, *, vence: datetime, conocido: datetime | None, retorno: float = 1.0) -> dict:
    """Un largo a un minuto; `conocido` = cuando se supo el resultado (None: sigue pendiente)."""
    final = conocido is not None
    t = vence - 44 * MIN
    return dict(
        observation_id=i, observed_at=t, observed_minute=t, symbol="BTC", state="Long Momentum", regime_label="r",
        horizon_minutes=1, outcome_version=1, window_end=vence - 42 * MIN, due_at=vence, outcome_created_at=t,
        status="evaluated" if final else "pending", actionable=True, direction="long", reference_price=100.0,
        directional_return_pct=retorno if final else None, mfe_pct=1.0 if final else None,
        mae_pct=0.0 if final else None, market_return_pct=retorno if final else None,
        end_price=100.0 + retorno if final else None, finalized_at=conocido, final_verified_visible_at=conocido)


class _Datos:
    def __init__(self, descubrimiento, prueba):
        self.descubrimiento, self.prueba = descubrimiento, prueba

    async def fetch(self, sql, *args):
        if "signal_outcome" not in sql:
            return []  # Las fotos de ejecucion: ninguna.
        return [dict(f) for f in (self.descubrimiento if args[1] == CORTE else self.prueba)]

    async def fetchrow(self, *_):
        return {}


def _evalua(descubrimiento, *, prueba=None, ahora=CORTE + 30 * DIA, version=2):
    periodo, = wf.compute_folds(discovery_start=CORTE - DIA, cutoff_at=CORTE, test_days=1, fold_count=1, horizons=(1,))
    if prueba is None:
        prueba = [_fila(9001, vence=CORTE + 60 * MIN, conocido=CORTE + 61 * MIN)]
    return asyncio.run(wf._evaluate_fold(
        _Datos(descubrimiento, prueba), fold=periodo, generated_at=ahora, options=_opciones(version)))


def _mezcla(dentro: int, fuera: int, *, tarde: float = 99.0) -> list[dict]:
    """`dentro` resultados sabidos antes del corte y `fuera` vencidos antes y sabidos una hora despues."""
    antes = CORTE - 60 * MIN
    return [_fila(i, vence=antes, conocido=antes + SEG) for i in range(1, dentro + 1)] + [
        _fila(1000 + i, vence=CORTE, conocido=CORTE + 60 * MIN, retorno=tarde) for i in range(fuera)]


def _celda(fold):
    fila, = fold["gross_views"][wf.DENSE_PERIODIC]["overall"]
    return fila


# --- el segundo del corte ------------------------------------------------------------------------------------


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("desfase,dentro", [(-1, True), (0, True), (1, False)])
def test_resultado_final_un_segundo_antes_en_el_corte_y_un_segundo_despues(version, desfase, dentro):
    antes = CORTE - 60 * MIN
    fold = _evalua([_fila(1, vence=antes, conocido=antes + SEG, retorno=1.0),
                    _fila(2, vence=CORTE - 5 * MIN, conocido=CORTE + desfase * SEG, retorno=3.0)], version=version)
    d = fold["integrity"]["discovery"]
    assert (d["evaluated_outcome_rows"], d["outside_cutoff_outcome_rows"], d["pending_outcome_rows"]) == (
        (2, 0, 0) if dentro else (1, 1, 0))
    assert fold["evaluation_ready"] is True and fold["outcome_recovery_pending"] is False
    base = _celda(fold)["discovery"]
    assert (base["n"], base["expectancy_gross_pct"]) == ((2, 2.0) if dentro else (1, 1.0))


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("desfase,fuera", [(-1, 1), (0, 1), (1, 0)])
def test_vencimiento_un_segundo_antes_en_el_corte_y_un_segundo_despues(version, desfase, fuera):
    vence = CORTE + desfase * SEG
    fold = _evalua([*_mezcla(20, 0), _fila(500, vence=vence, conocido=None)], version=version)
    d = fold["integrity"]["discovery"]
    assert d["outside_cutoff_outcome_rows"] == fuera
    # El que vence despues del corte no habia vencido: sigue en su contador de siempre y tampoco bloquea.
    assert d["not_yet_knowledge_eligible_outcome_rows"] == 1 - fuera
    assert fold["state"] == "ready_by_clock"


def test_antes_del_corte_lo_vencido_aun_es_recuperable_y_en_el_corte_ya_no():
    filas = [_fila(1, vence=CORTE - 60 * MIN, conocido=None)]
    cuenta = {}
    for desfase in (-1, 0, 1):
        d = _evalua(filas, prueba=[], ahora=CORTE + desfase * SEG)["integrity"]["discovery"]
        cuenta[desfase] = (d["pending_outcome_rows"], d["outside_cutoff_outcome_rows"])
    assert cuenta == {-1: (1, 0), 0: (0, 1), 1: (0, 1)}


# --- definitivo: ni el tiempo, ni el orden, ni la llegada tardia lo cambian ----------------------------------


@pytest.mark.parametrize("version", [1, 2])
def test_el_resultado_tardio_no_entra_nunca_y_el_informe_no_cambia_con_el_tiempo(version):
    tardio = _mezcla(20, 1, tarde=99.0)
    ausente = [*tardio[:-1], {**_fila(1000, vence=CORTE, conocido=None)}]
    vistos = [_evalua(filas, ahora=CORTE + dias * DIA, version=version)
              for filas in (tardio, ausente) for dias in (2, 30, 400)]
    vistos.append(_evalua(random.Random(7).sample(tardio, len(tardio)), version=version))
    assert all(v == vistos[0] for v in vistos)
    assert vistos[0]["integrity"]["discovery"]["outside_cutoff_outcome_rows"] == 1
    assert _celda(vistos[0])["discovery"]["expectancy_gross_pct"] == 1.0


def test_en_la_prueba_el_corte_es_el_reloj_y_lo_pendiente_sigue_siendo_recuperable():
    vence = CORTE + 60 * MIN
    antes = _evalua(_mezcla(20, 0), prueba=[_fila(9001, vence=vence, conocido=None)])
    assert (antes["state"], antes["evaluation_ready"]) == ("outcome_recovery_pending", False)
    assert antes["integrity"]["test"]["pending_outcome_rows"] == 1
    assert antes["integrity"]["test"]["outside_cutoff_outcome_rows"] == 0
    # Sabido un mes despues, en el informe siguiente entra: el corte de la prueba si avanza.
    sabido = _evalua(_mezcla(20, 0), prueba=[_fila(9001, vence=vence, conocido=CORTE + 30 * DIA)])
    assert (sabido["state"], _celda(sabido)["test"]["n"]) == ("ready_by_clock", 1)


# --- el limite del 10 % --------------------------------------------------------------------------------------


@pytest.mark.parametrize("dentro,fuera,limpio", [
    (10, 0, True), (11, 1, True), (9, 1, True), (8, 1, False),
    (91, 9, True), (90, 10, True), (89, 11, False), (63, 7, True), (62, 7, False), (0, 1, False)])
def test_varios_fuera_alrededor_del_diez_por_ciento(dentro, fuera, limpio):
    fold = _evalua(_mezcla(dentro, fuera))
    d = fold["integrity"]["discovery"]
    assert (d["evaluated_outcome_rows"], d["outside_cutoff_outcome_rows"]) == (dentro, fuera)
    assert d["knowledge_eligible_outcome_rows"] == dentro + fuera
    # FUERA no bloquea en ningun caso; por encima del limite el periodo lo dice y no pasa por limpio.
    assert fold["evaluation_ready"] is True and fold["not_evaluable_reason"] is None
    assert fold["state"] == ("ready_by_clock" if limpio else "ready_with_outside_cutoff_excess")
    if dentro:
        celda = _celda(fold)
        esperado = "positive_generalization_observed"
        assert celda["label"] == (esperado if limpio else esperado + "_with_outside_cutoff_excess")
        assert celda["positive_oos_gate_passed"] is (True if limpio else None)
        pasadas, evaluables, _ = wf._count_oos_gates([fold])
        assert (pasadas, evaluables) == ((3, 3) if limpio else (None, 0))


def test_el_diez_por_ciento_justo_no_pasa_del_limite_a_ninguna_escala():
    assert MAX_OUTSIDE_CUTOFF_PCT == 10.0
    for n in range(1, 3000):
        cuenta = {"knowledge_eligible_outcome_rows": 10 * n}
        assert not outside_cutoff_excess({**cuenta, "outside_cutoff_outcome_rows": n})
        assert outside_cutoff_excess({**cuenta, "outside_cutoff_outcome_rows": n + 1})
    assert not outside_cutoff_excess({"knowledge_eligible_outcome_rows": 0, "outside_cutoff_outcome_rows": 0})
    assert not outside_cutoff_excess({})


@pytest.mark.parametrize("etiqueta,puerta", [("insufficient_sample", None), ("not_ready", None)])
def test_una_celda_sin_veredicto_no_gana_sufijo(etiqueta, puerta):
    assert wf._verdict_at_cut(etiqueta, puerta, "ready_with_outside_cutoff_excess") == (etiqueta, None)


def test_un_periodo_con_exceso_y_la_prueba_vacia_no_queda_listo():
    fold = _evalua(_mezcla(1, 1), prueba=[])
    assert (fold["evaluation_ready"], fold["not_evaluable_reason"]) == (
        False, "test_window_has_no_periodic_observations")


def test_la_integridad_rota_manda_sobre_fuera():
    rota = {**_fila(700, vence=CORTE - 60 * MIN, conocido=CORTE - 59 * MIN), "directional_return_pct": None}
    # (Otra version del resultado ya no es integridad rota sino cambio de regla: L56-R, test_l56r_resultado_v2.py.)
    fold = _evalua([*_mezcla(1, 5), rota])
    assert (fold["state"], fold["evaluation_ready"]) == ("integrity_blocked", False)

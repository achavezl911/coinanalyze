"""L56-R · el resultado de una senal parte de un precio de SU mercado y de SU momento (version 2).

Version 1: parte de signal_observation.reference_price, el ultimo cruce de cualquiera de los dos mercados. Version 2: del
punto medio de Binance congelado con la observacion. Fin, maximo y minimo son los mismos. Cada fila guardada se termina
con la regla de la version que lleva escrita, y la 2 se calcula al leer sobre las filas de la 1 en un solo sitio."""

import asyncio
import random
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import test_certificacion_cursor as tcc
import test_l56_corte as corte
import test_signal_outcomes_postgres as pg

from app import signal_attribution, signal_backtest, signal_execution, signal_regime
from app import signal_outcomes as so
from app import signal_visibility as sv
from app import signal_walk_forward as wf
from app.config import REALTIME_STALE_SECONDS

RAIZ = Path(__file__).resolve().parents[1]
ESQUEMA = (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")
CIFRAS = ("entry_reference_price", "end_price", "max_high", "min_low", "market_return_pct", "up_excursion_pct",
          "down_excursion_pct", "directional_return_pct", "mfe_pct", "mae_pct")


SPEC_4 = dict(spec_version=4, logic_version="scalp-summary-v2", evidence_version=7, outcome_version=2,
              research_visibility_version=3, fee_bps_per_side=(("binance", 5.0), ("bybit", 5.0)))


async def _programa(c, monkeypatch, oid: int, en: datetime, version: int, horizontes=(3,)) -> int:
    """Deja pendientes los resultados de una observacion como los dejaba el codigo que escribia esa version."""
    with monkeypatch.context() as m:
        m.setattr(so, "OUTCOME_VERSION", version)
        m.setattr(so, "OUTCOME_HORIZONS_MINUTES", horizontes)
        return await so.schedule_signal_outcomes(c, oid, en)


async def _velas_planas(c, desde: datetime, precio: float, n: int = 3) -> None:
    for i in range(n):
        await c.execute("INSERT INTO ohlcv VALUES($1,'BTCUSDT_PERP.A','1min',$2,$2,$2,$2,1,0.5,1,0) ON CONFLICT DO NOTHING",
                        desde + timedelta(minutes=i), precio)


async def _leidas(c, version: int) -> dict[int, dict]:
    filas = await c.fetch(f"SELECT o.* FROM {so.outcome_rows_sql(version)} o ORDER BY outcome_id")
    return {f["observation_id"]: dict(f) for f in filas}


async def _guardadas(c) -> dict[int, dict]:
    return {f["observation_id"]: dict(f) for f in await c.fetch("SELECT *, xmin::text AS x FROM signal_outcome")}


# --- 1 y 2 · la regla de cada fila --------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_una_fila_de_la_1_pendiente_al_cambiar_el_codigo_termina_con_su_regla(monkeypatch):
    c, esquema = await pg._setup()
    try:
        t = datetime.now(UTC) - timedelta(hours=2)
        vieja = await pg._obs(c, t, reference_price=100.05, mid_px=100.0)
        nueva = await pg._obs(c, t + timedelta(seconds=1), reference_price=100.05, mid_px=100.0)
        assert await _programa(c, monkeypatch, vieja, t, 1) == 1
        assert await so.schedule_signal_outcomes(c, nueva, t) == 8  # el codigo de hoy: version 2
        await pg._bars(c, so.outcome_window(t, 3).start, 3)
        await so.materialize_due_signal_outcomes(c)
        filas = {f["observation_id"]: f for f in await c.fetch("SELECT * FROM signal_outcome WHERE horizon_minutes=3")}
        assert (filas[vieja]["outcome_version"], filas[vieja]["entry_reference_price"]) == (1, 100.05)
        assert (filas[nueva]["outcome_version"], filas[nueva]["entry_reference_price"]) == (2, 100.0)
        # Fin, maximo y minimo no dependen de la version; lo que cambia es de donde parte.
        assert [filas[vieja][k] for k in CIFRAS[1:4]] == [filas[nueva][k] for k in CIFRAS[1:4]]
        assert filas[vieja]["market_return_pct"] != filas[nueva]["market_return_pct"]
        # Dos veces lo mismo: ni se vuelve a programar ni se vuelve a terminar.
        antes = await c.fetch("SELECT outcome_id, xmin::text FROM signal_outcome WHERE status<>'pending' ORDER BY 1")
        assert await so.schedule_signal_outcomes(c, vieja, t) == 7  # solo los horizontes que nunca tuvo
        assert await so.schedule_signal_outcomes(c, nueva, t) == 0
        await so.materialize_due_signal_outcomes(c)
        despues = await c.fetch("SELECT outcome_id, xmin::text FROM signal_outcome WHERE status<>'pending' ORDER BY 1")
        assert {tuple(f) for f in antes} <= {tuple(f) for f in despues}
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
@pytest.mark.parametrize("direccion", ["long", "short"])
async def test_un_hueco_de_5_pb_entre_mercados_con_el_precio_quieto(monkeypatch, direccion):
    c, esquema = await pg._setup()
    try:
        t = datetime.now(UTC) - timedelta(hours=2)
        uno = await pg._obs(c, t, direction=direccion, reference_price=100.05, mid_px=100.0)
        dos = await pg._obs(c, t + timedelta(seconds=1), direction=direccion, reference_price=100.05, mid_px=100.0)
        await _programa(c, monkeypatch, uno, t, 1)
        await _programa(c, monkeypatch, dos, t, 2)
        await _velas_planas(c, so.outcome_window(t, 3).start, 100.0)
        await so.materialize_due_signal_outcomes(c)
        guardada = await _guardadas(c)
        signo = 1 if direccion == "long" else -1
        assert guardada[uno]["directional_return_pct"] == pytest.approx(signo * -0.049975, abs=1e-6)  # casi 5 pb de nada
        assert guardada[dos]["directional_return_pct"] == 0
        # y la misma fila de la 1, calculada con la regla 2, tambien da 0
        calculada = (await _leidas(c, 2))[uno]
        assert (calculada["directional_return_pct"], calculada["computed"]) == (0, True)
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_punto_medio_igual_al_ultimo_cruce_las_dos_versiones_dan_lo_mismo(monkeypatch):
    c, esquema = await pg._setup()
    try:
        t = datetime.now(UTC) - timedelta(hours=2)
        uno, dos = [await pg._obs(c, t + timedelta(seconds=i), reference_price=99.7, mid_px=99.7) for i in (0, 1)]
        await _programa(c, monkeypatch, uno, t, 1)
        await _programa(c, monkeypatch, dos, t, 2)
        await pg._bars(c, so.outcome_window(t, 3).start, 3)
        await so.materialize_due_signal_outcomes(c)
        g, leida = await _guardadas(c), await _leidas(c, 2)
        for k in CIFRAS:
            assert g[uno][k] == g[dos][k] == leida[uno][k] == leida[dos][k], k
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
@pytest.mark.parametrize("estado,motivo,medio,razon", [
    (None, None, None, "own_market_book_missing"),
    ("unavailable", "book_missing", None, "own_market_book_unavailable:book_missing"),
    ("stale", "book_older_than_realtime_limit", 100.0, "own_market_book_stale:book_older_than_realtime_limit"),
    ("error", "crossed_or_missing_best_quotes", None, "own_market_book_error:crossed_or_missing_best_quotes"),
    ("error", None, None, "own_market_book_error"),
])
async def test_sin_libro_propio_no_es_evaluable_y_ningun_otro_precio_lo_sustituye(
        monkeypatch, estado, motivo, medio, razon):
    c, esquema = await pg._setup()
    try:
        t = datetime.now(UTC) - timedelta(hours=2)
        uno, dos = [await pg._obs(c, t + timedelta(seconds=i)) for i in (0, 1)]
        await c.execute("DELETE FROM signal_execution_snapshot")
        for oid in (uno, dos):
            # Bybit tiene libro valido y el ultimo cruce esta: ninguno de los dos vale.
            await c.execute("INSERT INTO signal_execution_snapshot VALUES($1,'bybit','valid',NULL,100.2)", oid)
            if estado is not None:
                await c.execute("INSERT INTO signal_execution_snapshot VALUES($1,'binance',$2,$3,$4)",
                                oid, estado, motivo, medio)
        await _programa(c, monkeypatch, uno, t, 1)
        await _programa(c, monkeypatch, dos, t, 2)
        await pg._bars(c, so.outcome_window(t, 3).start, 3)
        await so.materialize_due_signal_outcomes(c)
        guardada, leida = await _guardadas(c), await _leidas(c, 2)
        assert guardada[uno]["status"] == "evaluated"  # la 1 sigue siendo lo que era
        assert (guardada[dos]["status"], guardada[dos]["final_reason"]) == ("not_evaluable", razon)
        for oid in (uno, dos):  # guardada con la 2 o calculada sobre la 1: el mismo motivo, y ninguna cifra (ni un 0)
            assert (leida[oid]["status"], leida[oid]["final_reason"]) == ("not_evaluable", razon)
            assert [leida[oid][k] for k in CIFRAS] == [None] * len(CIFRAS)
    finally:
        await pg._teardown(c, esquema)


def _libro(ahora: datetime, *, edad: float, bid: float = 99.9, ask: float = 100.1) -> dict:
    return signal_execution.execution_snapshot_record(exchange="binance", observed_at=ahora, row={
        "ts": ahora - timedelta(seconds=edad), "levels": 2,
        "bids": [[bid, 2000.0], [bid - 0.1, 2000.0]], "asks": [[ask, 2000.0], [ask + 0.1, 2000.0]]})


def test_el_libro_valido_llega_hasta_30_s_y_no_puede_estar_cruzado():
    """Los bordes de lo que la version 2 acepta como libro propio, que son los de la foto (el limite es de config)."""
    ahora = datetime(2026, 12, 22, 12, tzinfo=UTC)
    assert REALTIME_STALE_SECONDS == 30
    for edad, estado in ((0, "valid"), (29.999, "valid"), (30, "valid"), (30.001, "stale"), (-0.5, "valid"), (-0.501, "error")):
        assert _libro(ahora, edad=edad)["status"] == estado, edad
    assert _libro(ahora, edad=1)["mid_px"] == 100.0
    assert _libro(ahora, edad=1, bid=100.0, ask=100.0)["status"] == "valid"  # pegado, no cruzado
    cruzado = _libro(ahora, edad=1, bid=100.01, ask=100.0)
    assert (cruzado["status"], cruzado["reason"], cruzado["mid_px"]) == ("error", "crossed_or_missing_best_quotes", None)


# --- 4 · el sitio unico --------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lo_calculado_es_identico_a_lo_que_habria_guardado_el_materializador(monkeypatch):
    c, esquema = await pg._setup()
    try:
        azar, t0 = random.Random(56), datetime.now(UTC) - timedelta(hours=20)
        gemelas = []
        for i in range(60):
            t = t0 + timedelta(minutes=5 * i)
            direccion = azar.choice(["long", "short", "neutral", "unavailable"])
            cruce, medio = 100 + azar.uniform(-3, 3), None if i % 9 == 0 else 100 + azar.uniform(-3, 3)
            uno, dos = [await pg._obs(c, t + timedelta(milliseconds=k), direction=direccion, reference_price=cruce,
                                      mid_px=medio) for k in (0, 1)]
            await _programa(c, monkeypatch, uno, t, 1)
            await _programa(c, monkeypatch, dos, t, 2)
            await pg._bars(c, so.outcome_window(t, 3).start, 3, skip=1 if i % 11 == 5 else None)  # algunas, pendientes
            gemelas.append((uno, dos))
        await so.materialize_due_signal_outcomes(c, limit=500)
        antes, leida = await _guardadas(c), await _leidas(c, 2)
        vistas = set()
        for uno, dos in gemelas:
            assert (leida[uno]["computed"], leida[uno]["stored_outcome_version"]) == (True, 1)
            assert (leida[dos]["computed"], leida[dos]["stored_outcome_version"]) == (False, 2)
            # «calculada» == «guardada» a la ultima cifra binaria, tambien en los nulos, el estado y el motivo
            if leida[dos]["status"] != "pending" and antes[uno]["status"] != "pending":
                assert [leida[uno][k] for k in ("status", "final_reason", *CIFRAS)] == [
                    leida[dos][k] for k in ("status", "final_reason", *CIFRAS)]
            for k in ("status", "final_reason", *CIFRAS):
                assert leida[dos][k] == antes[dos][k]
            vistas.add((leida[uno]["status"], leida[uno]["directional_return_pct"] is None))
        assert vistas == {("evaluated", False), ("evaluated", True), ("not_evaluable", True), ("pending", True)}
        # La 1 sale tal cual y sin las de la 2; y leer no escribe.
        de_la_1 = await _leidas(c, 1)
        assert set(de_la_1) == {uno for uno, _ in gemelas}
        assert all(de_la_1[o][k] == antes[o][k] for o in de_la_1 for k in ("status", "final_reason", *CIFRAS))
        assert await _guardadas(c) == antes
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_una_version_guardada_que_el_codigo_no_conoce_ni_se_termina_ni_se_mezcla(monkeypatch):
    c, esquema = await pg._setup()
    try:
        t = datetime.now(UTC) - timedelta(hours=2)
        rara, dos = [await pg._obs(c, t + timedelta(seconds=i)) for i in (0, 1)]
        await _programa(c, monkeypatch, rara, t, 7)
        await _programa(c, monkeypatch, dos, t, 2)
        await pg._bars(c, so.outcome_window(t, 3).start, 3)
        hecho = await so.materialize_due_signal_outcomes(c, limit=1)  # la rara es la mas antigua y no tapa a la otra
        assert (hecho.selected, hecho.evaluated) == (1, 1)
        assert (await _guardadas(c))[rara]["status"] == "pending"
        assert set(await _leidas(c, 2)) == {dos} and not await _leidas(c, 1)
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.parametrize("version", [0, 3, -1])
def test_pedir_una_version_que_no_existe_es_un_error_y_no_una_muestra_vacia(version):
    motivo = rf"no existe la version {version} del resultado de una senal; existen \[1, 2\]"
    with pytest.raises(ValueError, match=motivo):
        so.outcome_rows_sql(version)
    for modulo, opciones, valida in (
            (signal_backtest, "BacktestOptions", "validate_backtest_options"),
            (signal_attribution, "AttributionOptions", "validate_attribution_options"),
            (signal_regime, "RegimeAnalysisOptions", "validate_regime_analysis_options"),
            (signal_execution, "ExecutionCostOptions", "validate_execution_cost_options")):
        with pytest.raises(ValueError, match="version"):
            getattr(modulo, valida)(getattr(modulo, opciones)(outcome_version=version))


def test_el_texto_de_la_version_1_no_cambia_y_el_de_la_2_dice_cuantas_filas_son_calculadas():
    assert so.mature_outcome_rule_text(1, rows=5, computed=0) == "signal_outcome.due_at <= generated_at"
    dos = so.mature_outcome_rule_text(2, rows=1000, computed=993)
    assert dos.startswith("signal_outcome.due_at <= generated_at. Resultado version 2")
    assert "1000 filas, 7 guardadas con esa version y 993 calculadas" in dos


@pytest.mark.asyncio
async def test_el_dia_del_cambio_los_informes_no_pierden_el_pasado_y_dicen_que_es_calculado(monkeypatch):
    """Solo hay filas de la version 1. Los cuatro informes, sin decirles nada, las leen con la regla 2."""
    monkeypatch.setattr(tcc, "MARCA", "scalp-summary-v2")
    c, esquema = await tcc._esquema()
    try:
        await tcc.senales_a_escala(c, await tcc._reloj(c), 0.001)
        await c.execute("ALTER TABLE signal_execution_snapshot DISABLE TRIGGER USER")
        await c.execute("""UPDATE signal_execution_snapshot SET status='valid', reason=NULL, book_ts=captured_at,
            book_age_seconds=0, levels_reported=2, bid_levels_valid=2, ask_levels_valid=2, best_bid_px=99.95, best_ask_px=100.15,
            mid_px=100.05, spread_bps=20, bid_depth_usd=1, ask_depth_usd=1, source_book_hash=repeat('c',64), cost_curve='{"1000": {}}'
            WHERE observation_id % 7 <> 0""")
        await c.execute("SET default_transaction_isolation TO 'repeatable read'")
        # La regla 2 a mano: todos los finales son 100,1 y el libro, si lo hay, da 100,05 (el ultimo cruce, 100).
        gana = pytest.approx((100.1 - 100.05) / 100.05 * 100, abs=1e-12)
        a_mano = """SELECT horizon_minutes, count(*) FROM signal_outcome JOIN signal_observation USING (observation_id)
            WHERE status='evaluated' AND end_price=100.1 AND observation_id % 7 <> 0 AND is_periodic AND evidence_version=7
              AND logic_version='scalp-summary-v2' AND observed_at >= $1 AND due_at <= $2 GROUP BY 1"""
        for modulo, opciones, haz in (
                (signal_backtest, "BacktestOptions", "build_signal_backtest_report"),
                (signal_attribution, "AttributionOptions", "build_signal_attribution_report"),
                (signal_regime, "RegimeAnalysisOptions", "build_signal_regime_report"),
                (signal_execution, "ExecutionCostOptions", "build_execution_cost_report")):
            textos = {}
            for version in (1, 2):
                async with c.transaction(isolation="repeatable_read", readonly=True):
                    informe = await getattr(modulo, haz)(c, getattr(modulo, opciones)(
                        logic_version="scalp-summary-v2", evidence_version=7, lookback_days=100,
                        **({"outcome_version": 1} if version == 1 else {})))
                textos[version] = informe["methodology"]["mature_outcome_rule"]
                if version == 2 and modulo in (signal_backtest, signal_attribution):
                    # LAS CIFRAS, y no solo el texto que las acompana: si el informe leyera la tabla cruda, el texto diria
                    # «N calculadas» y estas saldrian sin ellas.
                    vista = informe["views"]["dense_periodic"]
                    tabla = vista["overall_by_horizon" if modulo is signal_backtest else "overall_by_component_horizon"]
                    evaluadas = dict([tuple(f) for f in await c.fetch(a_mano, informe["window_start"], informe["generated_at"])])
                    assert {f["horizon_minutes"]: f["outcome_evaluated_n"] for f in tabla} == evaluadas, haz
                    if modulo is signal_backtest:
                        assert [f["directional_return_max_pct"] for f in tabla] == [gana] * 8
                assert "computed_outcome_rows" not in str(informe)  # ni una clave nueva
            assert textos[1] == "signal_outcome.due_at <= generated_at"
            filas = int(re.search(r": (\d+) filas, 0 guardadas con esa version y (\d+) calculadas", textos[2])[1])
            assert filas > 3000 and f"y {filas} calculadas" in textos[2], (haz, textos[2])
        cuenta = "SELECT count(*) FILTER (WHERE status='evaluated') e, count(*) n FROM {} o"
        una, dos = [await c.fetchrow(cuenta.format(so.outcome_rows_sql(v))) for v in (1, 2)]
        sin_libro = await c.fetchval("SELECT count(*) FROM signal_outcome WHERE status='evaluated' AND observation_id % 7 = 0")
        assert sin_libro > 0 and (dos["n"], dos["e"]) == (una["n"], una["e"] - sin_libro)
    finally:
        await tcc._fuera(c, esquema)


# --- 2 · la siembra del esquema ------------------------------------------------------------------------------------


SIEMBRA = re.search(r"INSERT INTO signal_outcome\(\n.*?DO NOTHING;", ESQUEMA, re.S)[0]
FILAS = "SELECT outcome_id, xmin::text FROM signal_outcome ORDER BY 1"
POR_OBSERVACION = "SELECT observation_id, outcome_version, count(*) FROM signal_outcome GROUP BY 1, 2 ORDER BY 1"


@pytest.mark.asyncio
async def test_la_siembra_corre_una_sola_vez_con_la_version_vigente_y_no_tapa_un_hueco(monkeypatch):
    assert re.findall(r"  horizon\.minutes,\n  (\d+)\nFROM signal_observation AS obs", SIEMBRA) == [str(so.OUTCOME_VERSION)]
    c, esquema = await pg._setup()
    try:
        assert await c.fetchval("SELECT count(*) FROM signal_outcome") == 0  # base vacia: nada que sembrar
        # Base restaurada con observaciones y sin resultados: los ocho de cada una con derecho, y ninguno de la que no.
        t = datetime.now(UTC) - timedelta(hours=3)
        uno, dos = [await pg._obs(c, t + timedelta(minutes=i)) for i in range(2)]
        await pg._obs(c, t + timedelta(minutes=2), direction="neutral")  # transicion que no es accionable
        await c.execute(pg.OUTCOME_DDL)
        assert [tuple(f) for f in await c.fetch(POR_OBSERVACION)] == [(uno, 2, 8), (dos, 2, 8)]
        sembradas = await c.fetch("SELECT horizon_minutes h, window_start, window_end, due_at, next_attempt_at,"
                                  " path_start_delay_seconds s FROM signal_outcome WHERE observation_id=$1 ORDER BY 1", dos)
        for f in sembradas:  # lo sembrado es lo que habria programado el codigo
            v = so.outcome_window(t + timedelta(minutes=1), f["h"])
            assert (f["window_start"], f["window_end"], f["due_at"], f["next_attempt_at"]) == (v.start, v.end, v.due_at, v.due_at)
            assert f["s"] == pytest.approx(v.start_delay_seconds, abs=1e-6)
        # Con filas, ni una cambia ni aparece: tampoco las de una observacion a la que le faltan.
        antes = await c.fetch(FILAS)
        tarde = await pg._obs(c, t + timedelta(minutes=3))
        await pg._obs(c, t + timedelta(minutes=4), direction="neutral", periodic=True)  # la de cada minuto, casi todas las filas
        await c.execute(pg.OUTCOME_DDL)
        assert await c.fetch(FILAS) == antes
        assert await so.schedule_signal_outcomes(c, tarde, t) == 8  # a la nueva se los pone signal_ledger
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_con_una_sola_fila_de_la_version_1_ya_no_se_siembra(monkeypatch):
    c, esquema = await pg._setup()
    try:
        t = datetime.now(UTC) - timedelta(hours=3)
        uno, _ = [await pg._obs(c, t + timedelta(minutes=i)) for i in range(2)]
        await _programa(c, monkeypatch, uno, t, 1, horizontes=(3,))
        await c.execute(pg.OUTCOME_DDL)
        assert [tuple(f) for f in await c.fetch(POR_OBSERVACION)] == [(uno, 1, 1)]
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_dos_siembras_a_la_vez_dejan_un_solo_juego():
    c, esquema = await pg._setup()
    otra = await pg.asyncpg.connect(pg._dsn())
    try:
        await otra.execute(f'SET search_path TO "{esquema}", public')
        t = datetime.now(UTC) - timedelta(hours=3)
        for i in range(5):
            await pg._obs(c, t + timedelta(minutes=i))
        quien = await otra.fetchval("SELECT pg_backend_pid()")
        una = c.transaction()
        await una.start()
        assert await c.execute(SIEMBRA) == "INSERT 0 40"
        segunda = asyncio.create_task(otra.execute(SIEMBRA))  # ve la tabla vacia: la primera no ha confirmado
        for _ in range(200):
            if await c.fetchval("SELECT count(*) FROM pg_locks WHERE pid=$1 AND NOT granted", quien):
                break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("la segunda siembra no espero a la primera")
        await una.commit()
        assert await asyncio.wait_for(segunda, 60) == "INSERT 0 0"
        assert await c.fetchval("SELECT count(*) FROM signal_outcome") == 40
    finally:
        await otra.close()
        await pg._teardown(c, esquema)


# --- 3 · la visibilidad --------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cada_version_del_resultado_se_certifica_con_su_visibilidad_en_la_misma_pasada(monkeypatch):
    monkeypatch.setattr(tcc, "MARCA", "scalp-summary-v2")
    c, esquema = await tcc._esquema()
    try:
        t = await tcc._reloj(c) - timedelta(hours=8)
        uno, dos, mezcla = [await tcc._nueva_observacion(c, 0, t + timedelta(minutes=i)) for i in range(3)]
        await c.execute("ALTER TABLE signal_outcome DISABLE TRIGGER USER")
        await c.execute("UPDATE signal_outcome SET outcome_version=2 WHERE observation_id=$1", dos)
        await c.execute("UPDATE signal_outcome SET outcome_version=2 WHERE observation_id=$1 AND horizon_minutes>5", mezcla)
        await c.execute("UPDATE signal_outcome SET status='not_evaluable', final_reason='x', bars_found=0, attempts=1,"
                        " last_attempt_at=due_at, finalized_at=due_at WHERE observation_id<>$1", mezcla)
        cursor = sv.CertificationCursor()
        await sv.run_certification_cycle(c, cursor=cursor)
        paquetes = await c.fetch("SELECT observation_id, visibility_version, outcome_version"
                                 " FROM signal_research_bundle_visibility ORDER BY 1")
        assert [tuple(f) for f in paquetes] == [(uno, 2, 1), (dos, 3, 2)]  # la mezcla no completa ninguno
        finales = await c.fetch("SELECT o.observation_id, v.visibility_version, v.outcome_version, count(*)"
                                " FROM signal_outcome_final_visibility v JOIN signal_outcome o USING (outcome_id)"
                                " GROUP BY 1, 2, 3 ORDER BY 1")
        assert [tuple(f) for f in finales] == [(uno, 2, 1, 8), (dos, 3, 2, 8)]
        otra = await sv.run_certification_cycle(c, cursor=cursor)  # otra vez: nada nuevo
        assert (await c.fetchval("SELECT count(*) FROM signal_outcome_final_visibility")) == 16, otra
        # 5 · el estudio de la spec 4 empieza en lo primero que tiene SU certificado, no en lo de la version 1.
        opciones = wf.WalkForwardManifestOptions(**SPEC_4)
        assert await wf._fetch_discovery_start(c, opciones) == t + timedelta(minutes=1)
        # Los CHECK: cada visibilidad con su version del resultado, y ninguna otra.
        for visibilidad, resultado, vale in ((3, 2, True), (3, 1, False), (2, 2, False), (1, 2, False)):
            await c.execute("DELETE FROM signal_research_bundle_visibility WHERE observation_id=$1", mezcla)
            orden = ("INSERT INTO signal_research_bundle_visibility(observation_id,visibility_version,evidence_version,"
                     "context_version,outcome_version,execution_snapshot_version,verified_visible_at)"
                     f" VALUES({mezcla},{visibilidad},7,1,{resultado},1,now())")
            if vale:
                await c.execute(orden)
            else:
                with pytest.raises(tcc.asyncpg.CheckViolationError):
                    await c.execute(orden)
    finally:
        await tcc._fuera(c, esquema)


# --- 5 · el walk-forward -------------------------------------------------------------------------------------------


def test_la_tupla_congelada_no_se_edita_y_la_spec_4_es_la_de_hoy():
    congelada = (wf.SPEC_V2_SUPPORTED_LOGIC_VERSION, wf.SPEC_V2_SUPPORTED_EVIDENCE_VERSION,
                 wf.SPEC_V2_SUPPORTED_OUTCOME_VERSION, wf.SPEC_V2_SUPPORTED_RESEARCH_VISIBILITY_VERSION)
    assert congelada == ("scalp-summary-v1", 6, 1, 1)
    assert wf.WalkForwardManifestOptions().outcome_version == 1  # la spec 1 no sigue a la constante viva
    base = SPEC_4
    wf.validate_manifest_options(wf.WalkForwardManifestOptions(**base))
    for cambio in ({"outcome_version": 1}, {"research_visibility_version": 2}, {"evidence_version": 6},
                   {"logic_version": "scalp-summary-v1"}, {"spec_version": 2}, {"spec_version": 5}):
        with pytest.raises(ValueError):
            wf.validate_manifest_options(wf.WalkForwardManifestOptions(**{**base, **cambio}))


def _de_la_2(fila: dict) -> dict:
    return {**fila, "outcome_version": 2}


@pytest.mark.parametrize("version", [1, 2])
def test_un_manifiesto_que_cruza_el_cambio_lo_dice_en_palabras(version):
    prueba = [corte._fila(9000 + i, vence=corte.CORTE + 60 * corte.MIN, conocido=corte.CORTE + 61 * corte.MIN)
              for i in range(4)]
    limpio = corte._evalua(corte._mezcla(20, 0), prueba=prueba, version=version)
    assert (limpio["state"], limpio["evaluation_ready"]) == ("ready_by_clock", True)
    cruza = corte._evalua(corte._mezcla(20, 0), prueba=[*prueba[:3], _de_la_2(prueba[3])], version=version)
    assert (cruza["state"], cruza["evaluation_ready"]) == ("outcome_rule_changed", False)
    assert "cruza el cambio de la regla del resultado: 1 de sus 24 resultados estan guardados con la version 2" in (
        cruza["not_evaluable_reason"])
    assert "manifiesto congelo la 1" in cruza["not_evaluable_reason"]
    celda = corte._celda(cruza)
    assert (celda["label"], celda["positive_oos_gate_passed"]) == ("outcome_rule_changed", None)
    # La integridad rota de verdad manda: un largo evaluado sin su retorno, ademas del cambio.
    rota = corte._evalua(corte._mezcla(20, 0), version=version, prueba=[
        {**prueba[0], "directional_return_pct": None}, _de_la_2(prueba[3])])
    assert rota["state"] == "integrity_blocked"


# --- 6 · dos aserciones que faltaban -------------------------------------------------------------------------------


@pytest.mark.parametrize("estado,sufijo", [
    ("ready_by_clock", ""), ("ready_with_outside_cutoff_excess", "_with_outside_cutoff_excess")])
def test_el_aviso_del_10_por_ciento_llega_al_veredicto_de_ejecucion(estado, sufijo):
    def filas(desde, n):
        return [{**corte._fila(desde + i, vence=corte.CORTE + i * corte.MIN, conocido=corte.CORTE + i * corte.MIN),
                 "usable": True}
                for i in range(n)]

    foto = {x: _libro(corte.CORTE, edad=1, bid=99.99, ask=100.01) for x in ("binance", "bybit")}
    antes, despues = filas(1, 5), filas(100, 5)
    vistas = wf._build_execution_views(
        discovery_grid=antes, test_grid=despues, options=corte._opciones(2), fold_state=estado,
        discovery_snapshots={f["observation_id"]: foto for f in antes},
        test_snapshots={f["observation_id"]: foto for f in despues})
    binance = [v for v in vistas if v["exchange"] == "binance"]
    assert binance and {v["label"] for v in binance} == {"positive_market_cost_generalization_observed" + sufijo}
    assert {v["positive_market_cost_oos_gate_passed"] for v in binance} == {None if sufijo else True}

"""PR 22 R1: lo que escribe app/datos/<tabla>.py cuenta como escritura k=0 de su llamador directo.

El generador corre en proceso sobre app/ y sql/ (sin el detector de consumidores, que no toca el impacto) y se compara
con tests/fixtures/cota_por_tabla_lote3.json: lo que el generador del lote 3 SIN PR 21/22 mide en su arbol (el de
origin/main 58ccd65, cota_por_tabla_58ccd65.json, ya no es la base: el lote 3 junta PR 22 con main y otras ramas).
No usa el historial de git: corre igual con un clon de profundidad 1.
(a) por funcion, tablas y rutas de k=0 y de la cota k<=2 iguales a las de main, salvo CAMBIAN (codigo de verdad). Cada
    funcion de main se busca donde vive (las app.api.X del lote 5 en app/rutas/); una que no esta en ninguna, FALLA.
(b) una pura nueva cuyo valor guarda insert_snapshot: las mismas rutas que en main.
(c) _write_minute con una escritura propia nueva a ohlcv: write_minute_k0 False; sin ella, True.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
MAIN = json.loads((RAIZ / "tests/fixtures/cota_por_tabla_lote3.json").read_text())
# L33-R: /api/hypothesis recorre el libro del mercado pedido, asi que lee tambien orderbook_depth. La medida de main es
# anterior; es la unica lectora que se anade, y con ella todo lo demas tiene que seguir igual.
MAIN["lectoras"]["orderbook_depth"] = ["/api/hypothesis", *MAIN["lectoras"]["orderbook_depth"]]
METRICAS = ["funding_rate", "oi_bybit", "open_interest", "predicted_funding_rate"]
# Las unicas que cambian, y por codigo: en main el INSERT de upsert_ohlc_metric es un f-string ({table}) que el
# generador no resuelve; PR 22 lo parte en 4 literales en app/datos/<metrica>.py y las 4 tablas aparecen en su k=0 y
# en la cota de quien llega a ella a k<=2. Ganan esas 4 tablas y sus rutas; no pierden nada.
CAMBIAN = {
    "app.ingest.upsert_ohlc_metric", "app.ingest.ingest_metrics_cycle", "app.ingest.upsert_liquidations",
    "app.ingest.upsert_long_short", "app.ingest.source_response_buckets", "app.ingest._liquidation_history_observation",
    "app.ingest._coverage_heartbeat_detail", "app.ingest._reconcile_response_cadence", "app.ingest.finite",
    "app.ingest.publish_snapshot", "app.ingest.rows_for", "app.ingest.valid_ts", "app.cutoffs.ClosedCutoff.at",
    "app.data_gaps.reconcile_cadence_coverage", "app.db.assert_service_ownership", "app.db.fenced_transaction",
    "app.db.heartbeat", "app.db.heartbeat_component", "app.external_macro._get", "app.external_macro.parse_bls_calendar",
    "app.external_macro.parse_coinglass_etf", "app.external_macro.parse_fomc_calendar", "app.external_macro.parse_fred_csv",
    "app.external_macro.parse_stablecoin_history", "app.external_macro.refresh_external_macro",
    "app.metrics.certified_metrics_cutoff", "app.metrics.compute_and_store_all",
}
# Lectoras posteriores al fixture, por tabla. 2026-12-21 (AV-LIQ): solo GET /api/ai/context/liq-burst, y solo como
# lectora de liquidations_realtime. Cualquier otra lectora nueva, o esta en otra tabla, tiene que seguir cayendo.
# 2026-12-22 (LR3): la rafaga mira el latido del canal, y las series que contesta declared_series_response quedan como
# lectoras de daily_session_agg por barridos_de_sesion. Solo la llama con filas ralas: en verdad la lee /api/liquidations.
# 2026-12-22 (L56-R): GET /api/dashboard/state, por la tasa base: la version 2 del resultado parte del mid_px del libro.
SERIES = ["/api/cvd", "/api/cvd/spot", "/api/liquidations", "/api/ohlcv", "/api/oi", "/api/whale/delta"]
LECTORAS_TRAS_LOTE3 = {"liquidations_realtime": ["/api/ai/context/liq-burst"],
                       "market_feed_health": ["/api/ai/context/liq-burst"], "daily_session_agg": SERIES,
                       "signal_execution_snapshot": ["/api/dashboard/state"]}
# 2026-12-23 (LR7): GET /api/daily busca que minutos le faltan a cada sesion: lee tambien ohlcv y spot_trades_agg. La ganan
# quienes escriben alguna de las dos a k<=2: estas 23, y de las que ya cambiaban, las que tambien las escriben.
DE_LR7 = {"ohlcv": ["/api/daily"], "spot_trades_agg": ["/api/daily"]}
LR7 = {f"app.{x}" for x in (
    "daily_agg._store_baseline", "daily_agg.cycle", "daily_agg.materialize_daily_verdict_outcomes", "daily_agg.persist_verdicts",
    "daily_agg.refresh_baselines", "daily_agg.retencion_senales", "daily_agg.rollup_open_interest_daily",
    "daily_agg.ventana_barrido_5m", "escucha.segundos_sin_oir", "ingest._reconcile_persisted_cadence",
    "ingest.barrido_cadencia_persistido", "ingest.ingest_ohlcv_cycle", "ingest.rollup_ohlcv_5m", "ingest.upsert_ohlcv",
    "ingest.ventana_barrido_cadencia", "interpretation.evaluate_setups", "scalp_logic.swing_score", "ws_collector._base_contesta",
    "ws_collector._cortes", "ws_collector._write_minute", "ws_collector.drain_closed_minutes", "ws_collector.flush_minute",
    "ws_collector.segundos_cubiertos")}
# LR3: /api/daily y /api/liquidations SIGUEN leyendo data_gap, pero por GAP_ISLANDS_SQL, un f-string de modulo que el
# generador no resuelve (declared_gap_windows nunca se vio). Las veia por mask_gapped_series_rows, que ya no llaman.
MAIN["lectoras"]["data_gap"] = [r for r in MAIN["lectoras"]["data_gap"] if r not in ("/api/daily", "/api/liquidations")]
# Retiradas a proposito despues del fixture, con quien hace ahora su trabajo. Solo valen si no escribian en ninguna tabla.
# 2026-12-22 (L48): la copia de la regla de cobertura que tenia carry; ahora usa app.daily_agg._coverage_complete.
# 2026-12-23 (LR6): la poda de los silencios va con la de las conexiones y los puentes, al confirmarse un cierre.
RETIRADAS = {"app.carry.celda_completa": "app.daily_agg._coverage_complete",
             "app.orderflow.Almacen.poda_mudos": "app.orderflow_cobertura.Lectura.cerrados_hasta",
             # 2026-12-22 (L67): los niveles entran de una vez, con lo que se anade y se quita contado
             "app.libro.Lado.pon": "app.libro.LadoContado.aplica",
             "app.libro.Libro.pon": "app.libro.LadoContado.aplica"}
# Movidas de modulo sin cambiarles una linea: se miden donde viven ahora, y la de antes tiene que haber desaparecido.
# 2026-12-22 (tren 6): app/bot/servicio.py pasaba de su tope de lineas (K132).
MOVIDAS = {"app.bot.servicio.aperturas": "app.bot.bybit.aperturas",
           "app.bot.servicio.posiciones_publicas": "app.bot.bybit.posiciones_publicas",
           # 2026-12-23 (LR6): lo que se sabe de cada conexion, junto (K132)
           "app.orderflow.Almacen._desde": "app.orderflow_cobertura.Lectura._desde",
           "app.bot.servicio.limpia": "app.bot.errores.limpia"}  # LOG-1-R: con el texto de los errores, para el bot y su vigia

L67 = [f"app.{x}" for x in (
    "config.get_settings", "db.acquire_service_lock", "db.create_pool", "db.heartbeat_owned", "db.monitor_service_lock",
    "db.read_db_identity", "db.sync_market_catalog", "db.wait_for_stop_or_lock_loss", "guardian.base_contesta", "libro._olvida",
    "libro._ts", "libro.declara_hueco", "libro.declara_parada_anterior", "libro.escribe_minuto", "libro.vuelca",
    "partitioning.apply_temporal_retention", "partitioning.ensure_temporal_partitions")]
L67_CAMBIAN = {"app.db.assert_service_ownership", "app.db.fenced_transaction"}


def _generador():
    loader = importlib.machinery.SourceFileLoader("arquitectura_r1", str(RAIZ / "harness/bin/arquitectura"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    a = importlib.util.module_from_spec(spec)
    loader.exec_module(a)
    a.consumidores_de = lambda repo, camino: {}  # recorre el repo entero y no entra en el impacto
    return a


A = _generador()


def _mide(arbol: Path) -> dict:
    return A.construye(arbol, ["app"])


def _copia(tmp: Path) -> Path:
    for sub in ("app", "sql"):
        shutil.copytree(RAIZ / sub, tmp / sub)
    return tmp


def _rutas(tablas: list[str], de_lr7: dict = DE_LR7) -> list[str]:
    return sorted({r for t in tablas for r in MAIN["lectoras"].get(t, []) + LECTORAS_TRAS_LOTE3.get(t, []) + de_lr7.get(t, [])})


def _donde_viven(arbol: Path) -> tuple[dict, list]:
    """Clave de main -> clave donde vive hoy; una app.api.X movida (lote 5) vive en UN app.rutas.<modulo>.X, y una
    app.orderflow.X movida (LG1, tren 7) en UN app.orderflow_<cobertura|juicio|poda>.X."""
    mods = A.carga_modulos(arbol, ["app"])
    A.resuelve_imports(mods)
    funcs = set(A.indexa_funciones(mods))
    donde, faltan = {}, []
    for clave in MAIN["funciones"]:
        if clave in RETIRADAS:
            assert clave not in funcs and RETIRADAS[clave] in funcs and MAIN["funciones"][clave] == [[], []], clave
            continue
        if clave in MOVIDAS:
            assert clave not in funcs and clave in MAIN["funciones"], clave
        cand = [f for f in (clave, MOVIDAS.get(clave)) if f in funcs]
        if not cand and clave.startswith("app.api."):
            cand = [f for f in funcs if f.startswith("app.rutas.")
                    and f.split(".", 3)[3:] == [clave.removeprefix("app.api.")]]
        if not cand and clave.startswith("app.orderflow."):  # K132: salieron de app/orderflow.py tal cual
            cand = [f for f in funcs if f in {f"app.orderflow_{m}.{clave.removeprefix('app.orderflow.')}"
                                              for m in ("cobertura", "juicio", "poda")}]
        if len(cand) == 1:
            donde[clave] = cand[0]
        else:
            faltan.append(clave)
    return donde, faltan


@pytest.fixture(scope="module")
def rama() -> dict:
    return _mide(RAIZ)


def test_a_cota_igual_que_en_main(rama):
    imp = rama["impacto"]["funciones"]
    donde, faltan = _donde_viven(RAIZ)
    assert faltan == []  # ninguna funcion de main desaparece
    distintas, ganan_daily = {}, set()
    for clave, (k0, cota) in MAIN["funciones"].items():
        if clave in RETIRADAS:
            continue
        i = imp.get(donde[clave], {})
        ahora = (i.get("tablas_k0", []), sorted(i.get("tablas_escritas", {})), i.get("por_tabla_k0", []),
                 i.get("por_tabla", []))
        if set(ahora[3]) - set(_rutas(ahora[1], de_lr7={})) == {"/api/daily"}:
            ganan_daily.add(clave)
        if ahora != (k0, cota, _rutas(k0), _rutas(cota)):
            distintas[clave] = ahora
    assert ganan_daily - CAMBIAN - set(L67) == LR7, sorted((ganan_daily - CAMBIAN - set(L67)) ^ LR7)
    # L61 (Z2-11): declare_liquidation_silence pregunta que shard tuvo cada simbolo; a dos saltos se escriben
    # el hueco y el latido
    k0, cota, *_ = distintas.pop("app.sharding.symbol_shard")
    assert (k0, sorted(set(cota) - set(MAIN["funciones"]["app.sharding.symbol_shard"][1]))) == (
        [], ["data_gap", "market_feed_health", "market_feed_health_shard"])
    # SL-C-R2: entradas/resultados.py escribe sus instantes con resolutor.iso; a un salto se guarda el resultado
    k0, cota, *_ = distintas.pop("app.entradas.resolutor.iso")
    assert (k0, cota) == ([], ["entrada_resultado"])
    # L67: el colector del libro guarda tambien libro_reposicion; a dos saltos de esa escritura quedan estas, y solo ganan esa tabla
    for clave in L67:
        k0, cota, *_ = distintas.pop(clave)
        # L73: orderflow.py pregunta con base_contesta si la base contesta; a dos saltos se escribe su cobertura
        nuevas = ["libro_reposicion"] + (["orderflow_cobertura"] if clave == "app.guardian.base_contesta" else [])
        assert (k0, sorted(set(cota) ^ set(MAIN["funciones"][clave][1]))) == (MAIN["funciones"][clave][0], nuevas), clave
    assert set(distintas) == CAMBIAN, sorted(set(distintas) ^ CAMBIAN)
    for clave, (k0, cota, rk0, rcota) in distintas.items():
        k0_main, cota_main = MAIN["funciones"][clave]
        mas = ["libro_reposicion"] if clave in L67_CAMBIAN else []
        assert sorted(set(cota) - set(cota_main)) == sorted(METRICAS + mas) and set(cota_main) <= set(cota), clave
        assert set(k0_main) <= set(k0) and set(k0) - set(k0_main) <= set(METRICAS), clave
        assert set(_rutas(cota_main)) <= set(rcota) and set(rcota) <= set(_rutas(cota_main + METRICAS)), clave
        assert set(_rutas(k0_main)) <= set(rk0) and set(rk0) <= set(_rutas(k0_main + METRICAS)), clave
    assert imp["app.ingest.upsert_ohlc_metric"]["tablas_k0"] == METRICAS
    c = rama["controles"]
    assert c["compute_snapshot"]["cuadra"] and len(c["compute_snapshot"]["por_tabla"]) == 9
    assert c["compute_snapshot"]["por_tabla"] == MAIN["lectoras"]["metrics_snapshot"]


def test_a_control_funcion_que_desaparece(tmp_path):
    arbol = _copia(tmp_path)
    f = arbol / "app/rutas/scalp.py"
    texto = f.read_text()
    assert texto.count("def _slippage_para(") == 1 and "app.api._slippage_para" in MAIN["funciones"]
    f.write_text(texto.replace("def _slippage_para(", "def _slippage_otra("))
    assert _donde_viven(arbol)[1] == ["app.api._slippage_para"]


def test_b_pura_nueva_guardada_por_insert_snapshot(tmp_path):
    arbol = _copia(tmp_path)
    f = arbol / "app/metrics.py"
    ancla = "        await insert_snapshot(conn, snap)\n"
    texto = f.read_text()
    assert texto.count(ancla) == 1
    f.write_text(texto.replace(ancla, "        snap = _pura_r1(snap)\n" + ancla)
                 + "\n\ndef _pura_r1(snap):\n    return snap\n")
    i = _mide(arbol)["impacto"]["funciones"].get("app.metrics._pura_r1", {})
    assert len(MAIN["mutante_insert_snapshot"]) == 9
    assert i.get("por_tabla", []) == MAIN["mutante_insert_snapshot"]


@pytest.mark.parametrize("planta", [False, True])
def test_c_write_minute_k0_ve_su_escritura_propia(tmp_path, rama, planta):
    if not planta:
        assert rama["controles"]["write_minute_k0"]["cuadra"] is True
        return
    arbol = _copia(tmp_path)
    f = arbol / "app/ws_collector.py"
    ancla = "                    await spot_trades_agg.escribe_minuto(\n"
    texto = f.read_text()
    assert texto.count(ancla) == 1
    f.write_text(texto.replace(ancla, "                    await conn.execute(\"DELETE FROM ohlcv WHERE false\")\n"
                               + ancla))
    d = _mide(arbol)
    assert "ohlcv" in d["impacto"]["funciones"]["app.ws_collector._write_minute"]["tablas_k0"]
    assert d["controles"]["write_minute_k0"]["cuadra"] is False

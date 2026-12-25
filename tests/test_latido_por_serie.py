"""L5 · el latido ingest:metrics_5m se juzga por serie, y una fila rota del proveedor no certifica la ventana.

Z2-05: el silencio se medía sobre la SUMA de series; financiacion 0/288 con OI 288/288 daba «ok» (caida del
proveedor del 12-18). Z2-12: el cliente tiraba en silencio las filas que no eran objeto; con `history: [null]` la
ingesta certificaba cero liquidaciones. Las dos primeras pruebas son las de la verificacion, tal cual.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest

from app import ingest, metrics
from app.coinalyze import CoinalyzeClient, CoinalyzeError
from app.config import Settings
from app.data_gaps import CadenceCoverage
from app.ingest import (
    SerieDelLatido,
    _coverage_heartbeat_detail,
    _liquidation_history_observation,
    _respuestas_cortas,
)

BTC, ETH, SOL = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"
T = datetime(2026, 12, 18, 12, tzinfo=UTC)
FUNDING = "funding_rate@binance:response24h"
OI = "open_interest_5min@binance:response24h"


def _cob(esperados: int, observados: int) -> CadenceCoverage:
    return CadenceCoverage(T - timedelta(days=1), T, timedelta(minutes=5), esperados, observados,
                           esperados - observados, (), 0)


def _latido(coberturas, rejected=0):
    return _coverage_heartbeat_detail(feed="metrics_5m", cutoff=T, rows={}, coverages=coberturas,
                                      rejected=rejected)


def _cliente(cuerpo) -> CoinalyzeClient:
    async def adquirir(unidades):
        assert unidades >= 1

    async def respuesta(ruta, params):
        return SimpleNamespace(status_code=200, json=lambda: cuerpo)

    cliente = CoinalyzeClient.__new__(CoinalyzeClient)
    cliente._limiter = SimpleNamespace(acquire=adquirir)
    cliente._client = SimpleNamespace(get=respuesta)
    return cliente


async def _historial(cuerpo, simbolos):
    return await _cliente(cuerpo).history("liquidation-history", simbolos, interval="5min",
                                          start_ts=0, end_ts=1, convert_to_usd=True)


def _observa(datos, simbolos, aceptadas=0):
    return _liquidation_history_observation(datos, simbolos, accepted_rows=aceptadas,
                                            source_start=T - timedelta(hours=74), source_cutoff=T)


# --- (a) regresion: las pruebas de la verificacion (fallan en 4f2e0076) ---

def test_Z2_05_el_silencio_total_de_una_fuente_degrada_el_latido():
    a, paso = T - timedelta(days=1), timedelta(minutes=5)
    completa = CadenceCoverage(a, T, paso, 288, 288, 0, (), 0)
    vacia = CadenceCoverage(a, T, paso, 288, 0, 288, ((a, T),), 0)
    estado, detalle = _coverage_heartbeat_detail(
        feed="metrics_5m", cutoff=T, rows={"oi": 288, "funding": 0}, rejected=0,
        coverages=[("open_interest_5min@binance:response24h", completa),
                   ("funding_rate@binance:response24h", vacia)])
    assert estado == "degraded", detalle


async def test_Z2_12_historial_corrupto_no_certifica_cero_liquidaciones():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = c.transaction()
    await tx.start()
    try:
        ahora = await c.fetchval("SELECT clock_timestamp()")
        hasta = metrics.ClosedCutoff.at(ahora, 300).exclusive_boundary
        desde = hasta - timedelta(hours=74)
        inicio, final = int(desde.timestamp()), int(hasta.timestamp()) - 1
        try:
            datos = await _cliente([{"symbol": BTC, "history": [None]}]).history(
                "liquidation-history", (BTC,), interval="5min", start_ts=inicio, end_ts=final,
                convert_to_usd=True)
        except CoinalyzeError:
            return
        n = await ingest.upsert_liquidations(c, datos, {BTC: BTC}, inicio, final)
        estado, detalle = ingest._liquidation_history_observation(
            datos, (BTC,), accepted_rows=n, source_start=desde, source_cutoff=hasta)
        await ingest.heartbeat(c, ingest.LIQUIDATION_HISTORY_HEARTBEAT, status=estado, detail=detalle)
        foto = await metrics.compute_snapshot(c, BTC, "BTC", ahora)
        assert (foto["long_liq_24h"], foto["short_liq_24h"]) == (None, None), (estado, detalle)
        assert estado == "degraded" and '"reason":"rejected_rows"' in detalle, detalle
    finally:
        await tx.rollback()
        await c.close()


# --- (b) ausente: una fuente muda con otra llena ---

def test_financiacion_muda_con_oi_lleno_degrada_y_la_nombra():
    estado, detalle = _latido([(OI, _cob(288, 288)), (FUNDING, _cob(288, 0))])
    assert estado == "degraded"
    assert detalle.startswith(f"feed=metrics_5m,muda={FUNDING},source_cutoff="), detalle


def test_muda_sobrevive_al_corte_de_500_con_el_detalle_de_produccion():
    """El detalle de la muestra (12-14) ya mide 482: muda= al final se perderia."""
    etiquetas = [FUNDING, "long_short_ratio@binance:response24h", OI,
                 "open_interest_5min@bybit:response24h", "predicted_funding_rate@binance:response24h"]
    coberturas = [(e, _cob(288, 0 if e == FUNDING else 288)) for e in etiquetas for _ in (BTC, ETH, SOL)]
    estado, detalle = _coverage_heartbeat_detail(
        feed="metrics_5m", cutoff=T, coverages=coberturas, rejected=0,
        rows={"oi": 936, "oi_bybit": 936, "funding": 0, "predicted": 936, "liquidations": 1388, "long_short": 905},
        extra="liquidations_history=ok")
    # L5b-R3: con una respuesta corta se pierden campos enteros (rows=), no lo que caiga despues del 500.
    assert estado == "degraded" and 450 < len(detalle) <= 500 and "rows=" not in detalle
    assert ",corta=funding_rate@binance 0/288|" in detalle and detalle.endswith(",rejected=0,liquidations_history=ok")
    assert f"muda={FUNDING}," in detalle


# --- (c) repetido: una lista vacia legitima sigue siendo «sin eventos» ---

async def test_lista_vacia_del_proveedor_es_sin_eventos_y_no_degrada():
    datos = await _historial([{"symbol": BTC, "history": []}], (BTC,))
    assert datos == {BTC: []} and datos.descartadas == 0
    estado, detalle = _observa(datos, (BTC,))
    assert estado == "ok" and '"reason":"complete_observation"' in detalle


async def test_una_fila_nula_entre_filas_buenas_degrada_y_cuenta():
    fila = {"t": 1, "l": 1.0, "s": 2.0}
    datos = await _historial([{"symbol": BTC, "history": [fila, None, 7]}, "basura"], (BTC,))
    assert datos == {BTC: [fila]} and datos.descartadas == 3
    estado, detalle = _observa(datos, (BTC,), aceptadas=1)
    assert estado == "degraded" and '"returned_rows":4' in detalle and '"accepted_rows":1' in detalle


class _Conexion:
    def transaction(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None


class _Pool:
    def acquire(self):
        return _Conexion()


async def _ciclo_de_metricas(monkeypatch, cuerpo_de, **ajustes):
    """ingest_metrics_cycle entero con el cliente real sobre un transporte falso; devuelve los dos latidos."""
    latidos: dict[str, tuple[str, str]] = {}

    async def acepta_todo(*args, **_kwargs):
        return sum(len(filas) for filas in next(a for a in args if isinstance(a, dict)).values())

    async def completa(_conn, **kw):
        n = int((kw["end"] - kw["start"]) // kw["cadence"])
        return CadenceCoverage(kw["start"], kw["end"], kw["cadence"], n, n, 0, (), 0)

    async def late(_conn, servicio, *, status, detail):
        latidos[servicio] = (status, detail)

    async def late_componente(_conn, _agregado, componente, _edades, *, status, detail, ownership):
        latidos[componente] = (status, detail)

    async def nada(*_a, **_k):
        return None

    async def sin_guardados(*_a, **_k):
        return {}

    monkeypatch.setattr(ingest, "_guardados_en_ventana", sin_guardados)
    for nombre in ("upsert_ohlc_metric", "upsert_liquidations", "upsert_long_short"):
        monkeypatch.setattr(ingest, nombre, acepta_todo)
    monkeypatch.setattr(ingest, "_reconcile_response_cadence", completa)

    async def nada_falta(_conn, simbolos, *_a):
        return ingest.SinLiquidaciones({s: [] for s in simbolos}, set(), False)

    async def nada_declarado(*_a, **_k):
        return [], []

    # OJO3-02 y OJO3-07 leen la base, que aqui no hay: tests/test_ojo3_02.py y tests/test_ing1_ingesta.py
    monkeypatch.setattr(ingest, "_liquidaciones_que_faltan", nada_falta)
    monkeypatch.setattr(ingest, "_declara_liquidaciones", nada_declarado)
    monkeypatch.setattr(ingest, "concilia_contra_tabla", nada)
    monkeypatch.setattr(ingest, "heartbeat", late)
    monkeypatch.setattr(ingest, "heartbeat_component", late_componente)
    for nombre in ("publish_snapshot", "refresh_external_macro"):
        monkeypatch.setattr(ingest, nombre, nada)
    monkeypatch.setattr(ingest.asyncio, "sleep", nada)

    async def adquirir(unidades):
        assert unidades == 1

    async def respuesta(ruta, params):
        cuerpo = cuerpo_de(ruta, params["symbols"].split(","))
        return SimpleNamespace(status_code=200, json=lambda: cuerpo)

    cliente = CoinalyzeClient.__new__(CoinalyzeClient)
    cliente._limiter = SimpleNamespace(acquire=adquirir)
    cliente._client = SimpleNamespace(get=respuesta)
    await ingest.ingest_metrics_cycle(_Pool(), cliente, Settings(SYMBOLS=(BTC,), **ajustes), now_utc=T)
    return latidos


def _cuerpo(roto: str | None):
    def cuerpo_de(ruta, simbolos):
        filas = [{"t": int(T.timestamp()) - 600, "o": 1, "h": 1, "l": 1, "c": 1, "r": 1, "l_": 1, "s": 1}]
        return [{"symbol": s, "history": filas + ([None] if ruta == f"/{roto}" else [])} for s in simbolos]
    return cuerpo_de


async def test_ciclo_sano_certifica_y_el_latido_sale_ok(monkeypatch):
    latidos = await _ciclo_de_metricas(monkeypatch, _cuerpo(None))
    assert latidos["metrics_5m"][0] == "ok", latidos
    assert latidos[ingest.LIQUIDATION_HISTORY_HEARTBEAT][0] == "ok", latidos


async def test_el_latido_del_ciclo_nombra_el_calendario_que_se_acaba_y_sigue_ok(monkeypatch):
    """L43-R: el calendario macro no tiene latido propio; lo refresca este ciclo y este lo dice. Solo el texto."""
    async def fetch(_self, _consulta, fuentes):
        return [{"source": f, "event_at": T + timedelta(days=5 if f.startswith("BLS") else 300)} for f in fuentes]

    monkeypatch.setattr(_Conexion, "fetch", fetch, raising=False)
    latidos = await _ciclo_de_metricas(monkeypatch, _cuerpo(None))
    estado, detalle = latidos["metrics_5m"]
    assert estado == "ok" and ",fin_cal=BLS,coverage=" in detalle, detalle


async def test_con_el_macro_externo_apagado_el_latido_no_pregunta_por_el_calendario(monkeypatch):
    """Apagado nadie lo refresca: una tabla vacia o vieja no es una fuente que se acaba, y no se lee."""
    leidas = []

    async def fetch(_self, _consulta, fuentes):
        leidas.append(fuentes)
        return []

    monkeypatch.setattr(_Conexion, "fetch", fetch, raising=False)
    encendido = await _ciclo_de_metricas(monkeypatch, _cuerpo(None), EXTERNAL_MACRO_ENABLED=True)
    assert len(leidas) == 1 and "fin_cal=BLS+FOMC," in encendido["metrics_5m"][1]
    apagado = await _ciclo_de_metricas(monkeypatch, _cuerpo(None), EXTERNAL_MACRO_ENABLED=False)
    assert len(leidas) == 1 and apagado["metrics_5m"] == (
        encendido["metrics_5m"][0], encendido["metrics_5m"][1].replace("fin_cal=BLS+FOMC,", ""))


async def test_ciclo_con_una_fila_nula_en_financiacion_no_certifica(monkeypatch):
    latidos = await _ciclo_de_metricas(monkeypatch, _cuerpo("funding-rate-history"))
    estado, detalle = latidos["metrics_5m"]
    assert estado == "degraded" and ",rejected=1," in detalle and "muda=" not in detalle, detalle


async def test_ciclo_con_una_fila_nula_en_liquidaciones_no_certifica(monkeypatch):
    latidos = await _ciclo_de_metricas(monkeypatch, _cuerpo("liquidation-history"))
    assert latidos[ingest.LIQUIDATION_HISTORY_HEARTBEAT][0] == "degraded", latidos
    estado, detalle = latidos["metrics_5m"]
    assert estado == "degraded" and "liquidations_history=degraded" in detalle, detalle


# --- (d) fallo a mitad: la respuesta trae la mitad de los simbolos ---

async def test_respuesta_con_la_mitad_de_simbolos_no_certifica_liquidaciones():
    datos = await _historial([{"symbol": BTC, "history": []}], (BTC, ETH))
    estado, detalle = _observa(datos, (BTC, ETH))
    assert estado == "degraded" and f'"missing_symbols":["{ETH}"]' in detalle


def test_respuesta_con_la_mitad_de_simbolos_degrada_el_latido_de_metricas():
    """Por etiqueta la suma da 288/576 (parece un hueco); por serie, la de ETH esta muda."""
    estado, detalle = _latido([(FUNDING, _cob(288, 288)), (FUNDING, _cob(288, 0)), (OI, _cob(288, 288))])
    assert estado == "degraded" and f"muda={FUNDING}," in detalle
    assert f"{FUNDING}:288/576:m288" in detalle


# --- (e) borde ---

def test_un_observado_de_288_es_hueco_y_no_silencio():
    estado, detalle = _latido([(OI, _cob(288, 288)), (FUNDING, _cob(288, 1))])
    assert estado == "ok" and "muda=" not in detalle and "missing=287" in detalle
    # L5b: el 12-18 volvieron de 1 a 18 de 288 durante 7 h y nadie se entero. Ahora lo dice corta=.
    assert _respuestas_cortas([SerieDelLatido(FUNDING, _cob(288, 1), "BTC")])


def test_una_serie_sin_esperados_no_cuenta_como_muda():
    estado, detalle = _latido([(OI, _cob(288, 288)), (FUNDING, _cob(0, 0))])
    assert estado == "ok" and "muda=" not in detalle


def test_ohlcv_callado_degrada_sin_muda():
    """ohlcv (rejected=None) no lleva muda=. L5b: su estado sale de los minutos de la respuesta, no de «falta alguno»."""
    estado, detalle = _coverage_heartbeat_detail(feed="ohlcv_1m", cutoff=T, rows=0,
                                                 coverages=[("ohlcv_1min@binance:response40m", _cob(40, 0))])
    assert estado == "degraded" and detalle.startswith("feed=ohlcv_1m,source_cutoff=")

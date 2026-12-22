"""L5b · el latido de la ingesta ve una caida PARCIAL del proveedor, en la primera pasada y por serie y activo.

El 2026-12-18 el proveedor contesto de 1 a 18 de 288 cubos durante siete horas y ingest:metrics_5m dijo «ok»: solo
contaba como caida la serie que no traia ninguno. Y ohlcv estaba en degraded el 9,9 % del tiempo por un minuto perdido
en 24 h. Aqui se fija la regla (LATIDO_* de app/config.py) y, contra Postgres, el ciclo entero de un dia malo y uno bueno.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app import config, ingest
from app.data_gaps import CadenceCoverage
from app.ingest import SerieDelLatido, _cobertura_de, _coverage_heartbeat_detail

BTC, ETH, SOL = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"
T = datetime(2026, 12, 18, 12, tzinfo=UTC)
M5, M1 = timedelta(minutes=5), timedelta(minutes=1)
DIA = timedelta(hours=24)
FUNDING = "funding_rate@binance:response24h"
LONG_SHORT = "long_short_ratio@binance:response24h"
LIQ = "liquidations@binance:response74h"


def rejilla(ventana: timedelta = DIA, paso: timedelta = M5) -> list[datetime]:
    return [T - ventana + paso * i for i in range(int(ventana / paso))]


def cobertura(vueltos, esperados=None, ventana: timedelta = DIA, paso: timedelta = M5) -> CadenceCoverage:
    esperados = rejilla(ventana, paso) if esperados is None else esperados
    return _cobertura_de(esperados, vueltos, T - ventana, T, paso)


def salteados(n: int, de: list[datetime]) -> list[datetime]:
    """n cubos de la lista, repartidos y con el mas nuevo dentro: falta cobertura, no falta el final."""
    return sorted(de[-1 - (i * len(de)) // n] for i in range(n))


def latido(*series, eventos=(), feed="metrics_5m", rejected: int | None = 0):
    return _coverage_heartbeat_detail(feed=feed, cutoff=T, rows=0, coverages=list(series), rejected=rejected,
                                      eventos=eventos)


# --- densas: 90 % de 288 = 259,2, asi que 259 degrada y 260 no ---

@pytest.mark.parametrize(("n", "estado"), [(1, "degraded"), (18, "degraded"), (259, "degraded"), (260, "ok"), (288, "ok")])
def test_densa_por_fraccion(n, estado):
    c = cobertura(salteados(n, rejilla()))
    assert c.observed_buckets == n and ingest._ausentes_al_final(c) == 0
    assert latido((FUNDING, c))[0] == estado


@pytest.mark.parametrize(("ausentes", "estado"), [(0, "ok"), (2, "ok"), (3, "degraded"), (4, "degraded")])
def test_densa_por_los_mas_nuevos(ausentes, estado):
    c = cobertura(rejilla()[: 288 - ausentes])
    assert ingest._ausentes_al_final(c) == ausentes
    assert latido((FUNDING, c))[0] == estado


def test_tres_ausentes_en_medio_no_son_los_mas_nuevos():
    r = rejilla()
    assert latido((FUNDING, cobertura(r[:100] + r[103:])))[0] == "ok"


def test_un_activo_mudo_no_lo_tapan_los_otros_dos():
    """La suma da 576 de 864 y por etiqueta parece un hueco: se juzga cada activo."""
    llena, muda = cobertura(rejilla()), cobertura([])
    estado, _ = latido(*(SerieDelLatido(FUNDING, c, a) for a, c in (("BTC", llena), ("ETH", muda), ("SOL", llena))))
    assert estado == "degraded"
    escasa = cobertura(salteados(200, rejilla()))  # y sin callarse del todo: (288 + 200 + 288) / 864 = 89,8 %
    assert latido(*(SerieDelLatido(FUNDING, c, a) for a, c in (("BTC", llena), ("ETH", escasa), ("SOL", llena))))[0] == "degraded"
    assert latido(*(SerieDelLatido(FUNDING, llena, a) for a in ("BTC", "ETH", "SOL")))[0] == "ok"


def test_la_fraccion_no_tiene_error_de_redondeo():
    """0,90 en coma flotante decide igual que con enteros en todas las ventanas que se usan (40, 288 y 888 cubos)."""
    for n in range(1, 1000):
        for o in range(max(0, n * 9 // 10 - 1), min(n, n * 9 // 10 + 2) + 1):
            assert (o < config.LATIDO_COBERTURA_MIN * n) == (10 * o < 9 * n), (o, n)


# --- ohlcv: 90 % de 40 minutos = 36 ---

@pytest.mark.parametrize(("n", "estado"), [(0, "degraded"), (35, "degraded"), (36, "ok"), (40, "ok")])
def test_ohlcv_por_los_minutos_de_la_respuesta(n, estado):
    ventana = timedelta(minutes=40)
    respuesta = cobertura(rejilla(ventana, M1)[:n], ventana=ventana, paso=M1)
    guardada = cobertura(rejilla(paso=M1), paso=M1)
    assert latido(("ohlcv_1min@binance:persisted24h", guardada), ("ohlcv_1min@binance:response40m", respuesta),
                  feed="ohlcv_1m", rejected=None)[0] == estado


def test_lo_que_falta_de_las_24_h_guardadas_se_publica_y_no_decide():
    ventana = timedelta(minutes=40)
    respuesta = cobertura(rejilla(ventana, M1), ventana=ventana, paso=M1)
    guardada = cobertura(rejilla(paso=M1)[600:], paso=M1)
    estado, detalle = latido(("ohlcv_1min@binance:persisted24h", guardada), ("ohlcv_1min@binance:response40m", respuesta),
                             feed="ohlcv_1m", rejected=None)
    assert estado == "ok" and "missing=600," in detalle and "ohlcv_1min@binance:persisted24h:840/1440:m600" in detalle


# --- long/short: el denominador es lo ya guardado, no 288 ---

def test_long_short_de_SOL_con_sus_huecos_de_siempre():
    guardados = salteados(234, rejilla())
    assert latido(SerieDelLatido(LONG_SHORT, cobertura(guardados), "SOL", cobertura(guardados, guardados)))[0] == "ok"


@pytest.mark.parametrize(("vuelven", "estado"), [(140, "degraded"), (210, "degraded"), (211, "ok"), (234, "ok")])
def test_long_short_contra_lo_guardado(vuelven, estado):
    """140 de 234 es el 60 %; el 90 % de 234 son 210,6."""
    guardados = salteados(234, rejilla())
    vueltos = salteados(vuelven, guardados)
    c = cobertura(vueltos)
    assert ingest._ausentes_al_final(c) < config.LATIDO_AUSENTES_LONG_SHORT
    assert latido(SerieDelLatido(LONG_SHORT, c, "SOL", cobertura(vueltos, guardados)))[0] == estado


@pytest.mark.parametrize(("ausentes", "estado"), [(5, "ok"), (6, "degraded")])
def test_long_short_por_los_mas_nuevos(ausentes, estado):
    vueltos = rejilla()[: 288 - ausentes]
    assert latido(SerieDelLatido(LONG_SHORT, cobertura(vueltos), "BTC", cobertura(vueltos, vueltos)))[0] == estado


def test_cubos_nuevos_no_tapan_que_lo_guardado_no_volvio():
    """Tras una parada nuestra de 12 h: 144 guardados que no vuelven y 144 nuevos. Contando filas pareceria entero."""
    r = rejilla()
    assert latido(SerieDelLatido(LONG_SHORT, cobertura(r[144:]), "BTC", cobertura(r[144:], r[:144])))[0] == "degraded"
    assert latido(SerieDelLatido(LONG_SHORT, cobertura(r), "BTC", cobertura(r, r[:144])))[0] == "ok"


# --- liquidaciones: se juzgan, y un cubo vacio no es un dato que falte ---

H74 = timedelta(hours=74)


@pytest.mark.parametrize(("vacios", "estado"), [(0, "ok"), (35, "ok"), (36, "degraded")])
def test_liquidaciones_por_vacios_seguidos(vacios, estado):
    vueltos = rejilla(H74)[: 888 - vacios]
    assert latido(eventos=[SerieDelLatido(LIQ, cobertura(vueltos, ventana=H74), "BTC",
                                          cobertura(vueltos, vueltos, ventana=H74))])[0] == estado


@pytest.mark.parametrize(("fraccion", "estado"), [(0.60, "degraded"), (0.68, "degraded"), (0.88, "degraded"), (0.92, "ok")])
def test_liquidaciones_contra_lo_guardado(fraccion, estado):
    guardados = salteados(391, rejilla(H74))  # el 44 % de 888: SOL un dia normal
    vueltos = salteados(round(391 * fraccion), guardados)
    c = cobertura(vueltos, ventana=H74)
    assert ingest._ausentes_al_final(c) < config.LATIDO_VACIOS_LIQUIDACIONES
    assert latido(eventos=[SerieDelLatido(LIQ, c, "SOL", cobertura(vueltos, guardados, ventana=H74))])[0] == estado


def test_las_liquidaciones_no_entran_en_las_sumas_del_detalle():
    densa = (FUNDING, cobertura(rejilla()))
    vueltos = salteados(391, rejilla(H74))
    evento = SerieDelLatido(LIQ, cobertura(vueltos, ventana=H74), "SOL", cobertura(vueltos, vueltos, ventana=H74))
    assert latido(densa, eventos=[evento]) == latido(densa)


# --- primer arranque: sin nada guardado no hay con que comparar ---

def test_primer_arranque_no_da_alarma_por_si_solo():
    vueltos = salteados(100, rejilla())
    vacio = cobertura(vueltos, [])
    assert (vacio.expected_buckets, vacio.observed_buckets) == (0, 0)
    assert latido(SerieDelLatido(LONG_SHORT, cobertura(vueltos), "SOL", vacio))[0] == "ok"
    pocos = vueltos[-4:]
    assert latido(SerieDelLatido(LONG_SHORT, cobertura(vueltos), "SOL", cobertura(vueltos, pocos)))[0] == "ok"

"""L5b · el latido de la ingesta ve una caida PARCIAL del proveedor, en la primera pasada y por serie y activo.

El 2026-12-18 el proveedor contesto de 1 a 18 de 288 cubos durante siete horas y ingest:metrics_5m dijo «ok»: solo
contaba como caida la serie que no traia ninguno. Y ohlcv estaba en degraded el 9,9 % del tiempo por un minuto perdido
en 24 h. Aqui se fija la regla (LATIDO_* de app/config.py) y, contra Postgres, el ciclo entero de un dia malo y uno bueno.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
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
    for faltan in (600, 1440):
        guardada = cobertura(rejilla(paso=M1)[faltan:], paso=M1)
        estado, detalle = latido(("ohlcv_1min@binance:persisted24h", guardada), ("ohlcv_1min@binance:response40m", respuesta),
                                 feed="ohlcv_1m", rejected=None)
        assert estado == "ok" and f"missing={faltan}," in detalle, detalle
        assert f"ohlcv_1min@binance:persisted24h:{1440 - faltan}/1440:m{faltan}" in detalle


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


# --- el detalle: que serie, cuantos de cuantos y desde cuando ---

def alarma(detalle: str) -> str:
    return detalle.split(",alarma=", 1)[1].split(",coverage=", 1)[0]


def test_el_detalle_dice_serie_cuantos_y_desde_cuando():
    r, liq = rejilla(), rejilla(H74)
    casos = [
        # Volvieron los 18 mas nuevos: lo que falta empieza donde empieza la ventana.
        (dict(coverages=[SerieDelLatido(FUNDING, cobertura(r[-18:]), "BTC")]), "funding_rate@binance BTC 18/288 desde 12-17 12:00Z"),
        # Volvieron los 18 mas viejos: sigue callada desde entonces.
        (dict(coverages=[SerieDelLatido(FUNDING, cobertura(r[:18]), "BTC")]), "funding_rate@binance BTC 18/288 desde 12-17 13:30Z"),
        (dict(coverages=[SerieDelLatido(FUNDING, cobertura(r[:-3]), "ETH")]),
         "funding_rate@binance ETH faltan los 3 ultimos de 288 desde 12-18 11:45Z"),
        (dict(coverages=[SerieDelLatido(LONG_SHORT, cobertura(r[140:]), "SOL", cobertura(r[140:], r[:234]))]),
         "long_short_ratio@binance SOL 94/234 de lo guardado desde 12-17 12:00Z"),
        (dict(coverages=[], eventos=[SerieDelLatido(LIQ, cobertura(liq[:-36], ventana=H74), "SOL",
                                                    cobertura(liq[:-36], liq[:-36], ventana=H74))]),
         "liquidations@binance SOL faltan los 36 ultimos de 888 desde 12-18 09:00Z"),
    ]
    for argumentos, texto in casos:
        estado, detalle = _coverage_heartbeat_detail(feed="metrics_5m", cutoff=T, rows=0, rejected=0, **argumentos)
        assert estado == "degraded" and alarma(detalle) == texto
        assert detalle.startswith("feed=metrics_5m,source_cutoff=2026-12-18T12:00:00+00:00,alarma=")
    m40 = timedelta(minutes=40)
    detalle = latido(SerieDelLatido("ohlcv_1min@binance:response40m", cobertura(rejilla(m40, M1)[:35], ventana=m40, paso=M1), "BTC"),
                     feed="ohlcv_1m", rejected=None)[1]
    assert alarma(detalle) == "ohlcv_1min@binance BTC 35/40 desde 12-18 11:55Z"


def test_con_todo_entero_el_detalle_es_el_de_siempre_byte_a_byte():
    assert latido((FUNDING, cobertura(rejilla()))) == ("ok", (
        "feed=metrics_5m,source_cutoff=2026-12-18T12:00:00+00:00,coverage=288/288,missing=0,"
        "sources=funding_rate@binance:response24h:288/288:m0,rows=0,rejected=0"))


def test_el_apagon_total_cabe_en_500_y_no_pierde_las_sumas():
    """15 series mudas y las 3 de liquidaciones: tres con nombre, el resto contado, y missing= (lo lee el humo) dentro."""
    etiquetas = ("open_interest_5min@binance", "open_interest_5min@bybit", "funding_rate@binance",
                 "predicted_funding_rate@binance", "long_short_ratio@binance")
    r, liq = rejilla(), rejilla(H74)
    series = [SerieDelLatido(f"{e}:response24h", cobertura([]), a, cobertura([], r) if e.startswith("long") else None)
              for e in etiquetas for a in ("BTC", "ETH", "SOL")]
    eventos = [SerieDelLatido(LIQ, cobertura([], ventana=H74), a, cobertura([], liq, ventana=H74)) for a in ("BTC", "ETH", "SOL")]
    estado, detalle = latido(*series, eventos=eventos)
    assert estado == "degraded" and len(detalle) == 500
    assert alarma(detalle).endswith("|y 15 mas") and alarma(detalle).count("|") == 3
    assert ",coverage=0/4320,missing=4320," in detalle


# --- el ciclo entero contra Postgres: cliente falso, tablas y latido de verdad ---

SIMBOLOS = (BTC, ETH, SOL)
METRICAS = ("open-interest-history", "funding-rate-history", "predicted-funding-rate-history")
# Cuantos cubos de 5 min se llenan de verdad en un dia normal (medidas del encargo de L5b).
LLENADO_LS = {BTC: 281, ETH: 281, SOL: 234}
LLENADO_LIQ = {BTC: 0.64, ETH: 0.64, SOL: 0.44}


def _con_huecos(marcas: list[int], fraccion: float) -> list[int]:
    """La fuente salta siempre los MISMOS cubos: depende de la marca y no de la pasada."""
    return [t for t in marcas if (t // 300 * 7919) % 1000 < fraccion * 1000]


class Proveedor:
    """Contesta la ventana pedida. ``recorta(ruta, simbolo, marcas, corte)`` decide que marcas vuelven."""

    def __init__(self, recorta=None):
        self.recorta = recorta or (lambda _ruta, _simbolo, marcas, _corte: marcas)

    async def history(self, ruta, simbolos, *, interval, start_ts, end_ts, convert_to_usd=False):
        assert interval == "5min"
        marcas = list(range((start_ts + 299) // 300 * 300, end_ts + 1, 300))
        salida = {}
        for simbolo in simbolos:
            canonico = next((k for k, v in config.BYBIT_SYMBOL_MAP.items() if v == simbolo), simbolo)
            suyas = marcas
            if ruta == "long-short-ratio-history":
                suyas = _con_huecos(marcas, LLENADO_LS[canonico] / 288)
            elif ruta == "liquidation-history":
                suyas = _con_huecos(marcas, LLENADO_LIQ[canonico])
            suyas = self.recorta(ruta, canonico, suyas, end_ts + 1)
            salida[simbolo] = [{"t": t, "o": 1, "h": 1, "l": 1, "c": 1} if ruta in METRICAS else
                               {"t": t, "l": 50.0, "s": 50.0, "r": 1.0} for t in suyas]
        return salida


@pytest.fixture
async def pool(monkeypatch):
    """Una conexion con el esquema del repo y todo deshecho al acabar; publish_snapshot y el macro no son de esta prueba."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = conn.transaction()
    await tx.start()

    async def nada(*_a, **_k):
        return None

    for nombre in ("publish_snapshot", "refresh_external_macro"):
        monkeypatch.setattr(ingest, nombre, nada)
    monkeypatch.setattr(ingest.asyncio, "sleep", nada)

    @asynccontextmanager
    async def adquirir():
        yield conn

    try:
        yield SimpleNamespace(acquire=adquirir, conn=conn)
    finally:
        await tx.rollback()
        await conn.close()


async def pasada(pool, proveedor, ahora: datetime) -> tuple[str, str]:
    await ingest.ingest_metrics_cycle(pool, proveedor, config.Settings(SYMBOLS=SIMBOLOS), now_utc=ahora)
    fila = await pool.conn.fetchrow("SELECT status, detail FROM pipeline_heartbeat WHERE service='ingest:metrics_5m'")
    return fila["status"], fila["detail"]


def _ultimos(marcas: list[int], n: int) -> list[int]:
    return marcas[-n:] if n else []


async def test_un_dia_normal_no_da_ninguna_alarma(pool):
    """24 h de pasadas (una por hora y tres seguidas), con los huecos de siempre en long/short y liquidaciones."""
    dia = datetime(2026, 12, 16, tzinfo=UTC)
    horas = [dia + timedelta(hours=h) for h in range(0, 24, 3)] + [dia + timedelta(hours=21, minutes=m) for m in (5, 10, 15)]
    estados = [await pasada(pool, Proveedor(), ahora + timedelta(seconds=15)) for ahora in horas]
    assert [e for e, _ in estados] == ["ok"] * len(horas), estados
    assert all("alarma=" not in d for _, d in estados)


async def test_el_12_18_da_alarma_en_la_primera_pasada_y_hasta_el_final(pool):
    """00:00-07:05Z: 1-18 de 288. Luego 207-217, y 170 a las 11:00Z. Liquidaciones: 68 a 60 % de lo guardado, 92 y 88."""
    dia = datetime(2026, 12, 18, tzinfo=UTC)
    vispera = dia - timedelta(minutes=5)
    assert (await pasada(pool, Proveedor(), vispera + timedelta(seconds=15)))[0] == "ok"

    def caida(densas: int, liquidaciones: float):
        def recorta(ruta, _simbolo, marcas, corte):
            if ruta == "liquidation-history":
                return _ultimos(marcas, round(len(marcas) * liquidaciones))
            return _ultimos([t for t in marcas if t >= corte - 86400], densas)
        return Proveedor(recorta)

    tramos = [((0, 0), 1, 0.68), ((0, 5), 2, 0.68), ((2, 0), 9, 0.64), ((7, 5), 18, 0.60),
              ((7, 10), 207, 0.92), ((9, 0), 217, 0.92), ((11, 0), 170, 0.88)]
    for (h, m), densas, liquidaciones in tramos:
        estado, detalle = await pasada(pool, caida(densas, liquidaciones), dia + timedelta(hours=h, minutes=m, seconds=15))
        assert estado == "degraded", (h, m, detalle)
        assert f" BTC {densas}/288 desde 12-17 " in alarma(detalle), detalle
        # Y llega al latido `ingest`, que es el que miran healthz y data_quality.
        junto = await pool.conn.fetchrow("SELECT status, detail FROM pipeline_heartbeat WHERE service='ingest'")
        assert junto["status"] == "degraded" and alarma(detalle) in junto["detail"]
        # La mitad de liquidaciones no toca su latido propio: contesto, y nada se rechazo.
        assert await pool.conn.fetchval("SELECT status FROM pipeline_heartbeat WHERE service=$1",
                                        ingest.LIQUIDATION_HISTORY_HEARTBEAT) == "ok"


@pytest.mark.parametrize(("fraccion", "estado"), [(0.60, "degraded"), (0.68, "degraded"), (0.88, "degraded"), (0.95, "ok")])
async def test_solo_las_liquidaciones_a_medias(pool, fraccion, estado):
    """Con las densas enteras, la alarma sale de las liquidaciones. Falta lo mas viejo: el final esta."""
    ahora = datetime(2026, 12, 18, 0, 0, 15, tzinfo=UTC)
    assert (await pasada(pool, Proveedor(), ahora - timedelta(minutes=5)))[0] == "ok"
    corto = Proveedor(lambda ruta, _s, marcas, _c: _ultimos(marcas, round(len(marcas) * fraccion))
                      if ruta == "liquidation-history" else marcas)
    assert (await pasada(pool, corto, ahora))[0] == estado


async def test_filas_repetidas_cuentan_una_vez(pool):
    """Una vez al dia la fuente manda 1.800 filas donde se piden 936: repetir no completa un dia a medias."""
    ahora = datetime(2026, 12, 18, 0, 0, 15, tzinfo=UTC)
    dobla = Proveedor(lambda ruta, _s, marcas, _c: marcas + marcas if ruta == "funding-rate-history" else marcas)
    estado, detalle = await pasada(pool, dobla, ahora)
    assert estado == "ok" and "'funding': 1872" in detalle, detalle
    media = Proveedor(lambda ruta, _s, marcas, _c: _ultimos(marcas, 200) * 2 if ruta == "funding-rate-history" else marcas)
    estado, detalle = await pasada(pool, media, ahora + timedelta(minutes=5))
    assert estado == "degraded" and f"{FUNDING}:600/864:m264" in detalle, detalle


async def test_un_activo_mudo_y_dos_enteros_en_el_ciclo(pool):
    ahora = datetime(2026, 12, 18, 0, 0, 15, tzinfo=UTC)
    sin_eth = Proveedor(lambda ruta, s, marcas, _c: [] if ruta == "funding-rate-history" and s == ETH else marcas)
    estado, detalle = await pasada(pool, sin_eth, ahora)
    assert estado == "degraded" and alarma(detalle) == "funding_rate@binance ETH 0/288 desde 12-17 00:00Z"


async def test_primer_arranque_en_el_ciclo(pool):
    """Tablas vacias: con la fuente entera, ok; y long/short a medias no se puede distinguir de sus huecos, ok tambien."""
    ahora = datetime(2026, 12, 18, 0, 0, 15, tzinfo=UTC)
    medio = Proveedor(lambda ruta, _s, marcas, _c: _ultimos(marcas, 100) if ruta == "long-short-ratio-history" else marcas)
    assert (await pasada(pool, medio, ahora))[0] == "ok"
    # En la pasada siguiente ya hay con que comparar: lo guardado son esos 100, y vuelven.
    assert (await pasada(pool, medio, ahora + timedelta(minutes=5)))[0] == "ok"


async def test_lo_guardado_se_lee_antes_de_escribir(pool, monkeypatch):
    """Si se leyera despues, la respuesta corta contaria como guardada y nunca faltaria nada."""
    orden = []
    lee, escribe = ingest._guardados_en_ventana, ingest.upsert_long_short

    async def lee_y_apunta(*a, **k):
        orden.append("lee")
        return await lee(*a, **k)

    async def escribe_y_apunta(*a, **k):
        orden.append("escribe")
        return await escribe(*a, **k)

    monkeypatch.setattr(ingest, "_guardados_en_ventana", lee_y_apunta)
    monkeypatch.setattr(ingest, "upsert_long_short", escribe_y_apunta)
    ahora = datetime(2026, 12, 18, 0, 0, 15, tzinfo=UTC)
    await pasada(pool, Proveedor(), ahora)
    assert orden == ["lee", "escribe"]
    guardados = await lee(pool.conn, SIMBOLOS, desde_long_short=ahora - DIA, desde_liquidaciones=ahora - H74, hasta=ahora)
    assert {k: len(v) for k, v in guardados.items() if k[0] == "long_short_ratio"}.keys() == {
        ("long_short_ratio", s) for s in SIMBOLOS}

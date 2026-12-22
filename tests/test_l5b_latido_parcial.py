"""L5b · una caida PARCIAL del proveedor se ve en la primera pasada, por serie y activo, y no apaga la mesa.

El 2026-12-18 el proveedor contesto de 1 a 18 de 288 cubos durante siete horas y ingest:metrics_5m dijo «ok». Nuestra
tabla estaba entera: lo corto era la respuesta, no el dato. Son dos preguntas y dos latidos (L5b-R2): `ingest` dice si el
dato esta llegando AHORA (los cubos mas nuevos, vengan de esta respuesta o de antes) y manda en healthz y en la mesa;
`proveedor` dice si la respuesta vino entera, y es informativo: lo avisa el vigia. Aqui van las dos reglas (LATIDO_* de
app/config.py) y, contra Postgres, el ciclo entero de un dia malo y uno bueno con healthz, la mesa y el vigia detras.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest

from app import ai_context, api, config, db, ingest
from app.bot import vigia
from app.data_gaps import CadenceCoverage
from app.ingest import (
    SerieDelLatido,
    _cobertura_de,
    _coverage_heartbeat_detail,
    _latido_del_proveedor,
    _lo_que_hay,
)
from app.rutas import operacion as rutas_operacion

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
    """El de `ingest`: ¿llega el dato ahora?"""
    return _coverage_heartbeat_detail(feed=feed, cutoff=T, rows=0, coverages=list(series), rejected=rejected,
                                      eventos=eventos)


def proveedor(*series):
    """El informativo: ¿vino entera la respuesta?"""
    return _latido_del_proveedor([SerieDelLatido(*s) for s in series])


# --- densas: 90 % de 288 = 259,2, asi que 259 degrada y 260 no ---

@pytest.mark.parametrize(("n", "estado"), [(1, "degraded"), (18, "degraded"), (259, "degraded"), (260, "ok"), (288, "ok")])
def test_densa_por_fraccion(n, estado):
    c = cobertura(salteados(n, rejilla()))
    assert c.observed_buckets == n and ingest._ausentes_al_final(c) == 0
    assert proveedor((FUNDING, c))[0] == estado
    assert latido((FUNDING, c))[0] == "ok"  # el mas nuevo esta: el dato llega


@pytest.mark.parametrize(("ausentes", "estado"), [(0, "ok"), (2, "ok"), (3, "degraded"), (4, "degraded")])
def test_densa_por_los_mas_nuevos(ausentes, estado):
    c = cobertura(rejilla()[: 288 - ausentes])
    assert ingest._ausentes_al_final(c) == ausentes
    assert latido((FUNDING, c))[0] == estado


def test_tres_ausentes_en_medio_no_son_los_mas_nuevos():
    r = rejilla()
    assert latido((FUNDING, cobertura(r[:100] + r[103:])))[0] == "ok"


@pytest.mark.parametrize(("ausentes", "ya", "estado"), [
    (2, 0, "ok"), (3, 0, "degraded"), (4, 0, "degraded"), (4, 1, "degraded"), (4, 2, "ok"), (288, 288, "ok"), (288, 285, "degraded")])
def test_ausente_es_que_no_vino_ni_estaba_guardado(ausentes, ya, estado):
    """``ya``: cuantos de los que no vinieron estaban en la tabla (los mas viejos). Con 4 sin venir y 1 guardado faltan 3."""
    r = rejilla()
    respuesta = cobertura(r[: 288 - ausentes])
    guardados = set(r[288 - ausentes: 288 - ausentes + ya])
    llegado = _lo_que_hay(respuesta, ya=guardados)
    assert ingest._ausentes_al_final(llegado) == ausentes - ya
    # rejected=None: aqui no se mira la serie muda, que tiene su regla (la de antes de L5b).
    assert latido(SerieDelLatido(FUNDING, respuesta, "BTC", None, llegado), rejected=None)[0] == estado


def test_la_serie_muda_degrada_aunque_lo_guardado_este_entero():
    """Lo que ya era degraded antes de L5b por otra razon sigue igual: una serie sin ningun cubo es una caida."""
    r = rejilla()
    muda = SerieDelLatido(FUNDING, cobertura([]), "BTC", None, _lo_que_hay(cobertura([]), ya=set(r)))
    estado, detalle = latido(muda)
    assert estado == "degraded" and f",muda={FUNDING}," in detalle and "alarma=" not in detalle
    assert proveedor(muda) == ("degraded", "funding_rate@binance BTC 0/288 desde 12-17 12:00Z")


def test_un_activo_mudo_no_lo_tapan_los_otros_dos():
    """La suma da 576 de 864 y por etiqueta parece un hueco: se juzga cada activo."""
    llena, muda = cobertura(rejilla()), cobertura([])
    trio = [SerieDelLatido(FUNDING, c, a) for a, c in (("BTC", llena), ("ETH", muda), ("SOL", llena))]
    assert latido(*trio)[0] == proveedor(*trio)[0] == "degraded"
    escasa = cobertura(salteados(200, rejilla()))  # y sin callarse del todo: (288 + 200 + 288) / 864 = 89,8 %
    assert proveedor(*(SerieDelLatido(FUNDING, c, a) for a, c in (("BTC", llena), ("ETH", escasa), ("SOL", llena))))[0] == "degraded"
    enteras = [SerieDelLatido(FUNDING, llena, a) for a in ("BTC", "ETH", "SOL")]
    assert latido(*enteras)[0] == "ok" and proveedor(*enteras) == ("ok", "respuesta entera")


def test_la_fraccion_no_tiene_error_de_redondeo():
    """0,90 en coma flotante decide igual que con enteros en todas las ventanas que se usan (40, 288 y 888 cubos)."""
    for n in range(1, 1000):
        for o in range(max(0, n * 9 // 10 - 1), min(n, n * 9 // 10 + 2) + 1):
            assert (o < config.LATIDO_COBERTURA_MIN * n) == (10 * o < 9 * n), (o, n)


# --- ohlcv: 90 % de 40 minutos = 36 ---

@pytest.mark.parametrize(("n", "estado"), [(0, "degraded"), (35, "degraded"), (36, "ok"), (40, "ok")])
def test_ohlcv_por_los_minutos_de_la_respuesta(n, estado):
    """Con la tabla entera solo cambia `proveedor`. Con la tabla igual de corta que la respuesta, tambien `ingest`."""
    ventana = timedelta(minutes=40)
    respuesta = cobertura(rejilla(ventana, M1)[:n], ventana=ventana, paso=M1)
    for guardada, ingesta in ((cobertura(rejilla(paso=M1), paso=M1), "ok" if n else "degraded"),
                              (cobertura(rejilla(paso=M1)[: 1400 + n], paso=M1), estado)):
        series = [SerieDelLatido("ohlcv_1min@binance:persisted24h", guardada, "BTC"),
                  SerieDelLatido("ohlcv_1min@binance:response40m", respuesta, "BTC", None, _lo_que_hay(guardada, desde=T - ventana))]
        assert proveedor(*series)[0] == estado
        assert latido(*series, feed="ohlcv_1m", rejected=None)[0] == ingesta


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
    serie = SerieDelLatido(LONG_SHORT, cobertura(guardados), "SOL", cobertura(guardados, guardados))
    assert latido(serie)[0] == proveedor(serie)[0] == "ok"


@pytest.mark.parametrize(("vuelven", "estado"), [(140, "degraded"), (210, "degraded"), (211, "ok"), (234, "ok")])
def test_long_short_contra_lo_guardado(vuelven, estado):
    """140 de 234 es el 60 %; el 90 % de 234 son 210,6."""
    guardados = salteados(234, rejilla())
    vueltos = salteados(vuelven, guardados)
    c = cobertura(vueltos)
    assert ingest._ausentes_al_final(c) < config.LATIDO_AUSENTES_LONG_SHORT
    serie = SerieDelLatido(LONG_SHORT, c, "SOL", cobertura(vueltos, guardados))
    assert proveedor(serie)[0] == estado and latido(serie)[0] == "ok"


@pytest.mark.parametrize(("ausentes", "estado"), [(5, "ok"), (6, "degraded")])
def test_long_short_por_los_mas_nuevos(ausentes, estado):
    vueltos = rejilla()[: 288 - ausentes]
    assert latido(SerieDelLatido(LONG_SHORT, cobertura(vueltos), "BTC", cobertura(vueltos, vueltos)))[0] == estado


def test_cubos_nuevos_no_tapan_que_lo_guardado_no_volvio():
    """Tras una parada nuestra de 12 h: 144 guardados que no vuelven y 144 nuevos. Contando filas pareceria entero."""
    r = rejilla()
    assert proveedor(SerieDelLatido(LONG_SHORT, cobertura(r[144:]), "BTC", cobertura(r[144:], r[:144])))[0] == "degraded"
    assert proveedor(SerieDelLatido(LONG_SHORT, cobertura(r), "BTC", cobertura(r, r[:144])))[0] == "ok"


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
    serie = SerieDelLatido(LIQ, c, "SOL", cobertura(vueltos, guardados, ventana=H74))
    assert proveedor(serie)[0] == estado and latido(eventos=[serie])[0] == "ok"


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
    for contra in (vacio, cobertura(vueltos, vueltos[-4:])):
        serie = SerieDelLatido(LONG_SHORT, cobertura(vueltos), "SOL", contra)
        assert latido(serie)[0] == proveedor(serie)[0] == "ok"


# --- el detalle: que serie, cuantos de cuantos y desde cuando ---

def alarma(detalle: str) -> str:
    return detalle.split(",alarma=", 1)[1].split(",", 1)[0]


def test_los_textos_dicen_serie_cuantos_y_desde_cuando():
    r, liq, m40 = rejilla(), rejilla(H74), timedelta(minutes=40)
    cortas = [
        # Volvieron los 18 mas nuevos: lo que falta empieza donde empieza la ventana.
        (SerieDelLatido(FUNDING, cobertura(r[-18:]), "BTC"), "funding_rate@binance BTC 18/288 desde 12-17 12:00Z"),
        # Volvieron los 18 mas viejos: la respuesta sigue callada desde entonces.
        (SerieDelLatido(FUNDING, cobertura(r[:18]), "BTC"), "funding_rate@binance BTC 18/288 desde 12-17 13:30Z"),
        (SerieDelLatido(LONG_SHORT, cobertura(r[140:]), "SOL", cobertura(r[140:], r[:234])),
         "long_short_ratio@binance SOL 94/234 de lo guardado desde 12-17 12:00Z"),
        (SerieDelLatido("ohlcv_1min@binance:response40m", cobertura(rejilla(m40, M1)[:35], ventana=m40, paso=M1), "BTC"),
         "ohlcv_1min@binance BTC 35/40 desde 12-18 11:55Z"),
    ]
    for serie, texto in cortas:
        assert proveedor(serie) == ("degraded", texto)
    no_llegan = [
        (dict(coverages=[SerieDelLatido(FUNDING, cobertura(r[:-3]), "ETH")]),
         "funding_rate@binance ETH faltan los 3 ultimos de 288 desde 12-18 11:45Z"),
        (dict(coverages=[], eventos=[SerieDelLatido(LIQ, cobertura(liq[:-36], ventana=H74), "SOL",
                                                    cobertura(liq[:-36], liq[:-36], ventana=H74))]),
         "liquidations@binance SOL faltan los 36 ultimos de 888 desde 12-18 09:00Z"),
    ]
    for argumentos, texto in no_llegan:
        estado, detalle = _coverage_heartbeat_detail(feed="metrics_5m", cutoff=T, rows=0, rejected=0, **argumentos)
        assert estado == "degraded" and alarma(detalle) == texto
        assert detalle.startswith("feed=metrics_5m,source_cutoff=2026-12-18T12:00:00+00:00,alarma=")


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
    # Y los dos componentes de `proveedor` caben enteros en el resumen, que tambien se corta a 500.
    largas = [SerieDelLatido(LONG_SHORT, cobertura(r[:1]), a, cobertura(r[:1], r)) for a in ("BTC", "ETH", "SOL")]
    texto = proveedor(*largas, *series)[1]
    assert texto.count("de lo guardado") == 3 and texto.endswith("|y 15 mas")
    assert len(f"metrics_5m=degraded:{texto};ohlcv_1m=degraded:{texto}") <= 500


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
        paso = {"5min": 300, "1min": 60}[interval]
        marcas = list(range((start_ts + paso - 1) // paso * paso, end_ts + 1, paso))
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
                               {"t": t, "o": 1, "h": 1, "l": 1, "c": 1, "v": 1, "bv": 1, "tx": 1, "btx": 1} if paso == 60 else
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


async def fila(pool, servicio: str) -> tuple[str, str] | None:
    f = await pool.conn.fetchrow("SELECT status, detail FROM pipeline_heartbeat WHERE service = $1", servicio)
    return f and (f["status"], f["detail"])


async def pasada(pool, fuente, ahora: datetime) -> tuple[str, str]:
    await ingest.ingest_metrics_cycle(pool, fuente, config.Settings(SYMBOLS=SIMBOLOS), now_utc=ahora)
    return await fila(pool, "ingest:metrics_5m")


async def minuto(pool, fuente, ahora: datetime) -> tuple[str, str]:
    await ingest.ingest_ohlcv_cycle(pool, fuente, config.Settings(SYMBOLS=SIMBOLOS), now_utc=ahora)
    return await fila(pool, "ingest:ohlcv_1m")


async def healthz(pool, monkeypatch) -> dict:
    """/api/healthz de verdad sobre la misma conexion, con lo que no es la ingesta en su sitio."""
    ahora = await pool.conn.fetchval("SELECT now()")
    for servicio in ("ws", "scalp", "daily"):
        await db.heartbeat(pool.conn, servicio)
    for simbolo in api.SETTINGS.SYMBOLS:
        await pool.conn.execute("INSERT INTO metrics_snapshot(symbol, ts, whale_label, regime_label) VALUES($1, $2, '-', '-')"
                                " ON CONFLICT DO NOTHING", simbolo, ahora)
    monkeypatch.setattr(api.app.state, "pool", pool, raising=False)
    return await rutas_operacion.health(SimpleNamespace(app=api.app))


def _ultimos(marcas: list[int], n: int) -> list[int]:
    return marcas[-n:] if n else []


async def test_un_dia_normal_no_da_ninguna_alarma(pool):
    """24 h de pasadas (una por hora y tres seguidas), con los huecos de siempre en long/short y liquidaciones."""
    dia = datetime(2026, 12, 16, tzinfo=UTC)
    horas = [dia + timedelta(hours=h) for h in range(0, 24, 3)] + [dia + timedelta(hours=21, minutes=m) for m in (5, 10, 15)]
    estados = [await pasada(pool, Proveedor(), ahora + timedelta(seconds=15)) for ahora in horas]
    assert [e for e, _ in estados] == ["ok"] * len(horas), estados
    assert all("alarma=" not in d for _, d in estados)


def caida(densas: int, liquidaciones: float) -> Proveedor:
    """Vuelven los ``densas`` cubos mas nuevos de las 24 h y esa fraccion de las liquidaciones: el 12-18."""
    def recorta(ruta, _simbolo, marcas, corte):
        if ruta == "liquidation-history":
            return _ultimos(marcas, round(len(marcas) * liquidaciones))
        return _ultimos([t for t in marcas if t >= corte - 86400], densas)
    return Proveedor(recorta)


async def test_el_12_18_lo_dice_proveedor_desde_la_primera_pasada_y_la_mesa_sigue(pool, monkeypatch):
    """00:00-07:05Z: 1-18 de 288. Luego 207-217, y 170 a las 11:00Z. Liquidaciones: 68 a 60 % de lo guardado, 92 y 88.
    La tabla estaba entera (12 de 12 cubos cada hora): `ingest`, healthz y la mesa no cambian; el vigia avisa una vez."""
    dia = datetime(2026, 12, 18, tzinfo=UTC)
    vispera = dia - timedelta(minutes=5, seconds=-15)
    assert (await pasada(pool, Proveedor(), vispera))[0] == "ok"
    assert (await minuto(pool, Proveedor(), vispera))[0] == "ok"
    assert await fila(pool, "proveedor") == ("ok", "metrics_5m=ok:respuesta entera;ohlcv_1m=ok:respuesta entera")

    memoria, avisos = None, {}
    tramos = [((0, 0), 1, 0.68), ((0, 5), 2, 0.68), ((0, 10), 3, 0.68), ((0, 15), 4, 0.68), ((0, 20), 5, 0.68), ((2, 0), 9, 0.64),
              ((7, 5), 18, 0.60), ((7, 10), 207, 0.92), ((9, 0), 217, 0.92), ((11, 0), 170, 0.88)]
    vistos = []
    # Las de en medio (de 00:20 a 02:00Z...) las llena la fuente en la realidad; aqui se guardan antes de cada tramo.
    for (h, m), densas, liquidaciones in tramos:
        ahora = dia + timedelta(hours=h, minutes=m, seconds=15)
        if vistos and ahora - vistos[-1] > timedelta(minutes=5):
            await pasada(pool, Proveedor(), ahora - timedelta(minutes=5))
        vistos.append(ahora)
        estado, detalle = await pasada(pool, caida(densas, liquidaciones), ahora)
        assert estado == "ok" and "alarma=" not in detalle and "muda=" not in detalle, (h, m, detalle)
        corto, texto = await fila(pool, "proveedor")
        assert corto == "degraded" and texto.startswith("metrics_5m=degraded:open_interest_5min@binance BTC "
                                                        f"{densas}/288 desde 12-17 "), (h, m, texto)
        assert await fila(pool, ingest.LIQUIDATION_HISTORY_HEARTBEAT) and (await fila(pool, ingest.LIQUIDATION_HISTORY_HEARTBEAT))[0] == "ok"
        salud = await healthz(pool, monkeypatch)
        assert salud["status"] == "ok", salud
        assert {i["service"]: i["failing"] for i in salud["informative_services"] if i["service"] == "proveedor"} == {"proveedor": True}
        # La mesa: sin la penalizacion de 40 puntos, para los tres.
        for simbolo in SIMBOLOS:
            assert (await ai_context.data_confidence_row(pool.conn, simbolo))["collectors_stale"] is False
        # El vigia, encadenado como en pasada().
        ojos = {"api": True, "healthz": salud}
        memoria = vigia.recuerda(ahora, ojos, memoria)
        actuales = vigia._ojos(ahora, ojos, memoria)
        nuevos, resueltos, _ = vigia.transicion(avisos, actuales)
        assert set(nuevos) == ({"proveedor"} if (h, m) == (0, 20) else set()) and not resueltos, (h, m, nuevos)
        avisos |= nuevos
    assert "contesta a medias desde hace 20 min (00:00Z): open_interest_5min@binance BTC 5/288 desde 12-17 " in avisos["proveedor"]
    # Se recupera: el latido vuelve a ok y el aviso se cierra.
    ahora = dia + timedelta(hours=11, minutes=5, seconds=15)
    await pasada(pool, Proveedor(), ahora)
    ojos = {"api": True, "healthz": await healthz(pool, monkeypatch)}
    memoria = vigia.recuerda(ahora, ojos, memoria)
    assert vigia.transicion(avisos, vigia._ojos(ahora, ojos, memoria)) == ({}, ["proveedor"], [])


@pytest.mark.parametrize(("ausentes", "estado"), [(2, "ok"), (3, "degraded"), (4, "degraded")])
@pytest.mark.parametrize("activos", [(ETH,), SIMBOLOS])
async def test_si_faltan_los_mas_nuevos_el_dato_no_llega_y_healthz_lo_dice(pool, monkeypatch, ausentes, estado, activos):
    """Ni vinieron ni estaban guardados. Un activo basta; `proveedor` sigue en ok, porque vino mas del 90 %."""
    ahora = datetime(2026, 12, 18, 6, 0, 15, tzinfo=UTC)
    assert (await pasada(pool, Proveedor(), ahora - timedelta(minutes=5 * ausentes)))[0] == "ok"
    await minuto(pool, Proveedor(), ahora)
    calla = Proveedor(lambda ruta, s, marcas, corte: [t for t in marcas if t < corte - 300 * ausentes]
                      if ruta == "funding-rate-history" and s in activos else marcas)
    obtenido, detalle = await pasada(pool, calla, ahora)
    assert obtenido == estado, detalle
    if estado == "degraded":
        nombres = {BTC: "BTC", ETH: "ETH", SOL: "SOL"}
        desde = ahora - timedelta(minutes=5 * ausentes, seconds=15)
        assert alarma(detalle) == "|".join(
            f"funding_rate@binance {nombres[a]} faltan los {ausentes} ultimos de 288 desde {desde:%m-%d %H:%MZ}" for a in activos)
    assert (await fila(pool, "proveedor"))[0] == "ok"
    assert (await healthz(pool, monkeypatch))["status"] == estado


async def test_ohlcv_corto_con_la_tabla_entera_y_con_la_tabla_corta(pool):
    ahora = datetime(2026, 12, 18, 6, 0, 5, tzinfo=UTC)
    viejos = Proveedor(lambda _r, _s, marcas, corte: [t for t in marcas if t < corte - 300])
    assert (await minuto(pool, Proveedor(), ahora))[0] == "ok"
    # Un minuto despues solo vuelven los viejos: la respuesta es corta (35 de 40), la tabla tiene 39 de 40.
    assert (await minuto(pool, viejos, ahora + timedelta(minutes=1)))[0] == "ok"
    assert (await fila(pool, "proveedor:ohlcv_1m")) == ("degraded", "|".join(
        f"ohlcv_1min@binance {a} 35/40 desde 12-18 05:56Z" for a in ("BTC", "ETH", "SOL")))
    # Y a los cinco minutos de no llegar ninguno nuevo, faltan de verdad: 35 de los ultimos 40.
    estado, detalle = await minuto(pool, viejos, ahora + timedelta(minutes=5))
    assert estado == "degraded" and alarma(detalle).startswith("ohlcv_1min@binance BTC 35/40 desde 12-18 06:00Z|"), detalle


async def test_los_dos_ciclos_comparten_proveedor_sin_pisarse(pool):
    """Una respuesta corta de metricas no la borra el ciclo de ohlcv, que corre cada minuto."""
    ahora = datetime(2026, 12, 18, 6, 0, 15, tzinfo=UTC)
    await pasada(pool, Proveedor(), ahora - timedelta(minutes=5))
    # Primer arranque: falta un componente. No es una respuesta corta y el vigia no dice nada.
    primero = await pool.conn.fetchrow("SELECT service, status, detail FROM pipeline_heartbeat WHERE service = 'proveedor'")
    assert primero["status"] == "degraded" and vigia.respuesta_corta({"services": [dict(primero)]}) is None
    await pasada(pool, caida(10, 0.9), ahora)
    assert (await minuto(pool, Proveedor(), ahora + timedelta(minutes=1)))[0] == "ok"
    estado, detalle = await fila(pool, "proveedor")
    assert estado == "degraded" and detalle.endswith(";ohlcv_1m=ok:respuesta entera") and "BTC 10/288" in detalle


async def test_proveedor_se_escribe_con_los_datos_o_no_se_escribe(pool, monkeypatch):
    """La misma transaccion: si el ciclo se deshace, `proveedor` no cuenta una respuesta que no se guardo."""
    ahora = datetime(2026, 12, 18, 6, 0, 15, tzinfo=UTC)
    await pasada(pool, Proveedor(), ahora - timedelta(minutes=5))
    antes = await fila(pool, "proveedor:metrics_5m")
    late = ingest._late_el_proveedor

    async def late_y_cae(*a, **k):
        await late(*a, **k)
        assert (await fila(pool, "proveedor:metrics_5m"))[0] == "degraded"
        raise RuntimeError("cae despues de latir")

    monkeypatch.setattr(ingest, "_late_el_proveedor", late_y_cae)
    with pytest.raises(RuntimeError):
        await pasada(pool, caida(10, 0.9), ahora)
    assert await fila(pool, "proveedor:metrics_5m") == antes


@pytest.mark.parametrize(("fraccion", "estado"), [(0.60, "degraded"), (0.68, "degraded"), (0.88, "degraded"), (0.95, "ok")])
async def test_solo_las_liquidaciones_a_medias(pool, fraccion, estado):
    """Con las densas enteras, lo dice `proveedor` por las liquidaciones. Falta lo mas viejo: el final esta."""
    ahora = datetime(2026, 12, 18, 0, 0, 15, tzinfo=UTC)
    assert (await pasada(pool, Proveedor(), ahora - timedelta(minutes=5)))[0] == "ok"
    corto = Proveedor(lambda ruta, _s, marcas, _c: _ultimos(marcas, round(len(marcas) * fraccion))
                      if ruta == "liquidation-history" else marcas)
    assert (await pasada(pool, corto, ahora))[0] == "ok"
    assert (await fila(pool, "proveedor:metrics_5m"))[0] == estado


async def test_filas_repetidas_cuentan_una_vez(pool):
    """Una vez al dia la fuente manda 1.800 filas donde se piden 936: repetir no completa un dia a medias."""
    ahora = datetime(2026, 12, 18, 0, 0, 15, tzinfo=UTC)
    dobla = Proveedor(lambda ruta, _s, marcas, _c: marcas + marcas if ruta == "funding-rate-history" else marcas)
    estado, detalle = await pasada(pool, dobla, ahora)
    assert estado == "ok" and "'funding': 1872" in detalle, detalle
    media = Proveedor(lambda ruta, _s, marcas, _c: _ultimos(marcas, 200) * 2 if ruta == "funding-rate-history" else marcas)
    estado, detalle = await pasada(pool, media, ahora + timedelta(minutes=5))
    assert estado == "ok" and f"{FUNDING}:600/864:m264" in detalle, detalle
    assert (await fila(pool, "proveedor:metrics_5m"))[1].startswith("funding_rate@binance BTC 200/288 desde ")


async def test_un_activo_mudo_y_dos_enteros_en_el_ciclo(pool):
    ahora = datetime(2026, 12, 18, 0, 0, 15, tzinfo=UTC)
    sin_eth = Proveedor(lambda ruta, s, marcas, _c: [] if ruta == "funding-rate-history" and s == ETH else marcas)
    estado, detalle = await pasada(pool, sin_eth, ahora)
    assert estado == "degraded" and alarma(detalle) == "funding_rate@binance ETH 0/288 desde 12-17 00:00Z"
    assert await fila(pool, "proveedor:metrics_5m") == ("degraded", "funding_rate@binance ETH 0/288 desde 12-17 00:00Z")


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
    guardados = await lee(pool.conn, SIMBOLOS, desde=ahora - DIA, desde_liquidaciones=ahora - H74, hasta=ahora)
    assert guardados.keys() == {(tabla, s) for s in SIMBOLOS for tabla in (*ingest.TABLA_DE_LA_SERIE.values(), "liquidations")}
    assert all(len(guardados[(tabla, s)]) == 287 for s in SIMBOLOS for tabla in ("open_interest", "oi_bybit", "funding_rate"))

"""L26 · Z3-10: un horizonte de k intervalos pide k+1 cierres, uno en cada fecha de su rejilla.

``cross_asset`` tomaba los 12, 48 o 288 ultimos cierres que hubiera: k-1 retornos (55 min con la
etiqueta 1h), y con una vela ausente se iba mas atras sin decirlo. Ahora:

- la ventana acaba en la ultima vela de 5 min CERRADA al corte y empieza k velas antes;
- el cierre de una vela es el de su ultimo minuto; sin ese minuto la vela no tiene cierre;
- si falta una sola, fuerza relativa, correlacion y beta de ese horizonte son None. Los
  horizontes que no la tocan se miden igual.
"""

from __future__ import annotations

import asyncio
import math
import os
import random
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from app.config import WS_SYMBOL_MAP
from app.scalp_logic import _beta, _binned, _pearson, cross_asset

CORTE = datetime(2026, 9, 1, 16, tzinfo=UTC)
CINCO = timedelta(minutes=5)
ULTIMA = CORTE - CINCO  # la vela de las 15:55 cierra justo a las 16:00
ACTIVOS = list(WS_SYMBOL_MAP)
BASE = next(s for s in ACTIVOS if s.startswith("BTC"))
OTRO = next(s for s in ACTIVOS if s.startswith("ETH"))
TERCERO = next(s for s in ACTIVOS if s not in (BASE, OTRO))
HORIZONTES = {"1h": 12, "4h": 48, "24h": 288}


class Precios:
    """Conexion que sirve velas de 5 min ya agrupadas, como las devuelve la consulta."""

    def __init__(self, series, orden=None):
        self.series, self.orden = series, orden

    async def fetch(self, sql, simbolo, *args):
        filas = [{"b": b, "c": c} for b, c in self.series[simbolo].items()]
        return self.orden(filas) if self.orden else filas


def _series(n=289, ultima=ULTIMA, semilla=7):
    azar = random.Random(semilla)
    salida = {}
    for s in ACTIVOS:
        p, serie = 100.0, {}
        for i in range(n - 1, -1, -1):
            p *= math.exp(azar.gauss(0, 0.002))
            serie[ultima - CINCO * i] = p
        salida[s] = serie
    return salida


def _mide(series, simbolo=OTRO, corte=CORTE, orden=None):
    return asyncio.run(cross_asset(Precios(series, orden), simbolo, as_of=corte))


def _tres(r, h):
    otra = "btc" if r["symbol"] != BASE else "eth"
    return r["relative_strength_vs_base_pct"][h], r["correlation"][h][otra], r["beta_vs_base"][h]


# (a) REGRESION: la prueba original de Z3-10 ----------------------------------------------------
def test_a_una_hora_incluye_el_primero_de_los_doce_retornos():
    # Trece cierres seguidos; el activo sube de 100 a 110 en el PRIMER intervalo. Salia 0 %.
    trece = {
        s: {CORTE - CINCO * (13 - i): 110.0 if s == OTRO and i >= 1 else 100.0 for i in range(13)}
        for s in ACTIVOS
    }
    assert _mide(trece)["relative_strength_vs_base_pct"]["1h"] == 10.0


@pytest.mark.parametrize("h", HORIZONTES)
def test_a_cada_horizonte_usa_sus_k_retornos(h):
    # La cifra, contra la definicion: k+1 cierres de la rejilla y los k retornos entre ellos.
    series, k = _series(), HORIZONTES[h]
    c = {s: [series[s][ULTIMA - CINCO * i] for i in range(k, -1, -1)] for s in ACTIVOS}
    ret = {s: [math.log(b / a) for a, b in zip(v, v[1:], strict=False)] for s, v in c.items()}
    assert len(ret[OTRO]) == k
    r = _mide(series)
    assert _tres(r, h) == (
        round((c[OTRO][-1] / c[BASE][-1] / (c[OTRO][0] / c[BASE][0]) - 1) * 100, 3),
        _pearson(ret[OTRO], ret[BASE]),
        _beta(ret[OTRO], ret[BASE]),
    )


# (b) AUSENTE: una vela al principio, en medio y al final de cada horizonte ----------------------
@pytest.mark.parametrize("simbolo", [OTRO, BASE], ids=["falta-el-activo", "falta-la-base"])
@pytest.mark.parametrize("donde", ["principio", "medio", "final"])
@pytest.mark.parametrize("h", HORIZONTES)
def test_b_una_vela_ausente_anula_solo_los_horizontes_que_la_contienen(h, donde, simbolo):
    k = HORIZONTES[h]
    atras = {"principio": k, "medio": k // 2, "final": 0}[donde]
    series = _series(n=400)  # sobran velas mas viejas: la base las usaba para rellenar la cuenta
    del series[simbolo][ULTIMA - CINCO * atras]
    # HAL-2 (SLB-N1): sin la ultima, pasado el minuto en que aun puede estar llegando
    r, completa = (_mide(s, corte=CORTE + timedelta(minutes=1)) for s in (series, _series(n=400)))
    for otro_h, otro_k in HORIZONTES.items():
        if atras <= otro_k:
            assert _tres(r, otro_h) == (None, None, None), otro_h
        else:
            assert _tres(r, otro_h) == _tres(completa, otro_h), otro_h
            assert None not in _tres(r, otro_h)


def test_b_el_hueco_de_un_tercero_no_borra_lo_medido_entre_los_otros_dos():
    series = _series()
    del series[TERCERO][ULTIMA - CINCO * 5]
    r, completa = _mide(series), _mide(_series())
    for h in HORIZONTES:
        assert _tres(r, h) == _tres(completa, h)
        assert r["correlation"][h][TERCERO.split("USDT")[0].lower()] is None


def test_b_la_base_tambien_se_calla_su_beta_sin_velas():
    assert _tres(_mide(_series(), BASE), "1h")[2] == 1.0
    series = _series()
    del series[BASE][ULTIMA]
    r = _mide(series, BASE, CORTE + timedelta(minutes=1))
    assert [_tres(r, h) for h in HORIZONTES] == [(None, None, None)] * 3


@pytest.mark.parametrize("valor", [None, 0.0, -1.0])
def test_b_un_cierre_que_no_es_un_precio_cuenta_como_ausente(valor):
    series = _series()
    series[OTRO][ULTIMA - CINCO * 12] = valor
    r = _mide(series)
    assert [_tres(r, h) for h in HORIZONTES] == [(None, None, None)] * 3


# (b) FUERA DE ORDEN y REPETIDA ------------------------------------------------------------------
def test_b_el_orden_y_las_filas_repetidas_no_cambian_la_cifra():
    bien = _mide(_series())
    assert _mide(_series(), orden=lambda f: f[::-1]) == bien
    assert _mide(_series(), orden=lambda f: f + f) == bien


# (b) BORDE EXACTO -------------------------------------------------------------------------------
@pytest.mark.parametrize("h", HORIZONTES)
def test_b_borde_k_mas_uno_cierres_si_y_k_no(h):
    k = HORIZONTES[h]
    assert None not in _tres(_mide(_series(n=k + 1)), h)
    assert _tres(_mide(_series(n=k)), h) == (None, None, None)


def test_b_borde_la_vela_cuenta_desde_el_segundo_en_que_cierra():
    series = _series()
    # A las 15:59:59 la de las 15:55 sigue abierta: la ventana acaba en la de las 15:50 y le
    # falta su primer cierre de 24h; a las 16:00:00 ya es la ultima.
    antes = _mide(series, corte=CORTE - timedelta(seconds=1))
    sin_ultima = {s: {b: c for b, c in v.items() if b != ULTIMA} for s, v in series.items()}
    assert _tres(antes, "1h") == _tres(_mide(sin_ultima, corte=CORTE - timedelta(seconds=1)), "1h")
    assert _tres(antes, "24h") == (None, None, None)
    assert None not in _tres(_mide(series), "24h")
    assert _tres(antes, "1h") != _tres(_mide(series), "1h")


def test_b_la_vela_abierta_no_acorta_el_horizonte():
    # Corte 16:02: la vela de las 16:00 esta a medias. Contarla dejaba 1h en 57 minutos.
    series = _series()
    for s in ACTIVOS:
        series[s][CORTE] = 1e6 if s == OTRO else 1.0
    assert _mide(series, corte=CORTE + timedelta(minutes=2))["relative_strength_vs_base_pct"] == (
        _mide(_series())["relative_strength_vs_base_pct"]
    )


# (b) CON LA BASE DE DATOS: la consulta de verdad, minuto a minuto ---------------------------------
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


async def _minutos(c, desde, hasta):
    """Velas de 1 min en [desde, hasta); el activo sube 10 en el minuto que cierra a corte-1h."""
    n = int((hasta - desde).total_seconds() // 60)
    salto = CORTE - timedelta(minutes=60)
    await c.executemany(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
        "VALUES($1,$2,'1min',$3,$3,$3,$3,1,1,1,1)",
        [
            (t, s, 110.0 if s == OTRO and t >= salto else 100.0)
            for s in ACTIVOS
            for t in (desde + timedelta(minutes=i) for i in range(n))
        ],
    )


async def _rs(c, corte=CORTE):
    return (await cross_asset(c, OTRO, corte))["relative_strength_vs_base_pct"]


@pytest.mark.asyncio
async def test_db_24h_encuentra_su_cierre_inicial_en_cualquier_segundo(conn):
    await _minutos(conn, CORTE - timedelta(hours=24, minutes=5), CORTE + timedelta(minutes=5))
    # El corte recorre la vela entera: la consulta tiene que alcanzar siempre el cierre inicial.
    for segundos in (0, 1, 59, 60, 150, 241, 299):
        rs = await _rs(conn, CORTE + timedelta(seconds=segundos))
        assert rs == {"1h": 10.0, "4h": 10.0, "24h": 10.0}, segundos
    # Un segundo antes, la ventana de 24h empieza una vela mas atras y ahi no hay dato.
    assert await _rs(conn, CORTE - timedelta(seconds=1)) == {"1h": 10.0, "4h": 10.0, "24h": None}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("minuto", "esperado"),
    [
        (1, {"1h": None, "4h": None, "24h": None}),  # 15:59 tarde: el cierre de las 16:00 no esta
        (61, {"1h": None, "4h": None, "24h": None}),  # 14:59: el cierre inicial de 1h
        (66, {"1h": 10.0, "4h": None, "24h": None}),  # 14:54: una vela antes, 1h no la usa
        (3, {"1h": 10.0, "4h": 10.0, "24h": 10.0}),  # 15:57: dentro de la vela, no fija su cierre
    ],
)
async def test_db_el_cierre_es_el_del_ultimo_minuto(conn, minuto, esperado):
    await _minutos(conn, CORTE - timedelta(hours=24, minutes=10), CORTE)
    falta = CORTE - timedelta(minutes=minuto)
    await conn.execute("DELETE FROM ohlcv WHERE ts=$1", falta)
    # Pasado el minuto que puede tardar en llegar (HAL-2, SLB-N1: hasta entonces va el cierre anterior con su hora).
    assert await _rs(conn, CORTE + timedelta(minutes=1)) == esperado
    # Llega tarde: en cuanto esta, la cifra sale.
    await _minutos(conn, falta, falta + timedelta(minutes=1))
    assert await _rs(conn) == {"1h": 10.0, "4h": 10.0, "24h": 10.0}


@pytest.mark.asyncio
async def test_db_binned_da_null_a_la_vela_sin_su_ultimo_minuto(conn):
    await _minutos(conn, CORTE - timedelta(minutes=10), CORTE - timedelta(minutes=1))
    assert await _binned(conn, BASE, 3600, 300, CORTE) == [
        (CORTE - timedelta(minutes=10), 100.0),
        (CORTE - timedelta(minutes=5), None),
    ]

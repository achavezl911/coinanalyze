"""L38 · /api/rango/estructura: el empate de liquidaciones no vota lado y la ventana solo suma barras acabadas.

Z3-21: con cero liquidaciones en ambos lados la prueba decia «se rompen los cortos» y votaba alcista, y
ese voto bastaba para declarar acumulacion. L38-R: lo mismo hacian el precio, el CVD de spot, el interes abierto y el
funding en cero, y el voto `empate` que dejo L38 contaba entre los votantes. Un cero exacto medido no vota y lo dice;
un dato ausente sigue siendo «N/D». Z3-22: la barra de 16:00-16:05 entraba en una consulta hasta
las 16:02, asi que la misma consulta daba otra estructura tres minutos despues.
"""

from __future__ import annotations

import math
import os
import random
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from app.rango import CERO_MEDIDO, _pruebas, _redondea, _ventana, _veredicto, estructura_de_rango
from scripts.sonda_rango_porque import afirmaciones_sin_voto

SIM = "BTCUSDT_PERP.A"
T15 = datetime(2026, 9, 1, 15, tzinfo=UTC)
T16 = T15 + timedelta(hours=1)
M1, M5 = timedelta(minutes=1), timedelta(minutes=5)


# ----------------------------------------------------------------- Z3-21, sin base
def _v(largos, cortos, muestras=12):
    return {
        "precio_pct": -1, "velas_1min": 60, "cvd_spot_usd": 100_000, "minutos_spot": 60,
        "oi_pct": 0.2, "muestras_oi": 12, "liq_largos_usd": largos, "liq_cortos_usd": cortos,
        "muestras_liq": muestras, "funding_medio_pct_8h": 0.01, "muestras_funding": 12,
    }


def _liq(ventana):
    return next(p for p in _pruebas(ventana, {}) if p["prueba"] == "liquidaciones")


def test_cero_liquidaciones_no_desempata_a_favor_de_acumulacion():
    """La prueba 21 del hallazgo, con su control."""
    assert _veredicto(_pruebas(_v(0, 50_000), {}))["estructura"] == "compatible_con_acumulacion"
    resultado = _veredicto(_pruebas(_v(0, 0), {}))
    assert resultado["estructura"] == "ninguna", resultado["porque"]


@pytest.mark.parametrize(("importe", "dice"), [
    (0.0, "no hay liquidaciones en ningun lado"),
    (3e6, "se liquida lo mismo en largos y en cortos"),
])
def test_el_empate_es_un_hecho_medido_sin_lado(importe, dice):
    p = _liq(_v(importe, importe))
    assert p["dice"] == dice
    assert p["vota"] is None and p["no_vota_porque"].startswith(CERO_MEDIDO)
    assert p["cifra"] == f"{importe/1e6:.1f} M largos contra {importe/1e6:.1f} M cortos sobre 12 muestras"
    v = _veredicto(_pruebas(_v(importe, importe), {}))
    assert (v["reparto"]["alcista"], v["reparto"]["bajista"]) == (1, 1)  # spot y precio
    assert v["pruebas_que_votan"] == 4  # precio, spot, OI y funding: la empatada no es un voto


def test_el_empate_no_se_cuela_en_el_porque():
    """Con nombre (dos bajistas y el OI cayendo), la frase dice que las liquidaciones no acompanan."""
    ventana = {**_v(2e6, 2e6), "cvd_spot_usd": -1e6, "oi_pct": -1.0}
    pruebas = _pruebas(ventana, {})
    v = _veredicto(pruebas)
    assert v["estructura"] == "desapalancamiento"
    assert "la prueba de liquidaciones no toma lado (cero exacto)" in v["porque"]
    assert afirmaciones_sin_voto(v, pruebas) == []


@pytest.mark.parametrize(("largos", "cortos", "dice", "vota"), [
    (5e4, 0, "se rompen los largos", "bajista"),
    (0, 5e4, "se rompen los cortos", "alcista"),
    (1.1, 1.0, "se rompen los largos", "bajista"),  # PAN-4: 1.01 contra 1.0 votaba; ahora hace falta un 10 % mas
    (1.0, 1.1, "se rompen los cortos", "alcista"),
])
def test_un_lado_mayor_sigue_votando(largos, cortos, dice, vota):
    p = _liq(_v(largos, cortos))
    assert (p["dice"], p["vota"]) == (dice, vota)


@pytest.mark.parametrize("ventana", [_v(None, None, 0), _v(0, 0, 0)])
def test_sin_filas_sigue_siendo_no_medido(ventana):
    p = _liq(ventana)
    assert (p["vota"], p["cifra"]) == (None, "N/D")
    assert "no tiene filas" in p["no_vota_porque"]


# ----------------------------------------------------------------- L38-R, sin base
# prueba -> (claves de la ventana, lado con un valor menor que cero, con uno mayor, frase del cero exacto)
CEROS = {
    "progreso_precio": (("precio_pct",), "bajista", "alcista", "el precio acaba donde empezo"),
    "cvd_spot": (("cvd_spot_usd",), "bajista", "alcista", "el spot compra y vende lo mismo"),
    "interes_abierto": (("oi_pct",), "cierre", "traspaso", "el interes abierto acaba igual que empezo"),
    "liquidaciones": (("liq_largos_usd", "liq_cortos_usd"), None, None, "no hay liquidaciones en ningun lado"),
    "funding": (("funding_medio_pct_8h",), "posicionamiento", "posicionamiento", "no paga ningun lado"),
}


def _con(prueba, valor):
    ventana = {**_v(1e6, 2e6), **dict.fromkeys(CEROS[prueba][0], valor)}
    return ventana, next(p for p in _pruebas(ventana, {}) if p["prueba"] == prueba)


@pytest.mark.parametrize("cero", [0.0, -0.0])
@pytest.mark.parametrize("prueba", CEROS)
def test_un_cero_exacto_medido_no_vota_a_ningun_lado_y_lo_dice(prueba, cero):
    ventana, p = _con(prueba, cero)
    assert (p["vota"], p["dice"]) == (None, CEROS[prueba][3])
    assert p["no_vota_porque"].startswith(CERO_MEDIDO) and p["cifra"] != "N/D"
    v = _veredicto(_pruebas(ventana, {}))
    assert v["pruebas_que_votan"] == 4 == sum(1 for x in _pruebas(ventana, {}) if x["vota"])  # la cuenta del panel
    assert sum(v["reparto"].values()) == 4


@pytest.mark.parametrize("prueba", CEROS)
def test_un_dato_ausente_sigue_sin_dato_y_no_es_un_cero(prueba):
    _, p = _con(prueba, None)
    assert (p["vota"], p["cifra"]) == (None, "N/D")
    assert CERO_MEDIDO not in p["no_vota_porque"] and p["dice"] != CEROS[prueba][3]


@pytest.mark.parametrize("minimo", [1e-12, 5e-324])
@pytest.mark.parametrize("prueba", [k for k in CEROS if k != "liquidaciones"])
def test_el_valor_mas_pequeno_de_cada_lado_si_vota(prueba, minimo):
    _, abajo, arriba, _ = CEROS[prueba]
    assert (_con(prueba, -minimo)[1]["vota"], _con(prueba, minimo)[1]["vota"]) == (abajo, arriba)


def test_funding_dice_quien_paga_solo_si_alguien_paga():
    assert [_con("funding", x)[1]["dice"] for x in (-1e-12, 0.0, 1e-12)] == [
        "pagan los cortos", "no paga ningun lado", "pagan los largos"]


@pytest.mark.parametrize(("control", "ahora", "dice"), [
    (0.0, 1.0, "el spot compra"), (-0.0, 1.0, "el spot compra"), (None, 1.0, "el spot compra"),
    (0.0, -1.0, "el spot vende"), (1.0, 0.0, "el spot compra y vende lo mismo"),
    (-1.0, 1.0, "el spot compra, y en el tramo anterior vendia"),
    (1.0, -1.0, "el spot vende, y en el tramo anterior compraba"),
])
def test_un_control_en_cero_no_compraba_ni_vendia(control, ahora, dice):
    ventana = {**_v(1e6, 2e6), "cvd_spot_usd": ahora}
    p = next(p for p in _pruebas(ventana, {"cvd_spot_usd": control}) if p["prueba"] == "cvd_spot")
    assert p["dice"] == dice


def test_una_sola_muestra_de_oi_no_es_un_interes_abierto_quieto():
    """La primera y la ultima son la misma fila: «+0.00% sobre 1 muestras» votaba «el papel cambia de manos»."""
    p = next(p for p in _pruebas({**_v(1e6, 2e6), "oi_pct": 0.0, "muestras_oi": 1}, {}) if p["prueba"] == "interes_abierto")
    assert (p["vota"], p["cifra"], p["dice"]) == (None, "N/D", "una sola muestra de OI")


def test_un_oi_de_cero_en_un_extremo_no_dice_que_no_hay_filas():
    p = next(p for p in _pruebas({**_v(1e6, 2e6), "oi_pct": None}, {}) if p["prueba"] == "interes_abierto")
    assert (p["vota"], p["cifra"]) == (None, "N/D") and "en un extremo el interes abierto es 0 o falta el precio" in p["no_vota_porque"]


def test_la_ballena_sin_minutos_de_spot_no_es_un_cero():
    ventana = {**_v(1e6, 2e6), "cvd_spot_usd": None, "minutos_spot": 0, "ballena_spot_usd": None}
    assert _pruebas(ventana, {})[-1]["cifra"] == "N/D"
    assert _pruebas({**ventana, "ballena_spot_usd": 0.0, "minutos_spot": 60}, {})[-1]["cifra"] == "0.0 M en 60 minutos"


def test_el_redondeo_no_fabrica_ceros_ni_ceros_con_signo():
    assert _redondea(0.000123, 3) == 0.000123 and _redondea(-0.000123, 3) == -0.000123
    assert _redondea(1.23456, 3) == 1.235
    for ruido in (1.85e-17, -1.85e-17, -0.0, 0.0):
        assert str(_redondea(ruido, 6)) == "0.0"


# ----------------------------------------------------------------- L38-R, con Postgres
@pytest.mark.asyncio
@pytest.mark.parametrize(("ultimo", "dice", "vota"), [
    (81000.1, "el precio acaba donde empezo", None),
    (81000.2, "el precio sube", "alcista"),   # un tick: +0.000123 %, que con tres decimales era un 0.0 bajista
    (81000.0, "el precio baja", "bajista"),
])
async def test_un_tick_de_precio_tiene_lado_y_ninguno_no(conn, ultimo, dice, vota):
    for i in range(10):
        await _vela(conn, T15 + i * M1, 81000.1, ultimo if i == 9 else 81000.1)
        await _spot(conn, T15 + i * M1, 1000, 1000)
    for i, (oi, fr) in enumerate(((100, 0.01), (100, -0.01))):
        await _oi(conn, T15 + i * M5, oi)
        await _fr(conn, T15 + i * M5, fr)
    r = await estructura_de_rango(conn, SIM, "BTC", T15, T15 + 10 * M1)
    p = {x["prueba"]: x for x in r["pruebas"]}
    assert (p["progreso_precio"]["dice"], p["progreso_precio"]["vota"]) == (dice, vota)
    assert [p[k]["dice"] for k in ("cvd_spot", "interes_abierto", "liquidaciones", "funding")] == [
        "el spot compra y vende lo mismo", "el interes abierto acaba igual que empezo", "sin muestras de liquidaciones",
        "no paga ningun lado"]
    assert r["veredicto"]["pruebas_que_votan"] == (0 if vota is None else 1)
    assert r["veredicto"]["estructura"] == "ninguna"


@pytest.mark.asyncio
async def test_una_ventana_sin_ninguna_fila_no_da_ni_un_cero(conn):
    """Ningun lector de la consulta da 0 por una suma vacia: solo los recuentos, que si son cero."""
    v = await _ventana(conn, SIM, "BTC", T15, T16)
    assert {k for k, x in v.items() if x == 0} == {
        "velas_1min", "minutos_spot", "muestras_oi", "muestras_funding", "muestras_liq"}
    assert all(p["cifra"] == "N/D" and p["vota"] is None for p in _pruebas(v, v))


# ----------------------------------------------------------------- Z3-22, con Postgres
@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL no configurada")
    c = await asyncpg.connect(dsn)
    tx = c.transaction()
    await tx.start()
    try:
        yield c
    finally:
        await tx.rollback()
        await c.close()


async def _vela(c, ts, abre, cierra):
    await c.execute(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
        " VALUES($1,$2,'1min',$3,$4,$5,$6,1,0.5,1,1)",
        ts, SIM, abre, max(abre, cierra), min(abre, cierra), cierra)


async def _spot(c, ts, compra, vende):
    for exchange in ("binance", "bybit"):
        await c.execute(
            "INSERT INTO spot_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,"
            "inst_sell_usd,mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds)"
            " VALUES($1,'BTC',$2,'1min',$3,$4,$3,$4,0,0,0,0,1,60)", ts, exchange, compra, vende)


async def _oi(c, ts, v):
    await c.execute("INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close)"
                    " VALUES($1,$2,'5min',$3,$3,$3,$3)", ts, SIM, v)
    # PAN-2: el cambio va en monedas y pide el precio de la barra; siempre el mismo, para que el % sea el de antes
    await c.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                    " VALUES($1,$2,'5min',100,100,100,100,1,0.5,1,1) ON CONFLICT DO NOTHING", ts, SIM)


async def _fr(c, ts, v):
    await c.execute("INSERT INTO funding_rate(ts,symbol,interval,fr_open,fr_high,fr_low,fr_close)"
                    " VALUES($1,$2,'5min',$3,$3,$3,$3)", ts, SIM, v)


async def _liq5(c, ts, largos, cortos):
    await c.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq)"
                    " VALUES($1,$2,'5min',$3,$4)", ts, SIM, largos, cortos)


async def _siembra(c, desde, minutos):
    """Precio de 100 abajo, spot que vende, OI que sube: distribucion."""
    for i in range(minutos):
        ts = desde + i * M1
        await _vela(c, ts, 100 - i / 100, 100 - (i + 1) / 100)
        await _spot(c, ts, 1000, 2000)
    for i in range(minutos // 5):
        ts = desde + i * M5
        await _oi(c, ts, 100 + i)
        await _fr(c, ts, 0.01)
        await _liq5(c, ts, 2000, 1000)


async def _barra_de_5(c, ts):
    """Una barra que, si entra, cambia las tres series de 5 min y la estructura."""
    await _oi(c, ts, 50)
    await _fr(c, ts, 5.0)
    await _liq5(c, ts, 0, 9e6)


def _sin_reloj(r):
    return {k: v for k, v in r.items() if k != "as_of"}


@pytest.mark.asyncio
@pytest.mark.parametrize("hasta", [
    T16, T16 + 2 * M1, T16 + timedelta(minutes=4, seconds=59),
])
async def test_la_barra_que_acaba_despues_de_hasta_no_cambia_la_respuesta(conn, hasta):
    """La prueba 22 del hallazgo, en tres finales: antes y despues de llegar la de 16:00-16:05."""
    await _siembra(conn, T15, 60)
    for i in range(60, 64):  # CAB-1: el contado tiene que llegar hasta `hasta`, o no tiene cifra
        await _spot(conn, T15 + i * M1, 100, 40)
    antes = await estructura_de_rango(conn, SIM, "BTC", T15, hasta)
    assert antes["veredicto"]["estructura"] == "compatible_con_distribucion"
    assert (antes["ventana"]["oi_fin"], antes["ventana"]["muestras_oi"]) == (111, 12)
    await _barra_de_5(conn, T16)
    despues = await estructura_de_rango(conn, SIM, "BTC", T15, hasta)
    assert _sin_reloj(despues) == _sin_reloj(antes)


@pytest.mark.asyncio
async def test_hasta_las_1605_la_barra_de_1600_es_suya_y_la_de_1605_no(conn):
    """Termina justo en `hasta`: pertenece, y su llegada COMPLETA la ventana. La siguiente no la toca."""
    await _siembra(conn, T15, 65)
    fin = T16 + M5
    antes = await estructura_de_rango(conn, SIM, "BTC", T15, fin)
    assert (antes["ventana"]["oi_fin"], antes["ventana"]["muestras_oi"]) == (112, 13)
    await _barra_de_5(conn, fin)
    await _vela(conn, fin, 1, 1)
    await _spot(conn, fin, 9e9, 0)
    assert _sin_reloj(await estructura_de_rango(conn, SIM, "BTC", T15, fin)) == _sin_reloj(antes)


@pytest.mark.asyncio
async def test_las_barras_de_un_minuto_siguen_la_misma_regla(conn):
    await _siembra(conn, T15, 60)
    hasta = T16 + timedelta(seconds=30)
    antes = await _ventana(conn, SIM, "BTC", T15, hasta)
    await _vela(conn, T16, 1, 1)
    await _spot(conn, T16, 9e9, 0)
    assert await _ventana(conn, SIM, "BTC", T15, hasta) == antes
    assert (antes["velas_1min"], antes["minutos_spot"]) == (60, 120)


@pytest.mark.asyncio
async def test_el_control_tampoco_suma_la_barra_que_cruza_su_final(conn):
    """Ventana 16:02-17:04, control 15:00-16:02: la de 16:00-16:05 no es de ninguna de las dos."""
    await _siembra(conn, T15, 125)
    desde, hasta = T16 + 2 * M1, T16 + 64 * M1
    r = await estructura_de_rango(conn, SIM, "BTC", desde, hasta)
    assert (r["control"]["muestras_oi"], r["control"]["oi_fin"]) == (12, 111)
    assert (r["ventana"]["muestras_oi"], r["ventana"]["oi_inicio"]) == (11, 113)
    await conn.execute("DELETE FROM open_interest WHERE ts=$1", T16)
    await conn.execute("DELETE FROM funding_rate WHERE ts=$1", T16)
    await conn.execute("DELETE FROM liquidations WHERE ts=$1", T16)
    await _barra_de_5(conn, T16)
    assert _sin_reloj(await estructura_de_rango(conn, SIM, "BTC", desde, hasta)) == _sin_reloj(r)


@pytest.mark.asyncio
async def test_ventanas_al_azar_contra_la_cuenta_a_mano(conn):
    """Cada cifra sale de las barras con a <= ts y ts + intervalo <= b; con a y b en multiplos de 5 min
    es la misma cuenta que con ts < b, la de antes."""
    azar = random.Random(38)
    minutos = {T15 + i * M1: (azar.uniform(90, 110), azar.uniform(0, 1e6), azar.uniform(0, 1e6))
               for i in range(180) if azar.random() > 0.1}
    cincos = {T15 + i * M5: (azar.uniform(90, 110), azar.uniform(-1, 1), azar.uniform(0, 1e6), azar.uniform(0, 1e6))
              for i in range(36) if azar.random() > 0.1}
    for ts, (px, compra, vende) in minutos.items():
        await _vela(conn, ts, px, px)
        await _spot(conn, ts, compra, vende)
    for ts, (oi, fr, largos, cortos) in cincos.items():
        await _oi(conn, ts, oi)
        await _fr(conn, ts, fr)
        await _liq5(conn, ts, largos, cortos)

    alineadas = con_spot = 0
    for n in range(120):
        if n % 2:
            a = T15 + azar.randrange(0, 30) * M5
            b = a + azar.randrange(1, 12) * M5
        else:
            a = T15 + timedelta(seconds=azar.randrange(0, 9000))
            b = a + timedelta(seconds=azar.randrange(30, 3600))
        v = await _ventana(conn, SIM, "BTC", a, b)
        m = [minutos[t] for t in sorted(minutos) if a <= t and t + M1 <= b]
        c = [cincos[t] for t in sorted(cincos) if a <= t and t + M5 <= b]
        if n % 2:
            alineadas += 1
            assert m == [minutos[t] for t in sorted(minutos) if a <= t < b]
            assert c == [cincos[t] for t in sorted(cincos) if a <= t < b]
        assert (v["velas_1min"], v["minutos_spot"]) == (len(m), 2 * len(m))
        assert v["muestras_oi"] == v["muestras_funding"] == v["muestras_liq"] == len(c)
        assert (v["precio_inicio"], v["precio_fin"]) == ((m[0][0], m[-1][0]) if m else (None, None))
        assert (v["oi_inicio"], v["oi_fin"]) == ((c[0][0], c[-1][0]) if c else (None, None))
        # CAB-1: con menos del 98 % de los minutos enteros de la ventana, el contado no tiene cifra
        primero = T15 + math.ceil((a - T15) / M1) * M1
        caben = max(0, (b - primero) // M1)
        if not caben or len(m) < 0.98 * caben:
            assert (v["cvd_spot_usd"], v["ballena_spot_usd"]) == (None, None)
        else:
            con_spot += 1
            assert v["cvd_spot_usd"] == pytest.approx(2 * sum(x[1] - x[2] for x in m))
            assert v["ballena_spot_usd"] == pytest.approx(2 * sum(x[1] + x[2] for x in m))
        if c:
            assert v["funding_medio_pct_8h"] == pytest.approx(sum(x[1] for x in c) / len(c), abs=1e-6)
            assert v["liq_largos_usd"] == pytest.approx(sum(x[2] for x in c))
            assert v["liq_cortos_usd"] == pytest.approx(sum(x[3] for x in c))
    assert alineadas == 60 and con_spot >= 5

"""MOT-1 (BUG-04 y BUG-05 del encargo): la volatilidad realizada, el ATR, la compresion y la expansion salen de barras seguidas y
suficientes, o no salen. Un cero medido es un cero; lo que falta es None.

El reloj es el de verdad (la funcion lee el suyo): las velas se siembran respecto al minuto en curso y la prueba espera si va a cambiar."""

from __future__ import annotations

import asyncio
import math
import time
from datetime import UTC, datetime, timedelta

import pytest
from slc_base import MIN, S, mercado

from app import scalp_logic
from app.scalp_logic import volatility_context

TABLAS = ("ohlcv", "daily_session_agg")
ANUAL = math.sqrt(525600.0) * 100


def ahora() -> datetime:
    if datetime.now(UTC).second > 40:
        time.sleep(61 - datetime.now(UTC).second)
    return datetime.now(UTC).replace(second=0, microsecond=0)


async def siembra(c, filas) -> None:
    """(minuto, cierre) o (minuto, maximo, minimo, cierre)."""
    filas = [(f[0], f[1], f[1], f[1]) if len(f) == 2 else f for f in filas]
    await c.executemany(
        "INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES ($1,$2,'1min',$5::float8,$3::float8,$4::float8,$5::float8,10,5,1,1)",
        [(t, S, alto, bajo, cierre) for t, alto, bajo, cierre in filas])


def precio(k: int) -> float:
    return 100.0 + 0.05 * ((k * 7) % 11)  # se mueve cada minuto y no tiene tendencia


def esperada(cierres: dict[int, float], minutos: int) -> float:
    """Solo retornos entre dos minutos SEGUIDOS, de los `minutos` que acaban en el ultimo cerrado (k = 1)."""
    r = [math.log(cierres[k] / cierres[k + 1]) for k in range(1, minutos + 1) if k in cierres and k + 1 in cierres]
    m = sum(r) / len(r)
    return round((sum((x - m) ** 2 for x in r) / (len(r) - 1)) ** 0.5 * ANUAL, 1)


async def contexto(filas) -> dict:
    async with mercado(*TABLAS) as c:
        await siembra(c, filas)
        return await volatility_context(c, S)


def rv(cierres: dict[int, float], extra=()) -> dict:
    fin = ahora()
    return asyncio.run(contexto([(fin - k * MIN, p) for k, p in cierres.items()] + [(fin - k * MIN, p) for k, p in extra]))["realized_vol_annualized_pct"]


# ---- BUG-04 ---------------------------------------------------------------------------------------------------------------------
def test_tres_cierres_no_son_ni_una_hora_ni_un_dia_ni_una_semana():
    assert rv({1: 100.0, 2: 101.0, 3: 100.5}) == {"1h": None, "24h": None, "7d": None}


def test_la_ventana_entera_da_su_cifra():
    """Control: con todas las velas la cifra es la de siempre (hasta MOT-1 a la hora le faltaba un retorno, y de ahi el margen)."""
    cierres = {k: precio(k) for k in range(1, 10083)}
    for w, m in (("1h", 60), ("24h", 1440), ("7d", 10080)):
        assert rv(cierres)[w] == pytest.approx(esperada(cierres, m), rel=0.02)


@pytest.mark.parametrize("hueco,hay", [(1, {"24h", "7d"}), (5, {"24h", "7d"}), (30, {"7d"}), (60, {"7d"})])
def test_un_hueco_no_se_anualiza_como_si_fuera_un_minuto(hueco, hay):
    """Faltan `hueco` minutos y al otro lado el precio esta un 5 % mas arriba: ese salto es de hueco + 1 minutos, no de uno. Un hueco
    quita hueco + 1 retornos, y hace falta el 98 % de los de la ventana: 59 de 60, 1.412 de 1.440 y 9.879 de 10.080."""
    cierres = {k: precio(k) * (1.05 if k <= 20 else 1.0) for k in range(1, 10083) if not 20 < k <= 20 + hueco}
    assert rv(cierres) == {w: esperada(cierres, m) if w in hay else None for w, m in (("1h", 60), ("24h", 1440), ("7d", 10080))}


def test_la_vela_abierta_no_entra():
    cierres = {k: precio(k) for k in range(1, 1500)}
    assert rv(cierres, extra=[(0, 250.0)]) == rv(cierres)


def test_un_precio_que_no_se_mueve_tiene_volatilidad_cero_y_no_ausente():
    assert rv({k: 100.0 for k in range(1, 1500)}) == {"1h": 0.0, "24h": 0.0, "7d": None}


def test_una_serie_vieja_no_es_la_volatilidad_de_ahora():
    """El ultimo cierre es de hace 100 minutos: del dia queda el 93 %, pero no de ahora."""
    assert rv({k: precio(k) for k in range(100, 10083)}) == {"1h": None, "24h": None, "7d": None}


# ---- BUG-05 ---------------------------------------------------------------------------------------------------------------------
def barras_5m(cuantas: int, alto=1.0, cierre=100.0) -> list:
    """`cuantas` barras de 5 min seguidas, la ultima cerrada ya, en velas de 1 min."""
    fin = ahora()
    fin = fin.replace(minute=fin.minute // 5 * 5)
    return [(fin - k * MIN, cierre + alto, cierre, cierre) for k in range(1, cuantas * 5 + 1)]


@pytest.mark.parametrize("barras,hay", [(1, False), (2, False), (13, False), (14, False), (15, True)])
def test_un_atr_de_14_pide_14_rangos_y_por_tanto_15_barras(barras, hay):
    a = asyncio.run(contexto(barras_5m(barras)))["atr"]["5m"]
    assert a == ({"atr": 1.0, "atr_pct": 1.0} if hay else {"atr": None, "atr_pct": None})


def test_un_atr_de_cero_es_un_cero():
    a = asyncio.run(contexto(barras_5m(20, alto=0.0)))["atr"]["5m"]
    assert a == {"atr": 0.0, "atr_pct": 0.0}


def test_una_barra_que_falta_no_se_salta():
    """Quince barras, pero entre la quinta y la sexta falta una: el rango de la sexta mediria 10 minutos."""
    filas = barras_5m(16)
    a = asyncio.run(contexto(filas[:25] + filas[30:]))["atr"]["5m"]
    assert a == {"atr": None, "atr_pct": None}


def test_una_barra_con_minutos_perdidos_por_dentro_no_da_su_rango():
    """Quince barras seguidas, pero a una le faltan tres de sus cinco minutos: su rango es el de dos."""
    filas = barras_5m(15)
    a = asyncio.run(contexto(filas[:26] + filas[29:]))["atr"]["5m"]
    assert a == {"atr": None, "atr_pct": None}


def test_un_minuto_de_una_hora_no_deja_sin_atr():
    """Control: 59 de 60 es el 98 % de la casa."""
    filas = barras_1h([1.0] * 20)
    a = asyncio.run(contexto(filas[:630] + filas[631:]))["atr"]["1h"]
    assert a["atr"] == 1.0


def test_un_hueco_mas_viejo_que_las_quince_ultimas_no_molesta():
    filas = barras_5m(30)
    a = asyncio.run(contexto(filas[:75] + filas[80:]))["atr"]["5m"]
    assert a == {"atr": 1.0, "atr_pct": 1.0}


def barras_1h(rangos: list[float]) -> list:
    """Barras de 1 h seguidas con esos rangos, de la mas vieja a la ultima cerrada."""
    fin = ahora().replace(minute=0)
    return [(fin - (len(rangos) - i) * timedelta(hours=1) + m * MIN, 100.0 + r, 100.0, 100.0) for i, r in enumerate(rangos) for m in range(60)]


def test_sin_veinte_rangos_no_hay_compresion_ni_se_dice_que_no_hay_expansion():
    """Con 6 barras el ultimo rango es cinco veces los otros. No hay base con que compararlo: la respuesta es «no se sabe», no «no»."""
    r = asyncio.run(contexto(barras_1h([1, 1, 1, 1, 1, 5])))
    assert r["compression_score"] is None and r["range_expansion"] is None


@pytest.mark.parametrize("rangos,compresion,expansion", [
    ([1.0] * 21, 1.0, False),
    ([1.0] * 20 + [5.0], round(1.8 / 1.2, 3), True),
    ([1.0] * 16 + [0.0] * 5, 0.0, False),  # cinco barras sin moverse: la mayor compresion que hay, no «sin dato»
])
def test_con_veinte_rangos_la_compresion_es_la_de_siempre(rangos, compresion, expansion):
    r = asyncio.run(contexto(barras_1h(rangos)))
    assert (r["compression_score"], r["range_expansion"]) == (compresion, expansion)


def test_si_nada_se_movio_no_hay_compresion_que_medir():
    r = asyncio.run(contexto(barras_1h([0.0] * 21)))
    assert r["compression_score"] is None and r["range_expansion"] is None  # 0 entre 0


def test_una_hora_que_falta_deja_sin_base_la_compresion():
    filas = barras_1h([1.0] * 22)
    r = asyncio.run(contexto(filas[:600] + filas[660:]))
    assert r["compression_score"] is None and r["range_expansion"] is None


def test_catorce_rangos_de_hace_una_hora_no_son_el_atr_de_ahora():
    r = asyncio.run(contexto(barras_5m(40)[60:]))
    assert r["atr"]["5m"] == {"atr": None, "atr_pct": None}


def test_lo_que_falta_dice_por_que_y_lo_que_esta_no_sale_en_la_lista():
    fin = ahora()
    r = asyncio.run(contexto([(fin - k * MIN, precio(k)) for k in range(1, 1500)]))
    assert set(r["null_reasons"]) == {"atr.4h", "atr.1d", "realized_vol.7d"}, r["null_reasons"]
    assert r["null_reasons"]["realized_vol.7d"] == "1498 de 10080 retornos de 1 min seguidos; hacen falta 9879"


# ---- quien usa el ATR en otra parte ---------------------------------------------------------------------------------------------
def test_sin_atr_no_se_inventa_la_vara_de_la_absorcion():
    """`_classify_passive` da por quieto un precio que se movio menos de medio ATR. Sin ATR usaba un 0,4 % fijo, y con un ATR de 0 tambien."""
    clasifica = scalp_logic._classify_passive
    assert clasifica(-50.0, 100.0, -0.15, 5.0, "en_valor", 0.4)[0] == "ventas"  # medio ATR = 0,2 %: aguanto
    assert clasifica(-50.0, 100.0, -0.15, 5.0, "en_valor", None) == (None, None, None, 0.5)
    assert clasifica(-50.0, 100.0, -0.15, 5.0, "en_valor", 0.0)[0] is None  # con ATR 0, un 0,15 % es movimiento

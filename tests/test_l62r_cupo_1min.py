"""L62-R, N1 · ohlcv_1min caduca en 24 h y es la unica: mientras le falten minutos dentro de su reloj se lleva al menos 30 de
las 60 peticiones de la corrida. Las demas se reparten el resto como antes, y lo que una no gasta pasa a las otras.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
from l62_apoyo import ETH, P5, Proveedor, corre, esquema_nuevo, fila, hueco

from app.coinalyze import CoinalyzeError

T = datetime(2026, 12, 20, 12, tzinfo=UTC)
M = timedelta(minutes=1)
HORA = timedelta(hours=1)
VELAS = "ohlcv-history"
OTRAS = [("ohlcv_5min", "binance"), ("long_short_ratio", "binance"), ("open_interest_5min", "binance"),
         ("open_interest_5min", "bybit"), ("funding_rate", "binance"), ("predicted_funding_rate", "binance")]


@pytest.fixture
async def base():
    async with esquema_nuevo() as b:
        yield b[0]


async def _minutos(conn, n: int, atras=23 * HORA) -> list[int]:
    """n huecos de un minuto, separados: una peticion cada uno si la fuente contesta, dos si calla."""
    return [await hueco(conn, T - atras + i * 3 * M, feed="ohlcv_1min", granularity="1min", cadencia=M) for i in range(n)]


async def _atraso(conn, feed: str, exchange: str, n: int, horas: int) -> list[int]:
    return [await hueco(conn, T - horas * HORA + i * 3 * P5, feed=feed, exchange=exchange) for i in range(n)]


async def _reparto(conn, limite: int = 60, **k) -> tuple[dict, Counter, Counter]:
    """(resumen, peticiones por serie, por granularidad de las velas)."""
    p = Proveedor(**k)
    cuenta: Counter = Counter()
    real = p.history

    async def apunta(endpoint, simbolos, *, interval, **kw):
        cuenta[(endpoint, interval, simbolos[0])] += 1
        return await real(endpoint, simbolos, interval=interval, **kw)

    p.history = apunta
    r = await corre(conn, p, T, limite=limite)
    return r, Counter(cuenta.values()), Counter({i: sum(n for (e, g, _), n in cuenta.items() if (e, g) == i)
                                                 for i in {(e, g) for e, g, _ in cuenta}})


@pytest.mark.parametrize("horas", [185, 22], ids=["las_otras_vencen_antes", "las_otras_vencen_despues"])
async def test_con_las_siete_atrasadas_el_1min_se_lleva_30_y_las_otras_5(base, horas) -> None:
    """Se atienda antes o despues que las otras. En L62, a partes iguales, se quedaba en 8 o 9."""
    await _minutos(base, 40)
    for feed, exchange in OTRAS:
        await _atraso(base, feed, exchange, 20, horas)
    r, por_serie, por_endpoint = await _reparto(base)
    assert por_endpoint[(VELAS, "1min")] == 30
    assert por_serie == {30: 1, 5: 6}  # el resto, a partes iguales
    assert (r["pedidas"], r["recuperados"], r["cortado_por_tope"]) == (60, 60, True)


@pytest.mark.parametrize("minutos,suyas,funding", [(29, 29, 31), (30, 30, 30), (31, 30, 30), (0, 0, 60)])
async def test_lo_que_no_usa_pasa_a_la_otra_y_un_minuto_a_cada_lado_de_30(base, minutos, suyas, funding) -> None:
    await _minutos(base, minutos)
    await _atraso(base, "funding_rate", "binance", 70, 185)
    r, _, por = await _reparto(base)
    assert (por[(VELAS, "1min")], por[("funding-rate-history", "5min")]) == (suyas, funding) and r["pedidas"] == 60


async def test_lo_que_no_usan_las_otras_pasa_al_1min(base) -> None:
    gids = await _minutos(base, 57)
    await _atraso(base, "funding_rate", "binance", 2, 185)
    await _atraso(base, "long_short_ratio", "binance", 1, 185)
    r, _, por = await _reparto(base)
    assert por == {(VELAS, "1min"): 57, ("funding-rate-history", "5min"): 2, ("long-short-ratio-history", "5min"): 1}
    assert {(await fila(base, g))["status"] for g in gids} == {"recovered"} and r["cortado_por_tope"] is False


async def test_muda_gasta_su_mitad_y_no_la_de_las_otras(base) -> None:
    await _minutos(base, 40)
    await _atraso(base, "funding_rate", "binance", 40, 185)
    r, _, por = await _reparto(base, mudos={VELAS})
    assert por == {(VELAS, "1min"): 30, ("funding-rate-history", "5min"): 30} and r["recuperados"] == 30


async def test_un_minuto_que_ya_salio_de_su_reloj_no_reserva_nada(base) -> None:
    """24 h justas hacia atras aun se pide; el minuto anterior no, y entonces el cupo es entero de la otra."""
    await _atraso(base, "funding_rate", "binance", 70, 185)
    fuera = await _minutos(base, 1, 24 * HORA + M)
    _, _, por = await _reparto(base, limite=10)
    assert por == {("funding-rate-history", "5min"): 10}
    dentro = await _minutos(base, 1, 24 * HORA)
    _, _, por = await _reparto(base, limite=10)
    assert por == {(VELAS, "1min"): 1, ("funding-rate-history", "5min"): 9}
    assert [(await fila(base, g))["status"] for g in fuera + dentro] == ["unresolved", "recovered"]


@pytest.mark.parametrize("limite,suyas", [(0, 0), (1, 1), (2, 1), (3, 2), (7, 4)])
async def test_con_un_cupo_corto_la_mitad_hacia_arriba(base, limite, suyas) -> None:
    """Las otras vencen antes y van delante en la vuelta: su minimo de una peticion no se come la reserva."""
    await _minutos(base, 10, 5 * HORA)
    for feed, exchange in OTRAS:
        await _atraso(base, feed, exchange, 5, 185)
    r, _, por = await _reparto(base, limite=limite)
    assert por[(VELAS, "1min")] == suyas and r["pedidas"] == limite


async def test_si_da_error_su_mitad_vuelve_a_las_otras(base) -> None:
    await _minutos(base, 40)
    gids = await _atraso(base, "funding_rate", "binance", 50, 185)
    with pytest.raises(CoinalyzeError):
        await _reparto(base, caidos={VELAS})
    assert {(await fila(base, g))["status"] for g in gids} == {"recovered"}


async def test_dos_monedas_comparten_la_mitad(base) -> None:
    await _minutos(base, 40)
    for i in range(40):
        await hueco(base, T - 22 * HORA + i * 3 * M, feed="ohlcv_1min", granularity="1min", cadencia=M, symbol=ETH)
    await _atraso(base, "funding_rate", "binance", 40, 185)
    p = Proveedor()
    await corre(base, p, T, permitidos=("BTCUSDT_PERP.A", ETH))
    assert Counter(e for e, *_ in p.pedidas) == {VELAS: 30, "funding-rate-history": 30}

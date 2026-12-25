"""REV-3 (N8) · la ultima vez que contesto una serie, aparte de cuando cambio; su salud va por la primera. Lo vio la revision externa (sus pruebas: test_rev_10.py, test_rev_11.py y test_rev_12.py). Con
PostgreSQL."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from slc_base import mercado

from app import derivados as d
from app import derivados_lectura


def ticker(t: float, oi: str = "100", hora: float | None = None) -> d.Muestra:
    x = dict(symbol="BTCUSDT", openInterest=oi, markPrice="90000", indexPrice="90001", fundingRate="0.0001", nextFundingTime=1798185600000)
    return d.bybit(dict(retCode=0, time=int((t if hora is None else hora) * 1000), result=dict(list=[x])), "BTC", t)


BYBIT = ("bybit_linear", "BTC")


async def en_vivo(c) -> dict:
    pool = SimpleNamespace(acquire=lambda: _Prestada(c))
    r = await derivados_lectura.derivados_vivo(SimpleNamespace(query_params={"symbol": "BTC"}, app=SimpleNamespace(state=SimpleNamespace(pool=pool))), "BTC")
    return next(v for v in r["venues"] if v["venue"] == BYBIT[0])


class _Prestada:
    def __init__(self, c) -> None:
        self.c = c

    async def __aenter__(self):
        return self.c

    async def __aexit__(self, *_: object) -> None:
        return None


@pytest.fixture
async def vivo():
    async with mercado("derivados_vivo") as c:
        yield c, (await c.fetchval("SELECT now()")).timestamp()


async def guarda(c, col: d.Colector) -> None:
    await c.executemany(d.FILA_SQL, col.filas)
    col.filas.clear()


async def test_una_fila_por_cambio_con_la_hora_del_cambio_y_la_de_la_ultima_respuesta(vivo) -> None:
    c, ahora = vivo
    col = d.Colector(None, ahora - 60)
    for edad, oi in ((60, "100"), (55, "100"), (50, "101"), (45, "101"), (40, "100"), (35, "100")):
        col._recibe(col.series[BYBIT], ticker(ahora - edad, oi))
        col.corte(ahora - edad)
        await guarda(c, col)
    filas = await c.fetch("SELECT ts, recibido, oi_base FROM derivados_vivo ORDER BY ts")
    assert [(round(ahora - f["ts"].timestamp()), round(ahora - f["recibido"].timestamp()), str(f["oi_base"])) for f in filas] == [
        (60, 55, "100"), (50, 45, "101"), (40, 35, "100")]


@pytest.mark.parametrize(("callada", "estado"), [(14.9, "ok"), (15.1, "viejo")])
async def test_si_deja_de_contestar_la_edad_corre_desde_la_ultima_respuesta(vivo, callada, estado) -> None:
    """Quieta 40 s contestando y luego callada: el borde son los 15 s de siempre, desde que contesto y no desde que cambio."""
    c, ahora = vivo
    col = d.Colector(None, ahora - 60)
    for k in range(9):
        col._recibe(col.series[BYBIT], ticker(ahora - callada - 40 + 5 * k))
        col.corte(ahora - callada - 40 + 5 * k)
    for _ in range(3):  # cortes sin una respuesta nueva: no escriben nada
        col.corte(ahora - callada + 1)
    assert len(col.filas) == 9
    await guarda(c, col)
    r = await en_vivo(c)
    assert r["estado"] == estado and r["edad_s"] == pytest.approx(callada, abs=0.11)
    assert round(ahora - datetime.fromisoformat(r["ts"]).timestamp() - callada) == 40  # `ts`, cuando cambio


@pytest.mark.parametrize(("parada", "huecos"), [(15, []), (40, [40])])
async def test_la_parada_del_servicio_empieza_en_la_ultima_respuesta_y_no_en_el_ultimo_cambio(parada, huecos) -> None:
    """Quieta 60 s contestando, y el servicio se para: esos 60 s se leyeron. Menos de HUECO_S parado no es un hueco."""
    async with mercado("derivados_vivo", "data_gap") as c:
        fin = (await c.fetchval("SELECT now()")).timestamp()
        col = d.Colector(None, fin - 200)
        for k in range(13):
            col._recibe(col.series[BYBIT], ticker(fin - parada - 60 + 5 * k))
            col.corte(fin - parada - 60 + 5 * k)
        await guarda(c, col)
        assert await d.declara_parada_anterior(SimpleNamespace(acquire=lambda: _Prestada(c)), None, fin, (BYBIT,)) == len(huecos)
        assert [round((g["end_ts"] - g["start_ts"]).total_seconds()) for g in await c.fetch("SELECT start_ts, end_ts FROM data_gap")] == huecos


async def test_repetida_o_en_desorden_la_hora_de_la_respuesta_no_retrocede(vivo) -> None:
    c, ahora = vivo
    m = [d.replace(ticker(ahora - 30), recibido=ahora - r).fila() for r in (30, 10, 20)]
    for f in m:
        await c.execute(d.FILA_SQL, *f)
    (f,) = await c.fetch("SELECT ts, recibido FROM derivados_vivo")
    assert round(ahora - f["recibido"].timestamp()) == 10 and round(ahora - f["ts"].timestamp()) == 30


@pytest.mark.parametrize("otro", [{"oi_base": Decimal(777)}, {"marca": Decimal(777)}, {"indice": Decimal(777)}, {"funding_previsto": Decimal(7)},
                                  {"funding_proximo_ms": 1798214400000}], ids=lambda o: next(iter(o)))
async def test_la_misma_hora_con_otros_valores_no_da_por_contestada_la_que_hay(vivo, otro) -> None:
    """Cualquiera de los cinco que cambie: la fila guardada ya no es lo que contesta la bolsa."""
    c, ahora = vivo
    await c.execute(d.FILA_SQL, *ticker(ahora - 30).fila())
    await c.execute(d.FILA_SQL, *d.replace(ticker(ahora - 5, hora=ahora - 30), **otro).fila())
    (f,) = await c.fetch("SELECT recibido, oi_base FROM derivados_vivo")
    assert str(f["oi_base"]) == "100" and round(ahora - f["recibido"].timestamp()) == 30


async def test_un_trimestral_quieto_sin_funding_tambien_se_refresca(vivo) -> None:
    """Sus dos columnas de funding son NULL: iguales entre si."""
    c, ahora = vivo
    for r in (90, 30):
        m = d.Muestra("bybit_linear", "BTCUSDT-26MAR27", int((ahora - 90) * 1000), ahora - r, Decimal(5), Decimal(90000), Decimal(90001), None, None)
        await c.execute(d.FILA_SQL, *m.fila())
    assert round(ahora - (await c.fetchval("SELECT recibido FROM derivados_vivo")).timestamp()) == 30


def test_si_cada_corte_trae_un_cambio_las_filas_son_las_de_siempre() -> None:
    col = d.Colector(None, 0.0)
    suyas = [ticker(1000.0 + 5 * k, str(100 + k % 2)) for k in range(12)]
    for m in suyas:
        col._recibe(col.series[BYBIT], m)
        col.corte(m.recibido)
    assert col.filas == [m.fila() for m in suyas]

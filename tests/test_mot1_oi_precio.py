"""MOT-1 (BUG-03 y BUG-06 del encargo): el cuadrante de /api/oi-context cruza el interes abierto con el precio del MISMO tramo, y un
cambio que se publica como 0 no es una subida ni una bajada.

Las barras llevan la hora en que EMPIEZAN: la de interes abierto de las 11:50 acaba a las 11:55, como la vela de 1 min de las 11:54."""

from __future__ import annotations

import asyncio
import itertools
from datetime import UTC, datetime, timedelta

import pytest
from slc_base import MIN, S, mercado, vela

from app import scalp_logic
from app.scalp_logic import _oi_quadrant, oi_context

TABLAS = ("ohlcv", "open_interest", "oi_bybit", "daily_session_agg")
CORTE = datetime(2026, 12, 10, 12, 0, 3, tzinfo=UTC)
H12 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _reloj(monkeypatch):
    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return CORTE.astimezone(tz) if tz else CORTE.replace(tzinfo=None)

    monkeypatch.setattr(scalp_logic, "datetime", Reloj)


async def barra_oi(c, ts, contratos: float, precio: float, precio_oi: float | None = None) -> None:
    """Una barra de 5 min: `contratos` por su ultimo precio, como la guarda el proveedor, y la vela de 5 min con ese cierre."""
    usd = contratos * (precio if precio_oi is None else precio_oi)
    await c.execute("INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) VALUES($1,$2,'5min',$3,$3,$3,$3)", ts, S, usd)
    await vela(c, ts, precio, intervalo="5min")


async def _del_encargo(precio_1149=100.0, precio_1154=102.0, precio_1159=99.0, oi=(100.0, 101.0)):
    """La escena literal del encargo. En los USD guardados va el precio de cada barra, para que el cambio sea +1 % tambien en monedas."""
    async with mercado(*TABLAS) as c:
        for k, precio in ((11, precio_1149), (6, precio_1154), (1, precio_1159)):
            await vela(c, H12 - k * MIN, precio)
        for k, contratos, precio in ((15, oi[0], precio_1149), (10, oi[1], precio_1154)):
            await barra_oi(c, H12 - k * MIN, contratos, precio)
        return await oi_context(c, S)


def test_la_escena_del_encargo_no_es_una_divergencia_vendedora():
    """El interes abierto sube entre las 11:50 y las 11:55, y en ese tramo el precio sube de 100 a 102. La caida a 99 es posterior."""
    r = asyncio.run(_del_encargo())
    w = r["windows"]["5m"]
    assert w["oi_change_pct"] > 0
    assert w["price_change_pct"] == 2.0, w
    assert "precio baja" not in w["quadrant"] and "vendedora" not in w["quadrant"], w


def test_las_dos_patas_acaban_y_empiezan_en_el_mismo_instante():
    """Cierre efectivo = inicio + lo que dura la barra: 5 min la de interes abierto y 1 min la de precio."""
    r = asyncio.run(_del_encargo())
    w, hora = r["windows"]["5m"], datetime.fromisoformat
    assert hora(r["oi_latest_ts"]) + 5 * MIN == hora(r["price_latest_ts"]) + MIN == H12 - 5 * MIN
    assert hora(w["oi_reference_ts"]) + 5 * MIN == hora(w["price_reference_ts"]) + MIN == H12 - 10 * MIN


def test_lo_que_pasa_despues_de_la_barra_de_interes_abierto_no_cambia_el_cuadrante():
    """Con el mismo interes abierto y el mismo precio en su tramo, el cuadrante es el mismo caiga o suba el precio despues."""
    lecturas = {asyncio.run(_del_encargo(precio_1159=p))["windows"]["5m"]["quadrant"] for p in (50.0, 99.0, 102.0, 130.0)}
    assert len(lecturas) == 1, lecturas


# ---- BUG-06: las 16 combinaciones -----------------------------------------------------------------------------------------------
SIGNOS = {"sube": 1.5, "baja": -1.5, "cero": 0.0, "nada": None}


@pytest.mark.parametrize("px,oi", list(itertools.product(SIGNOS, SIGNOS)))
def test_las_16_combinaciones(px, oi):
    q = _oi_quadrant(SIGNOS[px], SIGNOS[oi])
    if "nada" in (px, oi):
        assert q is None
        return
    assert q, "con las dos patas medidas siempre hay lectura"
    if "cero" in (px, oi):  # sin movimiento de una pata no hay cuadrante: ni quien abre ni quien cierra
        for palabra in ("creacion", "cierre", "liquidacion", "desapalancamiento", "iniciativa", "covering"):
            assert palabra not in q, (px, oi, q)
    dicho = {"sube": ("precio sube", "OI sube"), "baja": ("precio baja", "OI baja"), "cero": ("precio sin cambio", "OI sin cambio")}
    contrarias = [t for signo, textos in dicho.items() for pata, t in zip((px, oi), textos, strict=True) if signo != pata]
    assert not [t for t in contrarias if t in q], (px, oi, q)


def test_las_nueve_con_dato_dicen_nueve_cosas():
    con_dato = [v for v in SIGNOS.values() if v is not None]
    assert len({_oi_quadrant(p, o) for p in con_dato for o in con_dato}) == 9


@pytest.mark.parametrize("precio,oi,plana", [(100.0004, 101.0, "precio"), (99.9996, 101.0, "precio"), (102.0, 100.0004, "OI"), (102.0, 99.9996, "OI")])
def test_un_cambio_que_se_publica_como_cero_no_lleva_signo(precio, oi, plana):
    """0,0004 % sale como 0,000 %. Decir «sube» o «baja» al lado de un 0,000 es una lectura que nadie puede comprobar."""
    r = asyncio.run(_del_encargo(precio_1154=precio, oi=(100.0, oi)))
    w = r["windows"]["5m"]
    assert w["price_change_pct" if plana == "precio" else "oi_change_pct"] == 0.0, w
    assert f"{plana} sin cambio" in w["quadrant"], w


def test_el_signo_es_el_de_los_tres_decimales_que_se_publican():
    assert _oi_quadrant(0.0006, 1.0) == _oi_quadrant(1.0, 1.0) and _oi_quadrant(-0.0006, 1.0) == _oi_quadrant(-1.0, 1.0)
    assert _oi_quadrant(0.0004, 1.0) == _oi_quadrant(-0.0004, 1.0) == _oi_quadrant(0.0, 1.0)


def test_sin_una_pata_no_hay_cuadrante():
    async def caso():
        async with mercado(*TABLAS) as c:
            for k in (11, 6, 1):
                await vela(c, H12 - k * MIN, 100.0)
            await barra_oi(c, H12 - 10 * MIN, 100.0, 100.0)  # solo una barra: no hay con que comparar
            return await oi_context(c, S)

    w = asyncio.run(caso())["windows"]["5m"]
    assert w["oi_change_pct"] is None and w["quadrant"] is None


def test_el_tramo_de_15_minutos_del_scalp_ya_era_el_mismo_para_las_dos_patas():
    """Control de `_closed_5m_oi_bounds`: cuatro barras de interes abierto, y el precio entre el cierre de la primera y el de la ultima."""
    origen, desde, hasta = scalp_logic._closed_5m_oi_bounds(datetime(2026, 12, 10, 11, 49, 37, tzinfo=UTC))
    cinco = timedelta(minutes=5)
    assert (origen + cinco, desde + 3 * cinco) == (desde, hasta) and hasta == datetime(2026, 12, 10, 11, 45, tzinfo=UTC)


@pytest.mark.parametrize("oi,palabra,nuevas", [(1.0, "sube", True), (-1.0, "baja", False)])
def test_con_el_precio_plano_el_scalp_no_dice_que_el_interes_abierto_no_se_movio(oi, palabra, nuevas):
    from app.setups import classify_oi, oi_price_reading

    r = oi_price_reading(0.0, classify_oi(oi))
    assert f"OI {palabra}" in r["reading"] and "no se movio de forma apreciable" not in r["reading"], r
    assert (r["supports"], r["new_positioning"]) == (None, nuevas)
    assert oi_price_reading(0.0, classify_oi(0.0))["quadrant"] == oi_price_reading(1.0, classify_oi(0.0))["quadrant"] == "sin_expansion"

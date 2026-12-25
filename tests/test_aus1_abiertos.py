"""AUS-1 · lo ausente leido como 0 que llega a una fila GUARDADA con version (el registro de entradas, su resultado y las velas de las
que sale un veredicto). No se cura aqui: cambiar la regla pide version nueva y lo decide el operador. Cada prueba dice lo que
tendria que pasar y va marcada con su hallazgo de docs/HALLAZGOS.tsv; `strict`: el dia que se cure, la marca se cae sola."""

from __future__ import annotations

from datetime import UTC, datetime

import entradas_banco as B
import pytest
import slc_base as slc
from test_entradas_motor import _gatillo
from test_entradas_resolutor import fila, tarde, velas

from app import ingest
from app.entradas import motor as M
from app.entradas import resolutor as RES


# ---------- AUS1-N8: app/entradas/motor.py ----------
def _plan(**libro) -> dict:
    ins = B.insumos()
    ins["libro_bybit"].update(libro)
    return _gatillo(B.paso(ins))["foto"]["plan"]


def test_con_el_libro_entero_la_banda_es_el_spread_mas_el_deslizamiento():
    plan = _plan()
    pata = plan["costes"]["entrada"]["componentes_bps"]
    assert plan["entrada"]["banda_pesimista_bps"] == pytest.approx(pata["spread"] + pata["deslizamiento"]) and pata["deslizamiento"] == 0.0


@pytest.mark.xfail(strict=True, reason="AUS1-N8: el deslizamiento que no se midio entra como 0 en la banda guardada")
def test_sin_deslizamiento_medido_no_hay_banda_pesimista():
    plan = _plan(ask_notional_l1=1.0)  # el tamano del plan no cabe en el mejor precio: el deslizamiento no se sabe
    assert plan["costes"]["entrada"]["no_medido"] == ["deslizamiento"] and plan["costes"]["entrada"]["total_bps"] is None
    assert plan["entrada"]["banda_pesimista_bps"] is None


def test_el_spread_ausente_solo_vale_0_en_el_backtest_y_va_dicho():
    """En vivo, sin spread no hay banda. En BACKTEST no hay libro historico: la banda es 0 y `no_medido` nombra las dos piezas."""
    ins = B.insumos()
    ins["libro_bybit"] = None
    plan = _gatillo(B.paso(ins))["foto"]["plan"]
    assert plan["entrada"]["banda_pesimista_bps"] is None and plan["costes"]["entrada"]["no_medido"] == ["spread", "deslizamiento"]
    ins = B.insumos()
    ins["libro_bybit"], ins["modo"] = None, M.BACKTEST
    plan = _gatillo(B.paso(ins, modo=M.BACKTEST))["foto"]["plan"]
    assert plan["entrada"]["banda_pesimista_bps"] == 0.0 and plan["costes"]["entrada"]["no_medido"] == ["spread", "deslizamiento"]


# ---------- AUS1-N9 y AUS1-N10: app/entradas/resolutor.py ----------
def _sombra(cambia) -> dict:
    f = fila()
    f["estado"] = "SOMBRA"
    cambia(f["foto"])
    return f


# 102,01 es T1 (102) mas 0,98 pb: no pasa de la tolerancia, que con la base (0,5) y el spread (1) es de 1,5 pb
TOCA_T1 = {"2026-10-12T20:10": (100.0, 102.01, 100.0, 100.0)}


def test_con_la_base_y_el_spread_un_toque_dentro_de_la_tolerancia_no_es_t1():
    f = _sombra(lambda foto: None)
    assert RES.resolver(f, velas(f, TOCA_T1), tarde(f))["salida"] == RES.CADUCADO


@pytest.mark.xfail(strict=True, reason="AUS1-N9: sin la base o el spread la tolerancia es 0 y un toque pasa por T1 cruzado")
@pytest.mark.parametrize("falta", ["base", "spread"])
def test_sin_la_base_o_el_spread_no_se_puede_decir_que_cruzo_t1(falta):
    f = _sombra(lambda foto: foto.update(mids={"base_bps": None}, libro_bybit={"spread_bps": 0.4}) if falta == "base"
                else foto.update(libro_bybit=None))
    assert RES.resolver(f, velas(f, TOCA_T1), tarde(f))["salida"] != RES.OBJETIVO


@pytest.mark.xfail(strict=True, reason="AUS1-N10: sin la banda la entrada y el stop salen al precio exacto, como sin deslizamiento")
@pytest.mark.parametrize("pata", ["entrada", "stop"])
def test_sin_la_banda_no_hay_precio_de_entrada_ni_de_salida(pata):
    def sin_banda(foto):
        foto["plan"]["costes"][pata]["componentes_bps"]["spread"] = None
        if pata == "entrada":
            foto["plan"]["entrada"]["banda_pesimista_bps"] = None
    f = _sombra(sin_banda)
    r = RES.resolver(f, velas(f, {"2026-10-12T20:10": (100.0, 100.0, 98.9, 99.6)}), tarde(f))
    assert r["salida"] == RES.STOP and r["pnl"] is None
    assert (r["entrada"]["precio"] if pata == "entrada" else r["precio"]) is None


# ---------- AUS1-N11: app/ingest.py ----------
@pytest.mark.xfail(strict=True, reason="AUS1-N11: la vela sin su numero de operaciones se guarda con 0 y entra en btr_15m, que vota")
@pytest.mark.parametrize("falta", [("btx",), ("tx", "btx")], ids=["las_de_compra", "las_dos"])  # sin tx sola, btx > tx la descarta
async def test_una_vela_con_volumen_y_sin_sus_operaciones_no_se_guarda_con_cero(falta):
    t = int(datetime(2026, 12, 20, 12, 0, tzinfo=UTC).timestamp())
    v = {"t": t, "o": 100, "h": 101, "l": 99, "c": 100, "v": 10, "bv": 6, "tx": 50, "btx": 30}
    async with slc.mercado("ohlcv", "data_gap") as c:
        assert await ingest.upsert_ohlcv(c, {slc.S: [v]}, {slc.S: slc.S}, t, t + 60) == 1
        assert tuple(await c.fetchrow("SELECT tx, btx FROM ohlcv")) == (50, 30)
        await c.execute("DELETE FROM ohlcv")
        await ingest.upsert_ohlcv(c, {slc.S: [{k: x for k, x in v.items() if k not in falta}]}, {slc.S: slc.S}, t, t + 60)
        assert await c.fetchval("SELECT count(*) FROM ohlcv WHERE volume > 0 AND (tx = 0 OR buy_volume > 0 AND btx = 0)") == 0

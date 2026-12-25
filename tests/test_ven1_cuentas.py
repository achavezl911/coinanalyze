"""VEN-1 (refutacion del 2026-12-25, AUD-03) · que garantiza `covered_seconds = 60` de un minuto de futuros de Binance rehecho con lo que oyo
orderflow (CAP-4): el volumen y la cuenta, exactos; las grandes, solo si su cinta las trae todas. Con Postgres de verdad, el lector y la tarea
de verdad del colector, y lo que manda la bolsa segun lo que se le pida: ejecuciones sueltas (`@trade`) o la operacion junta (`@aggTrade`)."""

from __future__ import annotations

import ast
import asyncio
import contextlib
import random
import re
from datetime import timedelta
from pathlib import Path

import pytest
from base_l61 import base_propia  # noqa: F401
from test_cap4_minuto import A_TIEMPO, FUT, M, fut, lee, oye, pool  # noqa: F401

from app import scalp_collector as sc
from app import scalp_logic as sl

APP = Path(__file__).parents[1] / "app"
PAR = FUT.split("_")[0]
ESCRIBEN = {"scalp_collector.py", "minuto_entero.py"}
CORTE = (30_000, 42_000)  # lo que el colector no oye, en ms del minuto


async def pide_juntas(monkeypatch) -> bool:
    """¿Que operaciones de futuros pide el colector a Binance? Lo dice la direccion que abre, no el texto del modulo."""
    pedidas: list[str] = []

    def connect(url, **_):
        pedidas.append(url)
        raise OSError("sin red")

    monkeypatch.setattr(sc.websockets, "connect", connect)
    tareas = [asyncio.create_task(f()) for n, f in vars(sc).items() if re.fullmatch(r"binance_\w*loop", n)]
    while not re.search(r"@(aggT|t)rade\b", " ".join(pedidas)):
        await asyncio.sleep(0.01)
    for t in tareas:
        t.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await t
    return "@aggTrade" in " ".join(pedidas)


def cinta() -> list[tuple[int, bool, float, int]]:
    """(ms, compra, usd, ejecuciones) de un minuto: 60 operaciones, alguna por encima del umbral entera y por debajo partida."""
    azar = random.Random(3)
    return [(i * 1000 + 500, azar.random() < .5, float(azar.choice([900, 4_000, 60_000, 1_200_000])), azar.randrange(2, 7)) for i in range(60)]


async def entrega(ops, juntas: bool) -> sc.TradeBucket:
    """Por el lector del colector, en un almacen vacio: la fila del minuto que deja."""
    sc.TRADE_STORE.minute.clear()
    for i, (ms, compra, usd, partes) in enumerate(ops):
        for k in range(1 if juntas else partes):
            d = {"e": "aggTrade" if juntas else "trade", "s": PAR, "p": "1", "q": str(usd if juntas else usd / partes), "m": not compra,
                 "T": int(M.timestamp() * 1000) + ms, "E": int(M.timestamp() * 1000) + ms, "a": i, "t": i * 10 + k}
            await sc.handle_binance({"stream": f"{PAR.lower()}@{d['e']}", "data": d})
    return sc.TRADE_STORE.minute.pop((FUT, "binance", int(M.timestamp())))  # ya escrito: lo pendiente no lo rehace nadie


@pytest.mark.parametrize("cinta_entera", [True, False], ids=["cinta-entera", "a-la-cinta-le-falta-una"])
async def test_la_cuenta_que_se_publica_de_un_minuto_rehecho_es_la_de_la_bolsa(pool, monkeypatch, cinta_entera):  # noqa: F811
    monkeypatch.setattr(sc, "now_ms", lambda: int(A_TIEMPO.timestamp() * 1000) - 130_000)
    monkeypatch.setattr(sc, "ACTIVE_SYMBOL_SET", {FUT})
    monkeypatch.setattr(sc.SETTINGS, "TRADESTORE_MAX_BUCKET_MINUTES", 10 ** 8)  # el minuto de la prueba es de otro dia
    juntas, ops = await pide_juntas(monkeypatch), cinta()
    b = await entrega(ops, juntas)
    verdad = b.trade_count, b.buy_vol_usd + b.sell_vol_usd, b.large_buy_usd, b.large_sell_usd  # si no se hubiera perdido nada
    b = await entrega([o for o in ops if not CORTE[0] <= o[0] < CORTE[1]], juntas)
    oido = b.trade_count, b.buy_vol_usd + b.sell_vol_usd, b.large_buy_usd, b.large_sell_usd
    assert oido[0] < verdad[0] and oido[1] < verdad[1]
    for bolsa, cubre in (("binance", 48), ("bybit", 60)):
        x = b if bolsa == "binance" else sc.TradeBucket()
        await pool.execute(
            "INSERT INTO futures_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,trade_count,"
            "covered_seconds) VALUES($1,$2,$3,1,'1min',$4,$5,$6,$7,$8,$9)",
            M, FUT, bolsa, x.buy_vol_usd, x.sell_vol_usd, x.large_buy_usd, x.large_sell_usd, x.trade_count, cubre)
    await pool.execute("INSERT INTO futures_trades_realtime(ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,large_buy_usd,large_sell_usd,"
                       "trade_count,last_px,last_event_ms) SELECT t,$1,'combined',2,0,0,0,0,0,1,(extract(epoch FROM t)*1000)::bigint+4000"
                       " FROM generate_series($2::timestamptz-interval '5 min',$2::timestamptz+interval '55 s',interval '5 s') t", FUT, M)
    await oye(pool, "binance_usdm", [(compra, usd) for _, compra, usd, _ in ops], cinta=None if cinta_entera else 59)
    assert await fut().pasada(pool, None, A_TIEMPO) == 1
    r = (await lee(pool))["binance"]
    async with pool.acquire() as c:
        v = (await sl.futures_flow_windows(c, FUT, [("1m", 60)], M + timedelta(minutes=1)))["1m"]["combined"]
        fila, = await sl.delta_matrix(c, FUT, [("1m", 60)], M + timedelta(minutes=1))
    assert (v["complete"], v["coverage_reason"], v["volume"]) == (True, None, pytest.approx(verdad[1]))
    assert (r["covered_seconds"], r["trade_count"], v["trades"], fila["fut_trades"]) == (60, *[verdad[0]] * 3)  # exacta, como el volumen
    grandes = r["large_buy_usd"], r["large_sell_usd"]
    if cinta_entera:
        assert grandes == pytest.approx(verdad[2:])
    else:  # y con 60 s: una cota por abajo, que no lee nadie
        assert grandes == pytest.approx(oido[2:]) and sum(grandes) < sum(verdad[2:])


# ------------------------------------------------------------------------------------------- quien lee las grandes del total
def textos(fuente: str) -> list[str]:
    """Cada literal de un modulo, con los trozos de una f-string juntos."""
    return ["".join(v.value for v in n.values if isinstance(v, ast.Constant)) if isinstance(n, ast.JoinedStr) else n.value
            for n in ast.walk(ast.parse(fuente)) if isinstance(n, ast.JoinedStr) or (isinstance(n, ast.Constant) and isinstance(n.value, str))]


def lee_las_grandes_del_total(fuente: str) -> bool:
    con = [t for t in textos(fuente) if re.search(r"\blarge_(buy|sell)_usd\b", t)]
    return any("futures_trades_realtime" not in t or "futures_trades_agg" in t for t in con)


def test_nadie_lee_las_grandes_del_total_de_un_minuto():
    """`covered_seconds = 60` no las garantiza: quien las sume en el futuro tiene que saber antes si la cinta las traia todas. Las de las filas
    de 5 s, que CAP-4 no toca, si se leen (/api/stream)."""
    assert lee_las_grandes_del_total('q = "SELECT sum(large_buy_usd) FROM futures_trades_agg"')
    assert lee_las_grandes_del_total('q = f"SELECT large_sell_usd FROM {tabla} WHERE ts > $1"')
    assert not lee_las_grandes_del_total('q = "SELECT large_buy_usd FROM futures_trades_realtime"')
    leen = {p.relative_to(APP).as_posix() for p in APP.rglob("*.py") if lee_las_grandes_del_total(p.read_text())}
    assert leen == ESCRIBEN

"""LR8 · OKX: el contraste exige el volumen exacto celda a celda y dice la cuenta aparte. Desde LR8-B se escribe, con su marca (lo que
esa marca hace esta en tests/test_lr8b_okx.py).

Su historico trae cada ejecucion suelta; el canal en vivo, una por orden agresora y precio. Contra Postgres de verdad."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import base, todo  # noqa: F401 -- base es una fixture
from test_orderflow_repone import RedOkx, _okx
from test_orderflow_repone_pg import MIN, M, R, bd, dsn, hueco, ms  # noqa: F401 -- bd y dsn son fixtures

from app import orderflow as OF

OKX = ["okx_spot", "okx_swap"]
MULT = {"okx_spot": D(1), "okx_swap": D("0.01")}                          # ctVal de BTC-USDT-SWAP
OTROS = [v for v in OF.VENUES_CELDA if v not in OKX]
# un minuto en vivo: (precio, base en monedas, compra), cada una con las ejecuciones en que la parte el historico
ORDENES = [("100000", "11", True, ["4", "4", "3"]), ("100000", "0.5", False, ["0.5"]), ("100001", "0.25", True, ["0.05", "0.2"])]


def sueltas(venue: str, minutos: list[datetime]) -> list[dict]:
    inst = {"okx_spot": "BTC-USDT", "okx_swap": "BTC-USDT-SWAP"}[venue]
    out, seq = [_okx(1000, ms(minutos[0], -1), "1", "1", "buy", inst)], 1000
    for t in minutos:
        for i, (px, _, compra, partes) in enumerate(ORDENES):
            for j, sz in enumerate(partes):
                seq += 1
                out.append(_okx(seq, ms(t, 1000 * i + j), px, str(D(sz) / MULT[venue]), "buy" if compra else "sell", inst))
    out.append(_okx(seq + 1, ms(minutos[-1], 61_000), "1", "1", "buy", inst))      # la de despues: sin ella no se sabe si falta el final
    return out


async def oido(bd, venue: str, t: datetime, cambia=None) -> None:  # noqa: F811
    """El minuto como lo dejo el vivo: una operacion por orden, y la de 1,1 M USD entre las grandes."""
    celdas = {D(100000): [D(11), D("0.5"), D(1100000), D(50000), 1, 1], D(100001): [D("0.25"), D(0), D("25000.25"), D(0), 1, 0]}
    if cambia:
        cambia(celdas)
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,$3,true)",
                     t, venue, sum(c[4] + c[5] for c in celdas.values()))
    await bd.executemany("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9)", [(t, venue, n, *c) for n, c in celdas.items()])
    await bd.execute("INSERT INTO orderflow_grande VALUES ($1,$2,'BTC',100000,11,1100000,true,$3,1000000)", t, venue, f"{t:%H%M}")


async def corre(bd, red, venue: str, carpeta=None, escribe=True):  # noqa: F811
    lineas: list[str] = []
    inf = await R.repone(bd, red, [venue], M - timedelta(hours=1), M + timedelta(hours=1), contraste_n=3, escribe=escribe,
                         ahora=M + timedelta(days=3), log=lineas.append, copias=carpeta)
    return inf, "\n".join(lineas)


ANTES = [M - i * MIN for i in (3, 2, 1)]


@pytest.mark.parametrize("escribe", [True, False])
@pytest.mark.parametrize("iguales", [False, True])
@pytest.mark.parametrize("venue", OKX)
async def test_3_volumen_exacto_se_dice_y_se_escribe_con_la_marca(base, tmp_path, venue, iguales, escribe):  # noqa: F811
    """Hasta LR8-B no se escribia. Que la cuenta coincida en los minutos del contraste no dice nada de los del hueco: la marca va igual."""
    def seis(c):
        c[D(100000)][4:], c[D(100001)][4] = [3, 1], 2
    for t in ANTES:
        await oido(base, venue, t, seis if iguales else None)
    await hueco(base, venue, M, M + 2 * MIN)
    antes = await todo(base)
    inf, log = await corre(base, RedOkx(sueltas(venue, [*ANTES, M, M + MIN])), venue, tmp_path, escribe)
    n = 18 if iguales else 9
    assert (f"{venue}: volumen exacto, celda a celda, en 3 de 3 minutos; aparte, operaciones: vivo {n}, fuente 18; grandes: vivo 3, fuente 0"
            in log)
    assert R.codigo(inf) == 0 and inf["cuenta"] == {"hechos": 2 * escribe, "por_escribir": 2 * (not escribe), "pendientes": 0, "fallidos": 0}
    if not escribe:
        assert await todo(base) == antes and not list(tmp_path.iterdir())
        return
    x = json.loads(await base.fetchval("SELECT recovery_metadata->'repone' FROM data_gap"))
    assert x["cuenta_ajena"] == [[M.isoformat(), (M + 2 * MIN).isoformat()]] and x["metodo"] == R.SIN_CUENTA[venue]
    assert (await todo(base))["orderflow_grande"] == antes["orderflow_grande"]


def _mas(n, i, x):
    def f(c):
        c[n][i] += x
    return f


def _lados(c):
    c[D(100000)][:4] = [c[D(100000)][k] for k in (1, 0, 3, 2)]


CAMBIOS = {"compra": _mas(D(100000), 0, D("0.00000001")), "venta": _mas(D(100000), 1, -D("0.00000001")),
           "compra usd": _mas(D(100001), 2, D("0.01")), "venta usd": _mas(D(100000), 3, -D("0.01")), "lados cambiados": _lados,
           "un nivel de menos": lambda c: c.pop(D(100001)), "un nivel de mas": lambda c: c.update({D(99999): [D(1), D(0), D(99999), D(0), 1, 0]}),
           "otro nivel": lambda c: c.update({D(100002): c.pop(D(100001))})}


@pytest.mark.parametrize("cambio", CAMBIOS)
async def test_4_el_volumen_se_exige_exacto_por_celda(base, cambio):  # noqa: F811
    for i, t in enumerate(ANTES):
        await oido(base, "okx_swap", t, CAMBIOS[cambio] if i == 1 else None)
    await hueco(base, "okx_swap", M, M + 2 * MIN)
    _, log = await corre(base, RedOkx(sueltas("okx_swap", [*ANTES, M, M + MIN])), "okx_swap")
    assert "exacto, celda a celda, en 2 de 3 minutos" in log and log.count("volumen NO exacto, ") == 1


@pytest.mark.parametrize("venue", OTROS)
async def test_4_en_los_demas_la_cuenta_sigue_mandando(base, monkeypatch, venue):  # noqa: F811
    """El mismo volumen por celda y una operacion de mas en la fuente: ninguno se escribe, como antes."""
    def lee(red, v, activo, ini, fin):
        for t in range(ini, fin, 60_000):
            for k, (px, b, compra) in enumerate([("100000", "5", True), ("100000", "6", True), ("100000", "0.5", False), ("100001", "0.25", True)]):
                yield OF.Op(activo, t + k, D(px), D(b), D(px) * D(b), compra, f"{t}-{k}")
    monkeypatch.setitem(R.FUENTES, venue, lee)
    monkeypatch.setattr(R, "API_USDM", timedelta(days=9))
    for t in ANTES:
        await oido(base, venue, t)
    await hueco(base, venue, M, M + 2 * MIN)
    antes = await todo(base)
    inf, log = await corre(base, None, venue)
    assert "NO CUADRA" in log and "operaciones NO: vivo 3 fuente 4" in log and inf["minutos"] == [] and await todo(base) == antes
    assert venue not in R.SIN_CUENTA


async def test_4_un_dia_sin_fichero_queda_pendiente_y_dice_cuando_sale(base):  # noqa: F811
    for t in ANTES:
        await oido(base, "okx_spot", t)
    await hueco(base, "okx_spot", M, M + 2 * MIN)
    antes = await todo(base)
    inf, log = await corre(base, RedOkx([]), "okx_spot")
    assert R.codigo(inf) == 2 and "sin publicar; su fichero suele salir entre las 23:15 y las 23:55 UTC" in log
    assert inf["cuenta"]["pendientes"] == 2 and await todo(base) == antes

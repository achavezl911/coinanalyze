"""LR8 · OKX: el contraste exige el volumen exacto celda a celda y dice la cuenta aparte. Desde LR8-B se escribe, con su marca (lo que
esa marca hace esta en tests/test_lr8b_okx.py); aqui, por la API.

Su historico trae cada ejecucion suelta; el canal en vivo, una por orden agresora y precio. Contra Postgres de verdad."""
from __future__ import annotations

import contextlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import base, todo  # noqa: F401 -- base es una fixture
from test_orderflow_repone import RedOkx, _okx
from test_orderflow_repone_pg import MIN, M, R, bd, dsn, hueco, ms  # noqa: F401 -- bd y dsn son fixtures

from app import flujo_neto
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
    monkeypatch.setattr(R, "API_DERIBIT", timedelta(days=9))
    for t in ANTES:
        await oido(base, venue, t)
    await hueco(base, venue, M, M + 2 * MIN)
    antes = await todo(base)
    inf, log = await corre(base, None, venue)
    assert "NO CUADRA" in log and "operaciones NO: vivo 3 fuente 4" in log and inf["minutos"] == [] and await todo(base) == antes
    assert venue not in R.SIN_CUENTA


async def test_4_un_error_en_el_cuerpo_de_okx_queda_pendiente(base):  # noqa: F811
    class Red:
        def publicado(self, url):
            return False

        def json(self, url, params, pausa=0.0):
            return {"code": "50011", "msg": "Too Many Requests", "data": []}
    for t in ANTES:
        await oido(base, "okx_spot", t)
    await hueco(base, "okx_spot", M, M + 2 * MIN)
    antes = await todo(base)
    inf, log = await corre(base, Red(), "okx_spot")
    assert R.codigo(inf) == 2 and "50011" in log and inf["cuenta"]["pendientes"] == 2 and await todo(base) == antes


@pytest.mark.parametrize("marcado", [True, False])
async def test_3_el_neto_de_las_grandes_distingue_ese_minuto_por_su_marca(base, marcado):  # noqa: F811
    """Por esto estuvo OKX apagado (LR8): sin marca, el minuto contaba como medido y en grandes ponia 0. Con la marca (LR8-B) la compra
    sigue entera y las grandes no tienen dato. Sin ella, lo de antes."""
    await base.execute("CREATE TABLE IF NOT EXISTS orderflow_minuto_resto PARTITION OF orderflow_minuto DEFAULT")
    await base.execute("TRUNCATE orderflow_minuto, orderflow_minuto_hecha")
    hora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    await base.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,'okx_swap','BTC',0,6,true)", hora)
    await base.execute("INSERT INTO orderflow_celda VALUES ($1,'okx_swap','BTC',100000,11,0.5,1100000,50000,3,1)", hora)
    await hueco(base, "okx_swap", hora, hora + MIN, {"cuenta_ajena": [[hora.isoformat(), (hora + MIN).isoformat()]]} if marcado else None)
    await base.execute(OF.SUMA_MINUTO_SQL, "BTC", hora)
    await base.execute(OF.MARCA_MINUTO_SQL, "BTC", hora, 1)
    r = await flujo_neto.neto(base, symbol="BTC", rango=None, desde=hora.isoformat())
    x = r["rangos"]["desde"]
    assert x["cobertura"]["minutos_venue_con_dato"] == 1
    assert x["futuros"]["compra_usd"] == 1_100_000 and x["grandes"]["compra_usd"] == (None if marcado else 0)
    assert ("1 en desde" in r["regla"]) == marcado


@pytest.mark.parametrize(("mandato", "n"), [(["okx_spot"], 5), (OKX, 5), (["okx_spot", "deribit_perp"], 5), (["deribit_perp"], 5), ([], 5),
                                            (["okx_spot", "--contraste", "3"], 3), (["okx_spot", "--contraste", "0"], 0)])
def test_2_cuantos_minutos_compara_el_mandato(monkeypatch, capsys, mandato, n):
    """coin-op no deja pasar --contraste: sin el, cinco, tambien en OKX desde que se escribe (LR8-B); mientras solo se media, diez."""
    pedido = {}

    async def repone(conn, red, venues, desde, hasta, **k):
        pedido.update(k)
        return {"contraste": {}, "minutos": [], "pendientes": [], "elegidos": {}, "menos": [], "cerrados": [], "abiertos": {}, "invalidos": [],
                "escribe": False, "cuenta": {"hechos": 0, "por_escribir": 0, "pendientes": 0, "fallidos": 0}}

    @contextlib.asynccontextmanager
    async def conexion(_):
        yield None

    monkeypatch.setattr(R, "repone", repone)
    monkeypatch.setattr(R, "_conexion", conexion)
    k = mandato.index("--contraste") if "--contraste" in mandato else len(mandato)
    monkeypatch.setattr("sys.argv", ["x", "--desde", "2026-12-04T22", "--hasta", "2026-12-06T00",
                                     *(y for v in mandato[:k] for y in ("--venue", v)), *mandato[k:]])
    assert R.main() == 0 and pedido["contraste_n"] == n

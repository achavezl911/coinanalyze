"""LR8 · OKX: el contraste exige el volumen exacto celda a celda y dice la cuenta aparte, y no se escribe nunca (SIN_CUENTA).

Su historico trae cada ejecucion suelta; el canal en vivo, una por orden agresora y precio. Contra Postgres de verdad."""
from __future__ import annotations

import contextlib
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
    out, seq = [], 1000
    for t in minutos:
        for i, (px, _, compra, partes) in enumerate(ORDENES):
            for j, sz in enumerate(partes):
                seq += 2                                                  # no seguidas: nada dice que sean de la misma orden
                out.append(_okx(seq, ms(t, 1000 * i + j), px, str(D(sz) / MULT[venue]), "buy" if compra else "sell", inst))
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
@pytest.mark.parametrize("venue", OKX)
async def test_3_volumen_exacto_se_dice_y_no_se_escribe(base, tmp_path, venue, escribe):  # noqa: F811
    for t in ANTES:
        await oido(base, venue, t)
    await hueco(base, venue, M, M + 2 * MIN)
    antes = await todo(base)
    inf, log = await corre(base, RedOkx(sueltas(venue, [*ANTES, M, M + MIN])), venue, tmp_path, escribe)
    assert await todo(base) == antes and not list(tmp_path.iterdir())     # ni una fila, ni una copia
    assert R.codigo(inf) == 1 and inf["cuenta"] == {"hechos": 0, "por_escribir": 0, "pendientes": 0, "fallidos": 2}
    assert (f"{venue}: volumen exacto, celda a celda, en 3 de 3 minutos; aparte, operaciones: vivo 9, fuente 18; grandes: vivo 3, fuente 0"
            in log)
    assert log.count("volumen exacto en los 2 niveles; operaciones: vivo 3, fuente 6; grandes: vivo 1 (la mayor, 1100000 USD), fuente 0") == 3
    assert f"NO se escribe: {R.SIN_CUENTA[venue]}" in log and "cuadra" not in log


@pytest.mark.parametrize("venue", OKX)
async def test_3_tampoco_se_escribe_si_la_cuenta_coincide(base, venue):  # noqa: F811
    """Que coincida en los minutos del contraste no dice nada de los del hueco."""
    def seis(c):
        c[D(100000)][4:], c[D(100001)][4] = [3, 1], 2
    for t in ANTES:
        await oido(base, venue, t, seis)
    await hueco(base, venue, M, M + 2 * MIN)
    antes = await todo(base)
    inf, log = await corre(base, RedOkx(sueltas(venue, [*ANTES, M, M + MIN])), venue)
    assert "vivo 18, fuente 18" in log and R.codigo(inf) == 1 and await todo(base) == antes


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
        def json(self, url, params, pausa=0.0):
            return {"code": "50011", "msg": "Too Many Requests", "data": []}
    for t in ANTES:
        await oido(base, "okx_spot", t)
    await hueco(base, "okx_spot", M, M + 2 * MIN)
    antes = await todo(base)
    inf, log = await corre(base, Red(), "okx_spot")
    assert R.codigo(inf) == 2 and "50011" in log and inf["cuenta"]["pendientes"] == 2 and await todo(base) == antes


async def test_3_por_que_esta_apagado_el_neto_de_las_grandes_no_distinguiria_ese_minuto(base):  # noqa: F811
    """Lo mas honrado que se puede escribir con las columnas que hay: celdas exactas, los segundos como estaban, el hueco abierto y
    ninguna grande. Aun asi app/flujo_neto.py suma su fila de orderflow_minuto sin mirar los segundos: el minuto cuenta como medido y
    en grandes pone 0. Si esta prueba cae porque ese lector ya lo aparta, OKX se puede volver a mirar."""
    await base.execute("CREATE TABLE IF NOT EXISTS orderflow_minuto_resto PARTITION OF orderflow_minuto DEFAULT")
    await base.execute("TRUNCATE orderflow_minuto, orderflow_minuto_hecha")
    hora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    await base.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,'okx_swap','BTC',0,6,true)", hora)
    await base.execute("INSERT INTO orderflow_celda VALUES ($1,'okx_swap','BTC',100000,11,0.5,1100000,50000,3,1)", hora)
    await hueco(base, "okx_swap", hora, hora + MIN)
    await base.execute(OF.SUMA_MINUTO_SQL, "BTC", hora)
    await base.execute(OF.MARCA_MINUTO_SQL, "BTC", hora, 1)
    r = await flujo_neto.neto(base, symbol="BTC", rango=None, desde=hora.isoformat())
    x = r["rangos"]["desde"]
    assert x["cobertura"]["minutos_venue_con_dato"] == 1
    assert x["futuros"]["compra_usd"] == 1_100_000 and x["grandes"]["compra_usd"] == 0      # hubo una de 1,1 M; nadie lo dice


@pytest.mark.parametrize(("mandato", "n"), [(["okx_spot"], 10), (OKX, 10), (["okx_spot", "deribit_perp"], 5), (["deribit_perp"], 5), ([], 5),
                                            (["okx_spot", "--contraste", "3"], 3), (["okx_spot", "--contraste", "0"], 0)])
def test_2_cuantos_minutos_compara_el_mandato(monkeypatch, capsys, mandato, n):
    """coin-op no deja pasar --contraste: sin el, OKX, que solo se mide, compara 10."""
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

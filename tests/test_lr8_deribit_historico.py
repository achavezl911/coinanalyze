"""LR8 · deribit_perp: lo que su servidor normal ya no guarda (24 h) sale de history.deribit.com, y solo si se prueba que lo dio todo.

Contra Postgres de verdad. Los dos servidores son un doble que contesta como ellos (ventana, orden, tope por pagina, has_more); lo que
tiene que quedar escrito lo cuenta `a_mano`, que no usa nada de la herramienta."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import base, copias, deshace, todo  # noqa: F401 -- base es una fixture
from test_orderflow_repone_pg import DIA, MIN, M, R, bd, dsn, ms  # noqa: F401 -- bd y dsn son fixtures

V = "deribit_perp"
INST = "BTC-PERPETUAL"
H = timedelta(hours=1)
NORMAL, HIST = "www.deribit.com", "history.deribit.com"


def op(seq: int, t: datetime, mas_ms: int, precio: str = "100000.5", usd: int = 100, compra: bool = True) -> dict:
    return {"trade_seq": seq, "trade_id": str(9_000_000 + 3 * seq), "timestamp": ms(t, mas_ms), "price": D(precio), "amount": D(usd),
            "direction": "buy" if compra else "sell", "instrument_name": INST}


def mercado(desde: datetime, minutos: int, seq: int = 500) -> list[dict]:
    """Cuatro operaciones por minuto: las de los bordes (ms 0 y 59.999), dos en el mismo ms y una grande de vez en cuando."""
    out = []
    for i in range(minutos):
        for j, (mas, usd) in enumerate([(0, 10), (20_000, 250), (20_000, 1_500_000 if i % 3 == 1 else 40), (59_999, 7)]):
            out.append(op(seq + len(out), desde + i * MIN, mas, f"{100_000 + 7 * i + 5 * j}.5", usd, (i + j) % 3 != 0))
    return out


class Deribit:
    """Los dos servidores. `tope`: cuantas da como mucho por pagina. `rompe(host, params, respuesta)`: lo que sale mal.
    El orden es el de verdad (LR8-R, 40 paginas del 2026-12-19): por hora y, dentro de un ms, uno cualquiera, siempre el mismo y el mismo
    pidiendo del reves; la pagina se corta ahi, en medio del ms si cae. `revuelve=False`: dentro del ms, el orden de `ops`."""

    def __init__(self, ops: list[dict], ahora: datetime, tope: int = 1000, rompe=None, revuelve: bool = True):
        self.puesto = {x["trade_id"]: x["trade_seq"] * 856 % 1009 if revuelve else i for i, x in enumerate(ops)}
        self.ops, self.ahora, self.tope, self.rompe, self.pedidos = ops, ahora, tope, rompe, []

    def json(self, url: str, params: dict, pausa: float = 0.0) -> dict:
        assert pausa > 0 and params["instrument_name"] == INST
        host = url.split("/")[2]
        self.pedidos.append((host, dict(params)))
        desde = params["start_timestamp"] if host == HIST else max(params["start_timestamp"], ms(self.ahora - 24 * H))
        sel = [x for x in self.ops if desde <= x["timestamp"] <= params["end_timestamp"]]
        signo = -1 if params["sorting"] == "desc" else 1
        sel.sort(key=lambda x: (signo * x["timestamp"], self.puesto[x["trade_id"]]))
        n = min(params["count"], self.tope)
        r = {"jsonrpc": "2.0", "result": {"trades": sel[:n], "has_more": len(sel) > n}}
        return self.rompe(host, params, r) if self.rompe else r

    def hosts(self) -> set[str]:
        return {h for h, _ in self.pedidos}


def a_mano(ops: list[dict], t: datetime) -> dict:
    """Las celdas de un minuto, contadas aparte: nivel -> [compra_base, venta_base, compra_usd, venta_usd, compras, ventas]."""
    out: dict = {}
    for x in ops:
        if ms(t) <= x["timestamp"] < ms(t) + 60_000:
            c = out.setdefault(D(int(x["price"])), [D(0), D(0), D(0), D(0), 0, 0])
            k = 0 if x["direction"] == "buy" else 1
            c[k] += round(x["amount"] / x["price"], 12)
            c[2 + k] += x["amount"]
            c[4 + k] += 1
    return out


async def escrito(bd, t: datetime) -> dict:  # noqa: F811
    return {f["nivel"]: list(f)[1:] for f in await bd.fetch(
        "SELECT nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas FROM orderflow_celda"
        " WHERE venue = $1 AND symbol = 'BTC' AND ts = $2", V, t)}


async def oido(bd, ops: list[dict], *minutos: datetime) -> None:  # noqa: F811
    """Minutos que el vivo oyo enteros."""
    for t in minutos:
        c = a_mano(ops, t)
        await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,$3,true)",
                         t, V, sum(x[4] + x[5] for x in c.values()))
        await bd.executemany("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9)", [(t, V, n, *x) for n, x in c.items()])


async def abre(bd, desde: datetime, hasta: datetime) -> None:  # noqa: F811
    await bd.execute("INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,"
                     "detection_source,detection_reason,status,resolved_at) VALUES ('orderflow','event_stream',$1,'perp','BTC','event',"
                     "$2,$3,'collector_outage','app.orderflow','prueba','unrecoverable',now())", V, desde, hasta)


async def hueco(bd, ops: list[dict], desde: datetime = M, minutos: int = 4) -> list[datetime]:  # noqa: F811
    """Cinco minutos enteros, el hueco y otros dos enteros."""
    fin = desde + minutos * MIN
    await oido(bd, ops, *(desde - i * MIN for i in range(1, 6)), fin, fin + MIN)
    await abre(bd, desde, fin)
    return [desde + i * MIN for i in range(minutos)]


async def corre(bd, red, ahora: datetime, carpeta=None, *, desde=M - H, hasta=M + H, escribe=True):  # noqa: F811
    lineas: list[str] = []
    inf = await R.repone(bd, red, [V], desde, hasta, contraste_n=5, escribe=escribe, ahora=ahora, log=lineas.append, copias=carpeta)
    return inf, "\n".join(lineas)


async def huecos(bd) -> list[tuple]:  # noqa: F811
    return [(f["status"], R._json(f["recovery_metadata"]).get("repone")) for f in await bd.fetch(
        "SELECT status, recovery_metadata FROM data_gap WHERE feed = 'orderflow' ORDER BY start_ts")]


async def igual_que_la_verdad(bd, ops: list[dict], minutos: list[datetime]) -> set[datetime]:  # noqa: F811
    """Los minutos del hueco que quedaron a 60 s; cada uno, exacto. Los demas, sin una sola celda."""
    llenos = {f["ts"]: f["operaciones"] for f in await bd.fetch(
        "SELECT ts, operaciones FROM orderflow_cobertura WHERE segundos = 60 AND ts = ANY($1::timestamptz[])", minutos)}
    for t in minutos:
        verdad = a_mano(ops, t) if t in llenos else {}
        assert await escrito(bd, t) == verdad, t
        assert llenos.get(t, 0) == sum(x[4] + x[5] for x in verdad.values())
    return set(llenos)


# ------------------------------------------------------------------------------------------------ que servidor
@pytest.mark.parametrize(("pasa", "host"), [(timedelta(0), NORMAL), (timedelta(microseconds=1), HIST), (-H, NORMAL), (20 * 24 * H, HIST)])
async def test_1_la_hora_de_lo_mas_viejo_que_se_necesita_elige_el_servidor(base, pasa, host):  # noqa: F811
    ops = mercado(M - 10 * MIN, 30)
    suyos = await hueco(base, ops)
    red = Deribit(ops, ahora := M - 5 * MIN + R.API_DERIBIT + pasa)       # lo mas viejo es el primer minuto del contraste
    inf, log = await corre(base, red, ahora)
    assert red.hosts() == {host} and R.codigo(inf) == 0
    assert await igual_que_la_verdad(base, ops, suyos) == set(suyos)
    grandes = {f["id"] for f in await base.fetch("SELECT id FROM orderflow_grande")}
    assert grandes == {x["trade_id"] for x in ops if x["amount"] == 1_500_000 and ms(M) <= x["timestamp"] < ms(M + 4 * MIN)}
    ((estado, k),) = await huecos(base)
    assert estado == "recovered" and k["fuente"] == f"https://{host}/api/v2/public/get_last_trades_by_instrument_and_time"
    assert k.get("del_historico") == ([[M.isoformat(), (M + 4 * MIN).isoformat()]] if host == HIST else None)
    assert ("del servidor historico" if host == HIST else "de la API") in log.split("contraste cuadra (5 de 5")[0].splitlines()[-1]


async def test_1_una_corrida_con_los_dos_y_un_minuto_nunca_de_ambos(base):  # noqa: F811
    ops = mercado(M - 10 * MIN, 200)
    viejos, nuevos = await hueco(base, ops), await hueco(base, ops, M + 2 * H, 3)
    red = Deribit(ops, ahora := M + H + R.API_DERIBIT)
    inf, log = await corre(base, red, ahora, hasta=M + 4 * H)
    assert R.codigo(inf) == 0 and red.hosts() == {NORMAL, HIST}
    assert await igual_que_la_verdad(base, ops, viejos + nuevos) == {*viejos, *nuevos}
    assert "4 minutos salen del servidor historico y 3 de la API" in log
    # ninguno pide un minuto del hueco del otro
    for host, p in red.pedidos:
        if p["sorting"] == "asc":
            assert (p["start_timestamp"] < ms(M + H)) == (host == HIST)
    a, b = await huecos(base)
    assert HIST in a[1]["fuente"] and NORMAL in b[1]["fuente"] and "del_historico" not in b[1]


async def test_1_el_normal_vacio_no_certifica_ceros_ni_cambia_de_servidor(base):  # noqa: F811
    """Si guardara menos de lo que se cree: contesta vacio, el contraste no cuadra y no se escribe nada."""
    ops = mercado(M - 10 * MIN, 30)
    suyos = await hueco(base, ops)
    red = Deribit(ops, M + 48 * H)
    antes = await todo(base)
    inf, log = await corre(base, red, M + 2 * H)
    assert R.codigo(inf) == 1 and "NO CUADRA" in log and red.hosts() == {NORMAL}
    assert await todo(base) == antes and not await igual_que_la_verdad(base, ops, suyos)


# ------------------------------------------------------------------------------------------------ lo que se prueba
def _solo_hueco(f):
    """La averia solo toca lo que se pide de ahi en adelante. La cuenta empieza en la operacion de antes: un minuto mas atras."""
    return lambda host, p, r: f(p, r) if p["end_timestamp"] >= ms(M) and p["start_timestamp"] >= ms(M - 6 * MIN) else r


def _sin(*seqs: int):
    def f(p, r):
        r["result"]["trades"] = [x for x in r["result"]["trades"] if x["trade_seq"] not in seqs]
        return r
    return f


def _hasta(t: datetime):
    def f(p, r):
        r["result"] = {"trades": [x for x in r["result"]["trades"] if x["timestamp"] < ms(t)], "has_more": False}
        return r
    return f


def _caido(p, r):
    raise R.Pendiente("no se pudo conectar (timed out)")


PRIMERA = 500 + 4 * 10                                                    # el trade_seq de la primera del hueco: M es el minuto 10
MAL = {
    "caido": (_caido, 0), "vacio": (_hasta(M - H), 0),
    "falta la primera": (_sin(PRIMERA), 0), "falta la ultima": (_sin(PRIMERA + 15), 0), "falta una de en medio": (_sin(PRIMERA + 6), 0),
    "faltan las del minuto 2": (_sin(*range(PRIMERA + 4, PRIMERA + 8)), 0),
    "dice que acaba en el minuto 3": (_hasta(M + 2 * MIN), None), "dice que acaba justo al final": (_hasta(M + 4 * MIN), None),
    "un error en el cuerpo": (lambda p, r: {"jsonrpc": "2.0", "error": {"code": 10028, "message": "too_many_requests"}}, 0),
    "no es un objeto": (lambda p, r: [], 0),
    "otro instrumento": (lambda p, r: {**r, "result": {**r["result"], "trades": [{**x, "instrument_name": "ETH-PERPETUAL"} for x in r["result"]["trades"]]}}, 0),
}


@pytest.mark.parametrize("caso", MAL)
async def test_2_lo_que_el_historico_no_da_entero_queda_pendiente(base, caso):  # noqa: F811
    rompe, escritos = MAL[caso]
    ops = mercado(M - 10 * MIN, 30)
    suyos = await hueco(base, ops)
    antes = await todo(base)
    inf, log = await corre(base, Deribit(ops, M + 72 * H, rompe=_solo_hueco(rompe)), M + 72 * H)
    llenos = await igual_que_la_verdad(base, ops, suyos)                   # lo que se escribio, si algo, es la verdad
    assert R.codigo(inf) == 2 and "PENDIENTE" in log and len(llenos) < 4
    assert inf["cuenta"]["hechos"] == len(llenos) and inf["cuenta"]["pendientes"] == 4 - len(llenos)
    assert (await huecos(base))[0][0] == "unrecoverable"
    if escritos == 0:
        assert not llenos and await todo(base) == antes
    otra, _ = await corre(base, Deribit(ops, M + 72 * H), M + 72 * H)     # cuando el servidor vuelve, se completa
    assert R.codigo(otra) == 0 and await igual_que_la_verdad(base, ops, suyos) == set(suyos)


async def test_2_el_contraste_con_el_historico_caido_no_escribe_nada(base):  # noqa: F811
    ops = mercado(M - 10 * MIN, 30)
    await hueco(base, ops)
    antes = await todo(base)
    inf, _ = await corre(base, Deribit(ops, M + 72 * H, rompe=lambda h, p, r: _caido(p, r)), M + 72 * H)
    assert R.codigo(inf) == 2 and inf["cuenta"]["pendientes"] == 4 and await todo(base) == antes


@pytest.mark.parametrize(("antes_ms", "vale"), [(6 * 3_600_000, True), (6 * 3_600_000 + 1, False)])
def test_2_hasta_donde_se_busca_la_operacion_de_antes(antes_ms, vale):
    ops = [op(1, M, -antes_ms), op(2, M, 5), op(3, M, 60_000), op(4, M, 61_000)]
    lee = R.deribit_historico(Deribit(ops, M + 72 * H), V, "BTC", ms(M), ms(M, 60_000))
    if vale:
        assert [x.ts_ms for x in lee] == [ms(M, 5)]
    else:
        with pytest.raises(R.Pendiente, match="ninguna operacion en las 6 h de antes"):
            list(lee)


@pytest.mark.parametrize(("luego_ms", "vale"), [(6 * 3_600_000 - 1, True), (6 * 3_600_000, False)])
def test_2_hasta_donde_se_busca_la_operacion_de_despues(luego_ms, vale):
    ops = [op(1, M, -1), op(2, M, 5), op(3, M, 60_000 + luego_ms)]
    lee = R.deribit_historico(Deribit(ops, M + 72 * H), V, "BTC", ms(M), ms(M, 60_000))
    if vale:
        assert [x.id for x in lee] == [ops[1]["trade_id"]]
    else:
        with pytest.raises(R.Pendiente, match="se acaba en la operacion 2"):
            list(lee)


async def test_2_un_minuto_sin_operaciones_se_certifica_con_su_cero(base):  # noqa: F811
    todas = mercado(M - 10 * MIN, 30)
    ops = [x for x in todas if not ms(M + MIN) <= x["timestamp"] < ms(M + 2 * MIN)]
    ops = [{**x, "trade_seq": 500 + i} for i, x in enumerate(ops)]        # nadie opero: los numeros siguen seguidos
    suyos = await hueco(base, ops)
    inf, _ = await corre(base, Deribit(ops, M + 72 * H), M + 72 * H)
    assert R.codigo(inf) == 0 and await igual_que_la_verdad(base, ops, suyos) == set(suyos)
    assert await escrito(base, M + MIN) == {}


# ------------------------------------------------------------------------------------------------ las paginas
@pytest.mark.parametrize("tope", [*range(3, 9), 15, 16, 17, 18, 1000])
async def test_3_el_corte_de_pagina_no_quita_ni_repite(base, tope):  # noqa: F811
    """Paginas de 3 a 18: caen en el ms repetido, en el borde del minuto y justo en la ultima del hueco (16) y su cierre (17)."""
    ops = mercado(M - 10 * MIN, 30)
    suyos = await hueco(base, ops)
    inf, _ = await corre(base, Deribit(ops, M + 72 * H, tope), M + 72 * H)
    assert R.codigo(inf) == 0 and await igual_que_la_verdad(base, ops, suyos) == set(suyos)


@pytest.mark.parametrize(("n", "tope", "vale"), [(4, 5, True), (5, 5, False), (6, 5, False)])
def test_3_un_milisegundo_que_no_cabe_en_una_pagina_no_da_vueltas(n, tope, vale):
    ops = [op(1, M, -1), *(op(2 + i, M, 7) for i in range(n)), op(2 + n, M, 60_000), op(3 + n, M, 61_000)]
    lee = R.deribit_historico(Deribit(ops, M + 72 * H, tope), V, "BTC", ms(M), ms(M, 60_000))
    if vale:
        assert len(list(lee)) == n
    else:
        with pytest.raises(R.Pendiente):
            list(lee)


@pytest.mark.parametrize("como", ["repetida", "desordenada"])
async def test_3_una_respuesta_repetida_o_desordenada_da_lo_mismo(base, como):  # noqa: F811
    ops = mercado(M - 10 * MIN, 30)
    suyos = await hueco(base, ops)

    def rompe(host, p, r):
        x = r["result"]["trades"]
        r["result"]["trades"] = [y for z in x for y in (z, dict(z))] if como == "repetida" else x[::-1]
        return r

    inf, _ = await corre(base, Deribit(ops, M + 72 * H, 11, rompe), M + 72 * H)
    assert R.codigo(inf) == 0 and await igual_que_la_verdad(base, ops, suyos) == set(suyos)


# ------------------------------------------------------------------------------------------------ lo que no se toca
async def test_4_el_minuto_de_antes_y_el_de_despues_y_repetir(base):  # noqa: F811
    ops = mercado(M - 10 * MIN, 30)
    await hueco(base, ops)
    fuera = ("SELECT c::text, d::text FROM orderflow_cobertura c LEFT JOIN orderflow_celda d USING (ts, venue, symbol)"
             " WHERE ts < $1 OR ts >= $2 ORDER BY 1, 2")
    antes = await base.fetch(fuera, M, M + 4 * MIN)
    red = Deribit(ops, M + 72 * H)
    await corre(base, red, M + 72 * H)
    assert len(antes) > 7 and await base.fetch(fuera, M, M + 4 * MIN) == antes
    puesto, n = await todo(base), len(red.pedidos)
    inf, _ = await corre(base, red, M + 72 * H)                           # ya repuestos: ni se piden ni se tocan
    assert inf["elegidos"] == {} and len(red.pedidos) == n and await todo(base) == puesto


@pytest.mark.parametrize("oyo", ["menos", "mas"])
async def test_4_un_minuto_a_medias_nunca_pierde_lo_que_se_oyo(base, oyo):  # noqa: F811
    ops = mercado(M - 10 * MIN, 30)
    await oido(base, ops, *(M - i * MIN for i in range(1, 6)))
    await base.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',20,1,true)", M, V)
    x = ops[40]
    usd = x["amount"] + (oyo == "mas")
    k = [0, 0]
    k[x["direction"] != "buy"] = 1
    b = round(x["amount"] / x["price"], 12)
    await base.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9)", M, V, D(int(x["price"])),
                       b * k[0], b * k[1], usd * k[0], usd * k[1], *k)
    antes = await todo(base)
    inf, log = await corre(base, Deribit(ops, M + 72 * H), M + 72 * H)
    if oyo == "menos":
        assert R.codigo(inf) == 0 and await igual_que_la_verdad(base, ops, [M]) == {M}
        ((estado, k),) = await huecos(base)                               # un parcial suelto deja su fila, ya cerrada y con su fuente
        assert estado == "recovered" and HIST in str(await base.fetchval("SELECT recovery_metadata::text FROM data_gap"))
    else:
        assert R.codigo(inf) == 1 and "MENOS que el vivo" in log and await todo(base) == antes


async def test_4_un_hueco_que_cruza_las_00(base, tmp_path):  # noqa: F811
    ops = mercado(DIA - 12 * MIN, 30)
    suyos = await hueco(base, ops, DIA - 2 * MIN, 4)
    antes = await todo(base)
    inf, _ = await corre(base, Deribit(ops, DIA + 72 * H, 7), DIA + 72 * H, tmp_path, desde=DIA - H, hasta=DIA + H)
    assert R.codigo(inf) == 0 and await igual_que_la_verdad(base, ops, suyos) == set(suyos)
    ayer, hoy = copias(tmp_path)                                          # una copia por dia
    assert (await deshace(base, ayer))[0] == 2
    ((estado, k),) = await huecos(base)                                   # el dia que sigue repuesto no olvida de donde salio
    assert estado == "unrecoverable" and k["del_historico"] == [[DIA.isoformat(), (DIA + 2 * MIN).isoformat()]]
    assert k["fuente"] == R.URL_DERIBIT_HIST
    assert (await deshace(base, hoy))[0] == 2 and await todo(base) == antes


# ------------------------------------------------------------------------------------------------ deshacer
async def test_6_deshacer_lo_del_historico_lo_deja_todo_como_estaba(base, tmp_path):  # noqa: F811
    ops = mercado(M - 10 * MIN, 30)
    await hueco(base, ops)
    antes = await todo(base)
    inf, _ = await corre(base, Deribit(ops, M + 72 * H), M + 72 * H, tmp_path)
    assert inf["cuenta"]["hechos"] == 4 and await todo(base) != antes
    (c,) = copias(tmp_path)
    assert (await deshace(base, c))[0] == 4 and await todo(base) == antes


async def test_6_deshacer_una_corrida_no_olvida_el_servidor_de_la_otra(base, tmp_path):  # noqa: F811
    """La misma fila, repuesta en dos corridas: los dos primeros minutos, del historico; los otros dos, de la API."""
    ops = mercado(M - 10 * MIN, 30)
    await hueco(base, ops)
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    await corre(base, Deribit(ops, M + 72 * H), M + 72 * H, tmp_path / "a", hasta=M + 2 * MIN)
    mitad = await todo(base)
    ((estado, k),) = await huecos(base)
    assert estado == "unrecoverable" and k["fuente"] == R.URL_DERIBIT_HIST and k["repuestos"] == 2
    await corre(base, Deribit(ops, M + 2 * H), M + 2 * H, tmp_path / "b")
    ((estado, k),) = await huecos(base)
    assert estado == "recovered" and k["fuente"] == f"{R.URL_DERIBIT} + {R.URL_DERIBIT_HIST}"
    assert k["del_historico"] == [[M.isoformat(), (M + 2 * MIN).isoformat()]]
    await deshace(base, copias(tmp_path / "b")[0])
    assert await todo(base) == mitad

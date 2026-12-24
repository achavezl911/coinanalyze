"""L53-R y L53-P · la herramienta de reposicion ante un fichero que acaba antes de tiempo y ante un dia que ahora no se puede.

Punto 2: un fichero diario bien formado que acaba minutos antes de medianoche certificaba ceros falsos hasta el final.
Punto 6: un fichero sin publicar en el contraste, un codigo HTTP que no es 404 o una bajada cortada paraban la corrida
entera. Ahora ese dia (o ese activo) espera con su motivo, los demas se hacen y la salida lo dice con su codigo.
La base es Postgres de verdad y la fuente del punto 6, un servidor HTTP de verdad en esta maquina."""
from __future__ import annotations

import argparse
import gzip
import http.server
import json
import threading
from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_orderflow_repone import (  # noqa: F401 -- okx_encendido es una fixture
    FILAS_OKX,
    TS,
    Base,
    RedOkx,
    _okx,
    _planta,
    _repone,
    es_vela,
    okx_encendido,
)
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    CAB,
    CONTRASTES,
    DIA,
    DIAS,
    MIN,
    Ficheros,
    M,
    R,
    bd,
    bueno,
    como,
    corre,
    dsn,
    entero,
    fila,
    foto,
    hueco,
    la_de_antes,
    ms,
    oye,
    repuestos,
    tres_dias,
    un_dia,
)

V = "bybit_spot"
DOS = ["bybit_spot", "bybit_linear"]
NOCHE = DIA + timedelta(hours=23, minutes=45)
FIN = DIA + timedelta(days=1)


# ------------------------------------------------------------------------------------------- 2: donde acaba
def acaba(v: str, antes_ms: int) -> Ficheros:
    """El fichero de DIA: una operacion a las 00:00, otra a las 23:46:10 y la ultima, `antes_ms` antes de medianoche."""
    return Ficheros({DIA.date().isoformat(): [
        CAB[v], fila(v, "a", ms(DIA), 100000, 1), la_de_antes(v, NOCHE - MIN), fila(v, "b", ms(NOCHE, 70_000), 100001, 1),
        fila(v, "c", ms(FIN, -antes_ms), 100002, 1)]})


async def _enteros(bd) -> list[int]:  # noqa: F811
    """Los minutos (desde las 23:45) que quedaron certificados."""
    return [(t - NOCHE) // MIN for (t,) in await bd.fetch(
        "SELECT ts FROM orderflow_cobertura WHERE segundos = 60 AND ts >= $1 ORDER BY 1", NOCHE)]


@pytest.mark.parametrize("v", DOS)
@pytest.mark.parametrize(("antes_ms", "primero", "hora"), [
    pytest.param(1, None, None, id="1 ms"), pytest.param(1_000, None, None, id="1 s"),
    pytest.param(3_000, None, None, id="3 s"), pytest.param(30_000, None, None, id="30 s"),
    pytest.param(120_000, None, None, id="120 s justos"), pytest.param(120_001, 12, "23:57:59", id="120 s y 1 ms"),
    pytest.param(600_000, 5, "23:50:00", id="600 s"), pytest.param(600_001, 4, "23:49:59", id="600 s y 1 ms")])
async def test_2_desde_el_minuto_de_la_ultima_operacion_no_se_certifica(bd, v, antes_ms, primero, hora):  # noqa: F811
    await entero(bd, v, NOCHE - MIN)
    await hueco(bd, v, NOCHE, FIN)
    inf, log = await corre(bd, acaba(v, antes_ms), v, NOCHE, FIN)
    assert inf["invalidos"] == [] and inf["contraste"][v]["cuadra"]
    if primero is None:
        assert await _enteros(bd) == list(range(15)) and await como(bd) == [(NOCHE, "recovered", 15, None)]
        assert R.codigo(inf) == 0 and inf["pendientes"] == []
        return
    assert await _enteros(bd) == list(range(primero)) and await como(bd) == [(NOCHE, "unrecoverable", primero, None)]
    assert not await bd.fetchval("SELECT count(*) FROM orderflow_celda WHERE ts >= $1", NOCHE + primero * MIN)
    assert R.codigo(inf) == 2 and len(inf["pendientes"]) == 1 and f"acaba a las {hora} UTC" in log
    assert R.resumen(inf) == f"minutos hechos {primero}, pendientes {15 - primero}, fallidos 0"
    # el mismo fichero otra vez no cambia nada; el entero, que trae otra operacion de ese minuto, lo completa
    antes = await foto(bd)
    inf, _ = await corre(bd, acaba(v, antes_ms), v, NOCHE, FIN, n=0, escribe=False)
    assert await foto(bd) == antes
    red = acaba(v, antes_ms)
    red.dias[DIA.date().isoformat()] += [fila(v, "c2", ms(FIN, -antes_ms), 100002, 2), fila(v, "d", ms(FIN, -1), 100000, 1)]
    inf, _ = await corre(bd, red, v, NOCHE, FIN, n=primero)      # hasta las 23:46: los que quedaron delante estan vacios
    assert R.codigo(inf) == 0 and await _enteros(bd) == list(range(15))
    assert await bd.fetchval("SELECT sum(compra_base) FROM orderflow_celda WHERE ts = $1", NOCHE + primero * MIN) == 3
    assert await como(bd) == [(NOCHE, "recovered", 15, None)]


async def test_2_un_mercado_en_calma_se_repone_hasta_el_minuto_de_su_ultima_operacion(bd):  # noqa: F811
    """La ultima del dia es de las 09:03: lo anterior, ceros incluidos, se certifica sin mas y no se avisa de nada."""
    await entero(bd, V, M - MIN)
    await hueco(bd, V, M, M + 3 * MIN)
    red = Ficheros({DIA.date().isoformat(): [CAB[V], la_de_antes(V, M - MIN), fila(V, 1, ms(M, 5), 100000, 1), fila(V, 2, ms(M + 3 * MIN), 100000, 1)]})
    inf, log = await corre(bd, red, V, M, M + 3 * MIN)
    assert R.codigo(inf) == 0 and "acaba" not in log and await como(bd) == [(M, "recovered", 3, None)]
    await hueco(bd, V, M + 3 * MIN, M + 5 * MIN)                  # ni el de la ultima ni el siguiente
    inf, log = await corre(bd, red, V, M, M + 5 * MIN)
    assert R.codigo(inf) == 2 and "09:03 en adelante no se certifica" in log
    assert R.resumen(inf) == "minutos hechos 0, pendientes 2, fallidos 0"


async def test_2_el_contraste_no_compara_con_lo_que_el_fichero_no_trae(bd):  # noqa: F811
    """El minuto del contraste cae despues del final del fichero: sin comparar no se escribe, y no es un descuadre."""
    await entero(bd, V, FIN - MIN)
    await hueco(bd, V, FIN, FIN + MIN)
    red = acaba(V, 600_000)
    red.dias |= {FIN.date().isoformat(): bueno(V, FIN)}
    inf, log = await corre(bd, red, V, FIN, FIN + MIN)
    assert R.codigo(inf) == 2 and "sin contraste, 2026-10-10: el fichero acaba a las 23:50:00" in log
    assert inf["minutos"] == [] and await como(bd) == [(FIN, "unrecoverable", None, None)]


# ------------------------------------------------------------------------------------------- 6: la fuente
class _Fuente(http.server.BaseHTTPRequestHandler):
    """{(simbolo, dia): bytes del .csv.gz | codigo HTTP | ('cortada', bytes)}; lo que no esta, 404."""

    que: dict = {}

    def do_GET(self):
        nombre = self.path.split("?")[0].rsplit("/", 1)[-1].removesuffix(".csv.gz")
        x = self.que.get((nombre[:7], nombre[-10:]), 404)
        if isinstance(x, int):
            self.send_error(x)
            return
        entero, cuerpo = (x[1], x[1][:len(x[1]) // 2]) if isinstance(x, tuple) else (x, x)
        self.send_response(200)
        self.send_header("Content-Length", str(len(entero)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


class _ConVelas(R.Red):
    """La Red de verdad; las velas, las de los ficheros BUENOS de esos dias (nunca sale a la red)."""

    def json(self, url, params, pausa=0.0):
        if es_vela(url):
            return Ficheros({d.date().isoformat(): bueno(f"bybit_{params['category']}", d) for d in (DIA, *DIAS)}).json(url, params)
        return super().json(url, params, pausa)


@pytest.fixture
def fuente(monkeypatch):
    """Los ficheros de Bybit servidos por HTTP: devuelve (la Red de verdad, sin reintentos; el dict de lo que sirve)."""
    que: dict = {}
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("F", (_Fuente,), {"que": que}))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    for v, u in R.URL_BYBIT.items():
        monkeypatch.setitem(R.URL_BYBIT, v, f"http://127.0.0.1:{s.server_port}/" + u.rsplit("/", 1)[-1])
    yield _ConVelas(intentos=1), que
    s.shutdown()
    s.server_close()


def gz(lineas: list[str]) -> bytes:
    return gzip.compress(("\n".join(lineas) + "\n").encode())


def sirve(que: dict, v: str) -> None:
    que.clear()
    que.update({("BTCUSDT", d.date().isoformat()): gz(bueno(v, d)) for d in DIAS})


MOTIVOS = {"sin publicar": (lambda b: 404, "sin publicar"), "410": (lambda b: 410, "HTTP 410"),
           "429": (lambda b: 429, "HTTP 429"), "500": (lambda b: 500, "HTTP 500"),
           "cortada": (lambda b: ("cortada", b), "bajada cortada")}


@pytest.mark.parametrize("cual", [0, 1, 2], ids=["el primero", "el de en medio", "el ultimo"])
@pytest.mark.parametrize("motivo", MOTIVOS)
async def test_6_un_dia_que_ahora_no_se_puede_espera_y_los_demas_se_hacen(bd, fuente, motivo, cual):  # noqa: F811
    red, que = fuente
    huecos = await tres_dias(bd, V)
    sirve(que, V)
    dia, d = DIAS[1 + cual], DIAS[1 + cual].date()
    clave = ("BTCUSDT", d.isoformat())
    que[clave] = MOTIVOS[motivo][0](que[clave])
    inf, log = await corre(bd, red, V, DIAS[1], DIAS[3] + timedelta(days=1))
    todos = {m for a, b in huecos for m in (a, b - MIN)}
    suyos = {m for m in todos if m.date() == d}
    # un activo, tres dias: el que no se puede, entero sin tocar; los otros dos, enteros
    assert set(await repuestos(bd)) == todos - suyos
    assert not await bd.fetchval("SELECT count(*) FROM orderflow_celda WHERE ts >= $1 AND ts < $2 AND ts <> ALL($3::timestamptz[])",
                                 dia, dia + timedelta(days=1), CONTRASTES)
    assert inf["invalidos"] == [] and R.codigo(inf) == 2
    assert len(inf["pendientes"]) == 1 and f"{d}: {MOTIVOS[motivo][1]}" in inf["pendientes"][0] and "PENDIENTE" in log
    assert R.resumen(inf) == f"minutos hechos {len(todos - suyos)}, pendientes {len(suyos)}, fallidos 0"
    assert [(x[0], x[1], x[3]) for x in await como(bd)] == [
        (a, "unrecoverable" if {a, b - MIN} & suyos else "recovered", None) for a, b in huecos]
    sirve(que, V)                                                 # y cuando se puede, otra corrida lo completa
    inf, _ = await corre(bd, red, V, DIAS[1], DIAS[3] + timedelta(days=1))
    assert R.codigo(inf) == 0 and await como(bd) == [(a, "recovered", 2, None) for a, _ in huecos]
    assert R.resumen(inf) == f"minutos hechos {len(suyos)}, pendientes 0, fallidos 0"


@pytest.mark.parametrize("propio", [False, True], ids=["sin minutos propios", "con minutos propios"])
@pytest.mark.parametrize("motivo", MOTIVOS)
@pytest.mark.parametrize("escribe", [False, True])
async def test_6_el_fichero_del_contraste_que_no_esta_no_para_la_corrida(bd, fuente, motivo, propio, escribe):  # noqa: F811
    """Sin contraste no se escribe: los minutos de D esperan. D+1 y D+2 se hacen si tienen minutos oidos con que contrastar;
    si no, esperan tambien (en la base la corrida acababa ahi con una excepcion)."""
    red, que = fuente
    await tres_dias(bd, V)
    sirve(que, V)
    clave = ("BTCUSDT", DIAS[0].date().isoformat())
    que[clave] = MOTIVOS[motivo][0](que[clave])
    if not propio:                                                # si no, D+1 00:00 tiene delante un minuto entero, de D
        for t in ("orderflow_cobertura", "orderflow_celda"):      # CIN-1: con celdas y sin fila ni hueco tambien es entero, y vale
            await bd.execute(f"DELETE FROM {t} WHERE ts = ANY($1::timestamptz[])", CONTRASTES)
    antes = await foto(bd)
    inf, log = await corre(bd, red, V, DIAS[1], DIAS[3] + timedelta(days=1), escribe=escribe)
    hechos = {DIAS[2], DIAS[3] - MIN, DIAS[3], DIAS[3].replace(hour=9), DIAS[3].replace(hour=9, minute=1)} if propio else set()
    assert R.codigo(inf) == 2 and f"sin contraste, {DIAS[0].date()}: {MOTIVOS[motivo][1]}" in log and inf["invalidos"] == []
    assert inf["cuenta"] == {"hechos": len(hechos) if escribe else 0, "por_escribir": 0 if escribe else len(hechos),
                             "pendientes": 8 - len(hechos), "fallidos": 0}
    assert {m["ts"] for m in inf["minutos"]} == ({m.isoformat() for m in hechos} if escribe else set())
    if not (escribe and propio):
        assert await foto(bd) == antes


async def test_6_un_activo_que_no_se_puede_no_para_a_los_otros(bd, fuente):  # noqa: F811
    red, que = fuente
    await tres_dias(bd, V)
    sirve(que, V)
    que |= {("ETHUSDT", d.date().isoformat()): 410 for d in DIAS}      # un 403 pararia Bybit entera (LR8-B-R)
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) "
                     "VALUES ($1,$2,'ETH',60,0,true), ($3,$2,'ETH',10,0,true)", DIAS[1] - MIN, V, DIAS[1])
    inf, _ = await corre(bd, red, V, DIAS[1], DIAS[3] + timedelta(days=1))
    assert R.codigo(inf) == 2 and [p.split(" (")[0] for p in inf["pendientes"]] == [
        "bybit_spot ETH sin contraste, 2026-10-09: HTTP 410"]
    assert inf["cuenta"]["hechos"] == 8 and all(e == "recovered" for _, e, _, _ in await como(bd))


@pytest.mark.parametrize(("x", "clase"), [
    (("cortada", b"x" * 100), "Pendiente"), (gz([CAB[V]])[:-12], "Invalido")],
    ids=["faltan bytes de la respuesta", "llega entero un gz partido"])
def test_6_una_bajada_cortada_no_es_un_fichero_malo(fuente, x, clase):
    red, que = fuente
    if isinstance(x, tuple):
        x = ("cortada", gz(bueno(V, DIA)))
    que["BTCUSDT", DIA.date().isoformat()] = x
    with pytest.raises(getattr(R, clase)) as e:
        list(R.bybit(red, V, "BTC", ms(M), ms(M + MIN)))
    assert type(e.value).__name__ == clase


@pytest.mark.parametrize("codigo", [400, 403, 404, 429, 500])
def test_6_las_fuentes_que_paginan_tambien_dicen_el_codigo(fuente, codigo):
    red, que = fuente
    que["BTCUSDT", "2026-10-10"] = codigo
    with pytest.raises(R.Pendiente, match=f"^HTTP {codigo}$"):
        red.json(R.URL_BYBIT[V].format(i="BTCUSDT", d="2026-10-10"), {"limit": 1})


def test_6_una_fuente_que_no_contesta(monkeypatch):
    with pytest.raises(R.Pendiente, match="no se pudo conectar"):
        R.Red(intentos=1).json("http://127.0.0.1:9", {})


@pytest.mark.usefixtures("okx_encendido")
async def test_6_una_fuente_que_cae_a_mitad_deja_lo_escrito_y_cuenta_lo_que_falta():
    """Un venue que pagina (okx_encendido): el contraste y el primer tramo (un minuto suelto) salen; en el segundo contesta 500."""
    lejos = TS - timedelta(minutes=4)

    class Cae(RedOkx):
        def pagina(self, ini, fin):
            if fin == ms(TS + 2 * MIN):
                raise R.Pendiente("HTTP 500")
            return super().pagina(ini, fin)

    def base_():
        b = Base()
        _planta(b)
        for i in (5, 6):                                           # con que contrastarlo: dos minutos oidos, uno sin nada
            b.cob["okx_swap", "BTC", TS - i * MIN] = [60, 6 - i, True]
        b.celdas["okx_swap", "BTC", TS - 5 * MIN] = {D(80000): [D("0.02"), D(0), D("1600"), D(0), 1, 0]}
        b.gaps.append({"id": 9, "venue": "okx_swap", "symbol": "BTC", "start_ts": lejos, "end_ts": lejos + MIN,
                       "status": "unrecoverable", "recovery_metadata": {}, "evidence_type": "disconnect"})
        return b

    filas = [_okx(600, ms(TS - 5 * MIN, 30), "80000", "2", "buy"), *FILAS_OKX[1:]]      # sin la de TS - 200 s, que caeria en `lejos`
    base, entera = base_(), base_()
    await _repone(entera, RedOkx(filas))
    inf, log = await _repone(base, Cae(filas))
    assert R.codigo(inf) == 2 and "HTTP 500: 2 minutos" in log and ("okx_swap", "BTC", TS) not in base.cob
    assert {g["id"]: g["status"] for g in base.gaps} == {1: "unrecoverable", 9: "recovered"}
    assert base.cob["okx_swap", "BTC", lejos] == entera.cob["okx_swap", "BTC", lejos] == [60, 0, True]
    assert inf["cuenta"] == {"hechos": 1, "por_escribir": 0, "pendientes": 2, "fallidos": 0}


# ------------------------------------------------------------------------------------------- 6: la salida
@pytest.mark.parametrize(("caso", "rc", "ultima"), [
    ("todo", 0, "minutos hechos 8, pendientes 0, fallidos 0"),
    ("pendiente", 2, "minutos hechos 5, pendientes 3, fallidos 0"),
    ("fallido", 1, "minutos hechos 5, pendientes 0, fallidos 3"),
    ("los dos", 1, "minutos hechos 3, pendientes 2, fallidos 3"),
    ("ensayo", 0, "ensayo, no se escribe (8 minutos listos para --escribe): minutos hechos 0, pendientes 0, fallidos 0"),
])
async def test_6_el_codigo_de_salida_y_la_ultima_linea(bd, dsn, monkeypatch, capsys, tmp_path, caso, rc, ultima):  # noqa: F811
    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path))          # el mandato guarda ahi la copia de lo que borra (LR2)
    await tres_dias(bd, V)
    dias = {x.date().isoformat(): bueno(V, x) for x in DIAS}
    if caso in ("fallido", "los dos"):
        dias[DIAS[1].date().isoformat()] = []
    if caso == "pendiente":
        del dias[DIAS[1].date().isoformat()]
    if caso == "los dos":
        del dias[DIAS[2].date().isoformat()]
    monkeypatch.setattr(R, "Red", lambda: Ficheros(dias))
    args = argparse.Namespace(dsn=dsn, desde=DIAS[1].isoformat(), hasta=(DIAS[3] + timedelta(days=1)).isoformat(),
                              venue=[V], contraste=1, escribe=caso != "ensayo")
    assert await R._main(args) == rc
    salida = capsys.readouterr().out
    assert salida.rstrip("\n").split("\n")[-1] == ultima
    json.loads(salida[salida.index("\n{\n") + 1:salida.rindex("}") + 1])      # el JSON de siempre, delante


@pytest.mark.parametrize("v", DOS)
async def test_con_los_ficheros_enteros_todo_queda_como_antes(bd, v):  # noqa: F811
    """Diferencial: la foto de la base con dias completos, contra la que dejaba la version anterior (fijada aqui por sus
    totales; la comparacion con el codigo de la base esta en la entrega)."""
    huecos = await tres_dias(bd, v)
    await oye(bd, v, DIAS[1] + 2 * MIN, [], 20)
    red = un_dia(v, dia=DIA)
    red.dias = {x.date().isoformat(): bueno(v, x) for x in DIAS}
    inf, _ = await corre(bd, red, v, DIAS[1], DIAS[3] + timedelta(days=1))
    assert R.codigo(inf) == 0 and [m["ts"] for m in inf["minutos"]] == sorted(
        {m.isoformat() for a, b in huecos for m in (a, b - MIN)} | {(DIAS[1] + 2 * MIN).isoformat()})
    assert {e for _, e, _, _ in await como(bd)} == {"recovered"}

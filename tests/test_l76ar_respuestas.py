"""L76-A-R: un hueco solo se cierra con una respuesta que hable de lo pedido.

La tabla: cada forma de respuesta, puesta en la pregunta ancha, en el control y en la pregunta suelta, por la corrida ENTERA
(run() y su latido) con el cliente de verdad sobre un transporte doblado y Postgres de verdad.
"""

from __future__ import annotations

import json
import math
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
from l76a_base import ayer, esquema, nombre  # noqa: F401 -- las fixtures

import scripts.archive_beyond_horizon as abh
import scripts.recupera_huecos as rh
from app.coinalyze import CoinalyzeClient, CoinalyzeError, Historial
from app.data_gaps import record_data_gap, record_event_stream_loss
from app.datos import data_gap as DG

BTC, ETH, SOL = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"
MIN, HORA, DIA = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
CINCO = 5 * MIN
ABIERTO, HORIZONTE, AUSENCIA = "unresolved", "provider_horizon_exhausted", "source_response_absence"


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global VIEJO, RODEADO, LEJOS, SERVIDO
    VIEJO = datetime.fromtimestamp(ayer(), UTC) - 20 * DIA + 4 * HORA
    # Tres huecos de un dia. La fuente sirve [RODEADO - 1 h, SERVIDO + 1 h) menos el primero, y nada cerca del segundo.
    RODEADO, LEJOS, SERVIDO = VIEJO + 10 * HORA, VIEJO, VIEJO + 10 * HORA + 30 * MIN


def _s(t: datetime) -> int:
    return int(t.timestamp())


def _fila(t) -> dict:
    return {"t": t, "o": 1, "h": 1, "l": 1, "c": 1, "v": 1, "bv": 1, "tx": 1, "btx": 1}


def de_verdad(simbolo: str, ini: int, fin: int) -> list[dict]:
    """Lo que la fuente tiene de verdad entre `ini` y `fin`."""
    vivo = _s(datetime.now(UTC) - 23 * HORA)
    return [_fila(t) for t in range(-(-ini // 60) * 60, fin + 1, 60) if t >= vivo or (
        simbolo == BTC and _s(RODEADO - HORA) <= t < _s(SERVIDO + HORA) and not _s(RODEADO) <= t < _s(RODEADO + CINCO))]


def nombra(filas, simbolo=BTC) -> list[dict]:
    return [{"symbol": simbolo, "history": filas}]


def con(t):
    """La respuesta de verdad y, detras, una fila mas con esa marca."""
    return lambda b, i, f: nombra([*b, _fila(t)])


# forma -> (cuerpo(filas de verdad, inicio, fin), huecos de BTC que cierra puesta en la ancha, en el control y en la suelta)
NADA = (0, 0, 0)
FORMAS = {
    # hablan de lo pedido
    "de verdad": (lambda b, i, f: nombra(b), (2, 2, 2)),
    "lista vacia del todo": (lambda b, i, f: [], (3, 0, 2)),
    "el simbolo con history vacia": (lambda b, i, f: nombra([]), (3, 0, 2)),
    "dos simbolos, el nuestro entre ellos": (lambda b, i, f: nombra(b, SOL) + nombra(b), (2, 2, 2)),
    "filas repetidas": (lambda b, i, f: nombra([*b, *b]), (2, 2, 2)),
    "filas en desorden": (lambda b, i, f: nombra(b[::-1]), (2, 2, 2)),
    "marcas en texto que es un numero": (lambda b, i, f: nombra([{**x, "t": str(x["t"])} for x in b]), (2, 2, 2)),
    "cortada a las 20 primeras": (lambda b, i, f: nombra(b[:20]), (1, 2, 2)),
    "cortada a las 20 ultimas": (lambda b, i, f: nombra(b[-20:]), (1, 2, 2)),
    # las dos marcas de los bordes de lo pedido, en la suelta, rodean al hueco: y rodear es la prueba de ausencia de `decidir`, de antes
    "solo los bordes": (lambda b, i, f: nombra([_fila(i), _fila(f)]), (1, 2, 2)),
    # no hablan de lo pedido
    "otro simbolo con filas": (lambda b, i, f: nombra(b or [_fila(i)], SOL), NADA),
    "otro simbolo sin filas": (lambda b, i, f: nombra([], SOL), NADA),
    "dos simbolos y falta el nuestro": (lambda b, i, f: nombra(b, SOL) + nombra(b, ETH), NADA),
    "null": (lambda b, i, f: None, NADA),
    "un objeto de error": (lambda b, i, f: {"error": "x"}, NADA),
    "un error dentro de la lista": (lambda b, i, f: [{"error": "x"}], NADA),
    "un elemento null": (lambda b, i, f: [None], NADA),
    "sin history": (lambda b, i, f: [{"symbol": BTC}], NADA),
    "history null": (lambda b, i, f: nombra(None), NADA),
    "history objeto": (lambda b, i, f: nombra({"0": {"t": i}}), NADA),
    "history texto": (lambda b, i, f: nombra("sin datos"), NADA),
    "symbol null": (lambda b, i, f: nombra(b, None), NADA),
    "la buena y otro sin history": (lambda b, i, f: [*nombra(b), {"symbol": SOL}], NADA),
    "la buena y la misma con null": (lambda b, i, f: [*nombra(b), *nombra(None)], NADA),
    "el simbolo repetido, la segunda vacia": (lambda b, i, f: nombra(b or [_fila(i)]) + nombra([]), NADA),
    "una fila null": (lambda b, i, f: nombra([*b, None]), NADA),
    "una fila sin t": (lambda b, i, f: nombra([*b, {"o": 1}]), NADA),
    "t null": (con(None), NADA),
    "t texto": (con("ayer"), NADA),
    "t lista": (con([1]), NADA),
    "t booleano": (con(True), NADA),
    "t 1e20": (con(1e20), NADA),
    "t infinito": (con(math.inf), NADA),
    "t nan": (con(math.nan), NADA),
    "t negativo": (con(-60), NADA),
    "t cero": (con(0), NADA),
    "todas en ms": (lambda b, i, f: nombra([_fila(x["t"] * 1000) for x in b or [_fila(i)]]), NADA),
    "todas de otro dia": (lambda b, i, f: nombra([_fila(x["t"] - 86400) for x in b or [_fila(i)]]), NADA),
}
YA_ERROR = ("null", "un objeto de error")  # el cliente las da por CoinalyzeError desde siempre
PAPELES = ("ancha", "control", "suelta")


class Libre:
    async def acquire(self, _n) -> None:
        return None


def cliente(contesta) -> type[CoinalyzeClient]:
    """El cliente de verdad; lo unico doblado es la red. contesta(simbolos, ini, fin) -> cuerpo."""
    class Cliente(CoinalyzeClient):
        def __init__(self, _url="x", clave="x", limitador=None):
            super().__init__("https://fuente.invalid", clave, limitador or Libre())

            def red(peticion: httpx.Request) -> httpx.Response:
                q = peticion.url.params
                return httpx.Response(200, content=json.dumps(contesta(q["symbols"], int(q["from"]), int(q["to"]))).encode())
            self._client = httpx.AsyncClient(base_url="https://fuente.invalid", transport=httpx.MockTransport(red))
    return Cliente


async def hueco(c, ini, *, symbol=BTC, fin=None) -> int:
    return await record_data_gap(c, feed="ohlcv_1min", feed_class="cadence", exchange="binance", market="perpetual", symbol=symbol,
                                 granularity="1min", start=ini, end=fin or ini + CINCO, evidence_type="missing_interval",
                                 detection_reason="r", detection_source="prueba", expected_cadence=MIN)


async def metodos(c) -> dict[int, str]:
    return {f["id"]: f["m"] or f["status"] for f in await c.fetch(
        "SELECT id, status, recovery_metadata->>'method' AS m FROM data_gap ORDER BY id")}


@pytest.fixture
def corre(esquema, monkeypatch, tmp_path):  # noqa: F811
    """La corrida del timer, como la hace main(): run() y, si acaba, el latido."""
    esq, _ = esquema
    latido = tmp_path / "latido.json"

    async def crea(*_a, **_k):
        return await asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=1, max_size=2, server_settings={
            "search_path": f"{esq},public", "timezone": "UTC"})

    def ajustes():
        return SimpleNamespace(COINALYZE_RATE_LIMIT_UNITS=100_000, COINALYZE_BASE_URL="x", API_KEY="x", SYMBOLS=[BTC, ETH, SOL],
                               DERIVADOS_RETENTION_DAYS=90)

    async def ya(contesta) -> dict:
        latido.unlink(missing_ok=True)
        monkeypatch.delenv("RECUPERA_ARCHIVA", raising=False)
        for que, valor in (("LATIDO", latido), ("CoinalyzeClient", cliente(contesta)), ("create_pool", crea), ("RITMO_S", 0),
                           ("get_settings", ajustes)):
            monkeypatch.setattr(rh, que, valor)
        try:
            rh.escribe_latido(rh.LATIDO, await rh.run(60))
        except Exception as exc:  # noqa: BLE001 -- que forma tira la corrida lo juzga cada prueba
            return {"sin_latido": repr(exc)}
        return json.loads(latido.read_text())["archivo"]
    return ya


# ------------------------------------------------------------------------------------------------------------- la tabla
@pytest.mark.parametrize("papel", PAPELES)
@pytest.mark.parametrize("forma", FORMAS)
async def test_la_tabla(esquema, corre, forma, papel):  # noqa: F811
    _, c = esquema
    a, b, s = [await hueco(c, ini) for ini in (RODEADO, LEJOS, SERVIDO)]
    otro = await hueco(c, VIEJO, symbol=ETH)  # el grupo siguiente, con respuestas buenas: la pasada sigue
    cuerpo, cierran = FORMAS[forma]
    n, pedidas = PAPELES.index(papel), []

    def contesta(simbolo, ini, fin):
        buenas = de_verdad(simbolo, ini, fin)
        if simbolo != BTC:
            return nombra(buenas, simbolo)
        pedidas.append((ini, fin))
        return cuerpo(buenas, ini, fin) if len(pedidas) == n + 1 else nombra(buenas)
    archivo = await corre(contesta)
    e = await metodos(c)
    assert (sum(e[x] != ABIERTO for x in (a, b, s)), "sin_latido" in archivo) == (cierran[n], False), (e, archivo)
    assert e[otro] == HORIZONTE and archivo["cursor"] == 0 and archivo["mirados"] == 4
    if cierran[n] == 2:
        assert (e[a], e[s]) == (AUSENCIA, ABIERTO)
        assert e[b] == (AUSENCIA if (forma, papel) == ("solo los bordes", "suelta") else HORIZONTE)
    if cierran == NADA:  # cuenta como fallo del proveedor, no como control vacio ni como horizonte
        assert archivo.get("error") == 1 and "control_vacio" not in archivo, archivo


@pytest.mark.parametrize("forma", [f for f, (_, n) in FORMAS.items() if n == NADA])
async def test_a_todo_lo_mismo_para_a_los_dos_fallos_y_deja_latido(esquema, corre, forma):  # noqa: F811
    """La fuente contesta asi a TODO, tambien a la recuperacion de un hueco joven: no se cierra nada y el cursor espera."""
    _, c = esquema
    ids = [await hueco(c, RODEADO + d * DIA) for d in range(4)]
    await hueco(c, datetime.now(UTC).replace(second=0, microsecond=0) - 3 * HORA)
    archivo = await corre(lambda s, i, f: FORMAS[forma][0](de_verdad(s, i, f), i, f))
    if forma in YA_ERROR:  # error en la recuperacion: sin latido, como siempre
        assert "Unexpected payload" in archivo["sin_latido"]
    else:
        assert (archivo.get("error"), archivo.get("cursor")) == (2, ids[1]), archivo
    assert {m for i, m in (await metodos(c)).items() if i in ids} == {ABIERTO}


async def test_repetida_con_la_fuente_ya_sana_cierra_lo_que_toca(esquema, corre):  # noqa: F811
    """Tarde y repetido: lo que una mala respuesta dejo abierto lo cierra la siguiente buena, y otra mas no toca nada."""
    _, c = esquema
    ids = [await hueco(c, ini) for ini in (RODEADO, LEJOS, SERVIDO)]
    await corre(lambda s, i, f: nombra(None, s))
    assert set((await metodos(c)).values()) == {ABIERTO}

    def buena(s, i, f):
        return nombra(de_verdad(s, i, f), s)
    await corre(buena)
    cerradas = await c.fetch("SELECT * FROM data_gap WHERE status <> 'unresolved' ORDER BY id")
    assert list((await metodos(c)).values()) == [AUSENCIA, HORIZONTE, ABIERTO] and [f["id"] for f in cerradas] == ids[:2]
    await corre(buena)
    assert await c.fetch("SELECT * FROM data_gap WHERE status <> 'unresolved' ORDER BY id") == cerradas


# ------------------------------------------------------------------------------------------------------ la regla, a solas
@pytest.mark.parametrize(("t", "vale"), [
    (1000 - 301, False), (1000 - 300, True), (1000, True), (2000, True), (2001, False), (1500.9, True), ("1500", True),
])
def test_el_borde_de_lo_pedido(t, vale):
    h = Historial({BTC: [_fila(t)]})
    if vale:
        assert abh.marcas_de(h, BTC, 1000, 2000) == [datetime.fromtimestamp(int(t), UTC)]
    else:
        with pytest.raises(abh.SinRespuesta):
            abh.marcas_de(h, BTC, 1000, 2000)


def test_la_regla_es_una_sola():
    assert rh._marcas is abh.pide_marcas and rh.marcas_de is abh.marcas_de and rh.SinRespuesta is abh.SinRespuesta
    assert issubclass(abh.SinRespuesta, ValueError)


# ------------------------------------------------------------------------------ scripts/archive_beyond_horizon.py, a mano
@pytest.mark.parametrize("papel", ["ancha", "control"])
@pytest.mark.parametrize("forma", FORMAS)
async def test_el_archivador_a_mano_con_la_misma_regla(esquema, forma, papel):  # noqa: F811
    _, c = esquema
    huecos = [await hueco(c, ini) for ini in (RODEADO, LEJOS, SERVIDO)]
    cuerpo, cierran = FORMAS[forma]
    # aqui cada hueco lleva SU pregunta ancha, asi que los bordes rodean a los tres
    esperan = cierran[1] if papel == "control" else 3 if forma == "solo los bordes" else cierran[0]
    reciente = _s(datetime.now(UTC) - DIA)

    def contesta(simbolo, ini, fin):
        buenas = de_verdad(simbolo, ini, fin)
        return cuerpo(buenas, ini, fin) if (ini > reciente) == (papel == "control") else nombra(buenas)
    cache: dict = {}
    async with cliente(contesta)() as cli:
        if forma in YA_ERROR:
            with pytest.raises(CoinalyzeError):
                await abh._procesar(c, cli, huecos[0], cache)
            salidas = []
        else:
            salidas = [await abh._procesar(c, cli, i, cache) for i in huecos]
    assert sum(m != ABIERTO for m in (await metodos(c)).values()) == esperan, salidas
    if cierran == NADA:
        assert all(s["accion"] == "rechazar" and set(s) == {"gap", "accion", "motivo"} for s in salidas) and cache == {}


# ---------------------------------------------------------------------------------------------- --parte, la misma regla
@pytest.mark.parametrize(("forma", "archiva"), [
    ("lista vacia del todo", True), ("el simbolo con history vacia", True), ("otro simbolo sin filas", False),
    ("history null", False), ("t null", False), ("una fila null", False), ("todas en ms", False),
])
async def test_parte_no_archiva_con_una_respuesta_que_no_habla_de_lo_pedido(esquema, forma, archiva):  # noqa: F811
    _, c = esquema
    ahora = datetime.now(UTC).replace(second=0, microsecond=0)
    ini = ahora - 40 * HORA
    await hueco(c, ini, fin=ini + 10 * MIN)
    await c.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                    " SELECT $1::timestamptz + k * interval '1 minute',$2,'1min',1,1,1,1,1,1,1,1 FROM generate_series(5,9) k", ini, BTC)

    def contesta(_simbolo, i, f):
        return FORMAS[forma][0]([], i, f) if i < _s(ahora - DIA) else nombra([_fila(i)])
    async with cliente(contesta)() as cli:
        info = (await rh.parte(c, cli, ahora=ahora, permitidos=frozenset({BTC}), seco=False))["uniones"][0]
    assert info["hijos"] == 2 and info["archivados_fuera_del_reloj"] == int(archiva), info
    hijo = await c.fetchval("SELECT status FROM data_gap WHERE start_ts=$1 AND end_ts=$2", ini, ini + CINCO)
    assert hijo == ("unrecoverable" if archiva else ABIERTO)


# ---------------------------------------------------------------------------------------------------- el cliente (punto 2)
F1, F2 = {"t": 1}, {"t": 2}


@pytest.mark.parametrize(("cuerpo", "queda", "descartadas"), [
    ([], {}, 0),
    (nombra([F1, F2]) + nombra([], ETH), {BTC: [F1, F2], ETH: []}, 0),
    ([{"symbol": BTC, "history": [F1], "otra": 1}], {BTC: [F1]}, 0),
    ([{"symbol": BTC}], {}, 1),
    ([{"history": [F1]}], {}, 1),
    (nombra(None) + nombra({}, ETH) + nombra("x", SOL) + nombra([F1], 7), {}, 4),
    (nombra([F1]) + [{"error": "x"}], {BTC: [F1]}, 1),
    (nombra([F1, None, 3]) + ["basura"], {BTC: [F1]}, 3),
    (nombra([F1, F2]) + nombra([]), {BTC: []}, 2),
    (nombra([]) + nombra([F1]), {BTC: [F1]}, 0),
])
async def test_lo_que_el_cliente_salta_lo_cuenta(cuerpo, queda, descartadas):
    async with cliente(lambda *_: cuerpo)() as cli:
        h = await cli.history("ohlcv-history", (BTC, ETH), interval="1min", start_ts=0, end_ts=10)
    assert (dict(h), h.descartadas) == (queda, descartadas)


# ----------------------------------------------------------------------------------- SIN_EVENTOS_SQL y su estado (punto 5)
@pytest.mark.parametrize(("estado", "cambia"), [("unresolved", 1), ("recovered", 0), ("unrecoverable", 0)])
async def test_solo_cierra_sin_eventos_lo_que_sigue_sin_resolver(esquema, estado, cambia):  # noqa: F811
    """Entre leer el hueco y cerrarlo otro pudo recuperarlo o archivarlo con su prueba: esa fila no se pisa."""
    _, c = esquema
    n = await record_event_stream_loss(c, feed="liquidations", exchange="binance", market="perpetual", symbol=BTC, start=VIEJO,
                                       end=VIEJO + CINCO, evidence_type="collector_outage", detection_reason="r",
                                       detection_source="prueba")
    if estado == "recovered":
        await DG.marca_recuperado(c, n, "otro", json.dumps(dict(method="otro")))
    elif estado == "unrecoverable":
        await DG.archiva_sin_eventos(c, n, json.dumps(dict(prueba="la primera")))
    antes = await c.fetchrow("SELECT * FROM data_gap WHERE id=$1", n)
    assert antes["status"] == estado
    assert await DG.archiva_sin_eventos(c, n, json.dumps(dict(prueba="la segunda"))) == f"UPDATE {cambia}"
    assert (await c.fetchrow("SELECT * FROM data_gap WHERE id=$1", n) == antes) is (not cambia)

"""OF-1 REPONE contra PostgreSQL (L53): lo que se repone queda para siempre, asi que tiene que ser exacto.

Base propia del modulo con sql/schema.sql y una particion por defecto de orderflow_celda (las fechas de la prueba no
caducan). La fuente es un doble que sirve los ficheros diarios de Bybit linea a linea; nunca sale a la red.

Z5-12: las grandes se casan UNA A UNA; celdas y grandes cuadran al centimo tambien con operaciones repetidas.
Z5-13: dos corridas a la vez (dos conexiones de verdad), o una repetida tras una caida en cualquier sentencia, dejan la
base igual que una sola; una fila del hueco se cierra cuando todos sus minutos tienen 60 s, los cubriera quien fuera.
R1: eso vale para las filas que perdieron cobertura (disconnect, collector_outage). Una queue_full perdio cinta, que esta
herramienta no repone, y una de un tipo desconocido no se sabe que perdio: ni se anotan ni se cierran nunca.
Z5-30: un fichero diario que no vale (vacio, otra cosa, cortado, de otro dia...) no certifica nada de su dia, el hueco
sigue abierto con el motivo y los demas dias se reponen; uno valido si certifica el cero de un minuto sin nada."""
from __future__ import annotations

import ast
import asyncio
import contextlib
import gzip
import io
import json
import os
import random
import re
import sys
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
sys.path.insert(0, str(RAIZ))
import orderflow_repone as R  # noqa: E402
from conftest import _borra, _con_base  # noqa: E402
from hue1_enteras import enteras  # noqa: E402
from test_orderflow_repone import es_vela, filas_de_bybit, velas_de  # noqa: E402

DIA = datetime(2026, 10, 10, tzinfo=UTC)
M = DIA.replace(hour=9)
MIN = timedelta(minutes=1)
CAB = {"bybit_spot": "id,timestamp,price,volume,side,rpi",
       "bybit_linear": "timestamp,symbol,side,size,price,tickDirection,trdMatchID,grossValue,homeNotional,"
                       "foreignNotional,RPI"}
UMBRAL = D(1000000)  # config/orderflow.json, BTC
TABLAS = ("orderflow_celda, orderflow_grande, orderflow_cobertura, orderflow_hora_hecha, orderflow_minuto_hecha,"
          " data_gap")


@pytest.fixture(scope="module")
def dsn():
    origen = os.environ.get("TEST_DATABASE_URL")
    if not origen:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"repone_{uuid.uuid4().hex[:10]}"

    async def crea():
        adm = await asyncpg.connect(origen)
        try:
            await adm.execute(f"CREATE DATABASE {nombre} TEMPLATE template0")
        finally:
            await adm.close()
        c = await asyncpg.connect(_con_base(origen, nombre))
        try:
            await c.execute((RAIZ / "sql" / "schema.sql").read_text(encoding="utf-8"))
            await c.execute("CREATE TABLE orderflow_celda_resto PARTITION OF orderflow_celda DEFAULT")
        finally:
            await c.close()

    asyncio.run(crea())
    try:
        yield _con_base(origen, nombre)
    finally:
        asyncio.run(_borra(origen, nombre))


@pytest.fixture
async def bd(dsn):
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        await c.execute(f"TRUNCATE {TABLAS} RESTART IDENTITY")
        yield c
    finally:
        await c.close()


# --------------------------------------------------------------------------------------------- la fuente y el vivo
def ms(t: datetime, mas: int = 0) -> int:
    return int(t.timestamp() * 1000) + mas


def fila(venue: str, i: int | str, t: int, precio, base, compra: bool = True) -> str:
    """La linea del fichero diario de Bybit de una operacion."""
    if venue == "bybit_spot":
        return f"{i},{t},{precio},{base},{'buy' if compra else 'sell'},0"
    lado = "Buy" if compra else "Sell"
    return f"{t // 1000}.{t % 1000:03d},BTCUSDT,{lado},{base},{precio},ZeroPlusTick,{i},1,{base},1,0"


class Ficheros:
    """Los ficheros de cada dia: {'AAAA-MM-DD': [lineas]} o los bytes del .csv.gz, que se leen como en Red.lineas; el dia
    que falta no esta publicado (404)."""

    def __init__(self, dias: dict[str, list[str] | bytes]):
        self.dias, self.pedidos = dias, []

    def json(self, url, params, pausa=0.0):
        """Las velas de lo que hay en los ficheros, cada uno con lo de su dia."""
        assert es_vela(url), url
        venue, ops = f"bybit_{params['category']}", []
        for d, x in self.dias.items():
            with contextlib.suppress(OSError, EOFError, UnicodeError):
                filas = gzip.decompress(x).decode("ascii").splitlines() if isinstance(x, bytes) else x
                ops += [(t, y["v"]) for t, y in filas_de_bybit(venue, f"/{params['symbol']}/", filas or [""])
                        if f"{datetime.fromtimestamp(t / 1000, UTC):%Y-%m-%d}" == d]
        return velas_de(url, params, ops)

    def lineas(self, url: str):
        d = url.removesuffix(".csv.gz")[-10:]
        self.pedidos.append(d)
        if isinstance(self.dias.get(d), bytes):
            return io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(self.dias[d])), encoding="ascii")
        return iter([x + "\n" for x in self.dias[d]]) if d in self.dias else None


def la_de_antes(venue: str, t: datetime) -> str:
    """La operacion de un minuto de contraste (`entero`), en el fichero."""
    return fila(venue, f"testigo{t:%d%H%M}", ms(t, 30_000), 100000, 1)


def un_dia(venue: str, *filas: str, dia: datetime = DIA, antes: datetime | None = M - MIN) -> Ficheros:
    """Un fichero entero: la operacion del minuto de contraste (`antes`), `filas` y la ultima operacion del dia. Uno que acaba
    antes no certifica el minuto en que acaba (LR2; tests/test_l53r_ficheros.py)."""
    return Ficheros({dia.date().isoformat(): [CAB[venue], *([la_de_antes(venue, antes)] if antes else []), *filas,
                                              fila(venue, "ultima", ms(dia, 86_399_999), 100000, 1)]})


async def cubre(bd, venue: str, t: datetime, segundos: int, ops: int = 0) -> None:
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo)"
                     " VALUES ($1,$2,'BTC',$3,$4,true)", t, venue, segundos, ops)


async def entero(bd, venue: str, t: datetime) -> None:
    """Un minuto de contraste: oido entero y con una operacion, la de `la_de_antes`. Dos vacios iguales no prueban nada (LR2-S)."""
    await cubre(bd, venue, t, 60, 1)
    await bd.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',100000,1,0,100000,0,1,0)", t, venue)


async def oye(bd, venue: str, t: datetime, ops: list[tuple], segundos: int = 30) -> None:
    """Lo que el servicio oyo en vivo de un minuto: ops = [(id, ms, precio, base, compra)], con sus celdas y grandes."""
    await cubre(bd, venue, t, segundos, len(ops))
    celdas: dict[D, list] = {}
    for i, x, precio, base, compra in ops:
        p, b = D(str(precio)), D(str(base))
        c = celdas.setdefault(p // 1, [D(0), D(0), D(0), D(0), 0, 0])
        k = 0 if compra else 1
        c[k] += b
        c[k + 2] += p * b
        c[k + 4] += 1
        if p * b >= UMBRAL:
            await bd.execute("INSERT INTO orderflow_grande VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8)",
                             datetime.fromtimestamp(x / 1000, UTC), venue, p, b, p * b, compra, str(i), UMBRAL)
    for n, c in celdas.items():
        await bd.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9)", t, venue, n, *c)


async def corre(bd, red, venue: str, desde: datetime, hasta: datetime, *, n: int = 1, escribe: bool = True):
    lineas: list[str] = []
    inf = await R.repone(bd, red, [venue], desde, hasta, contraste_n=n, escribe=escribe,
                         ahora=hasta + timedelta(days=2), log=lineas.append)
    return inf, "\n".join(lineas)


async def grandes(bd, t: datetime) -> list[tuple]:
    return [tuple(f) for f in await bd.fetch(
        "SELECT ts, precio, base, compra FROM orderflow_grande WHERE ts >= $1 AND ts < $2 ORDER BY 1, 2, 3, 4",
        t, t + MIN)]


async def suma(bd, t: datetime) -> tuple[D, D]:
    """(usd de las celdas del minuto, usd de sus grandes)."""
    return (await bd.fetchval("SELECT coalesce(sum(compra_usd + venta_usd), 0) FROM orderflow_celda WHERE ts = $1", t),
            await bd.fetchval("SELECT coalesce(sum(usd), 0) FROM orderflow_grande WHERE ts >= $1 AND ts < $2", t,
                              t + MIN))


# ------------------------------------------------------------------------------------ Z5-12 · las grandes, una a una
@pytest.mark.parametrize(("en_vivo", "en_fichero"), [(0, 1), (0, 2), (1, 2), (2, 2), (1, 3), (2, 3), (3, 3)])
async def test_grandes_iguales_cada_guardada_tapa_una_sola(bd, en_vivo, en_fichero):
    """N operaciones iguales (mismo ms, precio, base y lado) son N: la que ya estaba no oculta a las demas."""
    v, t = "bybit_spot", ms(M)
    await entero(bd, v, M - MIN)
    await oye(bd, v, M, [(f"vivo{i}", t, 100000, 11, True) for i in range(en_vivo)])
    inf, _ = await corre(bd, un_dia(v, *(fila(v, i, t, 100000, 11) for i in range(1, en_fichero + 1))), v, M, M + MIN)
    assert inf["contraste"][v]["cuadra"] and len(inf["minutos"]) == 1
    assert await suma(bd, M) == (1100000 * en_fichero, 1100000 * en_fichero)
    assert inf["minutos"][0]["grandes"] == en_fichero - en_vivo


async def test_grandes_primero_por_id_y_luego_por_contenido(bd):
    """Guardadas: la 3 del fichero (por su id) y una del vivo (id de otra numeracion). De cuatro iguales, la 3 se casa
    consigo misma, la del vivo tapa UNA de las otras tres y entran dos."""
    v, t = "bybit_spot", ms(M)
    await entero(bd, v, M - MIN)
    await oye(bd, v, M, [("fichero:2026-10-10:3", t, 100000, 11, True), ("2210000001", t, 100000, 11, True)])
    inf, _ = await corre(bd, un_dia(v, *(fila(v, i, t, 100000, 11) for i in (1, 2, 3, 4))), v, M, M + MIN)
    assert inf["minutos"][0]["grandes"] == 2 and await suma(bd, M) == (4400000, 4400000)
    ids = {f["id"] for f in await bd.fetch("SELECT id FROM orderflow_grande")}
    assert ids == {"fichero:2026-10-10:3", "2210000001", "fichero:2026-10-10:2", "fichero:2026-10-10:4"}


@pytest.mark.parametrize(("precio", "base", "esta"), [("100000", "9.99999999", False), ("100000", "10", True),
                                                      ("100000", "10.00000001", True)])
async def test_grandes_el_umbral_exacto(bd, precio, base, esta):
    v = "bybit_spot"
    await entero(bd, v, M - MIN)
    await cubre(bd, v, M, 0)
    await corre(bd, un_dia(v, fila(v, 1, ms(M), precio, base)), v, M, M + MIN)
    assert await suma(bd, M) == (D(precio) * D(base), D(precio) * D(base) if esta else 0)


@pytest.mark.parametrize("cambio", ["un ms despues", "un centimo mas", "un satoshi mas", "el otro lado", "una de mas"])
@pytest.mark.parametrize("v", ["bybit_spot", "bybit_linear"])
async def test_grandes_una_del_vivo_que_la_fuente_no_trae_no_deja_escribir(bd, v, cambio):
    """Escribirlo dejaria las grandes por encima de las celdas: el minuto se queda como estaba y se dice. La venta del
    vivo esta en su nivel de celdas, asi que solo las grandes lo ven."""
    t = ms(M)
    suya = {"un ms despues": (t + 1, "100000", "11", True), "un centimo mas": (t, "100000.01", "11", True),
            "un satoshi mas": (t, "100000", "11.00000001", True), "el otro lado": (t, "100000", "11", False),
            "una de mas": (t, "100000", "11", True)}[cambio]
    await entero(bd, v, M - MIN)
    oidas = [("vivo", *suya)] + ([("vivo2", *suya)] if cambio == "una de mas" else [])
    await oye(bd, v, M, oidas)
    await bd.execute("DELETE FROM orderflow_celda WHERE ts = $1", M)   # que no lo pare antes el suelo de las celdas
    antes = await grandes(bd, M)
    inf, log = await corre(bd, un_dia(v, fila(v, 1, t, 100000, 11)), v, M, M + MIN)
    assert inf["minutos"] == [] and len(inf["menos"]) == 1 and R.codigo(inf) == 1
    assert "la fuente no la trae" in log and "NO se escribe" in log
    assert await grandes(bd, M) == antes
    assert await bd.fetchval("SELECT segundos FROM orderflow_cobertura WHERE ts = $1", M) == 30


def test_grandes_el_mismo_id_con_otro_contenido_no_cuadra():
    t = M + timedelta(seconds=5)
    de_fuente = [(t, "bybit_linear", "BTC", D(100000), D(12), D(1200000), True, "a", UMBRAL)]
    guardada = {"ts": t, "precio": D(100000), "base": D(11), "usd": D(1100000), "compra": True, "id": "a"}
    assert R._casa_grandes(de_fuente, [guardada], UMBRAL) == ([], "grande a: vivo 100000 x 11 fuente 100000 x 12")
    assert R._casa_grandes(de_fuente, [{**guardada, "base": D("12.0")}], UMBRAL) == ([], None)


def test_grandes_una_guardada_con_un_umbral_menor_no_estorba():
    """La fuente solo se mira desde el umbral de hoy: una de 0,5 M guardada cuando el umbral era menor no es un fallo."""
    t = M + timedelta(seconds=5)
    vieja = {"ts": t, "precio": D(100000), "base": D(5), "usd": D(500000), "compra": True, "id": "x"}
    assert R._casa_grandes([], [vieja], UMBRAL) == ([], None)
    assert R._casa_grandes([], [{**vieja, "base": D(10), "usd": D(1000000)}], UMBRAL)[1]


@pytest.mark.parametrize("v", ["bybit_spot", "bybit_linear"])
async def test_grandes_500_dias_al_azar_con_repetidas(bd, v):
    """500 dias al azar con pocos contenidos posibles (muchas iguales) y un vivo que oyo una parte cualquiera, en
    cualquier orden. bybit_spot: el fichero y el vivo no comparten id; bybit_linear: si. Celdas y grandes, al centimo."""
    azar = random.Random(53)
    repetidas = 0
    for d in range(500):
        dia = DIA - timedelta(days=d)
        m = dia.replace(hour=azar.randrange(1, 23), minute=azar.randrange(60))
        ops = [(ms(m, azar.choice((0, 1, 59_999))), azar.choice(("100000", "100000.5", "100001")),
                azar.choice(("0.5", "10", "11", "11.5")), azar.random() < 0.5) for _ in range(azar.randrange(0, 15))]
        ops.sort(key=lambda o: o[0])
        lineas = [fila(v, f"{d}x{i}" if v == "bybit_linear" else i, *o) for i, o in enumerate(ops)]
        oidas = azar.sample(range(len(ops)), azar.randrange(0, len(ops) + 1))
        await entero(bd, v, m - MIN)
        await oye(bd, v, m, [(f"{d}x{i}" if v == "bybit_linear" else f"vivo{d}x{i}", *ops[i]) for i in oidas])
        lineas.append(fila(v, "ultima", ms(dia, 86_399_999), 100000, 1))   # el minuto puede no traer nada; el dia, si
        inf, log = await corre(bd, un_dia(v, *lineas, dia=dia, antes=m - MIN), v, m, m + MIN)
        assert len(inf["minutos"]) == 1, log
        usd = [(o, D(o[1]) * D(o[2])) for o in ops]
        suyas = Counter((datetime.fromtimestamp(o[0] / 1000, UTC), D(o[1]), D(o[2]), o[3]) for o, u in usd if u >= UMBRAL)
        repetidas += sum(n > 1 for n in suyas.values())
        assert Counter(await grandes(bd, m)) == suyas, (d, ops, oidas)
        assert await suma(bd, m) == (sum(u for _, u in usd), sum(u for _, u in usd if u >= UMBRAL)), (d, ops, oidas)
    assert repetidas > 50


# ------------------------------------------------------------------------- Z5-13 · dos a la vez, caidas y reintentos
V = "bybit_spot"


async def hueco(bd, venue: str, desde: datetime, hasta: datetime, repone: dict | None = None,
                tipo: str = "disconnect") -> int:
    return await bd.fetchval("""
        INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
                             detection_reason,detection_source,status,resolved_at,recovery_metadata)
        VALUES ('orderflow','event_stream',$1,'spot','BTC','event',$2,$3,$5,'corte','app.orderflow',
                'unrecoverable',now(),$4::jsonb) RETURNING id""", venue, desde, hasta,
                             json.dumps({"repone": repone} if repone else {}), tipo)


async def parada(bd, minutos: int = 4) -> Ficheros:
    """Un hueco de `minutos` desde M y, dentro, una desconexion de un minuto (el M+1 esta en DOS filas); fuera, un minuto
    parcial suelto (M+minutos) con una grande ya oida. Dos operaciones por minuto, una grande."""
    await entero(bd, V, M - MIN)
    await hueco(bd, V, M, M + minutos * MIN)
    await hueco(bd, V, M + MIN + timedelta(seconds=20), M + MIN + timedelta(seconds=50))
    fin = M + minutos * MIN
    await oye(bd, V, fin, [("vivo", ms(fin, 7), 100001, 12, False)], segundos=20)
    return un_dia(V, *(f for i in range(minutos + 1) for f in (
        fila(V, 2 * i + 1, ms(M + i * MIN, 7), 100001, 12, False), fila(V, 2 * i + 2, ms(M + i * MIN, 900), 100000, 1))))


async def foto(bd) -> dict[str, list]:
    """Todo lo que deja la corrida, sin los relojes de cuando se escribio."""
    q = {"celdas": "SELECT * FROM orderflow_celda ORDER BY ts, venue, nivel",
         "grandes": "SELECT * FROM orderflow_grande ORDER BY ts, id",
         "cobertura": "SELECT ts, venue, symbol, segundos, operaciones, definitivo FROM orderflow_cobertura ORDER BY 1",
         "huecos": "SELECT start_ts, end_ts, status, recovered_by, resolution_reason, recovery_attempts,"
                   " recovery_metadata::text FROM data_gap ORDER BY 1, 2"}
    return {n: [tuple(f) for f in await bd.fetch(x)] for n, x in q.items()}


async def limpia(bd) -> None:
    await bd.execute(f"TRUNCATE {TABLAS} RESTART IDENTITY")


async def de_una(bd, minutos: int = 4) -> dict[str, list]:
    """Como queda la base con UNA corrida sin tropiezos."""
    red = await parada(bd, minutos)
    await corre(bd, red, V, M, M + (minutos + 1) * MIN)
    f = await foto(bd)
    assert [h[2] for h in f["huecos"]] == ["recovered"] * 3 and {c[3] for c in f["cobertura"]} == {60}
    assert json.loads(f["huecos"][0][6])["repone"] == {
        "fuente": R.DOC[V], "minutos": minutos, "repuestos": minutos, "operaciones": 2 * minutos,
        "ultimo": (M + (minutos - 1) * MIN).isoformat()}
    await limpia(bd)
    return f


@pytest.mark.parametrize("reparto", ["mitades", "las dos todo"])
async def test_dos_corridas_a_la_vez_acaban_como_una(bd, dsn, monkeypatch, reparto):
    """Veinte veces, con dos conexiones y una barrera entre lo que cada una leyo y su primera escritura."""
    una_sola = await de_una(bd)
    escribe = R._escribe
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    fin = M + 5 * MIN
    tramos = [(M, M + 2 * MIN), (M + 2 * MIN, fin)] if reparto == "mitades" else [(M, fin), (M, fin)]
    try:
        for vuelta in range(20):
            red = await parada(bd)
            barrera = asyncio.Barrier(2)

            async def a_la_vez(*args, _barrera=barrera):
                await _barrera.wait()
                return await escribe(*args)

            monkeypatch.setattr(R, "_escribe", a_la_vez)
            infs = await asyncio.wait_for(asyncio.gather(*(corre(c, red, V, *t) for c, t in zip(
                (bd, otra), tramos, strict=True))), 20)
            assert sum(len(i["minutos"]) for i, _ in infs) == 5, vuelta   # cada minuto lo escribe UNA
            assert await foto(bd) == una_sola, vuelta
            monkeypatch.setattr(R, "_escribe", escribe)
            inf, _ = await corre(bd, red, V, M, fin)                       # y repetirla no cambia nada
            assert inf["elegidos"] == {} and inf["minutos"] == [] and await foto(bd) == una_sola, vuelta
            await limpia(bd)
    finally:
        await otra.close()


async def test_lo_que_otra_corrida_cubrio_entre_tanto_no_se_toca(bd, dsn, monkeypatch):
    """Tarde: esta corrida eligio los cinco minutos y, antes de su primer cerrojo, otra los repuso enteros."""
    una_sola = await de_una(bd)
    red = await parada(bd)
    escribe = R._escribe
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})

    async def tarde(*args):
        monkeypatch.setattr(R, "_escribe", escribe)
        await corre(otra, red, V, M, M + 5 * MIN)
        return await escribe(*args)

    monkeypatch.setattr(R, "_escribe", tarde)
    try:
        inf, log = await corre(bd, red, V, M, M + 5 * MIN)
    finally:
        await otra.close()
    assert inf["elegidos"] == {"bybit_spot/BTC": 5} and inf["minutos"] == [] and "5 minutos los cubrio otra" in log
    assert R.codigo(inf) == 0 and await foto(bd) == una_sola


class Cae:
    """La conexion que se cae en la sentencia `n` de las que escriben."""

    def __init__(self, bd, n: int):
        self.bd, self.quedan = bd, n

    def transaction(self):
        return self.bd.transaction()

    async def fetch(self, *a):
        return await self.bd.fetch(*a)

    async def execute(self, *a):
        self.quedan -= 1
        if self.quedan < 0:
            raise ConnectionError("caida")
        return await self.bd.execute(*a)


async def test_una_caida_en_cualquier_sentencia_y_el_reintento_acaban_como_una(bd):
    una_sola = await de_una(bd)
    n = 0
    while True:
        red = await parada(bd)
        try:
            await corre(Cae(bd, n), red, V, M, M + 5 * MIN)
        except ConnectionError:
            await corre(bd, red, V, M, M + 5 * MIN)
            assert await foto(bd) == una_sola, n
            await limpia(bd)
            n += 1
            continue
        break
    assert n > 30 and await foto(bd) == una_sola


async def test_la_segunda_mitad_antes_que_la_primera_acaba_como_una(bd):
    una_sola = await de_una(bd)
    red = await parada(bd)
    await cubre(bd, V, M + 5 * MIN, 60)   # el contraste de la segunda mitad mira M-1, el unico entero
    await corre(bd, red, V, M + 2 * MIN, M + 5 * MIN)
    abierto, (entero_, *_) = (await foto(bd))["huecos"][0], await enteras(bd)                 # HUE-1: abiertos, solo los dos que faltan
    assert abierto[:3] == (M, M + 2 * MIN, "unrecoverable") and (entero_["status"], entero_["repone"]["repuestos"]) == ("unrecoverable", 2)
    await corre(bd, red, V, M, M + 2 * MIN)
    await bd.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", M + 5 * MIN)
    assert await foto(bd) == una_sola


async def test_un_hueco_que_ya_estaba_entero_y_abierto_se_cierra(bd):
    """Lo que dejaron dos corridas a la vez con la version anterior: los dos minutos a 60 s, repuestos=1 y abierto. Sin
    --escribe se dice y no se toca; con --escribe se cierra, y el contador sale de la cobertura."""
    await hueco(bd, V, M, M + 2 * MIN, {"repuestos": 1, "operaciones": 3, "minutos": 2})
    await cubre(bd, V, M, 60, 3)
    await cubre(bd, V, M + MIN, 60, 4)
    antes = await foto(bd)
    inf, log = await corre(bd, Ficheros({}), V, M, M + MIN, escribe=False)
    assert inf["cerrados"] == [1] and "se cerraria" in log and await foto(bd) == antes
    inf, log = await corre(bd, Ficheros({}), V, M, M + MIN)
    (h,) = (await foto(bd))["huecos"]
    k = json.loads(h[6])["repone"]
    assert inf["cerrados"] == [1] and h[2:4] == ("recovered", R.FUENTE) and (k["repuestos"], k["operaciones"]) == (2, 7)
    inf, _ = await corre(bd, Ficheros({}), V, M, M + MIN)
    assert inf["cerrados"] == [] and (await foto(bd))["huecos"] == [h]


@pytest.mark.parametrize(("cubiertos", "cierra"), [((0, 1, 2), True), ((0, 1), False), ((1, 2), False), ((0, 2), False),
                                                   ((-1, 0, 1, 2, 3), True), ((-1, 0, 1, 3), False)])
async def test_un_hueco_se_cierra_solo_con_todos_sus_minutos(bd, cubiertos, cierra):
    """El borde exacto: uno de menos (a cada lado o en medio) lo deja abierto; los de fuera no cuentan."""
    await hueco(bd, V, M + timedelta(seconds=59), M + 2 * MIN + timedelta(seconds=1))   # toca M, M+1 y M+2
    for i in cubiertos:
        await cubre(bd, V, M + i * MIN, 60, 1)
    inf, _ = await corre(bd, Ficheros({}), V, M, M + 3 * MIN, n=0, escribe=False)
    assert inf["cerrados"] == ([1] if cierra else [])
    await bd.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE ts = $1", M + MIN)
    inf, _ = await corre(bd, Ficheros({}), V, M, M + 3 * MIN, n=0, escribe=False)
    assert inf["cerrados"] == []


# ------------------------------------------------------------------- R1 · solo se cierra lo que se perdio de cobertura
CIERRAN = ("disconnect", "collector_outage")
NO_CIERRAN = {"queue_full": "cinta sin reponer", "sequence_discontinuity": "no se sabe que perdio",
              "source_failure": "no se sabe que perdio"}


async def entera(bd, gid: int) -> str:
    """La fila de data_gap tal cual, relojes incluidos."""
    return await bd.fetchval("SELECT g::text FROM data_gap g WHERE id = $1", gid)


def test_los_tipos_que_escribe_el_servicio_son_los_conocidos():
    """Uno nuevo en app/orderflow.py hay que decidir aqui que lo repara; mientras, no se cierra."""
    esquema = (RAIZ / "sql" / "schema.sql").read_text(encoding="utf-8").split("CREATE TABLE IF NOT EXISTS data_gap (")[1]
    todos = set(re.findall(r"'(\w+)'", re.search(r"evidence_type IN \((.*?)\)", esquema, re.S)[1]))
    escritos = {n.value for n in ast.walk(ast.parse((RAIZ / "app" / "orderflow.py").read_text(encoding="utf-8")))
                if isinstance(n, ast.Constant) and n.value in todos}
    assert todos == {*CIERRAN, *NO_CIERRAN, "missing_interval"}      # este ultimo, solo de las series con cadencia
    assert escritos == {*CIERRAN, "queue_full"} == {*R.COBERTURA, *R.ABIERTO}


@pytest.mark.parametrize("escribe", [False, True])
@pytest.mark.parametrize("tipo", [*CIERRAN, *NO_CIERRAN])
async def test_un_hueco_de_cada_tipo_sobre_minutos_enteros(bd, tipo, escribe):
    gid = await hueco(bd, V, M, M + 2 * MIN, tipo=tipo)
    await cubre(bd, V, M, 60, 3)
    await cubre(bd, V, M + MIN, 60, 4)
    antes = await foto(bd), await entera(bd, gid)
    inf, log = await corre(bd, Ficheros({}), V, M, M + 2 * MIN, escribe=escribe)
    assert R.codigo(inf) == 0 and inf["elegidos"] == {}
    if tipo in CIERRAN:
        assert inf["cerrados"] == [gid] and inf["abiertos"] == {} and ("se cierra" if escribe else "se cerraria") in log
        assert (await foto(bd))["huecos"][0][2] == ("recovered" if escribe else "unrecoverable")
    else:
        assert inf["cerrados"] == [] and inf["abiertos"] == {f"{V}/BTC {tipo}: {NO_CIERRAN[tipo]}": 1}
        assert f"1 huecos {tipo} siguen abiertos, {NO_CIERRAN[tipo]}" in log and "se cierra" not in log
    if tipo in NO_CIERRAN or not escribe:
        assert (await foto(bd), await entera(bd, gid)) == antes


@pytest.mark.parametrize("tipo", NO_CIERRAN)
@pytest.mark.parametrize("cobertura", CIERRAN)
async def test_un_minuto_en_dos_huecos_de_tipos_distintos(bd, cobertura, tipo):
    """El de cobertura se repone y se cierra; el otro, mas ancho, igual o mas corto, queda identico byte a byte."""
    await entero(bd, V, M - MIN)
    otros = [await hueco(bd, V, M + a * MIN, M + b * MIN, tipo=tipo) for a, b in ((-1, 3), (0, 2), (1, 2))]
    suyo = await hueco(bd, V, M, M + 2 * MIN, tipo=cobertura)
    antes = [await entera(bd, g) for g in otros]
    red = un_dia(V, fila(V, 1, ms(M, 5), 100000, 11), fila(V, 2, ms(M + MIN, 5), 100000, 1))
    inf, log = await corre(bd, red, V, M, M + 2 * MIN)
    assert len(inf["minutos"]) == 2 and f"3 huecos {tipo} siguen abiertos, {NO_CIERRAN[tipo]}" in log
    assert [await entera(bd, g) for g in otros] == antes
    assert await bd.fetchval("SELECT status FROM data_gap WHERE id = $1", suyo) == "recovered"
    assert await bd.fetchval("SELECT count(*) FROM data_gap") == 4   # la marca de origen esta en la suya, no en otra mas


@pytest.mark.parametrize("tipo", NO_CIERRAN)
async def test_un_minuto_solo_en_un_hueco_de_otro_tipo(bd, tipo):
    """El minuto que se tiro entero (MINUTOS_TOPE: 0 s y queue_full): sus celdas y sus 60 s se reponen y la marca de origen
    va en una fila propia; la suya no se toca, porque su cinta sigue perdida. Repetirla no anade nada."""
    await entero(bd, V, M - MIN)
    await cubre(bd, V, M, 0)
    gid = await hueco(bd, V, M, M + MIN, tipo=tipo)
    antes = await entera(bd, gid)
    red = un_dia(V, fila(V, 1, ms(M, 5), 100000, 11))
    inf, _ = await corre(bd, red, V, M, M + MIN)
    assert len(inf["minutos"]) == 1 and await suma(bd, M) == (1100000, 1100000) and await entera(bd, gid) == antes
    marca = await bd.fetchrow("SELECT * FROM data_gap WHERE id <> $1", gid)
    assert (marca["start_ts"], marca["status"], marca["detection_source"]) == (M, "recovered", R.FUENTE)
    assert json.loads(marca["recovery_metadata"])["repone"]["operaciones"] == 1
    despues = await foto(bd)
    inf, _ = await corre(bd, red, V, M, M + MIN)
    assert inf["minutos"] == [] and await foto(bd) == despues and await entera(bd, gid) == antes


@pytest.mark.parametrize("tipo", NO_CIERRAN)
async def test_un_fichero_que_no_vale_tampoco_toca_un_hueco_de_otro_tipo(bd, tipo):
    await entero(bd, V, DIA - MIN)
    gid = await hueco(bd, V, DIA, DIA + MIN, tipo=tipo)
    suyo = await hueco(bd, V, DIA, DIA + 2 * MIN)
    antes = await entera(bd, gid)
    red = Ficheros({"2026-10-09": [CAB[V], la_de_antes(V, DIA - MIN)], "2026-10-10": ["no esta"]})
    inf, _ = await corre(bd, red, V, DIA, DIA + 2 * MIN)
    assert len(inf["invalidos"]) == 1 and R.codigo(inf) == 1 and await entera(bd, gid) == antes
    meta = json.loads(await bd.fetchval("SELECT recovery_metadata FROM data_gap WHERE id = $1", suyo))
    assert list(meta["repone"]["rechazos"]) == ["2026-10-10"]


@pytest.mark.parametrize("tope", ["CINTA_TOPE", "GRANDES_TOPE"])
async def test_la_cinta_que_no_cupo_declarada_por_el_servicio_sigue_abierta(bd, monkeypatch, tope):
    """Con lo que escribe el servicio de verdad: memoria llena, el minuto a 60 s con las celdas enteras y un queue_full."""
    monkeypatch.setattr(R.OF, tope, 1)
    t = int(M.timestamp())
    pasos = {f["symbol"]: D(f["paso"]) for f in await bd.fetch(R.PASOS_SQL)}
    alm = R.OF.Almacen(pasos, {a: UMBRAL for a in R.OF.ACTIVOS}, t - 120)
    alm.coberturas[V].abre(t - 120)
    for seg in range(-60, 61, 10):
        alm.anade(V, [R.OF.Op(a, (t + seg) * 1000, D(100000), D(11), D(1100000), True, f"{a}{seg}")
                      for a in R.OF.ACTIVOS], t + seg)
    await R.OF.escribe_minutos(bd, alm, [t], t + 60 + R.OF.REESCRIBE_S, True, t - 120)
    de_v = await bd.fetch("SELECT id, symbol, evidence_type FROM data_gap WHERE exchange = $1 ORDER BY symbol", V)
    assert [(f["symbol"], f["evidence_type"]) for f in de_v] == [(a, "queue_full") for a in sorted(R.OF.ACTIVOS)]
    assert {f[0] for f in await bd.fetch("SELECT segundos FROM orderflow_cobertura WHERE venue = $1", V)} == {60}
    antes = [await entera(bd, f["id"]) for f in de_v]
    for escribe in (False, True):
        inf, log = await corre(bd, Ficheros({}), V, M, M + MIN, escribe=escribe)
        assert inf["elegidos"] == {} and inf["cerrados"] == [] and log.count("cinta sin reponer") == 3
        assert [await entera(bd, f["id"]) for f in de_v] == antes


# ----------------------------------------------------------------------------- Z5-30 · un fichero que no vale, nada
DIAS = [DIA + timedelta(days=i) for i in range(-1, 3)]   # el del contraste (D-1) y los tres del rango


def bueno(v: str, dia: datetime) -> list[str]:
    """Un fichero entero: la primera y la ultima operacion en los dos bordes exactos del dia, la de los minutos de contraste
    (08:59 y 23:58) y nada en 00:01, 09:01 ni en casi todo lo demas (ahi el cero es verdad)."""
    return [CAB[v], fila(v, f"{dia.day}a", ms(dia), 100000, 1), la_de_antes(v, dia.replace(hour=8, minute=59)),
            fila(v, f"{dia.day}b", ms(dia, 9 * 3_600_000 + 5), 100001, 12), la_de_antes(v, dia.replace(hour=23, minute=58)),
            fila(v, f"{dia.day}c", ms(dia, 86_399_999), 100000, 2, False)]


# los minutos enteros que contrastan los huecos de `tres_dias` que no empiezan con el dia
CONTRASTES = [DIAS[1].replace(hour=23, minute=58), DIAS[2].replace(hour=23, minute=58), DIAS[3].replace(hour=8, minute=59)]


async def repuestos(bd) -> dict[datetime, int]:
    """{minuto: operaciones} de los tres dias, sin los de contraste."""
    return dict(await bd.fetch("SELECT ts, operaciones FROM orderflow_cobertura WHERE ts >= $1 AND ts <> ALL($2::timestamptz[])"
                               " AND segundos = 60", DIAS[1], CONTRASTES))


def malo(v: str, clase: str, dia: datetime) -> list[str] | bytes:
    b = bueno(v, dia)
    gz = gzip.compress(("\n".join(b) + "\n").encode())
    return {
        "vacio": [], "solo la cabecera": b[:1], "sin la cabecera": b[1:],
        "no es un csv": ["archivo no disponible"], "una pagina": ["<html>", "<body>no esta</body>", "</html>"],
        "columnas en otro orden": [",".join(reversed(b[0].split(",")))] + b[1:],
        "cortado en la ultima fila": b[:-1] + [b[-1][:len(b[-1]) // 2]],
        "cortado en medio": b[:2] + [b[2][:20]] + b[3:],
        "un precio que no es un numero": [x.replace("100001", "cien mil") for x in b],
        "un precio NaN": [x.replace("100001", "NaN") for x in b],
        "un lado desconocido": [x.replace("Buy", "Block").replace("buy", "block") for x in b],
        "el fichero del dia anterior": bueno(v, dia - timedelta(days=1)),
        "una del dia siguiente": b + [fila(v, "y", ms(dia, 86_400_000), 100000, 1)],
        "una del dia anterior": b[:1] + [fila(v, "y", ms(dia, -1), 100000, 1)] + b[1:],
        "vuelve atras": b + [fila(v, "z", ms(dia, 1000), 100001, 12)],
        "gz cortado": gz[:-12], "no es un gz": b"404 no esta", "gz con otra cosa": gzip.compress("cañón\n".encode()),
    }[clase]


CLASES = ("vacio", "solo la cabecera", "sin la cabecera", "no es un csv", "una pagina", "columnas en otro orden",
          "cortado en la ultima fila", "cortado en medio", "un precio que no es un numero", "un precio NaN",
          "un lado desconocido", "el fichero del dia anterior", "una del dia siguiente", "una del dia anterior",
          "vuelve atras", "gz cortado", "no es un gz", "gz con otra cosa")


async def tres_dias(bd, v: str) -> list[tuple[datetime, datetime]]:
    """Cuatro huecos de dos minutos: al empezar D, a caballo de D y D+1, a caballo de D+1 y D+2, y a las 09:00 de D+2."""
    d, d1, d2 = DIAS[1:]
    await oye(bd, v, d - MIN, [(f"{DIAS[0].day}c" if v == "bybit_linear" else "vivo", ms(d, -1), 100000, 2, False)], 60)
    for t in CONTRASTES:
        await entero(bd, v, t)
    huecos = [(d, d + 2 * MIN), (d1 - MIN, d1 + MIN), (d2 - MIN, d2 + MIN), (d2.replace(hour=9), d2 + timedelta(hours=9, minutes=2))]
    for a, b in huecos:
        await hueco(bd, v, a, b)
    return huecos


async def como(bd) -> list[tuple]:
    """(inicio, estado, minutos repuestos, rechazos) de cada hueco."""
    # HUE-1: de un hueco a medias, sus filas juntas
    return [(f["start_ts"], f["status"], k.get("repuestos"), k.get("rechazos")) for f in await enteras(bd) for k in [f["repone"] or {}]]


@pytest.mark.parametrize("v", ["bybit_spot", "bybit_linear"])
@pytest.mark.parametrize("cual", [0, 1, 2], ids=["el primero", "el de en medio", "el ultimo"])
@pytest.mark.parametrize("clase", CLASES)
async def test_un_fichero_que_no_vale_no_certifica_nada_de_su_dia(bd, v, cual, clase):
    dia = DIAS[1 + cual]
    huecos = await tres_dias(bd, v)
    dias = {x.date().isoformat(): bueno(v, x) for x in DIAS}
    red = Ficheros({**dias, dia.date().isoformat(): malo(v, clase, dia)})
    inf, log = await corre(bd, red, v, DIAS[1], DIAS[3] + timedelta(days=1))
    assert inf["contraste"][v]["cuadra"], log
    d = dia.date().isoformat()
    # nada de ese dia: ni cobertura, ni celdas, ni grandes; de los otros, todo
    escritos = set(await repuestos(bd))
    todos = {m for a, b in huecos for m in (a, b - MIN)}
    assert escritos == {m for m in todos if m.date() != dia.date()}
    for t in ("orderflow_celda", "orderflow_grande"):
        assert not await bd.fetchval(f"SELECT count(*) FROM {t} WHERE ts >= $1 AND ts < $2 AND ts <> ALL($3::timestamptz[])",
                                     dia, dia + timedelta(days=1), CONTRASTES)
    # los huecos que tocan ese dia, abiertos y con el motivo; los demas, cerrados
    for (a, b), (ini, estado, n, rechazos) in zip(huecos, await como(bd), strict=True):
        suyos = [m for m in (a, b - MIN) if m.date() == dia.date()]
        assert (ini, estado, n) == (a, "unrecoverable" if suyos else "recovered", 2 - len(suyos))
        assert (list(rechazos) == [d] and rechazos[d]) if suyos else rechazos is None
    assert len(inf["invalidos"]) == 1 and d in inf["invalidos"][0] and "no vale" in log and R.codigo(inf) == 1
    # con el fichero bueno, otra corrida lo completa y el motivo desaparece
    inf, _ = await corre(bd, Ficheros(dias), v, DIAS[1], DIAS[3] + timedelta(days=1))
    assert R.codigo(inf) == 0 and await como(bd) == [(a, "recovered", 2, None) for a, _ in huecos]
    assert set(await repuestos(bd)) == todos


@pytest.mark.parametrize("v", ["bybit_spot", "bybit_linear"])
async def test_un_fichero_valido_certifica_el_cero_y_sus_bordes(bd, v):
    huecos = await tres_dias(bd, v)
    red = Ficheros({x.date().isoformat(): bueno(v, x) for x in DIAS})
    inf, _ = await corre(bd, red, v, DIAS[1], DIAS[3] + timedelta(days=1))
    d, d1, d2 = DIAS[1:]
    assert await repuestos(bd) == {
        d: 1, d + MIN: 0, d1 - MIN: 1, d1: 1, d2 - MIN: 1, d2: 1, d2.replace(hour=9): 1, d2.replace(hour=9, minute=1): 0}
    assert await como(bd) == [(a, "recovered", 2, None) for a, _ in huecos]
    assert red.pedidos == [x.date().isoformat() for x in DIAS]   # cada fichero, una sola vez aunque tenga dos huecos


@pytest.mark.parametrize("cual", [0, 1, 2], ids=["el primero", "el de en medio", "el ultimo"])
async def test_un_dia_sin_publicar_deja_los_demas_enteros(bd, cual):
    """L53-P: tambien los de despues; antes la corrida dejaba ahi ese activo."""
    huecos = await tres_dias(bd, V)
    dia = DIAS[1 + cual]
    red = Ficheros({x.date().isoformat(): bueno(V, x) for x in DIAS if x != dia})
    inf, _ = await corre(bd, red, V, DIAS[1], DIAS[3] + timedelta(days=1))
    assert R.codigo(inf) == 2 and inf["invalidos"] == [] and len(inf["pendientes"]) == 1
    todos = {m for a, b in huecos for m in (a, b - MIN)}
    assert set(await repuestos(bd)) == {
        m for m in todos if m.date() != dia.date()}


@pytest.mark.parametrize("escribe", [False, True])
async def test_el_fichero_del_contraste_que_no_vale_no_deja_escribir(bd, escribe):
    huecos = await tres_dias(bd, V)
    red = Ficheros({x.date().isoformat(): bueno(V, x) for x in DIAS[1:]} | {DIAS[0].date().isoformat(): ["nada"]})
    antes = await foto(bd)
    inf, log = await corre(bd, red, V, DIAS[1], DIAS[3] + timedelta(days=1), escribe=escribe)
    assert not inf["contraste"][V]["cuadra"] and inf["minutos"] == [] and R.codigo(inf) == 1 and "no vale" in log
    ahora = await foto(bd)
    assert {t: ahora[t] for t in ("celdas", "grandes", "cobertura")} == {t: antes[t] for t in ("celdas", "grandes", "cobertura")}
    motivo = {"2026-10-09": "cabecera inesperada 'nada'"}
    assert await como(bd) == [(a, "unrecoverable", 0 if escribe else None, motivo if escribe else None) for a, _ in huecos]


async def test_el_fichero_de_otro_simbolo_no_vale(bd):
    await entero(bd, "bybit_linear", M - MIN)
    await hueco(bd, "bybit_linear", M, M + MIN)
    red = un_dia("bybit_linear", fila("bybit_linear", "a", ms(M), 4000, 1).replace("BTCUSDT", "ETHUSDT"))
    inf, _ = await corre(bd, red, "bybit_linear", M, M + MIN)
    assert inf["minutos"] == [] and "no se entiende" in inf["invalidos"][0]


async def test_lo_validado_pasa_por_disco_sin_cambiar(bd, monkeypatch):
    """Con el tope de memoria a 1 byte las filas van al temporal: mismo resultado."""
    una_sola = await de_una(bd)
    monkeypatch.setattr(R, "EN_MEMORIA", 1)
    assert await de_una(bd) == una_sola


@pytest.mark.parametrize("v", ["bybit_spot", "bybit_linear"])
async def test_una_fila_tardia_del_minuto_pedido_cuenta(bd, v):
    """Fuera de orden pero dentro de lo que se pide y sin volver a un minuto cerrado: la del final del fichero tambien es
    del minuto (antes la lectura paraba en la primera posterior al tramo y ese minuto quedaba corto)."""
    await entero(bd, v, M - MIN)
    await hueco(bd, v, M, M + MIN)
    red = un_dia(v, fila(v, "a", ms(M, 5), 100000, 11), fila(v, "b", ms(M, 3_600_000), 100000, 1),
                 fila(v, "c", ms(M, 59_999), 100000, 12), fila(v, "d", ms(M, 60_000), 100000, 13))
    inf, _ = await corre(bd, red, v, M, M + MIN)
    assert [m["operaciones"] for m in inf["minutos"]] == [2] and await suma(bd, M) == (2300000, 2300000)

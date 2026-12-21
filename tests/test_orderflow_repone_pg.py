"""OF-1 REPONE contra PostgreSQL (L53): lo que se repone queda para siempre, asi que tiene que ser exacto.

Base propia del modulo con sql/schema.sql y una particion por defecto de orderflow_celda (las fechas de la prueba no
caducan). La fuente es un doble que sirve los ficheros diarios de Bybit linea a linea; nunca sale a la red.

Z5-12: las grandes se casan UNA A UNA; celdas y grandes cuadran al centimo tambien con operaciones repetidas."""
from __future__ import annotations

import asyncio
import os
import random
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
    """Los ficheros de cada dia: {'AAAA-MM-DD': [lineas]}; el dia que falta no esta publicado (404)."""

    def __init__(self, dias: dict[str, list[str]]):
        self.dias, self.pedidos = dias, []

    def lineas(self, url: str):
        d = url.removesuffix(".csv.gz")[-10:]
        self.pedidos.append(d)
        return iter([x + "\n" for x in self.dias[d]]) if d in self.dias else None


def un_dia(venue: str, *filas: str, dia: datetime = DIA) -> Ficheros:
    return Ficheros({dia.date().isoformat(): [CAB[venue], *filas]})


async def cubre(bd, venue: str, t: datetime, segundos: int, ops: int = 0) -> None:
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo)"
                     " VALUES ($1,$2,'BTC',$3,$4,true)", t, venue, segundos, ops)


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
    await cubre(bd, v, M - MIN, 60)
    await oye(bd, v, M, [(f"vivo{i}", t, 100000, 11, True) for i in range(en_vivo)])
    inf, _ = await corre(bd, un_dia(v, *(fila(v, i, t, 100000, 11) for i in range(1, en_fichero + 1))), v, M, M + MIN)
    assert inf["contraste"][v]["cuadra"] and len(inf["minutos"]) == 1
    assert await suma(bd, M) == (1100000 * en_fichero, 1100000 * en_fichero)
    assert inf["minutos"][0]["grandes"] == en_fichero - en_vivo


async def test_grandes_primero_por_id_y_luego_por_contenido(bd):
    """Guardadas: la 3 del fichero (por su id) y una del vivo (id de otra numeracion). De cuatro iguales, la 3 se casa
    consigo misma, la del vivo tapa UNA de las otras tres y entran dos."""
    v, t = "bybit_spot", ms(M)
    await cubre(bd, v, M - MIN, 60)
    await oye(bd, v, M, [("fichero:2026-10-10:3", t, 100000, 11, True), ("2210000001", t, 100000, 11, True)])
    inf, _ = await corre(bd, un_dia(v, *(fila(v, i, t, 100000, 11) for i in (1, 2, 3, 4))), v, M, M + MIN)
    assert inf["minutos"][0]["grandes"] == 2 and await suma(bd, M) == (4400000, 4400000)
    ids = {f["id"] for f in await bd.fetch("SELECT id FROM orderflow_grande")}
    assert ids == {"fichero:2026-10-10:3", "2210000001", "fichero:2026-10-10:2", "fichero:2026-10-10:4"}


@pytest.mark.parametrize(("precio", "base", "esta"), [("100000", "9.99999999", False), ("100000", "10", True),
                                                      ("100000", "10.00000001", True)])
async def test_grandes_el_umbral_exacto(bd, precio, base, esta):
    v = "bybit_spot"
    await cubre(bd, v, M - MIN, 60)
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
    await cubre(bd, v, M - MIN, 60)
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
        await cubre(bd, v, m - MIN, 60)
        await oye(bd, v, m, [(f"{d}x{i}" if v == "bybit_linear" else f"vivo{d}x{i}", *ops[i]) for i in oidas])
        inf, log = await corre(bd, un_dia(v, *lineas, dia=dia), v, m, m + MIN)
        assert len(inf["minutos"]) == 1, log
        usd = [(o, D(o[1]) * D(o[2])) for o in ops]
        suyas = Counter((datetime.fromtimestamp(o[0] / 1000, UTC), D(o[1]), D(o[2]), o[3]) for o, u in usd if u >= UMBRAL)
        repetidas += sum(n > 1 for n in suyas.values())
        assert Counter(await grandes(bd, m)) == suyas, (d, ops, oidas)
        assert await suma(bd, m) == (sum(u for _, u in usd), sum(u for _, u in usd if u >= UMBRAL)), (d, ops, oidas)
    assert repetidas > 50

"""L36 (Z4-15) · el mapa del libro con estadistica=ultimo: la ultima foto de cada venue en la vela, con el alcance que
tuvo ESA foto. Lo servido se compara con una cuenta aparte, hecha desde la lista de fotos sin pasar por el modulo."""

from __future__ import annotations

import os
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import asyncpg
import pytest

from app.libro import FOTO_SQL, VENUES
from app.libro_lectura import _niveles_mapa, mapa
from app.orderflow_lectura import iso

D = Decimal


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global INICIO
    INICIO = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


NUEVE = list(VENUES)
A, B = NUEVE[:2]
FINO = 10


def pura(compra: int, compras: str, venta: int, ventas: str) -> dict:
    """Una foto como la lee _niveles_mapa: el mejor nivel de cada lado y sus cantidades, al paso 10."""
    return dict(paso=D(FINO), compra_nivel=D(compra), compras=compras, venta_nivel=D(venta), ventas=ventas)


def ultimo(por_venue: dict, paso: int = FINO) -> tuple[dict, dict]:
    cubre, celdas = _niveles_mapa(por_venue, D(paso), "ultimo")
    return cubre, {int(c["nivel"]): (c["compra_usd"], c["venta_usd"], c["n"]) for c in celdas}


# --------------------------------------------------------------------------------------------- foto a foto
PRIMERA = pura(100000, "2,1,1", 100010, "1,1,1")
ULTIMA = pura(99990, "1,1,1", 100000, "3,1,1")


def test_la_prueba_original_la_compra_no_sobrevive_en_la_mejor_venta_de_la_ultima_foto():
    _, solo = ultimo({A: [ULTIMA]})
    _, dos = ultimo({A: [PRIMERA, ULTIMA]})
    assert dos == solo
    assert dos[100000] == (None, "300015", 1)
    assert dos[99990] == ("99995", None, 1)  # un nivel por debajo, la mejor compra de ahora sigue


def test_la_venta_tampoco_sobrevive_en_la_mejor_compra_de_la_ultima_foto():
    _, celdas = ultimo({A: [ULTIMA, PRIMERA]})
    assert celdas[100000] == ("200010", None, 1) and celdas[100010] == (None, "100015", 1)


def test_nivel_dentro_del_alcance_y_ausente_es_cero_conocido():
    # Entre la mejor compra (99970) y la mejor venta (100000) de la ultima foto no hay nada: 99980 y 99990 no salen, y
    # `cubre` los abarca (regla_celdas: dentro de cubre, lo que no sale vale 0 conocido).
    cubre, celdas = ultimo({A: [PRIMERA, pura(99970, "1,0,4", 100000, "1")]})
    assert cubre == {A: {"desde": "99950", "hasta": "100000"}}
    assert set(celdas) == {99950, 99970, 100000}  # 99960 vale 0 en la propia foto: tampoco sale


def test_otro_venue_conserva_su_compra_y_el_cero_no_le_resta():
    cubre, celdas = ultimo({A: [PRIMERA, ULTIMA], B: [PRIMERA]})
    assert celdas[100000] == ("200010", "300015", 2)  # la compra es la de B; la venta, la de A
    assert set(cubre) == {A, B}


@pytest.mark.parametrize("n_venues", [1, 2, 9])
def test_una_foto_con_menos_fondo_que_la_anterior_no_hereda_lo_que_ya_no_alcanza(n_venues):
    honda, corta = pura(100000, "1,1,1,1,1", 100010, "1,1,1,1,1"), pura(100000, "2,2", 100010, "2,2")
    cubre, celdas = ultimo({v: [honda, corta] for v in NUEVE[:n_venues]})
    # borde exacto: el ultimo nivel que alcanza sale; el siguiente a cada lado no se conoce, ni 0 ni lo de antes
    assert set(celdas) == {99990, 100000, 100010, 100020}
    assert all(c == {"desde": "99990", "hasta": "100020"} for c in cubre.values()) and len(cubre) == n_venues
    assert all(c[2] == n_venues for c in celdas.values())
    assert D(celdas[99990][0]) == 2 * 99995 * n_venues


def test_a_un_paso_grueso_un_venue_sin_ningun_nivel_entero_en_su_ultima_foto_no_se_conoce():
    honda, corta = pura(100000, "1," * 9 + "1", 100010, "1," * 9 + "1"), pura(99990, "1", 100000, "1")
    cubre, celdas = ultimo({A: [honda]}, 50)
    assert cubre and celdas
    assert ultimo({A: [honda, corta]}, 50) == ({}, {})


def test_ausente_y_repetida():
    assert ultimo({A: []}) == ({}, {})
    assert ultimo({A: [], B: [ULTIMA]}) == ultimo({B: [ULTIMA]})
    assert ultimo({A: [PRIMERA, ULTIMA, ULTIMA]}) == ultimo({A: [ULTIMA]})


# PAN-3: hasta el 2026-12-24 esta prueba exigia (200010, 300015) en las dos: 500025 en un nivel que nunca tuvo mas de 300015.
@pytest.mark.parametrize(("estadistica", "compra", "venta"), [("media", "100005", "150007.5"), ("maximo", None, "300015")])
def test_las_otras_estadisticas_miran_todas_las_fotos_sin_juntar_las_dos_caras(estadistica, compra, venta):
    _, celdas = _niveles_mapa({A: [PRIMERA, ULTIMA]}, D(FINO), estadistica)
    c = next(c for c in celdas if c["nivel"] == "100000")
    assert (c["compra_usd"], c["venta_usd"], c["n"]) == (compra, venta, 1)


@pytest.mark.parametrize("paso", [10, 50])
def test_con_una_foto_por_vela_las_tres_estadisticas_dicen_lo_mismo(paso):
    fotos = {A: [PRIMERA], B: [pura(99980, "1,2,3,4,5,6,7", 100000, "7,6,5,4,3,2,1")]}
    media, maximo, ult = (_niveles_mapa(fotos, D(paso), e) for e in ("media", "maximo", "ultimo"))
    assert ult == media == maximo


# --------------------------------------------------------------------------------------------- con la base
@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    c = await asyncpg.connect(dsn)
    try:
        await c.execute("CREATE TEMP TABLE libro_foto (LIKE public.libro_foto INCLUDING ALL)")
        yield c
    finally:
        await c.close()


def fila(s: int, venue: str, compra: int, compras: list[int], hueco: int, ventas: list[int]) -> tuple:
    ts = INICIO + timedelta(seconds=s)
    venta = compra + hueco * FINO
    return ts, venue, "BTC", ts, D(compra) + 1, D(venta) + 2, D(FINO), D(compra), compras, D(venta), ventas, D(1), D(999999)


def al_azar(azar: random.Random, s: int, venue: str) -> tuple:
    return fila(s, venue, 81000 + 10 * azar.randrange(-6, 7), [azar.randrange(4) for _ in range(azar.randrange(1, 14))],
                azar.randrange(1, 5), [azar.randrange(4) for _ in range(azar.randrange(1, 14))])


async def pide(conn, venues, minutos, estadistica="ultimo", marco="1m", desde=0):
    return await mapa(conn, symbol="BTC", desde=iso(INICIO + timedelta(seconds=desde)),
                      hasta=iso(INICIO + timedelta(seconds=desde + minutos * 60)), marco=marco, paso=None,
                      venues=",".join(venues), estadistica=estadistica)


def cuenta(filas: list[tuple], venues: list[str], inicio: int, largo: int) -> tuple[dict, list]:
    """La vela [inicio, inicio + largo) a mano y al paso fino: por venue, SOLO su ultima foto."""
    a, b = INICIO + timedelta(seconds=inicio), INICIO + timedelta(seconds=inicio + largo)
    cubre, suma = {}, {}
    for v in venues:
        suyas = [f for f in filas if f[1] == v and a <= f[0] < b]
        if not suyas:
            continue
        f = max(suyas, key=lambda f: f[0])
        compras = {int(f[7]) - i * FINO: q for i, q in enumerate(f[8])}
        ventas = {int(f[9]) + i * FINO: q for i, q in enumerate(f[10])}
        assert max(compras) < min(ventas)
        cubre[v] = {"desde": str(min(compras)), "hasta": str(max(ventas))}
        for n in {*compras, *ventas}:
            c = suma.setdefault(n, [None, None, 0])
            c[2] += 1
            for k, lado in enumerate((compras, ventas)):
                if n in lado:
                    c[k] = (c[k] or 0) + lado[n] * (n + FINO // 2)
    return cubre, [{"nivel": str(n), "compra_usd": None if c is None else str(c),
                    "venta_usd": None if v is None else str(v), "n": k}
                   for n, (c, v, k) in sorted(suma.items()) if c or v]


@pytest.mark.parametrize(("n_venues", "minutos", "cada"), [
    (1, 250, 5), (1, 251, 10), (1, 1100, 30), (2, 125, 5), (2, 126, 10), (9, 27, 5), (9, 28, 10), (9, 300, 60)])
async def test_ultimo_es_la_ultima_foto_de_la_vela_con_y_sin_muestreo(conn, n_venues, minutos, cada):
    """A los dos lados exactos del tope de fotos. Se plantan los tres primeros minutos: en el segundo, un venue cae a
    mitad de la vela, y el tercero solo tiene una foto en el segundo 55, fuera de la rejilla de todo muestreo."""
    azar = random.Random(n_venues * 1000 + minutos)
    venues = NUEVE[:n_venues]
    filas = [al_azar(azar, s, v) for v in venues for s in range(0, 120, 5) if not (v == venues[-1] and s >= 85)]
    filas += [al_azar(azar, 175, v) for v in venues]
    azar.shuffle(filas)  # llegan sin orden
    await conn.executemany(FOTO_SQL, filas)
    d = await pide(conn, venues, minutos)
    assert d["cada_s"] == cada and len(d["velas"]) == minutos
    for k, vela in enumerate(d["velas"][:4]):
        assert (vela["cubre"], vela["niveles"]) == cuenta(filas, venues, 60 * k, 60), k
    assert d["velas"][3]["cubre"] == {} and d["velas"][3]["niveles"] == []
    assert d["celdas"] == sum(len(v["niveles"]) for v in d["velas"])
    # el estado y el recuento siguen siendo los del muestreo, iguales que en las otras estadisticas
    m = await pide(conn, venues, minutos, "media")
    for clave in ("estado", "tramos_sin_dato", "dato_desde", "ultimo_dato", "cada_s"):
        assert d[clave] == m[clave], clave
    assert [(v["ts"], v["estado"], v["fotos"]) for v in d["velas"]] == \
        [(v["ts"], v["estado"], v["fotos"]) for v in m["velas"]]
    assert list(d) == list(m) and list(d["velas"][0]) == list(m["velas"][0])


async def test_borde_exacto_de_la_vela_y_foto_tardia(conn):
    """1 venue y 1100 min: muestreo de 30 s. La foto de las :55 es de su vela; la de las :00 siguiente, de la otra."""
    f55, f60 = fila(55, A, 81000, [1], 1, [1]), fila(60, A, 82000, [2], 1, [2])
    await conn.executemany(FOTO_SQL, [fila(0, A, 80000, [5], 1, [5]), f60])
    antes = await pide(conn, [A], 1100)
    assert antes["velas"][0]["cubre"] == {A: {"desde": "80000", "hasta": "80010"}}
    await conn.execute(FOTO_SQL, *f55)  # la que tarda en llegar pasa a ser la ultima, y solo en su vela
    d = await pide(conn, [A], 1100)
    assert d["velas"][0]["cubre"] == {A: {"desde": "81000", "hasta": "81010"}}
    assert d["velas"][1:] == antes["velas"][1:] and d["velas"][1]["cubre"] == {A: {"desde": "82000", "hasta": "82010"}}
    # la foto que cae justo en `hasta` no entra, y la anterior a `desde` tampoco
    corta = await pide(conn, [A], 1, marco="30s", desde=30)
    assert [v["cubre"] for v in corta["velas"]] == [{A: {"desde": "81000", "hasta": "81010"}},
                                                    {A: {"desde": "82000", "hasta": "82010"}}]
    assert (await pide(conn, [A], 1))["velas"][0]["cubre"] == {A: {"desde": "81000", "hasta": "81010"}}


async def test_vela_de_un_dia_con_la_sesion_en_un_huso_con_cambio_de_hora(conn):
    """La serie de velas va en segundos: no depende del huso de la sesion."""
    await conn.execute("SET TIME ZONE 'America/New_York'")
    filas = [fila(s, v, 81000 + s % 7 * 10, [1, 2], 1, [3]) for v in NUEVE for s in (0, 600, 86395)]
    await conn.executemany(FOTO_SQL, filas)
    d = await pide(conn, NUEVE, 1440, marco="1d")
    assert d["cada_s"] > 5 and 86395 % d["cada_s"]
    assert (d["velas"][0]["cubre"], d["velas"][0]["niveles"]) == cuenta(filas, NUEVE, 0, 86400)


async def test_sin_ninguna_foto_con_muestreo(conn):
    d = await pide(conn, NUEVE, 300)
    assert d["celdas"] == 0 and d["dato_desde"] is None and d["estado"] == {"velas_hecho": 0, "velas_falta_dato": 300}

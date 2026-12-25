"""REV-2 · los ceros del mapa del libro (hallazgo 15 de la revision externa del 2026-12-25): dos fotos que no se tocan no dicen
nada del hueco que dejan.

Primero la prueba de la revision tal como llego, con su control: roja en 231b8870."""

from __future__ import annotations

import random
from decimal import Decimal as D

import pytest
from slc_base import CIERRE as T
from slc_base import SEG, mercado

from app import libro, libro_lectura


async def _cero_del_mapa(deep):
    venue = "bybit_spot"
    async with mercado("libro_foto") as c:
        for i, bid in enumerate((80000, 80000, 80040)):
            book = libro.Libro(venue, "BTC")
            t = int(T.timestamp()) + i * 5
            end = bid + (40 if deep and i == 0 else 20)
            book.carga({D(bid): D(1), D(bid + 9): D(1)}, {D(bid + 10): D(1), D(end): D(1)}, i, t * 1000, t * 1000)
            book.valida(t)
            await c.execute(libro.FOTO_SQL, *libro.foto(book, t))
        measured = await c.fetchval("""SELECT EXISTS(SELECT FROM libro_foto
            WHERE compra_nivel - (cardinality(compras)-1)*paso <= 80020
              AND venta_nivel + (cardinality(ventas)-1)*paso >= 80020)""")
        d = await libro_lectura.mapa(c, symbol="BTC", desde=T.isoformat(), hasta=(T + 15 * SEG).isoformat(), marco="15s",
                                     paso="10", venues=venue)
        v = d["velas"][0]
        assert v["estado"] == "HECHO" and all(int(n["nivel"]) != 80020 for n in v["niveles"])
        r = v["cubre"][venue]
        known_zero = int(r["desde"]) <= 80020 <= int(r["hasta"])
        assert known_zero == measured, f"80020 known_zero={known_zero}, measured={measured}"
        return v["tramos"][venue]


async def test_rev15_el_hueco_entre_dos_fotos_no_es_un_cero():
    assert await _cero_del_mapa(False) == {"alguna": [["80000", "80010"], ["80040", "80050"]], "todas": None}


async def test_rev15_control_una_foto_honda_si_lo_vio():
    # lo vio UNA de tres: dentro de alguna, pero para la media de la vela no es un 0 conocido
    assert await _cero_del_mapa(True) == {"alguna": [["80000", "80050"]], "todas": None}


@pytest.mark.parametrize(("n", "cortada"), [(200, False), (201, True)])
def test_la_lista_de_tramos_sin_dato_del_mapa_dice_que_esta_cortada(n, cortada):
    """Otro hermano: el mapa dejaba de apuntar tramos en el 200 y nada lo decia."""
    filas = [{"vela": T + (2 * i + 1) * 5 * SEG, "venue": "bybit_spot", "muestreada": True, **_foto(80000, 3, 80010, 3)} for i in range(n)]
    d = libro_lectura._velas_mapa(filas, ["bybit_spot"], D(10), "media", T, 5 * SEG, 2 * n, 1)
    assert d["estado"] == {"velas_hecho": n, "velas_falta_dato": n}
    assert len(d["tramos_sin_dato"]) == 200 and d.get("tramos_truncados") is (True if cortada else None)


V, FINO = "bybit_spot", 10


def _foto(compra: int, n_compras: int, venta: int, n_ventas: int, q: str = "1") -> dict:
    return dict(paso=D(FINO), compra_nivel=D(compra), compras=",".join([q] * n_compras), venta_nivel=D(venta),
                ventas=",".join([q] * n_ventas))


def _vistos(fotos: list[dict], paso: int = FINO, estadistica: str = "media") -> tuple:
    tramos: dict = {}
    cubre, niveles = libro_lectura._niveles_mapa({V: fotos}, D(paso), estadistica, tramos)
    t = tramos.get(V)
    assert V in cubre or not t
    if V in cubre and not t:  # todas vieron lo mismo: el tramo es el de cubre
        t = {"alguna": [list(cubre[V].values())], "todas": list(cubre[V].values())}
    elif t:
        assert t["alguna"] != [t["todas"]]
    return (cubre.get(V), t and [[int(a), int(b)] for a, b in t["alguna"]], t and t["todas"] and [int(x) for x in t["todas"]],
            {int(n["nivel"]) for n in niveles})


@pytest.mark.parametrize(("segunda", "alguna", "todas"), [
    (80020, [[79980, 80050]], [80000, 80030]),  # se pisan
    (80060, [[79980, 80090]], None),            # se tocan: el uno acaba en 80030 y el otro empieza en 80040
    (80070, [[79980, 80030], [80050, 80100]], None),  # un nivel de mas: 80040 no lo vio nadie
    (80000, [[79980, 80030]], [79980, 80030]),  # la misma
])
def test_fotos_que_se_pisan_se_tocan_o_no(segunda, alguna, todas):
    fotos = [_foto(80000, 3, 80010, 3), _foto(segunda, 3, segunda + 10, 3)]
    assert _vistos(fotos)[1:3] == (alguna, todas) == _vistos(fotos[::-1])[1:3]
    ultima = alguna[-1]
    assert _vistos(fotos)[0] == {"desde": str(ultima[0]), "hasta": str(ultima[1])}  # cubre: donde esta la ultima foto
    assert _vistos(fotos[::-1])[0] == {"desde": str(alguna[0][0]), "hasta": str(alguna[0][1])}
    assert _vistos(fotos, estadistica="ultimo")[1] == [[segunda - 20, segunda + 30]] == [_vistos(fotos, estadistica="ultimo")[2]]


def test_entre_la_mejor_compra_y_la_mejor_venta_el_cero_es_de_verdad():
    # 80010..80030 estan vacios porque el libro lo dice, no porque nadie mirase
    assert _vistos([_foto(80000, 2, 80040, 2)]) == ({"desde": "79990", "hasta": "80050"}, [[79990, 80050]], [79990, 80050],
                                                    {79990, 80000, 80040, 80050})


def test_a_un_paso_grueso_lo_que_solo_se_sabe_de_un_lado_no_es_un_cero():
    # paso 100: la venta llena [80000, 80100) y la compra no llega a 80000 (se queda en 80070): lo de abajo no se sabe
    assert _vistos([_foto(80080, 2, 80090, 10, q="0")], 100) == (None, None, None, set())
    assert _vistos([_foto(80080, 2, 80090, 10)], 100) == (None, None, None, {80000})  # la venta sale, y nadie lo da por cubierto
    assert "un importe fuera de alguna (pasa a un paso grueso) es de fotos que solo conocian entero un lado" in libro_lectura.REGLA_CELDAS
    assert _vistos([_foto(80080, 9, 80090, 12, q="0")], 100)[1:3] == ([[80000, 80100]], [80000, 80100])  # llega justo a 80000
    assert _vistos([_foto(80080, 8, 80090, 12, q="0")], 100)[1:3] == ([[80100, 80100]], [80100, 80100])  # un nivel menos


def test_una_foto_de_cuatro_no_basta_para_el_cero_y_la_media_divide_por_las_que_llegan():
    fotos = [_foto(80000, 2, 80010, 2)] * 3 + [_foto(80000, 6, 80010, 2)]
    _, alguna, todas, _ = _vistos(fotos)
    assert (alguna, todas) == ([[79950, 80020]], [79990, 80020])
    _, niveles = libro_lectura._niveles_mapa({V: fotos}, D(10), "media")
    assert {n["nivel"]: n["compra_usd"] for n in niveles}["79950"] == "79955"  # la que llega, entre una y no entre cuatro
    assert "divide por las fotos de la vela que llegan al nivel" in libro_lectura.DIVISOR["media"]


@pytest.mark.parametrize("semilla", range(25))
def test_los_tramos_son_los_de_contar_nivel_a_nivel(semilla):
    azar = random.Random(semilla)
    fotos = []
    for _ in range(azar.randint(1, 6)):
        compra = 80000 + 10 * azar.randint(-30, 30)
        fotos.append(_foto(compra, azar.randint(1, 14), compra + 10 * azar.randint(1, 4), azar.randint(1, 14)))
    for paso in (10, 20, 50):
        for estadistica in ("media", "maximo", "ultimo"):
            usadas = fotos[-1:] if estadistica == "ultimo" else fotos
            ve = []
            for f in usadas:
                honda, alta = int(f["compra_nivel"]) - 10 * f["compras"].count(","), int(f["venta_nivel"]) + 10 * f["ventas"].count(",")
                ve.append({n for n in range(78000, 82000, paso) if all(honda <= x <= alta for x in range(n, n + paso, 10))})
            cubre, alguna, todas, _ = _vistos(fotos, paso, estadistica)
            contados = sorted(set().union(*ve))
            assert sorted(n for a, b in alguna or [] for n in range(a, b + 1, paso)) == contados
            assert all(b + paso < c for (_, b), (c, _) in zip(alguna or [], (alguna or [])[1:], strict=False))
            comun = sorted(set.intersection(*ve))
            assert todas == ([comun[0], comun[-1]] if comun else None)
            if cubre:  # el campo de siempre no miente: todos sus niveles los vio alguna
                assert set(range(int(cubre["desde"]), int(cubre["hasta"]) + 1, paso)) <= set(contados)
            else:
                assert not contados

"""MOT-1 (BUG-07 del encargo): los nodos y el area de valor del perfil de volumen son precios donde se negocio algo."""

from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime

import pytest
from slc_base import MIN, S, mercado, vela

from app.scalp_logic import _profile, volume_profile

NB = 50


def cubos(precios, volumenes):
    """La misma rejilla de 50 cubos, hecha aparte: {centro redondeado: volumen}."""
    lo, hi = min(precios), max(precios)
    if hi == lo:
        return {round(lo, 2): float(sum(volumenes))}
    ancho, v = (hi - lo) / NB, {}
    for p, x in zip(precios, volumenes, strict=True):
        c = round(lo + (min(NB - 1, int((p - lo) / ancho)) + 0.5) * ancho, 2)
        v[c] = v.get(c, 0.0) + x
    return {c: x for c, x in v.items() if x > 0}


def contrato(precios, volumenes):
    r, v = _profile(precios, volumenes), cubos(precios, volumenes)
    total = sum(v.values())
    assert set(r["hvn"]) <= set(v), f"un HVN sin una sola operacion: {r['hvn']}"
    assert set(r["lvn"]) <= set(v), f"un LVN sin una sola operacion: {r['lvn']}"
    assert not set(r["hvn"]) & set(r["lvn"]), f"el mismo precio es de mucho y de poco volumen: {r}"
    assert len(set(r["hvn"])) == len(r["hvn"]) <= 3 and len(set(r["lvn"])) == len(r["lvn"]) <= 3
    assert v[r["poc"]] == max(v.values()) and r["hvn"][0] == r["poc"]
    if r["lvn"]:
        assert min(v[x] for x in r["hvn"]) >= max(v[x] for x in r["lvn"])
    assert r["val"] <= r["poc"] <= r["vah"] and {r["val"], r["vah"]} <= set(v)
    dentro = sum(x for c, x in v.items() if r["val"] <= c <= r["vah"])
    assert dentro >= 0.7 * total - 1e-9
    return r, v, dentro / total


def test_el_caso_del_encargo():
    r, v, _ = contrato([100, 100, 100, 200, 200], [1, 1, 1, 1, 1])
    assert 103.0 not in r["hvn"]
    assert set(r["hvn"]) | set(r["lvn"]) == set(v) == {101.0, 199.0}


@pytest.mark.parametrize("precios,niveles", [([100] * 4 + [200], 2), ([100, 100, 150, 200, 200], 3), ([100, 110, 120, 130, 200], 5), (list(range(100, 160)), 50)])
def test_con_pocos_niveles_no_se_inventan_ni_se_repiten(precios, niveles):
    r, v, _ = contrato(precios, [1] * len(precios))
    assert len(v) == niveles
    assert len(r["hvn"]) + len(r["lvn"]) == min(6, niveles)


def test_los_empates_se_deshacen_como_esta_escrito():
    """A igual volumen el nodo es el de precio mas bajo, y el area de valor crece antes hacia arriba, como la de app/orderflow_lectura.py."""
    assert _profile([100, 101, 102, 103, 104], [1, 1, 2, 1, 1]) == {
        "poc": 102.04, "vah": 103.96, "val": 101.0, "hvn": [102.04, 100.04, 101.0], "lvn": [103.0, 103.96]}


def test_un_precio_que_no_se_mueve_es_un_perfil_de_un_nivel():
    assert _profile([100.0] * 6, [1.0] * 6) == {"poc": 100.0, "vah": 100.0, "val": 100.0, "hvn": [100.0], "lvn": []}


def test_sin_volumen_no_hay_perfil():
    assert _profile([100.0, 101.0, 102.0, 103.0, 104.0], [0.0] * 5) is None
    assert _profile([], []) is None
    assert _profile([100.0, 101.0], [1.0, 1.0]) is None  # menos de cinco velas con volumen: la regla de siempre


def test_una_vela_sin_volumen_no_pone_nivel():
    r, _, _ = contrato([100, 100, 100, 104, 104, 104], [1, 1, 1, 1, 1, 1])
    assert _profile([100, 100, 100, 104, 104, 104, 300], [1, 1, 1, 1, 1, 1, 0]) == r


def test_dos_modas_el_area_de_valor_crece_desde_el_poc():
    """Un 60 % arriba (en 190-194), un 28 % abajo (en 100-104) y un 12 % pegado a la moda de arriba. El 70 % que rodea al POC esta entero
    arriba. Cogiendo los cubos por tamano, sin mirar donde estan, el area iba de una moda a la otra y dentro quedaba el 100 %."""
    precios = [190, 191, 192] * 20 + [100, 101] * 14 + [180, 182, 184, 186] * 3 + [200] * 1
    r, _, dentro = contrato(precios, [1] * len(precios))
    assert r["val"] > 150, r
    assert dentro < 0.8


def test_al_azar():
    azar = random.Random(20261224)
    for _ in range(400):
        n = azar.randint(5, 80)
        niveles = [round(azar.uniform(50, 150), azar.choice((0, 1, 2))) for _ in range(azar.randint(1, 12))]
        precios = [azar.choice(niveles) for _ in range(n)]
        volumenes = [azar.choice((0.0, 1.0, 1.0, 2.5, 40.0)) for _ in range(n)]
        if sum(1 for x in volumenes if x) < 5:
            assert _profile(precios, volumenes) is None
            continue
        con = [(p, x) for p, x in zip(precios, volumenes, strict=True) if x]
        contrato([p for p, _ in con], [x for _, x in con])


def test_por_la_ruta_de_verdad():
    corte = datetime(2026, 12, 9, 0, 5, tzinfo=UTC)

    async def caso():
        async with mercado("ohlcv") as c:
            for k, p in enumerate((100.0, 100.0, 100.0, 200.0, 200.0)):
                await vela(c, corte - (5 - k) * MIN, p, 1)
            return await volume_profile(c, S, corte)

    r = asyncio.run(caso())
    assert r["available"] and sorted(r["session"]["hvn"] + r["session"]["lvn"]) == [101.0, 199.0]

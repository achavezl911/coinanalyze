# ruff: noqa: F811
"""PAG-1 · 13. /libro con un paso mayor que el guardado: en la costura entre el libro vivo y la capa honda (y en el ultimo nivel de la honda) el nivel
grueso lleva solo la parte honda, y se da por conocido. Con 10 BTC en CADA nivel de 100, el mapa, la escalera y la ficha dicen 5 BTC en el de la costura.
El servidor quita los niveles gruesos que no conoce enteros (`reagrega`); la pagina (`nivelesHondos`) los pinta a medias."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

import app.libro_honda as lh
import app.libro_lectura as ll
from tests.pag1_comun import mundo, pagina, t  # noqa: F401

V, TS = "okx_swap", t("2026-12-24T10:00")
JUNTA = """
const T = Date.parse('2026-12-24T10:00:10Z');
const cols = C.columnasDeFotos(D.fotos, ['okx_swap'], [T], T + 200000);
const r = C.juntaHonda(cols, D.honda, ['okx_swap'], D.paso, '10');
const s = cols[0].suma, out = {};
for (let k = s.lo; k <= s.hi; k++) if (s.n[k - s.lo]) out[C.nivelTexto(k, D.paso)] = [s.c[k - s.lo], s.n[k - s.lo], s.h ? s.h[k - s.lo] : 0];
return { r, niveles: out };
"""


async def _libro(mundo, pagina, paso: str):
    """Un libro de verdad con 1 BTC cada 10 USD: compras de 99990 hacia abajo hasta 98030. El vivo llega a 99250; lo de mas abajo, la foto honda."""
    c = mundo.c
    for tabla in ("libro_foto", "libro_honda"):
        await c.execute(f"CREATE TEMP TABLE {tabla} (LIKE public.{tabla} INCLUDING DEFAULTS)")
    compras = [(D(p), D(1)) for p in range(99990, 98020, -10)]
    ventas = [(D(p), D(1)) for p in range(100000, 101010, 10)]
    vivas = [q for p, q in compras if p >= 99250]
    await c.execute("INSERT INTO libro_foto VALUES ($1,$2,'BTC',$1,99990,100000,10,99990,$3,100000,$4,99250,101010)", t("2026-12-24T10:00:10"), V,
                    vivas, [q for _, q in ventas])
    desde, qs, alcance = lh.escalera_honda(compras, "b", D(10), D(99250), D(99995))  # el escritor de verdad (app/libro_honda.py)
    assert (desde, alcance) == (99240, 98030) and set(qs) == {D(1)}
    await c.execute("INSERT INTO libro_honda VALUES ($1,$2,'BTC',$1,'prueba',10,10,99995,99250,101010,$3,$4,NULL,NULL,$5,NULL,1)", TS, V, desde, qs, alcance)
    q = dict(symbol="BTC", desde="2026-12-24T10:00:00Z", hasta="2026-12-24T10:00:20Z", venues=V)
    return pagina(JUNTA, fotos=await ll.fotos(c, paso=paso, cada=10, **q), honda=await ll.honda(c, **q), paso=paso)["niveles"]


async def test_control_al_paso_guardado_cada_nivel_dice_lo_suyo(mundo, pagina):
    n = await _libro(mundo, pagina, "10")
    compras = {k: v for k, v in n.items() if float(k) < 100000}
    assert len(compras) == 197 and {v[0] for v in compras.values()} == {1}


async def test_control_al_paso_100_los_niveles_de_dentro_dicen_diez(mundo, pagina):
    n = await _libro(mundo, pagina, "100")
    assert n["99900"] == [10, 1, 0] and n["99300"] == [10, 1, 0] and n["99100"] == [10, 1, 1] and n["98100"] == [10, 1, 1]


@pytest.mark.parametrize("nivel", ["99200", "98000"])  # la costura y el borde de fuera
async def test_FALLO_un_nivel_que_se_conoce_a_medias_no_puede_dar_su_mitad_como_lo_que_hay(mundo, pagina, nivel):
    n = await _libro(mundo, pagina, "100")
    assert nivel not in n or n[nivel][0] == 10, (nivel, n[nivel])

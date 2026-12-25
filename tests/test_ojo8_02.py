"""OJO-8 · 02: el reloj da un paso atras y el fotografo del libro fotografia dos veces el mismo segundo de la rejilla.

app/libro.py fotografo(): `siguiente = int(ahora) + 1` retrocede con el reloj. Dos fotos con la misma (symbol, ts, venue) en un minuto que se
escribe entero o no se escribe: libro_foto lo rechaza siempre y el minuto, y los treinta de detras, no entran."""

from __future__ import annotations

import asyncio
import time
from collections import Counter
from decimal import Decimal as D

import pytest
from lg1_mundo import corre
from ojo8_util import Base

from app import libro as lb


def _un_minuto(monkeypatch, m: int, paso: float):
    lib = lb.Libro("bybit_linear", "BTC")
    lib.carga({D("81000.0"): D(1), D("80950.0"): D(2)}, {D("81000.1"): D(3), D("81100.0"): D(4)}, 1, m * 1000, 0)
    lib.valida(m - 5.0)
    alm = lb.Almacen(m)

    async def principal(reloj):
        t = asyncio.create_task(lb.fotografo([lib], alm))

        async def cambios():  # el libro vivo: un cambio cada 100 ms, con la hora de la bolsa (que no salta)
            while True:
                lib.ts_ms = lib.rx_ms = int(reloj.time() * 1000)
                await asyncio.sleep(0.1)

        c = asyncio.create_task(cambios())
        await asyncio.sleep(31.0)
        reloj.salta(paso)
        await asyncio.sleep(150.0)
        assert not t.done() and not c.done()

    corre(lb, monkeypatch, m - 1.0, principal)
    monkeypatch.undo()
    return lib, alm


@pytest.mark.parametrize("paso", [0.0, -2.0], ids=["control", "dos_segundos_atras"])
def test_un_paso_atras_del_reloj_no_para_el_libro(monkeypatch, paso):
    m = int(time.time()) // 60 * 60 - 3600
    lib, alm = _un_minuto(monkeypatch, m, paso)
    salud = {"caidas": Counter(), "mal_formados": Counter(), "reconexiones": {}, "avisos": 0, "avisos_fallidos": 0}
    repetidas = [f[0].isoformat() for f in alm.fotos[m]]
    repetidas = sorted({x for x in repetidas if repetidas.count(x) > 1})

    async def escribe():
        async with Base() as base:
            pool = await base.pool()
            for s in (63, 123, 183):  # tres vueltas del escritor, con la base sana
                await lb.vuelca(pool, None, alm, [lib], m + s, m, salud)
            n = await base.conn.fetchval("SELECT count(*) FROM libro_cobertura")
            await pool.close()
            return n

    n = asyncio.run(escribe())
    assert n >= 2, f"{n} minutos escritos de 2 cerrados; fotografiados dos veces: {repetidas}"

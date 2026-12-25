"""OJO-8 · 01: el escritor del libro se atasca con un minuto que YA esta guardado.

app/libro.py vuelca(): «o entra entero o no entra y se reintenta». Si la base confirma y la respuesta se pierde, reintenta lo ya guardado,
FOTO_SQL no lleva ON CONFLICT y libro_foto tiene clave (symbol, ts, venue): falla para siempre y ningun minuto posterior se escribe."""

from __future__ import annotations

import time
from collections import Counter
from decimal import Decimal as D

import pytest
from ojo8_util import Base, Cable

from app import libro as lb
from app.guardian import Guardian, base_contesta


def _mundo(minutos: int):
    m = int(time.time()) // 60 * 60 - 3600
    lib = lb.Libro("bybit_linear", "BTC")
    lib.carga({D("81000.0"): D(1), D("80950.0"): D(2)}, {D("81000.1"): D(3), D("81100.0"): D(4)}, 1, m * 1000, 0)
    lib.valida(m - 30.0)
    alm = lb.Almacen(m)
    salud = {"caidas": Counter(), "mal_formados": Counter(), "reconexiones": {}, "avisos": 0, "avisos_fallidos": 0}
    for g in range(m, m + 60 * minutos, lb.FOTO_S):
        lib.ts_ms = lib.rx_ms = g * 1000
        lb.fotografia([lib], alm, g)
    return m, lib, alm, salud


async def _estado(base):
    return [(r["m"], r["segundos"], r["fotos"], r["n"]) for r in await base.conn.fetch(
        """SELECT extract(epoch FROM c.ts)::int AS m, segundos, fotos, (SELECT count(*) FROM libro_foto f
             WHERE date_trunc('minute', f.ts) = c.ts) AS n FROM libro_cobertura c ORDER BY 1""")]


@pytest.mark.parametrize("se_pierde", [False, True], ids=["control", "respuesta_del_commit_perdida"])
async def test_la_respuesta_perdida_de_un_commit_no_para_el_libro(se_pierde):
    async with Base() as base, Cable() as cable:
        pool = await cable.pool(base)
        m, lib, alm, salud = _mundo(5)
        cable.cortar = se_pierde
        await lb.vuelca(pool, None, alm, [lib], m + 63.0, m, salud)
        assert await _estado(base) == [(m, 60, 12, 12)]  # el minuto esta guardado y entero, en los dos casos
        assert cable.cortados == int(se_pierde)
        for k in range(1, 5):  # la base y la red estan sanas: un intento por minuto
            await lb.vuelca(pool, None, alm, [lib], m + 60 * k + 63.0, m, salud)
        filas = await _estado(base)
        await pool.close()
        assert filas == [(m + 60 * k, 60, 12, 12) for k in range(5)], f"escritos {len(filas)} de 5; proximo=m+{alm.proximo - m}"


@pytest.mark.parametrize("se_pierde", [False, True], ids=["control", "respuesta_del_commit_perdida"])
async def test_y_a_la_media_hora_el_guardian_mata_el_proceso_con_lo_retenido(se_pierde):
    """Lo que hace escritor() con el guardian de verdad y un reloj simulado. En toda la media hora no falla nada mas."""
    async with Base() as base, Cable() as cable:
        pool = await cable.pool(base)
        m, lib, alm, salud = _mundo(36)
        t, salidas = [m + 3.0], []
        g = Guardian(lb.SERVICIO, topes={lb.SERVICIO: lb.MINUTOS_TOPE * 60.0}, salir=salidas.append, reloj=lambda: t[0],
                     notify="", entorno={})
        g.progreso()
        cable.cortar = se_pierde
        k = 0
        for k in range(36):
            t[0] = m + 60 * k + 63.0
            pendiente = alm.proximo
            fallo = await lb.vuelca(pool, None, alm, [lib], t[0], m, salud) is False
            if alm.proximo != pendiente:
                g.progreso()
            if fallo:
                g.intento(await base_contesta(pool, "libro_flush"), True)
            for _ in range(5):  # el hilo del guardian
                t[0] += 11.0
                g.pulso = t[0]
                g.revisa()
            if salidas:
                break
        filas = await _estado(base)
        await pool.close()
        assert not salidas, (f"sale con {salidas[0]} a los {(t[0] - m) / 60:.0f} min; guardados {len(filas)} minuto(s) de {k + 1} cerrados: "
                             f"{k + 1 - len(filas)} enteros se van con la memoria")
        assert len(filas) == 36

"""LR2 (AUD-L53R, N1) · el minuto de la ultima operacion de un fichero corto no se da por bueno.

Podia estar a medias: se certificaba con lo que hubiera y, publicado el fichero entero, ese minuto era el primero del
contraste, no cuadraba y la herramienta se negaba para siempre a reponer el resto del dia."""
from __future__ import annotations

import random
from datetime import timedelta

import pytest
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    CAB,
    DIA,
    MIN,
    Ficheros,
    R,
    bd,
    como,
    corre,
    cubre,
    dsn,
    entero,
    fila,
    hueco,
    limpia,
    ms,
)

V = "bybit_spot"
FIN = DIA + timedelta(days=1)
INI = DIA + timedelta(hours=23)
K = DIA + timedelta(hours=23, minutes=20)          # el minuto en que se corta el fichero


def dia_de(v: str, filas: list[tuple]) -> Ficheros:
    return Ficheros({DIA.date().isoformat(): [CAB[v], *(fila(v, i, t, p, b) for i, t, p, b in filas)]})


async def celdas(bd) -> dict:  # noqa: F811
    return {(f["ts"], f["nivel"]): (f["compra_base"], f["compras"]) for f in await bd.fetch(
        "SELECT ts, nivel, compra_base, compras FROM orderflow_celda WHERE ts >= $1", INI)}


async def cobertura(bd) -> dict:  # noqa: F811
    return {f["ts"]: (f["segundos"], f["operaciones"]) for f in await bd.fetch(
        "SELECT * FROM orderflow_cobertura WHERE ts >= $1", INI)}


ENTERO = [("a", ms(DIA), 100000, 1), ("antes", ms(INI, -30_000), 100000, 1), ("b", ms(K, -60_000), 100001, 1), ("c", ms(K), 100002, 1), ("d", ms(K, 30_000), 100003, 1),
          ("e", ms(K, 59_999), 100002, 2), ("f", ms(K, 60_000), 100004, 1), ("g", ms(FIN, -1), 100000, 1)]


@pytest.mark.parametrize("v", ["bybit_spot", "bybit_linear"])
@pytest.mark.parametrize(("traidas", "certifica"), [(4, 20), (5, 20), (6, 20), (7, 21)],
                         ids=["la primera del minuto", "medio minuto", "el minuto entero", "y la primera del siguiente"])
async def test_1_el_fichero_entero_completa_el_dia(bd, v, traidas, certifica):  # noqa: F811
    """Cortado en cualquier punto del minuto, ese minuto queda pendiente: tampoco con todas sus operaciones, que en el
    fichero corto nada lo dice. El entero lo hace todo, y como si nunca se hubiera visto el corto."""
    async def planta():
        await entero(bd, v, INI - MIN)
        await hueco(bd, v, INI, FIN)
    await planta()
    await corre(bd, dia_de(v, ENTERO), v, INI, FIN)
    directo = (await celdas(bd), await cobertura(bd), [x[:3] for x in await como(bd)])
    await limpia(bd)
    await planta()
    inf, log = await corre(bd, dia_de(v, ENTERO[:traidas]), v, INI, FIN)
    assert R.codigo(inf) == 2 and list(await cobertura(bd)) == [INI + i * MIN for i in range(certifica)]
    assert f"de las {INI + certifica * MIN:%H:%M} en adelante no se certifica" in log
    assert R.resumen(inf) == f"minutos hechos {certifica}, pendientes {60 - certifica}, fallidos 0"
    inf, log = await corre(bd, dia_de(v, ENTERO), v, INI, FIN)       # en la base: NO CUADRA, y asi siempre
    assert R.codigo(inf) == 0 and "NO CUADRA" not in log
    assert (await celdas(bd), await cobertura(bd), [x[:3] for x in await como(bd)]) == directo
    assert directo[1][K] == (60, 3) and directo[1][K + 2 * MIN] == (60, 0)


async def test_1_el_minuto_a_medias_tampoco_vale_para_contrastar(bd):  # noqa: F811
    """El servicio oyo entero el minuto en que se corta el fichero y el hueco empieza en el siguiente: compararlo con medio
    minuto daba un descuadre (codigo 1, fallidos); es que el fichero no llega (codigo 2, pendientes)."""
    from decimal import Decimal as D
    await cubre(bd, V, K, 60, 3)
    for n, b, u, c in ((100002, 3, 300006, 2), (100003, 1, 100003, 1)):
        await bd.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,0,$5,0,$6,0)", K, V, D(n), D(b), D(u), c)
    await hueco(bd, V, K + MIN, K + 3 * MIN)
    inf, log = await corre(bd, dia_de(V, ENTERO[:5]), V, K + MIN, K + 3 * MIN)
    assert R.codigo(inf) == 2 and inf["cuenta"]["pendientes"] == 2 and "sin contraste, 2026-10-10: el fichero acaba" in log
    inf, _ = await corre(bd, dia_de(V, ENTERO), V, K + MIN, K + 3 * MIN)
    assert R.codigo(inf) == 0 and [x[1] for x in await como(bd)] == ["recovered"]


async def test_1_veinticinco_dias_cortados_en_cualquier_sitio(bd):  # noqa: F811
    """La sonda de la auditoria: dias al azar cortados tras una fila entera. Con el fichero entero todos se completan e
    igual que de una vez."""
    azar = random.Random(531)
    for vuelta in range(25):
        t = sorted(azar.randrange(ms(INI), ms(FIN)) for _ in range(azar.choice((20, 60, 200))))
        filas = [("a", ms(DIA), 100000, 1), ("antes", ms(INI, -30_000), 100000, 1), *((str(i), x, 100000 + azar.randrange(3), 1 + azar.randrange(5))
                                              for i, x in enumerate(t)), ("z", ms(FIN, -1), 100000, 1)]
        # hasta 120 s de medianoche el fichero se da por entero (FIN_FICHERO_MS): ahi no hay corte que ver
        corte = azar.randrange(3, 1 + sum(ms(FIN) - x[1] > R.FIN_FICHERO_MS for x in filas))
        foto = []
        for ficheros in ([filas], [filas[:corte], filas]):
            await limpia(bd)
            await entero(bd, V, INI - MIN)
            await hueco(bd, V, INI, FIN)
            for x in ficheros:
                # el contraste, hasta el minuto de antes del hueco: los repuestos pueden estar vacios
                inf, log = await corre(bd, dia_de(V, x), V, INI, FIN, n=1 + len(await cobertura(bd)))
                if x is not filas:
                    assert max(await cobertura(bd), default=INI - MIN) < INI + (x[-1][1] - ms(INI)) // 60_000 * MIN, vuelta
            assert R.codigo(inf) == 0, (vuelta, log)
            foto.append((await celdas(bd), await cobertura(bd)))
        assert foto[0] == foto[1], vuelta

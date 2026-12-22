"""SL-C-R · /api/entradas con un rango que acaba en el pasado: los resultados de su ventana y del barrido son los que se
conocian en `hasta`. Una salida cuenta cuando ha cerrado el minuto que la contiene; la de despues no se cuenta ni se nombra."""

from __future__ import annotations

import json
import random
from datetime import timedelta

import pytest
from test_entradas_resolutor import T, fila
from test_entradas_resultados_postgres import (  # noqa: F401 (base: accesorio)
    LISTO,
    SOL,
    STOP_2030,
    _reloj,
    base,
    registra,
    siembra,
)

from app.entradas import resolutor as RES
from app.entradas import resultados as RS
from app.entradas import ruta as RUTA

MIN, SEG, US = timedelta(minutes=1), timedelta(seconds=1), timedelta(microseconds=1)
STOP_T = T + 30 * MIN  # la vela de 1 min que toca el stop
T1_T2 = {"2026-10-12T20:30": (100.0, 102.5, 100.0, 102.0), "2026-10-12T21:00": (102.0, 103.5, 102.0, 103.0)}


async def pide(c, hasta=None, **mas) -> dict:
    q = {"lado": "ambos", "desde": T - timedelta(hours=1), "hasta": hasta, "version": None, "symbol": None, "limite": 200,
         "foto": False}
    return await RUTA.construir(c, **{**q, **mas})


def resultado(r: dict) -> dict:
    [d] = [d for lado in r["por_lado"].values() for d in lado["ventana"]["disparados"]]
    return d["resultado"]


def planes(r: dict) -> list[dict]:
    return r["resultados"]["barrido_emparejado"]["planes"]


@pytest.mark.parametrize("guardado", [False, True])
async def test_la_salida_cuenta_desde_que_cierra_su_minuto(base, guardado):  # noqa: F811
    await registra(base, fila())
    await siembra(base, fila(), STOP_2030)
    await _reloj(base, T + timedelta(hours=9))
    if guardado:
        await RS.asentar_pendientes(base)
    for hasta in (STOP_T - US, STOP_T, STOP_T + US, STOP_T + MIN - SEG, STOP_T + MIN - US):
        r = resultado(await pide(base, hasta))
        assert (r["estado"], r["salida"], r["instante"], r["precio"], r["pnl"]) == (RES.ABIERTO, None, None, None, None), hasta
        assert RES._t(r["sabido_hasta"]) <= hasta and r["entrada"]["instante"] == "2026-10-12T20:03:00Z"
    ahora = resultado(await pide(base))
    assert (ahora["salida"], ahora["instante"], ahora["firmeza"]) == (RES.STOP, "2026-10-12T20:30:00Z", RES.FINAL)
    for hasta in (STOP_T + MIN, STOP_T + MIN + US, LISTO - US, LISTO, LISTO + US):  # salio antes: tal cual
        assert resultado(await pide(base, hasta)) == ahora, hasta
    # lo que sigue siendo el estado de ahora no depende de `hasta`
    x, y = await pide(base), await pide(base, STOP_T)
    assert x["papel"] == y["papel"] and x["cuentas"] == y["cuentas"]
    assert [v["vivos"] for v in x["por_lado"].values()] == [v["vivos"] for v in y["por_lado"].values()]


async def test_es_lo_que_la_ruta_habria_dicho_en_ese_instante(base):  # noqa: F811
    """Cortes al azar en la vida del plan, contra la peticion viva con el reloj ahi y solo las velas ya cerradas. De un plan
    que ya no mira mas velas solo difiere la firmeza, que es la de ahora."""
    r = random.Random(3)
    await registra(base, fila())
    for cambios in (STOP_2030, T1_T2, {}, {"2026-10-12T20:59": (100.0, 100.0, 99.2, 99.4)}):
        await base.execute("DELETE FROM ohlcv")
        await siembra(base, fila(), cambios)
        for _ in range(12):
            hasta = T + timedelta(seconds=r.uniform(120, 3 * 3600))
            tr = base.transaction()  # cada una se deshace: la primera guarda el resultado FINAL de ahora
            await tr.start()
            await _reloj(base, T + timedelta(hours=30))
            pasado = await pide(base, hasta)
            await tr.rollback()
            tr = base.transaction()
            await tr.start()
            await base.execute("DELETE FROM ohlcv WHERE ts > $1", hasta - MIN)
            await _reloj(base, hasta)
            vivo = await pide(base)
            await tr.rollback()
            pasado, vivo = resultado(pasado), resultado(vivo)
            if pasado["firmeza"] == RES.FINAL:
                assert pasado["salida"] and RES._t(pasado["asentado_en"]) - RES.ASENTAMIENTO <= hasta
                pasado["firmeza"] = vivo["firmeza"]
            assert pasado == vivo, hasta


async def test_el_barrido_no_cuenta_lo_que_paso_despues(base):  # noqa: F811
    d = await registra(base, fila())
    sombra = fila()
    sombra["registered_at"] = T + timedelta(seconds=20)
    sombra["foto"]["plan"]["stop"]["precio"] = 98.0
    s = await registra(base, sombra, version="v1", estado="SOMBRA")
    await siembra(base, fila(), {**STOP_2030, "2026-10-12T21:00": (99.5, 102.5, 99.5, 102.0)})
    await _reloj(base, T + timedelta(hours=9))
    await RS.asentar_pendientes(base)
    hoy = planes(await pide(base))
    assert planes(await pide(base, STOP_T + MIN - US)) == []
    abierta = {"registro_id": s["registro_id"], "salida_hipotetica": None, "instante": None, "firmeza": RES.PROVISIONAL,
               "t1_antes_que_el_stop": None}
    for hasta in (STOP_T + MIN, T + 61 * MIN - US):
        [p] = planes(await pide(base, hasta))
        assert (p["registro_id"], p["salida"], p["pareja"]) == (d["registro_id"], RES.STOP, abierta)
    [p] = planes(await pide(base, T + 61 * MIN))
    assert p["pareja"] == {**hoy[0]["pareja"], "firmeza": RES.PROVISIONAL} and p["pareja"]["t1_antes_que_el_stop"] is True
    assert planes(await pide(base, T + timedelta(hours=8))) == hoy


async def test_un_t2_cruzado_despues_no_se_nombra(base):  # noqa: F811
    await registra(base, fila())
    await siembra(base, fila(), T1_T2)
    await _reloj(base, T + timedelta(hours=30))
    await RS.asentar_pendientes(base)
    for podadas in (False, True):
        if podadas:  # las velas de 1 min duran HARD_DATA_RETENTION_DAYS: el resultado guardado es lo unico que queda
            await base.execute("DELETE FROM ohlcv")
        r = resultado(await pide(base, T + 61 * MIN - US))
        assert (r["salida"], r["firmeza"], r["t2"]["cruzado"], r["t2"]["instante"]) == (RES.OBJETIVO, RES.PROVISIONAL, None, None)
        r = resultado(await pide(base, T + 61 * MIN))
        assert (r["t2"]["cruzado"], r["t2"]["instante"], r["t3"]["cruzado"]) == (True, "2026-10-12T21:00:00Z", None)
        r = resultado(await pide(base, T + 20 * MIN))
        assert (r["estado"], r["salida"], r["instante"]) == (RES.ABIERTO, None, None)
        assert ("ya no estan en la base" in r["motivo"]) is podadas


async def test_sin_velas_no_se_inventa_salida(base):  # noqa: F811
    await registra(base, fila())
    await _reloj(base, T + timedelta(hours=2))
    r = resultado(await pide(base, T + timedelta(hours=1)))
    assert (r["estado"], r["salida"], r["pnl"]) == (RES.ABIERTO, None, None)


async def test_sin_hasta_o_con_uno_futuro_como_siempre(base, monkeypatch):  # noqa: F811
    await registra(base, fila())
    await siembra(base, fila(), STOP_2030)
    await _reloj(base, STOP_T + 5 * MIN)
    monkeypatch.setattr(RS, "al_corte", None)  # si se llamara, caeria
    x = await pide(base)
    y = await pide(base, STOP_T + timedelta(hours=5))
    assert json.dumps(x["por_lado"]) == json.dumps(y["por_lado"])
    assert x["resultados"] == y["resultados"] and resultado(x)["salida"] == RES.STOP
    assert SOL in json.dumps(x)

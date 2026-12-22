"""L41-R · dos cosas que L41 dejo bien y sin prueba: estado.umbral es el de TODOS los U que rigen en la ventana, no el de los
vigentes al final, y la zona solo mira las marcas de SU activo."""

from __future__ import annotations

from datetime import timedelta

import pytest
from test_orderflow_l41 import (  # noqa: F401
    HORA,
    LUNES,
    MIN,
    MS,
    H,
    _marcas,
    _ordenes,
    _releva,
    _reloj,
    _zona,
    conn,
    esquema,
)

from app import orderflow_lectura as lec
from app.orderflow import MARCA_ORDEN_SQL


async def test_zona_la_marca_de_otro_activo_no_vale(conn, monkeypatch) -> None:  # noqa: F811
    _reloj(monkeypatch, H[5])
    await _ordenes(conn, [(h + MIN, "binance_usdm", 2_000_000, True) for h in H[1:4]])
    await _marcas(conn, [H[1], H[3]])
    await conn.executemany(MARCA_ORDEN_SQL, [(s, h, 0) for s in ("ETH", "SOL") for h in H])
    for modo in ("force_custom_plan", "force_generic_plan"):
        await conn.execute("SET plan_cache_mode = " + modo)
        assert await _zona(conn, H[1], H[4]) == (2, "4000000", [(lec.iso(H[2]), "sin marca")])
        assert await _zona(conn, H[2], H[3]) == (0, "0", [(lec.iso(H[2]), "sin marca")])


async def _calibra_todo(conn, desde) -> None:  # noqa: F811
    for tipo in lec.TIPOS:
        for nivel, escalon in (("grande", 34), ("muy_grande", 44)):
            await _releva(conn, tipo, nivel, escalon, desde)


@pytest.mark.parametrize(("tras_el_relevo", "estado"), [
    (-MS, "SIN CALIBRAR"), (timedelta(0), "SIN CALIBRAR"), (30 * MIN, "SIN CALIBRAR"), (HORA - 2 * MS, "SIN CALIBRAR"),
    (HORA - MS, "CALIBRADA"), (HORA, "CALIBRADA")])
async def test_ahora_el_estado_del_umbral_cuenta_todos_los_que_rigen_en_la_hora(
        conn, monkeypatch, tras_el_relevo, estado) -> None:  # noqa: F811
    """La hora son los milisegundos (hasta - 60 min, hasta]: el U sin calibrar cuenta mientras le quede uno. `umbrales` son
    los vigentes en hasta, ya calibrados desde el milisegundo del relevo."""
    await _calibra_todo(conn, LUNES)
    _reloj(monkeypatch, LUNES + tras_el_relevo + lec.MARGEN_ORDENES)
    d = await lec.grandes_ahora(conn, symbol="BTC")
    assert d["estado"]["umbral"] == estado
    vigentes = {d["umbrales"][t][n]["estado"] for t in lec.TIPOS for n in lec.NIVELES_U}
    assert vigentes == {"SIN CALIBRAR" if tras_el_relevo < timedelta(0) else "CALIBRADA"}


async def test_zona_el_estado_del_umbral_cuenta_todos_los_que_rigen_en_la_ventana(conn, monkeypatch) -> None:  # noqa: F811
    """La ventana es [desde, hasta), en horas en punto, y el relevo cae en H[2]: una hora a cada lado."""
    _reloj(monkeypatch, H[5])
    await _calibra_todo(conn, H[2])
    for a, b, estado in ((1, 2, "SIN CALIBRAR"), (1, 3, "SIN CALIBRAR"), (2, 3, "CALIBRADA"), (2, 4, "CALIBRADA")):
        d = await lec.grandes_zona(conn, symbol="BTC", desde=lec.iso(H[a]), hasta=lec.iso(H[b]), paso=None)
        assert d["estado"]["umbral"] == estado, (a, b)


async def test_ahora_y_zona_sin_ningun_u_dicen_falta_dato(conn, monkeypatch) -> None:  # noqa: F811
    _reloj(monkeypatch, H[5])
    await conn.execute("DELETE FROM orderflow_umbral WHERE symbol='BTC'")
    assert (await lec.grandes_ahora(conn, symbol="BTC"))["estado"]["umbral"] == "FALTA DATO"
    d = await lec.grandes_zona(conn, symbol="BTC", desde=lec.iso(H[0]), hasta=lec.iso(H[4]), paso=None)
    assert d["estado"]["umbral"] == "FALTA DATO" and d["falta_dato"]

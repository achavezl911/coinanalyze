"""CAB-2 (CAP6-N11) · la hora que se suma y a la que le faltan ordenes dice que parte de su volumen falta: la columna, la orden que la escribe y
las tres rutas. Contra un Postgres de verdad."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal as D

import asyncpg
import pytest
from test_cap6_ordenes import HORA, MARCAS, H, hora, mira
from test_orderflow_grandes import _marcas, conn  # noqa: F401  (conn es la fixture)

from app import orderflow as of
from app import orderflow_lectura as lec
from scripts import orderflow_repone as r


async def _a_medias(c, minutos: int = 13, **k) -> None:
    await hora(c, usd={"bybit_linear": 2e6}, repuestos={"bybit_linear": range(minutos)}, **k)


async def _rutas(c) -> list[dict]:
    a, b = lec.iso(H - HORA), lec.iso(H + 2 * HORA)
    return [(await lec.grandes_zona(c, symbol="BTC", desde=a, hasta=b, paso="10"))["horas_a_medias"],
            (await lec.grandes_capa(c, symbol="BTC", desde=a, hasta=b, marco="1h", paso=None, venues=None))["horas_a_medias"],
            (await lec.grandes_spot(c, symbol="BTC", horas=int((lec._ahora() - H) / HORA) + 2))["horas_a_medias"]]


async def test_la_parte_que_falta_va_a_su_marca_y_las_tres_rutas_la_dicen(conn, tmp_path):  # noqa: F811
    await _a_medias(conn)
    await _marcas(conn, [H - HORA, H + HORA])
    for x in await _rutas(conn):                                         # nadie lo ha medido, y no se dice que esten enteras
        assert (x["horas"], x["sin_medir"]) == ([], 3) and "no quiere decir que esten enteras" in x["regla"]
    antes = await conn.fetch(MARCAS)
    cuenta, dice = await mira(conn, tmp_path, escribe=False)
    assert cuenta == {"horas": 1, "a_medias": 1, "perdidas": 0, "marcadas": 0} and await conn.fetch(MARCAS) == antes and not list(tmp_path.iterdir())
    assert dice[0].endswith("a medias, su marca lo diria")
    cuenta, dice = await mira(conn, tmp_path, escribe=True)
    assert cuenta["marcadas"] == 1
    f = await conn.fetchrow("SELECT perdida, filas, falta FROM orderflow_orden_hecha WHERE ts = $1", H)
    assert tuple(f) == (False, 0, D("0.2167"))                           # 13 minutos de 60
    for x in await _rutas(conn):
        assert (x["horas"], x["sin_medir"]) == ([{"hora": lec.iso(H), "falta_pct": "21.67"}], 2)
    hay = await conn.fetch(MARCAS)
    cuenta, dice = await mira(conn, tmp_path, escribe=True)              # la segunda no escribe ni deja copia
    assert cuenta["marcadas"] == 0 and dice[0].endswith("ya lo dice") and await conn.fetch(MARCAS) == hay
    copia, = tmp_path.glob("*.jsonl.gz")
    assert await r.deshace(conn, copia, escribe=True, log=dice.append) == (1, 0) and await conn.fetch(MARCAS) == antes


async def test_si_despues_se_le_ponen_las_ordenes_deja_de_decirlo(conn, tmp_path):  # noqa: F811
    await _a_medias(conn)
    await mira(conn, tmp_path, escribe=True)
    hay = await conn.fetch(MARCAS)
    await conn.execute("UPDATE data_gap SET recovered_by = 'otro'")      # ya no es un minuto sin sus ordenes
    cuenta, dice = await mira(conn, tmp_path, escribe=True)
    assert cuenta["marcadas"] == 1 and dice[0].endswith("deja de decirlo") and "21.7 %" in dice[0]
    assert await conn.fetchval("SELECT falta IS NULL AND NOT perdida FROM orderflow_orden_hecha")
    copia = max(tmp_path.glob("*.jsonl.gz"))
    assert await r.deshace(conn, copia, escribe=True, log=str) == (1, 0) and await conn.fetch(MARCAS) == hay


async def test_volver_a_sumar_la_hora_borra_la_medida_y_no_la_da_por_entera(conn, tmp_path):  # noqa: F811
    await _a_medias(conn)
    await mira(conn, tmp_path, escribe=True)
    await conn.execute(of.MARCA_ORDEN_SQL, "BTC", H, 4)
    assert await conn.fetchval("SELECT falta FROM orderflow_orden_hecha") is None


@pytest.mark.parametrize(("usd", "total", "falta"), [("1", "1000000000", "0.0001"), ("49999", "100000", "0.5000"), ("7", "7", "1.0000"), ("8", "7", "1")])
def test_la_parte_nunca_es_cero_ni_pasa_de_uno(usd, total, falta):
    assert r.parte_que_falta(D(usd), D(total)) == D(falta)


@pytest.mark.parametrize("valor", ["0", "-0.1", "1.0001"])
async def test_la_tabla_no_admite_otra_cosa(conn, valor):  # noqa: F811
    with pytest.raises(asyncpg.CheckViolationError):
        await conn.execute("INSERT INTO orderflow_orden_hecha(ts,symbol,filas,falta) VALUES($1,'BTC',0,$2)", H, D(valor))


async def test_una_copia_de_antes_de_la_columna_se_deshace(conn, tmp_path, monkeypatch):  # noqa: F811
    """Las de CAP-6 llevaban cuatro valores por marca."""
    await hora(conn, usd={"bybit_linear": 2e6}, repuestos={"bybit_linear": range(60)})
    antes, guarda = await conn.fetch(MARCAS), r._guarda_copia

    def como_antes(ruta, lineas, ids):
        lineas[0]["marcas"] = [m[:4] for m in lineas[0]["marcas"]]
        return guarda(ruta, lineas, ids)
    monkeypatch.setattr(r, "_guarda_copia", como_antes)
    await mira(conn, tmp_path, escribe=True)
    await conn.execute("UPDATE orderflow_orden_hecha SET falta = NULL")
    copia, = tmp_path.glob("*.jsonl.gz")
    assert await r.deshace(conn, copia, escribe=True, log=str) == (1, 0) and await conn.fetch(MARCAS) == antes


async def test_sin_horas_a_medias_lo_demas_de_la_respuesta_es_igual(conn):  # noqa: F811
    """La clave nueva no cambia ninguna otra."""
    await _marcas(conn, [H, H + timedelta(hours=1)])
    zona = await lec.grandes_zona(conn, symbol="BTC", desde=lec.iso(H), hasta=lec.iso(H + 2 * HORA), paso="10")
    assert zona["horas_sin_dato"] == [] and zona["horas_a_medias"]["horas"] == []

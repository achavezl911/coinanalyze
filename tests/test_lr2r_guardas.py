"""LR2-R · las segundas guardas de la copia y de --deshace que ninguna prueba sostenia (AUD-LR2, punto 8). La cuarta, el final
del nombre en el verbo, esta en tests/test_coin_op.py."""
from __future__ import annotations

import gzip
import json

import asyncpg
import pytest
from test_lr2_copia import FIN, base, copias, corre, planta, todo  # noqa: F401 -- base es una fixture
from test_orderflow_repone_pg import DIA, MIN, M, R, V, bd, cubre, dsn, entero, fila, ms, un_dia  # noqa: F401 -- bd y dsn son fixtures


@pytest.mark.parametrize("que", ["una celda de menos", "un satoshi", "los segundos", "nada"])
async def test_2_lo_devuelto_se_compara_con_la_copia(base, tmp_path, monkeypatch, que):  # noqa: F811
    """Si lo que queda al devolver no es lo de la copia, no se deshace nada, aunque lo de antes estuviera bien."""
    red = await planta(base)
    antes = await todo(base)
    await corre(base, red, V, M, FIN, tmp_path)
    puesto, deshace = await todo(base), R.OF.deshace_minutos

    async def mal(conn, *args):
        n = await deshace(conn, *args)
        await conn.execute({
            "una celda de menos": "DELETE FROM orderflow_celda WHERE ts = $1",
            "un satoshi": "UPDATE orderflow_celda SET compra_base = compra_base + 0.00000001 WHERE ts = $1",
            "los segundos": "UPDATE orderflow_cobertura SET segundos = segundos + 1 WHERE ts = $1",
            "nada": "SELECT $1::timestamptz"}[que], M + 2 * MIN)
        return n

    monkeypatch.setattr(R.OF, "deshace_minutos", mal)
    if que == "nada":
        assert (await R.deshace(base, copias(tmp_path)[0], escribe=True))[0] == 5 and await todo(base) == antes
        return
    with pytest.raises(R.NoDeshace, match="lo devuelto no es lo de la copia; no se deshace nada"):
        await R.deshace(base, copias(tmp_path)[0], escribe=True)
    assert await todo(base) == puesto


async def test_2_la_copia_sale_de_una_sola_foto(base, dsn, tmp_path):  # noqa: F811
    """El vivo confirma un cambio entre la lectura de las huellas y la de las celdas: la copia guarda lo de antes en las dos.
    Con dos fotos, la copia tendria unas celdas que no son las de su huella, y --deshace no podria devolverlas."""
    await planta(base)
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    m = M + 2 * MIN

    class Conexion:
        def __getattr__(self, nombre):
            return getattr(base, nombre)

        async def fetch(self, sql, *args):
            if sql is R.COPIA_SQL:
                await otra.execute("UPDATE orderflow_celda SET compras = compras + 1 WHERE ts = $1", m)
            return await base.fetch(sql, *args)

    try:
        c = await R._copia_dia(Conexion(), tmp_path / f"repone-x-{V}-2026-10-10.jsonl.gz", V, DIA.date(), {"BTC": [m]})
    finally:
        await otra.close()
    assert await base.fetchval("SELECT compras FROM orderflow_celda WHERE ts = $1", m) == 2
    (minuto,) = [x for x in map(json.loads, gzip.decompress(c.ruta.read_bytes()).splitlines()) if x["que"] == "minuto"]
    assert [x["compras"] for x in json.loads(minuto["celdas"])] == [1]
    assert (await R._huellas(base, V, [("BTC", m)]))["BTC", m] != minuto["huella"] == c.huellas["BTC", m]


async def test_2_la_fila_propia_que_dejo_otra_corrida_en_ese_mismo_minuto(base, tmp_path):  # noqa: F811
    """Una corrida repone un minuto suelto y deja su fila; el minuto vuelve a quedar a medias y otra lo repone. Deshacer la
    segunda no se lleva la fila de la primera."""
    await entero(base, V, M - MIN)
    await cubre(base, V, M, 30)
    red = un_dia(V, fila(V, 1, ms(M, 7), 100000, 1))
    await corre(base, red, V, M, M + MIN, tmp_path)
    fila_suya = await base.fetchval("SELECT x::text FROM data_gap x")
    await base.execute("UPDATE orderflow_cobertura SET segundos = 30, operaciones = 0 WHERE ts = $1", M)
    await base.execute("DELETE FROM orderflow_celda WHERE ts = $1", M)
    antes = await todo(base)
    await corre(base, red, V, M, M + MIN, tmp_path)
    assert (await R.deshace(base, copias(tmp_path)[1], escribe=True)) == (1, 0)
    assert await base.fetchval("SELECT x::text FROM data_gap x") == fila_suya and await todo(base) == antes

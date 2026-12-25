"""OPE1-N8 · el archivo del nodo sigue a la base cuando una reposicion se deshace, y una hora que la poda ya recorto sigue protegida.

archiva.sh de verdad, repone_minuto y deshace_minutos de verdad, sobre Postgres."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
import test_archivo_libro_honda as ta
import test_l79_archivo_tardio as t79
import test_l79_reescritas as re79
from conftest import reloj  # noqa: F401
from test_archivo_libro_honda import base  # noqa: F401
from test_ojo7_08 import BASE, FOTO, _archivo

from app import orderflow as of

pytestmark = pytest.mark.usefixtures("reloj")
# «Pasada una semana» se prueba con un dia: el archivador recorre todas las horas desde la primera, y ocho dias son cuatro minutos.
SEMANA = "interval '7 days'"
CON_UN_DIA = ta.GUION.read_text().replace(SEMANA, "interval '1 day'")
VENUE, MINUTO, TABLAS = "coinbase_spot", re79.MINUTO, ("orderflow_celda", "orderflow_cobertura")
PODA = "DELETE FROM orderflow_celda c USING orderflow_cobertura o WHERE o.ts = c.ts AND o.venue = c.venue AND o.symbol = c.symbol AND o.segundos = 60 AND c.ts < $1"
PODA_COB = "DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < $1"


async def pon(conn, minuto, niveles=3) -> dict:
    """La reposicion de un minuto. Devuelve lo que guarda su copia."""
    antes = dict(await conn.fetchrow(FOTO, minuto, VENUE))
    async with conn.transaction():
        await of.repone_minuto(conn, "BTC", minuto, VENUE, dict((Decimal(100 + n), [5, 5, 500, 500, 5, 5]) for n in range(niveles)), 10, [])
    await t79.asienta(conn)
    return dict(activo="BTC", ts=minuto.isoformat(), **antes)


async def quita(conn, copia) -> None:
    dia = datetime.fromisoformat(copia["ts"]).replace(hour=0, minute=0)
    async with conn.transaction():
        await of.deshace_minutos(conn, VENUE, dia, [copia], [])
    await t79.asienta(conn)


def vieja() -> datetime:
    """Una hora de mas de un dia, para CON_UN_DIA."""
    return t79.dia_cerrado() - t79.H1


def pasadas(corre, r, n=2) -> str:
    texto = ""
    for _ in range(n):
        t79.al_dia_siguiente(r)
        texto += t79.pasa(corre) or ""
    return texto


async def versiones(conn, r, hora) -> tuple[int, int]:
    return tuple(len(t79.de(r, t, hora)) for t in TABLAS)


def test_el_plazo_esta_una_vez_en_el_guion():
    assert ta.GUION.read_text().count(SEMANA) == 1 and CON_UN_DIA.count("interval '1 day'") == 1


@pytest.mark.parametrize("dias", [1, 4])
async def test_deshecha_sin_rastro_en_data_gap(base, tmp_path, dias):  # noqa: F811
    """El --deshace de verdad devuelve la fila de data_gap byte a byte. Con la hora de hace cuatro dias, que ya no se cuenta cada noche, solo el `escrito` lo dice."""
    conn, schema = base
    hora = t79.dia_cerrado() - (dias - 1) * 24 * t79.H1 + 5 * t79.H1
    await re79.hora_de(conn, hora)
    corre, r = ta.archivador(tmp_path, schema)
    t79.pasa(corre)
    copia = await pon(conn, hora + 7 * MINUTO)
    pasadas(corre, r)
    repuesta = await versiones(conn, r, hora)
    assert _archivo(r, hora) == dict(await conn.fetchrow(BASE)) and min(repuesta) >= 2
    await quita(conn, copia)
    pasadas(corre, r)
    deshecha = await versiones(conn, r, hora)
    assert _archivo(r, hora) == dict(await conn.fetchrow(BASE)) and deshecha[0] > repuesta[0] and deshecha[1] > repuesta[1]
    await conn.execute("UPDATE orderflow_cobertura SET escrito = escrito - interval '1 hour' WHERE escrito > now() - interval '20 minutes'")
    pasadas(corre, r)
    assert await versiones(conn, r, hora) == deshecha  # pasado el minuto de margen, no se repite cada noche


async def test_el_minuto_que_antes_no_tenia_ni_cobertura(base, tmp_path):  # noqa: F811
    """Sin fila propia donde decirlo, lo dice la ultima de su hora; las demas horas conservan su `escrito`."""
    conn, schema = base
    hora = t79.dia_cerrado() + 5 * t79.H1
    await re79.hora_de(conn, hora)
    await re79.hora_de(conn, hora + t79.H1)
    minuto = hora + 20 * MINUTO
    for t in TABLAS:
        await conn.execute(f"DELETE FROM {t} WHERE ts = $1", minuto)
    await t79.asienta(conn)
    corre, r = ta.archivador(tmp_path, schema)
    t79.pasa(corre)
    otra = "SELECT array_agg(escrito ORDER BY ts) FROM orderflow_cobertura WHERE ts >= $1"
    vecina = await conn.fetchval(otra, hora + t79.H1)
    copia = await pon(conn, minuto)
    assert copia["cobertura"] is None and copia["celdas"] is None
    copia["celdas"] = "[]"  # asi lo guarda la copia de verdad (scripts/orderflow_repone.py)
    pasadas(corre, r)
    await quita(conn, copia)
    pasadas(corre, r)
    n = {t: await conn.fetchval(f"SELECT count(*) FROM {t} WHERE ts < $1", hora + t79.H1) for t in TABLAS}
    ult = {t: len(re79.lineas(r, t, hora, len(t79.de(r, t, hora)))) for t in TABLAS}
    assert ult == n and n["orderflow_cobertura"] == 59 and await conn.fetchval(otra, hora + t79.H1) == vecina
    assert await conn.fetchval("SELECT count(*) FROM orderflow_cobertura WHERE ts < $1 AND escrito > now() - interval '1 hour'", hora + t79.H1) == 1


async def test_uno_con_fila_y_otro_sin_ella_en_la_misma_hora(base):  # noqa: F811
    """El que tenia fila vuelve a lo suyo aunque sea el ultimo de la hora, que es quien habla por los que no tenian."""
    conn, _ = base
    hora = t79.dia_cerrado() + 5 * t79.H1
    await re79.hora_de(conn, hora, 8)  # el 7, el ultimo, es el corto
    await conn.execute("DELETE FROM orderflow_celda WHERE ts = $1", hora + 3 * MINUTO)
    await conn.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", hora + 3 * MINUTO)
    q = "SELECT json_object_agg(ts, (to_jsonb(c) - 'escrito') ORDER BY ts)::text FROM orderflow_cobertura c"
    antes = await conn.fetchval(q)
    copia = [await pon(conn, hora + m * MINUTO) for m in (3, 7)]
    copia[0]["celdas"] = "[]"
    async with conn.transaction():
        await of.deshace_minutos(conn, VENUE, hora.replace(hour=0), copia, [])
    assert await conn.fetchval(q) == antes
    nuevas = await conn.fetch("SELECT ts FROM orderflow_cobertura WHERE escrito > now() - interval '20 minutes'")
    assert [f["ts"] for f in nuevas] == [hora + 7 * MINUTO]


@pytest.mark.parametrize("cuando", ["podada", "podada_y_repuesta", "a_medias", "solo_celdas"])
async def test_una_hora_podada_sigue_protegida(base, tmp_path, cuando):  # noqa: F811
    """La poda se lleva los minutos de 60 s y deja el corto. Reponer ese corto despues le da un `escrito` nuevo y menos filas que su
    linea: es justo lo que la regla de siempre protege."""
    conn, schema = base
    hora = vieja()
    for h in (hora, hora + 24 * t79.H1):
        await re79.hora_de(conn, h)
    corre, r = ta.archivador(tmp_path, schema, CON_UN_DIA)
    t79.pasa(corre)
    corte = hora + (30 * MINUTO if cuando == "a_medias" else t79.H1)
    await conn.execute(PODA, corte)
    if cuando != "solo_celdas":  # entre un DELETE y el otro
        await conn.execute(PODA_COB, corte)
    await t79.asienta(conn)
    if cuando != "podada":
        copia = await pon(conn, hora + 7 * MINUTO)
        pasadas(corre, r)
        await quita(conn, copia)
    pasadas(corre, r)
    v = await versiones(conn, r, hora)
    assert v[0] == 1 and (v[1] == 1 or cuando == "solo_celdas")  # con sus 60 filas aun en la base, la cobertura si sale otra vez
    assert [len(re79.lineas(r, t, hora, n)) for t, n in zip(TABLAS, v, strict=True)] == [120, 60]


async def test_un_minuto_repuesto_en_una_hora_podada_no_abre_las_siguientes(base, tmp_path):  # noqa: F811
    """Un minuto de 60 s que puso una reposicion no prueba que la poda no haya pasado por ahi: solo lo prueba uno escrito al oirse."""
    conn, schema = base
    hora = vieja()
    for h in (hora, hora + 24 * t79.H1):
        await re79.hora_de(conn, h)
    corre, r = ta.archivador(tmp_path, schema, CON_UN_DIA)
    t79.pasa(corre)
    for q in (PODA, PODA_COB):
        await conn.execute(q, hora + 25 * t79.H1)
    await pon(conn, hora + 7 * MINUTO)
    await quita(conn, await pon(conn, hora + 24 * t79.H1 + 7 * MINUTO))
    pasadas(corre, r)
    assert await versiones(conn, r, hora + 24 * t79.H1) == (1, 1) == await versiones(conn, r, hora)


@pytest.mark.parametrize("horas,entra", [(24, True), (23, False)])
async def test_el_dia_de_distancia_de_la_poda(base, tmp_path, horas, entra):  # noqa: F811
    """Pasada una semana, la hora tiene que estar a 24 h o mas del primer minuto que la poda ha dejado."""
    conn, schema = base
    hora = vieja()
    for h in (hora - horas * t79.H1, hora):
        await re79.hora_de(conn, h)
    corre, r = ta.archivador(tmp_path, schema, CON_UN_DIA)
    t79.pasa(corre)
    copia = await pon(conn, hora + 7 * MINUTO)
    pasadas(corre, r)
    antes = await versiones(conn, r, hora)
    await quita(conn, copia)
    pasadas(corre, r)
    despues = await versiones(conn, r, hora)
    assert (despues[0] > antes[0]) == entra and despues[1] > antes[1]  # la cobertura tiene las mismas filas: entra siempre


async def test_escrito_dice_la_hora_de_deshacer_y_nada_mas_cambia(base):  # noqa: F811
    conn, _ = base
    hora = t79.dia_cerrado() + 5 * t79.H1
    await re79.hora_de(conn, hora)
    q = "SELECT json_object_agg(ts, (to_jsonb(c) - 'escrito') ORDER BY ts)::text FROM orderflow_cobertura c"
    escritos = "SELECT json_object_agg(ts, escrito ORDER BY ts)::text FROM orderflow_cobertura c WHERE ts <> $1"
    m = hora + 7 * MINUTO
    antes, otros = await conn.fetchval(q), await conn.fetchval(escritos, m)
    copia = await pon(conn, m)
    ya = await conn.fetchval("SELECT now()")
    await quita(conn, copia)
    assert await conn.fetchval(q) == antes and await conn.fetchval(escritos, m) == otros
    escrito = await conn.fetchval("SELECT escrito FROM orderflow_cobertura WHERE ts = $1", m)
    assert ya < escrito < ya + timedelta(minutes=5)

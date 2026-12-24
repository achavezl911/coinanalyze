"""CIN-1 con HUE-1: una lista sobre un hueco que HUE-1 parte o ya partio. data_gap dice siempre lo que falta y nada mas, la puerta de las 72 h
cuenta lo mismo antes y despues de reponer, y --deshace devuelve los mismos bytes, paso a paso."""
from __future__ import annotations

from datetime import timedelta

import pytest
from bolsas_falsas import sirve
from cin1r_mundo import TODAS, baja, bd, deshaz, dsn, entero, foto, guarda, mundo, poda, repon, suma  # noqa: F401 -- fixtures
from test_orderflow_repone_pg import MIN, M, R, V
from test_puerta72_postgres import _en_directo

from app.datos import data_gap

AHORA = M + timedelta(days=40)
HORA = [M + i * MIN for i in range(60)]
CRUDO = tuple(t for t in TODAS if t not in ("orderflow_hora_hecha", "orderflow_minuto_hecha"))    # con celdas, el servicio vuelve a sumar la hora


def en(*i: int) -> list:
    return [M + x * MIN for x in i]


async def abiertos(bd) -> set[int]:  # noqa: F811
    fs = await bd.fetch("SELECT * FROM data_gap WHERE status = 'unrecoverable'")
    assert sum(len(R.minutos_de(f)) for f in fs) == len({m for f in fs for m in R.minutos_de(f)})                 # ninguno dos veces
    return {round((m - M) / MIN) for f in fs for m in R.minutos_de(f)}


async def oida(bd, bolsas, cortos: dict[int, tuple[int, int]], podada: bool) -> None:  # noqa: F811
    """La hora M: de cada minuto de `cortos`, sus primeras operaciones y los segundos que dice. Sumada y, si acaso, podada."""
    bolsas.pon(V, "BTC", [x for t in HORA for x in entero("BTC", t)])
    for i, t in enumerate(HORA):
        n, seg = cortos.get(i, (4, 60))
        await guarda(bd, V, "BTC", t, entero("BTC", t)[:n], seg)
    await suma(bd, [M])
    if podada:
        await poda(bd, M + 60 * MIN)


@pytest.fixture
def bolsas(monkeypatch):
    with sirve(monkeypatch) as b:
        yield b


async def corte(bd, desde: int, hasta: int, repuestos: int = 0) -> int:  # noqa: F811
    """El hueco de un corte en directo: 43 s oidos del primer minuto y nada de los demas."""
    await data_gap.declara_hueco(bd, "orderflow", V, "spot", "BTC", "disconnect", M + desde * MIN, M + hasta * MIN,
                                 f"orderflow: minuto con 43 s de 60 cubiertos por la conexion de {V}", "orderflow_sin_cobertura")
    if repuestos:                                                              # lo que dejaba la herramienta antes de HUE-1: entero y abierto
        await bd.execute("UPDATE data_gap SET recovery_metadata = recovery_metadata || jsonb_build_object('repone', jsonb_build_object("
                         "'fuente', 'la de antes', 'minutos', $2::int, 'repuestos', $3::int)) WHERE start_ts = $1", M + desde * MIN, hasta - desde,
                         repuestos)
    return await bd.fetchval("SELECT id FROM data_gap WHERE start_ts = $1", M + desde * MIN)


def cortado(desde: int, hasta: int) -> dict[int, tuple[int, int]]:
    return {desde: (1, 43), **dict.fromkeys(range(desde + 1, hasta), (0, 0))}


@pytest.mark.parametrize("podada", [False, True])
@pytest.mark.parametrize(("lista", "quedan"), [((12, 13), {10, 11, 14}), ((10,), {11, 12, 13, 14}), ((14, 30), {10, 11, 12, 13}), ((10, 12, 14), {11, 13}),
                                               (range(10, 15), set())])
async def test_una_lista_que_coge_parte_de_un_hueco_lo_deja_en_lo_que_falta(mundo, bolsas, tmp_path, lista, quedan, podada):  # noqa: F811
    await oida(mundo, bolsas, cortado(10, 15), podada)
    gid, otro = await corte(mundo, 10, 15), await corte(mundo, 20, 22, repuestos=2)       # el otro ya no debe nada y sigue abierto: no es de la lista
    tablas = TODAS if podada else CRUDO
    antes, suyo = await foto(mundo, tablas), await mundo.fetchval("SELECT x::text FROM data_gap x WHERE id = $1", otro)
    vivo, pedidos = None if podada else await _en_directo(mundo, 60), len({*lista} - {30})
    assert podada or vivo[0] == {10: 17, 11: 60, 12: 60, 13: 60, 14: 60, 20: 17, 21: 60}
    inf, texto = await repon(mundo, R.Red(1), {V: en(*lista)}, AHORA, escribe=False)
    assert await foto(mundo, tablas) == antes and inf["cuenta"]["por_escribir"] == pedidos, texto
    inf, texto = await repon(mundo, R.Red(1), {V: en(*lista)}, AHORA, carpeta=tmp_path)
    assert inf["cuenta"]["hechos"] == pedidos and R.codigo(inf) == 0, texto
    assert await abiertos(mundo) == quedan | {20, 21}
    assert await mundo.fetchval("SELECT x::text FROM data_gap x WHERE id = $1", otro) == suyo                      # ni se cierra
    assert (await mundo.fetchval("SELECT status FROM data_gap WHERE id = $1", gid) == "recovered") == (not quedan)
    assert podada or await _en_directo(mundo, 60) == vivo
    await deshaz(mundo, tmp_path)
    assert await foto(mundo, tablas) == antes


@pytest.mark.parametrize(("como", "podada"), [("parte", False), ("lista", False), ("lista", True)])
async def test_un_hueco_ya_partido_y_los_minutos_cortos_que_le_siguen(mundo, bolsas, tmp_path, como, podada):  # noqa: F811
    """El de Coinbase: un corte repuesto a medias (12, 14 y 15), antes de HUE-1 (y lo parte --parte) o por una lista. Despues otra lista baja los que
    decian 60 s sin tenerlos (20 a 22, que alargan su ultimo trozo, y 30), por su total si ya no hay celdas; y se reponen en dos veces."""
    ya = dict.fromkeys((12, 14, 15), (4, 60)) if como == "parte" else {}
    await oida(mundo, bolsas, {**cortado(10, 20), **ya, **dict.fromkeys((20, 21, 22, 30), (3, 60))}, podada)
    await corte(mundo, 10, 20, repuestos=len(ya))
    tablas, fotos, partido = TODAS if podada else CRUDO, {}, {10, 11, 13, 16, 17, 18, 19}

    async def paso(nombre: str):
        fotos[nombre] = await foto(mundo, tablas)
        (tmp_path / nombre).mkdir()
        return tmp_path / nombre

    async def puerta() -> dict[int, int]:
        return {} if podada else (await _en_directo(mundo, 60))[0]           # la puerta mira tres dias: ahi no hay nada podado
    vivo, carpeta = await puerta(), await paso("parte")
    if ya:
        assert (await R.parte(mundo, [V], escribe=True, copias=carpeta, log=lambda _: None))["partidas"] == 1
    else:
        await repon(mundo, R.Red(1), {V: en(12, 14, 15)}, AHORA, carpeta=carpeta)
    assert await abiertos(mundo) == partido and await puerta() == vivo
    cuenta, texto = await baja(mundo, R.Red(1), {V: en(12, 20, 21, 22, 30)}, AHORA, carpeta=await paso("baja"))
    assert (cuenta["cortos"], cuenta["bajados"], cuenta["fallidos"]) == (4, 4, 0) and texto.count("juzgado por su total") == 4 * podada, texto
    assert await abiertos(mundo) == partido | {20, 21, 22, 30}
    vivo = await puerta()
    assert podada or [vivo[i] for i in (10, 11, 12, 20, 21, 22, 30)] == [17, 60, 60, 15, 15, 15, 15]
    for nombre, lista, quedan in (("una", (13, 21, 30), {10, 11, 16, 17, 18, 19, 20, 22}), ("otra", range(10, 23), set())):
        inf, texto = await repon(mundo, R.Red(1), {V: en(*lista)}, AHORA, carpeta=await paso(nombre))
        assert R.codigo(inf) == 0 and await abiertos(mundo) == quedan, texto
        # los segundos que faltaron solo los guarda el primer minuto de cada fila: los otros, ya repuestos, cuentan enteros (de mas, nunca de menos)
        assert await puerta() == {i: 60 if i in (20, 21, 22) and i not in quedan else s for i, s in vivo.items()}
    assert not podada or {f["n"] for f in await mundo.fetch("SELECT compras + ventas AS n FROM orderflow_minuto")} == {4}
    for nombre in ("otra", "una", "baja", "parte"):
        await deshaz(mundo, tmp_path / nombre)
        assert await foto(mundo, tablas) == fotos[nombre], nombre

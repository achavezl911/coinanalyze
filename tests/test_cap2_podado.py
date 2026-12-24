"""CAP-2 (CIN1-N7) · un hueco repuesto por partes, con la poda de verdad en medio. A los 30 dias se van las filas de 60 s de los minutos
repuestos; reponer otro minuto del mismo hueco no los vuelve a dar por perdidos. Postgres de verdad, la bolsa falsa de CIN1-R y la poda del
servicio (_poda_vuelta)."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from cin1r_mundo import bd, dsn, entero, guarda, mundo, repon, suma  # noqa: F401 -- fixtures
from test_cin1r_total import AHORA, HORA, V, bolsas  # noqa: F401 -- fixtures
from test_lr2_copia import copias, deshace, todo
from test_orderflow_repone_pg import MIN, M, R, hueco

from app import orderflow as OF

A, N = 10, 6                                       # el hueco: seis minutos desde el :10
SUYOS = [M + (A + i) * MIN for i in range(N)]


async def poda(bd) -> None:  # noqa: F811
    """La vuelta entera de la retencion, con el reloj y los plazos de siempre: M es de hace mas de 30 dias."""
    await OF._poda_vuelta(bd, None, OF.get_settings())
    for tabla in ("orderflow_celda WHERE true", "orderflow_cobertura WHERE segundos = 60"):
        assert not await bd.fetchval(f"SELECT count(*) FROM {tabla} AND ts < $1", M + 60 * MIN)


@pytest.fixture
async def hora(mundo, bolsas):  # noqa: F811
    """Una hora oida entera menos el hueco; el :12, ademas, sin una sola operacion en la bolsa."""
    dia = M.date()                                                                     # el servicio poda las hijas de cada dia
    await mundo.execute(f"CREATE TABLE IF NOT EXISTS orderflow_celda_p{dia:%Y%m%d} PARTITION OF orderflow_celda "
                        f"FOR VALUES FROM ('{dia}T00:00Z') TO ('{dia + timedelta(days=1)}T00:00Z')")
    ops = {t: [] if t == SUYOS[2] else entero("BTC", t) for t in HORA}
    bolsas.pon(V, "BTC", [x for t in HORA for x in ops[t]])
    for t in HORA:
        await guarda(mundo, V, "BTC", t, [] if t in SUYOS else ops[t], 20 if t in SUYOS else 60)
    await hueco(mundo, V, SUYOS[0], SUYOS[-1] + MIN)
    yield mundo


async def huecos(bd) -> list[tuple[int, int, str]]:  # noqa: F811
    return [(round((f["start_ts"] - SUYOS[0]) / MIN), round((f["end_ts"] - SUYOS[0]) / MIN), f["status"])
            for f in await bd.fetch("SELECT * FROM data_gap WHERE feed = 'orderflow' ORDER BY start_ts, end_ts")]


async def pon(bd, cuales, carpeta=None) -> None:  # noqa: F811
    inf, dice = await repon(bd, R.Red(), {V: [SUYOS[i] for i in cuales]}, AHORA, carpeta=carpeta)
    assert len(inf["minutos"]) == len(cuales), dice


ABIERTO, HECHO = "unrecoverable", "recovered"


@pytest.mark.parametrize(("primero", "luego", "queda"), [
    pytest.param([0, 1, 2], [4], [(0, 3, HECHO), (3, 4, ABIERTO), (4, 5, HECHO), (5, 6, ABIERTO)], id="otro suelto"),
    pytest.param([0, 1, 2], [3], [(0, 4, HECHO), (4, 6, ABIERTO)], id="el de al lado"),
    pytest.param([2, 3], [0], [(0, 1, HECHO), (1, 2, ABIERTO), (2, 4, HECHO), (4, 6, ABIERTO)], id="el primero"),
    pytest.param([5], [0], [(0, 1, HECHO), (1, 5, ABIERTO), (5, 6, HECHO)], id="el ultimo ya estaba"),
    pytest.param([1, 2, 3, 4, 5], [0], [(0, 6, HECHO)], id="el que faltaba"),
])
@pytest.mark.parametrize("podado", [True, False])
async def test_a_medias_podado_y_repuesto_otra_vez(hora, primero, luego, queda, podado):
    """Con la poda y sin ella acaba igual: lo repuesto sigue repuesto, con sus operaciones, y lo que falta es lo que falta."""
    await suma(hora, [M])
    await pon(hora, primero)
    if podado:
        await suma(hora, [M])
        await poda(hora)
    await pon(hora, luego)
    assert await huecos(hora) == queda
    k = {round((f["start_ts"] - SUYOS[0]) / MIN): json.loads(f["recovery_metadata"])["repone"] for f in
         await hora.fetch("SELECT * FROM data_gap WHERE feed = 'orderflow' AND status = 'recovered'")}
    for a, b, estado in queda:
        if estado == HECHO:
            assert (k[a]["minutos"], k[a]["repuestos"]) == (b - a, b - a)
            assert k[a]["operaciones"] == sum(0 if i == 2 else 4 for i in range(a, b))         # el :12 no tuvo ninguna, y se sabe


async def test_tres_veces_con_su_poda_cada_vez(hora):
    await suma(hora, [M])
    for i in (4, 1, 5):
        await pon(hora, [i])
        await suma(hora, [M]) if i == 4 else None
        await poda(hora)
    assert await huecos(hora) == [(0, 1, ABIERTO), (1, 2, HECHO), (2, 4, ABIERTO), (4, 6, HECHO)]
    with pytest.raises(AssertionError, match="no estan por reponer"):                          # repetida: no hay nada que hacer
        await pon(hora, [1])
    assert await huecos(hora) == [(0, 1, ABIERTO), (1, 2, HECHO), (2, 4, ABIERTO), (4, 6, HECHO)]


async def test_deshacer_la_segunda_no_abre_la_primera(hora, tmp_path):
    """La copia de la segunda corrida ya tiene la primera podada: --deshace devuelve los mismos bytes."""
    await suma(hora, [M])
    await pon(hora, [0, 1, 2])
    await suma(hora, [M])
    await poda(hora)
    antes = await todo(hora)
    for luego in ([4], [3, 4, 5]):                                                             # a medias, y acabandolo
        carpeta = tmp_path / str(len(luego))
        carpeta.mkdir()
        await pon(hora, luego, carpeta)
        assert await todo(hora) != antes
        for c in copias(carpeta):
            await deshace(hora, c)
        assert await todo(hora) == antes


async def test_deshacer_un_podado_no_lo_deja_por_repuesto(hora, tmp_path):
    """El minuto que se deshace tampoco tiene fila de 60 s: su trozo dice que se repuso, y ya no es verdad."""
    await suma(hora, [M])
    await hora.execute("DELETE FROM orderflow_cobertura WHERE ts = ANY($1::timestamptz[])", SUYOS)          # nadie llego a escribirlos
    await poda(hora)
    for i in (0, 4):
        (tmp_path / str(i)).mkdir()
        await pon(hora, [i], tmp_path / str(i))
        await poda(hora)
    for i, queda in ((4, [(0, 1, HECHO), (1, 6, ABIERTO)]), (0, [(0, 6, ABIERTO)])):
        await deshace(hora, copias(tmp_path / str(i))[0])
        assert await huecos(hora) == queda


async def test_uno_que_bajo_despues_de_reponerse_no_se_cree(hora):
    """Una fila de menos de 60 s no la borra la poda: manda sobre lo que diga data_gap. Borde: 59."""
    await suma(hora, [M])
    await pon(hora, [0, 1, 2])
    await hora.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE ts = $1", SUYOS[1])
    await suma(hora, [M])
    await poda(hora)
    await pon(hora, [4])
    assert await huecos(hora) == [(0, 1, HECHO), (1, 2, ABIERTO), (2, 3, HECHO), (3, 4, ABIERTO), (4, 5, HECHO), (5, 6, ABIERTO)]


async def test_sin_su_total_no_se_inventa_la_cuenta(hora):
    """Pasados tambien los 400 dias del total, el minuto sigue repuesto, pero de sus operaciones no se dice ninguna cifra."""
    await suma(hora, [M])
    await pon(hora, [0, 1])
    await suma(hora, [M])
    await poda(hora)
    g = next(g for g in R._enteras(await hora.fetch("SELECT *, exchange AS venue FROM data_gap WHERE feed = 'orderflow' ORDER BY id")))
    k, _ = await R._cuenta(hora, g)
    assert (k["repuestos"], k["operaciones"]) == (2, 8)
    await hora.execute("DELETE FROM orderflow_minuto")
    await hora.execute("DELETE FROM orderflow_minuto_hecha")
    k, _ = await R._cuenta(hora, g)
    assert k["repuestos"] == 2 and "operaciones" not in k


async def test_parte_no_se_deshace_si_la_poda_paso(hora, tmp_path):
    """--parte y despues la poda: la fila sin partir diria perdidos unos minutos repuestos que ya no tienen otra prueba. Como hasta ahora, no."""
    await hora.execute("UPDATE orderflow_cobertura SET segundos = 60 WHERE ts = ANY($1::timestamptz[])", SUYOS[:2])
    await R.parte(hora, [V], escribe=True, copias=tmp_path, log=lambda _: None)
    assert await huecos(hora) == [(0, 2, HECHO), (2, 6, ABIERTO)]
    await suma(hora, [M])
    await poda(hora)
    with pytest.raises(R.NoDeshace):
        await deshace(hora, copias(tmp_path)[0])
    assert await huecos(hora) == [(0, 2, HECHO), (2, 6, ABIERTO)]

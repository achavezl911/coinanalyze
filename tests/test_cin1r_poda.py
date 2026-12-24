"""CIN1-R · la poda de la retencion pasa entre la copia y la escritura: los totales de la hora (400 dias) quedan byte a byte como estaban, y la salida
dice que se hizo. Postgres de verdad; poda el servicio (apply_temporal_retention) desde otra conexion, ya confirmada cuando la orden sigue."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import asyncpg
import pytest
from cin1r_mundo import TOTALES, B, baja, bd, deshaz, dsn, entero, foto, mundo, repon, totales  # noqa: F401 -- fixtures
from test_cin1r_total import AHORA, TODO, C, V, bolsas, como_entera, escena, segundos  # noqa: F401 -- fixtures
from test_orderflow import _Pool
from test_orderflow_repone_pg import M, R

from app import orderflow as OF
from app import orderflow_poda as OP
from app.partitioning import apply_temporal_retention

OIDAS = [pytest.param(0, id="sin nada guardado"), pytest.param(2, id="con dos de sus cuatro operaciones")]


@pytest.fixture
async def poda(mundo, dsn):  # noqa: F811
    """La vuelta de la retencion, con el corte en el final de la hora: las celdas y, si toca, las filas de 60 s. Devuelve como queda todo."""
    dia = M.date()                                                                     # el servicio poda las hijas de cada dia
    await mundo.execute(f"CREATE TABLE IF NOT EXISTS orderflow_celda_p{dia:%Y%m%d} PARTITION OF orderflow_celda "
                        f"FOR VALUES FROM ('{dia}T00:00Z') TO ('{dia + timedelta(days=1)}T00:00Z')")
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    horas = (datetime.now(UTC) - TODO) // timedelta(hours=1)

    async def pasa(filas: bool = True) -> dict:
        assert not otra.is_in_transaction()
        r = await apply_temporal_retention(otra, "orderflow_celda", horas)
        assert r.completa and not await mundo.fetchval("SELECT count(*) FROM orderflow_celda")
        if filas:
            await otra.execute("DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < $1", TODO)
        return await foto(mundo)
    yield pasa
    await otra.close()


def en_medio(monkeypatch, donde, nombre: str, antes: bool, pasa) -> list[dict]:
    """La poda, una vez: justo antes o justo despues de esa funcion. Lo que queda tras ella."""
    de_siempre, visto = getattr(donde, nombre), []

    async def con_poda(*a, **k):
        if antes and not visto:
            visto.append(await pasa())
        out = await de_siempre(*a, **k)
        if not antes and not visto:
            visto.append(await pasa())
        return out
    monkeypatch.setattr(donde, nombre, con_poda)
    return visto


async def el_servicio_suma(bd) -> None:  # noqa: F811
    """Su vuelta siguiente: rehace desde las celdas cada hora sin marca desde la primera celda, que en una podada es borrar sus totales."""
    for suma in (OF.suma_horas, OF.suma_minutos):
        await suma(_Pool(bd), None, 50, ahora=TODO + timedelta(minutes=30))


@pytest.mark.parametrize("oidas", OIDAS)
@pytest.mark.parametrize(("nombre", "antes"), [pytest.param("_copia", False, id="nada mas hacer la copia"),
                                               pytest.param("_escribe_minuto", True, id="justo antes de escribir")])
async def test_reponer_una_lista_con_la_poda_en_medio(mundo, bolsas, poda, tmp_path, monkeypatch, nombre, antes, oidas):  # noqa: F811
    """El minuto no se escribe y se dice. La corrida siguiente ya lo repone por su total, y se deshace."""
    entera = await como_entera(mundo)
    await escena(mundo, bolsas, {C: entero("BTC", C)[:oidas]}, hasta=M)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA)
    assert cuenta["bajados"] == 1 and not await OP.hora_podada(mundo, "BTC", C), texto
    una, otra = tmp_path / "a", tmp_path / "b"
    una.mkdir()
    otra.mkdir()
    assert await mundo.fetchval("SELECT count(*) FROM orderflow_celda WHERE ts <> $1", C) and oidas == 2 * await mundo.fetchval(
        "SELECT count(*) FROM orderflow_minuto WHERE ts = $1", C)
    totales_, visto = await foto(mundo, TOTALES), en_medio(monkeypatch, R, nombre, antes, poda)
    inf, texto = await repon(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=una)
    assert len(visto) == 1 and await OP.hora_podada(mundo, "BTC", C)
    assert inf["cuenta"]["hechos"] == 0 and inf["cuenta"]["pendientes"] == 1 and R.codigo(inf) == 2, texto
    assert f"{C:%Y-%m-%dT%H:%M}" in texto and "ha cambiado despues de la copia" in texto, texto
    assert await foto(mundo) == visto[0] and await foto(mundo, TOTALES) == totales_, texto
    await el_servicio_suma(mundo)
    assert await foto(mundo, ("orderflow_minuto", "orderflow_celda_hora")) == {t: totales_[t] for t in ("orderflow_minuto", "orderflow_celda_hora")}
    antes_ = await foto(mundo)
    inf, texto = await repon(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=otra)
    assert inf["cuenta"]["hechos"] == 1 and R.codigo(inf) == 0 and await totales(mundo) == entera, texto
    await deshaz(mundo, otra)
    assert await foto(mundo) == antes_


@pytest.mark.parametrize("oidas", OIDAS)
@pytest.mark.parametrize("filas", [pytest.param(True, id="celdas y filas de 60 s"), pytest.param(False, id="solo las celdas")])
@pytest.mark.parametrize("con_fila", [pytest.param(True, id="con fila"), pytest.param(False, id="sin fila")])
@pytest.mark.parametrize(("donde", "nombre", "antes"), [pytest.param(R, "_copia", False, id="nada mas hacer la copia"),
                                                        pytest.param(B, "_escribe", True, id="justo antes de escribir")])
async def test_bajar_una_lista_con_la_poda_en_medio(mundo, bolsas, poda, tmp_path, monkeypatch, donde, nombre, antes, con_fila, filas, oidas):  # noqa: F811
    """Bajar no toca un total. Si la poda se llevo su fila de 60 s, no se toca y se dice (la corrida siguiente lo juzga por su total); si no,
    se baja con lo que decian sus celdas. Y se repone, ya podado, hasta los totales de haberlo oido entero."""
    entera = await como_entera(mundo)
    await escena(mundo, bolsas, {C: entero("BTC", C)[:oidas]}, hasta=M, sin_fila=() if con_fila else (C,))
    totales_, visto = await foto(mundo, TOTALES), en_medio(monkeypatch, donde, nombre, antes, lambda: poda(filas))
    una, otra = tmp_path / "a", tmp_path / "b"
    una.mkdir()
    otra.mkdir()
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=una)
    assert len(visto) == 1 and await foto(mundo, TOTALES) == totales_, texto
    linea = f"bybit_spot BTC {C:%Y-%m-%dT%H:%MZ}: "
    if con_fila and filas:
        assert cuenta["bajados"] == 0 and linea + "no se toca: cambio entre tanto" in texto and await foto(mundo) == visto[0], texto
        cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=otra)
        assert "juzgado por su total" in texto, texto
    assert cuenta["bajados"] == 1 and linea + "bajado y declarado" in texto, texto
    assert f": CORTO, {(await segundos(mundo))[C]} s y no 60" in texto and await foto(mundo, TOTALES) == totales_, texto
    for carpeta in (otra, una):
        await deshaz(mundo, carpeta)
    assert await foto(mundo, TOTALES) == totales_                 # y las celdas de ese minuto, que su copia tenia, hasta la poda siguiente
    await el_servicio_suma(mundo)
    await mundo.execute("DELETE FROM orderflow_minuto_hecha WHERE ts <> $1 OR symbol <> 'BTC'", M)              # las horas vacias que esa vuelta marca
    assert await poda(filas) == visto[0]
    await baja(mundo, R.Red(1), {V: [C]}, AHORA)
    inf, texto = await repon(mundo, R.Red(1), {V: [C]}, AHORA)
    assert inf["cuenta"]["hechos"] == 1 and await totales(mundo) == entera, texto

"""CAP-10 · d (CERT1-N1): la tasa base se cuenta una vez por hora fuera de la peticion y se sirve con su hora; las cifras, las de siempre.

La siembra y la conexion son las de tests/test_l8_estado_dashboard.py; PostgreSQL de verdad."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from test_l8_estado_dashboard import BTC, SENALES, _daily, _hoy, conn  # noqa: F401

from app.rutas import comun, contexto

ESPERA = {"available": False,
          "motivo": "sin dato: la tasa base se calcula una vez por hora y la primera cuenta desde el arranque aun no ha acabado"}


def _pool(c):
    @asynccontextmanager
    async def adquirir():
        yield c
    return SimpleNamespace(acquire=adquirir)


async def _pide(c) -> dict:
    comun._PERSISTENCIA_CACHE.clear()
    app = FastAPI()
    app.include_router(contexto.router)
    app.state.pool = _pool(c)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://cap10") as cli:
        r = await cli.get("/api/dashboard/state", params={"symbol": "BTC"})
    assert r.status_code == 200, r.text
    return r.json()["signal_base_rate"]


@pytest.fixture
async def c(conn, monkeypatch):  # noqa: F811
    monkeypatch.setattr(contexto, "_BASE_RATE_FALLO", {}, raising=False)
    hoy = await _hoy(conn)
    await _daily(conn, hoy - timedelta(days=90), hoy)
    await conn.execute(SENALES)
    return conn


async def test_d_ninguna_peticion_corre_la_cuenta(c, monkeypatch):
    """En la base la corre la primera de cada 5 minutos, y con la cache fria tardaba mas de los 20 s que tiene."""
    veces, cuenta = [], contexto.signal_base_rate

    async def cuenta_veces(conexion, symbol):
        veces.append(symbol)
        return await cuenta(conexion, symbol)
    monkeypatch.setattr(contexto, "signal_base_rate", cuenta_veces)
    primera = await _pide(c)
    assert veces == [] and primera == ESPERA
    assert await contexto.calcula_tasa_base(_pool(c), BTC) and veces == [BTC]
    assert (await _pide(c))["available"] and (await _pide(c))["available"] and veces == [BTC]


async def test_d_las_cifras_son_las_de_la_cuenta_y_el_texto_dice_su_hora(c):
    """El reloj de la prueba esta parado: la cuenta de ahora y la servida son del mismo instante."""
    assert await contexto.calcula_tasa_base(_pool(c), BTC)
    directa, servida = await contexto.signal_base_rate(c, BTC), await _pide(c)
    hora = f" · calculado el {directa['as_of'][:10]} {directa['as_of'][11:16]} UTC"
    assert servida == {**directa, "lectura": directa["lectura"] + hora} and directa["available"]
    # la tarjeta (static/js/07-decision-y-ciclos.js, reglaTasaBase y origenTasaBase) y K95 leen lo mismo de ese texto
    for forma in (r" · regla ([\w-]+), aun sin| · regla ([\w.-]+) desde el ", r"resultado version (\d+)", r"(?:^|\s)(\d+) sin libro valido de Binance"):
        assert re.search(forma, servida["lectura"])[0] == re.search(forma, directa["lectura"])[0]
    assert contexto._BASE_RATE_CACHE[BTC] == directa  # servir no cambia lo guardado: la hora no se pega dos veces
    assert await _pide(c) == servida


async def test_d_pocos_casos_tambien_lleva_su_hora_en_los_dos_textos(c, monkeypatch):
    monkeypatch.setattr(contexto, "BASE_RATE_MIN_BLOQUES", 10**6)
    assert await contexto.calcula_tasa_base(_pool(c), BTC)
    r = await _pide(c)
    assert not r["available"] and r["lectura"] == r["motivo"] and r["motivo"].count(" · calculado el ") == 1


async def test_d_si_la_cuenta_falla_queda_la_anterior_con_su_hora_y_se_dice(c, monkeypatch, caplog):
    assert await contexto.calcula_tasa_base(_pool(c), BTC)
    buena = await _pide(c)
    with monkeypatch.context() as m:
        m.setattr(contexto, "BASE_RATE_SQL", "SELECT $1::text, $2::timestamptz, $3::timestamptz, 1/($4::int - $4)")
        assert not await contexto.calcula_tasa_base(_pool(c), BTC)
    assert await _pide(c) == {**buena, "lectura": buena["lectura"] + "; la ultima cuenta fallo (DivisionByZeroError)"}
    assert "signal_base_rate_failed symbol=BTCUSDT_PERP.A error=DivisionByZeroError" in caplog.text
    contexto._BASE_RATE_CACHE.clear()  # y sin ninguna anterior no hay cifras, sino por que
    assert await _pide(c) == {"available": False, "motivo": "sin dato: la consulta fallo (DivisionByZeroError)"}
    assert await contexto.calcula_tasa_base(_pool(c), BTC) and await _pide(c) == buena


async def test_d_la_cuenta_tiene_su_plazo_y_lo_deja_como_estaba(c, monkeypatch):
    visto = []

    async def mira(conexion, _s):
        visto.append(await conexion.fetchval("SHOW statement_timeout"))
        return {"as_of": "2026-12-25T10:00:00+00:00"}
    monkeypatch.setattr(contexto, "signal_base_rate", mira)
    assert await contexto.calcula_tasa_base(_pool(c), BTC) and visto == ["2min"]


async def test_d_una_vez_por_hora_cada_simbolo_y_la_que_falla_a_los_cinco_minutos(monkeypatch):
    """Con un reloj de mentira: al arrancar, los tres seguidos; despues, cada uno a la hora de acabar el suyo."""
    reloj, cuentas = [1000.0], []

    class Basta(Exception):
        pass

    async def calcula(_pool, simbolo):
        cuentas.append((round(reloj[0] - 1000), simbolo[:3]))
        reloj[0] += 10
        return not (simbolo.startswith("SOL") and len(cuentas) <= 3)

    async def duerme(s):
        assert s > 0
        reloj[0] += s
        if reloj[0] > 1000 + 3650:
            raise Basta
    monkeypatch.setattr(contexto, "calcula_tasa_base", calcula)
    monkeypatch.setattr(contexto, "time", SimpleNamespace(monotonic=lambda: reloj[0]))
    monkeypatch.setattr(contexto, "asyncio", SimpleNamespace(sleep=duerme))
    with pytest.raises(Basta):
        await contexto.vigila_tasa_base(None)
    assert cuentas == [(0, "BTC"), (10, "ETH"), (20, "SOL"), (330, "SOL"), (3610, "BTC"), (3620, "ETH")]


async def test_d_la_api_la_arranca_y_la_para(monkeypatch):
    """app/api.py: la tarea nace con el servicio y su cierre la cancela con las otras."""
    import asyncio

    import app.api as api
    vivas, paradas = [], []

    async def vigila(pool):
        vivas.append(pool)
        try:
            await asyncio.Event().wait()
        finally:
            paradas.append(1)

    async def nada(*_a, **_k):
        return None

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield None

        close = nada
    pool = Pool()

    async def crea(*_a, **_k):
        return pool
    monkeypatch.setattr(api, "create_pool", crea)
    monkeypatch.setattr(api, "heartbeat", nada)
    monkeypatch.setattr(api, "_asienta_resultados", nada)
    monkeypatch.setattr(api.rutas_marcadas, "vigila", nada)
    monkeypatch.setattr(contexto, "vigila_tasa_base", vigila, raising=False)
    async with api.lifespan(FastAPI()):
        await asyncio.sleep(0.01)
        assert vivas == [pool] and not paradas
    assert paradas == [1]

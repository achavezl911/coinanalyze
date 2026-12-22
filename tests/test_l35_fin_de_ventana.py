"""L35 (Z4-23) · con el fin abierto, el fin se fija UNA vez, antes de la primera consulta, y ese mismo instante va a la
productora y a la ventana declarada.

Las rutas que aceptan desde/hasta (ventana_pedida) son cuatro: /api/delta-profile, /api/zone/analysis y
/api/flow/spot-vs-perp declaran con declara_ventana, y /api/rango/estructura fija y echa el suyo en app/rango.py.
La prueba es la promesa de la nota: repetir la peticion CERRADA en el instante declarado da la misma respuesta. El
reloj cruza un borde de vela entre la peticion y la respuesta: con dos lecturas del reloj, la vela que cierra
en el borde queda fuera de la respuesta abierta y dentro de la repetida.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest

from app import delta_profile, rango, scalp_logic
from app.rutas import comun, contexto, estructura

PERP, SPOT = "BTCUSDT_PERP.A", "BTCUSD.A"
UN = timedelta(microseconds=1)
BORDES = {"5min": datetime(2026, 12, 11, 12, 5, tzinfo=UTC), "4h": datetime(2026, 12, 11, 12, tzinfo=UTC),
          "dia": datetime(2026, 12, 11, tzinfo=UTC)}
PASO = {"5min": timedelta(minutes=5), "4hour": timedelta(hours=4), "daily": timedelta(days=1),
        "1min": timedelta(minutes=1)}
VELAS = 60
# caso: (ruta, vela que sirve, llamada)
RUTAS = {
    "delta-profile 5min": ("5min", lambda p, d, h: estructura.delta_profile_endpoint(p, "BTC", "5min", 90, None, d, h)),
    "delta-profile 4hour": ("4hour", lambda p, d, h: estructura.delta_profile_endpoint(p, "BTC", "4hour", 90, None, d, h)),
    "zone/analysis": ("4hour", lambda p, d, h: estructura.zone_analysis_endpoint(p, "BTC", 90.0, 110.0, 365, d, h)),
    "spot-vs-perp 4hour": ("4hour", lambda p, d, h: contexto.flow_spot_vs_perp(p, "BTC", "4hour", 90, d, h)),
    "spot-vs-perp daily": ("daily", lambda p, d, h: contexto.flow_spot_vs_perp(p, "BTC", "daily", 90, d, h)),
    "rango/estructura": ("1min", lambda p, d, h: estructura.rango_estructura(p, "BTC", d, h)),
}


class _EsDatetime(type):
    def __instancecheck__(cls, objeto):
        return isinstance(objeto, datetime)


class Reloj(datetime, metaclass=_EsDatetime):
    instante: datetime
    lecturas = 0

    @classmethod
    def now(cls, tz=None):
        Reloj.lecturas += 1
        return Reloj.instante.astimezone(tz)


class Conexion:
    """La conexion de verdad; el reloj avanza al conseguirla y, al volver de la PRIMERA consulta, ya marca `despues`."""

    def __init__(self, conn, despues):
        self._conn, self._despues, self.fines = conn, despues, []

    def __getattr__(self, nombre):
        metodo = getattr(self._conn, nombre)
        if nombre not in ("fetch", "fetchrow", "fetchval"):
            return metodo

        async def consulta(sql, *args, **kw):
            fechas = [a for a in args if isinstance(a, datetime)]
            self.fines += [max(fechas)] if fechas else []
            r = await metodo(sql, *args, **kw)
            Reloj.instante = self._despues
            return r

        return consulta


def _peticion(conn):
    @asynccontextmanager
    async def adquirir():
        if isinstance(conn, Conexion):  # la espera de la conexion tambien mueve el reloj
            Reloj.instante += (conn._despues - Reloj.instante) / 2
        yield conn

    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=SimpleNamespace(acquire=adquirir))),
                           query_params={})


@pytest.fixture
def reloj(monkeypatch):
    for modulo in (comun, contexto, estructura, delta_profile, scalp_logic, rango):
        monkeypatch.setattr(modulo, "datetime", Reloj)
    monkeypatch.setattr(Reloj, "lecturas", 0)
    return Reloj


@asynccontextmanager
async def base(borde: datetime):
    """VELAS velas seguidas de cada intervalo y simbolo; la ultima cierra exactamente en `borde`. De 4hour y daily, ademas
    la que abre en `borde`: es la que dice que la anterior se guardo despues de cerrar (L39-P, app/datos/ohlcv.py)."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL no configurada")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tr = conn.transaction()
    await tr.start()
    try:
        await conn.execute("DELETE FROM ohlcv")
        await conn.executemany(
            "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
            " VALUES($1,$2,$3,100,$4,99,100,10,$5,10,5)",
            [(borde - k * paso, s, i, 101.0 + k % 7, 4.0 + k % 3)
             for i, paso in PASO.items() for s in (PERP, SPOT) for k in range(0 if i in ("4hour", "daily") else 1, VELAS + 1)])
        yield conn
    finally:
        await tr.rollback()
        await conn.close()


async def _pide(conn, caso, desde, hasta, antes, despues):
    Reloj.instante = antes
    con = Conexion(conn, despues)
    r = await RUTAS[caso][1](_peticion(con), desde.isoformat(), hasta and hasta.isoformat())
    return r, con.fines


def _ventana(r):
    """(hasta declarado, si dice que el usuario dejo el fin abierto)"""
    if "ventana_servida" in r:
        v = r["ventana_servida"]
        assert v["auditable"] is (not v["fin_abierto"])
        assert ("hay que repetir" in v["nota"].replace("\n", " ")) is v["fin_abierto"]
        return datetime.fromisoformat(v["hasta"]), v["fin_abierto"]
    return datetime.fromisoformat(r["ventana"]["hasta"]), r["fin_abierto"]


def _dato(r):
    """La respuesta sin lo que dice COMO se pidio ni cuando se contesto."""
    return {k: v for k, v in r.items() if k not in ("ventana_servida", "fin_abierto", "as_of")}


@pytest.mark.parametrize("salto", [timedelta(milliseconds=200), timedelta(seconds=30), timedelta(milliseconds=-200)],
                         ids=["200ms", "30s", "hacia_atras"])
@pytest.mark.parametrize("borde", BORDES)
@pytest.mark.parametrize("caso", RUTAS)
async def test_el_fin_declarado_es_el_corte_de_la_consulta_y_repetirlo_da_lo_mismo(caso, borde, salto, reloj):
    corte = BORDES[borde]
    antes = corte - salto / 2  # la consulta sale a un lado del borde y la respuesta al otro
    desde = corte - 50 * PASO[RUTAS[caso][0]]
    async with base(corte) as conn:
        abierta, fines = await _pide(conn, caso, desde, None, antes, antes + salto)
        hasta, abierto = _ventana(abierta)
        assert abierto is True
        # /api/rango/estructura fija el suyo ya con la conexion en la mano (app/rango.py), tambien antes de consultar, y
        # pide por la APERTURA de la ultima vela de 1 min cerrada en ese corte: el limite es el corte menos un minuto
        apertura = timedelta(minutes=1) if caso == "rango/estructura" else timedelta(0)
        assert hasta == (corte if caso == "rango/estructura" else antes)
        assert fines[0] == max(fines) == hasta - apertura
        cerrada, fines2 = await _pide(conn, caso, desde, hasta, antes + salto, antes + salto)
        assert _ventana(cerrada) == (hasta, False) and max(fines2) == hasta - apertura
        assert _dato(cerrada) == _dato(abierta)


@pytest.mark.parametrize("caso", [c for c in RUTAS if c != "rango/estructura"])  # su dato lleva dentro la ventana
async def test_borde_exacto_la_vela_entra_justo_al_cerrar(caso, reloj):
    """Un microsegundo antes del borde la vela no ha cerrado; en el borde y uno despues, si. Repetido, igual."""
    corte = BORDES["dia"]  # borde de las tres velas a la vez
    paso = PASO[RUTAS[caso][0]]
    async with base(corte) as conn:
        datos = []
        for antes in (corte - UN, corte, corte + UN, corte + UN):
            r, _ = await _pide(conn, caso, corte - 50 * paso, None, antes, antes + timedelta(hours=1))
            assert _ventana(r) == (antes, True)
            datos.append(_dato(r))
        assert datos[0] != datos[1] == datos[2] == datos[3]


@pytest.mark.parametrize("caso", [c for c in RUTAS if c != "rango/estructura"])
async def test_sin_ventana_no_se_declara_y_cerrada_no_se_lee_el_reloj(caso, reloj):
    corte = BORDES["dia"]
    async with base(corte) as conn:
        Reloj.instante = corte
        r = await RUTAS[caso][1](_peticion(conn), None, None)
        assert "ventana_servida" not in r
        reloj.lecturas = 0
        r, fines = await _pide(conn, caso, corte - timedelta(days=9), corte - timedelta(days=1), corte, corte)
        assert _ventana(r) == (corte - timedelta(days=1), False) and max(fines) == corte - timedelta(days=1)
        assert reloj.lecturas == (1 if caso == "zone/analysis" else 0)  # la de zona es el as_of de sella_respuesta


def test_fin_servido():
    a, b = BORDES["dia"], BORDES["4h"]
    assert comun.fin_servido(None, None) is None
    assert comun.fin_servido(a, b) is b
    antes = datetime.now(UTC)
    assert antes <= comun.fin_servido(a, None) <= datetime.now(UTC)


def test_declarar_una_ventana_abierta_sin_su_fin_no_inventa_uno():
    with pytest.raises(AssertionError):
        comun.declara_ventana({}, BORDES["dia"], None, None)

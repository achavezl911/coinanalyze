"""LR5 (AUD-LR3, 5) · /api/setup, /api/dashboard/state y /api/ai/context leen las filas diarias con la regla de /api/daily:
la cifra que toca un hueco no se lee."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
import test_l34_series as l34
import test_l35_diario_mascara as l35
from test_lr3_diario_una_consulta import Cuenta

from app import ai_context, data_gaps
from app.interpretation import evaluate_setups
from app.metrics import session_bounds
from app.rutas import contexto, estructura

US = timedelta(microseconds=1)


@pytest.fixture
def leidas(monkeypatch) -> dict[str, list]:
    """Lo que recibe cada lectura, en los tres sitios; y una foto cualquiera, que sin ella no se lee nada."""
    vistas: dict[str, list] = {"setup": [], "swing": []}

    async def foto(_conn, symbol):
        return {"ts": session_bounds(l35.ULTIMA)[1], "symbol": symbol}

    for modulo in (estructura, contexto, ai_context):
        monkeypatch.setattr(modulo, "latest_snapshot", foto)
        real = modulo.evaluate_setups
        monkeypatch.setattr(modulo, "evaluate_setups", lambda s, f, real=real: vistas["setup"].append(f) or real(s, f))
        if hasattr(modulo, "cvd_swing_read"):
            lee = modulo.cvd_swing_read
            monkeypatch.setattr(modulo, "cvd_swing_read", lambda f, lee=lee: vistas["swing"].append(f) or lee(f))
    return vistas


async def _setup(c):
    return await estructura.setup(l34.peticion(c), "BTC")


async def _estado(c):
    return (await contexto.dashboard_state(l34.peticion(c), "BTC"))["setup"]


async def _sobre(c):
    # sin su instantanea: la prueba ya va dentro de una transaccion
    return (await ai_context._armar_sobre(c, l35.SIMBOLO, profile="default", bucket_bps=10, corte_modo="none",
                                          corte_razon="prueba"))["setup"]


LECTORES = {"setup": _setup, "estado": _estado, "sobre": _sobre}
ACUMULADOS = data_gaps.ACUMULADOS_DIARIO


def iguales_a_las_de_daily(filas: list[dict], servidas: list[dict]) -> bool:
    """Cada cifra de la fila que se lee es la que sirve /api/daily; los acumulados se miran aparte."""
    assert [f["session_date"] for f in filas] == [s["session_date"] for s in servidas]
    return all(f[k] == s[k] for f, s in zip(filas, servidas, strict=True)
               for k in f if k in s and k not in (*ACUMULADOS, "flow_direction", "price_response"))


@pytest.mark.parametrize("lector", LECTORES)
@pytest.mark.parametrize("feed", ["ohlcv_1min", "spot_trades", "open_interest_5min", "funding_rate"])
async def test_se_lee_lo_que_sirve_daily(leidas, lector, feed) -> None:
    donde = {"feed": feed} | ({"market": "spot", "symbol": "BTC"} if feed == "spot_trades" else {})
    async with l35.base() as c:
        await l35.siembra(c)
        await LECTORES[lector](c)
        servidas = (await l35.pide(c))["rows"]
        assert all(iguales_a_las_de_daily(f, servidas) for f in leidas["setup"] + leidas["swing"])
        limpias = [json.dumps(f, default=str) for f in leidas["setup"]]
        await l35.hueco(c, *l35.dentro(l35.SESIONES[2], 0), **donde)  # un minuto
        for lista in leidas.values():
            lista.clear()
        await LECTORES[lector](c)
        servidas = (await l35.pide(c))["rows"]
        assert leidas["setup"] and len(leidas["swing"]) == (lector != "setup")
        assert all(iguales_a_las_de_daily(f, servidas) for f in leidas["setup"] + leidas["swing"])
        assert [json.dumps(f, default=str) for f in leidas["setup"]] != limpias


@pytest.mark.parametrize("lector", LECTORES)
@pytest.mark.parametrize("de,a,toca", [(-l35.MINUTO, timedelta(0), False), (-l35.MINUTO, US, True)])
async def test_la_que_toca_un_hueco_y_la_que_acaba_donde_empieza(leidas, lector, de, a, toca) -> None:
    """El hueco va contra el final de la ultima sesion y contra el principio de la cuarta; y siempre hay otro que empieza
    justo donde acaba la primera: calla la segunda y no la primera."""
    async with l35.base() as c:
        await l35.siembra(c)
        fin, ini = session_bounds(l35.ULTIMA)[1], session_bounds(l35.SESIONES[3])[0]
        await l35.hueco(c, fin - a, fin - de)
        await l35.hueco(c, ini + de, ini + a)
        corte = session_bounds(l35.SESIONES[0])[1]
        await l35.hueco(c, corte, corte + l35.MINUTO)
        await LECTORES[lector](c)
        for filas in leidas["setup"] + leidas["swing"]:
            nulas = {f["session_date"] for f in filas if f["price_close"] is None}
            assert nulas == {l35.SESIONES[1], l35.SESIONES[2]} | ({l35.ULTIMA, l35.SESIONES[3]} if toca else set())


@pytest.mark.parametrize("lector", LECTORES)
async def test_con_el_dato_entero_o_el_hueco_cerrado_la_respuesta_es_la_de_antes(leidas, lector) -> None:
    async with l35.base() as c:
        await l35.siembra(c)
        antes = json.dumps(await LECTORES[lector](c), default=str)
        await l35.hueco(c, *l35.dentro(l35.ULTIMA), feed="spot_trades", market="spot", symbol="BTC", status="recovered")
        await l35.hueco(c, *l35.dentro(l35.ULTIMA), feed="liquidations")  # del canal en directo: no es de estas filas
        for _ in range(2):
            assert json.dumps(await LECTORES[lector](c), default=str) == antes
        await c.execute("UPDATE data_gap SET status='unresolved', recovered_at=NULL, resolved_at=NULL WHERE feed='spot_trades'")
        assert json.dumps(await LECTORES[lector](c), default=str) != antes


@pytest.mark.parametrize("lector", LECTORES)
async def test_un_hueco_viejo_no_deja_la_pendiente_en_cero(leidas, lector) -> None:
    """/api/daily calla el acumulado desde el hueco; la pendiente de las ultimas 5 no depende de donde empezo la suma."""
    async with l35.base() as c:
        await l35.siembra(c)
        antes = await LECTORES[lector](c)
        await l35.hueco(c, *l35.dentro(l35.SESIONES[0]), feed="spot_trades", market="spot", symbol="BTC")
        assert all(f["cumulative_spot"] is None for f in (await l35.pide(c))["rows"])
        r = await LECTORES[lector](c)
        assert r["daily_slope"] == antes["daily_slope"] != 0 and r["daily_streak"] == antes["daily_streak"]
        # con el hueco dentro de esas 5, la suma empieza detras de el
        await l35.hueco(c, *l35.dentro(l35.SESIONES[3]), feed="spot_trades", market="spot", symbol="BTC")
        assert (await LECTORES[lector](c))["daily_slope"] == 1000.0
        assert evaluate_setups({}, leidas["setup"][-1])["daily_streak"] == 1


@pytest.mark.parametrize("lector", ["setup"])
async def test_dos_consultas_de_huecos_y_ninguna_sin_sesiones(leidas, lector) -> None:
    async with l35.base() as c:
        cuenta = Cuenta(c)
        await LECTORES[lector](cuenta)
        assert cuenta.vistas == []
        await l35.siembra(c)
        await LECTORES[lector](cuenta)
        assert len(cuenta.vistas) == 2  # la de las filas y la de los percentiles, de toda la historia (REV-3)

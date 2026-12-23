"""T51, decision 5 · GET /api/registro y /api/registro/analitica: privadas, SIN CALIBRAR con menos de 30, celda con menos de 5 sin
porcentaje, lo que no esta «ok» fuera y contado, y el control de su misma hora. Las cifras, hechas a mano. TODO ES INVENTADO."""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from t51_apoyo import MIN, SEG, SIM, Bot, T, c, cerrada, ident, lectura, velas_1m, velas_5m  # noqa: F401

from app import api
from app.registro import analitica as an
from app.registro import cierre, escritor
from app.registro import contexto as cx

RUTAS = ("/api/registro", "/api/registro/analitica")


@pytest.fixture
async def ruta(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))

    @asynccontextmanager
    async def acquire(**_):
        yield c

    monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=acquire), raising=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost", headers={"X-Internal-Token": "t"}) as cl:
        yield cl


async def _op(c, k: int, neto: float | None, *, lado: int = 1, campos: dict | None = None, control: float | None = 0.0,  # noqa: F811
              dia: int | None = None, r: float | None = 1.0, faltan: int = 0, con_cierre: bool = True, sin: dict | None = None,
              version: str = cx.VERSION, de: str = "lecturas", sigma: str | None = cx.SIGMA_CLASE) -> str:
    """Una operacion ya apuntada, con el contexto y el cierre que se le digan."""
    abre = T - timedelta(days=k if dia is None else dia) + k * SEG
    i = ident(abre, lado="Buy" if lado > 0 else "Sell")
    datos = {x: cx.sin_calcular("inventado") for x in cx.CAMPOS} | {"sesion": cx.sesion(abre)} | (campos or {})
    assert await c.execute(escritor.CONTEXTO_SQL, i, "BTCUSDT", lado, abre, abre, version, json.dumps(datos), de == "lecturas", de) == "INSERT 0 1"
    if con_cierre:
        detalle = {"sin": sin or {}, "nominal_usd": 500.0, "perdida_stop_usd": 10.0, "minutos_enteros": 60, "sigma_clase": sigma,
                   "control": {"n": 12, "neto_pb": control}}
        await c.execute(escritor.CIERRE_SQL, i, abre + 60 * MIN, neto, r, 0.5, 1.5, 60.0, "otro", faltan, abre, cierre.VERSION, json.dumps(detalle))
    return i


def _empuja(sentido, estado="ok") -> dict:
    return {"empuja": {"valor": {"mercado": "contado", "sentido": sentido}, "hora": "2026-12-01T00:00:00.000Z", "fuente": "x", "estado": estado}}


async def test_privadas_y_sin_guardar(ruta, monkeypatch):
    for r in RUTAS:
        bien = await ruta.get(r)
        assert bien.status_code == 200 and bien.headers["cache-control"] == "no-store"
        for cabeceras in ({"X-Internal-Token": ""}, {"X-Internal-Token": "mala"}):
            mal = await ruta.get(r, headers=cabeceras)
            assert (mal.status_code, mal.json()) == (403, {"error": "Forbidden"})
        for q in ({"corte": "nada"}, {"symbol": "NADA"}, {"limite": 0}, {"limite": 501}, {"otro": 1}):
            assert (await ruta.get(r, params=q)).status_code in (404, 422), q
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    assert [(await ruta.get(r)).status_code for r in RUTAS] == [503, 503]


async def test_vacio_no_es_cero(ruta):
    d = (await ruta.get(RUTAS[0])).json()
    assert (d["n"], d["total"], d["operaciones"], d["clase"]) == (0, 0, [], "SIN CALIBRAR")
    a = (await ruta.get(RUTAS[1])).json()
    assert (a["n"], a["celdas"], a["clase"], a["faltan_para_30"], a["por_celda_para_25_pb"]) == (0, [], "SIN CALIBRAR", 30, None)
    assert "SIN CALIBRAR: faltan 30 para 30." in a["texto"]


async def test_celdas_a_mano(ruta, c):  # noqa: F811
    """A favor: 5 (+10 a +50) con su hora en +5 -> media 30, 100 % y 25 de diferencia. En contra: 4 -> ni porcentaje ni media.
    Fuera: 2 sin dato, 1 vieja, 1 sin cierre, 1 sin cifra."""
    for k in range(5):
        await _op(c, k, 10.0 * (k + 1), campos=_empuja(1), control=5.0, faltan=k == 0)
    for k in range(5, 9):
        await _op(c, k, -40.0, lado=-1, campos=_empuja(1))
    for k in (9, 10):
        await _op(c, k, 999.0)
    await _op(c, 11, 999.0, campos=_empuja(1, "viejo"))
    await _op(c, 12, 999.0, campos=_empuja(1), con_cierre=False)
    await _op(c, 13, None, campos=_empuja(1), sin={"neto_pb": "no se sabe"})
    d = (await ruta.get(RUTAS[1], params={"corte": "empuje"})).json()
    assert (d["total"], d["n"], d["clase"], d["faltan_para_30"]) == (14, 9, "SIN CALIBRAR", 21)
    assert d["fuera"] == {"sin_dato": 3, "por_estado": {"sin_calcular": 2, "viejo": 1}, "apertura_no_vista": 0, "sin_cierre": 1, "sin_cifra": 1}
    a, b = d["celdas"]
    assert (a["celda"], a["n"], a["ganan"], a["ganan_pct"], a["neto_pb"], a["r"]) == ("a favor", 5, 5, 100.0, 30.0, 1.0)
    assert a["control"] == {"operaciones": 5, "n": 60, "neto_pb": 5.0, "dif_pb": 25.0}
    assert (a["mae_sigmas"], a["mfe_sigmas"], a["al_menos"], a["horas"], a["li"]) == (0.5, 1.5, 1, 1.0, None)
    assert a["motivo"] == "sin intervalo: 5 días distintos y hacen falta 10"
    # varianza muestral de 10..50 = 250; 2 x 2,8^2 x 250 / 625 = 6,27 -> 7 por celda
    assert a["faltan_para_25_pb"] == 2 and "unas 7 por celda" in a["texto"] and "SIN CALIBRAR: faltan 25 para 30." in a["texto"]
    assert (b["celda"], b["n"], b["ganan"]) == ("en contra", 4, 0)
    assert all(b[k] is None for k in ("ganan_pct", "neto_pb", "r", "mae_sigmas", "li", "faltan_para_25_pb")) and b["control"]["neto_pb"] is None
    assert "menos de 5" in b["motivo"] and "%" not in b["texto"] and "faltan 26 para 30" in b["texto"]


@pytest.mark.parametrize("n, clase, faltan", [(29, "SIN CALIBRAR", 1), (30, "DESCRIPTIVA", 0)])
async def test_borde_de_30_y_el_intervalo_por_dias(ruta, c, n, clase, faltan):  # noqa: F811
    for k in range(n):
        await _op(c, k, float(k % 3))
    d = (await ruta.get(RUTAS[1], params={"corte": "lado"})).json()
    (x,) = d["celdas"]
    assert (d["clase"], x["clase"], x["faltan_para_30"], x["n"]) == (clase, clase, faltan, n)
    assert x["li"] < x["neto_pb"] < x["ls"] and ("SIN CALIBRAR" in x["texto"]) == (n == 29)


async def test_el_mismo_dia_no_son_varias_pruebas(ruta, c):  # noqa: F811
    for k in range(18):
        await _op(c, k, float(k), dia=k % 9)
    assert (await ruta.get(RUTAS[1], params={"corte": "lado"})).json()["celdas"][0]["li"] is None  # 9 dias
    await _op(c, 18, 5.0, dia=9)
    assert (await ruta.get(RUTAS[1], params={"corte": "lado"})).json()["celdas"][0]["li"] is not None  # 10


async def test_funding_y_lados(ruta, c):  # noqa: F811
    for k, (previsto, lado) in enumerate(((0.01, 1), (0.01, -1), (-0.01, 1), (0.0, 1))):
        await _op(c, k, 1.0, lado=lado, campos={"funding_bybit": {"valor": {"previsto_pct": previsto}, "estado": "ok"}})
    d = (await ruta.get(RUTAS[1], params={"corte": "funding"})).json()
    assert {x["celda"]: x["n"] for x in d["celdas"]} == {"lo paga": 1, "lo cobra": 2, "cero": 1}
    for corte in d["cortes"]:
        r = (await ruta.get(RUTAS[1], params={"corte": corte})).json()
        assert r["corte"] == corte and r["n"] + sum(r["fuera"][k] for k in ("sin_dato", "sin_cierre", "sin_cifra")) == r["total"] == 4, corte


async def test_manda_la_ultima_correccion(ruta, c):  # noqa: F811
    i, j = await _op(c, 0, 10.0), await _op(c, 1, 10.0)
    for x, pnl in ((i, 7.0), (i, 2.0), (j, None)):  # 2 USD de 500 = 40 pb; 2 de los 10 que perdia = 0,2 R
        await c.execute("INSERT INTO bot_evaluacion(tipo, posicion, veredicto, pnl_usd, detalle, ts) VALUES ('cierre', $1, 'NO EVALUABLE', $2,"
                        " '{\"correccion\": {\"orden\": \"x\"}}', clock_timestamp())", x, pnl)
    a, b = (o["cierre"] for o in (await ruta.get(RUTAS[0])).json()["operaciones"])
    assert (a["neto_pb"], a["r"], a["corregida"]) == (40.0, 0.2, True)
    assert (b["neto_pb"], b["r"]) == (None, None) and "ya no se sabe" in b["neto_motivo"]
    assert (await ruta.get(RUTAS[1], params={"corte": "lado"})).json()["fuera"]["sin_cifra"] == 1


async def test_de_punta_a_punta_y_los_textos(ruta, c):  # noqa: F811
    """El bot lo escribe y la ruta lo sirve: cada campo con su hora y su estado, la excursion con sus minutos, y ninguna frase
    dice que hacer."""
    btc = SIM["BTCUSDT"]
    await velas_1m(c, btc, T.replace(hour=0, minute=0, second=0), 1440, 50000.0)
    await velas_5m(c, btc, T)
    await c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts >= '2026-12-15T10:45Z' AND ts < '2026-12-15T10:52Z'")
    fin = T + 60 * MIN
    await cerrada(c, ident(), [("z1", 0.01, 50000, 50100, 0.45, fin)], 0.45, primera=lectura())
    await cerrada(c, ident(T + SEG, lado="Sell"), [], None, primera=lectura(lado=-1), nota="sin filas")
    bot = Bot(c)
    for k in range(2):
        assert await bot.registro.pasa((fin + timedelta(days=2 + k)).timestamp()) == []
    r = await ruta.get(RUTAS[0], params={"symbol": "BTC", "limite": 1})
    assert (r.json()["n"], r.json()["total"]) == (1, 2)
    corto, largo = (await ruta.get(RUTAS[0])).json()["operaciones"]
    assert (largo["cierre"]["neto_pb"], largo["cierre"]["minutos_sin_dato"]) == (9.0, 7)
    assert largo["cierre"]["excursion"] == "al menos 0,00 sigmas en contra y 0,00 a favor: faltan 7 de 59 minutos"
    assert corto["cierre"]["excursion"].startswith("sin dato: ") and corto["cierre"]["neto_pb"] is None
    assert set(largo["contexto"]) == set(cx.CAMPOS) and all({"valor", "hora", "fuente", "estado"} <= set(v) for v in largo["contexto"].values())
    textos = r.text + (await ruta.get(RUTAS[0])).text + "".join([(await ruta.get(RUTAS[1], params={"corte": k})).text for k in an.CORTES])
    assert not re.search(r"\b(compra|vende|entra|cierra|mueve|sube el stop|baja el stop|buy|sell|enter|close|move)\b(?!_)", re.sub(r'"[a-z_0-9]+":|BTCUSDT:(Buy|Sell)', "", textos), re.I)
    assert "`" not in textos and "**" not in textos


def test_potencia():
    assert an.por_celda([1.0] * 4) is None and an.por_celda([10.0, 20.0, 30.0, 40.0, 50.0]) == 7

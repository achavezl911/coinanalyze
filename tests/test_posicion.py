"""F2 PR 10 (T30b) · GET /api/posicion: la posicion que el bot publica en bot_estado (estado->'posiciones'), con
abierta_ts, max_favor y max_contra de las velas de 1 min y el funding pagado estimado. Filas PLANTADAS en tablas
temporales de la base de prueba (bot_estado, ohlcv y funding_rate), nunca las del dueno."""

from __future__ import annotations

import importlib
import json
import os
import re
import sys
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

import app.api as api

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
from contrato_rutas import rutas_montadas  # noqa: E402  - las de un include_router tambien (PR 27)

RUTA = "/api/posicion"
SYM = "BTCUSDT_PERP.A"
CAMPOS = {"estado", "leida", "edad_s", "motivo", "posiciones"}
CAMPOS_POS = {"symbol", "lado", "cantidad", "entrada", "marca", "liquidacion", "stop", "objetivo", "apalancamiento",
              "pnl_abierto", "actualizada", "abierta_ts", "max_favor", "max_contra", "excursion", "funding_pagado", "funding"}


def _mod():  # dentro de cada prueba: con main (sin el modulo) cae cada una por su motivo, no la coleccion entera
    return importlib.import_module("app.posicion")


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def pos(**kw) -> dict:
    return {"symbol": "BTCUSDT", "lado": "largo", "cantidad": 2.0, "entrada": 100.0, "marca": 101.0, "liquidacion": 50.0,
            "stop": 95.0, "objetivo": 110.0, "apalancamiento": 2.0, "pnl_abierto": 2.0, "actualizada": None,
            "abierta": None} | kw


@pytest.fixture
async def ruta(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("SET TIME ZONE 'UTC'")
        for t in ("bot_estado", "ohlcv", "funding_rate"):
            await conn.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING ALL)")
        monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(conn)), raising=False)
        monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                    headers={"X-Internal-Token": "t"}) as cliente:
            yield conn, cliente
    finally:
        await conn.close()


def libro(lista) -> dict:
    """El libro del bot (app/bot/vidas.py, estado()) con la vida de cada posicion publicada, vista igual desde que abrio."""
    claves = {}
    for p in lista:
        if p.get("abierta"):
            ms, c = int(datetime.fromisoformat(p["abierta"]).timestamp() * 1000), f"{p['symbol']}:{'Buy' if p['lado'] == 'largo' else 'Sell'}"
            claves[c] = {"runs": [[ms + 20_000, ms + 80_000, p["cantidad"], p["entrada"], ms, ms, f"{c}:{ms}", None, None]]}
    return {"v": 8, "claves": claves}


async def planta(conn, estado) -> None:
    if isinstance(estado.get("posiciones"), dict) and "libro" not in estado:
        estado = estado | {"libro": libro(estado["posiciones"]["lista"])}
    await conn.execute("INSERT INTO bot_estado (clave, ts, estado) VALUES ('bot', now(), $1::jsonb)", json.dumps(estado))


async def velas(conn, filas) -> None:  # (minuto, alto, bajo)
    await conn.executemany(
        "INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
        " VALUES ($1, $2, '1min', 100, $3, $4, 100, 1, 0, 1, 0)", [(t, SYM, h, lo) for t, h, lo in filas])


async def tasas(conn, filas) -> None:  # (ts de la vela de 5 min, fr_close en %)
    await conn.executemany("INSERT INTO funding_rate (ts, symbol, interval, fr_open, fr_high, fr_low, fr_close)"
                           " VALUES ($1, $2, '5min', $3, $3, $3, $3)", [(t, SYM, f) for t, f in filas])


# ---- (a) los cuatro estados -------------------------------------------------------------------------------------
@pytest.mark.parametrize("estado, motivo", [
    (None, "bot_estado sin la fila del bot"),
    ({"cargado": True}, "el bot no publica posiciones"),
    ({"posiciones": {"leida": None, "lista": [], "motivo": "sin clave de Bybit"}}, "sin clave de Bybit"),
    ({"posiciones": {"leida": None, "lista": []}}, "el bot aun no tiene una lectura buena de position/list"),
], ids=["sin_fila", "sin_clave_posiciones", "motivo", "leida_null"])
async def test_a_sin_dato(ruta, estado, motivo):
    conn, cliente = ruta
    if estado is not None:
        await planta(conn, estado)
    r = await cliente.get(RUTA)
    assert r.status_code == 200, r.text
    assert r.json() == {"estado": "sin_dato", "leida": None, "edad_s": None, "motivo": motivo, "posiciones": []}


@pytest.mark.parametrize("hace, lista, estado", [
    (10, [], "sin_posicion"), (10, [pos()], "abierta"), (400, [pos()], "vieja"), (301, [], "vieja"), (299, [], "sin_posicion"),
])
async def test_a_abierta_sin_posicion_y_vieja(ruta, hace, lista, estado):
    conn, cliente = ruta
    await planta(conn, {"posiciones": {"leida": iso(datetime.now(UTC) - timedelta(seconds=hace)), "lista": lista}})
    d = (await cliente.get(RUTA)).json()
    assert (d["estado"], d["motivo"], len(d["posiciones"])) == (estado, None, len(lista))
    assert hace <= d["edad_s"] <= hace + 5


# ---- (b) maximo a favor y en contra con las velas de 1 min ---------------------------------------------------------
A = datetime(2026, 12, 10, 9, 0, 30, tzinfo=UTC)
AHORA_B = datetime(2026, 12, 10, 9, 10, 20, tzinfo=UTC)  # 9 velas cerradas despues de abrir (09:01-09:09)
M = [A.replace(second=0) + timedelta(minutes=i) for i in range(-1, 11)]
VELAS = [(M[0], 500.0, 1.0)] + [(M[i], 101.0, 99.0) for i in range(1, 11)] + [(M[11], 500.0, 1.0)]  # 08:59 y 09:10 fuera
VELAS[1] = (M[1], 150.0, 60.0)  # 09:00: picos anteriores a la entrada, fuera
VELAS[2] = (M[2], 106.0, 97.0)  # 09:01: primer minuto completo, ambos extremos cuentan


@pytest.mark.parametrize("lado, favor, contra", [("largo", 6.0, 3.0), ("corto", 3.0, 6.0)])
@pytest.mark.parametrize("hueco", [False, True])
async def test_b_max_favor_y_contra(ruta, lado, favor, contra, hueco):
    conn, _ = ruta
    await velas(conn, [v for i, v in enumerate(VELAS) if not (hueco and i in (5, 9))])  # hueco: 09:04 y 09:08
    await planta(conn, {"posiciones": {"leida": iso(AHORA_B), "lista": [pos(lado=lado, abierta=iso(A))]}})
    (p,) = (await _mod().posicion(conn, AHORA_B))["posiciones"]
    print(json.dumps(p, default=str))
    assert p["abierta_ts"] == "2026-12-10T09:00:30Z"
    assert p["max_favor"] == {"precio": favor, "pct": favor} and p["max_contra"] == {"precio": contra, "pct": contra}
    e = p["excursion"]
    assert (e["desde"], e["hasta"], e["esperadas"], e["motivo"]) == ("2026-12-10T09:01:00Z", "2026-12-10T09:09:00Z", 9, None)
    assert (e["velas"], e["cobertura"]) == ((7, 0.7778) if hueco else (9, 1.0))


async def test_b_sin_abierta_o_sin_velas_null_con_motivo(ruta):
    conn, _ = ruta
    await planta(conn, {"posiciones": {"leida": iso(AHORA_B), "lista": [pos(), pos(symbol="ETHUSDT", abierta=iso(A))]}})
    a, b = (await _mod().posicion(conn, AHORA_B))["posiciones"]
    assert (a["abierta_ts"], a["max_favor"], a["max_contra"]) == (None, None, None)
    assert a["excursion"]["motivo"].startswith("sin abierta_ts") and a["funding_pagado"] is None
    assert (b["max_favor"], b["max_contra"], b["excursion"]["velas"], b["excursion"]["cobertura"]) == (None, None, 0, 0.0)
    assert b["excursion"]["motivo"] == "sin velas de 1 min desde abierta_ts"


# ---- (c) funding pagado cruzando dos liquidaciones ---------------------------------------------------------------
AB_C = datetime(2026, 12, 9, 23, 0, tzinfo=UTC)
AHORA_C = datetime(2026, 12, 10, 9, 30, tzinfo=UTC)  # cruza 00:00 y 08:00 (16:00 del 12-09 es antes de abrir)
T = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)
T8 = T + timedelta(hours=8)


def escalera(t, vieja, nueva, cambia=15, hasta=55):
    """La forma de funding_rate 5min en la muestra de 140: cubos cada 5 min alrededor de T; la tasa nueva entra en
    T + cambia y se mantiene. cambia=15 (08:00 del 12-08 y del 12-09) o 0 (00:00 del 12-10)."""
    return [(t + timedelta(minutes=m), vieja if m < cambia else nueva) for m in range(-10, hasta + 1, 5)]


TASAS = escalera(T, -0.02, 0.01) + escalera(T8, 0.01, -0.005)


@pytest.mark.parametrize("cambia", [15, 10, 5, 0])
async def test_c_la_tasa_es_la_del_cubo_t_mas_15(ruta, cambia):
    conn, _ = ruta
    ahora = T + timedelta(minutes=30)
    await tasas(conn, escalera(T, -0.02, 0.01, cambia, hasta=30))
    await planta(conn, {"posiciones": {"leida": iso(ahora), "lista": [pos(abierta=iso(AB_C))]}})
    (p,) = (await _mod().posicion(conn, ahora))["posiciones"]
    (f,) = p["funding"]["liquidaciones"]
    assert (p["funding_pagado"], f["tasa_pct"]) == (pytest.approx(0.02), 0.01)  # 0.01 % de 2 x 100; la vieja daria -0.04
    assert (f["ts"], f["cubo_ts"], p["funding"]["motivo"]) == (iso(T), iso(T + timedelta(minutes=15)), None)


@pytest.mark.parametrize("minutos, cubos", [(10, 5), (16, 15)])
async def test_c_liquidacion_reciente(ruta, minutos, cubos):
    conn, _ = ruta
    ahora = T + timedelta(minutes=minutos)
    await tasas(conn, escalera(T, -0.02, 0.01, hasta=cubos))  # a T+10 solo T y T+5 (vieja); a T+16 ya T+15 (nueva)
    await planta(conn, {"posiciones": {"leida": iso(ahora), "lista": [pos(abierta=iso(AB_C))]}})
    (p,) = (await _mod().posicion(conn, ahora))["posiciones"]
    if minutos == 10:
        assert (p["funding_pagado"], p["funding"]["liquidaciones"]) == (None, [])
        assert p["funding"]["motivo"] == f"falta la tasa de {iso(T)} en funding_rate {SYM}"
    else:
        assert p["funding_pagado"] == pytest.approx(0.02)
        assert p["funding"]["liquidaciones"][0]["cubo_ts"] == iso(T + timedelta(minutes=15))


@pytest.mark.parametrize("lado, pagado", [("largo", 0.01), ("corto", -0.01)])
async def test_c_funding_dos_liquidaciones_con_signo(ruta, lado, pagado):
    conn, _ = ruta
    await tasas(conn, TASAS)
    await planta(conn, {"posiciones": {"leida": iso(AHORA_C), "lista": [pos(lado=lado, abierta=iso(AB_C))]}})
    (p,) = (await _mod().posicion(conn, AHORA_C))["posiciones"]
    print(json.dumps(p["funding"]))
    # nocional = cantidad x entrada = 2 x 100: 0.01 % de 200 = 0.02 pagados, -0.005 % = 0.01 cobrados -> 0.01 el largo
    # (con los cubos T y T8, las tasas viejas: -0.02 % = -0.04 y 0.01 % = 0.02 -> -0.02 el largo)
    assert p["funding_pagado"] == pytest.approx(pagado, abs=1e-12)
    assert [(f["ts"], f["cubo_ts"], f["tasa_pct"], f["nocional"]) for f in p["funding"]["liquidaciones"]] == [
        ("2026-12-10T00:00:00Z", "2026-12-10T00:15:00Z", 0.01, 200.0),
        ("2026-12-10T08:00:00Z", "2026-12-10T08:15:00Z", -0.005, 200.0)]
    assert p["funding"]["motivo"] is None


async def test_c_sin_tasa_null_con_motivo(ruta):
    conn, _ = ruta
    # 08:00: cubos hasta T8+10 (antes de la ventana) y en T8+65 (despues); ninguno vale
    await tasas(conn, escalera(T, -0.02, 0.01) + escalera(T8, 0.01, -0.005, hasta=10)
                + [(T8 + timedelta(minutes=65), -0.005)])
    await planta(conn, {"posiciones": {"leida": iso(AHORA_C), "lista": [pos(abierta=iso(AB_C))]}})
    (p,) = (await _mod().posicion(conn, AHORA_C))["posiciones"]
    assert p["funding_pagado"] is None
    assert p["funding"]["motivo"] == f"falta la tasa de 2026-12-10T08:00:00Z en funding_rate {SYM}"


# ---- (d) lista blanca, Cache-Control y la credencial --------------------------------------------------------------
async def test_d_numeros_invalidos_salen_null(ruta):
    conn, cliente = ruta
    invalida = pos(cantidad={"dato": 1}, entrada="100", marca=True, liquidacion=[], stop="95",
                   objetivo={}, apalancamiento="2", pnl_abierto=False)
    await planta(conn, {"posiciones": {"leida": iso(datetime.now(UTC)), "lista": [invalida]}})
    (p,) = (await cliente.get(RUTA)).json()["posiciones"]
    for k in ("cantidad", "entrada", "marca", "liquidacion", "stop", "objetivo", "apalancamiento", "pnl_abierto"):
        assert p[k] is None, k


async def test_d_lista_blanca_campo_a_campo(ruta):
    conn, cliente = ruta
    leida = iso(datetime.now(UTC))
    await planta(conn, {"clave": "CLAVE-FALSA-1", "cuenta_id": "CUENTA-FALSA-2", "posiciones": {
        "leida": leida, "clave": "CLAVE-FALSA-3", "cuenta_id": "CUENTA-FALSA-4",
        "lista": [pos(clave="CLAVE-FALSA-5", cuenta_id="CUENTA-FALSA-6", margen=8.08, seq=77)]}})
    r = await cliente.get(RUTA)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert set(d) == CAMPOS
    assert (d["estado"], d["leida"], d["motivo"]) == ("abierta", leida, None)
    (p,) = d["posiciones"]
    assert set(p) == CAMPOS_POS
    for k, v in pos().items():
        if k != "abierta":
            assert p[k] == v, k
    for falso in ("CLAVE-FALSA", "CUENTA-FALSA", "cuenta_id", "clave", "margen", "8.08", "seq"):
        assert falso not in r.text, falso


async def test_d_la_misma_cadena_de_credencial_que_las_demas(ruta, monkeypatch):
    _, cliente = ruta
    otra = "/api/orderflow/referencia"
    assert (await cliente.get(RUTA)).status_code == 200  # con el token, la ruta responde (sin fila: sin_dato)
    for cabeceras in ({"X-Internal-Token": ""}, {"X-Internal-Token": "mala"}):
        r, o = await cliente.get(RUTA, headers=cabeceras), await cliente.get(otra, headers=cabeceras)
        assert (r.status_code, r.json()) == (o.status_code, o.json()) == (403, {"error": "Forbidden"})
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("10.9.9.0/24",)))
    r = await cliente.get(RUTA)
    assert (r.status_code, r.json()) == (403, {"error": "Forbidden source address"})
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="", API_INTERNAL_ALLOWED_CIDRS=()))
    assert (await cliente.get(RUTA)).status_code == 503


def test_d_nginx_pone_la_contrasena_a_todo_el_servidor_y_la_ruta_cae_en_location_raiz():
    assert RUTA in {c for c, _ in rutas_montadas(api.app)}  # montada en la MISMA app, tras su middleware
    conf = (RAIZ / "deploy/nginx/coinalyze.conf").read_text()
    servidor = conf[conf.index("listen 8443"):]
    assert "auth_basic_user_file /etc/nginx/coinalyze.htpasswd;" in servidor and "auth_basic off" not in conf
    assert re.findall(r"(?m)^\s*location\s+([^{]*?)\s*\{", servidor) == ["= /api/stream", "= /api/libro/vivo", "= /flujo", "/static/", "/"]
    assert not RUTA.startswith("/static/")  # L76-A: el location nuevo es solo de los ficheros; esta ruta sigue en el raiz

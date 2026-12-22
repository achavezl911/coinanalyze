"""T53-A · la calculadora por HTTP (app/rutas/calculadora.py), con base: el funding de Bybit ausente, viejo, tarde, desordenado
y cortado en T; lo que no vale, 422 con su frase y sin tocar la base. La cuenta, en tests/test_calculadora.py."""

from __future__ import annotations

import os
import random
import re
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

from app import calculadora as c
from app.rutas import calculadora as ruta_calc

RAIZ = Path(__file__).resolve().parents[1]
RUTA = "/".join(("", "api", "calculadora"))  # partido: un camino entero contaria como consumidor en ARQUITECTURA/
T = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
A_LAS_16 = T + timedelta(hours=4)
OCHO = timedelta(hours=8)
BUENA = {"symbol": "BTC", "lado": "largo", "entrada": "100000", "stop": "98000", "riesgo": "5", "apalancamiento": "10", "horas": "9"}


class Reloj(datetime):
    @classmethod
    def now(cls, tz=None):
        return T


@asynccontextmanager
async def _cliente(monkeypatch, pool):
    import app.api as api

    monkeypatch.setattr(ruta_calc, "datetime", Reloj)
    monkeypatch.setattr(api.app.state, "pool", pool, raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                 headers={"X-Internal-Token": "t"}) as cliente:
        yield cliente


class Pool:
    """Una conexion para todos; cuenta las veces que se pide y guarda lo que se pregunta."""

    def __init__(self, conn=None, fallo: Exception | None = None):
        self.conn, self.fallo, self.pedidas = conn, fallo, 0

    @asynccontextmanager
    async def acquire(self):
        self.pedidas += 1
        if self.fallo:
            raise self.fallo
        yield self.conn


@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    esquema = f"t53a_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(dsn)
    await conn.execute(f'CREATE SCHEMA "{esquema}"')
    await conn.execute(f'SET search_path TO "{esquema}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute((RAIZ / "sql/schema.sql").read_text(encoding="utf-8"))
    await conn.execute("SELECT ensure_temporal_partitions($1::timestamptz, 2, 2)", T)
    try:
        yield conn
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE')
        await conn.close()


async def siembra(conn, *filas) -> None:
    """(hora del exchange, tasa, proximo pago[, venue][, recibido]) de BTC."""
    for ts, t, proximo, *mas in filas:
        venue, recibido = (*mas, "bybit_linear", ts + timedelta(milliseconds=300))[:2] if len(mas) != 1 else (mas[0], ts + timedelta(milliseconds=300))
        await conn.execute("INSERT INTO derivados_vivo (ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto,"
                           " funding_proximo) VALUES ($1, $2, $3, 'BTC', 1, 1, 1, 1, $4, $5)", ts, recibido, venue, D(t), proximo)


def hace(**k) -> datetime:
    return T - timedelta(**k)


ANTES_DE_LAS_8 = (hace(hours=4, seconds=3), "0.0009", hace(hours=4))  # el ultimo anuncio del pago de las 08:00
ANTES_DE_LAS_12 = (hace(seconds=4), "0.0001", A_LAS_16)


async def test_la_respuesta_con_el_funding_de_bybit(base, monkeypatch):
    await siembra(base, ANTES_DE_LAS_8, ANTES_DE_LAS_12, (hace(seconds=2), "0.0007", A_LAS_16, "binance_usdm"))
    async with _cliente(monkeypatch, Pool(base)) as cliente:
        r = await cliente.get(RUTA, params=BUENA)
        canonico = await cliente.get(RUTA, params={**BUENA, "symbol": "BTCUSDT_PERP.A"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and canonico.json() == r.json()
    j = r.json()
    assert list(j)[0] == "avisos" and j["cantidad"] == 0.002 and j["hora"] == "2026-12-22T12:00:00Z"
    f = j["funding"]
    assert (f["pagos"], f["tasa_pct"], f["proximo"], f["intervalo_h"]) == (1, 0.01, "2026-12-22T16:00:00Z", 8)  # la de Bybit
    assert f["intervalo_origen"] == "medido entre los dos últimos pagos" and f["hora"] == "2026-12-22T11:59:56.300000Z"
    assert j["perdida_al_stop"]["total_usd"] == 4.2678 and j["sigmas"]["h24"] is None and j["sigmas"]["motivo"]


async def test_con_pagos_cada_4_horas_cuenta_mas(base):
    ahora = T + timedelta(seconds=10)
    await siembra(base, (T + timedelta(seconds=5), "0.0001", A_LAS_16))
    # sin filas de antes no se puede medir: el que publica Bybit (8 h), y lo dice
    f, _ = await ruta_calc.funding_de(base, "BTC", ahora)
    assert f.proximo == A_LAS_16 and f.intervalo == OCHO and f.intervalo_origen == "el que publica Bybit, leído el 2026-12-22"
    # la de las 11:59:56 anunciaba el pago de las 12:00: van cada 4 h, y en 9 h caben el de las 16:00 y el de las 20:00
    await siembra(base, (hace(seconds=4), "0.0001", T))
    f, _ = await ruta_calc.funding_de(base, "BTC", ahora)
    assert f.intervalo == timedelta(hours=4) and f.intervalo_origen.startswith("medido")
    assert c.pagos_dentro(ahora, D(9), f.proximo, f.intervalo) == 2


@pytest.mark.parametrize(("filas", "motivo"), [
    ([], "no hay tasa prevista"),
    ([(hace(seconds=5), "0.0001", A_LAS_16, "binance_usdm")], "no hay tasa prevista"),
    ([(hace(hours=25), "0.0001", A_LAS_16)], "no hay tasa prevista"),
    ([(hace(minutes=9), "0.0001", A_LAS_16)], "de hace 8 minutos"),
    ([(hace(seconds=5), "0.0001", T)], "acaba de pasar un pago"),
])
async def test_ausente_o_viejo_es_sin_dato(base, monkeypatch, filas, motivo):
    await siembra(base, *filas)
    async with _cliente(monkeypatch, Pool(base)) as cliente:
        j = (await cliente.get(RUTA, params=BUENA)).json()
    assert motivo in j["funding"]["motivo"] and j["funding"]["pagos"] is None
    assert j["perdida_al_stop"]["total_usd"] is None and j["perdida_al_stop"]["dice"] == "sin contar el funding" and j["cantidad"] == 0.002


async def test_el_borde_de_la_edad(base):
    recibido = T - timedelta(seconds=c.FUNDING_VIEJO_S)
    await siembra(base, (recibido - timedelta(seconds=1), "0.0001", A_LAS_16, "bybit_linear", recibido))
    assert (await ruta_calc.funding_de(base, "BTC", T))[0] is not None
    assert (await ruta_calc.funding_de(base, "BTC", T + timedelta(milliseconds=1)))[0] is None


async def test_nada_de_despues_de_t(base):
    """Se corta en T y se recalcula con todo lo que llego luego, tambien desordenado y tarde: identico."""
    await siembra(base, ANTES_DE_LAS_8, ANTES_DE_LAS_12, (hace(seconds=40), "0.0005", A_LAS_16))  # la vieja, metida despues
    en_t = await ruta_calc.funding_de(base, "BTC", T)
    assert en_t[0].tasa == D("0.0001") and en_t[0].intervalo == OCHO
    await siembra(base, (T + timedelta(seconds=1), "0.0200", A_LAS_16), (T + timedelta(hours=5), "0.03", T + timedelta(hours=12)),
                  (hace(seconds=1), "0.04", A_LAS_16, "bybit_linear", T + timedelta(milliseconds=1)),  # hora anterior, recibida tarde
                  (hace(hours=4, seconds=1), "0.04", hace(hours=2), "bybit_linear", T + timedelta(milliseconds=1)))
    assert await ruta_calc.funding_de(base, "BTC", T) == en_t
    assert (await ruta_calc.funding_de(base, "BTC", T + timedelta(seconds=2)))[0].tasa == D("0.02")  # el control: despues si se ve


MALAS_URL = [
    ({"stop": "100001"}, "en un largo va por debajo"), ({"lado": "corto"}, "en un corto va por encima"), ({"lado": "x"}, "largo o corto"),
    ({"stop": "100000"}, "igual que la entrada"), ({"apalancamiento": "151"}, "150x"), ({"symbol": "DOGE"}, "uno de BTC, ETH, SOL"),
    *[({k: v}, k) for k in ("entrada", "stop", "riesgo", "apalancamiento", "horas", "tamano") for v in ("nan", "inf", "-1", "abc", "")],
    *[({k: "0"}, k) for k in ("entrada", "stop", "riesgo", "apalancamiento", "tamano")],
    ({"compra": "1"}, "parametros no reconocidos"), ({"stop": ["98000", "97000"]}, "parámetros repetidos: stop"),
]


async def test_lo_que_no_vale_da_422_con_su_frase_y_no_toca_la_base(monkeypatch):
    pool = Pool(fallo=AssertionError("no se tenia que pedir"))
    async with _cliente(monkeypatch, pool) as cliente:
        for mal, dice in MALAS_URL:
            r = await cliente.get(RUTA, params={**BUENA, **mal})
            assert r.status_code == 422 and dice in r.json()["detail"], (mal, r.status_code, r.text)
        for falta in BUENA:  # lo que falta, como en las demas rutas: su nombre
            r = await cliente.get(RUTA, params={k: v for k, v in BUENA.items() if k != falta})
            assert r.status_code == 422 and r.json()["faltan"] == [falta]
    assert pool.pedidas == 0


async def test_numeros_extremos_no_rompen(monkeypatch):
    pool, rnd = Pool(fallo=OSError("sin base")), random.Random(3)
    raros = ("0.000000000001", "999999999999", "999999999999.999999999999", "1", "0.5", "150", "100000")
    async with _cliente(monkeypatch, pool) as cliente:
        for _ in range(600):
            q = {**BUENA, "lado": rnd.choice(("largo", "corto")), "symbol": rnd.choice(("BTC", "ETH", "SOL")),
                 **{k: rnd.choice(raros) for k in ("entrada", "stop", "riesgo", "tamano")}, "apalancamiento": rnd.choice(("1", "7.5", "100"))}
            r = await cliente.get(RUTA, params=q)
            assert r.status_code in (200, 422), (q, r.status_code)


@pytest.mark.parametrize("fallo", [TimeoutError(), OSError("x"), asyncpg.InterfaceError("x"), asyncpg.UndefinedTableError("x")])
async def test_sin_base_el_tamano_sale_y_el_funding_no(monkeypatch, fallo):
    async with _cliente(monkeypatch, Pool(fallo=fallo)) as cliente:
        r = await cliente.get(RUTA, params=BUENA)
    assert r.status_code == 200 and r.json()["cantidad"] == 0.002
    assert r.json()["funding"]["motivo"] == "la base no contestó a tiempo" and r.json()["perdida_al_stop"]["total_usd"] is None


async def test_solo_lee_derivados_vivo():
    preguntas = []

    class Conn:
        async def fetchrow(self, sql, *a):
            preguntas.append(sql)
            return {"recibido": T, "funding_previsto": D("0.0001"), "funding_proximo": A_LAS_16}

        async def fetch(self, sql, *a):
            preguntas.append(sql)
            return []

    await ruta_calc.funding_de(Conn(), "BTC", T)
    assert {t for q in preguntas for t in re.findall(r"(?:FROM|JOIN)\s+([a-z_]+)", q)} - {"unnest"} == {"derivados_vivo"}
    assert not re.search(r"\b(INSERT|UPDATE|DELETE)\b", " ".join(preguntas))

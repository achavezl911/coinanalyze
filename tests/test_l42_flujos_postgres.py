"""L42 · Z1-19: la cobertura de un minuto se juzga en la fila de CADA venue antes de agregar. NULL (filas antiguas) vale;
un valor conocido por debajo del umbral del reglamento no, aunque la otra venue lleve NULL; y las dos siguen haciendo
falta. Contra Postgres: la regla vive en la consulta."""

from __future__ import annotations

import itertools
import os
import random
from datetime import UTC, datetime, timedelta

import asyncpg
import entradas_banco as B
import pytest
from l42_banco import modulo_base
from test_entradas_registro_postgres import _ahora_T, _sembrar, conn  # noqa: F401 - el fixture

from app.entradas import insumos as I
from app.entradas import motor as M
from app.entradas import reglamento as R

T = datetime(2026, 12, 1, 12, tzinfo=UTC)
MIN = timedelta(minutes=1)
HUECO = B.comun()["hueco"]
UMBRAL = HUECO["minuto_completo_s"]
AUSENTE = "ausente"
COBERTURAS = (None, 0, UMBRAL - 1, UMBRAL, UMBRAL + 1, AUSENTE)


@pytest.fixture
async def flujo():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    db = await asyncpg.connect(dsn)
    await db.execute("""CREATE TEMP TABLE flujo (ts timestamptz, symbol text, exchange text, interval text,
        buy_vol_usd double precision, sell_vol_usd double precision, covered_seconds smallint,
        PRIMARY KEY (symbol, exchange, interval, ts))""")
    try:
        yield db
    finally:
        await db.close()


async def pon(db, minuto: int, binance, bybit) -> None:
    """El minuto T - `minuto`, como lo deja el colector: una fila por venue (o ninguna) y la combinada."""
    for bolsa, cubre in (("binance", binance), ("bybit", bybit), ("combined", None)):
        await db.execute("DELETE FROM flujo WHERE ts = $1 AND exchange = $2", T - minuto * MIN, bolsa)
        if cubre != AUSENTE:
            await db.execute("INSERT INTO flujo VALUES ($1, 'SOL', $2, '1min', 20, 10, $3)", T - minuto * MIN, bolsa, cubre)


async def llena(db, minutos=range(1, 61), cubre=UMBRAL) -> None:
    for m in minutos:
        await pon(db, m, cubre, cubre)


async def lee(db, modulo=I, hueco=HUECO) -> dict:
    return await modulo.flujos(db, tabla="flujo", simbolo="SOL", T=T, vela_min=15, hora_min=60, hueco=hueco)


def vale(cubre, umbral=UMBRAL) -> bool:
    return cubre != AUSENTE and (cubre is None or cubre >= umbral)


async def test_cada_pareja_de_coberturas_con_el_borde_exacto_del_umbral(flujo):
    await llena(flujo)
    for a, b in itertools.product(COBERTURAS, repeat=2):
        await pon(flujo, 1, a, b)
        f = await lee(flujo)
        entero = vale(a) and vale(b)
        assert (f["vela"]["completo"], f["vela"]["minutos"]) == (entero, 15 if entero else 14), (a, b)
        assert (f["ultima_hora"]["completo"], f["ultima_hora"]["minutos"]) == (entero, 60 if entero else 59), (a, b)
        # lo que solo informa no cambia de significado
        assert f["vela"]["minutos_con_una_venue"] == ((a == AUSENTE) != (b == AUSENTE)), (a, b)
        assert f["vela"]["minutos_cobertura_nula"] == int(a is None or b is None), (a, b)


async def test_el_umbral_es_el_del_reglamento_que_se_pasa(flujo):
    await llena(flujo)
    for umbral, cubre in itertools.product((30, 45), (29, 30, 44, 45)):
        await pon(flujo, 1, None, cubre)
        f = await lee(flujo, hueco={**HUECO, "minuto_completo_s": umbral})
        assert f["vela"]["completo"] is (cubre >= umbral), (umbral, cubre)


async def test_una_epoca_entera_sin_cobertura_sigue_valiendo(flujo):
    await llena(flujo, cubre=None)
    f = await lee(flujo)
    assert f["vela"]["completo"] and f["ultima_hora"]["completo"] and f["ultima_hora"]["minutos_cobertura_nula"] == 60


async def test_tarde_repetido_y_fuera_de_orden(flujo):
    minutos = list(range(1, 61))
    random.Random(3).shuffle(minutos)
    await llena(flujo, minutos)                            # fuera de orden
    entero = await lee(flujo)
    assert entero["vela"]["completo"] and entero["ultima_hora"]["completo"]
    await pon(flujo, 1, None, 10)
    parcial = await lee(flujo)
    assert not parcial["vela"]["completo"] and await lee(flujo) == parcial     # repetido
    assert parcial["vela"]["delta_usd"] == entero["vela"]["delta_usd"]         # lo parcial no se borra ni se pone a cero
    await pon(flujo, 1, None, UMBRAL)                      # tarde: el colector reescribe el minuto ya entero
    assert (await lee(flujo))["vela"]["completo"]


async def test_el_generador_espera_ese_minuto_en_vez_de_decidir(conn):  # noqa: F811
    """De punta a punta, por las dos patas y sus tablas de verdad: listos() no da por buena la vela."""
    ahora = await _ahora_T(conn)
    symbol = "BTCUSDT_PERP.A"
    await _sembrar(conn, ahora, B.insumos(ahora), symbol, "BTC")
    comun = R.valores(R.version(R.cargar_valido(), "v2")["bloques"]["comun"])
    kw = {"symbol": symbol, "base_asset": "BTC", "T": ahora, "perfil": "intradia", "comun": comun,
          "calendario": R.valores(B.versiones()[0]["bloques"]["calendario"]), "modo": M.PROSPECTIVO}
    assert I.listos(await I.cargar(conn, **kw), comun)
    for tabla, simbolo, pata in (("spot_trades_agg", "BTC", "spot"), ("futures_trades_agg", symbol, "futuros")):
        for binance, bybit, entero in ((None, 10, False), (10, None, False), (None, None, True), (None, 60, True)):
            await conn.execute(
                f"UPDATE {tabla} SET covered_seconds = CASE exchange WHEN 'binance' THEN $1::int ELSE $2::int END "
                "WHERE symbol = $3 AND exchange <> 'combined' AND ts = $4", binance, bybit, simbolo, ahora - MIN)
            cargados = await I.cargar(conn, **kw)
            assert cargados["flujos"][pata]["vela"]["completo"] is entero
            assert I.listos(cargados, comun) is entero, (pata, binance, bybit)


async def test_diferencial_solo_cambia_el_null_que_tapaba_un_parcial(flujo):
    base = modulo_base("app/entradas/insumos.py")
    azar = random.Random(19)
    iguales = cambian = 0
    for _ in range(60):
        await llena(flujo, range(1, 21), azar.choice((None, UMBRAL)))
        tapa = 0
        for m in azar.sample(range(1, 21), 3):
            a, b = azar.choice(COBERTURAS), azar.choice(COBERTURAS)
            await pon(flujo, m, a, b)
            tapa += AUSENTE not in (a, b) and None in (a, b) and not (vale(a) and vale(b))
        nueva, vieja = await lee(flujo), await lee(flujo, base)
        if tapa:
            assert vieja["ultima_hora"].pop("minutos") - nueva["ultima_hora"].pop("minutos") == tapa
            for tramo in ("vela", "ultima_hora"):          # y nada mas: ni el delta, ni las cuentas informativas
                for r in (nueva, vieja):
                    r[tramo].pop("completo"), r[tramo].pop("minutos", None)
            cambian += 1
        else:
            iguales += 1
        assert repr(nueva) == repr(vieja)
    assert iguales > 10 and cambian > 10, (iguales, cambian)

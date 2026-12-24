"""CAP-4 · K92, K92b y K52 creen a un minuto con una parada que dice 60 solo si orderflow lo oyo entero y suma lo mismo. Las consultas
de los tres corren contra Postgres; los journales son los dobles de sus pruebas de siempre."""

from __future__ import annotations

import asyncio
import importlib.util
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from banco_checks import esquema
from base_l61 import base_propia  # noqa: F401
from test_cap4_minuto import COMPRA, FUT, SPOT, VENTA, fila, oye, pool  # noqa: F401
from test_hal1_k92b import CHECKS, K92B, _lanza
from test_l76b_k52 import REINICIO, banco  # noqa: F401

PSQL = """#!/bin/sh
exec psql "$DSN_DOBLE" -X -A -F'|' -t -q -v ON_ERROR_STOP=1 -c "SET TIME ZONE 'UTC'" -c "$1"
"""
K92 = CHECKS / "K92-el-minuto-que-miente.sh"
CASOS = {"spot": (K92, "spot_trades_agg", "coinalyze-ws.service", SPOT), "futuros": (K92B, "futures_trades_agg", "coinalyze-scalp.service", FUT)}


@pytest.mark.parametrize("exchange", ["binance", "bybit"])
@pytest.mark.parametrize("cual", CASOS)
@pytest.mark.parametrize(("caso", "rc"), [("rehecho", 0), ("miente", 1), ("un_dolar_menos", 1), ("orderflow_corto", 1), ("sin_orderflow", 1)])
async def test_k92_cree_al_minuto_rehecho_y_no_al_que_miente(pool, base_propia, tmp_path, cual, exchange, caso, rc):  # noqa: F811
    """Ocho paradas de hh:16:55 a hh:17:14. Los minutos :17, a los que faltan 14 s, dicen 46; los :16 dicen 60."""
    check, tabla, unidad, symbol = CASOS[cual]
    venue = f"{exchange}_spot" if cual == "spot" else {"binance": "binance_usdm", "bybit": "bybit_linear"}[exchange]
    journal = []
    for h in range(8):
        t = datetime(2026, 12, 20, h, 16, tzinfo=UTC)
        journal += [f"{t:%Y-%m-%dT%H}:16:55.000000+00:00 systemd[1]: Stopping {unidad}...",
                    f"{t:%Y-%m-%dT%H}:17:14.000000+00:00 systemd[1]: Started {unidad}."]
        await fila(pool, exchange, 60, tabla=tabla, symbol=symbol, t=t - timedelta(minutes=1))
        await fila(pool, exchange, 46, tabla=tabla, symbol=symbol, t=t + timedelta(minutes=1))
        ultimo = h == 7
        await fila(pool, exchange, 60, {"miente": 1_000.0, "un_dolar_menos": COMPRA - 1}.get(caso, COMPRA) if ultimo else COMPRA, VENTA, 7,
                   tabla=tabla, symbol=symbol, t=t)
        if not (ultimo and caso == "sin_orderflow"):
            await oye(pool, venue, t=t, segundos=59 if ultimo and caso == "orderflow_corto" else 60)
    sale_rc, sale = _lanza(tmp_path, check, journal, [""], unidad, tabla, prodsql=PSQL, DSN_DOBLE=base_propia, LINEAS="500")
    assert sale_rc == rc, sale
    if rc:
        assert "ROJO (VIVO): 1 minuto(s)" in sale and "07:16 caido=5s permite<=55 dice=60" in sale, sale
    else:
        assert "VERDE" in sale and "8 fila(s) de esos minutos dicen 60 y orderflow, que los oyo enteros, suma lo mismo" in sale, sale


def test_k52_el_probado_de_un_reinicio_no_es_mentira_y_fuera_de_el_es_uno_mas(banco):  # noqa: F811
    rc, sale = banco.corre("06:01", "12:00", REINICIO, {"08:10": "PROBADO", "09:15": "PROBADO"})
    assert rc == 0 and "3 buckets de un reinicio dicen 60 porque orderflow los oyo enteros" in sale, sale


def test_k52_con_uno_probado_y_otro_no_sigue_en_rojo(banco):  # noqa: F811
    rc, sale = banco.corre("06:01", "12:00", REINICIO, {("08:10", "BTCUSDT"): "PROBADO", ("08:10", "ETHUSDT"): "PROBADO"})
    assert rc == 1 and "1 buckets que solapan un reinicio pasan por completos: 08:10/SOLUSDT" in sale, sale


@pytest.mark.parametrize(("bybit", "cubre", "compra", "dice"), [
    ({}, 60, 2 * COMPRA, "PROBADO"), ({"segundos": 59}, 60, 2 * COMPRA, "60"), ({"definitivo": False}, 60, 2 * COMPRA, "60"),
    (None, 60, 2 * COMPRA, "60"), ({}, 60, 2 * COMPRA - 1, "60"), ({}, 48, 2 * COMPRA, "48"), ({}, None, 2 * COMPRA, "NULO")])
async def test_la_consulta_de_k52_solo_da_por_probado_el_total_de_los_dos(pool, bybit, cubre, compra, dice):  # noqa: F811
    texto = (CHECKS / "K52-el-minuto-corto.sh").read_text(encoding="utf-8")
    marca = re.search(r'^MARCA="(CASE WHEN .*?END)"; fi', texto, re.S | re.M).group(1)
    await fila(pool, "combined", cubre, compra, 2 * VENTA, 14, tabla="spot_trades_agg", symbol=SPOT)
    await oye(pool, "binance_spot")
    if bybit is not None:
        await oye(pool, "bybit_spot", **bybit)
    assert await pool.fetchval(f"SELECT {marca} FROM spot_trades_agg t") == dice


async def test_k52_no_da_por_probada_la_suma_de_una_sola_bolsa(pool):  # noqa: F811
    """La combinada con lo de Binance y nada mas: cuadra con lo que orderflow oyo de Binance, y de Bybit no lo oyo nadie."""
    marca = re.search(r'^MARCA="(CASE WHEN .*?END)"; fi', (CHECKS / "K52-el-minuto-corto.sh").read_text(encoding="utf-8"), re.S | re.M).group(1)
    await fila(pool, "combined", 60, COMPRA, VENTA, 7, tabla="spot_trades_agg", symbol=SPOT)
    await oye(pool, "binance_spot")
    assert await pool.fetchval(f"SELECT {marca} FROM spot_trades_agg t") == "60"
    await oye(pool, "bybit_spot", ())  # callada y oida entera: ahora si
    assert await pool.fetchval(f"SELECT {marca} FROM spot_trades_agg t") == "PROBADO"


# ----------------------------------------------------------------------------------------- las dos capturas, minuto a minuto (K108)
def _k108():
    spec = importlib.util.spec_from_file_location("k108_cap4", CHECKS / "K108-orderflow.py")
    k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k)
    return k


@pytest.mark.parametrize(("pares", "malos"), [
    ({0: (100, 100, 100, 100)}, []),
    ({0: (100, 100, 99, 99)}, []), ({0: (100, 100, 98.99, 99)}, [0]),  # el 1 % justo del minuto, y un poco mas
    ({0: (100, 100, 100, 50), 60: (100, 100, 100, 150)}, []),  # a caballo: lo que falta en uno sobra en el siguiente
    ({0: (100, 100, 100, 50), 60: (100, 100, 150, 100)}, [0, 60]),  # sobra en el otro lado: no es la misma
    ({0: (100, 100, 100, 50), 120: (100, 100, 100, 150)}, [0, 120]),  # ni el de dos minutos despues
    ({0: (100, 100, 100, 50), 60: (100, 100, 100, 100)}, [0]), ({0: (100, 100, 0, 0)}, [0])])
def test_k108_una_perdida_se_cuenta_y_una_operacion_a_caballo_no(pares, malos):
    pares = {("binance_usdm", "BTC", ts): tuple(Decimal(str(x)) for x in v) for ts, v in pares.items()}
    assert [ts for ts, _ in _k108().no_cuadran(pares).get(("binance_usdm", "BTC"), [])] == malos


def test_k108_mira_las_24_h_y_su_brazo_esta_en_la_lista():
    texto = (CHECKS / "K108-orderflow.py").read_text(encoding="utf-8")
    assert _k108().CAP_MINUTOS_DIA == 3 and '("a", minutos_del_dia)' in texto and "dos_capturas(_ts(fin - timedelta(hours=24)))" in texto


# ----------------------------------------------------------------------------------------- CAP-6: el 60 falso contra la vela de Binance (K108)
def test_k108_un_60_con_menos_del_99_de_su_vela_es_falso():
    k, cien = _k108(), Decimal(100)
    oido = [("BTC", 0, Decimal(99)), ("BTC", 60, Decimal("98.999")), ("ETH", 60, cien), ("BTC", 120, Decimal(5)), ("BTC", 180, Decimal(0))]
    velas = {("BTC", 0): cien, ("BTC", 60): cien, ("ETH", 60): cien, ("BTC", 180): Decimal(0)}
    assert k.minutos_falsos(oido, velas) == ([("BTC", 60, Decimal("0.98999"))], 1)
    assert k.minutos_falsos([], velas) == ([], 0)


MINUTOS = """INSERT INTO orderflow_minuto(ts, symbol, venue, compra_base, venta_base, compra_usd, venta_usd, compras, ventas, compra_grande_usd,
                venta_grande_usd, compras_grandes, ventas_grandes)
             SELECT $1::timestamptz - k * interval '1 minute', 'BTC', $2, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0 FROM generate_series(1, 180) k"""
OIDOS = """INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo)
           SELECT $1::timestamptz - k * interval '1 minute', $2, 'BTC', $3, 2, $4 FROM generate_series(0, 180) k"""
VELAS_HORA = """INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
                SELECT $1::timestamptz - k * interval '1 minute', 'BTCUSDT_PERP.A', '1min', 1, 1, 1, 1, CASE WHEN k = 120 THEN $2::float8 ELSE 2 END, 1, 1, 1
                  FROM generate_series(1, 180) k"""


@pytest.mark.parametrize(("vela", "de", "rojo", "dice"), [
    (2.1, ("binance_usdm", 60, True), True, "1 minutos de binance_usdm dicen 60 s"), (2.0, ("binance_usdm", 60, True), False, "180 minutos de 60 s"),
    (2.1, ("binance_usdm", 59, True), False, "ningun minuto de binance_usdm"), (2.1, ("binance_usdm", 60, False), False, "ningun minuto de binance_usdm"),
    (2.1, ("bybit_linear", 60, True), False, "ningun minuto de binance_usdm"), (None, ("binance_usdm", 60, True), False, "ningun minuto de binance_usdm")])
def test_k108_entero_dice_el_60_falso(tmp_path, vela, de, rojo, dice):
    """El check entero contra una base: la misma captura vieja calla (futures_trades_agg esta vacia) y la vela lo dice."""
    async def caso():
        async with esquema("orderflow_minuto", "orderflow_cobertura", "ohlcv") as (c, dsn):
            fin = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=5)
            await c.execute(OIDOS, fin, "coinbase_spot", 60, True)                               # el servicio esta vivo
            await c.execute(OIDOS, fin, *de)
            await c.execute(MINUTOS, fin, de[0])
            if vela is not None:
                await c.execute(VELAS_HORA, fin, vela)
            entorno = {**os.environ, "K108_SUJETO": "local", "K108_BASE": dsn, "K108_REPO": str(CHECKS.parents[1]), "K108_HARNESS": str(CHECKS.parent)}
            return await asyncio.to_thread(subprocess.run, [sys.executable, str(CHECKS / "K108-orderflow.py"), "juzga"], env=entorno, capture_output=True,
                                           text=True, timeout=300)
    p = asyncio.run(caso())
    salida = p.stdout + p.stderr
    assert dice in salida and ("dicen 60 s y no llegan al 99%" in salida) is rojo, salida

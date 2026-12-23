"""Fase 2 PR 1 (C4) · tools/archivo/restaura_liq.py devuelve los dias podados desde la copia liq-evento-*.psv.gz.

Ficheros inventados (nunca la copia real). Dos dias: uno sin particion y otro con parte de sus filas ya en la tabla.
Base desechable (TEST_DATABASE_URL con sql/schema.sql), cada prueba en su esquema.
"""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (RAIZ / "sql/schema.sql").read_text(encoding="utf-8")
_spec = importlib.util.spec_from_file_location("restaura_liq", RAIZ / "tools/archivo/restaura_liq.py")
restaura = importlib.util.module_from_spec(_spec)
sys.modules["restaura_liq"] = restaura  # @dataclass busca su modulo en sys.modules
_spec.loader.exec_module(restaura)

TABLA = ("SELECT ts, symbol, exchange, side, notional_usd, price, qty, event_id, avg_price "
         "FROM liquidations_realtime ORDER BY exchange, event_id")


_HOY: datetime  # el dia en que empieza la prueba, leido una vez: con las 00:00Z por medio, el de sus lineas y el de las particiones


@pytest.fixture
async def conn():
    global _HOY
    _HOY = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"restliq_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn)
    await c.execute(f'CREATE SCHEMA "{nombre}"')
    await c.execute(f'SET search_path TO "{nombre}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute(SCHEMA_SQL)
    for base in ("BTC", "SOL"):
        await c.execute("INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING", base)
    await c.execute("INSERT INTO symbols(symbol, base_asset) VALUES('BTCUSDT_PERP.A', 'BTC'), ('SOLUSDT_PERP.A', 'SOL') "
                    "ON CONFLICT DO NOTHING")
    await c.execute("SELECT ensure_temporal_partitions($1, 1, 1)", _HOY)
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await c.close()


def _lineas(dia: datetime, n: int) -> list[str]:
    """n eventos del dia, mitad binance (con avg_price) y mitad bybit (avg_price NULL, \\N en el COPY)."""
    out = []
    for i in range(n):
        ts = dia + timedelta(minutes=37 * i, seconds=1, microseconds=540000)
        sello = ts.strftime("%Y-%m-%d %H:%M:%S.%f").rstrip("0") + "+00"
        if i % 2:
            out.append(f"{sello}|SOLUSDT_PERP.A|bybit|short|{1234.5 + i}|{150.25 + i}|8.2|bybit:SOLUSDT:{i}:{dia:%d}|\\N")
        else:
            out.append(f"{sello}|BTCUSDT_PERP.A|binance|long|11192.292|74615.28|0.15|"
                       f"BTCUSDT_PERP.A:{int(ts.timestamp() * 1000)}:SELL:74615.28:0.15|74911.9")
    return out


def _escribe(directorio: Path, dia: datetime, lineas: list[str], *, sha_malo: bool = False) -> Path:
    f = directorio / f"liq-evento-{dia:%Y-%m-%d}.psv.gz"
    f.write_bytes(gzip.compress(("\n".join(lineas) + "\n").encode()))
    sha = hashlib.sha256(f.read_bytes()).hexdigest()
    if sha_malo:
        sha = sha[::-1]
    f.with_name(f.name + ".sha256").write_text(f"{sha}  {f.name}\n")
    return f


def _dia(dias_atras: int) -> datetime:
    return _HOY - timedelta(days=dias_atras)


async def _fila_tupla(conn: asyncpg.Connection) -> list[tuple]:
    return [tuple(r) for r in await conn.fetch(TABLA)]


async def _particion(conn: asyncpg.Connection, dia: datetime) -> bool:
    # en el esquema PROPIO: con search_path = propio, public, to_regclass a secas encuentra la particion del mismo dia
    # que otra prueba de la corrida haya dejado en public
    return await conn.fetchval("SELECT to_regclass(format('%I.%I', current_schema(), $1::text)) IS NOT NULL",
                               f"liquidations_realtime_p{dia:%Y%m%d}")


async def _prepara(conn: asyncpg.Connection, tmp_path: Path) -> tuple[datetime, datetime, list[str], list[str]]:
    ausente, parcial = _dia(5), _dia(1)
    la, lp = _lineas(ausente, 6), _lineas(parcial, 8)
    _escribe(tmp_path, ausente, la)
    _escribe(tmp_path, parcial, lp)
    # parte del dia parcial ya esta en la tabla, como la habria escrito el colector
    ya = [restaura._fila(linea, parcial.date()) for linea in lp[:3]]
    await conn.executemany(
        "INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id,avg_price) "
        "VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)", ya)
    return ausente, parcial, la, lp


async def test_c4_sha256_malo_para_sin_escribir(conn, tmp_path, capsys) -> None:
    ausente, parcial, _, _ = await _prepara(conn, tmp_path)
    _escribe(tmp_path, ausente, _lineas(ausente, 6), sha_malo=True)
    antes = await _fila_tupla(conn)
    assert await restaura.corre(conn, tmp_path, escribe=True, hasta=None, retencion_dias=400) == 2
    assert "PARA sin escribir nada" in capsys.readouterr().out
    assert await _fila_tupla(conn) == antes
    assert not await _particion(conn, ausente)


async def test_c4_gzip_roto_con_su_sha256_para_sin_escribir(conn, tmp_path) -> None:
    ausente, _, _, _ = await _prepara(conn, tmp_path)
    f = tmp_path / f"liq-evento-{ausente:%Y-%m-%d}.psv.gz"
    roto = f.read_bytes()[:-6]
    f.write_bytes(roto)
    f.with_name(f.name + ".sha256").write_text(f"{hashlib.sha256(roto).hexdigest()}  {f.name}\n")
    antes = await _fila_tupla(conn)
    assert await restaura.corre(conn, tmp_path, escribe=True, hasta=None, retencion_dias=400) == 2
    assert await _fila_tupla(conn) == antes


async def test_c4_sin_escribe_no_escribe_y_con_escribe_deja_la_union_una_vez(conn, tmp_path, capsys) -> None:
    ausente, parcial, la, lp = await _prepara(conn, tmp_path)
    antes = await _fila_tupla(conn)

    assert await restaura.corre(conn, tmp_path, escribe=False, hasta=None, retencion_dias=400) == 0
    salida = capsys.readouterr().out
    assert await _fila_tupla(conn) == antes
    assert not await _particion(conn, ausente)
    assert f"{ausente.date()}\tfichero=6\tinsertaria=6\tya_estaban=0\tparticion=falta" in salida
    assert f"{parcial.date()}\tfichero=8\tinsertaria=5\tya_estaban=3\tparticion=esta" in salida

    assert await restaura.corre(conn, tmp_path, escribe=True, hasta=None, retencion_dias=400) == 0
    salida = capsys.readouterr().out
    assert f"{ausente.date()}\tfichero=6\tinsertadas=6\tya_estaban=0\tparticion=creada" in salida
    assert f"{parcial.date()}\tfichero=8\tinsertadas=5\tya_estaban=3\tparticion=esta" in salida
    union = sorted({restaura._fila(x, ausente.date()) for x in la} | {restaura._fila(x, parcial.date()) for x in lp},
                   key=lambda t: (t[2], t[7]))
    assert await _fila_tupla(conn) == union
    assert await _particion(conn, ausente)

    assert await restaura.corre(conn, tmp_path, escribe=True, hasta=None, retencion_dias=400) == 0
    salida = capsys.readouterr().out
    assert "insertadas=0\tya_estaban=6" in salida and "insertadas=0\tya_estaban=8" in salida
    assert await _fila_tupla(conn) == union


async def test_c4_hasta_deja_fuera_los_dias_posteriores(conn, tmp_path, capsys) -> None:
    ausente, parcial, _, _ = await _prepara(conn, tmp_path)
    assert await restaura.corre(conn, tmp_path, escribe=True, hasta=ausente.date(), retencion_dias=400) == 0
    salida = capsys.readouterr().out
    assert str(ausente.date()) in salida and str(parcial.date()) not in salida


def _lineas_reales(dia: datetime) -> list[str]:
    """El formato de la copia REAL (inventadas): sello de decimas con +00 y el avg_price NULL VACIO, no \\N."""
    return [f"{dia:%Y-%m-%d} 00:00:57.3+00|BTCUSDT_PERP.A|binance|short|7461.528|74615.28|0.1|"
            f"BTCUSDT_PERP.A:{int(dia.timestamp() * 1000) + 57300}:BUY:74615.28:0.1|74611.5",
            f"{dia:%Y-%m-%d} 00:01:02.25+00|BTCUSDT_PERP.A|bybit|long|3730.764|74615.28|0.05|bybit:BTCUSDT:r1:{dia:%d}|"]


async def test_r1_c1_formato_real_avg_price_vacio_es_null(conn, tmp_path, capsys) -> None:
    dia = _dia(2)
    _escribe(tmp_path, dia, _lineas_reales(dia))
    assert await restaura.corre(conn, tmp_path, escribe=True, hasta=None, retencion_dias=400) == 0
    assert f"{dia.date()}\tfichero=2\tinsertadas=2\tya_estaban=0" in capsys.readouterr().out
    assert [(r[2], r[8]) for r in await _fila_tupla(conn)] == [("binance", 74611.5), ("bybit", None)]


@pytest.mark.parametrize("campo", range(8))
async def test_r1_c1_otro_campo_vacio_para_sin_escribir(conn, tmp_path, capsys, campo) -> None:
    dia = _dia(2)
    lineas = _lineas_reales(dia)
    partes = lineas[1].split("|")
    partes[campo] = ""
    _escribe(tmp_path, dia, [lineas[0], "|".join(partes)])
    assert await restaura.corre(conn, tmp_path, escribe=True, hasta=None, retencion_dias=400) == 2
    assert ":2: campo vacio" in capsys.readouterr().out
    assert await _fila_tupla(conn) == []
    assert not await _particion(conn, dia)


async def test_c4_rehusa_el_dia_que_la_retencion_volveria_a_podar(conn, tmp_path, capsys) -> None:
    viejo = _dia(31)
    _escribe(tmp_path, viejo, _lineas(viejo, 4))
    assert await restaura.corre(conn, tmp_path, escribe=True, hasta=None, retencion_dias=30) == 3
    assert f"{viejo.date()}\tREHUSADO" in capsys.readouterr().out
    assert await _fila_tupla(conn) == []
    assert not await _particion(conn, viejo)

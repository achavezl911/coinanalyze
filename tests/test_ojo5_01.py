"""OJO5-01. El informe semanal dice «SEMANA d1 .. d2», siete dias que acaban 24 h antes de ahora, y suma OCHO: las consultas
de operaciones, evaluaciones, gasto, partes e interruptor de tools/bot/semanal.py `cifras` no llevan `< hasta`. El octavo
dia lo vuelve a sumar el informe del lunes siguiente."""

import os
import subprocess
from datetime import UTC, datetime, timedelta

import asyncpg
from comun import base, carga_semanal  # noqa: F401

LUNES = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)  # la hora de su temporizador: Mon 12:00:00 UTC


async def _siembra(db, dias):
    """Un dia tranquilo por cada hora de `dias`: una operacion de +1 USD, una llamada de 0.10 USD y un parte."""
    for n, t in enumerate(dias):
        await db.execute("INSERT INTO bot_operacion (orden, symbol, cantidad, entrada, salida, pnl_usd, cerrada)"
                         " VALUES ($1, 'SOLUSDT', 1, 150, 151, 1.0, $2)", f"o{n}", t)
        await db.execute("INSERT INTO bot_llamada (ts, motivo, modelo, effort, tokens_entrada, tokens_salida, coste_usd, tope_usd)"
                         " VALUES ($1, 'pregunta', 'm', 'low', 1, 1, 0.10, 3)", t)
        await db.execute("INSERT INTO bot_evento (ts, tipo, enviada) VALUES ($1, 'parte', true)", t)


async def _cifras(db, monkeypatch, ahora):
    s = carga_semanal()
    esquema = await db.fetchval("SELECT current_schema()")

    def sql(q):  # el mismo psql -At -F'|' de harness/bin/prodsql, contra esta base
        r = subprocess.run(["psql", os.environ["TEST_DATABASE_URL"], "-X", "-At", "-F", "|", "-c", q], capture_output=True,
                           text=True, check=True, env=os.environ | {"PGOPTIONS": f"-c search_path={esquema},public -c timezone=UTC"})
        return [ln.split("|") for ln in r.stdout.splitlines() if ln.strip()]
    monkeypatch.setattr(s, "sql", sql)
    return s.cifras(int(ahora.timestamp() // 60))


async def test_control_un_dia_de_dentro_de_la_semana_cuenta_una_vez(base, monkeypatch):  # noqa: F811
    assert isinstance(base, asyncpg.Connection)
    await _siembra(base, [LUNES - timedelta(days=1, hours=2 + 24 * k) for k in range(7)])
    r = await _cifras(base, monkeypatch, LUNES)
    assert r["operaciones"]["cerradas"] == 7 and r["operaciones"]["pnl_usd"] == 7.0


async def test_la_semana_que_dice_es_la_que_suma(base, monkeypatch):  # noqa: F811
    """Una operacion el domingo a las 20:00Z: el informe del lunes 21 dice «.. 2026-12-20» y acaba a las 11:59Z del domingo."""
    await _siembra(base, [LUNES - timedelta(hours=16) - timedelta(days=k) for k in range(8)])  # del domingo 13 al domingo 20
    r = await _cifras(base, monkeypatch, LUNES)
    assert r["hasta"].startswith("2026-12-20")
    assert r["operaciones"]["cerradas"] == 7, f"SEMANA {r['desde']} .. {r['hasta']}: {r['operaciones']}, partes {r['partes']}"


async def test_dos_informes_seguidos_no_suman_dos_veces_la_misma_operacion(base, monkeypatch):  # noqa: F811
    await _siembra(base, [LUNES - timedelta(hours=16)])
    este = await _cifras(base, monkeypatch, LUNES)
    siguiente = await _cifras(base, monkeypatch, LUNES + timedelta(days=7))
    suma = este["operaciones"]["cerradas"] + siguiente["operaciones"]["cerradas"]
    assert suma == 1, f"una operacion real, {suma} en los dos informes"

"""T51-R, decisiones 1 y 4 · el escritor del registro COMO EL ROL DEL BOT, sobre el esquema aplicado como en produccion (psql, el
dueno de la base, sin superusuario), en un Postgres desechable; y un servidor que apunta las consultas lentas, en cuyo registro no
puede quedar un solo valor de una operacion. TODO ES INVENTADO."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path

import asyncpg
import pytest
from cluster_propio import cluster  # noqa: F401 - la fixture
from t51_apoyo import MIN, SEG, SIM, Bot, T, cerrada, ident, lectura, mercado, ms, velas_1m

from app.registro import contexto as cx
from app.registro import escritor

ESQUEMA = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"
BOT, DUENO, BASE = "coinalyze-ai", "coinalyze", "coinalyze"
NUEVE = {"spot_trades_agg": {"contado"}, "futures_trades_agg": {"futuros"},
         "derivados_vivo": {"oi_binance", "oi_bybit", "funding_binance", "funding_bybit"},
         "orderflow_celda": {"flujo"}, "orderflow_cobertura": {"flujo"}, "orderflow_minuto": {"empuja"}, "orderflow_minuto_hecha": {"empuja"},
         "libro_minuto": {"libro"}, "libro_cobertura": {"libro"}}
# lo que el esquema da al rol del bot, entero; el resto (ohlcv y las bot_*) se lo dio el operador a mano en 140
DEL_ESQUEMA = {"orderflow_cinta": {"SELECT"}, "bot_sombra": {"SELECT", "INSERT", "UPDATE"}, "bot_sombra_candidata": {"SELECT", "INSERT", "UPDATE"},
               "operacion_contexto": {"SELECT", "INSERT"}, "operacion_cierre": {"SELECT", "INSERT"}} | {t: {"SELECT"} for t in NUEVE}
DE_ANTES = 'GRANT SELECT ON ohlcv TO "coinalyze-ai"; GRANT SELECT, INSERT ON bot_evento, bot_operacion, bot_evaluacion, bot_crudo TO "coinalyze-ai"'
PRIVILEGIOS = """
SELECT c.relname, a.privilege_type FROM pg_class c, aclexplode(c.relacl) a
 WHERE a.grantee = '"coinalyze-ai"'::regrole AND c.relnamespace = 'public'::regnamespace
UNION SELECT c.relname, 'columna ' || a.privilege_type FROM pg_attribute t JOIN pg_class c ON c.oid = t.attrelid, aclexplode(t.attacl) a
 WHERE a.grantee = '"coinalyze-ai"'::regrole"""


async def _privilegios(c) -> dict:
    out: dict = {}
    for t, p in await c.fetch(PRIVILEGIOS):
        out.setdefault(t, set()).add(p)
    return out


@pytest.fixture(scope="module")
def base(cluster):  # noqa: F811
    """La base de 140: los dos roles, el esquema como lo aplica deploy-coinalyze y lo que el operador dio a mano."""
    async def roles():
        adm = await asyncpg.connect(cluster.dsn())
        await adm.execute(f'CREATE ROLE {DUENO} LOGIN NOSUPERUSER; CREATE ROLE "{BOT}" LOGIN NOSUPERUSER')
        await adm.execute(f"CREATE DATABASE {BASE} OWNER {DUENO} TEMPLATE template0")
        await adm.close()

    asyncio.run(roles())
    cluster.psql(BASE, DUENO, ESQUEMA)
    return cluster


@pytest.fixture
async def dueno(base):
    """Una conexion del dueno con el mercado de T plantado; al acabar, sin datos: las dos tablas del registro no se vacian (se
    rechaza), asi que cada prueba usa sus propias operaciones."""
    c = await asyncpg.connect(base.dsn(BASE, DUENO), server_settings={"timezone": "UTC"})
    if not await c.fetchval("SELECT to_regclass('orderflow_celda_t51')"):
        for par, s in SIM.items():
            await c.execute("INSERT INTO symbols(symbol, base_asset) VALUES ($1, $2) ON CONFLICT DO NOTHING", s, par[:3])
        for tabla in ("orderflow_celda", "orderflow_minuto", "derivados_vivo", "libro_minuto"):
            await c.execute(f"CREATE TABLE {tabla}_t51 PARTITION OF {tabla} DEFAULT")
        await mercado(c)
        await velas_1m(c, SIM["BTCUSDT"], T.replace(second=0), 24 * 60, 50000.0)
        await c.execute(DE_ANTES)
    yield c
    await c.close()


@pytest.fixture
async def como_el_bot(base, dueno):
    pool = await asyncpg.create_pool(base.dsn(BASE, BOT), min_size=1, max_size=2, server_settings={"timezone": "UTC"})
    yield pool
    await pool.close()


def _suya(n: int) -> str:
    """Otra operacion de BTC, un corto, n ms despues de T: ve el mismo mercado."""
    return ident(T + n * SEG / 1000, lado="Sell")


async def test_el_bot_puede_lo_suyo_y_de_mercado_solo_leer(base):
    """Los privilegios del rol del bot recien aplicado el esquema, uno a uno: ni uno menos ni uno mas."""
    c = await asyncpg.connect(base.dsn("postgres"))
    for sql in ("DROP DATABASE IF EXISTS limpia", f"CREATE DATABASE limpia OWNER {DUENO} TEMPLATE template0"):
        await c.execute(sql)
    await c.close()
    base.psql("limpia", DUENO, ESQUEMA)
    c = await asyncpg.connect(base.dsn("limpia"))
    try:
        assert await _privilegios(c) == DEL_ESQUEMA
        assert len(NUEVE) == 9 and not await c.fetchval(
            """SELECT count(*) FROM pg_auth_members WHERE member = '"coinalyze-ai"'::regrole""")
        base.psql("limpia", DUENO, ESQUEMA)  # y una segunda vez, como cada despliegue
        assert await _privilegios(c) == DEL_ESQUEMA
        # fallo plantado: un permiso de mas en cualquiera de las nueve se ve
        for t in NUEVE:
            await c.execute(f'GRANT UPDATE (symbol) ON {t} TO "{BOT}"')
            assert await _privilegios(c) != DEL_ESQUEMA, t
            await c.execute(f'REVOKE UPDATE (symbol) ON {t} FROM "{BOT}"')
        assert await _privilegios(c) == DEL_ESQUEMA
    finally:
        await c.close()


async def _apunta(pool, i: str, monkeypatch, t=T + 100 * SEG) -> tuple[Bot, dict | None]:
    bot = Bot(pool, {i: lectura(lado=-1, stop=51000.0, objetivo=48000.0)})
    monkeypatch.setattr(escritor.time, "time", lambda: t.timestamp())
    await bot.registro.tic()
    f = await pool.fetchval("SELECT contexto FROM operacion_contexto WHERE posicion = $1", i)
    return bot, json.loads(f) if f else None


async def test_el_escritor_como_el_rol_del_bot(como_el_bot, dueno, monkeypatch):
    """Con los permisos del esquema: todos los campos que tienen fuente, ok, a la primera; y el cierre. Y de las nueve, ni escribir."""
    i = _suya(0)
    bot, d = await _apunta(como_el_bot, i, monkeypatch)
    assert bot.dicho == [] and {k for k, v in d.items() if v["estado"] != "ok"} == set(cx.SIN_FUENTE)
    fin = T + 20 * MIN
    await cerrada(dueno, i, [(f"r{ms(T)}", 0.01, 50000, 49500, 4.4, fin)], 4.4, primera=lectura(lado=-1, stop=51000.0))
    monkeypatch.setattr(escritor.time, "time", lambda: (fin + timedelta(hours=2)).timestamp())
    await bot.registro.tic()
    r = await como_el_bot.fetchrow("SELECT neto_pb, motivo, duracion_min FROM operacion_cierre WHERE posicion = $1", i)
    assert (r["neto_pb"], r["motivo"], r["duracion_min"], bot.dicho) == (88.0, "otro", 20.0, [])
    for t in NUEVE:
        for sql in (f"DELETE FROM {t}", f"INSERT INTO {t} SELECT * FROM {t}", f"UPDATE {t} SET symbol = 'x'", f"TRUNCATE {t}"):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await como_el_bot.execute(sql)
    for t in ("operacion_contexto", "operacion_cierre"):
        for sql in (f"DELETE FROM {t}", f"UPDATE {t} SET version = 'x'", f"TRUNCATE {t}"):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await como_el_bot.execute(sql)


@pytest.mark.parametrize("n, tabla", list(enumerate(sorted(NUEVE), 1)))
async def test_falta_uno_de_los_nueve_y_se_ve(como_el_bot, dueno, monkeypatch, n, tabla):
    """Fallo plantado: sin ese permiso el escritor no apunta la operacion, lo dice, y pasados 15 min la deja sin SUS campos."""
    i = _suya(n)
    await dueno.execute(f'REVOKE SELECT ON {tabla} FROM "{BOT}"')
    try:
        bot, d = await _apunta(como_el_bot, i, monkeypatch)
        assert d is None and bot.dicho == [("REGISTRO", "1 sin apuntar: FuenteCaida", escritor.OP)]
        monkeypatch.setattr(escritor, "REINTENTA_S", 0)
        _, d = await _apunta(como_el_bot, i, monkeypatch, T + 200 * SEG)
        caidos = {k for k, v in d.items() if "InsufficientPrivilegeError" in v.get("motivo", "")}
        assert caidos == ({"contado", "futuros"} if tabla.endswith("_trades_agg") else NUEVE[tabla])
    finally:
        await dueno.execute(f'GRANT SELECT ON {tabla} TO "{BOT}"')

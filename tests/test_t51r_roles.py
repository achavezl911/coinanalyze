"""T51-R, decisiones 1 y 4 · el escritor del registro COMO EL ROL DEL BOT, sobre el esquema aplicado como en produccion (psql, el
dueno de la base, sin superusuario), en un Postgres desechable; y un servidor que apunta las consultas lentas, en cuyo registro no
puede quedar un solo valor de una operacion. TODO ES INVENTADO."""

from __future__ import annotations

import asyncio
import json
import re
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


# ------------------------------------------------------------------------------------- el registro del servidor (decision 4)
def _valores(texto: str) -> list[str]:
    """Lo que de una operacion se veria en el registro del servidor: su identificador, sus precios, su hora, su resultado."""
    return re.findall(rf"{str(ms(T))[:9]}\d+|50123\.5|49001\.5|52002\.5|0\.0137|{T:%Y-%m-%d %H:%M}|contexto-1|-7\.7", texto)


@pytest.fixture
async def lento(base, dueno):
    """El rol del bot, con el umbral de 140 (1000 ms, los parametros enteros), y un disparador que hace lento cada INSERT."""
    adm = await asyncpg.connect(base.dsn(BASE))
    await adm.execute(f'ALTER ROLE "{BOT}" SET log_min_duration_statement = 1000')
    await adm.execute("CREATE OR REPLACE FUNCTION tarda() RETURNS trigger LANGUAGE plpgsql AS"
                      " $$ BEGIN PERFORM pg_sleep(current_setting('t51.tarda')::float8); RETURN NEW; END $$")
    for t in ("operacion_contexto", "operacion_cierre"):
        await adm.execute(f"CREATE TRIGGER tarda BEFORE INSERT ON {t} FOR EACH ROW EXECUTE FUNCTION tarda()")

    async def pon(s: float, **mas):
        for k, v in ({"t51.tarda": s} | mas).items():
            await adm.execute(f"ALTER ROLE \"{BOT}\" SET {k} = '{v}'")

    await pon(0)
    try:
        yield pon
    finally:
        for t in ("operacion_contexto", "operacion_cierre"):
            await adm.execute(f"DROP TRIGGER tarda ON {t}")
        await adm.execute(f'ALTER ROLE "{BOT}" RESET ALL')
        await adm.close()


async def _tic(base, i: str, t, monkeypatch, bot: Bot | None = None) -> Bot:
    pool = await asyncpg.create_pool(base.dsn(BASE, BOT), min_size=1, max_size=1, server_settings={"timezone": "UTC"})
    try:
        bot = bot or Bot(None, {i: lectura(lado=-1, entrada=50123.5, stop=51000.0, objetivo=49001.5, cantidad=0.0137)})
        bot.db = pool
        monkeypatch.setattr(escritor.time, "time", lambda: t.timestamp())
        await bot.registro.tic()
    finally:
        await pool.close()
    return bot


@pytest.mark.parametrize("n, tarda", [(20, 0.9), (21, 1.2)])
async def test_un_insert_lento_se_corta_y_no_deja_un_valor(base, dueno, lento, monkeypatch, n, tarda):
    """0,9 y 1,2 s: el INSERT se corta antes del umbral del servidor y vuelve en la pasada siguiente; en su registro no hay nada."""
    i, fin = _suya(n), T + 20 * MIN
    donde = base.log.stat().st_size
    nuevo = lambda: base.log.read_text(encoding="utf-8")[donde:]  # noqa: E731
    hay = lambda t: dueno.fetchval(f"SELECT count(*) FROM {t} WHERE posicion = $1", i)  # noqa: E731
    await lento(tarda)
    bot = await _tic(base, i, T + 100 * SEG, monkeypatch)
    assert await hay("operacion_contexto") == 0 and bot.dicho == [("REGISTRO", "1 sin apuntar: QueryCanceledError", escritor.OP)]
    await _tic(base, i, T + 160 * SEG, monkeypatch, bot)
    assert await hay("operacion_contexto") == 0
    await lento(0)
    await _tic(base, i, T + 220 * SEG, monkeypatch, bot)  # cortada dos veces, y vuelve en la siguiente: no espera 2, 4, 8 min
    assert await hay("operacion_contexto") == 1
    await cerrada(dueno, i, [(f"lenta{n}", 0.0137, 50123.5, 50600.5, -7.7, fin)], -7.7, primera=lectura(lado=-1))
    await lento(tarda)
    await _tic(base, i, fin + timedelta(hours=2), monkeypatch, bot)
    assert await hay("operacion_cierre") == 0
    await lento(0)
    await _tic(base, i, fin + timedelta(hours=2, minutes=1), monkeypatch, bot)
    assert await hay("operacion_cierre") == 1
    texto = nuevo()
    assert texto.count("canceling statement due to statement timeout") == 3 and _valores(texto) == []


async def test_fallo_plantado_con_el_tope_de_antes_se_ve(base, dueno, lento, monkeypatch):
    """Con 2 s fijos, el INSERT de 1,2 s acaba y el servidor escribe la operacion entera: la prueba de arriba mira donde debe."""
    donde = base.log.stat().st_size
    monkeypatch.setattr(escritor, "tope_ms", lambda ajustes: 2000)
    await lento(1.2)
    await _tic(base, _suya(22), T + 100 * SEG, monkeypatch)
    assert len(set(_valores(base.log.read_text(encoding="utf-8")[donde:]))) >= 4


@pytest.mark.parametrize("n, ajustes, escribe", [(23, {"log_min_duration_statement": "0"}, False), (24, {"log_statement": "mod"}, False),
                                                 (25, {"log_parameter_max_length": "0"}, True), (26, {"log_min_duration_statement": "-1"}, True)])
async def test_el_umbral_se_lee_del_servidor(base, dueno, lento, monkeypatch, n, ajustes, escribe):
    """Una base que lo apunta todo no recibe ningun valor; una que no apunta parametros deja los 2 s de siempre (tarda 1,2)."""
    i, donde = _suya(n), base.log.stat().st_size
    await lento(1.2 if escribe else 0, **ajustes)
    bot = await _tic(base, i, T + 100 * SEG, monkeypatch)
    assert await dueno.fetchval("SELECT count(*) FROM operacion_contexto WHERE posicion = $1", i) == escribe
    assert bot.dicho == ([] if escribe else [("REGISTRO", "1 sin apuntar: LaBaseLoApunta", escritor.OP)])
    assert _valores(base.log.read_text(encoding="utf-8")[donde:]) == []


def test_tope_en_los_bordes():
    todo = {"log_min_duration_statement": "1000", "log_min_duration_sample": "-1", "log_statement_sample_rate": "1",
            "log_transaction_sample_rate": "0", "log_statement": "none", "log_parameter_max_length": "-1", "log_parameter_max_length_on_error": "0"}
    tope = lambda **k: escritor.tope_ms(todo | k)  # noqa: E731
    assert tope() == 800 and tope(log_min_duration_statement="5000") == 2000 and tope(log_min_duration_sample="500") == 400
    assert tope(log_min_duration_sample="500", log_statement_sample_rate="0") == 800
    assert tope(log_min_duration_statement="63") == 50 and tope(log_parameter_max_length="0", log_statement="all") == 2000
    for malo in ({"log_min_duration_statement": "62"}, {"log_statement": "all"}, {"log_transaction_sample_rate": "0.1"},
                 {"log_parameter_max_length_on_error": "-1"}, {"log_parameter_max_length_on_error": "9", "log_parameter_max_length": "0"}):
        with pytest.raises(escritor.LaBaseLoApunta):
            tope(**malo)


def test_sin_initdb_en_la_ci_es_un_fallo(monkeypatch):
    import cluster_propio

    # se recogen las dos: un salto que se escapa de raises(fail) no pone la prueba en rojo, la salta
    for ci, es in (("true", pytest.fail.Exception), ("", pytest.skip.Exception)):
        monkeypatch.setenv("GITHUB_ACTIONS", ci)
        with pytest.raises((pytest.fail.Exception, pytest.skip.Exception), match="no hay initdb") as que:
            cluster_propio.sin_initdb()
        assert que.type is es, ci

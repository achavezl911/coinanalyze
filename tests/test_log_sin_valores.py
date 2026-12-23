"""LOG-1 · el log de Postgres guarda el texto de una sentencia lenta o fallida y ninguno de sus valores.

Un Postgres 17 de verdad (cluster propio, SQL_ASCII como 140) con el fichero deploy/140/postgresql/10-coinalyze-recarga.conf
en su conf.d y deploy/140/roles.sql aplicado; escribe el codigo del bot con su rol y con cifras inventadas. Lentas: un
disparador que duerme algo mas del umbral. Falladas: una cifra que no es finita, un JSON que Postgres rechaza y una clave
repetida (las sentencias del bot llevan ON CONFLICT o clave al azar: el indice unico que choca lo planta la prueba).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path

import asyncpg
import pytest

from app.bot import servicio as sv

RAIZ = Path(__file__).resolve().parents[1]
CONF = RAIZ / "deploy/140/postgresql/10-coinalyze-recarga.conf"
ROLES = RAIZ / "deploy/140/roles.sql"
K127 = RAIZ / "harness/checks/K127-la-configuracion-de-postgres-que-deriva.sh"
ROL = "coinalyze-ai"
LENTAS = ("bot_operacion", "bot_crudo", "bot_evaluacion", "bot_evento", "bot_estado", "bot_llamada")
# Todo inventado. Ninguna de estas cadenas sale en el texto de una sentencia.
ORDEN, PREGUNTA = "ORDEN-INVENTADA-7731", "pregunta inventada 5519"
VALORES = (ORDEN, PREGUNTA, "0.73191", "61234.5678", "60111.4321", "62345.6789", "87.6543", "BTCUSDT:Buy:774411")
VIDA = "BTCUSDT:Buy:774411"
CIERRE = {"orderId": ORDEN, "symbol": "BTCUSDT", "closedSize": "0.73191", "avgEntryPrice": "61234.5678",
          "avgExitPrice": "62345.6789", "closedPnl": "-87.6543", "leverage": "13", "stopLoss": "60111.4321",
          "createdTime": "1795000000000", "updatedTime": "1795000600000", "fillCount": "2"}


class Banco:
    """El cluster del banco de carga (tools/banco_carga/banco.py) con lo que el dueno instala en 140."""

    def __init__(self, padre: Path):
        self.c = runpy.run_path(str(RAIZ / "tools/banco_carga/banco.py"))["Cluster"](padre, 5432)
        self.log = self.c.raiz / "pg.log"
        self.confd = self.c.datos / "conf.d"

    def psql(self, *args: str, usuario: str = "banco") -> str:
        r = subprocess.run([str(self.c.bin / "psql"), "-h", str(self.c.raiz), "-U", usuario, "-d", "banco", "-XAtq",
                            "-v", "ON_ERROR_STOP=1", *args], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def recarga(self):
        """Como coin-op pg-conf-instala: el fichero en conf.d y un reload, sin reiniciar."""
        antes = self.psql("-c", "SELECT pg_conf_load_time()")
        self.c._pg("pg_ctl", "-D", str(self.c.datos), "reload")
        for _ in range(200):
            if self.psql("-c", "SELECT pg_conf_load_time()") != antes:
                break
            self.psql("-c", "SELECT pg_sleep(0.05)")
        assert self.psql("-c", "SELECT count(*) FROM pg_file_settings WHERE error IS NOT NULL") == "0"

    async def monta(self):
        await (await self.c.prepara()).close()

    @contextlib.asynccontextmanager
    async def bot(self):
        """Un Bot sin red, con su rol y el pool de app/bot/servicio.py:principal."""
        async with asyncpg.create_pool(host=str(self.c.raiz), port=5432, user=ROL, database="banco", min_size=1, max_size=4,
                                       server_settings={"application_name": "coinalyze-bot"}) as db:
            bot = sv.Bot({"ANTHROPIC_API_KEY": "clave-inventada"}, db, None)

            async def manda(texto):
                return True
            bot.manda = manda
            yield bot

    @contextlib.contextmanager
    def log_de(self):
        """Lo que el log gana dentro del bloque, en una lista de un solo texto."""
        desde, visto = self.log.stat().st_size, []
        yield visto
        visto.append(self.log.read_bytes()[desde:].decode())


@pytest.fixture(scope="module")
def banco():
    # postgres (como root, sus binarios van como postgres) tiene que poder entrar en la carpeta.
    padre = Path(tempfile.mkdtemp(prefix="log1-"))
    padre.chmod(0o755)
    b = Banco(padre)
    try:
        b.c.arranca()
        asyncio.run(b.monta())
        b.psql("-c", f'CREATE ROLE "{ROL}" LOGIN')
        b.psql("-c", f'GRANT SELECT, INSERT, UPDATE ON {", ".join(LENTAS)} TO "{ROL}"')
        b.confd.mkdir()
        shutil.copy(CONF, b.confd)
        with (b.c.datos / "postgresql.conf").open("a") as f:
            f.write("include_dir = 'conf.d'\n")
        b.recarga()
        b.psql("-f", str(ROLES))
        yield b
    finally:
        b.c.para()
        shutil.rmtree(padre, ignore_errors=True)


@pytest.fixture
def dormidas(banco):
    """Cada escritura en las tablas del bot tarda algo mas que log_min_duration_statement."""
    umbral = int(banco.psql("-c", "SELECT setting FROM pg_settings WHERE name = 'log_min_duration_statement'"))
    assert umbral == 1000
    banco.psql("-c", "CREATE FUNCTION duerme() RETURNS trigger LANGUAGE plpgsql AS"
                     f" 'BEGIN PERFORM pg_sleep({umbral / 1000 + 0.05}); RETURN NEW; END'")
    for t in LENTAS:
        banco.psql("-c", f"CREATE TRIGGER a_duerme BEFORE INSERT ON {t} FOR EACH ROW EXECUTE FUNCTION duerme()")
    yield
    banco.psql("-c", "DROP FUNCTION duerme CASCADE")


@pytest.fixture
def limpias(banco):
    """Las tablas del bot vacias (son de solo anadir: sin sus disparadores mientras se vacian)."""
    yield
    banco.psql("-c", "SET session_replication_role = replica; "
                     + "".join(f"DELETE FROM {t}; " for t in LENTAS))


def valores_en(texto: str) -> list[str]:
    return [v for v in VALORES if v in texto]


async def escribe_todo(banco, monkeypatch):
    async def llama(*a, **k):
        return {"llamada": True, "entrada": 10, "salida": 5, "coste": 0.01, "estimado": False, "texto": PREGUNTA,
                "error": None, "cache": None, "ms": 9}
    monkeypatch.setattr(sv.llm, "llama", llama)
    async with banco.bot() as bot:
        nuevas = set()
        await bot._registra_cierres([CIERRE], nuevas)  # bot_operacion y bot_crudo
        assert nuevas == {"BTCUSDT"}
        bot.evaluadas[VIDA] = {"veredicto": "A FAVOR", "posicion": {}}
        await bot.cierre(VIDA, {"pnl": -87.6543, "ordenes": [ORDEN], "nota": ""})  # bot_evaluacion
        await bot.evento("stop", "BTC", None, True, detalle={"stop": 60111.4321, "cantidad": 0.73191})  # bot_evento
        r = await bot.opus("pregunta", PREGUNTA)  # bot_llamada
        assert r["id"]
        bot.cierres_pendientes[VIDA] = {"pnl": -87.6543}
        await bot.latido()  # bot_estado
        assert bot.estado["errores"] == {}, bot.estado["errores"]


@pytest.fixture(params=["con_terse", "sin_terse"])
def rol(banco, request):
    """terse tambien calla la linea de parametros: cada ajuste tiene que bastar solo (en 140 no llegan a la vez)."""
    if request.param == "sin_terse":
        banco.psql("-c", f'ALTER ROLE "{ROL}" RESET log_error_verbosity')
    yield
    banco.psql("-f", str(ROLES))


async def test_una_escritura_lenta_del_bot_deja_su_texto_y_ningun_valor(banco, rol, dormidas, limpias, monkeypatch):
    with banco.log_de() as visto:
        await escribe_todo(banco, monkeypatch)
    duraciones = [ln for ln in visto[0].splitlines() if " duration: " in ln]
    for t in LENTAS:
        assert banco.psql("-c", f"SELECT count(*) FROM {t}") != "0", t
        assert any(f"INSERT INTO {t} (" in ln and "$1" in ln for ln in duraciones), (t, visto[0])
    assert valores_en(visto[0]) == []


async def test_una_escritura_rapida_no_deja_nada(banco, limpias, monkeypatch):
    with banco.log_de() as visto:
        await escribe_todo(banco, monkeypatch)
    assert "duration: " not in visto[0] and valores_en(visto[0]) == []


async def fallan(banco) -> None:
    async with banco.bot() as bot:
        with pytest.raises(asyncpg.CheckViolationError) as e:  # la cifra que no es finita: «Failing row contains (...)»
            await bot._registra_cierres([CIERRE | {"closedPnl": "nan"}], set())
        assert ORDEN in e.value.detail  # el bot conserva su diagnostico: solo calla el log
        await bot.en_crudo("fila", "BTCUSDT", {"avgEntryPrice": 61234.5678, "size": float("nan")})  # JSON invalido: CONTEXT
        assert "registro crudo" in str(bot.estado["errores"])
        await bot.en_crudo("fila", "BTCUSDT", {"orderId": ORDEN, "size": 0.73191})
        await bot.en_crudo("fila", "BTCUSDT", {"orderId": ORDEN, "size": 0.73191})  # repetida: «Key (...)=(...)»


@pytest.fixture
def indice(banco):
    banco.psql("-c", "CREATE UNIQUE INDEX log1_unico ON bot_crudo ((detalle->>'orderId'), (detalle->>'size'))")
    yield
    banco.psql("-c", "DROP INDEX log1_unico")


FALLOS = ('new row for relation "bot_operacion" violates check constraint', "invalid input syntax for type json",
          'duplicate key value violates unique constraint "log1_unico"')


async def test_una_escritura_fallida_del_bot_deja_su_error_y_ningun_valor(banco, indice, limpias):
    with banco.log_de() as visto:
        await fallan(banco)
    for error in FALLOS:
        assert visto[0].count(error) == 1, visto[0]
    assert visto[0].count("STATEMENT:  INSERT INTO bot_") == 3
    assert valores_en(visto[0]) == []
    assert "DETAIL:" not in visto[0] and "CONTEXT:" not in visto[0]


async def test_los_demas_roles_conservan_el_detalle_sin_los_parametros(banco):
    c = await banco.c.conecta()
    try:
        with banco.log_de() as visto, pytest.raises(asyncpg.CheckViolationError):
            await c.execute("INSERT INTO bot_estado (clave, ts, estado) VALUES ($1, now(), $2::jsonb)", "otra-clave", "{}")
    finally:
        await c.close()
    assert "DETAIL:  Failing row contains (otra-clave, " in visto[0]
    assert "with parameters" not in visto[0] and "CONTEXT:" not in visto[0], visto[0]


async def test_el_detector_ve_los_valores_sin_los_ajustes(banco, dormidas, indice, limpias, monkeypatch):
    """El mismo banco con lo que 140 sirve hoy: si aqui no salieran, los ceros de arriba no dirian nada."""
    control = banco.confd / "99-control.conf"
    control.write_text("log_parameter_max_length = -1\n")
    banco.recarga()
    banco.psql("-c", f'ALTER ROLE "{ROL}" RESET log_error_verbosity')
    try:
        with banco.log_de() as lentas:
            await escribe_todo(banco, monkeypatch)
        banco.psql("-c", "SET session_replication_role = replica; DELETE FROM bot_crudo; DELETE FROM bot_operacion")
        with banco.log_de() as fallidas:
            await fallan(banco)
    finally:
        control.unlink()
        banco.recarga()
        banco.psql("-f", str(ROLES))
    assert set(valores_en(lentas[0])) == set(VALORES)
    assert "Failing row contains (" + ORDEN in fallidas[0] and f"=({ORDEN}, 0.73191) already exists" in fallidas[0]


@pytest.fixture
def k127(banco, tmp_path):
    prod, sql = tmp_path / "prod", tmp_path / "prodsql"
    prod.write_text("#!/bin/sh\necho ausente\n")
    sql.write_text(f"#!/bin/sh\nexec '{banco.c.bin}/psql' -h '{banco.c.raiz}' -U coinalyze_ro -d banco -XAtq"
                   ' -v ON_ERROR_STOP=1 -c "$1"\n')
    for f in (prod, sql):
        f.chmod(0o755)

    def corre():
        r = subprocess.run([K127], env=dict(os.environ, K127_PROD=str(prod), K127_PRODSQL=str(sql)),
                           capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout + r.stderr
    return corre


def test_k127_dice_que_estan_en_vigor_con_el_rol_de_lectura(banco, k127):
    rc, out = k127()
    assert (rc, out) == (0, "AMBAR: 20-coinalyze-reinicio.conf sin instalar\n")


@pytest.mark.parametrize(("ajuste", "valor"), [
    ("log_parameter_max_length", "-1"), ("log_parameter_max_length", "1"),
    ("log_parameter_max_length_on_error", "-1"), ("log_parameter_max_length_on_error", "1"),
])
def test_k127_rojo_con_un_solo_ajuste_distinto(banco, k127, ajuste, valor):
    control = banco.confd / "99-control.conf"
    control.write_text(f"{ajuste} = {valor}\n")
    banco.recarga()
    try:
        rc, out = k127()
    finally:
        control.unlink()
        banco.recarga()
    assert rc == 1 and out == f"ROJO: {ajuste} esperado 0, servido {valor} B\n"


@pytest.mark.parametrize(("pone", "servido"), [
    (f'ALTER ROLE "{ROL}" RESET log_error_verbosity', ""),
    (f"ALTER ROLE \"{ROL}\" SET log_error_verbosity = 'default'", "log_error_verbosity=default"),
    (f'ALTER ROLE "{ROL}" SET log_parameter_max_length = -1', "log_error_verbosity=terse log_parameter_max_length=-1"),
    (f'ALTER ROLE "{ROL}" IN DATABASE banco SET log_error_verbosity = verbose',
     "log_error_verbosity=terse log_error_verbosity=verbose"),
    ("ALTER DATABASE banco SET log_parameter_max_length = 64", "log_error_verbosity=terse log_parameter_max_length=64"),
], ids=["sin_poner", "otro_valor", "parametros", "rol_en_base", "base"])
def test_k127_rojo_si_algo_pisa_al_rol_del_bot(banco, k127, pone, servido):
    banco.psql("-c", pone)
    try:
        rc, out = k127()
    finally:
        banco.psql("-c", f'ALTER ROLE "{ROL}" IN DATABASE banco RESET ALL', "-c", f'ALTER ROLE "{ROL}" RESET ALL',
                   "-c", "ALTER DATABASE banco RESET log_parameter_max_length", "-f", str(ROLES))
    assert rc == 1 and f"rol {ROL} esperado 'log_error_verbosity=terse', servido '{servido}'" in out, out


def test_roles_se_repite_igual_y_sin_el_rol_del_bot_no_falla(banco):
    lee = "SELECT rolname, rolconfig FROM pg_roles WHERE rolname LIKE 'coinalyze%' ORDER BY 1"
    antes = banco.psql("-c", lee)
    assert f"{ROL}|{{log_error_verbosity=terse}}" in antes
    banco.psql("-f", str(ROLES))
    assert banco.psql("-c", lee) == antes
    banco.psql("-c", f'ALTER ROLE "{ROL}" RENAME TO log1_apartado')
    try:
        banco.psql("-f", str(ROLES))
        assert banco.psql("-c", f"SELECT count(*) FROM pg_roles WHERE rolname = '{ROL}'") == "0"
    finally:
        banco.psql("-c", f'ALTER ROLE log1_apartado RENAME TO "{ROL}"')

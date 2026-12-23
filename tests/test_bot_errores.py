"""LOG-1-R · lo que el bot y su vigia escriben de un error: que paso, y ninguno de los valores ni de las claves.

Los errores de la base son de verdad: el codigo del bot, con su rol, contra el Postgres propio de test_log_sin_valores. Se mira
en los cuatro sitios: el log del servidor, el journal, bot_estado y /estado.
"""

from __future__ import annotations

import ast
import asyncio
import io
import logging
from datetime import UTC, datetime
from pathlib import Path

import asyncpg
import httpx
import pytest
from test_log_sin_valores import (  # noqa: F401 - banco, dormidas y limpias son fixtures
    CIERRE,
    ORDEN,
    VALORES,
    banco,
    dormidas,
    escribe_todo,
    limpias,
    valores_en,
)

from app.bot import servicio as sv
from app.bot import vigia

BOT = Path(sv.__file__).parent
TOKEN = "7731000111:TOKEN-INVENTADO-DE-TELEGRAM-55190002"


@pytest.fixture
def journal():
    """Lo que main() manda al journal: el registro de app.bot con su Formato."""
    h = logging.StreamHandler(io.StringIO())
    h.setFormatter(sv.Formato("%(levelname)s %(name)s %(message)s"))
    antes = sv.log.level
    sv.log.addHandler(h)
    sv.log.setLevel(logging.INFO)
    yield h.stream
    sv.log.removeHandler(h)
    sv.log.setLevel(antes)


async def lanza(bot, coro, nombre):
    """Por donde pasan de verdad las tareas: Bot.lanza, que anota lo que se le cae."""
    await asyncio.gather(bot.lanza(coro, nombre))


async def latido_en_su_minuto(bot, monkeypatch):
    async def nada():
        return None
    for paso in ("recarga", "tic_centinela", "tic_parte", "tic_informe", "tic_historial", "tic_sombra"):
        monkeypatch.setattr(bot, paso, nada)
    await bot.tic_minuto()


def sin_laboratorio(bot):
    async def api(ruta):
        raise LookupError("no evaluable: la API del laboratorio no contesta (ConnectError)")
    bot.api = api


@pytest.fixture
def unico(banco):  # noqa: F811
    banco.psql("-c", "CREATE UNIQUE INDEX log1r_unico ON bot_estado ((estado->>'orden'))")
    yield
    banco.psql("-c", "DROP INDEX log1r_unico")


async def test_fallan_las_escrituras_y_nadie_escribe_un_valor(banco, unico, limpias, journal, monkeypatch, capsys):  # noqa: F811
    with banco.log_de() as log:
        async with banco.bot() as bot:
            sin_laboratorio(bot)
            # la fila rechazada: «Failing row contains (ORDEN..., 0.73191, ...)»
            await lanza(bot, bot._registra_cierres([CIERRE | {"closedPnl": "nan"}], set()), "cierres")
            # lo que no sale ni de casa: asyncpg ensena el valor en su primera linea
            await lanza(bot, bot._registra_cierres([CIERRE | {"symbol": 87.6543}], set()), "tipo")
            await bot.evento("stop", ORDEN, None, True, lado=7, detalle={"stop": 60111.4321})
            # la clave repetida: «Key ((estado ->> 'orden'))=(ORDEN...) already exists»
            await vigia.en_la_base(bot.db, vigia.B.estado_vigia(bot.db, datetime.now(UTC), sv.js({"orden": ORDEN})))
            bot.estado["orden"] = ORDEN
            await latido_en_su_minuto(bot, monkeypatch)
            repetida = dict(bot.estado["errores"]["BASE latido"])
            await vigia.en_la_base(bot.db, vigia.B.evento_vigia(bot.db, sv.js({"orden": ORDEN})))  # esta entra
            async with bot.db.acquire() as c, c.transaction():
                await c.execute("UPDATE bot_estado SET clave = 'bot' WHERE clave = 'vigia'")
            await vigia.en_la_base(bot.db, vigia.B.estado_vigia(bot.db, datetime.now(UTC), sv.js({"orden": ORDEN})))
            # el JSON que Postgres rechaza
            bot.estado["orden"] = float("nan")
            await latido_en_su_minuto(bot, monkeypatch)
            del bot.estado["orden"]
            errores = {k: v["texto"] for k, v in bot.estado["errores"].items()}
            await bot.latido()
            responde = await bot.atiende("/estado")
            guardado = await bot.db.fetchval("SELECT estado::text FROM bot_estado WHERE clave = 'bot'")
    dichos = {"log": log[0], "journal": journal.getvalue(), "vigia": capsys.readouterr().out, "bot_estado": guardado,
              "/estado": responde, "repetida": repetida["texto"]}
    assert {k: valores_en(v) for k, v in dichos.items()} == dict.fromkeys(dichos, [])
    for k, v in dichos.items():
        assert "DETAIL" not in v and "HINT" not in v and "CONTEXT" not in v, k
    # y cada uno sigue diciendo que paso
    assert errores == {
        "BASE cierres": 'cierres: CheckViolationError new row for relation "bot_operacion" violates check constraint'
                        ' "bot_operacion_pnl_usd_check"',
        "BASE tipo": "tipo: DataError invalid input for query argument $2 (expected str, got float)",
        "BASE registro stop": 'no registro el evento stop: CheckViolationError new row for relation "bot_evento" violates check'
                              ' constraint "bot_evento_lado_check"',
        "BASE latido": "latido: InvalidTextRepresentationError invalid input syntax for type json"}
    clave = 'UniqueViolationError duplicate key value violates unique constraint "log1r_unico"'
    assert repetida["texto"] == f"latido: {clave}"
    assert dichos["vigia"] == f"CAUSA=VIGIA_BASE {clave}\n"
    for t in (*errores.values(), repetida["texto"]):
        assert f"CAUSA=BASE {t}\n" in dichos["journal"]
    assert "BASE latido (" in responde and "BASE cierres (" in responde


async def test_una_escritura_lenta_no_deja_valores_en_ningun_sitio(banco, dormidas, limpias, journal, monkeypatch):  # noqa: F811
    with banco.log_de() as log:
        await escribe_todo(banco, monkeypatch)
        async with banco.bot() as bot:
            sin_laboratorio(bot)
            responde = await bot.atiende("/estado")
            errores = await bot.db.fetchval("SELECT (estado->'errores')::text FROM bot_estado WHERE clave = 'bot'")
    assert " duration: " in log[0] and errores == "{}"
    assert [valores_en(x) for x in (log[0], journal.getvalue(), responde)] == [[], [], []]


async def _peticion(url="http://127.0.0.1:1", manejador=None, **k):
    async with httpx.AsyncClient(transport=httpx.MockTransport(manejador) if manejador else None) as h:
        (await h.get(url, timeout=0.5, **k)).raise_for_status()


async def _con_cabecera():
    """h11 solo mira la cabecera con la conexion abierta. Una clave con un espacio al final en el fichero de entorno basta."""
    s = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    async with s:
        await _peticion(f"http://127.0.0.1:{s.sockets[0].getsockname()[1]}", headers={"X-BAPI-API-KEY": "INVENTADA "})


async def _calla():
    async with asyncio.timeout(0.01):
        await asyncio.sleep(5)


def _agota(r):
    raise httpx.ReadTimeout("", request=r)


@pytest.mark.parametrize(("coro", "clave", "dice"), [
    (_peticion, "API_140 x", "x: ConnectError All connection attempts failed"),
    (lambda: _peticion(manejador=_agota), "API_140 x", "x: ReadTimeout "),
    (_calla, "SISTEMA x", "x: TimeoutError "),
    (lambda: _peticion(f"https://api.telegram.org/bot{TOKEN}/getUpdates", lambda r: httpx.Response(404)), "TELEGRAM x",
     "x: HTTPStatusError Client error '404 Not Found' for url 'https://api.telegram.org'"),
    (_con_cabecera, "API_140 x", "x: LocalProtocolError Illegal header value (no se escribe)"),
    (lambda: _peticion(f"https://api.telegram.org/bot{TOKEN}\n/x"), "INVALIDURL x",
     f"x: InvalidURL Invalid non-printable ASCII character in URL, '\\n' at position {len(TOKEN) + 28}."),
], ids=["red", "espera", "espera_propia", "http_con_url", "cabecera", "url_rota"])
@pytest.mark.parametrize("en_entorno", [True, False], ids=["con_clave", "sin_clave"])
async def test_un_error_de_red_dice_que_paso_sin_url_ni_cabecera(journal, monkeypatch, coro, clave, dice, en_entorno):
    """Tambien sin la clave en el entorno (limpia() no la conoceria): la ruta y la cabecera no se escriben nunca."""
    if en_entorno:
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    else:
        monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    bot = sv.Bot({}, None, None)
    await lanza(bot, coro(), "x")
    assert {k: v["texto"] for k, v in bot.estado["errores"].items()} == {clave: dice}
    for t in (journal.getvalue(), sv.js(bot.estado)):
        assert "TOKEN-INV" not in t and TOKEN[:10] not in t and "CLAVE-INV" not in t, t


@pytest.mark.parametrize("relleno", range(0, 60, 7))
async def test_un_token_partido_por_el_corte_tampoco_sale(monkeypatch, relleno):
    """El corte iba antes que limpia(): un token a caballo del caracter 80 dejaba su primera mitad en bot_estado."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    bot = sv.Bot({"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "42"}, None, None)

    async def duerme(s):
        return None
    monkeypatch.setattr(sv.asyncio, "sleep", duerme)

    async def red_caida():
        raise httpx.ConnectError("." * relleno + f" no conecta con bot{TOKEN} ahora")
    bot.tg.recibe = red_caida
    await bot.tic_telegram()
    for n in range(4, len(TOKEN)):
        assert TOKEN[:n] not in sv.js(bot.estado), (n, bot.estado["telegram"])
    assert "no conecta con" in bot.estado["telegram"]


async def test_cada_error_de_verdad_de_la_base_y_del_driver(banco):  # noqa: F811
    """e.args[0] contra el asyncpg instalado: la primera linea, y sin el valor que algunas llevan dentro."""
    from app.bot.errores import texto_error
    casos = [
        ("SELECT $1::text", (774411,), "invalid input for query argument $1 (expected str, got int)"),
        ("SELECT $1::float8", ("0.73191 (x)",), "invalid input for query argument $1 (must be real number, not str)"),
        ("SELECT $1::int", (10**12,), "invalid input for query argument $1 (value out of int32 range)"),
        ("SELECT $1::text[]", ("0.73191",),
         "invalid input for query argument $1 (a sized iterable container expected (got type 'str'))"),
        ("SELECT $1::text::float8", ('0.73191"c\nd',), 'invalid input syntax for type double precision: "..."'),
        ("SELECT $1::text::float8", ("0.73191\nd",), 'invalid input syntax for type double precision: "..."'),
        ("SELECT $1::text::int", ("73191000000",), 'value "..." is out of range for type integer'),
        ("SELECT $1::text::date", ("7319-13-45",), 'date/time field value out of range: "..."'),
        ("SELECT $1::jsonb", ('{"a": 0.73191x}',), "invalid input syntax for type json"),
        ("SELECT 1", (0.73191,), "the server expects 0 arguments for this query, 1 was passed"),
        ("SELECT nada", (), 'column "nada" does not exist'),
        ("INSERT INTO bot_estado (clave, ts, estado) VALUES ('0.73191', now(), '{}')", (),
         'new row for relation "bot_estado" violates check constraint "bot_estado_clave_check"'),
    ]
    c = await banco.c.conecta()
    try:
        for q, a, dice in casos:
            with pytest.raises((asyncpg.PostgresError, asyncpg.InterfaceError)) as e:
                await c.execute(q, *a)
            assert isinstance(e.value.args[0], str) and texto_error(e.value) == dice, q
            assert "7319" not in texto_error(e.value) and "774411" not in texto_error(e.value)
    finally:
        await c.close()
    assert texto_error(asyncpg.PostgresError()) == ""  # sin mensaje no revienta (str(e) si)


@pytest.mark.parametrize("e", [
    KeyError("closedPnl"), ValueError("cierre sin orden o simbolo"), TypeError(), RuntimeError("Telegram 409: otro servicio lee este bot"),
    LookupError("no evaluable: el laboratorio no cubre XRPUSDT"), OSError(111, "Connect call failed"), ZeroDivisionError("division by zero"),
    asyncpg.UndefinedTableError('relation "x" does not exist'), asyncpg.InterfaceError("pool is closing"),
    httpx.ConnectError("[Errno -2] Name or service not known"), ValueError("«" * 400),
], ids=lambda e: type(e).__name__)
@pytest.mark.parametrize("tope", [0, 119, 120, 121, 200])
def test_lo_que_no_llevaba_detalle_sale_byte_a_byte_como_antes(e, tope):
    from app.bot.errores import nombra
    assert nombra(e, tope) == f"{type(e).__name__} {str(e)[:tope]}"
    assert nombra(e, tope, ": ") == f"{type(e).__name__}: {str(e)[:tope]}"


# --------------------------------------------------------------------------------------------- el recorrido
# Los unicos sitios de app/bot que escriben una excepcion a mano. Ninguno puede recibir una de la base ni de la red:
PROPIOS = {
    ("servicio.py", "causa", "-"),  # no la escribe: busca «postgresql» en ella
    ("servicio.py", "escala", "LookupError"),  # el texto es el de Bot.api y Bot.sobre, nuestro
    ("servicio.py", "evalua", "LookupError"),
    ("servicio.py", "salud", "LookupError"),
    ("servicio.py", "tic_telegram", "(RuntimeError, httpx.HTTPError, ValueError)"),  # solo el numero de su RuntimeError
    ("auditor.py", "_corre", "Exception"),  # auditor y vidas son cuentas en memoria: ni base ni red
    ("auditor.py", "audita", "Exception"),
    ("vidas.py", "calcula", "Exception"),
    ("vidas.py", "aplica", "Exception"),
    ("repara_cierres.py", "repara", "Alto"),  # Alto es suyo: su texto lo pone el modulo, sin datos
    ("repara_cierres.py", "deshaz", "Alto"),
}


def a_mano(fichero: Path) -> set[tuple[str, str, str]]:
    """(fichero, funcion, tipo) de cada str(e), repr(e) o {e} sobre una excepcion capturada o recibida como `e`."""
    salen = set()

    def visita(n, funcion, nombres):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcion = n.name
            nombres = nombres | {a.arg: "-" for a in n.args.args if a.annotation and ast.unparse(a.annotation) == "BaseException"}
        if isinstance(n, ast.ExceptHandler) and n.name:
            nombres = nombres | {n.name: ast.unparse(n.type)}
        x = None
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("str", "repr", "format") and n.args:
            x = n.args[0]
        elif isinstance(n, ast.FormattedValue):
            x = n.value
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("warning", "info", "error", "exception"):
            assert n.func.attr != "exception" and not any(k.arg == "exc_info" for k in n.keywords), (fichero.name, n.lineno)
            for a in n.args:
                if isinstance(a, ast.Name) and a.id in nombres:
                    x = a
        if isinstance(x, ast.Name) and x.id in nombres:
            salen.add((fichero.name, funcion, nombres[x.id]))
        for h in ast.iter_child_nodes(n):
            visita(h, funcion, nombres)
    visita(ast.parse(fichero.read_text(encoding="utf-8")), "", {})
    return salen


def test_nadie_mas_escribe_una_excepcion_a_mano():
    vistos = set().union(*(a_mano(f) for f in sorted(BOT.glob("*.py")) if f.name != "errores.py"))
    assert vistos == PROPIOS


def test_los_ocho_valores_estan_en_lo_que_se_manda():
    """Si CIERRE dejara de llevarlos, los ceros de arriba no dirian nada."""
    assert len(VALORES) == 8 and sum(v in str(CIERRE) for v in VALORES) == 6

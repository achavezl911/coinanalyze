"""El texto de un error, para todo lo que el bot y su vigia escriben: el journal, bot_estado, /estado, el parte y Telegram.

LOG-1-R: str(e) de un error de Postgres lleva detras su DETAIL («Failing row contains (...)», con la fila entera) y su HINT, y
el bot lo copiaba a su journal y a bot_estado.errores. Aqui sale la clase del error y la primera linea de su mensaje
(e.args[0] en asyncpg), sin el valor que algunos mensajes llevan dentro, sin la ruta de una URL y sin claves. Ningun otro sitio
de app/bot escribe str(e) de algo que venga de la base o de la red (tests/test_bot_errores.py lo recorre).
"""

from __future__ import annotations

import os
import re

import asyncpg

SECRETOS = ("ANTHROPIC_API_KEY", "BYBIT_API_KEY", "BYBIT_API_SECRET", "TELEGRAM_BOT_TOKEN", "API_INTERNAL_TOKEN")
# asyncpg, al no poder mandar un parametro: «invalid input for query argument $2: <el valor> (expected str, got int)»
ARGUMENTO = re.compile(r"^(invalid input for query argument [^:]*): .*?( \((?:[^()]|\([^()]*\))*\))?$", re.DOTALL)
# Postgres, clase 22: «invalid input syntax for type integer: "<el valor>"», «value "<el valor>" is out of range...»
ENTRE_COMILLAS = re.compile(r'"(?:.*"|.*$)', re.DOTALL)
# El token de Telegram viaja en la ruta; la clave de un DSN, delante del servidor
URL = re.compile(r"""(\w+://)(?:[^\s/@'"]*@)?([^\s/?#@'"]*)[^\s'"]*""")
# h11 rechaza una cabecera con un espacio o un salto al final y la ensena entera: «Illegal header value b'<la clave> '»
CABECERA = re.compile(r"(Illegal header value ).*", re.DOTALL)


def limpia(texto: str) -> str:
    for k in SECRETOS:
        v = os.environ.get(k, "")
        if len(v) >= 6:
            texto = texto.replace(v, "***")
    return texto


def texto_error(e: BaseException) -> str:
    """La primera linea de lo que dice el error, sin valores ni claves. Quien la corta, la corta ya limpia: un token partido
    por la mitad no lo reconoce limpia()."""
    if isinstance(e, (asyncpg.PostgresError, asyncpg.InterfaceError)):
        t = str(e.args[0]) if e.args else ""
        if isinstance(e, asyncpg.DataError):
            t = ARGUMENTO.sub(r"\1\2", t) if ARGUMENTO.match(t) else ENTRE_COMILLAS.sub('"..."', t)
    else:
        t = str(e)
    return limpia(CABECERA.sub(r"\1(no se escribe)", URL.sub(r"\1\2", t)).split("\n", 1)[0])


def nombra(e: BaseException, tope: int = 120, une: str = " ") -> str:
    """«CheckViolationError new row for relation "bot_operacion" violates check constraint ...»."""
    return f"{type(e).__name__}{une}{texto_error(e)[:tope]}"

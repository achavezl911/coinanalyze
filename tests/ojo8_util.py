"""OJO-8 · util de las pruebas de la revision: esquema propio en la base de TEST_DATABASE_URL y un cable a PostgreSQL que se corta
justo DESPUES de que el servidor confirme (la respuesta del COMMIT no llega)."""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import asyncpg

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "sql/schema.sql").exists())
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
DIR_SOCKET = parse_qs(urlsplit(os.environ.get("TEST_DATABASE_URL", "")).query).get("host", ["/var/run/postgresql"])[0]  # el de la prueba
SOCKET = f"{DIR_SOCKET}/.s.PGSQL.5432"


class Base:
    """Un esquema de usar y tirar con sql/schema.sql entero."""

    async def __aenter__(self):
        self.esquema = f"ojo8_{uuid.uuid4().hex[:10]}"
        self.conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        await self.conn.execute(f'CREATE SCHEMA "{self.esquema}"')
        await self.conn.execute(f'SET search_path TO "{self.esquema}", public')
        await self.conn.execute("SET TIME ZONE 'UTC'")
        await self.conn.execute((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
        return self

    async def __aexit__(self, *_):
        await self.conn.execute("SET search_path TO public")
        await self.conn.execute(f'DROP SCHEMA "{self.esquema}" CASCADE')
        await self.conn.close()

    async def pool(self, host=None, port=None):
        db = await self.conn.fetchval("SELECT current_database()")
        user = await self.conn.fetchval("SELECT current_user")
        return await asyncpg.create_pool(
            host=host or DIR_SOCKET, port=port or 5432, user=user, database=db, ssl=False, min_size=1, max_size=4,
            server_settings={"search_path": f'"{self.esquema}", public', "timezone": "UTC"})


class Cable:
    """TCP -> socket de PostgreSQL. Con `cortar` puesto, el siguiente COMMIT llega al servidor, el servidor confirma y la respuesta se
    pierde: la conexion se cierra sin entregarla."""

    def __init__(self) -> None:
        self.cortar = False
        self.cortados = 0

    async def __aenter__(self):
        self.srv = await asyncio.start_server(self._cliente, "127.0.0.1", 0)
        self.puerto = self.srv.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_):
        self.srv.close()

    async def pool(self, base: Base):
        return await base.pool("127.0.0.1", self.puerto)

    async def _cliente(self, r, w) -> None:
        sr, sw = await asyncio.open_unix_connection(SOCKET)
        estado = {"mudo": False}

        async def vuelta():
            while datos := await sr.read(65536):
                if estado["mudo"]:
                    self.cortados += 1
                    break
                w.write(datos)
            w.close()

        t = asyncio.create_task(vuelta())
        try:
            while datos := await r.read(65536):
                if self.cortar and b"COMMIT" in datos:
                    estado["mudo"], self.cortar = True, False
                sw.write(datos)
        except (ConnectionError, OSError):
            pass
        await asyncio.wait([t], timeout=2)
        sw.close()

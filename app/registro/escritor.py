"""T51 · EL ESCRITOR DEL REGISTRO: el bucle «registro» del bot, el unico que escribe operacion_contexto y operacion_cierre.

Va aparte de la lectura de Bybit y de los avisos: su bucle, UNA conexion (el pool tiene una mas para ella), una transaccion
por vida con sus topes de tiempo y nada de lo suyo sale de tic(). Un fallo se dice con su CLASE y nada mas: ni el
identificador, ni un precio, ni el texto de la excepcion, que puede llevar la fila. Lo que aun no escribio no lo recuerda el
bot sino la base: que vidas hay sale de lo que se ve ahora, de bot_evaluacion y de las ultimas cerradas del libro de vidas.
"""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import nullcontext
from datetime import datetime
from typing import Any

import asyncpg

from app.registro import cierre, contexto

OP = "registro operaciones"
PASO_S = 60
ESPERA_S = 90  # el contexto se escribe 90 s despues de abrir: lo que cerro antes de abrir ya esta en la base
REINTENTA_S = 900  # si una fuente falla, lo que se reintenta antes de escribirla sin_dato
TOPE_S = 30  # una pasada entera
VIDA_S = 20  # una vida: con todas sus consultas agotadas (2 s cada una) aun se escribe
POR_PASADA = 5  # vidas por pasada de cada clase: ponerse al dia tras un paron no acapara la base

SIN_CONTEXTO_SQL = """
SELECT DISTINCT ON (e.posicion) e.posicion, e.detalle->'posicion' AS primera
  FROM bot_evaluacion e
 WHERE e.tipo = 'veredicto' AND e.detalle->>'motivo' LIKE 'posicion nueva%'
   AND NOT EXISTS (SELECT 1 FROM operacion_contexto c WHERE c.posicion = e.posicion)
 ORDER BY e.posicion, e.ts"""
SIN_CIERRE_SQL = """
SELECT DISTINCT ON (e.posicion) e.posicion, e.pnl_usd, e.detalle->'ordenes' AS ordenes, e.detalle->>'nota' AS nota
  FROM bot_evaluacion e
 WHERE e.tipo = 'cierre' AND NOT EXISTS (SELECT 1 FROM operacion_cierre c WHERE c.posicion = e.posicion)
 ORDER BY e.posicion, e.ts DESC"""
HECHOS_SQL = """
SELECT c.posicion, CASE WHEN r.posicion IS NULL THEN c.contexto END AS contexto, r.posicion IS NOT NULL AS cerrada
  FROM operacion_contexto c LEFT JOIN operacion_cierre r USING (posicion) WHERE c.posicion = ANY($1::text[])"""
CONTEXTO_SQL = """
INSERT INTO operacion_contexto (posicion, symbol, lado, abierta, registrada_en, version, contexto)
VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb) ON CONFLICT (posicion) DO NOTHING"""
CIERRE_SQL = """
INSERT INTO operacion_cierre (posicion, cerrada, neto_pb, r, mae_sigmas, mfe_sigmas, duracion_min, motivo, minutos_sin_dato,
                              registrada_en, version, detalle)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12::jsonb) ON CONFLICT (posicion) DO NOTHING"""


class Contrato(ValueError):
    """Un contexto que no cumple su forma (contexto.faltas): no se escribe."""


class FuenteCaida(RuntimeError):
    """Una fuente no contesto y la vida es reciente: se reintenta antes de dejarla sin_dato para siempre."""


def _json(x: Any) -> Any:
    return json.loads(x) if isinstance(x, str) else x


def _mejor(a: dict | None, b: dict | None) -> dict | None:
    """De dos primeras lecturas de una vida, la que trae el stop y, si las dos, la mas temprana."""
    hay = [x for x in (a, b) if isinstance(x, dict) and contexto.finito(x.get("visto")) is not None]
    return min(hay, key=lambda x: ("stop" not in x, x["visto"]), default=None)


def cerradas_del_libro(libro: Any) -> dict[str, tuple[list, float | None, str | None]]:
    """{id: (ordenes, pnl, nota)} de las vidas ya cerradas que el libro recuerda (8 dias, tambien tras un reinicio), se
    evaluaran o no. Su tramo es [desde, fin, entradas, id, ordenes, pnl, vistas, lo, hi] (app/bot/vidas.py, pasadas)."""
    return {p[3]: (list(p[4]), p[5], None if p[5] is not None else "el libro de vidas no le da cifra")
            for k in libro.claves.values() for p in k.get("pasadas", []) if len(p) == 9 and p[3]}


class Registro:
    def __init__(self, bot: Any):
        self.bot = bot
        self.primeras: dict[str, dict] = {}  # id -> su primera lectura, hasta que su contexto esta escrito
        self.intentos: dict[str, tuple[int, float]] = {}  # id -> (fallos seguidos, cuando se puede volver a intentar)

    async def tic(self) -> None:
        """Una pasada. Nunca lanza: un aviso o una lectura de ordenes no dependen de esto."""
        try:
            async with asyncio.timeout(TOPE_S):
                clases = await self.pasa(time.time())
        except Exception as e:  # noqa: BLE001
            clases = [type(e).__name__]
        if clases:
            self.bot.anota("REGISTRO", f"{len(clases)} sin apuntar: {', '.join(sorted(set(clases)))}", OP)
        else:
            self.bot.bien(OP)

    async def pasa(self, t: float) -> list[str]:
        """Apunta lo que toque y devuelve las clases de los fallos, una por vida."""
        for i, p in self.bot.pos.items():  # antes de cualquier await: la lectura siguiente cambia pos
            self.primeras.setdefault(i, dict(p))
        cerradas = cerradas_del_libro(self.bot.libro)
        db, fallos = self.bot.db, []
        async with (db.acquire(timeout=5) if isinstance(db, asyncpg.Pool) else nullcontext(db)) as conn:
            async with conn.transaction():
                await self._topes(conn)
                primeras: dict = dict(self.primeras)
                for f in await conn.fetch(SIN_CONTEXTO_SQL):  # tras un reinicio, la guardada es anterior a la que se ve ahora
                    primeras[f["posicion"]] = _mejor(primeras.get(f["posicion"]), _json(f["primera"]))
                for f in await conn.fetch(SIN_CIERRE_SQL):  # la cifra de bot_evaluacion trae su nota y sus correcciones
                    cerradas[f["posicion"]] = (_json(f["ordenes"]) or [], f["pnl_usd"], f["nota"])
                vidas = {i: contexto.partes(i) for i in {*primeras, *cerradas}}
                hechos = {f["posicion"]: f for f in await conn.fetch(HECHOS_SQL, list(vidas))}
            for i in hechos:
                self.primeras.pop(i, None)
            nuevas = [i for i, v in vidas.items() if v and i not in hechos and t * 1000 >= v[2] + ESPERA_S * 1000]
            for i in self._toca(nuevas, vidas, t):
                await self._una(conn, i, fallos, t, self._contexto(conn, i, primeras.get(i), t))
            por_cerrar = [i for i in cerradas if i in hechos and not hechos[i]["cerrada"]]
            for i in self._toca(por_cerrar, vidas, t, tope=None):
                await self._una(conn, i, fallos, t, self._cierre(conn, i, cerradas[i], _json(hechos[i]["contexto"]), t))
        return fallos

    def _toca(self, ids: list[str], vidas: dict, t: float, tope: int | None = POR_PASADA) -> list[str]:
        """Las que pueden ir en esta pasada, la mas antigua primero: una que falla espera 1, 2, 4... min, hasta 1 h, y no
        ocupa el sitio de las demas."""
        self.intentos = {i: x for i, x in self.intentos.items() if x[1] > t - 86400}
        return sorted((i for i in ids if t >= self.intentos.get(i, (0, 0.0))[1]), key=lambda i: vidas[i][2])[:tope]

    @staticmethod
    async def _topes(conn: Any) -> None:
        await conn.execute("SET LOCAL statement_timeout = '2s'; SET LOCAL lock_timeout = '1s'")

    async def _una(self, conn: Any, i: str, fallos: list[str], t: float, trabajo: Any) -> None:
        try:
            async with asyncio.timeout(VIDA_S), conn.transaction():
                await self._topes(conn)
                await trabajo
        except (ConnectionError, asyncpg.InterfaceError, asyncpg.PostgresConnectionError):
            raise  # sin conexion no hay mas que intentar en esta pasada
        except Exception as e:  # noqa: BLE001 - una vida que falla no se lleva a las demas
            n = self.intentos.get(i, (0, 0.0))[0] + 1
            self.intentos[i] = (n, t + min(PASO_S * 2 ** (n - 1), 3600))
            fallos.append(type(e).__name__)
        else:
            self.intentos.pop(i, None)
        finally:
            trabajo.close()  # si ni siquiera empezo, que no avise de que nadie la espero

    async def _contexto(self, conn: Any, i: str, primera: dict | None, t: float) -> None:
        par, lado, ms = contexto.partes(i)
        ahora, abierta = contexto.utc(t * 1000), contexto.utc(ms)
        datos, fallos = await contexto.contexto(conn, i, primera, ahora)
        if fallos and (ahora - abierta).total_seconds() < REINTENTA_S:
            raise FuenteCaida
        if contexto.faltas(datos, abierta):  # antes del INSERT: el rechazo de la base escribiria la fila en SU registro
            raise Contrato
        await conn.execute(CONTEXTO_SQL, i, par, lado, abierta, ahora, contexto.VERSION,
                           json.dumps(datos, ensure_ascii=False, allow_nan=False))

    async def _cierre(self, conn: Any, i: str, cerrada: tuple, datos: dict, t: float) -> None:
        ordenes, pnl, nota = cerrada
        ahora: datetime = contexto.utc(t * 1000)
        f = await cierre.calcula(conn, i, [str(o) for o in ordenes], pnl, nota, datos, ahora)
        if f is not None:
            await conn.execute(CIERRE_SQL, i, f["cerrada"], f["neto_pb"], f["r"], f["mae_sigmas"], f["mfe_sigmas"],
                               f["duracion_min"], f["motivo"], f["minutos_sin_dato"], ahora, cierre.VERSION,
                               json.dumps(f["detalle"], ensure_ascii=False, allow_nan=False))

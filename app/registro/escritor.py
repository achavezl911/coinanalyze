"""T51 · EL ESCRITOR DEL REGISTRO: el bucle «registro» del bot, el unico que escribe operacion_contexto y operacion_cierre.

Va aparte de la lectura de Bybit y de los avisos: su bucle, UNA conexion (el pool tiene una mas para ella), una transaccion
por vida con sus topes de tiempo y nada de lo suyo sale de tic(). Un fallo se dice con su CLASE y nada mas: ni el
identificador, ni un precio, ni el texto de la excepcion, que puede llevar la fila. Lo que aun no escribio no lo recuerda el
bot sino la base: que vidas hay sale de lo que se ve ahora, de bot_evaluacion y de las ultimas cerradas del libro de vidas.

NI UN VALOR EN EL REGISTRO DE LA BASE: Postgres apunta con sus parametros la consulta que pasa de su umbral. Cada pasada lee ese
umbral (tope_ms) y ninguna consulta suya vive tanto: se corta antes, y una cortada solo deja su texto, sin parametros.
"""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import nullcontext
from datetime import datetime
from typing import Any

import asyncpg

from app.registro import apertura, cierre, contexto

OP = "registro operaciones"
PASO_S = 60
ESPERA_S = 90  # el contexto se escribe 90 s despues de abrir: lo que cerro antes de abrir ya esta en la base
REINTENTA_S = 900  # si una fuente falla o la bolsa no contesta, lo que se reintenta antes de escribirlo sin_dato
TOPE_S = 30  # una pasada entera
VIDA_S = 20  # una vida: con todas sus consultas agotadas aun se escribe
CONSULTA_MS = 2000  # una consulta, si la base no apunta parametros; si los apunta, UMBRAL_PARTE de su umbral
UMBRAL_PARTE = 0.8
MINIMO_MS = 50  # con menos no cabe ni una consulta sana: es una base que lo apunta todo
POR_PASADA = 5  # vidas por pasada de cada clase: ponerse al dia tras un paron no acapara la base

AJUSTES_SQL = """
SELECT name, setting FROM pg_settings WHERE name IN ('log_min_duration_statement', 'log_min_duration_sample', 'log_statement_sample_rate',
  'log_transaction_sample_rate', 'log_statement', 'log_parameter_max_length', 'log_parameter_max_length_on_error')"""
SIN_CONTEXTO_SQL = """
SELECT DISTINCT ON (e.posicion) e.posicion, e.detalle->'posicion' AS primera
  FROM bot_evaluacion e
 WHERE e.tipo = 'veredicto' AND e.detalle->>'motivo' LIKE 'posicion nueva%' AND e.ts >= $1::timestamptz - interval '8 days'
   AND NOT EXISTS (SELECT 1 FROM operacion_contexto c WHERE c.posicion = e.posicion)
 ORDER BY e.posicion, e.ts"""
SIN_CIERRE_SQL = """
SELECT DISTINCT ON (e.posicion) e.posicion, e.pnl_usd, e.detalle->'ordenes' AS ordenes, e.detalle->>'nota' AS nota
  FROM bot_evaluacion e
 WHERE e.tipo = 'cierre' AND NOT EXISTS (SELECT 1 FROM operacion_cierre c WHERE c.posicion = e.posicion)
   AND (e.ts >= $1::timestamptz - interval '8 days' OR EXISTS (SELECT 1 FROM operacion_contexto x WHERE x.posicion = e.posicion))
 ORDER BY e.posicion, e.ts DESC"""
HECHOS_SQL = """
SELECT c.posicion, CASE WHEN r.posicion IS NULL THEN c.contexto END AS contexto, c.abierta, c.apertura_de, r.posicion IS NOT NULL AS cerrada
  FROM operacion_contexto c LEFT JOIN operacion_cierre r USING (posicion) WHERE c.posicion = ANY($1::text[])"""
CONTEXTO_SQL = """
INSERT INTO operacion_contexto (posicion, symbol, lado, abierta, registrada_en, version, contexto, apertura_vista, apertura_de)
VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9) ON CONFLICT (posicion) DO NOTHING"""
CIERRE_SQL = """
INSERT INTO operacion_cierre (posicion, cerrada, neto_pb, r, mae_sigmas, mfe_sigmas, duracion_min, motivo, minutos_sin_dato,
                              registrada_en, version, detalle)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12::jsonb) ON CONFLICT (posicion) DO NOTHING"""


class Contrato(ValueError):
    """Un contexto que no cumple su forma (contexto.faltas): no se escribe."""


class FuenteCaida(RuntimeError):
    """Una fuente no contesto: se reintenta antes de dejarla sin_dato para siempre."""


class LaBaseLoApunta(RuntimeError):
    """La base escribe en su registro los parametros de cualquier consulta: no se le pasa ninguno."""


def tope_ms(ajustes: dict[str, str]) -> int:
    """Lo que puede durar una consulta del registro para que la base no apunte sus parametros, segun los ajustes de ESA base."""
    if ajustes["log_parameter_max_length_on_error"] != "0":
        raise LaBaseLoApunta  # tambien los de una consulta cortada
    if ajustes["log_parameter_max_length"] == "0":
        return CONSULTA_MS
    umbrales = [float(ajustes["log_min_duration_statement"])]
    if float(ajustes["log_statement_sample_rate"]) > 0:
        umbrales.append(float(ajustes["log_min_duration_sample"]))
    tope = int(min([CONSULTA_MS, *(UMBRAL_PARTE * u for u in umbrales if u >= 0)]))  # -1: no apunta
    if tope < MINIMO_MS or ajustes["log_statement"] in ("mod", "all") or float(ajustes["log_transaction_sample_rate"]) > 0:
        raise LaBaseLoApunta
    return tope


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
        self.vistas: dict[str, int] = {}  # las que el bot vio abrirse y cuando, hasta que su contexto esta escrito (apertura.vista)
        self.intentos: dict[str, tuple[int, float]] = {}  # id -> (fallos seguidos, cuando se puede volver a intentar)
        self.desde: dict[str, float] = {}  # id -> su primer intento: REINTENTA_S corre desde ahi
        self.tope = CONSULTA_MS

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
            if i not in self.primeras:
                self.primeras[i] = dict(p)
                if (vio := apertura.vista(self.bot.libro, i)) is not None:
                    self.vistas[i] = vio
        cerradas = cerradas_del_libro(self.bot.libro)
        db, fallos = self.bot.db, []
        ahora = contexto.utc(t * 1000)
        async with (db.acquire(timeout=5) if isinstance(db, asyncpg.Pool) else nullcontext(db)) as conn:
            async with conn.transaction():
                self.tope = tope_ms({f["name"]: f["setting"] for f in await conn.fetch(AJUSTES_SQL)})
                await self._topes(conn)
                primeras: dict = dict(self.primeras)
                for f in await conn.fetch(SIN_CONTEXTO_SQL, ahora):  # tras un reinicio, la guardada es anterior a la que se ve ahora
                    primeras[f["posicion"]] = _mejor(primeras.get(f["posicion"]), _json(f["primera"]))
                for f in await conn.fetch(SIN_CIERRE_SQL, ahora):  # la cifra de bot_evaluacion trae su nota y sus correcciones
                    cerradas[f["posicion"]] = (_json(f["ordenes"]) or [], f["pnl_usd"], f["nota"])
                vidas = {i: contexto.partes(i) for i in {*primeras, *cerradas}}
                hechos = {f["posicion"]: f for f in await conn.fetch(HECHOS_SQL, list(vidas))}
            for i in hechos:
                self.primeras.pop(i, None)
                self.vistas.pop(i, None)
                self.desde.pop(i, None)
            nuevas = [i for i, v in vidas.items() if v and i not in hechos and t * 1000 >= v[2] + ESPERA_S * 1000
                      and contexto.utc(v[2]) >= ahora - contexto.ATRAS]
            for i in self._toca(nuevas, vidas, t):
                try:  # fuera de toda transaccion: la bolsa puede tardar
                    abre = await self._apertura(i, primeras.get(i), t)
                except apertura.SinRespuesta as e:
                    self._falla(i, e, fallos, t)
                    continue
                if (ahora - abre.abierta).total_seconds() < ESPERA_S:  # reabierta: su identificador es de antes
                    continue
                await self._una(conn, i, fallos, t, self._contexto(conn, i, primeras.get(i), abre, t))
            por_cerrar = [i for i in cerradas if i in hechos and not hechos[i]["cerrada"]]
            for i in self._toca(por_cerrar, vidas, t, tope=None):
                await self._una(conn, i, fallos, t, self._cierre(conn, i, cerradas[i], hechos[i], t))
        return fallos

    async def _apertura(self, i: str, primera: dict | None, t: float) -> apertura.Apertura:
        """Cuando se abrio y como se sabe. Si la bolsa lleva REINTENTA_S sin contestar, no se vio."""
        primer = self.desde.setdefault(i, t)
        vio = self.vistas[i] if i in self.vistas else apertura.vista(self.bot.libro, i)
        try:
            return await apertura.de(i, vio, getattr(self.bot, "bybit", None), primera)
        except apertura.SinRespuesta:
            if t - primer < REINTENTA_S:
                raise
            return apertura.de_la_bolsa(i, primera)

    def _toca(self, ids: list[str], vidas: dict, t: float, tope: int | None = POR_PASADA) -> list[str]:
        """Las que pueden ir en esta pasada: primero las que no han fallado, y de ellas la mas antigua. Una que falla espera 1,
        2, 4... min, hasta 1 h; una consulta cortada por su tope vuelve en la pasada siguiente. Ninguna ocupa el sitio de las demas."""
        self.intentos = {i: x for i, x in self.intentos.items() if x[1] > t - 86400}
        return sorted((i for i in ids if t >= self.intentos.get(i, (0, 0.0))[1]),
                      key=lambda i: (self.intentos.get(i, (0, 0.0))[0], vidas[i][2]))[:tope]

    async def _topes(self, conn: Any) -> None:
        await conn.execute(f"SET LOCAL statement_timeout = {self.tope}; SET LOCAL lock_timeout = {min(self.tope, 1000)}")

    def _falla(self, i: str, e: Exception, fallos: list[str], t: float) -> None:
        n = self.intentos.get(i, (0, 0.0))[0] + 1
        cortada = isinstance(e, asyncpg.QueryCanceledError)
        self.intentos[i] = (n, t if cortada else t + min(PASO_S * 2 ** (n - 1), 3600))
        fallos.append(type(e).__name__)

    async def _una(self, conn: Any, i: str, fallos: list[str], t: float, trabajo: Any) -> None:
        try:
            async with asyncio.timeout(VIDA_S), conn.transaction():
                await self._topes(conn)
                await trabajo
        except (ConnectionError, asyncpg.InterfaceError, asyncpg.PostgresConnectionError):
            raise  # sin conexion no hay mas que intentar en esta pasada
        except Exception as e:  # noqa: BLE001 - una vida que falla no se lleva a las demas
            self._falla(i, e, fallos, t)
        else:
            self.intentos.pop(i, None)
        finally:
            trabajo.close()  # si ni siquiera empezo, que no avise de que nadie la espero

    async def _contexto(self, conn: Any, i: str, primera: dict | None, abre: apertura.Apertura, t: float) -> None:
        par, lado, _ = contexto.partes(i)
        ahora, abierta = contexto.utc(t * 1000), abre.abierta
        datos, fallos = await contexto.contexto(conn, i, primera, ahora, abierta, abre.conocida)
        if fallos and t - self.desde[i] < REINTENTA_S:
            raise FuenteCaida
        if contexto.faltas(datos, abierta):  # antes del INSERT: el rechazo de la base escribiria la fila en SU registro
            raise Contrato
        await conn.execute(CONTEXTO_SQL, i, par, lado, abierta, ahora, contexto.VERSION,
                           json.dumps(datos, ensure_ascii=False, allow_nan=False), abre.vista, abre.de)

    async def _cierre(self, conn: Any, i: str, cerrada: tuple, hecho: Any, t: float) -> None:
        ordenes, pnl, nota = cerrada
        ahora: datetime = contexto.utc(t * 1000)
        f = await cierre.calcula(conn, i, [str(o) for o in ordenes], pnl, nota, _json(hecho["contexto"]), ahora,
                                 hecho["abierta"], hecho["apertura_de"] != "bolsa")
        if f is not None:
            await conn.execute(CIERRE_SQL, i, f["cerrada"], f["neto_pb"], f["r"], f["mae_sigmas"], f["mfe_sigmas"],
                               f["duracion_min"], f["motivo"], f["minutos_sin_dato"], ahora, cierre.VERSION,
                               json.dumps(f["detalle"], ensure_ascii=False, allow_nan=False))

"""L9-M · los cierres que el bot apunto con 0 porque Bybit mando el importe vacio: contarlos y corregirlos.

`coin-op repara-cierres` (docs/OPERATIONS.md) lo corre en 140 como el usuario del bot, con el bot en marcha. Sin --escribe
solo mira. bot_evaluacion es solo anadir: una correccion es OTRA fila 'cierre' con detalle.correccion, la que escribe
servicio.Bot.correccion con el resultado de vidas.Libro._resultado (el mismo codigo que el bot vivo), asi que quien lee la
ultima cifra de cada vida no cambia. Su detalle lleva ademas `lote` y `origen`; la que deshace un lote, `deshace`.

Que se mira: el cierre que vale (el ultimo de su posicion) si dice 0, o si dice «sin importe» como L9. Uno ambiguo no: su
None no es por el importe. El importe de cada orden sale de lo que contesta Bybit ahora (closed-pnl, en ventanas de 7 dias) y
de la respuesta que se guardo entonces (bot_operacion.detalle, y bot_crudo si lo trae). Si las dos lo dan y no coinciden, no se
toca; si ninguna lo da, el cierre queda «sin importe», nunca un 0.

NADA de una operacion sale de aqui: ni en la salida, ni en el registro, ni en el texto de un error. Solo cuentas, y una
menor que MINIMO se dice «menos de 3»."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import os
import re
import sys
from collections import Counter
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import asyncpg
import httpx

from app.bot import bybit as bb
from app.bot import calidad, vidas
from app.bot import servicio as sv

ORIGEN = "L9-M"
DESDE_MS = int(datetime(2026, 10, 25, tzinfo=UTC).timestamp() * 1000)  # el bot empezo a puntuar ese dia
VENTANA_MS = 7 * 86400_000  # lo mas que admite closed-pnl entre startTime y endTime
PAUSA_S = 0.25  # s entre dos peticiones: el bot vivo usa la misma clave
MINIMO = 3
NADA = 1e-9  # USD: por debajo del ultimo decimal que da Bybit (1e-8), es el ruido de una suma
LIMITES = (10006, 10018, 10429, -403, -429)  # demasiadas peticiones: por clave, por IP o del sistema, y las de HTTP
LOTE = re.compile(r"l9m-\d{8}T\d{12}Z")
# La base de 140 apunta en su registro, con los valores, la sentencia que pasa de 1 s: ninguna que los lleve llega a eso
TOPE_SENTENCIA_MS = 800
HECHO, FALLO, MAL, QUEDA = 0, 1, 2, 3


class Alto(Exception):
    """Parar ya. El texto lo pone este modulo: nunca lleva datos."""


class Cambiado(Exception):
    """El cierre que se iba a corregir ya no es el ultimo de su posicion."""


def cuantas(n: int) -> str:
    return str(n) if n >= MINIMO else f"menos de {MINIMO}"


def _json(x):
    return json.loads(x) if isinstance(x, str) else x


def _numero(x) -> float | None:
    """Vacio o ausente es None; lo que no es un numero finito, un error."""
    if x in (None, ""):
        return None
    n = float(x)
    if not math.isfinite(n):
        raise ValueError
    return n


# ---------------------------------------------------------------------------------------------------- lo que hay
class Vida:
    """Los cierres apuntados de una posicion, del primero al ultimo. Vale el ultimo."""

    def __init__(self, filas: list):
        self.filas = filas
        self.posicion, self.veredicto, self.mes = filas[0]["posicion"], filas[0]["veredicto"], filas[0]["mes"]
        self.id, self.pnl, self.acierto = filas[-1]["id"], filas[-1]["pnl_usd"], filas[-1]["acierto"]
        d = filas[-1]["detalle"]
        self.ordenes = [str(o) for o in d.get("ordenes") or []]
        self.sin_importe = self.pnl is None and str(d.get("nota")).startswith("closed-pnl sin importe en ")
        self.corregida = "correccion" in d

    @property
    def candidata(self) -> bool:
        return self.pnl == 0 or self.sin_importe


async def lee(db) -> tuple[list[Vida], dict, dict]:
    """-> (las vidas cerradas, orden -> importes guardados, orden -> (primera hora, ultima hora) en ms). Sin parametros."""
    grupos: dict = {}
    for f in await db.fetch(
            "SELECT id, posicion, veredicto, veredicto_decide, pnl_usd, acierto, detalle,"
            " to_char(ts AT TIME ZONE 'UTC', 'YYYY-MM') mes FROM bot_evaluacion WHERE tipo = 'cierre' ORDER BY posicion, ts"):
        grupos.setdefault(f["posicion"], []).append(dict(f, detalle=_json(f["detalle"])))
    guardado, horas = {}, {}
    for o, importe, creada, actualizada, cerrada in await db.fetch(
            "SELECT orden, detalle->>'closedPnl', detalle->>'createdTime', detalle->>'updatedTime',"
            " (extract(epoch FROM cerrada) * 1000)::bigint FROM bot_operacion"):
        guardado[o] = {_numero(importe)} - {None}
        b, h = vidas.hora_fila(creada, actualizada or cerrada), vidas.hora_fila(creada, actualizada or cerrada, tarde=True)
        if b is not None:
            horas[o] = (b + vidas.MARGEN_FILA_MS, h - vidas.MARGEN_FILA_MS)
    for o, importe in await db.fetch("SELECT detalle->>'orderId', detalle->>'closedPnl' FROM bot_crudo WHERE tipo = 'fila'"
                                     " AND detalle->>'closedPnl' <> ''"):
        guardado.setdefault(o, set()).add(_numero(importe))
    return [Vida(filas) for filas in grupos.values()], guardado, horas


def ventanas(v: Vida, horas: dict, ultima: int) -> set[int]:
    """Las ventanas (0 = la que empieza en DESDE_MS) donde Bybit puede dar sus ordenes: todas si de alguna no se sabe la
    hora, y -1 si alguna es de antes de la primera."""
    out: set = set()
    for o in v.ordenes:
        if o not in horas:
            return set(range(ultima + 1))
        a, b = (min((ms - DESDE_MS) // VENTANA_MS, ultima) for ms in horas[o])
        out |= set(range(a, b + 1)) if a >= 0 else {-1}
    return out


def juzga(v: Vida, guardado: dict, bolsa: dict) -> tuple[str, dict | None]:
    """-> (que es, el resultado que le toca si hay que escribirlo), con todas sus ventanas ya leidas."""
    filas = []
    for o in v.ordenes:
        importes = guardado.get(o, set()) | bolsa.get(o, set())
        if len(importes) > 1:
            return "conflicto", None
        filas.append({"orden": o, "pnl": next(iter(importes), None)})
    res = vidas.Libro._resultado({"filas": filas})
    if res["pnl"] is None:
        return ("sin_importe", None) if v.pnl is None else ("a_sin_importe", res)
    if v.pnl is not None and abs(res["pnl"] - v.pnl) <= NADA:
        return "cero", None
    llegan = [o for o in v.ordenes if not guardado.get(o)] or v.ordenes
    return "corregible", res | {"nota": "llego el importe de " + ", ".join(llegan)}


# ---------------------------------------------------------------------------------------------------- la bolsa
async def lee_ventana(bolsa, desde: int, hasta: int, importes: dict):
    """Una ventana entera de closed-pnl a `importes` (orden -> los que da). Lo que no se entiende para: no es «sin importe»."""
    cursor, vistos = None, set()
    for _ in range(sv.TOPE_PAGINAS_CIERRES):
        await asyncio.sleep(PAUSA_S)
        try:
            d = await bolsa.get("/v5/position/closed-pnl", category="linear", startTime=desde, endTime=hasta, limit=100,
                                **({"cursor": cursor} if cursor else {}))
        except httpx.HTTPError as e:
            raise Alto(f"Bybit no contesta ({type(e).__name__})") from None
        if d.get("retCode") in LIMITES:
            raise Alto("Bybit dice que son demasiadas peticiones")
        if d.get("retCode") != 0:
            raise Alto(bb.ERRORES.get(d.get("retCode"), "Bybit contesta con un error"))
        try:
            for c in d["result"]["list"]:
                orden, x = c["orderId"], _numero(c.get("closedPnl"))
                if not orden:
                    raise ValueError
                importes.setdefault(str(orden), set()).update({x} - {None})
            cursor = d["result"].get("nextPageCursor") or None
            if cursor in vistos:
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Alto("una pagina de closed-pnl no se entiende") from None
        if cursor is None:
            return
        vistos.add(cursor)
    raise Alto("closed-pnl no llega a la ultima pagina")


# ---------------------------------------------------------------------------------------------------- lo que se escribe
class Sello:
    """La conexion que ve Bot.correccion, con el candado de la posicion cogido y el cierre recien comprobado (Reparador)."""

    def __init__(self, db, sello: dict, vuelve: dict | None):
        self.db, self.sello, self.vuelve = db, sello, vuelve

    async def fetchval(self, sql: str, *args):
        if "detalle ? 'correccion'" in sql:
            return None  # «¿ya esta corregida?»: aqui lo dice que el ultimo cierre siga siendo el que se juzgo
        return await self.db.fetchval(sql, *args)

    async def fetchrow(self, sql: str, *args):
        return await self.db.fetchrow(sql, *args)

    async def execute(self, sql: str, posicion, veredicto, decide, pnl, acierto, detalle):
        d = json.loads(detalle)
        correccion = d["correccion"] | self.sello
        if self.vuelve:  # deshacer: la fila de antes tal cual (una vieja no tenia medicion, y no la gana)
            veredicto, decide, pnl, acierto, d = (self.vuelve[k] for k in ("veredicto", "veredicto_decide", "pnl_usd", "acierto", "detalle"))
        return await self.db.execute(sql, posicion, veredicto, decide, pnl, acierto, sv.js(d | {"correccion": correccion}))


class Reparador(sv.Bot):
    """El Bot con solo lo que usa correccion(): ni Telegram, ni libro, ni estado, ni journal."""

    def __init__(self, db, lote: str, deshace: str | None = None):  # sin super(): nada mas del bot existe aqui
        self.db, self.sello = db, {"lote": lote, "origen": ORIGEN} | ({"deshace": deshace} if deshace else {})
        self.cierres_pendientes, self.correcciones_pendientes = {}, {}
        self.vida, self.vuelve = None, None

    def anota(self, *_, **__):
        raise Alto("la base no contesta o no lo admite")

    def bien(self, *_):
        pass

    async def manda(self, _texto) -> bool:
        return False

    @asynccontextmanager
    async def _reserva_cierre(self, i: str):
        async with super()._reserva_cierre(i) as db:
            if self.vida.id != await db.fetchval(
                    "SELECT id FROM bot_evaluacion WHERE tipo = 'cierre' AND posicion = $1 ORDER BY ts DESC LIMIT 1", i):
                raise Cambiado
            yield Sello(db, self.sello, self.vuelve)

    async def corrige(self, v: Vida, res: dict, orden: str, vuelve: dict | None = None) -> bool:
        """Una fila mas, en su transaccion. False si el bot vivo la cambio entretanto: no se toca."""
        self.vida, self.vuelve = v, vuelve
        try:
            await self.correccion("", {"id": v.posicion, "pnl": res["pnl"], "pnl_antes": v.pnl, "orden": orden,
                                       "ordenes": res["ordenes"], "nota": res["nota"]})
        except Cambiado:
            return False
        return True


# ---------------------------------------------------------------------------------------------------- el verbo
def di(texto: str):
    print(texto, flush=True)


def di_notas(cambios: Counter):
    di(f"  de ACIERTO a FALLO: {cuantas(cambios[True, False])}")
    di(f"  de FALLO a ACIERTO: {cuantas(cambios[False, True])}")
    di(f"  dejan de puntuar: {cuantas(cambios[True, None] + cambios[False, None])}")
    di(f"  empiezan a puntuar: {cuantas(cambios[None, True] + cambios[None, False])}")


def lotes(todas: list[Vida]) -> dict:
    """lote -> [filas suyas, las que aun valen, a cual deshace]."""
    out: dict = {}
    for v in todas:
        for f in v.filas:
            c = f["detalle"].get("correccion") or {}
            if c.get("origen") == ORIGEN:
                x = out.setdefault(c["lote"], [0, 0, c.get("deshace")])
                x[0] += 1
                x[1] += f is v.filas[-1]
    return out


async def repara(db, bolsa, ahora_ms: int, escribe: bool, lote: str) -> int:
    todas, guardado, horas = await lee(db)
    await db.execute(f"SET statement_timeout = {TOPE_SENTENCIA_MS}")
    ultima = (ahora_ms - DESDE_MS) // VENTANA_MS
    faltan = {v.posicion: (v, ventanas(v, horas, ultima)) for v in todas if v.candidata and v.ordenes}
    fuera = [i for i, (_, w) in faltan.items() if -1 in w]
    for i in fuera:
        del faltan[i]
    n, meses, notas = Counter(), Counter(), Counter()
    importes: dict = {}
    leidas: set = set()
    alto = None
    rep = Reparador(db, lote)
    if escribe:
        di(f"lote {lote}")
    try:
        if faltan and bolsa is None:
            raise Alto("falta la clave de Bybit")
        for w in sorted(set().union(*(w for _, w in faltan.values()))):
            desde = DESDE_MS + w * VENTANA_MS
            await lee_ventana(bolsa, desde, min(desde + VENTANA_MS - 1, ahora_ms), importes)
            leidas.add(w)
            for i, (v, suyas) in list(faltan.items()):
                if not suyas <= leidas:
                    continue
                que, res = juzga(v, guardado, importes)
                if res and escribe:
                    orden = next((o for o in v.ordenes if not guardado.get(o)), v.ordenes[0])
                    n["escritas" if await rep.corrige(v, res, orden) else "cambiadas"] += 1
                del faltan[i]
                n[que] += 1
                if v.pnl is not None and que != "cero":
                    meses[v.mes] += 1
                if res:
                    notas[v.acierto, calidad.acierta(v.veredicto, res["pnl"])] += 1
    except Alto as e:
        alto = str(e)
    di(f"cierres leidos: {cuantas(len(todas))}")
    di(f"ceros de verdad: {cuantas(n['cero'])}")
    di("ceros falsos por mes del cierre:" + ("" if meses else f" {cuantas(0)}"))
    for mes in sorted(meses):
        di(f"  {mes}: {cuantas(meses[mes])}")
    di(f"corregibles con su importe: {cuantas(n['corregible'])}")
    di(f"dicen 0 y no hay importe en ningun sitio (pasan a «sin importe»): {cuantas(n['a_sin_importe'])}")
    di(f"ya decian «sin importe» y sigue sin haberlo: {cuantas(n['sin_importe'])}")
    di(f"en conflicto (Bybit y lo guardado no coinciden; no se tocan): {cuantas(n['conflicto'])}")
    di("con la correccion, cambian de nota:")
    di_notas(notas)
    di(f"no se pueden comprobar (sin ordenes apuntadas o de antes del 2026-10-25): "
       f"{cuantas(len(fuera) + sum(1 for v in todas if v.candidata and not v.ordenes))}")
    a_medias = sum(1 for v in todas if v.pnl and not v.corregida and any(not guardado.get(o, {0}) for o in v.ordenes))
    di(f"cifra distinta de 0 a la que le falta el importe de alguna orden (fuera de esta regla; no se tocan): {cuantas(a_medias)}")
    for nombre, (filas, valen, deshace) in sorted(lotes(todas).items()):
        di(f"lote ya escrito {nombre}{f' (deshace {deshace})' if deshace else ''}: {cuantas(filas)} filas, valen {cuantas(valen)}")
    if escribe:
        di(f"filas escritas: {cuantas(n['escritas'])}")
        di(f"las cambio el bot entretanto y no se tocaron: {cuantas(n['cambiadas'])}")
    if alto:
        di(f"PARADO: {alto}. Cierres sin mirar: {cuantas(len(faltan))}. Volver a lanzar la misma orden: sigue por lo que queda.")
        return QUEDA
    por_escribir = n["corregible"] + n["a_sin_importe"] - n["escritas"] - n["cambiadas"]
    if n["cambiadas"]:
        di("Volver a lanzar la misma orden: juzga otra vez los que cambiaron.")
        return QUEDA
    di("Hay cierres por corregir; con --escribe se corrigen." if por_escribir else
       "Hecho: no queda ninguno por corregir." if escribe else "No hay nada que corregir.")
    return HECHO


async def deshaz(db, viejo: str, escribe: bool, lote: str) -> int:
    """Cada cierre cuya ultima cifra es la de ese lote vuelve a decir lo de la fila anterior, con otra fila."""
    todas, _, _ = await lee(db)
    await db.execute(f"SET statement_timeout = {TOPE_SENTENCIA_MS}")
    if viejo not in lotes(todas):
        di("no hay ninguna fila de ese lote")
        return MAL
    n, notas, alto = Counter(), Counter(), None
    rep = Reparador(db, lote, viejo)
    if escribe:
        di(f"lote {lote}")
    try:
        for v in todas:
            suyos = [(f["detalle"].get("correccion") or {}) for f in v.filas]
            if not any(c.get("lote") == viejo for c in suyos):
                continue
            if suyos[-1].get("lote") != viejo:
                n["ya" if suyos[-1].get("deshace") == viejo else "cambiadas"] += 1
                continue
            antes = v.filas[-2]
            n["vuelven"] += 1
            notas[v.acierto, antes["acierto"]] += 1
            if escribe:
                res = {"pnl": antes["pnl_usd"], "ordenes": antes["detalle"].get("ordenes"), "nota": antes["detalle"].get("nota")}
                n["escritas" if await rep.corrige(v, res, suyos[-1]["orden"], antes) else "cambiadas"] += 1
    except Alto as e:
        alto = str(e)
    di(f"cierres de {viejo} que vuelven a decir lo de antes: {cuantas(n['vuelven'])}")
    di_notas(notas)
    di(f"ya habian vuelto: {cuantas(n['ya'])}")
    di(f"cambiaron despues de ese lote y no se tocan: {cuantas(n['cambiadas'])}")
    if escribe:
        di(f"filas escritas: {cuantas(n['escritas'])}")
    if alto:
        di(f"PARADO: {alto}. Volver a lanzar la misma orden: sigue por lo que queda.")
        return QUEDA
    di("Hay cierres por devolver; con --escribe se devuelven." if n["vuelven"] and not escribe else "Hecho: no queda ninguno por devolver.")
    return HECHO


async def principal(op: argparse.Namespace) -> int:
    ahora = datetime.now(UTC)
    lote = f"l9m-{ahora:%Y%m%dT%H%M%S%f}Z"
    dsn = os.environ.get("BOT_PG_DSN") or "postgresql:///coinalyze?host=/var/run/postgresql&user=coinalyze-ai"
    db = await asyncpg.connect(dsn, timeout=30, command_timeout=60, server_settings={
        "application_name": "coinalyze-repara-cierres", "log_parameter_max_length_on_error": "0"})
    try:
        if op.deshace:
            return await deshaz(db, op.deshace, op.escribe, lote)
        clave, secreto = os.environ.get("BYBIT_API_KEY"), os.environ.get("BYBIT_API_SECRET")
        async with httpx.AsyncClient() as http:
            return await repara(db, bb.Bybit(clave, secreto, http) if clave and secreto else None,
                                int(ahora.timestamp() * 1000), op.escribe, lote)
    finally:
        await db.close(timeout=5)


def main(args: list | None = None) -> int:
    p = argparse.ArgumentParser(prog="repara_cierres", description="Cuenta y corrige los cierres apuntados con 0 sin serlo.")
    p.add_argument("--deshace", metavar="LOTE")
    p.add_argument("--escribe", action="store_true")
    op = p.parse_args(args)
    if op.deshace is not None and not LOTE.fullmatch(op.deshace):
        di("nombre de lote invalido")
        return MAL
    logging.disable(logging.CRITICAL)  # ni httpx (su INFO lleva la URL) ni asyncio escriben nada
    try:
        return asyncio.run(principal(op))
    except Exception as e:  # noqa: BLE001 - el texto de un error puede llevar un valor: solo su nombre
        di(f"PARADO: {type(e).__name__}. Lo ya escrito vale; volver a lanzar la misma orden sigue por lo que queda.")
        return FALLO


if __name__ == "__main__":
    sys.exit(main())

"""T54-B · LOS AVISOS DE EVENTOS: 60 minutos antes y 15 después del IPC, del empleo y de la Fed. BOT_EVENTOS=apagado|sombra|enviar.

Las cifras las da GET /api/eventos (app/eventos.py); aquí solo se decide si toca, se escribe para leer en el teléfono y se apunta. Un
evento dudoso, movido o retirado no tiene aviso: cada minuto se pregunta otra vez al calendario, y el de una hora que ya no está no sale.

UNA SOLA VEZ, también si el bot se reinicia en ese minuto: antes de mandar se RESERVA en bot_evento, bajo un candado, y después se apunta
cómo acabó. Una reserva sin final no se repite (puede perderse un aviso; nunca llega dos veces); solo si Telegram dijo que no lo recibió
se intenta otra vez, hasta GRACIA después de su hora. Como mucho dos por publicación, aunque la muevan. Sin base no hay reserva, y sin
reserva no se manda. En sombra se apunta lo que habría dicho y no se manda nada.

Van con tipo 'estructura' y su clave propia, `detalle.evento`: el CHECK de la tabla no admite otro tipo y el esquema no se toca.

No dice nada de los stops: lo medido (11,7 de cada 100 contra 3,2) vale para uno a un movimiento diario de distancia, y con otra
distancia la cifra es otra. Ni hacia dónde va el precio: no se sabe."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app import eventos_controles as C
from app.datos import bot as B

log = logging.getLogger("app.bot")
MODOS = ("apagado", "sombra", "enviar")
RUTA = "/api/eventos"
ACTIVOS = ("BTC", "ETH", "SOL")
AVISOS = {"antes": timedelta(minutes=-60), "despues": timedelta(minutes=15)}
GRACIA = timedelta(minutes=10)  # más tarde que esto no se avisa
VUELTA = timedelta(minutes=1)
MISMA_PUBLICACION = timedelta(days=15)  # la de app/eventos.py
MEXICO = ZoneInfo("America/Mexico_City")
PREVIOS_SQL = "SELECT detalle->'evento' FROM bot_evento WHERE tipo = 'estructura' AND detalle ? 'evento' AND ts >= $1 ORDER BY ts"


@dataclass(frozen=True)
class Config:
    modo: str = "sombra"

    @classmethod
    def desde(cls, e: dict) -> tuple[Config, list[str]]:
        modo = (e.get("BOT_EVENTOS") or "sombra").strip().lower()
        if modo in MODOS:
            return cls(modo), []
        return cls(), [f"BOT_EVENTOS={modo[:20]!r} no es apagado|sombra|enviar: va en sombra"]


# ------------------------------------------------------------------------------------------------------- si toca
def debidos(eventos: list[dict], ahora: datetime) -> list[tuple[dict, str, datetime]]:
    """(evento, aviso, hasta cuándo) de los que tocan ya: desde su hora y hasta GRACIA después, los dos bordes incluidos."""
    sale = []
    for e in eventos:
        if e["tipo"] in C.MEDIDOS and not e["duda"]:
            for aviso, cuando in AVISOS.items():
                desde = datetime.fromisoformat(e["hora"]) + cuando
                if desde <= ahora <= desde + GRACIA:
                    sale.append((e, aviso, desde + GRACIA))
    return sale


def libre(previos: list[dict], e: dict, aviso: str, modo: str) -> bool:
    """Si ese aviso no se ha dado y la publicación no lleva ya dos. Lo simulado no gasta el de verdad; lo que no llegó, tampoco."""
    hora, ultima = datetime.fromisoformat(e["hora"]), {}
    for p in previos:
        if p["tipo"] == e["tipo"] and abs(datetime.fromisoformat(p["hora"]) - hora) <= MISMA_PUBLICACION and (p["fase"] != "simulado" or modo == "sombra"):
            ultima[p["hora"], p["aviso"]] = p["fase"]
    gastados = {k for k, fase in ultima.items() if fase != "no llegó"}
    return (e["hora"], aviso) not in gastados and len(gastados) < len(AVISOS)


# ------------------------------------------------------------------------------------------------------- los textos
def hm(t: str | datetime) -> str:
    return f"{(datetime.fromisoformat(t) if isinstance(t, str) else t).astimezone(MEXICO):%H:%M}"


def pct(pb: float, signo: str = "") -> str:
    """Puntos básicos como por ciento, con coma."""
    return f"{pb / 100:{signo}.{2 if abs(pb) < 100 else 1}f} %".replace(".", ",")


def veces(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def leido(e: dict, ahora: datetime) -> str:
    """Con el día si no es de hoy: un calendario viejo tiene que verse."""
    t = datetime.fromisoformat(e["leido"]).astimezone(MEXICO)
    return ("" if t.date() == ahora.astimezone(MEXICO).date() else f"el {t:%d/%m} ") + f"a las {t:%H:%M}"


def en_mexico(texto: str, dia: datetime) -> str:
    """Los motivos vienen con la hora en UTC; aquí se leen en la de México."""
    return re.sub(r"(\d\d):(\d\d) UTC", lambda m: hm(dia.astimezone(UTC).replace(hour=int(m[1]), minute=int(m[2]))), texto)


def _mismo_dia(e: dict) -> list[str]:
    otros = [f"{o['nombre']} a las {hm(o['hora'])}" for o in e["mismo_dia"]]
    return [f"El mismo día: {'; '.join(otros)}."] if otros else []


def _una(activo: str, celda: dict) -> str:
    """Los números de cada 100, solo de lo MEDIDO; lo demás dice SIN CALIBRAR con su n."""
    s = celda["servido"]
    normal = f"en una semana normal, {pct(s['normal_p50_pb'])}"
    if celda["clase"] == "MEDIDO":
        return f"{activo}: 50 de cada 100 pasaron de {pct(s['mov_p50_pb'])} y 10 de cada 100, de {pct(s['mov_p90_pb'])}; {normal} (n {s['n']})"
    return f"{activo}: SIN CALIBRAR (n {s['n']}): la mitad pasó de {pct(s['mov_p50_pb'])}; {normal}"


def texto_antes(por: dict[str, tuple[dict, dict]], ahora: datetime) -> str:
    e, r = por["BTC"]
    faltan = round((datetime.fromisoformat(e["hora"]) - ahora) / VUELTA)
    lineas = [f"EVENTO · {e['nombre']} a las {hm(e['hora'])} (hora de México), en {faltan} minutos.", *_mismo_dia(e)]
    ref = r["referencia"]
    if ref["tipos"] is None or any(por[a][1]["referencia"]["tipos"] is None for a in por):
        lineas.append(f"Cuánto se movió el precio en otros: sin dato ({ref['motivo']}).")
    else:
        tramos = {a: x["referencia"]["tipos"][e["tipo"]]["tramos"] for a, (_, x) in por.items()}
        btc = tramos["BTC"]["15"]["servido"]
        hora = [f"{a} {pct(t['60']['servido']['mov_p50_pb'])}{'' if t['60']['clase'] == 'MEDIDO' else ' (SIN CALIBRAR)'}" for a, t in tramos.items()]
        lineas += ["Cuánto se movió el precio, hacia cualquier lado, en los primeros 15 minutos de otros:", *(_una(a, t["15"]) for a, t in tramos.items()),
                   f"En la primera hora la mitad pasó de: {', '.join(hora)}.",
                   f"En los 15 minutos BTC subió {btc['subio']} de {btc['n']} veces: esto no dice hacia dónde.",
                   f"Fuente: {ref['version']}, velas de Binance de {ref['desde']} a {ref['hasta']}."]
    return "\n".join([*lineas, f"Calendario: {e['fuente']}, leído {leido(e, ahora)}."])


def _lo_suyo(activo: str, e: dict, r: dict) -> str:
    x, dia = e["reaccion"], datetime.fromisoformat(e["hora"])
    if x["mov15_pb"] is None:
        return f"{activo}: {en_mexico(x['motivo'], dia)}."
    sale = f"{activo}: {pct(x['mov15_pb'], '+')}"
    if x["motivo"]:
        return f"{sale}; {en_mexico(x['motivo'], dia)}."
    sale += f"; agitación {veces(x['agitacion_x'])} veces la normal y volumen {veces(x['volumen_x'])} (n {x['semanas_comparadas']} semanas)"
    if r["referencia"]["tipos"]:
        suyo = r["referencia"]["tipos"][e["tipo"]]
        otros, clase = suyo["como_en_vivo_15"], suyo["tramos"]["15"]["clase"]
        sale += f"; en otros {otros['n']}, la mitad pasó de {veces(otros['razon_p50'])} veces" + ("" if clase == "MEDIDO" else " (SIN CALIBRAR)")
    return sale + "."


def _su_rango(activo: str, e: dict) -> list[str]:
    x = e["ruptura"]
    if x.get("hubo"):
        return [f"{activo}: a las {hm(x['conocida_en'])} cerró {x['lado']} del rango de las 24 horas previas al evento."]
    return [f"{activo}, el rango de las 24 horas previas: {en_mexico(x['motivo'], datetime.fromisoformat(e['hora']))}."] if x["motivo"] else []


def texto_despues(por: dict[str, tuple[dict, dict]], ahora: datetime) -> str:
    e, r = por["BTC"]
    lineas = [f"EVENTO · {e['nombre']} de las {hm(e['hora'])} (hora de México): sus primeros 15 minutos.", *_mismo_dia(e)]
    for activo, (suyo, resp) in por.items():
        lineas += [_lo_suyo(activo, suyo, resp), *_su_rango(activo, suyo)]
    return "\n".join([*lineas, "Es lo que ha pasado; no dice hacia dónde va el precio.",
                      f"Fuente: velas de la base a las {hm(r['as_of'])}; lo normal, la misma hora de las semanas anteriores."])


TEXTOS = {"antes": texto_antes, "despues": texto_despues}


def falta_una_vela(por: dict[str, tuple[dict, dict]]) -> bool:
    """La última vela tarda hasta minuto y medio en entrar en la base: entonces se espera a la vuelta siguiente."""
    return any((e["reaccion"].get("motivo") or "").startswith("sin dato: falta") for e, _ in por.values())


# ------------------------------------------------------------------------------------------------------- el registro
async def apunta(conn: Any, e: dict, aviso: str, fase: str, modo: str, texto: str) -> None:
    evento = {"clave": e["clave"], "tipo": e["tipo"], "hora": e["hora"], "aviso": aviso, "fase": fase}
    await B.evento(conn, "estructura", None, None, None, None, fase in ("entregado", "sin confirmar"),
                   json.dumps({"modo": modo, "evento": evento, "texto": texto}, ensure_ascii=False))


async def reserva(db: Any, e: dict, aviso: str, modo: str, texto: str, ahora: datetime) -> bool:
    """Lo gasta, o dice que ya lo estaba. Con el candado, dos bots a la vez no lo dan los dos."""
    async with db.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('bot:eventos', 0))")
        previos = [json.loads(f[0]) for f in await conn.fetch(PREVIOS_SQL, ahora - MISMA_PUBLICACION - timedelta(days=1))]
        if not libre(previos, e, aviso, modo):
            return False
        await apunta(conn, e, aviso, "simulado" if modo == "sombra" else "reserva", modo, texto)
    return True


# ------------------------------------------------------------------------------------------------------- la vuelta de cada minuto
class Avisador:
    def __init__(self, config: Config) -> None:
        self.modo = config.modo
        self.hechos: set[tuple[str, str, str]] = set()  # para no volver a preguntar en los minutos de GRACIA; lo que manda es la base

    async def tic(self, bot: Any, ahora: datetime | None = None) -> None:
        """Una lectura por minuto, y las de las otras dos monedas solo cuando hay algo que decir. Si algo falla no se manda; lo dice el
        bucle (CAUSA=...) y se intenta en la vuelta siguiente."""
        if self.modo == "apagado":
            return
        ahora = ahora or datetime.now(UTC)
        btc = await self._lee(bot, "BTC", ahora)
        if not isinstance(btc.get("eventos"), list):
            return bot.anota_api(f"{RUTA}: respuesta sin eventos", RUTA)
        for e, aviso, limite in debidos(btc["eventos"], ahora):
            if (e["clave"], e["hora"], aviso) not in self.hechos:
                await self._avisa(bot, btc, e, aviso, ahora, limite)

    async def _lee(self, bot: Any, activo: str, ahora: datetime) -> dict:
        desde, hasta = (f"{(ahora + timedelta(minutes=m)).astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}" for m in (-30, 65))
        return await bot.api(f"{RUTA}?symbol={activo}&desde={desde}&hasta={hasta}")

    async def _avisa(self, bot: Any, btc: dict, e: dict, aviso: str, ahora: datetime, limite: datetime) -> None:
        respuestas = {a: btc if a == "BTC" else await self._lee(bot, a, ahora) for a in ACTIVOS}
        por = {a: (x, r) for a, r in respuestas.items() for x in r["eventos"] if (x["clave"], x["hora"]) == (e["clave"], e["hora"])}
        if len(por) < len(ACTIVOS):
            return  # se movió o se retiró mientras se leía
        if aviso == "despues" and falta_una_vela(por) and ahora + VUELTA <= limite:
            return
        if self.modo == "enviar" and bot._pide_esperar(ahora.timestamp()):
            return
        texto, este = TEXTOS[aviso](por, ahora), (e["clave"], e["hora"], aviso)
        if not await reserva(bot.db, e, aviso, self.modo, texto, ahora):
            self.hechos.add(este)
            return
        fase = "simulado"
        if self.modo == "enviar":
            enviada, nota = await bot._manda_sin_repetir(texto)
            fase = nota or ("entregado" if enviada else "no llegó")
            async with bot.db.acquire() as conn:
                await apunta(conn, e, aviso, fase, self.modo, texto)
        if fase != "no llegó":
            self.hechos.add(este)
        log.info("EVENTOS modo=%s aviso=%s fase=%s %s", self.modo, aviso, fase, texto.replace("\n", " | "))

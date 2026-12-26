"""El bot de Telegram (BOT-2) de 140: el centinela (C1), la evaluacion de la operacion de Bybit (C2), la calculadora
(C3), las entradas APAGADAS (C4), las preguntas (C5) y las cuentas (C6); y, del remate 1, lo que deja VIGILARLO: el
parte diario, /estado, cada error con su causa nombrada en el journal (CAUSA=...), las entradas de cada alerta y de cada
llamada en las tablas, su historial cerrado de Bybit, la liquidacion validada contra Bybit y el informe semanal que
redacta Claude Max en 143. `python -m app.bot`; unidad deploy/140/coinalyze-bot.service (el interruptor que avisa si el
bot cae es otro proceso: app/bot/vigia.py).

Entorno (EnvironmentFile de systemd; el bot recibe las claves y no las imprime: limpia() las borra de cada mensaje y
de cada linea de log): ANTHROPIC_API_KEY, BYBIT_API_KEY, BYBIT_API_SECRET, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
API_INTERNAL_TOKEN (el de la API local: la API pide X-Internal-Token tambien desde 127.0.0.1). Opcionales:
BOT_TOPE_USD_DIA (3), BOT_PG_DSN (rol coinalyze-ai por el socket, sin contrasena:
pg_hba de 140 tiene `local all all peer`), BOT_API (http://127.0.0.1:8000), BOT_INFORMES (/var/lib/coinalyze-bot/
informes, donde la tarea semanal de 143 deja el texto), y el ESFUERZO de cada ruta: BOT_EFFORT_ESCALA (low: manda la
latencia), BOT_EFFORT_PREGUNTA (medium), BOT_EFFORT_EVALUA (high); max no se acepta en tiempo real.

Datos: los sobres del laboratorio por la API local; las velas de 1 min y el registro (tablas bot_*), por la base.
Nada de app.db.create_pool: escribe en tablas de la app y crea particiones.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import pathlib
import re
import sys
import time
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx

from app import conexiones
from app.bot import al_dia, auditor, calc, calidad, entregas, historial, llm, vidas
from app.bot import bybit as bb
from app.bot import centinela as cen
from app.bot import estructura as est
from app.bot import informativas as inf
from app.bot import seguimiento as seg
from app.bot import sesgo as ses
from app.bot import sombra as sb
from app.bot.bybit import aperturas, posiciones_publicas
from app.bot.errores import limpia, nombra, texto_error
from app.datos import bot as B

log = logging.getLogger("app.bot")
SIN_CLAVE = "sin BYBIT_API_KEY/BYBIT_API_SECRET"  # estado.bybit.error de un bot sin clave: no leer es lo suyo (vigia)
VEREDICTOS = ("A FAVOR", "EN CONTRA", "NO EVALUABLE")
PARTE_HORA_UTC = calidad.PARTE_HORA_UTC  # 13: 07:00 en Ciudad de Mexico; vive en calidad, que cuenta los partes que tocaban
# lo de bot_estado que solo el bot sabe y carga() recupera: sin cargar no se escribe encima (remate 9)
GUARDADO = ("libro", "cursor_cierres", "errores_cierres", "cierres_pendientes", "correcciones_pendientes",
            "clave_avisada", "estructura", "seguimiento", "cierres_dichos", "centinela_desde", "entregas")
UMBRALES_CLAVE = (14, 7, 3, 1)  # dias que le quedan a la clave de Bybit: Telegram avisa una vez al cruzar cada uno (R10)
RETRASO_AVISO = 10  # min de retraso de las velas de un activo a partir de los que se avisa (BOT-SEGURIDAD B2)
RECUERDA_FALLO_S = 1800  # s entre dos lineas del journal de un fallo seguido de la lectura ligera (AV-LIQ R5)
CLAVE_VALE_S = 7200  # sin una lectura buena de query-api en 2 h, «solo lectura» deja de valer (BOT-SEGURIDAD B4)
INTENTOS_PAGINA = 3  # veces seguidas que se pide una pagina de closed-pnl que vuelve sin lista; luego, desde la primera (L10-R)
ESPERA_PAGINA_S = 15  # s entre dos de esas veces: las dos esperas de un tic (30 s) caben en su minuto
# paginas de una pasada entera de closed-pnl (L10-R): sin startTime Bybit da 7 dias, a 100 ordenes por pagina; 50 son 5000
# ordenes, una cada 2 min los 7 dias, lejos de lo que opera una persona. Mas que eso es una cadena de cursores sin fin
TOPE_PAGINAS_CIERRES = 50
MARGEN_CADA = 600  # s que vale la lectura buena de account/info (el modo de margen, MARGEN R1): cambia a mano, rara vez
RUTAS = {"escala": "low", "pregunta": "medium", "evalua": "high"}  # de partida (Alejandro, 2026-10-24); se cambia por entorno


def arma_estable(perdida_max: float, apalancamiento: float, taker: float, liq_veces: float) -> str:
    """La parte ESTABLE del prompt con las reglas de riesgo de calc.py (BOT R1): se arma UNA vez al importar (ESTABLE,
    abajo), no en cada llamada; si calc.py cambia, cambia el prompt y su ESTABLE_SHA."""
    return f"""Eres el asistente de mesa de Alejandro para perpetuos lineales USDT de BTC, ETH y SOL en Bybit. Trabajas dentro
de un bot de Telegram que vive en su laboratorio (Coinalyze). En cada mensaje te llegan DATOS servidos por el laboratorio
(el sobre de contexto de un activo, el veredicto DECIDE de la mesa y, a veces, su posicion abierta y una alerta del
centinela) y una TAREA. Este bloque es fijo: las reglas, el reglamento y su forma de operar.

REGLAS QUE NO SE ROMPEN
1. Cada cifra que escribas sale de los DATOS de ese mensaje y lleva su fuente entre corchetes: la ruta de la clave en los
   datos, con puntos (por ejemplo [decide.bias.value], [funding_context.current], [oi_context.change_1h]). Una cifra
   sin fuente no se escribe.
2. Si un dato falta, esta vacio, viene marcado como no evaluable, es viejo o tiene baja confianza (data_confidence,
   data_quality), lo dices con esas palabras: «no evaluable» y por que. No lo rellenas con lo plausible.
3. NUNCA una probabilidad, un porcentaje de acierto, una esperanza ni un nivel de precio que no este en los datos. Si te
   piden «que probabilidad hay», contestas que el laboratorio no la mide.
4. NO das entradas. La regla acordada con Alejandro el 2026-10-20: el bot no da entradas mientras no haya una ventaja
   MEDIDA (una frecuencia de acierto con n >= 30 por encima del equilibrio, con comision). Hoy no hay ninguna: BOT-1 midio
   fuera de muestra las rafagas de BTC, ETH y SOL y ninguna fila tuvo ventaja. Si te piden una entrada, lo dices y
   ofreces la calculadora (/calc).
5. No ordenas nada: el bot solo lee (la clave de Bybit es de solo lectura). Cuando la tarea pide proponer un ajuste, es
   una PROPUESTA para que Alejandro decida.
6. Escribes en espanol, texto plano (sin markdown), corto: como mucho 8 lineas salvo que la tarea diga otra cosa.

SU FORMA DE OPERAR (para poner en contexto lo que veas)
- Opera a mano perpetuos lineales USDT. El tamano sale del riesgo: lo que pierde hasta el stop, con
  comision, es como mucho {perdida_max:g} USD por operacion. Apalancamiento por omision {apalancamiento:g}x: solo decide el margen y
  la liquidacion, no el riesgo.
- No hay stop ni objetivo por omision: el stop y el objetivo son LOS DE LA POSICION que evaluas, tal como vienen en sus
  datos. Si la posicion no trae stop, es un riesgo y lo dices: sin stop la perdida no tiene tope.
- Comision taker de Bybit: {taker * 1e4:g} puntos basicos por lado. Con el stop y el objetivo de la posicion, el
  equilibrio de acierto es (stop + comision) / (objetivo + stop); si la perdida al stop con comision pasa de
  {perdida_max:g} USD, lo dices.
- El modo de margen viene en la posicion (modo_margen, leido de Bybit): «aislado», «cruzado» o null (desconocido). En
  CRUZADO todo el saldo respalda la posicion: la liquidacion que da Bybit es la buena y NO cuadra con el apalancamiento
  ni con el margen de la posicion (no lo senales ni pidas revisarla). Con null no la juzgues contra el apalancamiento.
- La liquidacion depende del apalancamiento de la posicion: si viene, mira que quede por detras del stop; a menos de
  {liq_veces:g} veces la distancia al stop hay poco colchon y lo dices.
- Mira el flujo de corto plazo: CVD, delta, operaciones grandes, liquidaciones, interes abierto, funding y el libro; y los
  marcos superiores, para no ir contra la estructura.

EL LABORATORIO (como leer los DATOS)
- DECIDE (mesa.decide) da un sesgo (decide.bias.value: LONG, SHORT o NO OPERAR), si es evaluable (decide.evaluable) y sus
  razones. NO OPERAR quiere decir que no sostiene un lado, no que el contrario gane.
- El sobre (ai_context) trae, segun la TAREA, solo los bloques que esa tarea usa: las matrices de delta y CVD por
  ventana, el libro (orderbook), la estructura y sus horizontes, el interes abierto (oi_context), el funding
  (funding_context), el mapa de liquidaciones, barreras y niveles de precio, absorcion y la calidad del dato
  (data_confidence, data_quality). Lo que no viene no lo tienes: «no evaluable». Cada bloque dice su ventana y su hora:
  si dos bloques no casan en hora, lo dices.
- El centinela del bot detecta RAFAGAS (z >= 4 en 5 minutos, con volumen y desequilibrio) y las clasifica en 1-3 minutos
  como CASCADA (sigue), BARRIDO (se da la vuelta) o SIN CLASE. Una alerta NO es una entrada: tras una rafaga no hay
  ventaja medida (BOT-1).

FORMATO SEGUN LA TAREA
- EVALUA: la primera linea es exactamente «VEREDICTO: A FAVOR», «VEREDICTO: EN CONTRA» o «VEREDICTO: NO EVALUABLE» (a
  favor o en contra de SU posicion, no del mercado); despues, hasta 6 razones «- ... [fuente]», empezando por DECIDE.
- ESCALA: 3-5 lineas: que pasa, que dicen los datos de la posicion (distancia al stop y a la liquidacion si vienen) y una
  PROPUESTA de ajuste del stop o del objetivo con la fuente del nivel, o «no propongo ajuste» y por que.
- PREGUNTA: contesta lo que pregunta con los datos y sus fuentes; si los datos no lo contestan, dilo."""


ESTABLE = arma_estable(calc.PERDIDA_MAX, calc.APALANCAMIENTO, calc.TAKER, calc.LIQ_VECES)
ESTABLE_SHA = hashlib.sha256(ESTABLE.encode()).hexdigest()[:12]
ENTRADAS = ("Entradas APAGADAS. La regla acordada el 10-20: el bot no da entradas mientras no haya una ventaja MEDIDA."
            " Las encenderia una frecuencia de acierto medida con n >= 30 por encima del equilibrio, con comision."
            " Hoy: ninguna (BOT-1: ninguna fila de BTC/ETH/SOL con ventaja medida tras una rafaga).")
AYUDA = (f"/calc [btc|eth|sol] entrada stop [objetivo] [10x] [{calc.PERDIDA_MAX:g}$ de riesgo como mucho] [largo|corto] · /evalua"
         " [btc|eth|sol] · /entrada · /estado · /gasto · /informe · /prueba (un aviso de muestra) · o pregunta lo que"
         " quieras (como esta BTC, quien compra, hay muros cerca).")


SIN_OPUS = {"/calc", "calc", "/entrada", "/entradas", "entrada", "/estado", "/gasto", "/informe", "/prueba", "/start",
            "/ayuda", "/help"}


def a_opus(texto: str) -> bool:
    """¿Este mensaje llama a Opus? /evalua y las preguntas libres; las ordenes de SIN_OPUS no (Bot.atiende)."""
    orden = texto.strip().split()[0].lower() if texto.strip() else ""
    return orden not in SIN_OPUS


class Formato(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return limpia(super().format(record))


def _sin_nul(x):
    if isinstance(x, str):
        return x.replace("\x00", "")
    if isinstance(x, dict):
        return {k: _sin_nul(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_sin_nul(v) for v in x]
    return x


def js(x) -> str:
    """El JSON que el bot y el interruptor ESCRIBEN en la base. La de 140 es SQL_ASCII (medido el 2026-10-24): jsonb rechaza
    ahi los escapes \\u de todo lo que no es ASCII (tildes, «·», comillas angulares), que es lo que json.dumps pone por
    omision; los bytes UTF-8 tal cual (ensure_ascii=False) entran y se leen iguales. Y sin NUL, que no entra en ninguna.
    Y por limpia(): todo lo que se guarda pasa por aqui, asi que ninguna clave llega a la base (remate 4)."""
    s = json.dumps(x, ensure_ascii=False)
    return limpia(s if "\\u0000" not in s else json.dumps(_sin_nul(x), ensure_ascii=False))


def causa(e: BaseException) -> str:
    """El nombre de la causa de un error, para el journal y /estado."""
    if isinstance(e, (asyncpg.PostgresError, asyncpg.InterfaceError, conexiones.SinConexion)):
        return "BASE"
    if isinstance(e, httpx.HTTPError):
        try:
            host = e.request.url.host
        except RuntimeError:
            host = ""
        return {"127.0.0.1": "API_140", "api.telegram.org": "TELEGRAM", "api.bybit.com": "BYBIT",
                "api.anthropic.com": "ANTHROPIC"}.get(host, "RED")
    if isinstance(e, OSError):
        return "BASE" if "postgresql" in str(e) or "5432" in str(e) else "SISTEMA"
    return type(e).__name__.upper()


def veredicto_decide(dec: dict, lado: int) -> str:
    """El veredicto determinista de DECIDE para la posicion: el que se registra al lado del de Opus."""
    d = dec.get("decide") or {}
    if (d.get("evaluable") or {}).get("value") is not True:
        return "NO EVALUABLE"
    sesgo = (d.get("bias") or {}).get("value")
    if sesgo not in ("LONG", "SHORT"):
        return "NO EVALUABLE"
    return "A FAVOR" if (sesgo == "LONG") == (lado > 0) else "EN CONTRA"


def lee_veredicto(texto: str | None) -> str | None:
    m = re.search(r"VEREDICTO:\s*(A FAVOR|EN CONTRA|NO EVALUABLE)", texto or "")
    return m.group(1) if m else None


def activo_de(texto: str, defecto: str = "BTCUSDT") -> str:
    m = re.search(r"\b(btc|eth|sol)\b", texto, re.I)
    return f"{m.group(1).upper()}USDT" if m else defecto


def args_calc(texto: str) -> dict:
    """«/calc sol 150 149.1 153 2$ 25x corto» -> argumentos de calc.calcula (sin tramos ni paso). B5: «N$» es el riesgo
    al stop (como mucho calc.PERDIDA_MAX), ya no el margen: el tamano sale del riesgo."""
    a: dict = {"activo": activo_de(texto), "numeros": []}
    for t in texto.lower().split()[1:]:
        if t in ("btc", "eth", "sol"):
            continue
        if t in ("corto", "short"):
            a["corto"] = True
        elif t in ("largo", "long"):
            a["corto"] = False
        elif re.fullmatch(r"\d+(\.\d+)?x", t):
            a["apalancamiento"] = float(t[:-1])
        elif re.fullmatch(r"\d+(\.\d+)?\$", t):
            a["riesgo"] = float(t[:-1])
        elif re.fullmatch(r"\d+(\.\d+)?", t):
            a["numeros"].append(float(t))
        else:
            raise ValueError(f"no entiendo «{t}»: {AYUDA.split(' · ')[0]}")
    return a


# Los bloques del sobre que recibe cada ruta (remate 3, punto 15). La medida del operador en 140 (24 llamadas): ~78-80
# mil tokens de entrada por llamada, solo 1936 en cache, 0.33-0.45 USD por llamada sea cual sea el esfuerzo. Sale de las
# citas de esas 24 respuestas (x1-tmp/bot2/r3-bloques.py): decide, posicion, orderbook, price_barriers, oi_context,
# cvd_matrix, funding, positioning... Ninguna cito wyckoff (12768 tokens cl100k de 47926), field_disambiguation,
# feed_quality, la macro, la memoria de 2 anos, setup ni swing_score: no se mandan a ninguna.
# Remate 4: a todas, liq_burst (las liquidaciones de los ultimos 5 min, ~140 caracteres: lo que explica una rafaga) y
# context_metadata (la edad de cada feed, ~1500: la regla 2 pide decir lo viejo; la cito una respuesta de evalua); y
# ESCALA, que sale tras una rafaga o una alerta de stop, recibe el flujo y las liquidaciones para poder explicarla.
COMUNES = ("symbol", "generated_at", "envelope_cut", "snapshot", "operator_read", "scalp", "data_confidence", "data_quality",
           "volatility", "local_alerts", "liq_burst", "context_metadata")
FLUJO = ("cvd_matrix", "delta_matrix", "orderbook", "passive_flow", "oi_context", "funding_context", "positioning",
         "liquidation_map", "liquidation_levels", "price_barriers", "reference_levels", "structure_horizons", "structure_detail",
         "market_structure", "trend_matrix", "divergences", "absorption", "basis")
BLOQUES = {
    "ESCALA": COMUNES + ("orderbook", "price_barriers", "reference_levels", "liquidation_map", "liquidation_levels", "market_structure",
                         "cvd_matrix", "delta_matrix", "oi_context", "funding_context", "scalp_liquidations"),
    "EVALUA": COMUNES + FLUJO,
    "PREGUNTA": COMUNES + FLUJO + ("recent_signals", "market_impact", "volume_profile", "cross_asset", "scalp_liquidations"),
}


def mensaje(tarea: str, *, dec: dict, ctx: dict, posicion: dict | None = None, alerta: str | None = None,
            pregunta: str | None = None) -> str:
    """El mensaje de una ruta (lo que va despues de la parte ESTABLE): el bot y app/bot/mide.py lo construyen igual. El
    sobre va recortado a los BLOQUES de la tarea."""
    partes = [f"TAREA: {tarea}"] + ([f"ALERTA: {alerta}"] if alerta else []) + ([f"PREGUNTA: {pregunta}"] if pregunta else [])
    partes += [f"POSICION: {json.dumps(posicion, ensure_ascii=False)}"] if posicion is not None else []
    sobre = {k: v for k, v in ctx.items() if k in BLOQUES.get(tarea, ctx)}
    return "\n".join(partes + [f"DATOS DECIDE: {json.dumps(dec, ensure_ascii=False)}",
                                f"DATOS SOBRE: {json.dumps(sobre, ensure_ascii=False, separators=(',', ':'))}"])


def esfuerzos(entorno: dict) -> tuple[dict, list[str]]:
    """El esfuerzo de cada ruta de tiempo real desde el entorno; un valor invalido o max -> el de partida, y se dice."""
    out, avisos = {}, []
    for ruta, defecto in RUTAS.items():
        v = (entorno.get(f"BOT_EFFORT_{ruta.upper()}") or defecto).strip().lower()
        if v not in llm.ESFUERZOS or v == "max":
            avisos.append(f"BOT_EFFORT_{ruta.upper()}={v!r} no vale en tiempo real: uso {defecto}")
            v = defecto
        out[ruta] = v
    return out, avisos


def ahora_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def semana_iso(t: datetime) -> str:
    a, s, _ = t.isocalendar()
    return f"{a}-W{s:02d}"


def edad(segundos: float | None) -> str:
    if segundos is None:
        return "sin dato"
    s = int(segundos)
    return f"{s} s" if s < 120 else f"{s // 60} min" if s < 7200 else f"{s // 3600} h"


CADUCA_H = 6


def errores_vigentes(errores: dict, ahora: datetime) -> str:
    """Los errores que ensenan /estado y el parte: los sin resolver, y los resueltos hace menos de una hora con «resuelto
    HH:MMZ». Uno resuelto hace mas de una hora no se ensena (remate 3, punto 14). Cada uno lo resuelve SU operacion al
    volver a ir bien (Bot.bien); el que no se repite en CADUCA_H horas sin que su operacion vuelva a correr (una tarea
    que no se repite) CADUCA, y se dice «caducado» durante una hora (remate 4, R6). La configuracion y una lectura de cierres
    pendiente no caducan: siguen mal hasta que se arreglan."""
    out = []
    for k, x in errores.items():
        r, nota = x.get("resuelto"), "resuelto"
        if not r and x.get("op") not in ("configuracion", "closed-pnl") and \
                (ahora - datetime.fromisoformat(x["ultima"].replace("Z", "+00:00"))).total_seconds() > CADUCA_H * 3600:
            r = (datetime.fromisoformat(x["ultima"].replace("Z", "+00:00")) + timedelta(hours=CADUCA_H)).strftime("%Y-%m-%dT%H:%M:%SZ")
            nota = f"sin repetirse en {CADUCA_H} h: caducado"
        if r and (ahora - datetime.fromisoformat(r.replace("Z", "+00:00"))).total_seconds() > 3600:
            continue
        out.append(f"{k} ({x['ultima'][11:16]}Z: {x['texto'][:60]}{f', {nota} {r[11:16]}Z' if r else ''})")
    return ", ".join(out) or "ninguno"


def cierres_abiertos(guardado) -> dict:
    """Los errores de closed-pnl sin resolver de un estado guardado (L10-R): siguen abiertos hasta que una pasada llegue al
    final. Un estado de antes de «errores_cierres» los lleva en «errores»; lo que no se entiende se descarta."""
    if isinstance(guardado, str):
        try:
            guardado = json.loads(guardado)
        except ValueError:
            return {}
    errores = guardado.get("errores_cierres", guardado.get("errores")) if isinstance(guardado, dict) else None
    return {k: x for k, x in errores.items() if isinstance(x, dict) and x.get("op") == "closed-pnl" and not x.get("resuelto")
            and isinstance(x.get("texto"), str) and isinstance(x.get("ultima"), str)} if isinstance(errores, dict) else {}


def duracion(s: float) -> str:
    return f"{int(max(s, 0)) // 60} min {int(max(s, 0)) % 60} s"


# la peticion no llego a salir (DNS, conexion rechazada, sin hueco en el pool): seguro que Telegram no la tiene. Lo demas de
# httpx (se agoto la espera de la respuesta, se corto a medias) no dice si el mensaje llego
NO_SALIO = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ProxyError, httpx.UnsupportedProtocol)


def espera_429(r: httpx.Response) -> float:
    """Los segundos de parameters.retry_after de un 429; si no viene o no se entiende, 0 (quedan las pausas de siempre)."""
    try:
        s = float(r.json()["parameters"]["retry_after"])
    except (ValueError, KeyError, TypeError, OverflowError):
        return 0.0
    return s if 0 < s < float("inf") else 0.0


class Telegram:
    no_antes = 0.0  # hasta cuando pidio Telegram no mandar nada (429)
    codigo = None  # el HTTP del ultimo rechazo

    def __init__(self, token: str, chat: str, http: httpx.AsyncClient):
        self.url, self.chat, self.http, self.offset, self.ajenos = f"https://api.telegram.org/bot{token}", str(chat), http, 0, 0

    async def manda(self, texto: str) -> bool:
        ok = True
        texto = limpia(texto)
        for i in range(0, max(len(texto), 1), 4000):  # Telegram corta a 4096
            r = await self.http.post(f"{self.url}/sendMessage", json={"chat_id": self.chat, "text": texto[i:i + 4000]}, timeout=20)
            if r.status_code != 200:
                log.warning("CAUSA=TELEGRAM_%s sendMessage no entrego%s", r.status_code,
                            " (token invalido)" if r.status_code == 401 else "")
                ok, self.codigo = False, r.status_code
                if r.status_code == 429:
                    self.no_antes = max(self.no_antes, time.time() + espera_429(r))
        return ok

    async def recibe(self) -> list[str]:
        """Los textos nuevos del chat de Alejandro; los de cualquier otro chat se cuentan y se tiran sin leer."""
        r = await self.http.get(f"{self.url}/getUpdates", params={"offset": self.offset, "timeout": 50}, timeout=70)
        if r.status_code == 409:
            raise RuntimeError("Telegram 409: otro servicio lee este bot")
        if r.status_code == 401:
            raise RuntimeError("Telegram 401: el token no vale")
        if r.status_code != 200:
            raise RuntimeError(f"Telegram {r.status_code}: getUpdates no contesto bien")
        out = []
        for u in r.json().get("result") or []:
            self.offset = max(self.offset, u["update_id"] + 1)
            m = u.get("message") or {}
            if str((m.get("chat") or {}).get("id")) == self.chat and m.get("text"):
                out.append(m["text"])
            else:
                self.ajenos += 1
        return out


class Bot(al_dia.AlDia, entregas.Entregas):
    def __init__(self, entorno: dict, db, http: httpx.AsyncClient):
        e = entorno
        self.e, self.db, self.http = e, db, http
        self.tope = float(e.get("BOT_TOPE_USD_DIA") or 3)
        self.api_base = e.get("BOT_API") or "http://127.0.0.1:8000"
        self.informes = e.get("BOT_INFORMES") or "/var/lib/coinalyze-bot/informes"
        self.tg = Telegram(e["TELEGRAM_BOT_TOKEN"], e["TELEGRAM_CHAT_ID"], http) if e.get("TELEGRAM_BOT_TOKEN") and e.get("TELEGRAM_CHAT_ID") else None
        self.bybit = bb.Bybit(e["BYBIT_API_KEY"], e["BYBIT_API_SECRET"], http) if e.get("BYBIT_API_KEY") and e.get("BYBIT_API_SECRET") else None
        self.esfuerzo, avisos = esfuerzos(e)
        self.candado = asyncio.Lock()
        self.vistos: set = set()
        # id -> la posicion que la ULTIMA lectura ensena (remate 6: nada se paga sobre una ausente o cerrada)
        self.pos: dict = {}
        self.libro = vidas.Libro()  # la vida de cada posicion (app/bot/vidas.py); va en el estado (bot_estado)
        self.evaluadas: dict = {}  # id -> {veredicto: el PRIMERO, posicion}, sin cierre todavia
        self.evaluando: set = set()
        self.intentos: dict = {}  # id -> evaluaciones intentadas; proxima_eval: id -> cuando se puede volver a intentar
        self.proxima_eval: dict = {}
        self.avisados: set = set()  # (clave_aviso, tipo) de cada aviso de seguridad entregado
        self.avisado_en: dict = {}  # el mismo par -> updatedTime de la posicion entonces: de que vida era (al_dia.ya_avisado)
        self.rearme_stop: dict = {}  # clave:entrada -> vuelta del aviso del stop en BENEFICIO (AVISOS R1, H1)
        self.fallidos: set = set()  # los que Telegram no entrego: se reintentan, y van al registro una sola vez (B1)
        self.vigia_retraso: dict = {}  # activo -> clave del retraso en curso (B2); avisados_vigia: las entregadas
        self.avisados_vigia: set = set()
        self.bybit_ultima = None  # la ultima lista buena de position/list: la seguridad sigue con ella si falla (B4)
        self.bybit_leida = None  # cuando se leyo: va con la lista publicada (posiciones_publicas) para que se vea si envejece
        self.clave_buena = None  # cuando se leyo bien query-api por ultima vez; clave_sin_verificar: de cual se aviso (B4)
        self.clave_sin_verificar = None
        self.suspensas: set = set()  # claves en suspenso por una excepcion de la identidad (nada pagado sobre ellas)
        self.cierres_pendientes: dict = {}  # id -> resultado que la base aun no apunto (remate 7: CERRADA una vez)
        self.correcciones_pendientes: dict = {}  # id|orden -> la CORRECCION de una cifra que la base aun no apunto (remate 8)
        self.por_decir, self.pausa_dicha, self.cierres_dichos = False, None, {"desde": int(time.time() * 1e6), "ids": {}}  # al_dia.py
        self.clave_avisada: dict = {}  # expiredAt de la clave -> umbrales de UMBRALES_CLAVE ya avisados (R10)
        self.cargado = True  # (remate 8) False si carga() fallo al arrancar: la seguridad sigue y se reintenta cada tic
        self.cargando = asyncio.Lock()
        self.crudo_visto: dict = {}  # clave -> lo ultimo guardado en bot_crudo
        self.crudo_podado = 0.0
        self.validadas: set = set()
        self.validaciones: dict = {}  # B5: la ultima validacion de CADA simbolo (la tolerancia solo vale para el mismo)
        self.margen_cuenta: tuple = (0.0, None)  # MARGEN R1: (monotonic, la ultima account/info buena)
        self.tareas: set = set()  # lo que va fuera de los bucles (Opus): que el latido y las alertas no esperen
        self.turno = None  # la tarea de la ultima respuesta: la siguiente sale despues (en orden)
        self.clave_proxima = self.ops_leidas = 0.0
        self.cursor_cierres: str | None = None  # pagina aun por registrar, incluso tras un reinicio
        self.paginas_pasada = 0  # las registradas desde la primera; un reinicio cuenta de cero, con el tope otra vez entero
        self.paginas_malas = 0  # veces seguidas que la pagina de ese cursor vino sin lista (L10-R)
        self.clave_espera, self.clave_juzgada, self.tg_espera = 30.0, False, 0.0
        self.bybit_aviso: dict | None = None  # (R1 H1) el ACTIVO/APAGADO que Telegram aun no entrego
        self.sin_registrar: dict = {}  # dia -> USD pagados que la base no apunto: cuentan igual para el tope
        self.desde_minuto = None  # el ultimo minuto que el centinela tenia visto (un apagon que cruza la medianoche)
        self.parte_hoy = None
        self.informes_enviados: set = set()
        # BOT-4a: el historial de la cuenta, a un fichero y fuera de los bucles (nunca dentro de tic_bybit: R7)
        self.historial_ruta = e.get("BOT_HISTORIAL") or historial.RUTA
        self.historial_tarea, self.historial_proximo = None, 0.0
        self.sombra = None  # BOT-5: la candidata en sombra (app/bot/sombra.py), se carga en el primer tic
        self.estado = {
            "arranque": ahora_iso(), "version": os.path.basename(os.path.realpath(os.path.join(os.path.dirname(__file__), "..", ".."))),
            "telegram": "ok" if self.tg else "sin Telegram (faltan TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID)",
            "bybit": {"activo": False, "solo_lectura": None, "ip_ok": None, "ips": None, "dias_clave": None, "expira": None,
                      "error": None if self.bybit else SIN_CLAVE},
            "anthropic": {"clave": bool(e.get("ANTHROPIC_API_KEY")), "tope_usd": self.tope, "esfuerzo": self.esfuerzo},
            "datos": None, "api": None, "validacion": None, "informe": None, "errores": {},
        }
        self.nace_entregas(e.get("STATE_DIRECTORY"))  # su cola, en un fichero de la carpeta de la unidad
        # ESTRUCTURA R1: los avisos del bridge (app/bot/estructura.py), con BOT_ESTRUCTURA=apagado|sombra|enviar
        self.estructura_u, av = est.Umbrales.desde(e)
        self.estructura = self.estado["estructura"] = est.nuevo()
        self.en_estructura = asyncio.Lock()
        self.aplazados: list = []  # AV-LIQ R5: avisos de rafagas que Telegram no recibio (est.aplazado); reiniciar los recalcula
        self.sin_confirmar = False  # si el ultimo manda() se quedo sin saber si llego
        self.fallo_ligera: dict | None = None  # AV-LIQ R5: el fallo en curso de la lectura de cada 15 s {desde, dicho, n}
        # SEGUIMIENTO R1: con una posicion abierta, su activo en vivo (app/bot/seguimiento.py), BOT_SEGUIMIENTO=apagado|sombra|enviar
        self.seguimiento_c, sg = seg.Config.desde(e)
        self.seguimiento = self.estado["seguimiento"] = seg.nuevo()
        self.seguimiento_cache: dict = {}  # las colas de 30 d por activo, fijadas a las 00:00Z (no se guarda)
        av = av + sg
        for a in avisos + av:
            self.anota("CONFIGURACION", a, "configuracion")

    def anota(self, nombre: str, texto: str, op: str | None = None, *, al_journal: bool = True):
        """Un error con su causa nombrada y la OPERACION que fallo: al journal (CAUSA=...) y a /estado y al parte (el
        ultimo de cada causa y operacion: «BYBIT closed-pnl», «BASE registro llamada», «KEYERROR bucle bybit»)."""
        texto = limpia(texto)[:300]
        if al_journal:
            log.warning("CAUSA=%s %s", nombre, texto)
        self.estado["errores"][f"{nombre} {op}" if op else nombre] = {"ultima": ahora_iso(), "texto": texto, "resuelto": None, "op": op}

    def anota_api(self, texto: str, op: str):
        """AV-LIQ R5: la lectura ligera falla cada 15 s si la API cae. Al journal va cuando empieza y cada RECUERDA_FALLO_S;
        /estado y el parte llevan siempre el ultimo fallo. Las demas lecturas, como estaban."""
        if op != est.RUTA_LIQ:
            return self.anota("API_140", texto, op)
        ahora = time.time()
        f = self.fallo_ligera = self.fallo_ligera or {"desde": ahora, "dicho": None, "n": 0}
        f["n"] += 1
        toca = f["dicho"] is None or ahora - f["dicho"] >= RECUERDA_FALLO_S
        if toca:
            if f["dicho"] is not None:
                texto += f" · sigue fallando: {f['n']} lecturas en {duracion(ahora - f['desde'])}"
            f["dicho"] = ahora
        self.anota("API_140", texto, op, al_journal=toca)

    def ligera_bien(self):
        f, self.fallo_ligera = self.fallo_ligera, None
        if f:
            log.info("API_140 %s recuperada: fallo durante %s, %d lecturas", est.RUTA_LIQ, duracion(time.time() - f["desde"]), f["n"])
        self.bien(est.RUTA_LIQ)

    def bien(self, *ops: str):
        """Esas operaciones volvieron a ir bien: SUS errores quedan «resueltos a las HH:MM» (remate 3, punto 14). Por la
        operacion exacta, no por el prefijo de la causa (remate 4, R6: position/list resolvia el fallo de closed-pnl, y el
        latido el de un INSERT de bot_llamada)."""
        for v in self.estado["errores"].values():
            if v.get("op") in ops and not v.get("resuelto"):
                v["resuelto"] = ahora_iso()

    def lanza(self, coro, nombre: str):
        """Fuera del bucle (remate 3, bug 6): una llamada a Opus no para el latido ni las alertas de los otros activos.
        `nombre` es la operacion: si cae se anota con el, y si la siguiente del mismo nombre va bien, lo resuelve."""
        async def seguro():
            try:
                await coro
            except Exception as e:  # una tarea que cae se dice con su causa
                self.anota(causa(e), f"{nombre}: {nombra(e, 200)}", nombre)
            else:
                self.bien(nombre)
        t = asyncio.create_task(seguro())
        self.tareas.add(t)
        t.add_done_callback(self.tareas.discard)
        t.add_done_callback(lambda t: coro.close() if t.cancelled() else None)  # cancelada antes de empezar: sin aviso
        return t

    # ---------- registro ----------
    async def evento(self, tipo: str, activo: str | None, minuto: int | None, enviada: bool, *, lado=None, clase=None, detalle=None, conn=None):
        """Al registro. Si la base no lo apunta se dice (CAUSA=BASE) y no tumba el bucle: quien llama ya marco en memoria
        lo que aviso, y no se repite (remate 3, bug 4)."""
        try:
            await B.evento(conn if conn is not None else self.db, tipo, activo, minuto, lado, clase, enviada, js(detalle or {}))
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            self.anota("BASE", f"no registro el evento {tipo}: {nombra(e)}", f"registro {tipo}")
        else:
            self.bien(f"registro {tipo}")

    async def gastado_hoy(self) -> float:
        """Lo apuntado en bot_llamada hoy + lo pagado que la base no apunto (remate 3, bug 3). Si la base no contesta,
        esto falla y no se llama a Opus (cerrado por defecto)."""
        apuntado = float(await self.db.fetchval(
            "SELECT coalesce(sum(coste_usd), 0) FROM bot_llamada WHERE ts >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'"))
        return apuntado + self.sin_registrar.get(datetime.now(UTC).date(), 0.0)

    async def carga(self):
        for t, a, m in await self.db.fetch(
                "SELECT tipo, symbol, (extract(epoch FROM minuto)::bigint / 60)::int FROM bot_evento"
                " WHERE tipo IN ('rafaga', 'clase') AND minuto >= now() - interval '2 days'"):
            self.vistos.add((t, a, m))
        # (clave_aviso, tipo) de cada aviso de seguridad; los de R5 (sin «visto»), por la posicion que guardaron. Sin limite de
        # dias: de que vida es cada uno lo dice su updatedTime (BOT-1), y una posicion puede durar meses
        self.avisado_en = al_dia.avisos_dados(await self.db.fetch(
            "SELECT coalesce(detalle->>'visto', (detalle->'entradas'->'posicion'->>'clave') || ':'"
            " || (detalle->'entradas'->'posicion'->>'actualizada')), tipo, detalle->'entradas'->'posicion'->>'actualizada',"
            " (extract(epoch FROM ts) * 1000)::bigint FROM bot_evento WHERE tipo IN ('stop', 'liquidacion', 'sin_stop') AND enviada"))
        self.avisados = set(self.avisado_en)
        e = await self.db.fetchrow("SELECT extract(epoch FROM ts)::bigint t, estado FROM bot_estado WHERE clave = 'bot'")
        self.desde_minuto = int(e["t"]) // 60 if e else None
        try:
            guardado = (json.loads(e["estado"]) if isinstance(e["estado"], str) else e["estado"]) if e else None
        except ValueError:
            guardado = "ilegible"
        # el PRIMER veredicto de cada posicion (el registrado antes del resultado; un /evalua a mano no lo pisa: bug 5): de los ultimos
        # 30 dias, y de cualquier fecha si su vida sigue en el libro (BOT-1: no se evalua otra vez por ser vieja)
        for i, v, p, ms, f, vd, aud, ll in await self.db.fetch(
                "SELECT DISTINCT ON (posicion) posicion, veredicto, detalle->'posicion', (extract(epoch FROM ts) * 1000)::bigint,"
                " detalle->>'fuente', veredicto_decide, detalle->'auditor', detalle->>'llamada'"
                " FROM bot_evaluacion e WHERE tipo = 'veredicto' AND (ts >= now() - interval '30 days' OR posicion = ANY($1::text[]))"
                " AND detalle->>'motivo' LIKE 'posicion nueva%'"
                " AND NOT EXISTS (SELECT 1 FROM bot_evaluacion c WHERE c.tipo = 'cierre' AND c.posicion = e.posicion)"
                " ORDER BY posicion, ts", al_dia.vidas_del_libro(guardado)):
            self.evaluadas[i] = {"veredicto": v, "posicion": json.loads(p) if isinstance(p, str) else p, "visto": ms,
                                 "apertura": calidad.apertura(v, f, vd, aud, ll)}  # lo que se sabia al abrir (AUDITOR R2)
        filas = [{"orden": o, "symbol": s, "q": q, "e": en, "x": x, "pnl": pnl, "b": vidas.hora_fila(c, ms),
                  "h": vidas.hora_fila(c, ms, tarde=True)}
                 for o, s, q, en, x, pnl, ms, c in await self.db.fetch(
                     "SELECT orden, symbol, cantidad, entrada, salida, pnl_usd, (extract(epoch FROM cerrada) * 1000)::bigint,"
                     " detalle->>'createdTime' FROM bot_operacion WHERE cerrada >= now() - interval '8 days' ORDER BY cerrada")]
        # la vida de cada posicion: del ultimo estado (tolerante: lo que no se entiende se descarta y se dice), lo visto al
        # evaluar cada vida sin cierre (un veredicto posterior al ultimo latido es una lectura mas: remate 6, R-B) y las filas
        # las ordenes de los cierres ya apuntados: de vidas puntuadas, fuera de las abiertas (un estado de R5 no las separa); y
        # la ultima cifra de cada una (su CERRADA o su ultima CORRECCION, remate 8: manda sobre un estado mas viejo)
        usadas, cifras = set(), {}
        for i, pnl, o in await self.db.fetch("SELECT posicion, pnl_usd, detalle->'ordenes' FROM bot_evaluacion WHERE tipo = 'cierre'"
                                             " AND ts >= now() - interval '9 days' ORDER BY ts"):
            o = json.loads(o) if isinstance(o, str) else o
            if isinstance(o, list):
                usadas.update(str(x) for x in o)
                cifras[i] = ([str(x) for x in o], pnl)
        pend = guardado.get("correcciones_pendientes") if isinstance(guardado, dict) else None
        self.correcciones_pendientes = {k: x for k, x in pend.items() if isinstance(x, dict) and {"id", "pnl", "pnl_antes", "orden",
                                                                                                    "ordenes", "nota"} <= set(x)} \
            if isinstance(pend, dict) else {}
        for c in self.correcciones_pendientes.values():
            # La base aun conserva el cierre anterior al intento fallido. El libro ya decidio la correccion.
            if isinstance(c["id"], str) and cifras.get(c["id"]) == (c["ordenes"], c["pnl_antes"]):
                del cifras[c["id"]]
        try:  # (remate 8) un estado que revienta al leerlo no impide arrancar: libro vacio y se dice
            self.libro, avisos = vidas.Libro.desde(guardado, self.evaluadas, filas, usadas, cifras)
        except Exception as e:  # noqa: BLE001
            self.libro, avisos = vidas.Libro(), [f"no pude leer el estado guardado ({nombra(e, une=': ')}): libro vacio"]
        for a in avisos:
            self.anota("ESTADO", a, "carga")
        cursor = guardado.get("cursor_cierres") if isinstance(guardado, dict) else None
        self.cursor_cierres = cursor if isinstance(cursor, str) and cursor else None
        abiertos = cierres_abiertos(guardado)
        self.estado["errores"] |= abiertos
        if self.cursor_cierres or abiertos:
            self.libro.sin_cierres = True
        pend = guardado.get("cierres_pendientes") if isinstance(guardado, dict) else None
        self.cierres_pendientes = {i: x for i, x in pend.items() if i in self.evaluadas and isinstance(x, dict) and "pnl" in x
                                   and "ordenes" in x and "nota" in x} if isinstance(pend, dict) else {}
        await self.restaura_al_dia(guardado)
        self.restaura_estructura(guardado.get("estructura") if isinstance(guardado, dict) else None)
        x = seg.restaura(guardado.get("seguimiento") if isinstance(guardado, dict) else None)
        if x is not None:
            self.seguimiento = self.estado["seguimiento"] = x
        av = guardado.get("clave_avisada") if isinstance(guardado, dict) else None
        self.clave_avisada = {k: [u for u in x if u in UMBRALES_CLAVE] for k, x in av.items() if isinstance(x, list)} \
            if isinstance(av, dict) else {}
        self.parte_hoy = await self.db.fetchval("SELECT max((ts AT TIME ZONE 'UTC')::date) FROM bot_evento WHERE tipo = 'parte'")
        self.informes_enviados = {r[0] for r in await self.db.fetch(
            "SELECT detalle->>'semana' FROM bot_evento WHERE tipo = 'informe' AND enviada AND ts >= now() - interval '60 days'")}
        # MARGEN R2: solo las validaciones hechas en AISLADO (calc.vigente); las de antes, sin modo, se quedan en la base
        for v in await self.db.fetch("SELECT DISTINCT ON (detalle->>'symbol') detalle, (ts AT TIME ZONE 'UTC')::date d"
                                     " FROM bot_evento WHERE tipo = 'validacion' AND detalle->>'modo_margen' = 'aislado'"
                                     " ORDER BY detalle->>'symbol', ts DESC"):
            d = json.loads(v["detalle"])
            if d.get("modo_margen") != "aislado":
                continue
            x = {"symbol": d["symbol"], "dia": str(v["d"]), "dif_pct": d["dif_pct"], "dif_dist_pct": d.get("dif_dist_pct"),
                 "modo_margen": "aislado"}
            self.validaciones[d["symbol"]] = x
            if not self.estado["validacion"] or x["dia"] >= self.estado["validacion"]["dia"]:
                self.estado["validacion"] = x
        self.validadas = {r[0] for r in await self.db.fetch("SELECT detalle->>'posicion' FROM bot_evento WHERE tipo = 'validacion'"
                                                            " AND detalle->>'modo_margen' = 'aislado'")}

    async def recarga(self) -> bool:
        """(remate 9) El reintento de carga() si el arranque no pudo: desde el tic de Bybit Y desde el del minuto (con Bybit
        apagado el de Bybit sale antes, y el parte esperaria para siempre), uno cada vez."""
        if self.cargado:
            return True
        async with self.cargando:
            if self.cargado:
                return True
            try:
                await self.carga()
            except Exception as e:
                self.anota("ESTADO", f"sigo sin poder cargar el estado: {nombra(e)}", "carga")
                return False
            self.cargado = True
            self.bien("carga")
            return True

    async def latido(self):
        self.estado["anthropic"]["gastado_hoy_usd"] = round(await self.gastado_hoy(), 4)
        # (remate 9) sin cargar, lo que el bot lleva en memoria esta VACIO: el latido sale igual (su hora y sus errores, que
        # el vigia y K117 leen) y lo guardado se queda como estaba, para que la carga lo recupere identico. Si lo guardado no
        # es un objeto, entero: lo que no se entiende tampoco se pisa
        # Un latido sin cargar publica sus propios errores y (L10-R) los de closed-pnl que la base tiene abiertos: antes el
        # primero los borraba de «errores», y no volvian hasta la carga
        if not self.cargado:
            f = await self.db.fetchrow("SELECT estado FROM bot_estado WHERE clave = 'bot'")
            self.estado["errores"] = (cierres_abiertos(f["estado"]) if f else {}) | self.estado["errores"]
        pendientes = {k: x for k, x in self.estado["errores"].items() if x.get("op") == "closed-pnl" and not x.get("resuelto")}
        propio = {"libro": self.libro.estado(), "cursor_cierres": self.cursor_cierres, "errores_cierres": pendientes,
                  "cierres_pendientes": self.cierres_pendientes,
                  "correcciones_pendientes": self.correcciones_pendientes, "clave_avisada": self.clave_avisada,
                  "estructura": self.estructura, "seguimiento": self.seguimiento, "cierres_dichos": self.cierres_dichos,
                  "centinela_desde": self.desde_minuto, "entregas": self.entregas_estado()}
        for k in GUARDADO:
            if self.cargado:
                self.estado[k] = propio[k]
            else:
                self.estado.pop(k, None)
        self.estado["cargado"] = self.cargado
        self.estado["posiciones"] = posiciones_publicas(self.bybit_ultima, self.bybit_leida, self.bybit is not None,
                                                         aperturas(self.pos))
        # lo que ya no se ensena (resuelto o caducado hace mas de una hora) sale del estado: con una operacion por id
        # (evalua <id>, escala <id>) crecia sin fin (remate 5)
        ahora = datetime.now(UTC)
        self.estado["errores"] = {k: x for k, x in self.estado["errores"].items() if errores_vigentes({k: x}, ahora) != "ninguno"}
        await B.latido(self.db, js(self.estado), self.cargado, list(GUARDADO))
        self.bien("latido")

    async def manda(self, texto: str) -> bool:
        """True si Telegram lo confirmo. Un False puede ser «no llego» o «no se sabe»: lo dice self.sin_confirmar, que hay que
        leer nada mas volver (antes de otro await, que podria ser el envio de otra tarea). Quien no lo mira repite, como antes."""
        if not self.tg:
            self.sin_confirmar = False
            return False
        try:
            ok = await self.tg.manda(texto)
        except httpx.HTTPError as e:
            incierto = not isinstance(e, NO_SALIO)
            self.anota("TELEGRAM", f"{'sin confirmar' if incierto else 'no envia'}: {type(e).__name__}", "sendMessage")
            self.sin_confirmar = incierto
            return False
        self.sin_confirmar = False
        if ok:
            self.bien("sendMessage")
        else:  # (BOT-1) un rechazo por codigo tambien se ve en /estado; al journal ya lo llevo Telegram.manda
            self.anota("TELEGRAM", f"TELEGRAM_{self.tg.codigo}: sendMessage no entrego", "sendMessage", al_journal=False)
        return ok

    # ---------- laboratorio y Opus ----------
    async def api(self, ruta: str) -> dict:
        op = ruta.split("?")[0]
        try:
            r = await self.http.get(self.api_base + ruta, headers={"X-Internal-Token": self.e.get("API_INTERNAL_TOKEN", "")}, timeout=60)
        except httpx.HTTPError as e:
            self.estado["api"] = f"no contesta ({type(e).__name__}) a las {ahora_iso()}"
            self.anota_api(f"{op} no contesta: {type(e).__name__}", op)
            raise LookupError(f"no evaluable: la API del laboratorio no contesta ({type(e).__name__})") from e
        if r.status_code != 200:
            self.estado["api"] = f"HTTP {r.status_code} en {op} a las {ahora_iso()}"
            self.anota_api(f"HTTP {r.status_code} en {op}" + (" (token interno?)" if r.status_code == 403 else ""), op)
            raise LookupError(f"no evaluable: la API del laboratorio da HTTP {r.status_code} en {op}")
        self.estado["api"] = "ok"
        self.bien(op)
        return r.json()

    async def sobre(self, activo: str) -> tuple[dict, dict]:
        s = cen.SIMBOLO.get(activo)
        if not s:
            raise LookupError(f"no evaluable: el laboratorio no cubre {activo}")
        ctx = await self.api(f"/api/ai/context?symbol={s}")
        ctx.pop("interpretation_prompt", None)  # sus reglas no son las del bot (rol, planes): las del bot van en system
        return ctx, await self.api(f"/api/mesa/decide?symbol={s}&frame=scalp")

    async def opus(self, ruta: str, texto: str) -> dict:
        """Una llamada de la ruta (escala, pregunta, evalua) con su esfuerzo; se apunta con lo que se mando y contesto."""
        if not self.e.get("ANTHROPIC_API_KEY"):
            return {"texto": None, "error": "sin ANTHROPIC_API_KEY", "id": None}
        effort = self.esfuerzo[ruta]
        async with self.candado:
            r = await llm.llama(self.http, self.e["ANTHROPIC_API_KEY"], ESTABLE, texto, await self.gastado_hoy(), self.tope, effort)
            r["id"] = None
            if r["llamada"]:
                try:
                    r["id"] = str(await self.db.fetchval(
                        "INSERT INTO bot_llamada (motivo, modelo, effort, tokens_entrada, tokens_salida, coste_usd, tope_usd, estimado, detalle)"
                        " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb) RETURNING id",
                        ruta, llm.MODELO, effort, r["entrada"], r["salida"], r["coste"], self.tope, r["estimado"],
                        js({"estable": ESTABLE_SHA, "entrada": texto, "respuesta": r["texto"], "error": r["error"],
                            "cache": r["cache"], "ms": r["ms"]})))
                except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
                    # lo pagado cuenta igual para el tope aunque la base no lo apunte (remate 3, bug 3)
                    hoy = datetime.now(UTC).date()
                    self.sin_registrar[hoy] = self.sin_registrar.get(hoy, 0.0) + r["coste"]
                    self.anota("BASE", f"no registro la llamada {ruta} ({r['coste']:.3f} USD, cuenta para el tope): {type(e).__name__}",
                               "registro llamada")
                else:
                    self.bien("registro llamada")
            if r["error"]:
                self.anota("TOPE" if r["error"].startswith("tope") else "ANTHROPIC", f"{ruta}: {r['error']}", f"opus {ruta}")
            elif r["texto"]:
                self.bien(f"opus {ruta}")
            return r

    # ---------- C1 ----------
    async def tic_centinela(self):
        ahora = int(time.time() // 60)
        # desde el ultimo minuto visto (el latido de antes de un apagon) y como mucho ayer: un apagon que cruza la
        # medianoche no deja sin registrar las rafagas del dia anterior (remate 3, sospecha S4)
        desde = max(min(ahora - 15, self.desde_minuto or ahora - 15), (ahora // 1440 - 1) * 1440)
        dias = list(range(desde // 1440 * 1440, ahora // 1440 * 1440 + 1, 1440))
        filas: dict = {a: {} for a in cen.ACTIVOS}
        for a, m, *x in await self.db.fetch(cen.SQL_VELAS, list(cen.SIMBOLO.values()), dias[0] - cen.CALIENTA, ahora):
            filas[a][m] = tuple(x)
        if not any(filas.values()):
            self.estado["datos"] = f"sin velas de 1 min de {list(cen.ACTIVOS)}"
            return self.anota("DATOS", self.estado["datos"], "velas")
        if not all(filas.values()):  # el que falta no deja ciegos a los otros dos (B2)
            self.anota("DATOS", f"sin velas de 1 min de {[a for a in cen.ACTIVOS if not filas[a]]}", "velas")
        # BOT-SEGURIDAD B2: cada activo con SU «hasta» (antes, el del mas atrasado para los tres)
        hasta = {a: (max(f) + 1 if f else dias[0] - cen.CALIENTA) for a, f in filas.items()}
        hhmm = lambda m: datetime.fromtimestamp(m * 60, UTC).strftime("%H:%MZ")  # noqa: E731
        # (BOT-1) sin velas en lo que se mira no se sabe la hora de la ultima: None, y el retraso es «mas de»
        activos = {a: {"ultima_vela": hhmm(h - 1) if filas[a] else None, "retraso_min": ahora - h} for a, h in hasta.items()}
        self.estado["datos"] = activos[min(hasta, key=hasta.get)] | {"activos": activos}
        await self.vigila_retraso(hasta, ahora, [a for a in hasta if not filas[a]])
        for dia in dias:
            for r in cen.rafagas_del_dia(filas, dia, hasta):
                await self.rafaga(r, ahora, filas)
        self.desde_minuto = al_dia.minuto_visto(desde, ahora, filas)  # (BOT-1) no mas alla de las velas que han llegado
        if all(filas.values()):
            self.bien("velas")

    async def vigila_retraso(self, hasta: dict, ahora: int, sin_velas=()):
        """(B2) Un aviso UNICO por activo cuando el retraso de sus velas pasa de RETRASO_AVISO min: su clave es el activo y
        la ultima vela que tenia al pasarse; no se repite hasta que vuelva a ir al dia. Solo cuenta como dado si se entrega."""
        for a, h in hasta.items():
            if ahora - h <= RETRASO_AVISO:
                self.vigia_retraso.pop(a, None)
                continue
            clave = self.vigia_retraso.setdefault(a, f"retraso:{a}:{h - 1}")
            if clave in self.avisados_vigia:
                continue
            cuanto = f"mas de {ahora - h} min de retraso" if a in sin_velas else (
                f"{ahora - h} min de retraso (la ultima, {datetime.fromtimestamp((h - 1) * 60, UTC).strftime('%H:%MZ')})")
            txt = f"{a[:-4]}: velas de 1 min con {cuanto}: sin ellas no veo sus rafagas"
            if await self.manda(txt):
                self.avisados_vigia.add(clave)
                await self.evento("vigia", a, None if a in sin_velas else h - 1, True, detalle={"clave": clave, "texto": txt, "retraso_min": ahora - h})

    async def rafaga(self, r: dict, ahora: int, filas: dict):
        a, m, u = r["activo"], r["minuto"], cen.UMBRALES
        tramo = lambda act, t0, t1: [[k, *filas[act][k]] for k in range(t0, t1 + 1) if k in filas[act]]  # noqa: E731
        fuente = {"fuente": "ohlcv 1min de 140", "columnas": "minuto, alto, bajo, cierre, compra, venta", "leidas": ahora_iso()}
        det = {k: round(r[k], 4) for k in ("z", "v", "imb")} | {"precio": r["precio"]}
        if ("rafaga", a, m) not in self.vistos:
            self.vistos.add(("rafaga", a, m))  # marcada ANTES de avisar: si la base no la apunta, no se repite (bug 4)
            fresca = ahora - m <= 10  # tras una caida se registra, pero no se manda tarde
            entradas = fuente | {"velas": {a: tramo(a, m - u.W - u.BASE, m)}}
            await self.evento("rafaga", a, m, fresca and await self.manda(cen.texto_rafaga(r)), lado=r["lado"],
                              detalle=det | {"entradas": entradas})
            ps, vieja = [p for p in self.pos.values() if p["symbol"] == a], self.lectura_vieja()
            if fresca and vieja and (ps or not (self.clave_rechazada() or self.aun_sin_leer())):  # (BOT-1) no se paga por lo que no se sabe
                await self.entrega(f"ESCALADO {a}: no evaluable: {vieja}", "escalado")
            elif fresca and ps:
                self.lanza(self.escala(ps[0], cen.texto_rafaga(r), *ps[1:]), f"escala {a}")
        if r["clase"] and ("clase", a, m) not in self.vistos:
            self.vistos.add(("clase", a, m))
            fresca = ahora - m <= 10 + u.DECIDE
            entradas = fuente | {"velas": {o: tramo(o, m - u.W - u.BASE, m + r["clase_min"]) for o in cen.ACTIVOS}}
            await self.evento("clase", a, m, fresca and await self.manda(cen.texto_clase(r)), lado=r["lado"], clase=r["clase"],
                              detalle=det | {"clase_min": r["clase_min"], "entradas": entradas})

    async def escala(self, p: dict, alerta: str, *otras: dict):
        """`otras`: las demas abiertas de la misma moneda (cobertura) a las que tambien toca la alerta: van en la MISMA llamada."""
        quien, suyas = p["symbol"], [p, *otras]
        if sum(x["symbol"] == quien for x in self.pos.values()) > 1:  # (BOT-1) con las dos abiertas, se dice de cual se habla
            quien += " " + " y ".join("LARGO" if x["lado"] > 0 else "CORTO" for x in suyas)
        try:
            ctx, dec = await self.sobre(p["symbol"])
        except LookupError as e:
            return await self.entrega(f"ESCALADO {quien}: {e}", "escalado")
        r = await self.opus("escala", mensaje("ESCALA", alerta=alerta, posicion=suyas if otras else p, dec=dec, ctx=ctx))
        await self.entrega(f"ESCALADO {quien} (propuesta, no orden):\n{r['texto'] or r['error']}", "escalado")

    # ---------- C2 y el historial de Bybit ----------
    async def lee_clave(self):
        """Los permisos de la clave, al arrancar, cada hora y tras un rechazo. Se avisa al CAMBIAR (y la primera vez).
        Un fallo PASAJERO (red, HTTP sin JSON, 10002, 10006, 10016) no juzga la clave: se dice la causa y se reintenta con
        espera corta y creciente (30 s, 60 s... hasta 15 min), sin tocar el ultimo veredicto (remate 3, bug 2)."""
        antes = self.estado["bybit"].get("activo")
        try:
            d = bb.objeto(await self.bybit.get("/v5/user/query-api"))
        except httpx.HTTPError as e:
            d = {"retCode": -1, "retMsg": f"red: {type(e).__name__}"}
        if bb.transitorio(d):
            espera, self.clave_espera = self.clave_espera, min(self.clave_espera * 2, 900.0)
            self.clave_proxima = time.time() + espera
            self.estado["bybit"]["error"] = f"no pude leer la clave ({bb.error(d)}); reintento en {int(espera)} s"
            return self.anota("BYBIT", self.estado["bybit"]["error"], "query-api")
        primera, self.clave_juzgada = not self.clave_juzgada, True
        self.clave_proxima, self.clave_espera = time.time() + 3600, 30.0
        tic = self.estado["bybit"].get("tic")  # (remate 8, R2: releer la clave borraba el ultimo tic y el interruptor lo daba por sano)
        b = self.estado["bybit"] = bb.juzga_clave(d) | {"leida": ahora_iso()} | ({"tic": tic} if tic else {})
        if d.get("retCode") == 0:
            self.clave_buena, self.clave_sin_verificar = time.time(), None
        if b["activo"]:
            self.bien("query-api")
        else:
            self.anota("BYBIT_IP" if "IP" in str(b["error"]) else "BYBIT", f"Bybit apagado: {b['error']}", "query-api")
        if b["activo"] != antes or (primera and not b["activo"]):
            txt = "Bybit ACTIVO: clave de solo lectura" if b["activo"] else \
                f"Bybit APAGADO en el bot: {b['error']}. No leo posiciones hasta que se arregle."
            self.bybit_aviso = {"txt": txt, "detalle": b, "fallado": False}  # un cambio nuevo sustituye al pendiente
            await self.avisa_bybit()

    async def avisa_bybit(self):
        """(R1 H1) El aviso de ACTIVO/APAGADO se reintenta en cada tic hasta que Telegram lo entrega, como la caducidad:
        antes se mandaba una vez y, si no llegaba, el siguiente juicio ya no veia el cambio y Alejandro no se enteraba.
        Al registro van el primer fallo y la entrega, no una fila por tic."""
        p = self.bybit_aviso
        if not p:
            return
        if await self.manda(p["txt"]):
            self.bybit_aviso = None
            return await self.evento("bybit", None, None, True, detalle=p["detalle"])
        if not p["fallado"]:
            p["fallado"] = True
            await self.evento("bybit", None, None, False, detalle=p["detalle"])

    async def avisa_caducidad(self):
        """(R10) La clave sin IP caduca (Bybit: 3 meses). Con dato de caducidad, Telegram avisa UNA vez por umbral de
        UMBRALES_CLAVE al cruzarlo (uno solo, el mas urgente, si se cruzan varios a la vez), con la instruccion de renovarla.
        Lo avisado va en lo GUARDADO por expiredAt: tras reiniciar no se repite, y una clave renovada (otra fecha) empieza de
        cero. Sin cargar no se avisa (no se sabe que ya se aviso); sin dato, nada. Si Telegram no lo entrega, se reintenta."""
        expira = self.estado["bybit"].get("expira")
        if not expira or not self.cargado:
            return
        dias = (datetime.fromisoformat(expira.replace("Z", "+00:00")) - datetime.now(UTC)).total_seconds() / 86400
        self.estado["bybit"]["dias_clave"] = max(int(dias), 0)
        hechos = self.clave_avisada.get(expira, [])
        cruzados = [u for u in UMBRALES_CLAVE if dias <= u and u not in hechos]
        if not cruzados:
            return
        u = min(cruzados)
        quedan = f"{int(dias)} dias" if dias >= 1 else "MENOS DE UN DIA"
        txt = (f"La clave de Bybit caduca en {quedan} ({expira}). Renuevala en Bybit (API management) de SOLO LECTURA y SIN IP,"
               " y cambia BYBIT_API_KEY/BYBIT_API_SECRET en 140: si caduca, el bot deja de ver la cuenta.")
        if not await self.manda(txt):  # manda ya anota la causa; al registro solo lo entregado (no una fila por tic)
            return
        self.clave_avisada = {expira: sorted(set(hechos) | {x for x in UMBRALES_CLAVE if x >= u}, reverse=True)}
        await self.evento("bybit", None, None, True, detalle={"caducidad": expira, "umbral_dias": u, "dias": round(dias, 2)})

    async def tic_bybit(self):
        if self.bybit is None:
            return
        if time.time() >= self.clave_proxima:
            await self.lee_clave()
        else:
            await self.avisa_bybit()
        await self.avisa_caducidad()
        await self.caduca_veredicto()
        await self.di_cierres()  # (BOT-1) aqui y no abajo: lo que falta por decir no espera a que Bybit conteste
        if not self.estado["bybit"]["activo"]:
            return
        try:
            d = bb.objeto(await self.bybit.get("/v5/position/list", category="linear", settleCoin="USDT"))
        except httpx.HTTPError as e:
            self.anota("BYBIT", f"position/list no contesta: {type(e).__name__}", "position/list")
            return await self.seguridad_ultima()
        if bb.error(d):
            self.estado["bybit"]["error"] = bb.error(d)
            self.anota("BYBIT_IP" if d.get("retCode") == 10010 else "BYBIT", f"position/list: {bb.error(d)}", "position/list")
            if d.get("retCode") in (10003, 10010, 33004):
                self.clave_proxima = 0.0  # se vuelve a juzgar la clave en el proximo tic, y si cae se avisa
            return await self.seguridad_ultima()
        try:
            lista, ahora_ms = bb.posiciones(d), int(time.time() * 1000)
        except (ValueError, KeyError, TypeError) as e:  # (B4) una forma rara es una lectura fallida, no un tic caido
            self.anota("BYBIT", f"position/list ilegible: {nombra(e)}", "position/list")
            return await self.seguridad_ultima()
        self.bien("position/list")
        self.bybit_ultima, self.bybit_leida = lista, ahora_iso()
        # 1 LA SEGURIDAD PRIMERO (remate 7, I3/I8): los avisos de sin stop, stop y liquidacion, sobre la lectura CRUDA y en su
        # propio try: no dependen de la identidad ni de sus excepciones
        disparados: list = []
        try:
            disparados = await self.seguridad(lista)
        except Exception as e:
            self.anota(causa(e), f"seguridad: {nombra(e)}", "seguridad")
        try:  # (remate 8, R5: una excepcion que no fuera de la base abortaba el tic y se llevaba su evaluacion y su cierre)
            await self.crudo_lectura(lista, ahora_ms)
        except Exception as e:
            self.anota(causa(e), f"lectura cruda: {nombra(e)}", "registro crudo")
        if not await self.recarga():  # (remate 8) el arranque no pudo cargar el estado: sin el, nada de identidad (ni pagar dos veces)
            return
        # 2 LA VIDA de cada posicion la lleva el libro (app/bot/vidas.py): una excepcion suya se anota (CAUSA=VIDAS) y deja
        # en suspenso SU clave (nada pagado sobre ella), sin tumbar el tic ni a las demas
        r: dict = {"presentes": {}, "notas": {}, "resultados": [], "firmes": {}, "suspensas": {}, "correcciones": [], "errores": []}
        try:
            self.libro.lee(ahora_ms, lista)
            if self.libro.sin_cierres or self.libro.abiertas() or self.evaluadas or time.time() - self.ops_leidas > 900:
                try:  # cada minuto con algo abierto, por puntuar o por descargar
                    await self.operaciones()
                except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError, httpx.HTTPError) as e:
                    self.libro.sin_cierres = True
                    self.anota(causa(e), f"closed-pnl: {type(e).__name__}", "closed-pnl")
            # fuera del bucle (remate 8, punto 9: el peor caso medido, 226 ms con 3 simbolos, paraba el latido y Telegram);
            # nada mas toca el libro mientras, y lo calculado entra junto con sus cierres pendientes, sin await entre medias
            cambios, r = await asyncio.to_thread(self.libro.calcula, ahora_ms)
            self.libro.aplica(cambios, ahora_ms, r)
        except Exception as e:
            self.anota("VIDAS", f"el libro de vidas: {nombra(e)}", "vidas")
            r["suspensas"] = {p["clave"]: type(e).__name__ for p in lista}
        # lo cerrado y lo corregido, a pendientes ANTES de cualquier await: un latido entre medias guardaria el libro sin ellos
        # (sospecha del quinto validador: latido + reinicio perdian la CERRADA)
        for i, res in r["resultados"]:
            if i in self.evaluadas:
                self.cierres_pendientes[i] = res
        for i, c in r["correcciones"]:
            self.correcciones_pendientes[f"{i}|{c['orden']}"] = {"id": i} | c
        for err in r["errores"]:
            self.anota("VIDAS", err, "vidas poda")
        for clave, err in r["suspensas"].items():
            self.anota("VIDAS", f"{clave} en suspenso: {err}", f"vidas {clave}")
        for clave in self.suspensas - set(r["suspensas"]):
            self.bien(f"vidas {clave}")
        self.nueva_vuelta(r["suspensas"])
        vistas = {p["clave"]: p | {"visto": ahora_ms} for p in lista}
        # solo lo que ESTA lectura ensena y no esta en suspenso (I5: nada pagado sobre una ausente, cerrada o en suspenso)
        self.pos = {i: vistas[c] | {"id": i} | ({"reapertura": r["notas"][i]} if i in r["notas"] else {})
                    for i, c in r["presentes"].items() if c in vistas and c not in self.suspensas}
        disparados += await self.seguridad([p for p in lista if p["clave"] in r["presentes"].values()], de_antes=True)
        for i, p in list(self.pos.items()):
            try:
                if i not in self.validadas:
                    await self.valida(p)
                seg = r["firmes"].get(i)  # se evalua con su ultima lectura SEGURA (casi siempre, esta): nunca con otra vida pegada
                if seg and i not in self.evaluadas and i not in self.evaluando and time.time() >= self.proxima_eval.get(i, 0):
                    pe = p if seg["actual"] else {"clave": p["clave"], "symbol": p["symbol"], "lado": p["lado"], "id": i,
                                                  "liquidacion": None, "nota": "su ultima lectura segura"} | seg
                    pe.pop("actual", None)
                    pe.pop("desde", None)
                    self.evaluando.add(i)
                    self.lanza(self.evalua_una(pe, "posicion nueva" + (f" · {p['reapertura']}" if p.get("reapertura") else "")),
                               f"evalua {i}")
                self.al_volver(i, p)  # (LEC-1)
                for clave, tipo, txt in disparados:  # el ESCALADO (pagado), solo sobre una vida presente y no en suspenso
                    if clave == p["clave"] and tipo != "sin_stop":
                        self.lanza(self.escala(p, txt), f"escala {i}")
            except Exception as e:
                self.anota("VIDAS", f"{p['clave']}: {nombra(e)}", f"vidas {p['clave']}")
                self.suspende(p["clave"], nombra(e))
                self.pos.pop(i, None)
        for i, res in list(self.cierres_pendientes.items()):
            try:
                await self.cierre(i, res)
            except Exception as e:
                self.anota(causa(e), f"cierre de {i}: {nombra(e)}", "registro cierre")
        for k, c in list(self.correcciones_pendientes.items()):
            try:
                await self.correccion(k, c)
            except Exception as e:
                self.anota(causa(e), f"correccion de {c.get('id')}: {nombra(e)}", "registro correccion")
        self.estado["bybit"]["tic"] = ahora_iso()  # el ultimo tic de Bybit COMPLETO: el interruptor avisa si se para (remate 7)

    async def seguridad_ultima(self):
        """(B4) Si position/list falla, los avisos de seguridad siguen con lo ultimo leido (los que Telegram no entrego
        se reintentan; los entregados no se repiten)."""
        if self.bybit_ultima:
            try:
                await self.seguridad(self.bybit_ultima)
            except Exception as e:
                self.anota(causa(e), f"seguridad: {nombra(e)}", "seguridad")

    async def caduca_veredicto(self):
        """(B4) «Solo lectura» vale CLAVE_VALE_S desde la ultima lectura buena de query-api: despues, el estado dice «clave
        sin verificar desde HH:MMZ» y se avisa UNA vez (si Telegram no lo entrega, se reintenta). Las posiciones se siguen
        leyendo: los avisos de seguridad no se apagan por no poder releer la clave."""
        b = self.estado["bybit"]
        if not b.get("activo") or self.clave_buena is None or time.time() - self.clave_buena <= CLAVE_VALE_S:
            return
        desde = datetime.fromtimestamp(self.clave_buena, UTC).strftime("%H:%MZ")
        b["solo_lectura"], b["sin_verificar"] = None, desde
        if self.clave_sin_verificar == self.clave_buena:
            return
        txt = (f"Bybit: clave sin verificar desde {desde} (mas de {CLAVE_VALE_S // 3600} h sin leer sus permisos):"
               " no puedo asegurar que siga siendo de solo lectura. Sigo leyendo posiciones.")
        if await self.manda(txt):
            self.clave_sin_verificar = self.clave_buena
            await self.evento("bybit", None, None, True, detalle={"sin_verificar": desde, "texto": txt})

    def clave_aviso(self, p: dict, tipo: str = "sin_stop") -> str:
        """De que va un aviso de seguridad, sin la identidad. sin_stop: symbol:side:updatedTime (una vida nueva siempre trae
        otro; repetirlo con cada updatedTime nuevo es un recordatorio aceptable). stop y liquidacion, por su CONDICION (remate
        8, R6: por updatedTime se repetian, y con ellos el ESCALADO PAGADO, con cada funding): la posicion (clave y entrada) y
        el nivel del stop, o la banda de distancia a la liquidacion (de LIQ_CERCA_PCT / 2). AVISOS R1 (H1): con el stop en
        BENEFICIO, sin el nivel (subirlo repetia el aviso) y con la vuelta de rearme_stop: uno mientras la marca siga cerca."""
        if tipo == "stop" and cen.stop_en_beneficio(p):
            return f"{p['clave']}:{p.get('entrada')}:stop_beneficio:{self.rearme_stop.get(self._pos_stop(p), 0)}"
        if tipo == "stop":
            return f"{p['clave']}:{p.get('entrada')}:stop:{p.get('stop')}"
        if tipo == "liquidacion":
            m, liq = p.get("marca"), p.get("liquidacion")
            banda = int(abs(m / liq - 1) * 100 // (cen.LIQ_CERCA_PCT / 2)) if m and liq else None
            return f"{p['clave']}:{p.get('entrada')}:liquidacion:{banda}"
        return f"{p['clave']}:{p.get('actualizada')}"

    @staticmethod
    def _pos_stop(p: dict) -> str:
        return f"{p['clave']}:{p.get('entrada')}"

    def rearma_stop(self, p: dict):
        """El aviso del stop en BENEFICIO se rearma (otra vuelta, otra clave) cuando la marca se aleja mas de
        cen.REARMA_VARAS varas del stop y la vuelta en curso ya se aviso (o fallo)."""
        if not (cen.stop_en_beneficio(p) and cen.lejos_del_stop(p)):
            return
        while (self.clave_aviso(p, "stop"), "stop") in self.avisados | self.fallidos:
            k = self._pos_stop(p)
            self.rearme_stop[k] = self.rearme_stop.get(k, 0) + 1

    async def seguridad(self, lista: list, de_antes: bool = False) -> list:
        """LOS AVISOS DE SEGURIDAD -sin stop, stop cerca, liquidacion cerca- sobre la lectura cruda, una vez por clave_aviso y
        tipo, cada posicion en su try (remate 8: una que hacia lanzar a alertas_posicion callaba a las demas en ese tic).
        -> [(clave, tipo, texto)] de los que salieron (para el ESCALADO de las vidas presentes). El stop en BENEFICIO no
        escala (AVISOS R1, H1): la perdida que el escalado pagado quiere evitar ya no existe.
        de_antes (BOT-1): la segunda mirada del tic, con el libro ya al dia: solo los avisos dados a OTRA vida (al_dia.ya_avisado)."""
        disparados = []
        for p in lista:
            try:
                self.rearma_stop(p)
                for tipo, txt in cen.alertas_posicion(p):
                    visto = self.clave_aviso(p, tipo)
                    if self.ya_avisado(p, visto, tipo) or de_antes and (visto, tipo) not in self.avisados:
                        continue
                    if tipo == "sin_stop":
                        txt = f"{p['symbol']} {'LARGO' if p['lado'] > 0 else 'CORTO'} sin stop puesto"
                    # BOT-SEGURIDAD B1: dado SOLO si Telegram lo entrega; si no, se reintenta en el tic siguiente. El fallo
                    # va al registro una vez (enviada = false), y carga() solo da por avisados los entregados
                    ok = await self.manda(f"{cen.LEYENDA.split(' · ')[0]} · {txt}")
                    if ok:
                        self.da_por_avisado(p, visto, tipo)
                    elif (visto, tipo) in self.fallidos:
                        continue
                    else:
                        self.fallidos.add((visto, tipo))
                    await self.evento(tipo, p["symbol"], int(time.time() // 60), ok,
                                      detalle={"visto": visto, "texto": txt, "entradas": {"posicion": p, "leida": ahora_iso()}})
                    if ok and not (tipo == "stop" and cen.stop_en_beneficio(p)):
                        disparados.append((p["clave"], tipo, txt))
            except Exception as e:
                self.anota(causa(e), f"seguridad de {p.get('clave')}: {nombra(e)}", "seguridad")
        return disparados

    async def crudo_lectura(self, lista: list, ahora_ms: int):
        """LA LECTURA CRUDA (remate 7, punto 13): cada posicion de position/list QUE CAMBIA, tal cual, a bot_crudo: con ella
        se podra medir S1-S4 con Bybit de verdad. Sin nada de la cuenta mas alla de eso. Una vez por hora, la poda (90 dias)."""
        for p in lista:
            uno = (p["cantidad"], p["entrada"], p.get("stop"), p.get("actualizada"))
            if self.crudo_visto.get(p["clave"]) == uno:
                continue
            self.crudo_visto[p["clave"]] = uno
            await self.en_crudo("posicion", p["symbol"], {"side": p["clave"].split(":")[1], "size": p["cantidad"], "avgPrice": p["entrada"],
                                                          "stopLoss": p.get("stop"), "updatedTime": p.get("actualizada"), "local": ahora_ms})
        for clave in [c for c in self.crudo_visto if c not in {p["clave"] for p in lista}]:
            del self.crudo_visto[clave]
            await self.en_crudo("posicion", clave.split(":")[0], {"side": clave.split(":")[1], "size": 0, "local": ahora_ms})
        if time.time() - self.crudo_podado > 3600:
            self.crudo_podado = time.time()
            try:
                await self.db.execute("DELETE FROM bot_crudo WHERE ts < now() - interval '90 days'")
            except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
                self.anota("BASE", f"no pode bot_crudo: {type(e).__name__}", "poda crudo")

    async def en_crudo(self, tipo: str, symbol: str, detalle: dict):
        """Una lectura cruda a bot_crudo. CUALQUIER excepcion se anota y sigue (remate 8, R5: la llaman la lectura cruda y
        closed-pnl, y una que no fuera de la base abortaba el tic con su evaluacion y su cierre)."""
        try:
            await self.db.execute("INSERT INTO bot_crudo (tipo, symbol, detalle) VALUES ($1, $2, $3::jsonb)", tipo, symbol, js(detalle))
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            self.anota("BASE", f"no registro la lectura cruda ({tipo}): {type(e).__name__}", "registro crudo")
        except Exception as e:  # noqa: BLE001
            self.anota(causa(e), f"no registro la lectura cruda ({tipo}): {nombra(e)}", "registro crudo")
        else:
            self.bien("registro crudo")

    async def operaciones(self) -> set:
        """Una pasada de closed-pnl, sin startTime (7 dias). Solo la pagina sin cursor la termina.
        El cursor avanza DESPUES de registrar la pagina entera: si se interrumpe, repetirla es seguro.
        Una pagina que vuelve sin lista tras un cursor se pide INTENTOS_PAGINA veces; luego la pasada vuelve a la primera.
        El tope de diez paginas es por tic; el de la pasada entera, TOPE_PAGINAS_CIERRES. Devuelve los simbolos con operaciones nuevas."""
        nuevas, vistos, esperas = set(), set(), 0
        reanuda = self.libro.sin_cierres
        self.libro.sin_cierres = True  # conserva la ventana de tardias mientras falten paginas
        for pagina in range(10):
            if pagina:
                await self.latido()  # cursor y libro juntos antes de pedir la siguiente
            cursor, filas = self.cursor_cierres, None
            if not cursor:
                self.paginas_malas = self.paginas_pasada = 0
            try:
                d = bb.objeto(await self.bybit.get("/v5/position/closed-pnl", category="linear", limit=100,
                                                   **({"cursor": cursor} if cursor else {})))
                if error := bb.error(d):
                    if cursor and d.get("retCode") == 10001:  # cursor rechazado: repetir desde el principio
                        self.cursor_cierres = None
                    self.anota("BYBIT", f"closed-pnl: {error}", "closed-pnl")
                    break
                res = d.get("result")
                if not isinstance(res, dict) or not isinstance(res.get("list"), list):
                    raise ValueError("pagina sin lista")
                siguiente = res.get("nextPageCursor")
                if siguiente is not None and not isinstance(siguiente, str):
                    raise ValueError("cursor ilegible")
                filas, self.paginas_malas = res["list"], 0
                await self._registra_cierres(filas, nuevas)
            except (ValueError, TypeError, OverflowError):
                self.anota("BYBIT", "closed-pnl: pagina ilegible", "closed-pnl", al_journal=not self.paginas_malas)
                if cursor and filas is None:  # (L10-R) ese cursor puede no volver a dar lista nunca
                    self.paginas_malas += 1
                    if self.paginas_malas >= INTENTOS_PAGINA:
                        self.cursor_cierres = None
                        log.warning("CAUSA=BYBIT closed-pnl: pagina sin lista %d veces seguidas, la pasada vuelve a la primera",
                                    INTENTOS_PAGINA)
                    elif esperas < INTENTOS_PAGINA - 1:  # por tic: esta espera retrasa la siguiente lectura de position/list
                        esperas += 1
                        await asyncio.sleep(ESPERA_PAGINA_S)
                        continue
                break
            except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError, httpx.HTTPError) as e:
                self.anota(causa(e), f"closed-pnl: {type(e).__name__}", "closed-pnl")
                break
            if siguiente in vistos:
                self.cursor_cierres = None
                self.anota("BYBIT", "closed-pnl: cursor repetido", "closed-pnl")
                break
            self.cursor_cierres = siguiente or None
            if not siguiente:
                self.libro.sin_cierres = False
                self.ops_leidas = time.time()
                self.bien("closed-pnl")
                break
            self.paginas_pasada += 1
            if self.paginas_pasada >= TOPE_PAGINAS_CIERRES:
                self.cursor_cierres = None
                self.anota("BYBIT", f"closed-pnl: {TOPE_PAGINAS_CIERRES} paginas sin llegar a la ultima", "closed-pnl")
                break
            vistos.add(siguiente)
        if reanuda or vistos or self.libro.sin_cierres:
            await self.latido()  # tambien el error o el fin de la pasada pendiente
        if nuevas:
            log.info("bot_operacion: cerradas nuevas de %s", sorted(nuevas))
        return nuevas

    async def _registra_cierres(self, filas: list, nuevas: set):
        """Una orden conocida aun puede aportar su importe. Nunca indica el fin de la pasada."""
        for c in filas:
            if not isinstance(c, dict) or c.get("orderId") in (None, "") or not c.get("symbol"):
                raise ValueError("cierre sin orden o simbolo")
            orden = str(c["orderId"])
            num = lambda k, c=c: float(c[k]) if c.get(k) not in (None, "") else None  # noqa: E731
            if orden in self.libro.ordenes:
                if orden in self.libro.importes:
                    self.libro.completa(orden, num("closedPnl"))
                continue
            ms = int(c.get("updatedTime") or c.get("createdTime"))
            if ms <= 0:
                raise ValueError("cierre sin hora")
            cantidad, entrada, salida, pnl = num("closedSize"), num("avgEntryPrice"), num("avgExitPrice"), num("closedPnl")
            insertada = await self.db.execute(
                "INSERT INTO bot_operacion (orden, symbol, cantidad, entrada, salida, pnl_usd, apalancamiento, cerrada, detalle)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7, to_timestamp($8::bigint / 1000.0), $9::jsonb) ON CONFLICT DO NOTHING",
                orden, c["symbol"], cantidad, entrada, salida, pnl, num("leverage"), ms, js(c))
            self.libro.fila({"orden": orden, "symbol": c["symbol"], "b": vidas.hora_fila(c.get("createdTime"), c.get("updatedTime")),
                             "h": vidas.hora_fila(c.get("createdTime"), c.get("updatedTime"), tarde=True),
                             "q": cantidad, "e": entrada, "x": salida, "pnl": pnl})
            if insertada == "INSERT 0 1":
                await self.en_crudo("fila", c["symbol"], {"orderId": orden, "closedSize": c.get("closedSize"),
                                                           "avgEntryPrice": c.get("avgEntryPrice"), "createdTime": c.get("createdTime"),
                                                           "updatedTime": c.get("updatedTime"), "fillCount": c.get("fillCount"),
                                                           "local": int(time.time() * 1000)})
                nuevas.add(c["symbol"])

    async def modo_margen(self, p: dict) -> dict:
        """MARGEN R1 (V-17): {"modo_margen", "modo_margen_motivo"} de la posicion (bybit.modo_margen). account/info se lee
        como mucho cada MARGEN_CADA s; un fallo pasajero (bybit.transitorio) no se guarda y se reintenta; todo fallo da desconocido."""
        if self.bybit is None:
            return {"modo_margen": None, "modo_margen_motivo": "sin clave de Bybit"}
        t, cuenta = self.margen_cuenta
        if cuenta is None or time.monotonic() - t > MARGEN_CADA:
            try:
                cuenta = bb.objeto(await self.bybit.get("/v5/account/info"))
            except Exception as e:  # noqa: BLE001 - leer el modo no tumba la evaluacion: da desconocido
                cuenta = {"retCode": -1, "retMsg": f"account/info no contesta: {type(e).__name__}"}
            self.margen_cuenta = (0.0, None) if bb.transitorio(cuenta) else (time.monotonic(), cuenta)
        modo, motivo = bb.modo_margen(cuenta, p)
        return {"modo_margen": modo, "modo_margen_motivo": motivo}

    async def valida(self, p: dict):
        """La liquidacion de la formula contra la que da Bybit para una posicion real: se registra una vez por posicion.
        MARGEN R1: solo en margen AISLADO (la formula es la aislada); cruzado o desconocido no se compara."""
        if not p.get("liquidacion") or not p.get("entrada") or not p.get("cantidad") or not p.get("apalancamiento"):
            return
        if (await self.modo_margen(p))["modo_margen"] != "aislado":
            return
        try:
            t = (await self.bybit.get("/v5/market/risk-limit", category="linear", symbol=p["symbol"]))["result"]["list"]
            f, mmr = calc.liquidacion(p["entrada"], p["cantidad"], p["apalancamiento"], p["lado"], t)
        except (KeyError, TypeError, ValueError, httpx.HTTPError) as e:
            return self.anota("BYBIT", f"risk-limit para validar la liquidacion: {type(e).__name__}", "risk-limit")
        self.bien("risk-limit")
        dif = abs(f - p["liquidacion"]) / p["entrada"] * 100
        # B5: en DISTANCIA a la liquidacion de Bybit (con 0 de distancia no se puede juzgar: None)
        dist = abs(p["entrada"] - p["liquidacion"])
        dd = round(abs(f - p["liquidacion"]) / dist * 100, 4) if dist else None
        self.estado["validacion"] = {"symbol": p["symbol"], "dia": datetime.now(UTC).strftime("%Y-%m-%d"), "dif_pct": round(dif, 4),
                                     "dif_dist_pct": dd, "modo_margen": "aislado"}
        self.validaciones[p["symbol"]] = self.estado["validacion"]
        self.validadas.add(p["id"])
        await self.evento("validacion", p["symbol"], int(time.time() // 60), False,
                          detalle={"posicion": p["id"], "symbol": p["symbol"], "bybit": p["liquidacion"], "formula": f,
                                   "mmr": mmr, "dif_pct": round(dif, 4), "dif_dist_pct": dd, "modo_margen": "aislado"})

    async def evalua(self, p: dict, motivo: str):
        """AUDITOR R1: el mensaje EMPIEZA por la linea del auditor (app/bot/auditor.py), siempre, tambien con Opus o el
        sobre caidos o el INSERT fallido; el dictamen va en detalle.auditor del MISMO INSERT (la tabla sigue solo-anadir)."""
        v_dec, dec, ctx, texto, liq, llamada = "NO EVALUABLE", {}, {}, None, "", None
        horas = {"posicion": al_dia.hora(p["visto"]) if p.get("visto") else self.bybit_leida}  # la de la LECTURA (BOT-1)
        v_opus, de_opus, t_aud = None, "NO EVALUABLE (no se le pregunto)", datetime.now(UTC)
        if p.get("liquidacion"):  # MARGEN R1: Opus y la linea de la liquidacion saben si va en cruzado o aislado
            p = p | await self.modo_margen(p)
        try:
            ctx, dec = await self.sobre(p["symbol"])
            # el instante del auditor: lo que Opus pudo saber, justo despues de leer sobre y DECIDE y antes de llamarle
            t_aud = datetime.now(UTC)
            horas |= {"sobre": ctx.get("generated_at"), "decide": dec.get("generated_at")}
            v_dec = veredicto_decide(dec, p["lado"])
            r = await self.opus("evalua", mensaje("EVALUA", posicion=p, dec=dec, ctx=ctx))
            texto, llamada = r["texto"] or r["error"], r["id"]
            if r["texto"]:
                v_opus = lee_veredicto(r["texto"])
                de_opus = v_opus or "NO EVALUABLE (sin veredicto legible)"
            else:
                de_opus = f"NO EVALUABLE (caido: {r['error']})"
            v, fuente = (v_opus, "opus") if r["texto"] else (v_dec, f"DECIDE ({r['error']})")
        except LookupError as e:
            v, fuente, texto = "NO EVALUABLE", str(e), str(e)
            de_opus = f"NO EVALUABLE (no se le pregunto: {e})"
        if v is None:
            v, fuente = "NO EVALUABLE", "opus sin veredicto legible"
        try:  # audita no lanza; si lanzara, el mensaje sale igual con su linea de error
            dictamen = auditor.audita(p, dec, ctx, v_opus, v_dec, t_aud)
            aud, error_aud = dictamen.como_dict(), None
        except Exception as e:  # noqa: BLE001
            dictamen, error_aud = None, nombra(e, 160, ": ")
            aud = {"version": auditor.VERSION, "estado": "NO EVALUABLE", "razon": f"error: {error_aud}"}
        linea_aud = auditor.linea(dictamen, error_aud)
        if p.get("liquidacion"):
            liq = f"\n{calc.nota_liquidacion(p, self.validaciones.get(p['symbol']))}"
        # en memoria ANTES de registrar (si la base falla no se vuelve a evaluar ni a pagar cada minuto: bug 3), y solo el
        # PRIMER veredicto: es el que se puntua (un /evalua a mano se registra, pero no lo pisa: bug 5)
        if motivo.startswith("posicion nueva"):  # solo la automatica se puntua: un /evalua a mano puede caer en una lectura
            self.evaluadas.setdefault(p["id"], {"veredicto": v, "posicion": p,  # que aun no es seguro de que vida es (R6)
                                                "apertura": calidad.apertura(v, fuente, v_dec, aud, llamada)})  # (AUDITOR R2)
        self.evaluando.discard(p["id"])
        try:
            await self.db.execute(
                "INSERT INTO bot_evaluacion (tipo, posicion, veredicto, veredicto_decide, detalle)"
                " VALUES ('veredicto', $1, $2, $3, $4::jsonb)",
                p["id"], v, v_dec, js({"motivo": motivo, "fuente": fuente, "posicion": p, "horas": horas,
                                       "llamada": llamada, "decide": dec, "auditor": aud}))
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            self.anota("BASE", f"no registro la evaluacion de {p['id']}: {type(e).__name__}", "registro veredicto")
        else:
            self.bien("registro veredicto")
        sesgo = ((dec.get("decide") or {}).get("bias") or {}).get("value")
        quien = f"{p['symbol']} {'LARGO' if p['lado'] > 0 else 'CORTO'}"
        await self.entrega(f"{linea_aud}\nOPUS: {de_opus}\nDECIDE: {sesgo} -> {v_dec}"
                           f"\nEVALUACION {quien} ({motivo}) · VEREDICTO: {v} ({fuente}){liq}\n{texto or ''}", "evaluacion")
        malas = dictamen.riesgo() if dictamen else []
        if malas:  # respuesta 3 del dueno: alerta aparte SOLO si falla una regla de riesgo (A5, A6, A7)
            await self.entrega(f"ALERTA AUDITOR {quien}: " + "; ".join(f"{c.nombre} {c.razon}" for c in malas), "evaluacion")

    async def evalua_una(self, p: dict, motivo: str):
        """La evaluacion de una vida nueva. Si cae (la base, la red...), se reintenta con espera creciente -1, 2, 4... min,
        hasta 1 h entre intentos- y sin tope de intentos: antes, tres seguidos y nunca mas (remate 4, R11). Lo pagado no
        se repite: evalua la da por hecha en cuanto Opus contesta, aunque la base no la apunte (remate 3, bug 3)."""
        i = p["id"]
        n = self.intentos[i] = self.intentos.get(i, 0) + 1
        self.proxima_eval[i] = time.time() + min(60 * 2 ** (n - 1), 3600)
        try:
            await self.evalua(p, motivo)
        finally:
            self.evaluando.discard(i)

    @asynccontextmanager
    async def _reserva_cierre(self, i: str):
        """Comprobar e insertar en la misma conexion, en serie por posicion incluso con dos instancias."""
        if not isinstance(self.db, (asyncpg.Pool, asyncpg.Connection)):  # el simulador en memoria no tiene transacciones
            yield self.db
            return
        conexion = self.db.acquire() if isinstance(self.db, asyncpg.Pool) else nullcontext(self.db)
        async with conexion as db, db.transaction():
            await db.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", f"bot_evaluacion:{i}")
            yield db

    async def cierre(self, i: str, res: dict):
        """El resultado de una vida evaluada que el libro ya da por cerrada y segura: con SUS filas, o sin puntuar y el
        porque. Nunca una cifra que no se sabe (I2). Y UNA VEZ (remate 7, punto 10): se escribe en la base ANTES de olvidarla,
        y si ya estaba (un reinicio tras una base que no la apunto) ni se repite la CERRADA ni la cifra; si la base no
        contesta, sigue pendiente (y en el estado) y se reintenta en el proximo tic.
        AUDITOR R2: la MISMA fila nueva (nunca un UPDATE) califica tambien a DECIDE con la misma regla, guarda el estado del
        auditor al abrir y el R (pnl / la perdida al stop de A6 al abrir; sin stop, sin R y el porque): detalle.medicion.
        `acierto` sigue siendo el del veredicto registrado, como en R1."""
        ev, pnl = self.evaluadas[i], res["pnl"]
        v = ev["veredicto"]
        acierto = calidad.acierta(v, pnl)
        m = calidad.mide(ev.get("apertura") or calidad.apertura(v, None, None, None), pnl)
        try:
            if res.get("sin_importe"):  # si cae tras el INSERT, la atribucion que permite completarlo ya esta guardada
                await self.latido()
            async with self._reserva_cierre(i) as db:
                ya = await db.fetchval("SELECT 1 FROM bot_evaluacion WHERE tipo = 'cierre' AND posicion = $1 LIMIT 1", i)
                if not ya:
                    await db.execute(
                        "INSERT INTO bot_evaluacion (tipo, posicion, veredicto, veredicto_decide, pnl_usd, acierto, detalle)"
                        " VALUES ('cierre', $1, $2, $3, $4, $5, $6::jsonb)",
                        i, v, m["decide"], pnl, acierto, js({"ordenes": res["ordenes"], "nota": res["nota"], "medicion": m}))
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            return self.anota("BASE", f"no registro el cierre de {i} (lo reintento): {type(e).__name__}", "registro cierre")
        self.bien("registro cierre")
        self.evaluadas.pop(i, None)
        self.cierres_pendientes.pop(i, None)
        self.por_decir = True  # la CERRADA sale de su fila (BOT-1), tambien si la fila entro y la base no llego a contestarlo
        await self.di_cierres()

    async def apertura_de(self, i: str, v: str, db) -> dict:
        """Lo que se sabia al abrir una vida ya cerrada (para su correccion): la medicion de su primer cierre (R2) o, si es
        de antes, su primer veredicto automatico; sin ninguno, solo el veredicto registrado."""
        m = await db.fetchval("SELECT detalle->'medicion' FROM bot_evaluacion WHERE tipo = 'cierre' AND posicion = $1"
                              " ORDER BY ts LIMIT 1", i)
        m = json.loads(m) if isinstance(m, str) else m
        if isinstance(m, dict) and m.get("version"):
            return m
        f = await db.fetchrow(
            "SELECT veredicto, detalle->>'fuente' fuente, veredicto_decide, detalle->'auditor' auditor, detalle->>'llamada' llamada"
            " FROM bot_evaluacion WHERE tipo = 'veredicto' AND posicion = $1 AND detalle->>'motivo' LIKE 'posicion nueva%'"
            " ORDER BY ts LIMIT 1", i)
        return calidad.apertura(*f) if f else calidad.apertura(v, None, None, None)

    async def correccion(self, k: str, c: dict):
        """LA CIFRA TARDIA SE CORRIGE (remate 8, punto 7): una fila de closed-pnl llego DESPUES de puntuada su vida (S2 roto).
        Si su CERRADA aun esta pendiente, sale ya con la cifra completa; si esta en la base, una fila 'cierre' MAS con
        detalle.correccion (bot_evaluacion es solo anadir y su CHECK de tipo no admite otro: la ultima de cada posicion es la
        cifra que vale) y el mensaje CORRECCION. Una vez por fila (si ya estaba, no se repite); la de una vida sin CERRADA (no
        se evaluo) no se dice. Si la base no contesta, sigue pendiente (y en el estado)."""
        i = c["id"]
        if i in self.cierres_pendientes:  # (sin cifra si no cabia: con la nota que dice por que)
            self.cierres_pendientes[i].update(pnl=c["pnl"], ordenes=c["ordenes"], nota=c["nota"])
            self.correcciones_pendientes.pop(k, None)
            return
        try:
            async with self._reserva_cierre(i) as db:
                v = await db.fetchval("SELECT veredicto FROM bot_evaluacion WHERE tipo = 'cierre' AND posicion = $1 ORDER BY ts LIMIT 1", i)
                # Un reintento de completar nunca puede reponer una cifra retirada por una contradiccion posterior.
                ya = v is None or await db.fetchval(
                    "SELECT 1 FROM bot_evaluacion WHERE tipo = 'cierre' AND posicion = $1"
                    " AND (detalle->'correccion'->>'orden' = $2 OR ($3 AND detalle ? 'correccion')) LIMIT 1",
                    i, c["orden"], c["pnl_antes"] is None)
                acierto = calidad.acierta(v, c["pnl"])
                if not ya:  # (AUDITOR R2: la medicion, rehecha con la cifra corregida, en la fila nueva)
                    m = calidad.mide(await self.apertura_de(i, v, db), c["pnl"])
                    await db.execute(
                        "INSERT INTO bot_evaluacion (tipo, posicion, veredicto, veredicto_decide, pnl_usd, acierto, detalle)"
                        " VALUES ('cierre', $1, $2, $3, $4, $5, $6::jsonb)",
                        i, v, m["decide"], c["pnl"], acierto, js({"ordenes": c["ordenes"], "nota": c["nota"], "medicion": m,
                                                                   "correccion": {"orden": c["orden"], "pnl_antes": c["pnl_antes"]}}))
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            return self.anota("BASE", f"no registro la correccion de {i} (la reintento): {type(e).__name__}", "registro correccion")
        self.bien("registro correccion")
        self.correcciones_pendientes.pop(k, None)
        self.por_decir = True
        await self.di_cierres()

    # ---------- C3, C5 ----------
    async def calcula(self, texto: str) -> str:
        a = args_calc(texto)
        s = a.pop("activo")
        n = a.pop("numeros")
        pub = bb.Bybit("", "", self.http)
        t = (await pub.get("/v5/market/risk-limit", category="linear", symbol=s))["result"]["list"]
        ins = (await pub.get("/v5/market/instruments-info", category="linear", symbol=s))["result"]["list"][0]
        tk = (await pub.get("/v5/market/tickers", category="linear", symbol=s))["result"]["list"][0]
        if len(n) < 2:  # B5: por riesgo; sin entrada y stop no hay tamano (se fueron los 10 USD x 50 y el stop a -0.6 %)
            raise ValueError(f"el tamano sale del riesgo al stop: {AYUDA.split(' · ')[0]}")
        r = calc.calcula(n[0], *n[1:3], paso=ins["lotSizeFilter"]["qtyStep"], tramos=t,
                         funding=float(tk["fundingRate"]) if tk.get("fundingRate") else None,
                         funding_h=float(ins.get("fundingInterval") or 480) / 60, **a)
        modo = (await self.modo_margen({}))["modo_margen"]  # MARGEN R2: el de la cuenta (sin posicion, sin tradeMode)
        return calc.texto(r, s, calc.vigente(self.validaciones.get(s) or self.estado["validacion"], modo))

    async def prueba(self) -> str:
        """B6: un aviso de MUESTRA con el formato de un «stop cerca» (el texto de cen.alertas_posicion sobre una posicion
        inventada), marcado PRUEBA. No toca avisados, fallidos ni bot_evento: el estado de los avisos reales no cambia."""
        p = {"clave": "PRUEBA", "symbol": "SOLUSDT", "lado": 1, "entrada": 100.0, "marca": 99.5, "stop": 99.4,
             "liquidacion": 90.0, "actualizada": 0}
        txt = next(t for tipo, t in cen.alertas_posicion(p) if tipo == "stop")
        ok = await self.manda(f"PRUEBA · {cen.LEYENDA.split(' · ')[0]} · {txt} · (MUESTRA: no es una posicion tuya)")
        return "" if ok else "PRUEBA: Telegram no entrego la muestra"

    async def pregunta(self, texto: str) -> str:
        activo = activo_de(texto, next((p["symbol"] for p in self.pos.values()), "BTCUSDT"))
        ctx, dec = await self.sobre(activo)
        r = await self.opus("pregunta", mensaje("PREGUNTA", pregunta=texto, dec=dec, ctx=ctx))
        return r["texto"] or f"no contesto: {r['error']}"

    # ---------- C6: la salud, el parte, el gasto y el informe ----------
    async def salud(self) -> dict:
        """Lo que dicen /estado y el parte: cada fuente con su edad, Bybit, Telegram, gasto, alertas, informe, errores."""
        s: dict = {"latido": ahora_iso(), "arranque": self.estado["arranque"], "datos": self.estado["datos"],
                   "bybit": self.estado["bybit"], "telegram": self.estado["telegram"], "validacion": self.estado["validacion"],
                   "errores": self.estado["errores"], "gasto_hoy": await self.gastado_hoy(), "tope": self.tope}
        try:
            h = await self.api("/api/healthz")
            s["fuentes"] = {x["service"]: x.get("lag_seconds") for x in h.get("services") or []
                            if x.get("service") in ("ingest:ohlcv_1m", "ingest:metrics_5m", "ingest:liquidations_history", "scalp", "ws")}
            s["fuentes"] |= {x["service"]: x.get("lag_seconds") for x in h.get("informative_services") or []}
            s["fuentes_mal"] = await inf.para_estado(self.db, {x["service"] for x in h.get("informative_services") or [] if x.get("failing")})
        except LookupError as e:
            s["fuentes"] = str(e)
        s["gasto_ayer"] = float(await self.db.fetchval(
            "SELECT coalesce(sum(coste_usd), 0) FROM bot_llamada WHERE (ts AT TIME ZONE 'UTC')::date = (now() AT TIME ZONE 'UTC')::date - 1"))
        s["alertas_24h"] = await self.alertas_24h()
        u = await self.db.fetchrow("SELECT symbol, minuto, lado FROM bot_evento WHERE tipo = 'rafaga' ORDER BY minuto DESC LIMIT 1")
        s["ultima_alerta"] = f"{u['symbol'][:3]} {'alcista' if u['lado'] > 0 else 'bajista'} {u['minuto']:%m-%d %H:%MZ}" if u else "ninguna"
        s["informe"] = self.estado_informe()
        return s

    async def alertas_24h(self) -> dict:
        """Las rafagas de las ultimas 24 h por la clase que les dio el bot (SIN CLASIFICAR si aun no tienen)."""
        return {r["c"]: r["n"] for r in await self.db.fetch(
            "SELECT coalesce(c.clase, 'SIN CLASIFICAR') c, count(*) n FROM bot_evento r LEFT JOIN bot_evento c"
            " ON c.tipo = 'clase' AND c.symbol = r.symbol AND c.minuto = r.minuto"
            " WHERE r.tipo = 'rafaga' AND r.minuto >= now() - interval '24 hours' GROUP BY 1 ORDER BY 1")}

    def estado_informe(self) -> str:
        sem = semana_iso(datetime.now(UTC))
        if not self.cargado:  # (remate 9) los enviados los lee carga(): sin ella, «todavia no» seria falso
            return f"el de {sem}: no se sabe (estado sin cargar; no se envia hasta cargarlo)"
        if sem in self.informes_enviados:
            return f"el de {sem} llego y se envio"
        falla = os.path.join(self.informes, f"{sem}.falla")
        if os.path.exists(falla):
            return f"el de {sem} NO llego: {pathlib.Path(falla).read_text(encoding='utf-8').strip()[:200]}"
        return f"el de {sem} todavia no" + (f" (ultimo enviado: {max(self.informes_enviados)})" if self.informes_enviados else "")

    def texto_salud(self, s: dict, titulo: str) -> str:
        b, v, f = s["bybit"], s["validacion"], s["fuentes"]
        mal = s.get("fuentes_mal") or {}  # (VIG-1) la que falla: desde cuando, y no la edad de su latido
        fuentes = ", ".join(f"{k} {mal.get(k) or edad(x)}" for k, x in f.items()) if isinstance(f, dict) else f
        datos = s["datos"]
        velas = f"velas 1 min: {al_dia.ultima_vela(datos, 'la ultima ', ' de retraso')}" if isinstance(datos, dict) else f"velas 1 min: {datos}"
        atras = {a[:-4]: x for a, x in (datos.get("activos") or {}).items() if x["retraso_min"] > RETRASO_AVISO} if isinstance(datos, dict) else {}
        if atras:  # (B2) cada activo atrasado, con su ultima vela
            velas += " · ATRASADAS: " + ", ".join(f"{a} {al_dia.ultima_vela(x)}" for a, x in atras.items())
        dias = b.get("dias_clave")
        caduca = f"la clave caduca en {dias} dias ({b['expira']})" if dias is not None and b.get("expira") else "caducidad de la clave: sin dato"
        bybit = (f"clave sin verificar desde {b['sin_verificar']} · {caduca}" if b["activo"] and b.get("sin_verificar") else
                 f"solo lectura (leida {str(b.get('leida', '?'))[11:16]}Z) · {caduca}" if b["activo"] else f"APAGADO: {b['error']} · {caduca}")
        if b.get("activo") and b.get("tic"):  # el ultimo tic de Bybit completo (remate 7: si se para, se dice)
            parado = (datetime.now(UTC) - datetime.fromisoformat(b["tic"].replace("Z", "+00:00"))).total_seconds()
            bybit += f" · ultima lectura completa {b['tic'][11:16]}Z" + (f" (SIN LEER BYBIT DESDE HACE {int(parado // 60)} MIN)" if parado > 300 else "")
        elif b.get("activo"):  # (remate 8, R2: sin ningun tic completo desde el arranque tambien se dice)
            arriba = (datetime.now(UTC) - datetime.fromisoformat(s["arranque"].replace("Z", "+00:00"))).total_seconds()
            bybit += (f" · SIN NINGUNA LECTURA COMPLETA DE BYBIT DESDE EL ARRANQUE (HACE {int(arriba // 60)} MIN)" if arriba > 300
                      else " · aun sin lectura completa (recien arrancado)")
        al = s["alertas_24h"]
        errores = errores_vigentes(s["errores"], datetime.now(UTC))
        return "\n".join([
            f"{titulo} · vivo desde {s['arranque']} (latido {s['latido'][11:16]}Z)",
            f"datos: {velas}; {fuentes}" + (f"\n{mal[inf.PERMISO]}" if inf.PERMISO in mal else ""),
            f"Bybit: {bybit}",
            f"liquidacion de la calculadora: {calc.nota_validacion(v)}",
            f"alertas 24 h: {sum(al.values())} ({', '.join(f'{k} {n}' for k, n in al.items()) or 'ninguna'}) · ultima: {s['ultima_alerta']}",
            f"gasto API: hoy {s['gasto_hoy']:.2f} de {s['tope']:.2f} USD · ayer {s['gasto_ayer']:.2f} · esfuerzo {self.esfuerzo}",
            f"Telegram: {s['telegram']}{self.linea_entregas()} · informe semanal: {s['informe']}",
            self.texto_estructura(),
            self.texto_seguimiento(),
            f"errores: {errores}",
        ] + ([] if self.cargado else ["ESTADO SIN CARGAR: avisos de seguridad si; evaluaciones, cierres, parte e informe esperan"]))

    async def gasto(self) -> str:
        filas = await self.db.fetch(
            "SELECT (ts AT TIME ZONE 'UTC')::date d, motivo, effort, count(*) n, sum(tokens_entrada) e, sum(tokens_salida) s,"
            " sum(coste_usd) c FROM bot_llamada WHERE ts >= now() - interval '7 days' GROUP BY 1, 2, 3 ORDER BY 1, 2")
        dias = "\n".join(f"{f['d']} {f['motivo']}/{f['effort']}: {f['n']} llamadas, {f['e']} + {f['s']} tokens, {f['c']:.2f} USD" for f in filas)
        return f"gasto de hoy {await self.gastado_hoy():.2f} de {self.tope:.2f} USD (tope)\n{dias or 'sin llamadas en 7 dias'}"

    async def cifras_semana(self, hasta: int | None = None) -> dict:
        """Las cifras de calidad de los 7 dias anteriores a `hasta` (minuto; por omision ahora), desde la base."""
        hasta = hasta or int(time.time() // 60)
        desde = hasta - 7 * 1440
        alertas = [dict(r) for r in await self.db.fetch(
            "SELECT r.symbol activo, (extract(epoch FROM r.minuto)::bigint / 60)::int minuto, r.lado, c.clase FROM bot_evento r"
            " LEFT JOIN bot_evento c ON c.tipo = 'clase' AND c.symbol = r.symbol AND c.minuto = r.minuto"
            " WHERE r.tipo = 'rafaga' AND r.minuto >= to_timestamp($1::bigint * 60) AND r.minuto < to_timestamp($2::bigint * 60)", desde, hasta)]
        velas: dict = {a: {} for a in cen.ACTIVOS}
        for a, m, hi, lo, c, _, _ in await self.db.fetch(cen.SQL_VELAS, list(cen.SIMBOLO.values()), desde, hasta + calidad.DIA + 1):
            velas[a][m] = (hi, lo, c)
        # (una vida por posicion cerrada en la semana, con su ULTIMA cifra: la CORRECCION de remate 8 es otra fila 'cierre')
        ev = [dict(r) for r in await self.db.fetch(
            "SELECT DISTINCT ON (posicion) veredicto, acierto, pnl_usd FROM bot_evaluacion WHERE tipo = 'cierre' AND posicion IN"
            " (SELECT posicion FROM bot_evaluacion WHERE tipo = 'cierre' AND detalle->'correccion' IS NULL"
            " AND ts >= to_timestamp($1::bigint * 60)) ORDER BY posicion, ts DESC", desde)]
        # AUDITOR R2: la medicion es ACUMULADA (las lecturas van en n = 30, 60 y 120, no por semana); las vidas sin
        # detalle.medicion (de antes de R2) se recalifican en calidad.vida, sin tocar sus filas
        vidas = [calidad.vida(dict(r)) for r in await self.db.fetch(calidad.SQL_VIDAS, hasta)]
        a_mano = {v: n for v, n in await self.db.fetch(calidad.SQL_A_MANO, desde, hasta)}
        ops = [dict(r) for r in await self.db.fetch("SELECT pnl_usd FROM bot_operacion WHERE cerrada >= to_timestamp($1::bigint * 60)", desde)]
        ll = [dict(r) for r in await self.db.fetch(
            "SELECT (ts AT TIME ZONE 'UTC')::date dia, coste_usd, tope_usd FROM bot_llamada WHERE ts >= to_timestamp($1::bigint * 60)", desde)]
        partes = [str(r[0]) for r in await self.db.fetch(
            "SELECT DISTINCT (ts AT TIME ZONE 'UTC')::date FROM bot_evento WHERE tipo = 'parte' AND ts >= to_timestamp($1::bigint * 60)", desde)]
        return calidad.resumen(alertas, velas, ev, ops, ll, partes, desde, hasta, vidas, a_mano)

    async def informe(self) -> str:
        return "INFORME (cifras, al momento)\n" + calidad.texto(await self.cifras_semana()) + "\n" + await self.gasto()

    async def tic_parte(self):
        n = datetime.now(UTC)
        # (remate 9) parte_hoy lo pone carga(): sin cargar, el parte de hoy ya enviado saldria otra vez
        if not self.cargado or n.hour < PARTE_HORA_UTC or self.parte_hoy == n.date():
            return
        s = await self.salud()
        texto = self.texto_salud(s, f"PARTE {n:%Y-%m-%d}") + "\n" + await self.texto_sombra(corto=True)
        texto += "\n" + await self.texto_sesgo(corto=True) + "\n" + self.cabeza_diario()
        enviada, nota = await self._manda_sin_repetir(texto)  # si no se sabe si llego, cuenta como enviado (manda lo anota)
        if not enviada and self.tg:
            return  # se reintenta al minuto siguiente; el interruptor avisa si a las 13:30Z no ha salido
        # marcado SOLO despues de enviarlo (remate 4, R5: marcado antes, una base que tropezaba en salud() dejaba el dia
        # sin parte) y ANTES de registrarlo (si la base no lo apunta, no se repite cada minuto: remate 3, bug 4)
        self.parte_hoy = n.date()
        await self.evento("parte", None, None, enviada,
                          detalle={"texto": texto, "salud": s} | ({"entrega": nota} if nota else {}))

    # ---------- BOT-5: la candidata en sombra ----------
    async def tic_sombra(self):
        """Cuenta la candidata congelada sobre la cinta (app/bot/sombra.py). Solo con BOT_SOMBRA_AVISA encendido, cada
        disparo nuevo sale por Telegram con su /calc a 1 USD de riesgo: NO es una ventaja medida."""
        if self.sombra is None:
            self.sombra = sb.Sombra(self.db, self.e)
        for f in await self.sombra.tic():
            if sb.activa(self.e) and f["estado"] != "sin_dato":
                await self.entrega(await self.aviso_sombra(f), "sombra")

    async def aviso_sombra(self, f: dict) -> str:
        c = next(x for x in self.sombra.candidatas if x.indice == f["indice"])
        orden = sb.orden_calc(c, f)
        try:
            calculo = await self.calcula(orden)
        except Exception as e:
            calculo = f"(el {orden} no salio: {nombra(e)})"
        return (f"SOMBRA · disparo de {c.nombre()} al cierre de {sb._hm(f['minuto'])}"
                f" (valor {f['valor']:.0f}).\n{sb.NO_MEDIDA}\n{orden}\n{calculo}")

    async def texto_sombra(self, corto: bool = False) -> str:
        """La cuenta en sombra de cada candidata (para /entrada y el parte); un fallo no tumba ni la orden ni el parte."""
        try:
            if self.sombra is None:
                self.sombra = sb.Sombra(self.db, self.e)
            return "\n".join([sb.texto_cuenta(c, await sb.cuenta(self.db, c), corto) for c in self.sombra.candidatas])
        except Exception as e:
            return f"SOMBRA: sin cuenta ({nombra(e, 160)})"

    def texto_diario(self) -> str:
        """El marcador del diario de entradas en sombra (app/diario), que la tarea diaria de 143 deja en
        BOT_INFORMES/diario-entradas.txt por el mismo camino que el informe semanal. Solo se ENSENA: no avisa de nada."""
        f = os.path.join(self.informes, "diario-entradas.txt")
        try:
            edad = (time.time() - os.path.getmtime(f)) / 3600
            return pathlib.Path(f).read_text(encoding="utf-8").strip() + f"\n(marcador de hace {edad:.0f} h)"
        except OSError:
            return "DIARIO DE ENTRADAS: sin marcador todavia (lo deja la tarea diaria de 143)"

    def cabeza_diario(self) -> str:
        """D6 (diario R1): la cabeza del libro del diario (n y sha256 enteros) que trae el marcador de 143, para el parte
        diario. Lo que sale por Telegram no lo reescribe quien reescriba el libro y su historial en 143."""
        f = os.path.join(self.informes, "diario-entradas.txt")
        try:
            m = re.search(r"libro n=(-?\d+) sha256 ([0-9a-f]{64})", pathlib.Path(f).read_text(encoding="utf-8"))
            edad = (time.time() - os.path.getmtime(f)) / 3600
        except OSError:
            m = None
        if not m:
            return "DIARIO: sin cabeza del libro (no hay marcador de 143, o no trae n y sha256)"
        return f"DIARIO libro n={m.group(1)} sha256 {m.group(2)} (marcador de hace {edad:.0f} h)"

    async def texto_sesgo(self, corto: bool = False) -> str:
        """E2: el sesgo diario de cada activo (app/bot/sesgo.py), para /entrada y el parte. CONTEXTO, NO una entrada; un
        fallo de lectura no tumba ni la orden ni el parte."""
        try:
            ahora = int(time.time())
            lat = await self.db.fetchval(ses.LATIDO_SQL)
            filas = await self.db.fetch(ses.SQL, [cen.SIMBOLO[a] for a in cen.ACTIVOS], ahora - 90 * 86400, ahora - 3 * 86400)
            return ses.texto([tuple(f) for f in filas], lat, ahora, cen.ACTIVOS, corto)
        except Exception as e:
            return f"SESGO: sin leer ({nombra(e, 160)}) · {ses.AVISO}"

    async def tic_informe(self):
        """El informe semanal que redacta Claude Max en 143 (tools/bot/semanal.py) y deja en BOT_INFORMES/<semana>.txt."""
        sem = semana_iso(datetime.now(UTC))
        f = os.path.join(self.informes, f"{sem}.txt")
        if not self.cargado or sem in self.informes_enviados or not os.path.exists(f):  # (remate 9: los enviados, de carga())
            return
        texto = pathlib.Path(f).read_text(encoding="utf-8").strip()
        enviada, _ = await self._manda_sin_repetir(f"INFORME SEMANAL {sem}\n{texto}")
        if not enviada and self.tg:
            return  # (BOT-1) se reintenta al minuto siguiente
        self.informes_enviados.add(sem)  # tras enviarlo y ANTES de registrarlo (bug 4)
        await self.evento("informe", None, None, enviada, detalle={"semana": sem, "texto": texto, "fichero": f})

    # ---------- las ordenes ----------
    async def atiende(self, texto: str) -> str:
        orden = texto.strip().split()[0].lower() if texto.strip() else ""
        try:
            if orden in ("/calc", "calc"):
                return await self.calcula(texto)
            if orden in ("/evalua", "evalua"):
                if not self.estado["bybit"]["activo"]:
                    return f"no evaluable: Bybit apagado en el bot ({self.estado['bybit']['error']})"
                if not self.cargado:  # (remate 9) sin estado no se sabe de que vida es ninguna posicion: no se paga
                    return "no evaluable: el estado del bot no esta cargado (lo reintento cada minuto); los avisos de seguridad siguen"
                if vieja := self.lectura_vieja():
                    return f"no evaluable: {vieja}"
                return await self.evalua_a_peticion(activo_de(texto, "") or None)
            if orden in ("/entrada", "/entradas", "entrada"):
                return (ENTRADAS + "\n" + await self.texto_sombra() + "\n" + await self.texto_sesgo() + "\n"
                        + self.texto_diario())
            if orden == "/estado":
                return self.texto_salud(await self.salud(), "ESTADO")
            if orden == "/prueba":
                return await self.prueba()
            if orden == "/gasto":
                return await self.gasto()
            if orden == "/informe":
                return await self.informe()
            if orden in ("/start", "/ayuda", "/help"):
                return AYUDA
            return await self.pregunta(texto)
        except (LookupError, ValueError, KeyError, httpx.HTTPError) as e:
            return f"no evaluable: {texto_error(e)[:300]}"

    # ---------- historial (BOT-4a) ----------
    async def tic_historial(self):
        """Con Bybit activo y el estado cargado, si el fichero falta o tiene mas de 7 dias: UNA tarea por lanza(), sin
        solaparse consigo misma y, salga como salga, no antes de un dia la siguiente."""
        if self.bybit is None or not self.estado["bybit"]["activo"] or not self.cargado:
            return
        if self.historial_tarea is not None and not self.historial_tarea.done():
            return
        if time.time() < self.historial_proximo or historial.vigente(self.historial_ruta):
            return
        self.historial_proximo = time.time() + 86400
        self.historial_tarea = self.lanza(self.baja_historial(), "historial")

    async def baja_historial(self):
        datos = await historial.descarga(self.bybit)
        destino = await asyncio.to_thread(historial.guarda, self.historial_ruta, datos)
        await self.manda(historial.resumen(datos, destino != self.historial_ruta))

    # ---------- bucles ----------
    def restaura_estructura(self, guardado):
        """La anti-repeticion de los avisos del bridge, de bot_estado; lo que no se entiende no pisa lo que hay."""
        x = est.restaura(guardado)
        if x is not None:
            self.estructura = self.estado["estructura"] = x

    async def tic_estructura(self):
        """ESTRUCTURA R1: lo que el bridge hace en alert_only (su scheduler.py:159-182), cada ANALYSIS_INTERVAL_SECONDS.
        En sombra se calcula, se apunta (journal, bot_evento y /estado) y NO se manda; la anti-repeticion avanza como si
        se hubiera entregado, para que el registro diga lo mismo que el dueno habria recibido."""
        u = self.estructura_u
        if u.modo == "apagado":
            return
        pedido = time.time()
        generado, filas = est.paquete(await self.api(est.ruta(u)), u)
        await self._avisa_estructura(generado, filas, pedido)

    async def tic_liquidaciones(self):
        """La rafaga entre dos lecturas del contexto. Un fallo deja libre el siguiente tic."""
        u = self.estructura_u
        if u.modo == "apagado":
            return
        await self.tic_reintentos()
        ruta, pedido = est.ruta_liquidaciones(u), time.time()
        try:
            async with asyncio.timeout(min(10, u.intervalo_liq * 0.8)):
                carga = await self.api(ruta)
        except LookupError:  # api ya anoto el fallo de red o HTTP
            return
        except (TimeoutError, ValueError) as e:
            return self.anota_api(f"{est.RUTA_LIQ}: {type(e).__name__}", est.RUTA_LIQ)
        if not isinstance(carga, dict) or not isinstance(carga.get("symbols"), list):
            return self.anota_api(f"{est.RUTA_LIQ}: respuesta sin symbols", est.RUTA_LIQ)
        self.ligera_bien()
        await self._avisa_estructura(*est.paquete(carga, u, solo_liq=True), pedido)

    @asynccontextmanager
    async def _reserva_rafagas(self, rafagas, edad):
        """Una entrega puede incluir varios simbolos. Reservar el lote hasta registrar el resultado
        evita que otra instancia repita la rafaga antes de que el latido guarde la marca."""
        u = self.estructura_u
        if not isinstance(self.db, (asyncpg.Pool, asyncpg.Connection)) or not rafagas:
            yield self.db
            return
        # de sobra: que marca calla y cual no, lo decide est.pendientes con su instante
        atras = edad + 2 * max(u.enfriamiento, *(est.segundos(r["ventana"]) for r in rafagas))
        conexion = self.db.acquire() if isinstance(self.db, asyncpg.Pool) else nullcontext(self.db)
        async with conexion as db, db.transaction():
            await db.execute("SELECT pg_advisory_xact_lock(hashtextextended('bot:liqburst', 0))")
            marcas = await db.fetch(
                "SELECT detalle->'liqburst' FROM bot_evento WHERE tipo='estructura' AND detalle ? 'liqburst'"
                " AND ts >= now() - $1::float8 * interval '1 second'", atras)
            t = self.estructura["t"]
            for fila in marcas:
                for k, instante in json.loads(fila[0]).items():
                    t[k] = max(t.get(k, instante), instante)
            yield db

    async def _avisa_estructura(self, generado, filas, pedido=None):
        # Las lecturas van en paralelo. La decision, el envio y su marca son indivisibles entre los dos tics.
        async with self.en_estructura:
            ahora = time.time()
            edad = max(0.0, ahora - (ahora if pedido is None else pedido))  # la lectura mas lo que espero al otro tic
            cuando = (ahora, edad, [r["clave"] for p in self.aplazados for r in p["rafagas"] if ahora <= p["caduca"]])
            async with self._reserva_rafagas(est.pendientes(filas, self.estructura_u, self.estructura["t"], *cuando), edad) as conn:
                await self._entrega_estructura(generado, filas, cuando, conn)

    async def _entrega_estructura(self, generado, filas, cuando, conn):
        s, u, ahora = self.estructura, self.estructura_u, cuando[0]
        nuevas = est.pendientes(filas, u, s["t"], *cuando)
        texto = est.construye(generado, filas, s, u, *cuando)
        if not texto:
            return est.registra(filas, s)
        espera = self._pide_esperar(ahora)
        enviada, nota = await self._manda_sin_repetir(texto) if u.modo == "enviar" and not espera else (False, None)
        # Solo se marca si se entrego (o no se sabe) o se simulo la entrega.
        marcas = est.marca(filas, s, u, *cuando) if enviada or u.modo == "sombra" else {}
        aviso = [ahora, enviada]
        s["avisos"] = [x for x in s["avisos"] if ahora - x[0] < 86400] + [aviso]
        if nuevas and u.modo == "enviar" and not enviada:
            p = est.aplazado(generado, nuevas, ahora, aviso)
            if not espera:
                est.aplaza(p, ahora)
            self.aplazados.append(p)
        await self._apunta_estructura(generado, texto, enviada, nota, marcas, conn)

    def _pide_esperar(self, ahora) -> bool:
        return self.tg is not None and ahora < self.tg.no_antes

    async def _manda_sin_repetir(self, texto) -> tuple[bool, str | None]:
        """AV-LIQ R5: (cuenta como enviada, nota). Si Telegram pudo recibirlo, no se repite."""
        self.sin_confirmar = False
        if await self.manda(texto):
            return True, None
        return (True, "sin confirmar") if self.sin_confirmar else (False, None)

    async def _apunta_estructura(self, generado, texto, enviada, nota, marcas, conn):
        u = self.estructura_u
        detalle = {"modo": u.modo, "generated_at": generado, "texto": texto}
        if marcas:
            detalle["liqburst"] = marcas
        if nota:
            detalle["entrega"] = nota
        log.info("ESTRUCTURA modo=%s enviada=%s %s", u.modo, nota or enviada, texto.replace("\n", " | "))
        await self.evento("estructura", None, None, enviada, detalle=detalle, conn=conn)

    async def tic_reintentos(self):
        """AV-LIQ R5: el mismo aviso de rafaga, con las pausas de est.PAUSAS y el retry_after de un 429, hasta que Telegram lo
        recibe o pasa la ventana de su suma. Al registro van el primer fallo y la entrega, no cada intento."""
        if not self.aplazados:
            return
        async with self.en_estructura:
            for p in list(self.aplazados):
                ahora = time.time()
                quien = "+".join(r["clave"].removeprefix("liqburst:") for r in p["rafagas"])
                if ahora > p["caduca"]:
                    self.aplazados.remove(p)
                    log.warning("ESTRUCTURA aviso de rafaga abandonado (%s, de hace %s, %d intentos)", quien,
                                duracion(ahora - p["creado"]), p["intentos"])
                elif ahora >= p["proximo"] and not self._pide_esperar(ahora):
                    est.aplaza(p, ahora)  # antes de tocar la base: si falla, tambien espera su pausa
                    async with self._reserva_rafagas(p["rafagas"], 0.0) as conn:
                        await self._reintenta_rafaga(p, quien, conn)

    async def _reintenta_rafaga(self, p, quien, conn):
        s = self.estructura
        vivas = est.vivas(p, s["t"])
        if not vivas:
            self.aplazados.remove(p)
            return log.info("ESTRUCTURA aviso de rafaga ya entregado por otra instancia (%s)", quien)
        texto = est.mensaje(p["generado"], [est.linea_rafaga(r) for r in vivas])
        enviada, nota = await self._manda_sin_repetir(texto)
        if not enviada:
            return
        self.aplazados.remove(p)
        p["aviso"][1] = True
        # El silencio cuenta desde el PRIMER intento, que es hasta donde llega la suma del aviso: contado desde la entrega, la
        # rafaga que cae mientras Telegram falla sale de la ventana sin avisarse.
        marcas = {r["clave"]: float(p["creado"]) for r in vivas}
        s["t"].update(marcas)
        await self._apunta_estructura(p["generado"], texto, enviada, nota, marcas, conn)

    def texto_estructura(self) -> str:
        u, ahora = self.estructura_u, time.time()
        if u.modo == "apagado":
            return "estructura (avisos del bridge): apagado (BOT_ESTRUCTURA)"
        av = [x for x in self.estructura["avisos"] if ahora - x[0] < 86400]
        return (f"estructura (avisos del bridge): {u.modo} · {len(av)} en 24 h, {sum(1 for x in av if x[1])} enviados"
                f" · cada {int(u.intervalo)} s, liquidaciones cada {u.intervalo_liq:g} s, {len(u.simbolos)} activos")

    async def tic_seguimiento(self):
        """SEGUIMIENTO R2 (Fable I18): con una posicion abierta (la ultima lectura buena de position/list), un mensaje por
        activo cada 10 min como mucho con lo que coincida (AVISOS R1, H4). En sombra se calcula, va al journal
        (SEGUIMIENTO ...) y se cuenta en bot_estado; NO se manda ni va a bot_evento. Lo de solo registro (absorcion, grandes de contado, rango de 4 h) va
        siempre solo al journal. Solo lectura: ninguna ruta de ordenes."""
        c = self.seguimiento_c
        if c.modo == "apagado" or await self.seguimiento_en_pausa():
            return
        ahora = time.time()
        for ev in await seg.tic(self.db, self.bybit_ultima or [], self.seguimiento, self.seguimiento_cache, ahora):
            enviada = False
            if ev["tipo"] == "mensaje":
                enviada = await self.manda(ev["texto"]) if c.modo == "enviar" else False
                seg.cuenta(self.seguimiento, ahora, ev["senales"], enviada)
            log.info("SEGUIMIENTO modo=%s tipo=%s senal=%s activo=%s enviada=%s %s", c.modo, ev["tipo"],
                     "+".join(ev.get("senales") or [ev.get("senal", "")]), ev["activo"], enviada, ev["texto"].replace("\n", " | "))

    def texto_seguimiento(self) -> str:
        if self.seguimiento_c.modo == "apagado":
            return "seguimiento (por posicion): apagado (BOT_SEGUIMIENTO)"
        ahora = time.time()
        av = [x for x in self.seguimiento["avisos"] if ahora - x[0] < 86400]
        n = seg.por_senal(av)
        return (f"seguimiento (por posicion): {self.seguimiento_c.modo} · {len(av)} mensajes en 24 h, {sum(1 for x in av if x[1])}"
                f" enviados · por senal: {', '.join(f'{k} {n[k]}' for k in seg.AVISAN if k in n) or 'ninguna'}")

    async def cada(self, nombre: str, periodo: float, fn):
        while True:
            try:
                await fn()
            except Exception as e:  # un bucle que cae no tumba el servicio: se dice con su causa y se sigue
                self.anota(causa(e), f"bucle {nombre}: {nombra(e, 200)}", f"bucle {nombre}")
            else:  # y la vuelta siguiente que va bien lo resuelve, tambien las causas genericas (KEYERROR...: R6)
                self.bien(f"bucle {nombre}")
            # los de minuto, al segundo 20 (la vela ya cerro y la ingesta la ha escrito)
            await asyncio.sleep((20 * (periodo == 60) - time.time()) % periodo or periodo)

    async def tic_minuto(self):
        # cada paso en su try: el 2026-10-24 un parte que no entraba en la base (SQL_ASCII) cortaba el minuto ANTES del
        # latido, y bot_estado se quedo vacio con el centinela vivo. El latido se escribe siempre.
        await self.recarga()  # (remate 9) captura lo suyo
        for nombre, paso in (("centinela", self.tic_centinela), ("parte", self.tic_parte), ("informe", self.tic_informe),
                            ("historial", self.tic_historial), ("sombra", self.tic_sombra)):
            try:
                await paso()
            except Exception as e:
                self.anota(causa(e), f"{nombre}: {nombra(e, 200)}", nombre)
            else:
                self.bien(nombre)
        try:
            await self.latido()
        except Exception as e:
            self.anota(causa(e), f"latido: {nombra(e, 200)}", "latido")

    async def tic_telegram(self):
        if not self.tg:
            return await asyncio.sleep(3600)
        try:
            textos = await self.tg.recibe()
        except (RuntimeError, httpx.HTTPError, ValueError) as e:
            # con espera creciente (5 s .. 5 min) y dicho en el estado: antes reintentaba cada segundo y seguia «ok» (bug 9)
            self.tg_espera = min(max(5.0, self.tg_espera * 2), 300.0)
            nombre = "TELEGRAM_" + str(e).split()[1].rstrip(":") if isinstance(e, RuntimeError) else "TELEGRAM"
            # texto_error: el estado va a bot_estado y al parte, y el texto de una excepcion de red puede llevar la URL del token
            self.estado["telegram"] = f"{texto_error(e)[:80] or type(e).__name__} (reintento en {int(self.tg_espera)} s)"
            self.anota(nombre, self.estado["telegram"], "getUpdates")
            return await asyncio.sleep(self.tg_espera)
        self.tg_espera, self.estado["telegram"] = 0.0, "ok"
        self.bien("getUpdates")
        for t in textos:  # cada mensaje aparte y fuera del bucle: uno que falla no se lleva el resto del lote (bug 12)
            if a_opus(t):  # en fila solo lo que va a Opus (remate 5: un /estado esperaba detras de una pregunta)
                self.turno = self.lanza(self.responde(t, self.turno), "mensaje")
            else:
                self.lanza(self.responde(t), "mensaje")

    async def responde(self, texto: str, antes: asyncio.Task | None = None):
        """Se contesta en paralelo; lo que va a Opus se ENVIA en el orden en que llego (remate 4: dos preguntas llegaban al
        reves): cada respuesta espera a la de la pregunta anterior. Lo que no va a Opus (/calc, /estado, /entrada...)
        contesta al momento (remate 5)."""
        try:
            respuesta = await self.atiende(texto)
        except Exception as e:  # atiende solo captura lo previsto: el resto tambien se contesta, con su causa
            self.anota(causa(e), f"mensaje: {nombra(e, 200)}", "atiende")
            respuesta = f"no pude contestar ({causa(e)}: {type(e).__name__}); el error queda en /estado"
        else:
            self.bien("atiende")
        if antes is not None and not antes.done():
            await asyncio.wait([antes])
        if respuesta:
            await self.entrega(respuesta, "respuesta")

    async def corre(self):
        os.makedirs(self.informes, exist_ok=True)
        try:  # (remate 8) sin estado se arranca igual: los avisos de seguridad desde el primer tic, y la carga se reintenta
            await self.carga()
        except Exception as e:
            self.cargado = False
            self.anota("ESTADO", f"no pude cargar el estado al arrancar ({nombra(e)}): avisos de seguridad"
                                 " si, identidad no hasta cargarlo; lo reintento cada minuto", "carga")
        try:
            enviada = await self.manda(f"bot arriba · {self.texto_salud(await self.salud(), 'ARRANQUE')}")
            await self.evento("arranque", None, None, enviada, detalle={"version": self.estado["version"], "esfuerzo": self.esfuerzo})
        except Exception as e:
            self.anota(causa(e), f"aviso de arranque: {nombra(e)}", "arranque")
        await asyncio.gather(self.cada("centinela", 60, self.tic_minuto), self.cada("bybit", 60, self.tic_bybit),
                             self.cada("telegram", 1, self.tic_telegram),
                             self.cada("estructura", self.estructura_u.intervalo, self.tic_estructura),
                             self.cada("reintentos", 1, self.tic_reintentos),
                             self.cada("entregas", 1, self.di_pendientes),
                             self.cada("liquidaciones", self.estructura_u.intervalo_liq, self.tic_liquidaciones),
                             self.cada("seguimiento", 60, self.tic_seguimiento))


async def principal():
    dsn = os.environ.get("BOT_PG_DSN") or "postgresql:///coinalyze?host=/var/run/postgresql&user=coinalyze-ai"
    # 4: tres bucles y las tareas de Opus y de cada mensaje (remate 3, bug 6) comparten la base; el pool las pone en fila
    db = await conexiones.abre(dsn, espera_s=conexiones.ESPERA_BOT_S, command_timeout=conexiones.CONSULTA_BOT_S,
                               min_size=1, max_size=4, server_settings={"application_name": "coinalyze-bot"})
    async with httpx.AsyncClient() as http:
        await Bot(dict(os.environ), db, http).corre()


def main():
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(Formato("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # su INFO lleva la URL, y la de Telegram lleva el token
    asyncio.run(principal())

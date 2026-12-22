"""Bybit v5, SOLO LECTURA. Este modulo solo hace GET y solo a las rutas de RUTAS; no hay ninguna de ordenes, retiros
ni transferencias (tests/test_bot.py lo comprueba buscando en app/bot/, y K117 en el release de 140). La clave NUNCA
se prueba intentando una orden: sus permisos se leen de /v5/user/query-api.

Firma v5 de un GET: HMAC-SHA256(secreto, timestamp + clave + recv_window + query) en hexadecimal, con la query
EXACTA que se envia. Medido por el OPERADOR en la doc publica (2026-10-24, remate 1 de BOT-2): query-api trae «readOnly»
entero (0 lectura y escritura, 1 solo lectura) e «ips» (lista); 10003 «API key is invalid», 10004 «Error sign», 10010
«Unmatched IP» (R10: la clave va SIN IP; un 10010 dice que vuelve a estar atada). ponytail: el resto (position/list,
closed-pnl y sus parametros) sigue de memoria; un campo que falta se juzga en contra (la clave se apaga), nunca a favor.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import time
import urllib.parse
from datetime import UTC, datetime

import httpx

BASE = "https://api.bybit.com"
RECV = "5000"
# ponytail: sin la ruta de la cartera (wallet-balance): ni C2 ni C3 la usan; se anade (es de lectura) cuando algo la pida
# /v5/execution/list (BOT-4a): las ejecuciones del historial (app/bot/historial.py); es un GET de lectura
# /v5/account/info (MARGEN R1): el modo de margen de la cuenta (modo_margen); es un GET de lectura
PRIVADAS = ("/v5/user/query-api", "/v5/position/list", "/v5/position/closed-pnl", "/v5/execution/list", "/v5/account/info")
PUBLICAS = ("/v5/market/risk-limit", "/v5/market/instruments-info", "/v5/market/tickers")
ERRORES = {
    10003: "Bybit dice que la clave no es valida",
    10004: "Bybit rechaza la firma",
    10005: "la clave no tiene permiso para esta lectura",
    10010: "Bybit rechaza la IP de salida de 140: la clave esta atada a una IP y tiene que ir SIN IP (solo lectura)",
    33004: "la clave ha caducado",
}


# los que NO juzgan la clave: un fallo pasajero (10002 reloj/recv_window, 10006 demasiadas peticiones, 10016 error del
# servidor; un HTTP sin JSON llega como retCode negativo): se reintenta pronto, no se apaga Bybit una hora
TRANSITORIOS = {10002, 10006, 10016}


def objeto(d) -> dict:
    """(BOT-SEGURIDAD B4) Una respuesta que no es un objeto JSON (null, una lista, un numero) es una LECTURA FALLIDA y
    pasajera, no una excepcion que tumbe el tic: se vuelve un retCode negativo, como un HTTP sin JSON."""
    if isinstance(d, dict):
        return d
    return {"retCode": -2, "retMsg": f"respuesta que no es un objeto JSON ({type(d).__name__})"}


def transitorio(d: dict) -> bool:
    c = objeto(d).get("retCode")
    return c in TRANSITORIOS or (isinstance(c, int) and c < 0)


def firma(secreto: str, ts: str, clave: str, query: str) -> str:
    return hmac.new(secreto.encode(), f"{ts}{clave}{RECV}{query}".encode(), hashlib.sha256).hexdigest()


def error(d: dict) -> str | None:
    d = objeto(d)
    if d.get("retCode") == 0:
        return None
    return ERRORES.get(d.get("retCode"), f"Bybit retCode={d.get('retCode')}: {str(d.get('retMsg'))[:80]}")


def caducidad(r: dict, ahora: datetime | None = None) -> dict | None:
    """deadlineDay/expiredAt de query-api -> {"expira", "dias"} o None si no hay dato. La doc los da «Only for those api key
    with no IP bound or the password has been changed», y su propio ejemplo trae deadlineDay -2 con expiredAt 1970-01-01:
    lo que no tiene sentido (sin fecha, fecha ilegible o ya pasada, deadlineDay negativo) es SIN DATO, nunca «caducada»
    (una clave caducada de verdad la rechaza Bybit con 33004)."""
    ahora = ahora or datetime.now(UTC)
    try:
        expira = datetime.fromisoformat(str(r["expiredAt"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return None
    if expira.tzinfo is None:
        expira = expira.replace(tzinfo=UTC)
    dl = r.get("deadlineDay")
    if expira <= ahora or (isinstance(dl, int | float) and dl < 0):
        return None
    return {"expira": expira.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "dias": (expira - ahora).total_seconds() / 86400}


def juzga_clave(d: dict, ahora: datetime | None = None) -> dict:
    """La respuesta de /v5/user/query-api -> lo que el bot publica en su estado. activo = SOLO LECTURA (BOT-2 R10): la
    clave va sin IP atada, porque la salida de 140 cambia (CGNAT: 2026-10-27, 10010 durante 5 dias). La IP ya no la
    condiciona: ips ["*"], [] o sin el campo valen igual. ip_ok = Bybit contesto, o sea que acepto la IP de salida (K117 lo
    lee). La guarda de seguridad es readOnly: una clave que puede operar se apaga, este o no atada."""
    d = objeto(d)
    e = error(d)
    if e:
        return {"activo": False, "solo_lectura": None, "ip_ok": False if d.get("retCode") == 10010 else None, "ips": None,
                "dias_clave": None, "expira": None, "error": e}
    r = d.get("result") if isinstance(d.get("result"), dict) else {}
    solo = r.get("readOnly") == 1
    ips = r.get("ips") if isinstance(r.get("ips"), list) else []
    c = caducidad(r, ahora)
    return {"activo": solo, "solo_lectura": solo, "ip_ok": True, "ips": ips,
            "dias_clave": int(c["dias"]) if c else None, "expira": c["expira"] if c else None,
            "error": None if solo else "la clave PUEDE OPERAR"}


def posiciones(d: dict) -> list[dict]:
    """Las posiciones abiertas (size > 0) de /v5/position/list, con lo que el bot usa. SIN id: la doc (citada por el
    operador, 2026-10-25) dice que createdTime es «the first time a position was created on this symbol» -igual para
    todas las posiciones del simbolo- y que lo unico unico es seq + symbol, que cambia con cada actualizacion. El bot
    pone el id de cada VIDA (servicio.Bot.tic_bybit, remate 4) con la apertura que VE: updatedTime la primera vez que la
    encuentra abierta, o la hora del cierre de la vida anterior si closed-pnl dice que se reabrio sin verla a 0."""
    out, r = [], objeto(d).get("result")
    # (B4) lectura fallida: quien llama sigue con la ultima buena. T41-R1 C6: tambien una list ausente o null (antes
    # valia como «sin posiciones» y con la edad fresca); solo la lista vacia presente es «sin posiciones».
    if not isinstance(r, dict) or not isinstance(r.get("list"), list):
        raise ValueError("position/list sin result.list")
    for p in r["list"]:
        try:  # T41-R1 C6: un size ausente o no numerico es una lectura fallida, no una posicion cerrada
            size = float(p["size"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("position/list con una posicion sin size numerico") from None
        if not math.isfinite(size):
            raise ValueError("position/list con una posicion sin size numerico")
        if size <= 0:
            continue
        num = lambda k, p=p: float(p[k]) if p.get(k) not in (None, "") else None  # noqa: E731
        out.append({
            "clave": f"{p['symbol']}:{p['side']}", "actualizada": int(p["updatedTime"]) if p.get("updatedTime") else None,
            "symbol": p["symbol"], "lado": 1 if p["side"] == "Buy" else -1, "cantidad": num("size"),
            "entrada": num("avgPrice"), "marca": num("markPrice"), "apalancamiento": num("leverage"),
            "liquidacion": num("liqPrice"), "stop": num("stopLoss") or None, "objetivo": num("takeProfit") or None,
            "margen": num("positionIM"), "pnl_abierto": num("unrealisedPnl"),
            "trade_mode": p.get("tradeMode") if isinstance(p.get("tradeMode"), int) else None,
        })
    return out


# MARGEN R1 (V-17): marginMode de /v5/account/info. ponytail: de memoria, NO contrastado con la doc publica en esta sesion
# (WebFetch sin permiso): en una cuenta UNIFICADA el modo es de la cuenta (ISOLATED_MARGIN aislado; REGULAR_MARGIN y
# PORTFOLIO_MARGIN cruzado) y el tradeMode de position/list esta obsoleto (siempre 0); solo en la clasica
# (unifiedMarginStatus 1) el tradeMode vale por posicion. Un tradeMode 1 solo puede ser aislado, venga de donde venga.
MODOS = {"ISOLATED_MARGIN": "aislado", "REGULAR_MARGIN": "cruzado", "PORTFOLIO_MARGIN": "cruzado"}


def modo_margen(cuenta: dict | None, p: dict) -> tuple[str | None, str | None]:
    """(modo, motivo): «aislado», «cruzado» o None (desconocido, y motivo dice por que). Lo que no se entiende es
    DESCONOCIDO, nunca cruzado: con desconocido el bot no juzga la liquidacion, con cruzado deja de compararla."""
    if p.get("trade_mode") == 1:
        return "aislado", None
    if cuenta is None:
        return None, "sin leer account/info"
    e = error(cuenta)
    if e:
        return None, e
    r = objeto(cuenta).get("result")
    r = r if isinstance(r, dict) else {}
    if r.get("unifiedMarginStatus") == 1:
        return None, "cuenta clasica: el modo va por posicion y su tradeMode 0 no se ha contrastado"
    m = MODOS.get(r.get("marginMode"))
    return (m, None) if m else (None, f"marginMode ilegible: {str(r.get('marginMode'))[:40]}")


def lado_cierre(entrada: float | None, salida: float | None, cantidad: float | None, pnl: float | None) -> int | None:
    """El lado de la posicion que cerro una fila de closed-pnl, por su ARITMETICA y no por su `side` (cuyo sentido no
    se pudo contrastar con la doc): un largo gana si la salida sube, un corto si baja. None si el movimiento no supera
    dos veces la comision (el signo del pnl lo puede poner la comision sola)."""
    if None in (entrada, salida, cantidad, pnl) or not cantidad:
        return None
    bruto_largo = (salida - entrada) * cantidad
    if abs(bruto_largo) <= 2 * entrada * cantidad * 0.0011:
        return None
    return 1 if (pnl > 0) == (bruto_largo > 0) else -1


class Bybit:
    def __init__(self, clave: str, secreto: str, http: httpx.AsyncClient):
        self.clave, self.secreto, self.http = clave, secreto, http

    async def get(self, ruta: str, **params) -> dict:
        if ruta not in PRIVADAS + PUBLICAS:
            raise ValueError(f"ruta fuera de la lista de lectura: {ruta}")
        cursor = params.pop("cursor", None)
        query = urllib.parse.urlencode(params)
        if cursor:  # nextPageCursor ya viene codificado (%3A...): se manda tal cual, no se codifica dos veces (%253A)
            query += f"&cursor={cursor}"
        cab = {}
        if ruta in PRIVADAS:
            ts = str(int(time.time() * 1000))
            cab = {"X-BAPI-API-KEY": self.clave, "X-BAPI-TIMESTAMP": ts, "X-BAPI-RECV-WINDOW": RECV,
                   "X-BAPI-SIGN": firma(self.secreto, ts, self.clave, query), "X-BAPI-SIGN-TYPE": "2"}
        r = await self.http.get(f"{BASE}{ruta}?{query}", headers=cab, timeout=15)
        try:
            return objeto(r.json())
        except ValueError:
            return {"retCode": -r.status_code, "retMsg": f"HTTP {r.status_code} sin JSON"}


PUBLICOS = ("symbol", "cantidad", "entrada", "marca", "liquidacion", "stop", "objetivo", "apalancamiento", "pnl_abierto")


def aperturas(pos: dict) -> dict:
    """clave -> la apertura (ms) de la VIDA que el bot asigna a cada posicion presente y no en suspenso: va en su id,
    «<symbol>:<side>:<ms>» (vidas.py, nueva). Un id que no se entiende, sin apertura."""
    out = {}
    for i, p in pos.items():
        c, _, ms = str(i).rpartition(":")
        if c == p.get("clave") and ms.isdigit():
            out[c] = int(ms)
    return out


def posiciones_publicas(lista: list | None, leida: str | None, clave: bool, abiertas: dict | None = None) -> dict:
    """Las posiciones ABIERTAS que el bot publica en bot_estado (legible por el rol de lectura, F1 X2): la ultima lista
    BUENA de position/list con la hora de su lectura, que envejece si las siguientes fallan. Solo estos campos: ni
    cartera, ni margen, ni ids, ni la clave; el historial y el PnL realizado siguen en las tablas privadas. «abierta»
    (F2 PR 10): la apertura de su vida (aperturas), null si aun no tiene (primera lectura o en suspenso)."""
    if not clave:
        return {"leida": None, "lista": [], "motivo": "sin clave de Bybit"}
    out = []
    for p in lista or []:
        a, ap = p.get("actualizada"), (abiertas or {}).get(p.get("clave"))
        out.append({k: p.get(k) for k in PUBLICOS} | {
            "lado": "largo" if p.get("lado") == 1 else "corto",
            "actualizada": datetime.fromtimestamp(a / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if a else None,
            "abierta": datetime.fromtimestamp(ap / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if ap else None})
    return {"leida": leida if lista is not None else None, "lista": out}

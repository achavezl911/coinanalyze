"""K113 · ayudante: abre /flujo en un Chromium de verdad, le hace GESTOS REALES (Input.dispatchMouseEvent y
dispatchKeyEvent por CDP) y juzga, tras cada uno, el RATON y el ASPECTO contra la especificacion que la campana 148
toma de entregas/20261018-2130-INVESTIGACION-plataformas.md. No importa nada de app/ ni de static/: la geometria, las
cifras (E-04), la regla del texto (F-09), los pasos de color (F-04), los desequilibrios (los de K109), los POC, el CVD de
sesion y la vela y el nivel bajo el cursor se recalculan aqui. Menos una cosa: las horas de cada sesion (SESIONES). De otros checks toma lo puro: el Chromium y el CDP de
K102-mesa.py; casa(), desequilibrios(), estado_sesion() y juzga_tpo() de K109-footprint.py; modelo() de
K112-indicadores.py (las velas que la pagina tiene tras aplicar la historia y cada latido).

LO PINTADO se lee por los contratos de la pagina (FLUJO_PINTADO, FLUJO_CRUZ, FLUJO_FICHA, FLUJO_REGLA, FLUJO_TPO) y no
se cree a pies juntillas: el registro de fillText de cada lienzo (con su fuente y su color), el DOM (la ficha, el menu,
el hash) y las respuestas que llegaron por la red.

LAS VISTAS, RELATIVAS A AHORA (`h` es la hora entera que acabo hace una hora; K113_HASTA la fija):
  (vacio)                             LA VISTA POR OMISION, en vivo, en 1920x1080 (todos los gestos) y en 1366x768
  #BTC/15m/perp/hasta=<h>             otro marco del pasado: lo pintado, la cruz, los modos de la celda y la regla
  #BTC/1h/perp/hasta=<h>              el marco de 1 h, en 1366x768: las cuatro muescas de Ctrl+rueda (remate 1)
  #ETH/5m/perp/unidad=usd/hasta=<h>   otro activo, en USD (sin decimales: E-04), en 1366x768
  #BTC/1m/perp/hasta=<h>/modo=tpo/sesiones=1   el TPO, con el mismo convenio del raton

LOS BRAZOS (cualquiera pone ROJO; uno sin canal es NO MEDIDO y un ROJO de otro manda sobre el):
  (P) la pagina  sin excepciones; NINGUN gesto vuelve a pedir la historia (lo servido no cambia por el raton)
  (F) lo pintado == lo servido tras cada gesto: cada nivel con sus cifras, en la fila de su precio, su color y su paso
                 (F-04), los desequilibrios (F-05: negrita y color, o borde sin cifra), el apilado, los POC con su
                 empate (F-07), el contorno que no tapa ninguna cifra (F-08), bid a la izquierda (F-02) y las filas de
                 resumen (F-10), con el CVD de sesion recalculado exacto desde su arranque servido
  (C) la cruz    y la ficha: la vela y el nivel bajo el cursor (E-05: precio redondeado al paso y hora en los ejes, la
                 vertical tambien por los paneles; F-16: la ficha dice esa celda, y #lectura lo mismo)
  (T) el texto   F-09: cada cifra sale si la fila mide >= 10 px y cabe con 4 px de holgura, y no sale si no (remate 4:
                 cada lado es su media vela, y el carril de las grandes solo le quita sitio a la venta de la fila que
                 una grande SERVIDA de esa vela puede tapar, con la regla con la que K112 la juzga); la fuente
                 es UNA por vista, la mayor (9 px a fuenteDe) con la que cabe toda cifra que cabe a 9, y es la que mide
                 fillText; tras un gesto que solo acerca el precio o solo ensancha las velas (y 1-4 muescas de Ctrl+rueda en
                 la vista por omision y en BTC 15m y 1h) ninguna celda a la vista antes y despues pierde su cifra (remate 1)
  (V) el vivo    adenda del remate 1: la linea y la etiqueta del precio en vivo estan en la ULTIMA operacion de la cinta
                 que la pagina recibio (por la red), del venue de referencia que declara, con 2 decimales (remate 2), en la
                 y de su precio tras cada gesto; «sin vivo» con la cinta parada; ninguna en una vista del pasado
  (R) el raton   cada gesto mueve lo que manda y nada mas (I-01, I-02, I-03, I-04, I-05, I-06, I-07, I-08)
  (E) el aspecto E-01 (fondo y contraste), E-02 (comprador y vendedor con dE2000 >= 20 en vision normal y en las tres
                 simulaciones de Machado 2009; el mismo comprador en /libro y en la mesa), E-03, E-04
NO MEDIDO: sin la pagina, o la pagina anterior a OF-6a («FALTA DESPLEGAR») · sin Chromium · sin dato · sin canal · la pagina
no esta lista a los 60 s porque una peticion suya sigue sin respuesta (con todas contestadas, ROJO).
Uso: K113-raton.py juzga (el entorno lo pone K113-el-raton-y-el-aspecto.sh)
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import math
import netrc
import os
import pathlib
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

AQUI = pathlib.Path(__file__).resolve().parent
H = os.environ.get("K113_HARNESS", "/srv/coinanalyze/harness")
BASE = os.environ.get("K113_BASE", "")  # sin ella: PRODUCCION
DB = os.environ.get("K113_DB", "")
HASTA = os.environ.get("K113_HASTA", "")
ESPERA_VELA_S = float(os.environ.get("K113_ESPERA_VELA", "75"))
CUENTA_VIVO = os.environ.get("K113_CUENTA_VIVO", "")  # bancos R3: un fichero, una linea JSON por llamada de juzga_vivo
ASIENTA_S = 5 + 2  # bancos R2: un latido del vivo (VIVO_S, static/flujo/flujo-app.js:19) y 2 s: lo que el teclado espera
APLICA_S = 2  # NOC-1: lo que se le da a la pagina para pintar una respuesta que acaba de llegar por la red
SIN_RESPUESTA_S = 10  # NOC-1 (W1): lo que lleva pedida una peticion para decir que el servidor no la contesta; menos es un latido
RUTA_FP, RUTA_SES, RUTA_PERFIL = "/api" + "/orderflow/footprint", "/api" + "/orderflow/sesiones", "/api" + "/orderflow/perfil"
# LO DECIDIDO, escrito aqui y no leido de la pagina (la investigacion, P2 de la 148 y OF-2):
EJE_P, EJE_T, CABEZA, FILA_RES = 76, 20, 16, 18
FILA_TEXTO, FILA_DEFECTO, ESPACIADO = 10, 12, 81
PASOS, CORTE = 20, 0.98
DECIMALES = {"BTC": 3, "ETH": 2, "SOL": 1}
VIVO_DECIMALES = 2  # remate 2: el precio en vivo, 2 fijos (la cinta no trae mas, medido por el operador 2026-11-03)
FAMILIAS = {"perp": ["binance_usdm", "bybit_linear", "okx_swap", "bitget_usdt"],
            "spot": ["binance_spot", "bybit_spot", "okx_spot"], "coinbase": ["coinbase_spot"],
            "deribit": ["deribit_perp"]}
MARCOS = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}
# PAN-3: a que hora y con que reloj abre cada sesion sale de la tabla del servidor; donde empieza cada una se cuenta aqui
sys.path.insert(0, str(AQUI.parents[1]))
from app.orderflow_lectura import SESIONES as PLANTILLAS  # noqa: E402

PASO_ARRANQUE = 100000
TOL = 1.01
MOD = {"": 0, "shift": 8, "ctrl": 2}
TECLAS = {"ArrowLeft": 37, "ArrowRight": 39, "PageUp": 33, "PageDown": 34, "Home": 36, "End": 35, "Escape": 27}
MACHADO = {
    "protanopia": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    "deuteranopia": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
    "tritanopia": [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]],
}


def _modulo(nombre: str, fichero: str):
    spec = importlib.util.spec_from_file_location(nombre, AQUI / fichero)
    m = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stderr(io.StringIO()):
        spec.loader.exec_module(m)
    return m


class Canal(Exception):
    pass


def D(x) -> Decimal:
    return Decimal(str(x))


def ms(iso: str) -> int:
    return round(datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp() * 1000)


def isoz(t: int) -> str:
    return datetime.fromtimestamp(t / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------------------------- canales
def sql(q: str) -> list[list[str]]:
    if BASE:
        cmd, env = ["psql", DB, "-X", "-A", "-F|", "-t", "-q", "-v", "ON_ERROR_STOP=1", "-c", "SET TIME ZONE 'UTC'",
                    "-c", q], dict(os.environ)
    else:
        cmd, env = ["sh", f"{H}/bin/prodsql", q], {**os.environ, "TODO": "1"}
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=180)
    if r.returncode:
        raise Canal(f"{'psql' if BASE else 'prodsql'} rc={r.returncode}: {(r.stderr or r.stdout).strip()[:160]}")
    return [x.split("|") for x in r.stdout.splitlines() if x.strip()]


def raiz() -> str:
    if BASE:
        return BASE.rstrip("/")
    env = dict(re.findall(r"^(\w+)=(\S+)", pathlib.Path(f"{H}/env").read_text(), re.M))
    return env["API_PROD"].rstrip("/")


def cabecera() -> dict:
    if BASE:
        return {}
    env = dict(re.findall(r"^(\w+)=(\S+)", pathlib.Path(f"{H}/env").read_text(), re.M))
    n = netrc.netrc(env["NETRC"])
    cred = next((n.authenticators(h) for h in n.hosts if n.authenticators(h)), None)
    if not cred:
        raise Canal("el netrc no da credencial")
    return {"Authorization": "Basic " + base64.b64encode(f"{cred[0]}:{cred[2]}".encode()).decode()}


def trae(ruta: str, cab: dict) -> tuple[int, bytes]:
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # el certificado de 140 es propio
    try:
        with urllib.request.urlopen(urllib.request.Request(raiz() + ruta, headers=cab), timeout=30, context=ctx) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


# --------------------------------------------------------------------------------------------- lo puro, propio
def to_fixed(x: float, f: int) -> str:
    """Number.prototype.toFixed de JavaScript: el decimal EXACTO del double, la mitad hacia arriba."""
    q = Decimal(x).quantize(Decimal(1).scaleb(-f), rounding=ROUND_HALF_UP)
    s = format(q, "f")
    return s if not s.startswith("-") or q != 0 else s[1:]


def to_precision1(x: float) -> str:
    """Number.prototype.toPrecision(1) de JavaScript, para lo que redondea a cero (exponencial por debajo de 1e-6)."""
    a = abs(Decimal(x))
    e = a.adjusted()
    m = (a.scaleb(-e)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    if m == 10:
        m, e = Decimal(1), e + 1
    signo = "-" if x < 0 else ""
    if e < -6:
        return f"{signo}{m}e{e}"
    return signo + (format(m.scaleb(e), "f") if e >= 0 else "0." + "0" * (-e - 1) + str(m))


def cifra_e04(t, dec: int) -> str:
    """E-04, escrito aqui de nuevo: >= 1 000 «1.2K», >= 1 000 000 «1.2M» con un decimal; por debajo, `dec` decimales,
    uno menos por cada cifra entera de mas; lo que no es cero nunca se escribe «0»."""
    x = float(t)
    a = abs(x)
    if x == 0:
        return "0"

    def mil(d: float, suf: str) -> str:
        s = to_fixed(x / d, 1)
        return mil(1e6, "M") if abs(float(s)) >= 1000 and suf == "K" else s + suf
    if a >= 1e6:
        return mil(1e6, "M")
    if a >= 1e3:
        return mil(1e3, "K")
    s = to_fixed(x, max(0, dec - (0 if a < 10 else 1 if a < 100 else 2)))
    if abs(float(s)) >= 1000:
        return mil(1e3, "K")
    return s if float(s) != 0 else to_precision1(x)


def fuente_de(fila: float) -> int:
    return min(13, max(9, round(fila) - 2))


def referencia(valores: list[float]) -> float:
    xs = sorted(abs(v) for v in valores if v != 0)
    return xs[math.ceil(CORTE * len(xs)) - 1] if xs else 0.0


def paso_color(v: float, ref: float) -> int:
    a = abs(v)
    if not ref > 0 or not a > 0:
        return -1
    return min(PASOS - 1, math.floor(PASOS * min(1.0, a / ref)))


def sesion(nombre: str) -> tuple:
    """(inicio en minutos del dia, duracion en minutos, reloj) de una plantilla o de HH:MM-HH:MM."""
    i, f, zona = PLANTILLAS.get(nombre) or (*nombre.split("-"), UTC)
    a, b = int(i[:2]) * 60 + int(i[3:]), int(f[:2]) * 60 + int(f[3:])
    return a, ((b - a) % 1440) or 1440, zona


def sesion_de(ts_ms: int, ses: tuple) -> int | None:
    hoy = datetime.fromtimestamp(ts_ms // 1000, tz=ses[2]).replace(hour=ses[0] // 60, minute=ses[0] % 60, second=0)
    ini = max(t for k in (0, 1) if (t := int((hoy - timedelta(days=k)).timestamp()) * 1000) <= ts_ms)
    return ini if ts_ms < ini + ses[1] * 60000 else None


def hex_rgb(h: str) -> list[float]:
    h = h.strip().lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c: float) -> float:
    c = min(1.0, max(0.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def luminancia(rgb: list[float]) -> float:
    r, g, b = (_lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a: list[float], b: list[float]) -> float:
    la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _lab(rgb: list[float]) -> tuple:
    r, g, b = (_lin(c) for c in rgb)
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116  # noqa: E731
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def de2000(c1: tuple, c2: tuple) -> float:
    (L1, a1, b1), (L2, a2, b2) = c1, c2
    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = 0.5 * (1 - math.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p, h2p = math.degrees(math.atan2(b1, a1p)) % 360, math.degrees(math.atan2(b2, a2p)) % 360
    dh = 0 if C1p * C2p == 0 else h2p - h1p - 360 if h2p - h1p > 180 else h2p - h1p + 360 if h2p - h1p < -180 else h2p - h1p
    dHp = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dh / 2))
    Lpm, Cpm = (L1 + L2) / 2, (C1p + C2p) / 2
    hpm = (h1p + h2p if C1p * C2p == 0 else (h1p + h2p) / 2 if abs(h1p - h2p) <= 180
           else (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2)
    T = (1 - 0.17 * math.cos(math.radians(hpm - 30)) + 0.24 * math.cos(math.radians(2 * hpm))
         + 0.32 * math.cos(math.radians(3 * hpm + 6)) - 0.20 * math.cos(math.radians(4 * hpm - 63)))
    Rc = 2 * math.sqrt(Cpm ** 7 / (Cpm ** 7 + 25 ** 7))
    Sl = 1 + 0.015 * (Lpm - 50) ** 2 / math.sqrt(20 + (Lpm - 50) ** 2)
    Sc, Sh = 1 + 0.045 * Cpm, 1 + 0.015 * Cpm * T
    Rt = -math.sin(math.radians(60 * math.exp(-(((hpm - 275) / 25) ** 2)))) * Rc
    dCp = C2p - C1p
    return math.sqrt(((L2 - L1) / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


def simula(rgb: list[float], m: list) -> list[float]:
    li = [_lin(c) for c in rgb]
    return [_gam(sum(m[i][j] * li[j] for j in range(3))) for i in range(3)]


# --------------------------------------------------------------------------------------------- la sonda
INTERCEPTA = r"""
(() => {
  const orig = CanvasRenderingContext2D.prototype.fillText;
  window.__K113 = [];
  CanvasRenderingContext2D.prototype.fillText = function (t, x, y) {
    const m = this.getTransform();
    if (window.__K113.length < 400000) {
      window.__K113.push([String(t), (m.a * x + m.e) / (window.devicePixelRatio || 1), (m.d * y + m.f) / (window.devicePixelRatio || 1),
                          this.canvas ? this.canvas.id : null, this.font, String(this.fillStyle), this.textAlign]);
    }
    return orig.apply(this, arguments);
  };
})();
"""
COSECHA = r"""
(() => {
  window.__K113 = [];
  const h = window.FLUJO_HITOS || {};
  if (h.repinta) h.repinta();
  const caja = (id) => { const e = document.getElementById(id); if (!e) return null; const r = e.getBoundingClientRect();
    return [r.left, r.top, r.width, r.height]; };
  const menu = document.getElementById('menu-eje');
  return {ahora: Date.now(), pin: window.FLUJO_PINTADO || null, cruz: window.FLUJO_CRUZ || null, ficha: window.FLUJO_FICHA || null,
          regla: window.FLUJO_REGLA || null, tpo: window.FLUJO_TPO || null, ind: window.FLUJO_INDICADORES || null,
          hitos: {listo: h.listo, vista: h.vista, aplicadas: h.aplicadas || [], arranques: h.arranques, of6a: h.of6a},
          textos: window.__K113, hash: location.hash, lienzo: caja('lienzo'), ind_caja: caja('lienzo-ind'),
          ficha_dom: (() => { const f = document.getElementById('ficha'); return f && !f.hidden ? f.innerText : null; })(),
          lectura: (document.getElementById('lectura') || {}).textContent || '',
          menu: menu ? !menu.hidden : null, presente: (document.getElementById('b-presente') || {}).className || ''};
})()
"""
LISTO = ("!!(window.FLUJO_HITOS && FLUJO_HITOS.listo && (location.hash.includes('modo=tpo') || "
         "(FLUJO_HITOS.indicadores !== false && FLUJO_HITOS.arranques !== false)))")


class Vista:
    """Una pagina abierta en su Chromium: los gestos, la red y la cosecha."""

    def __init__(self, K, s):
        self.K, self.s, self.red, self.vistos = K, s, {}, 0

    async def evalua(self, expr: str):
        return await self.s.evalua(expr)

    async def raton(self, tipo: str, x: float, y: float, **kw):
        await self.s.pide("Input.dispatchMouseEvent", type=tipo, x=float(x), y=float(y), **kw)

    async def mueve(self, x, y):
        await self.raton("mouseMoved", x, y)
        await self.s.drena(0.15)

    async def rueda(self, x, y, dy, mod=""):
        await self.raton("mouseWheel", x, y, deltaX=0, deltaY=float(dy), modifiers=MOD[mod])
        await self.s.drena(0.25)

    async def arrastra(self, x0, y0, x1, y1, mod="", pasos=10):
        m = MOD[mod]
        await self.raton("mouseMoved", x0, y0, modifiers=m)
        await self.raton("mousePressed", x0, y0, button="left", clickCount=1, modifiers=m)
        for k in range(1, pasos + 1):
            await self.raton("mouseMoved", x0 + (x1 - x0) * k / pasos, y0 + (y1 - y0) * k / pasos, button="left",
                             buttons=1, modifiers=m)
        await self.raton("mouseReleased", x1, y1, button="left", clickCount=1, modifiers=m)
        await self.s.drena(0.3)

    async def clic(self, x, y, boton="left", veces=1):
        for n in range(1, veces + 1):
            await self.raton("mousePressed", x, y, button=boton, clickCount=n)
            await self.raton("mouseReleased", x, y, button=boton, clickCount=n)
        await self.s.drena(0.3)

    async def clic_en(self, selector: str, boton="left"):
        r = await self.evalua(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null; "
                              "const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        if not r:
            raise Canal(f"no hay {selector} en la pagina")
        await self.clic(r[0], r[1], boton)

    async def tecla(self, nombre: str):
        for t in ("keyDown", "keyUp"):
            await self.s.pide("Input.dispatchKeyEvent", type=t, key=nombre, code=nombre,
                              windowsVirtualKeyCode=TECLAS.get(nombre, 0))
        await self.s.drena(0.3)

    async def cosecha(self) -> dict:
        await self.s.drena(0.2)
        c = await self.evalua(COSECHA)
        await self.recoge_red()
        c["red"] = list(self.red.values())
        return c

    async def recoge_red(self):
        for e in self.s.eventos[self.vistos:]:
            p, m = e.get("params", {}), e.get("method")
            if m == "Network.requestWillBeSent" and "/api" + "/orderflow/" in p["request"]["url"]:
                u = urllib.parse.urlparse(p["request"]["url"])
                self.red[p["requestId"]] = {"ruta": u.path, "q": {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()},
                                            "estado": None, "cuerpo": None, "t": p.get("timestamp"), "muro": p.get("wallTime")}
            elif m == "Network.loadingFinished" and p.get("requestId") in self.red:
                self.red[p["requestId"]].update(fin=True, fin_t=p.get("timestamp"))
            elif m == "Network.responseReceived" and p.get("requestId") in self.red:
                self.red[p["requestId"]]["estado"] = p["response"]["status"]
        self.vistos = len(self.s.eventos)
        for rid, x in self.red.items():
            if x["estado"] == 200 and x.get("fin") and x["cuerpo"] is None:
                try:
                    r = await self.s.pide("Network.getResponseBody", requestId=rid)
                    x["cuerpo"] = json.loads(base64.b64decode(r["body"]) if r.get("base64Encoded") else r["body"])
                except (self.K.SystemExit2, ValueError, KeyError):
                    x["cuerpo"] = {}

    async def cinta_parada(self, segundos: float) -> dict:
        """(V) Para la cinta sin tocar el banco: cada respuesta de /api/orderflow/cinta llega con las operaciones de la
        primera que se intercepto y su as_of nuevo. Devuelve la cosecha del final, con la intercepcion puesta."""
        await self.s.pide("Fetch.enable", patterns=[{"urlPattern": "*/api/orderflow/cinta*", "requestStage": "Response"}])
        quietas, visto, fin = None, len(self.s.eventos), time.monotonic() + segundos
        try:
            while time.monotonic() < fin:
                await self.s.drena(0.2)
                nuevos, visto = self.s.eventos[visto:], len(self.s.eventos)
                for ev in nuevos:
                    if ev.get("method") != "Fetch.requestPaused":
                        continue
                    rid = ev["params"]["requestId"]
                    r = await self.s.pide("Fetch.getResponseBody", requestId=rid)
                    cuerpo = json.loads(base64.b64decode(r["body"]) if r.get("base64Encoded") else r["body"])
                    quietas = cuerpo.get("operaciones", []) if quietas is None else quietas
                    cuerpo["operaciones"] = quietas
                    await self.s.pide("Fetch.fulfillRequest", requestId=rid, responseCode=200,
                                      responseHeaders=[{"name": "Content-Type", "value": "application/json"}],
                                      body=base64.b64encode(json.dumps(cuerpo).encode()).decode())
            return await self.cosecha()
        finally:
            await self.s.pide("Fetch.disable")

    def excepciones(self) -> list[str]:
        return [json.dumps(e["params"].get("exceptionDetails", {}))[:300] for e in self.s.eventos
                if e.get("method") == "Runtime.exceptionThrown"]


def sin_respuesta(eventos: list, ahora: float) -> list[str]:
    """NOC-1 (W1): las rutas que la pagina pidio hace SIN_RESPUESTA_S o mas y de las que no ha llegado nada, ni cabecera ni
    fallo. El latido del precio (la cinta con limit=1, una por segundo) no cuenta: estar lista no depende de el."""
    vivas = {}
    for e in eventos:
        p, m = e.get("params", {}), e.get("method")
        if m == "Network.requestWillBeSent":
            vivas[p["requestId"]] = (urllib.parse.urlparse(p["request"]["url"]), p.get("wallTime"))
        elif m in ("Network.responseReceived", "Network.loadingFinished", "Network.loadingFailed"):
            vivas.pop(p.get("requestId"), None)
    return sorted({u.path for u, t in vivas.values() if t is not None and ahora - t >= SIN_RESPUESTA_S
                   and not (u.path == "/api/orderflow/cinta" and urllib.parse.parse_qs(u.query).get("limit") == ["1"])})


async def abre(K, vista: str, ancho: int, alto: int, cab: dict, recorrido) -> dict:
    """Abre la vista, espera a que este pintada y le pasa el recorrido de gestos; devuelve lo cosechado."""
    with K.Chromium(ancho, alto) as c:
        req = urllib.request.Request(f"http://127.0.0.1:{c.puerto}/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(req, timeout=10) as r:
            destino = json.load(r)
        async with K.websockets.connect(destino["webSocketDebuggerUrl"], max_size=300 * 1024 * 1024) as ws:
            s = K.Sesion(ws)
            for metodo in ("Page.enable", "Runtime.enable", "Network.enable"):
                await s.pide(metodo)
            await s.pide("Network.setCacheDisabled", cacheDisabled=True)
            await s.pide("Emulation.setDeviceMetricsOverride", width=ancho, height=alto, deviceScaleFactor=1, mobile=False)
            if cab:
                await s.pide("Network.setExtraHTTPHeaders", headers=cab)
            await s.pide("Page.addScriptToEvaluateOnNewDocument", source=INTERCEPTA)
            await s.pide("Page.navigate", url=f"{raiz()}/flujo{vista}")
            v = Vista(K, s)
            listo = False
            for _ in range(300):
                await s.drena(0.2)
                with contextlib.suppress(K.SystemExit2):
                    listo = await s.evalua(LISTO)
                if listo:
                    break
            await s.drena(0.8)
            out = {"vista": vista, "pantalla": [ancho, alto], "listo": listo, "pasos": []}
            if listo:
                await recorrido(v, out)
            else:
                out["sin_respuesta"] = sin_respuesta(s.eventos, time.time())
            out["excepciones"] = v.excepciones()
            await s.cierra()
    return out


# --------------------------------------------------------------------------------------------- el juicio
class Juez:
    """Lo que se condena, por brazo; y lo que se dice."""

    def __init__(self):
        self.malos = {b: [] for b in "PFCTREV"}
        self.info: list[str] = []
        self.pasos = 0
        self.vivo: list[dict] = []  # bancos R3: una entrada por llamada de juzga_vivo

    def mal(self, brazo: str, pref: str, texto: str):
        self.malos[brazo].append(f"{pref} {texto}")


def pedidas_historia(red: list) -> list:
    fp = [x for x in red if x["ruta"] == RUTA_FP]
    if not fp:
        return []
    q0 = fp[0]["q"]
    return [x for x in fp if x["q"].get("desde") == q0.get("desde") and x["q"].get("hasta") == q0.get("hasta")]


def velas_aplicadas(c: dict, K112, marco: str) -> list:
    por = {(x["ruta"], (x.get("cuerpo") or {}).get("as_of")): x for x in c["red"] if x.get("cuerpo")}
    cuerpos = [por[(RUTA_FP, a["as_of"])]["cuerpo"] for a in c["hitos"]["aplicadas"]
               if a.get("ruta") == RUTA_FP and (RUTA_FP, a.get("as_of")) in por]
    velas = K112.modelo(cuerpos, marco) if cuerpos else []
    for x in velas:
        x["estado"], x["faltan"] = x["_est"]
        x["sin_oir"] = K112.sin_oir(x)
    return velas


def geo(pin: dict) -> dict:
    e = pin["escala"]
    ancho = pin["ancho"] - EJE_P
    bs = ancho / pin["ver"]
    return {"ancho": ancho, "bs": bs, "x": lambda i: ancho - (pin["fin"] - i + 0.5) * bs, "arriba": e["arriba"],
            "abajo": e["abajo"], "lo": e["lo"], "hi": e["hi"],
            "y": lambda p: e["arriba"] + (e["hi"] - float(p)) / (e["hi"] - e["lo"]) * (e["abajo"] - e["arriba"])}


async def anchos(v: Vista, piezas: set) -> dict:
    """El ancho de cada (texto, fuente) medido en la pagina con un lienzo propio (no con el de la pagina)."""
    if not piezas:
        return {}
    lista = sorted(piezas)
    r = await v.evalua("(() => { const c = document.createElement('canvas').getContext('2d'); return "
                       + json.dumps(lista) + ".map(([t, f]) => { c.font = f; return c.measureText(t).width; }); })()")
    return dict(zip(lista, r, strict=True))


def textos_de(c: dict, lienzo: str) -> list:
    return [t for t in c["textos"] if t[3] == lienzo]


def esperado_celda(nv: dict, modo: str, dec: int, des: tuple) -> tuple:
    """Lo que la celda tendria que escribir en su modo: ((texto, fuente, lado)...)."""
    dc, dv = des[0], des[1]
    if modo == "bidask":
        return ((cifra_e04(nv["venta"], dec), dv, "venta"), (cifra_e04(nv["compra"], dec), dc, "compra"))
    if modo == "perfil":
        return ()
    d = float(nv["delta"])
    t = ((("+" if d > 0 else "") + cifra_e04(nv["delta"], dec)) if modo == "delta"
         else cifra_e04(nv["operaciones"], 0) if modo == "trades" else cifra_e04(nv["total"], dec))
    return ((t, modo == "delta" and (dc or dv), "uno"),)


async def juzga_footprint(v: Vista, c: dict, e: dict, K109, K112, J: Juez, pref: str, arranques: dict) -> dict:
    """(F), (T) y (E) de lo que el footprint acaba de pintar, contra lo servido que la pagina aplico."""
    pin = c["pin"]
    if not pin or not pin.get("velas") or not pin.get("escala"):
        J.mal("F", pref, "el contrato no dice lo pintado (sin velas o sin escala)")
        return {}
    velas = velas_aplicadas(c, K112, e["marco"])
    if not velas:
        J.mal("F", pref, "la pagina no aplico ninguna respuesta del footprint")
        return {}
    por_ts = {ms(x["ts"]): (i, x) for i, x in enumerate(velas)}
    g = geo(pin)
    esc = pin["escala"]
    # remate 3: con el perfil compra-venta no hay paso de color (F-04 es del relleno), el desequilibrio sin cifra es su
    # barra fuerte y no un borde, y el carril de las grandes sale del hueco de la cifra
    relleno = pin.get("fondo") == "relleno"
    car = 0 if relleno else (pin.get("carril") or 0)
    paso = D(pin["paso"])
    # remate 4 (#231): donde cae cada grande (su vela, su precio, su radio) sale de LO SERVIDO, con la regla con la que
    # K112 la juzga (juzga_grandes: radio 2-6 por la raiz del USD sobre la mayor); no se lee el hueco de la pagina
    grandes: dict = {}
    dg = K112.aplicadas(c, K112.RUTA_GR) if car and "grandes" in (e.get("ind") or ()) else []
    if dg:
        ops = dg[-1]["cuerpo"].get("operaciones") or []
        usd_max = max([float(o["usd"]) for o in ops] or [0]) or 1.0
        t0g, mm = ms(velas[0]["ts"]), MARCOS[e["marco"]] * 60000
        for o in ops:
            grandes.setdefault((ms(o["ts"]) - t0g) // mm, []).append(
                (g["y"](o["precio"]), 2 + 4 * math.sqrt(min(1.0, max(0.0, float(o["usd"]) / usd_max)))))

    def car_venta(i: int, n, fz: int) -> int:
        """El carril que le toca a la venta de la fila n de la vela i: entero si una grande de esa vela cruza la franja
        de la fuente fz alrededor del centro de la fila (y0, y1 redondeados como Math.round), 0 si no."""
        ym = (math.floor(g["y"](n + paso) + 0.5) + math.floor(g["y"](n) + 0.5)) / 2
        return car if any(abs(yy - ym) < r + fz / 2 for yy, r in grandes.get(i, ())) else 0
    pf = float(paso)
    dec = 0 if pin.get("unidad") == "usd" else DECIMALES.get(pin.get("activo"), 2)
    fila = esc["fila"]
    tope = fuente_de(fila)
    if abs((esc["hi"] - esc["lo"]) - (esc["abajo"] - esc["arriba"]) / fila * pf) > 1e-6 * max(1, esc["hi"]) or \
            abs(esc["centro"] - (esc["hi"] + esc["lo"]) / 2) > 1e-6 * max(1, esc["hi"]):
        J.mal("F", pref, f"la escala del precio no es la de su centro y su fila ({esc})")
    if esc.get("modo") == "auto":
        ult = next((por_ts[ms(r["ts"])][1] for r in reversed(pin["velas"]) if ms(r["ts"]) in por_ts
                    and por_ts[ms(r["ts"])][1]["niveles"]), None)
        if ult is not None:
            a_, b_ = float(ult["niveles"][0]["nivel"]), float(ult["niveles"][-1]["nivel"]) + pf
            borde = (esc["hi"] - esc["lo"]) * 0.1
            if not (a_ >= esc["lo"] + borde - 1e-9 and b_ <= esc["hi"] - borde + 1e-9) and \
                    abs(esc["centro"] - (a_ + b_) / 2) > 1e-6 * max(1.0, esc["centro"]):
                J.mal("R", pref, f"escala AUTO y la ultima vela a la vista ({ult['ts'][11:16]}, {a_:g}-{b_:g}) ni cabe lejos "
                                 f"del borde de {esc['lo']:.6g}-{esc['hi']:.6g} ni esta centrada en ella")
    textos = textos_de(c, "lienzo")
    # las referencias del color (F-04), las mias
    campo = "total" if pin.get("color_modo") == "volumen" else "delta"
    vis_idx = [por_ts[ms(r["ts"])][0] for r in pin["velas"] if ms(r["ts"]) in por_ts]
    ref_modo = pin.get("referencia", "vela")
    ses = sesion(e.get("sesion", "dia"))
    if ref_modo == "visible":
        rv = referencia([float(nv[campo]) for i in vis_idx for nv in velas[i]["niveles"]])
    elif ref_modo == "sesion":
        grupos: dict = {}
        for x in velas:
            grupos.setdefault(sesion_de(ms(x["ts"]), ses), []).append(x)
        rses = {s: referencia([float(nv[campo]) for x in xs for nv in x["niveles"]]) for s, xs in grupos.items()}
    # lo que hay que medir (F-09)
    piezas, plan = set(), []
    numeros = pin.get("numeros", True) is not False
    for r in pin["velas"]:
        i, x = por_ts.get(ms(r["ts"]), (None, None))
        if x is None:
            J.mal("F", pref, f"vela {r['ts']} pintada y no servida")
            continue
        w = max(1, math.floor(g["bs"] * 0.86))
        if r["ancho"] != w or abs(r["x0"] - round(g["x"](i) - w / 2)) > TOL:
            J.mal("R", pref, f"vela {r['ts'][11:16]}: su columna {r['x0']}+{r['ancho']} no es la de su espaciado "
                             f"({round(g['x'](i) - w / 2)}+{w})")
        sn = {D(n["nivel"]): n for n in x["niveles"]}
        pn = {D(n["nivel"]): n for n in r["niveles"]}
        if set(sn) != set(pn):
            J.mal("F", pref, f"vela {r['ts'][11:16]}: niveles pintados {len(pn)} != servidos {len(sn)}")
            continue
        orden = sorted(sn)
        des = dict(zip(orden, K109.desequilibrios([(n, D(sn[n]["compra"]), D(sn[n]["venta"])) for n in orden], paso),
                       strict=True))
        ref = (referencia([float(nv[campo]) for nv in x["niveles"]]) if ref_modo == "vela" else rv if ref_modo == "visible"
               else rses.get(sesion_de(ms(x["ts"]), ses), 0.0))
        tot = {n: D(sn[n]["total"]) for n in orden}
        mx = max(tot.values()) if tot else None
        if sorted(D(p["nivel"]) for p in r.get("pocs") or []) != sorted(n for n in orden if tot[n] == mx):
            J.mal("F", pref, f"vela {r['ts'][11:16]}: los POC pintados {[p['nivel'] for p in r.get('pocs') or []]} no son "
                             f"los niveles de mas volumen {[str(n) for n in orden if tot[n] == mx]} (F-07: con empate, todos)")
        for n in orden:
            f, s_ = pn[n], sn[n]
            if any(D(f[k]) != D(s_[k]) for k in ("venta", "compra", "delta", "total")) or str(f.get("operaciones")) != str(s_["operaciones"]):
                J.mal("F", pref, f"vela {r['ts'][11:16]} nivel {n}: pinta {f['venta']}/{f['compra']} y se sirvio "
                                 f"{s_['venta']}/{s_['compra']}")
                continue
            if abs(f["y0"] - g["y"](n + paso)) > TOL or abs(f["y1"] - g["y"](n)) > TOL:
                J.mal("F", pref, f"vela {r['ts'][11:16]} nivel {n}: su fila {f['y0']}-{f['y1']} no es la de su precio "
                                 f"({g['y'](n + paso):.1f}-{g['y'](n):.1f})")
            d = des[n]
            if (f["dc"], f["dv"], f["ac"], f["av"]) != d:
                J.mal("F", pref, f"vela {r['ts'][11:16]} nivel {n}: desequilibrios {(f['dc'], f['dv'], f['ac'], f['av'])} y la "
                                 f"regla (F-05) da {d}")
            dentro = f["filtro"] != "escondida" and not (f["y1"] < esc["arriba"] - 1 or f["y0"] > esc["abajo"] + 1)
            k = paso_color(float(s_[campo]), ref) if dentro and relleno else -1
            if f.get("paso_color") != k:
                J.mal("F", pref, f"vela {r['ts'][11:16]} nivel {n}: paso de color {f.get('paso_color')} y su {campo} contra la "
                                 f"referencia ({ref_modo}, {ref:.6g}) da {k} (F-04)")
            exp = esperado_celda(s_, pin.get("celda", "bidask"), dec, d)
            cand = numeros and fila >= FILA_TEXTO and dentro and f["filtro"] != "atenuada" and bool(exp)
            for t, negrita, _lado in exp:
                for fz in range(9, tope + 1):
                    piezas.add((t, f"{'bold ' if negrita else ''}{fz}px ui-monospace, monospace"))
            plan.append((r, w, n, f, s_, exp, cand, d, i))
    medidas = await anchos(v, piezas)

    def huecos(exp: tuple, w: float, i: int, n, fz: int) -> list:
        """remate 4: cada lado es su celda; la venta pierde el carril de SU fila (con la franja de fz), la compra nunca;
        la cifra unica (delta, trades, total) pierde el carril entero en toda fila, como hoy (flujo-dibujo.js:244 y 574)."""
        if exp and exp[0][2] != "uno":
            return [w / 2 - car_venta(i, n, fz) if lado == "venta" else w / 2 for _t, _ng, lado in exp]
        return [w - car for _ in exp]

    def cabe(t: str, ng, fz: int, hueco: float) -> bool:
        return medidas[(t, f"{'bold ' if ng else ''}{fz}px ui-monospace, monospace")] + 4 <= hueco
    # remate 1: UNA fuente por vista, la mayor entre 9 y fuenteDe(fila) con la que cabe toda cifra que cabe a 9 px; las
    # celdas de cada lado con su hueco, el carril con la franja del tope (fuenteDeLaVista, flujo-dibujo.js:239-240)
    celdas = [(t, ng, h) for x in plan if x[6] for (t, ng, _), h in zip(x[5], huecos(x[5], x[1], x[8], x[2], tope), strict=True)]
    salen = [x for x in celdas if cabe(x[0], x[1], 9, x[2])]
    fuente = next((fz for fz in range(tope, 9, -1) if all(cabe(t, ng, fz, h) for t, ng, h in salen)), 9)
    if esc.get("fuente") != fuente:
        J.mal("T", pref, f"la fuente de las celdas es de {esc.get('fuente')} px con filas de {fila:.1f} y la mayor con la que "
                         f"cabe toda cifra que cabe a 9 px es {fuente}: con otra, acercar el precio esconde cifras (remate 1)")
    n_textos, mide = 0, [0, 0]
    for r, w, n, f, _s, exp, cand, d, i in plan:
        quien = f"vela {r['ts'][11:16]} nivel {n}"
        xc = r["x0"] + w / 2
        hs = huecos(exp, w, i, n, fuente)
        if exp and exp[0][2] != "uno":
            pintados = (f.get("texto_venta"), f.get("texto_compra"))
            quiero = tuple(t if cand and cabe(t, ng, fuente, h) else None for (t, ng, _), h in zip(exp, hs, strict=True))
            if cand and hs[0] < w / 2:  # la medida del carril (K113_MIDE_CARRIL): filas que lo pierden, y las que cambian
                mide[0] += 1
                mide[1] += cabe(exp[0][0], exp[0][1], fuente, w / 2) and not cabe(exp[0][0], exp[0][1], fuente, hs[0])
        else:
            pintados = (f.get("texto"),)
            quiero = (exp[0][0],) if cand and exp and cabe(exp[0][0], exp[0][1], fuente, hs[0]) else (None,)
        if pintados != quiero:
            J.mal("T", pref, f"{quien}: escribe {pintados} y con fila de {fila:.1f} px y celda de {w} px (huecos "
                             f"{'/'.join(f'{h:g}' for h in hs)} px) tiene que escribir {quiero} (F-09: la cifra sale si "
                             f"cabe y no sale si no; remate 4: la venta sin el carril solo donde una grande la tapa)")
            continue
        for (t, negrita, lado), p in zip(exp, pintados, strict=False):
            if p is None:
                continue
            n_textos += 1
            alinea = "left" if lado == "compra" else "right"
            reg = [x for x in textos if x[0] == p and abs(x[2] - (f["y0"] + f["y1"]) / 2) <= TOL and
                   r["x0"] - TOL <= x[1] <= r["x0"] + w + TOL and x[6] == alinea]
            if not reg:
                J.mal("F", pref, f"{quien}: el contrato dice «{p}» y el lienzo no lo escribio en su fila")
                continue
            x_ = reg[0]
            if f"{fuente}px" not in str(x_[4]):
                J.mal("T", pref, f"{quien}: «{p}» se escribe con «{x_[4]}» y la vista dice {fuente} px")
            ancho_t = medidas[(t, f"{'bold ' if negrita else ''}{fuente}px ui-monospace, monospace")]
            if lado == "venta" and not (x_[6] == "right" and x_[1] <= xc and x_[1] - ancho_t >= r["x0"]):
                J.mal("E", pref, f"{quien}: la venta (bid) no esta a la izquierda del eje de la vela (F-02)")
            if lado == "compra" and not (x_[6] == "left" and x_[1] >= xc and x_[1] + ancho_t <= r["x0"] + w):
                J.mal("E", pref, f"{quien}: la compra (ask) no esta a la derecha del eje de la vela (F-02)")
            izq = x_[1] - (ancho_t if x_[6] == "right" else 0)
            co = r.get("contorno") or {}
            if co and not (co["x0"] < izq and izq + ancho_t < co["x1"]):
                J.mal("E", pref, f"{quien}: el contorno de la vela ({co['x0']}-{co['x1']}) tapa la cifra «{p}» (F-08)")
            fuerte = (lado == "venta" and d[1]) or (lado == "compra" and d[0]) or (lado == "uno" and negrita)
            if fuerte != ("bold" in x_[4]):
                J.mal("F", pref, f"{quien}: «{p}» {'sin' if fuerte else 'en'} negrita y {'es' if fuerte else 'no es'} un "
                                 "desequilibrio de su lado (F-05)")
        if (d[0] or d[1]) and all(p is None for p in pintados) and f["filtro"] not in ("escondida",) and \
                not (f["y1"] < esc["arriba"] - 1 or f["y0"] > esc["abajo"] + 1) and \
                not f.get("borde" if relleno else "barra_fuerte"):
            J.mal("F", pref, f"{quien}: desequilibrio sin cifra y sin su "
                             f"{'borde de 1 px' if relleno else 'barra en el color fuerte'} (F-05)")
    if os.environ.get("K113_MIDE_CARRIL"):
        with open(os.environ["K113_MIDE_CARRIL"], "a", encoding="utf-8") as fh:
            fh.write(f"{pref}\tgrandes {sum(map(len, grandes.values()))}\tfilas con carril {mide[0]}\tcambian {mide[1]}\n")
    return {"velas": velas, "n_textos": n_textos, "g": g}


def cvd_partidas(velas: list, ses: tuple, arranques: dict, m: int) -> dict:
    """(PAG-1 F2) {i: (valor, estado)} de las velas de una sesion que no empieza o no acaba en borde de vela: el delta de la
    sesion hasta el final de la vela o de la sesion, desde un instante conocido (la apertura en borde, o un punto de
    /sesiones) y las velas enteras que hay hasta ahi, sumadas o restadas. Sin camino, (None, 'incompleta')."""
    grupos: dict = {}
    for i, x in enumerate(velas):
        t = ms(x["ts"])
        s = sesion_de(t, ses)
        if s is None:
            s = sesion_de(t + m - 1, ses) if (sesion_de(t + m - 1, ses) or 0) > t else next(
                (y for y in range(t + 60000, t + m, 60000) if sesion_de(y, ses) == y), None)
        if s is not None and ((s - t) % m or (s + ses[1] * 60000 - t) % m):
            grupos.setdefault(s, []).append(i)
    out: dict = {}
    for s, idx in grupos.items():
        fin, t0 = s + ses[1] * 60000, ms(velas[idx[0]]["ts"])
        sabe = {s: (Decimal(0), 0)} if s >= t0 and not (s - t0) % m else {}
        for corte, p in ((arranques.get(s) or {}).get("puntos") or {}).items():
            if p["delta"] is not None or p["estado"] == "hueco":
                sabe.setdefault(corte, (D(p["delta"] or "0"), p["faltan"] or 0))
        entera = {ms(velas[i]["ts"]): velas[i] for i in idx if s <= ms(velas[i]["ts"]) and ms(velas[i]["ts"]) + m <= fin}
        for i in idx:
            x, fin_vela = velas[i], min(ms(velas[i]["ts"]) + m, fin)
            if x["estado"] == "hueco" or x.get("sin_oir"):
                out[i] = (None, None)
                continue
            out[i] = (None, "incompleta")
            for corte, (q, f) in sorted(sabe.items(), key=lambda y, fv=fin_vela: (y[0] > fv, abs(y[0] - fv))):
                a, b, signo = (corte, fin_vela, 1) if corte <= fin_vela else (fin_vela, corte, -1)
                tramo = [entera.get(u) for u in range(a, b, m)]
                if any(y is None or (signo < 0 and y["estado"] == "abierta") for y in tramo):
                    continue
                f += signo * sum(y.get("faltan") or 0 for y in tramo)
                out[i] = (q + signo * sum((D(y["delta"]) for y in tramo), Decimal(0)), "incompleta" if f > 0 else "completa")
                break
    return out


def cvd_sesion(velas: list, ses: tuple, arranques: dict, m: int) -> list:
    """F-10, escrito aqui de nuevo (en Decimal): [(valor | None, estado | None)] por vela."""
    t0 = ms(velas[0]["ts"]) if velas else 0
    actual, acum, estado, out = "nada", None, None, []
    partidas = cvd_partidas(velas, ses, arranques, m)
    for i, x in enumerate(velas):
        if i in partidas:
            out.append(partidas[i])
            continue
        s = sesion_de(ms(x["ts"]), ses)
        if s != actual:
            actual, acum, estado = s, None, "completa"
            if s is not None and s >= t0:
                acum = Decimal(0)
            elif s is not None:
                a = arranques.get(s)
                if a and a.get("delta") is not None:
                    acum = D(a["delta"])
                    if a["estado"] != "completa":
                        estado = "incompleta"
                elif a and a.get("estado") == "hueco":
                    acum, estado = Decimal(0), "incompleta"
        if s is None or acum is None:
            out.append((None, None))
            continue
        if x["estado"] == "hueco" or x.get("sin_oir"):
            estado = "incompleta"
            out.append((None, None))
            continue
        if x["estado"] == "incompleta" or x.get("faltan"):
            estado = "incompleta"
        acum += D(x["delta"])
        out.append((acum, estado))
    return out


def arranques_de(c: dict, K109, e: dict) -> dict:
    """El arranque del CVD de sesion que la pagina pidio (/sesiones con PASO_ARRANQUE veces el paso base)."""
    out = {}
    ses = sesion(e.get("sesion", "dia"))
    for x in c["red"]:
        if x["ruta"] != RUTA_SES or not x.get("cuerpo"):
            continue
        cu = x["cuerpo"]
        if D(x["q"].get("paso", "0")) != D(cu.get("paso_base", "-1")) * PASO_ARRANQUE:
            continue
        hasta = ms(x["q"]["hasta"])
        for s in cu.get("sesiones") or []:
            ini = ms(s["inicio"])
            st = K109.estado_sesion(s)
            o = out.setdefault(ini, {"delta": None, "estado": "sin pedir", "puntos": {}})
            if s.get("corte"):
                o["puntos"][ms(s["corte"])] = {"delta": s.get("delta"), "estado": st[0], "faltan": st[2]}
            if ini == sesion_de(hasta - 60000, ses) and ms(s.get("corte") or x["q"]["hasta"]) == hasta < ini + ses[1] * 60000:
                o.update(delta=s.get("delta"), estado=st[0])
    return out


async def juzga_resumen(v: Vista, c: dict, e: dict, velas: list, arranques: dict, J: Juez, pref: str) -> int:
    pin = c["pin"]
    filas = pin.get("filas_resumen") or []
    if pin["escala"].get("resumen") != len(filas) * FILA_RES:
        J.mal("F", pref, f"las filas de resumen ocupan {pin['escala'].get('resumen')} px y son {len(filas)} de {FILA_RES}")
    if not filas:
        return 0
    cvd = cvd_sesion(velas, sesion(e.get("sesion", "dia")), arranques, MARCOS[e["marco"]] * 60000)
    por_ts = {ms(x["ts"]): i for i, x in enumerate(velas)}
    dec = 0 if pin.get("unidad") == "usd" else DECIMALES.get(pin.get("activo"), 2)
    plan, piezas = [], set()
    for r in pin["velas"]:
        i = por_ts.get(ms(r["ts"]))
        if i is None:
            continue
        x = velas[i]
        res = r.get("resumen") or {}
        val = res.get("valores") or {}
        hueco = x["estado"] == "hueco" or x.get("sin_oir")
        tot = float(x["total"])
        quiero = {"vol": None if hueco else x["total"], "delta": None if hueco else x["delta"],
                  "compra": None if hueco else x["compra"], "venta": None if hueco else x["venta"],
                  "deltap": None if hueco or not tot else (float(x["delta"]) / tot) * 100,
                  "cvd": cvd[i][0], "ops": None if hueco else str(x["operaciones"])}
        for f in filas:
            a, b = val.get(f), quiero[f]
            igual = (a is None and b is None) or (a is not None and b is not None and (
                abs(float(a) - b) <= 1e-9 * max(1.0, abs(b)) if f == "deltap" else D(a) == D(b)))
            if not igual:
                J.mal("F", pref, f"vela {r['ts'][11:16]}: la fila {f} vale {a} y lo servido da {b} (F-10)")
                continue
            if b is None:
                continue
            xv = float(b)
            t = (to_fixed(xv, 1) + "%" if f == "deltap" else cifra_e04(b, 0) if f == "ops" else
                 ("+" if f in ("delta", "cvd") and xv > 0 else "") + cifra_e04(b, dec))
            piezas.add((t, "9px ui-monospace, monospace"))
            plan.append((r, f, t))
        if "cvd" in filas and res.get("cvd_estado") != cvd[i][1]:
            J.mal("F", pref, f"vela {r['ts'][11:16]}: el CVD de sesion se dice {res.get('cvd_estado')} y es {cvd[i][1]}")
    medidas = await anchos(v, piezas)
    clave = {"vol": "total", "ops": "operaciones"}
    escritas = 0
    for r, f, t in plan:
        p = (r.get("resumen") or {}).get(clave.get(f, f))
        cabe = medidas[(t, "9px ui-monospace, monospace")] + 4 <= r["ancho"]
        if p != (t if cabe else None):
            J.mal("T", pref, f"vela {r['ts'][11:16]}: la fila {f} escribe {p} y en {r['ancho']} px tiene que escribir "
                             f"{t if cabe else None}")
        elif p is not None:
            escritas += 1
    return escritas


def bajo(pin: dict, x: float, y: float) -> tuple:
    """La vela (indice) y el nivel (texto) bajo un punto del lienzo del footprint, con mi aritmetica."""
    g = geo(pin)
    i = math.floor(pin["fin"] - (g["ancho"] - x) / g["bs"] + 0.5 + 0.5)
    paso = D(pin["paso"])
    if not g["arriba"] <= y < g["abajo"]:
        return i, None
    precio = D(repr(g["lo"])) + (D(repr(g["abajo"])) - D(repr(y))) / (D(repr(g["abajo"])) - D(repr(g["arriba"]))) * \
        (D(repr(g["hi"])) - D(repr(g["lo"])))
    nivel = (precio / paso + Decimal("1e-9")).to_integral_value(rounding=ROUND_FLOOR) * paso
    return i, format(nivel.quantize(paso), "f")


def juzga_cruz(c: dict, velas: list, x: float, y: float, J: Juez, pref: str, sobre: str = "grafico") -> None:
    """(C): la cruz y la ficha dicen la vela y la celda que hay bajo (x, y) (coordenadas del lienzo)."""
    pin, cruz, ficha = c["pin"], c["cruz"] or {}, c["ficha"] or {}
    i, nivel = bajo(pin, x, y)
    if not 0 <= i < len(velas):
        J.mal("C", pref, f"bajo ({x:.0f}, {y:.0f}) no hay vela y la cruz dice {cruz.get('vela')}")
        return
    v = velas[i]
    g = geo(pin)
    if not cruz.get("visible") or ms(cruz.get("vela") or "1970-01-01T00:00:00Z") != ms(v["ts"]):
        J.mal("C", pref, f"la cruz en ({x:.0f}, {y:.0f}) dice la vela {cruz.get('vela')} y es la de {v['ts'][11:16]}")
        return
    if abs(cruz.get("x_lienzo", -1e9) - g["x"](i)) > TOL:
        J.mal("C", pref, f"la vertical de la cruz esta en x {cruz.get('x_lienzo')} y su vela en {g['x'](i):.1f}")
    hora = v["ts"][5:10] if pin["marco"] == "1d" else v["ts"][5:10] + " " + v["ts"][11:16] if pin["marco"] == "4h" \
        else v["ts"][11:16]
    cr = textos_de(c, "cruz")
    escrita = [round(t[1], 1) for t in cr if t[0] == cruz.get("texto_hora")]
    if cruz.get("texto_hora") != hora or not any(abs(x_ - cruz.get("x", -1e9)) <= TOL for x_ in escrita):
        J.mal("C", pref, f"la etiqueta de hora de la cruz dice «{cruz.get('texto_hora')}» escrita en x {escrita} y su vela es "
                         f"la de {hora}, en x {cruz.get('x')} (E-05: la cruz sobre la vela bajo el cursor)")
    if sobre == "grafico":
        if cruz.get("nivel") != nivel or cruz.get("texto_precio") != nivel or \
                not any(t[0] == nivel and abs(t[2] - cruz.get("y", -1e9)) <= TOL for t in cr):
            J.mal("C", pref, f"la etiqueta de precio de la cruz en y {y:.0f} dice «{cruz.get('texto_precio')}» y la fila es "
                             f"la de {nivel} (E-05: el precio de la fila redondeado al paso)")
        celda = next((n for n in v["niveles"] if D(n["nivel"]) == D(nivel)), None) if nivel else None
        if not ficha.get("visible") or ms(ficha.get("vela") or "1970-01-01T00:00:00Z") != ms(v["ts"]) or \
                (ficha.get("nivel") is None) != (celda is None) or (celda and D(ficha["nivel"]) != D(celda["nivel"])):
            J.mal("C", pref, f"la ficha dice la vela {ficha.get('vela')} nivel {ficha.get('nivel')} y bajo el cursor esta "
                             f"{v['ts'][11:16]} nivel {celda and celda['nivel']} (F-16)")
            return
        lineas = ficha.get("lineas") or []
        if celda and not any(f"venta {celda['venta']} × compra {celda['compra']}" in x_ for x_ in lineas):
            J.mal("C", pref, f"la ficha de {v['ts'][11:16]} nivel {nivel} no dice la venta y la compra servidas "
                             f"({celda['venta']} × {celda['compra']})")
        if celda and not any(f"Δ {celda['delta']} · volumen {celda['total']} · {celda['operaciones']} operaciones" in x_
                             for x_ in lineas):
            J.mal("C", pref, f"la ficha de {v['ts'][11:16]} nivel {nivel} no dice su delta, volumen y operaciones servidos")
        if (c.get("ficha_dom") or "").replace("\n", " · ") != " · ".join(lineas) or c.get("lectura") != " · ".join(lineas):
            J.mal("C", pref, "la ficha del DOM o #lectura no dicen lo que dice el contrato de la ficha")
    elif cruz.get("sobre") != "panel" or not cruz.get("texto_valor") or \
            not any(t[0] == cruz["texto_valor"] for t in cr):
        J.mal("C", pref, f"sobre el panel la cruz dice {cruz.get('sobre')} y su valor «{cruz.get('texto_valor')}» no esta "
                         "escrito (E-05: la cruz sigue por los paneles)")


def cifras_de(pin: dict) -> tuple[set, set]:
    """Las celdas con cifra y las celdas a la vista; cada una por su vela, su nivel y sus valores (si una vela viva cambia
    entre medias, sus celdas cambiadas no se comparan)."""
    esc = pin.get("escala") or {}
    con, vis = set(), set()
    for r in pin.get("velas") or []:
        for f in r.get("niveles") or []:
            k = (r["ts"], str(f["nivel"]), str(f.get("venta")), str(f.get("compra")), str(f.get("total")))
            if esc and f.get("filtro") != "escondida" and not (f["y1"] < esc["arriba"] - 1 or f["y0"] > esc["abajo"] + 1):
                vis.add(k)
            if f.get("texto_venta") or f.get("texto_compra") or f.get("texto"):
                con.add(k)
    return con, vis


def monotonia(J: Juez, pref: str, nombre: str, pa: dict, pb: dict) -> None:
    """(T) del remate 1: un gesto que solo acerca el precio o solo ensancha las velas no le quita la cifra a ninguna celda
    que esta a la vista antes y despues."""
    if pa.get("celda") != pb.get("celda"):
        return
    ca, _ = cifras_de(pa)
    cb, vb = cifras_de(pb)
    perdidas = sorted((ca & vb) - cb)
    if perdidas:
        J.mal("T", pref, f"«{nombre}» solo acerca y {len(perdidas)} celda(s) a la vista pierden su cifra (la primera: vela "
                         f"{perdidas[0][0][11:16]} nivel {perdidas[0][1]}; fuente {(pa.get('escala') or {}).get('fuente')} -> "
                         f"{(pb.get('escala') or {}).get('fuente')} px; F-09: acercar no esconde)")


def desde_que_llego(c: dict, x: dict) -> float:
    """NOC-1: los segundos que hacia, al mirar la pagina, que la respuesta `x` habia llegado entera; infinito si no se sabe."""
    if None in (c.get("ahora"), x.get("muro"), x.get("t"), x.get("fin_t")):
        return math.inf
    return c["ahora"] / 1000 - (x["muro"] + x["fin_t"] - x["t"])


def juzga_vivo(c: dict, e: dict, J: Juez, pref: str) -> None:
    """(V) y su cuenta (bancos R3): con que se juzgo «la linea se mueve con el eje» en esta llamada."""
    r = {"pref": pref, "llegadas": 0, "vivo": False, "fuera": "?", "lo": None, "hi": None, "y": None, "yq": None}
    try:
        _juzga_vivo(c, e, J, pref, r)
    finally:
        J.vivo.append(r)
        if CUENTA_VIVO:
            with open(CUENTA_VIVO, "a") as f:
                f.write(json.dumps(r) + "\n")


def _juzga_vivo(c: dict, e: dict, J: Juez, pref: str, r: dict) -> None:  # noqa: C901 - un juicio por propiedad de la adenda
    """(V) la linea del precio en vivo, contra las respuestas de la cinta que la pagina RECIBIO (la red, no su contrato)."""
    pin = c.get("pin") or {}
    vivo = pin.get("vivo")
    pedidas = sorted((x for x in c.get("red") or [] if x["ruta"] == "/api/orderflow/cinta" and x["q"].get("limit") == "1"),
                     key=lambda x: x["t"] or 0)
    if e.get("hasta"):
        if vivo or pedidas:
            J.mal("V", pref, f"una vista del pasado lleva precio en vivo (etiqueta {(vivo or {}).get('texto')}, "
                             f"{len(pedidas)} peticiones de la cinta)")
        return
    vs = pin.get("venues") or []
    ref = "binance_spot" if e.get("familia") == "spot" else "binance_usdm"
    ref = ref if ref in vs or not vs else vs[0]
    llegadas = [x for x in pedidas if (x.get("cuerpo") or {}).get("operaciones")]
    r.update(llegadas=len(llegadas), vivo=bool(vivo), fuera=(vivo or {}).get("fuera"), y=(vivo or {}).get("y"))
    if not llegadas:
        if vivo:
            J.mal("V", pref, f"la linea esta en {vivo.get('texto')} y no llego ninguna operacion de la cinta (lo ausente no es un precio)")
        return
    if not vivo:
        # NOC-1: la red se lee DESPUES que la pagina, y una respuesta recien llegada puede no estar pintada (la primera de la
        # vista, con la maquina cargada). Se juzga en la cosecha siguiente; si no se pinta nunca, sigue siendo un ROJO.
        if desde_que_llego(c, llegadas[0]) < APLICA_S:
            return
        J.mal("V", pref, f"llegaron {len(llegadas)} respuestas de la cinta con operaciones y no hay precio en vivo")
        return
    ult = llegadas[-1]
    o = ult["cuerpo"]["operaciones"][0]
    if vivo.get("venue") != ref or ult["q"].get("venues") != ref or o.get("venue") != ref:
        J.mal("V", pref, f"la linea esta en el precio de {o.get('venue')} (pedido venues={ult['q'].get('venues')}) y dice "
                         f"{vivo.get('venue')}: el venue de referencia de la vista es {ref}")
    validos = [to_fixed(float(x["cuerpo"]["operaciones"][0]["precio"]), VIVO_DECIMALES) for x in llegadas[-2:]]
    if vivo.get("texto") not in validos:
        J.mal("V", pref, f"la etiqueta dice {vivo.get('texto')} y la ultima operacion de {ref} que llego es {validos[-1]} "
                         f"({VIVO_DECIMALES} decimales)")
    esc = pin.get("escala") or {}
    p = float(vivo.get("precio") or 0)
    if esc and esc["hi"] > esc["lo"]:
        fuera = "arriba" if p > esc["hi"] else "abajo" if p < esc["lo"] else None
        yq = round(esc["arriba"] + (esc["hi"] - p) / (esc["hi"] - esc["lo"]) * (esc["abajo"] - esc["arriba"])) + 0.5
        r.update(lo=esc["lo"], hi=esc["hi"], yq=yq, fuera_juez=fuera)
        if vivo.get("fuera") != fuera or (fuera is None and abs((vivo.get("y") or -1e9) - yq) > TOL):
            J.mal("V", pref, f"la linea del precio en vivo esta en y={vivo.get('y')} ({vivo.get('fuera')}) y {vivo.get('texto')} "
                             f"en esta escala va en y={yq} ({fuera}): no se mueve con el eje")
    eje = [t[0] for t in textos_de(c, "lienzo") if t[1] >= pin.get("ancho", 0) - EJE_P]
    if not any(t.endswith(str(vivo.get("texto"))) for t in eje) or vivo.get("aviso") not in eje:
        J.mal("V", pref, f"la etiqueta {vivo.get('texto')} · {vivo.get('aviso')} no esta escrita en el eje de precio")
    ultima = next((x for x in reversed(pedidas) if x.get("cuerpo")), ult)
    edad = (ms(ultima["cuerpo"].get("as_of") or ult["cuerpo"]["as_of"]) - ms(o["ts"])) / 1000
    if edad > 11 and vivo.get("estado") != "sin vivo":
        J.mal("V", pref, f"la ultima operacion de {ref} tiene {edad:.0f} s y la etiqueta dice «{vivo.get('aviso')}»: no avisa "
                         "de que no hay vivo")
    # NOC-1: la edad que ve la pagina CRECE mientras la respuesta siguiente no llega (una peticion lenta de mas de 7 s), y si
    # la ultima acaba de llegar puede estar pintada todavia la anterior: «sin vivo» es entonces lo que tiene que decir.
    vistas = [ult, *(llegadas[-2:-1] if desde_que_llego(c, ult) < APLICA_S else [])]
    pintadas = [(ms(x["cuerpo"]["as_of"]) - ms(x["cuerpo"]["operaciones"][0]["ts"])) / 1000 + d
                for x in vistas if math.isfinite(d := desde_que_llego(c, x))]
    if max([edad, *pintadas]) < 7 and vivo.get("estado") != "vivo":
        J.mal("V", pref, f"la ultima operacion de {ref} tiene {edad:.1f} s y la etiqueta dice «{vivo.get('aviso')}»")


def vivo_ejercitado(J: Juez, pref: str) -> str | None:
    """bancos R3: None si «la linea se mueve con el eje» se juzgo en la vista con respuestas de la cinta llegadas, la linea
    DENTRO de la escala y dos escalas que la ponen a mas de 2 TOL px una de otra (una, al menos, no es la de su primer
    pintado, que el juez no ve); si no, la condicion que falto."""
    rs = [r for r in J.vivo if r["pref"].startswith(pref)]
    lleg = [r for r in rs if r["llegadas"] and r["vivo"]]
    if not lleg:
        return f"en ninguna de sus {len(rs)} llamadas habia una respuesta de la cinta con operaciones y la linea pintada"
    den = [r for r in lleg if r["fuera"] is None and r.get("fuera_juez", "?") is None and r["yq"] is not None]
    if not den:
        return f"con la cinta llegada ({len(lleg)} llamadas) la linea nunca estuvo dentro de la escala"
    ys = [r["yq"] for r in den]
    if len({(r["lo"], r["hi"]) for r in den}) < 2 or max(ys) - min(ys) <= 2 * TOL:
        return (f"con la linea dentro ({len(den)} llamadas) la escala no la movio: y de {min(ys)} a {max(ys)}, "
                f"{len({(r['lo'], r['hi']) for r in den})} escala(s)")
    return None


async def ejercita_vivo(v: Vista, J: Juez, pref: str, L, xm: float, ym: float, paso, medido) -> None:
    """bancos R3 (V): el recorrido solo no siempre pone la linea dentro de la escala con la cinta llegada (corrida 1 del
    paso 1: fuera=abajo en las 12 llamadas con cinta). El juez lo provoca, el mismo gesto en cada corrida (va en la
    huella): Fin; la cinta, como mucho ASIENTA_S; arrastrar el grafico en vertical hasta que el precio en vivo quede
    dentro; y otro arrastre de 60 px hacia el centro, que mueve la escala con la linea dentro. Si aun asi no, ROJO."""
    await v.tecla("End")
    limite = time.monotonic() + ASIENTA_S
    while True:
        c = await v.cosecha()
        vv = (c["pin"] or {}).get("vivo") or {}
        lleg = any((x.get("cuerpo") or {}).get("operaciones") for x in c.get("red") or []
                   if x["ruta"] == "/api/orderflow/cinta" and x["q"].get("limit") == "1")
        if (lleg and vv) or time.monotonic() >= limite:
            break
        await v.s.drena(0.5)
    await paso("Fin, con el precio en vivo", c)
    hecho = None
    for _ in range(30):  # cada arrastre, un tercio del alto como mucho (el raton no sale del grafico); medido en la rama:
        pin = (await v.cosecha())["pin"] or {}  # el precio en vivo del banco llego a ir 4300 px por debajo del grafico
        g, p = pin.get("escala") or {}, float(((pin.get("vivo") or {}).get("precio")) or 0)
        if not p or not g or g["hi"] <= g["lo"] or (g["lo"], g["hi"]) == hecho:
            break
        hecho = (g["lo"], g["hi"])
        alto = g["abajo"] - g["arriba"]
        yq = g["arriba"] + (g["hi"] - p) / (g["hi"] - g["lo"]) * alto
        if g["arriba"] + alto / 4 < yq < g["abajo"] - alto / 4:
            break
        dy = max(-alto / 3, min(alto / 3, (g["arriba"] + g["abajo"]) / 2 - yq))
        await v.arrastra(*L(xm, ym), *L(xm, ym + dy))
        await v.s.drena(0.3)
    pr = await paso("arrastre hasta el precio en vivo")
    yv = ((pr["c"]["pin"] or {}).get("vivo") or {}).get("y")

    async def arrastre():
        await v.arrastra(*L(xm, ym), *L(xm, ym + (60 if yv is None or yv < ym else -60)))
        await v.s.drena(0.3)
    await medido("arrastre de 60 px con el precio en vivo", arrastre)
    falta = vivo_ejercitado(J, pref)
    if falta:
        J.mal("V", pref, f"la linea del precio en vivo no se ejercito contra el eje (no se sabe si se mueve con el): {falta}")


def estado_ejes(c: dict) -> dict:
    p = c["pin"] or {}
    e = p.get("escala") or {}
    return {"ver": p.get("ver"), "fin": p.get("fin"), "lo": e.get("lo"), "hi": e.get("hi"), "fila": e.get("fila"),
            "centro": e.get("centro"), "modo": e.get("modo"), "sigue": p.get("sigue"), "n": p.get("n"),
            "paso": float(p.get("paso") or 1), "hash": c.get("hash")}


def igual(a, b, tol=1e-6) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol * max(1.0, abs(a), abs(b))


# --------------------------------------------------------------------------------------------- los recorridos
def punto_celda(pin: dict) -> tuple | None:
    """Un punto del lienzo sobre una celda con cifras de una vela del medio (o, sin cifras, sobre una celda)."""
    vel = pin.get("velas") or []
    e = pin["escala"]
    dentro = lambda f: e["arriba"] + 1 < f["y0"] and f["y1"] < e["abajo"] - 1  # noqa: E731 - la fila entera en el grafico
    for r in vel[len(vel) // 2:] + vel[:len(vel) // 2]:
        for f in r["niveles"]:
            if (f.get("texto_venta") or f.get("texto")) and dentro(f):
                return r["x0"] + r["ancho"] * 0.3, (f["y0"] + f["y1"]) / 2
    for r in vel[len(vel) // 2:]:
        for f in r["niveles"]:
            if dentro(f):
                return r["x0"] + r["ancho"] * 0.3, (f["y0"] + f["y1"]) / 2
    return None


async def recorrido_completo(v: Vista, out: dict, ctx: dict) -> None:
    """La vista por omision en la pantalla grande: todos los gestos, cada uno con su juicio."""
    await recorrido(v, out, ctx, completo=True)


async def recorrido_corto(v: Vista, out: dict, ctx: dict) -> None:
    await recorrido(v, out, ctx, completo=False)


async def recorrido(v: Vista, out: dict, ctx: dict, completo: bool) -> None:  # noqa: C901 - el recorrido es largo
    K109, K112, J, e = ctx["K109"], ctx["K112"], ctx["J"], ctx["e"]
    pref = ctx["pref"]
    c0 = await v.cosecha()
    if not (c0["hitos"] or {}).get("of6a"):
        J.mal("P", pref, "la pagina no es la de OF-6a (sin FLUJO_HITOS.of6a): no tiene los ejes ni la cruz que juzgar")
        return
    lz = c0["lienzo"]
    L = lambda x, y: (lz[0] + x, lz[1] + y)  # noqa: E731 - del lienzo a la pagina
    arr = arranques_de(c0, K109, e)

    async def paso(nombre: str, c: dict | None = None) -> dict:
        c = c or await v.cosecha()
        r = await juzga_footprint(v, c, e, K109, K112, J, f"{pref} tras «{nombre}»", arr)
        juzga_vivo(c, e, J, f"{pref} tras «{nombre}»")
        if r:
            r["escritas_resumen"] = await juzga_resumen(v, c, e, r["velas"], arranques_de(c, K109, e) or arr, J,
                                                        f"{pref} tras «{nombre}»")
        out["pasos"].append({"gesto": nombre, "ejes": estado_ejes(c), "textos": r.get("n_textos") if r else None,
                             "resumen": r.get("escritas_resumen") if r else None})
        J.pasos += 1
        return {"c": c, **r} if r else {"c": c}

    async def medido(nombre: str | None, accion) -> tuple:
        """El estado JUSTO antes del gesto, el gesto y el estado despues (con su juicio, si lleva nombre). En el vivo
        puede llegar una vela nueva entre medias y mover lo que se mide: entonces se vuelve a medir (tres veces como mucho)."""
        for _ in range(3):
            ca = await v.cosecha()
            a = estado_ejes(ca)
            await accion()
            pr = await paso(nombre) if nombre else {"c": await v.cosecha()}
            b = estado_ejes(pr["c"])
            if a["n"] == b["n"]:
                break
        # remate 1: si el gesto solo acerca (filas mas altas o velas mas anchas, nada mas pequeno), la monotonia
        if nombre and b["fila"] >= a["fila"] - 1e-9 and b["ver"] <= a["ver"] + 1e-9 and \
                (b["fila"] > a["fila"] + 1e-9 or b["ver"] < a["ver"] - 1e-9):
            monotonia(J, f"{pref} tras «{nombre}»", nombre, ca["pin"] or {}, pr["c"]["pin"] or {})
        return a, pr, b

    p0 = await paso("carga", c0)
    if "velas" not in p0:
        return
    pin0 = c0["pin"]
    e0 = estado_ejes(c0)
    # I-05 e I-03 por omision: sigue a la ultima vela, escala AUTO y dicha en la esquina del eje
    if not e0["sigue"] or e0["modo"] != "auto" or e0["fila"] != FILA_DEFECTO:
        J.mal("R", pref, f"por omision tiene que seguir la ultima vela con la escala AUTO y filas de {FILA_DEFECTO} px: {e0}")
    if not any(t[0] == "AUTO" and t[1] >= pin0["ancho"] - EJE_P for t in textos_de(c0, "lienzo")):
        J.mal("E", pref, "la esquina del eje de precio no dice AUTO (I-03)")
    if not e.get("ver") and pin0["ver"] != min(400, max(5, math.floor((pin0["ancho"] - EJE_P) / ESPACIADO))):
        J.mal("R", pref, f"sin `ver` en el hash tiene {pin0['ver']} velas y con {ESPACIADO} px por vela caben "
                         f"{math.floor((pin0['ancho'] - EJE_P) / ESPACIADO)}")
    # E-05 y F-16: la cruz y la ficha sobre una celda con cifras
    pc = punto_celda(pin0)
    if pc is None:
        ctx["nomed"].append(f"(C) {pref} no hay ninguna celda a la vista sobre la que poner el cursor")
    else:
        await v.mueve(*L(*pc))
        c = await v.cosecha()
        juzga_cruz(c, p0["velas"], pc[0], pc[1], J, pref)
        out["pasos"].append({"gesto": "cursor", "cruz": {k: c["cruz"].get(k) for k in ("vela", "nivel", "texto_hora")},
                             "ficha": (c["ficha"] or {}).get("lineas")})
        if completo and c0["ind_caja"] and c0["ind_caja"][3] > 20:
            ic = c0["ind_caja"]
            await v.raton("mouseMoved", lz[0] + pc[0], ic[1] + 30)
            await v.s.drena(0.15)
            c = await v.cosecha()
            juzga_cruz(c, p0["velas"], pc[0], ic[1] + 30 - lz[1], J, pref, sobre="panel")
    g0 = p0["g"]
    xm, ym = g0["ancho"] * 0.55, (g0["arriba"] + g0["abajo"]) / 2
    # I-01: la rueda acerca el tiempo anclada al cursor; el precio no se mueve
    a, pr, b = await medido("rueda", lambda: v.rueda(*L(xm, ym), -300))
    i_antes = a["fin"] - (g0["ancho"] - xm) / (g0["ancho"] / a["ver"]) + 0.5
    x_despues = (g0["ancho"] - (b["fin"] - i_antes + 0.5) * (g0["ancho"] / b["ver"])) if b["ver"] else None
    if igual(a["ver"], b["ver"]) or x_despues is None or abs(x_despues - xm) > TOL or not igual(a["fila"], b["fila"]):
        J.mal("R", pref, f"la rueda: ver {a['ver']} -> {b['ver']}, la fila {a['fila']} -> {b['fila']}, la vela bajo el "
                         f"cursor de x {xm:.1f} a {x_despues} (I-01: acerca el tiempo, anclada al cursor; la escala del precio "
                         "no cambia: en AUTO solo sigue a la ultima vela a la vista)")
    # Mayus+rueda desplaza el tiempo (hacia atras: hacia adelante la vista ya esta en la ultima vela)
    a, pr, b = await medido("mayus+rueda", lambda: v.rueda(*L(xm, ym), -300, "shift"))
    if igual(a["fin"], b["fin"]) or not igual(a["ver"], b["ver"]) or not igual(a["fila"], b["fila"]):
        J.mal("R", pref, f"Mayus+rueda: fin {a['fin']} -> {b['fin']}, ver {a['ver']} -> {b['ver']}, fila {a['fila']} -> "
                         f"{b['fila']} (I-01: desplaza el tiempo y nada mas)")
    # Ctrl+rueda acerca el precio, anclado al cursor; el tiempo no se mueve; pasa a MANUAL
    a, pr, b = await medido("ctrl+rueda", lambda: v.rueda(*L(xm, ym), -200, "ctrl"))
    alto = g0["abajo"] - g0["arriba"]
    precio = lambda s, yy: s["lo"] + (g0["abajo"] - yy) / alto * (s["hi"] - s["lo"])  # noqa: E731
    if igual(a["fila"], b["fila"]) or not igual(a["ver"], b["ver"]) or not igual(a["fin"], b["fin"]) or \
            abs(precio(a, ym) - precio(b, ym)) > (b["hi"] - b["lo"]) / alto * TOL or b["modo"] != "manual":
        J.mal("R", pref, f"Ctrl+rueda: fila {a['fila']} -> {b['fila']}, ver {a['ver']} -> {b['ver']}, fin {a['fin']} -> "
                         f"{b['fin']}, el precio bajo el cursor {precio(a, ym):.6g} -> {precio(b, ym):.6g}, modo {b['modo']} "
                         "(I-01: acerca el precio anclado al cursor; el tiempo quieto; MANUAL)")
    if not any(t[0] == "MANUAL" and t[1] >= pr["c"]["pin"]["ancho"] - EJE_P for t in textos_de(pr["c"], "lienzo")):
        J.mal("E", pref, "tras tocar la escala del precio, la esquina del eje no dice MANUAL (I-03)")
    # en MANUAL, la rueda y Mayus+rueda no mueven el precio NADA
    for nombre, dy, mod in (("rueda en manual", 250, ""), ("mayus+rueda en manual", -300, "shift")):
        a, pr, b = await medido(nombre, lambda dy=dy, mod=mod: v.rueda(*L(xm, ym), dy, mod))
        if not (igual(a["lo"], b["lo"]) and igual(a["hi"], b["hi"])) or b["modo"] != "manual" or \
                (igual(a["ver"], b["ver"]) and igual(a["fin"], b["fin"])):
            J.mal("R", pref, f"«{nombre}»: el precio {a['lo']:.6g}-{a['hi']:.6g} -> {b['lo']:.6g}-{b['hi']:.6g}, modo "
                             f"{b['modo']}, ver {a['ver']} -> {b['ver']}, fin {a['fin']} -> {b['fin']} (con la escala MANUAL, un "
                             "gesto del tiempo no mueve el precio)")
    # I-04: doble clic en el eje de precio, AUTO
    xe = g0["ancho"] + 30
    await v.clic(*L(xe, ym), veces=2)
    pr = await paso("doble clic en el eje")
    b = estado_ejes(pr["c"])
    if b["modo"] != "auto" or b["fila"] != FILA_DEFECTO:
        J.mal("R", pref, f"tras el doble clic en el eje de precio la escala es {b['modo']} con fila {b['fila']} (I-04: AUTO)")
    if not e.get("hasta") or (e["activo"] == "BTC" and e["marco"] in ("15m", "1h")):
        # remate 1: 1, 2, 3 y 4 muescas de Ctrl+rueda (deltaY -120) desde la escala por omision; cada una contra la anterior
        # (en medido) y contra la de partida: ninguna celda a la vista en las dos pierde su cifra
        p_ini = (await v.cosecha())["pin"] or {}
        for k in range(1, 5):
            _, pr, _ = await medido(f"ctrl+rueda, muesca {k}", lambda: v.rueda(*L(xm, ym), -120, "ctrl"))
            monotonia(J, f"{pref} tras «{k} muescas»", f"{k} muescas de ctrl+rueda", p_ini, pr["c"]["pin"] or {})
        await v.clic(*L(xe, ym), veces=2)
    if completo:
        # I-02: arrastrar el eje de precio 100 px hacia arriba reduce el rango y deja el centro
        a, pr, b = await medido("arrastre del eje de precio", lambda: v.arrastra(*L(xe, ym), *L(xe, ym - 100)))
        if not (b["hi"] - b["lo"] < a["hi"] - a["lo"]) or not igual(a["centro"], b["centro"]) or not igual(a["ver"], b["ver"]):
            J.mal("R", pref, f"arrastrar 100 px arriba el eje de precio: rango {a['hi'] - a['lo']:.6g} -> {b['hi'] - b['lo']:.6g}, "
                             f"centro {a['centro']} -> {b['centro']}, ver {a['ver']} -> {b['ver']} (I-02)")
        await v.clic(*L(xe, ym), veces=2)
        # I-02: arrastrar el eje de tiempo cambia el espaciado y deja el final y el precio
        yt = pin0["alto"] - EJE_T / 2
        a, pr, b = await medido("arrastre del eje de tiempo", lambda: v.arrastra(*L(xm, yt), *L(xm + 60, yt)))
        if igual(a["ver"], b["ver"]) or not igual(a["fin"], b["fin"]) or not igual(a["lo"], b["lo"]):
            J.mal("R", pref, f"arrastrar el eje de tiempo: ver {a['ver']} -> {b['ver']}, fin {a['fin']} -> {b['fin']}, lo "
                             f"{a['lo']} -> {b['lo']} (I-02: el espaciado, y nada mas)")
    # I-03: arrastrar el grafico mueve los dos ejes y el precio pasa a MANUAL; el estado va al hash
    await v.tecla("End")
    dx, dy = 160, 50

    async def arrastre():
        await v.arrastra(*L(xm, ym), *L(xm + dx, ym + dy))
        await v.s.drena(0.3)
    a, pr, b = await medido("arrastre del grafico", arrastre)
    bs = g0["ancho"] / a["ver"]
    if abs(b["fin"] - (a["fin"] - dx / bs)) > 0.02 or abs(b["centro"] - (a["centro"] + dy * b["paso"] / b["fila"])) > \
            b["paso"] * 0.02 or b["modo"] != "manual" or b["sigue"] or "/x=" not in (b["hash"] or "") or \
            "/y=" not in (b["hash"] or ""):
        J.mal("R", pref, f"arrastrar el grafico ({dx}, {dy}) px: fin {a['fin']:.3f} -> {b['fin']:.3f} (tenia que ir a "
                         f"{a['fin'] - dx / bs:.3f}), centro {a['centro']:.6g} -> {b['centro']:.6g}, modo {b['modo']}, sigue "
                         f"{b['sigue']}, hash {b['hash']} (I-03: los dos ejes, MANUAL, y la vista en el hash)")
    if completo:
        # I-06: el teclado
        # bancos R2: lo que la pagina promete y nada mas. `fin`, `sigue` y n salen de la MISMA cosecha, sondeando hasta
        # ASIENTA_S; n es la de despues (una vela nueva solo alarga el final y mueve el tope). Y si la vista seguia la
        # ultima vela, un latido puede ponerla en n - 1 (I-05) entre la cosecha de antes y la tecla: la tecla vale
        # tambien desde ahi (el PageUp de la entrega r1: 242.35 era n - 1 + 0.3 ver = 239 + 3.35; el latido la llevo a 239)
        for tecla, quiero in (("ArrowRight", lambda s: s["fin"] + 1), ("ArrowLeft", lambda s: s["fin"] - 1),
                              ("PageDown", lambda s: s["fin"] + s["ver"]), ("PageUp", lambda s: s["fin"] - s["ver"]),
                              ("Home", lambda s: s["ver"] - 1)):
            a = estado_ejes(await v.cosecha())
            await v.tecla(tecla)
            limite = time.monotonic() + ASIENTA_S
            while True:
                b = estado_ejes(await v.cosecha())
                n = b["n"] or len(p0["velas"])
                bases = [a["fin"]] + ([k - 1 for k in (a["n"], n) if k] if a["sigue"] else [])
                cumple = False
                for f0 in bases:
                    q = quiero({**a, "fin": f0})
                    esperado = min(n - 1 + b["ver"] * 0.3, max(b["ver"] * 0.3, q))
                    # si la tecla llega al final, la vista vuelve a seguir la ultima vela (I-05) y el latido siguiente
                    # la pone en el borde: n - 1 tambien vale, y SOLO entonces
                    al_borde = q >= n - 1 and b["sigue"] and abs(b["fin"] - (n - 1)) <= 0.01
                    cumple = cumple or abs(b["fin"] - esperado) <= 0.01 or al_borde
                if cumple or time.monotonic() >= limite:
                    break
                await v.s.drena(0.5)
            if not cumple:
                esperado = min(n - 1 + b["ver"] * 0.3, max(b["ver"] * 0.3, quiero(a)))
                J.mal("R", pref, f"la tecla {tecla}: fin {a['fin']:.2f} -> {b['fin']:.2f} y tenia que ir a {esperado:.2f} (I-06, "
                                 f"n {a['n']} -> {n}, sigue {a['sigue']} -> {b['sigue']}, esperado {ASIENTA_S:g} s)")
        # I-07: el menu del eje de precio y lo que cambia cada opcion
        await v.clic(*L(xe, ym), boton="right")
        c = await v.cosecha()
        if not c["menu"]:
            J.mal("R", pref, "el clic derecho en el eje de precio no abre su menu (I-07)")
        else:
            await v.clic_en("#menu-escala button[data-valor=manual]")
            if estado_ejes(await v.cosecha())["modo"] != "manual":
                J.mal("R", pref, "en el menu del eje, MANUAL no pone la escala en manual (I-07)")
            await v.clic_en("#menu-escala button[data-valor=auto]")
            if estado_ejes(await v.cosecha())["modo"] != "auto":
                J.mal("R", pref, "en el menu del eje, AUTO no vuelve la escala a auto (I-07)")
            await v.clic_en("#menu-eje input[data-fila=ops]")
            await v.s.drena(0.3)
            c = await v.cosecha()
            if "ops" in (c["pin"].get("filas_resumen") or []) or "filas=" not in c["hash"]:
                J.mal("R", pref, f"en el menu del eje, quitar la fila de operaciones deja {c['pin'].get('filas_resumen')} "
                                 f"(hash {c['hash']}) (I-07)")
            await v.clic_en("#menu-eje input[data-fila=ops]")
            await v.s.drena(0.3)
            await v.clic_en("#menu-eje input[name=rueda][value=desplaza]")
            await v.s.drena(0.3)
            a, _, b = await medido(None, lambda: v.rueda(*L(xm, ym), 200))
            if igual(a["fin"], b["fin"]) or not igual(a["ver"], b["ver"]):
                J.mal("R", pref, f"con «la rueda desplaza» la rueda no desplaza: fin {a['fin']} -> {b['fin']}, ver {a['ver']} -> "
                                 f"{b['ver']} (I-01: reasignable en ajustes)")
            await v.clic(*L(xe, ym), boton="right")
            await v.clic_en("#menu-eje input[name=rueda][value=zoom]")
            await v.tecla("Escape")
            if (await v.cosecha())["menu"]:
                J.mal("R", pref, "Esc no cierra el menu del eje (I-06)")
        # bancos R2: `sigue`, `fin` y las velas de la MISMA cosecha, sondeando hasta ASIENTA_S
        await v.tecla("End")
        limite = time.monotonic() + ASIENTA_S
        while True:
            c = await v.cosecha()
            b, n = estado_ejes(c), len(velas_aplicadas(c, K112, e["marco"]))
            if (b["sigue"] and abs(b["fin"] - (n - 1)) <= 0.01) or time.monotonic() >= limite:
                break
            await v.s.drena(0.5)
        if not b["sigue"] or abs(b["fin"] - (n - 1)) > 0.01:
            J.mal("R", pref, f"la tecla Fin no vuelve a seguir la ultima vela: sigue {b['sigue']}, fin {b['fin']} con {n} velas "
                             f"aplicadas y {b['n']} en el lienzo (I-05, esperado {ASIENTA_S:g} s)")
    # F-01: los modos de la celda, sin volver a pedir nada
    for modo in (("delta", "trades", "volumen", "bidask") if completo else ("delta", "bidask")):
        await v.clic_en(f"#sel-celda button[data-valor={modo}]")
        await v.s.drena(0.3)
        pr = await paso(f"celda {modo}")
        if pr["c"]["pin"].get("celda") != modo:
            J.mal("E", pref, f"el boton {modo} deja la celda en {pr['c']['pin'].get('celda')} (F-01)")
    if completo:
        await recorrido_color(v, out, ctx, paso, L, g0, xm, ym)
        # F-09: con filas de menos de 10 px no se escribe ninguna cifra
        await v.rueda(*L(xm, ym), 100, "ctrl")
        await v.rueda(*L(xm, ym), 100, "ctrl")
        pr = await paso("filas de menos de 10 px")
        fila = pr["c"]["pin"]["escala"]["fila"]
        celdas = sum(1 for r in pr["c"]["pin"]["velas"] for f in r["niveles"]
                     if f.get("texto_venta") or f.get("texto_compra") or f.get("texto"))
        if fila >= FILA_TEXTO or celdas:
            J.mal("T", pref, f"con filas de {fila:.1f} px el lienzo escribe {celdas} cifras en celdas (F-09: con menos de 10, ninguna)")
        await v.clic(*L(xe, ym), veces=2)
    await recorrido_regla(v, out, ctx, L, xm, ym, g0, pref)
    if completo and not e.get("hasta"):
        await recorrido_sigue(v, out, ctx, L, xm, ym, pref)
    if completo and not e.get("hasta"):
        await ejercita_vivo(v, J, pref, L, xm, ym, paso, medido)
        # (V) la cinta parada: la sonda le devuelve a la pagina la misma operacion con el as_of nuevo, 14 s
        c = await v.cinta_parada(14)
        juzga_vivo(c, e, J, f"{pref} con la cinta parada")
        vv = (c["pin"] or {}).get("vivo") or {}
        if vv.get("estado") != "sin vivo" or not str(vv.get("aviso", "")).startswith("sin vivo "):
            J.mal("V", pref, f"con la cinta parada 14 s la etiqueta dice «{vv.get('aviso')}»: no avisa de que no hay vivo")
    # (P): ningun gesto volvio a pedir la historia
    c = await v.cosecha()
    hist = pedidas_historia(c["red"])
    if len(hist) != 1:
        J.mal("P", pref, f"la historia del footprint se pidio {len(hist)} veces: un gesto volvio a pedir lo servido")


def crecio_la_ultima(a: dict, b: dict) -> bool:
    """La vela en curso no es la misma en las dos cosechas: su p98 y sus celdas se mueven con el mercado, no con lo que se ve."""
    ua, ub = ({f["nivel"]: (f["compra"], f["venta"]) for f in x["velas"][-1]["niveles"]} if x["velas"] else {} for x in (a, b))
    return ua != ub


async def recorrido_color(v: Vista, out: dict, ctx: dict, paso, L, g0: dict, xm: float, ym: float) -> None:
    """F-04: con la referencia «lo que se ve», cambiar lo que se ve cambia la intensidad de una misma celda; con «su
    sesion», no. Lo que se ve cambia primero ACERCANDO el tiempo anclado a la ultima vela (se van las viejas) y, si eso no
    basta, dos velas atras (se van las nuevas: una vela enorme al final fija el p98 y acercar no lo mueve). Las comunes son
    asi las recientes, que caben en la ventana del precio aunque el mercado corra: desplazarse media pantalla las dejaba
    fuera con una caida de 600 USD en 7 min. El paso de cada celda pintada se recalcula en cada cosecha
    (juzga_footprint); aqui, que el corchete se ejercite."""
    J, pref = ctx["J"], ctx["pref"]
    resultados, diag = {}, {}
    xu = g0["ancho"] - 10  # junto a la ultima vela
    await v.clic_en("#sel-fondo button[data-valor=delta]")  # remate 3: el paso de color es del relleno
    for ref in ("visible", "sesion"):
        # Fin, AUTO (doble clic en el eje: el precio centrado en la ultima vela) y el precio alejado (Ctrl+rueda: MANUAL)
        await v.tecla("End")
        await v.clic(*L(g0["ancho"] + 30, ym), veces=2)
        for _ in range(3):
            await v.rueda(*L(xm, ym), 600, "ctrl")
        await v.clic_en("#m-color > summary")
        await v.clic_en(f"#m-color input[name=ref][value={ref}]")
        await v.s.drena(0.3)
        await v.clic_en("#m-color > summary")
        a = (await paso(f"referencia {ref}"))["c"]["pin"]
        ver0 = a["ver"]
        resultados[ref], diag[ref] = (0, 0), "sin comparar: llegaba una vela en cada intento"
        for intento in range(6):
            if intento < 3 and a["ver"] > 5.5:
                await v.rueda(*L(xu, ym), -300)  # tres muescas: x1.4 menos velas, la ultima quieta
            else:
                await v.rueda(*L(xm, ym), -100 * 2 / max(1.0, a["ver"] / 10), "shift")  # dos velas atras
            # un solo nombre para los dos gestos: la huella del vivo dice QUE gestos, y cual hace falta es del mercado
            b = (await paso(f"referencia {ref}, cambia lo que se ve {intento + 1}"))["c"]["pin"]
            if b.get("n") != a.get("n"):  # llego una vela: cambia el p98 de su sesion; no se compara, se repite
                a = b
                continue
            ka ={(r["ts"], f["nivel"]): f["paso_color"] for r in a["velas"] for f in r["niveles"] if f["paso_color"] >= 0}
            kb = {(r["ts"], f["nivel"]): f["paso_color"] for r in b["velas"] for f in r["niveles"] if f["paso_color"] >= 0}
            comunes = set(ka) & set(kb)
            resultados[ref] = (len(comunes), sum(ka[k] != kb[k] for k in comunes))
            diag[ref] = (f"antes ver {a['ver']:.1f} fin {a['fin']:.1f} fila {a['escala']['fila']:.1f} modo "
                         f"{a['escala']['modo']} {len(ka)} celdas; despues ver {b['ver']:.1f} fin {b['fin']:.1f} {len(kb)} "
                         f"celdas, intento {intento + 1}")
            if ref == "sesion" and resultados[ref][1] and intento < 5 and crecio_la_ultima(a, b):
                a = b  # CTR1-N6: el p98 de su sesion pudo moverlo la vela en curso; se repite, y si el color sigue cambiando se condena
                continue
            if resultados[ref][1] or not comunes or ref == "sesion":
                break
            a = b
        for _ in range(4):  # lo que se ve, otra vez como estaba
            if b["ver"] >= ver0 - 0.5:
                break
            await v.rueda(*L(xu, ym), 300)
            b = (await paso(f"referencia {ref} y alejado"))["c"]["pin"]
    if resultados["sesion"][1]:
        J.mal("E", pref, f"con la referencia de la sesion, acercar el tiempo cambio el color de {resultados['sesion'][1]} "
                         f"celdas (F-04)")
    if not resultados["sesion"][0]:
        ctx["nomed"].append(f"(E) {pref} F-04 «su sesion» ({diag['sesion']}): no quedo ninguna celda comun, el corchete no "
                            f"se ejercito")
    if not resultados["visible"][1]:
        ctx["nomed"].append(f"(E) {pref} F-04 «lo que se ve» ({diag['visible']}): cambiar lo que se ve no cambio el color de "
                            f"ninguna de {resultados['visible'][0]} celdas comunes, el corchete no se ejercito")
    await v.clic_en("#m-color > summary")
    await v.clic_en("#m-color input[name=ref][value=vela]")
    await v.clic_en("#m-color > summary")
    await v.tecla("End")
    await v.clic(*L(g0["ancho"] + 30, ym), veces=2)
    out["pasos"].append({"gesto": "F-04", "resultados": resultados})
    J.info.append(f"{pref} F-04: cambiar lo que se ve con la referencia «lo que se ve» cambio el color de "
                  f"{resultados['visible'][1]} de {resultados['visible'][0]} celdas comunes; con «su sesion», de "
                  f"{resultados['sesion'][1]} de {resultados['sesion'][0]}")


async def recorrido_regla(v: Vista, out: dict, ctx: dict, L, xm: float, ym: float, g0: dict, pref: str) -> None:
    """I-08: Ctrl+arrastre de una vela a otra: velas, el cambio de precio, y el volumen == el de una consulta directa."""
    J, cab = ctx["J"], ctx["cab"]
    c = await v.cosecha()
    pin = c["pin"]
    bs = g0["ancho"] / pin["ver"]
    x0, x1 = xm - 2.2 * bs, xm + 0.8 * bs
    await v.arrastra(*L(x0, ym - 30), *L(x1, ym + 30), "ctrl")
    c = await v.cosecha()
    rg = c["regla"] or {}
    velas = velas_aplicadas(c, ctx["K112"], ctx["e"]["marco"])
    i0, n0 = bajo(c["pin"], x0, ym - 30)
    i1, n1 = bajo(c["pin"], x1, ym + 30)
    a, b = sorted((i0, i1))
    if not rg.get("visible") or rg.get("velas") != b - a + 1 or ms(rg.get("desde") or "1970-01-01T00:00:00Z") != ms(velas[a]["ts"]):
        J.mal("R", pref, f"la regla de x {x0:.0f} a {x1:.0f} dice {rg.get('velas')} velas desde {rg.get('desde')} y son "
                         f"{b - a + 1} desde {velas[a]['ts'][11:16]} (I-08)")
        return
    dp = None if n0 is None or n1 is None else D(n1) - D(n0)
    if (D(rg["delta_precio"]) if rg.get("delta_precio") is not None else None) != dp:
        J.mal("R", pref, f"la regla dice Δ precio {rg.get('delta_precio')} y de la fila {n0} a la {n1} van {dp} (I-08)")
    suma = sum((D(x["total"]) for x in velas[a:b + 1] if x["estado"] != "hueco"), Decimal(0))
    if D(rg["volumen"]) != suma:
        J.mal("R", pref, f"la regla suma {rg['volumen']} de volumen y lo servido en sus velas es {suma} (I-08)")
    e = ctx["e"]
    q = urllib.parse.urlencode({"symbol": e["activo"], "desde": rg["desde"], "hasta": rg["hasta"], "paso": c["pin"]["paso"],
                                "venues": ",".join(FAMILIAS[e["familia"]]), "unidad": e["unidad"]})
    try:
        st, cuerpo = trae(f"{RUTA_PERFIL}?{q}", cab)
        directo = sum((D(n["total"]) for n in json.loads(cuerpo or b"{}").get("niveles") or []), Decimal(0)) if st == 200 else None
    except (OSError, ValueError) as exc:
        directo, st = None, str(exc)[:80]
    if directo is None:
        ctx["nomed"].append(f"(R) {pref} I-08: la consulta directa del rango de la regla no contesto ({st})")
    elif directo != suma or D(rg["volumen"]) != directo:
        J.mal("R", pref, f"la regla de {rg['desde'][11:16]} a {rg['hasta'][11:16]} dice {rg['volumen']} y una consulta "
                         f"directa del mismo rango ({RUTA_PERFIL}) da {directo} (I-08)")
    out["pasos"].append({"gesto": "regla", "regla": {k: rg.get(k) for k in ("desde", "hasta", "velas", "delta_precio", "volumen")},
                         "directo": str(directo)})
    J.info.append(f"{pref} I-08: la regla de {rg['desde'][11:16]} a {rg['hasta'][11:16]} ({rg['velas']} velas, Δ precio "
                  f"{rg.get('delta_precio')}) suma {rg['volumen']} y la consulta directa del rango da {directo}")
    await v.tecla("Escape")


async def recorrido_sigue(v: Vista, out: dict, ctx: dict, L, xm: float, ym: float, pref: str) -> None:
    """I-05: con el seguimiento parado, llegan velas nuevas y la vista no se mueve; Fin lo reactiva."""
    J = ctx["J"]
    await v.tecla("End")
    await v.arrastra(*L(xm, ym), *L(xm + 120, ym))
    a = estado_ejes(await v.cosecha())
    if a["sigue"]:
        J.mal("R", pref, "desplazarse hacia atras no para el seguimiento de la ultima vela (I-05)")
        return
    fin = time.monotonic() + ESPERA_VELA_S
    b = a
    while time.monotonic() < fin:
        await v.s.drena(2.0)
        b = estado_ejes(await v.cosecha())
        if (b["n"] or 0) > (a["n"] or 0):
            break
    if (b["n"] or 0) <= (a["n"] or 0):
        ctx["nomed"].append(f"(R) {pref} I-05: en {ESPERA_VELA_S:.0f} s no llego ninguna vela nueva: no se pudo ver si la vista "
                            "se queda quieta")
    elif abs(b["fin"] - a["fin"]) > 1e-6 or b["sigue"]:
        J.mal("R", pref, f"con el seguimiento parado llego una vela nueva ({a['n']} -> {b['n']}) y la vista se movio (fin "
                         f"{a['fin']:.2f} -> {b['fin']:.2f}) (I-05)")
    await v.clic_en("#b-presente")
    c = estado_ejes(await v.cosecha())
    if not c["sigue"] or abs(c["fin"] - ((c["n"] or 0) - 1)) > 0.01:
        J.mal("R", pref, f"el boton del presente no vuelve a la ultima vela: sigue {c['sigue']}, fin {c['fin']}, n {c['n']} (I-05)")
    out["pasos"].append({"gesto": "seguir", "n": [a["n"], b["n"]], "fin": [a["fin"], b["fin"]]})
    J.info.append(f"{pref} I-05: con el seguimiento parado llegaron {(b['n'] or 0) - (a['n'] or 0)} vela(s) nueva(s) "
                  f"({a['n']} -> {b['n']}) y el final de la vista {a['fin']:.2f} -> {b['fin']:.2f}; el boton del presente la "
                  "vuelve a seguir")


async def recorrido_tpo(v: Vista, out: dict, ctx: dict) -> None:
    """El TPO, con el mismo convenio: la rueda ensancha las letras, Ctrl+rueda y el eje de precio cambian la fila,
    Mayus+rueda desplaza entre sesiones; y tras cada gesto, K109 dice si lo pintado sigue siendo lo servido."""
    K109, J, pref = ctx["K109"], ctx["J"], ctx["pref"]
    c = await v.cosecha()
    t0 = c["tpo"] or {}
    if not t0.get("sesiones"):
        J.mal("P", pref, "el TPO no pinto ninguna sesion")
        return
    caja = await v.evalua("(() => { const r = document.getElementById('lienzo-tpo').getBoundingClientRect(); "
                          "return [r.left, r.top, r.width, r.height]; })()")
    lz = caja
    xm, ym = lz[0] + lz[2] * 0.4, lz[1] + lz[3] * 0.5
    xe = lz[0] + lz[2] - 30

    def juzga_k109(c, nombre):
        vio = {"excepciones": v.excepciones(), "listo": True, "tpo": c["tpo"],
               "peticiones": [{"url": raiz() + x["ruta"] + "?" + urllib.parse.urlencode(x["q"]), "cuerpo": x.get("cuerpo")}
                              for x in c["red"]],
               "textos": [[t[0], t[1], t[2]] for t in c["textos"] if t[3] == "lienzo-tpo"]}
        rojos: list = []
        K109.juzga_tpo(K109.lee_vista(ctx["vista"]), vio, rojos, [])
        for r in rojos:
            J.mal("F", f"{pref} tras «{nombre}»", r)

    juzga_k109(c, "carga")
    for nombre, gesto, clave, cambia in (("rueda", (xm, ym, -300, ""), "letra", True),
                                         ("ctrl+rueda", (xm, ym, -300, "ctrl"), "fila", True),
                                         ("mayus+rueda", (xm, ym, 200, "shift"), "dx", True),
                                         ("rueda en el eje", (xe, ym, 300, ""), "fila", True)):
        a = (c["tpo"] or {}).get("escala") or {}
        await v.rueda(*gesto)
        c = await v.cosecha()
        b = (c["tpo"] or {}).get("escala") or {}
        otros = {k for k in ("letra", "fila", "dx") if k != clave and a.get(k) != b.get(k)}
        if (a.get(clave) == b.get(clave)) == cambia or otros:
            J.mal("R", pref, f"TPO «{nombre}»: {clave} {a.get(clave)} -> {b.get(clave)} y cambiaron {sorted(otros)} (el mismo "
                             "convenio que el footprint)")
        juzga_k109(c, nombre)
        out["pasos"].append({"gesto": f"tpo {nombre}", "escala": b})


# --------------------------------------------------------------------------------------------- E: el aspecto
async def juzga_aspecto(v: Vista, out: dict, ctx: dict) -> None:
    J, cab, pref = ctx["J"], ctx["cab"], ctx["pref"]
    t = await v.evalua("(() => { const s = getComputedStyle(document.documentElement); const g = (k) => s.getPropertyValue(k).trim(); "
                       "const c = document.createElement('canvas').getContext('2d'); c.font = '10px ui-monospace, monospace'; "
                       "const td = document.querySelector('#cinta-tabla td') || document.querySelector('#cinta-tabla th'); "
                       "return {bg: g('--bg'), tx: g('--tx'), comprador: g('--comprador'), vendedor: g('--vendedor'), "
                       "lienzo_compra: (typeof COLOR !== 'undefined') ? COLOR.compra : null, "
                       "lienzo_venta: (typeof COLOR !== 'undefined') ? COLOR.venta : null, "
                       "digitos: '0123456789'.split('').map((d) => c.measureText(d).width), "
                       "tabular: td ? getComputedStyle(td).fontVariantNumeric : null, "
                       "e04: (typeof cifraE04 === 'function') ? [cifraE04(999, 0), cifraE04(10000, 0), cifraE04(1234567, 0)] : null}; })()")
    bg, tx, co, ve = (hex_rgb(t[k]) for k in ("bg", "tx", "comprador", "vendedor"))
    if luminancia(bg) > 0.02 or contraste(tx, bg) < 7:
        J.mal("E", pref, f"E-01: el fondo {t['bg']} (luminancia {luminancia(bg):.4f}) y el texto {t['tx']} (contraste "
                         f"{contraste(tx, bg):.2f}:1): tienen que ser <= 0.02 y >= 7:1")
    des = {"normal": de2000(_lab(co), _lab(ve))}
    des.update({k: de2000(_lab(simula(co, m)), _lab(simula(ve, m))) for k, m in MACHADO.items()})
    if min(des.values()) < 20:
        J.mal("E", pref, f"E-02: el comprador {t['comprador']} y el vendedor {t['vendedor']} se separan dE2000 "
                         + ", ".join(f"{k} {x:.1f}" for k, x in des.items()) + " (tiene que ser >= 20 en las cuatro)")
    if [round(x * 255) for x in co] != t["lienzo_compra"] or [round(x * 255) for x in ve] != t["lienzo_venta"]:
        J.mal("E", pref, f"E-02: el lienzo pinta el comprador {t['lienzo_compra']} y el vendedor {t['lienzo_venta']}, y los "
                         f"tokens dicen {t['comprador']} y {t['vendedor']}")
    for ruta, patron in (("/static/libro/libro-mapa.js", r"compra:\s*'(#[0-9a-fA-F]{6})'"),
                         ("/static/mesa/mesa.css", r"--comprador:\s*(#[0-9a-fA-F]{6})"),
                         ("/static/flujo/flujo.css", r"--comprador:\s*(#[0-9a-fA-F]{6})")):
        st, cuerpo = trae(ruta, cab)
        m = re.search(patron, cuerpo.decode("utf-8", "replace")) if st == 200 else None
        if not m or m.group(1).lower() != t["comprador"].lower():
            J.mal("E", pref, f"E-02: {ruta} no pinta el comprador con el tono comun {t['comprador']} "
                             f"({m.group(1) if m else 'no lo encuentro'}; HTTP {st})")
    if len(set(round(x, 4) for x in t["digitos"])) != 1 or "tabular-nums" not in (t["tabular"] or ""):
        J.mal("E", pref, f"E-03: las cifras no van alineadas: anchos de 0-9 {sorted(set(t['digitos']))}, la cinta con "
                         f"«{t['tabular']}»")
    quiero = [cifra_e04(999, 0), cifra_e04(10000, 0), cifra_e04(1234567, 0)]
    if t["e04"] != ["999", "10.0K", "1.2M"] or quiero != t["e04"]:
        J.mal("E", pref, f"E-04: la pagina escribe {t['e04']} para 999, 10000 y 1234567 (tiene que ser 999, 10.0K, 1.2M)")
    out["pasos"].append({"gesto": "aspecto", "dE": {k: round(x, 1) for k, x in des.items()},
                         "fondo": round(luminancia(bg), 4), "contraste": round(contraste(tx, bg), 2)})


# --------------------------------------------------------------------------------------------- juzga
def juzga() -> int:
    K = _modulo("k102_mesa", "K102-mesa.py")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            K.binario_chromium()
    except SystemExit:
        print("NO MEDIDO: sin Chromium (o sin websockets) en 143 no se puede mirar la pagina")
        return 2
    K109 = _modulo("k109", "K109-footprint.py")
    K112 = _modulo("k112", "K112-indicadores.py")
    sujeto = f"el ARBOL servido en {BASE} (celdas de {DB})" if BASE else "PRODUCCION (celdas por bin/prodsql)"
    ahora = datetime.now(UTC)
    hasta = datetime.fromisoformat(HASTA.replace("Z", "+00:00")) if HASTA else \
        ahora.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    h = hasta.strftime("%Y-%m-%dT%H:%M:%SZ")
    declara = f"ventana del pasado hasta {h} ({'fijada por K113_HASTA' if HASTA else 'la hora entera que acabo hace una hora'})"
    # LO DECIDIBLE ANTES QUE LO QUE FALTA: sin celdas de BTC perpetuos en la hora de la vista, no hay sujeto
    try:
        n = sql("SELECT count(*) FROM orderflow_celda WHERE symbol = 'BTC' AND venue IN "
                "('binance_usdm','bybit_linear','okx_swap','bitget_usdt') "
                f"AND ts >= '{(hasta - timedelta(hours=1)).isoformat()}' AND ts < '{hasta.isoformat()}'")
    except Canal as exc:
        print(f"NO MEDIDO (CANAL): no se pudo contar orderflow_celda · sujeto: {sujeto} · {str(exc)[:160]}")
        return 2
    if not n or not n[0] or n[0][0] in ("", "0"):
        print(f"NO MEDIDO: sin dato en la ventana · {declara} · sujeto: {sujeto}: orderflow_celda no tiene ni una celda de BTC "
              "perpetuos en esa hora")
        return 2
    try:
        cab = cabecera()
        st, _ = trae("/flujo", cab)
        st_js, js = trae("/static/flujo/flujo-dibujo.js", cab)
    except (Canal, OSError, KeyError) as exc:
        print(f"NO MEDIDO (CANAL): no se pudo preguntar por la pagina · sujeto: {sujeto} · {str(exc)[:160]}")
        return 2
    if st == 404:
        print(f"NO MEDIDO: FALTA DESPLEGAR · {sujeto} no sirve /flujo (404). El codigo no esta mal: no esta desplegado")
        return 2
    if st != 200 or st_js != 200:
        print(f"NO MEDIDO (CANAL): /flujo contesto {st} y su lienzo {st_js} · sujeto: {sujeto}")
        return 2
    if b"FLUJO_CRUZ" not in js:
        print(f"NO MEDIDO: FALTA DESPLEGAR · {sujeto} sirve un /flujo anterior a OF-6a (su lienzo no tiene la cruz ni los dos "
              "ejes que esta red juzga)")
        return 2
    J = Juez()
    nomed: list[str] = []
    huella = hashlib.sha256()
    vistas = [("", 1920, 1080, recorrido_completo), ("", 1366, 768, recorrido_corto),
              (f"#BTC/15m/perp/hasta={h}", 1920, 1080, recorrido_corto),
              (f"#BTC/1h/perp/hasta={h}", 1366, 768, recorrido_corto),
              (f"#ETH/5m/perp/unidad=usd/hasta={h}", 1366, 768, recorrido_corto),
              (f"#BTC/1m/perp/hasta={h}/modo=tpo/sesiones=1", 1920, 1080, recorrido_tpo)]
    for i, (vista, ancho, alto, rec) in enumerate(vistas):
        e = K112.lee_vista(vista)
        pref = f"[{e['activo']} {e['marco']} {e['familia']}{' TPO' if e.get('modo') == 'tpo' else ''}" \
               f"{'' if e['hasta'] else ' VIVO'} {ancho}x{alto}]"
        ctx = {"K109": K109, "K112": K112, "J": J, "e": e, "pref": pref, "cab": cab, "nomed": nomed, "vista": vista}

        async def con_aspecto(v, out, ctx=ctx, rec=rec, primera=(i == 0)):
            if primera:
                await juzga_aspecto(v, out, ctx)
            await rec(v, out, ctx)
        antes = {b: len(x) for b, x in J.malos.items()}
        t_vista = time.monotonic()
        try:
            out = asyncio.run(asyncio.wait_for(abre(K, vista, ancho, alto, cab, con_aspecto), timeout=400))
        except (K.SystemExit2, TimeoutError, OSError, Canal) as exc:
            nomed.append(f"(P) {pref}: la sonda no pudo con la pagina ({type(exc).__name__}: {str(exc)[:120]})")
            continue
        except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError, AttributeError) as exc:
            J.mal("F", pref, f"el contrato de la pagina no se deja leer: {type(exc).__name__}: {str(exc)[:140]}")
            continue
        if out["excepciones"]:
            J.mal("P", pref, f"la pagina lanzo {len(out['excepciones'])} excepcion(es): {out['excepciones'][0]}")
        if not out["listo"] and out.get("sin_respuesta"):  # NOC-1 (W1): espera al servidor; no es la pagina la que falla
            nomed.append(f"(P) {pref}: la pagina no estaba lista a los 60 s y seguia sin respuesta {', '.join(out['sin_respuesta'])}")
        elif not out["listo"]:
            J.mal("P", pref, "la pagina no pinto su vista")
        brazos = sorted(b for b, x in J.malos.items() if len(x) > antes[b])
        if e["hasta"]:
            huella.update(json.dumps([vista, out["pasos"], brazos], sort_keys=True, default=str).encode())
        else:  # del vivo, lo que no se mueve con el mercado: QUE gestos (no cuantas veces se desplazo F-04) y los brazos
            nombres = sorted({re.sub(r" \d+$", "", p["gesto"]) for p in out["pasos"]})
            huella.update(json.dumps([vista, nombres, brazos], sort_keys=True).encode())
        J.info.append(f"{pref} {len(out['pasos'])} pasos en {time.monotonic() - t_vista:.0f} s · " + ", ".join(
            f"{p['gesto']}{'' if p.get('textos') is None else ' (' + str(p['textos']) + ' cifras)'}"
            for p in out["pasos"][:6]) + (" …" if len(out["pasos"]) > 6 else ""))
    cola = f" · sujeto: {sujeto} · {declara} · huella {huella.hexdigest()[:16]}"
    rojos = [(b, x) for b in "PFCTREV" for x in J.malos[b]]
    if rojos:
        print(f"ROJO  K113 · el raton o el aspecto de /flujo no hacen lo que la especificacion dice · {len(rojos)} hallazgo(s)"
              + cola)
    elif nomed:
        print(f"NO MEDIDO: K113 · {nomed[0]}" + cola)
    else:
        print(f"VERDE  K113 · /flujo se usa y se ve como un footprint profesional: {J.pasos} gestos juzgados, tras cada uno lo "
              "pintado es lo servido, la cruz y la ficha dicen la celda bajo el cursor, las cifras salen cuando caben y el "
              "eje que se mueve es el que manda el gesto, en la vista por omision y en dos pantallas" + cola)
    vistos = set()
    for b, x in rojos:
        clave = (b, x[:90])
        if clave in vistos:
            continue
        vistos.add(clave)
        print(f"   · ({b}) {x}")
    for linea in nomed + J.info:
        print(f"   · {linea}")
    return 1 if rojos else 2 if nomed else 0


if __name__ == "__main__":
    if sys.argv[1:] != ["juzga"]:
        print(__doc__)
        sys.exit(2)
    try:
        sys.exit(juzga())
    except Exception as exc:  # noqa: BLE001 - un fallo de la sonda no acusa a la pagina
        print(f"NO MEDIDO: la sonda de K113 fallo y no juzgo nada ({type(exc).__name__}: {str(exc)[:160]})")
        sys.exit(2)

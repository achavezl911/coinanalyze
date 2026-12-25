"""Los segundos en que una conexion estuvo entregando, por minuto. Lo usan app/orderflow.py y app/libro.py. Salio de
app/orderflow.py tal cual (LG1): aquel no puede pasar de 2000 lineas (K132). _escritos, Op y Minuto salieron despues por lo
mismo: _escritos apunta en la memoria del almacen lo que la base confirmo, y no escribe ninguna tabla. AJENOS, tambien por lo mismo
(LR8-B-R)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from math import ceil, inf
from typing import TYPE_CHECKING, Any

import asyncpg

from app.datos import data_gap as DG
from app.escucha import DIA_S, MS, Numeros

if TYPE_CHECKING:
    from app.orderflow import Almacen

LOGGER = logging.getLogger(__name__)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

# LR6 · medido el 2026-12-22 en los nueve canales (10 min): las operaciones de dos activos de una misma conexion llegan
# cruzadas hasta 0,40 s (Deribit; 0,15 en binance_usdm, menos de 0,07 en los demas). Haber leido una de BTC prueba lo de ETH solo
# hasta esto antes; de cada activo, lo suyo propio lo prueba entero.
CRUCE_S = 1.0
# Nuestro reloj y el de la bolsa no van juntos si se separan mas de esto: o se lee con retraso, o el nuestro ha saltado.
DESFASE_S = 1.0
# CIN-2 · tramos perdidos con la conexion abierta, por venue y moneda en 24 h: con mas, el latido se degrada y K92c sale ROJO. En los 42
# dias comparados con los ficheros de las bolsas (COT-B, 2026-11-11 a 12-22) el peor dia de una moneda tuvo 3 minutos asi (okx_swap
# ETH, 12-15); lo normal es ninguno.
SALTOS_MAX = 3
CON_ELLA_ABIERTA = "con ella abierta faltan "  # el motivo de un hueco que viene de un salto; lo vuelve a leer hereda_saltos
EPISODIO_S = 600.0  # una clase de mensaje que no se entiende se dice otra vez si lleva esto sin venir
CLASES_TOPE = 100  # distintas; de ahi en adelante, todas son «otras»: un codigo que cambia en cada mensaje no llena el registro

# LR8-B · los minutos repuestos cuya CUENTA de operaciones no es la del vivo (scripts/orderflow_repone.py): el historico de OKX trae cada
# ejecucion suelta y su canal junta varias. Su volumen vale; quien use la cuenta o el tamano los aparta con esto. De los oidos a medias,
# lo que se oyo. {desde} y {hasta}, minutos en punto.
# Un minuto es una fila aunque dos huecos lo lleven marcado, cada uno a su manera: la que dice que se oyo menos, para restarlo una vez.
VENUES_CUENTA_AJENA = ("okx_spot", "okx_swap")
AJENOS = """
SELECT DISTINCT ON (g.exchange, m.ts) g.exchange AS venue, m.ts, coalesce((x->>2)::int, 0) AS segundos, coalesce((x->>3)::bigint, 0) AS operaciones,
       coalesce((x->>4)::numeric, 0) AS usd
  FROM data_gap g, jsonb_array_elements(g.recovery_metadata->'repone'->'cuenta_ajena') AS x,
       generate_series((x->>0)::timestamptz, (x->>1)::timestamptz - interval '1 minute', interval '1 minute') AS m(ts)
 WHERE g.feed = 'orderflow' AND g.exchange IN ('okx_spot', 'okx_swap') AND g.symbol = {symbol}
   AND g.start_ts < {hasta} AND g.end_ts > {desde} AND m.ts >= {desde} AND m.ts < {hasta}
 ORDER BY g.exchange, m.ts, operaciones, segundos, usd"""


@dataclass(slots=True, unsafe_hash=True)  # nadie la cambia una vez hecha; sin frozen, hacerla cuesta la mitad (CIN-2)
class Op:
    activo: str
    ts_ms: int
    precio: Decimal
    base: Decimal
    usd: Decimal
    compra: bool  # True = el agresor compro
    id: str
    # CIN-2 · el numero de esta operacion en la cuenta de su mercado, y cuantas trae (OKX junta varias, con el numero de la ultima).
    # 0 y 0: el venue no las numera de una en una, y un salto no dice nada (_seguidas; Numeros, app/escucha.py). Dicen como llego y no que
    # operacion es: la misma, leida del fichero diario, es igual.
    numero: int = field(default=0, compare=False)
    juntas: int = field(default=0, compare=False)


@dataclass
class Minuto:
    celdas: dict[Decimal, list[Any]] = field(default_factory=dict)  # nivel -> [cb, vb, cu, vu, nc, nv]
    ids: set[str] = field(default_factory=set)
    ops: int = 0
    tardias: int = 0
    escrito: bool = False
    sucio: bool = False
    segundos: int | None = None
    revision: int = 0  # sube con cada operacion que entra
    enviada: tuple[int, int] | None = None  # (revision, segundos) de la ultima copia mandada a la base, confirmada o no


class Silencio(Exception):
    """La conexion no trae nada (app/orderflow.py)."""


class Tarde(Exception):
    """Lo que se lee llega ya fuera de plazo: se corta para volver a la hora de ahora (app/orderflow.py)."""


def _sin_pisarse(tramos: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Los mismos segundos en tramos que no se pisan, en orden (los que solo se tocan se dejan como estan)."""
    out: list[tuple[float, float]] = []
    for a, b in sorted(tramos):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def nivel_de(precio: Decimal, paso: Decimal) -> Decimal:
    """Borde inferior del nivel que contiene `precio`: floor(precio/paso)*paso, exacto en Decimal."""
    return (precio / paso).to_integral_value(rounding=ROUND_FLOOR) * paso


def _d(valor: object) -> Decimal:
    """Decimal desde el TEXTO (o desde el Decimal que ya dejo json con parse_float). Nunca desde un float."""
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, (str, int)) and not isinstance(valor, bool):
        return Decimal(valor)
    raise InvalidOperation(f"cantidad sin texto exacto: {valor!r}")


def ajena(instrumento: object) -> bool:
    """CAP-9 · la operacion no es de los nuestros. Si no dice de cual es, no se puede leer: lanza, y la recoge por_piezas."""
    if isinstance(instrumento, str) and instrumento:
        return True
    raise ValueError("una operacion que no dice de que instrumento es")


def por_piezas(interpreta: Any, venue: str, raw: str | bytes, activo_de: dict[str, str]) -> tuple[list[Op], list[tuple[list[str], float]]]:
    """CAP-9 · el mensaje que no se entendio entero, operacion a operacion: las que se leen y, de cada una que no, sus activos (el suyo; si no
    lo dice, el del mensaje; si tampoco, todos) y su hora de la bolsa (0: no la dice). Fuera del camino caliente: solo tras un fallo."""
    try:
        msg = json.loads(raw, parse_float=Decimal)
    except ValueError:
        return [], [(list(activo_de.values()), 0.0)]
    if not isinstance(msg, dict):
        return [], []
    dentro = msg.get("params") if venue == "deribit_perp" else msg
    lista = dentro.get("data") if isinstance(dentro, dict) else None
    if isinstance(lista, list):
        piezas = [(x, {**msg, "params": {**dentro, "data": [x]}} if dentro is not msg else {**msg, "data": [x]}) for x in lista]
    else:
        piezas = [(lista if isinstance(lista, dict) else msg, msg)]
    buenas, malas = [], []
    for x, pieza in piezas:
        try:
            buenas += interpreta(venue, pieza)
        except Exception:  # noqa: BLE001 - cual es el campo roto no cambia nada
            x = x if isinstance(x, dict) else {}
            arg = msg.get("arg") if isinstance(msg.get("arg"), dict) else {}
            de = [a for a in (activo_de.get(str(x.get(k))) for k in ("s", "instId", "product_id", "instrument_name")) if a]
            texto = " ".join(str(y).upper() for y in (msg.get("topic"), msg.get("stream"), arg.get("instId"),
                                                      dentro.get("channel") if isinstance(dentro, dict) else ""))
            de = de or [a for inst, a in activo_de.items() if inst.upper() in texto] or list(activo_de.values())
            horas = [int(y) / 1000 for y in (x.get(k) for k in ("T", "ts", "timestamp")) if str(y).isdecimal() and len(str(y)) < 16]
            malas.append((de, horas[0] if horas else 0.0))
    return buenas, malas


def _entero(valor: object) -> int:
    """El numero de una operacion. Lo que no lo es vale 0 -no se sabe- y no tira la operacion."""
    return int(valor) if isinstance(valor, str) and valor.isdecimal() else valor if type(valor) is int else 0


def _ms_iso(texto: str) -> int:
    momento = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    return (momento - EPOCH) // timedelta(milliseconds=1)


def _ts(segundos: int) -> datetime:
    return datetime.fromtimestamp(segundos, UTC)


class Cobertura:
    """Los tramos en que la conexion de UN venue estuvo entregando. Un minuto esta completo (60) solo si un tramo
    lo cubre entero; si no, son los segundos enteros cubiertos (0-59). A diferencia de segundos_cubiertos() de
    ws_collector/scalp_collector, aqui una reconexion a mitad de minuto SI descuenta."""

    def __init__(self) -> None:
        self.tramos: list[list[float | None]] = []  # [desde, hasta|None]
        self.aperturas: list[float] = []
        self.primera = True

    def abre(self, t: float) -> None:
        if self.tramos and self.tramos[-1][1] is None:
            return
        self.tramos.append([t, None])
        if not self.primera:
            self.aperturas.append(t)
        self.primera = False

    def cierra(self, t: float) -> None:
        if self.tramos and self.tramos[-1][1] is None:
            desde = self.tramos[-1][0]
            self.tramos[-1][1] = max(t, desde)  # type: ignore[type-var]

    def corta(self, t: float) -> None:
        """La conexion dejo de entregar en `t` y se sabe ahora: lo cubierto acaba ahi, tambien lo de los tramos que se
        cerraron o abrieron entre medias (LG1)."""
        for tramo in reversed(self.tramos):
            desde, hasta = tramo
            tramo[1] = max(desde, t if hasta is None else min(hasta, t))  # type: ignore[type-var]
            if desde <= t:  # type: ignore[operator]
                break

    def cubre(self, t: float, ahora: float) -> bool:
        """¿El segundo en punto `t` cae en un tramo? El que se abre dentro de ese mismo segundo vale."""
        return any(desde - 1 < t <= (ahora if hasta is None else hasta)  # type: ignore[operator]
                   for desde, hasta in self.tramos)

    def abierta(self) -> bool:
        return bool(self.tramos) and self.tramos[-1][1] is None

    def empieza_en(self, t: float) -> None:
        """La conexion abierta empezo a entregar en `t`, y no cuando se apunto (LR6). Nunca antes de acabar la anterior."""
        tramo, desde = self.tramos[-1], max([t, *(x[1] for x in self.tramos[-2:-1])])  # type: ignore[type-var]
        self.aperturas = [desde if a == tramo[0] else a for a in self.aperturas]
        tramo[0] = desde

    def segundos(self, minuto: int, ahora: float, menos: Any = (), mas: Any = ()) -> int:
        """`menos`: tramos [desde, hasta) en que UN activo estuvo mudo con la conexion abierta (A3); se restan. Si el reloj
        de pared retrocede, dos de esos tramos se pisan: cada segundo mudo se resta UNA vez (L32-P; restado dos veces, el
        minuto salia negativo y el CHECK de la tabla tiraba ese volcado y todos los siguientes).
        `mas`: tramos sin conexion en los que se sabe que ese activo no opero (LR6): cuentan, y unen los de los lados."""
        fin = minuto + 60
        if mas := [(a, b) for a, b in mas if b > minuto and a < fin]:
            return self._con_puentes(minuto, ahora, _sin_pisarse(list(menos)), mas)
        menos = _sin_pisarse([(a, b) for a, b in menos if b > minuto and a < fin])
        total = 0.0
        for desde, hasta in self.tramos:
            h = ahora if hasta is None else hasta
            if not menos and desde <= minuto and h >= fin:  # type: ignore[operator]
                return 60
            a, b = max(desde, minuto), min(h, fin)  # type: ignore[type-var]
            if b > a:  # type: ignore[operator]
                total += b - a - sum(max(0.0, min(b, y) - max(a, x)) for x, y in menos)  # type: ignore[operator]
        return min(59, int(total))

    def _con_puentes(self, minuto: int, ahora: float, menos: list[tuple[float, float]], mas: list[tuple[float, float]]) -> int:
        oido = []
        for desde, hasta in self.tramos:
            a, b = desde, ahora if hasta is None else hasta
            for x, y in menos:
                if a < x < b:
                    oido.append((a, x))
                if x < b:
                    a = max(a, y)  # type: ignore[type-var]
            oido.append((a, b))
        total, hasta_aqui = 0.0, float(minuto)
        for a, b in sorted((max(a, minuto), min(b, minuto + 60)) for a, b in (*oido, *mas) if a < b):  # type: ignore[type-var,operator]
            total += max(0.0, b - max(a, hasta_aqui))
            hasta_aqui = max(hasta_aqui, b)
        return 60 if total > 60 - 1e-6 else int(total)

    def reconexiones(self, minuto: int) -> int:
        return sum(1 for t in self.aperturas if minuto <= t < minuto + 60)

    def poda(self, antes_de: float) -> None:
        self.tramos = [t for t in self.tramos if t[1] is None or t[1] >= antes_de]  # type: ignore[operator]
        self.aperturas = [t for t in self.aperturas if t >= antes_de]


def es_pong(raw: str | bytes) -> bool:
    """La respuesta a nuestro ping: «pong» (OKX, Bitget), ret_msg pong (Bybit) o la peticion 9 (public/test de Deribit)."""
    if raw in ("pong", b"pong"):
        return True
    x = json.loads(raw)
    return isinstance(x, dict) and (x.get("ret_msg") == "pong" or x.get("id") == 9)


# Lo que un venue contesta al suscribirse, y lo que trae de antes de la conexion (interpreta no lo usa a proposito).
ESPERADOS = ("subscribe", "subscriptions", "last_match", "snapshot")


def clase_rara(raw: str | bytes) -> str | None:
    """La clase de un mensaje del que no salio ninguna operacion (evento, canal, codigo), o None si es de los que se esperan. Nunca su
    contenido: de cada campo, letras, numeros y puntos, 32 como mucho."""
    try:
        x = json.loads(raw)
    except ValueError:
        return "no es json"
    if not isinstance(x, dict):
        return f"json {type(x).__name__}"
    error, arg, params = x.get("error"), x.get("arg"), x.get("params")
    fallo = x.get("success") is False or error is not None
    que = next((x[k] for k in ("event", "type", "op", "action", "method") if isinstance(x.get(k), str)), None)
    canal = next((d["channel"] for d in (arg, params) if isinstance(d, dict) and "channel" in d), x.get("topic", x.get("stream")))
    if not fallo and (que in ESPERADOS or "result" in x or str(canal).startswith("ticker.")):
        return None
    codigo = error.get("code") if isinstance(error, dict) else x.get("code")
    campos = [re.sub(r"[^\w.@:-]", "", str(v))[:32] for v in (que, canal, codigo) if v is not None]
    return " ".join([*filter(None, campos), *(["fallo"] if fallo else [])]) or "sin clase"


def senal_de_vida(m: Any, raw: str | bytes) -> tuple[str, Decimal] | None:
    """(activo, precio de su ultima operacion segun el venue) si el mensaje es del canal `vida`; None si no."""
    if not isinstance(raw, str) or raw.find('"channel":"ticker.', 0, 120) < 0:
        return None
    x = json.loads(raw, parse_float=Decimal)["params"]["data"]
    activo = next((a for a, i in m.instrumentos.items() if i == x.get("instrument_name")), None)
    return None if activo is None or x.get("last_price") is None else (activo, Decimal(x["last_price"]))


def hora_de_vida(raw: str) -> float | None:
    """La hora que el venue le pone a un ticker (Mercado.vida), en segundos."""
    i = raw.find('"timestamp":')
    texto = raw[i + 12:i + 26].strip()[:13]
    return int(texto) / 1000 if i >= 0 and texto.isdigit() else None


def _seguidas(antes: str, nueva: str) -> bool:
    """¿El id de `nueva` es el siguiente al de `antes`, o el mismo? Entonces no hubo otra en medio. Solo prueba: un salto DEL ID no
    dice nada (con el numero de cada operacion y cuantas junta el mensaje, si: Op.numero, Numeros). Medido en la hora de cinta guardada del 2026-12-14 (tanto por ciento de operaciones que llevan el id siguiente al de
    la anterior de su activo; BTC, ETH, SOL):
      binance_spot, binance_usdm, coinbase_spot  100, 100, 100: numeran cada mercado de uno en uno.
      bybit_spot    100, 74, 58; deribit_perp 98, 93, 71 (el numero es de la moneda, con sus opciones y futuros): creciente y
                    compartido con otros; si es el siguiente lo prueba, y si no, puede no haberse perdido nada.
      okx_spot      86, 82, 73; okx_swap 80, 59, 69: junta varias en un mensaje y pone el id de la ultima; igual que el anterior.
      bitget_usdt   0 (de dos en dos o a saltos) y bybit_linear 0 (un uuid): nunca prueba nada, y el corte se queda declarado.
    Contra los ficheros diarios, operacion a operacion (CIN-2; 2026-12-14 13:27Z y 2026-12-22 20:25Z): en OKX el tamano de los
    228.265 mensajes de esa hora es la suma de las que van del id anterior, sin contarla, al suyo; en bybit_spot BTC gasta el
    contador solo (43.812 de 43.812) y ETH y SOL lo comparten (10.975 filas en 24.163 numeros). Deribit trae trade_seq, que es del
    instrumento."""
    (a, _, i), (b, _, j) = antes.rpartition("-"), nueva.rpartition("-")
    return a == b and i.isdigit() and j.isdigit() and 0 <= int(j) - int(i) <= 1


class Lectura:
    """Hasta donde se ha LEIDO de cada conexion, en la hora de la BOLSA (LR6, LR2-N3).

    El 2026-12-04 a las 22:40Z binance_usdm salio con 60 s y 28.660 de sus 50.181 operaciones: se leia con retraso, el corte
    dejo en el socket lo que faltaba, y los segundos se contaban con nuestro reloj al leer. Lo oido acaba en la hora que la
    bolsa puso a lo ultimo que se leyo. Tras ella solo cuenta el silencio probado: la conexion trae algo posterior -una
    operacion de otro activo (CRUCE_S) o, mientras siga abierta, un ticker con su hora o el pong a un ping nuestro: al_cortar-
    o, al volver, la primera operacion lleva el id siguiente al de la ultima de antes."""

    def __init__(self, venues: Iterable[str]) -> None:
        self.coberturas = {v: Cobertura() for v in venues}
        # A3 (DATOS A, F3-F2): la cobertura de arriba es de la CONEXION. Si el venue deja de servir UN activo y
        # los otros siguen, ese activo salia «60 s, 0 operaciones» para siempre. Un activo sin una operacion en
        # SILENCIO_S con la conexion abierta -la misma regla que tumba la conexion entera- se da por mudo desde
        # su ultima operacion (o desde que abrio la conexion) hasta la siguiente, y esos segundos no cuentan.
        # Medido en produccion (api /api/orderflow/cobertura, 2026-11-14, sabado): el par mas lento, SOL en
        # okx_spot, da 164276 operaciones al dia, 0.53 s de media entre ellas.
        # LG1: ETH de Deribit si pasa minutos sin una operacion (47 de los 48 mudos de 12-08..12-22 eran falsos). Oir de
        # ese activo otra cosa por la misma conexion (Mercado.vida) tambien es oirlo.
        self.oido: dict[tuple[str, str], float] = {}
        self.visto = 0.0  # cuando llego lo ultimo, de cualquier venue: si lo siguiente llega antes, el reloj retrocedio
        self.retro: dict[str, float] = {}  # venue -> lo que retrocedio el reloj con su conexion de ahora abierta
        self.mudos: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
        # LG1: un corte empieza en lo ultimo que llego, no cuando se detecta (un socket muerto tarda hasta 45 s en verse).
        # LR6: en la hora de la bolsa de lo ultimo que se LEYO. `suya`: venue -> activo -> [hora, id, Numeros] de su ultima
        # operacion en la conexion. `recibido` y `vivo`: hasta donde lo prueban, para cualquier activo, un ticker y un pong.
        self.suya: dict[str, dict[str, list[Any]]] = {}
        self.recibido: dict[str, float] = {}
        self.vivo: dict[str, float] = {}
        self.dudosa: dict[str, float] = {}  # venue -> la fecha de su ultimo mensaje, si iba por delante de nuestro reloj
        self.sin_fechar: dict[str, float] = {}  # conexion abierta y aun sin nada con fecha -> cuando se suscribio
        self.antes: dict[tuple[str, str], tuple[float, str]] = {}  # (hasta donde se oyo, id de la ultima) al cortarse
        self.puentes: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)  # cortes sin operaciones en medio
        self.numeros: dict[tuple[str, str], Numeros] = {}  # CIN-2: lo que falta con la conexion abierta
        self.dichos: set[tuple[str, str, float, float]] = set()  # los tramos cuyos minutos ya cerrados lo dicen en su hueco (por_decir)
        self.raros: dict[tuple[str, str], float] = {}  # (venue, clase de mensaje que no se entiende) -> cuando vino el ultimo
        self.por_confirmar: set[tuple[str, str, int]] = set()  # con 60 s, cinta perdida y el de despues por saber (por_resolver)
        self.sin_confirmar: dict[tuple[str, str, int], str] = {}  # los que hay que bajar a 59 s, con su motivo, hasta que la base lo confirme
        self.corto: dict[tuple[str, str, int], float] = {}  # minuto abierto -> hora de la primera que llego fuera de plazo
        # Los minutos ya cerrados que aun se pueden volver a juzgar, con los segundos que se les escribieron (rebajas).
        self.cierre: dict[tuple[str, str, int], int] = {}
        self.firmes: dict[tuple[str, str, int], int] = {}
        # LG1: (venue, activo, minuto) -> (segundos, reconexiones) que el proceso anterior dejo escritos del minuto en que
        # arranca este (hereda_minuto). Se suman a los de aqui: los dos procesos no escucharon a la vez.
        self.heredado: dict[tuple[str, str, int], tuple[int, int]] = {}

    def hasta(self, venue: str, ahora: float, activo: str | None = None) -> float:
        """Hasta cuando se sabe que la conexion de `venue` entregaba, en general o de un activo (sin apuntar, `ahora`)."""
        suyas = self.suya.get(venue)
        if suyas is None:
            return self.recibido.get(venue, ahora)
        ultima = self._ultima(venue)
        if activo is not None:
            ultima = max(ultima - CRUCE_S, suyas[activo][0] if activo in suyas else -inf)
        return max(ultima, self.recibido[venue], self.vivo.get(venue, -inf))

    def al_cortar(self, venue: str, t: float) -> float:
        """La conexion se acaba -la cortan, se deja por muda o se para el servicio-: hasta donde se oyo (LR6-R). Un pong prueba la
        conexion, y un ticker su propio canal; que el de operaciones siguiera sirviendo solo lo prueba una operacion. Lo de
        despues de la ultima que se leyo, de cualquiera de sus activos, queda sin oir. Medido en la auditoria: con el canal
        mudo y los pongs contestados, un corte antes de SILENCIO_S daba 60 s con 29 de 257 operaciones. Si el venue numera
        de uno en uno y la primera de la conexion nueva sigue a aquella, no se perdio nada y _empalma devuelve esos segundos.

        UNA PARADA DE LA BOLSA (nadie opera porque ha parado su mercado) sale en directo como hueco, y es lo correcto: desde
        aqui no se distingue de no estar oyendo. La certifica la reposicion de despues (scripts/orderflow_repone.py): con el
        historico publico de ese rato sin operaciones, el minuto pasa a 60 s y 0 operaciones."""
        if venue in self.suya:
            self.vivo.pop(venue, None)
            self.recibido[venue] = -inf
        return self.hasta(venue, t)

    def _ultima(self, venue: str) -> float:
        return max((x[0] for x in self.suya[venue].values()), default=-inf)

    def abre(self, venue: str, ahora: float, suscrito: float) -> None:
        """El primer mensaje de una conexion nueva, suscrita en `suscrito`. Hasta que traiga algo con fecha no se sabe que haya
        entregado nada."""
        cob = self.coberturas[venue]
        if cob.abierta():
            return
        cob.abre(max([ahora, *(x[1] for x in cob.tramos[-1:])]))  # type: ignore[type-var]
        self.suya[venue], self.recibido[venue], self.sin_fechar[venue] = {}, -inf, suscrito
        self.vivo.pop(venue, None)
        self.dudosa.pop(venue, None)

    def lee(self, venue: str, ops: list[Op], ahora: float) -> float:
        """Las operaciones de un mensaje, que son de un solo activo y van en orden. Devuelve la hora de la bolsa por la que va
        la lectura. Es el camino caliente: lo raro, en _fecha."""
        op = ops[-1]
        hora = op.ts_ms / 1000
        if hora > ahora + DESFASE_S or self.dudosa or self.sin_fechar:
            hora = self._fecha(venue, hora, ops[0].ts_ms / 1000, ahora)
        suya = self.suya[venue].get(op.activo)
        if suya is None:
            if (cuenta := self.numeros.get((venue, op.activo))) is None:
                cuenta = self.numeros[venue, op.activo] = Numeros(f"venue={venue} moneda={op.activo}")
            cuenta.nueva()
            self._salta(cuenta, ops, ops[0].ts_ms / 1000, ahora)
            self.suya[venue][op.activo] = [hora, op.id, cuenta]
            self._empalma(venue, ops[0], hora)
        else:
            cuenta = suya[2]
            # CIN-2: sigue a la de antes. Con varias numeradas, una a una: la ultima puede ser la que tocaba y las otras no (CIN2-N7)
            if cuenta.va + op.juntas == op.numero and (len(ops) == 1 or not op.juntas):
                cuenta.va = op.numero
            else:
                self._salta(cuenta, ops, suya[0], ahora)
            if hora > suya[0]:
                suya[0] = hora
            suya[1] = op.id
        return hora

    def _salta(self, cuenta: Numeros, ops: list[Op], antes: float, ahora: float) -> None:
        """CIN-2 · el mensaje no sigue al anterior, o trae varias: una a una. La que llega con su minuto ya cerrado no entra en el, y
        no cierra el tramo que dejo."""
        for op in ops:
            hora = min(op.ts_ms / 1000, ahora + DESFASE_S)
            cuenta.sigue(op.numero, op.juntas, antes, hora, op.ts_ms // 60_000 * 60 >= self.proximo_final)  # type: ignore[attr-defined]
            antes = max(antes, hora)

    def saltos(self, venue: str, activo: str) -> list[tuple[float, float]]:
        """Los tramos en que faltan operaciones de `activo` con la conexion abierta: se restan como los mudos."""
        cuenta = self.numeros.get((venue, activo))
        return cuenta.tramos() if cuenta is not None else []

    def motivo(self, venue: str, activo: str, minuto: int, segundos: int, antes: int | None = None) -> str:
        """Por que el minuto no tiene sus 60. Si faltan operaciones con la conexion abierta, cuantas y entre que horas."""
        texto = f"orderflow: minuto con {segundos} s de 60 cubiertos por la conexion de {venue}"
        texto += "" if antes is None else f", y no {antes}"
        suyos = []
        if self.saltos(venue, activo):
            suyos = [x[2:] for x in self.numeros[venue, activo].faltan if x[3] + MS > minuto and x[2] < minuto + 60]
        if not suyos:
            return texto
        de, a = ((EPOCH + timedelta(milliseconds=round(t * 1000))).isoformat(timespec="milliseconds")[11:23]
                 for t in (min(x[0] for x in suyos), max(x[1] for x in suyos)))
        tramos = f"{len(suyos)} tramos" if len(suyos) > 1 else "un tramo"
        return f"{texto}; {CON_ELLA_ABIERTA}{sum(x[2] for x in suyos)} operaciones de {activo} en {tramos}, de {de} a {a}"

    def motivo_rotas(self, venue: str, activo: str, minuto: int, segundos: int, rotas: int, ahora: float) -> str:
        """CER-1 · el minuto que perdio cinta o grandes por su tope. Sus celdas y las operaciones que declara salen de la misma memoria:
        cuadran tambien si le faltan. Que esten enteras solo se dice si el minuto de despues tambien se oyo entero; el de despues de un
        minuto corto que decia 60 s estaba cortado en 9 de 9 (CAP4-N11). Si aun no se sabe, no se afirma y lo mira por_resolver."""
        texto = f"{rotas} operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE)"
        if segundos < 60:
            return texto
        if self.segundos(venue, activo, minuto + 60, ahora) == 60:  # type: ignore[attr-defined]
            return texto + ENTERAS
        self.por_confirmar.add((venue, activo, minuto))
        return texto

    def por_resolver(self) -> None:
        """CER-1 · de los minutos de 60 s que perdieron cinta, los que ya tienen cerrado el siguiente: si en ese se corto la conexion, pasan a
        sin_confirmar con el motivo (59 s y su hueco, para que los tome la reposicion). Medido en la muestra del 2026-12-07 al 14: de 60 con
        cinta perdida y sus 60 s, enteros contra la vela los 60, a ninguno le sigue un corte.
        Se mira al confirmarse el cierre del siguiente y antes de podar los cortes: con la base atrasada, que es cuando se pierde cinta, se
        cierran varios minutos de una vez."""
        for venue, activo, minuto in sorted(k for k in self.por_confirmar if k[2] + 60 < self.proximo_final):  # type: ignore[attr-defined]
            self.por_confirmar.discard((venue, activo, minuto))
            sigue = minuto + 60
            seg = self.cierre.get((venue, activo, sigue), 60)
            if seg < 60 and any(h is not None and sigue <= h < sigue + 60 for _, h in self.coberturas[venue].tramos):
                self.sin_confirmar[venue, activo, minuto] = (
                    f"orderflow: minuto sin confirmar: perdio cinta por su tope y la conexion de {venue} se corto en el siguiente ({seg} s de 60)")

    def por_decir(self) -> tuple[list[tuple[str, str, int, int]], set[tuple[str, str, float, float]]]:
        """CIN2-N10 · un minuto que se cerro corto antes de llegar la operacion de despues del salto lleva el motivo corriente. De cada
        tramo que aun no se ha mirado, los minutos ya cerrados que toca, en [desde, hasta) por moneda; y esos tramos, para apuntarlos
        cuando la base lo confirme. Los que se cierren despues ya lo diran ellos."""
        cierre = max([self.proximo_final, *(m + 60 for m in self.cerrados)])  # type: ignore[attr-defined]
        salen, nuevos = [], set()
        for (venue, activo), cuenta in self.numeros.items():
            if not cuenta.faltan:
                continue
            minutos: set[int] = set()
            for desde, hasta in self.saltos(venue, activo):
                if (clave := (venue, activo, desde, hasta)) not in self.dichos:
                    nuevos.add(clave)
                    minutos.update(range(int(desde) // 60 * 60, min(cierre, ceil(hasta / 60) * 60), 60))
            for m in sorted(minutos):
                if salen and salen[-1][:2] == (venue, activo) and salen[-1][3] == m:
                    salen[-1] = (*salen[-1][:3], m + 60)
                else:
                    salen.append((venue, activo, m, m + 60))
        return salen, nuevos

    def _pierde(self, antes_de: float) -> None:
        """Lo que falta de antes de `antes_de` ya no cabria aunque llegara: se dice, en una linea por moneda aunque sean mil tramos, y
        cuenta para el latido."""
        for (venue, activo), cuenta in self.numeros.items():
            if viejas := cuenta.poda(antes_de):
                LOGGER.warning("orderflow_salto venue=%s moneda=%s faltan=%d desde=%s hasta=%s%s", venue, activo, sum(x[2] for x in viejas),
                               _ts(int(min(x[0] for x in viejas))).isoformat(), _ts(int(max(x[1] for x in viejas))).isoformat(),
                               f" tramos={len(viejas)}" if len(viejas) > 1 else "")

    def raro(self, venue: str, clase: str | None) -> None:
        """CIN-2 · llego algo que no se entiende: se dice su clase, una vez por episodio. Antes no dejaba ni cuenta ni linea."""
        if clase is None:
            return
        if len(self.raros) >= CLASES_TOPE and (venue, clase) not in self.raros:
            clase = "otras"
        ahora, antes = asyncio.get_running_loop().time(), self.raros.get((venue, clase))
        self.raros[venue, clase] = ahora
        if antes is None or ahora - antes > EPISODIO_S:
            LOGGER.warning("orderflow_mensaje_raro venue=%s clase=%s", venue, clase)

    def avisa(self, venue: str, hora: float, ahora: float) -> bool:
        """Un ticker fechado en `hora`: la conexion entrega hasta entonces. ¿Adelanta la lectura?"""
        hora = self._fecha(venue, hora, hora, ahora) - CRUCE_S
        if adelanta := hora > self.recibido[venue]:
            self.recibido[venue] = hora
        return adelanta

    def _fecha(self, venue: str, hora: float, primera: float, ahora: float) -> float:
        """Hasta donde prueba haber leido un mensaje cuyo contenido va de `primera` a `hora`. Una fecha por delante de nuestro
        reloj solo vale si el mensaje siguiente la confirma; mientras, la lectura sigue donde estaba."""
        if hora > ahora + DESFASE_S:
            previa, self.dudosa[venue] = self.dudosa.get(venue), hora
            if previa is None:
                return self._ultima(venue)
            primera = hora = min(hora, previa)
        else:
            self.dudosa.pop(venue, None)
        suscrito = self.sin_fechar.pop(venue, None)
        if suscrito is not None and primera > ahora:
            # La apertura se apunto con nuestro reloj al leer. Si va por detras del de la bolsa, la conexion empieza en lo
            # primero que trajo; si se lee con retraso, tambien, pero nunca antes de suscribirse ni despues de lo apuntado.
            self.coberturas[venue].empieza_en(primera)
        elif suscrito is not None and primera < ahora - DESFASE_S:
            cob = self.coberturas[venue]
            cob.empieza_en(min(max(primera, suscrito), cob.tramos[-1][0]))  # type: ignore[type-var]
        return hora

    def _empalma(self, venue: str, op: Op, hora: float) -> None:
        """La primera operacion de un activo en una conexion nueva: si sigue a la ultima de antes, o ya se tenia, entre las dos
        no hubo ninguna y ese corte no le quito nada a este activo."""
        clave = (venue, op.activo)
        fin, ident = self.antes.pop(clave, (0.0, ""))
        if ident and (_seguidas(ident, op.id) or self.se_tiene(venue, op)):
            self.puentes[clave].append((fin, max(hora, self.coberturas[venue].tramos[-1][0])))  # type: ignore[type-var,arg-type]

    def se_tiene(self, venue: str, op: Op) -> bool:
        mi = self.minutos.get((venue, op.activo, op.ts_ms // 60_000 * 60))  # type: ignore[attr-defined]
        return mi is not None and op.id in mi.ids

    def pong(self, venue: str, paso: float) -> None:
        """Contestan a un ping que se mando `paso` segundos despues de leer lo ultimo con fecha: lo que el venue habia mandado
        hasta el ping ya se ha leido."""
        if paso > 0:
            ultima = max(self._ultima(venue), self.recibido[venue] + CRUCE_S)
            self.vivo[venue] = max(self.vivo.get(venue, -inf), ultima + paso - CRUCE_S)

    def fuera_de_plazo(self, venue: str, op: Op, minuto: int) -> None:
        """Una operacion que ya no se puede guardar, de un minuto sin cerrar por el que aun va la lectura: ni ella ni lo que
        le sigue estara en sus celdas, asi que de ese activo se oyo hasta ella. Suelta, con la lectura ya mas alla, solo se cuenta."""
        clave, hora = (venue, op.activo, minuto), op.ts_ms / 1000
        if self.hasta(venue, inf) < minuto + 60 and hora < self.corto.get(clave, inf) and not self.se_tiene(venue, op):
            self.corto[clave] = hora
            self.mudos[venue, op.activo].append((hora, minuto + 60))

    def calla(self, venue: str, activos: Iterable[str], hora: float, ahora: float) -> None:
        """CAP-9 · una operacion de `activos` que llego y no se guarda porque no se puede leer: ese segundo no se le oyo y su minuto no esta
        entero, tampoco si ya se cerro (rebajas). La misma respuesta que da el scalp (Escucha.tira). Con una hora que no se cree, el de ahora."""
        t = float(int(hora if abs(hora - ahora) < 3600 else ahora))
        for activo in activos:
            mudos = self.mudos[venue, activo]
            if not mudos or mudos[-1] != (t, t + 1):
                mudos.append((t, t + 1))

    def _desde(self, venue: str, activo: str) -> float | None:
        """Desde cuando no se oye `activo` en la conexion abierta de `venue` (None si esta cerrada)."""
        cob = self.coberturas[venue]
        if not cob.abierta():
            return None
        apertura = cob.tramos[-1][0] - self.retro.get(venue, 0)  # type: ignore[operator]
        ultimo = self.oido.get((venue, activo))
        return apertura if ultimo is None else max(ultimo, apertura)  # type: ignore[type-var,return-value]

    def rebajas(self, ahora: float) -> list[tuple[str, str, int, int, int]]:
        """(venue, activo, minuto, los que se escribieron, los de verdad) de los minutos CERRADOS de los que se supo despues que
        se oyo menos: leyendo con retraso, los SILENCIO_S de una conexion o de un activo mudos acaban cuando el minuto en que
        callaron ya se cerro. Solo a menos."""
        return [(*k, antes, seg) for k, antes in self.firmes.items()
                if (seg := self.segundos(*k, ahora)) < antes]  # type: ignore[attr-defined]

    def bajan(self, ahora: float, inicio: float, apagando: bool) -> dict[tuple[str, str, int], tuple[int, int, str, str]]:
        """Los minutos CERRADOS que pasan a decir menos -> (los que se escribieron, los de verdad, la evidencia, el motivo): los que se
        oyeron menos (rebajas) y los que se quedan sin confirmar. Estos no al apagar: una parada nuestra no es un corte, y el proceso que
        sigue no sabe de ellos; su texto tampoco afirmo nada."""
        dudosos = {} if apagando else {k: (60, 59, "disconnect", motivo) for k, motivo in self.sin_confirmar.items()}
        return dudosos | {(v, a, m): (antes, seg, "collector_outage" if m < inicio else "disconnect", self.motivo(v, a, m, seg, antes))
                          for v, a, m, antes, seg in self.rebajas(ahora)}

    def bajados(self, menos: dict[tuple[str, str, int], tuple[int, int, str, str]]) -> None:
        """La base lo confirmo. Uno ya podado no vuelve a `firmes`: sin sus tramos se juzgaria corto."""
        self.firmes |= {k: min(self.firmes[k], x[1]) for k, x in menos.items() if k in self.firmes}
        for k in menos:
            self.sin_confirmar.pop(k, None)

    def cerrados_hasta(self, hechos: set[int], antes_de: int) -> None:
        """La base confirmo el cierre de `hechos`. Lo de antes de `antes_de` ya no se vuelve a juzgar."""
        self.firmes |= {k: s for k, s in self.cierre.items() if k[2] in hechos and k not in self.heredado}
        self.firmes = {k: s for k, s in self.firmes.items() if k[2] >= antes_de}
        self.por_resolver()
        self.cierre = {}
        self.corto = {k: t for k, t in self.corto.items() if k[2] >= antes_de}
        self._pierde(antes_de)
        self.dichos = {k for k in self.dichos if k[3] >= antes_de}
        for cob in self.coberturas.values():
            cob.poda(antes_de)
        for tramos in (self.mudos, self.puentes):
            for clave in list(tramos):
                tramos[clave] = [m for m in tramos[clave] if m[1] >= antes_de]
                if not tramos[clave]:
                    del tramos[clave]


ENTERAS = "; celdas enteras"  # solo si se comprobo: Lectura.motivo_rotas
SEP = "\x1f"  # entre campos de una fila de cinta; CINTA_SQL (app/orderflow.py) parte por el mismo


class Cinta:
    """L73 · la cinta sin escribir, en orden de llegada: cada fila es UN texto con sus ocho campos, el id el ultimo. Ocupa
    133 B y no 517 (una tupla con su fecha y sus tres Decimal), y mandarla a la base cuesta menos de 2 us de CPU en vez de 22:
    lee y escribe el mismo hilo, y en una rafaga eso decidia que la cinta no cupiera. Los numeros van con str(Decimal), que
    conserva cada digito y sus ceros. cinta[:n] son las primeras n como van a la base; cinta[i], la fila i con sus tipos."""

    __slots__ = ("dudosas", "esperan", "fallo", "parada", "textos")

    def __init__(self) -> None:
        self.textos: list[str] = []
        self.fallo = False  # algo no se pudo escribir: los lotes, pequenos hasta que la cola se vacie
        self.parada = False  # lo ultimo que se intento escribir fallo; hasta que la base confirme otro lote nadie espera sitio
        self.esperan: list[object] = []  # los lectores que esperan sitio, el que antes llego el primero (uno por conexion)
        self.dudosas: dict[tuple[str, str, int], int] = {}  # (venue, activo, minuto) -> filas de un COMMIT sin respuesta

    def duda(self, lote: list[str]) -> None:
        """El COMMIT de `lote` se mando y no se sabe si entro: cuantas filas de cada minuto, para declararlas."""
        for texto in lote:
            ts, venue, activo, _ = texto.split(SEP, 3)
            clave = (venue, activo, int(ts) // 60_000 * 60)
            self.dudosas[clave] = self.dudosas.get(clave, 0) + 1

    def encola(self, ts_ms: int, venue: str, op: Op) -> None:
        self.textos.append(f"{ts_ms}{SEP}{venue}{SEP}{op.activo}{SEP}{op.precio}{SEP}{op.base}{SEP}{op.usd}{SEP}{op.compra}"
                           f"{SEP}{op.id}")

    def extend(self, filas: Iterable[tuple[Any, ...]]) -> None:
        self.textos.extend(SEP.join(map(str, ((f[0] - EPOCH) // timedelta(milliseconds=1), *f[1:]))) for f in filas)

    def __len__(self) -> int:
        return len(self.textos)

    def __getitem__(self, i: Any) -> Any:
        if isinstance(i, slice):
            return self.textos[i]
        ts, venue, activo, precio, base, usd, compra, ident = self.textos[i].split(SEP, 7)
        return (EPOCH + timedelta(milliseconds=int(ts)), venue, activo, Decimal(precio), Decimal(base), Decimal(usd),
                compra == "True", ident)

    def __delitem__(self, i: slice) -> None:
        del self.textos[i]
        self.fallo, self.parada = self.fallo and bool(self.textos), False

    async def espera_sitio(self, tope: int, plazo: float) -> float:
        """L73-R · el lector no lee mas hasta que la cinta baje de `tope`: lo que falta por leer espera en el socket, que no se
        pierde, y no aqui, donde pasado CINTA_TOPE se tira. Solo si la base escribe: si no, se sigue leyendo y lo que no cabe se
        declara (L73). Devuelve los segundos que espero. Es un sueno corto cada vez: la parada lo corta como a cualquier otro y
        el pulso del guardian sigue.
        L73-S · `plazo`: cumplido, vuelve a leer aunque no haya sitio. Sin el, con una bolsa que ya no espera y tiene la cinta
        llena, las puntuales esperaban sin fin (81,5 s binance_spot, que cuelga al minuto sin pong). Entra primero la que antes
        llego. La que entra lee hasta que la cinta se llena, y entonces se pone la ultima: ninguna entra dos veces mientras otra
        espera, por mucho que traiga.
        L73-S-R · el plazo es de cada espera, no de la conexion: una que empieza yendo 44 s tarde acaba yendo 89 (L73S-N1, abierto).
        Contarlo desde que la conexion se retrasa perdia mas cinta que no tener plazo cuando falta procesador."""
        tic, turno = asyncio.get_running_loop().time, object()
        desde = tic()
        self.esperan.append(turno)
        try:
            while tic() < desde + plazo and not self.parada and (len(self.textos) >= tope or self.esperan[0] is not turno):
                await asyncio.sleep(min(0.02, desde + plazo - tic()))
        finally:
            self.esperan.remove(turno)
        return tic() - desde


def sobran(alm: Almacen, minutos: int, ops: int) -> set[int]:
    """Los minutos mas viejos que no caben en la memoria: los que pasan de `minutos` distintos y, si entre los que quedan hay
    mas de `ops` operaciones, los que haya de mas de tres (los de un servicio al dia no se tocan)."""
    por: dict[int, int] = {}
    for (_v, _a, m), mi in alm.minutos.items():
        por[m] = por.get(m, 0) + mi.ops
    quedan, tirados = sorted(por), set()
    while len(quedan) > minutos or (len(quedan) > 3 and sum(por[m] for m in quedan) > ops):
        tirados.add(quedan.pop(0))
    return tirados


def estado(alm: Almacen, salud: dict[str, Any], ahora: float) -> tuple[str, str]:
    """El latido. Salio de app/orderflow.py tal cual con L73 (sus 2000 lineas)."""
    abajo = [v for v, c in alm.coberturas.items() if not c.abierta()]
    viejo = ahora - salud.get("escrito", 0.0) > 30
    vencida = salud.get("cinta_vencida", 0)  # PR 6b: un dia pasado CINTA_VENCE sin archivar degrada el latido
    saltos = sorted(((n, f"{v}/{a}") for (v, a), c in alm.numeros.items() if (n := c.de_un_dia(ahora))), reverse=True)
    status = "ok" if not abajo and not viejo and not vencida and not (saltos and saltos[0][0] > SALTOS_MAX) else "degraded"
    detail = (
        f"venues={len(alm.coberturas) - len(abajo)}/{len(alm.coberturas)}"
        f"{' abajo=' + ','.join(abajo) if abajo else ''} escritor={'parado' if viejo else 'ok'} "
        f"{f'cinta_vencida={vencida} ' if vencida else ''}"
        f"minutos_abiertos={len(alm.minutos)} cinta_pendiente={len(alm.cinta)} duplicadas={alm.duplicadas} "
        f"descartadas={alm.descartadas} perdidas_cinta={alm.perdidas_cinta} perdidas_grandes={alm.perdidas_grandes} "
        f"perdidos_minutos={alm.perdidos_minutos} "
        f"caidas={sum(salud['caidas'].values())} mal_formados={sum(salud['mal_formados'].values())} "
        f"saltos_24h={','.join(f'{x}:{n}' for n, x in saltos[:5]) if saltos else '0'}"
        f"{' cinta_sin_archivar=' + salud['sin_archivar'] if salud.get('sin_archivar') else ''}"
    )
    return status, detail[:500]


async def hereda_saltos(pool: Any, alm: Almacen, ahora: float) -> None:
    """CIN-2 · la cuenta de 24 h del latido no empieza de cero con el proceso: sale de los huecos que ya la dicen, repuestos o no. Uno
    por fila, y una fila puede llevar varios minutos seguidos: de lo de antes de arrancar dice, si acaso, de menos. La fila que se repuso
    a medias esta partida (HAL1-N1) y cada trozo guarda el motivo: todos los suyos, repuestos o no, son un hueco."""
    async with pool.acquire() as conn:
        filas = await conn.fetch(
            "SELECT exchange, symbol, min(start_ts) AS start_ts, max(end_ts) AS end_ts FROM data_gap WHERE feed = 'orderflow' "
            "AND end_ts > $1 AND strpos(detection_reason, $2) > 0 "
            "GROUP BY exchange, symbol, coalesce(recovery_metadata->'partido'->>'id', id::text) ORDER BY max(end_ts)",
            _ts(int(ahora - DIA_S)), CON_ELLA_ABIERTA)
    for f in filas:
        clave = (f["exchange"], f["symbol"])
        if clave[0] in alm.coberturas:
            cuenta = alm.numeros.setdefault(clave, Numeros(f"venue={clave[0]} moneda={clave[1]}"))
            cuenta.perdidas.append((f["start_ts"].timestamp(), f["end_ts"].timestamp(), 0))


async def dice_salto(conn: Any, alm: Almacen, venue: str, activo: str, desde: int, hasta: int, ahora: float) -> None:
    """CIN2-N10 · los huecos corrientes de los minutos cerrados [desde, hasta), en los que ahora se sabe que faltan operaciones con la
    conexion abierta, pasan a decirlo; en Deribit la puerta de 72 h los daba por calma. Si la fila junta ademas otros minutos se
    recorta: cada minuto sigue en una sola, y ninguno dice lo que no le paso. La que ya se repuso, entera o en parte, se queda como esta."""
    filas = await conn.fetch(
        "SELECT id, market, evidence_type, start_ts, end_ts FROM data_gap WHERE feed = 'orderflow' AND exchange = $1 AND symbol = $2 "
        "AND evidence_type IN ('disconnect', 'collector_outage') AND detection_source = 'app.orderflow' AND status = 'unrecoverable' "
        "AND start_ts < $4 AND end_ts > $3 AND strpos(detection_reason, $5) = 0 AND NOT recovery_metadata ? 'partido' "
        "ORDER BY evidence_type, start_ts FOR UPDATE", venue, activo, _ts(desde), _ts(hasta), CON_ELLA_ABIERTA)
    if not filas:
        return
    oidos = {int(f["ts"].timestamp()): f["segundos"] for f in await conn.fetch(
        "SELECT ts, segundos FROM orderflow_cobertura WHERE symbol = $1 AND venue = $2 AND ts >= $3 AND ts <= $4",
        activo, venue, _ts(desde), _ts(hasta))}

    def motivo(m: int) -> str:
        seg = oidos.get(m, 0)  # sin fila de cobertura no se oyo nada de el
        return alm.motivo(venue, activo, m, min(seg, alm.segundos(venue, activo, m, ahora)) if (venue, activo, m) in alm.firmes else seg)[:500]

    for f in filas:
        empieza, acaba = int(f["start_ts"].timestamp()), int(f["end_ts"].timestamp())
        a, b = max(empieza, desde), min(acaba, hasta)
        if not await DG.recorta_hueco(conn, f["id"], _ts(a if empieza < a else b), None if empieza < a else motivo(a)):
            continue
        for x, y in ((a, b if empieza < a else a), (b, acaba)):
            if x < y:
                await DG.declara_hueco(conn, "orderflow", venue, f["market"], activo, f["evidence_type"], _ts(x), _ts(y), motivo(x))


XACTO_SQL = "SELECT pg_current_xact_id()::text"


async def entro(conn: Any, xacto: str | None) -> bool:
    """CAP-9 · ¿confirmo la base la transaccion `xacto` (XACTO_SQL, leido dentro de ella) cuya respuesta se perdio? Lo dice PostgreSQL, sin
    mirar que filas hay ni de quien son. Si aun no ha acabado -la conexion se corto y su sesion sigue- no se puede ni repetir ni dar por
    escrita: lanza, y se pregunta en el intento siguiente. Un id que esta base aun no ha dado es de otra (o de esta antes de volver a una
    copia): aqui no entro."""
    if xacto is None:
        return False
    try:
        estado = await conn.fetchval("SELECT pg_xact_status($1::text::xid8)", xacto)
    except asyncpg.InvalidParameterValueError:
        return False
    if estado == "in progress":
        raise TimeoutError(f"la transaccion {xacto} que se quedo sin respuesta aun no ha acabado")
    return estado == "committed"


async def de_las_dudosas(conn: Any, dudosas: dict[tuple[str, str, int], int]) -> list[tuple[str, str, int, str, bool]]:
    """L73-R · la cinta que se quedo en un COMMIT sin respuesta: puede estar en la base o no, y no se vuelve a mandar. Sus minutos,
    ya escritos, se declaran como los que no cupieron: queue_full, el unico tipo de evidencia que dice «falta cinta» sin negar
    los 60 s, con su propio motivo. CER-1: de sus celdas solo afirma algo si el minuto de despues tambien dice 60.
    De cada uno: venue, activo, minuto, el motivo y si dice 60 s. Salio de app/orderflow.py (sus 2000 lineas), que es quien declara."""
    salen = []
    for (venue, activo, minuto), n in dudosas.items():
        entero, sigue = [bool(await conn.fetchval("SELECT segundos = 60 FROM orderflow_cobertura WHERE symbol=$1 AND ts=$2 AND venue=$3",
                                                  activo, _ts(m), venue)) for m in (minuto, minuto + 60)]
        salen.append((venue, activo, minuto, f"orderflow: {n} operaciones sin cinta o grande confirmada (COMMIT sin respuesta de la base: "
                      f"pueden estar o no){ENTERAS if entero and sigue else ''}", entero))
    return salen


def _grupos(alm: Almacen, minutos: list[int], activos: int, tope: int) -> list[list[int]]:
    """Minutos enteros, seguidos, hasta ~`tope` filas (celdas + cobertura) por grupo. Salio de app/orderflow.py con L73-R
    (sus 2000 lineas)."""
    celdas: dict[int, int] = defaultdict(int)
    for (_v, _a, m), mi in alm.minutos.items():
        celdas[m] += len(mi.celdas)
    fijas = len(alm.coberturas) * activos
    grupos: list[list[int]] = []
    filas = 0
    for m in minutos:
        n = fijas + celdas.get(m, 0)
        if grupos and filas + n <= tope:
            grupos[-1].append(m)
            filas += n
        else:
            grupos.append([m])
            filas = n
    return grupos


def _escritos(alm: Almacen, grupo: list[int], final: bool) -> None:
    """El grupo se confirmo: queda escrito lo que se MANDO (`enviada`), no lo que haya ahora en memoria. Un minuto que
    cambio mientras la base escribia queda sucio (o sin escribir, si nacio entonces) y su cierre reescribe celdas y
    cobertura juntas. El cierre (`final`) saca de la memoria los minutos confirmados hasta el primero que cambio: ese y
    los que le siguen se vuelven a cerrar en la llamada siguiente."""
    hechos = set(grupo)
    cambiados = set()
    for (_v, _a, m), mi in alm.minutos.items():
        if m not in hechos:
            continue
        if mi.enviada is None:  # nacio despues de la copia: en la base no hay nada suyo
            cambiados.add(m)
            continue
        revision, segundos = mi.enviada
        if not mi.escrito:
            mi.tardias += mi.revision - revision  # llegaron con su primera escritura ya mandada
        mi.escrito, mi.sucio, mi.segundos = True, mi.revision != revision, segundos
        if mi.sucio:
            cambiados.add(m)
    alm.proximo_primera = max(alm.proximo_primera, grupo[-1] + 60)
    if not final:
        return
    alm.proximo_final = min(cambiados, default=grupo[-1] + 60)
    hechos = {m for m in hechos if m < alm.proximo_final}
    alm.minutos = {k: v for k, v in alm.minutos.items() if k[2] not in hechos}
    alm.perdidos -= hechos
    alm.cerrados = {m for m in (alm.cerrados | set(grupo)) if m >= alm.proximo_final}
    alm.cerrados_hasta(hechos, alm.proximo_final - 120)
    for clave in [k for k in alm.rota if k[2] in hechos]:
        del alm.rota[clave]
    for clave in [k for k in alm.heredado if k[2] in hechos]:
        del alm.heredado[clave]

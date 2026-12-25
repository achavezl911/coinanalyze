"""Los segundos de cada minuto que un colector de operaciones oyo de verdad (DATOS A A2; LR10-S). Lo usan
app/ws_collector.py (contado) y app/scalp_collector.py (futuros), con la misma regla.

LO OIDO SE MIDE CON LA HORA DE LA BOLSA, no con nuestro reloj: va de la primera operacion que llega tras (re)conectar a la
ultima que se leyo antes del corte. Contado con nuestro reloj, un minuto decia 60 segundos y era corto (medido del 2026-12-15 al
12-22: 16 filas, 2.104 operaciones, 4,12 millones de USD): leyendo con retraso, el corte dejaba en el socket lo que faltaba y
empezaba «ahora»; y la vuelta contaba al abrir el socket, 27 s antes de que llegara nada.

QUE PRUEBA QUE EL CANAL VIVE. Solo una operacion, de cualquiera de las monedas de esa conexion. Binance (aggTrade, en contado y
en futuros) no manda por ese canal nada mas, y su ping es de la conexion. Bybit contesta a la suscripcion, sin hora de la
bolsa y antes de servir nada. Un pong o una foto del libro prueban la conexion o su propio canal, no el de operaciones (LR6-R).
EL SILENCIO NO ES UN CORTE: una moneda sin operaciones entre dos que llegaron por la misma conexion conserva sus 60.

Lo que va detras de lo ultimo oido aun no se ha oido, este la conexion abierta o cortada. Un minuto se escribe con 125 s de gracia:
si para entonces no ha llegado nada posterior a el, es que se lee con retraso o que el canal calla, y se escribe lo oido.

`sondea` (L73-R) dice si una conexion callada sigue viva, y `Cola` (L73-S-R) lee de ella con un plazo. Las usan app/orderflow.py,
app/libro.py y, con `mensajes`, app/scalp_collector.py y app/ws_collector.py (CAP-4): una sola de cada para todos.

EL TOTAL DE LOS DOS MERCADOS (COMB1). La fila «combined» exige que cada mercado tenga operaciones en la ventana o que se le oyera
durante toda ella: el callado cuenta como cero, y no tiene fila. Un corte, una duda o una conexion que no ha vuelto a hablar no son
silencio: sin prueba no hay total. Tampoco lo es la moneda que lleva mas de CALLADA_MONEDA_S sin operar por su conexion. Lo lleva
`Totales`, uno por tabla en los dos colectores.

`Numeros` (CIN-2) dice que operaciones faltan con la conexion abierta, donde la bolsa las numera. Lo usan app/orderflow_cobertura.py
y, para el contado y los futuros de Binance (CAP-1), `Escucha`.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
import types
from collections import Counter, deque
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine, Generator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from websockets.exceptions import ConnectionClosed, ConnectionClosedOK

LOGGER = logging.getLogger(__name__)

# Los minutos se escriben al cerrar mas una gracia de ~2 min; una hora sobra.
PODA_SEGUNDOS = 3600.0
# Una operacion con la hora de la bolsa por delante de nuestro reloj: hasta aqui se guarda, en SU minuto (los dos relojes no van
# clavados); mas alla no se sabe si el que va mal es el suyo, y se tira diciendolo. Por detras, lo de siempre.
ADELANTO_MAX_MS = 2_000
ATRASO_MAX_MS = 120_000
# Las operaciones de dos monedas de una misma conexion llegan cruzadas (0,15 s en los futuros de Binance, menos de 0,07 en los
# otros tres; medido el 2026-12-22, LR6). Haber leido una de BTC en el :00,1 no prueba que no quedara una de ETH del :59,9: a menos
# de esto del borde, el minuto de esa moneda no dice 60 salvo que lo pruebe una operacion suya.
CRUCE_S = 1.0
# COMB1. Una conexion que no dice nada de NINGUNA de sus monedas durante mas de esto no prueba que estuvieran calladas: puede ser un
# canal mudo que vuelve solo, sin que se caiga el socket. Es una duda y no un corte: no quita segundos a nadie, solo niega el cero.
# Medido en la muestra del 2026-12-14: el mayor silencio de una conexion entera en 60 min de cinta es de 6 s (contado de Bybit), y
# en 7 dias no hay un minuto en que una conexion viva no dijera nada.
CALLADA_S = 60.0
# Y lo mismo moneda a moneda: el canal de una puede morir solo, con las otras hablando por la misma conexion. Una ventana sin nada suyo
# es silencio si esa moneda se oyo por esa conexion como mucho esto antes de que la ventana acabe; mas alla, o si por esa conexion
# aun no se ha oido, no se sabe, tambien cuando luego vuelve. El mayor silencio medido de una moneda con su bolsa viva es de 35 s en
# futuros y de un minuto en contado; y el libro mudo de Binance se corta a los 300 s (scalp_collector.corta_binance_mudo).
CALLADA_MONEDA_S = 180.0
MERCADOS = ("binance", "bybit")
# Las tiradas se cuentan todas y se dicen juntas, como mucho una linea en este rato.
AVISO_CADA_S = 60.0
# L73-R · callada 5 s (el plazo de recv en escucha) se le pregunta, y si en esto no contesta esta muerta: 20 s desde lo ultimo que
# llego. Con el ping_timeout=20 de antes, entre 20 y 40.
MUERTA_S = 14.5
PLAZO_S = 5.0
PARON_S = 10.0  # L73-S: dos miradas de sondea
# CIN-2 · un salto en los numeros solo prueba una perdida si la bolsa los da de uno en uno. No se da por sabido: hasta que una racha
# de estos haya llegado sin faltar uno, los saltos se guardan y no se declara nada.
RACHA_MIN = 200
SALTOS_TOPE = 1000  # saltos sin cerrar de una moneda en memoria: son ~4 minutos; lo normal es ninguno
RENUMERA = 1_000_000  # mas de esto de golpe no son operaciones perdidas (en 60 s no cabe): la bolsa ha empezado otra cuenta
MS = 0.001  # el paso del reloj de las bolsas
DIA_S = 86_400.0
SEGUIDOS = 128  # L73 y L73-S-R: los mensajes que ya esperaban en la cola que una conexion lee seguidos sin soltar el bucle
# Pasado esto desde el final de la ventana ya no puede llegar una prueba que valga: la operacion que la da es, como mucho, de
# CALLADA_S + CRUCE_S despues, y con mas de ATRASO_MAX_MS de retraso no se guarda. Los 10 s son del volcado.
ESPERA_PRUEBA_S = CALLADA_S + CRUCE_S + ATRASO_MAX_MS / 1000 + 10.0
# L73T-N2 · una conexion que lleva PERDIDA_S trayendo solo operaciones de hace mas de ATRASO_MAX_MS, que se tiran, ya no tiene nada que
# salvar en el socket: se corta y se vuelve a abrir. Si la nueva tambien viene asi, la tarde es la bolsa y cortar no lo arregla: hasta que
# llegue una a tiempo hacen falta PERDIDA_OTRA_S.
PERDIDA_S, PERDIDA_OTRA_S = 10.0, 60.0
# CAP-5 · la primera vuelta tras el corte de una conexion que servia, y lo que tiene que haber servido la siguiente para que la suya
# tambien sea de las rapidas: si se corta antes, la espera se dobla (Reintento).
VUELTA_S, ESTABLE_S = 0.5, 10.0
# CAP-5 · el freno: aperturas de UNA conexion en 5 min. Un proceso abre como mucho tres a la misma bolsa (operaciones, libro y liquidaciones
# de Binance): son 60 entre todas, y Binance echa la direccion -que es la de todo lo demas- a las 300. Una cuenta por conexion y no una
# por bolsa: si el libro gasta la suya, las operaciones no esperan por el. Las 60 no van a partes iguales: con 20 para las operaciones, una
# racha de cortes cada 13 s las dejaba 70 s seguidos sin abrir y perdia mas que antes de CAP-5 (medido en la auditoria); con 30, no.
APERTURAS_TOPE, APERTURAS_S = 20, 300.0
APERTURAS_OPERACIONES, APERTURAS_OTRAS = 30, 15  # las de Binance: operaciones, libro y liquidaciones


class TodoTarde(TimeoutError):
    """Lo lanza `tira` dentro del bucle de la conexion. Es un TimeoutError porque los cuatro bucles de operaciones ya lo tratan como un corte
    corriente (su linea, `corte`, su espera y otra conexion), y `cierre` dice que cerramos nosotros."""


def reloj_de(ts_ms: int, antes: float) -> float:
    """L73T-N7 · la hora de la bolsa en nuestro reloj monotonico: el latido dice asi de cuando es lo ultimo que se leyo, y no hace cuanto
    que se leyo. Una fechada por delante de nuestro reloj es de ahora. `antes`: lo que decia; una mas vieja no lo atrasa."""
    atraso = time.time() - ts_ms / 1000
    suya = time.monotonic() - atraso if atraso > 0 else time.monotonic()
    return suya if suya > antes else antes


def sin_volumen(precio: object, cantidad: object) -> bool:
    """¿No quita volumen a nadie? Asi vienen en los futuros de Binance las que no son de mercado (X=NA): a precio 0."""
    try:
        return float(precio) * float(cantidad) == 0  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return False


def a_tiempo(ts_ms: int, ahora_ms: int) -> bool:
    """¿Se guarda una operacion de esa hora? Los dos bordes entran."""
    return ahora_ms - ATRASO_MAX_MS <= ts_ms <= ahora_ms + ADELANTO_MAX_MS


@dataclass
class Corte:
    """Entre la ultima operacion oida (`desde`) y la primera de la conexion siguiente (`hasta`)."""

    desde: float
    hasta: float
    antes: dict[str, float]  # moneda -> su ultima operacion en la conexion que se corto
    despues: dict[str, float] = field(default_factory=dict)  # moneda -> su primera en la nueva
    tarde: dict[str, float] = field(default_factory=dict)  # las que venian tarde ellas solas (Escucha._tarde)


class Numeros:
    """CIN-2 · los numeros que la bolsa da a las operaciones de UNA moneda, y los que no han llegado.

    El 2026-12-15 a las 06:21Z okx_swap dejo de traer BTC de 24,5 a 27,5 s con la conexion abierta y el minuto salio con 60: nadie
    miraba el numero de las operaciones. Aqui un numero que no sigue al anterior es un tramo sin oir, de la hora de la ultima que se
    tenia a la de la primera que llega despues. Si las que faltan llegan mas tarde, el tramo se cierra.

    No es un salto: la primera de una conexion (`nueva`), una repetida, una de antes, ni la cuenta que vuelve a empezar (dos seguidas,
    mas tarde que todo lo oido y con numeros mas bajos). El camino caliente no entra aqui: quien lee compara `va + juntas == numero`
    y solo si no cuadra llama a `sigue`. `juntas`: cuantas operaciones trae el mensaje (OKX junta varias y pone el numero de la
    ultima); 0 si no lo dice o si la bolsa no numera."""

    __slots__ = ("apagada", "duda", "faltan", "inicio", "larga", "nombre", "perdidas", "va")

    def __init__(self, nombre: str = "?") -> None:
        self.nombre = nombre
        self.va = 0  # el numero de la ultima; 0: no se sabe
        self.inicio = 0  # el primero de la racha de ahora
        self.larga = 0  # la racha mas larga desde que arranco el proceso
        self.duda = 0  # una mas baja y mas tarde que todas: ¿ha vuelto a empezar la cuenta?
        self.apagada = False  # no van de uno en uno: no prueban nada
        self.faltan: list[tuple[int, int, float, float, int]] = []  # [primero, ultimo] que faltan, desde, hasta, cuantas
        self.perdidas: deque[tuple[float, float, int]] = deque()  # (desde, hasta, cuantas) de las que ya no se esperan, de un dia

    def _racha(self) -> int:
        return max(self.larga, self.va - self.inicio + 1 if self.va else 0)

    def prueba(self) -> bool:
        """¿El numero de la siguiente dira si falta alguna?"""
        return self.va > 0 and not self.apagada and self._racha() >= RACHA_MIN

    def nueva(self, va: int = 0, inicio: int = 0) -> None:
        """Empieza otra cuenta, o la misma en otra conexion: lo de en medio no se juzga."""
        self.larga = self._racha()
        self.va, self.inicio, self.duda = va, inicio, 0

    def sigue(self, numero: int, juntas: int, antes: float, hora: float, guardada: bool = True) -> None:
        """La operacion `numero`, de las `hora`. `antes`: la hora de lo ultimo que se oyo de esta moneda. `guardada`: False si llega
        cuando ya no cabe en su minuto, y entonces no cierra ningun tramo."""
        if self.apagada:
            return
        if not isinstance(numero, int) or numero <= 0 or juntas <= 0:
            if self.va:
                self.nueva()
            return
        va, primero = self.va, numero - juntas + 1
        if not va or primero - va - 1 > RENUMERA:
            self.nueva(numero, primero)
        elif primero == va + 1:
            self.va = numero
        elif primero > va:
            self.nueva(numero, primero)
            self.faltan.append((va + 1, primero - 1, min(antes, hora), max(antes, hora), primero - va - 1))
            if len(self.faltan) > SALTOS_TOPE:
                self._aprieta()
        elif numero > va:
            self.va = numero
        elif not (guardada and self._llega(primero, numero, hora)) and hora > antes:
            if self.duda and primero == self.duda + 1:
                self.faltan = [(-1, -1, *x[2:]) for x in self.faltan]  # ya no se sabe cuales eran: no se cierran
                self.nueva(numero, primero)
            else:
                self.duda = numero

    def _llega(self, primero: int, ultimo: int, hora: float) -> bool:
        """Llegan tarde las de [primero, ultimo]: lo que queda sin oir es lo de antes y lo de despues de ellas."""
        if not any(ultimo >= x[0] and primero <= x[1] for x in self.faltan):
            return False
        quedan = []
        for a, b, desde, hasta, n in self.faltan:
            if ultimo < a or primero > b:
                quedan.append((a, b, desde, hasta, n))
                continue
            medio = min(max(hora, desde), hasta)
            if primero > a:
                quedan.append((a, primero - 1, desde, medio, primero - a))
            if ultimo < b:
                quedan.append((ultimo + 1, b, medio, hasta, b - ultimo))
        self.faltan = quedan
        return True

    def _aprieta(self) -> None:
        if self._racha() < RACHA_MIN:
            self.apagada = True
            self.faltan.clear()
            LOGGER.warning("numeracion_sin_uso %s: salta sin que falte nada; sus huecos con la conexion abierta no se ven", self.nombre)
            return
        (_, _, desde, x, n), (_, _, y, hasta, m) = self.faltan[:2]
        self.faltan[:2] = [(-1, -1, min(desde, y), max(x, hasta), n + m)]

    def tramos(self) -> list[tuple[float, float]]:
        """[desde, hasta) sin oir. El milisegundo de la que llega despues tambien cuenta: en el pudo haber otra."""
        return [(x[2], x[3] + MS) for x in self.faltan] if self.faltan and self._racha() >= RACHA_MIN else []

    def poda(self, antes_de: float) -> list[tuple[float, float, int]]:
        """Las que acaban antes de `antes_de` ya no se esperan: se dan por perdidas y se devuelven, para decirlas."""
        if not self.faltan:
            return []
        viejas = [x[2:] for x in self.faltan if x[3] < antes_de]
        self.faltan = [x for x in self.faltan if x[3] >= antes_de]
        if self._racha() < RACHA_MIN:
            return []
        self.perdidas.extend(viejas)
        return viejas

    def de_un_dia(self, ahora: float) -> int:
        """Cuantos tramos se han dado por perdidos en las ultimas 24 h."""
        while self.perdidas and self.perdidas[0][1] <= ahora - DIA_S:
            self.perdidas.popleft()
        return len(self.perdidas)


class Escucha:
    """Lo oido a UN venue. Sin estrenar (nadie ha llamado a `corte`) no dice nada: `cortes()` sale vacio."""

    def __init__(self, venue: str = "?") -> None:
        self.venue = venue
        self._viva = False
        self._rota = False  # no se oye: ni desde el arranque, ni desde el ultimo corte
        self._hasta = -math.inf  # hora de la bolsa de lo ultimo que se oyo
        self._suyas: dict[str, float] = {}  # moneda -> su ultima operacion en esta conexion
        self._cortes: list[Corte] = []
        self._mudas: list[tuple[float, float]] = []  # ratos de mas de CALLADA_S sin una operacion de nadie, sin corte
        self._solas: list[tuple[str, float, float]] = []  # (moneda, desde que paso de CALLADA_MONEDA_S, su vuelta), sin corte
        # L73T-N5: moneda -> la hora de su ultima leida, si entonces iba mas de CRUCE_S por detras de lo ultimo oido por su conexion. Llega
        # tarde ella sola, y que hablen las otras no prueba que callara. Contra la conexion y no contra nuestro reloj: con la bolsa entera
        # tarde, lo que se oye a una sigue probando el silencio de otra.
        self._tarde: dict[str, float] = {}
        self._tirados: dict[str | None, deque[list[float]]] = {}  # moneda -> [primera, ultima] tiradas sin nada bueno en medio
        self._seguidas: set[str] = set()  # monedas cuya ultima operacion se tiro
        self._numeros: dict[str, Numeros] = {}  # CIN-2: solo de las monedas que la bolsa numera de una en una
        self._mensaje: float | None = None  # reloj monotonico del ultimo mensaje, sea el que sea
        self.tiradas: Counter[str] = Counter()  # motivo -> cuantas, desde que arranco el proceso
        self._por_decir: Counter[str] = Counter()  # "BTC 06:27" -> cuantas, desde la ultima linea
        self._dicho = -math.inf
        self._todo_tarde: tuple[float, float] | None = None  # (reloj monotonico, retraso) de la primera atrasada sin ninguna a tiempo detras
        self._cortada = False  # se corto por eso, y desde entonces no ha llegado ninguna a tiempo

    def mensaje(self) -> None:
        """Ha llegado algo. No cuenta como oir: es para decir en el corte cuanto llevaba callado."""
        self._mensaje = time.monotonic()

    def corte(self) -> None:
        """No se oye: antes de la primera conexion, al caerse, y al parar. Un reintento fallido no cambia nada."""
        self._viva = self._rota = True
        self._todo_tarde = None
        self._dice(True)

    def oye(self, moneda: str, ts_ms: int, numero: object = None) -> bool:
        """Una operacion que YA esta en su minuto. True si es la primera desde el arranque o desde el corte. `numero`: el que le da la
        bolsa, si los da de uno en uno (numera); lo que no sea un numero dice que esta vez no lo trajo.

        Una bolsa puede repetir al volver operaciones de antes del corte. No prueban que se oiga nada de despues: el corte sigue abierto
        hasta la primera mas nueva que todo lo oido, y cada moneda se da por oida en la conexion nueva con la suya."""
        if not self._viva:
            return False
        if numero is not None:
            cuenta = self._numeros.get(moneda)
            if cuenta is None or cuenta.va + 1 != numero or cuenta.faltan:
                self.numera(moneda, numero, ts_ms, True)
            else:  # lo de siempre: sigue a la de antes
                cuenta.va = numero  # type: ignore[assignment]
        hora = ts_ms / 1000
        vuelve = self._rota
        if vuelve:
            if hora <= self._hasta:
                return self._repite(moneda)
            self._cortes = [c for c in self._cortes if c.hasta > hora - PODA_SEGUNDOS]
            self._cortes.append(Corte(self._hasta, hora, self._suyas, tarde=self._tarde))
            self._suyas, self._tarde, self._rota = {}, {}, False
        elif hora - self._hasta > CALLADA_S:
            self._mudas = [m for m in self._mudas if m[1] > hora - PODA_SEGUNDOS]
            self._mudas.append((self._hasta, hora))
        suya = self._suyas.get(moneda)
        if suya is None:
            if hora <= self._cortes[-1].desde:
                return self._repite(moneda)
            self._cortes[-1].despues[moneda] = hora
        elif hora - suya > CALLADA_MONEDA_S:
            self._solas = [s for s in self._solas if s[2] > hora - PODA_SEGUNDOS]
            self._solas.append((moneda, suya + CALLADA_MONEDA_S, hora))
        if suya is None or hora > suya:
            self._suyas[moneda] = hora
            if self._hasta - hora > CRUCE_S:
                self._tarde[moneda] = hora
            elif self._tarde:
                self._tarde.pop(moneda, None)
        if hora > self._hasta:
            self._hasta = hora
        if self._todo_tarde is not None or self._cortada:
            self._todo_tarde, self._cortada = None, False
        if self._seguidas:
            self._seguidas.discard(moneda)
        if self._por_decir:
            self._dice()
        return vuelve

    def _repite(self, moneda: str) -> bool:
        """Una guardada de antes del corte: ni lo cierra ni es la primera de su moneda en la conexion nueva."""
        if self._todo_tarde is not None or self._cortada:  # se guarda: esta conexion no trae solo lo que se tira (L73T-N2)
            self._todo_tarde, self._cortada = None, False
        self._seguidas.discard(moneda)
        if self._por_decir:
            self._dice()
        return False

    def numera(self, moneda: str, numero: object, ts_ms: object, guardada: bool) -> None:
        """CIN-2 · el numero que la bolsa da a esta operacion; la que se tira tambien gasta el suyo. Si faltan las de en medio, sus
        segundos no cuentan, y a los 2 min -cuando ya no se guardarian si llegaran- se dice con las tiradas, que es la linea que K52
        lee. Solo para quien numera cada moneda de uno en uno: aggTrade de Binance (contado y futuros; `guardada` es True en la que no
        trae volumen: no falta nada suyo) y BTC en el contado de Bybit. El trade lineal de Bybit solo trae un uuid."""
        if not self._viva:
            return
        ahora = time.time()
        try:
            n, hora = int(numero), int(ts_ms) / 1000  # type: ignore[call-overload]
        except (TypeError, ValueError, OverflowError):
            n, hora = 0, ahora
        cuenta, antes = self._numeros.get(moneda), self._suyas.get(moneda)
        if cuenta is None:
            cuenta = self._numeros[moneda] = Numeros(f"venue={self.venue} moneda={moneda}")
        if self._rota or antes is None:
            cuenta.nueva()
            antes = hora
        cuenta.sigue(n, 1, antes, hora if abs(hora - ahora) < PODA_SEGUNDOS else ahora, guardada)
        if cuenta.faltan:
            cuenta.de_un_dia(ahora)
            for desde, hasta, faltan in cuenta.poda(ahora - ATRASO_MAX_MS / 1000):
                self.tiradas["saltada"] += faltan
                for minuto in range(int(max(desde, hasta - PODA_SEGUNDOS)) // 60 * 60, int(hasta) + 1, 60):
                    self._por_decir[f"{moneda} {datetime.fromtimestamp(minuto, UTC):%H:%M} saltada"] += faltan

    def tira(self, moneda: str | None, precio: object, cantidad: object, ts_ms: object) -> None:
        """Una operacion que no se guarda: se cuenta, se dice y su minuto deja de estar entero. `moneda` None: de cual era no se
        sabe, y cuenta para todas. Sin precio o sin cantidad (0) no quita volumen a nadie: asi vienen en los futuros de Binance
        las que no son de mercado. Lanza TodoTarde si la conexion ya no trae nada que se guarde."""
        ahora = time.time()
        if sin_volumen(precio, cantidad):
            return
        try:
            hora = int(ts_ms) / 1000  # type: ignore[call-overload]
        except (TypeError, ValueError, OverflowError):
            hora = math.nan
        motivo = ("sin_hora" if math.isnan(hora) else "adelantada" if hora > ahora + ADELANTO_MAX_MS / 1000
                  else "atrasada" if hora < ahora - ATRASO_MAX_MS / 1000 else "ilegible")
        creible = abs(hora - ahora) < PODA_SEGUNDOS
        if not creible:
            hora = ahora  # una fecha de otro dia no dice que minuto se queda corto: es el que se esta leyendo
        self.tiradas[motivo] += 1
        self._por_decir[f"{moneda or 'todas'} {datetime.fromtimestamp(hora, UTC):%H:%M} {motivo}"] += 1
        tramos = self._tirados.setdefault(moneda, deque())
        if moneda in self._seguidas and creible and tramos[-1][0] <= hora:
            tramos[-1][1] = max(tramos[-1][1], hora)
        else:
            while tramos and tramos[0][1] < ahora - PODA_SEGUNDOS:
                tramos.popleft()
            # Una suelta no quita segundos: marca su minuto. La segunda del mismo segundo no marca nada nuevo y ocupa el sitio de la
            # primera: con todas las fechas imposibles, una entrada por segundo y no por operacion.
            if tramos and tramos[-1][0] == tramos[-1][1] and int(tramos[-1][0]) == int(hora):
                tramos.pop()
            tramos.append([hora, hora])
            if moneda is not None and creible:
                self._seguidas.add(moneda)
        self._dice()
        if motivo == "atrasada" and creible:  # una fecha de otro dia no dice que la conexion vaya tarde
            if moneda is not None and self._hasta - (suya := max(hora, self._suyas.get(moneda, hora))) > CRUCE_S:
                self._tarde[moneda] = suya
            self._mira_si_corta(ahora - hora)

    def _mira_si_corta(self, retraso: float) -> None:
        ahora, plazo = time.monotonic(), PERDIDA_OTRA_S if self._cortada else PERDIDA_S
        # si el retraso baja se esta poniendo al dia, y lo que queda en el socket aun se guardara: la cuenta empieza en cada segundo ganado
        if self._todo_tarde is None or retraso <= self._todo_tarde[1] - 1:
            self._todo_tarde = ahora, retraso
        elif ahora - self._todo_tarde[0] >= plazo:
            self._todo_tarde, self._cortada = None, True
            raise TodoTarde(f"{plazo:.0f} s trayendo solo operaciones de hace mas de {ATRASO_MAX_MS // 1000} s")

    def _dice(self, ya: bool = False) -> None:
        ahora = time.monotonic()
        if not self._por_decir or not (ya or ahora - self._dicho >= AVISO_CADA_S):
            return
        LOGGER.warning(
            "operaciones_tiradas venue=%s n=%d minutos=[%s]%s desde_el_arranque=%s", self.venue, sum(self._por_decir.values()),
            ", ".join(f"{k} x{n}" for k, n in list(self._por_decir.items())[:12]),
            f" y {len(self._por_decir) - 12} mas" if len(self._por_decir) > 12 else "", dict(self.tiradas),
        )
        self._por_decir.clear()
        self._dicho = ahora

    def cortes(self, moneda: str | None = None) -> tuple[tuple[float, float | None], ...]:
        """Los tramos [desde, hasta] sin oir; el ultimo, abierto (None), es lo que va detras de lo ultimo oido.

        Los segundos se cuentan con lo que se oyo a la conexion. Con `moneda` van ademas, sin duracion, los puntos hasta donde llega
        la prueba de ESA moneda (CRUCE_S): no quitan segundos, pero el minuto en que caen no puede decir 60. Sin ella, lo tirado de todas."""
        if not self._viva:
            return ()
        tramos: list[tuple[float, float | None]] = []
        for c in self._cortes:
            tramos.append((c.desde, c.hasta))
            if moneda is not None:
                tramos += self._borde(moneda, c.desde, c.antes)
                suya = min(c.despues.get(moneda, math.inf), c.hasta + CRUCE_S)
                tramos.append((suya, suya))
        tramos.append((self._hasta, None))
        if moneda is not None:
            tramos += self._borde(moneda, self._hasta, self._suyas)
        for de, tirados in self._tirados.items():
            if moneda is None or de is None or de == moneda:
                tramos += [(a, b) for a, b in tirados]
        for de, cuenta in self._numeros.items():
            if moneda is None or de == moneda:
                tramos += cuenta.tramos()
                tramos += [(a, b + MS) for a, b, _ in cuenta.perdidas if b > self._hasta - PODA_SEGUNDOS]
        return tuple(tramos)

    def dudas(self, moneda: str) -> tuple[tuple[float, float | None], ...]:
        """Lo que impide decir que esa moneda estaba callada: sus cortes, lo que va detras de lo ultimo oido, los ratos en que no
        hablo nadie y los que ella lleva de mas sin hablar (`_sin_voz`). Vacio solo si no hay Escucha en marcha, y entonces tampoco hay
        prueba (`se_oyo_entero`)."""
        return (*self.cortes(moneda), *self._mudas, *self._sin_voz(moneda)) if self._viva else ()

    def _sin_voz(self, moneda: str) -> list[tuple[float, float | None]]:
        """Los tramos en que el silencio de esa moneda no se cree: pasados CALLADA_MONEDA_S de lo ultimo suyo -si la bolsa la numera, detras
        mismo de lo ultimo suyo: que no falta ninguna lo dice el numero de la siguiente (CIN2-N5)-, y desde cada corte hasta lo primero suyo
        por la conexion nueva. Acaban cuando vuelve a operar, o en el corte siguiente: tras el
        ya no hay siguiente que valga, y la numerada se queda con la duda (CAP1-N3). La que venia tarde cuando se corto (L73T-N5) dejo en
        el socket lo que le faltaba: su duda acaba en el corte, y que luego vuelva no la quita."""
        tramos: list[tuple[float, float | None]] = [(a, b) for m, a, b in self._solas if m == moneda]
        cuenta = self._numeros.get(moneda)
        se_cree = 0.0 if cuenta is not None and cuenta.prueba() else CALLADA_MONEDA_S
        for i, c in enumerate(self._cortes):
            if moneda in c.antes:
                tramos.append((c.antes[moneda] + se_cree, c.desde))
            if moneda in c.tarde:
                tramos.append((c.tarde[moneda], c.desde))
            tramos.append((c.desde, c.despues.get(moneda, self._cortes[i + 1].desde if i + 1 < len(self._cortes) else None)))
        if moneda in self._suyas:
            tramos.append((self._suyas[moneda] + se_cree, None))
        if moneda in self._tarde:
            tramos.append((self._tarde[moneda], None))
        return tramos

    @staticmethod
    def _borde(moneda: str, hasta: float, suyas: dict[str, float]) -> list[tuple[float, float | None]]:
        suya = max(suyas.get(moneda, -math.inf), hasta - CRUCE_S)
        return [(suya, suya)]

    def cierre(self, error: BaseException | None = None, ws: Any = None) -> str:
        """Lo que va detras de «code=» en la linea del corte (K85 busca ese «code=» en el formato): el codigo, quien cerro, el motivo
        y cuanto llevaba sin llegar nada. Sin `error`: `ws` se cerro en orden, que `async for` se calla."""
        if error is None:
            error = getattr(getattr(ws, "protocol", None), "close_exc", None)
        codigo: object = "-"
        quien, motivo = "nosotros", "" if error is None else str(error)
        if isinstance(error, ConnectionClosed):
            primera = error.rcvd if error.rcvd is not None and error.rcvd_then_sent is not False else error.sent
            codigo, motivo = (1006, "sin trama de cierre") if primera is None else (int(primera.code), primera.reason)
            quien = "red" if primera is None else "bolsa" if primera is error.rcvd else "nosotros"
        elif isinstance(error, TimeoutError) and getattr(error, "errno", None) is None:
            motivo = motivo or "plazo agotado"
        elif isinstance(error, OSError):
            quien, codigo = "red", error.errno if error.errno is not None else "-"
        callado = "nunca" if self._mensaje is None else f"{time.monotonic() - self._mensaje:.1f}s"
        return f"{codigo} cerro={quien} motivo={motivo[:160]!r} sin_mensajes={callado}"


def se_oyo_entero(desde: float, hasta: float, dudas) -> bool:
    """¿Se oyo todo [desde, hasta)? Con los `dudas` de una Escucha: sin ellas no se sabe nada, y es que no. Los dos bordes, como en
    `segundos_cubiertos`: un corte que acaba justo donde empieza la ventana la toca; lo ultimo oido justo donde acaba, no."""
    return bool(dudas) and not any(a < hasta and (b is None or b >= desde) for a, b in dudas)


Callados = dict[tuple[str, int], list[str]]  # (symbol, ts) -> los mercados que en esa ventana cuentan como cero


class Totales:
    """Que mercado cuenta como cero en el total de cada ventana de una tabla, de 5 s o de 1 min (COMB1).

    El callado no tiene fila ni sitio en la memoria del colector. Su prueba llega con la siguiente operacion de su conexion, que puede
    ser despues del volcado: la ventana espera aqui (`_esperan`) y su total se escribe entonces, igual que si hubiera llegado a tiempo.
    `fuera`: una operacion que SI se leyo y no tiene fila (tarde para el tiempo real, o soltada por el tope). Ese mercado no estaba
    callado: su ventana no tiene total mientras no tenga fila.
    `fue_cero`: su cero ya esta en el total, o se esta escribiendo. Si despues llega una suya, por tarde que sea, el cero era falso: la ventana saca su
    fila y el total se rehace (CAP-1)."""

    def __init__(self, paso: int) -> None:
        self.paso = paso
        self._esperan: Callados = {}  # los mercados sin operaciones y todavia sin prueba
        self._fuera: set[tuple[str, str, int]] = set()
        self._ceros: set[tuple[str, str, int]] = set()

    def fue_cero(self, clave: tuple[str, str, int]) -> bool:
        return clave in self._ceros

    def fuera(self, clave: tuple[str, str, int]) -> None:
        self._fuera.add(clave)

    @property
    def espera(self) -> bool:
        return bool(self._esperan)

    def callados(self, fotos, memoria, escuchas: dict[str, Escucha]) -> Callados:
        """De lo que se vuelca ahora (`fotos`) y de lo que esperaba, las ventanas que ya tienen su prueba. `memoria` son las claves
        (symbol, mercado, ts) con operaciones en este instante. De una ventana sin prueba no se dice nada: si la base tiene las dos
        filas se suma, como siempre, y si no, no."""
        ahora = time.time()
        self._fuera = {k for k in self._fuera if k[2] > ahora - PODA_SEGUNDOS}
        if self._ceros:  # solo mientras pueda llegarles una que se guarde
            self._ceros = {k for k in self._ceros if k[2] + self.paso >= ahora - ATRASO_MAX_MS / 1000 - self.paso}
        dudas: dict[tuple[str, str], tuple] = {}
        salen: Callados = {}
        for clave in {(symbol, ts) for (symbol, _, ts), _ in fotos} | self._esperan.keys():
            symbol, ts = clave
            # el que faltaba y acaba de operar deja de faltar: su ventana la suma su propio volcado
            faltan = [m for m in self._esperan.get(clave, MERCADOS) if (symbol, m, ts) not in memoria]
            for mercado in faltan:
                if (mercado, symbol) not in dudas:
                    dudas[mercado, symbol] = escuchas[mercado].dudas(symbol) if mercado in escuchas else ()
                if (symbol, mercado, ts) not in self._fuera and se_oyo_entero(ts, ts + self.paso, dudas[mercado, symbol]):
                    salen.setdefault(clave, []).append(mercado)
            if faltan and ts + self.paso > ahora - ESPERA_PRUEBA_S:
                self._esperan[clave] = faltan
            else:
                self._esperan.pop(clave, None)
        # al decirlo y no al confirmarlo la base: mientras ella escribe puede llegar una suya, y ser la ultima
        self._ceros.update((symbol, m, ts) for (symbol, ts), mercados in salen.items() for m in mercados)
        return salen

    def sumadas(self, callados: Callados) -> None:
        """La base confirmo esos totales: dejan de esperar."""
        for clave in callados:
            self._esperan.pop(clave, None)


def segundos_sin_oir(desde: float, hasta: float, cortes) -> float:
    """Cuanto de [desde, hasta) cae dentro de algun corte. Dos cortes que se pisan se cuentan una vez."""
    total, visto = 0.0, desde
    for inicio, vuelta in sorted(cortes, key=lambda c: c[0]):
        a = max(visto, inicio)
        b = hasta if vuelta is None else min(hasta, vuelta)
        if b > a:
            total += b - a
            visto = b
    return total


def segundos_cubiertos(ts: int, arranque: float, fin: float | None = None, cortes=()) -> int:
    """Los segundos enteros que se oyeron del minuto que empieza en `ts`, siempre por debajo: 60 es solo para el minuto que no toca
    ningun corte, por corto que sea.

    `arranque` y `fin` son de nuestro reloj, y solo valen mientras no haya nada mejor: una Escucha en marcha trae el arranque (un
    corte desde siempre) y el final (el tramo abierto) en la hora de la bolsa. El borde de un corte cuenta como corte: en el mismo
    milisegundo de la ultima oida, o de la primera, pudo haber otra."""
    if any(a == -math.inf for a, _ in cortes):
        arranque = ts
    if any(b is None for _, b in cortes):
        fin = None
    desde = max(ts, arranque)
    hasta = ts + 60 if fin is None else min(ts + 60, fin)
    # el arranque y la parada, al milisegundo, que es el paso de la bolsa; los cortes, sin holgura
    if desde - ts < 0.001 and ts + 60 - hasta < 0.001 and not any(a < ts + 60 and (b is None or b >= ts) for a, b in cortes):
        return 60
    # al milisegundo: la resta de dos horas de hoy en coma flotante baila en el septimo decimal
    return max(0, min(59, math.floor(round(hasta - desde - segundos_sin_oir(desde, hasta, cortes), 3))))


async def sondea(ws: Any, sonda: tuple[Awaitable[float], float, float] | None) -> tuple[Awaitable[float], float, float]:
    """L73-R · ¿sigue viva una conexion de la que no queda nada por leer? `sonda`: el ping sin contestar, desde cuando se espera su
    pong y cuando se miro por ultima vez (None si desde entonces llego algo). websockets no puede juzgarlo: su pong espera en el
    socket detras de lo que aun no se ha leido, y con mas de 20 s de retraso en plena rafaga colgaba el mismo (1011) y tiraba lo
    que quedaba dentro. Aqui la cola esta vacia: si el pong no llega es que nadie contesta. La conexion se corta sin despedida y
    el siguiente recv() lo dice.
    L73-S · se mira cada 5 s como mucho. Si han pasado mas de PARON_S, el parado era este proceso: lo que llego entretanto sigue
    en el socket, tal vez con el pong detras, y la espera empieza de nuevo."""
    ahora = asyncio.get_running_loop().time()
    if sonda is None or sonda[0].done():  # type: ignore[attr-defined]
        return await ws.ping(), ahora, ahora
    pong, desde, visto = sonda
    if ahora - visto > PARON_S:
        desde = ahora
    if ahora - desde >= MUERTA_S:
        ws.transport.abort()
    return pong, desde, ahora


@types.coroutine
def _sigue(lee: Coroutine[Any, Any, Any], espera: Any) -> Generator[Any, Any, Any]:
    """El resto de `await lee`, que ya dio su primer paso y se quedo esperando a `espera`. Lo que le llegue a quien espera (la
    cancelacion, el plazo) le llega a `lee`, que es quien sabe no perder el mensaje."""
    while True:
        try:
            try:
                dado = yield espera
            except BaseException as exc:  # noqa: BLE001 - no se queda aqui: va a `lee`, y sale de el
                espera = lee.throw(exc)
            else:
                espera = lee.send(dado)
        except StopIteration as acaba:
            return acaba.value


class Cola:
    """L73-S-R · `await asyncio.wait_for(ws.recv(), plazo)`, que no paga el plazo si el mensaje ya habia llegado: poner y quitar un
    temporizador son unos 5 us por mensaje, y en una rafaga casi todos estan ya en la cola. El primer paso de recv() se da a mano:
    si acaba en el, el mensaje estaba; si no, sigue por donde iba, ya con su plazo. No se mira cuantos hay dentro de websockets: la
    mitad de un mensaje tambien es algo, y su otra mitad puede no llegar nunca.
    Con mensajes en la cola recv() no suelta el bucle: a los SEGUIDOS sin esperar por nada, se suelta una vez, y pasan las demas
    bolsas, el escritor, el pulso del guardian y la cancelacion. Una por conexion."""

    __slots__ = ("seguidos", "ws")

    def __init__(self, ws: Any) -> None:
        self.ws, self.seguidos = ws, 0

    async def recibe(self, plazo: float) -> str | bytes:
        if self.seguidos == SEGUIDOS:
            self.seguidos = 0
            await asyncio.sleep(0)  # antes de tener el siguiente en la mano: si aqui se cancela, no se pierde ninguno
        lee = self.ws.recv()
        try:
            espera = lee.send(None)
        except StopIteration as acaba:
            self.seguidos += 1
            return acaba.value
        self.seguidos = 0
        async with asyncio.timeout(plazo):
            return await _sigue(lee, espera)


async def mensajes(ws: Any, callada: float | None = None, parada: Callable[[], bool] | None = None) -> AsyncIterator[str | bytes]:
    """L73-S · `async for raw in ws` con la conexion vigilada por `sondea` en vez de por el plazo del pong. Acaba o lanza lo mismo:
    si la bolsa cierra bien se acaba; si no, sale su ConnectionClosedError.
    `callada` (CAP-4): los segundos sin un solo mensaje tras los que se da por mudo el canal, conteste o no la conexion: TimeoutError, que
    los bucles ya tratan como un corte. Se cuentan esperas acabadas y no reloj: un paron de este proceso no es silencio de la bolsa.
    `parada` (CAP-5): si dice que la bolsa entera esta callada, y no solo este canal, esa espera no cuenta."""
    sonda, cola, esperas = None, Cola(ws), 0
    while True:
        try:
            try:
                raw, sonda, esperas = await cola.recibe(PLAZO_S), None, 0
            except TimeoutError:
                esperas = 0 if parada is not None and parada() else esperas + 1
                if callada is not None and esperas * PLAZO_S >= callada:
                    raise
                sonda = await sondea(ws, sonda)
                continue
        except ConnectionClosedOK:
            return
        yield raw


class Reintento:
    """CAP-5 · cuanto espera un bucle entre un corte y la conexion siguiente. Uno por conexion.

    El corte de la que estaba sirviendo se paga en operaciones: 5 s de espera mas la apertura, en lo mas movido del dia, eran el 8-10 % del
    volumen de una hora (2026-12-24). Tras el se vuelve a VUELTA_S; si tampoco sale, se dobla hasta `tope`. La que nunca sirvio empieza en
    `primera`, como siempre. Una bolsa que corta nada mas servir no gana la vuelta rapida cada vez (ESTABLE_S): se dobla hasta `primera`, que
    es lo que se esperaba antes. Y ninguna cuenta pasa de `aperturas` en APERTURAS_S: la que tocaria antes espera a que caduque la mas vieja.
    La que abrio, aguanto ESTABLE_S y no trajo nada vuelve tambien a VUELTA_S: nadie la ha echado, la cerramos nosotros por callada. Doblando,
    la bolsa que vuelve de un paron nos pillaba hasta 60 s sin conexion, con lo primero que se opera."""

    __slots__ = ("_abiertas", "_conecta", "_desde", "_espera", "_rapida", "primera", "siguiente", "tope")

    def __init__(self, primera: float, tope: float, aperturas: int = APERTURAS_TOPE) -> None:
        self.primera, self.tope = primera, tope
        self.siguiente = primera
        self._abiertas: deque[float] = deque(maxlen=aperturas)  # reloj monotonico de cada apertura
        self._conecta: float | None = None  # cuando se abrio esta, si se abrio
        self._desde: float | None = None  # el primer mensaje de esta conexion
        self._espera: float | None = None  # la del corte de ahora, ya decidida
        self._rapida = False  # la ultima vuelta rapida aun no ha dado una conexion que dure

    def abre(self) -> None:
        """Justo antes de abrir."""
        self._abiertas.append(time.monotonic())
        self._conecta = self._desde = self._espera = None

    def conecta(self) -> None:
        """Abierta, aunque todavia no haya traido nada."""
        self._conecta = time.monotonic()

    def llega(self) -> None:
        """Un mensaje: esta conexion sirve."""
        if self._desde is None:
            self._desde = time.monotonic()

    def espera(self) -> float:
        """Los segundos hasta la apertura siguiente. Preguntarlo dos veces en el mismo corte da lo mismo: uno lo dice y otro lo duerme."""
        if self._espera is None:
            ahora = time.monotonic()
            if self._desde is not None:
                if not self._rapida or ahora - self._desde >= ESTABLE_S:
                    self.siguiente, self._rapida = VUELTA_S, True
                self.siguiente = min(self.siguiente, self.primera)
            elif self._conecta is not None and ahora - self._conecta >= ESTABLE_S:
                self.siguiente, self._rapida = VUELTA_S, True
            self._espera, self.siguiente = self.siguiente, min(self.siguiente * 2, self.tope)
            if len(self._abiertas) == self._abiertas.maxlen:
                self._espera = max(self._espera, self._abiertas[0] + APERTURAS_S - ahora)
        return self._espera


def hora_del_libro(ts_ms: int, reception_ms: int) -> int | None:
    """La hora con que se guarda una foto o una diferencia del libro. CAB-2 (L73T-N3): su reloj puede ir por delante del nuestro lo mismo que
    el de las operaciones (ADELANTO_MAX_MS); se guarda con la nuestra, porque nada se conocio despues de llegar. None: no vale."""
    if ts_ms <= 0 or ts_ms > reception_ms + ADELANTO_MAX_MS:
        return None
    return min(ts_ms, reception_ms)

"""OF-4a · EL DATO DEL LIBRO (campana 144): `python -m app.libro`.

El libro de ordenes de nueve mercados -spot y perpetuos de Binance, Bybit y OKX, Coinbase spot, Bitget USDT y Deribit-
para BTC, ETH y SOL, reconstruido en local con la NUMERACION de cada venue, y guardado de dos formas:

  libro_foto       cada FOTO_S segundos (rejilla UTC), por venue y activo con libro VALIDO: la mejor compra y la mejor
                   venta EXACTAS, la hora del venue del ultimo cambio aplicado y las cantidades (en unidades del activo)
                   por nivel al paso de agregacion PASOS, desde el mejor nivel hacia fuera, hasta BANDA niveles por lado
                   o hasta el ALCANCE del libro, lo que llegue antes. Nunca cada cambio.
  libro_cobertura  por minuto, venue y activo: segundos con libro valido y al dia, fotos, saltos de numeracion,
                   resincronizaciones y reconexiones. Un minuto con menos de 60 s se declara en data_gap y nunca se
                   rellena.

Y lo publica EN VIVO por NOTIFY (canal CANAL) para que la API lo sirva por websocket: la escalera de cada libro valido
al paso base de OF-1, hasta RELEVO_NIVELES niveles por lado, como mucho cada RELEVO_S.

Lo que se anade y se quita del libro a menos de 10 pb del precio entre foto y foto, por minuto, lo cuenta LadoContado y lo
escribe app/libro_reposicion.py (L67).

UN LIBRO ES VALIDO cuando esta sincronizado con su numeracion (foto + diferencias, sin un salto desde entonces), su
conexion entrega y no esta cruzado. Un salto, un libro cruzado o un libro que se sale de su alcance lo INVALIDAN: deja
de fotografiarse y de publicarse, ese tiempo no cuenta como cobertura y se resincroniza (foto REST nueva en Binance,
suscribirse otra vez en los demas, reconectar en Coinbase, cuya numeracion es de la conexion). Si la foto no llega, se
vuelve a pedir con espera creciente, y el que sigue sin libro pasado ATASCO_S con su conexion entregando la hace empezar
de nuevo (LG1). Un libro valido que va mas de LIBRO_TARDE_S por detras de la bolsa se sigue fotografiando, con su hora, pero ese
tiempo tampoco cuenta como cobertura (L73-T). Las reglas de cada venue se midieron el 2026-10-17 sobre 5 min de los nueve flujos (entregas/<sello>-libro-dato.md, P1).

EL ALCANCE de un lado es hasta donde el libro se conoce de verdad. En los que el venue mantiene por websocket (los N
mejores niveles, o el libro entero) es su nivel mas profundo. En Binance, que da una foto REST y diferencias de TODO el
libro, es el nivel mas profundo de la FOTO, fijo en precio: mas alla solo se conocerian los niveles que hayan cambiado,
asi que las diferencias de fuera se ignoran. Una foto REST nueva lo vuelve a centrar sin dejar de servir el libro viejo.
Un nivel que el alcance corta por la mitad no se guarda: nunca un nivel a medio conocer.

EL NIVEL es el borde INFERIOR, floor(precio / paso) * paso en Decimal, como en OF-1 (app/orderflow.py: nivel_de).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import random
import signal
import time
from bisect import bisect_left, bisect_right, insort
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import asyncpg
import httpx
from websockets.asyncio.client import connect

from app import conexiones
from app import respuestas_venue as RV
from app.config import get_settings
from app.datos import data_gap as DG
from app.db import (
    ServiceOwnership,
    ServiceOwnershipLost,
    acquire_service_lock,
    create_pool,
    fenced_transaction,
    heartbeat_owned,
    monitor_service_lock,
    wait_for_stop_or_lock_loss,
)
from app.escucha import Cola, sondea
from app.guardian import Guardian, base_contesta
from app.logging_setup import configure_logging
from app.orderflow import ADIOS_S, Cobertura, nivel_de
from app.orderflow_cobertura import XACTO_SQL, entro
from app.partitioning import apply_temporal_retention

LOGGER = logging.getLogger(__name__)
SERVICIO = "libro"
CANAL = "libro"  # NOTIFY: el relevo en vivo hacia la API
ACTIVOS = ("BTC", "ETH", "SOL")

# P2 (campana 144): lo decide lo que ocupa una foto medida contra los flujos reales. Ver la entrega.
FOTO_S = 5  # una foto por venue y activo cada FOTO_S segundos, en la rejilla UTC
PASOS = {"BTC": Decimal("10"), "ETH": Decimal("0.5"), "SOL": Decimal("0.02")}  # multiplos del paso base de OF-1
BANDA = {"BTC": 80, "ETH": 50, "SOL": 50}  # niveles por lado, como mucho: ~ +-1 % del precio del 2026-10-17

RELEVO_S = 0.25
RELEVO_NIVELES = 100  # por lado, al paso BASE de OF-1
CARGA_MAX = 7900  # bytes de un NOTIFY: el tope de postgres es 8000
SILENCIO_S = 30.0  # la conexion que no entrega ni un mensaje en esto se da por muerta
# LG1 · un corte empieza en el ULTIMO mensaje recibido, no cuando se detecta. Un minuto que acabo sin que la conexion de un
# libro valido haya entregado nada despues no se sabe si esta entero: espera a que entregue o a que se de por muerta (los
# SILENCIO_S, 1 s de lectura y hasta 5 s de cierre, con holgura) y se escribe una vez, ya con su cuenta buena.
ESPERA_CORTE_S = SILENCIO_S + 15.0
# LG1 · EL LIBRO ATASCADO. Un libro sin foto se vuelve a suscribir a los RESUSCRIBE_S de la vez anterior, y el doble cada
# vez (0, 5, 15, 35 s...): Coinbase admite unos 8 mensajes de golpe y contesta «rate limit exceeded» a los demas, sin
# numero de secuencia (medido el 2026-12-22: 18 mensajes seguidos, 10 rechazados). Si lo ultimo que acepto era la baja, el
# activo se queda sin libro con la conexion viva: el 2026-12-17/18, ETH estuvo asi 7 h.
RESUSCRIBE_S = 5.0
# Pasado ATASCO_S sin libro con la conexion entregando, se reconecta. La espera se dobla en cada reconexion, hasta
# ATASCO_MAX_S: una averia del venue de 2,5 h son 8 reconexiones y no 150. Vuelve a ATASCO_S cuando los libros del venue
# han aguantado sanos tanto como la espera a la que se llego.
ATASCO_S, ATASCO_MAX_S = 60.0, 1800.0
CIERRE_S = 2.0  # un minuto se escribe (fotos + cobertura + huecos, juntos) a los CIERRE_S de cerrarse
# L73-T · un libro que va mas de esto por detras de la bolsa no cubre ese segundo: es el tope con el que el scalp tira su depth10
# (BINANCE_BOOK_MAX_EVENT_LAG_SECONDS). RANCIA_S (75 s, app/libro_honda.py) es otra cosa: la edad a la que deja de servirse una foto
# REST que se pide cada 30 s (HONDA_S). Aqui no se mide edad sino lo que tardo en leerse cada cambio.
LIBRO_TARDE_S = 10.0
RETRASO_MAX_S = 1.0  # el fotografo que despierta mas tarde que esto no fotografia: ese tiempo no se cubre
# CAP-9: un paso atras del reloj de hasta esto deja como mucho una foto de FOTO_S sin su sitio: se espera y no se dice. De ahi en
# adelante, el rato que pasa sin fotos se declara. Un ajuste gradual no retrocede; un paso asi lo da una maquina que se reanuda.
PASO_ATRAS_S = float(FOTO_S)
MINUTOS_TOPE = 30  # minutos sin escribir que se guardan en memoria si la base no acepta; el resto se declara
REFRESCO_S, REFRESCO_MIN_S = 600.0, 30.0  # Binance: foto REST nueva cada 10 min, o antes si el alcance se gasta
# LG1 · en USD-M, a los 10 s: su foto son 1000 niveles, +-0,27 % en BTC (medido el 2026-12-22), y un movimiento de medio
# minuto se la sale. Peso: 20 por foto x 3 activos x 6 por minuto = 360, mas los 180 de app/derivados.py (6 peticiones de
# peso 1 cada 2 s) = 540 de los 2400 por minuto e IP. El spot sigue a 30 s: 5000 niveles, +-3 % en BTC, y 250 por foto.
REFRESCO_MIN_USDM_S = 10.0
# Diferencias de Binance esperando su foto REST: 30 s al techo de @100ms (10 por segundo), mas que el timeout de la foto
# (15 s) y su reintento (2 s). En las 30 fotos REST grabadas en P1 la diferencia que casa llego DESPUES de pedirla
# (+230..+440 ms): lo anterior no casa nunca. Con 3000 (5 min) y la foto fallando siempre, los seis libros de Binance
# retenian ~100 MB de diferencias de sabado (F2 PR 2, entregas/20261213-*-f2-pr2-libro.md).
BUFFER_TOPE = 300
BASE_INVERSO = Decimal("1e-12")  # base derivada de un inverso de Deribit (cantidad en USD / precio)
ZERO = Decimal(0)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


# --------------------------------------------------------------------------------------------- mercados
@dataclass(frozen=True)
class Venue:
    """Un venue: como se conecta, su canal de libro, su numeracion y la unidad de sus cantidades."""

    venue: str
    mercado: str  # spot | perp
    familia: str  # binance | bybit | okx | bitget | deribit | coinbase
    url: str
    instrumentos: dict[str, str]
    canal: str
    numeracion: str
    unidad: str
    ping: str | None = None
    cada: float = 20.0
    rest: str | None = None  # Binance: la foto REST, con {inst}
    multiplicador: dict[str, Decimal] = field(default_factory=dict)  # contratos -> base


def _binance(dominio: str, ruta: str) -> str:
    return f"wss://{dominio}/{ruta}?streams=" + "/".join(f"{a.lower()}usdt@depth@100ms" for a in ACTIVOS)


VENUES: dict[str, Venue] = {
    v.venue: v
    for v in (
        Venue("binance_usdm", "perp", "binance", _binance("fstream.binance.com", "public/stream"),
              {a: f"{a}USDT" for a in ACTIVOS},
              "<s>@depth@100ms por /public/stream (por /market/stream no llega) + foto REST /fapi/v1/depth limit=1000",
              "descartar u < lastUpdateId; la primera cumple U <= lastUpdateId <= u; despues pu == u anterior",
              "cantidad en base", rest="https://fapi.binance.com/fapi/v1/depth?symbol={inst}&limit=1000"),
        Venue("binance_spot", "spot", "binance", _binance("stream.binance.com:9443", "stream"),
              {a: f"{a}USDT" for a in ACTIVOS},
              "<s>@depth@100ms por /stream + foto REST /api/v3/depth limit=5000",
              "descartar u <= lastUpdateId; la primera cumple U <= lastUpdateId + 1 <= u; despues U == u anterior + 1",
              "cantidad en base", rest="https://api.binance.com/api/v3/depth?symbol={inst}&limit=5000"),
        Venue("bybit_linear", "perp", "bybit", "wss://stream.bybit.com/v5/public/linear",
              {a: f"{a}USDT" for a in ACTIVOS}, "orderbook.1000.<s> (foto y deltas, ~5 mensajes/s, 1000 niveles)",
              "snapshot reinicia; cada delta u == u anterior + 1", "cantidad en base",
              ping='{"op":"ping"}', cada=20),
        Venue("bybit_spot", "spot", "bybit", "wss://stream.bybit.com/v5/public/spot",
              {a: f"{a}USDT" for a in ACTIVOS}, "orderbook.1000.<s> (foto y deltas, ~4-5 mensajes/s, 1000 niveles)",
              "snapshot reinicia; cada delta u == u anterior + 1", "cantidad en base",
              ping='{"op":"ping"}', cada=20),
        Venue("okx_swap", "perp", "okx", "wss://ws.okx.com/ws/v5/public",
              {a: f"{a}-USDT-SWAP" for a in ACTIVOS}, "books (foto y updates, 400 niveles, ~10 mensajes/s)",
              "snapshot reinicia; cada update prevSeqId == seqId anterior (el checksum llega a 0: no se usa)",
              "CONTRATOS x ctVal (BTC 0.01, ETH 0.1, SOL 1)", ping="ping", cada=20,
              # ponytail: ctVal fijo, el mismo que app/orderflow.py leyo de /api/v5/public/instruments el 2026-10-17
              multiplicador={"BTC": Decimal("0.01"), "ETH": Decimal("0.1"), "SOL": Decimal("1")}),
        Venue("okx_spot", "spot", "okx", "wss://ws.okx.com/ws/v5/public",
              {a: f"{a}-USDT" for a in ACTIVOS}, "books (foto y updates, 400 niveles, ~6-7 mensajes/s)",
              "snapshot reinicia; cada update prevSeqId == seqId anterior (el checksum llega a 0: no se usa)",
              "cantidad en base", ping="ping", cada=20),
        Venue("bitget_usdt", "perp", "bitget", "wss://ws.bitget.com/v2/ws/public",
              {a: f"{a}USDT" for a in ACTIVOS}, "books USDT-FUTURES (foto y updates; 500 niveles BTC/ETH, 200 SOL)",
              "snapshot reinicia; cada update pseq == seq anterior", "cantidad en base", ping="ping", cada=25),
        Venue("deribit_perp", "perp", "deribit", "wss://www.deribit.com/ws/api/v2",
              {"BTC": "BTC-PERPETUAL", "ETH": "ETH-PERPETUAL", "SOL": "SOL_USDC-PERPETUAL"},
              "book.<inst>.100ms (foto y cambios del libro entero, ~3 mensajes/s)",
              "snapshot reinicia; cada change prev_change_id == change_id anterior",
              "USD en los inversos BTC-PERPETUAL y ETH-PERPETUAL (base = cantidad / precio del nivel); SOL en base",
              ping='{"jsonrpc":"2.0","id":9,"method":"public/test","params":{}}', cada=25),
        Venue("coinbase_spot", "spot", "coinbase", "wss://advanced-trade-ws.coinbase.com",
              {a: f"{a}-USD" for a in ACTIVOS},
              "level2 de Advanced Trade, sin autenticacion (el level2 de ws-feed.exchange la pide); libro entero",
              "sequence_num de la CONEXION: cada mensaje == anterior + 1; un salto invalida los tres libros",
              "cantidad en base"),
    )
}
INVERSOS = {"BTC-PERPETUAL", "ETH-PERPETUAL"}


# --------------------------------------------------------------------------------------------- el libro local
class Lado:
    """Un lado del libro: precio -> cantidad, y los precios ordenados (ascendente) para no ordenar en cada foto."""

    __slots__ = ("p", "q")

    def __init__(self) -> None:
        self.q: dict[Decimal, Decimal] = {}
        self.p: list[Decimal] = []

    def carga(self, pares: dict[Decimal, Decimal]) -> None:
        self.q = {p: c for p, c in pares.items() if c > 0}
        self.p = sorted(self.q)


# L67 · LA REPOSICION: cuanto se anade y cuanto se quita del libro pegado al precio, por minuto (libro_reposicion). Los
# cambios ya pasan por aqui en memoria; hasta L67 se tiraban al quedarse con una foto cada FOTO_S.
#
# LA BANDA con que se cuenta un mensaje la fija el libro de ANTES de ese mensaje: con m = (mejor compra + mejor venta) / 2,
# la compra cuenta en los precios >= m * 0.999 y la venta en los <= m * 1.001 (el borde, dentro). Un nivel de la banda que
# pasa de q0 a q1 suma lo que crece a `mas` o lo que mengua a `menos`, y 1 a `n`. Aplicado el mensaje, el borde se lleva al
# m nuevo: los niveles que cruza no han cambiado y van aparte, a `entra` o a `sale`. Asi, en cada lado y exacto en Decimal:
#     profundidad final - profundidad inicial = mas - menos + entra - sale
# EL LIBRO QUE NO LLEGA a los 10 pb se cuenta hasta donde se conoce (alcances()) y el minuto lo dice (banda_entera). En los
# venues que mantienen los N mejores niveles esa ventana corre con el mejor precio: el nivel que se cae por el fondo llega
# como un borrado y el que asoma, como un alta. No son cambios del mercado: van a `sale` y a `entra`.
BANDA_BAJA, BANDA_ALTA = Decimal("0.4995"), Decimal("0.5005")  # (compra + venta) * esto = m * (1 -+ 10 pb)
VENTANA = frozenset({"bybit", "okx", "bitget"})  # las familias que mantienen los N mejores niveles
Cuenta = tuple[Decimal, Decimal, int, Decimal, Decimal]  # mas, menos, n, entra, sale
NADA: Cuenta = (ZERO, ZERO, 0, ZERO, ZERO)


class LadoContado(Lado):
    """Un lado que ademas cuenta lo que cambia en su banda. `aplica` es el camino caliente (unos 8.000 niveles por segundo
    entre los nueve venues, medido el 2026-12-22): lleva un mensaje entero de una vez, sin una llamada por nivel."""

    __slots__ = ("borde", "compra", "entra", "idas", "mala", "mas", "menos", "n", "sale")

    def __init__(self, compra: bool) -> None:
        super().__init__()
        self.compra = compra
        self.borde: Decimal | None = None  # sin banda no se cuenta
        self.mala = False  # la cuenta fallo: no vale hasta que se abra otro tramo
        self.idas: list[tuple[Decimal, Decimal]] | None = None  # VENTANA: lo borrado de la banda en este mensaje
        self.cero()

    def cero(self) -> None:
        self.mas, self.menos, self.n, self.entra, self.sale = NADA

    def cuenta(self) -> Cuenta:
        return self.mas, self.menos, self.n, self.entra, self.sale

    def aplica(self, niveles_: Iterable[Any], alcance: Decimal | None = None, mult: Decimal | None = None) -> None:
        """Los niveles [precio, cantidad, ...] de un mensaje, en su orden. Los de mas alla de `alcance` (Binance: fuera de la
        foto REST no se conoce el libro) se ignoran."""
        q, precios, compra, borde, idas = self.q, self.p, self.compra, self.borde, self.idas
        mas, menos, n = self.mas, self.menos, self.n
        for nivel in niveles_:
            precio, cantidad = nivel[0], nivel[1]
            precio = Decimal(precio) if type(precio) is str else _d(precio)
            cantidad = Decimal(cantidad) if type(cantidad) is str else _d(cantidad)
            if alcance is not None and (precio < alcance if compra else precio > alcance):
                continue
            if mult is not None:
                cantidad *= mult
            antes = q.get(precio)
            if cantidad < ZERO or (antes is None and precio <= ZERO):  # lo que ya esta en el libro paso por aqui
                raise ValueError(f"nivel imposible: {precio} {cantidad}")
            if cantidad:
                q[precio] = cantidad
                if antes is None:
                    insort(precios, precio)
            elif antes is None:
                continue
            else:
                del q[precio]
                del precios[bisect_left(precios, precio)]
            # El libro ya esta al dia. De aqui al final del nivel, solo la cuenta: si falla, falla ella.
            if borde is None:
                continue
            try:
                if precio >= borde if compra else precio <= borde:
                    if antes is None:
                        mas += cantidad
                    elif cantidad > antes:
                        mas += cantidad - antes
                    elif cantidad < antes:
                        menos += antes - cantidad
                        if idas is not None and not cantidad:
                            idas.append((precio, antes))
                    else:
                        continue
                    n += 1
            except Exception:  # noqa: BLE001
                self.mala, borde = True, None
        self.mas, self.menos, self.n = mas, menos, n

    def _corte(self, borde: Decimal) -> int:
        """La banda es p[_corte:] en la compra y p[:_corte] en la venta; el borde, dentro."""
        return bisect_left(self.p, borde) if self.compra else bisect_right(self.p, borde)

    def _suma(self, precios: list[Decimal]) -> Decimal:
        return sum(map(self.q.__getitem__, precios), ZERO)

    def banda(self) -> Decimal:
        """La profundidad de la banda, sumada nivel a nivel."""
        i = self._corte(self.borde)  # type: ignore[arg-type]
        return self._suma(self.p[i:] if self.compra else self.p[:i])

    def lleva(self, borde: Decimal) -> None:
        """El borde pasa a `borde`: los niveles que cruza entran o salen, sin haber cambiado."""
        i, j = self._corte(self.borde), self._corte(borde)  # type: ignore[arg-type]
        self.borde = borde
        if i != j:
            cruzan = self._suma(self.p[min(i, j):max(i, j)])
            if (j < i) == self.compra:
                self.entra += cruzan
            else:
                self.sale += cruzan

    def corre_ventana(self, fondo: Decimal) -> None:
        """Lo borrado en este mensaje que queda mas alla del nuevo fondo se conto como baja, pero lo borro la ventana del
        venue al correr: sale de la banda."""
        for precio, cantidad in self.idas or ():
            if precio < fondo if self.compra else precio > fondo:
                self.menos -= cantidad
                self.sale += cantidad
                self.n -= 1


def _mas(x: Cuenta, y: Cuenta) -> Cuenta:
    return x[0] + y[0], x[1] + y[1], x[2] + y[2], x[3] + y[3], x[4] + y[4]


def _acaba(inicio: Decimal, c: Cuenta) -> Decimal:
    """La profundidad a la que lleva una cuenta."""
    return inicio + c[0] - c[1] + c[3] - c[4]


@dataclass(frozen=True, slots=True)
class MinutoRepuesto:
    """Un minuto cerrado de un libro: (compra, venta) de cada cosa."""

    inicio: tuple[Decimal, Decimal]
    fin: tuple[Decimal, Decimal]
    cuentas: tuple[Cuenta, Cuenta]
    banda_entera: bool  # el libro llego a los 10 pb por los dos lados todo el minuto
    roto: bool  # hubo un corte: menos de 60 s seguidos


class Reposicion:
    """La cuenta de UN libro: el minuto en curso y los cerrados que esperan a escribirse.

    UN TRAMO es el tiempo en que los cambios se siguen uno a uno. Lo abre `cuenta` con el primer libro valido y lo acaba
    `corta`: un libro invalido o uno que se sustituye entero (foto REST, `snapshot`). Lo que haya cambiado entre dos tramos
    del mismo minuto no lo vio pasar nadie: va en neto a `entra` o a `sale`, nunca es un alta ni una baja, y el minuto tiene
    menos de 60 s validos. Un libro que se relee y sale igual suma 0.

    El minuto es el de RECEPCION, como en libro_cobertura. Se cierra con el primer mensaje del siguiente, ANTES de aplicarlo,
    o al ir a escribirlo (`rueda`); cerrado, no cambia. Nada de esto puede costarle el libro a nadie: si la cuenta falla, su
    minuto se queda sin fila y empieza otra en el siguiente."""

    __slots__ = ("a", "abierto", "alta", "b", "baja", "cerrados", "corto", "fallos", "fin", "ini", "malo", "ok", "poco",
                 "roto", "suma", "ventana")

    def __init__(self, familia: str) -> None:
        self.ventana = familia in VENTANA
        self.cerrados: dict[int, MinutoRepuesto] = {}
        self.fallos = 0
        self.fin = 0  # donde acaba el minuto en curso (s de epoch)
        self.abierto = self.poco = False  # poco: ahora mismo el libro no llega a los 10 pb
        self.b = self.a = self.baja = self.alta = ZERO  # los mejores precios, y sus 10 pb
        self._limpia()

    def _limpia(self) -> None:
        self.ini: tuple[Decimal, Decimal] | None = None  # la profundidad al empezar el minuto, o su primer tramo
        self.suma: tuple[Cuenta, Cuenta] = (NADA, NADA)  # los tramos ya acabados del minuto
        self.ok: tuple[Cuenta, Cuenta] = (NADA, NADA)  # el que corre, hasta el ultimo mensaje que dejo un libro valido
        self.corto, self.roto, self.malo = self.poco, False, False

    def _falla(self, lib: Libro) -> None:
        self.abierto, self.malo = False, True
        self.fallos += 1
        if self.fallos in (1, 10, 100) or self.fallos % 1000 == 0:
            LOGGER.exception("libro_reposicion_cuenta_fallo venue=%s activo=%s fallos=%d", lib.venue, lib.activo, self.fallos)

    def _bordes(self, lib: Libro, c: LadoContado, v: LadoContado) -> tuple[Decimal, Decimal]:
        """Hasta donde se cuenta: los 10 pb, o el alcance si el libro no llega."""
        if lib.alcance is None and not self.ventana:  # el libro entero: no hay mas alla
            return self.baja, self.alta
        fondo, techo = lib.alcances()
        if c.idas or v.idas:
            c.corre_ventana(fondo)
            v.corre_ventana(techo)
        self.poco = fondo > self.baja or techo < self.alta
        if self.poco:
            self.corto = True
            return max(fondo, self.baja), min(techo, self.alta)
        return self.baja, self.alta

    def _precio(self, b: Decimal, a: Decimal) -> None:
        self.b, self.a = b, a
        self.baja, self.alta = (b + a) * BANDA_BAJA, (b + a) * BANDA_ALTA

    def cuenta(self, lib: Libro) -> None:
        """Tras cada mensaje que deja un libro valido: el borde sigue al precio y lo contado se da por bueno."""
        try:
            c, v = lib.compras, lib.ventas
            if not self.abierto:
                self._abre(lib, c, v)
                return
            b, a = c.p[-1], v.p[0]
            mueve = b is not self.b or a is not self.a
            if mueve:
                self._precio(b, a)
            elif self.ventana:  # la ventana del venue pudo correr por el fondo
                mueve = self.poco or c.p[0] > c.borde or v.p[-1] < v.borde
            if mueve:
                nc, nv = self._bordes(lib, c, v)
                c.lleva(nc)
                v.lleva(nv)
            if c.idas:
                c.idas.clear()
            if v.idas:
                v.idas.clear()
            if c.mala or v.mala:
                raise RuntimeError("la cuenta de un lado fallo")
            self.ok = c.cuenta(), v.cuenta()
        except Exception:  # noqa: BLE001
            self._falla(lib)

    def _abre(self, lib: Libro, c: LadoContado, v: LadoContado) -> None:
        for lado in (c, v):
            lado.cero()
            lado.mala, lado.idas = False, None
        self._precio(c.p[-1], v.p[0])
        c.borde, v.borde = self._bordes(lib, c, v)
        if self.ventana:
            c.idas, v.idas = [], []
        hay = c.banda(), v.banda()
        if self.ini is None:
            self.ini = hay
        else:
            saltos = [x - _acaba(i, s) for x, i, s in zip(hay, self.ini, self.suma, strict=True)]
            self.suma = tuple(_mas(s, (ZERO, ZERO, 0, max(x, ZERO), max(-x, ZERO)))  # type: ignore[assignment]
                              for s, x in zip(self.suma, saltos, strict=True))
        self.ok = (NADA, NADA)
        self.abierto = True

    def corta(self) -> None:
        """El tramo acaba en el ultimo mensaje dado por bueno: lo que trajo el que rompio el libro no se cuenta. Y `poco` era de ese
        libro (L67-N4): el siguiente dice si llega a los 10 pb al abrir el suyo, y el minuto en curso ya lo tiene en `corto`."""
        self.poco = False
        if self.abierto:
            self.suma = _mas(self.suma[0], self.ok[0]), _mas(self.suma[1], self.ok[1])
            self.ok = (NADA, NADA)
            self.abierto, self.roto = False, True

    def rueda(self, lib: Libro, ahora: float) -> None:
        """Cierra los minutos que acabaron antes de `ahora`, con el libro como lo dejo su ultimo mensaje."""
        if ahora < self.fin:
            return
        try:
            if ahora - self.fin > MINUTOS_TOPE * 60:  # el arranque, o un reloj que salto: no hay nada seguido que cerrar
                salto, self.fin = self.fin > 0, int(ahora) // 60 * 60 + 60
                self.corta()
                self._limpia()
                self.roto = salto
                return
            while self.fin <= ahora:
                self._cierra(lib)
        except Exception:  # noqa: BLE001
            self.fin = int(ahora) // 60 * 60 + 60
            self._limpia()
            self._falla(lib)
            if lib.valido:  # se pierde el minuto que no cuadro, no el que empieza
                with contextlib.suppress(Exception):
                    self._abre(lib, lib.compras, lib.ventas)
                    self.malo = False

    def _cierra(self, lib: Libro) -> None:
        minuto, self.fin = self.fin - 60, self.fin + 60
        cuentas = _mas(self.suma[0], self.ok[0]), _mas(self.suma[1], self.ok[1])
        ini, malo, hay = self.ini, self.malo, None
        if self.abierto:
            hay = lib.compras.banda(), lib.ventas.banda()
        if ini is not None and not malo:
            fin = _acaba(ini[0], cuentas[0]), _acaba(ini[1], cuentas[1])
            if hay is not None and hay != fin:  # la cuenta y el libro no dicen lo mismo: no se guarda ninguna
                raise RuntimeError(f"la banda suma {hay} y la cuenta lleva a {fin}")
            self.cerrados[minuto] = MinutoRepuesto(ini, fin, cuentas, not self.corto, self.roto)
        self._limpia()
        if hay is not None:
            self.ini = hay
            lib.compras.cero()
            lib.ventas.cero()


class Retraso:
    """L73-T · Los ratos en que un libro valido iba mas de LIBRO_TARDE_S por detras de la bolsa. No lo invalidan: se fotografia y se
    publica igual, con su hora (ts_libro), pero esos segundos no se cubren.

    Lo prueba el cambio SIGUIENTE: si es de las 10:00:00 y se leyo a las 10:00:25, de las 10:00:10 a las 10:00:25 al libro le faltaba
    algo de hacia mas de 10 s. El rato sigue hasta que se lea un cambio a tiempo. Que no llegue ninguno no prueba retraso: un libro quieto
    con la conexion viva vale, como siempre (L67: un minuto quieto es un cero medido). Todo en milisegundos."""

    TOPE = int(LIBRO_TARDE_S * 1000)

    def __init__(self) -> None:
        self.ratos: list[list[Any]] = []  # [desde, hasta (None: sigue), el peor retraso]
        self.leido: int | None = None  # cuando se leyo el ultimo cambio aplicado

    def _abierto(self) -> bool:
        return bool(self.ratos) and self.ratos[-1][1] is None

    def llega(self, ts: int, rx: int) -> None:
        antes, self.leido = self.leido, rx
        tarde = rx - ts > self.TOPE
        if self._abierto():
            rato = self.ratos[-1]
            rato[2] = max(rato[2], rx - ts)
            if not tarde:
                rato[1] = max(rato[0], rx)
        elif tarde:  # no antes de lo ultimo que se leyo a tiempo; el que abre el libro ya tarde, desde que lo abre
            self.ratos.append([max(ts + self.TOPE, rx if antes is None else antes), None, rx - ts])

    def corta(self, t: int) -> None:
        """El libro deja de valer en `t`."""
        self.ratos, self.leido = [list(x) for x in self.tramos(t)], None

    def tramos(self, hasta: int) -> list[tuple[int, int, int]]:
        """Los ratos hasta `hasta`, con lo que lleva el que sigue."""
        return [(a, max(a, hasta) if b is None else b, peor) for a, b, peor in self.ratos]

    def poda(self, antes_de: int) -> None:
        self.ratos = [x for x in self.ratos if x[1] is None or x[1] >= antes_de]


class Libro:
    """El libro de UN venue y activo, con su estado de sincronizacion y su cobertura."""

    def __init__(self, venue: str, activo: str) -> None:
        self.venue, self.activo = venue, activo
        self.compras, self.ventas = LadoContado(True), LadoContado(False)
        self.rep = Reposicion(VENUES[venue].familia)  # L67
        self.valido = False
        self.motivo = "sin sincronizar"
        self.seq: int | None = None
        self.ts_ms = 0  # hora del VENUE del ultimo cambio aplicado
        self.rx_ms = 0  # hora de recepcion de ese cambio (reloj del colector)
        self.alcance: tuple[Decimal, Decimal] | None = None  # FIJO (foto REST): la compra y la venta mas profundas
        self.cob = Cobertura()
        self.retraso = Retraso()
        self.saltos: defaultdict[int, int] = defaultdict(int)  # minuto -> saltos de numeracion
        self.resyncs: defaultdict[int, int] = defaultdict(int)  # minuto -> invalidaciones
        self.causas: defaultdict[int, set[str]] = defaultdict(set)  # minuto -> evidencias
        self.cambiado = True  # para el relevo: algo que publicar
        self.resuscribir = False
        self.mal_desde: float | None = None  # desde cuando no hay libro (None: lo hay); un instante valido no lo borra
        self.pedido, self.pedidos = 0.0, 0  # su ultima suscripcion (o refresco REST) y cuantas van desde que se perdio
        # Binance: diferencias a la espera de su foto REST, y el refresco del alcance
        self.buffer: list[dict[str, Any]] = []
        self.descartadas = 0  # diferencias tiradas del buffer por BUFFER_TOPE (acumulado; va al latido)
        self.fotos_fallidas = 0  # fotos REST que fallaron (acumulado; va al latido)
        self.sin_rest = False  # la ultima foto REST pedida fallo
        self.foto_rest: dict[str, Any] | None = None
        self.refresco: list[dict[str, Any]] | None = None
        self.foto_refresco: dict[str, Any] | None = None
        self.pidiendo = False
        self.refrescado = 0.0
        self.alcance_inicial: tuple[Decimal, Decimal] = (ZERO, ZERO)  # lo que quedaba de cada lado al casar la foto

    def valida(self, ahora: float) -> None:
        if not self.valido:
            self.valido, self.motivo = True, ""
            self.cob.abre(ahora)
        self.cambiado = True

    def invalida(self, ahora: float, motivo: str, evidencia: str, ts_ms: Any = None) -> None:
        minuto = int(ahora) // 60 * 60
        self.rep.rueda(self, ahora)
        self.rep.corta()
        if self.valido:
            self.cob.cierra(ahora)
            if ts_ms is not None:  # el cambio que no casa no se aplica, pero dice cuanto se tardo en leerlo
                self.retraso.llega(int(ts_ms), int(ahora * 1000))
            self.retraso.corta(int(ahora * 1000))
            self.resyncs[minuto] += 1
        if evidencia == "sequence_discontinuity":
            self.saltos[minuto] += 1
        self.causas[minuto].add(evidencia)
        self.valido, self.motivo = False, motivo[:200]
        if self.mal_desde is None:
            self.mal_desde = ahora
        self.seq, self.alcance = None, None
        self.compras, self.ventas = LadoContado(True), LadoContado(False)
        self.buffer, self.foto_rest, self.refresco, self.foto_refresco = [], None, None, None
        self.cambiado = self.resuscribir = True  # Binance pide otra foto REST; los demas, suscribirse otra vez
        LOGGER.warning("libro_invalido venue=%s activo=%s motivo=%s", self.venue, self.activo, self.motivo)

    def carga(self, compras: dict[Decimal, Decimal], ventas: dict[Decimal, Decimal], seq: int | None, ts_ms: int,
              rx_ms: int) -> None:
        self.rep.corta()  # el libro entero de nuevo: no es un cambio del mercado
        self.compras.carga(compras)
        self.ventas.carga(ventas)
        self.seq, self.ts_ms, self.rx_ms = seq, ts_ms, rx_ms
        self.cambiado = True

    def mejores(self) -> tuple[Decimal, Decimal] | None:
        if not self.compras.p or not self.ventas.p:
            return None
        return self.compras.p[-1], self.ventas.p[0]

    def alcances(self) -> tuple[Decimal, Decimal]:
        """(precio mas bajo hasta el que se conoce la compra, precio mas alto hasta el que se conoce la venta)."""
        if self.alcance is not None:
            return self.alcance
        return self.compras.p[0], self.ventas.p[-1]

    def comprueba(self, ahora: float) -> None:
        """Un libro valido que se cruza o que se sale de su alcance deja de serlo."""
        if not self.valido:
            return
        self.retraso.llega(self.ts_ms, self.rx_ms)
        m = self.mejores()
        if m is None:
            self.invalida(ahora, "un lado vacio", "source_failure")
        elif m[0] >= m[1]:
            self.invalida(ahora, f"cruzado: compra {m[0]} >= venta {m[1]}", "source_failure")
        elif self.alcance is not None and (m[0] < self.alcance[0] or m[1] > self.alcance[1]):
            self.invalida(ahora, "el precio salio del alcance de la foto REST", "source_failure")
        else:  # solo aqui: una foto con un lado vacio vale un instante, y eso no es haberse curado
            self.mal_desde = None


def niveles(lado: Lado, desde: Decimal, paso: Decimal, n: int, abajo: bool) -> list[Decimal]:
    """Cantidades de los n niveles de `paso` que empiezan en el nivel `desde` (hacia abajo en la compra, hacia arriba
    en la venta), sumando los precios de cada nivel. Un nivel sin cantidad sale 0."""
    out = [ZERO] * n
    if n <= 0:
        return out
    p, q = lado.p, lado.q
    # Los precios ya estan ordenados: se recorren desde el mejor y el nivel avanza al cruzar su borde. Sin una division
    # por precio (el relevo hace esto cuatro veces por segundo en cada libro) y exacto en Decimal.
    k = 0
    if abajo:  # el nivel k es [desde - k*paso, desde - (k-1)*paso)
        borde = desde
        for i in range(len(p) - 1, bisect_left(p, desde - (n - 1) * paso) - 1, -1):
            while p[i] < borde:
                k, borde = k + 1, borde - paso
            out[k] += q[p[i]]
    else:  # el nivel k es [desde + k*paso, desde + (k+1)*paso)
        techo = desde + paso
        for i in range(bisect_left(p, desde), bisect_left(p, desde + n * paso)):
            while p[i] >= techo:
                k, techo = k + 1, techo + paso
            out[k] += q[p[i]]
    return out


def escalera(lib: Libro, paso: Decimal, banda: int) -> tuple[Decimal, list[Decimal], Decimal, list[Decimal]] | None:
    """(nivel de la mejor compra, cantidades hacia abajo, nivel de la mejor venta, cantidades hacia arriba), hasta
    `banda` niveles por lado y sin pasar del alcance: un nivel de compra L se conoce entero si L >= alcance de la
    compra; uno de venta si L + paso <= alcance de la venta. None si el mejor nivel de un lado no se conoce entero."""
    m = lib.mejores()
    if m is None:
        return None
    alc_c, alc_v = lib.alcances()
    nc, nv = nivel_de(m[0], paso), nivel_de(m[1], paso)
    n_c = min(banda, int((nc - alc_c) / paso) + 1) if nc >= alc_c else 0
    n_v = min(banda, int((alc_v - nv) / paso)) if nv + paso <= alc_v else 0
    if n_c < 1 or n_v < 1:
        return None
    return nc, niveles(lib.compras, nc, paso, n_c, True), nv, niveles(lib.ventas, nv, paso, n_v, False)


def foto(lib: Libro, ts: int) -> tuple[Any, ...] | None:
    paso = PASOS[lib.activo]
    e = escalera(lib, paso, BANDA[lib.activo])
    if e is None:
        return None
    (compra, venta), (alc_c, alc_v) = lib.mejores(), lib.alcances()  # type: ignore[misc]
    return (datetime.fromtimestamp(ts, UTC), lib.venue, lib.activo, datetime.fromtimestamp(lib.ts_ms / 1000, UTC),
            compra, venta, paso, e[0], e[1], e[2], e[3], alc_c, alc_v)


def _quedan(lib: Libro) -> tuple[Decimal, Decimal]:
    """Lo que queda de alcance a cada lado de los mejores precios."""
    m, alc = lib.mejores(), lib.alcances()
    return (m[0] - alc[0], alc[1] - m[1]) if m else (ZERO, ZERO)


# --------------------------------------------------------------------------------------------- los mensajes
class SaltoDeConexion(Exception):
    """Coinbase numera la CONEXION: un salto invalida sus tres libros y se reconecta."""


def _d(valor: object) -> Decimal:
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, (str, int)) and not isinstance(valor, bool):
        return Decimal(valor)
    raise ValueError(f"cantidad sin texto exacto: {valor!r}")


def _ms_iso(texto: str) -> int:
    """'2026-10-17T22:51:07.730498Z' (o con nanosegundos) -> ms de epoch."""
    base, _, frac = texto.rstrip("Z").partition(".")
    segundos = datetime.fromisoformat(base + "+00:00").timestamp()
    return int(segundos) * 1000 + int((frac + "000")[:3])


def _binance_aplica(lib: Libro, x: dict[str, Any], rx_ms: int) -> None:
    compra, venta = lib.alcance or (None, None)
    lib.compras.aplica(x.get("b") or (), compra)
    lib.ventas.aplica(x.get("a") or (), venta)
    lib.seq, lib.ts_ms, lib.rx_ms, lib.cambiado = int(x["u"]), int(x["E"]), rx_ms, True


def _binance_desde(snap: dict[str, Any], buffer: list[dict[str, Any]], usdm: bool) -> tuple[str, Any]:
    """La regla de Binance para casar una foto REST con las diferencias que llegaron mientras. Devuelve ('espera',
    None) si aun no llego la diferencia que la cruza, ('vieja', None) si la foto es anterior a lo guardado, o
    ('ok', (compras, ventas, diferencias a aplicar en orden))."""
    L = int(snap["lastUpdateId"])
    corte = L if usdm else L + 1
    evs = [x for x in buffer if int(x["u"]) >= corte]
    if not evs:
        return "espera", None
    if not int(evs[0]["U"]) <= corte <= int(evs[0]["u"]):
        return "vieja", None
    for p, q in zip(evs, evs[1:], strict=False):
        if (int(q["pu"]) != int(p["u"])) if usdm else (int(q["U"]) != int(p["u"]) + 1):
            return "vieja", None
    compras = {_d(p): _d(q) for p, q in snap["bids"]}
    ventas = {_d(p): _d(q) for p, q in snap["asks"]}
    return "ok", (compras, ventas, evs)


def binance(v: Venue, libros: dict[str, Libro], msg: dict[str, Any], ahora: float) -> list[Libro]:
    x = msg.get("data")
    if not isinstance(x, dict) or x.get("e") != "depthUpdate":
        return []
    activo = next((a for a, i in v.instrumentos.items() if i == x.get("s")), None)
    if activo is None:
        return []
    lib, usdm, rx_ms = libros[activo], v.venue == "binance_usdm", int(ahora * 1000)
    if not lib.valido:
        lib.buffer.append(x)
        if len(lib.buffer) > BUFFER_TOPE:  # se tiran las mas viejas: si hacian falta, la foto sale vieja y se pide otra
            lib.descartadas += len(lib.buffer) - BUFFER_TOPE
            del lib.buffer[: len(lib.buffer) - BUFFER_TOPE]
        binance_sincroniza(v, lib, ahora)
        return [lib]
    ok = (int(x["pu"]) == lib.seq) if usdm else (int(x["U"]) == (lib.seq or 0) + 1)
    if not ok:
        lib.invalida(ahora, f"salto: u {lib.seq} -> U {x['U']} pu {x.get('pu')}", "sequence_discontinuity", x["E"])
        lib.buffer = [x]
        return [lib]
    _binance_aplica(lib, x, rx_ms)
    if lib.refresco is not None:
        lib.refresco.append(x)
        binance_refresca(v, lib, ahora)
    return [lib]


def binance_sincroniza(v: Venue, lib: Libro, ahora: float) -> None:
    if lib.foto_rest is None:
        return
    estado, r = _binance_desde(lib.foto_rest, lib.buffer, v.venue == "binance_usdm")
    if estado == "espera":
        return
    if estado == "vieja":  # hubo un hueco entre la foto y lo guardado: otra foto
        lib.foto_rest = None
        return
    compras, ventas, evs = r
    lib.alcance = (min(compras), max(ventas))
    lib.carga(compras, ventas, None, int(evs[0]["E"]), int(ahora * 1000))
    for x in evs:
        _binance_aplica(lib, x, int(ahora * 1000))
    lib.buffer, lib.foto_rest, lib.refrescado, lib.resuscribir = [], None, ahora, False
    lib.alcance_inicial = _quedan(lib)
    lib.valida(ahora)


def binance_refresca(v: Venue, lib: Libro, ahora: float) -> None:
    """La foto REST nueva se casa con las diferencias guardadas DESDE que se pidio; si casa, sustituye al libro y su
    alcance sin que el libro deje de ser valido (la numeracion es la misma)."""
    if lib.foto_refresco is None or lib.refresco is None:
        return
    estado, r = _binance_desde(lib.foto_refresco, lib.refresco, v.venue == "binance_usdm")
    if estado == "espera":
        return
    lib.foto_refresco, lib.refresco = None, None
    if estado == "vieja":
        return
    compras, ventas, evs = r
    nuevo = Libro(lib.venue, lib.activo)
    nuevo.alcance = (min(compras), max(ventas))
    nuevo.carga(compras, ventas, None, int(evs[0]["E"]), lib.rx_ms)
    for x in evs:
        _binance_aplica(nuevo, x, lib.rx_ms)
    if nuevo.seq != lib.seq:
        return
    lib.rep.rueda(lib, ahora)
    m = lib.mejores()
    if m is not None and m[0] < m[1]:
        lib.rep.cuenta(lib)  # la diferencia que se acaba de aplicar si es del mercado
    lib.rep.corta()
    lib.compras, lib.ventas, lib.alcance = nuevo.compras, nuevo.ventas, nuevo.alcance
    lib.alcance_inicial, lib.refrescado, lib.cambiado = _quedan(lib), ahora, True


def _carga_niveles(niveles_: list[Any], mult: Decimal = Decimal(1)) -> dict[Decimal, Decimal]:
    return {_d(n[0]): _d(n[1]) * mult for n in niveles_}


def bybit(v: Venue, libros: dict[str, Libro], msg: dict[str, Any], ahora: float) -> list[Libro]:
    topic = str(msg.get("topic", ""))
    if not topic.startswith("orderbook.1000."):  # la profundidad suscrita: cada una numera aparte
        return []
    activo = next((a for a, i in v.instrumentos.items() if i == topic.rsplit(".", 1)[-1]), None)
    if activo is None:
        return []
    lib, x, rx_ms = libros[activo], msg.get("data") or {}, int(ahora * 1000)
    if msg.get("type") == "snapshot":
        if lib.valido:  # el venue reinicia el libro (u = 1 tras reiniciar su servicio): se sustituye, sin hueco
            lib.resyncs[int(ahora) // 60 * 60] += 1
        lib.carga(_carga_niveles(x.get("b") or []), _carga_niveles(x.get("a") or []), int(x["u"]), int(msg["ts"]),
                  rx_ms)
        lib.valida(ahora)
        return [lib]
    if msg.get("type") != "delta" or not lib.valido:
        return [lib]
    if int(x["u"]) != (lib.seq or 0) + 1:
        lib.invalida(ahora, f"salto: u {lib.seq} -> {x['u']}", "sequence_discontinuity", msg["ts"])
        lib.resuscribir = True
        return [lib]
    lib.compras.aplica(x.get("b") or ())
    lib.ventas.aplica(x.get("a") or ())
    lib.seq, lib.ts_ms, lib.rx_ms, lib.cambiado = int(x["u"]), int(msg["ts"]), rx_ms, True
    return [lib]


def okx_bitget(v: Venue, libros: dict[str, Libro], msg: dict[str, Any], ahora: float) -> list[Libro]:
    """OKX (seqId / prevSeqId) y Bitget (seq / pseq): la misma forma de mensaje con otros nombres."""
    arg = msg.get("arg") or {}
    if arg.get("channel") != "books":
        return []
    activo = next((a for a, i in v.instrumentos.items() if i == arg.get("instId")), None)
    if activo is None:
        return []
    lib, rx_ms = libros[activo], int(ahora * 1000)
    seq, prev = ("seqId", "prevSeqId") if v.familia == "okx" else ("seq", "pseq")
    mult = v.multiplicador.get(activo, Decimal(1))
    for x in msg.get("data") or []:
        if msg.get("action") == "snapshot":
            lib.carga(_carga_niveles(x.get("bids") or [], mult), _carga_niveles(x.get("asks") or [], mult),
                      int(x[seq]), int(x["ts"]), rx_ms)
            lib.valida(ahora)
            continue
        if msg.get("action") != "update" or not lib.valido:
            continue
        if int(x[prev]) != lib.seq:
            lib.invalida(ahora, f"salto: {seq} {lib.seq} -> {prev} {x[prev]}", "sequence_discontinuity", x["ts"])
            lib.resuscribir = True
            break
        lib.compras.aplica(x.get("bids") or (), mult=mult)
        lib.ventas.aplica(x.get("asks") or (), mult=mult)
        lib.seq, lib.ts_ms, lib.rx_ms, lib.cambiado = int(x[seq]), int(x["ts"]), rx_ms, True
    return [lib]


def deribit(v: Venue, libros: dict[str, Libro], msg: dict[str, Any], ahora: float) -> list[Libro]:
    if msg.get("method") != "subscription":
        return []
    x = (msg.get("params") or {}).get("data") or {}
    inst = x.get("instrument_name")
    activo = next((a for a, i in v.instrumentos.items() if i == inst), None)
    if activo is None:
        return []
    lib, rx_ms = libros[activo], int(ahora * 1000)

    def base(precio: Decimal, cantidad: Decimal) -> Decimal:
        return (cantidad / precio).quantize(BASE_INVERSO) if inst in INVERSOS else cantidad

    if x.get("type") == "snapshot":
        lib.carga({_d(p): base(_d(p), _d(q)) for _, p, q in x.get("bids") or []},
                  {_d(p): base(_d(p), _d(q)) for _, p, q in x.get("asks") or []},
                  int(x["change_id"]), int(x["timestamp"]), rx_ms)
        lib.valida(ahora)
        return [lib]
    if x.get("type") != "change" or not lib.valido:
        return [lib]
    if x.get("prev_change_id") != lib.seq:
        lib.invalida(ahora, f"salto: change_id {lib.seq} -> prev {x.get('prev_change_id')}", "sequence_discontinuity",
                     x["timestamp"])
        lib.resuscribir = True
        return [lib]
    for lado, clave in ((lib.compras, "bids"), (lib.ventas, "asks")):
        lado.aplica((precio := _d(p), ZERO if accion == "delete" else base(precio, _d(q)))
                    for accion, p, q in x.get(clave) or ())
    lib.seq, lib.ts_ms, lib.rx_ms, lib.cambiado = int(x["change_id"]), int(x["timestamp"]), rx_ms, True
    return [lib]


def coinbase(v: Venue, libros: dict[str, Libro], msg: dict[str, Any], ahora: float,
             conexion: dict[str, Any]) -> list[Libro]:
    n = msg.get("sequence_num")
    if n is not None:
        if conexion.get("seq") is not None and int(n) != conexion["seq"] + 1:
            raise SaltoDeConexion(f"sequence_num {conexion['seq']} -> {n}")
        conexion["seq"] = int(n)
    if msg.get("channel") != "l2_data":
        return []
    ts_ms, rx_ms, tocados = _ms_iso(str(msg["timestamp"])), int(ahora * 1000), []
    for ev in msg.get("events") or []:
        activo = next((a for a, i in v.instrumentos.items() if i == ev.get("product_id")), None)
        if activo is None:
            continue
        lib = libros[activo]
        tocados.append(lib)
        if ev.get("type") == "snapshot":
            compras, ventas = {}, {}
            for u in ev.get("updates") or []:
                (compras if u["side"] == "bid" else ventas)[_d(u["price_level"])] = _d(u["new_quantity"])
            lib.carga(compras, ventas, None, ts_ms, rx_ms)
            lib.valida(ahora)
            continue
        if ev.get("type") != "update" or not lib.valido:
            continue
        compras, ventas = [], []
        for u in ev.get("updates") or []:
            (compras if u["side"] == "bid" else ventas).append((u["price_level"], u["new_quantity"]))
        lib.compras.aplica(compras)
        lib.ventas.aplica(ventas)
        lib.ts_ms, lib.rx_ms, lib.cambiado = ts_ms, rx_ms, True
    return tocados


def procesa(v: Venue, libros: dict[str, Libro], raw: str | bytes, ahora: float,
            conexion: dict[str, Any]) -> list[Libro]:
    """Un mensaje crudo -> los libros que toco, ya comprobados. Lo que no es libro (acks, pongs) no toca nada."""
    if raw in ("pong", b"pong"):
        return []
    msg = json.loads(raw, parse_float=Decimal)
    if not isinstance(msg, dict):
        return []
    for lib in libros.values():
        if ahora >= lib.rep.fin:
            lib.rep.rueda(lib, ahora)
    if v.familia == "binance":
        tocados = binance(v, libros, msg, ahora)
    elif v.familia == "bybit":
        tocados = bybit(v, libros, msg, ahora)
    elif v.familia in ("okx", "bitget"):
        tocados = okx_bitget(v, libros, msg, ahora)
    elif v.familia == "deribit":
        tocados = deribit(v, libros, msg, ahora)
    else:
        tocados = coinbase(v, libros, msg, ahora, conexion)
    for lib in tocados:
        lib.comprueba(ahora)
        if lib.valido:
            lib.rep.cuenta(lib)
    if not tocados and (msg.get("type") == "error" or msg.get("event") == "error" or msg.get("success") is False
                        or "error" in msg):
        # El rechazo de una suscripcion. Hasta LG1 se tiraba en silencio y el libro que esperaba su foto, con el.
        LOGGER.warning("libro_rechazo venue=%s %s", v.venue, str(msg)[:300])
    return tocados


def suscripciones(v: Venue, activos: tuple[str, ...], baja: bool = False, latido: bool = True) -> list[str]:
    """`latido`: el canal heartbeats de Coinbase, que es de la conexion. Se pide al conectar; volver a pedirlo con cada
    resuscripcion gastaba uno de cada tres mensajes de los que admite."""
    insts = [v.instrumentos[a] for a in activos]
    op = "unsubscribe" if baja else "subscribe"
    if v.familia == "bybit":
        return [json.dumps({"op": op, "args": [f"orderbook.1000.{i}" for i in insts]})]
    if v.familia == "okx":
        return [json.dumps({"op": op, "args": [{"channel": "books", "instId": i} for i in insts]})]
    if v.familia == "bitget":
        return [json.dumps({"op": op, "args": [{"instType": "USDT-FUTURES", "channel": "books", "instId": i}
                                               for i in insts]})]
    if v.familia == "deribit":
        return [json.dumps({"jsonrpc": "2.0", "id": 2 if baja else 1, "method": f"public/{op}",
                            "params": {"channels": [f"book.{i}.100ms" for i in insts]}})]
    if v.familia == "coinbase":
        return [json.dumps({"type": op, "product_ids": insts, "channel": "level2"})] + (
            [] if baja or not latido else [json.dumps({"type": op, "product_ids": insts, "channel": "heartbeats"})])
    return []


# --------------------------------------------------------------------------------------------- la conexion
class Silencio(Exception):
    pass


class Atasco(Exception):
    """Un libro lleva demasiado sin foto en una conexion que entrega: la conexion empieza de nuevo."""


class Paciencia:
    """LG1 · cuanto se espera a un libro sin foto antes de reconectar. Es del venue y sobrevive a sus conexiones."""

    def __init__(self) -> None:
        self.espera = ATASCO_S
        self.ultima = float("-inf")  # la ultima reconexion por atasco

    def atascado(self, v: Venue, libros: dict[str, Libro], conectado: float, ahora: float) -> Libro | None:
        """El libro por el que toca reconectar, o None. Con la foto REST fallando no toca: lo que falla no es la conexion,
        y los otros dos libros de Binance, que van bien, la necesitarian para volver."""
        malos = [lib for lib in libros.values() if lib.mal_desde is not None and not lib.valido]
        if not malos:
            return None
        self.ultima = min(self.ultima, ahora)  # si el reloj retrocede, las esperas se cuentan en el nuevo
        for lib in malos:
            lib.mal_desde = min(lib.mal_desde, ahora)  # type: ignore[type-var]
        if min(lib.mal_desde for lib in malos) - self.ultima >= self.espera:  # type: ignore[type-var,operator]
            self.espera = ATASCO_S  # sanos ese tiempo tras la ultima: esto es otra averia
        for lib in malos:
            if ahora - max(lib.mal_desde, conectado) > self.espera and not (v.rest and lib.sin_rest):  # type: ignore[type-var]
                self.ultima, self.espera = ahora, min(ATASCO_MAX_S, self.espera * 2)
                return lib
        return None


def _toca_pedir(lib: Libro, ahora: float) -> bool:
    """¿Se suscribe otra vez este libro sin foto? La primera vez, en cuanto se pierde; despues, a los RESUSCRIBE_S de la
    anterior y el doble cada vez. Un libro que aguanto un minuto con foto empieza la cuenta de nuevo."""
    if lib.mal_desde is not None and lib.mal_desde - lib.pedido > 60:
        lib.pedidos = 0
    if not lib.pedidos:
        return lib.resuscribir or ahora - lib.pedido >= RESUSCRIBE_S
    return ahora - lib.pedido >= RESUSCRIBE_S * 2 ** min(lib.pedidos - 1, 4)


async def _pinga(ws: Any, texto: str, cada: float) -> None:
    with contextlib.suppress(Exception):  # si la conexion muere, la cierra el bucle de lectura, no este
        while True:
            await asyncio.sleep(cada)
            await ws.send(texto)


# CAB-2 (N22) · el freno de respuestas_venue para las fotos REST: tras un 403, 418 o 429 no se le pide otra a ese venue hasta que pase lo que diga
# Retry-After, o FOTO_FRENO_S. Pedirla cada 2 s con cada moneda es lo que convierte un 429 en un veto (418), y el veto es de la direccion.
FOTO_FRENO_S = 60.0
FOTO_FRENO_MIN_S, FOTO_FRENO_MAX_S = 2.0, 3 * 86400.0  # «Retry-After: 0» no es pedir en bucle: nunca menos que tras cualquier otro fallo. Ni para siempre
FOTO_FRENADA: dict[str, float] = {}  # venue -> hasta cuando


def _frena_foto(venue: str, exc: BaseException, ahora: float) -> bool:
    """Apunta el freno si esa respuesta lo es."""
    if not isinstance(exc, httpx.HTTPStatusError) or not RV.frena(venue, http=exc.response.status_code):
        return False
    dice = exc.response.headers.get("Retry-After", "")
    espera = min(max(float(dice), FOTO_FRENO_MIN_S), FOTO_FRENO_MAX_S) if dice.isascii() and dice.isdigit() else FOTO_FRENO_S
    FOTO_FRENADA[venue] = max(FOTO_FRENADA.get(venue, 0.0), ahora + espera)
    LOGGER.warning("libro_foto_rest_freno venue=%s http=%d espera=%.0fs", venue, exc.response.status_code, espera)
    return True


async def _espera_freno(v: Venue, lib: Libro) -> None:
    """Hasta que se le pueda pedir otra foto a ese venue. Mientras, la conexion sigue: sin foto no es culpa suya (`sin_rest`)."""
    while (falta := FOTO_FRENADA.get(v.venue, 0.0) - time.time()) > 0:
        lib.sin_rest = True
        await asyncio.sleep(min(falta, 60.0))


async def _foto_rest(cliente: httpx.AsyncClient, v: Venue, lib: Libro, refresco: bool) -> None:
    """La marca `pidiendo` la pone quien crea la tarea, ANTES: si no, el mensaje siguiente pediria otra foto."""
    try:
        if not refresco:
            await _espera_freno(v, lib)
        elif FOTO_FRENADA.get(v.venue, 0.0) > time.time():  # el libro vale: se queda como esta, sin guardar diferencias mientras
            lib.refresco = None
            return
        r = await cliente.get(v.rest.format(inst=v.instrumentos[lib.activo]), timeout=15)  # type: ignore[union-attr]
        r.raise_for_status()
        snap = r.json()
        lib.sin_rest = False
        ahora = time.time()
        if refresco:
            if lib.refresco is not None and lib.valido:
                lib.foto_refresco = snap
                binance_refresca(v, lib, ahora)
                lib.rep.cuenta(lib)
        elif not lib.valido:
            lib.foto_rest = snap
            lib.rep.rueda(lib, ahora)
            binance_sincroniza(v, lib, ahora)
            lib.comprueba(ahora)
            if lib.valido:
                lib.rep.cuenta(lib)
    except Exception as exc:  # noqa: BLE001 - se reintenta en la vuelta siguiente
        lib.fotos_fallidas += 1
        lib.sin_rest = True
        LOGGER.warning("libro_foto_rest_fallo venue=%s activo=%s error=%s: %s buffer=%d descartadas=%d", v.venue,
                       lib.activo, type(exc).__name__, exc, len(lib.buffer), lib.descartadas)
        if refresco:
            lib.refresco = None
        if not _frena_foto(v.venue, exc, time.time()):
            await asyncio.sleep(2)
    finally:
        lib.pidiendo = False


def _refresco_toca(lib: Libro, ahora: float) -> bool:
    """Binance: foto REST nueva cada REFRESCO_S, o antes (nunca a menos de REFRESCO_MIN_S de la anterior,
    REFRESCO_MIN_USDM_S en USD-M) si a un lado le queda menos de la mitad del alcance que tenia al casar la foto: el
    precio se esta yendo hacia su borde. Si esa foto falla o llega vieja, la siguiente espera REFRESCO_MIN_USDM_S desde que
    se pidio, y no el mensaje siguiente: es lo que pone techo al peso (LG1)."""
    if not lib.valido or lib.refresco is not None or lib.pidiendo:
        return False
    lib.refrescado, lib.pedido = min(lib.refrescado, ahora), min(lib.pedido, ahora)  # el reloj retrocedio: en el nuevo
    if ahora - lib.pedido < REFRESCO_MIN_USDM_S:
        return False
    if ahora - lib.refrescado < (REFRESCO_MIN_USDM_S if lib.venue == "binance_usdm" else REFRESCO_MIN_S):
        return False
    if ahora - lib.refrescado > REFRESCO_S:
        return True
    queda, ini = _quedan(lib), lib.alcance_inicial
    return queda[0] < ini[0] / 2 or queda[1] < ini[1] / 2


async def escucha(v: Venue, libros: dict[str, Libro], salud: dict[str, Any], cliente: httpx.AsyncClient) -> None:
    """Una conexion por venue con sus tres activos. Reconecta con espera exponencial y jitter. Al caer la conexion, sus
    tres libros dejan de ser validos hasta que se vuelvan a sincronizar, y lo cubierto acaba en el ultimo mensaje que
    llego, no cuando se vio que habia caido (LG1). El reloj es el de la conexion: un activo quieto no es un corte."""
    intento = 0
    paciencia = Paciencia()
    recibido = salud.setdefault("recibido", {})  # venue -> su ultimo mensaje, sea de lo que sea
    tareas: set[asyncio.Task[None]] = set()
    while True:
        conectado = ultimo = time.time()
        conexion: dict[str, Any] = {"seq": None}
        try:
            async with connect(v.url, open_timeout=30, close_timeout=5, ping_interval=20, ping_timeout=None,
                               max_size=64_000_000, max_queue=2048) as ws:  # sin plazo: sondea (L73-S)
                for s in suscripciones(v, ACTIVOS):
                    await ws.send(s)
                abierta = time.time()
                for lib in libros.values():
                    lib.resuscribir = False  # la suscripcion de esta conexion trae su foto
                    lib.pedido, lib.pedidos = abierta, 0
                    if lib.mal_desde is None:
                        lib.mal_desde = abierta
                salud["reconexiones"][(v.venue, int(time.time()) // 60 * 60)] += 1
                pinger = asyncio.create_task(_pinga(ws, v.ping, v.cada)) if v.ping else None
                LOGGER.info("libro_connected venue=%s", v.venue)
                ultimo, sonda, cola = time.time(), None, Cola(ws)
                try:
                    while True:
                        try:
                            raw, sonda = await cola.recibe(1), None
                        except TimeoutError:  # callada 5 s se le pregunta: si esta muerta se corta a los 20, como el order-flow
                            raw, sonda = None, await sondea(ws, sonda) if sonda or time.time() - ultimo >= 5 else None
                        ahora = time.time()
                        if raw is not None:
                            ultimo = recibido[v.venue] = ahora
                            try:
                                procesa(v, libros, raw, ahora, conexion)
                            except SaltoDeConexion:
                                raise
                            except Exception as exc:  # noqa: BLE001 - un mensaje que no se entiende
                                # puede haberse quedado a medio aplicar: ningun libro de este venue se da por bueno
                                salud["mal_formados"][v.venue] += 1
                                LOGGER.warning("libro_mal_formado venue=%s error=%s: %s", v.venue, type(exc).__name__, exc)
                                for lib in libros.values():
                                    if lib.valido or lib.buffer:
                                        lib.invalida(ahora, f"mensaje que no se entiende: {type(exc).__name__}: {exc}", "source_failure")
                        elif ahora < ultimo:  # el reloj retrocedio: lo que lleva callada se cuenta en el nuevo
                            ultimo = recibido[v.venue] = ahora
                        if ahora - ultimo > SILENCIO_S:
                            raise Silencio(f"{v.venue} sin un mensaje en {SILENCIO_S:.0f} s")
                        enfermo = False
                        for lib in libros.values():
                            if not lib.valido:
                                enfermo, lib.pedido = True, min(lib.pedido, ahora)  # y si el reloj retrocede, en el nuevo
                                if not v.rest and _toca_pedir(lib, ahora):
                                    lib.resuscribir, lib.pedido, lib.pedidos = False, ahora, lib.pedidos + 1
                                    for s in (suscripciones(v, (lib.activo,), baja=True)
                                              + suscripciones(v, (lib.activo,), latido=False)):
                                        await ws.send(s)
                            if v.rest and not lib.pidiendo:
                                if not lib.valido and lib.foto_rest is None and lib.buffer:
                                    lib.pidiendo = True
                                    tareas.add(t := asyncio.create_task(_foto_rest(cliente, v, lib, False)))
                                    t.add_done_callback(tareas.discard)
                                elif _refresco_toca(lib, ahora):
                                    lib.refresco, lib.pidiendo, lib.pedido = [], True, ahora
                                    tareas.add(t := asyncio.create_task(_foto_rest(cliente, v, lib, True)))
                                    t.add_done_callback(tareas.discard)
                        if enfermo:
                            abierta = min(abierta, ahora)
                            if malo := paciencia.atascado(v, libros, abierta, ahora):
                                raise Atasco(f"{malo.activo} sin libro ({malo.motivo}) con la conexion entregando")
                except asyncio.CancelledError:
                    ws.close_timeout = ADIOS_S  # CAP-10: nos vamos; no se esperan 5 s a que el venue devuelva el adios
                    raise
                finally:
                    if pinger is not None:
                        pinger.cancel()
        except asyncio.CancelledError:
            for t in tareas:
                t.cancel()
            raise
        except SaltoDeConexion as exc:
            ahora = time.time()
            for lib in libros.values():
                lib.invalida(ahora, f"salto de la conexion: {exc}", "sequence_discontinuity")
            LOGGER.warning("libro_salto_conexion venue=%s %s", v.venue, exc)
        except Silencio as exc:
            LOGGER.warning("libro_silencio venue=%s %s", v.venue, exc)
        except Atasco as exc:
            LOGGER.warning("libro_atascado venue=%s %s: se reconecta; la siguiente, a los %.0f s", v.venue, exc,
                           paciencia.espera)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("libro_disconnected venue=%s error=%s code=%s", v.venue, type(exc).__name__,
                           getattr(exc, "code", None))
        corte = min(ultimo, time.time())
        for lib in libros.values():
            if lib.valido or lib.buffer:
                _corta(lib, corte)
                lib.invalida(corte, "la conexion se cerro", "disconnect")
        for t in tareas:
            t.cancel()
        salud["caidas"][v.venue] += 1
        intento = 0 if time.time() - conectado > 60 else intento + 1
        await asyncio.sleep(min(60.0, 2.0 ** intento) * random.uniform(0.5, 1.0))


# --------------------------------------------------------------------------------------------- la foto y su minuto
@dataclass(frozen=True)
class Corto:
    """CAP-9 · lo que le falta a un minuto en los nueve venues y por que."""

    segundos: int
    evidencia: str
    motivo: str


class Almacen:
    """Las fotos de los minutos que aun no se escribieron; se escriben juntas con su cobertura y sus huecos."""

    def __init__(self, inicio: float) -> None:
        self.fotos: dict[int, list[tuple[Any, ...]]] = defaultdict(list)
        self.n_fotos: defaultdict[tuple[str, str, int], int] = defaultdict(int)
        self.proximo = int(inicio) // 60 * 60  # el primer minuto que falta escribir: el del arranque
        self.descartados: list[int] = []  # minutos tirados porque la base no aceptaba: se declaran al volver
        self.escrito = time.time()
        self.apartado = 0.0  # CAP-9: cuando se aparto el ultimo minuto que la base rechazo
        # CAP-9: (minuto, transaccion, filas de cobertura, fotos) del ultimo que se mando: si la respuesta de su COMMIT se pierde, con esto
        # se le pregunta a la base si entro.
        self.tanteo: tuple[int, str, int, int] | None = None
        self.corto: dict[int, Corto] = {}  # minutos a los que les falta algo que sus tramos no saben, hasta que se declaran
        self.dicho: str | None = None  # la transaccion que los declaraba
        self.reposicion: deque[tuple[Any, ...]] = deque(maxlen=MINUTOS_TOPE * len(VENUES) * len(ACTIVOS))  # L67


def _corta(lib: Libro, t: float) -> None:
    """Lo cubierto por este libro acaba en `t`, el ultimo mensaje de su conexion, aunque se sepa mas tarde."""
    if lib.valido:
        lib.cob.corta(t)


def _hasta(lib: Libro, salud: dict[str, Any], ahora: float) -> float:
    """Hasta cuando se sabe que la conexion de este libro entregaba: su ultimo mensaje (sin apuntar, ahora)."""
    return min(ahora, salud.get("recibido", {}).get(lib.venue, ahora))


def _segundos(lib: Libro, minuto: int, hasta: float) -> tuple[int, float]:
    """Los segundos cubiertos del minuto: con el libro valido y a no mas de LIBRO_TARDE_S de la bolsa. Y el peor retraso de los que no
    cuentan por eso (0: ninguno)."""
    ratos = [(a / 1000, b / 1000, peor / 1000) for a, b, peor in lib.retraso.tramos(int(hasta * 1000))
             if a < b and b > minuto * 1000 and a < (minuto + 60) * 1000]
    return lib.cob.segundos(minuto, hasta, [x[:2] for x in ratos]), max((x[2] for x in ratos), default=0.0)


def con_fotos(segundos: int, fotos: int) -> int:
    """CAP-10 · un minuto sin sus fotos no dice que se oyo entero. Si el reloj salta adelante, los minutos saltados se cierran antes de que el
    fotografo despierte y corte los tramos, y salian con 60 s sin una foto. En 7 dias de 140, los 115.004 minutos de 60 s tienen las suyas."""
    return min(59, fotos * FOTO_S) if segundos == 60 and fotos < 60 // FOTO_S else segundos


def fotografia(libros: list[Libro], alm: Almacen, g: int) -> None:
    """CIN1-R (CIN1-N5): un libro valido que lleva mas de RANCIA_S sin aplicar ningun cambio (el ultimo, por la hora del venue o por la nuestra, la que
    sea mas tarde) esta parado, aunque su conexion siga entregando lo de los otros: Coinbase BTC, 2026-12-15 00:26-02:35Z. Deja de valer: no se
    guarda ni se publica, su tiempo es hueco, y vuelve con el libro entero que se pide otra vez (`resuscribir`). Uno quieto pero vivo aplica
    los mensajes de su venue aunque no muevan ningun nivel. En 6 h de los nueve venues el mas quieto estuvo 2,83 s."""
    from app.libro_honda import RANCIA_S  # tarde: app.libro_honda importa de aqui
    for lib in libros:
        if not lib.valido:
            continue
        if (parado := g - (oido := max(lib.ts_ms, lib.rx_ms) / 1000)) > RANCIA_S:
            lib.cob.corta(oido + LIBRO_TARDE_S)  # se sabe ahora, pero lo cubierto acaba con lo ultimo que se oyo de el
            lib.invalida(float(g), f"parado: {parado:.0f} s sin ningun cambio con la conexion entregando", "source_failure")
            continue
        f = foto(lib, g)
        if f is None:
            lib.invalida(float(g), "el alcance no cubre el mejor nivel al paso de la foto", "source_failure")
            continue
        alm.fotos[g // 60 * 60].append(f)
        alm.n_fotos[(lib.venue, lib.activo, g // 60 * 60)] += 1


def repetido(alm: Almacen, desde: float, hasta: float) -> None:
    """CAP-9 · el reloj volvio de `hasta` a `desde`: esos segundos ya estan fotografiados con lo de la primera vez, y los de verdad, que pasan
    ahora, no se guardan. Sus minutos dejan de estar enteros y lo dicen, tambien los ya escritos (declara_cortos)."""
    motivo = f"el reloj del servidor retrocedio {hasta - desde:.0f} s y ese rato, ya fotografiado, paso otra vez sin fotos"
    for m in range(int(desde) // 60 * 60, int(hasta), 60):
        ya = alm.corto.get(m)
        seg = min(60, (ya.segundos if ya else 0) + math.ceil(min(hasta, m + 60) - max(desde, m)))
        alm.corto[m] = Corto(seg, "collector_outage", ya.motivo if ya else motivo)


async def fotografo(libros: list[Libro], alm: Almacen) -> None:
    """Cada segundo en punto. Si despierta tarde, ese tiempo no se cubre en NINGUN libro (cada libro cierra su tramo
    en el segundo que tocaba y lo reabre ahora) y no fotografia: un libro que nadie estaba atendiendo no se fotografia
    como si estuviera al dia.
    CAP-9: la rejilla no retrocede con el reloj. Un segundo fotografiado dos veces choca con la clave de libro_foto, y con el caia su
    minuto entero. Se espera a que el reloj vuelva a su sitio, mirandolo cada segundo por si salta otra vez, y si el paso es de mas de
    PASO_ATRAS_S se dice y se declara el rato."""
    siguiente, visto = int(time.time()) + 1, 0.0
    while True:
        await asyncio.sleep(min(1.02, max(0.0, siguiente + 0.02 - time.time())))
        ahora = time.time()
        visto, antes = ahora, visto
        if ahora < siguiente:
            if ahora < antes and siguiente - ahora > PASO_ATRAS_S:
                LOGGER.warning("libro_reloj_atras segundos=%.1f: no se fotografia hasta que el reloj vuelva a su sitio, y ese rato se declara",
                               siguiente - ahora)
                repetido(alm, ahora, float(siguiente))
            continue
        g, siguiente = siguiente, int(ahora) + 1
        if ahora - g > RETRASO_MAX_S:
            for lib in libros:
                if lib.valido:
                    lib.cob.cierra(float(g))
                    lib.cob.abre(ahora)
            LOGGER.warning("libro_fotografo_tarde retraso=%.2fs", ahora - g)
            continue
        if g % FOTO_S == 0:
            fotografia(libros, alm, g)


FOTO_SQL = """INSERT INTO libro_foto(ts,venue,symbol,ts_libro,compra,venta,paso,compra_nivel,compras,venta_nivel,ventas,
                                     alcance_compra,alcance_venta)
              VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::numeric[],$10,$11::numeric[],$12,$13)"""
COBERTURA_SQL = """
INSERT INTO libro_cobertura(ts,venue,symbol,segundos,fotos,saltos,resincronizaciones,reconexiones)
SELECT * FROM unnest($1::timestamptz[],$2::text[],$3::text[],$4::smallint[],$5::smallint[],$6::smallint[],
                     $7::smallint[],$8::smallint[])
ON CONFLICT (symbol,ts,venue) DO UPDATE SET
  -- otro proceso escribio ESTE minuto (se reinicio dentro de el): sus tramos no se solapan, se suman, y entre los dos
  -- hubo un hueco, asi que nunca es 60
  segundos=least(59, libro_cobertura.segundos + EXCLUDED.segundos), fotos=libro_cobertura.fotos + EXCLUDED.fotos,
  saltos=libro_cobertura.saltos + EXCLUDED.saltos,
  resincronizaciones=libro_cobertura.resincronizaciones + EXCLUDED.resincronizaciones,
  reconexiones=libro_cobertura.reconexiones + EXCLUDED.reconexiones, escrito=now()
"""


def _ts(segundos: int) -> datetime:
    return datetime.fromtimestamp(segundos, UTC)


async def declara_hueco(conn: asyncpg.Connection, venue: str, activo: str, desde: int, hasta: int, evidencia: str,
                        motivo: str) -> None:
    """[desde, hasta) en segundos de epoch, alineado a minuto. Un hueco contiguo al anterior del mismo tipo lo
    alarga en vez de abrir otra fila."""
    await DG.declara_hueco(conn, "libro", venue, VENUES[venue].mercado, activo, evidencia, _ts(desde), _ts(hasta),
                           motivo[:500])


async def rebaja_parados(conn: asyncpg.Connection, venue: str, activo: str, segundos: dict[datetime, int]) -> None:
    """CAB-2 (CIN1-N5), para scripts/libro_parado.py: los segundos que valen de un minuto cuyo libro estaba parado. Solo baja: un minuto con
    hueco no dice 60. `escrito` se mueve, que es como el archivo sabe que la fila cambio."""
    await conn.execute("""UPDATE libro_cobertura c SET segundos = x.segundos, escrito = now()
                            FROM unnest($1::timestamptz[], $2::int[]) AS x(ts, segundos)
                           WHERE c.symbol = $3 AND c.venue = $4 AND c.ts = x.ts AND c.segundos > x.segundos""",
                       list(segundos), list(segundos.values()), activo, venue)


async def devuelve_cobertura(conn: asyncpg.Connection, filas: list[str]) -> None:
    """Las de una copia de rebaja_parados, con sus segundos de antes. `escrito` es la hora de deshacer: con la de antes, el archivo del nodo se
    quedaba para siempre con los segundos bajados (CRUZ1-N1, como OPE1-N8 en la cinta). Las que la poda ya se llevo no vuelven."""
    await conn.execute("""UPDATE libro_cobertura c SET segundos = v.segundos, escrito = now()
                            FROM json_populate_recordset(NULL::libro_cobertura, $1::json) v
                           WHERE c.symbol = v.symbol AND c.ts = v.ts AND c.venue = v.venue""", "[" + ",".join(filas) + "]")


def _evidencia(lib: Libro, minuto: int, inicio: float, apagando: bool, tarde: bool = False) -> str:
    if minuto < int(inicio) // 60 * 60 + 60 or apagando:
        return "collector_outage"
    for e in ("sequence_discontinuity", "source_failure", "disconnect"):
        if e in lib.causas.get(minuto, ()):
            return e
    return "source_failure" if tarde else "disconnect"  # tarde: la conexion entregaba y lo que no valia era el libro


async def escribe_minuto(conn: asyncpg.Connection, alm: Almacen, libros: list[Libro], minuto: int, ahora: float,
                         inicio: float, salud: dict[str, Any], *, apagando: bool = False) -> int:
    """Las fotos, la cobertura y los huecos de UN minuto, en la transaccion del que llama. Devuelve los huecos."""
    # LG1: una foto posterior al ultimo mensaje es la de un libro que ya no se actualizaba: no se guarda ni se cuenta.
    por_clave = {(lib.venue, lib.activo): lib for lib in libros}
    fotos, muertas = [], defaultdict(int)
    for f in alm.fotos.get(minuto, []):
        lib = por_clave.get((f[1], f[2]))
        if lib is None or lib.cob.cubre(f[0].timestamp(), _hasta(lib, salud, ahora)):
            fotos.append(f)
        else:
            muertas[(f[1], f[2])] += 1
    if fotos:
        await conn.executemany(FOTO_SQL, fotos)
    filas, huecos, corto = [], [], alm.corto.get(minuto)
    for lib in libros:
        oidos, tarde = _segundos(lib, minuto, _hasta(lib, salud, ahora))
        n = alm.n_fotos.get((lib.venue, lib.activo, minuto), 0) - muertas[(lib.venue, lib.activo)]
        seg = con_fotos(oidos, n)
        sin_fotos = f"{n} fotos de {60 // FOTO_S}: el reloj del servidor salto adelante o no se fotografio" if seg < oidos else ""
        filas.append((_ts(minuto), lib.venue, lib.activo, seg, n,
                      lib.saltos.get(minuto, 0), lib.resyncs.get(minuto, 0),
                      salud["reconexiones"].get((lib.venue, minuto), 0)))
        if corto:
            filas[-1] = (*filas[-1][:3], seg := min(seg, 60 - corto.segundos), *filas[-1][4:])
        if seg < 60:
            huecos.append((lib, seg, tarde, sin_fotos))
    await conn.execute(COBERTURA_SQL, *map(list, zip(*filas, strict=True)))
    for lib, seg, tarde, sin_fotos in huecos:
        motivos = [lib.motivo] if lib.motivo else []
        if sin_fotos:
            motivos.append(sin_fotos)
        if corto:
            motivos.append(corto.motivo)
        if tarde:
            motivos.append(f"hasta {tarde:.1f} s por detras de la bolsa; a mas de {LIBRO_TARDE_S:.0f} no cuenta")
        evidencia = corto.evidencia if corto else _evidencia(lib, minuto, inicio, apagando or bool(sin_fotos), tarde > 0)
        await declara_hueco(conn, lib.venue, lib.activo, minuto, minuto + 60, evidencia,
                            f"libro: minuto con {seg} s de 60 con libro valido de {lib.venue} ({'; '.join(motivos) or 'ok'})")
    alm.tanteo = (minuto, await conn.fetchval(XACTO_SQL), len(filas), len(fotos))
    return len(huecos)


async def _ya_entero(conn: asyncpg.Connection, alm: Almacen, minuto: int) -> bool:
    """CAP-9 · este minuto se mando antes y la respuesta de su COMMIT no llego: si la base lo confirmo, esta escrito. Repetirlo chocaba con sus
    propias fotos y, sin ellas, contaba su cobertura dos veces."""
    if alm.tanteo is None or alm.tanteo[0] != minuto or not await entro(conn, alm.tanteo[1]):
        return False
    f = await conn.fetchrow("""SELECT (SELECT count(*) FROM libro_cobertura WHERE symbol = ANY($2::text[]) AND ts = $1) AS filas,
        (SELECT count(*) FROM libro_foto WHERE symbol = ANY($2::text[]) AND ts >= $1 AND ts < $1 + interval '1 minute') AS fotos""",
                            _ts(minuto), list(ACTIVOS))
    entero = f["filas"] >= alm.tanteo[2] and f["fotos"] >= alm.tanteo[3]
    LOGGER.warning("libro_commit_sin_respuesta minuto=%s: la base lo confirmo, filas=%d fotos=%d%s", _ts(minuto).isoformat(), f["filas"],
                   f["fotos"], "" if entero else f" y se mandaron {alm.tanteo[2]} y {alm.tanteo[3]}")
    return entero


def del_dato(exc: Exception) -> bool:
    """CAP-9 · ¿rechaza la base (o el driver) lo que lleva el minuto, y lo rechazara siempre? Sin particion no: la hace otro servicio y el
    minuto espera. Todo lo demas, incluido lo que no se conoce, es de la base y se retiene."""
    if isinstance(exc, asyncpg.CheckViolationError):
        return "no partition of relation" not in str(exc)
    return isinstance(exc, (asyncpg.DataError, asyncpg.IntegrityConstraintViolationError)) or (
        isinstance(exc, (ValueError, TypeError, ArithmeticError)) and not isinstance(exc, asyncpg.InterfaceError))


async def declara_cortos(pool: asyncpg.Pool, own: ServiceOwnership | None, alm: Almacen, libros: list[Libro]) -> None:
    """CAP-9 · los minutos de `corto` que ya no se van a escribir (apartados, o escritos antes de que el reloj retrocediera): su hueco y, si
    tienen fila, sus segundos: un minuto con hueco no dice 60. Los que aun no se han escrito lo llevan al escribirse (escribe_minuto)."""
    suyos = {m: c for m, c in sorted(alm.corto.items()) if m < alm.proximo}
    if not suyos:
        return
    async with pool.acquire() as conn:
        if not await entro(conn, alm.dicho):
            async with fenced_transaction(conn, own):
                await conn.execute("""UPDATE libro_cobertura c SET segundos = 60 - x.menos, escrito = now()
                                        FROM unnest($1::timestamptz[], $2::int[]) AS x(ts, menos)
                                       WHERE c.symbol = ANY($3::text[]) AND c.ts = x.ts AND c.segundos > 60 - x.menos""",
                                   [_ts(m) for m in suyos], [c.segundos for c in suyos.values()], list(ACTIVOS))
                tramos: list[list[Any]] = []
                for m, c in suyos.items():
                    if tramos and tramos[-1][1] == m and tramos[-1][2:] == [c.evidencia, c.motivo]:
                        tramos[-1][1] = m + 60
                    else:
                        tramos.append([m, m + 60, c.evidencia, c.motivo])
                for desde, hasta, evidencia, motivo in tramos:
                    for lib in libros:
                        await declara_hueco(conn, lib.venue, lib.activo, desde, hasta, evidencia, f"libro: {motivo}")
                alm.dicho = await conn.fetchval(XACTO_SQL)
    alm.dicho = None
    for m in suyos:
        del alm.corto[m]
    alm.escrito = time.time()


def recoge_reposicion(alm: Almacen, libros: list[Libro], minuto: int, ahora: float, salud: dict[str, Any]) -> None:
    """L67 · las filas de libro_reposicion de un minuto que se acaba de escribir, a la cola de app/libro_reposicion.py. Sin un
    segundo valido, o si la cuenta fallo, no hay fila: el hueco es el del minuto, ya declarado. Con un corte dentro nunca son
    60 s, aunque libro_cobertura diga 60 (la foto REST que Binance casa sin dejar de valer)."""
    for lib in libros:
        try:
            lib.rep.rueda(lib, minuto + 60)
            m = lib.rep.cerrados.pop(minuto, None)
            seg = con_fotos(_segundos(lib, minuto, _hasta(lib, salud, ahora))[0], alm.n_fotos.get((lib.venue, lib.activo, minuto), 0))
            if m is None or not seg:
                continue
            (c_mas, c_menos, c_n, c_entra, c_sale), (v_mas, v_menos, v_n, v_entra, v_sale) = m.cuentas
            alm.reposicion.append((
                _ts(minuto), lib.venue, lib.activo, min(seg, 59) if m.roto else seg, m.banda_entera, c_n, v_n,
                m.inicio[0], m.fin[0], c_mas, c_menos, c_entra, c_sale,
                m.inicio[1], m.fin[1], v_mas, v_menos, v_entra, v_sale))
        except Exception:
            LOGGER.exception("libro_reposicion_sin_fila venue=%s activo=%s minuto=%d", lib.venue, lib.activo, minuto)


def _olvida(alm: Almacen, libros: list[Libro], minuto: int, salud: dict[str, Any]) -> None:
    alm.fotos.pop(minuto, None)
    alm.corto.pop(minuto, None)
    for lib in libros:
        for m in [m for m in lib.rep.cerrados if m <= minuto]:
            del lib.rep.cerrados[m]
        alm.n_fotos.pop((lib.venue, lib.activo, minuto), None)
        for d in (lib.saltos, lib.resyncs, lib.causas):
            for m in [m for m in d if m <= minuto]:  # un corte se apunta en el minuto de su ultimo mensaje
                del d[m]
        lib.cob.poda(minuto - 60)
        lib.retraso.poda((minuto - 60) * 1000)
    for clave in [k for k in salud["reconexiones"] if k[1] <= minuto]:
        del salud["reconexiones"][clave]


async def vuelca(pool: asyncpg.Pool, own: ServiceOwnership | None, alm: Almacen, libros: list[Libro], ahora: float,
                 inicio: float, salud: dict[str, Any], *, apagando: bool = False) -> bool | None:
    """Escribe los minutos cerrados (al apagar, tambien el que estaba en curso, con lo que llego a cubrir). Cada minuto
    en SU transaccion: o entra entero (fotos, cobertura y huecos) o no entra y se reintenta. Devuelve False si un
    minuto no entro (queda retenido: el intento fallido del guardian) y None si no hubo fallo. Un minuto que acabo con
    la conexion de un libro valido callada espera hasta ESPERA_CORTE_S a que se sepa si es un corte (LG1).
    CAP-9: uno cuya respuesta se perdio no se repite si la base lo confirmo, y uno que la base rechaza por lo que lleva se aparta y se
    declara: los de detras entran."""
    try:
        await declara_cortos(pool, own, alm, libros)
    except ServiceOwnershipLost:
        raise
    except Exception:
        LOGGER.exception("libro_huecos_sin_declarar minutos=%d", len(alm.corto))  # se repite en la vuelta siguiente
    limite = int(ahora) // 60 * 60 if apagando else int(ahora - CIERRE_S - 60) // 60 * 60
    while alm.proximo <= limite:
        minuto = alm.proximo
        if not apagando and ahora < minuto + 60 + ESPERA_CORTE_S and any(
                lib.valido and _hasta(lib, salud, ahora) < minuto + 60 for lib in libros):
            return None
        try:
            async with pool.acquire() as conn:
                if alm.descartados:  # el que se tiro pudo entrar antes: entonces no falta
                    alm.descartados = [m for m in alm.descartados if not await _ya_entero(conn, alm, m)]
                if not await _ya_entero(conn, alm, minuto):
                    async with fenced_transaction(conn, own):
                        for m in alm.descartados:
                            for lib in libros:
                                await declara_hueco(conn, lib.venue, lib.activo, m, m + 60, "queue_full",
                                                    "libro: minuto tirado de la memoria porque la base no aceptaba")
                        await escribe_minuto(conn, alm, libros, minuto, ahora, inicio, salud,
                                             apagando=apagando and minuto == limite)
        except ServiceOwnershipLost:
            raise
        except Exception as exc:
            if del_dato(exc):
                LOGGER.exception("libro_minuto_apartado minuto=%s: la base rechaza lo que lleva; se declara y se sigue con el siguiente",
                                 _ts(minuto).isoformat())
                _olvida(alm, libros, minuto, salud)
                alm.apartado = ahora
                alm.corto[minuto] = Corto(1, "source_failure", f"la base rechazo lo que llevaba el minuto ({type(exc).__name__}) y no se guardo")
                alm.proximo = minuto + 60
                return await vuelca(pool, own, alm, libros, ahora, inicio, salud, apagando=apagando)
            LOGGER.exception("libro_flush_failed minuto=%s pendientes=%d", _ts(minuto).isoformat(),
                             (limite - minuto) // 60 + 1)
            if (limite - minuto) // 60 + 1 > MINUTOS_TOPE:
                alm.descartados.append(minuto)
                _olvida(alm, libros, minuto, salud)
                alm.proximo = minuto + 60
            return False
        alm.descartados = []
        recoge_reposicion(alm, libros, minuto, ahora, salud)
        _olvida(alm, libros, minuto, salud)
        alm.proximo = minuto + 60
        alm.escrito = time.time()
    return None


async def declara_parada_anterior(pool: asyncpg.Pool, own: ServiceOwnership | None, inicio: float) -> int:
    """Al arrancar: lo que va del ultimo minuto escrito de cada libro hasta este arranque no lo escucho nadie: se
    declara (collector_outage), no se rellena. Sin filas previas no hay nada que declarar."""
    primero = int(inicio) // 60 * 60
    declarados = 0
    async with pool.acquire() as conn:
        ultimos = await conn.fetch("SELECT venue, symbol, max(ts) AS ultimo FROM libro_cobertura GROUP BY 1, 2")
        async with fenced_transaction(conn, own):
            for fila in ultimos:
                if fila["venue"] not in VENUES:
                    continue
                desde = int(fila["ultimo"].timestamp()) + 60
                if desde < primero:
                    await declara_hueco(conn, fila["venue"], fila["symbol"], desde, primero, "collector_outage",
                                        "libro: el servicio no corria; nadie escucho ese libro")
                    declarados += 1
    return declarados


async def escritor(pool: asyncpg.Pool, own: ServiceOwnership | None, alm: Almacen, libros: list[Libro],
                   inicio: float, salud: dict[str, Any], guardia: Guardian) -> None:
    while True:
        await asyncio.sleep(1.0)
        antes = alm.escrito
        fallo = await vuelca(pool, own, alm, libros, time.time(), inicio, salud) is False
        # Cada minuto cerrado entra en su transaccion, con fotos o sin ellas: un minuto confirmado es el progreso del
        # guardian. Una tabla bloqueada hace fallar la transaccion (lock_timeout) y no lo marca.
        if alm.escrito != antes:
            guardia.progreso()
        if fallo:
            # Remate R1 (R1-2): el minuto que no entro sigue en memoria (hasta MINUTOS_TOPE): retenido.
            guardia.intento(await base_contesta(pool, "libro_flush"), True)
        elif alm.escrito != antes:
            guardia.intento(True, False)
        elif time.time() < alm.proximo and await base_contesta(pool, "libro_flush"):
            guardia.progreso()  # CAP-9: el reloj retrocedio y hasta que vuelva no hay minuto que cerrar: la base contesta y no se retiene nada


# --------------------------------------------------------------------------------------------- el relevo en vivo
def texto(valor: Decimal) -> str:
    return "0" if valor == 0 else format(valor.normalize(), "f")


def carga_relevo(lib: Libro, base: Decimal, ahora: float) -> str:
    """El aviso de un libro: su escalera al paso base, hasta RELEVO_NIVELES niveles por lado, o su estado si no es
    valido. Si no cabe en un NOTIFY, se recorta a menos niveles y lo dice (`n`)."""
    e_ms = int(ahora * 1000)
    if not lib.valido:
        return json.dumps({"v": lib.venue, "s": lib.activo, "x": lib.motivo or "sin libro", "e": e_ms},
                          separators=(",", ":"))
    compra, venta = lib.mejores()  # type: ignore[misc]
    n = RELEVO_NIVELES
    while n >= 1:
        e = escalera(lib, base, n)
        if e is None:
            return json.dumps({"v": lib.venue, "s": lib.activo, "x": "sin alcance al paso base", "e": e_ms},
                              separators=(",", ":"))
        nc, cs, nv, vs = e
        # kc / kv: cuantos niveles CONOCIDOS trae cada lado desde el mejor (el alcance puede dar menos que n); dentro
        # de ellos, un nivel que no esta en la lista es un nivel vacio, y mas alla no se sabe. Niveles y cantidades con
        # str(): exacto y Decimal lo relee (la API sirve el texto canonico); normalizarlos aqui era ~1/3 del colector.
        carga = json.dumps({
            "v": lib.venue, "s": lib.activo, "t": lib.ts_ms, "r": lib.rx_ms, "e": e_ms, "p": texto(base),
            "b": texto(compra), "a": texto(venta), "kc": len(cs), "kv": len(vs),
            "c": [[str(nc - i * base), str(q)] for i, q in enumerate(cs) if q],
            "w": [[str(nv + i * base), str(q)] for i, q in enumerate(vs) if q],
        }, separators=(",", ":"))
        if len(carga.encode()) <= CARGA_MAX:
            return carga
        n //= 2
    return json.dumps({"v": lib.venue, "s": lib.activo, "x": "no cabe en un aviso", "e": e_ms}, separators=(",", ":"))


async def relevo(pool: asyncpg.Pool, libros: list[Libro], bases: dict[str, Decimal], salud: dict[str, Any]) -> None:
    """Cada RELEVO_S, un NOTIFY por libro que cambio (su escalera o que dejo de ser valido), en UN viaje a la base."""
    while True:
        await asyncio.sleep(RELEVO_S)
        ahora = time.time()
        cargas = []
        for lib in libros:
            if lib.cambiado:
                lib.cambiado = False
                cargas.append(carga_relevo(lib, bases[lib.activo], ahora))
        if not cargas:
            continue
        try:
            async with pool.acquire() as conn:
                await conn.execute(f"SELECT pg_notify('{CANAL}', x) FROM unnest($1::text[]) AS x", cargas)
            salud["avisos"] += len(cargas)
        except Exception:  # noqa: BLE001 - el relevo no para el colector
            salud["avisos_fallidos"] += len(cargas)
            LOGGER.exception("libro_relevo_fallo avisos=%d", len(cargas))


# --------------------------------------------------------------------------------------------- latido y retencion
def estado(libros: list[Libro], alm: Almacen, salud: dict[str, Any], ahora: float) -> tuple[str, str]:
    sin = [f"{lib.venue}:{lib.activo}" for lib in libros if not lib.valido]
    viejo = ahora - alm.escrito > 60 + CIERRE_S + 60
    aparta = ahora - alm.apartado <= 60 + CIERRE_S + 60  # si los rechaza todos, `escrito` avanza igual (sus huecos entran) y no se veria
    status = "ok" if not sin and not viejo and not aparta else "degraded"
    detail = (
        f"libros={len(libros) - len(sin)}/{len(libros)} "
        f"escritor={'parado' if viejo else 'aparta' if aparta else 'ok'} minutos_pendientes={(int(ahora) // 60 * 60 - alm.proximo) // 60} "
        f"avisos={salud['avisos']} avisos_fallidos={salud['avisos_fallidos']} caidas={sum(salud['caidas'].values())} "
        f"mal_formados={sum(salud['mal_formados'].values())} "
        f"fotos_rest_fallidas={sum(lib.fotos_fallidas for lib in libros)} "
        f"difs_descartadas={sum(lib.descartadas for lib in libros)}"
        f"{' sin=' + ','.join(sin) if sin else ''}"  # al final: es lo que el corte a 500 puede comerse
    )
    return status, detail[:500]


async def latido(pool: asyncpg.Pool, own: ServiceOwnership, libros: list[Libro], alm: Almacen,
                 salud: dict[str, Any]) -> None:
    while True:
        await asyncio.sleep(20)
        try:
            status, detail = estado(libros, alm, salud, time.time())
            async with pool.acquire() as conn:
                await heartbeat_owned(conn, own, SERVICIO, status=status, detail=detail)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("libro_heartbeat_failed")


async def poda(pool: asyncpg.Pool, own: ServiceOwnership) -> None:
    """La retencion, cada hora, por el mecanismo que ya existe: libro_foto por apply_temporal_retention (tira
    particiones enteras y recorta la del borde); libro_cobertura con DELETE de los minutos COMPLETOS. Los incompletos
    no se podan: son la prueba que K04 re-deriva de sus huecos."""
    s = get_settings()
    while True:
        await asyncio.sleep(60)
        try:
            async with pool.acquire() as conn:
                async with fenced_transaction(conn, own):
                    await conn.execute("SET LOCAL statement_timeout = '300s'")
                    await apply_temporal_retention(conn, "libro_foto", s.LIBRO_RETENTION_DAYS * 24)
                    await apply_temporal_retention(conn, "libro_honda", s.LIBRO_RETENTION_DAYS * 24)  # 151-A
                    await conn.execute(
                        "DELETE FROM libro_cobertura WHERE segundos = 60 AND ts < now() - make_interval(days => $1)",
                        s.LIBRO_RETENTION_DAYS)
        except ServiceOwnershipLost:
            raise
        except Exception:
            LOGGER.exception("libro_retention_failed")
        await asyncio.sleep(3540)


async def run() -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    # T4 B: el guardian comun (app/guardian.py), ANTES del cerrojo y del pool: un arranque colgado tambien se ve.
    # Remate R1 (R1-2): MINUTOS_TOPE minutos sin escribir se guardan en memoria; ese es el tope del guardian.
    guardia = Guardian(SERVICIO, topes={SERVICIO: MINUTOS_TOPE * 60.0}).arranca()
    try:
        await _corre(settings, guardia)
    finally:
        guardia.cierra()


async def _corre(settings: Any, guardia: Guardian) -> None:
    from app import libro_honda, libro_reposicion  # 151-A: la capa honda importa de aqui

    own = await acquire_service_lock(settings, SERVICIO)
    pool = await create_pool(settings, application_name="coinalyze-libro", ownership=own)
    inicio = time.time()
    try:
        async with pool.acquire() as conn:
            bases = {r["symbol"]: Decimal(r["paso"]) for r in await conn.fetch(
                "SELECT symbol, paso::text AS paso FROM orderflow_paso")}
        malos = [a for a in ACTIVOS if a not in bases or PASOS[a] % bases[a]]
        if malos:
            raise RuntimeError(f"el paso de la foto de {malos} no es multiplo del paso base de orderflow_paso")
        declarados = await declara_parada_anterior(pool, own, inicio)
        LOGGER.info("libro_start pasos=%s banda=%s foto_s=%d parada_anterior_declarada=%d",
                    {k: str(v) for k, v in PASOS.items()}, BANDA, FOTO_S, declarados)
    except BaseException:
        await pool.close()
        await own.close()
        raise
    libros = {v: {a: Libro(v, a) for a in ACTIVOS} for v in VENUES}
    todos = [lib for por_activo in libros.values() for lib in por_activo.values()]
    alm = Almacen(inicio)
    salud: dict[str, Any] = {"caidas": defaultdict(int), "mal_formados": defaultdict(int),
                             "reconexiones": defaultdict(int), "avisos": 0, "avisos_fallidos": 0, "recibido": {}}
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    cliente = httpx.AsyncClient(headers={"User-Agent": "coinalyze-libro"})
    lock_monitor = asyncio.create_task(monitor_service_lock(own), name="service-lock")
    tareas = [
        asyncio.create_task(fotografo(todos, alm), name="fotografo"),
        asyncio.create_task(escritor(pool, own, alm, todos, inicio, salud, guardia), name="escritor"),
        asyncio.create_task(relevo(pool, todos, bases, salud), name="relevo"),
        asyncio.create_task(latido(pool, own, todos, alm, salud), name="latido"),
        asyncio.create_task(poda(pool, own), name="poda"),
        *(asyncio.create_task(escucha(VENUES[v], libros[v], salud, cliente), name=v) for v in VENUES),
        asyncio.create_task(libro_honda.honda(libros, pool, own, cliente), name="honda"),
        asyncio.create_task(libro_reposicion.escritor(pool, own, alm, settings.LIBRO_REPOSICION_RETENTION_DAYS),
                            name="reposicion"),
    ]
    try:
        await wait_for_stop_or_lock_loss(stop, lock_monitor, critical_tasks=tuple(tareas))
    finally:
        # El instante en que se deja de escuchar, ANTES de cancelar nada: la cobertura acaba aqui.
        parando = time.time()
        conexiones.empieza_la_parada(pool)
        for lib in todos:
            _corta(lib, _hasta(lib, salud, parando))  # si habia un corte sin detectar, acaba en su ultimo mensaje
        for tarea in tareas:
            tarea.cancel()
        lock_monitor.cancel()
        await asyncio.gather(*tareas, lock_monitor, return_exceptions=True)
        await cliente.aclose()
        try:
            # El minuto en curso se escribe con lo que llego a cubrir y se declara: el proximo arranque declara lo que
            # nadie escucho desde el.
            await vuelca(pool, own, alm, todos, parando, inicio, salud, apagando=True)
        except Exception:
            LOGGER.exception("libro_drain_failed")
        try:
            await libro_reposicion.escribe(pool, own, alm)
        except Exception:
            LOGGER.exception("libro_reposicion_drain_failed")
        await pool.close()
        await own.close()


if __name__ == "__main__":
    asyncio.run(run())

"""LG1 · un mundo con el reloj de la prueba para los `escucha` de app/libro.py y app/orderflow.py: nada duerme de verdad.

`corre` lanza una corrutina en un bucle de asyncio cuyo reloj SALTA al siguiente temporizador en vez de esperarlo, con
time.time() atado a el (y movible: `reloj.salta`). Las conexiones son guiones: que manda el venue en cada segundo. Los
mensajes tienen la forma de los venues: los de Coinbase, Deribit y Binance se volvieron a mirar en vivo el 2026-12-22.
"""

from __future__ import annotations

import asyncio
import json
import time as _time
from types import SimpleNamespace

from websockets.exceptions import ConnectionClosedError


class Reloj:
    """La hora de pared: el reloj del bucle mas un desfase que la prueba puede mover (hacia atras tambien)."""

    def __init__(self, inicio: float) -> None:
        self.bucle: asyncio.AbstractEventLoop | None = None
        self.desfase = inicio

    def time(self) -> float:
        return self.desfase + (self.bucle.time() if self.bucle else 0.0)

    def salta(self, segundos: float) -> None:
        self.desfase += segundos


class _Bucle(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        super().__init__()
        self._t = 0.0
        real = self._selector.select

        def select(timeout=None):
            if timeout:
                self._t += timeout
            return real(0)

        self._selector.select = select

    def time(self) -> float:
        return self._t


def corre(modulo, monkeypatch, inicio: float, principal) -> None:
    """`principal(reloj)` con time.time() del modulo en el reloj de la prueba y sin azar en la espera de reconexion."""
    reloj = Reloj(inicio)
    monkeypatch.setattr(modulo, "time", SimpleNamespace(time=reloj.time, perf_counter=_time.perf_counter))
    monkeypatch.setattr(modulo.random, "uniform", lambda _a, _b: 1.0)
    bucle = _Bucle()
    reloj.bucle = bucle
    try:
        bucle.run_until_complete(principal(reloj))
    finally:
        pendientes = asyncio.all_tasks(bucle)
        for t in pendientes:
            t.cancel()
        bucle.run_until_complete(asyncio.gather(*pendientes, return_exceptions=True))
        bucle.close()


class Conexion:
    """Una conexion: `cola` son los mensajes ya llegados; `manda` los pone el guion del venue. Una conexion muerta calla y,
    `detecta` segundos despues, recv lanza lo que lanza websockets cuando no vuelve el pong (1006, sin trama de cierre)."""

    def __init__(self, venue: Venue) -> None:
        self.venue, self.cola, self.enviado = venue, asyncio.Queue(), []
        self.abierta = True

    async def __aenter__(self):
        await self.venue.abre(self)
        return self

    async def __aexit__(self, *_exc) -> bool:
        self.abierta = False
        return False

    async def send(self, texto: str) -> None:
        self.enviado.append((self.venue.reloj.time(), texto))
        await self.venue.recibe(self, texto)

    async def ping(self):
        """El pong vuelve al momento: esta conexion calla, pero no esta muerta (sondea, L73-R)."""
        pong = asyncio.get_running_loop().create_future()
        pong.set_result(0.0)
        return pong

    async def recv(self):
        m = await self.cola.get()
        if isinstance(m, BaseException):
            raise m
        return m

    def manda(self, m) -> None:
        if self.abierta:
            self.cola.put_nowait(m if isinstance(m, (str, BaseException)) else json.dumps(m))


def caida() -> ConnectionClosedError:
    return ConnectionClosedError(None, None)


class Venue:
    """Base de los guiones. `conexiones`: todas las que se abrieron."""

    def __init__(self, reloj: Reloj) -> None:
        self.reloj, self.conexiones = reloj, []

    def connect(self, *_a, **_k) -> Conexion:
        return Conexion(self)

    @property
    def viva(self) -> Conexion | None:
        return self.conexiones[-1] if self.conexiones and self.conexiones[-1].abierta else None

    async def abre(self, c: Conexion) -> None:
        self.conexiones.append(c)

    async def recibe(self, c: Conexion, texto: str) -> None:
        return None


class Coinbase(Venue):
    """Advanced Trade: foto por producto al suscribirse, `subscriptions` tras cada peticion, sequence_num de la conexion y
    ocho mensajes de golpe: los demas, {"type":"error","message":"rate limit exceeded"} sin sequence_num. Capturado el
    2026-12-22 con 1 y con 6 resuscripciones seguidas de ETH-USD (scripts-lg1/coinbase_vivo.py)."""

    CUBO, POR_S = 8, 8.0
    PRECIO = {"BTC-USD": 88000.0, "ETH-USD": 2900.0, "SOL-USD": 57.0}

    def __init__(self, reloj: Reloj, foto_mala=lambda c, prod, t: False) -> None:
        super().__init__(reloj)
        self.foto_mala = foto_mala  # (conexion, producto, hora) -> la foto sale con la venta vacia
        self.rechazos = 0

    async def abre(self, c: Conexion) -> None:
        await super().abre(c)
        c.seq, c.libro, c.latidos, c.saldo, c.visto = -1, set(), False, float(self.CUBO), self.reloj.time()

    def _manda(self, c: Conexion, canal: str, eventos: list) -> None:
        c.seq += 1
        c.manda({"channel": canal, "client_id": "", "timestamp": self._iso(), "sequence_num": c.seq, "events": eventos})

    def _iso(self) -> str:
        t = self.reloj.time()
        return _time.strftime("%Y-%m-%dT%H:%M:%S", _time.gmtime(int(t))) + f".{int(t % 1 * 1e9):09d}Z"

    async def recibe(self, c: Conexion, texto: str) -> None:
        t = self.reloj.time()
        c.saldo, c.visto = min(self.CUBO, c.saldo + (t - c.visto) * self.POR_S), t
        if c.saldo < 1:
            self.rechazos += 1
            c.manda({"type": "error", "message": "rate limit exceeded"})
            return
        c.saldo -= 1
        m = json.loads(texto)
        if m["channel"] == "heartbeats":
            c.latidos = True
        elif m["type"] == "unsubscribe":
            c.libro -= set(m["product_ids"])
        else:
            for p in m["product_ids"]:
                c.libro.add(p)
                q, mala = self.PRECIO[p], self.foto_mala(c, p, t)
                ups = [{"side": "bid", "event_time": self._iso(), "price_level": str(q - k), "new_quantity": "1"}
                       for k in range(1, 40)]
                if not mala:
                    ups += [{"side": "offer", "event_time": self._iso(), "price_level": str(q + k), "new_quantity": "1"}
                            for k in range(1, 40)]
                self._manda(c, "l2_data", [{"type": "snapshot", "product_id": p, "updates": ups}])
        self._manda(c, "subscriptions", [{"subscriptions": {"heartbeats": ["heartbeats"], "level2": sorted(c.libro)}}])

    async def late(self, cada: float = 0.5) -> None:
        """Un update por producto suscrito cada `cada` s, y heartbeats: la conexion entrega siempre."""
        n = 0
        while True:
            await asyncio.sleep(cada)
            n += 1
            if (c := self.viva) is None:
                continue
            for p in sorted(c.libro):
                self._manda(c, "l2_data", [{"type": "update", "product_id": p, "updates": [
                    {"side": "bid", "event_time": self._iso(), "price_level": str(self.PRECIO[p] - 1),
                     "new_quantity": str(1 + n % 7)}]}])
            if c.latidos and n % 2 == 0:
                self._manda(c, "heartbeats", [{"current_time": self._iso(), "heartbeat_counter": n}])

    def rompe(self, prod: str) -> None:
        """Lo del 2026-12-17: el venue vacia un lado del libro de `prod`."""
        self._manda(self.viva, "l2_data", [{"type": "update", "product_id": prod, "updates": [
            {"side": "offer", "event_time": self._iso(), "price_level": str(self.PRECIO[prod] + k), "new_quantity": "0"}
            for k in range(1, 40)]}])

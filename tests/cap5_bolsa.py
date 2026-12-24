"""CAP-5 · los futuros de Binance de mentira, detras de una linea estrecha: websockets de verdad en 127.0.0.1.

LA CINTA son los aggTrade reales de harness/checks/K108-flujo.jsonl.gz (15 min del 2026-10-17: precios, cantidades, lados y cuantas ejecuciones
lleva dentro cada uno), recorridos al ritmo que se pida. Sus ejecuciones sueltas (@trade) son ese mismo tamaño partido en `l - f + 1`.

LA BOLSA entrega a cada conexion lo que pide en la URL, y como la de verdad: aggTrade solo por /market/stream (por /stream conecta y no trae
nada), @trade y depth10 solo por /stream. Guarda lo que el cliente aun no ha leido y, pasado `tope` bytes, corta sin despedirse (1006).

LA LINEA es un proxy TCP: `retraso` s de ida, `bytes_s` para TODAS las conexiones juntas (lo peor para quien las parte en dos) y parones en que
no pasa nada."""

from __future__ import annotations

import asyncio
import collections
import contextlib
import gzip
import json
import random
import socket
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from websockets.asyncio.server import serve

PARES = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
FLUJO = Path(__file__).parent.parent / "harness" / "checks" / "K108-flujo.jsonl.gz"


@lru_cache
def reales() -> dict[str, list[dict]]:
    """par -> los aggTrade de futuros de Binance grabados, en orden."""
    out: dict[str, list[dict]] = {p: [] for p in PARES}
    with gzip.open(FLUJO, "rt") as f:
        for linea in f:
            x = json.loads(linea)
            if x["v"] == "binance_usdm" and "raw" in x:
                d = json.loads(x["raw"])["data"]
                out[d["s"]].append(d)
    return out


@dataclass(frozen=True)
class Junta:
    t: float  # segundos desde el principio de la cinta: su hora de la bolsa
    par: str
    a: int
    f: int  # el numero de su primera ejecucion
    p: str
    q: str
    vende: bool
    partes: tuple[str, ...]  # la cantidad de cada ejecucion

    @property
    def usd(self) -> float:
        return float(self.p) * float(self.q)


def _parte(q: str, k: int, azar: random.Random) -> tuple[str, ...]:
    """`q` en k trozos que suman lo mismo, en su ultimo decimal."""
    n = len(q.partition(".")[2])
    u = int(q.replace(".", ""))
    k = min(k, u)
    c = [0, *sorted(azar.sample(range(1, u), k - 1)), u] if k > 1 else [0, u]
    return tuple(f"{(b - a) // 10 ** n}.{(b - a) % 10 ** n:0{n}d}" if n else str(b - a) for a, b in zip(c, c[1:], strict=False))


def cinta(semilla: int, tramos: list[tuple[float, float, tuple[float, float, float]]]) -> list[Junta]:
    """`tramos`: (desde, hasta, operaciones juntas por segundo de cada par). Sin `par` en un tramo, 0."""
    azar, out = random.Random(semilla), []
    for i, par in enumerate(PARES):
        real, a = reales()[par], 1_000_000 * (i + 1)
        de, f = azar.randrange(len(real)), 50_000_000 * (i + 1)
        for desde, hasta, ritmo in tramos:
            for t in sorted(azar.uniform(desde, hasta) for _ in range(round(ritmo[i] * (hasta - desde)))):
                d = real[(de := de + 1) % len(real)]
                partes = _parte(d["q"], d["l"] - d["f"] + 1, azar)
                a, f = a + 1, f + len(partes)
                out.append(Junta(t, par, a, f - len(partes), d["p"], d["q"], d["m"], partes))
    return sorted(out, key=lambda j: j.t)


def _ms(t0: float, t: float) -> int:
    return int((t0 + t) * 1000)


def mensajes(j: Junta, canal: str, t0: float) -> list[tuple[float, str]]:
    """[(cuando sale, texto)] de esa operacion por ese canal. La junta sale 0,15 s despues: es lo que tarda en la grabacion."""
    T, pre = _ms(t0, j.t), j.par.lower()
    if canal == "aggTrade":
        return [(j.t + .15, json.dumps({"stream": f"{pre}@aggTrade", "data": {
            "e": "aggTrade", "E": T + 150, "a": j.a, "s": j.par, "p": j.p, "q": j.q, "nq": j.q, "f": j.f, "l": j.f + len(j.partes) - 1, "T": T,
            "m": j.vende, "st": 1}}, separators=(",", ":")))]
    return [(j.t, json.dumps({"stream": f"{pre}@trade", "data": {
        "e": "trade", "E": T, "T": T, "s": j.par, "t": j.f + i, "p": j.p, "q": q, "X": "MARKET", "m": j.vende}}, separators=(",", ":")))
        for i, q in enumerate(j.partes)]


def foto(par: str, t0: float, t: float) -> tuple[float, str]:
    ms, px = _ms(t0, t), float(reales()[par][0]["p"])
    paso, n = (.1, 2) if par == "BTCUSDT" else (.01, 2)
    lado = [[[f"{px + s * paso * (i + 1):.{n}f}", f"{(ms // 100 + 37 * i) % 9000 / 1000:.3f}"] for i in range(10)] for s in (-1, 1)]
    return t, json.dumps({"stream": f"{par.lower()}@depth10@100ms", "data": {
        "e": "depthUpdate", "E": ms, "T": ms, "s": par, "U": 9_000_000_000_000 + ms % 10 ** 9, "u": 9_000_000_000_900 + ms % 10 ** 9,
        "pu": 9_000_000_000_000 + ms % 10 ** 9 - 1, "b": lado[0], "a": lado[1]}}, separators=(",", ":"))


def guion(ops: list[Junta], canal: str, t0: float, desde: float, hasta: float, fotos_s: float = 10.0) -> list[tuple[float, str]]:
    if canal == "depth10@100ms":
        return [foto(p, t0, desde + i / fotos_s) for i in range(int((hasta - desde) * fotos_s)) for p in PARES]
    return sorted((m for j in ops for m in mensajes(j, canal, t0)), key=lambda m: m[0])


def bytes_s(msgs: list[tuple[float, str]], ventana: float = 5.0) -> float:
    """Los bytes por segundo de la peor `ventana`, con la cabecera de cada trama."""
    peor, suma, cola = 0, 0, collections.deque()
    for t, m in msgs:
        n = len(m) + (2 if len(m) < 126 else 4)
        cola.append((t, n))
        suma += n
        while cola[0][0] <= t - ventana:
            suma -= cola.popleft()[1]
        peor = max(peor, suma)
    return peor / ventana


@dataclass
class Bolsa:
    ops: list[Junta]
    t0: float  # reloj de verdad del segundo 0 de la cinta
    fin: float  # hasta que segundo manda
    tope: int = 4_000_000
    fotos_s: float = 10.0
    muda: tuple[str, ...] = ()  # canales que conectan y no entregan
    corta: list[tuple[float, str]] = field(default_factory=list)  # (segundo, canal): corta la conexion que lo lleva
    nada_mas_abrir: bool = False  # corta tras el primer mensaje
    calla: tuple[float, float] = (0.0, 0.0)  # la bolsa parada: entre esos segundos no manda nada por ninguna conexion
    dicho: list[tuple[float, str, str]] = field(default_factory=list)  # (segundo, canales, que)

    async def atiende(self, ws) -> None:
        ruta = ws.request.path
        canales = sorted({x.partition("@")[2] for x in ruta.partition("streams=")[2].split("/")})
        nuevo, quien = "/market/" in ruta, "+".join(canales)
        ws.transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65_536)
        dice = lambda que: self.dicho.append((round(time.time() - self.t0, 2), quien, que))  # noqa: E731
        dice("abre")
        ahora, trae = time.time() - self.t0, [c for c in canales if c != "forceOrder" and c not in self.muda and (c == "aggTrade") == nuevo]
        sale = sorted((m for c in trae for m in guion(self.ops, c, self.t0, max(ahora, self.ops[0].t), self.fin, self.fotos_s)
                       if not self.calla[0] <= m[0] < self.calla[1]), key=lambda m: m[0])
        cola, hay, peso = collections.deque(), asyncio.Event(), 0
        cortes = sorted(t for t, c in self.corta if c in canales and t > ahora)

        async def produce() -> None:
            nonlocal peso
            for t, m in sale:
                if t < ahora:
                    continue
                while (falta := self.t0 + t - time.time()) > 0:  # nunca antes de su hora: el libro la lleva escrita
                    await asyncio.sleep(min(falta, .05))
                    if cortes and time.time() - self.t0 >= cortes[0]:
                        break
                if cortes and time.time() - self.t0 >= cortes[0]:
                    dice("corta a mano")
                    ws.transport.abort()
                    return
                cola.append(m)
                peso += len(m)
                hay.set()
                if peso > self.tope:
                    dice(f"corta: {len(cola)} sin leer")
                    ws.transport.abort()
                    return
        tarea = asyncio.create_task(produce())
        try:
            async with asyncio.TaskGroup() as g:
                g.create_task(self._cierre(ws))
                while True:
                    await hay.wait()
                    hay.clear()
                    while cola:
                        m = cola.popleft()
                        await ws.send(m)
                        peso -= len(m)
                        if self.nada_mas_abrir:
                            ws.transport.abort()
        except* Exception:  # noqa: BLE001 - el cliente se fue, o lo echamos
            pass
        finally:
            tarea.cancel()

    @staticmethod
    async def _cierre(ws) -> None:
        await ws.wait_closed()
        raise ConnectionError

    @contextlib.asynccontextmanager
    async def abierta(self, compression: str | None = None):
        async with serve(self.atiende, "127.0.0.1", 0, compression=compression, ping_interval=None, max_size=None, close_timeout=.2) as s:
            yield s.sockets[0].getsockname()[1]


@dataclass
class Linea:
    destino: int
    bytes_s: float
    retraso: float = .09
    parones: list[tuple[float, float]] = field(default_factory=list)  # (reloj de verdad, cuanto)
    pasados: int = 0
    _libre: float = 0.0

    async def _pasa(self, lee, escribe, frena: bool, cierra) -> None:
        cola: asyncio.Queue = asyncio.Queue(maxsize=64)

        async def entrega() -> None:
            while (x := await cola.get()) is not None:
                if (falta := x[0] - time.monotonic()) > .001:
                    await asyncio.sleep(falta)
                escribe.write(x[1])
                await escribe.drain()
        tarea = asyncio.create_task(entrega())
        try:
            while trozo := await lee.read(8_192):
                ahora = time.monotonic()
                if frena:
                    for desde, dura in self.parones:
                        if desde <= time.time() < desde + dura:
                            await asyncio.sleep(desde + dura - time.time())
                    ahora = time.monotonic()
                    self._libre = max(self._libre, ahora - .05) + len(trozo) / self.bytes_s
                    self.pasados += len(trozo)
                    if self._libre > ahora:
                        await asyncio.sleep(self._libre - ahora)
                await cola.put((time.monotonic() + self.retraso, trozo))
        except OSError:
            pass
        finally:
            tarea.cancel()
            cierra()  # un corte sin despedida: lo que iba por la linea se pierde

    async def _atiende(self, lee_c, escribe_c) -> None:
        await asyncio.sleep(2 * self.retraso)  # el saludo de TCP
        try:
            lee_b, escribe_b = await asyncio.open_connection("127.0.0.1", self.destino, limit=16_384)
        except OSError:
            escribe_c.transport.abort()
            return
        escribe_b.transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65_536)

        def cierra() -> None:
            escribe_b.transport.abort()
            escribe_c.transport.abort()
        await asyncio.gather(self._pasa(lee_b, escribe_c, True, cierra), self._pasa(lee_c, escribe_b, False, cierra), return_exceptions=True)

    @contextlib.asynccontextmanager
    async def abierta(self):
        s = await asyncio.start_server(self._atiende, "127.0.0.1", 0, limit=16_384)
        async with s:
            yield s.sockets[0].getsockname()[1]

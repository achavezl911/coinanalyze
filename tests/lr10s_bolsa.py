"""La bolsa falsa de LR10-S: una cinta conocida servida a los cuatro consumidores de verdad (contado y futuros, Binance y Bybit) con
reloj plantado, y las filas que el colector manda a la base. Lo oido se calcula aqui aparte, desde la cinta y lo entregado.

El tiempo de verdad es el de la bolsa. Nuestro reloj va `desfase` segundos por delante (o por detras, negativo)."""

from __future__ import annotations

import asyncio
import json
import math
import random
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import app.scalp_collector as sc
import app.ws_collector as ws

MONEDAS = ("BTC", "ETH", "SOL")
SIMBOLOS = tuple(f"{m}USDT_PERP.A" for m in MONEDAS)
VIAS = ("spot-binance", "spot-bybit", "futuros-binance", "futuros-bybit")


@dataclass(frozen=True)
class Op:
    ms: int
    moneda: str
    precio: float
    cantidad: float
    compra: bool


@dataclass
class Tramo:
    """Una conexion: abre en `abre` (segundos de la bolsa), sirve lo que se opera desde `sirve` y cae en `cae`: lo que no se ha leido
    para entonces se queda dentro. `retraso(t)`: lo que tarda en leerse una operacion de la hora t."""

    abre: float
    sirve: float
    cae: float
    retraso: Any = lambda _t: 0.05
    error: BaseException | None = None
    para: bool = False  # el proceso se para aqui y el tramo siguiente es de otro proceso


@dataclass
class Resultado:
    filas: dict[tuple[str, int], tuple] = field(default_factory=dict)  # (moneda, minuto) -> la fila que queda en la tabla
    leidas: list[list[Op]] = field(default_factory=list)  # por conexion, en el orden en que se leyeron
    guardadas: list[list[Op]] = field(default_factory=list)
    tiradas: dict[str, list[tuple[float, float]]] = field(default_factory=dict)  # moneda -> tramos de tiradas seguidas

    def oido(self, moneda: str, minuto: int) -> float:
        """Los segundos de ese minuto que se oyeron: de la primera a la ultima de cada conexion, menos lo tirado de esa moneda."""
        quita = self.tiradas.get(moneda, [])
        total = 0.0
        for ops in self.guardadas:
            if ops:
                a, b = max(minuto, ops[0].ms / 1000), min(minuto + 60, max(o.ms for o in ops) / 1000)
                total += max(0.0, b - a) - sum(max(0.0, min(b, y) - max(a, x)) for x, y in quita if b > a)
        return total


def cinta(semilla: int, desde: int, segundos: int, por_segundo: float = 3.0) -> list[Op]:
    azar = random.Random(semilla)
    ops, t = [], float(desde)
    while t < desde + segundos:
        moneda = azar.choices(MONEDAS, (6, 3, 1))[0]
        ops.append(Op(int(t * 1000), moneda, round(azar.uniform(90, 110), 2), round(azar.uniform(0.01, 200), 3), azar.random() < 0.5))
        t += azar.expovariate(por_segundo)
    return ops


def _mensajes(via: str, ops: list[Op]) -> str:
    if via.endswith("binance"):
        (o,) = ops
        return json.dumps({"stream": f"{o.moneda.lower()}usdt@aggTrade", "data": {
            "e": "aggTrade", "s": f"{o.moneda}USDT", "p": str(o.precio), "q": str(o.cantidad), "T": o.ms, "m": not o.compra}})
    par = f"{ops[0].moneda}USDT"
    return json.dumps({"topic": f"publicTrade.{par}", "ts": ops[-1].ms, "data": [
        {"s": par, "p": str(o.precio), "v": str(o.cantidad), "T": o.ms, "S": "Buy" if o.compra else "Sell"} for o in ops]})


class _Conexion:
    """Lo que el escritor necesita de asyncpg: guarda la fila con la regla de la tabla, «una fila guardada no encoge»."""

    def __init__(self, filas: dict) -> None:
        self.filas = filas

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    def transaction(self):
        return self

    async def execute(self, *_a, **_k):
        return None

    async def executemany(self, _sql, registros):
        for r in registros:
            if len(r) < 11:
                continue  # la combinada
            clave = (r[1][:3], int(r[0].timestamp()))
            vieja = self.filas.get(clave)
            n, s = (13, 14) if len(r) == 15 else (9, 10)
            if vieja is None or (vieja[n] <= r[n] and vieja[5] <= r[5] and vieja[6] <= r[6] and vieja[s] <= r[s]):
                self.filas[clave] = r

    def acquire(self):
        return self


class Bolsa:
    def __init__(self, monkeypatch, via: str, ops: list[Op], tramos: list[Tramo], desfase: float = 0.0, por_mensaje: int = 1) -> None:
        self.via, self.desfase, self.r = via, desfase, Resultado()
        self.futuros = via.startswith("futuros")
        self.venue = via.split("-")[1]
        self.modulo = sc if self.futuros else ws
        self.conn = _Conexion(self.r.filas)
        self.reloj = tramos[0].abre + desfase
        self.volcado = -math.inf
        self.procesos: list[list[tuple[float, list]]] = [[]]
        self.patch = monkeypatch
        seguidas: dict[str, tuple[float, float]] = {}
        self.r.tiradas = defaultdict(list)
        for t in tramos:
            pasos, leidas, guardadas = [], [], []
            dentro = [o for o in ops if o.ms >= t.sirve * 1000]
            grupos = [[o] for o in dentro] if por_mensaje == 1 else self._grupos(dentro, por_mensaje)
            cuando = t.abre
            for g in grupos:
                cuando = max(cuando, g[-1].ms / 1000 + t.retraso(g[-1].ms / 1000))  # se lee en orden
                if cuando >= t.cae:
                    break
                pasos.append((cuando + desfase, _mensajes(via, g)))
                for o in g:
                    leidas.append(o)
                    if -120_000 <= o.ms - int((cuando + desfase) * 1000) <= 2_000:
                        guardadas.append(o)
                        if o.moneda in seguidas:
                            self.r.tiradas[o.moneda].append(seguidas.pop(o.moneda))
                    else:
                        a, b = seguidas.get(o.moneda, (math.inf, -math.inf))
                        seguidas[o.moneda] = (min(a, o.ms / 1000), max(b, o.ms / 1000))
            pasos.append((t.cae + desfase, asyncio.CancelledError() if t.para else t.error or OSError("caida")))
            self.r.leidas.append(leidas)
            self.r.guardadas.append(guardadas)
            self.procesos[-1].append((t.abre + desfase, pasos))
            if t.para:
                self.procesos.append([])
        for moneda, tramo in seguidas.items():
            self.r.tiradas[moneda].append(tramo)
        monkeypatch.setattr(time, "time", lambda: self.reloj)

    @staticmethod
    def _grupos(ops: list[Op], n: int) -> list[list[Op]]:
        """Como Bybit: varias de una moneda en un mensaje, si van seguidas en menos de 100 ms."""
        abiertos: dict[str, list[Op]] = {}
        out = []
        for o in ops:
            if (g := abiertos.get(o.moneda)) and o.ms - g[0].ms > 100:
                out.append(abiertos.pop(o.moneda))
            g = abiertos.setdefault(o.moneda, [])
            g.append(o)
            if len(g) == n:
                out.append(abiertos.pop(o.moneda))
        return sorted([*out, *abiertos.values()], key=lambda g: g[-1].ms)

    async def _al(self, t: float) -> None:
        """Mueve el reloj hasta t, volcando cada 5 s como flush_minute."""
        if self.volcado == -math.inf:
            self.volcado = self.reloj
        while self.volcado + 5 <= t:
            self.volcado += 5
            self.reloj = max(self.reloj, self.volcado)
            await self.vuelca()
        self.reloj = max(self.reloj, t)

    async def vuelca(self, grace: float | None = None, fin: float | None = None) -> None:
        almacen = sc.TRADE_STORE if self.futuros else ws.STORE
        fotos = await (almacen.minute_snapshot() if grace is None else almacen.minute_snapshot(grace=grace))
        if not fotos:
            return
        if self.futuros:
            await sc._write_trade_rows(self.conn, "futures_trades_agg", fotos, realtime=False, fin=fin)
            await sc.TRADE_STORE.ack_minute(fotos)
        else:
            assert await ws._write_minute(self.conn, None, fotos, fin=fin)

    def _conecta(self, conexiones: list):
        bolsa = self

        class Ws:
            def __init__(self, abre, pasos):
                self.abre, self.pasos = abre, list(pasos)

            async def __aenter__(self):
                await bolsa._al(self.abre)
                return self

            async def __aexit__(self, *_a):
                return False

            async def send(self, _m):
                return None

            async def recv(self):
                t, cosa = self.pasos.pop(0)
                await bolsa._al(t)
                if isinstance(cosa, BaseException):
                    raise cosa
                return cosa

            def __aiter__(self):
                return self

            __anext__ = recv

        return lambda *_a, **_k: Ws(*conexiones.pop(0))

    async def corre(self) -> Resultado:
        dormir = asyncio.sleep

        async def sleep(_s, *_a, **_k):
            await dormir(0)

        async def nada(*_a, **_k):
            return None

        self.patch.setattr(asyncio, "sleep", sleep)
        if self.futuros:
            self.patch.setattr(sc.BOOK_STORE, "drop_exchange", nada)
            self.patch.setattr(sc, "persist_liquidation_feed_state", nada)
        for conexiones in self.procesos:
            if not conexiones:
                continue
            self.modulo.ESCUCHA[self.venue].__init__()  # otro proceso
            self.modulo.ESCUCHA[self.venue].venue = self.venue
            self.patch.setattr(self.modulo, "PROCESO_INICIADO", conexiones[0][0] - 1)
            if self.futuros:
                self.patch.setattr(sc, "TRADE_STORE", sc.TradeStore())
                self.patch.setattr(sc.websockets, "connect", self._conecta(conexiones))
                tarea = sc.binance_loop() if self.venue == "binance" else sc.bybit_loop()
            else:
                self.patch.setattr(ws, "STORE", ws.BucketStore())
                self.patch.setattr(ws, "connect", self._conecta(conexiones))
                tarea = (ws.binance_consumer if self.venue == "binance" else ws.bybit_consumer)(SIMBOLOS)
            try:
                await tarea
            except asyncio.CancelledError:
                pass
            await self.vuelca(grace=0.0, fin=self.reloj)
        return self.r


def segundos(via: str, fila: tuple) -> int:
    return fila[14] if via.startswith("spot") else fila[10]


def cuenta(via: str, fila: tuple) -> int:
    return fila[13] if via.startswith("spot") else fila[9]


def esperada(via: str, ops: list[Op]) -> dict[tuple[str, int], tuple]:
    """(moneda, minuto) -> las cifras de la fila, contadas de la cinta: compras, ventas, por tamano y cuantas."""
    out: dict[tuple[str, int], list] = {}
    for o in ops:
        usd, lado = o.precio * o.cantidad, 0 if o.compra else 1
        umbral = ws.WHALE_TRADE_THRESHOLD[o.moneda] if via.startswith("spot") else sc.LARGE_TRADE_THRESHOLD[f"{o.moneda}USDT_PERP.A"]
        f = out.setdefault((o.moneda, o.ms // 60_000 * 60), [0.0] * (8 if via.startswith("spot") else 4) + [0])
        f[lado] += usd
        if via.startswith("spot"):
            f[lado + (2 if usd >= umbral else 4 if usd >= 10_000 else 6)] += usd
        elif usd >= umbral:
            f[2 + lado] += usd
        f[-1] += 1
    return {k: tuple(v) for k, v in out.items()}

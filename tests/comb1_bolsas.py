"""Las dos bolsas falsas de COMB1: una cinta conocida servida a la vez a los dos consumidores de verdad de un colector, con sus volcados de
verdad y Postgres de verdad. Todo va en orden por un reloj plantado: cada mensaje, corte, volcado o reinicio acaba antes del siguiente.

El tiempo de verdad es el de cada bolsa. Nuestro reloj va `desfase[mercado]` segundos por delante de la suya (o por detras, negativo)."""

from __future__ import annotations

import asyncio
import json
import math
import random
import time
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field

import app.scalp_collector as sc
import app.ws_collector as ws

MERCADOS = ("binance", "bybit")
MONEDAS = ("BTC", "ETH", "SOL")
CRUCE_S, MUDA_S, MUDA_MONEDA_S = 1.0, 60.0, 180.0  # las holguras de app/escucha.py, dichas aqui aparte


@dataclass(frozen=True)
class Op:
    ms: int
    moneda: str
    precio: float
    cantidad: float
    compra: bool

    @property
    def usd(self) -> float:
        return self.precio * self.cantidad


@dataclass
class Conexion:
    """Sirve lo que se opera en su bolsa desde `sirve`; en `cae` (hora de su bolsa) se pierde lo que no se haya leido."""

    sirve: float
    cae: float = math.inf


@dataclass
class Mercado:
    ops: list[Op]
    conexiones: list[Conexion]
    retraso: object = lambda _op: 0.05  # segundos entre que se opera y se lee; una conexion se lee en orden
    cruce: object = lambda _op: 0.0  # lo que tarda en salir de la bolsa: por esto llegan cruzadas dos monedas
    desfase: float = 0.0


@dataclass
class Leido:
    """Lo que un proceso oyo por una conexion, en el orden en que lo leyo: (operacion, retraso con nuestro reloj, se guarda)."""

    ops: list[tuple[Op, float, bool]] = field(default_factory=list)


def mensaje(mercado: str, o: Op) -> str:
    par = f"{o.moneda}USDT"
    if mercado == "binance":
        return json.dumps({"stream": f"{par.lower()}@aggTrade", "data": {
            "e": "aggTrade", "s": par, "p": str(o.precio), "q": str(o.cantidad), "T": o.ms, "m": not o.compra}})
    return json.dumps({"topic": f"publicTrade.{par}", "ts": o.ms, "data": [
        {"s": par, "p": str(o.precio), "v": str(o.cantidad), "T": o.ms, "S": "Buy" if o.compra else "Sell"}]})


class Puerta:
    """Una tarea espera aqui a que le den lo siguiente; quien se lo da espera a que vuelva a la puerta."""

    def __init__(self) -> None:
        self.cola: asyncio.Queue = asyncio.Queue()
        self.quieta = asyncio.Event()

    async def pasa(self):
        self.quieta.set()
        return await self.cola.get()

    async def da(self, cosa) -> None:
        self.quieta.clear()
        self.cola.put_nowait(cosa)
        await self.quieta.wait()


class UnaConexion:
    """La base: la conexion de la prueba, que va dentro de una transaccion que se deshace. `al_escribir` ve cada executemany."""

    def __init__(self, conn, al_escribir=None) -> None:
        self.conn, self.al_escribir = conn, al_escribir

    def __getattr__(self, nombre):
        return getattr(self.conn, nombre)

    async def executemany(self, sql, registros):
        registros = list(registros)
        if self.al_escribir is not None:
            self.al_escribir(sql, registros)
        return await self.conn.executemany(sql, registros)

    def acquire(self):
        yo = self

        class C:
            async def __aenter__(self):
                return yo

            async def __aexit__(self, *_a):
                return False

        return C()


class Colector:
    """`que`: spot o futuros. `reinicios`: horas (nuestro reloj) en que el proceso para, vacia lo suyo y arranca otro."""

    def __init__(self, monkeypatch, conn, que: str, mercados: dict[str, Mercado], fin: float, reinicios=(), al_escribir=None,
                 cada_rt: float = 2.0, cada_minuto: float = 5.0) -> None:
        self.que, self.mercados, self.fin, self.patch = que, mercados, fin, monkeypatch
        self.modulo = sc if que == "futuros" else ws
        self.pool = UnaConexion(conn, al_escribir)
        self.leido: dict[str, list[Leido]] = {m: [] for m in MERCADOS}
        eventos: list[tuple[float, int, str, object]] = []
        paradas = self.paradas = sorted(reinicios)
        for m, x in mercados.items():
            d = x.desfase
            trozos = [(c.sirve + d, c.cae + d) for c in x.conexiones]
            for p in paradas:  # un reinicio corta la conexion que haya y abre otra 1,5 s despues
                trozos = [t for a, b in trozos for t in ([(a, p), (p + 1.5, b)] if a < p < b else [(a, b)])]
            x.ops.sort(key=lambda o: o.ms)
            horas = [o.ms / 1000 + d for o in x.ops]
            for a, b in trozos:
                if a >= b:
                    continue
                oido = Leido()
                self.leido[m].append(oido)
                eventos.append((a, 1, m, "abre"))
                dentro = x.ops[bisect_left(horas, a):bisect_left(horas, b)]
                antes = a
                for sale, _, o in sorted((o.ms / 1000 + d + x.cruce(o), i, o) for i, o in enumerate(dentro)):
                    antes = max(antes, sale + x.retraso(o))
                    if antes >= b or antes > fin:
                        break
                    guarda = -120_000 <= o.ms - int(antes * 1000) <= 2_000
                    oido.ops.append((o, antes - o.ms / 1000, guarda))
                    eventos.append((antes, 2, m, mensaje(m, o)))
                if b <= fin and b not in paradas:
                    eventos.append((b, 0, m, OSError("caida")))
        eventos += [(p, 3, "para", None) for p in paradas]
        t = inicio = min(e[0] for e in eventos)
        while t <= fin:
            t += cada_rt
            eventos.append((t, 4, "vuelca", None))
        if que == "spot":
            t = inicio
            while t <= fin:
                t += cada_minuto
                eventos.append((t, 5, "vuelca-minuto", None))
        self.eventos = sorted(eventos, key=lambda e: e[:2])
        self.reloj = inicio
        monkeypatch.setattr(time, "time", lambda: self.reloj)

    def _conecta(self, url, *_a, **_k):
        puerta = self.puertas["binance" if "binance" in url else "bybit"]

        class Ws:
            async def __aenter__(self):
                assert await puerta.pasa() == "abre"
                return self

            async def __aexit__(self, *_a):
                return False

            async def send(self, _m):
                return None

            async def recv(self):
                cosa = await puerta.pasa()
                if isinstance(cosa, BaseException):
                    raise cosa
                return cosa

            def __aiter__(self):
                return self

            __anext__ = recv

        return Ws()

    async def _arranca(self) -> None:
        self.puertas = {n: Puerta() for n in (*MERCADOS, "vuelca", "vuelca-minuto")}
        for m, e in self.modulo.ESCUCHA.items():
            e.__init__()
            e.venue = m
        self.patch.setattr(self.modulo, "PROCESO_INICIADO", self.reloj)
        if self.que == "futuros":
            self.patch.setattr(sc, "TRADE_STORE", sc.TradeStore())
            corren = {"binance": sc.binance_loop(), "bybit": sc.bybit_loop(), "vuelca": sc.flush_trades(self.pool)}
        else:
            self.patch.setattr(ws, "STORE", ws.BucketStore())
            simbolos = tuple(f"{m}USDT_PERP.A" for m in MONEDAS)
            corren = {"binance": ws.binance_consumer(simbolos), "bybit": ws.bybit_consumer(simbolos),
                      "vuelca": ws.flush_realtime(self.pool), "vuelca-minuto": ws.flush_minute(self.pool)}
        self.tareas = [asyncio.create_task(c, name=n) for n, c in corren.items()]
        for n in corren:
            await self.puertas[n].quieta.wait()

    async def _para(self) -> None:
        for t in self.tareas:
            t.cancel()
        await asyncio.gather(*self.tareas, return_exceptions=True)
        drena = sc.drenar_minutos if self.que == "futuros" else ws.drain_closed_minutes
        await drena(self.pool, fin=self.reloj)

    async def corre(self) -> None:
        dormir = asyncio.sleep

        async def sleep(s, *_a, **_k):
            tarea = asyncio.current_task().get_name()
            if tarea.startswith("vuelca"):
                await self.puertas[tarea].pasa()
            else:
                await dormir(0)

        async def nada(*_a, **_k):
            return None

        with self.patch.context() as p:
            p.setattr(asyncio, "sleep", sleep)
            if self.que == "futuros":
                p.setattr(sc.BOOK_STORE, "drop_exchange", nada)
                p.setattr(sc, "persist_liquidation_feed_state", nada)
                p.setattr(sc.websockets, "connect", self._conecta)
            else:
                p.setattr(ws, "connect", self._conecta)
            await self._arranca()
            for hora, _, quien, cosa in self.eventos:
                self.reloj = max(self.reloj, hora)
                if quien == "para":
                    await self._para()
                    await self._arranca()
                else:
                    await self.puertas[quien].da(cosa)
            for t in self.tareas:
                t.cancel()
            await asyncio.gather(*self.tareas, return_exceptions=True)

    # ------------------------------------------------------------------ lo que dice la cinta, sin mirar app/escucha.py
    def oyo_entero(self, mercado: str, moneda: str, desde: float, hasta: float) -> bool:
        """Una misma conexion oyo operaciones a los dos lados de [desde, hasta), sin callar mas de MUDA_S ni tirar una suya dentro, y la
        ultima de esa moneda, antes de la ventana y por ella, es de como mucho MUDA_MONEDA_S antes de que acabe."""
        for oido in self.leido[mercado]:
            ops = [(o.ms / 1000, o.moneda) for o, _, guarda in oido.ops if guarda]
            if not any(t < desde - (0 if m == moneda else CRUCE_S) for t, m in ops):
                continue
            if not any(t >= hasta + (0 if m == moneda else CRUCE_S) for t, m in ops):
                continue
            if hasta - max((t for t, m in ops if m == moneda and t < desde), default=-math.inf) > MUDA_MONEDA_S:
                continue
            horas, tope = [], -math.inf
            for t, _ in ops:
                tope = max(tope, t)
                horas.append(tope)
            if all(b - a <= MUDA_S or b < desde or a >= hasta for a, b in zip(horas, horas[1:], strict=False)):
                return True
        return False

    def tirada(self, mercado: str, moneda: str, desde: float, hasta: float) -> bool:
        """Alguna suya de esa ventana se leyo y no se guardo."""
        return any(not guarda and o.moneda == moneda and desde <= o.ms / 1000 < hasta for oido in self.leido[mercado] for o, _, guarda in oido.ops)

    def entre_tiradas(self, mercado: str, moneda: str, desde: float, hasta: float) -> bool:
        """La ventana cae entre dos tiradas seguidas de esa moneda: callaba, y el colector puede decirlo o dudar, segun cual llego antes."""
        ops = [(o.ms / 1000, guarda) for oido in self.leido[mercado] for o, _, guarda in oido.ops if o.moneda == moneda]
        return any(not g and not h and a < hasta and b >= desde for (a, g), (b, h) in zip(ops, ops[1:], strict=False))

    def para_cerca(self, desde: float, paso: int) -> bool:
        """El proceso paro con la ventana abierta o sin volcar: al parar se vacian los minutos cerrados y no los 5 s, y lo que esperaba
        una prueba se pierde con el."""
        return any(desde < p - x.desfase < desde + paso + 30 for p in self.paradas for x in self.mercados.values())

    def callaba(self, mercado: str, moneda: str, desde: int, paso: int) -> bool:
        """Se le oyo la ventana entera y no opero nada en ella."""
        return (self.oyo_entero(mercado, moneda, desde, desde + paso) and not self.tirada(mercado, moneda, desde, desde + paso)
                and self.cinta(moneda, paso)[desde][mercado][2] == 0)

    def tarde(self, mercado: str, moneda: str, desde: float, hasta: float) -> bool:
        """Alguna suya de esa ventana se leyo con mas de 15 s de retraso: el tiempo real no la guarda."""
        return any(o.moneda == moneda and desde <= o.ms / 1000 < hasta and r > 15 for oido in self.leido[mercado] for o, r, _ in oido.ops)

    def cinta(self, moneda: str, paso: int) -> dict[int, dict[str, list[float]]]:
        """ventana -> mercado -> [compras, ventas, cuantas], de TODA la cinta, leida o no."""
        out: dict = defaultdict(lambda: {m: [0.0, 0.0, 0] for m in MERCADOS})
        for m, x in self.mercados.items():
            for o in x.ops:
                if o.moneda == moneda:
                    f = out[o.ms // (paso * 1000) * paso][m]
                    f[0 if o.compra else 1] += o.usd
                    f[2] += 1
        return out


def cinta(azar: random.Random, desde: float, hasta: float, por_segundo: dict[str, float], callan=()) -> list[Op]:
    """`callan`: (moneda o None, desde, hasta) sin una operacion."""
    ops = []
    for moneda, ritmo in por_segundo.items():
        t = desde
        while (t := t + azar.expovariate(ritmo)) < hasta:
            if not any(m in (None, moneda) and a <= t < b for m, a, b in callan):
                ops.append(Op(round(t * 1000), moneda, round(azar.uniform(90, 110), 2), round(azar.uniform(0.01, 300), 3), azar.random() < 0.5))
    return sorted(ops, key=lambda o: o.ms)


TABLAS = {("spot", 5): "spot_trades_realtime", ("spot", 60): "spot_trades_agg",
          ("futuros", 5): "futures_trades_realtime", ("futuros", 60): "futures_trades_agg"}


async def filas(conn, que: str, paso: int) -> dict[tuple[str, int], dict[str, tuple]]:
    """(moneda, ventana) -> mercado -> (compras, ventas, cuantas, segundos)."""
    out: dict = defaultdict(dict)
    segundos = "covered_seconds" if paso == 60 else "NULL::int"
    for f in await conn.fetch(f"SELECT left(symbol,3) AS s, extract(epoch FROM ts)::bigint AS t, exchange, venue_count, buy_vol_usd,"
                              f" sell_vol_usd, trade_count, {segundos} AS c FROM {TABLAS[que, paso]}"):
        assert f["venue_count"] == (2 if f["exchange"] == "combined" else 1)
        out[f["s"], f["t"]][f["exchange"]] = (f["buy_vol_usd"], f["sell_vol_usd"], f["trade_count"], f["c"])
    return out

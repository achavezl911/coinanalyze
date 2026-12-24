"""La bolsa falsa de L73-T: los futuros de Binance que entregan tarde y se ponen al dia, contra binance_loop y binance_libro_loop de verdad con el
reloj plantado. Desde CAP-5 son dos conexiones: cada una trae lo suyo, y las dos juntas en el orden en que llega. Se puede volver a conectar: la conexion nueva trae lo que pasa desde que se abre, y lo que
la anterior tenia dentro se ha perdido, como en la bolsa.

`retraso(t, moneda)`: los segundos que tarda en llegar lo que paso en el segundo t. Lo de cada moneda llega en orden."""

from __future__ import annotations

import asyncio
import json
import random
import time
from bisect import bisect_left
from collections import Counter, defaultdict
from types import SimpleNamespace

import app.escucha as oido
import app.libro_local as local
import app.scalp_collector as sc

MONEDAS = ("BTC", "ETH", "SOL")
M = 1_798_000_020 // 60 * 60  # un minuto en punto


def simbolo(moneda: str) -> str:
    return f"{moneda}USDT_PERP.A"


def operacion(t: float, moneda: str, precio: float = 100.0, cantidad: float = 1.0, compra: bool = True) -> tuple:
    ms = round(t * 1000)
    return ms, moneda, "operacion", json.dumps({"stream": f"{moneda.lower()}usdt@aggTrade", "data": {
        "e": "aggTrade", "s": f"{moneda}USDT", "p": str(precio), "q": str(cantidad), "T": ms, "m": not compra}})


def foto(t: float, moneda: str, compra: float = 99.0, venta: float = 101.0) -> tuple:
    ms = round(t * 1000)
    return ms, moneda, "foto", json.dumps({"stream": f"{moneda.lower()}usdt@depth10@100ms", "data": {
        "e": "depthUpdate", "E": ms, "s": f"{moneda}USDT", "b": [[str(compra), "1"]], "a": [[str(venta), "1"]]}})


def mercado(desde: float, segundos: float, semilla: int = 1, por_segundo: float = 3.0, cada_foto: float = 0.5) -> list[tuple]:
    """Operaciones al azar de las tres monedas y una foto de cada libro cada `cada_foto` s."""
    azar, out, t = random.Random(semilla), [], desde
    while t < desde + segundos:
        out.append(operacion(t, azar.choices(MONEDAS, (6, 3, 1))[0], round(azar.uniform(90, 110), 2), round(azar.uniform(.01, 200), 3),
                             azar.random() < .5))
        t += azar.expovariate(por_segundo)
    out += [foto(desde + .013 + i * cada_foto, m) for i in range(int(segundos / cada_foto)) for m in MONEDAS]
    return sorted(out, key=lambda e: e[0])


def escalon(desde: float, hasta: float, tarda: float, solo: tuple = MONEDAS, normal: float = 0.05):
    """`tarda` segundos de retraso de `desde` a `hasta`; despues entrega de golpe lo que tenia y se pone al dia."""
    return lambda t, moneda: tarda if desde <= t < hasta and moneda in solo else normal


class Bolsa:
    def __init__(self, monkeypatch, eventos: list[tuple], retraso) -> None:
        llega, ultima = [], dict.fromkeys(MONEDAS, 0.0)
        for e in eventos:
            ultima[e[1]] = max(ultima[e[1]], e[0] / 1000 + retraso(e[0] / 1000, e[1]))
            llega.append((ultima[e[1]], e))
        self.llega = sorted(llega, key=lambda x: x[0])
        self.eventos, self.patch = eventos, monkeypatch
        self.reloj = eventos[0][0] / 1000 - 5
        self.abiertas: list[float] = []  # las de las operaciones
        self.abiertas_libro: list[float] = []
        self.turno: dict[str, float] = {}  # conexion abierta -> cuando llega lo siguiente suyo
        self.acabada = False
        self.leidas: Counter = Counter()  # (moneda, minuto) -> operaciones que nos llegaron
        self.minutos: dict[tuple[str, int], tuple[int, int]] = {}  # (moneda, minuto) -> (operaciones, covered_seconds)
        self.usd: dict[tuple[str, int], float] = {}
        self.ventanas: dict[tuple[str, int], int] = {}  # (moneda, 5 s) -> operaciones, de futures_trades_realtime
        self.con_libro: dict[str, list[tuple[float, bool]]] = defaultdict(list)
        self.cierres_por_mudo = 0
        self._volcado = self._libro = self._mudo = self.reloj
        hora = SimpleNamespace(time=lambda: self.reloj, monotonic=lambda: self.reloj - M + 1e6, perf_counter=time.perf_counter)
        for modulo in (sc, oido, local):
            monkeypatch.setattr(modulo, "time", hora)
        monkeypatch.setattr(sc, "TRADE_STORE", sc.TradeStore())
        monkeypatch.setattr(sc, "BOOK_STORE", sc.BookStore())
        monkeypatch.setattr(sc, "PROCESO_INICIADO", self.reloj)

    # --- la base: una fila guardada no encoge
    async def executemany(self, sql, registros):
        for r in registros:
            if len(r) == 2:
                continue  # la combinada
            clave = (r[1][:3], int(r[0].timestamp()))
            if "futures_trades_realtime" in sql:
                self.ventanas[clave] = max(self.ventanas.get(clave, 0), r[8])
            elif self.minutos.get(clave, (0, 0)) <= (r[9], r[10]):
                self.minutos[clave], self.usd[clave] = (r[9], r[10]), r[5] + r[6]

    async def al(self, t: float) -> None:
        """Mueve el reloj hasta t: mira los libros cada 2 s, vuelca cada 5 y busca canales mudos cada 30, como el colector."""
        while (paso := min(self._volcado + 5, self._libro + 2, self._mudo + 30)) <= t:
            self.reloj = max(self.reloj, paso)
            if paso == self._libro + 2:
                self._libro = paso
                hay = {f.symbol[:3] for f in await sc.BOOK_STORE.snapshot()}
                for m in MONEDAS:
                    self.con_libro[m].append((paso, m in hay))
            if paso == self._volcado + 5:
                self._volcado = paso
                for almacen, confirma, tabla in ((sc.TRADE_STORE.realtime_snapshot, sc.TRADE_STORE.ack_realtime, "futures_trades_realtime"),
                                                 (sc.TRADE_STORE.minute_snapshot, sc.TRADE_STORE.ack_minute, "futures_trades_agg")):
                    if fotos := await almacen():
                        await sc._write_trade_rows(self, tabla, fotos, realtime=tabla.endswith("realtime"))
                        await confirma(fotos)
            if paso == self._mudo + 30:
                self._mudo = paso
                self.cierres_por_mudo += await sc.corta_binance_mudo()
        self.reloj = max(self.reloj, t)

    def connect(self, url, *_a, **_k):
        bolsa, trae = self, "operacion" if "aggTrade" in url else "foto"

        class Ws:
            async def __aenter__(self):
                await bolsa.al(bolsa.reloj + 1)  # lo que tarda en abrir
                (bolsa.abiertas if trae == "operacion" else bolsa.abiertas_libro).append(bolsa.reloj)
                self.desde, self.i, self.cerrada = bolsa.reloj * 1000, bisect_left(bolsa.llega, (bolsa.reloj,)), False
                bolsa.turno[trae] = bolsa.reloj
                return self

            async def __aexit__(self, *_a):
                bolsa.turno.pop(trae, None)
                return False

            async def close(self):
                self.cerrada = True

            async def recv(self):
                while self.i < len(bolsa.llega) and (bolsa.llega[self.i][1][2] != trae or bolsa.llega[self.i][1][0] < self.desde):
                    self.i += 1  # lo de la otra conexion, o paso antes de abrir: iba por la de antes
                fin = self.i == len(bolsa.llega)
                bolsa.turno[trae] = float("inf") if fin else bolsa.llega[self.i][0]
                while not self.cerrada and bolsa.turno[trae] > min(bolsa.turno.values()):
                    await bolsa.dormir(0)  # la otra va antes
                if self.cerrada:
                    raise OSError("cerrada")
                if fin:
                    if not bolsa.acabada:
                        bolsa.acabada = True
                        await bolsa.al(bolsa.reloj + 200)  # que se escriba todo
                    raise asyncio.CancelledError
                t, (ms, moneda, _, raw) = bolsa.llega[self.i]
                self.i += 1
                await bolsa.al(t)
                if trae == "operacion":
                    bolsa.leidas[moneda, ms // 60_000 * 60] += 1
                return raw

        return Ws()

    async def corre(self) -> Bolsa:
        dormir = self.dormir = asyncio.sleep

        async def sleep(s, *_a, **_k):
            if s:
                await self.al(self.reloj + s)
            await dormir(0)

        self.patch.setattr(asyncio, "sleep", sleep)
        self.patch.setattr(sc.websockets, "connect", self.connect)
        self.turno = dict.fromkeys(("operacion", "foto"), self.reloj)  # ninguna lee antes de que abra la otra
        await asyncio.wait([asyncio.create_task(sc.binance_loop()), asyncio.create_task(sc.binance_libro_loop())])
        return self

    # --- lo que se mira
    def mandadas(self) -> Counter:
        return Counter((m, ms // 60_000 * 60) for ms, m, que, _ in self.eventos if que == "operacion")

    def perdidas(self) -> int:
        """Las operaciones que la bolsa mando y no estan en ningun minuto guardado."""
        return sum(self.mandadas().values()) - sum(n for n, _ in self.minutos.values())

    def mienten(self) -> dict:
        """Los minutos que dicen 60 segundos y no traen todas sus operaciones, o que traen de mas."""
        van = self.mandadas()
        return {k: (n, s, van[k]) for k, (n, s) in self.minutos.items() if n > van[k] or (s == 60 and n != van[k])}

    def sin_libro(self, moneda: str) -> tuple[float, float] | None:
        """(primera, ultima) mirada sin libro, pasados los primeros 10 s."""
        malas = [t for t, hay in self.con_libro[moneda] if not hay and self.abiertas[0] + 10 < t <= self.llega[-1][0]]
        return (malas[0], malas[-1]) if malas else None

"""LR6 · un doble de cada venue de app/orderflow.py que entrega con retraso y se corta en cualquier momento, y una base de
mentira que apunta lo que `vuelca` escribe. Con el bucle y el reloj de lg1_mundo.

La hora de la BOLSA es la del bucle y no salta; la nuestra (`reloj`) puede saltar. Todo lo que la bolsa manda por una conexion
-operaciones, avisos y pongs- llega en orden `retraso` segundos despues; al cortarse, lo que venia de camino se pierde.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import random
from bisect import bisect_left
from collections import defaultdict, deque
from datetime import UTC, datetime
from decimal import Decimal as D

from lg1_mundo import Venue, caida, corre

from app import orderflow as of

PRECIO = {"BTC": 88000, "ETH": 2900, "SOL": 57}


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms // 1000, UTC).strftime("%Y-%m-%dT%H:%M:%S") + f".{ms % 1000:03d}000Z"


def mensaje(venue: str, activo: str, ms: int, n: int) -> str:
    """Una operacion, con la forma que cada venue manda en vivo (capturada el 2026-12-22, scripts-lr6/vivo.py)."""
    inst, p = of.MERCADOS[venue].instrumentos[activo], str(PRECIO[activo] + n % 9)
    if venue.startswith("binance"):
        m = {"stream": f"{inst.lower()}@aggTrade", "data": {"e": "aggTrade", "E": ms, "s": inst, "a": n, "p": p, "q": "0.01",
                                                            "f": n, "l": n, "T": ms, "m": bool(n % 2)}}
    elif venue.startswith("bybit"):
        ident = str(2290000000000000000 + n) if venue == "bybit_spot" else f"4fe67d7c-c4bc-5d0c-a1b6-{n * 7_368_787_403:012x}"
        m = {"topic": f"publicTrade.{inst}", "type": "snapshot", "ts": ms, "data": [
            {"T": ms, "s": inst, "S": "Buy" if n % 2 else "Sell", "v": "0.01", "p": p, "i": ident, "BT": False}]}
    elif venue.startswith("okx"):
        m = {"arg": {"channel": "trades", "instId": inst}, "data": [
            {"instId": inst, "tradeId": str(n), "px": p, "sz": "1", "side": "buy" if n % 2 else "sell", "ts": str(ms), "count": "1"}]}
    elif venue == "coinbase_spot":
        m = {"type": "match", "trade_id": n, "side": "sell" if n % 2 else "buy", "size": "0.01", "price": p,
             "product_id": inst, "sequence": n, "time": _iso(ms)}
    elif venue == "bitget_usdt":
        m = {"action": "update", "arg": {"instType": "USDT-FUTURES", "channel": "trade", "instId": inst}, "data": [
            {"ts": str(ms), "price": p, "size": "0.01", "side": "buy" if n % 2 else "sell",
             "tradeId": str(1519366384611246084 + n * 7919)}], "ts": ms}
    else:
        m = {"jsonrpc": "2.0", "method": "subscription", "params": {"channel": f"trades.{inst}.100ms", "data": [
            {"timestamp": ms, "price": float(p), "direction": "buy" if n % 2 else "sell", "instrument_name": inst, "trade_seq": n,
             "amount": 10.0, "trade_id": f"{activo}-{n}"}]}}
    return json.dumps(m)


def aviso(activo: str, ms: int, precio: float) -> str:
    i = of.MERCADOS["deribit_perp"].instrumentos[activo]
    return json.dumps({"jsonrpc": "2.0", "method": "subscription", "params": {"channel": f"ticker.{i}.agg2", "data": {
        "timestamp": ms, "instrument_name": i, "last_price": precio}}}, separators=(",", ":"))


def pong(venue: str) -> str:
    if venue.startswith("bybit"):
        return '{"success":true,"ret_msg":"pong","conn_id":"dcl1sji1","req_id":"","op":"ping"}'
    if venue == "deribit_perp":
        return '{"jsonrpc":"2.0","id":9,"result":{"version":"1.2.26"},"usIn":1,"usOut":2,"usDiff":1,"testnet":false}'
    return "pong"


class Tarde:
    """El retraso de una conexion: nada hasta `desde` y a partir de ahi crece `ritmo` segundos por segundo hasta `tope` (un
    proceso que lee mas despacio de lo que llega). Con `tope` de golpe, SILENCIO_S daria la conexion por muerta."""

    def __init__(self, tope: float = 0.0, desde: float = 0.0, ritmo: float = 0.5) -> None:
        self.tope, self.desde, self.ritmo = tope, desde, ritmo

    def de(self, t: float) -> float:
        return min(self.tope, max(0.0, (t - self.desde) * self.ritmo))

    def oido(self, t: float) -> float:
        """La hora de la bolsa por la que va la lectura cuando son las `t`."""
        return t if t <= self.desde else max(t - self.tope, (t + self.ritmo * self.desde) / (1 + self.ritmo))


class Bolsa(Venue):
    """`ops`: [(hora, activo)] en orden; el numero de cada una es su puesto entre las de su activo. `cortes`: horas en que se
    corta la conexion que haya; `retraso(hora de apertura)`: el Tarde de cada conexion."""

    def __init__(self, reloj, nombre: str, ops: list[tuple[float, str]], retraso, cortes=(), avisos: bool = True) -> None:
        super().__init__(reloj)
        self.nombre, self.retraso, self.cortes, self.avisos = nombre, retraso, sorted(cortes), avisos
        self.cero = reloj.desfase                 # la hora de la bolsa cuando el bucle esta en 0
        cuenta: dict[str, int] = defaultdict(int)
        self.eventos: list[tuple[float, str, str, int]] = []
        for t, a in ops:
            cuenta[a] += 1
            self.eventos.append((t, "op", a, cuenta[a]))
        if nombre == "deribit_perp" and avisos and ops:
            ultimo = dict.fromkeys(of.ACTIVOS, 0)
            fin, i, con = ops[-1][0], 0, []
            for s in range(int(ops[0][0]), int(fin) + 1):
                while i < len(self.eventos) and self.eventos[i][0] <= s:
                    con.append(self.eventos[i])
                    ultimo[self.eventos[i][2]] = self.eventos[i][3]
                    i += 1
                con += [(float(s), "aviso", a, ultimo[a]) for a in of.ACTIVOS if ultimo[a]]
            self.eventos = con + self.eventos[i:]
        self.horas = [e[0] for e in self.eventos]
        self.escuchado: list[list] = []    # [suscripcion, ultima hora cuyo contenido llego entero, su Tarde] por conexion
        self.tareas: list[asyncio.Task] = []

    def ahora(self) -> float:
        return self.cero + self.reloj.bucle.time()

    async def abre(self, c) -> None:
        await super().abre(c)
        c.pongs, c.tramo, c.pide = deque(), None, asyncio.Event()
        if of.MERCADOS[self.nombre].suscribir is None:            # Binance: los canales van en la direccion
            self._suscribe(c)

    async def recibe(self, c, texto: str) -> None:
        if texto == of.MERCADOS[self.nombre].ping:
            c.pongs.append(self.ahora())
            c.pide.set()
        elif c.tramo is None:
            self._suscribe(c)
            c.manda('{"event":"subscribe","type":"subscriptions","op":"subscribe","success":true}')

    def _suscribe(self, c) -> None:
        c.tramo = [self.ahora(), 1e12, self.retraso(self.ahora())]
        self.escuchado.append(c.tramo)
        self.tareas.append(asyncio.create_task(self._entrega(c, c.tramo[2])))

    async def _entrega(self, c, tarde: Tarde) -> None:
        i = bisect_left(self.horas, c.tramo[0])
        while True:
            if i == len(self.eventos) and not c.pongs:  # nada que mandar: sigue ahi, y contesta al siguiente ping (L73-S-R)
                c.pide.clear()
                await c.pide.wait()
                continue
            toca_pong = bool(c.pongs) and (i == len(self.eventos) or c.pongs[0] <= self.horas[i])
            t = c.pongs[0] if toca_pong else self.horas[i]
            if (falta := t + tarde.de(t) - self.ahora()) > 0:
                c.pide.clear()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(c.pide.wait(), falta)
                    continue                                       # un ping nuevo: puede que toque antes contestarlo
            if not c.abierta or c.tramo[1] < 1e12:
                return
            if toca_pong:
                c.pongs.popleft()
                c.manda(pong(self.nombre))
                continue
            _t, que, a, n = self.eventos[i]
            i += 1
            ms = round(t * 1000)
            c.manda(mensaje(self.nombre, a, ms, n) if que == "op" else aviso(a, ms, float(PRECIO[a] + n % 9)))

    async def corta(self) -> None:
        for t in self.cortes:
            await asyncio.sleep(max(0.0, t - self.ahora()))
            c = self.viva
            if c is not None and c.tramo is not None:
                self.cierra(c)
                c.manda(caida())

    def cierra(self, c) -> None:
        """Lo que ya habia llegado cuando se corta."""
        c.tramo[1] = max(c.tramo[0], c.tramo[2].oido(self.ahora()))


class Base:
    """Las sentencias de `vuelca`: la cobertura y los huecos, por (venue, activo, minuto). `caida`: no contesta."""

    def __init__(self) -> None:
        self.cob: dict[tuple[str, str, int], tuple] = {}
        self.huecos: dict[tuple[str, str, int], int] = defaultdict(int)
        self.cinta: list[tuple] = []
        self.rebajas: list[tuple] = []
        self.caida = False

    @contextlib.asynccontextmanager
    async def acquire(self):
        if self.caida:
            raise OSError("la base no contesta")
        yield self

    @contextlib.asynccontextmanager
    async def transaction(self, **_k):
        yield self

    def terminate(self) -> None:
        return None

    async def fetchval(self, sql: str, *a):
        if sql is not of.REBAJA_SQL:
            return 1
        activo, ts, venue, antes, seg = a
        clave = (venue, activo, int(ts.timestamp()))
        if (antes, seg) == (60, 59) and self.cob[clave][0] < 60:  # L73-R (4): la que llego tarde; el minuto ya decia menos
            return None
        assert self.cob[clave][0] == antes > seg >= 0 and self.cob[clave][2]
        self.cob[clave] = (seg, *self.cob[clave][1:])
        self.rebajas.append((*clave, antes, seg))
        return True

    async def fetch(self, sql: str, *_a) -> list:
        assert "FROM data_gap" in sql  # las filas de los minutos cerrados que cubre un salto (dice_salto, CAP-2): aqui no se guardan
        return []

    async def executemany(self, *_a) -> None:
        return None

    async def execute(self, sql: str, *a) -> str:
        if "INTO orderflow_cobertura" in sql:
            for ts, v, s, seg, ops, _tar, _rec, fin in zip(*a, strict=True):
                assert 0 <= seg <= 60
                self.cob[v, s, int(ts.timestamp())] = (seg, ops, fin)
        elif sql is of.CINTA_SQL:
            self.cinta += list(zip(*a, strict=True))
        elif "INTO data_gap" in sql:
            venue, _mercado, activo, _ev, desde, hasta = a[:6]
            assert (hasta - desde).total_seconds() == 60
            self.huecos[venue, activo, int(desde.timestamp())] += 1
        return "OK 0"


class Mundo:
    """Un proceso del colector con UN venue: `escucha` y su escritor de cada segundo, los dos de verdad."""

    def __init__(self, monkeypatch, nombre: str, inicio: float, dura: float, ops, retraso, cortes=(), guion=None,
                 atasco=lambda _t: False, avisos: bool = True) -> None:
        self.nombre, self.inicio, self.dura, self.base = nombre, inicio, dura, Base()

        async def principal(reloj) -> None:
            self.reloj = reloj
            self.bolsa = Bolsa(reloj, nombre, ops, retraso, cortes, avisos)
            monkeypatch.setattr(of, "connect", self.bolsa.connect)
            self.alm = of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**12)), inicio)
            self.salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
            tareas = [asyncio.create_task(of.escucha(nombre, self.alm, self.salud)), asyncio.create_task(self.bolsa.corta())]
            if guion:
                tareas.append(asyncio.create_task(guion(self)))
            fin = reloj.bucle.time() + dura
            while reloj.bucle.time() < fin:
                await asyncio.sleep(1)
                self.base.caida = atasco(self.bolsa.ahora())
                hecho = await of.vuelca(self.base, None, self.alm, reloj.time(), inicio)
                assert hecho is not self.base.caida
            if self.bolsa.viva and self.bolsa.viva.tramo:
                self.bolsa.cierra(self.bolsa.viva)

        corre(of, monkeypatch, inicio, principal)
        assert not self.salud["mal_formados"]

    # ---------------------------------------------------------------- la verdad, sacada de lo que el doble entrego
    def oido(self, minuto: int | None = None) -> list[tuple[float, float]]:
        """Los tramos, en la hora de la bolsa, cuyo contenido llego; con `minuto`, a tiempo de guardarse (130 s de su inicio)."""
        return [(a, b if minuto is None else max(a, min(b, t.oido(minuto + 130)))) for a, b, t in self.bolsa.escuchado]

    def _hasta_la_primera(self, horas: list[float], a: float, b: float, minuto: int, t: Tarde) -> float:
        """Lo que llega pasado el plazo no se guarda, pero se lee: hasta la primera de ese activo se sabe que no hubo otra."""
        plazo = max(a, t.oido(minuto + 130))
        i = bisect_left(horas, plazo)
        return min(b, max(plazo, horas[i] if i < len(horas) else b))

    def verdad(self, activo: str, minuto: int) -> float:
        """Los segundos de `minuto` que se pueden dar por oidos: lo que llego a tiempo, y lo que no llego si en todo ese rato
        ese activo no opero."""
        horas = [t for t, q, a, _n in self.bolsa.eventos if q == "op" and a == activo]
        total, x = 60.0, 0.0
        oido = [(a, self._hasta_la_primera(horas, a, b, minuto, t)) for a, b, t in self.bolsa.escuchado]
        for a, b in [*sorted(oido), (1e12, 1e12)]:
            opero = x == 0.0 or a == 1e12 or bisect_left(horas, a - 1e-6) > bisect_left(horas, x + 1e-6)
            if a > x and opero:
                total -= max(0.0, min(a, minuto + 60) - max(x, minuto))
            x = max(x, b)
        return total

    def hubo(self, activo: str, minuto: int) -> int:
        i, j = bisect_left(self.bolsa.horas, minuto), bisect_left(self.bolsa.horas, minuto + 60)
        return sum(1 for e in self.bolsa.eventos[i:j] if e[1:3] == ("op", activo))

    def finales(self) -> dict[tuple[str, int], tuple[int, int]]:
        """(activo, minuto) -> (segundos, operaciones) de los cerrados."""
        return {(a, m): (s, n) for (v, a, m), (s, n, fin) in self.base.cob.items() if v == self.nombre and fin}


def flujo(azar: random.Random, desde: float, hasta: float, por_s: dict[str, float]) -> list[tuple[float, str]]:
    """Operaciones al azar, en milisegundos enteros, `por_s` de media por activo."""
    out = []
    for a, r in por_s.items():
        t = desde
        while (t := t + azar.expovariate(r)) < hasta:
            out.append((round(t, 3), a))
    return sorted(out)

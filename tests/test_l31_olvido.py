"""L31, punto 8: olvidar ventanas no se paga en cada operacion, y se olvida lo mismo y a la vez que en L30.

`_prune_locked` recorre todas las ventanas abiertas y L30 dejo mas ventanas abiertas: `add` la llamaba en CADA operacion.
Ahora la llama al abrir una ventana y cuando a la mas vieja le toca caducar, que son los dos unicos momentos en que puede
quitar algo. El `add` de L30 se copia aqui tal cual, como modelo, y se comparan los dos paso a paso.

Al final, la regla del minuto de L30 («una fila guardada no encoge») por cada lado y con covered_seconds NULL.
"""

from __future__ import annotations

import contextlib
import random
from datetime import UTC, datetime
from typing import Any

import pytest
from test_l30_ventana_tardia import COLECTORES, VENUES, Banco, Colector, _w0, banco, colector  # noqa: F401

from app import scalp_collector, ws_collector

TOPE_EDAD_S = 20 * 60  # a mano, como PLAZO_MS en L30: los dos topes de siempre
TOPE_POR_CLAVE = 30
SIMBOLOS = {"futuros": ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"), "spot": ("BTC", "ETH", "SOL")}


class _FuturosL30(scalp_collector.TradeStore):
    """El almacen con el `add` de L30 (e6b76303, app/scalp_collector.py:158-174) y la regla de CAP-1: a la ventana que ya salio le entra
    todo lo que se guarda, y la que solo tiene tardias espera a una que llegue a tiempo."""

    apartadas = property(lambda self: self._aparte)

    async def add(self, symbol: str, exchange: str, event_ms: int, price: float, qty: float, is_buy: bool) -> None:
        floor_ts_seconds, admite_desde_ms = scalp_collector.floor_ts_seconds, scalp_collector.admite_desde_ms
        TradeBucket, LARGE_TRADE_THRESHOLD = scalp_collector.TradeBucket, scalp_collector.LARGE_TRADE_THRESHOLD
        usd_value = price * qty
        rt_ts = floor_ts_seconds(event_ms, 5)
        minute_ts = floor_ts_seconds(event_ms, 60)
        async with self.lock:
            self.minute.setdefault((symbol, exchange, minute_ts), TradeBucket()).add(
                usd_value, is_buy, price, event_ms, LARGE_TRADE_THRESHOLD[symbol]
            )
            clave = (symbol, exchange, rt_ts)
            ya = self.apartadas.pop(clave, None) if clave not in self.realtime else None
            if clave in self.realtime or event_ms >= admite_desde_ms() or (ya is not None and ya.confirmada >= 0):
                if clave not in self.realtime:
                    self._retira_cerradas_locked()
                self.realtime.setdefault(clave, ya or TradeBucket()).add(usd_value, is_buy, price, event_ms, LARGE_TRADE_THRESHOLD[symbol])
            else:
                self.apartadas.setdefault(clave, ya or TradeBucket()).add(usd_value, is_buy, price, event_ms, LARGE_TRADE_THRESHOLD[symbol])
            self._prune_locked()


class _SpotL30(ws_collector.BucketStore):
    """El almacen con el `add` de L30 (e6b76303, app/ws_collector.py:154-170) y la regla de CAP-1."""

    apartadas = property(lambda self: self._aparte)

    async def add(
        self, symbol: str, exchange: str, event_ms: int, price: float, qty: float, is_buy: bool
    ) -> None:
        Bucket, RtBucket, admite_desde_ms = ws_collector.Bucket, ws_collector.RtBucket, ws_collector.admite_desde_ms
        WHALE_TRADE_THRESHOLD = ws_collector.WHALE_TRADE_THRESHOLD
        usd_value = price * qty
        minute_ts = (event_ms // 60_000) * 60
        rt_ts = (event_ms // 5_000) * 5
        async with self.lock:
            self.minute.setdefault((symbol, exchange, minute_ts), Bucket()).add(
                usd_value, is_buy, WHALE_TRADE_THRESHOLD[symbol]
            )
            clave = (symbol, exchange, rt_ts)
            ya = self.apartadas.pop(clave, None) if clave not in self.realtime else None
            if clave in self.realtime or event_ms >= admite_desde_ms() or (ya is not None and ya.confirmada >= 0):
                if clave not in self.realtime:
                    self._retira_cerradas_locked()
                self.realtime.setdefault(clave, ya or RtBucket()).add(usd_value, is_buy, price, event_ms, WHALE_TRADE_THRESHOLD[symbol])
            else:
                self.apartadas.setdefault(clave, ya or RtBucket()).add(usd_value, is_buy, price, event_ms, WHALE_TRADE_THRESHOLD[symbol])
            self._prune_locked()


class _SinBase:
    """Una conexion que solo apunta lo que se le manda; la transaccion no hace nada."""

    @contextlib.asynccontextmanager
    async def transaction(self):
        yield

    async def executemany(self, _sql: str, _filas: Any) -> None:
        return None


@pytest.fixture
def suelto(colector: Colector, monkeypatch: pytest.MonkeyPatch) -> Banco:  # noqa: F811
    """El mismo banco de L30, sin base."""
    monkeypatch.setattr(colector.mod.LOGGER, "disabled", True)
    return Banco(colector, _SinBase(), monkeypatch)


def _perdidas(b: Banco) -> tuple[int, int]:
    if b.c.nombre == "futuros":
        return scalp_collector.TRADESTORE_DROPPED_BUCKETS, scalp_collector.TRADESTORE_DROPPED_TRADES
    return b.almacen.dropped_buckets, b.almacen.dropped_trades


def _corriente(azar: random.Random, simbolos: tuple[str, ...], w0: int) -> list[tuple]:
    """Una corriente al azar: rafagas, silencios de hasta 25 min, retrasos de 0 a 120 s y ratos con la base caida."""
    ms, caida = w0 * 1000 + azar.randrange(60_000), False
    paso = azar.choice([40, 400, 4_000, 30_000])
    pasos: list[tuple] = []
    volcado = ms + 2_000
    for _ in range(azar.randint(20, 120)):
        ms += azar.randrange(paso) if azar.random() > 0.02 else azar.randrange(25 * 60_000)
        if azar.random() < 0.03:
            caida = not caida
        while volcado <= ms and len(pasos) < 300:
            pasos.append(("minutos" if azar.random() < 0.4 else "ventanas", volcado, caida))
            volcado += 2_000 if ms - volcado < 60_000 else 30_000
        volcado = max(volcado, ms - 60_000)
        retraso = azar.choice([0, azar.randrange(1_500), azar.randrange(15_002), 15_000, 15_001, azar.randrange(120_001)])
        pasos.append(("opera", ms, ms - retraso, azar.choice(simbolos), azar.choice(VENUES), azar.random() < 0.5,
                      round(azar.uniform(1, 90_000), 2), round(azar.uniform(90, 110), 2)))
    return pasos


async def _recorre(b: Banco, almacen: Any, pasos: list[tuple]) -> list[tuple]:
    """La traza: tras cada paso, las dos memorias y lo perdido; en los volcados, ademas, las filas mandadas."""
    b.almacen = almacen
    b.mp.setattr(b.c.mod, b.c.almacen, almacen)
    if b.c.nombre == "futuros":
        b.mp.setattr(scalp_collector, "TRADESTORE_DROPPED_BUCKETS", 0)
        b.mp.setattr(scalp_collector, "TRADESTORE_DROPPED_TRADES", 0)
    traza = []

    async def cae() -> None:
        raise OSError("base caida, plantada")

    for paso in pasos:
        b.conn.lotes = []
        if paso[0] == "opera":
            _, b.ms, evento, simbolo, venue, compra, usd, px = paso
            await almacen.add(simbolo, venue, evento, px, usd / px, compra)
        else:
            b.conn.antes = cae if paso[2] else None
            await (b.vuelca_minutos if paso[0] == "minutos" else b.vuelca)(paso[1])
        traza.append((_huella(almacen.realtime), _huella(almacen.minute), _perdidas(b), b.conn.lotes))
    return traza


def _huella(memoria: dict) -> list[tuple]:
    """Las ventanas en su orden, cada una con lo que la distingue; las cifras enteras se comparan en las filas mandadas."""
    return [(k, v.revision, getattr(v, "confirmada", None), v.trade_count, v.buy_vol_usd, v.sell_vol_usd) for k, v in memoria.items()]


async def test_trescientas_corrientes_dejan_la_misma_memoria_y_mandan_las_mismas_filas(suelto: Banco) -> None:
    azar = random.Random(20261222)
    simbolos, w0 = SIMBOLOS[suelto.c.nombre], _w0()
    modelo = _FuturosL30 if suelto.c.nombre == "futuros" else _SpotL30
    filas = perdidas = techo = 0
    for n in range(300):
        pasos = _corriente(azar, simbolos[:azar.randint(1, 3)], w0)
        de_l30 = await _recorre(suelto, modelo(), pasos)
        de_l31 = await _recorre(suelto, suelto.c.nuevo_almacen(), pasos)
        for i, (a, b) in enumerate(zip(de_l30, de_l31, strict=True)):
            assert a == b, (n, i, pasos[i])
            techo = max(techo, len(b[0]) + len(b[1]))
        filas += sum(len(lote) for t in de_l31 for _, lote in t[3])
        perdidas += de_l31[-1][2][0]
    # la muestra ejercita lo que dice: se manda, se pierde por los topes y la memoria se llena
    assert filas > 5_000 and perdidas > 500 and techo > 60, (filas, perdidas, techo)


async def test_el_coste_de_una_operacion_no_depende_de_las_ventanas_abiertas(suelto: Banco) -> None:
    """24 ventanas de 5 s abiertas (6 claves x 4): 2 000 operaciones mas no recorren la memoria ni una vez."""
    w, recorridos = _w0(), 0
    almacen = suelto.almacen
    original = almacen._prune_locked

    def cuenta() -> None:
        nonlocal recorridos
        recorridos += 1
        original()

    almacen._prune_locked = cuenta
    simbolos = SIMBOLOS[suelto.c.nombre]
    suelto.ms = (w + 16) * 1000
    for s in (1, 6, 11, 16):
        for simbolo in simbolos:
            for venue in VENUES:
                await almacen.add(simbolo, venue, (w + s) * 1000, 100.0, 1.0, True)
    assert len(almacen.realtime) == 24 and recorridos == 24  # una por ventana que se abre
    for n in range(2_000):
        s = (1, 6, 11, 16)[n % 4]
        await almacen.add(simbolos[n % 3], VENUES[n % 2], (w + s) * 1000 + 1, 100.0, 1.0, True)
    assert recorridos == 24
    assert sum(b.trade_count for b in almacen.realtime.values()) == 2_024


async def test_la_edad_se_cumple_en_el_mismo_segundo_sin_abrir_ninguna_ventana(suelto: Banco) -> None:
    """El borde: a los 1 200 s justos el minuto sigue; a los 1 201 se olvida, aunque la operacion no abra nada."""
    m = _w0()
    vieja, clave = (suelto.c.simbolo, "bybit", m), (suelto.c.simbolo, "binance", m + TOPE_EDAD_S)
    await suelto.llega(m * 1000 + 100, m * 1000 + 50, 100, venue="bybit")
    await suelto.llega((m + TOPE_EDAD_S) * 1000, (m + TOPE_EDAD_S) * 1000, 100)
    assert clave in suelto.almacen.realtime and clave in suelto.almacen.minute
    await suelto.llega((m + TOPE_EDAD_S + 1) * 1000 - 1, (m + TOPE_EDAD_S) * 1000, 100)
    assert vieja in suelto.almacen.minute
    await suelto.llega((m + TOPE_EDAD_S + 1) * 1000, (m + TOPE_EDAD_S) * 1000, 100)
    assert vieja not in suelto.almacen.minute and vieja not in suelto.almacen.realtime
    assert suelto.almacen.minute[clave].trade_count == 3


async def test_la_edad_cuenta_tambien_para_un_minuto_que_abrio_una_operacion_tardia(suelto: Banco) -> None:
    """60 s de retraso: abre su minuto y ninguna ventana de 5 s. Ese minuto tambien caduca a su hora."""
    m, tarde = _w0(), 60_000
    vieja, t = (suelto.c.simbolo, "bybit", m), (m + TOPE_EDAD_S) * 1000
    await suelto.llega(m * 1000 + tarde, m * 1000, 100, venue="bybit")
    await suelto.llega(t, t - tarde, 100)
    await suelto.llega(t + 999, t - tarde, 100)
    assert vieja in suelto.almacen.minute and suelto.almacen.realtime == {}
    await suelto.llega(t + 1000, t - tarde, 100)
    assert vieja not in suelto.almacen.minute and suelto.almacen.realtime == {}


async def test_el_tope_por_clave_una_ventana_a_cada_lado(suelto: Banco) -> None:
    w = _w0()
    for n in range(TOPE_POR_CLAVE):
        await suelto.llega((w + 5 * n) * 1000, (w + 5 * n) * 1000, 100)
    assert len(suelto.almacen.realtime) == TOPE_POR_CLAVE and (suelto.c.simbolo, "binance", w) in suelto.almacen.realtime
    await suelto.llega((w + 5 * TOPE_POR_CLAVE) * 1000, (w + 5 * TOPE_POR_CLAVE) * 1000, 100)
    assert len(suelto.almacen.realtime) == TOPE_POR_CLAVE and (suelto.c.simbolo, "binance", w) not in suelto.almacen.realtime


# ------------------------------------------------------------------------------- la regla del minuto, lado por lado
@pytest.mark.parametrize("menor", ["compra", "venta"])
async def test_un_minuto_guardado_no_encoge_por_ninguno_de_los_dos_lados(banco: Banco, menor: str) -> None:  # noqa: F811
    """El trozo trae mas operaciones, mas del otro lado y los mismos segundos (0): solo ese lado lo para."""
    m, compra = _w0(), menor == "compra"
    banco.arranca((m + 70) * 1000)
    await banco.llega((m + 71) * 1000, (m + 58) * 1000, 100, compra=compra)
    banco.ms = (m + 72) * 1000
    assert await banco.c.drenaje(banco.pool, fin=m + 72.0) == 1
    antes = await _lados(banco, m)
    assert antes == (1, 100.0 if compra else 0.0, 0.0 if compra else 100.0, 0)
    banco.arranca((m + 80) * 1000)
    await banco.llega((m + 81) * 1000, (m + 59) * 1000, 99, compra=compra)
    for _ in range(2):
        await banco.llega((m + 81) * 1000, (m + 59) * 1000, 500, compra=not compra)
    await banco.vuelca_minutos((m + 60 + 126) * 1000)
    assert await _lados(banco, m) == antes
    # el borde: con exactamente lo guardado de ese lado, y mas operaciones, si entra
    banco.arranca((m + 82) * 1000)
    await banco.llega((m + 83) * 1000, (m + 59) * 1000, 100, compra=compra)
    await banco.llega((m + 83) * 1000, (m + 59) * 1000, 500, compra=not compra)
    await banco.vuelca_minutos((m + 60 + 128) * 1000)
    assert await _lados(banco, m) == (2, 100.0 if compra else 500.0, 500.0 if compra else 100.0, 0)


async def test_un_minuto_guardado_sin_cobertura_conocida_se_completa(banco: Banco) -> None:  # noqa: F811
    """covered_seconds NULL en la fila guardada (anterior a K52) cuenta como 0 al comparar: no la congela."""
    m = _w0()
    await banco.llega((m + 1) * 1000, (m + 1) * 1000, 50)
    banco.ms = (m + 62) * 1000
    assert await banco.c.drenaje(banco.pool, fin=m + 62.0) == 1
    await banco.conn.execute(f"UPDATE {banco.c.minutos} SET covered_seconds=NULL")
    assert await banco.minuto(m) == (1, 50.0, None)
    await banco.llega((m + 1) * 1000, (m + 1) * 1000, 50)
    await banco.llega((m + 2) * 1000, (m + 2) * 1000, 25)
    await banco.vuelca_minutos((m + 60 + 126) * 1000)
    assert await banco.minuto(m) == (2, 75.0, 60)


async def _lados(b: Banco, minuto_s: int) -> tuple | None:
    r = await b.conn.fetchrow(
        f"SELECT trade_count, buy_vol_usd, sell_vol_usd, covered_seconds FROM {b.c.minutos} "
        "WHERE symbol=$1 AND exchange='binance' AND ts=$2", b.c.simbolo, datetime.fromtimestamp(minuto_s, UTC),
    )
    return None if r is None else tuple(r)

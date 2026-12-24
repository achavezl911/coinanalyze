"""El libro de ordenes en memoria del colector: el de cada bolsa y moneda (LocalBook), sus cuentas (BookStats) y donde se guardan todos
(BookStore). Salio de app/scalp_collector.py tal cual, sin cambiar una linea, cuando el fichero paso de 2.000 (K132).
Los ratos en que las fotos de Binance llegan tarde, y lo que se dice de ellos, en LibrosTarde (L73-T)."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

LOGGER = logging.getLogger(__name__)
AVISO_CADA_S = 60.0  # por moneda: los ratos tarde que se repiten antes de esto se dicen juntos


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class BookStats:
    ts_ms: int
    symbol: str
    exchange: str
    bid_px: float | None
    ask_px: float | None
    mid_px: float | None
    spread_bps: float | None
    bid_notional_l1: float
    ask_notional_l1: float
    bid_notional_l5: float
    ask_notional_l5: float
    bid_notional_l10: float
    ask_notional_l10: float
    imbalance_l1: float | None
    imbalance_l5: float | None
    imbalance_l10: float | None
    wall_up_pct: float | None
    wall_down_pct: float | None


class LocalBook:
    def __init__(self, symbol: str, exchange: str) -> None:
        self.symbol = symbol
        self.exchange = exchange
        self.bids: dict[float, float] = {}
        self.asks: dict[float, float] = {}
        self.ts_ms = 0
        self.update_id: int | None = None
        self.cross_seq: int | None = None

    def reset(
        self,
        bids: list[list[str]],
        asks: list[list[str]],
        ts_ms: int,
        update_id: int | None = None,
        cross_seq: int | None = None,
    ) -> None:
        self.bids = self._levels(bids)
        self.asks = self._levels(asks)
        self.ts_ms = ts_ms
        self.update_id = update_id
        self.cross_seq = cross_seq

    def apply_delta(
        self,
        bids: list[list[str]],
        asks: list[list[str]],
        ts_ms: int,
        update_id: int | None = None,
        cross_seq: int | None = None,
    ) -> bool:
        if update_id is None:
            return False
        if self.update_id is not None and update_id != self.update_id + 1:
            return False
        for book, levels in ((self.bids, bids), (self.asks, asks)):
            for price_raw, qty_raw in levels:
                try:
                    price = float(price_raw)
                    qty = float(qty_raw)
                except (TypeError, ValueError):
                    continue
                if price <= 0:
                    continue
                if qty <= 0:
                    book.pop(price, None)
                else:
                    book[price] = qty
        self.ts_ms = ts_ms
        if update_id is not None:
            self.update_id = update_id
        self.cross_seq = cross_seq
        return True

    @staticmethod
    def _levels(levels: list[list[str]]) -> dict[float, float]:
        result: dict[float, float] = {}
        for price_raw, qty_raw in levels:
            try:
                price = float(price_raw)
                qty = float(qty_raw)
            except (TypeError, ValueError):
                continue
            if price > 0 and qty > 0:
                result[price] = qty
        return result

    def stats(self) -> BookStats | None:
        if not self.bids or not self.asks:
            return None
        bids = sorted(self.bids.items(), reverse=True)[:10]
        asks = sorted(self.asks.items())[:10]
        bid_px = bids[0][0]
        ask_px = asks[0][0]
        if bid_px <= 0 or ask_px <= 0 or ask_px < bid_px:
            return None
        mid = (bid_px + ask_px) / 2
        spread_bps = ((ask_px - bid_px) / mid) * 10_000 if mid > 0 else None

        def notional(levels: list[tuple[float, float]], n: int) -> float:
            return sum(price * qty for price, qty in levels[:n])

        b1, a1 = notional(bids, 1), notional(asks, 1)
        b5, a5 = notional(bids, 5), notional(asks, 5)
        b10, a10 = notional(bids, 10), notional(asks, 10)

        def imb(b: float, a: float) -> float | None:
            return b / (b + a) if b + a > 0 else None

        max_ask = max(asks, key=lambda x: x[0] * x[1])[0] if asks else None
        max_bid = max(bids, key=lambda x: x[0] * x[1])[0] if bids else None
        wall_up_pct = ((max_ask - mid) / mid) * 100 if max_ask and mid > 0 else None
        wall_down_pct = ((mid - max_bid) / mid) * 100 if max_bid and mid > 0 else None
        return BookStats(
            ts_ms=self.ts_ms,
            symbol=self.symbol,
            exchange=self.exchange,
            bid_px=bid_px,
            ask_px=ask_px,
            mid_px=mid,
            spread_bps=spread_bps,
            bid_notional_l1=b1,
            ask_notional_l1=a1,
            bid_notional_l5=b5,
            ask_notional_l5=a5,
            bid_notional_l10=b10,
            ask_notional_l10=a10,
            imbalance_l1=imb(b1, a1),
            imbalance_l5=imb(b5, a5),
            imbalance_l10=imb(b10, a10),
            wall_up_pct=wall_up_pct,
            wall_down_pct=wall_down_pct,
        )


class BookStore:
    def __init__(self) -> None:
        self.books: dict[tuple[str, str], LocalBook] = {}
        self.lock = asyncio.Lock()

    async def set_snapshot(
        self,
        symbol: str,
        exchange: str,
        bids: list[list[str]],
        asks: list[list[str]],
        ts_ms: int,
        update_id: int | None = None,
        cross_seq: int | None = None,
    ) -> None:
        async with self.lock:
            self.books.setdefault((symbol, exchange), LocalBook(symbol, exchange)).reset(
                bids,
                asks,
                ts_ms,
                update_id,
                cross_seq,
            )

    async def apply_delta(
        self,
        symbol: str,
        exchange: str,
        bids: list[list[str]],
        asks: list[list[str]],
        ts_ms: int,
        update_id: int | None = None,
        cross_seq: int | None = None,
    ) -> bool:
        async with self.lock:
            key = (symbol, exchange)
            book = self.books.get(key)
            if book is None:
                return False
            ok = book.apply_delta(bids, asks, ts_ms, update_id, cross_seq)
            if not ok:
                self.books.pop(key, None)
            return ok

    async def drop_exchange(self, exchange: str) -> None:
        async with self.lock:
            for key in list(self.books):
                if key[1] == exchange:
                    self.books.pop(key, None)

    async def drop(self, symbol: str, exchange: str) -> None:
        async with self.lock:
            self.books.pop((symbol, exchange), None)

    async def symbol_exchange_lags(self) -> dict[tuple[str, str], int]:
        now = now_ms()
        async with self.lock:
            return {
                key: int((now - book.ts_ms) / 1000) if book.ts_ms else -1
                for key, book in self.books.items()
            }

    async def snapshot(self) -> list[BookStats]:
        async with self.lock:
            stats = [book.stats() for book in self.books.values()]
        return [item for item in stats if item is not None]

    async def ladders(self) -> list[tuple[str, str, int, list[list[float]], list[list[float]]]]:
        """Escalera completa por venue, para calcular slippage de cualquier tamanio.

        `stats()` trunca a 10 niveles, pero Bybit entrega 50 (`orderbook.50`) y se estaban
        tirando. Se guarda la escalera cruda, no un slippage precalculado, para que el tamanio
        de la posicion sea un parametro de consulta y no una constante del esquema.
        """
        async with self.lock:
            out = []
            for (symbol, exchange), book in self.books.items():
                if not book.bids or not book.asks:
                    continue
                bids = [[p, q] for p, q in sorted(book.bids.items(), reverse=True)]
                asks = [[p, q] for p, q in sorted(book.asks.items())]
                out.append((symbol, exchange, book.ts_ms, bids, asks))
        return out


@dataclass
class RatoTarde:
    desde: float | None = None  # su primera foto tarde; None: el libro ya volvio
    ultima: float = 0.0
    fotos: int = 0
    ratos: int = 0
    segundos: float = 0.0
    peor: float = 0.0


class LibrosTarde:
    """L73-T · Los ratos en que las fotos de una moneda llegan fuera de plazo y no hay libro suyo. Una linea por rato, al acabar, con lo
    que duro y el peor retraso: una por foto serian 1.800 en un minuto malo. Si el retraso va y viene por el borde del plazo, los ratos
    que siguen al dicho se juntan en una linea por minuto. El que dura se ve en el latido: monitor() no encuentra ese libro y dice
    «degraded», como con cualquier libro perdido."""

    def __init__(self) -> None:
        self.ratos: dict[str, RatoTarde] = {}
        self.dicho: dict[str, float] = {}

    def tarde(self, symbol: str, retraso_s: float) -> bool:
        """Una foto fuera de plazo. True si es la que empieza el rato."""
        rato, ahora = self.ratos.setdefault(symbol, RatoTarde()), time.monotonic()
        empieza = rato.desde is None
        if empieza:
            rato.desde, rato.ratos = ahora, rato.ratos + 1
        rato.ultima, rato.fotos, rato.peor = ahora, rato.fotos + 1, max(rato.peor, retraso_s)
        return empieza

    def a_tiempo(self, symbol: str) -> None:
        """Una foto dentro del plazo: el libro ha vuelto."""
        if rato := self.ratos.get(symbol):
            ahora = time.monotonic()
            self._acaba(rato, ahora)
            if ahora - self.dicho.get(symbol, float("-inf")) >= AVISO_CADA_S:
                self._dice(symbol)

    def corte(self) -> None:
        """La conexion se acabo: se dice lo que hubiera, y el rato abierto llega hasta su ultima foto."""
        for symbol, rato in list(self.ratos.items()):
            self._acaba(rato, rato.ultima)
            self._dice(symbol)

    @staticmethod
    def _acaba(rato: RatoTarde, t: float) -> None:
        if rato.desde is not None:
            rato.segundos, rato.desde = rato.segundos + t - rato.desde, None

    def _dice(self, symbol: str) -> None:
        rato, self.dicho[symbol] = self.ratos.pop(symbol), time.monotonic()
        LOGGER.warning("binance_orderbook_tarde symbol=%s ratos=%d segundos=%.1f peor_retraso=%.1fs fotos=%d", symbol, rato.ratos,
                       rato.segundos, rato.peor, rato.fotos)

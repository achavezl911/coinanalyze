"""VEL-3 · una bolsa falsa por HTTP en 127.0.0.1, con las formas de /fapi/v1/aggTrades y /fapi/v1/klines, y las filas que se plantan contra ella.

No conoce app/vela_contraste.py: la usa tambien la prueba que corre sobre la base, donde ese modulo no existe."""

from __future__ import annotations

import json
import random
import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

BTC, ETH, SOL = TRES = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
PAR = {s: s[:7] for s in TRES}
CAMPOS = ("open", "high", "low", "close", "volume", "buy_volume", "tx", "btx")
MIN = timedelta(minutes=1)


def ms(t: datetime) -> int:
    return int(t.timestamp()) * 1000


def hora(m: int) -> datetime:
    return datetime.fromtimestamp(m / 1000, UTC)


class Bolsa:
    """`trampa(ruta, params, n)`: None para contestar bien, o (estado, cabeceras, cuerpo). Un cuerpo invocable escribe el lo que quiera."""

    def __init__(self) -> None:
        self.ordenes: dict[str, list[dict]] = {}
        self.velas: dict[str, dict[int, str]] = {}        # la vela que publica, si no es la de sus ordenes
        self.pedidas: list[tuple[str, dict]] = []
        self.horas: list[tuple[float, float]] = []
        self.trampa = None
        fuera = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                partes, empieza = urlsplit(self.path), time.monotonic()
                params = dict(parse_qsl(partes.query))
                fuera.pedidas.append((partes.path, params))
                estado, cabeceras, cuerpo = 200, {}, None
                if fuera.trampa and (hay := fuera.trampa(partes.path, params, len(fuera.pedidas))):
                    estado, cabeceras, cuerpo = hay
                if cuerpo is None and estado == 200:
                    cuerpo = json.dumps(fuera.contesta(partes.path, params)).encode()
                cuerpo = b"{}" if cuerpo is None else cuerpo
                self.send_response(estado)
                for k, v in ({"Content-Type": "application/json"} | cabeceras).items():
                    self.send_header(k, v)
                if not callable(cuerpo):
                    self.send_header("Content-Length", str(cabeceras.get("X-Largo", len(cuerpo))))
                self.end_headers()
                try:
                    cuerpo(self.wfile) if callable(cuerpo) else self.wfile.write(cuerpo)
                except OSError:
                    pass
                fuera.horas.append((empieza, time.monotonic()))
                self.close_connection = self.close_connection or "X-Largo" in cabeceras

            def log_message(self, *_a) -> None:
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, args=(0.02,), daemon=True).start()

    def cierra(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    # ---------------------------------------------------------------------------------------------- lo que contesta
    def contesta(self, ruta: str, p: dict) -> list:
        if ruta == "/fapi/v1/klines":
            suyas, desde = self.velas.get(p["symbol"], {}), int(p["startTime"])
            hasta = min(int(p["endTime"]), desde + (int(p["limit"]) - 1) * 60_000)
            return [[t, "1", "1", "1", "1", suyas[t], t + 59_999, "1", 7, "1", "1", "0"] for t in range(desde, hasta + 1, 60_000) if t in suyas]
        assert ruta == "/fapi/v1/aggTrades", ruta
        assert "fromId" not in p or not {"startTime", "endTime"} & set(p), "la bolsa no admite fromId con horas"
        todas = self.ordenes.get(p["symbol"], [])
        hay = [x for x in todas if x["a"] >= int(p["fromId"])] if "fromId" in p else [
            x for x in todas if int(p["startTime"]) <= x["T"] <= int(p["endTime"])]
        return hay[:int(p["limit"])]

    # ------------------------------------------------------------------------------------------------ lo que tiene
    def opera(self, symbol: str, t: datetime, volumen: float, n: int = 40, precio: float = 100.0, semilla: int = 0) -> tuple:
        """`n` ordenes en el minuto de `t` que suman `volumen`, numeradas detras de las que ya hay. Devuelve la vela, calculada aparte."""
        par, rng = PAR[symbol], random.Random(f"{symbol}{ms(t)}{semilla}")
        todas = self.ordenes.setdefault(par, [])
        numero, suelta = (todas[-1]["a"] + 1, todas[-1]["l"] + 1) if todas else (9_000_000, 70_000_000)
        horas = sorted(rng.randrange(60_000) for _ in range(n))
        horas[-1] = 59_500 + rng.randrange(500)              # la ultima, a menos de 2 s del minuto siguiente
        pesos, milis = [rng.randrange(1, 400) for _ in range(n)], round(volumen * 1000) - n
        partes = [1 + milis * x // sum(pesos) for x in pesos]
        partes[0] += milis + n - sum(partes)
        cantidades = [Decimal(x) / 1000 for x in partes]
        precios = [round(precio * (1 + rng.uniform(-0.002, 0.002)), 2) for _ in range(n)]
        nuevas = []
        for h, q, p in zip(horas, cantidades, precios, strict=True):
            junta = rng.randrange(1, 4)
            nuevas.append({"a": numero, "p": f"{p:.2f}", "q": str(q), "f": suelta, "l": suelta + junta - 1, "T": ms(t) + h, "m": rng.random() < 0.5})
            numero, suelta = numero + 1, suelta + junta
        todas += nuevas
        return self.publica(symbol, t)

    def publica(self, symbol: str, t: datetime) -> tuple:
        """La vela del minuto segun sus ordenes, con Decimal, y su volumen en la que publica la bolsa."""
        suyas = [x for x in self.ordenes.get(PAR[symbol], []) if ms(t) <= x["T"] < ms(t) + 60_000]
        vela = de(suyas)
        self.velas.setdefault(PAR[symbol], {})[ms(t)] = str(sum((Decimal(x["q"]) for x in suyas), Decimal(0)))
        return vela


def de(ordenes: list[dict]) -> tuple:
    """Los ocho campos, sin el codigo que se prueba."""
    if not ordenes:
        return (100.0, 100.0, 100.0, 100.0, 0.0, 0.0, 0, 0)
    p, compras = [float(x["p"]) for x in ordenes], [x for x in ordenes if not x["m"]]
    return (p[0], max(p), min(p), p[-1], float(sum(Decimal(x["q"]) for x in ordenes)), float(sum(Decimal(x["q"]) for x in compras)),
            len(ordenes), len(compras))


def pierde(ordenes: list[dict], parte: float, semilla: int = 1) -> list[dict]:
    """Las que le quedan al proveedor cuando se le escapa esa parte de las ordenes: nunca todas."""
    rng = random.Random(semilla)
    return [x for x in ordenes if rng.random() >= parte] or ordenes[:1]


# ----------------------------------------------------------------------------------------------------------- lo guardado
VELA_SQL = ("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) "
            "ON CONFLICT (symbol, interval, ts) DO UPDATE SET (open,high,low,close,volume,buy_volume,tx,btx) = "
            "(EXCLUDED.open,EXCLUDED.high,EXCLUDED.low,EXCLUDED.close,EXCLUDED.volume,EXCLUDED.buy_volume,EXCLUDED.tx,EXCLUDED.btx)")


def junta(velas: list[tuple]) -> tuple:
    return (velas[0][0], max(v[1] for v in velas), min(v[2] for v in velas), velas[-1][3], *(sum(v[i] for v in velas) for i in range(4, 8)))


async def guarda(c, symbol: str, minutos: dict[datetime, tuple]) -> None:
    """Las de 1min, y las de 5min, 4hour y daily que las contienen con la suma de lo que hay: como lo dejan el proveedor y rollup_5m."""
    await c.executemany(VELA_SQL, [(t, symbol, "1min", *v) for t, v in minutos.items()])
    for iv, paso in (("5min", 300), ("4hour", 14_400), ("daily", 86_400)):
        for a in sorted({hora(ms(t) // 1000 // paso * paso * 1000) for t in minutos}):
            suyas = [v for t, v in sorted(minutos.items()) if a <= t < a + timedelta(seconds=paso)]
            await c.execute(VELA_SQL, a, symbol, iv, *junta(suyas))


async def oyen(c, symbol: str, t: datetime, ordenes: list[dict], *, segundos: int = 60, definitivo: bool = True, scalp: float = 1.0,
               scalp_segundos: int = 60, en: str = "minuto") -> None:
    """Lo que oyeron orderflow (en su total de la hora, `minuto`, o en sus celdas, `celda`) y scalp (`scalp`: la parte del volumen)."""
    s, n = symbol[:3], len(ordenes)
    v = {lado: (sum((Decimal(x["q"]) for x in ordenes if x["m"] is vende), Decimal(0)),
                sum((Decimal(x["q"]) * Decimal(x["p"]) for x in ordenes if x["m"] is vende), Decimal(0)),
                sum(x["m"] is vende for x in ordenes)) for lado, vende in (("compra", False), ("venta", True))}
    (cb, cu, cn), (vb, vu, vn) = v["compra"], v["venta"]
    await c.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) VALUES ($1,'binance_usdm',$2,$3,$4,$5)",
                    t, s, segundos, n, definitivo)
    if en == "minuto" and n:
        await c.execute("CREATE TABLE IF NOT EXISTS orderflow_minuto_todo PARTITION OF orderflow_minuto DEFAULT")
        await c.execute("INSERT INTO orderflow_minuto VALUES ($1,'binance_usdm',$2,$3,$4,$5,$6,$7,$8,0,0,0,0,NULL)", t, s, cu, vu, cb, vb, cn, vn)
    elif en == "celda" and n:
        await c.execute("CREATE TABLE IF NOT EXISTS orderflow_celda_todo PARTITION OF orderflow_celda DEFAULT")
        media = [(100, cb / 2, vb / 2, cu / 2, vu / 2, cn // 2, vn // 2), (101, cb / 2, vb / 2, cu / 2, vu / 2, cn - cn // 2, vn - vn // 2)]
        await c.executemany("INSERT INTO orderflow_celda VALUES ($1,'binance_usdm',$2,$3,$4,$5,$6,$7,$8,$9)", [(t, s, *m) for m in media])
    await c.execute("INSERT INTO futures_trades_agg(ts, symbol, exchange, interval, buy_vol_usd, sell_vol_usd, large_buy_usd, large_sell_usd, "
                    "trade_count, covered_seconds) VALUES ($1,$2,'binance','1min',$3,$4,0,0,$5,$6)",
                    t, symbol, float(cu) * scalp, float(vu) * scalp, n, scalp_segundos)


async def velas_de(c) -> dict[tuple, tuple]:
    return {(f["symbol"], f["interval"], f["ts"]): tuple(f[x] for x in CAMPOS) for f in await c.fetch("SELECT * FROM ohlcv")}

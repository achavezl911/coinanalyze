"""Apoyo de las pruebas de PROV-1: una bolsa de mentira que sirve ficheros diarios y API por HTTP de verdad, y las operaciones con
que se hacen a mano las velas esperadas. Nada de aqui sale a la red."""

from __future__ import annotations

import hashlib
import io
import json
import threading
import urllib.parse
import zipfile
from contextlib import contextmanager, suppress
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from l62_apoyo import BTC, Proveedor

import scripts.recupera_huecos as R

M1, M5, H = timedelta(minutes=1), timedelta(minutes=5), timedelta(hours=1)
CAB = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker"


def ops(t: datetime) -> list[tuple[int, datetime, Decimal, Decimal, bool]]:
    """Las tres operaciones del minuto t: (numero, hora, precio, cantidad, compra). Los numeros siguen de un minuto a otro."""
    m = int(t.timestamp()) // 60
    return [(3 * m + j, t + timedelta(milliseconds=ms), Decimal(1000 + (m * 7 + j * 11) % 50), Decimal(f"0.{(m + j) % 9 + 1}"), (m + j) % 2 == 0)
            for j, ms in enumerate((0, 20_000, 59_999))]


def vela(*minutos: datetime) -> tuple:
    """(o, h, l, c, v, bv, tx, btx) de esos minutos, contada aqui y no con el codigo que se prueba."""
    x = [o for t in minutos for o in ops(t)]
    return (float(x[0][2]), float(max(o[2] for o in x)), float(min(o[2] for o in x)), float(x[-1][2]), round(float(sum(o[3] for o in x)), 9),
            round(float(sum(o[3] for o in x if o[4])), 9), len(x), sum(o[4] for o in x))


def cinco(t: datetime) -> tuple:
    return vela(*(t + i * M1 for i in range(5)))


def razones(t: datetime) -> tuple[str, str]:
    """(todas las cuentas, posiciones grandes) del bucket t, con ocho decimales como el fichero."""
    k = int(t.timestamp()) // 300
    return f"{1.5 + k % 40 / 100:.8f}", f"{1.2 + k % 37 / 30:.8f}"


def zip_de(nombre: str, texto: str) -> bytes:
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        f.writestr(nombre, texto)
    return z.getvalue()


def inicio(dia: date) -> datetime:
    return datetime(dia.year, dia.month, dia.day, tzinfo=UTC)


def fichero_ops(par: str, dia: date, *, quita=(), orden=int, suelta=int, hasta=None) -> tuple[str, bytes]:
    """`orden`, `suelta` y `hasta`: agg_trade_id, first_trade_id y last_trade_id (el mismo, si no se dice), del numero de `ops`."""
    filas = [f"{orden(a)},{p},{q},{suelta(a)},{(hasta or suelta)(a)},{int(ts.timestamp() * 1000)},{'false' if c else 'true'}"
             for i in range(1440) for a, ts, p, q, c in ops(inicio(dia) + i * M1) if a not in quita]
    n = f"{par}-aggTrades-{dia}"
    return f"/aggTrades/{n}.zip", zip_de(f"{n}.csv", "\n".join([CAB, *filas]) + "\n")


def fichero_metrics(par: str, dia: date, *, corre=timedelta(0), nulas=(), de_dia: date | None = None) -> tuple[str, bytes]:
    """`corre`: la etiqueta de cada fila va por detras de su lectura. Las filas salen desordenadas, como las publica Binance."""
    cab = ("create_time,symbol,sum_open_interest,sum_open_interest_value,count_toptrader_long_short_ratio,"
           "sum_toptrader_long_short_ratio,count_long_short_ratio,sum_taker_long_short_vol_ratio")
    filas = []
    for i in range(288):
        t = inicio(de_dia or dia) + i * M5
        cuentas, grandes = razones(t + corre)
        filas.append(f"{t:%Y-%m-%d %H:%M:%S},{par},1,1,1,{grandes},{'' if t in nulas else cuentas},1")
    n = f"{par}-metrics-{dia}"
    return f"/metrics/{n}.zip", zip_de(f"{n}.csv", "\n".join([cab, *filas[::-1]]) + "\n")


class Bolsa:
    """`ficheros`: ruta -> bytes (su .CHECKSUM se sirve solo); `sumas`: ruta -> otro sha256; `codigos`: trozo de ruta -> codigo HTTP;
    `cortados`: rutas que anuncian su tamano y mandan la mitad; `api`: que contesta a los largos y cortos. Apunta lo que le piden."""

    def __init__(self) -> None:
        self.ficheros: dict[str, bytes] = {}
        self.sumas: dict[str, str] = {}
        self.codigos: dict[str, int] = {}
        self.cortados: set[str] = set()
        self.pedidas: list[str] = []
        self.api = lambda q: [self.fila_api(t) for t in tramo(q)]

    @staticmethod
    def fila_api(t: datetime) -> dict:
        largo, corto, razon = R.cuenta_lc(Decimal(razones(t)[0]))
        return {"symbol": "BTCUSDT", "longAccount": str(largo / 100), "shortAccount": str(corto / 100), "longShortRatio": str(razon),
                "timestamp": int(t.timestamp() * 1000)}

    def pon(self, ruta_y_datos: tuple[str, bytes]) -> str:
        self.ficheros[ruta_y_datos[0]] = ruta_y_datos[1]
        return ruta_y_datos[0]

    def contesta(self, ruta: str) -> tuple[int, bytes]:
        for trozo, codigo in self.codigos.items():
            if trozo in ruta:
                return codigo, b""
        if ruta.startswith("/cuentas"):
            return 200, json.dumps(self.api(dict(urllib.parse.parse_qsl(ruta.partition("?")[2])))).encode()
        base = ruta.removesuffix(".CHECKSUM")
        if base not in self.ficheros:
            return 404, b""
        if base == ruta:
            return 200, self.ficheros[base]
        suma = self.sumas.get(base) or hashlib.sha256(self.ficheros[base]).hexdigest()
        return 200, f"{suma}  {base.rsplit('/', 1)[1]}\n".encode()


def tramo(q: dict) -> list[datetime]:
    a, b = (datetime.fromtimestamp(int(q[k]) / 1000, UTC) for k in ("startTime", "endTime"))
    return [a + i * M5 for i in range(min(int(q["limit"]), (b - a) // M5 + 1))]


@contextmanager
def bolsa_en_marcha(monkeypatch, carpeta):
    bolsa = Bolsa()

    class Atiende(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            bolsa.pedidas.append(self.path)
            codigo, cuerpo = bolsa.contesta(self.path)
            self.send_response(codigo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            with suppress(ConnectionError):  # del fichero de al lado solo se lee el principio, y se cuelga
                self.wfile.write(cuerpo[:len(cuerpo) // 2] if self.path in bolsa.cortados else cuerpo)

        def log_message(self, *_a) -> None:
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), Atiende)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    raiz = f"http://127.0.0.1:{s.server_port}"
    monkeypatch.setattr(R.OR, "URL_USDM", raiz + "/aggTrades/{i}-aggTrades-{d}.zip")
    monkeypatch.setattr(R, "URL_METRICS", raiz + "/metrics/{p}-metrics-{d}.zip")
    monkeypatch.setattr(R, "URL_CUENTAS", raiz + "/cuentas")
    monkeypatch.setattr(R.OR, "CARPETA_BAJADAS", carpeta)
    monkeypatch.setattr(R.OR, "RESERVA", 0)
    try:
        yield bolsa
    finally:
        s.shutdown()
        s.server_close()


class Reloj:
    """Un reloj que solo avanza cuando se le pide dormir."""

    def __init__(self) -> None:
        self.t, self.siestas = 0.0, []

    def __call__(self) -> float:
        return self.t

    def duerme(self, s: float) -> None:
        self.siestas.append(s)
        self.t += s


def publico(**k) -> R.Publico:
    reloj = Reloj()
    otros = {x: k.pop(x) for x in ("malos", "contraste") if x in k}
    return R.Publico(red=R.RedPublica(**{"duerme": reloj.duerme, "reloj": reloj, **k}), **otros)


class ProveedorReal(Proveedor):
    """El de L62, que da las velas y los largos y cortos que salen de `ops` y `razones`. `suma`: cuanto se aparta su volumen."""

    suma, cinco = 0.0, False

    def _fila(self, endpoint: str, t: datetime):
        if t in self.nulas:
            return None
        if endpoint == "ohlcv-history":
            v = vela(t) if not self.cinco else cinco(t)
            return {"t": int(t.timestamp()), **dict(zip(("o", "h", "l", "c", "v", "bv", "tx", "btx"), v, strict=True)), "v": v[4] + self.suma}
        if endpoint == "long-short-ratio-history":
            largo, corto, razon = R.cuenta_lc(Decimal(razones(t)[0]))
            return {"t": int(t.timestamp()), "l": float(largo), "s": float(corto), "r": float(razon)}
        return super()._fila(endpoint, t)

    async def _sirve(self, ruta: str, params: dict):
        self.cinco = params["interval"] == "5min"
        return await super()._sirve(ruta, params)


TODOS_MUDOS = ("ohlcv-history", "long-short-ratio-history", "open-interest-history", "funding-rate-history",
               "predicted-funding-rate-history")


def mudo() -> ProveedorReal:
    return ProveedorReal(mudos=TODOS_MUDOS)


async def siembra_cinta(conn, desde: datetime, hasta: datetime, *, quita=(), activo: str = "BTC") -> None:
    filas = [(ts, "binance_usdm", activo, p, q, p * q, c, str(a)) for i in range(int((hasta - desde) / M1)) for a, ts, p, q, c in ops(desde + i * M1)
             if a not in quita]
    await conn.executemany("INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) VALUES($1,$2,$3,$4,$5,$6,$7,$8)", filas)


async def siembra_testigo(conn, dia: date, *, cuantas: int = 288, malas: int = 0, symbol: str = BTC) -> None:
    filas = []
    for i in range(cuantas):
        t = inicio(dia) + i * M5
        largo, corto, razon = R.cuenta_lc(Decimal(razones(t)[1]))
        if i < malas:
            largo, corto = largo - 5, corto + 5
        filas.append((t, symbol, "binance_usdm", largo, corto, razon))
    await conn.executemany(
        "INSERT INTO ratio_posiciones_grandes(ts,symbol,venue,pct_largo,pct_corto,ratio) VALUES($1,$2,$3,$4,$5,$6)", filas)


async def velas(conn, intervalo: str = "1min", symbol: str = BTC) -> dict[datetime, tuple]:
    return {f["ts"]: tuple(round(x, 9) for x in tuple(f)[1:]) for f in await conn.fetch(
        "SELECT ts, open, high, low, close, volume, buy_volume, tx, btx FROM ohlcv WHERE interval=$1 AND symbol=$2 ORDER BY ts",
        intervalo, symbol)}


async def cuentas(conn, symbol: str = BTC) -> dict[datetime, tuple]:
    return {f["ts"]: tuple(f)[1:] for f in await conn.fetch(
        "SELECT ts, long_pct, short_pct, ratio FROM long_short_ratio WHERE symbol=$1 ORDER BY ts", symbol)}


def lc(t: datetime) -> tuple[float, float, float]:
    """La fila del proveedor, contada aqui en enteros: el largo en diezmilesimas y al alza en el medio."""
    r = Decimal(razones(t)[0])
    largo = int(r * 10_000 / (1 + r) + Decimal("0.5"))
    return largo / 100, (10_000 - largo) / 100, float(round(Decimal(largo) / (10_000 - largo), 4))

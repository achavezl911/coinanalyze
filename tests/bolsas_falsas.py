"""CIN1-R · un servidor local que publica lo de cada bolsa como lo publica ella: los ficheros diarios de Binance (contado y futuros), Bybit y OKX, y el
fills-history y las velas de Bitget. Lo lee la Red de verdad de scripts/orderflow_repone.py; nada sale de 127.0.0.1."""
from __future__ import annotations

import base64
import contextlib
import gzip
import hashlib
import http.server
import io
import json
import threading
import urllib.parse
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from typing import Any

from test_orderflow_repone_pg import CAB, R

from app import orderflow as OF

H8 = timedelta(hours=8)
PRECIO = {"BTC": D(100000), "ETH": D(3000), "SOL": D(150)}
CTVAL = {"BTC": D("0.01"), "ETH": D("0.1"), "SOL": D(1)}
FICHERO = ("binance_spot", "binance_usdm", "bybit_spot", "bybit_linear", "okx_spot", "okx_swap")


@dataclass(frozen=True)
class Una:
    """Una operacion de la bolsa."""
    ts: datetime
    precio: D
    base: D
    compra: bool

    @property
    def ms(self) -> int:
        return int(self.ts.timestamp() * 1000)


@dataclass
class Bolsas:
    """`ops`: {(venue, activo): sus operaciones, en orden}. `mudas`: {(ruta, activo)} de Bitget que contestan sin nada."""
    ops: dict[tuple[str, str], list[Una]] = field(default_factory=dict)
    mudas: set[str] = field(default_factory=set)
    pedidos: list[str] = field(default_factory=list)
    puerto: int = 0
    codigos: dict[str, int] = field(default_factory=dict)             # CIN-3: {trozo de la ruta: el codigo HTTP con que contesta}
    cortados: set[str] = field(default_factory=set)                   # trozos de ruta cuyo fichero esta publicado a medias
    hechos: dict[str, bytes | None] = field(default_factory=dict)      # un zip lleva la hora a la que se hizo

    def pon(self, v: str, activo: str, ops: list[Una]) -> None:
        self.hechos.clear()
        self.ops[v, activo] = sorted([*self.ops.get((v, activo), []), *ops], key=lambda x: x.ts)

    def _del_dia(self, v: str, activo: str, dia: datetime) -> list[tuple[int, Una]]:
        """Las de un fichero, numeradas de una en una, con una en el primer segundo y otra en el ultimo: si no, el fichero no llega a su borde."""
        ini = dia - H8 if v.startswith("okx") else dia
        fin = ini + timedelta(days=1)
        px = PRECIO[activo]
        suyas = [x for x in self.ops.get((v, activo), []) if ini <= x.ts < fin]
        if not suyas:
            return []
        borde = [Una(ini + timedelta(milliseconds=50), px, D(1), True), *suyas, Una(fin - timedelta(milliseconds=100), px, D(1), True)]
        return list(enumerate(borde, 1 + 10**6 * dia.toordinal()))

    def fichero(self, v: str, activo: str, dia: datetime) -> bytes | None:
        inst, filas = OF.MERCADOS[v].instrumentos[activo], self._del_dia(v, activo, dia)
        if not filas:
            return None
        if v == "binance_spot":
            lineas = [f"{i},{x.precio},{x.base},{i},{i},{x.ms}000,{not x.compra},True" for i, x in filas]
        elif v == "binance_usdm":
            lineas = [R.CAB_USDM, *(f"{i},{x.precio},{x.base},{i},{i},{x.ms},{str(not x.compra).lower()}" for i, x in filas)]
        elif v == "bybit_spot":
            lineas = [CAB[v], *(f"{i % 10**6},{x.ms},{x.precio},{x.base},{'buy' if x.compra else 'sell'},0" for i, x in filas)]
        elif v == "bybit_linear":
            lineas = [CAB[v], *(f"{x.ms // 1000}.{x.ms % 1000:03d}0,{inst},{'Buy' if x.compra else 'Sell'},{x.base},{x.precio},ZeroPlusTick,{i},1,"
                                f"{x.base},1,0" for i, x in filas)]
        else:
            por = CTVAL[activo] if v == "okx_swap" else D(1)
            lineas = [",".join(R.CAB_OKX) + ",source", *(f"{inst},{i},{'buy' if x.compra else 'sell'},{x.precio},{(x.base / por).normalize():f},{x.ms},0"
                                                         for i, x in filas)]
        texto = ("\n".join(lineas) + "\n").encode()
        if v.startswith("bybit"):
            return gzip.compress(texto)
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(_ruta(v, activo, dia).rsplit("/", 1)[1].removesuffix(".zip") + ".csv", texto)
        return b.getvalue()

    def _velas(self, v: str, activo: str, a: int, b: int) -> list[list[str]]:
        suma = dict.fromkeys(range(a // 60_000 * 60_000, b, 60_000), D(0))
        for x in self.ops.get((v, activo), []):
            if (m := x.ms // 60_000 * 60_000) in suma:
                suma[m] += x.base
        if v.startswith("bybit"):                      # las dos de los bordes del fichero tambien son de la bolsa
            for dia in {datetime.fromtimestamp(m / 1000, UTC).replace(hour=0, minute=0) for m in suma}:
                for m in (dia, dia + timedelta(days=1) - R.MINUTO):
                    if (k := int(m.timestamp() * 1000)) in suma:
                        suma[k] += 1
        return [[str(m), "1", "1", "1", "1", f"{s.normalize():f}", "1"] for m, s in suma.items()]

    def contesta(self, ruta: str, q: dict[str, str]) -> bytes | None:
        """El cuerpo de una peticion, o None (404)."""
        for v in FICHERO:
            for activo in OF.ACTIVOS:
                for dia in {x.ts.replace(hour=0, minute=0, second=0, microsecond=0) + d for x in self.ops.get((v, activo), [])
                            for d in (timedelta(0), timedelta(days=1))}:
                    if ruta.removesuffix(".CHECKSUM") == _ruta(v, activo, dia):
                        if (clave := ruta.removesuffix(".CHECKSUM")) not in self.hechos:
                            self.hechos[clave] = self.fichero(v, activo, dia)
                        return self.hechos[clave]
        if ruta.endswith("/api/v3/aggTrades"):
            activo = q["symbol"].removesuffix("USDT")
            todas = list(enumerate(self.ops.get(("binance_spot", activo), []), 9000))
            suyas = ([x for x in todas if x[0] >= int(q["fromId"])] if "fromId" in q else
                     [x for x in todas if int(q["startTime"]) <= x[1].ms <= int(q["endTime"])])[:int(q["limit"])]
            return json.dumps([{"a": i, "p": str(x.precio), "q": f"{x.base:f}", "f": i, "l": i, "T": x.ms, "m": not x.compra} for i, x in suyas]).encode()
        if ruta.endswith("/v5/market/kline"):
            v, activo = f"bybit_{q['category']}", q["symbol"].removesuffix("USDT")
            return json.dumps({"retCode": 0, "result": {"list": self._velas(v, activo, int(q["start"]), int(q["end"]))}}).encode()
        if ruta.endswith("/market/candles") or ruta.endswith("/market/history-candles"):
            datos: Any = self._velas("bitget_usdt", q["symbol"].removesuffix("USDT"), int(q["startTime"]), int(q["endTime"]))
            return json.dumps({"code": "00000", "data": datos}).encode()
        if ruta.endswith("/market/fills-history"):
            if "fills" in self.mudas:
                return json.dumps({"code": "00000", "data": None}).encode()
            activo = q["symbol"].removesuffix("USDT")
            suyas = [(10**6 + 3 * i, x) for i, x in enumerate(self.ops.get(("bitget_usdt", activo), []))]
            suyas = [(i, x) for i, x in suyas if int(q["startTime"]) <= x.ms <= int(q["endTime"]) and i < int(q.get("idLessThan", 10**18))]
            return json.dumps({"code": "00000", "data": [
                {"tradeId": str(i), "symbol": q["symbol"], "price": str(x.precio), "size": f"{x.base:f}", "side": "Buy" if x.compra else "Sell", "ts": str(x.ms)}
                for i, x in reversed(suyas)][:int(q["limit"])]}).encode()
        return None


def _ruta(v: str, activo: str, dia: datetime) -> str:
    inst, d = OF.MERCADOS[v].instrumentos[activo], dia.date().isoformat()
    url = {"binance_spot": R.URL_BINANCE_SPOT, "binance_usdm": R.URL_USDM}.get(v)
    if url is None:
        url = R.URL_BYBIT[v].format(i=inst, d=d) if v in R.URL_BYBIT else R.URL_OKX_DIA.format(c=d.replace("-", ""), i=inst, d=d)
    else:
        url = url.format(i=inst, d=d)
    return "/" + url.split("://", 1)[1]


@contextlib.contextmanager
def sirve(monkeypatch: Any) -> Iterator[Bolsas]:
    """Las bolsas en marcha, y `urllib` llevado a ellas: cualquier otra direccion es un error de la prueba."""
    b = Bolsas()

    class S(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None:
            pass

        def do_GET(self) -> None:
            ruta, _, q = self.path.partition("?")
            b.pedidos.append(self.path)
            if codigo := next((c for x, c in b.codigos.items() if x in ruta), 0):
                self.send_response(codigo)
                self.end_headers()
                return
            cuerpo = b.contesta(ruta, dict(urllib.parse.parse_qsl(q)))
            if cuerpo and any(x in ruta for x in b.cortados):
                cuerpo = cuerpo[:len(cuerpo) // 2]
            if cuerpo is None:
                self.send_response(404)
                self.end_headers()
                return
            md5 = base64.b64encode(hashlib.md5(cuerpo).digest()).decode()
            if ruta.endswith(".CHECKSUM"):
                cuerpo = f"{hashlib.sha256(cuerpo).hexdigest()}  {ruta.rsplit('/', 1)[1].removesuffix('.CHECKSUM')}\n".encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Content-MD5", md5)
            self.end_headers()
            self.wfile.write(cuerpo)

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), S)
    b.puerto = s.server_address[1]
    threading.Thread(target=s.serve_forever, daemon=True).start()
    abre = R.urllib.request.urlopen

    def aqui(peticion: Any, *a: Any, **k: Any) -> Any:
        url = peticion.full_url if hasattr(peticion, "full_url") else peticion
        return abre(f"http://127.0.0.1:{b.puerto}/{url.split('://', 1)[1]}", *a, **k)

    monkeypatch.setattr(R.urllib.request, "urlopen", aqui)
    monkeypatch.setattr(R, "PAUSA_OKX_S", 0.0)
    monkeypatch.setattr(R, "PAUSA_S", dict.fromkeys(R.PAUSA_S, 0.0))
    try:
        yield b
    finally:
        monkeypatch.setattr(R.urllib.request, "urlopen", abre)       # dos seguidas en una prueba: cada una, la suya
        s.shutdown()
        s.server_close()

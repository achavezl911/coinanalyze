"""Lo comun de las pruebas de OJO-5: PostgreSQL de verdad con sql/schema.sql (el fixture `base` de tests/test_bot.py), el
Bot de verdad y un Telegram y un Bybit de mentira a los que se les dice cuando fallar."""

import importlib.util
import pathlib
import sys

import httpx

RAIZ = pathlib.Path(__file__).resolve().parents[1]
for d in (RAIZ, RAIZ / "tests"):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

from test_bot import _espera, base  # noqa: E402,F401
from test_bot_r3 import ENTORNO, _mundo  # noqa: E402,F401

from app.bot import servicio as sv  # noqa: E402

M = 60_000


def carga_semanal():
    spec = importlib.util.spec_from_file_location("semanal_ojo5", RAIZ / "tools" / "bot" / "semanal.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Mundo:
    """Bybit, la API local, el modelo y Telegram. `falla` es una lista de funciones (ruta, cuerpo) -> Response o None: la
    primera que responda, gana; si ninguna, contesta el mundo de tests/test_bot_r3.py. `textos`: lo que llego al chat."""

    def __init__(self, posiciones, ops=()):
        self.cuenta, self.falla, self.ops = {}, [], list(ops)
        self.posiciones = posiciones
        self.sano = _mundo([[]], self.ops, self.cuenta)

    @property
    def textos(self):
        return self.cuenta.setdefault("textos", [])

    def http(self):
        async def responde(r: httpx.Request) -> httpx.Response:
            await r.aread()
            for f in self.falla:
                x = f(r.url.path, r)
                if x is not None:
                    return x
            if r.url.path == "/v5/position/list":
                return httpx.Response(200, json={"retCode": 0, "result": {"list": self.posiciones}})
            return await self.sano.send(httpx.Request(r.method, r.url, headers=r.headers, content=r.content))
        return httpx.AsyncClient(transport=httpx.MockTransport(responde))


def pos(entrada, actualizada, marca=None, stop="", lado="Buy", simbolo="SOLUSDT", cantidad="3", **kw) -> dict:
    return {"symbol": simbolo, "side": lado, "size": cantidad, "avgPrice": str(entrada), "markPrice": str(marca or entrada),
            "leverage": "50", "liqPrice": "", "stopLoss": str(stop), "takeProfit": "", "createdTime": "1792400000000",
            "updatedTime": str(actualizada)} | kw


async def tic(bot, monkeypatch, ms: int):
    monkeypatch.setattr(sv.time, "time", lambda: ms / 1000)
    await bot.tic_bybit()
    await _espera(bot)

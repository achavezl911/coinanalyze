"""T51-R · el Bot DE VERDAD (app/bot/servicio.py) contra una cuenta INVENTADA y una base de Postgres: vidas con su hora verdadera, y lo
que la bolsa ensena de ellas -position/list con un updatedTime que se mueve con cada ejecucion, con el stop y con el funding;
closed-pnl; y execution/list, con el funding dentro como lo da Bybit-. Los relojes son el simulado: tambien el de las filas que la
base fecha sola. La verdad de cada vida (tests/simulador_bot.py, Vida) nunca pasa por app/registro."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import httpx
from simulador_bot import Vida, construye
from t51_apoyo import EVALUADAS, ms
from test_bot import _EnFila, _espera
from test_bot_r3 import ENTORNO

from app.bot import servicio as sv
from app.registro import escritor

M = 60_000


def vida(n: int, par: str, lado: int, eventos: list[tuple], objetivo: float | None = None, funding: tuple = ()) -> Vida:
    """eventos: [(hora, tipo, cantidad, precio)], tipos abre | anade | parcial | cierra | stop (precio None: lo quita)."""
    v = Vida(n, f"{par}:{'Buy' if lado > 0 else 'Sell'}", lado, [(ms(t), tipo, q, p, f"{k}") for k, (t, tipo, q, p) in enumerate(eventos)])
    v.objetivo, v.pagos = objetivo, tuple(ms(t) for t in funding)
    return construye(v, 0, lambda _: 0, funding=v.pagos)


class _Conn:
    """La conexion del registro: la misma base que la del bot (en fila), con sus transacciones."""

    def __init__(self, bot, c):
        self._bot, self.db = bot, c

    def __getattr__(self, k):
        return getattr(self._bot, k)


class Mundo:
    def __init__(self, c, vidas: list[Vida], monkeypatch, ejecuciones: str | dict = "ok", pagina: int = 100):
        self.c, self.vidas, self.ejecuciones, self.pagina = c, vidas, ejecuciones, pagina
        self.t, self.bot, self.textos, self.pedidas = 0, None, [], []
        EVALUADAS.clear()
        monkeypatch.setattr(sv.time, "time", lambda: self.t / 1000)

    async def prepara(self) -> None:
        await self.c.execute("DELETE FROM bot_estado")
        for tabla in ("bot_crudo", "bot_evaluacion", "bot_evento", "bot_operacion"):
            if await self.c.fetchval("SELECT count(*) FROM information_schema.columns WHERE table_name = $1 AND column_name = 'ts'", tabla):
                await self.c.execute(f"ALTER TABLE {tabla} ALTER ts SET DEFAULT current_setting('t51.ahora')::timestamptz")

    async def pon(self, t: int) -> None:
        self.t = t
        await self.c.execute("SELECT set_config('t51.ahora', to_timestamp($1::float8 / 1000)::text, false)", t)

    # --- la bolsa
    def _lista(self) -> list[dict]:
        out = []
        for v in self.vidas:
            if e := v.estado(self.t, True, v.pagos):
                q, ent, u, stop = e
                par, side = v.clave.split(":")
                out.append({"symbol": par, "side": side, "size": repr(round(q, 10)), "avgPrice": repr(ent), "markPrice": repr(ent), "leverage": "50",
                            "liqPrice": "", "stopLoss": repr(stop) if stop else "", "takeProfit": repr(v.objetivo) if v.objetivo else "",
                            "positionIM": "", "unrealisedPnl": "", "createdTime": "1700000000000", "updatedTime": str(u)})
        return out

    def _ejecuciones(self, par: str, desde: int, hasta: int, cursor: int) -> dict:
        filas = []
        for v in self.vidas:
            if v.clave.split(":")[0] != par:
                continue
            for k, (t, tipo, q, p, _) in enumerate(v.eventos):
                if tipo != "stop":
                    abre = tipo in ("abre", "anade")
                    q = v.estado(t - 1)[0] if tipo == "cierra" else q
                    filas.append({"execId": f"{v.n}-{k}", "symbol": par, "side": "Buy" if abre == (v.lado > 0) else "Sell", "execQty": repr(q),
                                  "execPrice": repr(p), "execTime": str(t), "execType": "Trade", "closedSize": "0" if abre else repr(q)})
            for t in v.pagos:
                if e := v.estado(t):
                    filas.append({"execId": f"f{v.n}-{t}", "symbol": par, "side": "Sell", "execQty": repr(e[0]), "execPrice": repr(e[1]),
                                  "execTime": str(t), "execType": "Funding", "closedSize": "0"})
        filas = sorted((f for f in filas if desde <= int(f["execTime"]) <= min(hasta, self.t)), key=lambda f: -int(f["execTime"]))
        return {"list": filas[cursor:cursor + self.pagina], "nextPageCursor": str(cursor + self.pagina) if cursor + self.pagina < len(filas) else ""}

    async def get(self, ruta: str, **kw) -> dict:
        if ruta == "/v5/user/query-api":
            return {"retCode": 0, "result": {"readOnly": 1, "ips": ["*"]}}
        if ruta == "/v5/position/list":
            return {"retCode": 0, "result": {"list": self._lista()}}
        if ruta == "/v5/position/closed-pnl":
            filas = sorted((f for v in self.vidas for f in v.filas if f["visible"] <= self.t), key=lambda f: -f["b"])
            return {"retCode": 0, "result": {"nextPageCursor": "", "list": [
                {"symbol": f["symbol"], "orderId": f["orden"], "side": "x", "closedSize": repr(f["q"]), "avgEntryPrice": repr(f["e"]), "execType": "Trade",
                 "avgExitPrice": repr(f["x"]), "closedPnl": repr(f["pnl"]), "leverage": "50", "updatedTime": str(f["b"]), "createdTime": str(f["c"]),
                 "fillCount": str(f["fills"])} for f in filas]}}
        if ruta == "/v5/execution/list":
            self.pedidas.append(kw)
            assert kw["endTime"] - kw["startTime"] <= 7 * 86400_000 and kw["limit"] <= 100
            modo = self.ejecuciones.get(kw["symbol"], "ok") if isinstance(self.ejecuciones, dict) else self.ejecuciones
            if modo == "caida":
                raise httpx.ConnectError("sin red (inventada)")
            if modo == "permiso":
                return {"retCode": 10005, "retMsg": "Permission denied"}
            return {"retCode": 0, "result": self._ejecuciones(kw["symbol"], kw["startTime"], kw["endTime"], int(kw.get("cursor") or 0))}
        if ruta == "/v5/market/risk-limit":
            return {"retCode": 0, "result": {"list": []}}
        raise AssertionError(f"ruta no prevista: {ruta}")

    # --- el bot
    async def arranca(self) -> None:
        b = sv.Bot(ENTORNO | {"BOT_INFORMES": "/tmp"}, _EnFila(self.c), None)

        async def manda(texto, *a, **k):
            self.textos.append((self.t, texto))
            return True

        async def sobre(activo):
            return {}, {"decide": {"bias": {"value": "LONG"}, "evaluable": {"value": True}}}

        async def opus(ruta, texto):
            return {"texto": "VEREDICTO: A FAVOR", "error": None, "id": None}

        b.bybit, b.manda, b.sobre, b.opus = self, manda, sobre, opus
        b.registro.bot = _Conn(b, self.c)
        self.bot = b
        await b.carga()

    async def tic(self, t: int, registro: bool = True) -> None:
        """Un minuto del bot: lee la cuenta, evalua, deja su latido y, a los 30 s, la pasada del registro."""
        await self.pon(t)
        if self.bot is None:
            await self.arranca()
        await self.bot.tic_bybit()
        await _espera(self.bot)
        await self.bot.latido()
        if registro:
            await self.pon(t + 30_000)
            await self.bot.registro.tic()

    async def corre(self, desde: datetime, hasta: datetime, parado: tuple = (), reinicia: tuple = (), cada: int = M) -> None:
        """De `desde` a `hasta`, una lectura por minuto. parado: [(a, b)] sin bot; reinicia: horas en que muere y vuelve en ese minuto."""
        quedan = sorted(ms(t) for t in reinicia)
        for t in range(ms(desde), ms(hasta) + 1, cada):
            if any(ms(a) <= t < ms(b) for a, b in parado):
                self.bot = None
                continue
            while quedan and quedan[0] <= t:
                quedan.pop(0)
                self.bot = None
            await self.tic(t)


async def filas(c) -> list:
    """Lo apuntado, por orden de apertura: contexto y cierre juntos."""
    fs = await c.fetch("SELECT c.*, r.posicion IS NOT NULL AS con_cierre, r.cerrada, r.neto_pb, r.r, r.mae_sigmas, r.mfe_sigmas, r.duracion_min, r.motivo,"
                       " r.detalle FROM operacion_contexto c LEFT JOIN operacion_cierre r USING (posicion) ORDER BY c.abierta, c.posicion")
    return [SimpleNamespace(**(dict(f) | {"contexto": json.loads(f["contexto"]), "detalle": json.loads(f["detalle"]) if f["detalle"] else None}))
            for f in fs]


def errores(m: Mundo) -> dict:
    return {k: v for k, v in m.bot.estado["errores"].items() if escritor.OP in k and not v.get("resuelto")}

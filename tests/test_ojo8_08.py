"""OJO-8 · 08: una operacion ilegible dentro de un lote tira el lote entero, y su minuto sale con 60 s, definitivo y sin hueco.

app/orderflow.py escucha(): cualquier excepcion de interpreta() deja `ops` vacio, suma uno en mal_formados y sigue. En las bolsas sin numero de uno
en uno (bybit_linear, bitget_usdt) nadie lo echa en falta. El scalp, con el mismo mensaje, quita segundos al minuto (Escucha.tira, COMB1)."""

from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict

import pytest
from lg1_mundo import Venue, corre
from ojo8_util import Base
from test_lg1_corte import _alm

from app import orderflow as of

LOTE = 40


class Bybit(Venue):
    """publicTrade de lineal: un mensaje por segundo y moneda. En `cuando`, uno de BTC trae LOTE operaciones y la ultima, `v` = `malo`."""

    def __init__(self, reloj, cuando: float, malo: str) -> None:
        super().__init__(reloj)
        self.cuando, self.malo, self.n, self.mandadas = cuando, malo, 0, defaultdict(int)

    def _op(self, s: str, v: str) -> dict:
        self.n += 1
        return {"T": int(self.reloj.time() * 1000), "s": s, "S": "Buy", "v": v, "p": "81000.10", "L": "PlusTick",
                "i": f"00000000-0000-5000-8000-{self.n:012d}", "BT": False, "seq": self.n}

    async def late(self) -> None:
        while True:
            for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
                if not self.viva:
                    continue
                ops = [self._op(s, "0.010")]
                if s == "BTCUSDT" and self.cuando <= self.reloj.time() < self.cuando + 1:
                    ops = [self._op(s, "0.500") for _ in range(LOTE - 1)] + [self._op(s, self.malo)]
                self.mandadas[s, int(self.reloj.time()) // 60 * 60] += len(ops)
                self.viva.manda({"topic": f"publicTrade.{s}", "type": "snapshot", "ts": int(self.reloj.time() * 1000), "data": ops})
            await asyncio.sleep(1)

    async def recibe(self, c, texto) -> None:
        m = json.loads(texto)
        if m["op"] == "ping":
            c.manda({"success": True, "ret_msg": "pong", "conn_id": "x", "req_id": "", "op": "ping"})
        else:
            c.manda({"success": True, "ret_msg": "", "conn_id": "x", "req_id": "", "op": "subscribe"})


@pytest.mark.parametrize("malo", ["0.500", ""], ids=["control", "una_ilegible"])
def test_un_lote_tirado_no_deja_el_minuto_entero(monkeypatch, malo):
    m = int(time.time()) // 60 * 60 - 3600
    inicio, fuera = float(m - 60), {}

    async def principal(reloj):
        venue, alm = Bybit(reloj, m + 30.0, malo), _alm(inicio)
        monkeypatch.setattr(of, "connect", venue.connect)
        salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
        fuera.update(alm=alm, v=venue, salud=salud)
        tareas = [asyncio.create_task(x) for x in (of.escucha("bybit_linear", alm, salud), venue.late())]
        await asyncio.sleep(260)
        assert not any(t.done() for t in tareas)

    corre(of, monkeypatch, inicio, principal)
    monkeypatch.undo()
    alm, salud = fuera["alm"], fuera["salud"]
    for v in [v for v in alm.coberturas if v != "bybit_linear"]:
        del alm.coberturas[v]

    async def escribe():
        async with Base() as base:
            pool = await base.pool()
            assert await of.vuelca(pool, None, alm, m + 199.0, m - 60.0)
            f = await base.conn.fetchrow("SELECT segundos, operaciones, definitivo FROM orderflow_cobertura WHERE venue='bybit_linear' AND "
                                         "symbol='BTC' AND ts = to_timestamp($1)", m)
            usd = await base.conn.fetchval("SELECT sum(compra_usd) FROM orderflow_celda WHERE venue='bybit_linear' AND symbol='BTC' AND "
                                           "ts = to_timestamp($1)", m)
            h = await base.conn.fetchval("SELECT count(*) FROM data_gap WHERE feed='orderflow' AND symbol='BTC' AND exchange='bybit_linear' "
                                         "AND start_ts <= to_timestamp($1) AND end_ts > to_timestamp($1)", m)
            await pool.close()
            return dict(f), usd, h

    f, usd, h = asyncio.run(escribe())
    mandadas = fuera["v"].mandadas["BTCUSDT", m]
    assert f["operaciones"] == mandadas or f["segundos"] < 60 or h, (
        f"la bolsa mando {mandadas} operaciones y {f}; {usd:.0f} USD en las celdas (el lote eran {(LOTE - 1) * 0.5 * 81000.1:.0f}); huecos {h}; "
        f"mal_formados={dict(salud['mal_formados'])}")

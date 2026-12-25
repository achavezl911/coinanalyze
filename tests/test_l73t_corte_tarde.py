"""L73T-N2 · La conexion de operaciones que lleva 10 s trayendo solo lo que ya se tira (mas de 120 s tarde) se corta y se abre otra. Una vez: si
la nueva tambien viene asi, la siguiente es a los 60 s.

Los cuatro bucles de verdad contra una bolsa falsa con el reloj plantado: cada mensaje dice cuando llega y de cuando es."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from types import SimpleNamespace

import pytest

import app.escucha as oido
import app.libro_local as local
import app.scalp_collector as sc
import app.ws_collector as ws

M = 1_798_000_020 // 60 * 60
SIMBOLOS = tuple(f"{m}USDT_PERP.A" for m in ("BTC", "ETH", "SOL"))
BUCLES = {"futuros binance": (sc, "binance", sc.binance_loop), "futuros bybit": (sc, "bybit", sc.bybit_loop),
          "contado binance": (ws, "binance", lambda: ws.binance_consumer(SIMBOLOS)),
          "contado bybit": (ws, "bybit", lambda: ws.bybit_consumer(SIMBOLOS))}


def _mensaje(venue: str, ms: object, moneda: str, precio: str) -> str:
    par = f"{moneda}USDT"
    if venue == "binance":
        return json.dumps({"stream": f"{par.lower()}@aggTrade", "data": {"e": "aggTrade", "s": par, "p": precio, "q": "1", "T": ms, "m": False}})
    return json.dumps({"topic": f"publicTrade.{par}", "ts": ms, "data": [{"s": par, "p": precio, "v": "1", "T": ms, "S": "Buy"}]})


class Bolsa:
    """`conexiones`: una lista por conexion de (cuando llega, cuanto tarda, moneda[, precio]), en segundos desde M. A la que se acaba sin que la
    corten la corta la bolsa; con la ultima se para."""

    def __init__(self, monkeypatch, bucle: str, conexiones: list[list[tuple]]) -> None:
        self.modulo, self.venue, self.bucle = BUCLES[bucle]
        self.conexiones, self.reloj, self.leidas, self.abiertas = conexiones, float(M), [], []
        hora = SimpleNamespace(time=lambda: self.reloj, monotonic=lambda: self.reloj - M + 1000.0, perf_counter=time.perf_counter)
        for m in (sc, ws, oido, local):
            monkeypatch.setattr(m, "time", hora)
        self.escucha = self.modulo.ESCUCHA[self.venue]
        self.escucha.__init__(self.venue)
        self.almacen = "TRADE_STORE" if self.modulo is sc else "STORE"
        monkeypatch.setattr(self.modulo, self.almacen, sc.TradeStore() if self.modulo is sc else ws.BucketStore())
        monkeypatch.setattr(sc, "BINANCE_BOOK_RECONNECT_TOTAL", 0)
        self.patch = monkeypatch

    def connect(self, *_a, **_k):
        bolsa = self

        class Ws:
            async def __aenter__(self):
                if len(bolsa.abiertas) == len(bolsa.conexiones):
                    raise asyncio.CancelledError  # un corte de mas: que lo diga la cuenta, sin dar vueltas
                self.quedan = list(bolsa.conexiones[len(bolsa.abiertas)])
                bolsa.abiertas.append(bolsa.reloj - M)
                bolsa.leidas.append(0)
                return self

            async def __aexit__(self, *_a):
                return False

            async def send(self, _m):
                return None

            async def recv(self):
                if not self.quedan:
                    raise asyncio.CancelledError if len(bolsa.abiertas) == len(bolsa.conexiones) else OSError("caida")
                llega, tarda, moneda, *precio = self.quedan.pop(0)
                bolsa.reloj = max(bolsa.reloj, M + llega)
                bolsa.leidas[-1] += 1
                ms = tarda if isinstance(tarda, str) else round((M + llega - tarda) * 1000)
                return _mensaje(bolsa.venue, ms, moneda, *(precio or ["100"]))

        return Ws()

    async def corre(self) -> Bolsa:
        dormir = asyncio.sleep

        async def sleep(s, *_a, **_k):
            self.reloj += s
            await dormir(0)

        with self.patch.context() as p:
            p.setattr(asyncio, "sleep", sleep)
            p.setattr(sc.websockets, "connect", self.connect)
            p.setattr(ws, "connect", self.connect)
            with pytest.raises(asyncio.CancelledError):
                await self.bucle()
        return self

    def guardadas(self) -> int:
        return sum(b.trade_count for b in getattr(self.modulo, self.almacen).minute.values())

    def segundos(self, minuto: int) -> int:
        simbolo = next(iter(k[0] for k in getattr(self.modulo, self.almacen).minute if k[0].startswith("BTC")))
        return oido.segundos_cubiertos(M + minuto * 60, 0.0, None, self.escucha.cortes(simbolo))


def _tarde(desde: float, cuantas: int, cada: float = 1.0, tarda: float = 121.0, moneda: str = "BTC") -> list[tuple]:
    return [(desde + i * cada, tarda, moneda) for i in range(cuantas)]


def _cortes(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "error=TodoTarde" in r.getMessage()]


@pytest.mark.parametrize("bucle", BUCLES)
async def test_a_los_diez_segundos_de_solo_atrasadas_se_corta_y_se_abre_otra(bucle, monkeypatch, caplog):
    """Una a tiempo, once atrasadas (del segundo 1 al 11) y nada mas: la undecima corta. La conexion nueva viene a tiempo y no pasa nada mas."""
    caplog.set_level(logging.WARNING)
    b = await Bolsa(monkeypatch, bucle, [[(0, 0, "BTC"), *_tarde(1, 40)], [(t, 0.1, "BTC") for t in range(30, 400, 2)]]).corre()
    assert b.leidas[0] == 12 and len(b.abiertas) == 2 and b.guardadas() == 1 + len(range(30, 400, 2))
    (linea,) = _cortes(caplog)
    assert "cerro=nosotros motivo='10 s trayendo solo operaciones de hace mas de 120 s'" in linea and "disconnected" in linea
    # covered_seconds: lo de siempre en un corte, de la ultima oida (M) a la primera de la conexion nueva (M+29,9)
    assert [b.segundos(m) for m in (0, 1, 2)] == [30, 60, 60]
    assert sc.BINANCE_BOOK_RECONNECT_TOTAL == 0  # cuenta los reciclados programados, y este no lo es


@pytest.mark.parametrize("bucle", BUCLES)
@pytest.mark.parametrize(("ultima", "corta"), [(9.999, False), (10.0, True)])
async def test_el_borde_de_los_diez_segundos(bucle, ultima, corta, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    b = await Bolsa(monkeypatch, bucle, [[(0, 0, "BTC"), (1, 121, "BTC"), (1 + ultima, 121, "ETH")], [(60, 0, "BTC")]]).corre()
    assert len(_cortes(caplog)) == corta and len(b.abiertas) == 2


@pytest.mark.parametrize("bucle", BUCLES)
@pytest.mark.parametrize(("tarda", "corta"), [(120.0, 0), (120.001, 1)])
async def test_a_120_s_justos_se_guarda_y_no_corta(bucle, tarda, corta, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    b = await Bolsa(monkeypatch, bucle, [_tarde(0, 30, tarda=tarda), [(90, 0, "BTC")]]).corre()
    assert len(_cortes(caplog)) == corta and b.guardadas() == (1 if corta else 31)


@pytest.mark.parametrize("bucle", BUCLES)
async def test_una_a_tiempo_en_medio_empieza_la_cuenta(bucle, monkeypatch, caplog):
    """Tambien si es de otra moneda: la conexion trae algo que se guarda."""
    caplog.set_level(logging.WARNING)
    trozos = [x for k in range(6) for x in (*_tarde(k * 10, 10), (k * 10 + 9.75, 119.0, "ETH"))]
    b = await Bolsa(monkeypatch, bucle, [trozos]).corre()
    assert not _cortes(caplog) and b.guardadas() == 6


@pytest.mark.parametrize("bucle", BUCLES)
@pytest.mark.parametrize(("ultima", "cortes"), [(59.999, 1), (60.0, 2)])
async def test_un_corte_y_no_una_cadena(bucle, ultima, cortes, monkeypatch, caplog):
    """La conexion nueva viene igual de tarde: hasta los 60 s de su primera atrasada no se corta otra vez."""
    caplog.set_level(logging.WARNING)
    segunda = [*_tarde(20, 59), (20 + ultima, 121, "BTC")]
    await Bolsa(monkeypatch, bucle, [_tarde(0, 11), segunda, [(200, 0, "BTC")]]).corre()
    dichos = _cortes(caplog)
    assert len(dichos) == cortes and "'10 s " in dichos[0] and all("'60 s " in x for x in dichos[1:])


@pytest.mark.parametrize("bucle", BUCLES)
async def test_con_una_a_tiempo_vuelven_los_diez_segundos(bucle, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    await Bolsa(monkeypatch, bucle, [_tarde(0, 11), [(20, 0, "BTC"), *_tarde(21, 11)], [(60, 0, "BTC")]]).corre()
    assert [x.split("motivo='")[1][:4] for x in _cortes(caplog)] == ["10 s", "10 s"]


@pytest.mark.parametrize("bucle", BUCLES)
async def test_ponerse_al_dia_tras_un_paron_nuestro_no_corta(bucle, monkeypatch, caplog):
    """140 s parados y el socket se lee en 6: los primeros 20 s de cinta se tiran, y el resto se guarda por la misma conexion."""
    caplog.set_level(logging.WARNING)
    lote = [(140 + i * 6 / 140, 140 + i * 6 / 140 - i, "BTC") for i in range(141)]
    b = await Bolsa(monkeypatch, bucle, [lote]).corre()
    assert not _cortes(caplog) and 115 <= b.guardadas() < 141


@pytest.mark.parametrize("bucle", BUCLES)
@pytest.mark.parametrize("mala", [("0", "100"), ("no", "100"), (2 * 3600.0, "100"), (-60.0, "100"), (5.0, "nan")])
async def test_lo_que_se_tira_por_otra_cosa_ni_corta_ni_cuenta_como_a_tiempo(bucle, mala, monkeypatch, caplog):
    """Sin hora, de otro dia, adelantada o ilegible: no dice que la conexion vaya tarde; y tampoco que vaya bien."""
    caplog.set_level(logging.WARNING)
    solas = [(i, mala[0], "BTC", mala[1]) for i in range(30)]
    await Bolsa(monkeypatch, bucle, [solas]).corre()
    assert not _cortes(caplog)
    mezcla = sorted(_tarde(0, 11) + [(i + 0.5, mala[0], "BTC", mala[1]) for i in range(10)], key=lambda x: x[0])
    await Bolsa(monkeypatch, bucle, [mezcla, [(60, 0, "BTC")]]).corre()
    assert len(_cortes(caplog)) == 1


@pytest.mark.parametrize("bucle", BUCLES)
async def test_cada_conexion_lleva_su_cuenta(bucle, monkeypatch, caplog):
    """Ocho segundos tarde en una que corta la bolsa y ocho en la siguiente no son diez."""
    caplog.set_level(logging.WARNING)
    b = await Bolsa(monkeypatch, bucle, [_tarde(0, 9), _tarde(14, 9), [(60, 0, "BTC")]]).corre()
    assert not _cortes(caplog) and b.leidas == [9, 9, 1]


@pytest.mark.parametrize("bucle", BUCLES)
@pytest.mark.parametrize(("empieza", "deprisa"), [(125, 1.2), (130, 1.5), (300, 10)])
async def test_la_que_se_pone_al_dia_no_se_corta(bucle, empieza, deprisa, monkeypatch, caplog):
    """Con el retraso bajando, los 120 s que quedan en el socket se van a guardar: solo se pierde lo que ya era tarde."""
    caplog.set_level(logging.WARNING)
    lote, t = [], float(empieza)
    for i in range(1200):
        t = max(t + 1 / deprisa, float(i))
        lote.append((t, t - i, "BTC"))
    b = await Bolsa(monkeypatch, bucle, [lote]).corre()
    assert not _cortes(caplog) and b.guardadas() == sum(round(x[1], 3) <= 120 for x in lote)

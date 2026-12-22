"""LG1 · punto 1: un libro que se queda sin foto en una conexion viva se vuelve a pedir con espera creciente y, pasado
ATASCO_S, hace empezar de nuevo la conexion, sin que una averia larga del venue tumbe los libros sanos cada minuto."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from types import SimpleNamespace

import httpx
import pytest
from lg1_mundo import Coinbase, Conexion, Venue, caida, corre

from app import libro as lb

INICIO = 1_797_500_000.0


def _salud() -> dict:
    return {"caidas": Counter(), "mal_formados": Counter(), "reconexiones": Counter()}


def _libros(venue: str) -> dict:
    return {a: lb.Libro(venue, a) for a in lb.ACTIVOS}


def _huecos(lib: lb.Libro, desde: float, hasta: float) -> float:
    """Segundos de [desde, hasta) sin libro."""
    dentro = [(max(a, desde), min(hasta if b is None else b, hasta)) for a, b in lib.cob.tramos]
    return hasta - desde - sum(max(0.0, b - a) for a, b in dentro)


def _coinbase(monkeypatch, foto_mala, guion, dura: float):
    """El colector contra Coinbase durante `dura` s; `guion(venue, reloj)` corre a la vez. Devuelve (venue, libros, salud)."""
    fuera = {}

    async def principal(reloj):
        venue = Coinbase(reloj, foto_mala)
        monkeypatch.setattr(lb, "connect", venue.connect)
        libros, salud = _libros("coinbase_spot"), _salud()
        fuera.update(v=venue, libros=libros, salud=salud)
        tareas = [asyncio.create_task(x) for x in (lb.escucha(lb.VENUES["coinbase_spot"], libros, salud, None),
                                                   venue.late(), guion(venue, reloj))]
        await asyncio.sleep(dura)
        assert not tareas[0].done()

    corre(lb, monkeypatch, INICIO, principal)
    return fuera["v"], fuera["libros"], fuera["salud"]


def test_una_foto_mala_repetida_no_deja_el_libro_sin_suscribir(monkeypatch):
    """El caso de las 7 h: el venue vacia un lado de ETH y las tres primeras fotos nuevas vienen igual. Antes se pedia
    otra vez en el acto (tres mensajes cada una), Coinbase rechazaba desde el noveno y ya nadie la volvia a pedir."""
    fallos = {"n": 3}

    def foto_mala(_c, prod, t):
        if prod == "ETH-USD" and t > INICIO + 10 and fallos["n"]:
            fallos["n"] -= 1
            return True
        return False

    async def guion(venue, _reloj):
        await asyncio.sleep(20)
        venue.rompe("ETH-USD")

    venue, libros, salud = _coinbase(monkeypatch, foto_mala, guion, 3600)
    assert libros["ETH"].valido and venue.conexiones[-1].libro == {"BTC-USD", "ETH-USD", "SOL-USD"}
    assert _huecos(libros["ETH"], INICIO + 20, INICIO + 3600) == pytest.approx(35, abs=1)  # pedida a los 0, 5, 15 y 35 s
    assert venue.rechazos == 0 and salud["caidas"]["coinbase_spot"] == 0
    assert all(_huecos(libros[a], INICIO + 5, INICIO + 3600) == 0 for a in ("BTC", "SOL"))  # los sanos, ni un segundo
    pedido = [json.loads(x) for t, x in venue.conexiones[0].enviado if t > INICIO + 1]
    assert [m["type"] for m in pedido] == ["unsubscribe", "subscribe"] * 4
    assert {m["channel"] for m in pedido} == {"level2"} and {tuple(m["product_ids"]) for m in pedido} == {("ETH-USD",)}


def test_el_rechazo_del_venue_queda_en_el_registro(caplog):
    v = lb.VENUES["coinbase_spot"]
    assert lb.procesa(v, _libros("coinbase_spot"), '{"type":"error","message":"rate limit exceeded"}', 1.0, {"seq": 7}) == []
    assert "libro_rechazo venue=coinbase_spot" in caplog.text and "rate limit exceeded" in caplog.text


def test_si_la_conexion_no_da_foto_buena_se_reconecta_a_los_60_s_y_los_sanos_pierden_segundos(monkeypatch):
    async def guion(venue, _reloj):
        await asyncio.sleep(100)
        venue.rompe("ETH-USD")

    venue, libros, salud = _coinbase(monkeypatch, lambda c, p, t: p == "ETH-USD" and c is venue_1(c) and t > INICIO + 50,
                                     guion, 1000)
    assert len(venue.conexiones) == 2 and salud["caidas"]["coinbase_spot"] == 1 and libros["ETH"].valido
    assert 60 < _huecos(libros["ETH"], INICIO + 5, INICIO + 1000) < 63
    assert 0 < _huecos(libros["BTC"], INICIO + 5, INICIO + 1000) < 2.6  # lo que tarda en volver la conexion


def venue_1(c: Conexion) -> Conexion:
    return c.venue.conexiones[0]


def test_una_averia_de_2_h_y_media_no_es_una_tormenta_de_reconexiones(monkeypatch):
    """Como Coinbase el 2026-12-19: ETH no tiene foto buena en ninguna conexion durante 9000 s."""
    async def guion(venue, _reloj):
        await asyncio.sleep(100)
        venue.rompe("ETH-USD")

    fin = INICIO + 9100
    venue, libros, salud = _coinbase(monkeypatch, lambda c, p, t: p == "ETH-USD" and INICIO + 50 < t < fin, guion, 12_000)
    veces = [c.enviado[0][0] - INICIO for c in venue.conexiones[1:]]
    esperas = [round(b - a, -1) for a, b in zip([100, *veces], veces, strict=False)]
    assert esperas[:6] == [60, 120, 240, 480, 960, 1800] and set(esperas[6:]) == {1800} and len(veces) == 8
    assert _huecos(libros["BTC"], INICIO + 5, INICIO + 12_000) < 8 * 2.6
    assert libros["ETH"].valido and _huecos(libros["ETH"], fin, INICIO + 12_000) < 81  # y vuelve sin esperar a la siguiente
    assert venue.rechazos == 0


def test_tras_curarse_y_aguantar_la_siguiente_averia_se_atiende_a_los_60_s(monkeypatch):
    """Dos averias separadas por mas que la espera alcanzada (120 s): la segunda empieza de nuevo en 60 s."""
    malas = [(100, 150), (400, 450)]

    async def guion(venue, _reloj):
        for (a, _b), t in zip(malas, (100, 300), strict=True):
            await asyncio.sleep(t)
            del a
            venue.rompe("ETH-USD")

    venue, libros, _ = _coinbase(
        monkeypatch, lambda c, p, t: p == "ETH-USD" and c in c.venue.conexiones[:2] and (
            (c is venue_1(c) and t > INICIO + 50) or (c is not venue_1(c) and t > INICIO + 390)), guion, 900)
    veces = [c.enviado[0][0] - INICIO for c in venue.conexiones]
    assert len(veces) == 3 and [round(x, -1) for x in veces] == [0, 160, 460] and libros["ETH"].valido


@pytest.mark.parametrize(("lleva", "toca"), [(59.0, False), (60.0, False), (61.0, True)])
def test_el_borde_de_los_60_s(lleva, toca):
    v, libros = lb.VENUES["coinbase_spot"], _libros("coinbase_spot")
    for a in ("BTC", "SOL"):
        libros[a].valida(0.0)
    libros["ETH"].invalida(1000.0, "un lado vacio", "source_failure")
    p = lb.Paciencia()
    assert (p.atascado(v, libros, 0.0, 1000.0 + lleva) is libros["ETH"]) is toca
    assert p.espera == (120.0 if toca else 60.0)


def test_la_espera_se_cuenta_dentro_de_la_conexion_y_el_reloj_atras_no_la_alarga():
    v, libros = lb.VENUES["coinbase_spot"], _libros("coinbase_spot")
    libros["ETH"].invalida(1000.0, "un lado vacio", "source_failure")
    p = lb.Paciencia()
    assert p.atascado(v, libros, 1050.0, 1100.0) is None  # 100 s sin libro, pero 50 en esta conexion
    assert p.atascado(v, libros, 1050.0, 1110.1) is libros["ETH"]
    libros["ETH"].mal_desde = 5000.0  # el reloj retrocede de 5000 a 2000: los 120 s de ahora se cuentan desde 2000
    assert p.atascado(v, libros, 0.0, 2000.0) is None and libros["ETH"].mal_desde == 2000.0
    assert p.atascado(v, libros, 0.0, 2121.0) is not None


def test_una_foto_con_un_lado_vacio_no_cuenta_como_haberse_curado():
    v, libros = lb.VENUES["coinbase_spot"], _libros("coinbase_spot")
    foto = {"channel": "l2_data", "timestamp": "2026-12-17T23:49:49.000000Z", "events": [{
        "type": "snapshot", "product_id": "ETH-USD",
        "updates": [{"side": "bid", "price_level": "2900", "new_quantity": "1"}]}]}
    for n, t in enumerate((100.0, 105.0, 130.0)):
        lb.procesa(v, libros, json.dumps({**foto, "sequence_num": n}), t, {"seq": n - 1})
    assert not libros["ETH"].valido and libros["ETH"].motivo == "un lado vacio" and libros["ETH"].mal_desde == 100.0
    foto["events"][0]["updates"].append({"side": "offer", "price_level": "2901", "new_quantity": "1"})
    lb.procesa(v, libros, json.dumps({**foto, "sequence_num": 3}), 140.0, {"seq": 2})
    assert libros["ETH"].valido and libros["ETH"].mal_desde is None


class _Binance(Venue):
    """<s>@depth@100ms de USD-M, una diferencia por segundo y activo; la foto REST la da `get`."""

    def __init__(self, reloj, rest_cae) -> None:
        super().__init__(reloj)
        self.rest_cae, self.u, self.fotos = rest_cae, 100, []

    async def late(self) -> None:
        while True:
            await asyncio.sleep(0.5)
            self.u += 1
            for s, q in (("BTCUSDT", 88000), ("ETHUSDT", 2900), ("SOLUSDT", 57)):
                if self.viva:
                    self.viva.manda({"stream": f"{s.lower()}@depth@100ms", "data": {
                        "e": "depthUpdate", "E": int(self.reloj.time() * 1000), "T": 0, "s": s, "U": self.u, "u": self.u,
                        "pu": self.u - 1, "b": [[str(q - 1), "2"]], "a": [[str(q + 1), "2"]]}})

    async def get(self, url, **_k):
        self.fotos.append(self.reloj.time())
        s = url.split("symbol=")[1].split("&")[0]
        await asyncio.sleep(0.3)
        if self.rest_cae(s, self.reloj.time()):
            raise httpx.ConnectError("All connection attempts failed")
        q = {"BTCUSDT": 88000, "ETHUSDT": 2900, "SOLUSDT": 57}[s]
        cuerpo = {"lastUpdateId": self.u, "bids": [[str(q - k), "1"] for k in range(1, 30)],
                  "asks": [[str(q + k), "1"] for k in range(1, 30)]}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: cuerpo)


def test_con_la_foto_rest_de_binance_caida_no_se_tumban_los_libros_que_van_bien(monkeypatch):
    """Reconectar no arregla el REST, y al volver los otros dos necesitarian una foto que no hay."""
    fuera = {}

    async def principal(reloj):
        venue = _Binance(reloj, lambda s, t: s == "ETHUSDT" and t < INICIO + 700)
        monkeypatch.setattr(lb, "connect", venue.connect)
        libros, salud = _libros("binance_usdm"), _salud()
        fuera.update(v=venue, libros=libros)
        tareas = [asyncio.create_task(x) for x in (  # noqa: F841 -- que no se las lleve el recolector
            lb.escucha(lb.VENUES["binance_usdm"], libros, salud, venue), venue.late())]
        await asyncio.sleep(1000)

    corre(lb, monkeypatch, INICIO, principal)
    assert len(fuera["v"].conexiones) == 1
    assert [round(_huecos(fuera["libros"][a], INICIO + 5, INICIO + 1000)) for a in ("BTC", "SOL")] == [0, 0]
    assert 695 <= _huecos(fuera["libros"]["ETH"], INICIO + 5, INICIO + 1000) < 700


def test_un_venue_que_cae_y_vuelve_treinta_veces(monkeypatch):
    async def guion(venue, _reloj):
        for _ in range(30):
            await asyncio.sleep(90)
            venue.viva.manda(caida())

    venue, libros, salud = _coinbase(monkeypatch, lambda *_a: False, guion, 30 * 90 + 60)
    assert len(venue.conexiones) == 31 and salud["caidas"]["coinbase_spot"] == 30
    assert all(x.valido and _huecos(x, INICIO + 5, INICIO + 2760) < 30 * 2 for x in libros.values())
    assert venue.rechazos == 0

"""CAP-5 · las operaciones de los futuros de Binance, como aggTrade y por su propia conexion; el libro, por la suya; y la vuelta rapida con su freno.

La bolsa y la linea estrecha son las de cap5_bolsa: websockets de verdad y la cinta real de K108-flujo."""

from __future__ import annotations

import asyncio
import collections
import inspect
import json
import logging
import math
import random
import time
from types import SimpleNamespace

import cap5_bolsa as cb
import pytest
from websockets.exceptions import ConnectionClosedError

import app.escucha as oido
import app.scalp_collector as sc
from app import orderflow as of

BTC, ETH, SOL = (f"{m}USDT_PERP.A" for m in ("BTC", "ETH", "SOL"))
FALTAN = 0.02


def bucles() -> list:
    """Los de Binance que oyen operaciones o libro: en la base, uno."""
    return [sc.binance_loop, *([sc.binance_libro_loop] if hasattr(sc, "binance_libro_loop") else [])]


@pytest.fixture(autouse=True)
def _de_estreno(monkeypatch):
    monkeypatch.setattr(sc, "TRADE_STORE", sc.TradeStore())
    monkeypatch.setattr(sc, "BOOK_STORE", sc.BookStore())
    monkeypatch.setattr(sc, "ESCUCHA", {v: oido.Escucha(v) for v in ("binance", "bybit")})
    monkeypatch.setattr(sc, "LAST_TRADE_EVENT", {(s, v): 0.0 for s in sc.ACTIVE_SYMBOLS for v in ("binance", "bybit")})
    monkeypatch.setattr(sc, "LIBROS_TARDE", sc.LibrosTarde())
    monkeypatch.setattr(sc, "BINANCE_WS", {})
    monkeypatch.setattr(sc, "BINANCE_OIDO", {})


# ------------------------------------------------------------------------------------------- lo que pide cada una
async def test_cada_conexion_pide_lo_suyo_y_donde_se_entrega(monkeypatch):
    pedidas = []

    def connect(url, **k):
        pedidas.append((url, k))
        raise asyncio.CancelledError
    monkeypatch.setattr(sc.websockets, "connect", connect)
    for bucle in bucles():
        with pytest.raises(asyncio.CancelledError):
            await bucle()
    pide = [(url.partition("?")[0], sorted({x.partition("@")[2] for x in url.partition("streams=")[2].split("/")})) for url, _ in pedidas]
    assert pide == [("wss://fstream.binance.com/market/stream", ["aggTrade"]),  # por /stream conecta y no lo entrega (10-17)
                    ("wss://fstream.binance.com/stream", ["depth10@100ms", "forceOrder"])]
    assert all({x.partition("@")[0].upper() for x in url.partition("streams=")[2].split("/")} == set(cb.PARES) for url, _ in pedidas)
    assert all(k["open_timeout"] == 30 for _, k in pedidas)


def test_el_colector_arranca_las_dos():
    fuente = inspect.getsource(sc._corre)
    assert fuente.count("asyncio.create_task(binance_loop())") == 1 and fuente.count("asyncio.create_task(binance_libro_loop())") == 1


# ------------------------------------------------------------------------------------------- la rafaga y los cortes, por sockets
class Corrida:
    def __init__(self) -> None:
        self.oidas: set[tuple[str, int]] = set()  # (par, numero de ejecucion)
        self.miradas: list[tuple[float, frozenset, frozenset]] = []  # (segundo, monedas con operaciones vivas, con libro)
        self.bolsa: cb.Bolsa
        self.linea: cb.Linea

    def abre(self, canal: str) -> list[float]:
        return [t for t, canales, que in self.bolsa.dicho if que == "abre" and canal in canales]


async def corre(monkeypatch, ops: list[cb.Junta], hasta: float, *, bytes_s: float = 50e6, retraso: float = 0.01, cola: float = 1.5, **bolsa) -> Corrida:
    c = Corrida()
    c.bolsa = cb.Bolsa(ops, time.time() + 1.5, hasta, **bolsa)
    c.linea = None
    trata = sc.handle_binance

    async def apunta(m):
        d = m.get("data", {})
        if d.get("e") in ("aggTrade", "trade"):
            c.oidas.update((d["s"], n) for n in (range(d["f"], d["l"] + 1) if d["e"] == "aggTrade" else (d["t"],)))
        await trata(m)
    monkeypatch.setattr(sc, "handle_binance", apunta)
    async with c.bolsa.abierta() as puerto:
        c.linea = cb.Linea(puerto, bytes_s, retraso)
        async with c.linea.abierta() as suyo:
            monkeypatch.setattr(sc, "BINANCE_STREAM_BASE", f"ws://127.0.0.1:{suyo}/stream?streams=")
            monkeypatch.setattr(sc, "BINANCE_MARKET_STREAM_BASE", f"ws://127.0.0.1:{suyo}/market/stream?streams=")
            tareas = [asyncio.create_task(b()) for b in bucles()]
            while (t := time.time() - c.bolsa.t0) < hasta + cola:
                c.miradas.append((t, frozenset(s for (s, v), x in sc.LAST_TRADE_EVENT.items() if v == "binance" and x),
                                  frozenset(s for s, _ in sc.BOOK_STORE.books)))
                await asyncio.sleep(FALTAN)
            for x in tareas:
                x.cancel()
            await asyncio.gather(*tareas, return_exceptions=True)
    return c


def sin_declarar(c: Corrida) -> list[cb.Junta]:
    """Las operaciones de la cinta que no se oyeron y cuya hora no cae en ningun tramo de los que la Escucha dice que no oyo."""
    out = []
    for j in c.bolsa.ops:
        if all((j.par, n) in c.oidas for n in range(j.f, j.f + len(j.partes))):
            continue
        t = int((c.bolsa.t0 + j.t) * 1000) / 1000
        if not any(a <= t and (b is None or t <= b) for a, b in sc.ESCUCHA["binance"].cortes(f"{j.par}_PERP.A")):
            out.append(j)
    return out


def usd_oido(par: str) -> float:
    return sum(b.buy_vol_usd + b.sell_vol_usd for (s, v, _), b in sc.TRADE_STORE.minute.items() if s == f"{par}_PERP.A" and v == "binance")


async def test_una_rafaga_por_una_linea_estrecha_ni_se_corta_ni_pierde_nada(monkeypatch):
    """La forma de la del 2026-12-24 14:50Z a un tercio: 5 s de 1.270 ejecuciones por segundo y su cola, por una linea de 60 KB/s. La bolsa corta
    con 1006 a quien deja 500 KB sin leer. Antes, @trade y el libro juntos pesaban 215 KB/s: un corte, y lo que quedaba dentro, perdido."""
    ops = cb.cinta(3, [(0, 2, (8, 4, 1)), (2, 7, (233, 113, 20)), (7, 10, (60, 30, 5))])
    c = await corre(monkeypatch, ops, 10, bytes_s=60_000, retraso=.09, tope=500_000, fotos_s=3, cola=4)
    assert [x for x in c.bolsa.dicho if x[2].startswith("corta")] == [] and len(c.abre("aggTrade")) == len(c.abre("depth10")) == 1
    for par in cb.PARES:
        assert usd_oido(par) == pytest.approx(sum(j.usd for j in ops if j.par == par), rel=1e-9)
    assert not sin_declarar(c)


@pytest.mark.parametrize("corta", [("aggTrade",), ("depth10@100ms",), ("aggTrade", "depth10@100ms")])
async def test_el_corte_de_una_no_toca_a_la_otra_y_se_vuelve_en_medio_segundo(corta, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="app.scalp_collector")
    ops = cb.cinta(4, [(0, 5, (40, 40, 40))])
    c = await corre(monkeypatch, ops, 5, corta=[(2.0, x) for x in corta], retraso=.02)
    cae = {"operaciones": "aggTrade" in corta, "libro": "depth10@100ms" in corta}
    for canal, quien, i in (("aggTrade", "operaciones", 1), ("depth10", "libro", 2)):
        abre = c.abre(canal)
        assert len(abre) == 1 + cae[quien]
        vivas = [m[i] for m in c.miradas if .5 < m[0] < 4.8]
        assert all(len(v) == 3 for v in vivas) != cae[quien]  # la que no se corta no parpadea
        if cae[quien]:
            assert .5 <= abre[1] - 2.0 < 1.2 and len(vivas[-1]) == 3
        lineas = [r.getMessage() for r in caplog.records if r.getMessage().startswith("binance_futures_disconnected") and r.getMessage().endswith(f"conexion={quien}")]
        assert len(lineas) == cae[quien] and all("code=1006 cerro=red" in x and "retry=0.5s" in x for x in lineas)
    faltan = [j for j in ops if (j.par, j.f) not in c.oidas]
    assert bool(faltan) == cae["operaciones"] and all(1.8 <= j.t <= 3.2 for j in faltan) and not sin_declarar(c)
    # en lo oido hay un corte de en medio si se corto la de las operaciones, y ninguno -ni de una centesima- si fue el libro
    assert len([x for x in sc.ESCUCHA["binance"].cortes() if x[0] > 0 and x[1] is not None]) == cae["operaciones"]
    m = int(c.bolsa.t0 + 2) // 60 * 60  # el minuto del corte no dice 60
    if cae["operaciones"]:
        assert all(oido.segundos_cubiertos(m, 0, cortes=sc.ESCUCHA["binance"].cortes(s)) < 60 for s in (BTC, ETH, SOL))


async def test_una_moneda_que_no_opera_no_corta_ni_ensucia_a_las_otras(monkeypatch):
    ops = cb.cinta(5, [(0, 3, (40, 40, 0))])
    c = await corre(monkeypatch, ops, 3)
    assert len(c.abre("aggTrade")) == 1 and not sin_declarar(c) and len(c.oidas) == sum(len(j.partes) for j in ops)
    assert (SOL, "binance") not in {(s, v) for s, v, _ in sc.TRADE_STORE.minute} and sc.LAST_TRADE_EVENT[SOL, "binance"] == 0
    assert not await sc.corta_binance_mudo()  # hasta BINANCE_MUDO_S no se da por mudo (test_lr10s_vivo)


async def test_la_que_conecta_y_no_entrega_nada_se_ve_antes_de_un_minuto(monkeypatch, caplog):
    """La trampa del 10-17: aggTrade por donde no toca conecta y calla. No es silencio del mercado: se corta, se dice y ningun total la cuenta como
    cero. Los plazos, entre 100."""
    callada = getattr(sc, "BINANCE_CALLADA_S", float("inf"))  # en la base no hay plazo
    assert callada < 60 and callada % oido.PLAZO_S == 0
    monkeypatch.setattr(oido, "PLAZO_S", oido.PLAZO_S / 100)
    monkeypatch.setattr(sc, "BINANCE_CALLADA_S", callada / 100)
    monkeypatch.setattr(sc, "WS_RECONNECT_INITIAL_SECONDS", 0.05)
    c = await corre(monkeypatch, cb.cinta(6, [(0, 2, (20, 20, 20))]), 2, muda=("aggTrade",))
    abre = c.abre("aggTrade")
    # la primera se abre antes de que la bolsa empiece a mandar nada, y hasta entonces callan las dos: el plazo se mira en la segunda
    assert len(abre) > 2 and abre[2] - abre[1] < 0.6 and len(c.abre("depth10")) == 1
    linea = next(r.getMessage() for r in caplog.records if "binance_futures_disconnected" in r.getMessage())
    assert "error=TimeoutError" in linea and "sin_mensajes=nunca" in linea and linea.endswith("conexion=operaciones")
    assert not any(m[1] for m in c.miradas)  # el latido dice trade_binance_*:-1s: degraded
    ahora = time.time()
    assert not oido.se_oyo_entero(ahora - 5, ahora, sc.ESCUCHA["binance"].dudas(BTC))
    assert oido.segundos_cubiertos(int(ahora) // 60 * 60, 0, cortes=sc.ESCUCHA["binance"].cortes(BTC)) == 0


def _plazos_entre_100(monkeypatch) -> None:
    monkeypatch.setattr(oido, "PLAZO_S", oido.PLAZO_S / 100)
    monkeypatch.setattr(sc, "BINANCE_CALLADA_S", sc.BINANCE_CALLADA_S / 100)


async def test_la_bolsa_entera_parada_no_es_un_canal_mudo(monkeypatch):
    """Un paron de la bolsa: ni operaciones ni libro durante cinco veces el plazo. No se corta, sus segundos se oyeron, y al volver no falta ni
    la primera. Los plazos, entre 100."""
    _plazos_entre_100(monkeypatch)
    ops = cb.cinta(9, [(0, 1, (40, 40, 40)), (2.5, 3.5, (40, 40, 40))])
    c = await corre(monkeypatch, ops, 3.5, calla=(1.2, 2.5))
    assert len(c.abre("aggTrade")) == len(c.abre("depth10")) == 1 and len(c.oidas) == sum(len(j.partes) for j in ops)
    assert [x for x in sc.ESCUCHA["binance"].cortes() if x[0] > 0 and x[1] is not None] == []


async def test_con_el_libro_vivo_y_sin_operaciones_se_corta_y_se_vuelve_en_medio_segundo(monkeypatch):
    """El canal que se calla a media conexion, con la bolsa moviendo el libro. Cada vuelta, tambien la que no trae nada, es a los 0,5 s: doblando
    la espera, lo primero que se opera pillaba sin conexion."""
    _plazos_entre_100(monkeypatch)
    monkeypatch.setattr(oido, "ESTABLE_S", oido.ESTABLE_S / 100)
    ops = cb.cinta(10, [(0, 1, (40, 40, 40)), (5, 6, (40, 40, 40))])
    c = await corre(monkeypatch, ops, 6)
    abre = c.abre("aggTrade")
    assert len(abre) >= 5 and len(c.abre("depth10")) == 1
    assert all(.7 <= b - a < 1.6 for a, b in zip(abre[1:], abre[2:], strict=False)) and not sin_declarar(c)


@pytest.mark.parametrize(("foto_hace", "quieto"), [(14.9, False), (15.1, True), (None, True)])
def test_que_es_un_libro_quieto(foto_hace, quieto, monkeypatch):
    monkeypatch.setattr(sc, "time", SimpleNamespace(monotonic=lambda: 1_000.0))
    sc.BINANCE_OIDO[(BTC, "operaciones")] = 1_000.0  # las operaciones no dicen nada del libro
    if foto_hace is not None:
        sc.BINANCE_OIDO.update({(BTC, "libro"): 0.0, (ETH, "libro"): 1_000.0 - foto_hace})
    assert sc._libro_quieto() is quieto


async def test_parar_y_arrancar(monkeypatch):
    """Al parar lo oido acaba en la ultima operacion; el proceso siguiente no cuenta nada hasta la primera suya."""
    ops = cb.cinta(7, [(0, 2, (40, 40, 40))])
    c = await corre(monkeypatch, ops, 2)
    tramos = sc.ESCUCHA["binance"].cortes(BTC)
    ultimo = max(int((c.bolsa.t0 + j.t) * 1000) for j in ops) / 1000
    assert (ultimo, None) in tramos and not sc.BINANCE_WS.get("nadie")
    monkeypatch.setattr(sc, "ESCUCHA", {"binance": oido.Escucha("binance")})
    c = await corre(monkeypatch, ops, 2)
    primera = min(int((c.bolsa.t0 + j.t) * 1000) for j in ops) / 1000
    assert (-math.inf, primera) in sc.ESCUCHA["binance"].cortes(BTC) and not sin_declarar(c)


# ------------------------------------------------------------------------------------------- la misma definicion en las dos capturas
def _grabados() -> list[dict]:
    return [d for r in cb.reales().values() for d in r]


async def test_la_cuenta_las_grandes_y_el_volumen_son_los_de_orderflow(monkeypatch):
    """Los 15.822 aggTrade reales por los dos lectores: por minuto y moneda, la misma cuenta, el mismo volumen y las mismas grandes, tambien la
    que cae justo en el umbral."""
    reloj = [0]
    monkeypatch.setattr(sc, "now_ms", lambda: reloj[0])
    monkeypatch.setattr(sc.SETTINGS, "TRADESTORE_MAX_BUCKET_MINUTES", 10 ** 8)
    monkeypatch.setattr(sc.SETTINGS, "TRADESTORE_MAX_BUCKETS_PER_KEY", 10 ** 8)
    umbral = {}
    for par, ds in cb.reales().items():
        usd = sorted((float(d["p"]) * float(d["q"]) for d in ds), reverse=True)
        umbral[f"{par}_PERP.A"] = usd[40]  # justo el de una de ellas
    monkeypatch.setattr(sc, "LARGE_TRADE_THRESHOLD", umbral)
    suyo: dict = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0, 0.0])
    for d in sorted(_grabados(), key=lambda d: d["E"]):
        reloj[0] = d["E"] + 50
        m = {"stream": f"{d['s'].lower()}@aggTrade", "data": d}
        await sc.handle_binance(m)
        # la misma operacion como ejecucion suelta, si un dia llegara tambien: no se suma dos veces
        await sc.handle_binance({"stream": f"{d['s'].lower()}@trade", "data": {**d, "e": "trade", "t": d["a"]}})
        (op,) = of.interpreta("binance_usdm", json.dumps(m))
        f, usd = suyo[f"{op.activo}USDT_PERP.A", op.ts_ms // 60_000 * 60], float(op.usd)
        f[0] += 1
        f[1 if op.compra else 2] += usd
        if usd >= umbral[f"{op.activo}USDT_PERP.A"]:
            f[3 if op.compra else 4] += usd
    nuestro = {(s, t): b for (s, _, t), b in sc.TRADE_STORE.minute.items()}
    assert set(nuestro) == set(suyo) and len(suyo) >= 45
    for k, (n, *usd) in suyo.items():
        b = nuestro[k]
        assert b.trade_count == n
        assert (b.buy_vol_usd, b.sell_vol_usd, b.large_buy_usd, b.large_sell_usd) == pytest.approx(usd, rel=1e-12)
    assert sum(b.large_buy_usd > 0 or b.large_sell_usd > 0 for b in nuestro.values()) > 20


async def test_juntas_o_sueltas_el_volumen_es_el_mismo(monkeypatch):
    """Las ejecuciones de cada junta, una a una, dan las mismas filas de 5 s y de 1 min al centavo; cambian la cuenta y las grandes."""
    ops, juntas, sueltas = cb.cinta(8, [(0, 60, (60, 60, 20))]), sc.TradeStore(), sc.TradeStore()
    monkeypatch.setattr(sc, "LARGE_TRADE_THRESHOLD", dict.fromkeys((BTC, ETH, SOL), 5_000.0))
    t0 = time.time() - 70
    for j in ops:
        ms = int((t0 + j.t) * 1000)
        await juntas.add(f"{j.par}_PERP.A", "binance", ms, float(j.p), float(j.q), not j.vende)
        for q in j.partes:
            await sueltas.add(f"{j.par}_PERP.A", "binance", ms, float(j.p), float(q), not j.vende)
    for tabla in ("minute", "realtime", "_aparte"):
        a, b = getattr(juntas, tabla), getattr(sueltas, tabla)
        assert set(a) == set(b) and (a or tabla != "minute")
        for k in a:
            assert (round(a[k].buy_vol_usd, 2), round(a[k].sell_vol_usd, 2), a[k].last_px, a[k].last_event_ms) == (
                pytest.approx(round(b[k].buy_vol_usd, 2), abs=.011), pytest.approx(round(b[k].sell_vol_usd, 2), abs=.011), b[k].last_px, b[k].last_event_ms)
            assert a[k].trade_count <= b[k].trade_count and a[k].large_buy_usd >= b[k].large_buy_usd - .01
    assert sum(b.trade_count for b in sueltas.minute.values()) == sum(len(j.partes) for j in ops) > 2 * len(ops)


async def test_el_numero_es_el_de_la_junta(monkeypatch):
    """Quitada una de las grabadas, faltan justo ella y su segundo; `f` y `l`, que saltan de cuatro en cuatro, no dicen nada."""
    reloj = [0.0]
    falso = SimpleNamespace(time=lambda: reloj[0], monotonic=lambda: reloj[0])
    monkeypatch.setattr(sc, "now_ms", lambda: int(reloj[0] * 1000))
    monkeypatch.setattr(oido, "time", falso)
    monkeypatch.setattr(sc, "time", falso)
    sc.ESCUCHA["binance"].corte()
    ds = cb.reales()["BTCUSDT"][:2000]
    quitada = ds[1500]
    for d in ds:
        reloj[0] = d["E"] / 1000 + .05
        if d is not quitada:
            await sc.handle_binance({"stream": "btcusdt@aggTrade", "data": d})
    tramos = sc.ESCUCHA["binance"]._numeros[BTC].tramos()
    assert [(round(a * 1000), round((b - oido.MS) * 1000)) for a, b in tramos] == [(ds[1499]["T"], ds[1501]["T"])]


# ------------------------------------------------------------------------------------------- la vuelta y su freno
@pytest.fixture
def reloj(monkeypatch):
    t = [1_000.0]
    monkeypatch.setattr(oido, "time", SimpleNamespace(monotonic=lambda: t[0], time=lambda: t[0] + 1.7e9))
    return t


def _vuelta(r, t, vive: float | None) -> float:
    """Una conexion que sirve `vive` segundos (None: ni abre) y se corta. Lo que se espera despues, ya esperado."""
    r.abre()
    if vive is not None:
        r.llega()
        t[0] += vive
        r.llega()
    e = r.espera()
    assert r.espera() == e  # uno lo dice y otro lo duerme
    t[0] += e
    return e


def test_la_primera_en_medio_segundo_y_luego_se_dobla(reloj):
    r = oido.Reintento(5.0, 60.0)
    assert [_vuelta(r, reloj, v) for v in (3600, None, None, None, None, None, None, None, None)] == [.5, 1, 2, 4, 8, 16, 32, 60, 60]
    assert _vuelta(r, reloj, 10) == .5  # volvio a servir


def test_la_que_nunca_sirvio_como_siempre(reloj):
    r = oido.Reintento(5.0, 60.0)
    assert [_vuelta(r, reloj, None) for _ in range(6)] == [5, 10, 20, 40, 60, 60]
    assert _vuelta(r, reloj, .01) == .5


@pytest.mark.parametrize(("vive", "esperas"), [(9.999, [.5, 1, 2, 4, 5, 5]), (10.0, [.5] * 6)])
def test_la_que_se_corta_enseguida_no_gana_la_rapida_cada_vez(vive, esperas, reloj):
    """Pero nunca espera mas que antes, que eran 5 s siempre que hubiera servido algo."""
    r = oido.Reintento(5.0, 60.0)
    assert [_vuelta(r, reloj, vive) for _ in range(6)] == esperas


@pytest.mark.parametrize(("calla", "esperas"), [(9.999, [5, 10, 20, 40]), (10.0, [.5] * 4), (30.0, [.5] * 4)])
def test_la_que_abre_y_calla_vuelve_enseguida_y_no_gasta_el_freno(calla, esperas, reloj):
    r, salen, abre = oido.Reintento(5.0, 60.0), [], []
    for _ in esperas:
        r.abre()
        r.conecta()
        reloj[0] += calla
        salen.append(r.espera())
        reloj[0] += salen[-1]
    assert salen == esperas
    r = oido.Reintento(5.0, 60.0)
    for _ in range(60):  # media hora del plazo de verdad
        abre.append(reloj[0])
        r.abre()
        r.conecta()
        reloj[0] += sc.BINANCE_CALLADA_S
        assert r.espera() == .5
        reloj[0] += .5
    r.abre()  # y si despues ni abre, se dobla desde ahi
    assert (r.espera(), max(sum(a <= x < a + 300 for x in abre) for a in abre)) == (1, 10)


def test_cortada_cada_13_s_las_operaciones_no_esperan_al_freno(reloj):
    """Con 20 aperturas para ellas, una racha asi las dejaba mas de un minuto seguido sin abrir."""
    r = oido.Reintento(5.0, 60.0, oido.APERTURAS_OPERACIONES)
    assert {_vuelta(r, reloj, 12.5) for _ in range(280)} == {.5}
    assert oido.APERTURAS_OPERACIONES + 2 * oido.APERTURAS_OTRAS == 60


@pytest.mark.parametrize(("quien", "tope"), [("binance_loop", 30), ("binance_libro_loop", 15), ("binance_market_loop", 15), ("bybit_loop", 20)])
async def test_las_aperturas_de_cada_una(quien, tope, monkeypatch):
    topes = []

    class Mide(oido.Reintento):
        def __init__(self, *a):
            super().__init__(*a)
            topes.append(self._abiertas.maxlen)
            raise asyncio.CancelledError
    monkeypatch.setattr(sc, "Reintento", Mide)
    with pytest.raises(asyncio.CancelledError):
        await getattr(sc, quien)()
    assert topes == [tope]


def test_el_freno_justo_en_su_borde(reloj):
    r, abre = oido.Reintento(0.0, 0.0), []
    for _ in range(45):
        abre.append(reloj[0])
        _vuelta(r, reloj, 1.0)
    assert abre[19] - abre[0] == 19 and abre[20] - abre[0] == oido.APERTURAS_S and abre[21] - abre[1] == oido.APERTURAS_S


@pytest.mark.parametrize("semilla", range(20))
def test_nunca_mas_de_veinte_en_cinco_minutos(semilla, reloj):
    azar, r, abre = random.Random(semilla), oido.Reintento(5.0, 60.0), []
    for _ in range(400):
        abre.append(reloj[0])
        _vuelta(r, reloj, azar.choice((None, 0.0, 0.3, 9.99, 10.0, 10.5, azar.uniform(0, 40))))
    assert max(sum(a <= x < a + oido.APERTURAS_S for x in abre) for a in abre) <= oido.APERTURAS_TOPE


@pytest.mark.parametrize("como", ["un mensaje y corte", "no abre", "sirve 11 s"])
async def test_una_bolsa_que_corta_a_todas_no_recibe_mas_de_sesenta_en_cinco_minutos(como, reloj, monkeypatch):
    """Las tres conexiones de este proceso a Binance, por sus bucles de verdad, una hora de reloj cada una."""
    abre: list[float] = []
    op = json.dumps({"stream": "btcusdt@aggTrade", "data": {"e": "otra", "s": "BTCUSDT"}})

    class Ws:
        async def __aenter__(self):
            if como == "no abre":
                raise OSError("rechazada")
            self.n = 0
            return self

        async def __aexit__(self, *_a):
            return False

        async def recv(self):
            self.n += 1
            if self.n == 1:
                return op
            if como == "sirve 11 s" and self.n == 2:
                reloj[0] += 11
                return op
            raise ConnectionClosedError(None, None)

    def connect(*_a, **_k):
        if reloj[0] > 4_600:
            raise asyncio.CancelledError
        abre.append(reloj[0])
        return Ws()

    async def sleep(s, *_a):
        reloj[0] += s

    async def nada(*_a, **_k):
        return None
    monkeypatch.setattr(sc.websockets, "connect", connect)
    monkeypatch.setattr(sc.asyncio, "sleep", sleep)
    monkeypatch.setattr(sc, "persist_liquidation_feed_state", nada)
    monkeypatch.setattr(sc, "time", oido.time)
    for bucle in (*bucles(), sc.binance_market_loop):
        reloj[0] = 1_000.0
        with pytest.raises(asyncio.CancelledError):
            await bucle()
    peor = max(sum(a <= x < a + 300 for x in abre) for a in abre)
    assert (20 if como == "no abre" else 25) <= peor <= 60


@pytest.mark.parametrize("quien", ["binance_loop", "binance_libro_loop", "binance_market_loop", "bybit_loop"])
@pytest.mark.parametrize(("sirvio", "primera"), [(True, .5), (False, 5.0)])
async def test_los_cuatro_bucles_vuelven_igual(quien, sirvio, primera, monkeypatch):
    if not hasattr(sc, quien):
        pytest.fail("no esta")
    esperas = []

    class Ws:
        async def __aenter__(self):
            self.n = 0
            return self

        async def __aexit__(self, *_a):
            return False

        async def send(self, _m):
            return None

        async def recv(self):
            self.n += 1
            if sirvio and self.n == 1:
                return "{}"
            raise ConnectionClosedError(None, None)

    async def sleep(s, *_a):
        esperas.append(s)
        raise asyncio.CancelledError

    async def nada(*_a, **_k):
        return None
    monkeypatch.setattr(sc.websockets, "connect", lambda *_a, **_k: Ws())
    monkeypatch.setattr(sc.asyncio, "sleep", sleep)
    monkeypatch.setattr(sc, "persist_liquidation_feed_state", nada)
    with pytest.raises(asyncio.CancelledError):
        await getattr(sc, quien)()
    assert esperas == [primera]

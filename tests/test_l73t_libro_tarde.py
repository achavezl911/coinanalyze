"""L73-T (L73S-N4) · Una foto tardia del libro de Binance tira el libro de su moneda y no la conexion: las operaciones que venian por ella
llegan a su minuto, una vez y sin que un minuto corto diga que esta entero.

binance_loop de verdad contra una bolsa falsa (l73t_bolsa) que entrega tarde y se pone al dia."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
from collections import Counter
from types import SimpleNamespace

import pytest
from l73t_bolsa import MONEDAS, Bolsa, M, escalon, foto, mercado, operacion, simbolo

from app import libro_local
from app import scalp_collector as sc

BTC, ETH, SOL = (simbolo(m) for m in MONEDAS)


def _lineas(caplog, que: str = "binance_orderbook_tarde") -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(que)]


def _campos(linea: str) -> dict[str, str]:
    return dict(x.split("=", 1) for x in linea.split()[1:])


async def _corre(monkeypatch, caplog, eventos, retraso) -> Bolsa:
    caplog.set_level(logging.WARNING)
    return await Bolsa(monkeypatch, eventos, retraso).corre()


# ------------------------------------------------------------------------------------------- la bolsa que entrega tarde
@pytest.mark.parametrize("tarda", [5, 9.9, 10.1, 25, 90])
async def test_la_bolsa_que_se_retrasa_y_se_pone_al_dia_no_pierde_nada(tarda, monkeypatch, caplog):
    """Cien segundos llegando `tarda` segundos tarde. Ni una reconexion, ni una operacion de menos, y sus minutos enteros."""
    b = await _corre(monkeypatch, caplog, mercado(M - 60, 540), escalon(M + 100, M + 200, tarda))
    assert (len(b.abiertas), b.perdidas(), b.cierres_por_mudo) == (1, 0, 0)
    assert {k: n for k, (n, _) in b.minutos.items()} == dict(b.mandadas())
    assert not b.mienten() and all(b.minutos[m, M + 60 * k][1] == 60 for m in MONEDAS for k in range(6))
    for clave, n in b.ventanas.items():  # el tiempo real no admite lo de hace mas de 15 s, y nada se cuenta dos veces
        assert n <= sum(e[2] == "operacion" and e[1] == clave[0] and clave[1] * 1000 <= e[0] < clave[1] * 1000 + 5000 for e in b.eventos)
    for m in MONEDAS:
        falta = b.sin_libro(m)
        if tarda <= 10:
            assert falta is None
        else:  # de la primera foto que llega tarde a la primera que vuelve a tiempo
            assert falta is not None and M + 100 + tarda <= falta[0] <= M + 104 + tarda and falta[1] <= M + 201 + tarda
            assert b.con_libro[m][-140][1]
    dichas = [_campos(x) for x in _lineas(caplog)]
    assert sorted(x["symbol"] for x in dichas) == ([] if tarda <= 10 else sorted((BTC, ETH, SOL)))
    for x in dichas:
        assert x["ratos"] == "1" and float(x["peor_retraso"][:-1]) == pytest.approx(tarda, abs=0.02)
        assert 98 <= float(x["segundos"]) <= 101


async def test_el_libro_de_una_moneda_tarde_no_toca_los_de_las_otras(monkeypatch, caplog):
    b = await _corre(monkeypatch, caplog, mercado(M - 60, 420), escalon(M + 60, M + 120, 25, solo=("BTC",)))
    assert (len(b.abiertas), b.perdidas()) == (1, 0) and not b.mienten()
    assert b.sin_libro("BTC") is not None and b.sin_libro("ETH") is None and b.sin_libro("SOL") is None
    assert [_campos(x)["symbol"] for x in _lineas(caplog)] == [BTC]


@pytest.mark.parametrize("tarda", [119.8, 125, 200])
async def test_mas_tarde_que_el_plazo_de_las_operaciones_el_minuto_no_dice_60(tarda, monkeypatch, caplog):
    """Las operaciones se admiten hasta 120 s tarde (escucha.ATRASO_MAX_MS): las de despues no estan, y su minuto lo dice. A los 10 s de no
    traer mas que esas la conexion se corta, una vez (L73T-N2, test_l73t_corte_tarde.py)."""
    b = await _corre(monkeypatch, caplog, mercado(M - 60, 720), escalon(M + 90, M + 210, tarda))
    assert len(b.abiertas) == (1 if tarda < 120 else 2) and not b.mienten()
    assert (b.perdidas() == 0) == (tarda < 120)
    cortos = {k[1] for k, (_, s) in b.minutos.items() if s < 60 and M <= k[1] < M + 540}
    assert bool(cortos) == (tarda > 120)


async def test_tres_horas_de_rafagas(monkeypatch, caplog):
    """Un rato tarde cada pocos minutos, de 2 a 78 s: lo que mide la auditoria de L73 entre una maquina libre y una al 50 %."""
    azar, tramos, t = random.Random(73), [], M + 60.0
    while t < M + 10_500:
        dura, tarda = azar.uniform(5, 90), azar.choice((2, 6, 9.9, 10.1, 14, 23, 32, 78))
        tramos.append((t, t + dura, tarda))
        t += dura + azar.uniform(60, 400)
    b = await _corre(monkeypatch, caplog, mercado(M - 60, 10_800, semilla=9, por_segundo=2.0, cada_foto=1.0),
                     lambda s, _m: next((r for a, z, r in tramos if a <= s < z), 0.05))
    malos = [x for x in tramos if x[2] > 10]
    assert len(malos) > 10 and (len(b.abiertas), b.perdidas(), b.cierres_por_mudo) == (1, 0, 0) and not b.mienten()
    dichas = [_campos(x) for x in _lineas(caplog)]
    assert sum(int(x["ratos"]) for x in dichas if x["symbol"] == BTC) == len(malos)
    assert len(dichas) <= 3 * len(malos)


async def test_un_corte_de_la_bolsa_sigue_costando_lo_suyo(monkeypatch, caplog):
    """El control: si quien corta es la bolsa, se vuelve a conectar, el minuto dice lo que falta, y el rato abierto se dice."""
    b = Bolsa(monkeypatch, mercado(M - 60, 420), escalon(M + 60, M + 400, 25))
    caplog.set_level(logging.WARNING)
    abre = b.connect

    def connect(*a, **k):
        ws, lee = abre(*a, **k), None
        lee = ws.recv

        async def recv():
            if len(b.abiertas) == 1 and b.reloj > M + 100:
                raise OSError("caida")
            return await lee()
        ws.recv = recv
        return ws
    b.connect = connect
    await b.corre()
    assert len(b.abiertas) == 2 and b.perdidas() > 0 and not b.mienten()
    linea = _lineas(caplog)[0]
    assert float(_campos(linea)["segundos"]) == pytest.approx(15, abs=3)  # de M+85 a su ultima foto antes de la caida


# ------------------------------------------------------------------------------------------- foto a foto
AHORA = 1_800_000_000_000


@pytest.fixture
async def libros(monkeypatch):
    """Los tres libros puestos, con el reloj del colector en AHORA."""
    monkeypatch.setattr(sc, "BOOK_STORE", sc.BookStore())
    monkeypatch.setattr(sc, "BINANCE_BOOK_STALE_TOTAL", 0)
    monkeypatch.setattr(sc, "now_ms", lambda: AHORA)
    for m in MONEDAS:
        await sc.handle_binance(json.loads(foto(AHORA / 1000 - 1, m)[3]))
    assert len(sc.BOOK_STORE.books) == 3
    return sc.BOOK_STORE.books


def _mensaje(edad_ms: int, moneda: str = "BTC", compra: float = 98.0) -> dict:
    x = json.loads(foto(0, moneda, compra)[3])
    x["data"]["E"] = AHORA - edad_ms
    return x


@pytest.mark.parametrize(("edad_ms", "queda"), [(0, True), (9_999, True), (10_000, True), (10_001, False), (10_100, False), (90_000, False)])
async def test_el_borde_de_los_diez_segundos(edad_ms, queda, libros):
    await sc.handle_binance(_mensaje(edad_ms))
    assert set(libros) == {(BTC, "binance"), (ETH, "binance"), (SOL, "binance")} - (set() if queda else {(BTC, "binance")})
    assert (0 if queda else 1) == sc.BINANCE_BOOK_STALE_TOTAL
    if not queda:  # la primera dentro del plazo lo repone
        await sc.handle_binance(_mensaje(10_000, compra=97.0))
        assert libros[BTC, "binance"].bids == {97.0: 1.0}


async def test_repetidas_y_desordenadas(libros):
    """La misma foto tarde diez veces es un solo rato; una de antes que llega despues tira el libro hasta la siguiente buena."""
    for _ in range(10):
        await sc.handle_binance(_mensaje(25_000))
    assert sc.BINANCE_BOOK_STALE_TOTAL == 1 and (BTC, "binance") not in libros
    await sc.handle_binance(_mensaje(50))
    await sc.handle_binance(_mensaje(20_000))
    assert sc.BINANCE_BOOK_STALE_TOTAL == 2 and (BTC, "binance") not in libros
    await sc.handle_binance(_mensaje(40))
    assert libros[BTC, "binance"].ts_ms == AHORA - 40


@pytest.mark.parametrize("hora", ["falta", None, "x", 0, -5, AHORA + 2_001, AHORA + 60_000])
async def test_sin_hora_o_del_futuro_sigue_como_estaba(hora, libros):
    x = _mensaje(0)
    x["data"]["E"] = hora
    if hora == "falta":
        del x["data"]["E"]
    with pytest.raises(sc.BookResyncRequired):
        await sc.handle_binance(x)
    assert not libros


# ------------------------------------------------------------------------------------------- lo que dependia del corte
async def test_una_foto_tarde_sigue_siendo_oir_el_canal(monkeypatch, caplog):
    """Diez minutos de fotos 25 s tarde: el canal del libro no esta mudo, y nadie corta. Si callan de verdad, a los 300 s si."""
    b = await _corre(monkeypatch, caplog, mercado(M - 60, 780), escalon(M, M + 600, 25))
    assert (len(b.abiertas), b.cierres_por_mudo) == (1, 0)
    caplog.clear()
    calla = [e for e in mercado(M - 60, 780) if e[2] == "operacion" or e[1] != "BTC" or e[0] < M * 1000]
    b = await _corre(monkeypatch, caplog, calla, lambda *_a: 0.05)
    assert b.cierres_por_mudo and f"{BTC}:libro" in _lineas(caplog, "binance_futures_canal_mudo")[0]


async def _latido(monkeypatch, reloj: float, atras: float) -> tuple[str, str]:
    """Una vuelta de monitor() con las operaciones y los volcados al dia y los libros de Bybit frescos."""
    dicho = []

    class Nada:
        def acquire(self):
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

    async def heartbeat(_conn, *_a, status, detail, **_k):
        dicho.append((status, detail))

    async def nada(*_a, **_k):
        return None

    async def sleep(_s):
        if dicho:
            raise asyncio.CancelledError

    monkeypatch.setattr(sc, "heartbeat_shard", heartbeat)
    monkeypatch.setattr(sc, "persist_liquidation_health_snapshot", nada)
    monkeypatch.setattr(sc, "vigila_canal_mudo", nada)
    monkeypatch.setattr(sc, "aviso_certificacion", lambda _t: None)
    monkeypatch.setattr(sc.asyncio, "sleep", sleep)
    monkeypatch.setattr(sc, "LAST_TRADE_EVENT", dict.fromkeys(sc.LAST_TRADE_EVENT, reloj - atras))
    monkeypatch.setattr(sc, "LAST_FLUSH", dict.fromkeys(sc.LAST_FLUSH, reloj))
    with contextlib.suppress(asyncio.CancelledError):
        await sc.monitor(Nada())
    return dicho[0]


async def test_un_libro_que_sigue_fuera_se_ve_en_el_latido(monkeypatch):
    """El sitio donde se ve hoy un libro perdido: «degraded», con las operaciones llegando. Y al volver, «ok»."""
    reloj = [AHORA / 1000]
    hora = SimpleNamespace(time=lambda: reloj[0], monotonic=lambda: reloj[0])
    monkeypatch.setattr(sc, "time", hora)
    monkeypatch.setattr(libro_local, "time", hora)
    monkeypatch.setattr(sc, "BOOK_STORE", sc.BookStore())

    async def fotos(edad: dict[str, float]) -> None:
        for m in MONEDAS:
            await sc.handle_binance(json.loads(foto(reloj[0] - edad.get(m, 0.1), m)[3]))
            await sc.BOOK_STORE.set_snapshot(simbolo(m), "bybit", [["1", "1"]], [["2", "1"]], int(reloj[0] * 1000))

    await fotos({})
    assert (await _latido(monkeypatch, reloj[0], 0.5))[0] == "ok"
    for _ in range(3):  # 0, 30 y 60 s: monitor() mira cada 30
        await fotos({"ETH": 12})
        estado, detalle = await _latido(monkeypatch, reloj[0], 0.5)
        assert estado == "degraded" and "book_binance_BTC:0s" in detalle and "book_binance_ETH" not in detalle
        reloj[0] += 30
    await fotos({})
    assert (await _latido(monkeypatch, reloj[0], 0.5))[0] == "ok"


@pytest.mark.parametrize(("cada", "lineas"), [(59.875, 1), (60.0, 2), (0.25, 5)])
async def test_una_linea_por_rato_y_no_por_foto(cada, lineas, monkeypatch, caplog):
    """Un retraso que va y viene por el borde: el primer rato se dice al acabar, y los que siguen, juntos, como mucho uno por minuto.
    Ninguno se pierde: lo que quede por decir sale al acabarse la conexion."""
    reloj, tarde = [1000.0], libro_local.LibrosTarde()
    monkeypatch.setattr(libro_local, "time", SimpleNamespace(monotonic=lambda: reloj[0], time=lambda: reloj[0]))
    caplog.set_level(logging.WARNING)
    veces = 2 if cada > 50 else 961  # cuatro minutos
    for i in range(veces):
        assert tarde.tarde(BTC, 10.5 + i % 7)
        assert not tarde.tarde(BTC, 10.2)
        reloj[0] = 1000.0 + i * cada + 0.125
        tarde.a_tiempo(BTC)
        tarde.a_tiempo(BTC)
        tarde.a_tiempo(ETH)  # nunca fue tarde: no dice nada
        reloj[0] = 1000.0 + (i + 1) * cada
    assert len(_lineas(caplog)) == lineas
    tarde.corte()
    tarde.corte()
    dichas = [_campos(x) for x in _lineas(caplog)]
    assert sum(int(x["ratos"]) for x in dichas) == veces and sum(int(x["fotos"]) for x in dichas) == 2 * veces
    assert max(float(x["peor_retraso"][:-1]) for x in dichas) == 10.5 + min(veces - 1, 6) and not tarde.ratos


async def test_en_hora_no_cambia_nada(monkeypatch, caplog):
    """Sin retraso, ni una linea ni una cuenta: los minutos de siempre."""
    monkeypatch.setattr(sc, "BINANCE_BOOK_STALE_TOTAL", 0)
    ops = [operacion(M - 60 + s / 2, m) for s in range(600) for m in MONEDAS]
    fotos = [foto(M - 60 + s / 2, m) for s in range(600) for m in MONEDAS]
    b = await _corre(monkeypatch, caplog, sorted(ops + fotos, key=lambda e: e[0]), lambda *_a: 0.05)
    assert Counter(b.minutos[m, M + 60 * k] for m in MONEDAS for k in range(3)) == {(120, 60): 9}
    assert sc.BINANCE_BOOK_STALE_TOTAL == 0 and not _lineas(caplog) and all(b.sin_libro(m) is None for m in MONEDAS)

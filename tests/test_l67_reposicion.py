"""L67 · la reposicion del libro por minuto (LadoContado y Reposicion en app/libro.py, app/libro_reposicion.py).

La cuenta se compara con otra hecha de otra manera: `Aforo` no lleva nada al paso, mira los dos libros enteros -el de antes
y el de despues de cada mensaje- y saca de ahi que nivel de la banda cambio, cual cruzo el borde y cual se fue por el fondo.
Lo comparado es exacto (Decimal), minuto a minuto, en los nueve venues y con los mensajes en el formato de cada uno.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import asyncpg
import pytest
from test_libro import _dsn, _Pool, conn  # noqa: F401
from test_libro import _instante_de_la_prueba as _reloj_de_test_libro  # noqa: F401

from app import libro as lb
from app import libro_reposicion as lr
from app.config import Settings

T = 1_792_000_020  # un minuto UTC en punto
CERO = D(0)
TICK = D("0.5")


# ------------------------------------------------------------------------------- un venue de juguete, en su formato
class Mercado:
    """Un libro entero en ticks alrededor de 10000 (10 pb son 20 ticks) y lo que el venue ensena de el."""

    def __init__(self, venue: str, r: random.Random) -> None:
        self.v, self.r = lb.VENUES[venue], r
        self.c = 20000  # las compras, por debajo de c; las ventas, de c en adelante
        self.b = {k: self._q() for k in range(self.c - 400, self.c) if r.random() < 0.8 or k == self.c - 1}
        self.a = {k: self._q() for k in range(self.c, self.c + 400) if r.random() < 0.8 or k == self.c}
        self.seq = 100
        self.visto = self.ve()

    def _q(self) -> int:
        return self.r.randint(1, 9999)

    def ve(self) -> tuple[dict[int, int], dict[int, int]]:
        if self.v.familia not in lb.VENTANA:
            return dict(self.b), dict(self.a)
        n = 18  # los N mejores: unas veces pasan de 20 ticks y otras no
        return {k: self.b[k] for k in sorted(self.b)[-n:]}, {k: self.a[k] for k in sorted(self.a)[:n]}

    def mueve(self, ticks: int) -> None:
        self.c += ticks
        for k in range(self.c - 420, self.c + 420):
            if k < self.c:
                self.a.pop(k, None)
                if k == self.c - 1 or (k not in self.b and self.r.random() < 0.02):
                    self.b.setdefault(k, self._q())
            else:
                self.b.pop(k, None)
                if k == self.c or (k not in self.a and self.r.random() < 0.02):
                    self.a.setdefault(k, self._q())

    def pasa(self) -> None:
        for _ in range(self.r.randint(0, 6)):
            lado = self.b if self.r.random() < 0.5 else self.a
            k = self.c + (-1 - self.r.randint(1, 45) if lado is self.b else self.r.randint(1, 45))
            if self.r.random() < 0.3:
                lado.pop(k, None)
            else:
                lado[k] = self._q()
        if self.r.random() < 0.2:
            self.mueve(self.r.choice((-3, -2, -1, 1, 2, 3)))

    def _texto(self, k: int, q: int) -> list[str]:
        return [str(k * TICK), str(D(q) / 1000)]

    def cambios(self) -> tuple[list[list[str]], list[list[str]]]:
        antes, ahora = self.visto, self.ve()
        self.visto = ahora
        sal = []
        for x, y in zip(antes, ahora, strict=True):
            ks = [k for k in x.keys() | y.keys() if x.get(k) != y.get(k)]
            self.r.shuffle(ks)
            sal.append([self._texto(k, y.get(k, 0)) for k in ks])
        return sal[0], sal[1]

    def foto(self) -> tuple[list[list[str]], list[list[str]]]:
        self.visto = self.ve()
        return [self._texto(k, q) for k, q in self.visto[0].items()], [self._texto(k, q) for k, q in self.visto[1].items()]

    def rest(self) -> dict:
        """La foto REST de Binance: +-150 ticks."""
        return {"lastUpdateId": self.seq, "bids": [self._texto(k, q) for k, q in self.b.items() if k >= self.c - 150],
                "asks": [self._texto(k, q) for k, q in self.a.items() if k < self.c + 150]}

    def mensaje(self, tipo: str, b, a, ms: int) -> str:
        """tipo: 'foto' o 'cambio'. La numeracion, la de cada venue."""
        v, ant = self.v, self.seq
        self.seq += 1
        inst, foto = v.instrumentos["BTC"], tipo == "foto"
        if v.familia == "binance":
            assert not foto
            return json.dumps({"stream": "x", "data": {"e": "depthUpdate", "E": ms, "s": inst, "U": self.seq, "u": self.seq,
                                                       "pu": ant, "b": b, "a": a}})
        if v.familia == "bybit":
            return json.dumps({"topic": f"orderbook.1000.{inst}", "type": "snapshot" if foto else "delta", "ts": ms,
                               "data": {"s": inst, "b": b, "a": a, "u": self.seq}})
        if v.familia in ("okx", "bitget"):
            seq, prev = ("seqId", "prevSeqId") if v.familia == "okx" else ("seq", "pseq")
            return json.dumps({"arg": {"channel": "books", "instId": inst}, "action": "snapshot" if foto else "update",
                               "data": [{"bids": [[*n, "0", "1"] for n in b], "asks": a, seq: self.seq, prev: ant, "ts": str(ms)}]})
        if v.familia == "deribit":
            def fila(n):  # numeros JSON; la cantidad, en USD
                q = float(n[1])
                return ["new" if foto else "delete" if not q else "change", float(n[0]), q * 10]
            return json.dumps({"method": "subscription", "params": {"data": {
                "instrument_name": inst, "type": "snapshot" if foto else "change", "timestamp": ms, "change_id": self.seq,
                "prev_change_id": ant, "bids": [fila(n) for n in b], "asks": [fila(n) for n in a]}}})
        hora = datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        return json.dumps({"channel": "l2_data", "timestamp": hora, "sequence_num": self.seq, "events": [{
            "type": "snapshot" if foto else "update", "product_id": inst,
            "updates": [{"side": s, "price_level": n[0], "new_quantity": n[1]} for s, ns in (("bid", b), ("offer", a)) for n in ns]}]})


# ---------------------------------------------------------------------------------------- la misma cuenta, a lo bruto
class Aforo:
    def __init__(self, ventana: bool) -> None:
        self.ventana, self.minutos, self.m = ventana, {}, None
        self.ant = None  # (compras, ventas) tras el ultimo mensaje valido; None sin libro seguido

    def _bordes(self, libro):
        b, a = libro
        m = (max(b) + min(a)) / 2
        bc, bv = m * D("0.999"), m * D("1.001")
        corto = self.ventana and (min(b) > bc or max(a) < bv)
        return (max(bc, min(b)), min(bv, max(a)), corto) if self.ventana else (bc, bv, False)

    def _hondo(self, libro):
        bc, bv, _ = self._bordes(libro)
        return sum((q for p, q in libro[0].items() if p >= bc), CERO), sum((q for p, q in libro[1].items() if p <= bv), CERO)

    def hora(self, t: float) -> None:
        """Antes de aplicar el mensaje de la hora t."""
        m = int(t) // 60 * 60
        if self.m is None:
            self.m = m
        while self.m < m:
            self.minutos.setdefault(self.m, self._nuevo())
            self.m += 60
            self.minutos[self.m] = self._nuevo()
            if self.ant is not None:
                self.minutos[self.m].update(ini=self._hondo(self.ant), fin=self._hondo(self.ant), corto=self._bordes(self.ant)[2])

    @staticmethod
    def _nuevo():
        return {"ini": None, "fin": None, "c": [[CERO, CERO, 0, CERO, CERO] for _ in "cv"], "corto": False, "roto": False}

    def mensaje(self, antes, despues, seguido: bool) -> None:
        """antes / despues: (compras, ventas) o None si no era / no quedo valido. `seguido`: no fue una relectura."""
        mi = self.minutos.setdefault(self.m, self._nuevo())
        if despues is None or not seguido:
            mi["roto"] |= self.ant is not None
            self.ant = None
        if despues is None:
            return
        hondo = self._hondo(despues)
        nc, nv, corto = self._bordes(despues)
        mi["corto"] |= corto
        if self.ant is None:  # otro tramo: lo que cambio entre medias, en neto
            if mi["ini"] is None:
                mi["ini"] = hondo
            else:
                for c, x, y in zip(mi["c"], hondo, mi["fin"], strict=True):
                    c[3 if x > y else 4] += abs(x - y)
        else:
            oc, ov, _ = self._bordes(antes)
            for c, x, y, dentro, dentro2, fuera in (
                    (mi["c"][0], antes[0], despues[0], lambda p: p >= oc, lambda p: p >= nc, lambda p: p < min(despues[0])),
                    (mi["c"][1], antes[1], despues[1], lambda p: p <= ov, lambda p: p <= nv, lambda p: p > max(despues[1]))):
                for p in x.keys() | y.keys():
                    q0, q1 = x.get(p, CERO), y.get(p, CERO)
                    if dentro(p) and q0 != q1:
                        if self.ventana and not q1 and fuera(p):
                            c[4] += q0
                            continue
                        c[0 if q1 > q0 else 1] += abs(q1 - q0)
                        c[2] += 1
                    if dentro2(p) != dentro(p) and q1:
                        c[3 if dentro2(p) else 4] += q1
        mi["fin"] = hondo
        self.ant = despues


def _copia(lib):
    return (dict(lib.compras.q), dict(lib.ventas.q)) if lib.valido else None


@pytest.mark.parametrize("venue", list(lb.VENUES))
def test_la_identidad_es_exacta_en_todos_los_minutos_y_la_cuenta_es_la_hecha_a_lo_bruto(venue):
    """10.000 mensajes por venue: el precio cruza la banda arriba y abajo, el libro se relee entero (igual y cambiado), se
    pierde un mensaje, y otro llega repetido. La fila de cada minuto es la del aforo."""
    r = random.Random(venue)
    mer, v = Mercado(venue, r), lb.VENUES[venue]
    libros, con, t = {a: lb.Libro(venue, a) for a in lb.ACTIVOS}, {"seq": None}, T + 1.0
    lib, tes, rest = libros["BTC"], Aforo(v.familia in lb.VENTANA), v.familia == "binance"

    def manda(texto: str, seguido: bool = True) -> None:
        antes = _copia(lib)
        tes.hora(t)
        try:
            lb.procesa(v, libros, texto, t, con)
        except lb.SaltoDeConexion:
            for x in libros.values():
                x.invalida(t, "salto", "sequence_discontinuity")
            con["seq"] = None
        tes.mensaje(antes, _copia(lib), seguido)

    def relee() -> None:
        if rest and lib.valido:
            lib.refresco = []
            manda(mer.mensaje("cambio", *mer.cambios(), int(t * 1000)))
            lib.foto_refresco = mer.rest()
            manda(mer.mensaje("cambio", *mer.cambios(), int(t * 1000)))  # la diferencia que casa la foto
            assert lib.refresco is None and lib.refrescado == t
            mi = tes.minutos[tes.m]  # la foto no trae nada que las diferencias no trajeran ya: solo corta el minuto
            mi["roto"] = True
        elif rest:
            manda(mer.mensaje("cambio", *mer.cambios(), int(t * 1000)))  # sin libro: a esperar a su foto
            lib.foto_rest = mer.rest()
            manda(mer.mensaje("cambio", *mer.cambios(), int(t * 1000)), False)
        else:
            manda(mer.mensaje("foto", *mer.foto(), int(t * 1000)), False)
        assert lib.valido

    relee()
    for i in range(10_000):
        t += r.choice((0.0, 0.01, 0.03, 0.08))
        if i % 2500 == 1200:
            t = int(t) // 60 * 60 + 60 - 0.001  # el ultimo ms del minuto
        if i % 2500 == 1201:
            t = float(int(t) // 60 * 60 + 60)  # y su borde
        mer.pasa()
        if i % 1500 in (400, 900):
            mer.mueve(35 if i % 1500 == 400 else -35)  # la banda entera (20 ticks) y mas
        if i in (3000, 3001) or (rest and i % 1000 == 0):
            relee()  # 3000: el libro cambio y el cambio no se vio; 3001: casi igual
            continue
        texto = mer.mensaje("cambio", *mer.cambios(), int(t * 1000))
        if i == 6000:
            continue  # se pierde: el siguiente salta
        manda(texto)
        if i == 7000:
            manda(texto)  # repetido: su numero ya no casa
        if not lib.valido and i % 10 == 0:
            relee()
    fin = int(t) // 60 * 60 + 60
    tes.hora(fin)
    lib.rep.rueda(lib, fin)
    assert lib.rep.fallos == 0
    assert set(lib.rep.cerrados) == {m for m, x in tes.minutos.items() if x["ini"] is not None and m < fin}
    assert len(lib.rep.cerrados) >= 5
    cortos, rotos, tocado = 0, 0, [False] * 5
    for m, f in lib.rep.cerrados.items():
        x = tes.minutos[m]
        assert (f.inicio, f.fin, [list(c) for c in f.cuentas], f.banda_entera, f.roto) == \
            (x["ini"], x["fin"], x["c"], not x["corto"], x["roto"]), m
        for i in (0, 1):
            mas, menos, _n, entra, sale = f.cuentas[i]
            assert f.fin[i] - f.inicio[i] == mas - menos + entra - sale and min(mas, menos, entra, sale, f.inicio[i], f.fin[i]) >= 0
            tocado = [x or bool(y) for x, y in zip(tocado, f.cuentas[i], strict=True)]
        cortos, rotos = cortos + (not f.banda_entera), rotos + f.roto
    assert all(tocado)  # el juego toca las cinco cosas
    assert rotos and bool(cortos) == (v.familia in lb.VENTANA)


# ------------------------------------------------------------------------------------------------- uno a uno, a mano
def _bybit(tipo: str, u: int, b=(), a=(), ms: int = T * 1000) -> str:
    return json.dumps({"topic": "orderbook.1000.BTCUSDT", "type": tipo, "ts": ms,
                       "data": {"s": "BTCUSDT", "b": list(b), "a": list(a), "u": u}})


def _okx(tipo: str, seq: int, prev: int, b=(), a=()) -> str:
    return json.dumps({"arg": {"channel": "books", "instId": "BTC-USDT"}, "action": tipo,
                       "data": [{"bids": list(b), "asks": list(a), "seqId": seq, "prevSeqId": prev, "ts": str(T * 1000)}]})


class _Uno:
    """Un libro de un venue: `manda` en una hora y `minuto` cierra."""

    def __init__(self, venue: str = "bybit_linear") -> None:
        self.v = lb.VENUES[venue]
        self.libros = {a: lb.Libro(venue, a) for a in lb.ACTIVOS}
        self.lib, self.con = self.libros["BTC"], {"seq": None}

    def manda(self, texto: str, t: float) -> None:
        texto = texto.replace(str(T * 1000), str(round(t * 1000)))  # leido a su hora: a mas de 10 s no cuenta (L73-T)
        lb.procesa(self.v, self.libros, texto, t, self.con)

    def minuto(self, m: int = T):
        self.lib.rep.rueda(self.lib, m + 60)
        return self.lib.rep.cerrados.get(m)


# m = 10000: la banda va de 9990 a 10010
LARGO_B = [["9999.5", "1"], ["9990", "2"], ["9989.9", "4"], ["9900", "8"]]
LARGO_A = [["10000.5", "1"], ["10010", "2"], ["10010.1", "4"], ["10100", "8"]]


def test_el_borde_de_la_banda_va_dentro_y_un_paso_mas_alla_no_cuenta():
    u = _Uno()
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 1.0)
    u.manda(_bybit("delta", 2, [["9990", "3"], ["9989.9", "5"]], [["10010", "1.5"], ["10010.1", "0"]]), T + 2.0)
    f = u.minuto()
    assert f.inicio == (D(3), D(3)) and f.fin == (D(4), D("2.5"))
    assert f.cuentas == ((D(1), CERO, 1, CERO, CERO), (CERO, D("0.5"), 1, CERO, CERO)) and f.banda_entera and not f.roto


def test_la_banda_de_un_mensaje_es_la_del_precio_de_antes_y_lo_que_cruza_el_borde_va_aparte():
    u = _Uno()
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 1.0)
    # el precio sube 10: la venta de 10000.5 se va (retirada) y entra compra nueva en 10009.5 (anadida): m = 10009.75, la
    # banda pasa a 9999.74025..10019.75975. Salen 9999.5 y 9990 de la compra; en la venta entra 10010.1
    u.manda(_bybit("delta", 2, [["10009.5", "7"]], [["10000.5", "0"]]), T + 2.0)
    f = u.minuto()
    assert f.cuentas == ((D(7), CERO, 1, CERO, D(3)), (CERO, D(1), 1, D(4), CERO))
    assert f.fin == (D(7), D(6))
    # y vuelve: lo que salio entra otra vez, con lo que tuviera entonces
    u.manda(_bybit("delta", 3, [["10009.5", "0"], ["9990", "5"]], [["10000.5", "1"]]), T + 61.0)
    f = u.minuto(T + 60)
    assert f.inicio == (D(7), D(6)) and f.fin == (D(6), D(3))
    assert f.cuentas == ((CERO, D(7), 1, D(6), CERO), (D(1), CERO, 1, CERO, D(4)))


def test_un_nivel_que_vuelve_igual_no_es_un_cambio():
    u = _Uno()
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 1.0)
    u.manda(_bybit("delta", 2, [["9990", "2.000"], ["9995", "0"]]), T + 2.0)
    f = u.minuto()
    assert f.cuentas == (lb.NADA, lb.NADA) and f.inicio == f.fin


def test_el_borde_del_minuto_al_ms():
    u = _Uno()
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 1.0)
    for i, t in enumerate((T + 59.999, T + 60.0, T + 60.001)):
        u.manda(_bybit("delta", 2 + i, [["9995", str(10 ** i)]]), t)
    assert u.minuto(T).cuentas[0] == (D(1), CERO, 1, CERO, CERO) and u.minuto(T).fin[0] == D(4)
    f = u.minuto(T + 60)
    assert f.inicio[0] == D(4) and f.cuentas[0] == (D(99), CERO, 2, CERO, CERO) and f.fin[0] == D(103)


def test_un_mensaje_tardio_se_cuenta_en_el_minuto_en_que_llega_y_no_toca_el_cerrado():
    u = _Uno()
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 1.0)
    antes = u.minuto(T)
    u.manda(_bybit("delta", 2, [["9995", "1"]], ms=T * 1000 + 30_000), T + 65.0)  # la hora del venue es del minuto anterior
    assert u.minuto(T) is antes and antes.cuentas == (lb.NADA, lb.NADA)
    assert u.minuto(T + 60).cuentas[0] == (D(1), CERO, 1, CERO, CERO)


def test_la_ventana_del_venue_que_corre_no_es_una_retirada_ni_un_alta():
    """OKX mantiene N niveles: aqui 3, que no llegan a los 10 pb. Al entrar uno por arriba el venue borra el del fondo; al
    irse uno de arriba, el siguiente del fondo asoma como un alta."""
    u = _Uno("okx_spot")
    u.manda(_okx("snapshot", 1, -1, [["9999.5", "1"], ["9999", "2"], ["9998.5", "4"]], LARGO_A), T + 1.0)
    u.manda(_okx("update", 2, 1, [["9999.8", "8"], ["9998.5", "0"]]), T + 2.0)
    u.manda(_okx("update", 3, 2, [["9999.8", "0"], ["9998.5", "4"]]), T + 3.0)
    f = u.minuto()
    assert f.cuentas[0] == (D(8), D(8), 2, D(4), D(4)) and f.fin[0] == f.inicio[0] == D(7) and not f.banda_entera
    # el ultimo nivel que se cancela de verdad deja asomar a uno mas hondo: eso si es una retirada
    u.manda(_okx("update", 4, 3, [["9998.5", "0"], ["9998", "16"]]), T + 62.0)
    f = u.minuto(T + 60)
    assert f.cuentas[0] == (CERO, D(4), 1, D(16), CERO) and f.fin[0] == D(19)


def test_el_mensaje_que_rompe_el_libro_no_se_cuenta_y_lo_de_en_medio_va_en_neto():
    u = _Uno()
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 1.0)
    u.manda(_bybit("delta", 2, [["9995", "1"]]), T + 2.0)
    u.manda(_bybit("delta", 3, [["10020", "50"]]), T + 3.0)  # cruzado
    assert not u.lib.valido
    u.manda(_bybit("snapshot", 9, [*LARGO_B, ["9996", "10"]], [["10000.5", "0.5"], *LARGO_A[1:]]), T + 20.0)
    f = u.minuto()
    assert f.cuentas == ((D(1), CERO, 1, D(9), CERO), (CERO, CERO, 0, CERO, D("0.5"))) and f.roto
    assert f.fin == (D(13), D("2.5"))


def _dif(U: int, b=(), a=()) -> str:
    return json.dumps({"stream": "x", "data": {"e": "depthUpdate", "E": T * 1000, "s": "BTCUSDT", "U": U, "u": U, "pu": U - 1,
                                               "b": list(b), "a": list(a)}})


async def test_la_foto_rest_que_binance_casa_sin_dejar_de_valer_corta_el_minuto_y_no_inventa_altas(monkeypatch):
    u = _Uno("binance_usdm")
    u.manda(_dif(11), T - 20.0)
    foto = {"lastUpdateId": 11, "bids": LARGO_B, "asks": LARGO_A}

    class Cliente:
        async def get(self, *_a, **_k):
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: foto)

    reloj = SimpleNamespace(time=lambda: T - 19.0)
    monkeypatch.setattr(lb, "time", reloj)
    await lb._foto_rest(Cliente(), u.v, u.lib, False)  # la primera
    assert u.lib.valido
    u.manda(_dif(12, [["9995", "1"]]), T + 5.0)
    assert u.lib.rep.cerrados[T - 60].inicio == (D(3), D(3))  # el libro nacio en el minuto de antes, sin una alta
    # la misma foto con lo mismo dentro: 0; y la diferencia que llega mientras tanto si es del mercado
    u.lib.refresco = []
    u.manda(_dif(13, [["9995", "3"]]), T + 6.0)
    foto = {"lastUpdateId": 13, "bids": [*LARGO_B, ["9995", "3"]], "asks": LARGO_A}
    reloj.time = lambda: T + 7.0
    await lb._foto_rest(Cliente(), u.v, u.lib, True)
    assert u.lib.refresco is None and u.lib.valido
    f = u.minuto(T)
    assert f.cuentas == ((D(3), CERO, 2, CERO, CERO), lb.NADA) and f.roto and f.fin[0] == D(6)
    # el servicio guarda la fila con 59 s como mucho, aunque la cobertura del libro sea de 60
    alm = lb.Almacen(T)
    alm.n_fotos[u.lib.venue, u.lib.activo, T] = 12  # CAP-10: aqui no corre el fotografo, y sin fotos no hay 60 s
    lb.recoge_reposicion(alm, [u.lib], T, T + 62.0, {})
    assert u.lib.cob.segundos(T, T + 62.0) == 60 and [x[3] for x in alm.reposicion] == [59]
    # y otra que trae otra cosa: en neto, nunca un alta
    u.lib.refresco = []
    u.manda(_dif(14), T + 61.0)
    foto = {"lastUpdateId": 14, "bids": [*LARGO_B, ["9995", "5"]], "asks": [["10000.5", "0.25"], *LARGO_A[1:]]}
    reloj.time = lambda: T + 62.0
    await lb._foto_rest(Cliente(), u.v, u.lib, True)
    f = u.minuto(T + 60)
    assert f.cuentas == ((CERO, CERO, 0, D(2), CERO), (CERO, CERO, 0, CERO, D("0.75"))) and f.roto


async def test_la_diferencia_que_casa_con_la_foto_rest_es_del_mercado_y_se_cuenta(monkeypatch):
    """L67-N5: la foto llega antes que la diferencia que la casa. Esa diferencia no la trae la foto, la trae el mercado: es un
    alta y una retirada, con su cambio contado; no el neto de cambiar de libro."""
    u = _Uno("binance_usdm")
    u.manda(_dif(11), T - 20.0)
    foto = {"lastUpdateId": 11, "bids": LARGO_B, "asks": LARGO_A}

    class Cliente:
        async def get(self, *_a, **_k):
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: foto)

    reloj = SimpleNamespace(time=lambda: T - 19.0)
    monkeypatch.setattr(lb, "time", reloj)
    await lb._foto_rest(Cliente(), u.v, u.lib, False)
    u.manda(_dif(12, [["9995", "1"]]), T + 5.0)
    u.lib.refresco = []
    foto = {"lastUpdateId": 13, "bids": [*LARGO_B, ["9995", "4"]], "asks": [["10000.5", "0.25"], *LARGO_A[1:]]}
    reloj.time = lambda: T + 7.0
    await lb._foto_rest(Cliente(), u.v, u.lib, True)
    assert u.lib.foto_refresco is not None  # espera a la diferencia 13
    u.manda(_dif(13, [["9995", "4"]], [["10000.5", "0.25"]]), T + 7.3)
    assert u.lib.foto_refresco is None and u.lib.refresco is None and u.lib.valido
    f = u.minuto(T)
    assert f.cuentas == ((D(4), CERO, 2, CERO, CERO), (CERO, D("0.75"), 1, CERO, CERO)) and f.roto


@pytest.mark.parametrize("fin, segundos", [(10.4, []), (10.999, []), (11.0, [1])])
def test_un_minuto_sin_un_segundo_entero_de_libro_no_deja_fila(fin, segundos):
    """L67-N5: el minuto esta contado (el libro nacio y murio dentro), pero no hay ni un segundo que respalde la cuenta."""
    u, alm = _Uno(), lb.Almacen(T)
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 10.0)
    u.manda(_bybit("delta", 2, [["9995", "1"]]), T + fin)
    lb._corta(u.lib, T + fin)
    u.lib.invalida(T + fin, "la conexion se cerro", "disconnect")
    u.lib.rep.rueda(u.lib, T + 60)
    assert u.lib.rep.cerrados[T].cuentas[0][0] == D(1) and u.lib.cob.segundos(T, T + 62.0) == len(segundos)
    lb.recoge_reposicion(alm, [u.lib], T, T + 62.0, {})
    assert [x[3] for x in alm.reposicion] == segundos


def test_sin_libro_valido_no_hay_fila_y_con_la_conexion_cortada_hay_los_segundos_que_hubo():
    u, alm = _Uno(), lb.Almacen(T)
    todos = list(u.libros.values())
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 10.0)
    u.manda(_bybit("delta", 2, [["9995", "1"]]), T + 40.0)
    lb._corta(u.lib, T + 40.0)  # lo que hace `escucha` al caer la conexion: acaba en su ultimo mensaje
    u.lib.invalida(T + 40.0, "la conexion se cerro", "disconnect")
    for m in (T, T + 60):
        lb.recoge_reposicion(alm, todos, m, m + 62.0, {})
    assert [(x[0], x[1], x[2], x[3]) for x in alm.reposicion] == [(lb._ts(T), "bybit_linear", "BTC", 30)]
    assert alm.reposicion[0][9] == D(1)


def test_un_reloj_que_salta_no_reabre_un_minuto_ni_da_por_seguido_lo_que_no_lo_fue():
    u = _Uno()
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T + 1.0)
    u.manda(_bybit("delta", 2, [["9995", "1"]]), T + 61.0)
    cerrado = u.lib.rep.cerrados[T]
    u.manda(_bybit("delta", 3, [["9995", "2"]]), T + 30.0)  # atras: se cuenta en el minuto que esta abierto
    assert u.lib.rep.cerrados == {T: cerrado} and u.minuto(T + 60).cuentas[0] == (D(2), CERO, 2, CERO, CERO)
    lejos = T + 3 * 3600
    u.manda(_bybit("delta", 4, [["9995", "3"]]), lejos + 5.0)  # tres horas adelante: ni una fila inventada entre medias
    assert set(u.lib.rep.cerrados) == {T, T + 60}
    assert u.minuto(lejos).roto and u.lib.rep.fallos == 0


def test_un_minuto_quieto_es_un_cero_medido():
    u, alm = _Uno(), lb.Almacen(T)
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T - 5.0)
    for m in (T, T + 60):
        alm.n_fotos[u.lib.venue, u.lib.activo, m] = 12  # CAP-10: aqui no corre el fotografo, y sin fotos no hay 60 s
        lb.recoge_reposicion(alm, [u.lib], m, T + 122.0, {})
    assert [x[3:9] for x in alm.reposicion] == [(60, True, 0, 0, D(3), D(3))] * 2


# ----------------------------------------------------------------------------------------------- si esta pieza falla
async def _servicio(conn, m: int, averia=lambda _lib, _alm: None):  # noqa: F811
    """Tres minutos del servicio con dos libros; la averia, en el segundo. -> lo que queda en las tablas de siempre."""
    libros = {a: lb.Libro("bybit_linear", a) for a in lb.ACTIVOS}
    lib, alm, con = libros["BTC"], lb.Almacen(float(m)), {"seq": None}
    salud = {"caidas": {}, "mal_formados": {}, "reconexiones": {}, "avisos": 0, "avisos_fallidos": 0}
    v, avisos = lb.VENUES["bybit_linear"], []
    lb.procesa(v, libros, _bybit("snapshot", 1, LARGO_B, LARGO_A, m * 1000), m - 1.0, con)
    for s in range(180):
        if s == 61:
            averia(lib, alm)
        lb.procesa(v, libros, _bybit("delta", 2 + s, [["9995", str(s % 7)]], [["10003", str(s % 5)]], (m + s) * 1000), m + s, con)
        avisos.append(lb.carga_relevo(lib, D(1), m + s))
        if s % lb.FOTO_S == 0:
            lb.fotografia([lib], alm, m + s)
        if s % 60 == 3 and s > 60:
            assert await lb.vuelca(_Pool(conn), None, alm, [lib], float(m + s), float(m), salud) is None
    await lb.vuelca(_Pool(conn), None, alm, [lib], m + 183.0, float(m), salud)
    sal = (await conn.fetch("SELECT * FROM libro_foto ORDER BY ts"),
           await conn.fetch("SELECT ts, venue, symbol, segundos, fotos, saltos, resincronizaciones, reconexiones FROM libro_cobertura ORDER BY ts"),
           await conn.fetch("SELECT feed, start_ts, end_ts FROM data_gap ORDER BY id"), avisos, lb.estado([lib], alm, salud, m + 183.0))
    await conn.execute("TRUNCATE libro_foto, libro_cobertura")
    return sal, alm, lib


@pytest.fixture
def minuto() -> int:
    return int(datetime.now(UTC).replace(second=0, microsecond=0).timestamp()) - 3600


async def test_si_la_cuenta_falla_las_fotos_el_minuto_y_el_latido_siguen_igual(conn, minuto, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setattr(lb.time, "time", lambda: minuto + 183.0)
    sano, alm, _ = await _servicio(conn, minuto)
    assert len(sano[0]) == 36 and [f["segundos"] for f in sano[1]] == [60, 60, 60] and sano[2] == []
    assert [f[3] for f in alm.reposicion] == [60, 60, 60]

    def revienta(*_a):
        raise RuntimeError("averia plantada")

    class Peor(D):  # un borde que no se deja comparar: falla dentro de `aplica`, con el nivel ya puesto
        __ge__ = __le__ = revienta

    def borde(lib, _alm):
        lib.compras.borde = Peor(1)

    def descuadre(lib, _alm):
        lib.compras.mas += 1  # la cuenta y el libro ya no dicen lo mismo

    for averia, faltan in ((borde, {1}), (descuadre, {1})):
        caplog.clear()
        malo, alm, lib = await _servicio(conn, minuto, averia)
        assert malo == sano, averia.__name__
        assert {(f[0] - lb._ts(minuto)) // timedelta(minutes=1) for f in alm.reposicion} == {0, 1, 2} - faltan, averia.__name__
        assert lib.rep.fallos >= 1 and "libro_reposicion_cuenta_fallo" in caplog.text
    with monkeypatch.context() as mp:  # y si falla siempre, ni una fila y ni una linea por mensaje en el registro
        mp.setattr(lb.LadoContado, "banda", revienta)
        caplog.clear()
        malo, alm, lib = await _servicio(conn, minuto)
        assert malo == sano and not alm.reposicion and lib.rep.fallos > 100 and caplog.text.count("cuenta_fallo") <= 3
    with monkeypatch.context() as mp:
        mp.setattr(lb.Reposicion, "rueda", revienta)
        mp.setattr(lb, "procesa", lambda v, ls, raw, t, con: None)
        mp.setattr(lb, "LOGGER", logging.getLogger("mudo"))
        lb.recoge_reposicion(alm, [lib], minuto, minuto + 62.0, {})  # no sale de aqui
        assert not alm.reposicion


def _fila(ts: datetime, venue: str = "okx_spot", seg: int = 60, mas: str = "2", fin: str = "3") -> tuple:
    lado = (D(1), D(fin), D(mas), CERO, CERO, CERO)
    return (ts, venue, "BTC", seg, True, 1, 1, *lado, *lado)


async def _otra(conn) -> asyncpg.Connection:  # noqa: F811
    """Otra conexion al mismo esquema: la del servicio, mientras la prueba usa la suya."""
    esquema = await conn.fetchval("SELECT current_schema()")
    return await asyncpg.connect(_dsn(), server_settings={"search_path": f'"{esquema}", public', "timezone": "UTC"})


async def test_la_tabla_que_no_acepta_no_para_nada_y_las_filas_esperan(conn, minuto, monkeypatch, caplog):  # noqa: F811
    """La tarea entera: sin tabla, y sin la particion del dia; al arreglarlo entra todo lo que esperaba."""
    alm, dia = lb.Almacen(float(minuto)), lb._ts(minuto)
    monkeypatch.setattr(lr, "PAUSA_S", 0.01)
    monkeypatch.setattr(lr, "REINTENTO_S", 0.01)

    async def espera(que) -> None:
        for _ in range(500):
            if que():
                return
            await asyncio.sleep(0.01)
        raise AssertionError("no llego")

    otra = await _otra(conn)
    tarea = asyncio.create_task(lr.escritor(_Pool(otra), None, alm, 400))
    try:
        hija = f"libro_reposicion_p{dia:%Y%m%d}"
        await conn.execute(f"ALTER TABLE libro_reposicion DETACH PARTITION {hija}")
        alm.reposicion.append(_fila(dia))
        await espera(lambda: caplog.text.count("libro_reposicion_fallo") >= 2)
        assert "no partition of relation" in caplog.text and not tarea.done() and len(alm.reposicion) == 1
        alm.reposicion.append(_fila(dia + timedelta(minutes=1)))
        d0 = dia.replace(hour=0, minute=0)
        await conn.execute(f"ALTER TABLE libro_reposicion ATTACH PARTITION {hija} FOR VALUES FROM ('{d0}') TO ('{d0 + timedelta(days=1)}')")
        for _ in range(500):  # la cola se vacia antes de confirmar: lo que cuenta es la tabla
            if await conn.fetchval("SELECT count(*) FROM libro_reposicion") == 2:
                break
            await asyncio.sleep(0.01)
    finally:
        tarea.cancel()
        await asyncio.gather(tarea, return_exceptions=True)
        await otra.close()
    assert await conn.fetchval("SELECT count(*) FROM libro_reposicion") == 2
    # el tope: lo que no cabe se pierde por el lado viejo
    for i in range(alm.reposicion.maxlen + 5):
        alm.reposicion.append(_fila(dia + timedelta(minutes=i)))

    class Roto:
        def acquire(self):
            raise OSError("la base no acepta")

    with pytest.raises(OSError):
        await lr.escribe(Roto(), None, alm)
    assert len(alm.reposicion) == lb.MINUTOS_TOPE * 27 and alm.reposicion[0][0] == dia + timedelta(minutes=5)


# ----------------------------------------------------------------------------------------------------- la tabla
async def test_la_fila_guardada_es_la_contada_y_la_tabla_exige_la_identidad(conn, minuto, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lb.time, "time", lambda: minuto + 183.0)
    _, alm, _ = await _servicio(conn, minuto)
    cola = list(alm.reposicion)
    assert await lr.escribe(_Pool(conn), None, alm) == 3 and not alm.reposicion and await lr.escribe(_Pool(conn), None, alm) == 0
    nombres = ["ts", "venue", "symbol", "segundos", "banda_entera", "compra_cambios", "venta_cambios",
               *(f"{x}_{c}" for x in ("compra", "venta") for c in ("inicio", "fin", "anadido", "retirado", "entra", "sale"))]
    guardadas = await conn.fetch(f"SELECT {', '.join(nombres)} FROM libro_reposicion ORDER BY ts")
    assert [tuple(f) for f in guardadas] == cola
    # a mano, el minuto 1: s%7 en 9995 y s%5 en 10003, de s=60 (4 y 0) a s=119 (0 y 4); venia de s=59 (3 y 4)
    def cuenta(xs):
        ds = [y - x for x, y in zip(xs, xs[1:], strict=False)]
        return sum(d for d in ds if d > 0), -sum(d for d in ds if d < 0), sum(d != 0 for d in ds)
    c, v = cuenta([s % 7 for s in range(59, 120)]), cuenta([s % 5 for s in range(59, 120)])
    f = guardadas[1]
    assert (f["compra_anadido"], f["compra_retirado"], f["compra_cambios"], f["compra_inicio"], f["compra_fin"]) == (*c, 3 + 3, 3 + 0)
    assert (f["venta_anadido"], f["venta_retirado"], f["venta_cambios"], f["venta_inicio"], f["venta_fin"]) == (*v, 3 + 4, 3 + 4)
    malas = [_fila(lb._ts(minuto - 60), fin="3.000001"), _fila(lb._ts(minuto - 60), seg=0), _fila(lb._ts(minuto - 60) + timedelta(seconds=1))]
    for mala in malas:
        alm.reposicion.append(mala)
        with pytest.raises(asyncpg.CheckViolationError):
            await lr.escribe(_Pool(conn), None, alm)
        alm.reposicion.clear()
    assert await conn.fetchval("SELECT count(*) FROM libro_reposicion") == 3


async def test_dos_procesos_en_relevo_un_minuto_se_escribe_una_vez(conn, minuto, monkeypatch):  # noqa: F811
    """El que se va escribe el minuto en curso con lo que llego a cubrir; el que entra lo tiene tambien a medias. Con dos
    conexiones de verdad y las dos transacciones a la vez."""
    monkeypatch.setattr(lb.time, "time", lambda: minuto + 62.0)
    otra = await _otra(conn)
    try:
        def proceso(desde: float, hasta: float, q: str):
            u, alm = _Uno(), lb.Almacen(desde)
            u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), desde)
            u.manda(_bybit("delta", 2, [["9995", q]]), desde + 1)
            return u, alm, hasta
        salud = {"reconexiones": {}}
        ua, alm_a, fin_a = proceso(minuto + 0.0, minuto + 20.5, "1")
        lb._corta(ua.lib, fin_a)
        await lb.vuelca(_Pool(conn), None, alm_a, [ua.lib], fin_a, float(minuto), salud, apagando=True)
        ub, alm_b, _ = proceso(minuto + 25.0, 0, "5")
        await lb.vuelca(_Pool(otra), None, alm_b, [ub.lib], minuto + 62.0, minuto + 24.0, salud)
        assert [f[3] for f in alm_a.reposicion] == [20] and [f[3] for f in alm_b.reposicion] == [35]
        tx = conn.transaction()
        await tx.start()
        await lr.escribe(_Pool(conn), None, alm_a)  # aun sin confirmar
        espera = asyncio.create_task(lr.escribe(_Pool(otra), None, alm_b))
        await asyncio.sleep(0.2)
        assert not espera.done()
        await tx.commit()
        await espera
        f = await conn.fetch("SELECT ts, segundos, compra_anadido FROM libro_reposicion")
        assert [tuple(x) for x in f] == [(lb._ts(minuto), 20, D(1))]
        # libro_cobertura suma los dos tramos, como siempre; el siguiente minuto ya es entero y del segundo
        assert await conn.fetchval("SELECT segundos FROM libro_cobertura") == 55
        ub.manda(_bybit("delta", 3, [["9995", "6"]]), minuto + 61.0)
        alm_b.n_fotos[ub.lib.venue, ub.lib.activo, minuto + 60] = 12  # CAP-10: aqui no corre el fotografo, y sin fotos no hay 60 s
        await lb.vuelca(_Pool(otra), None, alm_b, [ub.lib], minuto + 122.0, minuto + 24.0, salud)
        await lr.escribe(_Pool(otra), None, alm_b)
        f = await conn.fetchrow("SELECT segundos, compra_anadido, compra_inicio FROM libro_reposicion WHERE ts = $1", lb._ts(minuto + 60))
        assert tuple(f) == (60, D(1), D(8))
    finally:
        await otra.close()


async def test_la_retencion_tira_la_particion_caducada_y_es_de_400_dias(conn):  # noqa: F811
    assert Settings().LIBRO_REPOSICION_RETENTION_DAYS == 400
    ahora = datetime.now(UTC)
    for dias in (401, 399):
        await conn.execute("SELECT ensure_temporal_partitions(now() - make_interval(days => $1), 0, 0)", dias)
    await lr.poda(_Pool(conn), None, ahora, 400)
    quedan = {r["h"] for r in await conn.fetch("SELECT inhrelid::regclass::text AS h FROM pg_inherits WHERE inhparent = 'libro_reposicion'::regclass")}
    vieja, viva = (f"libro_reposicion_p{ahora - timedelta(days=d):%Y%m%d}" for d in (401, 399))
    assert vieja not in quedan and viva in quedan and f"libro_reposicion_p{ahora:%Y%m%d}" in quedan
    hermana = f"libro_minuto_p{ahora - timedelta(days=401):%Y%m%d}"
    assert await conn.fetchval("SELECT to_regclass($1)", hermana)  # las demas tablas, intactas


async def test_la_tarea_poda_al_arrancar_y_una_vez_por_dia(conn, monkeypatch):  # noqa: F811
    """L67-N5: quien tira la particion caducada es la tarea del servicio, sin que nadie llame a `poda`."""
    ahora = [datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)]
    monkeypatch.setattr(lr, "PAUSA_S", 0.001)
    monkeypatch.setattr(lr, "datetime", SimpleNamespace(now=lambda _tz: ahora[0]))
    for dias in (401, 400):
        await conn.execute("SELECT ensure_temporal_partitions($1::timestamptz - make_interval(days => $2), 0, 0)", ahora[0], dias)
    podas, vueltas, poda, escribe = [], [0], lr.poda, lr.escribe

    async def espia(pool, own, cuando, dias) -> None:
        await poda(pool, own, cuando, dias)
        podas.append((cuando, dias))

    async def cuenta(*a) -> int:
        vueltas[0] += 1
        return await escribe(*a)

    monkeypatch.setattr(lr, "poda", espia)
    monkeypatch.setattr(lr, "escribe", cuenta)

    async def vuelve(n: int) -> None:
        tope = vueltas[0] + n
        for _ in range(3000):
            if vueltas[0] >= tope:
                return
            await asyncio.sleep(0.002)
        raise AssertionError("la tarea no da vueltas")

    async def hay(dias: int) -> bool:
        hija = f"libro_reposicion_p{primero - timedelta(days=dias):%Y%m%d}"
        return await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", hija)

    primero, otra = ahora[0], await _otra(conn)
    assert await hay(401) and await hay(400)
    tarea = asyncio.create_task(lr.escritor(_Pool(otra), None, lb.Almacen(T), 400))
    try:
        await vuelve(5)
        assert not await hay(401) and await hay(400) and podas == [(primero, 400)]
        ahora[0] = primero.replace(hour=23, minute=59)
        await vuelve(5)
        assert len(podas) == 1  # el mismo dia no se repite
        ahora[0] = (primero + timedelta(days=1)).replace(hour=0)
        await vuelve(5)
        assert [x[0] for x in podas] == [primero, ahora[0]]
        assert not await hay(400)  # a las 00:00 en punto le han pasado los 400 dias a su ultima fila
    finally:
        tarea.cancel()
        await asyncio.gather(tarea, return_exceptions=True)
        await otra.close()

"""CIN1-R, decision 5 (CIN1-N5) · un libro parado mas de RANCIA_S con la conexion entregando deja de guardarse como bueno; uno quieto pero vivo no."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal as D

import pytest

from app import libro as lb
from app.libro_honda import RANCIA_S

G = 1_765_758_360                                       # 2025-12-15 00:26:00Z, en punto
SALUD = {"recibido": {}}


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Coinbase:
    """La conexion de Coinbase con dos activos, mensaje a mensaje."""

    def __init__(self) -> None:
        self.v, self.conexion, self.n = lb.VENUES["coinbase_spot"], {"seq": None}, 0
        self.libros = {a: lb.Libro("coinbase_spot", a) for a in ("BTC", "ETH")}

    def dice(self, activo: str, t: float, tipo: str = "update", niveles=(("bid", "100000", "1"),)) -> None:
        self.n += 1
        lb.coinbase(self.v, self.libros, {"channel": "l2_data", "sequence_num": self.n, "timestamp": iso(t), "events": [
            {"type": tipo, "product_id": self.v.instrumentos[activo],
             "updates": [{"side": s, "price_level": p, "new_quantity": q} for s, p, q in niveles]}]}, t, self.conexion)

    def entero(self, activo: str, t: float) -> None:
        self.dice(activo, t, "snapshot", [("bid", "100000", "1"), ("bid", "99990", "2"), ("offer", "100010", "1"), ("offer", "100020", "2")])


def abierta() -> Coinbase:
    c = Coinbase()
    c.entero("BTC", G)
    c.entero("ETH", G)
    return c


def fotografia(c: Coinbase, g: int, alm: lb.Almacen) -> set[str]:
    """Los activos cuyo libro vale tras la foto de `g`."""
    lb.fotografia(list(c.libros.values()), alm, g)
    return {a for a, lib in c.libros.items() if lib.valido}


@pytest.mark.parametrize(("pasan", "vale"), [(RANCIA_S - 1, True), (RANCIA_S, True), (RANCIA_S + 1, False)])
def test_el_borde_exacto_del_limite(pasan, vale):
    c, alm = abierta(), lb.Almacen(G)
    c.dice("ETH", G + pasan)                                                           # la conexion entrega: lo del otro
    assert fotografia(c, G + int(pasan), alm) == ({"BTC", "ETH"} if vale else {"ETH"})
    btc = c.libros["BTC"]
    assert bool(btc.resuscribir) is not vale and (btc.motivo == "") is vale
    if not vale:
        assert btc.motivo == f"parado: {int(pasan)} s sin ningun cambio con la conexion entregando"
        assert btc.causas[(G + int(pasan)) // 60 * 60] == {"source_failure"}


def test_las_dos_horas_de_coinbase_son_hueco_desde_lo_ultimo_que_se_oyo_y_no_se_guarda_ninguna_foto():
    c, alm = abierta(), lb.Almacen(G)
    fotos = {}
    for g in range(G, G + 7740, lb.FOTO_S):
        c.dice("ETH", g)
        alm.fotos.clear()
        lb.fotografia(list(c.libros.values()), alm, g)
        fotos[g] = c.libros["BTC"].valido
    assert [g - G for g, v in fotos.items() if v][-1] == RANCIA_S // lb.FOTO_S * lb.FOTO_S and c.libros["ETH"].valido
    btc = c.libros["BTC"]
    # Lo ultimo suyo es de G: cuentan LIBRO_TARDE_S mas y nada de lo que sigue, aunque se sepa a los 80 s
    segundos = [btc.cob.segundos(m, G + 7740) for m in range(G, G + 7740, 60)]
    assert segundos[0] == lb.LIBRO_TARDE_S and set(segundos[1:]) == {0}
    assert c.libros["ETH"].cob.segundos(G, G + 7740) == 60                              # el otro libro de su conexion, entero


@pytest.mark.parametrize("ultimo", [3, 20, 49, 50, 51, 59])
def test_lo_cubierto_acaba_diez_segundos_despues_de_lo_ultimo_que_se_oyo(ultimo):
    """El limite se ve a los 75-80 s, y ese rato no se oyo: ni sus segundos cuentan ni sus fotos se guardan."""
    c, alm = abierta(), lb.Almacen(G)
    c.dice("BTC", G + ultimo)
    for g in range(G, G + 180, lb.FOTO_S):
        c.dice("ETH", g)
        lb.fotografia(list(c.libros.values()), alm, g)
    btc, fin = c.libros["BTC"], ultimo + lb.LIBRO_TARDE_S
    assert not btc.valido
    assert [btc.cob.segundos(G + m, G + 180) for m in (0, 60, 120)] == [min(60, fin), max(0, fin - 60), 0]
    assert [g for g in range(G, G + 180, lb.FOTO_S) if btc.cob.cubre(g, G + 180)] == [g for g in range(G, G + 180, lb.FOTO_S) if g <= G + fin]


def test_con_el_fotografo_tarde_por_medio_tampoco_cuenta_lo_que_no_se_oyo():
    """Un tramo cerrado y otro abierto entre lo ultimo que se oyo y el limite: ninguno de los dos llega mas alla."""
    c, alm = abierta(), lb.Almacen(G)
    btc = c.libros["BTC"]
    btc.cob.cierra(G + 40.0)
    btc.cob.abre(G + 43.0)
    assert fotografia(c, G + 80, alm) == set()
    assert [btc.cob.segundos(G + m, G + 180) for m in (0, 60)] == [lb.LIBRO_TARDE_S, 0]


@pytest.mark.parametrize(("retraso", "segundos"), [(9, 30 + 10), (25, 15)])
def test_lo_tarde_y_lo_parado_se_restan_una_sola_vez(retraso, segundos):
    """L73-T: el ultimo cambio se leyo en G+30 y era de `retraso` s antes. A tiempo, cubre hasta G+40; con 25 s de retraso, desde los
    10 s de su hora (G+15) no contaba, y el corte no lo devuelve ni lo quita otra vez."""
    lib, alm = lb.Libro("okx_spot", "SOL"), lb.Almacen(G)
    lib.carga({D("103"): D(1), D("90"): D(1)}, {D("103.01"): D(1), D("120"): D(1)}, 1, G * 1000, G * 1000)
    lib.valida(float(G))
    lib.comprueba(float(G))
    lib.ts_ms, lib.rx_ms = (G + 30 - retraso) * 1000, (G + 30) * 1000
    lib.comprueba(G + 30.0)
    lb.fotografia([lib], alm, G + 105)                                                 # 75 s justos: vale, y nada se corta
    assert lib.valido and lb._segundos(lib, G + 60, G + 106.0)[0] == (46 if retraso < 10 else 0)
    lb.fotografia([lib], alm, G + 110)
    assert not lib.valido and lib.motivo.startswith("parado: ")
    assert [lb._segundos(lib, G + m, G + 180.0)[0] for m in (0, 60)] == [segundos, 0]


@pytest.mark.parametrize("nivel", [("bid", "100000", "1"), ("bid", "99990", "2")])
def test_quieto_pero_vivo_sigue_valiendo(nivel):
    """Un mensaje suyo cada RANCIA_S, que repite un nivel que ya estaba: el libro no cambia y vale."""
    c, alm = abierta(), lb.Almacen(G)
    for g in range(G, G + 3600, lb.FOTO_S):
        if (g - G) % 75 == 0:
            c.dice("BTC", g, niveles=[nivel])
        lb.fotografia([c.libros["BTC"]], alm, g)
        assert c.libros["BTC"].valido, g - G
    assert {c.libros["BTC"].cob.segundos(m, G + 3600) for m in range(G, G + 3600, 60)} == {60} and not c.libros["BTC"].resyncs


@pytest.mark.parametrize(("ts", "rx", "vale"), [(-80, 0, True), (0, -80, True), (-76, -76, False), (-76, -75, True)])
def test_manda_la_mas_tardia_de_las_dos_horas(ts, rx, vale):
    """Un reloj del venue atrasado, o el nuestro, no hacen parado a un libro que esta llegando."""
    lib = lb.Libro("okx_spot", "SOL")
    lib.carga({D("103"): D(1)}, {D("103.01"): D(1)}, 1, (G + ts) * 1000, (G + rx) * 1000)
    lib.valida(G - 80.0)
    lb.fotografia([lib], lb.Almacen(G), G)
    assert lib.motivo.startswith("parado: ") is not vale, lib.motivo


def test_vuelve_con_el_libro_entero_y_no_con_un_cambio():
    c, alm = abierta(), lb.Almacen(G)
    c.dice("ETH", G + 80)
    assert fotografia(c, G + 80, alm) == {"ETH"}
    c.dice("BTC", G + 90)                                                              # un cambio sobre un libro que no vale no lo arregla
    assert not c.libros["BTC"].valido
    c.entero("BTC", G + 100)
    c.dice("ETH", G + 100)
    assert c.libros["BTC"].valido and fotografia(c, G + 100, alm) == {"BTC", "ETH"}
    assert c.libros["BTC"].cob.segundos(G + 60, G + 130) == 20                         # hueco de +10 a +100

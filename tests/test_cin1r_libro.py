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


def test_las_dos_horas_de_coinbase_son_hueco_desde_que_se_ve_y_no_se_guarda_ninguna_foto():
    c, alm = abierta(), lb.Almacen(G)
    fotos = {}
    for g in range(G, G + 7740, lb.FOTO_S):
        c.dice("ETH", g)
        alm.fotos.clear()
        lb.fotografia(list(c.libros.values()), alm, g)
        fotos[g] = c.libros["BTC"].valido
    assert [g - G for g, v in fotos.items() if v][-1] == RANCIA_S // lb.FOTO_S * lb.FOTO_S and c.libros["ETH"].valido
    btc = c.libros["BTC"]
    # El minuto en que se ve cuenta hasta ahi, los siguientes nada: ninguno de ellos tiene 60 s
    segundos = [btc.cob.segundos(m, G + 7740) for m in range(G, G + 7740, 60)]
    assert segundos[0] == 60 and 0 < segundos[1] < 60 and set(segundos[2:]) == {0}
    assert [btc.cob.segundos(m, G + 7740) for m in range(G, G + 60, 60)] == [60]


@pytest.mark.parametrize("nivel", [("bid", "100000", "1"), ("bid", "99990", "2")])
def test_quieto_pero_vivo_sigue_valiendo(nivel):
    """Un mensaje suyo cada RANCIA_S, que repite un nivel que ya estaba: el libro no cambia y vale."""
    c, alm = abierta(), lb.Almacen(G)
    for g in range(G, G + 3600, lb.FOTO_S):
        if (g - G) % 75 == 0:
            c.dice("BTC", g, niveles=[nivel])
        lb.fotografia([c.libros["BTC"]], alm, g)
        assert c.libros["BTC"].valido, g - G
    assert c.libros["BTC"].cob.segundos(G + 1800, G + 3600) == 60 and not c.libros["BTC"].resyncs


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
    assert c.libros["BTC"].cob.segundos(G + 60, G + 130) == 60 - 20                    # hueco de +80 a +100

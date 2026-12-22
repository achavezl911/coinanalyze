"""LG1 · punto 5: la foto REST de Binance USD-M se puede renovar a los 10 s si el precio se acerca al borde de su alcance;
la de spot sigue a los 30."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from decimal import Decimal as D
from types import SimpleNamespace

import httpx
import pytest
from lg1_mundo import Venue, corre

from app import libro as lb

INICIO = 1_797_930_000.0
INST = {"BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT"}


class Binance(Venue):
    """<s>@depth@100ms y la foto REST, con la forma de cada mercado: `U`, `u` y, en USD-M, `pu`. El libro son 30 niveles de
    1 USD a cada lado de `medio(t)`, dos diferencias por segundo."""

    def __init__(self, reloj, medio, usdm: bool, falla: str) -> None:
        super().__init__(reloj)
        self.falla = falla  # desde la segunda foto: «vieja» o «cae»
        self.medio, self.usdm, self.u, self.fotos, self.antes = medio, usdm, 100, defaultdict(list), medio(0)

    async def late(self) -> None:
        while True:
            await asyncio.sleep(0.5)
            self.u += 1
            q = self.medio(self.reloj.time() - INICIO)
            quita = [[str(p), "0"] for p in range(min(self.antes, q) - 1, max(self.antes, q) + 2)]
            self.antes = q
            for s in INST.values() if self.viva else ():
                datos = {"e": "depthUpdate", "E": int(self.reloj.time() * 1000), "s": s, "U": self.u, "u": self.u,
                         "b": [x for x in quita if int(x[0]) >= q] + [[str(q - 1), "2"]],
                         "a": [x for x in quita if int(x[0]) <= q] + [[str(q + 1), "2"]]}
                if self.usdm:
                    datos.update(T=0, pu=self.u - 1)
                self.viva.manda({"stream": f"{s.lower()}@depth@100ms", "data": datos})

    async def get(self, url, **_k):
        fotos = self.fotos[url.split("symbol=")[1].split("&")[0]]
        fotos.append(self.reloj.time() - INICIO)
        falla = self.falla if len(fotos) > 1 else ""
        await asyncio.sleep(0.2)
        if falla == "cae":
            raise httpx.ConnectError("All connection attempts failed")
        # con dos diferencias por segundo, la foto va por la siguiente: la real, a 10 por segundo, ya la alcanzo
        cuerpo = {"lastUpdateId": self.u - 50 if falla else self.u + (len(fotos) > 1), "bids": [[str(self.antes - k), "1"] for k in range(1, 31)],
                  "asks": [[str(self.antes + k), "1"] for k in range(1, 31)]}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: cuerpo)


def _corre(monkeypatch, nombre: str, medio, dura: float, falla: str = ""):
    fuera = {}

    async def principal(reloj):
        venue = Binance(reloj, medio, nombre == "binance_usdm", falla)
        monkeypatch.setattr(lb, "connect", venue.connect)
        libros = {a: lb.Libro(nombre, a) for a in lb.ACTIVOS}
        fuera.update(v=venue, libros=libros)
        salud = {k: defaultdict(int) for k in ("caidas", "mal_formados", "reconexiones")}
        tareas = [asyncio.create_task(x) for x in (  # noqa: F841 -- que no se las lleve el recolector
            lb.escucha(lb.VENUES[nombre], libros, salud, venue), venue.late())]
        await asyncio.sleep(dura)

    corre(lb, monkeypatch, INICIO, principal)
    return fuera["v"].fotos["BTCUSDT"], fuera["libros"]["BTC"]


@pytest.mark.parametrize(("nombre", "por_s", "minimo"), [("binance_usdm", 2, 10.0), ("binance_spot", 0.7, 30.0)])
def test_un_precio_que_corre_hacia_el_borde_renueva_la_foto_a_su_minimo(monkeypatch, nombre, por_s, minimo):
    """USD-M a 2 USD por segundo: a los 7,5 s queda menos de la mitad y a los 15 se sale de los 30 niveles. El libro no se
    pierde ni una vez."""
    fotos, lib = _corre(monkeypatch, nombre, lambda t: 1000 + int(por_s * t), 200)
    entre = [b - a for a, b in zip(fotos, fotos[1:], strict=False)]
    assert lib.valido and len(lib.cob.tramos) == 1
    assert len(entre) >= 4 and all(minimo <= x <= minimo + 1.5 for x in entre), entre


@pytest.mark.parametrize("falla", ["vieja", "cae"])
@pytest.mark.parametrize("nombre", ["binance_usdm", "binance_spot"])
def test_una_foto_que_falla_o_llega_vieja_no_se_pide_en_cada_mensaje(monkeypatch, nombre, falla):
    """El techo del peso: como mucho una cada 10 s por activo, tambien asi. Antes, vieja: una por mensaje."""
    fotos, lib = _corre(monkeypatch, nombre, lambda t: 1000 + min(20, int(t)), 100, falla)
    entre = [b - a for a, b in zip(fotos, fotos[1:], strict=False)]
    assert lib.valido and len(entre) >= 6 and all(x >= 10 for x in entre), entre


def test_un_precio_quieto_no_pide_ni_una_foto_de_mas(monkeypatch):
    fotos, lib = _corre(monkeypatch, "binance_usdm", lambda _t: 1000, 590)
    assert lib.valido and len(fotos) == 1


def _libro(nombre: str, queda: str) -> lb.Libro:
    """Alcance inicial de 30 a cada lado; ahora quedan `queda` por arriba. Foto casada en t = 1000."""
    lib = lb.Libro(nombre, "BTC")
    lib.compras.carga({D(99): D(1)})
    lib.ventas.carga({D(101): D(1)})
    lib.alcance, lib.alcance_inicial = (D(69), D(101) + D(queda)), (D(30), D(30))
    lib.valido, lib.refrescado = True, 1000.0
    return lib


@pytest.mark.parametrize(("nombre", "pasan", "toca"), [
    ("binance_usdm", 9.9, False), ("binance_usdm", 10.0, True), ("binance_spot", 29.9, False), ("binance_spot", 30.0, True)])
def test_el_borde_de_cada_minimo(nombre, pasan, toca):
    assert lb._refresco_toca(_libro(nombre, "14.9"), 1000.0 + pasan) is toca
    assert not lb._refresco_toca(_libro(nombre, "15"), 1000.0 + pasan)  # la mitad justa no es menos de la mitad


@pytest.mark.parametrize(("clave", "valor"), [("pidiendo", True), ("refresco", []), ("valido", False)])
def test_una_foto_pedida_o_un_libro_sin_foto_no_piden_otra(clave, valor):
    lib = _libro("binance_usdm", "1")
    setattr(lib, clave, valor)
    assert not lb._refresco_toca(lib, 1100.0)


def test_con_el_reloj_atras_la_espera_se_cuenta_en_el_reloj_nuevo():
    lib = _libro("binance_usdm", "1")
    assert not lb._refresco_toca(lib, 400.0) and not lb._refresco_toca(lib, 409.9) and lb._refresco_toca(lib, 410.0)


def test_el_peso_de_binance_no_llega_al_limite():
    """Pesos y limites leidos de las cabeceras del venue el 2026-12-22: 20 por foto de 1000 en USD-M (2400 por minuto), 250 por
    foto de 5000 en spot (6000). Lo demas de esta casa en esa IP: 6 peticiones de peso 1 cada 2 s (app/derivados.py)."""
    assert "limit=1000" in lb.VENUES["binance_usdm"].rest and "limit=5000" in lb.VENUES["binance_spot"].rest
    assert 60 / lb.REFRESCO_MIN_USDM_S * len(lb.ACTIVOS) * 20 + 6 * 60 / 2 == 540 < 2400
    assert 60 / lb.REFRESCO_MIN_S * len(lb.ACTIVOS) * 250 == 1500 < 6000

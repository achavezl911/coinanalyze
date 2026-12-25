"""CAB-2 (N22, L73T-N3, N26, N12) · la foto REST del libro obedece el freno de la bolsa; un libro unos milisegundos por delante de nuestro reloj no
corta la conexion; y una llave de respaldo con la primera linea vacia no cifra nada."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from app import escucha, libro
from app import scalp_collector as sc
from tests import copia_banco as cb

RAIZ = Path(__file__).resolve().parents[1]
SYMBOL, AHORA = "BTCUSDT_PERP.A", 1_800_000_000_000
USDM = libro.VENUES["binance_usdm"]
SPOT = libro.VENUES["binance_spot"]


# ------------------------------------------------------------------------------------------------ N22
@pytest.fixture
def bolsa(monkeypatch):
    """Una bolsa que contesta lo que toque, con el reloj y las esperas de la prueba: (hora, venue) de cada peticion."""
    class Bolsa:
        ahora, pedidas, contesta, cabeceras = 1000.0, [], 200, {}

        async def get(self, url, timeout):
            self.pedidas.append(self.ahora)
            pide = httpx.Request("GET", url)
            return httpx.Response(self.contesta, request=pide, headers=self.cabeceras, json={"lastUpdateId": 1, "bids": [], "asks": []})
    b = Bolsa()
    b.pedidas = []

    async def duerme(s):
        b.ahora += s
    monkeypatch.setattr(libro.time, "time", lambda: b.ahora)
    monkeypatch.setattr(libro.asyncio, "sleep", duerme)
    monkeypatch.setattr(libro, "FOTO_FRENADA", {}, raising=False)
    monkeypatch.setattr(libro, "binance_sincroniza", lambda *a: None)
    return b


def _lib(venue: str, activo: str = "BTC"):
    from test_libro import _libros
    return _libros(venue)[activo]


@pytest.mark.parametrize(("http", "cabeceras", "espera"), [(418, {"Retry-After": "300"}, 300), (429, {"Retry-After": "7"}, 7), (429, {}, 60),
                                                           (403, {"Retry-After": "manana"}, 60), (500, {}, 2), (404, {}, 2)])
async def test_tras_un_freno_no_se_pide_otra_foto_hasta_que_pase(bolsa, http, cabeceras, espera):
    a, b = _lib("binance_usdm"), _lib("binance_usdm", "ETH")
    bolsa.contesta, bolsa.cabeceras = http, cabeceras
    await libro._foto_rest(bolsa, USDM, a, False)
    assert a.sin_rest and not a.pidiendo and a.fotos_fallidas == 1         # el que vigila la conexion sabe que no es culpa suya
    bolsa.contesta, bolsa.cabeceras = 200, {}
    await libro._foto_rest(bolsa, USDM, b, False)                         # otra moneda del mismo venue: tambien espera
    assert bolsa.pedidas == [1000.0, 1000.0 + espera] and not b.sin_rest


async def test_el_freno_es_de_ese_venue_y_no_hace_perder_el_libro_que_vale(bolsa):
    a = _lib("binance_usdm")
    bolsa.contesta, bolsa.cabeceras = 429, {"Retry-After": "300"}
    await libro._foto_rest(bolsa, USDM, a, False)
    bolsa.contesta = 200
    a.refresco, a.pidiendo = [], True                                     # el refresco de un libro que vale no se queda esperando
    await libro._foto_rest(bolsa, USDM, a, True)
    assert a.refresco is None and not a.pidiendo and bolsa.pedidas == [1000.0]
    await libro._foto_rest(bolsa, SPOT, _lib("binance_spot"), False)
    assert bolsa.pedidas == [1000.0, 1000.0]


# ------------------------------------------------------------------------------------------------ L73T-N3
def _mensaje(casa: str, ts: int, u: int = 11, tipo: str = "snapshot") -> dict:
    lados = {"b": [["100", "2"]], "a": [["101", "2"]]}
    if casa == "binance":
        return {"stream": "btcusdt@depth10@100ms", "data": {"e": "depthUpdate", "s": "BTCUSDT", "E": ts, **lados}}
    return {"topic": "orderbook.50.BTCUSDT", "type": tipo, "ts": ts, "data": {"u": u, "seq": 100 + u, **lados}}


@pytest.fixture
def libros(monkeypatch):
    b = sc.BookStore()
    monkeypatch.setattr(sc, "BOOK_STORE", b)
    monkeypatch.setattr(sc, "now_ms", lambda: AHORA)
    return b


@pytest.mark.parametrize("casa", ["binance", "bybit"])
@pytest.mark.parametrize(("adelanto", "vale"), [(0, True), (1, True), (escucha.ADELANTO_MAX_MS, True), (escucha.ADELANTO_MAX_MS + 1, False)])
async def test_unos_milisegundos_por_delante_no_cortan_la_conexion(libros, casa, adelanto, vale):
    maneja = getattr(sc, f"handle_{casa}")
    if not vale:
        with pytest.raises(sc.BookResyncRequired):
            await maneja(_mensaje(casa, AHORA + adelanto))
        assert (SYMBOL, casa) not in libros.books
        return
    await maneja(_mensaje(casa, AHORA + adelanto))
    assert libros.books[(SYMBOL, casa)].ts_ms == AHORA                    # nada se conocio despues de llegar


async def test_una_diferencia_de_bybit_por_delante_tambien_se_aplica(libros):
    await sc.handle_bybit(_mensaje("bybit", AHORA - 20))
    await sc.handle_bybit(_mensaje("bybit", AHORA + 5, 12, "delta"))
    assert (libros.books[(SYMBOL, "bybit")].ts_ms, libros.books[(SYMBOL, "bybit")].update_id) == (AHORA, 12)


# ------------------------------------------------------------------------------------------------ N26
@pytest.mark.parametrize("llave", ["\nla de verdad\n", "  \t\nla de verdad\n", "\r\nla de verdad\r\n", "\n"])
def test_una_llave_con_la_primera_linea_vacia_no_cifra_nada(tmp_path, llave):
    b = cb.Banco(tmp_path)
    b.llave.write_bytes(llave.encode())
    r = b.corre()
    dicho = r.stdout + r.stderr
    assert r.returncode == 1 and "primera linea de la llave de respaldo esta vacia" in dicho and "la de verdad" not in dicho
    assert not [p for p in b.dir.rglob("*") if p.is_file() and p.stat().st_size]


def test_la_llave_buena_sigue_valiendo_aunque_no_acabe_en_salto(tmp_path):
    b = cb.Banco(tmp_path)
    b.llave.write_bytes(b"llave de usar y tirar")
    assert b.corre().returncode == 0


# ------------------------------------------------------------------------------------------------ los ficheros que no cargaban solos
@pytest.mark.parametrize("fichero", ["test_lr2t_fichero_usdm", "test_lr6_bordes"])
def test_cargan_solos(fichero):
    """Con un proceso para cada uno, como quien corre uno solo: antes dependian de que otro hubiera puesto scripts/ en sys.path."""
    r = subprocess.run([sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-p", "no:xdist", "--collect-only", "-q", f"tests/{fichero}.py"],
                       cwd=RAIZ, capture_output=True, text=True, env={k: x for k, x in os.environ.items() if not k.startswith("PYTEST_")})
    assert r.returncode == 0 and "error" not in r.stdout.lower().splitlines()[-1], r.stdout[-800:]


@pytest.mark.parametrize(("dice", "espera"), [("0", 2.0), ("1", 2.0), ("3", 3.0), (None, 60.0), ("Wed, 21 Oct 2026 07:28:00 GMT", 60.0), ("9" * 400, 259200.0)])
def test_un_retry_after_de_cero_no_es_pedir_en_bucle(dice, espera, monkeypatch):
    """AUD-CAB2: con 0 no quedaba ninguna espera, ni la de 2 s de cualquier otro fallo."""
    monkeypatch.setattr(libro, "FOTO_FRENADA", {})
    r = httpx.Response(429, headers={"Retry-After": dice} if dice else {}, request=httpx.Request("GET", "https://x"))
    assert libro._frena_foto("binance_spot", httpx.HTTPStatusError("x", request=r.request, response=r), 1000.0)
    assert libro.FOTO_FRENADA["binance_spot"] == 1000.0 + espera

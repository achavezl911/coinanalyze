"""LR8 · OKX y Deribit: al primer aviso de que se les pide demasiado (418, 429) no se insiste ni se les pide nada mas en la corrida.
Contra un servidor HTTP de verdad, en local."""
from __future__ import annotations

import http.server
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import orderflow_repone as R  # noqa: E402


class _Venue(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.server.pedidos.append(self.path)
        codigo, cuerpo, anunciados = self.server.guion[min(len(self.server.pedidos), len(self.server.guion)) - 1]
        self.send_response(codigo)
        self.send_header("Content-Length", str(anunciados or len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


@pytest.fixture
def venue(monkeypatch):
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Venue)
    s.pedidos, s.guion, s.host = [], [(200, b"{}", 0)], f"127.0.0.1:{s.server_port}"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def test_5_los_dos_servidores_que_se_leen_estan_en_la_lista():
    """www.deribit.com ya no: desde LR8-C no se le pide nada. Ni www.okx.com, desde LR8-B-R."""
    hosts = {u.split("/")[2] for u in (R.URL_OKX_DIA, R.URL_DERIBIT_HIST)}
    assert hosts == set(R.SIN_INSISTIR) == {"static.okx.com", "history.deribit.com"}


@pytest.mark.parametrize("codigo", [418, 429])
def test_5_al_primer_limite_no_se_pide_mas(venue, monkeypatch, codigo):
    monkeypatch.setattr(R, "SIN_INSISTIR", (venue.host,))
    venue.guion = [(200, b'{"a": 1}', 0), (codigo, b"", 0), (200, b'{"a": 2}', 0)]
    red = R.Red()
    assert red.json(f"http://{venue.host}/x", {}) == {"a": 1}
    with pytest.raises(R.Pendiente, match=f"HTTP {codigo}"):
        red.json(f"http://{venue.host}/x", {})
    with pytest.raises(R.Pendiente, match="no se le pide mas"):           # ni otro activo, ni otro hueco
        red.json(f"http://{venue.host}/y", {})
    assert len(venue.pedidos) == 2
    assert R.Red().json(f"http://{venue.host}/x", {}) == {"a": 2}         # otra corrida empieza de cero


@pytest.mark.parametrize(("codigo", "en_la_lista"), [(429, False), (418, False), (500, True), (503, True)])
def test_5_lo_demas_se_reintenta_como_antes(venue, monkeypatch, codigo, en_la_lista):
    monkeypatch.setattr(R, "SIN_INSISTIR", (venue.host,) if en_la_lista else ())
    venue.guion = [(codigo, b"", 0), (codigo, b"", 0), (200, b'{"a": 1}', 0)]
    assert R.Red().json(f"http://{venue.host}/x", {}) == {"a": 1} and len(venue.pedidos) == 3


def test_3_un_403_para_a_cualquiera(venue, monkeypatch):
    """LR8-B-R: ni se insiste ni se le pide nada mas en la corrida, este o no en la lista."""
    monkeypatch.setattr(R, "SIN_INSISTIR", ())
    venue.guion = [(200, b'{"a": 1}', 0), (403, b"", 0), (200, b'{"a": 2}', 0)]
    red = R.Red()
    assert red.json(f"http://{venue.host}/x", {}) == {"a": 1}
    with pytest.raises(R.Pendiente, match="HTTP 403"):
        red.json(f"http://{venue.host}/x", {})
    for otra in (red.lineas, red.primera, lambda u: red.baja(u, None), lambda u: red.baja_md5(u, None)):
        with pytest.raises(R.Pendiente, match="no se le pide mas"):
            otra(f"http://{venue.host}/y")
    assert len(venue.pedidos) == 2 == red.peticiones


@pytest.mark.parametrize(("frena", "misma", "de_otra"), [
    ("https://fapi.binance.com/x", R.URL_USDM, R.URL_COINBASE), (R.URL_BYBIT["bybit_spot"], R.URL_VELA["bybit_linear"], R.URL_BITGET),
    (R.URL_OKX_DIA, "https://www.okx.com/x", R.URL_DERIBIT_HIST), (R.URL_COINBASE, R.URL_VELA["coinbase_spot"], R.URL_BINANCE["binance_spot"]),
    (R.URL_BITGET, R.URL_VELA["bitget_usdt"], R.URL_OKX_DIA), (R.URL_DERIBIT_HIST, R.URL_DERIBIT, R.URL_VELA["binance_usdm"])])
def test_3_el_403_es_de_la_bolsa_entera_y_de_ninguna_mas(monkeypatch, frena, misma, de_otra):
    pedidas = []

    def abre(req, timeout):
        pedidas.append(req.full_url)
        raise R.urllib.error.HTTPError(req.full_url, 403, "no", {}, None)
    monkeypatch.setattr(R.urllib.request, "urlopen", abre)
    red = R.Red()
    for url, motivo in ((frena, "HTTP 403"), (misma, "no se le pide mas"), (de_otra, "HTTP 403")):
        with pytest.raises(R.Pendiente, match=motivo):
            red.json(url, {})
    assert [u.split("/")[2] for u in pedidas] == [frena.split("/")[2], de_otra.split("/")[2]]


def test_5_uno_frenado_no_frena_a_los_demas(venue, monkeypatch):
    monkeypatch.setattr(R, "SIN_INSISTIR", ("otro.example",))
    red = R.Red()
    red.frenados.add("otro.example")
    assert red.json(f"http://{venue.host}/x", {}) == {}
    with pytest.raises(R.Pendiente):
        red.json("http://otro.example/x", {})


def test_5_lento_o_cortado_es_pendiente(venue, monkeypatch):
    venue.guion = [(200, b'{"a": 1', 40)]                                 # anuncia 40 bytes y da 7
    with pytest.raises(R.Pendiente, match="bajada cortada"):
        R.Red().json(f"http://{venue.host}/x", {})

    def tarda(*a, **k):
        raise TimeoutError("timed out")

    monkeypatch.setattr(R.urllib.request, "urlopen", tarda)
    red = R.Red(intentos=3)
    with pytest.raises(R.Pendiente):
        red.json(f"http://{venue.host}/x", {})
    assert red.peticiones == 3

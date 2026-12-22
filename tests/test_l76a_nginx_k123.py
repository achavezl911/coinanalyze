"""L76-A (MED-6, K123): los estaticos fuera del limite de la API en deploy/nginx/coinalyze.conf, y K123 llama ROJO a un 5xx
de las rutas de la propia pagina, que antes salia NO MEDIDO («los 4 marcos no quedaron pintados»).
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CONF = (RAIZ / "deploy/nginx/coinalyze.conf").read_text(encoding="utf-8")


def _bloques() -> dict[str, list[str]]:
    """{location: sus directivas}, sin comentarios."""
    out = {}
    for m in re.finditer(r"^    location ([^{]+) \{\n(.*?)^    \}$", CONF, re.M | re.S):
        lineas = (x.strip() for x in m[2].splitlines())
        out[m[1]] = [x for x in lineas if x and not x.startswith("#")]
    return out


def test_los_estaticos_no_gastan_el_limite_de_la_api_y_este_no_sube():
    b = _bloques()
    assert "/static/" in b, sorted(b)
    limite = "limit_req zone=coinalyze_api burst=30 nodelay;"
    assert not [x for x in b["/static/"] if x.startswith("limit_")]
    # lo demas, igual que «location /»: el mismo destino, el mismo token, los mismos plazos y las mismas cabeceras (sin un
    # add_header propio se heredan los siete del servidor)
    assert b["/static/"] == [x for x in b["/"] if x != limite]
    assert not [x for x in b["/static/"] if x.startswith("add_header")]
    assert limite in b["/"] and limite in b["= /flujo"]
    assert re.findall(r"limit_req_zone .*?;", CONF) == [
        "limit_req_zone $binary_remote_addr zone=coinalyze_api:1m rate=30r/s;"]


@pytest.fixture(scope="module")
def k123():
    spec = importlib.util.spec_from_file_location("k123_espacio", RAIZ / "harness/checks/K123-espacio.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BASE = "https://10.0.0.1:8443"
CSP = "default-src 'self'; frame-ancestors {}; form-action 'none'"


def _juzga(k123, monkeypatch, capsys, eventos=(), estados=None, corta=None):
    """juzga() con la red, el navegador y los gestos de mentira: `eventos` es [(estado, url)] de lo que vio el navegador,
    `estados` lo que contesta cada ruta por HTTP y `corta` lo que lanza el recorrido."""
    class Corte(Exception):
        pass

    class Modulo:
        SystemExit2 = Canal = Corte

    async def recorrido(K, T, url, cab, J, out):
        out["momentos"].append("abierto")
        try:
            if corta == "sin pintar":
                raise k123.NoMedido("al abrir: los 4 marcos no quedaron pintados en 90 s")
            if corta == "canal":
                raise Corte("el socket CDP se cayo")
        finally:
            vistos = [{"method": "Network.requestWillBeSent", "params": {}}]
            vistos += [{"method": "Network.responseReceived", "params": {"response": {"status": s, "url": u}}} for s, u in eventos]
            for r in getattr(k123, "rechazos", lambda *_: [])(vistos, url):
                J.mal("S", f"la pagina recibio un {r}")

    def trae(ruta, _cab):
        abierta = ruta == "/flujo"
        return (estados or {}).get(ruta, 200), {
            "Content-Security-Policy": CSP.format("'self'" if abierta else "'none'"),
            "X-Frame-Options": "SAMEORIGIN" if abierta else "DENY"}

    monkeypatch.setattr(k123, "BASE", BASE)
    monkeypatch.setattr(k123.shutil, "which", lambda _: "/usr/bin/chromium")
    monkeypatch.setattr(k123, "_modulo", lambda *_: Modulo)
    monkeypatch.setattr(k123, "trae", trae)
    monkeypatch.setattr(k123, "recorrido", recorrido)
    rc = k123.juzga()
    return rc, capsys.readouterr().out


GUION = f"{BASE}/static/flujo/flujo-calculo.js"
DATO = f"{BASE}/api/orderflow/footprint?symbol=BTC"


@pytest.mark.parametrize("eventos", [[(503, GUION)], [(500, DATO)], [(200, GUION), (503, DATO), (503, DATO)],
                                     [(502, f"{BASE}/flujo")]])
@pytest.mark.parametrize("corta", [None, "sin pintar", "canal"])
def test_un_5xx_de_la_propia_pagina_es_rojo_se_pinte_o_no(k123, monkeypatch, capsys, eventos, corta):
    rc, sale = _juzga(k123, monkeypatch, capsys, eventos, corta=corta)
    assert rc == 1 and sale.startswith("ROJO  K123") and "· (S) la pagina recibio un 50" in sale, sale
    malos = [u for s, u in eventos if s >= 500]
    assert f"(veces: {len(malos)})" in sale and malos[0].removeprefix(BASE).split("?")[0] in sale
    assert ("el recorrido no acabo" in sale) == (corta is not None)


def test_la_ruta_que_contesta_5xx_al_preguntar_por_sus_cabeceras_tambien(k123, monkeypatch, capsys):
    rc, sale = _juzga(k123, monkeypatch, capsys, estados={"/espacio": 503})
    assert rc == 1 and "(S) /espacio contesto 503" in sale


@pytest.mark.parametrize("eventos", [
    [], [(200, GUION), (304, GUION), (200, DATO)],
    [(499, DATO), (404, DATO), (422, DATO)],  # el borde: un 4xx no es (S)
    [(503, "https://otro.sitio/x.js")],  # ni lo que no es suyo
])
def test_sin_un_5xx_suyo_sale_lo_de_antes(k123, monkeypatch, capsys, eventos):
    rc, sale = _juzga(k123, monkeypatch, capsys, eventos)
    assert rc == 0 and sale.startswith("VERDE  K123")
    rc, sale = _juzga(k123, monkeypatch, capsys, eventos, corta="sin pintar")
    assert rc == 2 and sale.startswith("NO MEDIDO · al abrir")  # no pintar sin una causa suya a la vista no es ROJO
    rc, sale = _juzga(k123, monkeypatch, capsys, eventos, corta="canal")
    assert rc == 2 and sale.startswith("NO MEDIDO (CANAL)")


def test_el_banco_del_control_planta_el_503_y_nada_mas_da_un_5xx():
    banco = (RAIZ / "harness/checks/K123-banco.py").read_text(encoding="utf-8")
    control = (RAIZ / "harness/checks/K123-control.bash").read_text(encoding="utf-8")
    assert re.findall(r"self\.manda\(u\.path, (5\d\d)", banco) == ["503"]
    for plantado in ("rechaza_guion", "rechaza_dato"):
        assert f'"{plantado}": "/' in banco and f"juzga_plantado {plantado} S " in control
    # el plantado del teclado sigue mordiendo una linea del guion de verdad
    ancla = re.search(r'planta_pagina \$ESP "/\^(.*?);\\\$/a', control)[1].replace("\\\\", "")
    guion = (RAIZ / "static/espacio/espacio.js").read_text(encoding="utf-8").splitlines()
    assert guion.count(ancla.replace("\\", "") + ";") == 1

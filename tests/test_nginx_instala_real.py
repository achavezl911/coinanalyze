"""NGX · `coin-op nginx-instala` contra un nginx de verdad: las pruebas de tests/nginx_casos.py y las que solo el puede decidir.

Pide NGINX_PRUEBAS, la ruta de un nginx cualquiera: basta con desempaquetar el paquete, sin instalarlo. Corre sin
privilegios, con su prefijo y sus puertos en la carpeta de la prueba; el del sistema no se toca. La CI no lo trae.
"""

import os

import pytest

pytest.register_assert_rewrite("nginx_casos", "nginx_banco")
from nginx_banco import puertos  # noqa: E402
from nginx_casos import *  # noqa: E402, F403
from nginx_casos import REPO, b, pon  # noqa: E402, F401

NGINX = os.environ.get("NGINX_PRUEBAS", "")
pytestmark = pytest.mark.skipif(not NGINX, reason="sin NGINX_PRUEBAS (la ruta de un nginx de verdad)")


@pytest.fixture
def motor():
    return NGINX


def test_la_configuracion_que_pasa_nginx_t_y_nginx_rechaza_al_recargar(b):  # noqa: F811
    """Una zona con otra clave: `nginx -t` la da por buena, `reload` sale con 0 y el proceso sigue con la de antes."""
    b.llama("--escribe")
    antes = b.vivo.read_bytes()
    b.release(REPO.replace("limit_req_zone $binary_remote_addr", "limit_req_zone $remote_addr"), "d" * 40)
    dicho = b.llama("--escribe", rc=3)
    assert "no cargó la configuración" in dicho and b.vivo.read_bytes() == antes and b.recargas == 2
    assert b.pide("/static/js/a.js")[0] == 200


def test_un_release_que_cambia_de_puerto(b):  # noqa: F811
    """Lo que se mira antes es el nginx que hay; lo que se mira despues, el nuevo."""
    b.llama("--escribe")
    viejo, nuevo = b.tls, puertos(1)[0]
    b.release(REPO.replace("8443 ssl", f"{nuevo} ssl"), "e" * 40)
    b.llama("--escribe")
    b.tls = nuevo
    assert b.vivo.read_bytes() == b.nuevo and b.pide("/static/js/a.js")[0] == 200
    b.llama("--deshace", "--escribe")
    b.tls = viejo
    assert b.pide("/static/js/a.js")[0] == 200


def test_el_motivo_de_nginx_no_trae_trozos_del_valor(b):  # noqa: F811
    """Un `$` en el token de la maquina: nginx lo toma por una variable y cita el trozo que sigue."""
    texto = b.viejo.replace(b.crudo, '"PRIMERA$SEGUNDA"')
    b.vivo.write_bytes(texto.encode())
    dicho = b.llama("--escribe", rc=1)
    assert 'unknown "***" variable' in dicho and "PRIMERA" not in dicho and "SEGUNDA" not in dicho.upper()
    assert b.vivo.read_bytes() == texto.encode()

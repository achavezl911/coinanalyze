"""NGX · `coin-op nginx-instala` contra un nginx de verdad: las pruebas de tests/nginx_casos.py y las que solo el puede decidir.

Pide NGINX_PRUEBAS, la ruta de un nginx cualquiera: basta con desempaquetar el paquete, sin instalarlo. Corre sin
privilegios, con su prefijo y sus puertos en la carpeta de la prueba; el del sistema no se toca. La CI pone el de su maquina,
/opt/nginx-pruebas/nginx (ci.yml): si la variable esta y el fichero no, es un fallo que lo nombra, nunca un salto.
"""

import base64
import http.client
import json
import os
import re
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

import pytest
from websockets.client import ClientProtocol
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.frames import Frame, Opcode
from websockets.protocol import State
from websockets.uri import parse_uri

pytest.register_assert_rewrite("nginx_casos", "nginx_banco")
import nginx_banco  # noqa: E402
from cluster_propio import SUPER, cluster  # noqa: E402, F401
from nginx_banco import HUECO, SIETE, puertos  # noqa: E402
from nginx_casos import *  # noqa: E402, F403
from nginx_casos import P_19CA, REPO, _la_de_140, b, pon  # noqa: E402, F401
from test_ngxt_rutas_largas import en_vivo  # noqa: E402
from test_ruta_a_ruta_vivo import AVISO, LIBRO  # noqa: E402

from app.libro import CANAL  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]

NGINX = os.environ.get("NGINX_PRUEBAS", "")
pytestmark = pytest.mark.skipif(not NGINX, reason="sin NGINX_PRUEBAS (la ruta de un nginx de verdad)")


@pytest.fixture
def motor():
    assert os.path.isfile(NGINX) and os.access(NGINX, os.X_OK), f"falta el nginx de NGINX_PRUEBAS: {NGINX} no es un ejecutable"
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


# ------------------------------------------------------------------------------------------------ el libro vivo (NGX-T)
# La API de verdad, con la orden de su unidad y una base de juguete en un Postgres propio, detras del nginx de verdad.
@pytest.fixture(scope="module")
def base(cluster):  # noqa: F811
    cluster.psql("postgres", SUPER, _sql(cluster, "crea", "CREATE DATABASE ngxt;"))
    cluster.psql("ngxt", SUPER, RAIZ / "sql/schema.sql")
    return cluster


def _sql(cluster, nombre, texto):  # noqa: F811
    f = cluster.carpeta / f"{nombre}.sql"
    f.write_text(texto)
    return f


@pytest.fixture
def libro(pon, base, monkeypatch):  # noqa: F811
    def altos(n):
        salen = []
        while len(salen) < n:
            salen += [p for p in puertos(1) if p > 20000 and p not in salen]
        return salen
    monkeypatch.setattr(nginx_banco, "puertos", altos)
    # uno propio: va en el entorno de la API, y otras pruebas buscan los suyos en todo /proc
    b = pon(token=(os.urandom(32).hex(),) * 2)  # noqa: F811
    b.servidor.shutdown()
    b.servidor.server_close()
    b.base = base
    _release(b, REPO, b.sha)
    orden = re.search(r"^ExecStart=\S+/uvicorn (.*)$", (RAIZ / "deploy/systemd/coinalyze-api.service").read_text(), re.M)[1]
    assert "--port 8000" in orden
    entorno = {"PATH": "/usr/bin:/bin", "PG_HOST": str(base.carpeta), "PG_DB": "ngxt", "PG_USER": SUPER, "API_INTERNAL_TOKEN": b.token,
               "API_INTERNAL_ALLOWED_CIDRS": "127.0.0.1/32", "PYTHONDONTWRITEBYTECODE": "1"}
    with open(b.tmp / "api.log", "w") as log:
        b.proceso = subprocess.Popen([sys.executable, "-m", "uvicorn", *orden.replace("--port 8000", f"--port {b.api}").split()],
                                     cwd=RAIZ, env=entorno, stdout=log, stderr=log)
    try:
        fin = time.monotonic() + 60
        while _codigo_de_la_api(b) != 200:
            assert time.monotonic() < fin and b.proceso.poll() is None, (b.tmp / "api.log").read_text()[-2000:]
            time.sleep(0.2)
        yield b
    finally:
        b.proceso.send_signal(signal.SIGCONT)
        b.proceso.kill()
        b.proceso.wait()


def _release(b, texto, sha):  # noqa: F811
    """Un release cuyo static/ es el que sirve esta API: el verbo pide un fichero de el."""
    b.release(texto, sha)
    estaticos = b.plantilla.parents[2] / "static"
    shutil.rmtree(estaticos)
    estaticos.symlink_to(RAIZ / "static")


def _codigo_de_la_api(b):  # noqa: F811
    try:
        con = http.client.HTTPConnection("127.0.0.1", b.api, timeout=20)
        con.request("GET", "/api/healthz", headers={"X-Internal-Token": b.token})
        return con.getresponse().status
    except OSError:
        return None


def _pon_pagina(b, texto=None):  # noqa: F811
    """La pagina como vivo (o el vivo que ya haya), y nginx recargado con ella."""
    if texto is not None:
        b.vivo.write_text(b.adapta(texto).replace(HUECO, b.crudo))
    maestro = b.pid.read_text().strip()

    def obreros():
        return set(Path(f"/proc/{maestro}/task/{maestro}/children").read_text().split())
    viejos = obreros()
    os.kill(int(maestro), signal.SIGHUP)
    fin = time.monotonic() + 20
    while len(obreros() - viejos) < 2:
        assert time.monotonic() < fin
        time.sleep(0.05)
    time.sleep(0.3)  # los viejos sueltan el puerto


VIVO = "/api/libro/vivo?symbol=BTC&venues=binance_usdm&niveles=2"
ULTIMO = VIVO.replace("vivo", "ultimo")
QUIEN = {"Authorization": "Basic " + base64.b64encode(nginx_banco.CLAVE.encode()).decode()}


def _tls():
    c = ssl.create_default_context()
    c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
    return c


class Ws:
    """Un cliente de un solo hilo: el de websockets.sync lee y escribe la misma conexion TLS desde dos, y Python 3.13.5 se cae
    o pierde lo enviado (medido aqui: el alta no salia y la prueba esperaba 20 s)."""

    def __init__(self, b):  # noqa: F811
        self.dado = []
        self.toma = _tls().wrap_socket(socket.create_connection(("127.0.0.1", b.tls), timeout=20))
        self.hilo = ClientProtocol(parse_uri(f"wss://127.0.0.1:{b.tls}{VIVO}"))
        alta = self.hilo.connect()
        alta.headers.update(QUIEN)
        self.hilo.send_request(alta)
        while self.hilo.state is State.CONNECTING and not self.hilo.handshake_exc:
            self.lee(20)
        if self.hilo.handshake_exc:
            self.toma.close()
            raise self.hilo.handshake_exc

    def lee(self, espera):
        self.manda()
        self.toma.settimeout(espera)
        if x := self.toma.recv(65536):
            self.hilo.receive_data(x)
        else:
            self.hilo.receive_eof()
        self.manda()  # los pong
        self.dado += [e.data for e in self.hilo.events_received() if isinstance(e, Frame) and e.opcode is Opcode.TEXT]

    def manda(self):
        for x in self.hilo.data_to_send():
            if x:
                self.toma.sendall(x)

    def recv(self, espera):
        while not self.dado:
            if self.hilo.state is State.CLOSED:
                raise self.hilo.close_exc
            self.lee(espera)
        return self.dado.pop(0)

    def close(self):
        self.toma.close()


def _abre(b):  # noqa: F811
    ws = Ws(b)
    inicio = json.loads(ws.recv(20))
    assert (inicio["tipo"], inicio["symbol"], inicio["niveles"]) == ("inicio", "BTC", 2)
    return ws


def _apreton(b, ruta=VIVO, quien=QUIEN, **otras):  # noqa: F811
    """(codigo, {cabecera: sus valores}) de lo que contesta nginx a un alta de websocket, sin seguirla."""
    cab = {"Host": "x", "Connection": "Upgrade", "Upgrade": "websocket", "Sec-WebSocket-Version": "13",
           "Sec-WebSocket-Key": base64.b64encode(b"0123456789abcdef").decode(), **quien, **{k.replace("_", "-"): v for k, v in otras.items()}}
    with socket.create_connection(("127.0.0.1", b.tls), timeout=20) as s, _tls().wrap_socket(s) as c:
        c.sendall((f"GET {ruta} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in cab.items()) + "\r\n").encode())
        todo = b""
        while b"\r\n\r\n" not in todo:
            x = c.recv(4096)
            assert x, todo
            todo += x
    primera, *lineas = todo.split(b"\r\n\r\n")[0].decode().split("\r\n")
    salen = {}
    for k, v in (x.split(": ", 1) for x in lineas):
        salen.setdefault(k.title(), set()).add(v)
    return int(primera.split()[1]), salen


def _sondeo(b):  # noqa: F811
    con = http.client.HTTPSConnection("127.0.0.1", b.tls, timeout=20, context=_tls())
    con.request("GET", ULTIMO, headers=QUIEN)
    r = con.getresponse()
    return r.status, json.loads(r.read())


def _publica(b):  # noqa: F811
    """El aviso del colector, cuando la API ya escucha."""
    fin = time.monotonic() + 20
    while _sondeo(b)[1]["relevo"] != "escuchando":
        assert time.monotonic() < fin
        time.sleep(0.1)
    b.base.psql("ngxt", SUPER, _sql(b.base, "aviso", f"SELECT pg_notify('{CANAL}', '{json.dumps(AVISO)}');"))


def _libro_de(ws, espera=20):
    fin = time.monotonic() + espera
    while (m := json.loads(ws.recv(max(0.1, fin - time.monotonic()))))["tipo"] != "libro":
        assert m["tipo"] in ("inicio", "latido")
    return m


def _hasta_que_abre(b):  # noqa: F811
    """nginx resta la conexion que se fue cuando se entera: en cuanto hay sitio, entra."""
    for _ in range(100):
        try:
            return _abre(b)
        except InvalidStatus as e:
            assert e.response.status_code == 503
            time.sleep(0.05)
    raise AssertionError("no deja sitio la que se fue")


def test_el_libro_vivo_pasa_por_la_pagina_del_release(libro):
    """De la pagina de 140 a la del release con un libro abierto: sigue, y el siguiente abre. Cuatro caben, el quinto no."""
    b = libro  # noqa: F811
    _la_de_140(b)
    _pon_pagina(b)
    abierto = _abre(b)
    assert b.tls > 20000 and "Hecho: nginx lo tiene cargado" in b.llama("--escribe") and b.vivo.read_bytes() == b.nuevo
    _publica(b)
    assert _libro_de(abierto)["compras"] == LIBRO["compras"]  # el de antes de recargar no se cayo
    abierto.close()
    cuatro = [_hasta_que_abre(b) for _ in range(4)]
    for vez in (1, 2):
        _publica(b)
        assert [(m["venue"], m["compra"], m["venta"]) for m in map(_libro_de, cuatro)] == [("binance_usdm", "100000", "100001")] * 4, vez
    # el quinto: 503 de nginx, tambien para el stream de /panel, que gasta de la misma cuenta; el sondeo no
    assert [_apreton(b, x)[0] for x in (VIVO, "/api/stream", VIVO)] == [503, 503, 503]
    codigo, cuerpo = _sondeo(b)
    dado, = cuerpo["libros"]
    assert codigo == 200 and {k: dado[k] for k in LIBRO} == LIBRO and dado["edad_ms"] >= 0
    cuatro.pop().close()
    cuatro.append(_hasta_que_abre(b))
    cuatro.pop().close()
    # tres libros y un stream son cuatro: el quinto, otra vez fuera
    con = http.client.HTTPSConnection("127.0.0.1", b.tls, timeout=20, context=_tls())
    for _ in range(100):
        con.request("GET", "/api/stream", headers=QUIEN)
        r = con.getresponse()
        if r.status == 200:
            break
        r.read()
        time.sleep(0.05)
    assert r.status == 200 and r.readline().startswith(b"data: {") and _apreton(b)[0] == 503
    r.close()
    con.close()
    for ws in cuatro:
        ws.close()


@pytest.mark.parametrize(("cual", "codigo"), [("la de 19ca909a", 404), ("sin Upgrade", 404), ("sin el token", 403)])
def test_sin_el_bloque_o_con_el_a_medias_no_abre_y_el_sondeo_si(libro, cual, codigo):
    b = libro  # noqa: F811
    _pon_pagina(b, {"la de 19ca909a": P_19CA, "sin Upgrade": en_vivo("\n        proxy_set_header Upgrade $http_upgrade;", ""),
                    "sin el token": en_vivo(f"\n        proxy_set_header X-Internal-Token {HUECO};", "")}[cual])
    with pytest.raises(InvalidStatus) as e:
        _abre(b)
    assert e.value.response.status_code == codigo
    _publica(b)
    codigo, cuerpo = _sondeo(b)
    assert codigo == 200 and [x["tipo"] for x in cuerpo["libros"]] == ["libro"]
    _pon_pagina(b, REPO)
    _abre(b).close()


def test_un_release_con_una_zona_que_no_existe_no_se_queda(libro):
    b = libro  # noqa: F811
    b.llama("--escribe")
    antes = b.vivo.read_bytes()
    _release(b, en_vivo("coinalyze_sse", "coinalyze_ws"), "f" * 40)
    dicho = b.llama("--escribe", rc=3)
    assert "nginx -t no da por buena" in dicho and b.vivo.read_bytes() == antes
    _abre(b).close()


def test_las_cabeceras_de_seguridad_son_las_de_la_location_raiz(libro, pon):  # noqa: F811
    """Las siete, con el mismo valor, en el 101 y en cada negativa, venga de nginx o de la API."""
    b = libro  # noqa: F811

    def siete(r):
        assert set(r[1]) >= SIETE, r
        return {k: r[1][k] for k in SIETE}
    _pon_pagina(b, P_19CA)
    raiz = siete(_apreton(b))  # la misma ruta, servida hoy por «location /»
    assert all(len(v) == 1 for v in raiz.values()) and raiz == siete(_apreton(b, quien={})) and "frame-ancestors 'none'" in str(raiz)
    _pon_pagina(b, REPO)
    vistas = {"abre": _apreton(b), "sin clave": _apreton(b, quien={}), "otra version": _apreton(b, Sec_WebSocket_Version="12"),
              "otro activo": _apreton(b, VIVO.replace("BTC", "NADA")), "sin pedir el cambio": _apreton(b, Upgrade="", Connection="close")}
    _pon_pagina(b, REPO.replace(HUECO, "f" * 64))
    vistas["otro token"] = _apreton(b)
    assert {k: v[0] for k, v in vistas.items()} == {"abre": 101, "sin clave": 401, "otra version": 400, "otro activo": 422,
                                                    "sin pedir el cambio": 404, "otro token": 403}
    # uvicorn no llega a dar un 426 (a la version mala le dice 400): se le pone delante una API que lo da
    otro = pon()

    class Da426(nginx_banco.Api):
        def do_GET(self):
            self.send_response(426)
            self.end_headers()
    otro.servidor.RequestHandlerClass = Da426
    _pon_pagina(otro, REPO)
    vistas["426"] = _apreton(otro)
    assert vistas["426"][0] == 426
    for que, r in vistas.items():
        assert siete(r) == raiz, que


def test_la_api_callada_mas_de_treinta_segundos_no_lo_corta(libro, pon):  # noqa: F811
    """La API parada 33 s: con 3600s el libro sigue donde estaba; con los 30s de «location /», nginx lo cierra."""
    b, corto = libro, pon(token=(libro.token,) * 2)  # noqa: F811
    _pon_pagina(b, REPO)
    corto.api = b.api
    _pon_pagina(corto, en_vivo("3600s", "30s"))
    sigue, cae = _abre(b), _abre(corto)
    b.proceso.send_signal(signal.SIGSTOP)
    time.sleep(33)
    with pytest.raises(ConnectionClosed):
        while True:
            assert json.loads(cae.recv(2))["tipo"] == "latido"
    b.proceso.send_signal(signal.SIGCONT)
    _publica(b)
    assert _libro_de(sigue)["venta"] == "100001"
    sigue.close()

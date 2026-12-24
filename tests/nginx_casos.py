"""NGX · Las pruebas de `coin-op nginx-instala`, las mismas para el nginx de mentira (test_nginx_instala.py, en la CI) y para
el de verdad (test_nginx_instala_real.py). Cada fichero pone su `motor`: la ruta del nginx, o "" para el de mentira.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import random
import re
import resource
import shutil
import signal
import time
from pathlib import Path

import pytest
from nginx_banco import HUECO, REPO, SIETE, SIN_STATIC, TOKENS, Banco, inventa

RUTAS = ("/api/healthz", "/static/js/a.js", "/flujo")


@pytest.fixture
def pon(tmp_path, motor):
    vivos = []

    def nuevo(**kw):
        d = tmp_path / str(len(vivos))
        d.mkdir()
        vivos.append(Banco(d, motor, **kw))
        return vivos[-1]
    yield nuevo
    for b in vivos:
        b.cierra()


@pytest.fixture
def b(pon):
    return pon()


def _marcada(b):
    return (b.copias / "en-curso.json").exists()


def _sin_restos(b):
    assert not _marcada(b)
    assert [f.name for f in b.sitios.iterdir()] == ["coinalyze"]
    assert not [f for f in b.copias.iterdir() if f.name.startswith(".")]


# ------------------------------------------------------------------------------------------------ ida y vuelta
@pytest.mark.parametrize("cual", TOKENS)
def test_del_viejo_al_nuevo_y_vuelta_byte_a_byte(pon, cual):
    b = pon(token=TOKENS[cual])
    viejo, foto = b.viejo.encode(), b.foto()
    assert b.con_limite("/static/js/a.js")  # el defecto de hoy: los estaticos gastan el cupo de la API

    dicho = b.llama()
    assert b.foto() == foto and b.llamadas == [] and not b.copias.exists()  # mirar no escribe ni pregunta a nginx
    assert "+    location /static/ {" in dicho and "+        proxy_set_header X-Internal-Token «valor oculto»;" in dicho
    assert dicho.count("-# ***") == 2 and "apunte" not in dicho and "No se ha escrito nada" in dicho
    assert "Usos de API_INTERNAL_TOKEN: 6 antes, 5 después:" in dicho
    assert "  location /static/: 0 antes, 1 después" in dicho and "  comentarios: 2 antes, 0 después" in dicho
    assert "location /:" not in dicho

    dicho = b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo and b.vivo.stat().st_mode & 0o7777 == 0o640
    assert b.llamadas == ["nginx -t", "nginx -t", "systemctl reload nginx"]
    copia, = b.copias.glob("*.conf")
    assert copia.read_bytes() == viejo and str(copia) in dicho
    _sin_restos(b)
    for ruta in RUTAS:
        assert b.pide(ruta, None)[0] == 401
        codigo, cab = b.pide(ruta)
        assert codigo == 200 and set(cab) >= SIETE, ruta
    assert not b.con_limite("/static/js/a.js") and b.con_limite("/api/healthz")

    foto = b.foto()
    assert "ya es el del release" in b.llama("--escribe") and b.foto() == foto and b.llamadas == []  # repetido
    dicho = b.llama("--deshace")
    assert b.foto() == foto and b.llamadas == [] and "-    location /static/ {" in dicho and "+# ***" in dicho
    b.llama("--deshace", "--escribe")
    assert b.vivo.read_bytes() == viejo and b.vivo.stat().st_mode & 0o7777 == 0o640 and b.recargas == 1
    _sin_restos(b)
    assert b.con_limite("/static/js/a.js") and b.pide("/api/healthz")[0] in (200, 503)
    foto = b.foto()
    assert "ya es el de antes" in b.llama("--deshace", "--escribe") and b.foto() == foto and b.llamadas == []
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo and len(list(b.copias.glob("*.conf"))) == 2


def test_un_release_que_cambia_una_directiva_entra_si_el_vivo_lo_puso_este_verbo(b):
    """El vivo es el del verbo, byte a byte: la directiva que el release nuevo ya no trae no la puso nadie a mano."""
    b.llama("--escribe")
    b.release(REPO.replace("proxy_read_timeout 30s", "proxy_read_timeout 45s"), "b" * 40)
    dicho = b.llama("--escribe")
    assert "-        proxy_read_timeout 30s;" in dicho and "+        proxy_read_timeout 45s;" in dicho
    assert b.vivo.read_bytes() == b.nuevo and b.nuevo.count(b"45s") == 3
    # y un solo byte cambiado despues ya no es el del verbo
    b.vivo.write_bytes(b.nuevo + b"\n")
    b.release(REPO, "c" * 40)
    assert "proxy_read_timeout" in b.llama("--escribe", rc=2)


# ------------------------------------------------------------------------------------------------ no se cierra el paso solo
def _hasta(b, orden, marcada, cambiado):
    """Mata `orden` en la primera operacion que la deja asi: con la marca puesta o sin ella, y con el fichero cambiado o no."""
    antes, copias = b.vivo.read_bytes(), {f.name for f in b.copias.glob("*")}
    for corte in range(1, 60):
        b.llama(*orden, rc=None, preludio=_preludio("mata", corte))
        assert b.rc == 137, b.dicho
        nuevas = {f.name for f in b.copias.iterdir() if f.suffix == ".json"} - copias
        if (_marcada(b), b.vivo.read_bytes() != antes) == (marcada, cambiado) and (nuevas or orden[0] == "--deshace"):
            return
        assert b.vivo.read_bytes() == antes, "se paso de largo"
    raise AssertionError("ningun corte la deja asi")


def _tras_un_rc_3(b):
    (b.averias / "recarga").write_text("x\n")
    b.llama("--escribe", rc=3)


def _tras_dos_rc_3(b):
    _tras_un_rc_3(b)
    _tras_un_rc_3(b)


def _tras_un_rc_4(b):
    (b.averias / "recarga").write_text("x\nx\n")
    b.llama("--escribe", rc=4)


def _tras_deshacer(b):
    b.llama("--escribe")
    b.llama("--deshace", "--escribe")


def _tras_una_muerte(*como, vuelve=True):
    def hazlo(b):
        _hasta(b, ("--escribe",), *como)
        if vuelve:
            b.llama("--deshace", "--escribe")
    return hazlo


def _tras_deshacer_a_medias(b):
    b.llama("--escribe")
    _hasta(b, ("--deshace", "--escribe"), True, True)
    b.llama("--deshace", "--escribe")


CAMINOS = {
    "un rc 3": _tras_un_rc_3, "dos rc 3": _tras_dos_rc_3, "un rc 4": _tras_un_rc_4, "deshacer": _tras_deshacer,
    "muerto antes de la marca": _tras_una_muerte(False, False), "muerto antes del cambio": _tras_una_muerte(True, False),
    "muerto con el cambio hecho": _tras_una_muerte(True, True), "muerto antes de la marca, sin volver": _tras_una_muerte(False, False, vuelve=False),
    "muerto al deshacer": _tras_deshacer_a_medias,
}


@pytest.mark.parametrize("cual", CAMINOS)
def test_lo_que_el_verbo_puso_o_devolvio_no_es_un_cambio_a_mano(b, cual):
    """El release nuevo cambia un valor (30s, 45s): el fichero que hay lo dejo este verbo, y la orden siguiente entra."""
    b.llama("--escribe")
    puesto = b.vivo.read_bytes()
    b.release(REPO.replace("proxy_read_timeout 30s", "proxy_read_timeout 45s"), "b" * 40)
    CAMINOS[cual](b)
    assert b.vivo.read_bytes() == puesto, b.dicho
    assert "¿alguien lo cambió a mano?" not in b.llama() and "+        proxy_read_timeout 45s;" in b.dicho
    # y un cambio a mano encima se sigue viendo, por poco que sea
    for texto in (puesto + b"\n", puesto.replace(b"    server_tokens off;", b"    server_tokens on;")):
        b.vivo.write_bytes(texto)
        assert "¿alguien lo cambió a mano?" in b.llama("--escribe", rc=2) and b.vivo.read_bytes() == texto and b.llamadas == []
    b.vivo.write_bytes(puesto)
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo and b.nuevo.count(b"45s") == 3
    _sin_restos(b)
    # el tercero, tambien
    b.release(REPO.replace("proxy_read_timeout 30s", "proxy_read_timeout 50s"), "c" * 40)
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo and b.nuevo.count(b"50s") == 3


@pytest.mark.parametrize("cual", ["un rc 3", "deshacer", "muerto antes del cambio", "muerto con el cambio hecho"])
def test_lo_que_habia_antes_del_verbo_y_el_devolvio_tampoco(b, cual):
    """La primera instalacion se volvio atras: el fichero de siempre lo ha dejado el verbo en su sitio, y otro release entra."""
    CAMINOS[cual](b)
    b.release(REPO.replace("proxy_read_timeout 30s", "proxy_read_timeout 45s"), "b" * 40)
    assert b.vivo.read_bytes() == b.viejo.encode()
    b.vivo.write_bytes(b.viejo.encode() + b"\n")
    assert "¿alguien lo cambió a mano?" in b.llama("--escribe", rc=2)
    b.vivo.write_bytes(b.viejo.encode())
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo and b.nuevo.count(b"45s") == 3


def test_un_apunte_estropeado_no_estorba_a_los_demas(b):
    b.llama("--escribe")
    b.release(REPO.replace("proxy_read_timeout 30s", "proxy_read_timeout 45s"), "b" * 40)
    _tras_un_rc_3(b)
    ultimo = max(b.copias.glob("*.json"))
    for roto in ("", "[]", '{"copia": 1}', '{"antes'):
        ultimo.write_text(roto)
        assert "+        proxy_read_timeout 45s;" in b.llama()
        assert "No hay ninguna copia" in b.llama("--deshace", rc=2)


# ------------------------------------------------------------------------------------------------ otro release, otra forma
LINEA = f"        proxy_set_header X-Internal-Token {HUECO};\n"
FORMAS = {
    "otra cabecera": lambda s: s.replace("X-Internal-Token", "X-Api-Token"),
    "un servidor delante": lambda s: s.replace("server {", "server {\n    listen 127.0.0.1:33333;\n    return 404;\n}\n\nserver {", 1),
    "sin el hueco": lambda s: s.replace(LINEA, ""),
    "otra forma": lambda s: s.replace(HUECO, f'"Bearer {HUECO}"'),
    "un argumento mas": lambda s: s.replace(HUECO, f"Bearer {HUECO}"),
    "en dos lineas": lambda s: s.replace(f"Token {HUECO}", f"Token\n            {HUECO}"),
    "otro hueco": lambda s: s.replace(HUECO, "__OTRO__"),
    "la cabecera en un hueco": lambda s: s.replace(f"X-Internal-Token {HUECO}", f"__CABECERA__ {HUECO}"),
}


@pytest.mark.parametrize("podado", [False, True], ids=["", "sin el release anterior"])
@pytest.mark.parametrize("cual", FORMAS)
def test_un_release_posterior_de_otra_forma_no_ensena_el_token(b, cual, podado):
    """Lo instalo el verbo con un release; el activo es otro, que ya no lo lleva igual. `llama` mira en cada salida que no
    salga ni un trozo del token: ni el vivo ni la copia se enseñan por parecerse al release activo."""
    b.llama("--escribe")
    b.release(FORMAS[cual](REPO), "b" * 40)
    if podado:
        shutil.rmtree(b.raiz / "opt/coinalyze/releases" / ("abc123de" * 5))
    puesto = b.vivo.read_bytes()
    b.llama(rc=None)
    assert b.rc == (2 if cual in ("otra cabecera", "un servidor delante", "otra forma", "un argumento mas") else 0), b.dicho
    dicho = b.llama("--deshace")
    assert "proxy_set_header " in dicho and "«valor oculto»;" in dicho and "+# ***" in dicho
    if cual in ("otra cabecera", "sin el hueco") and not podado:
        assert "Usos de API_INTERNAL_TOKEN: 5 antes, 6 después:" in dicho and "location /static/: 1 antes, 0 después" in dicho
    else:
        assert "0 antes, 0 después" not in dicho  # lo que no se sabe contar no es un cero
    b.llama("--escribe", rc=None)
    assert b.vivo.read_bytes() == (b.nuevo if b.rc == 0 else puesto), b.dicho
    b.llama("--deshace", rc=None)
    b.llama("--deshace", "--escribe", rc=None)
    assert b.vivo.read_bytes() in (puesto, b.viejo.encode())


@pytest.mark.parametrize("semilla", range(30))
def test_treinta_releases_inventados_no_ensenan_el_token(pon, semilla):
    token = "".join(random.Random(f"token {semilla}").choices("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz", k=48))
    b = pon(token=(token, token) if semilla % 2 else (f'"{token}"', token))
    b.llama("--escribe")
    hechas, texto = inventa(semilla)
    b.release(texto, "b" * 40)
    if semilla % 3 == 0:
        shutil.rmtree(b.raiz / "opt/coinalyze/releases" / ("abc123de" * 5))
    puesto = b.vivo.read_bytes()
    for orden in ((), ("--escribe",), ("--deshace",), ("--deshace", "--escribe"), ("--deshace",)):
        antes = b.vivo.read_bytes()
        b.llama(*orden, rc=None)
        assert b.rc in ((0, 2) if orden in ((), ("--deshace",)) else (0, 1, 2, 3)), (hechas, b.dicho)
        assert "sin prever" not in b.dicho, (hechas, b.dicho)
        ahora = b.vivo.read_bytes()
        assert ahora == antes if "--escribe" not in orden or b.rc else ahora in (puesto, b.nuevo, b.viejo.encode()), hechas
        assert not _marcada(b), (hechas, b.dicho)


# ------------------------------------------------------------------------------------------------ lo que no vale
def test_nginx_t_en_rojo_vuelve_al_de_antes_y_dice_el_motivo_sin_valores(b):
    b.release(REPO.replace("    client_max_body_size 16k;", '    client_max_body_size 16k;\n    directiva_rota "a";'))
    dicho = b.llama("--escribe", rc=3)
    assert 'unknown directive "directiva_rota" in ' in dicho and re.search(r"sites-[a-z]+/coinalyze:\d+$", dicho, re.M)
    assert b.vivo.read_bytes() == b.viejo.encode() and b.recargas == 0
    assert "otra vez el que había" in dicho and "no llegó a recargar" in dicho
    _sin_restos(b)
    assert "ya es el de antes" in b.llama("--deshace")


def test_la_configuracion_de_ahora_ya_rota_no_se_toca(b):
    """Si lo de antes tampoco pasa nginx -t, un fallo de despues no seria del cambio."""
    b.release(REPO.replace("    client_max_body_size 16k;", '    client_max_body_size 16k;\n    directiva_rota "a";'))
    b.vivo.write_bytes(b.viejo.replace("    client_max_body_size 16k;", '    client_max_body_size 16k;\n    directiva_rota "a";').encode())
    foto = b.foto()
    assert "ya no pasa nginx -t" in b.llama("--escribe", rc=1) and "No se ha cambiado nada" in b.dicho
    del foto["var/lib"]
    assert {k: v for k, v in b.foto().items() if k in foto} == foto and b.llamadas == ["nginx -t"]


def test_la_recarga_que_falla(b):
    (b.averias / "recarga").write_text("x\n")
    dicho = b.llama("--escribe", rc=3)
    assert "systemctl reload nginx salió con 1" in dicho and "nginx lo tiene cargado" in dicho
    assert b.vivo.read_bytes() == b.viejo.encode() and b.recargas == 2 and b.pide("/api/healthz")[0] == 200
    _sin_restos(b)


def test_la_recarga_que_falla_tambien_al_volver_queda_dicha_y_se_acaba(b):
    (b.averias / "recarga").write_text("x\nx\n")
    dicho = b.llama("--escribe", rc=4)
    assert b.vivo.read_bytes() == b.viejo.encode() and _marcada(b) and "coin-op nginx-instala --deshace --escribe" in dicho
    foto = b.foto()
    assert "se cortó a medias. El fichero vivo es el de ANTES de ella, entero" in b.llama() and b.foto() == foto
    b.llama("--deshace", "--escribe")
    assert b.recargas == 1 and b.vivo.read_bytes() == b.viejo.encode()
    _sin_restos(b)


def test_la_recarga_que_sale_con_0_y_no_carga_nada(b):
    """`nginx -s reload` solo manda una señal: con 0 y los mismos procesos, nginx sigue con lo de antes."""
    (b.averias / "sorda").write_text("x\n")
    assert "no cargó la configuración" in b.llama("--escribe", rc=3)
    assert b.vivo.read_bytes() == b.viejo.encode() and b.recargas == 2
    _sin_restos(b)


def test_la_api_que_deja_de_contestar_a_mitad(b):
    (b.averias / "tira-api").write_text("x\n")
    dicho = b.llama("--escribe", rc=3)
    assert "la API contesta 403 a /api/healthz con el token del fichero, no 200" in dicho
    assert b.vivo.read_bytes() == b.viejo.encode() and b.recargas == 2
    _sin_restos(b)
    # y con ella caida desde antes no se empieza
    dicho = b.llama("--escribe", rc=1)
    assert "Antes de tocar nada: la API contesta 403" in dicho and b.recargas == 0


def test_deshacer_no_depende_de_que_la_api_conteste(b):
    b.llama("--escribe")
    (b.averias / "api").write_text("")
    dicho = b.llama("--deshace", "--escribe", rc=4)
    assert b.vivo.read_bytes() == b.viejo.encode() and b.recargas == 1 and "nginx lo tiene cargado, pero la API contesta 403" in dicho
    _sin_restos(b)


def test_la_lista_de_acceso_sin_la_propia_maquina(b):
    if not b.nginx:
        b.averias.joinpath("api").write_text("")  # el de mentira no lee la lista: basta con que tampoco empiece
    else:
        (b.raiz / "etc/nginx/snippets/coinalyze-allowlist.conf").write_text("deny all;\n")
        os.kill(int(b.pid.read_text()), signal.SIGHUP)
    dicho = b.llama("--escribe", rc=1)
    assert "Antes de tocar nada" in dicho and b.vivo.read_bytes() == b.viejo.encode()
    assert not b.nginx or "la lista de acceso no admite 127.0.0.1" in dicho


# ------------------------------------------------------------------------------------------------ la clave
CLAVE_ENTERA = '    auth_basic "Derivatives Operator";\n    auth_basic_user_file /etc/nginx/coinalyze.htpasswd;\n'
EN = {x: f"    location {x} {{\n" for x in ("/", "= /flujo", "= /api/stream", "/static/")}
ABIERTOS = {
    "sin ella": (CLAVE_ENTERA, "", "el servidor con TLS (línea 14) no trae auth_basic"),
    "sin el fichero de claves": (CLAVE_ENTERA.split("\n")[1] + "\n", "", "no trae auth_basic_user_file"),
    "apagada": ('auth_basic "Derivatives Operator"', "auth_basic off", "auth_basic no pide la clave siempre (línea 28)"),
    "apagada entre comillas": ('auth_basic "Derivatives Operator"', "auth_basic 'off'", "auth_basic no pide la clave siempre (línea 28)"),
    "segun una variable": ('auth_basic "Derivatives Operator"', "auth_basic $http_x_zona", "auth_basic no pide la clave siempre (línea 28)"),
    "basta la lista": (CLAVE_ENTERA, CLAVE_ENTERA + "    satisfy any;\n", "con satisfy any basta la lista de acceso (línea 30)"),
    **{f"apagada en {x}": (EN[x], EN[x] + "        auth_basic off;\n", "auth_basic no pide la clave siempre (línea ") for x in EN},
    "basta la lista en una": (EN["= /flujo"], EN["= /flujo"] + "        satisfy any;\n", "con satisfy any basta la lista de acceso (línea "),
}


@pytest.mark.parametrize("cual", ABIERTOS)
def test_un_release_que_deja_la_pagina_sin_clave_no_se_escribe(b, cual):
    a, c, motivo = ABIERTOS[cual]
    assert REPO.count(a) == 1
    b.vivo.chmod(0o644)
    b.release(REPO.replace(a, c))
    foto = b.foto()
    for orden in ((), ("--escribe",)):
        dicho = b.llama(*orden, rc=2)
        assert "quedaría abierta sin clave: " in dicho and motivo in dicho and "No se ha escrito nada" in dicho and b.llamadas == []
        assert {k: v for k, v in b.foto().items() if k in foto and k != "var/lib"} == {k: v for k, v in foto.items() if k != "var/lib"}
    assert b.pide("/flujo", None)[0] == 401


def test_despues_del_cambio_sin_clave_solo_vale_el_401(b):
    """El fichero pide la clave y nginx, ya recargado, no: por algo de fuera del fichero, la pagina ha quedado abierta."""
    if b.nginx:
        (b.raiz / "etc/nginx/snippets/coinalyze-allowlist.conf").write_text("satisfy any;\nallow 127.0.0.1/32;\ndeny all;\n")
    else:
        (b.averias / "quita-clave").write_text("x\n")
    dicho = b.llama("--escribe", rc=3)
    assert "nginx contesta 200 a /api/healthz, no 401" in dicho and "Hecho" not in dicho
    assert b.vivo.read_bytes() == b.viejo.encode() and b.recargas == 2
    _sin_restos(b)


def test_un_vivo_que_ya_estaba_sin_clave_se_puede_cerrar_y_al_volver_se_dice(b):
    abierto = b.viejo.replace(CLAVE_ENTERA.replace("/etc/nginx/", f"{b.raiz}/etc/nginx/"), "")
    assert "auth_basic" not in abierto
    b.vivo.write_text(abierto)
    os.kill(int(b.pid.read_text()), signal.SIGHUP)
    fin = time.monotonic() + 20
    while b.pide("/api/healthz", None)[0] != 200:
        assert time.monotonic() < fin
        time.sleep(0.1)
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo and b.pide("/api/healthz", None)[0] == 401
    dicho = b.llama("--deshace", "--escribe", rc=4)
    assert "El fichero vivo es el de antes" in dicho and "nginx contesta 200 a /api/healthz, no 401" in dicho and "Hecho" not in dicho
    assert b.vivo.read_text() == abierto
    _sin_restos(b)


# ------------------------------------------------------------------------------------------------ cambiado a mano
MANO = {
    "una directiva de mas": ("    server_tokens off;", "    server_tokens off;\n    gzip_static on;", "gzip_static"),
    "un valor cambiado": ("rate=30r/s", "rate=60r/s", "limit_req_zone"),
    "una repetida": ("    client_max_body_size 16k;", "    client_max_body_size 16k;\n    client_max_body_size 16k;", "client_max_body_size"),
    "en otro sitio": ("    location / {", "    location / {\n        server_tokens off;", "server_tokens"),
    "un bloque de mas": ("    location / {", "    location /otra {\n        return 404;\n    }\n\n    location / {", "location"),
    "otro servidor": ("limit_conn_zone", "server {\n    listen 1.2.3.4:81;\n}\nlimit_conn_zone", "listen"),
    "un secreto a mano": ("    server_tokens off;", "    server_tokens off;\n    proxy_set_header X-Otro CLAVE-A-MANO;", "proxy_set_header"),
}


@pytest.mark.parametrize("cual", MANO)
def test_cambiado_a_mano_se_para_y_dice_que_directiva(b, cual):
    a, c, nombre = MANO[cual]
    a, c = a.replace("8443", str(b.tls)), c.replace("8443", str(b.tls))
    assert a in b.viejo
    texto = b.viejo.replace(a, c, 1)
    b.vivo.write_bytes(texto.encode())
    foto = b.foto()
    linea = next(n for n, (x, y) in enumerate(zip(texto.split("\n"), b.viejo.split("\n"), strict=False), 1) if x != y)
    for args in ((), ("--escribe",)):
        dicho = b.llama(*args, rc=2)
        assert "directivas que el del release no tiene" in dicho and "No se ha escrito nada" in dicho
        halladas = dict(reversed(m) for m in re.findall(r"^línea (\d+): (\S+)$", dicho, re.M))
        assert nombre in halladas and (cual == "otro servidor" or halladas[nombre] == str(linea)), dicho
        assert "CLAVE-A-MANO" not in dicho and "60r/s" not in dicho and b.llamadas == []
        assert {k: v for k, v in b.foto().items() if k in foto and k != "var/lib"} == {k: v for k, v in foto.items() if k != "var/lib"}


@pytest.mark.parametrize("cual", ["sin ella", "vacia", "con el hueco sin rellenar", "dos valores"])
def test_el_token_que_falta_o_no_es_uno(b, cual):
    linea = f"        proxy_set_header X-Internal-Token {b.crudo};\n"
    texto = {"sin ella": b.viejo.replace(linea, ""), "vacia": b.viejo.replace(b.crudo + ";", '"";'),
             "con el hueco sin rellenar": b.viejo.replace(b.crudo, HUECO),
             "dos valores": b.viejo.replace(linea, "        proxy_set_header X-Internal-Token OTRO-TOKEN;\n", 1)}[cual]
    b.vivo.write_bytes(texto.encode())
    dicho = b.llama("--escribe", rc=2)
    assert ("API_INTERNAL_TOKEN tiene 2 valores distintos en el fichero vivo (líneas " if cual == "dos valores" else
            "API_INTERNAL_TOKEN (líneas 50, 72, 95, 110, 123 del release) no tiene valor") in dicho
    assert "OTRO-TOKEN" not in dicho and b.vivo.read_bytes() == texto.encode() and b.llamadas == []


def test_el_mismo_valor_escrito_de_dos_formas_es_uno(pon):
    b = pon(token=TOKENS["hexadecimal"])
    b.vivo.write_bytes(b.viejo.replace(f"Token {b.token};", f'Token "{b.token}";', 1).encode())
    b.llama("--escribe")
    assert b.vivo.read_bytes().replace(b'"' + b.token.encode() + b'"', b.token.encode()) == b.nuevo


def test_cambiado_a_mano_despues_de_instalarlo_no_se_deshace(b):
    """Volver a la copia perderia el cambio. El token cambiado no es un cambio a mano, pero no tapa a otro que haya debajo; y uno
    cambiado solo en un sitio no se sabe cual es."""
    b.llama("--escribe")
    otro = b.nuevo.replace(b.crudo.encode(), b"TOKEN-NUEVO")
    for texto in (b.nuevo + b"\n", otro + b"\n", otro.replace(b"server_tokens off", b"server_tokens on"),
                  b.nuevo.replace(b.crudo.encode(), b"TOKEN-NUEVO", 1)):
        b.vivo.write_bytes(texto)
        dicho = b.llama("--deshace", "--escribe", rc=2)
        assert "ha cambiado después de instalarlo" in dicho and "TOKEN-NUEVO" not in dicho
        assert b.vivo.read_bytes() == texto and b.llamadas == []


def test_deshacer_sin_copia_o_con_la_copia_estropeada(b):
    assert "No hay ninguna copia" in b.llama("--deshace", "--escribe", rc=2)
    b.llama("--escribe")
    copia, = b.copias.glob("*.conf")
    for roto in (b.viejo.encode()[:-1], b.viejo.encode() + b"\n", b""):
        copia.write_bytes(roto)
        assert "no es la que se guardó" in b.llama("--deshace", "--escribe", rc=2) and b.vivo.read_bytes() == b.nuevo
    copia.unlink()
    assert "falta" in b.llama("--deshace", "--escribe", rc=2) and b.vivo.read_bytes() == b.nuevo


# ------------------------------------------------------------------------------------------------ el token cambia despues
CAMBIA = REPO.replace("proxy_read_timeout 30s", "proxy_read_timeout 45s")
OTROS_RELEASES = {
    "añade": REPO.replace("    server_tokens off;", "    server_tokens off;\n    gzip_static on;"), "cambia": CAMBIA,
    "quita": REPO.replace("    ssl_session_tickets off;\n", ""), "quita un sitio con token": SIN_STATIC,
}


def _con_el_de_hoy(b, texto):
    """`texto`, con el token de hoy en las cabeceras que lo llevaban; un comentario de alguien se queda como estaba."""
    for crudo, _ in b.gastados:
        texto = texto.replace(f"X-Internal-Token {crudo};", f"X-Internal-Token {b.crudo};")
    return texto.encode()


def _la_pagina_contesta(b):
    for ruta in RUTAS[::2]:
        assert (b.pide(ruta, None)[0], b.pide(ruta)[0]) == (401, 200), ruta


CITA = "La copia cita un token de antes en un comentario, línea "


def test_deshacer_dice_en_que_linea_hay_un_comentario_con_un_token_de_antes(b):
    """El valor no lo dice (lo miran `llama` y `guion`). El de hoy no es de antes, aunque un comentario lo repita."""
    def suyas(texto):
        return ", ".join(str(n) for n, x in enumerate(texto.splitlines(), 1) if x.startswith(("# apunte: el token es", "# y otro ")))
    b.llama("--escribe")
    assert CITA not in b.llama("--deshace")
    b.cambia_token()
    dice = f"{CITA}{suyas(b.viejo)}: vuelve tal cual, con él escrito.\n"
    assert suyas(b.viejo).count(",") == 1 and dice in b.llama("--deshace") and dice in b.llama("--deshace", "--escribe")
    assert dice in b.llama("--deshace")  # ya devuelta, tambien
    # la copia siguiente lleva el segundo token en la cabecera y el primero en el comentario: lo sabe por la primera copia
    b.release(CAMBIA, "b" * 40)
    assert CITA not in b.llama("--escribe")
    b.cambia_token()
    assert dice in b.llama("--deshace")
    # y sin comentarios que lo citen, no dice nada
    b.vivo.write_bytes(b.nuevo.replace(b.gastados[-1][0].encode(), b.crudo.encode()))
    b.release(REPO, "c" * 40)
    b.llama("--escribe")
    b.cambia_token()
    dicho = b.llama("--deshace")
    assert "cambió después de instalarlo" in dicho and CITA not in dicho


def test_tambien_lo_dice_cuando_no_sabe_volver(b):
    """La orden que da entonces deja la copia, con su comentario."""
    b.llama("--escribe")
    b.cambia_token()
    shutil.rmtree(b.plantilla.parents[2])
    b.release(CAMBIA, "b" * 40)
    dicho = b.llama("--deshace", rc=2)
    assert "Para dejar la copia con el token de hoy" in dicho and CITA in dicho


@pytest.mark.parametrize("veces", [0, 1, 3])
@pytest.mark.parametrize("cual", OTROS_RELEASES)
def test_con_el_token_cambiado_el_verbo_sigue_conociendo_su_fichero(b, cual, veces):
    """`guion` y `llama` miran que ni el token de hoy ni los de antes salgan por ningun lado."""
    b.llama("--escribe")
    for _ in range(veces):
        b.cambia_token()
    if not veces:
        b.gastados.append((b.crudo, b.token))
        b.crudo = f'"{b.token}"' if b.crudo[0] != '"' else b.crudo
    b.release(REPO)
    puesto = b.nuevo
    assert b.vivo.read_bytes() == puesto and b.vivo.stat().st_mode & 0o7777 == 0o640
    _la_pagina_contesta(b)
    foto = b.foto()
    assert "ya es el del release" in b.llama() and "ya es el del release" in b.llama("--escribe") and b.foto() == foto
    # volver, y volver a volver
    dicho = b.llama("--deshace")
    assert b.foto() == foto and ("cambió después de instalarlo" in dicho) == bool(veces)
    b.llama("--deshace", "--escribe")
    assert b.vivo.read_bytes() == _con_el_de_hoy(b, b.viejo) and b.recargas == 1
    _la_pagina_contesta(b)
    assert "ya es el de antes" in b.llama("--deshace", "--escribe") and b.recargas == 0
    # de lo devuelto, al otro release; y con el token cambiado otra vez, vuelta al primero
    b.release(OTROS_RELEASES[cual], "b" * 40)
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo != puesto
    _la_pagina_contesta(b)
    if veces:
        b.cambia_token()
    b.release(REPO)
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo
    b.llama("--deshace", "--escribe")
    b.release(OTROS_RELEASES[cual], "b" * 40)
    assert b.vivo.read_bytes() == b.nuevo
    _la_pagina_contesta(b)
    _sin_restos(b)


@pytest.mark.parametrize("cual", TOKENS)
def test_el_token_nuevo_puede_ser_cualquiera(pon, cual):
    """El guion lo escribe como lo lee nginx, y el verbo lo lleva de un release a otro y a la copia."""
    b = pon()
    b.llama("--escribe")
    valor = TOKENS[cual][1]
    b.cambia_token(token=('"' + valor.replace("\\", "\\\\").replace('"', '\\"') + '"', valor))
    b.release(CAMBIA, "b" * 40)
    _la_pagina_contesta(b)
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo
    b.llama("--deshace", "--escribe")
    b.release(REPO, "c" * 40)
    assert b.vivo.read_bytes() == b.nuevo
    _la_pagina_contesta(b)


def test_un_cambio_a_mano_encima_del_token_nuevo_se_sigue_viendo(b):
    b.llama("--escribe")
    b.cambia_token()
    b.release(CAMBIA, "b" * 40)
    puesto = b.vivo.read_bytes()
    for texto in (puesto + b"\n", puesto + b"# nota\n", puesto.replace(b"server_tokens off;", b"server_tokens on;"), puesto.replace(b"\n    listen", b"\n   listen", 1),
                  puesto.replace(b.crudo.encode(), b"OTRO", 1)):
        assert texto != puesto
        b.vivo.write_bytes(texto)
        for orden in ((), ("--escribe",), ("--deshace",), ("--deshace", "--escribe")):
            b.llama(*orden, rc=2)
            assert b.vivo.read_bytes() == texto and b.llamadas == []
    b.vivo.write_bytes(puesto)
    b.llama("--escribe")


@pytest.mark.parametrize("cual", ["el release ya no esta", "dos valores en la copia", "el token tambien en otra cabecera"])
def test_si_no_se_sabe_volver_con_el_token_de_hoy_se_dice_la_orden_que_lo_arregla(b, cual):
    if cual == "dos valores en la copia":
        b.vivo.write_bytes(b.viejo.replace(b.crudo, "OTRO", 1).encode())  # una location que ya no contestaba
    elif cual == "el token tambien en otra cabecera":
        b.vivo.write_bytes(b.viejo.replace("    server_tokens off;", f"    server_tokens off;\n    proxy_set_header X-Mia {b.crudo};").encode())
    if cual != "el release ya no esta":  # el verbo no lo instala encima: es la copia de una corrida de antes, con su apunte
        copia = b.vivo.read_bytes()
        b.vivo.write_bytes(b.viejo.encode())
        b.llama("--escribe")
        apunte, = b.copias.glob("*.json")
        apunte.with_suffix(".conf").write_bytes(copia)
        apunte.write_text(json.dumps(json.loads(apunte.read_text()) | {"antes": hashlib.sha256(copia).hexdigest()}))
        b.cambia_token()
    else:
        copia = b.viejo.encode()
        b.llama("--escribe")
        b.cambia_token()
        shutil.rmtree(b.plantilla.parents[2])
        b.release(CAMBIA, "b" * 40)
    puesto = b.vivo.read_bytes()
    dicho = b.llama("--deshace", "--escribe", rc=2)
    assert b.vivo.read_bytes() == puesto and b.llamadas == []
    assert ("no es el de ningún release" if cual == "el release ya no esta" else "no se sabe ponerlo en ella") in dicho
    # la orden que dice, tal cual
    orden = re.search(r"token de hoy:\n(  install .*)\n    bash (\S+) (--solo-nginx)$", dicho, re.M)
    assert orden[1] == f"  install -o root -g root -m 0640 {next(b.copias.glob('*.conf'))} {b.vivo} &&"
    assert orden[2] == f"{b.raiz}/opt/coinalyze/current/scripts/configure_secrets.sh"
    b.vivo.write_bytes(copia)
    b.guion(orden[3])
    if cual == "el release ya no esta":
        assert b.vivo.read_bytes() == _con_el_de_hoy(b, b.viejo)
    _la_pagina_contesta(b)


def test_deshacer_a_medias_con_el_token_cambiado(b):
    """Muerto con la copia ya puesta: las dos ordenes que dice la siguiente valen, y el token es el de hoy."""
    b.llama("--escribe")
    b.cambia_token()
    b.release(CAMBIA, "b" * 40)
    puesto = b.vivo.read_bytes()
    for acaba in (("--deshace", "--escribe"), ("--escribe",)):
        b.vivo.write_bytes(puesto)
        _hasta(b, ("--deshace", "--escribe"), True, True)
        assert b.vivo.read_bytes() == _con_el_de_hoy(b, b.viejo) and "el que ella puso, entero" in b.llama()
        b.llama(*acaba)
        assert b.vivo.read_bytes() == (_con_el_de_hoy(b, b.viejo) if len(acaba) == 2 else b.nuevo) and b.recargas == 1
        _la_pagina_contesta(b)
        _sin_restos(b)


def test_el_guion_muerto_en_cualquier_paso(b):
    """--solo-nginx hace en nginx lo mismo que el guion entero. Muerto en cada paso, de golpe o por las buenas: el fichero es el de
    antes o el nuevo, enteros; nada que lea otro (lo mira `guion`), nada a medias si se lo pidieron, y la siguiente acaba."""
    b.llama("--escribe")
    antes = b.vivo.read_bytes()
    b.pon_en_el_entorno()
    b.release(REPO)
    b.guion("--solo-nginx")
    pasos, vistos = len(b.pasos), set()
    assert b.vivo.read_bytes() == b.nuevo and any(x.startswith("mv ") for x in b.pasos)
    assert (b.tmp / "duenos").read_text() == f"chown root:root {b.sitios}/.coinalyze.secretos\n"
    for senal, cuando in (("KILL", "antes"), ("KILL", "despues"), ("TERM", "antes"), ("TERM@", "despues"), ("HUP@", "antes"),
                          ("INT@", "despues")):
        for corte in range(1, pasos + 1, 3 if senal == "TERM" else 1):
            b.vivo.write_bytes(antes)
            b.vivo.chmod(0o644)
            b.guion("--solo-nginx", rc=None, corte=corte, senal=senal, cuando=cuando)
            # Espera a nginx mirando cada 0,2 s: con la maquina cargada, la vuelta de arriba da mas pasos que esta y el corte no llega.
            assert b.rc or senal != "KILL" or len(b.pasos) < corte, b.pasos[-1]
            hay = b.vivo.read_bytes()
            assert hay in (antes, b.nuevo) and b.vivo.stat().st_mode & 0o7777 == (0o640 if hay == b.nuevo else 0o644)
            restos = [f for f in b.sitios.iterdir() if f != b.vivo]
            assert not restos or senal == "KILL" and [f.name for f in restos] == [".coinalyze.secretos"], (senal, b.pasos[-1])
            vistos |= {(hay == b.nuevo, bool(restos))}
    assert vistos == {(False, False), (False, True), (True, False)}
    b.guion("--solo-nginx")
    assert [f.name for f in b.sitios.iterdir()] == ["coinalyze"] and b.vivo.read_bytes() == b.nuevo
    _la_pagina_contesta(b)


def test_un_release_que_se_poda_mientras_se_mira(b):
    """Entre mirar que esta y leerlo, un despliegue lo quita: es uno menos, no un fallo."""
    b.llama("--escribe")
    b.release(CAMBIA, "b" * 40)
    b.llama("--escribe")
    podado = b.raiz / "opt/coinalyze/releases" / ("abc123de" * 5) / "deploy/nginx/coinalyze.conf"
    poda = f"""
import os as _o
_r = _o.path.realpath
def _podado(ruta, *a, **k):
    sale = _r(ruta, *a, **k)
    if ruta == {str(podado)!r}: _o.unlink(ruta)
    return sale
_o.path.realpath = _podado
"""
    assert podado.exists()
    dicho = b.llama(preludio=poda)
    assert "ya es el del release" in dicho and "fallo sin prever" not in dicho and not podado.exists()


def test_el_fichero_que_desaparece_mientras_se_mira(b):
    for ruta, cual in ((b.vivo, "vivo"), (b.plantilla, "del release")):
        dicho = b.llama("--escribe", rc=1, preludio=f"import os as _o\n_o.unlink({str(ruta)!r})\n")
        assert f"El fichero {cual} ha desaparecido" in dicho and "fallo sin prever" not in dicho
        ruta.write_bytes(b.viejo.encode())
        ruta.chmod(0o640)


# ------------------------------------------------------------------------------------------------ disco lleno y muerte a mitad
PRELUDIO = r"""
import os as _o, subprocess as _s, signal as _g
_n = 0
def _pon(m, nombre, de_disco):
    f = getattr(m, nombre)
    def g(*a, **k):
        global _n
        if nombre == "write" and a[0] <= 2 or nombre == "open" and not a[1] & _o.O_CREAT: return f(*a, **k)
        _n += 1
        if _MODO == "mata" and _n == _CORTE: _o.kill(_o.getpid(), _g.SIGKILL)
        if _MODO == "lleno" and de_disco and _n >= _CORTE: raise OSError(28, "No space left on device")
        r = f(*a, **k)
        if _MODO == "mata a medias" and nombre == "write" and _n >= _CORTE: _o.kill(_o.getpid(), _g.SIGKILL)
        return r
    setattr(m, nombre, g)
for _x, _d in (("open", 1), ("write", 1), ("fsync", 1), ("link", 1), ("replace", 0), ("unlink", 0), ("fchmod", 0)): _pon(_o, _x, _d)
_pon(_s, "run", 0)
"""


def _preludio(modo: str, corte: int) -> str:
    return f"_MODO, _CORTE = {modo!r}, {corte}\n{PRELUDIO}"


def _barre(pon, modo, prepara, orden, sigue):
    """La misma corrida cortada en su operacion 1, 2, 3... hasta que ninguna la corta."""
    b, corte, cortadas = pon(), 0, 0
    while True:
        corte += 1
        assert corte < 120
        for f in [*b.copias.glob("*"), *b.sitios.glob(".*")]:
            f.unlink()
        b.vivo.write_bytes(b.viejo.encode())
        prepara(b)
        antes, permisos = b.vivo.read_bytes(), b.vivo.stat().st_mode & 0o7777
        b.llama(*orden, rc=None, preludio=_preludio(modo, corte))
        assert b.vivo.read_bytes() in (b.viejo.encode(), b.nuevo) and b.vivo.stat().st_mode & 0o7777 in (0o640, permisos), corte
        cortadas += b.rc != 0
        if not sigue(b, corte, antes):
            return cortadas


@pytest.mark.parametrize("orden", [("--escribe",), ("--deshace", "--escribe")], ids=["escribe", "deshace"])
@pytest.mark.parametrize("acaba", [("--escribe",), ("--deshace", "--escribe")], ids=["y acaba", "y vuelve"])
def test_muerto_en_cualquier_punto_el_fichero_esta_entero_y_la_siguiente_lo_dice(pon, orden, acaba):
    vistos = set()

    def sigue(b, corte, antes):
        if b.rc == 0:
            return False
        assert b.rc == 137, b.dicho
        foto, marcada, cambiado = b.foto(), _marcada(b), b.vivo.read_bytes() != antes
        dicho = b.llama(*(x for x in orden if x == "--deshace"), rc=None)
        assert b.foto() == foto
        assert ("se cortó a medias" in dicho) == marcada and marcada >= cambiado
        if marcada:
            assert ("el que ella puso, entero" if cambiado else "el de ANTES de ella, entero") in dicho
            assert "--deshace --escribe" in dicho
        vistos.add((marcada, cambiado))
        sin_copia = acaba[0] == "--deshace" and not list(b.copias.glob("*.json"))
        b.llama(*acaba, rc=2 if sin_copia else 0)
        if not sin_copia:
            assert b.vivo.read_bytes() == (b.nuevo if acaba == ("--escribe",) else b.viejo.encode()), corte
            assert not _marcada(b)
            if marcada:
                assert b.recargas == 1, corte  # lo que hay en el disco queda cargado de verdad
        return True

    cortadas = _barre(pon, "mata", (lambda b: b.llama("--escribe")) if orden[0] == "--deshace" else (lambda b: None), orden, sigue)
    assert cortadas > 12 and vistos == {(False, False), (True, False), (True, True)}


def test_muerto_al_volver_de_un_nginx_t_en_rojo(pon):
    rota = REPO.replace("    client_max_body_size 16k;", '    client_max_body_size 16k;\n    directiva_rota "a";')

    def sigue(b, corte, antes):
        if b.rc == 3:
            assert b.vivo.read_bytes() == b.viejo.encode()
            return False
        assert b.rc == 137, b.dicho
        if list(b.copias.glob("*.json")):
            b.llama("--deshace", "--escribe")
            assert b.vivo.read_bytes() == b.viejo.encode()
            assert not _marcada(b)
        return True
    assert _barre(pon, "mata", lambda b: b.release(rota), ("--escribe",), sigue) > 12


@pytest.mark.parametrize("orden", [("--escribe",), ("--deshace", "--escribe")], ids=["escribe", "deshace"])
def test_el_disco_lleno_en_cualquier_punto(pon, orden):
    def sigue(b, corte, antes):
        if b.rc == 0:
            return False
        assert b.rc in (1, 3), b.dicho
        assert b.vivo.read_bytes() == antes, corte
        assert ("No se ha cambiado nada: No space left on device." in b.dicho) == (b.rc == 1), b.dicho
        _sin_restos(b)
        if orden == ("--escribe",) and b.rc == 1:
            assert list(b.copias.iterdir()) == []
        return True
    assert _barre(pon, "lleno", (lambda b: b.llama("--escribe")) if orden[0] == "--deshace" else (lambda b: None), orden, sigue) > 5


def test_volver_no_pide_sitio_en_el_disco(pon):
    """El disco se llena justo despues de apuntar el cambio, y nginx no recarga: volver es cambiar un nombre."""
    def sigue(b, corte, antes):
        assert b.rc in (1, 3) and b.vivo.read_bytes() == b.viejo.encode(), b.dicho
        _sin_restos(b)
        return b.rc == 1
    assert _barre(pon, "lleno", lambda b: (b.averias / "recarga").write_text("x\n"), ("--escribe",), sigue) > 5


def test_el_disco_que_se_llena_a_mitad_de_un_fichero(b):
    """Sin parches: el sistema corta la escritura en un tamaño menor que el fichero (y mayor que el registro)."""
    tope = len(b.viejo.encode()) - 100

    def antes():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (tope, tope))
    foto = b.foto()
    assert "No se ha cambiado nada" in b.llama("--escribe", rc=1, antes=antes)
    assert b.vivo.read_bytes() == b.viejo.encode() and list(b.copias.iterdir()) == [] and b.foto().keys() - foto.keys() == {"var/lib/coin-op-nginx"}
    _sin_restos(b)


# ------------------------------------------------------------------------------------------------ quien mira se va
def test_la_salida_cerrada_no_para_el_cambio(b):
    def antes():
        lee, escribe = os.pipe()
        os.close(lee)
        os.dup2(escribe, 1)
    b.llama("--escribe", antes=antes)
    assert b.vivo.read_bytes() == b.nuevo
    _sin_restos(b)


def test_un_cuelgue_de_la_sesion_o_un_ctrl_c_no_lo_dejan_a_medias(b):
    (b.averias / "senales").write_text("x\n")
    dicho = b.llama("--escribe")
    assert "Hecho" in dicho and b.vivo.read_bytes() == b.nuevo and b.recargas == 1 and not (b.averias / "senales").read_text()
    _sin_restos(b)


# {modo del vivo: el que queda}. Un bit de mas a cada lado del 0640, el de hoy en la maquina y los mas cerrados.
MODOS = {0o644: 0o640, 0o640: 0o640, 0o641: 0o640, 0o650: 0o640, 0o660: 0o640, 0o740: 0o640, 0o600: 0o600, 0o604: 0o600, 0o440: 0o440,
         0o2640: 0o640, 0o666: 0o640}


def _modos(b):
    return {f.stat().st_mode & 0o7777 for f in [b.vivo, *b.sitios.iterdir()]}


def test_un_vivo_que_leen_otros_se_dice_y_se_cierra(b):
    """Tambien si el contenido no cambia, y tambien al deshacer: el modo ancho de antes no vuelve."""
    for modo, queda in MODOS.items():
        sobra = modo != queda
        b.vivo.chmod(0o600)
        b.vivo.write_bytes(b.viejo.encode())
        b.vivo.chmod(modo)
        for orden in ((), ("--deshace",)):
            dicho = b.llama(*orden, rc=None)
            assert (f"es {modo:04o} de " in dicho) == sobra and b.vivo.stat().st_mode & 0o7777 == modo, oct(modo)
            assert ("lo puede leer cualquier usuario" in dicho) == bool(modo & 4), dicho
        assert (f"su modo queda {queda:04o}" in b.llama("--escribe")) == sobra
        assert b.vivo.read_bytes() == b.nuevo and _modos(b) == {queda}
        for orden in (("--escribe",), ("--deshace", "--escribe"), ("--deshace", "--escribe")):  # igual; vuelve; igual
            b.vivo.chmod(modo)
            recargas = 1 if orden[0] == "--deshace" and b.vivo.read_bytes() == b.nuevo else 0
            assert (f"su modo queda {queda:04o}" in b.llama(*orden)) == sobra
            assert _modos(b) == {queda} and b.recargas == recargas
        assert b.vivo.read_bytes() == b.viejo.encode() and {f.stat().st_mode & 0o7777 for f in b.copias.iterdir()} == {0o600}


def test_un_rc_2_dice_el_modo_y_la_orden_que_lo_cierra(b):
    """El vivo se queda como estaba: no se promete que se vaya a cerrar, y la orden que se dice lo cierra."""
    raro = b.viejo.encode() + b"gzip_static on;\n"
    for modo, queda in MODOS.items():
        b.vivo.chmod(0o600)
        b.vivo.write_bytes(raro)
        for orden in ((), ("--escribe",)):
            b.vivo.chmod(modo)
            dicho = b.llama(*orden, rc=2)
            assert f"{modo:04o} de {os.getuid()}:{os.getgid()}" in dicho and "Con --escribe queda" not in dicho
            assert ("cualquier usuario" in dicho) == bool(modo & 4) and b.vivo.stat().st_mode & 0o7777 == modo and b.vivo.read_bytes() == raro
            cierra = re.search(rf"^Para cerrarlo: chown root:root {b.vivo} && chmod (\d{{4}}) {b.vivo}$", dicho, re.M)
            assert (cierra and int(cierra[1], 8)) == (queda if modo != queda else None), dicho
    # tambien si no se llega a leer nada: la carpeta de las copias abierta, o un release sin el fichero
    b.vivo.chmod(0o644)
    b.copias.chmod(0o755)
    assert "Para cerrarlo: " in b.llama(rc=2)
    b.copias.chmod(0o700)
    b.plantilla.unlink()
    assert "Para cerrarlo: " in b.llama(rc=2)


def test_cerrar_es_tambien_dejarlo_de_root(b):
    """Quien prueba no es root: se le hace creer que el vivo es de www-data hasta que alguien le ponga el dueño bueno."""
    preludio = f"""
import os as _o
_stat, _suyo, _de = _o.stat, _o.fchown, [33, 33]
def _s(ruta, *a, **k):
    e = _stat(ruta, *a, **k)
    if ruta != {str(b.vivo)!r}: return e
    class E: st_mode, st_uid, st_gid = e.st_mode, *_de
    return E
def _f(fd, uid, gid):
    if _o.path.samestat(_o.fstat(fd), _stat({str(b.vivo)!r})): _de[:] = uid, gid
    return _suyo(fd, uid, gid)
_o.stat, _o.fchown = _s, _f
import atexit as _a
_a.register(lambda: open({str(b.tmp / "de")!r}, "w").write(str(_de)))
"""
    b.vivo.write_bytes(b.nuevo)
    dicho = b.llama("--escribe", preludio=preludio)
    assert "es 0640 de 33:33" in dicho and "ya solo lo lee root" in dicho and (b.tmp / "de").read_text() == str([os.getuid(), os.getgid()])


def test_al_deshacer_el_error_de_nginx_no_dice_un_valor_de_la_copia(b):
    """La copia lleva lo de un release que ya no esta: nada de lo suyo se puede comparar, y nginx lo cita sin comillas."""
    b.release(REPO.replace("    server_tokens off;", "    server_tokens off;\n    limit_rate 7m;"), "b" * 40)
    b.llama("--escribe")
    shutil.rmtree(b.plantilla.parents[2])
    b.release(REPO, "c" * 40)
    b.llama("--escribe")
    (b.averias / "dice").write_text(f"nginx: [emerg] 7m is not 17m in {b.vivo}:36\n")
    dicho = b.llama("--deshace", "--escribe", rc=3)
    assert f"*** is not 17m in {b.vivo}:36" in dicho and b.vivo.read_bytes() == b.nuevo


@pytest.mark.parametrize("averia", ["recarga", "nginx -t"])
def test_lo_que_vuelve_por_un_fallo_vuelve_cerrado(b, averia):
    b.vivo.chmod(0o644)
    if averia == "recarga":
        (b.averias / "recarga").write_text("x\n")
    else:
        b.release(REPO.replace("    client_max_body_size 16k;", '    client_max_body_size 16k;\n    directiva_rota "a";'))
    b.llama("--escribe", rc=3)
    assert b.vivo.read_bytes() == b.viejo.encode() and _modos(b) == {0o640}


def test_muerto_en_cualquier_punto_no_queda_nada_que_lea_otro(pon):
    """`llama` ya mira que ningun fichero legible por otros lleve el token; el vivo ancho solo lo es hasta que se empieza."""
    def sigue(b, corte, antes):
        anchos = [f for f in [*b.sitios.iterdir(), *b.copias.iterdir()] if f.stat().st_mode & 0o7137]
        assert not anchos or anchos == [b.vivo] and [*b.copias.iterdir()] == [] and _modos(b) == {0o644}, (corte, anchos)
        return b.rc != 0
    assert _barre(pon, "mata", lambda b: b.vivo.chmod(0o644), ("--escribe",), sigue) > 12


def test_el_despliegue_o_otra_corrida_en_marcha(b):
    cerrojo = b.raiz / "run/lock/deploy-coinalyze.lock"
    cerrojo.touch()
    with cerrojo.open() as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert "Despliegue en curso" in b.llama("--escribe", rc=1) and b.vivo.read_bytes() == b.viejo.encode()
        b.llama()  # mirar si se puede
    b.copias.mkdir(mode=0o700)
    fd = os.open(b.copias, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for args in ((), ("--escribe",)):
            assert "Otra corrida en marcha" in b.llama(*args, rc=1)
    finally:
        os.close(fd)
    assert b.vivo.read_bytes() == b.viejo.encode() and b.llamadas == []


def test_la_marca_no_lleva_valores_y_una_marca_rota_no_estorba(b):
    (b.averias / "recarga").write_text("x\nx\n")
    b.llama("--escribe", rc=4)
    marca = b.copias / "en-curso.json"
    assert set(json.loads(marca.read_text())) == {"copia", "antes", "nuevo", "hora"} and b.token not in marca.read_text()
    marca.write_text('{"copia":')
    assert "se cortó" not in b.llama()
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo
    _sin_restos(b)



# ------------------------------------------------------------------------------------------------ el libro vivo (NGX-T)
# Lo que 140 tiene puesto a mano desde noviembre, letra por letra; el token, inventado.
BLOQUE_140 = f"""    location = /api/libro/vivo {{
        limit_conn coinalyze_sse 4;
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host 127.0.0.1;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Internal-Token {HUECO};
        proxy_read_timeout 3600s;
    }}
"""
# La pagina del release de 19ca909a; sin /static/ es la que hubo hasta el (60709d1d).
P_19CA = (Path(__file__).parent / "fixtures/nginx-19ca909a.conf").read_text(encoding="utf-8")
P_6070 = re.sub(r"    # L76-A: .*?\n    \}\n\n", "", P_19CA, count=1, flags=re.S)
PAGINAS = {"19ca909a": P_19CA, "60709d1d": P_6070}


def _la_de_140(b, pagina="60709d1d", al_final=False, bloque=BLOQUE_140) -> str:
    """El vivo de 140: la pagina de un release y el bloque a mano, con el token de la maquina."""
    antes, marca, resto = PAGINAS[pagina].rpartition("}\n" if al_final else "    # /flujo es la unica")
    assert marca
    texto = f"{antes}\n{bloque}{marca}{resto}" if al_final else f"{antes}{bloque}\n{marca}{resto}"
    b.vivo.write_text(b.adapta(texto).replace(HUECO, b.crudo))
    return b.vivo.read_text()


@pytest.mark.parametrize("al_final", [False, True], ids=["tras el stream", "al final"])
@pytest.mark.parametrize("pagina", PAGINAS)
def test_la_pagina_de_140_con_el_bloque_a_mano_se_cierra(b, pagina, al_final):
    vivo = _la_de_140(b, pagina, al_final)
    # con la pagina de antes se paraba, y con razon: el release no traia el bloque
    b.release(P_19CA, "1" * 40)
    dicho = b.llama("--escribe", rc=2)
    linea = vivo.split("\n").index("    location = /api/libro/vivo {") + 1
    assert f"línea {linea}: location" in dicho and b.vivo.read_text() == vivo
    # con la de ahora dice que cambia
    b.release(REPO, "2" * 40)
    foto, dicho = b.foto(), b.llama()
    assert b.foto() == foto and "No se ha escrito nada" in dicho and "+    # NGX-T: el libro vivo es un websocket." in dicho
    faltaba = pagina == "60709d1d"
    assert ("+    location /static/ {" in dicho) == faltaba
    assert f"Usos de API_INTERNAL_TOKEN: {5 - faltaba} antes, 5 después" in dicho and "location = /api/libro/vivo:" not in dicho
    if not al_final:  # en su sitio: ni una linea se quita
        assert not [x for x in dicho.split("\n") if x.startswith("-") and x != "--- vivo"]
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo and b.vivo.stat().st_mode & 0o7777 == 0o640 and b.recargas == 1
    nuevo = b.vivo.read_text()
    assert f"X-Internal-Token {b.crudo};" in nuevo[nuevo.index("= /api/libro/vivo {"):nuevo.index("# /flujo es")]
    for ruta in ("/api/libro/vivo", *RUTAS):
        assert b.pide(ruta, None)[0] == 401
        codigo, cab = b.pide(ruta)
        assert codigo == 200 and set(cab) >= SIETE, ruta
    _sin_restos(b)
    assert "ya es el del release" in b.llama("--escribe") and b.llamadas == []  # repetido
    b.llama("--deshace", "--escribe")
    assert b.vivo.read_text() == vivo


FIN_DEL_BLOQUE = "        proxy_read_timeout 3600s;\n    }\n\n    #"
OTRA_MANO = {
    "otro bloque": ("    location / {", "    location = /api/otra/viva {\n        return 404;\n    }\n\n    location / {", "location"),
    "el bloque dos veces": ("    location / {", BLOQUE_140 + "\n    location / {", "location"),
    "una linea de mas en el": (FIN_DEL_BLOQUE, "        proxy_send_timeout 9s;\n" + FIN_DEL_BLOQUE, "proxy_send_timeout"),
    "un segundo mas en el": (FIN_DEL_BLOQUE, FIN_DEL_BLOQUE.replace("3600", "3601"), "proxy_read_timeout"),
    "cinco en vez de cuatro": ("/api/libro/vivo {\n        limit_conn coinalyze_sse 4;",
                               "/api/libro/vivo {\n        limit_conn coinalyze_sse 5;", "limit_conn"),
}


@pytest.mark.parametrize("cual", OTRA_MANO)
def test_otra_mano_encima_del_bloque_sigue_parando(b, cual):
    vivo, (a, c, nombre) = _la_de_140(b), OTRA_MANO[cual]
    assert vivo.count(a) == 1
    vivo = vivo.replace(a, c.replace(HUECO, b.crudo).replace(":8000", f":{b.api}"))
    b.vivo.write_text(vivo)
    for args in ((), ("--escribe",)):
        dicho = b.llama(*args, rc=2)
        assert "directivas que el del release no tiene" in dicho and re.search(rf"^línea \d+: {nombre}$", dicho, re.M), dicho
        assert b.vivo.read_text() == vivo and b.llamadas == []


def test_el_bloque_a_mano_sin_el_token_recibe_el_de_los_demas(b):
    """Falta en el vivo y no en el release: no se pierde ningun cambio, y el bloque queda entero."""
    _la_de_140(b, bloque=re.sub(r".*X-Internal-Token.*\n", "", BLOQUE_140))
    assert "Usos de API_INTERNAL_TOKEN: 3 antes, 5 después" in b.llama()
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo

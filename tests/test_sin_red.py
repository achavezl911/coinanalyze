"""El cierre de la red de tests/red_cerrada/sin_red.py. Las direcciones son de documentacion (192.0.2.0/24, 2001:db8::/32) y los nombres,
.invalid: si el cierre se rompiera, de aqui tampoco saldria nada a ninguna bolsa."""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import httpx
import pytest
import sin_red

TESTS = Path(__file__).resolve().parent
FUERA, NOMBRE = "192.0.2.1", "bolsa.invalid"


def _connect_ex() -> None:
    with socket.socket() as s:
        s.connect_ex((FUERA, 443))


def _udp() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(b"x", (FUERA, 53))


def _seis() -> None:
    with socket.socket(socket.AF_INET6) as s:
        s.connect(("2001:db8::1", 443))


@pytest.mark.parametrize("sale,a_donde", [
    (lambda: socket.create_connection((FUERA, 443), timeout=5), f"{FUERA}:443"),
    (_connect_ex, f"{FUERA}:443"), (_udp, f"{FUERA}:53"), (_seis, "2001:db8::1:443"),
    (lambda: urllib.request.urlopen(f"https://{NOMBRE}/x.zip", timeout=5), f"{NOMBRE}:443"),
    (lambda: httpx.get(f"http://{NOMBRE}:81/", timeout=5), f"{NOMBRE}:81"),
    (lambda: asyncio.run(asyncio.wait_for(asyncio.open_connection(NOMBRE, 9443), 5)), f"{NOMBRE}:9443"),
    (lambda: asyncio.run(asyncio.wait_for(asyncio.open_connection(FUERA, 9443), 5)), f"{FUERA}:9443"),
    (lambda: socket.gethostbyname(NOMBRE), NOMBRE),
], ids=["tcp", "connect_ex", "udp", "ipv6", "urllib", "httpx", "asyncio", "asyncio_ip", "nombre"])
def test_lo_de_fuera_falla_en_el_acto_y_dice_a_donde_y_que_prueba(sale, a_donde, request) -> None:
    with pytest.raises(sin_red.SalidaDeRed) as e:
        sale()
    dicho = sin_red.lo_apuntado()  # se lee aqui: si no, conftest daria por fallida esta prueba
    for x in (a_donde, request.node.name):
        assert x in str(e.value) and x in dicho


@pytest.mark.parametrize("host", ["127.0.0.1", "127.9.9.9", "localhost", "::1"])
def test_un_servidor_de_mentira_en_casa_se_oye(host) -> None:
    with socket.create_server(("::1" if host == "::1" else "" if host[:4] == "127." else "127.0.0.1", 0),
                              family=socket.AF_INET6 if host == "::1" else socket.AF_INET) as s:
        oye = threading.Thread(target=lambda: s.accept()[0].sendall(b"si"))
        oye.start()
        with socket.create_connection((host, s.getsockname()[1]), timeout=5) as c:
            assert c.recv(2) == b"si"
        oye.join()


def test_un_socket_unix_tambien(tmp_path) -> None:
    with socket.socket(socket.AF_UNIX) as s, socket.socket(socket.AF_UNIX) as c:
        s.bind(str(tmp_path / "s"))
        s.listen()
        c.connect(str(tmp_path / "s"))


@pytest.mark.parametrize("codigo,rc", [
    (f"import socket; socket.create_connection(('{FUERA}', 443), 5)", 1),
    (f"import urllib.request as u\ntry: u.urlopen('https://{NOMBRE}/')\nexcept BaseException: pass", 0),
], ids=["lo_cuenta", "se_lo_traga"])
def test_un_hijo_de_python_tampoco_sale(codigo, rc, request, tmp_path) -> None:
    r = subprocess.run([sys.executable, "-c", codigo], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    dicho = sin_red.lo_apuntado()
    assert r.returncode == rc, r.stderr
    assert request.node.name in dicho and (FUERA if rc else NOMBRE) in dicho
    assert ("SalidaDeRed" in r.stderr) is bool(rc)


def test_el_que_se_lo_traga_tambien_falla_y_la_siguiente_no(tmp_path) -> None:
    """Con el conftest de la rama: el codigo que da un corte por normal es justo el que bajo los ficheros sin que nadie lo viera."""
    (tmp_path / "tests").mkdir()
    for f in ("conftest.py", "saltadas.py", "saltadas_lista.py", "borra_base.py"):
        shutil.copy(TESTS / f, tmp_path / "tests" / f)
    shutil.copytree(TESTS / "red_cerrada", tmp_path / "tests/red_cerrada", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "tests/test_x.py").write_text(
        f"import socket\ndef test_calla():\n    try: socket.create_connection(('{FUERA}', 443), 5)\n    except BaseException: pass\n"
        "def test_otra(): pass\n")
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "TEST_DATABASE_URL", "PYTHONPATH", sin_red.APUNTE)
           and not k.startswith("PYTEST_")}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:xdist"], cwd=tmp_path, env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 1 and "2 passed, 1 error" in r.stdout, r.stdout + r.stderr
    assert f"{FUERA}:443" in r.stdout and "test_x.py::test_calla" in r.stdout

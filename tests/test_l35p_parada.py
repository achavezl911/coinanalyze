"""L35-P · la API para entera en 12 s como mucho desde la señal, conteste o no la base.

Un uvicorn de verdad con la orden de la unidad de systemd, contra Postgres a traves de un intermediario que se puede
callar (acepta y no contesta) o frenar (1 s por mensaje).
"""

from __future__ import annotations

import asyncio
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
UNIDAD = (RAIZ / "deploy/systemd/coinalyze-api.service").read_text(encoding="utf-8")
TOPE = 12.0
AVISO = "parada: la base no contesto a tiempo"
TOKEN = "prueba-parada"  # noqa: S105 -- de mentira
MARCADA = "/api/baselines?symbol=BTC"  # una de las rutas cuyo uso se cuenta


class Intermediario:
    """Un puerto TCP delante del socket de Postgres. ``modo``: normal, lento (1 s por mensaje) o mudo."""

    def __init__(self, destino: str) -> None:
        self.destino, self.modo = destino, "normal"
        self.oye = socket.create_server(("127.0.0.1", 0))
        self.puerto = self.oye.getsockname()[1]
        threading.Thread(target=self._acepta, daemon=True).start()

    def _acepta(self) -> None:
        while True:
            try:
                cliente, _ = self.oye.accept()
            except OSError:
                return
            base = socket.socket(socket.AF_UNIX)
            base.connect(self.destino)
            for de, a in ((cliente, base), (base, cliente)):
                threading.Thread(target=self._pasa, args=(de, a, de is base), daemon=True).start()

    def _pasa(self, de: socket.socket, a: socket.socket, vuelta: bool) -> None:
        try:
            while datos := de.recv(65536):
                if self.modo == "lento" and vuelta:
                    time.sleep(1)
                while self.modo == "mudo":
                    time.sleep(0.05)
                a.sendall(datos)
        except OSError:
            pass
        finally:
            for s in (de, a):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


@pytest.fixture
def api(tmp_path):
    """La API arrancada y sana; .modo() calla o frena la base, .para() manda la señal y mide."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    partes = urlsplit(dsn)
    carpeta = parse_qs(partes.query).get("host", [""])[0]
    if not carpeta.startswith("/"):
        pytest.skip("hace falta el socket local de Postgres")
    medio = Intermediario(f"{carpeta}/.s.PGSQL.5432")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    orden = re.search(r"^ExecStart=\S+/uvicorn (.*)$", UNIDAD, re.M).group(1).replace("--port 8000", f"--port {puerto}")
    registro = tmp_path / "api.log"
    with registro.open("w") as salida:
        p = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", *orden.split()], cwd=RAIZ, stdout=salida, stderr=subprocess.STDOUT,
            env={**os.environ, "PG_HOST": "127.0.0.1", "PG_PORT": str(medio.puerto), "PG_DB": partes.path[1:],
                 "PG_USER": "", "PG_SSLMODE": "disable", "API_INTERNAL_TOKEN": TOKEN,
                 "API_INTERNAL_ALLOWED_CIDRS": "127.0.0.1/32", "PYTHONDONTWRITEBYTECODE": "1", "PGUSER": _usuario(dsn)},
        )

    def pide(ruta, timeout=60):
        q = urllib.request.Request(f"http://127.0.0.1:{puerto}{ruta}", headers={"X-Internal-Token": TOKEN})
        with urllib.request.urlopen(q, timeout=timeout) as r:  # noqa: S310 -- local
            return r.status, r.read()

    limite = time.monotonic() + 90
    while True:
        try:
            pide("/api/symbols", 5)
            break
        except OSError:
            if p.poll() is not None or time.monotonic() > limite:
                p.kill()
                pytest.fail(f"la API no arranco (rc {p.poll()}): {registro.read_text()[-2000:]}")
            time.sleep(0.2)

    def para(otra_senal_a_los=None):
        t0 = time.monotonic()
        p.send_signal(signal.SIGTERM)
        if otra_senal_a_los:
            time.sleep(otra_senal_a_los)
            p.send_signal(signal.SIGTERM)
        try:
            p.wait(25)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            pytest.fail("seguia viva a los 25 s: systemd la mata a los 20")
        return time.monotonic() - t0, registro.read_text()

    yield SimpleNamespace(pide=pide, para=para, proceso=p, medio=medio, dsn=dsn)
    if p.poll() is None:
        p.kill()
        p.wait()
    medio.modo = "normal"  # mudo, sus hilos guardaban abiertas las sesiones de Postgres hasta el final del proceso
    medio.oye.close()
    asyncio.run(_sin_latido_de_la_api(dsn))


async def _sin_latido_de_la_api(dsn: str) -> None:
    """La API de verdad late en la base de las pruebas: su fila no se queda para la que venga despues en este proceso
    (tests/test_l5b_latido_parcial.py cuenta las filas de pipeline_heartbeat)."""
    c = await asyncpg.connect(dsn)
    try:
        await c.execute("DELETE FROM pipeline_heartbeat WHERE service = 'api'")
    finally:
        await c.close()


def _usuario(dsn: str) -> str:
    async def pregunta():
        c = await asyncpg.connect(dsn)
        try:
            return await c.fetchval("SELECT current_user")
        finally:
            await c.close()
    return asyncio.run(pregunta())


def consulta(dsn, sql):
    async def corre():
        c = await asyncpg.connect(dsn)
        try:
            return await c.fetchval(sql)
        finally:
            await c.close()
    return asyncio.run(corre())


def en_vuelo(api, ruta):
    """Una peticion lanzada en otro hilo; su resultado o su error quedan en la lista."""
    fin = []

    def corre():
        try:
            fin.append(api.pide(ruta)[0])
        except OSError as exc:
            fin.append(type(exc).__name__)
    hilo = threading.Thread(target=corre, daemon=True)
    hilo.start()
    time.sleep(1)  # ya esta dentro, esperando a la base
    assert not fin, "tenia que seguir en vuelo"
    return hilo, fin


LLAMADAS = "SELECT COALESCE(sum(llamadas), 0)::int FROM rutas_marcadas_uso"


def test_una_parada_normal_cierra_sola_y_guarda_el_contador(api) -> None:
    antes = consulta(api.dsn, LLAMADAS)
    api.pide(MARCADA)
    tardo, registro = api.para()
    assert tardo < 5 and AVISO not in registro and "Application shutdown complete" in registro
    assert api.proceso.returncode == -signal.SIGTERM, "la salida de siempre"
    assert consulta(api.dsn, LLAMADAS) == antes + 1


def test_con_la_base_muda(api) -> None:
    api.pide(MARCADA)  # hay un volcado que hacer, y no se va a poder
    api.medio.modo = "mudo"
    tardo, registro = api.para()
    assert tardo <= TOPE, f"{tardo:.1f} s"
    assert registro.count(AVISO) == 1 and "Traceback" not in registro
    assert api.proceso.returncode == -signal.SIGTERM


def test_con_la_base_lenta(api) -> None:
    antes = consulta(api.dsn, LLAMADAS)
    api.pide(MARCADA)
    api.medio.modo = "lento"
    tardo, registro = api.para()
    assert tardo <= TOPE, f"{tardo:.1f} s"
    assert "Traceback" not in registro
    assert consulta(api.dsn, LLAMADAS) == antes + 1, "a 1 s por mensaje el volcado cabe y se guarda"


def test_con_la_base_muda_y_un_cliente_a_media_peticion(api) -> None:
    api.medio.modo = "mudo"
    hilo, fin = en_vuelo(api, MARCADA)
    tardo, registro = api.para()
    assert tardo <= TOPE, f"{tardo:.1f} s: los 10 s de la peticion van dentro del tope"
    assert registro.count(AVISO) == 1
    hilo.join(5)
    assert fin and fin != [200], "sin datos no hay respuesta buena"


def test_la_peticion_en_vuelo_acaba_antes_de_parar(api) -> None:
    async def con_la_tabla_cerrada():
        c = await asyncpg.connect(api.dsn)
        try:
            async with c.transaction():
                await c.execute("LOCK TABLE ohlcv IN ACCESS EXCLUSIVE MODE")
                hilo, fin = await asyncio.to_thread(en_vuelo, api, "/api/ohlcv?symbol=BTC")
                parada = asyncio.create_task(asyncio.to_thread(api.para))
                await asyncio.sleep(1)
                assert not fin
        finally:
            await c.close()
        tardo, registro = await parada
        await asyncio.to_thread(hilo.join, 5)
        return tardo, registro, fin
    tardo, registro, fin = asyncio.run(con_la_tabla_cerrada())
    assert fin == [200] and AVISO not in registro and tardo < 7


def test_una_segunda_senal_no_alarga_el_tope(api) -> None:
    api.pide(MARCADA)
    api.medio.modo = "mudo"
    tardo, registro = api.para(otra_senal_a_los=6)
    assert tardo <= TOPE, f"{tardo:.1f} s: se cuenta desde la primera"
    assert registro.count(AVISO) == 1 and api.proceso.returncode == -signal.SIGTERM


def test_el_tope_cabe_en_la_unidad() -> None:
    from app import api as modulo
    peticiones = int(re.search(r"--timeout-graceful-shutdown (\d+)", UNIDAD).group(1))
    systemd = int(re.search(r"TimeoutStopSec=(\d+)s", UNIDAD).group(1))
    assert peticiones < modulo.PARADA_S < TOPE < systemd

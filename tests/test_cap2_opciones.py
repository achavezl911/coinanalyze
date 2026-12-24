"""CAP-2 (SES1-P) · la foto de opciones que le falta a la hora en que arranca el servicio. La tarea de verdad de app/ingest.py, con un reloj que
solo corre al esperar, Postgres de verdad y un servidor propio por fuente: aqui no se sale a la red."""
from __future__ import annotations

import asyncio
import json
import threading
import types
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from test_opciones_oi import FIXTURE, _Pool, conn  # noqa: F401 -- conn es una fixture

from app import ingest
from app import opciones_oi as oo
from app.config import get_settings


def mediodia() -> datetime:
    return datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)


class Fuente:
    """La de las opciones: `codigo(cuantas van)` y, con 200, la respuesta guardada. Apunta cuando se le pide y cuantas hay dentro a la vez."""

    def __init__(self, reloj) -> None:
        self.codigo, self.pedido, self.dentro, self.peor, self.cerrojo = (lambda n: 200), [], 0, 0, threading.Lock()
        yo = self

        class Responde(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                c = parse_qs(urlsplit(self.path).query)["currency"][0]
                with yo.cerrojo:
                    yo.dentro += 1
                    yo.peor = max(yo.peor, yo.dentro)
                    codigo = yo.codigo(len(yo.pedido))
                    yo.pedido.append((reloj().strftime("%H:%M"), c))
                cuerpo = json.dumps({"jsonrpc": "2.0", "result": FIXTURE[c]} if codigo == 200 else {}).encode()
                self.send_response(codigo)
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                with yo.cerrojo:
                    yo.dentro -= 1
                self.wfile.write(cuerpo)

            def log_message(self, *_a) -> None:
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Responde)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.servidor.server_port}/get_book_summary_by_currency"

    def horas(self) -> list[str]:
        """A que horas se le pidio una foto (tres monedas son una)."""
        return [h for h, c in self.pedido if c == "BTC"]


class Mundo:
    def __init__(self, bd, monkeypatch) -> None:
        self.bd, self.t = bd, mediodia()
        self.fuente = Fuente(lambda: self.t)
        monkeypatch.setattr(oo, "URL", self.fuente.url)
        for nombre in ("foto_de_la_hora", "al_arrancar"):
            if hasattr(oo, nombre):                                        # en la base, el segundo no esta: la hora se pierde
                monkeypatch.setattr(oo, nombre, partial(getattr(oo, nombre), reloj=lambda: self.t, espera=self.espera))
        monkeypatch.setattr(oo, "foto", self._foto(oo.foto))
        monkeypatch.setattr(ingest, "time", types.SimpleNamespace(time=lambda: self.t.timestamp()))
        monkeypatch.setattr(ingest, "asyncio", types.SimpleNamespace(wait_for=self.wait_for, Event=asyncio.Event, create_task=asyncio.create_task))

    def _foto(self, foto):
        async def con_su_instante(*a, **k):
            r = await foto(*a, **k)
            await self.bd.execute("UPDATE opciones_oi_foto SET hecha = $2 WHERE ts = $1", r["ts"], self.t)      # now() es el de Postgres
            return r
        return con_su_instante

    async def espera(self, s: float) -> None:
        if self.t + timedelta(seconds=s) >= self.fin:
            raise asyncio.CancelledError                                    # el servicio se para ahi
        self.t += timedelta(seconds=s)

    async def wait_for(self, algo, timeout: float) -> None:
        algo.close()
        try:
            await self.espera(timeout)
        except asyncio.CancelledError:
            self.stop.set()
            return
        raise TimeoutError

    async def arranca(self, de: str, a: str) -> None:
        """El servicio corre de `de` a `a` (HH:MM:SS)."""
        hoy = mediodia()
        self.t, self.fin = (hoy.replace(hour=int(x[:2]), minute=int(x[3:5]), second=int(x[6:8] or 0)) for x in (de, a))
        self.stop = asyncio.Event()
        try:
            if hasattr(ingest, "opciones_por_hora"):
                await ingest.opciones_por_hora(self.stop, _Pool(self.bd), get_settings(), None)
            else:
                await ingest.run_aligned_feed(self.stop, lambda: oo.vuelta(_Pool(self.bd), get_settings()), cadence_seconds=oo.CADENCIA_S,
                                              offset_seconds=oo.MINUTO_FOTO * 60, name="opciones_oi")
        except asyncio.CancelledError:
            pass

    async def fotos(self) -> list[tuple[str, str, str]]:
        return [(f"{f['ts']:%H:%M}", f"{f['hecha']:%H:%M}", f["estado"]) for f in await self.bd.fetch("SELECT * FROM opciones_oi_foto ORDER BY ts")]


@pytest.fixture
async def mundo(conn, monkeypatch):  # noqa: F811
    async def nada(*_a, **_k) -> None:
        pass
    monkeypatch.setattr(oo, "poda", nada)                                    # la retencion de cada hora no es de esto
    m = Mundo(conn, monkeypatch)
    yield m
    assert m.fuente.peor <= 1
    m.fuente.servidor.shutdown()
    m.fuente.servidor.server_close()


SIGUIENTE = ("13:05", "13:05", "ok")


@pytest.mark.parametrize(("arranca", "primera"), [
    ("12:00:00", ("12:05", "12:05", "ok")),
    ("12:04:00", ("12:05", "12:05", "ok")),
    ("12:04:59", ("12:05", "12:05", "ok")),
    ("12:05:00", ("12:05", "12:05", "ok")),
    ("12:06:00", ("12:05", "12:06", "ok")),
    ("12:40:00", ("12:05", "12:40", "ok")),
    ("12:49:59", ("12:05", "12:49", "ok")),
    ("12:50:00", None),
    ("12:51:00", None),
    ("12:59:59", None),
])
async def test_al_arrancar_la_hora_que_no_la_tiene(mundo, arranca, primera):
    """Una foto por hora, con el ts de su hora y el instante de verdad en `hecha`; la vuelta de las 13:05 no se mueve."""
    await mundo.arranca(arranca, "13:30:00")
    assert await mundo.fotos() == [x for x in (primera, SIGUIENTE) if x]
    assert len(mundo.fuente.pedido) == 3 * (2 if primera else 1)
    assert await mundo.bd.fetchval("SELECT count(*) FROM opciones_oi") == 8 * (2 if primera else 1)


async def test_dos_arranques_en_la_misma_hora_son_una_foto(mundo):
    for de, a in (("12:06:00", "12:20:00"), ("12:21:00", "12:30:00"), ("12:48:00", "12:55:00")):
        await mundo.arranca(de, a)
    assert mundo.fuente.horas() == ["12:06"] and await mundo.fotos() == [("12:05", "12:06", "ok")]


async def test_si_la_de_las_05_salio_el_arranque_no_pide_nada(mundo):
    await mundo.arranca("11:30:00", "12:20:00")
    antes = [tuple(f) for f in await mundo.bd.fetch("SELECT * FROM opciones_oi_foto ORDER BY ts")]
    await mundo.arranca("12:21:00", "12:59:00")
    assert mundo.fuente.horas() == ["11:30", "12:05"]
    assert [tuple(f) for f in await mundo.bd.fetch("SELECT * FROM opciones_oi_foto ORDER BY ts")] == antes


@pytest.mark.parametrize(("arranca", "intentos"), [
    ("12:04:00", ["12:05", "12:06", "12:09", "12:19"]), ("12:06:00", ["12:06", "12:07", "12:10", "12:20"]),
    ("12:46:00", ["12:46", "12:47"]), ("12:45:59", ["12:45", "12:46", "12:49"]), ("12:49:00", ["12:49"]), ("12:51:00", [])])
async def test_con_503_reintenta_como_siempre_y_nunca_desde_las_50(mundo, arranca, intentos):
    mundo.fuente.codigo = lambda n: 503
    await mundo.arranca(arranca, "13:04:00")
    assert mundo.fuente.horas() == intentos
    assert await mundo.fotos() == ([("12:05", intentos[-1], "error")] if intentos else [])


async def test_un_503_y_otro_arranque_la_tomaran(mundo):
    """La fila de error no es una foto. Al segundo intento de la segunda vez contesta."""
    mundo.fuente.codigo = lambda n: 503 if n < 6 else 200
    await mundo.arranca("12:05:00", "12:05:30")
    assert await mundo.fotos() == [("12:05", "12:05", "error")]
    await mundo.arranca("12:30:00", "12:40:00")
    assert mundo.fuente.horas() == ["12:05", "12:30", "12:31"] and await mundo.fotos() == [("12:05", "12:31", "ok")]


@pytest.mark.parametrize("codigo", [403, 418, 429])
async def test_a_un_freno_no_se_le_insiste_por_volver_a_arrancar(mundo, codigo):
    mundo.fuente.codigo = lambda n: codigo
    for de, a in (("12:06:00", "12:10:00"), ("12:11:00", "12:20:00"), ("12:21:00", "12:30:00")):
        await mundo.arranca(de, a)
    assert mundo.fuente.pedido == [("12:06", "BTC")]
    mundo.fuente.codigo = lambda n: 200
    await mundo.arranca("12:31:00", "13:30:00")                              # la hora siguiente, si
    assert mundo.fuente.horas() == ["12:06", "13:05"]


async def test_una_foto_a_medias_es_una_foto(mundo):
    mundo.fuente.codigo = lambda n: 200 if n % 3 != 1 else 503
    await mundo.arranca("12:06:00", "12:06:30")
    antes = await mundo.fotos()
    await mundo.arranca("12:20:00", "12:30:00")
    assert antes == await mundo.fotos() == [("12:05", "12:06", "parcial")] and len(mundo.fuente.pedido) == 3


async def test_la_base_caida_al_arrancar_no_deja_la_tarea_muerta(mundo, monkeypatch):
    class Cae:
        def acquire(self):
            raise OSError("sin base")
    pool = _Pool(mundo.bd)
    veces = iter([Cae()])
    monkeypatch.setattr("test_cap2_opciones._Pool", lambda bd: types.SimpleNamespace(acquire=lambda: next(veces, pool).acquire()))
    await mundo.arranca("12:06:00", "13:30:00")
    assert await mundo.fotos() == [SIGUIENTE]

"""VEL-3 · el caso de produccion, por la ingesta entera: el 2026-12-24 a las 19:17Z el proveedor dio corta la vela de las tres monedas y sus
respuestas de los 40 minutos siguientes fueron iguales. La de ETH guardaba 1.600,028 y nuestras dos capturas oyeron 2.216,33.

Arranca ingest._corre de verdad (cerrojo, pool, tareas y parada con SIGTERM) sobre un Postgres de verdad y una bolsa falsa. No nombra nada de
app/vela_contraste.py que no pueda faltar: sobre el codigo de antes cae por sus aserciones."""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import importlib.util
import os
import signal
import threading
import urllib.request
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import pytest
import test_cer2_k137 as C
import vel3_bolsa as B
from repara_diario_siembra import dsn_de, esquema
from test_vel1_velas import con_check, web  # noqa: F401 · web es una fixture
from vel3_bolsa import BTC, ETH, MIN, SOL, TRES

from app import ingest
from app.config import Settings

# (lo que hubo, lo que guardo el proveedor): de ETH, las cifras de produccion; de BTC y SOL el encargo solo dice «las tres a la vez»
CASO = {ETH: (2216.33, 1600.028), BTC: (611.402, 480.115), SOL: (18_903.51, 10_990.4)}


class Guardia:
    def progreso(self, _canal: str) -> None:
        pass


def _sirve(monkeypatch, bolsa: B.Bolsa) -> None:
    """La bolsa falsa en lugar de la de verdad, si este codigo sabe preguntar."""
    if importlib.util.find_spec("app.vela_contraste"):
        modulo = importlib.import_module("app.vela_contraste")
        monkeypatch.setattr(modulo, "BOLSA", bolsa.url)
        monkeypatch.setattr(modulo, "PAUSA_S", 0.0)
        monkeypatch.setattr(modulo.ratio_posiciones, "_pausa_hasta", 0.0)


async def corre_la_ingesta(monkeypatch, dsn: str, vueltas: int = 1, en_medio=None) -> list[str]:
    """ingest._corre con los ciclos de las velas y las metricas quietos: las demas tareas dan `vueltas`, una detras de otra, y se para con SIGTERM."""
    hechas: list[str] = []

    async def tarea(stop, callback, *, name, **_k) -> None:
        for _ in range(vueltas if name.startswith("vela_contraste") else 0):
            await callback()
            hechas.append(name)
        await stop.wait()

    async def para() -> None:
        async with asyncio.timeout(60):
            while hechas.count("vela_contraste") < vueltas or "vela_contraste_latido" not in hechas:
                await asyncio.sleep(0.02)
                if tope.is_set():
                    break
        if en_medio:
            await en_medio()
        os.kill(os.getpid(), signal.SIGTERM)

    tope = threading.Event()
    # el codigo de antes no tiene esa tarea: se para igual. El de ahora la acaba siempre: con la maquina cargada, en mas de 3 s
    asyncio.get_running_loop().call_later(45.0 if importlib.util.find_spec("app.vela_contraste") else 3.0, tope.set)
    monkeypatch.setattr(ingest, "run_aligned_feed", tarea)
    monkeypatch.setattr(Settings, "pg_dsn", property(lambda _s: dsn))
    ajustes = Settings(API_KEY="x", PG_DB=urlsplit(dsn).path.lstrip("/"), OPCIONES_OI_ENABLED=False, RATIO_POSICIONES_ENABLED=False)
    parada = asyncio.create_task(para())
    await ingest._corre(ajustes, Guardia())
    await parada
    return hechas


@pytest.fixture
def bolsa():
    b = B.Bolsa()
    yield b
    b.cierra()


async def test_el_minuto_del_24_a_las_19_17_se_corrige_solo_en_las_tres_monedas(monkeypatch, bolsa, web, tmp_path, caplog):  # noqa: F811
    """ROJO en la base: la vela de ETH sigue en 1600.028. Y K137, que hoy se pone rojo con ellas, calla."""
    _sirve(monkeypatch, bolsa)
    caplog.set_level("INFO")
    t0 = (datetime.now(UTC) - timedelta(hours=20)).replace(minute=17, second=0, microsecond=0)
    async with esquema() as c, con_check(c, web, tmp_path) as k137:
        C._con_las_tres(tmp_path)
        verdad, corta = {}, {}
        for s, (hubo, guardo) in CASO.items():
            minutos = {t: bolsa.opera(s, t, hubo if t == t0 else 50.0 + i, n=900 if t == t0 else 30) for i, t in enumerate(
                t0.replace(minute=0) + i * MIN for i in range(60))}
            o, h, x, z, v, bv, tx, btx = verdad[s] = minutos[t0]
            corta[s] = (o, h, x, z, guardo, round(bv * guardo / v, 3), int(tx * guardo / v), int(btx * guardo / v) - 9)
            await B.guarda(c, s, minutos | {t0: corta[s]})
            for t in minutos:
                await B.oyen(c, s, t, [y for y in bolsa.ordenes[B.PAR[s]] if B.ms(t) <= y["T"] < B.ms(t) + 60_000])
        antes = await B.velas_de(c)
        rc, dicho = await k137()
        assert rc != 0 and "3 velas de 1min cortas en 1 minutos" in dicho and "volume=1600.028 y oido 2216.33" in dicho, dicho

        await corre_la_ingesta(monkeypatch, await dsn_de(c))

        ahora = await B.velas_de(c)
        assert ahora[ETH, "1min", t0][4] == 2216.33, "la vela que el proveedor dio corta sigue corta"
        assert {s: ahora[s, "1min", t0] for s in TRES} == verdad  # los ocho campos
        cinco = t0.replace(minute=15)
        for s in TRES:
            suyos = [ahora[s, "1min", cinco + i * MIN] for i in range(5)]
            assert ahora[s, "5min", cinco] == pytest.approx(B.junta(suyos), abs=1e-6)
        cambiadas = {k for k in antes if antes[k] != ahora[k]}
        assert set(ahora) == set(antes) and cambiadas == {(s, iv, t) for s in TRES for iv, t in (("1min", t0), ("5min", cinco))}
        rc, dicho = await k137()
        assert "cortas" not in dicho and "no son lo que suman" not in dicho, dicho
        assert sum("vela_corregida" in r.getMessage() for r in caplog.records) == 3
        assert await c.fetchval("SELECT count(*) FROM pipeline_heartbeat WHERE service = 'ingest:velas'") == 0  # al parar bien se quita


async def test_el_latido_esta_mientras_corre_y_no_condena_a_nadie(monkeypatch, bolsa):
    """Con el proceso en marcha hay una fila `ingest:velas` en ok que dice que no hay nada que hacer."""
    _sirve(monkeypatch, bolsa)
    visto = []
    async with esquema() as c:
        async def mira() -> None:
            visto.extend(await c.fetch("SELECT status, detail FROM pipeline_heartbeat WHERE service = 'ingest:velas'"))
        await corre_la_ingesta(monkeypatch, await dsn_de(c), en_medio=mira)
        assert [f["status"] for f in visto] == ["ok"] and "corregidas_24h=0 pendientes=0 sin_probar=0" in visto[0]["detail"]


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch):
    """Solo 127.0.0.1: si algo quisiera salir, la prueba cae en vez de llamar a la bolsa desde la direccion de produccion."""
    import socket
    de_verdad = socket.getaddrinfo

    def solo_aqui(host, *a, **k):
        assert host in ("127.0.0.1", "localhost", None, b"127.0.0.1"), f"sale a la red: {host}"
        return de_verdad(host, *a, **k)

    monkeypatch.setattr(socket, "getaddrinfo", solo_aqui)
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    with contextlib.suppress(AttributeError):
        monkeypatch.setattr(ingest, "refresh_external_macro", None)

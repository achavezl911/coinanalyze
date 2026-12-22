"""L5b-R3 · la vuelta atras: las filas que deja el codigo nuevo no condenan al release anterior.

deploy-coinalyze (do_rollback_to) arranca el release anterior sobre la misma base y le pasa su humo. Ese release vigila
TODA fila de pipeline_heartbeat: una que solo escribia el nuevo se queda sin latir y healthz no vuelve a ok (auditoria de
L5b-R2). Aqui el release anterior es el de verdad, `git archive` de origin/main, con sus procesos: su ingesta (los dos
ciclos, con un proveedor falso), su API en un uvicorn y su scripts/smoke_test.sh, 0, 5, 30 y 120 min despues de parar el
nuevo. El control planta una fila propia, como las de L5b-R2, y sale rojo.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import asyncpg
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import compara_rutas as cr  # noqa: E402
from conftest import _borra, _con_base  # noqa: E402
from test_compara_rutas import _base  # noqa: E402
from test_k20_barrido import servido  # noqa: E402

ESPERA = ("0", "5", "30", "120")
# Un proceso con el codigo del arbol que diga PYTHONPATH. «servicios» es lo que hace un release vivo: arranca, da los dos
# ciclos y late lo demas; «corta» y «entera», lo ultimo que escribio el nuevo antes de parar.
PROCESO = '''
import asyncio, sys
from datetime import UTC, datetime, timedelta

import asyncpg

from app import db, ingest
from app.config import BYBIT_SYMBOL_MAP, Settings

MODO, ARBOL, DSN = sys.argv[1:]
assert ingest.__file__.startswith(ARBOL + "/app/"), ingest.__file__
METRICAS = ("open-interest-history", "funding-rate-history", "predicted-funding-rate-history")


class Proveedor:
    def __init__(self, fraccion):
        self.fraccion = fraccion

    async def history(self, ruta, simbolos, *, interval, start_ts, end_ts, convert_to_usd=False):
        paso = {"5min": 300, "1min": 60}[interval]
        marcas = list(range((start_ts + paso - 1) // paso * paso, end_ts + 1, paso))
        marcas = marcas[-max(1, round(len(marcas) * self.fraccion)):]
        vela = {"o": 100.0, "h": 101.0, "l": 99.0, "c": 100.0}
        return {s: [{"t": t, **vela} if ruta in METRICAS else {"t": t, **vela, "v": 10, "bv": 5, "tx": 9, "btx": 4} if paso == 60
                    else {"t": t, "l": 50.0, "s": 50.0, "r": 1.0} for t in marcas] for s in simbolos}


async def nada(*_a, **_k):
    return None


async def main():
    ingest.refresh_external_macro = nada
    ajustes = Settings()
    ahora = datetime.now(UTC)
    async with asyncpg.create_pool(DSN, min_size=1, max_size=2, server_settings={"timezone": "UTC"}) as pool:
        async def ciclos(fraccion, cuando):
            await ingest.ingest_ohlcv_cycle(pool, Proveedor(fraccion), ajustes, now_utc=cuando)
            await ingest.ingest_metrics_cycle(pool, Proveedor(fraccion), ajustes, now_utc=cuando)

        if MODO == "servicios":
            async with pool.acquire() as conn:
                for ciclo in db.INGEST_COMPONENT_MAX_AGES:
                    await db.heartbeat_component(conn, "ingest", ciclo, db.INGEST_COMPONENT_MAX_AGES, status="degraded",
                                                 detail="collector starting; awaiting successful cycle")
        else:
            await ciclos(1.0, ahora - timedelta(minutes=5))
        await ciclos(0.5 if MODO == "corta" else 1.0, ahora)
        for servicio in ("ws", "scalp", "daily"):
            await db.heartbeat(pool, servicio)


asyncio.run(main())
'''
# Lo que el vigia del release anterior hace con la memoria que dejo el nuevo, con su aviso de respuesta corta en pie.
VIGIA = '''
import json, sys
from datetime import datetime, timedelta

from app.bot import vigia

assert vigia.__file__.startswith(sys.argv[1] + "/app/")
healthz, memoria, ahora = json.load(sys.stdin)
ahora, avisados, salida = datetime.fromisoformat(ahora), {"proveedor": "el proveedor de datos contesta a medias"}, []
for minutos in (0, 5, 10, 15, 20, 25):
    ojos = {"api": True, "healthz": healthz}
    memoria = json.loads(json.dumps(vigia.recuerda(ahora + timedelta(minutes=minutos), ojos, memoria)))
    nuevos, resueltos, _ = vigia.transicion(avisados, vigia._ojos(ahora + timedelta(minutes=minutos), ojos, memoria))
    avisados = {k: v for k, v in (avisados | nuevos).items() if k not in resueltos}
    salida.append([sorted(nuevos), resueltos])
print(json.dumps(salida))
'''


@pytest.fixture(scope="module")
def anterior(tmp_path_factory) -> Path:
    """El arbol del release anterior: el main de hoy."""
    git = ["git", "-C", str(ROOT)]
    if subprocess.run([*git, "rev-parse", "--verify", "--quiet", "origin/main^{commit}"], capture_output=True).returncode != 0:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("sin origin/main (en CI lo trae el paso 'Fetch main for the reglamento history test')")
        pytest.skip("sin origin/main")
    arbol = tmp_path_factory.mktemp("anterior")
    tar = subprocess.run([*git, "archive", "--format=tar", "origin/main", "app", "static", "scripts", "sql"],
                         capture_output=True, check=True, timeout=300).stdout
    subprocess.run(["tar", "-x", "-C", str(arbol)], input=tar, check=True, timeout=300)
    return arbol


@pytest.fixture(scope="module")
def dsn(anterior):
    async def llena(c):
        # Como en 140: el esquema del anterior y encima el del nuevo (la rama puede ir por detras de main).
        for arbol in (anterior, ROOT):
            await c.execute((arbol / "sql" / "schema.sql").read_text(encoding="utf-8"))
        # Un dia de velas: sin el, el release anterior ya esta en degraded por su cuenta (missing= de 24 h).
        await c.execute("""INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
            SELECT t, s, '1min', 100, 101, 99, 100, 10, 5, 9, 4 FROM unnest($1::text[]) AS s, generate_series(
              date_trunc('minute', now()) - interval '25 hours', date_trunc('minute', now()) - interval '1 minute', interval '1 minute') AS t
            """, ["BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"])

    origen, nombre = _base("l5b_vuelta", llena)
    try:
        yield _con_base(origen, nombre)
    finally:
        asyncio.run(_borra(origen, nombre))


@pytest.fixture(scope="module")
def api(anterior, dsn, tmp_path_factory):
    """La API del release anterior, en su proceso."""
    env = {**cr._entorno(dsn), "PYTHONPATH": str(anterior)}
    with servido(anterior, "app.api:app", env, tmp_path_factory.mktemp("api")) as (url, _registro):
        yield url


def _corre(arbol: Path, dsn: str, modo: str) -> None:
    p = subprocess.run([sys.executable, "-c", PROCESO, modo, str(arbol), dsn], cwd=arbol, capture_output=True, text=True,
                       timeout=300, env={**cr._entorno(dsn), "PYTHONPATH": str(arbol)})
    assert p.returncode == 0, p.stderr[-3000:]


def _sql(dsn: str, *ordenes: str) -> list[str]:
    async def corre():
        c = await asyncpg.connect(dsn)
        try:
            for orden in ordenes:
                await c.execute(orden)
            return [f["service"] for f in await c.fetch("SELECT service FROM pipeline_heartbeat ORDER BY service")]
        finally:
            await c.close()
    return asyncio.run(corre())


def _humo(arbol: Path, url: str, desde: float, tmp: Path) -> subprocess.CompletedProcess:
    """El humo del release anterior, como lo llama deploy-coinalyze al volver: sin linea base."""
    entorno = tmp / "coinalyze.env"
    entorno.write_text(f"API_INTERNAL_TOKEN={cr.TOKEN}\n", encoding="utf-8")
    env = {**os.environ, "COINALYZE_ENV_FILE": str(entorno), "DEPLOY_RESTART_EPOCH": f"{desde:.3f}", "REQUIRED_SYSTEMD_SERVICES": "",
           "REQUIRED_HEARTBEATS": "api ingest ws scalp", "SMOKE_BASELINE": ""}
    return subprocess.run(["bash", str(arbol / "scripts/smoke_test.sh"), url], capture_output=True, text=True, timeout=300, env=env)


def _healthz(url: str) -> dict:
    peticion = urllib.request.Request(url + "/api/healthz", headers={"X-Internal-Token": cr.TOKEN})
    with urllib.request.urlopen(peticion, timeout=60) as r:
        return json.loads(r.read())


def _vuelve(anterior: Path, dsn: str, url: str, minutos: str, tmp: Path) -> tuple[dict, subprocess.CompletedProcess]:
    """Pasan ``minutos`` desde lo ultimo que escribio el nuevo y arrancan los servicios del anterior."""
    _sql(dsn, f"UPDATE pipeline_heartbeat SET updated_at = now() - interval '{minutos} minutes'")
    desde = time.time()
    _corre(anterior, dsn, "servicios")
    return _healthz(url), _humo(anterior, url, desde, tmp)


@pytest.mark.parametrize(("ultimo", "esperas"), [("corta", ESPERA), ("entera", ("0", "120"))])
def test_el_release_anterior_vuelve_a_ok_sobre_las_filas_del_nuevo(anterior, dsn, api, tmp_path, ultimo, esperas):
    for minutos in esperas:
        _corre(ROOT, dsn, ultimo)
        filas = _sql(dsn, "DELETE FROM pipeline_heartbeat WHERE service = 'api'")
        assert filas == ["daily", "ingest", "ingest:liquidations_history", "ingest:metrics_5m", "ingest:ohlcv_1m", "scalp", "ws"]
        nuevas = {s["service"]: s["detail"] or "" for s in _healthz(api)["services"]}
        assert [s for s in nuevas if ",corta=" in nuevas[s]] == (
            ["ingest", "ingest:metrics_5m", "ingest:ohlcv_1m"] if ultimo == "corta" else []), nuevas
        h, r = _vuelve(anterior, dsn, api, minutos, tmp_path)
        assert h["status"] == "ok" and r.returncode == 0, (minutos, r.stderr, h)
        assert not [s for s in h["services"] if "corta=" in (s["detail"] or "")]  # las ha reescrito el que corre


def test_control_una_fila_propia_lo_deja_en_rojo(anterior, dsn, api, tmp_path):
    """Lo mismo con una fila que solo escribe el nuevo. A los 0 y 5 min aun esta en plazo (900 s); despues, nunca mas."""
    salida = {}
    try:
        for minutos in ESPERA:
            _corre(ROOT, dsn, "entera")
            _sql(dsn, "INSERT INTO pipeline_heartbeat (service, updated_at, status, detail) VALUES ('proveedor', now(), 'ok', 'x')"
                      " ON CONFLICT (service) DO UPDATE SET updated_at = now()")
            h, r = _vuelve(anterior, dsn, api, minutos, tmp_path)
            salida[minutos] = (h["status"], r.returncode)
            assert r.returncode == 0 or "awaiting first heartbeat since restart: proveedor" in r.stderr, r.stderr
    finally:
        _sql(dsn, "DELETE FROM pipeline_heartbeat WHERE service = 'proveedor'")
    assert salida == {"0": ("ok", 0), "5": ("ok", 0), "30": ("degraded", 75), "120": ("degraded", 75)}


def test_el_vigia_del_release_anterior_cierra_el_aviso_y_calla(anterior, dsn, api):
    """estado.json viene del nuevo con el aviso de respuesta corta en pie: el anterior no lo conoce, lo da por resuelto una
    vez y no avisa de nada mas."""
    from datetime import UTC, datetime, timedelta

    from app.bot import vigia

    _corre(ROOT, dsn, "corta")
    ahora, memoria, ojos = datetime.now(UTC), None, {"api": True, "healthz": _healthz(api)}
    for minutos in (0, 5, 10, 15, 20):
        memoria = vigia.recuerda(ahora + timedelta(minutes=minutos), ojos, memoria)
    assert list(vigia._ojos(ahora + timedelta(minutes=20), ojos, memoria)) == ["proveedor"]
    _corre(anterior, dsn, "servicios")
    p = subprocess.run([sys.executable, "-c", VIGIA, str(anterior)], cwd=anterior, capture_output=True, text=True, timeout=120,
                       input=json.dumps([_healthz(api), memoria, (ahora + timedelta(minutes=25)).isoformat()]),
                       env={**cr._entorno(dsn), "PYTHONPATH": str(anterior)})
    assert p.returncode == 0, p.stderr[-3000:]
    assert json.loads(p.stdout.splitlines()[-1]) == [[[], ["proveedor"]]] + [[[], []]] * 5

"""T20 · las rutas MARCADAS (app/rutas_marcadas.py): responden igual que en main mas la cabecera X-Coinalyze-Ruta, y su
uso se cuenta en memoria y se vuelca a rutas_marcadas_uso (sql/schema.sql, bloque T20) con un UPSERT que suma.

(a) cuerpo, codigo y cabeceras identicos a main (el arbol de main en otro proceso, misma base, mismas peticiones)
    mas la cabecera con su clase; una ruta no marcada no la lleva. (b) 1.000 llamadas en 3 clases y 2 rutas desde dos
    procesos que vuelcan a la vez: la tabla suma exacto. (c) Postgres caido en el volcado: la ruta responde 200 y el
    log lo dice. (d) la tabla no tiene donde guardar una IP ni un User-Agent. (e) 2 y 4 procesos vuelcan A LA VEZ
    las mismas claves en orden de insercion opuesto: ningun interbloqueo, la tabla suma exacto.
Los caminos salen de MARCADAS y del router montado, no se escriben aqui."""

from __future__ import annotations

import asyncio
import json
import logging
import multiprocessing
import os
import subprocess
import sys
import tarfile
from collections import Counter
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

import app.api as api

RAIZ = Path(__file__).resolve().parents[1]
HIJO = Path(__file__).resolve().parent / "rutas_marcadas_hijo.py"
sys.path.insert(0, str(RAIZ / "tools"))
import rutas_marcadas_hijo as hijo  # noqa: E402 - tests/ va en sys.path (rootdir)
from contrato_rutas import rutas_montadas  # noqa: E402

VENTANA = {"desde": "2026-12-10T12:00:00Z", "hasta": "2026-12-10T12:15:00Z"}  # 15 min: no cae en bordes de 60
UA = {"sonda": "curl/8.5.0", "navegador": "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101",
      "otro": "python-requests/2.32"}
# lo unico que cambia entre dos corridas; la edad, solo si otra prueba dejo en la base una liquidacion que la tenga
SELLOS = ("as_of", "generated_at", "updated_at", "lag_seconds", "last_record_age_seconds")
NO_MARCADA = "/api/healthz"  # tiene consumidores de sobra (smoke, capta-healthz): no es de las 9


def _rm():  # dentro de cada prueba: en main (sin el modulo) cae cada una por su motivo
    from app import rutas_marcadas
    return rutas_marcadas


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    return dsn


def _url(camino: str) -> str:
    """La peticion valida mas simple de la ruta, por los parametros de su firma."""
    ruta = next(r for c, r in rutas_montadas(api.app) if c == camino and "GET" in (r.methods or ()))
    nombres = {p.name for p in getattr(ruta, "original_route", ruta).dependant.query_params}
    q = {}
    if "symbol" in nombres:
        q["symbol"] = "BTC" if camino.startswith("/api/orderflow/") else "BTCUSDT_PERP.A"
    q |= {k: v for k, v in VENTANA.items() if k in nombres}
    return camino + ("?" + "&".join(f"{k}={v}" for k, v in q.items()) if q else "")


def _hijo(modo: str, arbol: Path, peticiones: list, tmp: Path, nombre: str) -> subprocess.Popen:
    entrada, salida, log = tmp / f"{nombre}.in.json", tmp / f"{nombre}.out.json", tmp / f"{nombre}.log"
    entrada.write_text(json.dumps(peticiones), encoding="utf-8")
    with open(log, "w") as f:
        p = subprocess.Popen([sys.executable, str(HIJO), modo, str(arbol), _dsn(), str(entrada), str(salida)],
                             stdout=f, stderr=subprocess.STDOUT, cwd=tmp)
    p.salida, p.log = salida, log
    return p


def _espera(p: subprocess.Popen):
    rc = p.wait(timeout=300)
    assert rc == 0, p.log.read_text()[-3000:]
    return json.loads(p.salida.read_text())


def _arbol_main(tmp: Path) -> Path:
    """El arbol de main SIN las rutas marcadas: RUTAS_MARCADAS_MAIN (un commit) o el padre del commit que trajo
    app/rutas_marcadas.py (con T20 ya en main, la merge-base con origin/main ya lleva la cabecera)."""
    ref = os.environ.get("RUTAS_MARCADAS_MAIN")
    try:
        if not ref:
            ref = subprocess.run(["git", "-C", str(RAIZ), "log", "-1", "--format=%H", "--diff-filter=A", "HEAD", "--",
                                  "app/rutas_marcadas.py"], capture_output=True, text=True, check=True,
                                 timeout=60).stdout.strip() + "^"
        tar = subprocess.run(["git", "-C", str(RAIZ), "archive", ref], capture_output=True, check=True,
                             timeout=300).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        pytest.skip(f"sin git o sin origin/main para sacar el arbol de main: {exc}")
    destino = tmp / "main"
    with tarfile.open(fileobj=BytesIO(tar)) as t:
        t.extractall(destino, filter="data")
    return destino


def _plano(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _plano(v, f"{p}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _plano(v, f"{p}[{i}]")
    else:
        yield p, o


def _campos(texto: str) -> dict:
    try:
        return dict(_plano(json.loads(texto)))
    except ValueError:
        return {"<texto>": texto}


# ---- (a) igual que main, mas la cabecera -----------------------------------------------------------------------------
def test_a_igual_que_main_mas_la_cabecera(tmp_path):
    rm = _rm()
    caminos = list(rm.MARCADAS) + [NO_MARCADA]
    peticiones = [[_url(c), UA["sonda"]] for c in caminos]
    main = _arbol_main(tmp_path)
    # A, B, A: lo que cambia entre las dos corridas de main (un as_of, una edad) se enmascara y el resto se compara
    a1 = _espera(_hijo("pide", main, peticiones, tmp_path, "a1"))
    b = _espera(_hijo("pide", RAIZ, peticiones, tmp_path, "b"))
    a2 = _espera(_hijo("pide", main, peticiones, tmp_path, "a2"))
    assert len(caminos) == 9 and len(set(rm.MARCADAS.values())) == 2
    assert Counter(rm.MARCADAS.values()) == {"reservada": 5, "candidata": 3}
    comparados = 0
    for camino, x1, y, x2 in zip(caminos, a1, b, a2, strict=True):
        assert x1[0] == y[0] == x2[0], (camino, x1[0], y[0])
        c1, cy, c2 = _campos(x1[1]), _campos(y[1]), _campos(x2[1])
        cambia = camino == "/api/volatility"
        if cambia:  # MOT-1: dice por que falta cada cifra, y sin base la expansion es null y no «no». Lo demas, igual que siempre
            assert any(k.startswith(".null_reasons") for k in cy) and c1[".range_expansion"] is False and cy[".range_expansion"] is None
            cy = {k: v for k, v in cy.items() if not k.startswith(".null_reasons")} | {".range_expansion": False}
        if camino == "/api/context-metadata":  # TAB-1: dos textos decian que sin eventos es calma; ahora, la regla del canal. Nada mas
            cambia = True
            for k in (".note", ".feeds.liquidations.note"):
                assert "scalp_liquidations.matrix" in cy[k] and cy[k] != c1[k]
                cy[k] = c1[k]
        if camino == "/api/orderflow/cobertura":  # CAP-9: desde cuando pueden contarse los minutos. Nada mas
            cambia = True
            assert ".completos_desde" in cy and ".completos_desde" not in c1
            del cy[".completos_desde"]
        assert c1.keys() == cy.keys() == c2.keys(), camino
        inestables = {k for k in c1 if c1[k] != c2[k]}
        sellos = {k for k in c1 if k.endswith(SELLOS)}  # todos: dos corridas pueden dar por azar la misma decima
        assert inestables <= sellos
        assert {k: v for k, v in cy.items() if k not in sellos} == {k: v for k, v in c1.items() if k not in sellos}, camino
        # de un sello cambia la cifra, no que lo haya: sin ninguna fila, la edad es null y no 0
        assert {k: type(cy[k]) for k in sellos} == {k: type(c1[k]) for k in sellos}, camino
        if not sellos and not cambia:
            assert y[1] == x1[1], camino
        cab_main, cab_rama = dict(x1[2]), dict(y[2])
        assert "x-coinalyze-ruta" not in cab_main
        marca = cab_rama.pop("x-coinalyze-ruta", None)
        if camino == NO_MARCADA:
            assert marca is None
        else:
            assert marca == f"marcada-{rm.MARCADAS[camino]}", camino
        if sellos or cambia:  # el largo cambia con la cifra de un sello
            cab_main.pop("content-length"), cab_rama.pop("content-length")
        assert cab_rama == cab_main, camino
        comparados += 1
    assert comparados == 9
    assert sum(1 for x in a1 if x[0] == 200) >= 8  # se comparan respuestas de verdad, no 404/422


@asynccontextmanager
async def _app(monkeypatch, pool):
    monkeypatch.setattr(api.app.state, "pool", pool, raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                 headers={"X-Internal-Token": "t"}) as cliente:
        yield cliente


async def test_a_mismo_proceso_marca_apagada(monkeypatch):
    """La misma app con MARCADAS vacia es main: las respuestas solo difieren en la cabecera (y en los sellos)."""
    rm = _rm()
    monkeypatch.setattr(rm, "_cuenta", {})
    pool = await asyncpg.create_pool(_dsn(), min_size=1, max_size=2)
    try:
        async with _app(monkeypatch, pool) as c:
            for camino, marca in rm.MARCADAS.items():
                con = await c.get(_url(camino), headers={"User-Agent": UA["otro"]})
                with monkeypatch.context() as m:
                    m.setattr(rm, "MARCADAS", {})
                    sin = await c.get(_url(camino), headers={"User-Agent": UA["otro"]})
                assert con.headers["x-coinalyze-ruta"] == f"marcada-{marca}" and "x-coinalyze-ruta" not in sin.headers
                assert con.status_code == sin.status_code
                assert set(con.headers) - {"x-coinalyze-ruta"} == set(sin.headers)
                cc, cs = _campos(con.text), _campos(sin.text)
                assert cc.keys() == cs.keys()
                assert {k: v for k, v in cc.items() if not k.endswith(SELLOS)} == {
                    k: v for k, v in cs.items() if not k.endswith(SELLOS)}, camino
    finally:
        await pool.close()
    assert sum(v[0] for v in rm._cuenta.values()) == 8  # con la marca apagada no se cuenta


# ---- (b) 1.000 llamadas, 3 clases, 2 rutas, dos procesos que vuelcan ----------------------------------------------
def test_b_dos_procesos_suman_exacto(tmp_path):
    rm = _rm()
    dsn = _dsn()
    r1 = next(c for c in rm.MARCADAS if rm.MARCADAS[c] == "candidata" and "symbol" not in _url(c))
    r2 = next(c for c in rm.MARCADAS if rm.MARCADAS[c] == "reservada")
    # proceso 1: 500; proceso 2: 500; repartos distintos por clase y ruta, mas 20 de una ruta no marcada (no cuentan)
    plan1 = [(r1, "sonda")] * 170 + [(r2, "navegador")] * 130 + [(r1, "otro")] * 120 + [(r2, "sonda")] * 80
    plan2 = [(r2, "navegador")] * 210 + [(r1, "sonda")] * 90 + [(r2, "otro")] * 150 + [(r1, "navegador")] * 50
    esperado = Counter(plan1) + Counter(plan2)
    assert sum(esperado.values()) == 1000 and {k for _, k in esperado} == set(UA)

    async def limpia():
        conn = await asyncpg.connect(dsn)
        try:
            await conn.execute("DELETE FROM rutas_marcadas_uso")
        finally:
            await conn.close()

    asyncio.run(limpia())
    ruido = [[_url(NO_MARCADA), UA["sonda"]]] * 10
    procesos = [_hijo("cuenta", RAIZ, [[_url(r), UA[k]] for r, k in plan] + ruido, tmp_path, f"p{i}")
                for i, plan in enumerate((plan1, plan2))]
    salidas = [_espera(p) for p in procesos]
    assert [s["volcadas"] for s in salidas] == [500, 500]

    async def lee():
        conn = await asyncpg.connect(dsn)
        try:
            return await conn.fetch("SELECT ruta, clase, sum(llamadas)::int AS n, bool_and(primera_ts <= ultima_ts) AS ok,"
                                    " count(*) AS filas FROM rutas_marcadas_uso GROUP BY ruta, clase")
        finally:
            await conn.close()

    filas = asyncio.run(lee())
    assert {(f["ruta"], f["clase"]): f["n"] for f in filas} == dict(esperado)
    assert sum(f["n"] for f in filas) == 1000
    assert all(f["ok"] for f in filas)


# ---- (c) Postgres caido durante el volcado ---------------------------------------------------------------------------
async def test_c_postgres_caido_en_el_volcado(monkeypatch, tmp_path, caplog):
    rm = _rm()
    monkeypatch.setattr(rm, "_cuenta", {})
    monkeypatch.setattr(rm, "VOLCADO_CADA_S", 0.05)
    caido = await asyncpg.create_pool(f"postgresql:///nadie?host={tmp_path}", min_size=0, max_size=1)
    bueno = await asyncpg.create_pool(_dsn(), min_size=1, max_size=2)
    camino = next(iter(rm.MARCADAS))
    try:
        vigia = asyncio.create_task(rm.vigila(caido))
        async with _app(monkeypatch, bueno) as c:
            with caplog.at_level(logging.WARNING, logger=rm.__name__):
                codigos = []
                for _ in range(5):
                    r = await c.get(_url(camino), headers={"User-Agent": UA["navegador"]})
                    codigos.append((r.status_code, r.headers.get("x-coinalyze-ruta")))
                    await asyncio.sleep(0.08)  # al menos un volcado (fallido) entre peticion y peticion
                assert codigos == [(200, f"marcada-{rm.MARCADAS[camino]}")] * 5
                assert not vigia.done()  # el bucle sigue vivo tras los fallos
                vigia.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await vigia
        perdidos = [r.getMessage() for r in caplog.records if "volcado perdido" in r.getMessage()]
        assert perdidos, caplog.text
        assert sum(int(m.split("(")[1].split()[0]) for m in perdidos) == 5  # las 5, en el log y en ningun sitio mas
        assert rm._cuenta == {}  # el minuto perdido no se arrastra
        # vuelto Postgres, se cuenta lo nuevo y solo lo nuevo
        async with bueno.acquire() as conn:
            await conn.execute("DELETE FROM rutas_marcadas_uso")
        rm.anota(camino, UA["navegador"])
        assert await rm.vuelca(bueno) == 1
        async with bueno.acquire() as conn:
            assert await conn.fetchval("SELECT sum(llamadas) FROM rutas_marcadas_uso") == 1
    finally:
        await caido.close()
        await bueno.close()


# ---- (d) la tabla no guarda IP ni User-Agent ------------------------------------------------------------------------
async def test_d_sin_ip_ni_user_agent():
    rm = _rm()
    conn = await asyncpg.connect(_dsn())
    try:
        cols = await conn.fetch("SELECT column_name, data_type FROM information_schema.columns"
                                " WHERE table_schema = current_schema() AND table_name = 'rutas_marcadas_uso'"
                                " ORDER BY ordinal_position")
        assert [(c["column_name"], c["data_type"]) for c in cols] == [
            ("ruta", "text"), ("dia", "date"), ("clase", "text"), ("llamadas", "bigint"),
            ("primera_ts", "timestamp with time zone"), ("ultima_ts", "timestamp with time zone")]
        assert not [c for c in cols if c["data_type"] in ("inet", "cidr")]
        # la clase es una de tres: un User-Agent (o una IP) no cabe ahi
        tr = conn.transaction()
        await tr.start()
        try:
            for clase in (UA["navegador"], "203.0.113.7"):
                with pytest.raises(asyncpg.CheckViolationError):
                    async with conn.transaction():
                        await conn.execute("INSERT INTO rutas_marcadas_uso VALUES ($1, current_date, $2, 1, now(), now())",
                                           next(iter(rm.MARCADAS)), clase)
        finally:
            await tr.rollback()
    finally:
        await conn.close()
    assert {rm.clase_de(u) for u in UA.values()} == set(UA) and rm.clase_de(None) == "otro"
    assert [rm.clase_de(u) for u in UA.values()] == list(UA)
    assert rm.clase_de("Python-urllib/3.13") == "sonda"


# ---- (e) volcados A LA VEZ, mismas claves en orden opuesto: sin interbloqueo -----------------------------------------
RONDAS_E = 50


async def _sql(dsn: str, sentencia: str):
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetchval(sentencia)
    finally:
        await conn.close()


@pytest.mark.parametrize("procesos", [2, 4])
def test_e_volcados_a_la_vez_sin_interbloqueo(procesos):
    """Cada ronda, cada proceso anota las 24 claves (8 rutas x 3 clases, el mismo dia) y TODOS vuelcan a la vez
    (barrera); los pares en un orden de insercion y los impares en el opuesto. Ningun volcado se pierde."""
    rm = _rm()
    dsn = _dsn()
    claves = [(r, UA[k]) for r in rm.MARCADAS for k in UA]
    assert len(claves) == 24
    asyncio.run(_sql(dsn, "DELETE FROM rutas_marcadas_uso"))
    ctx = multiprocessing.get_context("spawn")
    barrera, cola = ctx.Barrier(procesos), ctx.Queue()
    hijos = [ctx.Process(target=hijo.volcador, args=(str(RAIZ), dsn, claves[::-1] if i % 2 else claves, RONDAS_E,
                                                     barrera, cola)) for i in range(procesos)]
    for p in hijos:
        p.start()
    try:
        salidas = [cola.get(timeout=600) for _ in hijos]
    finally:
        for p in hijos:
            p.join(timeout=60)
    assert [p.exitcode for p in hijos] == [0] * procesos
    perdidos = [m for s in salidas for m in s["perdidos"]]
    interbloqueos = sum("DeadlockDetectedError" in m for m in perdidos)
    assert perdidos == [], f"{len(perdidos)} volcados perdidos de {procesos * RONDAS_E}, {interbloqueos} por interbloqueo"
    esperado = procesos * RONDAS_E * len(claves)
    assert sum(s["anotadas"] for s in salidas) == sum(s["volcadas"] for s in salidas) == esperado
    assert asyncio.run(_sql(dsn, "SELECT sum(llamadas)::int FROM rutas_marcadas_uso")) == esperado

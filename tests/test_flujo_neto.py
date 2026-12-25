"""N4 · Contrato 3 por HTTP sobre minutos plantados en el esquema de N1."""

import json
import os
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from math import sqrt
from time import perf_counter
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

import app.api as api
from app.orderflow import VENUES_CELDA, VENUES_SPOT

RUTA = "/api/flujo/neto"


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global FIN
    FIN = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)


FUT, SPOT = "okx_swap", "bybit_spot"
M = 1_000_000


@pytest.fixture
async def flujo(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("""
            CREATE TEMP TABLE orderflow_minuto (LIKE public.orderflow_minuto INCLUDING ALL);
            CREATE TEMP TABLE orderflow_minuto_hecha (LIKE public.orderflow_minuto_hecha INCLUDING ALL);
        """)
        monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(conn)), raising=False)
        monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                    headers={"X-Internal-Token": "t"}) as cliente:
            yield conn, cliente
    finally:
        await conn.close()


def fila(minutos, venue, compra, venta, grande_c=0, grande_v=0, *, dia=0, symbol="BTC"):
    return (FIN - timedelta(days=dia, minutes=minutos), venue, symbol, compra, venta, 1, 1, 1, 1,
            grande_c, grande_v, int(grande_c > 0), int(grande_v > 0), M if grande_c or grande_v else None)


async def planta(conn, filas):
    await conn.copy_records_to_table("orderflow_minuto", records=filas)
    await conn.execute("""
        INSERT INTO orderflow_minuto_hecha(ts, symbol, filas)
        SELECT date_trunc('hour', ts), symbol, count(*) FROM orderflow_minuto GROUP BY 1, 2
    """)


async def lee(cliente, **params):
    r = await cliente.get(RUTA, params={"symbol": "BTC", **params})
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()["rangos"]


def importes(rango):
    return [tuple(rango[g][k] for k in ("compra_usd", "venta_usd", "neto_usd"))
            for g in ("futuros", "spot", "grandes")]


async def test_a_rangos_y_desde(flujo):
    conn, cliente = flujo
    await planta(conn, [
        fila(1, FUT, 3*M, 20, 2*M), fila(15, SPOT, 10, 4*M, 0, 3*M),
        fila(16, "deribit_perp", 5, 30), fila(60, "coinbase_spot", 50, 5),
        fila(240, FUT, 10, 2*M, 0, M), fila(1440, SPOT, 3*M, 30, M),
        fila(1441, FUT, 999, 0), fila(1, FUT, 999, 0, symbol="ETH"),
    ])
    rangos = await lee(cliente, rango="15m,1h,4h,24h")
    assert set(rangos) == {"15m", "1h", "4h", "24h"}
    assert all(datetime.fromisoformat(r["fin_ts"]) == FIN for r in rangos.values())
    assert importes(rangos["15m"]) == [(3*M, 20, 2999980), (10, 4*M, -3999990), (2*M, 3*M, -M)]
    assert importes(rangos["1h"]) == [(3000005, 50, 2999955), (60, 4000005, -3999945), (2*M, 3*M, -M)]
    assert importes(rangos["4h"]) == [(3000015, 2000050, 999965), (60, 4000005, -3999945), (2*M, 4*M, -2*M)]
    assert importes(rangos["24h"]) == [(3000015, 2000050, 999965), (3000060, 4000035, -999975), (3*M, 4*M, -M)]
    assert rangos["15m"]["grandes"]["umbral_usd"] == M
    entrada = FIN - timedelta(minutes=16, seconds=20)
    desde = (await lee(cliente, desde=entrada.isoformat()))["desde"]
    assert datetime.fromisoformat(desde["fin_ts"]) == FIN
    assert importes(desde) == [(3000005, 50, 2999955), (10, 4*M, -3999990), (2*M, 3*M, -M)]


@pytest.mark.parametrize("n", [10, 3])
async def test_b_misma_hora(flujo, n):
    conn, cliente = flujo
    # Ayer..hace diez dias, netos 1..10, -2..-20 y 1..10 millones. Hoy 11, -22 y 11 millones.
    filas = []
    for dia in range(n + 1):
        i = dia or 11
        filas.extend([fila(5, FUT, i*M + i, i*M, i*M, dia=dia), fila(8, SPOT, 0, 2*i, dia=dia),
                      fila(16, FUT, 999, 0, dia=dia)])
        # C3: completar la cobertura de los previos sin cambiar los netos.
        filas.extend(fila(m, v, 1, 1, dia=dia) for v in VENUES_CELDA for m in range(1, 16)
                     if (m, v) not in ((5, FUT), (8, SPOT)))
    await planta(conn, filas)
    r = (await lee(cliente, rango="15m"))["15m"]
    for grupo, ayer in (("futuros", 1), ("spot", -2), ("grandes", M)):
        g = r[grupo]
        assert g["previo_neto_usd"] == ayer and g["n_previos"] == n
        if n == 10:
            # Media 5,5 y suma de cuadrados centrados 82,5, escaladas por el factor de cada grupo.
            assert g["desvio_z"] == pytest.approx((11 - 5.5) / sqrt(8.25) * (-1 if ayer < 0 else 1))
        else:
            assert g["desvio_z"] is None and "5" in g["motivo"]


async def test_c_cobertura_edad_y_marca(flujo):
    conn, cliente = flujo
    await planta(conn, [fila(m, v, 1, 2) for v in VENUES_CELDA[:-1] for m in (3, 15)]
                 + [fila(61, FUT, 500, 0), fila(1, SPOT, 400, 0, dia=2)])
    # Hora invalidada por una correccion, con el minuto viejo todavia en la tabla.
    await conn.execute("DELETE FROM orderflow_minuto_hecha WHERE ts = $1", FIN - timedelta(hours=2))
    antes = datetime.now(UTC)
    r = await lee(cliente, rango="15m,4h")
    ultimo = FIN - timedelta(minutes=3)
    for nombre, minutos in (("15m", 15), ("4h", 240)):
        c = r[nombre]["cobertura"]
        assert (c["venues_con_dato"], c["venues"]) == (8, 9)
        assert (c["minutos_venue_con_dato"], c["minutos_venue_esperados"]) == (16, minutos * 9)
        assert (antes - ultimo).total_seconds() - .001 <= r[nombre]["edad_s"] <= (datetime.now(UTC) - ultimo).total_seconds() + .001
        assert r[nombre]["spot"]["previo_neto_usd"] is None
        # C3: el minuto suelto de hace dos dias ya no cuenta como previo.
        assert r[nombre]["spot"]["n_previos"] == 0 and r[nombre]["futuros"]["n_previos"] == 0
        assert r[nombre]["grandes"]["neto_usd"] == 0
    assert r["4h"]["futuros"]["compra_usd"] == 8
    assert (await cliente.get(RUTA, params={"symbol": "XXX", "rango": "1h"})).status_code == 422


async def test_c_vacio_y_constante(flujo):
    conn, cliente = flujo
    assert all(r["fin_ts"] is None for r in (await lee(cliente)).values())
    # C3: cinco previos completos y constantes para aislar el caso de desviacion nula.
    await planta(conn, [fila(20, FUT, 1, 1)] + [
        fila(m, v, 1, 1, dia=i) for i in range(1, 6) for v in VENUES_CELDA for m in range(1, 61)
    ])
    r = await lee(cliente, rango="15m,1h")
    assert r["15m"]["edad_s"] is None and r["15m"]["cobertura"]["venues_con_dato"] == 0
    assert importes(r["15m"]) == [(None, None, None)] * 3
    assert r["1h"]["spot"]["neto_usd"] is None
    g = r["1h"]["futuros"]
    # TAB-1 (F8): con un minuto-venue de los 300 de hoy no hay desvio, y se dice; con todos, la desviacion es la que es: nula.
    assert g["n_previos"] == 5 and g["desvio_z"] is None and g["motivo"].startswith("el rango actual cubre 1 de 300 minutos-venue")
    await conn.copy_records_to_table("orderflow_minuto", records=[
        fila(m, v, 1, 1) for v in VENUES_CELDA if v not in VENUES_SPOT for m in range(1, 61) if (m, v) != (20, FUT)])
    g = (await lee(cliente, rango="1h"))["1h"]["futuros"]
    assert (g["n_previos"], g["desvio_z"], g["motivo"]) == (5, None, "desviacion nula")
    for params in ({"rango": "15m,2h"}, {"desde": "sin-fecha"}, {"rango": "1h", "desde": FIN.isoformat()}):
        assert (await cliente.get(RUTA, params={"symbol": "BTC", **params})).status_code == 422


async def test_a_desde_varios_dias(flujo):
    conn, cliente = flujo
    await planta(conn, [fila(1, FUT, 10, 0, dia=i) for i in range(3)] +
                 [fila(30, SPOT, 0, 20, dia=1), fila(31, SPOT, 0, 70, dia=2)])
    entrada = FIN - timedelta(days=1, minutes=30)
    r = (await lee(cliente, desde=entrada.isoformat()))["desde"]
    assert importes(r) == [(20, 0, 20), (0, 20, -20), (0, 0, 0)]
    assert r["futuros"]["previo_neto_usd"] == 20 and r["spot"]["previo_neto_usd"] == -20
    assert r["cobertura"]["minutos_venue_con_dato"] == 3
    assert r["grandes"]["umbral_usd"] == M and r["grandes"]["fuente_umbral"] == "config/orderflow.json"


async def test_c3_cobertura_previa(flujo):
    conn, cliente = flujo
    # 1.000 minutos x 9 venues para plantar exactamente 0,3 %, 95 %, 90 % y uno menos del 90 %.
    desde = FIN - timedelta(minutes=1000)
    filas = [fila(1, FUT, 6, 0)]
    resto = [(m, v) for m in range(1, 1001) for v in VENUES_CELDA if (m, v) != (1, FUT)]
    filas.extend(fila(m, v, 1, 1) for m, v in resto)  # TAB-1 (F8): hoy, entero; se le pide el mismo 90 %
    for dia, cantidad, neto in [(1, 27, 99), (2, 8550, 1), (3, 8100, 2), (4, 8099, 88),
                               (5, 9000, 3), (6, 9000, 4), (7, 9000, 5)]:
        filas.append(fila(1, FUT, neto, 0, dia=dia))
        filas.extend(fila(m, v, 1, 1, dia=dia) for m, v in resto[:cantidad - 1])
    await planta(conn, filas)
    r = (await lee(cliente, desde=desde.isoformat()))["desde"]
    assert r["futuros"]["previo_neto_usd"] == 99
    for grupo in ("futuros", "spot", "grandes"):
        assert r[grupo]["n_previos"] == 5
    assert r["futuros"]["desvio_z"] == pytest.approx((6 - 3) / sqrt(2))


def recorridos(nodo, repetido=False):
    if nodo.get("Relation Name", "").startswith("minuto_"):
        yield nodo["Relation Name"], repetido
    for hijo in nodo.get("Plans", []):
        interior = nodo["Node Type"] == "Nested Loop" and hijo["Parent Relationship"] == "Inner"
        yield from recorridos(hijo, repetido or interior)


async def test_b_coste_ventana(flujo, monkeypatch):
    conn, cliente = flujo
    fin = FIN.replace(hour=0)
    await conn.execute("""
        DROP TABLE pg_temp.orderflow_minuto;
        CREATE TEMP TABLE orderflow_minuto (LIKE public.orderflow_minuto INCLUDING ALL) PARTITION BY RANGE (ts);
        SET jit = on;
    """)
    # Dos hijas fuera de la ventana, una a cada lado.
    for i in range(33):
        inicio = fin - timedelta(days=i)
        await conn.execute(f"""
            CREATE TEMP TABLE minuto_{i} PARTITION OF orderflow_minuto
            FOR VALUES FROM ('{inicio}') TO ('{inicio + timedelta(days=1)}')
        """)
    insertadas = await conn.execute("""
        INSERT INTO orderflow_minuto
        SELECT $1::timestamptz - m * interval '1 minute', v, 'BTC', 100, 10, 1, 1, 1, 1, 0, 0, 0, 0, NULL
          FROM generate_series(1, 31 * 1440) m CROSS JOIN unnest($2::text[]) v
    """, fin, VENUES_CELDA)
    assert insertadas == "INSERT 0 401760"
    await conn.execute("""
        INSERT INTO orderflow_minuto_hecha(ts, symbol, filas)
        SELECT date_trunc('hour', ts), symbol, count(*) FROM orderflow_minuto GROUP BY 1, 2;
        ANALYZE orderflow_minuto;
        ANALYZE orderflow_minuto_hecha;
    """)

    planes = []

    async def explica(self, sql, *args):
        plan = json.loads(await self.fetchval("EXPLAIN (FORMAT JSON) " + sql, *args))[0]
        planes.append((plan, await self.fetchval("SHOW jit")))
        return []

    # Explicar en la propia transaccion de la ruta, con sus parametros y ajustes.
    with monkeypatch.context() as parche:
        parche.setattr(asyncpg.Connection, "fetch", explica)
        await lee(cliente)
    (plan, jit), = planes
    visitas = list(recorridos(plan["Plan"]))
    print(f"{len(visitas)} recorridos, repetidos={sum(r for _, r in visitas)}, jit={jit}")
    assert sorted(visitas) == sorted((f"minuto_{i}", False) for i in range(1, 32))
    assert jit == "off" and "JIT" not in plan
    assert await conn.fetchval("SHOW jit") == "on"

    inicio = perf_counter()
    rangos = await lee(cliente)
    print(f"GET por defecto: {perf_counter() - inicio:.3f} s")
    assert await conn.fetchval("SHOW jit") == "on"
    for nombre, minutos in (("15m", 15), ("1h", 60), ("4h", 240), ("24h", 1440)):
        r = rangos[nombre]
        assert r["cobertura"]["minutos_venue_con_dato"] == minutos * 9
        assert r["futuros"]["n_previos"] == 30
        assert datetime.fromisoformat(r["fin_ts"]) == fin

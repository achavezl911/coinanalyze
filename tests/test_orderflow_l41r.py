"""L41-R · grandes_zona con el plan generico (el de una conexion desde su 6a llamada): lee lo mismo que sin mirar las marcas,
no la ventana entera por cada hora marcada, y da las mismas filas."""

from __future__ import annotations

import json
import random
from collections import defaultdict
from decimal import Decimal

import pytest
from test_orderflow_l41 import (  # noqa: F401
    HORA,
    LUNES,
    MIN,
    MS,
    SPOT,
    _marcas,
    _releva,
    _reloj,
    conn,
    esquema,
)

from app import orderflow_lectura as lec
from app.orderflow import MARCA_ORDEN_SQL

D = Decimal
# La suma de la zona sin mirar las marcas (lo que habia antes de L41): la vara del coste, no de las filas.
SIN_MARCAS_SQL = """
SELECT floor(o.precio_medio / $4) * $4 AS n, o.compra, count(*)::int AS ops, sum(o.usd) AS usd,
       count(*) FILTER (WHERE o.venue <> ALL($5::text[]))::int AS n_perp,
       sum(o.usd) FILTER (WHERE o.venue <> ALL($5::text[])) AS usd_perp,
       count(*) FILTER (WHERE o.venue = ANY($5::text[]))::int AS n_spot,
       sum(o.usd) FILTER (WHERE o.venue = ANY($5::text[])) AS usd_spot
  FROM orderflow_orden o, LATERAL umbral_vigente(o.symbol, o.tipo, 'grande', o.ts) u
 WHERE o.symbol = $1 AND o.ts >= $2 AND o.ts < $3 AND o.usd >= u.usd
 GROUP BY 1, 2 ORDER BY 1, 2 LIMIT 40001
"""
INICIO = LUNES - 96 * HORA  # el jueves 17: dentro del U de arranque (12-11) hasta el primer relevo
HORAS = [INICIO + k * HORA for k in range(120)]


async def _siembra(conn, semilla: int, n: int) -> list[tuple]:  # noqa: F811
    """n ordenes de BTC en 5 dias, a un lado y otro de sus U, y las mismas de ETH."""
    azar = random.Random(semilla)
    vistas, filas = set(), []
    while len(filas) < n:
        ts = INICIO + azar.randrange(120 * 3_600_000) * MS
        v = azar.choice(["binance_usdm", "okx_swap", "bybit_linear", "binance_spot", "coinbase_spot"])
        if (ts, v) in vistas:
            continue
        vistas.add((ts, v))
        u = 131072 if v in SPOT else 1482910
        filas.append((ts, v, D(azar.randrange(u // 4, 2 * u)), azar.random() < 0.5,
                      D(azar.randrange(8_900_000, 9_100_000)) / 100))
    for s in ("BTC", "ETH"):
        await conn.executemany(
            """INSERT INTO orderflow_orden(ts,venue,symbol,compra,tipo,usd,base,trozos,precio_medio,ts_ultimo,suelo_usd)
               VALUES ($1,$2,$3,$4,$5,$6,1,1,$7,$1,1)""",
            [(ts, v, s, c, "spot" if v in SPOT else "perp", u, p) for ts, v, u, c, p in filas])
    return filas


async def _bloques(conn, sql: str, a, b) -> int:  # noqa: F811
    """Los bloques que toca la consulta de BTC como sentencia preparada con el plan generico."""
    spot = ",".join(f"'{v}'" for v in lec.VENUES_SPOT_CANON)
    await conn.execute("SET plan_cache_mode = force_generic_plan")
    await conn.execute("PREPARE z(text, timestamptz, timestamptz, numeric, text[]) AS " + sql)
    r = await conn.fetchval(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) EXECUTE z('BTC', '{a.isoformat()}', "
                            f"'{b.isoformat()}', 10, ARRAY[{spot}])")
    await conn.execute("DEALLOCATE z")
    plan = json.loads(r)[0]["Plan"]
    return plan["Shared Hit Blocks"] + plan["Shared Read Blocks"]


@pytest.mark.parametrize("horas", [24, 120])
async def test_zona_con_el_plan_generico_no_relee_la_ventana_por_cada_hora(conn, horas) -> None:  # noqa: F811
    await _siembra(conn, 1, 6000)
    await _marcas(conn, HORAS)
    await conn.execute("ANALYZE orderflow_orden")
    await conn.execute("ANALYZE orderflow_orden_hecha")
    fin = HORAS[-1] + HORA
    vara = await _bloques(conn, SIN_MARCAS_SQL, fin - horas * HORA, fin)
    marcas = await conn.fetchval("SELECT pg_relation_size('orderflow_orden_hecha') / 8192")
    zona = await _bloques(conn, lec.ZONA_SQL, fin - horas * HORA, fin)
    # EXPLAIN cuenta tambien lecturas del catalogo, que cambian de una conexion a otra: margen relativo. El defecto lee 1,6 veces.
    assert vara > 50 and zona <= vara * 1.1 + marcas, (vara, marcas, zona)


async def test_zona_300_ventanas_al_azar_con_tres_cambios_de_u(conn) -> None:  # noqa: F811
    """Contra la cuenta hecha a mano aqui, con el plan propio y con el generico: horas sin marca, perdidas y marcadas solo
    en ETH, y tres relevos de U por tipo, en una hora en punto, a mitad de hora y 1 ms despues de la hora."""
    filas = await _siembra(conn, 2, 3000)
    azar = random.Random(3)
    sin = azar.sample(HORAS, 14)
    marcadas = [h for h in HORAS if h not in sin]
    azar.shuffle(marcadas)
    await _marcas(conn, marcadas)
    await _marcas(conn, sin[:5], perdida=True)
    await conn.executemany(MARCA_ORDEN_SQL, [("ETH", h, 0) for h in HORAS])
    relevos = {"perp": [(INICIO + 30 * HORA, 39), (LUNES - 25 * MIN, 42), (LUNES + 9 * HORA, 40)],
               "spot": [(INICIO + 31 * HORA, 32), (LUNES, 35), (LUNES + 9 * HORA + MS, 33)]}
    for tipo, rs in relevos.items():
        for desde, escalon in rs:
            await _releva(conn, tipo, "grande", escalon, desde)
    us = defaultdict(list)
    for f in await conn.fetch("SELECT tipo, usd, desde, hasta FROM orderflow_umbral WHERE symbol='BTC' AND nivel='grande'"):
        us[f["tipo"]].append((f["desde"], f["hasta"], f["usd"]))
    assert {t: len(x) for t, x in us.items()} == {"perp": 4, "spot": 4}
    buenas = []
    for ts, v, usd, compra, precio in filas:
        tipo = "spot" if v in SPOT else "perp"
        (u,) = [x for d, h, x in us[tipo] if d <= ts and (h is None or ts < h)]
        if usd >= u and INICIO + (ts - INICIO) // HORA * HORA not in sin:
            buenas.append((ts, tipo, usd, compra, precio))
    assert 300 < len(buenas) < len(filas) * 0.8
    for k in range(300):
        await conn.execute("SET plan_cache_mode = " + ("force_generic_plan" if k % 2 else "force_custom_plan"))
        i = azar.randrange(120)
        a, b = HORAS[i], HORAS[i] + azar.randint(1, 120 - i) * HORA
        paso = D(azar.choice([1, 10, 50]))
        espera: dict = {}
        for ts, tipo, usd, compra, precio in buenas:
            if a <= ts < b:
                x = espera.setdefault((precio // paso * paso, compra), {"perp": [0, D(0)], "spot": [0, D(0)]})[tipo]
                x[0] += 1
                x[1] += usd
        servidas = await conn.fetch(lec.ZONA_SQL, "BTC", a, b, paso, list(lec.VENUES_SPOT_CANON))
        assert [(f["n"], f["compra"]) for f in servidas] == sorted(espera), (a, b, paso)
        for f in servidas:
            p, s = (espera[f["n"], f["compra"]][t] for t in ("perp", "spot"))
            assert (f["ops"], f["usd"]) == (p[0] + s[0], p[1] + s[1])
            assert (f["n_perp"], f["usd_perp"] or 0, f["n_spot"], f["usd_spot"] or 0) == (*p, *s)


async def test_zona_la_octava_llamada_de_la_conexion_responde_igual(conn, monkeypatch) -> None:  # noqa: F811
    _reloj(monkeypatch, HORAS[-1] + 2 * HORA)
    await _siembra(conn, 4, 1500)
    await _marcas(conn, [h for k, h in enumerate(HORAS) if k % 7])
    kw = {"symbol": "BTC", "desde": lec.iso(INICIO), "hasta": lec.iso(HORAS[-1]), "paso": "10"}
    llamadas = [json.dumps(await lec.grandes_zona(conn, **kw)) for _ in range(8)]
    assert len(set(llamadas)) == 1 and len(json.loads(llamadas[0])["niveles"]) > 50

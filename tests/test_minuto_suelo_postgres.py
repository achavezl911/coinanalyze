"""Z1-15: el minuto de un instante es su SUELO, en SQL y en Python, para la cobertura, el flujo y las colas historicas.
`extract(epoch FROM ts)::bigint` redondea: el ultimo medio segundo de un minuto contaba en el siguiente."""
import os
import random
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest

from app import anatomia as A
from app.bot import seguimiento as seg
from app.bot import sombra as sb

H = datetime(2026, 10, 21, 12, tzinfo=UTC)
M = int(H.timestamp()) // 60
VIEJO = "extract(epoch FROM ts)::bigint / 60"  # la expresion de antes, para el diferencial
FINES = {"minuto": H + timedelta(seconds=59), "hora": H + timedelta(minutes=59, seconds=59),
         "dia": H + timedelta(hours=11, minutes=59, seconds=59)}
BORDES = [(f, us) for f in FINES for us in (0, 499_000, 500_000, 999_000, 999_999)]


@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)
    await c.execute("""
        CREATE TEMP TABLE orderflow_cinta (ts timestamptz NOT NULL, venue text NOT NULL, symbol text NOT NULL,
            precio numeric NOT NULL, usd numeric NOT NULL, compra boolean NOT NULL, id text NOT NULL);
        CREATE TEMP TABLE orderflow_grande (LIKE orderflow_cinta);
        CREATE TEMP TABLE ohlcv (ts timestamptz, symbol text, interval text, high float8, low float8, close float8,
            buy_volume float8, volume float8);
        CREATE TEMP TABLE liquidations (ts timestamptz, symbol text, interval text, long_liq float8, short_liq float8);
        CREATE TEMP TABLE open_interest (ts timestamptz, symbol text, interval text, oi_close float8);
        CREATE TEMP TABLE futures_trades_agg (ts timestamptz, symbol text, interval text, exchange text,
            buy_vol_usd float8, sell_vol_usd float8, covered_seconds smallint);
        CREATE TEMP TABLE spot_trades_agg (LIKE futures_trades_agg)""")
    try:
        yield c
    finally:
        await c.close()


async def _mete(c, filas, tabla="orderflow_cinta"):
    """filas: (ts, venue, usd, compra)."""
    await c.executemany(f"INSERT INTO {tabla} VALUES ($1, $2, 'SOL', 100, $3, $4, $5)",
                        [(t, v, u, b, f"{i:06d}") for i, (t, v, u, b) in enumerate(filas)])


def _cand(venues=A.VENUES_SPOT):
    return SimpleNamespace(simbolo="SOL", venues=venues)


@pytest.mark.parametrize("fin,us", BORDES)
async def test_el_borde_del_ultimo_segundo_es_de_su_minuto(base, fin, us):
    t = FINES[fin] + timedelta(microseconds=us)
    m = int(FINES[fin].timestamp()) // 60
    # la cobertura, el flujo y las colas hablan del mismo minuto
    await _mete(base, [(t, "okx_spot", 120_000, True)])
    h = m * 60 // 3600 * 3600
    assert await sb.Sombra(base, {}).con_dato(_cand(), h, h + 7200) == {m * 60}
    plegado: dict = {}
    sb.pliega([(t, "okx_spot", 100, 120_000, True)], plegado)
    assert set(plegado) == {m * 60}
    await _mete(base, [(t, "okx_spot", 120_000, True), (t, "binance_usdm", 150_000, False)], "orderflow_grande")
    assert [tuple(x) for x in await base.fetch(seg.SQL_GRANDES_COLA, "SOL", m, m + 2)] == [(m, False, 150_000.0)]
    assert [tuple(x) for x in await base.fetch(seg.SQL_GRANDES_COLA_CONT, "SOL", m, m + 2)] == [(m, True, 120_000.0)]
    assert {x[0] for x in await base.fetch(seg.SQL_GRANDES, "SOL", m, m + 1)} == {m}


@pytest.mark.parametrize("fin,us", BORDES)
async def test_la_expresion_compartida_dice_lo_mismo_en_sql_y_en_python(base, fin, us):
    t = FINES[fin] + timedelta(microseconds=us)
    m = int(FINES[fin].timestamp()) // 60
    assert A.minuto(t) == A.minuto(t.strftime("%Y-%m-%d %H:%M:%S.%f+00")) == m
    assert A.minuto(t + timedelta(microseconds=1_000_000 - us)) == m + 1  # el segundo siguiente ya es del otro
    assert await base.fetchval(f"SELECT {A.MINUTO_SQL} FROM (SELECT $1::timestamptz ts) x", t) == m


def test_todas_las_consultas_llevan_la_expresion_compartida():
    """Ninguna otra forma de sacar el minuto (o el bloque) de un instante en los dos modulos."""
    con_epoca = {f"{m.__name__}.{n}": q for m in (seg, sb) for n, q in vars(m).items() if isinstance(q, str) and "epoch FROM" in q}
    assert len(con_epoca) == 11
    for n, q in con_epoca.items():
        assert q.count("epoch FROM") == q.count(A.MINUTO_SQL) == (2 if n.endswith("SQL_CIERRES5") else 1), n


async def test_dos_minutos_vecinos_no_se_suman(base):
    """El caso del hallazgo: 120 000 a las 12:00:59.750 y 150 000 a las 12:01:01 eran 270 000 a las 12:01."""
    await _mete(base, [(H + timedelta(seconds=59.75), "binance_usdm", 120_000, True),
                       (H + timedelta(seconds=61), "binance_usdm", 150_000, True)], "orderflow_grande")
    r = {x[0] - M: x[2] for x in await base.fetch(seg.SQL_GRANDES_COLA, "SOL", M, M + 2)}
    assert r == {0: 120_000.0, 1: 150_000.0}


async def test_ausente_no_es_cobertura_ni_cero(base):
    s = sb.Sombra(base, {})
    h = M * 60
    assert await s.con_dato(_cand(), h, h) == set()
    # solo hay una fila, al final del minuto 0: el 1 sigue SIN dato (antes salia presente y valia 0)
    await _mete(base, [(H + timedelta(seconds=59.75), "okx_spot", 10, True)])
    assert await s.con_dato(_cand(), h, h) == {h}
    assert await s.con_dato(_cand(A.VENUES_PERP), h, h) == set()


async def test_repetido_y_desordenado_dan_lo_mismo(base):
    filas = [(H + timedelta(minutes=k, seconds=s), "binance_usdm", 200_000, k % 2 == 0)
             for k in range(5) for s in (0, 30, 59.5, 59.999)]
    await _mete(base, filas, "orderflow_grande")
    limpio = sorted(tuple(x) for x in await base.fetch(seg.SQL_GRANDES_COLA, "SOL", M, M + 6))
    assert limpio == [(M + k, k % 2 == 0, 800_000.0) for k in range(5)]
    await base.execute("TRUNCATE orderflow_grande")
    mezcla = filas * 2
    random.Random(1).shuffle(mezcla)
    await _mete(base, mezcla, "orderflow_grande")
    assert sorted(tuple(x) for x in await base.fetch(seg.SQL_GRANDES_COLA, "SOL", M, M + 6)) == [
        (m, c, 2 * u) for m, c, u in limpio]


async def test_una_fila_tardia_entra_en_su_minuto_y_no_en_el_de_llegada(base):
    s, h = sb.Sombra(base, {}), M * 60
    await _mete(base, [(H + timedelta(seconds=90), "okx_spot", 10, True)])
    assert await s.con_dato(_cand(), h, h + 60) == {h + 60}   # hora abierta: no se guarda en el cache
    await _mete(base, [(H + timedelta(seconds=59.6), "okx_spot", 10, True)])
    assert await s.con_dato(_cand(), h, h + 60) == {h, h + 60}


async def test_el_disparo_del_ultimo_medio_segundo_se_cuenta(base):
    """Por el camino vivo: la venta de 500k es la UNICA fila de contado de su minuto y cae a :59.750. Antes su minuto
    salia sin cobertura, la suma la perdia y no habia disparo."""
    await base.execute("""CREATE TEMP TABLE bot_sombra_candidata (candidata text, indice int, definicion jsonb,
        desde timestamptz, hasta timestamptz, PRIMARY KEY (candidata, indice));
        CREATE TEMP TABLE bot_sombra (candidata text, indice int, minuto timestamptz, simbolo text, lado text,
        valor float8, umbral float8, entrada float8, estado text, exito smallint, neto float8, salida timestamptz,
        motivo text, ts_cambio timestamptz, PRIMARY KEY (candidata, indice, minuto))""")
    filas = []
    for k in range(100):
        filas.append((H + timedelta(minutes=k, seconds=5), "binance_usdm", 1000, True))
        if k != 70:
            filas.append((H + timedelta(minutes=k, seconds=20), "okx_spot", 500, True))
    filas.append((H + timedelta(minutes=70, seconds=59.75), "binance_spot", 500_000, False))
    await _mete(base, filas)
    s, nuevas = sb.Sombra(base, {}), []
    for k in range(65, 90):
        nuevas += await s.tic((M + k + 1) * 60 + sb.CIERRE_S)
    assert [(f["minuto"] // 60 - M, f["valor"], f["estado"]) for f in nuevas] == [(74, -500_000.0, "abierta")]


async def test_diferencial_fuera_del_ultimo_medio_segundo_no_cambia_nada(base):
    """Con filas alineadas (ohlcv, liquidaciones, OI, agregados) o fuera del ultimo medio segundo, lo mismo que antes."""
    rng = random.Random(15)
    for k in range(400):
        t = H + timedelta(minutes=k)
        await base.execute("INSERT INTO ohlcv VALUES ($1, 'S', '1min', $2, $3, $4, $5, $6)", t, 101 + rng.random(),
                           99 - rng.random(), 100 + rng.random(), rng.random(), 1 + rng.random())
        for tabla in ("futures_trades_agg", "spot_trades_agg"):
            for ex in ("binance", "combined"):
                await base.execute(f"INSERT INTO {tabla} VALUES ($1, 'S', '1min', $2, $3, $4, 60)", t, ex,
                                   rng.random() * 1e6, rng.random() * 1e6)
        if k % 5 == 0:
            await base.execute("INSERT INTO liquidations VALUES ($1, 'S', '5min', $2, $3)", t, rng.random(), rng.random())
            await base.execute("INSERT INTO open_interest VALUES ($1, 'S', '5min', $2)", t, rng.random())
    filas = [(H + timedelta(seconds=rng.randrange(400 * 60)), rng.choice(("okx_spot", "binance_usdm")),
              rng.randrange(1, 10**6), rng.random() < 0.5) for _ in range(2000)]
    filas = [(t + timedelta(milliseconds=rng.randrange(500 if t.second == 59 else 1000)), *x) for t, *x in filas]
    await _mete(base, filas, "orderflow_grande")
    await _mete(base, filas)
    n = 0
    for nombre in [x for x in dir(seg) if x.startswith("SQL_") and x != "SQL_RANGO"]:
        nuevo = getattr(seg, nombre)
        assert A.MINUTO_SQL in nuevo and "::bigint / 60" not in nuevo, nombre
        args = ("SOL" if "GRANDES" in nombre else "S", M, M + 400)
        a = await base.fetch(nuevo.replace(A.MINUTO_SQL, VIEJO), *args)
        b = await base.fetch(nuevo, *args)
        assert a and sorted(repr(tuple(x)) for x in a) == sorted(repr(tuple(x)) for x in b), nombre
        n += 1
    assert n == 10
    args = ("SOL", list(A.VENUES_SPOT), H, H + timedelta(hours=7))
    a = {x[0] for x in await base.fetch(sb.HORA_SQL.replace(A.MINUTO_SQL, VIEJO), *args)}
    assert a and a == {x[0] for x in await base.fetch(sb.HORA_SQL, *args)}

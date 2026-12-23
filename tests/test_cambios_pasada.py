"""T52-A · la pasada que apunta los cambios (app/cambios_pasada.py), la tabla y GET /api/cambios, con Postgres.

La moneda es BTC y el reloj, el de FIN: el ahora de la pasada se planta (`ahora`), porque escrito_en lo pone el de la base."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

import app.api as api
from app import cambios as k
from app import cambios_pasada as P

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL is required")

BTC, ETH = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A"
MIN, HORA, DIA = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
FIN = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - 2 * HORA
RUTA = "/".join(("", "api", "cambios"))


@pytest.fixture
async def base():
    """La base de pruebas con las particiones de los dias que se plantan; todo se deshace al acabar."""
    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    t = c.transaction()
    await t.start()
    await c.execute("SET LOCAL timezone = 'UTC'")
    for tabla in ("derivados_vivo", "orderflow_orden"):  # una hija para todos los dias, en vez de una por dia y tabla
        for hija in await c.fetch("SELECT inhrelid::regclass::text AS n FROM pg_inherits WHERE inhparent = $1::regclass", tabla):
            await c.execute(f"ALTER TABLE {tabla} DETACH PARTITION {hija['n']}")
        await c.execute(f"CREATE TABLE {tabla}_t52a PARTITION OF {tabla} DEFAULT")
    try:
        yield c
    finally:
        await t.rollback()
        await c.close()


async def planta_oi(c, valores, activo="BTC", fin=FIN, marca=lambda i: 100.0):
    """Un OI en monedas cada 5 min: el ultimo, 10 s antes de `fin`."""
    n = len(valores)
    filas = [(fin - (n - 1 - i) * 5 * MIN - 10 * timedelta(seconds=1), activo, v, v * marca(i), marca(i)) for i, v in enumerate(valores) if v is not None]
    await c.executemany("INSERT INTO derivados_vivo(ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto, funding_proximo) "
                        "VALUES ($1, $1, 'binance_usdm', $2, $3, $4, $5, $5, 0, $1)", filas)


async def planta_cobertura(c, calla, fin=FIN):
    """Cinco horas de minutos escuchados 30 s, lo justo; Deribit, 29 en el tramo `calla`."""
    await c.executemany("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) VALUES ($1, $2, 'BTC', $3, 1, true)",
                        [(fin - m * MIN, v, 29 if v == "deribit_perp" and calla[0] <= fin - m * MIN < calla[1] else 30) for m in range(1, 300) for v in k.VENUES])


def llano(dias=16, salto=None, alto=1.03):
    """Un OI que respira un poco; en `salto` (velas antes del final) sube de golpe y se queda."""
    n = dias * 288 + 1
    return [1000.0 * (1.0004 if i % 7 < 3 else 1.0) * (alto if salto is not None and i >= n - salto else 1.0) for i in range(n)]


async def filas(c, clase="%", extra=""):
    return [dict(f) for f in await c.fetch(f"SELECT * FROM cambio WHERE clase LIKE $1 {extra} ORDER BY symbol, clase, conocido_en, version", clase)]


async def sin_mirar(c):
    return [tuple(x[y] for y in ("clase", "desde", "hasta", "motivo")) for x in P.json.loads(await c.fetchval("SELECT sin_mirar::text FROM cambio_estado"))]


def lo_justo(f):
    return (f["conocido_en"], f["de"], f["a"], f["version"], P.json.loads(f["caso"])["motivo"])


# ------------------------------------------------------------------------------------------------------------------ la tabla
async def test_la_tabla_solo_se_anade(base):
    alta = "INSERT INTO cambio(conocido_en, symbol, clase, de, a, lado, fuente, n, caso, version) VALUES ($1, $2, 'empuja', $3, $4, $5, 'x', 1, '{}', $6)"
    await base.execute(alta, FIN, BTC, "spot", "futuros", 0, 1)
    for sql in ("UPDATE cambio SET a = 'x'", "DELETE FROM cambio", "TRUNCATE cambio"):
        with pytest.raises(asyncpg.ObjectNotInPrerequisiteStateError, match="append-only"):
            async with base.transaction():
                await base.execute(sql)
    for malo, error in (((FIN, BTC, "spot", "futuros", 0, 1), asyncpg.UniqueViolationError), ((FIN, BTC, "spot", "spot", 0, 1), asyncpg.CheckViolationError),
                        ((datetime.now(UTC) + HORA, BTC, "a", "b", 0, 1), asyncpg.CheckViolationError), ((FIN, BTC, "a", "b", 2, 2), asyncpg.CheckViolationError),
                        ((FIN, "NADA", "a", "b", 0, 2), asyncpg.ForeignKeyViolationError)):
        with pytest.raises(error):
            async with base.transaction():
                await base.execute(alta, *malo)
    await base.execute(alta, FIN, BTC, "spot", "spot", 0, 2)
    assert len(await filas(base)) == 2


# ------------------------------------------------------------------------------------------- a su hora, tarde, repetida, parada
async def test_un_salto_del_oi_en_monedas(base):
    """El 3 % mas de contratos sale una vez, a su hora, con su cuenta; repetir la vuelta o arrancar de nuevo no añade nada."""
    await planta_oi(base, llano(salto=1))
    p = P.Pasada()
    assert await p.vuelta(base, (BTC, ETH), ahora=FIN + timedelta(seconds=40)) == 1
    (f,) = await filas(base)
    caso = P.json.loads(f["caso"])
    assert lo_justo(f) == (FIN, "normal", "sube", 1, "a_su_hora") and f["symbol"] == BTC and f["lado"] == 0
    assert caso["cambio_pct"] == pytest.approx(3.0, abs=0.1) and caso["z"] > 4 and f["n"] >= 4320 and caso["logica"] == k.LOGICA
    assert f["escrito_en"] > f["conocido_en"]
    assert await p.vuelta(base, (BTC,), ahora=FIN + timedelta(seconds=100)) == 0
    assert await P.Pasada().vuelta(base, (BTC,), ahora=FIN + timedelta(seconds=100)) == 0


async def test_un_cambio_de_precio_no_es_un_cambio_de_contratos(base):
    """El precio se dobla en 5 min y las monedas son las mismas: oi_usd se dobla y no sale nada."""
    await planta_oi(base, llano(), marca=lambda i: 200.0 if i >= 16 * 288 else 100.0)
    assert await P.Pasada().vuelta(base, (BTC,), ahora=FIN + timedelta(seconds=40)) == 0


async def test_una_parada_de_cinco_horas(base):
    """La pasada se para cinco horas: al volver, el cambio de en medio entra con su hora de verdad y como tarde."""
    await planta_oi(base, llano(salto=36))
    p, salto = P.Pasada(), FIN - 35 * 5 * MIN
    assert await p.vuelta(base, (BTC,), ahora=FIN - 5 * HORA) == 0
    assert await p.vuelta(base, (BTC,), ahora=FIN + 40 * timedelta(seconds=1)) == 1
    assert [lo_justo(f) for f in await filas(base)] == [(salto, "normal", "sube", 1, "tarde")]


async def test_el_reloj_vuelve_atras(base):
    await planta_oi(base, llano(salto=12))
    p = P.Pasada()
    assert await p.vuelta(base, (BTC,), ahora=FIN) == 1
    antes = await filas(base)
    for t in (FIN - 3 * HORA, FIN - 30 * MIN, FIN - 56 * MIN, FIN, FIN + MIN):
        assert await p.vuelta(base, (BTC,), ahora=t) == 0
    assert await filas(base) == antes


async def test_un_dato_que_llega_tarde(base):
    """A las lecturas de la hora del salto les cuesta dos horas llegar: la clase queda sin dato y, al llegar, el cambio es tarde."""
    v = llano(salto=30)
    await planta_oi(base, [x if len(v) - 36 > i else None for i, x in enumerate(v)])
    p = P.Pasada()
    assert await p.vuelta(base, (BTC,), ahora=FIN - HORA) == 0
    assert ("salto_oi", int((FIN - 35 * 5 * MIN).timestamp()), None, k.MOTIVOS["l"]) in await sin_mirar(base)
    await planta_oi(base, [x if len(v) - 36 <= i else None for i, x in enumerate(v)])
    assert await p.vuelta(base, (BTC,), ahora=FIN + 40 * MIN) == 1
    assert [lo_justo(f) for f in await filas(base)] == [(FIN - 29 * 5 * MIN, "normal", "sube", 1, "tarde")]


async def test_un_dato_corregido_anade_una_version(base):
    """El salto era un fallo de la fuente. Al corregirlo, la fila escrita no se toca: entra la version 2, que se queda donde estaba."""
    await planta_oi(base, llano(dias=36, salto=1), fin=FIN)
    p = P.Pasada()
    await base.execute("SELECT 1")
    await p.vuelta(base, (BTC,), ahora=FIN + timedelta(seconds=40))
    (v1,) = await filas(base)
    await base.execute("DELETE FROM derivados_vivo WHERE ts > $1", FIN - MIN)
    await planta_oi(base, [1000.0], fin=FIN)
    assert await p.vuelta(base, (BTC,), ahora=FIN + 2 * MIN) == 0  # la marca ya se juzgo: se mira en el repaso
    assert await p.vuelta(base, (BTC,), ahora=FIN + HORA + 30 * MIN) == 1
    tabla = await filas(base)
    assert tabla[0] == v1 and lo_justo(tabla[1]) == (FIN, "normal", "normal", 2, "reparada") and P.json.loads(tabla[1]["caso"])["anula"] == 1
    assert await P.Pasada().vuelta(base, (BTC,), ahora=FIN + HORA + 31 * MIN) == 0


async def test_dos_vueltas_a_la_vez():
    """Dos procesos: uno tiene el cerrojo y el otro no hace nada; y si el cerrojo no estuviera, la clave deja una fila."""
    url = os.environ["TEST_DATABASE_URL"]
    a, b = await asyncpg.connect(url), await asyncpg.connect(url)
    try:
        await planta_cobertura(a, (FIN - 60 * MIN, FIN))
        t = a.transaction()
        await t.start()
        assert await P.Pasada().vuelta(a, (BTC,), ahora=FIN + MIN) == 1
        assert await P.Pasada().vuelta(b, (BTC,), ahora=FIN + MIN) == 0
        await t.rollback()
        assert sorted(await asyncio.gather(*(P.Pasada().vuelta(c, (BTC,), ahora=FIN + MIN) for c in (a, b)))) == [0, 1]
        assert await b.fetchval(P.INSERTA_SQL, int((FIN - 55 * MIN).timestamp()), BTC, "hueco", "con datos", "sin datos de 1 de 9", 0, "x", 1, "{}", 1) is None
        assert len(await filas(a)) == 1
    finally:
        await a.execute("ALTER TABLE cambio DISABLE TRIGGER USER; DELETE FROM cambio; ALTER TABLE cambio ENABLE TRIGGER USER")
        await a.execute("DELETE FROM orderflow_cobertura; DELETE FROM cambio_estado")
        await a.close()
        await b.close()


# ------------------------------------------------------------------------------------------------ todas las fuentes, y sin ellas
async def planta_flujo(c, horas=16 * 24, fin=FIN):
    """Velas de 5 min, contado por minuto, cobertura y pagos: los futuros empujan hasta cuatro horas antes del final; luego, el contado."""
    n = horas * 12
    velas, spot = [], []
    for i in range(n):
        ts, onda = fin - (n - i) * 5 * MIN, k.math.sin(i / 97.0)
        fuerte = i >= n - 48
        d, ds = (20.0 * onda, 400.0) if fuerte else (150.0 * onda, 30.0 * k.math.cos(i / 61.0))
        velas.append((ts, 100.0 + onda, 100.2 + onda, 99.8 + onda, 100.0 + onda, 1000.0, (1000.0 + d) / 2))
        spot += [(ts + j * MIN, max(ds, 0) * 20 + 500, max(-ds, 0) * 20 + 500) for j in range(5)]
    await c.executemany(f"INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) VALUES ($1, '{BTC}', '5min', $2, $3, $4, $5, $6, $7, 1, 1)",
                        velas)
    await c.executemany("INSERT INTO spot_trades_agg(ts, symbol, exchange, interval, buy_vol_usd, sell_vol_usd, inst_buy_usd, inst_sell_usd, mid_buy_usd, mid_sell_usd, "
                        "retail_buy_usd, retail_sell_usd, trade_count, venue_count, covered_seconds) VALUES ($1, 'BTC', 'binance', '1min', $2, $3, 0, 0, 0, 0, 0, 0, 1, 1, 60)", spot)


async def test_quien_empuja_minuto_a_minuto_igual_que_de_una_vez(base):
    """Cuatro horas de vueltas de verdad, cada cinco minutos, dejan las mismas filas que una vuelta al final (menos cuando se escribieron)."""
    await planta_flujo(base)
    p, ahora = P.Pasada(), FIN - 4 * HORA
    while ahora <= FIN:
        await p.vuelta(base, (BTC,), ahora=ahora + timedelta(seconds=40))
        ahora += 5 * MIN
    poco = await filas(base, extra="AND version = 1")
    assert any(f["clase"] == "empuja" and f["a"] == "spot" for f in poco)
    assert all(P.json.loads(f["caso"])["motivo"] == "a_su_hora" for f in poco if f["conocido_en"] > FIN - 4 * HORA)
    await base.execute("ALTER TABLE cambio DISABLE TRIGGER USER; DELETE FROM cambio; ALTER TABLE cambio ENABLE TRIGGER USER")
    await P.Pasada().vuelta(base, (BTC,), ahora=FIN + timedelta(seconds=40))

    def cual(f):
        return (f["clase"], f["conocido_en"], f["de"], f["a"], f["lado"], f["n"])

    assert {cual(f) for f in poco} == {cual(f) for f in await filas(base)}


async def test_el_corte_de_la_lectura(base):
    """Lo que se conoce despues de `ahora` no entra en la lectura, este donde este."""
    await planta_flujo(base, horas=48)
    await planta_oi(base, llano(dias=2))
    ahora = FIN - 3 * HORA
    desde = (ahora - DIA,) * 5 + (ahora - 3 * DIA, ahora - DIA, ahora.date())
    filas_ = await base.fetch(P.LECTURA_SQL + P.SIN_GIROS_SQL, BTC, "BTC", ahora, *desde)
    por = {}
    for f in filas_:
        por.setdefault(f["que"], []).append(f["t"])
    corte = int(ahora.timestamp())
    assert {"vela", "spot", "oi"} <= set(por) and all(max(por[q]) + 300 == corte for q in ("vela", "spot", "oi"))


async def test_los_bordes_de_lo_que_vale_como_dato(base):
    """El OI vale si se recibio antes de la marca y no tiene mas de 2 minutos; una vela de contado, con sus 5 minutos de 54 s o mas."""
    marca = [FIN - 5 * j * MIN for j in range(6)]
    un = timedelta(microseconds=1)
    await base.executemany("INSERT INTO derivados_vivo(ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto, funding_proximo) "
                           "VALUES ($1, $2, $3, 'BTC', $4, 1, 1, 1, 0, $1)",
                           [(marca[0] - MIN, marca[0], "binance_usdm", 1.0), (marca[0] - un, marca[0] + un, "binance_usdm", 2.0),  # recibida despues
                            (marca[1] - 2 * MIN, marca[1], "binance_usdm", 3.0), (marca[2] - 2 * MIN - un, marca[2], "binance_usdm", 4.0),  # vieja
                            (marca[3] - MIN, marca[3], "bybit_linear", 5.0), (marca[4], marca[4], "binance_usdm", 6.0)])  # otra bolsa; en la marca
    faltan = {(1, 2): None, (2, 0): 53, (3, 4): 54}  # (vela, minuto) -> segundos cubiertos; None, sin fila
    await base.executemany("INSERT INTO spot_trades_agg(ts, symbol, exchange, interval, buy_vol_usd, sell_vol_usd, inst_buy_usd, inst_sell_usd, "
                           "mid_buy_usd, mid_sell_usd, retail_buy_usd, retail_sell_usd, trade_count, venue_count, covered_seconds) "
                           "VALUES ($1, 'BTC', 'binance', '1min', 3, 1, 0, 0, 0, 0, 0, 0, 1, 1, $2)",
                           [(marca[j] - (5 - m) * MIN, faltan.get((j, m), 60)) for j in range(5) for m in range(5) if faltan.get((j, m), 60)])
    leidas = await base.fetch(P.LECTURA_SQL + P.SIN_GIROS_SQL, BTC, "BTC", FIN, *(FIN - 25 * MIN,) * 5, None, None, None)
    dice = {q: {(int(FIN.timestamp()) - f["t"]) // 300 - 1: f["x"][0] for f in leidas if f["que"] == q} for q in ("oi", "spot")}
    assert dice == {"oi": {0: 1.0, 1: 3.0}, "spot": {0: 10.0, 3: 10.0, 4: 10.0}}


async def test_hueco_por_bolsa_y_funding(base):
    """Deribit calla 20 minutos (las demas no) y el pago pasa a negativo: una linea del corte (volver no es otra) y un cambio de signo, con sus horas."""
    calla = (FIN - 60 * MIN, FIN - 40 * MIN)
    await planta_cobertura(base, calla)
    pago = datetime.fromtimestamp((int(FIN.timestamp()) - 3900) // 28800 * 28800, UTC)
    await base.executemany(f"INSERT INTO funding_rate(ts, symbol, interval, fr_open, fr_high, fr_low, fr_close) VALUES ($1, '{BTC}', '5min', $2, $2, $2, $2)",
                           [(pago - j * 8 * HORA + 45 * MIN, -0.001 if j == 0 else 0.0009 if j == 1 else 0.001) for j in range(6)])
    await P.Pasada().vuelta(base, (BTC,), ahora=FIN + 3 * MIN)
    assert [(f["clase"], f["conocido_en"], f["a"]) for f in await filas(base)] == [
        ("funding_signo", pago + 65 * MIN, "negativo"),
        ("hueco", calla[0] + 5 * MIN, "sin datos de 1 de 9")]


async def test_las_ordenes_grandes_de_la_base(base):
    """Las horas selladas con sus compras menos ventas por escalon; una hora sellada sin ordenes es un 0 medido, y una perdida, nada."""
    horas = [FIN - j * HORA for j in range(1, 5)]
    await base.executemany("INSERT INTO orderflow_orden_hecha(ts, symbol, filas, perdida) VALUES ($1, 'BTC', $2, $3)",
                           [(horas[0], 3, False), (horas[1], 0, False), (horas[2], None, True), (FIN, 9, False)])
    await base.executemany("INSERT INTO orderflow_orden(ts, venue, symbol, compra, tipo, usd, base, trozos, precio_medio, ts_ultimo, suelo_usd) "
                           "VALUES ($1, $2, 'BTC', $3, 'perp', $4, 1, 1, 1, $1, 1)",
                           [(horas[0], "binance_usdm", True, 1024 ** 2), (horas[0], "binance_usdm", False, 2 ** 20 - 1), (horas[0], "bybit_linear", True, 9e9),
                            (horas[2], "binance_usdm", True, 5e6), (FIN, "binance_usdm", True, 5e6)])
    await base.execute("INSERT INTO orderflow_tamano(dia, venue, symbol, compra, escalon, n, usd) VALUES ($1, 'binance_usdm', 'BTC', true, 40, 5, 1), "
                       "($1, 'binance_usdm', 'BTC', false, 40, 2, 1), ($1, 'okx_swap', 'BTC', true, 40, 9, 1)", FIN.date() - 3 * DIA)
    s = k.Serie(int((FIN - DIA).timestamp()), int(FIN.timestamp()))
    P.carga(s, await base.fetch(P.LECTURA_SQL + P.SIN_GIROS_SQL, BTC, "BTC", FIN, *(FIN - DIA,) * 5, None, None, FIN.date() - 9 * DIA))
    assert s.grandes == {int(horas[0].timestamp()): {40: 2.0 ** 20, 39: 1.0 - 2 ** 20}, int(horas[1].timestamp()): {}}
    assert list(s.tamanos.values()) == [{40: 7.0}]


GIRO_DDL = """CREATE TABLE tendencia_giro (symbol text, marco text, definicion text, conocido_ts timestamptz, version smallint, vale boolean, de text, a text)"""


async def test_la_tendencia_espera_a_su_registro(base):
    """Sin la tabla de T32 no falla y lo dice; con ella, sale lo vigente de su definicion E, y lo que ella retira se retira aqui."""
    p, t = P.Pasada(), FIN - 2 * HORA
    assert await p.vuelta(base, (BTC,), ahora=t) == 0
    assert {x for x in await sin_mirar(base) if x[0].startswith("tendencia")} == {(f"tendencia_{m}", None, None, k.MOTIVOS["r"]) for m in ("1h", "4h", "1d")}
    await base.execute(GIRO_DDL)
    alta = f"INSERT INTO tendencia_giro VALUES ('{BTC}', $1, $2, $3, $4, $5, $6, $7)"
    await base.executemany(alta, [("1h", "E", t, 1, True, "baja", "sube"), ("1h", "D", t, 1, True, "sube", "baja"), ("15m", "E", t, 1, True, "baja", "sube"),
                                  ("4h", "E", t, 1, True, "baja", "sube"), ("4h", "E", t, 2, False, "baja", "sube")])
    assert await p.vuelta(base, (BTC,), ahora=t + MIN) == 1
    assert [(f["clase"], *lo_justo(f)) for f in await filas(base)] == [("tendencia_1h", t, "baja", "sube", 1, "a_su_hora")]
    por = {x[3] for x in await sin_mirar(base) if x[0].startswith("tendencia") and x[2] is None}  # esta el registro, pero no el lector con que comprobar que avanza
    assert por == {"no se puede comprobar que el registro de tendencias avanza"}
    await base.execute(alta, "1h", "E", t, 2, False, "baja", "sube")
    assert await p.vuelta(base, (BTC,), ahora=t + 90 * MIN) == 1
    assert (await filas(base))[1]["a"] == "baja"


async def test_un_fallo_no_sale_de_la_pasada(base):
    """Un fallo se apunta en cambio_estado y se olvida la memoria; no lo ve quien la llama."""

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield base

    p = P.Pasada()
    p.monedas[BTC] = "de antes"
    await base.execute("SAVEPOINT x")
    malo = SimpleNamespace(SYMBOLS=(BTC,))
    await p.vuelta_segura(Pool(), malo)
    assert p.monedas == {}
    assert await base.fetchval("SELECT fallo FROM cambio_estado WHERE mirado_en IS NULL AND now() - fallo_desde < interval '1 minute'") == "AttributeError"
    await p.vuelta_segura(Pool(), malo)
    assert await base.fetchval("SELECT fallo IS NULL AND fallo_desde IS NULL AND mirado_en IS NOT NULL FROM cambio_estado")


# ------------------------------------------------------------------------------------------------------------------- la ruta
@pytest.fixture
async def cliente(base, monkeypatch):
    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield base

    monkeypatch.setattr(api, "SETTINGS", api.SETTINGS.model_copy(update={"API_INTERNAL_TOKEN": "t"}))
    monkeypatch.setattr(api.app.state, "pool", Pool(), raising=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost", headers={"X-Internal-Token": "t"}) as c:
        yield c


async def apunta(c, ts, clase, de, a, lado, version=1, caso="{}"):
    return await c.fetchval(P.INSERTA_SQL, int(ts.timestamp()), BTC, clase, de, a, lado, "prueba", 7, caso, version)


async def test_la_ruta_dice_todo_lo_que_hay(base, cliente):
    await apunta(base, FIN - 61 * MIN, "pasivo_4h", "neutral", "distribucion", -1)
    fuera = await apunta(base, FIN - 60 * MIN, "pasivo_1h", "neutral", "distribucion", -1)
    sube = await apunta(base, FIN, "tendencia_1h", "baja", "sube", 1)
    otros = [await apunta(base, FIN + i * MIN, "empuja", "spot", "futuros", 0) for i in range(1, 5)]
    await apunta(base, FIN + 6 * MIN, "salto_oi", "normal", "sube", 0, caso='{"cambio_pct": 3.0}')
    retirada = await apunta(base, FIN + 6 * MIN, "salto_oi", "normal", "normal", 0, version=2)
    await base.execute("INSERT INTO cambio_estado(symbol, mirado_en, sin_mirar) VALUES ($1, now(), $2::text::jsonb)", BTC, P.json.dumps(
        [{"clase": "ballena", "desde": int(FIN.timestamp()), "hasta": None, "motivo": "x"}, {"clase": "tendencia_1d", "desde": None, "hasta": None, "motivo": "y"}]))
    d = (await cliente.get(RUTA, params={"symbol": "btc", "desde": (FIN + 10 * MIN).isoformat()})).json()
    assert d["symbol"] == BTC and d["desde"] == k.iso(int(FIN.timestamp())) and d["tope_por_hora"] == 3
    assert [c["id"] for c in d["cambios"]] == [sube, *otros[:2]]
    uno = d["cambios"][0]
    assert uno["contradice"] == [fuera] and uno["aviso_en_contra"] == f"Hay otro aviso en contra a las {FIN - HORA:%H:%M} UTC. Se enseñan los dos."
    assert uno["n"] == 7 and uno["fuente"] == "prueba" and uno["clase_medida"] == "RUIDO" and uno["medido"]["n"] == 1418 and uno["lado"] == 1
    assert uno["hora"] <= uno["escrito_en"] and "no adelanta" in uno["texto"]
    assert d["mas"] == [{"hora": k.iso(int(FIN.timestamp())), "n": 2, "ids": otros[2:], "clases": ["empuja"], "texto": "y 2 cambios más"}]
    assert [r["id"] for r in d["retirados"]] == [retirada]
    assert d["sin_mirar"] == [{"clase": "tendencia_1d", "desde": None, "hasta": None, "motivo": "y"},
                              {"clase": "ballena", "desde": k.iso(int(FIN.timestamp())), "hasta": None, "motivo": "x"}]
    al_reves = (await cliente.get(RUTA, params={"symbol": "BTC", "desde": (FIN - HORA).isoformat(), "clases": "pasivo"})).json()
    assert [(c["id"], c["contradice"]) for c in al_reves["cambios"] if c["id"] == fuera] == [(fuera, [sube])]
    assert {c["clase"] for c in al_reves["cambios"]} == {"pasivo_1h"} and al_reves["clases"] == ["pasivo_1h", "pasivo_4h", "pasivo_8h"]


@pytest.mark.parametrize(("viejo", "estado", "motivo"), [(None, None, "no ha corrido nunca"), (301, None, "parada"), (299, None, None), (5, "Fallo", "fallando")])
async def test_si_la_pasada_no_corre_no_se_mira_nada(base, cliente, viejo, estado, motivo):
    if viejo is not None:
        await base.execute("INSERT INTO cambio_estado(symbol, mirado_en, fallo_desde, fallo) VALUES ($1, now() - make_interval(secs => $2), "
                           "CASE WHEN $3::text IS NOT NULL THEN now() - interval '5 hours' END, $3)", BTC, viejo, estado)
    d = (await cliente.get(RUTA, params={"symbol": "BTC"})).json()
    assert d["cambios"] == [] == d["mas"]
    assert [x["clase"] for x in d["sin_mirar"]] == (list(k.CLASES) if motivo else [])
    assert all(motivo in x["motivo"] and x["hasta"] is None for x in d["sin_mirar"])
    if viejo is not None and motivo:  # desde la ultima buena si esta parada; desde el primer fallo si falla, no desde el ultimo
        hace = {datetime.now(UTC) - datetime.fromisoformat(x["desde"]) for x in d["sin_mirar"]}
        assert max(hace) - (5 * HORA if estado else viejo * timedelta(seconds=1)) < timedelta(seconds=20) and len({x["desde"] for x in d["sin_mirar"]}) == 1


@pytest.mark.parametrize(("params", "estado"), [
    ({}, 422), ({"symbol": "XXX"}, 404), ({"symbol": "BTC", "clases": "nada"}, 422), ({"symbol": "BTC", "otro": "1"}, 422),
    ({"symbol": "BTC", "desde": "2026-12-01T00:00:00"}, 422), ({"symbol": "BTC", "desde": "2020-01-01T00:00:00Z"}, 422),
    ({"symbol": "BTC", "desde": "2999-01-01T00:00:00Z"}, 422), ({"symbol": "BTC", "clases": "hueco,empuja"}, 200)])
async def test_lo_que_no_se_reconoce(cliente, params, estado):
    r = await cliente.get(RUTA, params=params)
    assert r.status_code == estado and (estado != 200 or len(r.json()["clases"]) == 2)

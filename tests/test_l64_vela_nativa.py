"""L64: una vela de 4 h que el hueco declarado deja sin precio se sirve con la nativa del proveedor, y dice que lo es.

Un minuto ausente en la fuente dejaba nula para siempre la vela de 4 h de /api/ohlcv, con la vela entera del proveedor
guardada en ohlcv '4hour' (daily_agg). Aqui la nativa lleva OTRO precio que los minutos (en la muestra de produccion son
iguales, 123 de 123) para que se vea de cual sale cada cifra.

L64-R: la nativa solo entra si demuestra que trae mas que nuestros minutos (11 de 26 en produccion eran la misma vela
a medias), o si los tenemos todos y es igual a ellos.
"""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest
from fastapi.encoders import jsonable_encoder
from reloj_fijo import RelojFijo

import app.api as api
from app.diario.velas import filas_a_velas
from app.ingest import upsert_ohlcv
from app.rutas import series as rutas_series

BTC, ETH = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A"
MIN, H4 = timedelta(minutes=1), timedelta(hours=4)
OHLC = ("open", "high", "low", "close")
MINUTO = (100.0, 101.0, 99.0, 100.5)
NATIVA = (200.0, 203.0, 198.0, 201.0)
CERRADAS = 9  # velas cerradas plantadas, de la 9 (la primera que se pide) a la 1 (la ultima); la 0 es la que esta en curso


class _Conn:
    """La conexion de verdad, apuntando las sentencias que pasan por fetch."""

    def __init__(self, conn) -> None:
        self.conn, self.sql = conn, []

    async def fetch(self, sql, *args):
        self.sql.append(sql)
        return await self.conn.fetch(sql, *args)

    def __getattr__(self, nombre):
        return getattr(self.conn, nombre)


class _Pool:
    def __init__(self, conn) -> None:
        self.conn = conn

    def acquire(self):
        conn = self.conn

        class Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *_):
                return False

        return Ctx()


class Banco:
    def __init__(self, conn) -> None:
        self.conn = _Conn(conn)
        ahora = int(datetime.now(UTC).timestamp())
        self.t0 = datetime.fromtimestamp(ahora - ahora % 14400, tz=UTC)
        self.fijo = self.t0 + timedelta(minutes=10)

    def vela(self, k: int) -> datetime:
        """Inicio de la vela de 4 h que hace k (0 = la que esta en curso)."""
        return self.t0 - k * H4

    async def minutos(self, symbol: str, sin: tuple[datetime, ...] = ()) -> None:
        await self.conn.execute(
            """INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
               SELECT t,$1,'1min',$5,$6,$7,$8,10,6,3,1 FROM generate_series($2::timestamptz,$3::timestamptz,'1 minute') t
               WHERE t <> ALL($4::timestamptz[])""",
            symbol, self.vela(CERRADAS), self.t0 + MIN, list(sin), *MINUTO,
        )

    async def nativa(self, symbol: str, *cuales: int, precio=NATIVA, intervalo: str = "4hour", paso=H4,
                     volumen: float = 2400) -> None:
        """Por el escritor de verdad (el de daily_agg): repetirla reescribe la fila."""
        o, h, lo, c = precio
        velas = [{"t": int((self.t0 - k * paso).timestamp()), "o": o, "h": h, "l": lo, "c": c, "v": volumen, "bv": 1400,
                  "tx": 700, "btx": 300} for k in cuales]
        dia = int(self.t0.timestamp())
        assert await upsert_ohlcv(self.conn, {symbol: velas}, {symbol: symbol}, dia - 9 * 86400, dia + 86400,
                                  intervalo) == len(cuales)

    async def hueco(self, symbol: str, ini: datetime, fin: datetime, status: str = "unresolved") -> None:
        cerrado = None if status == "unresolved" else fin + H4
        await self.conn.execute(
            """INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts,
                 expected_cadence, evidence_type, detection_reason, detection_source, status, resolved_at, recovered_at,
                 resolution_reason, recovery_metadata)
               VALUES('ohlcv_1min','cadence','binance','perpetual',$1,'1min',$2,$3,'1 minute','missing_interval','L64',
                 'ingest_cadence',$4,$5,NULL,$6,'{"method": "source_absence"}'::jsonb)""",
            symbol, ini, fin, status, cerrado, None if cerrado is None else "la fuente no lo publica",
        )

    async def quita(self, symbol: str, t: datetime) -> None:
        assert await self.conn.execute("DELETE FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts=$2",
                                       symbol, t) == "DELETE 1"

    async def rompe(self, symbol: str, *cuales: int) -> None:
        """Quita un minuto de en medio de cada vela y lo declara, como hace la ingesta."""
        for k in cuales:
            t = self.vela(k) + 141 * MIN
            await self.quita(symbol, t)
            await self.hueco(symbol, t, t + MIN)

    async def pide(self, symbol: str = BTC, interval: str = "4hour", limit: int = 10) -> dict:
        self.conn.sql.clear()
        r = await rutas_series.ohlcv(SimpleNamespace(app=api.app), symbol, interval=interval, limit=limit)
        return json.loads(json.dumps(jsonable_encoder(r)))

    def fila(self, r: dict, k: int) -> dict:
        t = self.vela(k)
        filas = [f for f in r["rows"] if datetime.fromisoformat(f["bucket"]) == t]
        assert len(filas) == 1, f"{len(filas)} filas de la vela {t}"
        return filas[0]


@pytest.fixture
async def banco(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn)
    tr = conn.transaction()  # todo se deshace: la base del proceso queda como estaba
    await tr.start()
    try:
        await conn.execute("SET LOCAL TIME ZONE 'UTC'")
        await RelojFijo(monkeypatch, await conn.fetchval("SELECT now()")).en(conn)
        await conn.execute("DELETE FROM ohlcv")
        await conn.execute("DELETE FROM data_gap")
        for symbol, base in ((BTC, "BTC"), (ETH, "ETH")):
            await conn.execute("INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING", base)
            await conn.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,$2) ON CONFLICT DO NOTHING", symbol, base)
        b = Banco(conn)
        original = rutas_series.lo_pedido

        async def a_hora_fija(*args, **kw):
            return await original(*args, **{**kw, "ahora": b.fijo})

        monkeypatch.setattr(rutas_series, "lo_pedido", a_hora_fija)  # age_seconds no baila entre dos llamadas
        monkeypatch.setattr(api.app.state, "pool", _Pool(b.conn), raising=False)
        yield b
    finally:
        await tr.rollback()
        await conn.close()


def _precio(fila: dict) -> tuple:
    return tuple(fila[k] for k in OHLC)


def _es_nula(fila: dict) -> bool:
    return _precio(fila) == (None,) * 4 and fila["volume_usd"] is None and "fuente" not in fila


@pytest.mark.asyncio
@pytest.mark.parametrize("k", [CERRADAS, 3, 1], ids=["primera", "en_medio", "ultima_cerrada"])
async def test_la_vela_enmascarada_se_sirve_con_la_nativa(banco, k) -> None:
    await banco.minutos(BTC)
    await banco.rompe(BTC, k)
    antes = await banco.pide()
    assert _es_nula(banco.fila(antes, k)) and "nativas" not in antes  # aun sin nativa guardada: sin precio
    await banco.nativa(BTC, *range(CERRADAS + 1))
    r = await banco.pide()
    fila = banco.fila(r, k)
    assert _precio(fila) == NATIVA
    assert fila["fuente"] == "nativa"
    assert r.get("nativas") == [fila["bucket"]]  # el mismo texto que rows[].bucket
    # Lo que sale de los minutos no cambia: sin volumen en usd, sin cobertura, y el hueco sigue declarado.
    assert fila["volume_usd"] is None
    vieja = banco.fila(antes, k)
    assert {c: v for c, v in fila.items() if c not in (*OHLC, "fuente")} == {
        c: v for c, v in vieja.items() if c not in OHLC}
    assert fila["is_complete"] is False and float(fila["coverage_pct"]) == 0.0
    assert r["data_gaps"] == antes["data_gaps"] and r["data_gaps"]["status"] == "declared"
    assert len(r["data_gaps"]["declared"]) == 1 and r["coverage"] == antes["coverage"]
    # Las demas, las de siempre: ni precio nativo ni marca.
    assert [f for f in r["rows"] if f is not fila] == [f for f in antes["rows"] if f is not vieja]
    assert all(_precio(f) == MINUTO for f in r["rows"] if f is not fila)


@pytest.mark.asyncio
async def test_varias_enmascaradas_y_un_hueco_archivado(banco) -> None:
    await banco.minutos(BTC)
    await banco.rompe(BTC, 4)
    await banco.quita(BTC, banco.vela(2))
    await banco.hueco(BTC, banco.vela(2), banco.vela(2) + MIN, status="unrecoverable")
    await banco.nativa(BTC, 1, 3, 0, 4, 2, 5)  # en desorden
    r = await banco.pide()
    assert r.get("nativas") == [banco.fila(r, 4)["bucket"], banco.fila(r, 2)["bucket"]]
    assert [f.get("fuente") for f in r["rows"]] == [None] * 5 + ["nativa", None, "nativa", None, None]


@pytest.mark.asyncio
async def test_sin_la_nativa_de_ese_inicio_sigue_nula(banco) -> None:
    await banco.minutos(BTC)
    await banco.rompe(BTC, 3)
    await banco.nativa(BTC, 5, 4, 2, 1, 0)
    r = await banco.pide()
    assert _es_nula(banco.fila(r, 3)) and "nativas" not in r


@pytest.mark.asyncio
async def test_guardada_antes_de_su_cierre_no_se_usa_hasta_que_llega_la_siguiente(banco) -> None:
    """La ultima cerrada con su foto a medias: el reloj ya la da por cerrada, la tabla no sabe cuando se escribio."""
    await banco.minutos(BTC)
    await banco.rompe(BTC, 1)
    a_medias = (200.0, 201.0, 199.5, 200.2)
    await banco.nativa(BTC, 5, 4, 3, 2)
    await banco.nativa(BTC, 1, precio=a_medias)
    r = await banco.pide()
    assert banco.fila(r, 1)["is_closed"] is True
    assert _es_nula(banco.fila(r, 1)) and "nativas" not in r
    # Una posterior que no es la siguiente no lo prueba: la contigua es la que viene en la misma respuesta.
    await banco.nativa(BTC, -1)
    assert _es_nula(banco.fila(await banco.pide(), 1))
    await banco.nativa(BTC, 1, 0)  # la hora siguiente: la misma respuesta reescribe la nuestra y trae la que empieza
    r = await banco.pide()
    assert _precio(banco.fila(r, 1)) == NATIVA and r.get("nativas") == [banco.fila(r, 1)["bucket"]]
    assert await banco.pide() == r  # repetir no cambia nada


@pytest.mark.asyncio
async def test_la_vela_en_curso_no_se_sirve_nativa(banco) -> None:
    await banco.minutos(BTC)
    await banco.hueco(BTC, banco.t0, banco.t0 + MIN)
    await banco.nativa(BTC, *range(CERRADAS + 1))
    assert _es_nula(banco.fila(await banco.pide(), 0))
    await banco.nativa(BTC, -1)  # ni aunque hubiera una fila con la hora de la siguiente
    r = await banco.pide()
    assert banco.fila(r, 0)["is_closed"] is False
    assert _es_nula(banco.fila(r, 0)) and "nativas" not in r


@pytest.mark.asyncio
async def test_el_borde_del_hueco_decide_que_vela_se_cambia(banco) -> None:
    """Semiabierto: el hueco que acaba en el inicio de la 2 es de la 3; con un minuto mas toca las dos."""
    await banco.minutos(BTC, sin=(banco.vela(2) - MIN, banco.vela(2)))
    await banco.nativa(BTC, *range(CERRADAS + 1))
    await banco.hueco(BTC, banco.vela(2) - MIN, banco.vela(2))
    r = await banco.pide()
    assert r.get("nativas") == [banco.fila(r, 3)["bucket"]] and _precio(banco.fila(r, 2)) == MINUTO
    await banco.hueco(BTC, banco.vela(2) - MIN, banco.vela(2) + MIN)
    r = await banco.pide()
    assert r.get("nativas") == [banco.fila(r, 3)["bucket"], banco.fila(r, 2)["bucket"]]


@pytest.mark.asyncio
async def test_dos_simbolos_no_se_prestan_velas(banco) -> None:
    for s in (BTC, ETH):
        await banco.minutos(s)
        await banco.rompe(s, 3)
    await banco.nativa(BTC, *range(CERRADAS + 1))
    await banco.nativa(ETH, 3)  # la de ETH, sin su siguiente: la de BTC no vale de prueba
    assert _precio(banco.fila(await banco.pide(BTC), 3)) == NATIVA
    assert _es_nula(banco.fila(await banco.pide(ETH), 3))
    propia = (20.0, 21.0, 19.0, 20.5)
    await banco.nativa(ETH, 3, 2, precio=propia)
    assert _precio(banco.fila(await banco.pide(ETH), 3)) == propia
    assert _precio(banco.fila(await banco.pide(BTC), 3)) == NATIVA


@pytest.mark.asyncio
async def test_un_intervalo_sin_serie_nativa_sigue_nulo(banco) -> None:
    """El '5min' guardado lo hacemos nosotros con los mismos minutos, y a 1 h no hay ninguna."""
    await banco.minutos(BTC)
    await banco.rompe(BTC, 1)
    await banco.nativa(BTC, *range(CERRADAS + 1))
    await banco.nativa(BTC, *range(60), intervalo="5min", paso=5 * MIN)
    for intervalo, limite in (("1hour", 24), ("5min", 60)):
        r = await banco.pide(interval=intervalo, limit=limite)
        nulas = [f for f in r["rows"] if f["close"] is None]
        assert len(nulas) == 1 and _es_nula(nulas[0]) and "nativas" not in r


@pytest.mark.asyncio
async def test_sin_nada_enmascarado_la_respuesta_no_cambia_ni_pregunta_mas(banco) -> None:
    await banco.minutos(BTC, sin=(banco.vela(3) + 7 * MIN,))  # falta sin declarar: hoy se sirve corta, y asi sigue
    sin_nativas = await banco.pide()
    sentencias = list(banco.conn.sql)
    await banco.nativa(BTC, *range(CERRADAS + 1))
    con_nativas = await banco.pide()
    assert json.dumps(con_nativas) == json.dumps(sin_nativas)
    assert banco.conn.sql == sentencias and not any("n.open" in s for s in sentencias)
    assert set(con_nativas) == {"symbol", "interval", "rows", "coverage", "data_gaps"}
    assert _precio(banco.fila(con_nativas, 3)) == MINUTO and banco.fila(con_nativas, 3)["sample_count"] == 239


@pytest.mark.asyncio
async def test_el_diario_recibe_las_mismas_velas_que_antes(banco) -> None:
    """app/diario/velas.py es el lector de 4 h de la ruta: pide 99 % de minutos y la nativa declara 0."""
    await banco.minutos(BTC)
    await banco.rompe(BTC, 3)
    antes = filas_a_velas((await banco.pide())["rows"], "4hour")
    await banco.nativa(BTC, *range(CERRADAS + 1))
    r = await banco.pide()
    assert r.get("nativas") and filas_a_velas(r["rows"], "4hour") == antes
    assert len(antes) == CERRADAS - 1


# L64-R, 1 · la nativa tiene que traer mas que lo nuestro. Con un minuto menos, los nuestros suman 239 x 10 = 2390.
@pytest.mark.asyncio
@pytest.mark.parametrize(("volumen", "entra"), [
    (2389.999, False), (2390, False), (2390.001, True),  # una milesima a cada lado
    (2390.0000000004, False), (2389.9999999996, False),  # el resto de sumar flotantes no es volumen
])
async def test_a_medias_la_nativa_solo_entra_con_mas_volumen_que_nuestros_minutos(banco, volumen, entra) -> None:
    await banco.minutos(BTC)
    await banco.rompe(BTC, 3)
    antes = await banco.pide()
    await banco.nativa(BTC, *range(CERRADAS + 1), volumen=volumen)
    r = await banco.pide()
    if entra:
        assert _precio(banco.fila(r, 3)) == NATIVA and r.get("nativas") == [banco.fila(r, 3)["bucket"]]
    else:
        assert r == antes and _es_nula(banco.fila(r, 3))


@pytest.mark.asyncio
@pytest.mark.parametrize(("precio", "volumen", "entra"), [
    (MINUTO, 2400, True), (MINUTO, 2400.0000000004, True),
    (MINUTO, 2399.999, False), (MINUTO, 2400.001, False),
    ((100.1, 101.0, 99.0, 100.5), 2400, False), ((100.0, 101.1, 99.0, 100.5), 2400, False),
    ((100.0, 101.0, 98.9, 100.5), 2400, False), ((100.0, 101.0, 99.0, 100.4), 2400, False),
])
async def test_con_los_240_minutos_y_un_hueco_viejo_la_nativa_tiene_que_ser_igual(banco, precio, volumen, entra) -> None:
    await banco.minutos(BTC)
    await banco.hueco(BTC, banco.vela(3) + 9 * MIN, banco.vela(3) + 10 * MIN)
    antes = await banco.pide()
    await banco.nativa(BTC, *range(CERRADAS + 1), precio=precio, volumen=volumen)
    r = await banco.pide()
    if entra:
        assert _precio(banco.fila(r, 3)) == MINUTO and r.get("nativas") == [banco.fila(r, 3)["bucket"]]
        assert banco.fila(r, 3)["fuente"] == "nativa" and r["data_gaps"] == antes["data_gaps"]
    else:
        assert r == antes and _es_nula(banco.fila(r, 3))


@pytest.mark.asyncio
async def test_los_240_se_comparan_en_su_orden_no_en_el_de_llegada(banco) -> None:
    """Abre el primer minuto y cierra el ultimo, aunque el primero se guarde despues que los demas."""
    await banco.minutos(BTC, sin=(banco.vela(3),))
    t = banco.vela(3)
    await banco.hueco(BTC, t, t + MIN)
    precio = (98.0, 101.0, 97.0, 100.5)
    await banco.nativa(BTC, *range(CERRADAS + 1), precio=precio)
    assert _precio(banco.fila(await banco.pide(), 3)) == precio  # 239 minutos: trae 10 mas
    for apertura, esperado in ((98.0, precio), (98.5, (None,) * 4)):
        await banco.conn.execute("DELETE FROM ohlcv WHERE interval='1min' AND ts=$1", t)
        await banco.conn.execute(
            """INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
               VALUES($1,$2,'1min',$3,99,97,98.7,10,6,3,1)""", t, BTC, apertura)
        assert _precio(banco.fila(await banco.pide(), 3)) == esperado


@pytest.mark.asyncio
async def test_un_minuto_de_volumen_cero_es_un_minuto_y_sin_volumen_no_se_guarda(banco) -> None:
    await banco.minutos(BTC)
    await banco.rompe(BTC, 3)
    t = banco.vela(3) + 5 * MIN
    await banco.conn.execute("UPDATE ohlcv SET volume=0, buy_volume=0 WHERE interval='1min' AND ts=$1", t)
    await banco.nativa(BTC, *range(CERRADAS + 1), volumen=2380)
    assert _es_nula(banco.fila(await banco.pide(), 3))
    await banco.nativa(BTC, 3, volumen=2380.001)
    assert _precio(banco.fila(await banco.pide(), 3)) == NATIVA
    with pytest.raises(asyncpg.NotNullViolationError):
        async with banco.conn.transaction():
            await banco.conn.execute("UPDATE ohlcv SET volume=NULL WHERE interval='1min' AND ts=$1", t)


@pytest.mark.asyncio
@pytest.mark.parametrize(("volumen", "entra"), [(2390, True), (2390.001, False), (2389.999, False)])
async def test_un_minuto_de_volumen_cero_cuenta_entre_los_240(banco, volumen, entra) -> None:
    """LR3 (N1 de la auditoria de L64-R): con los 240 y uno a 0 la vela esta entera, y la nativa tiene que ser igual."""
    await banco.minutos(BTC)
    await banco.hueco(BTC, banco.vela(3) + 9 * MIN, banco.vela(3) + 10 * MIN)
    await banco.conn.execute("UPDATE ohlcv SET volume=0, buy_volume=0 WHERE interval='1min' AND ts=$1",
                             banco.vela(3) + 5 * MIN)
    await banco.nativa(BTC, *range(CERRADAS + 1), precio=MINUTO, volumen=volumen)
    f = banco.fila(await banco.pide(), 3)
    assert _precio(f) == MINUTO if entra else _es_nula(f)


# L64-R, 2 · la vela de 4 h sin ningun minuto nuestro. Las nativas van seguidas: cada una abre donde cerro la anterior.
SEGUIDA = (200.0, 203.0, 198.0, 200.0)
SIN_CONTAR = {"volume_usd": None, "sample_count": 0, "expected_count": 240, "last_sample": None, "is_complete": False,
              "is_closed": True}


async def _sin_minutos(banco, *cuales: int, symbol: str = BTC, declarado: bool = True) -> None:
    await banco.minutos(symbol, sin=tuple(banco.vela(k) + m * MIN for k in cuales for m in range(240)))
    if declarado:
        for k in cuales:
            await banco.hueco(symbol, banco.vela(k), banco.vela(k) + H4)


def _hace(banco, r: dict) -> list[int]:
    """Cuantas velas hace que empezo cada fila, en el orden de la respuesta."""
    return [round((banco.t0 - datetime.fromisoformat(f["bucket"])) / H4) for f in r["rows"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("declarado", [True, False], ids=["declarado", "sin_declarar"])
@pytest.mark.parametrize(("vacias", "limite", "servidas"), [
    ((4,), 5, [4, 3, 2, 1, 0]),  # la primera de la ventana, con `limit` justo: sale la 5, que es nuestra
    ((3,), 10, [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]),
    ((1,), 10, [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]),
    ((1, 0), 10, [9, 8, 7, 6, 5, 4, 3, 2, 1]),  # la captura sigue parada: detras de nuestra ultima fila
    ((5, 4), 10, [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]),
    ((5, 4, 3), 6, [5, 4, 3, 2, 1, 0]),  # salen las tres nuestras mas viejas
    ((6, 4, 3), 6, [5, 4, 3, 2, 1, 0]),  # y aqui, ademas, una nativa
], ids=["principio", "en_medio", "final", "final_abierto", "dos_seguidas", "tres_con_limit_justo", "tres_una_fuera"])
async def test_la_vela_sin_ningun_minuto_se_sirve_nativa(banco, vacias, limite, servidas, declarado) -> None:
    await _sin_minutos(banco, *vacias, declarado=declarado)
    antes = await banco.pide(limit=limite)
    assert not set(vacias) & set(_hace(banco, antes)) and "nativas" not in antes  # sin nativa no hay ni fila
    await banco.nativa(BTC, *range(CERRADAS + 1), precio=SEGUIDA)
    r = await banco.pide(limit=limite)
    assert _hace(banco, r) == servidas and len(r["rows"]) <= limite
    nuevas = [k for k in servidas if k in vacias]
    assert r.get("nativas") == [banco.fila(r, k)["bucket"] for k in nuevas]
    for k in nuevas:
        fila = banco.fila(r, k)
        assert _precio(fila) == SEGUIDA and fila["fuente"] == "nativa" and float(fila["coverage_pct"]) == 0.0
        assert {c: fila[c] for c in SIN_CONTAR} == SIN_CONTAR
        assert set(fila) == {*antes["rows"][0], "fuente"}  # ni flujo, ni delta, ni operaciones: la ruta no los sirve
    # Las nuestras, tal cual; y el sobre sigue diciendo que esos minutos faltan.
    nuestras = [f for k, f in zip(_hace(banco, antes), antes["rows"], strict=True) if k in servidas]
    assert [f for f in r["rows"] if "fuente" not in f] == nuestras
    assert (r["coverage"], r["data_gaps"]) == (antes["coverage"], antes["data_gaps"])
    pedido = r["data_gaps"]["requested_window"]
    pedidas = set(range(1, limite + 1))  # la 10 es anterior a nuestro primer minuto, y tampoco la apunto nadie
    sin_apuntar = len(pedidas - set(range(CERRADAS + 1))) + (0 if declarado else len(pedidas & set(vacias)))
    assert bool(pedido["declared"]) is declarado and pedido["undeclared_buckets"] == sin_apuntar
    assert await banco.pide(limit=limite) == r
    # El flujo de esa vela no se inventa en su ruta (desde L34-C el cubo sale, sin cifra), y el diario no la recibe.
    flujo = await rutas_series.cvd(SimpleNamespace(app=api.app), BTC, interval="4hour", limit=limite)
    suyas = [f for f in flujo["rows"] if f["bucket"] in {banco.vela(k) for k in nuevas}]
    assert [(f["delta_usd"], f["cvd"]) for f in suyas] == [(None, None)] * len(suyas)
    assert filas_a_velas(r["rows"], "4hour") == filas_a_velas(nuestras, "4hour")


@pytest.mark.asyncio
@pytest.mark.parametrize("signo", [1, -1], ids=["arriba", "abajo"])
@pytest.mark.parametrize("lado", ["anterior", "siguiente"])
@pytest.mark.parametrize(("pb", "entra"), [(2.9, True), (3, True), (3.1, False)])
async def test_sin_minutos_la_nativa_tiene_que_seguir_a_sus_vecinas(banco, lado, pb, entra, signo) -> None:
    await _sin_minutos(banco, 3)
    antes = await banco.pide()
    await banco.nativa(BTC, *range(CERRADAS + 1), precio=SEGUIDA)
    movida = round(200 * (1 + signo * pb / 10000), 6)
    await banco.nativa(BTC, 3 if lado == "anterior" else 2, precio=(movida, *SEGUIDA[1:]))  # su apertura
    r = await banco.pide()
    if entra:
        assert r.get("nativas") == [banco.fila(r, 3)["bucket"]]
    else:
        assert r == antes


@pytest.mark.asyncio
async def test_sin_minutos_y_sin_una_vecina_no_hay_vela_hasta_que_llega(banco) -> None:
    await _sin_minutos(banco, 3)
    await _sin_minutos(banco, 3, symbol=ETH)
    await banco.nativa(ETH, *range(CERRADAS + 1), precio=SEGUIDA)  # las de otro simbolo no valen de vecinas
    antes = await banco.pide()
    await banco.nativa(BTC, 5, 3, 2, 1, precio=SEGUIDA)
    assert await banco.pide() == antes  # falta la anterior
    await banco.conn.execute("DELETE FROM ohlcv WHERE symbol=$1 AND interval='4hour'", BTC)
    await banco.nativa(BTC, 5, 4, 3, 1, precio=SEGUIDA)
    assert await banco.pide() == antes  # falta la siguiente: puede ser una foto a medias
    await banco.nativa(BTC, 2, precio=SEGUIDA)
    r = await banco.pide()
    assert r.get("nativas") == [banco.fila(r, 3)["bucket"]]
    # Llega un minuto nuestro: deja de estar vacia, y con el hueco declarado manda el volumen, no la continuidad.
    await banco.conn.execute(
        """INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
           VALUES($1,$2,'1min',100,101,99,100.5,2400,6,3,1)""", banco.vela(3), BTC)
    assert _es_nula(banco.fila(await banco.pide(), 3))
    await banco.nativa(BTC, 3, volumen=2400.001)
    assert _precio(banco.fila(await banco.pide(), 3)) == NATIVA


@pytest.mark.asyncio
async def test_ni_antes_de_nuestro_primer_minuto_ni_la_que_esta_en_curso(banco) -> None:
    await _sin_minutos(banco, 9, 8, 0)
    antes = await banco.pide(limit=20)
    await banco.nativa(BTC, *range(-1, 13), precio=SEGUIDA)
    assert await banco.pide(limit=20) == antes and _hace(banco, antes) == [7, 6, 5, 4, 3, 2, 1]


@pytest.mark.asyncio
async def test_la_enmascarada_que_sale_por_limit_sale_tambien_de_la_lista(banco) -> None:
    await _sin_minutos(banco, 2)
    await banco.rompe(BTC, 4, 5)
    await banco.nativa(BTC, *range(CERRADAS + 1), precio=SEGUIDA)
    r = await banco.pide(limit=5)  # nuestras: 5, 4, 3, 1, 0
    assert _hace(banco, r) == [4, 3, 2, 1, 0]
    assert r.get("nativas") == [banco.fila(r, 4)["bucket"], banco.fila(r, 2)["bucket"]]

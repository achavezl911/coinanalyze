"""T41 PR-1: las ordenes grandes reconstruidas desde la cinta (orderflow_orden, app/orderflow.py suma_ordenes).

Una orden es la suma de las ejecuciones de un venue, activo y lado en el mismo milisegundo; entra si llega al suelo de
su activo y tipo (SUELOS_ORDEN). Base desechable: TEST_DATABASE_URL, un esquema por prueba.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import os
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from pathlib import Path

import asyncpg
import corte_del_pool as corte
import pytest

from app import orderflow as of

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
GRABACION = ROOT / "harness/checks/K108-flujo.jsonl.gz"  # 15 min de los nueve flujos crudos (2026-10-17 04:02Z)
D = Decimal
HORA_1 = timedelta(hours=1)
MS = timedelta(milliseconds=1)
US = timedelta(microseconds=1)


def _hora(momento: datetime) -> datetime:
    return momento.replace(minute=0, second=0, microsecond=0)


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global H3, H0, AHORA, T
    H3 = _hora(datetime.now(UTC))  # la hora en curso: nunca se suma
    H0, AHORA = H3 - 3 * HORA_1, H3 + timedelta(minutes=30)
    T = H0 + timedelta(minutes=5, seconds=7, milliseconds=123)


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    schema = f"orden_{uuid.uuid4().hex}"
    connection = await asyncpg.connect(_dsn())
    await connection.execute(f'CREATE SCHEMA "{schema}"')
    await connection.execute(f'SET search_path TO "{schema}", public')
    await connection.execute("SET TIME ZONE 'UTC'")
    await connection.execute(SCHEMA_SQL)
    try:
        yield connection
    finally:
        await connection.execute("SET search_path TO public")
        await connection.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await connection.close()


class _Adquisicion:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    async def __aenter__(self):
        return self._conexion

    async def __aexit__(self, *_exc) -> bool:
        return False


class _Pool:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    def acquire(self) -> _Adquisicion:
        return _Adquisicion(self._conexion)


async def _cinta(conn, filas) -> None:
    """filas: (ts, venue, symbol, precio, usd, compra); base = usd / precio, id unico."""
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
        [(ts, v, s, D(p), D(u) / D(p), D(u), c, f"i{k}") for k, (ts, v, s, p, u, c) in enumerate(filas)])


CAMPOS = ("ts", "venue", "symbol", "compra", "tipo", "usd", "base", "trozos", "precio_medio", "ts_ultimo", "suelo_usd")


async def _ordenes(conn) -> set:
    return {_pm(tuple(f[c] for c in CAMPOS)) for f in await conn.fetch("SELECT * FROM orderflow_orden")}


def _pm(fila: tuple) -> tuple:
    """precio_medio a 12 decimales: numeric de Postgres y Decimal de Python no dividen con la misma precision."""
    return (*fila[:8], round(fila[8], 12), *fila[9:])


async def _referencia(conn, antes: datetime | None = None) -> set:
    """Lo que deberia haber, en Python: la cinta agrupada por (venue, activo, lado, milisegundo) y el suelo."""
    grupos: dict = defaultdict(list)
    for f in await conn.fetch("SELECT * FROM orderflow_cinta WHERE ts < $1", antes or H3):
        ms = f["ts"] - timedelta(microseconds=f["ts"].microsecond % 1000)
        grupos[ms, f["venue"], f["symbol"], f["compra"]].append(f)
    out = set()
    for (ms, venue, symbol, compra), fs in grupos.items():
        tipo = of.tipo_venue(venue)
        with localcontext(prec=80):  # la suma exacta, como numeric (28 digitos la redondean)
            usd, base, suelo = sum(f["usd"] for f in fs), sum(f["base"] for f in fs), D(of.SUELOS_ORDEN[symbol, tipo])
        if usd >= suelo:
            out.add(_pm((ms, venue, symbol, compra, tipo, usd, base, len(fs), usd / base, max(f["ts"] for f in fs),
                         suelo)))
    return out


def _sembradas() -> list[tuple]:
    return [
        # una orden de BTC perp en 5 ejecuciones del MISMO ms (microsegundos distintos), cada una < 250k, la suma 300k
        *[(T + k * 200 * US, "binance_usdm", "BTC", 80000 + k, 60000, True) for k in range(5)],
        # la venta del mismo ms es otra orden
        *[(T + k * 300 * US, "binance_usdm", "BTC", 79990, 100000, False) for k in range(3)],
        # dos ms seguidos de 200k cada uno: no se juntan y ninguno llega
        (T + MS, "binance_usdm", "BTC", 80000, 200000, True),
        (T + 2 * MS, "binance_usdm", "BTC", 80000, 200000, True),
        # spot con su suelo (32k): la compra llega, la venta (30k) no
        (T, "binance_spot", "BTC", 80000, 20000, True),
        (T + 999 * US, "binance_spot", "BTC", 80002, 20000, True),
        (T, "binance_spot", "BTC", 80000, 30000, False),
        # 40k en un perp: pasaria el suelo spot, no el perp
        (T + 5 * MS, "okx_swap", "BTC", 80000, 40000, True),
        # justo en el suelo de ETH perp (100k): entra
        (T, "okx_swap", "ETH", 3000, 100000, True),
        # SOL spot en coinbase: 11k entra, 10.999,99 no
        (T, "coinbase_spot", "SOL", 150, 11000, False),
        (T + 7 * MS, "coinbase_spot", "SOL", 150, "10999.99", False),
        # otra hora (H1) y la hora en curso (H3), que no se suma
        (H0 + HORA_1 + timedelta(minutes=1), "bybit_linear", "BTC", 80000, 300000, False),
        (H3 + timedelta(minutes=1), "bybit_linear", "BTC", 80000, 300000, False),
        # un testigo por activo 1 µs antes de H0: la hora de min(ts) cuenta siempre como podada a medias (T41-R1 C4)
        *[(H0 - US, "bitget_usdt", a, 80000, 1, True) for a in ("BTC", "ETH", "SOL")],
    ]


async def test_la_orden_es_venue_activo_lado_y_milisegundo_con_su_suelo(conn):
    await _cinta(conn, _sembradas())
    hechas = await of.suma_ordenes(_Pool(conn), None, 9, ahora=AHORA)
    assert [(s, h) for s, h, _, _ in hechas] == [(s, H0 + k * HORA_1) for k in (2, 1, 0) for s in of.ACTIVOS]
    filas = await _ordenes(conn)
    assert filas == await _referencia(conn)
    por = {(f[0], f[1], f[2], f[3]): f for f in filas}
    assert len(filas) == 6
    compra = por[T, "binance_usdm", "BTC", True]
    trozos = [D(60000) / D(80000 + k) for k in range(5)]  # lo sembrado, a 28 digitos
    with localcontext(prec=80):
        base = sum(trozos)
    assert compra[5:9] == (D(300000), base, 5, round(D(300000) / base, 12))
    assert compra[9] == T + 800 * US and compra[4] == "perp" and compra[10] == D(250000)
    trozo = D(100000) / D(79990)
    with localcontext(prec=80):
        base = 3 * trozo
    assert por[T, "binance_usdm", "BTC", False][5:9] == (D(300000), base, 3, D(79990))
    assert (T + MS, "binance_usdm", "BTC", True) not in por and (T + 5 * MS, "okx_swap", "BTC", True) not in por
    spot = por[T, "binance_spot", "BTC", True]
    assert (spot[4], spot[5], spot[7], spot[10]) == ("spot", D(40000), 2, D(32000))
    assert (T, "binance_spot", "BTC", False) not in por
    assert por[T, "okx_swap", "ETH", True][5] == D(100000)
    assert por[T, "coinbase_spot", "SOL", False][4:6] == ("spot", D(11000))
    assert (H0 + HORA_1 + timedelta(minutes=1), "bybit_linear", "BTC", False) in por
    marcas = {(f["symbol"], f["ts"]): (f["filas"], f["perdida"])
              for f in await conn.fetch("SELECT * FROM orderflow_orden_hecha")}
    assert marcas[("BTC", H0)] == (3, False) and marcas[("ETH", H0)] == (1, False)
    assert marcas[("BTC", H0 + HORA_1)] == (1, False) and marcas[("SOL", H0 + 2 * HORA_1)] == (0, False)
    assert ("BTC", H3) not in marcas  # la hora en curso no se suma


async def test_sumar_dos_veces_da_lo_mismo_y_la_cinta_reescrita_vuelve_a_cuadrar(conn):
    pool = _Pool(conn)
    await _cinta(conn, _sembradas())
    await of.suma_ordenes(pool, None, 9, ahora=AHORA)
    foto = await conn.fetch("SELECT * FROM orderflow_orden ORDER BY symbol, ts, venue, compra")
    assert await of.suma_ordenes(pool, None, 9, ahora=AHORA) == []  # con la marca no se repite
    await conn.execute("DELETE FROM orderflow_orden_hecha")
    assert len(await of.suma_ordenes(pool, None, 9, ahora=AHORA)) == 9
    assert await conn.fetch("SELECT * FROM orderflow_orden ORDER BY symbol, ts, venue, compra") == foto
    # la cinta de H0 se reescribe (otra orden, la de antes desaparece) y la hora se vuelve a sumar
    await conn.execute("DELETE FROM orderflow_cinta WHERE ts >= $1 AND ts < $2", H0, H0 + HORA_1)
    await _cinta(conn, [(T + k * US, "bitget_usdt", "BTC", 80000, 125000, False) for k in range(2)]
                 + [(H0 - US, "bitget_usdt", a, 80000, 1, True) for a in of.ACTIVOS])
    await conn.execute("DELETE FROM orderflow_orden_hecha WHERE ts = $1", H0)
    otra = await of.suma_ordenes(pool, None, 9, ahora=AHORA)
    assert sorted((s, h) for s, h, _, _ in otra) == [(s, H0) for s in of.ACTIVOS]
    filas = await _ordenes(conn)
    assert filas == await _referencia(conn)
    assert {f[:2] for f in filas if f[0] < H0 + HORA_1} == {(T, "bitget_usdt")}


async def test_el_relleno_cubre_las_horas_enteras_de_la_cinta_y_lo_caducado_se_dice(conn, caplog):
    pool = _Pool(conn)
    await conn.execute("SELECT ensure_temporal_partitions(now(), 4, 2)")
    horas_cinta = 48  # el corte de la poda por horas de antes de F2 PR 6: una hora a medias
    borde = AHORA - timedelta(hours=horas_cinta)  # la poda corto aqui: su hora esta a medias
    primera = _hora(borde) + HORA_1
    horas = [primera + k * HORA_1 for k in range(int((H3 - primera) / HORA_1))]
    assert len(horas) == horas_cinta - 1
    filas = [(h + timedelta(minutes=m), "binance_usdm", a, 80000, 10_000_000, True)
             for h in [_hora(borde), *horas, H3] for m in (0, 31) for a in of.ACTIVOS]
    await _cinta(conn, [f for f in filas if f[0] >= borde])
    vueltas, total = 0, 0
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        while hechas := await of.suma_ordenes(pool, None, of.ORDENES_POR_VUELTA, ahora=AHORA):
            vueltas, total = vueltas + 1, total + len(hechas)
            assert vueltas < 10
    assert total == len(horas) * len(of.ACTIVOS)
    assert vueltas == math.ceil(total / of.ORDENES_POR_VUELTA) == 1
    assert await conn.fetchval("SELECT min(ts) FROM orderflow_orden_hecha") == primera
    assert await conn.fetchval("SELECT count(*) FROM orderflow_orden WHERE symbol='BTC'") == 2 * len(horas)
    assert "orderflow_orden_perdida" not in caplog.text  # el primer despliegue no da nada por perdido
    # tres horas se quedan sin sumar (el servicio parado) y la poda de la cinta las alcanza: se dicen y se marcan
    caidas = [H3 - k * HORA_1 for k in (12, 11, 10)]
    await conn.execute("DELETE FROM orderflow_orden_hecha WHERE ts >= $1", caidas[0])
    await conn.execute("DELETE FROM orderflow_cinta WHERE ts < $1", caidas[-1] + timedelta(minutes=20))
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        caplog.clear()
        otra = await of.suma_ordenes(pool, None, of.ORDENES_POR_VUELTA, ahora=AHORA)
        assert {h for _, h, _, _ in otra} == {H3 - k * HORA_1 for k in range(1, 10)}
        assert caplog.text.count("orderflow_orden_perdida") == 3
        assert f"symbol=BTC hora={caidas[0].isoformat()} hasta={caidas[-1].isoformat()} n=3" in caplog.text
        caplog.clear()
        assert await of.suma_ordenes(pool, None, of.ORDENES_POR_VUELTA, ahora=AHORA) == []
        assert "orderflow_orden_perdida" not in caplog.text  # se dice una vez
    perdidas = await conn.fetch("SELECT symbol, ts, filas FROM orderflow_orden_hecha WHERE perdida ORDER BY 2, 1")
    assert [(f["symbol"], f["ts"], f["filas"]) for f in perdidas] == [(a, h, None) for h in caidas
                                                                      for a in sorted(of.ACTIVOS)]


async def test_la_poda_tira_ordenes_y_marcas_a_los_n_dias(conn):
    s = of.get_settings()
    dias = s.ORDERFLOW_ORDER_RETENTION_DAYS
    ahora = await conn.fetchval("SELECT now()")
    vieja, viva = (ahora - timedelta(days=dias + 1)).date(), (ahora - timedelta(days=dias - 2)).date()
    for dia in (vieja, viva):
        await of._particion_hora(conn, None, dia, "orderflow_orden")
        ts = datetime(dia.year, dia.month, dia.day, 12, tzinfo=UTC)
        await conn.execute("INSERT INTO orderflow_orden(ts,venue,symbol,compra,tipo,usd,base,trozos,precio_medio,"
                           "ts_ultimo,suelo_usd) VALUES ($1,'okx_swap','BTC',true,'perp',300000,3,2,100000,$1,250000)",
                           ts)
        await conn.execute("INSERT INTO orderflow_orden_hecha(ts, symbol, filas) VALUES ($1, 'BTC', 1)", ts)
    await of._poda_vuelta(conn, None, s)
    assert await conn.fetchval("SELECT to_regclass($1)", f"orderflow_orden_p{vieja:%Y%m%d}") is None
    assert await conn.fetchval("SELECT to_regclass($1)", f"orderflow_orden_p{viva:%Y%m%d}") is not None
    assert await conn.fetchval("SELECT count(*) FROM orderflow_orden") == 1
    assert await conn.fetchval("SELECT count(*) FROM orderflow_orden_hecha") == 1


def _coinbase() -> tuple[list[of.Op], dict[str, str]]:
    """Las operaciones de coinbase_spot de la grabacion, por interpreta (como las ve el colector), y su
    taker_order_id, que el colector recibe y la cinta no guarda."""
    ops, taker = {}, {}
    with gzip.open(GRABACION, "rt", encoding="utf-8") as fh:
        for linea in fh:
            reg = json.loads(linea)
            if reg["v"] != "coinbase_spot" or "raw" not in reg:
                continue
            for op in of.interpreta("coinbase_spot", reg["raw"]):
                ops[op.id] = op
                taker[op.id] = json.loads(reg["raw"])["taker_order_id"]
    return list(ops.values()), taker


async def test_c5_el_milisegundo_frente_al_taker_order_id_de_coinbase(conn, monkeypatch):
    ops, taker = _coinbase()
    assert len(ops) > 1000
    # la grabacion se traslada a H0 por horas enteras (los milisegundos no cambian) y un testigo marca el borde
    desplaza = H0 - _hora(of.EPOCH + timedelta(milliseconds=min(o.ts_ms for o in ops)))
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
        [(of.EPOCH + timedelta(milliseconds=o.ts_ms) + desplaza, "coinbase_spot", o.activo, o.precio, o.base, o.usd,
          o.compra, o.id) for o in ops] + [(H0 - US, "binance_usdm", a, D(1), D(1), D(1), True, "testigo")
                                          for a in of.ACTIVOS])
    medidas = {}
    for nombre, suelos in (("todas", dict.fromkeys(of.SUELOS_ORDEN, D("1e-9"))), ("suelo", of.SUELOS_ORDEN)):
        monkeypatch.setattr(of, "SUELOS_ORDEN", suelos)
        await conn.execute("DELETE FROM orderflow_orden_hecha")
        await of.suma_ordenes(_Pool(conn), None, 30, ahora=H0 + 2 * HORA_1)
        grupos: dict = defaultdict(set)
        for f in await conn.fetch("SELECT * FROM orderflow_orden WHERE venue = 'coinbase_spot'"):
            grupos[f["symbol"], f["ts"], f["compra"]] = set()
        for o in ops:
            clave = (o.activo, of.EPOCH + timedelta(milliseconds=o.ts_ms) + desplaza, o.compra)
            if clave in grupos:
                grupos[clave].add(taker[o.id])
        filas_de: dict = defaultdict(set)
        for clave, ids in grupos.items():
            for t in ids:
                filas_de[t].add(clave)
        medidas[nombre] = (len(grupos), sum(len(ids) > 1 for ids in grupos.values()),
                           len(filas_de), sum(len(c) > 1 for c in filas_de.values()))
    # (filas M, filas M con mas de un taker, takers, takers partidos en varias filas). Medido sobre las 5547 ejecuciones
    # de la grabacion: M nunca parte una orden (0 de 4068) y funde 48 de 4016 filas (1,2 %) sin suelo; con los suelos,
    # 2 de 14 ordenes son dos takers fundidos (dos agresores distintos en el mismo ms y lado).
    assert len(ops) == 5547
    assert medidas == {"todas": (4016, 48, 4068, 0), "suelo": (14, 2, 16, 0)}


# T41-R1 (revision externa 2026-12-12) ------------------------------------------------------------------------------
async def _marcas(conn) -> dict:
    return {(f["symbol"], f["ts"]): f["perdida"] for f in await conn.fetch("SELECT * FROM orderflow_orden_hecha")}


async def test_r1_c3_una_hora_sin_marca_entre_dos_marcas_que_caduca_sale_perdida(conn, caplog):
    """Marcadas H3-5h y H3-3h, la de H3-4h fallo; tras una parada la cinta empieza a media hora H3-2h. Antes solo se
    miraba desde la ULTIMA marca (H3-3h): H3-4h no salia perdida ni en el log."""
    for k in (5, 3):
        await conn.execute("INSERT INTO orderflow_orden_hecha(ts, symbol, filas) VALUES ($1, 'BTC', 0)", H3 - k * HORA_1)
    await _cinta(conn, [(H3 - 2 * HORA_1 + timedelta(minutes=10), "binance_usdm", "BTC", 80000, 1, True),
                        (H3 - HORA_1 + timedelta(minutes=5), "binance_usdm", "BTC", 80000, 1, True)])
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        hechas = await of.suma_ordenes(_Pool(conn), None, 9, ahora=AHORA)
    assert [(s, h) for s, h, _, _ in hechas] == [("BTC", H3 - HORA_1)]
    marcas = await _marcas(conn)
    assert marcas[("BTC", H3 - 4 * HORA_1)] is True and marcas[("BTC", H3 - 2 * HORA_1)] is True
    assert (f"orderflow_orden_perdida symbol=BTC hora={(H3 - 4 * HORA_1).isoformat()} "
            f"hasta={(H3 - 2 * HORA_1).isoformat()} n=2") in caplog.text


async def test_r1_c4_la_hora_de_min_ts_no_es_entera_aunque_caiga_en_su_borde(conn, caplog):
    """La poda tira la primera ejecucion de una orden de 300k a las H1 00:00:00.000 y deja la segunda, justo en el
    borde: H1 no se suma (daria 150k, ninguna orden y la marca de exito); sale perdida y dicha."""
    await conn.execute("INSERT INTO orderflow_orden_hecha(ts, symbol, filas) VALUES ($1, 'BTC', 0)", H0)
    await _cinta(conn, [(H0 + HORA_1, "binance_usdm", "BTC", 80000, 150000, True),
                        (H0 + 2 * HORA_1 + timedelta(minutes=3), "binance_usdm", "BTC", 80000, 1, True)])
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        hechas = await of.suma_ordenes(_Pool(conn), None, 9, ahora=AHORA)
    assert [(s, h) for s, h, _, _ in hechas] == [("BTC", H0 + 2 * HORA_1)]
    assert (await _marcas(conn))[("BTC", H0 + HORA_1)] is True
    assert f"orderflow_orden_perdida symbol=BTC hora={(H0 + HORA_1).isoformat()}" in caplog.text


async def _otra_conexion(conn, **kw):
    """Otra conexion al mismo esquema de la prueba."""
    camino = await conn.fetchval("SHOW search_path")
    otra = await asyncpg.connect(_dsn(), **kw)
    await otra.execute(f"SET search_path TO {camino}")
    await otra.execute("SET TIME ZONE 'UTC'")
    return otra


async def test_r1_c2_la_suma_de_una_hora_no_la_corta_el_command_timeout_del_pool(conn, monkeypatch):
    """El pool corta a los 30 s (command_timeout) aunque ORDEN_TIMEOUT de 120 s a Postgres. A escala: la suma tarda diez
    veces el corte de la conexion (tests/corte_del_pool.py); sin su timeout por llamada no acaba, y con el si."""
    assert of.LLAMADA_TIMEOUT_S > of.ORDEN_TIMEOUT_S >= 10 * corte.TARDA_S
    monkeypatch.setattr(of, "SUMA_ORDEN_SQL", corte.lenta(of.SUMA_ORDEN_SQL, "WHERE c.symbol = $1"))
    await _cinta(conn, [(H0 + 2 * HORA_1 - US, "binance_usdm", "BTC", 80000, 1, True),
                        (H0 + 2 * HORA_1 + timedelta(minutes=5), "binance_usdm", "BTC", 80000, 300000, True)])
    lenta = await _otra_conexion(conn, connection_class=corte.ConCorte)
    try:
        with monkeypatch.context() as sin_limite:
            sin_limite.setattr(of, "LLAMADA_TIMEOUT_S", None)
            assert await of.suma_ordenes(_Pool(lenta), None, 9, ahora=AHORA) == []
        hechas = await of.suma_ordenes(_Pool(lenta), None, 9, ahora=AHORA)
    finally:
        await lenta.close()
    assert [(s, h, f) for s, h, _, f in hechas] == [("BTC", H0 + 2 * HORA_1, 1)]
    assert await conn.fetchval("SELECT usd FROM orderflow_orden") == D(300000)


async def test_r1_c2_un_activo_que_falla_no_impide_sumar_los_demas(conn, caplog, monkeypatch):
    monkeypatch.setattr(of, "SUMA_ORDEN_SQL", of.SUMA_ORDEN_SQL.replace(
        "WHERE c.symbol = $1", "WHERE 1 / (CASE WHEN $1 = 'BTC' THEN 0 ELSE 1 END) = 1 AND c.symbol = $1"))
    await _cinta(conn, [(H0 - US, "okx_swap", a, 80000, 1, True) for a in of.ACTIVOS]
                 + [(H0 + k * HORA_1 + timedelta(minutes=5), "okx_swap", a, 80000, 300000, True)
                    for k in range(3) for a in of.ACTIVOS])
    with caplog.at_level(logging.ERROR, logger=of.LOGGER.name):
        hechas = await of.suma_ordenes(_Pool(conn), None, 9, ahora=AHORA)
    assert sorted((s, h) for s, h, _, _ in hechas) == [(s, H0 + k * HORA_1) for s in ("ETH", "SOL") for k in range(3)]
    assert not [m for m in await _marcas(conn) if m[0] == "BTC"]
    assert caplog.text.count("orderflow_orden_failed symbol=BTC") == 1  # y no insiste con sus otras horas

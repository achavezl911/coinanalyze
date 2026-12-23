"""L4 · el hueco se juzga contra la tabla (Z2-06, Z5-03, apagon 1 y 3), contra Postgres de verdad.

Una fila de data_gap que bloquea ('unresolved', o 'unrecoverable' por source_response_absence) y cuyos buckets estan
TODOS hoy en su tabla pasa a 'recovered' con method present_in_table en cada corrida de recupera, haya guardado o no.
Lo que no tiene todos sus buckets, y los demas archivados, siguen igual. Escritura por id con el estado leido.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

import scripts.recupera_huecos as R
from app.data_gaps import (
    GapRequirement,
    blocking_requirement_keys,
    reconcile_cadence_coverage,
    record_data_gap,
)
from app.datos import data_gap as DG
from app.ingest import upsert_ohlcv

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
SYM = "BTCUSDT_PERP.A"
MIN = timedelta(minutes=1)
P5 = timedelta(minutes=5)
FILA = ("SELECT status, resolved_at, recovered_at, recovered_by, recovery_attempts, resolution_reason,"
        " recovery_metadata::text AS m FROM data_gap WHERE id=$1")


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def base():
    """(conexion, esquema): un esquema desechable por prueba con sql/schema.sql aplicado."""
    schema = f"l4_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(_dsn())
    await conn.execute(f'CREATE SCHEMA "{schema}"')
    await conn.execute(f'SET search_path TO "{schema}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    await conn.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
    await conn.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,'BTC') ON CONFLICT DO NOTHING", SYM)
    try:
        yield conn, schema
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await conn.close()


class _Muda:
    """Una fuente que contesta vacio: el conciliador no depende de ella."""

    async def history(self, _endpoint, symbols, **_k):
        return {s: [] for s in symbols}


async def _corrida(conn, ahora: datetime, client=None, historia: str | None = None) -> dict:
    extra = {} if historia is None else {"historia": historia}  # sin el, la regresion corre tambien sobre la base
    return await R.recupera(conn, client or _Muda(), ahora=ahora, permitidos={SYM}, **extra)


async def _vela(conn, t: datetime) -> None:
    v = {"t": int(t.timestamp()), "o": 100, "h": 101, "l": 99, "c": 100.5, "v": 10, "bv": 5, "tx": 3, "btx": 1}
    await upsert_ohlcv(conn, {SYM: [v]}, {SYM: SYM}, int(t.timestamp()), int((t + MIN).timestamp()), "1min")


async def _hueco(conn, feed: str, gran: str, cadencia: timedelta, ini: datetime, fin: datetime, fuente: str,
                 exchange: str = "binance") -> int:
    return await record_data_gap(
        conn, feed=feed, feed_class="cadence", exchange=exchange, market="perpetual", symbol=SYM, granularity=gran,
        start=ini, end=fin, evidence_type="missing_interval", detection_reason="prueba", detection_source=fuente,
        expected_cadence=cadencia,
    )


# ----------------------------------------------------------------------------------- (a) regresiones Z2-06 y Z5-03


@pytest.mark.asyncio
async def test_z2_06_un_bucket_tardio_ya_persistido_deja_de_bloquear(base) -> None:
    """Z2-06: la ausencia archivada por la primera respuesta sigue bloqueando cuando la segunda trae el bucket; tras
    una corrida de recupera ya no (la comprobacion posterior contra lo guardado que pedia el hallazgo)."""
    c, _ = base
    a = datetime(2026, 1, 1, tzinfo=UTC)
    b = a + 3 * P5
    req = GapRequirement("funding", "funding_rate", "binance", "perpetual", SYM, a, b)
    for marcas in ([a, a + 2 * P5], [a, a + P5, a + 2 * P5]):
        await c.executemany("INSERT INTO funding_rate VALUES ($1,$2,'5min',0,0,0,0) ON CONFLICT DO NOTHING",
                            [(t, SYM) for t in marcas])
        prueba = await reconcile_cadence_coverage(
            c, observations=marcas, source_response_buckets=marcas, feed=req.feed, exchange=req.exchange,
            market=req.market, symbol=SYM, granularity="5min", start=a, end=b, cadence=P5,
            detection_source="historical_ingest_response_cadence_v2")
    assert prueba.complete and await c.fetchval("SELECT count(*) FROM funding_rate") == 3
    assert await blocking_requirement_keys(c, [req]) == {"funding"}  # el defecto, antes de la corrida

    await _corrida(c, datetime(2026, 1, 2, tzinfo=UTC))

    assert await blocking_requirement_keys(c, [req]) == set()


@pytest.mark.asyncio
async def test_z5_03_reintento_despues_de_guardar_antes_de_conciliar(base) -> None:
    """Z5-03: la vela ya esta guardada y el hueco sigue abierto; la corrida no pide nada y lo cierra."""
    c, _ = base
    await _vela(c, datetime(2026, 10, 10, 9, tzinfo=UTC))
    gid = await _hueco(c, "ohlcv_1min", "1min", MIN, datetime(2026, 10, 10, 9, tzinfo=UTC),
                       datetime(2026, 10, 10, 9, 1, tzinfo=UTC), "detector")

    r = await _corrida(c, datetime(2026, 10, 10, 14, tzinfo=UTC))

    assert r["pedidas"] == r["pendientes"] == 0
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", gid) == "recovered"


# --------------------------------------------------------------------------------------------- (b) dato tardio


@pytest.mark.asyncio
async def test_b_tardio_la_ausencia_archivada_pasa_a_recovered_con_su_traza(base) -> None:
    """OI de bybit (tabla oi_bybit, por exchange): la respuesta salta 00:05 y se archiva; el bucket llega despues."""
    c, _ = base
    a = datetime(2026, 12, 18, tzinfo=UTC)
    b = a + 3 * P5
    req = GapRequirement("oi", "open_interest_5min", "bybit", "perpetual", SYM, a, b)
    marcas = [a, a + 2 * P5]
    await reconcile_cadence_coverage(
        c, observations=marcas, source_response_buckets=marcas, feed="open_interest_5min", exchange="bybit",
        market="perpetual", symbol=SYM, granularity="5min", start=a, end=b, cadence=P5,
        detection_source="historical_ingest_response_cadence_v2")
    gid = await c.fetchval("SELECT id FROM data_gap")
    antes = await c.fetchrow("SELECT status, detection_source, resolved_at, recovery_metadata->>'method' AS m"
                             " FROM data_gap WHERE id=$1", gid)
    assert (antes["status"], antes["m"]) == ("unrecoverable", "source_response_absence")

    r0 = await _corrida(c, a + timedelta(hours=2))  # sin el bucket: no cambia nada
    assert r0["conciliados_en_tabla"] == 0 and await blocking_requirement_keys(c, [req]) == {"oi"}

    await c.execute("INSERT INTO oi_bybit VALUES ($1,$2,'5min',1,1,1,1)", a + P5, SYM)
    r = await _corrida(c, a + timedelta(hours=3))

    assert r["conciliados_en_tabla"] == 1
    f = await c.fetchrow(FILA, gid)
    meta = json.loads(f["m"])
    assert f["status"] == "recovered" and f["recovered_by"] == "present_in_table" and f["resolution_reason"]
    assert meta["method"] == "present_in_table" and meta["proof_table"] == "oi_bybit"
    prev = meta["previous"]
    assert prev["status"] == "unrecoverable" and prev["detection_source"] == antes["detection_source"]
    assert datetime.fromisoformat(prev["resolved_at"]) == antes["resolved_at"]
    assert prev["recovery_metadata"]["method"] == "source_response_absence"
    assert await blocking_requirement_keys(c, [req]) == set()


# ------------------------------------------------------------------------------- (c) repetido: dos detectores


@pytest.mark.asyncio
async def test_c_dos_detectores_el_mismo_minuto_se_cierran_las_dos(base) -> None:
    """Apagon 3: ohlcv_1min 18:21Z del 12-19, dos filas por simbolo (dos detectores) para el mismo minuto."""
    c, _ = base
    t = datetime(2026, 12, 19, 18, 21, tzinfo=UTC)
    ids = [await _hueco(c, "ohlcv_1min", "1min", MIN, t, t + MIN, f) for f in
           ("historical_ingest_response_cadence_v2", "historical_ingest_persisted_cadence_v2")]
    req = GapRequirement("precio", "ohlcv_1min", "binance", "perpetual", SYM, t - 5 * MIN, t + 5 * MIN)
    await _vela(c, t)
    assert await blocking_requirement_keys(c, [req]) == {"precio"}

    r = await _corrida(c, datetime(2026, 12, 20, 15, tzinfo=UTC))

    assert r["conciliados_en_tabla"] == 2
    assert [x["status"] for x in await c.fetch("SELECT status FROM data_gap WHERE id = ANY($1) ORDER BY id", ids)] == [
        "recovered", "recovered"]
    assert await blocking_requirement_keys(c, [req]) == set()


# ----------------------------------------------------------------------- (d) fallo a mitad: guardar, corte, conciliar


class _Fuente:
    """Sirve todas las velas de 1 min de lo pedido y apunta cada peticion."""

    def __init__(self) -> None:
        self.pedidas: list[tuple[int, int]] = []

    async def history(self, _endpoint, symbols, *, interval, start_ts, end_ts):
        self.pedidas.append((start_ts, end_ts))
        velas = [{"t": s, "o": 100, "h": 101, "l": 99, "c": 100.5, "v": 10, "bv": 5, "tx": 3, "btx": 1}
                 for s in range(start_ts, end_ts, 60)]
        return {s: list(velas) for s in symbols}


class _Corte(Exception):
    pass


@pytest.mark.asyncio
async def test_d_corte_entre_guardar_y_conciliar_la_corrida_siguiente_cierra(base, monkeypatch) -> None:
    c, _ = base
    ahora = datetime(2026, 12, 20, 14, tzinfo=UTC)
    t = ahora - timedelta(hours=3)
    gid = await _hueco(c, "ohlcv_1min", "1min", MIN, t, t + 3 * MIN, "detector")

    async def corte(*_a, **_k):
        raise _Corte

    monkeypatch.setattr(R, "reconcilia_hueco_entero", corte)
    fuente = _Fuente()
    with pytest.raises(_Corte):
        await _corrida(c, ahora, fuente)
    assert fuente.pedidas  # pidio y guardo; el corte cae antes de conciliar
    assert await c.fetchval("SELECT count(*) FROM ohlcv WHERE symbol=$1 AND ts >= $2 AND ts < $3", SYM, t, t + 3 * MIN) == 3
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", gid) == "unresolved"

    monkeypatch.undo()
    siguiente = _Fuente()
    r = await _corrida(c, ahora + timedelta(minutes=30), siguiente)

    assert siguiente.pedidas == [] and r["pedidas"] == r["pendientes"] == 0
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", gid) == "recovered"


# ------------------------------------------------------------------------------- (e) carrera: recupera e ingest


@pytest.mark.asyncio
async def test_e_carrera_la_escritura_por_id_con_estado_esperado_no_pisa(base) -> None:
    """recupera lee la fila 'unresolved' con su bucket; la ingesta la archiva (sin confirmar aun) y recupera espera el
    candado. Al confirmar la ingesta, recupera ve otro estado y no escribe. La corrida siguiente la cierra, con la
    traza de la ingesta en 'previous'."""
    c, schema = base
    t = datetime(2026, 12, 20, 9, tzinfo=UTC)
    gid = await _hueco(c, "ohlcv_1min", "1min", MIN, t, t + MIN, "historical_ingest_response_cadence_v2")
    await _vela(c, t)
    ajustes = {"search_path": f'"{schema}", public', "timezone": "UTC"}
    ingest = await asyncpg.connect(_dsn(), server_settings=ajustes)
    recup = await asyncpg.connect(_dsn(), server_settings=ajustes)
    try:
        tr = ingest.transaction()
        await tr.start()
        assert await DG.archiva_ausencia_por_id(ingest, gid, "prueba", "ingesta", t - MIN, t + MIN, 0, 2) == "UPDATE 1"
        corrida = asyncio.create_task(_corrida(recup, t + timedelta(hours=1)))
        pid = recup.get_server_pid()
        for _ in range(200):
            if await c.fetchval("SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid=$1", pid):
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("recupera no llego a esperar el candado de la fila")
        await tr.commit()
        r = await corrida
    finally:
        await ingest.close()
        await recup.close()

    assert r["conciliados_en_tabla"] == 0
    f = await c.fetchrow(FILA, gid)
    assert f["status"] == "unrecoverable" and json.loads(f["m"])["proof_source"] == "ingesta"

    r2 = await _corrida(c, t + timedelta(hours=2))

    assert r2["conciliados_en_tabla"] == 1
    meta = json.loads((await c.fetchrow(FILA, gid))["m"])
    assert meta["method"] == "present_in_table" and meta["previous"]["recovery_metadata"]["proof_source"] == "ingesta"


# ---------------------------------------------------------------- (f) parcial y (g) otro archivado: siguen igual


@pytest.mark.asyncio
async def test_f_un_hueco_de_tres_buckets_con_dos_presentes_sigue_igual(base) -> None:
    c, _ = base
    a = datetime(2026, 12, 19, 10, tzinfo=UTC)
    abierto = await _hueco(c, "long_short_ratio", "5min", P5, a, a + 3 * P5, "detector")
    archivado = await _hueco(c, "long_short_ratio", "5min", P5, a, a + 3 * P5, "otro_detector")
    assert await DG.archiva_ausencia_por_id(c, archivado, "prueba", "ingesta", a - P5, a + 3 * P5, 0, 2) == "UPDATE 1"
    await c.executemany("INSERT INTO long_short_ratio VALUES ($1,$2,'5min',50,50,1)", [(a, SYM), (a + 2 * P5, SYM)])
    antes = [await c.fetchrow(FILA, i) for i in (abierto, archivado)]

    r = await _corrida(c, a + timedelta(hours=5))

    assert r["conciliados_en_tabla"] == 0 and r["miradas_en_tabla"] == 2
    assert [await c.fetchrow(FILA, i) for i in (abierto, archivado)] == antes


@pytest.mark.asyncio
async def test_g_un_archivado_por_otra_causa_no_cambia_aunque_esten_sus_buckets(base) -> None:
    c, _ = base
    a = datetime(2026, 12, 19, 10, tzinfo=UTC)
    await c.executemany("INSERT INTO long_short_ratio VALUES ($1,$2,'5min',50,50,1)", [(a + i * P5, SYM) for i in range(3)])
    ids = [await _hueco(c, "long_short_ratio", "5min", P5, a, a + 3 * P5, f"d{i}") for i in range(2)]
    await c.execute("""UPDATE data_gap SET status='unrecoverable', resolved_at=now(), resolution_reason='prueba',
                       recovery_metadata = CASE id WHEN $1 THEN '{"method":"partitioned_by_source_coverage"}'::jsonb
                                                   ELSE '{}'::jsonb END""", ids[0])
    antes = [await c.fetchrow(FILA, i) for i in ids]

    r = await _corrida(c, a + timedelta(hours=5))

    assert r["conciliados_en_tabla"] == 0 and r["miradas_en_tabla"] == 0
    assert [await c.fetchrow(FILA, i) for i in ids] == antes


# --------------------------------------------------- L63O-N2: cerrado porque la fuente ya no lo servia, y alguien lo rellena
LLENA = {"long_short_ratio": "INSERT INTO long_short_ratio VALUES ($1,$2,'5min',50,50,1)",
         "funding_rate": "INSERT INTO funding_rate(ts,symbol,interval,fr_open,fr_high,fr_low,fr_close) VALUES ($1,$2,'5min',1,1,1,1)",
         "ohlcv_5min": "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                       " VALUES ($1,$2,'5min',1,1,1,1,1,1,1,1)"}


async def _de_horizonte(c, feed: str, a: datetime, origen: str = "detector") -> int:
    gid = await _hueco(c, feed, "5min", P5, a, a + 3 * P5, origen)
    assert await DG.archiva_horizonte(c, feed, "binance", "perpetual", SYM, "5min", a, a + 3 * P5, "ya no lo sirve",
                                      a + timedelta(days=2), a + timedelta(days=2, hours=2), 24) == "UPDATE 1"
    return gid


@pytest.mark.asyncio
@pytest.mark.parametrize("dias", [0, 60])
async def test_h_lo_cerrado_por_horizonte_vuelve_cuando_alguien_lo_rellena_de_verdad(base, dias) -> None:
    """Dentro del horizonte del conciliador y muy detras de el, con la historia ya recorrida."""
    c, _ = base
    a = datetime(2026, 12, 19, 10, tzinfo=UTC) - timedelta(days=dias)
    ahora = datetime(2026, 12, 19, 15, tzinfo=UTC)
    ids = {feed: await _de_horizonte(c, feed, a) for feed in LLENA}
    for sql in LLENA.values():  # falta uno: nadie cambia
        await c.executemany(sql, [(a, SYM), (a + 2 * P5, SYM)])
    antes = [await c.fetchrow(FILA, i) for i in ids.values()]
    r = await R.concilia(c, ahora=ahora, historia="completa")
    assert (r["conciliados_en_tabla"], r["historia_conciliada"]) == (0, "completa")
    assert [await c.fetchrow(FILA, i) for i in ids.values()] == antes

    for sql in LLENA.values():
        await c.execute(sql, a + P5, SYM)
    r = await R.concilia(c, ahora=ahora, historia="completa")
    assert r["conciliados_en_tabla"] == 3
    for feed, i in ids.items():
        f = await c.fetchrow(FILA, i)
        m = json.loads(f["m"])
        assert (f["status"], f["recovered_by"], m["proof_table"]) == ("recovered", "present_in_table", feed.split("_5min")[0])
        assert m["previous"]["status"] == "unrecoverable"
        assert m["previous"]["recovery_metadata"]["method"] == "provider_horizon_exhausted"  # la prueba de entonces no se pierde
        assert await blocking_requirement_keys(c, [GapRequirement("x", feed, "binance", "perpetual", SYM, a, a + 3 * P5)]) == set()
    r = await R.concilia(c, ahora=ahora, historia="completa")
    assert r["conciliados_en_tabla"] == r["miradas_en_tabla"] == 0


@pytest.mark.asyncio
async def test_h_detras_del_horizonte_solo_se_miran_las_cerradas_por_eso(base) -> None:
    c, _ = base
    a = datetime(2026, 10, 19, 10, tzinfo=UTC)
    await c.executemany(LLENA["long_short_ratio"], [(a + i * P5, SYM) for i in range(3)])
    suya = await _de_horizonte(c, "long_short_ratio", a)
    abierta = await _hueco(c, "long_short_ratio", "5min", P5, a, a + 3 * P5, "otro")
    r = await R.concilia(c, ahora=datetime(2026, 12, 19, 15, tzinfo=UTC), historia="completa")
    assert (r["conciliados_en_tabla"], r["miradas_en_tabla"]) == (1, 1)
    assert [await c.fetchval("SELECT status FROM data_gap WHERE id=$1", i) for i in (suya, abierta)] == ["recovered", "unresolved"]


# --------------------------------------------------------------- la historia: primera corrida por tramos, con tope


@pytest.mark.asyncio
async def test_la_historia_se_recorre_por_tramos_y_despues_solo_el_horizonte(base, tmp_path) -> None:
    """Un hueco de hace 60 dias con su vela: la corrida con la historia ya "completa" no lo mira (solo el horizonte);
    sin cursor, con tope 0, avanza un tramo de 7 dias por corrida, el cursor pasa por el latido y acaba "completa"."""
    c, _ = base
    ahora = datetime(2026, 12, 20, 14, tzinfo=UTC)
    viejo = ahora - timedelta(days=60)
    gid = await _hueco(c, "ohlcv_1min", "1min", MIN, viejo, viejo + MIN, "detector")
    await _vela(c, viejo)

    r = await R.concilia(c, ahora=ahora, historia="completa")
    assert r == {"conciliados_en_tabla": 0, "miradas_en_tabla": 0, "historia_conciliada": "completa"}

    historia, corridas, latido = None, 0, tmp_path / "latido.json"
    while historia != "completa":
        r = await R.concilia(c, ahora=ahora, historia=historia, tope_s=0)
        R.escribe_latido(latido, r)
        historia, corridas = R.historia_del_latido(latido), corridas + 1
        if corridas == 1:
            assert r["conciliados_en_tabla"] == 1 and historia != "completa"
    # 60 dias menos el horizonte de 200 h son ~52 dias: 8 tramos de 7 dias
    assert corridas == 8
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", gid) == "recovered"
    latido.write_text("{no es json", encoding="utf-8")
    assert R.historia_del_latido(latido) is None
    latido.write_text(json.dumps({"historia_conciliada": "2026-12-01T00:00:00"}), encoding="utf-8")
    assert R.historia_del_latido(latido) is None  # sin zona no vale como cursor


# ------------------------------------------------------------- L4-R2: un candado no tumba la corrida de recupera


async def _retiene(schema: str, gid: int):
    """(otra, recup): ``otra`` retiene la fila ``gid`` (FOR UPDATE, sin confirmar); ``recup`` lleva el lock_timeout
    del pool (app/db.py)."""
    ajustes = {"search_path": f'"{schema}", public', "timezone": "UTC"}
    otra = await asyncpg.connect(_dsn(), server_settings=ajustes)
    recup = await asyncpg.connect(_dsn(), server_settings={**ajustes, "lock_timeout": "3s"})
    await otra.execute("BEGIN")
    await otra.execute("SELECT 1 FROM data_gap WHERE id=$1 FOR UPDATE", gid)
    return otra, recup


@pytest.mark.asyncio
async def test_r2_a_una_fila_retenida_no_tumba_la_corrida(base, tmp_path, capsys) -> None:
    """Otra conexion retiene una fila cerrable mas que el lock_timeout: la corrida pide a la fuente, recupera lo suyo
    y deja el aviso en el latido; la fila retenida no cambia y la corrida siguiente, sin candado, la cierra."""
    c, schema = base
    ahora = datetime(2026, 12, 20, 14, tzinfo=UTC)
    t = ahora - timedelta(hours=3)
    retenida = await _hueco(c, "ohlcv_1min", "1min", MIN, t, t + MIN, "detector")
    await _vela(c, t)
    t2 = t + timedelta(hours=1)
    pedir = await _hueco(c, "ohlcv_1min", "1min", MIN, t2, t2 + 3 * MIN, "detector")
    antes = await c.fetchrow(FILA, retenida)
    otra, recup = await _retiene(schema, retenida)
    fuente = _Fuente()
    try:
        try:
            r = await _corrida(recup, ahora, fuente)
        except asyncpg.exceptions.LockNotAvailableError as e:  # 21c762d: la corrida entera abortaba aqui
            r = {"excepcion": repr(e)}
        assert await c.fetchrow(FILA, retenida) == antes
    finally:
        await otra.close()
        await recup.close()

    assert r.get("concilia_aplazada") == "lock_timeout", r
    assert len(fuente.pedidas) == r["pedidas"] == 1 and r["recuperados"] == 1 and r["conciliados_en_tabla"] == 0
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", pedir) == "recovered"
    latido = tmp_path / "latido.json"
    R.escribe_latido(latido, r)
    assert json.loads(latido.read_text(encoding="utf-8"))["concilia_aplazada"] == "lock_timeout"
    assert "aplazada" in capsys.readouterr().err
    assert await c.fetchrow(FILA, retenida) == antes

    r2 = await _corrida(c, ahora + timedelta(minutes=30))

    assert r2["conciliados_en_tabla"] == 1 and "concilia_aplazada" not in r2
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", retenida) == "recovered"


@pytest.mark.asyncio
async def test_r2_a_el_cursor_de_la_historia_no_pasa_un_tramo_que_fallo(base) -> None:
    c, schema = base
    ahora = datetime(2026, 12, 20, 14, tzinfo=UTC)
    viejo = ahora - timedelta(days=60)
    gid = await _hueco(c, "ohlcv_1min", "1min", MIN, viejo, viejo + MIN, "detector")
    await _vela(c, viejo)
    historia = (viejo - timedelta(days=1)).isoformat()
    otra, recup = await _retiene(schema, gid)
    try:
        r = await R.concilia(recup, ahora=ahora, historia=historia, tope_s=0)
    finally:
        await otra.close()
        await recup.close()

    assert r == {"conciliados_en_tabla": 0, "miradas_en_tabla": 0, "historia_conciliada": historia,
                 "concilia_aplazada": "lock_timeout"}
    r = await R.concilia(c, ahora=ahora, historia=historia, tope_s=0)
    assert r["conciliados_en_tabla"] == 1 and r["historia_conciliada"] > historia
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", gid) == "recovered"


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [asyncpg.exceptions.DeadlockDetectedError, RuntimeError])
async def test_r2_b_un_error_que_no_es_de_candado_sigue_propagandose(base, monkeypatch, error) -> None:
    c, _ = base

    async def falla(*_a, **_k):
        raise error("prueba")

    monkeypatch.setattr(R, "concilia_contra_tabla", falla)
    fuente = _Fuente()
    with pytest.raises(error):
        await _corrida(c, datetime(2026, 12, 20, 14, tzinfo=UTC), fuente)
    assert fuente.pedidas == []

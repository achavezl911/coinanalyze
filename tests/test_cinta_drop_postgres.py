"""F2 PR 6 (T7a) · la cinta se poda SOLO tirando hijas enteras: hoy y ayer (UTC) enteros; anteayer si esta archivada.

En 140 (12-14) la poda por horas dejaba 3 hijas con filas y borraba la del borde fila a fila (1,69 M filas de
p20261212) para tirarla entera al dia siguiente. Aqui: (a) tres pasadas de _poda_vuelta dejan hoy y ayer con el mismo
count, tiran entera la de anteayer archivada y conservan (y declaran) la sin archivar, con CERO filas borradas: un
disparador BEFORE DELETE por fila en la madre (se clona a cada hija, tambien al DELETE directo sobre una hija, que es
lo que hace podar_temporal_tramo) cuenta cada fila borrada, y al final se comprueba que el contador muerde; (b) las
72 h, el manifiesto ausente o con 23 horas y el cambio de dia, con el reloj plantado; (c) la ruta con disponible_desde.
"""

from __future__ import annotations

import logging
import os
import shutil
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from reloj_fijo import RelojFijo

from app import api
from app import orderflow as of
from app import orderflow_lectura as lec
from app.rutas import orderflow as rutas_orderflow

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
DIA = timedelta(days=1)
POR_DIA = 6  # filas por hija, repartidas en el dia
CABECERA = "tabla\thora\tfilas\tbytes\tsha256\tescrito\n"


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


@pytest.fixture
async def conn():
    schema = f"cinta_drop_{uuid.uuid4().hex}"
    c = await asyncpg.connect(_dsn())
    await c.execute(f'CREATE SCHEMA "{schema}"')
    await c.execute(f'SET search_path TO "{schema}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute(SCHEMA_SQL)
    await c.execute("CREATE TABLE borrados_cinta (n int)")
    await c.execute("CREATE FUNCTION cuenta_borrado() RETURNS trigger LANGUAGE plpgsql AS "
                    "$$BEGIN INSERT INTO borrados_cinta VALUES (1); RETURN OLD; END$$")
    await c.execute("CREATE TRIGGER cuenta_borrado BEFORE DELETE ON orderflow_cinta FOR EACH ROW "
                    "EXECUTE FUNCTION cuenta_borrado()")
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await c.close()


def _t(dia: date, horas: float = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, tzinfo=UTC) + timedelta(hours=horas)


async def _hija(conn, dia: date, symbol: str = "BTC") -> None:
    await conn.execute("SELECT ensure_temporal_partitions($1, 0, 0)", _t(dia))
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id)"
        " VALUES ($1, 'binance_usdm', $2, 100000, 0.01, 1000, true, $3)",
        [(_t(dia, 24 * k / POR_DIA + 0.5), symbol, f"{dia}-{k}") for k in range(POR_DIA)])


async def _filas(conn, dia: date) -> int | None:
    nombre = f"orderflow_cinta_p{dia:%Y%m%d}"
    if await conn.fetchval("SELECT to_regclass(format('%I.%I', current_schema(), $1::text))", nombre) is None:
        return None
    return await conn.fetchval(f'SELECT count(*) FROM "{nombre}"')


def _manifiesto(ruta: Path, horas: dict[date, int]) -> Path:
    """El formato real (PR 6b: una linea sin sus 6 columnas buenas no archiva): 1 fila por hora, >= las de _hija."""
    resto = f"\t1\t1\t{'a' * 64}\t2026-11-01T00:13:00Z\n"
    lineas = [f"orderflow_cinta\t{dia.isoformat()}T{h:02d}:00:00Z{resto}" for dia, n in horas.items() for h in range(n)]
    # la misma hora de OTRA tabla no archiva la cinta
    lineas += [f"orderflow_celda\t{dia.isoformat()}T{h:02d}:00:00Z{resto}" for dia in horas for h in range(24)]
    ruta.write_text(CABECERA + "".join(lineas), encoding="utf-8")
    return ruta


def _ajustes(ruta: Path):
    return of.get_settings().model_copy(update={"ORDERFLOW_TAPE_MANIFEST_PATH": str(ruta)})


def _reloj(monkeypatch, ahora: datetime) -> None:
    monkeypatch.setattr(of, "_ahora", lambda: ahora, raising=False)


async def test_a_tres_pasadas_hoy_y_ayer_enteros_anteayer_archivada_tirada_y_sin_archivar_declarada(
        conn, tmp_path, monkeypatch, caplog) -> None:
    ahora = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)  # lejos de la medianoche
    _reloj(monkeypatch, ahora)
    hoy = ahora.date()
    ayer, anteayer, antes = hoy - DIA, hoy - 2 * DIA, hoy - 3 * DIA
    for dia in (hoy, ayer, anteayer, antes):
        await _hija(conn, dia)
    s = _ajustes(_manifiesto(tmp_path / "MANIFIESTO.tsv", {anteayer: 24, antes: 0}))
    with caplog.at_level(logging.INFO, logger=of.LOGGER.name):
        for _ in range(3):
            await of._poda_vuelta(conn, None, s)
    assert await _filas(conn, anteayer) is None  # archivada: tirada entera
    assert await _filas(conn, antes) == POR_DIA  # sin archivar y a menos de 72 h: se queda entera
    assert [await _filas(conn, d) for d in (hoy, ayer)] == [POR_DIA, POR_DIA]
    assert await conn.fetchval("SELECT count(*) FROM borrados_cinta") == 0
    assert caplog.text.count(f"orderflow_cinta_sin_archivar dia={antes.isoformat()} horas_sin_archivar=24") == 3
    # el contador muerde: un DELETE sobre una hija se cuenta
    await conn.execute(f'DELETE FROM "orderflow_cinta_p{hoy:%Y%m%d}" WHERE id = $1', f"{hoy}-0")
    assert await conn.fetchval("SELECT count(*) FROM borrados_cinta") == 1


async def test_a_la_sin_archivar_va_al_detalle_del_latido(conn, tmp_path, monkeypatch) -> None:
    ahora = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
    _reloj(monkeypatch, ahora)
    antes = ahora.date() - 3 * DIA
    await _hija(conn, antes)
    salud = {"caidas": {}, "mal_formados": {}, "escrito": 0.0}
    await of._poda_vuelta(conn, None, _ajustes(tmp_path / "no-existe.tsv"), salud=salud)
    alm = of.Almacen({}, {}, 0.0)
    assert f"cinta_sin_archivar={antes:%Y%m%d}:24h" in of.estado(alm, salud, 0.0)[1]


async def test_b_la_sin_archivar_se_tira_a_las_72_h_del_final_de_su_dia(conn, tmp_path, monkeypatch, caplog) -> None:
    # PR 6b: a las 72 h solo se tira sin copia con el disco en apuros (aqui, 5 GB libres < 20)
    monkeypatch.setattr(shutil, "disk_usage", lambda _ruta: shutil._ntuple_diskusage(10**12, 10**12 - 5 * 10**9, 5 * 10**9))
    dia = date(2026, 11, 2)
    fin = _t(dia + DIA)
    await _hija(conn, dia)
    s = _ajustes(_manifiesto(tmp_path / "M.tsv", {dia: 23}))
    _reloj(monkeypatch, fin + timedelta(hours=72))
    await of._poda_vuelta(conn, None, s)
    assert await _filas(conn, dia) == POR_DIA  # a 72 h justas todavia no
    _reloj(monkeypatch, fin + timedelta(hours=72, minutes=1))
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        await of._poda_vuelta(conn, None, s)
    assert await _filas(conn, dia) is None
    assert f"orderflow_cinta_vencida_tirada dia={dia.isoformat()} horas_sin_copia=1 horas=23 " in caplog.text
    assert await conn.fetchval("SELECT count(*) FROM borrados_cinta") == 0


@pytest.mark.parametrize("horas", [None, 23, 24])
async def test_b_manifiesto_ausente_o_con_23_horas_es_sin_archivar(conn, tmp_path, monkeypatch, caplog,
                                                                   horas) -> None:
    hoy = date(2026, 11, 20)
    anteayer = hoy - 2 * DIA
    _reloj(monkeypatch, _t(hoy, 6))
    await _hija(conn, anteayer)
    ruta = tmp_path / "M.tsv" if horas is None else _manifiesto(tmp_path / "M.tsv", {anteayer: horas})
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        await of._poda_vuelta(conn, None, _ajustes(ruta))
    if horas == 24:
        assert await _filas(conn, anteayer) is None
        assert "orderflow_cinta_sin_archivar" not in caplog.text
    else:
        assert await _filas(conn, anteayer) == POR_DIA
        faltan = 24 - (horas or 0)
        assert f"orderflow_cinta_sin_archivar dia={anteayer.isoformat()} horas_sin_archivar={faltan}" in caplog.text
        if horas is None:
            assert "orderflow_cinta_manifiesto_ilegible" in caplog.text
    assert await conn.fetchval("SELECT count(*) FROM borrados_cinta") == 0


async def test_b_cambio_de_dia_2359_conserva_hoy_y_ayer_0001_ayer_de_antes_es_anteayer(conn, tmp_path,
                                                                                      monkeypatch) -> None:
    hoy = date(2026, 11, 20)
    ayer, antes = hoy - DIA, hoy - 2 * DIA
    for d in (hoy, ayer, antes):
        await _hija(conn, d)
    s = _ajustes(_manifiesto(tmp_path / "M.tsv", {ayer: 24}))  # ayer ya archivada; antes no
    _reloj(monkeypatch, _t(hoy, 24) - timedelta(minutes=1))
    await of._poda_vuelta(conn, None, s)
    assert [await _filas(conn, d) for d in (hoy, ayer, antes)] == [POR_DIA, POR_DIA, POR_DIA]
    _reloj(monkeypatch, _t(hoy, 24) + timedelta(minutes=1))
    await of._poda_vuelta(conn, None, s)
    assert [await _filas(conn, d) for d in (hoy, ayer, antes)] == [POR_DIA, None, POR_DIA]
    assert await conn.fetchval("SELECT count(*) FROM borrados_cinta") == 0


class _Adquisicion:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    async def __aenter__(self):
        return self._conexion

    async def __aexit__(self, *_exc) -> None:
        return None


class _Pool:
    def __init__(self, conexion) -> None:
        self._conexion = conexion

    def acquire(self) -> _Adquisicion:
        return _Adquisicion(self._conexion)


class _Peticion:
    def __init__(self, **query) -> None:
        self.query_params = query
        self.app = api.app  # lote 5: la ruta (app/rutas/orderflow.py) toma el pool de request.app.state


async def _ruta(symbol: str, minutos: int) -> dict:
    q = {"symbol": symbol, "minutos": minutos, "limit": 1000}
    return await rutas_orderflow.orderflow_cinta(_Peticion(**q), symbol=symbol, venues=None, min_usd=None,
                                                 minutos=minutos, limit=1000)


async def test_c_la_ruta_recorta_a_disponible_desde_y_60_min_igual(conn, monkeypatch) -> None:
    monkeypatch.setattr(api.app.state, "pool", _Pool(conn), raising=False)
    ahora = await conn.fetchval("SELECT now()")
    ayer0 = _t(ahora.date() - DIA)
    await conn.execute("SELECT ensure_temporal_partitions($1::timestamptz, 3, 1)", ahora)
    await RelojFijo(monkeypatch, ahora).en(conn)  # la ruta, y su SQL, preguntan por el mismo «ayer» que las marcas
    marcas = {"anteayer": ayer0 - timedelta(seconds=1), "ayer": ayer0 + timedelta(seconds=1),
              "2h": ahora - timedelta(hours=2), "10min": ahora - timedelta(minutes=10)}
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id)"
        " VALUES ($1, 'binance_usdm', 'BTC', 100000, 0.01, 1000, true, $2)", [(t, k) for k, t in marcas.items()])
    r = await _ruta("BTC", 2880)
    assert sorted(o["id"] for o in r["operaciones"]) == ["10min", "2h", "ayer"]  # anteayer no se promete
    assert r["disponible_desde"] == lec.iso(marcas["ayer"]) and r["minutos"] == 2880 and not r["truncada"]
    # la fila de anteayer no adelanta disponible_desde: con otra a las 00:00Z de ayer justas, es esa medianoche
    await conn.execute("INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id)"
                       " VALUES ($1, 'binance_usdm', 'BTC', 100000, 0.01, 1000, true, 'ayer0')", ayer0)
    assert (await _ruta("BTC", 2880))["disponible_desde"] == lec.iso(ayer0)
    r60 = await _ruta("BTC", 60)
    como_main = await conn.fetch("SELECT id FROM orderflow_cinta WHERE symbol = 'BTC' AND ts >= now() - interval '60 min'")
    assert [o["id"] for o in r60["operaciones"]] == [f["id"] for f in como_main] == ["10min"]
    # sin filas desde ayer 00:00Z hasta la primera: disponible_desde es la primera fila
    primera = ahora - timedelta(hours=3)
    await conn.execute("INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id)"
                       " VALUES ($1, 'binance_usdm', 'ETH', 3000, 1, 3000, false, 'e1')", primera)
    re = await _ruta("ETH", 2880)
    assert re["disponible_desde"] == lec.iso(primera) and [o["id"] for o in re["operaciones"]] == ["e1"]

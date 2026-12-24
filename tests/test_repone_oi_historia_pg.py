"""L77 · tools/archivo/repone_oi.py repone-historia contra una base con la forma de la de 140, a escala: la tabla de 5 min empieza
a las 00:05 de D0; antes, cinco dias con su resumen medido y sus barras podadas (las que guardamos en otro sitio), y nada mas
atras: de ahi sale lo publico. Las sesiones viejas tienen OI menos dos. Las fechas van contra hoy: la herramienta mide desde el now() de la base.
"""
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import math
import os
import signal
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from l76a_base import nombre  # noqa: F401 - la fixture del esquema, uno por fichero
from reloj_fijo import RelojFijo
from repara_diario_siembra import BTC, ETH, SOL, corta_en, dsn, dsn_de, fila_sesion

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/archivo"))
import repone_oi as r  # noqa: E402

from app import daily_agg as d  # noqa: E402
from app import ingest  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.datos import data_gap as DG  # noqa: E402
from app.datos import oi_bybit, open_interest  # noqa: E402

CINCO = timedelta(minutes=5)
UN_DIA = timedelta(days=1)
SERIES = (BTC, ETH, SOL)
TABLAS = ("open_interest", "oi_bybit")
RESUMENES = ("open_interest_daily", "daily_session_agg")
PODA = 365
TOPE = r.TOPE_LOTE_S
SIN_PRISA = "import sys, repone_oi as r; r.TOPE_LOTE_S = 60; sys.exit(r.main())"


@pytest.fixture(autouse=True)
def sin_prisa(monkeypatch):
    """El tope de tiempo de un lote tiene su prueba: en las demas, una maquina cargada no decide si pasan."""
    monkeypatch.setattr(r, "TOPE_LOTE_S", 60)


@pytest.fixture
def poda_de_140(monkeypatch):
    """HARD_DATA_RETENTION_DAYS como la lee la herramienta: del entorno del servicio."""
    monkeypatch.setenv("HARD_DATA_RETENTION_DAYS", str(PODA))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


_AHORA: datetime  # cuando empieza la prueba, leido una vez: con las 00:00Z por medio, el dia de lo sembrado y el del fichero son el mismo


@pytest.fixture(autouse=True)
def ahora():
    global _AHORA
    _AHORA = datetime.now(UTC)


@pytest.fixture
def d0(ahora) -> date:
    return _AHORA.date() - timedelta(days=100)


def m(dia: date) -> datetime:
    return datetime(dia.year, dia.month, dia.day, tzinfo=UTC)


def barra(tabla: str, s: str, ts: datetime) -> tuple[float, float, float, float]:
    i, k = ts.timestamp() / 300, TABLAS.index(tabla) * 3 + SERIES.index(s)
    o, c = (1e9 * (k + 1) * (1 + 0.01 * math.sin((i + j) * 0.37 + k)) for j in (0, 1))
    return o, max(o, c), min(o, c), c


def del_dia(tabla: str, s: str, dia: date) -> dict[datetime, tuple]:
    return {ts: barra(tabla, s, ts) for ts in (m(dia) + i * CINCO for i in range(288))}


def nuestras(tabla: str, s: str, dia: date) -> dict[datetime, tuple]:
    """Las que medimos: con el recorrido de dentro, que lo publico no trae."""
    return {ts: (v[0], v[1] * 1.001, v[2] * 0.999, v[3]) for ts, v in del_dia(tabla, s, dia).items()}


def historia(ruta: Path, desde: date, hasta: date, *, sin=(), tablas=TABLAS, propias=5, vacios=()) -> tuple[list[r.Dia], str]:
    """El fichero de extrae-historia de esos dias, escrito y leido. `sin`: instantes que la bolsa publico a cero. `propias`: hasta
    cuantos dias antes de D0 van las que medimos. `vacios`: dias sin instante claro."""
    d0 = _AHORA.date() - timedelta(days=100)
    lineas = ["\t".join(r.CABECERA_DIA)]
    for i in range((hasta - desde).days + 1):
        for t in tablas:
            for s in SERIES:
                dia = hasta - i * UN_DIA
                de = nuestras if (d0 - dia).days <= propias else del_dia
                barras = {ts: v for ts, v in de(t, s, dia).items() if ts not in sin and dia not in vacios}
                lineas.append("\t".join((t, f"{s}/{dia}", r.escribe_barras(dia, barras), "no se escribe: motivo" if dia in vacios else de.__name__, "a" * 64)))
    ruta.write_text("\n".join(lineas) + "\n")
    sha = hashlib.sha256(ruta.read_bytes()).hexdigest()
    return r.lee(ruta, sha, r.dias_de), sha


async def _sesion(c, s: str, dia: date, *, vacia: bool, vieja: bool) -> None:
    ini, fin = d.session_bounds(dia)
    como = dict.fromkeys(("oi_open", "oi_close", "oi_high", "oi_low")) if vacia else {}
    if vieja:  # de antes de que la fila dijera cuanto midio: todas las cuentas a NULL
        como |= dict.fromkeys(("session_coverage_version", "session_expected_minutes", "futures_ohlcv_minutes", "spot_2v_minutes",
                               "session_expected_5m_samples", "oi_5m_samples", "funding_5m_samples"))
    elif vacia:
        como |= {"oi_5m_samples": 100}
    await fila_sesion(c, f"{s}/{dia}", **como)


@pytest.fixture
async def c(nombre, d0):  # noqa: F811
    conn = await asyncpg.connect(dsn(), server_settings={"search_path": f"{nombre},public", "timezone": "UTC", "lock_timeout": "8s"})
    try:
        await conn.execute("TRUNCATE open_interest, oi_bybit, ohlcv, funding_rate, data_gap, reparacion_diaria, open_interest_daily, "
                           "daily_session_agg CASCADE")
        await conn.execute("INSERT INTO symbols(symbol, base_asset) SELECT $1, base_asset FROM market_assets LIMIT 1 ON CONFLICT DO NOTHING", SOL)
        for t in TABLAS:
            for s in SERIES:
                vivas = [(ts, s, "5min", *v) for i in range(4) for ts, v in nuestras(t, s, d0 + i * UN_DIA).items() if ts > m(d0)]
                await conn.copy_records_to_table(t, records=vivas)
        await d.rollup_open_interest_daily(conn)
        for t in TABLAS:
            for s in SERIES:  # medidos con las nuestras, que la poda ya se llevo
                for i in range(1, 6):
                    await conn.execute("INSERT INTO open_interest_daily VALUES($1,$2,$3,$4,$5,$6,$7,$8,288,$9)", d0 - i * UN_DIA, s, r.TABLAS[t][1],
                                       *r.resume(nuestras(t, s, d0 - i * UN_DIA)).values(), m(d0) + timedelta(seconds=i, microseconds=123457))
        for s in SERIES:
            for i in range(-14, 3):
                await _sesion(conn, s, d0 + i * UN_DIA, vacia=i in (-10, -9), vieja=i < -9)
        yield conn
    finally:
        await conn.close()


@pytest.fixture
async def parado(c, nombre, monkeypatch):  # noqa: F811
    """El now() de la base, quieto en _AHORA: para las pruebas que miran el dia justo de un borde que avanza cada dia."""
    await RelojFijo(monkeypatch, _AHORA).en(c)
    yield
    for f in ("now", "clock_timestamp", "statement_timestamp", "transaction_timestamp"):  # el esquema es de todo el fichero
        await c.execute(f'DROP FUNCTION "{nombre}".{f}()')


async def _foto(c, *tablas: str) -> dict[str, list[str]]:
    """Cada fila entera, con sus sellos."""
    return {t: [f[0] for f in await c.fetch(f"SELECT to_jsonb(t)::text FROM {t} t ORDER BY 1")]
            for t in tablas or (*TABLAS, *RESUMENES, "data_gap")}


async def _pone(c, dias, *, escribe=True, lotes=None, poda=PODA) -> int:
    async def nada(_s: float) -> None:
        return None
    return await r.repone_historia(c, dias, "b" * 64, escribe=escribe, lotes=lotes, poda_dias=poda, espera=nada)


async def _hora(c) -> None:
    """La pasada horaria del job diario, en lo que toca al OI: resumen, barrido de huecos y poda."""
    async with c.transaction():
        await d.rollup_open_interest_daily(c)
        await ingest.barrido_cadencia_persistido(c, SERIES, hard_days=PODA, ahora=_AHORA - timedelta(days=96))
        await open_interest.retencion(c, PODA)
        await oi_bybit.retencion(c, PODA)


async def _huecos_oi(c) -> list[tuple]:
    return [tuple(f) for f in await c.fetch("SELECT symbol, exchange, start_ts, end_ts, status FROM data_gap "
                                            "WHERE feed = 'open_interest_5min' ORDER BY 1, 2, 3")]


# ----------------------------------------------------------------- poner


async def test_pone_lo_que_falta_y_no_toca_ningun_resumen_medido(c, d0, tmp_path, capsys) -> None:
    dias, _ = historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0)
    antes = await _foto(c)
    vivas = {t: await c.fetch(f"SELECT xmin::text, * FROM {t} ORDER BY symbol, ts") for t in TABLAS}
    cifras = "SELECT day, symbol, source, oi_open, oi_high, oi_low, oi_close, samples, expected_samples FROM open_interest_daily "
    medidos = await c.fetch(cifras + "WHERE samples = 288 ORDER BY 2, 3, 1")
    assert len(medidos) == 6 * 8  # cinco podados y los tres vivos enteros
    medidas = await c.fetch("SELECT xmin::text, * FROM daily_session_agg WHERE oi_close IS NOT NULL ORDER BY 2, 3")

    assert await _pone(c, dias, escribe=False) == 0
    mirado = capsys.readouterr().out
    assert await _foto(c) == antes and not await c.fetchval("SELECT count(*) FROM reparacion_diaria")
    assert await _pone(c, dias) == 0
    dicho = capsys.readouterr().out
    # 12 dias enteros mas la barra de las 00:00 de D0, en seis series: siete dias sin resumen, cinco medidos, y D0, que tenia 287
    resumen = (f"{(12 * 288 + 1) * 6} filas en 5 lotes; ya_estaban={287 * 6} sin_dato=0; resumenes diarios nuevos=42, "
               "identicos=30, completados=6; sesiones sin OI que se llenan=6; huecos cerrados=0")
    assert f"repuestas: {resumen}" in dicho and f"repondria: {resumen}" in mirado
    lineas = [x.replace("repuestas", "repondria").split(" lote=")[0] for x in dicho.splitlines() if x.startswith("lote ")]
    assert lineas == [x for x in mirado.splitlines() if x.startswith("lote ")]  # la simulacion dice lo mismo lote a lote

    for t in TABLAS:
        filas = {(f["symbol"], f["ts"]): f for f in await c.fetch(f"SELECT xmin::text, * FROM {t}")}
        assert len(filas) == 3 * 16 * 288 and all(filas[f["symbol"], f["ts"]] == f for f in vivas[t])
        for x in dias:
            if x.tabla == t and x.dia < d0:
                assert all(tuple(filas[x.symbol, ts][k] for k in r.CAMPOS) == v for ts, v in x.barras.items())
    assert await c.fetch(cifras + "WHERE day >= $1 AND day <> $2 ORDER BY 2, 3, 1", d0 - 5 * UN_DIA, d0) == medidos
    for t in TABLAS:  # D0 gana la barra que le faltaba: la de las 00:00, que es su apertura
        for s in SERIES:
            f = await c.fetchrow("SELECT * FROM open_interest_daily WHERE symbol=$1 AND source=$2 AND day=$3", s, r.TABLAS[t][1], d0)
            assert {k: f[k] for k in r.RESUMEN_DIA} == r.resume(nuestras(t, s, d0)) and f["samples"] == 288
    for f in medidas:
        assert await c.fetchrow("SELECT xmin::text, * FROM daily_session_agg WHERE symbol=$1 AND session_date=$2", f["symbol"], f["session_date"]) == f
    # el dia sin resumen sale de las barras; la sesion, de las suyas y solo en su OI
    for t in TABLAS:
        for dia in (d0 - 6 * UN_DIA, d0 - 7 * UN_DIA, d0 - 12 * UN_DIA):
            vs = list(del_dia(t, ETH, dia).values())
            f = await c.fetchrow("SELECT * FROM open_interest_daily WHERE symbol=$1 AND source=$2 AND day=$3", ETH, r.TABLAS[t][1], dia)
            assert tuple(f[k] for k in r.RESUMEN_DIA) == (vs[0][0], max(v[1] for v in vs), min(v[2] for v in vs), vs[-1][3], 288)
    ini, fin = d.session_bounds(d0 - 10 * UN_DIA)
    f = await c.fetchrow("SELECT * FROM daily_session_agg WHERE symbol=$1 AND session_date=$2", SOL, d0 - 10 * UN_DIA)
    assert (f["oi_open"], f["oi_close"]) == (barra("open_interest", SOL, ini)[0], barra("open_interest", SOL, fin - CINCO)[3])
    assert f["oi_5m_samples"] == (fin - ini) // CINCO and f["cvd_spot_usd"] == 1234.5 and f["session_coverage_version"] is None

    # y las pasadas horarias siguientes no cambian ninguna cifra ni declaran un hueco
    hecho = await _foto(c, *TABLAS, "daily_session_agg")
    await _hora(c)
    assert await _foto(c, *TABLAS, "daily_session_agg") == hecho and await _huecos_oi(c) == []
    assert await c.fetch(cifras + "WHERE day >= $1 AND day <> $2 ORDER BY 2, 3, 1", d0 - 5 * UN_DIA, d0) == medidos

    capsys.readouterr()
    assert await _pone(c, dias) == 0  # repetida
    assert "repuestas: 0 filas en 0 lotes" in capsys.readouterr().out and await c.fetchval("SELECT max(lote) FROM reparacion_diaria") == 5


async def test_el_dia_cuyo_resumen_no_es_el_de_sus_barras_no_se_escribe_y_se_dice(c, d0, tmp_path, capsys) -> None:
    """Un resumen que dice 10 muestras y no es el de sus diez ultimas barras, uno al que solo le baila una cifra, y uno de lo
    publico donde habia uno medido: los tres se quedan como estan, sin barras. Los demas salen."""
    await c.execute("UPDATE open_interest_daily SET samples=10 WHERE day=$1 AND symbol=$2 AND source='bybit'", d0 - UN_DIA, BTC)
    await c.execute("UPDATE open_interest_daily SET oi_high=oi_high*(1+1e-15::float8) WHERE day=$1 AND symbol=$2 AND source='coinalyze'", d0 - 2 * UN_DIA, ETH)
    cifras = "SELECT day, symbol, source, oi_open, oi_high, oi_low, oi_close, samples FROM open_interest_daily WHERE day <> $1 ORDER BY 1, 2, 3"
    antes = await c.fetch(cifras, d0)
    dias, _ = historia(tmp_path / "h.tsv", d0 - 5 * UN_DIA, d0, propias=4)
    for escribe in (False, True):
        assert await _pone(c, dias, escribe=escribe) == 3
        dicho = capsys.readouterr().out
        malos = [f"oi_bybit {BTC}/{d0 - UN_DIA}", f"open_interest {ETH}/{d0 - 2 * UN_DIA}", *(f"{t} {s}/{d0 - 5 * UN_DIA}" for t in TABLAS for s in SERIES)]
        assert all(f"NO SE ESCRIBE {x}: el resumen guardado" in dicho for x in malos) and "8 dias sin escribir" in dicho
    for x in malos:
        t, clave = x.split(" ")
        s, dia = clave.split("/")
        assert not await c.fetchval(f"SELECT count(*) FROM {t} WHERE symbol=$1 AND ts >= $2 AND ts < $3", s, *(m(date.fromisoformat(dia)) + i * UN_DIA for i in (0, 1)))
    assert await c.fetchval("SELECT count(*) FROM oi_bybit WHERE symbol=$1 AND ts < $2", BTC, m(d0)) == 3 * 288
    await d.rollup_open_interest_daily(c)
    assert await c.fetch(cifras, d0) == antes


MEDIDAS = 10  # las del 2026-07-23: de 23:10Z a 23:55Z


async def _a_medias(c, tmp_path, dia: date, d0: date, cuales=slice(-MEDIDAS, None)) -> list[r.Dia]:
    """`dia` como el 2026-07-23 de 140: de el solo medimos las diez ultimas barras, ya podadas, y su resumen es el de `cuales`. Las
    otras 278 del fichero son publicas."""
    dias = []
    for x in historia(tmp_path / "h.tsv", dia - UN_DIA, d0, propias=(d0 - dia).days - 1 if dia < d0 else 1)[0]:
        if x.dia == dia:
            medidas = nuestras(x.tabla, x.symbol, dia)
            x = dataclasses.replace(x, barras=x.barras | dict(sorted(medidas.items())[-MEDIDAS:]))
            suyo = r.resume(dict(sorted(medidas.items())[cuales]))
            assert suyo["samples"] == MEDIDAS
            await c.execute("UPDATE open_interest_daily SET oi_open=$1, oi_high=$2, oi_low=$3, oi_close=$4, samples=$5 "
                            "WHERE day=$6 AND symbol=$7 AND source=$8", *suyo.values(), dia, x.symbol, r.TABLAS[x.tabla][1])
        dias.append(x)
    return dias


async def _resumenes(c, *dias: date) -> list[tuple]:
    return [tuple(f) for f in await c.fetch("SELECT day, symbol, source, oi_open, oi_high, oi_low, oi_close, samples FROM open_interest_daily "
                                            "WHERE day = ANY($1::date[]) ORDER BY 1, 2, 3", dias)]


async def test_el_dia_del_que_solo_se_midieron_sus_ultimas_barras_se_completa_y_vuelve(c, d0, tmp_path, capsys) -> None:
    dia, enteros = d0 - 5 * UN_DIA, [d0 - i * UN_DIA for i in range(1, 5)]
    dias = await _a_medias(c, tmp_path, dia, d0)
    antes, medidos = await _foto(c), await _resumenes(c, *enteros)
    for escribe in (False, True):
        assert await _pone(c, dias, escribe=escribe) == 0
        # las seis de D0, que tenia 287, y las seis de este dia; los cuatro enteros de en medio, identicos
        assert "identicos=24, completados=12;" in (dicho := capsys.readouterr().out) and "NO SE ESCRIBE" not in dicho
    assert await _resumenes(c, *enteros) == medidos
    completo = await _resumenes(c, dia)
    assert completo == sorted((dia, x.symbol, r.TABLAS[x.tabla][1], *r.resume(x.barras).values()) for x in dias if x.dia == dia)
    assert {f[-1] for f in completo} == {288}
    await _hora(c)
    assert await _resumenes(c, dia, *enteros) == sorted(completo + medidos) and await _huecos_oi(c) == []
    for lote in range(await c.fetchval("SELECT max(lote) FROM reparacion_diaria"), 0, -1):
        assert await r.deshace(c, lote, escribe=True) == 0
    vivos = [str(d0 + i * UN_DIA) for i in (1, 2, 3)]  # a estos la pasada horaria les renovo el sello
    assert {t: [x for x in v if t != "open_interest_daily" or not any(y in x for y in vivos)] for t, v in (await _foto(c)).items()} == {
        t: [x for x in v if t != "open_interest_daily" or not any(y in x for y in vivos)] for t, v in antes.items()}


@pytest.mark.parametrize("como", ["baila una cifra", "son las primeras", "son las penultimas", "le quedan barras vivas"])
async def test_el_resumen_a_medias_que_no_es_el_de_sus_ultimas_barras_no_se_escribe(c, d0, tmp_path, capsys, como) -> None:
    dia = d0 if como == "le quedan barras vivas" else d0 - 5 * UN_DIA
    cuales = {"son las primeras": slice(0, MEDIDAS), "son las penultimas": slice(-MEDIDAS - 1, -1)}.get(como, slice(-MEDIDAS, None))
    dias = await _a_medias(c, tmp_path, dia, d0, cuales)
    malos = [f"{t} {s}/{dia}" for t in TABLAS for s in SERIES]
    if como == "baila una cifra":
        await c.execute("UPDATE open_interest_daily SET oi_low=oi_low*(1-1e-15::float8) WHERE day=$1 AND symbol=$2 AND source='bybit'", dia, ETH)
        malos = [f"oi_bybit {ETH}/{dia}"]
    antes = await _resumenes(c, dia)
    barras = "SELECT count(*) FROM {} WHERE symbol=$1 AND ts >= $2 AND ts < $3"
    habia = {x: await c.fetchval(barras.format(x.split()[0]), x.split()[1].split("/")[0], m(dia), m(dia + UN_DIA)) for x in malos}
    for escribe in (False, True):
        assert await _pone(c, dias, escribe=escribe) == 3
        dicho = capsys.readouterr().out
        assert {x.split(": ")[0] for x in dicho.splitlines() if x.startswith("NO SE ESCRIBE")} == {f"NO SE ESCRIBE {x}" for x in malos}, dicho
    for x, n in habia.items():
        assert await c.fetchval(barras.format(x.split()[0]), x.split()[1].split("/")[0], m(dia), m(dia + UN_DIA)) == n
    suyas = {(s, r.TABLAS[t][1]) for t, s in (x.split("/")[0].split() for x in malos)}
    assert [f for f in await _resumenes(c, dia) if f[1:3] in suyas] == [f for f in antes if f[1:3] in suyas]


async def test_un_dia_sin_instante_claro_se_queda_sin_escribir_y_los_demas_salen(c, d0, tmp_path, capsys) -> None:
    dias, _ = historia(tmp_path / "h.tsv", d0 - 8 * UN_DIA, d0, vacios=(d0 - 7 * UN_DIA,))
    assert await _pone(c, dias) == 3 and "6 dias sin escribir" in (dicho := capsys.readouterr().out)
    assert f"NO SE ESCRIBE oi_bybit {SOL}/{d0 - 7 * UN_DIA}: no se escribe: motivo" in dicho
    assert not await c.fetchval("SELECT count(*) FROM open_interest_daily WHERE day=$1", d0 - 7 * UN_DIA)
    await _hora(c)  # y el barrido lo dice: es un hueco
    assert {(x[2], x[3]) for x in await _huecos_oi(c)} == {(m(d0 - 7 * UN_DIA), m(d0 - 6 * UN_DIA))}


async def test_la_sesion_del_dia_utc_se_llena_con_su_dia_y_nadie_la_rehace(c, d0, tmp_path, monkeypatch) -> None:
    """Hasta la del 2026-06-28 las filas de daily_session_agg son del dia UTC. Se llenan asi, y ni la pasada diaria con su tope de
    dias ni el modo corto sobre el mismo dia les ponen la ventana de Nueva York."""
    borde = d0 - 9 * UN_DIA  # D0-10 y D0-9 son las vacias
    monkeypatch.setattr(r, "ULTIMA_SESION_UTC", borde)
    await _pone(c, historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0)[0])
    async def llenas():
        return {(f["symbol"], f["session_date"]): dict(f) for f in await c.fetch("SELECT * FROM daily_session_agg WHERE session_date=ANY($1::date[])", [borde, borde - UN_DIA])}
    puestas = await llenas()
    for (s, dia), f in puestas.items():
        assert {k: f[k] for k in r.CAMPOS} | {"samples": f["oi_5m_samples"]} == r.resume(del_dia("open_interest", s, dia))
        assert f["cvd_spot_usd"] == 1234.5
    assert len(puestas) == 6
    await d.backfill(c, SERIES, 60)  # el tope de DAILY_LOOKBACK_DAYS
    assert await llenas() == puestas
    antes_del_borde = borde - UN_DIA  # una fila vieja, sin la cuenta de lo que esperaba: el modo corto no la da por entera
    ts = m(antes_del_borde) + 100 * CINCO  # al dia le falta una barra y la pone el modo corto
    await c.execute("DELETE FROM open_interest WHERE ts=$1 AND symbol=$2", ts, BTC)
    await c.execute("UPDATE open_interest_daily SET samples=287 WHERE day=$1 AND source='coinalyze' AND symbol=$2", antes_del_borde, BTC)
    assert await r.repone(c, [r.Barra(2, "open_interest", BTC, ts, barra("open_interest", BTC, ts), "x", "a" * 64)], "c" * 64, escribe=True) == 0
    assert await llenas() == puestas


async def test_la_sesion_que_rehizo_repone_sesiones_no_la_toca_ni_reponer_ni_deshacer(c, d0, tmp_path, monkeypatch) -> None:
    """SES-1: una del dia UTC con version es ya de 09:30 a 09:30 y su OI sale de los ficheros publicos, no de open_interest."""
    borde = d0 - 9 * UN_DIA
    monkeypatch.setattr(r, "ULTIMA_SESION_UTC", borde)
    monkeypatch.setattr(r, "NO_REHECHA_SQL", r.NO_REHECHA_SQL.replace("2026-06-28", str(borde)))
    suya = {"oi_open": 11.0, "oi_high": 14.0, "oi_low": 10.0, "oi_close": 13.0, "oi_5m_samples": 280}
    clave = f"{BTC}/{borde}"
    async def rehace():
        await c.execute(
            "UPDATE daily_session_agg SET oi_open=11, oi_high=14, oi_low=10, oi_close=13, oi_5m_samples=280, session_coverage_version=1,"
            " session_expected_5m_samples=288, session_expected_minutes=1440, futures_ohlcv_minutes=1440, spot_2v_minutes=0,"
            " cvd_fut_2v_minutes=0, funding_5m_samples=0 WHERE symbol=$1 AND session_date=$2", BTC, borde)
    async def esta():
        f = await c.fetchrow("SELECT * FROM daily_session_agg WHERE symbol=$1 AND session_date=$2", BTC, borde)
        return {k: f[k] for k in suya}
    await _pone(c, historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0)[0])   # la historia, como en produccion: antes
    await rehace()
    assert await r._sesiones_guardadas(c, [clave]) == {}
    ts = m(borde) + 100 * CINCO                                             # el modo corto, sobre una barra que faltaba
    await c.execute("DELETE FROM open_interest WHERE ts=$1 AND symbol=$2", ts, BTC)
    await c.execute("UPDATE open_interest_daily SET samples=287 WHERE day=$1 AND source='coinalyze' AND symbol=$2", borde, BTC)
    assert await r.repone(c, [r.Barra(2, "open_interest", BTC, ts, barra("open_interest", BTC, ts), "x", "a" * 64)], "c" * 64, escribe=True) == 0
    assert await esta() == suya
    corto = await c.fetchval("SELECT max(lote) FROM reparacion_diaria")
    assert await r.deshace(c, corto, escribe=True) == 0 and await esta() == suya


@pytest.mark.parametrize(("sesion", "utc"), [(date(2026, 6, 28), True), (date(2026, 6, 29), False)])
def test_la_ventana_de_una_sesion_a_un_lado_y_al_otro(sesion, utc) -> None:
    assert r.ventana_de(sesion) == ((m(sesion), m(sesion + UN_DIA)) if utc else d.session_bounds(sesion))


async def test_un_dia_vivo_a_medias_se_completa_y_vuelve(c, d0, tmp_path) -> None:
    """La tabla empieza a mitad de un dia que solo tiene media cuenta."""
    await c.execute("DELETE FROM open_interest WHERE ts < $1", m(d0) + timedelta(hours=12))
    await c.execute("DELETE FROM open_interest_daily WHERE day <= $1 AND source='coinalyze'", d0)
    await d.rollup_open_interest_daily(c)
    dias, _ = historia(tmp_path / "h.tsv", d0 - UN_DIA, d0)
    antes = await _foto(c)
    assert await _pone(c, dias) == 0
    f = await c.fetchrow("SELECT * FROM open_interest_daily WHERE symbol=$1 AND source='coinalyze' AND day=$2", BTC, d0)
    assert f["samples"] == 288 and f["oi_open"] == barra("open_interest", BTC, m(d0))[0]
    assert await c.fetchval("SELECT count(*) FROM open_interest WHERE ts < $1", m(d0) + timedelta(hours=12)) == 3 * (288 + 144)
    assert await r.deshace(c, 1, escribe=True) == 0 and await _foto(c) == antes


async def test_una_sesion_a_medias_espera_a_su_otro_dia(c, d0, tmp_path, capsys) -> None:
    """La sesion de D0-9 empieza la tarde de D0-10: con D0-9 solo no llega al 95 %, y se queda exactamente como estaba."""
    quien = "SELECT xmin::text, * FROM daily_session_agg ORDER BY symbol, session_date"
    antes = await c.fetch(quien)
    assert await _pone(c, historia(tmp_path / "h.tsv", d0 - 9 * UN_DIA, d0)[0]) == 0
    assert "sesiones sin OI que se llenan=0" in capsys.readouterr().out and await c.fetch(quien) == antes
    assert await _pone(c, historia(tmp_path / "h2.tsv", d0 - 10 * UN_DIA, d0)[0]) == 0
    assert "sesiones sin OI que se llenan=3" in capsys.readouterr().out
    vacias = await c.fetch("SELECT symbol, session_date FROM daily_session_agg WHERE oi_close IS NULL ORDER BY 1")
    assert [tuple(f) for f in vacias] == [(s, d0 - 10 * UN_DIA) for s in SERIES]


async def test_un_cero_de_la_bolsa_se_queda_en_hueco_declarado(c, d0, tmp_path, capsys) -> None:
    sin = {m(d0 - 2 * UN_DIA) + i * CINCO for i in (100, 101)}
    await c.execute("DELETE FROM open_interest_daily WHERE day=$1", d0 - 2 * UN_DIA)  # sin resumen: el cero no choca con el medido
    dias, _ = historia(tmp_path / "h.tsv", d0 - 3 * UN_DIA, d0, sin=sin)
    assert await _pone(c, dias) == 0 and "sin_dato=12;" in capsys.readouterr().out
    for t in TABLAS:
        assert await c.fetchval(f"SELECT count(*) FROM {t} WHERE ts = ANY($1::timestamptz[])", list(sin)) == 0
        assert await c.fetchval(f"SELECT min(oi_low) FROM {t}") > 0
    await _hora(c)
    assert await _huecos_oi(c) == [(s, b, min(sin), max(sin) + CINCO, "unresolved") for s in SERIES for b in ("binance", "bybit")]


async def test_el_borde_de_la_poda(c, parado, d0, tmp_path, capsys) -> None:
    """Con la poda a 114 dias y 14 de margen entra D0 (hace 100) y no el dia de antes. No es un fallo: el borde avanza cada dia."""
    dias, _ = historia(tmp_path / "h.tsv", d0 - 2 * UN_DIA, d0)
    assert await _pone(c, dias, poda=114) == 0
    dicho = capsys.readouterr().out
    assert f"2 dias no entran, del {d0 - 2 * UN_DIA} al {d0 - UN_DIA}" in dicho and f"entra desde el {d0}, con 14 de margen" in dicho and "repuestas: 6 filas en 1 lotes" in dicho
    n = await c.fetchval("SELECT count(*) FROM open_interest")
    await open_interest.retencion(c, 114)
    assert await c.fetchval("SELECT count(*) FROM open_interest") == n  # lo que se puso no se lo lleva la poda de hoy
    assert await _pone(c, dias, poda=115) == 0 and "repuestas: 1728 filas" in capsys.readouterr().out


async def test_un_dia_que_aun_escriben_otros_no_entra(c, parado, tmp_path) -> None:
    hoy = _AHORA.date()
    with pytest.raises(r.Para, match="es de los ultimos 60 dias") as exc:
        await _pone(c, historia(tmp_path / "h.tsv", hoy - 59 * UN_DIA, hoy - 59 * UN_DIA)[0])
    assert exc.value.rc == 2
    with pytest.raises(r.Para, match="falta la barra") as exc:  # el de 60 si: lo para otra cosa
        await _pone(c, historia(tmp_path / "h2.tsv", hoy - 60 * UN_DIA, hoy - 60 * UN_DIA)[0])
    assert exc.value.rc == 3


async def test_no_deja_un_hueco_entre_lo_que_pone_y_lo_que_hay(c, d0, tmp_path) -> None:
    antes = await _foto(c)
    viejo, _ = historia(tmp_path / "h.tsv", d0 - 3 * UN_DIA, d0 - UN_DIA)  # sin D0 falta su barra de las 00:00
    with pytest.raises(r.Para, match=f"falta la barra de {d0}T00:00Z") as exc:
        await _pone(c, viejo)
    assert exc.value.rc == 3 and await _foto(c) == antes
    await _pone(c, historia(tmp_path / "h2.tsv", d0, d0)[0])
    assert await _pone(c, viejo) == 0


# ----------------------------------------------------------------- parar, seguir, dos a la vez


async def test_por_lotes_y_sigue_donde_iba(c, d0, tmp_path, capsys) -> None:
    dias, _ = historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0)
    assert await _pone(c, dias, lotes=2) == 0
    assert f"se para en 2 lotes; la misma orden sigue por el {d0 - 6 * UN_DIA}" in capsys.readouterr().out
    assert await c.fetchval("SELECT min(ts) FROM oi_bybit") == m(d0 - 5 * UN_DIA)
    await _hora(c)
    assert await _huecos_oi(c) == []  # a medias tampoco hay nada que declarar
    assert await _pone(c, dias, lotes=1) == 0 and await c.fetchval("SELECT min(ts) FROM oi_bybit") == m(d0 - 8 * UN_DIA)
    assert await _pone(c, dias) == 0 and await c.fetchval("SELECT max(lote) FROM reparacion_diaria") == 5
    a_trozos = await _foto(c, *TABLAS, "daily_session_agg")
    for lote in range(5, 0, -1):
        assert await r.deshace(c, lote, escribe=True) == 0
    await _pone(c, dias)
    assert await _foto(c, *TABLAS, "daily_session_agg") == a_trozos


async def test_muerta_a_mitad_de_un_lote(c, d0, tmp_path) -> None:
    ruta = tmp_path / "h.tsv"
    _, sha = historia(ruta, d0 - 5 * UN_DIA, d0)
    antes = await _foto(c)
    otra = await asyncpg.connect(await dsn_de(c))
    tr = otra.transaction()
    await tr.start()
    # una fila sin confirmar en el segundo lote: ahi se queda esperando, con lo suyo a medio escribir
    await otra.execute("INSERT INTO oi_bybit VALUES ($1,$2,'5min',5,6,4,5)", m(d0 - 4 * UN_DIA), BTC)
    orden = [sys.executable, "-c", SIN_PRISA, "repone-historia", str(ruta), "--sha256", sha, "--escribe", "--dsn", await dsn_de(c)]
    entorno = {**os.environ, "HARD_DATA_RETENTION_DAYS": "365", "PYTHONPATH": str(r.AQUI.parent)}
    p = await asyncio.to_thread(subprocess.Popen, orden, stdout=subprocess.PIPE, text=True, env=entorno)
    try:
        for _ in range(300):
            if await c.fetchval("SELECT count(*) FROM pg_stat_activity WHERE application_name='repone_oi' AND wait_event_type='Lock'"):
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("no llego a esperar")
        p.send_signal(signal.SIGKILL)
    finally:
        salida = await asyncio.to_thread(p.communicate)
        await tr.rollback()
        await otra.close()
    for _ in range(100):
        if not await c.fetchval("SELECT count(*) FROM pg_stat_activity WHERE application_name='repone_oi'"):
            break
        await asyncio.sleep(0.05)
    assert "lote=1" in salida[0] and "lote=2" not in salida[0]
    assert await c.fetchval("SELECT min(ts) FROM open_interest") == m(d0 - 2 * UN_DIA)  # del segundo lote, nada
    assert await c.fetchval("SELECT max(lote) FROM reparacion_diaria") == 1
    hecho = await asyncio.to_thread(subprocess.run, orden, capture_output=True, text=True, env=entorno)
    assert hecho.returncode == 0 and f"repuestas: {3 * 288 * 6} filas en 1 lotes" in hecho.stdout, hecho.stdout + hecho.stderr
    for lote in (2, 1):
        assert await r.deshace(c, lote, escribe=True) == 0
    assert await _foto(c) == antes


async def test_dos_a_la_vez_no_escriben_dos_veces(c, d0, tmp_path, poda_de_140) -> None:
    ruta = tmp_path / "h.tsv"
    _, sha = historia(ruta, d0 - 5 * UN_DIA, d0)
    orden = r.argumentos(["repone-historia", str(ruta), "--sha256", sha, "--escribe", "--dsn", await dsn_de(c)])
    salidas = await asyncio.gather(r.corre(orden), r.corre(orden), return_exceptions=True)
    assert 0 in salidas and all(x == 0 or (isinstance(x, r.Para) and x.rc == 1) for x in salidas), salidas
    for t in TABLAS:
        assert await c.fetchval(f"SELECT count(*) FROM {t}") == 3 * 9 * 288
    marcas = await c.fetch("SELECT tabla, clave FROM reparacion_diaria WHERE columna='barras'")
    assert len(marcas) == len(set(marcas)) == 6 * 6


async def test_un_lote_no_hace_esperar_al_job_ni_a_la_ingesta(c, d0, tmp_path, monkeypatch) -> None:
    """Con el lote escrito y sin confirmar, otra conexion hace lo que hacen ellos y no espera por nada. D0 va antes: su resumen es de
    los que el job rehace, y ese lote si le haria esperar (menos de TOPE_LOTE_S, y el espera 3 s)."""
    await _pone(c, historia(tmp_path / "h0.tsv", d0, d0)[0])
    otra = await asyncpg.connect(await dsn_de(c), server_settings={"lock_timeout": "300ms"})
    apunta, veces = r.rd._apunta_lote, []

    async def a_la_vez(conn, sha, cambios):
        lote = await apunta(conn, sha, cambios)
        await _hora(otra)
        async with otra.transaction():
            await ingest.sin_pisar_captura(otra, "open_interest", [(m(d0 + 3 * UN_DIA), BTC, "5min", 1.0, 1.0, 1.0, 1.0)])
            await open_interest.upsert(otra, [(m(d0 + 4 * UN_DIA), BTC, "5min", 5.0, 6.0, 4.0, 5.0)])
        veces.append(lote)
        return lote
    monkeypatch.setattr(r.rd, "_apunta_lote", a_la_vez)
    try:
        assert await _pone(c, historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0)[0]) == 0
    finally:
        await otra.close()
    assert veces == [2, 3, 4, 5, 6] and await _huecos_oi(c) == []


async def test_el_job_a_medias_no_para_un_lote(c, d0, tmp_path) -> None:
    """La pasada diaria tiene sus filas cogidas varios minutos: el lote no las necesita, salvo la de D0, que se repite luego."""
    otra = await asyncpg.connect(await dsn_de(c))
    antes = await _foto(c)
    try:
        async with otra.transaction():
            await d.rollup_open_interest_daily(otra)
            await c.execute("SET lock_timeout='300ms'")
            with pytest.raises(asyncpg.LockNotAvailableError):
                await _pone(c, historia(tmp_path / "h0.tsv", d0, d0)[0])
        assert {t: v for t, v in (await _foto(c)).items() if t != "open_interest_daily"} == {t: v for t, v in antes.items() if t != "open_interest_daily"}
        await _pone(c, historia(tmp_path / "h0.tsv", d0, d0)[0])
        async with otra.transaction():
            await d.rollup_open_interest_daily(otra)
            assert await _pone(c, historia(tmp_path / "h.tsv", d0 - 5 * UN_DIA, d0)[0]) == 0
    finally:
        await otra.close()


async def test_el_lote_que_se_pasa_de_tiempo_se_deshace(c, d0, tmp_path, monkeypatch, capsys) -> None:
    dias, _ = historia(tmp_path / "h.tsv", d0 - 5 * UN_DIA, d0)
    apunta = r.rd._apunta_lote

    async def lenta(conn, sha, cambios):
        if await conn.fetchval("SELECT max(lote) FROM reparacion_diaria"):
            await conn.execute("SELECT pg_sleep(20)")
        lote = await apunta(conn, sha, cambios)
        monkeypatch.setattr(r, "TOPE_LOTE_S", 2.0)  # para el siguiente
        return lote
    monkeypatch.setattr(r.rd, "_apunta_lote", lenta)
    with pytest.raises(r.Para, match="pasa de 2.0 s") as exc:
        await _pone(c, dias)
    assert exc.value.rc == 1 and "escritos antes, en esta corrida: 1 lotes" in capsys.readouterr().out
    assert await c.fetchval("SELECT min(ts) FROM oi_bybit") == m(d0 - 2 * UN_DIA)
    assert await c.fetchval("SELECT max(lote) FROM reparacion_diaria") == 1


def test_el_tope_del_lote_es_menor_que_lo_que_espera_un_colector() -> None:
    texto = (r.AQUI.parents[2] / "app/db.py").read_text()
    assert '"lock_timeout": "3s"' in texto and TOPE < 3 and r.PAUSA_S > 0


@pytest.mark.parametrize("llega", [True, False])
async def test_conexion_perdida_al_confirmar(c, d0, tmp_path, poda_de_140, llega) -> None:
    ruta = tmp_path / "h.tsv"
    dias, sha = historia(ruta, d0 - UN_DIA, d0)
    async with corta_en(c, b"COMMIT", llega=llega) as malo:
        with pytest.raises(r.Para, match="NO SE SABE si se escribio") as exc:
            await r.corre(r.argumentos(["repone-historia", str(ruta), "--sha256", sha, "--escribe", "--dsn", malo]))
    assert exc.value.rc == 4
    for _ in range(100):
        if not await c.fetchval("SELECT count(*) FROM pg_stat_activity WHERE application_name='repone_oi'"):
            break
        await asyncio.sleep(0.05)
    assert await c.fetchval("SELECT count(*) FROM open_interest") == 3 * (4 * 288 - 1) + (3 * 289 if llega else 0)
    assert await _pone(c, dias) == 0 and await c.fetchval("SELECT max(lote) FROM reparacion_diaria") == 1


# ----------------------------------------------------------------- deshacer


async def _hueco(c, dia: date, *, hecho: bool) -> int:
    n = await DG.registra(c, r.FEED, "cadence", "binance", r.MERCADO, BTC, r.GRANO, m(dia), m(dia) + 3 * CINCO, CINCO, "missing_interval",
                          "faltan barras", f"prueba{dia}")
    if hecho:
        await DG.marca_recuperado(c, n, "provider", '{"method": "refetch"}')
    return n


async def test_deshacer_del_ultimo_al_primero_lo_deja_byte_a_byte(c, d0, tmp_path, capsys) -> None:
    await _hueco(c, d0 - 4 * UN_DIA, hecho=False)
    await _hueco(c, d0 - 5 * UN_DIA, hecho=True)  # se recupero en su dia y la poda se llevo sus barras: no es nuestro
    dias, _ = historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0)
    antes = await _foto(c)
    fotos = []
    for _ in range(5):
        fotos.append(await _foto(c))
        assert await _pone(c, dias, lotes=1) == 0
    assert "huecos=1" in capsys.readouterr().out and [f[4] for f in await _huecos_oi(c)] == ["recovered", "recovered"]
    await _hora(c)  # el job paso entremedias y renovo sus sellos
    for lote in range(5, 0, -1):
        puesto = await _foto(c)
        assert await r.deshace(c, lote, escribe=False) == 0 and await _foto(c) == puesto
        assert await r.deshace(c, lote, escribe=True) == 0
        if lote > 1:
            assert await _foto(c, *TABLAS, "daily_session_agg", "data_gap") == {
                t: v for t, v in fotos[lote - 1].items() if t != "open_interest_daily"}
    ahora = await _foto(c)
    vivos = {t: [x for x in v if t != "open_interest_daily" or not any(str(d0 + i * UN_DIA) in x for i in (1, 2, 3))] for t, v in ahora.items()}
    assert vivos == {t: [x for x in v if t != "open_interest_daily" or not any(str(d0 + i * UN_DIA) in x for i in (1, 2, 3))] for t, v in antes.items()}
    assert not await c.fetchval("SELECT count(*) FROM reparacion_diaria WHERE deshecha_en IS NULL")
    assert await r.deshace(c, 3, escribe=True) == 0 and await _foto(c) == ahora  # otra vez, nada


async def test_no_se_quitan_las_barras_con_las_que_otro_lote_lleno_una_sesion(c, d0, tmp_path) -> None:
    """La sesion de D0-9 son la tarde de D0-10 y la mañana de D0-9: la llena el lote que trae la segunda de las dos."""
    dias, _ = historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0)
    await _pone(c, dias)
    de = dict(await c.fetch("SELECT DISTINCT clave, lote FROM reparacion_diaria WHERE tabla='daily_session_agg'"))
    assert de[f"{BTC}/{d0 - 9 * UN_DIA}"] == de[f"{BTC}/{d0 - 10 * UN_DIA}"] == 4  # D0-9 .. D0-11
    assert await r.deshace(c, 5, escribe=True) == 0  # el mas viejo no toco ninguna
    for otro in (3, 2, 1):  # estos no comparten sesion con el 4 (el 3 acaba en D0-8)
        assert await r.deshace(c, otro, escribe=False) == 0
    await c.execute("UPDATE reparacion_diaria SET lote = 9 WHERE lote = 4 AND tabla = 'daily_session_agg'")  # como si la llenara otro
    with pytest.raises(r.Para, match="lote 9 .llenaron una sesion") as exc:
        await r.deshace(c, 4, escribe=True)
    assert exc.value.rc == 3


async def test_deshacer_no_toca_lo_que_cambio_despues(c, d0, tmp_path, capsys) -> None:
    dias, _ = historia(tmp_path / "h.tsv", d0 - 8 * UN_DIA, d0)
    await _pone(c, dias)
    dia = d0 - 7 * UN_DIA
    await c.execute("UPDATE open_interest SET oi_close=oi_open WHERE ts=$1 AND symbol=$2", m(dia), BTC)
    await c.execute("UPDATE open_interest_daily SET oi_high=oi_high*2 WHERE day=$1 AND symbol=$2 AND source='bybit'", d0 - 8 * UN_DIA, ETH)
    capsys.readouterr()
    assert await r.deshace(c, 3, escribe=True) == 3
    dicho = capsys.readouterr().out
    assert "no_se_quitan=1" in dicho and f"se queda como esta open_interest_daily {ETH}/bybit/{d0 - 8 * UN_DIA}" in dicho
    assert [tuple(f) for f in await c.fetch("SELECT symbol, ts FROM open_interest WHERE ts < $1", m(d0 - 5 * UN_DIA))] == [(BTC, m(dia))]
    quedan = {(f["symbol"], f["source"], f["day"]) for f in await c.fetch("SELECT * FROM open_interest_daily WHERE day < $1", d0 - 6 * UN_DIA)}
    assert quedan == {(BTC, "coinalyze", dia), (ETH, "bybit", d0 - 8 * UN_DIA)}


async def test_si_la_poda_se_llevo_parte_vuelve_igual(c, d0, tmp_path) -> None:
    dias, _ = historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0)
    antes = await _foto(c, *RESUMENES)
    await _pone(c, dias)
    for t in TABLAS:
        await c.execute(f"DELETE FROM {t} WHERE ts < $1", m(d0 - 10 * UN_DIA) + timedelta(hours=7))
    for lote in range(5, 0, -1):
        assert await r.deshace(c, lote, escribe=True) == 0
    assert await _foto(c, *RESUMENES) == antes
    assert await c.fetchval("SELECT min(ts) FROM open_interest") == m(d0) + CINCO

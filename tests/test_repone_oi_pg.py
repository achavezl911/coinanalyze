"""L63-OI · tools/archivo/repone_oi.py contra una base de verdad: insertar solo lo que falta, rehacer los resumenes de esos
dias, cerrar los huecos, y deshacerlo todo. El hueco es el del 2026-11-16 15:30Z al 11-17 00:05Z (104 barras).
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
from l76a_base import nombre  # noqa: F401 - la fixture del esquema, uno por fichero
from repara_diario_siembra import BTC, certifica, corta_en, dsn, dsn_de, series

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/archivo"))
import repone_oi as r  # noqa: E402

from app import daily_agg as d  # noqa: E402
from app import rango  # noqa: E402
from app.datos import data_gap as DG  # noqa: E402
from app.rutas import series as rutas_series  # noqa: E402

CINCO = timedelta(minutes=5)
DESDE, HASTA = datetime(2026, 11, 16, 15, 30, tzinfo=UTC), datetime(2026, 11, 17, 0, 10, tzinfo=UTC)
INICIO, FIN = datetime(2026, 11, 15, tzinfo=UTC), datetime(2026, 11, 19, tzinfo=UTC)
TABLAS = ("open_interest", "oi_bybit")
VACIAR = ("open_interest, oi_bybit, funding_rate, liquidations, ohlcv, spot_trades_agg, futures_trades_agg, pipeline_heartbeat, "
          "data_gap, reparacion_diaria, open_interest_daily, daily_session_agg CASCADE")
SESIONES = [date(2026, 11, n) for n in (16, 17, 18)]
DIAS = [f"{BTC}/{s}/2026-11-{n}" for s in ("coinalyze", "bybit") for n in (16, 17)]


@pytest.fixture
async def c(nombre):  # noqa: F811
    conn = await asyncpg.connect(dsn(), server_settings={"search_path": f"{nombre},public", "timezone": "UTC", "lock_timeout": "8s"})
    try:
        await conn.execute(f"TRUNCATE {VACIAR}")
        yield conn
    finally:
        await conn.close()


async def _hueco(c, exchange: str, desde=DESDE, hasta=HASTA, *, agotado=False, fuente="prueba") -> int:
    n = await DG.registra(c, r.FEED, "cadence", exchange, r.MERCADO, BTC, r.GRANO, desde, hasta, CINCO, "missing_interval",
                          "faltan barras", fuente)
    if agotado:  # lo que escribe la pasada diaria de L76-A cuando el proveedor ya no lo sirve
        await DG.archiva_horizonte(c, r.FEED, exchange, r.MERCADO, BTC, r.GRANO, desde, hasta, "la fuente ya no lo sirve",
                                   FIN, FIN + CINCO, 1)
    return n


async def _planta(c, *, desde=DESDE, hasta=HASTA) -> list[r.Barra]:
    """Cuatro dias de BTC, resumenes hechos con el hueco dentro, y las barras que lo llenan."""
    await series(c, INICIO, FIN)
    await certifica(c, INICIO, FIN)
    barras = []
    for t in TABLAS:
        for f in await c.fetch(f"DELETE FROM {t} WHERE ts >= $1 AND ts < $2 RETURNING ts, oi_open, oi_close", desde, hasta):
            o, x = f["oi_open"], f["oi_close"]
            barras.append(r.Barra(0, t, BTC, f["ts"], (o, max(o, x), min(o, x), x), "publico", "a" * 64))
    await d.rollup_open_interest_daily(c)
    for s in SESIONES:
        assert await d.compute_session(c, BTC, "BTC", s)
    return sorted(barras, key=lambda b: (b.tabla, b.ts))


def _fichero(ruta: Path, barras) -> tuple[str, str]:
    lineas = ["\t".join(r.CABECERA), *("\t".join((b.tabla, b.clave, *map(repr, b.valores), b.fuente, b.origen)) for b in barras)]
    ruta.write_text("\n".join(lineas) + "\n")
    return str(ruta), hashlib.sha256(ruta.read_bytes()).hexdigest()


async def _foto(c) -> dict[str, list[tuple]]:
    """Las filas por su contenido. Fuera, los sellos que renueva cada pasada horaria: built_at y updated_at."""
    return {t: [tuple(f) for f in await c.fetch(f"SELECT (to_jsonb(t) - 'built_at' - 'updated_at')::text FROM {t} t ORDER BY 1")]
            for t in (*TABLAS, "open_interest_daily", "daily_session_agg", "data_gap", "ohlcv", "funding_rate")}


async def _repone(c, barras, *, escribe=True) -> int:
    return await r.repone(c, barras, "b" * 64, escribe=escribe)


async def _dia(c, clave: str):
    return await c.fetchrow("SELECT * FROM open_interest_daily WHERE symbol || '/' || source || '/' || day = $1", clave)


async def _sesion(c, dia: date):
    return dict(await c.fetchrow("SELECT * FROM daily_session_agg WHERE symbol=$1 AND session_date=$2", BTC, dia))


# ----------------------------------------------------------------- reponer


async def test_llena_el_hueco_y_nada_mas(c, capsys) -> None:
    barras = await _planta(c)
    agotado, abierto = await _hueco(c, "binance", agotado=True), await _hueco(c, "bybit")
    ajeno = await _hueco(c, "binance", FIN, FIN + CINCO)
    antes, sesion = await _foto(c), await _sesion(c, date(2026, 11, 17))
    vecinas = [await _sesion(c, s) for s in (SESIONES[0], SESIONES[2])]
    assert sesion["oi_open"] is None and sesion["oi_5m_samples"] == 184
    bordes = "SELECT xmin::text, * FROM {} WHERE ts IN ($1, $2) ORDER BY ts"
    borde = [await c.fetch(bordes.format(t), DESDE - CINCO, HASTA) for t in TABLAS]
    assert all(len(b) == 2 for b in borde)

    assert await _repone(c, barras, escribe=False) == 0
    dicho = capsys.readouterr().out
    assert "repondria: 208 filas" in dicho and "se cerrarian: 2" in dicho and await _foto(c) == antes

    assert await _repone(c, barras) == 0
    dicho = capsys.readouterr().out
    assert "repuestas: 208 filas; lote=1" in dicho and "se cerraron: 2" in dicho
    assert [await c.fetch(bordes.format(t), DESDE - CINCO, HASTA) for t in TABLAS] == borde
    for t in TABLAS:
        filas = {f["ts"]: tuple(f[k] for k in r.CAMPOS) for f in await c.fetch(f"SELECT * FROM {t}")}
        assert len(filas) == 4 * 288 and all(filas[b.ts] == b.valores for b in barras if b.tabla == t)
    for clave in DIAS:
        assert (await _dia(c, clave))["samples"] == 288
    # lo que no es de esos dias ni es OI vale lo mismo
    ahora, despues = await _foto(c), await _sesion(c, date(2026, 11, 17))
    assert [x for x in ahora["open_interest_daily"] if "2026-11-16" not in x[0] and "2026-11-17" not in x[0]] == [
        x for x in antes["open_interest_daily"] if "2026-11-16" not in x[0] and "2026-11-17" not in x[0]]
    movidas = {k for k in despues if despues[k] != sesion[k]}
    assert movidas == {*r.RESUMEN_SESION, "oi_chg_usd"} and despues["oi_5m_samples"] == 288
    assert despues["oi_chg_usd"] == pytest.approx(despues["oi_close"] - despues["oi_open"])
    assert [await _sesion(c, s) for s in (SESIONES[0], SESIONES[2])] == vecinas
    assert ahora["ohlcv"] == antes["ohlcv"] and ahora["funding_rate"] == antes["funding_rate"]
    # los huecos, tambien el que ya se habia dado por agotado; el de al lado, no
    for n, bolsa in ((agotado, "binance"), (abierto, "bybit")):
        f = await c.fetchrow("SELECT * FROM data_gap WHERE id=$1", n)
        meta = json.loads(f["recovery_metadata"])
        assert (f["status"], f["recovered_by"], meta["lote"], meta["buckets"]) == ("recovered", f"historico.publico@{bolsa}", 1, 104)
        assert meta["approximate"] == ["oi_open", "oi_high", "oi_low"]
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", ajeno) == "unresolved"
    # la marca: cada cifra dice de donde salio, y las que no se conocen, que son aproximadas
    marca = {f["columna"]: f["fuente"] for f in await c.fetch(
        "SELECT * FROM reparacion_diaria WHERE tabla='open_interest' AND clave=$1", f"{BTC}/2026-11-16T15:30:00Z")}
    assert marca == {**dict.fromkeys(("oi_open", "oi_high", "oi_low"), "aproximado: publico"),
                     "oi_close": f"publico; origen sha256={'a' * 64}"}

    antes = await _foto(c)  # la segunda vez no hace nada
    assert await _repone(c, barras) == 0
    dicho = capsys.readouterr().out
    assert "repuestas: 0 filas" in dicho and dicho.count("ya_estaban=104") == 2 and await _foto(c) == antes
    assert await c.fetchval("SELECT max(lote) FROM reparacion_diaria") == 1


async def test_seis_barras_de_una_bolsa_y_nada_de_la_otra(c, capsys) -> None:
    """L77 · la forma del 2026-10-27: 282 de 288 en el dia y en la sesion, que ya tenia su OI; Bybit, entero."""
    media, fin = datetime(2026, 11, 17, 0, 5, tzinfo=UTC), datetime(2026, 11, 17, 0, 35, tzinfo=UTC)
    barras = [b for b in await _planta(c, desde=media, hasta=fin) if b.tabla == "open_interest"]
    antes, sesion = await _foto(c), await _sesion(c, date(2026, 11, 17))
    assert (await _dia(c, f"{BTC}/coinalyze/2026-11-17"))["samples"] == sesion["oi_5m_samples"] == 282 and sesion["oi_close"]
    assert await _repone(c, barras) == 0 and "repuestas: 6 filas" in capsys.readouterr().out
    ahora, despues = await _foto(c), await _sesion(c, date(2026, 11, 17))
    assert (await _dia(c, f"{BTC}/coinalyze/2026-11-17"))["samples"] == despues["oi_5m_samples"] == 288
    assert {k for k in despues if despues[k] != sesion[k]} <= {"oi_5m_samples", "oi_high", "oi_low"}  # abre y cierra donde abria
    assert ahora["oi_bybit"] == antes["oi_bybit"]
    assert await r.deshace(c, 1, escribe=True) == 0 and await _foto(c) == antes


async def test_la_pasada_horaria_siguiente_no_mueve_nada(c) -> None:
    barras = await _planta(c)
    await _repone(c, barras)
    antes = await _foto(c)
    await d.rollup_open_interest_daily(c)
    await d.compute_session(c, BTC, "BTC", date(2026, 11, 17))
    assert await _foto(c) == antes


async def test_la_que_ya_esta_ni_se_cambia_ni_es_un_error(c, capsys) -> None:
    barras = await _planta(c)
    suya = barras[30]
    await c.execute(f"INSERT INTO {suya.tabla} VALUES ($1,$2,'5min',5,6,4,5)", suya.ts, BTC)
    await _repone(c, barras)
    assert "ya_estaban=1" in capsys.readouterr().out
    assert await c.fetchval(f"SELECT oi_close FROM {suya.tabla} WHERE ts=$1", suya.ts) == 5
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria WHERE clave=$1 AND tabla=$2", suya.clave, suya.tabla) == 0


async def test_un_hueco_al_que_le_sigue_faltando_algo_no_se_cierra(c) -> None:
    barras = await _planta(c)
    n = await _hueco(c, "binance", agotado=True)
    fila = await c.fetchrow("SELECT * FROM data_gap WHERE id=$1", n)
    await _repone(c, [b for b in barras if b.ts != HASTA - CINCO])
    assert await c.fetchrow("SELECT * FROM data_gap WHERE id=$1", n) == fila
    await _repone(c, barras)
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", n) == "recovered"


async def test_un_resumen_medido_entero_no_se_cambia(c, capsys) -> None:
    barras = await _planta(c)
    await c.execute("UPDATE open_interest_daily SET samples=288 WHERE source='bybit' AND day='2026-11-16'")
    antes = await _foto(c)
    for escribe in (False, True):
        with pytest.raises(r.Para, match="1 resumenes se midieron enteros") as exc:
            await _repone(c, barras, escribe=escribe)
        assert exc.value.rc == 3 and f"{BTC}/bybit/2026-11-16: su resumen ya tiene" in capsys.readouterr().out
    assert await _foto(c) == antes
    await c.execute("UPDATE open_interest_daily SET samples=287 WHERE source='bybit' AND day='2026-11-16'")  # una menos, si
    assert await _repone(c, barras) == 0


async def test_un_dia_sin_cerrar_no_entra(c) -> None:
    hoy = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if hoy + timedelta(days=1) - datetime.now(UTC) < timedelta(minutes=2):
        pytest.skip("cambia el dia a mitad de la prueba")
    suya = r.Barra(2, "open_interest", BTC, hoy, (1.0, 1.0, 1.0, 1.0), "publico", "a" * 64)
    with pytest.raises(r.Para, match="dia UTC sin cerrar"):
        await _repone(c, [suya])
    ayer = r.Barra(2, "open_interest", BTC, hoy - CINCO, (1.0, 1.0, 1.0, 1.0), "publico", "a" * 64)
    assert await _repone(c, [ayer]) == 0 and await c.fetchval("SELECT count(*) FROM open_interest") == 1


async def test_dos_a_la_vez_escriben_una_vez(c, tmp_path, capsys) -> None:
    ruta, sha = _fichero(tmp_path / "filas.tsv", await _planta(c))
    orden = r.argumentos(["repone", ruta, "--sha256", sha, "--escribe", "--dsn", await dsn_de(c)])
    salidas = await asyncio.gather(r.corre(orden), r.corre(orden), return_exceptions=True)
    assert all(x == 0 or (isinstance(x, r.Para) and x.rc == 1 and "otra reparacion en marcha" in str(x)) for x in salidas), salidas
    assert 0 in salidas and capsys.readouterr().out.count("repuestas: 208 filas; lote=1") == 1
    assert await c.fetchval("SELECT count(*) FROM open_interest") == 4 * 288
    assert await c.fetchval("SELECT max(lote) FROM reparacion_diaria") == 1


async def test_si_la_ingesta_tiene_la_fila_a_medias_se_para(c, tmp_path) -> None:
    barras = await _planta(c)
    ruta, sha = _fichero(tmp_path / "filas.tsv", barras)
    otra = await asyncpg.connect(await dsn_de(c))
    try:
        async with otra.transaction():
            await otra.execute("INSERT INTO open_interest VALUES ($1,$2,'5min',5,6,4,5)", DESDE, BTC)
            args = ["repone", ruta, "--sha256", sha, "--escribe", "--dsn", await dsn_de(c)]
            assert await asyncio.to_thread(r.main, args) == 1
    finally:
        await otra.close()
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria") == 0


@pytest.mark.parametrize("tabla", TABLAS)
async def test_la_que_entra_entre_mirar_e_insertar_se_queda_como_entro(c, monkeypatch, capsys, tabla) -> None:
    barras = await _planta(c)
    suya, mira = [b for b in barras if b.tabla == tabla][30], r._tiene

    async def mira_y_entra(conn, buckets):
        hay = await mira(conn, buckets)
        await conn.execute(f"INSERT INTO {suya.tabla} VALUES ($1,$2,'5min',5,6,4,5)", suya.ts, BTC)
        return hay
    monkeypatch.setattr(r, "_tiene", mira_y_entra)
    assert await _repone(c, barras) == 0
    dicho = capsys.readouterr().out
    assert "repuestas: 207 filas" in dicho and "ya_estaban=1" in dicho
    assert await c.fetchval(f"SELECT oi_close FROM {suya.tabla} WHERE ts=$1", suya.ts) == 5
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria WHERE clave=$1 AND tabla=$2", suya.clave, suya.tabla) == 0


async def test_no_corre_a_la_vez_que_repara_diario(c) -> None:
    barras = await _planta(c)
    otra = await asyncpg.connect(await dsn_de(c))
    try:
        async with otra.transaction():
            await r.rd._cerrojo(otra)
            with pytest.raises(r.Para, match="otra reparacion en marcha") as exc:
                await _repone(c, barras)
            assert exc.value.rc == 1
    finally:
        await otra.close()


async def _quieta(c) -> None:
    for _ in range(100):
        if not await c.fetchval("SELECT count(*) FROM pg_stat_activity WHERE application_name='repone_oi'"):
            return
        await asyncio.sleep(0.1)
    raise AssertionError("la conexion cortada sigue viva")


@pytest.mark.parametrize("llega", [True, False])
async def test_conexion_perdida_al_confirmar(c, tmp_path, capsys, llega) -> None:
    ruta, sha = _fichero(tmp_path / "filas.tsv", await _planta(c))
    antes = await _foto(c)
    async with corta_en(c, b"COMMIT", llega=llega) as malo:
        with pytest.raises(r.Para, match="NO SE SABE si se escribio") as exc:
            await r.corre(r.argumentos(["repone", ruta, "--sha256", sha, "--escribe", "--dsn", malo]))
    assert exc.value.rc == 4 and "repuestas" not in capsys.readouterr().out
    await _quieta(c)
    assert (await _foto(c) == antes) is not llega
    assert await r.corre(r.argumentos(["repone", ruta, "--sha256", sha, "--dsn", await dsn_de(c)])) == 0  # la que lo contesta
    assert f"repondria: {0 if llega else 208} filas" in capsys.readouterr().out


async def test_una_base_que_ya_tenia_la_tabla_admite_las_dos_nuevas(c) -> None:
    """140 tiene reparacion_diaria con el CHECK de dos nombres. El segundo pase del esquema no toca nada."""
    bloque = (r.AQUI.parents[2] / "sql/schema.sql").read_text().split("-- LREP >>>")[1].split("-- <<< LREP")[0]
    regla = ("SELECT oid, pg_get_constraintdef(oid) AS texto FROM pg_constraint WHERE conname='reparacion_diaria_tabla_check' "
             "AND conrelid = 'reparacion_diaria'::regclass")
    nueva = await c.fetchrow(regla)
    await r.rd._apunta_lote(c, "c" * 64, [r.Cambio(0, "open_interest_daily", DIAS[0], "oi_open", 1.0, 2.0, "x")])
    await c.execute("ALTER TABLE reparacion_diaria DROP CONSTRAINT reparacion_diaria_tabla_check, ADD CONSTRAINT "
                    "reparacion_diaria_tabla_check CHECK (tabla IN ('daily_session_agg','open_interest_daily'))")
    barras = await _planta(c)
    with pytest.raises(asyncpg.CheckViolationError):
        await _repone(c, barras)
    assert await c.fetchval("SELECT count(*) FROM open_interest") == 4 * 288 - 104  # ni una a medias
    await c.execute(bloque)
    puesta = await c.fetchrow(regla)
    assert puesta["texto"] == nueva["texto"]
    await c.execute(bloque)
    assert await c.fetchrow(regla) == puesta and await _repone(c, barras) == 0


# ----------------------------------------------------------------- deshacer


async def test_deshacer_lo_deja_como_estaba(c, capsys) -> None:
    barras = await _planta(c)
    await _hueco(c, "binance", agotado=True)
    await _hueco(c, "bybit")
    antes = await _foto(c)
    await _repone(c, barras)
    hecho = await _foto(c)
    capsys.readouterr()
    assert await r.deshace(c, 1, escribe=False) == 0
    assert "quitaria: 208 filas" in capsys.readouterr().out and await _foto(c) == hecho
    assert await r.deshace(c, 1, escribe=True) == 0
    dicho = capsys.readouterr().out
    assert "quitadas: 208 filas" in dicho and "reabiertos: 2" in dicho
    assert await _foto(c) == antes  # tambien los dos huecos, cada uno con su estado y su prueba de antes
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria WHERE deshecha_en IS NULL") == 0
    assert await r.deshace(c, 1, escribe=True) == 0
    assert "quitadas: 0 filas" in capsys.readouterr().out and await _foto(c) == antes
    await _repone(c, barras)  # y se puede volver a poner
    assert (await _foto(c))["open_interest"] == hecho["open_interest"]
    assert await c.fetchval("SELECT max(lote) FROM reparacion_diaria") == 2


async def test_deshacer_cuando_cambio_una_vecina(c) -> None:
    """La vecina es de la ingesta: se queda como esta, y el resumen sale de lo que hay."""
    barras = await _planta(c)
    await _repone(c, barras)
    await c.execute("UPDATE open_interest SET oi_high=9e9 WHERE ts=$1", DESDE - CINCO)
    await d.rollup_open_interest_daily(c)  # la pasada horaria ya la vio, con las 288
    assert await r.deshace(c, 1, escribe=True) == 0
    dia = await _dia(c, f"{BTC}/coinalyze/2026-11-16")
    assert (dia["samples"], dia["oi_high"]) == (288 - 102, 9e9)
    assert await c.fetchval("SELECT oi_high FROM open_interest WHERE ts=$1", DESDE - CINCO) == 9e9


async def test_deshacer_no_borra_la_que_cambio_despues(c, capsys) -> None:
    barras = await _planta(c)
    n = await _hueco(c, "binance", agotado=True)
    await _repone(c, barras)
    await c.execute("UPDATE open_interest SET oi_close=oi_open WHERE ts=$1", DESDE)
    capsys.readouterr()
    assert await r.deshace(c, 1, escribe=True) == 3
    dicho = capsys.readouterr().out
    assert f"no se quita open_interest {BTC}/2026-11-16T15:30:00Z" in dicho and "quitadas: 207 filas" in dicho
    assert await c.fetchval("SELECT count(*) FROM open_interest WHERE ts >= $1 AND ts < $2", DESDE, HASTA) == 1
    assert (await _dia(c, f"{BTC}/coinalyze/2026-11-16"))["samples"] == 288 - 102 + 1
    assert (await _dia(c, f"{BTC}/bybit/2026-11-16"))["samples"] == 288 - 102
    sesion = await _sesion(c, date(2026, 11, 17))
    assert (sesion["oi_5m_samples"], sesion["oi_open"]) == (185, None)
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", n) == "unrecoverable"
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria WHERE deshecha_en IS NULL AND tabla='open_interest'") == 4


@pytest.mark.parametrize("tabla", TABLAS)
async def test_si_una_cambia_mientras_se_deshace_no_se_quita_ninguna(c, tmp_path, monkeypatch, tabla) -> None:
    ruta, sha = _fichero(tmp_path / "filas.tsv", await _planta(c))
    base = ["--escribe", "--dsn", await dsn_de(c)]
    assert await r.corre(r.argumentos(["repone", ruta, "--sha256", sha, *base])) == 0
    antes, mira = await _foto(c), r._tiene

    async def mira_y_cambia(conn, buckets):
        hay = await mira(conn, buckets)
        await conn.execute(f"UPDATE {tabla} SET oi_close=oi_open WHERE ts=$1", DESDE)
        return hay
    monkeypatch.setattr(r, "_tiene", mira_y_cambia)
    with pytest.raises(r.Para, match=f"{tabla}: alguna fila cambio mientras se deshacia") as exc:
        await r.corre(r.argumentos(["repone", "--deshace", "1", *base]))
    assert exc.value.rc == 1 and await _foto(c) == antes


async def test_deshacer_un_hueco_que_cerro_otro_contando_con_estas_filas(c) -> None:
    barras = await _planta(c)
    await _repone(c, barras)
    n = await _hueco(c, "binance")
    await DG.recupera_en_tabla(c, [(n, "unresolved", None)], "prueba", "open_interest")
    await r.deshace(c, 1, escribe=True)
    assert await c.fetchval("SELECT status FROM data_gap WHERE id=$1", n) == "unresolved"


async def test_un_dia_que_no_tenia_resumen_se_queda_sin_el(c) -> None:
    dia = datetime(2026, 11, 16, tzinfo=UTC)
    barras = await _planta(c, desde=dia, hasta=dia + timedelta(days=1))
    antes = await _foto(c)
    assert await _dia(c, DIAS[0]) is None
    await _repone(c, barras)
    assert (await _dia(c, DIAS[0]))["samples"] == 288
    await r.deshace(c, 1, escribe=True)
    assert await _foto(c) == antes


async def test_si_la_purga_se_llevo_parte_vuelve_el_resumen_guardado(c) -> None:
    barras = await _planta(c)
    antes = await _dia(c, DIAS[0])
    await _repone(c, barras)
    await c.execute("DELETE FROM open_interest WHERE ts < '2026-11-16 03:00Z'")
    await r.deshace(c, 1, escribe=True)
    ahora = await _dia(c, DIAS[0])
    assert {k: v for k, v in ahora.items() if k != "built_at"} == {k: v for k, v in antes.items() if k != "built_at"}


async def test_del_ultimo_al_primero(c) -> None:
    barras = await _planta(c)
    antes = await _foto(c)
    mitad = DESDE + 40 * CINCO
    await _repone(c, [b for b in barras if b.ts < mitad])
    await _repone(c, [b for b in barras if b.ts >= mitad])
    with pytest.raises(r.Para, match="antes hay que deshacer, en este orden: lote 2 ") as exc:
        await r.deshace(c, 1, escribe=True)
    assert exc.value.rc == 3
    assert [await r.deshace(c, n, escribe=True) for n in (2, 1)] == [0, 0] and await _foto(c) == antes


async def test_cada_herramienta_deshace_lo_suyo(c) -> None:
    barras = await _planta(c)
    await _repone(c, barras)
    with pytest.raises(r.Para, match="es de repone_oi.py"):
        await r.rd.deshace(c, 1, escribe=True)
    await r.rd._apunta_lote(c, "c" * 64, [r.Cambio(0, "daily_session_agg", f"{BTC}/2026-11-15", "cvd_spot_usd", None, 1.0, "x")])
    with pytest.raises(r.Para, match="es de repara_diario.py"):
        await r.deshace(c, 2, escribe=True)
    with pytest.raises(r.Para, match="no hay ningun lote 9"):
        await r.deshace(c, 9, escribe=False)


# ----------------------------------------------------------------- lo que ve el que lee


class _Pool:
    def __init__(self, conn) -> None:
        self.conn = conn

    @contextlib.asynccontextmanager
    async def acquire(self):
        yield self.conn


async def _ruta(c, interval: str) -> dict[str, dict]:
    peticion = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pool=_Pool(c))))
    quien = next(x.endpoint for x in rutas_series.router.routes if x.path == "/api/" + "oi")
    dicho = await quien(peticion, BTC, interval, 100)
    return {str(f["bucket"]): f for f in dicho["rows"]}


async def test_el_cambio_de_cuatro_horas_y_el_del_dia_antes_y_despues(c) -> None:
    barras = await _planta(c)
    await _hueco(c, "binance", agotado=True)
    otras = [(INICIO + timedelta(hours=4 * i), INICIO + timedelta(hours=4 * i + 4)) for i in range(24)]
    otras += [(INICIO + timedelta(days=i), INICIO + timedelta(days=i + 1)) for i in range(4)]

    async def lee():
        return ([await rango._ventana(c, BTC, "BTC", a, b) for a, b in otras], await _ruta(c, "4hour"), await _ruta(c, "1hour"),
                [f["oi_close"] for f in await c.fetch("SELECT oi_close FROM open_interest ORDER BY ts")])
    ventanas, cuatro, diario, cierres = await lee()
    await _repone(c, barras)
    ventanas2, cuatro2, diario2, cierres2 = await lee()

    dentro = [i for i, (a, b) in enumerate(otras) if a < HASTA and b > DESDE]
    for i, (a, b) in enumerate(zip(ventanas, ventanas2, strict=True)):
        movidas = {k for k in b if a.get(k) != b[k]}
        assert (i in dentro) == any("oi" in k for k in movidas) and all("oi" in k for k in movidas), (i, movidas)
    for antes, despues, n in ((cuatro, cuatro2, 4), (diario, diario2, 10)):
        tocadas = {k for k in despues if antes.get(k) != despues[k]}
        assert len(tocadas) == n, tocadas
        assert all(despues[k]["oi"] is not None for k in despues) and not any((antes.get(k) or {}).get("oi") for k in tocadas)
    # el salto del borde: la fila de 15:25 ya no va seguida de la de 00:10
    assert len(cierres) == 4 * 288 - 104 and len(cierres2) == 4 * 288
    salto = abs(cierres[288 + 186] / cierres[288 + 185] - 1)
    pasos = [abs(b / a - 1) for a, b in zip(cierres2, cierres2[1:], strict=False)]
    assert max(pasos) < 0.004 and salto != pasos[288 + 185]

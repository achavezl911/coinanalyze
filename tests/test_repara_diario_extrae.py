"""LREP · el extractor de tools/archivo/repara_diario.py: con las series de 5 min y de 1 min rehace la fila con las MISMAS
funciones que la escriben cada dia. Un dia bueno plantado y rehecho sale igual que el guardado, bit a bit.
"""
from __future__ import annotations

import csv
import gzip
import random
import re
from datetime import UTC, date, datetime, timedelta

import pytest
from repara_diario_siembra import (
    BTC,
    MIN,
    SOL,
    a_csv,
    certifica,
    dsn_de,
    esquema,
    fila_oi,
    foto,
    rd,
    series,
)

from app import daily_agg as d

DIA, SESION = date(2026, 8, 12), date(2026, 8, 13)
HORA = date(2026, 11, 1)  # cambio de hora: la sesion que acaba ese dia dura 25 h


@pytest.fixture
async def c():
    async with esquema() as conexion:
        yield conexion


async def _buenos(c, sesion: date, symbol: str = BTC) -> tuple[str, str]:
    """Las seis fuentes, y encima el job de verdad: la fila de OI del dia UTC anterior y la de la sesion, certificada."""
    inicio, fin = d.session_bounds(sesion)
    medianoche = datetime(sesion.year, sesion.month, sesion.day, tzinfo=UTC)
    await series(c, medianoche - timedelta(days=1), medianoche + timedelta(days=1), symbol)
    await certifica(c, inicio, fin, symbol)
    assert await d.compute_session(c, symbol, d.WS_SYMBOL_MAP[symbol], sesion)
    assert await d.rollup_open_interest_daily(c) == 4
    return f"{symbol}/{sesion}", f"{symbol}/coinalyze/{sesion - timedelta(days=1)}"


async def _csv(c, tmp_path, tablas=rd.SERIES) -> dict:
    return {t: rd.lee_csv(await a_csv(c, t, tmp_path / f"{t}.csv")) for t in tablas}


async def _rehace(c, tablas, claves) -> dict:
    """Y dentro de la transaccion, antes de deshacerla, las dos tablas de verdad siguen con las mismas filas."""
    de_verdad = [f"{await c.fetchval('SELECT current_schema()')}.{t}" for t in rd.COLUMNAS]
    antes = await foto(c, *de_verdad)
    tr = c.transaction()
    await tr.start()
    try:
        hechas = (await rd.reconstruye(c, tablas, claves))[0]
        assert await foto(c, *de_verdad) == antes
        return hechas
    finally:
        await tr.rollback()


@pytest.mark.parametrize(("sesion", "symbol", "minutos"), [(SESION, BTC, 1440), (SESION, SOL, 1440), (HORA, BTC, 1500)])
async def test_un_dia_bueno_rehecho_es_igual_en_todas_las_columnas(c, tmp_path, sesion, symbol, minutos) -> None:
    clave, oi = await _buenos(c, sesion, symbol)
    bybit = oi.replace("coinalyze", "bybit")
    tablas = await _csv(c, tmp_path)
    antes = await foto(c, *rd.SERIES, *rd.VACIAS)
    # las tablas de verdad no se leen: con ellas vacias sale lo mismo
    guardada = (await rd._filas(c, "daily_session_agg", {clave}, bloquea=False))[clave]
    guardado = await rd._filas(c, "open_interest_daily", {oi, bybit}, bloquea=False)
    hechas = await _rehace(c, tablas, {"daily_session_agg": {clave}, "open_interest_daily": {oi, bybit}})
    assert await foto(c, *rd.SERIES, *rd.VACIAS) == antes

    rehecha = hechas["daily_session_agg"][clave]
    assert (guardada["futures_ohlcv_minutes"], guardada["spot_2v_minutes"]) == (minutos, minutos)
    sello = "liquidation_observed_at"  # cuando se leyo la serie: la unica que no puede ser la misma
    assert {k: v for k, v in rehecha.items() if k != sello} == {k: v for k, v in guardada.items() if k != sello}
    assert all(v is not None for v in rehecha.values())
    inicio, fin = d.session_bounds(sesion)
    assert (rehecha["liquidation_source_start_at"], rehecha["liquidation_source_cutoff_at"]) == (inicio, fin)
    assert set(guardado) == {oi, bybit}
    for k, fila in guardado.items():
        assert {x: v for x, v in hechas["open_interest_daily"][k].items() if x != "built_at"} == {
            x: v for x, v in fila.items() if x != "built_at"} and fila["samples"] == 288


async def test_no_lee_las_tablas_de_verdad(c, tmp_path) -> None:
    clave, oi = await _buenos(c, SESION)
    claves = {"daily_session_agg": {clave}, "open_interest_daily": {oi}}
    tablas = await _csv(c, tmp_path)
    lleno = await _rehace(c, tablas, claves)
    await c.execute(f"TRUNCATE {', '.join([*rd.SERIES, *rd.VACIAS])}")
    vacio = await _rehace(c, tablas, claves)
    for t, k in (("daily_session_agg", clave), ("open_interest_daily", oi)):
        assert [v for x, v in vacio[t][k].items() if x not in rd.INSTANTES] == [
            v for x, v in lleno[t][k].items() if x not in rd.INSTANTES]
    # y al reves: sin series, las de verdad (llenas) no rellenan nada
    nada = await _rehace(c, {}, claves)
    assert nada["open_interest_daily"] == {} and nada["daily_session_agg"] == {}


async def test_del_dano_a_la_reparacion_la_fila_vuelve_igual(c, tmp_path, capsys) -> None:
    """El recorrido entero, por la linea de ordenes: series y filas danadas a CSV, extrae, repara, y lo guardado vuelve."""
    clave, oi = await _buenos(c, SESION)
    buena = dict(await c.fetchrow("SELECT * FROM daily_session_agg"))
    bueno = dict(await c.fetchrow("SELECT * FROM open_interest_daily WHERE source='coinalyze' AND day=$1", DIA))
    await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=NULL, inst_delta_usd=NULL, spot_2v_minutes=900, cvd_fut_usd=NULL, "
                    "price_open=NULL, price_high=NULL, price_low=NULL, price_close=NULL, volume_usd=NULL, futures_ohlcv_minutes=700, "
                    "long_liq_usd=NULL, short_liq_usd=NULL, liquidation_coverage_version=NULL, liquidation_observed_at=NULL, "
                    "liquidation_source_start_at=NULL, liquidation_source_cutoff_at=NULL")
    await c.execute("UPDATE open_interest_daily SET oi_open=oi_close, oi_high=oi_close, oi_low=oi_close, samples=18, "
                    "built_at='2026-10-21T02:07Z' WHERE source='coinalyze' AND day=$1", DIA)
    args = ["extrae", "--dsn", await dsn_de(c), "--fuente", "espejo 08-13", "--salida", str(tmp_path / "filas.tsv")]
    for t in rd.SERIES:
        ruta = await a_csv(c, t, tmp_path / f"{t}.csv")
        comprimido = tmp_path / f"{t}.csv.gz"
        comprimido.write_bytes(gzip.compress(ruta.read_bytes()))
        args += ["--serie", f"{t}={comprimido}"]
    for t, filtro in (("daily_session_agg", "true"), ("open_interest_daily", "samples < expected_samples")):
        args += ["--actual", f"{t}={await a_csv(c, t, tmp_path / f'actual-{t}.csv', filtro)}"]
    antes = await foto(c, *rd.SERIES, *rd.VACIAS)
    assert await rd.corre(rd.argumentos(args)) == 0
    dicho = capsys.readouterr().out
    assert await foto(c, *rd.SERIES, *rd.VACIAS) == antes
    assert f"{clave}: liquidaciones: 247 cubos de 5 min, hueco mayor 0:10:00" in dicho
    cambios = rd.cambios_de((tmp_path / "filas.tsv").read_text(), "filas.tsv")
    cuentas = {"spot_2v_minutes", "futures_ohlcv_minutes"}  # hoy traen un numero medido
    assert {x.columna for x in cambios} == {*rd.COLUMNAS["daily_session_agg"], *rd.OI} - {"oi_close"} - cuentas
    assert rd.hashlib.sha256((tmp_path / "filas.tsv").read_bytes()).hexdigest() in dicho

    assert await rd.repara(c, cambios, "b" * 64, escribe=True) == 0
    # todo lo de la lista vuelve igual salvo la version (2: reconstruida) y las dos horas en que se rehizo
    despues, dia = await c.fetchrow("SELECT * FROM daily_session_agg"), await c.fetchrow(
        "SELECT * FROM open_interest_daily WHERE source='coinalyze' AND day=$1", DIA)
    distintas = {k for k in buena if despues[k] != buena[k]}
    assert distintas == {"liquidation_coverage_version", "liquidation_observed_at"} | cuentas
    assert (despues["spot_2v_minutes"], despues["futures_ohlcv_minutes"]) == (900, 700)
    assert (buena["liquidation_coverage_version"], despues["liquidation_coverage_version"]) == (1, 2)
    assert {k for k in bueno if dia[k] != bueno[k]} == {"built_at"}
    # y volver a extraer sobre lo reparado no pide nada
    args = [x if x != str(tmp_path / "filas.tsv") else str(tmp_path / "otra.tsv") for x in args]
    for t in rd.COLUMNAS:
        await a_csv(c, t, tmp_path / f"actual-{t}.csv")
    assert await rd.corre(rd.argumentos(args)) == 0
    assert "ninguna fila que reparar" in capsys.readouterr().out and not (tmp_path / "otra.tsv").exists()


async def test_el_orden_de_las_filas_no_cuenta_y_una_repetida_se_rechaza(c, tmp_path) -> None:
    clave, oi = await _buenos(c, SESION)
    claves = {"daily_session_agg": {clave}, "open_interest_daily": {oi}}
    tablas = await _csv(c, tmp_path)
    recto = await _rehace(c, tablas, claves)
    barajadas = {t: (cols, random.Random(7).sample(filas, len(filas))) for t, (cols, filas) in tablas.items()}
    revuelto = await _rehace(c, barajadas, claves)
    a, b = recto["open_interest_daily"][oi], revuelto["open_interest_daily"][oi]
    assert [a[x] for x in rd.OI[:5]] == [b[x] for x in rd.OI[:5]]
    # las sumas en coma flotante dependen del orden en el ultimo digito, tambien en el job
    a, b = recto["daily_session_agg"][clave], revuelto["daily_session_agg"][clave]
    assert [b[x] for x in rd.PRECIO + rd.SPOT + rd.LIQUIDACIONES[:2]] == pytest.approx(
        [a[x] for x in rd.PRECIO + rd.SPOT + rd.LIQUIDACIONES[:2]], rel=1e-12)
    for t in rd.SERIES:
        cols, filas = tablas[t]
        with pytest.raises(rd.Para, match=f"^{t}: duplicate key"):
            await _rehace(c, tablas | {t: (cols, [*filas, filas[0]])}, claves)


@pytest.mark.parametrize(("quita", "sale"), [(0, True), (72, True), (73, False)])
async def test_la_cobertura_del_95_por_ciento_es_la_del_job(c, tmp_path, quita, sale) -> None:
    """1440 minutos: con 1368 (72 menos) la sesion sale; con 1367, no, y se queda sin dato."""
    clave, _ = await _buenos(c, SESION)
    await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=NULL, inst_delta_usd=NULL, spot_2v_minutes=10")
    inicio = d.session_bounds(SESION)[0]
    await c.execute("DELETE FROM spot_trades_agg WHERE ts >= $1 AND ts < $2", inicio + 60 * MIN, inicio + (60 + quita) * MIN)
    hoy = {"daily_session_agg": rd.lee_actuales("daily_session_agg", await a_csv(c, "daily_session_agg", tmp_path / "a.csv"))}
    hechas = await _rehace(c, await _csv(c, tmp_path), {"daily_session_agg": {clave}})
    lineas, sin = rd.diferencias(hoy, hechas, "x")
    assert [x.split("\t")[2] for x in lineas] == (["cvd_spot_usd", "inst_delta_usd"] if sale else [])
    assert sin == ({} if sale else {f"daily_session_agg {clave}": "spot: la serie no llega a la cobertura de la sesion"})


async def test_sin_liquidaciones_en_la_serie_no_sale_un_cero(c, tmp_path) -> None:
    clave, _ = await _buenos(c, SESION)
    tablas = await _csv(c, tmp_path)
    cols, filas = tablas["liquidations"]
    fuera = [f for f in filas if not f["ts"].startswith(("2026-08-12", "2026-08-13"))]
    for liq in ({}, {"liquidations": (cols, fuera)}):
        hecha = (await _rehace(c, {t: x for t, x in tablas.items() if t != "liquidations"} | liq,
                               {"daily_session_agg": {clave}}))["daily_session_agg"][clave]
        assert [hecha[x] for x in rd.LIQUIDACIONES] == [None] * 6 and hecha["cvd_spot_usd"] is not None


async def test_las_dos_sesiones_sin_fuente_se_quedan_sin_dato(c, tmp_path) -> None:
    clave, _ = await _buenos(c, date(2026, 8, 28))
    hecha = (await _rehace(c, await _csv(c, tmp_path), {"daily_session_agg": {clave}}))["daily_session_agg"][clave]
    assert [hecha[x] for x in rd.LIQUIDACIONES] == [None] * 6 and hecha["price_close"] is not None


async def test_una_sentencia_ya_preparada_no_escribe_en_la_tabla_de_verdad(c, tmp_path) -> None:
    """La conexion ya corrio el job y ya tenia temporales: sin renovar los planes, el INSERT iba a la fila guardada."""
    clave, oi = await _buenos(c, SESION)
    tablas = await _csv(c, tmp_path)
    assert await c.fetchval("SELECT pg_my_temp_schema()") != 0
    for _ in range(4):
        assert await d.compute_session(c, BTC, d.WS_SYMBOL_MAP[BTC], SESION)
        await d.rollup_open_interest_daily(c)
        hechas = await _rehace(c, tablas, {"daily_session_agg": {clave}, "open_interest_daily": {oi}})
        assert set(hechas["daily_session_agg"]) == {clave} and set(hechas["open_interest_daily"]) == {oi}


def _oi(samples: int, apertura: float, sello: datetime) -> dict:
    return dict(zip(rd.OI, (apertura, 9.0, 1.0, 5.0, samples, sello), strict=True))


def test_solo_sale_el_oi_con_mas_muestras_y_el_sello_que_no_se_mueve() -> None:
    clave = f"{BTC}/coinalyze/2026-08-18"
    viejo, hoy = datetime(2026, 10, 21, tzinfo=UTC), datetime.now(UTC)
    rehecho = hoy + timedelta(seconds=1)

    def sale(antes: dict, hecha: dict | None) -> tuple[list[str], dict]:
        lineas, sin = rd.diferencias({"open_interest_daily": {clave: antes}},
                                     {"open_interest_daily": {clave: hecha} if hecha else {}}, "x")
        return [x.split("\t")[2] for x in lineas], sin

    assert sale(_oi(18, 2.0, viejo), _oi(288, 3.0, hoy)) == (["oi_open", "samples", "built_at"], {})
    assert sale(_oi(18, 2.0, viejo), _oi(19, 2.0, hoy)) == (["samples", "built_at"], {})
    # el job aun renueva built_at cada hora: pedir ese valor tumbaria el fichero entero
    assert sale(_oi(18, 2.0, hoy), _oi(288, 3.0, rehecho)) == (["oi_open", "samples"], {})
    assert sale(_oi(18, 2.0, hoy - timedelta(hours=47, minutes=59)), _oi(288, 3.0, rehecho))[0][-1] == "samples"
    assert sale(_oi(18, 2.0, hoy - timedelta(hours=48, minutes=1)), _oi(288, 3.0, rehecho))[0][-1] == "built_at"
    for hecha, n in ((_oi(18, 3.0, hoy), 18), (_oi(17, 3.0, hoy), 17), (None, 0)):
        lineas, sin = sale(_oi(18, 2.0, viejo), hecha)
        assert lineas == [] and list(sin.values()) == [f"{n} muestras de 5 min y la guardada tiene 18"]


async def test_anade_suma_otra_fuente_y_no_repite(c, tmp_path, capsys) -> None:
    _, oi = await _buenos(c, SESION)
    await c.execute("UPDATE open_interest_daily SET samples=18, built_at='2026-10-21T02:07Z' WHERE day=$1", DIA)
    salida, hoy = tmp_path / "filas.tsv", await a_csv(c, "open_interest_daily", tmp_path / "hoy.csv", "samples < expected_samples")
    base = ["extrae", "--dsn", await dsn_de(c), "--actual", f"open_interest_daily={hoy}", "--salida", str(salida)]

    async def corre(tabla: str, *mas: str) -> int:
        ruta = await a_csv(c, tabla, tmp_path / f"{tabla}.csv")
        return await rd.corre(rd.argumentos([*base, "--serie", f"{tabla}={ruta}", "--fuente", f"de {tabla}", *mas]))

    assert await corre("open_interest") == 0
    primero = salida.read_text()
    assert await corre("oi_bybit", "--anade") == 0
    cambios = rd.cambios_de(salida.read_text(), "filas.tsv")
    assert salida.read_text().startswith(primero)
    assert {(x.clave.split("/")[1], x.fuente) for x in cambios} == {("coinalyze", "de open_interest"), ("bybit", "de oi_bybit")}
    capsys.readouterr()
    assert await corre("oi_bybit", "--anade") == 2 and "ya esta en la linea" in capsys.readouterr().out
    assert rd.cambios_de(salida.read_text(), "filas.tsv") == cambios
    with pytest.raises(FileExistsError):
        await corre("open_interest")


async def test_un_csv_malo_se_dice_y_no_sale_nada(c, tmp_path) -> None:
    await fila_oi(c, f"{BTC}/coinalyze/{DIA}")
    ruta = tmp_path / "x.csv"
    for crudo in (b"", b"a,b\n1\n", b"a,b\n1,2,3\n", b"\xff\xfe\n"):
        ruta.write_bytes(crudo)
        with pytest.raises(rd.Para, match="no es un CSV con cabecera"):
            rd.lee_csv(ruta)
    (tmp_path / "x.csv.gz").write_bytes(gzip.compress(b"a,b\n1,2\n")[:-4])
    with pytest.raises(rd.Para, match="no es un CSV con cabecera"):
        rd.lee_csv(tmp_path / "x.csv.gz")
    buena = {"ts": "2026-08-12 00:00:00+00", "symbol": BTC, "interval": "5min", "oi_open": "1", "oi_high": "1", "oi_low": "1", "oi_close": "1"}
    for cambio, motivo in (({"oi_high": "0.5"}, "violates check"), ({"oi_open": ""}, "null value"), ({"oi_open": "x"}, "invalid input"),
                           ({"otra": "1"}, "columnas que no son suyas: otra"), ({"oi_low": "NaN"}, "violates check")):
        with ruta.open("w", newline="") as f:
            w = csv.DictWriter(f, list(buena | cambio))
            w.writeheader()
            w.writerow(buena | cambio)
        with pytest.raises(rd.Para, match=motivo):
            await _rehace(c, {"open_interest": rd.lee_csv(ruta)}, {"open_interest_daily": {f"{BTC}/coinalyze/{DIA}"}})
    with pytest.raises(rd.Para, match="faltan columnas: built_at"):
        ruta.write_text("day,symbol,source,oi_open,oi_high,oi_low,oi_close,samples\n")
        rd.lee_actuales("open_interest_daily", ruta)


def test_un_importe_medido_sin_certificado_no_se_propone() -> None:
    """Las tres filas del 08-10: importes medidos y version NULL (session_coverage_version 1). Lo que falta es el importe, no
    el certificado: con la version como marca salian 15 cifras, tres de ellas la misma suma con otro ultimo bit."""
    clave = f"{BTC}/2026-08-10"
    vacia = dict.fromkeys(rd.COLUMNAS["daily_session_agg"])
    medida = vacia | {"long_liq_usd": 2358126.1543999994, "short_liq_usd": 4383734.649499999, "cvd_fut_usd": 1.0}
    rehecha = {c: 7 if c in rd.ENTERAS else 7.5 for c in vacia} | {"long_liq_usd": 2358126.154399999}

    def columnas(hoy: dict) -> list[str]:
        lineas, _ = rd.diferencias({"daily_session_agg": {clave: hoy}}, {"daily_session_agg": {clave: rehecha}}, "x")
        return [x.split("\t")[2] for x in lineas]

    assert columnas(medida) == list(rd.SPOT)
    assert columnas(vacia | {"cvd_fut_usd": 1.0}) == [*rd.LIQUIDACIONES, *rd.SPOT]


async def test_los_planes_viejos_se_tiran_despues_de_la_ultima_temporal_y_antes_de_leer(c, tmp_path) -> None:
    """Lo mismo que la prueba de arriba sin depender de la suerte (otra sesion con DDL puede renovar el plan por su cuenta):
    el orden de las sentencias que de verdad salen por la conexion."""
    clave, oi = await _buenos(c, SESION)
    tablas = await _csv(c, tmp_path)
    dichas: list[str] = []

    def apunta(r) -> None:
        dichas.append(" ".join(r.query.split()))

    c.add_query_logger(apunta)
    try:
        await _rehace(c, tablas, {"daily_session_agg": {clave}, "open_interest_daily": {oi}})
    finally:
        c.remove_query_logger(apunta)
    nombres = "|".join((*rd.VACIAS, *rd.SERIES))
    tira = [i for i, x in enumerate(dichas) if x == "DISCARD PLANS"]
    crea = [i for i, x in enumerate(dichas) if x.startswith("CREATE TEMP TABLE")]
    usa = [i for i, x in enumerate(dichas) if i > crea[0] and re.search(rf"\b(FROM|INTO|UPDATE) ({nombres})\b", x)]
    assert len(tira) == 1 and len(crea) == len(rd.SERIES) + len(rd.VACIAS) and len(usa) > 4
    assert max(crea) < tira[0] < min(usa)

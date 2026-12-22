"""LREP (L1-M1, L1-M2, L74) · tools/archivo/repara_diario.py cambia filas viejas de los dos resumenes diarios, guarda antes lo
que habia y lo deshace. Filas plantadas (nunca las de produccion), cada prueba en su esquema.
"""
from __future__ import annotations

import asyncio
import math
import os
import re
import signal
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta

import asyncpg
import pytest
from repara_diario_siembra import (
    BTC,
    ETH,
    GUION,
    RAIZ,
    SCHEMA_SQL,
    SIN_PRECIO,
    SIN_SPOT,
    SOL,
    certifica,
    contenido,
    corta_en,
    dsn_de,
    esquema,
    fichero,
    fila_oi,
    fila_sesion,
    foto,
    lineas_liq,
    lineas_oi,
    lineas_precio,
    lineas_spot,
    otra,
    rd,
    series,
)

from app import daily_agg as d
from app.interpretation import CVD_LOOKBACK_SESSIONS, cvd_swing_read

OI_1, OI_2 = f"{BTC}/coinalyze/2026-07-24", f"{SOL}/bybit/2026-08-18"
LIQ_1, SPOT_1 = f"{ETH}/2026-08-11", f"{BTC}/2026-11-16"
SHA = "a" * 64
MARCA = "SELECT columna, valor_viejo, valor_nuevo, deshecha_en IS NULL AS viva FROM reparacion_diaria WHERE clave=$1 ORDER BY 1"


@pytest.fixture
async def c():
    async with esquema() as conexion:
        yield conexion


async def _planta(c) -> list[tuple]:
    """Dos dias de OI, una sesion sin liquidaciones y otra sin spot, con el fichero que las repara."""
    await fila_oi(c, OI_1)
    await fila_oi(c, OI_2)
    await fila_sesion(c, LIQ_1)
    await fila_sesion(c, SPOT_1, **SIN_SPOT)
    return [*lineas_oi(OI_1), *lineas_oi(OI_2), *lineas_liq(LIQ_1), *lineas_spot(SPOT_1)]


def _cambios(lineas: list[tuple]) -> list:
    return rd.cambios_de(contenido(lineas), "filas.tsv")


async def _repara(c, lineas, *, escribe=True, **kw) -> int:
    return await rd.repara(c, _cambios(lineas), SHA, escribe=escribe, **kw)


async def _para(corrutina, rc: int, texto: str) -> None:
    with pytest.raises(rd.Para) as e:
        await corrutina
    assert e.value.rc == rc and texto in str(e.value), (e.value.rc, str(e.value))


async def _valores(c, tabla: str, clave: str) -> dict:
    filas = await rd._filas(c, tabla, {clave}, bloquea=False)
    return dict(filas[clave])


def _corre(*args, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, GUION, "repara", *map(str, args)], capture_output=True, text=True, timeout=60, **kw)


# ----------------------------------------------------------------- 1 · el fichero, entero o nada

BUENA = ("open_interest_daily", OI_1, "oi_open", "100.0", "90.1", "espejo")
SESION = f"{BTC}/2026-08-11"


@pytest.mark.parametrize(("mala", "motivo"), [
    (("daily_verdict", SESION, "price_close", "1", "2", "x"), "tabla fuera de la lista"),
    (("daily_session_agg", SESION, "oi_open", "1", "2", "x"), "columna fuera de la lista"),
    (("daily_session_agg", SESION, "tx_count", "1", "2", "x"), "columna fuera de la lista"),
    (("daily_session_agg", SESION, "cvd_fut_2v_usd", "\\N", "2", "x"), "columna fuera de la lista"),
    (("daily_session_agg", SESION, "price_chg_pct", "1", "2", "x"), "columna fuera de la lista"),
    (("daily_session_agg", SESION, "updated_at", "1", "2", "x"), "columna fuera de la lista"),
    (("open_interest_daily", OI_1, "expected_samples", "288", "289", "x"), "columna fuera de la lista"),
    (("daily_session_agg", "XRPUSDT_PERP.A/2026-08-11", "price_close", "1", "2", "x"), "simbolo fuera de la lista"),
    (("daily_session_agg", "BTC/2026-08-11", "price_close", "1", "2", "x"), "simbolo fuera de la lista"),
    (("daily_session_agg", f"{BTC}/2026-07-23", "price_close", "1", "2", "x"), "fecha fuera de"),
    (("daily_session_agg", f"{BTC}/2026-12-21", "price_close", "1", "2", "x"), "fecha fuera de"),
    (("open_interest_daily", f"{BTC}/bybit/2026-07-23", "oi_open", "1", "2", "x"), "fecha fuera de"),
    (("daily_session_agg", f"{BTC}/20260811", "price_close", "1", "2", "x"), "fecha fuera de"),
    (("daily_session_agg", f"{BTC}/2026-11-31", "price_close", "1", "2", "x"), "fecha fuera de"),
    (("daily_session_agg", "", "price_close", "1", "2", "x"), "simbolo fuera de la lista"),
    (("daily_session_agg", BTC, "price_close", "1", "2", "x"), "simbolo fuera de la lista"),
    (("open_interest_daily", OI_1, "built_at", "\\N", "ayer", "x"), "no es un instante"),
    (("daily_session_agg", f"{BTC}/bybit/2026-08-11", "price_close", "1", "2", "x"), "clave que no es de"),
    (("open_interest_daily", SESION, "oi_open", "1", "2", "x"), "clave que no es de"),
    (("open_interest_daily", f"{BTC}/okx/2026-08-11", "oi_open", "1", "2", "x"), "clave que no es de"),
    ((*BUENA[:4], "\\N", "x"), "el valor nuevo es NULL"),
    ((*BUENA[:4], "nan", "x"), "no es un numero finito"),
    ((*BUENA[:4], "Infinity", "x"), "no es un numero finito"),
    ((*BUENA[:4], "1e999", "x"), "no es un numero finito"),
    ((*BUENA[:4], "1_000", "x"), "no es un numero finito"),
    ((*BUENA[:4], "", "x"), "no es un numero finito"),
    ((*BUENA[:3], "-inf", "1", "x"), "no es un numero finito"),
    (("open_interest_daily", OI_1, "samples", "18", "288.0", "x"), "no es un entero"),
    (("open_interest_daily", OI_1, "samples", "18", "-1", "x"), "no es un entero"),
    (("open_interest_daily", OI_1, "built_at", "\\N", "2026-12-22T06:00:00", "x"), "instante sin zona"),
    ((*BUENA[:5], " "), "fuente vacia"),
    (BUENA[:5], "5 campos"),
    (BUENA, "ya esta en la linea 2"),
    (("daily_session_agg", SESION, "liquidation_coverage_version", "\\N", "1", "x"), "certificado \\N -> 1"),
    (("daily_session_agg", SESION, "liquidation_coverage_version", "1", "2", "x"), "certificado 1 -> 2"),
    (("daily_session_agg", f"{BTC}/2026-08-28", "long_liq_usd", "\\N", "5", "x"), "se quedan sin dato"),
    (("daily_session_agg", SESION, "price_close", "1", "2", "x"), "price_close vale hoy 1: una cifra medida no se cambia"),
    (("daily_session_agg", SESION, "cvd_spot_usd", "0.0", "2", "x"), "cvd_spot_usd vale hoy 0.0: una cifra medida"),
    (("daily_session_agg", SESION, "spot_2v_minutes", "58", "58", "x"), "spot_2v_minutes vale hoy 58: una cifra medida"),
    (("daily_session_agg", SESION, "spot_2v_minutes", "58", "59", "x"), "sin la linea de cvd_spot_usd"),
    (("daily_session_agg", SESION, "futures_ohlcv_minutes", "7", "6", "x"), "futures_ohlcv_minutes vale hoy 7: una"),
    (("daily_session_agg", SESION, "futures_ohlcv_minutes", "0", "1440", "x"), "sin la linea de cvd_fut_usd"),
    (("daily_session_agg", SESION, "liquidation_coverage_version", "2", "2", "x"), "vale hoy 2: una cifra medida"),
    (("daily_session_agg", SESION, "long_liq_usd", "5", "5", "x"), "long_liq_usd vale hoy 5: una cifra medida"),
    (("daily_session_agg", f"{SOL}/2026-08-29", "short_liq_usd", "\\N", "5", "x"), "se quedan sin dato"),
])
def test_una_linea_mala_rechaza_el_fichero_entero_con_su_numero(tmp_path, mala, motivo) -> None:
    ruta, sha = fichero(tmp_path / "filas.tsv", [BUENA, lineas_oi(OI_2)[0], mala])
    with pytest.raises(rd.Para) as e:
        rd.lee(ruta, sha)
    assert e.value.rc == 2 and str(e.value).startswith("filas.tsv:4: ") and motivo in str(e.value), str(e.value)


def test_los_bordes_de_fecha_entran_y_el_valor_vuelve_al_mismo_bit(tmp_path) -> None:
    raro = math.nextafter(0.1 + 0.2, 1)
    ruta, sha = fichero(tmp_path / "filas.tsv", [
        ("open_interest_daily", f"{BTC}/bybit/2026-07-24", "oi_close", "1e-07", repr(raro), "é · x"),
        ("daily_session_agg", f"{BTC}/2026-12-20", "cvd_spot_usd", "\\N", "-1.5E+9", "x")])
    uno, dos = rd.lee(ruta, sha)
    assert (uno.dia, uno.viejo, uno.nuevo, uno.fuente) == (date(2026, 7, 24), 1e-07, raro, "é · x")
    assert (dos.dia, dos.viejo, dos.nuevo) == (date(2026, 12, 20), None, -1.5e9)
    for col, v in (("price_close", raro), ("samples", 288), ("built_at", datetime(2026, 8, 1, 0, 0, 0, 1, UTC))):
        assert rd.valor(col, rd.texto(v)) == v


def test_la_huella_se_mira_antes_y_despues_de_leer(tmp_path, monkeypatch) -> None:
    ruta, sha = fichero(tmp_path / "filas.tsv", [BUENA])
    with pytest.raises(rd.Para, match="se pidio"):
        rd.lee(ruta, "0" * 64)
    with pytest.raises(rd.Para, match="no es una huella"):
        rd.lee(ruta, sha.upper())
    lecturas = iter([ruta.read_bytes(), ruta.read_bytes() + b"\n"])
    monkeypatch.setattr(rd, "_crudo", lambda _f: next(lecturas))
    with pytest.raises(rd.Para, match="cambio mientras se leia"):
        rd.lee(ruta, sha)


def test_solo_un_fichero_regular(tmp_path) -> None:
    con_espacios = tmp_path / "una carpeta"
    con_espacios.mkdir()
    ruta, sha = fichero(con_espacios / "mis filas.tsv", [BUENA])
    assert len(rd.lee(con_espacios / ".." / "una carpeta" / "mis filas.tsv", sha)) == 1
    enlace, tubo = tmp_path / "enlace.tsv", tmp_path / "tubo"
    enlace.symlink_to(ruta)
    os.mkfifo(tubo)
    for malo in (enlace, tubo, tmp_path, tmp_path / "no esta"):
        with pytest.raises(rd.Para) as e:
            rd.lee(malo, sha)
        assert e.value.rc == 2
    for crudo, motivo in ((b"", "cabecera"), (b"tabla\tclave\n", "cabecera"), (contenido([]).encode(), "ninguna fila"),
                          (contenido([BUENA]).encode() + b"\xff", "UTF-8")):
        ruta.write_bytes(crudo)
        with pytest.raises(rd.Para, match=motivo):
            rd.lee(ruta, rd.hashlib.sha256(crudo).hexdigest())


@pytest.mark.parametrize("args", [
    ("extra", "--sha256", SHA, "otro"), (), ("f.tsv",), ("f.tsv", "--sha256"), ("--deshace", "0"), ("--deshace", "-1"),
    ("--deshace", "1 2"), ("--deshace", "../1"), ("f.tsv", "--sha256", SHA, "--deshace", "1"),
    ("--deshace", "1", "--sin-precio"), ("f.tsv", "--sha256", SHA, "--escrib"),
])
def test_argumentos_malos_son_rc_2(args) -> None:
    with pytest.raises(SystemExit) as e:
        rd.argumentos(["repara", *args])
    assert e.value.code == 2


# ----------------------------------------------------------------- 2 y 3 · mirar, escribir, guardar, repetir


async def test_sin_escribe_mira_y_no_toca_nada(c, capsys) -> None:
    lineas = await _planta(c)
    antes = await foto(c)
    assert await _repara(c, lineas, escribe=False) == 0
    dicho = capsys.readouterr().out
    assert await foto(c) == antes and antes["reparacion_diaria"] == []
    assert "solo muestra" in dicho and f"sha256={SHA}" in dicho
    assert "open_interest_daily.oi_open\tcambiaria=2\tya_estaban=0\tno_esperadas=0\tmayor_cambio=9.9 (9.9 %)" in dicho
    assert "daily_session_agg.long_liq_usd\tcambiaria=1\tya_estaban=0\tno_esperadas=0\tmayor_cambio=- (no habia valor)" in dicho
    assert "open_interest_daily.samples\tcambiaria=2\tya_estaban=0\tno_esperadas=0\tmayor_cambio=270 (1500 %) en" in dicho
    assert "open_interest_daily.built_at\tcambiaria=2\tya_estaban=0\tno_esperadas=0\tmayor_cambio=5370770.877 s en" in dicho
    assert "cambiaria: 18 cifras en 4 filas" in dicho


async def test_escribe_guarda_lo_que_habia_y_la_segunda_vez_no_cambia_nada(c, capsys) -> None:
    lineas = await _planta(c)
    resto = await c.fetch("SELECT tx_count, oi_open, updated_at, session_coverage_version FROM daily_session_agg ORDER BY 1")
    assert await _repara(c, lineas) == 0
    dicho = capsys.readouterr().out
    assert "cambiadas: 18 cifras en 4 filas; lote=1" in dicho and "cambiaria" not in dicho
    for tabla, clave, col, _, nuevo, _ in lineas:
        assert (await _valores(c, tabla, clave))[col] == rd.valor(col, nuevo), (clave, col)
    # nada fuera de la lista: ni el OI de la sesion, ni tx_count, ni updated_at
    assert resto == await c.fetch("SELECT tx_count, oi_open, updated_at, session_coverage_version FROM daily_session_agg ORDER BY 1")
    # lo que habia, con su fuente y su fichero: la marca de origen
    marca = {r["columna"]: r for r in await c.fetch(MARCA, SPOT_1)}
    assert {k: v["valor_viejo"] for k, v in marca.items()} == {"cvd_spot_usd": None, "inst_delta_usd": None}
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria WHERE clave=$1", f"{BTC}/2026-11-15") == 0
    assert await c.fetch("SELECT DISTINCT lote, sha256 FROM reparacion_diaria") == [(1, SHA)]
    # la segunda corrida: 0 cambios, 0 filas nuevas, ninguna reescrita
    despues = await foto(c)
    assert await _repara(c, lineas) == 0
    assert "cambiadas: 0 cifras en 0 filas" in capsys.readouterr().out
    assert await foto(c) == despues


async def test_cada_linea_se_guarda_con_su_fuente(c) -> None:
    lineas = [(*x[:5], f"fuente {i}") for i, x in enumerate(await _planta(c))]
    assert await _repara(c, lineas) == 0
    guardadas = await c.fetch("SELECT tabla, clave, columna, valor_viejo, valor_nuevo, fuente FROM reparacion_diaria")
    assert {tuple(r) for r in guardadas} == {
        (t, k, col, None if v == "\\N" else rd.texto(rd.valor(col, v)), rd.texto(rd.valor(col, n)), f) for t, k, col, v, n, f in lineas}
    assert len({r["fuente"] for r in guardadas}) == len(lineas)


async def test_una_a_medias_escribe_solo_lo_que_falta(c, capsys) -> None:
    lineas = await _planta(c)
    assert await _repara(c, lineas[:5]) == 0
    assert await _repara(c, lineas) == 0
    assert "cambiadas: 13 cifras en 3 filas; lote=2" in capsys.readouterr().out
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria") == 18


@pytest.mark.parametrize("escribe", [False, True])
@pytest.mark.parametrize("caso", ["ultimo bit", "la fila no existe", "valor donde NULL"])
async def test_una_sola_cifra_inesperada_y_no_se_escribe_ninguna(c, capsys, caso, escribe) -> None:
    lineas = await _planta(c)
    if caso == "ultimo bit":
        await c.execute("UPDATE open_interest_daily SET oi_open=$1 WHERE symbol=$2", math.nextafter(100.0, 0), BTC)
        dicho = f"{OI_1} oi_open: vale 99.99999999999999 y se esperaba 100.0"
    elif caso == "la fila no existe":
        lineas.append(("daily_session_agg", f"{SOL}/2026-08-12", "cvd_spot_usd", "\\N", "1", "x"))
        dicho = f"{SOL}/2026-08-12: la fila no existe"
    else:
        await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=0 WHERE cvd_spot_usd IS NULL")
        dicho = f"{SPOT_1} cvd_spot_usd: vale 0.0 y se esperaba None"
    antes = await foto(c)
    await _para(_repara(c, lineas, escribe=escribe), 3, "1 cifras no valen lo que el fichero espera")
    assert dicho in capsys.readouterr().out
    assert await foto(c) == antes


async def test_el_proceso_entero_dice_su_rc(c, tmp_path) -> None:
    ruta, sha = fichero(tmp_path / "mis filas.tsv", await _planta(c))
    base = await dsn_de(c)
    r = _corre(ruta, "--sha256", sha, "--dsn", base)
    assert (r.returncode, r.stderr) == (0, "") and "cambiaria: 18 cifras" in r.stdout
    r = _corre(ruta, "--sha256", "0" * 64, "--escribe", "--dsn", base)
    assert r.returncode == 2 and "PARA sin escribir nada" in r.stdout
    await c.execute("UPDATE open_interest_daily SET samples=19 WHERE symbol=$1", BTC)
    r = _corre(ruta, "--sha256", sha, "--escribe", "--dsn", base)
    assert r.returncode == 3 and await c.fetchval("SELECT count(*) FROM reparacion_diaria") == 0
    await c.execute("UPDATE open_interest_daily SET samples=18 WHERE symbol=$1", BTC)
    assert _corre(ruta, "--sha256", sha, "--escribe", "--dsn", base).returncode == 0
    r = _corre("--deshace", "1", "--dsn", base)
    assert r.returncode == 0 and "devolveria: 18 cifras" in r.stdout
    assert _corre("--deshace", "2", "--dsn", base).returncode == 2


# ----------------------------------------------------------------- deshacer


async def test_deshace_devuelve_las_filas_como_estaban_y_dos_veces_no_hace_nada(c, capsys) -> None:
    lineas = await _planta(c)
    sin_marca = {t: [f[2:] for f in filas] for t, filas in (await foto(c)).items()}
    await _repara(c, lineas)
    escrito = await foto(c)
    assert await rd.deshace(c, 1, escribe=False) == 0
    assert await foto(c) == escrito and "devolveria: 18 cifras" in capsys.readouterr().out
    assert await rd.deshace(c, 1, escribe=True) == 0
    assert "devueltas: 18 cifras; ya_deshechas=0" in capsys.readouterr().out
    vueltas = {t: sorted(f[2:] for f in filas) for t, filas in (await foto(c)).items() if t != "reparacion_diaria"}
    assert vueltas == {t: sorted(f) for t, f in sin_marca.items() if t != "reparacion_diaria"}
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria WHERE deshecha_en IS NULL") == 0
    deshecho = await foto(c)
    assert await rd.deshace(c, 1, escribe=True) == 0
    assert await foto(c) == deshecho and "devueltas: 0 cifras; ya_deshechas=18" in capsys.readouterr().out
    # y el mismo fichero vuelve a servir, en otro lote
    assert await _repara(c, lineas) == 0 and "lote=2" in capsys.readouterr().out


async def test_deshace_marca_tambien_lo_que_ya_valia_lo_viejo(c, capsys) -> None:
    lineas = await _planta(c)
    await _repara(c, lineas)
    await c.execute("UPDATE open_interest_daily SET oi_open=100.0 WHERE symbol=$1", BTC)  # alguien ya la devolvio a mano
    capsys.readouterr()
    assert await rd.deshace(c, 1, escribe=True) == 0
    assert f"devueltas: {len(lineas) - 1} cifras; ya_deshechas=0 ya_valian_lo_viejo=1 no_vuelven=0" in capsys.readouterr().out
    assert await c.fetchval("SELECT count(*) FROM reparacion_diaria WHERE deshecha_en IS NULL") == 0
    assert await rd.deshace(c, 1, escribe=False) == 0
    assert f"ya_deshechas={len(lineas)} ya_valian_lo_viejo=0" in capsys.readouterr().out


async def test_deshace_no_pisa_lo_que_cambio_despues(c, capsys) -> None:
    await _repara(c, await _planta(c))
    await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=-55.25 WHERE cvd_spot_usd=-55.5")
    # la certificacion del job sustituye a la reconstruida: los mismos importes y version 1; las seis van juntas
    await c.execute("UPDATE daily_session_agg SET liquidation_coverage_version=1 WHERE long_liq_usd IS NOT NULL")
    # y un minimo por debajo del que habia: devolver los demas dejaria oi_low > oi_open y el CHECK no lo admite
    await c.execute("UPDATE open_interest_daily SET oi_low=90.05 WHERE symbol=$1", BTC)
    await c.execute("UPDATE open_interest_daily SET oi_high=100.2, oi_open=100.1, oi_close=100.0 WHERE symbol=$1", SOL)
    assert await rd.deshace(c, 1, escribe=True) == 3
    dicho = capsys.readouterr().out
    assert f"no vuelve daily_session_agg {SPOT_1} cvd_spot_usd: vale -55.25 y el lote puso -55.5" in dicho
    assert f"{LIQ_1} liquidation_coverage_version: vale 1 y el lote puso 2" in dicho
    assert dicho.count("otra de las seis de liquidaciones cambio despues del lote") == 5
    spot, liq = await _valores(c, "daily_session_agg", SPOT_1), await _valores(c, "daily_session_agg", LIQ_1)
    assert (spot["cvd_spot_usd"], spot["inst_delta_usd"], spot["spot_2v_minutes"]) == (-55.25, None, 700)
    assert (liq["long_liq_usd"], liq["liquidation_coverage_version"]) == (1000.5, 1)
    assert await c.fetch("SELECT columna FROM reparacion_diaria WHERE clave=$1 AND deshecha_en IS NULL", SPOT_1) == [("cvd_spot_usd",)]
    btc, sol = await _valores(c, "open_interest_daily", OI_1), await _valores(c, "open_interest_daily", OI_2)
    assert (btc["oi_open"], btc["oi_high"], btc["oi_low"], btc["samples"]) == (100.0, 101.0, 90.05, 18)
    # en SOL solo quedaban minimo, muestras y sello del lote: minimo 99 con apertura 100.1 si cabe
    assert (sol["oi_open"], sol["oi_low"], sol["samples"]) == (100.1, 99.0, 18)


async def test_deshace_deja_la_fila_que_no_cumpliria_un_check(c, capsys) -> None:
    await _repara(c, await _planta(c))
    await c.execute("UPDATE open_interest_daily SET oi_low=88.5, oi_close=89.0 WHERE symbol=$1", BTC)
    await c.execute("UPDATE open_interest_daily SET oi_high=100.6 WHERE symbol=$1", SOL)
    antes = await _valores(c, "open_interest_daily", OI_2)
    await c.execute("UPDATE open_interest_daily SET oi_open=100.6, oi_low=88.0 WHERE symbol=$1", SOL)
    # SOL: volverian oi_low=99, samples y built_at; cabe. BTC: volverian oi_open=100 y oi_high=101; cabe.
    assert await rd.deshace(c, 1, escribe=False) == 3
    capsys.readouterr()
    await c.execute("UPDATE open_interest_daily SET oi_open=98.0 WHERE symbol=$1", SOL)
    assert await rd.deshace(c, 1, escribe=True) == 3
    dicho = capsys.readouterr().out
    assert f"no vuelve open_interest_daily {OI_2} oi_low: la fila no cumpliria open_interest_daily_check" in dicho
    despues = await _valores(c, "open_interest_daily", OI_2)
    assert (despues["oi_low"], despues["samples"], despues["oi_open"]) == (antes["oi_low"], 288, 98.0)
    assert (await _valores(c, "open_interest_daily", OI_1))["oi_open"] == 100.0


@pytest.mark.parametrize("segundo", ["99.25", "100.0"])  # el segundo caso es a->b y b->a: el primero parece ya deshecho
async def test_un_segundo_lote_sobre_el_primero_se_deshace_en_orden(c, segundo) -> None:
    async def abre() -> float:
        return (await _valores(c, "open_interest_daily", OI_1))["oi_open"]

    await fila_oi(c, OI_1)
    await _repara(c, [("open_interest_daily", OI_1, "oi_open", "100.0", "99.5", "a"),
                      ("open_interest_daily", OI_1, "oi_low", "99.0", "98.0", "a")])
    await _repara(c, [("open_interest_daily", OI_1, "oi_open", "99.5", segundo, "b")])
    antes = await foto(c)
    for escribe in (False, True):  # entero o nada: tampoco oi_low, que nadie volvio a tocar
        await _para(rd.deshace(c, 1, escribe=escribe), 3, r"antes hay que deshacer, en este orden: lote 2 (1 cifras")
        assert await foto(c) == antes
    await _repara(c, [("open_interest_daily", OI_1, "oi_open", segundo, "99.75", "c")])
    for lote in (1, 2):  # se nombra el que tiene su cifra puesta; al deshacerlo, le toca al anterior
        await _para(rd.deshace(c, lote, escribe=True), 3, r"en este orden: lote 3 ")
    assert await rd.deshace(c, 3, escribe=True) == 0 and await abre() == float(segundo)
    assert await rd.deshace(c, 2, escribe=True) == 0 and await rd.deshace(c, 1, escribe=True) == 0
    assert await abre() == 100.0 and (await _valores(c, "open_interest_daily", OI_1))["oi_low"] == 99.0


async def test_dos_lotes_encima_se_nombran_del_ultimo_al_primero(c) -> None:
    await fila_oi(c, OI_1)
    await _repara(c, [("open_interest_daily", OI_1, "oi_open", "100.0", "99.5", "a"),
                      ("open_interest_daily", OI_1, "oi_low", "99.0", "98.0", "a")])
    await _repara(c, [("open_interest_daily", OI_1, "oi_low", "98.0", "97.0", "b")])
    await _repara(c, [("open_interest_daily", OI_1, "oi_open", "99.5", "99.25", "c")])
    await _para(rd.deshace(c, 1, escribe=False), 3, r"en este orden: lote 3, lote 2 (2 cifras")
    # lo que el posterior puso y despues cambio otro (el job) ya no manda: no bloquea, y esa cifra no vuelve
    await c.execute("UPDATE open_interest_daily SET oi_open=99.3, oi_low=97.5")
    assert await rd.deshace(c, 1, escribe=True) == 3
    fila = await _valores(c, "open_interest_daily", OI_1)
    assert (fila["oi_open"], fila["oi_low"]) == (99.3, 97.5)


# ----------------------------------------------------------------- carreras y muertes


async def test_muerto_entre_la_copia_y_el_cambio_no_queda_nada(c, tmp_path) -> None:
    ruta, sha = fichero(tmp_path / "filas.tsv", await _planta(c))
    antes = await foto(c)
    # el UPDATE se queda esperando un cerrojo de esta conexion, y solo llega ahi si la copia ya esta insertada
    await c.execute("CREATE FUNCTION espera() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
                    "IF (SELECT count(*) FROM reparacion_diaria) <> 18 THEN RAISE EXCEPTION 'sin copia'; END IF; "
                    "PERFORM pg_advisory_xact_lock(4242); RETURN NEW; END $$")
    await c.execute("CREATE TRIGGER t BEFORE UPDATE ON daily_session_agg FOR EACH ROW EXECUTE FUNCTION espera()")
    vigia = await otra(c)
    await vigia.execute("SELECT pg_advisory_lock(4242)")
    p = subprocess.Popen([sys.executable, GUION, "repara", ruta, "--sha256", sha, "--escribe", "--dsn",
                          (await dsn_de(c)).replace("search_path", "lock_timeout=60000&search_path")],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(600):
            if pid := await c.fetchval("SELECT pid FROM pg_locks WHERE locktype='advisory' AND objid=4242 AND NOT granted"):
                break
            assert p.poll() is None, "acabo sin llegar al UPDATE"
            await asyncio.sleep(0.05)
        assert pid and await c.fetchval("SELECT count(*) FROM pg_stat_activity WHERE pid=$1 AND query LIKE 'UPDATE %'", pid)
        p.send_signal(signal.SIGKILL)
        p.wait(10)
    finally:
        p.kill()
        await vigia.close()  # suelta el cerrojo: el servidor acaba el UPDATE y descubre que no hay cliente
    for _ in range(200):
        if not await c.fetchval("SELECT count(*) FROM pg_stat_activity WHERE pid=$1", pid):
            break
        await asyncio.sleep(0.05)
    assert await foto(c) == antes and antes["reparacion_diaria"] == []


async def _espera_a_que_nadie_escriba(c) -> None:
    """El servidor acaba lo que tenia entre manos despues de que el cliente se fuera."""
    for _ in range(200):
        if not await c.fetchval("SELECT count(*) FROM pg_stat_activity WHERE application_name='repara_diario' "
                                "AND datname=current_database() AND pid <> pg_backend_pid()"):
            return
        await asyncio.sleep(0.05)


@pytest.mark.parametrize("llega", [True, False])
async def test_perdida_al_confirmar_no_afirma_nada_y_dice_que_orden_lo_contesta(c, tmp_path, capsys, llega) -> None:
    ruta, sha = fichero(tmp_path / "filas.tsv", await _planta(c))
    antes = await foto(c)
    orden = ["repara", str(ruta), "--sha256", sha]
    async with corta_en(c, b"COMMIT", llega=llega) as malo:
        assert await rd.corre(rd.argumentos([*orden, "--escribe", "--dsn", malo])) == 4
    dicho = capsys.readouterr().out
    assert "NO SE SABE si se escribio" in dicho and "la misma orden sin --escribe" in dicho
    assert "cambiadas" not in dicho and "sin escribir nada" not in dicho.replace("(sin --escribe no se escribe nada)", "")
    await _espera_a_que_nadie_escriba(c)
    assert (await foto(c) == antes) is not llega
    assert await rd.corre(rd.argumentos([*orden, "--dsn", await dsn_de(c)])) == 0  # la orden que lo contesta
    assert f"cambiaria: {0 if llega else 18} cifras" in capsys.readouterr().out

    if llega:  # y al deshacer, lo mismo
        async with corta_en(c, b"COMMIT", llega=True) as malo:
            assert await rd.corre(rd.argumentos(["repara", "--deshace", "1", "--escribe", "--dsn", malo])) == 4
        dicho = capsys.readouterr().out
        assert "NO SE SABE" in dicho and "devueltas" not in dicho
        await _espera_a_que_nadie_escriba(c)
        assert await rd.corre(rd.argumentos(["repara", "--deshace", "1", "--dsn", await dsn_de(c)])) == 0
        assert "devolveria: 0 cifras; ya_deshechas=18" in capsys.readouterr().out


@pytest.mark.parametrize("marca", [b"INSERT INTO reparacion_diaria", b"UPDATE daily_session_agg", b"pg_try_advisory_xact_lock"])
async def test_perdida_antes_de_confirmar_no_escribio_nada_y_lo_dice(c, tmp_path, capsys, marca) -> None:
    ruta, sha = fichero(tmp_path / "filas.tsv", await _planta(c))
    antes = await foto(c)
    async with corta_en(c, marca, llega=True) as malo:
        assert await rd.corre(rd.argumentos(["repara", str(ruta), "--sha256", sha, "--escribe", "--dsn", malo])) == 1
    dicho = capsys.readouterr().out
    assert "PARA sin escribir nada: se perdio la conexion" in dicho and "cambiadas" not in dicho and "NO SE SABE" not in dicho
    await _espera_a_que_nadie_escriba(c)
    assert await foto(c) == antes


async def test_un_commit_que_la_base_rechaza_no_es_una_duda(c, capsys) -> None:
    """Una restriccion diferida cae en el COMMIT: la base contesto que no, y no se escribio nada."""
    lineas = await _planta(c)
    await c.execute("CREATE TABLE ref(n int PRIMARY KEY); ALTER TABLE reparacion_diaria ADD COLUMN n int DEFAULT 5 "
                    "REFERENCES ref(n) DEFERRABLE INITIALLY DEFERRED")
    antes = await foto(c)
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await _repara(c, lineas)
    assert await foto(c) == antes and "cambiadas" not in capsys.readouterr().out


async def test_dos_a_la_vez_la_segunda_se_niega_y_despues_no_cambia_nada(c, capsys) -> None:
    lineas = await _planta(c)
    dos = await otra(c)
    try:
        tr = c.transaction()
        await tr.start()
        assert await _repara(c, lineas) == 0
        await _para(_repara(dos, lineas), 1, "hay otra reparacion en marcha")
        await _para(rd.deshace(dos, 1, escribe=True), 1, "hay otra reparacion en marcha")
        assert await _repara(dos, lineas, escribe=False) == 0  # mirar no pide cerrojo
        await tr.commit()
        capsys.readouterr()
        assert await _repara(dos, lineas) == 0
        assert "cambiadas: 0 cifras" in capsys.readouterr().out
        assert await c.fetchval("SELECT count(DISTINCT lote) FROM reparacion_diaria") == 1
    finally:
        await dos.close()


async def _oi_vivo(c, dia: datetime, desde: int, hasta: int) -> None:
    await c.execute("INSERT INTO oi_bybit SELECT $1::timestamptz + i * interval '5 min',$2,'5min',100,101,99,100.5 "
                    "FROM generate_series($3::int,$4::int-1) i", dia, SOL, desde, hasta)


async def test_la_pasada_horaria_a_la_vez(c) -> None:
    """El dia del borde (08-18) conserva algun 5 min vivo: el resumen horario reescribe su fila en cada pasada."""
    dia = datetime(2026, 8, 18, tzinfo=UTC)
    await _oi_vivo(c, dia, 270, 288)
    lineas = await _planta(c)
    job = await otra(c)
    try:
        # la pasada tiene la fila y no ha confirmado: la reparacion no espera, no escribe y no se interbloquea
        tr = job.transaction()
        await tr.start()
        assert await d.rollup_open_interest_daily(job) == 1
        antes = await foto(c)
        ahora = time.monotonic()
        with pytest.raises(asyncpg.LockNotAvailableError):
            await _repara(c, lineas)
        assert time.monotonic() - ahora < 4, "espero a la pasada (lock_timeout de la prueba: 8 s)"
        assert await foto(c) == antes
        await tr.commit()
        # la pasada renovo built_at: ese valor esperado ya no vale (por eso extrae no lo pide en un dia asi)
        await _para(_repara(c, lineas), 3, "1 cifras")
        sin_sello = [x for x in lineas if x[1:3] != (OI_2, "built_at")]
        # la pasada empieza con la reparacion sin confirmar: espera por la fila y despues no la encoge
        tr = c.transaction()
        await tr.start()
        assert await _repara(c, sin_sello) == 0
        pasada = asyncio.create_task(d.rollup_open_interest_daily(job))
        await asyncio.sleep(0.3)
        assert not pasada.done()
        await tr.commit()
        assert await pasada == 0
        fila = await _valores(c, "open_interest_daily", OI_2)
        assert (fila["oi_open"], fila["oi_low"], fila["samples"]) == (90.1, 88.0, 288)
    finally:
        await job.close()


# ----------------------------------------------------------------- 4 · reconstruida no es certificada

SESION_LIQ = date.fromisoformat(LIQ_1[-10:])
CERTIFICADO = "SELECT long_liq_usd, short_liq_usd, liquidation_coverage_version FROM daily_session_agg WHERE symbol=$1"


async def _liquidada(c) -> None:
    await fila_sesion(c, LIQ_1)
    assert await _repara(c, lineas_liq(LIQ_1)) == 0


@pytest.mark.parametrize("certificado", ["sin latido", "un segundo despues del inicio", "un segundo antes del final"])
async def test_el_job_diario_no_vacia_ni_certifica_una_reconstruida(c, certificado) -> None:
    await _liquidada(c)
    inicio, fin = d.session_bounds(SESION_LIQ)
    await series(c, inicio, fin, ETH)
    if certificado != "sin latido":
        despues, antes = certificado.startswith("un segundo despues"), certificado.startswith("un segundo antes")
        await certifica(c, inicio + timedelta(seconds=despues), fin - timedelta(seconds=antes), ETH)
    escrita = await _valores(c, "daily_session_agg", LIQ_1)
    assert await d.compute_session(c, ETH, "ETH", SESION_LIQ)
    ahora = await _valores(c, "daily_session_agg", LIQ_1)
    assert {k: ahora[k] for k in rd.LIQUIDACIONES} == {k: escrita[k] for k in rd.LIQUIDACIONES}
    assert await c.fetchrow(CERTIFICADO, ETH) == (1000.5, 2000.25, 2)


async def test_solo_una_observacion_que_cubre_la_sesion_entera_la_sustituye(c) -> None:
    """El unico camino de la 2 a la 1: la ventana publicada (74 h) contiene la sesion. Con una sesion de hace mas de 74 h
    no puede pasar; con una reciente es una medida que sustituye a una reconstruccion."""
    await _liquidada(c)
    inicio, fin = d.session_bounds(SESION_LIQ)
    await series(c, inicio, fin, ETH)
    await certifica(c, inicio, fin, ETH)
    await d.compute_session(c, ETH, "ETH", SESION_LIQ)
    suma = await c.fetchrow("SELECT sum(long_liq), sum(short_liq), 1 FROM liquidations")
    assert await c.fetchrow(CERTIFICADO, ETH) == suma


@pytest.mark.parametrize("vivo", [0, 700, 1300])
async def test_el_job_diario_no_deshace_el_spot_ni_el_precio(c, vivo) -> None:
    """Una sesion de las 13 que el job rehace cada hora: con la fuente a medias (0, 700 o 1300 de 1440 minutos, por debajo
    del 95 %) la fila reparada se queda como la dejo la reparacion, tambien sus cuentas."""
    clave = f"{BTC}/2026-12-19"
    await fila_sesion(c, clave, **SIN_PRECIO, **SIN_SPOT)
    assert await _repara(c, [*lineas_precio(clave), *lineas_spot(clave)]) == 0
    escrita = await _valores(c, "daily_session_agg", clave)
    inicio = d.session_bounds(date(2026, 12, 19))[0]
    await series(c, inicio, inicio + timedelta(minutes=vivo) if vivo else inicio)
    await c.execute("INSERT INTO funding_rate VALUES ($1,$2,'5min',1,1,1,1) ON CONFLICT DO NOTHING", inicio, BTC)
    assert await d.compute_session(c, BTC, "BTC", date(2026, 12, 19))
    # la cuenta de velas sube con las que el job ve; la de spot se queda, porque su cifra es la guardada
    ahora = await _valores(c, "daily_session_agg", clave)
    assert ahora == escrita | {"futures_ohlcv_minutes": max(600, vivo)}


@pytest.mark.parametrize(("cambio", "cabe"), [
    ({}, True), ({"liquidation_coverage_version": 1}, True), ({"liquidation_coverage_version": 3}, False),
    ({"liquidation_coverage_version": 0}, False), ({"liquidation_coverage_version": None}, False),
    ({"long_liq_usd": None}, False), ({"short_liq_usd": -1.0}, False), ({"long_liq_usd": 0.0}, True),
    ({"liquidation_observed_at": None}, False), ({"liquidation_source_start_at": None}, False),
    ({"liquidation_source_cutoff_at": None}, False), ({"cutoff=start": True}, False), ({"cutoff=observed": True}, True),
    ({"cutoff>observed": True}, False),
])
async def test_el_check_admite_la_version_2_con_las_mismas_condiciones(c, cambio, cabe) -> None:
    fila = {x[2]: rd.valor(x[2], x[4]) for x in lineas_liq(LIQ_1)}
    inicio, corte = fila["liquidation_source_start_at"], fila["liquidation_source_cutoff_at"]
    especial = {"cutoff=start": {"liquidation_source_cutoff_at": inicio},
                "cutoff=observed": {"liquidation_observed_at": corte},
                "cutoff>observed": {"liquidation_observed_at": corte - timedelta(microseconds=1)}}
    for k, v in cambio.items():
        fila |= especial.get(k, {k: v})
    if cabe:
        await fila_sesion(c, LIQ_1, **fila)
    else:
        with pytest.raises(asyncpg.CheckViolationError, match="pr24_liquidation_coverage_check"):
            await fila_sesion(c, LIQ_1, **fila)


async def test_el_check_solo_cambia_para_la_version_2(c) -> None:
    """La regla de antes y la de ahora sobre las mismas filas: entra la version 2 y se cierra el hueco de siempre (con la
    version NULL la comparacion daba NULL, y un CHECK solo rechaza lo falso: pasaba una suma sin certificado)."""
    ahora = await c.fetchval("SELECT pg_get_expr(conbin, conrelid) FROM pg_constraint WHERE conrelid='daily_session_agg'::regclass "
                             "AND conname='daily_session_agg_pr24_liquidation_coverage_check'")
    antes = ahora.replace("(liquidation_coverage_version IS NOT NULL) AND (liquidation_coverage_version = ANY (ARRAY[1, 2]))",
                          "(liquidation_coverage_version = 1)")
    assert antes != ahora
    distintas = await c.fetch(f"""
        SELECT DISTINCT liquidation_coverage_version AS v, ({antes}) AS antes, ({ahora}) AS ahora
        FROM unnest('{{NULL,1,2}}'::smallint[]) session_coverage_version, unnest('{{NULL,-1,0,1,2,3}}'::smallint[]) liquidation_coverage_version,
             unnest('{{NULL,-1,0,5,NaN}}'::float8[]) long_liq_usd, unnest('{{NULL,5}}'::float8[]) short_liq_usd,
             unnest('{{NULL,2026-08-10 00:00Z}}'::timestamptz[]) liquidation_source_start_at,
             unnest('{{NULL,2026-08-10 00:00Z,2026-08-11 00:00Z}}'::timestamptz[]) liquidation_source_cutoff_at,
             unnest('{{NULL,2026-08-10 12:00Z,2026-08-12 00:00Z}}'::timestamptz[]) liquidation_observed_at
        WHERE ({antes}) IS DISTINCT FROM ({ahora})""")
    assert sorted(map(tuple, distintas), key=str) == [(2, False, True), (None, None, False)]


def test_una_suma_sin_la_linea_de_su_version_no_entra() -> None:
    lineas = lineas_liq(LIQ_1)
    with pytest.raises(rd.Para, match=r"^filas.tsv:3: .* sin la linea de liquidation_coverage_version"):
        rd.cambios_de(contenido([BUENA, lineas[0]]), "filas.tsv")
    # ni la version sola: diria «reconstruida» de unos importes que se midieron (las tres filas del 08-10)
    for faltan in ((0,), (1,), (0, 1)):
        with pytest.raises(rd.Para, match=r"^filas.tsv:\d: .* sin las lineas de los dos importes"):
            rd.cambios_de(contenido([x for i, x in enumerate(lineas) if i not in faltan]), "filas.tsv")


@pytest.mark.parametrize("escribe", [False, True])
@pytest.mark.parametrize(("samples", "cabe"), [(286, True), (287, True), (288, False)])
async def test_el_oi_solo_se_cambia_en_una_fila_con_menos_muestras_de_las_esperadas(c, capsys, samples, cabe, escribe) -> None:
    await fila_oi(c, OI_1, samples=samples)
    lineas = [("open_interest_daily", OI_1, "oi_open", "100.0", "100.5", "x"), ("open_interest_daily", OI_1, "oi_low", "99.0", "98.0", "x")]
    antes = await foto(c)
    if cabe:
        assert await _repara(c, lineas, escribe=escribe) == 0
        assert (await _valores(c, "open_interest_daily", OI_1))["oi_open"] == (100.5 if escribe else 100.0)
        return
    await _para(_repara(c, lineas, escribe=escribe), 3, "2 cifras son de una fila medida entera: no se cambian")
    dicho = capsys.readouterr().out
    assert f"linea 2: open_interest_daily {OI_1} oi_open: la fila tiene sus 288 muestras" in dicho and "linea 3: " in dicho
    assert await foto(c) == antes


async def test_un_dia_ya_reparado_no_se_repara_otra_vez_y_repetir_el_mismo_fichero_no_cambia_nada(c) -> None:
    await fila_oi(c, OI_1)
    assert await _repara(c, lineas_oi(OI_1)) == 0
    assert await _repara(c, lineas_oi(OI_1)) == 0
    await _para(_repara(c, [("open_interest_daily", OI_1, "oi_open", "90.1", "91.0", "otra")]), 3, "fila medida entera")


@pytest.mark.parametrize("escribe", [False, True])
async def test_media_reparacion_de_liquidaciones_se_ve_sin_escribir(c, escribe) -> None:
    await fila_sesion(c, LIQ_1)
    antes = await foto(c)
    await _para(_repara(c, lineas_liq(LIQ_1)[:5], escribe=escribe), 3, "daily_session_agg_pr24_liquidation_coverage_check")
    assert await foto(c) == antes


async def test_un_rango_de_oi_imposible_se_ve_sin_escribir(c) -> None:
    await fila_oi(c, OI_1)
    await _para(_repara(c, [("open_interest_daily", OI_1, "oi_low", "99.0", "100.25", "x")], escribe=False), 3, OI_1)


async def test_el_esquema_dos_veces_y_sobre_mil_filas_certificadas(c) -> None:
    dichos: list[str] = []
    c.add_log_listener(lambda _c, m: dichos.append(str(m)))
    # como esta hoy en produccion: el CHECK de antes y sin la tabla nueva
    viejo = SCHEMA_SQL.replace("AND liquidation_coverage_version IS NOT NULL AND liquidation_coverage_version IN (1,2)\n",
                               "AND liquidation_coverage_version = 1\n")
    viejo = re.sub(r"-- LREP >>>\n.*?-- <<< LREP\n", "", viejo, flags=re.S)
    assert viejo != SCHEMA_SQL
    await c.execute("DROP TABLE reparacion_diaria")
    await c.execute(viejo)
    fila = {x[2]: rd.valor(x[2], x[4]) for x in lineas_liq(LIQ_1)} | {"liquidation_coverage_version": 1}
    with pytest.raises(asyncpg.CheckViolationError):
        await fila_sesion(c, LIQ_1, **fila | {"liquidation_coverage_version": 2})
    await fila_sesion(c, LIQ_1, **fila)
    await c.execute("CREATE TEMP TABLE m (LIKE daily_session_agg)")
    cols = [r[0] for r in await c.fetch("SELECT attname::text FROM pg_attribute WHERE attrelid='daily_session_agg'::regclass "
                                        "AND attnum > 0 AND attgenerated=''")]
    resto = ",".join(x for x in cols if x != "session_date")
    await c.execute(f"INSERT INTO daily_session_agg(session_date,{resto}) SELECT session_date - i, {resto} "
                    "FROM daily_session_agg, generate_series(1,1000) i")
    antes = await foto(c, "daily_session_agg")
    disco = await c.fetchval("SELECT pg_relation_filenode('daily_session_agg')")
    dichos.clear()
    await c.execute(SCHEMA_SQL)
    assert len(antes["daily_session_agg"]) == 1001 and await foto(c, "daily_session_agg") == antes
    assert await c.fetchval("SELECT pg_relation_filenode('daily_session_agg')") == disco
    aplicadas = [x for x in dichos if "esquema_ddl: aplica" in x]
    assert len(aplicadas) == 1 and "pr24_liquidation_coverage_check" in aplicadas[0], aplicadas
    dichos.clear()
    await c.execute(SCHEMA_SQL)
    assert [x for x in dichos if "esquema_ddl: aplica" in x] == []
    assert await c.fetchval("SELECT to_regclass('reparacion_diaria') IS NOT NULL")
    await fila_sesion(c, f"{BTC}/2026-08-11", **fila | {"liquidation_coverage_version": 2})


# ----------------------------------------------------------------- 5 · lo que desencadena


async def test_ningun_disparador_ni_regla_salta_con_estas_filas(c) -> None:
    for tabla in ("daily_session_agg", "open_interest_daily", "reparacion_diaria"):
        assert await c.fetch("SELECT tgname FROM pg_trigger WHERE tgrelid=to_regclass($1) AND NOT tgisinternal", tabla) == []
        assert await c.fetch("SELECT rulename FROM pg_rewrite WHERE ev_class=to_regclass($1)", tabla) == []
        assert await c.fetch("SELECT conname FROM pg_constraint WHERE confrelid=to_regclass($1)", tabla) == []


async def _veredicto(c, dia: date, version: str = d.DAILY_VERDICT_LOGIC_VERSION_ANTERIOR) -> None:
    fin = d.session_bounds(dia)[1]
    await c.execute("INSERT INTO daily_verdict_snapshot(session_date,symbol,snapshot_version,logic_version,observed_at,"
                    "session_end_at,reference_price,reference_price_at) VALUES($1,$2,1,$4,$3,$3,100,$3)",
                    dia, BTC, fin, version)


async def _vela(c, dia: date, cierre: float) -> None:
    await c.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
                    "VALUES($1,$2,'1min',$3,$3,$3,$3,1,0,1,0)", d.vela_de_cierre(dia), BTC, cierre)


PRECIOS = [f"{BTC}/2026-{x}" for x in ("08-15", "08-28", "08-29", "11-17")]


@pytest.mark.parametrize("sin_precio", [False, True])
async def test_los_resultados_de_veredicto_se_anuncian_y_sin_precio_no_salta_ninguno(c, capsys, sin_precio) -> None:
    lineas = []
    for clave in PRECIOS:
        await fila_sesion(c, clave, **SIN_PRECIO, **SIN_SPOT)
        lineas += [*lineas_precio(clave), *lineas_spot(clave)]
    for dia in (date(2026, 8, 14), date(2026, 8, 15), date(2026, 8, 21), date(2026, 8, 22), date(2026, 11, 10)):
        # los de noviembre, con la version vigente: el job registra resultados de las dos
        await _veredicto(c, dia, d.DAILY_VERDICT_LOGIC_VERSION if dia.month == 11 else d.DAILY_VERDICT_LOGIC_VERSION_ANTERIOR)
    await _vela(c, date(2026, 8, 29), 101.5)
    await _vela(c, date(2026, 11, 17), 101.5)
    assert await d.materialize_daily_verdict_outcomes(c) == 0

    assert await _repara(c, lineas, escribe=False, sin_precio=sin_precio) == 0
    dicho = capsys.readouterr().out
    if sin_precio:
        assert "--sin-precio: 12 fuera (precio y futuros de 2026-08-29, 2026-11-17)" in dicho
        assert "registrara 0 resultados" in dicho and "2 (2026-08-28: 2) mas esperan" in dicho
    else:
        assert "registrara 3 (2026-08-29: 2, 2026-11-17: 1) resultados" in dicho and "2 (2026-08-28: 2) mas esperan" in dicho

    assert await _repara(c, lineas, sin_precio=sin_precio) == 0
    con_precio = [r[0].isoformat()[5:] for r in await c.fetch(
        "SELECT session_date FROM daily_session_agg WHERE price_close IS NOT NULL AND cvd_fut_usd IS NOT NULL ORDER BY 1")]
    assert con_precio == (["08-15", "08-28"] if sin_precio else ["08-15", "08-28", "08-29", "11-17"])
    assert await c.fetchval("SELECT count(*) FROM daily_session_agg WHERE cvd_spot_usd IS NULL") == 0
    assert await d.materialize_daily_verdict_outcomes(c) == (0 if sin_precio else 3)
    capsys.readouterr()
    assert await rd.deshace(c, 1, escribe=True) == 0
    assert ("3 resultados de daily_verdict_outcome registrados con estos cierres se quedan" in capsys.readouterr().out) is not sin_precio
    assert await c.fetchval("SELECT count(*) FROM daily_verdict_outcome") == (0 if sin_precio else 3)


def test_lo_que_pierde_la_lectura_de_medio_plazo_sin_ese_precio() -> None:
    """cvd_swing_read lee con hasta 3 de sus 91 sesiones sin cifra (LR7): la del 11-17 sin precio no la apaga, y va dicha
    hasta la del 2027-02-15; solo la apaga los 4 dias en que entra en la cuenta de hoy. La del 08-29 ya queda fuera."""
    def lectura(hasta: date, huecos: set[date]) -> dict:
        dias = [hasta - timedelta(days=i) for i in range(CVD_LOOKBACK_SESSIONS + 40)]
        return cvd_swing_read([
            {"session_date": x, "cvd_spot_usd": 1e6 * math.sin(x.toordinal()), "cvd_fut_usd": None if x in huecos else 1e6,
             "price_close": None if x in huecos else 100 + math.cos(x.toordinal())} for x in dias])

    noviembre, agosto = date(2026, 11, 17), date(2026, 8, 29)
    assert lectura(date(2026, 12, 22), set())["available"] and lectura(date(2026, 12, 22), {agosto})["available"]
    for hasta in (date(2026, 11, 21), date(2026, 12, 22), date(2027, 2, 15)):
        sin = lectura(hasta, {noviembre})
        assert sin["available"] and "la peor es la 2026-11-17: sin cifra" in sin["warning"]
    for hasta in (noviembre, date(2026, 11, 20)):
        sin = lectura(hasta, {noviembre})
        assert not sin["available"] and sin["reason"].startswith("La ventana contiene datos incompletos")
        assert "2026-11-17" in sin["reason"]
    assert "Cobertura" not in lectura(date(2027, 2, 16), {noviembre})["warning"]


# ----------------------------------------------------------------- lo que dice la tabla nueva y donde vive la escritura


async def test_la_tabla_no_admite_una_marca_a_medias(c) -> None:
    fila = [1, "daily_session_agg", LIQ_1, "long_liq_usd", None, "1.0", "espejo", SHA]
    sql = "INSERT INTO reparacion_diaria(lote,tabla,clave,columna,valor_viejo,valor_nuevo,fuente,sha256) VALUES($1,$2,$3,$4,$5,$6,$7,$8)"
    await c.execute(sql, *fila)
    for i, malo in ((0, 0), (1, "ohlcv"), (5, None), (6, ""), (7, "A" * 64), (7, "a" * 63)):
        with pytest.raises(asyncpg.IntegrityConstraintViolationError):
            await c.execute(sql, *[malo if j == i else x for j, x in enumerate([2, *fila[1:]])])
    with pytest.raises(asyncpg.UniqueViolationError):
        await c.execute(sql, *fila)


def test_el_job_diario_no_se_ha_tocado_y_la_puerta_nombra_el_guion() -> None:
    assert "tools/archivo/repara_diario.py repara" in (RAIZ / "deploy/140/coin-op").read_text(encoding="utf-8")
    assert d.LIQUIDATION_COVERAGE_VERSION == 1 and rd.VERSION_RECONSTRUIDA == 2

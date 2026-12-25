"""REV-4 · la fila de una sesion se queda con lo bueno tras una reposicion, un cierre que llega tarde o una muestra fuera de su rejilla
(app/daily_agg.py, compute_session). Contra un Postgres de verdad. Los casos de la revision externa, tal cual, en test_rev_20, 21 y 32."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta

import pytest
import ses1_mercado as m
from ses1_mercado import BTC, FUENTES, MIN, UN_DIA
from slc_base import mercado

from app import daily_agg as d
from app.datos import spot_trades_agg as spot
from app.metrics import session_bounds
from scripts import sesiones_repone as T
from scripts import spot_repone as SR

DIA = date(2026, 12, 13)
INI, FIN = session_bounds(DIA)
TABLAS = (*FUENTES, "daily_session_agg", "orderflow_minuto", "orderflow_minuto_hecha", "orderflow_celda", "orderflow_cobertura",
          "orderflow_cinta", "futures_trades_realtime")
HUECOS = {10: 7e6, 400: 9e6, 1000: -4e6}         # a estos minutos solo los tiene orderflow; lo que cada uno lleva de institucional
RELOJ = {"created_at", "updated_at"}


def corre(f) -> None:
    asyncio.run(f())


def operaciones(i: int) -> list[tuple]:
    grande = HUECOS.get(i, -6e6 if i == 0 else 0.0)
    compra, vende = max(grande, 0.0), max(-grande, 0.0)
    return [(INI + i * MIN, "BTC", "binance", compra + 800, vende, compra, vende, 0, 0, 800, 0, 1 + bool(grande)),
            (INI + i * MIN, "BTC", "bybit", 800, 0, 0, 0, 0, 0, 800, 0, 1)]


async def repone(c, *minutos: int) -> None:
    await spot.repone(c, [r for i in minutos for r in operaciones(i)], [("BTC", INI + i * MIN) for i in minutos])


async def contado(c) -> None:
    """La sesion entera de contado, con los HUECOS solo en orderflow."""
    await repone(c, *(i for i in range(1440) if i not in HUECOS))
    for i in HUECOS:
        ts = INI + i * MIN
        for _, _, bolsa, compra, vende, *_, n in operaciones(i):
            await c.execute(
                "INSERT INTO orderflow_minuto VALUES ($1,$2,'BTC',$3::float8,$4::float8,$3::float8/80000,$4::float8/80000,$5,0,0,0,0,0,NULL)",
                ts, f"{bolsa}_spot", compra, vende, n)
            await c.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,$3,true)",
                            ts, f"{bolsa}_spot", n)
        await c.execute("INSERT INTO orderflow_minuto_hecha(ts,symbol,filas) VALUES ($1,'BTC',2) ON CONFLICT DO NOTHING", ts.replace(minute=0))


async def antes_de_la_sesion(c) -> None:
    """Un minuto de contado de la sesion anterior: la retencion no ha llegado a esta."""
    await spot.repone(c, [(INI - MIN, *r[1:]) for r in operaciones(5)], [("BTC", INI - MIN)])


async def calcula(c, dia: date = DIA) -> None:
    assert await d.compute_session(c, BTC, "BTC", dia)


async def fila(c) -> dict:
    return dict(await c.fetchrow("SELECT * FROM daily_session_agg"))


async def de_cero(c) -> dict:
    """La que saldria hoy sin ninguna fila anterior; la guardada se queda."""
    t = c.transaction()
    await t.start()
    await c.execute("DELETE FROM daily_session_agg")
    await calcula(c)
    nueva = await fila(c)
    await t.rollback()
    return nueva


def sin_reloj(f: dict) -> dict:
    return {k: v for k, v in f.items() if k not in RELOJ}


# ------------------------------------------------------------------------------------------------- 1 · cada suma con su cuenta
@pytest.mark.parametrize("orden", [(10, 400, 1000), (1000, 400, 10)])
@pytest.mark.parametrize("por", ["rehace", "calcula"])
def test_n1_reponer_uno_dos_o_todos_da_lo_mismo_que_empezar_de_cero(orden, por):
    async def caso():
        async with mercado(*TABLAS) as c:
            await contado(c)
            await calcula(c)
            f = await fila(c)
            assert (f["spot_2v_minutes"], f["inst_2v_minutes"], f["inst_delta_usd"]) == (1440, 1437, -6e6)
            suma = -6e6
            for n, i in enumerate(orden, 1):
                await repone(c, i)
                suma += HUECOS[i]
                for _ in range(2):                                          # y repetida
                    await (d.rehace_spot_de_sesion(c, BTC, DIA) if por == "rehace" else calcula(c))
                    f = await fila(c)
                    assert sin_reloj(f) == sin_reloj(await de_cero(c))
                    assert (f["spot_2v_minutes"], f["inst_2v_minutes"], f["inst_delta_usd"]) == (1440, 1437 + n, suma)
    corre(caso)


@pytest.mark.parametrize("cuenta", [1436, 1437, 1438, None])
@pytest.mark.parametrize("podado", [False, True])
def test_n1_el_borde_de_la_cuenta_y_lo_que_hace_un_null(cuenta, podado):
    """Las filas de ahora son 1437. Con cuenta, manda la que tenga mas, y a igualdad la nueva. Sin ella, la nueva si la retencion no ha
    pasado por el principio; si ha pasado, la guardada."""
    async def caso():
        async with mercado(*TABLAS) as c:
            await contado(c)
            await calcula(c)
            await c.execute("UPDATE daily_session_agg SET inst_delta_usd = 1, inst_2v_minutes = $1", cuenta)
            if not podado:
                await antes_de_la_sesion(c)
            await calcula(c)
            f = await fila(c)
            nueva = cuenta <= 1437 if cuenta else not podado
            assert (f["inst_delta_usd"], f["inst_2v_minutes"]) == ((-6e6, 1437) if nueva else (1, cuenta))
            assert f["spot_2v_minutes"] == 1440
    corre(caso)


def test_n1_podada_y_sin_cuenta_la_cambia_quien_llega_a_los_minutos_del_cvd():
    async def caso():
        async with mercado(*TABLAS) as c:
            await contado(c)
            await repone(c, *HUECOS)
            await calcula(c)
            await c.execute("UPDATE daily_session_agg SET inst_delta_usd = 1, inst_2v_minutes = NULL")
            await calcula(c)
            f = await fila(c)
            assert (f["inst_delta_usd"], f["inst_2v_minutes"]) == (6e6, 1440)
    corre(caso)


def test_n1_sin_cobertura_la_cifra_falta_y_no_se_pierde_la_guardada():
    async def caso():
        async with mercado(*TABLAS) as c:
            await contado(c)
            await c.execute("UPDATE spot_trades_agg SET covered_seconds = 56")
            await calcula(c)
            f = await fila(c)
            assert f["inst_delta_usd"] is None and f["inst_2v_minutes"] == 1437              # ausente, no 0; y cuantos llego a haber
            await c.execute("UPDATE spot_trades_agg SET covered_seconds = 60")
            await calcula(c)
            f = await fila(c)
            assert (f["inst_delta_usd"], f["inst_2v_minutes"]) == (-6e6, 1437)
            await c.execute("DELETE FROM spot_trades_agg WHERE ts < $1", INI + 300 * MIN)     # la retencion: por debajo del 95 %
            await calcula(c)
            f = await fila(c)
            assert (f["inst_delta_usd"], f["inst_2v_minutes"]) == (-6e6, 1437)
    corre(caso)


def test_n1_no_se_cuela_un_total_de_operaciones_de_menos_minutos():
    """repone-sesiones deja tx_count en NULL con los minutos del fichero publico: la suma de una pasada con menos no es la de esa fila."""
    async def caso():
        async with mercado(*TABLAS) as c:
            await m.en_ohlcv(c, BTC, INI, FIN)
            await calcula(c)
            assert (await fila(c))["tx_count"] == 9 * 1440
            await c.execute("UPDATE daily_session_agg SET tx_count = NULL")
            await c.execute("DELETE FROM ohlcv WHERE ts = $1", INI + 700 * MIN)
            await calcula(c)
            f = await fila(c)
            assert (f["tx_count"], f["futures_ohlcv_minutes"]) == (None, 1440)
    corre(caso)


# ------------------------------------------------------------------------------------------------- lo ya guardado: --flujo y los lotes
AHORA = datetime(2026, 12, 25, 2, 0, tzinfo=UTC)


async def flujo(c, copias, *, escribe: bool, revisa: int = 5) -> list[str]:
    dicho: list[str] = []
    await T.repone_flujo(c, DIA, DIA + UN_DIA, escribe_=escribe, revisa=revisa, celdas_d=30, minutos_h=168, copias=copias, log=dicho.append,
                         ahora=AHORA)
    return dicho


async def mala(c) -> dict:
    """La fila como la dejo la reposicion de antes: el minuto 10 ya esta, y el institucional no lo lleva. Sin cuenta: es anterior a ella."""
    await contado(c)
    await antes_de_la_sesion(c)
    await calcula(c)
    await repone(c, 10)
    await c.execute("UPDATE daily_session_agg SET inst_2v_minutes = NULL")
    return await fila(c)


def sin_la_columna(texto: str) -> str:
    return json.dumps({k: v for k, v in json.loads(texto).items() if k != "inst_2v_minutes"})


@pytest.mark.parametrize("copia_vieja", [False, True])
def test_n1_repone_sesiones_ve_la_fila_mala_la_corrige_y_la_devuelve(tmp_path, copia_vieja):
    async def caso():
        async with mercado(*TABLAS) as c:
            antes = await mala(c)
            ensayo = await flujo(c, tmp_path, escribe=False)
            assert f"{DIA} BTC inst_delta_usd=-6000000/1000000 inst_2v_minutes=-/1438" in ensayo and "cambiarian=1" in ensayo[-2]
            assert await fila(c) == antes
            assert "cambiadas=1" in (await flujo(c, tmp_path, escribe=True))[-2]
            hecha = await fila(c)
            assert {k for k in hecha if hecha[k] != antes[k]} == {"inst_delta_usd", "inst_2v_minutes", "updated_at"}
            assert (hecha["inst_delta_usd"], hecha["inst_2v_minutes"]) == (1e6, 1438)
            assert "cambiarian=0" in (await flujo(c, tmp_path, escribe=True))[-2]
            lote, = tmp_path.glob("*.json.gz")
            if copia_vieja:                                                 # de antes de la columna, con la fila sin cuenta
                await c.execute("UPDATE daily_session_agg SET inst_2v_minutes = NULL")
                copia = SR._lee_lote(lote)
                copia["filas"] = [[s, x, sin_la_columna(a), sin_la_columna(z)] for s, x, a, z in copia["filas"]]
                lote = tmp_path / "viejo" / lote.name
                lote.parent.mkdir()
                SR._guarda(lote, copia)
            await c.execute("UPDATE daily_session_agg SET inst_delta_usd = 5")
            with pytest.raises(T.R.NoDeshace):
                await T.deshace(c, lote, escribe=True)
            await c.execute("UPDATE daily_session_agg SET inst_delta_usd = 1e6")
            assert await T.deshace(c, lote, escribe=True) == 1 and await fila(c) == antes
            assert await T.deshace(c, lote, escribe=True) == 0
    corre(caso)


@pytest.mark.parametrize(("que", "dice"), [
    ("podada", "se queda"), ("con_mas_minutos", "se queda"), ("con_su_cuenta", "inst_delta_usd="), ("de_la_pasada", "la rehace"),
    ("un_centavo", "inst_delta_usd="), ("menos_de_un_centavo", ""), ("sin_version", "")])
def test_n1_repone_sesiones_solo_cambia_lo_que_puede_probar(tmp_path, que, dice):
    async def caso():
        async with mercado(*TABLAS) as c:
            await mala(c)
            if que == "podada":
                await c.execute("DELETE FROM spot_trades_agg WHERE ts < $1", INI)
            elif que in ("con_mas_minutos", "con_su_cuenta"):
                await c.execute("UPDATE daily_session_agg SET inst_2v_minutes = $1", 1439 if que == "con_mas_minutos" else 1438)
            elif "centavo" in que:
                await c.execute("UPDATE daily_session_agg SET inst_delta_usd = $1", 1e6 + (0.009 if "menos" in que else 0.011))
            elif que == "sin_version":
                await c.execute("UPDATE daily_session_agg SET session_coverage_version = NULL")
            antes = await fila(c)
            linea = [x for x in await flujo(c, tmp_path, escribe=True, revisa=13 if que == "de_la_pasada" else 5) if "inst_delta_usd" in x]
            assert (bool(linea) and dice in linea[0]) if dice else not linea
            assert (await fila(c) == antes) is (que not in ("con_su_cuenta", "un_centavo"))
    corre(caso)


@pytest.mark.parametrize("copia_vieja", ["", "vieja", "vieja_y_el_ciclo_ya_puso_la_cuenta"])
def test_n1_deshacer_un_lote_de_contado_devuelve_la_cuenta_o_su_ausencia(tmp_path, copia_vieja):
    async def caso():
        async with mercado(*TABLAS) as c:
            await mala(c)
            clave, claves = (BTC, DIA), [("BTC", x, int((INI + 10 * MIN).timestamp())) for x in ("binance", "bybit", "combined")]
            antes, hay = (await SR._lee_sesiones(c, [clave]))[clave], await SR._filas_del_dia(c, INI.date())
            await d.rehace_spot_de_sesion(c, BTC, DIA)
            despues = (await SR._lee_sesiones(c, [clave]))[clave]
            assert (despues["inst_delta_usd"], despues["inst_2v_minutes"], antes["inst_2v_minutes"]) == (1e6, 1438, None)
            if copia_vieja:                                                 # las dos fotos, de un programa sin la columna
                await c.execute("UPDATE daily_session_agg SET inst_2v_minutes = NULL")
                antes, despues = ({k: v for k, v in x.items() if k != "inst_2v_minutes"} for x in (antes, despues))
            if "ciclo" in copia_vieja:
                await c.execute("UPDATE daily_session_agg SET inst_2v_minutes = 1438")
            lote = tmp_path / "repone-spot.json.gz"
            SR._guarda(lote, {"dia": str(INI.date()), "marcas": [], "huecos": [], "sesiones": [[antes, despues]],
                              "minutos": [[*k, None, hay[k]] for k in claves]})
            assert await SR.deshace(c, lote, escribe=True, retencion=365) == (INI.date(), 1, 3)
            assert (await SR._lee_sesiones(c, [clave]))[clave] == antes | {"inst_2v_minutes": None}
    corre(caso)


def test_n1_sin_cifra_la_cuenta_es_la_mayor_que_hubo():
    """Con menos del 95 % no hay institucional, y su cuenta dice cuantos minutos llego a haber: igual que la del CVD."""
    async def caso():
        async with mercado(*TABLAS) as c:
            await velas(c, 0, 1440)
            for hasta, desde, hay in ((1000, 0, 1000), (1200, 0, 1200), (1200, 100, 1200)):
                await repone(c, *range(hasta))
                await c.execute("DELETE FROM spot_trades_agg WHERE ts < $1", INI + desde * MIN)
                await calcula(c)
                f = await fila(c)
                assert (f["inst_delta_usd"], f["inst_2v_minutes"], f["cvd_spot_usd"], f["spot_2v_minutes"]) == (None, hay, None, hay)
    corre(caso)


# ------------------------------------------------------------------------------------------------- 2 · el cierre, dentro de su recorrido
async def velas(c, desde: int, hasta: int, cierre: float = 100.0, alto: float = 110.0, bajo: float = 90.0) -> None:
    await c.executemany(
        "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,'1min',100,$3,$4,$5,2,1,10,5)",
        [(INI + i * MIN, BTC, alto, bajo, cierre) for i in range(desde, hasta)])


async def interes(c, desde: int, hasta: int, valor: float = 100.0, alto: float = 110.0, bajo: float = 90.0, corrida: int = 0) -> None:
    await c.executemany("INSERT INTO open_interest(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) VALUES($1,$2,'5min',100,$3,$4,$5)",
                        [(INI + timedelta(seconds=300 * i + corrida), BTC, alto, bajo, valor) for i in range(desde, hasta)])


@pytest.mark.parametrize("quita", [0, 1, 2, 10])
@pytest.mark.parametrize(("ultima", "queda"), [
    ((111.0, 112.0, 95.0), (112.0, 90.0)), ((89.0, 105.0, 88.0), (110.0, 88.0)), ((110.0, 110.0, 90.0), (110.0, 90.0)),
    ((110.5, 110.5, 100.0), (110.5, 90.0))])
def test_n2_un_cierre_que_llega_tarde_ensancha_el_recorrido_guardado(quita, ultima, queda):
    """`quita` minutos (y barras de OI) se fueron por el principio antes de que llegara el ultimo: con 1, las mismas filas; con mas, menos."""
    cierre, alto, bajo = ultima

    async def caso():
        async with mercado(*TABLAS) as c:
            await velas(c, 0, 1439)
            await interes(c, 0, 287)
            await calcula(c)
            await c.execute("DELETE FROM ohlcv WHERE ts < $1", INI + quita * MIN)
            await c.execute("DELETE FROM open_interest WHERE ts < $1", INI + 5 * quita * MIN)
            await velas(c, 1439, 1440, cierre, alto, bajo)
            await interes(c, 287, 288, cierre, alto, bajo)
            for _ in range(2):
                await calcula(c)
                f = await fila(c)
                assert (f["price_high"], f["price_low"], f["price_close"], f["price_open"]) == (*queda, cierre, 100.0)
                assert (f["oi_high"], f["oi_low"], f["oi_close"], f["oi_open"]) == (*queda, cierre, 100.0)
                assert (f["futures_ohlcv_minutes"], f["oi_5m_samples"]) == (1440 - (quita > 0), 288 - (quita > 0))
    corre(caso)


def test_n2_con_el_mismo_cierre_y_menos_filas_no_se_mueve_nada():
    """Lo guardado manda: una vela de en medio que cambio no toca el recorrido de una fila que se hizo con mas."""
    async def caso():
        async with mercado(*TABLAS) as c:
            await velas(c, 0, 1440)
            await interes(c, 0, 288)
            await calcula(c)
            antes = sin_reloj(await fila(c))
            await c.execute("DELETE FROM ohlcv WHERE ts = $1", INI)
            await c.execute("DELETE FROM open_interest WHERE ts = $1", INI)
            await c.execute("UPDATE ohlcv SET high = 500, low = 1 WHERE ts = $1", INI + 5 * MIN)
            await c.execute("UPDATE open_interest SET oi_high = 500, oi_low = 1 WHERE ts = $1", INI + 5 * MIN)
            await calcula(c)
            assert sin_reloj(await fila(c)) == antes
    corre(caso)


# ------------------------------------------------------------------------------------------------- 5 · solo las marcas en punto
async def tasas(c, desde: int, hasta: int, tasa: float = 0.01, corrida: int = 0) -> None:
    await c.executemany("INSERT INTO funding_rate(ts,symbol,interval,fr_open,fr_high,fr_low,fr_close) VALUES($1,$2,'5min',$3,$3,$3,$3)",
                        [(INI + timedelta(seconds=300 * i + corrida), BTC, tasa) for i in range(desde, hasta)])


@pytest.mark.parametrize("hay", [273, 274])                                  # el 95 % de 288 son 273,6
@pytest.mark.parametrize("corrida", [None, 1, 60, 299])
def test_n5_una_muestra_a_deshora_ni_cuenta_ni_entra_en_la_media(hay, corrida):
    async def caso():
        async with mercado(*TABLAS) as c:
            await tasas(c, 0, hay)
            await interes(c, 0, hay)
            if corrida:
                await tasas(c, hay, hay + 1, 5.0, corrida)
                await interes(c, hay, hay + 1, 900.0, 900.0, 1.0, corrida)
            await calcula(c)
            f = await fila(c)
            assert (f["funding_5m_samples"], f["oi_5m_samples"]) == (hay, hay)
            assert (f["fr_avg"], f["oi_close"], f["oi_high"]) == ((pytest.approx(0.01), 100, 110) if hay == 274 else (None, None, None))
    corre(caso)


def test_n5_con_la_sesion_entera_una_de_mas_no_para_la_pasada():
    """289 de 288 no cabe en el CHECK de la fila: una sola muestra a deshora tiraba la transaccion entera de `daily`, cada hora."""
    async def caso():
        async with mercado(*TABLAS) as c:
            await tasas(c, 0, 288)
            await interes(c, 0, 288)
            await tasas(c, 100, 101, 5.0, 60)
            await interes(c, 100, 101, 900.0, 900.0, 1.0, 60)
            await calcula(c)
            f = await fila(c)
            assert (f["funding_5m_samples"], f["oi_5m_samples"], f["fr_avg"], f["oi_high"]) == (288, 288, pytest.approx(0.01), 110)
    corre(caso)


def test_n5_solo_con_muestras_a_deshora_no_hay_fila():
    async def caso():
        async with mercado(*TABLAS) as c:
            await tasas(c, 0, 288, corrida=30)
            await interes(c, 0, 288, corrida=120)
            assert not await d.compute_session(c, BTC, "BTC", DIA) and not await c.fetchval("SELECT count(*) FROM daily_session_agg")
    corre(caso)

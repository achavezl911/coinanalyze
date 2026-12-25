"""VEN-1 (refutacion del 2026-12-25) · lo que se dice de una ventana de flujo no depende de que otras se pidan con ella, y lo que solo se
infiere no sale entero. Con las tablas de verdad, en futuros y en contado, por las tres series y por quien las publica (_flow_windows)."""

from __future__ import annotations

import random
from datetime import timedelta

import pytest
from sla_base import CONTADO, CORTE, FUTUROS, MIN, SEG, mercado

from app import scalp_logic as SL
from app.flujo_ventana import juzga

PATAS = pytest.mark.parametrize("pata", [FUTUROS, CONTADO], ids=["futuros", "contado"])
SERIES = ("combined", "binance", "bybit")
LEE = {"futures": SL.futures_flow_windows, "spot": SL.spot_flow_windows}
HORA = 60 * MIN
SEGUNDOS = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "3h": 10_800, "4h": 14_400, "8h": 28_800, "24h": 86_400}
A, B, C = ("5m", "15m", "1h", "4h", "8h", "24h"), ("3h", "8h"), ("8h",)


def otra(pata) -> tuple:
    return pata[0], "ETHUSDT_PERP.A" if pata[0] == "futures" else "ETH", pata[2]


async def filas(c, pata, desde, hasta) -> None:
    """Cubos de 5 s de las tres series: 20 de compra, 10 de venta y 2 operaciones cada uno."""
    nombre, simbolo, grande = pata
    await c.execute(
        f"INSERT INTO {nombre}_trades_realtime (ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,{grande}_buy_usd,{grande}_sell_usd,"
        "trade_count,last_px,last_event_ms) SELECT t,$1,e,n,20,10,0,0,2,100,(extract(epoch FROM t)*1000)::bigint+4000"
        " FROM generate_series($2::timestamptz,$3::timestamptz-interval '5 s',interval '5 s') t,"
        " (VALUES ('binance',1),('bybit',1),('combined',2)) v(e,n)", simbolo, desde, hasta)


async def totales(c, pata, desde, hasta) -> None:
    """Sus minutos enteros: la suma de los doce cubos."""
    nombre, simbolo, _ = pata
    extra = "".join("," + r["column_name"] for r in await c.fetch(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=$1"
        " AND column_name ~ '^(large|inst|mid|retail)_'", f"{nombre}_trades_agg"))
    await c.execute(
        f"INSERT INTO {nombre}_trades_agg (ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,trade_count,covered_seconds{extra})"
        f" SELECT t,$1,e,n,'1min',240,120,24,60{',0' * extra.count(',')} FROM generate_series($2::timestamptz,$3::timestamptz-interval '1 min',"
        " interval '1 min') t, (VALUES ('binance',1),('bybit',1),('combined',2)) v(e,n)", simbolo, desde, hasta)


async def quita(c, pata, desde, hasta, series=SERIES, tabla="realtime") -> None:
    await c.execute(f"DELETE FROM {pata[0]}_trades_{tabla} WHERE symbol=$1 AND exchange=ANY($2) AND ts>=$3 AND ts<$4", pata[1], list(series), desde, hasta)


async def pide(c, pata, etiquetas, corte=CORTE) -> dict[str, dict]:
    return await LEE[pata[0]](c, pata[1], [(e, SEGUNDOS[e]) for e in etiquetas], corte)


# ------------------------------------------------------------------------------------------------------------------ AUD-01
@PATAS
@pytest.mark.parametrize("con_totales", [False, True], ids=["sin-totales", "falta-el-ultimo-total"])
async def test_sin_el_ultimo_cubo_de_btc_que_eth_hable_no_la_hace_entera(pata, con_totales):
    """300 s ya cerrados; a BTC le falta el ultimo cubo en las tres series, sin total que lo cubra. Con ETH y sin ETH, ninguna sale entera:
    lo que cambia es el motivo."""
    motivos = {}
    for eth in (True, False):
        async with mercado() as c:
            await filas(c, pata, CORTE - 12 * MIN, CORTE)
            if con_totales:
                await totales(c, pata, CORTE - 12 * MIN, CORTE - MIN)
            if eth:
                await filas(c, otra(pata), CORTE - 12 * MIN, CORTE)
            await quita(c, pata, CORTE - 5 * SEG, CORTE)
            v = (await pide(c, pata, ["5m"]))["5m"]
            assert [v[s]["complete"] for s in SERIES] == [False] * 3, v
            motivos[eth] = {v[s]["coverage_reason"] for s in SERIES}
    assert motivos == {True: {"silence_unconfirmed"}, False: {"internal_gap"}}


@PATAS
@pytest.mark.parametrize("sola", ["binance", "bybit"])
async def test_por_bolsa_lo_que_falta_es_un_cero_solo_si_el_total_esta(pata, sola):
    """Con el total en ese cubo, la bolsa que falta callaba: un cero probado. Sin el, de ella no se sabe, y la que si esta sigue entera."""
    otra_bolsa = {"binance": "bybit", "bybit": "binance"}[sola]
    for falta, enteras in ((("combined", sola), {otra_bolsa}), ((sola,), set(SERIES))):
        async with mercado() as c:
            for p in (pata, otra(pata)):
                await filas(c, p, CORTE - 12 * MIN, CORTE)
            await quita(c, pata, CORTE - 5 * SEG, CORTE, falta)
            v = (await pide(c, pata, ["5m"]))["5m"]
            assert {s for s in SERIES if v[s]["complete"]} == enteras, v


# ------------------------------------------------------------------------------------------------------------------ AUD-02
@PATAS
@pytest.mark.parametrize("etiquetas", [A, B, C, ("4h", "8h"), ("8h", "5m")], ids="+".join)
async def test_el_veredicto_de_8h_es_el_mismo_se_pida_con_lo_que_se_pida(pata, etiquetas):
    """Tres horas de filas de 5 s y totales hasta hace dos: no falta nada. Los totales dejaron de salir y las filas cubren lo que queda."""
    async with mercado() as c:
        await filas(c, pata, CORTE - 3 * HORA, CORTE)
        await totales(c, pata, CORTE - 9 * HORA, CORTE - 2 * HORA)
        w = await pide(c, pata, etiquetas)
        for s in SERIES:
            v = w["8h"][s]
            assert (v["complete"], v["coverage_reason"], v["delta"], v["volume"]) == (True, None, 480 * 120, 480 * 360), (s, v)
        if "4h" in etiquetas:
            assert [(w["4h"][s]["complete"], w["4h"][s]["delta"]) for s in SERIES] == [(True, 240 * 120)] * 3


@PATAS
@pytest.mark.parametrize("hace", [120, 90])
@pytest.mark.parametrize("etiquetas", [A, B, C], ids="+".join)
async def test_un_hueco_detras_del_ultimo_total_se_dice_igual(pata, etiquetas, hace):
    """Un minuto sin nadie detras del ultimo total, pegado a el o media hora despues: ninguna ventana larga puede salir entera. Tampoco si en
    el corte los totales volvieron a salir: en ese `as_of` no existian."""
    async with mercado() as c:
        await filas(c, pata, CORTE - 3 * HORA, CORTE)
        await totales(c, pata, CORTE - 9 * HORA, CORTE - 2 * HORA)
        await quita(c, pata, CORTE - hace * MIN, CORTE - (hace - 1) * MIN)
        for vuelven in (False, True):
            if vuelven:
                await totales(c, pata, CORTE, CORTE + 5 * MIN)
            v = (await pide(c, pata, etiquetas))["8h"]
            assert {(v[s]["complete"], v[s]["coverage_reason"]) for s in SERIES} == {(False, "internal_gap")}, (vuelven, v)


@PATAS
@pytest.mark.parametrize("desde_filas,razon", [(120, None), (119, "span_incomplete"), (90, "span_incomplete")])
async def test_entre_el_ultimo_total_y_la_primera_fila_no_puede_faltar_nada(pata, desde_filas, razon):
    """Los totales acaban hace dos horas y las filas de 5 s empiezan justo ahi, un minuto despues o media hora despues: lo de entre medias no lo
    guarda nadie. Se dice igual de cada ventana, sola o acompanada, y de las de 4 h, que se leen por otro camino."""
    async with mercado() as c:
        await filas(c, pata, CORTE - desde_filas * MIN, CORTE)
        await totales(c, pata, CORTE - 9 * HORA, CORTE - 2 * HORA)
        for grupo in (["8h"], ["4h"], ["3h"], ["3h", "4h"], ["3h", "4h", "8h"], ["1m", "8h"]):
            w = await pide(c, pata, grupo)
            for e in set(grupo) - {"1m"}:
                assert {(v["complete"], v["coverage_reason"]) for v in w[e].values()} == {(razon is None, razon)}, (grupo, e, w[e])
            j = await juzga(c, f"{pata[0]}_trades_realtime", pata[1], [SEGUNDOS[e] for e in grupo], CORTE, SERIES)  # y sin contar con quien la usa
            assert {j.ventana(SEGUNDOS[e], s).entera for e in set(grupo) - {"1m"} for s in SERIES} == {razon is None}, grupo


@PATAS
async def test_el_total_de_un_minuto_que_en_ese_corte_no_habia_acabado_no_cuenta(pata):
    """Una lectura del pasado: los totales volvieron a salir justo en el corte. En ese `as_of` no existian, y la ventana sigue empezando su cola
    detras del ultimo que si habia."""
    async with mercado() as c:
        await filas(c, pata, CORTE - 3 * HORA, CORTE + 5 * MIN)
        await totales(c, pata, CORTE - 9 * HORA, CORTE - 2 * HORA)
        await totales(c, pata, CORTE, CORTE + 5 * MIN)
        for grupo in (["8h"], ["4h", "8h"], ["1h", "8h"], ["3h", "8h"]):
            v = (await pide(c, pata, grupo))["8h"]
            assert [(v[s]["complete"], v[s]["delta"]) for s in SERIES] == [(True, 480 * 120)] * 3, (grupo, v)


@PATAS
async def test_lo_cerrado_se_sigue_contando_en_segundos(pata):
    """V-12: el ultimo total no dice cuantos segundos oyo. Es un minuto cerrado, cuenta como cero de los 28.800 y la ventana sigue entera, sola o
    acompanada; con diez asi (2,1 %), no."""
    async with mercado() as c:
        await filas(c, pata, CORTE - 3 * HORA, CORTE)
        await totales(c, pata, CORTE - 9 * HORA, CORTE - 2 * HORA)
        for minutos, entera in ((1, True), (10, False)):
            await c.execute(f"UPDATE {pata[0]}_trades_agg SET covered_seconds=NULL WHERE ts>=$1", CORTE - 2 * HORA - minutos * MIN)
            for grupo in (["8h"], ["3h", "8h"], ["1h", "4h", "8h"]):
                v = (await pide(c, pata, grupo))["8h"]
                assert {v[s]["complete"] for s in SERIES} == {entera}, (minutos, grupo, v)


@PATAS
async def test_de_la_bolsa_que_sigue_no_se_perdona_un_minuto_perdido(pata):
    """La otra lleva parada dos horas y a la que sigue le falta un minuto entero, fila y total: detras del ultimo total de las dos se mira minuto a
    minuto, y uno perdido no entra en el 2 % de V-12."""
    async with mercado() as c:
        await filas(c, pata, CORTE - 200 * MIN, CORTE)
        await totales(c, pata, CORTE - 9 * HORA, CORTE - 3 * MIN)
        for tabla in ("realtime", "agg"):
            await quita(c, pata, CORTE - 125 * MIN, CORTE, ("combined", "binance"), tabla=tabla)
            await quita(c, pata, CORTE - 60 * MIN, CORTE - 59 * MIN, tabla=tabla)
        for grupo in (["8h"], ["3h", "8h"], ["1h", "4h", "8h"]):
            v = (await pide(c, pata, grupo))["8h"]
            assert not any(v[s]["complete"] for s in SERIES), (grupo, v)


@PATAS
@pytest.mark.parametrize("parada,viva", [("binance", "bybit"), ("bybit", "binance")])
@pytest.mark.parametrize("minutos", [70, 125, 175])
async def test_con_una_bolsa_parada_la_otra_se_juzga_con_lo_suyo(pata, parada, viva, minutos):
    """Una bolsa lleva parada mas de una hora: no hay total de las dos, ni filas suyas, y la otra sigue. De la otra se sabe todo, y la ventana
    larga lo dice sola o acompanada; de la parada y de la suma, nunca."""
    async with mercado() as c:
        await filas(c, pata, CORTE - 122 * MIN, CORTE)
        await totales(c, pata, CORTE - 9 * HORA, CORTE - 3 * MIN)
        for tabla in ("realtime", "agg"):
            await quita(c, pata, CORTE - minutos * MIN, CORTE, ("combined", parada), tabla=tabla)
        for grupo in (["3h"], ["8h"], ["3h", "8h"], ["1m", "1h", "3h", "4h", "8h"]):
            w = await pide(c, pata, grupo)
            for e in {"3h", "8h"} & set(grupo):
                assert {s: w[e][s]["complete"] for s in SERIES} == {"combined": False, parada: False, viva: True}, (grupo, e, w[e])


@PATAS
@pytest.mark.parametrize("viva,parada", [("binance", "bybit"), ("bybit", "binance")])
async def test_sin_nada_de_las_dos_la_cola_de_la_que_sigue_se_mira_entera(pata, viva, parada):
    """La otra lleva parada mas de lo que se guardan las filas de 5 s: no queda una fila de las dos, y la costura es el ultimo total de la que sigue,
    de hace dos horas. Su cola se lee desde ahi y no solo la ultima hora: un minuto perdido hace hora y media no puede salir entero."""
    async with mercado() as c:
        await filas(c, pata, CORTE - 3 * HORA, CORTE)
        await totales(c, pata, CORTE - 9 * HORA, CORTE - 2 * HORA)
        for tabla in ("realtime", "agg"):
            await quita(c, pata, CORTE - 5 * HORA, CORTE, ("combined", parada), tabla=tabla)
        for perdido in (False, True):
            if perdido:
                await quita(c, pata, CORTE - 90 * MIN, CORTE - 89 * MIN)
            for etiquetas in (A, B, C):
                v = (await pide(c, pata, etiquetas))["8h"]
                assert {s: v[s]["complete"] for s in SERIES} == {"combined": False, parada: False, viva: not perdido}, (perdido, etiquetas, v)


@PATAS
async def test_el_ultimo_total_de_otra_moneda_no_es_el_de_esta(pata):
    """Los totales de esta moneda no salen desde hace dos horas y los de la otra si. Con el de la otra por costura, el minuto que a esta le falta
    hace hora y media no lo miraria nadie."""
    async with mercado() as c:
        for p, hasta in ((pata, CORTE - 2 * HORA), (otra(pata), CORTE)):
            await filas(c, p, CORTE - 3 * HORA, CORTE)
            await totales(c, p, CORTE - 9 * HORA, hasta)
        for perdido in (False, True):
            if perdido:
                for p in (pata, otra(pata)):  # tampoco se oia a la otra: no es un silencio
                    await quita(c, p, CORTE - 90 * MIN, CORTE - 89 * MIN)
            for etiquetas in (A, B, C):
                v = (await pide(c, pata, etiquetas))["8h"]
                assert {v[s]["complete"] for s in SERIES} == {not perdido}, (perdido, etiquetas, v)


@PATAS
@pytest.mark.parametrize("tanda", range(6))
async def test_al_azar_cada_ventana_dice_lo_mismo_sola_que_acompanada(pata, tanda):
    """Historias al azar: hasta donde llegan las filas, desde cuando no hay totales, cubos perdidos de unas series o de todas, minutos cortos
    y sin total, y otra moneda que habla o no. Cada ventana, pedida sola, da la misma respuesta entera que con cualquier compania."""
    azar = random.Random(20261225 + tanda)
    for _ in range(4):
        corte = CORTE + azar.choice([0, 0, 2, 35, 50]) * SEG
        llega, tarde = azar.choice([20, 70, 180, 200, 260, 500]), azar.choice([1, 3, 40, 61, 120, 170, 300])
        async with mercado() as c:
            await filas(c, pata, CORTE - llega * MIN, CORTE + MIN)
            await totales(c, pata, CORTE - 25 * HORA, CORTE - tarde * MIN)
            if azar.random() < 0.6:
                await filas(c, otra(pata), CORTE - llega * MIN, CORTE + MIN)
            for _ in range(azar.randrange(4)):
                t = CORTE - azar.choice([1, 5, 20, 90, llega]) * azar.random() * MIN
                t -= timedelta(seconds=t.second % 5, microseconds=t.microsecond)
                await quita(c, pata, t, t + azar.choice([5, 10, 60, 200]) * SEG, azar.choice([SERIES, SERIES, ("combined", "binance"), ("bybit",)]))
            for _ in range(azar.randrange(3)):  # un rato largo sin una bolsa, o sin las dos; con sus totales o sin ellos
                fin, ini = sorted(azar.sample([0, 0.5, 2, 5, 30, 65, 90, 125, 180, 260, 700, 730], 2))
                quien, tablas = azar.choice([("combined", "binance"), ("combined", "bybit"), ("binance",), SERIES]), azar.choice([["realtime"], ["realtime", "agg"]])
                for tabla in tablas:
                    await quita(c, pata, CORTE - ini * MIN, CORTE - fin * MIN, quien, tabla=tabla)
            for _ in range(azar.randrange(3)):
                m = CORTE - azar.randrange(1, 480) * MIN
                if azar.random() < 0.5:
                    await quita(c, pata, m, m + MIN, tabla="agg")
                else:
                    await c.execute(f"UPDATE {pata[0]}_trades_agg SET covered_seconds=$2 WHERE ts=$1", m, azar.choice([None, 0, 41, 58]))
            solas = {e: (await pide(c, pata, [e], corte))[e] for e in SEGUNDOS}
            for _ in range(5):
                grupo = azar.sample(list(SEGUNDOS), azar.randrange(2, len(SEGUNDOS) + 1))
                juntas = await pide(c, pata, grupo, corte)
                for e in grupo:
                    assert juntas[e] == solas[e], (tanda, llega, tarde, corte, grupo, e)

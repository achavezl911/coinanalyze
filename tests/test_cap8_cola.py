"""CAP-8 (hallazgo 1 de la refutacion) · la cola muda de una moneda, leida despues: que se sabe de ella y que se dice.

El caso: una ventana de 60 s ya cerrada en la que BTC no tiene los cinco ultimos cubos de 5 s y ETH si. Que ETH este ahi prueba que la
conexion vivia, no que BTC callara: eso lo prueba una operacion posterior suya (llegan en orden) o el total del minuto, con sus 60 s y ni
una operacion mas. Cuatro estados que no se pueden decir igual: silencio confirmado, silencio inferido, captura perdida y fila que aun
puede llegar. Con las tablas de verdad, en futuros y en contado, y por las tres series."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sla_base import CONTADO, CORTE, FUTUROS, MIN, SEG, cubo, cubos, mercado, minutos

from app.flujo_ventana import Ventana, juzga
from app.scalp_logic import cvd_matrix, delta_matrix

PATAS = pytest.mark.parametrize("pata", [FUTUROS, CONTADO], ids=["futuros", "contado"])
SERIES = ("combined", "binance", "bybit")
CUBO = 5 * SEG


def otra(pata) -> tuple:
    return pata[0], "ETHUSDT_PERP.A" if pata[0] == "futures" else "ETH", pata[2]


async def quita(c, pata, desde, hasta, series=SERIES) -> None:
    await c.execute(f"DELETE FROM {pata[0]}_trades_realtime WHERE symbol=$1 AND exchange=ANY($2) AND ts>=$3 AND ts<$4", pata[1], list(series), desde, hasta)


async def juicio(c, pata, corte=CORTE, segundos=60) -> dict[str, Ventana]:
    j = await juzga(c, f"{pata[0]}_trades_realtime", pata[1], [segundos], corte, SERIES)
    return {s: j.ventana(segundos, s) for s in SERIES}


async def escena(c, pata, corte=CORTE, mudos=5, habla_otra=True) -> None:
    """Diez minutos de las dos monedas; BTC, sin sus `mudos` ultimos cubos. Ningun total de 1 min: aun no estan, o no se pudieron escribir."""
    await cubos(c, corte - 10 * MIN, corte - mudos * CUBO, 20, 10, pata=pata)
    if habla_otra:
        await cubos(c, corte - 10 * MIN, corte, 1, 1, pata=otra(pata))


def confirmada(v: Ventana) -> bool:
    return v.entera and v.razon is None and v.faltan_s == 0


# ------------------------------------------------------------------------------------------------------------------ silencio inferido
@PATAS
@pytest.mark.parametrize("mudos", [1, 5])
async def test_la_cola_muda_sin_testigo_no_se_da_por_confirmada(pata, mudos):
    async with mercado() as c:
        await escena(c, pata, mudos=mudos)
        dicen = await juicio(c, pata)
        assert not any(confirmada(v) for v in dicen.values()), dicen
        assert {(v.entera, v.razon) for v in dicen.values()} == {(False, "silence_unconfirmed")}  # ni silencio probado ni hueco


@PATAS
async def test_la_cola_muda_del_minuto_en_curso_tampoco(pata):
    """El corte cae a mitad de minuto: su total queda fuera de la lectura, haya salido como haya salido."""
    corte = CORTE + 50 * SEG
    async with mercado() as c:
        await escena(c, pata, corte)
        await minutos(c, CORTE - 10 * MIN, CORTE + MIN, 240, 120, pata=pata)
        dicen = await juicio(c, pata, corte)
        assert {(v.entera, v.razon) for v in dicen.values()} == {(False, "silence_unconfirmed")}, dicen


@PATAS
async def test_la_ventana_que_empieza_a_mitad_del_minuto_mudo_tampoco(pata):
    async with mercado() as c:
        await escena(c, pata)
        assert {(v.entera, v.razon) for v in (await juicio(c, pata, segundos=40)).values()} == {(False, "silence_unconfirmed")}


@PATAS
async def test_con_un_hueco_y_una_cola_inferida_se_dice_el_hueco(pata):
    """Se publica un motivo, el de lo que peor se sabe: a las 15:57Z no se oyo a nadie."""
    async with mercado() as c:
        await escena(c, pata)
        for p in (pata, otra(pata)):
            await quita(c, p, CORTE - 3 * MIN, CORTE - 3 * MIN + CUBO)
        assert {(v.entera, v.razon) for v in (await juicio(c, pata, segundos=300)).values()} == {(False, "internal_gap")}


async def test_las_dos_matrices_publican_el_motivo_y_ninguna_cifra():
    async with mercado() as c:
        for pata in (FUTUROS, CONTADO):
            await escena(c, pata)
        w = (await cvd_matrix(c, FUTUROS[1], CORTE))["windows"]["1m"]
        d, = await delta_matrix(c, FUTUROS[1], [("1m", 60)], CORTE)
    assert (w["spot"], w["futures"], d["spot_delta"], d["fut_delta"]) == (None,) * 4
    assert {w["spot_status"]["reason"], w["futures_status"]["reason"], d["spot_coverage_reason"], d["futures_coverage_reason"]} == {"silence_unconfirmed"}


# ------------------------------------------------------------------------------------------------------------------ silencio confirmado
@PATAS
async def test_con_una_operacion_suya_detras_el_silencio_esta_confirmado(pata):
    async with mercado() as c:
        await escena(c, pata)
        await cubo(c, CORTE - CUBO, 20, 10, pata=pata)
        assert all(confirmada(v) for v in (await juicio(c, pata)).values())


@PATAS
async def test_la_operacion_que_lo_confirma_puede_ser_posterior_al_corte(pata):
    """En una lectura del pasado lo que vino detras ya esta escrito: dice que callaba, y no suma."""
    async with mercado() as c:
        await escena(c, pata)
        await cubos(c, CORTE, CORTE + 2 * CUBO, 1, 1, pata=otra(pata))
        await cubo(c, CORTE + 2 * CUBO, 9000, 1, pata=pata)
        j = await juzga(c, f"{pata[0]}_trades_realtime", pata[1], [60], CORTE, SERIES, sumar=True)
        assert all(confirmada(j.ventana(60, s)) for s in SERIES) and j.sumas[60]["delta"] == 7 * 10


@PATAS
@pytest.mark.parametrize("series", [("binance",), ("bybit",)])
async def test_una_bolsa_sola_detras_del_corte_no_confirma_a_las_dos(pata, series):
    async with mercado() as c:
        await escena(c, pata)
        await cubo(c, CORTE, 20, 10, pata=pata)
        await quita(c, pata, CORTE, CORTE + CUBO, tuple(s for s in SERIES if s not in series))
        assert not any(confirmada(v) for v in (await juicio(c, pata)).values())


@PATAS
async def test_con_el_total_del_minuto_el_silencio_esta_confirmado(pata):
    """60 s oidos y ni una operacion mas que las que suman sus filas: en los cubos que faltan no se opero."""
    async with mercado() as c:
        await escena(c, pata)
        await minutos(c, CORTE - 10 * MIN, CORTE, 240, 120, pata=pata)
        await c.execute(f"UPDATE {pata[0]}_trades_agg SET trade_count = CASE WHEN ts = $1 THEN 14 ELSE 24 END", CORTE - MIN)
        assert all(confirmada(v) for v in (await juicio(c, pata)).values())


# ------------------------------------------------------------------------------------------------------------------ captura perdida
@PATAS
async def test_lo_perdido_nunca_sale_entero(pata):
    async with mercado() as c:
        await escena(c, pata, habla_otra=False)  # no se oyo a nadie
        assert {(v.entera, v.razon) for v in (await juicio(c, pata)).values()} == {(False, "internal_gap")}
    async with mercado() as c:
        await escena(c, pata)
        await minutos(c, CORTE - 10 * MIN, CORTE, 240, 120, pata=pata)
        await c.execute(f"UPDATE {pata[0]}_trades_agg SET trade_count=14,covered_seconds=35 WHERE ts=$1", CORTE - MIN)  # el total lo dice
        assert {(v.entera, v.razon) for v in (await juicio(c, pata)).values()} == {(False, "agg_minutes_short")}
    async with mercado() as c:
        await escena(c, pata, mudos=0)  # una bolsa si esta y la otra no: de esa no se sabe nada
        await quita(c, pata, CORTE - 5 * CUBO, CORTE, ("combined", "bybit"))
        dicen = await juicio(c, pata)
        assert (dicen["combined"].entera, dicen["bybit"].entera, confirmada(dicen["binance"])) == (False, False, True), dicen


# ------------------------------------------------------------------------------------------------------------------ la fila que aun puede llegar
@PATAS
async def test_en_vivo_lo_que_aun_puede_llegar_no_es_un_hueco(pata):
    """A la hora del corte: el volcado de la fila tiene 30 s. No es silencio ni perdida, y la ventana se sirve."""
    ahora = datetime.now(UTC)
    corte = ahora - timedelta(seconds=ahora.second % 5, microseconds=ahora.microsecond)
    async with mercado() as c:
        await escena(c, pata, corte)
        assert all(v.entera for v in (await juicio(c, pata, corte)).values())


@PATAS
async def test_en_vivo_un_tramo_sin_nadie_con_filas_detras_es_un_hueco_y_no_un_silencio(pata):
    """Dentro de los ultimos 30 s y con operaciones suyas detras: lo que ya esta escrito a los dos lados dice que ahi se perdio algo."""
    ahora = datetime.now(UTC)
    corte = ahora - timedelta(seconds=ahora.second % 5, microseconds=ahora.microsecond)
    async with mercado() as c:
        await escena(c, pata, corte, mudos=0)
        for p in (pata, otra(pata)):
            await quita(c, p, corte - 3 * CUBO, corte - 2 * CUBO)
        assert {(v.entera, v.razon) for v in (await juicio(c, pata, corte)).values()} == {(False, "internal_gap")}

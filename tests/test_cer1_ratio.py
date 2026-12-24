"""CER-1 · los largos y cortos que el proveedor no publica nunca se rellenan con el fichero diario de la bolsa.

A SOL le faltan cada dia uno de cada diez buckets de 5 min. La ingesta los pide 26 h seguidas y el proveedor contesta con los de los lados y sin
ellos; a los 5 minutos se archivaban (source_response_absence) y ya nada los miraba, aunque el fichero diario de Binance los trae."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from l62_apoyo import BTC, SOL, corre, fila, foto
from prov1_apoyo import (
    M1,
    M5,
    H,
    cuentas,
    fichero_metrics,
    fichero_ops,
    inicio,
    lc,
    mudo,
    publico,
    siembra_testigo,
    vela,
    velas,
)
from test_prov1_publico import bolsa, conn, falta  # noqa: F401 -- las fixtures

import app.data_gaps as G
import scripts.recupera_huecos as R

AHORA = datetime(2026, 12, 20, 12, 30, tzinfo=UTC)
T = datetime(2026, 12, 19, 3, tzinfo=UTC)  # ayer: su fichero ya puede estar, y al hueco le quedan siete dias de plazo
METRICS, AGG = "publico.metrics@data.binance.vision", "publico.aggTrades@data.binance.vision"


async def archivada(c, t, n: int = 1, **k) -> int:
    """La fila como la deja la ingesta: archivada con la prueba de que la respuesta cubria el tramo y no lo traia."""
    k.setdefault("feed", "long_short_ratio")
    gid = await falta(c, t, n, **k)
    paso = M1 if k["feed"] == "ohlcv_1min" else M5
    assert await G.archive_source_response_absence(
        c, feed=k["feed"], exchange="binance", market="perpetual", symbol=k.get("symbol", BTC), granularity="1min" if paso == M1 else "5min",
        window_start=t, window_end=t + n * paso, response_first_bucket=t - paso, response_last_bucket=t + n * paso,
        window_returned_rows=0, response_returned_rows=260, proof_source="historical_ingest_response_cadence_v2") == 1
    return gid


async def intentos(c, gid: int) -> tuple[int, str]:
    x = json.loads((await fila(c, gid))["recovery_metadata"]).get("fichero_publico") or {}
    return x.get("intentos", 0), x.get("motivo", "")


async def test_lo_archivado_entra_en_cuanto_esta_su_fichero(conn, bolsa) -> None:  # noqa: F811
    bolsa.pon(fichero_metrics("SOLUSDT", T.date()))
    await siembra_testigo(conn, T.date(), symbol=SOL)
    ids = [await archivada(conn, T + i * 20 * M5, symbol=SOL) for i in range(3)]
    r = await corre(conn, mudo(), AHORA, publico=publico(), permitidos=(BTC, SOL))
    assert await cuentas(conn, SOL) == {T + i * 20 * M5: lc(T + i * 20 * M5) for i in range(3)}
    assert r[f"rellenados:long_short_ratio:{METRICS}"] == 3 and len(bolsa.pedidas) == 2  # el dia entero, con dos peticiones
    for gid in ids:
        f = await fila(conn, gid)
        meta = json.loads(f["recovery_metadata"])
        assert (f["status"], f["recovered_by"]) == ("recovered", METRICS)
        assert meta["previous"]["status"] == "unrecoverable" and meta["previous"]["recovery_metadata"]["method"] == "source_response_absence"
    antes = await foto(conn, "data_gap", "long_short_ratio")
    await corre(conn, mudo(), AHORA + H, publico=publico(), permitidos=(BTC, SOL))
    assert await foto(conn, "data_gap", "long_short_ratio") == antes and len(bolsa.pedidas) == 2  # otra corrida no pide ni escribe nada


@pytest.mark.parametrize(("t", "pide"), [
    (datetime(2026, 12, 19, 23, 55, tzinfo=UTC), True), (datetime(2026, 12, 20, 0, 0, tzinfo=UTC), False),
    (AHORA - R.RETENCION_CAPTURA - M5, False), (AHORA - R.RETENCION_CAPTURA, True)])
async def test_solo_de_un_dia_cerrado_y_dentro_de_lo_que_se_mira(conn, bolsa, t, pide) -> None:  # noqa: F811
    await archivada(conn, t)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert len(bolsa.pedidas) == (1 if pide else 0) and not any("cuentas" in x for x in bolsa.pedidas)


async def test_si_aun_no_ha_salido_se_espera_y_no_se_gasta_un_intento(conn, bolsa) -> None:  # noqa: F811
    gid = await archivada(conn, T)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await intentos(conn, gid) == (0, "") and (await fila(conn, gid))["status"] == "unrecoverable"
    bolsa.pon(fichero_metrics("BTCUSDT", T.date()))
    await siembra_testigo(conn, T.date())
    await corre(conn, mudo(), AHORA + H / 2, publico=publico())
    assert await cuentas(conn) == {T: lc(T)}


@pytest.mark.parametrize(("averia", "dice"), [
    ("tampoco", "el fichero de ese dia tampoco trae esas lecturas"), ("suma", "su sha256 no es el de su .CHECKSUM"),
    ("hora", "su hora no es la nuestra"), ("testigo", "solo 0 lecturas nuestras"), ("no_sale", "sin publicar")])
async def test_tres_veces_y_se_queda_archivada_con_el_motivo(conn, bolsa, averia, dice) -> None:  # noqa: F811
    """El interruptor de la insistencia: tres intentos separados seis horas, y nada mas. Nunca se usa la API."""
    ahora = AHORA + timedelta(days=4)  # el fichero que no ha salido cuenta desde el cuarto dia
    gid = await archivada(conn, T)
    prueba = json.loads((await fila(conn, gid))["recovery_metadata"])
    if averia != "no_sale":
        ruta = bolsa.pon(fichero_metrics("BTCUSDT", T.date(), nulas={T} if averia == "tampoco" else (), corre=M5 if averia == "hora" else 0 * M5))
        if averia == "suma":
            bolsa.sumas[ruta] = "0" * 64
    if averia != "testigo":
        await siembra_testigo(conn, T.date())
    malos: dict = {}
    for i in range(6):
        cuando = ahora + i * R.ESPERA_MALO
        for media in (timedelta(0), H / 2):  # la corrida de media hora despues no lo vuelve a bajar
            await corre(conn, mudo(), cuando + media, publico=publico(malos=malos))
        n, motivo = await intentos(conn, gid)
        assert n == min(i + 1, G.INTENTOS_FICHERO) and dice in motivo
    assert len(bolsa.pedidas) == 3 * (1 if averia == "no_sale" else 2) and not any("cuentas" in x for x in bolsa.pedidas)
    f = await fila(conn, gid)
    meta = json.loads(f["recovery_metadata"])
    assert f["status"] == "unrecoverable" and {k: v for k, v in meta.items() if k != "fichero_publico"} == prueba  # la prueba de antes sigue entera
    assert await cuentas(conn) == {}


async def test_un_corte_de_red_o_un_freno_no_gastan_intento(conn, bolsa) -> None:  # noqa: F811
    gid = await archivada(conn, T)
    for codigo in (500, 429):
        bolsa.codigos["metrics"] = codigo
        await corre(conn, mudo(), AHORA, publico=publico())
    ruta = bolsa.pon(fichero_metrics("BTCUSDT", T.date()))
    bolsa.codigos.clear()
    bolsa.cortados.add(ruta)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await intentos(conn, gid) == (0, "")


async def test_lo_abierto_va_primero_y_lo_archivado_no_gasta_el_presupuesto(conn, bolsa) -> None:  # noqa: F811
    """Treinta dias de archivadas: diez ficheros por corrida, lo mas nuevo primero; el resto, en las siguientes. La red no queda parada,
    que es lo que retrasa el cierre diario de huecos."""
    viejo = AHORA - 160 * H
    await falta(conn, viejo, 1, feed="long_short_ratio")
    for d in range(1, 31):
        await archivada(conn, T - timedelta(days=d))
    bolsa.codigos["/cuentas"] = 500
    pub = publico()
    await corre(conn, mudo(), AHORA, publico=pub)
    dias = [x.split("metrics-")[1][:10] for x in bolsa.pedidas if "metrics" in x]
    assert dias[0] == str(viejo.date()) and dias[1:] == [str((T - timedelta(days=d)).date()) for d in range(1, 11)]
    assert not pub.red.parada


async def test_la_vela_archivada_tambien_sale_de_su_fichero(conn, bolsa) -> None:  # noqa: F811
    bolsa.pon(fichero_ops("BTCUSDT", T.date()))
    gid = await archivada(conn, T, 2, feed="ohlcv_1min")
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {T: vela(T), T + M1: vela(T + M1)} and (await fila(conn, gid))["recovered_by"] == AGG


async def test_la_vela_archivada_no_gasta_intento_hasta_que_su_fichero_ya_no_va_a_salir(conn, bolsa) -> None:  # noqa: F811
    gid = await archivada(conn, T, 2, feed="ohlcv_1min")
    for espera, van in ((timedelta(0), (0, "")), (timedelta(days=2), (0, "")), (timedelta(days=4), (1, "sin publicar"))):
        await corre(conn, mudo(), AHORA + espera, publico=publico())
        n, motivo = await intentos(conn, gid)
        assert (n, "sin publicar" if "sin publicar" in motivo else motivo) == van


async def test_lo_abierto_sigue_esperando_su_cuarto_de_plazo(conn, bolsa) -> None:  # noqa: F811
    """La fila que el proveedor aun puede dar no se adelanta porque la de al lado este archivada."""
    bolsa.pon(fichero_metrics("BTCUSDT", T.date()))
    await siembra_testigo(conn, T.date())
    abierta = await falta(conn, T + 10 * M5, 1, feed="long_short_ratio")
    await archivada(conn, T)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await cuentas(conn) == {T: lc(T)} and (await fila(conn, abierta))["status"] == "unresolved"


async def test_la_misma_ausencia_en_dos_filas(conn, bolsa) -> None:  # noqa: F811
    """Dos detectores apuntan el mismo bucket: una archivada y otra abierta. Con el proveedor ya contestado, entra y se cierran las dos."""
    bolsa.pon(fichero_metrics("BTCUSDT", T.date()))
    await siembra_testigo(conn, T.date())
    una = await archivada(conn, T)
    otra = await falta(conn, T, 1, feed="long_short_ratio", fuente="otro")
    await corre(conn, mudo(), AHORA, publico=publico())
    assert [(await fila(conn, g))["status"] for g in (una, otra)] == ["recovered"] * 2 and await cuentas(conn) == {T: lc(T)}


def test_el_dia_de_la_ausencia_es_el_utc() -> None:
    assert inicio(T.date()) <= T < inicio(T.date()) + timedelta(days=1)

"""OPE1-N3 · de que cubos del agregado se sabe algo: los que la ingesta pidio en alguna de sus pasadas. Un hueco de Binance que empieza
antes no se cierra ni con un importe ni como «sin eventos»: sigue abierto y va a la cuenta `sin_preguntar`.

El archivador de verdad sobre Postgres. Las pasadas de la ingesta son las filas de metrics_snapshot (ts = la hora en que escribio)."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
import test_l76a_archivo as A
from l76a_base import esquema, nombre  # noqa: F401 -- las fixtures
from test_l76a_archivo import _instante_de_la_prueba  # noqa: F401

from app.ingest import LIQUIDATION_HISTORY_LOOKBACK_HOURS

HORA, MIN = timedelta(hours=1), timedelta(minutes=1)
VENTANA = LIQUIDATION_HISTORY_LOOKBACK_HOURS * HORA
SEG = timedelta(seconds=1)


async def _hueco(c, horas: float, *pasadas, usd: float = 700.0, venue: str = "binance") -> tuple[str, dict, dict]:
    """Un hueco de `horas` con `usd` a mitad, las pasadas de la ingesta que se digan, y el veredicto del archivador. Las pasadas, contadas desde el principio del hueco."""
    ini = A.VIEJO
    fin = ini + horas * HORA
    await c.execute("CREATE TABLE IF NOT EXISTS liq_resto PARTITION OF liquidations_realtime DEFAULT")
    await c.execute("CREATE TEMP TABLE metrics_snapshot (LIKE metrics_snapshot INCLUDING ALL)")  # el esquema de la prueba no la trae
    for t in (ini - 4 * MIN, fin + 3 * MIN):
        await A.evento(c, t, venue=venue)
    await A.cubo(c, ini - 5 * MIN)
    await A.cubo(c, fin.replace(minute=0, second=0) + 65 * MIN)
    if usd:
        await A.cubo(c, ini + int(horas / 2) * HORA, usd)
    for t in (ini + p for p in pasadas):
        for s in (A.BTC, A.ETH):  # una fila por moneda y pasada
            await c.execute("INSERT INTO metrics_snapshot(ts, symbol, whale_label, regime_label, price_dir_1h) VALUES ($1, $2, 'x', 'y', 0)", t, s)
    await A.certifica(c, A.AHORA)
    n = await A.hueco_liq(c, ini=ini, fin=fin, venue=venue)
    estado = await A.pasada(c, A.Fuente())
    f = await c.fetchrow("SELECT status, recovery_metadata FROM data_gap WHERE id = $1", n)
    return f["status"], json.loads(f["recovery_metadata"] or "{}"), estado


def cada(desde, hasta, paso=5 * MIN):
    return [desde + i * paso for i in range(int((hasta - desde) / paso) + 1)]


@pytest.mark.parametrize("usd", [700.0, 0])
@pytest.mark.parametrize("horas,cierra", [(74, True), (74 + 1 / 3600, False)])
async def test_sin_pasadas_guardadas_manda_lo_que_dura(esquema, horas, cierra, usd):  # noqa: F811
    status, m, estado = await _hueco(esquema[1], horas, usd=usd)
    assert status == ("unrecoverable" if cierra else "unresolved") and estado.get("sin_preguntar", 0) == (0 if cierra else 1)
    assert not cierra or m["agregado_usd"] == usd


async def test_cien_horas_sin_oir_sucesos_y_la_ingesta_en_marcha_se_cierran_con_su_importe(esquema):  # noqa: F811
    """Solo callo la captura de sucesos: el agregado se pidio cada cinco minutos y el importe es el de todo el hueco."""
    status, m, estado = await _hueco(esquema[1], 100, *cada(-HORA, 101 * HORA, HORA))
    assert (status, m["agregado_usd"]) == ("unrecoverable", 700.0) and "sin_preguntar" not in estado


@pytest.mark.parametrize("vuelve,cierra", [(VENTANA, True), (VENTANA + SEG, False)])
async def test_un_hueco_corto_con_la_ingesta_parada_mas_tiempo(esquema, vuelve, cierra):  # noqa: F811
    """La captura volvio a las 50 h y la ingesta mas tarde: su primera pregunta ya no llega al principio del hueco por un segundo."""
    status, _, estado = await _hueco(esquema[1], 50, -5 * MIN, vuelve, vuelve + 5 * MIN)
    assert status == ("unrecoverable" if cierra else "unresolved") and estado.get("sin_preguntar", 0) == (0 if cierra else 1)


async def test_una_pasada_en_medio_del_apagon_parte_la_cuenta(esquema):  # noqa: F811
    """Parada 100 h, pero a las 40 h corrio una vez: entre pasada y pasada no hay mas de 74 h, y nada queda sin preguntar."""
    status, *_ = await _hueco(esquema[1], 100, -5 * MIN, 40 * HORA, 100 * HORA + MIN)
    assert status == "unrecoverable"


async def test_la_parada_larga_de_antes_del_hueco_no_cuenta(esquema):  # noqa: F811
    """La ingesta estuvo parada cuatro dias y volvio una hora antes: lo del hueco lo pregunto entero."""
    status, *_ = await _hueco(esquema[1], 10, -97 * HORA, *cada(-HORA, 11 * HORA, HORA))
    assert status == "unrecoverable"


async def test_el_de_otra_bolsa_se_cierra_como_siempre_sin_importe(esquema):  # noqa: F811
    status, m, estado = await _hueco(esquema[1], 100, venue="bybit")
    assert status == "unrecoverable" and "agregado_usd" not in m and "sin_preguntar" not in estado

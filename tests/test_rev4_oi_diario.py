"""REV-4 · N4: el dia de interes abierto cuenta y cierra solo con las muestras en punto de su rejilla de 5 min, y la reposicion no da por
entero al que no lo esta. El caso de la revision externa, en test_rev_30. La base y la siembra, las de test_repone_oi_pg."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
import test_repone_oi_pg as pg
from l76a_base import nombre  # noqa: F401 - la fixture del esquema, uno por fichero
from repara_diario_siembra import BTC
from test_l25_k67_postgres import SIMBOLO, banco, dia  # noqa: F401
from test_repone_oi_pg import CINCO, TABLAS, c  # noqa: F401

from app import daily_agg as d

r = pg.r
DIA, SESION = datetime(2026, 11, 17, tzinfo=UTC), date(2026, 11, 17)      # la sesion, de 16-11 14:30Z a 17-11 14:30Z
MEDIODIA, MIN = DIA + timedelta(hours=12), timedelta(minutes=1)


async def _suelta(c, tabla: str, ts: datetime, valor: float = 9e9, symbol: str = BTC) -> None:  # noqa: F811
    await c.execute(f"INSERT INTO {tabla}(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) VALUES($1,$2,'5min',$3,$3,$3,$3)", ts, symbol, valor)


async def _como_antes(c, tabla: str, fuente: str) -> None:  # noqa: F811
    """El resumen del dia y el de la sesion como los dejaba el programa de antes: contando todas las filas."""
    await c.execute(f"""UPDATE open_interest_daily x SET oi_high = 9e9, oi_close = 9e9,
        samples = (SELECT count(*) FROM {tabla} WHERE (ts AT TIME ZONE 'UTC')::date = x.day) WHERE source = $1 AND day = $2""", fuente, SESION)
    if tabla == "open_interest":
        await c.execute("UPDATE daily_session_agg SET oi_5m_samples = 288, oi_high = 9e9 WHERE session_date = $1", SESION)


def _sin_reloj(f) -> dict:
    return {k: v for k, v in f.items() if k != "built_at"}


# ------------------------------------------------------------------------------------------------- el resumen
@pytest.mark.parametrize("corrida", [timedelta(seconds=1), MIN, CINCO - timedelta(seconds=1)])
async def test_n4_la_de_a_deshora_ni_cuenta_ni_abre_ni_cierra(c, corrida):  # noqa: F811
    await pg._planta(c, desde=MEDIODIA, hasta=MEDIODIA + CINCO)
    clave = f"{BTC}/coinalyze/{SESION}"
    antes = _sin_reloj(await pg._dia(c, clave))
    assert antes["samples"] == 287
    for ts in (DIA + corrida, MEDIODIA + corrida, DIA + 287 * CINCO + corrida):
        await _suelta(c, "open_interest", ts)
        await d.rollup_open_interest_daily(c)
        assert _sin_reloj(await pg._dia(c, clave)) == antes


async def test_n4_un_dia_solo_con_muestras_a_deshora_no_tiene_resumen(c):  # noqa: F811
    await _suelta(c, "oi_bybit", MEDIODIA + MIN)
    assert await d.rollup_open_interest_daily(c) == 0 and not await c.fetchval("SELECT count(*) FROM open_interest_daily")


async def test_n4_con_el_dia_entero_una_de_mas_no_para_la_pasada(c):  # noqa: F811
    """289 de 288 no cabe en el CHECK de la fila: una sola muestra a deshora tiraba la transaccion entera de `daily`, cada hora."""
    await pg._planta(c, desde=MEDIODIA, hasta=MEDIODIA)
    antes = await pg._foto(c)
    await _suelta(c, "oi_bybit", MEDIODIA + MIN)
    await d.rollup_open_interest_daily(c)
    assert (await pg._foto(c))["open_interest_daily"] == antes["open_interest_daily"]


# ------------------------------------------------------------------------------------------------- la reposicion
@pytest.mark.parametrize("faltan", [1, 2])
@pytest.mark.parametrize("cual", [0, 1])
async def test_n4_el_dia_que_parecia_entero_se_repone_y_se_deshace(c, faltan, cual):  # noqa: F811
    tabla, fuente = TABLAS[cual], ("coinalyze", "bybit")[cual]
    barras = [b for b in await pg._planta(c, desde=MEDIODIA, hasta=MEDIODIA + faltan * CINCO) if b.tabla == tabla]
    for i in range(faltan):
        await _suelta(c, tabla, MEDIODIA + timedelta(hours=1, minutes=i + 1))
    await _como_antes(c, tabla, fuente)
    clave = f"{BTC}/{fuente}/{SESION}"
    antes = await pg._foto(c)
    assert (await pg._dia(c, clave))["samples"] == 288
    assert await pg._repone(c, barras[:1]) == 0                        # una sola: con dos huecos, el dia aun no esta entero
    hecho = await pg._dia(c, clave)
    assert hecho["samples"] == 289 - faltan and hecho["oi_high"] < 9e9 and hecho["oi_close"] < 9e9
    if cual == 0:
        s = await pg._sesion(c, SESION)
        assert s["oi_5m_samples"] == 289 - faltan and s["oi_high"] < 9e9
    assert await r.deshace(c, 1, escribe=True) == 0
    assert await pg._foto(c) == antes


@pytest.mark.parametrize("a_deshora", [False, True])
async def test_n4_el_medido_entero_y_a_medio_purgar_sigue_siendolo(c, a_deshora):  # noqa: F811
    """Con el principio del dia ya podado las filas no llegan a su cuenta: el resumen es de cuando estaban todas."""
    await pg._planta(c, desde=MEDIODIA, hasta=MEDIODIA)
    f = await c.fetchrow("DELETE FROM oi_bybit WHERE ts = $1 RETURNING *", MEDIODIA)
    await c.execute("DELETE FROM oi_bybit WHERE ts < $1", DIA + 2 * CINCO)
    if a_deshora:
        await _suelta(c, "oi_bybit", MEDIODIA + MIN)
    antes = await pg._foto(c)
    with pytest.raises(r.Para, match="se midieron enteros"):
        await pg._repone(c, [r.Barra(0, "oi_bybit", BTC, MEDIODIA, tuple(f[k] for k in r.CAMPOS), "publico", "a" * 64)])
    assert await pg._foto(c) == antes


async def test_n4_k67_recalcula_con_la_misma_regla(banco):  # noqa: F811
    await banco.siembra(1, 287)
    await _suelta(banco.conn, "open_interest", dia(1) + MIN, symbol=SIMBOLO)
    await d.rollup_open_interest_daily(banco.conn)
    rc, dice = banco.corre()
    assert rc == 0, dice

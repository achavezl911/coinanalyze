"""AUS1-N6 · de una sesion cuya cuenta de minutos no se guardo no se sabe si le falta alguno, y la lectura lo dice."""

from __future__ import annotations

import pytest
import test_l35_diario_mascara as l35
from test_lr5_diario import leidas  # noqa: F401 -- fixture: una foto cualquiera
from test_lr7_lectura_90 import aviso, lee, sesion, siembra

from app import metrics


@pytest.mark.parametrize("columna", ["spot_2v_minutes", "futures_ohlcv_minutes"])
@pytest.mark.parametrize("atras,dicho", [(90, True), (91, False)])
async def test_una_sesion_sin_cuenta_de_minutos_se_dice_en_la_lectura(leidas, columna, atras, dicho) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        entera = await lee(c)
        assert "no se guardó" not in aviso(entera)
        # sin la marca de cobertura la tabla admite la cuenta a NULL: es la forma de las filas de antes de guardarla
        await c.execute(f"UPDATE daily_session_agg SET session_coverage_version=NULL, {columna}=NULL WHERE session_date=$1", sesion(atras))
        metrics._BUSCADO.clear()
        r = await lee(c)
        assert (f"De 1 de las 91 sesiones no se guardó cuántos minutos tuvieron (la última, la {sesion(atras)})" in aviso(r)) is dicho
        assert r["score"] == entera["score"] and r["evidence"] == entera["evidence"], "la cifra no cambia: solo se dice"


@pytest.mark.parametrize("columna", ["spot_2v_minutes", "futures_ohlcv_minutes"])
async def test_con_cuenta_de_cero_minutos_no_es_que_falte_la_cuenta(leidas, columna) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        await c.execute(f"UPDATE daily_session_agg SET {columna}=0 WHERE session_date=$1", sesion(40))
        r = aviso(await lee(c))
        assert "no se guardó" not in r and "Cobertura: a 1 de las 91 sesiones" in r, r


async def test_se_nombra_la_ultima_y_la_que_no_cuenta_solo_va_en_su_lista(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        pon = "UPDATE daily_session_agg SET session_coverage_version=NULL, spot_2v_minutes=NULL{} WHERE session_date=$1"
        for atras in (60, 20):
            await c.execute(pon.format(""), sesion(atras))
        await c.execute(pon.format(", cvd_spot_usd=NULL"), sesion(10))
        r = aviso(await lee(c))
        assert f"De 2 de las 91 sesiones no se guardó cuántos minutos tuvieron (la última, la {sesion(20)})" in r, r
        assert f"No cuentan y van sin dato 1 ({sesion(10)})" in r, r

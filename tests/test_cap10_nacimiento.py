"""CAP-10 · g: los minutos esperados cuentan desde que la serie nacio y no desde el corte de la poda. Con PostgreSQL de verdad."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from cap9_util import Base
from test_cap9_lecturas import DOS, _cob, _corte, _siembra

M = timedelta(minutes=1)


@pytest.mark.parametrize(("modulo", "tabla", "clave", "venue"), DOS, ids=["libro", "orderflow"])
async def test_g_la_serie_que_nacio_ayer_se_cuenta_desde_ayer(modulo, tabla, clave, venue):
    """En la base, «10 de 70»: el corte de la poda, que esta dias antes de su primer minuto."""
    async with Base() as base:
        nace = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(days=1)
        await _siembra(base.conn, tabla, venue, nace, 10)
        v, dicho = await _cob(modulo, base.conn, venue, nace - 60 * M, nace + 10 * M)
        assert (v["minutos_esperados"], v["completos"]) == (10, 10)
        assert dicho == nace.isoformat().replace("+00:00", "Z") or datetime.fromisoformat(dicho) == nace
        for antes, esperados in ((1, 10), (0, 10), (-1, 9), (-10, 0)):  # el borde, a cada lado
            if antes > -10:
                assert (await _cob(modulo, base.conn, venue, nace - antes * M, nace + 10 * M))[0]["minutos_esperados"] == esperados
        await base.conn.execute(f"DELETE FROM {tabla} WHERE ts = $1", nace + 3 * M)  # el que falta despues de nacer se sigue viendo
        assert (await _cob(modulo, base.conn, venue, nace - 60 * M, nace + 10 * M))[0]["minutos_esperados"] == 10


@pytest.mark.parametrize(("modulo", "tabla", "clave", "venue"), DOS, ids=["libro", "orderflow"])
async def test_g_un_hueco_anterior_prueba_que_ya_se_seguia(modulo, tabla, clave, venue):
    """La serie que arranco sin oir nada: el hueco declarado esta antes de su primera fila, y esos minutos si se esperaban."""
    async with Base() as base:
        nace = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(days=1)
        await _siembra(base.conn, tabla, venue, nace, 10)
        await base.conn.execute(
            """INSERT INTO data_gap(feed, feed_class, detection_source, exchange, market, symbol, granularity, start_ts, end_ts, detection_reason,
                                    evidence_type, status)
               VALUES ($1, 'event_stream', 'x', $2, 'futures', 'BTC', 'event', $3, $4, 'x', 'disconnect', 'unresolved')""",
            tabla.split("_")[0], venue, nace - 5 * M, nace)
        assert (await _cob(modulo, base.conn, venue, nace - 60 * M, nace + 10 * M))[0]["minutos_esperados"] == 15


@pytest.mark.parametrize(("modulo", "tabla", "clave", "venue"), DOS, ids=["libro", "orderflow"])
async def test_g_control_la_que_no_tiene_ni_una_fila_se_espera_entera(modulo, tabla, clave, venue):
    """Sin un solo minuto no se sabe cuando nacio: no se da por no esperada."""
    async with Base() as base:
        corte = _corte(modulo, clave)
        v, _ = await _cob(modulo, base.conn, venue, corte + 60 * M, corte + 70 * M)
        assert (v["minutos_esperados"], v["completos"]) == (10, 0)


@pytest.mark.parametrize(("modulo", "tabla", "clave", "venue"), DOS, ids=["libro", "orderflow"])
async def test_g_cada_bolsa_cuenta_desde_su_propio_primer_minuto(modulo, tabla, clave, venue):
    """Dos series de la misma respuesta: la que nacio 30 min despues no debe los minutos de la otra, ni la otra los pierde."""
    async with Base() as base:
        nace, otra = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(days=1), "okx_spot"
        assert otra != venue
        await _siembra(base.conn, tabla, venue, nace, 40)
        await _siembra(base.conn, tabla, otra, nace + 30 * M, 10)
        r = await modulo.cobertura(base.conn, symbol="BTC", desde=(nace - 60 * M).isoformat(), hasta=(nace + 40 * M).isoformat(),
                                   venues=f"{venue},{otra}")
        assert {v["venue"]: (v["minutos_esperados"], v["completos"]) for v in r["venues"]} == {venue: (40, 40), otra: (10, 10)}
        assert datetime.fromisoformat(r["completos_desde"]) == nace  # la de la mas antigua

"""SL-A punto 2 (Z3-27): el cubo de 5 s cuyo ultimo evento pasa del corte no entra, ni en el flujo ni en la cobertura.

El corte cae 2 s despues de abrir el ultimo cubo: ese cubo tiene `ts` <= corte y puede llevar operaciones de antes o de
despues. Lo dice `last_event_ms`.
"""

from __future__ import annotations

import pytest
from sla_base import CORTE, MIN, SEG, S, cubo, cubos, mercado, ms

from app.scalp_logic import (
    _gap_and_baseline,
    _realtime_flow,
    delta_matrix,
    max_internal_gap,
    scalp_absorption,
    scalp_context,
)

ABIERTO = CORTE
C = CORTE + 2 * SEG
MINUTO = [("1m", 60)]
# de C-60 s a C: los cubos que abren de 15:59:05 a 15:59:55
LIMPIO = 11 * (20 - 10)


async def _lecturas(c) -> dict[str, float | None]:
    contexto = await scalp_context(c, S, as_of=C)
    fila, = await delta_matrix(c, S, MINUTO, as_of=C)
    minuto = next(v for v in await scalp_absorption(c, S, as_of=C) if v["window"] == "1m")
    return {"contexto": contexto["fut_delta_1m"], "matriz": fila["fut_delta"], "absorcion": minuto["fut_delta"]}


@pytest.mark.parametrize(("evento", "entra"), [
    pytest.param(-1, True, id="1ms-antes"), pytest.param(0, True, id="en-el-corte"), pytest.param(1, False, id="1ms-despues"),
])
async def test_borde_exacto_en_los_tres_lectores(evento, entra):
    async with mercado() as c:
        await cubos(c, CORTE - 10 * MIN, CORTE, 20, 10)
        await cubo(c, ABIERTO, 0, 1000, ms(C) + evento, precio=99)
        esperado = LIMPIO - 1000 if entra else LIMPIO
        assert await _lecturas(c) == {"contexto": esperado, "matriz": esperado, "absorcion": esperado}
        minuto = next(v for v in await scalp_absorption(c, S, as_of=C) if v["window"] == "1m")
        assert minuto["price_move_pct"] == (-1 if entra else 0)  # el precio sigue la misma regla que el flujo
        assert minuto["coverage"]["buckets"] == (12 if entra else 11)


@pytest.mark.parametrize(("evento", "entra"), [
    pytest.param(-1, True, id="1ms-antes"), pytest.param(0, True, id="en-el-corte"), pytest.param(1, False, id="1ms-despues"),
])
async def test_borde_exacto_en_la_cobertura(evento, entra):
    """El feed callo 40 s antes del corte. El cubo de despues no puede probar que la ventana llega hasta el corte."""
    async with mercado() as c:
        await cubos(c, CORTE - 10 * MIN, C - 42 * SEG, 20, 10)  # el ultimo abre a las 15:59:15
        await cubo(c, ABIERTO, 0, 1000, ms(C) + evento)
        flujo = await _realtime_flow(c, "futures_trades_realtime", S, 300, C)
        assert flujo["span_ok"] is entra
        assert flujo["end_gap_seconds"] == (2.0 if entra else 47.0)
        peor, _, n = await _gap_and_baseline(c, "futures_trades_realtime", S, "combined", 300, C)
        assert peor == await max_internal_gap(c, "futures_trades_realtime", S, "combined", 300, C) == (45 if entra else 5)
        assert n == (52 if entra else 51)
        # el hueco de 45 s cabe en el umbral medido (3 x p99); lo que falta son los 47 s del final
        assert (flujo["complete"], flujo["coverage_status"]) == ((True, "complete") if entra else (False, "partial"))


async def test_ausente_no_es_cero():
    async with mercado() as c:
        assert await _lecturas(c) == {"contexto": None, "matriz": None, "absorcion": None}
        # solo hay un cubo y es posterior al corte: sigue sin haber dato
        await cubo(c, ABIERTO, 0, 1000, ms(C) + 1)
        assert await _lecturas(c) == {"contexto": None, "matriz": None, "absorcion": None}
        flujo = await _realtime_flow(c, "futures_trades_realtime", S, 60, C)
        assert (flujo["coverage_status"], flujo["source_rows"], flujo["end_gap_seconds"]) == ("unavailable", 0, None)


async def test_tarde_repetido_y_en_desorden():
    async with mercado() as c:
        # en desorden: primero la segunda mitad y luego la primera
        await cubos(c, CORTE - 5 * MIN, CORTE, 20, 10)
        await cubos(c, CORTE - 10 * MIN, CORTE - 5 * MIN, 20, 10)
        limpio = await _lecturas(c)
        assert set(limpio.values()) == {LIMPIO}
        # el cubo abierto se escribe con lo de antes del corte y se reescribe (dos veces) con lo de despues
        await cubo(c, ABIERTO, 7, 0, ms(C) - 500)
        assert set((await _lecturas(c)).values()) == {LIMPIO + 7}
        for _ in range(2):
            await cubo(c, ABIERTO, 7, 1000, ms(C) + 1500)
            assert await _lecturas(c) == limpio


async def test_un_cubo_sin_hora_de_evento_sigue_entrando():
    """last_event_ms = 0 es el valor por omision de la columna (fila anterior a la columna): no dice que sea posterior."""
    async with mercado() as c:
        await cubos(c, CORTE - 10 * MIN, CORTE, 20, 10)
        await c.execute("UPDATE futures_trades_realtime SET last_event_ms = 0")
        assert set((await _lecturas(c)).values()) == {LIMPIO}


async def test_original_z3_27_en_el_corte_redondo():
    async with mercado() as c:
        await cubos(c, CORTE - MIN, CORTE, 20, 10)

        async def leer():
            contexto = await scalp_context(c, S, as_of=CORTE)
            fila, = await delta_matrix(c, S, MINUTO, as_of=CORTE)
            minuto = next(v for v in await scalp_absorption(c, S, as_of=CORTE) if v["window"] == "1m")
            return contexto["fut_delta_1m"], fila["fut_delta"], minuto["fut_delta"]

        assert await leer() == (120, 120, 120)
        await cubo(c, CORTE, 0, 1000)
        assert await leer() == (120, 120, 120)

"""L76A-N8 · un grupo con mas preguntas sueltas de las que caben en los 240 s del cierre diario avanza en cada corrida.

El reloj es el del bucle de asyncio, adelantado a mano: cada peticion cuesta 3,2 s de los suyos y ninguno de verdad. La fuente trae
velas en otra parte del dia y nada cerca de los huecos, que es lo que obliga a preguntar por cada uno (la forma del 2026-12-18)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from l76a_base import ayer, esquema, nombre  # noqa: F401 -- las fixtures

import scripts.recupera_huecos as rh
from app.coinalyze import CoinalyzeError, Historial
from app.data_gaps import record_data_gap

BTC, ETH = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A"
MIN, HORA, DIA = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)


@pytest.fixture
def reloj(monkeypatch):
    """El del bucle y el de la corrida, los dos con el mismo adelanto."""
    async def pon():
        bucle = asyncio.get_running_loop()
        de_verdad, adelanto = bucle.time, [0.0]
        t0 = de_verdad()  # el tiempo real no cuenta: con la maquina cargada las cuentas saldrian distintas
        monkeypatch.setattr(bucle, "time", lambda: t0 + adelanto[0] + (de_verdad() - t0) * 1e-3)
        monkeypatch.setattr(rh, "time", type("T", (), {"monotonic": staticmethod(bucle.time)}))
        return adelanto
    return pon


class Fuente:
    """Velas de 16:00 a 17:00 del dia de los huecos y de las ultimas 23 h; cada peticion adelanta el reloj `cuesta` segundos."""

    def __init__(self, dia, adelanto, cuesta=lambda n: 3.2, falla=lambda n: None):
        self.dia, self.adelanto, self.cuesta, self.falla, self.pedidas = dia, adelanto, cuesta, falla, []

    async def history(self, _endpoint, symbols, *, interval, start_ts, end_ts):
        self.pedidas.append((symbols[0], start_ts))
        self.adelanto[0] += self.cuesta(len(self.pedidas))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        if (exc := self.falla(len(self.pedidas))) is not None:
            raise exc
        vivo, a, b = datetime.now(UTC).timestamp() - 23 * 3600, *((self.dia + h * HORA).timestamp() for h in (16, 17))
        sale = Historial()
        sale[symbols[0]] = [{"t": t} for t in range(-(-start_ts // 60) * 60, end_ts + 1, 60) if t >= vivo or a <= t < b]
        return sale


async def _planta(c, cuantos: int, symbol: str = BTC) -> tuple[datetime, list[int]]:
    """`cuantos` huecos de un minuto de un dia de hace 20: uno si y uno no desde la 01:00, y el ultimo a las 22:00."""
    dia = datetime.fromtimestamp(ayer(), UTC) - 20 * DIA
    inicios = [*(dia + HORA + 2 * i * MIN for i in range(cuantos - 1)), dia + 22 * HORA]
    ids = [await record_data_gap(
        c, feed="ohlcv_1min", feed_class="cadence", exchange="binance", market="perpetual", symbol=symbol, granularity="1min",
        start=t, end=t + MIN, evidence_type="missing_interval",
        detection_reason="r", detection_source="prueba", expected_cadence=MIN) for t in inicios]
    return dia, ids


async def _pasada(c, fuente, previo=None):
    return await rh.archiva_lo_agotado(c, fuente, ahora=datetime.now(UTC), permitidos={BTC, ETH}, previo=previo)


async def _abiertos(c) -> list[int]:
    return [f["id"] for f in await c.fetch("SELECT id FROM data_gap WHERE status='unresolved' ORDER BY id")]


async def test_cien_sueltas_se_cierran_en_dos_corridas_y_el_grupo_de_detras_en_la_primera(esquema, reloj):  # noqa: F811
    _, c = esquema
    adelanto = await reloj()
    dia, ids = await _planta(c, 100)
    _, detras = await _planta(c, 1, ETH)
    f = Fuente(dia, adelanto)
    estado = await _pasada(c, f)
    quedan = await _abiertos(c)
    assert 0 < len(quedan) < 40 and quedan == ids[-len(quedan):], (len(quedan), estado)  # la cola, en orden
    assert estado["cursor"] == quedan[0] - 1 and estado["mirados"] == 101 - len(quedan) and "error" not in estado
    assert rh.toca_archivar(estado, datetime.now(UTC))  # y la corrida de dentro de media hora sigue
    assert detras[0] not in quedan
    f.pedidas.clear()
    estado = await _pasada(c, f, previo=estado)
    assert await _abiertos(c) == [] and estado["cursor"] == 0
    assert len(f.pedidas) == 2 + len(quedan)  # la ancha, el control y solo las que faltaban
    pruebas = await c.fetch("SELECT recovery_metadata->>'method' AS m, recovery_metadata->>'window_returned_rows' AS n, "
                            "recovery_metadata->>'control_returned_rows' AS k FROM data_gap WHERE id = ANY($1)", ids)
    assert {(p["m"], p["n"]) for p in pruebas} == {("provider_horizon_exhausted", "0")} and all(int(p["k"]) > 100 for p in pruebas)


@pytest.mark.parametrize("cuantas, corridas", [(1, 1), (60, 1), (300, 5)])
async def test_cuantas_corridas_hacen_falta(esquema, reloj, cuantas, corridas):  # noqa: F811
    _, c = esquema
    adelanto = await reloj()
    dia, _ = await _planta(c, cuantas)
    estado, n = None, 0
    while n == 0 or estado["cursor"]:
        adelanto[0] += 1800
        estado, n = await _pasada(c, Fuente(dia, adelanto), previo=estado), n + 1
        assert n <= corridas, estado
    assert (await _abiertos(c), n) == ([], corridas)


async def test_la_primera_suelta_que_no_acaba_es_un_error_y_el_cursor_pasa(esquema, reloj):  # noqa: F811
    """Sin ninguna contestada el grupo no avanza: volver a el en cada corrida taparia a los de detras."""
    _, c = esquema
    adelanto = await reloj()
    dia, ids = await _planta(c, 5)
    estado = await _pasada(c, Fuente(dia, adelanto, cuesta=lambda n: 250 if n == 3 else 3.2))
    assert await _abiertos(c) == ids and (estado["cursor"], estado["error"]) == (0, 1)


async def test_una_mala_entre_las_preguntadas_deja_el_grupo_entero_abierto(esquema, reloj):  # noqa: F811
    _, c = esquema
    adelanto = await reloj()
    dia, ids = await _planta(c, 100)
    estado = await _pasada(c, Fuente(dia, adelanto, falla=lambda n: CoinalyzeError("503") if n == 40 else None))
    assert await _abiertos(c) == ids and (estado["cursor"], estado["error"]) == (0, 1)


async def test_un_timeout_del_proveedor_no_es_que_se_acabo_el_tiempo(esquema, reloj):  # noqa: F811
    _, c = esquema
    adelanto = await reloj()
    dia, ids = await _planta(c, 10)
    estado = await _pasada(c, Fuente(dia, adelanto, falla=lambda n: TimeoutError() if n == 6 else None))
    assert await _abiertos(c) == ids and (estado["cursor"], estado["error"]) == (0, 1)

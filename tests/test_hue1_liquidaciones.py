"""HUE-1, decision 2 (L76A-N2): un hueco en que faltan los sucesos y se sabe el importe se cierra diciendolo, y K04 lo vuelve a derivar.

Postgres de verdad y K04 ENTERO. Nuestra captura sorda: 0 eventos dentro y el agregado del proveedor con liquidaciones."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
import test_l76a_archivo as A
from l76a_base import esquema, k04, nombre  # noqa: F401 -- las fixtures
from test_l76a_archivo import (  # noqa: F401
    _instante_de_la_prueba,
    cubo,
    evento,
    hueco_liq,
    liq,
    pasada,
)

import scripts.recupera_huecos as rh
from app import orderflow_lectura as OL

MIN, DIA = timedelta(minutes=1), timedelta(days=1)
PERDIDO = ("unrecoverable", "liquidaciones_sucesos_perdidos")


async def _suma(c, ts, largos: float, cortos: float) -> None:
    await c.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES ($1,$2,'5min',$3,$4)", ts, A.BTC, largos, cortos)


async def _perdido(c, **k) -> int:
    """Dos cubos con liquidaciones, uno de ellos en desorden, y uno de cero; el hueco, cerrado por la pasada del dia."""
    await _suma(c, A.VIEJO + 20 * MIN, 0.1, 1234567.25)
    await _suma(c, A.VIEJO + 5 * MIN, 2000000.5, 0)
    await _suma(c, A.VIEJO + 10 * MIN, 0, 0)
    n = await hueco_liq(c, **k)
    await pasada(c, A.Fuente())
    return n


async def test_se_cierra_con_el_importe_los_cubos_y_los_vecinos(liq, k04):  # noqa: F811
    n = await hueco_liq(liq)
    await liq.execute("DELETE FROM data_gap")
    n = await _perdido(liq)
    f = await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", n)
    assert (f["status"], json.loads(f["recovery_metadata"])["method"]) == PERDIDO
    m = json.loads(f["recovery_metadata"])
    z = "%Y-%m-%dT%H:%MZ"
    assert m["cubos"] == [[f"{A.VIEJO + 5 * MIN:{z}}", 2000000.5, 0], [f"{A.VIEJO + 20 * MIN:{z}}", 0.1, 1234567.25]]
    assert (m["eventos"], m["largos_usd"], m["cortos_usd"], m["agregado_usd"]) == (0, 2000000.6, 1234567.25, 3234567.85)
    assert {k: m[k] for k in ("evento_antes", "evento_despues", "agregado_antes", "agregado_despues")} == {
        "evento_antes": (A.LI - 4 * MIN).isoformat(), "evento_despues": (A.LF + 3 * MIN).isoformat(),
        "agregado_antes": (A.VIEJO - 5 * MIN).isoformat(), "agregado_despues": (A.VIEJO + 40 * MIN).isoformat()}
    assert f["resolution_reason"].startswith("faltan sucesos: el proveedor da 3.234.568 USD en ese tramo (largos 2.000.001 USD, cortos 1.234.567 USD)")
    assert (f["recovered_at"], f["recovered_by"], f["recovery_attempts"]) == (None, None, 1)
    rc, texto = k04()
    assert rc == 0, texto
    antes = await liq.fetch("SELECT * FROM data_gap")
    await pasada(liq, A.Fuente())                                                    # repetida: no la toca
    assert await liq.fetch("SELECT * FROM data_gap") == antes


async def test_lo_que_sirve_la_ruta_lo_dice(liq, monkeypatch):  # noqa: F811
    """La consulta de /api/orderflow/indicadores, sobre un hueco perdido y otro sin resolver: uno dice que falta; el otro, como antes."""
    import inspect
    sql = inspect.getsource(OL).split('"""SELECT exchange, start_ts, end_ts, status,')[1].split('"""')[0]
    sql = "SELECT exchange, start_ts, end_ts, status," + sql
    n = await _perdido(liq)
    await hueco_liq(liq, venue="bybit")
    filas = await liq.fetch(sql, A.BTC, A.VIEJO, A.VIEJO + DIA, 10)
    assert [(f["exchange"], f["status"]) for f in filas] == [("binance", "unrecoverable"), ("bybit", "unresolved")]
    assert filas[0]["evidence_type"] == await liq.fetchval("SELECT resolution_reason FROM data_gap WHERE id=$1", n)
    assert "faltan sucesos: el proveedor da 3.234.568 USD" in filas[0]["evidence_type"] and filas[1]["evidence_type"] == "collector_outage"


@pytest.mark.parametrize(("resta", "cierra"), [(timedelta(0), False), (timedelta(microseconds=1), True)])
async def test_el_borde_de_los_nueve_dias(liq, resta, cierra):  # noqa: F811
    await cubo(liq, A.VIEJO + 10 * MIN, 7)
    n = await hueco_liq(liq)
    estado = await pasada(liq, A.Fuente(), ahora=A.LF + 9 * DIA + resta)
    assert (await A.estados(liq))[n] == (PERDIDO if cierra else A.ABIERTO)
    assert estado["sucesos_perdidos" if cierra else "aun_puede_llegar"] == 1
    assert estado.get("liquidaciones_que_no_concuerdan") == (None if cierra else [n])


@pytest.mark.parametrize(("segundos", "cierra"), [(-1, False), (0, True)])
async def test_el_agregado_certificado_hasta_el_fin_de_su_ultimo_cubo(liq, segundos, cierra):  # noqa: F811
    """El hueco acaba a las :38 y su ultimo cubo a las :40: hasta entonces el importe puede estar a medias."""
    await cubo(liq, A.VIEJO + 35 * MIN, 7)
    n = await hueco_liq(liq)
    await A.certifica(liq, A.VIEJO + 40 * MIN + timedelta(seconds=segundos))
    estado = await pasada(liq, A.Fuente())
    assert (await A.estados(liq))[n] == (PERDIDO if cierra else A.ABIERTO) and estado["sucesos_perdidos" if cierra else "aun_no"] == 1


async def test_de_bybit_no_se_sabe_el_importe_y_sigue_abierto(liq, k04):  # noqa: F811
    """El agregado es de los perpetuos de Binance: decir su importe en un hueco de Bybit seria inventarlo."""
    for d in (-4, 41):
        await evento(liq, A.LI + d * MIN, venue="bybit")
    await cubo(liq, A.VIEJO + 10 * MIN, 9e5)
    n = await hueco_liq(liq, venue="bybit")
    antes = await liq.fetch("SELECT * FROM data_gap")
    estado = await pasada(liq, A.Fuente())
    assert await liq.fetch("SELECT * FROM data_gap") == antes
    assert estado["sin_importe_de_su_bolsa"] == 1 and estado["liquidaciones_que_no_concuerdan"] == [n]
    assert k04()[0] == 1


async def test_un_evento_tirado_por_la_cola_sigue_con_su_regla(liq):  # noqa: F811
    n = await _perdido(liq, evidencia="queue_full")
    assert (await A.estados(liq))[n] == A.ABIERTO


async def _cambia(c, sql: str, *a) -> None:
    await c.execute(sql, *a)


FORMAS = {  # lo que cambia despues de cerrarlo -> si K04 lo sigue sosteniendo
    "nada": (lambda c: _cambia(c, "SELECT 1"), True),
    "un suceso que llega tarde, en el primer instante": (lambda c: evento(c, A.LI), False),
    "y en el ultimo, de otro simbolo": (lambda c: evento(c, A.LF - timedelta(microseconds=1), symbol=A.ETH), False),
    "un suceso en el fin no es de dentro": (lambda c: evento(c, A.LF), True),
    "un suceso de otra bolsa": (lambda c: evento(c, A.LI + MIN, venue="bybit"), True),
    "un cubo cambia de importe": (lambda c: _cambia(c, "UPDATE liquidations SET long_liq=long_liq+0.01 WHERE ts=$1", A.VIEJO + 5 * MIN), False),
    "un cubo cambia de lado": (lambda c: _cambia(
        c, "UPDATE liquidations SET long_liq=short_liq, short_liq=long_liq WHERE ts=$1", A.VIEJO + 5 * MIN), False),
    "un cubo mas": (lambda c: cubo(c, A.VIEJO + 35 * MIN, 1), False),
    "un cubo mas, pegado por fuera": (lambda c: cubo(c, A.VIEJO + 45 * MIN, 1), True),
    "un cubo menos": (lambda c: _cambia(c, "DELETE FROM liquidations WHERE ts=$1", A.VIEJO + 20 * MIN), False),
    "un cubo que se queda en cero": (lambda c: _cambia(c, "UPDATE liquidations SET short_liq=0, long_liq=0 WHERE ts=$1", A.VIEJO + 20 * MIN), False),
    "un cubo de cero mas": (lambda c: cubo(c, A.VIEJO + 25 * MIN, 0), True),
    "la tabla podada a mitad": (lambda c: _cambia(c, "DELETE FROM liquidations WHERE ts < $1", A.VIEJO + 20 * MIN), True),
    "podada entera y los sucesos tambien": (lambda c: _cambia(c, "TRUNCATE liquidations, liquidations_realtime"), True),
    "podada a mitad y lo que queda cambia": (lambda c: _cambia(
        c, f"DELETE FROM liquidations WHERE ts < '{A.VIEJO + 20 * MIN}'; UPDATE liquidations SET short_liq=1 WHERE ts='{A.VIEJO + 20 * MIN}'"), False),
    "la fila miente en la suma": (lambda c: _mete(c, '{"agregado_usd": 5}'), False),
    "la fila miente en los largos": (lambda c: _mete(c, '{"largos_usd": 5}'), False),
    "la fila no trae cubos": (lambda c: _mete(c, '{"cubos": []}'), False),
    "la fila no es del agregado de su bolsa": (lambda c: _mete(c, '{"agregado_de": "bybit"}'), False),
    "la fila es de bybit": (lambda c: _cambia(c, "UPDATE data_gap SET exchange='bybit'"), False),
    "sin la marca del suceso de antes": (lambda c: _mete(c, '{"evento_antes": null}'), False),
    "cerrada a los nueve dias justos": (lambda c: _cambia(c, "UPDATE data_gap SET resolved_at = end_ts + interval '9 days'"), False),
    "cerrada un instante despues": (lambda c: _cambia(c, "UPDATE data_gap SET resolved_at = end_ts + interval '9 days 1 microsecond'"), True),
    "de una cola llena": (lambda c: _cambia(c, "UPDATE data_gap SET evidence_type='queue_full'"), False),
}


async def _mete(c, x: str) -> None:
    await c.execute("UPDATE data_gap SET recovery_metadata = recovery_metadata || $1::jsonb", x)


@pytest.mark.parametrize("forma", FORMAS)
async def test_k04_con_cada_forma(liq, k04, forma):  # noqa: F811
    cambia, vale = FORMAS[forma]
    n = await _perdido(liq)
    assert (await A.estados(liq))[n] == PERDIDO
    await cambia(liq)
    rc, texto = k04()
    assert rc == (0 if vale else 1) and (vale or ": 1 archivados cuya prueba" in texto), texto


@pytest.mark.parametrize(("usd", "dice"), [(0.4, "menos de 1 USD"), (1, "1 USD"), (1234567.6, "1.234.568 USD"), (0, "0 USD")])
def test_un_importe_menor_que_uno_no_se_dice_cero(usd, dice):
    assert rh._usd(usd) == dice

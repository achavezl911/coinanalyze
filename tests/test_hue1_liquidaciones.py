"""HUE-1, decision 2 (L76A-N2): un hueco en que faltan los sucesos y se sabe el importe se cierra diciendolo, y K04 lo vuelve a derivar.

Postgres de verdad y K04 ENTERO. Nuestra captura sorda: 0 eventos dentro y el agregado del proveedor con liquidaciones."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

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
    await _vecinos(liq)
    await pasada(liq, A.Fuente())
    filas = await liq.fetch(sql, A.BTC, A.VIEJO, A.VIEJO + DIA, 10)
    assert filas[1]["status"] == "unrecoverable" and filas[1]["evidence_type"].startswith("sucesos perdidos, importe desconocido")


@pytest.mark.parametrize(("resta", "cierra"), [(timedelta(0), False), (timedelta(microseconds=1), True)])
async def test_el_borde_de_los_nueve_dias(liq, resta, cierra):  # noqa: F811
    await cubo(liq, A.VIEJO + 10 * MIN, 7)
    n = await hueco_liq(liq)
    estado = await pasada(liq, A.Fuente(), ahora=A.LF + 9 * DIA + resta)
    assert (await A.estados(liq))[n] == (PERDIDO if cierra else A.ABIERTO)
    assert estado["sucesos_perdidos" if cierra else "aun_puede_llegar"] == 1
    assert "liquidaciones_que_no_concuerdan" not in estado                             # HUE1-S: la que solo espera, a su cuenta


@pytest.mark.parametrize(("segundos", "cierra"), [(-1, False), (0, True)])
async def test_el_agregado_certificado_hasta_el_fin_de_su_ultimo_cubo(liq, segundos, cierra):  # noqa: F811
    """El hueco acaba a las :38 y su ultimo cubo a las :40: hasta entonces el importe puede estar a medias."""
    await cubo(liq, A.VIEJO + 35 * MIN, 7)
    n = await hueco_liq(liq)
    await A.certifica(liq, A.VIEJO + 40 * MIN + timedelta(seconds=segundos))
    estado = await pasada(liq, A.Fuente())
    assert (await A.estados(liq))[n] == (PERDIDO if cierra else A.ABIERTO) and estado["sucesos_perdidos" if cierra else "aun_no"] == 1


# ------------------------------------------------------------------- HUE1-S: la bolsa que el agregado no cubre
SIN_IMPORTE = ("unrecoverable", "liquidaciones_perdidas_sin_importe")
US = timedelta(microseconds=1)


async def _vecinos(c, venue: str = "bybit", antes: bool = True, despues: bool = True) -> None:
    if antes:
        await evento(c, A.LI - 4 * MIN, venue=venue)
    if despues:
        await evento(c, A.LF + 3 * MIN, venue=venue)


@pytest.mark.parametrize("usd", [9e5, 0, None])
async def test_de_bybit_se_dice_perdido_y_sin_importe(liq, k04, usd):  # noqa: F811
    """El agregado es de los perpetuos de Binance: de un hueco de Bybit no dice un importe, y tampoco un cero, diga lo que diga."""
    await _vecinos(liq)
    if usd is not None:
        await cubo(liq, A.VIEJO + 10 * MIN, usd)
    n = await hueco_liq(liq, venue="bybit")
    estado = await pasada(liq, A.Fuente())
    f = await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", n)
    m = json.loads(f["recovery_metadata"])
    assert (f["status"], m["method"]) == SIN_IMPORTE and estado["perdidas_sin_importe"] == 1 and "sin_eventos" not in estado
    assert set(m) == {"method", "checked_at", "eventos", "evento_antes", "evento_despues"} and m["eventos"] == 0      # ni un USD, ni un 0
    assert (m["evento_antes"], m["evento_despues"]) == ((A.LI - 4 * MIN).isoformat(), (A.LF + 3 * MIN).isoformat())
    assert f["resolution_reason"].startswith("sucesos perdidos, importe desconocido: no se oyo a bybit en ese tramo")
    assert "USD" not in f["resolution_reason"] and (f["recovered_at"], f["recovery_attempts"]) == (None, 1)
    rc, texto = k04()
    assert rc == 0, texto
    antes = await liq.fetch("SELECT * FROM data_gap")
    await pasada(liq, A.Fuente())                                                    # repetida: no la toca
    assert await liq.fetch("SELECT * FROM data_gap") == antes


async def test_la_regla_es_tener_agregado_y_no_llamarse_bybit(liq, monkeypatch):  # noqa: F811
    """Si el agregado fuera de Bybit, la que se queda sin importe es Binance."""
    monkeypatch.setattr(rh, "AGREGADO_DE", "bybit")
    await _vecinos(liq)
    await cubo(liq, A.VIEJO + 10 * MIN, 7)
    a, b = await hueco_liq(liq), await hueco_liq(liq, venue="bybit")
    await pasada(liq, A.Fuente())
    e = await A.estados(liq)
    assert (e[a], e[b]) == (SIN_IMPORTE, PERDIDO)


@pytest.mark.parametrize(("prepara", "evidencia", "tras", "motivo"), [
    pytest.param(lambda c: _vecinos(c), "collector_outage", 9 * DIA, "aun_puede_llegar", id="a los nueve dias justos"),
    pytest.param(lambda c: _vecinos(c), "collector_outage", 9 * DIA + US, None, id="y un instante despues"),
    pytest.param(lambda c: _vecinos(c, antes=False), "collector_outage", 30 * DIA, "sin_tabla_ahi", id="sin ninguno suyo antes"),
    pytest.param(lambda c: _vecinos(c, despues=False), "collector_outage", 30 * DIA, "aun_no", id="sin ninguno suyo despues"),
    pytest.param(lambda c: _vecinos(c), "queue_full", 30 * DIA, "evento_tirado", id="un evento tirado por la cola"),
])
async def test_los_bordes_de_la_bolsa_sin_agregado(liq, k04, prepara, evidencia, tras, motivo):  # noqa: F811
    await prepara(liq)
    n = await hueco_liq(liq, venue="bybit", evidencia=evidencia)
    estado = await pasada(liq, A.Fuente(), ahora=A.LF + tras)
    assert (await A.estados(liq))[n] == (A.ABIERTO if motivo else SIN_IMPORTE)
    assert estado[motivo or "perdidas_sin_importe"] == 1 and "liquidaciones_que_no_concuerdan" not in estado
    assert motivo is None or k04()[0] == 1


@pytest.mark.parametrize(("cambia", "vale"), [
    pytest.param(lambda c: evento(c, A.LI, venue="bybit"), False, id="un suceso suyo que llega tarde, en el primer instante"),
    pytest.param(lambda c: evento(c, A.LF - US, venue="bybit", symbol=A.ETH), False, id="y en el ultimo, de otro simbolo"),
    pytest.param(lambda c: evento(c, A.LF, venue="bybit"), True, id="en el fin no es de dentro"),
    pytest.param(lambda c: evento(c, A.LI + MIN), True, id="uno de binance"),
    pytest.param(lambda c: cubo(c, A.VIEJO + 15 * MIN, 5), True, id="el agregado cambia: no es suyo"),
    pytest.param(lambda c: _cambia(c, "UPDATE data_gap SET exchange='binance'"), False, id="la que tiene agregado no puede usarlo"),
    pytest.param(lambda c: _mete(c, '{"method": "liquidaciones_sin_eventos", "agregado_usd": 0, "agregado_antes": "2020-01-01T00:00:00Z", '
                                    '"agregado_despues": "2040-01-01T00:00:00Z"}'), False, id="el cero de binance no la cierra sin eventos"),
    pytest.param(lambda c: _mete(c, '{"agregado_usd": 0}'), False, id="con un importe, aunque sea cero"),
    pytest.param(lambda c: _mete(c, '{"evento_antes": null}'), False, id="sin la marca de antes"),
    pytest.param(lambda c: _mete(c, '{"eventos": 1}'), False, id="la fila misma dice que hubo uno"),
    pytest.param(lambda c: _cambia(c, "UPDATE data_gap SET resolved_at = end_ts + interval '9 days'"), False, id="cerrada a los nueve dias justos"),
    pytest.param(lambda c: _cambia(c, "TRUNCATE liquidations, liquidations_realtime"), True, id="podadas las tablas"),
])
async def test_k04_deriva_otra_vez_la_prueba_sin_importe(liq, k04, cambia, vale):  # noqa: F811
    await _vecinos(liq)
    n = await hueco_liq(liq, venue="bybit")
    await pasada(liq, A.Fuente())
    assert (await A.estados(liq))[n] == SIN_IMPORTE
    await cambia(liq)
    rc, texto = k04()
    assert rc == (0 if vale else 1) and (vale or ": 1 archivados cuya prueba" in texto), texto


async def _cerrada_mal(c, venue: str = "bybit") -> int:
    """Como las tres de 140: cerrada «sin eventos» con el cero del agregado de Binance."""
    n = await hueco_liq(c, venue=venue)
    prueba = {"eventos": 0, "agregado_usd": 0, "evento_antes": (A.LI - 4 * MIN).isoformat(), "evento_despues": (A.LF + 3 * MIN).isoformat(),
              "agregado_antes": (A.VIEJO - 5 * MIN).isoformat(), "agregado_despues": (A.VIEJO + 40 * MIN).isoformat()}
    assert await rh.DG.archiva_sin_eventos(c, n, json.dumps(prueba)) == "UPDATE 1"
    return n


async def test_la_cerrada_con_el_cero_de_otra_bolsa_se_corrige_sola(liq, k04):  # noqa: F811
    await _vecinos(liq)
    n, suya = await _cerrada_mal(liq), await _cerrada_mal(liq, "binance")
    vieja, de_binance = [await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", x) for x in (n, suya)]
    rc, texto = k04()
    assert rc == 1 and ": 1 archivados cuya prueba" in texto                          # la de bybit, y solo ella
    await pasada(liq, A.Fuente(), ahora=A.LF + 9 * DIA)                               # aun no se puede probar: ni se toca
    assert await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", n) == vieja
    estado = await pasada(liq, A.Fuente())
    f = await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", n)
    m = json.loads(f["recovery_metadata"])
    assert (f["status"], m["method"]) == SIN_IMPORTE and estado["perdidas_sin_importe"] == 1 and "importe desconocido" in f["resolution_reason"]
    assert m["corrige"]["method"] == "liquidaciones_sin_eventos" and not {"agregado_usd", "agregado_antes", "agregado_despues"} & set(m)
    assert datetime.fromisoformat(m["corrige"]["resolved_at"]) == vieja["resolved_at"] and f["recovery_attempts"] == 2
    assert await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", suya) == de_binance and k04()[0] == 0
    await pasada(liq, A.Fuente())
    assert await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", n) == f


async def test_la_cerrada_con_un_suceso_dentro_no_se_corrige_y_se_nombra(liq, k04):  # noqa: F811
    await _vecinos(liq)
    n = await _cerrada_mal(liq)
    await evento(liq, A.LI + 10 * MIN, venue="bybit")
    antes = await liq.fetch("SELECT * FROM data_gap")
    estado = await pasada(liq, A.Fuente())
    assert estado["liquidaciones_que_no_concuerdan"] == [n] and await liq.fetch("SELECT * FROM data_gap") == antes and k04()[0] == 1


# --------------------------------------------------------------------------------- HUE1-S: la cola que ya se oia
S = timedelta(seconds=1)


@pytest.mark.parametrize("venue", ["binance", "bybit"])
@pytest.mark.parametrize(("dentro", "cierra"), [
    pytest.param([-1.069 * S], True, id="a 1,069 s del final, como el 12-19"),
    pytest.param([-0.051 * S], True, id="a 0,051 s, como el 12-22"),
    pytest.param([-2 * S], True, id="en el limite"),
    pytest.param([-2 * S - US], False, id="un instante mas lejos"),
    pytest.param([-1 * S, -0.5 * S], False, id="dos en la cola"),
    pytest.param([-26 * MIN], False, id="uno en medio"),
    pytest.param([-26 * MIN, -1 * S], False, id="uno en medio y otro en la cola"),
    pytest.param([-36 * MIN], False, id="en el primer instante"),
])
async def test_el_suceso_con_que_volvio_la_captura(liq, k04, venue, dentro, cierra):  # noqa: F811
    """El hueco acaba cuando se apunta el suceso que lo termina, y ese lleva la hora de la bolsa: cae dentro por muy poco."""
    if venue == "bybit":
        await _vecinos(liq)
    assert A.LF - A.LI == 36 * MIN                              # dentro va contado desde el final
    for x in dentro:
        await evento(liq, A.LF + x, venue=venue, symbol=A.ETH)
    await cubo(liq, A.VIEJO + 10 * MIN, 7)
    n = await hueco_liq(liq, venue=venue)
    estado = await pasada(liq, A.Fuente())
    rc, texto = k04()
    if not cierra:
        assert (await A.estados(liq))[n] == A.ABIERTO and estado["liquidaciones_que_no_concuerdan"] == [n] and rc == 1
        return
    f = await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", n)
    m = json.loads(f["recovery_metadata"])
    assert (f["status"], m["method"]) == (PERDIDO if venue == "binance" else SIN_IMPORTE) and rc == 0, texto
    assert datetime.fromisoformat(m["oido_desde"]) == A.LF + dentro[0] and m["eventos"] == 0
    assert f["resolution_reason"].endswith(f"el suceso con que volvio la captura, {-dentro[0].total_seconds():.3f} s antes del final")


async def test_el_importe_llega_hasta_el_suceso_y_no_mas(liq, k04):  # noqa: F811
    """El cubo que solo toca la cola es de lo que ya se oia: su importe no es de lo perdido, y sin otro no hubo nada que perder."""
    fin = A.VIEJO + 40 * MIN + 0.5 * S
    await evento(liq, fin - 1 * S)                                     # antes del cambio de cubo; el final, despues
    n = await hueco_liq(liq, fin=fin)
    await cubo(liq, A.VIEJO + 45 * MIN)
    await pasada(liq, A.Fuente())                                      # el cubo de las :40 trae 500 USD, y es de la cola
    f = await liq.fetchrow("SELECT * FROM data_gap WHERE id=$1", n)
    assert (f["status"], json.loads(f["recovery_metadata"])["method"]) == A.SIN_EVENTOS and k04()[0] == 0
    assert "el suceso con que volvio la captura, 1.000 s antes del final" in f["resolution_reason"]


async def _otro_y_podada(c) -> None:
    """La tabla ya no llega a antes del hueco, y el unico suceso que le queda dentro no es el que la fila dice."""
    await c.execute("DELETE FROM liquidations_realtime WHERE ts < $1", A.LF)
    await evento(c, A.LF - 1.5 * S)


@pytest.mark.parametrize(("cambia", "vale"), [
    pytest.param(lambda c: evento(c, A.LF - 0.3 * S), False, id="otro en la cola, que llega tarde"),
    pytest.param(lambda c: evento(c, A.LI + MIN), False, id="otro en medio"),
    pytest.param(lambda c: _mete(c, json.dumps({"oido_desde": None})), False, id="sin decir desde cuando se oia"),
    pytest.param(lambda c: _mete(c, json.dumps({"oido_desde": (A.LF - 1.5 * S).isoformat()})), False, id="dice otra hora"),
    pytest.param(lambda c: _cambia(c, "UPDATE data_gap SET end_ts = end_ts + interval '1.1 seconds'"), False, id="mas lejos del final"),
    pytest.param(lambda c: c.execute("DELETE FROM liquidations_realtime WHERE ts=$1", A.LF - 1 * S), False, id="el suceso dicho no esta"),
    pytest.param(lambda c: _otro_y_podada(c), False, id="podada hasta dentro del hueco, y el que queda es otro"),
    pytest.param(lambda c: _cambia(c, "TRUNCATE liquidations, liquidations_realtime"), True, id="podadas las tablas"),
])
async def test_k04_deriva_otra_vez_la_cola(liq, k04, cambia, vale):  # noqa: F811
    await evento(liq, A.LF - 1 * S)
    n = await _perdido(liq)
    assert (await A.estados(liq))[n] == PERDIDO and k04()[0] == 0
    await cambia(liq)
    rc, texto = k04()
    assert rc == (0 if vale else 1) and (vale or ": 1 archivados cuya prueba" in texto), texto


def test_k04_y_la_herramienta_dicen_lo_mismo():
    """Dos programas que no se pueden importar uno a otro: de quien es el agregado, y hasta donde llega la cola."""
    texto = (Path(__file__).resolve().parents[1] / "harness/checks/K04-huecos.sh").read_text(encoding="utf-8")
    assert re.findall(r"^AGREGADO_DE=(\w+)$", texto, re.M) == [rh.AGREGADO_DE]
    assert re.findall(r"\$LIQ_HASTA >= g.end_ts - interval '(\d+) seconds'", texto) == [f"{rh.COLA_OIDA.total_seconds():.0f}"]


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

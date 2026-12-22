"""L76-A (MED-6, K04): el minuto con sus 60 s que perdio cinta por los topes de memoria dice orderflow_tope, no «sin cobertura».

Con el escritor de verdad (Almacen, escribe_minutos) y Postgres, y K04 ENTERO juzgando lo que deja: lo nuevo, lo viejo (que
no se reescribe) y lo que ya no tiene fila de cobertura. Las filas inventadas las prueba harness/checks/K04-control.bash.
"""

from __future__ import annotations

import json
import random
import re
from datetime import timedelta
from decimal import Decimal as D

import pytest
from fixtures.data_gap_sql_5c3a4305 import HUECO_ORDERFLOW_SQL as HUECO_DE_ANTES
from l76a_base import ayer, esquema, k04, nombre  # noqa: F401 -- las fixtures

from app import orderflow as of
from app.datos import data_gap as DG

V = "binance_usdm"
TOPE, SIN = "orderflow_tope", "orderflow_sin_cobertura"
MIN = timedelta(minutes=1)


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global T0
    T0 = ayer() + 7 * 3600


def _op(activo: str, t: float) -> of.Op:
    return of.Op(activo, int(t * 1000), D(100), D(1), D(100), True, f"{activo}{t}")


async def _escribe(c, minutos: dict[int, tuple[int, int]], tope: int, monkeypatch, tirados=(), finales=(True,)) -> None:
    """`minutos`: {minuto: (segundos de conexion, operaciones de BTC)}; caben `tope` filas de cinta en total."""
    monkeypatch.setattr(of, "CINTA_TOPE", tope)
    alm = of.Almacen(dict.fromkeys(of.ACTIVOS, D(1)), dict.fromkeys(of.ACTIVOS, D(10**9)), T0)
    for m, (seg, ops) in sorted(minutos.items()):
        t = T0 + 60 * m
        if seg and alm.coberturas[V].segundos(t, t + 60) != 60:
            alm.coberturas[V].abre(t)
        for x in range(0, seg, 5):  # cada 5 s se oye al venue: sin eso el activo cuenta como mudo y el minuto no llega a 60
            alm._oye(V, "BTC", t + x)
        alm.anade(V, [_op("BTC", t + (i + 1) * 50 / (ops + 1)) for i in range(ops)], t + 56)
        if 0 < seg < 60:
            alm.cierra(V, t + seg)
    alm.perdidos |= {T0 + 60 * m for m in tirados}
    lista = [T0 + 60 * m for m in sorted(minutos)]
    for x in range(0, 60 + int(of.REESCRIBE_S), 5):
        alm._oye(V, "BTC", lista[-1] + x)
    for final in finales:
        await of.escribe_minutos(c, alm, lista, lista[-1] + 60 + of.REESCRIBE_S, final, T0)


async def _huecos(c, evidencia: str = "queue_full") -> list[tuple]:
    return [((f["start_ts"] - of._ts(T0)) / MIN, (f["end_ts"] - of._ts(T0)) / MIN, json.loads(f["recovery_metadata"])["method"],
             int((re.match(r"orderflow: (\d+) op", f["detection_reason"]) or [0, 0])[1]))
            for f in await c.fetch("SELECT * FROM data_gap WHERE exchange=$1 AND symbol='BTC' AND evidence_type=$2 "
                                   "ORDER BY start_ts, end_ts", V, evidencia)]


async def test_el_minuto_entero_que_perdio_cinta_dice_su_metodo_y_k04_lo_sostiene(esquema, k04, monkeypatch):  # noqa: F811
    _, c = esquema
    await _escribe(c, {0: (60, 10), 1: (60, 7)}, 4, monkeypatch)
    assert await _huecos(c) == [(0, 2, TOPE, 6)]  # contiguos y del mismo metodo: una fila
    assert [tuple(f) for f in await c.fetch("SELECT segundos, operaciones FROM orderflow_cobertura WHERE venue=$1 AND "
                                            "symbol='BTC' ORDER BY ts", V)] == [(60, 10), (60, 7)]
    fila = await c.fetchrow("SELECT status, resolution_reason, recovery_metadata FROM data_gap WHERE evidence_type='queue_full'")
    assert fila["status"] == "unrecoverable" and fila["resolution_reason"]
    assert json.loads(fila["recovery_metadata"]) == {"method": TOPE, "tabla": "orderflow_cobertura"}
    rc, texto = k04()
    assert rc == 0 and texto.startswith("VERDE") and "aparte" not in texto, texto


@pytest.mark.parametrize(("ops", "queda"), [(4, []), (5, [(0, 1, TOPE, 1)])])
async def test_el_borde_del_tope(esquema, monkeypatch, ops, queda):  # noqa: F811
    await _escribe(esquema[1], {0: (60, ops)}, 4, monkeypatch)
    assert await _huecos(esquema[1]) == queda


async def test_lo_que_no_tiene_sus_60_s_conserva_el_metodo_y_no_se_junta_con_lo_otro(esquema, k04, monkeypatch):  # noqa: F811
    """59 s y cinta perdida; un minuto tirado entero; y al lado, minutos de 60 s que perdieron cinta: cada uno, su fila."""
    _, c = esquema
    await _escribe(c, {0: (60, 5), 1: (59, 5), 2: (60, 5), 3: (60, 0), 4: (60, 5)}, 1, monkeypatch, tirados=[3])
    assert await _huecos(c) == [(0, 1, TOPE, 4), (1, 2, SIN, 5), (2, 3, TOPE, 5), (3, 4, SIN, 0), (4, 5, TOPE, 5)]
    assert await _huecos(c, "disconnect") == [(1, 2, SIN, 0)]
    rc, texto = k04()
    assert rc == 0, texto


async def test_repetido_y_a_medias_no_abre_otra_fila(esquema, monkeypatch):  # noqa: F811
    _, c = esquema
    await _escribe(c, {0: (60, 5)}, 1, monkeypatch, finales=(False,))
    assert await _huecos(c) == []  # la primera escritura no declara
    for _ in range(3):  # la respuesta perdida de un COMMIT: el volcado repite el minuto
        await _escribe(c, {0: (60, 5), 1: (60, 5)}, 1, monkeypatch)
    assert await _huecos(c) == [(0, 2, TOPE, 4)]


async def _declara(c, a: float, b: float, metodo: str = TOPE, evidencia: str = "queue_full") -> None:
    await DG.declara_hueco(c, "orderflow", V, "perp", "BTC", evidencia, of._ts(T0) + a * MIN, of._ts(T0) + b * MIN,
                           "orderflow: 9 operaciones sin cinta o grande (x)", metodo)


@pytest.mark.parametrize(("declarados", "queda"), [
    pytest.param([(0, 1, SIN), (1, 2, TOPE)], [(0, 1, SIN), (1, 2, TOPE)], id="contiguo de otro metodo: abre la suya"),
    pytest.param([(0, 1, SIN), (1, 2, TOPE), (2, 3, TOPE), (2, 3, SIN)], [(0, 1, SIN), (1, 3, TOPE)], id="ya declarado"),
    pytest.param([(0, 1, SIN), (0, 1, TOPE)], [(0, 1, SIN)], id="el mismo minuto: el primero"),
    pytest.param([(1, 2, TOPE), (0, 1, TOPE), (2, 3, TOPE)], [(0, 1, TOPE), (1, 3, TOPE)], id="fuera de orden"),
    pytest.param([(0, 1, TOPE), (2, 3, TOPE)], [(0, 1, TOPE), (2, 3, TOPE)], id="borde: un minuto por medio"),
])
async def test_declarar_con_dos_metodos(esquema, declarados, queda):  # noqa: F811
    for a, b, metodo in declarados:
        await _declara(esquema[1], a, b, metodo)
    assert [f[:3] for f in await _huecos(esquema[1])] == queda


async def test_la_fila_vieja_no_se_reescribe_y_k04_la_reconoce(esquema, k04, monkeypatch):  # noqa: F811
    """Lo que hay en produccion: queue_full, 60 s y el metodo de la cobertura. K04 la acepta tal cual; con el minuto
    siguiente la fila nueva es otra."""
    _, c = esquema
    await _escribe(c, {0: (60, 5), 1: (60, 5)}, 1, monkeypatch)
    await c.execute("TRUNCATE data_gap")
    ts = of._ts(T0)
    await c.execute(HUECO_DE_ANTES, V, "perp", "BTC", "queue_full", ts, ts + MIN,
                    "orderflow: 4 operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras")
    vieja = tuple(await c.fetchrow("SELECT * FROM data_gap"))
    rc, texto = k04()
    assert rc == 0, texto
    await _declara(c, 1, 2)
    assert tuple(await c.fetchrow("SELECT * FROM data_gap ORDER BY id LIMIT 1")) == vieja
    assert [f[:3] for f in await _huecos(c)] == [(0, 1, SIN), (1, 2, TOPE)]
    # y lo que K04 rechazaba con razon lo sigue rechazando: 60 s sin una sola operacion, o un queue_full sin su cuenta
    await c.execute("UPDATE orderflow_cobertura SET operaciones=0 WHERE ts=$1", ts)
    assert k04()[0] == 1
    await c.execute("UPDATE orderflow_cobertura SET operaciones=5 WHERE ts=$1", ts)
    assert k04()[0] == 0
    await c.execute("UPDATE data_gap SET detection_reason='orderflow: algo' WHERE start_ts=$1", ts)
    rc, texto = k04()
    assert rc == 1 and ": 1 archivados cuya prueba" in texto


async def test_podada_la_cobertura_vale_la_cuenta_y_se_dice_aparte(esquema, k04, monkeypatch):  # noqa: F811
    _, c = esquema
    await _escribe(c, {m: (60, 5) for m in range(5)}, 1, monkeypatch)
    await c.execute("DELETE FROM orderflow_cobertura WHERE symbol <> 'BTC'")
    await c.execute("DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < $1", of._ts(T0) + 5 * MIN)
    assert k04()[0] == 1  # sin un solo minuto completo en la tabla no se sabe donde acaba la poda
    await c.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones) VALUES ($1,$2,'SOL',60,1)",
                    of._ts(T0) + 5 * MIN, V)
    rc, texto = k04()
    assert rc == 0 and "aparte: 1 fila(s) queue_full" in texto and "(4 operaciones" in texto, texto
    # el borde: el ultimo minuto de la fila ya no es anterior al primero completo que queda -> su fila no se podo, falta
    await c.execute("UPDATE orderflow_cobertura SET ts = ts - interval '1 minute' WHERE symbol='SOL' AND ts=$1", of._ts(T0) + 5 * MIN)
    assert k04()[0] == 1


async def test_lo_demas_deja_las_filas_de_siempre(esquema):  # noqa: F811
    """Diferencial: 300 minutos al azar de cortes y paradas, con la sentencia de 5c3a4305 y con la de ahora."""
    _, c = esquema
    azar, ts = random.Random(76), of._ts(T0)
    for m in range(300):
        if azar.random() < .4:
            continue
        ev = azar.choice(("disconnect", "collector_outage"))
        await c.execute(HUECO_DE_ANTES, V, "perp", "BTC", ev, ts + m * MIN, ts + (m + 1) * MIN, "m")
        await DG.declara_hueco(c, "orderflow", V, "perp", "ETH", ev, ts + m * MIN, ts + (m + 1) * MIN, "m")
    q = ("SELECT to_jsonb(d) - 'id' - 'symbol' - 'detected_at' - 'resolved_at' FROM data_gap d WHERE symbol=$1 ORDER BY start_ts, end_ts")
    antes, ahora = [[f[0] for f in await c.fetch(q, a)] for a in ("BTC", "ETH")]
    assert antes == ahora and len(antes) > 50

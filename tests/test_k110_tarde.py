"""L73T-N1 · K110 (c) y el libro leido tarde. Sus fotos se guardan y sus segundos no cuentan: eso es verde. Contarlos es rojo, y tambien contar
menos segundos de los que dicen las fotos en hora. Un libro quieto (L67) cuenta.

La consulta es la de K110, contra la tabla de verdad; el control de punta a punta es harness/checks/K110-control.bash."""

from __future__ import annotations

import importlib.util
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

ROOT = Path(__file__).resolve().parents[1]
M = datetime(2026, 12, 23, 12, tzinfo=UTC)


def _k110():
    spec = importlib.util.spec_from_file_location("k110_libro", ROOT / "harness/checks/K110-libro.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema, c = f"k110_{uuid.uuid4().hex}", await asyncpg.connect(dsn)
    await c.execute(f'CREATE SCHEMA "{schema}"')
    await c.execute(f'SET search_path TO "{schema}"')
    await c.execute("CREATE TABLE libro_foto(ts timestamptz, venue text, symbol text, ts_libro timestamptz)")
    await c.execute("CREATE TABLE libro_cobertura(ts timestamptz, venue text, symbol text, segundos int, fotos int)")
    await c.execute("CREATE TABLE data_gap(feed text, exchange text, symbol text, start_ts timestamptz, end_ts timestamptz)")
    try:
        yield c
    finally:
        await c.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await c.close()


async def _defectos(c, edades: list[float], segundos: int) -> dict[str, int]:
    """Un minuto en hora y, detras, otro con esas edades (s) de sus doce fotos y esos segundos contados."""
    todas = [0.2] * 12 + edades
    ts = [M + timedelta(seconds=5 * i) for i in range(24)]
    await c.executemany("INSERT INTO libro_foto VALUES ($1, 'bybit_linear', 'BTC', $2)",
                        [(t, t - timedelta(seconds=e)) for t, e in zip(ts, todas, strict=True)])
    await c.executemany("INSERT INTO libro_cobertura VALUES ($1, 'bybit_linear', 'BTC', $2, 12)", [(M, 60), (M + timedelta(minutes=1), segundos)])
    if segundos < 60:
        await c.execute("INSERT INTO data_gap VALUES ('libro', 'bybit_linear', 'BTC', $1, $2)", M + timedelta(minutes=1), M + timedelta(minutes=2))
    fila = await c.fetchrow(_k110().sql_rellenada(M.isoformat(), (M + timedelta(minutes=2)).isoformat(), 5))
    assert len(fila) == 6
    return dict(zip(("cuenta", "mas_fotos", "completo_corto", "sin_fila", "declarado", "tarde"), fila, strict=True))


@pytest.mark.parametrize(("edades", "segundos", "rojo"), [
    ([0.2] * 12, 60, None),
    ([25.0] * 12, 0, None),                         # todo tarde y nada contado
    ([25.0] * 12, 10, None), ([25.0] * 12, 11, "tarde"),  # la primera no avanza desde la de antes: once que si, 50 s sin cubrir como poco
    ([25.0] * 12, 60, "tarde"),
    # el borde, 10 + una foto: tres sin cambios y a la cuarta el libro avanza
    ([0.2] * 9 + [5.2, 10.2, 15.1], 59, None), ([0.2] * 9 + [5.2, 10.2, 15.1], 60, "tarde"), ([0.2] * 9 + [5.2, 10.2, 15.0], 60, None),
    ([0.2] * 12, 0, "mas_fotos"),                   # fotos en hora sin sus segundos: lo de siempre
    ([0.2 + 5 * i for i in range(12)], 60, None),   # quieto un minuto entero: el cambio es siempre el mismo, y cuenta
    ([0.2] * 6 + [25.0] * 6, 40, None), ([0.2] * 6 + [25.0] * 6, 41, "tarde"),
])
async def test_un_libro_leido_tarde_no_puede_contar_sus_segundos(edades, segundos, rojo, base):
    malos = {k for k, n in (await _defectos(base, edades, segundos)).items() if n}
    assert malos == ({rojo} if rojo else set())


@pytest.mark.parametrize(("quedan", "segundos", "rojo"), [
    ([0, 1, 2, 3, 6, 7, 8, 9, 10, 11], 44, False),      # el despliegue del 2026-12-25 a las 13:26Z: fotos hasta :15 y desde :30, 44 s
    ([0, 1, 2, 3, 6, 7, 8, 9, 10, 11], 39, True),       # y con cinco segundos menos ya no caben
    ([0, 3, 4, 8, 9, 10, 11], 26, False), ([0, 3, 4, 8, 9, 10, 11], 19, True),  # dos paradas en el mismo minuto
    (list(range(12)), 44, True),                        # sin ningun salto no hubo parada: son fotos rellenadas
    (list(range(2, 12)), 44, True), (list(range(10)), 44, True),  # la parada al principio o al final no parte el minuto
    ([0, 1, 2, 3, 6, 7, 8, 9, 10, 11], 41, False), ([0, 1, 2, 3, 6, 7, 8, 9, 10, 11], 40, True),  # el borde: 16 + 26 s, menos el que cabe
    # rellenadas dejando saltos (auditoria): ocho de verdad y dos de mas; cuatro y cuatro; seis sin un segundo contado
    ([0, 1, 2, 3, 4, 5, 6, 7, 8, 10], 40, True), ([0, 1, 2, 3, 5, 7, 9, 11], 20, True), ([0, 2, 4, 6, 8, 10], 0, True), ([0, 2, 4, 6, 8, 10], 1, True),
])
async def test_una_parada_en_medio_de_un_minuto_lo_deja_en_dos_tramos(quedan, segundos, rojo, base):
    antes, este = M, M + timedelta(minutes=1)
    fotos = [antes + timedelta(seconds=5 * i) for i in range(12)] + [este + timedelta(seconds=5 * i) for i in quedan]
    await base.executemany("INSERT INTO libro_foto VALUES ($1, 'okx_swap', 'BTC', $2)", [(t, t - timedelta(seconds=0.2)) for t in fotos])
    await base.executemany("INSERT INTO libro_cobertura VALUES ($1, 'okx_swap', 'BTC', $2, $3)", [(antes, 60, 12), (este, segundos, len(quedan))])
    fila = await base.fetchrow(_k110().sql_rellenada(antes.isoformat(), (este + timedelta(minutes=1)).isoformat(), 5))
    assert list(fila) == [0, int(rojo), 0, 0, 0, 0]

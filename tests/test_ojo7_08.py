"""OJO-7 · 08 · una reposicion deshecha se queda en el archivo del nodo como la ultima version de su hora.

archiva.sh rehace una hora archivada si tiene mas filas, o las mismas y un `escrito` posterior a su linea. `repone-cinta --deshace` deja
las celdas de antes (menos, o las mismas) y devuelve tambien el `escrito` de antes: el repaso no lo ve. La base dice una cosa y el archivo,
que es lo unico que queda a los 30 dias, la que se deshizo. Con el archivador, la reposicion y el deshacer de verdad."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tests")]
import test_archivo_libro_honda as ta  # noqa: E402
import test_l79_archivo_tardio as t79  # noqa: E402
import test_l79_reescritas as re79  # noqa: E402
from conftest import reloj  # noqa: E402, F401
from test_archivo_libro_honda import base  # noqa: E402, F401

from app import orderflow as of  # noqa: E402

pytestmark = pytest.mark.usefixtures("reloj")
VENUE = "coinbase_spot"
FOTO = """SELECT (SELECT json_agg(c)::text FROM orderflow_celda c WHERE c.ts = $1 AND venue = $2) AS celdas,
                 (SELECT to_json(o)::text FROM orderflow_cobertura o WHERE o.ts = $1 AND venue = $2) AS cobertura"""
BASE = "SELECT (SELECT sum(compra_usd + venta_usd)::float FROM orderflow_celda) AS usd, (SELECT min(segundos)::int FROM orderflow_cobertura) AS seg"


def _archivo(r, hora) -> dict[str, float]:
    """La ultima version de la hora, que es la que toma tools/archivo/restaura.sh."""
    ult = [re79.lineas(r, t, hora, len(t79.de(r, t, hora))) for t in ("orderflow_celda", "orderflow_cobertura")]
    return dict(usd=sum(float(x[6]) + float(x[7]) for x in ult[0]), seg=min(int(x[3]) for x in ult[1]))


async def _repone(conn, minuto, niveles: int) -> None:
    async with conn.transaction():
        await of.repone_minuto(conn, "BTC", minuto, VENUE, dict((Decimal(100 + n), [5, 5, 500, 500, 5, 5]) for n in range(niveles)), 10 * niveles, [])
    await conn.execute("""INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, evidence_type, detection_reason,
          detection_source, status, resolved_at, recovered_at, last_recovery_attempt_at, resolution_reason, recovery_metadata)
        VALUES ('orderflow', 'event_stream', 'coinbase', 'spot', 'BTC', '1min', $1::timestamptz, $1::timestamptz + interval '1 minute', 'disconnect', 'x', 'x',
          'recovered', now(), now(), now(), 'x', '{"repone": 1}')""", minuto)
    await t79.asienta(conn)


@pytest.mark.parametrize("niveles", [2, 3])
@pytest.mark.parametrize("deshecha", [pytest.param(False, id="control_repuesta"), pytest.param(True, id="deshecha")])
async def test_el_archivo_acaba_como_la_base(base, tmp_path, niveles, deshecha):  # noqa: F811
    conn, schema = base
    hora = t79.dia_cerrado() - 3 * 24 * t79.H1 + 15 * t79.H1
    minuto = hora + 7 * re79.MINUTO
    await re79.hora_de(conn, hora)
    corre, r = ta.archivador(tmp_path, schema)
    t79.pasa(corre)
    antes = await conn.fetchrow(FOTO, minuto, VENUE)
    await _repone(conn, minuto, niveles)
    t79.al_dia_siguiente(r)
    t79.pasa(corre)
    assert _archivo(r, hora) == dict(await conn.fetchrow(BASE))  # lo repuesto si llega
    if deshecha:
        async with conn.transaction():
            await of.deshace_minutos(conn, VENUE, hora.replace(hour=0), [dict(activo="BTC", ts=minuto.isoformat(), **dict(antes))], [])
        await conn.execute("UPDATE data_gap SET last_recovery_attempt_at = clock_timestamp()")
        await t79.asienta(conn)
        for _ in range(2):
            t79.al_dia_siguiente(r)
            t79.pasa(corre)
    assert _archivo(r, hora) == dict(await conn.fetchrow(BASE))

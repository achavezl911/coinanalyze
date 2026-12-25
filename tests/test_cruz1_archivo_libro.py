"""AUD-CRUZ1 (CRUZ1-N1) · el archivo del nodo sigue a la base cuando coin-op hueco-libro baja los segundos de un minuto, y cuando se deshace. OPE-1 lo
curo en la cinta (tests/test_ope1_archivo.py) y CAB-2 trajo despues una orden que reescribe libro_cobertura: su deshacer devolvia tambien el `escrito`
de antes, y ese es el unico rastro que mira el archivo."""
from __future__ import annotations

import gzip

import pytest
import test_archivo_libro_honda as ta
import test_l79_archivo_tardio as t79
import test_l79_reescritas as re79
from conftest import reloj  # noqa: F401
from test_archivo_libro_honda import base  # noqa: F401
from test_ope1_archivo import pasadas

from app import libro

pytestmark = pytest.mark.usefixtures("reloj")
T, V, MINUTO = "libro_cobertura", "coinbase_spot", re79.MINUTO


@pytest.mark.parametrize("dias", [1, 4])
async def test_el_archivo_sigue_a_hueco_libro_y_a_su_deshacer(base, tmp_path, dias):  # noqa: F811
    """Con la hora de hace cuatro dias, que ya no se cuenta cada noche, solo el `escrito` de sus minutos lo dice."""
    conn, schema = base
    hora = t79.dia_cerrado() - (dias - 1) * 24 * t79.H1 + 5 * t79.H1
    await conn.execute(f"""INSERT INTO {T}(ts, venue, symbol, segundos, fotos, escrito)
        SELECT t, $2, 'BTC', 60, 12, t + interval '70 seconds' FROM generate_series($1::timestamptz, $1::timestamptz + interval '59 minutes', '1 minute') t""", hora, V)
    await t79.asienta(conn)
    col = [f[0] for f in await conn.fetch(
        "SELECT attname FROM pg_attribute WHERE attrelid=$1::text::regclass AND attnum > 0 AND NOT attisdropped ORDER BY attnum", T)].index("segundos")

    def archivo() -> list[int]:
        """Los segundos de la ultima version de la hora, que es la que toma tools/archivo/restaura.sh."""
        f = t79.ruta(r, hora, len(t79.de(r, T, hora)), "libro", T)
        return sorted(int(x.split("\t")[col]) for x in gzip.decompress(f.read_bytes()).decode().splitlines())

    async def en_la_base() -> list[int]:
        return [f[0] for f in await conn.fetch(f"SELECT segundos FROM {T} ORDER BY 1")]

    corre, r = ta.archivador(tmp_path, schema)
    t79.pasa(corre)
    assert archivo() == await en_la_base() == [60] * 60
    minuto = hora + 7 * MINUTO
    fila = await conn.fetchval(f"SELECT row_to_json(c)::text FROM {T} c WHERE ts = $1", minuto)
    await libro.rebaja_parados(conn, V, "BTC", {minuto: 2})
    await t79.asienta(conn)
    pasadas(corre, r)
    assert archivo() == await en_la_base() == [2] + [60] * 59
    await libro.devuelve_cobertura(conn, [fila])
    await t79.asienta(conn)
    pasadas(corre, r)
    assert archivo() == await en_la_base() == [60] * 60
    versiones = len(t79.de(r, T, hora))
    await conn.execute(f"UPDATE {T} SET escrito = escrito - interval '1 hour' WHERE escrito > now() - interval '20 minutes'")
    pasadas(corre, r)
    assert len(t79.de(r, T, hora)) == versiones  # pasado el minuto de margen, no se repite cada noche

"""L67 · libro_reposicion entra en el archivo del nodo (tools/archivo/archiva.sh) y vuelve con restaura.sh, sin tocar como se
archiva libro_minuto: las dos tienen la clave por tiempo y ninguna se sella mientras su ultima hora se este escribiendo."""

from __future__ import annotations

from datetime import timedelta

import test_archivo_libro_honda as ta
from test_archivo_libro_honda import _instante_de_la_prueba, base  # noqa: F401

PLANTA = """
INSERT INTO libro_reposicion(ts,venue,symbol,segundos,banda_entera,compra_cambios,venta_cambios,
    compra_inicio,compra_fin,compra_anadido,compra_retirado,compra_entra,compra_sale,
    venta_inicio,venta_fin,venta_anadido,venta_retirado,venta_entra,venta_sale)
SELECT $1::timestamptz + m * interval '1 minute', v, s, 60 - m % 2, m % 3 > 0, m, 2 * m,
       10 + m, 12.5 + m, 3.125, 0.625, 0.5, 0.5, 20, 20 + m * 0.00000001, m * 0.00000001, 0, 0, 0
FROM generate_series(0, $2) m, unnest(ARRAY['okx_swap', 'deribit_perp']) v, unnest(ARRAY['BTC', 'ETH', 'SOL']) s"""


async def test_una_hora_cerrada_se_archiva_y_vuelve_igual_y_la_que_se_escribe_no_se_sella(base, tmp_path):  # noqa: F811
    conn, schema = base
    await conn.execute(PLANTA, ta.HORA, 89)  # HORA entera y media de la siguiente
    await conn.execute("""INSERT INTO libro_foto SELECT $1::timestamptz + m * interval '1 minute', 'okx_swap', 'BTC', $1::timestamptz, 1, 2, 1, 1,
                          ARRAY[1.5], 2, ARRAY[2.5], 1, 3 FROM generate_series(0, 89) m""", ta.HORA)
    await conn.execute("INSERT INTO libro_minuto SELECT f.*, ts FROM libro_foto f")

    async def filas() -> list[str]:
        return [r[0] for r in await conn.fetch("SELECT x::text FROM libro_reposicion x WHERE ts < $1 ORDER BY 1",
                                               ta.HORA + timedelta(hours=1))]
    antes = await filas()
    corre, r = ta.archivador(tmp_path, schema)
    p = corre()
    assert p.returncode == 0, p.stdout + p.stderr
    por = {t: [li[1:3] for li in ta.manifiesto(r) if li[0] == t] for t in ("libro_reposicion", "libro_minuto")}
    assert por == {"libro_reposicion": [[ta.iso(ta.HORA), "360"]], "libro_minuto": [[ta.iso(ta.HORA), "60"]]}
    (f,) = (r / "libro-reposicion").rglob("*.tsv.gz")
    assert f.name == f"libro_reposicion-{ta.HORA:%Y%m%dT%H}Z.tsv.gz"
    await conn.execute("DELETE FROM libro_reposicion WHERE ts < $1", ta.HORA + timedelta(hours=1))
    p = ta.restaura(schema, f, r / "MANIFIESTO.tsv")
    assert p.returncode == 0 and "360 filas, 360 nuevas" in p.stdout, p.stdout + p.stderr
    assert await filas() == antes and len(antes) == 360

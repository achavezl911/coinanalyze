"""HUE-1: los huecos de la cinta como los decia data_gap antes de partirlos, para las pruebas que cuentan una fila por hueco.

Una fila repuesta a medias son hoy varias: aqui se juntan las de cada una, con su cuenta hecha otra vez, y dicen lo que decia
la fila entera (abierta, con sus minutos repuestos y de donde salieron). Que partidas dicen la verdad, en test_hue1_partido.py."""

from __future__ import annotations

import orderflow_repone as R


async def enteras(c) -> list[dict]:
    """[{start_ts, end_ts, status, repone}], una por hueco y por orden de inicio."""
    out = []
    for g in R._enteras(await c.fetch("SELECT *, exchange AS venue FROM data_gap WHERE feed = 'orderflow' ORDER BY start_ts, id")):
        k = (await R._cuenta(c, g))[0] if g["trozos"] else R._json(g["recovery_metadata"]).get("repone")
        out.append({"start_ts": g["start_ts"], "end_ts": g["end_ts"], "status": "unrecoverable" if g["trozos"] else g["status"], "repone": k})
    return sorted(out, key=lambda x: x["start_ts"])

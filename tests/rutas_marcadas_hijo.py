"""Proceso hijo de tests/test_rutas_marcadas.py: sirve la app de UN arbol (el de la rama o el de main) contra la base
de prueba, sin arrancarla, y escribe lo pedido en un JSON.

    python rutas_marcadas_hijo.py pide   <arbol> <dsn> <entrada.json> <salida.json>
        entrada: [[url, user_agent], ...] (user_agent "" = la cabecera vacia)  ->  salida: [[codigo, cuerpo, [[cabecera, valor], ...]], ...]
    python rutas_marcadas_hijo.py cuenta <arbol> <dsn> <entrada.json> <salida.json>
        las mismas peticiones, y luego UN volcado de app.rutas_marcadas  ->  salida: {"volcadas": n, "codigos": {...}}
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace


async def main(modo: str, arbol: str, dsn: str, entrada: str, salida: str) -> None:
    sys.path.insert(0, arbol)
    import asyncpg
    import httpx

    import app.api as api

    peticiones = json.loads(Path(entrada).read_text(encoding="utf-8"))
    api.SETTINGS = SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=())
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=2)
    api.app.state.pool = pool
    try:
        out = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost") as c:
            for url, ua in peticiones:
                r = await c.get(url, headers={"X-Internal-Token": "t", "User-Agent": ua})
                out.append([r.status_code, r.text, sorted([k, v] for k, v in r.headers.items())])
        if modo == "cuenta":
            from app import rutas_marcadas

            volcadas = await rutas_marcadas.vuelca(pool)
            resultado = {"volcadas": volcadas, "codigos": Counter(str(o[0]) for o in out)}
        else:
            resultado = out
    finally:
        await pool.close()
    with open(salida, "w", encoding="utf-8") as f:
        json.dump(resultado, f)


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:6]))

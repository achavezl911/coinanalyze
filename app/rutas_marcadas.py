"""T20 · las rutas MARCADAS y su uso medido (decision del dueno 12-10: se miden ~30 dias antes de retirar nada).

Cada ruta de MARCADAS responde lo mismo que antes mas la cabecera `X-Coinalyze-Ruta: marcada-<clase>`
(app/api.py, middleware response_headers). Las reservadas se quedan marcadas; las candidatas se retiran al cabo
de los 30 dias solo si nadie las uso. /metrics NO se marca: la pide el smoke del despliegue (scripts/smoke_test.sh).

EL USO, SIN COSTE EN CALIENTE. anota() suma 1 en un dict de este proceso, sin E/S. vigila() vuelca ese dict a
rutas_marcadas_uso (sql/schema.sql, bloque T20) como mucho una vez por minuto, con un UPSERT que SUMA: varios
procesos o workers no se pisan: cada volcado escribe sus filas en UNA transaccion y en un orden total fijo
(dia, ruta, clase), asi que dos volcados a la vez toman los candados de fila en el mismo orden y no se interbloquean.
Si el volcado falla, ese minuto se pierde y se apunta en el log (rutas_marcadas: volcado perdido); la ruta nunca
falla por esto.

QUE CUENTA: la peticion a una ruta marcada que pasa el control del middleware (app/api.py, response_headers), responda
lo que responda la ruta: un 4xx de la ruta (422 por parametros, 404) SI cuenta, igual que un 5xx. La que el
middleware rechaza antes NO cuenta: sin token o con token malo (403), origen fuera de los CIDR (403) o
API_INTERNAL_TOKEN sin configurar (503).

LA CLASE DEL CLIENTE, por el principio del User-Agent (nunca se guarda el User-Agent, ni la IP, ni otra cabecera):
  sonda      curl/ (harness/bin/api, K20-cincoxx.sh, capta-healthz, scripts/smoke_test.sh) o Python-urllib/
             (tools/ci_arbol_probado.py): los checks y las herramientas propias
  navegador  Mozilla/ (todos los navegadores lo mandan)
  otro       el resto, o sin User-Agent

LECTURA PARA EL OPERADOR · uso por ruta y clase en los ultimos N dias (aqui 30; dia es UTC):

    SELECT ruta, clase, sum(llamadas) AS llamadas, min(primera_ts) AS primera, max(ultima_ts) AS ultima
      FROM rutas_marcadas_uso
     WHERE dia >= (now() AT TIME ZONE 'UTC')::date - 30
     GROUP BY ruta, clase
     ORDER BY ruta, clase;

Una ruta marcada que no sale en esa consulta no se ha llamado en esos N dias (con la API arriba).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

LOGGER = logging.getLogger(__name__)

MARCADAS: dict[str, str] = {
    "/api/flow/spot-vs-perp": "reservada",
    "/api/volatility": "reservada",
    "/api/cross-asset": "reservada",
    "/api/price-barriers": "reservada",
    "/api/orderflow/cobertura": "reservada",
    "/api/baselines": "candidata",
    "/api/context-metadata": "candidata",
    "/api/orderflow/referencia": "candidata",
}
CABECERA = "X-Coinalyze-Ruta"
VOLCADO_CADA_S = 60.0
SONDAS = ("curl/", "Python-urllib/")

UPSERT = """
INSERT INTO rutas_marcadas_uso AS u (ruta, dia, clase, llamadas, primera_ts, ultima_ts)
VALUES ($1, $2, $3, $4, $5, $6)
ON CONFLICT (ruta, dia, clase) DO UPDATE
   SET llamadas = u.llamadas + EXCLUDED.llamadas,
       primera_ts = LEAST(u.primera_ts, EXCLUDED.primera_ts),
       ultima_ts = GREATEST(u.ultima_ts, EXCLUDED.ultima_ts)
"""

# (ruta, dia, clase) -> [llamadas, primera, ultima]; solo de este proceso
_cuenta: dict[tuple[str, Any, str], list] = {}


def clase_de(user_agent: str | None) -> str:
    ua = user_agent or ""
    if ua.startswith(SONDAS):
        return "sonda"
    if ua.startswith("Mozilla/"):
        return "navegador"
    return "otro"


def anota(ruta: str, user_agent: str | None) -> None:
    ahora = datetime.now(UTC)
    clave = (ruta, ahora.date(), clase_de(user_agent))
    c = _cuenta.get(clave)
    if c is None:
        _cuenta[clave] = [1, ahora, ahora]
    else:
        c[0] += 1
        c[2] = ahora


async def vuelca(pool: Any) -> int:
    """Vuelca lo contado desde el ultimo volcado; devuelve las llamadas escritas (0 si se perdieron)."""
    global _cuenta
    lote, _cuenta = _cuenta, {}
    if not lote:
        return 0
    # orden total fijo (dia, ruta, clase) y una transaccion: sin el, dos procesos que vuelcan a la vez las mismas
    # claves en orden distinto se interbloquean (DeadlockDetectedError) y uno pierde su minuto
    filas = sorted(((r, d, k, n, p, u) for (r, d, k), (n, p, u) in lote.items()), key=lambda f: (f[1], f[0], f[2]))
    total = sum(f[3] for f in filas)
    try:
        async with pool.acquire() as conn, conn.transaction():
            await conn.executemany(UPSERT, filas)
    except Exception as exc:  # noqa: BLE001 - se pierde el minuto, nunca la ruta
        LOGGER.warning("rutas_marcadas: volcado perdido (%d llamadas en %d filas): %s", total, len(filas),
                       type(exc).__name__)
        return 0
    return total


async def vigila(pool: Any) -> None:
    """El bucle del proceso de la API: un volcado por minuto y uno ultimo al cancelarse (parada)."""
    try:
        while True:
            await asyncio.sleep(VOLCADO_CADA_S)
            await vuelca(pool)
    finally:
        await vuelca(pool)

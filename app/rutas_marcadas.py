"""T20 · las rutas MARCADAS y su uso medido (decision del dueno 12-10: se miden ~30 dias antes de retirar nada).

Cada ruta de MARCADAS responde lo mismo que antes mas la cabecera `X-Coinalyze-Ruta: marcada-<clase>`
(app/api.py, middleware response_headers). Las reservadas se quedan marcadas; las candidatas se retiran al cabo
de los 30 dias solo si nadie las uso. /metrics NO se marca: la pide el smoke del despliegue (scripts/smoke_test.sh).

EL USO, SIN COSTE EN CALIENTE. anota() suma 1 en un dict de este proceso, sin E/S. vigila() vuelca ese dict a
rutas_marcadas_uso (sql/schema.sql, bloque T20) como mucho una vez por minuto, con un UPSERT que SUMA: varios
procesos o workers no se pisan: cada volcado escribe sus filas en UNA transaccion y en un orden total fijo
(dia, ruta, clase), asi que dos volcados a la vez toman los candados de fila en el mismo orden y no se interbloquean.
Si el volcado falla, ese minuto se pierde y se apunta en el log (rutas_marcadas: volcado perdido); la ruta nunca
falla por esto. La parada no corta el volcado en curso: lo espera, con tope (PARADA_S).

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
# La parada espera como mucho PARADA_S en total (el volcado en curso y el ultimo) y, si hay que cortar, CORTE_S mas a que
# se deshaga la transaccion: 6 s, dentro de los 10 que quedan entre --timeout-graceful-shutdown (10 s) y
# TimeoutStopSec (20 s) de deploy/systemd/coinalyze-api.service.
PARADA_S = 5.0
CORTE_S = 1.0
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


def _perdido(lote: dict[tuple[str, Any, str], list], motivo: str) -> None:
    LOGGER.warning("rutas_marcadas: volcado perdido (%d llamadas en %d filas): %s", sum(c[0] for c in lote.values()),
                   len(lote), motivo)


def _devuelve(lote: dict[tuple[str, Any, str], list]) -> None:
    """Reintegra al contador un lote que NO se escribio, sumado a lo que se haya anotado mientras tanto."""
    for clave, (n, primera, ultima) in lote.items():
        c = _cuenta.get(clave)
        _cuenta[clave] = [n, primera, ultima] if c is None else [c[0] + n, min(c[1], primera), max(c[2], ultima)]


async def vuelca(pool: Any) -> int:
    """Vuelca lo contado desde el ultimo volcado; devuelve las llamadas escritas (0 si se perdieron).

    Si lo cancelan antes de pedir el COMMIT (esperando la conexion, o con las filas a medio enviar: la transaccion se
    deshace), el lote vuelve al contador. Cancelado con el COMMIT pedido no se sabe si quedo escrito: no se repite."""
    global _cuenta
    lote, _cuenta = _cuenta, {}
    if not lote:
        return 0
    # orden total fijo (dia, ruta, clase) y una transaccion: sin el, dos procesos que vuelcan a la vez las mismas
    # claves en orden distinto se interbloquean (DeadlockDetectedError) y uno pierde su minuto
    filas = sorted(((r, d, k, n, p, u) for (r, d, k), (n, p, u) in lote.items()), key=lambda f: (f[1], f[0], f[2]))
    pudo_confirmarse = False
    try:
        async with pool.acquire() as conn, conn.transaction():
            await conn.executemany(UPSERT, filas)
            pudo_confirmarse = True  # lo siguiente es el COMMIT
    except asyncio.CancelledError:
        if pudo_confirmarse:
            LOGGER.warning("rutas_marcadas: volcado cortado al confirmar (%d llamadas en %d filas): no se sabe si quedo"
                           " escrito y no se repite", sum(f[3] for f in filas), len(filas))
        else:
            _devuelve(lote)
        raise
    except Exception as exc:  # noqa: BLE001 - se pierde el minuto, nunca la ruta
        _perdido(lote, type(exc).__name__)
        return 0
    return sum(f[3] for f in filas)


async def _termina(volcado: asyncio.Task, hasta: float) -> None:
    """Espera ese volcado hasta el instante `hasta` (reloj del bucle); si no acaba, lo cancela y le deja CORTE_S."""
    await asyncio.wait({volcado}, timeout=max(0.0, hasta - asyncio.get_running_loop().time()))
    if not volcado.done():
        volcado.cancel()
        await asyncio.wait({volcado}, timeout=CORTE_S)
        if not volcado.done():
            LOGGER.warning("rutas_marcadas: el volcado en curso no acabo ni cancelado; se abandona y no se repite")


async def vigila(pool: Any) -> None:
    """El bucle del proceso de la API: un volcado por minuto y, al cancelarse (parada), espera el que este en curso y
    hace uno ultimo, los dos dentro de PARADA_S. El volcado va en su propia tarea: cancelar el bucle no lo corta."""
    en_curso: asyncio.Task | None = None
    try:
        while True:
            await asyncio.sleep(VOLCADO_CADA_S)
            en_curso = asyncio.create_task(vuelca(pool))
            await asyncio.shield(en_curso)
    finally:
        reloj = asyncio.get_running_loop().time
        hasta = reloj() + PARADA_S
        if en_curso is not None:
            await _termina(en_curso, hasta)
        if _cuenta and reloj() < hasta:
            await _termina(asyncio.create_task(vuelca(pool)), hasta)
        if _cuenta:
            _perdido(_cuenta, f"la parada no espera mas de {PARADA_S:g} s")

"""T32-A · el registro de los cambios de tendencia (tabla tendencia_giro, sql/schema.sql bloque T32A): quien lo escribe.

El cambio se puede recalcular de las velas; la hora a la que este sistema lo SUPO, no. Lo apunta coinalyze-ingest, el
servicio que trae las velas, como una vuelta mas fuera de sus tareas criticas (como T34, T35 y T41: ni unidad ni
temporizador nuevos). Va cada minuto, en el segundo 20, detras del ciclo de las velas; si falla se registra y la ingesta
de mercado no se entera. No tiene latido propio: /api/healthz no la ve.

QUE ESCRIBE. Una fila por moneda, marco, definicion y cambio: version 1. Nunca reescribe: si despues una vela de la
ventana se repara y el cambio ya no existe, o es otro (otro lado, otro cierre u otro extremo), anade la version siguiente
con motivo «reparada» (vale=false si ya no existe). Lo vigente de un cierre es su version mas alta.

EL MOTIVO de una fila nueva:
  a_su_hora  se escribio como mucho A_SU_HORA despues del cierre;
  tarde      nadie habia podido juzgar ese cierre a su hora: la pasada estuvo parada o fallo, faltaban velas, o la tabla es
             nueva;
  reparada   ese cierre ya se habia juzgado, con otras velas, y no habia cambio.
Lo juzgado se guarda en la memoria del proceso. Tras un arranque se decide con la tabla: si ya tiene un cambio posterior,
«reparada» (a ese cierre le llegaron o le cambiaron velas despues); si no, «tarde». La demora exacta esta siempre en
escrito_at - conocido_ts.

SI LA PASADA FALTA HORAS. Al arrancar, y luego una vez por hora, un repaso mira TOPE velas por marco (5,7 dias en 3m, 17 en
9m, y mas de lo que hay guardado en los demas): los cambios que nadie apunto entran marcados como tarde. Un corte mas
largo que eso deja en 3m y 9m un tramo sin apuntar: se ve en la tabla como un cambio que va al mismo lado que el anterior.

SI LA BASE SE QUEDA MUDA (la conexion sigue abierta y no contesta). Una sentencia vence a los 30 s, pero el ROLLBACK de
detras no vuelve nunca: la pasada quedaba colgada hasta reiniciar el servicio. Ahora la escritura tiene ESCRITURA_S y la
pasada entera, desde que pide la conexion, PASADA_S: al vencer se corta la conexion desde fuera, que es lo unico que suelta
al que espera, y el pool abre otra cuando haga falta. No hay reintento dentro de la pasada: lo que no se escribio lo
encuentra la siguiente al comparar las velas con la tabla, lo intenta una vez y entra como «tarde», aunque el cierre sea
de hace menos de A_SU_HORA. Si el corte llego con la fila ya escrita, la siguiente la ve y no la repite.

DOS PASADAS A LA VEZ. El cerrojo de la transaccion se pide ANTES de leer las velas; la que no lo tiene no hace nada. Y la
clave primaria no admite dos veces la misma version."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta

import asyncpg

from app.config import Settings
from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction
from app.tendencia import MARCOS, NOMBRE, TOPE, Lector, Marco

LOGGER = logging.getLogger(__name__)

CADENCIA_S, DESFASE_S = 60, 20
# Con los 5 de cortar, la pasada acaba dentro de su minuto: si pasara al siguiente, run_aligned_feed se saltaria una vuelta
PASADA_S, ESCRITURA_S, CORTE_S = 35.0, 10.0, 5.0
A_SU_HORA = timedelta(minutes=5)
LOGICA = "tendencia-v1"  # sube con cualquier cambio de las definiciones de app/tendencia.py

_CERROJO = "SELECT pg_try_advisory_xact_lock(hashtext('tendencia_giro'))"
_APUNTADOS = """
SELECT DISTINCT ON (conocido_ts) conocido_ts, version, vale, de, a, cierre, extremo, extremo_ts
FROM tendencia_giro
WHERE symbol=$1 AND marco=$2 AND definicion=$3 AND conocido_ts > $4 AND conocido_ts <= $5
ORDER BY conocido_ts, version DESC
"""
_INSERTA = """
INSERT INTO tendencia_giro(symbol, marco, definicion, conocido_ts, version, vale, de, a, cierre, extremo, extremo_ts, motivo, logica)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
ON CONFLICT (symbol, marco, definicion, conocido_ts, version) DO NOTHING
"""


class Registro:
    def __init__(self) -> None:
        self.fallo: datetime | None = None  # la hora de la ultima pasada que no acabo: los cierres de antes ya no van a su hora
        self.conn: asyncpg.Connection | None = None  # la de la pasada en marcha y su hora, para cortarla desde fuera
        self.ahora: datetime | None = None
        self.olvida()

    def olvida(self) -> None:
        """Como recien arrancado: la proxima vuelta repasa entero. Tras un fallo, lo que se calculo no llego a la tabla."""
        self.lector = Lector(siempre_entera=True)
        self.juzgado: dict[tuple, tuple[datetime, list[int | None]]] = {}  # por serie y ventana: su primera vela y los estados
        self.repasado: datetime | None = None

    async def vuelta(self, conn: asyncpg.Connection, symbols: tuple[str, ...], ahora: datetime,
                     ownership: ServiceOwnership | None = None) -> int:
        """Apunta lo que falte hasta `ahora`. Devuelve cuantas filas escribio."""
        hora = ahora.replace(minute=0, second=0, microsecond=0)
        repaso = self.repasado != hora
        filas: list[tuple] = []
        juzgado: dict[tuple, tuple[datetime, list[int | None]]] = {}
        async with fenced_transaction(conn, ownership):
            if not await conn.fetchval(_CERROJO):
                return 0
            for symbol in symbols:
                marcos = await self.lector.leer(conn, symbol, tuple(MARCOS), ahora)
                if repaso:
                    marcos = await self.lector.leer(conn, symbol, tuple(MARCOS), ahora, ventana=TOPE)
                for marco, m in marcos.items():
                    for d in m.lecturas if m.nueva else ():
                        filas += await self._compara(conn, (symbol, marco, d), m, ahora)
                        juzgado[symbol, marco, d, repaso] = (m.velas.desde, m.lecturas[d].estados)
            if filas:
                await conn.executemany(_INSERTA, filas, timeout=ESCRITURA_S)
        self.juzgado |= juzgado
        self.repasado = hora
        self.fallo = None
        return len(filas)

    def _ya_juzgado(self, clave: tuple[str, str, str], paso: timedelta, ts: datetime) -> bool | None:
        """Si ese cierre ya tuvo estado en una vuelta anterior; None si nadie lo miro."""
        sabe = None
        for repaso in (False, True):
            desde, estados = self.juzgado.get((*clave, repaso), (ts, []))
            j = (ts - desde) // paso - 1
            if 0 <= j < len(estados):
                if estados[j] is not None:
                    return True
                sabe = False
        return sabe

    async def _compara(self, conn: asyncpg.Connection, clave: tuple[str, str, str], m: Marco, ahora: datetime) -> list[tuple]:
        """Las filas que le faltan a la tabla para decir lo que dicen ahora las velas, desde la primera vela firme."""
        v, x = m.velas, m.lecturas[clave[2]]
        if x.firme_desde is None:
            return []
        firme, fin = v.cierra(x.firme_desde), v.cierra(len(v.cierre) - 1)
        tabla = {f["conocido_ts"]: f for f in await conn.fetch(_APUNTADOS, *clave, firme, fin)}
        ultimo = max(tabla, default=None)
        filas, vistos = [], set()
        for c in x.cambios:
            ts = v.cierra(c.j)
            if c.j <= x.firme_desde or c.extremo is None or c.extremo_j is None:
                continue
            vistos.add(ts)
            dato = (NOMBRE[-c.a], NOMBRE[c.a], v.cierre[c.j], c.extremo, v.cierra(c.extremo_j) - v.paso)
            f = tabla.get(ts)
            if f is not None:
                if f["vale"] and dato == (f["de"], f["a"], f["cierre"], f["extremo"], f["extremo_ts"]):
                    continue
                motivo = "reparada"
            else:
                antes = self._ya_juzgado(clave, v.paso, ts)
                if antes or (antes is None and ultimo is not None and ts < ultimo):
                    motivo = "reparada"
                else:
                    a_tiempo = ahora - ts <= A_SU_HORA and (self.fallo is None or ts > self.fallo)
                    motivo = "a_su_hora" if a_tiempo else "tarde"
            filas.append((*clave, ts, f["version"] + 1 if f else 1, True, *dato, motivo, LOGICA))
        for ts, f in tabla.items():
            if f["vale"] and ts not in vistos:
                filas.append((*clave, ts, f["version"] + 1, False, f["de"], f["a"], f["cierre"], f["extremo"], f["extremo_ts"],
                              "reparada", LOGICA))
        return filas

    async def vuelta_segura(self, pool: asyncpg.Pool, settings: Settings, *, ownership: ServiceOwnership | None = None) -> None:
        """La vuelta para run_aligned_feed: un fallo, o pasarse de PASADA_S, se registra, se olvida lo calculado y se sigue."""
        self.conn = self.ahora = None
        pasada = asyncio.create_task(self._pasada(pool, settings, ownership))
        try:
            await asyncio.wait({pasada}, timeout=PASADA_S)
            if not pasada.done():
                raise TimeoutError(f"la pasada no acabo en {PASADA_S:g} s")
            n = pasada.result()
            if n:
                LOGGER.info("tendencia_giro_apuntados filas=%d", n)
        except ServiceOwnershipLost:
            raise
        except Exception:
            self.olvida()
            self.fallo = self.ahora or datetime.now(UTC)
            LOGGER.exception("tendencia_registro_failed")
        finally:
            if not pasada.done():  # vencida, o el servicio se para
                await self._corta(pasada)

    async def _pasada(self, pool: asyncpg.Pool, settings: Settings, ownership: ServiceOwnership | None) -> int:
        async with pool.acquire() as conn:
            self.conn = conn
            self.ahora = await conn.fetchval("SELECT clock_timestamp()")  # el mismo reloj que pone escrito_at
            return await self.vuelta(conn, tuple(settings.SYMBOLS), self.ahora, ownership)

    async def _corta(self, pasada: asyncio.Task[int]) -> None:
        """Cancelar no basta: la tarea se quedaria esperando el ROLLBACK, y su conexion no volveria al pool."""
        if self.conn is not None:
            with contextlib.suppress(asyncpg.InterfaceError):  # acababa de volver al pool: no hay nada que cortar
                self.conn.terminate()
        pasada.cancel()
        await asyncio.wait({pasada}, timeout=CORTE_S)
        if not pasada.done():
            LOGGER.error("tendencia_registro_colgada")
        elif not pasada.cancelled():
            pasada.exception()  # se lee: ya se sabe por que acabo

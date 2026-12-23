"""T52-A · quien mira si algo cambio y lo apunta en la tabla `cambio` (sql/schema.sql, bloque T52A). Las cuentas, en app/cambios.py.

DONDE VIVE. Una tarea mas de coinalyze-daily, cada minuto en el segundo 40: detras de las velas de coinalyze-ingest (+5 s) y del
registro de tendencias (+20 s). daily no captura nada (resume y poda), asi que esta cuenta no puede retrasar ni un segundo de
ninguna captura. No entra en su guardian ni late en pipeline_heartbeat, como el OI de opciones (app/opciones_oi.py): /api/healthz
juzga toda fila de esa tabla, y tambien la que deje aqui un release mas nuevo. Una pasada que falla desharia un despliegue bueno, y
al volver atras el release viejo se quedaria en degraded. Lo suyo va en `cambio_estado`, una fila por moneda, y lo dice
`sin_mirar` de GET /api/cambios.

LA VUELTA. Una transaccion por moneda, con su cerrojo pedido ANTES de leer. La que falla no toca a las otras.
  cada minuto    las dos ultimas horas de velas; se juzgan solo las marcas nuevas, con el estado que se lleva en memoria;
  el repaso      al arrancar, tras un fallo y una vez por hora: se lee toda la historia que hace falta y se vuelve a recorrer desde la
                 memoria guardada: como estaba cada clase hace JUICIO. Lo que la tabla no dice de los ultimos tres dias se añade.
Asi una parada de horas, un dato que llego tarde o una vela reparada acaban en el mismo sitio: una fila nueva, nunca una cambiada.
La memoria es exacta (cambio_estado.memoria), asi que dura lo que dure un estado, y lleva la firma de lo leido cada dia: sin otro dato
no hay version 2.

SI LA LECTURA ENTERA NO CABE en LIMITE_S, se lee por dias, el mas nuevo primero, PRESUPUESTO_S por vuelta; lo leido no se vuelve a
pedir. Si habia estado en memoria se sigue con el; si no, cada clase se mira en cuanto tiene su historia, y las que faltan lo dicen.

SI LA BASE SE QUEDA MUDA (la conexion sigue abierta y no contesta). Una sentencia vence sola, pero el ROLLBACK de detras no vuelve nunca.
Por eso cada moneda tiene MONEDA_S, desde que pide la conexion, y apuntar que fallo, APUNTA_S: al vencer se corta la conexion desde fuera,
que es lo unico que suelta al que espera, y el pool abre otra. El limite es de cada moneda y no de la vuelta entera, para que una colgada
no deje a las otras sin mirar. Cuenta como un fallo: lo dice `sin_mirar`, y la vuelta siguiente repasa y apunta lo que falte.

EL MOTIVO, en `caso`: a_su_hora; tarde (nadie pudo juzgar esa marca a su hora: pasada parada o dato que falto); reparada (se juzgo
con otros datos). Tras un arranque no se sabe si se habia juzgado: es tarde. La demora exacta es escrito_en - conocido_en.

DOS VUELTAS A LA VEZ. La que no tiene el cerrojo no hace nada, y la clave unica no admite dos veces la misma version."""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

import asyncpg

from app import cambios as k
from app.config import WS_SYMBOL_MAP, Settings
from app.datos.ohlcv import tabla_finales
from app.db import ServiceOwnership, ServiceOwnershipLost, fenced_transaction

LOGGER = logging.getLogger(__name__)
_reloj = time.monotonic

CADENCIA_S, DESFASE_S = 60, 40
HISTORIA = timedelta(days=38)  # 30 dias de «lo normal», 7 de repaso y las horas que suma la primera marca
REPASO, JUICIO = 7 * k.DIA, 3 * k.DIA  # lo que se recorre si no hay memoria, para asentar el estado; y lo que se compara con la tabla
PAGOS_DE, VELAS4H_DE = timedelta(days=100), timedelta(days=410)  # los 90 y los 395 que mira la primera marca, y el repaso
LIMITE_S, PRESUPUESTO_S = 15.0, 12.0  # una lectura (la base la corta a los 20 s); y las de por dias de una moneda en una vuelta
# Una moneda sana puede llegar a 57 s: la cola, las piezas (la ultima empieza antes de PRESUPUESTO_S) y la lectura que cierra. Con tres
# monedas colgadas, y sin poder apuntarlo, la vuelta acaba en cuatro minutos: menos que los cinco con que la ruta la da por parada
MONEDA_S, APUNTA_S, CORTE_S = 60.0, 10.0, 5.0
PIEZA = k.DIA
PERIODO_T32 = 60  # cada cuanto pasa el registro de tendencias (app/tendencia_registro.py, CADENCIA_S)
COLA = timedelta(hours=2)
COLA_LARGA = timedelta(hours=4)
ESPERA_COBERTURA = 150  # la cobertura de un minuto se da por escrita a los dos minutos y medio de cerrar

_AHORA = "SELECT clock_timestamp() AS ahora, to_regclass('tendencia_giro') IS NOT NULL AS hay_giros"
_CERROJO = "SELECT pg_try_advisory_xact_lock(hashtext('cambio:' || $1))"

# $1 simbolo, $2 activo, $3 ahora; desde cuando: $4 velas de 5 min, contado y OI, $5 ordenes grandes, $6 cobertura, $7 pagos,
# $8 velas de 4 h; $9 los cambios ya escritos (NULL: no se leen), $10 el registro de tendencias, $11 tamanos de orden (dia).
LECTURA_SQL = f"""
SELECT 'vela' AS que, extract(epoch FROM ts)::bigint AS t, NULL::text AS k, ARRAY[high, low, close, volume, delta] AS x
  FROM ohlcv
 WHERE symbol = $1 AND interval = '5min' AND ts >= $4 AND ts <= $3::timestamptz - interval '5 minutes'
UNION ALL
SELECT 'spot', extract(epoch FROM date_bin('5 minutes', ts, 'epoch'))::bigint, NULL, ARRAY[sum(buy_vol_usd - sell_vol_usd)]
  FROM spot_trades_agg
 WHERE symbol = $2 AND exchange = 'binance' AND interval = '1min' AND ts >= $4 AND ts < date_bin('5 minutes', $3::timestamptz, 'epoch')
   AND (covered_seconds IS NULL OR covered_seconds >= 54)
 GROUP BY 2 HAVING count(*) = 5
UNION ALL
SELECT 'oi', extract(epoch FROM m.ts)::bigint - 300, NULL, ARRAY[d.oi_base::float8, extract(epoch FROM d.funding_proximo)::float8]
  FROM generate_series(date_bin('5 minutes', $4::timestamptz, 'epoch') + interval '5 minutes', $3::timestamptz, interval '5 minutes') AS m(ts)
 CROSS JOIN LATERAL (SELECT v.oi_base, v.funding_proximo FROM derivados_vivo v
                      WHERE v.symbol = $2 AND v.venue = 'binance_usdm' AND v.ts < m.ts AND v.ts >= m.ts - interval '2 minutes'
                        AND v.recibido <= m.ts
                      ORDER BY v.ts DESC LIMIT 1) d
UNION ALL
SELECT 'tamano', extract(epoch FROM dia::timestamp AT TIME ZONE 'UTC')::bigint, escalon::text, ARRAY[sum(n)::float8]
  FROM orderflow_tamano
 WHERE symbol = $2 AND venue = 'binance_usdm' AND dia >= $11::date AND dia <= ($3::timestamptz AT TIME ZONE 'UTC')::date
 GROUP BY 2, 3
UNION ALL
SELECT 'orden', extract(epoch FROM h.ts)::bigint, o.escalon::text, ARRAY[o.neto]
  FROM orderflow_orden_hecha h
  LEFT JOIN (SELECT date_bin('1 hour', ts, 'epoch') AS hora, floor(2 * ln(usd::float8) / ln(2::float8))::int AS escalon,
                    sum(CASE WHEN compra THEN usd ELSE -usd END)::float8 AS neto
               FROM orderflow_orden
              WHERE symbol = $2 AND venue = 'binance_usdm' AND ts >= date_bin('1 hour', $5::timestamptz, 'epoch')
                AND ts < date_bin('1 hour', $3::timestamptz, 'epoch')
              GROUP BY 1, 2) o ON o.hora = h.ts
 WHERE h.symbol = $2 AND NOT h.perdida AND h.ts >= date_bin('1 hour', $5::timestamptz, 'epoch') AND h.ts <= $3::timestamptz - interval '1 hour'
UNION ALL
SELECT 'tramo', extract(epoch FROM min(ts))::bigint, venue, ARRAY[extract(epoch FROM max(ts))::float8 + 60]
  FROM (SELECT venue, ts, ts - row_number() OVER (PARTITION BY venue ORDER BY ts) * interval '1 minute' AS isla
          FROM orderflow_cobertura
         WHERE symbol = $2 AND ts >= $6 AND ts < $3 AND segundos >= 30) q
 GROUP BY venue, isla
UNION ALL
SELECT 'tasa', extract(epoch FROM p.ts)::bigint, NULL, ARRAY[f.fr_close / 100]
  FROM generate_series(date_bin('1 hour', $7::timestamptz, 'epoch'), $3::timestamptz - interval '35 minutes', interval '1 hour') AS p(ts)
 CROSS JOIN LATERAL (SELECT r.fr_close FROM funding_rate r
                      WHERE r.symbol = $1 AND r.interval = '5min' AND r.ts >= p.ts + interval '30 minutes' AND r.ts < p.ts + interval '1 hour'
                        AND r.ts <= $3::timestamptz - interval '5 minutes'
                      ORDER BY r.ts LIMIT 1) f
UNION ALL
SELECT 'vela4h', extract(epoch FROM ts)::bigint, NULL, ARRAY[open, high, low, close]
  FROM {tabla_finales('$1', '4hour', '$3')}
 WHERE symbol = $1 AND interval = '4hour' AND ts >= $8 AND ts <= $3::timestamptz - interval '4 hours'
UNION ALL
SELECT 'fila', extract(epoch FROM conocido_en)::bigint,
       json_build_object('clase', clase, 'de', de, 'a', a, 'lado', lado, 'version', version, 'caso', caso)::text, NULL
  FROM ((SELECT DISTINCT ON (clase, conocido_en) conocido_en, clase, de, a, lado, version, caso FROM cambio
          WHERE symbol = $1 AND conocido_en > $9 AND conocido_en <= $3 ORDER BY clase, conocido_en, version DESC)
        UNION ALL
        (SELECT DISTINCT ON (clase) conocido_en, clase, de, a, lado, version, caso FROM cambio
          WHERE symbol = $1 AND conocido_en <= $9 ORDER BY clase, conocido_en DESC, version DESC)) r
"""
# El registro de T32 (tendencia_giro) puede no estar en esta base: esta parte solo se pide si existe.
GIROS_SQL = """UNION ALL
SELECT 'giro', extract(epoch FROM conocido_ts)::bigint, json_build_object('marco', marco, 'de', de, 'a', a)::text, NULL
  FROM (SELECT DISTINCT ON (marco, conocido_ts) marco, conocido_ts, de, a, vale FROM tendencia_giro
         WHERE symbol = $1 AND definicion = 'E' AND marco IN ('1h', '4h', '1d') AND conocido_ts > $10 AND conocido_ts <= $3
         ORDER BY marco, conocido_ts, version DESC) g
 WHERE vale
"""
SIN_GIROS_SQL = "UNION ALL SELECT 'giro', 0, NULL, NULL WHERE $10::timestamptz IS NULL AND false\n"

INSERTA_SQL = """
INSERT INTO cambio(conocido_en, symbol, clase, de, a, lado, fuente, n, caso, version)
VALUES (to_timestamp($1), $2, $3, $4, $5, $6, $7, $8, $9::text::jsonb, $10)
ON CONFLICT (symbol, clase, conocido_en, version) DO NOTHING
RETURNING id
"""

ESTADO_SQL = "SELECT mirado_en, sin_mirar::text AS sin_mirar, memoria::text AS memoria FROM cambio_estado WHERE symbol = $1"
GUARDA_SQL = """
INSERT INTO cambio_estado(symbol, mirado_en, sin_mirar, memoria) VALUES ($1, $2, $3::text::jsonb, $4::text::jsonb)
ON CONFLICT (symbol) DO UPDATE SET mirado_en = EXCLUDED.mirado_en, sin_mirar = EXCLUDED.sin_mirar,
  memoria = COALESCE(EXCLUDED.memoria, cambio_estado.memoria), fallo_desde = NULL, fallo = NULL
"""
FALLA_SQL = """
INSERT INTO cambio_estado(symbol, fallo_desde, fallo) VALUES ($1, $2, $3)
ON CONFLICT (symbol) DO UPDATE SET fallo_desde = COALESCE(cambio_estado.fallo_desde, EXCLUDED.fallo_desde), fallo = EXCLUDED.fallo
"""


@dataclass(slots=True)
class Moneda:
    """Lo que se lleva en memoria entre vueltas; se rehace entera en cada repaso. `falta_desde`: con la lectura por dias a medias, lo
    leido llega de ahi a ahora; None, esta entera."""

    serie: k.Serie
    repasado: int
    estados: dict[str, k.Estado] = field(default_factory=dict)
    escritos: dict[str, dict[int, k.Fila]] = field(default_factory=dict)
    falta_desde: datetime | None = None
    fondo: datetime | None = None
    leida: datetime | None = None  # hasta donde llega por delante
    memoria: dict[str, dict[str, Any]] = field(default_factory=dict)  # como estaba cada clase hace JUICIO


@dataclass(slots=True)
class Guardado:
    """Lo que la base sabe de la pasada anterior."""

    mirado: datetime | None = None
    hasta: int = 0  # la marca de la memoria
    estados: dict[str, k.Estado] = field(default_factory=dict)
    leido: dict[str, k.Estado] = field(default_factory=dict)  # como acabo el ultimo repaso: solo se usa su firma
    sin_mirar: list[dict[str, Any]] = field(default_factory=list)


def abre_guardado(f: Any) -> Guardado:
    g = Guardado()
    if f is None:
        return g
    g.mirado, g.sin_mirar = f["mirado_en"], json.loads(f["sin_mirar"])
    m = json.loads(f["memoria"] or "{}")
    if m.get("logica") == k.LOGICA:
        g.hasta = m["hasta"]
        g.estados = {c: k.Estado.rehaz(x) for c, x in m["estados"].items() if c in k.CLASES}
        g.leido = {c: k.Estado(None, huella={int(d): y for d, y in x.items()}) for c, x in m["leido"].items()}
    return g


def carga(s: k.Serie, filas: Iterable[Any], cobertura: bool = True) -> dict[str, dict[int, k.Fila]]:
    """Las filas de LECTURA_SQL, a la serie; devuelve los cambios ya escritos por clase. Un dia suelto de velas viene sin `cobertura` ni
    registro de tendencias: los que hay se quedan."""
    escritos: dict[str, dict[int, k.Fila]] = {}
    tramos: dict[str, list[tuple[int, int]]] = {}
    giros: dict[str, list[tuple[int, str, str]]] = {}
    spot = []
    for que, t, clave, x in filas:
        if que == "vela":
            for columna, y in zip(("h", "l", "c", "v", "d"), x, strict=True):
                s.pon(columna, t, y)
        elif que == "spot":
            spot.append((t, x[0]))
        elif que == "oi":
            s.pon("oi", t, x[0])
            if x[1] is not None and x[1] % k.HORA == 0 and 0 < x[1] - t <= k.PAGO + k.VELA:
                s.proximos.add(int(x[1]))
        elif que == "tamano":
            s.tamanos.setdefault(t, {})[int(clave)] = x[0]
        elif que == "orden":
            hora = s.grandes.setdefault(t, {})
            if clave is not None:
                hora[int(clave)] = x[0]
        elif que == "tramo":
            tramos.setdefault(clave, []).append((t, int(x[0])))
        elif que == "tasa":
            s.tasas[t] = x[0]
        elif que == "vela4h":
            s.velas4h[t] = tuple(x)
        elif que == "giro":
            g = json.loads(clave)
            giros.setdefault(g["marco"], []).append((t, g["de"], g["a"]))
        else:
            f = json.loads(clave)
            escritos.setdefault(f["clase"], {})[t] = k.Fila(t, f["version"], f["de"], f["a"], f["lado"], f["caso"])
    for t, usd in spot:  # el contado se guarda en USD: a monedas, como el de futuros, con el cierre de esa vela
        c = s.en("c", t + k.VELA)
        s.pon("ds", t, usd / c if c == c else None)
    if cobertura:
        s.tramos = {v: sorted(x) for v, x in tramos.items()}
        for v, x in s.tramos.items():
            s.oidas.setdefault(v, x[0][0])
    k.pon_pagos(s)
    if s.giros is not None and cobertura:
        s.giros = {m: sorted(x) for m, x in giros.items()}
    s.memoria.clear()
    return escritos


def primero(s: k.Serie, clase: str) -> float:
    """Desde cuando hay datos de lo que usa esa clase; infinito si no hay ninguno."""
    if clase == "hueco" or clase.startswith("tendencia"):
        return 0
    if clase.startswith("funding"):
        return min(s.tasas, default=k.math.inf)
    if clase == "ballena":
        return min(s.grandes, default=k.math.inf)
    if clase == "regimen_vol":
        return min(s.velas4h, default=k.math.inf)
    x = s.col["oi" if clase == "salto_oi" else "c"]
    return next(((s.i0 + i) * k.VELA for i, y in enumerate(x) if y == y), k.math.inf)


def motivo(c: k.Clase, cambio: k.Cambio, version: int, t: int, vieja: k.Estado | None) -> str:
    if version > 1 or (vieja is not None and cambio.e <= vieja.vista and cambio.e not in vieja.mudas):
        return "reparada"
    return "a_su_hora" if t - cambio.e <= max(c.gracia, 600) + 300 else "tarde"


def silencios(estados: Mapping[str, k.Estado]) -> list[dict[str, Any]]:
    """Lo que no se ha podido mirar: lo de ahora y lo que ya acabo. La lista de la base: segundos y motivo en palabras."""
    out = []
    for c, est in estados.items():
        for a, z, letra in est.callados:
            out.append({"clase": c, "desde": a, "hasta": z, "motivo": k.MOTIVOS[letra]})
        if est.sin:  # sin registro de tendencias no hay un «desde»
            out.append({"clase": c, "desde": None if est.sin[1] == "r" else est.sin[0], "hasta": None, "motivo": k.MOTIVOS[est.sin[1]]})
    return out


class Pasada:
    def __init__(self) -> None:
        self.monedas: dict[str, Moneda] = {}
        self.por_dias: dict[str, Moneda] = {}  # el repaso que se esta leyendo por dias
        self.fallos: dict[str, datetime] = {}  # moneda -> su primer fallo seguido, por si no se pudo ni apuntar
        self.lectores: dict[str, Any] = {}  # moneda -> el lector de tendencias con que se comprueba el registro
        self.sin_giro: dict[str, tuple[int, int]] = {}  # moneda -> (el primer giro que le falta al registro, cuando se vio)
        self.hay_giros = False

    async def vuelta(self, conn: asyncpg.Connection, symbols: tuple[str, ...], ownership: ServiceOwnership | None = None,
                     *, ahora: datetime | None = None) -> int:
        """Una vuelta de todas las monedas. Devuelve cuantas filas escribio. `ahora`, solo en las pruebas: el reloj es el de la base."""
        return sum([await self.una(conn, symbol, i, ownership, ahora=ahora) for i, symbol in enumerate(symbols)])

    async def una(self, conn: asyncpg.Connection, symbol: str, turno: int, ownership: ServiceOwnership | None = None,
                  *, ahora: datetime | None = None) -> int:
        """La vuelta de una moneda, en su transaccion."""
        async with fenced_transaction(conn, ownership):
            r = await conn.fetchrow(_AHORA)  # el mismo reloj que pone escrito_en
            if r["hay_giros"] != self.hay_giros:
                self.monedas.clear()
                self.por_dias.clear()
                self.hay_giros = r["hay_giros"]
            if not await conn.fetchval(_CERROJO, symbol):
                return 0
            n = await self._moneda(conn, symbol, ahora or r["ahora"], turno)
        self.fallos.pop(symbol, None)
        if (m := self.por_dias.get(symbol)) is not None and m.falta_desde is None:  # ya confirmado: si se corta antes, lo leido vale
            del self.por_dias[symbol]
        return n

    # ---------------------------------------------------------------------------------------------------------------- leer
    async def _lee(self, conn: asyncpg.Connection, symbol: str, ahora: datetime, desde: tuple[Any, ...], giros: bool = True) -> list[Any]:
        """Una lectura con su limite. Si vence, lo dice con TimeoutError y la transaccion sigue viva."""
        sql = LECTURA_SQL + (GIROS_SQL if self.hay_giros and giros else SIN_GIROS_SQL)
        try:
            async with conn.transaction():
                return list(await conn.fetch(sql, symbol, WS_SYMBOL_MAP[symbol], ahora, *desde, timeout=LIMITE_S))
        except asyncpg.QueryCanceledError as exc:
            raise TimeoutError("la base corto la lectura") from exc

    async def _cola(self, conn: asyncpg.Connection, symbol: str, m: Moneda, ahora: datetime) -> None:
        """Lo de las ultimas horas, a la serie que ya hay."""
        m.serie.hasta = int(ahora.timestamp())
        larga = ahora - COLA_LARGA
        filas = await self._lee(conn, symbol, ahora, (ahora - COLA, larga, larga, ahora - timedelta(hours=12), ahora - timedelta(hours=12),
                                                      None, larga, larga.date() - timedelta(days=9)))
        m.serie.giros = {} if self.hay_giros else None
        carga(m.serie, filas)
        m.leida = ahora

    async def _historia(self, conn: asyncpg.Connection, symbol: str, ahora: datetime, hora: int, guardado: Guardado,
                        juicio: int) -> Moneda | None:
        """La historia del repaso, entera o lo que lleve leido. None si el dia mas nuevo tampoco cabe y aun no hay nada."""
        fondo = ahora - HISTORIA
        cortas = (ahora - PAGOS_DE, ahora - VELAS4H_DE, datetime.fromtimestamp(juicio, UTC), ahora - timedelta(seconds=REPASO))
        cobertura = datetime.fromtimestamp(min(guardado.hasta or juicio, juicio) - k.HORA, UTC)
        m = self.por_dias.get(symbol)
        if m is None:
            m = Moneda(k.Serie(int(fondo.timestamp()), int(ahora.timestamp())), hora, fondo=fondo, leida=ahora)
            m.serie.giros = {} if self.hay_giros else None
            try:
                filas = await self._lee(conn, symbol, ahora, (fondo, fondo, cobertura, *cortas, fondo.date() - timedelta(days=9)))
            except TimeoutError:
                LOGGER.warning("cambios_por_dias symbol=%s", symbol)
                m.falta_desde = ahora
                self.por_dias[symbol] = m
            else:
                m.escritos = carga(m.serie, filas)
                return m
        elif m.falta_desde != m.leida:
            if ahora - (m.leida or ahora) > COLA:  # estuvo parada: lo leido ya no llega hasta ahora
                del self.por_dias[symbol]
                return await self._historia(conn, symbol, ahora, hora, guardado, juicio)
            await self._cola(conn, symbol, m, ahora)
        fin = _reloj() + PRESUPUESTO_S
        while m.falta_desde is not None and _reloj() < fin:
            z = m.falta_desde
            if z == m.leida:  # la primera pieza: el dia de hoy y todo lo que es corto
                a = datetime.fromtimestamp((int(z.timestamp()) - 1) // PIEZA * PIEZA, UTC)
                filas = await self._lee(conn, symbol, z, (a, a, cobertura, *cortas, a.date() - timedelta(days=9)))
                m.escritos = carga(m.serie, filas)
            else:
                a = max(z - timedelta(seconds=PIEZA), m.fondo or fondo)
                carga(m.serie, await self._lee(conn, symbol, z, (a, a) + (None,) * 5 + (a.date() - timedelta(days=9),), giros=False), cobertura=False)
            m.falta_desde = None if a <= (m.fondo or fondo) else a
        if m.falta_desde is None:
            # Cada cola deja solo sus horas de lo que se recorre de seguido (los cortes, los giros) y de lo ya escrito: el repaso los pide enteros
            larga = ahora - COLA_LARGA
            m.serie.giros = {} if self.hay_giros else None
            m.escritos = carga(m.serie, await self._lee(conn, symbol, ahora, (ahora - COLA, larga, cobertura, *cortas, larga.date() - timedelta(days=9))))
        return m

    # --------------------------------------------------------------------------------------------------------------- juzgar
    async def _moneda(self, conn: asyncpg.Connection, symbol: str, ahora: datetime, turno: int) -> int:
        t = int(ahora.timestamp())
        hora = (t - (20 + 5 * turno) * 60) // k.HORA  # el repaso, lejos de la hora en punto y cada moneda en su minuto
        m, guardado = self.monedas.get(symbol), abre_guardado(await conn.fetchrow(ESTADO_SQL, symbol))
        faltan: list[tuple[k.Clase, k.Cambio, int, str]] = []
        memoria, pendientes = None, []
        if m is not None:
            await self._cola(conn, symbol, m, ahora)
            for c, est in ((k.CLASES[n], est) for n, est in m.estados.items()):
                faltan += [(c, h, 1, motivo(c, h, 1, t, None)) for h in k.avanza(c, est, k.marcas(c, m.serie, WS_SYMBOL_MAP[symbol], est.vista, _hasta(c, t)), t)]
        if m is None or m.repasado != hora:
            # Lo que se juzga: tres dias, o desde la ultima vuelta buena si hace mas (hasta donde llega lo que se lee)
            mirado = t if guardado.mirado is None else int(guardado.mirado.timestamp())
            juicio = max(min(t - JUICIO, mirado), t - REPASO)
            try:
                nueva = await self._historia(conn, symbol, ahora, hora, guardado, juicio)
            except TimeoutError:  # ni un dia cabe
                if m is None:
                    raise
                nueva = None
            if nueva is not None and nueva.falta_desde is None:
                ahora_mismo = {(h.clase, h.e): por for _, h, _, por in faltan}  # lo que acaba de ver este minuto no es una reparacion
                faltan = [(c, h, v, ahora_mismo.get((h.clase, h.e), por) if v == 1 else por)
                          for c, h, v, por in self._repasa(nueva, symbol, t, juicio, guardado, m, list(k.CLASES))]
                memoria = True
                nueva.repasado, m = hora, nueva
            elif m is None and nueva is not None:  # a medias y sin memoria: lo que ya tiene su historia
                hechas = [c for c in k.CLASES if c in nueva.estados]
                for c, est in ((k.CLASES[n], nueva.estados[n]) for n in hechas):
                    faltan += [(c, h, 1, motivo(c, h, 1, t, None)) for h in k.avanza(c, est, k.marcas(c, nueva.serie, WS_SYMBOL_MAP[symbol], est.vista, _hasta(c, t)), t)]
                desde = int(nueva.falta_desde.timestamp())
                inicio = guardado.hasta or t - REPASO
                listas = [c for c in k.CLASES if c not in hechas and (not k.CLASES[c].hondo or desde <= inicio - k.CLASES[c].historia)]
                faltan += self._repasa(nueva, symbol, t, juicio, guardado, None, listas)
                quedan = -(-(desde - int((nueva.fondo or ahora).timestamp())) // k.DIA)
                pendientes = [{"clase": c, "desde": mirado, "hasta": None,
                               "motivo": f"se está leyendo su historia, un día detrás de otro: faltan {quedan} de {HISTORIA.days} días"}
                              for c in k.CLASES if c not in nueva.estados]
                m = nueva
            if m is nueva and nueva is not None and nueva.falta_desde is None:
                self.monedas[symbol] = nueva
        n = 0
        for c, h, version, por in sorted(faltan, key=lambda x: x[1].e):
            caso = json.dumps({**h.caso, "motivo": por, "logica": k.LOGICA}, ensure_ascii=False, allow_nan=False)
            n += await conn.fetchval(INSERTA_SQL, h.e, symbol, h.clase, h.de, h.a, h.lado, c.fuente, h.n, caso, version) is not None
        assert m is not None
        quietas = await self._tendencia_quieta(conn, symbol, ahora)
        lista = silencios({c: e for c, e in m.estados.items() if c not in {x["clase"] for x in quietas}}) + pendientes + quietas
        siguen = {x["clase"]: x["motivo"] for x in lista if x["hasta"] is None}  # si sigue por otro motivo, vale lo de ahora
        # lo que se decia y ya no: acabo en la marca que volvio; si no hay una (el registro, la lectura por dias), ahora
        volvio = {x["clase"]: x["hasta"] for x in lista if x["hasta"] is not None}
        antes = [x if x["hasta"] is not None or siguen.get(x["clase"]) == x["motivo"] else {**x, "hasta": max(volvio.get(x["clase"], t), x["desde"] or 0)}
                 for x in guardado.sin_mirar if x["hasta"] is not None or siguen.get(x["clase"], x["motivo"]) == x["motivo"]]
        sin_mirar = k.junta_silencios(antes, lista, ahora=t)
        await conn.execute(GUARDA_SQL, symbol, ahora, json.dumps(sin_mirar, ensure_ascii=False), self._memoria(m, t) if memoria else None)
        return n

    def _repasa(self, nueva: Moneda, symbol: str, t: int, juicio: int, guardado: Guardado, vieja: Moneda | None,
                clases: list[str]) -> list[tuple[k.Clase, k.Cambio, int, str]]:
        """Recorre esas clases desde la memoria guardada y las compara con la tabla."""
        faltan = []
        for nombre in clases:
            c, suyas = k.CLASES[nombre], nueva.escritos.get(nombre, {})
            corte = min(t - JUICIO, juicio)
            est = guardado.estados.get(nombre)
            if est is None or est.vista < t - int(HISTORIA.total_seconds()):
                previa = max((f for f in suyas.values() if f.e <= juicio), key=lambda f: f.e, default=None)
                est = k.arranque(c, previa, juicio - k.HORA if nombre == "hueco" else t - REPASO)
            else:
                est = k.Estado.rehaz(est.guarda())
            if self.hay_giros and est.sin and est.sin[1] == "r":
                est.sin = est.mudo = None  # el registro ya esta
            activo, hechos = WS_SYMBOL_MAP[symbol], []
            hechos += k.avanza(c, est, k.marcas(c, nueva.serie, activo, est.vista, corte))
            nueva.memoria[nombre] = est.guarda()
            hechos += k.avanza(c, est, k.marcas(c, nueva.serie, activo, est.vista, _hasta(c, t)), t)
            nueva.estados[nombre] = est
            antes = vieja.estados.get(nombre) if vieja else None
            firme = max(primero(nueva.serie, nombre) + c.historia, k.releido(antes or guardado.leido.get(nombre), est, juicio))
            faltan += [(c, h, v, motivo(c, h, v, t, antes))
                       for h, v in k.compara(nombre, hechos, suyas, juicio, est.vista if c.gracia else t, firme)]
        return faltan

    @staticmethod
    def _memoria(m: Moneda, t: int) -> str:
        """Como estaba cada clase hace JUICIO, y la firma de lo que ha leido desde entonces."""
        dias = t // k.DIA - 9
        leido = {c: {str(d): y for d, y in e.huella.items() if d >= dias} for c, e in m.estados.items()}
        for x in m.memoria.values():
            x["huella"] = {str(d): y for d, y in x["huella"].items() if int(d) >= dias}
            x["callados"] = []
        return json.dumps({"logica": k.LOGICA, "hasta": t - JUICIO, "estados": m.memoria, "leido": leido}, ensure_ascii=False, allow_nan=False)

    # ---------------------------------------------------------------------------------------------- el registro de tendencias
    async def _tendencia_quieta(self, conn: asyncpg.Connection, symbol: str, ahora: datetime) -> list[dict[str, Any]]:
        """Las tendencias que no se pueden dar por miradas: el registro de T32 no dice cuando paso por ultima vez, solo apunta giros. Se
        lee con su propio lector (app/tendencia.py) lo que dicen las velas cerradas: si un giro de cualquier marco lleva mas de dos de
        sus periodos sin apuntar, el registro no avanza; y si la ultima vela cerrada de un marco no tiene estado, ese marco no se mira."""
        if not self.hay_giros:
            return []
        t, marcos = int(ahora.timestamp()), ("1h", "4h", "1d")

        def todas(desde: int, por: str) -> list[dict[str, Any]]:
            return [{"clase": f"tendencia_{m}", "desde": desde, "hasta": None, "motivo": por} for m in marcos]

        try:
            lector = self.lectores.get(symbol) or importlib.import_module("app.tendencia").Lector()
            async with conn.transaction():
                leidos = await lector.leer(conn, symbol, ("3m", "9m", "15m", *marcos), ahora)
                apuntados = await conn.fetch("SELECT DISTINCT marco, definicion, conocido_ts FROM tendencia_giro WHERE symbol = $1 AND conocido_ts > $2",
                                             symbol, min(m.velas.desde for m in leidos.values()))
        except (ImportError, AttributeError, TimeoutError, asyncpg.PostgresError) as exc:
            LOGGER.warning("cambios_tendencia_sin_comprobar symbol=%s %s", symbol, type(exc).__name__)
            return todas(t, "no se puede comprobar que el registro de tendencias avanza")
        self.lectores[symbol] = lector
        hay = {(f["marco"], f["definicion"], f["conocido_ts"]) for f in apuntados}
        falta = [v.cierra(c.j) for marco, m in leidos.items() for d, x in m.lecturas.items() if (v := m.velas) and x.firme_desde is not None
                 for c in x.cambios if c.j > x.firme_desde and c.extremo is not None and (marco, d, v.cierra(c.j)) not in hay
                 and v.cierra(c.j) > ahora - timedelta(seconds=REPASO)]
        if falta:
            primera = int(min(falta).timestamp())
            visto = min(self.sin_giro.get(symbol, (0, t))[1], t)
            self.sin_giro[symbol] = (primera, visto)
            if t - visto > 2 * PERIODO_T32 or t - primera > k.HORA:
                return todas(primera, "el registro de tendencias no avanza: le falta un giro que ya está en las velas")
        else:
            self.sin_giro.pop(symbol, None)
        out = []
        for marco in marcos:
            v, x = leidos[marco].velas, leidos[marco].lecturas["E"]
            sin = next((i for i, e in enumerate(reversed(x.estados)) if e is not None), len(x.estados))
            if sin:
                out.append({"clase": f"tendencia_{marco}", "desde": int(v.cierra(len(x.estados) - sin).timestamp()), "hasta": None,
                            "motivo": k.MOTIVOS["h" if x.falta_historia else "g"]})
        return out

    # ---------------------------------------------------------------------------------------------------------------- fallar
    async def vuelta_segura(self, pool: asyncpg.Pool, settings: Settings, *, ownership: ServiceOwnership | None = None) -> None:
        """La vuelta para run_aligned_feed. Cada moneda, por su lado: si una falla, o se pasa de MONEDA_S, se registra, se dice desde cuando
        en cambio_estado, se olvida lo suyo y se sigue con las demas."""
        n = 0
        for i, symbol in enumerate(settings.SYMBOLS):
            try:
                n += await con_limite(pool, partial(self.una, symbol=symbol, turno=i, ownership=ownership), MONEDA_S)
            except ServiceOwnershipLost:
                raise
            except Exception as exc:
                self.monedas.pop(symbol, None)  # la transaccion se deshizo: lo que la memoria daba por escrito no lo esta
                if (a_medias := self.por_dias.get(symbol)) is not None:
                    a_medias.estados.clear()  # lo leido vale; lo juzgado, no
                LOGGER.exception("cambios_failed symbol=%s", symbol)
                desde = self.fallos.setdefault(symbol, datetime.now(UTC))
                try:
                    await con_limite(pool, partial(self._apunta_fallo, symbol=symbol, desde=desde, fallo=type(exc).__name__, ownership=ownership), APUNTA_S)
                except ServiceOwnershipLost:
                    raise
                except Exception:
                    LOGGER.exception("cambios_sin_apuntar_el_fallo symbol=%s", symbol)
        if n:
            LOGGER.info("cambios_apuntados filas=%d", n)

    async def _apunta_fallo(self, conn: asyncpg.Connection, symbol: str, desde: datetime, fallo: str, ownership: ServiceOwnership | None) -> None:
        async with fenced_transaction(conn, ownership):
            await conn.execute(FALLA_SQL, symbol, desde, fallo)


async def con_limite(pool: asyncpg.Pool, hace: Callable[[asyncpg.Connection], Awaitable[Any]], limite: float) -> Any:
    """`hace` con una conexion del pool, en `limite` segundos contando la espera por ella. Cancelar no basta: la tarea se quedaria esperando el
    ROLLBACK, y su conexion no volveria al pool. Por eso se corta la conexion (como app/tendencia_registro.py)."""
    suya: list[asyncpg.Connection] = []

    async def con_la_suya() -> Any:
        async with pool.acquire() as conn:
            suya.append(conn)
            return await hace(conn)

    tarea = asyncio.create_task(con_la_suya(), name="cambios-moneda")
    try:
        await asyncio.wait({tarea}, timeout=limite)
        if not tarea.done():
            raise TimeoutError(f"no acabo en {limite:g} s")
        return tarea.result()
    finally:
        if not tarea.done():  # vencida, o el servicio se para
            for conn in suya:
                with contextlib.suppress(asyncpg.InterfaceError):  # acababa de volver al pool: no hay nada que cortar
                    conn.terminate()
            tarea.cancel()
            await asyncio.wait({tarea}, timeout=CORTE_S)
            if not tarea.done():
                LOGGER.error("cambios_colgada")
            elif not tarea.cancelled():
                tarea.exception()  # se lee: ya se sabe por que acabo


def _hasta(c: k.Clase, t: int) -> int:
    return t - (ESPERA_COBERTURA if c.nombre == "hueco" else 0)

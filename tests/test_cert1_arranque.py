"""CERT1 · LA CERTIFICACION NO EMPIEZA DE CERO EN CADA ARRANQUE.

En 140, el 2026-12-22, cuatro consultas canceladas en los tres minutos siguientes a un despliegue: el cursor de la
certificacion nacia en 0 y la primera pasada recorria toda la historia (5,9 a 19,6 s contra un tope de 20 s). Ahora:

  (a) el cursor de salida se lee de los certificados ya escritos (app/signal_visibility.py, EL ARRANQUE) y la primera
      pasada toca lo que las demas; ninguna de sus consultas recorre una tabla entera;
  (b) NUNCA queda por encima de una fila abierta: 300 historias al azar (pendientes de dias, finales tarde y fuera de
      orden, transacciones que confirman tarde, muertes y cortes entre dos consultas cualesquiera, dos arranques
      seguidos) acaban con los MISMOS certificados, fila a fila, que un cursor en 0 sin tope;
  (c) si no sale de los certificados se recorre todo por tramos, y un tramo cortado no pierde los anteriores ni deja el
      cursor por delante de lo leido;
Que se diga cuando no acaba una pasada entera: tests/test_cert1_aviso.py.
"""

from __future__ import annotations

import asyncio
import random
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest
from test_certificacion_cursor import (
    MARCA,
    _bloques,
    _dsn,
    _esquema,
    _fuera,
    _nodos,
    _nueva_observacion,
    _plan,
    _reloj,
    senales_a_escala,
)

import app.signal_visibility as sv
from app.signal_visibility import CertificationCursor, run_certification_cycle

TABLAS = ("signal_observation", "signal_replay_frame", "signal_execution_snapshot", "signal_outcome",
          "signal_outcome_final_visibility", "signal_research_bundle_visibility")
MARGEN = timedelta(seconds=sv._CURSOR_MARGEN_SEGUNDOS)


async def _abre() -> tuple[asyncpg.Connection, str]:
    c, esquema = await _esquema()
    for t in TABLAS:  # aqui se plantan pasados que en 140 no se pueden escribir
        await c.execute(f"ALTER TABLE {t} DISABLE TRIGGER USER")
    return c, esquema


# ------------------------------------------------------------------------------------- un mundo que se mueve a mano
_BASE_T = datetime(2026, 1, 1, tzinfo=UTC)


class _Mundo:
    """Observaciones de 1-8 salidas a las que se hace nacer, terminar y envejecer. Envejecer es restar a todas las horas
    guardadas: lo mismo que dejar pasar el tiempo, porque el certificador solo compara contra el reloj de la base."""

    def __init__(self, c: asyncpg.Connection):
        self.c, self.k = c, 0

    async def nace(self, *, evidencia=7, version=2, periodica=True, completa=True, c=None) -> int:
        c, self.k = c or self.c, self.k + 1
        t = _BASE_T + timedelta(minutes=self.k)
        obs = await c.fetchval(
            """INSERT INTO signal_observation (observed_at, observed_minute, symbol, signal_family, is_periodic,
                 is_transition, logic_version, evidence_version, sampling_version, decision_status, direction,
                 actionable, state, confidence, reason, long_score, short_score, evidence_coverage_pct,
                 collector_shard_index, collector_shard_count, decision_fingerprint, evidence)
               VALUES ($1::timestamptz, $1::timestamptz, 'BTCUSDT_PERP.A', 'scalp', $2, NOT $2, $3, $4, 1, 'evaluable',
                 'neutral', false, 'estado', 'media', $3, 50, 50, 90, 0, 1, md5($5) || md5($5), '{}')
               RETURNING observation_id""", t, periodica, MARCA, evidencia, str(self.k))
        if not periodica:
            return obs
        if completa:
            await c.execute("INSERT INTO signal_replay_frame (observation_id, context_version, context_as_of,"
                            " context_hash, context) VALUES ($1, 1, $2, md5('a') || md5('b'), '{}')", obs, t)
        await c.execute("INSERT INTO signal_execution_snapshot (observation_id, snapshot_version, exchange, captured_at,"
                        " status, reason) SELECT $1, 1, x, $2, 'unavailable', 'x' FROM unnest(ARRAY['binance','bybit']) x",
                        obs, t)
        await c.execute(
            """INSERT INTO signal_outcome (observation_id, horizon_minutes, window_start, window_end, due_at,
                 next_attempt_at, path_start_delay_seconds, bars_expected, outcome_version)
               SELECT $1, h, $2::timestamptz, $2::timestamptz + make_interval(mins => h),
                 $2::timestamptz + make_interval(mins => h + 42), $2::timestamptz + make_interval(mins => h + 42), 5, h, $3
               FROM unnest(ARRAY[1,3,5,15,30,60,120,240]) h ORDER BY h""", obs, t, version)
        return obs

    async def termina(self, ids: list[int]) -> None:
        await self.c.execute(
            """UPDATE signal_outcome SET status = 'not_evaluable', final_reason = 'x', attempts = 1,
                 last_attempt_at = clock_timestamp(), finalized_at = clock_timestamp()
               WHERE outcome_id = ANY($1::bigint[]) AND status = 'pending'""", ids)

    async def pendientes(self) -> list[int]:
        return [r[0] for r in await self.c.fetch("SELECT outcome_id FROM signal_outcome WHERE status = 'pending' ORDER BY 1")]

    async def envejece(self, cuanto: timedelta) -> None:
        for tabla, columnas in (("signal_observation", ("created_at",)),
                                ("signal_outcome", ("created_at", "finalized_at")),
                                ("signal_outcome_final_visibility", ("source_finalized_at", "verified_visible_at")),
                                ("signal_research_bundle_visibility", ("verified_visible_at",))):
            await self.c.execute(f"UPDATE {tabla} SET " + ", ".join(f"{x} = {x} - $1::interval" for x in columnas), cuanto)

    async def vacia(self) -> None:
        await self.c.execute(f"TRUNCATE {', '.join(TABLAS)} RESTART IDENTITY CASCADE")
        self.k = 0


# «Abierta»: la que aun puede llevar certificado. Escrito aparte del modulo a proposito: es la vara.
_ABIERTA_SALIDA = """SELECT min(s.outcome_id) FROM signal_outcome s JOIN signal_observation o USING (observation_id)
  WHERE o.evidence_version = 7 AND s.outcome_version IN (1, 2) AND NOT EXISTS (SELECT 1 FROM
  signal_outcome_final_visibility v WHERE v.outcome_id = s.outcome_id AND v.visibility_version = s.outcome_version + 1)"""
_ABIERTA_OBS = """SELECT min(o.observation_id) FROM signal_observation o
  WHERE o.evidence_version = 7 AND o.is_periodic AND EXISTS (SELECT 1 FROM signal_replay_frame f WHERE
  f.observation_id = o.observation_id) AND NOT EXISTS (SELECT 1 FROM signal_research_bundle_visibility v
  WHERE v.observation_id = o.observation_id AND v.visibility_version IN (2, 3))"""


async def _cursor_seguro(c, cursor: CertificationCursor, donde: str) -> None:
    salida, obs = await c.fetchval(_ABIERTA_SALIDA), await c.fetchval(_ABIERTA_OBS)
    assert salida is None or cursor.outcome_id <= salida, f"{donde}: cursor {cursor.outcome_id} > salida abierta {salida}"
    assert obs is None or cursor.observation_id <= obs, f"{donde}: cursor {cursor.observation_id} > observacion abierta {obs}"


async def _certificados(c) -> tuple[list, list]:
    """Los certificados enteros, salvo lo que pone el certificador al escribir (su id y sus relojes)."""
    return (
        [tuple(r) for r in await c.fetch("SELECT outcome_id, visibility_version, outcome_version, source_status,"
                                         " source_finalized_at FROM signal_outcome_final_visibility ORDER BY 1, 2")],
        [tuple(r) for r in await c.fetch("SELECT observation_id, visibility_version, evidence_version, context_version,"
                                         " outcome_version, execution_snapshot_version FROM"
                                         " signal_research_bundle_visibility ORDER BY 1, 2")],
    )


async def _desde_cero(c, ciclo=run_certification_cycle) -> tuple[list, list]:
    """Lo que certifica sobre el mismo mundo un certificador con el cursor en 0 y sin tope de tiempo. Se deshace."""
    tr = c.transaction()
    await tr.start()
    try:
        await c.execute("DELETE FROM signal_outcome_final_visibility")
        await c.execute("DELETE FROM signal_research_bundle_visibility")
        while True:
            r = await ciclo(c, batch_size=10_000)
            if not (r.bundles_certified or r.final_outcomes_certified):
                return await _certificados(c)
    finally:
        await tr.rollback()


class _Muerto(Exception):
    """El proceso muere aqui: su cursor se pierde."""


class _Corta:
    """La conexion, que en la sentencia numero `en` se corta por statement_timeout (de verdad) o mata el proceso."""

    def __init__(self, c, en: int = 0, como: str = "corta"):
        self._c, self.en, self.como, self.n, self.sentencias = c, en, como, 0, []

    def __getattr__(self, nombre):
        return getattr(self._c, nombre)

    async def _pasa(self, f, sql, args):
        self.n += 1
        self.sentencias.append((sql, args))
        if self.n == self.en:
            if self.como == "mata":
                raise _Muerto
            await self._c.execute("SET LOCAL statement_timeout = '1ms'")
            await self._c.execute("SELECT pg_sleep(5)")
        return await f(sql, *args)

    async def fetch(self, sql, *args):
        return await self._pasa(self._c.fetch, sql, args)

    async def fetchval(self, sql, *args):
        return await self._pasa(self._c.fetchval, sql, args)

    async def fetchrow(self, sql, *args):
        return await self._pasa(self._c.fetchrow, sql, args)


async def _hasta_vaciar(c, cursor: CertificationCursor, lote: int) -> None:
    for _ in range(400):
        r = await run_certification_cycle(c, batch_size=lote, cursor=cursor)
        if cursor.observaciones.entera and cursor.salidas.entera and not (r.bundles_certified or r.final_outcomes_certified):
            return
    pytest.fail("no acabo una pasada entera en 400 vueltas")


# ----------------------------------------------------------------------------------------------- (a) lo que cuesta
async def _base_estacionaria(c, escala: float = 0.02) -> None:
    """La base a escala de PR 17 con el cambio de version de L56-R puesto: lo de los ultimos 13 dias, version 2 y v3."""
    await senales_a_escala(c, await _reloj(c), escala)
    corte = "(SELECT max(observation_id) * 9 / 10 FROM signal_observation)"
    await c.execute(f"UPDATE signal_outcome SET outcome_version = 2 WHERE observation_id > {corte}")
    await c.execute("UPDATE signal_outcome_final_visibility v SET outcome_version = 2, visibility_version = 3 FROM"
                    " signal_outcome s WHERE s.outcome_id = v.outcome_id AND s.outcome_version = 2")
    await c.execute(f"UPDATE signal_research_bundle_visibility SET outcome_version = 2, visibility_version = 3"
                    f" WHERE observation_id > {corte}")
    await c.execute("VACUUM ANALYZE signal_outcome, signal_observation, signal_outcome_final_visibility,"
                    " signal_research_bundle_visibility, signal_replay_frame, signal_execution_snapshot")


def _lecturas(g: _Corta) -> list[tuple[str, tuple]]:
    return [(s, a) for s, a in g.sentencias
            if s.split(None, 1)[0].upper() in ("SELECT", "WITH") and s.strip() != "SELECT clock_timestamp()"]


async def test_a_la_primera_pasada_cuesta_como_las_demas_y_no_recorre_ninguna_tabla():
    c, esquema = await _abre()
    try:
        await _base_estacionaria(c)
        bloques, planes, cursor = [], [], CertificationCursor()
        for _ in range(3):
            g = _Corta(c)
            await run_certification_cycle(g, cursor=cursor)
            pasada = [(s, await _plan(c, s, a)) for s, a in _lecturas(g)]
            planes += pasada
            bloques.append(sum(_bloques(p) for _, p in pasada))
        filas = await c.fetchval("SELECT max(outcome_id) FROM signal_outcome")
        print(f"\n(a) bloques de las tres primeras pasadas de un proceso: {bloques}; {filas} salidas")
        # con el cursor en 0 la primera tocaba unas 25 veces lo de la segunda
        assert bloques[0] < 4 * bloques[1] + 2_000, bloques
        for sql, plan in planes:
            enteras = [n["Relation Name"] for n in _nodos(plan) if n["Node Type"] == "Seq Scan"]
            assert not enteras, (sql, enteras)
        assert cursor.outcome_id > filas * 0.9
        await _cursor_seguro(c, cursor, "a")
    finally:
        await _fuera(c, esquema)


# --------------------------------------------------------------------------------------- (b) nunca por delante
async def _historia(m: _Mundo, semilla: int, monkeypatch) -> dict[str, int]:
    """Una historia al azar. Comprueba el cursor tras cada arranque y cada pasada, y al final los certificados."""
    az, c = random.Random(semilla), m.c
    await m.vacia()
    monkeypatch.setattr(sv, "_TRAMO_MINIMO", 3)
    monkeypatch.setattr(sv, "_ARRANQUE_CERTIFICADOS", az.choice([1, 5, 2_000]))
    monkeypatch.setattr(sv, "_ARRANQUE_FINALES", az.choice([4, 50_000, 50_000]))
    monkeypatch.setattr(sv, "_VUELTA_SEGUNDOS", az.choice([0, 2.0]))
    lote, tramo = az.choice([3, 11, 500]), az.choice([5, 17, 400])
    cuenta = dict(arranques=0, derivados=0, cortes=0, muertes=0, tardias=0)
    dias: set[int] = set()  # estas no terminan hasta el final: las velas que faltan siete dias
    abierta = None  # (conexion, transaccion) con una observacion sin confirmar
    esquema = await c.fetchval("SELECT current_schema()")

    def proceso() -> CertificationCursor:
        cuenta["arranques"] += 1
        return CertificationCursor(observaciones=sv._Tramos(max(3, tramo // 8)), salidas=sv._Tramos(tramo))

    async def vive(cursor, en=0, como="corta"):
        """Una pasada, quiza cortada o muerta. Da el cursor con el que sigue el proceso."""
        nuevo = not cursor.outcome_id
        try:
            await run_certification_cycle(_Corta(c, en, como), batch_size=lote, cursor=cursor)
        except _Muerto:
            cuenta["muertes"] += 1
            await _cursor_seguro(c, cursor, f"semilla {semilla}, muerto en {en}")
            return proceso()
        except asyncpg.QueryCanceledError:
            cuenta["cortes"] += 1
        cuenta["derivados"] += nuevo and cursor.outcome_id > 0
        await _cursor_seguro(c, cursor, f"semilla {semilla}")
        return cursor

    cursor = proceso()
    try:
        for _ in range(az.randint(6, 14)):
            for _ in range(az.randint(0, 4)):
                await m.nace(evidencia=az.choice([7, 7, 7, 7, 6]), version=az.choice([1, 2, 2, 2]),
                             periodica=az.random() > 0.15, completa=az.random() > 0.05)
            if abierta is None and az.random() < 0.2:
                otra = await asyncpg.connect(_dsn())
                await otra.execute(f'SET search_path TO "{esquema}", public')
                tr = otra.transaction()
                await tr.start()
                await m.nace(c=otra)
                abierta = (otra, tr)
            elif abierta is not None:
                await abierta[1].commit()
                await abierta[0].close()
                abierta = None
                cuenta["tardias"] += 1
            pendientes = [i for i in await m.pendientes() if i not in dias]
            dias.update(i for i in pendientes if az.random() < 0.04)
            quedan = [i for i in pendientes if i not in dias]
            await m.termina(az.sample(quedan, int(len(quedan) * az.random())))
            if abierta is None:  # con una transaccion a medias no pasan horas
                await m.envejece(timedelta(seconds=az.choice([1, 60, 3599, 3600, 3601, 90_000])))
            que = az.random()
            if que < 0.25:
                cursor = proceso()
            elif que < 0.35:  # dos arranques seguidos: el primero muere en su primera pasada
                cursor = await vive(proceso(), az.randint(1, 12), "mata")
            cursor = await vive(cursor, *((az.randint(1, 20), az.choice(["corta", "mata"])) if az.random() < 0.4 else ()))
        if abierta is not None:
            await abierta[1].commit()
            await abierta[0].close()
            abierta = None
        await m.termina(await m.pendientes() if az.random() < 0.8 else [])
        cursor = proceso() if az.random() < 0.7 else cursor
        await _hasta_vaciar(c, cursor, lote)
        assert await _certificados(c) == await _desde_cero(c), f"semilla {semilla}"
    finally:
        if abierta is not None:
            await abierta[0].close()
    return cuenta


@pytest.mark.parametrize("tanda", range(6))
async def test_b_trescientas_historias_certifican_lo_mismo_que_desde_cero(tanda, monkeypatch):
    c, esquema = await _abre()
    try:
        total: dict[str, int] = {}
        for semilla in range(tanda * 50, tanda * 50 + 50):
            for k, v in (await _historia(_Mundo(c), semilla, monkeypatch)).items():
                total[k] = total.get(k, 0) + v
        print(f"\n(b) tanda {tanda}: {total}")
        assert all(total.values()), total  # cada cosa paso alguna vez: si no, la prueba no diria nada
    finally:
        await _fuera(c, esquema)


async def _mundo_con_certificado(m: _Mundo, version: int = 2) -> tuple[list[int], CertificationCursor]:
    """Tres observaciones viejas; la primera salida de la primera sigue pendiente y todo lo demas, certificado."""
    for _ in range(3):
        await m.nace(version=version)
    await m.envejece(timedelta(hours=5))
    salidas = await m.pendientes()
    await m.termina(salidas[1:])
    await _hasta_vaciar(m.c, CertificationCursor(), 500)
    await m.envejece(timedelta(hours=2))
    return salidas, CertificationCursor()


async def test_b_pendiente_de_dias_y_final_tarde_despues_de_un_arranque():
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        salidas, cursor = await _mundo_con_certificado(m)
        await run_certification_cycle(c, cursor=cursor)
        assert cursor.outcome_id == salidas[0]  # la primera abierta, no el certificado mas alto
        # termina, el proceso muere sin certificarla y pasan tres dias: la encuentra por su hora de final
        await m.termina(salidas[:1])
        await m.envejece(timedelta(days=3))
        assert await sv._arranque_salidas(c) == salidas[0]
        await run_certification_cycle(c, cursor=CertificationCursor())
        assert await _certificados(c) == await _desde_cero(c)
    finally:
        await _fuera(c, esquema)


@pytest.mark.parametrize("desfase, dentro", [(timedelta(0), True), (timedelta(microseconds=1), False)])
async def test_b_el_margen_al_microsegundo(desfase, dentro):
    """finalized_at justo en V - margen entra en la busqueda; un microsegundo antes, no (y V lo habria visto)."""
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        salidas, _ = await _mundo_con_certificado(m)
        await m.termina(salidas[:1])
        visto = await c.fetchval("SELECT verified_visible_at FROM signal_outcome_final_visibility ORDER BY outcome_id DESC LIMIT 1")
        await c.execute("UPDATE signal_outcome SET finalized_at = $1 WHERE outcome_id = $2", visto - MARGEN - desfase, salidas[0])
        assert (await sv._arranque_salidas(c) == salidas[0]) is dentro
    finally:
        await _fuera(c, esquema)


async def test_b_un_certificado_de_otro_contrato_no_dice_nada():
    """Un codigo anterior a la version 2 del resultado solo escribe certificados v2: por debajo pueden quedar finales
    de la version 2 que nadie miro. Sin certificados de la version vigente se empieza en 0."""
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        await m.nace(version=2)
        olvidadas = await m.pendientes()
        await _mundo_con_certificado(m, version=1)
        await c.execute("DELETE FROM signal_outcome_final_visibility WHERE visibility_version = 3")
        await c.execute("DELETE FROM signal_research_bundle_visibility WHERE visibility_version = 3")
        await m.termina(olvidadas)
        await m.envejece(timedelta(days=1))
        assert (await sv._arranque_salidas(c), await sv._arranque_observaciones(c)) == (0, 0)
        await _hasta_vaciar(c, CertificationCursor(), 500)
        assert await _certificados(c) == await _desde_cero(c)
    finally:
        await _fuera(c, esquema)


async def test_b_un_certificado_con_la_hora_por_venir_no_se_usa():
    """El reloj iba adelantado, se certifico y se corrigio: lo que termina despues parece anterior a ese certificado."""
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        salidas, _ = await _mundo_con_certificado(m)
        for t in ("signal_outcome_final_visibility", "signal_research_bundle_visibility"):
            await c.execute(f"UPDATE {t} SET verified_visible_at = clock_timestamp() + interval '3 hours'")
        await m.termina(salidas[:1])
        assert (await sv._arranque_salidas(c), await sv._arranque_observaciones(c)) == (0, 0)
    finally:
        await _fuera(c, esquema)


async def test_b_la_que_confirma_tarde_no_queda_por_debajo_del_arranque():
    """x toma su id y no confirma; y, posterior, confirma y se certifica; el proceso muere; arranca otro; x confirma."""
    c, esquema = await _abre()
    otra = await asyncpg.connect(_dsn())
    try:
        await _mundo_con_certificado(_Mundo(c))
        await otra.execute(f'SET search_path TO "{esquema}", public')
        tr = otra.transaction()
        await tr.start()
        x = await _nueva_observacion(otra, 1, None)
        await otra.execute("UPDATE signal_outcome SET outcome_version = 2 WHERE observation_id = $1", x)
        y = await _nueva_observacion(c, 2, None)
        await c.execute("UPDATE signal_outcome SET outcome_version = 2 WHERE observation_id = $1", y)
        await _Mundo(c).termina([r[0] for r in await c.fetch("SELECT outcome_id FROM signal_outcome WHERE observation_id = $1", y)])
        await _hasta_vaciar(c, CertificationCursor(), 500)
        assert await c.fetchval("SELECT count(*) FROM signal_outcome_final_visibility v JOIN signal_outcome s USING"
                                " (outcome_id) WHERE s.observation_id = $1", y) == 8
        cursor = CertificationCursor()  # otro proceso, con x aun sin confirmar
        await run_certification_cycle(c, cursor=cursor)
        assert 0 < cursor.observation_id <= x
        await tr.commit()
        await _Mundo(c).termina([r[0] for r in await c.fetch("SELECT outcome_id FROM signal_outcome WHERE observation_id = $1", x)])
        await _hasta_vaciar(c, cursor, 500)
        assert await _certificados(c) == await _desde_cero(c)
    finally:
        await otra.close()
        await _fuera(c, esquema)


async def test_b_con_demasiadas_finales_desde_el_certificado_se_recorre_todo(monkeypatch):
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        salidas, _ = await _mundo_con_certificado(m)
        await m.termina(salidas[:1])
        # 24 finales desde el certificado menos el margen: con el tope justo no se sabe si hay mas
        for tope, espera in ((24, 0), (25, salidas[0])):
            monkeypatch.setattr(sv, "_ARRANQUE_FINALES", tope)
            assert await sv._arranque_salidas(c) == espera
    finally:
        await _fuera(c, esquema)


# ----------------------------------------------------------------------------------------------- (c) por tramos
async def _mundo_sin_certificados(m: _Mundo) -> None:
    for i in range(12):
        await m.nace(version=1 + i % 2)
    pendientes = await m.pendientes()
    await m.termina([i for i in pendientes if i not in (37, 60)])
    await m.envejece(timedelta(days=2))


@pytest.mark.parametrize("con_arranque", [False, True])
async def test_c_un_corte_en_cada_consulta_no_adelanta_el_cursor_ni_pierde_nada(con_arranque, monkeypatch):
    monkeypatch.setattr(sv, "_TRAMO_MINIMO", 3)
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        await _mundo_sin_certificados(m)
        if con_arranque:
            await _hasta_vaciar(c, CertificationCursor(), 500)
            await m.nace()
            await m.termina([37, *(await m.pendientes())[-8:]])

        def proceso():
            return CertificationCursor(observaciones=sv._Tramos(5), salidas=sv._Tramos(30))

        async def prueba(en: int) -> tuple[int, bool]:
            tr = c.transaction()
            await tr.start()
            try:
                g, cursor, cortada = _Corta(c, en), proceso(), False
                try:
                    await run_certification_cycle(g, cursor=cursor)
                except asyncpg.QueryCanceledError:
                    cortada = True
                await _cursor_seguro(c, cursor, f"corte en {en}")
                await _hasta_vaciar(c, cursor, 500)
                assert await _certificados(c) == await _desde_cero(c), en
                return g.n, cortada
            finally:
                await tr.rollback()

        total, _ = await prueba(0)
        assert total > 20
        for en in range(1, total + 1):
            assert (await prueba(en))[1], en
        print(f"\n(c) {total} consultas, una pasada cortada en cada una (con arranque: {con_arranque})")
    finally:
        await _fuera(c, esquema)


async def test_c_avanza_aunque_se_corte_siempre_un_tramo_grande(monkeypatch):
    """Una base que no puede con mas de 20 salidas por consulta: cada corte encoge el tramo y lo recorrido se guarda."""
    monkeypatch.setattr(sv, "_TRAMO_MINIMO", 3)
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        await _mundo_sin_certificados(m)

        class Lenta(_Corta):
            async def fetch(self, sql, *args):
                if "signal_outcome_final_visibility" in sql and "INSERT" not in sql and args[5] - args[4] > 20:
                    self.en = self.n + 1
                return await super().fetch(sql, *args)

        cursor, cortes, recorrido = CertificationCursor(salidas=sv._Tramos(200)), 0, [0]
        for _ in range(12):
            try:
                await run_certification_cycle(Lenta(c), cursor=cursor)
            except asyncpg.QueryCanceledError:
                cortes += 1
            await _cursor_seguro(c, cursor, "lenta")
            recorrido.append(cursor.outcome_id)
        assert 2 <= cortes <= 3 and recorrido == sorted(recorrido)
        assert await _certificados(c) == await _desde_cero(c)
    finally:
        await _fuera(c, esquema)


async def test_c_la_vuelta_se_corta_por_tiempo_solo_donde_lo_recorrido_queda_en_el_cursor(monkeypatch):
    monkeypatch.setattr(sv, "_VUELTA_SEGUNDOS", 0)
    c, esquema = await _abre()
    try:
        m = _Mundo(c)
        await _mundo_sin_certificados(m)  # abiertas: 37 y 60, de 96
        cursor = CertificationCursor(observaciones=sv._Tramos(100), salidas=sv._Tramos(10))
        visto = []
        for _ in range(4):
            await run_certification_cycle(c, cursor=cursor)
            visto.append((cursor.outcome_id, cursor.salidas.entera))
        # tres vueltas de un tramo; la cuarta topa con la 37 y sigue hasta el final
        assert visto == [(10, False), (20, False), (30, False), (37, True)]
        assert await _certificados(c) == await _desde_cero(c)
    finally:
        await _fuera(c, esquema)


async def test_c_los_huecos_de_ids_se_saltan_sin_dejar_atras_lo_que_aun_no_se_ve(monkeypatch):
    """En 140 hay 85 ids por salida: por tramos de ids seguidos, recorrerlo todo eran miles de consultas vacias. El hueco se
    salta, y el cursor solo lo cruza si detras hay una fila vieja: x tiene sus ids en el hueco y todavia no ha confirmado."""
    monkeypatch.setattr(sv, "_TRAMO_MINIMO", 3)
    c, esquema = await _abre()
    otra = await asyncpg.connect(_dsn())
    try:
        m = _Mundo(c)

        async def hueco():
            await c.execute("SELECT setval(q, nextval(q) + 50000000) FROM (SELECT pg_get_serial_sequence('signal_outcome',"
                            " 'outcome_id')::regclass AS q) s")

        await m.nace()
        await hueco()
        await m.nace()
        await m.termina(await m.pendientes())
        await m.envejece(timedelta(days=2))
        viejas = await c.fetchval("SELECT max(outcome_id) FROM signal_outcome")
        await hueco()
        await otra.execute(f'SET search_path TO "{esquema}", public')
        tr = otra.transaction()
        await tr.start()
        x = await m.nace(c=otra)
        await hueco()
        y = await m.nace()
        await m.termina(await m.pendientes())
        g, cursor = _Corta(c), CertificationCursor(salidas=sv._Tramos(4))
        async with asyncio.timeout(60):
            await run_certification_cycle(g, cursor=cursor)
        assert cursor.salidas.entera and g.n < 100, g.n
        assert cursor.outcome_id == viejas + 1  # cruzo el primer hueco y no el segundo: ahi esta x
        assert await c.fetchval("SELECT count(*) FROM signal_outcome_final_visibility v JOIN signal_outcome s USING"
                                " (outcome_id) WHERE s.observation_id = $1", y) == 8
        await tr.commit()
        assert viejas < await c.fetchval("SELECT min(outcome_id) FROM signal_outcome WHERE observation_id = $1", x)
        await m.termina(await m.pendientes())
        async with asyncio.timeout(60):
            await _hasta_vaciar(c, cursor, 500)
        assert await _certificados(c) == await _desde_cero(c)
    finally:
        await otra.close()
        await _fuera(c, esquema)


def test_c_el_tramo_se_encoge_y_vuelve_a_crecer():
    t = sv._Tramos(100_000)
    t.cortado()
    assert (t.tamano, t.maximo) == (25_000, 50_000)
    t.tardo(sv._TERCIO_DEL_TOPE_SEGUNDOS / 2 + 0.01)
    assert t.tamano == 12_500
    t.tardo(sv._TERCIO_DEL_TOPE_SEGUNDOS / 2)
    assert t.tamano == 12_500
    for _ in range(9):
        t.tardo(0.1)
    assert t.tamano == 50_000  # la mitad del que se corto, y no el que se corto
    for _ in range(9):
        t.cortado()
    assert t.tamano == sv._TRAMO_MINIMO


def test_c_el_tercio_es_el_del_tope_de_la_aplicacion():
    fuente = (Path(sv.__file__).parent / "db.py").read_text(encoding="utf-8")
    (tope,) = re.findall(r'"statement_timeout": "(\d+)s"', fuente)
    assert int(tope) / 3 == sv._TERCIO_DEL_TOPE_SEGUNDOS

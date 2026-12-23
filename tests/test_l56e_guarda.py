"""L56-E · la guarda de la vuelta atras: una fila de la version 2 solo se termina con la regla de la version 2.

El codigo anterior a la version 2 termina toda pendiente desde signal_observation.reference_price. El disparador
signal_outcome_regla_de_su_version la deja pendiente y la manda 15 min atras en la cola; con el codigo de hoy no cambia ni
una fila. (Con el codigo anterior DE VERDAD, como proceso y varias horas, esta medido en la nota de entrega.)"""

import asyncio
import itertools
import random
import re
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
import test_l56r_resultado_v2 as v2
import test_signal_outcomes_postgres as pg

from app import signal_execution
from app import signal_outcomes as so

GUARDA = v2.ESQUEMA.split("-- L56-E guarda >>>", 1)[1].split("-- <<< L56-E guarda", 1)[0]
MARGEN = timedelta(minutes=15)


def _hace_dos_horas() -> datetime:
    """Al empezar un minuto: las observaciones de una prueba, separadas segundos, comparten ventana y velas."""
    return (datetime.now(UTC) - timedelta(hours=2)).replace(second=0, microsecond=0)


async def _base(con_guarda: bool = True):
    c, esquema = await pg._setup()
    if con_guarda:
        await c.execute(GUARDA)
    return c, esquema


async def _codigo_anterior(c, limite: int = 128) -> int:
    """Una pasada del materializador anterior a L56-R: misma cola, partida reference_price, sin mirar la version."""
    ahora = await c.fetchval("SELECT clock_timestamp()")
    tareas = await c.fetch(
        """SELECT o.*, s.reference_price, s.direction FROM signal_outcome o JOIN signal_observation s USING (observation_id)
           WHERE o.status='pending' AND o.due_at <= $1 AND o.next_attempt_at <= $1
           ORDER BY o.next_attempt_at, o.due_at, o.outcome_id FOR UPDATE OF o SKIP LOCKED LIMIT $2""", ahora, limite)
    for f in tareas:
        if f["reference_price"] is None:
            await so._finalize_not_evaluable(c, f["outcome_id"], now=ahora, reason="missing_reference_price", bars_found=0)
            continue
        velas = await c.fetch("SELECT high, low, close FROM ohlcv WHERE interval='1min' AND ts >= $1 AND ts < $2 ORDER BY ts",
                              f["window_start"], f["window_end"])
        if len(velas) == f["horizon_minutes"]:
            await so._finalize_evaluated(
                c, f["outcome_id"], now=ahora, entry_price=f["reference_price"], bars_found=len(velas),
                metrics=so.compute_path_metrics(f["reference_price"], f["direction"], velas))
        elif ahora >= f["due_at"] + so.MISSING_DATA_FINAL_GRACE:
            await so._finalize_not_evaluable(c, f["outcome_id"], now=ahora, bars_found=len(velas),
                                             reason="incomplete_exact_ohlcv_path_after_grace")
        else:
            await so._defer_missing_path(c, f["outcome_id"], now=ahora, bars_found=len(velas))
    return len(tareas)


async def _pon_libro(c, oid: int, *foto) -> None:
    await c.execute("DELETE FROM signal_execution_snapshot WHERE observation_id=$1", oid)
    if foto:
        await c.execute("INSERT INTO signal_execution_snapshot VALUES($1,'binance',$2,$3,$4)", oid, *foto)


@pytest.mark.asyncio
async def test_el_codigo_anterior_no_termina_una_de_la_2_con_su_regla_y_la_pasada_ni_se_para_ni_da_vueltas(monkeypatch):
    c, esquema = await _base()
    try:
        t = _hace_dos_horas()
        # Lo que hay en el libro de Binance (el ultimo cruce es siempre 100,05) y si la fila tiene ultimo cruce.
        casos = {"otro": 100.0, "igual": 100.05, "sin_cruce": 100.0, "caducado": ("stale", "viejo", 100.05),
                 "cruzado": ("error", "crossed_or_missing_best_quotes", None), "ausente": (), "de_bybit": ()}
        ids = {}
        for i, (nombre, libro) in enumerate(casos.items()):
            for version in (1, 2):
                en = t + timedelta(seconds=2 * i + version)
                oid = ids[nombre, version] = await pg._obs(
                    c, en, mid_px=100.0, reference_price=None if nombre == "sin_cruce" else 100.05)
                await _pon_libro(c, oid, *(("valid", None, libro) if isinstance(libro, float) else libro))
                if nombre == "de_bybit":
                    await c.execute("INSERT INTO signal_execution_snapshot VALUES($1,'bybit','valid',NULL,100.05)", oid)
                await v2._programa(c, monkeypatch, oid, en, version)
        await v2._velas_planas(c, so.outcome_window(t, 3).start, 100.5)
        antes = datetime.now(UTC)
        rondas = [await _codigo_anterior(c, 5) for _ in range(5)]
        assert rondas == [5, 5, 4, 0, 0]  # cada fila se coge una vez: lo rechazado no vuelve en esta tanda
        g = await v2._guardadas(c)
        assert {n for n in casos if g[ids[n, 1]]["status"] != "pending"} == set(casos)  # la version 1, como siempre
        for nombre in casos:
            f = g[ids[nombre, 2]]
            if nombre == "igual":  # el ultimo cruce ES el punto medio de su libro: la misma cifra con las dos reglas
                assert (f["status"], f["entry_reference_price"]) == ("evaluated", 100.05)
                continue
            assert (f["status"], f["attempts"], f["last_attempt_at"], f["finalized_at"], f["final_reason"]) == (
                "pending", 1, None, None, None), nombre
            assert [f[k] for k in v2.CIFRAS] == [None] * len(v2.CIFRAS), nombre
            assert antes + MARGEN <= f["next_attempt_at"] <= datetime.now(UTC) + MARGEN, nombre
        # Vuelve el codigo de hoy y las termina con la regla 2.
        await c.execute("UPDATE signal_outcome SET next_attempt_at=due_at WHERE status='pending'")
        await so.materialize_due_signal_outcomes(c)
        g = await v2._guardadas(c)
        assert {n: (g[ids[n, 2]]["entry_reference_price"], g[ids[n, 2]]["final_reason"]) for n in casos} == {
            "otro": (100.0, None), "igual": (100.05, None), "sin_cruce": (100.0, None),
            "caducado": (None, "own_market_book_stale:viejo"),
            "cruzado": (None, "own_market_book_error:crossed_or_missing_best_quotes"),
            "ausente": (None, "own_market_book_missing"), "de_bybit": (None, "own_market_book_missing")}
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
@pytest.mark.parametrize("libro,acaba", [(True, "not_evaluable"), (False, "pending")])
async def test_con_las_velas_perdidas_el_codigo_anterior_solo_termina_la_que_tiene_libro(monkeypatch, libro, acaba):
    """A los 7 dias sin velas las dos reglas dicen «trayectoria incompleta» si hay libro; sin el, la 2 dice que falta."""
    c, esquema = await _base()
    try:
        t = datetime.now(UTC) - timedelta(days=8)
        oid = await pg._obs(c, t, mid_px=100.0 if libro else None)
        await v2._programa(c, monkeypatch, oid, t, 2)
        await _codigo_anterior(c)
        assert (await v2._guardadas(c))[oid]["status"] == acaba
    finally:
        await pg._teardown(c, esquema)


async def _escenario(c, monkeypatch, n: int, semilla: int) -> None:
    azar, t0 = random.Random(semilla), _hace_dos_horas() - timedelta(days=2)  # vencidas y sin llegar a los 7 dias que las cierran
    await v2._velas_planas(c, t0, 100.0, 3 * n + 10)
    for i in range(n):
        t = t0 + timedelta(minutes=3 * i, microseconds=azar.randrange(1_000_000))
        oid = await pg._obs(c, t, direction=azar.choice(["long", "short", "neutral", "unavailable"]),
                            reference_price=azar.choice([None, 100 + azar.random()]))
        # Un punto medio como los de verdad: (compra + venta) / 2, con todas las cifras del doble.
        medio = (azar.uniform(1e-3, 1e5) + azar.uniform(1e-3, 1e5)) / 2
        await _pon_libro(c, oid, *azar.choice([
            ("valid", None, medio), ("valid", None, medio), ("stale", "viejo", medio), ("error", "cruzado", None), ()]))
        await v2._programa(c, monkeypatch, oid, t, azar.choice([1, 2, 2]))
        if azar.random() < 0.1:
            await c.execute("DELETE FROM ohlcv WHERE ts=$1", so.outcome_window(t, 3).start)


@pytest.mark.asyncio
async def test_con_el_codigo_de_hoy_la_guarda_no_cambia_ni_una_fila(monkeypatch):
    salidas = []
    for con_guarda in (False, True):
        c, esquema = await _base(con_guarda)
        try:
            await _escenario(c, monkeypatch, 150, 56)
            for _ in range(3):
                await so.materialize_due_signal_outcomes(c)
            salidas.append([tuple(f) for f in await c.fetch(
                "SELECT outcome_id, outcome_version, status, attempts, bars_found, final_reason, " + ", ".join(v2.CIFRAS)
                + ", next_attempt_at=last_attempt_at, finalized_at IS NULL FROM signal_outcome ORDER BY 1")])
        finally:
            await pg._teardown(c, esquema)
    assert salidas[0] == salidas[1]
    assert {(f[1], f[2]) for f in salidas[1]} == set(itertools.product((1, 2), ("evaluated", "not_evaluable", "pending")))


@pytest.mark.asyncio
async def test_el_punto_medio_llega_entero_del_libro_a_la_fila(monkeypatch):
    """La guarda compara dobles por igualdad: un solo redondeo por el camino dejaria una fila buena pendiente siempre."""
    c, esquema = await _base()
    try:
        ahora, azar, t = datetime(2026, 12, 21, tzinfo=UTC), random.Random(15), _hace_dos_horas()
        medios = [0.1 + 0.2, 1 / 3, 87654.123456789012345, 1e-9 / 3, 5e-324, 1.7976931348623157e308]
        for _ in range(60):
            compra = round(azar.uniform(0.001, 99999), azar.randrange(1, 9))
            foto = v2._libro(ahora, edad=1, bid=compra + 1, ask=azar.choice([compra + 1, compra + 1 + azar.random()]))
            assert foto["status"] == "valid"  # tambien con compra = venta
            medios.append(foto["mid_px"])
        for i, medio in enumerate(medios):
            oid = await pg._obs(c, t + timedelta(milliseconds=i), reference_price=100.0, mid_px=medio)
            await v2._programa(c, monkeypatch, oid, t, 2)
        await v2._velas_planas(c, so.outcome_window(t, 3).start, 100.0)
        # Las dos puntas del rango no dan un retorno finito; se miran sin pasar por el materializador.
        extremos = set(medios[4:6])
        for f in await c.fetch("SELECT o.outcome_id, l.mid_px FROM signal_outcome o JOIN signal_execution_snapshot l"
                               " USING (observation_id)"):
            if f["mid_px"] in extremos:
                assert await so._finalize_evaluated(c, f["outcome_id"], now=ahora, entry_price=f["mid_px"], bars_found=3,
                                                    metrics=so.compute_path_metrics(100.0, "long", [
                                                        {"high": 1, "low": 1, "close": 1}]))
        await so.materialize_due_signal_outcomes(c)
        g = await v2._guardadas(c)
        assert [f["entry_reference_price"] for _, f in sorted(g.items())] == medios
        assert {f["status"] for f in g.values()} == {"evaluated"}
        # La cifra vecina, a un solo escalon del doble, ya no es su precio.
        oid = await pg._obs(c, t + timedelta(seconds=5), mid_px=0.1 + 0.2)
        await v2._programa(c, monkeypatch, oid, t, 2)
        fila = (await v2._guardadas(c))[oid]["outcome_id"]
        await so._finalize_evaluated(c, fila, now=ahora, entry_price=0.3, bars_found=3, metrics=so.compute_path_metrics(
            0.3, "long", [{"high": 1, "low": 1, "close": 1}]))
        assert (await v2._guardadas(c))[oid]["status"] == "pending"
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_la_foto_del_libro_que_llega_despues_no_cambia_lo_juzgado(monkeypatch):
    c, esquema = await _base()
    try:
        t = _hace_dos_horas()
        antes, durante = [await pg._obs(c, t + timedelta(seconds=i)) for i in (0, 1)]
        for oid in (antes, durante):
            await _pon_libro(c, oid)
            await v2._programa(c, monkeypatch, oid, t, 2)
        await v2._velas_planas(c, so.outcome_window(t, 3).start, 100.0)
        original = so._finalize_not_evaluable

        async def con_la_foto_en_medio(conn, outcome_id, **k):  # la foto entra entre leer el libro y escribir el resultado
            await conn.execute("INSERT INTO signal_execution_snapshot SELECT observation_id,'binance','valid',NULL,100"
                               " FROM signal_outcome WHERE outcome_id=$1 AND observation_id=$2", outcome_id, durante)
            return await original(conn, outcome_id, **k)

        monkeypatch.setattr(so, "_finalize_not_evaluable", con_la_foto_en_medio)
        hecho = await so.materialize_due_signal_outcomes(c)
        assert hecho.finalized_not_evaluable == 2
        await c.execute("INSERT INTO signal_execution_snapshot VALUES($1,'binance','valid',NULL,100)", antes)
        assert (await so.materialize_due_signal_outcomes(c)).selected == 0
        assert {f["final_reason"] for f in (await v2._guardadas(c)).values()} == {"own_market_book_missing"}
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_corre_despues_de_la_guarda_de_filas_finales_y_no_tapa_sus_excepciones(monkeypatch):
    c, esquema = await _base()
    try:
        orden = [f[0] for f in await c.fetch(
            "SELECT tgname FROM pg_trigger WHERE tgrelid='signal_outcome'::regclass AND NOT tgisinternal"
            " AND tgtype & 1 = 1 AND tgtype & 2 = 2 AND tgtype & 16 = 16 ORDER BY tgname")]
        assert orden == ["signal_outcome_guard_update_delete", "signal_outcome_regla_de_su_version"]
        t = _hace_dos_horas()
        oid = await pg._obs(c, t, mid_px=None)
        await v2._programa(c, monkeypatch, oid, t, 2)
        # Un cierre con la regla que no es Y con la identidad tocada: excepcion, no un rechazo callado.
        malo = "UPDATE signal_outcome SET status='not_evaluable', finalized_at=now(), final_reason='missing_reference_price'"
        with pytest.raises(pg.asyncpg.PostgresError, match="scheduling identity is immutable"):
            await c.execute(malo + ", due_at=due_at + interval '1 minute'")
        assert await c.execute(malo) == "UPDATE 1"
        assert (await v2._guardadas(c))[oid]["status"] == "pending"
        await so.materialize_due_signal_outcomes(c)  # todavia en espera: no la coge
        await c.execute("UPDATE signal_outcome SET next_attempt_at=due_at")
        await so.materialize_due_signal_outcomes(c)
        final = await v2._guardadas(c)
        assert final[oid]["status"] == "not_evaluable"
        with pytest.raises(pg.asyncpg.PostgresError, match="final signal_outcome rows are immutable"):
            await c.execute(malo)
        assert await v2._guardadas(c) == final
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_el_plazo_de_15_minutos_en_el_borde_y_con_el_reloj_hacia_atras(monkeypatch):
    c, esquema = await _base()
    try:
        t = datetime(2026, 12, 21, 10, tzinfo=UTC)
        oid = await pg._obs(c, t, mid_px=None)
        await v2._programa(c, monkeypatch, oid, t, 2)
        await v2._velas_planas(c, so.outcome_window(t, 3).start, 100.0)
        # Un reloj plantado: la sesion encuentra este clock_timestamp antes que el de PostgreSQL, y la guarda tambien.
        await c.execute("CREATE TABLE reloj(t timestamptz); INSERT INTO reloj VALUES (now());"
                        "CREATE FUNCTION clock_timestamp() RETURNS timestamptz LANGUAGE sql AS 'SELECT t FROM reloj'")
        await c.execute(f'SET search_path TO "{esquema}", pg_catalog, public')

        async def a_las(cuando):
            await c.execute("UPDATE reloj SET t=$1", cuando)
            return await _codigo_anterior(c)

        doce = datetime(2026, 12, 21, 12, tzinfo=UTC)
        micro = timedelta(microseconds=1)
        assert await a_las(doce) == 1
        assert (await v2._guardadas(c))[oid]["next_attempt_at"] == doce + MARGEN
        assert [await a_las(x) for x in (doce + MARGEN - micro, doce - timedelta(hours=1), doce + MARGEN)] == [0, 0, 1]
        fila = (await v2._guardadas(c))[oid]
        assert (fila["status"], fila["attempts"], fila["next_attempt_at"]) == ("pending", 2, doce + 2 * MARGEN)
    finally:
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_dos_pasadas_a_la_vez_y_una_que_muere_a_mitad(monkeypatch):
    c, esquema = await _base()
    otra = await pg.asyncpg.connect(pg._dsn())
    try:
        await otra.execute(f'SET search_path TO "{esquema}", public')
        t = _hace_dos_horas()
        for i in range(12):
            en = t + timedelta(seconds=i)
            oid = await pg._obs(c, en, reference_price=100.05, mid_px=100.0)
            await v2._programa(c, monkeypatch, oid, en, 1 + i % 2)
        await v2._velas_planas(c, so.outcome_window(t, 3).start, 100.5)
        # La que muere a mitad (reinicio del colector): no deja nada, ni siquiera el aplazamiento.
        intacta = await v2._guardadas(c)
        muere = c.transaction()
        await muere.start()
        assert await _codigo_anterior(c, 8) == 8
        await muere.rollback()
        assert await v2._guardadas(c) == intacta
        # Las dos a la vez, la anterior y la de hoy: cada una coge filas distintas y nadie espera a nadie.
        una = c.transaction()
        await una.start()
        assert await _codigo_anterior(c, 6) == 6
        hoy = await asyncio.wait_for(so.materialize_due_signal_outcomes(otra), 30)
        assert (hoy.selected, hoy.evaluated) == (6, 6)
        await una.commit()
        g = await v2._guardadas(c)
        cuenta = Counter((f["outcome_version"], f["status"], f["entry_reference_price"]) for f in g.values())
        assert cuenta == {(1, "evaluated", 100.05): 6, (2, "pending", None): 3, (2, "evaluated", 100.0): 3}
    finally:
        await otra.close()
        await pg._teardown(c, esquema)


@pytest.mark.asyncio
async def test_aplicarla_otra_vez_no_cambia_nada_y_el_plazo_es_el_del_codigo():
    c, esquema = await _base()
    avisos = []
    try:
        c.add_log_listener(lambda _, m: avisos.append(str(m)))
        await c.execute(GUARDA)
        await asyncio.sleep(0)
        assert not [a for a in avisos if "esquema_ddl: aplica" in a]
        assert re.findall(r"interval '(\d+) minutes'", GUARDA) == [str(int(so.MISSING_DATA_RETRY.total_seconds() // 60))]
        assert GUARDA.count("lock_timeout = '10s'") == 1
        # Una version nueva de la regla necesita su brazo en la guarda: que no se quede atras en silencio.
        assert re.findall(r"NEW\.outcome_version = (\d+)", GUARDA) == [str(so.OUTCOME_VERSION)]
        assert signal_execution.EXECUTION_EXCHANGES[0] == so.OUTCOME_PRICE_EXCHANGE and "'binance'" in GUARDA
    finally:
        await pg._teardown(c, esquema)

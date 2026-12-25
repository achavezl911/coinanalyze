"""SEN-1 (OJO6-09 y OJO6-10) · las cifras de la señal salen de UNA regla, la que hoy se escribe, se mezclen como se mezclen las dos en la
ventana. El juez es la misma ruta con las filas de la otra regla BORRADAS: tienen que dar lo mismo. Todo por los lectores de verdad."""

import asyncio
import json
import random
import re
from datetime import UTC, datetime, timedelta

import pytest
from slc_base import S, mercado
from test_signal_attribution_postgres import (
    _evidence,
    _insert_evaluated_outcome,
    _insert_observation,
)

from app import signal_replay, signal_walk_forward
from app.rutas import comun, contexto
from app.signal_outcomes import outcome_rows_sql
from scripts.calibrate_signals import solo_regla_vigente

HOY, AYER = signal_replay.SCALP_SIGNAL_LOGIC_VERSION, "scalp-summary-v2"
TABLAS = ("signal_observation", "signal_outcome", "signal_execution_snapshot", "ohlcv")
NO_SON_CIFRAS = ("ventana_pedida_desde", "ventana_pedida_hasta", "as_of", "motivo", "lectura", "dias")


async def _siembra(c, reglas: list[str], *, azar: random.Random) -> datetime:
    """Una hora por regla, de la mas vieja a la mas nueva: un largo (o corto), a veces su minuto siguiente vivo, y un «No Trade» plano."""
    ahora = (await c.fetchval("SELECT now()")).replace(minute=20, second=30, microsecond=0)
    primera = ahora - timedelta(hours=len(reglas) + 5)
    for h, regla in enumerate(reglas):
        lado = azar.choice(("long", "short"))
        minutos = [(lado, True)] * azar.choice((1, 1, 2)) + [("neutral", False)]
        for m, (direccion, actua) in enumerate(minutos):
            t = primera + timedelta(hours=h, minutes=m)
            rinde = (3.0 if regla == AYER else 0.5) + azar.uniform(-0.2, 0.2) if actua else 0.0
            oid = await _insert_observation(
                c, observed_at=t, symbol=S, state="Long Pullback" if actua else "No Trade", direction=direccion,
                actionable=actua, evidence=_evidence(imbalance_l5=0.5), logic_version=regla)
            await _insert_evaluated_outcome(c, oid, t, horizon=60, market_return=rinde, directional_return=rinde if actua else None,
                                            mfe=5.0 if actua else None, mae=5.0 if actua else None)
    await c.execute("UPDATE signal_outcome SET outcome_version=2")
    return primera


async def _lee(c) -> tuple[dict, dict]:
    contexto._BASE_RATE_CACHE.clear()
    comun._PERSISTENCIA_CACHE.clear()
    try:
        return await contexto.signal_base_rate(c, S), await comun.scalp_persistence(c, S)
    finally:
        contexto._BASE_RATE_CACHE.clear()
        comun._PERSISTENCIA_CACHE.clear()


def _cifras(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in NO_SON_CIFRAS}


def _reparto(de_hoy: int, de_ayer: int, orden: str, azar: random.Random) -> list[str]:
    reglas = [AYER] * de_ayer + [HOY] * de_hoy
    if orden == "al_reves":
        return reglas[::-1]
    if orden == "barajadas":
        azar.shuffle(reglas)
    return reglas


@pytest.mark.asyncio
@pytest.mark.parametrize("orden", ["seguidas", "al_reves", "barajadas"])
@pytest.mark.parametrize(("de_hoy", "de_ayer"), [(0, 32), (1, 31), (29, 3), (30, 1), (30, 30), (31, 4), (34, 0)])
async def test_mezcladas_dan_lo_que_da_la_vigente_sola(orden, de_hoy, de_ayer):
    azar = random.Random(f"{orden}-{de_hoy}-{de_ayer}")
    async with mercado(*TABLAS) as c:
        await _siembra(c, _reparto(de_hoy, de_ayer, orden, azar), azar=azar)
        tasa, dura = await _lee(c)
        await c.execute("DELETE FROM signal_outcome o USING signal_observation s"
                        " WHERE s.observation_id=o.observation_id AND s.logic_version<>$1", HOY)
        await c.execute("DELETE FROM signal_observation WHERE logic_version<>$1", HOY)
        sola, dura_sola = await _lee(c)
    assert _cifras(tasa) == _cifras(sola)
    assert _cifras(dura) == _cifras(dura_sola)
    # el borde exacto: 29 bloques son pocos y 30 no; lo mismo con los episodios de la persistencia
    assert tasa["available"] is dura["available"] is (de_hoy >= 30)
    dice = tasa["lectura"] if de_hoy >= 30 else tasa["motivo"]
    assert f"regla {HOY}" in dice and AYER not in json.dumps([tasa, dura])
    if de_hoy < 30:
        assert tasa["motivo"].startswith(f"pocos casos: {de_hoy} bloques de 60 min")
        assert dura["motivo"].startswith(f"pocos casos: {de_hoy} episodios")
    else:
        assert 0.2 < tasa["ventaja_bruta_pct"] < 0.8  # 3,0 rinde la de ayer


@pytest.mark.asyncio
async def test_dice_desde_cuando_rige_y_la_ventana_publicada_solo_tiene_esa_regla():
    azar = random.Random(9)
    async with mercado(*TABLAS) as c:
        primera = await _siembra(c, [AYER] * 6 + [HOY] * 32, azar=azar)
        cambio = primera + timedelta(hours=6)
        tasa, dura = await _lee(c)
        assert tasa["ventana_pedida_desde"] == tasa["arco_desde"] == cambio.isoformat()
        assert f"regla {HOY} desde el {cambio.astimezone(UTC):%Y-%m-%d %H:%M} UTC ·" in tasa["lectura"]
        # K95 corre BASE_RATE_SQL TAL CUAL (sin saber de reglas) sobre la ventana publicada: tiene que salirle lo que se pinta
        fila = await c.fetchrow(contexto.BASE_RATE_SQL.replace("{resultados}", outcome_rows_sql(2)), S,
                                datetime.fromisoformat(tasa["ventana_pedida_desde"]),
                                datetime.fromisoformat(tasa["ventana_pedida_hasta"]), 60)
        assert (fila["bloques"], float(fila["ventaja_neta_pct"])) == (tasa["n_efectiva"], tasa["ventaja_neta_pct"])
        # y K90 mide now()-dias sin filtrar: esos dias no pueden llegar a la regla de antes
        empieza = datetime.fromisoformat(dura["as_of"]) - timedelta(days=dura["dias"])
        assert 0 <= (empieza - cambio).total_seconds() < 90
    async with mercado(*TABLAS) as c:  # una sola regla: la ventana y los dias de siempre, y «o antes»
        await _siembra(c, [HOY] * 32, azar=azar)
        tasa, dura = await _lee(c)
        ancho = datetime.fromisoformat(tasa["ventana_pedida_hasta"]) - datetime.fromisoformat(tasa["ventana_pedida_desde"])
        assert (ancho, dura["dias"]) == (timedelta(days=30), 30) and " UTC o antes ·" in tasa["lectura"]


def test_el_filtro_entra_en_todas_las_lecturas_y_los_dos_minimos_son_el_de_los_estudios():
    for sql, veces in ((contexto.BASE_RATE_SQL, 3), (contexto.SUPERVIVENCIA_SQL, 1), (comun.PERSISTENCIA_SQL, 1)):
        assert sql.count("FROM signal_observation") + sql.count("JOIN signal_observation") == veces
        assert signal_replay.con_la_regla_vigente(sql).count(f"is_periodic IS TRUE AND logic_version = '{HOY}'") == veces
    assert contexto.BASE_RATE_MIN_BLOQUES == comun.PERSISTENCIA_MIN_EPISODIOS == signal_walk_forward.DEFAULT_MIN_GROUP_N


@pytest.mark.asyncio
@pytest.mark.parametrize(("reglas", "quedan"), [
    ([AYER, AYER, HOY, HOY], [2, 3]), ([HOY, AYER, HOY], [2]), ([HOY, HOY, AYER], []), ([AYER], []), ([HOY, HOY], [0, 1]),
    ([], [0, 1, 2])])
async def test_la_calibracion_se_corta_en_el_cambio_y_si_no_consta_lo_dice(reglas, quedan):
    async with mercado("signal_observation") as c:
        t0 = (await c.fetchval("SELECT now()")).replace(second=5, microsecond=0) - timedelta(hours=9)
        for h, regla in enumerate(reglas):
            await _insert_observation(c, observed_at=t0 + timedelta(hours=h), symbol=S, state="No Trade", direction="neutral",
                                      actionable=False, evidence=_evidence(imbalance_l5=0.5), logic_version=regla)
        filas = [{"symbol": S, "ts": t0 + timedelta(hours=h), "n": h} for h in range(len(reglas) or 3)]
        dentro, regla = await solo_regla_vigente(c, filas, 1)
        assert [f["n"] for f in dentro] == quedan
        if AYER in reglas and quedan:  # el borde: un microsegundo antes de la primera de la vigente no se sabe de quien es
            antes = [{**f, "ts": f["ts"] - timedelta(microseconds=1)} for f in filas]
            assert [f["n"] for f in (await solo_regla_vigente(c, antes, 1))[0]] == quedan[1:]
    dicho = regla["symbols"][S]
    assert regla["logic_version"] == HOY and "no guarda la version" in regla["aviso"]
    assert dicho["filas_fuera"] == len(filas) - len(quedan)
    assert re.match("no consta" if not reglas else "cortado en el cambio" if AYER in reglas else "una sola regla", dicho["nota"])


def test_la_calibracion_escribe_en_su_informe_con_que_regla(tmp_path, monkeypatch, capsys):
    import scripts.calibrate_signals as cal

    class Conexion:
        async def close(self):
            pass

    async def conecta(_dsn, *, server_settings):
        assert server_settings["application_name"]  # K77: toda conexion dice de quien es
        return Conexion()

    async def filas(_c, _dias):
        return [{"symbol": S, "state": "No Trade", "confidence": "baja", "ts": datetime(2026, 12, 25, tzinfo=UTC)}] * 2

    async def corta(_c, rows, _dias):
        return rows[:1], {"logic_version": HOY, "aviso": "no guarda la version", "symbols": {S: {"nota": "cortado", "filas_fuera": 1}}}

    monkeypatch.setattr(cal.asyncpg, "connect", conecta)
    monkeypatch.setattr(cal, "get_settings", lambda: type("A", (), {"HARD_DATA_RETENTION_DAYS": 30, "pg_dsn": ""})())
    monkeypatch.setattr(cal, "fetch_rows", filas)
    monkeypatch.setattr(cal, "solo_regla_vigente", corta)
    monkeypatch.setattr("sys.argv", ["calibrate_signals.py", "--output", str(tmp_path / "r.json"), "--mode", "raw"])
    asyncio.run(cal.main())
    informe = json.loads((tmp_path / "r.json").read_text())
    assert informe["signal_rule"]["logic_version"] == HOY and informe["raw_rows"] == 1
    assert f"Regla en vigor: {HOY}" in capsys.readouterr().out

"""L56-R · K22, K25 y K58 miden UNA version del resultado, dicen cual y con cuantas filas, y cazan la mezcla.

Los checks corren de verdad con un arnes falso: bin/prodsql es psql contra un esquema propio de la base de pruebas y
bin/api sirve las mismas filas. (K95 esta en tests/test_rutas_contexto.py.)"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
E = "l56r_checks"
TABLAS = f"""
DROP SCHEMA IF EXISTS {E} CASCADE; CREATE SCHEMA {E}; SET search_path TO {E};
CREATE TABLE signal_observation (observation_id bigint PRIMARY KEY, symbol text, direction text, reference_price float8,
  evidence_version int, observed_at timestamptz, created_at timestamptz, is_periodic boolean DEFAULT false,
  is_transition boolean DEFAULT false, actionable boolean DEFAULT false);
CREATE TABLE signal_execution_snapshot (observation_id bigint, exchange text, status text, mid_px float8);
CREATE TABLE signal_outcome (outcome_id bigint GENERATED ALWAYS AS IDENTITY, observation_id bigint, horizon_minutes int,
  window_start timestamptz, window_end timestamptz, finalized_at timestamptz, outcome_version smallint, status text,
  bars_expected int, bars_found int, entry_reference_price float8, end_price float8, max_high float8, min_low float8,
  market_return_pct float8, up_excursion_pct float8, down_excursion_pct float8, directional_return_pct float8,
  mfe_pct float8, mae_pct float8, due_at timestamptz DEFAULT now(), next_attempt_at timestamptz DEFAULT now(),
  attempts int DEFAULT 0, last_attempt_at timestamptz);
CREATE TABLE ohlcv (ts timestamptz, symbol text, interval text, high float8, low float8, close float8);
CREATE TABLE signal_outcome_final_visibility (final_visibility_id bigint GENERATED ALWAYS AS IDENTITY, outcome_id bigint,
  visibility_version smallint, outcome_version smallint, source_status text, source_finalized_at timestamptz,
  verified_visible_at timestamptz, created_at timestamptz);
"""
# Una hora cerrada hace 10 con 10 observaciones de cada version y dos horizontes: 20 filas de la 1 y 20 de la 2.
SIEMBRA_K22 = """
INSERT INTO signal_observation SELECT i, 'BTCUSDT_PERP.A', 'short', 100.05, 7, h, h
FROM generate_series(1, 20) i, LATERAL (SELECT date_trunc('hour', now()) - interval '10 hours' AS h) x;
INSERT INTO signal_execution_snapshot SELECT i, 'binance', 'valid', 100 FROM generate_series(1, 20) i;
INSERT INTO ohlcv SELECT date_trunc('hour', now()) - interval '10 hours' + make_interval(mins => m), 'BTCUSDT_PERP.A',
  '1min', 101, 99, 100.5 FROM generate_series(0, 40) m;
INSERT INTO signal_outcome (observation_id, horizon_minutes, window_start, window_end, finalized_at, outcome_version,
  status, bars_expected, bars_found, entry_reference_price, end_price, max_high, min_low)
SELECT i, h, t, t + make_interval(mins => h), t + interval '1 hour', CASE WHEN i <= 10 THEN 1 ELSE 2 END, 'evaluated', h, h,
       CASE WHEN i <= 10 THEN 100.05 ELSE 100 END, 100.5, 101, 99
FROM generate_series(1, 20) i, unnest(ARRAY[1, 3]) h,
     LATERAL (SELECT date_trunc('hour', now()) - interval '10 hours' + make_interval(mins => i) AS t) x;
"""
DERIVA = """
UPDATE signal_outcome SET market_return_pct=(end_price-entry_reference_price)/entry_reference_price*100,
  up_excursion_pct=(max_high-entry_reference_price)/entry_reference_price*100,
  down_excursion_pct=(min_low-entry_reference_price)/entry_reference_price*100;
UPDATE signal_outcome SET directional_return_pct=-market_return_pct, mfe_pct=GREATEST(0,-down_excursion_pct),
  mae_pct=GREATEST(0,up_excursion_pct);
"""
API_K22 = ("SELECT json_build_object('count', count(*), 'truncated', false, 'outcomes', json_agg(t)) FROM (SELECT o.*,"
           " s.direction FROM signal_outcome o JOIN signal_observation s USING (observation_id)) t")
# La hora que sigue al cambio: 3 observaciones de la 1 escritas hace 7 h que se terminan ahora y 3 de la 2 recien escritas.
SIEMBRA_K25 = """
INSERT INTO signal_observation SELECT i, 'BTCUSDT_PERP.A', 'long', 100, 7, c, c FROM generate_series(1, 6) i,
  LATERAL (SELECT now() - CASE WHEN i <= 3 THEN interval '7 hours' ELSE interval '1 minute' END AS c) x;
INSERT INTO signal_outcome (observation_id, horizon_minutes, finalized_at, outcome_version, status)
SELECT i, h, date_trunc('hour', now()) - interval '30 minutes', CASE WHEN i <= 3 THEN 1 ELSE 2 END, 'evaluated'
FROM generate_series(1, 6) i, unnest(ARRAY[1, 3, 5, 15, 30, 60, 120, 240]) h;
INSERT INTO signal_outcome_final_visibility (outcome_id, visibility_version, outcome_version, source_status,
  source_finalized_at, verified_visible_at, created_at)
SELECT outcome_id, CASE outcome_version WHEN 1 THEN 2 ELSE 3 END, outcome_version, status, finalized_at,
  finalized_at + interval '1 second', finalized_at + interval '1 second' FROM signal_outcome;
"""
API_K25 = ("SELECT json_build_object('count', count(*), 'truncated', false, 'certificates', json_agg(t)) FROM (SELECT v.*,"
           " o.observation_id, o.horizon_minutes, s.symbol FROM signal_outcome_final_visibility v JOIN signal_outcome o"
           " USING (outcome_id) JOIN signal_observation s USING (observation_id)) t")


@pytest.fixture
def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn or not shutil.which("psql"):
        pytest.skip("hace falta TEST_DATABASE_URL y psql")

    def sql(texto: str) -> None:
        subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", dsn, "-c", f"SET search_path TO {E};" + texto],
                       check=True, capture_output=True, text=True, timeout=120)

    sql.dsn = dsn
    sql(TABLAS)
    yield sql
    sql(f"DROP SCHEMA IF EXISTS {E} CASCADE")


def _corre(tmp_path: Path, nombre: str, prodsql: str, api: str = "echo '{}'", **entorno) -> tuple[int, str]:
    shutil.rmtree(tmp_path / "b", ignore_errors=True)
    b, repo = tmp_path / "b" / "arnes", tmp_path / "b" / "repo"
    (b / "bin").mkdir(parents=True)
    (repo / ".venv/bin").mkdir(parents=True)
    (repo / "app").symlink_to(RAIZ / "app")
    (b / "env").write_text("", encoding="utf-8")
    for donde, orden in ((b / "bin/prodsql", prodsql), (b / "bin/api", api),
                         (repo / ".venv/bin/python", f'exec {sys.executable} "$@"')):
        donde.write_text(f"#!/bin/sh\n{orden}\n", encoding="utf-8")
        donde.chmod(0o755)
    texto = next((RAIZ / "harness/checks").glob(nombre + "-*.sh")).read_text(encoding="utf-8")
    copia = tmp_path / "b" / f"{nombre}.sh"
    copia.write_text(texto.replace("/srv/coinanalyze/harness", str(b)).replace("/srv/coinanalyze/repo", str(repo)),
                     encoding="utf-8")
    r = subprocess.run(["bash", str(copia)], capture_output=True, text=True, timeout=300, env={**os.environ, **entorno})
    return r.returncode, r.stdout + r.stderr


def _psql(dsn: str, consulta: str = '"$*"') -> str:
    return (f"PGOPTIONS='-c search_path={E} -c timezone=UTC' exec psql -X -d '{dsn}' -A -F'|' -t -q"
            f" -v ON_ERROR_STOP=1 -c {consulta}")


def test_k22_mide_una_version_dice_cual_y_caza_una_fila_de_la_2_terminada_con_la_regla_de_la_1(tmp_path, base):
    base(SIEMBRA_K22 + DERIVA)

    def k22(**entorno):
        return _corre(tmp_path, "K22", _psql(base.dsn), _psql(base.dsn, f'"{API_K22}"'), **entorno)

    rc, dice = k22()
    assert rc == 0 and dice.startswith("resultado version 2, 20 filas (20 de otra version en la misma hora"), dice
    rc, dice = k22(K22_VERSION="1")
    assert rc == 0 and dice.startswith("resultado version 1, 20 filas (20 de otra version"), dice
    rc, dice = k22(K22_VERSION="3")
    assert rc == 2 and "no hay resultados de la version '3' en la ventana; las que hay: 1 2" in dice, dice
    # Lo que haria el codigo anterior con una fila de la 2: sus seis derivadas cuadran entre si y el precio no es el suyo.
    base("UPDATE signal_outcome SET entry_reference_price=100.05 WHERE outcome_version=2 AND observation_id=11;" + DERIVA)
    rc, dice = k22()
    assert rc == 1 and "entry_reference_price: sirve 100.05 y el origen de la version 2 da 100.0" in dice, dice


def test_k22_ve_lo_que_falta_y_lo_que_no_termina(tmp_path, base):
    """L56-E: el despliegue ya no siembra huecos y la guarda deja pendientes; ninguna hora medible los trae."""
    base(SIEMBRA_K22 + DERIVA)
    de_la_hora = API_K22.replace(") t", " WHERE o.status <> 'pending') t")  # la ruta sirve la hora pedida, no lo plantado aqui

    def k22():
        return _corre(tmp_path, "K22", _psql(base.dsn), _psql(base.dsn, f'"{de_la_hora}"'))

    def cojas(rc_y_texto):
        rc, dice = rc_y_texto
        assert rc == 1 and "sin sus ocho resultados" in dice, dice
        return tuple(int(x.split()[0]) for x in dice.split(" · "))

    # Con derecho y con siete de ocho: por periodica y por transicion accionable. Sin derecho, o de hace 5 min, no cuenta.
    base("""INSERT INTO signal_observation SELECT i, 'BTCUSDT_PERP.A', 'long', 100, 7, now() - e, now() - e, p, NOT p, a FROM
            (VALUES (101, interval '3 hours', true, false), (102, interval '47 hours', false, true),
                    (103, interval '3 hours', false, false), (104, interval '5 minutes', true, false),
                    (105, interval '49 hours', true, false)) v(i, e, p, a);
            INSERT INTO signal_outcome (observation_id, horizon_minutes, status, outcome_version, window_start)
            SELECT i, h, 'pending', 2, now() FROM generate_series(101, 102) i, unnest(ARRAY[1,3,5,15,30,60,120]) h""")
    assert cojas(k22()) == (2, 0, 0)
    base("INSERT INTO signal_outcome (observation_id, horizon_minutes, status, outcome_version, window_start)"
         " SELECT i, 240, 'pending', 2, now() FROM generate_series(101, 102) i")
    rc, dice = k22()
    assert rc == 0, dice
    # Una pendiente que pasa de su vencimiento + 7 dias + 1 h, por los dos lados del borde.
    una = " WHERE observation_id=101 AND horizon_minutes=240"
    base("UPDATE signal_outcome SET due_at=now() - interval '7 days 59 minutes'" + una)
    assert k22()[0] == 0
    base("UPDATE signal_outcome SET due_at=now() - interval '7 days 61 minutes'" + una)
    assert cojas(k22()) == (0, 1, 0)
    # Aplazada por el codigo (vuelve 15 min despues de su intento): normal. Rechazada por la guarda, sin intento previo o
    # tras un aplazamiento: la vuelta se movio sola.
    base("UPDATE signal_outcome SET due_at=now(), attempts=3, last_attempt_at=now() - interval '40 minutes',"
         " next_attempt_at=now() - interval '25 minutes'" + una)
    assert k22()[0] == 0
    base("UPDATE signal_outcome SET next_attempt_at=now() + interval '15 minutes'" + una)
    assert cojas(k22()) == (0, 0, 1)
    base("UPDATE signal_outcome SET attempts=1, last_attempt_at=NULL" + una)
    assert cojas(k22()) == (0, 0, 1)
    # Si no se puede contar, NO MEDIDO: ni verde ni rojo.
    base("ALTER TABLE signal_outcome DROP COLUMN next_attempt_at")
    rc, dice = k22()
    assert rc == 2 and "no se pudieron contar" in dice, dice


def test_k25_exige_a_cada_fila_la_visibilidad_de_su_version(tmp_path, base):
    def k25():
        return _corre(tmp_path, "K25", _psql(base.dsn), _psql(base.dsn, f'"{API_K25}"'))

    base(SIEMBRA_K25)
    rc, dice = k25()
    assert rc == 0, dice
    assert "resultado version 1 con visibilidad 2: 24 · resultado version 2 con visibilidad 3: 24" in dice, dice
    # Una de la 2 certificada con la etiqueta de la 1: la suya le falta.
    base("UPDATE signal_outcome_final_visibility SET visibility_version=2 WHERE outcome_id=48")
    rc, dice = k25()
    assert rc == 1 and "(a) 1 outcomes finales" in dice and "el primero es 48" in dice, dice
    base("UPDATE signal_outcome_final_visibility SET visibility_version=3 WHERE outcome_id=48;"
         " DELETE FROM signal_outcome_final_visibility WHERE outcome_id=1")
    rc, dice = k25()
    assert rc == 1 and "(a) 1 outcomes finales" in dice and "el primero es 1-" in dice, dice
    # Un par vivo sin contrato: evidencia 7 con un resultado de version 9.
    base("INSERT INTO signal_outcome (observation_id, horizon_minutes, finalized_at, outcome_version, status)"
         " VALUES (6, 7, date_trunc('hour', now()) - interval '20 minutes', 9, 'evaluated');"
         " INSERT INTO signal_outcome_final_visibility (outcome_id, visibility_version, outcome_version, source_status,"
         " source_finalized_at, verified_visible_at, created_at) SELECT outcome_id, 2, 1, status, finalized_at,"
         " finalized_at + interval '1 s', finalized_at + interval '1 s' FROM signal_outcome WHERE outcome_id=1")
    rc, dice = k25()
    assert rc == 1 and "(b) 1 outcomes finales sin CONTRATO" in dice and "evidencia 7 con resultado 9" in dice, dice


def test_k58_se_queda_en_la_version_1_y_dice_con_cuantas_filas(tmp_path):
    # Todas las celdas con una base que se distingue de cero: los seis casos que tenian que salir no concluyentes, ROJO.
    filas = ("awk 'BEGIN{for(v=0;v<2;v++)for(s=0;s<3;s++)for(h=1;h<=15;h+=14)for(m=0;m<200;m++)"
             "printf \"%s|%d|%d|Long Momentum|long|r|%.4f|1|0|%s\\n\", substr(\"BTCETHSOL\",s*3+1,3) \"USDT_PERP.A\","
             "29770000+v*100000+m,h,1+0.01*(m%7),v?\"P\":\"D\"}'")
    rc, dice = _corre(tmp_path, "K58", f'case "$*" in *"out.outcome_version=1 "*) {filas} ;; *) exit 9 ;; esac')
    assert rc == 1 and dice.startswith("ROJO (resultado version 1, 2400 filas): "), dice

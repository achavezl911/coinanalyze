"""MED-6 item 15 · K62 sin los brazos que necesitaban metrics_snapshot de antes del 08-27, que ya no existe.

La falta que escaparia: subir una constante de version sin su mapa o sin su CHECK, que el 2026-08-27 dejo al scalp 302 s
sin escribir. Se plantan las dos sobre una copia del arbol, y la mezcla de reglas en signal_observation."""

from __future__ import annotations

import re

import pytest
from banco_checks import ROOT, arbol, arnes, corre, esquema

K62 = "K62-una-version-dos-reglas.sh"
PROD = "#!/bin/sh\necho 'REGIME_LOGIC_VERSION = 3'\n"
SIMBOLOS = ["BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"]


async def _regimen(con, desde: str, hasta: str, version: int | None, cada="5 min") -> None:
    await con.execute(
        "INSERT INTO metrics_snapshot(ts, symbol, whale_label, regime_label, regime_logic_version) SELECT g, s, 'x', 'x', $2 "
        f"FROM unnest($1::text[]) s, generate_series({desde}, {hasta}, interval '{cada}') g", SIMBOLOS, version)


async def _observa(con, cuando: str, evidencia: int, regimen: int | None, n: int = 5) -> None:
    con_el = regimen is not None
    await con.execute(
        "INSERT INTO signal_observation(observed_at, observed_minute, symbol, signal_family, is_periodic, is_transition, "
        "logic_version, evidence_version, sampling_version, decision_status, direction, actionable, state, confidence, reason, "
        "long_score, short_score, evidence_coverage_pct, collector_shard_index, collector_shard_count, decision_fingerprint, "
        "evidence, regime_logic_version, regime_score, regime_label, metrics_snapshot_ts, price_cutoff_at, metrics_cutoff_at) "
        "SELECT t, date_trunc('minute', t), $1, 'scalp', false, true, 'v', $2, 1, 'evaluable', 'neutral', false, 'x', 'baja', "
        "'x', 0, 0, 100, 0, 1, repeat('a', 64), '{}', $3::int, CASE WHEN $4 THEN 0 END, CASE WHEN $4 THEN 'x' END, "
        "CASE WHEN $4 THEN t END, CASE WHEN $4 THEN t END, CASE WHEN $4 THEN t END "
        f"FROM (SELECT {cuando} + k * interval '1 min' AS t FROM generate_series(1, $5) k) x",
        SIMBOLOS[0], evidencia, regimen, con_el, n)


async def _sano(con) -> None:
    """Lo que hay en 140: metrics_snapshot de 30 dias, todo con la 3, y signal_observation desde el 08-10."""
    await _regimen(con, "now() - interval '30 days'", "now()", 3, "2 hours")
    await _regimen(con, "now() - interval '11 hours'", "now()", 3, "5 min 1 second")
    await _observa(con, "timestamptz '2026-08-20 10:00Z'", 6, 2)
    await _observa(con, "timestamptz '2026-08-27 05:00Z'", 6, 2, 3)  # el residuo: regla nueva con etiqueta vieja
    await _observa(con, "now() - interval '2 hours'", 7, 3)


def _arbol(tmp_path, **cambios):
    raiz = arbol(tmp_path, "app", "sql/schema.sql", "config")
    for fichero, patron, nuevo in cambios.values():
        f = raiz / fichero
        texto, n = re.subn(patron, nuevo, f.read_text(encoding="utf-8"), count=1, flags=re.M)
        assert n == 1, patron
        f.write_text(texto, encoding="utf-8")
    return raiz


async def _corre(tmp_path, repo=ROOT, planta=None, prod=PROD):
    arnes(tmp_path, prod=prod)
    async with esquema("metrics_snapshot", "signal_observation") as (con, dsn):
        await _sano(con)
        if planta:
            await planta(con)
        return corre(tmp_path, K62, repo=repo, dsn=dsn)


async def test_sin_filas_de_agosto_en_metrics_snapshot_se_juzga(tmp_path):
    rc, sale = await _corre(tmp_path)
    assert rc == 0 and "el mapa y el CHECK aceptan la pareja que se escribe" in sale, sale
    assert "signal_observation 3 filas (hasta 2026-08-27 05:03:00+00)" in sale and "ISLA" not in sale, sale


SUBE = ("app/metrics.py", r"^REGIME_LOGIC_VERSION = 3$", "REGIME_LOGIC_VERSION = 4")
MAPA = ("app/signal_regime.py", r"^    7: 3,$", "    7: 4,")


@pytest.mark.parametrize(("cambios", "que"), [
    ({"a": SUBE}, "exigen 3 para esa evidencia"),
    ({"a": ("app/signal_ledger.py", r"^SIGNAL_EVIDENCE_VERSION = 7$", "SIGNAL_EVIDENCE_VERSION = 8")}, "exigen None"),
    ({"a": SUBE, "b": MAPA}, "RECHAZA la pareja (evidence_version=7, regime_logic_version=4)"),
])
async def test_una_constante_sin_su_mapa_o_sin_su_check_es_rojo(tmp_path, cambios, que):
    rc, sale = await _corre(tmp_path, _arbol(tmp_path, **cambios))
    assert rc == 1 and que in sale, sale


async def test_con_la_constante_el_mapa_y_el_check_a_la_vez_es_verde(tmp_path):
    esquema_4 = ("sql/schema.sql", r"evidence_version  = 7 AND regime_logic_version IS NOT DISTINCT FROM 3",
                 "evidence_version = 7 AND regime_logic_version IS NOT DISTINCT FROM 4")
    rc, sale = await _corre(tmp_path, _arbol(tmp_path, a=SUBE, b=MAPA, c=esquema_4))
    assert rc == 0, sale


async def test_la_etiqueta_viva_en_filas_de_la_regla_vieja_es_rojo(tmp_path):
    async def mezcla(con):
        await _observa(con, "timestamptz '2026-08-27 04:40Z'", 7, 3, 1)  # a las 04:41, dos minutos antes del corte
    rc, sale = await _corre(tmp_path, planta=mezcla)
    assert rc == 1 and "filas de la regla VIEJA en signal_observation" in sale, sale


async def test_el_borde_del_corte(tmp_path):
    async def despues(con):
        await _observa(con, "timestamptz '2026-08-27 04:43Z'", 7, 3, 1)  # 04:44, ya con la regla nueva
    rc, sale = await _corre(tmp_path, planta=despues)
    assert rc == 0, sale


async def test_una_version_que_alterna_rompe_el_control_positivo(tmp_path):
    async def alterna(con):
        await con.execute("UPDATE metrics_snapshot SET regime_logic_version = 2 WHERE extract(epoch FROM ts)::bigint / 301 % 2 = 0 "
                          "AND ts < now() - interval '40 minutes'")
    rc, sale = await _corre(tmp_path, planta=alterna)
    assert rc == 1 and "CONTROL POSITIVO ROTO" in sale and "ISLA de" in sale, sale


async def test_produccion_parada_o_un_check_que_ya_no_esta_es_no_medido(tmp_path):
    async def vieja(con):
        await con.execute("DELETE FROM metrics_snapshot WHERE ts > now() - interval '20 minutes'")
    rc, sale = await _corre(tmp_path, planta=vieja)
    assert rc == 2 and "produccion no esta escribiendo" in sale, sale
    sin_check = ("sql/schema.sql", r"ADD CONSTRAINT signal_observation_pr25_regime_provenance_check\b", "ADD CONSTRAINT otro")
    rc, sale = await _corre(tmp_path, _arbol(tmp_path, a=sin_check))
    assert rc == 2 and "pone 0 veces el CHECK" in sale, sale

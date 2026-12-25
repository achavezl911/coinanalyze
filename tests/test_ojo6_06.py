"""OJO6-06 · ningun estudio con certificado admite la señal que se escribe hoy: el spec 4 congela «la tupla de hoy» con la v2 y se escribe la v3.

Se escribe una fila con el escritor de verdad y se pide un manifiesto de cada spec con las versiones que esa fila lleva."""

import pytest
from sla_base import mercado
from test_l56r_resultado_v2 import SPEC_4
from test_signal_ledger_postgres import _persist

from app import signal_outcomes, signal_visibility
from app import signal_walk_forward as WF

LEDGER = ("metrics_snapshot", "orderbook_depth", "signal_observation", "signal_replay_frame", "signal_execution_snapshot",
          "signal_outcome")
BASE = dict(name="ojo6", fee_bps_per_side=(("binance", 5.0), ("bybit", 5.5)))


async def _escrita_hoy() -> dict:
    async with mercado() as c:
        for t in LEDGER:
            await c.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING ALL)")
        assert await _persist(c, generation=None) == 1
        fila = await c.fetchrow("SELECT logic_version,evidence_version,sampling_version FROM signal_observation")
        return {**fila, "context_version": await c.fetchval("SELECT context_version FROM signal_replay_frame"),
                "outcome_version": signal_outcomes.OUTCOME_VERSION,
                "execution_snapshot_version": await c.fetchval("SELECT max(snapshot_version) FROM signal_execution_snapshot"),
                "research_visibility_version": signal_visibility.RESEARCH_VISIBILITY_VERSION}


@pytest.mark.asyncio
async def test_control_lo_unico_que_no_es_de_hoy_es_la_version_de_la_señal():
    hoy = await _escrita_hoy()
    assert {k: v for k, v in hoy.items() if k != "logic_version"} == {
        k: v for k, v in WF.SPEC_V4_SUPPORTED_TUPLE.items() if k != "logic_version"}
    WF.validate_manifest_options(WF.WalkForwardManifestOptions(**BASE, **{k: v for k, v in SPEC_4.items() if k not in BASE}))


@pytest.mark.asyncio
async def test_un_spec_con_certificado_admite_lo_que_se_escribe_hoy():
    hoy = await _escrita_hoy()
    motivo = None
    try:
        WF.validate_manifest_options(WF.WalkForwardManifestOptions(spec_version=WF.SPEC_DE_HOY, **BASE, **hoy))
    except ValueError as e:
        motivo = str(e)
    assert motivo is None, f"se escribe {hoy['logic_version']} y ningun spec con certificado lo congela: {motivo}"

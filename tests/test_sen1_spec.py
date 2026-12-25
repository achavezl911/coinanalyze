"""SEN-1 (OJO6-06) · el spec de hoy congela la tupla que escriben hoy los escritores, y lo dicen igual el texto, la orden y la guia.

Cuando suba una version del escritor, `test_la_tupla_de_hoy_es_la_del_escritor` cae: hace falta un spec nuevo, no editar uno."""

import pathlib
import re
import shlex
from datetime import timedelta

import pytest
import test_certificacion_cursor as tcc
from test_l56r_resultado_v2 import SPEC_4

from app import signal_execution, signal_ledger, signal_outcomes, signal_replay, signal_visibility
from app import signal_walk_forward as wf
from scripts import freeze_walk_forward_manifest as congela

RAIZ = pathlib.Path(__file__).resolve().parents[1]
GUIA = (RAIZ / "docs/SIGNAL_WALK_FORWARD.md").read_text(encoding="utf-8")
COMISION = (("binance", 5.0), ("bybit", 5.5))


def _del_escritor() -> dict:
    return {"logic_version": signal_replay.SCALP_SIGNAL_LOGIC_VERSION, "evidence_version": signal_ledger.SIGNAL_EVIDENCE_VERSION,
            "sampling_version": signal_ledger.SIGNAL_SAMPLING_VERSION, "context_version": signal_replay.REPLAY_CONTEXT_VERSION,
            "outcome_version": signal_outcomes.OUTCOME_VERSION,
            "execution_snapshot_version": signal_execution.EXECUTION_SNAPSHOT_VERSION,
            "research_visibility_version": signal_visibility.RESEARCH_VISIBILITY_VERSION}


def _opciones(spec: int, **tupla) -> wf.WalkForwardManifestOptions:
    return wf.WalkForwardManifestOptions(name="sen1", spec_version=spec, fee_bps_per_side=COMISION, **tupla)


def _vale(spec: int, **tupla) -> bool:
    try:
        wf.validate_manifest_options(_opciones(spec, **tupla))
    except ValueError as e:
        assert f"spec v{spec} requires" in str(e) or "del resultado de una senal; existen" in str(e), e
        return False
    return True


def test_la_tupla_de_hoy_es_la_del_escritor():
    assert wf.TUPLA_DEL_SPEC[wf.SPEC_DE_HOY] == _del_escritor(), "una version del escritor subio: anade un spec y apuntale SPEC_DE_HOY"
    assert wf.SPEC_DE_HOY == max(wf.SUPPORTED_WALK_FORWARD_SPEC_VERSIONS) == max(wf.TUPLA_DEL_SPEC)
    assert _vale(wf.SPEC_DE_HOY, **_del_escritor())


@pytest.mark.parametrize("clave", list(wf.SPEC_V5_SUPPORTED_TUPLE))
def test_cada_version_una_unidad_a_cada_lado_se_rechaza(clave):
    hoy = _del_escritor()
    lados = ["scalp-summary-v2", "scalp-summary-v4"] if clave == "logic_version" else [hoy[clave] + 1, hoy[clave] - 1]
    for otro in lados:
        if otro != 0:  # el 0 lo rechaza antes otra regla, con otro texto
            assert not _vale(wf.SPEC_DE_HOY, **(hoy | {clave: otro})), otro


def test_el_texto_del_corte_la_orden_y_la_guia_nombran_el_spec_de_hoy():
    fuente = pathlib.Path(signal_outcomes.__file__).read_text(encoding="utf-8")
    assert re.findall(r"manifiesto nuevo \(spec (\d+)\)", fuente) == [str(wf.SPEC_DE_HOY)]
    assert re.findall(r"new manifest \(spec v(\d+)\)", GUIA) == [str(wf.SPEC_DE_HOY)]
    seccion = GUIA.split(f"### Spec v{wf.SPEC_DE_HOY}: what is written today")[1].split("\n### ")[0]
    tabla = dict(linea.split() for linea in seccion.split("```text\n")[1].split("```")[0].splitlines())
    assert tabla == {k: str(v) for k, v in _del_escritor().items()}
    # la orden de la guia, tal cual, pasa por el parser de verdad y da un manifiesto que vale
    orden = seccion.split("```bash\n")[1].split("```")[0].replace("\\\n", " ").replace("<name>", "sen1").replace("<bps>", "5")
    opciones = congela._build_options(congela.build_parser().parse_args(shlex.split(orden)[2:]))
    wf.validate_manifest_options(opciones)
    assert {k: getattr(opciones, k) for k in _del_escritor()} == _del_escritor() and opciones.spec_version == wf.SPEC_DE_HOY
    with pytest.raises(SystemExit, match="requires explicit --outcome-version"):  # ninguna version se adivina
        congela._build_options(congela.build_parser().parse_args(shlex.split(orden.replace("--outcome-version 2", ""))[2:]))


def test_los_specs_viejos_y_la_huella_de_sus_manifiestos_no_cambian():
    # huellas sacadas del arbol de base (231b8870) con los mismos ajustes
    huella = {2: "ee427f244f7ccde2bbcab9787fd1ab873558e56604a5d02a2770075c402fe756",
              4: "b850602eb89733cb03bcc817a241ec4b11c5338ede3ed5ab0c0cfa553c816693"}
    tuplas = {2: dict(logic_version="scalp-summary-v1", evidence_version=6, outcome_version=1, research_visibility_version=1),
              4: {k: v for k, v in SPEC_4.items() if k not in ("spec_version", "fee_bps_per_side")}}
    for spec, tupla in tuplas.items():
        assert _vale(spec, **tupla)
        assert wf._spec_hash(wf._static_options_spec(_opciones(spec, **tupla))) == huella[spec]
        assert not _vale(spec, **(tupla | {"logic_version": "scalp-summary-v3"}))


def test_un_manifiesto_del_spec_1_se_sigue_leyendo_cuando_la_señal_viva_sea_otra(monkeypatch):
    monkeypatch.setattr(wf, "SCALP_SIGNAL_LOGIC_VERSION", "scalp-summary-v9")
    for logica in ("scalp-summary-v1", "scalp-summary-v2", "scalp-summary-v3"):
        o = _opciones(1, logic_version=logica)
        wf.validate_manifest_options(o, require_declared_execution_cost=False)
        with pytest.raises(ValueError, match="unsupported walk-forward logic_version"):
            wf.validate_manifest_options(o)  # congelar uno nuevo sigue pidiendo la viva


@pytest.mark.asyncio
@pytest.mark.parametrize("orden", ["221133", "332211", "123123", "111222"])
async def test_el_estudio_de_hoy_empieza_en_la_primera_v3_certificada(monkeypatch, orden):
    """Las tres señales mezcladas en cualquier orden; la primera fila de cada una se queda sin certificado."""
    c, esquema = await tcc._esquema()
    try:
        t = await tcc._reloj(c) - timedelta(hours=8)
        vistas: dict[str, list] = {}
        for i, v in enumerate(orden):
            monkeypatch.setattr(tcc, "MARCA", f"scalp-summary-v{v}")
            ts = t + timedelta(minutes=i)
            oid = await tcc._nueva_observacion(c, 0, ts)
            vistas.setdefault(v, []).append(ts)
            if len(vistas[v]) > 1:
                await c.execute("INSERT INTO signal_research_bundle_visibility(observation_id,visibility_version,evidence_version,"
                                "context_version,outcome_version,execution_snapshot_version,verified_visible_at)"
                                " VALUES($1,3,7,1,2,1,now())", oid)
        for spec, v in ((4, "2"), (5, "3")):
            empieza = await wf._fetch_discovery_start(c, _opciones(spec, **wf.TUPLA_DEL_SPEC[spec]))
            assert empieza == (vistas[v][1] if v in vistas else None), spec
    finally:
        await tcc._fuera(c, esquema)

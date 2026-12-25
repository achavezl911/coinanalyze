"""Hallazgo 5: en la vista por perfil, un marco MEDIDO en que contado y futuros se contradicen se cuenta como marco sin dato."""

from app.scalp_logic import profile_view


def _fila(ventana, spot, fut):
    return {"window": ventana, "coverage_status": "complete", "spot_delta": spot, "fut_delta": fut}


TREND = {"timeframes": {"4h": {"bias": "alcista"}, "1h": {"bias": "alcista"}}}


def _vista(conf: list[tuple[float, float]], gatillo: list[tuple[float, float]]):
    m = [_fila(v, *x) for v, x in zip(("18m", "15m", "5m"), conf, strict=True)]
    m += [_fila(v, *x) for v, x in zip(("1m", "30s"), gatillo, strict=True)]
    return profile_view(TREND, m, "intradia")


def test_todo_medido_no_puede_faltar_nada():
    """Las cinco ventanas completas; en cuatro el contado vende y los futuros compran."""
    v = _vista([(1e6, 5e6), (-2e6, 5e6), (-2e6, 5e6)], [(-1e5, 4e5), (-1e5, 4e5)])
    assert v["missing_data"] == [], {
        "bias": v["bias"], "net": v["net_score"], "missing": v["missing_data"], "coverage": v["coverage_pct"],
        "confirmacion": v["layers"]["confirmacion"]["score"], "gatillo": v["layers"]["gatillo"]["bias"]}


def test_dos_conflictos_y_un_voto_no_son_un_voto_unanime():
    v = _vista([(1e6, 5e6), (-2e6, 5e6), (-2e6, 5e6)], [(1e5, 4e5), (1e5, 4e5)])
    c = v["layers"]["confirmacion"]
    assert [e["bias"] for e in c["timeframes"]] == ["alcista", "conflicto", "conflicto"]
    assert c["score"] < 1, (c["score"], c["bias"], c["measurable_timeframes"])


def test_una_capa_en_conflicto_se_dice():
    """El propio codigo tiene la contradiccion «las temporalidades de la capa se contradicen entre si»."""
    v = _vista([(1e6, 5e6)] * 3, [(-1e5, 4e5), (-1e5, 4e5)])
    assert v["layers"]["gatillo"]["bias"] != "sin_datos", (v["layers"]["gatillo"]["bias"], v["contradictions"])


def test_control_todas_a_favor():
    v = _vista([(1e6, 5e6)] * 3, [(1e5, 4e5)] * 2)
    assert (v["missing_data"], v["coverage_pct"], v["bias"], v["confidence"]) == ([], 100.0, "alcista", "alta")


def test_control_sin_cobertura_si_falta():
    m = [{"window": w, "coverage_status": "unavailable", "spot_delta": None, "fut_delta": None} for w in ("18m", "15m", "5m", "1m", "30s")]
    v = profile_view(TREND, m, "intradia")
    assert v["missing_data"] == ["confirmacion: 0/3", "gatillo: 0/2"]

"""Hallazgo 13: una capa NEUTRAL se reparte como evidencia EN CONTRA, y de las dos tesis a la vez."""

from app.scalp_logic import hypothesis_evidence, profile_view


def _reparto(sesgo: str, direccion: str) -> dict[str, list[str]]:
    trend = {"timeframes": {"4h": {"bias": sesgo}, "1h": {"bias": sesgo}}}
    m = [{"window": w, "coverage_status": "complete", "spot_delta": 1e6, "fut_delta": 5e6} for w in ("18m", "15m", "5m", "1m", "30s")]
    e = hypothesis_evidence(None, profile_view(trend, m, "intradia"), {}, direction=direccion)["evidence"]
    return {k: [x["signal"] for x in v if x["source"] == "perfil"] for k, v in e.items()}


def test_un_contexto_neutral_no_esta_en_contra_del_largo_y_del_corto():
    largo, corto = _reparto("neutral", "long"), _reparto("neutral", "short")
    assert "Capa contexto" in largo["neutral"] and "Capa contexto" in corto["neutral"], (
        f"largo en_contra={largo['en_contra']} neutral={largo['neutral']}; corto en_contra={corto['en_contra']}")


def test_control_un_contexto_con_lado_si_esta_en_contra_de_uno():
    assert "Capa contexto" in _reparto("alcista", "long")["a_favor"]
    assert "Capa contexto" in _reparto("alcista", "short")["en_contra"]

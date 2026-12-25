"""AUS1-N4 · un bloque de 5 min que no ha llegado no es un NO: ni apaga la divergencia ni la vuelve a avisar. Todo con dobles."""

from __future__ import annotations

import pytest
from test_bot_seguimiento import M0, Base, textos, tic

from app.bot import seguimiento as seg


def _flujos(falta: str | None = None) -> dict:
    """30 dias de bloques pequenos y, desde hace 40 min, el contado vendiendo y el perpetuo comprando fuerte. `falta`: el
    mercado cuyo bloque [M0-5, M0) no esta en la base."""
    out = {}
    for mercado, x in (("perp", 5e6), ("cont", -5e6)):
        filas = [(M0 - 2000 - 5 * k, "binance", 1e4) for k in range(400)] + [(b, "binance", x) for b in range(M0 - 40, M0 + 10, 5)]
        out[mercado] = [f for f in filas if mercado != falta or f[0] != M0 - 5]
    return out


async def _paseo(flujos: dict) -> tuple[list[int], list[bool]]:
    """(avisos de divergencia, estado) de cada 5 min, de M0-35 a M0+5."""
    estado, cache, avisos, vivo = seg.nuevo(), {}, [], []
    for minuto in range(M0 - 35, M0 + 10, 5):
        t = textos(await tic(Base(minuto, **flujos), estado, cache, minuto))
        avisos.append(t.count("el perpetuo hace lo contrario"))
        vivo.append(estado["vivo"].get("SOL|DIV"))
    return avisos, vivo


@pytest.mark.parametrize("falta", ["perp", "cont"])
async def test_un_bloque_que_falta_no_apaga_la_divergencia_ni_la_vuelve_a_avisar(falta):
    avisos, vivo = await _paseo(_flujos(falta))
    assert avisos == [1, 0, 0, 0, 0, 0, 0, 0, 0] and vivo == [True] * 9, "el estado nunca dejo de ser SI: un solo aviso"


async def test_con_los_dos_bloques_el_no_apaga_y_el_si_avisa_otra_vez():
    flujos = _flujos()
    flujos["cont"] = [(b, e, 1.0 if b == M0 - 5 else x) for b, e, x in flujos["cont"]]  # el bloque esta y ya no se oponen
    avisos, vivo = await _paseo(flujos)
    assert avisos == [1, 0, 0, 0, 0, 0, 0, 0, 1] and vivo == [True] * 7 + [False, True]


async def test_sin_el_contado_no_hay_absorcion_de_contado_que_registrar():
    async def claves(falta: str | None) -> list[str]:
        d = await seg.lee(Base(M0, **_flujos(falta)), "SOL", M0, {})
        return [c["clave"].rsplit("|", 1)[0] for c in seg.senales(d, "SOL", M0)[0]]
    sin, con = await claves("cont"), await claves(None)
    assert "DIV" not in sin and "ABS|contado" not in sin and "ABS|perpetuo" in sin
    assert "DIV" in con and "ABS|contado" in con

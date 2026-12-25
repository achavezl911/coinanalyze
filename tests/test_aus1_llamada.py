"""AUS1-N3 · una llamada que no dice lo que gasto cuenta por su peor caso, no por 0. Sin red."""

from __future__ import annotations

import httpx
import pytest

from app.bot import llm


async def _llama(usage: dict, status: int = 200) -> dict:
    def responde(r):
        if r.url.path.endswith("count_tokens"):
            return httpx.Response(200, json={"input_tokens": 1000})
        return httpx.Response(status, json={"content": [{"type": "text", "text": "hola"}], "stop_reason": "end_turn", "usage": usage})
    async with httpx.AsyncClient(transport=httpx.MockTransport(responde)) as http:
        return await llm.llama(http, "k", "estable", "texto", gastado=0.0, tope=3.0, effort="low")


@pytest.mark.parametrize("usage", [{"input_tokens": 1000}, {"output_tokens": 50}, {"input_tokens": 1000, "output_tokens": None},
                                   {"cache_read_input_tokens": 900}])
async def test_sin_la_entrada_o_la_salida_se_apunta_el_peor_caso_y_el_texto_llega(usage):
    r = await _llama(usage)
    assert r["coste"] == llm.reserva(1000, "low") and r["estimado"] is True and r["texto"] == "hola" and r["error"] is None
    assert (r["entrada"], r["salida"]) == (1000, llm.MAX_TOKENS["low"])
    assert (await _llama(usage, 500))["coste"] == llm.reserva(1000, "low")


async def test_con_la_entrada_y_la_salida_el_coste_es_el_de_siempre_y_sin_cache_es_que_no_la_hubo():
    r = await _llama({"input_tokens": 1000, "output_tokens": 0})
    assert (r["coste"], r["estimado"], r["salida"]) == (pytest.approx(0.004), False, 0), "0 tokens de salida, dichos, son 0"
    r = await _llama({"input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 900, "cache_creation_input_tokens": None})
    assert r["coste"] == pytest.approx(100 * 4e-6 + 50 * 20e-6 + 900 * 0.2e-6) and r["entrada"] == 1000 and r["cache"]["escrita"] == 0

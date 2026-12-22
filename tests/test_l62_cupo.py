"""L62, punto 4 · una fuente muda no gasta el cupo de peticiones de las demas en una corrida de recupera.

El cupo se daba por urgencia a secas: una serie muda con mucho atraso se llevaba las 60 peticiones (cada una vacia) y las
otras se quedaban sin pedir. Ahora cada fuente con trabajo tiene su parte y lo que no gasta pasa a las que siguen.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
from l62_apoyo import (
    BTC,
    ETH,
    FUNDING,
    OI,
    P5,
    PREVISTO,
    SOL,
    Proveedor,
    corre,
    esquema_nuevo,
    fila,
    hueco,
)

import scripts.recupera_huecos as R
from app.coinalyze import CoinalyzeError

T = datetime(2026, 12, 20, 12, tzinfo=UTC)
HORA = timedelta(hours=1)
LARGOS = "long-short-ratio-history"


@pytest.fixture
async def base():
    async with esquema_nuevo() as b:
        yield b[0]


async def _atraso(conn, feed: str, n: int, horas: int = 150, **k) -> list[int]:
    """n huecos de un bucket, separados: cada uno son dos peticiones a una fuente muda (solo y con sus vecinos)."""
    return [await hueco(conn, T - horas * HORA + i * 3 * P5, feed=feed, **k) for i in range(n)]


def _por_fuente(p: Proveedor) -> Counter:
    return Counter(e for e, *_ in p.pedidas)


async def test_la_muda_no_deja_sin_pedir_a_las_otras(base) -> None:
    await _atraso(base, "funding_rate", 40)  # la mas vieja: en la base se lleva las 60
    otras = [*await _atraso(base, "long_short_ratio", 3, 60), *await _atraso(base, "predicted_funding_rate", 2, 60)]
    p = Proveedor(mudos={FUNDING})
    r = await corre(base, p, T)
    assert [(await fila(base, g))["status"] for g in otras] == ["recovered"] * 5
    # 20 por fuente; largos gasta 3 y prevista 2: las 35 que sobran vuelven a la que sigue pidiendo
    assert _por_fuente(p) == {FUNDING: 55, LARGOS: 3, PREVISTO: 2}
    assert r["pedidas"] == 60 and r["cortado_por_tope"] is True and r["recuperados"] == 5


async def test_una_fuente_que_contesta_tampoco_se_lleva_la_parte_de_otra(base) -> None:
    await _atraso(base, "funding_rate", 80)
    await _atraso(base, "predicted_funding_rate", 80, 100)
    p = Proveedor()
    r = await corre(base, p, T, limite=21)
    assert _por_fuente(p) == {FUNDING: 11, PREVISTO: 10} and r["pedidas"] == r["recuperados"] == 21


@pytest.mark.parametrize("limite,cortado", [(6, False), (5, True)], ids=["justo", "una_menos"])
async def test_borde_del_cupo(base, limite, cortado) -> None:
    await _atraso(base, "funding_rate", 3)
    await _atraso(base, "long_short_ratio", 3, 100)
    r = await corre(base, Proveedor(), T, limite=limite)
    assert (r["pedidas"], r["cortado_por_tope"]) == (limite, cortado) and r["pendientes"] == 6 - limite


async def test_cupo_cero_y_nada_que_pedir(base) -> None:
    r = await corre(base, Proveedor(), T, limite=0)
    assert (r["pedidas"], r["cortado_por_tope"], r["pendientes"]) == (0, False, 0)
    await _atraso(base, "funding_rate", 1)
    r = await corre(base, Proveedor(), T, limite=0)
    assert (r["pedidas"], r["cortado_por_tope"], r["pendientes"]) == (0, True, 1)


async def test_si_el_cupo_sobra_el_orden_es_el_de_la_urgencia(base) -> None:
    """Sin tocar el tope, lo pedido y su orden son los de antes: por lo que le queda a cada union, mezclando fuentes."""
    esperado = []
    for i, (feed, endpoint) in enumerate([("funding_rate", FUNDING), ("long_short_ratio", LARGOS)] * 3):
        # largos tiene 200 h de horizonte y funding 192: a la par en el tiempo, vence antes funding
        ini = T - 150 * HORA + i * HORA
        await hueco(base, ini, feed=feed)
        esperado.append((ini + (192 if endpoint == FUNDING else 200) * HORA, endpoint, ini))
    p = Proveedor()
    await corre(base, p, T)
    assert [(e, a) for e, _, a, _ in p.pedidas] == [(e, a) for _, e, a in sorted(esperado)]


async def test_un_hueco_de_varios_trozos_sigue_donde_se_quedo_y_no_repite(base) -> None:
    """La muda, con 5 dias seguidos (5 trozos de 24 h) y su parte agotada en la primera vuelta: en la segunda pide los
    trozos que le faltan, no otra vez los primeros."""
    await hueco(base, T - 150 * HORA, T - 30 * HORA, feed="funding_rate")
    await _atraso(base, "long_short_ratio", 1, 60)
    p = Proveedor(mudos={FUNDING})
    r = await corre(base, p, T, limite=6)
    assert [a for e, _, a, _ in p.pedidas if e == FUNDING] == [T - 150 * HORA + i * 24 * HORA for i in range(5)]
    assert r["pedidas"] == 6 and r["cortado_por_tope"] is False


async def test_lo_guardado_antes_del_corte_se_concilia(base) -> None:
    """Un hueco de dos dias con cupo para uno: lo guardado queda y el hueco sigue abierto; la siguiente lo cierra."""
    g = await hueco(base, T - 100 * HORA, T - 52 * HORA, feed="funding_rate")
    assert (await corre(base, Proveedor(), T, limite=1))["cortado_por_tope"] is True
    assert await base.fetchval("SELECT count(*) FROM funding_rate") == 288
    assert (await fila(base, g))["status"] == "unresolved"
    r = await corre(base, Proveedor(), T, limite=1)
    assert r["cortado_por_tope"] is False and (await fila(base, g))["status"] == "recovered"


async def test_una_fuente_con_error_no_para_a_las_demas_y_la_corrida_acaba_en_error(base, capsys) -> None:
    viejo = await _atraso(base, "funding_rate", 5)
    otras = await _atraso(base, "long_short_ratio", 2, 60)
    p = Proveedor(caidos={FUNDING})
    with pytest.raises(CoinalyzeError, match="404"):  # sin latido, como en la base
        await corre(base, p, T)
    assert _por_fuente(p) == {FUNDING: 1, LARGOS: 2}
    assert [(await fila(base, g))["status"] for g in otras] == ["recovered"] * 2
    assert {(await fila(base, g))["status"] for g in viejo} == {"unresolved"}
    assert "funding_rate@5min@binance da error" in capsys.readouterr().err


async def test_con_el_proveedor_entero_caido_se_prueban_dos_fuentes_y_no_mas(base) -> None:
    for feed in ("funding_rate", "predicted_funding_rate", "long_short_ratio", "open_interest_5min"):
        for s in (BTC, ETH, SOL):
            await _atraso(base, feed, 3, symbol=s)
    p = Proveedor(caidos={FUNDING, PREVISTO, LARGOS, OI})
    with pytest.raises(CoinalyzeError):
        await corre(base, p, T, permitidos=(BTC, ETH, SOL))
    assert len(p.pedidas) == R.CAIDAS_SEGUIDAS == 2

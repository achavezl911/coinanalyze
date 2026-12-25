"""CAP-9 · 1 y 7: el OI viejo no pasa por nuevo, y una foto de opciones sin filas no es una foto. Y lo que hace un reloj que retrocede."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cap9_util import Base, Corte
from test_derivados_vivo import GRABADO
from test_opciones_oi import FIXTURE

from app import derivados as d
from app import opciones_oi as oo

T0 = 1_797_000_000
PRIMA = GRABADO["binance"]["BTC"]["premiumIndex"]
TRIM = d.Contrato("binance_usdm", "BTCUSDT_270326", "BTC", "USDT", (T0 + 90 * 86400) * 1000)


def _par(atras_ms: int, par: str = "BTCUSDT") -> tuple[dict, dict]:
    marca = T0 * 1000
    return ({"symbol": par, "openInterest": "80000", "time": marca - atras_ms}, {**PRIMA, "symbol": par, "time": marca})


@pytest.mark.parametrize(("atras", "vale"), [(5_000, True), (20_000, True), (60_000, True), (60_001, False), (1_800_000, False),
                                             (-60_000, True), (-60_001, False)])
def test_el_borde_del_perpetuo(atras, vale):
    """Tambien al reves: una marca que se paro junto a un OI que sigue es el mismo fallo."""
    if vale:
        m = d.binance(*_par(atras), "BTC", T0 + 1.0)
        assert m.ts_ms == T0 * 1000 + max(0, -atras)
    else:
        with pytest.raises(d.Rota, match="mas de 60 s antes"):
            d.binance(*_par(atras), "BTC", T0 + 1.0)


@pytest.mark.parametrize(("atras", "vale"), [(840_000, True), (1_800_001, True), (4_080_000, True), (7_259_000, True),
                                             (10_800_000, True), (10_800_001, False), (-60_001, False)])
def test_el_borde_del_trimestral(atras, vale):
    """840 s quieto es lo que se vio en 140 en un dia sin que fallara nada; 4.080 s, ETHUSDT_261225 el domingo 2026-08-16 de 07:56 a 09:04Z;
    7.258, el peor rato sin una operacion de diez contratos en quince meses. La hora del OI es la de la ultima operacion."""
    if vale:
        assert d.binance_contrato(*_par(atras, TRIM.symbol), TRIM, T0 + 1.0).oi_base == 80000
    else:
        with pytest.raises(d.Rota):
            d.binance_contrato(*_par(atras, TRIM.symbol), TRIM, T0 + 1.0)


def test_sin_hora_no_hay_muestra():
    oi, prima = _par(5000)
    for k in ({**oi, "time": None}, {k: v for k, v in oi.items() if k != "time"}):
        with pytest.raises(d.Rota, match="time"):
            d.binance(k, prima, "BTC", T0 + 1.0)


async def _corre(atras_de, segundos: int):
    """El colector de perpetuos con una bolsa falsa: a los `s` segundos el OI lleva atras_de(s) de retraso."""
    reloj = {"t": float(T0)}

    def servidor(req: httpx.Request) -> httpx.Response:
        par = req.url.params["symbol"]
        t = int(reloj["t"] * 1000)
        if req.url.path.endswith("openInterest"):
            return httpx.Response(200, json={"symbol": par, "openInterest": "80000", "time": t - int(atras_de(reloj["t"] - T0) * 1000)})
        return httpx.Response(200, json={**GRABADO["binance"][par.removesuffix("USDT")]["premiumIndex"], "time": t})

    async with httpx.AsyncClient(transport=httpx.MockTransport(servidor)) as cliente:
        col = d.Colector(cliente, float(T0))
        for s in range(0, segundos, 2):
            reloj["t"] = T0 + float(s)
            await col.sondea("binance_usdm", reloj=lambda: reloj["t"])
            if s % 5 < 2:
                col.corte(reloj["t"] + 0.5)
        return col, reloj["t"]


async def test_una_cifra_que_se_repite_con_su_hora_al_dia_no_es_un_hueco():
    col, t = await _corre(lambda _s: 6.0, 300)
    assert not [k for k in col.huecos if k[0] == "binance_usdm"] and col.estados(t)["binance_usdm", "BTC"][0] == "ok"


async def test_el_hueco_dice_su_motivo_una_vez_y_se_cierra_al_volver():
    """Parado de los 100 a los 300 s. El motivo no lleva los segundos: un solo tramo y no uno por lectura."""
    col, _ = await _corre(lambda s: s - 95 if 100 <= s < 300 else 5.0, 400)
    (clave, (hasta, evidencia, motivo)), = [(k, v) for k, v in col.huecos.items() if k[:2] == ("binance_usdm", "BTC")]
    assert T0 + 140 <= clave[2] <= T0 + 156 and hasta == T0 + 300 and evidencia == "source_failure"
    assert "el OI de la respuesta es de mas de 60 s antes que su marca" in motivo
    assert len(col.motivos[clave]) == 1


async def test_el_freno_no_se_alarga_con_el_reloj():
    """Sospecha 3 de la revision, probada: con el reloj una hora atras el freno de 60 s duraba 61 min."""
    reloj, pedidas = {"t": float(T0)}, []

    def servidor(req):
        pedidas.append(reloj["t"])
        return httpx.Response(429 if len(pedidas) <= 6 else 500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(servidor)) as cliente:
        col = d.Colector(cliente, float(T0))
        tri = d.Trimestrales(cliente, float(T0), col)
        await col.sondea("binance_usdm", reloj=lambda: reloj["t"])
        n = len(pedidas)
        for salto, frenado in ((-3600.0, True), (-3600 + 59.0, True), (-3600 + 60.0, False)):
            reloj["t"] = T0 + salto
            assert tri.frenado("binance_usdm", reloj["t"]) is frenado
            await col.sondea("binance_usdm", reloj=lambda: reloj["t"])
            assert (len(pedidas) == n) is frenado


async def test_los_avisos_siguen_saliendo_con_el_reloj_atras():
    col, t = await _corre(lambda _s: 5.0, 4)
    assert len(col.avisos(t)) == 3
    for s in col.series.values():
        s.avisada = None
    assert len(col.avisos(t + 0.5)) == 0 and len(col.avisos(t - 3600)) == 3


# ------------------------------------------------------------------------------------------------ las opciones
def _vacia(_f):
    return []


def _ilegible(f):
    return [{**x, "underlying_price": None} for x in f]


async def _foto(malos: dict[str, int], rompe=_vacia, pool_de=None):
    """`malos`: cuantas veces contesta mal cada grupo antes de contestar bien."""
    quedan, pedidas = dict(malos), []

    def servidor(req: httpx.Request) -> httpx.Response:
        c = parse_qs(urlsplit(str(req.url)).query)["currency"][0]
        pedidas.append(c)
        mal = quedan.get(c, 0) > 0
        quedan[c] = quedan.get(c, 0) - 1
        return httpx.Response(200, content=json.dumps({"jsonrpc": "2.0", "result": rompe(FIXTURE[c]) if mal else FIXTURE[c]}))

    async def espera(_s):
        return None

    ahora = datetime.now(UTC).replace(hour=1, minute=5, second=2, microsecond=0)
    async with Base() as base, Corte() as cable, httpx.AsyncClient(transport=httpx.MockTransport(servidor)) as cliente:
        pool = await cable.pool(base)
        if pool_de:
            cable.arma(pool_de)
        await oo.foto_de_la_hora(pool, None, client=cliente, reloj=lambda: ahora, espera=espera)
        filas = [tuple(f) for f in await base.conn.fetch("SELECT liquidacion, symbol, instrumento, oi_base FROM opciones_oi ORDER BY 1, 2, 3")]
        f = await base.conn.fetchrow("SELECT estado, filas, saltadas, detalle FROM opciones_oi_foto")
        await pool.close()
        return filas, dict(f) if f else None, pedidas


@pytest.mark.parametrize("rompe", [_vacia, _ilegible])
async def test_solo_se_vuelve_a_pedir_el_grupo_sin_filas(rompe):
    buenas, f0, _ = await _foto({})
    filas, f, pedidas = await _foto({"ETH": 1}, rompe)
    assert filas == buenas and f == f0 and f["estado"] == "ok" and pedidas == ["BTC", "ETH", "USDC", "ETH"]


async def test_si_sigue_sin_filas_acaba_en_parcial_o_en_error_y_lo_dice():
    _, f, pedidas = await _foto({"ETH": 99}, _ilegible)
    assert f["estado"] == "parcial" and f["detalle"].startswith("ETH: ninguna fila util (") and len(pedidas) == 3 + len(oo.ESPERAS_S)
    filas, f, _ = await _foto(dict.fromkeys(oo.GRUPOS, 99))
    assert filas == [] and (f["estado"], f["filas"]) == ("error", 0)


@pytest.mark.parametrize("como", ["antes", "despues"])
async def test_un_fallo_de_la_base_no_se_lleva_la_foto_de_la_hora(como):
    """De la familia: con la base caida al escribir, la foto se tiraba y esa hora no la da nadie despues."""
    buenas, f0, _ = await _foto({})
    filas, f, pedidas = await _foto({}, pool_de=como)
    assert filas == buenas and f == f0 and len(pedidas) == 6

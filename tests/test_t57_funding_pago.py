"""T57 · la captura de los pagos de funding (app/funding_pago.py) y del previsto de OKX (app/derivados.py).

(a) las tres respuestas y las que no se entienden; (b) el intervalo real y los pagos que faltan, sin base; (c) la pasada
contra las bolsas de mentira y Postgres: ausente, tarde, repetido, desordenado, corregido, bolsa caida, reloj adelantado y
los bordes; (d) K04 da por buenos los huecos que declara; (e) la primera carga; (f) el previsto de OKX, apagado y encendido."""

from __future__ import annotations

import asyncio
import json
import os
import random
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import asyncpg
import httpx
import pytest
from t57_bolsas import (
    Bolsas,
    H,
    Pool,
    base_que_se_deshace,
    dsn,
    en_punto,
    ms,
    planta,
    responde,
    serie,
)

from app import derivados as d
from app import funding_pago as fp

ROOT = Path(__file__).resolve().parents[1]
BI, BY, OK = fp.VENUES
T0 = datetime(2026, 12, 14, 8, tzinfo=UTC)
S = timedelta(seconds=1)


def cada(*saltos: int) -> list[datetime]:
    """Horas de pago separadas por esas horas, desde T0."""
    horas = [T0]
    for h in saltos:
        horas.append(horas[-1] + h * H)
    return horas


# --------------------------------------------------------------------------------------------- (a)
@pytest.mark.parametrize("venue", fp.VENUES)
def test_a_cada_bolsa_con_su_formato(venue):
    pagos = {T0: "0.00001806", T0 - 8 * H: "-0.0000722", T0 - 16 * H: "0"}
    q = {"startTime": "0", "endTime": str(ms(T0) + 9), "after": str(ms(T0) + 9), "limit": "100"}
    resp = responde(venue, "SOL", pagos, q)
    assert fp.lee(venue, resp, "SOL") == [(T0 - 16 * H, Decimal(0)), (T0 - 8 * H, Decimal("-0.0000722")), (T0, Decimal("0.00001806"))]
    with pytest.raises(fp.Rota, match="simbolo"):
        fp.lee(venue, resp, "BTC")


def _filas(venue, resp):
    return resp if venue == BI else resp["result"]["list"] if venue == BY else resp["data"]


CAMPOS = {BI: ("fundingTime", "fundingRate"), BY: ("fundingRateTimestamp", "fundingRate"), OK: ("fundingTime", "realizedRate")}


@pytest.mark.parametrize("venue", fp.VENUES)
@pytest.mark.parametrize(("campo", "valor"), [(0, None), (0, "ayer"), (0, 1_700_000_000), (0, True), (1, ""), (1, None),
                                              (1, "NaN"), (1, "1"), (1, 0.0001)])
def test_a_una_respuesta_que_no_se_entiende_no_da_pagos(venue, campo, valor):
    q = {"startTime": "0", "endTime": str(ms(T0) + 9), "after": str(ms(T0) + 9), "limit": "100"}
    resp = responde(venue, "BTC", serie(T0, 3), q)
    _filas(venue, resp)[1][CAMPOS[venue][campo]] = valor
    with pytest.raises(fp.Rota):
        fp.lee(venue, resp, "BTC")


def test_a_errores_con_200_y_dos_tasas_para_un_pago():
    for venue, resp in ((BY, {"retCode": 10006, "retMsg": "Too many visits", "result": {}}), (OK, {"code": "50011", "msg": "x", "data": []}),
                        (BI, {"code": -1121, "msg": "Invalid symbol."}), (BY, []), (OK, None)):
        with pytest.raises(fp.Rota):
            fp.lee(venue, resp, "BTC")
    fila = {"symbol": "BTCUSDT", "fundingTime": ms(T0), "fundingRate": "0.0001"}
    assert fp.lee(BI, [fila, dict(fila)], "BTC") == [(T0, Decimal("0.0001"))]  # repetido igual: uno
    with pytest.raises(fp.Rota, match="dos tasas"):
        fp.lee(BI, [fila, {**fila, "fundingRate": "0.0002"}], "BTC")


# --------------------------------------------------------------------------------------------- (b)
@pytest.mark.parametrize(("saltos", "esperado"), [
    ((8, 8), [None, 8, 8]), ((4, 4), [None, 4, 4]), ((2, 2), [None, 2, 2]), ((1, 1), [None, 1, 1]),
    ((8, 4, 4, 2, 1), [None, 8, 4, 4, 2, 1]),  # baja: se ve en el primer pago
    ((4, 4, 8), [None, 4, 4, None]),  # sube y no se sabe: cambio de intervalo o un pago que falta
    ((4, 4, 8, 8), [None, 4, 4, 8, 8]),  # el siguiente lo confirma
    ((4, 4, 8, 4), [None, 4, 4, None, 4]),  # el siguiente lo desmiente: faltaba uno
    ((9, 9), [None, None, None]),  # mas de 8 h no es un intervalo
    ((8, 16, 8), [None, 8, None, 8]), ((8, 9), [None, 8, None]), ((1, 8, 1), [None, 1, None, 1]), ((), [None]),
])
def test_b_el_intervalo_sale_de_los_pagos(saltos, esperado):
    assert fp.intervalos(cada(*saltos)) == esperado


def test_b_un_pago_fuera_de_la_hora_no_tiene_intervalo():
    assert fp.intervalos([]) == []
    assert fp.intervalos([T0, T0 + 8 * H + timedelta(minutes=1)]) == [None, None]


def test_b_cortar_en_t_no_cambia_nada_de_antes():
    """Lo que ya se sabia en T no cambia al llegar mas pagos; solo se confirma lo que en T se decia no saber."""
    azar = random.Random(57)
    for _ in range(300):
        horas = cada(*(azar.choice((1, 2, 4, 8, 16)) for _ in range(12)))
        entera = fp.intervalos(horas)
        for k in range(1, len(horas)):
            corte = fp.intervalos(horas[:k])
            assert [e for e, c in zip(entera, corte, strict=False) if c is not None] == [c for c in corte if c is not None]
            assert all(c is not None or e is None or i == k - 1 for i, (e, c) in enumerate(zip(entera, corte, strict=False)))


def test_b_los_que_faltan_y_el_borde_de_la_espera():
    horas = cada(4, 4)
    toca = horas[-1] + 4 * H
    assert fp.faltan(horas, toca + fp.GRACIA - S) == [] and fp.faltan(horas, toca + fp.GRACIA) == [(toca, 4)]
    assert fp.faltan(horas, toca + 4 * H + fp.GRACIA) == [(toca, 4), (toca + 4 * H, 4)]
    assert fp.faltan(cada(8, 16, 8), T0 + 32 * H) == [(T0 + 16 * H, 8)]
    assert fp.faltan(cada(1, 4, 1), T0 + 6 * H) == [(T0 + k * H, 1) for k in (2, 3, 4)]
    assert fp.faltan(cada(4, 4, 8, 8), T0 + 24 * H) == []  # confirmado: cambio el intervalo, no falta ninguno
    assert fp.faltan([], T0) == []


def test_b_la_pasada_es_tras_cada_hora_y_antes_si_falta_algo():
    en_hora = T0.timestamp()
    assert fp.proxima_pasada(en_hora + 89, False) == en_hora + 90
    assert fp.proxima_pasada(en_hora + 90, False) == en_hora + 3690
    assert fp.proxima_pasada(en_hora + 90, True) == en_hora + 390
    assert fp.proxima_pasada(en_hora + 3600, True) == en_hora + 3690


# --------------------------------------------------------------------------------------------- (c)
@pytest.fixture
async def conn():
    async with base_que_se_deshace() as c:
        yield c


class Banco:
    def __init__(self, conn) -> None:
        self.conn, self.bolsas = conn, Bolsas()
        self.pagos = fp.Pagos(fp.Historia(self.bolsas.cliente()))

    async def pasa(self, ahora: datetime) -> tuple[str, str]:
        await self.pagos.vuelta(Pool(self.conn), None, lambda: ahora.timestamp())
        return self.pagos.estado()

    async def filas(self, venue=BI, activo="BTC"):
        return [(f["ts"], f"{f['tasa']:f}", f["intervalo_h"]) for f in await self.conn.fetch(
            "SELECT * FROM funding_pago WHERE venue=$1 AND symbol=$2 ORDER BY ts", venue, activo)]

    async def huecos(self):
        return [tuple(f) for f in await self.conn.fetch(
            "SELECT exchange, symbol, start_ts, status, recovery_metadata->>'method' FROM data_gap WHERE feed='funding_pago' ORDER BY id")]


@pytest.fixture
async def banco(conn):
    b = Banco(conn)
    for v in fp.VENUES:
        for a in fp.ACTIVOS:
            b.bolsas.pagos[v, a] = serie(T0, 12)
    return b


async def test_c_nueve_series_tres_dias_y_repetir_no_cambia_nada(banco):
    assert await banco.pasa(T0 + 90 * S) == ("ok", "series=9/9 escritos=81 ultimo=2026-12-14T08:00Z")
    assert await banco.filas(OK, "SOL") == [(T0 - k * 8 * H, "0.0001", None if k == 8 else 8) for k in range(8, -1, -1)]
    antes = await banco.conn.fetch("SELECT ctid, xmin, * FROM funding_pago ORDER BY venue, symbol, ts")
    assert (await banco.pasa(T0 + H))[0] == "ok" and not await banco.huecos()
    assert await banco.conn.fetch("SELECT ctid, xmin, * FROM funding_pago ORDER BY venue, symbol, ts") == antes


async def test_c_el_borde_exacto_de_los_tres_dias(banco):
    """Con pagos ya guardados se vuelven a pedir 72 h: el de hace 72 h justas entra; con un segundo mas, ya no."""
    await planta(banco.conn, BI, "BTC", {T0 - 80 * H: "0.0001", T0: "0.0001"}, recibido=T0)
    await banco.pasa(T0 + S)
    assert (T0 - 72 * H) not in {f[0] for f in await banco.filas()}
    await banco.pasa(T0)
    assert (T0 - 72 * H) in {f[0] for f in await banco.filas()}


async def test_c_una_parada_de_mas_de_tres_dias_se_recupera_entera(banco):
    await banco.pasa(T0 - 88 * H)
    banco.bolsas.pagos[BI, "BTC"] = serie(T0, 30)
    await banco.pasa(T0 + H)
    horas = [f[0] for f in await banco.filas()]
    assert horas[-1] - horas[0] == (len(horas) - 1) * 8 * H and horas[-1] == T0 and not [h for h in await banco.huecos() if h[0] == BI]


async def test_c_falta_un_pago_llega_tarde_y_se_cierra_solo(banco):
    b = banco.bolsas.pagos[BI, "BTC"]
    await banco.pasa(T0 + 90 * S)
    ahora = T0 + 8 * H
    for v in fp.VENUES:
        for a in fp.ACTIVOS:
            if (v, a) != (BI, "BTC"):
                banco.bolsas.pagos[v, a][ahora] = "0.0002"
    assert (await banco.pasa(ahora + fp.GRACIA - S))[0] == "ok" and not await banco.huecos()  # aun no falta
    estado, detalle = await banco.pasa(ahora + fp.GRACIA)
    assert estado == "degraded" and "binance_usdm BTC: falta el pago de 12-14T16:00Z" in detalle
    assert await banco.huecos() == [(BI, "BTC", ahora, "unresolved", None)]
    assert banco.pagos.proxima == (ahora + fp.GRACIA).timestamp() + fp.REINTENTO_S  # se reintenta sin esperar a la hora
    assert (ahora, "0", None) not in await banco.filas() and len(await banco.filas()) == 9  # nunca un 0
    b[ahora] = "-0.0003"
    assert (await banco.pasa(ahora + H))[0] == "ok"
    assert (await banco.filas())[-1] == (ahora, "-0.0003", 8)
    assert await banco.huecos() == [(BI, "BTC", ahora, "recovered", "present_in_table")]


async def test_c_la_bolsa_no_lo_publica_nunca_y_despues_si(banco):
    """Llega el siguiente y el de en medio no: ausencia en la fuente, y el siguiente queda sin intervalo. Si al final sale, el
    hueco se cierra y quien lee ya sabe los dos intervalos (test_t57_funding_bolsas.py)."""
    b = banco.bolsas.pagos[BI, "BTC"] = serie(T0, 12, 4)
    await banco.pasa(T0 + 90 * S)
    b[T0 + 8 * H] = "0.0001"
    await banco.pasa(T0 + 8 * H + 90 * S)
    assert (await banco.filas())[-1] == (T0 + 8 * H, "0.0001", None)
    assert [h for h in await banco.huecos() if h[0] == BI] == [(BI, "BTC", T0 + 4 * H, "unrecoverable", "source_response_absence")]
    b[T0 + 4 * H] = "0.0004"  # desordenado: entra detras del que va despues
    await banco.pasa(T0 + 9 * H)
    assert (await banco.filas())[-2:] == [(T0 + 4 * H, "0.0004", 4), (T0 + 8 * H, "0.0001", None)]
    assert [h[3:] for h in await banco.huecos() if h[:2] == (BI, "BTC")] == [("recovered", "present_in_table")]


async def test_c_cambia_el_intervalo_a_mitad(banco):
    b = banco.bolsas.pagos[BY, "SOL"]
    await banco.pasa(T0 + 90 * S)
    for k, h in enumerate((4, 8, 10, 11, 12)):
        b[T0 + h * H] = f"0.000{k + 1}"
    await banco.pasa(T0 + 12 * H + 90 * S)
    assert [f[2] for f in await banco.filas(BY, "SOL")][-5:] == [4, 4, 2, 1, 1]
    assert not [h for h in await banco.huecos() if h[0] == BY and h[1] == "SOL"]


async def test_c_la_bolsa_corrige_y_lo_guardado_se_queda(banco):
    await banco.pasa(T0 + 90 * S)
    banco.bolsas.pagos[BY, "ETH"][T0] = "0.0005"
    estado, detalle = await banco.pasa(T0 + H)
    assert estado == "degraded" and "bybit_linear ETH 2026-12-14T08:00Z: guardado 0.0001, ahora dice 0.0005" in detalle
    assert (await banco.filas(BY, "ETH"))[-1] == (T0, "0.0001", 8)


@pytest.mark.parametrize("estado_http", [503, 429])
async def test_c_una_bolsa_caida_no_quita_las_otras_y_su_hueco_espera(banco, estado_http):
    await banco.pasa(T0 + 90 * S)
    for v in fp.VENUES:
        for a in fp.ACTIVOS:
            banco.bolsas.pagos[v, a][T0 + 8 * H] = "0.0001"
    banco.bolsas.cae[OK] = estado_http
    estado, detalle = await banco.pasa(T0 + 8 * H + fp.GRACIA)
    assert estado == "degraded" and "okx_swap BTC" in detalle
    assert [h[:4] for h in await banco.huecos()] == [(OK, a, T0 + 8 * H, "unresolved") for a in fp.ACTIVOS]
    assert (await banco.filas(BI))[-1][0] == T0 + 8 * H and (await banco.filas(OK))[-1][0] == T0
    if estado_http == 429:  # el freno vale para la casa entera: BTC lo recibe y ETH y SOL ya no se piden
        assert [p[1] for p in banco.bolsas.pedidas if p[0] == OK].count("ETH") == 1
    banco.bolsas.cae.clear()
    assert (await banco.pasa(T0 + 9 * H))[0] == "ok"
    assert {h[3] for h in await banco.huecos()} == {"recovered"} and len(await banco.huecos()) == 3


async def test_c_el_freno_de_otro_colector_de_la_misma_casa_tambien_para():
    h = fp.Historia(None, lambda: [{BI: 0.0}, {BI: 50.0, "bybit_inverse": 70.0}])  # type: ignore[arg-type]
    assert h.frenada(BI, 40.0) == 10.0 and h.frenada(BY, 40.0) == 30.0 and h.frenada(OK, 40.0) <= 0 and h.frenada(BI, 50.0) <= 0


async def test_c_el_reloj_de_la_bolsa_va_por_delante(banco):
    """30 s de adelanto se admiten (y quien lee no lo ensena hasta su hora); uno mas no es un pago todavia."""
    banco.bolsas.pagos[BY, "BTC"][T0 + 8 * H] = "0.0001"
    await banco.pasa(T0 + 8 * H - 31 * S)
    assert (await banco.filas(BY))[-1][0] == T0
    r = await fp.guarda(banco.conn, BY, "BTC", [(T0 + 8 * H, Decimal("0.0001"))], T0 - 72 * H, T0 + 8 * H - 31 * S)
    assert (r.nuevos, r.ultimo) == (0, T0)  # tampoco si la bolsa lo da sin pedirselo
    await banco.pasa(T0 + 8 * H - 30 * S)
    assert (await banco.filas(BY))[-1][0] == T0 + 8 * H


async def test_c_solo_anadir_y_lo_que_no_es_un_pago_no_entra(conn):
    await planta(conn, BI, "BTC", {T0: "0.0001"})
    for sql in ("UPDATE funding_pago SET tasa = 0", "DELETE FROM funding_pago", "TRUNCATE funding_pago"):
        with pytest.raises(asyncpg.PostgresError, match="solo anadir"):
            async with conn.transaction():
                await conn.execute(sql)
    malas = [("deribit", "BTC", T0, "0", 8), (BI, "DOGE", T0, "0", 8), (BI, "ETH", T0 + S, "0", 8), (BI, "ETH", T0, "1", 8),
             (BI, "ETH", T0, "NaN", 8), (BI, "ETH", T0, "0", 0), (BI, "ETH", T0, "0", 9)]
    for venue, activo, ts, tasa, horas in malas:
        with pytest.raises(asyncpg.CheckViolationError):
            async with conn.transaction():
                await planta(conn, venue, activo, {ts: tasa}, horas=horas)


# --------------------------------------------------------------------------------------------- (d)
@pytest.fixture
async def esquema():
    nombre = f"t57_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn(), server_settings={"timezone": "UTC"})
    await c.execute(f'CREATE SCHEMA "{nombre}"')
    await c.execute(f'SET search_path TO "{nombre}", public')
    schema = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
    await c.execute(schema)
    await c.execute(schema)  # la segunda vez, sin error
    try:
        yield c, nombre
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await c.close()


async def test_d_k04_da_por_buenos_los_huecos_y_caza_el_que_se_inventa(esquema, tmp_path):
    c, nombre = esquema
    b = Banco(c)
    ahora = en_punto(datetime.now(UTC)) - 8 * H
    b.bolsas.pagos[BI, "BTC"] = {t: x for t, x in serie(ahora, 9).items() if t != ahora - 24 * H}
    b.bolsas.pagos[BY, "BTC"] = {t: x for t, x in serie(ahora, 9).items() if t != ahora}
    await b.pasa(ahora + H)
    assert sorted((h[0], h[2], h[3]) for h in await b.huecos()) == [(BI, ahora - 24 * H, "unrecoverable"), (BY, ahora, "unresolved")]
    prodsql = tmp_path / "bin/prodsql"
    prodsql.parent.mkdir()
    prodsql.write_text('#!/bin/sh\nexec psql -X -q -At -v ON_ERROR_STOP=1 -d "$TEST_DATABASE_URL" -c "$1"\n')
    prodsql.chmod(0o755)

    def k04() -> tuple[int, str]:
        p = subprocess.run(["bash", str(ROOT / "harness/checks/K04-huecos.sh")], capture_output=True, text=True, env={
            **os.environ, "K04_HARNESS": str(tmp_path), "PGOPTIONS": f"-c search_path={nombre},public -c timezone=UTC"})
        return p.returncode, p.stdout + p.stderr

    assert k04()[0] == 0, k04()
    await c.execute("""UPDATE data_gap SET recovery_metadata = recovery_metadata || '{"window_returned_rows": 1}'
                        WHERE feed = 'funding_pago' AND status = 'unrecoverable'""")
    assert k04()[0] == 1 and "prueba no se sostiene" in k04()[1]


# --------------------------------------------------------------------------------------------- (e)
@pytest.mark.parametrize("venue", fp.VENUES)
async def test_e_la_primera_carga_en_seco_escrita_y_repetida(conn, monkeypatch, venue):
    monkeypatch.setitem(fp.PAGINA, venue, 7)
    bolsas, dichas = Bolsas(), []
    bolsas.pagos[venue, "SOL"] = serie(T0, 21) | serie(T0 + 24 * H, 6, 4)
    async with bolsas.cliente() as cliente:
        h = fp.Historia(cliente)
        a = (h, None, fp.EPOCA, [(venue, "SOL")], T0 + 25 * H)
        assert await fp.carga(*a, dichas.append) == 0 and not await conn.fetchval("SELECT count(*) FROM funding_pago")
        assert "pagos=27" in dichas[0] and "intervalos_h={4: 6, 8: 20}" in dichas[0] and "sin_intervalo=1" in dichas[0]
        assert len(bolsas.pedidas) == 4  # 27 pagos de 7 en 7
        a = (h, conn, *a[2:])
        assert await fp.carga(*a, dichas.append) == 0 and dichas[1].endswith("escritos=27\tcorregidos=0\thuecos_abiertos=0")
        assert await fp.carga(*a, dichas.append) == 0 and "escritos=0" in dichas[2]
        monkeypatch.setattr(fp, "PAGINAS_HISTORIA", 2)
        assert await fp.carga(*a, dichas.append) == 1 and "CORTADA en 2 paginas" in dichas[3]
        bolsas.cae[venue] = 503
        assert await fp.carga(*a, dichas.append) == 1 and "NO LEIDA" in dichas[4]


def test_e_la_orden_no_escribe_si_no_se_le_pide(monkeypatch, capsys):
    vistos = []

    async def carga(historia, conn, desde, series, ahora, di=print):
        vistos.append((conn, desde, series))
        return 0

    monkeypatch.setattr(fp, "carga", carga)
    assert fp.main(["--historia", "--venue", OK, "--symbol", "SOL", "--desde", "2026-11-01"]) == 0
    assert vistos == [(None, datetime(2026, 11, 1, tzinfo=UTC), [(OK, "SOL")])] and "EN SECO" in capsys.readouterr().out
    for malo in ([], ["--historia", "--desde", "2019-08-31"], ["--historia", "--venue", "kraken"]):
        with pytest.raises(SystemExit):
            fp.main(malo)


# --------------------------------------------------------------------------------------------- (f)
def _okx(activo: str, ahora: float, **cambia) -> dict[str, dict]:
    swap, ts = f"{activo}-USDT-SWAP", str(int(ahora * 1000) - 400)
    datos = {
        "funding-rate": {"instId": swap, "fundingRate": "0.0000123", "fundingTime": str(int(ahora // 28800 * 28800 + 28800) * 1000),
                         "nextFundingRate": "", "nextFundingTime": str(int(ahora // 28800 * 28800 + 57600) * 1000), "ts": ts},
        "open-interest": {"instId": swap, "oi": "2700000", "oiCcy": "27000.5", "ts": ts},
        "mark-price": {"instId": swap, "markPx": "47385.6", "ts": ts},
        "index-tickers": {"instId": f"{activo}-USDT", "idxPx": "47405.1", "ts": ts}}
    for que, campos in cambia.items():
        datos[que.replace("_", "-")] |= campos
    return {k: {"code": "0", "msg": "", "data": [v]} for k, v in datos.items()}


def test_f_okx_se_lee_entero_o_no_da_muestra():
    ahora = T0.timestamp() + 100
    m = d.okx(*_okx("BTC", ahora).values(), "BTC", ahora)
    assert (m.venue, m.symbol, m.oi_base, m.funding_previsto) == (OK, "BTC", Decimal("27000.5"), Decimal("0.0000123"))
    assert m.funding_proximo_ms == ms(T0 + 8 * H) and m.marca == Decimal("47385.6") and m.indice == Decimal("47405.1")
    for mal in ({"funding_rate": {"fundingRate": ""}}, {"open_interest": {"oiCcy": "-1"}}, {"mark_price": {"markPx": "0"}},
                {"index_tickers": {"instId": "BTC-USD"}}, {"funding_rate": {"fundingTime": "0"}}):
        with pytest.raises(d.Rota):
            d.okx(*_okx("BTC", ahora, **mal).values(), "BTC", ahora)
    with pytest.raises(d.Rota):
        d.okx({"code": "51001", "msg": "x", "data": []}, *list(_okx("BTC", ahora).values())[1:], "BTC", ahora)


async def test_f_okx_apagado_por_defecto_y_encendido_no_pide_nada_si_la_tabla_no_lo_admite(conn):
    assert type(d.get_settings()).model_fields["DERIVADOS_OKX_PREVISTO"].default is False
    pedidas = []

    def responde_okx(req: httpx.Request) -> httpx.Response:
        pedidas.append(req.url.path)
        return httpx.Response(200, json=_okx(req.url.params["instId"][:3], reloj())[req.url.path.rsplit("/", 1)[1]])

    ahora = (await conn.fetchval("SELECT extract(epoch FROM now())::float8"))
    t = [ahora]

    def reloj() -> float:
        return t[0]

    async with httpx.AsyncClient(transport=httpx.MockTransport(responde_okx)) as cliente:
        col = d.OkxPrevisto(cliente, ahora)
        nuevo = await conn.fetchval("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'derivados_vivo_venue_check'"
                                    " AND conrelid = 'derivados_vivo'::regclass")
        await conn.execute("ALTER TABLE derivados_vivo DROP CONSTRAINT derivados_vivo_venue_check")
        await conn.execute("ALTER TABLE derivados_vivo ADD CONSTRAINT derivados_vivo_venue_check"
                           " CHECK (venue IN ('binance_usdm', 'bybit_linear', 'bybit_inverse'))")  # la base de antes de T57
        assert await d.vuelta_okx(Pool(conn), None, col, reloj) is False and not pedidas
        await conn.execute("ALTER TABLE derivados_vivo DROP CONSTRAINT derivados_vivo_venue_check")
        await conn.execute(f"ALTER TABLE derivados_vivo ADD CONSTRAINT derivados_vivo_venue_check {nuevo}")  # la de schema.sql
        for _ in range(3):
            assert await d.vuelta_okx(Pool(conn), None, col, reloj) is True
        filas = await conn.fetch("SELECT * FROM derivados_vivo WHERE venue = 'okx_swap' ORDER BY symbol")
        assert [(f["symbol"], f["funding_previsto"]) for f in filas] == [(a, Decimal("0.0000123")) for a in d.ACTIVOS]  # sin cambios no repite
        assert len(pedidas) == 36 and d.estado(col, {"avisos": 0, "avisos_fallidos": 0}, t[0])[0] == "ok"
        t[0] = ahora + d.HUECO_TRIM_S  # justo en el borde aun no es un hueco
        col.corte(t[0])
        assert not col.huecos
        col.corte(t[0] + 0.1)
        assert {k[:2] for k in col.huecos} == {(OK, a) for a in d.ACTIVOS}


def test_las_respuestas_de_mentira_son_json():
    q = {"startTime": "0", "endTime": str(ms(T0)), "after": str(ms(T0)), "limit": "5"}
    assert all(json.dumps(responde(v, "BTC", serie(T0, 3), q)) for v in fp.VENUES)


@pytest.mark.parametrize("okx", [False, True])
async def test_el_servicio_arranca_los_pagos_y_okx_solo_si_se_enciende(monkeypatch, okx):
    """_corre de verdad: la pasada de los pagos corre sin tumbarlo, y la tarea de OKX solo existe con el interruptor."""
    from test_l68_trimestrales import servicio

    monkeypatch.setattr(d.get_settings(), "DERIVADOS_OKX_PREVISTO", okx)
    pasadas, arrancadas = asyncio.Event(), []

    async def vuelta(self, pool, own, reloj=None):
        self.proxima = float("inf")
        pasadas.set()

    async def okx_previsto(*_):
        arrancadas.append(1)
        await asyncio.Event().wait()

    monkeypatch.setattr(fp.Pagos, "vuelta", vuelta)
    monkeypatch.setattr(d, "okx_previsto", okx_previsto)
    async with servicio(monkeypatch) as (_, tarea, latidos), asyncio.timeout(30):
        await pasadas.wait()
        while not latidos:
            await asyncio.sleep(0.05)
        assert not tarea.done() and bool(arrancadas) is okx

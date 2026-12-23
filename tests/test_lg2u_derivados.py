"""LG2-U · de quien es un hueco de los derivados, de punta a punta: app/derivados.py contra venues de mentira y con el reloj
plantado, sus escrituras en un Postgres de verdad, y harness/bin/puerta72 leyendolas con sus consultas."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app import derivados as d
from app import respuestas_venue as rv
from tests import test_puerta72_postgres as pg
from tests.puerta72_banco import app
from tests.test_l68_trimestrales import BI, V1, V2, V3, b, banco, y

base = pg.base  # su esquema y su semana sana, con la ventana de aqui
VENCE = datetime(2026, 12, 25, 8, tzinfo=UTC)
SIGUE = datetime(2027, 3, 26, 8, tzinfo=UTC)
B = VENCE + timedelta(hours=7, minutes=30)
A = B - timedelta(hours=72)
VENCEN = (int(VENCE.timestamp() * 1000), int(SIGUE.timestamp() * 1000))
S = (VENCE + timedelta(hours=2)).timestamp()  # donde empieza a leer el colector de las secuencias


@pytest.fixture(autouse=True)
def ventana(monkeypatch):
    for nombre, valor in {"A": A, "B": B, "a": int(A.timestamp()), "b": int(B.timestamp()),
                          "SERIES": [(v, a, A - timedelta(seconds=40), B) for v, a in pg.p72.PERPETUOS]}.items():
        monkeypatch.setattr(pg, nombre, valor)


def contesta(que: str) -> httpx.Response | None:
    """Lo que hace un venue: «ok», un codigo HTTP, «ret N», «rota», «calla» o «sin dns»."""
    if que == "ok":
        return None
    if que == "calla":
        raise httpx.ReadTimeout("")
    if que == "sin dns":
        raise httpx.ConnectError("[Errno -3] Temporary failure in name resolution")
    if que.startswith("ret "):
        return httpx.Response(200, json={"retCode": int(que[4:]), "retMsg": "algo"})
    if que.startswith("rota"):
        return httpx.Response(200, json={"symbol": que})
    return httpx.Response(int(que), request=httpx.Request("GET", "https://x.y/z"))


async def lee(v, col, desde: float, hasta: float, plan, paso: int = 5, pool=None) -> None:
    """El colector de los perpetuos de `desde` a `hasta`. plan(venue, activo, t) -> lo que contesta; None, el proceso esta parado.
    Con `pool`, escribe detras de cada corte, como el servicio: la fila nace con lo que se sabia entonces y se va alargando."""
    def trata(ruta, simbolo):
        return contesta(plan("binance_usdm" if ruta.startswith("/fapi") else "bybit_linear", simbolo[:3], v.ahora))
    v.trata = trata
    t = desde
    while t < hasta:
        if plan("", "", t) is not None:
            v.ahora = t
            for venue in d.VENUES:
                await col.sondea(venue, reloj=lambda: v.ahora)
            col.corte(t + 2.5)
            if pool:
                await d.escribe(pool, None, col)
        t += paso


def tramos(venue: str, *trozos: tuple[float, str | None]):
    """plan de una secuencia: (segundos, respuesta) de los tres perpetuos de un venue («*»: de los dos). Fuera, todo bien."""
    def plan(ve, _a, t):
        t -= S
        for s, que in trozos:
            if 0 <= t < s:
                return que if que is None or venue in ("*", ve) else "ok"
            t -= s
        return "ok"
    return plan


UN_CORTE = "un corte de 3 s de otro venue en ese minuto"
SECUENCIAS = [
    # las cinco de la auditoria (AUD-LG2T, F1 y F2)
    ("*", [(10, "sin dns"), (3000, "ok"), (600, None)], "no", (595, 610), UN_CORTE),
    ("bybit_linear", [(25, "calla"), (215, "429")], "no", (205, 300), ""),
    ("binance_usdm", [(200, "502"), (900, "418")], "no", (890, 970), ""),
    ("binance_usdm", [(25, "rota"), (600, "502")], "si", (20, 30), ""),
    ("bybit_linear", [(600, "403")], "no", (590, 670), ""),
    ("binance_usdm", [(600, "403")], "no", (590, 670), ""),
    # lo mismo, por sus otros lados
    ("bybit_linear", [(600, "ret 10016")], "si", (0, 0), ""), ("bybit_linear", [(600, "ret 10018")], "no", (590, 670), ""),
    ("bybit_linear", [(600, "ret 10006")], "no", (590, 670), ""),
    ("bybit_linear", [(600, "calla")], "si", (0, 0), ""), ("bybit_linear", [(300, "sin dns")], "no", (290, 310), UN_CORTE),
    ("binance_usdm", [(100, "502"), (400, None), (60, "502")], "no", (400, 410), ""),  # 390 en Binance; en Bybit, que iba bien, 405
    ("binance_usdm", [(100, "502"), (150, None), (60, "502")], "si", (150, 160), ""),
    ("binance_usdm", [(100, "rota"), (300, "502"), (100, "rota")], "no", (195, 210), ""),
    ("binance_usdm", [(5, "rota 1"), (5, "502")] * 19, "si", (90, 110), ""),
    ("binance_usdm", [(5, "rota 1"), (5, "502")] * 30, "no", (205, 215), ""),  # 150 s son nuestros, y no caben los 60 motivos
]


async def test_de_quien_es_cada_segundo(base, tmp_path):
    for venue, trozos, veredicto, (poco, mucho), corte in SECUENCIAS:
        quien = f"{venue} {trozos[:3]}"
        tr = base.transaction()
        await tr.start()
        fin = S + sum(s for s, _ in trozos) + 200
        await base.execute("DELETE FROM derivados_vivo WHERE length(symbol) = 3 AND ts >= $1 AND ts < $2", d._ts(S), d._ts(fin))
        if corte:
            t = datetime.fromtimestamp((S + 3010) // 60 * 60 if len(trozos) == 3 else S, UTC)
            await base.execute("UPDATE libro_cobertura SET segundos = 57 WHERE venue = 'okx_spot' AND symbol = 'SOL' AND ts = $1", t)
            await pg._hueco(base, "libro", "okx_spot", "SOL", t, t + timedelta(minutes=1), "disconnect", "libro: minuto con 57 s de 60")
        async with banco(S - 5) as (v, col, _):
            await lee(v, col, S - 5, fin, tramos(venue, *trozos), 10 if fin - S > 3000 else 5, pg._Pool(base))
            await d.escribe(pg._Pool(base), None, col)
            assert not col.huecos and not col.motivos, quien
        filas = await base.fetch("SELECT *, extract(epoch FROM end_ts - start_ts)::float8 AS dura FROM data_gap WHERE feed = 'derivados'")
        for f in filas:
            motivos = json.loads(f["recovery_metadata"])["motivos"]
            assert 0 < len(motivos) <= rv.MOTIVOS_TOPE and abs(sum(s for s, _ in motivos) - f["dura"]) < 0.05, quien
        p, _, _ = await pg._pregunta(base, tmp_path)
        nuestro = max((h.s for h in p.derivados.get("nuestro", ())), default=0)
        assert (p.condiciones[0].veredicto, poco <= nuestro <= mucho) == (veredicto, True), (quien, nuestro, p.derivados)
        await tr.rollback()


@pytest.mark.parametrize("corte,suyo", [(None, 1800), (-85, 1740), (2, 1680)])
async def test_lg2v_un_corte_corto_no_se_lleva_a_la_linea_media_hora_nuestra(base, tmp_path, monkeypatch, corte, suyo):
    """1800 s sin DNS solo en los derivados, y un corte de 3 s de cuatro venues 85 s antes o al empezar: no."""
    cuatro, fin = ("okx_spot", "okx_swap", "deribit_perp", "bitget_usdt"), S + 2000
    await base.execute("DELETE FROM derivados_vivo WHERE length(symbol) = 3 AND ts >= $1 AND ts < $2", d._ts(S), d._ts(fin))
    if corte is not None:
        t = datetime.fromtimestamp((S + corte) // 60 * 60, UTC)
        await base.execute("UPDATE libro_cobertura SET segundos = 57 WHERE venue = ANY($1) AND ts = $2", cuatro, t)
        for venue in cuatro:
            for activo in d.ACTIVOS:
                await pg._hueco(base, "libro", venue, activo, t, t + timedelta(minutes=1), "disconnect", "libro: minuto con 57 s de 60")
        corre, diario = pg.Sin._corre, "".join(app(S + corte + i, "libro", f"libro_disconnected venue={v} error=x code=1006")
                                               for i, v in enumerate(cuatro))
        monkeypatch.setattr(pg.Sin, "_corre", lambda self, que, mando: diario if que == "diario_disconnected" else corre(self, que, mando))
    async with banco(S - 5) as (v, col, _):
        await lee(v, col, S - 5, fin, tramos("*", (1800, "sin dns")), 10, pg._Pool(base))
        await d.escribe(pg._Pool(base), None, col)
    p, _, _ = await pg._pregunta(base, tmp_path)
    assert p.condiciones[0].veredicto == "no", p.derivados
    assert [suyo <= h.s <= suyo + 15 and len(h.series) == 6 for h in p.derivados["nuestro"]] == [True], p.derivados
    assert bool(p.derivados.get("linea")) == (corte is not None)


async def test_los_motivos_de_un_hueco_en_orden_y_ninguno_de_antes():
    """25 s de respuesta rota y luego 502; al volver no queda nada, y el hueco siguiente empieza sin motivo."""
    async with banco(S) as (v, col, _):
        k = ("binance_usdm", "BTC", S)
        await lee(v, col, S, S + 5, tramos("*"))
        await lee(v, col, S + 5, S + 60, lambda ve, a, t: "rota" if t < S + 30 else "502")
        hasta, prueba, motivo = col.huecos[k]
        assert (hasta, prueba) == (S + 57.5, "source_failure") and "desde hace 58 s (HTTPStatusError: Server error '502" in motivo
        assert [(s, m.split(":")[0]) for s, m in col.motivos[k]] == [(25.0, "Rota"), (32.5, "HTTPStatusError")]
        await lee(v, col, S + 60, S + 65, tramos("*"))
        assert [(s, m.split(":")[0]) for s, m in col.motivos[k]] == [(25.0, "Rota"), (35.0, "HTTPStatusError")]
        s = col.series[k[:2]]
        assert (s.motivo, s.motivos, s.contado, s.hueco_desde) == ("", [], None, None)
        await lee(v, col, S + 600, S + 605, tramos("*"))
        assert col.motivos[("binance_usdm", "BTC", S + 60)] == [[540.0, rv.SIN_PEDIR]]
        assert col.huecos[("binance_usdm", "BTC", S + 60)][2].endswith("(sin motivo)")


@pytest.mark.parametrize("rato,espera", [(14.999, [[14.999, "x"]]), (15.0, [[15.0, "x"]]), (15.5, [[0.5, rv.SIN_PEDIR], [15.0, "x"]])])
def test_un_motivo_explica_como_mucho_un_paso(rato, espera):
    col = d.Colector(None, 0.0)
    s = col.series[("bybit_linear", "BTC")]
    col._anota(s, rato, "x")
    assert [[round(q, 3), m] for q, m in s.motivos] == espera and d.Trimestrales.paso_s == 71.0
    col._declara(s, 0.0, rato + 16.0, "")  # y despues de el, otro paso
    assert col.motivos[("bybit_linear", "BTC", 0.0)][-2:] == [[round(min(rato, 15.0) + 15.0, 3), "x"], [1.0, rv.SIN_PEDIR]]


def test_los_motivos_que_no_caben_se_juntan_hacia_lo_nuestro():
    cinco, lento, dns = "HTTPStatusError: Server error '502 x", "ReadTimeout: ", "ConnectError: gaierror"
    for ultimo, queda in ((lento, lento), (dns, dns), ("Rota: x", "Rota: x"), ("frena 60 s", "frena 60 s")):
        m: list = []
        for i in range(rv.MOTIVOS_TOPE):
            rv.suma_motivo("binance_usdm", m, 1, cinco if i % 2 else lento)
        for otro in (ultimo, cinco, lento):
            rv.suma_motivo("binance_usdm", m, 2, otro)
        assert len(m) == rv.MOTIVOS_TOPE and m[-1][0] == 7
        assert rv.culpa("binance_usdm", m[-1][1]) == rv.culpa("binance_usdm", queda)


@pytest.mark.parametrize("que", ["403", "418", "429", "ret 10006", "ret 10018"])
async def test_un_veto_frena_a_su_venue_y_solo_al_suyo(que):
    async with banco(S) as (v, col, tri):
        await lee(v, col, S, S + 5, lambda ve, a, t: que if ve == "bybit_linear" else "ok")
        assert col.frena == {"binance_usdm": 0.0, "bybit_linear": S + 60} and tri.frenado("bybit_inverse", S + 59)
        n = len(v.pedidas)
        await lee(v, col, S + 5, S + 6, tramos("*"))
        assert len(v.pedidas) == n + 6 and all(r.startswith("/fapi") for r, _ in v.pedidas[n:])
        assert rv.culpa("bybit_linear", col.series[("bybit_linear", "ETH")].motivo) == rv.FRENO
        await lee(v, col, S + 60, S + 61, tramos("*"))
        assert col.series[("bybit_linear", "ETH")].muestra is not None


async def test_la_fila_se_alarga_con_sus_motivos_y_una_escritura_tardia_no_los_pisa(base):
    from app.datos import data_gap as dg
    t = B - timedelta(hours=1)

    async def dice(hasta, motivos, prueba="source_failure"):
        await dg.declara_hueco_derivados(base, "bybit_linear", "BTC", prueba, t, t + timedelta(seconds=hasta), "m", motivos=motivos)
        f = await base.fetchrow("SELECT extract(epoch FROM end_ts - start_ts)::int AS s, recovery_metadata FROM data_gap "
                                "WHERE feed = 'derivados' AND evidence_type = $1", prueba)
        return f["s"], json.loads(f["recovery_metadata"])
    fijo = {"method": "derivados_sin_muestra", "tabla": "derivados_vivo"}
    assert await dice(30, [[30.0, "a"]]) == (30, fijo | {"motivos": [[30.0, "a"]]})
    assert await dice(60, [[30.0, "a"], [30.0, "b"]]) == (60, fijo | {"motivos": [[30.0, "a"], [30.0, "b"]]})
    assert await dice(40, [[40.0, "a"]]) == (60, fijo | {"motivos": [[30.0, "a"], [30.0, "b"]]})
    assert await dice(60, [[30.0, "a"], [30.0, "b"]]) == (60, fijo | {"motivos": [[30.0, "a"], [30.0, "b"]]})
    assert await dice(60, None, "collector_outage") == (60, fijo)


async def _siembra(conn, venue, symbol, desde, hasta):
    await conn.execute("INSERT INTO derivados_vivo(ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice) SELECT t, t, $1, $2, 1, 1, 1, 1 "
                       "FROM generate_series($3::timestamptz, $4, interval '1 minute') t", venue, symbol, desde, hasta)


@pytest.mark.parametrize("nuevo,perpetuo,veredicto", [("ok", "ok", "si"), ("rota", "ok", "si"), ("502", "ok", "si"), ("rota", "rota", "no"),
                                                      ("ok", "ret 10018", "no")])
async def test_el_relevo_del_25_12_minuto_a_minuto(base, tmp_path, nuevo, perpetuo, veredicto):
    """De 07:30Z a 09:00Z del primer relevo trimestral con esta captura. A las 08:00Z vencen los vigentes y el venue lista los
    nuevos; `nuevo` es lo que contesta de ellos hasta las 08:12Z, y `perpetuo`, Bybit BTC durante 200 s a las 08:20Z."""
    abre, cierra = VENCE - timedelta(minutes=30), VENCE + timedelta(hours=1)
    viejos = [(BI, "BTCUSDT_261225"), ("bybit_linear", "BTCUSDT-25DEC26"), ("bybit_inverse", "BTCUSDZ26")]
    siguen = [(BI, "BTCUSDT_270326"), ("bybit_linear", "BTCUSDT-26MAR27"), ("bybit_inverse", "BTCUSDH27")]
    nacen = [(BI, "BTCUSDT_270625"), ("bybit_linear", "BTCUSDT-25JUN27"), ("bybit_inverse", "BTCUSDM27")]
    await base.execute("DELETE FROM derivados_vivo WHERE ts >= $1 AND ts < $2", abre, cierra)
    for k in viejos + siguen:
        await _siembra(base, *k, A - timedelta(seconds=29), abre - timedelta(seconds=29))
    pool, ini, fin = pg._Pool(base), VENCE.timestamp(), cierra.timestamp()
    async with banco(abre.timestamp(), VENCEN) as (v, col, tri):
        def trata(ruta, simbolo):
            t = v.ahora - ini
            if simbolo in {s for _, s in nacen} and t < 720:
                return contesta(nuevo)
            return contesta(perpetuo) if simbolo == "BTCUSDT" and ruta.startswith("/v5") and 1200 <= t < 1400 else None
        v.trata, v.ahora = trata, abre.timestamp()
        while v.ahora < fin:
            if v.ahora == ini:
                v.binance = [b("BTCUSDT_270326", V2), b("BTCUSDT_270625", V3, "NEXT_QUARTER")]
                v.bybit = {"linear": [y("BTCUSDT-26MAR27", V2), y("BTCUSDT-25JUN27", V3)],
                           "inverse": [y(s, f, "InverseFutures", "BTC") for s, f in (("BTCUSDH27", V2), ("BTCUSDM27", V3))]}
            for venue in d.VENUES:
                await col.sondea(venue, reloj=lambda: v.ahora)
            col.corte(v.ahora + 2.5)
            if v.ahora % 60 == 30:
                await tri.vuelta(lambda: v.ahora)
                await d.escribe(pool, None, col)
                await d.guarda_trimestrales(pool, None, tri)
            v.ahora += 10
        await d.escribe(pool, None, col)
        assert set(tri.series) == {*siguen, *nacen}
    for k in siguen + nacen:
        await _siembra(base, *k, cierra, B)
    assert await base.fetchval("SELECT max(ts) FROM derivados_vivo WHERE symbol = ANY($1)", [s for _, s in viejos]) < VENCE
    dichos = await base.fetchval("SELECT count(*) FROM data_gap WHERE feed = 'derivados' AND symbol = ANY($1)", [s for _, s in nacen])
    veto = perpetuo == "ret 10018"  # frena la casa entera: tambien sus trimestrales
    assert (veto or dichos == (0 if nuevo == "ok" else 3)) and VENCEN[0] == V1
    p, _, _ = await pg._pregunta(base, tmp_path)
    assert p.condiciones[0].veredicto == veredicto, p.derivados
    if veredicto == "si":
        assert p.derivados == {}
    else:
        assert len(p.derivados["nuestro"]) == 1 or veto
        assert [200 <= h.s <= 270 for h in p.derivados["nuestro"] if "bybit_linear BTC" in h.series] == [True]

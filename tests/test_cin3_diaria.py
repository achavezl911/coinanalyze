"""CIN-3 · la corrida diaria que repone los minutos cortos de la cinta con el fichero publico de su dia, contra Postgres de verdad y con un
servidor local que publica los seis formatos (bolsas_falsas). Nada sale de 127.0.0.1."""
from __future__ import annotations

import asyncio
import io
import json
import subprocess
import sys
import tracemalloc
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
from bolsas_falsas import FICHERO, Una, sirve
from cin1r_mundo import bd, deshaz, dsn, foto, mundo  # noqa: F401 -- fixtures
from cin3_mundo import (
    ACTIVOS,
    AHORA,
    AYER,
    DI,
    HOY,
    corre,
    corte,
    cortos,
    en_otro_proceso,
    hueco,
    lanza,
    monta,
    prepara,
    valores,
)
from test_orderflow_repone_pg import MIN, R

DIA_MS = 86_400_000


async def como_entero(bd, monkeypatch, tmp_path, venues, dias=(AYER,)):  # noqa: F811
    """Los valores de haberlo oido todo."""
    with sirve(monkeypatch) as b:
        for v in venues:
            for d in dias:
                await monta(bd, b, v, d)
    x = await valores(bd)
    await bd.execute("TRUNCATE orderflow_celda, orderflow_cobertura, orderflow_grande, data_gap")
    return x


def ficheros(b) -> list[str]:
    return [p for p in b.pedidos if not p.endswith(".CHECKSUM")]


# ------------------------------------------------------------------------------------------- lo que repone
@pytest.mark.parametrize("v", FICHERO)
async def test_un_corte_de_tres_minutos_y_un_salto_quedan_como_si_se_hubieran_oido(mundo, tmp_path, monkeypatch, v):  # noqa: F811
    copias = prepara(monkeypatch, tmp_path, (v,))
    entero = await como_entero(mundo, monkeypatch, tmp_path, [v])
    salto = AYER + timedelta(hours=1, minutes=20)
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER), callado={salto: 1})
        antes = await foto(mundo)
        ensayo, dicho = await corre(mundo, escribe=False)                       # --seco: lo dice y no toca nada
        assert await foto(mundo) == antes and not list(copias.iterdir())
        assert sum(s["minutos"] for s in ensayo["venues"][v]["sin_reponer"]) == 4 * 3, dicho
        latido, texto = await corre(mundo)
        c = latido["venues"][v]
        assert (c["cortos"], c["repuestos"], c["sin_reponer"]) == (3, 12, []), texto
        # de los tres del corte faltaban 37, 60 y 60 s; del salto, lo que dijo el juicio: su cuarta operacion es la del segundo 45
        assert c["segundos"] == 3 * (37 + 60 + 60 + 15), texto
        assert latido["repuestos_por_dia"] == {"2026-12-23": {v: [12, c["segundos"]]}}
        x = await valores(mundo)
        assert x["celda"] == entero["celda"] and x["cobertura"] == entero["cobertura"] and not await cortos(mundo)
        assert {h[4] for h in x["hueco"]} == {"recovered"}
        # sigue diciendo que se repuso, y de donde
        fuentes = {f[0] for f in await mundo.fetch("SELECT recovery_metadata->'repone'->>'fuente' FROM data_gap")}
        assert fuentes == {next(p for p in DI.permitidas() if p.startswith({"binance_spot": R.DOC_SPOT, "binance_usdm": R.DOC_USDM}.get(v, R.DOC[v])))}
        # la segunda no escribe ni una fila, ni vuelve a bajar nada
        await mundo.execute("SELECT pg_stat_force_next_flush()")
        n, pedidas, puesto = len(b.pedidos), await escritas(mundo), await foto(mundo)
        latido, texto = await corre(mundo)
        assert await foto(mundo) == puesto and len(b.pedidos) == n and latido["venues"][v]["repuestos"] == 0
        assert await escritas(mundo) == pedidas, texto
    await deshaz(mundo, copias)                                                # --deshace: los mismos bytes
    assert await foto(mundo) == antes
    assert DI.repuestos_por_dia(copias, {"2026-12-23"}) == {}                  # y lo deshecho deja de contarse


async def escritas(bd) -> int:  # noqa: F811
    await bd.execute("SELECT pg_stat_force_next_flush()")
    await bd.execute("SELECT pg_stat_clear_snapshot()")
    return await bd.fetchval("SELECT sum(n_tup_ins + n_tup_upd + n_tup_del) FROM pg_stat_user_tables")


async def test_una_hora_entera(mundo, tmp_path, monkeypatch):  # noqa: F811
    v = "bybit_linear"
    prepara(monkeypatch, tmp_path, (v,))
    entero = None
    for sin in ((), [AYER + timedelta(hours=1, minutes=i) for i in range(60)]):
        await mundo.execute("TRUNCATE orderflow_celda, orderflow_cobertura, orderflow_grande, data_gap")
        with sirve(monkeypatch) as b:
            await monta(mundo, b, v, AYER, sin=list(sin), minutos=100)
            if entero is None:
                entero = await valores(mundo)
                continue
            latido, texto = await corre(mundo)
    assert latido["venues"][v]["repuestos"] == 180, texto
    x = await valores(mundo)
    assert (x["celda"], x["cobertura"]) == (entero["celda"], entero["cobertura"])


@pytest.mark.parametrize("v", ["binance_usdm", "bybit_spot", "okx_swap"])
async def test_un_dia_sin_su_fichero_se_hace_al_siguiente(mundo, tmp_path, monkeypatch, v):  # noqa: F811
    prepara(monkeypatch, tmp_path, (v,))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER), publica=False)
        antes = await foto(mundo)
        latido, texto = await corre(mundo)
        assert await foto(mundo) == antes and latido["venues"][v]["repuestos"] == 0, texto
        assert {(s["minutos"], s["motivo"]) for s in latido["venues"][v]["sin_reponer"]} == {(3, DI.SIN_SALIR)}
        assert len(latido["sin_fichero"]) == 3 and not latido["paro"]
    await mundo.execute("TRUNCATE orderflow_celda, orderflow_cobertura, orderflow_grande, data_gap")
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
        latido, texto = await corre(mundo, ahora=AHORA + timedelta(days=1))
        assert latido["venues"][v]["repuestos"] == 9 and not await cortos(mundo), texto
        assert {x[-10:] for x in latido["sin_fichero"]} == {"2026-12-24"}                         # el de hoy, que aun no ha salido


@pytest.mark.parametrize("v", FICHERO)
async def test_un_fichero_a_medias_o_que_trae_menos_no_toca_nada(mundo, tmp_path, monkeypatch, v):  # noqa: F811
    """Cortado: no vale entero. Con menos de lo que se oyo en un minuto: ese no se toca y, en Bybit, que no numera, ninguno."""
    prepara(monkeypatch, tmp_path, (v,))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
        antes = await foto(mundo)
        b.cortados.add("2026-12-23")
        latido, texto = await corre(mundo)
        assert await foto(mundo) == antes and latido["venues"][v]["repuestos"] == 0, texto
        assert all("no vale" in s["motivo"] for s in latido["venues"][v]["sin_reponer"]) and len(latido["venues"][v]["sin_reponer"]) == 3
        b.cortados.clear()
        b.hechos.clear()
        mal = AYER + timedelta(hours=1, minutes=25)
        b.ops[v, "ETH"].remove(next(x for x in b.ops[v, "ETH"] if x.ts >= mal))
        latido, texto = await corre(mundo)
        quedan = {(s["activo"], s["minutos"]) for s in latido["venues"][v]["sin_reponer"]}
        assert quedan == ({("ETH", 3)} if v.startswith("bybit") else set()), texto
        assert await mundo.fetchval("SELECT count(*) FROM orderflow_cobertura WHERE symbol = 'ETH' AND ts = $1 AND segundos = 60", mal) == 1
        assert ("no prueba que este entero" in latido["venues"][v]["sin_reponer"][0]["motivo"]) if v.startswith("bybit") else quedan == set()


@pytest.mark.parametrize("v", ["bybit_linear", "bybit_spot"])
async def test_un_fichero_de_bybit_rechazado_no_se_usa_al_dia_siguiente(mundo, tmp_path, monkeypatch, v):  # noqa: F811
    """Perdio una operacion que se oyo (01:25) y otra de dentro del corte (01:11): ni hoy ni manana; el dia que sale corregido, si."""
    prepara(monkeypatch, tmp_path, (v,))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
        buenas = {a: list(b.ops[v, a]) for a in ACTIVOS}
        for a in ACTIVOS:
            for m in (25, 11):
                b.ops[v, a].remove(next(x for x in b.ops[v, a] if x.ts >= AYER + m * MIN + timedelta(hours=1)))
        antes = await foto(mundo)
        for dia in range(2):
            latido, _ = await corre(mundo, ahora=AHORA + timedelta(days=dia))
            assert await foto(mundo) == antes, dia
            assert all("no trae todo lo que se oyo" in s["motivo"] for s in latido["venues"][v]["sin_reponer"] if s["dia"] == "2026-12-23")
            assert not [k for k in DI.lee("estado.json")["comparadas"] if k.endswith("2026-12-23")]
        for a in ACTIVOS:
            b.ops[v, a] = buenas[a]
        b.hechos.clear()
        latido, _ = await corre(mundo, ahora=AHORA + timedelta(days=2))
        assert latido["venues"][v]["repuestos"] == 9 and await cortos(mundo) == []


async def test_un_fichero_de_bybit_ya_comparado_se_prueba_otra_vez_para_reponer(mundo, tmp_path, monkeypatch):  # noqa: F811
    """Dado por comparado ayer y con minutos por reponer hoy: el que se baja hoy es otro, y a este le falta lo que se oyo."""
    v = "bybit_linear"
    prepara(monkeypatch, tmp_path, (v,))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
        DI.guarda("estado.json", {"comparadas": {f"{v}/{a}/2026-12-23": True for a in ACTIVOS}, "bordes": {}, "sin_fichero": []})
        for a in ACTIVOS:
            b.ops[v, a].remove(next(x for x in b.ops[v, a] if x.ts >= AYER + timedelta(hours=1, minutes=25)))
        antes = await foto(mundo)
        latido, _ = await corre(mundo)
        assert latido["venues"][v]["repuestos"] == 0 and await foto(mundo) == antes


async def test_un_dia_de_bybit_del_que_no_se_oyo_nada_no_tiene_con_que_probarse(mundo, tmp_path, monkeypatch):  # noqa: F811
    """El dia de antes cuadra, y no prueba nada del fichero de este."""
    v = "bybit_linear"
    prepara(monkeypatch, tmp_path, (v,))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER - timedelta(days=1))
        await monta(mundo, b, v, AYER)
        await mundo.execute("DELETE FROM orderflow_celda WHERE ts >= $1", AYER)
        await mundo.execute("DELETE FROM orderflow_grande WHERE ts >= $1", AYER)
        await mundo.execute("UPDATE orderflow_cobertura SET segundos = 0, operaciones = 0 WHERE ts >= $1", AYER)
        for a in ACTIVOS:
            await hueco(mundo, v, a, AYER, HOY)
        antes = await foto(mundo)
        latido, _ = await corre(mundo, desde=AYER - timedelta(days=1))
        assert latido["venues"][v]["repuestos"] == 0 and await foto(mundo) == antes
        assert {s["motivo"] for s in latido["venues"][v]["sin_reponer"]} == {DI.SIN_PRUEBA}


@pytest.mark.parametrize("codigo", [403, 418, 429])
async def test_un_veto_en_el_segundo_fichero_acaba_la_corrida(mundo, tmp_path, monkeypatch, codigo):  # noqa: F811
    prepara(monkeypatch, tmp_path, ("bybit_linear", "okx_swap"))
    with sirve(monkeypatch) as b:
        for v in ("bybit_linear", "okx_swap"):
            await monta(mundo, b, v, AYER, sin=corte(AYER))
        b.codigos["ETHUSDT2026-12-23"] = codigo
        latido, texto = await corre(mundo)
        assert len(b.pedidos) == 2 and f"HTTP {codigo}" in latido["paro"], texto                 # ni uno mas, a ninguna bolsa
        assert latido["venues"]["bybit_linear"]["repuestos"] == 3 and latido["quedan"][0] == "bybit_linear/ETH/2026-12-23" and len(latido["quedan"]) == 5
        assert f"PARO: public.bybit.com contesto HTTP {codigo}" in DI.linea(latido)
        assert {x[1] for x in await cortos(mundo) if x[0] == "bybit_linear"} == {"ETH", "SOL"}
        b.codigos.clear()
        latido, texto = await corre(mundo)                                                       # la siguiente acaba el trabajo
        assert not latido["paro"] and not await cortos(mundo), texto


async def test_solo_ficheros_y_ninguno_mas_ni_por_un_desvio(mundo, tmp_path, monkeypatch):  # noqa: F811
    """Las seis bolsas, con cortes, saltos y numeros que no siguen: lo que se pide es siempre un fichero publico."""
    prepara(monkeypatch, tmp_path)
    pedidas: list[str] = []
    with sirve(monkeypatch) as b:
        for v in FICHERO:
            await monta(mundo, b, v, AYER, sin=corte(AYER), callado={AYER + timedelta(hours=1, minutes=20): 1})
        abre = R.urllib.request.urlopen

        def mira(peticion, *a, **k):
            pedidas.append(peticion.full_url)
            return abre(peticion, *a, **k)

        monkeypatch.setattr(R.urllib.request, "urlopen", mira)
        latido, texto = await corre(mundo)
    assert {u.split("/")[2] for u in pedidas} == {"data.binance.vision", "public.bybit.com", "static.okx.com"} and len(b.pedidos) == len(pedidas)
    assert sum(x["repuestos"] for x in latido["venues"].values()) == 6 * 12 and not await cortos(mundo), texto
    red, n = DI.Ficheros(), len(pedidas)
    for url in (*R.URL_BINANCE.values(), *R.URL_VELA.values(), R.URL_BITGET, R.URL_DERIBIT_HIST, R.URL_COINBASE, "https://public.bybit.com/otra/x",
                "https://data.binance.vision.otro.com/data/spot/daily/aggTrades/x"):
        with pytest.raises(R.Pendiente, match="no le pide nada a ninguna"):
            red.json(url, {})
        with pytest.raises(R.Pendiente):
            red.baja(url, io.BytesIO())
    assert len(pedidas) == n and red.peticiones == 0
    desvia = DI._SinDesvio().redirect_request
    with pytest.raises(urllib.error.HTTPError, match="fuera de los ficheros"):
        desvia(R.urllib.request.Request(pedidas[0]), None, 302, "", {}, "https://api.bybit.com/v5/market/kline")
    assert desvia(R.urllib.request.Request(pedidas[0]), None, 302, "", {}, pedidas[1]).full_url == pedidas[1]


async def test_una_bajada_cada_vez_con_su_pausa_y_su_tiempo(mundo, tmp_path, monkeypatch):  # noqa: F811
    prepara(monkeypatch, tmp_path, ("binance_usdm",))
    reloj, acaba, empieza = [1000.0], [], []
    with sirve(monkeypatch) as b:
        await monta(mundo, b, "binance_usdm", AYER, sin=corte(AYER))
        abre, baja = R.urllib.request.urlopen, R.Red._baja
        monkeypatch.setattr(DI, "PAUSA_S", 5.0)
        # el suyo y no el del proceso: con el de todos parado, el bucle de asyncio no despierta
        monkeypatch.setattr(DI, "time", SimpleNamespace(monotonic=lambda: reloj[0], sleep=lambda s: reloj.__setitem__(0, reloj[0] + s)))

        def lenta(self, *a):                                              # cada bajada dura 7 s
            r = baja(self, *a)
            reloj[0] += 7
            acaba.append(reloj[0])
            return r

        def pide(*a, **k):
            empieza.append(reloj[0])
            return abre(*a, **k)

        monkeypatch.setattr(R.Red, "_baja", lenta)
        monkeypatch.setattr(R.urllib.request, "urlopen", pide)
        red = DI.Ficheros(limite_s=40)
        latido, _ = await corre(mundo, red=red)
    assert len(empieza) >= 4 and all(x - max([y for y in acaba if y <= x], default=0) >= 5 for x in empieza)
    assert latido["paro"] == "se acabo el tiempo de la corrida" and latido["quedan"] and latido["venues"]["binance_usdm"]["repuestos"] == 3
    assert empieza[-1] <= 1040 + 5


# ------------------------------------------------------------------------------------------- los bordes
async def test_ni_un_minuto_de_antes_de_encenderla(mundo, tmp_path, monkeypatch):  # noqa: F811
    """El borde exacto: se enciende a mitad de un corte; el minuto de antes se queda y el de la hora justa se repone. Y el dia de OKX, que empieza
    la vispera a las 16:00Z, solo desde ahi."""
    prepara(monkeypatch, tmp_path, ("bybit_spot", "okx_spot"))
    sin = corte(AYER)
    with sirve(monkeypatch) as b:
        for v in ("bybit_spot", "okx_spot"):
            await monta(mundo, b, v, AYER, sin=sin)
            await monta(mundo, b, v, AYER - timedelta(days=1), sin=corte(AYER - timedelta(days=1)))
        latido, texto = await corre(mundo, desde=sin[1])
        quedan = await cortos(mundo)
        assert {x[2] for x in quedan} == {sin[0], *corte(AYER - timedelta(days=1))} and len(quedan) == 2 * 3 * 4, texto
        assert not any("2026-12-22" in p for p in ficheros(b) if "bybit" in p)
    assert [u for u in DI.unidades(AHORA, None) if u[1] == "okx_spot"][0][0].isoformat() == "2026-12-21"
    # el dia de OKX se cierra a las 16:00Z del suyo, y cada bolsa mira tres
    for ahora, ultimo in ((AHORA, "2026-12-23"), (HOY + timedelta(hours=15, minutes=59, seconds=59), "2026-12-23"), (HOY + timedelta(hours=16), "2026-12-24")):
        assert max(str(u[0]) for u in DI.unidades(ahora, None) if u[1] == "okx_spot") == ultimo
    assert len(DI.unidades(AHORA, None)) == 2 * 3 * 3 and DI.unidades(AHORA, HOY) == []


async def test_una_hora_podada_no_se_toca(mundo, tmp_path, monkeypatch):  # noqa: F811
    prepara(monkeypatch, tmp_path, ("bybit_spot",))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, "bybit_spot", AYER, sin=corte(AYER))
        antes = await foto(mundo)

        async def podada(*_):
            return True

        monkeypatch.setattr(DI.OP, "hora_podada", podada)
        latido, _ = await corre(mundo)
    assert await foto(mundo) == antes and latido["venues"]["bybit_spot"]["repuestos"] == 0


async def test_el_primer_minuto_y_el_ultimo_del_dia(mundo, tmp_path, monkeypatch):  # noqa: F811
    """Cortado en las 00:00 y en las 23:59: Binance los prueba con los ficheros de los dias de al lado, que siguen la cuenta. El ultimo, cuando
    sale el del dia siguiente."""
    v = "binance_usdm"
    prepara(monkeypatch, tmp_path, (v,))
    dias = [AYER + timedelta(days=i) for i in (-1, 0, 1)]
    with sirve(monkeypatch) as b:
        suyas = b._del_dia

        def seguidas(v, activo, dia):                              # la numeracion de verdad sigue de un dia a otro
            return [(10**6 + (dia - dias[0]).days * len(x) + n, op) for x in [suyas(v, activo, dia)] for n, (_, op) in enumerate(x)]

        b._del_dia = seguidas
        for d in dias:
            await monta(mundo, b, v, d, activos=["BTC"])
        for a in ("ETH", "SOL"):
            for d in dias:
                await monta(mundo, b, v, d, activos=[a])
        entero = await valores(mundo)
        for m in (AYER, AYER + timedelta(days=1) - MIN):
            await mundo.execute("DELETE FROM orderflow_celda WHERE ts = $1 AND symbol = 'BTC'", m)
            await mundo.execute("UPDATE orderflow_cobertura SET segundos = 0, operaciones = 0 WHERE ts = $1 AND symbol = 'BTC'", m)
        monkeypatch.setitem(b.codigos, "2026-12-24", 404)
        latido, texto = await corre(mundo)
        assert [(x[1], x[2]) for x in await cortos(mundo)] == [("BTC", AYER + timedelta(days=1) - MIN)], texto
        assert "2026-12-24 no se pudo leer" in latido["venues"][v]["sin_reponer"][0]["motivo"], latido
        b.codigos.clear()
        latido, texto = await corre(mundo, ahora=AHORA + timedelta(days=1))
        assert not await cortos(mundo), texto
        assert (await valores(mundo))["celda"] == entero["celda"]


# ------------------------------------------------------------------------------------------- las muertes y las otras ordenes
async def espera_sola(bd) -> None:  # noqa: F811
    for _ in range(200):
        if not await bd.fetchval("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid <> pg_backend_pid() AND database = "
                                 "(SELECT oid FROM pg_database WHERE datname = current_database())"):
            return
        await asyncio.sleep(.05)


@pytest.mark.parametrize(("punto", "hechos"), [("copia:baja", 0), ("copia:repone", 0), ("entre:2", 2), ("dentro:1", 1)])
async def test_muerta_en_cualquier_punto_la_siguiente_acaba(mundo, dsn, tmp_path, monkeypatch, punto, hechos):  # noqa: F811
    v = "bybit_linear"
    copias = prepara(monkeypatch, tmp_path, (v,))
    entero = await como_entero(mundo, monkeypatch, tmp_path, [v])
    (tmp_path / "cinta/encendida.json").write_text(json.dumps({"desde": AYER.isoformat(), "ts": AYER.isoformat()}))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER), callado={AYER + timedelta(hours=1, minutes=20): 1})
        antes = await foto(mundo)
        rc, texto = await en_otro_proceso(dsn, b.puerto, tmp_path, [v], muere=punto)
        assert rc == -9, texto
        await espera_sola(mundo)
        # coherente: cada minuto esta como antes o como entero, celdas y cobertura a la vez
        x = await valores(mundo)
        repuestos = await mundo.fetchval("SELECT count(*) FROM orderflow_cobertura WHERE segundos = 60 AND ts = ANY($1::timestamptz[])", [
            *corte(AYER), AYER + timedelta(hours=1, minutes=20)])
        assert repuestos == hechos + (3 if punto == "copia:baja" else 2)       # los que callaban siguen en 60 hasta que se bajan
        completas = {c[:3] for c in entero["cobertura"]} & {c[:3] for c in x["cobertura"] if c[3] == 60 and c in entero["cobertura"]}
        assert [c for c in x["celda"] if c[:3] in completas] == [c for c in entero["celda"] if c[:3] in completas]
        assert not (tmp_path / "cinta/latido.json").exists()
        rc, texto = await en_otro_proceso(dsn, b.puerto, tmp_path, [v])
        assert rc == 0 and texto.count("\n") == 1 and texto.startswith("cinta-diaria: "), texto
        x = await valores(mundo)
        assert (x["celda"], x["cobertura"]) == (entero["celda"], entero["cobertura"])
        assert json.loads((tmp_path / "cinta/latido.json").read_text())["repuestos_por_dia"] == {"2026-12-23": {v: [12, 3 * (37 + 60 + 60 + 15)]}}
    for ruta in sorted(copias.glob("*.jsonl.gz"), reverse=True):               # deshacerlo todo, tambien lo de la que murio
        await R.deshace(mundo, ruta, escribe=True, log=lambda _: None)
    assert await foto(mundo) == antes


async def test_un_minuto_apuntado_y_sin_confirmar_cuenta_una_vez(mundo, tmp_path, monkeypatch):  # noqa: F811
    v = "bybit_linear"
    prepara(monkeypatch, tmp_path, (v,))

    class Muere(BaseException):
        pass

    apunta = R.Copia.apunta

    def muere(self, activo, m, *a, **k):
        apunta(self, activo, m, *a, **k)
        if m == corte(AYER)[1]:
            raise Muere

    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
        with monkeypatch.context() as p, pytest.raises(Muere):
            p.setattr(R.Copia, "apunta", muere)
            await corre(mundo)
        latido, _ = await corre(mundo)
    assert latido["repuestos_por_dia"] == {"2026-12-23": {v: [9, 3 * (37 + 60 + 60)]}} and await cortos(mundo) == []


@pytest.mark.parametrize("otra", ["diaria", "repone-cinta", "bordes-cinta"])
async def test_una_orden_cada_vez(mundo, dsn, tmp_path, monkeypatch, otra):  # noqa: F811
    """La corrida en marcha, parada en su primera bajada: la segunda, sea otra diaria o el operador, dice quien esta y se va sin tocar nada. Y al
    reves, con el operador en marcha."""
    v = "bybit_linear"
    prepara(monkeypatch, tmp_path, (v,))
    (tmp_path / "cinta/encendida.json").write_text(json.dumps({"desde": AYER.isoformat(), "ts": AYER.isoformat()}))
    for primera, segunda in (("diaria", otra), (otra, "diaria")):
        for x in ("pidiendo", "sigue", "cinta/estado.json"):
            (tmp_path / x).unlink(missing_ok=True)
        await mundo.execute("TRUNCATE orderflow_celda, orderflow_cobertura, orderflow_grande, data_gap")
        with sirve(monkeypatch) as b:
            await monta(mundo, b, v, AYER, sin=corte(AYER))
            antes = await foto(mundo)
            p = await lanza(dsn, b.puerto, tmp_path, [v], muere="esperando", que=primera)
            while not (tmp_path / "pidiendo").exists():
                assert p.returncode is None, (await p.communicate())[0].decode()
                await asyncio.sleep(.02)
            n = len(b.pedidos)
            rc, texto = await en_otro_proceso(dsn, b.puerto, tmp_path, [v], que=segunda)
            assert rc == (0 if segunda == "diaria" else 1), texto
            quien = "cinta-diaria" if primera == "diaria" else primera
            assert f"hay otra orden de la cinta en marcha ({quien}, desde las 20" in texto and texto.count("\n") == 1
            assert await foto(mundo) == antes and len(b.pedidos) == n
            (tmp_path / "sigue").touch()
            await p.communicate()
            assert p.returncode in (0, 1)


async def test_un_despliegue_en_medio(mundo, dsn, tmp_path, monkeypatch):  # noqa: F811
    """systemctl stop: SIGTERM. Se va enseguida, suelta el cerrojo y la siguiente lo hace todo."""
    v = "bybit_linear"
    prepara(monkeypatch, tmp_path, (v,))
    (tmp_path / "cinta/encendida.json").write_text(json.dumps({"desde": AYER.isoformat(), "ts": AYER.isoformat()}))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
        antes = await foto(mundo)
        p = await lanza(dsn, b.puerto, tmp_path, [v], muere="esperando")
        while not (tmp_path / "pidiendo").exists():
            assert p.returncode is None, (await p.communicate())[0].decode()
            await asyncio.sleep(.02)
        p.terminate()
        await asyncio.wait_for(p.communicate(), 5)
        assert p.returncode == -15 and await foto(mundo) == antes
        rc, texto = await en_otro_proceso(dsn, b.puerto, tmp_path, [v])
        assert rc == 0 and not await cortos(mundo), texto


async def test_la_base_se_reinicia_a_media_corrida(mundo, dsn, tmp_path, monkeypatch, capsys):  # noqa: F811
    v = "bybit_linear"
    prepara(monkeypatch, tmp_path, (v,))
    (tmp_path / "cinta/encendida.json").write_text(json.dumps({"desde": AYER.isoformat(), "ts": AYER.isoformat()}))
    escribe, n = R._escribe_minuto, [0]

    async def se_corta(db, *a, **k):
        n[0] += 1
        if n[0] == 3:
            otra = await asyncpg.connect(dsn)                  # esta corre en otro bucle: la de la prueba no vale aqui
            await otra.fetchval("SELECT pg_terminate_backend($1)", db.get_server_pid())
            await otra.close()
        return await escribe(db, *a, **k)

    corre_ = DI._corre
    monkeypatch.setattr(DI, "_corre", lambda *a, **k: corre_(*a, **k, ahora=AHORA))
    monkeypatch.setattr(sys, "argv", ["x", "--dsn", dsn])
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
        monkeypatch.setattr(R, "_escribe_minuto", se_corta)
        assert await asyncio.to_thread(DI.main) == 1
        dicho = capsys.readouterr().out
        assert dicho.startswith("cinta-diaria: NO ACABO (") and dicho.count("\n") == 1 and "Traceback" in (tmp_path / "cinta/detalle.log").read_text()
        assert not (tmp_path / "cinta/latido.json").exists() and len(await cortos(mundo)) == 7
        monkeypatch.setattr(R, "_escribe_minuto", escribe)
        assert await asyncio.to_thread(DI.main) == 0 and not await cortos(mundo)


# ------------------------------------------------------------------------------------------- el interruptor y lo que se ve
async def test_apagada_no_hace_nada_y_encendida_no_mueve_su_fecha(mundo, dsn, tmp_path, monkeypatch, capsys):  # noqa: F811
    prepara(monkeypatch, tmp_path, ("bybit_linear",))

    def manda(*a):
        monkeypatch.setattr(sys, "argv", ["x", "--dsn", dsn, *a])
        rc = DI.main()
        return rc, capsys.readouterr().out

    with sirve(monkeypatch) as b:
        await monta(mundo, b, "bybit_linear", AYER, sin=corte(AYER))
        antes = await foto(mundo)
        assert await asyncio.to_thread(manda) == (0, "cinta-diaria: apagada, no se hace nada\n")
        assert b.pedidos == [] and await foto(mundo) == antes and list((tmp_path / "cinta").iterdir()) == []
        for roto in ("", "{}", "[]", '{"desde": 5}', '{"desde": "ayer"}'):                       # un interruptor que no se entiende es apagada
            (tmp_path / "cinta/encendida.json").write_text(roto)
            assert (await asyncio.to_thread(manda))[1] == "cinta-diaria: apagada, no se hace nada\n"
        corre_ = DI._corre
        monkeypatch.setattr(DI, "_corre", lambda *a, **k: corre_(*a, **k, ahora=AHORA))
        rc, dicho = await asyncio.to_thread(manda, "--seco")                                    # vale apagada, y no escribe
        assert rc == 0 and "apagada: se mira como si no lo estuviera" in dicho and "ensayo: se repondrian 3" in dicho
        assert await foto(mundo) == antes and sorted(x.name for x in (tmp_path / "cinta").iterdir()) == ["encendida.json"]
    (tmp_path / "cinta/encendida.json").unlink()
    assert manda("--marca-encendida")[1].startswith("encendida: toca desde ")
    puesto = (tmp_path / "cinta/encendida.json").read_text()
    hoy = datetime.now(UTC)
    assert DI.encendida() in (hoy.replace(hour=0, minute=0, second=0, microsecond=0), (hoy - timedelta(minutes=5)).replace(hour=0, minute=0, second=0, microsecond=0))
    manda("--marca-encendida")
    assert (tmp_path / "cinta/encendida.json").read_text() == puesto
    assert "aun no ha acabado ninguna corrida" in manda("--estado")[1]
    assert manda("--marca-apagada")[1] == "apagada: no hace nada\n" and DI.encendida() is None


async def test_los_atascados_y_lo_que_se_ve(mundo, tmp_path, monkeypatch, capsys):  # noqa: F811
    """Corto con su dia cerrado hace 72 h justas: atascado; un segundo menos, no. El de un fichero que no salio, tambien, y se dice."""
    v = "bybit_linear"
    prepara(monkeypatch, tmp_path, (v,))
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
        b.cortados.add("2026-12-23")
        latido, _ = await corre(mundo)
        assert latido["atascados"]["minutos"] == 0
        cierra = HOY + DI.ATASCO
        assert (await DI.atascados(mundo, AYER, cierra - timedelta(seconds=1), set()))["minutos"] == 0
        assert await DI.atascados(mundo, AYER, cierra, set()) == {"minutos": 9, "primero": "2026-12-23", "venues": {v: 9}, "sin_fichero": 0}
        x = await DI.atascados(mundo, AYER, cierra, {f"{v}/{a}/2026-12-23" for a in ACTIVOS[:2]})
        assert (x["minutos"], x["sin_fichero"]) == (9, 6)
        assert (await DI.atascados(mundo, HOY, cierra, set()))["minutos"] == 0                   # de antes de encenderla, no
        latido, _ = await corre(mundo, ahora=cierra + timedelta(hours=15))
        assert latido["atascados"]["minutos"] == 9
    monkeypatch.setattr(sys, "argv", ["x", "--estado"])
    DI.main()
    dicho = capsys.readouterr().out
    assert "72 h o mas): 9, desde el 2026-12-23" in dicho and "ninguno en los ultimos dias" in dicho


GUION = Path(__file__).resolve().parents[1] / "harness/checks/K138-la-cinta-de-cada-dia.sh"


async def test_k138(mundo, dsn, tmp_path, monkeypatch):  # noqa: F811
    v = "okx_swap"

    def juzga(ahora):
        r = subprocess.run(["bash", str(GUION)], capture_output=True, text=True, env={
            "PATH": "/usr/bin:/bin", "K138_SUJETO": "local", "K138_BASE": dsn, "K138_AHORA": ahora.isoformat(), "K138_PY": sys.executable,
            "K138_REPO": str(GUION.parents[2])})
        return r.returncode, r.stdout + r.stderr

    async def publica(ts, **cinta):
        await mundo.execute("DELETE FROM bot_estado WHERE clave = 'vigia'")
        await mundo.execute("INSERT INTO bot_estado (clave, ts, estado) VALUES ('vigia', $1, $2::jsonb)", ts, json.dumps(cinta))

    await mundo.execute("DELETE FROM bot_estado")
    assert (await asyncio.to_thread(juzga, AHORA))[0] == 2
    await publica(AHORA - timedelta(seconds=901), cinta={"encendida": None})
    assert (await asyncio.to_thread(juzga, AHORA))[0] == 2
    await publica(AHORA)
    assert "de un release que no mira" in (await asyncio.to_thread(juzga, AHORA))[1]
    await publica(AHORA, cinta=None)
    assert (await asyncio.to_thread(juzga, AHORA))[0] == 2
    await publica(AHORA - timedelta(seconds=900), cinta={"encendida": None})
    rc, dicho = await asyncio.to_thread(juzga, AHORA)
    assert rc == 0 and "apagada" in dicho
    on = {"encendida": AYER.isoformat(), "desde": AYER.isoformat()}
    for hace, rc_ in ((timedelta(hours=30), 0), (timedelta(hours=30, seconds=1), 1)):
        await publica(AHORA, cinta={**on, "ts": (AHORA - hace).isoformat()})
        assert (await asyncio.to_thread(juzga, AHORA))[0] == rc_
    with sirve(monkeypatch) as b:
        await monta(mundo, b, v, AYER, sin=corte(AYER))
    cierra = HOY - timedelta(hours=8) + DI.ATASCO                              # el dia de OKX acabo a las 16:00Z
    for ahora, sin_fichero, rc_ in ((cierra - timedelta(seconds=1), [], 0), (cierra, [], 1), (cierra, [f"{v}/{a}/2026-12-23" for a in ACTIVOS], 1)):
        await publica(ahora, cinta={**on, "ts": ahora.isoformat(), "sin_fichero": sin_fichero})
        rc, dicho = await asyncio.to_thread(juzga, ahora)
        assert rc == rc_, dicho
        como = "sin que su fichero saliera en los tres dias que se pide" if sin_fichero else "con su fichero publicado"
        assert (f"okx_swap BTC 2026-12-23: 3 minutos cortos {como}" in dicho) == bool(rc_)
    await mundo.execute("DELETE FROM bot_estado")


# ------------------------------------------------------------------------------------------- lo que no cambia
async def test_a_mano_todo_sigue_como_estaba(mundo, tmp_path, monkeypatch):  # noqa: F811
    """repone-cinta sin --lista ni ficheros: binance_spot sigue saliendo de su API y Bybit sigue pidiendo su vela."""
    with sirve(monkeypatch) as b:
        for v in ("binance_spot", "bybit_spot"):
            await monta(mundo, b, v, AYER, sin=corte(AYER))
        lineas: list[str] = []
        inf = await R.repone(mundo, R.Red(1), ["binance_spot", "bybit_spot"], AYER, HOY, contraste_n=5, escribe=True, ahora=AHORA, log=lineas.append)
        assert len(inf["minutos"]) == 18, "\n".join(lineas)
        assert {p.split("/")[1] for p in b.pedidos} == {"api.binance.com", "public.bybit.com", "api.bybit.com"}
    fuentes = {f[0] for f in await mundo.fetch("SELECT recovery_metadata->'repone'->>'fuente' FROM data_gap")}
    assert fuentes == {R.URL_BINANCE["binance_spot"], R.DOC["bybit_spot"]}
    assert not any("de la API" in x or "fichero diario" in x for x in lineas)


def test_el_fichero_de_bybit_no_se_escribe_descomprimido(monkeypatch, tmp_path):
    """La corrida lo lee dos veces del .gz: ni a memoria ni a un temporal."""
    v, a = "bybit_linear", "BTC"
    monkeypatch.setattr(R, "RESERVA", 0)
    monkeypatch.setattr(DI, "PAUSA_S", 0.0)
    monkeypatch.setattr(R.tempfile, "SpooledTemporaryFile", None)
    with sirve(monkeypatch) as b:
        b.pon(v, a, [Una(AYER + timedelta(milliseconds=1500 * i), 100000 + i % 7, 1, i % 2 == 0) for i in range(57_000)])
        red, ini = DI.Ficheros(), int(AYER.timestamp() * 1000)
        red.lineas(R.URL_BYBIT[v].format(i="BTCUSDT", d="2026-12-23"))           # ya bajado: el servidor falso es de este proceso y no cuenta
        tracemalloc.start()
        n = sum(not isinstance(x, R.Nota) for x in R.bybit(red, v, a, ini, ini + DIA_MS))
        pico = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        red.suelta()
    assert n == 57_002 and len(b.pedidos) == 1 and pico < 8e6

"""CAB-2 (N1) · coin-op repone-velas --certifica: los huecos de velas que la bolsa no tiene se cierran con el fichero que lo dice.

El agujero es el del 2026-10-27: las ordenes se cortan a mitad del minuto 2 y vuelven en el 30, con sus numeros seguidos; la vela del minuto
2 esta guardada, las dos filas de cada moneda dicen [00:02, 00:04) y por eso ni el archivado diario ni nadie las cerraba. K04 entero."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import zipfile
from datetime import date, timedelta

import asyncpg
import pytest
import test_vel1_velas as T
from repara_diario_siembra import esquema, otra
from test_vel1_velas import BTC, PAR, RET, UN_DIA, V, filas_de, siembra, todo, verdad, web, zip_de  # noqa: F401

from app.datos import data_gap
from app.ingest import PERSISTED_CADENCE_DETECTION_SOURCE, RESPONSE_CADENCE_DETECTION_SOURCE

MIN = timedelta(minutes=1)
D = date.min                                   # el dia del agujero: hace veinte
DOS = (RESPONSE_CADENCE_DETECTION_SOURCE, PERSISTED_CADENCE_DETECTION_SOURCE)


@pytest.fixture(autouse=True)
def _hoy():
    global D
    T.HOY = T.datetime.now(T.UTC).date()
    T.DIA = T.HOY - 5 * UN_DIA
    D = T.HOY - 20 * UN_DIA


@pytest.fixture
def k04(tmp_path):
    prodsql = tmp_path / "bin/prodsql"
    prodsql.parent.mkdir()
    prodsql.write_text('#!/bin/sh\nexec psql -X -q -At -v ON_ERROR_STOP=1 -d "$TEST_DATABASE_URL" -c "$1"\n')
    prodsql.chmod(0o755)

    def corre(nombre: str) -> tuple[int, str]:
        p = subprocess.run(["bash", str(V.RAIZ / "harness/checks/K04-huecos.sh")], capture_output=True, text=True, env={
            **os.environ, "K04_HARNESS": str(tmp_path), "PGOPTIONS": f"-c search_path={nombre},public -c timezone=UTC"})
        return p.returncode, p.stdout + p.stderr
    return corre


def cortado(dia, saltan: bool = False) -> list[str]:
    """Sin las ordenes de despues de la primera del minuto 2 hasta el 30; los numeros, seguidos (faltan las sueltas) o con su salto."""
    suyas, n = filas_de(dia), 28 * 2
    return suyas[:5] + [x if saltan else f"{int(x.split(',')[0]) - n},{x.split(',', 1)[1]}" for x in suyas[5 + n:]]


def publica(web, dia, sin=range(3, 30), callan=()) -> None:  # noqa: F811
    """El fichero de velas de un minuto de la bolsa: en las de `sin` no hubo ninguna operacion, y de las de `callan` no dice nada."""
    filas = ["open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore"]
    for m in (m for m in range(1440) if m not in callan):
        t = V._seg(dia) + m * 60
        v = None if m in sin else verdad(t, 60)
        filas.append(f"{t * 1000},1,1,1,1,{v[4] if v else 0},{t * 1000 + 59999},0,{v[6] if v else 0},0,0,0")
    b, nombre = io.BytesIO(), f"{PAR}-1m-{dia}"
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(f"{nombre}.csv", "\n".join(filas) + "\n")
    web.hay[f"{nombre}.zip"] = b.getvalue()
    web.hay[f"{nombre}.zip.CHECKSUM"] = f"{hashlib.sha256(b.getvalue()).hexdigest()}  {nombre}.zip\n".encode()


async def abre(c, a: int, b: int, fuentes=DOS, *, desde=None, intervalo: str = "1min") -> list[int]:
    paso = V.SEGUNDOS[intervalo]
    ini = V._seg(desde or D)
    return [await data_gap.registra(c, f"ohlcv_{intervalo}", "cadence", "binance", "perpetual", BTC, intervalo, V._hora(ini + a * 60),
                                    V._hora(ini + b * 60), timedelta(seconds=paso), "missing_interval", "falta", f) for f in fuentes]


async def agujero(c, web, saltan: bool = False) -> None:  # noqa: F811
    web.dia(D, cortado(D, saltan))
    publica(web, D)
    await siembra(c, "1min", D, D + UN_DIA)
    await c.execute("DELETE FROM ohlcv WHERE ts > $1 AND ts < $2", V._hora(V._seg(D) + 120), V._hora(V._seg(D) + 1800))


async def corre(c, copias, escribe=False, desde=None, hasta=None, intervalo="1min") -> tuple[int, str]:
    dicho: list[str] = []
    rc = await V.certifica(c, V.S.Despacio(), desde or D, hasta or D + UN_DIA, intervalo, escribe=escribe, copias=copias, symbols=(BTC,), log=dicho.append)
    return rc, "\n".join(dicho)


async def estados(c) -> list[tuple]:
    return [(r["status"], r["m"]) for r in await c.fetch("SELECT status, recovery_metadata->>'method' AS m FROM data_gap ORDER BY id")]


async def test_las_dos_filas_se_cierran_con_su_prueba_y_k04_las_sostiene(web, tmp_path, k04):  # noqa: F811
    async with esquema() as c:
        await agujero(c, web)
        ids = await abre(c, 2, 4)
        await c.execute("UPDATE data_gap SET detected_at = start_ts + interval '5 minutes'")
        antes = await todo(c)
        rc, mira = k04(await c.fetchval("SELECT current_schema()"))
        assert rc == 1 and "2 sin resolver de mas de 24 h" in mira, mira

        rc, dicho = await corre(c, tmp_path)                             # en seco no cambia nada
        assert rc == 0 and await todo(c) == antes and not list(tmp_path.glob("repone-velas-*"))
        assert dicho.count("la bolsa no la tiene") == 2 and "certificados=2" in dicho and "ninguna orden" in dicho, dicho

        rc, dicho = await corre(c, tmp_path, escribe=True)
        assert rc == 0, dicho
        assert await estados(c) == [("unrecoverable", "partitioned_by_source_coverage")] * 2 + [
            ("recovered", "cadence_reconciliation"), ("unrecoverable", "source_response_absence")]
        m = json.loads(await c.fetchval("SELECT recovery_metadata FROM data_gap WHERE recovery_metadata ? 'prueba'"))
        p = m["prueba"]
        assert (m["window_returned_rows"], m["response_returned_rows"]) == (0, 1440 - 29 - 1)       # las 29 del agujero y la CALMA
        assert p["fichero"].endswith(f"/{PAR}-aggTrades-{D}.zip") and len(p["sha256"]) == 64 and p["visto"].endswith("Z")
        assert list(p["velas"]) == [f"{PAR}-1m-{D}.zip"] and len(p["velas"][f"{PAR}-1m-{D}.zip"]) == 64
        assert list(p["contesta"].values()) == ["ninguna orden"] and "00:03" in next(iter(p["contesta"]))
        assert len(p["agujeros"]) == 1 and p["agujeros"][0][0][11:16] == "00:02" and p["agujeros"][0][1][11:16] == "00:30"
        assert {k: v for k, v in (await todo(c)).items() if k != "data_gap"} == {k: v for k, v in antes.items() if k != "data_gap"}
        rc, mira = k04(await c.fetchval("SELECT current_schema()"))
        assert rc == 0, mira

        hecho = await todo(c)
        assert (await corre(c, tmp_path, escribe=True))[0] == 0 and await todo(c) == hecho          # la segunda no escribe
        copia, = tmp_path.glob("repone-velas-*.json.gz")
        assert await V.deshace(c, copia, escribe=False, retencion=RET) == 4 and await todo(c) == hecho
        assert await V.deshace(c, copia, escribe=True, retencion=RET) == 4 and await todo(c) == antes
        assert await V.deshace(c, copia, escribe=True, retencion=RET) == 0
        assert (await corre(c, tmp_path, escribe=True))[0] == 0 and (await estados(c))[:2] == [("unrecoverable", "partitioned_by_source_coverage")] * 2
        assert ids


async def test_el_que_no_tiene_ninguna_dentro_se_cierra_sin_partir(web, tmp_path):  # noqa: F811
    async with esquema() as c:
        await agujero(c, web)
        await abre(c, 3, 30)
        assert (await corre(c, tmp_path, escribe=True))[0] == 0
        assert await estados(c) == [("unrecoverable", "source_response_absence")] * 2


@pytest.mark.parametrize("que", ["los numeros saltan", "sin publicar", "empieza tarde", "acaba pronto", "la trae", "reciente", "cruza la medianoche"])
async def test_lo_que_no_prueba_nada_no_cierra_nada(web, tmp_path, que):  # noqa: F811
    async with esquema() as c:
        await agujero(c, web, que == "los numeros saltan")
        desde, a, b = D, 3, 4
        if que == "sin publicar":
            web.hay.clear()
        elif que == "empieza tarde":
            web.dia(D, filas_de(D)[60:])
        elif que == "acaba pronto":
            web.dia(D, cortado(D)[:-8])
        elif que == "la trae":                                           # el minuto 30 entero, el primero de despues, si lo trae
            await c.execute("DELETE FROM ohlcv WHERE ts = $1", V._hora(V._seg(D) + 31 * 60))
            a, b = 29, 32
        elif que == "reciente":
            desde = T.DIA
            web.dia(desde, cortado(desde))
            publica(web, desde)
        elif que == "cruza la medianoche":
            a, b = -1, 4
        await abre(c, a, b, desde=desde)
        antes = await todo(c)
        rc, dicho = await corre(c, tmp_path, escribe=True, desde=desde, hasta=desde + UN_DIA)
        assert rc == 2 and await todo(c) == antes and "certificados=0" in dicho, dicho
        assert {"los numeros saltan": "sus numeros saltan", "sin publicar": "no esta publicado", "empieza tarde": "de medianoche a medianoche",
                "acaba pronto": "de medianoche a medianoche", "la trae": "trae 1 de las que faltan", "reciente": "aun puede darla",
                "cruza la medianoche": "cruza la medianoche"}[que] in dicho


@pytest.mark.parametrize(("que", "dice"), [("la publica", "la bolsa si la publica en su fichero de velas"), ("una sola operacion", "(1 operaciones sueltas"),
                                          ("no habla", "no habla de ella"), ("sin fichero", "fichero de velas de la bolsa no esta publicado")])
async def test_la_que_la_bolsa_publica_en_sus_velas_no_se_cierra(web, tmp_path, que, dice):  # noqa: F811
    """AUD-CAB2: el 2026-10-27 de verdad. El fichero de ordenes no trae ninguna del minuto 3, y el de velas lo trae con 1.717 operaciones en SOL."""
    async with esquema() as c:
        await agujero(c, web)
        if que == "la publica":
            publica(web, D, sin=())
        elif que == "una sola operacion":
            publica(web, D)
            t = V._seg(D) + 180
            crudo = zipfile.ZipFile(io.BytesIO(web.hay[f"{PAR}-1m-{D}.zip"])).read(f"{PAR}-1m-{D}.csv").decode()
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                z.writestr(f"{PAR}-1m-{D}.csv", crudo.replace(f"{t * 1000 + 59999},0,0,", f"{t * 1000 + 59999},0,1,"))
            web.hay[f"{PAR}-1m-{D}.zip"] = b.getvalue()
            web.hay[f"{PAR}-1m-{D}.zip.CHECKSUM"] = f"{hashlib.sha256(b.getvalue()).hexdigest()}  {PAR}-1m-{D}.zip\n".encode()
        elif que == "no habla":
            publica(web, D, callan=(3,))
        else:
            web.hay.pop(f"{PAR}-1m-{D}.zip.CHECKSUM")
        await abre(c, 2, 4)
        antes = await todo(c)
        rc, dicho = await corre(c, tmp_path, escribe=True)
        assert rc == 2 and await todo(c) == antes and dice in dicho and "certificados=0" in dicho, dicho


async def test_el_plazo_del_proveedor_en_su_borde(web, tmp_path):  # noqa: F811
    """A los nueve dias justos ya no puede darla; una vela antes, si."""
    async with esquema() as c:
        ahora = await c.fetchval("SELECT date_trunc('minute', now())")
        for corre_, motivo in ((timedelta(0), ""), (MIN, "el proveedor aun puede darla")):
            g = {"start_ts": ahora - V.ESPERA_CERTIFICA - MIN + corre_, "end_ts": ahora - V.ESPERA_CERTIFICA + corre_, "id": 1}
            t = int(g["start_ts"].timestamp())
            assert V._por_que_no(g, [], set(), {t: "x"}, V.serie_de("1min"), g["start_ts"].date(), ahora - V.ESPERA_CERTIFICA, {}).startswith(motivo or "")
            assert bool(V._por_que_no(g, [], set(), {t: "x"}, V.serie_de("1min"), g["start_ts"].date(), ahora - V.ESPERA_CERTIFICA, {})) is bool(motivo)


async def test_la_de_5min_a_medias_se_cierra_y_dice_por_que(web, tmp_path):  # noqa: F811
    async with esquema() as c:
        web.dia(D, cortado(D))
        publica(web, D)
        await siembra(c, "5min", D, D + UN_DIA)
        await c.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", V._hora(V._seg(D)), V._hora(V._seg(D) + 1800))
        await abre(c, 5, 35, intervalo="5min")                           # de la 00:05 a la 00:30, que solo le falta el principio
        rc, dicho = await corre(c, tmp_path, escribe=True, intervalo="5min")
        assert rc == 0 and "00:05Z ninguna orden" in dicho, dicho
        assert await estados(c) == [("unrecoverable", "partitioned_by_source_coverage")] * 2 + [
            ("unrecoverable", "source_response_absence"), ("recovered", "cadence_reconciliation")]


async def test_cortado_antes_de_confirmar_no_deja_nada_y_repetido_acaba(web, tmp_path, monkeypatch):  # noqa: F811
    async with esquema() as c:
        await agujero(c, web)
        await abre(c, 2, 4)
        antes, guarda = await todo(c), V.S._guarda

        def corta(ruta, copia) -> None:
            guarda(ruta, copia)
            raise asyncpg.DeadlockDetectedError("corte")
        monkeypatch.setattr(V.S, "_guarda", corta)
        rc, dicho = await corre(c, tmp_path, escribe=True)
        assert rc == 2 and await todo(c) == antes, dicho
        copia, = tmp_path.glob("repone-velas-*.json.gz")
        assert await V.deshace(c, copia, escribe=True, retencion=RET) == 0 and await todo(c) == antes   # no llego a confirmarse
        monkeypatch.setattr(V.S, "_guarda", guarda)
        assert (await corre(c, tmp_path, escribe=True))[0] == 0 and "unresolved" not in str(await estados(c))


async def test_ocupada_o_cambiada_despues_no_se_toca(web, tmp_path):  # noqa: F811
    async with esquema() as c:
        await agujero(c, web)
        ids = await abre(c, 2, 4)
        o = await otra(c)
        try:
            tx = o.transaction()
            await tx.start()
            await o.execute("UPDATE data_gap SET detection_reason = 'x' WHERE id = $1", ids[0])
            rc, dicho = await corre(c, tmp_path, escribe=True)
            assert rc == 2 and "ocupada" in dicho and "unresolved" in str(await estados(c))
            await tx.rollback()
        finally:
            await o.close()
        assert (await corre(c, tmp_path, escribe=True))[0] == 0
        await c.execute("UPDATE data_gap SET detection_reason = 'otra' WHERE id = $1", ids[1])
        hay = await todo(c)
        copia = max(tmp_path.glob("repone-velas-*.json.gz"))
        with pytest.raises(V.R.NoDeshace):
            await V.deshace(c, copia, escribe=True, retencion=RET)
        assert await todo(c) == hay


async def test_sin_huecos_no_se_baja_nada(web, tmp_path):  # noqa: F811
    async with esquema() as c:
        await agujero(c, web)
        web.pedido.clear()
        assert await corre(c, tmp_path, escribe=True) == (0, "TOTAL 1min certificados=0") and not web.pedido


def test_la_puerta_la_admite_y_nada_mas(tmp_path):
    texto = (V.RAIZ / "deploy/140/coin-op").read_text(encoding="utf-8")
    assert "opciones+=(--certifica)" in texto
    with pytest.raises(SystemExit):
        V.main(["--desde", "2026-10-27", "--hasta", "2026-10-28", "--intervalo", "daily", "--certifica"])


def test_solo_vale_la_que_la_bolsa_da_con_cero_en_todos_sus_minutos():
    """AUD-CAB2: con su precio por cada minuto; basta uno con una operacion, o uno del que no se hable, para no cerrar la de 5 minutos."""
    vacias = {t: (0.0, 0) for t in range(0, 600, 60)}
    assert V.la_bolsa_la_tiene([0, 300], vacias, 300) == {}
    assert list(V.la_bolsa_la_tiene([0, 300], vacias | {540: (0.0, 1)}, 300)) == [300]
    assert list(V.la_bolsa_la_tiene([0, 300], vacias | {240: (0.5, 0)}, 300)) == [0]
    assert "no habla" in V.la_bolsa_la_tiene([0, 300], {t: x for t, x in vacias.items() if t != 120}, 300)[0]

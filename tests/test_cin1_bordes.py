"""CIN-1, decisiones 1 y 2 · orderflow_bordes --lista y --todo: los minutos cortos sin un corte cerca, y los que ni siquiera tienen fila.
Contra Postgres de verdad, con ficheros diarios de mentira."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
from datetime import datetime, timedelta

import asyncpg
import pytest
from test_lr2_copia import base, copias, todo  # noqa: F401 -- base es una fixture
from test_lr8b_okx import oido, red_de, sueltas
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    DIA,
    MIN,
    Ficheros,
    M,
    bd,
    corre,
    dsn,
    fila,
    hueco,
    ms,
    oye,
    un_dia,
)

import orderflow_bordes as B  # isort: skip  -- scripts/ esta en sys.path desde test_orderflow_repone_pg
import orderflow_repone as R  # isort: skip
from app import orderflow as OF

V = "bybit_spot"
AHORA = DIA + timedelta(days=3)
MODOS = ["lista", "todo"]
HORA = [M + i * MIN for i in range(60)]


def ops(t: datetime, n: int = 6) -> list[tuple]:
    """Las operaciones del minuto `t` en la fuente: a los 5, 15, ... s, con precio, base y lado distintos."""
    return [(f"{t:%d%H%M}{i}", ms(t, 10_000 * i + 5_000), 100_000 + i % 3, f"0.{i + 1}", i % 2 == 0) for i in range(n)]


def fuente(minutos=HORA) -> Ficheros:
    return un_dia(V, *(fila(V, *x) for t in minutos for x in ops(t)), antes=None)


async def hora(bd, cortos=(), *, sin_fila=(), minutos=HORA, v=V) -> None:  # noqa: F811
    """Una hora oida, sin ningun corte: todos dicen 60 s, y de los `cortos` solo hay las tres primeras operaciones."""
    for t in minutos:
        await oye(bd, v, t, ops(t)[:3] if t in cortos else ops(t), 60)
    if sin_fila:
        await bd.execute("DELETE FROM orderflow_cobertura WHERE ts = ANY($1::timestamptz[])", list(sin_fila))


async def mira(bd, red, modo, minutos=(), *, v=V, escribe=True, carpeta=None, ahora=AHORA, desde=M - timedelta(hours=1),  # noqa: F811
               hasta=M + timedelta(hours=1)):
    lineas: list[str] = []
    x = {"escribe": escribe, "ahora": ahora, "copias": carpeta, "log": lineas.append}
    cuenta = await B.busca_lista(bd, red, {v: sorted(minutos)}, **x) if modo == "lista" else await B.busca_todo(bd, red, [v], desde, hasta, **x)
    return cuenta, B.codigo(cuenta), "\n".join(lineas)


async def segundos(bd) -> dict:  # noqa: F811
    return {f["ts"]: f["segundos"] for f in await bd.fetch("SELECT ts, segundos FROM orderflow_cobertura")}


async def de_otros(bd, cortos) -> dict:  # noqa: F811
    """Todo lo guardado que no es de esos minutos, byte a byte."""
    q = "SELECT x::text FROM {} x WHERE date_trunc('minute', ts, 'UTC') <> ALL($1::timestamptz[]) ORDER BY 1"
    return {t: [f[0] for f in await bd.fetch(q.format(t), list(cortos))] for t in ("orderflow_celda", "orderflow_cobertura", "orderflow_grande")}


# ------------------------------------------------------------------------------------------- 1 · cortos sin un corte cerca
@pytest.mark.parametrize("modo", MODOS)
async def test_1_corto_en_el_primero_el_de_en_medio_y_el_ultimo_de_la_hora(base, tmp_path, modo):  # noqa: F811
    cortos = [HORA[0], HORA[30], HORA[59]]
    antes_de_la_hora = [M - i * MIN for i in (2, 1)]
    await hora(base, cortos, minutos=[*antes_de_la_hora, *HORA])
    red, antes, otros = fuente([*antes_de_la_hora, *HORA]), await todo(base), await de_otros(base, cortos)
    # el modo de siempre no ve ninguno: no hay corte
    viejo = await B.busca(base, red, [V], M - timedelta(hours=1), M + timedelta(hours=1), escribe=True, ahora=AHORA, log=lambda _: None)
    assert viejo["bordes"] == 0 and await todo(base) == antes
    cuenta, codigo, texto = await mira(base, red, modo, cortos, escribe=False)
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (3, 0, 0) and await todo(base) == antes, texto
    cuenta, codigo, texto = await mira(base, red, modo, cortos, carpeta=tmp_path)
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (3, 3, 0), texto
    assert {t for t, s in (await segundos(base)).items() if s != 60} == set(cortos)
    assert {t: s for t, s in (await segundos(base)).items() if s != 60} == dict.fromkeys(cortos, 35)
    assert await de_otros(base, cortos) == otros and (await todo(base))["orderflow_celda"] == antes["orderflow_celda"]
    huecos = await base.fetch("SELECT start_ts, end_ts, evidence_type, detection_source FROM data_gap ORDER BY 1")
    assert [tuple(h) for h in huecos] == [(t, t + MIN, "disconnect", "app.orderflow") for t in cortos]
    if modo == "todo":
        assert "62 minutos de 60 s, 59 con el volumen exacto celda a celda, 3 cortos" in texto
    otra, codigo, _ = await mira(base, red, modo, cortos, carpeta=tmp_path)                                      # repetir no hace nada
    assert (otra["bajados"], codigo) == (0, 0)
    assert await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda _: None) == (3, 0) and await todo(base) == antes


@pytest.mark.parametrize("modo", MODOS)
async def test_1_dos_a_la_vez_bajan_una_sola_vez(base, dsn, tmp_path, modo):  # noqa: F811
    await hora(base, HORA[3:5])
    antes = await todo(base)
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        a, b = await asyncio.gather(*(mira(c, fuente(), modo, HORA[3:5], carpeta=tmp_path / x) for c, x in ((base, "a"), (otra, "b"))
                                      if not (tmp_path / x).mkdir()))
    finally:
        await otra.close()
    assert a[0]["bajados"] + b[0]["bajados"] == 2 and await base.fetchval("SELECT count(*) FROM data_gap") >= 1
    assert {t for t, s in (await segundos(base)).items() if s == 35} == set(HORA[3:5])
    # Si cada una bajo uno de los dos, el hueco es de las dos, y ninguna copia lo devuelve sola: se dice y no se toca nada.
    puesto = await todo(base)
    for ruta in [*copias(tmp_path / "a"), *copias(tmp_path / "b")]:
        try:
            await R.deshace(base, ruta, escribe=True, log=lambda _: None)
        except R.NoDeshace:
            assert a[0]["bajados"] == b[0]["bajados"] == 1 and await todo(base) == puesto
    assert a[0]["bajados"] == b[0]["bajados"] or await todo(base) == antes


async def test_1_un_vecino_corto_que_no_esta_en_la_lista_se_dice_y_no_se_toca(base, tmp_path):  # noqa: F811
    await hora(base, [HORA[9], HORA[10]])
    cuenta, codigo, texto = await mira(base, fuente(), "lista", [HORA[10]], carpeta=tmp_path)
    assert (cuenta["bordes"], cuenta["cortos"], cuenta["bajados"], codigo) == (3, 1, 1, 0)      # ETH y SOL no tienen nada: «ya»
    assert f"{HORA[9]:%H:%MZ}: CORTO, 35 s y no 60; 3 de las 6 operaciones de la fuente. No esta en la lista: no se toca" in texto
    assert {t for t, s in (await segundos(base)).items() if s != 60} == {HORA[10]}


@pytest.mark.parametrize("modo", MODOS)
async def test_1_sin_testigo_no_se_escribe(base, tmp_path, modo):  # noqa: F811
    await hora(base, HORA[:7], minutos=HORA[:7])
    antes = await todo(base)
    cuenta, codigo, texto = await mira(base, fuente(HORA[:7]), modo, [HORA[6]], carpeta=tmp_path)
    assert cuenta["bajados"] == 0 and cuenta["fallidos"] and codigo == 1 and "Sin testigo" in texto
    assert await todo(base) == antes and not copias(tmp_path)


@pytest.mark.parametrize("modo", MODOS)
async def test_1_sin_donde_guardar_la_copia_no_se_baja_ninguno(base, tmp_path, modo):  # noqa: F811
    await hora(base, [HORA[3]])
    antes = await todo(base)
    for carpeta in (None, tmp_path / "no existe"):
        cuenta, codigo, texto = await mira(base, fuente(), modo, [HORA[3]], carpeta=carpeta)
        assert (cuenta["bajados"], cuenta["fallidos"], codigo) == (0, 1, 1) and "NO se escribe" in texto and await todo(base) == antes


@pytest.mark.parametrize("modo", MODOS)
async def test_1_un_fichero_al_que_le_falta_una_hora_no_baja_ninguno(base, tmp_path, modo):  # noqa: F811
    """Lo guardado de esa hora no esta en su fuente: no se toca, y la salida es 1."""
    minutos = HORA[:3] + [t + timedelta(hours=1) for t in HORA[:3]]
    await hora(base, minutos=minutos)
    antes = await todo(base)
    cuenta, codigo, texto = await mira(base, fuente(HORA[:3]), modo, minutos, carpeta=tmp_path, hasta=M + timedelta(hours=2))
    assert (cuenta["bajados"], codigo) == (0, 1) and cuenta["enteros"] == (3 if modo == "lista" else 60) and cuenta["fallidos"] == 3 and "la fuente no trae" in texto
    assert await todo(base) == antes


@pytest.mark.parametrize("modo", MODOS)
async def test_1_un_fichero_que_no_ha_salido_deja_sus_minutos_sin_comparar(base, tmp_path, modo):  # noqa: F811
    await hora(base, [HORA[3]])
    antes = await todo(base)
    cuenta, codigo, _ = await mira(base, Ficheros({}), modo, [HORA[3]], carpeta=tmp_path)
    assert cuenta["bajados"] == 0 and cuenta["pendientes"] and codigo == 2 and await todo(base) == antes


@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize(("de_mas", "se_mira"), [(-1, False), (0, True), (1, True)])
async def test_1_un_minuto_aun_abierto_no_se_mira(base, tmp_path, modo, de_mas, se_mira):  # noqa: F811
    """El servicio lo reescribe hasta REESCRIBE_S segundos despues de cerrar: un segundo antes no se juzga, y en punto si."""
    await hora(base, [HORA[5]], minutos=HORA[:6])
    cuando = HORA[5] + MIN + timedelta(seconds=OF.REESCRIBE_S + de_mas)
    cuenta, _, texto = await mira(base, fuente(), modo, [HORA[5]], carpeta=tmp_path, ahora=cuando)
    assert (cuenta["bajados"], (await segundos(base))[HORA[5]]) == ((1, 35) if se_mira else (0, 60)), texto
    if modo == "lista" and not se_mira:
        assert "pendiente, aun esta abierto" in texto and cuenta["pendientes"] == 3


async def test_1_minutos_de_dos_dias_cada_uno_con_su_fichero(base, tmp_path):  # noqa: F811
    otro = [DIA + timedelta(days=1), DIA + timedelta(days=1, minutes=1)]          # las 00:00Z: su testigo esta en el fichero de antes
    previo = [DIA + timedelta(days=1) - MIN]
    await hora(base, [HORA[4], otro[0]], minutos=[*HORA[:5], *otro])
    await oye(base, V, previo[0], [*ops(previo[0]), ("ultima", ms(DIA, 86_399_999), 100000, 1, True)], 60)
    red = un_dia(V, *(fila(V, *x) for t in [*HORA[:5], *previo] for x in ops(t)), antes=None)
    red.dias |= un_dia(V, *(fila(V, *x) for t in otro for x in ops(t)), dia=DIA + timedelta(days=1), antes=None).dias
    cuenta, codigo, texto = await mira(base, red, "lista", [HORA[4], otro[0]], carpeta=tmp_path)
    assert (cuenta["bajados"], codigo, len(copias(tmp_path))) == (2, 0, 2), texto
    assert {t for t, s in (await segundos(base)).items() if s != 60} == {HORA[4], otro[0]}


@pytest.mark.parametrize("modo", MODOS)
async def test_1_okx_a_los_dos_lados_de_las_16(base, tmp_path, modo):  # noqa: F811
    """El dia de OKX acaba a las 16:00Z: el minuto de antes es de un fichero y el de despues, de otro."""
    v, h = "okx_spot", M.replace(hour=16)
    minutos = [h + i * MIN for i in range(-4, 4)]
    cortos = [h - MIN, h, h + 2 * MIN]
    for t in minutos:
        await oido(base, v, t, cuantos=1 if t in cortos else 3)
    red, tramo = red_de(v, sueltas(v, minutos)), {"desde": h - timedelta(hours=1), "hasta": h + timedelta(hours=1)}
    antes = await todo(base)
    cuenta, codigo, texto = await mira(base, red, modo, cortos, v=v, carpeta=tmp_path, **tramo)
    assert (cuenta["bajados"], codigo) == (3, 0), texto
    assert {t for t, s in (await segundos(base)).items() if s != 60} == set(cortos)
    assert await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda _: None) == (3, 0) and await todo(base) == antes


# --------------------------------------------------------------------------------------------------- 2 · sin fila de cobertura
@pytest.mark.parametrize("modo", MODOS)
async def test_2_corto_y_sin_fila_queda_como_un_corte_y_se_repone(base, tmp_path, modo):  # noqa: F811
    await hora(base, [HORA[7]], sin_fila=[HORA[7]], minutos=HORA[:20])
    antes, otros = await todo(base), await de_otros(base, [HORA[7]])
    red = fuente(HORA[:20])
    inf, _ = await corre(base, red, V, M, M + timedelta(hours=1))
    assert inf["minutos"] == []                                                         # sin la fila, la reposicion no lo ve
    cuenta, codigo, texto = await mira(base, red, modo, [HORA[7]], carpeta=tmp_path)
    assert (cuenta["bajados"], codigo) == (1, 0), texto
    f = await base.fetchrow("SELECT segundos, operaciones, definitivo FROM orderflow_cobertura WHERE ts = $1", HORA[7])
    h = await base.fetchrow("SELECT start_ts, end_ts, evidence_type, detection_source, status FROM data_gap")
    assert tuple(f) == (35, 3, True)
    assert tuple(h) == (HORA[7], HORA[8], "disconnect", "app.orderflow", "unrecoverable")
    assert await de_otros(base, [HORA[7]]) == otros
    assert await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda _: None) == (1, 0) and await todo(base) == antes
    await mira(base, red, modo, [HORA[7]], carpeta=tmp_path)
    inf, texto = await corre(base, red, V, M, M + timedelta(hours=1))
    assert len(inf["minutos"]) == 1 and (await segundos(base))[HORA[7]] == 60, texto


@pytest.mark.parametrize("modo", MODOS)
async def test_2_entero_y_sin_fila_se_queda_como_esta(base, tmp_path, modo):  # noqa: F811
    """Y sirve de testigo: el corto de al lado tiene la prueba que necesita."""
    await hora(base, [HORA[7]], sin_fila=HORA[:7], minutos=HORA[:8])
    antes = await todo(base)
    cuenta, codigo, texto = await mira(base, fuente(HORA[:8]), modo, HORA[:7], carpeta=tmp_path, hasta=HORA[7])
    assert (cuenta["cortos"], cuenta["bajados"], cuenta["enteros"], codigo) == (0, 0, 7, 0), texto
    assert await todo(base) == antes
    cuenta, codigo, _ = await mira(base, fuente(HORA[:8]), modo, [HORA[7]], carpeta=tmp_path)
    assert (cuenta["bajados"], codigo) == (1, 0) and HORA[6] not in await segundos(base)


@pytest.mark.parametrize("modo", MODOS)
async def test_2_sin_fila_y_sin_celdas_solo_desde_la_primera_celda(base, tmp_path, modo):  # noqa: F811
    """El hueco entero que nadie declaro es corto; lo de antes de la primera celda del venue no se sabe, y no se juzga."""
    await hora(base, minutos=[*HORA[3:6], *HORA[7:9]])                                  # HORA[6]: ni fila ni celdas
    cuenta, codigo, texto = await mira(base, fuente(HORA[:9]), modo, [HORA[1], HORA[6]], carpeta=tmp_path)
    assert (cuenta["bajados"], codigo) == (1, 0), texto
    assert (await segundos(base)).get(HORA[6]) == 5 and HORA[1] not in await segundos(base)


@pytest.mark.parametrize("modo", MODOS)
async def test_2_sin_fila_pero_con_hueco_ya_estaba_dicho(base, tmp_path, modo):  # noqa: F811
    await hora(base, [HORA[7]], sin_fila=[HORA[7]], minutos=HORA[:9])
    await hueco(base, V, HORA[7], HORA[8])
    antes = await todo(base)
    cuenta, codigo, _ = await mira(base, fuente(HORA[:9]), modo, [HORA[7]], carpeta=tmp_path)
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (0, 0, 0) and await todo(base) == antes


async def test_2_si_entre_tanto_tiene_fila_no_se_toca(base):  # noqa: F811
    """Ni si lo que aparecio es su hueco."""
    await hora(base, [HORA[7]], minutos=HORA[:9])
    for que in ("fila", "hueco"):
        if que == "hueco":
            await base.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", HORA[7])
            await hueco(base, V, HORA[7], HORA[8])
        antes = await todo(base)
        assert not await OF.declara_sin_fila(base, V, "BTC", int(HORA[7].timestamp()), 3, 35, "disconnect", "x") and await todo(base) == antes


# ------------------------------------------------------------------------------------------------------------- la lista
CAB = "venue\tminuto\n"


def test_la_lista_que_se_entiende():
    lista, repetidas = R.lee_lista(CAB + "okx_swap\t2026-12-04T18:01\nbybit_spot\t2026-12-05T00:00Z\n\nokx_swap\t2026-12-04T18:01Z\n"
                                         "okx_swap\t2026-11-11T21:45\n")
    assert repetidas == 1 and list(lista) == ["bybit_spot", "okx_swap"]
    assert [f"{m:%Y-%m-%dT%H:%M%z}" for m in lista["okx_swap"]] == ["2026-11-11T21:45+0000", "2026-12-04T18:01+0000"]


@pytest.mark.parametrize(("mala", "dice"), [
    ("kraken\t2026-12-04T18:01", "linea 3: 'kraken"), ("okx_swap\t2026-12-04T18:01:30", "linea 3"), ("okx_swap\t2026-13-04T18:01", "linea 3"),
    ("okx_swap\t2026-12-04", "linea 3"), ("okx_swap", "linea 3"), ("okx_swap\t2026-12-04T18:01\tBTC", "linea 3"),
    ("okx_swap\t2026-12-04T24:00", "linea 3"), ("okx_swap\t2026-12-04T18:01+01:00", "linea 3")])
def test_la_lista_que_no_se_entiende_dice_la_linea(mala, dice):
    with pytest.raises(ValueError, match="1 lineas no son") as e:
        R.lee_lista(f"{CAB}okx_swap\t2026-12-04T18:01\n{mala}\n")
    assert dice in str(e.value)


@pytest.mark.parametrize("programa", [B, R])
@pytest.mark.parametrize(("texto", "suma", "dice"), [
    ("", None, "ningun minuto"), (CAB, None, "ningun minuto"), (CAB + "\n\n", None, "ningun minuto"), (None, None, "No such file"),
    (CAB + "kraken\t2026-12-04T18:01\n", None, "linea 2"), (CAB + "okx_swap\t2026-12-04T18:01\n", "0" * 64, "sha256")])
async def test_una_lista_que_no_vale_no_hace_nada(base, dsn, tmp_path, monkeypatch, capsys, programa, texto, suma, dice):  # noqa: F811
    async def nada(*a, **k):
        raise AssertionError("no se tenia que llegar aqui")

    for quien, que in ((B, "busca_lista"), (B, "busca"), (R, "repone")):
        monkeypatch.setattr(quien, que, nada)
    f = tmp_path / "lista.tsv"
    if texto is not None:
        f.write_text(texto)
    args = argparse.Namespace(dsn=dsn, desde=None, hasta=None, venue=None, lista=f, sha256=suma, escribe=True, contraste=5)
    assert await programa._main(args) == 1
    assert "la lista no vale, no se hace nada: " in (x := capsys.readouterr().out) and dice in x


async def test_la_lista_entera_por_el_mandato(base, dsn, tmp_path, monkeypatch, capsys):  # noqa: F811
    """Con una linea repetida y su huella buena, de la lista a la base."""
    await hora(base, [HORA[7]], minutos=HORA[:9])
    monkeypatch.setattr(R, "Red", lambda: fuente(HORA[:9]))
    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path))
    f = tmp_path / "lista.tsv"
    f.write_text(f"{CAB}{V}\t{HORA[7]:%Y-%m-%dT%H:%M}\n" * 1 + f"{V}\t{HORA[7]:%Y-%m-%dT%H:%M}Z\n")
    args = argparse.Namespace(dsn=dsn, desde=None, hasta=None, dia=None, venue=None, lista=f, escribe=True,
                              sha256=hashlib.sha256(f.read_bytes()).hexdigest())
    rc = await B._main(args)
    x = capsys.readouterr().out
    if datetime.now(tz=M.tzinfo) > HORA[8] + timedelta(days=1):
        assert rc == 0 and "lista: 1 minutos de 1 venues; 1 lineas repetidas" in x and "minutos cortos 1, bajados 1" in x, x
        assert (await segundos(base))[HORA[7]] == 35


@pytest.mark.parametrize("orden", [["--lista", "x", "--desde", "2026-12-04"], ["--lista", "x", "--venue", V], ["--lista", "x", "--todo"],
                                   ["--todo"], ["--todo", "--dia", "2026-12-04"],
                                   ["--todo", "--desde", "2026-12-04", "--hasta", "2026-12-05", "--venue", "deribit_perp"]])
def test_ordenes_que_no_se_admiten(monkeypatch, capsys, orden):
    monkeypatch.setattr("sys.argv", ["orderflow_bordes.py", *orden])
    with pytest.raises(SystemExit) as e:
        B.main()
    assert e.value.code == 2

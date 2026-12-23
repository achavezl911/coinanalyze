"""LR6-R (decision 3) · scripts/orderflow_bordes.py y los minutos huecos: 60 s y ni una operacion mientras la bolsa publica volumen.
Contra PostgreSQL, con los dobles de la herramienta que repone. En 140 hay dos, los dos de binance_usdm: 2026-12-04 23:18Z, con el
minuto de antes ya repuesto, y 2026-11-23 14:00Z."""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

import pytest
import test_lr2t_fichero_usdm as T
from test_lr2t_fichero_usdm import red  # noqa: F401 -- fixture
from test_lr6_bordes import OPS, V, busca, foto, fuente, huecos_en, segundos
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    DIA,
    MIN,
    Ficheros,
    M,
    bd,
    corre,
    cubre,
    dsn,
    entero,
    fila,
    hueco,
    ms,
    oye,
    un_dia,
)

import orderflow_bordes as B  # isort: skip  -- scripts/ esta en sys.path desde test_orderflow_repone_pg
import orderflow_repone as R  # isort: skip


async def hueco_tras_repuesto(bd, *, corte=True) -> None:  # noqa: F811
    """M-2 coincide con la fuente; M-1 se perdio y lo repuso orderflow_repone; M dice 60 s y no tiene nada; detras, el corte."""
    await entero(bd, V, M - 2 * MIN)
    await cubre(bd, V, M - MIN, 0, 0)
    await hueco(bd, V, M - MIN, M)
    inf, texto = await corre(bd, fuente_tras(), V, M - MIN, M)
    assert len(inf["minutos"]) == 1 and await segundos(bd, M - MIN) == 60, texto
    await cubre(bd, V, M, 60, 0)
    if corte:
        await hueco(bd, V, M + MIN, M + 2 * MIN)


def fuente_tras(ops=OPS) -> Ficheros:
    return un_dia(V, fila(V, "z", ms(M - MIN, 30_000), 100_001, 1), *(fila(V, *x) for x in ops), antes=M - 2 * MIN)


@pytest.mark.parametrize("corte", [True, False], ids=["con_corte", "sin_corte"])
async def test_el_de_antes_repuesto_y_la_bolsa_publica_volumen(bd, corte):  # noqa: F811
    """La seca lo lista; con --escribe baja y se declara, una vez; la segunda no cambia nada, y la reposicion ya lo ve."""
    await hueco_tras_repuesto(bd, corte=corte)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, fuente_tras(), escribe=False)
    assert (cuenta["bordes"], cuenta["cortos"], cuenta["bajados"], cuenta["fallidos"], codigo) == (2, 1, 0, 0, 0), texto
    assert texto.splitlines() == ["bybit_spot BTC 2026-10-10T08:58Z: igual, 1 operaciones, celda a celda",
                                  "bybit_spot BTC 2026-10-10T09:00Z: CORTO, 5 s y no 60; 0 de las 6 operaciones de la fuente (volumen 2.1)"]
    assert await foto(bd) == antes
    cuenta, codigo, texto = await busca(bd, fuente_tras())
    assert (cuenta["bajados"], codigo) == (1, 0) and texto.endswith("Bajado y declarado"), texto
    hoy = await foto(bd)
    assert (hoy["celdas"], hoy["grandes"]) == (antes["celdas"], antes["grandes"])
    assert hoy["cobertura"] == [x if x[0] != M else (*x[:3], 5, *x[4:]) for x in antes["cobertura"]]
    assert [(t, d) for t, d, _ in await huecos_en(bd)] == [("disconnect", "app.orderflow")]
    assert await bd.fetchval("SELECT count(*) FROM data_gap WHERE start_ts <= $1 AND end_ts > $1 AND recovery_metadata ? 'repone'", M) == 0
    cuenta, codigo, texto = await busca(bd, fuente_tras())
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (0, 0, 0) and await foto(bd) == hoy, texto
    inf, texto = await corre(bd, fuente_tras(), V, M, M + MIN)
    assert len(inf["minutos"]) == 1 and await segundos(bd) == 60, texto


@pytest.mark.parametrize("vecino", ["repuesto", "entero"])
async def test_con_volumen_cero_en_la_bolsa_se_queda_como_esta(bd, vecino):  # noqa: F811
    """Nadie opero -una parada de la bolsa-: 60 s y 0 operaciones es la verdad."""
    if vecino == "repuesto":
        await hueco_tras_repuesto(bd)
    else:
        await entero(bd, V, M - MIN)
        await cubre(bd, V, M, 60, 0)
    antes = await foto(bd)
    f = fuente_tras(()) if vecino == "repuesto" else un_dia(V, antes=M - MIN)
    cuenta, codigo, texto = await busca(bd, f)
    assert (cuenta["cortos"], cuenta["bajados"], codigo) == (0, 0, 0) and await foto(bd) == antes, texto


@pytest.mark.parametrize("caso", ["el_de_antes_sin_reponer", "algo_guardado", "una_operacion_contada"])
async def test_lo_que_no_es_un_hueco_con_el_de_antes_repuesto_sigue_pidiendo_testigo(bd, caso):  # noqa: F811
    """Repuesto el de antes: con una sola operacion guardada ya no es hueco. Y si el de antes esta perdido y sin reponer, nada."""
    await hueco_tras_repuesto(bd)
    if caso == "el_de_antes_sin_reponer":
        await bd.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE ts = $1", M - MIN)
        await bd.execute("UPDATE data_gap SET recovery_metadata = recovery_metadata - 'repone' WHERE start_ts = $1", M - MIN)
    elif caso == "algo_guardado":
        await bd.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", M)
        await oye(bd, V, M, OPS[:1], segundos=60)
    else:
        await bd.execute("UPDATE orderflow_cobertura SET operaciones = 1 WHERE ts = $1", M)
    antes = await foto(bd)
    cuenta, codigo, texto = await busca(bd, fuente_tras())
    assert (cuenta["cortos"], cuenta["bajados"], cuenta["fallidos"], codigo) == (1, 0, 1, 1), texto
    assert "Sin testigo" in texto and await foto(bd) == antes


async def test_un_activo_quieto_no_es_un_minuto_hueco(bd):  # noqa: F811
    """ETH opero en ese minuto: BTC estaba quieto o mudo el solo, y no hay corte detras. No se mira ni se baja a la red."""
    await entero(bd, V, M - MIN)
    await cubre(bd, V, M, 60, 0)
    await bd.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) VALUES ($1, $2, 'ETH', 60, 7, true)",
                     M, V)
    cuenta, codigo, texto = await busca(bd, None)
    assert (cuenta["bordes"], codigo, texto) == (0, 0, "")


async def test_repuesto_uno_de_los_tres_los_otros_dos_se_ven(bd):  # noqa: F811
    await cubre(bd, V, M, 60, 6)
    await hueco(bd, V, M, M + MIN, {"fuente": "x"})
    for a in ("ETH", "SOL"):
        await bd.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) VALUES ($1, $2, $3, 60, 0, true)",
                         M, V, a)
    filas = await bd.fetch(B.VACIOS_SQL, [V], M, M + MIN, ["BTC", "ETH", "SOL"])
    assert [f["symbol"] for f in filas] == ["ETH", "SOL"]
    assert await bd.fetch(B.VACIOS_SQL, [V], M + MIN, M + 2 * MIN, ["BTC", "ETH", "SOL"]) == []          # el borde de arriba no entra


@pytest.mark.parametrize("pedido", ["rango", "dia", "otro_dia"])
async def test_el_dia_que_solo_se_lista(bd, monkeypatch, pedido):  # noqa: F811
    """2026-11-23: dentro de un rango se lista con --escribe y todo; se escribe solo si se pide por su nombre. El caso entero."""
    assert set(B.SOLO_LISTA) == {date(2026, 11, 23)}
    monkeypatch.setattr(B, "SOLO_LISTA", {DIA.date()})
    await hueco_tras_repuesto(bd)
    antes, lineas = await foto(bd), []
    dia = {"rango": None, "dia": DIA.date(), "otro_dia": DIA.date() - timedelta(days=1)}[pedido]
    cuenta = await B.busca(bd, fuente_tras(), [V], M - timedelta(hours=1), M + timedelta(hours=1), escribe=True, dia=dia,
                           ahora=M + timedelta(days=2), log=lineas.append)
    assert (cuenta["cortos"], cuenta["bajados"], B.codigo(cuenta)) == (1, pedido == "dia", 0)
    if pedido != "dia":
        assert lineas[-1].endswith("Ese dia solo se lista: para escribir, --dia 2026-10-10") and await foto(bd) == antes


async def test_el_testigo_sin_celdas_vale_para_un_hueco_y_no_para_un_corto(bd):  # noqa: F811
    """El de antes esta entero pero sus celdas ya se podaron: solo se compara su cuenta. Al hueco le basta, no hay celdas que mirar."""
    await entero(bd, V, M - MIN)
    await bd.execute("DELETE FROM orderflow_celda WHERE ts = $1", M - MIN)
    await cubre(bd, V, M, 60, 0)
    cuenta, _, texto = await busca(bd, fuente())
    assert cuenta["bajados"] == 1 and await segundos(bd) == 5, texto


async def test_binance_usdm_los_tres_activos_y_la_orden_por_dia(bd, dsn, red, monkeypatch, capsys):  # noqa: F811
    """El de las 23:18Z como esta en 140: binance_usdm por su fichero diario, pedido con --dia, de principio a fin."""
    v = "binance_usdm"
    ops = [(ms(DIA, i * 60_000 + 500), 100000 + i % 3, 1 + i % 2, i % 2 == 0) for i in range(1440)]
    T.publica(red, DIA, [T.CAB, *T.filas(ops)])
    red.filas = T.como_api(ops)
    await cubre(bd, v, M - MIN, 60, 1)
    await hueco(bd, v, M - MIN, M, {"fuente": "x"})
    await cubre(bd, v, M, 60, 0)
    await hueco(bd, v, M + MIN, M + 2 * MIN)
    monkeypatch.setattr(R, "Red", lambda: red)
    args = argparse.Namespace(dsn=dsn, dia=DIA.date().isoformat(), desde=None, hasta=None, venue=[v], escribe=False)
    assert await B._main(args) == 0 and await segundos(bd) == 60
    assert "CORTO, 0 s y no 60; 0 de las 1 operaciones" in capsys.readouterr().out
    args.escribe = True
    assert await B._main(args) == 0 and await segundos(bd) == 0
    assert "bajados 1," in capsys.readouterr().out


@pytest.mark.parametrize("args", [[], ["--desde", "2026-12-04"], ["--dia", "2026-12-04", "--desde", "2026-12-04"],
                                  ["--dia", "2026-12-04", "--hasta", "2026-12-05"]])
def test_la_orden_pide_un_rango_o_un_dia(monkeypatch, capsys, args):
    monkeypatch.setattr(sys, "argv", ["orderflow_bordes.py", *args])
    with pytest.raises(SystemExit) as e:
        B.main()
    assert e.value.code == 2 and "--dia" in capsys.readouterr().err

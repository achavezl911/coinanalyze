"""CIN1-R, decisiones 1 y 2 · los 53 minutos sin fila y los que dicen 60 de antes de las celdas (cotejo COT-B, version 2), con las cifras de volumen
de la bolsa y las nuestras, desde un fichero falso de su dia: bajados, repuestos y deshechos byte a byte. El numero de operaciones se acota a 11
por minuto (la muestra llega a 262.100); el volumen, no."""
from __future__ import annotations

import csv
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from bolsas_falsas import FICHERO, PRECIO, Una, sirve
from cin1r_mundo import (  # noqa: F401 -- fixtures
    PASO,
    baja,
    bd,
    deshaz,
    dsn,
    entero,
    foto,
    guarda,
    mundo,
    op,
    poda,
    reparte,
    repon,
    suma,
    totales,
)
from test_orderflow_repone_pg import MIN, R

from app import orderflow as OF

AHORA = datetime(2026, 12, 24, 4, tzinfo=UTC)
VECINOS = (-3, -2, -1, 1, 2)


def casos() -> dict[str, dict[datetime, dict[str, tuple[bool, D, D]]]]:
    out: dict = defaultdict(lambda: defaultdict(dict))
    with (Path(__file__).parent / "fixtures/cin1r_minutos.tsv").open(encoding="utf-8") as f:
        for x in csv.DictReader(f, delimiter="\t"):
            out[x["venue"]][datetime.fromisoformat(x["minuto"] + "+00:00")][x["moneda"]] = (
                x["dice"] == "sin fila", D(x["base_nuestra"]), D(x["base_bolsa"]))
    return out


CASOS = casos()


def test_la_lista_es_la_del_cotejo():
    sin = {(v, m) for v, x in CASOS.items() for m, y in x.items() if any(z[0] for z in y.values())}
    assert len(sin) == 53 and sum(len(x) for x in CASOS.values()) == 64 and set(CASOS) == set(OF.VENUES_CELDA)
    assert all(nuestra < bolsa for x in CASOS.values() for y in x.values() for _, nuestra, bolsa in y.values())


@pytest.mark.parametrize("v", sorted(CASOS))
async def test_los_61_bajados_repuestos_y_deshechos(mundo, tmp_path, monkeypatch, v):  # noqa: F811
    minutos: dict[tuple[str, datetime], tuple[list[Una], list[Una], bool]] = {}
    segundos: dict[tuple[str, datetime], int] = {}
    for t, monedas in CASOS[v].items():
        for i, (a, (sin_fila, nuestra, bolsa)) in enumerate(monedas.items()):
            oidas = reparte(nuestra, 6, t, 2, PRECIO[a], PASO[a])
            falta = reparte(bolsa - nuestra, 5, t, 30, PRECIO[a] + PASO[a], PASO[a])
            if (t.minute + i) % 2 and len(oidas) > 2:              # la mitad pierde un trozo de en medio; la otra, hasta el final
                oidas = [x if j < 3 else Una(x.ts + timedelta(seconds=45), x.precio, x.base, x.compra) for j, x in enumerate(oidas)]
            minutos[a, t] = oidas, sorted([*oidas, *falta], key=lambda x: x.ts), sin_fila
            segundos[a, t] = 30 if oidas else 0
    for a, t in list(minutos):
        for d in VECINOS:
            if (a, t + d * MIN) not in minutos:
                x = entero(a, t + d * MIN)
                minutos[a, t + d * MIN] = x, x, True

    async def monta(cual: int) -> None:
        await mundo.execute("TRUNCATE orderflow_celda, orderflow_cobertura, orderflow_grande, orderflow_minuto, orderflow_celda_hora,"
                            " orderflow_hora_hecha, orderflow_minuto_hecha")
        for (a, t), x in minutos.items():
            await guarda(mundo, v, a, t, x[cual], None if x[2] else 60)
        await suma(mundo, {t.replace(minute=0) for _, t in minutos}, OF.ACTIVOS)
        if v == "binance_usdm":                                   # lo de otro venue en la misma hora tiene que quedarse como esta
            t = min(CASOS[v])
            await guarda(mundo, "bybit_spot", "BTC", t, entero("BTC", t))
            await suma(mundo, {t.replace(minute=0)}, OF.ACTIVOS)
        await poda(mundo, AHORA)

    with sirve(monkeypatch) as bolsas:
        for (a, _), x in minutos.items():
            bolsas.pon(v, a, x[1])
        if v not in (*FICHERO, "bitget_usdt"):                    # Coinbase y Deribit no publican fichero: sus operaciones, ya leidas
            monkeypatch.setitem(R.FUENTES, v, lambda red, _, a, ini, fin: iter([op(a, x) for x in bolsas.ops[v, a] if ini <= x.ms < fin]))
        await monta(1)
        como_enteros = await totales(mundo, v not in R.SIN_CUENTA)
        await monta(0)
        antes, red, lista = await foto(mundo), R.Red(1), {v: sorted(CASOS[v])}
        cuenta, texto = await baja(mundo, red, lista, AHORA, escribe=False)
        assert await foto(mundo) == antes and cuenta["cortos"] == len(segundos), texto
        una, otra = tmp_path / "a", tmp_path / "b"
        una.mkdir()
        otra.mkdir()
        cuenta, texto = await baja(mundo, red, lista, AHORA, carpeta=una)
        assert cuenta["bajados"] == len(segundos), texto
        assert texto.count("juzgado por su total") == len(segundos), texto
        assert {(f["symbol"], f["ts"]): f["segundos"] for f in await mundo.fetch("SELECT * FROM orderflow_cobertura")} == segundos
        assert {f["reason"] for f in await mundo.fetch("SELECT data_gap::text AS reason FROM data_gap") if "por su total" not in f["reason"]} == set()
        bajado = await foto(mundo)
        cambian = ("orderflow_cobertura", "data_gap")
        assert {t: x for t, x in bajado.items() if t not in cambian} == {t: x for t, x in antes.items() if t not in cambian}
        # Repuestos: los totales son los de haberlos oido enteros (de OKX, sin las grandes, que su fichero no da), y no se escribe una celda.
        inf, texto = await repon(mundo, red, lista, AHORA, carpeta=otra)
        assert len(inf["minutos"]) == len(segundos), texto
        assert await totales(mundo, v not in R.SIN_CUENTA) == como_enteros and not (await foto(mundo))["orderflow_celda"]
        assert {f["segundos"] for f in await mundo.fetch("SELECT segundos FROM orderflow_cobertura")} == {60}
        assert await mundo.fetchval("SELECT count(*) FROM data_gap WHERE status = 'unrecoverable'") == 0
        await deshaz(mundo, otra)
        assert await foto(mundo) == bajado
        await deshaz(mundo, una)
        assert await foto(mundo) == antes

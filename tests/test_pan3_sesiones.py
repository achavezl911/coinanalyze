"""PAN-3 · las sesiones de /flujo: Europa, de 08:00 a 17:00 de Londres; EE.UU., de 09:30 a 16:00 de Nueva York; cada una con el desfase
de SU fecha. Hasta el 2026-12-24 iban fijas a sus horas de verano (07:00-16:00Z y 13:30-20:00Z): desde el 1 de noviembre el VWAP de Nueva
York empezaba una hora antes de abrir y dejaba fuera su ultima hora.

Los bordes se comparan con tests/js/fixtures/sesiones_plazas.json, escrito a mano desde la ley de cada plaza; la pagina compara los suyos
con el mismo fichero (tests/js/flujo_perfiles.test.js). Lo servido, con una cuenta aparte desde las celdas plantadas."""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import asyncpg
import pytest

import app.orderflow_lectura as lec

PLAZAS = json.loads((Path(__file__).parent / "js/fixtures/sesiones_plazas.json").read_text(encoding="utf-8"))
DIA, HORA, MINUTO = timedelta(days=1), timedelta(hours=1), timedelta(minutes=1)
V = "binance_usdm"


def t(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


def escritas(nombre: str) -> list[tuple[datetime, datetime]]:
    """Las sesiones de los dos años segun el fichero escrito a mano."""
    tramos, dia, out = PLAZAS[nombre], date(2026, 1, 1), []
    while dia <= date.fromisoformat(PLAZAS["hasta"]):
        _, ini, fin = [x for x in tramos if x[0] <= dia.isoformat()][-1]
        out.append((t(f"{dia}T{ini}"), t(f"{dia}T{fin}")))
        dia += DIA
    return out


# --------------------------------------------------------------------------------------------- los bordes
@pytest.mark.parametrize("nombre", ["eeuu", "europa"])
def test_los_bordes_de_dos_anos_enteros_son_los_de_la_ley_de_cada_plaza(nombre):
    ses = lec.sesion_de(nombre)
    assert lec.instancias(ses, t("2026-01-01T00:00"), t("2028-01-01T00:00")) == escritas(nombre)


@pytest.mark.parametrize("nombre", ["eeuu", "europa"])
def test_borde_exacto_un_microsegundo_a_cada_lado(nombre):
    ses, uno = lec.sesion_de(nombre), timedelta(microseconds=1)
    for s, e in escritas(nombre)[1:-1]:
        assert lec.instancias(ses, s - uno, s) == [] and lec.instancias(ses, s, s + uno) == [(s, e)]
        assert lec.instancias(ses, e - uno, e) == [(s, e)] and lec.instancias(ses, e, e + uno) == []


@pytest.mark.parametrize(("nombre", "horas"), [("dia", ("00:00", 1440)), ("asia", ("00:00", 480)), ("22:00-06:00", ("22:00", 480))])
def test_lo_que_va_en_utc_no_se_mueve_con_ningun_cambio_de_hora(nombre, horas):
    ses, sale = lec.sesion_de(nombre), []
    for s, e in lec.instancias(ses, t("2026-01-02T00:00"), t("2028-01-01T00:00")):
        sale.append((f"{s:%H:%M}", int((e - s) // MINUTO)))
    assert set(sale) == {horas}


# --------------------------------------------------------------------------------------------- lo servido
@pytest.fixture
async def conn(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    # 2027 aun no ha llegado: con el reloj de verdad, sus minutos no se dan por cerrados y su cobertura no se cuenta
    monkeypatch.setattr(lec, "_ahora", lambda: t("2028-01-01T00:00"))
    monkeypatch.setattr(lec, "_cerrado", lambda _ahora: t("2028-01-01T00:00"))
    c = await asyncpg.connect(dsn)
    try:
        for tabla in ("orderflow_celda", "orderflow_cobertura"):
            await c.execute(f"CREATE TEMP TABLE {tabla} (LIKE public.{tabla} INCLUDING DEFAULTS)")
        yield c
    finally:
        await c.close()


async def _planta(conn, desde: datetime, hasta: datetime, cada: timedelta = 10 * MINUTO) -> dict[datetime, tuple[int, int]]:
    """Una operacion de compra cada diez minutos, a un precio y con una cantidad distintos: {minuto: (nivel, cantidad)}."""
    filas, m, k = {}, desde, 0
    while m < hasta:
        filas[m] = (100000 + 10 * (k * 7 % 40), 1 + k % 5)
        m, k = m + cada, k + 1
    await conn.executemany("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,0,$5,0,1,0)",
                           [(m, V, Decimal(n), Decimal(q), Decimal(n * q)) for m, (n, q) in filas.items()])
    await conn.executemany("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,1,true)",
                           [(m, V) for m in filas])
    return filas


async def _pide(conn, ruta: str, nombre: str, desde: datetime, hasta: datetime, **mas) -> dict:
    return await getattr(lec, ruta)(conn, symbol="BTC", desde=lec.iso(desde), hasta=lec.iso(hasta), sesion=nombre, venues=V, **mas)


# El cambio de Nueva York (1 de noviembre) y el de Londres (25 de octubre), con dias a cada lado.
CASOS = [("eeuu", "2026-10-30T00:00", "2026-11-04T00:00"), ("eeuu", "2027-03-12T00:00", "2027-03-17T00:00"),
         ("europa", "2026-10-23T00:00", "2026-10-28T00:00"), ("europa", "2027-03-26T00:00", "2027-03-31T00:00")]


@pytest.mark.parametrize(("nombre", "desde", "hasta"), CASOS)
async def test_perfil_vwap_y_tpo_suman_justo_lo_de_su_sesion_a_los_dos_lados_del_cambio(conn, nombre, desde, hasta):
    a, b = t(desde), t(hasta)
    filas = await _planta(conn, a, b)
    suyas = [(s, e) for s, e in escritas(nombre) if s < b and e > a]
    assert len({s.time() for s, _ in suyas}) == 2, "la ventana tiene que cruzar un cambio de hora"
    d = await _pide(conn, "sesiones", nombre, a, b, paso=None, unidad=None)
    v = await _pide(conn, "vwap", nombre, a, b, marco="15m")
    p = await _pide(conn, "tpo", nombre, a, b, paso="10")
    for lista in (d["sesiones"], v["sesiones"], p["sesiones"]):
        assert [(t(x["inicio"][:-1]), t(x["fin"][:-1])) for x in lista] == suyas
    for (s, e), x, y, z in zip(suyas, d["sesiones"], v["sesiones"], p["sesiones"], strict=True):
        dentro = {m: f for m, f in filas.items() if s <= m < e}
        assert Decimal(x["total"]) == sum(q for _, q in dentro.values()) and x["operaciones"] == len(dentro)
        assert x["cobertura"]["minutos_con_fila"] == y["cobertura"]["minutos_con_fila"] == z["cobertura"]["minutos_con_fila"] == len(dentro)
        medio = Decimal(sum(n * q for n, q in dentro.values())) / sum(q for _, q in dentro.values())
        assert Decimal(y["puntos"][-1]["vwap"]) == medio.quantize(Decimal(d["paso_base"]) / 100)
        assert t(y["puntos"][0]["ts"][:-1]) == s and t(y["puntos"][-1]["ts"][:-1]) == e - 15 * MINUTO
        medias = [{n for m, (n, _) in dentro.items() if s + 30 * k * MINUTO <= m < s + 30 * (k + 1) * MINUTO}
                  for k in range((e - s) // (30 * MINUTO))]
        assert [(Decimal(q["lo"]), Decimal(q["hi"])) for q in z["periodos"]] == [(min(ns), max(ns)) for ns in medias]
    ses = d["sesion"]  # las horas que se dicen, las de la ultima
    assert (ses["inicio"], ses["fin"]) == (f"{suyas[-1][0]:%H:%M}", f"{suyas[-1][1]:%H:%M}") and ses == v["sesion"] == p["sesion"]


async def test_lo_que_se_opero_en_la_hora_de_antes_de_abrir_no_entra_en_el_vwap_de_nueva_york(conn):
    """El caso del revisor: el 24 de diciembre se abre a las 14:30Z y se cierra a las 21:00Z."""
    for hora, nivel in (("13:30", 90000), ("14:29", 90000), ("14:30", 100000), ("20:59", 100020), ("21:00", 90000)):
        await conn.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,1,0,$3,0,1,0)", t(f"2026-12-23T{hora}"), V, Decimal(nivel))
    d = await _pide(conn, "vwap", "eeuu", t("2026-12-23T12:00"), t("2026-12-23T22:00"), marco="1h")
    s, = d["sesiones"]
    assert (s["inicio"], s["fin"], s["puntos"][-1]["vwap"]) == ("2026-12-23T14:30:00.000Z", "2026-12-23T21:00:00.000Z", "100010")
    assert (d["sesion"]["inicio"], d["sesion"]["fin"], d["sesion"]["minutos"]) == ("14:30", "21:00", 390)


async def test_sin_ninguna_sesion_en_la_ventana_se_dicen_las_horas_de_la_ultima(conn):
    d = await _pide(conn, "sesiones", "eeuu", t("2026-11-01T02:00"), t("2026-11-01T05:00"), paso=None, unidad=None)
    assert d["sesiones"] == [] and d["compuesto"] is None
    assert (d["sesion"]["inicio"], d["sesion"]["fin"]) == ("13:30", "20:00")  # la del 31 de octubre, aun de verano
    d = await _pide(conn, "sesiones", "eeuu", t("2026-11-01T14:29"), t("2026-11-01T14:31"), paso=None, unidad=None)
    assert [s["inicio"] for s in d["sesiones"]] == ["2026-11-01T14:30:00.000Z"] and d["sesion"]["inicio"] == "14:30"


@pytest.mark.parametrize(("nombre", "hasta"), [("eeuu", "2026-11-05T14:30"), ("europa", "2026-10-29T08:00"), ("eeuu", "2026-12-23T14:30")])
async def test_las_siete_ultimas_caben_tambien_la_semana_en_que_se_atrasa_la_hora(conn, nombre, hasta):
    b = t(hasta)  # la hora en que abre: la ultima que empieza ANTES es la de la vispera, y siete atras son siete dias y una hora
    siete = [x for x in escritas(nombre) if x[0] < b][-7:]
    d = await _pide(conn, "sesiones", nombre, siete[0][0], b, paso=None, unidad=None)
    assert [t(s["inicio"][:-1]) for s in d["sesiones"]] == [s for s, _ in siete]
    with pytest.raises(lec.Peticion, match="7 dias"):  # un minuto mas atras, no: ni la ventana ni la octava sesion
        await _pide(conn, "sesiones", nombre, siete[0][0] - MINUTO, b, paso=None, unidad=None)
    with pytest.raises(lec.Peticion, match="7 dias"):
        await _pide(conn, "sesiones", "dia", b - 7 * DIA - MINUTO, b, paso=None, unidad=None)


@pytest.mark.parametrize(("hora", "suyo"), [("12:59", False), ("13:30", True), ("19:59", True), ("20:00", False)])
async def test_un_minuto_repuesto_solo_se_dice_si_cae_dentro_de_una_sesion(conn, monkeypatch, hora, suyo):
    """El minuto en que cierra Nueva York ya no es de la sesion: ni se le resta nada ni la respuesta habla de el."""
    async def repuestos(*_):
        return [{"ts": t(f"2026-10-27T{hora}"), "venue": "okx_swap"}]

    monkeypatch.setattr(lec, "_ajenos", repuestos)
    d = await _pide(conn, "sesiones", "eeuu", t("2026-10-27T00:00"), t("2026-10-29T00:00"), paso=None, unidad=None)
    assert (d["sesiones"][0]["inicio"], d["sesiones"][0]["fin"]) == ("2026-10-27T13:30:00.000Z", "2026-10-27T20:00:00.000Z")
    assert ("se repusieron" in d["que"]) is suyo

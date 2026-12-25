"""Mapa del libro: la matriz servida frente a una cuenta foto a foto, sin SQL de agregacion."""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

import app.api as api
from app.libro import FOTO_SQL, VENUES
from app.orderflow_lectura import iso, texto


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global INICIO
    INICIO = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


CORTO, LARGO = list(VENUES)[:2]
RUTA = "/api/libro/mapa"


def hora(s):
    return iso(INICIO + timedelta(seconds=s))


@pytest.fixture
async def mapa(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("CREATE TEMP TABLE libro_foto (LIKE public.libro_foto INCLUDING ALL)")
        monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(conn)), raising=False)
        monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                    headers={"X-Internal-Token": "t"}) as cliente:
            yield conn, cliente
    finally:
        await conn.close()


def foto(s, venue, precio, compras, ventas):
    ts = INICIO + timedelta(seconds=s)
    return ts, venue, "BTC", ts, precio + 1, precio + 11, 10, precio, compras, precio + 10, ventas, 1, 99999


def referencia(filas, segundos, paso, estadistica):
    velas = []
    for inicio in range(0, 120, segundos):
        fotos = Counter({CORTO: 0, LARGO: 0})
        por_foto = defaultdict(list)  # venue -> una por foto: {nivel: {lado: usd}}
        for ts, venue, _, _, _, _, fino, compra, compras, venta, ventas, *_ in filas:
            if not inicio <= (ts - INICIO).total_seconds() < inicio + segundos:
                continue
            fotos[venue] += 1
            # L36 (Z4-15): `ultimo` es la ultima foto del venue en la vela, no el ultimo valor que tuvo cada nivel
            if estadistica == "ultimo" and any(f[1] == venue and ts < f[0] < INICIO + timedelta(seconds=inicio + segundos)
                                               for f in filas):
                continue
            suya = {}
            for lado, mejor, qs, signo in (("compra", compra, compras, -1), ("venta", venta, ventas, 1)):
                importes = {mejor + signo * i * fino: q * (mejor + signo * i * fino + fino // 2)
                            for i, q in enumerate(qs)}
                for nivel in {n // paso * paso for n in importes}:
                    # El extremo profundo debe estar en la escalera. Hacia el mejor se conoce el resto vacio.
                    if (nivel if signo < 0 else nivel + paso - fino) not in importes:
                        continue
                    suya.setdefault(nivel, {})[lado] = sum(x for n, x in importes.items() if nivel <= n < nivel + paso)
            if suya:
                por_foto[venue].append(suya)
        conocidos = {v: set().union(*fs) for v, fs in por_foto.items()}
        niveles = []
        for nivel in sorted(set().union(*conocidos.values())):
            celda = {"nivel": str(nivel), "n": sum(nivel in ns for ns in conocidos.values())}
            medidas = {"compra": [], "venta": []}
            for fs in por_foto.values():
                suyas = [f[nivel] for f in fs if nivel in f]
                if not suyas:
                    continue
                if estadistica != "media":  # PAN-3: el maximo es el de una foto, no el de cada lado por su cuenta
                    suyas = [max(suyas, key=lambda x: sum(x.values()))]
                llegan = sum(min(f) <= nivel <= max(f) for f in fs) if estadistica == "media" else 1
                for lado, xs in medidas.items():
                    if any(lado in x for x in suyas):
                        xs.append(sum(x.get(lado, Decimal(0)) for x in suyas) / Decimal(llegan))
            for lado, xs in medidas.items():
                celda[lado + "_usd"] = sum(xs) if xs else None
            if celda["compra_usd"] or celda["venta_usd"]:
                for clave in ("compra_usd", "venta_usd"):
                    if celda[clave] is not None:
                        celda[clave] = texto(celda[clave].quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))
                niveles.append(celda)
        cubre, tramos = {}, {}
        for v, fs in por_foto.items():  # REV-2: nivel a nivel, lo que vio cada foto entre sus dos extremos
            vistos = [set(range(min(f), max(f) + 1, paso)) for f in fs]
            alguna, trozos = sorted(set().union(*vistos)), []
            for n in alguna:
                if trozos and trozos[-1][1] == n - paso:
                    trozos[-1][1] = n
                else:
                    trozos.append([n, n])
            comun = set.intersection(*vistos) if len(vistos) == fotos[v] or estadistica == "ultimo" else set()
            if comun != set(alguna):  # si todas vieron lo mismo, lo dice cubre
                tramos[v] = {"alguna": [[str(a), str(b)] for a, b in trozos],
                             "todas": [str(min(comun)), str(max(comun))] if comun else None}
            a, b = next(t for t in trozos if t[0] <= min(vistos[-1]) <= t[1])
            cubre[v] = {"desde": str(a), "hasta": str(b)}
        estado = "HECHO" if min(fotos.values()) >= 0.9 * (segundos // 5) else "FALTA DATO"
        velas.append({"ts": hora(inicio), "estado": estado, "fotos": dict(fotos), "fotos_esperadas": segundos // 5,
                      "cubre": cubre, "tramos": tramos, "niveles": niveles})
    return velas


@pytest.mark.parametrize(("marco", "segundos"), [("5s", 5), ("1m", 60)])
@pytest.mark.parametrize("paso", [10, 40])
@pytest.mark.parametrize("estadistica", ["media", "maximo", "ultimo"])
async def test_matriz(mapa, marco, segundos, paso, estadistica):
    conn, cliente = mapa
    filas = []
    for i in range(24):
        for j, (venue, largo) in enumerate(((CORTO, 13), (LARGO, 21))):
            if i == 8 and venue == CORTO:
                continue
            qs = [Decimal((i + k + j) % 5) / 100000 for k in range(largo)]
            filas.append(foto(i * 5, venue, 81000 + 10 * ((3 * i + j) % 7), qs, qs[::-1]))
    await conn.executemany(FOTO_SQL, filas[::-1])
    r = await cliente.get(RUTA, params=dict(symbol="BTC", desde=hora(0), hasta=hora(120), marco=marco,
                                            paso=paso, venues=f"{LARGO},{CORTO}", estadistica=estadistica))
    assert r.status_code == 200, r.text
    d = r.json()
    for vela in d["velas"]:
        for celda in vela["niveles"]:
            for clave in ("compra_usd", "venta_usd"):
                if celda[clave] is not None:
                    assert len(celda[clave].partition(".")[2]) <= 2
    assert d["velas"] == referencia(filas, segundos, paso, estadistica)
    assert d["celdas"] == sum(len(v["niveles"]) for v in d["velas"])
    assert d["estadistica"] == estadistica and d["cada_s"] == 5 and d["paso_base"] == "10"
    assert d["dato_desde"] == hora(0) and d["ultimo_dato"] == hora(115)


async def test_centavo_tras_sumar_venues(mapa):
    conn, cliente = mapa
    qs = [Decimal("0.0005")]
    await conn.executemany(FOTO_SQL, [foto(0, v, 81000, qs, qs) for v in (CORTO, LARGO)])
    r = await cliente.get(RUTA, params=dict(symbol="BTC", desde=hora(0), hasta=hora(60), venues=f"{CORTO},{LARGO}"))
    assert r.status_code == 200, r.text
    compra, venta = r.json()["velas"][0]["niveles"]
    assert compra["compra_usd"] == "81"  # 81.005
    assert venta["venta_usd"] == "81.02"  # 81.015
    assert "centavo" in r.json()["unidad"]


async def test_ausencia_y_tramos(mapa):
    conn, cliente = mapa
    await conn.executemany(FOTO_SQL, [foto(-5, LARGO, 81000, [1], [1])] +
                           [foto(s, CORTO, 81000, [1, 0], [2]) for s in range(0, 120, 5)] +
                           [foto(180, CORTO, 81000, [3], [1])])
    params = dict(symbol="BTC", desde=hora(0), hasta=hora(180), venues=f"{CORTO},{LARGO}")
    r = await cliente.get(RUTA, params=params)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["estadistica"] == "media" and d["paso"] == "10"
    assert d["estado"] == {"velas_hecho": 0, "velas_falta_dato": 3}
    tramo, = d["tramos_sin_dato"]
    assert tramo["desde"] == hora(0) and tramo["hasta"] == hora(180) and tramo["motivo"]
    assert d["dato_desde"] == hora(-5) and d["ultimo_dato"] == hora(180)
    a, b, c = d["velas"]
    assert a["estado"] == "FALTA DATO" and a["fotos"] == {CORTO: 12, LARGO: 0}
    assert a["cubre"] == {CORTO: {"desde": "80990", "hasta": "81010"}}
    assert a["niveles"] == b["niveles"] == [
        {"nivel": "81000", "compra_usd": "81005", "venta_usd": None, "n": 1},
        {"nivel": "81010", "compra_usd": None, "venta_usd": "162030", "n": 1}]
    assert c["niveles"] == [] and c["cubre"] == {}


async def test_umbral_y_marcas_fuera_de_la_muestra(mapa):
    conn, cliente = mapa
    await conn.executemany(FOTO_SQL, [foto(-5, LARGO, 81000, [1], [1]), foto(600, LARGO, 81000, [1], [1])] +
                           [foto(s, CORTO, 81000, [1], [1]) for s in (*range(0, 270, 5), *range(300, 565, 5))])
    r = await cliente.get(RUTA, params=dict(symbol="BTC", desde=hora(0), hasta=hora(600), venues=CORTO, marco="5m"))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["dato_desde"] == hora(-5) and d["ultimo_dato"] == hora(560)
    assert [(v["fotos"][CORTO], v["estado"]) for v in d["velas"]] == [(54, "HECHO"), (53, "FALTA DATO")]
    assert d["tramos_sin_dato"][0]["desde"] == hora(300)


async def test_sin_fotos_y_venues_por_omision(mapa):
    _, cliente = mapa
    r = await cliente.get(RUTA, params=dict(symbol="SOL", desde=hora(0), hasta=hora(60), marco="30s"))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["dato_desde"] is d["ultimo_dato"] is d["edad_s"] is None
    assert d["paso"] == "0.02" and d["venues"] == list(VENUES)
    assert d["celdas"] == 0 and d["estado"] == {"velas_hecho": 0, "velas_falta_dato": 2}
    assert d["velas"][0]["fotos"] == dict.fromkeys(VENUES, 0)


@pytest.mark.parametrize(("minutos", "cada"), [(250, 5), (251, 10), (501, 15), (1100, 30)])
async def test_muestreo(mapa, minutos, cada):
    conn, cliente = mapa
    await conn.executemany(FOTO_SQL, [foto(s, CORTO, 81000, [s + 1], [1]) for s in range(0, 60, 5)])
    r = await cliente.get(RUTA, params=dict(symbol="BTC", desde=hora(0), hasta=hora(minutos * 60), venues=CORTO))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["cada_s"] == cada and d["tope_fotos"] == 3000
    assert d["ultimo_dato"] == hora(55)
    vela = d["velas"][0]
    assert vela["fotos"][CORTO] == vela["fotos_esperadas"] == 60 // cada
    assert Decimal(vela["niveles"][0]["compra_usd"]) == 81005 * (1 + Decimal(60 - cada) / 2)


@pytest.mark.parametrize(("cambios", "motivo"), [
    ({"hasta": 334 * 60}, "3000"), ({"hasta": 1501 * 60}, "1500"),
    ({"desde": 5}, "borde"), ({"marco": "15s", "hasta": 50}, "borde"),
    ({"paso": "15"}, "multiplo"), ({"marco": "10s"}, "marco"), ({"estadistica": "suma"}, "estadistica"),
    ({"hasta": 8 * 86400, "marco": "1d"}, "7 dias"), ({"desde": ""}, "desde")])
async def test_rechazos(mapa, cambios, motivo):
    _, cliente = mapa
    cambios = {q: hora(v) if isinstance(v, int) else v for q, v in cambios.items()}  # segundos desde INICIO
    r = await cliente.get(RUTA, params={"symbol": "BTC", "desde": hora(0), "hasta": hora(60), **cambios})
    assert r.status_code == 422 and motivo in r.json()["detail"]


async def test_tope_celdas(mapa):
    conn, cliente = mapa
    await conn.executemany(FOTO_SQL, [foto(s, CORTO, 81000, [1] * 80, [1] * 80) for s in range(0, 313 * 5, 5)])
    r = await cliente.get(RUTA, params=dict(symbol="BTC", desde=hora(0), hasta=hora(313 * 5), marco="5s", venues=CORTO))
    assert r.status_code == 422 and "50000" in r.json()["detail"]

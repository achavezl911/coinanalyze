"""T33 · La lambda de futuros y spot (app/impacto_flujo.py): series hechas a mano con la respuesta conocida, y la lectura
sobre minutos, marcas, coberturas, velas y huecos plantados."""

from __future__ import annotations

import os
import random
from datetime import UTC, datetime, timedelta

import asyncpg
import numpy as np
import pytest

from app import impacto_flujo as I
from app.orderflow import VENUES_CELDA, VENUES_SPOT

MIN = timedelta(minutes=1)
US = timedelta(microseconds=1)
FIN = datetime(2026, 11, 20, 14, tzinfo=UTC)
AHORA = FIN + timedelta(minutes=20)
RUTA = "/" + "api" + "/impacto-flujo"
PERP = "BTCUSDT_PERP.A"
N = I.BLOQUES_DIA


def serie(futuros, spot, bp, fuera=(), inicio=FIN - I.DIA):
    """Bloques validos con esos flujos (millones) y esos movimientos (pb)."""
    return {i: {"ts": inicio + i * I.BLOQUE, "abre": 100.0, "cierra": 100 * (1 + m / 1e4), "bp": m, "futuros": f, "spot": s}
            for i, (f, s, m) in enumerate(zip(futuros, spot, bp, strict=True)) if i not in fuera}


def ruidosa(semilla, lam=0.5, lam_spot=3.0, ordenada=0.0, n=N, rho=0.4):
    """Movimiento = ordenada + lam·futuros + lam_spot·spot + ruido con memoria entre bloques."""
    a = random.Random(semilla)
    f, s = [a.gauss(0, 20) for _ in range(n)], [a.gauss(0, 2) for _ in range(n)]
    e, bp = 0.0, []
    for x, y in zip(f, s, strict=True):
        e = rho * e + a.gauss(0, 6)
        bp.append(ordenada + lam * x + lam_spot * y + e)
    return f, s, bp


# ---------------------------------------------------------------------------------------------- la regresion
def test_recupera_la_lambda_conocida_y_su_ordenada():
    f, s, bp = ruidosa(1, ordenada=0)
    sin, _ = I.lambdas(serie(f, s, bp))
    con, _ = I.lambdas(serie(f, s, [m + 7 for m in bp]))
    j = sin["conjunta"]
    assert j["futuros"]["ic95"][0] < 0.5 < j["futuros"]["ic95"][1] and j["spot"]["ic95"][0] < 3 < j["spot"]["ic95"][1]
    assert sin["futuros"]["ic95"][0] < 0.5 < sin["futuros"]["ic95"][1]
    assert not sin["futuros"]["contiene_cero"] and sin["futuros"]["n_bloques"] == N
    # una deriva de 7 pb por bloque va a la ordenada y a nada mas
    assert con["futuros"]["bp_por_musd"] == sin["futuros"]["bp_por_musd"] and con["futuros"]["r2"] == sin["futuros"]["r2"]
    assert con["futuros"]["ordenada_bp"] - sin["futuros"]["ordenada_bp"] == pytest.approx(7, abs=2e-4)


def test_el_intervalo_cubre_la_verdad_las_veces_que_dice():
    """200 series con flujo y ruido con memoria: el robusto cubre cerca del 95 %; el clasico se queda corto."""
    robusto = clasico = 0
    for semilla in range(200):
        a = random.Random(semilla)
        f, e, xs, ys = 0.0, 0.0, [], []
        for _ in range(N):
            f, e = 0.7 * f + a.gauss(0, 10), 0.7 * e + a.gauss(0, 5)
            xs.append(f)
            ys.append(0.5 * f + e)
        aj = I.ajusta(ys, {"futuros": xs})
        aparte = abs(aj["pendientes"]["futuros"] - 0.5)
        robusto += aparte <= I.Z95 * I.error_robusto(list(range(N)), aj, "futuros")
        clasico += aparte <= I.Z95 * aj["sigma"] / aj["propia"]["futuros"] ** 0.5
    assert robusto >= 176, robusto  # 88 %: Newey-West cubre algo menos que lo nominal con esta memoria
    assert clasico <= robusto - 15, (clasico, robusto)


@pytest.mark.parametrize("dos", [False, True])
def test_igual_que_la_formula_de_matrices(dos):
    """La pendiente, el error de Newey-West con bloques que faltan y la pendiente sin cada bloque, contra algebra directa."""
    f, s, bp = ruidosa(3)
    v = serie(f, s, bp, fuera={0, 10, 11, 57, 200, 287})
    ind, y = list(v), np.array([b["bp"] for b in v.values()])
    xs = {k: [b[k] for b in v.values()] for k in (("futuros", "spot") if dos else ("spot",))}
    X = np.column_stack([np.ones(len(y)), *xs.values()])
    inv = np.linalg.inv(X.T @ X)
    beta = inv @ X.T @ y
    e = y - X @ beta
    G = np.zeros((N, X.shape[1]))  # los que faltan aportan 0, en su sitio del reloj
    G[ind] = X * e[:, None]
    S = G.T @ G
    ancho = I.retardos(len(y))
    for lag in range(1, ancho + 1):
        C = G[lag:].T @ G[:-lag]
        S += (1 - lag / (ancho + 1)) * (C + C.T)
    V = inv @ S @ inv * len(y) / (len(y) - X.shape[1])
    aj = I.ajusta(list(y), xs)
    assert aj["ordenada"] == pytest.approx(beta[0]) and aj["r2"] == pytest.approx(1 - e @ e / ((y - y.mean()) ** 2).sum())
    servidas, _ = I.lambdas(v)
    for j, k in enumerate(xs, 1):
        assert aj["pendientes"][k] == pytest.approx(beta[j])
        assert I.error_robusto(ind, aj, k) == pytest.approx(V[j, j] ** 0.5)
        sin = [np.linalg.lstsq(np.delete(X, i, 0), np.delete(y, i), rcond=None)[0][j] for i in range(len(y))]
        peor = max(range(len(y)), key=lambda i: abs(sin[i] - beta[j]))  # noqa: B023
        d = (servidas["conjunta"][k] if dos else servidas[k])["bloque_que_mas_pesa"]
        assert d["desde"] == I.iso(list(v.values())[peor]["ts"])
        assert d["bp_por_musd_sin_el"] == pytest.approx(sin[peor], abs=1e-4)


def test_un_bloque_enorme_se_dice_y_no_se_recorta():
    """600 M en un bloque que no movio el precio, contra bloques de 20 M: tumba la pendiente de 0,5 a menos de 0,1. No se recorta;
    la respuesta senala el bloque y lo que valdria sin el."""
    f, s, bp = ruidosa(5, lam_spot=0)
    limpio, _ = I.lambdas(serie(f, s, bp, fuera={100}))
    f[100], bp[100] = 600.0, 0.0
    r, _ = I.lambdas(serie(f, s, bp))
    c = r["futuros"]
    assert limpio["futuros"]["bp_por_musd"] == pytest.approx(0.5, abs=0.06) and 0 < c["bp_por_musd"] < 0.15
    assert c["bloque_que_mas_pesa"] == {"desde": I.iso(FIN - I.DIA + 100 * I.BLOQUE), "neto_musd": 600.0, "movimiento_bp": 0.0,
                                        "bp_por_musd_sin_el": limpio["futuros"]["bp_por_musd"]}


def test_si_un_solo_bloque_trae_todo_el_flujo_sin_el_no_hay_pendiente():
    f = [0.0] * N
    f[7] = 50.0
    r, _ = I.lambdas(serie(f, [0.0] * N, [1.0, -1.0] * (N // 2)))
    assert r["futuros"]["bloque_que_mas_pesa"]["bp_por_musd_sin_el"] is None


@pytest.mark.parametrize("valor", [0.0, 3.7])
def test_flujo_sin_variacion_no_da_pendiente(valor):
    f, s, bp = ruidosa(6)
    v = serie([valor] * N, s, bp)
    r, aj = I.lambdas(v)
    assert r["futuros"]["bp_por_musd"] is None and "no vario" in r["futuros"]["motivo"]
    assert r["conjunta"]["futuros"] is None and r["conjunta"]["spot"] is None and "futuros" in r["conjunta"]["motivo"]
    assert r["spot"]["bp_por_musd"] is not None
    a = I.absorcion(v, aj, r, FIN)
    assert a["futuros"]["residuo_sigmas"] is None and a["futuros"]["motivo"] == r["futuros"]["motivo"]
    assert a["spot"]["residuo_sigmas"] is not None


def test_dos_flujos_a_la_par_no_se_reparten():
    f, _, bp = ruidosa(7)
    r, _ = I.lambdas(serie(f, [x / 10 for x in f], bp))
    assert "a la par" in r["conjunta"]["motivo"] and r["futuros"]["bp_por_musd"] and r["spot"]["bp_por_musd"]


def test_precio_quieto_no_es_un_r2():
    f, s, _ = ruidosa(8)
    r, aj = I.lambdas(serie(f, s, [0.0] * N))
    assert r["futuros"]["bp_por_musd"] == 0 and r["futuros"]["r2"] is None and r["futuros"]["contiene_cero"]
    assert "no explica" in r["futuros"]["lectura"]
    a = I.absorcion(serie(f, s, [0.0] * N), aj, r, FIN)["futuros"]
    assert a["residuo_sigmas"] is None and "no hay sigma" in a["motivo"]


def test_un_flujo_que_no_explica_lo_dice():
    f, s, bp = ruidosa(9, lam=0.0, lam_spot=3)
    r, _ = I.lambdas(serie(f, s, bp))
    assert r["futuros"]["contiene_cero"] and r["futuros"]["lectura"] == "futuros: " + I.NO_EXPLICA
    assert not r["spot"]["contiene_cero"] and "por cada millon neto" in r["spot"]["lectura"]


# ------------------------------------------------------------------------------------------- umbrales y comparacion
def test_borde_del_70_por_ciento():
    assert not I.basta(201, N) and I.basta(202, N) and I.basta(7, 10) and not I.basta(0, 0)


@pytest.mark.parametrize("n, estado", [(0, I.SIN_CALIBRAR), (19, I.SIN_CALIBRAR), (20, "calibrado")])
def test_borde_de_los_20_dias(n, estado):
    c = I.comparacion(5.0, [float(i) for i in range(n)])
    assert c["n_dias"] == n and c["estado"] == estado and (c["percentil"] is None) == (n < 20)
    if n == 20:  # 0..5 son iguales o menores: 6 de 20
        assert c["percentil"] == 30.0 and c["mediana"] == 9.5
    else:
        assert str(n) in c["motivo"]
    assert I.comparacion(None, [1.0] * 25)["percentil"] is None


def test_un_dia_con_menos_del_70_no_entra_en_la_comparacion():
    f, s, bp = ruidosa(10, n=2 * N)
    assert [len(x) for x in I.pendientes_por_dia(serie(f, s, bp), 2).values()] == [2] * 4
    assert [len(x) for x in I.pendientes_por_dia(serie(f, s, bp, fuera=range(86)), 2).values()] == [2] * 4
    assert [len(x) for x in I.pendientes_por_dia(serie(f, s, bp, fuera=range(87)), 2).values()] == [1] * 4


# ---------------------------------------------------------------------------------------------------- absorcion
def absorbe(ultima_f, ultima_bp, lam=0.5):
    a = random.Random(4)
    f = [a.gauss(0, 20) for _ in range(N - 12)] + [ultima_f] * 12
    bp = [lam * x + a.gauss(0, 6) for x in f[:-12]] + [ultima_bp] * 12
    v = serie(f, [a.gauss(0, 2) for _ in range(N)], bp)
    r, aj = I.lambdas(v)
    return I.absorcion(v, aj, r, FIN), r, aj, v


def test_absorcion_es_lo_real_menos_lambda_por_flujo_en_sigmas_de_una_hora():
    a, r, aj, v = absorbe(5.0, 0.0)
    x, sigma = a["futuros"], (sum(e * e for e in aj["futuros"]["residuos"]) / (N - 2) * 12) ** 0.5
    pend = aj["futuros"]["pendientes"]["futuros"]
    assert x["neto_musd"] == 60 and a["movimiento_bp"] == 0
    assert x["habitual_bp"] == pytest.approx(pend * 60, abs=0.005) and x["residuo_bp"] == pytest.approx(-pend * 60, abs=0.005)
    assert x["residuo_sigmas"] == pytest.approx(-pend * 60 / sigma, abs=0.005) and x["calibracion"] == "SIN CALIBRAR"
    assert x["n_bloques"] == N
    assert x["frase"] == ("En futuros entraron 60,00 M USD netos de compra y el precio no se movio; lo habitual eran "
                          f"+{pend * 60:.1f} pb".replace(".", ","))


def test_las_frases_dicen_el_signo_de_lo_que_paso():
    assert I._frase("spot", -1.234, -8.06, -3.0, False) == (
        "En spot entraron 1,23 M USD netos de venta y el precio bajo 8,1 pb; lo habitual eran -3,0 pb")
    assert I._frase("spot", 0.001, 4.0, 0.001, True) == (
        "En spot el flujo neto fue de 0,00 M USD y el precio subio 4,0 pb; lo habitual eran 0,0 pb (" + I.NO_EXPLICA + ")")


def test_sin_la_hora_entera_no_hay_absorcion():
    f, s, bp = ruidosa(12)
    for fuera, hay in (({N - 13}, True), ({N - 12}, False), ({N - 1}, False)):
        v = serie(f, s, bp, fuera=fuera)
        r, aj = I.lambdas(v)
        a = I.absorcion(v, aj, r, FIN)
        assert (a["movimiento_bp"] is not None) == hay == (a["futuros"]["residuo_sigmas"] is not None)
        assert hay or "11 de sus 12" in a["spot"]["motivo"]


# ---------------------------------------------------------------------------------------------- la lectura, en Postgres
@pytest.fixture
async def base(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    monkeypatch.setattr(I, "_COMPARA_CACHE", {})
    try:
        for t in ("orderflow_minuto", "orderflow_minuto_hecha", "orderflow_hora_hecha", "orderflow_cobertura", "ohlcv", "data_gap"):
            await conn.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING ALL)")
        yield conn
    finally:
        await conn.close()


async def siembra(conn, semilla=21, fin=FIN, lam=0.5, lam_spot=3.0, reves=False):
    """24 h de nueve venues, cobertura, velas y marcas. El flujo de cada bloque va en dos venues y dos minutos."""
    f, s, bp = ruidosa(semilla, lam, lam_spot)
    minutos, oidos, velas, precio = [], [], [], 50_000.0
    for i in range(N * 5):
        ts, b = fin - I.DIA + i * MIN, i // 5
        for v in VENUES_CELDA:
            x = {("binance_usdm", 0): 0.75 * f[b], ("deribit_perp", 4): 0.25 * f[b], ("coinbase_spot", 1): 1.5 * s[b],
                 ("okx_spot", 3): -0.5 * s[b]}.get((v, i % 5), 0.0) * 1e6
            minutos.append((ts, v, "BTC", max(x, 0) + 1000, max(-x, 0) + 1000, 1, 1, 1, 1, 0, 0, 0, 0, None))
            oidos.append((ts, v, "BTC", 60, 2, True))
        abre = precio * (1 + bp[b] / 1e4 * (i % 5) / 5)
        cierra = precio * (1 + bp[b] / 1e4 * (i % 5 + 1) / 5)
        velas.append((ts, PERP, "1min", abre, max(abre, cierra), min(abre, cierra), cierra, 10.0, 5.0, 2, 1))
        if i % 5 == 4:
            precio = cierra
    orden = -1 if reves else 1
    await conn.copy_records_to_table("orderflow_minuto", records=minutos[::orden])
    await conn.copy_records_to_table("orderflow_cobertura", records=oidos[::orden],
                                     columns=["ts", "venue", "symbol", "segundos", "operaciones", "definitivo"])
    await conn.copy_records_to_table("ohlcv", records=velas[::orden], columns=[
        "ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx"])
    await conn.executemany("INSERT INTO orderflow_minuto_hecha(ts, symbol, hecha, filas) VALUES ($1, 'BTC', $2, 540)", [
        (fin - I.DIA + h * I.HORA, fin - I.DIA + h * I.HORA + timedelta(minutes=71)) for h in range(24)][::orden])
    return f, s, bp






TARDE = FIN + timedelta(minutes=80)




async def test_un_bloque_oido_entero_y_sin_operaciones_es_flujo_cero(base):
    await siembra(base)
    t = FIN - timedelta(hours=5)
    await base.execute("DELETE FROM orderflow_minuto WHERE venue = ANY ($1) AND ts >= $2 AND ts < $3", list(VENUES_SPOT), t, t + I.BLOQUE)
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, TARDE)
    assert c["bloques_validos"] == N and v[19 * 12]["spot"] == 0 and v[19 * 12]["futuros"] != 0


async def test_pasada_la_poda_vale_el_minuto_sin_fila_de_cobertura(base):
    """La poda solo borra las filas de 60 s: la que queda, de 59, sigue dejando fuera su bloque."""
    await siembra(base)
    limite = FIN - timedelta(hours=10)
    ahora = limite + timedelta(days=30)
    await base.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE venue = 'okx_spot' AND ts = $1", FIN - timedelta(hours=20))
    await base.execute("DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < $1", limite)
    await base.execute("DELETE FROM orderflow_minuto WHERE venue = 'okx_spot' AND ts = $1", FIN - timedelta(hours=15))
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, ahora)
    assert N - len(v) == c["fuera"]["total"] == c["fuera"]["por_venue"]["okx_spot"] == 2
    await base.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", limite)  # el primer minuto aun en plazo
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, ahora)
    assert N - len(v) == 3


















def test_los_nueve_venues_se_reparten_en_futuros_y_spot():
    assert set(VENUES_CELDA) > VENUES_SPOT and len(set(VENUES_CELDA) - VENUES_SPOT) == 5

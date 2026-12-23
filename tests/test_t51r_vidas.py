"""T51-R · 16 vidas inventadas al azar (semilla fija) por el Bot de verdad, y su registro contra una cuenta hecha APARTE: aqui no se
importa nada de app/registro para calcular. Tres monedas a la vez, velas de 1 min al azar, parciales, anadidos, funding, stops que se
mueven o se quitan, velas que faltan, y el bot parado cuando se abren algunas; SOL, sin permiso para leer las ejecuciones."""

from __future__ import annotations

import math
import random
from datetime import datetime, timedelta

import pytest
from t51_apoyo import MIN, PRECIO, SEG, SIM, T, c, ms, velas_5m  # noqa: F401
from t51r_mundo import Mundo, errores, filas, vida

FEE, SIGMA = 0.00055, 2.0
INICIO = T.replace(minute=0, second=10)
MINUTOS = 420


def _inventa(rng: random.Random) -> tuple[list, list]:
    """(vidas, paradas del bot). Cada parada empieza justo antes de una apertura y acaba entre 3 y 12 min despues:
    con un parcial antes de verla, el libro de vidas la da por ambigua y su resultado no se sabe (app/bot/vidas.py, A6)."""
    vidas, paradas, n = [], [], 0
    for par, base in PRECIO.items():
        t = INICIO + rng.randrange(5, 12) * MIN + rng.randrange(1, 50) * SEG
        for _ in range(6 if par == "BTCUSDT" else 5):
            n, lado, q0 = n + 1, rng.choice((1, -1)), 1000 / base
            e = base * rng.uniform(0.995, 1.005)
            stop, meta = e * (1 - lado * 0.02), e * (1 + lado * 0.03)
            dura, sale = rng.randrange(24, 60), rng.choice(("stop", "objetivo", "otro", "quitado"))
            ev = [(t, "abre", q0, e)] + ([(t + 2 * SEG, "stop", 0, stop)] if rng.random() < 0.8 or sale in ("stop", "quitado") else [])
            con_stop = len(ev) == 2
            if rng.random() < 0.4:
                ev.append((t + 6 * MIN + 5 * SEG, "anade", q0 / 2, e * 1.001))
            if con_stop and rng.random() < 0.5:
                stop = e * (1 - lado * 0.01)
                ev.append((t + 9 * MIN + 7 * SEG, "stop", 0, stop))
            if rng.random() < 0.4:
                ev.append((t + 13 * MIN + 9 * SEG, "parcial", q0 / 4, e * (1 + lado * 0.004)))
            if sale == "quitado":
                ev.append((t + 17 * MIN, "stop", 0, None))
            fin = t + dura * MIN + rng.randrange(0, 40) * SEG
            ev.append((fin, "cierra", 0, {"stop": stop * (1 - lado * 0.0005), "objetivo": meta, "quitado": e * (1 - lado * 0.025),
                                          "otro": e * (1 + lado * 0.007)}[sale]))
            v = vida(n, par, lado, ev, objetivo=meta, funding=(t + 11 * MIN,) if rng.random() < 0.4 else ())
            v.sale = "otro" if sale == "quitado" else sale
            vidas.append(v)
            if rng.random() < 0.4:
                paradas.append((t - 5 * SEG, t + rng.randrange(3, 13) * MIN))
            t = fin + rng.randrange(3, 9) * MIN + rng.randrange(0, 50) * SEG
    return vidas, paradas


def _velas(rng: random.Random, base: float, n: int) -> list[tuple]:
    out, p = [], base
    for _ in range(n):
        q = p * (1 + rng.gauss(0, 0.0008))
        out.append((p, max(p, q) * (1 + abs(rng.gauss(0, 0.0004))), min(p, q) * (1 - abs(rng.gauss(0, 0.0004))), q))
        p = q
    return out


def _aparte(v, velas: dict, tics: list[int], permiso: bool) -> dict | None:
    """Lo que el registro tiene que decir de esta vida, desde su verdad: None si el bot nunca la leyo."""
    abre, fin = v.inicio, v.fin
    leidas = [t for t in tics if abre <= t < fin]
    if not leidas:
        return None
    primera, antes = leidas[0], max((t for t in tics if t < abre), default=-math.inf)
    q, e, u, stop = v.estado(primera, True, v.pagos)
    vista = primera - antes <= 90_000
    de = "lecturas" if vista else "ejecuciones" if permiso else "bolsa"
    a = {"lecturas": u, "ejecuciones": abre, "bolsa": u}[de]
    nominal = sum(f["q"] * f["e"] for f in v.filas)
    out = {"abierta": a, "de": de, "neto_pb": v.pnl / nominal * 1e4, "motivo": v.sale, "r": None, "mae": None, "mfe": None, "dura": None,
           "control": None, "faltan": None, "plan": de != "bolsa" and primera - a <= 120_000}
    if out["plan"] and stop:
        out["r"] = v.pnl / (abs(e - stop) * q + FEE * q * (e + stop))
    if de == "bolsa":
        return out
    out["dura"] = (fin - a) / 60_000
    desde, hasta = math.ceil(a / 60_000), fin // 60_000
    suyas = [velas[k] for k in range(desde, hasta) if k in velas]
    out["faltan"] = hasta - desde - len(suyas)
    media = nominal / sum(f["q"] for f in v.filas)
    sube, baja = (max(x[1] for x in suyas) / media - 1) * 100, (1 - min(x[2] for x in suyas) / media) * 100
    out["mae"], out["mfe"] = (max(x, 0) / SIGMA for x in ((baja, sube) if v.lado > 0 else (sube, baja)))
    n, hora = max(round((fin - a) / 60_000), 1), a // 3_600_000 * 60
    marcas = [(velas[m][0], velas[m + n][0]) for m in range(hora, hora + 60, 5) if m in velas and m + n in velas]
    out["control"] = sum(v.lado * (y / x - 1) - 2 * FEE for x, y in marcas) / len(marcas) * 1e4
    return out


@pytest.mark.parametrize("semilla", [51, 5151])
async def test_16_vidas_contra_una_cuenta_aparte(c, monkeypatch, semilla):  # noqa: F811
    rng = random.Random(semilla)
    vidas, paradas = _inventa(rng)
    velas: dict = {}
    m0 = ms(T.replace(hour=8, minute=0, second=0)) // 60_000
    for par, base in PRECIO.items():
        velas[par] = {m0 + k: x for k, x in enumerate(_velas(rng, base, 900))}
        for _ in range(4):
            velas[par].pop(m0 + rng.randrange(140, 500), None)
        await c.executemany(
            "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
            " VALUES (to_timestamp($1::bigint * 60), $2, '1min', $3, $4, $5, $6, 1, 0.5, 2, 1)", [(k, SIM[par], *x) for k, x in velas[par].items()])
        await velas_5m(c, SIM[par], INICIO + 12 * 60 * MIN, dias=9)
    m = Mundo(c, vidas, monkeypatch, ejecuciones={"SOLUSDT": "permiso"})
    await m.prepara()
    fin = max(INICIO + MINUTOS * MIN, datetime.fromtimestamp(max(v.fin for v in vidas) / 1000, T.tzinfo) + 40 * MIN)
    await m.corre(INICIO, fin, parado=paradas)
    tics = [t for t in range(ms(INICIO), ms(fin) + 1, 60_000) if not any(ms(a) <= t < ms(b) for a, b in paradas)]
    for k in range(3):  # las que esperaban velas, pasadas las 24 h
        await m.tic(ms(fin + timedelta(hours=25)) + k * 60_000)
    verdad = {v.n: x for v in vidas if (x := _aparte(v, velas[v.clave.split(":")[0]], tics, "SOL" not in v.clave))}
    fs = {next(v.n for v in vidas if f.posicion.startswith(v.clave + ":") and v.inicio <= ms(f.abierta) < v.fin): f for f in await filas(c)}
    assert len(vidas) == 16 and set(fs) == set(verdad) and errores(m) == {}
    assert {x["de"] for x in verdad.values()} == {"lecturas", "ejecuciones", "bolsa"} and {x["motivo"] for x in verdad.values()} >= {"stop", "otro"}
    for n, x in verdad.items():
        f, d = fs[n], fs[n].detalle
        assert (ms(f.abierta), f.apertura_de, f.motivo, f.contexto["plan"]["estado"] == "ok") == (x["abierta"], x["de"], x["motivo"], x["plan"]), n
        for sale, debe, tol in ((f.neto_pb, x["neto_pb"], 1e-3), (f.r, x["r"], 1e-3), (f.mae_sigmas, x["mae"], 1e-5), (f.mfe_sigmas, x["mfe"], 1e-5),
                                (f.duracion_min, x["dura"], 1e-3), (d["control"]["neto_pb"], x["control"], 1e-3), (d.get("al_menos"), None, 0)):
            if debe is None:
                assert sale is None or tol == 0, n
            else:
                assert sale == pytest.approx(debe, abs=tol), n
        falta = await c.fetchval("SELECT minutos_sin_dato FROM operacion_cierre WHERE posicion = $1", f.posicion)
        assert falta == x["faltan"], n

"""L9-M · coin-op repara-cierres (app/bot/repara_cierres.py): los cierres apuntados con 0 porque Bybit mando el importe vacio.

Un Postgres 17 de verdad (cluster propio, SQL_ASCII, el esquema entero con sus disparadores y el rol del bot, que no puede
mas que en 140) y una Bybit de mentira por HTTP en 127.0.0.1. TODO inventado: ordenes, cifras, tamanos y horas al azar con
semilla. La cuenta de `espera` es otra, hecha aqui con Decimal y sin usar nada de app/bot."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import random
import re
import runpy
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import asyncpg
import httpx
import pytest
from test_bot_r3 import ENTORNO, _mundo, _op, _pos
from test_bot_r4 import M, _t0, _tic

from app.bot import bybit as bb
from app.bot import calidad
from app.bot import repara_cierres as rc
from app.bot import servicio as sv
from app.bot.vidas import ESPERA_MS, Libro

RAIZ = Path(__file__).resolve().parents[1]
ROL = "coinalyze-ai"
AHORA = datetime(2026, 12, 22, 6, tzinfo=UTC)
AHORA_MS = int(AHORA.timestamp() * 1000)
INICIO = datetime(2026, 10, 25, tzinfo=UTC)
INICIO_MS = int(INICIO.timestamp() * 1000)
SEMANA = 7 * 86400_000
LOTE = "l9m-20261223T060000000001Z"
OTRO = "l9m-20261223T060000000002Z"
CIERRES = ("SELECT id, ts, posicion, veredicto, veredicto_decide, pnl_usd, acierto, detalle FROM bot_evaluacion"
           " WHERE tipo = 'cierre' ORDER BY posicion, ts")


# ------------------------------------------------------------------------------------------------ la base y la bolsa
class Banco:
    def __init__(self, padre: Path):
        self.c = runpy.run_path(str(RAIZ / "tools/banco_carga/banco.py"))["Cluster"](padre, 5432)
        self.log = self.c.raiz / "pg.log"
        self.dsn = f"postgresql:///banco?host={self.c.raiz}&port=5432&user={ROL}"

    async def duena(self):
        return await self.c.conecta()

    async def conecta(self):
        return await asyncpg.connect(self.dsn)

    async def monta(self):
        await (await self.c.prepara()).close()
        c = await self.duena()
        await c.execute(f"""CREATE ROLE "{ROL}" LOGIN;
            GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{ROL}";
            GRANT INSERT ON bot_evento, bot_evaluacion, bot_llamada, bot_operacion, bot_crudo, bot_estado TO "{ROL}";
            GRANT UPDATE ON bot_estado TO "{ROL}"; GRANT DELETE ON bot_crudo TO "{ROL}";""")
        for a in ("log_min_duration_statement = 1000", "log_lock_waits = on"):  # como 140 sin LOG-1: lo peor
            await c.execute(f"ALTER SYSTEM SET {a}")
        await c.execute("SELECT pg_reload_conf()")
        await c.close()


@pytest.fixture(scope="module")
def banco():
    padre = Path(tempfile.mkdtemp(prefix="l9m-"))
    padre.chmod(0o755)
    b = Banco(padre)
    try:
        b.c.arranca()
        asyncio.run(b.monta())
        yield b
    finally:
        b.c.para()
        shutil.rmtree(padre, ignore_errors=True)


@pytest.fixture
async def db(banco):
    """Una conexion con el rol del bot; las tablas, vacias (son de solo anadir: sin disparadores mientras se vacian)."""
    d = await banco.duena()
    await d.execute("SET session_replication_role = replica; DELETE FROM bot_evaluacion; DELETE FROM bot_operacion;"
                    " DELETE FROM bot_crudo; DELETE FROM bot_estado; DELETE FROM bot_evento; DELETE FROM bot_llamada")
    await d.close()
    c = await banco.conecta()
    try:
        yield c
    finally:
        await c.close()


class Bolsa:
    """closed-pnl con startTime/endTime (7 dias como mucho), de la mas nueva a la mas vieja y por paginas."""

    def __init__(self, filas=(), pagina=100):
        self.filas, self.pagina, self.pedidos, self.fallos, self.al_pedir = list(filas), pagina, [], {}, None
        yo = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _contesta(self):
                estado, cuerpo = yo.contesta(self.command, self.path)
                cuerpo = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
                self.send_response(estado)
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)
            do_GET = do_POST = do_PUT = do_DELETE = _contesta
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.s.server_port}"

    def contesta(self, metodo, camino):
        u = urllib.parse.urlsplit(camino)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        self.pedidos.append((metodo, u.path, q))
        if self.al_pedir:
            self.al_pedir(len(self.pedidos))
        if len(self.pedidos) in self.fallos:
            return self.fallos[len(self.pedidos)]
        a, b, n = int(q["startTime"]), int(q["endTime"]), int(q.get("cursor", "0"))
        assert q["category"] == "linear" and int(q["limit"]) <= 100
        if not 0 <= b - a <= SEMANA:
            return 200, {"retCode": 10001, "retMsg": "time range"}
        filas = sorted((f for f in self.filas if a <= int(f["updatedTime"]) <= b), key=lambda f: -int(f["updatedTime"]))
        sig = str(n + self.pagina) if n + self.pagina < len(filas) else ""
        return 200, {"retCode": 0, "result": {"list": filas[n:n + self.pagina], "nextPageCursor": sig}}


@pytest.fixture
def bolsa(monkeypatch):
    b = Bolsa()
    monkeypatch.setattr(bb, "BASE", b.url)
    monkeypatch.setattr(rc, "PAUSA_S", 0)
    yield b
    b.s.shutdown()
    b.s.server_close()


async def corre(db, escribe=False, lote=LOTE, ahora=AHORA_MS):
    async with httpx.AsyncClient(trust_env=False) as http:
        try:
            return await rc.repara(db, bb.Bybit("clave", "secreto", http), ahora, escribe, lote)
        finally:
            await db.execute("RESET statement_timeout")


# ------------------------------------------------------------------------------------------------ las vidas inventadas
def cifra(r) -> str:
    return f"{Decimal(r.choice([-1, 1]) * r.randint(10**7, 9 * 10**9)) / 10**8:.8f}"


class Mundo:
    """Vidas al azar: completas, con todos o parte de los importes vacios, a medias, ambiguas, retiradas y ya corregidas; de
    las tres epocas del bot (sin nota ni medicion; con ellas; L9); con vueltas en la misma clave."""

    CLASES = ("completa", "cero", "falso", "falso", "falso", "medias", "l9", "l9", "ambigua", "retirada", "completada", "anulada")

    def __init__(self, semilla: int, n: int, clases=CLASES):
        r = self.r = random.Random(semilla)
        self.vidas, self.ops, self.bolsa, self.crudo = [], [], [], []
        turno = {}
        for k in range(n):
            clase = clases[k % len(clases)] if k < len(clases) else r.choice(clases)
            clave = f"{r.choice(['BTCUSDT', 'ETHUSDT', 'SOLUSDT'])}:{r.choice(['Buy', 'Sell'])}"
            fin = r.randint(INICIO_MS + 3600_000, AHORA_MS - 3 * 3600_000)
            vuelta = clave in turno and r.random() < .4  # cerrada y reabierta: la siguiente empieza donde acaba la de antes
            nace = turno[clave] + 1 if vuelta else fin - r.randint(M, 30 * 3600_000)
            fin = max(fin, nace + M) if vuelta and nace + M < AHORA_MS - 3 * 3600_000 else max(fin, nace + 1)
            turno[clave] = fin
            self.vida(f"{clave}:{nace}", clase, fin, vuelta)

    def vida(self, posicion, clase, fin, vuelta=False):
        r = self.r
        ordenes = [f"{r.getrandbits(128):032x}" for _ in range(r.choice([1, 1, 2, 3]))]
        if clase == "medias":
            ordenes = ordenes + [f"{r.getrandbits(128):032x}"]
        horas = sorted(fin - r.randint(0, 5 * 3600_000) for _ in ordenes)
        entonces = [cifra(r) for _ in ordenes]
        if clase == "cero":
            entonces = ["0" for _ in ordenes]
        elif clase == "falso":
            entonces = ["" for _ in ordenes]
        elif clase == "medias":
            entonces[0] = ""
        elif clase in ("l9", "completada", "retirada", "anulada"):
            entonces[r.randrange(len(ordenes))] = ""
        ahora = []
        for x in entonces:
            p = r.random()
            if x == "":
                ahora.append(cifra(r) if p < .7 else "" if p < .8 else None if p < .9 else "0")
            else:
                ahora.append(x if p < .9 else None if p < .95 else cifra(r))
        sym = posicion.split(":")[0]
        for o, h, x, y in zip(ordenes, horas, entonces, ahora, strict=True):
            fila = {"symbol": sym, "orderId": o, "side": "Sell", "closedSize": f"{r.randint(10**5, 10**7) / 10**6:.6f}",
                    "avgEntryPrice": f"{r.randint(10**8, 10**9) / 10**4:.4f}", "avgExitPrice": f"{r.randint(10**8, 10**9) / 10**4:.4f}",
                    "leverage": "13", "createdTime": str(h - r.choice([0, 0, 4000])), "updatedTime": str(h), "closedPnl": x}
            self.ops.append(fila)
            if y is not None:
                self.bolsa.append(fila | {"closedPnl": y})
        v, dec = r.choice(["A FAVOR", "EN CONTRA", "NO EVALUABLE"]), r.choice(["A FAVOR", "EN CONTRA", "NO EVALUABLE"])
        epoca = 1 if clase in ("completa", "cero", "falso", "medias") and r.random() < .3 else 2
        ap = {"opus": v, "decide": dec, "auditor": None, "perdida_stop": r.choice([None, 12.5]), "sin_r": None, "llamada": None}
        pnl = float(sum(Decimal(x or 0) for x in entonces))
        nota = "cerrada la anterior y reabierta entre dos lecturas (closed-pnl, orden x)" if vuelta else None
        falta = "closed-pnl sin importe en " + ", ".join(o for o, x in zip(ordenes, entonces, strict=True) if not x) + ": sin puntuar"
        if clase in ("l9", "completada"):
            pnl, nota = None, falta
        elif clase == "ambigua":
            pnl, nota = None, "ambigua: A1: un anadido sin ver" + r.choice(["", " · " + falta])
        elif clase in ("retirada", "anulada"):
            pnl = 0.0 if clase == "retirada" else None
            nota = None if clase == "retirada" else falta
        ts = datetime.fromtimestamp(fin / 1000, UTC) + timedelta(minutes=36)
        filas = []

        def anade(pnl, nota, **mas):
            d = {"ordenes": ordenes} | ({"nota": nota, "medicion": calidad.mide(ap, pnl)} if epoca > 1 else {}) | mas
            filas.append((ts + timedelta(minutes=20 * len(filas)), posicion, v, dec if epoca > 1 else None, pnl,
                          None if pnl is None or v == "NO EVALUABLE" else (pnl > 0) == (v == "A FAVOR"), d))
        anade(pnl, nota)
        if clase == "completada":
            anade(float(cifra(r)), "llego el importe de x", correccion={"orden": ordenes[0], "pnl_antes": None})
        elif clase in ("retirada", "anulada"):
            anade(None, "ambigua: T: llego tarde a closed-pnl la orden y (S2 roto)", correccion={"orden": "y", "pnl_antes": pnl})
        self.vidas.append({"posicion": posicion, "ordenes": ordenes, "filas": filas, "veredicto": v, "clase": clase,
                           "abre": (ts - timedelta(hours=40), v, dec), "medicion": epoca > 1, "ap": ap})

    async def planta(self, banco):
        c = await banco.duena()
        try:
            for x in self.vidas:
                t, v, dec = x["abre"]
                await c.execute("INSERT INTO bot_evaluacion (ts, tipo, posicion, veredicto, veredicto_decide, detalle) VALUES ($1,"
                                " 'veredicto', $2, $3, $4, $5::jsonb)", t, x["posicion"], v, dec,
                                json.dumps({"motivo": "posicion nueva", "fuente": "opus"}))
            await c.executemany(
                "INSERT INTO bot_evaluacion (ts, tipo, posicion, veredicto, veredicto_decide, pnl_usd, acierto, detalle)"
                " VALUES ($1, 'cierre', $2, $3, $4, $5, $6, $7::jsonb)",
                [(*f[:6], json.dumps(f[6], ensure_ascii=False)) for x in self.vidas for f in x["filas"]])
            await c.executemany(
                "INSERT INTO bot_operacion (orden, symbol, cantidad, entrada, salida, pnl_usd, cerrada, detalle)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)",
                [(f["orderId"], f["symbol"], float(f["closedSize"]), float(f["avgEntryPrice"]), float(f["avgExitPrice"]),
                  float(f["closedPnl"]) if f["closedPnl"] else None,
                  datetime.fromtimestamp(int(f["updatedTime"]) / 1000, UTC), json.dumps(f)) for f in self.ops])
        finally:
            await c.close()

    def valores(self) -> set:
        """Lo que no puede salir en ninguna parte: ordenes, posiciones con su hora, cifras, tamanos y precios."""
        out = {x["posicion"] for x in self.vidas}
        for f in self.ops + self.bolsa:
            for k in ("orderId", "closedSize", "avgEntryPrice", "avgExitPrice", "closedPnl", "updatedTime", "createdTime"):
                if len(f[k]) > 4:
                    out.add(f[k].lstrip("-").rstrip("0") if "." in f[k] else f[k])
        return out | {f"{abs(f[4]):.6f}" for x in self.vidas for f in x["filas"] if f[4]}


def espera(mundo: Mundo) -> dict:
    """La otra cuenta: posicion -> (lo que tiene que decir, su nota, si hay que escribirla, que es)."""
    hoy, entonces = {}, {f["orderId"]: f["closedPnl"] for f in mundo.ops}
    for f in mundo.bolsa:
        hoy[f["orderId"]] = f["closedPnl"]
    out = {}
    for x in mundo.vidas:
        ultima = x["filas"][-1]
        dice, d = ultima[4], ultima[6]
        nota = lambda p, v=x["veredicto"]: None if p is None or v[0] == "N" else (p > 0) is (v == "A FAVOR")  # noqa: E731
        mira = dice == 0 if dice is not None else (d.get("nota") or "")[:26] == "closed-pnl sin importe en "
        if not mira:
            out[x["posicion"]] = (dice, ultima[5], False, "fuera")
            continue
        suma, falta, choca = Decimal(0), False, False
        for o in x["ordenes"]:
            a, b = entonces.get(o), hoy.get(o)
            choca |= bool(a and b and Decimal(a) != Decimal(b))
            falta |= not a and not b
            suma += Decimal(a or b or 0)
        if choca:
            out[x["posicion"]] = (dice, ultima[5], False, "conflicto")
        elif falta:
            out[x["posicion"]] = (None, None, dice is not None, "sin")
        else:
            out[x["posicion"]] = (float(suma), nota(suma), dice is None or suma != 0, "cifra" if suma or dice is None else "cero")
    return out


async def cierres(db) -> dict:
    out: dict = {}
    for f in await db.fetch(CIERRES):
        out.setdefault(f["posicion"], []).append(dict(f, detalle=json.loads(f["detalle"])))
    return out


def comprueba(antes: dict, ahora: dict, ref: dict, ap: dict):
    """Lo que quedo es lo de `ref`; lo de antes no se movio y hay una fila de mas, como mucho, por posicion."""
    assert antes.keys() == ahora.keys() == ref.keys()
    for i, (pnl, acierto, escribe, _) in ref.items():
        assert ahora[i][:len(antes[i])] == antes[i]
        nuevas = ahora[i][len(antes[i]):]
        assert len(nuevas) == escribe, (i, ref[i])
        ult = ahora[i][-1]
        assert ult["pnl_usd"] == (pnl if pnl is None else pytest.approx(pnl, abs=1e-9)) and ult["acierto"] is acierto, (i, ref[i])
        for n in nuevas:
            d, viejo = n["detalle"], antes[i][-1]
            assert d["correccion"]["origen"] == "L9-M" and d["correccion"]["lote"].startswith("l9m-") and "deshace" not in d["correccion"]
            assert d["correccion"]["pnl_antes"] == viejo["pnl_usd"] and d["correccion"]["orden"] in d["ordenes"]
            assert d["ordenes"] == viejo["detalle"]["ordenes"] and n["veredicto"] == antes[i][0]["veredicto"]
            assert d["nota"].startswith("llego el importe de " if pnl is not None else "closed-pnl sin importe en ")
            m, stop = d["medicion"], ap[i]["perdida_stop"] if "medicion" in antes[i][0]["detalle"] else None
            assert m["pnl_usd"] == n["pnl_usd"] and m["r"] == (None if None in (pnl, stop) else round(n["pnl_usd"] / stop, 4))


def cuentas(texto: str) -> dict:
    return {k.strip(): v for k, v in re.findall(r"^\s*(.+?): (\d+|menos de 3)(?=$|\. | filas)", texto, re.M)}


def cuantos(n: int) -> str:
    return str(n) if n > 2 else "menos de 3"


# ------------------------------------------------------------------------------------------------ 200 vidas y sus lectores
def semanal(banco, minuto: int) -> dict:
    m = runpy.run_path(str(RAIZ / "tools/bot/semanal.py"), run_name="semanal")

    def sql(q):
        r = subprocess.run([str(banco.c.bin / "psql"), "-h", str(banco.c.raiz), "-U", "banco", "-d", "banco", "-XAtq", "-c", q],
                           capture_output=True, text=True, check=True, timeout=60)
        return [ln.split("|") for ln in r.stdout.splitlines() if ln.strip()]
    m["cifras"].__globals__["sql"] = sql
    return m["cifras"](minuto)


def minuto() -> int:
    """El `hasta` de los lectores, leido una vez por prueba: con las 00:00Z entre dos lecturas, el informe cambia de dia sin que
    nadie lo haya tocado. Una hora mas alla, para que quepa lo que la prueba escribe mientras corre."""
    return int(time.time() // 60) + 60


async def lectores(banco, db, hasta: int) -> dict:
    """/informe, su medicion acumulada, el informe semanal de 143 y lo que carga el bot al arrancar."""
    bot = sv.Bot(ENTORNO, db, None)
    await bot.carga()
    vidas = [calidad.vida(dict(r)) for r in await db.fetch(calidad.SQL_VIDAS, hasta)]
    return {"informe": await bot.cifras_semana(hasta), "vidas": vidas, "semanal": semanal(banco, hasta + calidad.DIA + 1),
            "evaluadas": bot.evaluadas}


@pytest.mark.parametrize("semilla", [1, 2])
async def test_doscientas_vidas_como_la_otra_cuenta_y_los_lectores(banco, db, bolsa, capsys, semilla):
    mundo = Mundo(semilla, 200)
    await mundo.planta(banco)
    bolsa.filas, bolsa.pagina = mundo.bolsa, 7
    ref, ap = espera(mundo), {x["posicion"]: x["ap"] for x in mundo.vidas}
    hasta = minuto()
    antes, leian = await cierres(db), await lectores(banco, db, hasta)
    assert {x[3] for x in ref.values()} == {"fuera", "conflicto", "sin", "cifra", "cero"}

    capsys.readouterr()
    assert await corre(db) == rc.HECHO  # mirar no escribe
    mira = capsys.readouterr().out
    assert await cierres(db) == antes and "Hay cierres por corregir" in mira
    dichas, clase = cuentas(mira), Counter()
    meses, notas = Counter(), Counter()
    for i, (_, acierto, escribe, que) in ref.items():
        viejo = antes[i][-1]
        clase[que, viejo["pnl_usd"] is None] += 1
        meses[antes[i][0]["ts"].strftime("%Y-%m")] += viejo["pnl_usd"] == 0 and que in ("conflicto", "sin", "cifra")
        notas[viejo["acierto"], acierto] += escribe
    assert dichas["cierres leidos"] == "200" and dichas["ceros de verdad"] == cuantos(clase["cero", False])
    assert dichas["corregibles con su importe"] == cuantos(clase["cifra", True] + clase["cifra", False])
    assert dichas["dicen 0 y no hay importe en ningun sitio (pasan a «sin importe»)"] == cuantos(clase["sin", False])
    assert dichas["ya decian «sin importe» y sigue sin haberlo"] == cuantos(clase["sin", True])
    assert dichas["en conflicto (Bybit y lo guardado no coinciden; no se tocan)"] == cuantos(
        clase["conflicto", True] + clase["conflicto", False])
    assert {k: v for k, v in dichas.items() if k[:2] == "20"} == {k: cuantos(n) for k, n in meses.items() if n}
    assert dichas["de ACIERTO a FALLO"] == cuantos(notas[True, False]) and dichas["de FALLO a ACIERTO"] == cuantos(notas[False, True])
    assert dichas["dejan de puntuar"] == cuantos(notas[True, None] + notas[False, None])
    medias = [x for x in mundo.vidas if x["clase"] == "medias"]
    assert dichas["cifra distinta de 0 a la que le falta el importe de alguna orden (fuera de esta regla; no se tocan)"] == cuantos(len(medias))

    assert await corre(db, escribe=True) == rc.HECHO
    ahora = await cierres(db)
    comprueba(antes, ahora, ref, ap)
    escritas = sum(x[2] for x in ref.values())
    assert cuentas(capsys.readouterr().out)["filas escritas"] == str(escritas) and escritas > 40

    # los lectores, sin tocarlos: la ultima cifra de cada vida; el resto de sus respuestas no se mueve
    leen = await lectores(banco, db, hasta)
    esperadas = sorted((p for p, *_ in ref.values() if p is not None))
    assert sorted(v["pnl_usd"] for v in leen["vidas"] if v["pnl_usd"] is not None) == pytest.approx(esperadas)
    corte = datetime.fromtimestamp(hasta * 60, UTC) - timedelta(days=7)  # el de los lectores
    de_la_semana = [ref[i] for i, f in antes.items() if f[0]["ts"] >= corte]
    puntuadas = [x for x in de_la_semana if x[1] is not None]
    for cual in ("informe", "semanal"):
        ev = leen[cual]["evaluaciones"]
        if cual == "informe":
            assert (ev["cerradas"], ev["puntuadas"], ev["aciertos"]) == (len(de_la_semana), len(puntuadas), sum(x[1] for x in puntuadas))
        assert ev["cerradas"] == leian[cual]["evaluaciones"]["cerradas"]
        assert {k: v for k, v in leen[cual].items() if k not in ("evaluaciones", "medicion")} == \
            {k: v for k, v in leian[cual].items() if k not in ("evaluaciones", "medicion")}
    assert leen["informe"]["medicion"]["vidas"] == leian["informe"]["medicion"]["vidas"] == 200
    assert leen["evaluadas"] == leian["evaluadas"] == {}

    # la segunda vez no escribe nada
    assert await corre(db, escribe=True, lote=OTRO) == rc.HECHO
    salida = capsys.readouterr().out
    assert await cierres(db) == ahora and "no queda ninguno por corregir" in salida

    # y deshacer devuelve a cada lector su respuesta de antes, tambien dos veces
    assert await rc.deshaz(db, LOTE, False, OTRO) == rc.HECHO and await cierres(db) == ahora
    assert await rc.deshaz(db, LOTE, True, OTRO) == rc.HECHO
    vuelta = await cierres(db)
    assert sum(map(len, vuelta.values())) == sum(map(len, ahora.values())) + escritas
    for i, filas in vuelta.items():
        for k in ("veredicto", "veredicto_decide", "pnl_usd", "acierto"):
            assert filas[-1][k] == antes[i][-1][k]
        d = dict(filas[-1]["detalle"])
        if ref[i][2]:
            assert d.pop("correccion")["deshace"] == LOTE
            assert d == {k: v for k, v in antes[i][-1]["detalle"].items() if k != "correccion"}
    await db.execute("RESET statement_timeout")
    assert await lectores(banco, db, hasta) == leian
    assert await rc.deshaz(db, LOTE, True, "l9m-20261223T060000000003Z") == rc.HECHO and await cierres(db) == vuelta
    await db.execute("RESET statement_timeout")
    # rehacer despues de deshacer: otra vez lo de la otra cuenta
    assert await corre(db, escribe=True, lote="l9m-20261223T060000000004Z") == rc.HECHO
    for i, filas in (await cierres(db)).items():
        assert filas[-1]["pnl_usd"] == (ref[i][0] if ref[i][0] is None else pytest.approx(ref[i][0], abs=1e-9))


async def test_la_fila_es_la_del_bot_vivo_mas_el_lote(banco, db, bolsa):
    """Las mismas correcciones, hechas por el Bot de verdad: iguales columna a columna salvo `lote` y `origen`."""
    mundo = Mundo(5, 40, ("falso", "l9"))
    await mundo.planta(banco)
    bolsa.filas = mundo.bolsa
    antes = await cierres(db)
    assert await corre(db, escribe=True) == rc.HECHO
    mias = {i: f[-1] for i, f in (await cierres(db)).items() if len(f) > len(antes[i])}
    d = await banco.duena()
    await d.execute("SET session_replication_role = replica; DELETE FROM bot_evaluacion WHERE detalle->'correccion'->>'origen' = 'L9-M'")
    await d.close()
    bot, dicho = sv.Bot(ENTORNO, db, None), []

    async def manda(texto):
        dicho.append(texto)
    bot.manda = manda
    for i, f in mias.items():
        c = f["detalle"]["correccion"]
        await bot.correccion(i, {"id": i, "pnl": f["pnl_usd"], "pnl_antes": c["pnl_antes"], "orden": c["orden"],
                                 "ordenes": f["detalle"]["ordenes"], "nota": f["detalle"]["nota"]})
    suyas = {i: f[-1] for i, f in (await cierres(db)).items() if len(f) > len(antes[i])}
    assert len(dicho) == len(suyas) == len(mias) > 20
    for i, f in mias.items():
        mio, suyo = dict(f), dict(suyas[i])
        assert mio["detalle"]["correccion"].pop("lote") == LOTE and mio["detalle"]["correccion"].pop("origen") == "L9-M"
        assert {k: v for k, v in mio.items() if k not in ("id", "ts")} == {k: v for k, v in suyo.items() if k not in ("id", "ts")}


# ------------------------------------------------------------------------------------------------ los bordes
def _una(entonces, ahora, fin=AHORA_MS - 86400_000, pnl=0.0, nota=None, **mas) -> Mundo:
    m = Mundo(9, 0)
    m.vida(f"SOLUSDT:Buy:{fin - M}", "falso", fin)
    [x] = m.vidas
    x["ordenes"][:] = [f"orden-{k}" for k in range(len(entonces))]
    t, i, v, dec, _, _, d = x["filas"][0]
    x["filas"] = [(t, i, "A FAVOR", dec, pnl, None if pnl is None else pnl > 0, d | {"nota": nota})]
    x["veredicto"] = "A FAVOR"
    op = m.ops[0] | {"createdTime": str(fin), "updatedTime": str(fin)} | mas
    m.ops = [op | {"orderId": o, "closedPnl": a} for o, a in zip(x["ordenes"], entonces, strict=True)]
    m.bolsa = [op | {"orderId": o, "closedPnl": a} for o, a in zip(x["ordenes"], ahora, strict=True) if a is not None]
    return m


@pytest.mark.parametrize(("entonces", "ahora", "queda"), [
    ([""], ["0.00000001"], 1e-8), ([""], ["-0.00000001"], -1e-8), ([""], ["0"], "igual"), ([""], ["-0"], "igual"),
    ([""], [""], None), ([""], [None], None), (["", ""], ["2.5", ""], None), (["", ""], ["2.5", "-2.5"], "igual"),
    (["", ""], ["2.5", "1.25"], 3.75), (["0"], ["0"], "igual"), (["0"], [None], "igual"), (["0"], ["0.00000001"], "igual"),
    (["1.5", "-1.5", ""], ["1.5", "-1.5", "4"], 4.0), (["1.5", "-1.5", ""], ["1.5", "-1.4", "4"], "igual"),
])
async def test_lo_que_dice_cada_sitio(banco, db, bolsa, entonces, ahora, queda):
    m = _una(entonces, ahora)
    await m.planta(banco)
    bolsa.filas = m.bolsa
    assert await corre(db, escribe=True) == rc.HECHO
    [filas] = (await cierres(db)).values()
    if queda == "igual":
        assert len(filas) == 1
    else:
        assert len(filas) == 2 and filas[1]["pnl_usd"] == (queda if queda is None else pytest.approx(queda, abs=1e-12))
        assert filas[1]["acierto"] is (None if queda is None else queda > 0)


async def test_el_importe_que_llega_despues_de_dejarlo_sin_importe(banco, db, bolsa):
    m = _una([""], [""])
    await m.planta(banco)
    bolsa.filas = m.bolsa
    assert await corre(db, escribe=True) == rc.HECHO
    assert await corre(db, escribe=True, lote=OTRO) == rc.HECHO  # sigue sin haberlo: ni una fila mas
    bolsa.filas = [m.bolsa[0] | {"closedPnl": "7.25"}]
    assert await corre(db, escribe=True, lote=OTRO) == rc.HECHO
    [filas] = (await cierres(db)).values()
    assert [f["pnl_usd"] for f in filas] == [0.0, None, 7.25] and filas[2]["detalle"]["correccion"]["pnl_antes"] is None


async def test_el_crudo_tambien_cuenta(banco, db, bolsa):
    m = _una([""], ["7.25"])
    await m.planta(banco)
    bolsa.filas = m.bolsa
    await db.execute("INSERT INTO bot_crudo (tipo, symbol, detalle) VALUES ('fila', 'X', '{\"orderId\": \"orden-0\", \"closedPnl\": \"7.2\"}')")
    assert await corre(db, escribe=True) == rc.HECHO
    assert [len(f) for f in (await cierres(db)).values()] == [1]  # no coincide con Bybit: no se toca
    bolsa.filas = []
    assert await corre(db, escribe=True) == rc.HECHO
    [filas] = (await cierres(db)).values()
    assert [f["pnl_usd"] for f in filas] == [0.0, 7.2]


@pytest.mark.parametrize(("ms", "creada", "pide"), [
    (INICIO_MS, 0, [0]), (INICIO_MS - 1, 0, []), (INICIO_MS + SEMANA - 1, 0, [0]), (INICIO_MS + SEMANA, 0, [1]),
    (INICIO_MS + SEMANA, 1, [0, 1]), (INICIO_MS, 1, []), (AHORA_MS, 0, [8]), (AHORA_MS + 60_000, 0, [8]),
])
async def test_las_ventanas_en_su_borde(banco, db, bolsa, capsys, ms, creada, pide):
    m = _una([""], ["7.25"], fin=ms, createdTime=str(ms - creada))
    await m.planta(banco)
    bolsa.filas = m.bolsa
    assert await corre(db, escribe=True) == rc.HECHO
    assert [(p, q["startTime"], q["endTime"]) for _, p, q in bolsa.pedidos] == [
        ("/v5/position/closed-pnl", str(INICIO_MS + w * SEMANA), str(min(INICIO_MS + (w + 1) * SEMANA - 1, AHORA_MS))) for w in pide]
    [filas] = (await cierres(db)).values()
    assert filas[-1]["pnl_usd"] == (7.25 if pide and ms <= AHORA_MS else None if pide else 0.0)
    if not pide:
        assert len(filas) == 1 and "no se pueden comprobar (sin ordenes apuntadas o de antes del 2026-10-25)" in capsys.readouterr().out


async def test_una_orden_sin_su_operacion_mira_todas_las_ventanas(banco, db, bolsa):
    m = _una([""], ["7.25"])
    m.ops = []
    await m.planta(banco)
    bolsa.filas = m.bolsa
    assert await corre(db, escribe=True) == rc.HECHO
    assert len(bolsa.pedidos) == 9 and {x[:2] for x in bolsa.pedidos} == {("GET", "/v5/position/closed-pnl")}
    [filas] = (await cierres(db)).values()
    assert filas[-1]["pnl_usd"] == 7.25


async def test_nada_que_mirar_no_pregunta_a_la_bolsa(banco, db, bolsa, capsys):
    assert await corre(db, escribe=True) == rc.HECHO
    m = Mundo(3, 30, ("completa", "medias", "ambigua", "completada"))
    await m.planta(banco)
    assert await corre(db, escribe=True) == rc.HECHO
    assert bolsa.pedidos == [] and "PARADO" not in capsys.readouterr().out


@pytest.mark.parametrize("n", [0, 1, 2, 3, 4])
async def test_menos_de_tres(banco, db, bolsa, capsys, n):
    m = Mundo(4, 0)
    for k in range(n):
        m.vida(f"SOLUSDT:Buy:{INICIO_MS + k * 86400_000 // 10}", "falso", INICIO_MS + (k + 1) * 86400_000 // 10 + 3600_000 * 5)
    m.bolsa = [f | {"closedPnl": "-3.5"} for f in m.ops]
    await m.planta(banco)
    bolsa.filas = m.bolsa
    await corre(db)
    d = cuentas(capsys.readouterr().out)
    assert d["corregibles con su importe"] == d["cierres leidos"] == cuantos(n)
    assert d.get("2026-10") == (cuantos(n) if n else None)


# ------------------------------------------------------------------------------------------------ la bolsa que falla
FALLOS = {
    "limite": (200, {"retCode": 10006, "retMsg": "Too many visits!"}), "limite ip": (200, {"retCode": 10018, "retMsg": "x"}),
    "429": (429, b"calma"), "403": (403, b"<html>"), "500": (500, b""), "clave": (200, {"retCode": 10003, "retMsg": "x"}),
    "sin lista": (200, {"retCode": 0, "result": {}}), "lista de otra cosa": (200, {"retCode": 0, "result": {"list": [3]}}),
    "importe ilegible": (200, {"retCode": 0, "result": {"list": [{"orderId": "o", "closedPnl": "98.7654x"}]}}),
    "infinito": (200, {"retCode": 0, "result": {"list": [{"orderId": "o", "closedPnl": "inf"}]}}),
    "null": (200, b"null"), "sin orden": (200, {"retCode": 0, "result": {"list": [{"closedPnl": "98.7654"}]}}),
    "cursor repetido": (200, {"retCode": 0, "result": {"list": [], "nextPageCursor": "0"}}),
}


@pytest.mark.parametrize("cual", FALLOS)
@pytest.mark.parametrize("escribe", [False, True])
async def test_al_primer_no_de_la_bolsa_para_y_la_siguiente_acaba(banco, db, bolsa, capsys, cual, escribe):
    mundo = Mundo(11, 60)
    await mundo.planta(banco)
    bolsa.filas, ref = mundo.bolsa, espera(mundo)
    antes, n = await cierres(db), 4
    bolsa.fallos = {n: FALLOS[cual], n + 1: FALLOS[cual]}
    assert await corre(db, escribe) == rc.QUEDA
    salida, medio = capsys.readouterr().out, await cierres(db)
    assert len(bolsa.pedidos) == n + (cual == "cursor repetido")  # ni una peticion mas
    assert "PARADO: " in salida and ("demasiadas peticiones" in salida) == (cual in ("limite", "limite ip", "429", "403"))
    assert "98.7654" not in salida and int(re.search(r"Cierres sin mirar: (\d+)\.", salida)[1]) >= 3
    hechas = sum(len(medio[i]) - len(antes[i]) for i in antes)
    assert (0 < hechas < sum(x[2] for x in ref.values())) if escribe else medio == antes
    for i, f in medio.items():  # lo escrito antes de parar ya es lo definitivo
        if len(f) > len(antes[i]):
            assert f[-1]["pnl_usd"] == (ref[i][0] if ref[i][0] is None else pytest.approx(ref[i][0], abs=1e-9))
    bolsa.fallos = {}
    assert await corre(db, True, OTRO) == rc.HECHO
    comprueba(antes, await cierres(db), ref, {x["posicion"]: x["ap"] for x in mundo.vidas})


# ------------------------------------------------------------------------------------------------ con el bot en marcha
async def test_el_bot_corrige_entre_medias_y_no_hay_doble(banco, db, bolsa, capsys):
    """El vivo escribe mientras el verbo pregunta a la bolsa: el verbo ya no toca ese cierre."""
    mundo = Mundo(21, 40, ("falso", "l9"))
    mundo.bolsa = [f | {"closedPnl": f["closedPnl"] or f"{k + 1}.5"} for k, f in enumerate(mundo.ops)]
    await mundo.planta(banco)
    bolsa.filas = mundo.bolsa
    antes = await cierres(db)
    tocadas = [i for k, i in enumerate(antes) if k % 2]

    def vivo(n):
        async def escribe():
            c = await banco.conecta()
            bot = sv.Bot({}, c, None)
            for i in tocadas:
                v = antes[i][-1]
                await bot.correccion("k", {"id": i, "pnl": None if v["pnl_usd"] == 0 else 1.0, "pnl_antes": v["pnl_usd"], "orden": "tardia",
                                           "ordenes": [*v["detalle"]["ordenes"], "tardia"], "nota": "ambigua: T"})
            await c.close()
        if n == 1:
            asyncio.run(escribe())
    bolsa.al_pedir = vivo  # en el hilo de la bolsa: el verbo ya leyo la base y espera la respuesta
    assert await corre(db, escribe=True) == rc.QUEDA
    d = cuentas(capsys.readouterr().out)
    assert d["las cambio el bot entretanto y no se tocaron"] == str(len(tocadas))
    ahora = await cierres(db)
    for i, f in ahora.items():
        nuevas = f[len(antes[i]):]
        assert [x["detalle"]["correccion"].get("origen") for x in nuevas] == [None if i in tocadas else "L9-M"]
    assert await corre(db, escribe=True, lote=OTRO) == rc.HECHO and await cierres(db) == ahora


async def test_dos_verbos_y_dos_bots_a_la_vez(banco, db, bolsa):
    """Todos a por los mismos cierres: una sola correccion por cierre, y ninguna fila de antes cambia."""
    mundo = Mundo(22, 60, ("l9",))
    mundo.bolsa = [f | {"closedPnl": f["closedPnl"] or "4.5"} for f in mundo.ops]
    await mundo.planta(banco)
    bolsa.filas, ref = mundo.bolsa, espera(mundo)
    antes = await cierres(db)
    otras = [await banco.conecta() for _ in range(3)]

    async def bot(c, semilla):
        b, orden = sv.Bot({}, c, None), list(antes)
        random.Random(semilla).shuffle(orden)
        for i in orden:
            await b.correccion("k", {"id": i, "pnl": ref[i][0], "pnl_antes": None, "orden": antes[i][-1]["detalle"]["ordenes"][0],
                                     "ordenes": antes[i][-1]["detalle"]["ordenes"], "nota": "llego el importe de x"})
    r = await asyncio.gather(corre(db, True), corre(otras[0], True, OTRO), bot(otras[1], 1), bot(otras[2], 2))
    for c in otras:
        await c.close()
    ahora = await cierres(db)
    assert set(r[:2]) <= {rc.HECHO, rc.QUEDA}
    assert all(len(f) == len(antes[i]) + 1 and f[:-1] == antes[i] for i, f in ahora.items())
    assert all(f[-1]["pnl_usd"] == pytest.approx(ref[i][0]) for i, f in ahora.items())
    quien = Counter((f[-1]["detalle"]["correccion"].get("origen")) for f in ahora.values())
    assert sum(quien.values()) == 60


@pytest.mark.parametrize("vieja", [False, True])
async def test_el_bot_de_verdad_sigue_despues_del_verbo(banco, db, bolsa, monkeypatch, vieja):
    """Un cierre de L9 (sin importe) o de antes (0): lo corrige el verbo; el bot recibe luego el importe y no lo repite ni lo
    dice por Telegram, tampoco tras reiniciar; y una orden contradictoria posterior si retira la cifra."""
    if vieja:
        nuevo = Libro._resultado

        def antes_de_l9(v):
            r = nuevo(v)
            return {"pnl": sum(f["pnl"] or 0 for f in v["filas"]), "ordenes": r["ordenes"], "nota": v.get("nota")} if r.get("sin_importe") else r
        monkeypatch.setattr(Libro, "_resultado", staticmethod(antes_de_l9))
    t, ops, cuenta = _t0(), [], {}
    bot = sv.Bot(ENTORNO, db, _mundo([[_pos(110000, t)], []], ops, cuenta))
    await _tic(bot, monkeypatch, t)
    ops.append(_op("una", 110000, 110500, "", t + 30_000) | {"createdTime": str(t + 30_000)})
    await _tic(bot, monkeypatch, t + M)
    fin = t + M + ESPERA_MS
    await _tic(bot, monkeypatch, fin)
    [[cierre]] = (await cierres(db)).values()
    assert cierre["pnl_usd"] == (0.0 if vieja else None)
    if vieja:
        monkeypatch.setattr(Libro, "_resultado", staticmethod(nuevo))
    dichos = lambda: [x for x in cuenta["textos"] if x.startswith(("CERRADA", "CORRECCION"))]  # noqa: E731
    assert len(dichos()) == 1

    ops[0]["closedPnl"] = "1.75"
    bolsa.filas = [dict(ops[0])]
    assert await corre(db, escribe=True, ahora=fin) == rc.HECHO
    await _tic(bot, monkeypatch, fin + 60 * M)
    assert bot.libro.importes["una"] == 1.75  # el vivo ya tiene el importe, y calla
    await bot.latido()
    otro = sv.Bot(ENTORNO, db, _mundo([[]], ops, cuenta))
    await otro.carga()
    await _tic(otro, monkeypatch, fin + 120 * M)
    [filas] = (await cierres(db)).values()
    assert [f["pnl_usd"] for f in filas] == [cierre["pnl_usd"], 1.75] and len(dichos()) == 1
    ops.append(_op("otra", 110000, 110500, 1.5, t + 25_000))
    await _tic(otro, monkeypatch, fin + 180 * M)
    [filas] = (await cierres(db)).values()
    assert [f["pnl_usd"] for f in filas] == [cierre["pnl_usd"], 1.75, None]
    assert await corre(db, escribe=True, lote=OTRO, ahora=fin + 180 * M) == rc.HECHO  # la retirada manda: no se repone
    assert await rc.deshaz(db, LOTE, True, OTRO) == rc.HECHO  # ni se deshace lo que ya no vale
    [igual] = (await cierres(db)).values()
    assert igual == filas


# ------------------------------------------------------------------------------------------------ como proceso
PROCESO = f"""
import os, signal, sys
sys.path.insert(0, {str(RAIZ)!r})
import asyncpg
from app.bot import bybit as bb, repara_cierres as rc
bb.BASE, rc.PAUSA_S, muere, n = os.environ["BOLSA"], float(os.environ.get("PAUSA", 0)), int(os.environ.get("MUERE", 0)), 0
def punto():
    global n
    n += 1
    if n == muere:
        os.kill(os.getpid(), signal.SIGKILL)
def envuelve(clase, nombre):
    f = getattr(clase, nombre)
    async def g(*a, **k):
        punto()
        r = await f(*a, **k)
        punto()
        return r
    setattr(clase, nombre, g)
for nombre in ("fetch", "fetchval", "fetchrow", "execute"):
    envuelve(asyncpg.Connection, nombre)
envuelve(bb.Bybit, "get")
r = rc.main(sys.argv[1:])
if "CUENTA" in os.environ:
    open(os.environ["CUENTA"], "w").write(str(n))
sys.exit(r)
"""


def proceso(banco, bolsa, tmp_path, *args, **entorno):
    guion = tmp_path / "proceso.py"
    guion.write_text(PROCESO)
    return subprocess.Popen(
        [sys.executable, str(guion), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=tmp_path,
        env={"PATH": os.environ["PATH"], "BOT_PG_DSN": banco.dsn, "BOLSA": bolsa.url, "BYBIT_API_KEY": "clave-inventada",
             "BYBIT_API_SECRET": "secreto-inventado", "TELEGRAM_BOT_TOKEN": "1:t", "TELEGRAM_CHAT_ID": "42"} | entorno)


async def test_muerto_en_veinte_puntos_la_siguiente_acaba(banco, db, bolsa, tmp_path):
    mundo = Mundo(31, 24)
    await mundo.planta(banco)
    bolsa.filas, ref, ap = mundo.bolsa, espera(mundo), {x["posicion"]: x["ap"] for x in mundo.vidas}
    antes, total, medias = await cierres(db), 0, 0

    async def limpia():
        d = await banco.duena()
        await d.execute("SET session_replication_role = replica; DELETE FROM bot_evaluacion WHERE detalle->'correccion'->>'origen' = 'L9-M'")
        await d.close()
    p = await asyncio.to_thread(proceso(banco, bolsa, tmp_path, "--escribe", CUENTA=str(tmp_path / "n")).communicate)
    assert "Hecho" in p[0], p
    total = int((tmp_path / "n").read_text())
    comprueba(antes, await cierres(db), ref, ap)
    puntos = sorted({1 + k * (total - 1) // 19 for k in range(20)})
    assert len(puntos) == 20
    for punto in puntos:
        await limpia()
        q = proceso(banco, bolsa, tmp_path, "--escribe", MUERE=str(punto))
        await asyncio.to_thread(q.communicate)
        assert q.returncode == -signal.SIGKILL
        hechas = sum(map(len, (await cierres(db)).values())) - sum(map(len, antes.values()))
        medias += 0 < hechas < sum(x[2] for x in ref.values())
        assert await corre(db, escribe=True, lote=OTRO) == rc.HECHO
        comprueba(antes, await cierres(db), ref, ap)
    assert medias >= 5  # de verdad se corto a medias


async def test_nada_de_una_operacion_sale_de_aqui(banco, db, bolsa, tmp_path):
    """Lo que dice (salida y errores: lo que guardaria el journal), /proc de cada proceso y el log de Postgres, en una corrida
    buena, una con el candado de un cierre cogido, una con la base lenta, una parada por la bolsa y al deshacer."""
    mundo = Mundo(41, 60)
    await mundo.planta(banco)
    bolsa.filas = mundo.bolsa
    valores, visto, desde = mundo.valores(), [], banco.log.stat().st_size
    assert len(valores) > 400
    una = next(i for i, x in espera(mundo).items() if x[2])

    def muestrea(p):
        n = 0
        while p.poll() is None:
            for f in ("cmdline", "environ", "status", "comm", "wchan"):
                with contextlib.suppress(OSError):
                    visto.append(Path(f"/proc/{p.pid}/{f}").read_bytes().decode(errors="replace"))
                    n += f == "cmdline"
            time.sleep(.01)
        visto.append(p.stdout.read())
        return n, visto[-1]

    async def lanza(*args, **entorno):
        return await asyncio.to_thread(muestrea, proceso(banco, bolsa, tmp_path, *args, **entorno))
    n, dicho = await lanza()
    assert n > 5 and "Hay cierres por corregir" in dicho

    duena = await banco.duena()
    tx = duena.transaction()
    await tx.start()  # otro tiene el candado de un cierre: espera lo que puede y para
    await duena.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", f"bot_evaluacion:{una}")
    _, dicho = await lanza("--escribe")
    assert "PARADO: la base no contesta" in dicho
    await tx.rollback()
    await duena.execute("CREATE FUNCTION duerme() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN PERFORM pg_sleep(1.1); RETURN NEW; END';"
                        "CREATE TRIGGER a_duerme BEFORE INSERT ON bot_evaluacion FOR EACH ROW EXECUTE FUNCTION duerme()")
    _, dicho = await lanza("--escribe")
    assert "PARADO: la base no contesta" in dicho
    await duena.execute("DROP FUNCTION duerme CASCADE")
    bolsa.fallos = {len(bolsa.pedidos) + 3: FALLOS["importe ilegible"]}
    _, dicho = await lanza("--escribe")
    assert "no se entiende" in dicho
    _, dicho = await lanza("--escribe")
    lote = re.search(r"^lote (l9m-\S+)$", dicho, re.M)[1]
    assert "Hecho" in dicho
    _, dicho = await lanza("--deshace", lote, "--escribe")
    assert "Hecho" in dicho
    _, dicho = await lanza("--escribe", BOT_PG_DSN="postgresql:///no-hay?host=/no/hay")
    assert "PARADO: " in dicho and "Traceback" not in dicho
    await duena.close()

    log = banco.log.read_bytes()[desde:].decode(errors="replace")
    assert log.count("canceling statement due to statement timeout") >= 2  # el log dijo algo de las dos paradas
    texto = "\n".join([*visto, log])
    assert [v for v in valores | {"98.7654"} if v in texto] == []
    assert not re.search(r"(BTC|ETH|SOL)USDT", texto)
    salidas = "\n".join(x for x in visto if "cierres leidos" in x)
    assert "clave-inventada" not in salidas and "secreto-inventado" not in salidas


async def test_solo_pide_lecturas_de_la_lista_y_no_manda_mensajes(banco, db, bolsa, tmp_path):
    mundo = Mundo(51, 30)
    await mundo.planta(banco)
    bolsa.filas = mundo.bolsa
    q = proceso(banco, bolsa, tmp_path, "--escribe")
    await asyncio.to_thread(q.communicate)
    assert q.returncode == rc.HECHO and bolsa.pedidos
    assert {x[:2] for x in bolsa.pedidos} == {("GET", "/v5/position/closed-pnl")}
    assert all(0 <= int(x[2]["endTime"]) - int(x[2]["startTime"]) < SEMANA for x in bolsa.pedidos)
    assert await db.fetchval("SELECT (SELECT count(*) FROM bot_evento) + (SELECT count(*) FROM bot_estado)") == 0


@pytest.mark.parametrize("lote", ["", "l9m-1", "l9m-20261223T060000000001", LOTE + "\n", "../" + LOTE])
def test_un_lote_con_otra_forma_no_llega_a_la_base(lote, capsys):
    assert rc.main(["--deshace", lote]) == rc.MAL and capsys.readouterr().out == "nombre de lote invalido\n"


async def test_un_lote_que_no_hay(db):
    assert await rc.deshaz(db, LOTE, True, OTRO) == rc.MAL

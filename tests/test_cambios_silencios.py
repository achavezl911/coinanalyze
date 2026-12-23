"""T52-A-R · lo que la lista de la mañana no puede callar ni inventar: un silencio, un registro parado, una pasada que falla, una reparacion que
no hubo y una lectura que no cabe. Con Postgres; los ayudantes son los de test_cambios_pasada.py."""

from __future__ import annotations

import asyncio
import os
import random
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app import cambios as k
from app import cambios_pasada as P
from tests.test_cambios_pasada import (  # noqa: F401
    BTC,
    DIA,
    ETH,
    FIN,
    HORA,
    MIN,
    RUTA,
    base,
    cliente,
    filas,
    llano,
    planta_cobertura,
    planta_oi,
    sin_mirar,
)

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL is required")
S = timedelta(seconds=1)


def dice(f):
    return (f["conocido_en"], f["de"], f["a"], f["version"])


class Pool:
    """Una sola conexion; `falla`, las monedas a las que se les cae la lectura."""

    def __init__(self, conn, falla=()):
        self.conn, self.falla = conn, falla

    @asynccontextmanager
    async def acquire(self):
        yield Conexion(self.conn, self.falla) if self.falla else self.conn


class Conexion:
    """La de la base, con lo que cada prueba le estropea."""

    def __init__(self, conn, falla=(), tope=None):
        self.conn, self.falla, self.tope, self.leidas = conn, falla, tope, []

    def __getattr__(self, n):
        return getattr(self.conn, n)

    async def fetch(self, sql, *args, timeout=None):
        if sql.startswith(P.LECTURA_SQL):
            if args[0] in self.falla:
                raise RuntimeError("la lectura se cae")
            self.leidas.append((args[3], args[2]))
            if self.tope and args[2] - args[3] > self.tope:
                await self.conn.fetch("SELECT pg_sleep(30)", timeout=timeout)  # no acaba: la corta el limite de quien lee
        return await self.conn.fetch(sql, *args, timeout=timeout)


# ------------------------------------------------------------------------------------------------- averia 1: no deshace un despliegue
def test_un_silencio_sin_lectura_buena_antes_empieza_en_su_primera_marca():
    """Tras un arranque se sabe el estado por la tabla, pero no cuando se leyo: el silencio empieza en la primera marca sin dato."""
    c = SimpleNamespace(nombre="x", inicial=None, calla=0, gracia=0, veces={}, lados={}, lee=lambda v, est: v, caso=lambda v, est: {"n": 1})
    (h,) = k.avanza(c, k.Estado("a"), [(300, None, "h"), (600, None, "h"), (900, "b", "")])
    assert (h.de, h.a, h.caso["silencio"]) == ("a", "b", {"desde": k.iso(300), "hasta": k.iso(900), "minutos": 5})


async def test_el_silencio_dice_cuanto_duro(base):  # noqa: F811
    """De la ultima marca buena a la que volvio, y los minutos cuentan desde la primera sin dato, no desde la ultima."""
    await planta_oi(base, llano(dias=38, salto=1))
    await base.execute("DELETE FROM derivados_vivo WHERE ts > $1 AND ts < $2", FIN - 3 * HORA, FIN - MIN)
    await P.Pasada().vuelta(base, (BTC,), ahora=FIN + 6 * MIN)  # la gracia de la ultima sin dato
    (f,) = await filas(base, "salto_oi")
    assert P.json.loads(f["caso"])["silencio"] == {"desde": k.iso(int((FIN - 3 * HORA).timestamp())), "hasta": k.iso(int(FIN.timestamp())), "minutos": 175}


async def test_sin_un_dato_distinto_no_hay_version_2(base):  # noqa: F811
    """Una fila que las cuentas de hoy no sacan se queda como esta mientras lo leido sea lo mismo; en cuanto cambia un dato, se retira."""
    await planta_oi(base, llano(dias=38))
    await P.Pasada().vuelta(base, (BTC,), ahora=FIN + 40 * S)
    e = int((FIN - 5 * HORA).timestamp())
    caso = P.json.dumps({"z": -5.0, "cambio_pct": -3.0, "motivo": "a_su_hora", "logica": k.LOGICA})
    await base.fetchval(P.INSERTA_SQL, e, BTC, "salto_oi", "normal", "baja", 0, "prueba", 9, caso, 1)
    await P.Pasada().vuelta(base, (BTC,), ahora=FIN + 2 * MIN)
    assert [f["version"] for f in await filas(base, "salto_oi")] == [1]
    await base.execute("UPDATE derivados_vivo SET oi_base = oi_base * 1.0001 WHERE ts BETWEEN $1 AND $2", FIN - 8 * HORA - MIN, FIN - 8 * HORA)
    await P.Pasada().vuelta(base, (BTC,), ahora=FIN + 3 * MIN)
    assert [(f["version"], f["de"], f["a"]) for f in await filas(base, "salto_oi")] == [(1, "normal", "baja"), (2, "normal", "normal")]


async def test_una_pasada_que_falla_no_toca_healthz(base, cliente):  # noqa: F811
    antes = (await cliente.get("/api/" + "healthz")).json()
    p = P.Pasada()
    p.monedas[BTC] = "de antes"
    await p.vuelta_segura(Pool(base), SimpleNamespace(SYMBOLS=(BTC,)))
    await p.vuelta_segura(Pool(base, falla=(ETH,)), SimpleNamespace(SYMBOLS=(BTC, ETH)))
    d = (await cliente.get("/api/" + "healthz")).json()
    assert d["governed_services"] == antes["governed_services"] and d["status"] == antes["status"]
    assert await base.fetchval("SELECT count(*) FROM pipeline_heartbeat WHERE service LIKE 'cambio%'") == 0
    assert (await cliente.get(RUTA, params={"symbol": "ETH"})).json()["sin_mirar"][0]["motivo"] == "la pasada que mira los cambios está fallando"


# ------------------------------------------------------------------------------------------- averia 3: el silencio de los contratos
@pytest.mark.parametrize("alto", [1.0, 1.08])
@pytest.mark.parametrize("dura", [30 * MIN, 3 * HORA, 2 * DIA])
async def test_un_silencio_se_cuenta_al_volver_y_un_dia_despues_sigue_en_la_lista(base, cliente, dura, alto):  # noqa: F811
    """El 8 % mas de contratos mientras nadie miraba: un cambio, con cuanto duro y entre que horas; sin cambio, ninguno. El silencio queda en la
    lista un dia, aunque el proceso arranque de nuevo."""
    ini = FIN - 25 * HORA - dura  # la ultima buena
    v = llano(dias=20)
    n = len(v)
    hora = [FIN - (n - 1 - i) * 5 * MIN for i in range(n)]
    await planta_oi(base, [None if ini < h <= ini + dura else x * (alto if h > ini else 1.0) for h, x in zip(hora, v, strict=True)])
    vuelve, p = ini + dura + 5 * MIN, P.Pasada()
    await p.vuelta(base, (BTC,), ahora=ini + 40 * S)
    assert await p.vuelta(base, (BTC,), ahora=ini + dura - MIN) == 0
    assert ("salto_oi", ini + 5 * MIN, None) in [(c, datetime.fromtimestamp(a or 0, UTC), z) for c, a, z, _ in await sin_mirar(base)]
    # la ultima marca muda se da por perdida a los diez minutos: hasta entonces su dato puede llegar
    assert await p.vuelta(base, (BTC,), ahora=vuelve + 40 * S) == 0
    n = await p.vuelta(base, (BTC,), ahora=vuelve + 5 * MIN)
    hechos = await filas(base, "salto_oi")
    if alto == 1.0:
        assert n == 0 and hechos == []
    else:
        assert n == 1 and [dice(f) for f in hechos] == [(vuelve, "normal", "sube", 1)]
        caso = P.json.loads(hechos[0]["caso"])
        assert caso["silencio"] == {"desde": k.iso(int(ini.timestamp())), "hasta": k.iso(int(vuelve.timestamp())), "minutos": dura // MIN}
        d = (await cliente.get(RUTA, params={"symbol": "BTC", "desde": (vuelve - HORA).isoformat(), "clases": "salto_oi"})).json()
        assert f"ocurrió en algún momento entre el {ini:%Y-%m-%d} a las {ini:%H:%M} UTC y el {vuelve:%Y-%m-%d} a las {vuelve:%H:%M} UTC" in d["cambios"][0]["texto"]
    de_antes = [(ini + 5 * MIN, vuelve)]

    async def acabados():
        return [(datetime.fromtimestamp(a, UTC), datetime.fromtimestamp(z, UTC)) for c, a, z, _ in await sin_mirar(base) if c == "salto_oi" and z]

    assert await acabados() == de_antes
    assert await P.Pasada().vuelta(base, (BTC,), ahora=vuelve + 23 * HORA + 59 * MIN) == 0  # otro proceso
    assert await acabados() == de_antes
    await P.Pasada().vuelta(base, (BTC,), ahora=vuelve + 24 * HORA)
    assert await acabados() == []


# --------------------------------------------------------------------------------------------- averia 5: una reparacion que no hubo
@dataclass
class Rango:
    """Velas de 5 min y de 4 h: quieta, sale por arriba y se mueve `dias`, y se queda quieta otra vez."""

    dias: int
    fin: datetime = FIN
    velas: list = field(default_factory=list)

    async def planta(self, c):
        ini = self.fin.replace(hour=0) - 44 * DIA
        sale, vuelve = self.fin - (self.dias + 2) * DIA, self.fin - 2 * DIA
        precio, i, t = 100.0, 0, ini
        while t < self.fin:
            movida = sale <= t < vuelve
            precio = precio * (1.0012 if (t - sale) // (12 * HORA) % 2 == 0 else 1 / 1.0012) if movida else precio
            self.velas.append((t, precio * (1 + 0.0006 * ((i * 7) % 5 - 2))))
            t, i = t + 5 * MIN, i + 1
        alta = ("INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, 10, 5, 1, 1) ON CONFLICT DO NOTHING")
        await c.executemany(alta, [(t, BTC, "5min", x, x * 1.0001, x * 0.9999, x) for t, x in self.velas])
        await c.executemany(alta, [(ini - 20 * DIA + j * 4 * HORA, BTC, "4hour", 100.0, 101.2, 98.8, 100.4) for j in range(6 * 64)])


@pytest.mark.parametrize("dias", [3, 5, 9])
async def test_salir_de_un_rango_y_entrar_dias_despues_no_es_una_reparacion(base, dias):  # noqa: F811
    """Entre salir y volver a entrar pasan de tres a nueve dias: cada repaso, con el mismo proceso o con otro, dice lo mismo que la tabla."""
    await Rango(dias).planta(base)
    p, t = P.Pasada(), FIN - (dias + 4) * DIA
    while t <= FIN:
        p = p if t.hour % 7 else P.Pasada()
        await p.vuelta(base, (BTC,), ahora=t + 30 * MIN)
        t += HORA
    hechos = await filas(base, "rango")
    assert [(f["de"], f["a"]) for f in hechos][-2:] == [("en rango", "sale por arriba"), ("sale por arriba", "en rango")], [dice(f) for f in hechos]
    assert {f["version"] for f in hechos} == {1} and hechos[-1]["conocido_en"] - hechos[-2]["conocido_en"] >= dias * DIA - DIA
    # sin memoria guardada se parte de la tabla: lo leido es lo mismo, o no se sabe que se leyo, y no se corrige nada
    await base.execute("DELETE FROM cambio_estado")
    for h in (1, 2, 3):
        assert await P.Pasada().vuelta(base, (BTC,), ahora=FIN + h * HORA) == 0


@pytest.mark.parametrize(("hace", "corrige"), [(70 * HORA, 1), (74 * HORA, 0)])
async def test_se_corrige_lo_de_los_tres_ultimos_dias(base, hace, corrige):  # noqa: F811
    """El salto era un fallo de la fuente y se corrige dos dias y 22 horas despues: entra la version 2. Pasados los tres dias, no."""
    v, salto = llano(dias=36), FIN - 5 * DIA
    i = len(v) - 1 - 5 * 288
    v[i] = v[i] * 1.05
    await planta_oi(base, v)
    p = P.Pasada()
    assert await p.vuelta(base, (BTC,), ahora=salto + 40 * S) == 1
    await p.vuelta(base, (BTC,), ahora=salto + 69 * HORA)
    await base.execute("DELETE FROM derivados_vivo WHERE ts = $1", salto - 10 * S)
    await planta_oi(base, [1000.0], fin=salto)
    assert await p.vuelta(base, (BTC,), ahora=salto + hace) == corrige
    assert [f["version"] for f in await filas(base, "salto_oi")] == [1, 2][:1 + corrige]


# --------------------------------------------------------------------------------------- averia 2: el registro de tendencias parado
class Registro:
    """El lector de T32 de mentira: las velas dicen estos giros."""

    def __init__(self, giros, sin=()):
        self.giros, self.sin, self.memoria = giros, sin, {}

    def __call__(self):
        return self

    async def leer(self, conn, symbol, marcos, ahora):
        out = {}
        for m in marcos:
            paso = {"3m": 3, "9m": 9, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}[m] * MIN
            fin = datetime.fromtimestamp(int(ahora.timestamp()) // int(paso.total_seconds()) * int(paso.total_seconds()), UTC)
            v = SimpleNamespace(desde=fin - 100 * paso, cierra=lambda j, a=fin - 100 * paso, p=paso: a + (j + 1) * p)
            giros = [SimpleNamespace(j=(t - v.desde) // paso - 1, a=1, extremo=1.0) for t in self.giros.get(m, ()) if t <= fin]
            x = SimpleNamespace(estados=[1] * 98 + [None if m in self.sin else 1] * 2, cambios=giros, firme_desde=0, falta_historia=False)
            out[m] = SimpleNamespace(velas=v, lecturas={"D": SimpleNamespace(estados=[], cambios=[], firme_desde=None), "E": x})
        return out


async def test_un_registro_de_tendencias_parado_no_parece_calma(base, monkeypatch):  # noqa: F811
    await base.execute("CREATE TABLE tendencia_giro (symbol text, marco text, definicion text, conocido_ts timestamptz, version smallint, vale boolean, de text, a text)")
    apunta = "INSERT INTO tendencia_giro VALUES ($1, $2, 'E', $3, 1, true, 'baja', 'sube')"
    giros = {"1h": [FIN - 30 * HORA], "3m": [FIN - 6 * MIN]}
    monkeypatch.setitem(sys.modules, "app.tendencia", SimpleNamespace(Lector=Registro(giros)))
    await base.execute(apunta, BTC, "1h", FIN - 30 * HORA)
    p = P.Pasada()

    async def tendencias(t):
        await p.vuelta(base, (BTC,), ahora=t)
        return [x for x in await sin_mirar(base) if x[0].startswith("tendencia") and x[2] is None]

    # un giro de 3 minutos sin apuntar: a los dos periodos justos aun puede ser que no haya pasado; despues, no avanza ninguna
    desde = int((FIN - 6 * MIN).timestamp())
    assert await tendencias(FIN) == [] == await tendencias(FIN + 2 * MIN)
    quieto = "el registro de tendencias no avanza: le falta un giro que ya está en las velas"
    assert await tendencias(FIN + 2 * MIN + S) == [(f"tendencia_{m}", desde, None, quieto) for m in ("1h", "4h", "1d")]
    await base.execute(apunta, BTC, "3m", FIN - 6 * MIN)
    assert await tendencias(FIN + 4 * MIN) == []
    assert {x[1:3] for x in await sin_mirar(base) if x[0].startswith("tendencia")} == {(desde, int((FIN + 4 * MIN).timestamp()))}
    # y una vela cerrada sin estado es solo de su marco, desde esa vela
    p.lectores = {BTC: Registro(giros, sin=("4h",))}
    cierre = int(FIN.timestamp() + 300) // 14400 * 14400
    assert await tendencias(FIN + 5 * MIN) == [("tendencia_4h", cierre - 14400, None, k.MOTIVOS["g"])]


# ------------------------------------------------------------------------------------------------- averia 4 y la decision 9: fallar
async def test_cinco_horas_fallando_y_una_moneda_no_se_lleva_a_las_otras(base, cliente, monkeypatch):  # noqa: F811
    await planta_oi(base, llano(salto=1, dias=16), fin=FIN)
    await planta_oi(base, llano(salto=1, dias=16), activo="ETH", fin=FIN)
    p, dos = P.Pasada(), SimpleNamespace(SYMBOLS=(BTC, ETH))
    await p.vuelta_segura(Pool(base, falla=(BTC,)), dos)
    assert [f["symbol"] for f in await filas(base, "salto_oi")] == [ETH] and set(p.monedas) == {ETH}
    primero = await base.fetchval("SELECT fallo_desde FROM cambio_estado WHERE symbol = $1", BTC)
    await base.execute("UPDATE cambio_estado SET fallo_desde = fallo_desde - interval '5 hours' WHERE symbol = $1", BTC)  # el reloj corre
    for _ in range(3):
        await p.vuelta_segura(Pool(base, falla=(BTC,)), dos)
    d = (await cliente.get(RUTA, params={"symbol": "BTC"})).json()
    assert {x["desde"] for x in d["sin_mirar"]} == {k.iso(int((primero - 5 * HORA).timestamp()))} and len(d["sin_mirar"]) == len(k.CLASES)
    assert all(x["motivo"] != "la pasada que mira los cambios está fallando" for x in (await cliente.get(RUTA, params={"symbol": "ETH"})).json()["sin_mirar"])
    await p.vuelta_segura(Pool(base), dos)
    assert [f["symbol"] for f in await filas(base, "salto_oi")] == [BTC, ETH]


async def test_una_lectura_que_no_acaba_se_hace_por_dias(base, monkeypatch):  # noqa: F811
    """La lectura de 38 dias no acaba nunca; la de uno, si. Nada falla: hoy primero, lo leido no se repite, cada clase en cuanto puede, y al
    final las mismas filas que de una vez."""
    await planta_oi(base, llano(dias=38, salto=600))
    await planta_cobertura(base, (FIN - 60 * MIN, FIN - 40 * MIN))
    monkeypatch.setattr(P, "LIMITE_S", 5.0)
    monkeypatch.setattr(P, "_reloj", iter(range(10**6)).__next__)  # cada mirada al reloj es un segundo: una pieza cada vez
    monkeypatch.setattr(P, "PRESUPUESTO_S", 1.5)
    c, p = Conexion(base, tope=2 * DIA), P.Pasada()
    vueltas, quedan = 0, []
    while BTC not in p.monedas:
        t = FIN + (3 + vueltas) * MIN
        await p.vuelta(c, (BTC,), ahora=t)
        leyendo = [x for x in await sin_mirar(base) if "se está leyendo su historia" in x[3] and x[2] is None]
        quedan.append(len(leyendo))
        if vueltas == 0:
            assert "salto_oi" in {x[0] for x in leyendo} and "hueco" not in {x[0] for x in leyendo} and "faltan 38 de 38 días" in leyendo[0][3]
            assert [f["clase"] for f in await filas(base)] == ["hueco"]
        vueltas += 1
        assert vueltas < 60
    assert quedan == sorted(quedan, reverse=True) and quedan[-1] == 0 and len(set(quedan)) > 3
    piezas = [x for x in c.leidas if x[1] <= FIN + 3 * MIN and x[1] - x[0] <= DIA]
    assert piezas == sorted(piezas, reverse=True) and all(a[0] == b[1] for a, b in zip(piezas, piezas[1:], strict=False)) and len(piezas) == 39
    por_dias = [(f["clase"], *dice(f)) for f in await filas(base)]
    assert (await P.Pasada().vuelta(base, (BTC,), ahora=t), por_dias) == (0, [(f["clase"], *dice(f)) for f in await filas(base)])
    await base.execute("ALTER TABLE cambio DISABLE TRIGGER USER; DELETE FROM cambio; DELETE FROM cambio_estado; ALTER TABLE cambio ENABLE TRIGGER USER")
    await P.Pasada().vuelta(base, (BTC,), ahora=t)
    assert por_dias == [(f["clase"], *dice(f)) for f in await filas(base)] and "salto_oi" in {x[0] for x in por_dias}


async def test_si_se_corta_al_acabar_de_leer_por_dias_no_se_empieza_otra_vez(base, monkeypatch):  # noqa: F811
    """El limite de la moneda vence con los 38 dias ya leidos y sin confirmar: la vuelta siguiente pide solo la cola y el cierre."""
    await planta_oi(base, llano(dias=38, salto=600))
    monkeypatch.setattr(P, "LIMITE_S", 5.0)
    monkeypatch.setattr(P, "PRESUPUESTO_S", 300.0)
    c, p, una_vez, sigue = Conexion(base, tope=2 * DIA), P.Pasada(), [1], P.Pasada._tendencia_quieta

    async def se_corta(self, *a):
        if una_vez:
            raise TimeoutError(una_vez.pop())
        return await sigue(self, *a)

    monkeypatch.setattr(P.Pasada, "_tendencia_quieta", se_corta)
    await p.vuelta_segura(Pool(c), SimpleNamespace(SYMBOLS=(BTC,)))
    leidas = len(c.leidas)
    assert leidas > 38 and p.monedas == {} and await filas(base) == []
    await p.vuelta_segura(Pool(c), SimpleNamespace(SYMBOLS=(BTC,)))
    assert len(c.leidas) == leidas + 2 and set(p.monedas) == {BTC} and p.por_dias == {}
    assert [f["clase"] for f in await filas(base, "salto_oi")] == ["salto_oi"]


async def test_lo_que_cierra_en_el_minuto_del_repaso_sale_a_su_hora(base):  # noqa: F811
    """El repaso de y 20 cae en el mismo minuto que una marca nueva: ese cambio es de ahora, no una reparacion."""
    fin = FIN.replace(minute=0, second=0) - 40 * MIN
    await planta_oi(base, llano(dias=38, salto=1), fin=fin)
    p = P.Pasada()
    await p.vuelta(base, (BTC,), ahora=fin - MIN)
    antes = p.monedas[BTC].repasado
    assert await filas(base, "salto_oi") == [] and await p.vuelta(base, (BTC,), ahora=fin + 40 * S) == 1
    assert p.monedas[BTC].repasado == antes + 1 and P.json.loads((await filas(base, "salto_oi"))[0]["caso"])["motivo"] == "a_su_hora"


async def test_el_repaso_que_no_cabe_no_quita_la_memoria(base, monkeypatch):  # noqa: F811
    """Con la memoria caliente, un repaso que no se puede leer no para los minutos: el salto de ahora sale a su hora."""
    await planta_oi(base, llano(dias=38, salto=1))
    p = P.Pasada()
    await p.vuelta(base, (BTC,), ahora=FIN - 2 * HORA)
    monkeypatch.setattr(P, "LIMITE_S", 5.0)
    assert await p.vuelta(Conexion(base, tope=6 * HORA), (BTC,), ahora=FIN + 40 * S) == 1
    assert P.json.loads((await filas(base, "salto_oi"))[0]["caso"])["motivo"] == "a_su_hora"


# --------------------------------------------------------------------------------------------- las decisiones 10 y 11: nuestros cortes
async def test_un_corte_es_una_linea_y_dice_si_se_repuso(base, cliente):  # noqa: F811
    """Todas las bolsas callan 20 minutos: una linea, que no gasta el tope. Lo que paso despues se lee al servirla; la fila no se toca."""
    calla, t = (FIN - 60 * MIN, FIN - 40 * MIN), FIN + 3 * MIN
    minutos = [(FIN - m * MIN, v) for m in range(-((datetime.now(UTC) - FIN) // MIN), 300) for v in k.VENUES]  # hasta ahora mismo
    alta = "INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) VALUES ($1, $2, 'BTC', 60, 1, true)"
    await base.executemany(alta, [x for x in minutos if not calla[0] <= x[0] < calla[1]])
    assert await P.Pasada().vuelta(base, (BTC,), ahora=t) == 1
    (fila,) = await filas(base, "hueco")
    assert dice(fila) == (calla[0] + 5 * MIN, "con datos", "sin datos de 9 de 9", 1)
    for i in range(4):
        await base.execute(P.INSERTA_SQL, int((calla[0] + (6 + i) * MIN).timestamp()), BTC, "empuja", "spot", "futuros", 0, "x", 1, "{}", 1)

    async def sale():
        d = (await cliente.get(RUTA, params={"symbol": "BTC", "desde": (FIN - 2 * HORA).isoformat()})).json()
        assert [c["clase"] for c in d["cambios"]] == ["hueco", "empuja", "empuja", "empuja"] and d["mas"][0]["n"] == 1
        return d["cambios"][0]["texto"].split("no como cero. ")[1], d["cambios"][0]["cobertura_ahora"]

    texto, hoy = await sale()
    assert texto == f"Volvieron los datos a las {calla[1]:%H:%M} UTC, tras 20 min." and hoy["repuestas"] == []
    dentro = [x for x in minutos if calla[0] <= x[0] < calla[1]]
    await base.executemany(alta, [x for x in dentro if x[1] != "binance_usdm"])
    assert (await sale())[0] == ("Se repuso después lo de " + k.bolsas([v for v in k.VENUES if v != "binance_usdm"]) +
                                 f". Lo de Binance (futuros) sigue faltando; volvieron los datos a las {calla[1]:%H:%M} UTC, tras 20 min.")
    await base.executemany(alta, [x for x in dentro if x[1] == "binance_usdm" and x[0] < calla[0] + 10 * MIN])
    assert "Se repuso después solo en parte lo de Binance (futuros)." in (await sale())[0]
    await base.executemany(alta, [x for x in dentro if x[1] == "binance_usdm" and x[0] >= calla[0] + 10 * MIN])
    texto, hoy = await sale()
    assert texto == "Se repuso después." and hoy["repuestas"] == list(k.VENUES) and hoy["faltan_hasta"] == {}
    assert await filas(base, "hueco") == [fila]


async def test_un_corte_de_todas_repuesto_en_parte_dice_lo_que_falta(base, cliente):  # noqa: F811
    """Las nueve callan 90 minutos y se repone lo que dice cada caso (bolsa -> los primeros minutos). «Solo en parte lo de ninguna bolsa» seria
    lo contrario de lo que paso."""
    a, b = FIN - 100 * MIN, FIN - 10 * MIN
    minutos = [(FIN - m * MIN, v) for m in range(-((datetime.now(UTC) - FIN) // MIN), 300) for v in k.VENUES]  # hasta ahora mismo
    alta = "INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) VALUES ($1, $2, 'BTC', 60, 1, true)"
    await base.executemany(alta, [x for x in minutos if not a <= x[0] < b])
    assert await P.Pasada().vuelta(base, (BTC,), ahora=FIN + 3 * MIN) == 1
    (fila,), otras = await filas(base, "hueco"), [v for v in k.VENUES if v != "okx_spot"]

    def h(t):
        return f"{t:%H:%M} UTC"

    volvio = f"volvieron los datos a las {h(b)}, tras 1 h 30 min."
    hora, media = a + 60 * MIN, a + 30 * MIN
    casos = [
        ({}, "V" + volvio[1:], 0, 0),
        (dict.fromkeys(k.VENUES, 60), f"Se repuso después solo en parte: falta al menos de las {h(hora)} a las {h(b)}.", 0, 9),
        (dict.fromkeys(otras, 60) | {"okx_spot": 30}, f"Se repuso después solo en parte: falta al menos un tramo entre las {h(media)} y las {h(b)}.", 0, 9),
        (dict.fromkeys(otras, 60), f"Se repuso después solo en parte lo de {k.bolsas(otras)}. Lo de OKX (spot) sigue faltando; {volvio}", 0, 8),
        ({"okx_spot": 60}, f"Se repuso después solo en parte lo de OKX (spot). Lo de {k.bolsas(otras)} sigue faltando; {volvio}", 0, 1),
        (dict.fromkeys(otras, 60) | {"okx_spot": 90}, f"Se repuso después lo de OKX (spot). Se repuso después solo en parte lo de {k.bolsas(otras)}.", 1, 8),
        (dict.fromkeys(k.VENUES, 90), "Se repuso después.", 9, 0),
    ]
    for repone, texto, enteras, parte in casos:
        await base.execute("DELETE FROM orderflow_cobertura WHERE symbol = 'BTC' AND ts >= $1 AND ts < $2", a, b)
        await base.executemany(alta, [x for x in minutos if a <= x[0] < a + repone.get(x[1], 0) * MIN])
        (c,) = (await cliente.get(RUTA, params={"symbol": "BTC", "desde": (FIN - 3 * HORA).isoformat()})).json()["cambios"]
        assert c["texto"].split("no como cero. ")[1] == texto
        assert (len(c["cobertura_ahora"]["repuestas"]), len(c["cobertura_ahora"]["repuestas_en_parte"])) == (enteras, parte)
    # el corte sigue: lo repuesto son sus primeros 60 minutos y desde entonces no ha vuelto nada
    await base.execute("DELETE FROM orderflow_cobertura WHERE symbol = 'BTC' AND ts >= $1", hora)
    (c,) = (await cliente.get(RUTA, params={"symbol": "BTC", "desde": (FIN - 3 * HORA).isoformat()})).json()["cambios"]
    assert c["texto"].split("no como cero. ")[1] == f"Se repuso después solo en parte: falta al menos desde las {h(hora)}."
    assert await filas(base, "hueco") == [fila]


# ------------------------------------------------------------------------------------ dias con semilla, contra un programa sencillo
def a_mano(valores, desde, hasta):
    """El programa sencillo: sin memoria ni sumas acumuladas. `valores`: marca -> contratos. Devuelve {marca: (de, a)}."""
    out, estado, cuando = {}, "normal", -10**12
    buenas = sorted(valores)
    for e in range(desde + 300, hasta + 1, 300):
        if e not in valores:
            continue
        antes = [x for x in buenas if x <= e - 3600]
        d = [k.math.log(valores[x] / valores[x - 3600]) for x in buenas if e - 8640 * 300 <= x < e and x - 3600 in valores]
        if not antes or len(d) < 4320:
            continue
        lapso, m = e - antes[-1], sum(d) / len(d)
        z = k.math.log(valores[e] / valores[antes[-1]]) / k.math.sqrt(sum((y - m) ** 2 for y in d) / (len(d) - 1)) / k.math.sqrt(lapso / 3600)
        if estado != "normal" and e - cuando >= 4 * 3600 and (abs(z) < 2 or e - 300 not in valores):
            estado = "normal"
        nuevo = "sube" if z >= 4 else "baja" if z <= -4 else None
        if estado == "normal" and nuevo:
            out[e], estado, cuando = (estado, nuevo), nuevo, e
    return out


@pytest.mark.parametrize("semilla", range(int(os.getenv("T52A_SEMILLAS", "2"))))
async def test_un_dia_con_huecos_paradas_y_datos_tarde(base, semilla):  # noqa: F811
    """Un dia de vueltas con silencios, saltos, el proceso que se para y arranca, y lecturas que llegan horas tarde: al final la tabla dice lo que
    dice el programa sencillo con todo lo que llego, y no hay una sola version 2 sin un dato que cambiara. Con 33 dias detras, como en
    produccion: con menos de 30 una fila escrita no se corrige (`compara`, app/cambios.py)."""
    azar, n = random.Random(semilla), 33 * 288 + 1
    ini, valor, valores = int(FIN.timestamp()) - (n - 1) * 300, 1000.0, {}
    for i in range(n):
        valor *= k.math.exp(azar.gauss(0, 3e-4)) * (azar.choice((0.96, 1.05)) if i > 32 * 288 and azar.random() < 0.02 else 1)
        valores[ini + i * 300] = valor
    ultimo = [e for e in valores if e > int((FIN - DIA).timestamp())]
    huecos, tarde = set(), set()
    for destino, veces in ((huecos, 3), (tarde, 2)):
        for _ in range(veces):
            a = azar.choice(ultimo)
            destino |= set(range(a, a + 300 * azar.choice((1, 4, 13, 40)), 300))
    tarde -= huecos

    async def pon(marcas):
        await base.executemany("INSERT INTO derivados_vivo(ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto, funding_proximo) "
                               "VALUES ($1, $1, 'binance_usdm', 'BTC', $2, 1, 1, 1, 0, $1)",
                               [(datetime.fromtimestamp(e, UTC) - 10 * S, valores[e]) for e in sorted(marcas) if e in valores])

    await pon(set(valores) - huecos - tarde)
    p, t, llegan, para = P.Pasada(), FIN - DIA, sorted(tarde), 0
    while t <= FIN:
        while llegan and llegan[0] + 7200 <= t.timestamp():
            await pon([llegan.pop(0)])
        if azar.random() < 0.04:
            para, p = azar.choice((1, 6, 30)), P.Pasada()
        if para:
            para -= 1
        else:
            await p.vuelta(base, (BTC,), ahora=t + 40 * S)
        t += 5 * MIN
    await pon(llegan)
    for h in (1, 2):
        await p.vuelta(base, (BTC,), ahora=FIN + h * HORA)
    todas = await filas(base, "salto_oi")
    vigentes = {int(f["conocido_en"].timestamp()): (f["de"], f["a"]) for f in todas}  # por version: queda la ultima
    vale = {e: x for e, x in valores.items() if e not in huecos}
    esperado = {e: x for e, x in a_mano(vale, int((FIN - 2 * DIA).timestamp()), int(FIN.timestamp())).items() if e > int((FIN - 3 * DIA + 2 * HORA).timestamp())}
    assert {e: x for e, x in vigentes.items() if x[0] != x[1]} == esperado
    assert not [f for f in todas if f["version"] > 1] or tarde
    assert await P.Pasada().vuelta(base, (BTC,), ahora=FIN + 3 * HORA) == 0


async def test_las_pruebas_no_dejan_nada(base):  # noqa: F811
    await asyncio.sleep(0)
    assert await base.fetchval("SELECT count(*) FROM cambio") == 0

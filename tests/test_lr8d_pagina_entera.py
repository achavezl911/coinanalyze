"""LR8-D (AUD-LR8C, punto 2) · una reposicion no escribe nunca un minuto que le ha llegado corto.

Una pagina corta con codigo 200, o un fichero sin alguna fila, se escribia como minutos enteros, muchas veces con salida 0. Los dobles de
aqui sirven lo operado entero menos lo que la averia se calla, y las velas de 1 minuto de TODO lo operado, como hace la bolsa."""
from __future__ import annotations

import hashlib
import io
import json
import random
import zipfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import todo
from test_lr6_bordes import B
from test_orderflow_repone import RedMuestra, es_vela, operado, velas_de
from test_orderflow_repone_pg import (  # noqa: F401 -- bd y dsn son fixtures
    CAB,
    DIA,
    MIN,
    Ficheros,
    M,
    R,
    bd,
    corre,
    dsn,
    entero,
    fila,
    hueco,
    ms,
)

POR_NUMERO = ["binance_spot", "binance_usdm", "coinbase_spot"]
PAGINAN = [*POR_NUMERO, "bitget_usdt"]
AVERIAS = ["principio", "medio", "final", "vacia", "repetida", "desordenada"]
INI, FIN = ms(M), ms(M + 10 * MIN)
PRECIO = 100000


def filas_de(v: str, ops: list[tuple]) -> list[dict]:
    """ops = [(ms, base)] -> las filas de una fuente que pagina (BTC). Los numeros de Bitget no son seguidos."""
    if v == "bitget_usdt":
        return [{"tradeId": str(10**6 + 2 * i), "price": str(PRECIO), "size": str(q), "side": "Buy", "ts": str(t), "symbol": "BTCUSDT"}
                for i, (t, q) in enumerate(ops)]
    if v == "coinbase_spot":
        return [{"trade_id": 5000 + i, "price": str(PRECIO), "size": str(q), "side": "sell",
                 "time": datetime.fromtimestamp(t / 1000, UTC).isoformat().replace("+00:00", "Z")} for i, (t, q) in enumerate(ops)]
    return [{"a": 5000 + i, "p": str(PRECIO), "q": str(q), "f": i, "l": i, "T": t, "m": False} for i, (t, q) in enumerate(ops)]


def numero(x: dict) -> int:
    return int(x.get("a") or x.get("trade_id") or x["tradeId"])


class Averia:
    """La fuente de `v`. En la pagina `cual` (contando las de mas de una fila), o desde ella en todas, le pasa `que`. Ademas nunca da las de
    `faltan` (numeros). Las velas, siempre las de todo lo operado, mas `sobra` en cada una."""

    def __init__(self, v, filas, que=None, cual=1, siempre=False, faltan=(), azar=None, sobra=D(0), sin_velas=None):
        self.v, self.filas, self.que, self.cual, self.siempre = v, filas, que, cual, siempre
        self.da = RedMuestra(v, [x for x in filas if numero(x) not in set(faltan)])
        self.azar, self.sobra, self.sin_velas = azar or random.Random(1), sobra, sin_velas
        self.n, self.velas, self.pedidas, self.anterior = 0, 0, [], None

    def json(self, url, params, pausa=0.0):
        if es_vela(url):
            self.velas += 1
            if self.sin_velas:
                raise R.Pendiente(self.sin_velas)
            r = velas_de(url, params, operado(self.v, self.filas))
            for x in r["data"] if isinstance(r, dict) else r:
                x[5] = str(D(x[5]) + self.sobra)
            return r
        self.pedidas.append(params)
        r = self.da.json(url, params)
        x = r["data"] if isinstance(r, dict) else r
        if len(x) < 2:
            return r
        self.n += 1
        entera = list(x)
        if self.que and (self.n == self.cual or self.siempre and self.n > self.cual):
            k = self.azar.randint(1, len(x))
            if self.que == "repetida":
                x[:] = self.anterior or x
            elif self.que == "desordenada":
                self.azar.shuffle(x)
            elif self.que == "vacia":
                x.clear()
            else:
                a = {"principio": 0, "medio": self.azar.randint(0, len(x) - k), "final": len(x) - k}[self.que]
                del x[a:a + k]
        self.anterior = entera
        return r


def lee(red, v, ini=INI, fin=FIN, fuente=None):
    """({minuto en ms: (sus operaciones, por que no se prueba, por que vale por la vela)}, el motivo si se paro)."""
    out = {}
    try:
        for s, a in R.por_minuto((fuente or R.FUENTES[v])(red, v, "BTC", ini, fin), ini // 1000, fin // 1000, D(1), D(10**12), v):
            out[s * 1000] = (a.ids, a.ops, a.sin_probar, a.por_vela)
    except (R.Pendiente, R.Invalido) as e:
        return out, str(e)
    return out, None


def juzga(ops: list[tuple], ids: list[str], dado: dict) -> tuple[int, int]:
    """(minutos dados por enteros, cuantos de ellos no lo son)."""
    bien = falsos = 0
    for m, (suyos, n, sin_probar, _) in dado.items():
        if not sin_probar:
            debe = {i for i, (t, _) in zip(ids, ops, strict=True) if m <= t < m + 60_000}
            bien += 1
            falsos += suyos != debe or n != len(debe)
    return bien, falsos


def un_dia_al_azar(azar, ini, fin, cuantas, margen=1_500_000):
    """Operaciones al azar alrededor de un hueco, con minutos vacios, varias en el mismo ms y alguna en los bordes justos."""
    horas = [azar.randrange(ini - margen, fin + margen) for _ in range(cuantas)]
    vacio = azar.randrange(ini - 60_000, fin) // 60_000 * 60_000
    horas = [t for t in horas if not vacio <= t < vacio + 60_000] + azar.sample([ini - 1, ini, fin - 1, fin], azar.randrange(5))
    horas += [ini - margen - 1, fin + margen] + azar.sample(horas, min(5, len(horas)))
    return [(t, D(azar.randrange(1, 9000)) / 1000) for t in sorted(horas)]


# ------------------------------------------------------------------------------------------------- las que paginan
@pytest.mark.parametrize("v", PAGINAN)
def test_1_mil_casos_al_azar_ni_un_minuto_corto(v):
    azar = random.Random(f"LR8-D {v}")
    bien = parados = sin_probar = por_vela = cien_por_cien = 0
    for caso in range(1000):
        fin = INI + azar.randrange(1, 13) * 60_000
        ops = un_dia_al_azar(azar, INI, fin, azar.choice((20, 150, 600, 1800)))
        filas = filas_de(v, ops)
        que = azar.choice([*AVERIAS, None])
        faltan = azar.sample([numero(x) for x in filas], azar.randrange(3)) if caso % 4 == 0 else ()
        red = Averia(v, filas, que, azar.randrange(1, 6), azar.random() < .4, faltan, azar)
        dado, paro = lee(red, v, INI, fin)
        n, falsos = juzga(ops, [str(numero(x)) for x in filas], dado)
        assert falsos == 0, (caso, que, faltan, paro)
        bien, parados = bien + n, parados + bool(paro)
        sin_probar += sum(bool(x[2]) for x in dado.values())
        por_vela += sum(bool(x[3]) for x in dado.values())
        cien_por_cien += n == (fin - INI) // 60_000
        if que in (None, "desordenada", "repetida") and not faltan:              # nada se ha perdido: todo sale, y sin decir nada
            assert (n, paro) == ((fin - INI) // 60_000, None) or que == "repetida" and red.siempre, (caso, que, paro)
    assert bien > 3000 and cien_por_cien > 400 and parados + sin_probar > 50, (bien, cien_por_cien, parados, sin_probar)


@pytest.mark.parametrize("que", AVERIAS)
@pytest.mark.parametrize("v", POR_NUMERO)
def test_1_lo_que_se_calla_una_vez_se_vuelve_a_pedir(v, que):
    """Una sola pagina mala, sea cual sea: los numeros lo ven, se pide otra vez y sale todo. La vela no hace falta."""
    ops = [(t, D(1)) for t in range(INI - 400_000, FIN + 400_000, 300)]
    filas = filas_de(v, ops)
    sano, _ = lee(Averia(v, filas), v)
    for cual in range(1, 6):
        red = Averia(v, filas, que, cual, azar=random.Random(cual))
        assert lee(red, v) == (sano, None) and red.velas == 0
    assert juzga(ops, [str(numero(x)) for x in filas], sano) == (10, 0)


@pytest.mark.parametrize("v", POR_NUMERO)
@pytest.mark.parametrize(("sobra", "prueba"), [(D(0), True), (D("0.00000001"), False), (D("-0.00000001"), False)])
def test_3_un_numero_que_la_bolsa_no_tiene_lo_prueba_la_vela(v, sobra, prueba):
    """Salta un numero, se pide otra vez y tampoco viene: con el volumen exacto de la vela vale, y lo dice; con una unidad de mas o de menos,
    no. Los otros nueve minutos ni la miran."""
    ops = [(t, D(1)) for t in range(INI - 100_000, FIN + 100_000, 1000)]
    filas = filas_de(v, ops)
    i = next(i for i, o in enumerate(ops) if o[0] >= INI + 190_000)
    for x in filas[i:]:                                                                    # nadie lo opero: solo salta la cuenta
        k = "a" if "a" in x else "trade_id"
        x[k] += 1
    red = Averia(v, filas, sobra=sobra)
    dado, paro = lee(red, v)
    n = 5000 + i
    assert paro is None and red.velas == 1 and juzga(ops, [str(numero(x)) for x in filas], dado) == (10 if prueba else 9, 0)
    _, ops_, sin_probar, por_vela = dado.pop(INI + 180_000)
    assert ops_ == 60 and f"falta la operacion {n}, pedida dos veces" in (por_vela if prueba else sin_probar)
    assert not (sin_probar if prueba else por_vela) and not any(x[2] or x[3] for x in dado.values())
    desde = {"coinbase_spot": ("after", n + 1000)}.get(v, ("fromId", n))
    assert sum(p.get(desde[0]) == desde[1] for p in red.pedidas) == 1 + (len(filas) > 1000)


@pytest.mark.parametrize("v", POR_NUMERO)
def test_1_los_bordes_al_ms(v):
    """La ultima de antes y la primera de despues, a un ms: prueban el hueco y no entran. Si falta una de las dos, no hay prueba."""
    ops = [(INI - 1, D(1)), (INI, D(2)), (FIN - 1, D(3)), (FIN, D(4))]
    filas = filas_de(v, ops)
    dado, paro = lee(Averia(v, filas), v)
    assert paro is None and sum(x[1] for x in dado.values()) == 2 and not any(x[2] for x in dado.values())
    assert dado[INI][0] == {"5001"} and dado[FIN - 60_000][0] == {"5002"}
    dado, paro = lee(Averia(v, filas[1:]), v)
    assert dado == {} and "no da la operacion de antes del hueco, que empieza en la 5001" in paro
    dado, paro = lee(Averia(v, filas[:-1]), v)
    assert "se acaba en la operacion 5002" in paro and "o posterior" in paro and FIN - 60_000 not in dado and len(dado) == 9


@pytest.mark.parametrize("v", POR_NUMERO)
def test_1_un_hueco_sin_operaciones_se_prueba_con_las_de_los_lados(v):
    """Una parada de la bolsa (Coinbase, 2026-12-19 16:04-18:13Z): cero de verdad, porque los numeros siguen."""
    filas = filas_de(v, [(INI - 7_000_000, D(1)), (FIN + 7_000_000, D(1))])
    dado, paro = lee(Averia(v, filas), v)
    assert paro is None and [x[1:] for x in dado.values()] == [(0, "", "")] * 10


@pytest.mark.parametrize("v", POR_NUMERO)
def test_1_si_la_vela_no_se_puede_leer_solo_espera_su_minuto(v):
    ops = [(t, D(1)) for t in range(INI - 100_000, FIN + 100_000, 1000)]
    dado, paro = lee(Averia(v, filas_de(v, ops), faltan=[5000 + 100 + 65], sin_velas="HTTP 500"), v)
    assert paro is None and [m for m, x in dado.items() if x[2]] == [INI + 60_000] and "no se pudo leer (HTTP 500)" in dado[INI + 60_000][2]


def test_2_bitget_cada_minuto_contra_su_vela():
    v, ops = "bitget_usdt", [(t, D("0.1")) for t in range(INI - 100_000, FIN + 100_000, 1000)]
    filas = filas_de(v, ops)
    dado, paro = lee(Averia(v, filas, faltan=[10**6 + 2 * (100 + 65)]), v)
    assert paro is None and {m: x[2] for m, x in dado.items() if x[2]} == {INI + 60_000: "lo leido suma 5.9 y su vela publica 6"}
    for sobra in ("0.0001", "-0.0001"):
        assert all(x[2] for x in lee(Averia(v, filas, sobra=D(sobra)), v)[0].values())
    dado, paro = lee(Averia(v, filas, sin_velas="HTTP 429"), v)                            # sin velas no hay nada probado
    assert dado == {} and paro == "sin las velas publicadas no se puede probar: HTTP 429"
    red = Averia(v, filas)
    entera = red.json
    red.json = lambda url, p, pausa=0: entera(url, p) if not es_vela(url) else {"code": "00000", "data": entera(url, p)["data"][1:]}
    dado, _ = lee(red, v)
    assert dado[INI][2] == "la bolsa no publica su vela" and not any(x[2] for m, x in dado.items() if m != INI)
    red.json = lambda url, p, pausa=0: entera(url, p) if not es_vela(url) else {"code": "40034", "msg": "no"}
    assert "velas de bitget_usdt BTCUSDT: contesta {'code': '40034'" in lee(red, v)[1]


# ------------------------------------------------------------------------------------------------- los ficheros
class Visor(R.Red):
    """Los zip de binance_usdm, de memoria: {dia: filas}; el resto, la Red de verdad. Las velas, de `operadas`. Fila: (numero, ms, cantidad)
    y, si no es su numero, la operacion suelta."""

    def __init__(self, dias, operadas):
        super().__init__(intentos=1)
        self.que, self.operadas, self.velas, self.pedidos = {}, operadas, 0, []
        for d, ops in dias.items():
            nombre, b = f"BTCUSDT-aggTrades-{d}.zip", io.BytesIO()
            with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(nombre[:-3] + "csv", "".join(x + "\n" for x in (R.CAB_USDM, *(
                    f"{i},{PRECIO},{q},{(s or [i])[0]},{(s or [i])[0]},{t},false" for i, t, q, *s in ops))))
            self.que[nombre] = b.getvalue()
            self.que[nombre + ".CHECKSUM"] = f"{hashlib.sha256(b.getvalue()).hexdigest()}  {nombre}\n".encode()

    def _publicado(self, url):
        self.pedidos.append(url.rsplit("/", 1)[-1])
        x = self.que.get(self.pedidos[-1])
        if x is None:
            return None
        r = io.BytesIO(x)
        r_ = type("R", (io.BytesIO,), {"length": 0})(r.getvalue())
        return r_

    def json(self, url, params, pausa=0.0):
        assert es_vela(url), url
        self.velas += 1
        return velas_de(url, params, self.operadas)


DIAS = [(DIA + i * timedelta(days=1)).date() for i in (-1, 0, 1)]
F0, F1 = ms(DIA), ms(DIA + timedelta(days=1))
VISPERA = [(698, F0 - 86_400_000 + 5, D(1)), (699, F0 - 5, D(1))]


def quita(azar, x: list) -> list:
    """Sin unas cuantas filas: sueltas, un bloque, las primeras o las ultimas."""
    k, donde = azar.randrange(1, 6), azar.randrange(5)
    a = {0: 0, 1: len(x) - k}.get(donde, azar.randrange(len(x) - k))
    if donde == 2:
        fuera = set(azar.sample(range(len(x)), k))
        return [y for i, y in enumerate(x) if i not in fuera]
    return x[:a] + x[a + k:]


@pytest.mark.parametrize("v", ["bybit_spot", "bybit_linear", "binance_usdm"])
def test_1_mil_ficheros_sin_alguna_fila_ni_un_minuto_corto(v):
    azar = random.Random(f"LR8-D fichero {v}")
    bien = sin_probar = parados = tocados = 0
    for caso in range(1000):
        minutos = azar.randrange(1, 13)
        ini = azar.choice((F0, F0 + 60_000, F1 - minutos * 60_000, ms(M) + azar.randrange(300) * 60_000))
        fin = ini + minutos * 60_000
        horas = [azar.randrange(F0, F1) for _ in range(60)] + [azar.randrange(ini, fin) for _ in range(azar.randrange(80))]
        horas = sorted([*horas, *(F0 + azar.randrange(100_000) for _ in range(6)), *(F1 - 1 - azar.randrange(100_000) for _ in range(6))])
        ops = [(t, D(azar.randrange(1, 9000)) / 1000) for t in horas]
        ids = [f"x{caso}-{i}" for i in range(len(ops))] if v == "bybit_linear" else [str(i + 1) for i in range(len(ops))]
        if v == "binance_usdm":
            suyas = [(700 + i, *o) for i, o in enumerate(ops)]
            ids = [str(x[0]) for x in suyas]
            fuera = quita(azar, suyas) if caso % 10 else suyas
            dias = {DIAS[0]: VISPERA, DIAS[1]: fuera, DIAS[2]: [(700 + len(ops), F1 + 5, D(1)), (701 + len(ops), F1 + 9, D(1))]}
            if azar.random() < .3:
                del dias[azar.choice((DIAS[0], DIAS[2]))]
            red = Visor(dias, ops)
            dado, paro = lee(red, v, ini, fin, R.DiasUsdm().ops)
        else:
            lineas = [fila(v, i, t, PRECIO, q) for i, (t, q) in zip(ids, ops, strict=True)]
            fuera = quita(azar, lineas) if caso % 10 else lineas
            if v == "bybit_spot":
                ids = [f"fichero:{DIAS[1]}:{i}" for i in ids]
            dado, paro = lee(_Todas({str(DIAS[1]): [CAB[v], *fuera]}, ops), v, ini, fin)
        n, falsos = juzga(ops, ids, dado)
        assert falsos == 0, (caso, paro)
        bien, parados, sin_probar = bien + n, parados + bool(paro), sin_probar + sum(bool(x[2]) for x in dado.values())
        tocados += any(ini <= o[0] < fin for o in ops) and len(fuera) < len(ops)
        if len(fuera) == len(ops):
            assert (n, paro) == (minutos, None)
    assert bien > 3500 and sin_probar > 100 and tocados > 500, (bien, sin_probar, parados)


class _Todas(Ficheros):
    """Ficheros con filas de menos, y las velas de todo lo operado."""

    def __init__(self, dias, ops):
        super().__init__(dias)
        self.ops, self.velas = ops, 0

    def json(self, url, params, pausa=0.0):
        self.velas += 1
        return velas_de(url, params, self.ops)


def test_2_bybit_spot_el_numero_de_fila():
    """Del 1 en adelante, de uno en uno. Con el dia entero cada minuto pasa por su vela y solo el final lleva motivo; sin la 1, o sin una
    de en medio, el motivo lo dice."""
    v, ops = "bybit_spot", [(F0 + 5 + i * 60_000, D(1)) for i in range(1440)]
    lineas = [CAB[v], *(fila(v, i + 1, t, PRECIO, q) for i, (t, q) in enumerate(ops))]
    red = _Todas({str(DIAS[1]): lineas}, ops)
    dado, paro = lee(red, v, ms(M), ms(M + 5 * MIN))
    assert paro is None and red.velas == 1 and not any(x[2] or x[3] for x in dado.values())
    dado, _ = lee(red, v, F1 - 120_000, F1)
    assert red.velas == 2 and [bool(x[3]) for x in dado.values()] == [False, True] and "acaba en la 1440" in dado[F1 - 60_000][3]
    dado, _ = lee(_Todas({str(DIAS[1]): lineas[:1] + lineas[2:]}, ops), v, F0, F0 + 180_000)
    assert [bool(x[2]) for x in dado.values()] == [True, False, False] and "la fila 1 lleva el numero 2 y no el 1" in dado[F0][2]
    i = 9 * 60 + 2
    dado, _ = lee(_Todas({str(DIAS[1]): lineas[:i + 1] + lineas[i + 2:]}, ops), v, ms(M), ms(M + 5 * MIN))
    assert [bool(x[2]) for x in dado.values()] == [False, False, True, False, False]
    # el 09:01 y el 09:03 tocan el salto, y su vela los prueba
    assert [bool(x[3]) for x in dado.values()] == [False, True, False, True, False] and "suma 0 y su vela publica 1" in dado[ms(M + 2 * MIN)][2]


def test_2_bybit_spot_una_fila_perdida_antes_de_numerar():
    """El fichero sale numerado del 1 en adelante, sin salto, y le falta una operacion: solo lo ve la vela."""
    v, ops = "bybit_spot", [(F0 + 5 + i * 20_000, D(1)) for i in range(4320)]
    i = (9 * 60 + 2) * 3 + 1
    quedan = ops[:i] + ops[i + 1:]
    red = _Todas({str(DIAS[1]): [CAB[v], *(fila(v, n + 1, t, PRECIO, q) for n, (t, q) in enumerate(quedan))]}, ops)
    dado, paro = lee(red, v, ms(M), ms(M + 5 * MIN))
    assert paro is None and [bool(x[2]) for x in dado.values()] == [False, False, True, False, False]
    assert dado[ms(M + 2 * MIN)][2] == "lo leido suma 2 y su vela publica 3"


def test_2_usdm_una_fila_de_menos_no_tira_el_dia():
    """Antes, un salto de numero en cualquier hora dejaba el dia entero sin valer. Ahora cuesta su minuto."""
    ops = [(i + 700, F0 + 5 + i * 30_000, D(1)) for i in range(2880)]
    vecinos = {DIAS[0]: VISPERA, DIAS[2]: [(3580, F1 + 5, D(1)), (3581, F1 + 6, D(1))]}
    todas = [o[1:] for o in ops]
    i = (9 * 60 + 2) * 2 + 1
    red = Visor({**vecinos, DIAS[1]: ops[:i] + ops[i + 1:]}, todas)
    dias = R.DiasUsdm()
    dado, paro = lee(red, "binance_usdm", ms(M), ms(M + 5 * MIN), dias.ops)
    assert paro is None and [bool(x[2]) for x in dado.values()] == [False, False, True, False, False]
    assert [bool(x[3]) for x in dado.values()] == [False, False, False, True, False]
    assert f"tras la operacion {699 + i} viene la {701 + i}" in dado[ms(M + 2 * MIN)][2] and "suma 1 y su vela publica 2" in dado[ms(M + 2 * MIN)][2]
    # lejos del salto, ni la mira
    red.velas = 0
    assert not any(x[2] or x[3] for x in lee(red, "binance_usdm", ms(M + 60 * MIN), ms(M + 65 * MIN), dias.ops)[0].values()) and red.velas == 0
    # los bordes del dia, con el fichero de al lado, que se lee una vez
    for a in (F0, F1 - 120_000):
        for _ in range(2):
            assert not any(x[2] or x[3] for x in lee(red, "binance_usdm", a, a + 120_000, dias.ops)[0].values()) and red.velas == 0
    zips = [p for p in red.pedidos if p.endswith(".zip")]
    assert sorted(zips) == sorted(f"BTCUSDT-aggTrades-{d}.zip" for d in (DIAS[0], DIAS[1], DIAS[1], DIAS[2]))
    dias.close()
    for corta, a, texto in ((ops[1:], F0, "empieza en la operacion 701, y el del 2026-10-09 acaba en la 699"),
                            (ops[:-1], F1 - 60_000, "acaba en la operacion 3578, y el del 2026-10-11 empieza en la 3580")):
        dado, _ = lee(Visor({**vecinos, DIAS[1]: corta}, todas), "binance_usdm", a, a + 60_000, R.DiasUsdm().ops)
        assert texto in dado[a][2] and "suma 1 y su vela publica 2" in dado[a][2]
    for a, texto in ((F0, "el del 2026-10-09 no se pudo leer"), (F1 - 60_000, "el del 2026-10-11 no se pudo leer")):
        dado, _ = lee(Visor({DIAS[1]: ops}, todas), "binance_usdm", a, a + 60_000, R.DiasUsdm().ops)
        assert texto in dado[a][3] and not dado[a][2]                                     # sin el de al lado, la vela


def test_2_usdm_los_numeros_siguen_y_faltan_operaciones_sueltas():
    """El 2026-10-27 la bolsa perdio media hora y agg_trade_id sube de uno en uno. Los minutos que tocan el agujero, su vela; con SALTO
    sueltas de menos, que es normal, ni se mira."""
    todas = [(F0 + 5 + i * 30_000, D(1)) for i in range(2880)]
    i = (9 * 60 + 2) * 2 + 1
    for faltan, a, corte, mal, texto in (
            (R.SALTO, ms(M + 2 * MIN), i, False, ""), (R.SALTO, ms(M + 2 * MIN), i + 1, True, f"entre la operacion {699 + i} y la {700 + i} faltan 501 sueltas"),
            (R.SALTO + 1, F0, 0, False, "acaba en la 699: entre la operacion 699 y la 700 faltan 501 sueltas"),
            (R.SALTO + 1, F1 - 60_000, 2880, False, "empieza en la 3580: entre la operacion 3579 y la 3580 faltan 501 sueltas")):
        ops = [(700 + n, t, q, 700 + n + faltan * (n >= corte)) for n, (t, q) in enumerate(todas)]
        if mal:                                       # la segunda del 09:02 no esta, y las de detras llevan un numero menos
            ops = ops[:i] + [(n - 1, *x) for n, *x in ops[i + 1:]]
        sigue = ops[-1][0] + 1
        dias = {DIAS[0]: VISPERA, DIAS[1]: ops, DIAS[2]: [(sigue, F1 + 5, D(1), sigue + faltan + mal)]}
        dado, paro = lee(Visor(dias, todas), "binance_usdm", a, a + 60_000, R.DiasUsdm().ops)
        assert paro is None and bool(dado[a][2]) is mal and texto in (dado[a][2] or dado[a][3]) and bool(dado[a][2] or dado[a][3]) is bool(texto)


# ------------------------------------------------------------------------------------------------- la corrida entera
@pytest.fixture
def api_usdm(monkeypatch):
    """Que lo de binance_usdm salga de su API, tenga la edad que tenga."""
    monkeypatch.setattr(R, "API_USDM", timedelta(days=99))


def lo_del_hueco(v: str) -> list[tuple]:
    """El minuto de contraste (`entero`, una operacion de 1) y seis minutos con dos operaciones; cuatro, el hueco."""
    return [(ms(M - 5 * MIN), D(1)), (ms(M - MIN, 30_000), D(1)),
            *((ms(M + i * MIN, x), D(1)) for i in range(6) for x in (7, 40_000)), (ms(M + 60 * MIN), D(1))]


@pytest.mark.parametrize("v", PAGINAN)
async def test_2_lo_que_no_se_prueba_no_se_escribe_y_lo_demas_si(bd, v, api_usdm):  # noqa: F811
    """Al tercer minuto le falta siempre una: se queda como estaba, con su motivo y salida 2; los otros tres se escriben. Con la fuente sana,
    otra corrida lo completa y cierra el hueco."""
    await entero(bd, v, M - MIN)
    await hueco(bd, v, M, M + 4 * MIN)
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',30,1,true)",
                     M + 2 * MIN, v)
    await bd.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',100000,1,0,100000,0,1,0)", M + 2 * MIN, v)
    filas = filas_de(v, lo_del_hueco(v))
    antes, falta = await todo(bd), numero(filas[7])                                   # la segunda del tercer minuto
    for escribe in (False, True):
        inf, log = await corre(bd, Averia(v, filas, faltan=[falta]), v, M, M + 4 * MIN, escribe=escribe)
        assert R.codigo(inf) == 2 and len(inf["pendientes"]) == 1
        assert f"PENDIENTE, sin probar que este entero: {inf['pendientes'][0].split('entero: ')[1].split(' (1 minutos)')[0]}" in log
        assert "lo leido suma 1 y su vela publica 2: 1 minutos (2026-10-10T09:02:00+00:00" in log
        assert inf["cuenta"] == {"hechos": 3 * escribe, "por_escribir": 3 * (not escribe), "pendientes": 1, "fallidos": 0}
        assert "se escriben 3 minutos: 2026-10-10T09:00 .. 2026-10-10T09:01, 2026-10-10T09:03" in log or not escribe
        if not escribe:
            assert await todo(bd) == antes
    cob = "SELECT segundos, operaciones FROM orderflow_cobertura WHERE ts >= $1 ORDER BY ts"
    assert [tuple(f) for f in await bd.fetch(cob, M)] == [(60, 2), (60, 2), (30, 1), (60, 2)]
    assert await bd.fetchval("SELECT compras FROM orderflow_celda WHERE ts = $1", M + 2 * MIN) == 1
    # HUE-1: abierto, solo el minuto sin probar; antes, el hueco entero
    assert [tuple(f) for f in await bd.fetch("SELECT start_ts, end_ts FROM data_gap WHERE status = 'unrecoverable'")] == [
        (M + 2 * MIN, M + 3 * MIN)]
    inf, _ = await corre(bd, Averia(v, filas), v, M, M + 4 * MIN)
    assert R.codigo(inf) == 0 and [tuple(f) for f in await bd.fetch(cob, M)] == [(60, 2)] * 4
    assert await bd.fetchval("SELECT status FROM data_gap") == "recovered"


@pytest.mark.parametrize("v", POR_NUMERO)
async def test_3_probado_por_la_vela_se_escribe_y_lo_dice(bd, v, api_usdm):  # noqa: F811
    await entero(bd, v, M - MIN)
    await hueco(bd, v, M, M + 4 * MIN)
    ops = lo_del_hueco(v)
    filas = filas_de(v, [*ops[:7], (ops[6][0], D(9)), *ops[7:]])                       # el numero que la bolsa no tiene
    del filas[7]
    inf, log = await corre(bd, Averia(v, filas), v, M, M + 4 * MIN)
    assert R.codigo(inf) == 0 and len(inf["minutos"]) == 4 and log.count("probado por la vela publicada") == 1
    assert "2026-10-10T09:02:00+00:00: probado por la vela publicada: " in log and "falta la operacion 5007, pedida dos veces; lo leido suma" in log


@pytest.mark.parametrize("v", PAGINAN)
async def test_2_el_contraste_que_no_se_prueba_no_cuenta(bd, v, api_usdm):  # noqa: F811
    """De los dos minutos de contraste, a uno le falta una: con el otro basta. Si le falta a los dos, no hay contraste: PENDIENTE, y no un
    descuadre de la fuente."""
    ops = lo_del_hueco(v)
    ops[1:1] = [(ms(M - 2 * MIN, 30_000), D(1))]
    filas = filas_de(v, ops)
    for i in (1, 2):
        await entero(bd, v, M - i * MIN)
    await hueco(bd, v, M, M + 4 * MIN)
    antes = await todo(bd)
    inf, log = await corre(bd, Averia(v, filas, faltan=[numero(filas[1]), numero(filas[2])]), v, M, M + 4 * MIN, n=2)
    assert R.codigo(inf) == 2 and await todo(bd) == antes and "PENDIENTE, sin contraste, ninguno de sus 2 minutos se pudo probar: " in log
    inf, log = await corre(bd, Averia(v, filas, faltan=[numero(filas[1])]), v, M, M + 4 * MIN, n=2)
    assert R.codigo(inf) == 0 and len(inf["minutos"]) == 4 and "no cuenta: BTC 2026-10-10T08:58:00+00:00: " in log
    assert "contraste cuadra (1 de 2 minutos exactos)" in log


async def test_2_el_contraste_de_un_segundo_hueco_sin_probar_lo_deja_pendiente(bd):  # noqa: F811
    """El de la corrida cuadra; el del segundo hueco no se prueba: espera ese, y el primero queda escrito."""
    v = "binance_spot"
    lejos = M + 30 * MIN
    ops = sorted([*lo_del_hueco(v), (ms(lejos - MIN, 30_000), D(1)), *((ms(lejos + i * MIN, 7), D(1)) for i in range(2))])
    filas = filas_de(v, ops)
    for t in (M, lejos):
        await entero(bd, v, t - MIN)
        await hueco(bd, v, t, t + 2 * MIN)
    falta = next(numero(x) for x in filas if x["T"] == ms(lejos - MIN, 30_000))
    inf, log = await corre(bd, Averia(v, filas, faltan=[falta]), v, M, lejos + 2 * MIN)
    assert R.codigo(inf) == 2 and inf["cuenta"] == {"hechos": 2, "por_escribir": 0, "pendientes": 2, "fallidos": 0}
    assert "PENDIENTE, sin contraste, ninguno de los 1 minutos enteros de antes sale exacto, y no todos se pudieron probar: " in log


@pytest.mark.parametrize("v", POR_NUMERO)
async def test_2_bordes_no_juzga_lo_que_la_fuente_no_prueba(bd, v):  # noqa: F811
    """60 s y ni una operacion, y a la fuente le falta la suya: antes decia que tampoco opero nadie. Queda sin comparar, salida 2."""
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,0,true)", M, v)
    filas = filas_de(v, [(ms(M - 5 * MIN), D(1)), (ms(M, 9), D(1)), (ms(M + 5 * MIN), D(1))])
    lineas = []
    for red, rc in ((Averia(v, filas, faltan=[5001]), 2), (Averia(v, filas), 1)):
        cuenta = await B.busca(bd, red, [v], DIA, DIA + timedelta(days=1), escribe=False, ahora=M + timedelta(hours=9), log=lineas.append)
        assert B.codigo(cuenta) == rc and cuenta["cortos"] == (rc == 1)
    assert "sin probar que la fuente lo de entero: " in lineas[0] and "falta la operacion 5001" in lineas[0] and "CORTO" in lineas[1]


async def test_2_una_pagina_corta_de_coinbase_ya_no_para_la_corrida(bd):  # noqa: F811
    """Con menos de 1.000 operaciones detras, la pagina siguiente repetia las de antes: RuntimeError («la fuente vuelve atras»)."""
    v = "coinbase_spot"
    await entero(bd, v, M - MIN)
    await hueco(bd, v, M, M + 4 * MIN)
    filas = filas_de(v, lo_del_hueco(v))
    for cual in range(1, 9):
        inf, _ = await corre(bd, Averia(v, filas, "final", cual, azar=random.Random(cual)), v, M, M + 4 * MIN, escribe=False)
        assert R.codigo(inf) in (0, 2)


def test_el_json_de_una_vela_que_no_se_entiende():
    red = Averia("binance_spot", [])
    red.json = lambda *a, **k: {"code": -1121, "msg": json.dumps("Invalid symbol.")}
    with pytest.raises(R.Pendiente, match="velas de binance_spot BTCUSDT: contesta"):
        R._velas(red, "binance_spot", "BTC", INI, FIN)

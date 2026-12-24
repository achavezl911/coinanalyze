"""CIN-2 · una operacion que falta con la conexion abierta se nota, y sus segundos no cuentan.

La bolsa de mentira es la de LR6 (lr6_bolsa): `escucha` y su escritor de verdad, con el reloj de la prueba. Aqui se le cambia lo que
entrega: que operaciones quita, cuales manda tarde, cuales repite y como las numera. Lo que tiene que salir se calcula aparte, de lo que
llego: el tramo va de la ultima que se tenia a la primera que llega detras."""

from __future__ import annotations

import gzip
import json
import logging
import math
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import lr6_bolsa
import lr10s_bolsa as LB
import pytest
from lr6_bolsa import Mundo, Tarde

from app import orderflow as of
from app import orderflow_cobertura as oc
from app.escucha import RACHA_MIN, RENUMERA, SALTOS_TOPE, Escucha, Numeros

M = 1_797_930_000  # 2026-12-22 09:00:00Z
FIXTURE = Path(__file__).with_name("fixtures") / "okx_swap_20261215_0621.json.gz"
# Los que numeran cada moneda de una en una, medido (la tabla de _seguidas); de bybit_spot, solo BTC.
NUMERAN = ("binance_spot", "binance_usdm", "coinbase_spot", "okx_spot", "okx_swap", "deribit_perp", "bybit_spot")
NO_NUMERAN = ("bybit_linear", "bitget_usdt")
VARIAS = ("okx_spot", "okx_swap", "deribit_perp", "bybit_spot")  # las que mandan una lista de operaciones por mensaje


def _une(venue: str, uno: list[str]) -> str:
    """Varias operaciones de la misma moneda en un mensaje."""
    m = [json.loads(x) for x in uno]
    dentro = (lambda x: x["params"]) if venue == "deribit_perp" else (lambda x: x)
    dentro(m[0])["data"] = [d for x in m for d in dentro(x)["data"]]
    return json.dumps(m[0])


class Dado:
    """Un mundo en que cada mensaje se dice entero: `mensajes` = [(cuando llega, activo, [(hora de la bolsa, numero, juntas), ...])]."""

    def __init__(self, monkeypatch, venue: str, mensajes, dura: float = 330, inicio: float = M, cortes=(), crudo=None) -> None:
        orden = sorted(mensajes, key=lambda x: x[0])
        textos = []
        for _llega, a, ops in orden:
            uno = [self._texto(venue, a, *op) for op in ops]
            textos.append(uno[0] if len(uno) == 1 else _une(venue, uno))
        if crudo:
            textos = [crudo(x) for x in textos]

        class Bolsa(lr6_bolsa.Bolsa):
            def __init__(self, *a, **k) -> None:
                super().__init__(*a, **k)
                self.eventos = [(t, "op", activo, i) for i, (t, activo, _o) in enumerate(orden)]
                self.horas = [e[0] for e in self.eventos]

        with monkeypatch.context() as mp:
            mp.setattr(lr6_bolsa, "Bolsa", Bolsa)
            mp.setattr(lr6_bolsa, "mensaje", lambda _v, _a, _ms, i: textos[i])
            self.w = Mundo(mp, venue, inicio, dura, [], lambda _t: Tarde(), cortes, avisos=False)
        self.venue, self.alm = venue, self.w.alm
        self.huecos = defaultdict(int, {k: n for k, n in self.w.base.huecos.items() if k[0] == venue})  # los otros no conectan

    @staticmethod
    def _texto(venue: str, a: str, t: float, numero: int, juntas: int = 1) -> str:
        texto = ORIGINAL(venue, a, round(t * 1000), numero)
        return texto.replace('"count": "1"', f'"count": "{juntas}"') if venue.startswith("okx") else texto

    def seg(self, activo: str, minuto: int) -> int:
        return self.w.finales()[activo, minuto][0]

    def ops(self, activo: str, minuto: int) -> int:
        return self.w.finales()[activo, minuto][1]


ORIGINAL = lr6_bolsa.mensaje


def perdido(c: Numeros) -> list[tuple[float, float, int]]:
    """Lo que falta, se espere aun o ya no: (desde, hasta, cuantas)."""
    return [*c.perdidas, *(x[2:] for x in c.faltan)]


def ritmo(desde: float = M - 25, hasta: float = M + 330, btc: int = 10) -> dict[str, list[tuple[float, int]]]:
    """moneda -> [(hora, numero)]: BTC `btc` por segundo, ETH y SOL dos."""
    return {a: [(round(desde + i / n, 3), 1000 + i) for i in range(int((hasta - desde) * n))]
            for a, n in (("BTC", btc), ("ETH", 2), ("SOL", 2))}


def suelto(f: dict, quita=lambda _a, _t, _n: False) -> list:
    return [(t, a, [(t, n)]) for a, ops in f.items() for t, n in ops if not quita(a, t, n)]


def espera(minuto: int, desde: float, hasta: float) -> int:
    """Los segundos de un minuto al que le falta [desde, hasta], contados al milisegundo y sin nada del colector."""
    a, b = max(round(desde * 1000), minuto * 1000), min(round(hasta * 1000) + 1, minuto * 1000 + 60_000)
    return 60 if b <= a else min(59, (60_000 - (b - a)) // 1000)


# ------------------------------------------------------------------------------------------------- 1 · lo que falta y no llega
@pytest.mark.parametrize("cuantas", [1, 5, 300])
@pytest.mark.parametrize("venue", NUMERAN)
def test_1_lo_que_falta_entre_dos_mensajes(monkeypatch, venue, cuantas):
    """Faltan `cuantas` de BTC desde +70 y la conexion sigue: su minuto pierde de la de antes a la de despues; ETH y SOL, enteros."""
    f = ritmo()
    primero = next(n for t, n in f["BTC"] if t >= M + 70)
    w = Dado(monkeypatch, venue, suelto(f, lambda a, _t, n: a == "BTC" and primero <= n < primero + cuantas), inicio=M - 26)
    antes, luego = (next(t for t, n in f["BTC"] if n == x) for x in (primero - 1, primero + cuantas))
    assert not w.w.salud["caidas"]
    assert w.seg("BTC", M + 60) == espera(M + 60, antes, luego) < 60 and w.ops("BTC", M + 60) == 600 - cuantas
    assert w.huecos == {(venue, "BTC", m): 1 for m in (M - 60, M + 60)} | {(venue, a, M - 60): 1 for a in ("ETH", "SOL")}
    assert {w.seg(a, m) for a in of.ACTIVOS for m in (M, M + 60, M + 120)} == {60, w.seg("BTC", M + 60)}


@pytest.mark.parametrize("cuantas", [1, 5, 300])
@pytest.mark.parametrize("venue", VARIAS)
def test_1_lo_que_falta_dentro_de_un_mensaje(monkeypatch, venue, cuantas):
    """BTC llega en mensajes de 400 operaciones, uno cada 4 s; a uno le faltan `cuantas` de en medio."""
    f = ritmo(btc=100)
    primero = next(n for t, n in f["BTC"] if t >= M + 72)
    grupos = defaultdict(list)
    for t, n in f["BTC"]:
        if not primero <= n < primero + cuantas:
            grupos[(n - primero + 50) // 400].append((t, n))
    m = suelto({a: f[a] for a in ("ETH", "SOL")}) + [(g[-1][0], "BTC", g) for g in grupos.values()]
    assert {len(g) for g in grupos.values()} >= {400 - cuantas}
    w = Dado(monkeypatch, venue, m, inicio=M - 26)
    antes, luego = (next(t for t, n in f["BTC"] if n == x) for x in (primero - 1, primero + cuantas))
    assert w.seg("BTC", M + 60) == espera(M + 60, antes, luego) < 60
    assert [w.seg("BTC", m) for m in (M, M + 120)] == [60, 60] == [w.seg(a, M + 60) for a in ("ETH", "SOL")]


@pytest.mark.parametrize("luego,segundos", [(119.999, (58, 60)), (120.0, (58, 59)), (120.001, (58, 59)), (121.0, (58, 58))])
def test_1_el_borde_del_minuto_al_milisegundo(monkeypatch, luego, segundos):
    """La ultima de antes es de +118.5. La primera de despues, en el ultimo milisegundo del minuto, en el primero del siguiente (en el pudo
    haber otra: ese minuto tampoco esta entero), uno mas alla y un segundo mas alla."""
    f = ritmo()
    btc = [(t, n) for t, n in f["BTC"] if t <= M + 118.5]
    va = btc[-1][1] + 40
    btc += [(M + luego, va), *((round(M + 122 + i / 10, 3), va + 1 + i) for i in range(2000))]
    w = Dado(monkeypatch, "coinbase_spot", suelto({**f, "BTC": btc}), inicio=M - 26)
    assert (w.seg("BTC", M + 60), w.seg("BTC", M + 120)) == segundos
    assert segundos == tuple(espera(m, M + 118.5, M + luego) for m in (M + 60, M + 120))
    assert w.huecos[("coinbase_spot", "BTC", M + 120)] == (segundos[1] < 60)


def test_1_dos_monedas_y_solo_una_pierde_con_su_motivo(monkeypatch):
    """El hueco dice cuantas faltan y entre que horas, y sigue diciendo los segundos donde los lee puerta72."""
    dichos = []
    original = lr6_bolsa.Base.execute

    async def execute(self, sql, *a):
        if "INTO data_gap" in sql and a[0] == "okx_swap":
            dichos.append((a[2], int(a[4].timestamp()), a[3], a[6]))
        return await original(self, sql, *a)

    monkeypatch.setattr(lr6_bolsa.Base, "execute", execute)
    f = ritmo()
    w = Dado(monkeypatch, "okx_swap", suelto(f, lambda a, t, _n: a == "ETH" and (M + 70 < t < M + 73 or t == M + 80)), inicio=M - 26)
    assert w.seg("ETH", M + 60) == 60 - 3 - 1 - 1 and w.seg("BTC", M + 60) == w.seg("SOL", M + 60) == 60
    assert [d for d in dichos if d[1] == M + 60] == [("ETH", M + 60, "disconnect", (
        "orderflow: minuto con 55 s de 60 cubiertos por la conexion de okx_swap; con ella abierta faltan 6 operaciones de ETH en 2 tramos, "
        "de 09:01:10.000 a 09:01:20.500"))]
    assert all("con ella abierta" not in d[3] for d in dichos if d[1] == M - 60)


@pytest.mark.parametrize("venue", NO_NUMERAN)
def test_1_quien_no_numera_de_uno_en_uno_sigue_como_estaba(monkeypatch, venue):
    w = Dado(monkeypatch, venue, suelto(ritmo(), lambda a, t, _n: a == "BTC" and M + 70 < t < M + 73), inicio=M - 26)
    assert w.seg("BTC", M + 60) == 60 and not any(c.apagada or c.faltan for c in w.alm.numeros.values())


def test_1_en_bybit_solo_btc_tiene_cuenta_propia(monkeypatch):
    """ETH y SOL comparten la suya con otros mercados (medido: 24.163 numeros para 10.977 operaciones, y no faltaba ninguna)."""
    w = Dado(monkeypatch, "bybit_spot", suelto(ritmo(), lambda a, t, _n: M + 70 < t < M + 73), inicio=M - 26)
    assert [w.seg(a, M + 60) for a in of.ACTIVOS] == [56, 60, 60]


# ------------------------------------------------------------------------------------------------- 2 · las que llegan tarde
@pytest.mark.parametrize("tarde", [0.2, 2, 70])
@pytest.mark.parametrize("cuantas", [1, 5, 300])
@pytest.mark.parametrize("venue", ["okx_swap", "binance_usdm", "deribit_perp"])
def test_2_si_llegan_mas_tarde_el_tramo_se_cierra(monkeypatch, venue, cuantas, tarde):
    """Las mismas que faltaban llegan `tarde` segundos despues de su hora, tambien revueltas: 60 s, todas dentro y ni un hueco."""
    f = ritmo()
    primero = next(n for t, n in f["BTC"] if t >= M + 62)
    m = suelto(f, lambda a, _t, n: a == "BTC" and primero <= n < primero + cuantas)
    # a la vez, y del reves: cada una parte el tramo que queda
    perdidas = [(t, n) for t, n in f["BTC"] if primero <= n < primero + cuantas]
    m += [(perdidas[-1][0] + tarde + i * 1e-4, "BTC", [x]) for i, x in enumerate(reversed(perdidas))]
    w = Dado(monkeypatch, venue, m, inicio=M - 26)
    assert {w.seg(a, x) for a in of.ACTIVOS for x in (M, M + 60, M + 120)} == {60} and w.ops("BTC", M + 60) == 600
    assert not any(x[2] == M + 60 for x in w.huecos) and not w.alm.numeros[venue, "BTC"].faltan
    assert not w.alm.numeros[venue, "BTC"].perdidas and not w.w.base.rebajas


@pytest.mark.parametrize("venue", VARIAS)
def test_2_las_que_faltaban_llegan_en_el_mensaje_de_la_siguiente(monkeypatch, venue):
    """El ultimo del mensaje sigue al de antes, y delante trae las diez que faltaban: el tramo se cierra igual."""
    f = ritmo()
    fuera = [(t, n, 1) for t, n in f["BTC"] if M + 84.5 <= t < M + 85.5]
    m = suelto(f, lambda a, t, _n: a == "BTC" and M + 84.5 <= t < M + 85.5)
    i = next(i for i, x in enumerate(m) if x[1] == "BTC" and x[0] >= M + 95)
    m[i] = (m[i][0], "BTC", [*fuera, *m[i][2]])
    w = Dado(monkeypatch, venue, m)
    assert len(fuera) == 10 and w.seg("BTC", M + 60) == 60 and not perdido(w.alm.numeros[venue, "BTC"])


def test_2_si_solo_llegan_algunas_queda_lo_que_falta(monkeypatch):
    """Faltan de +70 a +73 y llega, 5 s tarde, la de +71.5: dos tramos en vez de uno, los mismos segundos menos nada."""
    f = ritmo()
    m = suelto(f, lambda a, t, _n: a == "BTC" and M + 70 < t < M + 73)
    n = next(n for t, n in f["BTC"] if t == M + 71.5)
    w = Dado(monkeypatch, "okx_spot", [*m, (M + 76.5, "BTC", [(M + 71.5, n)])], inicio=M - 26)
    assert w.seg("BTC", M + 60) == 56 and w.ops("BTC", M + 60) == 600 - 29 + 1
    assert [(round(d - M, 3), round(h - M, 3), n) for d, h, n in perdido(w.alm.numeros["okx_spot", "BTC"])] == [(70, 71.5, 14), (71.5, 73, 14)]


@pytest.mark.parametrize("tarde", [100, 200])
def test_2_si_llegan_cuando_ya_no_caben_el_hueco_se_queda(monkeypatch, tarde):
    """Su minuto esta cerrado (130 s desde que empieza): no entran en el, y declararlo entero seria mentir."""
    f = ritmo()
    m = suelto(f, lambda a, t, _n: a == "BTC" and M + 90 < t < M + 93)
    m += [(t + tarde, "BTC", [(t, n)]) for t, n in f["BTC"] if M + 90 < t < M + 93]
    w = Dado(monkeypatch, "binance_spot", m, inicio=M - 26)
    assert w.seg("BTC", M + 60) == 56 and w.ops("BTC", M + 60) == 600 - 29 and w.huecos["binance_spot", "BTC", M + 60] >= 1


# ------------------------------------------------------------------------------------------------- 3 · lo que no es un salto
@pytest.mark.parametrize("venue", NUMERAN)
def test_3_ni_repetidas_ni_de_antes_ni_una_segunda_suscripcion(monkeypatch, venue):
    """Cada una dos veces durante 40 s; un bloque de 30 que ya se tenian, otra vez 3 s despues; y una suelta de hace un minuto."""
    f = ritmo()
    m = suelto(f) + [(t + 0.01, a, [(t, n)]) for a in of.ACTIVOS for t, n in f[a] if M + 60 <= t < M + 100]
    m += [(M + 118 + i / 1000, "BTC", [x]) for i, x in enumerate(x for x in f["BTC"] if M + 112 <= x[0] < M + 115)]
    m += [(M + 119, "BTC", [next(x for x in f["BTC"] if x[0] == M + 59)])]
    w = Dado(monkeypatch, venue, m, inicio=M - 26)
    assert {w.seg(a, x) for a in of.ACTIVOS for x in (M, M + 60, M + 120)} == {60} and w.ops("BTC", M + 60) == 600
    assert not any(c.faltan or c.perdidas for c in w.alm.numeros.values())


@pytest.mark.parametrize("nuevo", [1, 5_000_000])
@pytest.mark.parametrize("venue", ["okx_swap", "coinbase_spot", "deribit_perp"])
def test_3_la_bolsa_empieza_otra_cuenta(monkeypatch, venue, nuevo):
    """Desde +75 BTC se numera desde 1, o desde muy lejos: no es una perdida. Y lo que falte despues si."""
    f = ritmo()
    corte = next(i for i, x in enumerate(f["BTC"]) if x[0] >= M + 75)
    f["BTC"] = f["BTC"][:corte] + [(t, nuevo + i) for i, (t, _n) in enumerate(f["BTC"][corte:])]
    w = Dado(monkeypatch, venue, suelto(f), inicio=M - 26)
    assert [w.seg("BTC", x) for x in (M + 60, M + 120)] == [60, 60]
    w = Dado(monkeypatch, venue, suelto(f, lambda a, t, _n: a == "BTC" and M + 130 < t < M + 132), inicio=M - 26)
    assert [w.seg("BTC", x) for x in (M + 60, M + 120)] == [60, 57]


def test_3_la_primera_de_otra_conexion_no_es_un_salto(monkeypatch):
    """Se corta en +70 y vuelve: lo de en medio lo cuenta el corte, como siempre, y no se cuenta otra vez."""
    f = ritmo()
    w = Dado(monkeypatch, "binance_usdm", suelto(f), cortes=[M + 70.05], inicio=M - 26)
    assert w.w.salud["caidas"]["binance_usdm"] == 1 and w.seg("BTC", M + 60) in (58, 59)
    assert not any(c.faltan or c.perdidas for c in w.alm.numeros.values())


@pytest.mark.parametrize("falta", [False, True])
def test_3_okx_junta_varias_y_lo_dice(monkeypatch, falta):
    """Un mensaje con el numero de la ultima y cuantas lleva (medido: el tamano es la suma de las del fichero en los 228.265). Solo es un
    salto lo que `count` no explica."""
    f, n, m = ritmo(), 1000, []
    for i, (t, _n) in enumerate(f["BTC"]):
        juntas = (1, 1, 3, 1, 40)[i % 5]
        n += juntas
        if not (falta and i == 1000):  # 1000 % 5 == 0: una de las de 1
            m.append((t, "BTC", [(t, n, juntas)]))
    t = f["BTC"][1000][0]
    w = Dado(monkeypatch, "okx_swap", suelto({a: f[a] for a in ("ETH", "SOL")}) + m, inicio=M - 26)
    assert M + 60 < t < M + 119 and w.seg("BTC", M + 60) == (59 if falta else 60)
    assert w.alm.numeros["okx_swap", "BTC"].larga + w.alm.numeros["okx_swap", "BTC"].va > 3000


@pytest.mark.parametrize("cuenta", ['"count": "1"', '"sin": "1"', '"count": null'])
def test_3_si_count_no_explica_los_saltos_no_se_declara_nada(monkeypatch, caplog, cuenta):
    """La guarda de lo que no se pudo medir: si `count` no viniera, o no dijera cuantas van juntas, OKX se queda como estaba. Con uno de
    cada tres mensajes de varias (lo medido) la racha no llega nunca a RACHA_MIN; a los SALTOS_TOPE se deja de mirar y se dice."""
    f, n, m = ritmo(btc=20), 1000, []
    for i, (t, _n) in enumerate(f["BTC"]):
        n += (1, 1, 4)[i % 3]
        m.append((t, "BTC", [(t, n, 1)]))
    with caplog.at_level(logging.WARNING):
        w = Dado(monkeypatch, "okx_swap", m, inicio=M - 26, crudo=lambda x: x.replace('"count": "1"', cuenta))
    assert [w.seg("BTC", x) for x in (M, M + 60, M + 120)] == [60] * 3
    assert w.alm.numeros["okx_swap", "BTC"].apagada is ("1" in cuenta and "count" in cuenta)
    assert sum("numeracion_sin_uso venue=okx_swap moneda=BTC" in x for x in caplog.messages) == w.alm.numeros["okx_swap", "BTC"].apagada


# ------------------------------------------------------------------------------------------------- 4 · el 2026-12-15 a las 06:21Z
@pytest.mark.parametrize("quita", [False, True])
def test_4_el_minuto_de_okx_con_su_fichero(monkeypatch, quita):
    """Las operaciones de verdad, del fichero diario publico. Sin BTC de 24,5 a 27,5 s salia con 60 y entero; ETH y SOL, enteros."""
    t0 = int(datetime(2026, 12, 15, 6, 21, tzinfo=UTC).timestamp())
    datos = json.loads(gzip.decompress(FIXTURE.read_bytes()))
    m, faltan = [], []
    for a, x in datos.items():
        for n, ms, _p, _l, _z, juntas in x["m"]:
            if quita and a == "BTC" and 24_500 <= ms < 27_500:
                faltan.append((ms, juntas))
            else:
                m.append((t0 + ms / 1000, a, [(t0 + ms / 1000, x["base"] + n, juntas)]))
    w = Dado(monkeypatch, "okx_swap", m, inicio=t0 - 6, dura=200)
    btc = [ms for n, ms, *_ in datos["BTC"]["m"]]
    antes, luego = max(x for x in btc if x < 24_500), min(x for x in btc if x >= 27_500)
    esperado = espera(t0, t0 + antes / 1000, t0 + luego / 1000) if quita else 60
    assert [w.seg(a, t0) for a in of.ACTIVOS] == [esperado, 60, 60] and esperado == (56 if quita else 60)
    assert ("okx_swap", "BTC", t0) in w.huecos or not quita
    if quita:
        [(_d, _h, n)] = perdido(w.alm.numeros["okx_swap", "BTC"])
        assert n == sum(j for _ms, j in faltan) > 100


# ------------------------------------------------------------------------------------------------- 5 · la cuenta, sola
def _cuenta(hasta: int = 1000) -> Numeros:
    c = Numeros("x")
    for i in range(1, hasta + 1):
        c.sigue(i, 1, i - 1, i)
    return c


@pytest.mark.parametrize("racha,vale", [(RACHA_MIN - 1, False), (RACHA_MIN, True)])
def test_5_hasta_que_la_cuenta_no_se_prueba_no_se_declara(racha, vale):
    """Y lo guardado mientras tanto vale en cuanto se prueba, si aun no se ha soltado."""
    c = _cuenta(racha)
    c.sigue(racha + 3, 1, racha, racha + 1)
    assert bool(c.tramos()) is vale and len(c.faltan) == 1
    for i in range(racha + 4, racha + 3 + RACHA_MIN):
        c.sigue(i, 1, i, i)
    assert c.tramos() == [(racha, racha + 1.001)]


def test_5_llegan_a_trozos_revueltas_y_repetidas():
    c = _cuenta()
    c.sigue(1101, 1, 1000, 1010)
    for a, b in ((1050, 1051), (1001, 1001), (1100, 1100), (1050, 1050), (1002, 1049)):
        c.sigue(b, b - a + 1, 1010, 1000 + (b - 1000) / 10)
    assert [x[:2] + x[4:] for x in c.faltan] == [(1052, 1099, 48)] and c.va == 1101
    c.sigue(1099, 48, 1010, 1009.9)
    assert c.faltan == [] and c.va == 1101 and not c.duda


def test_5_un_mensaje_que_solapa_y_uno_que_salta_lejos():
    c = _cuenta()
    c.sigue(1003, 5, 1000, 1001)  # 999..1003: repite dos y trae tres
    assert c.va == 1003 and not c.faltan
    c.sigue(1003 + RENUMERA + 1, 1, 1001, 1002)  # faltarian RENUMERA justas
    assert len(c.faltan) == 1 and c.faltan[0][4] == RENUMERA
    c.sigue(c.va + RENUMERA + 2, 1, 1002, 1003)
    assert len(c.faltan) == 1


@pytest.mark.parametrize("numero", ["12", None, 0, -4, 1.5])
def test_5_un_numero_que_no_lo_es_empieza_de_nuevo(numero):
    c = _cuenta()
    c.sigue(numero, 1, 1000, 1001)
    c.sigue(1500, 1, 1001, 1002)
    assert c.va == 1500 and not c.faltan


def test_5_muchos_saltos_no_llenan_la_memoria_ni_se_callan():
    """Probada la cuenta, mas de SALTOS_TOPE tramos se juntan los mas viejos: nunca dicen de menos."""
    c = _cuenta()
    for i in range(SALTOS_TOPE + 50):
        c.sigue(1002 + 2 * i, 1, 1000 + i, 1001 + i)
    assert len(c.faltan) == SALTOS_TOPE and not c.apagada and sum(x[4] for x in c.faltan) == SALTOS_TOPE + 50
    assert c.tramos()[0] == (1000, 1051.001) and c.tramos()[-1][1] == 1001 + SALTOS_TOPE + 49 + 0.001
    c.sigue(1001, 1, 5000, 1000.5)  # de las juntadas ya no se sabe cual falta: no se cierran
    assert len(c.faltan) == SALTOS_TOPE


# ------------------------------------------------------------------------------------------------- 6 · los mensajes que no se entienden
@pytest.mark.parametrize("raw,clase", [
    ('{"event":"notice","msg":"WebSocket port 8443 will be retired soon.","code":"64010","connId":"57a2"}', "notice 64010"),
    ('{"event":"error","code":"60012","msg":"Invalid request: secreto","connId":"a"}', "error 60012"),
    ('{"event":"subscribe","arg":{"channel":"trades","instId":"BTC-USDT"},"connId":"57a277e3"}', None),
    ('{"arg":{"channel":"trades","instId":"XRP-USDT"},"data":[]}', "trades"),
    ('{"success":true,"ret_msg":"subscribe","conn_id":"d","op":"subscribe"}', None),
    ('{"success":false,"ret_msg":"error:handler not found","conn_id":"d","op":"subscribe"}', "subscribe fallo"),
    ('{"type":"subscriptions","channels":[]}', None), ('{"type":"last_match","trade_id":1}', None),
    ('{"type":"error","message":"rate limit exceeded"}', "error"),
    ('{"action":"snapshot","arg":{"channel":"trade","instId":"BTCUSDT"},"data":[]}', None),
    ('{"event":"error","arg":{"channel":"trade"},"code":30001,"msg":"x"}', "error trade 30001"),
    ('{"jsonrpc":"2.0","id":1,"result":["trades.BTC-PERPETUAL.100ms"]}', None),
    ('{"jsonrpc":"2.0","id":1,"error":{"message":"bad","code":11050}}', "11050 fallo"),
    ('{"jsonrpc":"2.0","method":"subscription","params":{"channel":"ticker.BTC-PERPETUAL.agg2","data":{}}}', None),
    ('{"stream":"btcusdt@aggTrade","data":{"e":"otra","s":"BTCUSDT"}}', "btcusdt@aggTrade"),
    ("[1,2]", "json list"), ("{}", "sin clase"), ("<html>secreto", "no es json"),
    (json.dumps({"event": "x y;\n<b>" + "z" * 400}), "xyb" + "z" * 29)])
def test_6_la_clase_y_nunca_el_contenido(raw, clase):
    assert oc.clase_rara(raw) == clase


def test_6_una_linea_por_episodio(monkeypatch, caplog):
    """OKX avisa tres veces seguidas y otra vez once minutos despues; y una operacion que no se puede leer se dice por su error."""
    aviso = '{"event":"notice","msg":"secreto","code":"64008"}'
    f = ritmo(hasta=M + 900, btc=2)
    m = suelto(f)
    planta = {M + 61.25, M + 61.3, M + 61.35, M + 725.25}
    m += [(t, "BTC", [(t, 1)]) for t in planta] + [(M + 100.25, "BTC", [(M + 100.25, 2)])]

    def crudo(x: str) -> str:
        return aviso if '"tradeId": "1"' in x else x.replace('"px": "', '"px": "roto') if '"tradeId": "2"' in x else x

    with caplog.at_level(logging.WARNING), pytest.raises(AssertionError):  # Mundo exige que no haya mal formados: aqui hay uno
        Dado(monkeypatch, "okx_swap", m, dura=900, inicio=M - 26, crudo=crudo)
    raros = [x for x in caplog.messages if "mensaje_raro" in x]
    assert raros == ["orderflow_mensaje_raro venue=okx_swap clase=notice 64008",
                     "orderflow_mensaje_raro venue=okx_swap clase=mal formado InvalidOperation",
                     "orderflow_mensaje_raro venue=okx_swap clase=notice 64008"]
    assert "secreto" not in caplog.text


async def test_6_un_codigo_que_cambia_siempre_no_llena_el_registro(caplog):
    alm = of.Almacen({}, {}, M)
    for i in range(1000):
        assert alm.raro("okx_swap", f"error {i}") is None
    dichos = [x.rpartition("clase=")[2] for x in caplog.messages]
    assert dichos == [*(f"error {i}" for i in range(oc.CLASES_TOPE)), "otras"] and len(alm.raros) == oc.CLASES_TOPE + 1


# ------------------------------------------------------------------------------------------------- 7 · el latido
@pytest.mark.parametrize("cuantos,estado", [(0, "ok"), (oc.SALTOS_MAX, "ok"), (oc.SALTOS_MAX + 1, "degraded")])
def test_7_el_latido_cuenta_los_de_24_h(cuantos, estado):
    alm = of.Almacen({}, {}, M)
    for c in alm.coberturas.values():
        c.abre(M)
    alm.numeros["okx_swap", "ETH"] = c = Numeros()
    alm.numeros["okx_spot", "BTC"] = Numeros()
    c.perdidas.extend([(M - 86_401, M - 86_400, 9), *((M - 86_400, M - 86_399.999, 1) for _ in range(cuantos))])
    salud = {"escrito": M, "caidas": {}, "mal_formados": {}}
    st, detalle = of.estado(alm, salud, M)
    assert st == estado and detalle.endswith(f" saltos_24h={f'okx_swap/ETH:{cuantos}' if cuantos else 0}")


# ------------------------------------------------------------------------------------------------- 8 · el contado (app/escucha.py)
@pytest.fixture
def reloj(monkeypatch):
    ahora = [float(M)]
    from app import escucha
    monkeypatch.setattr(escucha.time, "time", lambda: ahora[0])
    return ahora


def _oye(e: Escucha, reloj, desde: int, hasta: int, quita=(), paso: float = 0.1) -> None:
    for i in range(desde, hasta):
        if i not in quita:
            t = M + i * paso
            reloj[0] = t + 0.05
            e.oye("BTC", round(t * 1000), i + 1)


def test_8_el_contado_tambien_nota_lo_que_falta(reloj, caplog):
    """Faltan 30 (3 s) en el segundo minuto: 56 s, ni 60 ni una caida; se dice con la linea que K52 lee. ETH no se entera."""
    from app.escucha import segundos_cubiertos
    e = Escucha("binance")
    e.corte()
    with caplog.at_level(logging.WARNING):
        _oye(e, reloj, 0, 3000, range(700, 730))
        e.oye("ETH", (M + 299) * 1000, 1)
    assert [segundos_cubiertos(M + x, 0, cortes=e.cortes("BTC")) for x in (60, 120, 180)] == [56, 60, 60]
    assert segundos_cubiertos(M + 60, 0, cortes=e.cortes("ETH")) == 60 > segundos_cubiertos(M + 60, 0, cortes=e.cortes())
    [linea] = [x for x in caplog.messages if "operaciones_tiradas" in x]
    assert "n=30 minutos=[BTC 09:01 saltada x30]" in linea and e.tiradas["saltada"] == 30


@pytest.mark.parametrize("guardada,segundos", [(True, 60), (False, 56)])
def test_8_si_llegan_tarde_y_caben_no_falta_nada(reloj, caplog, guardada, segundos):
    from app.escucha import segundos_cubiertos
    e = Escucha("bybit")
    e.corte()
    _oye(e, reloj, 0, 740, range(700, 730))
    for i in range(700, 730):
        e.numera("BTC", i + 1, round((M + i / 10) * 1000), guardada)
    with caplog.at_level(logging.WARNING):
        _oye(e, reloj, 740, 3000)
    assert segundos_cubiertos(M + 60, 0, cortes=e.cortes("BTC")) == segundos
    assert bool(caplog.messages) is not guardada


def test_8_una_tirada_gasta_su_numero_y_un_corte_empieza_de_nuevo(reloj):
    e = Escucha("binance")
    e.numera("BTC", 1, M * 1000, True)  # sin estrenar no cuenta nada
    assert not e.cortes("BTC") and not e._numeros
    e.corte()
    _oye(e, reloj, 0, 300, (250,))
    c = e._numeros["BTC"]
    assert len(c.faltan) == 1
    e = Escucha("binance")
    e.corte()
    _oye(e, reloj, 0, 250)
    e.numera("BTC", "251", None, False)
    _oye(e, reloj, 251, 300)
    e.corte()
    _oye(e, reloj, 400, 500)
    assert not e._numeros["BTC"].faltan


@pytest.mark.parametrize("sin", [None, ""])
def test_8_una_que_no_trae_numero_no_prueba_nada(reloj, sin):
    """None: esa moneda no se numera y no hay cuenta. "": esta vez no lo trajo, y la cuenta empieza de nuevo en la siguiente."""
    e = Escucha("bybit")
    e.corte()
    _oye(e, reloj, 0, 300)
    e.oye("ETH", round((M + 30) * 1000), None)
    assert "ETH" not in e._numeros
    e.oye("BTC", round((M + 30) * 1000), sin)
    assert e._numeros["BTC"].va == (300 if sin is None else 0)
    _oye(e, reloj, 310, 330)
    assert bool(e._numeros["BTC"].faltan) == (sin is None)


@pytest.mark.parametrize("via", ["spot-binance", "spot-bybit"])
@pytest.mark.parametrize("quita", [(), ("BTC",), ("ETH",)])
async def test_8_por_los_consumidores_de_verdad(monkeypatch, caplog, via, quita):
    """binance_consumer y bybit_consumer con cinco por segundo de BTC y de ETH; faltan 15 de una en +84,5. En Bybit solo BTC tiene cuenta
    propia: a ETH se le da la que comparte, que tras 300 seguidas va a saltos, y sigue como estaba."""
    ini = M - 60
    todas = [LB.Op(ini * 1000 + 200 * i + d, a, 100.0, 1.0, True) for i in range(5 * 400) for d, a in ((0, "BTC"), (7, "ETH"))]
    ajenas = {"BTC": 0, "ETH": 0 if via == "spot-binance" else 2}  # lo que gastan otros mercados entre dos, tras 300 seguidas
    numero = {(o.moneda, o.ms): 5_000_000 + i // 2 + ajenas[o.moneda] * max(0, i // 2 - 300) for i, o in enumerate(todas)}
    original = LB._mensajes

    def con_numero(v, ops):
        m = json.loads(original(v, ops))
        if v == "spot-binance":
            m["data"]["a"] = numero[ops[0].moneda, ops[0].ms]
        else:
            for x, o in zip(m["data"], ops, strict=True):
                x["i"] = str(numero[o.moneda, o.ms])
        return json.dumps(m)

    monkeypatch.setattr(LB, "_mensajes", con_numero)
    llegan = [o for o in todas if not (o.moneda in quita and M + 84.5 <= o.ms / 1000 < M + 87.5)]
    with caplog.at_level(logging.WARNING):
        r = await LB.Bolsa(monkeypatch, via, llegan, [LB.Tramo(ini - 0.1, ini, M + 330, para=True)]).corre()
    s = {(a, k): LB.segundos(via, r.filas[a, M + 60 * k]) for a in ("BTC", "ETH") for k in range(4)}
    malo = (quita[0], 1) if quita and (via == "spot-binance" or quita == ("BTC",)) else None
    assert {k: v for k, v in s.items() if v != 60} == ({malo: 56} if malo else {})
    assert [x.split("minutos=")[1].split(" desde_el")[0] for x in caplog.messages if "saltada" in x] == ([f"[{malo[0]} 09:01 saltada x15]"] if malo else [])


def test_8_lo_que_no_vale_de_una_operacion_sigue_sin_valer():
    """valid_trade dejo de llamar a isfinite: los mismos casos que antes, y los bordes."""
    from app.ws_collector import MAX_NOTIONAL_USD, valid_trade
    ahora = int(datetime.now(UTC).timestamp() * 1000)
    raros = [0, -0.0, -1, 5e-324, 1, 100, 10_000_000, 10_000_000.01, 100_000_000, 100_000_001, float("nan"), float("inf"), float("-inf"), "nan", "x", None]
    for p in raros:
        for q in raros:
            try:
                a, b = float(p), float(q)
                vale = math.isfinite(a) and math.isfinite(b) and a > 0 and b > 0 and a <= 10_000_000 and b <= 100_000_000 and a * b <= MAX_NOTIONAL_USD
            except (TypeError, ValueError):
                vale = False
            assert (valid_trade(p, q, ahora) == (a, b, ahora)) if vale else valid_trade(p, q, ahora) is None, (p, q)

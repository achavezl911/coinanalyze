"""M2: la nota preregistrada que decide, plazo a plazo, si la tabla deja de estar SIN CALIBRAR (scripts/toques_nota.py).

Nada de aqui es de 2027: casos y cintas plantadas. Lo que distingue la nota con anos simulados lo mide scripts/toques_simula.py."""
import fcntl
import hashlib
import importlib
import json
import math
import os
import re
import shutil
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import toques_nota as N  # noqa: E402

G, T = N.G, N.T
DIA = G.DIA
UN = timedelta(microseconds=1)
LEE = datetime(2029, 1, 1, tzinfo=UTC)                                   # el primer dia en que se puede leer 24 h: 24 meses, 731 dias
LADOS = tuple(T.LADOS)
BUENA = {(lado, 1): (.4, .4, .2) for lado in LADOS} | {(lado, 2): (.2, .5, .3) for lado in LADOS}
REF = {("largo", 1): (.6, .2, .2), ("corto", 1): (.2, .6, .2), ("largo", 2): (.5, .3, .2), ("corto", 2): (.0, .6, .4)}


def _casos(tabla=BUENA, dias=731, h=24, por_moneda=None):
    """Una ventana al dia y moneda; de cada diez salen justo las que anuncia BUENA, repartidas para que cada mes las tenga."""
    sale = []
    for q, m in enumerate(G.MONEDAS):
        for k in range(dias):
            t = N.DESDE + timedelta(days=k)
            for (lado, ratio), (a, b, _) in BUENA.items():
                r = ((k * 7 + q) % 10 + .5) / 10
                p = (por_moneda or {}).get(m, tabla)[lado, ratio]
                sale.append({"moneda": m, "lado": lado, "cual": "escalado", "ratio": ratio, "horizonte_h": h, "entrada_ts": t, "conocido_ts": t + timedelta(hours=h),
                             "tabla": p, "referencia": REF[lado, ratio], "salio": 0 if r < a else 1 if r < a + b else 2})
    return sale


def _mueve(puntos, **cuales):
    """BUENA con esos puntos pasados del stop al objetivo en los lados que se dicen: largo=1, corto=-1; ratios=(2,) limita."""
    ratios = cuales.pop("ratios", (1, 2))
    return {(lado, r): (p[0] + cuales.get(lado, 0) * puntos / 100, p[1] - cuales.get(lado, 0) * puntos / 100, p[2]) if r in ratios else p
            for (lado, r), p in BUENA.items()}


def _nota(casos, hasta=LEE, h=24):
    return N.puntua(N.filtra(casos, hasta)[0], h, "escalado", hasta)


def _reparos(nota):
    return {(x["lado"], x["ratio"]): x["reparos"] for x in nota["partes"]}


# ---------------------------------------------------------------- que pasa y que no
def test_la_tabla_que_acierta_pasa_y_cada_parte_se_ensena():
    r = _nota(_casos())
    assert r["cumple"] is True and [(x["lado"], x["ratio"]) for x in r["partes"]] == [(lado, x) for lado in LADOS for x in (1, 2)]
    for x in r["partes"]:
        assert x["pasa"] and x["n"] == 3 * 731 and x["meses"] == 24 and set(x["monedas"]) == set(G.MONEDAS)
        assert x["diferencia"]["valor"] == pytest.approx(x["brier_tabla"] - x["brier_sin_sigma"], abs=2e-5) and x["diferencia"]["ic99"][1] < 0
        assert x["salidas"]["objetivo"]["anunciada"] == BUENA[x["lado"], x["ratio"]][0]
    j = r["juntas"]
    assert j["pasa"] and j["reparos"] == [] and j["diferencia"]["ic95"][1] < 0 and abs(j["inclinacion"]["valor"]) < 1e-3 and abs(j["ninguno"]["valor"]) < 1e-3
    json.dumps(r)


def test_la_regla_es_la_dicha_palabra_por_palabra_y_sus_numeros_son_los_del_programa():
    assert N.REGLA["texto"] == (
        "(1) Las cuatro combinaciones juntas: Brier menos referencia con su margen del 95 % bajo 0; inclinación (largos menos cortos) y error de "
        "«ninguno» a no más de 2,5 puntos de 0. (2) En cada una, el error de cada salida con el 0 en su margen del 99 % ensanchado por EXTRA, o a no "
        "más de 2,5 puntos. (3) Una moneda contradice solo si deja el 0 fuera de ese margen y pasa de 5 puntos. (4) Se lee con 12 meses a 4 h, 24 a 8 "
        "y 24 h y 60 a 72 h. A 216 h no se podrá comprobar.")
    assert (N.CERCA, N.LEJOS_MONEDA, N.NIVEL, N.NIVEL_JUNTAS) == (.025, .05, .99, .95) and N.MESES_MINIMOS == {4: 12, 8: 24, 24: 24, 72: 60}
    assert set(N.MINIMOS) == set(N.MESES_MINIMOS) and set(N.MINIMOS) | set(T.NO_COMPROBABLES) == set(G.HORIZONTES) and not set(N.MINIMOS) & set(T.NO_COMPROBABLES)
    for h, n in N.MINIMOS.items():                                       # caben en sus meses, con sitio para unos dias malos, y no en uno menos
        dias = 365.25 * N.MESES_MINIMOS[h] / 12
        assert .9 < n * h / 24 / dias < .96, h
        assert N.DESDE + timedelta(days=dias) <= N.LIMITE + timedelta(days=1)
    assert datetime(2032, 1, 1, tzinfo=UTC) == N.LIMITE and N.REGLA["extra"] == {str(h): list(G.EXTRA[h][:3]) for h in N.MINIMOS}


def test_la_nota_dice_que_a_72_horas_una_tabla_que_acierta_puede_quedarse_sin_calibrar():
    """Va sellado con el programa: desde el 2027-01-01 ya no se puede anadir."""
    dicho = " ".join(N.__doc__.split())
    assert ("A 72 H UNA TABLA QUE ACIERTA SE QUEDA SIN CALIBRAR HASTA UNA DE CADA CUATRO VECES: en el paseo duro pasa el 74 % con el stop escalado "
            "y el 81 % con el fijo (600 porvenires). A ese plazo, «no cumple» no quiere decir que la tabla este equivocada") in dicho


def test_ocho_puntos_al_reves_en_largos_y_cortos_ya_no_pasan():
    casos = _casos(_mueve(8, largo=1, corto=-1))
    y, p = np.eye(3)[[c["salio"] for c in casos]], np.array([c["tabla"] for c in casos])
    assert np.abs((y - p).mean(0)).max() < 2e-3                          # juntos, como en la nota anterior, no se veria nada
    r = _nota(casos)
    assert r["cumple"] is False and all(not x["pasa"] for x in r["partes"])
    assert r["juntas"]["reparos"] == ["inclinación, largos menos cortos: a más de 2,5 puntos de 0"] and r["juntas"]["inclinacion"]["valor"] == pytest.approx(-.08, abs=2e-3)
    assert all({"objetivo: lo anunciado no cabe en lo observado", "stop: lo anunciado no cabe en lo observado"} <= set(v) for v in _reparos(r).values())
    assert r["partes"][0]["inclinacion"]["valor"] == pytest.approx(-.08, abs=2e-3)      # paso menos de lo que anunciaba


@pytest.mark.parametrize("puntos,pasa", [(2.4, True), (-2.4, True), (2.6, False), (-2.6, False), (5, False), (-5, False)])
def test_hasta_dos_puntos_y_medio_vale_y_mas_no(puntos, pasa):
    """Los casos salen repartidos por igual, asi que los margenes son estrechisimos: lo que decide es la distancia."""
    r = _nota(_casos(_mueve(puntos, largo=1, corto=-1)))
    assert r["cumple"] is pasa and r["juntas"]["pasa"] is pasa and all(x["pasa"] is pasa for x in r["partes"])


@pytest.mark.parametrize("puntos,pasa", [(2.4, True), (2.6, False)])
def test_el_error_de_ninguno_de_las_cuatro_juntas(puntos, pasa):
    r = _nota(_casos({k: (a - puntos / 200, b - puntos / 200, c + puntos / 100) for k, (a, b, c) in BUENA.items()}))
    assert r["juntas"]["reparos"] == ([] if pasa else ["error de «ninguno»: a más de 2,5 puntos de 0"]) and r["cumple"] is pasa
    assert r["juntas"]["ninguno"]["valor"] == pytest.approx(-puntos / 100, abs=1e-3)


def test_una_sola_moneda_equivocada_en_cinco_puntos_pasa_y_se_dice():
    """Lo que la regla no ve, y por eso va en cada respuesta (app/toques.py NO_VE)."""
    for puntos, pasa in ((4.9, True), (5.1, False)):
        r = _nota(_casos(por_moneda={"SOL": _mueve(puntos, largo=1, corto=-1)}))
        assert r["cumple"] is pasa and r["juntas"]["pasa"] and all((x["reparos"] == []) is pasa for x in r["partes"]), puntos
        assert pasa or {y[:3] for x in r["partes"] for y in x["reparos"]} == {"SOL"}
    assert "solo en SOL" in T.NO_VE and "R4" not in T.NO_VE


@pytest.mark.parametrize("cuales,mal", [({"largo": 1}, {("largo", 1), ("largo", 2)}), ({"corto": 1}, {("corto", 1), ("corto", 2)}),
                                        ({"largo": 1, "ratios": (2,)}, {("largo", 2)}), ({"corto": -1, "ratios": (1,)}, {("corto", 1)})])
def test_basta_con_que_falle_un_lado_o_un_ratio(cuales, mal):
    r = _nota(_casos(_mueve(8, **cuales)))
    assert r["cumple"] is False and {k for k, v in _reparos(r).items() if v} == mal


def test_una_moneda_que_contradice_tumba_el_plazo_aunque_otra_la_compense():
    r = _nota(_casos(por_moneda={"BTC": _mueve(6, largo=1), "ETH": _mueve(-6, largo=1)}))
    malos = _reparos(r)["largo", 1]
    assert r["cumple"] is False and malos and all(re.fullmatch(r"(BTC|ETH) contradice en (objetivo|stop)", x) for x in malos), malos
    assert {x[:3] for x in malos} == {"BTC", "ETH"} and not _reparos(r)["corto", 1]


def test_sin_ganar_a_la_frecuencia_sin_sigma_no_pasa():
    r = _nota([c | {"tabla": c["referencia"]} for c in _casos()])
    assert r["cumple"] is False and "la tabla no se equivoca menos que la frecuencia sin σ" in r["juntas"]["reparos"]


def test_el_brier_se_mira_en_las_cuatro_juntas_y_no_en_cada_una():
    """Donde la referencia ya acierta, la tabla no puede ganarle: en una combinacion sola no decide."""
    r = _nota([c | ({"referencia": c["tabla"]} if (c["lado"], c["ratio"]) == ("largo", 1) else {}) for c in _casos()])
    assert r["partes"][0]["diferencia"]["valor"] == 0 and r["partes"][0]["pasa"] and r["cumple"] is True


def test_si_solo_fallan_las_cuatro_juntas_no_pasa():
    r = _nota([c | {"referencia": c["tabla"]} for c in _casos()])         # cada una acierta, pero no se gana nada a la referencia
    assert all(x["pasa"] for x in r["partes"]) and not r["juntas"]["pasa"] and r["cumple"] is False


def _m():
    """Todo lejos de 0 y dentro de su margen: cada prueba mueve un extremo o el valor."""
    return {"valor": np.full((4, 5), .2), "li": np.full((4, 5), -.01), "ls": np.full((4, 5), .5)}


@pytest.mark.parametrize("fila,cifra,extremo,valor,reparo", [
    (0, 1, "li", 0.0, ""), (0, 1, "li", 1e-9, "objetivo: lo anunciado"), (0, 2, "ls", 0.0, ""), (0, 2, "ls", -1e-9, "stop: lo anunciado"),
    (0, 3, "li", 1e-9, "ninguno: lo anunciado"), (0, 0, "ls", -.5, ""), (0, 4, "ls", -.5, ""),       # el Brier y la inclinacion de cada una informan
    (1, 1, "li", 1e-9, "BTC contradice en objetivo"), (3, 3, "ls", -1e-9, "SOL contradice en ninguno"), (2, 0, "ls", -.5, ""), (2, 4, "ls", -.5, ""),
])
def test_cada_condicion_en_su_borde(fila, cifra, extremo, valor, reparo):
    m = _m()
    assert N.reparos(m) == []
    m[extremo][fila, cifra] = valor
    sale = N.reparos(m)
    assert (len(sale) == 1 and reparo in sale[0]) if reparo else sale == [], sale
    for signo in (1, -1):                                                # y fuera del margen, a no mas de 2,5 puntos (5 una moneda) tambien vale
        tope = .05 if fila else .025
        for valor_, vale in ((tope, True), (np.nextafter(tope, 1), False)):
            m["valor"][fila, cifra] = signo * valor_
            assert (N.reparos(m) == []) is (vale or not reparo), (signo, valor_)


@pytest.mark.parametrize("cual,campo,valor,reparo", [
    (0, "ls", -1e-9, ""), (0, "ls", 0.0, "no se equivoca menos"), (0, "ls", .01, "no se equivoca menos"), (0, "ls", np.nan, "no se equivoca menos"),
    *((k, "valor", s * x, r if mal else "") for k, r in ((1, "inclinación"), (2, "error de «ninguno»")) for s in (1, -1) for x, mal in ((.025, False), (np.nextafter(.025, 1), True))),
    (1, "valor", np.nan, "inclinación"), (1, "ls", -.5, ""), (2, "li", .5, "")])                    # ahi el margen no cuenta
def test_las_cuatro_juntas_en_su_borde(cual, campo, valor, reparo):
    m = {"valor": np.array([-.03, .01, -.01]), "li": np.array([-.05, 0, 0]), "ls": np.array([-.02, 0, 0])}
    assert N.reparos_juntas(m) == []
    m[campo][cual] = valor
    sale = N.reparos_juntas(m)
    assert (len(sale) == 1 and reparo in sale[0]) if reparo else sale == [], sale


def test_las_cuatro_juntas_cuentan_los_cortos_al_reves_y_su_margen_es_del_95():
    g = np.random.default_rng(8)
    partes, x, mes = {}, [], []
    for lado in LADOS:
        for ratio in (1, 2):
            n = int(g.integers(300, 500))
            m, salio, p, ref = np.sort(g.integers(0, 24, n)), g.integers(0, 3, n), g.dirichlet((4, 4, 2), n), g.dirichlet((3, 3, 3), n)
            partes[lado, ratio] = (m, np.zeros(n, int), p, ref, salio)
            y = np.eye(3)[salio]
            for k in range(n):
                e = y[k] - p[k]
                x.append((sum((p[k] - y[k]) ** 2) - sum((ref[k] - y[k]) ** 2), (1 if lado == "largo" else -1) * (e[0] - e[1]) / 2, e[2]))
            mes += m.tolist()
    j, x, mes = N.medidas_juntas(partes), np.array(x), np.array(mes)
    w, f = np.random.default_rng(32052).multinomial(24, [1 / 24] * 24, 10000), math.sqrt(24 / 23) * 2.068657610 / 1.96
    for c in range(3):
        medias = (w @ np.bincount(mes, x[:, c], 24)) / (w @ np.bincount(mes, minlength=24))
        q, centro = np.quantile(medias, [.025, .975]), x[:, c].mean()
        assert j["valor"][c] == pytest.approx(centro) and (j["li"][c], j["ls"][c]) == pytest.approx(tuple(centro + (q - centro) * f)), c


def test_el_margen_es_del_99_por_meses_y_ensanchado():
    """La misma cuenta escrita aparte, en total y para una moneda."""
    g = np.random.default_rng(5)
    n = 1200
    mes, moneda, salio = np.sort(g.integers(0, 12, n)), g.integers(0, 3, n), g.integers(0, 3, n)
    p, ref = g.dirichlet((4, 4, 2), n), g.dirichlet((3, 3, 3), n)
    extra = (1.4, 1.25, 1.7)
    m = N.medidas(mes, moneda, p, ref, salio, extra)
    y = np.eye(3)[salio]
    cifras = {0: ((p - y) ** 2 - (ref - y) ** 2).sum(1), 1: y[:, 0] - p[:, 0], 2: y[:, 1] - p[:, 1], 3: y[:, 2] - p[:, 2], 4: ((y - p)[:, 0] - (y - p)[:, 1]) / 2}
    w = np.random.default_rng(32052).multinomial(12, [1 / 12] * 12, 10000)
    f = math.sqrt(12 / 11) * 3.105806516 / 2.576
    for fila, s in ((0, np.ones(n, bool)), (2, moneda == 1)):
        for k, x in cifras.items():
            medias = (w @ np.bincount(mes[s], x[s], 12)) / (w @ np.bincount(mes[s], minlength=12))
            q, c = np.quantile(medias, [.005, .995]), x[s].mean()
            assert (m["li"][fila, k], m["ls"][fila, k]) == pytest.approx(tuple(c + (q - c) * f * (1, *extra, 1)[k])), (fila, k)


# ---------------------------------------------------------------- ausentes, tardios, repetidos, en desorden
def test_los_casos_malos_se_cuentan_aparte_y_no_mueven_la_nota():
    casos = _casos()
    limpio = _nota(casos)
    assert _nota(casos[::-1]) == limpio
    uno = casos[0]
    otra = {"entrada_ts": uno["entrada_ts"] + timedelta(hours=1), "conocido_ts": uno["conocido_ts"] + timedelta(hours=1)}
    malos = [uno, uno | {"entrada_ts": N.DESDE - UN}, uno | otra | {"conocido_ts": LEE + UN}, uno | otra | {"tabla": None},
             uno | otra | {"conocido_ts": uno["conocido_ts"]}, uno | otra | {"tabla": (.9, .3, .1)}, uno | otra | {"ratio": 3}, uno | otra | {"cual": "otro"}]
    valen, fuera = N.filtra(casos + malos, LEE)
    assert fuera == {"anterior_al_preregistro": 1, "posterior_a_la_lectura": 1, "repetido": 1, "sin_dato": 1, "imposible": 4}
    assert N.puntua(valen, 24, "escalado", LEE) == limpio and len(valen) == len(casos)


# ---------------------------------------------------------------- cuando se lee
def test_se_prorroga_mes_a_mes_hasta_el_minimo_contando_sin_mirar_que_salio():
    todos = _casos(dias=731 + 70)
    def quita(cuantos):                                                  # a ETH, en un solo ratio, repartidos en varios meses
        fuera = {N.DESDE + timedelta(days=9 * k) for k in range(cuantos)}
        return [c for c in todos if c["moneda"] != "ETH" or c["ratio"] != 2 or c["entrada_ts"] not in fuera]
    justo, falta = 731 - N.MINIMOS[24], 732 - N.MINIMOS[24]
    lejos = LEE + timedelta(days=65)
    def corte(casos, ahora=lejos):
        return N.corte(N.filtra(casos, ahora)[0], 24, "escalado", ahora)
    assert corte(quita(justo)) == LEE and corte(quita(falta)) == datetime(2029, 2, 1, tzinfo=UTC)
    assert corte(quita(falta), datetime(2029, 2, 1, tzinfo=UTC) - UN) is None and corte(todos, LEE - UN) is None
    assert corte([c | {"salio": 2} for c in quita(falta)]) == datetime(2029, 2, 1, tzinfo=UTC)        # el resultado no la mueve
    sin_junio = [c for c in todos if (c["entrada_ts"].year, c["entrada_ts"].month) != (2027, 6)]          # bastan ventanas (701), pero son 23 meses
    assert corte(sin_junio) == datetime(2029, 2, 1, tzinfo=UTC)
    assert N.fines_de_mes()[-1] == N.LIMITE and len(N.fines_de_mes()) == 49


@pytest.mark.parametrize("h,dia", [(4, datetime(2028, 1, 1, tzinfo=UTC)), (8, LEE), (24, LEE), (72, datetime(2032, 1, 1, tzinfo=UTC))])
def test_cada_plazo_se_puede_leer_desde_su_fecha_y_no_un_mes_antes(h, dia):
    ventanas = [N.DESDE + timedelta(hours=h * k) for k in range(int((dia - N.DESDE) / timedelta(hours=h)))]
    casos = [{"moneda": m, "lado": lado, "cual": "fijo", "ratio": r, "horizonte_h": h, "entrada_ts": t, "conocido_ts": t + timedelta(hours=h), "salio": 0}
             for m in G.MONEDAS for lado in LADOS for r in (1, 2) for t in ventanas]
    assert N.corte(casos, h, "fijo", dia) == dia and N.corte(casos, h, "fijo", dia - UN) is None
    assert N.corte([c for c in casos if (c["entrada_ts"].month, c["entrada_ts"].year) != (3, 2027)], h, "fijo", dia) is None      # un mes sin ventanas


def _dos(casos):
    """Los mismos casos en los dos stops."""
    return [c | {"cual": cual} for c in casos for cual in N.CUALES]


def _lectura(carpeta, cual="escalado", h=24):
    return json.loads(N.ruta_lectura(carpeta, h, cual).read_text(encoding="utf-8"))


SIN_MOMENTO = ("momento", "fuera", "empezada_antes")


def _sin(x):
    return {k: v for k, v in x.items() if k not in SIN_MOMENTO}


def test_leer_tarde_da_lo_mismo_que_leer_a_tiempo_y_no_hay_segunda_lectura(tmp_path):
    por_sigma = {N.SIGMA_SERVIDA: _dos(_casos(dias=731 + 70)), "estudio": _dos(_casos(_mueve(8, corto=1), dias=731 + 70))}
    dos = []
    for k, ahora in enumerate((LEE, LEE + timedelta(days=66))):
        carpeta = tmp_path / str(k)
        carpeta.mkdir()
        dice, a_medias = N.lee(por_sigma, carpeta, ahora, {"cinta": "c"})
        assert a_medias == 0 and "24 h, stop escalado (2,00 %): leída, cumple" in dice and "24 h, stop fijo (2,50 %): leída, cumple" in dice
        assert sum("se prorroga" in x for x in dice) == 6 and dice[-1] == "216 h: no se podrá comprobar; no se lee" and sorted(f.name for f in carpeta.iterdir()) == ["lectura-24h-escalado.json", "lectura-24h-fijo.json"]
        dos.append(_lectura(carpeta))
    assert _sin(dos[0]) == _sin(dos[1])
    a = dos[0]
    assert a["cumple"] is True and a["hasta"] == LEE.isoformat() and a["n_por_moneda"] == {"BTC": 731, "ETH": 731, "SOL": 731} and (a["meses"], a["meses_minimo"]) == (24, 24)
    assert a["con_la_sigma_del_estudio"]["cumple"] is False and a["con_la_sigma_del_estudio"]["decide"] is False       # informa y no decide
    antes = [f.read_bytes() for f in sorted(carpeta.iterdir())]
    dice, a_medias = N.lee({k: [] for k in por_sigma}, carpeta, ahora, {})
    assert a_medias == 0 and "24 h, stop escalado (2,00 %): ya leída; no hay segunda lectura (lectura-24h-escalado.json)" in dice
    assert [f.read_bytes() for f in sorted(carpeta.iterdir())] == antes


def test_cada_stop_se_lee_por_su_cuenta_y_la_banda_va_del_menor_al_mayor_que_pasa(tmp_path):
    bien, mal = _casos(), _casos(_mueve(8, largo=1, corto=-1))
    for k, (escalado, fijo, banda) in enumerate(((bien, bien, (.02, .025)), (bien, mal, (.02, .02)), (mal, bien, (.025, .025)), (mal, mal, None))):
        carpeta = tmp_path / str(k)
        carpeta.mkdir()
        casos = [c | {"cual": "escalado"} for c in escalado] + [c | {"cual": "fijo"} for c in fijo]
        N.lee({N.SIGMA_SERVIDA: casos, "estudio": []}, carpeta, LEE, {})
        assert N.bandas(carpeta) == {4: None, 8: None, 24: banda, 72: None, 216: None}
        assert (_lectura(carpeta)["cumple"], _lectura(carpeta, "fijo")["cumple"]) == (escalado is bien, fijo is bien)
    solo = [c for c in bien if c["cual"] == "escalado"]                   # el que no tiene ventanas espera, y no arrastra al otro
    carpeta = tmp_path / "solo"
    carpeta.mkdir()
    dice, _ = N.lee({N.SIGMA_SERVIDA: solo, "estudio": []}, carpeta, LEE, {})
    assert [f.name for f in carpeta.iterdir()] == ["lectura-24h-escalado.json"] and "24 h, stop fijo (2,50 %): sin dato, {'BTC': 0" in " ".join(dice)


# ---------------------------------------------------------------- una lectura no se pierde
class Muere(BaseException):
    """Lo que no se puede atrapar: el proceso se acaba ahi."""


def _para(monkeypatch, paso, error):
    """Hace que falle justo ese paso de la lectura de 24 h escalado, una sola vez."""
    nombre, vez = {"reserva": ("reserva", 0), "nota": ("puntua", 0), "guardar la nota": ("acaba", 0), "nota que informa": ("puntua", 1),
                   "informa": ("informa", 0), "guardar la que informa": ("acaba", 1)}[paso]
    veces, de_verdad = [], getattr(N, nombre)

    def falla(*x):
        veces.append(1)
        if len(veces) == vez + 1:
            raise error("aqui")
        return de_verdad(*x)
    monkeypatch.setattr(N, nombre, falla)


PASOS_DE_LEER = ("reserva", "nota", "guardar la nota", "nota que informa", "informa", "guardar la que informa")


@pytest.mark.parametrize("error", [RuntimeError, OSError, Muere])
@pytest.mark.parametrize("paso", PASOS_DE_LEER)
def test_un_fallo_en_cualquier_paso_no_pierde_la_lectura(tmp_path, monkeypatch, paso, error):
    """Falle lo que falle, y aunque el proceso muera, al volver a correr esta lo que decide, igual que sin fallo."""
    por_sigma = {N.SIGMA_SERVIDA: _dos(_casos()), "estudio": _dos(_casos(_mueve(8, corto=1)))}
    limpia, rota = tmp_path / "limpia", tmp_path / "rota"
    limpia.mkdir()
    rota.mkdir()
    comun = {"huellas_cinta": {"BTC": "x"}}
    N.lee(por_sigma, limpia, LEE, comun)
    with monkeypatch.context() as m:
        _para(m, paso, error)
        if error is Muere:
            with pytest.raises(Muere):
                N.lee(por_sigma, rota, LEE, comun)
        else:
            dice, a_medias = N.lee(por_sigma, rota, LEE, comun)
            assert (a_medias == 1) == (paso in PASOS_DE_LEER[:3]) and _lectura(rota, "fijo") == _lectura(limpia, "fijo")      # la otra ni se entera
            assert ("SIN ACABAR" in " ".join(dice)) == (a_medias == 1) and "cumple" not in _lectura(rota) if paso in PASOS_DE_LEER[1:3] else True
    decide = paso in PASOS_DE_LEER[3:]
    if decide:                                                           # ya estaba guardada: no hay segunda, y la que informa dice por que falta
        assert _lectura(rota)["cumple"] is True and _lectura(rota)["estado"] == "leída"
    N.lee(por_sigma, rota, LEE + timedelta(days=3), comun)
    a, b = _lectura(rota), _lectura(limpia)
    otra = "con_la_sigma_del_estudio"
    assert _sin({k: v for k, v in a.items() if k != otra}) == _sin({k: v for k, v in b.items() if k != otra}) and N.bandas(rota) == N.bandas(limpia)
    if decide:
        assert a[otra]["decide"] is False and a[otra]["disponible"] is False and a[otra]["motivo"].startswith("sin dato: ")
    else:
        assert a[otra] == b[otra] and ("empezada_antes" in a) == (paso != "reserva")


@pytest.mark.parametrize("estudio,motivo", [
    ("la σ del estudio falló con ETH (IndexError: x)", "sin dato: la σ del estudio falló con ETH"), ([], "sin dato: no se pudo puntuar con la σ del estudio"),
    ([c for c in _casos() if c["moneda"] != "SOL"], "no se pudo puntuar"), ([c for c in _casos() if c["entrada_ts"] < N.DESDE + timedelta(days=31)], "con un solo mes no hay margen"), ([{"x": 1}], "KeyError")])
def test_la_linea_que_informa_sin_datos_es_sin_dato_y_la_que_decide_queda(tmp_path, estudio, motivo):
    dice, a_medias = N.lee({N.SIGMA_SERVIDA: _casos(), "estudio": estudio}, tmp_path, LEE, {})
    x = _lectura(tmp_path)
    assert a_medias == 0 and x["cumple"] is True and "24 h, stop escalado (2,00 %): leída, cumple" in dice
    assert x["con_la_sigma_del_estudio"]["disponible"] is False and motivo in x["con_la_sigma_del_estudio"]["motivo"]


def test_una_lectura_empezada_se_acaba_con_su_corte_y_dice_que_se_paro(tmp_path):
    todos = _casos(dias=731 + 70)
    ruta = N.ruta_lectura(tmp_path, 24, "escalado")
    N.reserva(ruta, {"momento": "antes", "hasta": LEE.isoformat(), "huellas_cinta": {"BTC": "vieja"}})
    with pytest.raises(FileExistsError):
        N.reserva(ruta, {})
    N.lee({N.SIGMA_SERVIDA: todos, "estudio": []}, tmp_path, LEE + timedelta(days=66), {"huellas_cinta": {"BTC": "nueva"}})
    x = _lectura(tmp_path)
    assert x["estado"] == "leída" and x["hasta"] == LEE.isoformat() and x["empezada_antes"] == {"momento": "antes", "hasta": LEE.isoformat(), "huellas_cinta": {"BTC": "vieja"}}
    for crudo, se_acaba in ((b"", True), (b"\n", True), (b"{", False), (b"[]", False), (b'{"estado": "otra cosa"}', False)):
        ruta.write_bytes(crudo)                                          # vacio: se paro antes de escribir. Lo que no se entiende no se toca
        dice, _ = N.lee({N.SIGMA_SERVIDA: todos, "estudio": []}, tmp_path, LEE, {})
        assert (ruta.read_bytes() != crudo) == se_acaba and ("ya leída" in dice[4]) == (not se_acaba), crudo


def test_dos_lecturas_a_la_vez_no(tmp_path, monkeypatch):
    carpeta = os.open(tmp_path, os.O_RDONLY)
    fcntl.flock(carpeta, fcntl.LOCK_EX)
    casos = {N.SIGMA_SERVIDA: _casos(), "estudio": []}
    assert N.lee(casos, tmp_path, LEE, {}) == (["otra lectura está en marcha: no se empieza una segunda"], 1) and not list(tmp_path.iterdir())
    os.close(carpeta)                                                    # muerto el otro, el candado no queda
    de_verdad, dentro = N.puntua, []
    monkeypatch.setattr(N, "puntua", lambda *x: (dentro.append(N.lee(casos, tmp_path, LEE, {})), de_verdad(*x))[1])
    assert N.lee(casos, tmp_path, LEE, {})[1] == 0 and dentro and all(x == (["otra lectura está en marcha: no se empieza una segunda"], 1) for x in dentro)
    assert _lectura(tmp_path)["cumple"] is True and N.lee(casos, tmp_path, LEE, {})[1] == 0


def test_en_el_limite_lo_que_no_llego_se_queda_sin_calibrar_para_siempre(tmp_path):
    casos = {N.SIGMA_SERVIDA: _casos(dias=100), "estudio": []}
    assert all("se prorroga" in x for x in N.lee(casos, tmp_path, N.LIMITE - UN, {})[0][:-1]) and not list(tmp_path.iterdir())
    dice, _ = N.lee(casos, tmp_path, N.LIMITE, {})
    assert len(dice) == 9 and all("para siempre" in x for x in dice[:8]) and "216 h: no se podrá comprobar" in dice[8]
    x = _lectura(tmp_path)
    assert x["cumple"] is None and x["estado"] == "SIN CALIBRAR para siempre" and "brier" not in json.dumps(x) and set(N.bandas(tmp_path).values()) == {None}
    assert all("ya leída" in x for x in N.lee({N.SIGMA_SERVIDA: _casos(), "estudio": []}, tmp_path, N.LIMITE + timedelta(days=900), {})[0][:-1])


# ---------------------------------------------------------------- los dias que no cuentan
def test_un_dia_no_cuenta_por_su_volumen_o_por_un_minuto_sin_precio():
    n = 60
    minutos, perpetuo, spot = np.full(n, 1440.0), np.full(n, 500.0), np.full(n, 100.0)
    assert np.flatnonzero(N.dias_malos(minutos, perpetuo, spot)).tolist() == list(range(15))          # sin 15 dias detras no hay con que comparar
    def malos(cambia):
        x = [minutos.copy(), perpetuo.copy(), spot.copy()]
        cambia(*x)
        return set(np.flatnonzero(N.dias_malos(*x)).tolist()) - set(range(15))
    assert malos(lambda m, p, s: m.__setitem__(40, 1439)) == {40}
    for veces, mal in ((1.8, False), (1.8 + 1e-6, True), (1 / 1.8 + 1e-9, False), (1 / 1.8 - 1e-6, True), (2, True), (4, True), (0, True)):
        assert malos(lambda m, p, s, v=veces: p.__setitem__(40, 500 * v)) == ({40} if mal else set()), veces
    assert malos(lambda m, p, s: s.__setitem__(40, 0)) == {40}            # sin spot no se puede comprobar
    def dia_grande(m, p, s):
        p[40], s[40] = 3000, 600                                          # seis veces mas negocio en los dos: es un dia normal
    assert malos(dia_grande) == set()


def test_un_minuto_con_precio_publicado_cuenta_y_uno_a_medias_no():
    x = np.full((4, 3 * DIA + 5), 10.0)
    x[:, 7] = x[2, DIA + 3] = np.nan
    cinta = dict(zip("ohlc", x, strict=True))
    assert N.minutos_con_precio(cinta, 3).tolist() == [1439, 1439, 1440] and N.minutos_con_precio(cinta, 4).tolist() == [1439, 1439, 1440, 5]
    m = np.arange(x.shape[1])
    _, y, _ = G.con_publicadas(m, x, np.array([7]), np.array([[10.0], [11.0], [9.0], [10.0]]))
    assert N.minutos_con_precio(dict(zip("ohlc", y, strict=True)), 3).tolist() == [1440, 1439, 1440]


def test_la_regla_de_dias_malos_no_mira_adelante():
    g = np.random.default_rng(3)
    x = [np.where(g.random(300) < .05, 1400.0, 1440.0), 500 * np.exp(g.normal(0, .4, 300)), np.full(300, 100.0)]
    todo = N.dias_malos(*x)
    assert 20 < todo.sum() < 200
    np.testing.assert_array_equal(N.dias_malos(*(a[:200] for a in x)), todo[:200])
    np.testing.assert_array_equal(N.dias_malos(*(np.r_[a[:200], a[200:] * 9] for a in x))[:200], todo[:200])


# ---------------------------------------------------------------- la sigma que se sirve
def _varianza_dia(cierres, dia):
    t = datetime(dia.year, dia.month, dia.day, tzinfo=UTC)
    x = [cierres.get(t + k * timedelta(minutes=5)) for k in range(-1, 288)]
    r = [math.log(b / a) ** 2 for a, b in zip(x, x[1:], strict=False) if a and b and math.isfinite(a) and math.isfinite(b)]
    return (math.fsum(r), len(r)) if r else (None, 0)


def _camino(logs, w, regla):
    if logs[-1] is None or sum(v is not None for v in logs) < 27:
        return None
    x = list(logs)
    def media(k):
        hay = [v for v in x[-k:] if v is not None]
        return sum(hay) / len(hay)
    for _ in range(9):
        x.append(w[0] + w[1] * x[-1] + w[2] * media(7) + w[3] * media(30))
    return [math.exp(v) for v in x[-9:]]


W = (-.6, .4, .4, .12)
SELLADA = {"version": "har-1", "coeficientes_sha256": "0" * 64}
DOBLE = SimpleNamespace(                                                  # la interfaz de app/volatilidad.py que usa la nota
    HISTORIA=30, RETORNOS_DIA=288, PASO=timedelta(minutes=5), REGLA=None, varianza_dia=_varianza_dia, camino=_camino,
    log_usable=lambda v, n, regla: math.log(v * 288 / n) if n >= 276 else None, sigma=lambda f, d: math.sqrt(sum(f[:d])),
    coeficientes=lambda: {"activos": {m: {"w": W} for m in G.MONEDAS}})


@pytest.fixture(scope="module")
def cinta():
    g = np.random.default_rng(7)
    c = 100 * np.exp(np.cumsum(g.normal(0, 5e-4, 470 * DIA)))
    o = np.r_[100.0, c[:-1]]
    return {"o": o, "h": np.maximum(o, c) * (1 + 1e-4), "l": np.minimum(o, c) * (1 - 1e-4), "c": c}


def test_la_sigma_de_la_nota_es_la_del_modulo_que_se_sirve_con_los_30_dias_de_antes(cinta):
    y = G.dias(G.varianza_5m(cinta["c"]), 0)
    z = np.log(y)
    sale = N.prevista_servida(DOBLE, cinta["c"], "BTC", 440)
    assert np.isnan(sale[:440]).all() and np.isfinite(sale[440:]).all() and len(sale) == 470
    for i in (440, 455, 469):
        np.testing.assert_allclose(sale[i], G.camino(z[i - 30:i], np.array(W)), rtol=1e-9)
    corta = cinta["c"][:455 * DIA + 77]                                   # lo de despues de T no mueve lo de antes, ni la de hoy
    np.testing.assert_array_equal(N.prevista_servida(DOBLE, corta, "BTC", 440)[:456], sale[:456])
    rota = cinta["c"].copy()
    rota[450 * DIA:450 * DIA + 300] = np.nan                              # cinco horas sin precio: ese dia no existe
    con = N.prevista_servida(DOBLE, rota, "BTC", 440)
    assert np.isnan(con[451]).all() and np.isfinite(con[452:]).all() and (con[452] != sale[452]).all()


def test_la_sigma_de_este_arbol_es_la_sellada_con_su_regla_de_dias_cortos():
    V, s = N.volatilidad_servida()
    guardada = json.loads((N.CARPETA / "sello.json").read_text(encoding="utf-8"))["sigma"]
    assert V is not None and s == guardada and guardada["version"] == "har-1" and len(guardada["prueba"]) == 6
    assert guardada["dia_corto"] == {"retornos_min": 276, "dias_min": 27} and guardada["coeficientes_sha256"] == hashlib.sha256((V.CONFIG / "har-1.json").read_bytes()).hexdigest()


def _estropea_sigma(monkeypatch, tmp_path, como):
    """app/volatilidad.py como quedaria en un arbol equivocado."""
    V = importlib.import_module("app.volatilidad")
    if como == "sin modulo":
        monkeypatch.setitem(sys.modules, "app.volatilidad", None)
        return
    if como == "otra version":
        monkeypatch.setattr(V, "VERSION", "har-2")
        return
    if como.startswith("regla"):
        monkeypatch.setattr(V, "REGLA", V.Regla(*{"regla 286": (286, 27), "regla 28": (276, 28), "regla 1": (1, 28)}[como]))
        return
    crudo = (V.CONFIG / "har-1.json").read_text(encoding="utf-8")
    if como != "sin pesos":
        doc = json.loads(crudo)
        if como == "pesos sin SOL":
            del doc["activos"]["SOL"]
        elif como == "peso infinito":
            doc["activos"]["ETH"]["pesos"]["ayer"] = math.inf
        elif como == "pesos de otra version":
            doc["version"] = "har-2"
        (tmp_path / "har-1.json").write_text(crudo[:len(crudo) // 2] if como == "pesos cortados" else json.dumps(doc), encoding="utf-8")
    leidos = V.coeficientes.__wrapped__
    monkeypatch.setattr(V, "CONFIG", tmp_path)
    monkeypatch.setattr(V, "coeficientes", lambda version="har-1": leidos(version, tmp_path))


@pytest.mark.parametrize("como", ["sin modulo", "otra version", "sin pesos", "pesos cortados", "pesos sin SOL", "peso infinito", "pesos de otra version",
                                  "regla 286", "regla 28", "regla 1"])
def test_no_se_sella_ni_se_lee_con_la_sigma_equivocada_y_se_dice(tmp_path, monkeypatch, capsys, como):
    carpeta, otra = tmp_path / "sello", tmp_path / "pesos"
    shutil.copytree(N.CARPETA, carpeta)
    otra.mkdir()
    antes = (carpeta / "sello.json").read_bytes()
    _estropea_sigma(monkeypatch, otra, como)
    assert N.main(["--sella"], ahora=N.DESDE - UN, carpeta=carpeta) == 2
    dice = capsys.readouterr().out
    assert dice.startswith("NO MEDIDO: no se sella: ") and len(dice) > 50 and (carpeta / "sello.json").read_bytes() == antes
    assert N.main(["--comprueba-sello"], carpeta=carpeta) == 1 and "EL SELLO NO VALE" in capsys.readouterr().out
    assert N.main(["--puntua"], ahora=LEE, carpeta=carpeta) == 2 and [x.name for x in carpeta.iterdir() if "lectura" in x.name] == []


def test_no_se_sella_con_una_tabla_que_no_es_la_que_se_sirve(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(T, "carga", lambda: {"disponible": False, "motivo": "la tabla ha cambiado"})
    assert N.main(["--sella"], ahora=N.DESDE - UN, carpeta=tmp_path) == 2 and "no se sella: la tabla ha cambiado" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


# ---------------------------------------------------------------- los casos
@pytest.fixture(scope="module")
def tabla():
    return json.loads(T.RUTA.read_bytes())


def _saca(cinta, tabla, malos=(), dia=440):
    prevista = G.modelo(G.dias(G.varianza_5m(cinta["c"]), 0), 0)
    return N.casos(cinta, "ETH", prevista, malos, tabla, G.ORIGEN + timedelta(days=dia)), prevista


def test_los_casos_llevan_lo_que_dice_la_tabla_la_referencia_de_su_lado_y_lo_que_salio(cinta, tabla):
    casos, prevista = _saca(cinta, tabla)
    assert {(c["horizonte_h"], c["lado"], c["cual"], c["ratio"]) for c in casos} == {(h, lado, k, r) for h in N.MINIMOS for lado in LADOS for k in N.CUALES for r in (1, 2)}
    refs = {}
    for m, lado, h, cual, ratio, _, *n in tabla["sin_sigma"]["filas"]:
        refs[m, lado, h, cual, ratio] = refs.get((m, lado, h, cual, ratio), 0) + np.array(n)
    lista = T.prepara(tabla) | {"disponible": True}
    salieron, fuera = set(), 0
    for c in [c for c in casos if c["entrada_ts"].day % 7 == 0]:
        h, signo, t = c["horizonte_h"], T.LADOS[c["lado"]], c["entrada_ts"]
        fija, i = .025 if c["cual"] == "fijo" else .02 * math.sqrt(h / 24), int((t - G.ORIGEN) / timedelta(minutes=1))
        obj, stop, salio = signo * c["ratio"] * fija, -signo * fija, 2
        for alto, bajo in zip(np.log(cinta["h"][i:i + h * 60] / cinta["o"][i]), np.log(cinta["l"][i:i + h * 60] / cinta["o"][i]), strict=True):
            if (bajo <= stop) if signo > 0 else (alto >= stop):
                salio = 1
                break
            if (alto >= obj) if signo > 0 else (bajo <= obj):
                salio = 0
                break
        salieron.add((c["cual"], salio))
        n, tp, sl = refs["ETH", c["lado"], h, c["cual"], c["ratio"]]
        assert c["salio"] == (None if c["tabla"] is None else salio) and c["referencia"] == pytest.approx((tp / n, sl / n, 1 - (tp + sl) / n)) and c["conocido_ts"] == t + timedelta(hours=h)
        s = math.sqrt(prevista[i // DIA][{72: 1, 216: 2}.get(h, 0)] * (h / 24 if h < 24 else 1))
        r = T.mide("ETH", c["lado"], 1.0, math.exp(obj), math.exp(stop), h, {"valor": s, "horizonte_h": h, "version": "x", "hora": t}, t, tabla=lista)
        assert r["disponible"] is (c["tabla"] is not None), (h, c["cual"], c["ratio"])      # fuera de la rejilla no se puntua
        if c["tabla"] is None:
            fuera += 1
            continue
        n = [p["n"] for p in r["periodos"]]
        servida = [sum(p["frecuencias"][k]["valor"] * m for p, m in zip(r["periodos"], n, strict=True)) / sum(n) for k in T.SALIDAS]
        assert c["tabla"] == pytest.approx(servida, abs=1e-4)             # lo mismo que se sirve, con los dos periodos por su n
    assert salieron == {(k, x) for k in N.CUALES for x in (0, 1, 2)} and fuera < len(casos) / 14


def test_la_referencia_de_un_lado_no_es_la_del_otro(cinta, tabla):
    filas = [[*f[:6], 100, 50 if f[1] == "largo" else 10, 20 if f[3] == "fijo" else 30] for f in tabla["sin_sigma"]["filas"]]
    casos, _ = _saca(cinta, tabla | {"sin_sigma": tabla["sin_sigma"] | {"filas": filas}})
    assert {(c["lado"], c["cual"], *(round(x, 6) for x in c["referencia"][:2])) for c in casos} == {
        ("largo", "fijo", .5, .2), ("largo", "escalado", .5, .3), ("corto", "fijo", .1, .2), ("corto", "escalado", .1, .3)}


def test_la_ventana_que_pisa_un_dia_malo_no_entra_y_ninguna_otra_sale(cinta, tabla):
    todos, _ = _saca(cinta, tabla)
    sin, _ = _saca(cinta, tabla, malos=[445])
    malo = G.ORIGEN + timedelta(days=445)
    pisan = [c for c in todos if c["entrada_ts"] < malo + timedelta(days=1) and c["conocido_ts"] > malo]
    assert {c["horizonte_h"] for c in pisan} == set(N.MINIMOS) and sin == [c for c in todos if c not in pisan]


@pytest.mark.parametrize("dia", [455, 456, 447])                         # cualquiera, recien reajustado y 9 dias antes
def test_los_casos_ya_conocidos_en_T_no_cambian_con_lo_que_viene_despues(cinta, tabla, dia):
    corte = dia * DIA + 547
    todos, _ = _saca(cinta, tabla, dia=420)
    cortada = {k: x[:corte] for k, x in cinta.items()}
    cambiada = {k: np.r_[x[:corte], x[corte:] * 1.7] for k, x in cinta.items()}
    t = G.ORIGEN + timedelta(minutes=corte)
    antes = [c for c in todos if c["conocido_ts"] <= t]
    assert len(antes) > 100
    for otra in (cortada, cambiada):
        assert [c for c in _saca(otra, tabla, dia=420)[0] if c["conocido_ts"] <= t] == antes


# ---------------------------------------------------------------- el sello
def test_el_sello_guardado_es_el_de_este_arbol():
    """Si cae: has tocado la tabla, un programa sellado o la regla. Antes del 2027-01-01, `toques_nota.py --sella`; despues no
    se vuelve a sellar: el cambio va en otro fichero, porque la nota se lee con lo sellado."""
    guardada = json.loads((N.CARPETA / "sello.json").read_text(encoding="utf-8"))
    assert N.comprueba_sello(N.CARPETA, guardada["sigma"]) is None
    assert guardada["tabla"] == {"version": T.VERSION, "sha256": T.SHA256} and guardada["regla"] == json.loads(json.dumps(N.REGLA))
    lista = (N.CARPETA / "ficheros-cinta.tsv").read_bytes()               # y la lista de los ficheros de que salio la tabla
    assert guardada["cinta_de_la_tabla"] == {"n": lista.count(b"\n"), "sha256": hashlib.sha256(lista).hexdigest()} == json.loads(T.RUTA.read_bytes())["fuente"]["ficheros"]


@pytest.mark.parametrize("donde", ["tabla", "cinta_de_la_tabla", "codigo", "sigma", "regla", "regla_sha256"])
def test_un_sello_que_no_casa_dice_que_ha_cambiado(tmp_path, donde):
    sigma = {"version": "har-1"}
    s = N.sello(sigma)
    (tmp_path / "sello.json").write_text(json.dumps(s | {donde: "otra"}), encoding="utf-8")
    assert f"({donde})" in N.comprueba_sello(tmp_path, sigma)
    (tmp_path / "sello.json").write_text("{", encoding="utf-8")
    assert "no hay sello" in N.comprueba_sello(tmp_path, sigma) and "no hay sello" in N.comprueba_sello(tmp_path / "nada", sigma)


@pytest.mark.parametrize("cambio,dice", [
    ("regla", "(regla, regla_sha256)"), ("limite", "(regla, regla_sha256)"), ("cinta", "(tabla, cinta_de_la_tabla)"), ("pesos", "(sigma)"), ("nada", None)])
def test_no_se_lee_con_otra_regla_otra_cinta_ni_otros_pesos(tmp_path, monkeypatch, capsys, cambio, dice):
    """Sellado un arbol, se cambia una sola cosa de verdad y se pide la lectura en su fecha: se niega antes de abrir la cinta."""
    ruta = tmp_path / T.RUTA.name
    ruta.write_bytes(T.RUTA.read_bytes())
    monkeypatch.setattr(T, "RUTA", ruta)
    pesos = SELLADA
    monkeypatch.setattr(N, "volatilidad_servida", lambda: (DOBLE, pesos))
    monkeypatch.setattr(G, "lee_cinta", lambda *_: 1 / 0)
    assert N.main(["--sella"], ahora=N.DESDE - UN, carpeta=tmp_path) == 0 and N.main(["--comprueba-sello"], carpeta=tmp_path) == 0
    if cambio == "regla":
        monkeypatch.setattr(N, "REGLA", N.REGLA | {"lejos_moneda": .06})
    elif cambio == "limite":
        monkeypatch.setattr(N, "REGLA", N.REGLA | {"limite": "2033-01-01T00:00:00+00:00"})
    elif cambio == "cinta":
        doc = json.loads(ruta.read_bytes())
        doc["fuente"]["ficheros"]["sha256"] = "f" * 64
        ruta.write_text(json.dumps(doc), encoding="utf-8")
    elif cambio == "pesos":
        pesos = SELLADA | {"coeficientes_sha256": "1" * 64}
    capsys.readouterr()
    if dice is None:
        with pytest.raises(ZeroDivisionError):                           # sin cambios pasa del sello y llega a la cinta
            N.main(["--puntua"], ahora=N.PRIMERA, carpeta=tmp_path)
        return
    assert N.main(["--puntua"], ahora=N.PRIMERA, carpeta=tmp_path) == 2 and f"no es lo que se selló {dice}" in capsys.readouterr().out
    assert N.main(["--comprueba-sello"], carpeta=tmp_path) == 1


def test_el_sello_ve_las_funciones_que_usa_de_la_lectura_y_no_su_texto(tmp_path):
    crudo, f = Path(T.__file__).read_text(encoding="utf-8"), tmp_path / "toques.py"
    de = ("vecinos", "sin_solape")
    f.write_text(crudo.replace("Es lo que pasó, no un pronóstico.", "Otra frase."), encoding="utf-8")
    assert N.huella_funciones(f, de) == N.huella_funciones(Path(T.__file__), de)
    f.write_text(crudo.replace("return [(i - 1, 1.0 - peso), (i, peso)]", "return [(i - 1, peso), (i, 1.0 - peso)]"), encoding="utf-8")
    assert N.huella_funciones(f, de) != N.huella_funciones(Path(T.__file__), de)


# ---------------------------------------------------------------- el programa
def test_no_se_lee_antes_de_su_fecha_ni_sin_sigma_ni_sin_sello_ni_se_sella_con_datos(tmp_path, capsys, monkeypatch):
    def rc(que, ahora, carpeta=tmp_path):
        return N.main([que], ahora=ahora, carpeta=carpeta), capsys.readouterr().out
    assert rc("--puntua", N.PRIMERA - UN) == (2, "NO MEDIDO: cada plazo se lee una sola vez, desde el 2028-01-01; a 216 horas no se podrá comprobar\n")
    assert rc("--sella", N.DESDE)[0] == 2 and not list(tmp_path.iterdir())
    monkeypatch.setattr(N, "volatilidad_servida", lambda: (None, {"motivo": "no está la σ"}))
    assert rc("--puntua", N.PRIMERA) == (2, "NO MEDIDO: no está la σ\n")
    monkeypatch.setattr(N, "volatilidad_servida", lambda: (DOBLE, SELLADA | {"version": "har-9"}))
    assert rc("--puntua", N.PRIMERA)[0] == 2 and "sigma" in rc("--puntua", N.PRIMERA, N.CARPETA)[1]
    assert N.main(["--sella"], ahora=N.DESDE - UN, carpeta=tmp_path) == 0 and N.comprueba_sello(tmp_path, SELLADA | {"version": "har-9"}) is None


def test_de_punta_a_punta_con_fechas_de_ensayo_lee_una_vez_y_se_niega_a_la_segunda(tmp_path, capsys, monkeypatch, cinta):
    """El programa entero sobre una cinta plantada de 2021: fechas y minimos de ensayo, la cinta y los volumenes, falsos."""
    dia = G.ORIGEN + timedelta(days=420)
    regla = {"DESDE": dia, "PRIMERA": datetime(2021, 4, 1, tzinfo=UTC), "LIMITE": datetime(2021, 5, 1, tzinfo=UTC), "MINIMOS": {24: 30, 72: 99}, "MESES_MINIMOS": {24: 2, 72: 2}}
    for k, v in regla.items():
        monkeypatch.setattr(N, k, v)
    monkeypatch.setattr(N, "volatilidad_servida", lambda: (DOBLE, SELLADA))
    monkeypatch.setattr(G, "lee_cinta", lambda raiz, m, fin: {k: x[:int((fin - G.ORIGEN) / timedelta(minutes=1))] for k, x in cinta.items()})
    def dias(raiz, m, fin):
        n = (fin - G.ORIGEN).days
        perpetuo = np.full(n, 5.0)
        perpetuo[430] = 10                                                # el volumen de ese dia, repetido
        return perpetuo, np.ones(n)
    monkeypatch.setattr(N, "lee_dias", dias)
    ahora = datetime(2021, 4, 9, tzinfo=UTC)
    assert N.main(["--sella"], ahora=dia - UN, carpeta=tmp_path) == 0
    with monkeypatch.context() as m:                                     # la σ del estudio, sin poder ajustarse: no impide leer
        m.setattr(G, "modelo", lambda *_: 1 / 0)
        otra = tmp_path / "sin-estudio"
        shutil.copytree(tmp_path, otra)
        assert N.main(["--puntua"], ahora=ahora, carpeta=otra) == 0
        assert _lectura(otra)["cumple"] is not None and "la σ del estudio falló con BTC (ZeroDivisionError" in _lectura(otra)["con_la_sigma_del_estudio"]["motivo"]
        shutil.rmtree(otra)
    capsys.readouterr()
    assert N.main(["--puntua"], ahora=ahora, carpeta=tmp_path) == 0
    dice = capsys.readouterr().out
    assert "24 h, stop escalado (2,00 %): leída" in dice and "72 h, stop fijo (2,50 %): sin dato" in dice and "se prorroga" in dice and "app/toques.py BANDAS" in dice
    x = _lectura(tmp_path)
    assert x["n_por_moneda"] == {"BTC": 35, "ETH": 35, "SOL": 35} and x["dias_sin_contar"]["BTC"] == [date(2021, 3, 6).isoformat()]
    assert x["hasta"].startswith("2021-04-01") and len(x["partes"]) == 4 and x["con_la_sigma_del_estudio"]["decide"] is False
    antes = N.ruta_lectura(tmp_path, 24, "escalado").read_bytes()
    assert N.main(["--puntua"], ahora=ahora, carpeta=tmp_path) == 0 and "ya leída" in capsys.readouterr().out
    assert N.ruta_lectura(tmp_path, 24, "escalado").read_bytes() == antes
    monkeypatch.setattr(G, "lee_cinta", lambda raiz, m, fin: {k: v[:400 * DIA] for k, v in cinta.items()})
    assert N.main(["--puntua"], ahora=ahora, carpeta=tmp_path) == 2 and "la cinta de BTC no llega al 2021-04-01" in capsys.readouterr().out


def test_ningun_texto_de_la_nota_recomienda_nada():
    prohibido = re.compile(r"\b(compr|vend|entra\b|entrar|cierr|cerrar|muev|mover|recomend|conviene|buen[ao]?\b)", re.I)
    r = _nota(_casos(_mueve(8, largo=1, corto=-1)))
    textos = [x for p in (r["juntas"], *r["partes"]) for x in p["reparos"]]
    assert len(textos) > 8 and not [x for x in textos if prohibido.search(x)]

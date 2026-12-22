"""K102 (B10) y la edad que no cruza un hueco del colector (L37).

La sonda recalcula la edad con SU implementacion: aqui se le da la respuesta de la ruta y la de antes de L37
(`vieja`), y se exige que condene la segunda justo cuando un hueco de mas de la frescura cae dentro de la racha.
"""

import ast
import copy
import json
import random
import socket
import subprocess
import sys
import time
import types
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app import ai_context as A
from app.ai_context import palabra_sostenida
from app.entradas import vista

RAIZ = Path(__file__).resolve().parents[1]
CHECKS = RAIZ / "harness/checks"
FUENTE = (CHECKS / "K102-mesa.py").read_text(encoding="utf-8")
L, S, N, E = A.MESA_PALABRA_LONG, A.MESA_PALABRA_SHORT, A.MESA_PALABRA_SIN_LADO, A.MESA_PALABRA_NO_EVALUABLE
T0 = datetime(2026, 9, 1, 12, tzinfo=UTC)
LIMITE = A.MEMORIA_FRESCURA_S


def _sonda(fuente: str = FUENTE):
    m = types.ModuleType("k102_mesa_prueba")
    m.__file__ = str(CHECKS / "K102-mesa.py")
    exec(compile(fuente, m.__file__, "exec"), m.__dict__)
    return m


SONDA = _sonda()


def _tramo(desde, palabra, cuantas, paso=10.0):
    return [(desde + timedelta(seconds=paso * i), palabra) for i in range(cuantas)]


def _con_hueco(hueco, despues=4):
    a = _tramo(T0, L, 30)
    return a + _tramo(a[-1][0] + timedelta(seconds=hueco), L, despues)


def nueva(serie, *, tras=2.0, instante=L):
    corte = serie[-1][0] + timedelta(seconds=tras)
    return palabra_sostenida(serie, instante=instante, motivo_instante=None, as_of=corte), corte


def vieja(serie, *, tras=2.0, instante=L):
    """La respuesta de aa328505: la misma funcion sin limite de frescura al recorrer la racha. Con el colector
    parado manda su puerta, que no cambio."""
    if tras > LIMITE:
        return nueva(serie, tras=tras, instante=instante)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(A, "MEMORIA_FRESCURA_S", float("inf"))
        return nueva(serie, tras=tras, instante=instante)


def juzga(respuesta, *, sonda=SONDA, instante=L, cadena=True):
    m, corte = respuesta
    # por JSON, como llega a la sonda
    palabra, malas = sonda.juzga_memoria(json.loads(json.dumps(m)), instante, corte.isoformat(), cadena=cadena)
    assert palabra == m["value"]
    return malas


def con_edad_desde(respuesta, t):
    """La misma respuesta con la edad FALSIFICADA para que empiece en `t`, coherente consigo misma."""
    m, corte = copy.deepcopy(respuesta[0]), respuesta[1]
    m["edad"].update(desde=t.isoformat(), s=round((corte - t).total_seconds(), 1), al_menos=False,
                     frase=f"desde las {t:%H:%M:%SZ}")
    return m, corte


# --- los casos que fijan las dos lineas, y los mutantes que cada uno tiene que cazar ---------------


def _casos():
    exacto = _con_hueco(LIMITE)
    seguida = _tramo(T0, L, 40)
    return {
        "nueva, hueco de 90 s": (nueva(_con_hueco(90)), False),
        "vieja, hueco de 90 s": (vieja(_con_hueco(90)), True),
        "nueva, 1 s menos que el limite": (nueva(_con_hueco(LIMITE - 1)), False),
        "nueva, el limite justo": (nueva(exacto), False),
        "nueva, 1 s mas que el limite": (nueva(_con_hueco(LIMITE + 1)), False),
        "vieja, el limite justo": (vieja(exacto), False),
        "vieja, 1 s mas que el limite": (vieja(_con_hueco(LIMITE + 1)), True),
        "edad cortada en un hueco del limite justo": (con_edad_desde(nueva(exacto), exacto[30][0]), True),
        "edad cortada donde no hay hueco": (con_edad_desde(nueva(seguida), seguida[30][0]), True),
    }


def _fallan(sonda):
    return [k for k, (r, roja) in _casos().items() if bool(juzga(r, sonda=sonda)) is not roja]


@pytest.mark.parametrize("caso", list(_casos()))
def test_cada_caso_da_su_color(caso):
    respuesta, roja = _casos()[caso]
    malas = juzga(respuesta)
    assert bool(malas) is roja, malas


@pytest.mark.parametrize("linea,mutada,la_caza", [
    # punto 1 deshecho
    ("(en(j - 1) == grande and (ts[j] - ts[j - 1]).total_seconds() <= frescura)", "en(j - 1) == grande",
     "nueva, hueco de 90 s"),
    # punto 2 deshecho
    ("    if saltos:\n", "    if False:\n", "vieja, hueco de 90 s"),
    # el umbral justo, en cada una de las dos comparaciones
    ("(b - a).total_seconds() > frescura]", "(b - a).total_seconds() >= frescura]", "nueva, el limite justo"),
    ("(ts[j] - ts[j - 1]).total_seconds() <= frescura", "(ts[j] - ts[j - 1]).total_seconds() < frescura",
     "edad cortada en un hueco del limite justo"),
])
def test_cada_mutante_se_caza(linea, mutada, la_caza):
    assert FUENTE.count(linea) == 1
    assert _fallan(SONDA) == []
    assert la_caza in _fallan(_sonda(FUENTE.replace(linea, mutada)))


def test_el_hallazgo_dice_el_instante_y_el_tamano_del_salto():
    s = _con_hueco(90.5)
    malas = juzga(vieja(s))
    assert len(malas) == 1 and s[29][0].isoformat() in malas[0] and "de 90.5 s" in malas[0], malas
    assert "1 hueco(s) de mas de 60 s" in malas[0]
    dos = s + _tramo(s[-1][0] + timedelta(seconds=70), L, 12)
    assert "2 hueco(s)" in juzga(vieja(dos))[0]


def test_el_limite_es_el_de_la_regla_servida():
    """`frescura` sale de `regla.frescura_s`, no de una constante de la sonda."""
    for servida, roja in ((90.0, False), (89.0, True)):
        m, corte = vieja(_con_hueco(90))
        m["regla"] = {**m["regla"], "frescura_s": servida}
        assert bool(juzga((m, corte))) is roja


# --- 500 series al azar ---------------------------------------------------------------------------


def serie_al_azar(rng):
    """Tramos de palabras a 5-20 s, con 0 a 4 huecos de 1 a 600 s puestos en cualquier sitio."""
    n = rng.randint(25, 120)
    pal = []
    while len(pal) < n:
        pal += [rng.choice((L, L, L, S, N, E))] * rng.randint(1, 50)
    paso = rng.uniform(5, 20)
    huecos = {rng.randrange(1, n): float(rng.randint(1, 600)) for _ in range(rng.randint(0, 4))}
    s, t = [], T0
    for i in range(n):
        t += timedelta(seconds=huecos.get(i, paso))
        s.append((t, pal[i]))
    return s


def hueco_en_la_racha(serie, m):
    desde = m["edad"]["desde"]
    return desde is not None and any(
        a >= datetime.fromisoformat(desde) and (b - a).total_seconds() > LIMITE
        for (a, _), (b, _) in zip(serie, serie[1:], strict=False))


def test_quinientas_series_la_vieja_cae_solo_por_el_hueco_y_la_nueva_nunca():
    rng = random.Random(37)
    rojas = verdes_con_hueco = 0
    for k in range(500):
        s = serie_al_azar(rng)
        kw = {"tras": rng.choice((0.0, 2.0, 30.0, LIMITE, LIMITE + 1)), "instante": rng.choice((L, L, L, N, E))}
        assert juzga(nueva(s, **kw), instante=kw["instante"]) == [], k
        r = vieja(s, **kw)
        dentro = hueco_en_la_racha(s, r[0])
        malas = juzga(r, instante=kw["instante"])
        assert bool(malas) is dentro, (k, malas)
        rojas += dentro
        verdes_con_hueco += not dentro and any(
            (b[0] - a[0]).total_seconds() > LIMITE for a, b in zip(s, s[1:], strict=False))
    # los dos lados pesan: ni todo rojo ni todo verde, y hay huecos FUERA de la racha que no condenan
    assert rojas >= 50 and verdes_con_hueco >= 50, (rojas, verdes_con_hueco)


# --- ausente, tarde, repetida, desordenada, y el principio de la busqueda ---------------------------


def test_sin_la_frescura_o_sin_edad_no_se_da_por_buena():
    m, corte = nueva(_con_hueco(90))
    sin = {**m, "regla": {k: v for k, v in m["regla"].items() if k != "frescura_s"}}
    palabra, malas = SONDA.juzga_memoria(sin, L, corte.isoformat())
    assert palabra is None and "frescura_s" in malas[0]
    palabra, malas = SONDA.juzga_memoria({**m, "edad": None}, L, corte.isoformat())
    assert palabra == L and malas


def test_la_evaluacion_que_llega_tarde_cierra_el_hueco_y_la_repetida_no_lo_abre():
    s = _con_hueco(90)
    assert juzga(vieja(s))
    tarde = sorted([*s, (s[29][0] + timedelta(seconds=45), L)])
    assert juzga(vieja(tarde)) == [] and juzga(nueva(tarde)) == []
    # la edad que se calculo ANTES de que llegara ya no vale: la racha es mas larga
    assert "mas vieja que su edad" in juzga(con_edad_desde(nueva(tarde), s[30][0]))[0]
    for i in (15, 29, 30):  # una fila repetida, dentro de la racha y a cada lado del hueco
        repetida = sorted([*s, s[i]])
        assert juzga(nueva(repetida)) == [] and juzga(vieja(repetida))


def test_una_serie_desordenada_no_esconde_el_hueco():
    m, corte = vieja(_con_hueco(90))
    i = [t for t, _ in m["serie"]].index((T0 + timedelta(seconds=200)).isoformat())
    m["serie"][i], m["serie"][i + 1] = m["serie"][i + 1], m["serie"][i]
    malas = juzga((m, corte))
    assert len(malas) == 1 and "1 hueco(s)" in malas[0]


def test_en_el_principio_de_la_busqueda():
    def larga(hueco_en):
        """3 h y pico de NO OPERAR a 10 s, con un hueco de 90 s que acaba `hueco_en` s despues del piso."""
        corte = T0 + timedelta(seconds=A.MEMORIA_BUSQUEDA_S)
        ts = [T0 + timedelta(seconds=10 * i) for i in range(-29, int(A.MEMORIA_BUSQUEDA_S / 10) + 1)]
        fin = T0 + timedelta(seconds=hueco_en)
        return [(t, N) for t in ts if not fin - timedelta(seconds=90) < t < fin], corte

    for hueco_en, cruza in ((5000, True), (0, False), (-100, False)):
        s, corte = larga(hueco_en)
        assert s[-1][0] == corte
        antes = vieja(s, tras=0, instante=N)
        assert antes[0]["edad"]["al_menos"] is True
        assert bool(juzga(antes, instante=N)) is cruza
        assert juzga(nueva(s, tras=0, instante=N), instante=N) == []


def test_con_la_ventana_sola_tambien_se_ve_el_hueco():
    """Lo que sirve /api/mesa/entradas y juzga K106 con `cadena=False`."""
    def ventana(r):
        m, corte = r
        despues = m["ventana"]["despues_de"]
        return {**m, "serie": [x for x in m["serie"] if x[0] > despues]}, corte

    s = _con_hueco(90, despues=12)
    malas = juzga(ventana(vieja(s)), cadena=False)
    assert len(malas) == 1 and "de 90.0 s" in malas[0]
    assert juzga(ventana(nueva(s)), cadena=False) == []
    # la racha empieza antes que la ventana y no hay hueco
    seguida = _tramo(T0, L, 90)
    assert juzga(ventana(nueva(seguida)), cadena=False) == []


# --- los dos casos de K102-control (P23 y G19), con su banco de verdad y sin navegador ---------------


def _prepara(tmp_path):
    control = (CHECKS / "K102-control.bash").read_text(encoding="utf-8")
    trozo = control.split("cat > \"$TMP/hueco/prepara.py\" <<'PY'\n")
    assert len(trozo) == 2
    f = tmp_path / "prepara.py"
    f.write_text(trozo[1].split("\nPY\n")[0] + "\n", encoding="utf-8")
    return f


@pytest.mark.parametrize("cual,roja", [("vieja", True), ("nueva", False)])
def test_los_dos_casos_del_control(tmp_path, cual, roja):
    banco = tmp_path / "K102-sobre-plantado.py"
    subprocess.run([sys.executable, _prepara(tmp_path), CHECKS / "K102-sobre-plantado.py", RAIZ, cual, banco],
                   check=True, timeout=60)
    with socket.socket() as x:
        x.bind(("127.0.0.1", 0))
        puerto = x.getsockname()[1]
    registro = tmp_path / "banco.log"
    with registro.open("w") as log:
        p = subprocess.Popen([sys.executable, banco, "--puerto", str(puerto), "--lag", "3", "--tope", "600",
                              "--memoria", "sostenido-LONG", "--bias", "LONG", "--state", "Long Pullback"],
                             stdout=log, stderr=log)
    try:
        for _ in range(240):
            assert p.poll() is None, registro.read_text()
            if "plantado en" in registro.read_text():
                break
            time.sleep(0.25)
        for _ in range(40):  # el banco anuncia el puerto antes de atender
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/api/mesa/decide?frame=scalp", timeout=10) as r:
                    d = json.load(r)
                break
            except OSError:
                time.sleep(0.25)
    finally:
        p.kill()
        p.wait()
    dec, corte = d["decide"], d["envelope_cut"]["as_of"]
    palabra, malas = SONDA.juzga_memoria(dec["memoria"], dec["instante"]["value"], corte)
    assert palabra == dec["bias"]["value"] == L
    ts = [datetime.fromisoformat(t) for t, _ in dec["memoria"]["serie"]]
    assert (ts[-6] - ts[-7]).total_seconds() == pytest.approx(90)
    if roja:
        assert len(malas) == 1 and "hueco(s) de mas de" in malas[0], malas
    else:
        assert malas == []


def test_el_control_llama_a_los_dos_casos():
    control = (CHECKS / "K102-control.bash").read_text(encoding="utf-8").splitlines()
    assert [x.split()[1:3] for x in control if x.startswith("p23 ")] == [["CONDENA", "vieja"], ["PASA", "nueva"]]


# --- el texto servido de la regla -----------------------------------------------------------------


def _regla_con(**constantes):
    """MEMORIA_REGLA evaluada con otras constantes: lo que el texto dice tiene que moverse con ellas."""
    arbol = ast.parse((RAIZ / "app/ai_context.py").read_text(encoding="utf-8"))
    nodo = next(n for n in arbol.body if isinstance(n, ast.Assign) and n.targets[0].id == "MEMORIA_REGLA")
    ns = {**vars(A), **constantes}
    exec(compile(ast.Module([nodo], []), "regla", "exec"), ns)
    return ns["MEMORIA_REGLA"]["texto"]


def test_el_texto_dice_que_un_hueco_reinicia_la_edad_y_sus_numeros_son_los_del_codigo():
    texto = A.MEMORIA_REGLA["texto"]
    assert "un hueco de mas de 60 s sin evaluaciones la reinicia" in texto
    assert _regla_con() == texto
    otro = _regla_con(MEMORIA_FRESCURA_S=45.0, MEMORIA_UMBRAL=0.75, MEMORIA_VENTANA_S=420.0, MEMORIA_MINIMO=12)
    for dicho, ahora in (("60 s", "45 s"), ("60 %", "75 %"), ("5 min", "7 min"), ("menos de 10", "menos de 12")):
        assert dicho in texto and dicho not in otro
        assert texto.count(dicho) == otro.count(ahora)


def test_la_regla_llega_entera_a_decide_y_sin_texto_a_entradas():
    m, corte = nueva(_con_hueco(90))
    assert m["regla"] == A.MEMORIA_REGLA and json.loads(json.dumps(m["regla"])) == m["regla"]
    payload = {"envelope_cut": {"as_of": corte.isoformat()},
               "lectura_scalp": {"bias": {"value": L}, "instante": {"value": L}, "memoria": m}}
    rec = vista._decide(payload, None)["perfiles"]["intradia"]["recalculo"]
    assert rec["regla"] == {k: v for k, v in A.MEMORIA_REGLA.items() if k != "texto"}
    assert SONDA.juzga_memoria(rec, rec["instante"], rec["as_of"], cadena=False) == (L, [])

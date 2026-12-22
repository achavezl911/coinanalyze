"""Lo anadido en la continuacion: niveles plantados, control a 1 s, cotas de la replica y forma de lo que lee el dueno."""
import os
import re
from types import SimpleNamespace

import numpy as np
import pytest
import robustez
import verifica
from c_correl import asimetria, baraja_segundos
from lib import AQUI, INSUMOS, REPLICAS

INFORME, RESPUESTAS = (os.path.join(AQUI, n) for n in ("INFORME.md", "RESPUESTAS.md"))


def serie(cambios, n=3000):
    """Precio 100 quieto salvo {minuto: precio desde ahi}; sigma de 60 min = 1 % exacto."""
    c = np.full(n, 100.0)
    for i in sorted(cambios):
        c[i:] = cambios[i]
    return SimpleNamespace(c=c, h=c.copy(), l=c.copy(), var7=np.full(n + 1, 0.01**2 / 60))


def test_distancias_a_mano():
    d = serie({})
    d.h[1000], d.l[1500] = 100 * np.exp(0.02), 100 * np.exp(-0.005)
    arriba, abajo = robustez.distancias(d, 2000)
    assert (arriba, abajo) == pytest.approx((2.0, 0.5))
    assert robustez.distancias(d, 1000) is None  # no hay 24 h antes


def test_nivel_plantado():
    t = 2000
    # sube 1,5 % en el minuto t + 10 y se queda: rompe el nivel puesto a 1 sigma y no es trampa
    assert robustez.plantada(serie({t + 10: 101.5}), t, 1.0, 1.0) == 0.0
    # vuelve a 100 antes de los 240 min: trampa
    assert robustez.plantada(serie({t + 10: 101.5, t + 200: 100.0}), t, 1.0, 1.0) == 1.0
    # vuelve justo despues de los 240 min desde el cierre que rompe (minuto t + 11 + 240): ya no cuenta
    assert robustez.plantada(serie({t + 10: 101.5, t + 251: 100.0}), t, 1.0, 1.0) == 0.0
    assert robustez.plantada(serie({t + 10: 98.0}), t, 1.0, 1.0) == 0.0  # por abajo
    assert robustez.plantada(serie({t + 10: 101.5}), t, 2.0, 1.0) is None  # nivel mas lejos: no rompe
    assert robustez.plantada(serie({t + 60: 101.5}), t, 1.0, 1.0) is None  # fuera de la ventana de 60 min


def test_control_a_un_segundo_da_cero():
    """Con y repitiendo a x un paso despues, la asimetria es grande; girando los dias desaparece."""
    rng = np.random.default_rng(3)
    x = rng.normal(size=(20, 4000))
    y = np.hstack([rng.normal(size=(20, 1)), x[:, :-1]])
    assert asimetria(x, y, 10).mean() > 0.9
    giros = np.array([asimetria(x, np.roll(y, k, axis=0), 10).mean() for k in range(1, 20)])
    media, lo, hi = baraja_segundos([(20, giros), (20, giros)])
    assert abs(media) < 0.01 and lo <= media <= hi


def test_cota_mediana():
    assert verifica.cota_mediana([1.0, 2.0, 3.0]) == (2.0, None)
    med, (lo, hi) = verifica.cota_mediana([1.0, 2.0, 3.0, np.nan])
    assert (med, lo, hi) == (2.0, 1.5, 2.5)


def test_diez_mil_replicas_en_todas_partes():
    assert REPLICAS == 10_000
    for n in os.listdir(os.path.join(AQUI, "scripts")):
        if n.endswith(".py"):
            with open(os.path.join(AQUI, "scripts", n), encoding="utf-8") as f:
                assert not re.search(r"replicas=\d", f.read()), n


def test_respuestas_literales_y_cortas():
    """Las diez preguntas del banco, tal cual, y entre una y tres frases debajo de cada una."""
    with open(f"{INSUMOS}/BANCO-PREGUNTAS.md", encoding="utf-8") as f:
        banco = re.findall(r"^- (T5[46]-Q\d) \([^)]*\) («.*»)$", f.read(), re.M)
    assert len(banco) == 10
    with open(RESPUESTAS, encoding="utf-8") as f:
        t = f.read()
    for clave, pregunta in banco:
        assert t.count(f"**{pregunta}**") == 1, clave
        cuerpo = t.split(f"**{pregunta}**")[1].split("**«")[0].split("\n## ")[0].strip()
        frases = [x for x in re.split(r"(?<=[.?!])\s+", cuerpo) if x]
        assert 1 <= len(frases) <= 3, (clave, len(frases))
        assert re.search(r"\d", cuerpo), clave


def test_el_informe_abre_con_lo_encontrado():
    with open(INFORME, encoding="utf-8") as f:
        cab = f.read().splitlines()[:15]
    assert "0 CANDIDATA" in cab[1]
    for n in ("INFORME.md", "RESPUESTAS.md", "DISENO.md"):  # el repositorio es publico
        with open(os.path.join(AQUI, n), encoding="utf-8") as f:
            assert not re.search(r"\b(claude|gpt|opus|sonnet|fable|anthropic|openai|gemini)\b", f.read(), re.I), n

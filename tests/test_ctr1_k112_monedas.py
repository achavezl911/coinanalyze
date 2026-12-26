"""CTR1-N4 · K112 recalcula el cambio del interes abierto como lo pinta /flujo desde PAN-2: en monedas y con su cabecera."""

from __future__ import annotations

import json
import random
import subprocess

import pytest

from tests.pag1_comun import RAIZ
from tests.test_pag1_jueces import T0, _juez

CARGA = "Object.assign(global, require(process.argv[1] + 'flujo-calculo.js')); const F = require(process.argv[1] + 'flujo-indicadores.js');"
FLUJO = str(RAIZ / "static/flujo") + "/"
JS = CARGA + """const D = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(D.map(([cubos, velas, marco, cubo]) => F.cambiosDe(cubos, F.cierresDe(velas, marco), cubo))));"""


@pytest.fixture(scope="module")
def k112():
    return _juez("K112-indicadores.py")


def _mundo(k112, r, marco, cubo, n=40):
    precio, oi, velas, cubos = 86000.0, 7.5e9, [], []
    for i in range(n * cubo // marco):
        precio += r.uniform(-90, 90)
        cierre = None if r.random() < 0.05 else r.choice(["0", "0"]) if r.random() < 0.03 else f"{precio:.1f}"
        estado = "abierta" if i == n * cubo // marco - 1 else "completa"
        velas.append({"ts": k112.isoz(T0 + i * marco * 60000), "cierre": cierre, "estado": estado, "_est": (estado, 0)})
    for i in range(n):
        oi += r.uniform(-4e6, 4e6)
        estado = r.choices(["completo", "incompleto", "hueco"], [90, 5, 5])[0]
        cubos.append({"ts": k112.isoz(T0 + i * cubo * 60000), "estado": estado, "valores": None if estado == "hueco" else {"oi": f"{oi:.2f}"}})
    return cubos, velas


def test_el_cambio_en_monedas_de_k112_es_el_de_la_pagina(k112):
    r = random.Random(41)
    casos = [(*_mundo(k112, r, marco, cubo), marco * 60000, cubo * 60000) for marco, cubo in ((1, 5), (5, 5), (5, 15), (15, 15)) for _ in range(25)]
    p = subprocess.run(["node", "-e", JS, FLUJO], input=json.dumps(casos), capture_output=True, text=True,
                       timeout=60)
    assert p.returncode == 0, p.stderr[-1500:]
    con = sin = 0
    for (cubos, velas, marco, cubo), pagina in zip(casos, json.loads(p.stdout), strict=True):
        for (ts, mio, nivel), suyo in zip(k112.cambios_oi(cubos, velas, marco, cubo), pagina, strict=True):
            assert ts == suyo["ts"] and (mio is None) == (suyo["valor"] is None)
            if mio is None:
                sin += 1
            else:
                con += 1
                assert abs(float(mio) - suyo["valor"]) <= float(nivel) * 1e-12
    assert con > 2500 and sin > 200


def _panel(k112, cambia=lambda pinta: None):
    """Un panel de interes abierto pintado como la pagina, y lo que K112 dice de el."""
    r = random.Random(7)
    cubos, velas = _mundo(k112, r, 5, 5, 20)
    for c in cubos:
        c.update(estado="completo", valores=c["valores"] or {"oi": "7500000000.00"})
    for v in velas:
        v["cierre"] = v["cierre"] if v["cierre"] not in (None, "0") else "86000.0"
    x = lambda t: (t - T0) / 60000 * 8  # noqa: E731
    pinta = {ts: float(c) for ts, c, _n in k112.cambios_oi(cubos, velas, 300000, 300000) if c is not None}
    cambia(pinta)
    caja = {"huecos": [], "cambios": [{"ts": ts, "valor": c} for ts, c in pinta.items()],
            "puntos": [{"serie": "oi_binance", "ts": c["ts"], "x0": x(k112.ms(c["ts"])), "x1": x(k112.ms(c["ts"]) + 300000), "y": 50.0,
                        "valor": c["valores"]["oi"]} for c in cubos]}
    malos: list[str] = []
    k112.juzga_serie("oi", caja, {"cubo_minutos": 5, "series": {"oi_binance": {"cubos": cubos}}}, x, 800.0, lambda _v: 50.0, malos, velas, 300000)
    return malos, pinta


def test_lo_que_la_pagina_pinta_hoy_no_se_condena(k112):
    malos, pinta = _panel(k112)
    assert malos == [] and len(pinta) == 18  # la primera no tiene anterior y la ultima vela sigue abierta


@pytest.mark.parametrize("mal", ["en_usd", "sin_barra", "barra_donde_no_se_puede_medir", "otra_cifra"])
def test_una_barra_que_no_es_su_cambio_se_condena(k112, mal):
    def cambia(pinta):
        ts = sorted(pinta)[4]
        if mal == "en_usd":
            pinta[ts] *= 86000
        elif mal == "sin_barra":
            del pinta[ts]
        elif mal == "otra_cifra":
            pinta[ts] += 0.01
        else:
            pinta[k112.isoz(T0)] = 3.0
    malos, _ = _panel(k112, cambia)
    assert len(malos) == 1 and "el cambio del OI en" in malos[0]


@pytest.mark.parametrize("clave", ["oi", "oib"])
def test_la_cabecera_es_la_que_escribe_la_pagina(k112, clave):
    e = {"familia": "perp", "activo": "BTC"}
    js = (CARGA + "const s = JSON.parse(process.argv[3]); console.log(F.tituloPanel(process.argv[2], s, { familia: 'x', origen: 'y', unidad: 'base', activo: 'BTC' }));")
    serie = k112.SERIE[clave][0]
    datos = {"cubo_minutos": 5, "series": {serie: {"fuente": k112.FUENTES[serie]}}}
    p = subprocess.run(["node", "-e", js, FLUJO, clave, json.dumps(datos)], capture_output=True, text=True,
                       timeout=30)
    assert p.returncode == 0, p.stderr[-800:]
    assert p.stdout.strip() == k112.titulo(clave, datos, e, "y")
    assert "en monedas" in p.stdout

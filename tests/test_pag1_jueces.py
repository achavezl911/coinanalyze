"""PAG-1 · los jueces del arnes (K109, K111, K112, K113) recalculan las paginas por su cuenta: con mundos al azar dicen lo mismo que ellas."""

from __future__ import annotations

import importlib.util
import json
import random
import subprocess
from decimal import Decimal

import pytest

from tests.pag1_comun import RAIZ

T0 = 1766275200000  # un 00:00Z


def _juez(nombre):
    s = importlib.util.spec_from_file_location("juez_" + nombre[:4], RAIZ / "harness/checks" / nombre)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def _node(guion, datos):
    js = ("Object.assign(global, require('" + str(RAIZ / "static/flujo/flujo-calculo.js") + "'));"
          "const C = require('" + str(RAIZ / "static/libro/libro-calculo.js") + "');"
          "const T0 = " + str(T0) + "; const D = JSON.parse(require('fs').readFileSync(0, 'utf8')); console.log(JSON.stringify((() => {" + guion + "})()));")
    p = subprocess.run(["node", "-e", js], input=json.dumps(datos), capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr[-1500:]
    return json.loads(p.stdout)


@pytest.fixture(scope="module")
def k109():
    return _juez("K109-footprint.py")


@pytest.fixture(scope="module")
def k112():
    return _juez("K112-indicadores.py")


def _vela(k109, r, ts, minutos, transcurridos):
    con = r.randint(0, transcurridos * 4) if r.random() < 0.5 else transcurridos * 4
    comp = r.randint(0, con) if r.random() < 0.3 else con
    c = {"minutos_esperados": minutos * 4, "minutos_con_fila": con, "minutos_completos": comp, "completa": comp == minutos * 4}
    return {"ts": k109.iso_s(ts), "delta": str(r.randint(-99, 99) / 10), "total": "10", "cobertura": c, "niveles": [{"nivel": "1"}] if con else []}


def test_el_estado_de_las_velas_y_de_los_rangos_en_curso(k109, k112):
    r = random.Random(3)
    casos = []
    for marco, m in (("5m", 5), ("1h", 60), ("4h", 240)):
        for _ in range(150):
            seg = r.choice([r.randint(0, m * 60 + 200), r.randint(0, m) * 60 + r.choice([9, 10, 29, 30, 89, 90])])
            casos.append((marco, seg, _vela(k109, r, T0 // 1000, m, min(m, seg // 60))))
    paginas = _node("return D.map(([marco, seg, v]) => { const a = T0 + seg * 1000; const e = estadoVela(v, a, marco);"
                    " const q = estadoRango(T0, T0 + FLUJO_MARCOS[marco] * 60000, v.cobertura, a);"
                    " return [e.estado, e.faltan, sinOir(Object.assign({}, v, e)), q.estado, q.faltan]; })", casos)
    en_falta = 0
    for (marco, seg, v), (estado, faltan, sin_oir, rango, rfaltan) in zip(casos, paginas, strict=True):
        assert k109.estado(v, T0 // 1000 + seg, marco) == (estado, faltan), (marco, seg, v)
        v["_est"] = k112.estado_vela(v, T0 + seg * 1000, marco)
        assert v["_est"] == (estado, faltan) and k112.sin_oir(v) == sin_oir
        sv = {"desde": v["ts"], "hasta": k109.iso_s(T0 // 1000 + k109.MARCOS[marco] * 60), "as_of": k109.iso_s(T0 // 1000 + seg), "cobertura": v["cobertura"]}
        st = k109.estado_rango(sv)
        assert (st[0], st[2]) == (rango, rfaltan)
        en_falta += estado == "abierta" and bool(faltan)
    assert en_falta > 60


@pytest.mark.parametrize("sesion", ["eeuu", "13:30-20:00", "dia", "22:17-06:43"])
def test_el_cvd_de_sesion_de_k113_es_el_de_la_pagina(k109, k112, sesion):
    k113 = _juez("K113-raton.py")
    r = random.Random(5)
    ses = k113.sesion(sesion)
    casos = []
    for marco, m, n in (("1h", 60, 50), ("4h", 240, 18), ("1d", 1440, 5), ("15m", 15, 90)):
        for _ in range(6):
            velas, ini = [], {}
            for i in range(n):
                v = _vela(k109, r, T0 // 1000 + i * m * 60, m, m) if r.random() < 0.15 else _vela(k109, random.Random(1), T0 // 1000 + i * m * 60, m, m)
                if r.random() > 0.15:
                    v["cobertura"].update(minutos_con_fila=m * 4, minutos_completos=m * 4, completa=True)
                v["delta"] = str(r.randint(-99, 99) / 10)
                v["_est"] = k112.estado_vela(v, T0 + 10**10, marco)
                v["estado"], v["faltan"] = v["_est"]
                velas.append(v)
                for u in range(0, m, 1):
                    t = T0 + (i * m + u) * 60000
                    if k113.sesion_de(t, ses) == t:
                        ini[t] = None
            puntos = {}
            for s in ini:
                if r.random() < 0.8:
                    fin = s + ses[1] * 60000
                    est = r.random() < 0.8
                    puntos[s] = {"corte": fin, "delta": str(r.randint(-50, 50)), "estado": "completa" if est else "incompleta", "faltan": 0 if est else r.randint(1, 30)}
            casos.append((marco, m, velas, puntos))
    paginas = _node("const ses = leeSesion(D.s); return D.c.map(([marco, m, velas, p]) => { const A = {};"
                    " Object.keys(p).forEach((s) => { A[s] = { delta: null, estado: 'sin pedir', puntos: [p[s]] }; });"
                    " return cvdSesion(velas, ses, A, m).map((x) => [x.valor, x.estado]); });", {"s": sesion, "c": casos})
    con = 0
    for (marco, m, velas, puntos), ve in zip(casos, paginas, strict=True):
        arr = {s: {"delta": None, "estado": "sin pedir", "puntos": {p["corte"]: p}} for s, p in puntos.items()}
        mio = k113.cvd_sesion(velas, ses, arr, m * 60000)
        for i, ((v, e), (pv, pe)) in enumerate(zip(mio, ve, strict=True)):
            assert (None if pv is None else Decimal(pv), pe) == (v, e), (sesion, marco, i)
            con += pv is not None
    assert con > 30


def test_la_junta_de_la_capa_honda_de_k111_es_la_de_la_pagina():
    k111 = _juez("K111-libro.py")
    r = random.Random(9)
    casos = []
    for _ in range(60):
        kb, a, b = r.randint(9000, 9100), r.randint(12, 60), r.randint(12, 60)
        q = lambda n: [str(r.randint(0, 5000) / 1000) for _ in range(n)]  # noqa: E731
        foto = {"venue": "okx_swap", "ts": "2026-12-24T10:00:10.000Z", "compra": str(kb * 10 + 5), "venta": str(kb * 10 + 10),
                "compras": {"desde": str(kb * 10), "cantidades": q(a)}, "ventas": {"desde": str(kb * 10 + 10), "cantidades": q(b)}}
        sc, sv = r.randint(-2, 2), r.randint(-2, 2)
        honda = {"venue": "okx_swap", "ts": "2026-12-24T10:00:00.000Z", "compras": {"desde": str((kb - a - sc) * 10), "cantidades": q(150)},
                 "ventas": {"desde": str((kb + 1 + b + sv) * 10), "cantidades": q(150)}}
        casos += [(p, foto, honda) for p in ("10", "20", "50", "100")]
    paginas = _node("const T = Date.parse('2026-12-24T10:00:10Z'); return D.map(([paso, f, h]) => {"
                    " const cols = C.columnasDeFotos(C.agrupaFotos({ paso: '10', fotos: [f] }, paso), ['okx_swap'], [T], T + 1e7);"
                    " C.juntaHonda(cols, { fotos: [h] }, ['okx_swap'], paso, '10'); const s = cols[0].suma; const o = {};"
                    " for (let k = s.lo; k <= s.hi; k++) if (s.n[k - s.lo]) o[k] = [s.c[k - s.lo], s.v[k - s.lo], s.h ? s.h[k - s.lo] : 0]; return o; });", casos)
    e = {"activo": "BTC", "venues": ["okx_swap"]}
    for (paso, f, h), ve in zip(casos, paginas, strict=True):
        t = k111.epoch_ms(f["ts"])
        cols = k111.columnas(k111.agrupa({"paso": "10", "fotos": [f]}, paso), e, [t], t + 10**7)
        k111.junta_honda(cols, {"fotos": [h]}, e, paso)
        s = cols[0]["suma"]
        assert {str(k) for k in s["n"]} == set(ve), paso
        for k in s["n"]:
            assert ve[str(k)] == pytest.approx([s["c"][k], s["v"][k], (s.get("h") or {}).get(k, 0)], abs=1e-9)

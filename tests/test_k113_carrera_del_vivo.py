"""NOC-1 · K113 no da por mala una pagina a la que no le ha dado tiempo: el juez lee la pagina y DESPUES la red, y el precio en
vivo que acaba de llegar puede no estar pintado. Lo que exige no se afloja: a los APLICA_S, ROJO como siempre."""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import io
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from banco_checks import CHECKS

T0 = datetime(2026, 12, 24, 6, 31, tzinfo=UTC)
E = {"activo": "BTC", "marco": "1m", "familia": "perp", "hasta": None}


@pytest.fixture
def m():
    spec = importlib.util.spec_from_file_location("k113_raton", CHECKS / "K113-raton.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _iso(s: float) -> str:
    return (T0 + timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _cinta(pedida: float, llega: float, edad: float = 0.5, precio: str = "100.00") -> dict:
    """Una respuesta de la cinta: pedida y llegada (segundos desde T0), con su operacion de hace `edad` s."""
    return {"ruta": "/api/orderflow/cinta", "q": {"limit": "1", "venues": "binance_usdm"}, "estado": 200, "fin": True,
            "t": 5000 + pedida, "muro": T0.timestamp() + pedida, "fin_t": 5000 + llega,
            "cuerpo": {"as_of": _iso(llega), "operaciones": [{"venue": "binance_usdm", "precio": precio, "ts": _iso(llega - edad)}]}}


def _malos(m, mira: float, red: list, estado: str | None, precio: str = "100.00") -> list[str]:
    """Lo que el juez condena al mirar la pagina a los `mira` s, con esa red y la etiqueta en ese estado (None: sin linea)."""
    vivo = estado and {"venue": "binance_usdm", "texto": precio, "precio": precio, "estado": estado, "aviso": f"{estado} 1 s", "y": 60.5,
                       "fuera": None}
    pin = {"venues": ["binance_usdm"], "ancho": 500, "vivo": vivo,
           "escala": {"arriba": 10, "abajo": 110, "lo": 99.0, "hi": 101.0}}
    textos = [[x, 480, 60, "lienzo"] for x in (precio, f"{estado} 1 s")] if vivo else []
    J = m.Juez()
    m.juzga_vivo({"ahora": (T0.timestamp() + mira) * 1000, "pin": pin, "red": red, "textos": textos}, E, J, "[x]")
    return J.malos["V"]


@pytest.mark.parametrize(("hace", "rojo"), [(0.0, False), (0.3, False), (1.99, False), (2.01, True), (30.0, True)])
def test_la_primera_respuesta_recien_llegada_puede_no_estar_pintada_y_a_los_dos_segundos_es_un_rojo(m, hace, rojo):
    malos = _malos(m, 10 + hace, [_cinta(9, 10)], None)
    assert bool(malos) == rojo, malos
    assert not rojo or "no hay precio en vivo" in malos[0]


def test_con_otra_respuesta_mas_vieja_no_hay_excusa(m):
    [malo] = _malos(m, 15.1, [_cinta(9, 10), _cinta(14, 15)], None)
    assert "llegaron 2 respuestas" in malo


@pytest.mark.parametrize(("mira", "rojo"), [(12.0, True), (16.4, True), (16.6, False), (25.0, False)])
def test_sin_vivo_mientras_la_siguiente_respuesta_tarda_no_es_un_fallo_de_la_pagina(m, mira, rojo):
    """La ultima llego a los 10 s con una operacion de hace 0,5: hasta los 16,5 la etiqueta tiene que decir «vivo»."""
    malos = _malos(m, mira, [_cinta(9, 10), {**_cinta(14, 14), "cuerpo": None, "estado": None, "fin_t": None}], "sin vivo")
    assert bool(malos) == rojo and all("dice «sin vivo 1 s»" in x for x in malos), malos


@pytest.mark.parametrize(("hace", "rojo"), [(0.2, False), (2.1, True)])
def test_sin_vivo_de_la_respuesta_anterior_cuando_la_nueva_acaba_de_llegar(m, hace, rojo):
    malos = _malos(m, 30 + hace, [_cinta(9, 10), _cinta(29, 30)], "sin vivo")
    assert bool(malos) == rojo, malos


def test_lo_que_ya_condenaba_lo_sigue_condenando_y_lo_bueno_pasa(m):
    dos = [_cinta(9, 10), _cinta(14, 15)]
    assert _malos(m, 15.5, dos, "vivo") == [] and _malos(m, 18, dos, "vivo") == []
    assert "la etiqueta dice 99.50" in " ".join(_malos(m, 18, dos, "vivo", "99.50"))
    assert "no avisa de que no hay vivo" in " ".join(_malos(m, 18, [_cinta(9, 10), _cinta(14, 15, edad=12)], "vivo"))
    sin_hora = [{k: v for k, v in x.items() if k not in ("muro", "fin_t")} for x in dos]  # sin saber cuando llego: como antes
    assert "no hay precio en vivo" in _malos(m, 15.1, sin_hora[:1], None)[0]
    assert "dice «sin vivo 1 s»" in _malos(m, 40, sin_hora, "sin vivo")[0]


def test_la_hora_de_llegada_sale_de_los_eventos_de_la_red(m):
    class Sesion:
        eventos = [{"method": "Network.requestWillBeSent", "params": {"requestId": "1", "timestamp": 50.0, "wallTime": 1000.0,
                    "request": {"url": "https://x/api/orderflow/cinta?limit=1&venues=binance_usdm"}}},
                   {"method": "Network.responseReceived", "params": {"requestId": "1", "response": {"status": 200}}},
                   {"method": "Network.loadingFinished", "params": {"requestId": "1", "timestamp": 53.5}}]

        async def pide(self, metodo, **kw):
            return {"body": json.dumps({"as_of": _iso(0)})}

    class K:
        SystemExit2 = RuntimeError
    v = m.Vista(K, Sesion())
    asyncio.run(v.recoge_red())
    [x] = v.red.values()
    assert m.desde_que_llego({"ahora": 1004.0 * 1000}, x) == 0.5 and x["cuerpo"] == {"as_of": _iso(0)}
    assert "ahora: Date.now()" in m.COSECHA


# ---- W1 (auditoria): la pagina que no esta lista a los 60 s, porque espera al servidor o porque falla ella
AHORA = 1000.0
FP, LATIDO = "/api/orderflow/footprint?symbol=BTC", "/api/orderflow/cinta?symbol=BTC&venues=binance_usdm&minutos=1&limit=1"


def _pide(rid: str, ruta: str, hace: float) -> dict:
    return {"method": "Network.requestWillBeSent",
            "params": {"requestId": rid, "wallTime": AHORA - hace, "request": {"url": f"https://x{ruta}"}}}


def _llega(rid: str, como: str = "responseReceived") -> dict:
    return {"method": f"Network.{como}", "params": {"requestId": rid, "response": {"status": 200}}}


@pytest.mark.parametrize(("eventos", "faltan"), [
    ([_pide("1", FP, 59)], ["/api/orderflow/footprint"]),
    ([_pide("1", FP, 10)], ["/api/orderflow/footprint"]),
    ([_pide("1", FP, 9.9)], []),  # recien pedida: el latido de las velas de una pagina rota siempre tiene una en el aire
    ([_pide("1", FP, 59), _llega("1")], []),
    ([_pide("1", FP, 59), _llega("1", "loadingFailed")], []),
    ([_pide("1", LATIDO, 59)], []),
    ([_pide("1", "/static/flujo/flujo-app.js", 59), _pide("2", FP, 59), _llega("2")], ["/static/flujo/flujo-app.js"]),
    ([], [])])
def test_w1_que_peticiones_siguen_sin_respuesta(m, eventos, faltan):
    assert m.sin_respuesta(eventos, AHORA) == faltan


@pytest.mark.parametrize(("contesta", "rc", "dice"), [
    (False, 2, "NO MEDIDO: K113 · (P) [BTC 1m perp VIVO 1920x1080]: la pagina no estaba lista a los 60 s y seguia sin respuesta "
               "/api/orderflow/footprint"),
    (True, 1, "la pagina no pinto su vista")])
def test_w1_sin_estar_lista_es_no_medido_solo_si_espera_al_servidor(m, monkeypatch, capsys, contesta, rc, dice):
    """abre() y juzga() de verdad, con un navegador de mentira en el que la pagina nunca llega a estar lista."""
    monkeypatch.setattr(m.time, "time", lambda: AHORA)

    class Sesion:
        def __init__(self, ws):
            self.eventos = [_pide("1", FP, 59), _pide("2", LATIDO, 0.2)] + ([_llega("1")] if contesta else [])

        async def nada(self, *a, **k):
            return None
        pide = evalua = drena = cierra = nada

    @contextlib.asynccontextmanager
    async def connect(*a, **k):
        yield None

    @contextlib.contextmanager
    def chromium(ancho, alto):
        yield SimpleNamespace(puerto=1)
    K = SimpleNamespace(Sesion=Sesion, Chromium=chromium, SystemExit2=RuntimeError, binario_chromium=lambda: "chromium",
                        websockets=SimpleNamespace(connect=connect))
    modulo = m._modulo
    monkeypatch.setattr(m, "_modulo", lambda nombre, fichero: K if nombre == "k102_mesa" else modulo(nombre, fichero))
    monkeypatch.setattr(m.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b'{"webSocketDebuggerUrl": "ws://x"}'))
    monkeypatch.setattr(m, "BASE", "http://x")
    monkeypatch.setattr(m, "sql", lambda q: [["7"]])
    monkeypatch.setattr(m, "cabecera", dict)
    monkeypatch.setattr(m, "trae", lambda ruta, cab: (200, b"FLUJO_CRUZ"))
    assert m.juzga() == rc
    sale = capsys.readouterr().out
    assert dice in sale and sale.startswith("ROJO" if contesta else "NO MEDIDO")


# ---- CTR1-N6: con la referencia de su sesion, el color puede cambiar porque crecio la vela en curso
def _pin(ver: float, pasos: list[int], ultima: str) -> dict:
    """Dos velas: la de los `pasos` de color, que no cambia de cifras, y la que esta en curso."""
    vieja = {"ts": "2026-12-25T13:30:00Z", "niveles": [{"nivel": str(100 + i), "paso_color": k, "compra": "1", "venta": "2"} for i, k in enumerate(pasos)]}
    viva = {"ts": "2026-12-25T13:31:00Z", "niveles": [{"nivel": "100", "paso_color": 1, "compra": ultima, "venta": "0"}]}
    return {"ver": ver, "fin": 9.0, "n": 2, "escala": {"fila": 9.0, "modo": "manual"}, "velas": [vieja, viva]}


def _color(m, sesion: list[dict], refs=None) -> tuple[list[str], int]:
    """Lo que condena F-04 cuando las cosechas con «su sesion» son esas (la ultima se repite), y cuantas pidio. `refs`: el p98 de
    la sesion en cada una; sin el, se mueve con la vela en curso."""
    cosechas = {"visible": [_pin(9, [1, 1], "1"), _pin(6, [2, 1], "1")], "sesion": sesion}
    pedidas = {"visible": 0, "sesion": 0}

    async def nada(*_a, **_k):
        return None

    async def paso(nombre):
        ref = "sesion" if "sesion" in nombre else "visible"
        i, pedidas[ref] = pedidas[ref], pedidas[ref] + 1
        pin = cosechas[ref][min(i, len(cosechas[ref]) - 1)]
        return {"c": {"pin": pin}, "refs": {"dia": refs[min(i, len(refs) - 1)] if refs else pin["velas"][-1]["niveles"][0]["compra"]}}
    v = SimpleNamespace(clic_en=nada, tecla=nada, clic=nada, rueda=nada, s=SimpleNamespace(drena=nada))
    J, nomed = m.Juez(), []
    asyncio.run(m.recorrido_color(v, {"pasos": []}, {"J": J, "pref": "[x]", "nomed": nomed}, paso, lambda *a: a, {"ancho": 500}, 9, 9))
    assert nomed == []
    return J.malos["E"], pedidas["sesion"]


def test_si_crecio_la_vela_en_curso_se_vuelve_a_mirar_y_un_color_quieto_es_verde(m):
    malos, n = _color(m, [_pin(9, [1, 1], "1"), _pin(9, [2, 1], "7"), _pin(9, [2, 1], "7")])
    assert malos == [] and n >= 3


@pytest.mark.parametrize("vivas", [["1"] * 8, list("12345678")])
def test_un_color_que_cambia_con_lo_que_se_ve_sigue_siendo_rojo_crezca_o_no_la_vela_en_curso(m, vivas):
    malos, _n = _color(m, [_pin(9, [1 + i % 2, 1], u) for i, u in enumerate(vivas)])
    assert len(malos) == 1 and "cambio el color de 1 celdas (F-04)" in malos[0]


def test_si_la_vela_crece_y_la_referencia_de_su_sesion_no_se_mueve_no_hay_excusa(m):
    """Auditoria: con BTC al presente la vela en curso crece en casi cada mirada; si eso bastara, un color que depende del acercamiento
    -y no del desplazamiento, el gesto de los ultimos intentos- pasaba por bueno."""
    pines = [_pin(9, [1, 1], "1"), _pin(7, [2, 1], "2"), _pin(6, [3, 1], "3"), _pin(5, [4, 1], "4"), _pin(5, [4, 1], "5"), _pin(5, [4, 1], "6")]
    malos, _n = _color(m, pines, refs=[7.0])
    assert len(malos) == 1 and "cambio el color de 1 celdas (F-04)" in malos[0]

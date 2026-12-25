# ruff: noqa: F811
"""PAG-1 · 10. /libro y la escalera de la terminal: «sesión UTC máx X · mín Y» sin decir de cuanto dia sale.
(a) Con la cobertura del dia a medias (la ruta la sirve; la pagina la tira): seis horas sin escuchar y el maximo se escribe igual que con el dia entero.
(b) Al volver de noche a una pestana oculta: el perfil guardado es de AYER, se descarta, y lo que queda (un minuto de cinta) sale con de_perfil=true, sin
el aviso «(solo la cinta: sin perfil)» que existe para eso."""

from __future__ import annotations

import app.orderflow_lectura as lec
from tests.pag1_comun import MIN, mundo, pagina, t  # noqa: F401

V = ["binance_usdm"]
ESCALERA = """
const env = { CINTA: { pidiendoPerfil: false, perfil: null, perfilFallo: null, rec: C.recienteVacio() }, CARGA: 1, isoZ: F.isoZ, document: { hidden: false },
  window: { LIBRO_HITOS: { recibidos: { perfil: 0 } } }, VISTA: { activo: 'BTC', paso: '10' }, RUTA_PERFIL: 'perfil', pideEscalera() {},
  venuesVista: () => ['binance_usdm'], ahora: () => Date.parse(D.ahora) };
env.pedir = () => ({ ok: true, datos: D.perfil });
Ayuda.monta(Ayuda.lee('libro/libro-app.js').replace('async function lateSesion', 'function lateSesion').replace(
  'const sobre = await pedir(RUTA_PERFIL', 'const sobre = pedir(RUTA_PERFIL'), ['lateSesion'], env);
if (D.perfil_de) { env.ahora = () => Date.parse(D.perfil_de); }
env.lateSesion(1);
if (D.pagina) env.CINTA.rec = C.sumaReciente(env.CINTA.rec, D.pagina, '10');
const ext = C.extremosSesion(env.CINTA.perfil, env.CINTA.rec, '10');
// la frase, con el codigo de static/libro/libro-escalera.js
const src = Ayuda.lee('libro/libro-escalera.js');
const i = src.indexOf("partes.push('sesión UTC máx");
const partes = [];
new Function('partes', 'ext', 'nivelTexto', 'P', src.slice(i, src.indexOf(';', i)))(partes, ext, C.nivelTexto, 10);
return { frase: partes[0], ext };
"""


async def _perfil(mundo, desde: str, hasta: str, sin: tuple[str, str] | None):
    m, b, k = t(desde), t(hasta), 0
    while m < b:
        if not (sin and t(sin[0]) <= m < t(sin[1])):
            await mundo.minuto(m, V[0], compra=1, nivel=100000 + 10 * (k % 20))
        m, k = m + MIN, k + 1
    return await lec.perfil(mundo.c, symbol="BTC", desde=lec.iso(t(desde)), hasta=lec.iso(b), paso="10", venues=V[0], unidad="base")


async def test_control_el_dia_entero_escuchado(mundo, pagina):
    d = await _perfil(mundo, "2026-12-24T00:00", "2026-12-24T12:00", None)
    r = pagina(ESCALERA, perfil=d, ahora="2026-12-24T12:00:30Z")
    assert d["cobertura"]["completa"] and r["frase"] == "sesión UTC máx 100190 · mín 100000"


async def test_FALLO_a_seis_horas_sin_escuchar_no_es_el_maximo_de_la_sesion(mundo, pagina):
    d = await _perfil(mundo, "2026-12-24T00:00", "2026-12-24T12:00", ("2026-12-24T03:00", "2026-12-24T09:00"))
    assert not d["cobertura"]["completa"] and d["cobertura"]["minutos_completos"] == 360
    r = pagina(ESCALERA, perfil=d, ahora="2026-12-24T12:00:30Z")
    assert r["frase"] != "sesión UTC máx 100190 · mín 100000", r


PAGINA = {"as_of": "2026-12-25T06:00:00.000Z", "truncada": False,
          "operaciones": [{"ts": "2026-12-25T05:59:58.000Z", "venue": "binance_usdm", "id": "9", "precio": "101000", "base": "1", "usd": "101000", "agresor": "compra"}]}


def test_control_sin_ningun_perfil_dice_que_es_solo_la_cinta(pagina):
    r = pagina(ESCALERA, perfil={"niveles": []}, pagina=PAGINA, ahora="2026-12-25T06:00:00Z")
    assert r["frase"].endswith("(solo la cinta: sin perfil)")


async def test_FALLO_b_con_el_perfil_de_ayer_tambien_es_solo_la_cinta(mundo, pagina):
    d = await _perfil(mundo, "2026-12-24T00:00", "2026-12-24T12:00", None)
    r = pagina(ESCALERA, perfil=d, perfil_de="2026-12-24T12:00:30Z", pagina=PAGINA, ahora="2026-12-25T06:00:00Z")
    assert r["ext"]["dia"] == "2026-12-25" and r["frase"].endswith("(solo la cinta: sin perfil)"), r



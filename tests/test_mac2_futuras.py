"""MAC-2: una publicacion por venir de BLS no sale de macro_event solo porque su fichero le cambie el nombre.

Sale si se movio: su fichero, leido entero, da ese nombre en otra fecha que ocupa su sitio en la serie, entre la anterior y la
siguiente. Sin esa prueba se queda y se dice una vez. Las series son las de verdad: 2025 y 2026 del .ics, 2027 de su pagina.
"""

from __future__ import annotations

import functools
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_l43b_calendario_bls import CPI, FOMC, JOLTS, NFP, PAGINA, PPI, Banco, banco, corto, utc  # noqa: F401
from test_mac1_calendario import SIN_PAGINAS, TODO, estan, pon
from test_mac1r_pasadas import BLOQUES, ICS, SUYOS, el_de, ics_con, renombra

from app import external_macro as em
from app.entradas.insumos import _EVENTOS_SQL

RELOJES = [utc(2026, 12, 23, 18), utc(2027, 1, 2, 12), utc(2027, 6, 1, 12)]
DEL_ICS, DE_PAGINA = em.parse_bls_calendar(ICS), em.parse_bls_pagina(PAGINA, 2027)[0]
TODAS = [*DEL_ICS, *DE_PAGINA]
SITIOS = [m for m in re.finditer(r"<p>([^<]*, 2027)</p></td>\s*<td[^>]*><p>[^<]*</p></td>\s*<td[^>]*><p><strong>([^<]*)</strong>", PAGINA)
          if m[2].lower() in em.BLS_NOMBRES]


@functools.cache  # las mismas lecturas valen para todos los relojes
def lee_ics(texto: str) -> list[em.EventoMacro]:
    leido = em.parse_bls_calendar(texto)
    assert em.falta_en_el_ics(texto, leido) is None
    return leido


@functools.cache
def lee_pagina(texto: str) -> list[em.EventoMacro]:
    leido, falta = em.parse_bls_pagina(texto, 2027)
    assert falta is None
    return leido


def salen(ics: str | None, pagina: str | None, ahora: datetime, guardados=TODAS) -> list[str]:
    """Las claves que la lectura retira. Los dos ficheros tienen que estar enteros."""
    escribe, sobran = em.une_bls(lee_ics(ics) if ics else [], bool(ics), {2027: lee_pagina(pagina)} if pagina else {}, guardados, ahora)
    assert not {e[0] for e in escribe} & {g[0] for g in sobran}
    return [g[0] for g in sobran]


def pagina_con(m: re.Match, *, nombre: str | None = None, dia: datetime | None = None) -> str:
    """La pagina de 2027 con otro nombre u otro dia en esa fila."""
    fila = m[0]
    if nombre:
        fila = fila.replace(f"<strong>{m[2]}<", f"<strong>{nombre}<")
    if dia:
        fila = fila.replace(m[1], f"{dia:%A, %B %d, %Y}")
    return PAGINA[:m.start()] + fila + PAGINA[m.end():]


def bloque_en(i: int, dias: int) -> str:
    """El bloque del .ics en otro dia, a su misma hora de Nueva York."""
    return re.sub(r"(DTSTART[^\n]*:)(\d{8})", lambda m: f"{m[1]}{datetime.strptime(m[2], '%Y%m%d') + timedelta(days=dias):%Y%m%d}", BLOQUES[i])


def movida(g: em.EventoMacro, dias: int) -> datetime:
    return (g[1].astimezone(em.EASTERN) + timedelta(days=dias)).astimezone(em.UTC)


def cabe(g: em.EventoMacro, nueva: datetime, serie=TODAS) -> bool:
    fechas = [e[1] for e in serie if e[2] == g[2]]
    return max((t for t in fechas if t < g[1]), default=utc(2025, 1, 1, 5)) < nueva < min((t for t in fechas if t > g[1]), default=utc(2028, 1, 1, 5))


# ------------------------------------------------------------------------------------- las 140, de una en una
@pytest.mark.parametrize("ahora", [utc(2025, 1, 1), utc(2025, 9, 15), utc(2026, 6, 1, 12), *RELOJES], ids=lambda t: f"{t:%Y-%m-%d}")
@pytest.mark.parametrize("con_pagina", [True, False])
def test_ninguna_de_las_92_del_ics_sale_por_cambiar_de_nombre_o_faltar(ahora, con_pagina):
    """Con el reloj el 1 de junio de 2026 y la pagina sin leer salian 24 de las 28 que quedaban por venir."""
    assert len(SUYOS) == len(DEL_ICS) == 92
    for i in SUYOS:
        for cambio in (renombra(BLOQUES[i]), ""):
            assert salen(ics_con(**{f"b{i}": cambio}), PAGINA if con_pagina else None, ahora) == []


@pytest.mark.parametrize("ahora", RELOJES, ids=lambda t: f"{t:%Y-%m-%d}")
@pytest.mark.parametrize("ics", [ICS, None], ids=["con el .ics", "sin el"])
def test_ninguna_de_las_48_de_2027_sale_porque_la_pagina_la_renombre(ahora, ics):
    assert len(SITIOS) == 48
    for m in SITIOS:
        assert salen(ics, pagina_con(m, nombre=f"{m[2]} Summary"), ahora) == []


@pytest.mark.parametrize("dias", [1, 7, 20, -1, -7, -20])
def test_la_que_se_mueve_sale_mientras_no_pase_a_la_de_al_lado(dias):
    """Cada una de las 140 a 1, 7 y 20 dias. Se quedan solo las que saltan (o alcanzan) a otra de su nombre: ya no es su sitio."""
    quedan = []
    for i, g in zip(SUYOS, DEL_ICS, strict=True):
        ha_salido = salen(ics_con(**{f"b{i}": bloque_en(i, dias)}), PAGINA, utc(2025, 1, 1)) == [g[0]]
        assert ha_salido is cabe(g, movida(g, dias)), g
        quedan += [] if ha_salido else [g[0]]
    for m, g in zip(SITIOS, DE_PAGINA, strict=True):
        nueva = movida(g, dias)
        if nueva.astimezone(em.EASTERN).year == 2027:  # fuera de su año la pagina no esta entera
            ha_salido = salen(None, pagina_con(m, dia=nueva.astimezone(em.EASTERN)), utc(2026, 12, 23, 18)) == [g[0]]
            assert ha_salido is cabe(g, nueva), g
            quedan += [] if ha_salido else [g[0]]
    # a 20 dias, las del PPI de enero a marzo de 2026 y las dos de JOLTS de ese marzo; hacia atras, ademas, las primeras del .ics,
    # que caerian en 2024
    primeras = ["bls-jolts-202501071500", "bls-nfp-202501101330", "bls-ppi-202501141330", "bls-cpi-202501151330"]
    assert quedan == {
        20: ["bls-ppi-202601141330", "bls-ppi-202602271330", "bls-jolts-202603131400"],
        -20: [*primeras, "bls-ppi-202601301330", "bls-ppi-202603181230", "bls-jolts-202603311400"], -7: primeras[:1],
    }.get(dias, [])


# --------------------------------------------------------------------------------------- el refresco, de principio a fin
def se_quedan(caplog, que: str = "futura") -> list[str]:
    marca = f"macro_event_{que}_se_queda motivo='su fuente ya no la da: otro nombre, otra fecha o un hueco' fila="
    return [json.loads(x.removeprefix(marca))["event_key"] for r in caplog.records if (x := r.getMessage()).startswith(marca)]


def retiradas(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "bls_fecha_retirada" in r.getMessage()]


def sitio(dia: str, nombre: str) -> re.Match:
    (m,) = [m for m in SITIOS if m[1].endswith(dia) and m[2] == nombre]
    return m


UNA_DE_CADA = [("January 08, 2027", "Employment Situation", NFP), ("February 11, 2027", "Consumer Price Index", CPI),
               ("December 15, 2027", "Producer Price Index", PPI), ("March 09, 2027", "Job Openings and Labor Turnover Survey", JOLTS)]


@pytest.mark.parametrize(("dia", "nombre", "titulo"), UNA_DE_CADA)
@pytest.mark.parametrize("ahora", [RELOJES[0], utc(2027, 1, 2, 12)], ids=["2026", "2027"])
async def test_la_renombrada_se_queda_y_se_dice_una_vez(banco, caplog, ahora, dia, nombre, titulo):  # noqa: F811
    banco.reloj(ahora)
    await banco.refresca(ics=ICS, _2026=403)
    antes = [f for f in await banco.conn.fetch(TODO)]
    m = sitio(dia, nombre)
    clave = DE_PAGINA[SITIOS.index(m)][0]
    for _ in range(3):
        r = await banco.refresca(_2027=pagina_con(m, nombre=f"{nombre} (new)"))
        assert await banco.conn.fetch(TODO) == antes and not [e for e in r["errors"] if "2027" in e or "macro_event" in e]
    assert se_quedan(caplog) == [clave] and se_quedan(caplog, "pasada") == [] and retiradas(caplog) == []
    await banco.refresca(_2027=PAGINA)  # vuelve a darla y la pierde otra vez: es otra noticia. fetched_at no avanza en una transaccion
    await banco.conn.execute("UPDATE macro_event SET fetched_at = fetched_at + interval '1 hour'")
    await banco.refresca(_2027=pagina_con(m, nombre="Old Index"))
    assert se_quedan(caplog) == [clave, clave]


@pytest.mark.parametrize("dias", [1, 7, 20])
@pytest.mark.parametrize(("dia", "nombre", "titulo"), UNA_DE_CADA)
async def test_la_movida_sale_y_la_nueva_entra_en_la_misma_lectura(banco, caplog, dias, dia, nombre, titulo):  # noqa: F811
    banco.reloj(RELOJES[0])
    await banco.refresca(ics=ICS, _2026=403)
    m = sitio(dia, nombre)
    vieja = DE_PAGINA[SITIOS.index(m)]
    nueva = movida(vieja, dias)
    r = await banco.refresca(_2027=pagina_con(m, dia=nueva.astimezone(em.EASTERN)))
    fechas = [f for f, _ in await banco.filas(titulo)]
    if nueva.year == 2028:  # la pagina de 2027 no puede dar una de enero: no esta entera, y no cambia nada
        assert "bls_pagina_2027: incompleta, 1 eventos sin dia u hora legibles" in r["errors"] and vieja[1] in fechas and retiradas(caplog) == []
        return
    assert vieja[1] not in fechas and nueva in fechas and len(fechas) == 12 and se_quedan(caplog) == []
    assert retiradas(caplog) == [f"bls_fecha_retirada evento='{titulo}' fecha={vieja[1].isoformat()} ahora={nueva.isoformat()}"]


MOVIDA = pagina_con(sitio("January 13, 2027", "Consumer Price Index"), dia=datetime(2027, 1, 20))
ENERO, DIA_20 = ("bls-cpi-202701131330", utc(2027, 1, 13, 13, 30)), ("bls-cpi-202701201330", utc(2027, 1, 20, 13, 30))


@pytest.mark.parametrize("pagina", [
    "", 403, 500, MOVIDA.replace("</html>", ""), MOVIDA[:len(MOVIDA) // 2], MOVIDA.replace("May 2027</h1>", "</h1>"),
], ids=corto)
async def test_con_la_pagina_cortada_vacia_o_403_no_sale_nada(banco, caplog, pagina):  # noqa: F811
    await banco.refresca(ics=ICS)
    antes = await banco.conn.fetch(TODO)
    r = await banco.refresca(_2027=pagina)
    assert len(r["bls"]) == 1 and await banco.conn.fetch(TODO) == antes
    assert retiradas(caplog) == [] and se_quedan(caplog) == []  # sin leerla entera tampoco se dice que ya no la da


# ------------------------------------------------------------------------- la prueba que llega en dos lecturas
JULIO = el_de("20260714", "Consumer Price Index")
JULIO_14, JULIO_16 = ("bls-cpi-202607141230", utc(2026, 7, 14, 12, 30)), ("bls-cpi-202607161230", utc(2026, 7, 16, 12, 30))


def cortado(texto: str) -> str:
    return texto.replace("END:VCALENDAR", "")


@pytest.mark.parametrize("dias", [2, -2, 20])
async def test_un_ics_cortado_trae_la_nueva_y_el_entero_retira_la_vieja(banco, caplog, dias):  # noqa: F811
    """La nueva entra ya (que falte seria peor) y la vieja no sale hasta la lectura entera, donde la nueva ya esta guardada."""
    banco.reloj(utc(2026, 6, 1, 12))
    await banco.refresca(ics=ICS, _2027=403, _2026=403)
    con = ics_con(**{f"b{JULIO}": bloque_en(JULIO, dias)})
    nueva = (f"bls-cpi-{movida((*JULIO_14, CPI, 3, ''), dias):%Y%m%d%H%M}", movida((*JULIO_14, CPI, 3, ""), dias))
    for texto in (cortado(con), 403, cortado(con)):
        await banco.refresca(ics=texto)
        assert await estan(banco, JULIO_14, nueva) == [True, True] and retiradas(caplog) == []
    await banco.refresca(ics=con)
    assert await estan(banco, JULIO_14, nueva) == [False, True] and len(retiradas(caplog)) == 1 and se_quedan(caplog) == []


async def test_la_que_da_un_ics_cortado_no_prueba_nada_contra_la_pagina(banco, caplog):  # noqa: F811
    """La pagina, entera, renombra el CPI del 11 de febrero, y el .ics lo da el 18: con el .ics cortado aun no es prueba."""
    await banco.refresca(ics=ICS, _2026=403)
    vieja, nueva = ("bls-cpi-202702111330", utc(2027, 2, 11, 13, 30)), ("bls-cpi-202702181330", utc(2027, 2, 18, 13, 30))
    con = ICS.replace("END:VCALENDAR", "BEGIN:VEVENT\nDTSTART;TZID=US-Eastern:20270218T083000\nSUMMARY:Consumer Price Index\nEND:VEVENT\nEND:VCALENDAR")
    otro_nombre = pagina_con(sitio("February 11, 2027", "Consumer Price Index"), nombre="CPI")
    await banco.refresca(ics=cortado(con), _2027=otro_nombre)
    assert await estan(banco, vieja, nueva) == [True, True] and se_quedan(caplog) == [vieja[0]] and retiradas(caplog) == []
    await banco.refresca(ics=con)
    assert await estan(banco, vieja, nueva) == [False, True] and len(retiradas(caplog)) == 1


async def test_si_el_servicio_arranca_entre_las_dos_lecturas_se_quedan_las_dos_y_se_dice(banco, caplog, monkeypatch):  # noqa: F811
    banco.reloj(utc(2026, 6, 1, 12))
    await banco.refresca(ics=ICS, **SIN_PAGINAS)
    con = ics_con(**{f"b{JULIO}": bloque_en(JULIO, 2)})
    await banco.refresca(ics=cortado(con))
    otro = Banco(banco.conn, monkeypatch)  # otro pool: la memoria empieza de cero
    otro.reloj(utc(2026, 6, 1, 12))
    for _ in range(2):
        await otro.refresca(ics=con, **SIN_PAGINAS)
        assert await estan(banco, JULIO_14, JULIO_16) == [True, True]
    assert se_quedan(caplog) == [JULIO_14[0]] and retiradas(caplog) == []


@pytest.mark.parametrize("primero", ["pagina", "ics"])
async def test_los_dos_ficheros_la_mueven_20_dias_en_lecturas_distintas(banco, caplog, primero):  # noqa: F811
    """Mientras uno siga dando la vieja estan las dos; cuando la deja de dar, sale en esa lectura."""
    cambio = {"February 11, 2027": 20}
    dia, dias = next(iter(cambio.items()))
    m = sitio(dia, "Consumer Price Index")
    vieja = DE_PAGINA[SITIOS.index(m)]
    nueva = movida(vieja, dias)
    pagina = pagina_con(m, dia=nueva.astimezone(em.EASTERN))

    def ics_2027(*fuera: datetime) -> str:
        """El .ics cuando ya trae 2027: el de verdad con las fechas de la pagina."""
        nombres = {v: em.PUBLICACION_BLS[v][1] for v in em.EVENTOS_BLS.values()}
        fechas = [(e[2], nueva if e[1] in fuera else e[1]) for e in DE_PAGINA]
        mas = "".join(f"BEGIN:VEVENT\nDTSTART;TZID=US-Eastern:{t.astimezone(em.EASTERN):%Y%m%dT%H%M%S}\nSUMMARY:{nombres[n]}\nEND:VEVENT\n" for n, t in fechas)
        return ICS.replace("END:VCALENDAR", mas + "END:VCALENDAR")

    await banco.refresca(ics=ics_2027(), _2026=403)
    dos = [vieja[:2], (f"bls-cpi-{nueva:%Y%m%d%H%M}", nueva)]
    uno, otro = {"_2027": pagina}, {"ics": ics_2027(vieja[1])}
    if primero == "ics":
        uno, otro = otro, uno
    for _ in range(2):
        await banco.refresca(**uno)
        assert await estan(banco, *dos) == [True, True] and retiradas(caplog) == []
    await banco.refresca(**otro)
    assert await estan(banco, *dos) == [False, True] and len(retiradas(caplog)) == 1 and se_quedan(caplog) == []


async def test_una_mas_que_entro_con_un_ics_cortado_no_se_lleva_a_la_que_luego_se_renombra(banco, caplog):  # noqa: F811
    """El fichero entero dio las dos a la vez: son dos publicaciones, y lo recordado del cortado ya no vale."""
    banco.reloj(utc(2026, 6, 1, 12))
    await banco.refresca(ics=ICS, **SIN_PAGINAS)
    extra = bloque_en(JULIO, 2)
    await banco.refresca(ics=cortado(ics_con(**{f"b{JULIO}": extra})))
    await banco.refresca(ics=ics_con(**{f"b{JULIO}": f"{BLOQUES[JULIO]}BEGIN:VEVENT\n{extra}"}))
    await banco.refresca(ics=ics_con(**{f"b{JULIO}": f"{renombra(BLOQUES[JULIO])}BEGIN:VEVENT\n{extra}"}))
    assert await estan(banco, JULIO_14, JULIO_16) == [True, True] and se_quedan(caplog) == [JULIO_14[0]] and retiradas(caplog) == []


# ------------------------------------------------------------------------------ el sitio: bordes y casos dudosos
def ev(titulo: str, *cuando: int, fuente: str = "BLS calendar") -> em.EventoMacro:
    t = utc(*cuando)
    return (f"bls-{titulo.split()[0].lower()}-{t:%Y%m%d%H%M}", t, titulo, 3, fuente)


def quita(serie, ahora=utc(2025, 1, 1), *, fuera=(), entran=()) -> set[datetime]:  # noqa: B008
    """Lo que retira un .ics entero que da `serie` sin `fuera` y con `entran`. Los otros nombres, los de verdad."""
    resto = [e for e in DEL_ICS if e[2] != serie[0][2]]
    leido = [*(e for e in serie if e[1] not in fuera), *entran]
    return {g[1] for g in em.une_bls([*resto, *leido], True, {}, [*resto, *serie], ahora)[1]}


@pytest.mark.parametrize("dias", [1, 7, 15])
@pytest.mark.parametrize("ics", ["da las viejas", "cortado, sin la pagina", "sin leer"])
def test_la_que_mueve_un_fichero_entra_y_la_vieja_sale_cuando_nadie_la_da(ics, dias):
    """El CPI de enero se retrasa y el de diciembre, el ultimo, se adelanta. El de noviembre, renombrado antes, no paga por el de al lado."""
    cpi = [(*e[:4], "BLS calendar") for e in DE_PAGINA if e[2] == CPI]
    nuevas = [ev(CPI, *movida(g, n).timetuple()[:5]) for g, n in ((cpi[0], dias), (cpi[11], -dias))]
    movidas, guardadas, memoria = [*cpi[1:10], *nuevas], [*DEL_ICS, *cpi], {}
    lee = {"da las viejas": ([*cpi[:10], cpi[11]], True, {2027: movidas}), "sin leer": ([], False, {2027: movidas})}.get(ics, (movidas, False, {}))
    despues = [((x, True, {2027: x}), sale) for x, sale in ((movidas, [cpi[0]]), (movidas[1:], []))]  # y febrero, renombrado, se queda
    for lectura, sale in [(lee, []), (lee, []), *despues]:
        escribe, sobran = em.une_bls(*lectura, guardadas, RELOJES[0], memoria)
        assert sobran == sale and set(nuevas) <= set(escribe)
        guardadas = list({e[0]: e for e in (*guardadas, *escribe) if e not in sale}.values())


JOLTS_26 = [e for e in DEL_ICS if e[2] == JOLTS and e[1].year == 2026]


@pytest.mark.parametrize(("cuando", "sale"), [
    ((2026, 3, 13, 14, 1), True), ((2026, 3, 13, 14, 0), False), ((2026, 3, 13, 13, 59), False),
    ((2026, 5, 5, 13, 59), True), ((2026, 5, 5, 14, 0), False), ((2026, 5, 5, 14, 1), False),
])
def test_el_borde_es_la_publicacion_de_al_lado(cuando, sale):
    """JOLTS del 31 de marzo de 2026: su sitio va de la del 13 de marzo a la del 5 de mayo."""
    vieja = utc(2026, 3, 31, 14)
    assert vieja in {e[1] for e in JOLTS_26}
    assert quita(JOLTS_26, fuera=[vieja], entran=[ev(JOLTS, *cuando)]) == ({vieja} if sale else set())


@pytest.mark.parametrize(("falta", "nueva", "sale"), [
    ((2026, 12, 1, 15), (2026, 12, 31, 15), True), ((2026, 12, 1, 15), (2027, 1, 4, 15), False),  # la ultima: hasta el fin de su año
    ((2026, 12, 1, 15), (2027, 1, 1, 4, 59), True), ((2026, 12, 1, 15), (2027, 1, 1, 5, 0), False),  # el año, el de Nueva York
    ((2026, 1, 7, 15), (2026, 1, 1, 5, 0), True), ((2026, 1, 7, 15), (2026, 1, 1, 4, 59), False),  # y la primera, desde el principio
])
def test_a_la_primera_y_a_la_ultima_las_limita_su_año(falta, nueva, sale):
    assert quita(JOLTS_26, fuera=[utc(*falta)], entran=[ev(JOLTS, *nueva)]) == ({utc(*falta)} if sale else set())


def test_con_menos_nuevas_que_faltas_no_se_sabe_cual_y_no_sale_ninguna():
    """El CPI del 14 de julio y el del 12 de agosto faltan y aparece uno el 28 de julio: uno se movio y el otro, no se sabe."""
    cpi = [e for e in DEL_ICS if e[2] == CPI]
    dos = [utc(2026, 7, 14, 12, 30), utc(2026, 8, 12, 12, 30)]
    assert quita(cpi, fuera=dos, entran=[ev(CPI, 2026, 7, 28, 12, 30)]) == set()
    assert quita(cpi, fuera=dos, entran=[ev(CPI, 2026, 7, 28, 12, 30), ev(CPI, 2026, 8, 20, 12, 30)]) == set(dos)
    # y si la primera ya habia pasado, tambien cuenta: la nueva puede ser la suya
    assert quita(cpi, utc(2026, 7, 20), fuera=dos, entran=[ev(CPI, 2026, 7, 28, 12, 30)]) == set()
    # fuera de su sitio no estorba: la de octubre se movio, y la de julio se queda
    assert quita(cpi, fuera=[dos[0], utc(2026, 10, 14, 12, 30)], entran=[ev(CPI, 2026, 10, 20, 12, 30)]) == {utc(2026, 10, 14, 12, 30)}


def test_un_año_que_solo_estaba_a_medias_no_prueba_nada_de_su_ultima():
    """Guardadas hasta marzo; el .ics entero trae abril a diciembre y a marzo le ha cambiado el nombre: abril no es marzo movido."""
    cpi = [e for e in DEL_ICS if e[2] == CPI and e[1].year == 2026]
    marzo, despues = cpi[2], cpi[3:]
    assert quita(cpi[:3], fuera=[marzo[1]], entran=despues) == set()


def test_las_primeras_de_un_año_nuevo_no_son_la_ultima_del_anterior_movida():
    solo_2026 = [e for e in TODAS if e[1].year < 2027]
    for i, g in zip(SUYOS, DEL_ICS, strict=True):
        if g[1] >= utc(2026, 12, 1):
            assert salen(ics_con(**{f"b{i}": renombra(BLOQUES[i])}), PAGINA, utc(2026, 11, 20), solo_2026) == []


def test_el_cierre_del_gobierno_de_2025():
    """De octubre y noviembre de 2025 el .ics de hoy da el NFP del 20 de noviembre y el del 16 de diciembre, el CPI del 24 de
    octubre y el del 18 de diciembre, el PPI del 25 de noviembre y el JOLTS del 9 de diciembre. Las previstas de aqui son las que
    tocaban por el ritmo de los demas meses. Con el reloj el 1 de octubre y el cambio entero en una sola lectura sale lo que tiene
    una fecha nueva en su sitio, y se queda lo que BLS anulo o llevo mas alla de la siguiente: tres meses en dos fechas."""
    previstas = [ev(NFP, 2025, 10, 3, 12, 30), ev(NFP, 2025, 11, 7, 13, 30), ev(NFP, 2025, 12, 5, 13, 30),
                 ev(CPI, 2025, 10, 15, 12, 30), ev(CPI, 2025, 11, 13, 13, 30), ev(CPI, 2025, 12, 10, 13, 30),
                 ev(PPI, 2025, 10, 16, 12, 30), ev(PPI, 2025, 11, 14, 13, 30), ev(PPI, 2025, 12, 11, 13, 30),
                 ev(JOLTS, 2025, 11, 4, 15), ev(JOLTS, 2025, 12, 2, 15)]
    guardadas = [e for e in TODAS if not utc(2025, 10, 1) < e[1] < utc(2026, 1, 1)] + previstas
    fuera = salen(ICS, None, utc(2025, 10, 1), guardadas)
    assert sorted(fuera) == ["bls-cpi-202512101330", "bls-jolts-202512021500", "bls-nfp-202511071330", "bls-nfp-202512051330"]
    # de una en una, que es como BLS lo fue diciendo: el CPI del 15 al 24 de octubre
    solo_cpi = [e for e in guardadas if e[2] == CPI]
    assert quita(solo_cpi, utc(2025, 10, 10), fuera=[previstas[3][1]], entran=[ev(CPI, 2025, 10, 24, 12, 30)]) == {previstas[3][1]}


# ------------------------------------------------------------------------------ quien la lee y como se quita a mano
async def test_la_que_se_queda_es_un_evento_de_mas_y_el_manual_la_quita(banco, caplog):  # noqa: F811
    async def ven(t: datetime) -> tuple:
        eventos = [dict(f) for f in await banco.conn.fetch(TODO)]
        riesgo = em.build_external_macro_context([], eventos, [], now=t)["event_risk"]
        return riesgo["level"], [f["title"] for f in await banco.conn.fetch(_EVENTOS_SQL, t, t + timedelta(days=1), 3)]

    vispera = ENERO[1] - timedelta(hours=10)
    await banco.refresca(ics=ICS, fomc=FOMC, _2026=403)
    otro_nombre = pagina_con(sitio("January 13, 2027", "Consumer Price Index"), nombre="CPI")
    await banco.refresca(_2027=otro_nombre)
    assert await ven(vispera) == ("alto", [CPI])
    manual = (Path(__file__).resolve().parents[1] / "docs/OPERATIONS.md").read_text(encoding="utf-8")
    assert all(x in manual for x in ("`macro_event_futura_se_queda motivo=", "`bls_fecha_retirada evento="))
    (orden,) = re.findall(r"```sql\n(DELETE FROM macro_event .*?;)\n```", manual, re.S)
    (linea,) = [r.getMessage().partition(" fila=")[2] for r in caplog.records if "_futura_se_queda" in r.getMessage()]
    antes = await banco.conn.fetch(TODO)
    fuera = await banco.conn.fetch(orden.replace("FILA", linea))
    assert [f["event_key"] for f in fuera] == [ENERO[0]]
    await banco.refresca()  # su fuente no la da: no vuelve
    assert await banco.conn.fetch(TODO) == [f for f in antes if f["event_key"] != ENERO[0]]
    assert (await ven(vispera))[1] == []
    await banco.refresca(_2027=PAGINA)  # y si la vuelve a dar, vuelve
    assert await estan(banco, ENERO) == [True] and await ven(vispera) == ("alto", [CPI])


async def test_una_puesta_a_mano_ni_sale_ni_cuenta_en_la_serie(banco):  # noqa: F811
    await banco.refresca(ics=ICS)
    a_mano = ("a-mano", utc(2027, 1, 18, 13, 30), CPI, "manual")
    await pon(banco, a_mano)
    await banco.refresca(_2027=MOVIDA)
    assert await estan(banco, a_mano, ENERO, DIA_20) == [True, False, True]

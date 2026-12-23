"""MAC1-R: una publicacion de BLS de verdad no sale de macro_event porque su fichero le cambie el nombre o la pierda.

Una fila pasada de BLS sale solo si ademas esta a una hora que no es la de su publicacion, y esa hora la dice el fichero de
su fuente. La que se queda sin que nadie la de se dice en el log con la fila entera, una vez y no en cada lectura.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path

import pytest
from test_l43b_calendario_bls import CPI, FILA, JOLTS, NFP, PAGINA, banco, corto, utc  # noqa: F401
from test_mac1_calendario import (
    DECISION,
    FALSAS,
    FED,
    FUENTE_FED,
    ICS,
    OTRA,
    SIN_PAGINAS,
    TODO,
    estan,
    pon,
    retiradas,
)

from app import external_macro as em

CABEZA, *BLOQUES = ICS.split("BEGIN:VEVENT\n")
SUYOS = [i for i, b in enumerate(BLOQUES) if "SUMMARY:Employment Situation of Veterans\n" not in b]
SALEN = {f[0] for f in FALSAS}
EMPLEO_JUNIO = ("bls-nfp-202606051230", utc(2026, 6, 5, 12, 30), NFP, "BLS calendar")


def ics_con(**cambios) -> str:
    """El .ics de verdad con el bloque `bN` cambiado; vacio, el bloque no esta."""
    nuevos = [cambios.get(f"b{i}", b) for i, b in enumerate(BLOQUES)]
    return "BEGIN:VEVENT\n".join([CABEZA, *(b for b in nuevos if b)]) + ("" if nuevos[-1] else "END:VCALENDAR\n")


def renombra(bloque: str) -> str:
    return re.sub(r"(SUMMARY:.*)\n", r"\1 Summary\n", bloque)


def el_de(dia: str, nombre: str) -> int:
    (i,) = [i for i, b in enumerate(BLOQUES) if f":{dia}T" in b and f"SUMMARY:{nombre}\n" in b]
    return i


RENOMBRADO = ics_con(**{f"b{el_de('20260605', 'Employment Situation')}": renombra(BLOQUES[el_de("20260605", "Employment Situation")])})


def se_quedan(caplog) -> list[dict]:
    marca = "macro_event_pasada_se_queda motivo='su fuente ya no la da: otro nombre, otra fecha o un hueco' fila="
    lineas = [r.getMessage() for r in caplog.records if "_se_queda" in r.getMessage()]
    assert all(x.startswith(marca) for x in lineas)
    return [json.loads(x.removeprefix(marca)) for x in lineas]


def lee(texto=None, paginas=None):
    """Lo que lee el refresco de un .ics o de unas paginas anuales, que tienen que estar enteros."""
    ics = em.parse_bls_calendar(texto) if texto else []
    assert not texto or em.falta_en_el_ics(texto, ics) is None
    return ics, {anio: em.parse_bls_pagina(p, anio)[0] for anio, p in (paginas or {}).items() if em.parse_bls_pagina(p, anio)[1] is None}


def salen(guardados, ics, paginas, ahora=utc(2026, 12, 23, 18)):  # noqa: B008
    return em.pasadas_sin_fuente(guardados, ics, set(), ics, paginas, ahora)


# ---------------------------------------------------------------------------- una de verdad no sale, sea cual sea
@pytest.mark.parametrize("cambio", [renombra, lambda _: ""], ids=["con otro nombre", "sin ella"])
def test_ninguna_publicacion_del_ics_sale_porque_el_fichero_la_pierda(cambio):
    """Las 92, de una en una: antes de MAC1-R salian 83."""
    guardados = em.parse_bls_calendar(ICS)
    assert len(guardados) == len(SUYOS) == 92
    lecturas = [lee(ics_con(**{f"b{i}": cambio(BLOQUES[i])}))[0] for i in SUYOS]
    assert [g[0] for ics in lecturas for g in salen(guardados, ics, {})] == []
    for suya, ics in zip(guardados, lecturas, strict=True):
        assert em.bls_ya_no_da(guardados, ics, ics, {}, utc(2026, 12, 23, 18)) == [suya]


def test_ninguna_de_la_pagina_anual_sale_porque_la_pagina_la_renombre():
    """Las 48 de 2027, de una en una, cuando ya han pasado."""
    guardados, falta = em.parse_bls_pagina(PAGINA, 2027)
    sitios = [m for m in re.finditer(r"<strong>([^<]*)</strong>", PAGINA) if m[1].lower() in em.BLS_NOMBRES]
    assert falta is None and len(sitios) == len(guardados) == 48
    for m in sitios:
        _, paginas = lee(paginas={2027: f"{PAGINA[:m.end(1)]} Summary{PAGINA[m.end(1):]}"})
        assert len(paginas[2027]) == 47 and salen(guardados, [], paginas, utc(2027, 12, 31, 12)) == []
        assert len(em.bls_ya_no_da(guardados, [], [], paginas, utc(2027, 12, 31, 12))) == 1


# ------------------------------------------------------------------------------------- la hora, la de su fichero
def fila(titulo, *cuando, fuente="BLS calendar"):
    return (f"x-{titulo[:3]}-{'-'.join(map(str, cuando))}", utc(*cuando), titulo, 3, fuente)


@pytest.mark.parametrize(("titulo", "cuando", "sale"), [
    (CPI, (2026, 7, 21, 12, 30), False), (CPI, (2026, 1, 20, 13, 30), False),  # las 8:30, en verano y en invierno
    (CPI, (2026, 7, 21, 13, 30), True), (CPI, (2026, 1, 20, 12, 30), True),  # la hora de la otra mitad del año
    (CPI, (2026, 7, 21, 12, 29), True), (CPI, (2026, 7, 21, 12, 31), True),
    (CPI, (2026, 7, 21, 14, 0), True), (JOLTS, (2026, 7, 21, 14, 0), False),  # las 10:00 son la de JOLTS y no la de CPI
    (JOLTS, (2026, 1, 20, 15, 0), False), (JOLTS, (2026, 7, 21, 12, 30), True),
])
def test_solo_sale_la_que_no_esta_a_la_hora_de_su_publicacion(titulo, cuando, sale):
    mala = fila(titulo, *cuando)
    assert salen([mala], *lee(ICS)) == [mala] * sale
    en_pagina = fila(titulo, 2027, *cuando[1:], fuente="BLS schedule")
    assert salen([en_pagina], *lee(paginas={2027: PAGINA}), utc(2027, 12, 31)) == [en_pagina] * sale


def a_las_diez(*dias: str) -> str:
    return ics_con(**{f"b{i}": BLOQUES[i].replace("T083000", "T100000") for i in (el_de(d, "Employment Situation") for d in dias)})


EMPLEOS = [m[1] for b in BLOQUES if "SUMMARY:Employment Situation\n" in b and (m := re.search(r"DTSTART[^\n]*:(\d{8})T", b))]


@pytest.mark.parametrize(("dias", "sale"), [
    ([], True), (["20251120"], True),  # una movida no hace costumbre
    (["20251120", "20251216"], False), (EMPLEOS, False),
], ids=["ninguna", "una", "dos", "todas"])
def test_la_hora_la_dice_el_fichero_y_no_una_constante(dias, sale):
    mala = fila(NFP, 2026, 4, 28, 14)
    assert salen([mala], *lee(a_las_diez(*dias))) == [mala] * sale


def test_si_el_fichero_no_da_la_hora_no_sale_ninguna():
    mala = fila(NFP, 2026, 4, 28, 14)
    todas = {f"b{i}": renombra(b) for i, b in enumerate(BLOQUES) if "SUMMARY:Employment Situation\n" in b}
    assert salen([mala], *lee(ics_con(**todas))) == []
    # tres a tres horas distintas: ninguna se repite, y no se sabe cual es la suya
    sitios = [el_de(d, "Employment Situation") for d in (EMPLEOS[0], EMPLEOS[8], EMPLEOS[-1])]
    tres = todas | {f"b{i}": BLOQUES[i].replace("T083000", f"T{h}0000") for i, h in zip(sitios, ("08", "09", "11"), strict=True)}
    assert salen([mala], *lee(ics_con(**tres))) == []


# ----------------------------------------------------------------------------------- lo que se queda se dice, una vez
async def test_salen_las_tres_falsas_y_la_que_se_queda_se_dice_una_vez(banco, caplog):  # noqa: F811
    await banco.refresca(ics=ICS, fomc=FED, **SIN_PAGINAS)
    limpia = {f["event_key"] for f in await banco.conn.fetch(TODO)}
    await pon(banco, *FALSAS, EMPLEO_JUNIO)
    for texto in (RENOMBRADO, RENOMBRADO, 403, RENOMBRADO.replace("END:VCALENDAR", ""), RENOMBRADO):
        r = await banco.refresca(ics=texto)
        assert {f["event_key"] for f in await banco.conn.fetch(TODO)} == limpia
        assert [e for e in r["errors"] if e.startswith("macro_event")] == []
    assert {f["event_key"] for f in retiradas(caplog)} == SALEN and len(retiradas(caplog)) == 3
    assert se_quedan(caplog) == [{
        "event_key": EMPLEO_JUNIO[0], "event_at": "2026-06-05T12:30:00+00:00", "title": NFP, "importance": 3,
        "source": "BLS calendar", "fetched_at": "2026-12-22T12:10:20.503513+00:00"}]


async def test_si_su_fuente_la_vuelve_a_dar_y_la_pierde_se_dice_otra_vez(banco, caplog):  # noqa: F811
    await pon(banco, EMPLEO_JUNIO)
    for texto, dichas in ((RENOMBRADO, 1), (ICS, 1), (RENOMBRADO, 2), (RENOMBRADO, 2)):
        await banco.refresca(ics=texto, fomc=500, **SIN_PAGINAS)
        assert len(se_quedan(caplog)) == dichas and await estan(banco, EMPLEO_JUNIO) == [True]


async def test_con_una_fecha_movida_quedan_las_dos_y_se_dice(banco, caplog):  # noqa: F811
    await pon(banco, EMPLEO_JUNIO)
    i = el_de("20260605", "Employment Situation")
    await banco.refresca(ics=ics_con(**{f"b{i}": BLOQUES[i].replace(":20260605T", ":20260608T")}), fomc=500, **SIN_PAGINAS)
    movida = ("bls-nfp-202606081230", EMPLEO_JUNIO[1] + timedelta(days=3))
    assert await estan(banco, EMPLEO_JUNIO, movida) == [True, True]
    assert [f["event_key"] for f in se_quedan(caplog)] == [EMPLEO_JUNIO[0]] and retiradas(caplog) == []


async def test_de_un_año_que_el_ics_deja_de_traer_no_se_dice_nada(banco, caplog):  # noqa: F811
    """El 1 de enero el .ics puede quitar 2025 entero: ni sale ni es noticia. Lo de 2026 se sigue juzgando."""
    await banco.refresca(ics=ICS, fomc=500, **SIN_PAGINAS)
    banco.reloj(utc(2027, 1, 1, 5))
    await pon(banco, *FALSAS[1:])
    antes = await banco.conn.fetch(TODO)
    solo_2026 = ics_con(**{f"b{i}": "" for i, b in enumerate(BLOQUES) if re.search(r"DTSTART[^\n]*:2025", b)})
    await banco.refresca(ics=solo_2026, _2028=404)
    ahora = await banco.conn.fetch(TODO)
    assert {f["event_key"] for f in antes} - {f["event_key"] for f in ahora} == {FALSAS[2][0]} and se_quedan(caplog) == []


async def test_con_mas_de_tres_se_dice_cuales_una_vez(banco, caplog):  # noqa: F811
    await pon(banco, *FALSAS, OTRA)
    for _ in range(3):
        r = await banco.refresca(ics=ICS, fomc=FED, **SIN_PAGINAS)
        assert [e for e in r["errors"] if e.startswith("macro_event: 4 fechas pasadas")]
        assert await estan(banco, *FALSAS, OTRA) == [True] * 4 and retiradas(caplog) == []
    assert sorted(f["event_key"] for f in se_quedan(caplog)) == sorted([*SALEN, OTRA[0]])


async def test_lo_de_la_fed_sigue_saliendo_sin_mirar_la_hora(banco, caplog):  # noqa: F811
    """A un año de la Fed con una fila de menos se le nota (son ocho): no necesita la guarda, y las 14:00 las pone el lector."""
    await pon(banco, ("fomc-20260820", utc(2026, 8, 20, 18), DECISION, FUENTE_FED))
    await banco.refresca(ics=500, fomc=FED, **SIN_PAGINAS)
    assert [f["event_key"] for f in retiradas(caplog)] == ["fomc-20260820"] and se_quedan(caplog) == []


# -------------------------------------------------------------------------------------- docs/OPERATIONS.md, tal cual
async def test_la_vuelta_atras_del_manual_la_pone_y_se_queda(banco, caplog):  # noqa: F811
    manual = (Path(__file__).resolve().parents[1] / "docs/OPERATIONS.md").read_text(encoding="utf-8")
    (orden,) = re.findall(r"```sql\n(INSERT INTO macro_event\(.*?;)\n```", manual, re.S)
    assert all(x in manual for x in ("`macro_event_pasada_retirada fila=", "`macro_event_pasada_se_queda motivo="))
    await pon(banco, *FALSAS)
    antes = [dict(f) for f in await banco.conn.fetch(TODO)]
    await banco.refresca(ics=ICS, fomc=FED, **SIN_PAGINAS)
    lineas = [r.getMessage().partition(" fila=")[2] for r in caplog.records if r.getMessage().startswith("macro_event_pasada_retirada")]
    for linea in lineas:
        await banco.conn.execute(orden.replace("FILA", linea))
    for _ in range(2):
        await banco.refresca()
        quedan = [dict(f) for f in await banco.conn.fetch(TODO) if f["source"] == "manual"]
        assert len(lineas) == 3 and quedan == [f | {"source": "manual"} for f in antes]

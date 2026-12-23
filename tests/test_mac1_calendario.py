"""MAC-1: el calendario guardaba tres eventos que no ocurrieron y podia perder una reunion de la Fed.

fixtures/fomc_calendario_20261222.html son los encabezados y las celdas de mes y dia de la pagina de la Fed (2021 a 2027) y
fixtures/bls_ics_20261222.ics los eventos de los cuatro nombres, mas los de «Employment Situation of Veterans», del
.ics de BLS; las dos lecturas son del 2026-12-22. El refresco es el de verdad, contra Postgres (Banco).
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pytest
from test_l43b_calendario_bls import (  # noqa: F401
    AHORA,
    CPI,
    FILA,
    FOMC_2026,
    FOMC_2027,
    JOLTS,
    NFP,
    PAGINA,
    banco,
    corto,
    de_otro_anio,
    ics,
    pagina_fomc,
    utc,
)

from app import external_macro as em

FIXTURES = Path(__file__).parent / "fixtures"
FED = (FIXTURES / "fomc_calendario_20261222.html").read_text(encoding="utf-8")
ICS = (FIXTURES / "bls_ics_20261222.ics").read_text(encoding="utf-8")
DECISION, FUENTE_FED = "Decisión FOMC", "Federal Reserve"
TODO = "SELECT event_key, event_at, title, importance, source, fetched_at FROM macro_event ORDER BY 1, 2"


def dias(texto: str) -> list[str]:
    return [f"{e[1].astimezone(em.EASTERN):%Y-%m-%d}" for e in em.parse_fomc_calendar(texto)]


def un_anio(celda: str, anio: int = 2027, antes: str = "", despues: str = "") -> str:
    return pagina_fomc(**{f"_{anio}": "|".join(x for x in (antes, celda, despues) if x)})


# ------------------------------------------------------------------------------- la pagina de la Fed: notas y dos meses
def test_la_pagina_de_verdad_da_ocho_decisiones_por_año():
    leidos = dias(FED)
    assert {a: sum(d.startswith(str(a)) for d in leidos) for a in range(2021, 2028)} == dict.fromkeys(range(2021, 2028), 8)
    assert "2025-08-22" not in leidos  # «22 (notation vote)»
    assert {"2023-02-01", "2023-11-01", "2024-05-01"} <= set(leidos)  # Jan/Feb 31-1, Oct/Nov 31-1, Apr/May 30-1
    assert not {"2023-01-01", "2023-10-01", "2024-04-01"} & set(leidos) and leidos[-1] == "2027-11-17"
    assert em.anios_enteros_fomc(FED, 2026) == ({2026, 2027}, None)
    assert em.pasados_enteros_fomc(FED, 2026) == (set(range(2021, 2027)), None)


@pytest.mark.parametrize(("celda", "dia"), [
    ("August 22 (notation vote)", None), ("August 22 (Notation Vote)*", None), ("March 17-18 (cancelled)", None),
    ("March 17-18* (canceled)", None), ("Apr/May 30-1 (cancelled)", None),
    ("March 15 (unscheduled)", "2027-03-15"), ("March 2-3* (unscheduled)", "2027-03-03"),
    ("Apr/May 30-1 (Unscheduled)", "2027-05-01"),
    ("June 8-9*", "2027-06-09"), ("June 8 – 9 *", "2027-06-09"), ("June 9", "2027-06-09"),
])
def test_la_nota_dice_si_la_fila_es_una_reunion(celda, dia):
    """Las notas son las que la Fed ha escrito en sus paginas de 2020 y de 2025. Una fila que no es reunion no deja hueco."""
    pagina = pagina_fomc(_2026=FOMC_2026, _2027=f"{FOMC_2027}|{celda}")
    assert dias(pagina)[16:] == ([dia] if dia else [])
    assert em.anios_enteros_fomc(pagina, 2026) == ({2026, 2027}, None)


@pytest.mark.parametrize("nota", ["(videoconference)", "()", "(notation vote, unscheduled)", "(unscheduled) (cancelled)", "cancelled"])
async def test_una_nota_que_nadie_conoce_no_se_guarda_y_se_dice(banco, nota):  # noqa: F811
    r = await banco.refresca(fomc=pagina_fomc(_2026=FOMC_2026, _2027=f"{FOMC_2027}|December 7-8 {nota}"))
    dice = " + ".join(e for e in r["errors"] if e.startswith("fomc"))
    assert dice.startswith("fomc: incompleta, 1 reuniones de 2027 ") and r["status"] == "partial"
    if re.fullmatch(r"\([^()]*\)", nota):
        assert dice.endswith(f"con una nota desconocida (December 7-8 {nota})")
    assert [f for f, _ in await banco.filas(DECISION)][-1] == utc(2027, 11, 17, 19)


async def test_una_nota_desconocida_de_un_año_pasado_tambien_se_dice(banco):  # noqa: F811
    r = await banco.refresca(fomc=FED.replace("22 (notation vote)", "22 (review)"))
    assert [e for e in r["errors"] if e.startswith("fomc")] == [
        "fomc: incompleta, 1 reuniones de 2025 con una nota desconocida (August 22 (review))"]
    assert not await banco.conn.fetchval("SELECT count(*) FROM macro_event WHERE event_key = 'fomc-20250822'")


@pytest.mark.parametrize(("celda", "dia"), [
    ("Jan/Feb 31-1", "2027-02-01"), ("Apr/May 30-1", "2027-05-01"), ("April/May 30-1*", "2027-05-01"), ("Sept./Oct. 30-1", "2027-10-01"),
    ("Oct/Nov 31-1", "2027-11-01"), ("Jun/Jul 29-1", "2027-07-01"), ("Apr/May 30-7", "2027-05-07"), ("Apr 27-28", "2027-04-28"),
    # no se inventa: meses que no se siguen, un dia que no existe, un solo dia, mas de una semana, una etiqueta corta
    ("Jan/Mar 31-1", None), ("May/Apr 30-1", None), ("Feb/Mar 29-1", None), ("Apr/May 1", None), ("Apr/May 30-8", None),
    ("Apr/May/Jun 30-1", None), ("Ap/May 30-1", None), ("Foo/May 30-1", None), ("April 30-1", None), ("June 31", None),
])
def test_una_reunion_entre_dos_meses_acaba_en_el_segundo(celda, dia):
    assert dias(un_anio(celda)) == ([dia] if dia else [])
    if dia is None:
        assert "1 reuniones de 2027 sin fecha legible" in em.anios_enteros_fomc(un_anio(celda), 2027)[1]


def test_la_vuelta_del_año():
    """«Dec/Jan 31-1» acaba en enero: del año siguiente al del encabezado si cierra su lista, del suyo si la abre."""
    assert dias(un_anio("Dec/Jan 31-1", antes="October 26-27")) == ["2027-10-27", "2028-01-01"]
    assert dias(un_anio("Dec/Jan 31-1", despues="March 16-17")) == ["2027-01-01", "2027-03-17"]
    assert dias(un_anio("Dec/Jan 31-1")) == []  # sola, no se sabe cual
    evento = em.parse_fomc_calendar(un_anio("Dec/Jan 31-1", antes="October 26-27"))[-1]
    assert evento[:2] == ("fomc-20280101", utc(2028, 1, 1, 19))
    # en su año cuenta enero del siguiente ni como primer trimestre ni como hueco
    sin_primero = FOMC_2027.replace("January 26-27|March 16-17*|", "") + "|Dec/Jan 31-1"
    assert em.anios_enteros_fomc(pagina_fomc(_2026=FOMC_2026, _2027=sin_primero), 2026)[1] == "un trimestre de 2027 sin reuniones"


@pytest.mark.parametrize(("ahora", "sigue"), [(utc(2028, 1, 1, 4, 59, 59), 2027), (utc(2028, 1, 1, 5), 2028)])
async def test_la_reunion_de_fin_de_año_no_se_retira_en_ninguno_de_los_dos_relojes(banco, ahora, sigue):  # noqa: F811
    banco.reloj(ahora)
    de_2028 = "January 25-26|March 14-15*|April 25-26|June 13-14*|July 25-26|September 19-20*|October 31|December 12-13*"
    pagina = pagina_fomc(_2028=de_2028, _2027=FOMC_2027 + "|Dec/Jan 31-1")
    for _ in range(2):
        r = await banco.refresca(fomc=pagina)
        assert [e for e in r["errors"] if e.startswith("fomc")] == [] and em._anio_ny(ahora) == sigue
        assert (await banco.filas(DECISION, ahora))[0][0] == utc(2028, 1, 1, 19) and len(await banco.filas(DECISION, ahora)) == 9


def test_a_una_fila_sin_fecha_no_se_le_pone_la_de_la_siguiente():
    sin_fecha = re.sub(r'(January</strong></div>\n)<div class="fomc-meeting__date[^\n]*</div></div>', r"\1</div>", un_anio("January 26-27", despues="March 16-17"))
    assert sin_fecha.count("__month") == 2 and sin_fecha.count("__date") == 1
    assert dias(sin_fecha) == ["2027-03-17"]


# ----------------------------------------------------------------------------------------------- BLS: la hora
VETERANOS, EMPLEO = "Employment Situation of Veterans", "Employment Situation"


def a_las(dia: date, hora: int, minuto: int) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=em.EASTERN)


@pytest.mark.parametrize("dia", [date(2027, 1, 19), date(2027, 7, 20)])  # con y sin horario de verano
@pytest.mark.parametrize(("nombre", "hora", "titulo"), [
    (EMPLEO, (8, 30), NFP), (EMPLEO, (10, 0), NFP), ("employment  situation", (8, 30), NFP), ("EMPLOYMENT SITUATION", (10, 0), None),
    ("consumer price index", (8, 29), None), ("consumer price index", (8, 31), None), ("consumer price index", (8, 30), CPI),
    ("Job openings and labor turnover survey", (10, 0), JOLTS), ("Job openings and labor turnover survey", (8, 30), None),
    ("Job Openings and Labor Turnover Survey", (8, 30), JOLTS), (VETERANOS, (8, 30), None), (VETERANOS, (10, 0), None),
])
def test_a_otra_hora_solo_vale_el_nombre_letra_por_letra(caplog, dia, nombre, hora, titulo):
    t = a_las(dia, *hora)
    texto = ics((nombre, t), ("Producer Price Index", a_las(dia, 8, 30)))
    eventos = em.parse_bls_calendar(texto)
    assert [e[2] for e in eventos if e[2] != "PPI EE.UU."] == ([titulo] if titulo else [])
    ajeno = titulo is None and nombre != VETERANOS
    assert [r.getMessage().split(" nombre")[0] for r in caplog.records] == ["bls_calendar_evento_descartado motivo=otra_hora"] * ajeno
    assert em.falta_en_el_ics(texto, eventos) is None  # lo que no es nuestro no le falta
    # la misma fila en la pagina anual: el mismo juicio, y sigue entera
    pagina = PAGINA.replace("</tbody></table>\n", FILA.format(f"{t:%A, %B %d, %Y}", f"{t:%I:%M %p}", nombre) + "</tbody></table>\n", 1)
    de_pagina, falta = em.parse_bls_pagina(pagina, 2027)
    assert falta is None and len(de_pagina) == 48 + bool(titulo)


def test_el_ics_de_verdad_trae_los_de_los_veteranos_y_no_se_guardan():
    eventos = em.parse_bls_calendar(ICS)
    assert ICS.count("SUMMARY:Employment Situation of Veterans\n") == 2 and len(eventos) == 92
    assert {e[1].astimezone(em.EASTERN).time() for e in eventos if e[2] == NFP} == {em.time(8, 30)}
    assert em.falta_en_el_ics(ICS, eventos) is None



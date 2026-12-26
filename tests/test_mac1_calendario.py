"""MAC-1: el calendario guardaba tres eventos que no ocurrieron y podia perder una reunion de la Fed.

fixtures/fomc_calendario_20261222.html son los encabezados y las celdas de mes y dia de la pagina de la Fed (2021 a 2027) y
fixtures/bls_ics_20261222.ics los eventos de los cuatro nombres, mas los de «Employment Situation of Veterans», del
.ics de BLS; las dos lecturas son del 2026-12-22. El refresco es el de verdad, contra Postgres (Banco).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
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
from app.entradas.insumos import _EVENTOS_SQL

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


# ------------------------------------------------------------------------------------------------- lo que ya paso
FALSAS = [("fomc-20250822", utc(2025, 8, 22, 18), DECISION, FUENTE_FED),
          ("bls-nfp-202503201400", utc(2025, 3, 20, 14), NFP, "BLS calendar"),
          ("bls-nfp-202604281400", utc(2026, 4, 28, 14), NFP, "BLS calendar")]
OTRA = ("fomc-20260820", utc(2026, 8, 20, 18), DECISION, FUENTE_FED)
SIN_PAGINAS = {"_2026": 403, "_2027": 403}


async def pon(banco, *filas) -> None:  # noqa: F811
    """La fila, este o no: el codigo de antes de MAC-1 ya habia escrito la votacion de 2025 al leer la pagina."""
    await banco.conn.executemany(
        "INSERT INTO macro_event(event_key, event_at, title, importance, source, fetched_at) VALUES($1,$2,$3,3,$4,'2026-12-22 12:10:20.503513+00')"
        " ON CONFLICT (event_key, event_at) DO UPDATE SET fetched_at = EXCLUDED.fetched_at",
        filas)


async def estan(banco, *filas) -> list[bool]:  # noqa: F811
    hay = {(f["event_key"], f["event_at"]) for f in await banco.conn.fetch(TODO)}
    return [f[:2] in hay for f in filas]


def retiradas(caplog) -> list[dict]:
    marca = "macro_event_pasada_retirada fila="
    return [json.loads(r.getMessage().removeprefix(marca)) for r in caplog.records if r.getMessage().startswith(marca)]


@pytest.mark.parametrize(("filas", "salen"), [([], 0), (FALSAS[:1], 1), (FALSAS, 3), ([*FALSAS, OTRA], 0)])
async def test_lo_pasado_que_su_fuente_no_trae_sale_hasta_tres(banco, caplog, filas, salen):  # noqa: F811
    await banco.refresca(ics=ICS, fomc=FED, **SIN_PAGINAS)
    limpia = await banco.conn.fetch(TODO)
    await pon(banco, *filas)
    con_ellas = await banco.conn.fetch(TODO)
    for vez in range(2):  # y la misma lectura otra vez
        r = await banco.refresca(ics=ICS, fomc=FED, **SIN_PAGINAS)
        assert [e for e in r["errors"] if e.startswith("macro_event")] == (
            ["macro_event: 4 fechas pasadas no estan en su fuente y el tope es 3, no se retira ninguna"] if len(filas) == 4 else []), vez
        assert await banco.conn.fetch(TODO) == (con_ellas if len(filas) == 4 else limpia)
        assert len(retiradas(caplog)) == salen
    # lo que quedo en el log la vuelve a poner tal como estaba
    await banco.conn.executemany(
        "INSERT INTO macro_event SELECT * FROM json_populate_record(NULL::macro_event, $1::json)", [(json.dumps(f),) for f in retiradas(caplog)])
    assert await banco.conn.fetch(TODO) == con_ellas


async def test_el_tope_de_lo_pasado_no_frena_lo_futuro(banco):  # noqa: F811
    futura = ("fomc-20271208", utc(2027, 12, 8, 19), DECISION, FUENTE_FED)
    await pon(banco, *FALSAS, futura)
    await banco.refresca(ics=ICS, fomc=FED, **SIN_PAGINAS)
    assert await estan(banco, *FALSAS, futura) == [False] * 4  # la futura no cuenta en las tres
    await pon(banco, *FALSAS, OTRA, futura)
    await banco.refresca(ics=ICS, fomc=FED, **SIN_PAGINAS)
    assert await estan(banco, *FALSAS, OTRA, futura) == [True] * 4 + [False]


@pytest.mark.parametrize("trozo", range(1, 21))
async def test_la_pagina_de_la_fed_cortada_en_veinte_sitios_no_retira_nada(banco, caplog, trozo):  # noqa: F811
    futura = ("fomc-20271208", utc(2027, 12, 8, 19), DECISION, FUENTE_FED)
    await banco.refresca(ics=500, fomc=FED, **SIN_PAGINAS)
    await pon(banco, FALSAS[0], OTRA, futura)
    antes = await banco.conn.fetch(TODO)
    r = await banco.refresca(fomc=FED[: len(FED) * trozo // 21])
    assert [e for e in r["errors"] if e.startswith("fomc: incompleta, cortada antes de su final")]
    assert await banco.conn.fetch(TODO) == antes and retiradas(caplog) == []
    await banco.refresca(fomc=FED)  # entera si las retira: lo que las guardaba era el corte
    assert await estan(banco, FALSAS[0], OTRA, futura) == [False] * 3 and len(retiradas(caplog)) == 2


def sin_fila(mes: str, celda: str) -> str:
    fuera = re.sub(rf"<div class=[^\n]*row[^\n]*\n[^\n]*<strong>{mes}</strong></div>\n[^\n]*>{re.escape(celda)}</div></div>\n", "", FED)
    assert len(FED) > len(fuera) > len(FED) - 400
    return fuera


SIN_2024 = re.sub(r"<h4>(?:(?!<h4>).)*2024 FOMC Meetings.*?</h4>", "", FED, flags=re.S)


@pytest.mark.parametrize(("pagina", "dice"), [
    (sin_fila("July", "29-30"), "fomc: incompleta, 7 reuniones de 2025 y son ocho al año"),
    (sin_fila("July", "28-29"), "fomc: incompleta, 7 reuniones de 2026 y son ocho al año"),
    (SIN_2024, "fomc: incompleta, sin 2024"),  # las de 2024 se leerian como de 2025
    (FED.replace(">29-30<", ">TBD<"), "fomc: incompleta, 1 reuniones de 2025 sin fecha legible"),
    (FED.replace("November", "Noviembre"), "fomc: incompleta, 1 reuniones de 2027 sin fecha legible, 1 reuniones de 2024 sin"),
    (500, "fomc: HTTPStatusError"),
], ids=corto)
async def test_una_pagina_de_la_fed_con_huecos_no_retira_nada_pasado(banco, caplog, pagina, dice):  # noqa: F811
    await banco.refresca(ics=ICS, fomc=FED, **SIN_PAGINAS)
    await pon(banco, FALSAS[0], OTRA)
    r = await banco.refresca(fomc=pagina)
    assert [e for e in r["errors"] if e.startswith(dice)], r["errors"]
    assert await estan(banco, FALSAS[0], OTRA) == [True, True] and retiradas(caplog) == []


def sin_mes(mes: str) -> str:
    bloques = ICS.split("BEGIN:VEVENT\n")
    return "BEGIN:VEVENT\n".join(b for b in bloques if f":{mes}" not in b) + ("" if mes != "202612" else "END:VCALENDAR\n")


@pytest.mark.parametrize(("texto", "quedan"), [
    (ICS, [False, False]), (403, [True, True]), (ICS.replace("END:VCALENDAR", ""), [True, True]),
    (sin_mes("202510"), [True, False]),  # a 2025 le falta un mes entero: de 2025 no dice nada, de 2026 si
    (sin_mes("202612"), [False, True]), (sin_mes("202501"), [True, False]),
], ids=corto)
async def test_el_ics_solo_juzga_el_año_que_trae_entero(banco, caplog, texto, quedan):  # noqa: F811
    await pon(banco, *FALSAS[1:])
    await banco.refresca(ics=texto, fomc=500, **SIN_PAGINAS)
    assert await estan(banco, *FALSAS[1:]) == quedan and len(retiradas(caplog)) == quedan.count(False)


async def test_antes_de_la_primera_y_despues_de_la_ultima_de_ese_nombre_no_se_sabe(banco):  # noqa: F811
    primera, ultima = utc(2025, 1, 10, 13, 30), utc(2026, 12, 4, 13, 30)
    paso = timedelta(minutes=1)
    filas = [(f"bls-nfp-{t:%Y%m%d%H%M}", t, NFP, "BLS calendar") for t in (primera - paso, primera + paso, ultima - paso, ultima + paso)]
    await pon(banco, *filas)
    await banco.refresca(ics=ICS, fomc=500, **SIN_PAGINAS)
    assert await estan(banco, *filas) == [True, False, False, True]


async def test_cada_fuente_juzga_solo_lo_suyo(banco):  # noqa: F811
    """La pagina anual de 2026, entera, retira lo que escribio ella; lo del .ics y lo de otra fuente se queda."""
    dia = utc(2026, 8, 19, 14)  # las 10:00 de Nueva York, que no son la hora del CPI (MAC1-R)
    filas = [("a", dia, CPI, "BLS schedule"), ("b", dia, CPI, "BLS calendar"), ("c", dia, CPI, "manual"),
             ("d", utc(2025, 8, 19, 14), CPI, "BLS schedule")]
    await pon(banco, *filas)
    await banco.refresca(_2026=403, fomc=FED)
    assert await estan(banco, *filas) == [True] * 4
    await banco.refresca(_2026=de_otro_anio(2026))
    assert await estan(banco, *filas) == [False, True, True, True]


async def test_lo_que_la_pagina_da_y_el_ics_mueve_sigue_en_su_fuente(banco):  # noqa: F811
    pagina = de_otro_anio(2026)
    clave, dia = next(e[:2] for e in em.parse_bls_pagina(pagina, 2026)[0] if e[2] == CPI and e[1].month == 6)
    await banco.refresca(_2026=pagina)
    await banco.refresca(ics=ics(("Consumer Price Index", dia + timedelta(days=1))))
    assert await estan(banco, (clave, dia), ("", dia + timedelta(days=1))) == [True, False]
    assert await banco.conn.fetchval("SELECT count(*) FROM macro_event WHERE event_at = $1 AND title = $2", dia + timedelta(days=1), CPI) == 1


async def test_el_borde_entre_lo_pasado_y_lo_futuro_es_el_instante(banco, caplog):  # noqa: F811
    paso = timedelta(microseconds=1)
    filas = [(f"fomc-{n}", AHORA + n * paso, DECISION, FUENTE_FED) for n in (-1, 0, 1)]
    await pon(banco, *filas)
    await banco.refresca(ics=500, fomc=FED, **SIN_PAGINAS)
    assert await estan(banco, *filas) == [False] * 3
    assert [f["event_key"] for f in retiradas(caplog)] == ["fomc--1"]  # las otras dos van por LR1-R
    assert sum("fomc_fecha_retirada" in r.getMessage() for r in caplog.records) == 2


@pytest.mark.parametrize(("ahora", "sale_la_de_bls"), [
    (utc(2027, 1, 1, 0), True), (utc(2027, 1, 1, 4, 59, 59), True),  # en Nueva York aun es 2026: se pide su pagina
    (utc(2027, 1, 1, 5), False), (utc(2027, 1, 2, 0), False),  # la de 2026 ya no se pide y de lo suyo nadie dice nada
])
async def test_a_la_vuelta_del_año_en_nueva_york_y_en_utc(banco, ahora, sale_la_de_bls):  # noqa: F811
    banco.reloj(ahora)
    noche = ("fomc-noche", utc(2027, 1, 1, 3), DECISION, FUENTE_FED)  # 22:00 del 31 en Nueva York
    de_bls = ("bls-x", utc(2026, 8, 19, 14), CPI, "BLS schedule")  # y no a las 8:30 (MAC1-R)
    await pon(banco, noche, de_bls, FALSAS[0])
    r = await banco.refresca(ics=500, fomc=FED, _2026=de_otro_anio(2026), _2027=PAGINA)
    assert [e for e in r["errors"] if e.startswith(("fomc", "macro_event"))] == []
    assert await estan(banco, noche, de_bls, FALSAS[0]) == [False, not sale_la_de_bls, False]


async def test_quien_lee_la_tabla_ve_lo_mismo_menos_las_tres(banco):  # noqa: F811
    """El contexto macro (la ruta, el sobre de la IA y A9), el filtro de las entradas y la marca del latido, dia a dia."""
    await banco.refresca(ics=ICS, fomc=FED, _2026=403, _2027=PAGINA)
    await pon(banco, *FALSAS)

    async def ven() -> dict:
        eventos = [dict(f) for f in await banco.conn.fetch(TODO)]
        fuera = {}
        for dia in range(730 + 365):
            t = utc(2025, 1, 1) + timedelta(days=dia)
            ventana = await banco.conn.fetch(_EVENTOS_SQL, t, t + timedelta(days=1), 3)
            contexto = em.build_external_macro_context([], eventos, [], now=t)
            proximo = (contexto["event_risk"]["next_event"] or {}).get("event_at")
            fuera[t] = [tuple(v) for v in ventana], contexto, proximo, await em.con_fin_del_calendario(banco.conn, "x=1,coverage=100", t)
        return fuera

    antes = await ven()
    await banco.refresca()
    assert await estan(banco, *FALSAS) == [False] * 3
    despues = await ven()
    distintos = {t for t in antes if antes[t] != despues[t]}
    ventanas = {v[0] for t in antes for v in antes[t][0] if v not in despues[t][0]}
    assert ventanas == {f[0] for f in FALSAS} and all(set(despues[t][0]) <= set(antes[t][0]) for t in antes)
    assert all(antes[t][3] == despues[t][3] for t in antes)
    # solo cambia un contexto que tenia delante una de las tres
    # LEC-1 (REV2-N5): el total cuenta tambien las que no caben en la lista de seis, y baja justo en las que habia por delante
    total = {t: [x[t][1]["event_risk"].pop("upcoming_total") for x in (antes, despues)] for t in antes}
    assert all(a - b == sum(f[1] >= t for f in FALSAS) for t, (a, b) in total.items())
    distintos = {t for t in distintos if antes[t] != despues[t]}
    assert distintos and all(any(f[1].isoformat() in json.dumps(antes[t][1]) for f in FALSAS) for t in distintos)
    assert all(antes[t][2] == despues[t][2] or antes[t][2] in {f[1].isoformat() for f in FALSAS} for t in antes)

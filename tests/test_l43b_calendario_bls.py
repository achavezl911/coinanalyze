"""L43-B: el calendario de BLS no acaba en diciembre: el año en curso y el siguiente salen tambien de su pagina anual.

fixtures/bls_anual_2027.html es un corte de https://www.bls.gov/schedule/2027/home.htm (leida el 2026-12-22): los doce
meses, las filas de los cuatro nombres, las de los que se les parecen y su final. El refresco se prueba entero, contra Postgres y
con el cliente HTTP de verdad sobre un transporte de mentira que apunta cada peticion.
"""

from __future__ import annotations

import functools
import os
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import httpx
import pytest

from app import external_macro as em
from app.config import get_settings
from app.entradas.insumos import _EVENTOS_SQL

PAGINA = (Path(__file__).parent / "fixtures" / "bls_anual_2027.html").read_text(encoding="utf-8")
NFP, CPI, PPI, JOLTS = "NFP / Empleo EE.UU.", "CPI EE.UU.", "PPI EE.UU.", "JOLTS EE.UU."
AHORA = datetime(2026, 12, 22, 12, tzinfo=UTC)
FILA = ('<tr class="release-list-odd-row">\n<td class="date-cell"><p>{}</p></td>\n<td class="time-cell"><p>{}</p></td>\n'
        '<td class="desc-cell"><p><strong>{}</strong> for December 2026</p></td></tr>\n')
CPI_ENERO = '<td class="date-cell"><p>Wednesday, January 13, 2027</p></td>\n<td class="time-cell"><p>08:30 AM</p></td>\n<td class="desc-cell"><p><strong>Consumer'


def corto(v: object) -> str | None:
    """El id de un caso: una pagina entera no cabe en el nombre de la prueba."""
    return "pagina" if isinstance(v, str) and len(v) > 200 else None


def utc(*a: int) -> datetime:
    return datetime(*a, tzinfo=UTC)


def fechas(eventos, nombre: str) -> list[datetime]:
    return sorted(e[1] for e in eventos if e[2] == nombre)


def mueve_cpi(fecha: str, hora: str = "08:30 AM", pagina: str = PAGINA) -> str:
    assert pagina.count(CPI_ENERO) == 1
    return pagina.replace(CPI_ENERO, CPI_ENERO.replace("Wednesday, January 13, 2027", fecha).replace("08:30 AM", hora))


def de_otro_anio(anio: int) -> str:
    """La misma forma con las fechas de otro año: el dia de la semana se recalcula."""
    def fecha(m: re.Match) -> str:
        d = datetime.strptime(m.group(1), "%B %d, %Y").replace(year=anio)
        return f"<p>{d:%A, %B %d, %Y}</p>"
    cuerpo = re.sub(r"<p>\w+, (\w+ \d+, 2027)</p>", fecha, PAGINA)
    return re.sub(r"(\w+) 2027</h1>", rf"\1 {anio}</h1>", cuerpo)


# La pagina de la Fed leida el 2026-12-22: los dos años que tienen algo por venir, con la forma de sus encabezados y filas.
FOMC_2026 = "January 27-28|March 17-18*|April 28-29|June 16-17*|July 28-29|September 15-16*|October 27-28|December 8-9*"
FOMC_2027 = "January 26-27|March 16-17*|April 27-28|June 8-9*|July 27-28|September 14-15*|October 26-27|November 16-17*"


def pagina_fomc(final: str = "</body>\n</html>", **anios: str) -> str:
    cuerpo = "".join(
        f'<div class="panel-heading"><h4><a id="1">{anio.lstrip("_")} FOMC Meetings</a></h4></div>\n' + "".join(
            f'<div class="row fomc-meeting" ">\n<div class="fomc-meeting__month col-xs-5"><strong>{fila.partition(" ")[0]}</strong></div>\n'
            f'<div class="fomc-meeting__date col-xs-4">{fila.partition(" ")[2]}</div></div>\n' for fila in filas.split("|") if fila)
        for anio, filas in anios.items())
    return f"<html><body>{cuerpo}{final}"


FOMC = pagina_fomc(_2026=FOMC_2026, _2027=FOMC_2027)


def sin_filas(*meses: str, pagina: str = PAGINA) -> str:
    """El mes sigue con su encabezado y su tabla, y sin ninguna fila."""
    for mes in meses:
        pagina, n = re.subn(rf"({mes} 2027</h1>\s*<table[^>]*><tbody>).*?(</tbody>)", r"\1\n\2", pagina, count=1, flags=re.S)
        assert n == 1, mes
    return pagina


def cortada(tras: str, final: bool = False) -> str:
    """La pagina hasta justo despues de `tras`; con `final`, cerrada como si estuviera entera."""
    assert PAGINA.count(tras) == 1, tras
    return PAGINA.partition(tras)[0] + tras + ("</body>\n\n</html>" if final else "")


def ics(*eventos: tuple[str, datetime]) -> str:
    return "BEGIN:VCALENDAR\r\n" + "".join(
        f"BEGIN:VEVENT\r\nDTSTART;TZID=US-Eastern:{t.astimezone(em.EASTERN):%Y%m%dT%H%M%S}\r\nSUMMARY:{n}\r\nEND:VEVENT\r\n"
        for n, t in eventos) + "END:VCALENDAR\r\n"


ICS_2026 = ics(("Consumer Price Index", utc(2026, 12, 10, 13, 30)), ("Producer Price Index", utc(2026, 12, 15, 13, 30)))


# ------------------------------------------------------------------------------------------------ la pagina
def test_la_pagina_guardada_da_los_cuatro_nombres_y_nada_mas():
    eventos, falta = em.parse_bls_pagina(PAGINA, 2027)
    assert falta is None
    assert Counter(e[2] for e in eventos) == {NFP: 12, CPI: 12, PPI: 12, JOLTS: 12}
    assert fechas(eventos, NFP)[0] == utc(2027, 1, 8, 13, 30) and fechas(eventos, CPI)[0] == utc(2027, 1, 13, 13, 30)
    assert fechas(eventos, JOLTS)[0] == utc(2027, 1, 5, 15) and fechas(eventos, PPI)[-1] == utc(2027, 12, 15, 13, 30)
    # estan en la pagina y no son eventos
    assert "Employment Situation of Veterans" in PAGINA and utc(2027, 4, 6, 14) not in {e[1] for e in eventos}
    assert {e[3] for e in eventos} == {3} and {e[4] for e in eventos} == {"BLS schedule"}


@pytest.mark.parametrize("nombre", ["State Job Openings and Labor Turnover", "Employment Situation of Veterans",
                                    "Consumer Price Indexes", "Real Consumer Price Index", "Employment"])
def test_un_nombre_que_se_parece_no_es_el_evento(nombre):
    con = PAGINA.replace("</tbody></table>\n", FILA.format("Tuesday, January 19, 2027", "10:00 AM", nombre) + "</tbody></table>\n", 1)
    assert em.parse_bls_pagina(con, 2027) == em.parse_bls_pagina(PAGINA, 2027)


@pytest.mark.parametrize("nombre", ["Employment Situation", "Consumer Price Index", "Producer Price Index",
                                    "Job Openings and Labor Turnover Survey"])
def test_la_clave_el_nombre_y_la_hora_son_los_del_ics(nombre):
    for evento in em.parse_bls_pagina(PAGINA, 2027)[0]:
        if evento[2] == em.BLS_NOMBRES[nombre.lower()]:
            del_ics, = em.parse_bls_calendar(ics((nombre, evento[1])))
            assert del_ics[:4] == evento[:4] and del_ics[4] == em.FUENTE_BLS


@pytest.mark.parametrize(("dia", "hora_utc"), [
    ("Friday, March 12, 2027", utc(2027, 3, 12, 13, 30)), ("Monday, March 15, 2027", utc(2027, 3, 15, 12, 30)),
    ("Friday, November 05, 2027", utc(2027, 11, 5, 12, 30)), ("Monday, November 08, 2027", utc(2027, 11, 8, 13, 30)),
    # los dos domingos del cambio, a las 8:30 el cambio ya paso
    ("Sunday, March 14, 2027", utc(2027, 3, 14, 12, 30)), ("Sunday, November 07, 2027", utc(2027, 11, 7, 13, 30)),
])
def test_cada_fecha_lleva_su_horario_de_verano(dia, hora_utc):
    pagina = mueve_cpi(dia)
    assert hora_utc in fechas(em.parse_bls_pagina(pagina, 2027)[0], CPI)


@pytest.mark.parametrize(("pagina", "anio"), [
    ("", 2027), ("<title>Sorry, the page you are looking for cannot be found.</title>", 2028), ("Access Denied", 2027),
    (PAGINA, 2028),  # se pide un año que no existe y contestan con la pagina de otro
    (re.sub(r"(\w+) 2027</h1>", r"\1 2031</h1>", PAGINA), 2031),
    (PAGINA.replace("date-cell", "fecha"), 2027),  # otra forma
    (re.sub(r"<p>\d\d:\d\d [AP]M</p>", "<p>&nbsp;</p>", PAGINA), 2027),  # sin horas: no se inventa ninguna
], ids=corto)
def test_sin_ningun_evento_leido_es_un_fallo_y_no_una_lista_vacia(pagina, anio):
    with pytest.raises(em.PaginaBlsNoLeida, match=f"ningun evento de {anio}"):
        em.parse_bls_pagina(pagina, anio)


@pytest.mark.parametrize(("pagina", "falta"), [
    (PAGINA.replace("May 2027</h1>", "</h1>"), "sin may 2027"),
    (mueve_cpi("Wednesday, January 13, 2027", "&nbsp;"), "1 eventos sin dia u hora legibles"),
    (mueve_cpi("Thursday, January 13, 2027"), "1 eventos sin dia u hora legibles"),  # el dia no es ese
    (mueve_cpi("Thursday, January 13, 2028"), "1 eventos sin dia u hora legibles"),  # otro año
    (mueve_cpi("TBD"), "1 eventos sin dia u hora legibles"),
    (PAGINA.replace("<strong>Producer Price Index</strong>", "<strong>Producer Prices</strong>"), f"sin {PPI}"),
    (PAGINA.replace("<p><strong>New Year's Day", "<p><b>New Year's Day"), "filas con otra forma"),
    (sin_filas("May"), "sin eventos en may 2027"),
    (sin_filas("May", "June"), "sin eventos en may 2027, sin eventos en june 2027"),
    (sin_filas("May").replace("May 2027</h1>", "</h1>"), "sin may 2027"),  # ni mes ni filas: se dice una vez
    (PAGINA.replace("</html>", ""), "cortada antes de su final"),
    (cortada("December 2027</h1>"), "sin eventos en december 2027, cortada antes de su final"),
    (cortada("December 2027</h1>", final=True), "sin eventos en december 2027"),
], ids=corto)
def test_una_pagina_a_medias_da_lo_que_se_lee_y_dice_lo_que_le_falta(pagina, falta):
    eventos, dicho = em.parse_bls_pagina(pagina, 2027)
    assert dicho == falta and len(eventos) >= 36


# ------------------------------------------------------------------------------------- el refresco, contra Postgres
class Banco:
    """El refresco de verdad con las respuestas de `web` (ruta -> texto, codigo de error o excepcion)."""

    def __init__(self, conn: asyncpg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
        self.conn, self.mp = conn, monkeypatch
        self.web: dict[str, object] = {"bls.ics": ICS_2026, "2026": de_otro_anio(2026), "2027": PAGINA}
        self.pedidas: list[httpx.Request] = []
        self.mp.setattr(em.httpx, "AsyncClient",
                        functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(self._responde)))
        self.reloj(AHORA)

    def reloj(self, ahora: datetime) -> None:
        class Reloj(datetime):
            @classmethod
            def now(cls, tz=None):
                return ahora.astimezone(tz)
        self.mp.setattr(em, "datetime", Reloj)

    def _responde(self, pet: httpx.Request) -> httpx.Response:
        self.pedidas.append(pet)
        if pet.url.host != "www.bls.gov" and "fomc" not in pet.url.path:
            return httpx.Response(500)
        r = self.web.get("fomc", 500) if "fomc" in pet.url.path else self.web.get(pet.url.path.split("/")[2] if pet.url.path.endswith("home.htm") else pet.url.path.split("/")[-1], 404)
        if isinstance(r, Exception):
            raise r
        return httpx.Response(r) if isinstance(r, int) else httpx.Response(200, text=r)

    def acquire(self):
        banco = self

        class _Adq:
            async def __aenter__(self):
                return banco.conn

            async def __aexit__(self, *_exc):
                return False
        return _Adq()

    async def refresca(self, **web: object) -> dict:
        self.web |= {k.lstrip("_").replace("ics", "bls.ics"): v for k, v in web.items()}
        settings = get_settings().model_copy(update={"EXTERNAL_MACRO_ENABLED": True, "COINGLASS_API_KEY": ""})
        self.pedidas.clear()
        r = await em.refresh_external_macro(self, settings, force=True)
        r["bls"] = [e for e in r["errors"] if e.startswith("bls")]
        return r

    async def filas(self, nombre: str = CPI, desde: datetime = AHORA) -> list[tuple[datetime, str]]:
        return [(f["event_at"], f["source"]) for f in await self.conn.fetch(
            "SELECT event_at, source FROM macro_event WHERE title=$1 AND event_at >= $2 ORDER BY 1", nombre, desde)]


@pytest.fixture
async def banco(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.execute("DELETE FROM macro_event")
        yield Banco(conn, monkeypatch)
    finally:
        await tx.rollback()
        await conn.close()


ENERO = (utc(2027, 1, 13, 13, 30), "BLS schedule")


async def test_el_refresco_lee_una_vez_cada_pagina_y_el_calendario_pasa_de_diciembre(banco):
    r = await banco.refresca()
    assert r["bls"] == [] and r["status"] == "partial"  # aqui solo contesta BLS; las demas fuentes dan 500
    pedidas = Counter(p.url.path for p in banco.pedidas if p.url.host == "www.bls.gov")
    assert pedidas == {"/schedule/news_release/bls.ics": 1, "/schedule/2026/home.htm": 1, "/schedule/2027/home.htm": 1}
    assert {p.headers["user-agent"] for p in banco.pedidas} == {em.USER_AGENT}
    assert (await banco.filas(NFP))[0] == (utc(2027, 1, 8, 13, 30), "BLS schedule")
    assert (await banco.filas())[0] == ENERO and len(await banco.filas()) == 12
    # y lo ven los dos lectores: la ruta (180 dias) y las entradas (su ventana)
    ventana = await banco.conn.fetch(_EVENTOS_SQL, utc(2027, 1, 13, 13), utc(2027, 1, 13, 14), 3)
    assert [v["title"] for v in ventana] == [CPI]


async def test_todas_las_fuentes_bien_es_ok_y_la_pagina_que_no_esta_es_partial(banco, monkeypatch):
    responde = banco._responde

    def todo(pet: httpx.Request) -> httpx.Response:
        if pet.url.host == "www.bls.gov":
            return responde(pet)
        return httpx.Response(200, text="[]" if "llama" in pet.url.host else FOMC if "fomc" in pet.url.path else "DATE,X\n")
    monkeypatch.setattr(em.httpx, "AsyncClient",
                        functools.partial(httpx.AsyncClient.func, transport=httpx.MockTransport(todo)))
    r = await banco.refresca()
    assert (r["status"], r["errors"]) == ("ok", [])
    r = await banco.refresca(_2027=404)
    assert (r["status"], r["errors"]) == ("partial", ["bls_pagina_2027: PaginaBlsNoLeida HTTP 404"])


@pytest.mark.parametrize(("falla", "dice"), [
    (404, "bls_pagina_2027: PaginaBlsNoLeida HTTP 404"), (403, "bls_pagina_2027: PaginaBlsNoLeida HTTP 403"),
    ("Access Denied", "bls_pagina_2027: PaginaBlsNoLeida ningun evento de 2027 en 0 filas"),
    (httpx.ConnectTimeout("t"), "bls_pagina_2027: ConnectTimeout"),
])
async def test_si_la_pagina_falla_lo_guardado_se_queda_y_se_dice_cual(banco, caplog, falla, dice):
    await banco.refresca()
    antes = await banco.conn.fetch("SELECT * FROM macro_event WHERE event_at >= '2027-01-01' ORDER BY 1, 2")
    r = await banco.refresca(_2027=falla)
    assert r["bls"] == [dice] and r["status"] == "partial" and dice in caplog.text
    assert await banco.conn.fetch("SELECT * FROM macro_event WHERE event_at >= '2027-01-01' ORDER BY 1, 2") == antes
    assert sum("/2027/" in p.url.path for p in banco.pedidas) == 1  # sin reintento


@pytest.mark.parametrize(("pagina", "dice"), [
    (sin_filas("May"), "sin eventos en may 2027"),
    (sin_filas("December"), "sin eventos en december 2027"),
    (cortada("December 2027</h1>"), "sin eventos en december 2027, cortada antes de su final"),
    (cortada("<p>Friday, December 03, 2027</p>"), "cortada antes de su final"),
    (PAGINA[:PAGINA.index("Wednesday, December 15, 2027")].rpartition("<tr")[0], "cortada antes de su final"),
    (sin_filas("May", pagina=mueve_cpi("Friday, January 15, 2027")), "sin eventos en may 2027"),
    (sin_filas(*[m.capitalize() for m in list(em.MONTHS)[1:]]), "sin eventos en february 2027"),
], ids=corto)
async def test_una_pagina_a_medias_no_cambia_nada_guardado_y_dice_el_mes(banco, pagina, dice):
    """LR1-R: un mes con su encabezado y sin filas, o la pagina cortada, borraba publicaciones buenas con estado `ok`."""
    todo = "SELECT * FROM macro_event ORDER BY 1, 2"
    await banco.refresca()
    assert len(await banco.conn.fetch(todo)) == 96  # 48 de cada año
    # el reloj de fetched_at no avanza dentro de una transaccion: se atrasa a mano para ver quien lo toca
    await banco.conn.execute("UPDATE macro_event SET fetched_at = '2026-12-01'")
    antes = [f for f in await banco.conn.fetch(todo) if f["event_at"].year == 2027]
    r = await banco.refresca(_2027=pagina)
    assert r["status"] == "partial" and [e.startswith(f"bls_pagina_2027: incompleta, {dice}") for e in r["bls"]] == [True]
    assert [f for f in await banco.conn.fetch(todo) if f["event_at"].year == 2027] == antes and len(antes) == 48
    await banco.refresca(_2027=PAGINA)
    assert len(await banco.conn.fetch(todo)) == 96


async def test_un_año_nuevo_a_medias_no_se_guarda_y_el_calendario_no_dice_que_llega(banco):
    """Con el ultimo evento en diciembre, el hueco de mayo se leeria como «sin eventos» en vez de «sin dato»."""
    r = await banco.refresca(_2027=sin_filas("May"))
    assert r["bls"] == ["bls_pagina_2027: incompleta, sin eventos en may 2027"] and await banco.filas() == []
    filas = [dict(f) for f in await banco.conn.fetch("SELECT * FROM macro_event")]
    riesgo = em.build_external_macro_context([], filas, [], now=utc(2027, 5, 11))["event_risk"]
    assert riesgo["level"] == "sin dato" and "BLS no tiene eventos publicados después del 2026-12-" in riesgo["narrative"]


async def test_repetido_no_duplica_y_el_ics_que_llega_despues_se_queda_con_la_fila(banco):
    await banco.refresca()
    await banco.refresca()
    assert len(await banco.filas()) == 12
    await banco.refresca(ics=ICS_2026 + ics(("Consumer Price Index", ENERO[0])))
    assert (await banco.filas())[0] == (ENERO[0], "BLS calendar") and len(await banco.filas()) == 12
    # sin .ics, la pagina la confirma y la fila sigue siendo del .ics
    r = await banco.refresca(ics=500)
    assert r["bls"] == ["bls: HTTPStatusError"] and (await banco.filas())[0] == (ENERO[0], "BLS calendar")


@pytest.mark.parametrize(("fecha", "hora", "nueva"), [
    ("Friday, January 15, 2027", "08:30 AM", utc(2027, 1, 15, 13, 30)),
    ("Wednesday, January 13, 2027", "10:00 AM", utc(2027, 1, 13, 15)),  # el mismo dia a otra hora
    ("Monday, January 11, 2027", "08:30 AM", utc(2027, 1, 11, 13, 30)),  # hacia atras
    ("Friday, January 29, 2027", "08:30 AM", utc(2027, 1, 29, 13, 30)),  # 16 dias: lo dice la pagina entera, no la distancia
])
async def test_un_evento_movido_no_deja_su_fecha_vieja(banco, caplog, fecha, hora, nueva):
    await banco.refresca()
    assert ENERO in await banco.filas()
    await banco.refresca(_2027=mueve_cpi(fecha, hora))
    filas = await banco.filas()
    assert ENERO not in filas and filas[0] == (nueva, "BLS schedule") and len(filas) == 12
    assert "bls_fecha_retirada evento='CPI EE.UU.' fecha=2027-01-13T13:30:00+00:00" in caplog.text


async def test_dos_publicaciones_de_verdad_cercanas_se_quedan_las_dos(banco):
    """PPI, 14 y 30 de enero de 2026: 16 dias. Las dos estan en la pagina a la vez; una movida, no."""
    dos = PAGINA.replace("</tbody></table>\n", FILA.format("Saturday, January 30, 2027", "08:30 AM", "Producer Price Index")
                         + "</tbody></table>\n", 1)
    await banco.refresca()
    await banco.refresca(_2027=dos)
    assert [f for f, _ in await banco.filas(PPI)][:2] == [utc(2027, 1, 14, 13, 30), utc(2027, 1, 30, 13, 30)]
    await banco.refresca(_2027=dos)
    assert len(await banco.filas(PPI)) == 13


@pytest.mark.parametrize(("pagina", "queda"), [
    (PAGINA.replace("May 2027</h1>", "</h1>"), True),
    (mueve_cpi("TBD"), True),
    (PAGINA.replace("<strong>Consumer Price Index</strong>", "<strong>Consumer Prices</strong>"), True),
    (mueve_cpi("Friday, January 15, 2027"), False),  # entera, y la da otro dia (MAC-2: sin otra fecha se quedaria)
], ids=corto)
async def test_lo_que_falta_solo_se_retira_si_la_pagina_se_leyo_entera(banco, pagina, queda):
    if "May 2027" not in pagina:
        pagina = pagina.replace(CPI_ENERO, CPI_ENERO.replace("Consumer", "Old"))
    await banco.refresca()
    r = await banco.refresca(_2027=pagina)
    assert (ENERO in await banco.filas()) is queda and bool(r["bls"]) is queda


@pytest.mark.parametrize(("dias", "sale"), [(1, True), (15, True), (16, True), (27, True), (29, False)])
async def test_borde_de_la_misma_publicacion_sin_pagina_que_lo_diga(banco, dias, sale):
    """El .ics mueve una fecha y las paginas no contestan. MAC-2: el borde es la publicacion siguiente, a 28 dias, y no una
    cuenta: mas alla podria ser otra y no se borra."""
    enero, vieja, marzo = utc(2027, 1, 12, 13, 30), utc(2027, 2, 2, 13, 30), utc(2027, 3, 2, 13, 30)

    async def lee(febrero: datetime) -> None:
        await banco.refresca(ics=ics(*(("Consumer Price Index", f) for f in (enero, febrero, marzo))), _2026=403, _2027=403)
    await lee(vieja)
    nueva = vieja + timedelta(days=dias)
    await lee(nueva)
    assert [f for f, _ in await banco.filas()] == sorted({enero, nueva, marzo} | ({vieja} if not sale else set()))


async def test_un_ics_con_una_sola_fecha_no_prueba_que_se_moviera(banco):
    """MAC-2: sin nada antes ni despues, el fichero no cubre el sitio de la que falta."""
    vieja, nueva = utc(2027, 2, 2, 13, 30), utc(2027, 2, 3, 13, 30)
    await banco.refresca(ics=ics(("Consumer Price Index", vieja)), _2026=403, _2027=403)
    await banco.refresca(ics=ics(("Consumer Price Index", nueva)))
    assert [f for f, _ in await banco.filas()] == [vieja, nueva]


async def test_la_fecha_del_ics_sustituye_a_la_mas_cercana_de_la_pagina(banco):
    """La pagina da el 13 y el 30 de enero; el .ics, el 18. Es la del 13 movida (5 dias), no la del 30 (12)."""
    banco.reloj(utc(2027, 2, 1))  # ya pasadas: de las que estan por venir valen las dos (MAC-2)
    dos = PAGINA.replace("</tbody></table>\n", FILA.format("Saturday, January 30, 2027", "08:30 AM", "Consumer Price Index")
                         + "</tbody></table>\n", 1)
    await banco.refresca(ics=ICS_2026 + ics(("Consumer Price Index", utc(2027, 1, 18, 13, 30))), _2027=dos)
    assert (await banco.filas())[:2] == [(utc(2027, 1, 18, 13, 30), "BLS calendar"), (utc(2027, 1, 30, 13, 30), "BLS schedule")]


@pytest.mark.parametrize("dias", [1, 14, 15])
async def test_dos_fechas_que_ya_estaban_guardadas_no_son_una_movida(banco, dias):
    """Solo una fecha NUEVA mueve a otra. Las paginas no contestan y el .ics confirma la segunda: la primera se queda."""
    una, otra = utc(2027, 2, 2, 13, 30), utc(2027, 2, 2, 13, 30) + timedelta(days=dias)
    pone = "INSERT INTO macro_event(event_key, event_at, title, importance, source) VALUES($1,$2,$3,3,$4)"
    await banco.conn.execute(pone, f"bls-cpi-{una:%Y%m%d%H%M}", una, CPI, "BLS schedule")
    await banco.conn.execute(pone, f"bls-cpi-{otra:%Y%m%d%H%M}", otra, CPI, "BLS calendar")
    await banco.refresca(ics=ics(("Consumer Price Index", otra)), _2026=403, _2027=403)
    assert await banco.filas() == [(una, "BLS schedule"), (otra, "BLS calendar")]


async def test_si_difieren_valen_las_dos_y_se_dice(banco, caplog):
    await banco.refresca()
    r = await banco.refresca(ics=ICS_2026 + ics(("Consumer Price Index", utc(2027, 1, 14, 13, 30))))
    filas = await banco.filas()
    assert filas[:2] == [ENERO, (utc(2027, 1, 14, 13, 30), "BLS calendar")] and len(filas) == 13 and r["bls"] == []
    assert ("bls_fechas_distintas evento='CPI EE.UU.' ics=2027-01-14T13:30:00+00:00 pagina=2027-01-13T13:30:00+00:00 vale=las_dos"
            in caplog.text)
    # con el .ics caido, su fecha guardada sigue valiendo contra la de la pagina, y la fila no se toca
    leida = utc(2026, 12, 1)
    await banco.conn.execute("UPDATE macro_event SET fetched_at = $1", leida)
    await banco.refresca(ics=500)
    assert await banco.filas() == filas
    # con el nombre: el PPI de ese enero sale el mismo dia a la misma hora
    assert await banco.conn.fetchval("SELECT fetched_at FROM macro_event WHERE event_at = $1 AND title = $2", filas[1][0], CPI) == leida
    assert "_se_queda" not in caplog.text  # y sin leer el .ics no se dice que ya no la da (MAC-2)


async def test_lo_que_no_es_de_bls_no_se_retira(banco):
    pone = "INSERT INTO macro_event(event_key, event_at, title, importance, source) VALUES($1,$2,$3,3,$4)"
    await banco.conn.execute(pone, "pasado", AHORA - timedelta(microseconds=1), CPI, "BLS schedule")
    await banco.conn.execute(pone, "ahora", AHORA, CPI, "BLS schedule")
    await banco.conn.execute(pone, "ajeno", utc(2027, 1, 20), CPI, "Federal Reserve")
    await banco.refresca()
    quedan = {f["event_key"] for f in await banco.conn.fetch("SELECT event_key FROM macro_event")}
    # la pasada sale por MAC-1: su pagina trae entero 2026. La que aun no ha pasado se queda (MAC-2): ninguna nueva ocupa su sitio
    assert {"ajeno", "ahora"} <= quedan and "pasado" not in quedan


@pytest.mark.parametrize(("ahora", "anios"), [
    (utc(2026, 12, 28), {"2026", "2027"}),
    (utc(2027, 1, 1, 4, 59, 59), {"2026", "2027"}),  # en UTC ya es 2027; en Nueva York son las 23:59:59 del 31
    (utc(2027, 1, 1, 5), {"2027", "2028"}),
])
async def test_la_ultima_semana_de_diciembre_vista_desde_utc(banco, ahora, anios):
    banco.reloj(ahora)
    r = await banco.refresca()
    assert {p.url.path.split("/")[2] for p in banco.pedidas if p.url.path.endswith("home.htm")} == anios
    assert (await banco.filas())[0] == ENERO  # enero esta, se pida como año siguiente o como año en curso
    assert r["bls"] == (["bls_pagina_2028: PaginaBlsNoLeida HTTP 404"] if "2028" in anios else [])


async def test_el_contexto_que_se_sirve_solo_gana_eventos(banco, monkeypatch):
    """Diferencial: mismas claves de respuesta, y con la pagina caida lo mismo que sin ella."""
    await banco.refresca(_2026=403, _2027=403)
    guardados = [dict(f) for f in await banco.conn.fetch("SELECT * FROM macro_event")]
    sin = em.build_external_macro_context([], guardados, [], now=AHORA)
    assert sin["event_risk"]["next_event"] is None  # el defecto: despues del 15 de diciembre no hay nada
    await banco.refresca(_2026=de_otro_anio(2026), _2027=PAGINA)
    guardados = [dict(f) for f in await banco.conn.fetch("SELECT * FROM macro_event")]
    con = em.build_external_macro_context([], guardados, [], now=AHORA)
    assert con.keys() == sin.keys() and con["event_risk"].keys() == sin["event_risk"].keys()
    assert con["event_risk"]["next_event"] == {
        "title": JOLTS, "event_at": "2027-01-05T15:00:00+00:00", "hours": 339.0, "importance": 3, "source": "BLS schedule"}
    # `limitations` dice hasta donde llega el calendario de BLS: con la pagina deja de decirlo, y es lo unico que cambia ahi
    assert set(sin["limitations"]) - set(con["limitations"]) == {"Calendario de BLS: su último evento publicado es del 2026-12-15."}
    assert set(con["limitations"]) <= set(sin["limitations"])
    otras = con.keys() - {"event_risk", "limitations"}
    assert {k: con[k] for k in otras} == {k: sin[k] for k in otras}


@pytest.mark.parametrize("celda", ["date-cell", "time-cell", "desc-cell"])
def test_una_fila_con_otra_clase_no_pasa_por_entera(celda):
    """AUD-LR1R N1: con la pagina «entera», el refresco retira lo que ya no lista; esa fila se perderia en silencio."""
    otra = PAGINA.replace(CPI_ENERO, CPI_ENERO.replace(f'class="{celda}"', f'class="{celda} nueva"'))
    assert otra != PAGINA and len(em.parse_bls_pagina(otra, 2027)[0]) == len(em.parse_bls_pagina(PAGINA, 2027)[0]) - 1
    assert em.parse_bls_pagina(otra, 2027)[1] == "filas con otra forma"
    assert em.parse_bls_pagina(PAGINA, 2027)[1] is None

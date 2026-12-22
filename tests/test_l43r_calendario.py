"""L43-R · el calendario macro: nombres enteros, y cada fuente cubre hasta su ultimo evento publicado.

El 2026-12-22 la tabla tenia BLS hasta el 2026-12-15 13:30Z (el fichero aun no trae 2027) y FOMC hasta finales de 2027:
la lectura decia «Sin evento macro de alto impacto dentro de las proximas 72 horas» y la compuerta A9 del auditor, OK.
Ademas «Employment Situation of Veterans» entraba como NFP.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from app import external_macro as M
from app.bot import auditor

BLS, BLS_PAGINA, FED = "BLS calendar", "BLS schedule", "Federal Reserve"  # lo que cada lector escribe en macro_event
FIN_BLS = datetime(2026, 12, 15, 13, 30, tzinfo=UTC)
FOMC_ENERO = datetime(2027, 1, 27, 19, 0, tzinfo=UTC)
AHORA = datetime(2026, 12, 22, 4, 0, tzinfo=UTC)
NADA_EN_72H = "Sin evento macro de alto impacto dentro de las próximas 72 horas."


def ev(cuando: datetime, fuente: str = BLS, titulo: str = "CPI EE.UU.") -> dict:
    return {"event_at": cuando, "title": titulo, "importance": 3, "source": fuente}


def contexto(eventos: list[dict], ahora: datetime = AHORA) -> dict:
    return M.build_external_macro_context([], eventos, [], now=ahora)


def riesgo(eventos: list[dict], ahora: datetime = AHORA) -> dict:
    return contexto(eventos, ahora)["event_risk"]


def a9(eventos: list[dict], ahora: datetime = AHORA) -> tuple[str, str]:
    """La compuerta del auditor sobre el sobre de verdad, no sobre uno escrito a mano."""
    sobre = {"external_macro_context": contexto(eventos, ahora)}
    c = next(x for x in auditor.audita({}, {}, sobre, None, None, ahora).compuertas if x.nombre == "A9")
    return c.severidad, c.razon


# ------------------------------------------------------------------------------------------------- los nombres
def ics(*nombres: str) -> str:
    bloques = "".join(f"BEGIN:VEVENT\nDTSTART;TZID=US-Eastern:202701{i:02d}T083000\nSUMMARY:{n}\nEND:VEVENT\n"
                      for i, n in enumerate(nombres, 5))
    return f"BEGIN:VCALENDAR\n{bloques}END:VCALENDAR\n"


@pytest.mark.parametrize(("nombre", "titulo"), [
    ("Employment Situation", "NFP / Empleo EE.UU."),
    ("Consumer Price Index", "CPI EE.UU."),
    ("Producer Price Index", "PPI EE.UU."),
    ("Job Openings and Labor Turnover Survey", "JOLTS EE.UU."),
    ("EMPLOYMENT SITUATION", "NFP / Empleo EE.UU."),
    ("  Consumer   Price Index ", "CPI EE.UU."),
    ("Employment Situation of Veterans", None),
    ("State Job Openings and Labor Turnover", None),
    ("State Employment and Unemployment (Monthly)", None),
    ("Metropolitan Area Employment and Unemployment (Monthly)", None),
    ("U.S. Import and Export Price Indexes", None),
    ("Real Earnings", None),
    ("", None),
])
def test_cada_nombre_de_bls_entero(nombre, titulo):
    leidos = M.parse_bls_calendar(ics(nombre))
    assert [e[2] for e in leidos] == ([titulo] if titulo else [])


def test_los_veteranos_no_pisan_ni_acompanan_al_nfp():
    leidos = M.parse_bls_calendar(ics("Employment Situation", "Employment Situation of Veterans"))
    assert [(e[0], e[2]) for e in leidos] == [("bls-nfp-202701051330", "NFP / Empleo EE.UU.")]


def test_los_dos_lectores_escriben_las_fuentes_que_la_puerta_conoce():
    fomc = M.parse_fomc_calendar('<h4>2027 FOMC Meetings</h4><div class="fomc-meeting__month">January</div>'
                                 '<div class="fomc-meeting__date">26-27</div>')
    assert {M.parse_bls_calendar(ics("Real Earnings", "Consumer Price Index"))[0][4], fomc[0][4]} == {BLS, FED}
    assert fomc[0][1] == FOMC_ENERO


# ------------------------------------------------------------------------------------------------- hasta donde llega
def test_con_bls_acabado_no_se_dice_que_no_hay_eventos():
    eventos = [ev(FIN_BLS), ev(FOMC_ENERO, FED, "Decisión FOMC")]
    r = riesgo(eventos)
    assert r["level"] == "sin dato"
    assert r["narrative"] == ("Sin dato de calendario: BLS no tiene eventos publicados después del 2026-12-15. No se sabe si hay "
                              "un evento macro de alto impacto en las próximas 72 horas.")
    assert r["next_event"]["title"] == "Decisión FOMC"          # lo que si se sabe se sigue dando
    c = contexto(eventos)
    assert "Calendario de BLS: su último evento publicado es del 2026-12-15." in c["limitations"]
    assert not any("FOMC" in x for x in c["limitations"])
    assert a9(eventos) == (auditor.AVISO, "calendario sin cubrir: sin dato de BLS mas alla de 240 min")


def test_con_las_dos_fuentes_cubriendo_la_ventana_el_texto_es_el_de_siempre():
    eventos = [ev(FIN_BLS), ev(AHORA + timedelta(days=20)), ev(FOMC_ENERO, FED)]
    r = riesgo(eventos)
    assert (r["level"], r["narrative"]) == ("normal", NADA_EN_72H)
    assert not any("Calendario de" in x for x in contexto(eventos)["limitations"])
    assert a9(eventos)[0] == auditor.OK


@pytest.mark.parametrize(("horas", "nivel"), [(71.9, "elevado"), (72, "elevado"), (72.1, "normal"), (24, "alto"), (24.1, "elevado")])
def test_el_borde_de_la_ventana(horas, nivel):
    assert riesgo([ev(AHORA + timedelta(hours=horas)), ev(FOMC_ENERO, FED)])["level"] == nivel


def test_un_calendario_que_acaba_hoy():
    """Antes de su ultimo evento manda el evento, y se dice que detras no hay dato; despues, «sin dato»."""
    ultimo = AHORA + timedelta(hours=9.5)
    eventos = [ev(ultimo), ev(FOMC_ENERO, FED)]
    antes = riesgo(eventos)
    assert antes["level"] == "alto"
    assert antes["narrative"].startswith("CPI EE.UU. en 9.5 h: ")
    assert antes["narrative"].endswith("Sin dato de calendario: BLS no tiene eventos publicados después del 2026-12-22.")
    assert a9(eventos)[0] == auditor.OK                          # las 4 h de A9 si las cubre
    assert a9(eventos, ultimo - timedelta(hours=1))[0] == auditor.AVISO
    luego = ultimo + timedelta(minutes=1)
    assert riesgo(eventos, luego)["level"] == "sin dato" and a9(eventos, luego)[0] == auditor.AVISO


@pytest.mark.parametrize(("fuente", "cubre"), [
    (BLS, True), (BLS_PAGINA, True), (None, False), ("BLS calendar 2027", False), ("ECB calendar", False)])
def test_bls_se_cubre_con_cualquiera_de_sus_dos_lectores_y_con_nadie_mas(fuente, cubre):
    """El .ics acaba el 2026-12-15 y el 2027 puede venir solo de la pagina anual: horizonte, limitaciones y A9."""
    enero = AHORA + timedelta(days=20)
    eventos = [ev(FIN_BLS), ev(FOMC_ENERO, FED)] + ([ev(enero, fuente)] if fuente else [])
    assert riesgo(eventos)["level"] == ("normal" if cubre else "sin dato")
    assert any("Calendario de BLS" in x for x in contexto(eventos)["limitations"]) != cubre
    assert a9(eventos) == ((auditor.OK, "sin eventos de importancia >= 3 en 240 min") if cubre
                           else (auditor.AVISO, "calendario sin cubrir: sin dato de BLS mas alla de 240 min"))


def test_con_los_dos_lectores_de_bls_y_sin_la_fed_falta_una_fuente_de_dos():
    """La cuenta que separa AVISO de NO_EVALUABLE va por fuentes: los dos `source` de BLS son una."""
    enero = AHORA + timedelta(days=20)
    assert a9([ev(enero), ev(enero, BLS_PAGINA)]) == (
        auditor.AVISO, "calendario sin cubrir: sin dato de FOMC mas alla de 240 min")
    assert a9([ev(FIN_BLS), ev(FIN_BLS, BLS_PAGINA)])[0] == auditor.NO_EVALUABLE
    assert a9([ev(enero, "ECB calendar")])[0] == auditor.NO_EVALUABLE


def test_un_calendario_vacio():
    r = riesgo([])
    assert (r["level"], r["next_event"], r["upcoming"]) == ("sin dato", None, [])
    assert r["narrative"].startswith("Sin dato de calendario: BLS no tiene ningún evento guardado; FOMC no tiene ningún evento guardado.")
    assert a9([]) == (auditor.NO_EVALUABLE, "calendario sin cubrir: sin dato de BLS ni de FOMC mas alla de 240 min")


def test_un_calendario_de_dos_anos_no_dice_sin_dato_hasta_que_se_acaba():
    eventos = [ev(datetime(2025, 1, 7, 13, 30, tzinfo=UTC) + timedelta(days=30 * i)) for i in range(24)]
    eventos += [ev(datetime(2025, 1, 29, 19, tzinfo=UTC) + timedelta(days=45 * i), FED) for i in range(30)]
    fin = max(e["event_at"] for e in eventos if e["source"] == BLS)
    dia = datetime(2025, 1, 1, tzinfo=UTC)
    while dia < fin + timedelta(days=10):
        r = riesgo(eventos, dia)
        assert ("no tiene eventos publicados" in r["narrative"]) == (dia > fin - timedelta(hours=72)), dia
        if dia > fin:  # acabado: «sin dato», o el aviso de un FOMC a menos de 72 h. Nunca «normal»
            assert r["level"] == "sin dato" or (r["level"] in ("alto", "elevado") and r["next_event"]["source"] == FED), dia
        else:
            assert r["level"] != "sin dato", dia
        assert len(r["upcoming"]) <= 6
        dia += timedelta(hours=7)


def test_la_lista_ensena_el_proximo_de_cada_fuente():
    """Cuatro indicadores de BLS al mes dejaban al FOMC fuera de los seis primeros: A9 no podia saber que cubre."""
    bls = [ev(AHORA + timedelta(days=5 + i), titulo=f"B{i}") for i in range(8)]
    eventos = [*bls, ev(FOMC_ENERO, FED, "Decisión FOMC")]
    assert [e["title"] for e in riesgo(eventos)["upcoming"]] == ["B0", "B1", "B2", "B3", "B4", "Decisión FOMC"]
    assert a9(eventos)[0] == auditor.OK
    assert [e["title"] for e in riesgo(bls)["upcoming"]] == ["B0", "B1", "B2", "B3", "B4", "B5"]


@pytest.mark.parametrize("sesgo", ["LONG", "SHORT", "NEUTRAL"])
def test_la_alineacion_dice_que_falta_el_calendario(sesgo):
    sin = M.align_with_internal(contexto([ev(FIN_BLS), ev(FOMC_ENERO, FED)]), {"bias": sesgo})["alignment"]
    con = M.align_with_internal(contexto([ev(AHORA + timedelta(days=20)), ev(FOMC_ENERO, FED)]), {"bias": sesgo})["alignment"]
    assert sin["state"] == con["state"]                          # un dato que falta no da direccion
    assert sin["reading"].startswith(con["reading"]) and "Sin dato de calendario: BLS" in sin["reading"]


# ------------------------------------------------------------------------------------------------- la consulta y el latido
DETALLE = "feed=metrics_5m,source_cutoff=2026-12-22T04:00:00+00:00,coverage=2808/2808,missing=0,rows={'oi': 936},rejected=0"


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL no configurada")
    c = await asyncpg.connect(dsn)
    tx = c.transaction()
    await tx.start()
    await c.execute("DELETE FROM macro_event")
    try:
        yield c
    finally:
        await tx.rollback()
        await c.close()


async def _guarda(c, *eventos: dict) -> None:
    for i, e in enumerate(eventos):
        await c.execute("INSERT INTO macro_event(event_key,event_at,title,importance,source) VALUES($1,$2,$3,3,$4)",
                        f"e{i}", e["event_at"], e["title"], e["source"])


async def test_la_consulta_trae_el_ultimo_evento_aunque_ya_haya_pasado(conn):
    ahora = datetime.now(UTC)
    await _guarda(conn, ev(ahora - timedelta(days=7)), ev(ahora + timedelta(days=30), FED))
    r = (await M.external_macro_context(conn))["event_risk"]
    assert r["level"] == "sin dato" and f"después del {ahora - timedelta(days=7):%Y-%m-%d}" in r["narrative"]
    assert [e["source"] for e in r["upcoming"]] == [FED]


@pytest.mark.parametrize(("dias_bls", "texto"), [
    (-7, "fin_cal=BLS,"), (13.9, "fin_cal=BLS,"), (14, ""), (40, ""), (None, "fin_cal=BLS,"),
])
@pytest.mark.parametrize("lector", [BLS, BLS_PAGINA])
async def test_el_latido_dice_que_fuente_se_acaba(conn, dias_bls, texto, lector):
    eventos = [ev(FOMC_ENERO, FED), ev(AHORA + timedelta(days=300), "ECB calendar")]
    if dias_bls is not None:
        eventos += [ev(AHORA + timedelta(days=dias_bls), lector), ev(AHORA - timedelta(days=60))]
    await _guarda(conn, *eventos)
    dicho = await M.con_fin_del_calendario(conn, DETALLE, AHORA)
    assert dicho == DETALLE.replace("coverage=", texto + "coverage=")


@pytest.mark.parametrize(("mide", "marca"), [(482, True), (483, True), (484, False), (500, False)])
async def test_la_marca_mas_larga_cabe_en_el_detalle_real_y_nunca_se_come_el_final(conn, mide, marca):
    """El detalle de produccion mide 482 y acaba en el estado de las liquidaciones; las dos fuentes son 17 caracteres."""
    fin = ",liquidations_history=ok"
    detalle = DETALLE + "x" * (mide - len(DETALLE) - len(fin)) + fin
    assert len(detalle) == mide
    dicho = await M.con_fin_del_calendario(conn, detalle, AHORA)
    assert dicho.endswith(fin) and len(dicho) == mide + 17 * marca
    assert dicho.replace("fin_cal=BLS+FOMC,", "") == detalle and ("fin_cal=" in dicho) == marca


async def test_un_calendario_que_no_se_puede_leer_no_tumba_el_latido():
    class Rota:
        async def fetch(self, *_a):
            raise asyncpg.UndefinedTableError("macro_event")

    assert "fin_cal=ilegible,coverage=" in await M.con_fin_del_calendario(Rota(), DETALLE, AHORA)

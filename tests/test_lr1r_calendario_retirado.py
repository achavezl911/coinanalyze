"""LR1-R, punto 4: una reunion o una publicacion que su fuente retira sale de macro_event.

Se retira una fila futura cuando una lectura entera de SU pagina ya no la trae y esa lectura cubre su fecha; las de BLS, desde
MAC-2, solo si ademas otra fecha nueva ocupa su sitio (tests/test_mac2_futuras.py). Cada pagina por su lado: el .ics, la anual
de BLS y la de la Fed. Una lectura que falla o que viene a medias no retira nada, y queda dicho en el log con su nombre y su
fecha. El refresco es el de verdad, contra Postgres (Banco).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

import httpx
import pytest
from test_l43b_calendario_bls import (  # noqa: F401
    AHORA,
    FILA,
    FOMC,
    FOMC_2026,
    FOMC_2027,
    ICS_2026,
    PAGINA,
    PPI,
    banco,
    corto,
    de_otro_anio,
    ics,
    mueve_cpi,
    pagina_fomc,
    utc,
)

from app import external_macro as em
from app.entradas.insumos import _EVENTOS_SQL

DECISION = "Decisión FOMC"
DICIEMBRE = utc(2027, 12, 8, 19)  # la que produccion guarda desde el 2026-11-12 y la Fed ya no publica
MANTENIMIENTO = "<html><head><title>Site maintenance</title></head><body><h1>We'll be back soon</h1></body></html>"
TODO = "SELECT event_key, event_at, title, importance, source, fetched_at FROM macro_event ORDER BY 1, 2"
PONE = "INSERT INTO macro_event(event_key, event_at, title, importance, source, fetched_at) VALUES($1,$2,$3,3,$4,'2026-11-12')"


async def pon(banco, cuando: datetime, nombre: str = DECISION, fuente: str = "Federal Reserve") -> tuple[str, datetime]:  # noqa: F811
    clave = f"fomc-{cuando:%Y%m%d}" if nombre == DECISION else f"bls-{nombre.split()[0].lower()}-{cuando:%Y%m%d%H%M}"
    await banco.conn.execute(PONE, clave, cuando, nombre, fuente)
    return clave, cuando


async def estan(banco, *filas: tuple[str, datetime]) -> list[bool]:  # noqa: F811
    hay = {(f["event_key"], f["event_at"]) for f in await banco.conn.fetch(TODO)}
    return [fila in hay for fila in filas]


def fomc(errores: list[str]) -> list[str]:
    return [e for e in errores if e.startswith("fomc")]


def retiradas(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "_fecha_retirada" in r.getMessage()]


# ------------------------------------------------------------------------------------------------------- la Fed
def test_la_pagina_de_la_fed_dice_que_años_cubre():
    assert em.anios_enteros_fomc(FOMC, 2026) == ({2026, 2027}, None)
    assert [e[0] for e in em.parse_fomc_calendar(FOMC)][-2:] == ["fomc-20271027", "fomc-20271117"]
    # un año pasado con una reunion a caballo de dos meses (Apr/May 30-1, como en 2024) no estropea la lectura
    con_2024 = FOMC.replace("</body>", "").replace("</html>", "") + pagina_fomc(_2024="January 30-31|Apr/May 30-1")
    assert em.anios_enteros_fomc(con_2024, 2026) == ({2026, 2027}, None)


async def test_la_reunion_que_la_fed_retira_sale_y_queda_dicho(banco, caplog):  # noqa: F811
    vieja, pasada = await pon(banco, DICIEMBRE), await pon(banco, utc(2026, 8, 20, 18))
    r = await banco.refresca(fomc=FOMC)
    assert fomc(r["errors"]) == [] and await estan(banco, vieja, pasada) == [False, False]  # la pasada, por MAC-1
    assert retiradas(caplog) == [
        "fomc_fecha_retirada evento='Decisión FOMC' fecha=2027-12-08T19:00:00+00:00 ahora=ninguna fuente la da"]
    assert len(await banco.filas(DECISION)) == 8  # las de 2027
    # la misma pagina otra vez: ni una fila distinta ni un aviso mas
    antes = await banco.conn.fetch(TODO)
    await banco.refresca(fomc=FOMC)
    assert await banco.conn.fetch(TODO) == antes and len(retiradas(caplog)) == 1


async def test_una_reunion_menos_y_la_que_vuelve(banco, caplog):  # noqa: F811
    await banco.refresca(fomc=FOMC)
    junio = ("fomc-20270609", utc(2027, 6, 9, 18))
    r = await banco.refresca(fomc=pagina_fomc(_2026=FOMC_2026, _2027=FOMC_2027.replace("June 8-9*|", "")))
    assert fomc(r["errors"]) == [] and await estan(banco, junio) == [False] and len(await banco.filas(DECISION)) == 7
    await banco.refresca(fomc=FOMC)
    assert await estan(banco, junio) == [True] and len(await banco.filas(DECISION)) == 8 and len(retiradas(caplog)) == 1


@pytest.mark.parametrize(("pagina", "dice"), [
    (500, ["fomc: HTTPStatusError"]),
    (httpx.ConnectTimeout("t"), ["fomc: ConnectTimeout"]),
    ("", ["fomc: incompleta, cortada antes de su final, sin 2026"]),
    (MANTENIMIENTO, ["fomc: incompleta, sin 2026"]),
    (pagina_fomc(_2026=FOMC_2026), []),  # un año menos: de 2027 no dice nada
    (pagina_fomc(_2027=FOMC_2027.replace("June 8-9*|", "")), ["fomc: incompleta, sin 2026"]),
    (pagina_fomc("", _2026=FOMC_2026, _2027=FOMC_2027), ["fomc: incompleta, cortada antes de su final"]),
    (pagina_fomc(_2026=FOMC_2026, _2027=""), ["fomc: incompleta, un trimestre de 2027 sin reuniones"]),
    (pagina_fomc(_2026=FOMC_2026, _2027=FOMC_2027.partition("|October")[0]), ["fomc: incompleta, un trimestre de 2027 sin reuniones"]),
    (pagina_fomc(_2026=FOMC_2026, _2027=FOMC_2027.replace("June 8-9*", "Jun/Aug 30-1")),
     ["fomc: incompleta, 1 reuniones de 2027 sin fecha legible"]),
    (pagina_fomc(_2026=FOMC_2026, _2027=FOMC_2027.replace("June 8-9*", "June TBD")),
     ["fomc: incompleta, 1 reuniones de 2027 sin fecha legible"]),
    (FOMC.replace('fomc-meeting__date col-xs-4">16-17*</div></div>\n</body>', 'otra">16-17*</div></div>\n</body>'),
     ["fomc: incompleta, 1 reuniones de 2027 sin fecha legible"]),
    (FOMC.replace("<strong>November</strong>", ""), ["fomc: incompleta, 1 reuniones de 2027 sin fecha legible"]),
], ids=corto)
async def test_una_lectura_de_la_fed_que_falla_o_no_cubre_no_retira_nada(banco, caplog, pagina, dice):  # noqa: F811
    await banco.refresca(fomc=FOMC)
    vieja = await pon(banco, DICIEMBRE)
    antes = await banco.conn.fetch(TODO)
    r = await banco.refresca(fomc=pagina)
    assert fomc(r["errors"]) == dice and retiradas(caplog) == []
    assert await banco.conn.fetch(TODO) == antes and await estan(banco, vieja) == [True]


@pytest.mark.parametrize(("en_2027", "del_26"), [("June 8-9*", False), ("June TBD", True)])
async def test_con_un_año_a_medias_la_lectura_no_retira_nada_tampoco_del_otro(banco, en_2027, del_26):  # noqa: F811
    banco.reloj(utc(2026, 11, 20, 12))
    filas = await pon(banco, utc(2026, 12, 16, 19)), await pon(banco, DICIEMBRE)
    r = await banco.refresca(fomc=pagina_fomc(_2026=FOMC_2026, _2027=FOMC_2027.replace("June 8-9*", en_2027)))
    assert bool(fomc(r["errors"])) is del_26 and await estan(banco, *filas) == [del_26, del_26]


async def test_en_la_misma_lectura_una_se_mueve_un_dia_y_otra_pierde_el_nombre(banco, caplog):  # noqa: F811
    await banco.refresca(fomc=FOMC)
    enero, junio = ("bls-cpi-202701131330", utc(2027, 1, 13, 13, 30)), next(
        (f"bls-cpi-{c:%Y%m%d%H%M}", c) for c, _ in await banco.filas() if c.month == 6)
    pagina = mueve_cpi("Thursday, January 14, 2027")
    fila = re.compile(rf"(<p>{junio[1]:%A, %B %d, %Y}</p>.{{0,120}}<strong>)Consumer Price Index", re.S)
    assert len(fila.findall(pagina)) == 1
    sin_junio = fila.sub(r"\1Old Index", pagina)
    r = await banco.refresca(_2027=sin_junio, fomc=pagina_fomc(
        _2026=FOMC_2026, _2027=FOMC_2027.replace("April 27-28", "April 28-29").replace("November 16-17*", "December 7-8*")))
    assert r["bls"] == [] and fomc(r["errors"]) == []
    assert await estan(banco, enero, ("fomc-20270428", utc(2027, 4, 28, 18)), ("fomc-20271117", utc(2027, 11, 17, 19))) == [False] * 3
    assert await estan(banco, junio, ("bls-cpi-202701141330", utc(2027, 1, 14, 13, 30)), ("fomc-20270429", utc(2027, 4, 29, 18)),
                       ("fomc-20271208", DICIEMBRE)) == [True] * 4  # la de junio, por MAC-2: puede ser solo otro nombre
    assert len(await banco.filas()) == 12 and len(await banco.filas(DECISION)) == 8
    ninguna = "ahora=ninguna fuente la da"
    assert sorted(retiradas(caplog)) == sorted([
        "bls_fecha_retirada evento='CPI EE.UU.' fecha=2027-01-13T13:30:00+00:00 ahora=2027-01-14T13:30:00+00:00",
        "fomc_fecha_retirada evento='Decisión FOMC' fecha=2027-04-28T18:00:00+00:00 ahora=2027-04-29T18:00:00+00:00",
        f"fomc_fecha_retirada evento='Decisión FOMC' fecha=2027-11-17T19:00:00+00:00 {ninguna}"])


async def test_lo_pasado_y_lo_futuro_salen_y_lo_ajeno_se_queda(banco):  # noqa: F811
    antes = await pon(banco, AHORA - timedelta(microseconds=1))
    await banco.conn.execute(PONE, "fomc-justo", AHORA, DECISION, "Federal Reserve")
    ajena = await pon(banco, DICIEMBRE, fuente="manual")
    await banco.refresca(fomc=FOMC)
    assert await estan(banco, antes, ("fomc-justo", AHORA), ajena) == [False, False, True]


@pytest.mark.parametrize(("ahora", "corre"), [
    (utc(2027, 1, 1, 4, 59, 59), 2026),  # en UTC ya es 2027; en Nueva York son las 23:59:59 del 31
    (utc(2027, 1, 1, 5), 2027),
])
async def test_el_31_de_diciembre_de_nueva_york_con_el_1_de_enero_en_utc(banco, ahora, corre):  # noqa: F811
    """El año que se le exige a la Fed y el que cubre cada fecha son los de Nueva York."""
    banco.reloj(ahora)
    limite = await pon(banco, utc(2027, 1, 1, 4, 59, 59, 500000))  # aun 2026 en Nueva York
    vieja = await pon(banco, DICIEMBRE)
    solo_26 = pagina_fomc(_2026=FOMC_2026)
    r = await banco.refresca(fomc=solo_26)
    assert fomc(r["errors"]) == ([] if corre == 2026 else ["fomc: incompleta, sin 2027"])
    # a las 05:00Z esa fecha ya paso y se queda; un segundo antes aun es futura, y es del año que la pagina cubre
    assert await estan(banco, limite, vieja) == [corre == 2027, True]
    r = await banco.refresca(fomc=pagina_fomc(_2027=FOMC_2027))
    assert fomc(r["errors"]) == ([] if corre == 2027 else ["fomc: incompleta, sin 2026"])
    assert await estan(banco, vieja) == [corre == 2026]


# -------------------------------------------------------------------------------------------- el .ics, por su lado
CPIS = [utc(2027, 1, 13, 13, 30), utc(2027, 2, 10, 13, 30), utc(2027, 3, 10, 13, 30), utc(2027, 4, 13, 12, 30)]


def ics_cpi(*fechas: datetime, mas: str = "") -> str:
    return ics(*(("Consumer Price Index", f) for f in fechas)).replace("END:VCALENDAR", f"{mas}END:VCALENDAR")


async def solo_ics(banco, texto: object) -> dict:  # noqa: F811
    return await banco.refresca(ics=texto, _2026=403, _2027=403)


async def cpis(banco) -> list[datetime]:  # noqa: F811
    return [f for f, _ in await banco.filas()]


async def test_lo_que_el_ics_mueve_sale_aunque_las_paginas_no_contesten(banco, caplog):  # noqa: F811
    await solo_ics(banco, ics_cpi(*CPIS))
    movido = [CPIS[0], CPIS[1] + timedelta(days=1), *CPIS[2:]]
    r = await solo_ics(banco, ics_cpi(*movido))
    assert not [e for e in r["bls"] if e.startswith("bls:")] and await cpis(banco) == movido
    assert retiradas(caplog) == [
        "bls_fecha_retirada evento='CPI EE.UU.' fecha=2027-02-10T13:30:00+00:00 ahora=2027-02-11T13:30:00+00:00"]
    await solo_ics(banco, ics_cpi(*CPIS))
    assert await cpis(banco) == CPIS and len(retiradas(caplog)) == 2  # vuelve a su dia


@pytest.mark.parametrize(("texto", "dice"), [
    (500, "bls: HTTPStatusError"),
    (MANTENIMIENTO, "bls: incompleto, cortado antes de su final, ningun evento"),
    ("BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", "bls: incompleto, ningun evento"),
    (ics_cpi(CPIS[0], *CPIS[2:]).replace("END:VCALENDAR", ""), "bls: incompleto, cortado antes de su final"),
    (ics_cpi(CPIS[0], *CPIS[2:], mas="BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20270210\r\nSUMMARY:Consumer Price Index\r\nEND:VEVENT\r\n"),
     "bls: incompleto, 1 eventos sin hora legible"),
    (ics_cpi(CPIS[0], *CPIS[2:], mas="BEGIN:VEVENT\r\nDTSTART;TZID=Nada:20270210T083000\r\nSUMMARY:Consumer Price Index\r\nEND:VEVENT\r\n"),
     "bls: incompleto, 1 eventos sin hora legible"),
    (ics_cpi(CPIS[0], *CPIS[2:], mas="BEGIN:VEVENT\r\nSUMMARY:Consumer Price Index\r\nEND:VEVENT\r\n"),
     "bls: incompleto, 1 eventos sin hora legible"),
], ids=corto)
async def test_un_ics_que_falla_o_a_medias_no_retira_nada(banco, caplog, texto, dice):  # noqa: F811
    await solo_ics(banco, ics_cpi(*CPIS))
    antes = await banco.conn.fetch(TODO)
    r = await solo_ics(banco, texto)
    assert r["bls"][0] == dice and await banco.conn.fetch(TODO) == antes and retiradas(caplog) == []


async def test_un_evento_ajeno_ilegible_no_estropea_el_ics(banco):  # noqa: F811
    await solo_ics(banco, ics_cpi(*CPIS))
    r = await solo_ics(banco, ics_cpi(CPIS[0], CPIS[1] + timedelta(days=1), *CPIS[2:],
                                      mas="BEGIN:VEVENT\r\nSUMMARY:Real Earnings\r\nEND:VEVENT\r\n"))
    assert not [e for e in r["bls"] if e.startswith("bls:")] and CPIS[1] not in await cpis(banco)


@pytest.mark.parametrize(("quedan", "sale"), [
    (CPIS[1:], []),  # la primera: el .ics empieza despues y no se sabe si la cubria
    (CPIS[:3], []),  # la ultima: acaba antes
    ([CPIS[0] + timedelta(days=1), *CPIS[1:]], []), ([*CPIS[:3], CPIS[3] - timedelta(days=1)], []),
    ([CPIS[0], CPIS[3]], []),  # entre las dos, y sin otra fecha en su sitio (MAC-2)
    ([CPIS[0], CPIS[1] + timedelta(days=1), CPIS[2] + timedelta(days=1), CPIS[3]], CPIS[1:3]),
])
async def test_el_ics_cubre_entre_su_primera_y_su_ultima_fecha_de_ese_nombre(banco, quedan, sale):  # noqa: F811
    await solo_ics(banco, ics_cpi(*CPIS))
    # otro nombre, antes y despues, no alarga lo que cubre este
    ppi = ics(("Producer Price Index", CPIS[0] - timedelta(days=5)), ("Producer Price Index", CPIS[3] + timedelta(days=5)))
    await solo_ics(banco, ppi + ics_cpi(*quedan))
    assert await cpis(banco) == sorted({*CPIS, *quedan} - set(sale))


async def test_cada_pagina_retira_lo_suyo_y_no_lo_de_la_otra(banco):  # noqa: F811
    """Las cuatro parejas de lecturas: la fila del .ics y la de la pagina anual, las dos movidas un dia, cada una en su fichero."""
    del_ics, de_pagina, un_dia = utc(2027, 2, 25, 13, 30), utc(2027, 3, 25, 12, 30), timedelta(days=1)
    # el .ics trae los PPI de verdad de ese año y la movida suya; la pagina, los mismos y la suya
    ppis = [e[1] for e in em.parse_bls_pagina(PAGINA, 2027)[0] if e[2] == PPI]
    entero = ics(*(("Producer Price Index", t) for t in (*ppis, del_ics + un_dia)))
    cortado = entero.replace("END:VCALENDAR", "")
    con_la_suya = PAGINA.replace("</tbody></table>\n", FILA.format("Friday, March 26, 2027", "08:30 AM", "Producer Price Index")
                                 + "</tbody></table>\n", 1)
    for texto, pagina, quedan in (
        (cortado, 403, [True, True]), (entero, 403, [False, True]), (cortado, con_la_suya, [True, False]), (entero, con_la_suya, [False, False]),
    ):
        await banco.conn.execute("DELETE FROM macro_event")
        filas = await pon(banco, del_ics, PPI, "BLS calendar"), await pon(banco, de_pagina, PPI, "BLS schedule")
        # las publicaciones de verdad ya estan guardadas: ninguna fecha «nueva» puede pasar por la movida de estas dos
        for _, cuando, nombre, _, fuente in em.parse_bls_pagina(PAGINA, 2027)[0]:
            await pon(banco, cuando, nombre, fuente)
        await banco.refresca(ics=texto, _2026=403, _2027=pagina)
        assert await estan(banco, *filas) == quedan, (texto is entero, pagina)


async def test_lo_que_el_ics_deja_y_la_pagina_da_no_se_pierde(banco):  # noqa: F811
    enero = ("bls-cpi-202701131330", CPIS[0])
    antes = utc(2026, 12, 10, 13, 30)
    await banco.refresca(ics=ics_cpi(antes, *CPIS))
    assert (await banco.filas())[0] == (enero[1], "BLS calendar")
    await banco.refresca(ics=ics_cpi(antes, *CPIS[1:]))
    assert (await banco.filas())[0] == (enero[1], "BLS schedule") and len(await banco.filas()) == 13  # MAC-2: con el 10 y el 11 de febrero


async def test_un_ics_cortado_que_mueve_una_fecha_guarda_todas_y_el_entero_retira_la_vieja(banco, caplog):  # noqa: F811
    """MAC-2: la prueba de que se movio la da un fichero leido entero."""
    await solo_ics(banco, ics_cpi(*CPIS))
    movida = CPIS[1] + timedelta(days=1)
    await solo_ics(banco, ics_cpi(CPIS[0], movida).replace("END:VCALENDAR", ""))
    assert await cpis(banco) == [*CPIS[:2], movida, *CPIS[2:]] and retiradas(caplog) == []
    await solo_ics(banco, ics_cpi(CPIS[0], movida, *CPIS[2:]))
    assert await cpis(banco) == [CPIS[0], movida, *CPIS[2:]] and len(retiradas(caplog)) == 1


async def test_la_pagina_de_bls_en_mantenimiento_con_un_200(banco, caplog):  # noqa: F811
    await banco.refresca()
    antes = await banco.conn.fetch(TODO)
    r = await banco.refresca(_2027=MANTENIMIENTO)
    assert r["bls"] == ["bls_pagina_2027: PaginaBlsNoLeida ningun evento de 2027 en 0 filas"] and r["status"] == "partial"
    assert await banco.conn.fetch(TODO) == antes and retiradas(caplog) == []


# ---------------------------------------------------------------------------------------------- quien lo lee
async def test_los_que_leen_la_tabla_dejan_de_ver_la_reunion_retirada(banco):  # noqa: F811
    """La ruta y el sobre (A9 lee de el), el filtro de las entradas y la marca `fin_cal=` del latido."""
    unos_dias_antes, detalle = DICIEMBRE - timedelta(hours=10), "x=1,coverage=100"

    async def ven() -> tuple:
        eventos = [dict(f) for f in await banco.conn.fetch(TODO)]
        riesgo = em.build_external_macro_context([], eventos, [], now=unos_dias_antes)["event_risk"]
        ventana = await banco.conn.fetch(_EVENTOS_SQL, unos_dias_antes, unos_dias_antes + timedelta(days=1), 3)
        return (riesgo["level"], (riesgo["next_event"] or {}).get("title"), [v["title"] for v in ventana],
                await em.con_fin_del_calendario(banco.conn, detalle, utc(2027, 11, 5)))
    await pon(banco, DICIEMBRE)
    await banco.refresca(fomc=500)
    # el CPI y el PPI de diciembre de 2027 estan detras: lo proximo era la reunion que ya no existe
    assert await ven() == ("alto", DECISION, [DECISION], detalle)
    await banco.refresca(fomc=FOMC)
    nivel, _, ventana, marca = await ven()
    assert nivel != "alto" and ventana == [] and marca == "x=1,fin_cal=FOMC,coverage=100"


async def test_con_las_lecturas_enteras_y_nada_retirado_la_tabla_es_la_misma(banco, caplog):  # noqa: F811
    web = {"ics": ICS_2026, "_2026": de_otro_anio(2026), "_2027": PAGINA, "fomc": FOMC}
    await banco.refresca(**web)
    antes = await banco.conn.fetch(TODO)
    r = await banco.refresca(**web)
    assert await banco.conn.fetch(TODO) == antes and retiradas(caplog) == [] and r["events"] == 96 + 16
    assert r["bls"] == [] and fomc(r["errors"]) == []

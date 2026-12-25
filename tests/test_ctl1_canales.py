"""CTL1 · LA FAMILIA: que dice cada check de 140 si UNA de sus preguntas no se contesta, sale a medias o sale vacia.

El barrido: cada K*.sh que pregunta a 140 (o al espejo, o a gh) se corre entero contra la maquina de mentira de
tests/canales_que_fallan.py; se apuntan sus llamadas, y se repite haciendo fallar una cada vez. La regla:
  · con una pregunta sin contestar o contestada a medias, NUNCA verde, y tampoco un rojo que no estaba;
  · con una respuesta vacia tampoco verde, salvo que vacio sea una respuesta (VACIO_ES_RESPUESTA, con su por que).
La lista de checks sale de la carpeta: uno nuevo entra solo. Los que aqui no se barren estan en NO_AQUI con su motivo."""

from __future__ import annotations

import asyncio
import re
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from canales_que_fallan import RAIZ, Maquina, los_que_preguntan
from conftest import _borra, _con_base
from test_compara_rutas import _base, _planta
from test_k20_barrido import ENVOLTORIO, cr, servido

NAVEGADOR = "abre la pagina con un navegador: lo que pide a 140 va despues, y lo mira su control"
NO_AQUI = {
    **dict.fromkeys(("K101", "K102", "K106", "K109", "K111", "K112", "K113", "K114", "K120", "K121", "K123"), NAVEGADOR),
    "K20": "un minuto por pasada: tests/test_k20_barrido.py y test_k20_rutas_release.py ya le cortan el canal",
    "K100": "minutos por pasada; pregunta una sola cosa a 140 y mira su rc (tests/test_ctl1_checks.py)",
    "K108": "125 preguntas y un minuto por pasada; las lleva una sola funcion que da NO MEDIDO (CANAL) con su rc",
    "K110": "36 preguntas de la misma funcion que K108",
    "K119": "un minuto por pasada: los cuatro casos de su brazo de produccion, en tests/test_l76b_k119.py y test_ctl1_checks.py",
    "K104": "40 preguntas de una funcion: el corte de cada clase, en tests/test_l76b_k104.py",
    "K136": "pide a las bolsas: aqui no hay red",
    "K137": "pide a las bolsas: aqui no hay red",
    "K94": "le da a cada canal una consulta que tiene que fallar: que falle es su verde",
    "K97": "es el check que hace esto mismo con la primera pregunta de los demas",
}
# (check, trozo de la pregunta) -> por que una fuente OPCIONAL que falla no quita el veredicto, y lo dice en su linea
OPCIONAL: dict[tuple[str, str], str] = {
    ("K02", "SELECT DISTINCT feed FROM data_gap"): "juzga el codigo del arbol; la base solo afina el reparto, y su linea dice que no respondio",
    ("K103", "SET statement_timeout"): "si el lote falla se repite cada FK por su cuenta: lo que da verde es la segunda respuesta, entera",
}
VACIO_ES_RESPUESTA: dict[tuple[str, str], str] = {
    ("K07", "/artifacts"): "un main que ejecuto sus pruebas no deja la marca de haberlas omitido",
    ("K07", "saltadas-permitidas.tsv"): "una lista vacia es que no se permite ningun salto, y la CI del banco no tiene ninguno",
}


def _corto(check: str) -> str:
    return check.split("-")[0]


@contextmanager
def maquina(tmp):
    origen, nombre = _base("ctl1_canales", _planta)
    (tmp / "k20_servidor.py").write_text(ENVOLTORIO, encoding="utf-8")
    dsn = _con_base(origen, nombre)
    try:
        with servido(RAIZ, "k20_servidor:app", {**cr._entorno(dsn), "PYTHONPATH": f"{tmp}:{RAIZ}"}, tmp) as (url, _):
            yield Maquina(tmp / "m", dsn, url)
    finally:
        asyncio.run(_borra(origen, nombre))


@pytest.fixture(scope="module")
def m(tmp_path_factory):
    with maquina(tmp_path_factory.mktemp("canales")) as x:
        yield x


def _exento(lista, check, pregunta):
    return any(c == _corto(check) and trozo in pregunta for c, trozo in lista)


@pytest.mark.parametrize("check", [c for c in los_que_preguntan() if _corto(c) not in NO_AQUI])
def test_una_pregunta_sin_contestar_no_es_verde(m, check):
    sano, dice, llamadas = m.corre(check)
    assert sano in (0, 1, 2), (sano, dice[-600:])
    vistas, malas = set(), []
    for k, pregunta in enumerate(llamadas, 1):
        clase = re.sub(r"\d+", "9", pregunta)[:90]
        if clase in vistas or len(vistas) >= 12:  # la misma pregunta con otro numero u otra moneda
            continue
        vistas.add(clase)
        for modo in ("error", "media", "nada"):
            rc, sale, _ = m.corre(check, k, modo)
            if modo != "nada":
                mal = not _exento(OPCIONAL, check, pregunta) and (rc == 0 or rc == 1 and sano != 1)
            else:
                mal = rc == 0 and not _exento(OPCIONAL, check, pregunta) and not _exento(VACIO_ES_RESPUESTA, check, pregunta)
            if mal:
                malas.append(f"{modo} en la {k} ({pregunta[:110]}): rc {sano} -> {rc} · {' '.join(sale.split())[:160]}")
    assert not malas, "\n".join(malas)


def test_las_listas_solo_nombran_checks_que_existen_y_dicen_por_que():
    hay = {_corto(c) for c in los_que_preguntan()}
    assert set(NO_AQUI) <= hay | {_corto(f.name) for f in (RAIZ / "harness/checks").glob("K*.sh")}
    assert {c for c, _ in {**OPCIONAL, **VACIO_ES_RESPUESTA}} <= hay
    assert all(len(x) > 15 for x in (*NO_AQUI.values(), *OPCIONAL.values(), *VACIO_ES_RESPUESTA.values()))


def test_control_el_banco_corta_la_llamada_que_se_le_dice(m):
    """K09 hace dos: con la primera cortada no hay units; con la segunda, no hay respaldo; sana, verde."""
    k09 = "K09-systemd.sh"
    rc, sale, llamadas = m.corre(k09)
    assert rc == 0 and len(llamadas) == 2 and llamadas[1].startswith("prod systemctl show coinalyze-backup"), (rc, sale, llamadas)
    assert [m.corre(k09, k, "error")[0] for k in (1, 2, 3)] == [2, 2, 0]  # la tercera no existe: nada cambia
    assert datetime.now(UTC) > m.ahora

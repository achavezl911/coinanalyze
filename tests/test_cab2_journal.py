"""CAB-2 (CER1-N12) · puerta72 contesta con el journal que haya si lo que falta no decide nada, y dice desde cuando sabe; y coin-op
journal-instala pone el tope de 140, con su vuelta atras."""
from __future__ import annotations

from pathlib import Path

import pytest
from puerta72_banco import A, B, ciclo, linea
from test_coin_op import DEPLOY, m  # noqa: F401 -- la fixture
from test_puerta72 import AHORA, _apartado, banco, corre, p72, solo_falla, texto, v  # noqa: F401 -- fixtures

DIA, S = 86_400, "systemd[1]"


def _sube(t: float, u: str = "coinalyze-derivados") -> list:
    return [(t, linea(t, S, f"Started {u}.service - x."))]


def _vuelve_la_maquina(t: float) -> list:
    """Un corte de luz: nadie dice que parara nada. Arrancan todas menos la de la prueba, que lo primero que tiene es eso."""
    return [(t - 1, "-- Boot 0a1b2c3d4e5f60718293a4b5c6d7e8f9 --\n"), (t, linea(t, S, "Starting coinalyze-api.service - x."))]


# lo viejo que un journal de 20 dias ya no tiene (hace 25), lo que hay, y si lo viejo decide
CASOS = {
    "sin_nada": ([], [], False),
    "arranco_hace_mucho": (_sube(A - 25 * DIA), [], False),
    "cayo_y_volvio_hace_mucho": (ciclo(A - 25 * DIA, "coinalyze-libro", solo=True), [], False),
    "parada_hace_mucho_y_arrancada_en_la_ventana": (ciclo(A - 25 * DIA, "coinalyze-libro")[:3], _sube(A + 6000, "coinalyze-libro"), False),
    "reinicio_ordenado_en_la_ventana": (_sube(A - 25 * DIA, "coinalyze-libro"), ciclo(A + 6000, "coinalyze-libro"), False),
    "ordenado_a_caballo_del_borde": (_sube(A - 25 * DIA, "coinalyze-libro"), ciclo(A - 4, "coinalyze-libro"), False),
    "cayo_en_la_ventana": (_sube(A - 25 * DIA, "coinalyze-libro"), ciclo(A + 6000, "coinalyze-libro", solo=True), False),
    "la_maquina_se_apago_despues": ([x for u in p72.UNIDADES for x in _sube(A - 25 * DIA, u)], _vuelve_la_maquina(B + 30), True),
}


@pytest.mark.parametrize("caso", CASOS)
def test_con_20_dias_de_journal_dice_lo_mismo_o_que_no_se_puede(corre, banco, caso):  # noqa: F811
    viejas, nuevas, decide = CASOS[caso]
    siempre = [(A - 20 * DIA, linea(A - 20 * DIA, S, "coinalyze-api.service: Consumed 3min CPU time."))]
    respuestas = []
    for lineas in (viejas + siempre + nuevas, siempre + nuevas):
        banco.unidades = sorted(lineas)
        respuestas.append(corre()[1])
    entero, corto = respuestas
    if decide:
        assert v(entero)[4] == "si" and v(corto)[4] == "no se puede contestar"
        peor = corto["condiciones"][3]["peor"]
        assert "la máquina se apagó después" in peor and "solo sabe desde" in peor
    else:
        assert v(corto) == v(entero) and corto["condiciones"][3]["datos"]["ordenados"] == entero["condiciones"][3]["datos"]["ordenados"]
        assert v(corto)[4] in ("si", "no")
    assert corto["condiciones"][3]["datos"]["sabe_desde"] == A - 20 * DIA


@pytest.mark.parametrize(("hace", "contesta"), [(20 * DIA, True), (5 * DIA, True), (p72.ORDEN_S + 1, True), (p72.ORDEN_S, False), (60, False)])
def test_un_fichero_perdido_solo_calla_lo_que_hacia_falta(corre, banco, texto, hace, contesta):  # noqa: F811
    """Antes, uno perdido en los 35 dias de antes de la ventana dejaba la puerta sin contestar."""
    banco.cambia["unidades"] = lambda t: t + _apartado(A - hace) + "\n"
    banco.unidades = ciclo(A - 30 * DIA, "coinalyze-libro")
    rc, d = corre()
    if contesta:
        solo_falla(d, 0)
        assert d["condiciones"][3]["datos"]["sabe_desde"] == pytest.approx(A - hace, abs=1)
        assert any("De las unidades, el journal sabe desde el " in ln for ln in texto("--detalle")[1])
    else:
        assert rc == 2 and v(d)[4] == "no se puede contestar" and set(v(d).values()) == {"si", "no se puede contestar"}


def test_perdido_lo_viejo_y_con_la_maquina_apagada_despues_no_es_un_si(corre, banco):  # noqa: F811
    banco.cambia["unidades"] = lambda t: t + _apartado(A - 5 * DIA) + "\n"
    banco.unidades = _vuelve_la_maquina(B + 30)
    assert v(corre()[1])[4] == "no se puede contestar" and AHORA > B


# ------------------------------------------------------------------------------------------------ coin-op journal-instala
NUEVO = (DEPLOY / "journald/60-coinalyze.conf").read_bytes()
LIBRES = 20 * 1024**3


@pytest.fixture
def j(m):  # noqa: F811
    """La raiz de mentira de coin-op con el fichero en su release y un df que dice lo que se le mande."""
    (m.release / "journald").mkdir()
    (m.release / "journald/60-coinalyze.conf").write_bytes(NUEVO)
    m.vivo = m.raiz / "etc/systemd/journald.conf.d/60-coinalyze.conf"
    m.copias = m.raiz / "var/lib/coin-op-journal"

    def libres(n: str) -> None:
        (m.bin / "df").write_text(f"#!/bin/sh\necho Avail\necho '{n}'\n")
        (m.bin / "df").chmod(0o755)
    m.libres = libres
    libres(str(LIBRES))
    return m


def _reinicios(j) -> int:
    return sum(x == "systemctl restart systemd-journald" for x in j.llamadas)


@pytest.mark.parametrize("habia", [None, b"[Journal]\nSystemMaxUse=500M\n"])
def test_se_instala_dos_veces_y_se_deshace(j, habia):
    if habia:
        j.vivo.parent.mkdir(parents=True)
        j.vivo.write_bytes(habia)
    def esta():
        return j.vivo.read_bytes() if j.vivo.exists() else None
    assert "+SystemMaxUse=3G" in j.llama("journal-instala") and esta() == habia and not j.copias.exists() and _reinicios(j) == 0
    assert "hecho: 3 GB y 60 días" in j.llama("journal-instala", "--escribe") and esta() == NUEVO and _reinicios(j) == 1
    assert j.vivo.stat().st_mode & 0o777 == 0o644
    assert "nada que cambiar" in j.llama("journal-instala", "--escribe") and _reinicios(j) == 0
    j.llama("journal-instala", "--deshace")
    assert esta() == NUEVO and _reinicios(j) == 0
    assert "como estaba antes" in j.llama("journal-instala", "--deshace", "--escribe") and esta() == habia and _reinicios(j) == 1
    assert list(j.vivo.parent.iterdir()) == ([j.vivo] if habia else [])
    assert "no hay nada que deshacer" in j.llama("journal-instala", "--deshace", rc=2)


@pytest.mark.parametrize(("libres", "rc"), [(str(LIBRES), 0), (str(LIBRES - 1), 2), ("", 2)])
def test_con_menos_de_20_gb_libres_se_niega(j, libres, rc):
    j.libres(libres)
    j.llama("journal-instala", "--escribe", rc=rc)
    assert j.vivo.exists() is (rc == 0)


@pytest.mark.parametrize("habia", [None, b"[Journal]\n"])
def test_si_journald_no_vuelve_queda_como_estaba(j, habia):
    if habia:
        j.vivo.parent.mkdir(parents=True)
        j.vivo.write_bytes(habia)
    (j.bin / "systemctl").write_text('#!/bin/sh\n[ "$1" != is-active ] || exit 3\n')
    assert "se ha dejado como estaba" in j.llama("journal-instala", "--escribe", rc=1)
    assert (j.vivo.read_bytes() if j.vivo.exists() else None) == habia


def test_el_despliegue_no_lo_pone_y_el_fichero_dice_lo_pedido():
    assert "journald" not in (DEPLOY / "unidades.txt").read_text(encoding="utf-8")
    assert {"SystemMaxUse=3G", "MaxRetentionSec=60day"} < set(NUEVO.decode().splitlines()) and isinstance(DEPLOY, Path)


def test_la_que_pararon_en_el_fichero_perdido_no_sale_corriendo(corre, banco):  # noqa: F811
    """AUD-CAB2: arranco hace 30 dias, la pararon hace 7 y no volvio hasta que la maquina se apago y arranco, ya despues de la ventana. Con el
    fichero de su parada perdido, su «Started» de antes no prueba nada."""
    todas = [x for u in p72.UNIDADES for x in _sube(A - 30 * DIA, u)] + _vuelve_la_maquina(B + 30) + [
        (B + 31 + i, linea(B + 31 + i, S, f"Started {u}.service - x.")) for i, u in enumerate(p72.UNIDADES)]
    banco.unidades = sorted(todas + ciclo(A - 7 * DIA, "coinalyze-libro")[:3])
    assert v(corre()[1])[4] == "no"
    banco.unidades = sorted(todas)
    assert v(corre()[1])[4] == "si"                                         # control: sin esa parada, corria
    banco.cambia["unidades"] = lambda t: t + _apartado(A - 5 * DIA) + "\n"
    assert v(corre()[1])[4] == "no se puede contestar"

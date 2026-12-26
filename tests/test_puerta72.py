"""puerta72 (LG2): las nueve condiciones, una a una (falla sola, en el tope justo y una unidad por encima), de quien es cada
hueco con los ejemplos reales de MED-5, y lo que no se puede contestar. El banco, en tests/puerta72_banco.py."""

import dataclasses
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from datetime import date
from fractions import Fraction
from pathlib import Path

import httpx
import pytest

from tests.puerta72_banco import (
    AHORA,
    CONTROLES,
    GUION,
    NADA,
    SCALP,
    SIN_VELA,
    TODAS,
    TRIM,
    A,
    B,
    Banco,
    _h,
    app,
    ciclo,
    ep,
    linea,
    p72,
    sql,
)
from tests.test_l25_prod import prod  # noqa: F401 - el banco de harness/bin/prod con un ssh de mentira

ROOT = Path(__file__).resolve().parents[1]
DIA = 86400
VACIO = "un lado vacio"
BOOT = "-- Boot 0a1b2c3d4e5f60718293a4b5c6d7e8f9 --\n"


@pytest.fixture
def banco(tmp_path, monkeypatch):
    b = Banco(tmp_path)
    for k, v in b.entorno().items():
        monkeypatch.setenv(k, v)
    return b


@pytest.fixture
def corre(banco, capsys):
    def _corre(*extra: str) -> tuple[int, dict]:
        banco.escribe()
        rc = p72.main(banco.args("--json", *extra), AHORA)
        d = json.loads(capsys.readouterr().out)
        assert rc == {"si": 0, "no": 1, "no se puede contestar": 2}[d["veredicto"]]
        return rc, d
    return _corre


@pytest.fixture
def texto(banco, capsys):
    def _texto(*extra: str) -> tuple[int, list[str]]:
        banco.escribe()
        rc = p72.main(banco.args(*extra), AHORA)
        return rc, capsys.readouterr().out.splitlines()
    return _texto


def v(d: dict) -> dict[int, str]:
    return {c["n"]: c["veredicto"] for c in d["condiciones"]}


def cuando(b: Banco, capsys, ahora: float, *, sin_hasta: bool = False) -> dict:
    """Lo que contesta si se pregunta en `ahora`, con --hasta o con el mandato pelado."""
    b.escribe()
    p72.main(["--json", *b.args()[2 if sin_hasta else 0:]], ahora)
    return json.loads(capsys.readouterr().out)


def solo_falla(d: dict, n: int, con: str = "no") -> None:
    assert v(d) == {i: con if i == n else "si" for i in range(1, 10)}, d["sin_leer"]


def stuck(b: Banco, t: int, *segundos: int, venue="coinbase_spot", activo="ETH") -> None:
    """Un libro invalido con la conexion viva (nuestro): lo que falta en minutos seguidos."""
    for i, s in enumerate(segundos):
        b.falta("libro", venue, activo, t + 60 * i, s, "disconnect" if i else "source_failure", VACIO)


# ---------------------------------------------------------------- la puerta entera
def test_nueve_condiciones_bien_es_si_y_rc_0(corre, banco):
    rc, d = corre()
    assert rc == 0 and v(d) == dict.fromkeys(range(1, 10), "si") and d["sin_leer"] == []


def test_las_tres_lineas(texto, banco):
    rc, out = texto()
    assert rc == 0 and out == [
        "PUERTA 72 h: SÍ (9 de 9). Desde el 25-12 10:00 hasta el 28-12 10:00 (CDMX).",
        "Nuestro: hueco mayor 0 s (tope 180) · peor día 0 % de segundos (0.5), 0 % de volumen y 0 % de cinta (1). "
        "No falla nada.",
        "Ajeno, aparte: venues 0 %, línea 0 s, proveedor 0 datos sin enviar. Sin tarea: ningún control rojo."]
    stuck(banco, A + 6000, 60, 24)
    banco.fuera = [(B - 8 * DIA, "OK", "subida"), (B - 3600, "SIN JUZGAR", "destino no responde (TimeoutError)")]
    banco.noches["2026-12-27"].append(("K99-x", "ROJO"))
    rc, out = texto()
    assert rc == 1 and out[0].startswith("PUERTA 72 h: NO (7 de 9).") and len(out) == 5
    assert out[1] == "Nuestro: hueco mayor 84 s (tope 180) · peor día 0 % de segundos (0.5), 0 % de volumen y 0 % de cinta (1)."
    assert out[2].endswith("Sin tarea: K99-x.")
    assert out[3:] == ["8. Edad de la copia fuera del nodo: 8 días (tope 4 días) · última pasada 28-12 09:00: SIN JUZGAR, destino no "
                       "responde (TimeoutError)", "9. Controles rojos sin su tarea: 1 (tope 0) · K99-x"]


def _todo_mal(banco: Banco, servicios: int = 0, rojos: int = 0) -> None:
    """Fallan 1, 2, 3, 5, 6, 7 y 8; 4 con `servicios` arranques solos y 9 con `rojos` controles."""
    for t in (A + 7200, A + 60_000):
        for i in range(60):
            for venue, activo in TODAS:
                banco.falta("libro", venue, activo, t + 60 * i, None, "collector_outage")
    for i in range(servicios):
        banco.unidades += ciclo(A + 9000 + 60 * i, p72.UNIDADES[i % 11], solo=True)
    _serie(banco, 100, 200, SCALP)
    banco.tamano = [{**f, "perdida": True} for f in banco.tamano]
    banco.copias = banco.copias[-1:]
    banco.fuera = [(B - 8 * DIA, "OK", "subida"), (B - 3600, "SIN JUZGAR", "destino no responde (TimeoutError) " + "x" * 200)]
    banco.noches["2026-12-27"] += [(f"K{n}-un-control-cualquiera-de-los-largos-que-hay", "ROJO") for n in range(100, 100 + rojos)]


@pytest.mark.parametrize("servicios,rojos,lineas,resto", [(0, 0, 12, 9 - 5), (1, 1, 12, 9 - 3), (22, 100, 12, 9 + 22 + 100 - 3)])
def test_f4_lo_que_falla_uno_por_linea_con_su_numero_y_su_cifra(texto, banco, servicios, rojos, lineas, resto):
    """Siempre salen todas las condiciones que fallan; doce lineas como mucho, y lo que no cabe se cuenta."""
    _todo_mal(banco, servicios, rojos)
    _, out = texto()
    falla = out[3:]
    malas = [1, 2, 3, *[4] * bool(servicios), 5, 6, 7, 8, *[9] * bool(rojos)]
    assert [int(ln[0]) for ln in falla if ln[0] != " "] == malas and out[0].startswith(f"PUERTA 72 h: NO ({9 - len(malas)} de 9).")
    assert len(falla) == lineas + 1 and falla[-1] == f"   y {resto} más"
    assert "1. Hueco nuestro más largo: 60 min (tope 180 s) · libro, 27 venue-activos, 25-12 12:00, servicio parado o arrancando" in falla
    assert "6. Trabajo de la noche sin hacer o perdido: 9 (tope 0)" in falla and "   6 · BTC 25-12 perdido (tamaños)" in falla
    assert "7. Copias diarias de 140: 1 de 3 (tope 3) · sin copia: 26-12, 27-12" in falla
    assert max(map(len, texto("--detalle")[1])) <= 160 and max(map(len, out)) <= 160


@pytest.mark.parametrize("rojos,sale", [(11, None), (12, "   y 1 más")])
def test_f4_doce_lineas_justas_y_una_mas(texto, banco, rojos, sale):
    banco.noches["2026-12-27"] += [(f"K{n}-x", "ROJO") for n in range(100, 100 + rojos)]
    falla = texto()[1][3:]
    assert falla[:2] == [f"9. Controles rojos sin su tarea: {rojos} (tope 0)", "   9 · K100-x"]
    assert len(falla) == 12 + bool(sale) and (falla[-1] == sale or falla[-1] == "   9 · K110-x")


def test_f4_el_que_no_volvio_sale_antes_que_los_que_volvieron(texto, banco):
    for i in range(20):
        banco.unidades += ciclo(A + 9000 + 60 * i, "coinalyze-ws", solo=True)
    banco.activas["coinalyze-derivados"] = "failed"
    falla = texto("--detalle")[1][3:]
    assert falla[:2] == ["4. Servicios que arrancaron solos: 21 (tope 0)", "   4 · coinalyze-derivados 28-12 10:15, systemd dice ahora failed"]
    assert falla[12] == "   y 10 más"


def test_f4_lo_que_no_se_puede_contestar_va_detras_y_con_su_motivo(texto, banco):
    (banco.d / "copia.rc").write_text("6")
    banco.noches["2026-12-27"].append(("K99-x", "ROJO"))
    falla = texto()[1][3:]
    assert falla[0] == "9. Controles rojos sin su tarea: 1 (tope 0) · K99-x"
    assert falla[1].startswith("7. Copias diarias de 140: no se puede contestar · ") and len(falla) == 2


@pytest.mark.parametrize("n", [159, 160, 161, 400])
def test_f4_el_ancho_justo_y_uno_mas(n):
    ln = "ab " * 200
    [*antes, ultima] = p72.ajusta([ln[:n - 1] + "z"])
    assert (antes == []) == (n <= 160) and all(len(x) <= 160 for x in antes) and len(ultima) <= 160
    assert "".join("".join([*antes, ultima]).split()) == "".join((ln[:n - 1] + "z").split())
    assert all(len(x) <= 160 for x in p72.ajusta(["x" * n]))


def test_se_corre_como_guion_y_su_salida_es_la_misma(banco, texto):
    _, dentro = texto("--detalle")
    r = subprocess.run([sys.executable, "-I", str(GUION), *banco.args("--detalle")], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, **banco.entorno()))
    if time.time() < B + 600:  # antes de esa fecha el fin de la ventana aun no ha pasado: mal uso, y lo dice
        assert r.returncode == 2 and "--hasta" in r.stderr
    else:
        assert r.returncode == 0 and r.stdout.splitlines() == dentro


def test_el_detalle_y_el_json_dicen_lo_mismo(banco, texto, corre):
    stuck(banco, A + 6000, 60, 60, 60, 60)
    _, out = texto("--detalle")
    out = out[out.index(""):]  # el detalle, detras de lo que sale siempre (que ya nombra lo que falla)
    _, d = corre()
    for c in d["condiciones"]:
        [ln] = [x for x in out if x.startswith(f"{c['n']}. ")]
        assert c["nombre"] in ln and c["cifra"] in ln and c["tope"] in ln and c["peor"] in ln
    assert "  25-12 11:40  240 s  libro  coinbase_spot ETH  libro invalido con su conexion viva" in out
    assert d["huecos_nuestros"] == [{"feed": "libro", "desde": "2026-12-25T17:40:00Z", "segundos": 240,
                                     "series": ["coinbase_spot ETH"], "causa": "libro invalido con su conexion viva"}]


def test_los_tres_numeros_en_un_sitio_con_unidad_y_razon_y_aprobados(texto, corre, monkeypatch):
    """Lo que el dueno aprobo el 2026-12-22 son ESTOS tres valores: si cambia uno, esto falla hasta que APROBADOS vuelva a
    False o el apruebe el nuevo. Aprobados, nada dice que esten pendientes; sin aprobar, lo dicen el detalle y el json."""
    assert {k: (t.valor, t.unidad) for k, t in p72.TOPES.items()} == {
        "hueco": (180, "s"), "segundos": (Fraction(1, 2), "%"), "volumen": (1, "%")} and all(t.razon for t in p72.TOPES.values())
    assert p72.APROBADOS is True
    assert not any("endiente" in ln for ln in texto("--detalle")[1]) and corre()[1]["topes_aprobados"] is True
    monkeypatch.setattr(p72, "APROBADOS", False)
    assert any("Pendientes de tu aprobación" in ln for ln in texto("--detalle")[1]) and corre()[1]["topes_aprobados"] is False
    fuente = GUION.read_text(encoding="utf-8")
    assert len(re.findall(r"\b180\b", fuente.split("TOPES = {")[1].split("}\n")[0])) == 1


def test_sin_emojis_ni_iconos(banco, texto):
    banco.noches["2026-12-27"].append(("K99-x", "ROJO"))
    _, out = texto("--detalle")
    assert set(re.findall(r"[^\x00-\x7f]", "\n".join(out))) <= set("áéíóúñÁÉÍÓÚÑ·")


# ---------------------------------------------------------------- 1, 2 y 3 · en el tope y uno mas
@pytest.mark.parametrize("ultimo,bien", [(59, True), (60, True), (None, False)])
def test_1_el_hueco_mas_largo_179_180_y_181(corre, banco, ultimo, bien):
    if ultimo is None:
        stuck(banco, A + 6000, 1, 60, 60, 60)
    else:
        stuck(banco, A + 6000, 60, 60, ultimo)
    _, d = corre()
    assert d["condiciones"][0]["datos"]["segundos"] == (181 if ultimo is None else 120 + ultimo)
    solo_falla(d, 1) if not bien else solo_falla(d, 0)


def test_1_si_el_minuto_de_en_medio_tiene_algo_no_es_un_solo_hueco(corre, banco):
    stuck(banco, A + 6000, 60, 59, 60)
    assert corre()[1]["condiciones"][0]["datos"]["segundos"] == 119


@pytest.mark.parametrize("de_mas,bien", [(-1, True), (0, True), (1, False)])
def test_2_el_medio_por_ciento_de_los_segundos_por_dia(corre, banco, de_mas, bien):
    quedan = 27 * DIA // 200 + de_mas  # 11664 s
    huecos = ((venue, activo, A + DIA + 120 * i) for i in range(20) for venue, activo in TODAS)
    while quedan:
        venue, activo, t = next(huecos)
        s = min(60, quedan)
        quedan -= s
        if venue != "deribit_perp":
            banco.falta("libro", venue, activo, t, s, "source_failure", VACIO)
        else:
            quedan += s
    _, d = corre()
    solo_falla(d, 0 if bien else 2)
    assert d["condiciones"][1]["cifra"] == {-1: "0.499957 %", 0: "0.5 %", 1: "0.500043 %"}[de_mas]


@pytest.mark.parametrize("vela,bien", [(899, True), (900, True), (901, False)])
def test_3_el_uno_por_ciento_del_volumen_pesa_con_la_vela(corre, banco, vela, bien):
    banco.velas = {k: 0 for k in banco.velas}
    for d in range(3):
        banco.velas[("BTC", A + d * DIA)] = 9100
    t = A + 2 * DIA + 6000
    banco.velas[("ETH", t)] = vela
    banco.velas[("BTC", A + 2 * DIA)] = 10_000 - vela
    # 1/9 del volumen del minuto (un venue de nueve): para el 1 % tienen que faltar 9 de cada 100
    stuck(banco, t, 60)
    _, d = corre()
    solo_falla(d, 0 if bien else 3)


@pytest.mark.parametrize("perdidas,bien", [(9_999, True), (10_000, True), (10_001, False)])
def test_3_el_uno_por_ciento_de_la_cinta(corre, banco, perdidas, bien):
    banco.ops = dict.fromkeys(range(A, B, 1200), 0) | {A + i * DIA: 1_000_000 for i in range(3)}
    for i, n in enumerate((perdidas - 5000, 5000)):
        banco.hueco("orderflow", "binance_usdm", p72.ACTIVOS[i], A + DIA, A + DIA + 60, "queue_full",
                    f"orderflow: {n} operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras")
    _, d = corre()
    solo_falla(d, 0 if bien else 3)


def test_3_una_fila_de_cinta_de_dos_minutos_solo_guarda_la_cuenta_del_primero(corre, banco):
    banco.ops = {A + i * DIA: 1_000_000 for i in range(3)}
    banco.hueco("orderflow", "binance_usdm", "BTC", A + 60, A + 180, "queue_full", "orderflow: 4000 operaciones sin cinta o "
                "grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras", cola=6000)
    solo_falla(corre()[1], 0)
    banco.huecos[0]["cola"] = 6001
    _, d = corre()
    solo_falla(d, 3, "no se puede contestar")
    assert "pudo llegar al 1.0001 %" in d["condiciones"][2]["peor"]


def test_3_sin_la_vela_del_minuto_no_se_cuenta_como_cero(corre, banco):
    banco.velas = {k: 0 for k in banco.velas}
    for d in range(3):
        banco.velas[("ETH", A + d * DIA)] = 1000
    t = A + 6000
    del banco.velas[("ETH", t)]
    stuck(banco, t, 60)
    solo_falla(corre()[1], 3, "no se puede contestar")
    banco.velas[("ETH", t)] = 0
    solo_falla(corre()[1], 0)


def test_3_lo_que_falta_del_perpetuo_de_binance_lo_dice_su_vela(corre, banco):
    """12-21 17:34Z: la cobertura decia 56 s de 60 y teniamos 423 de 912 operaciones."""
    t = A + 6000
    banco.ops[t] = 92_001
    banco.falta("orderflow", "binance_usdm", "BTC", t, 4)
    banco.velas = {k: 0 for k in banco.velas}
    for d in range(3):
        banco.velas[("BTC", A + d * DIA)] = 1000
    banco.velas[("BTC", t)] = 1000
    banco.medido = [{"symbol": "BTC", "t": t, "parte": 423 / 912}]
    _, d = corre()
    assert d["condiciones"][2]["datos"]["pct"] == pytest.approx(100 * (1 - 423 / 912) / 18, abs=1e-3)


# ---------------------------------------------------------------- el cambio de bloque de 24 h
def test_un_hueco_que_cruza_de_un_dia_a_otro_se_mide_entero_y_sus_segundos_van_a_cada_dia(corre, banco):
    stuck(banco, A + DIA - 120, 60, 60, 60, 1)
    _, d = corre()
    solo_falla(d, 1)
    assert d["condiciones"][0]["datos"]["segundos"] == 181
    assert d["condiciones"][1]["datos"]["pct"] == pytest.approx(100 * 120 / (27 * DIA))


def test_el_primer_minuto_y_el_ultimo_son_de_la_ventana(corre, banco):
    stuck(banco, A, 60)
    stuck(banco, B - 60, 60)
    _, d = corre()
    assert d["segundos_por_causa"] == [{"dueno": "nuestro", "causa": "libro invalido con su conexion viva", "segundos": 120}]


# ---------------------------------------------------------------- un despliegue dentro
def _despliegue(b: Banco, t: int) -> None:
    for u in ("coinalyze-api", "coinalyze-orderflow", "coinalyze-libro"):
        b.unidades += ciclo(t + 40, u)
    for feed in p72.FEEDS:
        for venue, activo in TODAS:
            for i, s in enumerate((40, 60, 19)):
                b.falta(feed, venue, activo, t + 60 * i, s if s < 60 else None, "collector_outage")


def test_un_despliegue_sus_arranques_son_ordenados_pero_sus_segundos_cuentan(corre, texto, banco):
    _despliegue(banco, A + 6000)
    _, d = corre()
    solo_falla(d, 0)
    assert d["condiciones"][0]["datos"]["segundos"] == 119 and d["condiciones"][3]["datos"] == {"solos": [], "ordenados": 3, "sabe_desde": d["condiciones"][3]["datos"]["sabe_desde"]}
    assert d["condiciones"][1]["datos"]["pct"] == pytest.approx(100 * 119 / DIA)
    assert [(h["feed"], h["segundos"], len(h["series"])) for h in d["huecos_nuestros"]] == [("libro", 119, 27), ("orderflow", 119, 27)]
    _, out = texto("--detalle")
    assert sum("27 venue-activos" in ln and "119 s" in ln for ln in out) == 3  # la condicion 1 y los dos huecos


def test_cuatro_despliegues_en_un_dia_pasan_del_medio_por_ciento(corre, banco):
    for i in range(3):
        _despliegue(banco, A + 6000 + 7200 * i)
    assert v(corre()[1])[2] == "si"
    _despliegue(banco, A + 60_000)
    _, d = corre()
    solo_falla(d, 2)


# ---------------------------------------------------------------- 1 a 3 · lo que se repuso despues
def _volumen(d: dict) -> tuple[float, float]:
    return d["condiciones"][2]["datos"]["pct"], d["condiciones"][2]["datos"]["pct_cinta"]


@pytest.mark.parametrize("minutos,bien", [(3, True), (4, False)])
@pytest.mark.parametrize("cerrado", [True, False])
def test_repuesto_un_minuto_que_se_escribio_despues_es_un_corte(corre, texto, banco, minutos, bien, cerrado):
    """La cobertura dice 60 de 60 y en directo nadie escucho: corte en 1 y 2, y en la 3 no falta nada. Tambien si la fila
    sigue abierta porque a otro de sus minutos aun le falta algo: ese pesa en la 3, y los repuestos no."""
    t = A + 6000
    banco.repuesto("binance_usdm", "BTC", t, minutos, cerrado=cerrado)
    if not cerrado:
        banco.huecos[0]["hasta"] += 60
        banco.faltas[("orderflow", "binance_usdm", "BTC", t + 60 * minutos)] = 1
        banco.medido = [{"symbol": "BTC", "t": t + 60 * minutos, "parte": 59 / 60}]
        minutos, bien = minutos + 1 / 60, False
    _, d = corre()
    solo_falla(d, 0 if bien else 1)
    s = round(60 * minutos)
    assert d["condiciones"][0]["datos"]["segundos"] == s and d["condiciones"][1]["datos"]["pct"] == pytest.approx(100 * s / 27 / DIA)
    assert _volumen(d) == (0 if cerrado else pytest.approx(100 / 27 / DIA), 0)
    _, out = texto()
    assert out[0].endswith(f"(CDMX). {int(minutos)} minutos repuestos después: cuentan como cortes.")


@pytest.mark.parametrize("recuperado,repone,minutos,bien", [(True, False, 3, True), (True, False, 4, False), (False, False, 4, True)])
def test_lg2t_5_una_fila_recuperada_sin_la_marca_de_reposicion_tambien_es_repuesta(corre, texto, banco, recuperado, repone, minutos, bien):
    """Cerrada (recovered) y sin recovery_metadata.repone: sus minutos estan enteros y faltaron en directo. Ni cerrada ni con
    marca, y con sus minutos enteros, no es un corte: no la repuso nadie."""
    banco.hueco("orderflow", "okx_swap", "BTC", A + 6000, A + 6000 + 60 * minutos, "collector_outage", "orderflow: x", None, recuperado, repone)
    _, d = corre()
    solo_falla(d, 0 if bien else 1)
    assert d["condiciones"][0]["datos"]["segundos"] == (60 * minutos if recuperado else 0)
    assert (f"{minutos} minutos repuestos" in texto()[1][0]) is recuperado


def test_repuesto_medio_por_ciento_justo_y_un_minuto_mas(corre, texto, banco):
    """194 minutos sueltos son 11,640 s de los 11,664 del tope de un dia; 195, 11,700. Sin Deribit, que callado no es de nadie."""
    for i in range(194):
        banco.repuesto(*TODAS[i % 24], A + 6000 + 120 * i, motivo="orderflow: minuto parcial de x repuesto", prueba="disconnect")
    solo_falla(corre()[1], 0)
    banco.repuesto("okx_spot", "SOL", A + 60_000, prueba="disconnect")
    _, d = corre()
    solo_falla(d, 2)
    assert _volumen(d) == (0, 0) and "195 minutos repuestos" in texto()[1][0]


def test_repuesto_los_segundos_que_se_saben_son_los_del_primer_minuto(corre, texto, banco):
    t = A + 6000
    sabe = "orderflow: minuto con {} s de 60 cubiertos por la conexion de okx_swap"
    banco.repuesto("okx_swap", "BTC", t, 2, motivo=sabe.format(56), prueba="disconnect")
    assert causas(corre()[1]) == {("nuestro", "sin clasificar"): 64}
    banco.repuesto("okx_swap", "BTC", t - 60, 3)  # otra fila encima, una parada que no dice cuanto: el minuto cuenta una vez
    _, d = corre()
    assert causas(d) == {("nuestro", "servicio parado o arrancando"): 60 + 4 + 60} and "3 minutos" in texto()[1][0]
    banco.repuesto("okx_swap", "BTC", t, 1, motivo=sabe.format(40), prueba="disconnect")  # dos cuentas: la peor
    assert sum(causas(corre()[1]).values()) == 60 + 20 + 60


def test_repuesto_los_bordes_de_la_ventana_repetido_y_desordenado(corre, texto, banco):
    """La fila que cruza a o b cuenta solo lo de dentro; la que acaba en a o empieza en b, nada."""
    banco.repuesto("okx_swap", "ETH", A - 120, 2)
    banco.repuesto("okx_swap", "ETH", B, 2)
    assert causas(corre()[1]) == {} and texto()[1][0].endswith("(CDMX).")
    banco.repuesto("okx_swap", "BTC", A - 120, 3)
    banco.repuesto("okx_swap", "BTC", B - 60, 3)
    _, bien = corre()
    assert causas(bien) == {("nuestro", "servicio parado o arrancando"): 120}
    banco.huecos = banco.huecos[::-1] + banco.huecos
    assert corre()[1] == bien


def test_repuesto_el_minuto_de_los_27_vuelve_a_ser_de_los_27(corre, banco):
    """12-22 10:02Z: con 12 series repuestas la puerta ensenaba 15."""
    t = A + 6000
    for i, (ve, a) in enumerate(TODAS):
        for k in range(4):
            if i < 12:
                banco.repuesto(ve, a, t + 60 * k)
            else:
                banco.falta("orderflow", ve, a, t + 60 * k, 60, "collector_outage")
    _, d = corre()
    assert [(h["segundos"], len(h["series"])) for h in d["huecos_nuestros"]] == [(240, 27)]
    assert _volumen(d)[0] == pytest.approx(100 * 15 * 240 / 27 / DIA)


def test_repuesto_lo_que_corto_el_venue_sigue_siendo_del_venue(corre, banco):
    banco.repuesto("binance_usdm", "ETH", A + 7200, 1, prueba="disconnect", motivo="orderflow: minuto con 20 s de 60 cubiertos por x")
    banco.cae("orderflow", "binance_usdm", A + 7203)
    _, d = corre()
    solo_falla(d, 0)
    assert causas(d) == {("venue", "se corto (1006)"): 40} and _volumen(d) == (0, 0)


def test_repuesto_una_cinta_llena_recuperada_ya_no_es_cinta_perdida(corre, texto, banco):
    """Sin cerrar, la cinta falta (la reposicion no la escribe); cerrada, esta. Con sus 60 s en directo no es un corte."""
    motivo = "orderflow: 900000 operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras"
    banco.hueco("orderflow", "okx_spot", "BTC", A + 6000, A + 6120, "queue_full", motivo, cola=900_000)
    _, d = corre()
    solo_falla(d, 3)
    perdida = _volumen(d)[1]
    banco.huecos[0]["repone"] = True  # con marca y sin cerrar: aun falta
    assert _volumen(corre()[1])[1] == perdida
    banco.huecos[0]["recuperado"] = True
    _, d = corre()
    solo_falla(d, 0)
    assert _volumen(d) == (0, 0) and causas(d) == {} and texto()[1][0].endswith("(CDMX).")


def test_repuesto_un_corte_del_libro_en_el_mismo_minuto_no_lo_tapa(corre, texto, banco):
    t = A + 6000
    banco.repuesto("okx_spot", "BTC", t)
    banco.falta("libro", "okx_spot", "BTC", t, 7, "collector_outage")
    assert causas(corre()[1]) == {("nuestro", "servicio parado o arrancando"): 67}
    assert texto()[1][0].endswith(" 1 minuto repuesto después: cuenta como corte.")


def test_repuesto_el_minuto_que_no_cupo_en_la_memoria(corre, banco):
    """La fila de cinta llena sigue abierta (falta la cinta) y el minuto deja una suya, cerrada: es memoria llena, 60 s."""
    t = A + 6000
    banco.hueco("orderflow", "okx_spot", "BTC", t, t + 60, "queue_full", "orderflow: el minuto no cupo en la memoria (MINUTOS_TOPE)", cola=0)
    banco.repuesto("okx_spot", "BTC", t, prueba="disconnect", motivo="orderflow: minuto parcial de okx_spot repuesto")
    assert causas(corre()[1]) == {("nuestro", "memoria llena (queue_full)"): 60}


# ---------------------------------------------------------------- 4 · servicios
def test_4_se_cayo_y_systemd_lo_rearranco(corre, banco):
    banco.unidades += ciclo(A + 6000, "coinalyze-ws") + ciclo(A + 9000, "coinalyze-scalp", solo=True)
    _, d = corre()
    solo_falla(d, 4)
    assert [x[1] for x in d["condiciones"][3]["datos"]["solos"]] == ["coinalyze-scalp"]


def test_4_el_arranque_de_la_maquina_aunque_no_se_diga(corre, banco):
    """12-19 22:02Z. Con la marca de journalctl («-- Boot»), y sin ella: un arranque sin su parada a la vista."""
    t = A + 6000
    antes = [(A - DIA, linea(A - DIA, "systemd[1]", f"Started {u}.service - x.")) for u in p72.UNIDADES]
    banco.unidades = [*antes, (t - 1, BOOT)] + [(t, linea(t, "systemd[1]", f"Started {u}.service - x.")) for u in p72.UNIDADES]
    _, d = corre()
    solo_falla(d, 4)
    assert _solos(d) == [(u, "arrancó con la máquina") for u in sorted(p72.UNIDADES)]
    banco.unidades = [(t, linea(t, "systemd[1]", "Started coinalyze-libro.service - Coinalyze."))]
    _, d = corre()
    solo_falla(d, 4)
    assert "sin una parada ordenada" in d["condiciones"][3]["datos"]["solos"][0][2]


def test_4_los_bordes_de_la_ventana_y_las_unidades_de_timer(corre, banco):
    banco.unidades += ciclo(A - 5.3, "coinalyze-bot", solo=True)  # arranca 0.1 s antes
    banco.unidades += ciclo(A - 6, "coinalyze-daily")  # parado antes, arranca dentro: ordenado
    s = "systemd[1]"
    banco.unidades += [(A + 50, linea(A + 50, s, "Started coinalyze-bot-vigia.service - x.")),
                       (A + 51, linea(A + 51, s, "Started coinalyze-orderflow-otra.service - x."))]
    _, d = corre()
    solo_falla(d, 0)
    assert d["condiciones"][3]["datos"]["ordenados"] == 1
    banco.unidades += ciclo(A - 5.2, "coinalyze-api", solo=True)
    solo_falla(corre()[1], 4)


# F2 · el que cae o se para y no vuelve
def _solos(d: dict) -> list[tuple[str, str]]:
    return [(u, por) for _, u, por in d["condiciones"][3]["datos"]["solos"]]


@pytest.mark.parametrize("unidad", p72.UNIDADES)
def test_f2_parado_o_caido_y_sin_volver(corre, banco, unidad):
    """Las once unidades: lo ultimo que dice systemd de ella en la ventana es una parada o un fallo."""
    t = A + 6000
    banco.unidades = ciclo(t, unidad)[:3]
    _, d = corre()
    solo_falla(d, 4)
    assert _solos(d) == [(unidad, "parado y sin volver")] and unidad in d["condiciones"][3]["peor"]
    banco.unidades = ciclo(t, unidad, solo=True)[:2]
    _, d = corre()
    solo_falla(d, 4)
    assert _solos(d) == [(unidad, "se cayó y no volvió")]


@pytest.mark.parametrize("ultima", [
    "Stopping coinalyze-bot.service - Coinalyze...", "Stopped coinalyze-bot.service - Coinalyze.", "Failed to start coinalyze-bot.service - C.",
    "Dependency failed for coinalyze-bot.service - Coinalyze.", "coinalyze-bot.service: Deactivated successfully.",
    "coinalyze-bot.service: Main process exited, code=killed, status=9/KILL", "coinalyze-bot.service: Failed with result 'oom-kill'.",
    "coinalyze-bot.service: Scheduled restart job, restart counter is at 5.", "coinalyze-bot.service: Start request repeated too quickly."])
def test_f2_cada_forma_de_acabar_parado(corre, banco, ultima):
    banco.unidades = [(A + 60, linea(A + 60, "systemd[1]", ultima))]
    _, d = corre()
    solo_falla(d, 4)
    banco.unidades += [(A + 61, linea(A + 61, "systemd[1]", "Starting coinalyze-bot.service - Coinalyze..."))]
    solo_falla(corre()[1], 4)  # empezar a arrancar no es haber arrancado
    banco.unidades += [(A + 61.5, linea(A + 61.5, "systemd[1]", "coinalyze-bot-vigia.service: Deactivated successfully.")),
                       (A + 62, linea(A + 62, "systemd[1]", "Started coinalyze-bot.service - Coinalyze."))]
    assert not any("no volvió" in p or "sin volver" in p for _, p in _solos(corre()[1]))


def test_f2_una_recarga_no_es_una_parada(corre, banco):
    banco.unidades = [(A + 60, linea(A + 60, "systemd[1]", "Reloading nginx.service - A web server...")),
                      (A + 61, linea(A + 61, "systemd[1]", "Reloaded nginx.service - A web server."))]
    solo_falla(corre()[1], 0)
    banco.activas["nginx"] = "reloading"
    solo_falla(corre()[1], 0)


@pytest.mark.parametrize("t,bien", [(A - 899, False), (A - 1, False), (A, False), (B - .001, False), (B, True)])
def test_f2_los_bordes_una_parada_antes_de_la_ventana_que_sigue_y_una_en_el_ultimo_instante(corre, banco, t, bien):
    banco.unidades = ciclo(t, "coinalyze-derivados")[:1]
    solo_falla(corre()[1], 0 if bien else 4)


def test_f2_repetido_y_desordenado(corre, banco):
    """Un despliegue con sus lineas dos veces y al reves: sigue siendo UN arranque ordenado; y el que no volvio, uno."""
    lineas = [(t, ln.split("]: ", 1)[1].strip()) for t, ln in ciclo(A + 6000, "coinalyze-ws") + ciclo(A + 9000, "coinalyze-bot")[:3]]
    lineas += [(t, ln.split("]: ", 1)[1].strip()) for t, ln in ciclo(B + 60, "coinalyze-ws") + ciclo(B + 90, "coinalyze-bot")[3:]]
    bien = p72.arranques(lineas, A, B)
    assert bien == ([], 1, {"coinalyze-bot": (A + 9000, "parado y sin volver")},
                    {"coinalyze-ws": (B + 60, "baja"), "coinalyze-bot": (B + 99, "sube")}, {"coinalyze-ws"},
                    {"coinalyze-ws": [(A + 6009, 9)]})
    assert p72.arranques(lineas[::-1] + lineas, A, B) == bien


def test_f2_la_maquina_arranca_y_una_unidad_no(corre, banco):
    t, s = A + 6000, "systemd[1]"
    banco.unidades = [(t - 2, linea(t - 2, s, "Started nginx.service - x.")), (t - 1, "-- Boot 0a1b2c3d4e5f60718293a4b5c6d7e8f9 --\n")]
    banco.unidades += [(t, linea(t, s, f"Started {u}.service - x.")) for u in p72.UNIDADES if u != "coinalyze-derivados"]
    _, d = corre()
    assert ("coinalyze-derivados", "no volvió con la máquina") in _solos(d) and len(_solos(d)) == 12  # nginx, dos veces


@pytest.mark.parametrize("estado", ["inactive", "failed", "activating", "deactivating", "maintenance", "unknown"])
def test_f2_systemctl_dice_que_ahora_no_esta(corre, banco, estado):
    """El que cayo antes de lo que guarda la lectura del journal: solo lo dice systemctl is-active. Los estados van escritos
    aqui y no sacados del guion: el que cae y rearranca sin parar esta «activating», y darlo por vivo no lo veia nadie."""
    banco.activas["coinalyze-derivados"] = estado
    _, d = corre()
    solo_falla(d, 4)
    assert _solos(d) == [("coinalyze-derivados", f"systemd dice ahora {estado}")]
    banco.unidades = ciclo(A + 6000, "coinalyze-derivados")[:3]  # dicho por los dos, cuenta una vez
    assert _solos(corre()[1]) == [("coinalyze-derivados", "parado y sin volver")]
    banco.unidades = []
    (banco.d / "unidades.rc").write_text("255")  # sin el journal sigue siendo un NO, y lo ordenado, sin dato
    _, d = corre()
    solo_falla(d, 4)
    assert d["condiciones"][3]["datos"]["ordenados"] is None


@pytest.mark.parametrize("pasa", [900, 3599, 3600, 20 * DIA])
def test_f2_se_pregunta_siempre_como_esta_ahora(banco, capsys, pasa):
    """Antes esta prueba decia lo contrario: con --hasta de hace una hora no se preguntaba y salia que si (LG2RC-F1)."""
    banco.activas["coinalyze-bot"] = "failed"
    d = cuando(banco, capsys, B + pasa)
    assert v(d)[4] == "no" and _solos(d) == [("coinalyze-bot", "systemd dice ahora failed")]
    assert (banco.d / "argv").read_text(encoding="utf-8").count("is-active") == 1


@pytest.mark.parametrize("dice", ["", "active\n" * 10, "active\n" * 12, "active\n" * 10 + "act\n",
                                  "Failed to connect to bus: No such file or directory\n"])
def test_f2_systemctl_que_no_contesta_por_todas(corre, banco, dice):
    banco.cambia["activas"] = lambda _: dice
    solo_falla(corre()[1], 4, "no se puede contestar")


@pytest.mark.parametrize("fuente,suyas", [("caidas", {1, 2, 3}), ("silencios", {1, 2, 3}), ("tarde", {1, 2, 3}), ("unidades", {4}),
                                          ("copia", {7}), ("alcance", {1, 2, 3, 4, 7})])
def test_f2_un_journal_de_cero_bytes_no_es_que_no_pasara_nada(corre, banco, fuente, suyas):
    banco.cambia[fuente] = lambda _: ""
    _, d = corre()
    assert {n for n, x in v(d).items() if x == "no se puede contestar"} == suyas and "no" not in v(d).values()
    assert any("respuesta vacia" in x for x in d["sin_leer"])


# ---------------------------------------------------------------- 5 · healthz
# LG2RC-F1 · como estaba cada unidad al acabar la ventana, y al empezar
def dice(t: float, texto: str) -> tuple[float, str]:
    return t, linea(t, "systemd[1]", texto)


@pytest.mark.parametrize("unidad", p72.UNIDADES)
def test_lg2rc_f1_parada_desde_antes_de_la_ventana(banco, capsys, unidad):
    """Las dos sondas del analizador en las once: parada desde antes y arrancada despues de b, y parada desde antes y sigue.
    Con el mandato pelado, y con --hasta a 3599 y a 3600 s. Con sus lineas de parada en el journal y sin ellas."""
    vieja = ciclo(A - 7200, unidad)[:3]
    for lineas, activa, por in (
            ([dice(B + 300, f"Started {unidad}.service - Coinalyze.")], "active", "arrancó después de la ventana: al acabar no corría"),
            ([], "inactive", "systemd dice ahora inactive"),
            ([*vieja, dice(B + 300, f"Started {unidad}.service - Coinalyze.")], "active", "parado y sin volver"),
            (vieja, "inactive", "parado y sin volver")):
        banco.unidades, banco.activas[unidad] = lineas, activa
        for ahora, pelado in ((B + 600, True), (B + 3599, False), (B + 3600, False)):
            d = cuando(banco, capsys, ahora, sin_hasta=pelado)
            solo_falla(d, 4)
            assert _solos(d) == [(unidad, por)] and unidad in d["condiciones"][3]["peor"]


@pytest.mark.parametrize("ahora,quien", [(B + 3599, "no"), (B + 3600, "si")])
def test_lg2rc_f1_la_que_paro_despues_de_la_ventana_corria_al_acabar(banco, capsys, ahora, quien):
    """Parada justo en b: en la ventana corrio entera. Si se pregunta ahora mismo sigue siendo un NO, porque hoy no esta."""
    banco.unidades, banco.activas["nginx"] = ciclo(B, "nginx")[:3], "inactive"
    assert v(cuando(banco, capsys, ahora))[4] == quien


@pytest.mark.parametrize("t", [A - 1, A, B - .001, B])
def test_lg2rc_f1_parada_en_el_borde_justo(banco, capsys, t):
    """Con --hasta de hace un dia y la unidad parada desde entonces: solo la que paro en b (no antes) corrio la ventana."""
    banco.unidades, banco.activas["coinalyze-derivados"] = ciclo(t, "coinalyze-derivados")[:1], "inactive"
    assert v(cuando(banco, capsys, B + DIA))[4] == ("si" if t == B else "no")


@pytest.mark.parametrize("t,bien", [(A - .001, True), (A, False), (B - .001, False), (B, False), (B + 9 * DIA, False)])
def test_lg2rc_f1_una_unidad_que_no_existia_antes(banco, capsys, t, bien):
    """coinalyze-derivados arranco por primera vez el 2026-12-15T03:02Z y la ventana que acaba el 12-13 decia que si."""
    banco.unidades = [dice(t, "Started coinalyze-derivados.service - Coinalyze.")]
    d = cuando(banco, capsys, B + 10 * DIA)
    assert (v(d)[4] == "si") == bien and (bien or "coinalyze-derivados" in d["condiciones"][3]["peor"])


def test_lg2rc_f1_la_que_arranco_antes_de_lo_que_guarda_el_journal(banco, capsys):
    """Corre ahora y no hay un arranque suyo que ver: arranco antes. El mismo journal, y no corre ahora: es un NO."""
    banco.unidades = ciclo(A - 6 * DIA, "coinalyze-ws") + ciclo(A - 40 * DIA, "nginx")[3:]
    for ahora in (B + 900, B + 5 * DIA):
        solo_falla(cuando(banco, capsys, ahora), 0)
    banco.activas["postgresql@17-main"] = "inactive"
    d = cuando(banco, capsys, B + 5 * DIA)
    assert _solos(d) == [("postgresql@17-main", "systemd dice ahora inactive")]


@pytest.mark.parametrize("desde,bien", [(A, True), (A + 1, False)])
def test_lg2rc_f1_un_journal_mas_corto_que_la_ventana(corre, banco, desde, bien):
    """Todo corre ahora y nadie se queja, pero el journal empieza dentro de la ventana: no se sabe."""
    banco.journal = desde
    _, d = corre()
    assert {n for n, x in v(d).items() if x != "si"} == (set() if bien else {1, 2, 3, 4}) and "no" not in v(d).values()
    banco.unidades = [dice(B + 300, "Started nginx.service - x.")]  # lo que se sabe de mal sigue valiendo
    assert v(corre()[1])[4] == "no"


@pytest.mark.parametrize("texto,corria", [
    ("Started X.service - x.", False), ("Starting X.service - x...", False), ("Failed to start X.service - x.", False),
    ("Dependency failed for X.service - x.", False), ("X.service: Scheduled restart job, restart counter is at 9.", False),
    ("X.service: Start request repeated too quickly.", False), ("Stopping X.service - x...", True), ("Stopped X.service - x.", True),
    ("X.service: Deactivated successfully.", True), ("X.service: Main process exited, code=killed, status=9/KILL", True),
    ("X.service: Failed with result 'oom-kill'.", True), ("Reloaded X.service - x.", True)])
def test_lg2rc_f1_lo_primero_que_se_dice_despues_de_la_ventana(corre, banco, texto, corria):
    """De lo que viene detras solo manda lo primero: arrancar es que no corria; parar o caer, que si."""
    u = "coinalyze-derivados"
    banco.unidades = [dice(B + 60, texto.replace("X", u)), dice(B + 61, f"Stopping {u}.service - x..."), dice(B + 62, f"Started {u}.service - x.")]
    solo_falla(corre()[1], 0 if corria else 4)


def test_lg2rc_f1_un_corte_de_luz_despues_de_la_ventana(banco, capsys):
    """Un corte no deja paradas: tras el, las once empiezan por «Started» sin que ninguna estuviera parada al acabar la
    ventana. Lo prueba su «Started» de antes; de la que no tiene ninguna linea no se sabe; la que ya estaba parada es un NO."""
    antes = [dice(A - 9 * DIA, f"Started {u}.service - x.") for u in p72.UNIDADES]
    luego = [(B + 5 * DIA, BOOT)] + [dice(B + 5 * DIA + 9, f"Started {u}.service - x.") for u in p72.UNIDADES]
    banco.unidades = antes + luego
    solo_falla(cuando(banco, capsys, B + 6 * DIA), 0)
    banco.unidades = antes[1:] + luego  # de la primera, coinalyze-api, no hay nada antes
    d = cuando(banco, capsys, B + 6 * DIA)
    solo_falla(d, 4, "no se puede contestar")
    assert "corría coinalyze-api: la máquina se apagó después" in d["condiciones"][3]["peor"]
    banco.unidades = antes + ciclo(A - 2 * DIA, "coinalyze-api")[:3] + luego
    d = cuando(banco, capsys, B + 6 * DIA)
    solo_falla(d, 4)
    assert _solos(d) == [("coinalyze-api", "parado y sin volver")]


def test_lg2rc_f1_la_maquina_arranca_a_la_hora_de_lo_primero_que_dice(banco, capsys):
    """Lo ultimo antes del corte es de dentro de la ventana y el corte, de despues: no es de la ventana."""
    banco.unidades = [dice(A + 60 + i, x) for u in p72.UNIDADES for i, x in enumerate((f"Stopping {u}.service - x...", f"Started {u}.service - x."))]
    banco.unidades += [(B + 7200, BOOT)] + [dice(B + 7209, f"Started {u}.service - x.") for u in p72.UNIDADES]
    solo_falla(cuando(banco, capsys, B + DIA), 0)


@pytest.mark.parametrize("cae", [A - 600, A + 9000])
@pytest.mark.parametrize("dura,bien", [(900, True), (901, False), (50 * 3600, False)])
def test_lg2rc_f1_una_parada_ordenada_que_dura_no_es_un_reinicio(corre, banco, cae, dura, bien):
    """Parada a mano, tambien justo antes de la ventana, y arrancada 50 h despues: eran los dos «ordenados»."""
    banco.unidades = [*ciclo(cae, "coinalyze-bot")[:3], dice(cae + dura, "Started coinalyze-bot.service - x.")]
    _, d = corre()
    solo_falla(d, 0 if bien else 4)
    assert _solos(d) == ([] if bien else [("coinalyze-bot", f"estuvo parado {'15 min' if dura == 901 else '50 h 0 min'}")])


def test_lg2rc_f1_la_lectura_de_systemd_tiene_tope(corre, banco, monkeypatch):
    """Hasta 35 dias antes y SYSTEMD_LINEAS lineas. Si el tope deja fuera parte de la ventana, no es un si; y lo que se
    ve de mal sigue siendo un NO."""
    monkeypatch.setattr(p72, "SYSTEMD_LINEAS", 8)
    banco.unidades = ciclo(A - DIA, "nginx") + ciclo(A + 60, "nginx")
    solo_falla(corre()[1], 0)  # ocho justas, y la primera es de antes de la ventana
    orden = next(x for x in (banco.d / "argv").read_text().splitlines() if "_PID=1" in x and "derivados" in x)
    assert orden.split("-o short-unix ")[1] == (" ".join(f"-u {u}" for u in p72.UNIDADES) + f" _PID=1 --since=@{A - 35 * DIA} -n 8")
    banco.unidades += ciclo(A + 9000, "nginx")
    _, d = corre()
    solo_falla(d, 4, "no se puede contestar")
    assert "mas de 8 lineas" in d["condiciones"][3]["peor"]
    banco.unidades += ciclo(B - 60, "coinalyze-ws", solo=True)
    solo_falla(corre()[1], 4)
    monkeypatch.setattr(p72, "SYSTEMD_LINEAS", 5)
    banco.unidades = ciclo(B + 60, "nginx") + ciclo(B + 90, "nginx")  # la primera que se ve es un «Started», y no la primera que hubo
    solo_falla(corre()[1], 4, "no se puede contestar")
    banco.unidades = [dice(A - 36 * DIA, "Stopped nginx.service - x.")]  # mas vieja que lo que se mira
    monkeypatch.setattr(p72, "SYSTEMD_LINEAS", 10_000)
    solo_falla(corre()[1], 0)


def _paradas(b: Banco, u: str, *segundos: float, desde: float = A + 10, cada: float = 925) -> None:
    for i, s in enumerate(segundos):
        t = desde + cada * i
        b.unidades += [dice(t, f"Stopping {u}.service - Coinalyze..."), dice(t + s, f"Started {u}.service - Coinalyze.")]


@pytest.mark.parametrize("segundos,total", [((899,) * 280, 251_720), ((900, 900), None), ((900, 900, 1), 1801), ((600, 600, 600.4), 1801),
                                            ((900,), None), ((132.5,) * 13, None), ((132.5,) * 14, 1855)])
def test_lg2t_3_las_paradas_ordenadas_de_una_unidad_sumadas(corre, banco, segundos, total):
    _paradas(banco, "coinalyze-derivados", *segundos)
    _, d = corre()
    solo_falla(d, 4 if total else 0)
    assert d["condiciones"][3]["datos"]["ordenados"] == len(segundos)
    assert _solos(d) == ([("coinalyze-derivados", f"estuvo parado {total} s en {len(segundos)} paradas ordenadas (tope 1800 s)")] if total else [])
    assert d["condiciones"][3]["cifra"] == ("1" if total else "0")


def test_lg2t_3_la_suma_es_de_una_unidad_y_de_la_ventana(corre, banco):
    """Dos unidades no se suman; ni lo de antes de la ventana, ni lo de despues; lo repetido y lo desordenado, una vez."""
    _paradas(banco, "coinalyze-bot", 900, 900)
    _paradas(banco, "coinalyze-ws", 900, 900)
    _paradas(banco, "coinalyze-libro", 900, desde=A - 1000)
    _paradas(banco, "coinalyze-libro", 899, desde=A - 1 + .5)  # .5 s fuera de la ventana
    _paradas(banco, "coinalyze-libro", 901 - .5, desde=A + 5000)  # mas de 900 s: es un servicio parado, no se suma dos veces
    _, d = corre()
    assert _solos(d) == [("coinalyze-libro", "estuvo parado 15 min")]
    banco.unidades = [x for x in banco.unidades if "libro" not in x[1]]
    _paradas(banco, "coinalyze-libro", 899.5, 900, 1, desde=A - .5, cada=2000)  # 899 dentro + 900 + 1
    banco.unidades = banco.unidades[::-1] + banco.unidades
    solo_falla(corre()[1], 0)
    _paradas(banco, "coinalyze-libro", .5, desde=A + 9000)
    _, d = corre()
    assert _solos(d) == [("coinalyze-libro", "estuvo parado 1801 s en 4 paradas ordenadas (tope 1800 s)")]


@pytest.mark.parametrize("u", p72.UNIDADES)
def test_lg2t_4_la_que_arranca_un_segundo_despues_de_la_primera_pregunta_se_ve(banco, capsys, u):
    """140 cambia entre las dos preguntas: sea is-active o el journal lo primero que se pide, la unidad estaba parada en ese
    instante y arranca un segundo despues. Sin una linea en 35 dias, solo la ve quien pregunta antes is-active."""
    banco.activas[u] = "inactive"
    banco.escribe()
    antes, mando = (banco.tmp / "prod").read_text(encoding="utf-8"), banco.tmp / "prod"
    (banco.tmp / "prod-de-antes").write_text(antes, encoding="utf-8")
    (banco.d / "luego.unidades").write_text(linea(AHORA + 1, "systemd[1]", f"Started {u}.service - Coinalyze."), encoding="utf-8")
    (banco.d / "luego.activas").write_text("".join(f"{x}.service active\n" for x in p72.UNIDADES), encoding="utf-8")
    mando.write_text(f"""#!/bin/sh
sh {banco.tmp}/prod-de-antes "$@"
case "$*" in *is-active*|*_PID=1*--since=*nginx*|*nginx*_PID=1*--since=*)
  for x in unidades activas; do cp {banco.d}/luego.$x {banco.d}/$x.out; done ;; esac
""", encoding="utf-8")
    p72.main(banco.args("--json"), AHORA + 3600)
    d = json.loads(capsys.readouterr().out)
    solo_falla(d, 4)
    assert _solos(d) == [(u, "arrancó después de la ventana: al acabar no corría")]


def test_lg2t_4_la_que_arranca_detras_del_journal_sale_parada(banco, capsys):
    """Si arranca cuando el journal ya se leyo, lo que vale es lo que se pregunto antes: volver a preguntar despues la da por viva."""
    banco.activas["coinalyze-bot"] = "inactive"
    banco.escribe()
    mando = banco.tmp / "prod"
    (banco.tmp / "prod-de-antes").write_text(mando.read_text(encoding="utf-8"), encoding="utf-8")
    mando.write_text(f"""#!/bin/sh
sh {banco.tmp}/prod-de-antes "$@"
case "$*" in *_PID=1*nginx*|*nginx*_PID=1*) echo "coinalyze-bot.service active" >> {banco.d}/activas.out ;; esac
""", encoding="utf-8")
    p72.main(banco.args("--json"), AHORA)
    d = json.loads(capsys.readouterr().out)
    solo_falla(d, 4)
    assert _solos(d) == [("coinalyze-bot", "systemd dice ahora inactive")]


def test_lg2t_4_la_que_para_entre_las_dos_preguntas_corria_al_acabar(banco, capsys):
    """El otro lado: viva al preguntar, y su primera linea de despues es una parada. No es un NO."""
    banco.unidades = ciclo(B + 7200, "coinalyze-bot")[:3]
    assert v(cuando(banco, capsys, B + 7199))[4] == "si"


def test_el_doble_del_journal_obedece(banco):
    """--since y --until, con los dos bordes; -n, las mas nuevas; «-- Boot», solo entre dos lineas de las que salen; y
    systemctl, por las unidades que se le nombran y en su orden. Sin esto un mutante que lee otra ventana pasaba."""
    banco.unidades = [dice(10**9 + i, f"n{i}\n  sigue {i}") for i in range(4)] + [(10**9 + 1.5, BOOT)]
    banco.copias, banco.activas["nginx"] = [], "failed"
    banco.escribe()

    def pide(*args: str) -> str:
        r = subprocess.run([str(banco.tmp / "prod"), *args], capture_output=True, text=True, check=True).stdout
        return " ".join(re.findall(r"\bn\d|Boot|No entries|active|inactive|failed", r))

    for args, sale in (((), "n0 n1 Boot n2 n3"), (("--since=@1000000001",), "n1 Boot n2 n3"), (("--since=@1000000002",), "n2 n3"),
                       (("--until=@1000000001",), "n0 n1"), (("--until=@1000000000.5",), "n0"), (("-n", "3"), "n1 Boot n2 n3"),
                       (("--until=@1000000002", "-n", "2"), "n1 Boot n2"), (("--since=@1000000004",), "No entries")):
        assert pide("journalctl", "_PID=1", *args) == sale, args
    assert pide("systemctl", "is-active", "nginx.service", "coinalyze-ws.service", "otra.service") == "failed active inactive"


def _serie(b: Banco, desde: int, hasta: int, h) -> None:
    """Las muestras de los minutos [desde, hasta] pasan a h; con None, faltan."""
    b.serie = [(t, h if desde <= (t - A) // 60 <= hasta else x) for t, x in b.serie]
    b.serie = [x for x in b.serie if x[1] is not None]


@pytest.mark.parametrize("ultimo,bien", [(129, True), (130, True), (131, False)])
def test_5_treinta_minutos_seguidos(corre, banco, ultimo, bien):
    _serie(banco, 100, ultimo, SCALP)
    solo_falla(corre()[1], 0 if bien else 5)


@pytest.mark.parametrize("ultima,con", [(1800, p72.SI), (1801, p72.NO)])
def test_5_un_segundo_por_encima_de_la_media_hora(ultima, con):
    """Las muestras no caen siempre en el segundo 0: el tope se mide en segundos, no en minutos."""
    malas = {A + 600 + s for s in (*range(0, 1800, 60), ultima)}
    sanas = {t for t in range(A, B, 60) if not A + 600 <= t <= A + 600 + ultima}
    muestras = [(t, "nuestro") for t in malas] + [(t, "ok") for t in sanas]
    c = p72.cond_healthz(muestras, A, B)
    assert (c.veredicto, c.datos["segundos"], c.datos["pudo"]) == (con, ultima, ultima)


def test_5_lo_del_proveedor_no_cuenta_y_se_dice(corre, banco):
    _serie(banco, 100, 1540, SIN_VELA)
    _, d = corre()
    solo_falla(d, 0)
    assert d["condiciones"][4]["datos"]["minutos_proveedor"] == 1441


@pytest.mark.parametrize("roto", ['{"error":"sin respuesta"}', "", "<html><head><title>502 Bad Gateway</title></head></html>",
                                  SIN_VELA.replace('"missing_services": []', '"missing_services": ["ws"]'),
                                  SIN_VELA.replace("missing=1,", "missing=1,rejected=3,"),
                                  SIN_VELA.replace("feed=ohlcv_1m,", "feed=ohlcv_1m,muda=ohlcv_1min@binance,"),
                                  SIN_VELA.replace('"service": "ws", "updated_at": "2026-12-25T16:00:00Z", "status": "ok", '
                                                   '"detail": null, "lag_seconds": 12.5',
                                                   '"service": "ws", "status": "ok", "detail": null, "lag_seconds": 90.5'),
                                  _h("degraded")])
def test_5_lo_que_no_es_solo_una_vela_sin_enviar_es_nuestro(corre, banco, roto):
    assert roto != SIN_VELA
    _serie(banco, 100, 131, roto)
    solo_falla(corre()[1], 5)


@pytest.mark.parametrize("ultimo,con", [(128, "si"), (129, "no se puede contestar")])
def test_5_un_agujero_en_la_serie_solo_vale_si_no_cabe_en_el_media_hora(corre, banco, ultimo, con):
    """Entre la muestra 99 y la siguiente: 30 min justos caben sin haber pasado del tope; 31, no se sabe."""
    _serie(banco, 100, ultimo, None)
    _, d = corre()
    solo_falla(d, 5, con)
    if con != "si":
        assert "no tiene muestras de 25-12 11:39 a 25-12 12:10" in d["condiciones"][4]["peor"]


def test_5_un_agujero_pegado_a_una_racha_se_suma_a_lo_que_pudo_ser(corre, banco):
    _serie(banco, 100, 115, SCALP)
    _serie(banco, 116, 129, None)
    solo_falla(corre()[1], 0)
    _serie(banco, 130, 130, SCALP)
    solo_falla(corre()[1], 0)  # de la 100 a la 130, 30 min justos
    _serie(banco, 131, 131, SCALP)
    solo_falla(corre()[1], 5, "no se puede contestar")


def test_5_la_serie_recien_recortada_empieza_unos_minutos_tarde_y_vale(corre, banco):
    """capta-healthz se queda con 4320 lineas (72 h justas) y la ventana acaba hace 10 min."""
    _serie(banco, 0, 10, None)
    solo_falla(corre()[1], 0)
    _serie(banco, 0, 40, None)
    solo_falla(corre()[1], 5, "no se puede contestar")
    _serie(banco, 0, 4320, None)
    assert "ninguna muestra" in corre()[1]["condiciones"][4]["peor"]


# ---------------------------------------------------------------- 6 · la noche
def test_6_cada_trabajo_que_falta(corre, banco):
    sanas = banco.tamano, banco.minuto, banco.diaria
    banco.tamano = [{**f, "perdida": f["dia"] == "2026-12-25" and f["symbol"] == "SOL"} for f in sanas[0]]
    _, d = corre()
    solo_falla(d, 6)
    assert d["condiciones"][5]["peor"] == "SOL 25-12 perdido (tamaños)"
    banco.tamano = [f for f in sanas[0] if (f["dia"], f["symbol"]) != ("2026-12-27", "BTC")]
    assert corre()[1]["condiciones"][5]["peor"] == "BTC 27-12 sin sumar (tamaños)"
    banco.tamano, banco.minuto = sanas[0], [f for f in sanas[1] if (f["symbol"], f["t"]) != ("ETH", A + 3600)]
    assert corre()[1]["condiciones"][5]["peor"] == "1 h sin sumar por minuto, la primera 25-12 11:00"
    banco.minuto, banco.diaria = sanas[1], [{**f, "medida": f["dia"] != "2026-12-27"} for f in sanas[2]]
    _, d = corre()
    solo_falla(d, 6)
    assert d["condiciones"][5]["cifra"] == "3" and "sin flujo medido" in d["condiciones"][5]["peor"]


def test_6_lo_que_aun_no_tocaba_y_lo_de_antes_de_la_ventana_no_cuentan(corre, banco):
    banco.minuto = [f for f in banco.minuto if f["t"] + 3600 - 1 >= A and f["t"] + 7200 <= B]
    banco.tamano = [f for f in banco.tamano if "2026-12-25" <= f["dia"] <= "2026-12-27"]
    banco.diaria = [f for f in banco.diaria if "2026-12-26" <= f["dia"] <= "2026-12-27"]
    _, d = corre()
    solo_falla(d, 0)
    assert d["condiciones"][5]["datos"] == {"faltan": [], "dias": 3, "sesiones": 2, "horas": 71}
    banco.minuto = [f for f in banco.minuto if f["t"] + 7200 < B]
    solo_falla(corre()[1], 6)


# ---------------------------------------------------------------- 7 y 8 · las copias
def test_7_un_dia_sin_copia_y_una_copia_tardia(corre, banco):
    t = banco.copias[2]
    del banco.copias[2]
    _, d = corre()
    solo_falla(d, 7)
    assert d["condiciones"][6]["peor"] == "sin copia: 27-12" and d["condiciones"][6]["cifra"] == "2 de 3"
    banco.copias.append(t - 52 * 60 + DIA - 1)  # 23 h 59 min 59 s despues de su cita: aun es la de su dia
    solo_falla(corre()[1], 0)


def test_7_la_que_aun_corre_no_falta(corre, banco):
    """A las 13:24:59Z vence la cita de las 09:15Z (4 h de tope y 10 min de azar); un minuto antes, la de hoy no tocaba."""
    assert [d.day for d, _ in p72.citas(ep("2026-12-28T13:24:00+00:00"), p72.COPIA_HORA, p72.CDMX, p72.COPIA_PLAZO_S)] == [25, 26, 27]
    assert [d.day for d, _ in p72.citas(ep("2026-12-28T13:25:00+00:00"), p72.COPIA_HORA, p72.CDMX, p72.COPIA_PLAZO_S)] == [26, 27, 28]


@pytest.mark.parametrize("edad,bien", [(4 * DIA - 1, True), (4 * DIA, True), (4 * DIA + 1, False)])
def test_8_cuatro_dias(corre, banco, edad, bien):
    banco.fuera = [(B - edad, "OK", "subida"), (B - 60, "SIN JUZGAR", "destino no responde (TimeoutError)"), (B + 5, "OK", "luego")]
    _, d = corre()
    solo_falla(d, 0 if bien else 8)
    assert ("TimeoutError" in d["condiciones"][7]["peor"])


def test_8_sin_ninguna_buena(corre, banco):
    banco.fuera = [(B - 3 * DIA, "FALLO", "x")]
    solo_falla(corre()[1], 8, "no se puede contestar")
    banco.fuera = [(B - 5 * DIA, "NADA", "x")]
    solo_falla(corre()[1], 8)


# ---------------------------------------------------------------- 9 · los rojos
def test_9_rojo_sin_tarea_con_tarea_y_con_la_linea_caducada(corre, banco):
    banco.noches["2026-12-27"].append(("K126-la-copia-fuera-del-nodo", "ROJO"))
    solo_falla(corre()[1], 9)
    fila = "K126-la-copia-fuera-del-nodo\tL72\t{}\tel destino no responde\n"
    for hasta, bien in (("2026-12-26", False), ("2026-12-27", True), ("2027-01-10", True), ("pronto", False)):
        banco.lista = fila.format(hasta)
        _, d = corre()
        solo_falla(d, 0 if bien else 9)
    assert d["condiciones"][8]["datos"]["lineas_malas"] == ["rojos-explicados.tsv:1"]
    banco.lista = "K126-la-copia-fuera-del-nodo\t\t2027-01-10\tsin tarea\nK12\tL72\t2027-01-10\totro\n"
    solo_falla(corre()[1], 9)
    banco.lista = fila.format("2026-12-26") + fila.format("2026-12-28")  # repetida: la que sigue viva explica
    solo_falla(corre()[1], 0)


def test_9_cada_noche_tiene_que_tener_su_tabla_entera(corre, banco):
    fuera = banco.noches.pop("2026-12-27")
    _, d = corre()
    solo_falla(d, 9, "no se puede contestar")
    assert "27-12" in d["condiciones"][8]["peor"]
    banco.noches["2026-12-27"], banco.rc_noche["2026-12-27"] = fuera, "124"
    solo_falla(corre()[1], 9, "no se puede contestar")
    fuera.append(("K05-x", "ROJO"))  # una tabla a medias tambien ensena rojos
    solo_falla(corre()[1], 9)
    banco.rc_noche["2026-12-27"] = "0"
    fuera[:] = [("K05-x", "NOMED")]  # nada medido
    solo_falla(corre()[1], 9, "no se puede contestar")


def _controles(banco, noche: str, verdes: int, sin_medir: int, rojos: int = 0) -> None:
    """La noche de un release con esos controles y ninguno mas."""
    banco.noches[noche] = [(f"K{i}-x", e) for i, e in enumerate(["VERDE"] * verdes + ["NOMED"] * sin_medir + ["ROJO"] * rojos)]
    banco.release[noche] = tuple(c for c, _ in banco.noches[noche])


def _explica(*checks: str, hasta: str = "2026-12-28") -> str:
    return "".join(f"{c}\tCER2\t{hasta}\tno mide y se sabe por que\n" for c in checks)


@pytest.mark.parametrize("verdes,sin_medir,bien", [(83, 12, True), (76, 19, True), (75, 20, False), (4, 1, True), (3, 1, False),
                                                   (1, 94, False), (95, 0, True)])
def test_lg2rc_n1_una_noche_con_mas_de_la_quinta_parte_sin_medir_no_se_puede_contestar(corre, texto, banco, verdes, sin_medir, bien):
    """12 de unos 95 es lo de todas las noches; 19 de 95, la quinta parte justa. Basta con que pase una de las tres noches."""
    for noche in ("2026-12-26", "2026-12-28"):
        _controles(banco, noche, 83, 12)
    _controles(banco, "2026-12-27", verdes, sin_medir)
    banco.nomed = _explica(*(f"K{i}-x" for i in range(83, 95)))  # los doce que no miden ninguna noche, con su razon (CTL1 F1)
    rc, d = corre()
    solo_falla(d, 0 if bien else 9, "no se puede contestar")
    assert rc == (0 if bien else 2) and d["condiciones"][8]["datos"]["sin_medir"] == max(12, sin_medir)
    dice = f"la noche del 27-12, {sin_medir} de {verdes + sin_medir} controles sin medir"
    assert d["condiciones"][8]["peor"] == ("" if bien else dice)
    assert bien or f"9. Controles rojos sin su tarea: no se puede contestar · {dice}" in texto()[1]


def test_lg2rc_n1_un_rojo_de_una_noche_casi_sin_medir_sigue_siendo_un_no(corre, banco):
    """Los rojos cuentan entre los que midieron; una noche asi y otra sin tabla se dicen las dos; y con la misma noche en las dos
    carpetas, una entera basta."""
    _controles(banco, "2026-12-27", 3, 2, 5)
    solo_falla(corre()[1], 9)  # 2 de 10: la noche vale, y sus rojos tambien
    _controles(banco, "2026-12-27", 1, 90, 1)
    _, d = corre()
    solo_falla(d, 9)
    assert d["condiciones"][8]["datos"]["sueltos"] == ["K91-x"]
    _controles(banco, "2026-12-27", 1, 90)
    del banco.noches["2026-12-26"]
    _, d = corre()
    solo_falla(d, 9, "no se puede contestar")
    assert d["condiciones"][8]["peor"] == "sin una tabla entera de la noche del 26-12; la noche del 27-12, 90 de 91 controles sin medir"
    root = banco.tmp / "sin-constancia"
    root.mkdir()
    _controles(banco, "2026-12-26", 90, 1)
    _controles(banco, "2026-12-28", 91, 0)  # el que callo dos noches midio la tercera
    (root / "verify-2026-12-27.tsv").write_text(banco._tabla("2026-12-26").replace("2026-12-26", "2026-12-27"), encoding="utf-8")
    solo_falla(corre()[1], 0)


def test_9_los_que_no_pudieron_medir_se_dicen_y_no_son_rojos(corre, banco):
    for noche, sin_medir in (("2026-12-26", 0), ("2026-12-27", 1), ("2026-12-28", 0)):
        _controles(banco, noche, 5 - sin_medir, sin_medir)
    _, d = corre()
    solo_falla(d, 0)
    assert d["condiciones"][8]["datos"]["sin_medir"] == 1


# ---- CTL1 F1 · lo que falta en una noche, y quien no midio ninguna de las tres
N26, N27, N28 = "2026-12-26", "2026-12-27", "2026-12-28"
CALLADO, OTRO = CONTROLES[20], CONTROLES[33]


def _nueve(d: dict) -> dict:
    return d["condiciones"][8]


@pytest.mark.parametrize("cuantos", [1, 2, 40])
def test_ctl1_f1_a_la_noche_que_le_falta_un_control_de_su_release_no_se_le_contesta(corre, texto, banco, cuantos):
    fuera = list(CONTROLES[20:20 + cuantos])
    banco.noches[N27] = [f for f in banco.noches[N27] if f[0] not in fuera]
    rc, d = corre()
    solo_falla(d, 9, "no se puede contestar")
    assert rc == 2 and _nueve(d)["datos"]["sin_correr"] == {N27: fuera}
    assert _nueve(d)["peor"].startswith(f"la noche del 27-12, sin {cuantos} de los {len(CONTROLES)} controles de su release: {fuera[0]}")
    assert fuera[0] in "\n".join(texto()[1])
    largo = " ".join(" ".join(texto("--detalle")[1]).split())
    assert all(c in largo for c in fuera)
    banco.noches[N27].append(("K01a-espejo", "ROJO"))  # y con un rojo, un no: lo que falta no lo tapa
    solo_falla(corre()[1], 9)


def test_ctl1_f1_el_release_que_manda_es_el_de_cada_noche(corre, banco):
    """Un control que entro entre dos noches no le falta a la de antes; el que el release nuevo quito, tampoco a la de despues."""
    banco.release[N26] = CONTROLES[1:]
    banco.noches[N26] = [(c, "VERDE") for c in CONTROLES[1:]]
    banco.release[N28] = CONTROLES[:-1]
    banco.noches[N28] = [(c, "VERDE") for c in CONTROLES[:-1]]
    rc, d = corre()
    assert rc == 0 and _nueve(d)["datos"]["sin_correr"] == {}
    banco.release[N26] = CONTROLES
    assert corre()[0] == 2


@pytest.mark.parametrize("head", ["?", "0123456789abcdef0123456789abcdef01234567", "HEAD", "--output=x"])
def test_ctl1_f1_sin_saber_que_controles_tenia_el_release_no_se_contesta(corre, banco, monkeypatch, head):
    tabla = banco._tabla
    monkeypatch.setattr(banco, "_tabla", lambda f: re.sub(r" head=\S+", f" head={head}", tabla(f)) if f == N27 else tabla(f))
    rc, d = corre()
    solo_falla(d, 9, "no se puede contestar")
    assert rc == 2 and f"no sé qué controles tenía su release {head[:12]}" in _nueve(d)["peor"]


@pytest.mark.parametrize("nomed,bien", [("", False), (_explica(CALLADO), True), (_explica(CALLADO, hasta=N27), False), (_explica(OTRO), False),
                                        (f"{CALLADO}\t\t2027-01-10\tsin tarea\n", False)],
                         ids=["sin_linea", "con_su_razon", "caducada_una_noche_antes", "la_de_otro", "sin_tarea"])
def test_ctl1_f1_quien_no_midio_ninguna_de_las_tres_noches_se_nombra_siempre(corre, texto, banco, nomed, bien):
    banco.nomed = nomed
    for n in (N26, N27, N28):
        banco.noches[n] = [(c, "NOMED" if c == CALLADO else "VERDE") for c in CONTROLES]
    rc, d = corre()
    solo_falla(d, 0 if bien else 9, "no se puede contestar")
    assert rc == (0 if bien else 2) and _nueve(d)["datos"]["sin_medir_ninguna_noche"] == {CALLADO: "CER2" if bien else None}
    dice = f"{CALLADO} ({'CER2' if bien else 'sin razón'})"
    assert f"Sin medir ninguna de las tres noches: {dice}." in texto()[1]
    assert dice in " ".join(texto("--detalle")[1]).split("Rojos con su tarea")[1]


def test_ctl1_f1_con_dos_noches_mudas_y_un_veredicto_no_se_nombra_a_nadie(corre, texto, banco):
    for n in (N26, N28):
        banco.noches[n] = [(c, "NOMED" if c == CALLADO else "VERDE") for c in CONTROLES]
    rc, d = corre()
    assert rc == 0 and _nueve(d)["datos"]["sin_medir_ninguna_noche"] == {} and CALLADO not in "\n".join(texto()[1])


def test_ctl1_f1_sin_la_lista_de_los_que_no_miden_no_se_contesta(corre, banco, capsys):
    banco.escribe()
    (banco.tmp / "nomed.tsv").unlink()
    assert p72.main(banco.args("--json"), AHORA) == 2
    solo_falla(json.loads(capsys.readouterr().out), 9, "no se puede contestar")


def test_9_la_lista_del_repo_se_entiende_y_solo_trae_lo_probado():
    """La lleva el operador a mano: aqui, su forma (una linea por control, con su tarea y su fecha) y que el control exista."""
    explicados, malas = p72.lee_explicados(p72.LISTA.read_text(encoding="utf-8"))
    assert malas == [] and explicados  # cuales son cambia con cada tren: aqui no se fija ninguno
    assert all(len(x) == 1 and isinstance(x[0][0], date) and re.fullmatch(r"[A-Z]+\d+", x[0][1]) for x in explicados.values())
    assert all((ROOT / f"harness/checks/{c}.sh").is_file() for c in explicados)


# ---------------------------------------------------------------- de quien es cada hueco
def causas(d: dict) -> dict[tuple[str, str], int]:
    return {(x["dueno"], x["causa"]): x["segundos"] for x in d["segundos_por_causa"]}


def test_regla_parada_el_apagon(corre, banco):
    """12-19 19:03-22:02Z: tres horas sin fila en los 27, y al volver con los venues aun sin contestar."""
    t = A + 7200
    for venue, activo in TODAS:
        for i in range(179):
            banco.falta("orderflow", venue, activo, t + 60 * i, None, None)
        banco.hueco("orderflow", venue, activo, t, t + 179 * 60, "collector_outage", "orderflow: el servicio no corria")
    for venue in p72.VENUES:
        banco.cae("orderflow", venue, t + 178 * 60 + 5, "gaierror", "None")
    _, d = corre()
    assert causas(d) == {("nuestro", "servicio parado o arrancando"): 27 * 179 * 60} and v(d)[1] == v(d)[2] == "no"
    assert d["condiciones"][0]["cifra"] == "2 h 59 min"


def test_regla_todos_a_la_vez_proceso_tarde_y_cinta_llena(corre, banco):
    """12-20 14:00Z: 23-31 s en los 27 libros (fila 1178025) y 27 filas queue_full (1178111, 16972 operaciones)."""
    t = A + 7200
    banco.ops[t] = 491_593
    for venue, activo in TODAS:
        banco.falta("libro", venue, activo, t, 31)
        banco.falta("orderflow", venue, activo, t, 5, None)
        banco.hueco("orderflow", venue, activo, t, t + 60, "queue_full", "orderflow: 16972 operaciones sin cinta o grande "
                    "(CINTA_TOPE/GRANDES_TOPE); celdas enteras")
    _, d = corre()
    assert causas(d) == {("nuestro", "los 27 a la vez"): 27 * 31, ("nuestro", "memoria llena (queue_full)"): 27 * 5}
    assert [h for h in d["huecos_nuestros"]] == [] and v(d)[3] == "no"
    banco.tarde = [(t + 6.4, app(t + 6.4, "libro", "libro_fotografo_tarde retraso=4.43s"))]
    assert ("nuestro", "proceso tarde") in causas(corre()[1])


def test_dos_huecos_del_mismo_segundo_en_los_27_son_dos_huecos_y_no_54(corre, banco):
    t = A + 7200
    for feed in p72.FEEDS:
        for venue, activo in TODAS:
            banco.falta(feed, venue, activo, t, 60)
            banco.falta(feed, venue, activo, t + 60, 30)
    _, d = corre()
    solo_falla(d, 0)
    assert [(h["feed"], h["segundos"], len(h["series"])) for h in d["huecos_nuestros"]] == [("libro", 90, 27), ("orderflow", 90, 27)]


def test_regla_linea_cuatro_venues_en_sesenta_segundos(corre, banco):
    """12-17 16:23Z, 186 s. Tres venues, o el cuarto a 61 s, no son la linea."""
    t = A + 7200
    cuatro = ("bybit_linear", "okx_swap", "bitget_usdt", "deribit_perp")
    for venue in cuatro:
        for i, s in enumerate((50, 60, 60, 16)):
            banco.falta("orderflow", venue, "BTC", t + 60 * i, s)
    for i, venue in enumerate(cuatro):
        for r in range(3):
            banco.cae("orderflow", venue, t + 10 + 15 * i + 62 * r)
    _, d = corre()
    solo_falla(d, 0)
    assert causas(d) == {("linea", "4 o mas venues en 60 s"): 4 * 186} and d["ajeno"]["linea_s"] == 186
    banco.caidas.clear()
    for venue in cuatro[:3]:
        banco.cae("orderflow", venue, t + 10)
    assert not any(k[0] == "linea" for k in causas(corre()[1]))


@pytest.mark.parametrize("cuarto,es", [(59.9, True), (60, True), (60.1, False)])
def test_sesenta_segundos_justos_y_de_los_dos_colectores(cuarto, es):
    sucesos = {("orderflow", "okx_swap"): [(100.0, "1006")], ("libro", "okx_spot"): [(100.0, "1006")],
               ("orderflow", "bybit_spot"): [(100.0, "rechazo")], ("libro", "deribit_perp"): [(100.0 + cuarto, "silencio")]}
    assert len(p72.marca_linea(sucesos)) == (4 if es else 0)
    sucesos[("libro", "okx_swap")] = sucesos.pop(("libro", "deribit_perp"))  # el mismo venue en los dos no son dos
    assert not p72.marca_linea(sucesos)


def test_regla_linea_sin_dns(corre, banco):
    t = A + 7200
    banco.falta("libro", "okx_spot", "BTC", t, 40, motivo="la conexion se cerro")
    banco.cae("libro", "okx_spot", t + 5, "gaierror", "None")
    assert causas(corre()[1]) == {("linea", "sin DNS"): 40}


@pytest.mark.parametrize("otro_feed,dueno", [(True, "linea"), (False, "nuestro")])
def test_los_27_a_la_vez_con_los_venues_caidos_es_la_linea_solo_si_el_otro_colector_tambien_perdio(corre, banco, otro_feed, dueno):
    t = A + 7200
    for venue, activo in TODAS:
        banco.falta("orderflow", venue, activo, t, 30)
    for i, venue in enumerate(p72.VENUES):
        banco.cae("orderflow", venue, t + i)
    if otro_feed:
        banco.falta("libro", "okx_spot", "BTC", t + 60, 3, motivo="la conexion se cerro")
        banco.cae("libro", "okx_spot", t + 58)
    assert {k[0]: s for k, s in causas(corre()[1]).items()} == {dueno: 27 * 30 + 3 * otro_feed}


@pytest.mark.parametrize("ops,libro_entero,dueno", [(92_000, True, "venue"), (92_001, True, "nuestro"), (92_001, False, "venue")])
def test_regla_rafaga_binance_solo_en_order_flow(corre, banco, ops, libro_entero, dueno):
    t = A + 7200
    banco.ops[t] = ops
    banco.falta("orderflow", "binance_usdm", "BTC", t, 20)
    banco.cae("orderflow", "binance_usdm", t + 3)
    if not libro_entero:
        banco.falta("libro", "binance_usdm", "BTC", t, 1, motivo="la conexion se cerro")
        banco.cae("libro", "binance_usdm", t + 3)
    assert {k[0] for k in causas(corre()[1])} == {dueno}


@pytest.mark.parametrize("ops,dueno", [(92_000, "venue"), (92_001, "nuestro")])
@pytest.mark.parametrize("casa", p72.VENUES)
def test_f3_regla_rafaga_de_todos_los_venues(corre, banco, casa, ops, dueno):
    """Antes esta prueba decia lo contrario (solo Binance). 14 dias de produccion, 206 minutos con mas de 92,000
    operaciones, cortes 1006 vistos y esperados por azar: bitget_usdt 11 y 0.4, okx_swap 6 y 0.6, bybit 2 y 0.3
    (AUD-LG2, F3): el lector lento es el nuestro en todos."""
    t = A + 7200
    banco.ops[t] = ops
    banco.falta("orderflow", casa, "BTC", t, 20)
    banco.cae("orderflow", casa, t + 3)
    assert {k[0] for k in causas(corre()[1])} == {dueno}


@pytest.mark.parametrize("segundo,dueno", [(99.9, "nuestro"), (100, "nuestro"), (159.9, "nuestro"), (160, "venue")])
def test_f3_la_caida_que_llega_justo_detras_de_la_rafaga(corre, banco, segundo, dueno):
    """Un lector nuestro puede ir hasta REZAGO_S = 100 s tarde (P6 de aud-alg2-test.py; con 40 el borde eran 99,9 y 100)."""
    t = A + 7200
    banco.ops[t] = 400_000
    banco.falta("orderflow", "bitget_usdt", "BTC", int(t + segundo) // 60 * 60, 20)
    banco.cae("orderflow", "bitget_usdt", t + segundo)
    assert {k[0] for k in causas(corre()[1])} == {dueno}
    banco.caidas.clear()  # lo mismo, pero lo que paso no fue un corte sino que el venue se callo
    banco.silencios = [(t + segundo, app(t + segundo, "orderflow", "orderflow_silencio venue=bitget_usdt sin una operacion en 60 s"))]
    assert {k[0] for k in causas(corre()[1])} == {"venue"}


@pytest.mark.parametrize("tarde", [0, 30, 40, 45, 70, 99])
@pytest.mark.parametrize("ops,dueno", [(400_000, "nuestro"), (92_000, "venue")])
def test_l73sr_un_lector_nuestro_que_iba_tarde_no_es_culpa_del_venue(corre, banco, tarde, ops, dueno):
    """La rafaga dura un minuto y el venue corta cuando leiamos su ultimo segundo, `tarde` s despues. Faltan segundos en cada minuto
    desde ese hasta la caida: todos nuestros. Sin rafaga, la misma caida es del venue."""
    t = A + 7200
    cae = t + 59 + tarde
    banco.ops[t] = ops
    minutos = range(int(cae) // 60 * 60, int(cae) + 1, 60) if dueno == "venue" else range(t, int(cae) + 1, 60)
    for m in minutos:
        banco.falta("orderflow", "binance_spot", "BTC", m, 20)
    banco.cae("orderflow", "binance_spot", cae)
    dicho = causas(corre()[1])
    assert {quien for quien, _ in dicho} == {dueno} and sum(dicho.values()) == 20 * len(minutos), dicho


def test_l73sr_mirar_mas_minutos_no_le_quita_a_nadie_lo_que_era_nuestro(monkeypatch):
    """Dos mil casos al azar con la regla de antes (la caida y 40 s antes) y la de ahora: lo que cambia, cambia a nuestro."""
    azar, cambian = random.Random(73), 0

    def antes(c, x):
        minutos = {c.t, *(int(t - d) // 60 * 60 for t, tipo in x.suyos(c) if tipo == "1006" for d in (0, 40))}
        ops = {m: n if m in minutos else 0 for m, n in x.operaciones.items()}
        return p72.de_quien(c, dataclasses.replace(x, operaciones=ops))[0]
    for _ in range(2_000):
        c = p72.Corte("orderflow", "okx_swap", "BTC", A, 30)
        cae = A + azar.uniform(-90, 180)
        sucesos = {("orderflow", v): [(cae + azar.uniform(0, 80) * (v != "okx_swap"), azar.choice(["1006", "1006", "silencio", "limpia"]))]
                   for v in ["okx_swap", *azar.sample([v for v in p72.VENUES if v != "okx_swap"], azar.randrange(5))]}
        x = p72.Contexto(cortes={("orderflow", A): {("okx_swap", "BTC"): c}}, sucesos=sucesos, de_linea=p72.marca_linea(sucesos),
                         operaciones={A + 60 * k: azar.choice([1_000, 400_000]) for k in range(-3, 4)})
        ahora = p72.de_quien(c, x)[0]
        if ahora != antes(c, x):
            cambian += 1
            assert ahora == "nuestro"
    assert cambian > 30


@pytest.mark.parametrize("libro_pierde,dueno", [(False, "nuestro"), (True, "linea")])
def test_f3_cuatro_venues_en_una_rafaga_son_la_linea_solo_si_el_libro_tambien_perdio(corre, banco, libro_pierde, dueno):
    t = A + 7200
    banco.ops[t] = 400_000
    for ve in ("binance_usdm", "binance_spot", "bybit_linear", "okx_swap"):
        banco.falta("orderflow", ve, "BTC", t, 40)
        banco.cae("orderflow", ve, t + 10)
    if libro_pierde:
        banco.falta("libro", "okx_spot", "BTC", t + 60, 3, motivo="la conexion se cerro")
        banco.cae("libro", "okx_spot", t + 58)
    assert {k[0]: s for k, s in causas(corre()[1]).items()} == {dueno: 160 + 3 * libro_pierde}


def tarde(b: Banco, t: float) -> None:
    b.tarde.append((t, app(t, "libro", "libro_fotografo_tarde retraso=4.43s")))


@pytest.mark.parametrize("ops,como,dueno", [
    (101_131, "tarde", "nuestro"), (92_001, "tarde", "nuestro"), (92_000, "tarde", "venue"), (101_131, "ninguno", "nuestro"),
    (101_131, "invalido", "nuestro"), (101_131, "cae", "venue"), (101_131, "tarde en otro minuto", "venue")])
def test_lg2rc_f2_en_una_rafaga_un_libro_que_perdio_por_lo_nuestro_no_da_el_minuto_al_venue(corre, banco, ops, como, dueno):
    """2026-12-21 20:27Z, bitget_usdt, 101,131 operaciones, 9 s: el libro perdio algo porque nuestro proceso desperto tarde, y
    eso no dice que el venue cortara las dos conexiones. Si el libro tambien se cayo, si."""
    t = A + 7200
    banco.ops[t] = ops
    banco.falta("orderflow", "bitget_usdt", "BTC", t, 9)
    banco.cae("orderflow", "bitget_usdt", t + 3)
    if como != "ninguno":
        banco.falta("libro", "bitget_usdt", "BTC", t, 2, "source_failure" if como == "invalido" else "disconnect",
                    VACIO if como == "invalido" else "ok")
    if como.startswith("tarde"):
        tarde(banco, t + (6 if como == "tarde" else 130))
    if como in ("cae", "tarde en otro minuto"):
        banco.cae("libro", "bitget_usdt", t + 4)
    d = causas(corre()[1])
    assert sum(s for (q, por), s in d.items() if q == dueno and s >= 9) >= 9 and d.get(("venue", "se corto (1006)"), 0) == (
        0 if dueno == "nuestro" else 9 if como == "tarde" else 11)


@pytest.mark.parametrize("de_quien,dueno", [("nuestro", "nuestro"), ("suyo", "linea")])
def test_lg2rc_f2_ni_a_la_linea(corre, banco, de_quien, dueno):
    """La misma regla en el otro sitio que mira el libro: cuatro venues que caen en una rafaga son la linea si el libro perdio
    algo que no es nuestro; que nuestro fotografo despertara tarde en el minuto de al lado no lo prueba."""
    t = A + 7200
    banco.ops[t] = 400_000
    for ve in ("binance_usdm", "binance_spot", "bybit_linear", "okx_swap"):
        banco.falta("orderflow", ve, "BTC", t, 40)
        banco.cae("orderflow", ve, t + 10)
    banco.falta("libro", "okx_spot", "BTC", t + 60, 3)
    if de_quien == "nuestro":
        tarde(banco, t + 66)
    else:
        banco.cae("libro", "okx_spot", t + 58)
    d = causas(corre()[1])
    assert sum(s for (q, _), s in d.items() if q == dueno) == 163


def test_f3_sin_dns_en_una_rafaga_sigue_siendo_la_linea(corre, banco):
    t = A + 7200
    banco.ops[t] = 400_000
    banco.falta("orderflow", "binance_usdm", "BTC", t, 40)
    banco.cae("orderflow", "binance_usdm", t + 10, "gaierror", "None")
    assert causas(corre()[1]) == {("linea", "sin DNS"): 40}


def test_f3_deribit_callado_en_una_rafaga_sigue_sin_ser_de_nadie(corre, banco):
    """Sin ninguna caida, un activo de Deribit sin operaciones no es un lector lento; con ella, si."""
    t = A + 7200
    banco.ops[t] = 160_000
    banco.falta("orderflow", "deribit_perp", "ETH", t, 60)
    assert causas(corre()[1]) == {("nadie", "sin operaciones que oir"): 60}
    banco.cae("orderflow", "deribit_perp", t + 5)
    assert {k[0] for k in causas(corre()[1])} == {"nuestro"}


def test_f3_sin_la_cobertura_del_libro_no_se_sabe_si_fue_la_rafaga(corre, banco):
    banco.ops[A + 7200] = 160_000
    banco.falta("orderflow", "okx_swap", "BTC", A + 7200, 20)
    banco.cae("orderflow", "okx_swap", A + 7203)
    banco.cambia["libro_cobertura"] = lambda _: ""
    _, d = corre()
    assert [v(d)[n] for n in (1, 2, 3)] == ["no se puede contestar"] * 3


def test_f3_sin_el_diario_no_se_sabe_si_fue_la_rafaga_o_la_linea(corre, banco):
    """La regla mira que NO se cayera el DNS ni otros tres venues: sin el diario no es un NO seguro, es que no se sabe."""
    for i in range(4):
        banco.ops[A + 7200 + 60 * i] = 160_000
        banco.falta("orderflow", "okx_swap", "BTC", A + 7200 + 60 * i, 60)
    banco.cae("orderflow", "okx_swap", A + 7203)
    solo_falla(corre()[1], 1)
    (banco.d / "caidas.rc").write_text("255")
    _, d = corre()
    assert {n for n, x in v(d).items() if x == "no se puede contestar"} == {1, 2, 3} and "no" not in v(d).values()
    assert causas(d) == {("sin saber", "falta la fuente que lo diria"): 240}


def test_regla_libro_invalido_con_la_conexion_viva_siete_horas(corre, banco):
    """12-17 23:49:49Z, coinbase_spot ETH: fila 1123156 de 23:50 a 06:54, 0 s de 60; acaba cuando cae el socket."""
    t = A + 7200
    banco.falta("libro", "coinbase_spot", "ETH", t, 11, "source_failure", VACIO)
    for i in range(1, 424):
        banco.falta("libro", "coinbase_spot", "ETH", t + 60 * i, 60, None)
    banco.hueco("libro", "coinbase_spot", "ETH", t + 60, t + 424 * 60, "disconnect",
                f"libro: minuto con 0 s de 60 con libro valido de coinbase_spot ({VACIO})")
    banco.falta("libro", "coinbase_spot", "ETH", t + 424 * 60, 42, motivo=VACIO)
    banco.cae("libro", "coinbase_spot", t + 424 * 60 + 41)
    _, d = corre()
    assert {n for n, x in v(d).items() if x == "no"} == {1, 2, 3}  # y son el 1.09 % de su dia
    assert d["condiciones"][0]["cifra"] == "7 h 3 min" and causas(d)[("venue", "se corto (1006)")] == 42


@pytest.mark.parametrize("error,code,causa", [
    ("ConnectionClosedError", "1006", "se corto (1006)"), ("ConnectionRefusedError", "None", "no acepta la conexion"),
    ("InvalidStatus", "None", "no acepta la conexion"), ("TimeoutError", "None", "no acepta la conexion"),
    ("ConnectionClosedOK", "1000", "cerro la conexion"), ("OSError", "None", None), ("ConnectionClosedError", "1011", None)])
def test_regla_venue_un_venue_solo(corre, banco, error, code, causa):
    """12-21 17:34:40Z: orderflow_disconnected venue=binance_usdm code=1006 -> fila 1191734, 56 s de 60."""
    t = A + 7200
    banco.falta("orderflow", "binance_usdm", "BTC", t, 4)
    banco.cae("orderflow", "binance_usdm", t + 40, error, code)
    _, d = corre()
    assert causas(d) == {("venue", causa) if causa else ("nuestro", "sin clasificar"): 4}
    assert ("Binance" in d["ajeno"]["casas_pct"]) == bool(causa)


def test_regla_venue_en_silencio_se_dice_despues(corre, banco):
    """El order flow cierra el tramo en la ultima operacion y lo dice 60 s mas tarde."""
    t = A + 7200
    for a in p72.ACTIVOS:
        banco.falta("orderflow", "bybit_spot", a, t, 30)
        banco.falta("orderflow", "bybit_spot", a, t + 60, 33)
    banco.silencios = [(t + 90, app(t + 90, "orderflow", "orderflow_silencio venue=bybit_spot bybit_spot sin una operacion en 60 s"))]
    assert causas(corre()[1]) == {("venue", "en silencio"): 3 * 63}


@pytest.mark.parametrize("segundo,dueno", [(-91, "nuestro"), (-90, "venue"), (59.9, "venue"), (60, "nuestro")])
def test_que_tan_lejos_llega_una_caida(corre, banco, segundo, dueno):
    t = A + 7200
    banco.falta("orderflow", "okx_spot", "BTC", t, 4)
    banco.cae("orderflow", "okx_spot", t + segundo)
    assert {k[0] for k in causas(corre()[1])} == {dueno}


def test_regla_deribit_sin_operaciones_no_es_de_nadie_y_se_dice(corre, banco, texto):
    """Deribit ETH, 60 s sin una operacion: 47 de 48 minutos tenian el libro entero."""
    t = A + 7200
    for i in range(4):
        banco.falta("orderflow", "deribit_perp", "ETH", t + 60 * i, 60)
    _, d = corre()
    solo_falla(d, 0)
    assert causas(d) == {("nadie", "sin operaciones que oir"): 240}
    assert any("nadie" in ln for ln in texto("--detalle")[1])
    banco.falta("libro", "deribit_perp", "ETH", t, 1)  # si su libro tampoco esta entero, no se sabe: nuestro
    assert causas(corre()[1])[("nuestro", "sin clasificar")] == 61
    banco.faltas = {("orderflow", "okx_spot", "ETH", t): 60}  # y fuera de Deribit no se midio
    assert causas(corre()[1]) == {("nuestro", "sin clasificar"): 60}


def test_lo_que_nadie_sabe_explicar_es_nuestro(corre, banco):
    for i in range(4):
        banco.falta("orderflow", "okx_spot", "BTC", A + 7200 + 60 * i, 60, None)
    _, d = corre()
    solo_falla(d, 1)
    assert causas(d) == {("nuestro", "sin clasificar"): 240}


def test_las_reglas_son_estas_y_cada_una_trae_su_ejemplo():
    assert [(d, f.__name__) for d, f in p72.REGLAS] == [
        ("nuestro", "es_parada"), ("nuestro", "es_memoria_llena"), ("nuestro", "es_proceso_tarde"),
        ("nuestro", "es_todos_a_la_vez"), ("nuestro", "es_salto"), ("nadie", "es_sin_operaciones"), ("nuestro", "es_rafaga"),
        ("linea", "es_linea"), ("nuestro", "es_libro_invalido"), ("venue", "es_venue")]
    assert all(re.search(r"12-\d\d|\d+ de esos \d+", f.__doc__) for _, f in p72.REGLAS)


def test_lo_ajeno_se_imprime_aunque_todo_este_bien(texto, banco):
    t = A + 7200
    for i in range(200):
        for a in p72.ACTIVOS:
            banco.falta("orderflow", "binance_usdm", a, t + 60 * i, 60)
        banco.cae("orderflow", "binance_usdm", t + 60 * i)
    banco.ajenos = [
        {"feed": "long_short_ratio", "clase": "cadence", "prueba": "missing_interval", "estado": "unrecoverable", "n": 9, "datos": 31, "mayor": 1500},
        {"feed": "ohlcv_1min", "clase": "cadence", "prueba": "missing_interval", "estado": "recovered", "n": 1, "datos": 5, "mayor": 300},
        {"feed": "derivados", "clase": "event_stream", "prueba": "source_failure", "estado": "unrecoverable", "n": 2, "datos": 0, "mayor": 700}]
    rc, out = texto("--detalle")
    assert rc == 0
    assert out[2] == ("Ajeno, aparte: Binance 1.54 %, línea 0 s, proveedor 31 datos sin enviar. Sin tarea: ningún control rojo.")
    assert any("derivados" in ln and "la mayor 11 min" in ln for ln in out) and any("venue: 1.54 %" in ln and "del volumen" in ln for ln in out)


# ---------------------------------------------------------------- la poda del libro
def test_un_minuto_completo_que_ya_se_podo_no_falta(corre, banco):
    """libro_cobertura guarda los minutos completos 3 dias y los incompletos siempre: con el fin de la ventana hace 10 min,
    los 10 primeros ya no tienen fila. Los que un hueco declara si faltan."""
    podado = A + 600
    filas = [{**f, "ant": None if f["t"] <= podado else f["ant"], "t": max(f["t"], podado), "entero": podado}
             for f in (json.loads(x) for x in _limpia(banco, "libro"))]
    banco.cambia["libro_cobertura"] = lambda _: sql(filas)
    solo_falla(corre()[1], 0)
    for i in range(4):
        banco.hueco("libro", "okx_spot", "BTC", A + 60 * i, A + 60 * i + 60, "collector_outage", "libro: el servicio no corria")
    _, d = corre()
    solo_falla(d, 1)
    assert causas(d) == {("nuestro", "servicio parado o arrancando"): 240}
    filas[:] = [{**f, "entero": A} for f in filas]  # si hay un completo mas viejo, no fue la poda: faltan
    assert causas(corre()[1])[("nuestro", "servicio parado o arrancando")] == 27 * 600


def _limpia(banco: Banco, feed: str) -> list[str]:
    return [ln for ln in sql(banco._cobertura(feed)).splitlines() if '"fin"' not in ln]


# ---------------------------------------------------------------- F1 · lo que no tiene ni una fila no se podo: falta
def _peor(d: dict, n: int) -> str:
    return d["condiciones"][n - 1]["peor"]


@pytest.mark.parametrize("feed", p72.FEEDS)
def test_f1_un_feed_sin_una_fila_en_72_h_es_un_no_con_su_nombre(corre, banco, feed):
    banco.cambia[f"{feed}_cobertura"] = lambda _: sql([])
    rc, d = corre()
    assert rc == 1 and {n for n, x in v(d).items() if x == "no"} == {1, 2, 3} and d["condiciones"][0]["cifra"] == "72 h 0 min"
    assert _peor(d, 1) == _peor(d, 2) == f"{feed}_cobertura: nada en la ventana, ninguna de sus 27 series"
    banco.cambia[f"{feed}_cobertura"] = lambda _: sql([], None)  # y aunque la tabla no tenga ninguna de ninguna fecha
    assert {n for n, x in v(corre()[1]).items() if x == "no"} == {1, 2, 3}


@pytest.mark.parametrize("venue,activo", TODAS)
def test_f1_cada_una_de_las_27_series(corre, banco, venue, activo):
    """En la cobertura de cada feed y en la cinta: la que no se ve es un NO y se dice cual."""
    for feed, otra in (("libro", "orderflow"), ("orderflow", "libro")):
        banco.cambia = {f"{feed}_cobertura": lambda _, f=feed: sql(
            [x for x in banco._cobertura(f) if (x["venue"], x["symbol"]) != (venue, activo)])}
        _, d = corre()
        assert {n for n, x in v(d).items() if x == "no"} == {1, 2, 3}
        assert _peor(d, 1) == f"{feed}_cobertura: nada en la ventana de {venue} {activo}" and otra not in _peor(d, 1)
        assert causas(d) == {("nuestro", "servicio parado o arrancando"): 72 * 3600}
    banco.cambia, banco.sin_cinta = {}, {(venue, activo)}
    _, d = corre()
    solo_falla(d, 3)
    assert _peor(d, 3) == f"operaciones: nada en la ventana de {venue} {activo}"


def test_f1_un_venue_entero_se_nombra_una_vez_y_una_serie_suelta_con_su_activo(corre, banco):
    fuera = {("okx_spot", a) for a in p72.ACTIVOS} | {("deribit_perp", "SOL")}
    banco.cambia["libro_cobertura"] = lambda _: sql([x for x in banco._cobertura("libro") if (x["venue"], x["symbol"]) not in fuera])
    assert _peor(corre()[1], 1) == "libro_cobertura: nada en la ventana de okx_spot, deribit_perp SOL"


@pytest.mark.parametrize("fuente,n", [("ohlcv", 3), ("orderflow_tamano_hecha", 6), ("orderflow_minuto_hecha", 6), ("daily_session_agg", 6)])
def test_f1_la_misma_regla_en_las_demas_tablas_con_series(corre, banco, fuente, n):
    entera = {"ohlcv": "velas", "orderflow_tamano_hecha": "tamano", "orderflow_minuto_hecha": "minuto", "daily_session_agg": "diaria"}
    banco.cambia[fuente] = lambda _: sql([])
    _, d = corre()
    solo_falla(d, n)
    assert _peor(d, n) == f"{fuente}: nada en la ventana, ninguna de sus 3 series"
    banco.cambia.clear()
    atributo = entera[fuente]
    if fuente == "ohlcv":
        banco.velas = {k: x for k, x in banco.velas.items() if k[0] != "ETH"}
    else:
        setattr(banco, atributo, [f for f in getattr(banco, atributo) if f["symbol"] not in ("ETH", "ETHUSDT_PERP.A")])
    _, d = corre()
    solo_falla(d, n)
    assert _peor(d, n) == f"{fuente}: nada en la ventana de ETH"


def test_f1_toda_fuente_con_series_esta_en_la_regla():
    """La regla es una y va por FUENTES: series declaradas menos vistas. Una fila repetida o en otro orden no la cambia."""
    for f, x in p72.FUENTES.items():
        filas = [{"venue": s[0], "symbol": s[1], "n": 5} if isinstance(s, tuple) else {"symbol": s} for s in x.series]
        assert p72.mudas(f, filas) == p72.mudas(f, filas[::-1] + filas) == [] and p72.mudas(f, []) == list(x.series)
        for i, s in enumerate(x.series):
            assert p72.mudas(f, filas[:i] + filas[i + 1:]) == [s]
        assert bool(x.series) == bool(x.juzga) and set(x.juzga) <= set(x.condiciones)


@pytest.mark.parametrize("feed", p72.FEEDS)
def test_f1_lo_podado_acaba_en_lo_que_la_tabla_guarda_mas_dos_horas(feed):
    """El borde, al minuto: sin ningun minuto completo a la vista solo pudo podarse lo de antes de ahora - lo que guarda + 2 h."""
    guarda = {"libro": 3 * DIA, "orderflow": 30 * DIA}[feed]
    ahora = A + guarda - 7200 + 600  # el borde cae en A + 600
    filas = [{"venue": ve, "symbol": a, "t": B - 60, "s": 0, "ant": None, "sig": None, "entero": None} for ve, a in TODAS]
    faltan = [c.t for c in p72.cortes_de(feed, filas, A, B, {}, ahora) if (c.venue, c.activo) == TODAS[0]]
    assert faltan == list(range(A + 600, B, 60))
    faltan = [c.t for c in p72.cortes_de(feed, filas, A, B, {}, ahora + 1) if (c.venue, c.activo) == TODAS[0]]
    assert faltan[0] == A + 660  # un segundo mas tarde, el minuto A + 600 ya pudo podarse
    filas = [{**f, "entero": A + 300} for f in filas]  # manda el mas viejo de los dos
    assert min(c.t for c in p72.cortes_de(feed, filas, A, B, {}, ahora)) == A + 300
    assert min(c.t for c in p72.cortes_de(feed, [{**f, "entero": A + 900} for f in filas], A, B, {}, ahora)) == A + 600


def test_f1_lo_que_guarda_cada_tabla_es_lo_de_la_app():
    from app.config import Settings
    campos = {"libro": "LIBRO_RETENTION_DAYS", "orderflow": "ORDERFLOW_CELL_RETENTION_DAYS"}
    assert {f: Settings.model_fields[c].default * DIA for f, c in campos.items()} == p72.GUARDA_S


def test_f1_una_moneda_sin_velas_un_dia_no_pesa_cero(corre, banco):
    """Sin una vela de ETH en su dia, lo que falta de ETH pudo pasar del tope: no se puede contestar."""
    banco.velas = {k: x for k, x in banco.velas.items() if k[0] != "ETH" or k[1] >= A + DIA}
    for i in range(170):
        for ve in p72.VENUES[:4]:
            banco.falta("libro", ve, "ETH", A + 7200 + 120 * i, 60, "source_failure", VACIO)
    _, d = corre()
    assert v(d)[3] == "no se puede contestar" and "faltan velas" in _peor(d, 3)


# ---------------------------------------------------------------- lo que no se puede contestar
# Lo que da cada fuente de p72.FUENTES en el banco, y que condiciones se quedan sin contestar sin ella. Una fuente nueva
# sin su fila aqui tira test_6_cada_fuente_tiene_su_caso_y_se_pide_una_vez.
CONSULTAS = {"libro_cobertura": {1, 2, 3}, "orderflow_cobertura": {1, 2, 3}, "operaciones": {1, 2, 3}, "data_gap": {1, 2, 3},
             "ohlcv": {3}, "orderflow_minuto": {3}, "data_gap_otros": set(), "orderflow_tamano_hecha": {6},
             "orderflow_minuto_hecha": {6}, "daily_session_agg": {6}, "derivados": {1}}
ORDENES = {"alcance_colectores": ("alcance_colectores", {1, 2, 3}), "diario_disconnected": ("caidas", {1, 2, 3}),
           "diario_silencio": ("silencios", {1, 2, 3}), "diario_fotografo": ("tarde", {1, 2, 3}),
           "alcance_systemd": ("alcance_systemd", {4}), "diario_systemd": ("unidades", {4}), "activas": ("activas", {4}),
           "alcance_copia": ("alcance_copia", {7}), "diario_copia": ("copia", {7})}
CASOS = {f: (f, suyas) for f, suyas in CONSULTAS.items()} | ORDENES
CORTES = {"vacia": lambda t: "", "sin_fin": lambda t: "".join(t.splitlines(True)[:-1]) or "", "a_media_linea": lambda t: t[: len(t) * 2 // 3],
          "le_falta_una": lambda t: "".join(t.splitlines(True)[1:]) if t.count("\n") > 1 else "[]\n" + t,
          "filtro": lambda t: t[:80] + "\n[CORTADO: 8000 bytes de 90000. Acota la consulta; no pongas TODO=1 por inercia]\n"}


@pytest.mark.parametrize("como", CORTES)
@pytest.mark.parametrize("fuente", CONSULTAS)
def test_una_consulta_vacia_o_cortada_no_es_un_si(corre, banco, fuente, como):
    banco.cambia[fuente] = CORTES[como]
    rc, d = corre()
    assert {n for n, x in v(d).items() if x != "si"} == CONSULTAS[fuente] and rc == 2
    assert set(v(d).values()) <= {"si", "no se puede contestar"} and d["sin_leer"]
    assert fuente != "data_gap_otros" or d["ajeno"]["proveedor_datos"] is None


def test_6_cada_fuente_tiene_su_caso_y_se_pide_una_vez(corre, banco):
    """Los casos de abajo salen de p72.FUENTES: la que se anada sin decir aqui que da, o que se lea sin declararla, falla."""
    assert {f: set(x.condiciones) for f, x in p72.FUENTES.items()} == {f: suyas for f, (_, suyas) in CASOS.items()}
    solo_falla(corre()[1], 0)
    assert sorted((banco.d / "llamadas").read_text().split()) == sorted(x for x, _ in CASOS.values())
    with pytest.raises(LookupError, match="no esta en FUENTES"):
        p72.Canal().sql("otra_tabla", "SELECT 1")
    with pytest.raises(LookupError, match="no esta en FUENTES"):
        p72.Canal().diario("otro diario", "-u", "nginx")


MALAS = {"vacia": lambda t: "", "cortada": lambda t: t[: len(t) * 2 // 3].rstrip("\n"), "filtro": CORTES["filtro"], "rc": str, "tarde": str}


@pytest.mark.parametrize("como", MALAS)
@pytest.mark.parametrize("fuente", p72.FUENTES)
def test_6_vacia_cortada_o_tarde_nunca_es_un_si(corre, texto, banco, monkeypatch, fuente, como):
    """La regla general (punto 6): sea cual sea la fuente, no se puede contestar o NO; y se dice cual fue."""
    doble, suyas = CASOS.get(fuente, (fuente, set()))
    banco.cambia[doble] = MALAS[como]
    if como == "rc":  # la respuesta entera, pero prod o prodsql dicen que no lo esta
        (banco.d / f"{doble}.rc").write_text("6")
    if como == "tarde":
        monkeypatch.setattr(p72, "LLAMADA_S", 2)
        (banco.d / f"{doble}.lento").touch()
    rc, d = corre()
    assert rc == 2 and d["veredicto"] == "no se puede contestar"
    assert {n for n, x in v(d).items() if x != "si"} >= suyas and any(x.startswith(fuente) for x in d["sin_leer"])
    if como != "tarde":
        assert {n for n, x in v(d).items() if x != "si"} == suyas and len(d["sin_leer"]) == 1
        _, out = texto()
        assert out[0].startswith("PUERTA 72 h: NO SE PUEDE CONTESTAR") and any(fuente in ln for ln in out[3:])


@pytest.mark.parametrize("queja", ["Journal file /var/log/journal/0a1b/system@0006.journal is truncated, ignoring file.",
                                   "Hint: You are currently not seeing messages from other users and the system."])
@pytest.mark.parametrize("fuente", [f for f in p72.FUENTES if f.startswith(("alcance_", "diario_"))])
def test_6_el_journal_que_se_queja_no_esta_entero(corre, banco, fuente, queja):
    """prod une el stderr de la orden: la queja llega entre las lineas buenas, delante, en medio o detras."""
    doble, suyas = CASOS[fuente]
    dos = linea(A + 60, "x[1]", "un mensaje") + linea(A + 61, "x[1]", "y otro")
    sigue = " " * 26 + "Journal file dentro de un mensaje de varias lineas is truncated\n"
    for i in range(3):
        partes = dos.splitlines(True)
        banco.cambia[doble] = lambda t, p=partes, i=i: t.replace(NADA, "") + "".join([*p[:i], queja + "\n", *p[i:]])
        rc, d = corre()
        assert rc == 2 and {n for n, x in v(d).items() if x == "no se puede contestar"} == suyas
        assert d["sin_leer"] == [f"{fuente}: {queja}"]
    banco.cambia[doble] = lambda t: t.replace(NADA, "") + dos + sigue  # con sangria, es del mensaje de arriba
    solo_falla(corre()[1], 0)


def _apartado(t0: float | None) -> str:
    """La queja de journalctl por un fichero que journald aparto a esa hora (None: roto sin que lo apartara, con una hora vieja y sin «~»)."""
    nombre = "system@0005000000000000-e42a5296eef87bc9.journal" if t0 is None else f"system@{int(t0 * 1e6):016x}-e42a5296eef87bc9.journal~"
    return f"Journal file /var/log/journal/0a1b/{nombre} is truncated, ignoring file."


@pytest.mark.parametrize("fuente", [f for f in p72.FUENTES if f.startswith(("alcance_", "diario_"))])
def test_lg2rc_n2_un_fichero_apartado_antes_de_lo_que_se_pide_no_quita_nada(corre, banco, fuente):
    """El nombre trae la hora en que journald lo aparto: lo de dentro es de antes. Dentro de lo que se pide, o sin esa hora, si falta."""
    doble, suyas = CASOS[fuente]
    dos = linea(A + 60, "x[1]", "un mensaje") + linea(A + 61, "x[1]", "y otro")
    for t0, calla in ((A - 40 * 86400, True), (A - p72.VUELTA_S - 1, True), (B - 60, False), (None, False)):
        queja = _apartado(t0)
        banco.cambia[doble] = lambda t, q=queja: t.replace(NADA, "") + dos + q + "\n"
        rc, d = corre()
        if calla:
            solo_falla(d, 0)
        else:
            assert rc == 2 and {n for n, x in v(d).items() if x == "no se puede contestar"} == suyas
            assert d["sin_leer"] == [f"{fuente}: {queja}"[:len(fuente) + 122]]


@pytest.mark.parametrize("hace", [p72.REINTENTO_S + 60, p72.ORDEN_S])
def test_lg2rc_n2_lo_que_queda_es_la_condicion_4_y_no_se_puede_contestar(corre, banco, texto, hace):
    """Un corte de luz justo antes de la ventana, visto por TODAS las lecturas a la vez: las demas condiciones contestan. De las unidades
    faltan los minutos que dicen si un arranque fue ordenado. Con uno mas viejo la puerta contesta (CAB-2, tests/test_cab2_journal.py)."""
    for fuente in p72.FUENTES:
        if fuente.startswith(("alcance_", "diario_")):
            banco.cambia[CASOS[fuente][0]] = lambda t: t.replace(NADA + "\n", "") + (NADA + "\n" if NADA in t else "") + _apartado(A - hace) + "\n"
    rc, d = corre()
    assert rc == 2 and d["veredicto"] == "no se puede contestar"
    assert {n: x for n, x in v(d).items() if x != "si"} == {4: "no se puede contestar"}
    assert len(d["sin_leer"]) == 1 and d["sin_leer"][0].startswith("diario_systemd: Journal file ")
    assert any("diario_systemd" in ln for ln in texto()[1][3:])


def test_6_por_el_prod_de_verdad(prod, monkeypatch):  # noqa: F811
    """harness/bin/prod con un ssh de mentira: la respuesta entera acaba en su salto de linea y vale; la cortada, no."""
    for n, dice in (("journalctl", "-- No entries --"), ("systemctl", "\n".join(["active"] * 10 + ["failed"]))):
        f = prod.dir / "falso" / n
        f.write_text(f"#!/bin/sh\nprintf '%s\\n' '{dice}'\nexit 3\n")
        f.chmod(0o755)
    for k, x in {"PATH": f"{prod.dir / 'falso'}:{os.environ['PATH']}", "BANCO": str(prod.dir)}.items():
        monkeypatch.setenv(k, x)
    monkeypatch.setenv("PUERTA72_PROD", str(prod.bin / "prod"))
    canal = p72.Canal()
    assert canal.diario("diario_silencio", "-u", "x") == []
    assert canal.activas("activas") == {**dict.fromkeys(p72.UNIDADES, "active"), "nginx": "failed"}
    for corta in (0, 5, 40):
        monkeypatch.setenv("CORTA", str(corta))
        for pide in (lambda: canal.diario("diario_silencio", "-u", "x"), lambda: canal.activas("activas")):
            with pytest.raises(p72.SinRespuesta):
                pide()


@pytest.mark.parametrize("vela,con", [(900, "si"), (901, "no se puede contestar")])
def test_6_un_minuto_a_medias_de_binance_sin_su_parte_no_pesa_solo_sus_segundos(corre, banco, vela, con):
    """12-21 17:34Z: 56 s de 60 y faltaba mas de la mitad. Sin orderflow_minuto de ese minuto, a lo mas, todo."""
    banco.velas = {k: 0 for k in banco.velas}
    for d in range(3):
        banco.velas[("BTC", A + d * DIA)] = 10_000
    t = A + 6000
    banco.velas[("BTC", A)], banco.velas[("ETH", t)] = 10_000 - vela, vela
    banco.falta("orderflow", "binance_usdm", "ETH", t, 4)
    _, d = corre()
    solo_falla(d, 3 if con != "si" else 0, con)
    banco.medido = [{"symbol": "ETH", "t": t, "parte": 56 / 60}]
    solo_falla(corre()[1], 0)


def test_6_la_cola_de_un_minuto_que_no_cupo_no_es_cero(corre, banco):
    """P22 de aud-alg2-test.py: el minuto tirado no trae cuenta; los que alargan su fila, a lo mas, todas."""
    banco.ops = {A + i * DIA: 1_000_000 for i in range(3)}
    motivo = "orderflow: el minuto no cupo en la memoria (MINUTOS_TOPE)"
    banco.hueco("orderflow", "binance_usdm", "BTC", A + 60, A + 600, "queue_full", motivo, cola=10_000)
    solo_falla(corre()[1], 0)
    banco.huecos[0]["cola"] = 10_001
    solo_falla(corre()[1], 3, "no se puede contestar")


@pytest.mark.parametrize("fuente,suyas", [("caidas", {1, 2, 3}), ("silencios", {1, 2, 3}), ("tarde", {1, 2, 3}), ("unidades", {4}),
                                          ("copia", {7}), ("alcance", {1, 2, 3, 4, 7}), ("ohlcv", {3}), ("daily_session_agg", {6})])
def test_un_canal_que_falla(corre, banco, fuente, suyas):
    (banco.d / f"{fuente}.rc").write_text("255")
    _, d = corre()
    assert {n for n, x in v(d).items() if x == "no se puede contestar"} == suyas and "no" not in v(d).values()


@pytest.mark.parametrize("nombre,n", [("healthz-serie.jsonl", 5), ("copia-fuera.tsv", 8), ("noche", 9), ("lista", 9)])
@pytest.mark.parametrize("vacio", [False, True])
def test_un_fichero_que_falta_o_esta_vacio(banco, capsys, nombre, n, vacio):
    banco.escribe()
    f = banco.tmp / "lista.tsv" if nombre == "lista" else banco.estado / nombre
    if nombre == "noche":
        for x in f.iterdir():
            x.unlink()
        if not vacio:
            f.rmdir()
    elif vacio:
        f.write_text("")
    else:
        f.unlink()
    rc = p72.main(banco.args("--json"), AHORA)
    d = json.loads(capsys.readouterr().out)
    if nombre == "lista" and vacio:
        assert rc == 0  # una lista vacia es una respuesta: ninguno explicado
    else:
        assert rc == 2
        solo_falla(d, n, "no se puede contestar")


def test_una_tabla_que_no_llega_72_h_atras(corre, banco):
    for fuente, suyas in (("libro_cobertura", {1, 2, 3}), ("ohlcv", {3}), ("data_gap", {1, 2, 3}), ("derivados", {1})):
        banco.cambia = {fuente: lambda t: t.replace(f'"desde": {A - DIA}', f'"desde": {A}')}
        assert set(v(corre()[1]).values()) == {"si"}
        for desde in (A + 60, "null"):
            banco.cambia = {fuente: lambda t, d=desde: t.replace(f'"desde": {A - DIA}', f'"desde": {d}')}
            _, d = corre()
            assert {n for n, x in v(d).items() if x == "no se puede contestar"} == suyas


def test_un_diario_que_no_llega_72_h_atras(corre, banco):
    banco.cambia["alcance"] = lambda t: NADA
    _, d = corre()
    assert {n for n, x in v(d).items() if x == "no se puede contestar"} == {1, 2, 3, 4, 7}
    assert any("no llega a 25-12 10:00" in x for x in d["sin_leer"])


def test_sin_diario_lo_seguro_sigue_siendo_un_no(corre, banco):
    """Un hueco que seguro es nuestro ya falla aunque el diario no conteste; el que no se sabe, no se puede contestar."""
    (banco.d / "caidas.rc").write_text("255")
    for i in range(4):
        banco.falta("libro", "okx_spot", "BTC", A + 7200 + 60 * i, 60)
    solo = v(corre()[1])
    assert solo[1] == "no se puede contestar" and solo[2] == "no se puede contestar"
    for i in range(4):
        banco.falta("libro", "okx_spot", "ETH", A + 7200 + 60 * i, 60, "collector_outage")
    rc, d = corre()
    assert rc == 1 and v(d)[1] == "no" and v(d)[2] == "no se puede contestar"


def test_un_no_y_un_no_se_sabe_es_un_no(corre, banco):
    (banco.d / "copia.rc").write_text("6")
    banco.noches["2026-12-27"].append(("K99-x", "ROJO"))
    rc, d = corre()
    assert rc == 1 and v(d)[7] == "no se puede contestar" and v(d)[9] == "no"


def test_un_canal_colgado_no_pasa_de_su_plazo(banco, corre, monkeypatch):
    monkeypatch.setattr(p72, "LLAMADA_S", 0.5)
    (banco.d / "ohlcv.lento").touch()
    _, d = corre()
    solo_falla(d, 3, "no se puede contestar")
    monkeypatch.setattr(p72, "TOTAL_S", 0.0)
    t0 = time.monotonic()
    _, d = corre()
    assert time.monotonic() - t0 < 5 and {n for n, x in v(d).items() if x == "si"} == {5, 8, 9}
    assert p72.LLAMADA_S < 60 and p72.CONSULTA_MS == 9500


# ---------------------------------------------------------------- F5 · los siete mutantes que aflojaban y vivian (AUD-LG2)
def test_f5_m05_la_cinta_de_una_fila_que_empezo_antes_de_la_ventana_no_se_reparte(corre, banco):
    banco.ops = {A + i * DIA: 1_000_000 for i in range(3)}
    banco.hueco("orderflow", "binance_usdm", "BTC", A - 60, A + 60, "queue_full", "orderflow: 40000 operaciones sin cinta o grande (x)", cola=0)
    solo_falla(corre()[1], 3, "no se puede contestar")


def test_f5_m06_lo_medido_no_baja_de_los_segundos_declarados(corre, banco):
    t = A + 6000
    banco.falta("orderflow", "binance_usdm", "BTC", t, 60, "collector_outage")
    banco.velas = {k: 0 for k in banco.velas}
    for d in range(3):
        banco.velas[("BTC", A + d * DIA)] = 1000
    banco.velas[("BTC", t)] = 1000
    banco.medido = [{"symbol": "BTC", "t": t, "parte": 1.0}]
    _, d = corre()
    solo_falla(d, 3)
    assert d["condiciones"][2]["datos"]["pct"] > 1


def test_f5_m09_el_resumen_de_la_noche_tiene_que_cuadrar_con_sus_filas(corre, banco, monkeypatch):
    tabla = banco._tabla
    monkeypatch.setattr(banco, "_tabla", lambda f: tabla(f).replace("# resumen ", "# resumen 1"))
    solo_falla(corre()[1], 9, "no se puede contestar")


def test_f5_m15_el_proceso_tarde_empezo_a_perder_antes_de_decirlo(corre, banco):
    """Lo dice a los 61 s del minuto y con 4.43 s de retraso: el minuto que perdio es el anterior."""
    t = A + 7200
    banco.falta("libro", "okx_spot", "BTC", t, 5)
    banco.tarde = [(t + 61, app(t + 61, "libro", "libro_fotografo_tarde retraso=4.43s"))]
    assert causas(corre()[1]) == {("nuestro", "proceso tarde"): 5}


def test_f5_m17_un_simbolo_que_falta_en_healthz_es_nuestro(corre, banco):
    _serie(banco, 100, 131, SIN_VELA.replace('"missing_symbols": []', '"missing_symbols": ["BTCUSDT_PERP.A"]'))
    solo_falla(corre()[1], 5)


def test_f5_m21_una_sesion_sin_su_fila_no_esta_hecha(corre, banco):
    banco.diaria = [f for f in banco.diaria if f["dia"] != "2026-12-27"]
    _, d = corre()
    solo_falla(d, 6)
    assert d["condiciones"][5]["datos"]["faltan"] == [f"{x} sesión 27-12 sin fila" for x in p72.ACTIVOS]


def test_f5_una_parada_vale_para_un_arranque_y_no_para_el_siguiente(corre, banco):
    """El septimo: tras un reinicio ordenado, otro arranque sin su parada no lo ordeno nadie."""
    t = A + 9000
    banco.unidades = [*ciclo(A + 6000, "coinalyze-ws"), (t, linea(t, "systemd[1]", "Started coinalyze-ws.service - Coinalyze."))]
    _, d = corre()
    solo_falla(d, 4)
    assert d["condiciones"][3]["datos"] == {"solos": [[t, "coinalyze-ws", "arrancó sin una parada ordenada a la vista"]], "ordenados": 1, "sabe_desde": d["condiciones"][3]["datos"]["sabe_desde"]}


# ---------------------------------------------------------------- tarde, repetido y desordenado
def test_lo_desordenado_y_lo_repetido_da_lo_mismo(corre, banco):
    _despliegue(banco, A + 6000)
    stuck(banco, A + 90_000, 60, 60, 30)
    banco.falta("orderflow", "binance_usdm", "BTC", A + 50_000, 4)
    banco.cae("orderflow", "binance_usdm", A + 50_010)
    _, bien = corre()

    def revuelve(t: str) -> str:
        *filas, fin = t.splitlines()
        filas = filas + filas[: len(filas) // 2]
        random.Random(7).shuffle(filas)
        return "".join(x + "\n" for x in [*filas, json.dumps({**json.loads(fin), "fin": len(filas)})])

    banco.cambia = {f: revuelve for f in CONSULTAS if f not in ("data_gap_otros",)}
    banco.caidas *= 2
    banco.serie = banco.serie[::-1] + banco.serie[:50]
    banco.fuera = banco.fuera * 2
    assert corre()[1] == bien


def test_hasta_no_puede_ser_lo_que_aun_se_escribe(banco, capsys):
    banco.escribe()
    with pytest.raises(SystemExit) as e:
        p72.main(["--hasta", "2026-12-28T10:01", *banco.args()[2:]], B + 600)
    assert e.value.code == 2 and "28-12 10:00" in capsys.readouterr().err
    assert p72.main(["--hasta", "2026-12-28T10:00", *banco.args()[2:]], B + 600) == 0  # sin zona: CDMX
    assert p72.main(banco.args()[2:], B + 659) == 0  # sin --hasta: hace diez minutos, al minuto
    assert all("Desde el 25-12 10:00 hasta el 28-12 10:00" in ln for ln in capsys.readouterr().out.splitlines()[::3])


# ---------------------------------------------------------------- como llega a produccion
def test_una_consulta_por_llamada_sin_comillas_ni_barras_y_con_su_tope(corre, banco):
    corre()
    lineas = (banco.d / "argv").read_text(encoding="utf-8").splitlines()
    ordenes = [(int(n), x) for n, x in zip(lineas[::2], lineas[1::2], strict=True)]
    for _, x in ordenes:
        assert not set("'\"|`\\&") & set(x), x
        assert x.startswith("SET ") or not set("<>;$") & set(x), x  # la orden de prod la lee una shell
    sqls = [x for n, x in ordenes if x.startswith("SET ")]
    assert len(sqls) == 11 and all(n == 1 and x.count(";") == 2 and x.startswith("SET statement_timeout=9500; SET jit=off; ")
                                   for n, x in ordenes if x.startswith("SET "))
    assert not any(re.search(r"\b(insert|update|delete|create|drop|truncate|alter|copy)\b", x, re.I) for x in sqls)
    otras = [x for _, x in ordenes if x not in sqls]
    assert sum(x.startswith("systemctl is-active coinalyze-api.service ") for x in otras) == 1 and len(ordenes) <= 20
    assert all(x.startswith("journalctl --no-pager ") and " -q " not in x for x in otras if not x.startswith("systemctl is-active "))
    ventana = re.compile(rf">= to_timestamp\({A}\) AND \S+ < to_timestamp\({B}\)")
    assert all(ventana.search(x) for x in sqls if "data_gap" not in x and any(t in x for t in ("_cobertura", "FROM ohlcv")))


def test_las_ordenes_pasan_el_freno_de_prod(corre, banco):
    """Los patrones que harness/bin/prod deniega, sobre las ordenes de verdad."""
    corre()
    freno = (ROOT / "harness/bin/prod").read_text(encoding="utf-8")
    vetos = [x.strip("*").strip('"') for x in re.findall(r'\*" ?[^"]+"\*', freno.split("case \" $cmd \"")[1].split("DENEGADO")[0])]
    assert len(vetos) > 15
    for ln in (banco.d / "argv").read_text(encoding="utf-8").splitlines():
        if ln.startswith(("journalctl", "systemctl")):
            assert not [x for x in vetos if x in f" {ln} "] and ">" not in ln


# ---------------------------------------------------------------- LG2-T, 1 · los derivados tambien son captura
PERP, BYBIT = p72.PERPETUOS, p72.PERPETUOS[3:]
VENUE_CALLA = "ReadTimeout: "
CUATRO = ("okx_spot", "okx_swap", "deribit_perp", "bitget_usdt")
SIN_DNS = "ConnectError: [Errno -3] Temporary failure in name resolution"


def _uno(d: dict) -> tuple:
    c = d["condiciones"][0]
    return c["veredicto"], c["datos"]["segundos"], c["peor"].rsplit(", ", 1)[-1]


def _ajeno(texto) -> list[str]:
    return [ln for ln in texto("--detalle")[1] if ln.startswith("  aparte, derivados, ") and "filas" not in ln]


@pytest.mark.parametrize("como,dice", [("parado", "servicio parado o arrancando"), ("callado", "nadie escribió y ningún hueco lo dice"),
                                       ("sin motivo", "las 6 series a la vez")])
def test_lg2t_1_72_h_mudo_es_un_no_con_su_nombre(corre, banco, como, dice):
    """El SI de la auditoria (AUD-LG2S, 0): la unidad viva y ni una fila en 72 h, lo declare el colector o no."""
    prueba = {"parado": "collector_outage", "callado": None, "sin motivo": "source_failure"}[como]
    banco.deriva([*PERP, *TRIM], A - 5000, B + 100, prueba)
    rc, d = corre()
    solo_falla(d, 1)
    assert rc == 1 and _uno(d)[1] == 259_200 and d["condiciones"][0]["peor"] == "derivados: nada en la ventana, ninguna de sus 6 series"
    assert {h["causa"] for h in d["huecos_nuestros"]} >= {dice} and {h["feed"] for h in d["huecos_nuestros"]} == {"derivados"}


@pytest.mark.parametrize("s,bien", [(179, True), (180, True), (180.4, False), (181, False)])
@pytest.mark.parametrize("prueba,motivo,dueno", [("collector_outage", "", "nuestro"), ("queue_full", "", "nuestro"),
                                                 ("source_failure", VENUE_CALLA, "venue"), ("source_failure", "sin motivo", "nuestro")])
def test_lg2t_1_179_180_y_181_nuestros_y_del_venue(corre, texto, banco, s, bien, prueba, motivo, dueno):
    banco.deriva(BYBIT[:1], A + 6000.25, A + 6000.25 + s, prueba, motivo)
    rc, d = corre()
    suyo = dueno == "nuestro"
    solo_falla(d, 1 if suyo and not bien else 0)
    assert rc == (suyo and not bien) and _uno(d)[1] == (math.ceil(s) if suyo else 0)
    ajeno = _ajeno(texto)
    assert len(ajeno) == (not suyo) and all("derivados, venue: 25-12 11:40" in x and "no contesta" in x for x in ajeno)
    if suyo:
        assert d["condiciones"][0]["peor"].startswith("derivados, bybit_linear BTC, 25-12 11:40, ")
        assert [(h["feed"], h["segundos"], h["series"]) for h in d["huecos_nuestros"]] == [("derivados", math.ceil(s), ["bybit_linear BTC"])]


@pytest.mark.parametrize("motivo,dueno,por", [
    ("ConnectTimeout: ", "venue", "no contesta o contesta un error"), ("RemoteProtocolError: Server disconnected", "venue", "no contesta o contesta un error"),
    ("HTTPStatusError: Server error '502 Bad Gateway' for url", "venue", "no contesta o contesta un error"), ("TimeoutError: ", "venue", "no contesta o contesta un error"),
    ("ConnectError: [Errno -3] Temporary failure in name resolution", "nuestro", "sin DNS y ningún otro venue lo notó"), ("ConnectError: All connection attempts failed", "venue", "no contesta o contesta un error"),
    ("frena 60 s", "nuestro", "el venue nos frenó por pedir de más"), ("Rota: retCode 10006: Too many visits!", "nuestro", "el venue nos frenó por pedir de más"),
    ("venue frenado (418/429)", "nuestro", "el venue nos frenó por pedir de más"),
    *((f"HTTPStatusError: Client error '{n} x' for url", "nuestro", "el venue nos frenó por pedir de más") for n in (403, 418, 429)),
    ("frena 60 s: HTTP 403", "nuestro", "el venue nos frenó por pedir de más"),
    ("HTTPStatusError: Client error '408 Request Timeout' for url", "venue", "no contesta o contesta un error"),
    ("HTTPStatusError: Client error '400 Bad Request' for url", "nuestro", "sin clasificar"),
    ("Rota: markPrice: ''", "nuestro", "sin clasificar"), ("PoolTimeout: ", "nuestro", "sin clasificar"), ("sin motivo", "nuestro", "sin clasificar")])
def test_lg2t_1_de_quien_es_segun_lo_que_dejo_dicho_el_colector(corre, texto, banco, motivo, dueno, por):
    banco.deriva(PERP[:3], A + 6000, A + 6600, "source_failure", motivo)
    _, d = corre()
    solo_falla(d, 1 if dueno == "nuestro" else 0)
    if dueno == "nuestro":
        assert _uno(d) == ("no", 600, por)
    else:
        [ln] = _ajeno(texto)
        assert f"derivados, {dueno}: " in ln and ln.endswith(por) and "binance_usdm BTC, binance_usdm ETH y 1 más" in ln


def test_lg2t_1_las_seis_a_la_vez_son_nuestras_si_los_otros_colectores_no_perdieron_nada(corre, texto, banco):
    t = A + 6000
    banco.deriva(BYBIT, t, t + 600, "source_failure", VENUE_CALLA)
    solo_falla(corre()[1], 0)
    banco.deriva(PERP[:3], t - 4, t + 603, "source_failure", VENUE_CALLA)
    assert _uno(corre()[1]) == ("no", 607, "las 6 series a la vez")
    # y con la linea caida (cuatro venues en 60 s) solo si el libro o la cinta, que salen por ella, tambien perdieron
    for i, venue in enumerate(CUATRO):
        banco.cae("libro", venue, t + 5 + i)
    assert _uno(corre()[1]) == ("no", 607, "las 6 series a la vez")
    # y entonces solo los minutos junto al corte: los otros 487 s no los explica un corte de 4 s
    banco.falta("libro", "okx_spot", "BTC", t, 30)
    assert _uno(corre()[1]) == ("no", 487, "las 6 series a la vez")
    for m in range(1, 10):  # si de verdad duro, cada reintento lo dice
        for i, venue in enumerate(CUATRO):
            banco.cae("libro", venue, t + 60 * m + 5 + i)
        banco.falta("libro", "okx_spot", "BTC", t + 60 * m, 30)
    solo_falla(corre()[1], 0)
    assert all("derivados, linea: " in ln and ln.endswith("4 o mas venues en 60 s") for ln in _ajeno(texto))
    banco.callan = [c for c in banco.callan if c[0] != PERP[0]]  # si una de las seis siguio, no es todo a la vez
    banco.sin_leer_derivados = [f for f in banco.sin_leer_derivados if (f["venue"], f["symbol"]) != PERP[0]]
    banco.caidas, banco.faltas, banco.huecos = [], {}, []
    solo_falla(corre()[1], 0)


@pytest.mark.parametrize("motivo", [SIN_DNS, "ConnectTimeout: "])
@pytest.mark.parametrize("dura_,caidas,suyo,linea", [
    (3600, [], 3600, 0), (3600, [0], 3480, 120), (3600, [-80], 3540, 60), (3600, [-100], 3600, 0), (3600, [1800], 3360, 240), (3600, [1810], 3420, 180),  # nuestro
    (299, [0], 179, 120), (300, [0], 180, 120), (301, [0], 181, 120),
    (600, range(0, 600, 60), 0, 600), (600, range(0, 600, 90), 0, 600), (216, range(0, 216, 60), 0, 216)])  # caida de verdad
def test_lg2v_un_corte_de_la_linea_solo_se_lleva_sus_minutos(corre, banco, motivo, dura_, caidas, suyo, linea):
    """Las seis callan dura_ segundos y cuatro venues se caen en cada una de `caidas`, contadas desde que callan. Un corte de 3 s no se
    lleva la hora de fallo nuestro que empieza con el. La linea caida de verdad se dice en cada reintento, y sigue siendo de la linea."""
    t = A + 6000 - 5
    banco.deriva(PERP, t, t + dura_, "source_failure", motivo)
    for c in caidas:
        for i, venue in enumerate(CUATRO):
            banco.cae("libro", venue, t + c + i)
            banco.falta("libro", venue, "BTC", int(t + c) // 60 * 60, 60 if len(caidas) > 1 else 3)  # segundos perdidos
    _, d = corre()
    solo_falla(d, 1 if suyo > 180 else 0)
    p = p72.puerta(B, p72.Canal(), banco.estado, banco.d / "noche", banco.d / "lista.tsv", B + 900).derivados
    assert ([h.s for h in p.get("nuestro", ())], [h.s for h in p.get("linea", ())]) == ([suyo] if suyo else [], [linea] if linea else [])


@pytest.mark.parametrize("serie,s,bien", [(PERP[0], 180, True), (PERP[0], 180.4, False), (PERP[0], 600, False), (TRIM[0], 249.9, True), (TRIM[0], 250, False)])
def test_lg2u_1_una_fila_de_antes_y_larga_es_nuestra(corre, texto, banco, serie, s, bien):
    """La del colector anterior solo guarda su primer motivo: pasado el tope no se sabe de quien es lo demas, y se dice. Ni el diario
    ni otra bolsa la mandan a otro sitio. Con sus motivos, la misma es del venue."""
    banco.deriva([serie], A + 6000, A + 6000 + s, "source_failure", VENUE_CALLA, viejo=True)
    for i, venue in enumerate(("okx_spot", "okx_swap", "deribit_perp", "bitget_usdt")):
        banco.cae("libro", venue, A + 6005 + i)
    _, d = corre()
    solo_falla(d, 0 if bien else 1)
    if bien:
        assert _uno(d)[1] == 0 and "derivados, linea: " in _ajeno(texto)[0]
    else:
        assert _uno(d)[2] == "la fila es de antes y solo guarda su primer motivo"
    (banco.d / "caidas.rc").write_text("255")  # sin el diario tampoco cambia: si era un no, sigue siendolo
    assert v(corre()[1])[1] == ("no se puede contestar" if bien else "no")
    (banco.d / "caidas.rc").unlink()
    banco.sin_leer_derivados.clear()
    banco.deriva([serie], A + 6000, A + 6000 + s, "source_failure", VENUE_CALLA)
    solo_falla(corre()[1], 0)


@pytest.mark.parametrize("trozos_,suyo,ajeno", [
    ([[100, "Rota: x"], [500, VENUE_CALLA], [80, "Rota: x"]], 180, 500), ([[100, "Rota: x"], [500, VENUE_CALLA], [80.5, "Rota: x"]], 181, 500),
    ([[90, "Rota: x"], [90, "frena 60 s"], [400, VENUE_CALLA]], 180, 400), ([[400, VENUE_CALLA]], 200, 400)])
def test_lg2u_1_de_un_hueco_cada_dueno_se_queda_con_la_suma_de_lo_suyo(corre, texto, banco, trozos_, suyo, ajeno):
    """Lo nuestro de un mismo hueco se suma aunque el venue fallara en medio. Lo que ningun motivo cubre (el ultimo caso, 200 s) es
    que nadie pregunto."""
    dura_ = sum(s for s, _ in trozos_) + (200 if len(trozos_) == 1 else 0)
    banco.deriva(PERP[:1], A + 6000, A + 6000 + dura_, motivos=trozos_)
    banco.sin_leer_derivados += banco.sin_leer_derivados[::-1]  # repetido
    _, d = corre()
    solo_falla(d, 1 if suyo > 180 else 0)
    assert _uno(d)[1] == suyo and len(_ajeno(texto)) == 1 and p72.dura(ajeno) in _ajeno(texto)[0]


@pytest.mark.parametrize("trozos_,perdidas", [([[180, "Rota: x"], [180, VENUE_CALLA]], 3), ([[240, "Rota: x"], [120, VENUE_CALLA]], 4),
                                              ([[120, VENUE_CALLA], [240, "Rota: x"]], 3), ([[120, VENUE_CALLA], [300, "Rota: x"]], 4),
                                              ([[62, "Rota: x"], [178, VENUE_CALLA], [181, "Rota: x"]], 3)])
def test_lg2u_1_en_un_trimestral_cada_dueno_se_queda_con_sus_muestras(corre, banco, trozos_, perdidas):
    """La lectura que cierra el hueco llego: el ultimo trozo pierde una menos."""
    banco.deriva(TRIM[:1], A + 6031, A + 6031 + sum(s for s, _ in trozos_), motivos=trozos_)
    _, d = corre()
    solo_falla(d, 1 if perdidas > 3 else 0)
    assert _uno(d)[1] == 60 * perdidas


@pytest.mark.parametrize("codigo,dueno", [(10006, "nuestro"), (10009, "nuestro"), (10018, "nuestro"), (10429, "nuestro"), (10000, "venue"),
                                          (10016, "venue"), (10001, "nuestro"), (100160, "nuestro")])
def test_lg2u_3_el_retcode_de_bybit_dice_de_quien_es(corre, banco, codigo, dueno):
    """Bybit cuenta sus fallos y sus limites con HTTP 200 y un codigo dentro."""
    banco.deriva(BYBIT[:1], A + 6000, A + 6600, "source_failure", f"Rota: retCode {codigo}: algo")
    solo_falla(corre()[1], 1 if dueno == "nuestro" else 0)


@pytest.mark.parametrize("s,falta", [(60, 0), (120.3, 60), (180.4, 120), (205, 180), (240.4, 180), (249.9, 180), (250, 240), (3600, 3540)])
@pytest.mark.parametrize("prueba", ["collector_outage", None])
def test_lg2t_1_un_trimestral_se_mide_en_muestras_que_no_llegaron(corre, banco, s, falta, prueba):
    """Una por minuto: a 180 s y pico hay dos perdidas o tarde (120 s), no un hueco de mas de 180."""
    banco.deriva(TRIM, A + 6031, A + 6031 + s, prueba)
    _, d = corre()
    solo_falla(d, 1 if falta > 180 else 0)
    assert _uno(d)[1] == (falta if prueba or falta > 180 else 0)


def test_lg2t_1_lo_que_calla_la_tabla_y_ningun_hueco_dice(corre, texto, banco):
    """Una serie que calla mientras otra de su clase escribe: el colector la leyo y valia lo mismo. Todas, o un trimestral que ya
    no vuelve antes de vencer: nuestro. 180 s justos, no; y un hueco declarado encima manda."""
    t = A + 6000
    banco.deriva(PERP[:1], t, t + 900, None)
    banco.deriva(TRIM[:1], t, t + 900, None)
    solo_falla(corre()[1], 0)
    assert len(_ajeno(texto)) == 1 and all("derivados, venue: " in ln and ln.endswith("daba los mismos valores") for ln in _ajeno(texto))
    banco.deriva(TRIM[1:], t - 9, t + 895, None)
    assert _uno(corre()[1]) == ("no", 840, "nadie escribió y ningún hueco lo dice")
    banco.callan.clear()
    for hasta, bien in ((180, True), (181, False)):
        banco.callan.clear()
        banco.deriva(PERP, t, t + hasta, None)
        solo_falla(corre()[1], 0 if bien else 1)
    banco.callan.clear()
    banco.deriva(PERP[:1], t, t + 900, "source_failure", VENUE_CALLA)
    banco.callan = [(PERP[0], t - 5, t + 904)]  # sus filas, con el reloj del venue
    solo_falla(corre()[1], 0)
    assert [ln.rsplit("  ", 1)[1] for ln in _ajeno(texto)] == ["no contesta o contesta un error"]
    banco.deriva(TRIM[1:2], B - 300, B + 50, None)
    assert _uno(corre()[1]) == ("no", 240, "se dejó de leer y ningún hueco lo dice")


def test_lg2t_1_un_contrato_empieza_en_su_primera_fila_y_acaba_al_vencer(corre, banco):
    nuevo, vence = ("binance_usdm", "ETHUSDT_270625"), ("bybit_linear", "SOLUSDT-27DEC26")
    fin = ep("2026-12-27T08:00:00+00:00")
    banco.vivo[nuevo] = [None, A + 90_000, B - 20]
    banco.vivo[vence] = [A - 9, A + 51, fin - 29]
    solo_falla(corre()[1], 0)
    banco.vivo[vence] = [A - 9, A + 51, fin - 600 - 251]  # callo antes de vencer (LG2-U 5: y antes de sus diez ultimos minutos)
    assert _uno(corre()[1]) == ("no", 240, "se dejó de leer y ningún hueco lo dice")
    banco.vivo[vence] = [A - 900, None, None]  # ni una fila en la ventana, y no vencia hasta el 27
    assert _uno(corre()[1])[1:] == ((fin - 600 - A - 10) // 60 * 60, "se dejó de leer y ningún hueco lo dice")


@pytest.mark.parametrize("calla,falta", [(251, 0), (599, 0), (600, 0), (849.9, 0), (850, 240), (1200, 540)])
def test_lg2u_5_los_diez_ultimos_minutos_de_un_contrato_pueden_repetir_valores(corre, banco, calla, falta):
    """Lo que calla antes de esos diez minutos se mide igual. Y en ellos solo se perdona repetir: lo declarado se juzga, y que
    callen todos a la vez no es que uno repita."""
    vence = ("bybit_linear", "SOLUSDT-27DEC26")
    fin = ep("2026-12-27T08:00:00+00:00")
    banco.vivo[vence] = [A - 9, A + 51, fin - calla]
    _, d = corre()
    solo_falla(d, 1 if falta else 0)
    assert _uno(d)[1] == falta
    banco.vivo[vence] = [A - 9, A + 51, fin - 400]
    solo_falla(corre()[1], 0)
    banco.sin_leer_derivados.append({"venue": vence[0], "symbol": vence[1], "desde": fin - 400, "hasta": fin, "prueba": "source_failure",
                                     "n": 0, "motivos": [[400, "Rota: x"]], "motivo": "derivados: sin muestra nueva (Rota: x)"})
    assert _uno(corre()[1]) == ("no", 360, "sin clasificar")
    banco.sin_leer_derivados.clear()
    banco.deriva(TRIM, fin - 400, fin + 5, None)
    _, d = corre()
    assert _uno(d)[2] == "nadie escribió y ningún hueco lo dice"
    assert "bybit_linear SOLUSDT-27DEC26" in {s for h in d["huecos_nuestros"] for s in h["series"]}


NUEVO = ("binance_usdm", "ETHUSDT_270625")


def _dicho(banco, desde, hasta, motivo="Rota: markPrice: ''"):
    """Un hueco declarado de un contrato nuevo, sin tocar sus filas."""
    banco.sin_leer_derivados.append({"venue": NUEVO[0], "symbol": NUEVO[1], "desde": desde, "hasta": hasta, "prueba": "source_failure", "n": 0,
                                     "motivos": [[hasta - desde, motivo]], "motivo": f"derivados: sin muestra nueva ({motivo})"})


@pytest.mark.parametrize("tras,falta", [(0, 0), (3, 0), (249.9, 180), (250, 240)])
def test_lg2u_4_un_contrato_se_juzga_desde_su_primera_fila_tambien_lo_declarado(corre, banco, tras, falta):
    """El venue lo lista y veinte minutos no da un precio que se lea: antes de su primera fila no hay nada que perder."""
    nace = A + 90_000
    banco.vivo[NUEVO] = [None, nace, B - 20]
    _dicho(banco, nace - 1200, nace + tras)
    _, d = corre()
    solo_falla(d, 1 if falta > 180 else 0)
    assert _uno(d)[1] == falta
    banco.vivo[NUEVO] = [A - 9, nace, B - 20]  # con una fila de antes, si se juzga
    assert _uno(corre()[1])[0] == "no"


@pytest.mark.parametrize("espera,nace,bien", [(86_399, None, True), (86_400, None, False), (86_400, 86_400, True), (86_401, 86_401, False),
                                              (200_000, 90_000, False), (300_000, None, False)])
def test_lg2u_4_un_dia_en_la_lista_y_ni_una_fila_es_nuestro(corre, banco, espera, nace, bien):
    """espera: lo que hace que el venue lo lista al acabar la ventana; nace: lo que tardo su primera fila. Desordenado y en dos
    trozos (el servicio se reinicio), con el motivo que sea."""
    alta = B - espera - (1000 if nace else 0)
    hasta = B if nace is None else alta + nace
    _dicho(banco, alta + 500, hasta, VENUE_CALLA)
    _dicho(banco, alta, alta + 400, VENUE_CALLA)
    if nace:
        banco.vivo[NUEVO] = [None, hasta, B - 20]
    _, d = corre()
    solo_falla(d, 0 if bien else 1)
    if not bien:
        assert _uno(d)[1:] == ((int(hasta - max(alta, A)) - 10) // 60 * 60, "un día en la lista del venue y ni una fila")


def test_lg2u_4_el_que_aun_no_nacio_no_dice_que_alguien_escribia(corre, banco):
    """Todos los trimestrales callan a la vez y nadie lo declara: el contrato sin filas no es uno que siguiera."""
    _dicho(banco, B - 4000, B - 3100)
    banco.deriva(TRIM, B - 7000, B - 6100, None)
    assert _uno(corre()[1]) == ("no", 840, "nadie escribió y ningún hueco lo dice")


@pytest.mark.parametrize("symbol,cuando_", [("BTCUSDT_261225", "2026-12-25"), ("SOLUSDT-25DEC26", "2026-12-25"), ("BTCUSDZ26", "2026-12-25"),
                                            ("ETHUSDH27", "2027-03-26"), ("BTCUSDM27", "2027-06-25"), ("BTCUSDU27", "2027-09-24"),
                                            ("BTC", None), ("BTCUSDT_269925", None), ("BTCUSDT-25XYZ26", None), ("BTCUSD", None)])
def test_lg2t_1_cuando_vence_cada_contrato(symbol, cuando_):
    """Los nombres de la respuesta real de los venues del 2026-12-19. El que no se entiende no vence: que calle es un hueco."""
    assert p72.vence(symbol) == (ep(f"{cuando_}T08:00:00+00:00") if cuando_ else math.inf)


def test_lg2t_1_lo_nuestro_que_se_toca_es_un_hueco_y_los_bordes_son_los_de_la_ventana(corre, banco):
    """Una parada y su arranque sin muestra: 100 + 81 s. Repetido y desordenado, lo mismo. De lo que empieza antes o acaba
    despues, lo de dentro. Si en medio hubo una muestra, son dos."""
    s, t = PERP[:1], A + 6000
    banco.deriva(s, t + 100, t + 181, "source_failure")
    banco.deriva(s, t, t + 100, "collector_outage")
    banco.sin_leer_derivados += banco.sin_leer_derivados[::-1]
    assert _uno(corre()[1]) == ("no", 181, "servicio parado o arrancando")
    banco.sin_leer_derivados = [{**f, "desde": f["desde"] + (f["prueba"] == "source_failure")} for f in banco.sin_leer_derivados]
    d = corre()[1]
    solo_falla(d, 0)
    assert _uno(d)[1] == 100
    for desde, hasta, dentro in ((A - 900, A + 180, 180), (A - 900, A + 181, 181), (B - 180, B + 900, 180), (B - 181, B + 900, 181), (A - 900, A, 0), (B, B + 900, 0)):
        banco.sin_leer_derivados.clear()
        banco.callan.clear()
        banco.vivo[s[0]] = [A - 3, A + 2, B - 3]
        banco.deriva(s, desde, hasta, "collector_outage")
        d = corre()[1]
        solo_falla(d, 1 if dentro > 180 else 0)
        assert _uno(d)[1] == dentro


def test_lg2t_1_un_despliegue_no_es_un_no_y_manda_el_hueco_mayor(corre, texto, banco):
    _despliegue(banco, A + 6000)
    banco.deriva([*PERP, *TRIM], A + 6035, A + 6095, "collector_outage")
    _, d = corre()
    solo_falla(d, 0)
    assert _uno(d)[1] == 119
    banco.deriva([*PERP], A + 9000, A + 9150, "collector_outage")
    _, d = corre()
    solo_falla(d, 0)
    assert _uno(d)[1] == 150 and d["condiciones"][0]["peor"].startswith("derivados, 6 venue-activos, 25-12 12:30, ")


@pytest.mark.parametrize("falta,nombre", [(PERP, "ninguna de sus 6 series"), (BYBIT, "de bybit_linear"), (PERP[1:2], "de binance_usdm ETH")])
def test_lg2t_1_un_perpetuo_que_no_esta_en_la_tabla(corre, banco, falta, nombre):
    """Ni antes ni ahora: nadie lo lee. Y sin una sola fila de nada tampoco se da por leido."""
    for s in falta:
        del banco.vivo[s]
    _, d = corre()
    solo_falla(d, 1)
    assert d["condiciones"][0]["peor"] == f"derivados: nada en la ventana{', ' if falta == PERP else ' '}{nombre}"


@pytest.mark.parametrize("estado,interruptor,apagado", [("inactive", "disabled", True), ("failed", "masked", True), ("inactive", "enabled", False),
                                                        ("inactive", "", False), ("inactive", "Failed to get unit file state", False),
                                                        ("active", "disabled", False)])
def test_lg2t_1_con_el_servicio_apagado_por_su_interruptor_no_se_juzga_y_se_dice(corre, texto, banco, estado, interruptor, apagado):
    """Apagado = parado Y deshabilitado. La condicion 4 no cambia: una unidad parada sigue siendo suya. Sin saberlo, se juzga."""
    banco.deriva([*PERP, *TRIM], A - 5000, B + 100, "collector_outage")
    banco.activas["coinalyze-derivados"], banco.interruptor = estado, interruptor
    rc, d = corre()
    assert rc == 1 and v(d)[1] == ("si" if apagado else "no") and v(d)[4] == ("si" if estado == "active" else "no")
    _, out = texto()
    assert ("Los derivados tienen su servicio apagado y no se juzgan." in " ".join(out[:2])) is apagado
    assert bool(d["sin_leer"]) is (interruptor not in ("enabled", "disabled", "masked"))
    pedidas = (banco.d / "llamadas").read_text().split()
    assert ("interruptor" in pedidas) is (estado != "active") and pedidas.count("derivados") == 2 * (not apagado)


def test_lg2t_1_sin_el_diario_solo_vale_lo_que_no_lo_necesita(corre, texto, banco):
    (banco.d / "caidas.rc").write_text("255")
    banco.deriva(PERP[:1], A + 6000, A + 7000, "source_failure", VENUE_CALLA)
    assert v(corre()[1])[1] == "no se puede contestar"
    assert ["derivados, sin saber: " in ln for ln in _ajeno(texto)] == [True]
    banco.deriva(PERP[:1], A + 9000, A + 9181, "collector_outage")
    assert _uno(corre()[1]) == ("no", 181, "servicio parado o arrancando")


def test_lg2t_1_lo_que_copia_de_derivados():
    from app import derivados as dv
    assert tuple((x, a) for x in dv.VENUES for a in dv.ACTIVOS) == p72.PERPETUOS
    assert (p72.CADENCIA_TRIM_S, p72.TARDE_TRIM_S) == (dv.SONDEO_TRIM_S, dv.PLAZO_TRIM_S) and dv.SONDEO_TRIM_S < p72.CALLA_S < dv.HUECO_TRIM_S
    assert [p72.RV.culpa("bybit_linear", str(x)) for x in (dv.Frena(60), dv.Frena(60, "HTTP 403"), "ReadTimeout: ")] == ["freno", "freno", "venue"]
    fuente = Path(dv.__file__).read_text(encoding="utf-8")
    for forma in ('f"venue frenado (', 'f"{type(exc).__name__}: {exc}"', "({s.motivo or 'sin motivo'})", 'f"retCode {resp.get(\'retCode\')!r}: '):
        assert forma in fuente
    for quien in re.findall(r"[A-Z]\w+", p72.RV.NO_CONTESTA.pattern):
        assert quien == "TimeoutError" or issubclass(getattr(httpx, quien), httpx.HTTPError)


# ---------------------------------------------------------------- lo que copia de otros sitios sigue siendo asi
def test_los_numeros_y_nombres_que_son_de_otros():
    from app import db, libro, orderflow
    from app.escucha import MUERTA_S
    from app.rutas import operacion
    assert db.healthz_required_max_ages() == p72.EDAD_LATIDO_S and p72.EDAD_OTROS_S == db.DEFAULT_HEARTBEAT_MAX_AGE
    assert db.EDADES_MAX_S["metrics_snapshot"] == p72.EDAD_SIMBOLO_S and p72.INFORMATIVOS == operacion.HEALTHZ_INFORMATIVOS
    assert p72.VENUES == orderflow.VENUES_CELDA and set(p72.VENUES) == set(libro.VENUES) == set(orderflow.MERCADOS)
    assert max(orderflow.SILENCIO_S, libro.SILENCIO_S) == p72.SILENCIO_S
    for modulo in (orderflow, libro):
        fuente = Path(modulo.__file__).read_text(encoding="utf-8")
        assert "open_timeout=30," in fuente and "min(60.0, 2.0 ** intento)" in fuente  # REINTENTO_S
        # L73-R y L73-S: ninguno se cae por su propio pong; una conexion muerta se corta a los 20 s, dentro de REZAGO_S
        assert "ping_interval=20, ping_timeout=None," in fuente and p72.REZAGO_S == orderflow.TARDE_S > 5 + MUERTA_S
        for forma in ("_disconnected venue=%s error=%s code=%s", "_silencio venue=%s %s"):
            assert modulo.__name__.split(".")[1] + forma in fuente
    assert "libro_fotografo_tarde retraso=%.2fs" in fuente
    assert orderflow.HORA_MARGEN.total_seconds() == p72.ESCRITO_S


def test_las_unidades_y_las_horas_son_las_del_repo():
    lista = [ln.split() for ln in (ROOT / "deploy/140/unidades.txt").read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.startswith("#")]
    vivas = {d.removesuffix(".service") for o, d in lista if d.endswith(".service")
             and "Type=simple" in (ROOT / o).read_text(encoding="utf-8").splitlines()}
    vivas |= {d.split(".service.d/")[0] for _, d in lista if ".service.d/" in d} - {"coinalyze-backup"}
    assert set(p72.UNIDADES) == vivas
    copia = (ROOT / "deploy/systemd/coinalyze-backup.timer").read_text(encoding="utf-8").splitlines()
    tope = (ROOT / "deploy/140/coinalyze-backup.service.d/20-tope.conf").read_text(encoding="utf-8").splitlines()
    assert {"OnCalendar=*-*-* 03:15:00", "RandomizedDelaySec=10m"} <= set(copia) and "TimeoutStartSec=4h" in tope
    assert (p72.COPIA_HORA.isoformat(), p72.COPIA_PLAZO_S) == ("03:15:00", 4 * 3600 + 600)
    noche = (ROOT / "deploy/143/coinalyze-verify-noche.timer").read_text(encoding="utf-8").splitlines()
    srv = (ROOT / "deploy/143/coinalyze-verify-noche.service").read_text(encoding="utf-8").splitlines()
    assert "OnCalendar=*-*-* 06:20:00 UTC" in noche and "TimeoutStartSec=2h45min" in srv
    assert (p72.VERIFY_HORA.isoformat(), p72.VERIFY_PLAZO_S) == ("06:20:00", 9900)


def test_healthz_de_verdad():
    """Las muestras reales del repo: el 12-05, una vela sin enviar; el 12-04, scalp sin Binance; un 502 y un hueco."""
    caso = json.loads((ROOT / "tests/fixtures/healthz_hueco_20261205.json").read_text(encoding="utf-8"))
    formas = {n: caso[n].get("h", caso[n]) for n in ("antes", "despues")}
    assert {n: p72.estado_healthz(h) for n, h in formas.items()} == {"antes": "proveedor", "despues": "proveedor"}
    caso = json.loads((ROOT / "tests/fixtures/healthz_degradado_20261204.json").read_text(encoding="utf-8"))
    assert p72.estado_healthz(caso["h"]) == "nuestro"
    serie = (ROOT / "tests/fixtures/healthz_serie_20261207.jsonl").read_bytes().splitlines()
    vistas = p72.lee_healthz(serie, ep("2026-12-07T00:00:00+00:00"), ep("2026-12-08T00:00:00+00:00"))
    assert [e for _, e in vistas] == ["nuestro", "nuestro", "ok"]  # por hora: 00:06 (502), 10:14 (degraded), 11:24


def test_pct_no_dice_el_tope_cuando_no_lo_es():
    assert p72.pct(Fraction(1, 2), Fraction(1, 2)) == "0.5 %" and p72.pct(Fraction(0)) == "0 %"
    assert p72.pct(Fraction(500001, 1000000), Fraction(1, 2)) == "0.500001 %"
    assert p72.pct(Fraction(5004, 10000), Fraction(1, 2)) == "0.5004 %"


def test_docs_dice_como_se_usa():
    doc = (ROOT / "docs/OPERATIONS.md").read_text(encoding="utf-8")
    assert "harness/bin/puerta72" in doc and "rojos-explicados.tsv" in doc

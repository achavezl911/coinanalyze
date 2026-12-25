"""VEL-2 (CAB2-N5) · el vigia mira coinalyze-derivados, no da por caida la unidad que alguien apago, y avisa una vez del despliegue que se
queda a medias. El fichero del despliegue lo escribe aqui el propio deploy-coinalyze (open_result y write_result), no una copia de su forma."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_vigia_ojos import AHORA, Banco, con, juzga, sano, unidad

from app.bot import vigia

DEPLOY = Path(__file__).resolve().parents[1] / "deploy/140/deploy-coinalyze"
MIN = timedelta(minutes=1)
DER = "coinalyze-derivados"


def con_derivados(**props) -> dict:
    o = sano()
    return unidad(con(o, unidades=o["unidades"] | {DER: dict(o["unidades"]["coinalyze-ws"])}), DER, **props)


# ------------------------------------------------------------------------------------------------- las unidades
def test_derivados_esta_en_la_lista_y_se_pregunta_si_esta_apagada():
    assert DER in vigia.UNIDADES and "UnitFileState" in vigia.SHOW


@pytest.mark.parametrize(("activa", "fichero", "avisa"), [
    ("inactive", "enabled", True), ("inactive", "enabled-runtime", True), ("inactive", "", True), ("inactive", None, True),   # sin saberlo, como antes
    ("inactive", "disabled", False), ("inactive", "masked", False), ("inactive", "masked-runtime", False),
    ("failed", "disabled", True), ("failed", "enabled", True), ("active", "enabled", False), ("active", "disabled", False)])
def test_parada_y_apagada_a_proposito_no_es_una_falta(activa, fichero, avisa):
    o = con_derivados(ActiveState=activa, SubState="dead", **({} if fichero is None else {"UnitFileState": fichero}))
    p, _ = juzga([(AHORA - 10 * MIN, o), (AHORA, o)])
    assert (f"unidad:{DER}" in p) is avisa


def test_el_plazo_cuenta_desde_que_deja_de_estar_apagada():
    """Encendida otra vez y sin arrancar: los diez minutos son desde ahi, no desde que la apagaron hace dias."""
    apagada = con_derivados(ActiveState="inactive", UnitFileState="disabled")
    puesta = con_derivados(ActiveState="inactive", UnitFileState="enabled")
    dias = [(AHORA - timedelta(days=3), apagada), (AHORA - 11 * MIN, apagada), (AHORA - 10 * MIN, puesta)]
    assert f"unidad:{DER}" not in juzga([*dias, (AHORA - MIN, puesta)])[0]
    assert f"unidad:{DER}" in juzga([*dias, (AHORA, puesta)])[0]


# ------------------------------------------------------------------------------------------------- el despliegue a medias
def funcion(guion: str, nombre: str) -> str:
    ini = guion.index(f"\n{nombre}(){{") + 1
    linea = guion.index("\n", ini)
    if guion[ini:linea].rstrip().endswith("}"):
        return guion[ini:linea + 1]
    dentro = guion.index("\nPY\n", ini) if nombre == "write_result" else ini    # lleva python dentro, con sus llaves
    return guion[ini:guion.index("\n}\n", dentro) + 3]


def escribe(tmp: Path, *ordenes: str) -> dict:
    """Lo que deja deploy-coinalyze: se cargan sus funciones y se llama a las de verdad, con la hora de verdad."""
    guion = DEPLOY.read_text(encoding="utf-8")
    funciones = "".join(funcion(guion, f) for f in ("json_de", "result_llano", "result_en_sitio", "open_result", "write_result", "a_mano"))
    r = subprocess.run(["bash", "-c", f"""
        RESULT={tmp}/ultimo-despliegue.json; LOG=/dev/null; DEPLOY_PARTIAL=0; RESULT_MIO=0; LLANO=; JSON=; CAPTURAS_ESPERAN=
        CORRIAN=(coinalyze-ws coinalyze-derivados); DEPLOY_RESTARTED=(); REINICIADAS=(); PENDIENTES=(); SMOKE_TOLERATED=()
        log(){{ :; }}; pon(){{ mv -f -- "$1" "$2"; }}
        {funciones}
        {'; '.join(ordenes)}"""], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C.UTF-8"})
    assert r.returncode == 0, r.stderr
    return json.loads((tmp / "ultimo-despliegue.json").read_text(encoding="utf-8"))


EN_CURSO = f"open_result {'c' * 40} {'d' * 40}"


def test_lo_que_escribe_el_despliegue_de_verdad_se_lee_y_a_los_30_min_se_dice(tmp_path):
    dice = escribe(tmp_path, EN_CURSO)
    assert dice["resultado"] == "en-curso" and dice["ts"].endswith("Z")
    r, causa = vigia.lee_despliegue(tmp_path / "ultimo-despliegue.json")
    assert (r, causa) == (dice, None)
    ts = datetime.fromisoformat(dice["ts"])
    for pasan, avisa in ((timedelta(0), False), (30 * MIN, False), (30 * MIN + timedelta(seconds=1), True)):     # MAS de 30
        p, s = juzga([(ts + pasan, con(sano(), despliegue=r))])
        assert (f"despliegue:en-curso:{dice['ts']}" in p) is avisa and "despliegue" in s
    texto = p[f"despliegue:en-curso:{dice['ts']}"]
    assert f"A MEDIAS desde las {ts:%Y-%m-%d %H:%MZ}" in texto and "c" * 12 in texto and "systemctl start" in texto and DER.split("-")[1] in texto


@pytest.mark.parametrize("ts", ["", None, "ayer", "2026-12-07T05:00:00"])                                       # sin zona no se puede restar
def test_un_en_curso_sin_hora_que_valga_no_se_juzga_ni_tira_la_pasada(tmp_path, ts):
    f = tmp_path / "x.json"
    f.write_text(json.dumps({"ts": ts, "resultado": "en-curso"}))
    r, causa = vigia.lee_despliegue(f)
    assert r is None and "sin un resultado legible" in causa


async def test_avisa_una_vez_y_al_acabar_lo_da_por_resuelto(tmp_path, monkeypatch):
    (tmp_path / "d").mkdir()
    dice, acaba = escribe(tmp_path / "d", EN_CURSO), escribe(tmp_path / "d", f"write_result {'c' * 40} {'d' * 40} ok hecho")
    b = Banco(tmp_path, monkeypatch)
    b.despliegue(dice | {"ts": f"{AHORA:%Y-%m-%dT%H:%M:%SZ}"})
    vistas = []
    for m in range(0, 121, 5):
        await b.pasada(m)
        vistas.append(len(b.alertas()))
    assert vistas[6] == 0 and vistas[7] == 1 and vistas[-1] == 1, vistas   # a los 30 aun no; a los 35, y ya no se repite
    b.despliegue(acaba)
    p = await b.pasada(125)
    assert not [k for k in p["notificados"] if k.startswith("despliegue")] and len(b.alertas()) == 1


async def test_mientras_dura_no_se_da_por_resuelto_el_critico_de_antes(tmp_path, monkeypatch):
    b = Banco(tmp_path, monkeypatch)
    b.despliegue({"ts": "2026-12-07T06:05:00Z", "candidato": "c" * 40, "anterior": "d" * 40, "resultado": "critico", "motivo": "x", "tolerados": []})
    await b.pasada(8)
    b.despliegue({"ts": "2026-12-07T06:12:00Z", "candidato": "e" * 40, "anterior": "d" * 40, "resultado": "en-curso", "motivo": "y"})
    p = await b.pasada(13)
    assert [k for k in p["notificados"] if k.startswith("despliegue")] == ["despliegue:critico:2026-12-07T06:05:00Z"]
    assert "hay una orden sin acabar" in p["sin_juzgar"]["despliegue"]


@pytest.mark.parametrize(("resultado", "conocida"), [("en-curso", False), ("ok", False), ("revertido", True), ("critico", True)])
async def test_la_fuente_que_calla_con_un_despliegue_en_curso_no_se_da_por_sabida(monkeypatch, resultado, conocida):
    """Solo el revertido y el critico tienen su propio aviso; el que esta en curso puede acabar bien, y entonces nadie lo diria."""
    visto = {}
    monkeypatch.setattr(vigia, "sigue_fuentes", lambda ahora, m, lectura, tapados, despliegue, apagon: visto.update(d=despliegue) or m)
    await vigia.mira_fuentes(None, AHORA, {}, set(), {"ts": "2026-12-07T06:00:00Z", "resultado": resultado}, None)
    assert (visto["d"] is not None) is conocida


def test_el_manual_de_vuelta_atras_dice_lo_que_hace_el_vigia():
    """VEL2-N3: decia que «en-curso» no se entendia y que coinalyze-derivados no estaba en la lista."""
    manual = " ".join((DEPLOY.parents[2] / "docs/ROLLBACK.md").read_text(encoding="utf-8").split())
    assert f"y de un `en-curso` que lleva más de {vigia.EN_CURSO_MIN} minutos." in manual
    assert "la ve `coinalyze-bot-vigia`, que también mira `coinalyze-derivados`." in manual and DER in vigia.UNIDADES

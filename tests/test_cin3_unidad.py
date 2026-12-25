"""CIN-3 · lo que rodea a la corrida diaria de la cinta: su unidad y su hora, el verbo de la puerta que la enciende, el despliegue que la para
y la vuelve a arrancar, y la vigia que mira su latido. Sin base y sin red."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest
from test_coin_op import Maquina
from test_deploy_wrapper import SYSTEMCTL, _banco, _despliega, _log, _x

from app.bot import vigia

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orderflow_diaria as D  # noqa: E402
import orderflow_repone as R  # noqa: E402

SERVICIO = (ROOT / "deploy/140/coinalyze-cinta.service").read_text(encoding="utf-8")
TEMPORIZADOR = (ROOT / "deploy/140/coinalyze-cinta.timer").read_text(encoding="utf-8")
T = "coinalyze-cinta.timer"


def _de(texto: str, clave: str) -> str:
    (v,) = re.findall(rf"^{clave}=(.*)$", texto, flags=re.M)
    return v


# --- la unidad y su hora -------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("prohibida", [("01:30", "02:30"), ("06:10", "10:10"), ("13:30", "14:30"), ("22:50", "00:10")])
def test_la_hora_y_su_tope_no_tocan_ninguna_ventana(prohibida):
    hora = re.fullmatch(r"\*-\*-\* (\d\d:\d\d):00 UTC", _de(TEMPORIZADOR, "OnCalendar")).group(1)
    empieza = datetime.combine(datetime(2026, 12, 24), time.fromisoformat(hora))
    tope = re.fullmatch(r"(\d+)h(\d+)min", _de(SERVICIO, "TimeoutStartSec"))
    acaba = empieza + timedelta(hours=int(tope[1]), minutes=int(tope[2]) + 1)  # el minuto de AccuracySec
    de, a = (datetime.combine(empieza.date(), time.fromisoformat(x)) for x in prohibida)
    a += timedelta(days=a < de)
    assert acaba <= de or a <= empieza
    # CER-1: de madrugada, cuando el mercado esta quieto. Los futuros de Binance (salen hasta las 09:46Z) se reponen la noche siguiente: por
    # eso se miran tres dias cerrados y no uno
    assert empieza.time() > time(2, 1) and D.DIAS >= 2  # la salida mas tardia de Bybit, contado incluido
    # el fichero mas grande de verdad lleva unos 55 min con esa CPU: el que empiece justo antes del limite acaba antes de que lo maten
    assert timedelta(seconds=D.LIMITE_S, minutes=90) < acaba - empieza


def test_el_ritmo_con_las_bolsas_es_el_pedido():
    """Las demas pruebas corren sin pausa: esta guarda las cifras con que sale a la red desde la direccion que usa la captura."""
    assert D.PAUSA_S >= 5 and set(D.FRENOS) >= {403, 418, 429}


def test_un_apagon_no_la_lanza_a_otra_hora_y_la_unidad_no_se_habilita_sola():
    assert _de(TEMPORIZADOR, "Persistent") == "false" and _de(TEMPORIZADOR, "Unit") == "coinalyze-cinta.service"
    assert "[Install]" not in SERVICIO
    guion = (ROOT / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    assert not re.search(r"systemctl.*\benable\b", guion)


def test_las_carpetas_del_programa_la_unidad_y_la_vigia_son_las_mismas():
    entorno = dict(x.split("=", 1) for x in re.findall(r"^Environment=(CINTA_.*)$", SERVICIO, flags=re.M))
    assert entorno == {"CINTA_CARPETA": str(vigia.CINTA), "CINTA_COPIAS": str(R.CARPETA_COPIAS)}
    assert (D.CARPETA, D.COPIAS) == (vigia.CINTA, R.CARPETA_COPIAS)
    assert _de(SERVICIO, "StateDirectory").split() == [str(x.relative_to("/var/lib")) for x in (vigia.CINTA, R.CARPETA_COPIAS)]


def test_la_unidad_cede_a_la_captura_y_el_ensayo_corre_con_sus_limites():
    ensayo = re.search(r"programa_cinta --seco (.*) ;;", (ROOT / "deploy/140/coin-op").read_text(encoding="utf-8")).group(1)
    for clave in ("MemoryMax", "CPUQuota", "Nice", "IOSchedulingClass"):
        assert f"-p {clave}={_de(SERVICIO, clave)}" in ensayo
    assert (_de(SERVICIO, "Nice"), _de(SERVICIO, "IOSchedulingClass")) == ("19", "idle")
    assert "@@" not in SERVICIO


# --- la puerta ----------------------------------------------------------------------------------------------------------------------------


@pytest.fixture
def m(tmp_path):
    x = Maquina(tmp_path)
    u = x.raiz / "etc/systemd/system"
    u.mkdir(parents=True)
    shutil.copyfile(ROOT / "deploy/140" / T, u / T)
    return x


def _pasos(m) -> list[str]:
    """Las ordenes a systemd, con la del programa reducida a su opcion."""
    out = []
    for x in m.llamadas:
        if x.startswith("systemd-run "):
            assert "User=coinalyze" in x and "WorkingDirectory=" in x and "scripts/orderflow_diaria.py --" in x
            out.append("programa " + x.split()[-1])
        elif x.startswith("systemctl "):
            out.append(x.removeprefix("systemctl "))
    return out


def test_encender_marca_el_dia_y_luego_habilita_y_apagar_al_reves(m):
    m.llama("cinta-diaria", "--enciende")
    assert _pasos(m) == ["programa --marca-encendida", f"enable --now {T}"]
    m.llama("cinta-diaria", "--apaga")
    assert _pasos(m) == [f"disable --now {T}", "stop coinalyze-cinta.service", "programa --marca-apagada"]


def test_si_la_marca_no_se_escribe_no_se_habilita(m):
    m.llama("cinta-diaria", "--enciende", rc=7, rc_liq=7)
    assert _pasos(m) == ["programa --marca-encendida"]


def test_si_no_se_puede_habilitar_no_queda_marcada(m):
    doble = m.bin / "systemctl"
    doble.write_text(doble.read_text().replace("case $cmd in", 'if [[ $1 == enable ]]; then exit 1; fi\ncase $cmd in', 1))
    m.llama("cinta-diaria", "--enciende", rc=1)
    assert _pasos(m) == ["programa --marca-encendida", f"enable --now {T}", "programa --marca-apagada"]


def test_estado_y_seco_no_cambian_nada(m):
    texto = m.llama("cinta-diaria", "--estado")
    assert _pasos(m)[-1] == "programa --estado" and "salida del diario" in texto and "temporizador:" in texto
    assert not [x for x in _pasos(m) if re.match("enable|disable|start|stop", x)]
    m.llama("cinta-diaria", "--seco")
    assert _pasos(m) == ["programa --seco"]


@pytest.mark.parametrize("args", [(), ("--marca-encendida",), ("--escribe",), ("--seco", "--enciende"), ("--enciende", "2026-12-01")])
def test_lo_que_no_es_uno_de_los_cuatro_se_rechaza(m, args):
    m.rechaza("cinta-diaria", *args)


def test_sin_el_temporizador_instalado_lo_dice(m):
    (m.raiz / "etc/systemd/system" / T).unlink()
    m.rechaza("cinta-diaria", "--enciende")
    assert "no está instalado" in m.dicho


# --- el despliegue ------------------------------------------------------------------------------------------------------------------------


def _con_cinta(tmp_path, dice: str) -> dict:
    """El banco del despliegue con la cinta instalada; `dice`: lo que hace systemctl is-enabled de su temporizador."""
    b = _banco(tmp_path, recupera=True)
    for x in (T, "coinalyze-cinta.service"):
        (tmp_path / "units" / x).write_text("[Unit]\n", encoding="utf-8")
    _x(tmp_path / "bin/systemctl", SYSTEMCTL.replace('case "$cmd" in', f'case "$cmd $1" in "is-enabled {T}") {dice} ;; esac\ncase "$cmd" in', 1))
    return b


@pytest.mark.parametrize("dice, arranca, aviso", [("exit 0", True, False), ("exit 1", False, False), ("echo 'Failed to connect to bus'; exit 1", False, True)])
def test_el_despliegue_la_para_y_solo_la_arranca_si_estaba_habilitada(tmp_path, dice, arranca, aviso):
    b = _con_cinta(tmp_path, dice)
    r = _despliega(b)
    assert r.returncode == 0
    lineas = _log(b, "systemctl.log").splitlines()
    para = lineas.index("stop coinalyze-recupera.timer coinalyze-recupera.service coinalyze-cinta.timer coinalyze-cinta.service")
    assert para < next(i for i, x in enumerate(lineas) if x.startswith("stop coinalyze-api"))
    (start,) = [x for x in lineas if x.startswith("start coinalyze-recupera.timer")]
    assert (T in start) is arranca
    # CAB-2 (CER1-N14): encendida, y si corria o paso su hora, el despliegue la vuelve a lanzar al acabar; apagada, nunca
    lanza = [x for x in lineas if x.startswith(("start", "restart", "enable")) and "coinalyze-cinta.service" in x]
    assert set(lanza) <= ({"start --no-block coinalyze-cinta.service"} if arranca else set()) and len(lanza) <= 1
    assert (f"no se sabe si {T} esta habilitada" in r.stdout + r.stderr) is aviso


def test_sin_instalar_el_despliegue_no_la_nombra(tmp_path):
    b = _banco(tmp_path, recupera=True)
    assert _despliega(b).returncode == 0
    assert "coinalyze-cinta" not in _log(b, "systemctl.log")


# --- la vigia -----------------------------------------------------------------------------------------------------------------------------

AHORA = datetime(2026, 12, 25, 21, tzinfo=UTC)
NADA = {"minutos": 0, "venues": {}, "primero": None}


def _c(hace_h: float | None = 6, encendida_h: float = 100, atascados=NADA) -> dict:
    return {"encendida": (AHORA - timedelta(hours=encendida_h)).isoformat(), "desde": "2026-12-21",
            "ts": None if hace_h is None else (AHORA - timedelta(hours=hace_h)).isoformat(), "atascados": atascados, "sin_fichero": 0, "paro": None}


def _p(cinta) -> dict:
    return vigia.problemas(AHORA, {"ActiveState": "active"}, None, None, AHORA - timedelta(minutes=1), True, True, None, cinta=cinta)


def test_treinta_horas_justas_no_es_rojo_y_un_segundo_mas_si():
    assert _p(_c(30)) == {}
    assert set(_p(_c(30 + 1 / 3600))) == {"cinta_diaria"}


def test_recien_encendida_cuenta_desde_el_encendido():
    assert _p(_c(None, 29)) == {}
    assert "ninguna vez" in _p(_c(None, 31))["cinta_diaria"]
    assert _p(_c(200, 2)) == {}  # apagada una semana y vuelta a encender: su ultimo latido es viejo y no es una averia


def test_apagada_o_sin_mirar_no_dice_nada():
    assert _p({"encendida": None}) == _p(False) == _p(None) == {}


def test_los_minutos_atascados_dicen_cuantos_y_de_donde():
    p = _p(_c(atascados={"minutos": 4, "venues": {"okx_swap": 1, "bybit_linear": 3}, "primero": "2026-12-20 01:10Z"}))
    assert set(p) == {"cinta_atascada"} and p["cinta_atascada"].startswith("4 minuto(s)")
    assert "bybit_linear 3, okx_swap 1" in p["cinta_atascada"] and "2026-12-20 01:10Z" in p["cinta_atascada"]


def test_los_de_un_fichero_que_no_salio_tambien_cuentan_y_se_dicen():
    p = _p(_c(atascados={"minutos": 5, "venues": {"bybit_spot": 5}, "primero": "2026-12-20", "sin_fichero": 3}))
    assert "de 3, su fichero no salio en ese plazo" in p["cinta_atascada"]


def test_un_latido_de_antes_de_volver_a_encenderla_no_acusa_a_nadie():
    viejo = _c(200, 2, {"minutos": 4, "venues": {"bybit_linear": 4}, "primero": "2026-12-10"})
    assert _p(viejo) == {} and "cinta_atascada" in _sin(viejo)      # sin juzgar hasta la primera corrida
    assert set(_p({**viejo, "ts": viejo["encendida"]})) == {"cinta_atascada"}


def _sin(cinta) -> dict:
    return vigia.sin_leer(None, None, None, ahora=AHORA, cinta=cinta)


def test_sin_poder_leer_queda_sin_juzgar_y_no_resuelve():
    assert {"cinta_diaria", "cinta_atascada"} <= set(_sin(None))
    assert "cinta_atascada" in _sin(_c(None)) and "cinta_diaria" not in _sin(_c(None))
    assert not {"cinta_diaria", "cinta_atascada"} & (set(_sin(_c())) | set(_sin({"encendida": None})) | set(_sin(False)))


def test_lo_que_lee_del_disco(tmp_path, capsys):
    assert vigia.lee_cinta(tmp_path) == vigia.lee_cinta(tmp_path / "no") == {"encendida": None}
    e, x = tmp_path / "encendida.json", tmp_path / "latido.json"
    x.write_text(json.dumps({"ts": AHORA.isoformat(), "atascados": NADA, "sin_fichero": 2, "paro": "el 429", "venues": {}}), encoding="utf-8")
    assert vigia.lee_cinta(tmp_path) == {"encendida": None}  # apagada manda, aunque quede un latido
    e.write_text(json.dumps({"desde": "2026-12-24", "ts": AHORA.isoformat()}), encoding="utf-8")
    assert vigia.lee_cinta(tmp_path) == {"encendida": AHORA.isoformat(), "desde": "2026-12-24", "ts": AHORA.isoformat(), "atascados": NADA,
                                         "sin_fichero": 2, "paro": "el 429"}
    x.write_text("{", encoding="utf-8")
    assert vigia.lee_cinta(tmp_path)["ts"] is None
    x.unlink()
    capsys.readouterr()
    assert vigia.lee_cinta(tmp_path)["ts"] is None and capsys.readouterr().out == ""  # aun sin latido: no es un fallo
    for malo in ("", "[]", "{}", '{"desde": "2026-12-24", "ts": "ayer"}'):
        e.write_text(malo, encoding="utf-8")
        assert vigia.lee_cinta(tmp_path) is None
        assert "CAUSA=VIGIA_CINTA" in capsys.readouterr().out


def test_los_dos_guiones_se_leen():
    for x in ("coin-op", "deploy-coinalyze"):
        subprocess.run(["bash", "-n", str(ROOT / "deploy/140" / x)], check=True)

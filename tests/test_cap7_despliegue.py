"""CAP-7 · ws y scalp oyen lo mismo que orderflow, y el minuto que se les corta sale de el (app/minuto_entero.py): el despliegue no los
reinicia a la vez. deploy/140/deploy-coinalyze corrido ENTERO sobre el banco R1, con un psql doble que dice si orderflow ya oyo un minuto
entero. Que ese minuto baste lo prueba test_cap7_minutos.py, con los procesos y la base de verdad."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import pytest
from test_deploy_reinicio import PARTOF, SERVICIOS, _banco_r1, _efectos
from test_deploy_wrapper import NUEVO, VIEJO, _current, _despliega, _log, _tar, _x

from app import minuto_entero, orderflow

ENVOLTORIO = Path(__file__).resolve().parents[1] / "deploy/140/deploy-coinalyze"
API, ORDERFLOW, WS, SCALP = "coinalyze-api", "coinalyze-orderflow", "coinalyze-ws", "coinalyze-scalp"
# Cada pregunta deja «espera <desde>» en el mismo log que los reinicios. Contesta la linea de $SB/dice que toca (la ultima, siempre).
PSQL = r"""#!/bin/bash
case "$*" in *orderflow_cobertura*) ;; *) echo "$*" >> "$SB/psql.log"; echo 0; exit 0 ;; esac
[[ "$*" =~ to_timestamp\(([0-9]+)\) ]]; echo "espera ${BASH_REMATCH[1]}" >> "$SB/efecto.log"
n=$(grep -c '^espera ' "$SB/efecto.log")
mapfile -t dice < "$SB/dice"
r="${dice[n - 1]-${dice[-1]}}"
case "$r" in cae) echo 'psql: error: connection refused' >&2; exit 2 ;; cuelga) exec sleep 60 ;; *) echo "$r" ;; esac
"""


def _banco(tmp_path: Path, *cambian: str, dice: str = "0\n1", techo: int = 230, **mas: str) -> dict:
    modulo = {ORDERFLOW: "app/orderflow.py", WS: "app/ws_collector.py", SCALP: "app/scalp_collector.py"}
    b = _banco_r1(tmp_path, {"app/api.py": "# cambio\n", **{modulo[u]: "# cambio\n" for u in cambian}, **mas}, smoke_max=30)
    _x(b["sb"] / "bin/psql", PSQL)
    (b["sb"] / "dice").write_text(dice + "\n", encoding="utf-8")
    texto = b["wrapper"].read_text(encoding="utf-8")
    for k, v in (("CAPTURAS_TECHO", techo), ("CAPTURAS_SLEEP", 1)):
        texto = re.sub(rf"^{k}=.*$", f"{k}={v}", texto, count=1, flags=re.M)
    b["wrapper"].write_text(texto, encoding="utf-8")
    return b


def _systemctl(b: dict, antes: str) -> None:
    """El doble de siempre, con `antes` por delante."""
    f = b["sb"] / "bin/systemctl"
    f.rename(b["sb"] / "bin/systemctl-doble")
    _x(f, "#!/bin/bash\n" + antes + '\nexec systemctl-doble "$@"\n')


def _motivo(b: dict) -> str:
    return json.loads((b["sb"] / "ultimo-despliegue.json").read_text(encoding="utf-8"))["motivo"]


def _releases(b: dict, *unidades: str) -> set[str]:
    return {Path(os.readlink(b["sb"] / "proc" / (b["sb"] / f"pid-{u}").read_text().strip() / "cwd")).name for u in unidades}


def _paradas(b: dict) -> list[str]:
    return [u for u in (*SERVICIOS, *PARTOF) if (b["sb"] / f"parado-{u}").exists()]


def _todas_del_nuevo(b: dict, *unidades: str) -> None:
    assert _current(b) == NUEVO and _releases(b, *unidades) == {NUEVO} and not _paradas(b)


def _reinicios(b: dict) -> list[str]:
    return [e.split()[1] if e.startswith("restart") else e.split()[0] for e in _efectos(b)]


# --------------------------------------------------------------------------------------------- el orden
def test_primero_orderflow_y_las_otras_dos_cuando_ya_ha_oido_un_minuto_entero(tmp_path):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0\n0\n1", **{"app/libro_util.py": "y = 2\n"})
    antes = int(time.time())
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _reinicios(b) == [ORDERFLOW, API, "coinalyze-libro", "espera", "espera", "espera", WS, SCALP]
    # solo vale un minuto que empezo con orderflow ya reiniciado, y se pregunta siempre por el mismo instante
    desde = {int(e.split()[1]) for e in _efectos(b) if e.startswith("espera")}
    assert len(desde) == 1 and antes <= desde.pop() <= int(time.time())
    _todas_del_nuevo(b, ORDERFLOW, WS, SCALP, API, "coinalyze-libro")
    assert "orderflow oye: tiene un minuto entero" in _log(b, "log/deploy.log")
    assert "WARNING: orderflow" not in r.stderr and _motivo(b) == "smoke OK"


@pytest.mark.parametrize("cambian", [(WS,), (SCALP,), (WS, SCALP), (ORDERFLOW,), ()], ids=["ws", "scalp", "ws+scalp", "orderflow", "api"])
def test_sin_las_dos_partes_en_el_plan_no_se_espera(tmp_path, cambian):
    b = _banco(tmp_path, *cambian, dice="0")
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _reinicios(b) == [API, *cambian]
    assert "esperan a que orderflow" not in r.stderr


@pytest.mark.parametrize("una", [WS, SCALP])
def test_con_orderflow_y_una_sola_de_las_otras_tambien_se_espera(tmp_path, una):
    b = _banco(tmp_path, ORDERFLOW, una)
    assert _despliega(b).returncode == 0
    assert _reinicios(b) == [ORDERFLOW, API, "espera", "espera", una]


def test_el_camino_con_esquema_para_todo_y_no_espera(tmp_path):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0", **{"sql/schema.sql": "SELECT 2;\n"})
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert not [e for e in _efectos(b) if e.startswith(("espera", "restart"))] and f"stop {WS}" in _efectos(b)


# --------------------------------------------------------------------------------------------- lo que sale mal
@pytest.mark.parametrize("dice", ["0", "cae", "", "ERROR: x"], ids=["no-oye", "sin-base", "vacio", "basura"])
def test_al_techo_se_sigue_como_siempre_y_el_desenlace_lo_dice(tmp_path, dice):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice=dice, techo=3)
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _reinicios(b)[-2:] == [WS, SCALP]
    _todas_del_nuevo(b, ORDERFLOW, WS, SCALP)
    aviso = "orderflow sin un minuto entero en 3 s: ws y scalp se reinician sin el, y el minuto que se les corta puede quedarse corto"
    assert f"WARNING: {aviso}" in _log(b, "log/deploy.log") and _motivo(b) == f"smoke OK; {aviso}"


def test_un_psql_que_no_contesta_no_pasa_del_techo(tmp_path):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="cuelga", techo=3)
    t = time.monotonic()
    r = _despliega(b)
    assert r.returncode == 0 and time.monotonic() - t < 40, r.stderr[-3000:]
    _todas_del_nuevo(b, ORDERFLOW, WS, SCALP)


def test_el_techo_y_lo_que_tarda_una_pregunta_caben_en_los_cuatro_minutos():
    texto = ENVOLTORIO.read_text(encoding="utf-8")
    techo, duerme = (int(re.search(rf"^{k}=(\d+)$", texto, flags=re.M).group(1)) for k in ("CAPTURAS_TECHO", "CAPTURAS_SLEEP"))
    pregunta = sum(map(int, re.search(r"timeout -k (\d+) (\d+) psql", texto).groups()))
    assert techo + duerme + pregunta <= 240
    assert techo >= 60 + 60 + orderflow.ESCRIBE_S + 60, "y cabe perder el primer minuto"


def test_orderflow_que_muere_al_nacer_no_hace_esperar(tmp_path):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0")
    b["env"]["FAILED_UNIT"] = ORDERFLOW
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _reinicios(b) == [ORDERFLOW, API, WS, SCALP]
    assert "quedan PARADAS; arrancarlas: systemctl start coinalyze-orderflow" in _motivo(b) and "orderflow no corre: ws y scalp" in _motivo(b)
    assert _releases(b, WS, SCALP) == {NUEVO}


@pytest.mark.parametrize("dice", ["echo activating; exit 3", "echo 'Failed to connect to bus: x' >&2; exit 1"],
                         ids=["entre-dos-intentos", "systemd-no-contesta"])
def test_si_systemd_no_dice_que_no_corre_se_le_sigue_esperando(tmp_path, dice):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0\n0\n1")
    _systemctl(b, f'if [ "$*" = "is-active {ORDERFLOW}" ] && [ "$(grep -c "^espera " "$SB/efecto.log")" -lt 2 ]; then {dice}; fi')
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _reinicios(b).count("espera") == 3 and _motivo(b) == "smoke OK"


def test_si_orderflow_no_se_deja_reiniciar_se_vuelve_atras_sin_esperar(tmp_path):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0")
    _systemctl(b, f'if [ "$*" = "restart {ORDERFLOW}" ] && [ ! -e "$SB/ya" ]; then touch "$SB/ya"; echo no >&2; exit 1; fi')
    r = _despliega(b)
    assert r.returncode == 1 and _current(b) == VIEJO, r.stderr[-3000:]
    assert "espera" not in _reinicios(b) and _releases(b, ORDERFLOW, WS, SCALP, API) == {VIEJO} and not _paradas(b)


def test_el_smoke_que_falla_vuelve_atras_de_una_vez(tmp_path):
    """La vuelta no espera a nadie: lo que esta puesto no vale."""
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="1")
    (b["sb"] / "fuente/scripts/smoke_test.sh").write_text(
        f'#!/bin/bash\n# smoke-contract: 2\ncase "$(readlink "$SB/opt/current")" in *{NUEVO}) echo malo; exit 86 ;; esac\n', encoding="utf-8")
    _tar(b["sb"] / "fuente", b["sb"] / "github.tgz", "achavezl911-coinanalyze-aaaaaaa")
    r = _despliega(b)
    assert r.returncode == 10 and _current(b) == VIEJO, r.stderr[-3000:]
    ef = _reinicios(b)
    assert sorted(ef[ef.index(SCALP) + 1:]) == sorted((ORDERFLOW, WS, SCALP, API))
    assert _releases(b, ORDERFLOW, WS, SCALP, API) == {VIEJO} and not _paradas(b)


# --------------------------------------------------------------------------------------------- cortada en medio de la espera
def _hasta_la_espera(b: dict) -> subprocess.Popen:
    p = subprocess.Popen(["bash", str(b["wrapper"]), "deploy", NUEVO], env=b["env"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    fin = time.monotonic() + 60
    while "espera " not in _log(b, "efecto.log"):
        assert p.poll() is None and time.monotonic() < fin
        time.sleep(0.05)
    return p


@pytest.mark.parametrize("senal", [signal.SIGTERM, signal.SIGHUP])
def test_una_senal_en_la_espera_deja_todo_en_el_release_de_antes(tmp_path, senal):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0")
    p = _hasta_la_espera(b)
    os.killpg(p.pid, senal)
    # Van por su trampa: sin ella, a veces SIGHUP mataba a bash sin pasar por la guarda y todo se quedaba a medias (CAP7-N8)
    assert p.wait(60) == 128 + senal and _current(b) == VIEJO
    assert "una senal corto la orden" in _motivo(b) and "esperando a orderflow" not in _motivo(b)
    assert _releases(b, ORDERFLOW, WS, SCALP, API) == {VIEJO} and not _paradas(b)
    assert not [f for f in b["sb"].iterdir() if "en-curso" in f.name]


@pytest.mark.parametrize("primera", [signal.SIGHUP, signal.SIGTERM])
@pytest.mark.parametrize("segunda", [signal.SIGHUP, signal.SIGTERM])
def test_otra_senal_detras_no_corta_la_vuelta_atras(tmp_path, primera, segunda):
    """CAP7-N11: llega cuando la guarda ha empezado y aun no se ha hecho sorda; se le abre ese hueco para que caiga dentro."""
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0")
    texto = b["wrapper"].read_text(encoding="utf-8")
    assert texto.count("\ncierra_stage(){ ") == 1
    b["wrapper"].write_text(texto.replace("\ncierra_stage(){ ", '\ncierra_stage(){ [ "$DEPLOY_SWITCHED" != 1 ] || { : > "$SB/en-guarda"; sleep 2; }; '), encoding="utf-8")
    p = _hasta_la_espera(b)
    os.killpg(p.pid, primera)
    fin = time.monotonic() + 30
    while not (b["sb"] / "en-guarda").exists():
        assert p.poll() is None and time.monotonic() < fin
        time.sleep(0.02)
    os.killpg(p.pid, segunda)
    assert p.wait(60) == 128 + primera and _current(b) == VIEJO and "una senal corto la orden" in _motivo(b)
    assert _releases(b, ORDERFLOW, WS, SCALP, API) == {VIEJO} and not _paradas(b)


def test_matada_en_la_espera_la_cierra_la_siguiente_orden(tmp_path):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0")
    p = _hasta_la_espera(b)
    os.killpg(p.pid, signal.SIGKILL)
    p.wait(60)
    # mientras tanto nadie esta parado: orderflow oye en el nuevo, y las otras dos, en el de antes
    assert not _paradas(b) and _releases(b, ORDERFLOW) == {NUEVO} and _releases(b, WS, SCALP) == {VIEJO}
    # y lo que se lee dice que hay dos releases en marcha, no solo que algo puede estar parado (CAP7-N7)
    assert "coinalyze-ws coinalyze-scalp pueden seguir en el release de antes, esperando a orderflow" in _motivo(b)
    (b["sb"] / "dice").write_text("1\n", encoding="utf-8")
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    _todas_del_nuevo(b, ORDERFLOW, WS, SCALP)
    assert not [f for f in b["sb"].iterdir() if "en-curso" in f.name] and "release de antes" not in _motivo(b)


def test_otra_orden_mientras_espera_se_niega_y_no_toca_nada(tmp_path):
    b = _banco(tmp_path, ORDERFLOW, WS, SCALP, dice="0")
    p = _hasta_la_espera(b)
    for orden in (["deploy", NUEVO], ["rollback"]):
        r = subprocess.run(["bash", str(b["wrapper"]), *orden], env=b["env"], text=True, capture_output=True, timeout=60, check=False)
        assert r.returncode == 14 and "already running" in r.stderr
    assert [u for u in _reinicios(b) if u != "espera"] == [ORDERFLOW, API]
    (b["sb"] / "dice").write_text("1\n", encoding="utf-8")
    assert p.wait(60) == 0
    _todas_del_nuevo(b, ORDERFLOW, WS, SCALP)


# --------------------------------------------------------------------------------------------- lo que se pregunta
def test_la_pregunta_es_por_los_mercados_y_monedas_que_leen_ws_y_scalp():
    sql = re.search(r'^CAPTURAS_SQL="(.*?)"$', ENVOLTORIO.read_text(encoding="utf-8"), flags=re.M | re.S).group(1)
    venues = [*minuto_entero.FUTUROS.venues.values(), *minuto_entero.CONTADO.venues.values()]
    assert sorted(re.findall(r"'(\w+)'", sql)) == sorted(venues)
    assert int(re.search(r"count\(\*\) = (\d+)", sql).group(1)) == len(venues) * len(orderflow.ACTIVOS)

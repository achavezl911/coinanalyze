"""T4 A (PR 8): deploy-coinalyze instala las unidades de deploy/140/unidades.txt desde el release.

Sobre el banco R1 de test_deploy_reinicio.py (wrapper ENTERO, systemctl doble que apunta cada llamada y cada efecto):
el candidato que sirve GitHub lleva el deploy/ de este repo, y $SB/units (UNIT_DIR) arranca con las unidades del
manifiesto ya instaladas. Solo lo que difiere se instala (el viejo a .prev) y se recarga; lo igual no se toca ni se
reinicia; el rollback y la guarda de salida devuelven los .prev.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_deploy_reinicio import PARTOF, SERVICIOS, _banco_r1, _efectos, _tocadas
from test_deploy_wrapper import (
    HUECO_TOLERADO,
    NUEVO,
    ROOT,
    VIEJO,
    _current,
    _despliega,
    _log,
    _resultado,
    _rollback,
    _tar,
)

MANIFIESTO = [tuple(x.split()) for x in (ROOT / "deploy/140/unidades.txt").read_text(encoding="utf-8").splitlines()
              if x.strip() and not x.startswith("#")]
ORDERFLOW_VIEJA = "[Service]\nPartOf=coinalyze-api.service\nMemoryMax=256M\n"
PG = "postgresql@17-main.service.d/10-restart.conf"


def _banco_u(tmp_path: Path, cambios: dict[str, str], *, viejas: dict[str, str | None] | None = None,
             manifiesto: str | None = None, **kw) -> dict:
    """Banco R1 cuyo candidato trae deploy/ del repo, con las unidades del manifiesto instaladas iguales salvo `viejas`
    (destino -> texto instalado; None = no instalado)."""
    b = _banco_r1(tmp_path, cambios, **kw)
    sb = b["sb"]
    shutil.copytree(ROOT / "deploy", sb / "fuente" / "deploy", dirs_exist_ok=True)
    if manifiesto is not None:
        (sb / "fuente" / "deploy/140/unidades.txt").write_text(manifiesto, encoding="utf-8")
    _tar(sb / "fuente", sb / "github.tgz", "achavezl911-coinanalyze-aaaaaaa")
    for src, dst in MANIFIESTO:
        (sb / "units" / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / src, sb / "units" / dst)
    for dst, texto in (viejas or {}).items():
        if texto is None:
            (sb / "units" / dst).unlink()
        else:
            (sb / "units" / dst).write_text(texto, encoding="utf-8")
    return b


def _unidad(b: dict, dst: str) -> Path:
    return b["sb"] / "units" / dst


def _del_repo(dst: str) -> str:
    return (ROOT / dict((d, s) for s, d in MANIFIESTO)[dst]).read_text(encoding="utf-8")


def _prevs(b: dict) -> set[str]:
    return {str(p.relative_to(b["sb"] / "units")) for p in (b["sb"] / "units").rglob("*.prev")}


def _recargas(b: dict) -> list[int]:
    return [i for i, x in enumerate(_log(b, "systemctl.log").splitlines()) if x.strip() == "daemon-reload"]


def _cambia_orderflow_y_falta_pg(tmp_path: Path, **kw) -> dict:
    return _banco_u(tmp_path, {"app/api.py": "# cambio\n"},
                    viejas={"coinalyze-orderflow.service": ORDERFLOW_VIEJA, PG: None}, **kw)


@pytest.mark.parametrize("camino", ["parcial", "completo"])
def test_resultado_del_despliegue_y_unidades_por_nombre(tmp_path, camino):
    completo = camino == "completo"
    cambios = {"sql/schema.sql": "SELECT 2;\n"} if completo else {}
    viejas = {} if completo else {f"{u}.service": "PartOf=coinalyze-api.service\n" for u in PARTOF}
    b = _banco_u(tmp_path, cambios, viejas=viejas)
    r = _despliega(b, ESCENA="hueco")
    assert r.returncode == 0, r.stderr[-2000:]
    unidades = [*SERVICIOS, *PARTOF] if completo else ["coinalyze-api", *PARTOF]
    reiniciadas = sorted([*unidades, "coinalyze-recupera.timer", "coinalyze-cinta.timer"] if completo else unidades)
    res = _resultado(b)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", res.pop("ts"))
    assert res == {"candidato": NUEVO, "anterior": VIEJO, "resultado": "ok", "motivo": "smoke OK",
                   "tolerados": [HUECO_TOLERADO], "camino": camino, "reiniciadas": reiniciadas}
    if not completo:
        assert _efectos(b) == [f"restart {u}" for u in unidades]


def test_un_fallo_antes_del_reinicio_no_anota_el_plan(tmp_path):
    b = _banco_u(tmp_path, {})
    (b["sb"] / "unidades-cambiadas.txt").mkdir()  # install_units no puede abrir su registro
    assert _despliega(b).returncode != 0
    assert _efectos(b) == []
    res = _resultado(b)
    assert res["camino"] == "parcial" and res["reiniciadas"] == []


def test_el_rollback_manual_reinicia_todas_las_instaladas(tmp_path):
    b = _banco_u(tmp_path, {})
    assert _despliega(b).returncode == 0
    assert _resultado(b)["reiniciadas"] == ["coinalyze-api"]
    assert _rollback(b).returncode == 0
    res = _resultado(b)
    assert res["camino"] == "completo"
    assert res["reiniciadas"] == sorted([*SERVICIOS, *PARTOF, "coinalyze-recupera.timer", "coinalyze-cinta.timer"])
    assert f"restart {' '.join((*SERVICIOS, *PARTOF))}" in _log(b, "systemctl.log").splitlines()


def test_solo_lo_que_cambia_se_instala_con_su_prev_se_recarga_una_vez_y_se_reinicia(tmp_path):
    b = _cambia_orderflow_y_falta_pg(tmp_path)
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _current(b) == NUEVO
    for _, dst in MANIFIESTO:
        assert _unidad(b, dst).read_text(encoding="utf-8") == _del_repo(dst), dst
    assert (_unidad(b, "coinalyze-orderflow.service.prev")).read_text(encoding="utf-8") == ORDERFLOW_VIEJA
    assert _prevs(b) == {"coinalyze-orderflow.service.prev"}, "lo igual no se toca; un fichero nuevo no deja .prev"
    recargas = _recargas(b)
    assert len(recargas) == 1, _log(b, "systemctl.log")
    primer_reinicio = next(i for i, x in enumerate(_log(b, "systemctl.log").splitlines()) if x.startswith("restart"))
    assert recargas[0] < primer_reinicio, "daemon-reload antes de reiniciar con la unidad nueva"
    # orderflow por su unidad (y la API, como siempre); postgres y nginx solo se recargan; nada mas se reinicia.
    assert _tocadas(b) == {"coinalyze-api", "coinalyze-orderflow"}, _efectos(b)
    assert "restart plan: coinalyze-orderflow restart (its unit file changed)" in r.stderr
    assert "units: postgresql@17-main changed -> daemon-reload only (not restarted)" in r.stderr
    assert "units: 2 changed, daemon-reload done" in r.stderr


def test_si_nada_cambia_ni_se_recarga_ni_queda_prev(tmp_path):
    b = _banco_u(tmp_path, {"app/api.py": "# cambio\n"})
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _recargas(b) == [] and _prevs(b) == set()
    assert _tocadas(b) == {"coinalyze-api"}, _efectos(b)
    assert f"units: the {len(MANIFIESTO)} files of deploy/140/unidades.txt already match the release" in r.stderr


def test_el_camino_completo_instala_antes_de_arrancar(tmp_path):
    b = _banco_u(tmp_path, {"sql/schema.sql": "SELECT 2;\n"},
                 viejas={"coinalyze-orderflow.service": ORDERFLOW_VIEJA})
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _unidad(b, "coinalyze-orderflow.service").read_text(encoding="utf-8") == _del_repo(
        "coinalyze-orderflow.service")
    log = _log(b, "systemctl.log").splitlines()
    assert len(_recargas(b)) == 1
    assert _recargas(b)[0] < next(i for i, x in enumerate(log) if x.startswith("start")), log
    for accion in ("stop", "start"):
        assert f"{accion} {' '.join((*SERVICIOS, *PARTOF))}" in log


@pytest.mark.parametrize("habilitado", [False, True])
def test_el_camino_completo_solo_arranca_el_bot_si_esta_habilitado(tmp_path, habilitado):
    bot = "coinalyze-bot"
    b = _banco_u(tmp_path, {"sql/schema.sql": "SELECT 2;\n"})
    assert _unidad(b, f"{bot}.service").is_file()
    r = _despliega(b, DISABLED_UNIT="" if habilitado else bot)
    assert r.returncode == 0, r.stderr[-2000:]
    res = _resultado(b)
    assert res["camino"] == "completo"
    assert f"stop {bot}" in _efectos(b)
    assert (f"start {bot}" in _efectos(b)) == habilitado
    assert (bot in res["reiniciadas"]) == habilitado


def test_el_rollback_devuelve_los_prev_y_saca_a_prev_el_fichero_nuevo(tmp_path):
    b = _cambia_orderflow_y_falta_pg(tmp_path)
    assert _despliega(b).returncode == 0
    n = len(_recargas(b))
    r = subprocess.run(["bash", str(b["wrapper"]), "rollback"], env=b["env"], text=True, capture_output=True,
                       timeout=120, check=False)
    assert r.returncode == 0, r.stderr[-3000:]
    assert _current(b) == VIEJO
    assert _unidad(b, "coinalyze-orderflow.service").read_text(encoding="utf-8") == ORDERFLOW_VIEJA
    assert _unidad(b, "coinalyze-orderflow.service.prev").read_text(encoding="utf-8") == _del_repo(
        "coinalyze-orderflow.service")
    assert not _unidad(b, PG).exists(), "el drop-in que no estaba vuelve a no estar"
    assert _unidad(b, PG + ".prev").exists()  # systemd no lee un .d/*.prev: solo *.conf
    assert len(_recargas(b)) == n + 1
    # Lo que no cambio sigue igual y sin .prev.
    assert _unidad(b, "coinalyze-api.service").read_text(encoding="utf-8") == _del_repo("coinalyze-api.service")
    assert _prevs(b) == {"coinalyze-orderflow.service.prev", PG + ".prev"}


def test_un_humo_que_falla_devuelve_las_unidades_antes_de_reiniciar(tmp_path):
    b = _cambia_orderflow_y_falta_pg(tmp_path, smoke_max=2)
    r = _despliega(b, ESCENA="muerto")
    assert r.returncode == 10, r.stderr[-3000:]
    assert _current(b) == VIEJO
    assert _unidad(b, "coinalyze-orderflow.service").read_text(encoding="utf-8") == ORDERFLOW_VIEJA
    assert not _unidad(b, PG).exists()
    log = _log(b, "systemctl.log").splitlines()
    recargas = _recargas(b)
    assert len(recargas) == 2, log
    ultimos = [i for i, x in enumerate(log) if x.startswith("restart")]
    assert recargas[1] < ultimos[-1], "la guarda recarga las unidades viejas antes de volver a reiniciar"
    assert _resultado(b)["reiniciadas"] == ["coinalyze-api", "coinalyze-orderflow"]


def test_un_manifiesto_con_una_ruta_que_sale_del_release_no_toca_nada(tmp_path):
    malo = (ROOT / "deploy/140/unidades.txt").read_text(encoding="utf-8") + "deploy/../../etc/passwd x.service\n"
    b = _banco_u(tmp_path, {"app/api.py": "# cambio\n"}, manifiesto=malo,
                 viejas={"coinalyze-orderflow.service": ORDERFLOW_VIEJA})
    r = _despliega(b)
    assert r.returncode == 4, r.stderr[-3000:]
    assert "units: bad line in deploy/140/unidades.txt" in r.stderr
    assert _current(b) == VIEJO
    assert _efectos(b) == [] and _recargas(b) == []
    assert _unidad(b, "coinalyze-orderflow.service").read_text(encoding="utf-8") == ORDERFLOW_VIEJA


def test_un_release_sin_manifiesto_no_toca_las_unidades_y_lo_dice(tmp_path):
    b = _banco_r1(tmp_path, {"app/api.py": "# cambio\n"})
    antes = {p: p.read_bytes() for p in (b["sb"] / "units").rglob("*") if p.is_file()}
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "has no deploy/140/unidades.txt -> installed units left as they are (release before PR 8)" in r.stderr
    assert {p: p.read_bytes() for p in (b["sb"] / "units").rglob("*") if p.is_file()} == antes
    assert _recargas(b) == []

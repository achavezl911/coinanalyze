"""REINICIO R1: un despliegue que no cambia el esquema ni el codigo de un colector no lo reinicia.

deploy/140/deploy-coinalyze corrido ENTERO sobre el banco de test_deploy_wrapper.py (rutas a un tmp, dobles en el PATH),
con un systemctl doble que ademas imita el arrastre de las unidades antiguas: orderflow, libro y bot llevaban
PartOf=coinalyze-api.service (un stop/restart de la API los arrastra salvo con --job-mode=ignore-requirements) y
WantedBy=coinalyze-api.service (un start de la API los arranca). Cada efecto sobre una unidad queda en efecto.log, y el
MainPID de cada una tiene su cwd en $SB/proc/<pid>/cwd: el release del que corre.
"""

from __future__ import annotations

import gzip
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_deploy_wrapper import (
    NUEVO,
    PG_DUMP_BUENO,
    PSQL_ENTERO,
    ROOT,
    VIEJO,
    _banco,
    _current,
    _despliega,
    _log,
    _release,
    _tar,
    _x,
)

PARTOF = ("coinalyze-orderflow", "coinalyze-libro", "coinalyze-bot", "coinalyze-derivados")
SERVICIOS = ("coinalyze-api", "coinalyze-ingest", "coinalyze-ws", "coinalyze-scalp", "coinalyze-daily")
COLECTORES = ("coinalyze-ingest", "coinalyze-ws", "coinalyze-scalp", "coinalyze-daily", *PARTOF)

SYSTEMCTL = r"""#!/usr/bin/env bash
echo "$*" >> "$SB/systemctl.log"
modo=normal; args=(); callado=""
for a in "$@"; do
  case "$a" in
    --job-mode=ignore-requirements|--job-mode=ignore-dependencies) modo=ignora ;;
    --quiet) callado=1 ;;
    --job-mode=*|--no-block) ;;
    *) args+=("$a") ;;
  esac
done
set -- "${args[@]}"
cmd=$1; shift
desde=""
# De una unidad cuyo fichero no vale, lo que contesta systemd 257: vacia o enlazada a /dev/null, «masked»; perdida, «not-found»; con algo
# dentro y sin su seccion, no la carga. Parar una que no esta cargada ni corre da 5, y las demas se paran igual.
carga=""
mira(){
  local f="$SB/units/${1%.service}.service" t=""
  case "$1" in *.timer) f="$SB/units/$1" ;; esac
  carga=""
  if [ ! -e "$f" ]; then carga=not-found
  elif [ ! -s "$f" ]; then carga=masked
  else
    IFS= read -r -d '' t < "$f"
    case "$t" in *'[Service]'*|*'[Timer]'*|*WorkingDirectory=*|*PartOf=*) ;; *) carga=bad-setting ;; esac
  fi
}
case "$cmd" in is-enabled|is-active) mira "$1" ;; esac
case "$cmd $carga" in
  'is-enabled masked') [ -n "$callado" ] || echo masked; exit 1 ;;
  'is-enabled not-found') [ -n "$callado" ] || echo not-found; exit 4 ;;
  'is-active not-found') [ ! -e "$SB/parado-${1%.service}" ] || { [ -n "$callado" ] || echo inactive; exit 4; } ;;
esac
mal=0
efecto(){  # con lo menos posible fuera de bash: lo llama cada orden, por cada unidad
  echo "$1 $2" >> "$SB/efecto.log"
  if [ "$1" = stop ]; then
    : > "$SB/parado-$2"; echo 0 > "$SB/pid-$2"
  else
    [ ! -e "$SB/parado-$2" ] || /bin/rm -f "$SB/parado-$2"
    n=100; [ ! -f "$SB/pid.n" ] || read -r n < "$SB/pid.n"; n=$((n + 1)); echo "$n" > "$SB/pid.n"
    [ -n "$desde" ] || desde="$(/bin/readlink -f "$SB/opt/current")"
    /bin/mkdir -p "$SB/proc/$n"; /bin/ln -sfn "$desde" "$SB/proc/$n/cwd"; echo "$n" > "$SB/pid-$2"
  fi
}
case "$cmd" in
  stop|start|restart|try-restart)
    for u in "$@"; do
      u=${u%.service}
      [ "$cmd" = try-restart ] && [ -e "$SB/parado-$u" ] && continue
      mira "$u"
      case "$cmd $carga" in
        'stop not-found'|'stop bad-setting')
          [ ! -e "$SB/parado-$u" ] || { echo "Failed to stop $u.service: Unit $u.service not loaded." >&2; mal=5; continue; } ;;
        *' '|'stop masked') ;;
        *' not-found') echo "Failed to $cmd $u.service: Unit $u.service not found." >&2; mal=5; continue ;;
        *) echo "Failed to $cmd $u.service: Unit $u.service is $carga." >&2; mal=1; continue ;;
      esac
      efecto "$cmd" "$u"
      [ "$u" = coinalyze-api ] && [ "$modo" = normal ] || continue
      for p in coinalyze-orderflow coinalyze-libro coinalyze-bot; do
        grep -qx 'PartOf=coinalyze-api.service' "$SB/units/$p.service" 2>/dev/null || continue
        case " $* " in *" $p "*) continue ;; esac  # el mismo trabajo pedido por nombre se ejecuta una vez
        case "$cmd" in
          stop) efecto stop "$p" ;;
          start) [ -e "$SB/parado-$p" ] && efecto start "$p" ;;
          *) [ -e "$SB/parado-$p" ] || efecto restart "$p" ;;
        esac
      done
    done; exit "$mal" ;;
  show) n=0; [ ! -f "$SB/pid-${!#}" ] || read -r n < "$SB/pid-${!#}"; echo "$n" ;;
  is-enabled) [ "${DISABLED_UNIT:-}" != "${1%.service}" ] ;;
  is-failed) [ "${FAILED_UNIT:-}" = "$1" ] ;;
  is-active) [ "${FAILED_UNIT:-}" != "$1" ] && [ ! -e "$SB/parado-$1" ] ;;
  *) exit 0 ;;
esac
"""

# Un app/ de juguete con la forma de la de verdad: imports absolutos, relativos, perezosos (dentro de una funcion) y un
# paquete que se corre con -m (app.bot -> __init__ + __main__).
APP = {
    "app/__init__.py": "",
    "app/comun.py": "X = 1\n",
    "app/db.py": "",
    "app/api.py": "from app import comun\nfrom app.db import *\n",
    "app/ingest.py": "from app.comun import X\nimport app.db\n",
    "app/ws_collector.py": "import json\n\ndef f():\n    from . import comun\n    return comun\n",
    "app/scalp_collector.py": "import asyncio\n",
    "app/daily_agg.py": "from app import db\n",
    "app/orderflow.py": "",
    "app/libro.py": "from app.libro_util import y\n",
    "app/libro_util.py": "y = 1\n",
    "app/derivados.py": "",
    "app/bot/__init__.py": "",
    "app/bot/__main__.py": "from app.bot import motor\n",
    "app/bot/motor.py": "",
    "static/app.js": "1;\n",
}


def _arbol(d: Path, cambios: dict[str, str]) -> None:
    _release(d)
    for rel, texto in {**APP, **cambios}.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(texto, encoding="utf-8")
    guion = ROOT / "scripts" / "cierre_imports.py"
    if guion.exists():
        shutil.copy(guion, d / "scripts" / "cierre_imports.py")


def _corre_desde(b: dict, unidad: str, release: str) -> None:
    n = 9000 + len(list((b["sb"] / "proc").glob("*")))
    (b["sb"] / "proc" / str(n)).mkdir(parents=True)
    (b["sb"] / "proc" / str(n) / "cwd").symlink_to(b["app"] / "releases" / release)
    (b["sb"] / f"pid-{unidad}").write_text(f"{n}\n", encoding="utf-8")


def _banco_r1(tmp_path: Path, cambios: dict[str, str], **kw) -> dict:
    """VIEJO con APP; el candidato que sirve GitHub, APP con `cambios`. Las ocho unidades instaladas y corriendo de VIEJO."""
    b = _banco(tmp_path, **kw)
    sb = b["sb"]
    _x(sb / "bin" / "systemctl", SYSTEMCTL)
    _x(sb / "bin" / "psql", f'#!/bin/sh\n{PSQL_ENTERO}echo "$*" >> "$SB/psql.log"\necho 0\n')
    for u in PARTOF:
        (sb / "units" / f"{u}.service").write_text("PartOf=coinalyze-api.service\n", encoding="utf-8")
    _arbol(b["app"] / "releases" / VIEJO, {})
    fuente = sb / "fuente"
    _arbol(fuente, cambios)
    _tar(fuente, sb / "github.tgz", "achavezl911-coinanalyze-aaaaaaa")
    for u in (*SERVICIOS, *PARTOF):
        _corre_desde(b, u, VIEJO)
    # La ruta de /proc del guion, al banco (como _banco hace con las demas).
    texto = b["wrapper"].read_text(encoding="utf-8")
    texto, n = re.subn(r"^PROC=.*$", f"PROC={sb / 'proc'}", texto, count=1, flags=re.M)
    b["wrapper"].write_text(texto, encoding="utf-8")
    return b


def _efectos(b: dict) -> list[str]:
    return _log(b, "efecto.log").splitlines()


def _tocadas(b: dict) -> set[str]:
    return {linea.split()[1] for linea in _efectos(b)}


def test_solo_la_api_y_static_cambian_no_para_ni_reinicia_ningun_colector(tmp_path):
    b = _banco_r1(tmp_path, {"app/api.py": "from app import comun\n# cambio\n", "static/app.js": "2;\n"})
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _current(b) == NUEVO
    assert "restart coinalyze-api" in _efectos(b)
    assert _tocadas(b) == {"coinalyze-api"}, _efectos(b)
    assert _log(b, "psql.log") == "", "sin cambio de esquema no se para nada ni se aplica nada"
    for u in COLECTORES:
        assert re.search(rf"restart plan: {u} keep \(", r.stderr), (u, r.stderr[-3000:])
    assert "restarted: coinalyze-api" in _log(b, "log/deploy.log")


def test_el_esquema_cambiado_para_todo_lo_aplica_y_arranca_todo(tmp_path):
    b = _banco_r1(tmp_path, {"sql/schema.sql": "SELECT 2;\n"})
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    for u in (*SERVICIOS, *PARTOF):
        assert f"stop {u}" in _efectos(b), u
        assert f"start {u}" in _efectos(b), u
    assert "-f " in _log(b, "psql.log")
    assert "sql/schema.sql changed" in r.stderr


# RESPALDO SOLO CON ESQUEMA (12-07): el volcado previo (~13 min en 140) solo cuando el despliegue aplica el esquema,
# por cualquiera de los tres motivos del camino completo. El pg_dump doble apunta cada llamada.
def _cuenta_volcados(b: dict) -> dict:
    _x(b["sb"] / "bin" / "pg_dump", PG_DUMP_BUENO.replace("\n", '\necho x >> "$SB/pg_dump.log"\n', 1))
    return b


def _volcados(b: dict) -> tuple[int, list[str]]:
    hechos = len(_log(b, "pg_dump.log").splitlines())
    bk = b["sb"] / "backups"
    return hechos, sorted(p.name for p in bk.glob("predeploy-*.sql.gz")) if bk.is_dir() else []


def test_sin_cambio_de_esquema_no_se_vuelca_y_el_log_lo_dice(tmp_path):
    b = _cuenta_volcados(_banco_r1(tmp_path, {"app/api.py": "# cambio\n"}))
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _volcados(b) == (0, []), _volcados(b)
    assert f"pre-deploy DB backup: skipped (no schema apply: sql/schema.sql identical to running release {VIEJO})" \
        in _log(b, "log/deploy.log")
    assert r.stderr.count("restart plan: coinalyze-api restart") == 1, "el plan se evalua una sola vez"


@pytest.mark.parametrize("motivo", ["esquema", "sin_cierre", "cierre_falla"])
def test_el_camino_completo_vuelca_antes_de_tocar_nada(tmp_path, motivo):
    b = _banco_r1(tmp_path, {"sql/schema.sql": "SELECT 2;\n"} if motivo == "esquema" else {"app/api.py": "# c\n"})
    if motivo != "esquema":
        fuente = b["sb"] / "fuente"
        if motivo == "sin_cierre":
            (fuente / "scripts" / "cierre_imports.py").unlink()
        else:
            (fuente / "scripts" / "cierre_imports.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        _tar(fuente, b["sb"] / "github.tgz", "achavezl911-coinanalyze-aaaaaaa")
    _cuenta_volcados(b)
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    hechos, quedan = _volcados(b)
    assert hechos == 1 and len(quedan) == 1 and quedan[0].startswith(f"predeploy-{NUEVO}-"), (hechos, quedan)
    volcado = gzip.decompress((b["sb"] / "backups" / quedan[0]).read_bytes()).decode()
    assert volcado.startswith("volcado\n") and volcado.endswith("\\unrestrict k\n"), "entero: el tee no se come nada"
    log = _log(b, "log/deploy.log")
    assert "skipped" not in log and log.index("pre-deploy DB backup: ") < log.index("baseline:")
    assert {*SERVICIOS, *PARTOF} <= _tocadas(b), _efectos(b)


def test_el_codigo_de_un_colector_reinicia_ese_colector_y_la_api(tmp_path):
    b = _banco_r1(tmp_path, {"app/libro_util.py": "y = 2\n"})
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _tocadas(b) == {"coinalyze-api", "coinalyze-libro"}, _efectos(b)
    assert "restart coinalyze-libro" in _efectos(b)
    assert re.search(r"restart plan: coinalyze-libro restart \(.*app/libro_util\.py", r.stderr), r.stderr[-3000:]


def test_un_modulo_compartido_reinicia_a_todos_los_que_lo_importan_tambien_perezoso(tmp_path):
    b = _banco_r1(tmp_path, {"app/comun.py": "X = 2\n"})
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _tocadas(b) == {"coinalyze-api", "coinalyze-ingest", "coinalyze-ws"}, _efectos(b)


def test_un_paquete_con_main_se_sigue_por_su_main(tmp_path):
    b = _banco_r1(tmp_path, {"app/bot/motor.py": "# cambio\n"})
    assert _despliega(b).returncode == 0
    assert _tocadas(b) == {"coinalyze-api", "coinalyze-bot"}, _efectos(b)


def test_requirements_cambiado_reinicia_todos(tmp_path):
    b = _banco_r1(tmp_path, {"requirements.lock": "httpx==9\n"})
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _tocadas(b) == {*SERVICIOS, *PARTOF}, _efectos(b)
    assert _log(b, "psql.log") == ""


def test_un_colector_parado_se_arranca_como_hoy_y_uno_arrastrado_parado_no(tmp_path):
    b = _banco_r1(tmp_path, {"app/api.py": "# cambio\n"})
    (b["sb"] / "pid-coinalyze-daily").write_text("0\n", encoding="utf-8")
    (b["sb"] / "pid-coinalyze-bot").write_text("0\n", encoding="utf-8")
    (b["sb"] / "parado-coinalyze-bot").touch()
    assert _despliega(b).returncode == 0
    assert _tocadas(b) == {"coinalyze-api", "coinalyze-daily"}, _efectos(b)


def test_la_poda_no_borra_el_release_del_que_corre_un_servicio_vivo(tmp_path):
    b = _banco_r1(tmp_path, {"app/api.py": "# cambio\n"})
    rels = b["app"] / "releases"
    ahora = time.time()
    viejos = [f"{i}" * 40 for i in range(1, 7)]
    for i, sha in enumerate(viejos):
        _arbol(rels / sha, {})
        os.utime(rels / sha, (ahora - 1000 + i, ahora - 1000 + i))  # el 1... es el mas viejo
    os.utime(rels / VIEJO, (ahora - 10, ahora - 10))
    _corre_desde(b, "coinalyze-ingest", viejos[0])
    r = _despliega(b)
    assert r.returncode == 0, r.stderr[-2000:]
    assert "coinalyze-ingest" not in _tocadas(b)
    assert (rels / viejos[0]).is_dir(), "ingest corre de ahi"
    assert f"keeping {viejos[0]}" in r.stderr
    assert not (rels / viejos[1]).exists() and not (rels / viejos[2]).exists()  # la poda sigue podando lo demas


def test_un_humo_que_falla_en_el_camino_parcial_revierte_solo_lo_reiniciado(tmp_path):
    b = _banco_r1(tmp_path, {"app/api.py": "# cambio\n"}, smoke_max=2)
    r = _despliega(b, ESCENA="muerto")
    assert r.returncode == 10, r.stderr[-2000:]
    assert _current(b) == VIEJO
    assert _tocadas(b) == {"coinalyze-api"}, _efectos(b)
    assert [e for e in _efectos(b) if e == "restart coinalyze-api"] == ["restart coinalyze-api"] * 2


def test_el_rollback_reinicia_todo_como_hoy(tmp_path):
    b = _banco_r1(tmp_path, {})
    _arbol(b["app"] / "releases" / NUEVO, {"app/api.py": "# cambio\n"})
    (b["app"] / "current").unlink()
    (b["app"] / "current").symlink_to(b["app"] / "releases" / NUEVO)
    (b["sb"] / "deployment.json").write_text(f'{{"commit": "{NUEVO}", "previous_commit": "{VIEJO}"}}\n',
                                             encoding="utf-8")
    r = subprocess.run(["bash", str(b["wrapper"]), "rollback"], env=b["env"], text=True, capture_output=True,
                       timeout=120, check=False)
    assert r.returncode == 0, r.stderr[-2000:]
    assert _current(b) == VIEJO
    assert "restart coinalyze-api coinalyze-ingest coinalyze-ws coinalyze-scalp coinalyze-daily" in _log(
        b, "systemctl.log")
    assert _tocadas(b) == {*SERVICIOS, *PARTOF}


def _entradas_del_guion() -> dict[str, str]:
    texto = (ROOT / "deploy" / "140" / "deploy-coinalyze").read_text(encoding="utf-8")
    bloque = re.search(r"^declare -A ENTRY=\((.*?)^\)", texto, flags=re.M | re.S)
    assert bloque, "deploy-coinalyze no declara ENTRY"
    return dict(re.findall(r"\[([\w-]+)\]=([\w.]+)", bloque.group(1)))


def test_el_punto_de_entrada_declarado_es_el_execstart_de_cada_unidad():
    entradas = _entradas_del_guion()
    assert set(entradas) == {*SERVICIOS, *PARTOF}
    for u, mod in entradas.items():
        unidad = next(p for p in (ROOT / "deploy" / "140" / f"{u}.service", ROOT / "deploy" / "systemd" / f"{u}.service")
                      if p.exists())
        exec_start = re.search(r"^ExecStart=(.*)$", unidad.read_text(encoding="utf-8"), flags=re.M).group(1)
        assert re.search(rf"(-m {re.escape(mod)}|\b{re.escape(mod)}:app)(\s|$)", exec_start), (u, exec_start)


def _cierre(mod: str) -> set[str]:
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "cierre_imports.py"), "closure", str(ROOT), mod],
                       text=True, capture_output=True, timeout=60, check=False)
    assert r.returncode == 0, r.stderr
    return set(r.stdout.split())


def test_en_el_app_de_verdad_ningun_colector_importa_la_api():
    """La premisa de R1 sobre el codigo real: un cambio solo en app/api.py no toca el cierre de ningun colector."""
    api = _cierre("app.api")
    assert {"app/api.py", "app/__init__.py", "app/db.py"} <= api
    for u, mod in _entradas_del_guion().items():
        cierre = _cierre(mod)
        assert cierre and all(f.startswith("app/") for f in cierre), (u, sorted(cierre)[:5])
        if u != "coinalyze-api":
            assert "app/api.py" not in cierre, u
    assert "app/db.py" in _cierre("app.ingest")

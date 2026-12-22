import shutil
from pathlib import Path

import pytest


@pytest.mark.parametrize("nombre", ["orderflow", "libro", "bot", "derivados"])
def test_la_unidad_arranca_sin_depender_de_la_api(nombre):
    lineas = Path(f"deploy/140/coinalyze-{nombre}.service").read_text(encoding="utf-8").splitlines()
    assert not any(x.startswith("PartOf=") for x in lineas)
    assert [x for x in lineas if x.startswith("WantedBy=")] == ["WantedBy=multi-user.target"]


def test_api_shutdown_timeout_is_shorter_than_systemd_timeout() -> None:
    source = Path("deploy/systemd/coinalyze-api.service").read_text(encoding="utf-8")

    assert "--timeout-graceful-shutdown 10" in source
    assert "TimeoutStopSec=20s" in source


def _sin_orjson(raiz: Path) -> None:
    """La API son app/api.py y lo que monta de app/rutas/ (PR 25): el escaneo cubre los dos, y app/rutas/ no vacia."""
    rutas = sorted((raiz / "app/rutas").glob("*.py"))
    assert rutas, f"{raiz / 'app/rutas'} sin ningun .py: el escaneo pasaria sin mirar nada"
    con = [str(p.relative_to(raiz)) for p in [raiz / "app/api.py", *rutas]
           if "ORJSONResponse" in p.read_text(encoding="utf-8")]
    assert not con, f"ORJSONResponse en {con}"
    assert "default_response_class=JSONResponse" in (raiz / "app/api.py").read_text(encoding="utf-8")


def test_api_does_not_use_deprecated_orjson_response_class() -> None:
    _sin_orjson(Path("."))


@pytest.mark.parametrize("planta", ["nada", "orjson_en_rutas", "rutas_vacia"])
def test_el_escaneo_de_orjson_ve_app_rutas(tmp_path: Path, planta: str) -> None:
    shutil.copytree("app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    if planta == "orjson_en_rutas":
        (tmp_path / "app/rutas/x.py").write_text("from fastapi.responses import ORJSONResponse\n", encoding="utf-8")
    elif planta == "rutas_vacia":
        shutil.rmtree(tmp_path / "app/rutas")
        (tmp_path / "app/rutas").mkdir()
    if planta == "nada":
        _sin_orjson(tmp_path)
    else:
        with pytest.raises(AssertionError):
            _sin_orjson(tmp_path)


def test_backup_service_is_hardened_and_resource_limited() -> None:
    source = Path("deploy/systemd/coinalyze-backup.service").read_text(encoding="utf-8")

    for directive in (
        "PrivateDevices=true",
        "ProtectHome=true",
        "ProtectKernelLogs=true",
        "RestrictNamespaces=true",
        "SystemCallArchitectures=native",
        "CPUWeight=25",
        "IOWeight=25",
        "TimeoutStartSec=1h",
        "ReadWritePaths=/var/backups/coinalyze /var/lib/coinalyze-ai-bridge",
    ):
        assert directive in source


def test_unattended_security_updates_config_is_enabled() -> None:
    apt_config = Path("deploy/apt/20auto-upgrades").read_text(encoding="utf-8")

    assert 'APT::Periodic::Unattended-Upgrade "1";' in apt_config


def test_units_run_the_release_and_never_the_tree_they_were_installed_from() -> None:
    # Las plantillas @ no estan en unidades.txt: aqui se miran todas las de deploy/systemd.
    unidades = sorted(Path("deploy/systemd").glob("*.service"))
    assert unidades
    for p in unidades:
        lineas = [x for x in p.read_text(encoding="utf-8").splitlines() if not x.lstrip().startswith(("#", ";"))]
        assert {x for x in lineas if x.startswith("WorkingDirectory=")} <= {"WorkingDirectory=/opt/coinalyze/current"}, p
        codigo = [r for x in lineas for r in x.split("/opt/coinalyze/")[1:]]
        assert all(r.startswith("current") for r in codigo), (p, codigo)  # libretas corre en 143, de otra carpeta
        assert not any("pip" in x for x in lineas), p


def test_el_instalador_retirado_no_vuelve_y_nadie_manda_a_el() -> None:
    # L60 (Z5-07, Z5-08): produccion va por releases. Los documentos con fecha se quedan como estaban.
    assert not Path("deploy/proxmox").exists()
    fechados = ("VALIDATION_", "PATCHES_")
    vivos = [Path("README.md"), *(p for d in ("docs", "deploy", "scripts", "tools", "harness", ".github") for p in Path(d).rglob("*")
                                  if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith(fechados))]
    con = {}
    for p in vivos:
        for linea in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if "deploy/proxmox" in linea:
                con.setdefault(str(p), []).append("se retiró" in linea and "DEPLOYMENT.md" in linea)
    assert con == {f"docs/{n}.md": [True] for n in ("HISTORIAL", "IMPLEMENTACION_DESDE_CERO", "MANUAL_IMPLEMENTACION_FINAL")}


def test_horizontal_collectors_have_compatible_template_units() -> None:
    for name, module in (("ws", "ws_collector"), ("scalp", "scalp_collector")):
        source = Path(f"deploy/systemd/coinalyze-{name}@.service").read_text(encoding="utf-8")
        assert "Environment=COLLECTOR_SHARD_COUNT=1" in source
        assert "COLLECTOR_SHARD_INDEX=%i" in source
        assert f"python -m app.{module}" in source


def test_scalable_services_acquire_lifetime_locks_before_websockets() -> None:
    for module in (
        "app/ws_collector.py",
        "app/scalp_collector.py",
        "app/ingest.py",
        "app/daily_agg.py",
    ):
        source = Path(module).read_text(encoding="utf-8")
        assert source.index("await acquire_service_lock(") < source.index("await create_pool(")
        assert "monitor_service_lock(" in source

    assert 'acquire_service_lock(settings, "ingest")' in Path("app/ingest.py").read_text()
    assert 'acquire_service_lock(settings, "daily")' in Path("app/daily_agg.py").read_text()


# T4 A (PR 8): deploy/140/unidades.txt es la UNICA lista de lo que deploy-coinalyze instala en systemd de 140.
def _manifiesto() -> list[tuple[str, str]]:
    lineas = Path("deploy/140/unidades.txt").read_text(encoding="utf-8").splitlines()
    return [tuple(x.split()) for x in lineas if x.strip() and not x.startswith("#")]


def test_el_manifiesto_cubre_todas_las_unidades_de_140_y_sus_fuentes_existen() -> None:
    m = _manifiesto()
    assert all(len(x) == 2 for x in m), m
    destinos = {d for _, d in m}
    assert len(destinos) == len(m), "un destino repetido"
    for src, _ in m:
        assert Path(src).is_file(), src
    unidades = {f"coinalyze-{u}.service" for u in ("api", "ingest", "ws", "scalp", "daily", "orderflow", "libro", "bot",
                                                                  "derivados")}
    unidades |= {f"coinalyze-{u}.{t}" for u in ("bot-vigia", "recupera", "backup") for t in ("service", "timer")}
    unidades |= {"coinalyze-backup.service.d/10-current.conf", "coinalyze-backup.service.d/20-tope.conf",
                 "postgresql@17-main.service.d/10-restart.conf", "nginx.service.d/10-restart.conf"}
    assert destinos == unidades
    # Lo que no entra, a proposito: el puente (no esta en el repo), las plantillas @ y libretas (de 143).
    assert not any("ai-bridge" in d or "@." in d or "libretas" in d for d in destinos)
    # Todo fichero de unidad de deploy/140 esta en el manifiesto (una unidad nueva no se queda sin instalar).
    fuentes = {s for s, _ in m}
    for p in Path("deploy/140").rglob("*"):
        if p.match("deploy/140/postgresql/*.conf"):  # El dueno los instala en conf.d de Postgres.
            assert str(p) not in fuentes, p
        elif p.suffix in (".service", ".timer", ".conf"):
            assert str(p) in fuentes, p


def test_las_unidades_del_manifiesto_corren_del_release_y_no_del_arbol_legado() -> None:
    import re

    for src, _ in _manifiesto():
        lineas = Path(src).read_text(encoding="utf-8").splitlines()
        texto = "\n".join(x for x in lineas if not x.lstrip().startswith(("#", ";")))  # las directivas, no los comentarios
        for ruta in re.findall(r"/opt/coinalyze(?![\w-])(?:/[\w.@-]+)*", texto):
            assert ruta == "/opt/coinalyze/current" or ruta.startswith("/opt/coinalyze/current/"), (src, ruta)


def test_el_tope_de_orderflow_va_en_su_unidad_y_postgres_y_nginx_se_levantan_solos() -> None:
    assert "MemoryMax=303M" in Path("deploy/140/coinalyze-orderflow.service").read_text(encoding="utf-8").splitlines()
    for unidad in ("postgresql@17-main", "nginx"):
        lineas = Path(f"deploy/140/{unidad}.service.d/10-restart.conf").read_text(encoding="utf-8").splitlines()
        assert "[Service]" in lineas and "Restart=on-failure" in lineas and "RestartSec=5" in lineas, unidad


def test_los_seis_colectores_llevan_el_watchdog_y_la_api_y_el_bot_no() -> None:
    # PR 9 (T4 B): el guardian comun (app/guardian.py) manda WATCHDOG=1 desde un hilo; si el proceso entero se
    # congela, systemd lo mata con SIGKILL a los 90 s y Restart=on-failure lo levanta a los 10 s. NotifyAccess=main
    # basta: el hilo comparte el PID principal. La API y el bot quedan FUERA del PR 9.
    fuentes = dict((d, s) for s, d in _manifiesto())
    watchdog = ("WatchdogSec=90", "NotifyAccess=main", "WatchdogSignal=SIGKILL", "RestartSec=10")
    for u in ("ingest", "ws", "scalp", "daily", "orderflow", "libro", "derivados"):
        lineas = Path(fuentes[f"coinalyze-{u}.service"]).read_text(encoding="utf-8").splitlines()
        for directiva in watchdog:
            assert lineas.count(directiva) == 1, (u, directiva)
        assert "Restart=on-failure" in lineas and "Type=simple" in lineas, u
        assert not any(x.startswith("RestartSec=") and x != "RestartSec=10" for x in lineas), u
    for u in ("api", "bot"):
        texto = Path(fuentes[f"coinalyze-{u}.service"]).read_text(encoding="utf-8")
        assert "WatchdogSec" not in texto and "NotifyAccess" not in texto, u

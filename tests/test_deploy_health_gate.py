from __future__ import annotations

import datetime
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _write_executable(path: Path, source: str) -> None:
    path.write_text(source, encoding="utf-8")
    path.chmod(0o755)


def _smoke_env(tmp_path: Path, **overrides: str) -> dict[str, str]:
    _write_executable(
        tmp_path / "systemctl",
        """#!/usr/bin/env bash
set -eu
command=$1
shift
unit=${!#}
if [[ $command == is-failed ]]; then
  [[ ${FAILED_UNIT:-} == "$unit" ]]
elif [[ $command == is-active ]]; then
  [[ ${FAILED_UNIT:-} != "$unit" ]]
else
  exit 0
fi
""",
    )
    _write_executable(
        tmp_path / "curl",
        """#!/usr/bin/env bash
set -eu
url=${!#}
case "$url" in
  */api/healthz)
    printf '{"status":"%s","services":[{"service":"api","status":"ok","updated_at":"%s"}]}' \
      "${HEALTH_STATUS:-ok}" "${HEARTBEAT_TS:-1970-01-01T00:03:30+00:00}"
    ;;
  */api/symbols) printf '[]' ;;
  *) printf '{}' ;;
esac
""",
    )
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{tmp_path}:{env['PATH']}",
            "METRICS_ENABLED": "false",
            "REQUIRED_SYSTEMD_SERVICES": "coinalyze-api coinalyze-ws@1.service",
            "REQUIRED_HEARTBEATS": "api",
            "DEPLOY_RESTART_EPOCH": "200",
            "COINALYZE_ENV_FILE": str(tmp_path / "missing.env"),
        }
    )
    env.update(overrides)
    return env


def test_smoke_fails_when_health_is_degraded_and_enabled_collector_failed(tmp_path: Path):
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "smoke_test.sh")],
        env=_smoke_env(
            tmp_path,
            HEALTH_STATUS="degraded",
            FAILED_UNIT="coinalyze-ws@1.service",
        ),
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "coinalyze-ws@1.service" in result.stderr
    assert "Smoke test OK" not in result.stdout


def test_smoke_fails_when_required_heartbeat_predates_restart(tmp_path: Path):
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "smoke_test.sh")],
        env=_smoke_env(tmp_path, HEARTBEAT_TS="1970-01-01T00:01:40+00:00"),
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "heartbeat predates restart: api" in result.stderr
    assert "Smoke test OK" not in result.stdout


def test_smoke_accepts_only_ok_health_with_post_restart_heartbeat(tmp_path: Path):
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "smoke_test.sh")],
        env=_smoke_env(tmp_path),
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "Smoke test OK" in result.stdout


def _smoke_env_with_mid_probe_failure(
    tmp_path: Path, *, fail_after_url_substring: str, failed_unit: str
) -> dict[str, str]:
    """A collector that is healthy at the top of smoke_test.sh but dies once a specific
    HTTP probe fires. The fake `systemctl` only reports it failed once the marker file
    exists, so the pre-probe check must pass and only the post-probe recheck can catch it.
    """
    marker = tmp_path / "collector_died"
    _write_executable(
        tmp_path / "systemctl",
        f"""#!/usr/bin/env bash
set -eu
command=$1
shift
unit=${{!#}}
effective_failed=""
if [[ -f "{marker}" ]]; then
  effective_failed="{failed_unit}"
fi
if [[ $command == is-failed ]]; then
  [[ "$effective_failed" == "$unit" ]]
elif [[ $command == is-active ]]; then
  [[ "$effective_failed" != "$unit" ]]
else
  exit 0
fi
""",
    )
    _write_executable(
        tmp_path / "curl",
        f"""#!/usr/bin/env bash
set -eu
url=${{!#}}
case "$url" in
  *{fail_after_url_substring}*) touch "{marker}" ;;
esac
case "$url" in
  */api/healthz)
    printf '{{"status":"ok","services":[{{"service":"api","status":"ok","updated_at":"%s"}}]}}' \
      "${{HEARTBEAT_TS:-1970-01-01T00:03:30+00:00}}"
    ;;
  */api/symbols) printf '[]' ;;
  *) printf '{{}}' ;;
esac
""",
    )
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{tmp_path}:{env['PATH']}",
            "METRICS_ENABLED": "false",
            "REQUIRED_SYSTEMD_SERVICES": f"coinalyze-api {failed_unit}",
            "REQUIRED_HEARTBEATS": "api",
            "DEPLOY_RESTART_EPOCH": "200",
            "COINALYZE_ENV_FILE": str(tmp_path / "missing.env"),
        }
    )
    return env


def test_smoke_fails_when_collector_dies_during_http_probes(tmp_path: Path):
    env = _smoke_env_with_mid_probe_failure(
        tmp_path,
        fail_after_url_substring="/api/symbols",
        failed_unit="coinalyze-ws@1.service",
    )

    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "smoke_test.sh")],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "coinalyze-ws@1.service" in result.stderr
    assert "Smoke test OK" not in result.stdout


# LINEA BASE (T3, entregas/fable/20261205-2110-diseno-fase1.md B·T3). El 12-05 a las 18:58Z el humo dio 86 por
# `ingest:ohlcv_1m … missing=1`, un hueco de ANTES del despliegue. La foto real: harness/estado/healthz-serie.jsonl
# de 143, recortada a lo que el humo lee (tests/fixtures/healthz_hueco_20261205.json); lo demas, dobles.
HUECO = json.loads((ROOT / "tests" / "fixtures" / "healthz_hueco_20261205.json").read_text(encoding="utf-8"))
REINICIO = 1_800_000_000
TOKEN = "token-interno-de-prueba"
_CURL_BASE = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "@DIR@/curl.argv"
for a in "$@"; do case "$a" in @*) cat "${a#@}" >> "@DIR@/curl.headers" ;; esac; done
url=${!#}
case "$url" in
  */api/healthz) [ -e "@DIR@/api-caida" ] && exit 7; cat "@DIR@/healthz.json" ;;
  */api/symbols) printf '[]' ;;
  *) printf '{}' ;;
esac
"""


def _ts(offset: float) -> str:
    return datetime.datetime.fromtimestamp(REINICIO + offset, datetime.UTC).isoformat()


def _foto(status: str = "degraded", *, ohlcv: str = "degraded", missing: int = 1, api_s: float = 30) -> dict:
    """Healthz con el hueco del 12-05: latido de api a `api_s` y de ingest:ohlcv_1m a 20 s del reinicio."""
    return {
        "status": status,
        "missing_services": [],
        "missing_symbols": [],
        "informative_services": [],
        "symbols": [{"symbol": "BTCUSDT_PERP.A", "lag_seconds": 40.0}],
        "services": [
            {"service": "api", "status": "ok", "updated_at": _ts(api_s), "lag_seconds": 1.0},
            {
                "service": "ingest:ohlcv_1m",
                "status": ohlcv,
                "updated_at": _ts(20),
                "lag_seconds": 10.0,
                "detail": f"feed=ohlcv_1m,coverage={4440 - missing}/4440,missing={missing}",
            },
        ],
    }


def _base_hueco() -> dict:
    """La captura de antes: el mismo hueco, con los latidos de 10 min antes del reinicio."""
    antes = _foto()
    for row in antes["services"]:
        row["updated_at"], row["lag_seconds"] = _ts(-600), 30.0
    return antes


def _gate(
    tmp_path: Path,
    despues: dict,
    antes: dict | str | None,
    *,
    epoch: int = REINICIO,
    required: str = "api",
    captura: bool = False,
) -> subprocess.CompletedProcess:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "healthz.json").write_text(json.dumps(despues), encoding="utf-8")
    _write_executable(tmp_path / "systemctl", '#!/bin/sh\n[ "$1" = is-failed ] && exit 1\nexit 0\n')
    _write_executable(tmp_path / "curl", _CURL_BASE.replace("@DIR@", str(tmp_path)))
    env_file = tmp_path / "coinalyze.env"
    env_file.write_text(f"API_INTERNAL_TOKEN={TOKEN}\n", encoding="utf-8")
    env = os.environ.copy()
    env.pop("SMOKE_BASELINE", None)
    env.update(
        {
            "PATH": f"{tmp_path}:{env['PATH']}",
            "METRICS_ENABLED": "false",
            "COINALYZE_ENV_FILE": str(env_file),
            "REQUIRED_SYSTEMD_SERVICES": "coinalyze-api",
            "REQUIRED_HEARTBEATS": required,
            "DEPLOY_RESTART_EPOCH": str(epoch),
        }
    )
    if isinstance(antes, str):
        env["SMOKE_BASELINE"] = antes
    elif antes is not None:
        (tmp_path / "antes.json").write_text(json.dumps(antes), encoding="utf-8")
        env["SMOKE_BASELINE"] = str(tmp_path / "antes.json")
    args = ["--captura", str(tmp_path / "base.json")] if captura else []
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / "smoke_test.sh"), *args, "http://127.0.0.1:8000"],
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=60,
    )


def test_caso1_un_hueco_de_antes_que_sigue_igual_se_tolera(tmp_path: Path):
    r = _gate(tmp_path, _foto(), _base_hueco())
    assert r.returncode == 0, r.stderr
    assert "smoke: tolerated pre-existing: ingest:ohlcv_1m degraded missing 1->1" in r.stdout
    assert "Smoke test OK" in r.stdout


def test_caso2_base_ok_y_despues_degraded_es_definitivo(tmp_path: Path):
    antes = _base_hueco()
    antes["status"], antes["services"][1]["status"] = "ok", "ok"
    r = _gate(tmp_path, _foto(), antes)
    assert r.returncode == 86, r.stderr
    assert "ingest:ohlcv_1m reported 'degraded' after the restart (before the deploy: 'ok')" in r.stderr


def _con_proveedor_corto(foto: dict, informativo: bool) -> dict:
    """L5b-R2: tras el reinicio, el proveedor contesta a medias."""
    texto = "funding_rate@binance BTC 18/288 desde 12-17 07:05Z"
    foto["services"] += [
        {"service": s, "status": "degraded", "updated_at": _ts(20), "lag_seconds": 10.0, "detail": d}
        for s, d in (("proveedor", f"metrics_5m=degraded:{texto};ohlcv_1m=ok:respuesta entera"), ("proveedor:metrics_5m", texto))]
    if informativo:
        foto["informative_services"] = [{"service": "proveedor"}, {"service": "proveedor:metrics_5m"}]
    return foto


def test_el_proveedor_a_medias_no_condena_un_despliegue_con_linea_base(tmp_path: Path):
    """Era ok (o no existia) antes y degraded despues: por informativo, no cuenta. Control: sin serlo, definitivo."""
    r = _gate(tmp_path / "a", _con_proveedor_corto(_foto(), True), _base_hueco())
    assert r.returncode == 0, r.stderr
    r = _gate(tmp_path / "b", _con_proveedor_corto(_foto(), False), _base_hueco())
    assert r.returncode == 86 and "proveedor reported 'degraded' after the restart" in r.stderr, r.stderr


def test_el_proveedor_a_medias_no_condena_un_despliegue_sin_linea_base(tmp_path: Path):
    """Con la ingesta arrancando se espera (75), con o sin respuesta corta. Control: sin ser informativo, definitivo."""
    def arrancando() -> dict:
        foto = _foto()
        foto["services"][1]["detail"] = "collector starting; awaiting successful cycle"
        return foto

    r = _gate(tmp_path / "a", _con_proveedor_corto(arrancando(), True), None)
    assert r.returncode == 75 and "proveedor" not in r.stderr, r.stderr
    r = _gate(tmp_path / "b", _con_proveedor_corto(arrancando(), False), None)
    assert r.returncode == 86 and "proveedor reported 'degraded' after the restart" in r.stderr, r.stderr


def test_caso3_un_missing_que_crece_se_espera(tmp_path: Path):
    r = _gate(tmp_path, _foto(missing=7), _base_hueco())
    assert r.returncode == 75, r.stderr
    assert "missing grew since before the deploy: ingest:ohlcv_1m 1->7" in r.stderr
    assert "tolerated" not in r.stdout


def test_caso4_sin_base_o_con_base_ilegible_es_definitivo_como_hoy(tmp_path: Path):
    r = _gate(tmp_path / "sin", _foto(), None)
    assert r.returncode == 86, r.stderr
    assert "ingest:ohlcv_1m reported 'degraded' after the restart: feed=ohlcv_1m" in r.stderr
    # Una base que no se puede leer no tranquiliza: se dice, y se juzga sin ella.
    r = _gate(tmp_path / "rota", _foto(), str(tmp_path / "no-esta.json"))
    assert r.returncode == 86, r.stderr
    assert "smoke: baseline unreadable, judging without it" in r.stderr


def test_caso5_el_healthz_real_de_las_1858z_pasa_con_la_base_de_las_1850z(tmp_path: Path):
    # Reinicio a las 18:55:00Z: los cuatro latidos obligatorios son posteriores; daily (18:02Z) no se ha movido.
    epoch = int(datetime.datetime(2026, 12, 5, 18, 55, tzinfo=datetime.UTC).timestamp())
    r = _gate(tmp_path, HUECO["despues"], HUECO["antes"], epoch=epoch, required="api ingest ws scalp")
    assert r.returncode == 0, r.stderr
    assert "smoke: tolerated pre-existing: ingest:ohlcv_1m degraded missing 1->1" in r.stdout
    assert "Smoke test OK" in r.stdout


def test_caso7_la_unidad_reiniciada_sigue_debiendo_su_latido(tmp_path: Path):
    r = _gate(tmp_path / "viejo", _foto(api_s=-5), _base_hueco())
    assert r.returncode == 75, r.stderr
    assert "awaiting first heartbeat since restart: api" in r.stderr
    r = _gate(tmp_path / "falta", _foto(), _base_hueco(), required="api scalp")
    assert r.returncode == 75, r.stderr
    assert "post-restart heartbeat missing: scalp" in r.stderr


def test_un_latido_rapido_que_no_se_movio_desde_la_base_se_sigue_esperando(tmp_path: Path):
    antes, despues = _base_hueco(), _foto()
    ws = {"service": "ws-binance:0/1", "status": "ok", "updated_at": _ts(-601), "lag_seconds": 1.0}
    antes["services"].append(dict(ws))
    despues["services"].append(dict(ws, lag_seconds=700.0))
    r = _gate(tmp_path, despues, antes)
    assert r.returncode == 75, r.stderr
    assert "awaiting first heartbeat since restart: ws-binance:0/1" in r.stderr


def test_peor_que_la_base_o_fuera_de_ella_es_definitivo(tmp_path: Path):
    for i, despues in enumerate((_foto(ohlcv="error"), _foto(status="error"))):
        r = _gate(tmp_path / str(i), despues, _base_hueco())
        assert r.returncode == 86, r.stderr
    nueva = _foto()
    nueva["services"].append({"service": "ws", "status": "degraded", "updated_at": _ts(25), "detail": "x"})
    r = _gate(tmp_path / "nueva", nueva, _base_hueco())
    assert r.returncode == 86, r.stderr
    assert "ws reported 'degraded' after the restart (before the deploy: None)" in r.stderr


def test_un_simbolo_que_ya_faltaba_se_tolera_y_uno_que_se_atrasa_se_espera(tmp_path: Path):
    antes, despues = _base_hueco(), _foto()
    antes["missing_symbols"] = despues["missing_symbols"] = ["SOLUSDT_PERP.A"]
    r = _gate(tmp_path / "igual", despues, antes)
    assert r.returncode == 0, r.stderr
    assert "smoke: tolerated pre-existing: symbol SOLUSDT_PERP.A missing" in r.stdout
    despues["symbols"][0]["lag_seconds"] = 400.0
    r = _gate(tmp_path / "atrasa", despues, antes)
    assert r.returncode == 75, r.stderr
    assert "ingest has not caught up with every symbol" in r.stderr


def test_la_captura_guarda_el_healthz_0600_sin_la_cabecera_interna(tmp_path: Path):
    r = _gate(tmp_path, _foto(), None, captura=True)
    assert r.returncode == 0, r.stderr
    base = tmp_path / "base.json"
    assert json.loads(base.read_text(encoding="utf-8")) == _foto()
    assert base.stat().st_mode & 0o777 == 0o600
    assert TOKEN not in base.read_text(encoding="utf-8")
    argv = (tmp_path / "curl.argv").read_text(encoding="utf-8")
    assert "/api/healthz" in argv and "-H @" in argv and TOKEN not in argv
    assert TOKEN in (tmp_path / "curl.headers").read_text(encoding="utf-8")  # la cabecera viaja, por fichero
    assert "/api/symbols" not in argv  # la captura no es un humo: solo el healthz
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith("base.json")) == ["base.json"]


def test_sin_api_no_hay_fichero_de_base(tmp_path: Path):
    tmp_path.joinpath("api-caida").touch()
    tmp_path.joinpath("base.json").write_text("{}", encoding="utf-8")  # una base vieja no sobrevive a la captura
    r = _gate(tmp_path, _foto(), None, captura=True)
    assert r.returncode != 0
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith("base.json")] == []

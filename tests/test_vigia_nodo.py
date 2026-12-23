"""T6-B (fase 1, PR 5): el nodo EMPUJA cada hora /var/lib/coinalyze-bot/nodo.json (P20) y el vigia lo juzga: pool_nodo,
archivo, fuera_nodo (null hasta PR 7: SIN JUZGAR) y nodo_mudo (ts > 3 h, o el fichero ausente/ilegible 3 h despues de la
ultima lectura buena). ESQUEMA_V1 es el CONTRATO (P1): lo cumplen el ejemplo de deploy/nodo y lo que deja la tarea del nodo
corrida con dobles de lvs/df/pct. Reloj plantado (P7); con main cae por sintoma (P16).
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import pathlib
import re
import subprocess
from datetime import UTC, datetime, timedelta

import httpx

from app.bot import vigia

RAIZ = pathlib.Path(__file__).resolve().parents[1]
GUION = RAIZ / "deploy/nodo/nodo-json.sh"
EJEMPLO = RAIZ / "deploy/nodo/nodo.json.ejemplo"
AHORA = datetime(2026, 12, 7, 12, 3, tzinfo=UTC)
LATIDO = AHORA - timedelta(minutes=1)
NUM, ISO = (int, float), re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

# El contrato v:1, campo a campo: {clave: tipos admitidos}; None = null (lo que el nodo no pudo medir).
ESQUEMA_V1 = {
    "v": (1,),
    "ts": (ISO,),
    "pool": {"nombre": (str, None), "data_pct": (NUM, None), "meta_pct": (NUM, None)},
    "archivo": {"libre_gb": (NUM, None), "n_enc": (int, None), "ultimo_enc": (str, None), "ultimo_ts": (ISO, None),
                "sha_ok": (bool, None)},
    "fuera": (None, {"acuse_ts": (ISO,), "fichero": (str,), "sha_ok": (bool,)}),
    # L50-S: el guion de antes no lo manda (tests/test_l50s_copia_externa.py)
    "externo": {"visto_ts": (ISO, None), "montado": (bool, None), "libre_gb": (NUM, None),
                "copias": {"n_enc": (int, None), "ultimo_enc": (str, None), "ultimo_ts": (ISO, None), "tamano_ok": (bool, None),
                           "suma_ok": (bool, None)},
                "archivo": {"falta": (str, None), "falta_ts": (ISO, None), "atraso_h": (NUM, None)}},
}


def _cumple(x, regla, ruta="") -> list[str]:
    if isinstance(regla, dict):
        if not isinstance(x, dict) or set(x) != set(regla):
            return [f"{ruta or '/'}: claves {sorted(x) if isinstance(x, dict) else type(x).__name__} != {sorted(regla)}"]
        return [e for k in regla for e in _cumple(x[k], regla[k], f"{ruta}/{k}")]
    for r in regla:
        if isinstance(r, dict) and not _cumple(x, r, ruta):
            return []
        if r is None and x is None or isinstance(r, re.Pattern) and isinstance(x, str) and r.match(x) \
                or isinstance(r, type | tuple) and isinstance(x, r) and not (isinstance(x, bool) and r is not bool) \
                or not isinstance(r, type | tuple | re.Pattern | dict) and r is not None and x == r and type(x) is type(r):
            return []
    return [f"{ruta}: {x!r} no cumple"]


def _kw(f, **kw) -> dict:
    return {k: v for k, v in kw.items() if k in inspect.signature(f).parameters}


def _doc(**cambios) -> dict:
    d = {"v": 1, "ts": (AHORA - timedelta(minutes=58)).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "pool": {"nombre": "pve/data", "data_pct": 59.1, "meta_pct": 3.2},
         "archivo": {"libre_gb": 740, "n_enc": 12, "ultimo_enc": "x.enc",
                     "ultimo_ts": (AHORA - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"), "sha_ok": True},
         "fuera": None,
         "externo": {"visto_ts": (AHORA - timedelta(minutes=58)).strftime("%Y-%m-%dT%H:%M:%SZ"), "montado": True, "libre_gb": 610,
                     "copias": {"n_enc": 12, "ultimo_enc": "x.enc", "ultimo_ts": (AHORA - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "tamano_ok": True, "suma_ok": True},
                     "archivo": {"falta": None, "falta_ts": None, "atraso_h": 0}}}
    for k, v in cambios.items():
        d[k] = d[k] | v if isinstance(v, dict) and isinstance(d[k], dict) else v
    return d


def _p(nodo, ahora=AHORA, visto=None) -> dict:
    f = vigia.problemas
    return f(ahora, {"ActiveState": "active"}, None, None, ahora - timedelta(minutes=1), True, True, None,
             **_kw(f, nodo=nodo, nodo_visto=visto))


def _sj(nodo, ahora=AHORA, visto=None) -> frozenset:
    f = vigia.sin_juzgar
    return f(ahora, ahora - timedelta(minutes=1), None, **_kw(f, nodo=nodo, nodo_visto=visto))


# --- el contrato ---

def test_el_contrato_se_fija_a_si_mismo():
    assert _cumple(_doc(), ESQUEMA_V1) == []
    assert _cumple(_doc(fuera={"acuse_ts": "2026-12-07T10:00:00Z", "fichero": "x.enc", "sha_ok": True}), ESQUEMA_V1) == []
    for malo in (_doc(v=2), _doc(ts="ayer"), _doc(pool={"data_pct": "59"}), _doc(archivo={"sha_ok": "si"}),
                 _doc(archivo={"n_enc": True}), _doc(fuera={}), _doc(extra=1)):
        assert _cumple(malo, ESQUEMA_V1), malo


def test_el_ejemplo_cumple_y_es_sano():
    doc = json.loads(EJEMPLO.read_text())
    assert _cumple(doc, ESQUEMA_V1) == []
    lee = getattr(vigia, "lee_nodo", None)
    assert lee is not None, "main no lee nodo.json"
    assert lee(EJEMPLO) == doc
    ts = datetime.fromisoformat(doc["ts"])
    p = _p(doc, ts + timedelta(minutes=30))
    assert not set(vigia.CLAVES_NODO) & set(p), p
    assert set(_sj(doc, ts + timedelta(minutes=30))) & set(vigia.CLAVES_NODO) == {"fuera_nodo"}  # null hasta PR 7


def test_lee_nodo_rechaza_lo_que_no_es_v1(tmp_path):
    f = tmp_path / "nodo.json"
    for texto in ("", '{"v":1,"ts":"2026-12', json.dumps(_doc(v=2)), json.dumps(_doc(ts="2026-12-07T11:00:00")), "[]"):
        f.write_text(texto)
        assert vigia.lee_nodo(f) is None, texto
    assert vigia.lee_nodo(tmp_path / "no-existe") is None


# --- (b) los juicios ---

def test_pool_al_81_es_pool_nodo():
    p = _p(_doc(pool={"data_pct": 81.0}))
    assert set(p) & set(vigia.CLAVES_NODO) == {"pool_nodo"} and "data_pct 81.0 %" in p["pool_nodo"] and "umbral 80 %" in p["pool_nodo"]
    assert "pool_nodo" in _p(_doc(pool={"meta_pct": 80}))
    assert "pool_nodo" not in _p(_doc(pool={"data_pct": 79.9}))


def test_ts_de_hace_4_h_es_nodo_mudo():
    p = _p(_doc(ts=(AHORA - timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ"), pool={"data_pct": 99}))
    assert set(p) & set(vigia.CLAVES_NODO) == {"nodo_mudo"} and "hace 4 h" in p["nodo_mudo"]  # lo viejo no se juzga
    assert {"pool_nodo", "archivo"} <= _sj(_doc(ts=(AHORA - timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ")))


def test_sha_ok_false_es_archivo():
    p = _p(_doc(archivo={"sha_ok": False}))
    assert set(p) & set(vigia.CLAVES_NODO) == {"archivo"} and "no cuadra" in p["archivo"]


def test_archivo_viejo_o_lleno_es_archivo_y_un_umbral_una_definicion():
    assert (vigia.POOL_PCT, vigia.NODO_MAX_H, vigia.NODO_MUDO_H, vigia.ARCHIVO_MIN_GB) == (80, 36, 3, 100)
    viejo = (AHORA - timedelta(hours=37)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert "hace 37 h" in _p(_doc(archivo={"ultimo_ts": viejo}))["archivo"]
    assert "99 GB" in _p(_doc(archivo={"libre_gb": 99}))["archivo"]
    assert "archivo" not in _p(_doc(archivo={"ultimo_ts": (AHORA - timedelta(hours=35)).strftime("%Y-%m-%dT%H:%M:%SZ")}))


def test_lo_que_el_nodo_no_midio_es_sin_juzgar():
    d = _doc(pool={"data_pct": None}, archivo={"sha_ok": None})
    assert not set(_p(d)) & set(vigia.CLAVES_NODO)
    assert {"pool_nodo", "archivo", "fuera_nodo"} <= _sj(d) and "nodo_mudo" not in _sj(d)


def test_retirados_marca_nodo_y_respaldo_nodo():
    assert not hasattr(vigia, "marca_nodo") and not hasattr(vigia, "NODO_OK")
    assert "respaldo_nodo" not in _p(None, visto=(AHORA - timedelta(hours=50)).isoformat())


# --- (b) la memoria de la ultima lectura buena, por la pasada entera ---

def _telegram(enviados: list):
    def responde(r):
        enviados.append(json.loads(r.content)["text"])
        return httpx.Response(200, json={"ok": True})
    return httpx.AsyncClient(transport=httpx.MockTransport(responde))


async def _pasada(tmp_path, ahora, enviados):
    async def sin_base():
        raise OSError("sin base en esta prueba")
    e = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp_path)}
    lee = getattr(vigia, "lee_nodo", lambda f: False)
    return await vigia.pasada(e, _telegram(enviados), {"ActiveState": "active"}, sin_base, tmp_path / "estado.json", ahora,
                              nodo=lee(tmp_path / "nodo.json"))


async def test_truncado_tras_una_buena_es_sin_juzgar_y_a_las_3_h_nodo_mudo(tmp_path):
    f, enviados = tmp_path / "nodo.json", []
    f.write_text(json.dumps(_doc()))
    p = await _pasada(tmp_path, AHORA, enviados)
    assert not set(vigia.CLAVES_NODO) & set(p["notificados"]) and "fuera_nodo" in p["sin_juzgar"]
    f.write_text(json.dumps(_doc())[:40])  # el nodo cortado a mitad de escritura (o un disco lleno)
    for minutos in (5, 60, 180):
        p = await _pasada(tmp_path, AHORA + timedelta(minutes=minutos), enviados)
        assert "nodo_mudo" not in p["notificados"] and {"nodo_mudo", "pool_nodo", "archivo"} <= set(p["sin_juzgar"])
    p = await _pasada(tmp_path, AHORA + timedelta(hours=3, minutes=5), enviados)
    assert "nodo_mudo" in p["notificados"] and "nodo_mudo" not in p["sin_juzgar"]
    assert any("el nodo calla" in t for t in enviados)
    f.write_text(json.dumps(_doc(ts=(AHORA + timedelta(hours=3, minutes=8)).strftime("%Y-%m-%dT%H:%M:%SZ"))))
    p = await _pasada(tmp_path, AHORA + timedelta(hours=3, minutes=10), enviados)
    assert "nodo_mudo" not in p["notificados"] and "resuelto" in enviados[-1]


async def test_ausente_desde_el_principio_es_nodo_mudo_a_las_3_h_de_la_primera(tmp_path):
    enviados = []
    p = await _pasada(tmp_path, AHORA, enviados)
    assert set(vigia.CLAVES_NODO) <= set(p["sin_juzgar"]) and not set(vigia.CLAVES_NODO) & set(p["notificados"])
    p = await _pasada(tmp_path, AHORA + timedelta(hours=3), enviados)
    assert "nodo_mudo" not in p["notificados"]  # 3 h justas aun no
    p = await _pasada(tmp_path, AHORA + timedelta(hours=3, minutes=5), enviados)
    assert "nodo_mudo" in p["notificados"] and "no existe o no se lee" in p["notificados"]["nodo_mudo"]


# --- (c) la tarea del nodo, con dobles de lvs/df/pct ---

def _dobles(tmp_path, lvs: str | None = "  data 59.10 3.20") -> dict:
    b, ct = tmp_path / "bin", tmp_path / "ct140"
    b.mkdir()
    (b / "lvs").write_text(f"#!/bin/sh\necho '{lvs}'\n" if lvs is not None else "#!/bin/sh\nexit 5\n")
    (b / "df").write_text("#!/bin/sh\nprintf ' Avail\\n  740G\\n'\n")
    (b / "pct").write_text(f"""#!/bin/sh
set -e
R={ct}
case "$1" in
  push) mkdir -p "$R$(dirname "$4")"; cp "$3" "$R$4"; [ "$5" = --perms ] && chmod "$6" "$R$4" ;;
  exec) shift 3; [ "$1" = mv ] && [ "$2" = -f ] && mv -f "$R$3" "$R$4" ;;
esac
""")
    for x in b.iterdir():
        x.chmod(0o755)
    arch = tmp_path / "archivo"
    (arch / "coinalyze-140").mkdir(parents=True)
    (arch / ".DISCO-ARCHIVO").touch()
    return {"PATH": f"{b}:{os.environ['PATH']}", "ARCHIVO": str(arch), "ESTADO": str(tmp_path / "estado"),
            "EXTERNO": str(tmp_path / "externo"),  # sin montar: ver tests/test_l50s_copia_externa.py
            "_ct": str(ct), "_copias": str(arch / "coinalyze-140")}


def _enc(copias: str, nombre: str, horas: float, bien: bool = True) -> None:
    f = pathlib.Path(copias) / nombre
    f.write_bytes(nombre.encode() * 1000)
    sha = hashlib.sha256(f.read_bytes()).hexdigest() if bien else "0" * 64
    pathlib.Path(f"{f}.sha256").write_text(f"{sha}  {nombre}\n")
    t = datetime.now(UTC).timestamp() - horas * 3600
    os.utime(f, (t, t))


def _corre(env: dict) -> dict:
    r = subprocess.run(["bash", str(GUION)], env={k: v for k, v in env.items() if not k.startswith("_")},
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    f = pathlib.Path(env["_ct"] + "/var/lib/coinalyze-bot/nodo.json")
    assert not pathlib.Path(f"{f}.tmp").exists()  # el .tmp se movio: escritura atomica
    return json.loads(f.read_text())


def test_la_tarea_del_nodo_deja_un_json_que_cumple(tmp_path):
    env = _dobles(tmp_path)
    _enc(env["_copias"], "coinalyze-full-a.tar.gz.enc", 30)
    _enc(env["_copias"], "coinalyze-full-b.tar.gz.enc", 6)
    doc = _corre(env)
    assert _cumple(doc, ESQUEMA_V1) == [], doc
    assert doc["pool"] == {"nombre": "pve/data", "data_pct": 59.1, "meta_pct": 3.2}
    a = doc["archivo"]
    assert (a["libre_gb"], a["n_enc"], a["ultimo_enc"], a["sha_ok"]) == (740, 2, "coinalyze-full-b.tar.gz.enc", True)
    assert vigia.lee_nodo(pathlib.Path(env["_ct"] + "/var/lib/coinalyze-bot/nodo.json")) == doc
    ahora = datetime.fromisoformat(doc["ts"])
    assert set(vigia.CLAVES_NODO) & set(_p(doc, ahora)) == {"externo"}  # aqui no hay disco externo
    # Z5-28: si su .sha256 cambia, lo comprobado ya no vale y se recalcula (antes se recordaba solo el nombre)
    pathlib.Path(env["_copias"] + "/coinalyze-full-b.tar.gz.enc.sha256").write_text("0" * 64 + "  x\n")
    assert _corre(env)["archivo"]["sha_ok"] is False


def test_la_tarea_del_nodo_sin_pool_ni_sha_bueno(tmp_path):
    env = _dobles(tmp_path, lvs=None) | {"POOL": "otro/pool"}
    _enc(env["_copias"], "coinalyze-full-c.tar.gz.enc", 2, bien=False)
    doc = _corre(env)
    assert _cumple(doc, ESQUEMA_V1) == [], doc
    assert doc["pool"] == {"nombre": "otro/pool", "data_pct": None, "meta_pct": None}
    assert doc["archivo"]["sha_ok"] is False
    p = _p(doc, datetime.fromisoformat(doc["ts"]))
    assert "archivo" in p and "pool_nodo" not in p


def test_la_tarea_del_nodo_sin_disco_de_archivo_no_mide_raiz(tmp_path):
    env = _dobles(tmp_path)
    (pathlib.Path(env["ARCHIVO"]) / ".DISCO-ARCHIVO").unlink()
    doc = _corre(env)
    assert _cumple(doc, ESQUEMA_V1) == [] and set(doc["archivo"].values()) == {None}

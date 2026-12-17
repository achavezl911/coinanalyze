"""PR 4 (fase 1 · T5 B): el vigia de 143 (tools/vigia143.py). Nucleo puro con reloj plantado sobre series con la FORMA
REAL de harness/estado/healthz-serie.jsonl (tests/fixtures/healthz_serie_20261207.jsonl: una linea ok, una degraded y el
502 HTML de nginx que capta-healthz guardo tal cual el 2026-12-07T00:06:01Z), y el borde con un Telegram local y un
token plantado que no debe salir en nada de lo que el vigia escribe. Sin red de verdad y sin tocar 143.
"""

from __future__ import annotations

import hashlib
import http.server
import importlib.util
import json
import os
import resource
import shutil
import subprocess
import sys
import threading
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("vigia143", ROOT / "tools/vigia143.py")
v = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v)

FIX = (ROOT / "tests/fixtures/healthz_serie_20261207.jsonl").read_bytes().splitlines()
OK, DEG, HTML = json.loads(FIX[0]), json.loads(FIX[1]), FIX[2]
AHORA = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
TOKEN = "123456:PLANTADO-vigia143-no-debe-salir"


def _t(m: float) -> str:
    return f"{AHORA - timedelta(minutes=m):%Y-%m-%dT%H:%M:%SZ}"


# r1: las dos formas que salen de las lineas 19-20 de harness/bin/capta-healthz (su printf, corrido con c="" y con
# c=<el 502 de nginx con sus \r\n>), generadas y no escritas a mano: '"h":}' y '"h":<html>...}'
VACIO, HTML_R1 = (ROOT / "tests/fixtures/healthz_serie_r1_formas.jsonl").read_bytes().splitlines()


def linea(m: float, forma: str = "ok", lag: float | None = 30.0, vigia: bool = True) -> bytes:
    """Una muestra de hace m minutos, con la forma real: ok | deg | sin | html | vacio."""
    if forma in ("html", "vacio"):
        x = HTML if forma == "html" else VACIO
        return x.replace(x[6:26], _t(m).encode())
    if forma == "sin":
        return json.dumps({"t": _t(m), "h": {"error": "sin respuesta"}}).encode()
    h = json.loads(json.dumps((OK if forma == "ok" else DEG)["h"]))
    inf = [x for x in h["informative_services"] if x["service"] != "vigia"]
    if vigia:
        inf.append({"service": "vigia", "status": "ok", "lag_seconds": lag, "max_age_seconds": 900.0, "failing": False})
    h["informative_services"] = inf
    return json.dumps({"t": _t(m), "h": h}, separators=(",", ":")).encode()


def serie(*tramos: tuple[int, int, str]) -> list[bytes]:
    """tramos (desde_min, hasta_min, forma): una muestra por minuto de hace `desde` a hace `hasta`, de vieja a nueva."""
    return [linea(m, f) for d, h, f in tramos for m in range(d, h - 1, -1)] + [b""]


def test_la_forma_real_se_lee():
    assert v.lee_linea(FIX[0])[1:] == ("respuesta", OK["h"]) and OK["h"]["status"] == "ok"
    assert v.lee_linea(FIX[1])[1] == "respuesta" and DEG["h"]["status"] == "degraded"
    t, forma, h = v.lee_linea(HTML)
    assert (t, forma, h) == (datetime(2026, 12, 7, 0, 6, 1, tzinfo=UTC), "no_healthz", None)  # r1: era 'ilegible'
    assert v.lee_linea(b'{"t":"2026-12-07T00:07:01Z","h":{"error":"sin respuesta"}}')[1] == "sin_respuesta"
    assert v.lee_linea(b"basura")[0:2] == (None, "ilegible")


def test_todo_bien_con_un_502_html_en_medio():
    s = serie((60, 20, "ok"), (19, 19, "html"), (18, 0, "ok"))
    assert v.problemas(AHORA, s) == ({}, {})


def test_140_mudo_pasa_de_10_min_y_el_umbral_justo_no_dispara():
    p, sj = v.problemas(AHORA, serie((60, 11, "ok"), (10, 0, "sin")))
    assert list(p) == ["140_mudo"] and set(sj) == {"vigia_parado", "healthz_largo"}
    assert v.problemas(AHORA, serie((60, 10, "ok"), (9, 0, "sin"))) == ({}, {})


def test_vigia_parado_por_edad_umbral_justo_y_ausente():
    def una(lag, vigia=True):
        return [linea(m, "ok") for m in range(30, 1, -1)] + [linea(1, "ok", lag=lag, vigia=vigia)]
    assert v.problemas(AHORA, una(840.0)) == ({}, {})  # 840 s + 60 s de la muestra = 900: el tope justo
    p, _ = v.problemas(AHORA, una(841.0))
    assert list(p) == ["vigia_parado"] and "15 min" in p["vigia_parado"]
    p, _ = v.problemas(AHORA, una(None, vigia=False))
    assert list(p) == ["vigia_parado"] and "no trae" in p["vigia_parado"]
    p, sj = v.problemas(AHORA, una(None))  # 'sin_leer' en 140: no se sabe la edad -> sin juzgar (P2)
    assert p == {} and list(sj) == ["vigia_parado"]


def test_healthz_largo_pasa_de_30_min_y_el_umbral_justo_no_dispara():
    p, sj = v.problemas(AHORA, serie((90, 32, "ok"), (31, 0, "deg")))
    assert list(p) == ["healthz_largo"] and "degraded" in p["healthz_largo"] and sj == {}
    assert v.problemas(AHORA, serie((90, 31, "ok"), (30, 0, "deg"))) == ({}, {})
    # las lineas sin respuesta o ilegibles en medio no cortan la racha: solo una respuesta 'ok'
    p, _ = v.problemas(AHORA, serie((90, 41, "ok"), (40, 20, "deg"), (19, 19, "html"), (18, 18, "sin"), (17, 0, "deg")))
    assert list(p) == ["healthz_largo"] and "11:20Z" in p["healthz_largo"]


def test_captura_parada_es_de_143_y_deja_sin_juzgar_lo_de_140():
    p, sj = v.problemas(AHORA, serie((60, 11, "ok")))
    assert list(p) == ["captura_parada"] and "143" in p["captura_parada"] and set(sj) == set(v.DE_140)
    assert v.problemas(AHORA, serie((60, 10, "ok"))) == ({}, {})
    assert list(v.problemas(AHORA, [])[0]) == ["captura_parada"]


def test_lineas_ilegibles_salen_sin_juzgar_y_no_avisan():
    # r1: el 502 HTML ya no es ilegible (test_r1_*); ilegible es la linea sin "t": ni alarma ni tranquiliza
    s = serie((60, 0, "ok"))
    s[30:30] = s[-1:-1] = [b"basura", b'{"t":"no-es-hora","h":{}}']
    assert v.problemas(AHORA, s) == ({}, {})
    assert list(v.problemas(AHORA, serie((60, 11, "ok"))[:-1] + [b"basura"] * 10)[0]) == ["captura_parada"]
    p, sj = v.problemas(AHORA, None)
    assert p == {} and set(sj) == {*v.DE_140, "captura_parada"}


def test_r1_las_formas_del_printf_real_se_leen():
    assert v.lee_linea(VACIO) == (datetime(2026, 12, 7, 11, 28, 1, tzinfo=UTC), "sin_respuesta", None)
    assert v.lee_linea(HTML_R1)[1] == "no_healthz" and v.lee_linea(HTML)[1] == "no_healthz"
    assert v.lee_linea(b'{"t":"2026-12-07T00:07:01Z","h":{"detail":"Not Found"}}')[1] == "no_healthz"


def test_r1_140_sin_contestar_cuerpo_vacio_9_min_nada_11_min_140_mudo():
    # la ultima respuesta, hace N min; despues, una linea '"h":}' por minuto
    assert v.problemas(AHORA, serie((60, 9, "ok"), (8, 0, "vacio"))) == ({}, {})
    for n in (11, 30, 120):
        p, sj = v.problemas(AHORA, serie((150, n, "ok"), (n - 1, 0, "vacio")))
        assert list(p) == ["140_mudo"] and set(sj) == {"vigia_parado", "healthz_largo"}, n


def test_r1_502_html_20_min_nada_40_min_healthz_largo():
    p, sj = v.problemas(AHORA, serie((60, 20, "ok"), (19, 0, "html")))
    assert p == {} and list(sj) == ["vigia_parado"]
    p, sj = v.problemas(AHORA, serie((90, 40, "ok"), (39, 0, "html")))
    assert list(p) == ["healthz_largo"] and "no da un healthz legible" in p["healthz_largo"]
    assert "11:21Z" in p["healthz_largo"] and list(sj) == ["vigia_parado"]


def test_un_aviso_al_aparecer_ninguno_al_repetir_y_otro_al_irse():
    act = {"140_mudo": "140_mudo: x"}
    nuevos, res = v.transicion({}, act, frozenset())
    assert nuevos == act and res == []
    assert v.transicion(act, act, frozenset()) == ({}, [])
    assert v.transicion(act, {}, frozenset({"140_mudo"})) == ({}, [])  # no se pudo mirar: ni resuelto
    assert v.transicion(act, {}, frozenset()) == ({}, ["140_mudo"])


class _Telegram(http.server.BaseHTTPRequestHandler):
    codigo = 200
    recibidos: list = []

    def do_POST(self):  # noqa: N802
        n = int(self.headers["Content-Length"])
        _Telegram.recibidos.append((self.path, json.loads(self.rfile.read(n))))
        self.send_response(self.codigo)
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *a):
        pass


@pytest.fixture
def telegram():
    _Telegram.recibidos, _Telegram.codigo = [], 200
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Telegram)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield _Telegram, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _pasada(tmp_path, base, s, ahora=AHORA, **env):
    (tmp_path / "serie.jsonl").write_bytes(b"\n".join(s))
    entorno = {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_OUTPUT_CHAT_ID": "42", "VIGIA143_TELEGRAM": base, **env}
    return v.main(["--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
                   "--copia-fuera", str(tmp_path / "copia-fuera.tsv")], ahora, entorno)


def test_dos_pasadas_iguales_un_aviso_resuelto_otro_y_el_token_en_ninguna_parte(tmp_path, telegram, capsys):
    tg, base = telegram
    mudo = serie((60, 11, "ok"), (10, 0, "sin"))
    assert _pasada(tmp_path, base, mudo) == 0
    assert _pasada(tmp_path, base, mudo) == 0
    assert len(tg.recibidos) == 1 and "ALERTA" in tg.recibidos[0][1]["text"] and "140_mudo" in tg.recibidos[0][1]["text"]
    assert tg.recibidos[0][1]["chat_id"] == "42" and tg.recibidos[0][0] == f"/bot{TOKEN}/sendMessage"
    assert _pasada(tmp_path, base, serie((60, 0, "ok"))) == 0
    assert len(tg.recibidos) == 2 and "resuelto" in tg.recibidos[1][1]["text"]
    assert _pasada(tmp_path, base, serie((60, 0, "ok"))) == 0 and len(tg.recibidos) == 2
    # Telegram falla: rc 1 (la unidad en failed) y el estado sin tocar, para reintentar
    tg.codigo = 401
    antes = (tmp_path / "estado.json").read_bytes()
    assert _pasada(tmp_path, base, mudo) == 1 and (tmp_path / "estado.json").read_bytes() == antes
    sale = capsys.readouterr()
    assert "VIGIA143_TELEGRAM_401" in sale.out
    # P21: ni en la salida, ni en el estado, ni en los textos enviados
    escrito = [sale.out, sale.err, antes.decode(), *(json.dumps(b) for _, b in tg.recibidos)]
    escrito += [p.read_text(encoding="utf-8") for p in tmp_path.iterdir() if p.name != "serie.jsonl"]
    assert sum(x.count(TOKEN) + x.count(TOKEN.split(":")[1]) for x in escrito) == 0


def test_sin_credenciales_rc_1_y_lo_dice_y_seco_no_envia(tmp_path, telegram, capsys):
    tg, base = telegram
    s = serie((60, 11, "ok"), (10, 0, "sin"))
    assert _pasada(tmp_path, base, s, TELEGRAM_BOT_TOKEN="") == 1
    assert "VIGIA143_SIN_CANAL" in capsys.readouterr().out and not (tmp_path / "estado.json").exists()
    assert v.main(["--seco", "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
                   "--copia-fuera", str(tmp_path / "copia-fuera.tsv")],
                  AHORA, {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "1", "VIGIA143_TELEGRAM": base}) == 0
    out = capsys.readouterr().out
    assert "MAL 140_mudo" in out and "no enviado" in out and TOKEN not in out
    assert tg.recibidos == [] and not (tmp_path / "estado.json").exists()


# ---- PR 7 (T2): la clave fuera_nodo, sobre copia-fuera.tsv con el formato de tools/copia_fuera.py ----
_cf_spec = importlib.util.spec_from_file_location("copia_fuera", ROOT / "tools/copia_fuera.py")
cf = importlib.util.module_from_spec(_cf_spec)
_cf_spec.loader.exec_module(cf)


def _reg(*filas: tuple[timedelta, str]) -> list[str]:
    n = "coinalyze-full-20261201T091700Z.tar.gz.enc"
    return ["\t".join([f"{AHORA - hace:%Y-%m-%dT%H:%M:%SZ}", estado, n, "a" * 64, "10", "1.0", "1.0", "borrados=0", "m"])
            for hace, estado in filas]


def test_g_fuera_nodo_a_cuatro_dias_y_un_segundo_y_no_antes():
    cuatro = timedelta(days=4)
    assert v.fuera_nodo(AHORA, _reg((cuatro, "OK")), cf) == ({}, {})
    p, sj = v.fuera_nodo(AHORA, _reg((cuatro + timedelta(seconds=1), "OK"), (timedelta(hours=1), "FALLO")), cf)
    assert list(p) == ["fuera_nodo"] and p["fuera_nodo"].startswith("fuera_nodo: ") and sj == {}
    # sin ninguna OK: sin juzgar mientras el registro tenga 4 d o menos; despues, problema
    assert v.fuera_nodo(AHORA, _reg((cuatro, "SIN JUZGAR"), (timedelta(0), "FALLO")), cf)[0] == {}
    assert list(v.fuera_nodo(AHORA, _reg((cuatro + timedelta(seconds=1), "NADA")), cf)[0]) == ["fuera_nodo"]


def test_g_sin_fichero_sin_juzgar(tmp_path, capsys):
    p, sj = v.fuera_nodo(AHORA, None, cf)
    assert p == {} and "no existe" in sj["fuera_nodo"]
    assert v.fuera_nodo(AHORA, [], cf)[0] == {} and "fuera_nodo" in v.fuera_nodo(AHORA, [], cf)[1]
    (tmp_path / "serie.jsonl").write_bytes(b"\n".join(serie((60, 0, "ok"))))
    base = ["--seco", "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json")]
    assert v.main([*base, "--copia-fuera", str(tmp_path / "no-existe.tsv")], AHORA, {}) == 0
    assert "SIN_JUZGAR fuera_nodo: copia-fuera.tsv no existe" in capsys.readouterr().out
    (tmp_path / "copia-fuera.tsv").write_text("\n".join(_reg((timedelta(days=5), "OK"))) + "\n")
    assert v.main([*base, "--copia-fuera", str(tmp_path / "copia-fuera.tsv")], AHORA, {}) == 0
    assert "MAL fuera_nodo: la ultima copia verificada fuera del nodo" in capsys.readouterr().out


# ---- FASE 2 · PR 32 (T18b): la clave verify_noche, sobre harness/estado/noche con el formato de tools/verify_noche.py ----
_vn_spec = importlib.util.spec_from_file_location("verify_noche", ROOT / "tools/verify_noche.py")
vn = importlib.util.module_from_spec(_vn_spec)
_vn_spec.loader.exec_module(vn)


def _noche(d: Path, *tablas: tuple[str, timedelta, object]) -> Path:
    d.mkdir(exist_ok=True)
    for nombre, hace, rc in tablas:
        fin = AHORA - hace
        cab = {"fecha": f"{fin:%Y-%m-%d}", "fin": f"{fin:%Y-%m-%dT%H:%M:%SZ}", "rc": rc}
        (d / nombre).write_text(vn.tabla(cab, "FALTA", b"", b""), encoding="utf-8")
    return d


def _juzga(d: Path) -> tuple[dict, dict]:
    return v.verify_noche(AHORA, *v.lee_noche(d))


def test_f_verify_noche_27_h_rc_y_sin_tablas(tmp_path):
    casi = timedelta(hours=26, minutes=59)
    assert _juzga(_noche(tmp_path / "a", ("verify-2026-12-06.tsv", casi, 1))) == ({}, {})
    p, sj = _juzga(_noche(tmp_path / "b", ("verify-2026-12-06.tsv", timedelta(hours=27, minutes=1), 0)))
    assert list(p) == ["verify_noche"] and p["verify_noche"].startswith("verify_noche: ") and sj == {}
    assert "hace 27.0 h" in p["verify_noche"]
    p, _ = _juzga(_noche(tmp_path / "c", ("verify-2026-12-07.tsv", timedelta(hours=1), 124)))
    assert "rc=124" in p["verify_noche"]
    p, _ = _juzga(_noche(tmp_path / "c2", ("verify-2026-12-07.tsv", timedelta(hours=1), "ARBOL")))
    assert "rc=ARBOL" in p["verify_noche"]
    # la ULTIMA en acabar manda: la -HHMM de hoy con rc 0 tapa la de ayer con 124
    d = _noche(tmp_path / "e", ("verify-2026-12-06.tsv", timedelta(hours=26), 124),
               ("verify-2026-12-07-0700.tsv", timedelta(hours=4), 0))
    assert _juzga(d) == ({}, {})
    # directorio vacio o sin directorio: sin juzgar
    (tmp_path / "vacio").mkdir()
    p, sj = _juzga(tmp_path / "vacio")
    assert p == {} and "ninguna tabla" in sj["verify_noche"]
    p, sj = _juzga(tmp_path / "no-existe")
    assert p == {} and "no existe" in sj["verify_noche"]
    # un .parcial (corrida a medias, o la tabla antes del os.replace) no cuenta, por nueva que sea
    d = _noche(tmp_path / "f", ("verify-2026-12-05.tsv", timedelta(hours=40), 1),
               ("verify-2026-12-07.tsv.parcial", timedelta(hours=1), 1), ("verify-2026-12-07.out.parcial", timedelta(0), 1))
    assert "hace 40.0 h" in _juzga(d)[0]["verify_noche"]
    p, sj = _juzga(_noche(tmp_path / "g", ("verify-2026-12-07.tsv.parcial", timedelta(0), 1)))
    assert p == {} and "ninguna tabla" in sj["verify_noche"]


def test_f_verify_noche_en_la_pasada(tmp_path, capsys):
    (tmp_path / "serie.jsonl").write_bytes(b"\n".join(serie((60, 0, "ok"))))
    base = ["--seco", "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
            "--copia-fuera", str(tmp_path / "no-existe.tsv")]
    assert v.main([*base, "--noche", str(tmp_path / "no-hay")], AHORA, {}) == 0
    assert "SIN_JUZGAR verify_noche: harness/estado/noche no existe" in capsys.readouterr().out
    d = _noche(tmp_path / "noche", ("verify-2026-12-06.tsv", timedelta(hours=28), 1))
    assert v.main([*base, "--noche", str(d)], AHORA, {}) == 0
    assert "MAL verify_noche: la ultima tabla de verify (verify-2026-12-06.tsv)" in capsys.readouterr().out
    assert str(v.NOCHE) == "/srv/coinanalyze/harness/estado/noche" and v.UMBRALES["verify_noche"] == timedelta(hours=27)
    # sin tools/verify_noche.py al lado: lo dice asi, no como «no existe el directorio»
    solo = tmp_path / "solo"
    solo.mkdir()
    shutil.copy(ROOT / "tools/vigia143.py", solo / "vigia143.py")
    shutil.copy(ROOT / "tools/copia_fuera.py", solo / "copia_fuera.py")
    sp = importlib.util.spec_from_file_location("vigia_solo", solo / "vigia143.py")
    vs = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(vs)
    assert vs.main([*base, "--noche", str(d)], AHORA, {}) == 0
    assert "SIN_JUZGAR verify_noche: no puedo leer" in capsys.readouterr().out


# ---- PR 32 R1 (T18b, remate): la constancia de root de un rc=ARBOL (D2) y la copia vieja (E3) ----
def test_r3_c_el_vigia_mira_tambien_la_constancia_de_root(tmp_path, capsys):
    h = _noche(tmp_path / "h", ("verify-2026-12-06.tsv", timedelta(hours=20), 1))
    r = _noche(tmp_path / "r", ("verify-2026-12-07.tsv", timedelta(hours=2), "ARBOL"))
    p, sj = v.verify_noche(AHORA, *v.lee_noche(h, r))
    assert "rc=ARBOL" in p["verify_noche"] and sj == {}
    (tmp_path / "serie.jsonl").write_bytes(b"\n".join(serie((60, 0, "ok"))))
    base = ["--seco", "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
            "--copia-fuera", str(tmp_path / "no-existe.tsv")]
    assert v.main([*base, "--noche", str(tmp_path / "no-hay"), "--noche-root", str(r)], AHORA, {}) == 0
    assert "MAL verify_noche: la corrida de verify-2026-12-07.tsv acabo con rc=ARBOL" in capsys.readouterr().out
    assert v.main([*base, "--noche", str(tmp_path / "no-hay"), "--noche-root", str(tmp_path / "ni")], AHORA, {}) == 0
    assert "SIN_JUZGAR verify_noche: harness/estado/noche no existe, ni la constancia" in capsys.readouterr().out
    assert v.NOCHE_ROOT == vn.CONSTANCIA == Path("/var/lib/coinalyze-verify-noche")


# ---- PR 32 R2 (T18b) · O3: copia_vieja es «la copia no es la punta de repo/ y esa punta tiene mas de 3 d» ----
def _punta(d: Path, hace: timedelta) -> str:
    """repo/ de devops con HEAD = un commit de hace `hace` (fecha de commit). -> su sha."""
    t = f"@{int((AHORA - hace).timestamp())} +0000"
    entorno = {**os.environ, "GIT_COMMITTER_DATE": t, "GIT_AUTHOR_DATE": t}
    for orden in (["init", "-q", "-b", "main", str(d)],
                  ["-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "m"]):
        subprocess.run(["git", *orden], check=True, capture_output=True, env=entorno)
    return subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], check=True, capture_output=True,
                          text=True).stdout.strip()


def _noche_con(d: Path, head: str) -> Path:
    d.mkdir()
    fin = AHORA - timedelta(hours=1)
    cab = {"fecha": f"{fin:%Y-%m-%d}", "fin": f"{fin:%Y-%m-%dT%H:%M:%SZ}", "rc": 1, "head": head,
           "head_fecha": f"{AHORA - timedelta(days=20):%Y-%m-%dT%H:%M:%SZ}"}
    (d / "verify-2026-12-07.tsv").write_text(vn.tabla(cab, "ok rc=1", b"", b""), encoding="utf-8")
    return d


def test_r4_e_copia_vieja_es_copia_distinta_de_la_punta_de_mas_de_3_dias(tmp_path, capsys):
    def juzga(nombre: str, hace: timedelta, igual: bool) -> tuple[dict, dict]:
        sha = _punta(tmp_path / f"repo-{nombre}", hace)
        d = _noche_con(tmp_path / f"noche-{nombre}", sha if igual else "a" * 40)
        return v.verify_noche(AHORA, *v.lee_noche(d), punta=v.lee_punta(tmp_path / f"repo-{nombre}"))

    # main quieto 20 dias y la copia al dia: nada (antes, MAL cada dia)
    assert juzga("igual", timedelta(days=20), True) == ({}, {})
    p, sj = juzga("vieja", timedelta(days=3, hours=1), False)
    assert list(p) == ["copia_vieja"] and sj == {}, p
    assert "aaaaaaaaaaaa" in p["copia_vieja"] and "hace 3.0 d (tope 3 d)" in p["copia_vieja"]
    assert juzga("nueva", timedelta(days=2), False) == ({}, {})
    assert v.UMBRALES["copia_vieja"] == timedelta(days=3) and str(v.REPO) == "/srv/coinanalyze/repo"
    # sin poder leer la punta: sin juzgar (ni MAL ni «resuelto»)
    p, sj = v.verify_noche(AHORA, *v.lee_noche(tmp_path / "noche-vieja"), punta=v.lee_punta(tmp_path / "no-hay"))
    assert p == {} and sj["copia_vieja"].startswith("no puedo leer la punta de")
    # en la pasada, con --repo
    (tmp_path / "serie.jsonl").write_bytes(b"\n".join(serie((60, 0, "ok"))))
    assert v.main(["--seco", "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
                   "--copia-fuera", str(tmp_path / "no-existe.tsv"), "--noche", str(tmp_path / "noche-vieja"),
                   "--noche-root", str(tmp_path / "ni"), "--repo", str(tmp_path / "repo-vieja")], AHORA, {}) == 0
    assert "MAL copia_vieja: verify corrio con la copia aaaaaaaaaaaa" in capsys.readouterr().out


# ---- PR 32 R3 (T18b) · D1: un HEAD enorme o raro en repo/ no tumba la pasada (lee_punta con topes) ----
def _objeto(gd: Path, tipo: str, cabeza: bytes, relleno: int = 0) -> str:
    """Un objeto suelto escrito a mano (cabeza + relleno «a», por trozos: 150 MB ocupan ~150 KB). -> su sha."""
    h, z = hashlib.sha1(), zlib.compressobj()
    trozos = [f"{tipo} {len(cabeza) + relleno}\0".encode(), cabeza]
    trozos += [b"a" * min(1 << 20, relleno - i) for i in range(0, relleno, 1 << 20)]
    datos = b""
    for t in trozos:
        h.update(t)
        datos += z.compress(t)
    sha = h.hexdigest()
    (gd / "objects" / sha[:2]).mkdir(exist_ok=True)
    (gd / "objects" / sha[:2] / sha[2:]).write_bytes(datos + z.flush())
    return sha


def _commit(hace: timedelta, ts: str | None = None) -> bytes:
    ts = ts or str(int((AHORA - hace).timestamp()))
    return (f"tree 4b825dc642cb6eb9a060e54bf8d69288fbee4904\nauthor t <t@t> {ts} +0000\ncommitter t <t@t> {ts} +0000"
            "\n\n").encode()


def _head(repo: Path, sha: str) -> Path:
    (repo / ".git/refs/heads/main").write_text(sha + "\n")
    return repo


def _pasada_topada(tmp_path: Path, repo: Path) -> subprocess.CompletedProcess:
    """El vigia entero como proceso, con 256 MiB de memoria (lo que MemoryMax=256M da a la unidad en 143)."""
    def tope():
        resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
    (tmp_path / "serie.jsonl").write_bytes(b"")
    noche = _noche_con(tmp_path / "noche", "a" * 40)
    return subprocess.run([sys.executable, "-I", str(ROOT / "tools/vigia143.py"), "--seco",
                           "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
                           "--copia-fuera", str(tmp_path / "no-existe.tsv"), "--noche", str(noche),
                           "--noche-root", str(tmp_path / "ni"), "--repo", str(repo)],
                          capture_output=True, text=True, timeout=300, preexec_fn=tope, check=False)


def test_r5_a_head_de_150_mb_bajo_256_mib_sin_juzgar_y_la_pasada_sale(tmp_path):
    repo = tmp_path / "repo"
    _punta(repo, timedelta(days=20))
    _head(repo, _objeto(repo / ".git", "commit", _commit(timedelta(days=20)), 150 << 20))
    assert sum(f.stat().st_size for f in (repo / ".git/objects").rglob("*") if f.is_file()) < 1 << 20
    r = _pasada_topada(tmp_path, repo)
    assert r.returncode == 0, r.stderr[-2000:]
    assert "vigia143 " in r.stdout and "MAL captura_parada" in r.stdout and "MAL verify_noche" in r.stdout
    assert (f"SIN_JUZGAR copia_vieja: no puedo leer la punta de {repo}: HEAD es un commit de "
            f"{len(_commit(timedelta(days=20))) + (150 << 20)} B") in r.stdout
    # con el mismo tope, una punta normal de 20 d se juzga (MAL): el tope no deja ciega a copia_vieja
    _punta(tmp_path / "sana", timedelta(days=20))
    (tmp_path / "p2").mkdir()
    r = _pasada_topada(tmp_path / "p2", tmp_path / "sana")
    assert r.returncode == 0 and "MAL copia_vieja: verify corrio con la copia aaaaaaaaaaaa" in r.stdout, r.stdout


def test_r5_b_head_que_no_es_un_commit_de_64_kib_sin_juzgar(tmp_path):
    repo = tmp_path / "repo"
    _punta(repo, timedelta(days=20))
    gd = repo / ".git"
    blob = _objeto(gd, "blob", b"hola\n")
    commit = _objeto(gd, "commit", _commit(timedelta(days=20)))
    tag_a = {o: _objeto(gd, "tag", f"object {s}\ntype {o}\ntag t\ntagger t <t@t> 0 +0000\n\nm\n".encode())
             for o, s in (("blob", blob), ("commit", commit))}
    for sha, tipo in ((blob, "blob"), (tag_a["blob"], "tag"), (tag_a["commit"], "tag")):
        assert v.lee_punta(_head(repo, sha)) == (f"no puedo leer la punta de {repo}: HEAD es un {tipo} de "
                                                 f"{_tam(gd, sha)} B (solo se lee un commit de <= 64 KiB)")
    # 64 KiB justos se leen; uno mas, no
    justo = _objeto(gd, "commit", _commit(timedelta(days=20)), 65536 - len(_commit(timedelta(days=20))))
    assert v.lee_punta(_head(repo, justo)) == (justo, AHORA - timedelta(days=20))
    uno_mas = _objeto(gd, "commit", _commit(timedelta(days=20)), 65537 - len(_commit(timedelta(days=20))))
    assert "HEAD es un commit de 65537 B" in v.lee_punta(_head(repo, uno_mas))
    # una fecha imposible (OverflowError al convertirla): sin_juzgar, y la pasada sale con sus lineas
    _head(repo, _objeto(gd, "commit", _commit(timedelta(0), "9" * 30)))
    assert v.lee_punta(repo) == f"no puedo leer la punta de {repo} (OverflowError)"
    r = _pasada_topada(tmp_path, repo)
    assert r.returncode == 0 and "MAL captura_parada" in r.stdout and "(OverflowError)" in r.stdout, r.stderr[-2000:]


def _tam(gd: Path, sha: str) -> int:
    return len(zlib.decompress((gd / "objects" / sha[:2] / sha[2:]).read_bytes()).split(b"\0", 1)[1])


def test_r5_c_lo_de_fuera_de_repo_no_se_sigue(tmp_path):
    otro = tmp_path / "otro"
    sha = _punta(otro, timedelta(days=20))
    assert v.lee_punta(otro) == (sha, AHORA - timedelta(days=20))  # control: el repo de verdad se lee
    fuera = ": .git o .git/objects no son directorios, o hay commondir u objects/info/alternates (fuera de repo/)"
    # alternates: repo/ sin el objeto, que esta en otro/
    a = tmp_path / "alt"
    subprocess.run(["git", "init", "-q", "-b", "main", str(a)], check=True, capture_output=True)
    (a / ".git/objects/info/alternates").write_text(f"{otro / '.git/objects'}\n")
    assert v.lee_punta(_head(a, sha)) == f"no puedo leer la punta de {a}{fuera}"
    # .git fichero con gitdir:, .git enlace, commondir y objects enlace
    g = tmp_path / "gitdir"
    g.mkdir()
    (g / ".git").write_text(f"gitdir: {otro / '.git'}\n")
    e = tmp_path / "enlace"
    e.mkdir()
    (e / ".git").symlink_to(otro / ".git")
    c = tmp_path / "common"
    subprocess.run(["git", "init", "-q", "-b", "main", str(c)], check=True, capture_output=True)
    (c / ".git/commondir").write_text(f"{otro / '.git'}\n")
    o = tmp_path / "objetos"
    subprocess.run(["git", "init", "-q", "-b", "main", str(o)], check=True, capture_output=True)
    shutil.rmtree(o / ".git/objects")
    (o / ".git/objects").symlink_to(otro / ".git/objects")
    _head(o, sha)
    for r in (g, e, c, o):
        assert v.lee_punta(r) == f"no puedo leer la punta de {r}{fuera}", r


# ---- PR 32 R4 (T18b) · D2: un .git/config de devops no hace que git ejecute nada (clon parcial, ssh, ext::, include) ----
def _devops(tmp_path: Path) -> tuple[Path, Path]:
    """El «programa de devops»: deja una linea en `marcas` cada vez que corre. -> (programa, marcas)."""
    prog, marcas = tmp_path / "devops.sh", tmp_path / "marcas"
    prog.write_text(f'#!/bin/sh\necho "$0 $*" >> {marcas}\nexit 1\n')
    prog.chmod(0o755)
    return prog, marcas


def _n(marcas: Path) -> int:
    return len(marcas.read_text().splitlines()) if marcas.exists() else 0


_PARCIAL = [("core.repositoryformatversion", "1"), ("extensions.partialclone", "origin"), ("remote.origin.promisor", "true")]


def _repo_con(d: Path, cfg: list[tuple[str, str]], head: str | None = "1" * 40) -> Path:
    """repo/ con esa .git/config y HEAD a un sha que no existe (o, con head=None, a un commit valido)."""
    if head is None:
        _punta(d, timedelta(days=20))
    else:
        subprocess.run(["git", "init", "-q", "-b", "main", str(d)], check=True, capture_output=True)
    for k, val in cfg:
        subprocess.run(["git", "-C", str(d), "config", k, val], check=True, capture_output=True)
    return _head(d, head) if head else d


def _cat_file(repo: Path, capas: bool) -> None:
    """El cat-file de HEAD con las capas de lee_punta (sin pasar por _config_rara) o con las de antes de R4."""
    base = v._git_base(repo / ".git") if capas else ["git", "-c", "core.fsmonitor=false", f"--git-dir={repo / '.git'}"]
    entorno = v._GIT_ENV if capas else {k: x for k, x in v._GIT_ENV.items() if k in ("PATH", "HOME", "GIT_CONFIG_NOSYSTEM")}
    subprocess.run([*base, "cat-file", "--batch-check"], input=b"HEAD\n", capture_output=True, env=entorno, cwd="/",
                   timeout=60, check=False)


def _sin_ejecutar(tmp_path: Path, repo: Path, marcas: Path) -> None:
    sj = v.lee_punta(repo)
    assert _n(marcas) == 0, marcas.read_text()
    assert isinstance(sj, str) and sj.startswith(f"no puedo leer la punta de {repo}"), sj
    (tmp_path / "pasada").mkdir()
    r = _pasada_topada(tmp_path / "pasada", repo)
    assert _n(marcas) == 0 and r.returncode == 0, r.stderr[-2000:]
    assert "MAL captura_parada" in r.stdout and f"SIN_JUZGAR copia_vieja: no puedo leer la punta de {repo}" in r.stdout
    # capa (a) sola (devops cambia .git/config DESPUES de _config_rara): 0; control, sin capas: el programa corre
    _cat_file(repo, True)
    assert _n(marcas) == 0
    _cat_file(repo, False)
    assert _n(marcas) >= 1


def test_r6_a_clon_parcial_con_uploadpack_y_head_inexistente_no_ejecuta_nada(tmp_path):
    prog, marcas = _devops(tmp_path)
    _punta(tmp_path / "otro", timedelta(days=20))
    repo = _repo_con(tmp_path / "repo", [*_PARCIAL, ("remote.origin.url", str(tmp_path / "otro")),
                                         ("remote.origin.uploadpack", str(prog))])
    _sin_ejecutar(tmp_path, repo, marcas)


@pytest.mark.parametrize("via", ["ssh", "ext"])
def test_r6_b_clon_parcial_por_ssh_y_por_ext_no_ejecuta_nada(tmp_path, via):
    prog, marcas = _devops(tmp_path)
    cfg = ([("remote.origin.url", "ssh://h/x"), ("core.sshCommand", str(prog))] if via == "ssh" else
           [("remote.origin.url", f"ext::{prog} %S"), ("protocol.ext.allow", "always")])
    _sin_ejecutar(tmp_path, _repo_con(tmp_path / "repo", [*_PARCIAL, *cfg]), marcas)


def test_r6_c_config_de_clon_parcial_con_head_valido_sin_juzgar(tmp_path):
    rara = ": .git/config declara un clon parcial o promisor, extensions, include o repositoryformatversion distinto de 0"
    assert isinstance(v.lee_punta(_repo_con(tmp_path / "sano", [], head=None)), tuple)  # control: se lee
    for i, cfg in enumerate((_PARCIAL, [("extensions.partialclone", "origin")], [("remote.x.promisor", "true")],
                             [("remote.x.partialclonefilter", "blob:none")], [("core.repositoryformatversion", "1")],
                             [("extensions.worktreeConfig", "true")], [("includeIf.gitdir:/.path", "/dev/null")])):
        r = _repo_con(tmp_path / f"r{i}", cfg, head=None)
        assert v.lee_punta(r) == f"no puedo leer la punta de {r}{rara} (o no se lee)", cfg


def test_r6_d_include_con_uploadpack_o_fsmonitor_no_ejecuta_nada(tmp_path):
    prog, marcas = _devops(tmp_path)
    _punta(tmp_path / "otro", timedelta(days=20))
    inc = tmp_path / "inc.cfg"
    inc.write_text(f'[core]\n\trepositoryformatversion = 1\n[extensions]\n\tpartialclone = origin\n[remote "origin"]\n'
                   f"\tpromisor = true\n\turl = {tmp_path / 'otro'}\n\tuploadpack = {prog}\n")
    _sin_ejecutar(tmp_path, _repo_con(tmp_path / "repo", [("include.path", str(inc))]), marcas)
    n = _n(marcas)  # las del control sin capas
    fsm = tmp_path / "fsm.cfg"
    fsm.write_text(f"[core]\n\tfsmonitor = {prog}\n")
    r = _repo_con(tmp_path / "fsm", [("include.path", str(fsm))], head=None)
    assert isinstance(v.lee_punta(r), str)
    _cat_file(r, True)
    assert _n(marcas) == n

"""VIGIA 143 (fase 1 · T5 B · P14): quien vigila no vive solo donde vive lo vigilado. Cada 5 min (coinalyze-vigia143.timer)
juzga la serie de healthz que 143 YA capta y avisa por Telegram con credenciales PROPIAS de 143. No pregunta a 140: lee
SOLO la serie.

CONTRATO (P1)
  Entrada: harness/estado/healthz-serie.jsonl, escrita por harness/bin/capta-healthz (un minuto = una linea
    {"t": "<iso>Z", "h": <cuerpo de /api/healthz>}). Formas: h con "status" = RESPUESTA de healthz; h vacio ('"h":}')
    o {"error": "sin respuesta"} = SIN RESPUESTA; cualquier otro cuerpo (p. ej. un 502 HTML de nginx, guardado tal
    cual) = NO_HEALTHZ: 140 contesta pero no da healthz; cuenta como respuesta no-ok (healthz_largo), no como mudo;
    linea sin "t" legible = ILEGIBLE: ni alarma ni tranquiliza (P2).
  Claves (UMBRALES, una sola definicion, P5; todas disparan al PASAR el umbral, el umbral justo no):
    140_mudo       mas de 10 min sin una RESPUESTA de healthz
    vigia_parado   el latido "vigia" de informative_services, con su edad + la de la muestra, pasa su max_age_seconds
                   (el umbral es el de 140, app/api.py:4189 VIGIA_MAX_AGE_S = 900 s, y llega en la propia linea), o falta
    healthz_largo  status distinto de "ok" (o no_healthz) en todas las respuestas de mas de 30 min seguidos
    captura_parada la serie no avanza en mas de 10 min (o no existe): el fallo es de 143, y entonces las tres de 140
                   salen en sin_juzgar
    fuera_nodo     la ultima pasada OK de harness/estado/copia-fuera.tsv (T2, tools/copia_fuera.py) tiene mas de OK_MAX
                   (4 d, el de copia_fuera.py, el mismo que K126 b); sin ninguna OK, si el registro tiene mas de 4 d. Sin
                   el fichero, o sin una OK en un registro de menos de 4 d: sin_juzgar
    verify_noche   la ultima tabla TERMINADA de harness/estado/noche/ o de /var/lib/coinalyze-verify-noche/ (la constancia
                   de root de un rc=ARBOL) (T18b, tools/verify_noche.py, que trae el formato) acabo (fin=) hace mas de
                   27 h, o su rc no es 0 ni 1 (124 = tope, ARBOL = no era la copia de root). Sin ninguno de los dos
                   directorios o sin ninguna tabla: sin_juzgar. Los .parcial no cuentan
    copia_vieja    el commit de la copia con la que corrio esa tabla (head=) NO es la punta (HEAD) de /srv/coinanalyze/repo
                   (el operador la alinea a main tras cada merge) Y esa punta tiene mas de 3 d (fecha del commit):
                   instalacion olvidada. Con main quieto y la copia al dia, nada. Sin poder leer la punta: sin_juzgar.
                   La punta es un DATO de devops: solo decide esta alarma; nada de repo/ se ejecuta (lee_punta)
  Estado: <STATE_DIRECTORY>/estado.json {"notificados": {clave: texto}}, solo lo escribe este programa y solo tras
    entregar el aviso (un envio fallido se reintenta en la pasada siguiente). Uno ilegible: se empieza de cero.
  Salida: rc 0 pasada hecha; rc 1 aviso no entregado o faltan las variables (la unidad queda en failed, P19).
  Entorno (de /etc/coinalyze-143/aviso.env, 600 root, lo pone el dueno): TELEGRAM_BOT_TOKEN y TELEGRAM_OUTPUT_CHAT_ID o,
    si no hay, TELEGRAM_CHAT_ID (como app/bot/vigia.py:559). El token no se escribe nunca: ni log, ni argv, ni estado (P21).

Nucleo puro con el reloj de quien llama (P7): problemas(). Deduplicacion: el patron transicion() del vigia de 140
(app/bot/vigia.py:346-358), sin importarlo: aquel trae asyncpg y httpx y esto corre con el python del sistema (P8).
Uso: python3 -I tools/vigia143.py [--seco] [--serie F] [--estado F] [--copia-fuera F] [--noche D] [--noche-root D] [--repo D]
  (--seco: juzga y dice, no envia ni guarda estado)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import re
import resource
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta

SERIE = pathlib.Path("/srv/coinanalyze/harness/estado/healthz-serie.jsonl")
COPIA_FUERA = pathlib.Path("/srv/coinanalyze/harness/estado/copia-fuera.tsv")
NOCHE = pathlib.Path("/srv/coinanalyze/harness/estado/noche")
NOCHE_ROOT = pathlib.Path("/var/lib/coinalyze-verify-noche")
REPO = pathlib.Path("/srv/coinanalyze/repo")
UMBRALES = {"140_mudo": timedelta(minutes=10), "healthz_largo": timedelta(minutes=30),
            "captura_parada": timedelta(minutes=10), "verify_noche": timedelta(hours=27),
            "copia_vieja": timedelta(days=3)}
DE_140 = ("140_mudo", "vigia_parado", "healthz_largo")
TELEGRAM = "https://api.telegram.org"
_T = re.compile(rb'^\{"t":"([0-9TZ:.+-]+)"')


def _hora(x) -> datetime | None:
    try:
        d = datetime.fromisoformat(x.decode() if isinstance(x, bytes) else x)
    except (TypeError, ValueError, UnicodeDecodeError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def lee_linea(linea: bytes) -> tuple[datetime | None, str, dict | None]:
    """-> (t, forma, h); forma: respuesta | no_healthz | sin_respuesta | ilegible. El printf de capta-healthz pega el
    cuerpo crudo tras '"h":': vacio ('"h":}') o {"error": "sin respuesta"} = SIN RESPUESTA; HTML de nginx (502) u otro
    cuerpo que no es un healthz = 140 contesta pero NO da healthz (no_healthz); sin "t" legible = ilegible."""
    try:
        d = json.loads(linea)
        t, h = _hora(d["t"]), d["h"]
    except (ValueError, KeyError, TypeError):
        m = _T.match(linea)
        t = _hora(m.group(1)) if m else None
        if t is None:
            return None, "ilegible", None
        cuerpo = linea[m.end():].strip()
        return t, ("sin_respuesta" if cuerpo in (b',"h":}', b',"h":') else "no_healthz"), None
    if t is None:
        return None, "ilegible", None
    if isinstance(h, dict) and isinstance(h.get("status"), str):
        return t, "respuesta", h
    return t, ("sin_respuesta" if h == {"error": "sin respuesta"} else "no_healthz"), None


def _min(d: timedelta) -> str:
    return f"{int(d.total_seconds() // 60)} min"


def _vigia(ahora: datetime, t: datetime, h: dict) -> tuple[str | None, str | None]:
    """-> (problema, sin_juzgar) del latido 'vigia' de UNA respuesta."""
    v = [x for x in h.get("informative_services") or [] if isinstance(x, dict) and x.get("service") == "vigia"]
    if not v:
        return "vigia_parado: healthz no trae el latido 'vigia' (el vigia de 140 no publica)", None
    lag, tope = v[0].get("lag_seconds"), v[0].get("max_age_seconds")
    if v[0].get("status") == "ausente":
        return "vigia_parado: healthz dice que el vigia de 140 nunca latio ('ausente')", None
    if not isinstance(lag, (int, float)) or not isinstance(tope, (int, float)):
        return None, f"latido 'vigia' sin edad legible (status={v[0].get('status')!r})"
    edad = lag + (ahora - t).total_seconds()
    if edad > tope:
        return f"vigia_parado: el vigia de 140 no late hace {int(edad // 60)} min (tope {int(tope // 60)})", None
    return None, None


def problemas(ahora: datetime, lineas: list[bytes] | None) -> tuple[dict, dict]:
    """Nucleo puro. lineas = la serie (None: no se pudo leer el fichero). -> (problemas, sin_juzgar), clave -> texto."""
    if lineas is None:
        return {}, {k: "la serie no se pudo leer" for k in (*DE_140, "captura_parada")}
    vistas = []  # (t, forma, h) de la mas nueva a la mas vieja, hasta la ultima respuesta 'ok'
    ultima = None
    for linea in reversed(lineas):
        if not linea.strip():
            continue
        t, forma, h = lee_linea(linea)
        if t is None or t > ahora + timedelta(minutes=1):
            continue
        ultima = ultima or t
        vistas.append((t, forma, h))
        if forma == "respuesta" and h.get("status") == "ok":
            break
    out, sj = {}, {}
    if ultima is None or ahora - ultima > UMBRALES["captura_parada"]:
        cuando = "la serie esta vacia o no existe" if ultima is None else f"ultima muestra {ultima:%H:%MZ}, hace {_min(ahora - ultima)}"
        out["captura_parada"] = f"captura_parada: 143 no capta healthz ({cuando}); el fallo es de 143, no de 140"
        return out, {k: "la captura de 143 esta parada" for k in DE_140}
    # 140 contesto: un healthz, o algo que no lo es (502 de nginx), que cuenta como no-ok y nunca como 'sin respuesta'
    resp = [(t, h or {"status": None}) for t, f, h in vistas if f in ("respuesta", "no_healthz")]
    if not resp or ahora - resp[0][0] > UMBRALES["140_mudo"]:
        desde = f"desde {resp[0][0]:%H:%MZ}" if resp else "en toda la serie"
        out["140_mudo"] = f"140_mudo: healthz de 140 no responde {desde} (143 si capta: {ultima:%H:%MZ})"
        return out, {"vigia_parado": "140 no responde", "healthz_largo": "140 no responde"}
    t0, h0 = resp[0]
    p, s = _vigia(ahora, t0, h0) if h0["status"] is not None else (None, "la API no da un healthz legible")
    if p:
        out["vigia_parado"] = p
    if s:
        sj["vigia_parado"] = s
    if h0["status"] != "ok":
        desde = t0
        for t, h in resp:
            if h["status"] == "ok":
                break
            desde = t
        if ahora - desde > UMBRALES["healthz_largo"]:
            falla = ", ".join(sorted(str(x) for x in h0.get("missing_services") or []))[:300]
            como = (f"en '{h0['status']}'" if h0["status"] is not None
                    else "contesta pero la API no da un healthz legible (p. ej. 502 de nginx)")
            out["healthz_largo"] = (f"healthz_largo: 140 {como} desde {desde:%H:%MZ} ({_min(ahora - desde)})"
                                    + (f"; falta: {falla}" if falla else ""))
    return out, sj


def fuera_nodo(ahora: datetime, lineas: list[str] | None, cf) -> tuple[dict, dict]:
    """Nucleo puro. lineas = copia-fuera.tsv (None: no existe o no se pudo leer); cf = tools/copia_fuera.py, que trae el
    formato del registro y OK_MAX (una sola definicion, P5). -> (problemas, sin_juzgar) con la clave fuera_nodo."""
    if lineas is None:
        return {}, {"fuera_nodo": "copia-fuera.tsv no existe o no se pudo leer (coinalyze-copia-fuera aun no corrio)"}
    filas = cf.lee_registro(lineas)
    ok = cf.ultima_ok(filas)
    if ok is not None:
        edad = ahora - ok["t"]
        if edad > cf.OK_MAX:
            return {"fuera_nodo": f"fuera_nodo: la ultima copia verificada fuera del nodo es de {ok['ts']} "
                                  f"({edad.total_seconds() / 86400:.1f} d; tope {cf.OK_MAX.days} d)"}, {}
        return {}, {}
    primera = min((f["t"] for f in filas), default=None)
    if primera is not None and ahora - primera > cf.OK_MAX:
        return {"fuera_nodo": f"fuera_nodo: ninguna copia verificada fuera del nodo desde {primera:%Y-%m-%dT%H:%MZ} "
                              f"(mas de {cf.OK_MAX.days} d de pasadas sin un OK)"}, {}
    return {}, {"fuera_nodo": "copia-fuera.tsv aun no tiene una pasada OK"}


def verify_noche(ahora: datetime, ultima: tuple | None, existe: bool = True,
                 punta: tuple | str | None = None) -> tuple[dict, dict]:
    """Nucleo puro. ultima = tools/verify_noche.py ultima_tabla() (ruta, tabla) o None; existe = hay directorio;
    punta = lee_punta(): (sha, fecha) de la punta de repo/, el motivo si no se pudo leer, o None (no se mira).
    -> (problemas, sin_juzgar) con las claves verify_noche y copia_vieja."""
    if not existe:
        return {}, {"verify_noche": "harness/estado/noche no existe, ni la constancia de root (coinalyze-verify-noche "
                                    "aun no corrio)"}
    if ultima is None:
        return {}, {"verify_noche": "harness/estado/noche no tiene ninguna tabla terminada"}
    ruta, t = ultima
    mal = {}
    edad = ahora - t["fin"]
    if edad > UMBRALES["verify_noche"]:
        mal["verify_noche"] = (f"verify_noche: la ultima tabla de verify ({ruta.name}) acabo {t['cab']['fin']}, hace "
                               f"{edad.total_seconds() / 3600:.1f} h (tope 27 h)")
    elif t["cab"].get("rc") not in ("0", "1"):
        mal["verify_noche"] = (f"verify_noche: la corrida de {ruta.name} acabo con rc={t['cab'].get('rc')} "
                               "(124 = tope, ARBOL = no era la copia congelada de root)")
    if isinstance(punta, str):
        return mal, {"copia_vieja": punta}
    if punta is not None:
        head = t["cab"].get("head", "?")
        sha, fecha = punta
        if head != sha and ahora - fecha > UMBRALES["copia_vieja"]:
            mal["copia_vieja"] = (f"copia_vieja: verify corrio con la copia {head[:12]} y la punta de repo/ es "
                                  f"{sha[:12]}, del {fecha:%Y-%m-%dT%H:%M:%SZ}, hace "
                                  f"{(ahora - fecha).total_seconds() / 86400:.1f} d (tope 3 d): instala.sh con ese sha")
    return mal, {}


def transicion(notificados: dict, actuales: dict, inciertos: frozenset) -> tuple[dict, list]:
    """El patron de app/bot/vigia.py:346-358: uno nuevo se avisa una vez; uno avisado que ya no sale se da por resuelto,
    salvo si esta en sin_juzgar (no se pudo mirar)."""
    nuevos = {k: v for k, v in actuales.items() if k not in notificados}
    return nuevos, [k for k in notificados if k not in actuales and k not in inciertos]


def mensajes(nuevos: dict, resueltos: list, notificados: dict) -> list[str]:
    out = []
    if nuevos:
        out.append("VIGIA 143 (coinalyze-vigia143) · ALERTA\n" + "\n".join(f"- {t}" for t in nuevos.values())
                   + "\n(aviso una vez; aviso otra cuando se arregle)")
    if resueltos:
        out.append("VIGIA 143 · resuelto\n" + "\n".join(f"- {notificados[k]}" for k in resueltos))
    return out


# ---- borde ----
def lee_serie(f: pathlib.Path) -> list[bytes] | None:
    try:
        return f.read_bytes().split(b"\n")
    except FileNotFoundError:
        return []
    except OSError as e:
        print(f"CAUSA=VIGIA143_SERIE {f} ilegible ({type(e).__name__})", flush=True)
        return None


def lee_copia_fuera(f: pathlib.Path) -> list[str] | None:
    try:
        return f.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return None
    except OSError as e:
        print(f"CAUSA=VIGIA143_COPIA_FUERA {f} ilegible ({type(e).__name__})", flush=True)
        return None


def _hermano(nombre: str):
    """tools/<nombre>.py, un hermano de este fichero (python3 -I no pone el directorio del script en sys.path)."""
    spec = importlib.util.spec_from_file_location(nombre, pathlib.Path(__file__).with_name(f"{nombre}.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _copia_fuera():
    return _hermano("copia_fuera")


def lee_noche(*dirs: pathlib.Path) -> tuple[tuple | None, bool]:
    """-> (ultima tabla terminada de los directorios, existe alguno), con el formato de tools/verify_noche.py."""
    vn = _hermano("verify_noche")  # sin el hermano, el error sube: no es «no hay directorio»
    mejor, existe = None, False
    for d in dirs:
        try:
            u = vn.ultima_tabla(d)
        except FileNotFoundError:
            continue
        existe = True
        if u is not None and (mejor is None or u[1]["fin"] >= mejor[1]["fin"]):
            mejor = u
    return mejor, existe


_TOPE_AS, _TOPE_COMMIT, _TOPE_S = 128 << 20, 64 << 10, 30  # lee_punta: memoria de cada git, objeto HEAD, segundos


def _tope_git() -> None:
    """preexec_fn de cada git de lee_punta: 128 MiB de memoria y una salida (a fichero) de 64 KiB + 1 como mucho."""
    resource.setrlimit(resource.RLIMIT_AS, (_TOPE_AS, _TOPE_AS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (_TOPE_COMMIT + 1, _TOPE_COMMIT + 1))


def lee_punta(repo: pathlib.Path) -> tuple[str, datetime] | str:
    """(sha, fecha del commit) de HEAD de repo/, el arbol de devops, como DATO: solo decide copia_vieja. Plumbing
    (cat-file) con --git-dir (sin buscar hacia arriba), sin config de sistema ni global, safe.directory,
    core.hooksPath=/dev/null, core.fsmonitor=false, sin transportes ni fetch perezoso (_GIT_ENV, _git_base); nada de
    repo/ se ejecuta. Solo dentro de repo/: .git y .git/objects directorios de verdad, sin commondir ni
    objects/info/alternates, y una .git/config sin clon parcial (_config_rara). HEAD sin pelar: tiene que ser un
    commit de <= 64 KiB ANTES de leerlo; cada git con 128 MiB y entre todos 30 s. Cualquier fallo -> el motivo
    (sin_juzgar): el resto de la pasada sigue."""
    no = f"no puedo leer la punta de {repo}"
    try:
        return _lee_punta(repo, no)
    except Exception as e:  # noqa: BLE001 · un dato de devops no tumba la pasada
        return f"{no} ({type(e).__name__})"


# Cada git de lee_punta. .git/config es de devops: nada de esto depende de el (la linea de orden y el entorno ganan).
# Ningun transporte (GIT_ALLOW_PROTOCOL vacio gana tambien a un protocol.<x>.allow del repo; protocol.allow=never
# solo, no) ni fetch perezoso de un promisor: ni upload-pack, ni ssh, ni ext::, ni credential.helper o askPass.
_GIT_ENV = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}


def _git_base(gd: pathlib.Path) -> list[str]:
    return ["git", "--no-pager", "-c", "safe.directory=*", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
            "-c", "protocol.allow=never", "-c", "core.sshCommand=false", "-c", "credential.helper=", "-c", "core.askPass=",
            "-c", "core.packedGitWindowSize=16m", "-c", "core.packedGitLimit=64m", f"--git-dir={gd}"]


def _config_rara(lista: bytes) -> bool:
    """`git config --null --list` de .git/config SIN sus include: clon parcial o promisor, cualquier extensions.* (en v0
    git aun honra partialclone y worktreeConfig), un include (esconderia lo anterior) o repositoryformatversion != 0."""
    for e in lista.split(b"\0"):
        k, _, val = e.partition(b"\n")
        if ((k == b"core.repositoryformatversion" and val.strip() != b"0") or k.startswith(b"extensions.")
                or k == b"include.path" or (k.startswith(b"includeif.") and k.endswith(b".path"))
                or (k.startswith(b"remote.") and k.endswith((b".promisor", b".partialclonefilter")))):
            return True
    return False


def _lee_punta(repo: pathlib.Path, no: str) -> tuple[str, datetime] | str:
    gd = repo / ".git"
    if (not stat.S_ISDIR(os.lstat(gd).st_mode) or not stat.S_ISDIR(os.lstat(gd / "objects").st_mode)
            or os.path.lexists(gd / "commondir") or os.path.lexists(gd / "objects/info/alternates")):
        return f"{no}: .git o .git/objects no son directorios, o hay commondir u objects/info/alternates (fuera de repo/)"
    base, fin = _git_base(gd), time.monotonic() + _TOPE_S

    def git(*args: str, entrada: bytes = b"") -> bytes | None:
        with tempfile.TemporaryFile() as f:
            r = subprocess.run([*base, *args], input=entrada, stdout=f, stderr=subprocess.DEVNULL, env=_GIT_ENV, cwd="/",
                               timeout=max(fin - time.monotonic(), 0.1), check=False, preexec_fn=_tope_git)
            f.seek(0)
            return f.read(_TOPE_COMMIT + 2) if r.returncode == 0 else None

    cfg = git("config", "--file", str(gd / "config"), "--no-includes", "--null", "--list")
    if cfg is None or len(cfg) > _TOPE_COMMIT or _config_rara(cfg):
        return (f"{no}: .git/config declara un clon parcial o promisor, extensions, include o "
                "repositoryformatversion distinto de 0 (o no se lee)")
    m = re.fullmatch(rb"([0-9a-f]{40}) (\S+) (\d+)\n",
                     git("cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)", entrada=b"HEAD\n") or b"")
    if not m:
        return no
    if m[2] != b"commit" or int(m[3]) > _TOPE_COMMIT:
        return f"{no}: HEAD es un {m[2].decode()} de {int(m[3])} B (solo se lee un commit de <= 64 KiB)"
    sha, obj = m[1].decode(), git("cat-file", "commit", m[1].decode())
    if obj is None or len(obj) > _TOPE_COMMIT:
        return no
    c = re.search(rb"^committer .* (\d+) [+-]\d{4}$", obj.split(b"\n\n", 1)[0], re.M)
    return (sha, datetime.fromtimestamp(int(c.group(1)), UTC)) if c else no


def lee_estado(f: pathlib.Path) -> dict:
    try:
        e = json.loads(f.read_text(encoding="utf-8"))
        return e if isinstance(e, dict) and isinstance(e.get("notificados"), dict) else {"notificados": {}}
    except FileNotFoundError:
        return {"notificados": {}}
    except (ValueError, OSError) as e:
        print(f"CAUSA=VIGIA143_ESTADO {f.name} ilegible ({type(e).__name__}): empiezo de cero", flush=True)
        return {"notificados": {}}


def escribe_estado(f: pathlib.Path, estado: dict) -> None:
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(estado, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(tmp, f)


def envia(token: str, chat: str, texto: str, base: str = TELEGRAM) -> bool:
    """El token va en la URL de la peticion y en ningun otro sitio; de un fallo se dice solo el tipo o el codigo."""
    cuerpo = json.dumps({"chat_id": chat, "text": texto[:4000]}).encode()
    req = urllib.request.Request(f"{base}/bot{token}/sendMessage", data=cuerpo,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        print(f"CAUSA=VIGIA143_TELEGRAM_{e.code} sendMessage no entrego", flush=True)
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"CAUSA=VIGIA143_TELEGRAM {type(e).__name__}", flush=True)
    return False


def main(argv: list[str] | None = None, ahora: datetime | None = None, entorno: dict | None = None) -> int:
    a = argparse.ArgumentParser(description="vigia de 143: juzga la serie de healthz y avisa")
    a.add_argument("--seco", action="store_true", help="juzga y dice; no envia ni guarda estado")
    a.add_argument("--serie", type=pathlib.Path, default=SERIE)
    a.add_argument("--copia-fuera", type=pathlib.Path, default=COPIA_FUERA)
    a.add_argument("--noche", type=pathlib.Path, default=NOCHE)
    a.add_argument("--noche-root", type=pathlib.Path, default=NOCHE_ROOT)
    a.add_argument("--repo", type=pathlib.Path, default=REPO)
    a.add_argument("--estado", type=pathlib.Path,
                   default=pathlib.Path(os.environ.get("STATE_DIRECTORY", "/var/lib/coinalyze-vigia143")) / "estado.json")
    o = a.parse_args(argv)
    entorno = os.environ if entorno is None else entorno
    ahora = ahora or datetime.now(UTC)
    actuales, sj = problemas(ahora, lee_serie(o.serie))
    try:
        fo, fsj = fuera_nodo(ahora, lee_copia_fuera(o.copia_fuera), _copia_fuera())
    except (OSError, ImportError, SyntaxError, AttributeError) as e:  # sin el hermano, las claves de 140 siguen
        fo, fsj = {}, {"fuera_nodo": f"no puedo cargar tools/copia_fuera.py ({type(e).__name__})"}
    try:
        vo, vsj = verify_noche(ahora, *lee_noche(o.noche, o.noche_root), punta=lee_punta(o.repo))
    except (OSError, ImportError, SyntaxError, AttributeError) as e:
        vo, vsj = {}, {"verify_noche": f"no puedo leer {o.noche} con tools/verify_noche.py ({type(e).__name__})"}
    actuales, sj = {**actuales, **fo, **vo}, {**sj, **fsj, **vsj}
    estado = lee_estado(o.estado)
    notificados = estado["notificados"]
    nuevos, resueltos = transicion(notificados, actuales, frozenset(sj))
    print(f"vigia143 {ahora:%Y-%m-%dT%H:%M:%SZ}: {len(actuales)} problema(s), {len(sj)} sin juzgar, "
          f"{len(nuevos)} nuevo(s), {len(resueltos)} resuelto(s)", flush=True)
    for t in actuales.values():
        print(f"  MAL {t}", flush=True)
    for k, t in sj.items():
        print(f"  SIN_JUZGAR {k}: {t}", flush=True)
    textos = mensajes(nuevos, resueltos, notificados)
    if o.seco:
        for t in textos:
            print("  (seco, no enviado) " + t.replace("\n", " | "), flush=True)
        return 0
    token = entorno.get("TELEGRAM_BOT_TOKEN")
    chat = entorno.get("TELEGRAM_OUTPUT_CHAT_ID") or entorno.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("CAUSA=VIGIA143_SIN_CANAL faltan TELEGRAM_BOT_TOKEN y TELEGRAM_OUTPUT_CHAT_ID/TELEGRAM_CHAT_ID en "
              "/etc/coinalyze-143/aviso.env", flush=True)
        return 1
    base = entorno.get("VIGIA143_TELEGRAM", TELEGRAM)  # solo las pruebas lo cambian (un servidor local)
    if not all([envia(token, chat, t, base) for t in textos]):
        return 1  # sin guardar: la pasada siguiente lo reintenta
    escribe_estado(o.estado, {"notificados": {**{k: v for k, v in notificados.items() if k not in resueltos}, **nuevos},
                              "pasada": f"{ahora:%Y-%m-%dT%H:%M:%SZ}"})
    return 0


if __name__ == "__main__":
    sys.exit(main())

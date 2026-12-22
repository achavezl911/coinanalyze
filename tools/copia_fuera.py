"""COPIA FUERA DEL NODO (fase 1 · T2 · PR 7 · P11, P14, P20, P21). 143 EMPUJA la ultima copia cifrada del archivo a un
FTPS fuera del nodo, la BAJA de nuevo para verificarla leyendo de verdad, y conserva alli las 7 verificadas mas nuevas.
Lo mismo, sin bajar nada, lo juzga el check K126 (harness/checks/K126-la-copia-fuera-del-nodo.sh -> `comprueba`).

CONTRATO (P1)
  Origen: /mnt/k01b/copias (root 750): la ultima coinalyze-full-<ts>.tar.gz.enc y su <nombre>.sha256 (enlace duro que la
    tarea del nodo renueva a las 00:30/06:30/12:30/18:30Z). Solo se lee.
  Destino: /etc/coinalyze-copia (root 700, ficheros 600; los pone el operador). destino.conf, lineas CLAVE=valor: HOST,
    PUERTO, HUELLA_SHA256 (sha256 del certificado DER, hex; los «:» se ignoran). ftp.cred: linea 1 usuario, linea 2 clave.
    Ni la IP ni la huella ni la clave van al repo (es publico) ni a argv, log, stdout o registro (P21).
  En el destino (su raiz) SOLO se tocan nombres que casan NOMBRE: <n>.parcial (subiendo), <n> (verificada), <n>.sha256.
    Cualquier otro fichero no se borra nunca. Retencion: las CONSERVA verificadas mas nuevas; borra solo tras verificar
    la de hoy (o verla ya verificada), nada si la de hoy fallo; un .parcial de mas de PARCIAL_MAX se borra.
  Registro: /srv/coinanalyze/harness/estado/copia-fuera.tsv (644: lo lee el vigia de 143 con usuario dinamico), una
    linea por pasada, CAMPOS separados por tabulador: ts OK|FALLO|SIN JUZGAR|NADA nombre sha256 bytes seg_subida
    seg_verifica borrados=N motivo. OK = subida, rebajada con el mismo sha256, renombrada y con su .sha256 en el
    destino; NADA = ya estaba verificada (no cuenta como OK). SIN JUZGAR = falta un paso del operador o el destino no
    responde: la pasada siguiente reintenta. rc: 0 OK/NADA, 1 FALLO, 2 SIN JUZGAR.
  Seguridad del canal: FTPS explicito (AUTH TLS) y la huella del certificado comparada ANTES de mandar USER; sin ella no
    hay login. FTP en claro, nunca. El canal de datos REANUDA la sesion TLS del de control (FileZilla lo exige): solo el
    servidor que tiene esa sesion, el de la huella, puede aceptarla.

Nucleo puro (P7): decide(), retencion(), juzga(), lee_registro(), ultima_ok(); el reloj, el disco y la red los trae quien
llama. Biblioteca estandar y nada mas (P8): corre con el python del sistema desde /opt/coinalyze-143/current.
Uso: python3 -I tools/copia_fuera.py sube|comprueba [--conf D] [--origen D] [--reg F] [--lock F] [--prod ORDEN]
"""

from __future__ import annotations

import argparse
import fcntl
import ftplib
import hashlib
import io
import os
import pathlib
import re
import ssl
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

CONF_DIR = pathlib.Path("/etc/coinalyze-copia")
ORIGEN = pathlib.Path("/mnt/k01b/copias")
REG = pathlib.Path("/srv/coinanalyze/harness/estado/copia-fuera.tsv")
PROD = "/srv/coinanalyze/harness/bin/prod"
LOCK = pathlib.Path("/run/lock/coinalyze-copia-fuera.lock")
CONSERVA = 7
PARCIAL_MAX = timedelta(days=1)
OK_MAX = timedelta(days=4)  # K126 (b) y la clave fuera_nodo de tools/vigia143.py: una sola definicion (P5)
DESFASE_140_MAX = timedelta(hours=30)  # K126 (a)
NOMBRE = re.compile(r"^coinalyze-full-(\d{8}T\d{6}Z)\.tar\.gz\.enc(\.sha256|\.parcial)?$")
CAMPOS = ("ts", "estado", "nombre", "sha256", "bytes", "seg_subida", "seg_verifica", "borrados", "motivo")
TIMEOUT = 60
BLOQUE = 1 << 20
PASO_CONF = "el operador: /etc/coinalyze-copia/destino.conf (HOST, PUERTO, HUELLA_SHA256; 600 root)"
PASO_CRED = "el operador: /etc/coinalyze-copia/ftp.cred (linea 1 usuario, linea 2 clave; 600 root)"


# ---- nucleo ----
def ts_de(nombre: str) -> datetime | None:
    m = NOMBRE.match(nombre)
    return datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC) if m else None


def es_copia(nombre: str) -> bool:
    """Una copia verificable: el .enc a secas (ni .sha256 ni .parcial)."""
    m = NOMBRE.match(nombre)
    return bool(m) and m.group(2) is None


def ultima(nombres) -> str | None:
    """La copia mas nueva por el <ts> de su nombre."""
    return max((n for n in nombres if es_copia(n)), key=ts_de, default=None)


def lee_registro(lineas) -> list[dict]:
    filas = []
    for ln in lineas:
        c = ln.rstrip("\r\n").split("\t")
        if len(c) != len(CAMPOS):
            continue
        f = dict(zip(CAMPOS, c, strict=True))
        try:
            f["t"] = datetime.strptime(f["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except ValueError:
            continue
        filas.append(f)
    return filas


def ultima_ok(filas: list[dict]) -> dict | None:
    return max((f for f in filas if f["estado"] == "OK"), key=lambda f: f["t"], default=None)


def _bytes(facts: dict | None) -> int | None:
    try:
        return int(facts["size"]) if facts and facts.get("type", "file") == "file" else None
    except (KeyError, TypeError, ValueError):
        return None


def decide(local: dict, filas: list[dict], listado: dict) -> str:
    """-> 'nada' si <local> ya esta verificada (una OK del registro con su nombre y sha256, y el destino la tiene con sus
    bytes y su .sha256); si no, 'subir'."""
    n = local["nombre"]
    ok = any(f["estado"] == "OK" and f["nombre"] == n and f["sha256"] == local["sha256"] for f in filas)
    en_destino = _bytes(listado.get(n)) == local["bytes"] and (n + ".sha256") in listado
    return "nada" if ok and en_destino else "subir"


def _modify(facts: dict) -> datetime | None:
    try:
        return datetime.strptime(facts["modify"][:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except (KeyError, TypeError, ValueError):
        return None


def retencion(listado: dict, hoy: str, ahora: datetime) -> list[str]:
    """Que borrar del destino DESPUES de verificar <hoy>. Solo nombres que casan NOMBRE; si <hoy> no esta en el listado
    como copia, nada. Se conservan las CONSERVA copias mas nuevas (y <hoy> siempre); de las demas, el .enc y su .sha256.
    Un .parcial con fecha de mas de PARCIAL_MAX se borra; sin fecha legible, se deja."""
    if not es_copia(hoy) or _bytes(listado.get(hoy)) is None:
        return []
    copias = sorted((n for n in listado if es_copia(n) and _bytes(listado[n]) is not None), key=ts_de, reverse=True)
    quedan = set(copias[:CONSERVA]) | {hoy}
    corte = min(ts_de(n) for n in quedan)
    borra = []
    for n, facts in listado.items():
        m = NOMBRE.match(n)
        if not m or facts.get("type", "file") != "file":
            continue
        base = n[: len(n) - len(m.group(2) or "")]
        if m.group(2) == ".parcial":
            t = _modify(facts)
            if t is not None and ahora - t > PARCIAL_MAX:
                borra.append(n)
        elif base not in quedan and ts_de(n) < corte:
            borra.append(n)
    return sorted(borra)


def juzga(ahora: datetime, enc_140: list[str] | None, locales: list[str] | None, filas: list[dict],
          listado: dict | str) -> list[tuple[str, str, str]]:
    """K126 sin bajar nada. -> [(parte, BIEN|ROJO|SIN JUZGAR, texto)] para (a) 140 frente al archivo, (b) edad de la
    ultima OK, (c) el destino la tiene con los bytes del registro. listado: dict, o el motivo (str) si no se pudo listar."""
    out = []
    u140, uloc = ultima(enc_140 or []), ultima(locales or [])
    if locales is None:
        out.append(("a", "SIN JUZGAR", "no puedo listar el archivo de 143 (copias/)"))
    elif u140 is None:
        out.append(("a", "SIN JUZGAR", "140 no dio ninguna coinalyze-full-*.enc (prod ls /var/backups/coinalyze)"))
    elif uloc is None:
        out.append(("a", "ROJO", f"el archivo de 143 no tiene ninguna copia; 140 tiene {u140}"))
    elif ts_de(u140) - ts_de(uloc) > DESFASE_140_MAX:
        h = (ts_de(u140) - ts_de(uloc)).total_seconds() / 3600
        out.append(("a", "ROJO", f"140 va {h:.1f} h por delante del archivo ({u140} frente a {uloc}; tope 30 h)"))
    else:
        out.append(("a", "BIEN", f"archivo {uloc}, 140 {u140}"))
    ok = ultima_ok(filas)
    if ok is None:
        out.append(("b", "ROJO", "copia-fuera.tsv no tiene ninguna pasada OK"))
    elif ahora - ok["t"] > OK_MAX:
        out.append(("b", "ROJO", f"la ultima OK es de {ok['ts']}, hace {(ahora - ok['t']).total_seconds() / 86400:.1f} d (tope 4)"))
    else:
        out.append(("b", "BIEN", f"ultima OK {ok['ts']} {ok['nombre']}"))
    if ok is None:
        out.append(("c", "SIN JUZGAR", "sin una OK no hay nombre que buscar en el destino"))
    elif isinstance(listado, str):
        out.append(("c", "SIN JUZGAR", f"destino: {listado}"))
    else:
        tiene = _bytes(listado.get(ok["nombre"]))
        if ok["bytes"].isdigit() and tiene == int(ok["bytes"]):
            out.append(("c", "BIEN", f"el destino tiene {ok['nombre']} con {ok['bytes']} bytes"))
        else:
            out.append(("c", "ROJO", f"el destino no tiene {ok['nombre']} con {ok['bytes']} bytes"
                                     + (f" (tiene {tiene})" if tiene is not None else " (no esta)")))
    return out


# ---- borde ----
class Falta(Exception):
    """Un paso del operador sin hacer: SIN JUZGAR con el paso."""


class Caido(Exception):
    """El destino no responde: SIN JUZGAR, la pasada siguiente reintenta."""


class Huella(Exception):
    """El certificado no es el de destino.conf: FALLO, y USER no se ha enviado."""


class _FTPS(ftplib.FTP_TLS):
    """FileZilla exige que el canal de datos REANUDE la sesion TLS del de control; ftplib no lo hace por si solo."""

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


def contexto() -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE  # no es de una CA: lo identifica la HUELLA, que se compara antes de USER
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    return c


def lee_conf(d: pathlib.Path) -> tuple[dict, str, str]:
    try:
        texto = (d / "destino.conf").read_text(encoding="utf-8")
    except OSError as e:
        raise Falta(f"falta destino.conf ({type(e).__name__}): {PASO_CONF}") from None
    conf = {}
    for ln in texto.splitlines():
        k, sep, v = ln.strip().partition("=")
        if sep and not k.startswith("#"):
            conf[k.strip()] = v.strip().strip("'\"")
    huella = conf.get("HUELLA_SHA256", "").replace(":", "").lower()
    if not conf.get("HOST") or not conf.get("PUERTO", "").isdigit() or not re.fullmatch(r"[0-9a-f]{64}", huella):
        raise Falta(f"destino.conf sin HOST, PUERTO o HUELLA_SHA256 legibles: {PASO_CONF}")
    conf["HUELLA_SHA256"] = huella
    try:
        cred = (d / "ftp.cred").read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise Falta(f"falta ftp.cred ({type(e).__name__}): {PASO_CRED}") from None
    if len(cred) < 2 or not cred[0] or not cred[1]:
        raise Falta(f"ftp.cred sin usuario y clave en sus dos primeras lineas: {PASO_CRED}")
    return conf, cred[0], cred[1]


def conecta(conf: dict, usuario: str, clave: str, fabrica=_FTPS):
    """AUTH TLS, huella, y solo entonces USER/PASS y PROT P."""
    ftp = fabrica(context=contexto(), timeout=TIMEOUT)
    try:
        ftp.connect(conf["HOST"], int(conf["PUERTO"]), timeout=TIMEOUT)
        ftp.auth()
        der = ftp.sock.getpeercert(binary_form=True) or b""
    except (OSError, EOFError, ftplib.Error) as e:
        ftp.close()
        raise Caido(f"no responde ({type(e).__name__})") from None
    if hashlib.sha256(der).hexdigest() != conf["HUELLA_SHA256"]:
        ftp.close()
        raise Huella("la huella del certificado no es la de destino.conf: no me identifico (USER no enviado)")
    try:
        ftp.login(usuario, clave)
        ftp.prot_p()
    except ftplib.error_perm as e:
        ftp.close()
        raise ftplib.error_perm(f"login o PROT P rechazados ({str(e)[:3]})") from None
    except (OSError, EOFError, ftplib.Error) as e:
        ftp.close()
        raise Caido(f"se corto al entrar ({type(e).__name__})") from None
    return ftp


def listado(ftp) -> dict:
    return {n: f for n, f in ftp.mlsd(facts=["type", "size", "modify"]) if n not in (".", "..")}


def _sha_fichero(f) -> str:
    h = hashlib.sha256()
    while b := f.read(BLOQUE):
        h.update(b)
    return h.hexdigest()


def _cierra(ftp) -> None:
    try:
        ftp.quit()
    except (OSError, EOFError, ftplib.Error):
        ftp.close()


def pasada(ahora: datetime, conf_dir: pathlib.Path, origen: pathlib.Path, filas: list[dict], fabrica=_FTPS) -> dict:
    """Una pasada del subidor. -> la fila del registro (sin escribirla)."""
    fila = dict.fromkeys(CAMPOS, "-")
    fila.update(ts=f"{ahora:%Y-%m-%dT%H:%M:%SZ}", borrados="borrados=0", motivo="")

    def acaba(estado: str, motivo: str) -> dict:
        fila.update(estado=estado, motivo=motivo)
        return fila

    try:
        conf, usuario, clave = lee_conf(conf_dir)
    except Falta as e:
        return acaba("SIN JUZGAR", str(e))
    try:
        nombre = ultima(os.listdir(origen))
    except OSError as e:
        return acaba("SIN JUZGAR", f"no puedo listar {origen} ({type(e).__name__})")
    if nombre is None:
        return acaba("SIN JUZGAR", f"no hay ninguna coinalyze-full-*.tar.gz.enc en {origen}")
    fila["nombre"] = nombre
    try:
        esperado = (origen / (nombre + ".sha256")).read_text(encoding="ascii").split()[0].lower()
    except (OSError, ValueError, IndexError) as e:
        return acaba("FALLO", f"{nombre}.sha256 ilegible o ausente ({type(e).__name__}): no subo sin poder contrastar")
    try:
        f = open(origen / nombre, "rb")  # noqa: SIM115 · un solo descriptor: si la tarea del nodo renueva el enlace, se sube lo hasheado
    except OSError as e:
        return acaba("SIN JUZGAR", f"no puedo abrir {nombre} ({type(e).__name__})")
    with f:
        fila["bytes"] = str(os.fstat(f.fileno()).st_size)
        fila["sha256"] = sha = _sha_fichero(f)
        if sha != esperado:
            return acaba("FALLO", f"el sha256 de {nombre} no es el de su .sha256: no conecto")
        try:
            ftp = conecta(conf, usuario, clave, fabrica)
        except Caido as e:
            return acaba("SIN JUZGAR", f"destino {e}")
        except (Huella, ftplib.error_perm) as e:
            return acaba("FALLO", str(e))
        parcial = nombre + ".parcial"
        try:
            lst = listado(ftp)
            if decide({"nombre": nombre, "sha256": sha, "bytes": int(fila["bytes"])}, filas, lst) == "subir":
                f.seek(0)
                t0 = time.monotonic()
                ftp.storbinary(f"STOR {parcial}", f, blocksize=BLOQUE)
                fila["seg_subida"] = f"{time.monotonic() - t0:.1f}"
                h, t0 = hashlib.sha256(), time.monotonic()
                ftp.retrbinary(f"RETR {parcial}", h.update, blocksize=BLOQUE)
                fila["seg_verifica"] = f"{time.monotonic() - t0:.1f}"
                if h.hexdigest() != sha:
                    ftp.delete(parcial)
                    return acaba("FALLO", f"la rebajada de {parcial} no tiene el sha256 local: quitada, sin renombrar ni borrar")
                if nombre in lst:
                    ftp.delete(nombre)  # una anterior sin verificar con el mismo nombre (NOMBRE: es nuestra)
                ftp.rename(parcial, nombre)
                ftp.storbinary(f"STOR {nombre}.sha256", io.BytesIO((origen / (nombre + ".sha256")).read_bytes()))
                lst = listado(ftp)
                if _bytes(lst.get(nombre)) != int(fila["bytes"]) or nombre + ".sha256" not in lst:
                    return acaba("FALLO", f"tras renombrar, el destino no lista {nombre} con sus bytes y su .sha256")
                estado = "OK"
            else:
                estado = "NADA"
            for i, n in enumerate(retencion(lst, nombre, ahora), 1):
                ftp.delete(n)
                fila["borrados"] = f"borrados={i}"
            return acaba(estado, "verificada leyendo el destino" if estado == "OK" else "ya estaba verificada")
        except ftplib.error_perm as e:
            return acaba("FALLO", f"el destino rechazo una orden ({str(e)[:3]})")
        except (OSError, EOFError, ftplib.Error) as e:
            return acaba("SIN JUZGAR", f"destino se corto a mitad ({type(e).__name__})")
        finally:
            _cierra(ftp)


def _limpio(texto: str, clave: str | None) -> str:
    """Tabuladores y saltos fuera; la clave, tapada (el usuario no: si se llamara «coinalyze» taparia los nombres)."""
    if clave:
        texto = texto.replace(clave, "***")
    return re.sub(r"[\t\r\n]+", " ", texto)[:400]


def _clave(conf_dir: pathlib.Path) -> str | None:
    try:
        return ((conf_dir / "ftp.cred").read_text(encoding="utf-8").splitlines() + ["", ""])[1]
    except OSError:
        return None


def escribe(reg: pathlib.Path, fila: dict) -> str:
    linea = "\t".join(str(fila[k]) for k in CAMPOS)
    nuevo = not reg.exists()
    with open(reg, "ab") as f:
        f.write(linea.encode("utf-8", "replace") + b"\n")
    if nuevo:
        os.chmod(reg, 0o644)
    return linea


def lee_filas(reg: pathlib.Path) -> list[dict]:
    try:
        return lee_registro(reg.read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return []


def sube(o, ahora: datetime, fabrica) -> int:
    try:
        lk = open(o.lock, "a")  # noqa: SIM115 (se cierra en el with de abajo)
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        fila = dict.fromkeys(CAMPOS, "-")
        fila.update(ts=f"{ahora:%Y-%m-%dT%H:%M:%SZ}", estado="SIN JUZGAR", borrados="borrados=0",
                    motivo=f"otra pasada en marcha o cerrojo {o.lock} inaccesible ({type(e).__name__})")
    else:
        with lk:
            fila = pasada(ahora, o.conf, o.origen, lee_filas(o.reg), fabrica)
    fila["motivo"] = _limpio(fila["motivo"], _clave(o.conf))
    print("copia-fuera " + escribe(o.reg, fila), flush=True)
    return {"OK": 0, "NADA": 0, "FALLO": 1}.get(fila["estado"], 2)


def _lista_140(orden: str) -> list[str] | None:
    try:
        r = subprocess.run([orden, "ls -1 /var/backups/coinalyze"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    nombres = [ln.strip() for ln in r.stdout.splitlines()]  # lo que no es un nombre (un error de ls) no casa
    # Media lista no dice cual es la ultima: rc != 0 es que prod no recibio la respuesta entera (Z5-23), y [CORTADO: es
    # que prod la recorto por su tope. Y alli siempre hay copias: una lista sin ninguna es que no se pudo leer.
    entera = r.returncode == 0 and not any(n.startswith("[CORTADO:") for n in nombres)
    return nombres if entera and ultima(nombres) else None


def comprueba(o, ahora: datetime, fabrica) -> int:
    try:
        conf, usuario, clave = lee_conf(o.conf)
    except Falta as e:
        print(f"SIN JUZGAR: {e}")
        return 2
    try:
        locales = os.listdir(o.origen)
    except OSError:
        locales = None
    lst: dict | str
    impostor = False
    try:
        ftp = conecta(conf, usuario, clave, fabrica)
    except Huella as e:  # alguien se hace pasar por el destino: eso no es «caido»
        lst, impostor = str(e), True
    except (Caido, ftplib.error_perm) as e:
        lst = str(e)
    else:
        try:
            lst = listado(ftp)
        except (OSError, EOFError, ftplib.Error) as e:
            lst = f"MLSD fallo ({type(e).__name__})"
        finally:
            _cierra(ftp)
    partes = juzga(ahora, _lista_140(o.prod), locales, lee_filas(o.reg), lst)
    if impostor:
        partes = [(p, "ROJO", t) if p == "c" else (p, e, t) for p, e, t in partes]
    orden = {"ROJO": 0, "SIN JUZGAR": 1, "BIEN": 2}
    partes.sort(key=lambda x: orden[x[1]])
    print(_limpio(" | ".join(f"({p}) {e}: {t}" for p, e, t in partes), clave))
    return 1 if partes[0][1] == "ROJO" else 2 if partes[0][1] == "SIN JUZGAR" else 0


def main(argv: list[str] | None = None, ahora: datetime | None = None, fabrica=_FTPS) -> int:
    a = argparse.ArgumentParser(description="la copia cifrada, fuera del nodo (FTPS): subir o comprobar")
    a.add_argument("orden", choices=("sube", "comprueba"))
    e = os.environ.get
    a.add_argument("--conf", type=pathlib.Path, default=pathlib.Path(e("COPIA_FUERA_CONF", CONF_DIR)))
    a.add_argument("--origen", type=pathlib.Path, default=pathlib.Path(e("COPIA_FUERA_ORIGEN", ORIGEN)))
    a.add_argument("--reg", type=pathlib.Path, default=pathlib.Path(e("COPIA_FUERA_REG", REG)))
    a.add_argument("--lock", type=pathlib.Path, default=pathlib.Path(e("COPIA_FUERA_LOCK", LOCK)))
    a.add_argument("--prod", default=e("COPIA_FUERA_PROD", PROD))
    o = a.parse_args(argv)
    ahora = ahora or datetime.now(UTC)
    return sube(o, ahora, fabrica) if o.orden == "sube" else comprueba(o, ahora, fabrica)


if __name__ == "__main__":
    sys.exit(main())

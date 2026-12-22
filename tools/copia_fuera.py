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
    VERIFICADA (Z5-22) = tiene bytes, los de su ultima OK del registro, y su .sha256 del destino, leido, dice el sha256 de
    esa OK. La que no lo cumple ni cuenta para las CONSERVA ni se borra: se dice en el motivo de la pasada.
  Registro: /srv/coinanalyze/harness/estado/copia-fuera.tsv (644: lo lee el vigia de 143 con usuario dinamico), una
    linea por pasada, CAMPOS separados por tabulador: ts OK|FALLO|SIN JUZGAR|NADA nombre sha256 bytes seg_subida
    seg_verifica borrados=N motivo. OK = subida, rebajada con el mismo sha256, renombrada y con su .sha256 en el
    destino; NADA = ya estaba verificada (no cuenta como OK). SIN JUZGAR = falta un paso del operador o el destino no
    responde: la pasada siguiente reintenta. rc: 0 OK/NADA, 1 FALLO, 2 SIN JUZGAR.
    Ni OK ni NADA sin haber LEIDO en el destino el .sha256 de la copia de hoy (L52-R). Si solo falla ese .sha256, se envia
    y se lee otra vez, sin volver a mover la copia; si sigue mal, FALLO. Una pasada que rebajo la copia y no llego a ver su
    .sha256 lo deja dicho al principio del motivo (REBAJADA): la siguiente se ocupa solo del .sha256.
  Seguridad del canal: FTPS explicito (AUTH TLS) y la huella del certificado comparada ANTES de mandar USER; sin ella no
    hay login. FTP en claro, nunca. El canal de datos REANUDA la sesion TLS del de control (FileZilla lo exige): solo el
    servidor que tiene esa sesion, el de la huella, puede aceptarla.

Nucleo puro (P7): decide(), duda(), verificadas(), retencion(), juzga(), lee_registro(), ultima_ok(); el reloj, el disco y
la red los trae quien llama. Biblioteca estandar y nada mas (P8): corre con el python del sistema desde /opt/coinalyze-143/current.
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
SUMA_MAX = 4096  # bytes de un .sha256: uno mayor no es una suma y no se baja
OK_MAX = timedelta(days=4)  # K126 (b) y la clave fuera_nodo de tools/vigia143.py: una sola definicion (P5)
DESFASE_140_MAX = timedelta(hours=30)  # K126 (a)
SIN_JUZGAR_MAX = timedelta(hours=48)  # K126 (c): cuatro pasadas; hasta ahi, un destino que no contesta es SIN JUZGAR
NOMBRE = re.compile(r"^coinalyze-full-(\d{8}T\d{6}Z)\.tar\.gz\.enc(\.sha256|\.parcial)?$")
REBAJADA = "copia rebajada con su sha256 y renombrada"  # asi empieza el motivo; lo lee probadas()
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
    """-> 'nada' si la copia <local> no hay que moverla: la ultima vez que se rebajo entera era esta (sha256 y bytes) y el
    destino la tiene con esos bytes; si no, 'subir'. Que quede VERIFICADA depende ademas de su .sha256: duda()."""
    f = probadas(filas).get(local["nombre"])
    esta = f is not None and (f["sha256"], f["bytes"]) == (local["sha256"], str(local["bytes"]))
    return "nada" if esta and _bytes(listado.get(local["nombre"])) == local["bytes"] else "subir"


def _modify(facts: dict) -> datetime | None:
    try:
        return datetime.strptime(facts["modify"][:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except (KeyError, TypeError, ValueError):
        return None


def oks(filas: list[dict]) -> dict[str, dict]:
    """La ultima OK de cada nombre: con que sha256 y bytes quedo verificada."""
    return {f["nombre"]: f for f in sorted(filas, key=lambda f: f["t"]) if f["estado"] == "OK"}


def probadas(filas: list[dict]) -> dict[str, dict]:
    """La ultima fila de cada nombre cuya copia se rebajo entera con su sha256: una OK, o una que lo logro y no llego a ver
    bien su .sha256 (REBAJADA). Esta segunda no verifica nada: solo evita mover otra vez la copia."""
    return {f["nombre"]: f for f in sorted(filas, key=lambda f: f["t"])
            if f["estado"] == "OK" or f["motivo"].startswith(REBAJADA)}


def _dudas(n: str, listado: dict, registro: dict[str, dict]) -> str | None:
    """Lo que ya dice el listado: por que la copia <n> no puede darse por verificada, o None si falta leer su .sha256."""
    if n not in listado:
        return "no esta"
    tiene, ok = _bytes(listado[n]), registro.get(n)
    if tiene is None or tiene <= 0:
        return "0 bytes" if tiene == 0 else "sin tamano"
    if ok is None:
        return "sin OK en el registro"
    if ok["bytes"] != str(tiene):
        return "bytes distintos de los del registro"
    suma = _bytes(listado.get(n + ".sha256"))
    if suma is None:
        return "sin .sha256"
    return None if 0 < suma <= SUMA_MAX else ".sha256 vacio" if suma == 0 else ".sha256 ilegible"


def duda(n: str, listado: dict, registro: dict[str, dict], lee_suma) -> str | None:
    """La definicion de VERIFICADA, una sola para la subida, la retencion y K126: None si <n> lo esta; si no, por que."""
    por = _dudas(n, listado, registro)
    if por is None:
        suma = lee_suma(n)
        por = ".sha256 ilegible" if suma is None else None if suma == registro[n]["sha256"] else "su .sha256 no es el del registro"
    return por


def verificadas(listado: dict, registro: dict[str, dict], lee_suma) -> tuple[set[str], dict[str, str]]:
    """-> (las copias verificadas del destino, {la que no lo esta: por que}). lee_suma(nombre) da el sha256 que dice su
    .sha256 del destino, o None si no lo da. Un .sha256 sin su copia tampoco esta verificado: ni cuenta ni se borra."""
    buenas, malas = set(), {}
    for n, facts in listado.items():
        m = NOMBRE.match(n)
        if not m or facts.get("type", "file") != "file":
            continue
        if m.group(2) == ".sha256" and n[: -len(".sha256")] not in listado:
            malas[n] = "sin su copia"
        elif m.group(2) is None:
            por = duda(n, listado, registro, lee_suma)
            if por is None:
                buenas.add(n)
            else:
                malas[n] = por
    return buenas, malas


def retencion(listado: dict, hoy: str, ahora: datetime, buenas=frozenset()) -> list[str]:
    """Que borrar del destino DESPUES de verificar <hoy>. Solo nombres que casan NOMBRE; si <hoy> no esta en el listado
    como copia, nada. buenas: las verificadas (verificadas()); solo ellas cuentan y solo ellas se borran. Se conservan las
    CONSERVA mas nuevas (y <hoy> siempre); de las demas, el .enc y su .sha256. Con CONSERVA o menos, ninguna; tampoco si
    <hoy> no es una de ellas. Un .parcial con fecha de mas de PARCIAL_MAX se borra; sin fecha legible, se deja."""
    if not es_copia(hoy) or _bytes(listado.get(hoy)) is None:
        return []
    borra = []
    if hoy in buenas:
        copias = sorted((n for n in buenas if es_copia(n) and n in listado), key=ts_de, reverse=True)
        quedan = set(copias[:CONSERVA]) | {hoy}
        corte = min(ts_de(n) for n in quedan)
        for n in copias:
            if n not in quedan and ts_de(n) < corte:
                borra += [n, n + ".sha256"]
    for n, facts in listado.items():
        m = NOMBRE.match(n)
        if m and m.group(2) == ".parcial" and facts.get("type", "file") == "file":
            t = _modify(facts)
            if t is not None and ahora - t > PARCIAL_MAX:
                borra.append(n)
    return sorted(borra)


def dicho(malas: dict[str, str]) -> str:
    """Las copias del destino sin verificar, para el motivo de la pasada: cuantas y, por su <ts>, cuales y por que."""
    if not malas:
        return ""
    cuales = ", ".join(f"{ts_de(n):%Y%m%dT%H%M%SZ} ({malas[n]})" for n in sorted(malas))
    return f"; {len(malas)} sin verificar en el destino, ni cuentan ni se borran: {cuales}"


def esperada(filas: list[dict]) -> dict | None:
    """La ultima pasada que llego a juzgar una copia (OK, NADA o FALLO): la suya es la que tiene que estar en el destino."""
    juzgadas = [f for f in sorted(filas, key=lambda f: f["t"]) if f["estado"] in ("OK", "NADA", "FALLO") and es_copia(f["nombre"])]
    return juzgadas[-1] if juzgadas else None


def sin_respuesta(ahora: datetime, filas: list[dict]) -> str | None:
    """Las ultimas pasadas, todas SIN JUZGAR y la primera de ellas de hace mas de SIN_JUZGAR_MAX: cuantas y por que. O None."""
    racha: list[dict] = []
    for f in sorted(filas, key=lambda f: f["t"])[::-1]:
        if f["estado"] != "SIN JUZGAR":
            break
        racha.append(f)
    if not racha or ahora - racha[-1]["t"] <= SIN_JUZGAR_MAX:
        return None
    return (f"{len(racha)} pasada(s) seguidas SIN JUZGAR desde {racha[-1]['ts']}, hace "
            f"{(ahora - racha[-1]['t']).total_seconds() / 3600:.1f} h (tope 48 h); la ultima: {racha[0]['motivo'][:120]}")


def juzga(ahora: datetime, enc_140: list[str] | None, locales: list[str] | None, filas: list[dict],
          listado: dict | str, suma: str | None = None) -> list[tuple[str, str, str]]:
    """K126 sin bajar ninguna copia. -> [(parte, BIEN|ROJO|SIN JUZGAR, texto)] para (a) 140 frente al archivo, (b) edad de
    la ultima OK, (c) la copia de esperada() esta VERIFICADA (duda()) y las pasadas contestan. listado: dict, o el motivo (str) si no se
    pudo listar; suma: lo que dice en el destino el .sha256 de esperada(), None si el destino no lo da."""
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
    toca, registro = esperada(filas), oks(filas)
    n = toca and toca["nombre"]
    rojo, resto = [], ("SIN JUZGAR", "")
    if (mudas := sin_respuesta(ahora, filas)) is not None:
        rojo.append(mudas)
    if uloc is not None and not any(f["nombre"] == uloc for f in filas) and ahora - ts_de(uloc) > SIN_JUZGAR_MAX:
        rojo.append(f"ninguna pasada ha mirado {uloc}, la ultima del archivo")
    if n is None:
        resto = ("SIN JUZGAR", "sin una OK no hay nombre que buscar en el destino")
    elif n not in registro:  # lo dice el registro solo, conteste o no el destino
        rojo.append(f"{n} no tiene una OK en el registro; su pasada de {toca['ts']}, {toca['estado']}: {toca['motivo'][:160]}")
    elif isinstance(listado, str):
        resto = ("SIN JUZGAR", f"destino: {listado}")
    else:
        tiene, bytes_ = _bytes(listado.get(n)), registro[n]["bytes"]
        por = duda(n, listado, registro, lambda _: suma)
        if por is None:
            resto = ("BIEN", f"el destino tiene {n} con {bytes_} bytes y su .sha256")
        elif str(tiene) != bytes_:
            rojo.append(f"el destino no tiene {n} con {bytes_} bytes" + (f" (tiene {tiene})" if tiene is not None else " (no esta)"))
        else:
            rojo.append(f"el destino tiene {n} sin verificar: {por}")
    if rojo:
        out.append(("c", "ROJO", "; ".join(rojo + ([resto[1]] if resto[0] == "SIN JUZGAR" and resto[1] else []))))
    else:
        out.append(("c", *resto))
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


def _suma_del_destino(ftp, n: str) -> str | None:
    """El sha256 que dice <n>.sha256 en el destino; None si el destino no lo da (si se corta la conexion, la excepcion sube)."""
    trozos: list[bytes] = []
    try:
        ftp.retrbinary(f"RETR {n}.sha256", trozos.append, blocksize=BLOQUE)
    except ftplib.error_perm:
        return None
    return (b"".join(trozos).decode("ascii", "replace").split() or [""])[0].lower()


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
        suma = (origen / (nombre + ".sha256")).read_bytes()  # lo que se contrasta es lo que se envia
        esperado = suma.decode("ascii").split()[0].lower()
    except (OSError, ValueError, IndexError) as e:
        return acaba("FALLO", f"{nombre}.sha256 ilegible o ausente ({type(e).__name__}): no subo sin poder contrastar")
    try:
        f = open(origen / nombre, "rb")  # noqa: SIM115 · un solo descriptor: si la tarea del nodo renueva el enlace, se sube lo hasheado
    except OSError as e:
        return acaba("SIN JUZGAR", f"no puedo abrir {nombre} ({type(e).__name__})")
    with f:
        fila["bytes"] = str(os.fstat(f.fileno()).st_size)
        if fila["bytes"] == "0":
            return acaba("FALLO", f"{nombre} tiene 0 bytes: no es una copia, no conecto")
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
        nota = ""  # lo ya hecho, delante del motivo si la pasada no acaba bien
        try:
            lst = listado(ftp)
            previa = probadas(filas).get(nombre)
            subida = decide({"nombre": nombre, "sha256": sha, "bytes": int(fila["bytes"])}, filas, lst) == "subir"
            if subida:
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
                nota = REBAJADA + "; "
                ftp.storbinary(f"STOR {nombre}.sha256", io.BytesIO(suma))
                lst = listado(ftp)
                if _bytes(lst.get(nombre)) != int(fila["bytes"]):
                    return acaba("FALLO", f"tras renombrar, el destino no lista {nombre} con sus bytes")
            registro = oks(filas) | {nombre: {"sha256": sha, "bytes": fila["bytes"]}}  # la de hoy: sus bytes ya estan probados
            antes = por = duda(nombre, lst, registro, lambda n: _suma_del_destino(ftp, n))
            if por:  # solo el .sha256: enviarlo y leerlo otra vez, sin mover la copia
                nota += f"su .sha256 no valia ({antes}) y se envia otra vez; "
                ftp.storbinary(f"STOR {nombre}.sha256", io.BytesIO(suma))
                lst = listado(ftp)
                por = duda(nombre, lst, registro, lambda n: _suma_del_destino(ftp, n))
                if por:
                    return acaba("FALLO", f"{nota}{nombre} sigue sin verificar: {por}")
            if subida:
                estado, motivo = "OK", "verificada leyendo el destino"
            elif previa["estado"] == "OK":
                estado, motivo = "NADA", "ya estaba verificada"
            else:
                estado, motivo = "OK", f"verificada: rebajada en la pasada de {previa['ts']}, y ahora con su .sha256"
            if antes:
                motivo += f"; su .sha256 no valia ({antes}): enviado otra vez y leido"
            try:  # la de hoy ya esta leida
                buenas, malas = verificadas(lst, registro, lambda n: sha if n == nombre else _suma_del_destino(ftp, n))
            except (OSError, EOFError, ftplib.Error) as e:  # la de hoy ya esta verificada: eso no se pierde
                return acaba(estado, f"{motivo}; no pude leer los .sha256 del destino ({type(e).__name__}): no borro nada")
            for i, n in enumerate(retencion(lst, nombre, ahora, buenas), 1):
                ftp.delete(n)
                fila["borrados"] = f"borrados={i}"
            return acaba(estado, motivo + dicho(malas))
        except ftplib.error_perm as e:
            return acaba("FALLO", f"{nota}el destino rechazo una orden ({str(e)[:3]})")
        except (OSError, EOFError, ftplib.Error) as e:
            return acaba("SIN JUZGAR", f"{nota}destino se corto a mitad ({type(e).__name__})")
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
    filas = lee_filas(o.reg)
    try:
        conf, usuario, clave = lee_conf(o.conf)
    except Falta as e:
        if (mudas := sin_respuesta(ahora, filas)) is not None:
            print(_limpio(f"(c) ROJO: {mudas} | SIN JUZGAR: {e}", _clave(o.conf)))
            return 1
        print(f"SIN JUZGAR: {e}")
        return 2
    try:
        locales = os.listdir(o.origen)
    except OSError:
        locales = None
    lst: dict | str
    toca, suma, impostor = esperada(filas), None, False
    try:
        ftp = conecta(conf, usuario, clave, fabrica)
    except Huella as e:  # alguien se hace pasar por el destino: eso no es «caido»
        lst, impostor = str(e), True
    except (Caido, ftplib.error_perm) as e:
        lst = str(e)
    else:
        que = "MLSD"
        try:
            lst = listado(ftp)
            if toca and _dudas(toca["nombre"], lst, oks(filas)) is None:  # un centenar de bytes, por esta misma conexion
                que = f"RETR {toca['nombre']}.sha256"
                suma = _suma_del_destino(ftp, toca["nombre"])
        except (OSError, EOFError, ftplib.Error) as e:
            lst = f"{que} fallo ({type(e).__name__})"
        finally:
            _cierra(ftp)
    partes = juzga(ahora, _lista_140(o.prod), locales, filas, lst, suma)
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

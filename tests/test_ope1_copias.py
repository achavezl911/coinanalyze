"""OPE1-N2 y N5 · las copias diarias de 143: los dias que faltan, el disco lleno en cada paso, lo que 140 reescribio despues.

Los dos guiones de verdad con el prodsql de tests/test_ojo7_02.py, que aqui ademas sabe que dias ya no tiene la base."""

from __future__ import annotations

import gzip
import hashlib
import os
import subprocess
from datetime import date, timedelta

import pytest
from test_ojo7_02 import CARPETAS, LUNES, _dias, _timer, m  # noqa: F401 -- m es la fixture

# Delante del prodsql de alli: lo que la base ya no tiene, lo que reescribio (y a que hora) y las consultas que fallan.
DELANTE = r"""#!/bin/bash
q="$*"; echo "$q" >> "${0%/*}/consultas"
d=$(grep -oE "'[0-9]{4}-[0-9]{2}-[0-9]{2} " <<< "$q" | head -1 | tr -d "' ")
if [[ $q == *"max(w)"* ]]; then [ -z "${MUDA:-}" ] || exit 1; cat "${0%/*}/reescritos" 2>/dev/null; exit 0; fi
if [ -n "${DESDE:-}" ] && [ "$d" \< "$DESDE" ]; then [[ $q != "SELECT count"* ]] || echo 0; exit 0; fi
if [ -n "${CORTA:-}" ] && [[ $q == "SELECT count"* ]]; then echo 41; exit 0; fi
"""
LIBRO, MINUTO, HORA, LIQ = "copia-dato/libro-minuto", "copia-dato/flujo-minuto", "copia-dato/flujo-hora", "liq-evento"
D = timedelta(days=1)


@pytest.fixture
def k(m):  # noqa: F811
    viejo = (m / "prodsql").read_text().split("\n", 1)[1]
    (m / "prodsql").write_text(DELANTE + viejo)
    return m


def corre(k, guion="coin-copia-dato.sh", *args, hoy=LUNES, antes="", **env):
    sh = "bash" if "dato" in guion else "sh"
    orden = [sh, str(k / guion), *args]
    if antes:
        orden = ["unshare", "-rm", "bash", "-c", f'{antes}; {sh} {k / guion} {" ".join(args)}; echo "rc=$?"; {sh} -c "cd {k}/k01b; find . -type f"']
    r = subprocess.run(orden, capture_output=True, text=True, timeout=300,
                       env={**os.environ, "PATH": f"{k}/bin:/usr/bin:/bin", "HOY": hoy.isoformat(), **env})
    return r.returncode, r.stdout


def ficheros(k, carpeta):
    return sorted(f.name for f in (k / "k01b" / carpeta).iterdir())


def bueno(k, carpeta, dia) -> bool:
    f = k / "k01b" / carpeta / f"{carpeta.split('/')[-1]}-{dia}.psv.gz"
    return hashlib.sha256(f.read_bytes()).hexdigest() == f.with_name(f.name + ".sha256").read_text().split()[0] and len(gzip.decompress(f.read_bytes())) > 0


@pytest.mark.parametrize("sin", [0, 1, 3, 10])
def test_dias_sin_copiar(k, sin):
    """Encendido el lunes, `sin` dias apagado y otra vez. El libro de 140 dura tres dias: lo que ya no esta se dice, con rc 1 y una vez."""
    assert _timer(k, LUNES) == [0, 0]
    vuelve = LUNES + (sin + 1) * D
    libro = vuelve - 3 * D                                        # lo mas viejo que 140 guarda del libro ese dia
    rc, texto = corre(k, hoy=vuelve, DESDE="")
    assert rc == 0, texto
    corre(k, "coin-liq-evento.sh", hoy=vuelve)
    todos = {LUNES + i * D for i in range(-1, sin + 1)}
    for c in (MINUTO, HORA, "copia-dato/velas4h", LIQ):
        assert todos <= _dias(k, c)
    assert {d for d in todos if d >= libro - D} <= _dias(k, LIBRO)
    assert all(bueno(k, c, vuelve - D) for c in CARPETAS)
    rc, texto = corre(k, hoy=vuelve)
    assert rc == 0 and " ok " not in texto                       # la segunda no copia nada


def test_lo_que_140_ya_no_tiene_se_dice_una_vez_y_no_es_un_fichero(k):
    assert corre(k, "coin-copia-dato.sh", "libro-minuto")[0] == 0
    vuelve = LUNES + 6 * D
    desde = (vuelve - 3 * D).isoformat()
    rc, texto = corre(k, "coin-copia-dato.sh", "libro-minuto", hoy=vuelve, DESDE=desde)
    perdido = (vuelve - 4 * D).isoformat()
    assert rc == 1 and f"FALLA libro-minuto {perdido}: 140 no tiene nada de ese dia" in texto and texto.count("FALLA") == 1
    assert f"{desde} ok " in texto and "140 ya poda ese dia: empieza en" in texto
    assert perdido not in str(_dias(k, LIBRO)) and f"libro-minuto-{perdido}.sin-filas" in ficheros(k, LIBRO)
    rc, texto = corre(k, "coin-copia-dato.sh", "libro-minuto", hoy=vuelve, DESDE=desde)
    assert rc == 0 and f"{perdido} sin copia" in texto
    # si la base lo vuelve a tener, se copia y la marca se va
    assert corre(k, "coin-copia-dato.sh", "libro-minuto", hoy=vuelve)[0] == 0
    assert vuelve - 4 * D in _dias(k, LIBRO) and not [x for x in ficheros(k, LIBRO) if "sin-filas" in x]


def test_liquidaciones_perdidas_tambien(k):
    rc, texto = corre(k, "coin-liq-evento.sh", DESDE=(LUNES - 5 * D).isoformat())
    assert rc == 1 and texto.count("FALLA") == 25 and texto.count(" ok ") == 5
    rc, texto = corre(k, "coin-liq-evento.sh", DESDE=(LUNES - 5 * D).isoformat())
    assert rc == 0 and "FALLA" not in texto and " ok " not in texto


LLENO = "mkdir -p {k}/k01b && mount -t tmpfs -o size={mb},nr_inodes={ino} x {k}/k01b"


@pytest.mark.parametrize("guion,args", [("coin-copia-dato.sh", ("flujo-hora", "2026-12-14")), ("coin-liq-evento.sh", ("2026-12-14",))])
@pytest.mark.parametrize("mb,ino,hay", [("12m", 100, True), ("1m", 100, False), ("5m", 100, False), ("12m", 1, False), ("12m", 3, False), ("12m", 4, False),
                                        ("12m", 5, False), ("12m", 6, False)],
                         ids=["con_sitio", "no_cabe_lo_leido", "no_cabe_comprimido", "ni_la_carpeta", "ni_el_cerrojo", "sin_nodos_4", "sin_nodos_5", "sin_nodos_6"])
def test_disco_lleno_en_cada_paso(k, guion, args, mb, ino, hay):
    """Por bytes y por nodos: sin sitio para lo leido, para lo comprimido o para el sha256. Un ok es un fichero con su sello; un fallo no
    deja ni el fichero ni restos."""
    rc, texto = corre(k, guion, *args, hoy=LUNES + D, antes=LLENO.format(k=k, mb=mb, ino=ino), FILAS="30000", GRANDE="3000000")
    esta = "2026-12-14.psv.gz\n" in texto
    if hay or esta:
        assert "2026-12-14 ok 30000 filas" in texto or "2026-12-14 ok 4" in texto, texto
        assert "rc=0" in texto and ".psv.gz.sha256\n" in texto and ".tmp" not in texto
    if not hay and not esta:
        assert "rc=1" in texto and "FALLA" in texto and " ok " not in texto, texto
        assert ".psv.gz" not in texto.split("rc=1")[1] and ".tmp" not in texto.split("rc=1")[1], texto
    assert esta or not hay


def test_una_consulta_que_falla_y_una_copia_corta(k):
    rc, texto = corre(k, "coin-copia-dato.sh", "flujo-minuto", CORTA="1")
    assert rc == 1 and "copiadas 40, la base tiene 41" in texto and " ok " not in texto and not _dias(k, MINUTO)
    rc, texto = corre(k, "coin-copia-dato.sh", "flujo-minuto", MUDA="1")
    assert rc == 1 and "no pude leer que dias reescribio 140" in texto and len(_dias(k, MINUTO)) == 28  # copia igual lo que falta


@pytest.mark.parametrize("carpeta,rehace", [(MINUTO, True), (HORA, True), (LIBRO, False), ("copia-dato/velas4h", False)])
@pytest.mark.parametrize("margen,despues", [(-61, False), (-59, True), (3600, True)])
def test_se_rehace_lo_que_140_reescribio(k, carpeta, rehace, margen, despues):
    """El minuto de margen, a un segundo de cada lado. Solo el order-flow, que es lo que la cinta repone."""
    parte = carpeta.split("/")[1]
    dia = LUNES - 10 * D if rehace else LUNES - D
    assert corre(k, "coin-copia-dato.sh", parte)[0] == 0
    f = k / "k01b" / carpeta / f"{parte}-{dia}.psv.gz"
    hora = 1_760_000_000
    os.utime(f, (hora, hora))
    (k / "reescritos").write_text(f"{dia - D}|{hora}\n{dia}|{hora + margen}\n")
    rc, texto = corre(k, "coin-copia-dato.sh", parte)
    assert rc == 0 and texto.count("rehecha: 140 la reescribio despues de copiarla; antes 40 filas") == (1 if rehace and despues else 0), texto
    assert (f.stat().st_mtime == hora) == (not (rehace and despues)) and bueno(k, carpeta, dia)
    assert not [x for x in ficheros(k, carpeta) if "anterior" in x or "tmp" in x]
    assert " ok " not in corre(k, "coin-copia-dato.sh", parte)[1]  # y la siguiente ya no


@pytest.mark.parametrize("corte", [False, True])
@pytest.mark.parametrize("eran,queda", [(44, False), (45, True)])
def test_si_la_nueva_es_mucho_mas_pobre_se_guardan_las_dos(k, eran, queda, corte):
    """140 reescribio el dia y tiene 40 filas: la de antes solo se borra si no pasaba de 44 (9 de cada 10). Tambien si la luz se fue justo
    al cambiar una por otra, con la nueva ya en su sitio."""
    dia = LUNES - 10 * D
    assert corre(k, "coin-copia-dato.sh", "flujo-minuto")[0] == 0
    f = k / "k01b" / MINUTO / f"flujo-minuto-{dia}.psv.gz"
    vieja = f.with_name(f.name + ".anterior") if corte else f
    crudo = gzip.compress("".join(f"{dia} 00:00:00+00|{i}\n" for i in range(eran)).encode())
    vieja.write_bytes(crudo)
    vieja.with_name(vieja.name + ".sha256").write_text(f"{hashlib.sha256(crudo).hexdigest()}  {f.name}\n")
    os.utime(vieja, (1_760_000_000, 1_760_000_000))
    (k / "reescritos").write_text("" if corte else f"{dia}|1760003600\n")
    rc, texto = corre(k, "coin-copia-dato.sh", "flujo-minuto")
    otras = [x for x in ficheros(k, MINUTO) if "mas-filas" in x or "anterior" in x]
    guardada = f"{f.name}.mas-filas-20251009T085320Z"
    assert rc == int(queda) and otras == ([guardada, guardada + ".sha256"] if queda else []), (rc, texto, otras)
    assert len(gzip.decompress(f.read_bytes()).splitlines()) == 40 and bueno(k, MINUTO, dia)
    if queda:
        assert f.with_name(guardada).read_bytes() == crudo and f"40 filas de ese dia y la copia de antes {eran}" in texto
        assert corre(k, "coin-copia-dato.sh", "flujo-minuto")[0] == 0  # se dice una vez


def test_si_la_nueva_no_se_puede_hacer_queda_la_de_antes(k):
    dia = LUNES - D
    assert corre(k, "coin-copia-dato.sh", "flujo-minuto", str(dia))[0] == 0
    f = k / "k01b" / MINUTO / f"flujo-minuto-{dia}.psv.gz"
    antes = f.read_bytes()
    (k / "reescritos").write_text(f"{dia}|{2_000_000_000}\n")
    for env in (dict(CORTA="1"), dict(DESDE="2027-01-01")):
        rc, texto = corre(k, "coin-copia-dato.sh", "flujo-minuto", str(dia), **env)
        assert rc == 1 and "FALLA" in texto and f.read_bytes() == antes and bueno(k, MINUTO, dia), texto
    assert ficheros(k, MINUTO) == [f.name, f.name + ".sha256"]


@pytest.mark.parametrize("punto", ["antes_de_poner", "sin_fichero", "sin_sello", "puesta"])
def test_un_corte_al_cambiar_una_por_otra(k, punto):
    """Con la de antes marcada `.anterior`, vale la que casa con su sha256; acabe donde acabe, la corrida siguiente deja una y buena."""
    dia = LUNES - D
    corre(k, "coin-copia-dato.sh", "flujo-minuto", str(dia))
    f = k / "k01b" / MINUTO / f"flujo-minuto-{dia}.psv.gz"
    s = f.with_name(f.name + ".sha256")
    for x in (f, s):
        (f.with_name(x.name.replace(".psv.gz", ".psv.gz.anterior"))).write_bytes(x.read_bytes())
    if punto == "sin_fichero":
        f.unlink()
    elif punto == "sin_sello":  # la nueva puesta y su sello aun el de antes
        f.write_bytes(gzip.compress(b"otra\n"))
    rc, texto = corre(k, "coin-copia-dato.sh", "flujo-minuto", str(dia))
    assert rc == 0 and bueno(k, MINUTO, dia) and ficheros(k, MINUTO) == [f.name, s.name], texto
    assert len(gzip.decompress(f.read_bytes()).splitlines()) == 40


def test_un_fichero_partido_se_vuelve_a_copiar_y_uno_viejo_no_se_toca(k):
    corre(k, "coin-copia-dato.sh", "flujo-minuto")
    carpeta = k / "k01b" / MINUTO
    roto = carpeta / f"flujo-minuto-{LUNES - 2 * D}.psv.gz"
    roto.write_bytes(roto.read_bytes()[:30])
    viejo = carpeta / f"flujo-minuto-{LUNES - 29 * D}.psv.gz"      # 140 ya no lo tiene entero: no se rehace aunque se pida
    viejo.write_bytes(b"de otra epoca")
    rc, texto = corre(k, "coin-copia-dato.sh", "flujo-minuto")
    assert rc == 0 and texto.count("rehecha: su sha256 no casaba") == 1 and bueno(k, MINUTO, LUNES - 2 * D), texto
    (k / "reescritos").write_text(f"{LUNES - 29 * D}|{2_000_000_000}\n")
    rc, texto = corre(k, "coin-copia-dato.sh", "flujo-minuto", str(LUNES - 29 * D))
    assert rc == 0 and "ya copiado" in texto and viejo.read_bytes() == b"de otra epoca"


@pytest.mark.parametrize("guion,parte,carpeta", [("coin-copia-dato.sh", "flujo-hora", "copia-dato"), ("coin-liq-evento.sh", None, "liq-evento")])
def test_restos_de_una_corrida_muerta_y_dos_a_la_vez(k, guion, parte, carpeta):
    raiz = k / "k01b" / carpeta
    raiz.mkdir(parents=True)
    (raiz / ".tmp.abcdef").write_text("a medias")
    args = [x for x in (parte, str(LUNES - D)) if x]
    sh = "bash" if parte else "sh"
    env = {**os.environ, "PATH": f"{k}/bin:/usr/bin:/bin", "HOY": LUNES.isoformat()}
    dos = [subprocess.Popen([sh, str(k / guion), *args], env=env, stdout=subprocess.PIPE, text=True) for _ in range(2)]
    texto = "".join(p.communicate(timeout=120)[0] for p in dos)
    assert [p.returncode for p in dos] == [0, 0] and texto.count(" ok ") == 1 and texto.count("ya copiado") == 1
    assert not [x.name for x in raiz.rglob("*") if ".tmp" in x.name]


def test_los_dias_que_mira_cada_parte(k):
    corre(k)
    corre(k, "coin-liq-evento.sh")
    n = {c: _dias(k, c) for c in CARPETAS}
    assert {c: len(x) for c, x in n.items()} == {LIBRO: 4, MINUTO: 28, HORA: 30, "copia-dato/velas4h": 30, LIQ: 30}
    assert all(max(x) == LUNES - D for x in n.values()) and isinstance(LUNES, date)


def test_una_parte_que_no_existe(k):
    rc, texto = corre(k, "coin-copia-dato.sh", "flujo")
    assert rc == 1 and "no conozco la parte flujo" in texto and not (k / "k01b").exists()

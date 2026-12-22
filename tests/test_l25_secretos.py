"""L25 punto 1 (Z5-27): busca-secretos y respalda-libretas dicen fichero y linea, nunca el valor.

Todo secreto de aqui es un marcador que se construye al correr. El respaldo se corre entero, con sus rutas fijas
/srv/coinanalyze cambiadas por un arbol temporal y un remoto git local.
"""
from __future__ import annotations

import os
import random
import re
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
BUSCA = RAIZ / "harness/bin/busca-secretos"
RESPALDA = RAIZ / "harness/bin/respalda-libretas"
VALOR = "solo_para_prueba_" + "X" * 16
PREFIJO = "gh" + "p_" + "a1B2" * 9
LINEA = "pass" + "word=" + VALOR


def busca(*rutas, cwd=None, env=None) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(BUSCA), *map(str, rutas)], capture_output=True, text=True, cwd=cwd, timeout=60,
                          env={**os.environ, **(env or {})}, errors="replace")


def sin_rastro(texto: str, valor: str = VALOR, trozo: int = 8) -> None:
    """Ni el valor ni ningun trozo suyo de `trozo` caracteres."""
    for i in range(len(valor) - trozo + 1):
        assert valor[i:i + trozo] not in texto, (valor[i:i + trozo], texto)


# ---- busca-secretos --------------------------------------------------------------------------------------------------

def test_original_z5_27_dice_el_fichero_y_no_el_valor(tmp_path):
    f = tmp_path / "prueba.txt"
    f.write_text(LINEA + "\n")
    r = busca(f)
    assert r.returncode == 1
    assert f.name in r.stdout + r.stderr
    sin_rastro(r.stdout + r.stderr)


@pytest.mark.parametrize("antes", [0, 1, 6])
def test_dice_la_linea_exacta(tmp_path, antes):
    f = tmp_path / "a b.md"
    f.write_text("prosa\n" * antes + LINEA + "\nprosa\n")
    r = busca(f)
    assert (r.returncode, r.stdout) == (1, f"   {f}:{antes + 1}\n")


def test_en_medio_de_una_linea_larga(tmp_path):
    f = tmp_path / "larga.json"
    f.write_text("una\n" + "x" * 200_000 + " " + LINEA + " " + "y" * 200_000 + "\n")
    r = busca(tmp_path)
    assert (r.returncode, r.stdout) == (1, f"   {f}:2\n")
    assert len(r.stderr) < 200
    sin_rastro(r.stdout + r.stderr)


def test_linea_con_numeros_y_dos_puntos_no_confunde_al_recorte(tmp_path):
    """La linea empieza como la salida de grep: solo sale su numero, no el que trae escrito."""
    f = tmp_path / "n.txt"
    f.write_text("777:888:" + LINEA + "\r\n")
    r = busca(f)
    assert (r.returncode, r.stdout) == (1, f"   {f}:1\n")


def test_repetido_y_varios_ficheros(tmp_path):
    (tmp_path / "a").write_text(f"{LINEA}\n{LINEA}\n")
    (tmp_path / "b").write_text(f"limpio\nGH={PREFIJO}\n")
    (tmp_path / "c").write_text("limpio\n")
    r = busca(tmp_path)
    assert r.returncode == 1
    assert sorted(r.stdout.splitlines()) == [f"   {tmp_path}/a:1", f"   {tmp_path}/a:2", f"   {tmp_path}/b:2"]
    assert "2 fichero(s)" in r.stderr
    sin_rastro(r.stdout + r.stderr)
    sin_rastro(r.stdout + r.stderr, PREFIJO)


@pytest.mark.parametrize("contenido", ["limpio\n", LINEA + "\n"])
@pytest.mark.parametrize("en_directorio", [False, True])
def test_en_el_nombre_del_fichero(tmp_path, contenido, en_directorio):
    """El nombre tambien viaja al remoto: cuenta, y no se escribe; se dice donde esta por su inodo."""
    f = tmp_path / f"copia-{PREFIJO}" / "x.txt" if en_directorio else tmp_path / f"copia-{PREFIJO}.txt"
    f.parent.mkdir(exist_ok=True)
    f.write_text(contenido)
    for r in (busca(tmp_path), busca(f)):
        assert r.returncode == 1, r
        assert f"{tmp_path}/<nombre oculto" in r.stdout and f"inodo {f.stat().st_ino}" in r.stdout
        assert ("inodo " + str(f.stat().st_ino) + ">:1\n" in r.stdout) == (contenido != "limpio\n")
        sin_rastro(r.stdout + r.stderr, PREFIJO)
        sin_rastro(r.stdout + r.stderr)


def test_el_nombre_en_un_argumento_que_no_existe(tmp_path):
    r = busca(tmp_path / PREFIJO)
    assert r.returncode == 2 and "no existe" in r.stderr
    sin_rastro(r.stdout + r.stderr, PREFIJO)


def test_nombre_con_salto_de_linea_se_mira_entero(tmp_path):
    (tmp_path / "uno\ndos.txt").write_text(LINEA + "\n")
    r = busca(tmp_path)
    assert r.returncode == 1 and r.stdout.count("\n") == 1 and r.stdout.endswith(":1\n")
    sin_rastro(r.stdout + r.stderr)


def test_en_un_fichero_binario(tmp_path):
    """Los binarios se saltan, como antes (grep -I): ni se repiten ni cambian el rc. El del texto de al lado si sale."""
    (tmp_path / "b.bin").write_bytes(b"\x00\x01" + LINEA.encode() + b"\n\xff\xfe")
    (tmp_path / "tarde.bin").write_bytes(b"texto\n" * 40_000 + b"\x00" + LINEA.encode() + b"\n")
    r = busca(tmp_path)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    (tmp_path / "t.txt").write_text(LINEA + "\n")
    r = busca(tmp_path)
    assert (r.returncode, r.stdout) == (1, f"   {tmp_path}/t.txt:1\n")
    sin_rastro(r.stdout + r.stderr)


@pytest.mark.skipif(os.geteuid() == 0, reason="root lo lee todo")
def test_sin_permiso_de_lectura(tmp_path):
    """No se pudo mirar: rc 2 y se nombra, no «limpio». Si ademas hay un hallazgo, manda el hallazgo (rc 1)."""
    f = tmp_path / "cerrado.txt"
    f.write_text(LINEA + "\n")
    f.chmod(0)
    for ruta in (f, tmp_path):
        r = busca(ruta)
        assert r.returncode == 2 and r.stdout == "" and f"no se puede leer {f}" in r.stderr, r
        sin_rastro(r.stdout + r.stderr)
    g = tmp_path / f"{PREFIJO}.txt"
    g.write_text("x")
    g.chmod(0)
    r = busca(tmp_path)
    assert r.returncode == 1 and r.stderr.count("no se puede leer") == 2
    sin_rastro(r.stdout + r.stderr, PREFIJO)
    g.unlink()
    d = tmp_path / f"dir-{PREFIJO}"
    d.mkdir()
    d.chmod(0)
    f.unlink()
    r = busca(tmp_path)
    d.chmod(0o700)
    assert r.returncode == 2 and "recorrer entero" in r.stderr
    sin_rastro(r.stdout + r.stderr, PREFIJO)


@pytest.mark.parametrize("n,rc", [(11, 0), (12, 1)])
def test_borde_de_doce_caracteres(tmp_path, n, rc):
    f = tmp_path / "x"
    f.write_text("token=" + "Z" * n + "\n")
    r = busca(f)
    assert r.returncode == rc and "ZZZ" not in r.stdout + r.stderr


def _base_mira(f: Path) -> list[int]:
    """Las lineas que marcaba la base (los tres grep de b5d76915), para el diferencial."""
    t = BUSCA.read_text()
    res = "\n".join(re.findall(r"^RE_(?:PEM|ESP|ASIG|NETRC|PREFIJO)=.*$", t, re.M))
    assert res.count("\n") == 4
    guion = res + """
grep -nIE -e "$RE_PEM" -e "$RE_ASIG" -e "$RE_NETRC" -e "$RE_PREFIJO" "$1" 2>/dev/null \\
  | grep -vE '[=:][[:space:]]*["'"'"']?\\$' | grep -vE '\\$\\{[A-Za-z_]'"""
    # En C, que es como mira el buscador desde L25-R2: sus patrones cuentan bytes.
    out = subprocess.run(["bash", "-c", guion, "x", str(f)], capture_output=True, text=True,
                         env={**os.environ, "LC_ALL": "C"}).stdout
    return [int(x.split(":", 1)[0]) for x in out.splitlines()]


def _forma_nueva(linea: str) -> bool:
    """L25-R, dicho de otra manera: nombre de credencial, comilla opcional, `=` o `:` y 12+ signos que mezclan clases.
    Un caracter que no es ASCII vale lo que un espacio (L25-R2)."""
    for m in re.finditer(r"""(?i)(?:secret|token|api_key)[a-z_]*["']?[\s\x80-\U0010ffff]*[=:][\s\x80-\U0010ffff]*["']?[\s\x80-\U0010ffff]*([a-z0-9/+_.-]{12,})={0,2}(?![a-z0-9/+_.=${(\[-])""", linea):
        if sum(bool(re.search(c, m[1])) for c in ("[a-z]", "[A-Z]", "[0-9]")) > 1:
            return True
    return False


def test_diferencial_marca_las_mismas_lineas_que_la_base_mas_las_formas_nuevas(tmp_path):
    rng = random.Random(25)
    piezas = ["token=", "secret: ", '"', "'", "$X", "${Y}", "a" * 11, "b" * 12, "ghp_", "AKIA" + "Z" * 12, " ", ":", "=",
              "-----BEGIN RSA PRIVATE" + " KEY-----", "password hunter22", "machine h login u password abcdef", "prosa",
              "sk-" + "q" * 20, "ñ", "api_key='"]
    total = nuevas = 0
    for i in range(25):
        f = tmp_path / f"f{i}"
        f.write_text("".join("".join(rng.choices(piezas, k=rng.randint(1, 5))) + "\n" for _ in range(30)))
        base = _base_mira(f)
        mas = {n for n, x in enumerate(f.read_text().splitlines(), 1) if _forma_nueva(x)} - set(base)
        base = sorted({*base, *mas})
        nuevas += len(mas)
        r = busca(f)
        assert r.stdout == "".join(f"   {f}:{n}\n" for n in base)
        assert r.returncode == (1 if base else 0)
        total += len(base)
    assert total > 50 and 0 < nuevas < total / 4


# ---- respalda-libretas, entero -----------------------------------------------------------------------------------------

@pytest.fixture
def banco(tmp_path):
    srv = tmp_path / "srv"
    (srv / "harness/bin").mkdir(parents=True)
    for n in ("hechos.tsv", "COLA.md", "ESTADO.md", "env"):
        (srv / "harness" / n).write_text(f"{n}\n")
    for n in ("CAMBIOS.md", "CLAUDE.md"):
        (srv / n).write_text(f"{n}\n")
    ent = srv / "entregas"
    ent.mkdir()
    (ent / "receta.md").write_text("una receta\n")
    guion = srv / "harness/bin/respalda-libretas"
    guion.write_text(RESPALDA.read_text().replace("/srv/coinanalyze", str(srv)))
    (srv / "harness/bin/busca-secretos").write_bytes(BUSCA.read_bytes())
    (srv / "harness/bin/busca-secretos").chmod(0o755)
    remoto, tmp = tmp_path / "remoto.git", tmp_path / "tmp"
    tmp.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", str(remoto)], check=True)

    def corre(**mas):
        env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TMPDIR": str(tmp), "LIBRETAS_REMOTO": str(remoto), **mas}
        r = subprocess.run(["bash", str(guion)], capture_output=True, text=True, env=env, timeout=60, errors="replace")
        assert list(tmp.iterdir()) == [], "quedo un temporal"
        return r

    def commits() -> int:
        r = subprocess.run(["git", "-C", str(remoto), "rev-list", "--count", "--all"], capture_output=True, text=True)
        return int(r.stdout or 0)

    corre.srv, corre.ent, corre.commits = srv, ent, commits
    return corre


def test_respaldo_limpio_empuja_y_calla(banco):
    r = banco()
    assert r.returncode == 0 and banco.commits() == 1, r
    r = banco()
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "") and banco.commits() == 1  # sin nada nuevo, silencio


@pytest.mark.parametrize("donde", ["entregas/fuga.md", "harness/hechos.tsv", "harness/env"])
def test_respaldo_con_secreto_se_niega_sin_repetirlo(banco, donde):
    f = banco.srv / donde
    f.write_text("limpia\n" + "x" * 5000 + " " + LINEA + "\n")
    r = banco()
    assert r.returncode == 1 and banco.commits() == 0
    assert donde.removeprefix("harness/") + ":2\n" in r.stderr and "NO se empuja" in r.stderr and "rota" in r.stderr
    sin_rastro(r.stdout + r.stderr)
    f.write_text("limpia\n")  # quitado, vuelve a empujar
    assert banco().returncode == 0 and banco.commits() == 1


@pytest.mark.parametrize("loc", [{"LANG": "C.UTF-8"}, {"LC_ALL": "C"}])
@pytest.mark.parametrize("p", ["«API_KEY={}»", "TOKEN={}…", "“PASSWORD: {}”", "«Authorization: Bearer {}»", "TOKEN: «{}»",
                               "«123456789:{}abc»"])
def test_respaldo_con_la_clave_entre_comillas_tipograficas(banco, p, loc):
    """El systemd de 143 corre en C.UTF-8, y ahi estas llegaban al remoto."""
    v = "Zq7" + "xK4w" * 7 + "9"
    (banco.ent / "fuga.md").write_text("limpia\n" + p.format(v) + "\n")
    r = banco(**loc)
    assert r.returncode == 1 and banco.commits() == 0 and "entregas/fuga.md:2\n" in r.stderr
    sin_rastro(r.stdout + r.stderr, v)


def test_respaldo_con_el_secreto_en_el_nombre(banco):
    (banco.ent / f"{PREFIJO}.md").write_text("limpio\n")
    r = banco()
    assert r.returncode == 1 and banco.commits() == 0 and "entregas/<nombre oculto" in r.stderr
    sin_rastro(r.stdout + r.stderr, PREFIJO)


@pytest.mark.skipif(os.geteuid() == 0, reason="root lo lee todo")
@pytest.mark.parametrize("nombre,oculto", [("cerrado.md", False), (f"{PREFIJO}.md", True)])
def test_el_error_de_la_copia_tampoco_lo_repite(banco, nombre, oculto):
    """tar nombra el fichero que no puede leer, y eso sale antes del candado."""
    (banco.ent / nombre).write_text(LINEA + "\n")
    (banco.ent / nombre).chmod(0)
    r = banco()
    assert r.returncode == 1 and banco.commits() == 0 and "no se pudo copiar" in r.stderr
    assert ("no se repite" in r.stderr) == oculto and (nombre in r.stderr) != oculto
    sin_rastro(r.stdout + r.stderr, PREFIJO)
    sin_rastro(r.stdout + r.stderr)


def test_hechos_que_encoge_no_deja_temporal(banco):
    assert banco().returncode == 0
    (banco.srv / "harness/hechos.tsv").write_text("h\n")
    r = banco()
    assert r.returncode == 1 and "append-only" in r.stderr and banco.commits() == 1

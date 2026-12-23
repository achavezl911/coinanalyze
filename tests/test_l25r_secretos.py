"""L25-R puntos 1 y 2: busca-secretos ve las formas corrientes de una clave y calla con sus gemelas inofensivas.

NINGUN SECRETO ESTA ESCRITO AQUI CON SU FORMA: los valores salen de un generador al correr y las lineas se arman con
{v}. Este fichero lo mira el propio buscador (test_este_fichero_sale_limpio).
"""
from __future__ import annotations

import hashlib
import itertools
import os
import random
import re
import string
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
BUSCA = RAIZ / "harness/bin/busca-secretos"
ALFA = string.ascii_letters + string.digits
rng = random.Random(2526)


def valor(n: int = 32, alfabeto: str = ALFA) -> str:
    """Al azar, con las tres clases del alfabeto y sin tramos que puedan salir por otra cosa (una ruta, un aviso)."""
    while True:
        v = "".join(rng.choices(alfabeto, k=n))
        if re.search(r"\d", v) and re.search("[a-z]", v) and (v.lower() == v or re.search("[A-Z]", v)):
            return v


SIN_LOCALE = {k: v for k, v in os.environ.items() if k not in ("LANG", "LANGUAGE") and not k.startswith("LC_")}
LOCALES = {"C": {"LC_ALL": "C"}, "C.UTF-8": {"LANG": "C.UTF-8"}}  # el segundo es el del systemd de 143


def busca(*rutas, tmp: Path | None = None) -> subprocess.CompletedProcess:
    """En los dos locales, que tienen que decir lo mismo: con uno solo, una clave ante una comilla de cierre se perdia."""
    rs = {}
    for k, loc in LOCALES.items():
        env = {**SIN_LOCALE, **loc, **({"TMPDIR": str(tmp)} if tmp else {})}
        rs[k] = subprocess.run(["bash", str(BUSCA), *map(str, rutas)], capture_output=True, text=True, timeout=120, env=env,
                               errors="replace")
    c, u = rs["C"], rs["C.UTF-8"]
    solo = sorted(set(c.stdout.splitlines()) ^ set(u.stdout.splitlines()))
    assert solo == [] and (c.returncode, c.stdout, c.stderr) == (u.returncode, u.stdout, u.stderr), "depende del locale"
    return u


def test_el_locale_de_143_existe_aqui():
    """Si no existiera, bash seguiria en C y las pruebas de abajo mirarian dos veces lo mismo."""
    for k, n in (("C", "2"), ("C.UTF-8", "1")):
        r = subprocess.run(["bash", "-c", 'x=$1; echo "${#x}"', "x", "ñ"], capture_output=True, text=True,
                           env={**SIN_LOCALE, **LOCALES[k]})
        assert (r.stdout.strip(), r.stderr) == (n, "")


def sin_rastro(texto: str, v: str) -> None:
    for i in range(max(1, len(v) - 7)):
        assert v[i:i + 8] not in texto


def una(tmp_path: Path, linea: str) -> bool:
    """¿Marca esta linea, sola en un fichero? Y si la marca, dice cual es y nada mas."""
    f = tmp_path / "una.txt"
    f.write_text("antes\n" + linea + "\ndespues\n")
    r = busca(f)
    assert (r.returncode, r.stdout) in ((0, ""), (1, f"   {f}:2\n")), (r.returncode, len(r.stdout))
    return r.returncode == 1


# ---- cada forma: en mayusculas y minusculas, con y sin comillas, al principio y en medio, en cuatro tipos de fichero ----
NOMBRES = ("api_key", "api-key", "apikey", "token", "secret", "password", "passwd", "credential", "bybit_api_secret",
           "x-api-key")
AUT = "authori" + "zation"
FORMAS = {  # nombre de la forma -> plantilla(nombre de credencial, comilla); {v} es el valor
    "asignacion": lambda n, q: f"{n}={q}{{v}}{q}",
    "asignacion con espacios": lambda n, q: f"{n} = {q}{{v}}{q}",
    "yaml": lambda n, q: f"{n}: {q}{{v}}{q}",
    "json": lambda n, q: f'"{n}": "{{v}}"',
    "json escapado": lambda n, q: f'\\"{n}\\":\\"{{v}}\\"',
    "comilla simple": lambda n, q: f"'{n}': '{{v}}'",
}
OTRAS = {  # estas no llevan nombre de credencial
    "bearer": lambda q: f"{q}{AUT}: Bearer {{v}}{q}",
    "bearer json": lambda q: f'"{AUT}": "Bearer {{v}}"',
    "bearer python": lambda q: f'add_header("{AUT}", "Bearer {{v}}")',
    "basic": lambda q: f"{q}{AUT}: Basic {{v}}=={q}",
    "url": lambda q: f"{q}postgresql://usuario:{{v}}@maquina:5432/base{q}",
    "url sin usuario": lambda q: f"{q}redis://:{{v}}@maquina{q}",
    "bot": lambda q: f"{q}{{id}}:{{v35}}{q}",
    "bot en url": lambda q: f"{q}https://api.invalid/bot{{id}}:{{v35}}/envia{q}",
    "llave del modelo": lambda q: f"{q}sk-ant-{{v}}{q}",
}
EN = {"yaml": ("clave: uno\n", "# nota "), "json": ('{"uno": 1}\n', '{"uno": 1, '), "sh": ("set -eu\n", "export "),
      "md": ("# Receta\n", "- escribe `")}


def plantadas():
    """(titulo, linea, valor) de toda la combinatoria."""
    def rellena(p):
        v, v35 = valor(), valor(35, ALFA + "_-")
        s = p.replace("{v35}", v35).replace("{v}", v).replace("{id}", str(rng.randint(10**7, 10**10 - 1)))
        return s, v35 if "{v35}" in p else v

    for (t, f), n, q, caja in itertools.product(FORMAS.items(), NOMBRES, ("", '"', "'"), (str.lower, str.upper, str.title)):
        yield f"{t} {caja(n)} {q}", *rellena(f(caja(n), q))
    for (t, f), q, caja in itertools.product(OTRAS.items(), ("", '"', "'"), (str.lower, str.upper, str.title)):
        yield f"{t} {q} {caja.__name__}", *rellena(f(q).replace(AUT, caja(AUT)))


def test_cada_forma_en_cada_tipo_de_fichero(tmp_path):
    arbol, tmp = tmp_path / "a", tmp_path / "tmp"
    arbol.mkdir()
    tmp.mkdir()
    espera, valores = {}, []
    lista = [(p, ext, medio) for p in plantadas() for ext in EN for medio in (False, True)]
    # Un fichero por linea seria un minuto de procesos: cada fichero lleva 40, y se exigen exactamente esas lineas.
    por_ext: dict = {}
    for (titulo, linea, v), ext, medio in lista:
        por_ext.setdefault(ext, []).append((titulo, (EN[ext][1] if medio else "") + linea, v))
    for ext, ls in por_ext.items():
        for i in range(0, len(ls), 40):
            f = arbol / f"f{i}.{ext}"
            f.write_text(EN[ext][0] + "".join(f"{x[1]}\nlimpia\n" for x in ls[i:i + 40]))
            for j, (titulo, _, v) in enumerate(ls[i:i + 40]):
                espera[f"   {f}:{2 * j + 2}"] = titulo
                valores.append(v)
    r = busca(arbol, tmp=tmp)
    dichas = set(r.stdout.splitlines())
    assert r.returncode == 1
    assert sorted({espera[x] for x in espera.keys() - dichas}) == [] and dichas - espera.keys() == set()
    assert len(espera) == (6 * 10 * 9 + 9 * 9) * 8 and len(dichas) == len(espera)
    trozos = {v[i:i + 8] for v in valores for i in range(len(v) - 7)}
    texto = r.stdout + r.stderr
    assert not trozos & {texto[i:i + 8] for i in range(len(texto) - 7)}, "la salida lleva un trozo de un valor"
    assert list(tmp.iterdir()) == []


def test_no_escribe_temporales(tmp_path):
    """Con un TMPDIR donde no se puede escribir sale lo mismo: no hay ningun fichero intermedio donde quede el valor."""
    v = valor()
    (tmp_path / "x").write_text(f"API_KEY={v}\n")
    r = busca(tmp_path / "x", tmp=Path("/no/existe"))
    assert (r.returncode, r.stdout) == (1, f"   {tmp_path}/x:1\n") and "/no/existe" not in r.stderr
    sin_rastro(r.stdout + r.stderr, v)


# ---- signos de mas de un byte pegados al valor o al nombre ----
SIGNOS = ("«", "»", "“", "”", "‘", "’", "…", "—", "–", "á", "Ñ", "€", "→", "🔑", "\u00a0", "\u2003", "\u200b", "\ufeff")


def con_signos():
    """(titulo, linea con {v}, {v35} o {id}) de cada forma con cada signo detras, delante, o abrazando valor y nombre."""
    formas = {t: f("API_KEY", "") for t, f in FORMAS.items()} | {t: f("") for t, f in OTRAS.items()}
    for (t, p), s in itertools.product(formas.items(), SIGNOS):
        v = "{v35}" if "{v35}" in p else "{v}"
        yield f"{t}: linea entre {s!a}", f"{s}{p}{s}"
        if "url" not in t:
            yield f"{t}: {s!a} tras el valor", p.replace(v, v + s)
        if v == "{v}" and "url" not in t and t != "llave del modelo":
            yield f"{t}: {s!a} ante el valor", p.replace(v, s + v)
            yield f"{t}: valor entre {s!a}", p.replace(v, s + v + s)
    for s in SIGNOS:
        yield f"nombre entre {s!a}", f"{s}TOKEN{s}: {s}{{v}}{s}"
        yield f"nombre y espacio {s!a}", f"TOKEN{s} ={s} {{v}}"
        yield f"cabecera {s!a}", f"{AUT}:{s}Bearer{s}{{v}}{s}"
        yield f"dentro de la contrasena de una URL {s!a}", f"://uno:{{v}}{s}{{v}}@maquina"


def test_cada_forma_con_un_signo_de_varios_bytes_al_lado(tmp_path):
    f, espera, valores = tmp_path / "x.md", {}, []
    with f.open("w") as h:
        for i, (titulo, p) in enumerate(con_signos()):
            v, v35 = valor(), valor(35, ALFA + "_-")
            h.write(p.replace("{v35}", v35).replace("{v}", v).replace("{id}", "9" * 9) + "\nlimpia\n")
            espera[f"   {f}:{2 * i + 1}"] = titulo
            valores.append(v35 if "{v35}" in p else v)
    r = busca(f)
    dichas = set(r.stdout.splitlines())
    assert [t for k, t in espera.items() if k not in dichas] == [] and dichas - espera.keys() == set()
    assert len(espera) > 800
    for v in valores:
        sin_rastro(r.stdout + r.stderr, v)


@pytest.mark.parametrize("linea", ["API_KEY={v}\xbb", "\xabAPI_KEY={v}\xbb", "API_KEY=\xab{v}\xbb", "token={v}\xbb",
                                   AUT + ": Bearer {v}\xbb", "ma\xf1ana {p}", "\xab{p}\xbb", "a\xf1o {pem}",
                                   "password cla\xf1ve1", "://uno:{n}@m"])
def test_en_latin_1(tmp_path, linea):
    """Un byte que no es UTF-8 no casa con nada en C.UTF-8, y grep -I ni siquiera ensena esa linea."""
    v = valor()
    f = tmp_path / "x"
    f.write_bytes(("uno\n" + linea.format(v=v, n="cla\xf1ve1", p="gh" + "p_" + v, pem="-----BEGIN PRIVATE" + " KEY-----")).encode("latin-1"))
    r = busca(f)
    assert (r.returncode, r.stdout) == (1, f"   {f}:2\n")
    sin_rastro(r.stdout + r.stderr, v)


def test_bordes_con_signos_de_varios_bytes(tmp_path):
    """El signo no cuenta para el largo, y los limites de netrc y de la URL son de caracteres: en C no pasan a bytes."""
    for p in ("API_KEY=«{v}»", "TOKEN: “{v}”", AUT + ": Bearer {v}…"):
        assert not una(tmp_path, p.replace("{v}", valor(11)))
        assert una(tmp_path, p.replace("{v}", valor(12)))
        assert not una(tmp_path, p.replace("{v}", "Q" * 12))
    for largo, sale in ((34, False), (35, True), (36, False)):
        assert una(tmp_path, "«" + "9" * 9 + ":" + valor(largo) + "»") is sale
    for cinco in ("según", "ñññññ", "€€€€€", "🔑🔑🔑🔑🔑"):
        assert not una(tmp_path, f"password {cinco}") and una(tmp_path, f"password {cinco}s")
        assert not una(tmp_path, f"password {cinco} el entorno")
    for cinco in ("se1ñ2", "ñññA1"):
        assert not una(tmp_path, f"://uno:{cinco}@m") and una(tmp_path, f"://uno:{cinco}3@m")
    for s in ("\u1680", "\u2000", "\u2006", "\u2008", "\u200a", "\u2028", "\u205f", "\u3000"):  # en UTF-8 ya eran espacios
        for p in ("token{s}={s}{q}", "{s}password{s}{q}", "machine h password{s}{q}"):
            assert una(tmp_path, p.format(s=s, q="q" * 12))
        assert not una(tmp_path, f"token:{s}" + "q" * 11) and not una(tmp_path, f"password{s}cinco")
        assert not una(tmp_path, "token=" + "q" * 12 + f" X={s}$Y")  # el filtro de referencias, por linea, como siempre
    v = valor(12)
    assert una(tmp_path, f"API_KEY={v}ñ") and not una(tmp_path, f"API_KEY={v[:11]}ñ{v[:11]}")  # declarado en la cabecera


# ---- entre corchetes, en negrita y entre acentos graves ----
@pytest.mark.parametrize("p", ["[API_KEY={v}]", "[Token: {v}]", "[API_KEY={v}==]", '["TOKEN", API_KEY={v}]', "[{id}:{v35}]",
                               "[" + AUT + ": Bearer {v}]", "[[API_KEY={v}]](x)", "«[API_KEY={v}]»", "**Token:** {v}",
                               "**Token**: {v}", "- **API_KEY** = {v}", "*token:* {v}", "***Token:*** {v}", "**Token: {v}**",
                               "**Token:** **{v}**", "**Token:** «{v}»", '**Token:** "{v}"', "**" + AUT + ":** Bearer {v}",
                               "`API_KEY={v}`", "`[API_KEY={v}]`"])
def test_entre_corchetes_y_en_negrita(tmp_path, p):
    def con(n):
        return p.replace("{v35}", valor(35)).replace("{v}", valor(n)).replace("{id}", "9" * 9)
    assert una(tmp_path, con(12)) and una(tmp_path, con(32))
    if "{v35}" not in p:
        assert not una(tmp_path, con(11)) and not una(tmp_path, p.replace("{v}", "Q" * 32))


def test_el_valor_entre_acentos_graves_se_queda_fuera(tmp_path):
    """Da un aviso falso en `entregas/`: el nombre de una prueba detras de «token:». La cabecera del buscador lo dice."""
    for p in ("TOKEN: `{v}`", "**Token:** `{v}`", "el juicio sin token: `test_sin_base_v2_sigue_igual`"):
        assert not una(tmp_path, p.replace("{v}", valor()))


# ---- las gemelas inofensivas ----
def gemelas() -> list[str]:
    sha = hashlib.sha256(b"x").hexdigest()
    vs = ["$VAR", "${VAR}", "$(cmd --con argumento1234)", "<tu-clave-de-32-letras>", "xxxx", "x" * 32, "X" * 32, "***",
          "${VAR:?falta}", "`cmd`", "", "...", "{token}", "{self.API_KEY_1234567}"]
    ls = []
    for n, q, v in itertools.product(("API_KEY", "api_key", "Token", "PG_PASSWORD"), ("", '"'), vs):
        if n == "api_key" and v == "x" * 32:
            continue  # en minusculas y con 12 o mas ya la marcaba la base: no se toca
        if n == "api_key" and v == "X" * 32:
            continue
        ls += [f"{n}={q}{v}{q}", f"{n}: {q}{v}{q}", f'"{n}": "{v}"', f"export {n}={q}{v}{q} # nota"]
    for v in ("$TOKEN", "${TOKEN}", "$(cmd)", "<token>", "xxxx", "x" * 32, "{token}"):
        ls += [f"{AUT.title()}: Bearer {v}", f'curl -H "{AUT.title()}: Bearer {v}" https://m/x', f'"{AUT.title()}": "Bearer {v}"']
    ls += [f"sha256 {sha}", f"{sha}  fichero.md", f"TOKEN_SHA256={sha}", f"1766371234:{hashlib.sha1(b'x').hexdigest()}",
           f"1766371234:{sha}", f"12345678:{hashlib.md5(b'x').hexdigest()}"]
    ls += ["https://maquina/ruta", "https://maquina:8443/a@b", "postgresql://usuario@maquina/base",
           "postgresql://usuario:$CLAVE@maquina/base", "postgresql://usuario:${CLAVE}@maquina/base",
           "postgresql://usuario:<clave>@maquina/base", "postgresql://user:password@host",
           'f"postgresql://{self.PG_USER}:{self.PG_PASSWORD}@{h}"', '{"u":"https://maquina","m":"Uno234@correo.invalid"}',
           "postgresql:///base?host=/var/run/postgresql"]
    ls += ['headers={"CG-API-KEY": settings.COINGLASS_API_KEY}', "API_KEY='API_KEY_COINALYZE'",
           "API_KEY=replace_with_coinalyze_api_key", "Token: identificador", '"input_tokens": nuevo.get("input_tokens2")',
           '"max_tokens": 123456789012345', "PG_PASSWORD= API_INTERNAL_TOKEN=k102p22", "TOKEN = genera_token_v2(32)",
           "local cabecera=${API_INTERNAL_TOKEN:+X-Internal-Token: $API_INTERNAL_TOKEN}",
           "TOKEN=prefijo-largo-2-${N}", "TOKEN=prefijo-largo-2-$N", 'f"TOKEN=prefijo_largo_2_{n}"', "TOKEN = tabla_de_v2[0]",
           "TOKEN_FILE=/run/coinalyze1/token", "API_KEY_FILE=~/.claves/bybit1", 'API_KEY = os.environ["API_KEY_2"]',
           "la prosa habla de PASSWORD, API_KEY y Authorization: Bearer sin dar ninguno"]
    ls += ["[API_KEY=$CLAVE1234567890]", "[TOKEN=${CLAVE1234567890}]", "[API_KEY=API_KEY_COINALYZE]", "[token: identifica]",
           "x[TOKEN: tabla_de_v2[0]]", "**Token:** identificador de la fila", "**Token:** $CLAVE1234567890", "**Token:**",
           "**API_KEY:** <la-tuya-de-32-letras>", "**Token:** **sin** identificador1234", "TOKEN=" + "*" * 32,
           "**API_KEY_FILE:** /run/coinalyze1/token", f"{AUT}: BasicAuthMiddleware2", "[Token](https://maquina/ruta12345)"]
    ls += ["«API_KEY=$CLAVE1234567890»", "API_KEY=«${CLAVE1234567890}»", "TOKEN: «$(cmd --con argumento1234)»", "API_KEY=…",
           "«TOKEN»: «identificador»", "API_KEY=Ab3…", "TOKEN — identificador1234", "TOKEN: — sin valor", "API_KEY=«<la-tuya-de-32-letras>»",
           "Authorization: «Bearer $TOKEN1234567890»", "TOKEN: «replace_with_long_token»", "TOKEN_FILE=«/run/coinalyze1/token»",
           "«postgresql://uno:$CLAVE@maquina/base»", "TOKEN: «tabla_de_v2[0]»", "sesión: «Identificador1234567»"]
    return ls


def test_las_gemelas_no_disparan(tmp_path):
    ls = gemelas()
    f = tmp_path / "gemelas.txt"
    f.write_text("".join(x + "\n" for x in ls))
    r = busca(f)
    assert [ls[int(x.rsplit(":", 1)[1]) - 1] for x in r.stdout.splitlines()] == [] and r.returncode == 0


def test_una_referencia_al_lado_no_salva_al_valor_escrito(tmp_path):
    """El filtro de referencias de la base es por linea; el de las formas nuevas, por valor."""
    v = valor()
    for linea in (f'curl -H "{AUT}: Bearer {v}" "${{URL}}/x"', f"$ export API_KEY={v}", f'URL="$BASE" TOKEN={v} cmd',
                  f"PASSWORD='replace_with_long_password' TOKEN={v}"):
        assert una(tmp_path, linea), linea.replace(v, "<v>")


# ---- bordes, uno a cada lado ----
@pytest.mark.parametrize("linea,minimo", [("API_KEY={v}", 12), ('"token": "{v}"', 12), (AUT + ": Bearer {v}", 12),
                                          ("postgresql://u:{v}@m", 6)])
def test_borde_de_largo(tmp_path, linea, minimo):
    assert not una(tmp_path, linea.replace("{v}", valor(minimo - 1)))
    assert una(tmp_path, linea.replace("{v}", valor(minimo)))


@pytest.mark.parametrize("cifras,largo,sale", [(7, 35, False), (8, 35, True), (10, 35, True), (9, 34, False), (9, 36, False)])
def test_borde_de_la_llave_del_bot(tmp_path, cifras, largo, sale):
    assert una(tmp_path, "9" * cifras + ":" + valor(largo)) is sale


def test_clases_del_valor(tmp_path):
    """Una sola clase es una palabra, un hueco o una cuenta; dos ya no. En minusculas la base marca igual que siempre."""
    for v, sale in (("q" * 12, False), ("Q" * 12, False), ("7" * 12, False), ("q" * 11 + "Q", True), ("q" * 11 + "7", True),
                    ("Q" * 11 + "7", True)):
        assert una(tmp_path, f"API_KEY={v}") is sale, v
        assert una(tmp_path, f"api_key={v}") is True


# ---- repetido, varias en una linea, ausente, bytes raros ----
def test_repetido_una_linea_sale_una_vez_y_en_orden(tmp_path):
    v, w = valor(), valor()
    f = tmp_path / "x"
    f.write_text(f"token={w}\nlimpia\nAPI_KEY={v} token={v} TOKEN={w}\nlimpia\n" + "limpia\n" * 8 + f"TOKEN={w}\ntoken={v}\n")
    r = busca(f)
    assert r.stdout == "".join(f"   {f}:{n}\n" for n in (1, 3, 13, 14))
    sin_rastro(r.stdout + r.stderr, v)
    sin_rastro(r.stdout + r.stderr, w)


def test_vacio_binario_sin_salto_final_y_linea_larga(tmp_path):
    v = valor()
    (tmp_path / "vacio").write_text("")
    (tmp_path / "bin").write_bytes(b"\0API_KEY=" + v.encode() + b"\n")
    assert busca(tmp_path).returncode == 0
    (tmp_path / "corto").write_text(f"API_KEY={v}")
    (tmp_path / "crlf").write_bytes(f"uno\r\nAPI_KEY={v}\r\n".encode())
    (tmp_path / "larga").write_text("x" * 300_000 + f' "token":"{v}" ' + "y" * 300_000 + "\n")
    (tmp_path / "enorme").write_text("TOKEN=" + valor(400_000) + "\n")
    r = busca(tmp_path)
    assert sorted(r.stdout.splitlines()) == [f"   {tmp_path}/{n}" for n in ("corto:1", "crlf:2", "enorme:1", "larga:1")]
    assert len(r.stderr) < 200
    sin_rastro(r.stdout + r.stderr, v)


def test_clave_privada_en_una_linea_ya_se_veia(tmp_path):
    v = valor(64)
    assert una(tmp_path, '"private_key": "-----BEGIN PRIVATE' + f" KEY-----\\n{v}\\n-----END PRIVATE" + ' KEY-----\\n"')


@pytest.mark.parametrize("nombre", ["API_KEY={v}.txt", "«API_KEY={v}»", "TOKEN=“{v}”…", '"TOKEN": "{v}"', "{id}:{v35}", "sk-ant-{v}"])
def test_en_el_nombre_del_fichero(tmp_path, nombre):
    v, v35 = valor(), valor(35)
    n = nombre.replace("{v35}", v35).replace("{v}", v).replace("{id}", "9" * 9)
    (tmp_path / n).write_text("limpio\n")
    r = busca(tmp_path)
    assert r.returncode == 1 and f"{tmp_path}/<nombre oculto" in r.stdout
    sin_rastro(r.stdout + r.stderr, v)
    sin_rastro(r.stdout + r.stderr, v35)


def test_el_final_del_recorrido_no_depende_del_estado_de_un_hijo(tmp_path):
    """`wait $!` tras una sustitucion de proceso perdia el estado 1 de cada 1.000 veces, con la maquina cargada (bash 5.2), y daba
    por cortado un recorrido entero: una alarma falsa tumbo la CI del tren 11."""
    assert "wait $!" not in "\n".join(x for x in BUSCA.read_text(encoding="utf-8").splitlines() if not x.lstrip().startswith("#"))
    (tmp_path / "vacia").mkdir()
    assert (r := busca(tmp_path)).returncode == 0 and r.stderr == ""  # sin un solo fichero tambien llega al final


# ---- el repositorio ----
def test_este_fichero_y_los_que_toca_el_punto_salen_limpios():
    r = busca(__file__, BUSCA, RAIZ / "harness/checks/respalda-libretas-control.bash", RAIZ / "tests/test_l25_secretos.py",
              RAIZ / "tests/test_l25r_lista_140.py", RAIZ / ".env.example", RAIZ / "tools", RAIZ / "deploy")
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")

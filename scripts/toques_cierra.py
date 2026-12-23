"""EL CIERRE de la tabla de objetivo antes que stop: una orden que la rehace, pone su huella, la sella y lo comprueba todo.

    <python con duckdb, numpy y pandas> scripts/toques_cierra.py --pesos <sha256 de config/volatilidad/har-1.json>

Se corre a mano en el servidor de investigacion, con la cinta definitiva y los pesos nuevos ya puestos, antes del 2027-01-01: es
la ultima vez que se puede, porque desde ese dia hay datos que se podrian mirar. En orden:

  1. rehace config/volatilidad/toques-3.json desde la cinta, con la lista de los ficheros que ha leido
  2. escribe su sha256 en app/toques.py (SHA256): cualquier otra tabla sera «sin dato»
  3. sella investigacion/2027-toques/sello.json (scripts/toques_nota.py --sella)
  4. comprueba que el sello es el de este arbol y que los pesos sellados son los que se dijeron en --pesos
  5. la rehace otra vez y la compara byte a byte (scripts/toques_tabla.py --comprueba)
  6. dice todas las huellas, y lo que queda por confirmar en git: aqui no se confirma ni se sube nada

SE NIEGA, sin tocar nada, si ya es 2027, si los pesos no son los dichos o no se pueden usar, si el arbol tiene algun cambio que
no sea lo que deja esta misma orden, o si la cinta no es la sellada, aunque solo cambie un byte de un fichero: cerrar con otra es
sellar otra tabla, y se pide con --cinta-nueva. Y sin poner la tabla, si la cinta cambia mientras se lee.

PARADA A MEDIAS: se vuelve a correr. Cada fichero se cambia entero o no se cambia, y los cuatro se rehacen desde el principio,
asi que el final es el mismo, byte a byte. Entre tanto la tabla y su huella pueden no casar, y entonces app/toques.py da
«sin dato»: nunca una cifra de otra tabla.

Devuelve 0 si todo casa, 2 si se niega y 1 si algo ha salido mal a medio camino.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import toques_nota as N  # noqa: E402

G, T, RAIZ = N.G, N.T, N.G.RAIZ
PESOS = f"config/volatilidad/{N.SIGMA_SERVIDA}.json"
TABLA, LECTOR = f"config/volatilidad/{T.VERSION}.json", "app/toques.py"
SELLO, FICHEROS = "investigacion/2027-toques/sello.json", "investigacion/2027-toques/ficheros-cinta.tsv"
PROPIOS = (TABLA, LECTOR, SELLO, FICHEROS)
LINEA = re.compile(r'^SHA256 = "([0-9a-f]{64})"', re.M)
ULTIMO = N.DESDE                                 # a esta hora ya no: el ultimo instante que vale es 2026-12-31 23:59:59,999999Z


class SeNiega(Exception):
    pass


def huella(ruta: str) -> str:
    return hashlib.sha256((RAIZ / ruta).read_bytes()).hexdigest()


def cambios_ajenos() -> list[str]:
    """Lo que `git status` ve cambiado y no lo deja esta orden. En app/toques.py solo es suya la linea de la huella."""
    sale = subprocess.run(["git", "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all"], cwd=RAIZ, capture_output=True, text=True, check=True).stdout
    rutas = [x[3:] for x in sale.split("\0") if x]
    ajenos = [x for x in rutas if x.removesuffix(G.A_MEDIAS) not in PROPIOS]
    if LECTOR in rutas:
        antes = subprocess.run(["git", "show", f"HEAD:{LECTOR}"], cwd=RAIZ, capture_output=True, text=True, check=True).stdout
        ahora = (RAIZ / LECTOR).read_text(encoding="utf-8")
        if LINEA.sub("", antes, count=1) != LINEA.sub("", ahora, count=1):
            ajenos.append(f"{LECTOR} (algo mas que su huella)")
    return ajenos


def cinta_sellada() -> str:
    """El sha256 de la lista de ficheros de la cinta que dice el sello guardado."""
    try:
        return json.loads((RAIZ / SELLO).read_text(encoding="utf-8"))["cinta_de_la_tabla"]["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return "no se puede leer"


def comprueba_antes(pesos: str, ahora: datetime, cinta: Path, nueva: bool) -> str:
    """Lanza SeNiega si no se puede cerrar. Devuelve el sha256 de la lista de ficheros de la cinta con la que se va a cerrar."""
    if ahora >= ULTIMO:
        raise SeNiega(f"desde el {ULTIMO:%Y-%m-%d} hay datos que se podrían mirar: ya no se rehace ni se sella")
    es = huella(PESOS) if (RAIZ / PESOS).exists() else "no está"
    if es != pesos.lower():
        raise SeNiega(f"los pesos de {PESOS} no son los dichos: {es}, y --pesos dice {pesos}")
    V, sigma = N.volatilidad_servida()
    if V is None:
        raise SeNiega(sigma["motivo"])
    if ajenos := cambios_ajenos():
        raise SeNiega(f"el árbol tiene cambios sin confirmar que no son de esta orden: {', '.join(ajenos[:5])}")
    lista, sellada = hashlib.sha256(G.ficheros(cinta).encode()).hexdigest(), cinta_sellada()
    if lista != sellada and not nueva:
        raise SeNiega(f"la cinta de {cinta} no es la sellada (la lista de sus ficheros es {lista} y la del sello, {sellada}); para cerrar con otra, --cinta-nueva")
    return lista


def corre(paso: str, programa: str, *que: str, se_niega: str = "") -> None:
    """Cada paso en su proceso: lee los ficheros como han quedado, no como estaban al empezar. `se_niega`: lo que significa un 2."""
    print(f"-- {paso}", flush=True)
    r = subprocess.run([sys.executable, str(RAIZ / "scripts" / programa), *que], cwd=RAIZ)
    if r.returncode == 2 and se_niega:
        raise SeNiega(se_niega)
    if r.returncode:
        raise RuntimeError(f"{paso}: {programa} ha devuelto {r.returncode}")


def pon_huella() -> str:
    lector = RAIZ / LECTOR
    texto, es = lector.read_text(encoding="utf-8"), huella(TABLA)
    if len(LINEA.findall(texto)) != 1:
        raise RuntimeError(f"{LECTOR} no tiene su línea SHA256")
    G.escribe_fichero(lector, LINEA.sub(f'SHA256 = "{es}"', texto, count=1))
    return es


def comprueba_sellado(pesos: str) -> dict:
    """El sello guardado, leido de nuevo, contra los ficheros tal y como estan ahora."""
    s = json.loads((RAIZ / SELLO).read_text(encoding="utf-8"))
    for que, sellado, es in (("los pesos", s["sigma"]["coeficientes_sha256"], huella(PESOS)), ("los pesos dichos", s["sigma"]["coeficientes_sha256"], pesos.lower()),
                             ("la tabla", s["tabla"]["sha256"], huella(TABLA)), ("la lista de ficheros de la cinta", s["cinta_de_la_tabla"]["sha256"], huella(FICHEROS))):
        if sellado != es:
            raise RuntimeError(f"el sello no casa con {que}: {sellado} y {es}")
    return s


def main(argv: list[str] | None = None, ahora: datetime | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--pesos", required=True, metavar="SHA256", help=f"el de los pesos que hay que sellar ({PESOS})")
    p.add_argument("--cinta", type=Path, default=G.CINTA)
    p.add_argument("--cinta-nueva", action="store_true", help="cierra aunque la cinta no sea la sellada: saldra otra tabla y otro sello")
    a = p.parse_args(argv)
    try:
        cinta = comprueba_antes(a.pesos, ahora or datetime.now(UTC), a.cinta, a.cinta_nueva)
        for x in PROPIOS:                                                # lo que dejara a medio escribir una vuelta parada
            (RAIZ / (x + G.A_MEDIAS)).unlink(missing_ok=True)
        corre("1. la tabla", "toques_tabla.py", "--cinta", str(a.cinta), "--salida", str(RAIZ / TABLA), "--ficheros", str(RAIZ / FICHEROS),
              se_niega="la cinta ha cambiado mientras se leía, y no se pone ninguna tabla")
        if huella(FICHEROS) != cinta:                                    # cambio entre la comprobacion y la lectura: no se sella
            raise RuntimeError("la cinta que se ha leído no es la que se comprobó")
        print(f"-- 2. la huella en {LECTOR}: {pon_huella()}", flush=True)
        corre("3. el sello", "toques_nota.py", "--sella")
        corre("4. el sello contra este árbol", "toques_nota.py", "--comprueba-sello")
        s = comprueba_sellado(a.pesos)
        corre("5. rehecha otra vez", "toques_tabla.py", "--cinta", str(a.cinta), "--comprueba")
        comprueba_sellado(a.pesos)
    except SeNiega as e:
        print(f"SE NIEGA: {e}")
        return 2
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print(f"NO HA ACABADO: {e}. Se puede volver a correr")
        return 1
    print("-- 6. las huellas (sha256)")
    for que, es in ((TABLA, s["tabla"]["sha256"]), (f"{FICHEROS}, {s['cinta_de_la_tabla']['n']} ficheros", s["cinta_de_la_tabla"]["sha256"]),
                    *((f"cinta de {m}, los precios leídos", x) for m, x in json.loads((RAIZ / TABLA).read_text(encoding="utf-8"))["fuente"]["huellas"].items()),
                    (f"{PESOS}, días cortos {s['sigma']['dia_corto']}", s["sigma"]["coeficientes_sha256"]), *s["codigo"].items(),
                    ("la regla de la nota", s["regla_sha256"]), (SELLO, huella(SELLO)), (LECTOR, huella(LECTOR))):
        print(f"{es}  {que}")
    r = subprocess.run([sys.executable, str(RAIZ / "scripts" / "volatilidad_congela.py"), "--comprueba", "--cinta", str(a.cinta)], cwd=RAIZ, capture_output=True, text=True)
    print("los pesos salen de esta misma cinta" if r.returncode == 0 else
          f"AVISO: rehechos con esta cinta, los pesos no son estos ({(r.stdout + r.stderr).strip().splitlines()[-1:]}). Si tenían que salir de ella, no se sube")
    print(f"TODO CASA. Falta confirmarlo y subirlo antes del {ULTIMO:%Y-%m-%d}: git add {' '.join(PROPIOS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

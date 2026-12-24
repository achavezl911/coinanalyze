"""CER-2 · lo que faltaba en el respaldo para rehacer la maquina, el techo de las copias para deshacer, que la prueba de
restaurar (K01b) lo exige, y a que hora puede sonar el aviso de la copia de fuera.

La falta que escaparia: un respaldo que restaura la base y deja a quien lo usa sin pg_hba.conf, sin sudoers y sin saber que
las claves del bot no estan."""

from __future__ import annotations

import os
import re
import subprocess
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.bot import vigia
from tests import copia_banco as cb

K01B = cb.RAIZ / "harness/checks/K01b-respaldo-cifrado.sh"
PIEZAS = ("etc/postgresql", "etc/sudoers.d", "etc/systemd/system/postgresql@17-main.service.d", "etc/systemd/system/nginx.service.d",
          "var/lib/coinalyze")


@pytest.fixture
def banco(tmp_path: Path) -> cb.Banco:
    b = cb.Banco(tmp_path)
    cb.puebla(b.raiz)
    return b


def _abre(b: cb.Banco, techo: int | None = None) -> tuple[Path, str]:
    """Corre el guion entero y lo abre con openssl y tar, manifiesto comprobado. -> (carpeta, lo que dijo por stderr)."""
    if techo is not None:
        t = b.guion.read_text()
        assert t.count("TECHO_DESHACER=$((1024 * 1024 * 1024))") == 1
        b.guion.write_text(t.replace("TECHO_DESHACER=$((1024 * 1024 * 1024))", f"TECHO_DESHACER={techo}"))
    r = b.corre()
    assert r.returncode == 0, r.stderr
    d = b.d / "abierto"
    b.abre(b.respaldos()[-1], d)
    return d, r.stderr


def _piezas(d: Path) -> dict[str, tuple[str, int]]:
    return {r: (e, int(n)) for r, e, n in (x.split("\t") for x in (d / "metadata/piezas.txt").read_text().splitlines())}


def test_van_las_piezas_y_lo_del_bot_no_y_lo_dice(banco):
    d, _ = _abre(banco)
    for p in PIEZAS:
        assert [x for x in (d / "rootfs" / p).rglob("*") if x.is_file()], p
    assert {k: v[0] for k, v in _piezas(d).items()} == {f"/{p}": "va" for p in PIEZAS}
    assert (d / "rootfs/etc/sudoers.d/coinalyze").stat().st_mode & 0o777 == 0o440
    dentro = [x for x in d.rglob("*") if x.is_file()]
    assert not [x for x in dentro if "coinalyze-bot" in str(x.relative_to(d)) or b"-DEL-BOT" in x.read_bytes()]
    dice = (d / "RESTORE.txt").read_text()
    assert "NO VAN DENTRO, a proposito: /etc/coinalyze-bot y /var/lib/coinalyze-bot" in dice
    guia = (cb.RAIZ / "docs/OPERATIONS.md").read_text()
    assert "**No van dentro, a propósito:** `/etc/coinalyze-bot` y `/var/lib/coinalyze-bot`" in guia


def test_una_pieza_que_no_esta_no_tumba_el_respaldo_y_se_dice(banco):
    for ruta in ("etc/sudoers.d/coinalyze", "var/lib/coinalyze/deployment.json", "var/lib/coinalyze/repone-cinta/L1/minutos.tsv"):
        (banco.raiz / ruta).unlink()
    for ruta in ("etc/sudoers.d", "var/lib/coinalyze/repone-cinta/L1", "var/lib/coinalyze/repone-cinta", "var/lib/coinalyze"):
        (banco.raiz / ruta).rmdir()
    d, err = _abre(banco)
    p = _piezas(d)
    assert p["/etc/sudoers.d"] == p["/var/lib/coinalyze"] == ("fuera: no esta en esta maquina", 0)
    assert "'/etc/sudoers.d' fuera: no esta en esta maquina" in err


def _lotes(b: cb.Banco) -> None:
    """Sueltos 3 bytes; lotes de 100 bytes con L3 el mas nuevo, y uno de cintas y otro de velas."""
    base = b.raiz / "var/lib/coinalyze"
    (base / "repone-cinta/L1/minutos.tsv").unlink()
    (base / "repone-cinta/L1").rmdir()
    for i, ruta in enumerate(("repone-cinta/L1", "repone-velas/L2", "repone-cinta/L3")):
        (base / ruta).mkdir(parents=True)
        (base / ruta / "x").write_bytes(b"a" * 60)
        (base / ruta / "y").write_bytes(b"b" * 40)
        for f in "xy":
            os.utime(base / ruta / f, (1_790_000_000 + i * 60,) * 2)


@pytest.mark.parametrize(("techo", "van"), [(303, "L1 L2 L3"), (302, "L2 L3"), (203, "L2 L3"), (202, "L3"), (103, "L3"), (102, ""), (2, "")])
def test_el_techo_de_las_copias_para_deshacer(banco, techo, van):
    """El borde exacto: lo que cabe justo va; por un byte menos, el mas viejo se queda fuera, entero y con su nombre."""
    _lotes(banco)
    d, err = _abre(banco, techo)
    base = d / "rootfs/var/lib/coinalyze"
    assert " ".join(sorted(x.parent.name for x in base.rglob("x"))) == van
    assert (base / "deployment.json").exists() == (techo >= 3)
    p = _piezas(d)
    fuera = {r.rsplit("/", 1)[1]: v for r, v in p.items() if v[0] == "fuera: no cabe en el techo"}
    assert {k for k in fuera if k != "deployment.json"} == {"L1", "L2", "L3"} - set(van.split())
    assert all(fuera[k][1] == 100 for k in fuera if k != "deployment.json")
    assert p["/var/lib/coinalyze"] == ("va", 100 * len(van.split()) + (3 if techo >= 3 else 0))
    assert f"/var/lib/coinalyze ocupa 303 bytes y van {p['/var/lib/coinalyze'][1]} (techo {techo})" in err


def test_un_lote_que_se_borra_mientras_se_copia_no_tumba_el_respaldo(banco):
    """Se borra dentro del propio empaquetado: un lote ya medido, y un fichero ya listado y sin abrir."""
    _lotes(banco)
    t = banco.guion.read_text()
    for a, b in (("    carpeta(DESHACER)\n    van = 0\n", '    import shutil; shutil.rmtree(real(DESHACER + "/repone-cinta/L1"))\n'),
                 ("    for nombre in sorted(os.listdir(real(ruta))):\n",
                  '        if ruta.endswith("/L2") and nombre == "x": os.remove(real(f"{ruta}/x"))\n')):
        assert t.count(a) == 1
        t = t.replace(a, a + b)
    banco.guion.write_text(t)
    d, _ = _abre(banco)
    p = _piezas(d)
    ido = "fuera: se borro mientras se copiaba"
    assert p["/var/lib/coinalyze/repone-velas/L2/x"][0] == p["/var/lib/coinalyze/repone-cinta/L1"][0] == ido
    assert (d / "rootfs/var/lib/coinalyze/repone-velas/L2/y").read_bytes() == b"b" * 40


# ---- K01b exige las piezas ---------------------------------------------------------------------------------------------------

def _juzga(tmp: Path, nombres: list[str]) -> str:
    """El bloque de K01b que juzga las piezas, con la lista que da tar."""
    t = K01B.read_text()
    ini = t.index('  COLA_P=""\n')
    trozo = t[ini:t.index('  COLA_V=""\n', ini)]
    (tmp / "dentro").write_text("\n".join(nombres) + "\n")
    r = subprocess.run(["bash", "-uc", f'MODO=archivo; SP={tmp}; fallos=""\n{trozo}echo "[$fallos][$COLA_P]"'], capture_output=True, text=True)
    assert r.returncode == 0 and not r.stderr, r
    return r.stdout.strip()


def test_k01b_pide_las_cinco_piezas_del_respaldo_de_verdad(banco, tmp_path):
    enc = banco.corre()
    assert enc.returncode == 0
    # la lista sale por el mismo camino que en K01b: su descifra(), con el respaldo de backup.sh
    t = K01B.read_text()
    ini = t.index('    mkdir "$SP/database"\n')
    saca = t[ini:t.index("\n    }\n", ini) + 7]
    sp = tmp_path / "sp"
    sp.mkdir()
    env = {**os.environ, "SP": str(sp), "enc": str(banco.respaldos()[0]),
           "DESCIFRA": f"openssl enc -d {' '.join(cb.CIFRA)} -pass file:{banco.llave}"}
    r = subprocess.run(["bash", "-c", f"set -uo pipefail\n{saca}descifra; cat $SP/descifra.rc"], env=env, capture_output=True, text=True)
    assert r.stdout == "0 0\n", r
    nombres = (sp / "dentro").read_text().splitlines()
    assert _juzga(tmp_path, nombres) == "[][ · estan las piezas de la maquina]"
    for p in PIEZAS:
        sin = [n for n in nombres if not n.startswith(f"rootfs/{p}/")]
        assert len(sin) < len(nombres)
        sale = _juzga(tmp_path, [*sin, f"rootfs/{p}/"])  # la carpeta vacia no vale
        assert sale.count("FALTA-EN-LA-COPIA") == 1 and "[]" in sale[2:], (p, sale)
    vieja = _juzga(tmp_path, [n for n in nombres if n.startswith("database/")])
    assert vieja.startswith("[][ · copia anterior a CER-2"), vieja


def test_k01b_un_descifrado_roto_sigue_diciendo_su_rc(tmp_path):
    """Con la lista de por medio, el rc del descifrado y el del tar del volcado no se confunden."""
    t = K01B.read_text()
    ini = t.index('    mkdir "$SP/database"\n')
    saca = t[ini:t.index("\n    }\n", ini) + 7]
    with tarfile.open(tmp_path / "t.tgz", "w:gz") as tar:
        tar.add(__file__, "database/coinalyze.dump")
    for orden, rd, rt in (("cat; exit 7", 7, 0), ("head -c 100; exit 255", 255, 2), ("cat >/dev/null", 0, 2)):
        sp = tmp_path / f"sp{rd}{rt}"
        sp.mkdir()
        env = {**os.environ, "SP": str(sp), "enc": str(tmp_path / "t.tgz"), "DESCIFRA": orden}
        r = subprocess.run(["bash", "-c", f"set -uo pipefail\n{saca}descifra; cat $SP/descifra.rc"], env=env, capture_output=True,
                           text=True, timeout=60)
        a, b = r.stdout.split()
        assert int(a) == rd and (int(b) == 0) == (rt == 0), (orden, r)


# ---- el aviso de la copia de fuera, con las horas de hoy ------------------------------------------------------------------------

def _edad_mayor(respaldo_acaba: timedelta, recoge: timedelta, tarda: timedelta) -> timedelta:
    """La copia mas nueva en el nodo, minuto a minuto durante dos dias, con el nodo.json de cada hora a y cinco."""
    lunes = datetime(2026, 12, 21, tzinfo=UTC)
    llegadas = [(lunes + timedelta(days=d) + recoge + tarda, lunes + timedelta(days=d) + respaldo_acaba) for d in range(-3, 4)]
    peor = timedelta(0)
    for m in range(2 * 1440):
        ahora = lunes + timedelta(minutes=m)
        foto = ahora.replace(minute=5) - (timedelta(hours=1) if ahora.minute < 5 else timedelta(0))
        peor = max(peor, ahora - max(hecha for llega, hecha in llegadas if llega <= foto and hecha <= llega))
    return peor


def test_con_las_horas_de_hoy_26_h_sonaria_cada_dia_y_36_no():
    """El respaldo acaba hacia las 09:45Z y el nodo lo recoge a las 18:30Z: la copia de fuera llega a las 33 h todos los dias.
    Si el nodo recogiera a las 10:15Z, 26 h aguantaria. Ese cambio es del operador: hoy el limite se queda en 36."""
    hoy = _edad_mayor(timedelta(hours=9, minutes=45), timedelta(hours=18, minutes=30), timedelta(minutes=10))
    assert timedelta(hours=33) < hoy < timedelta(hours=34)
    luego = _edad_mayor(timedelta(hours=9, minutes=45), timedelta(hours=10, minutes=15), timedelta(minutes=10))
    assert timedelta(hours=25) < luego < timedelta(hours=26)
    assert vigia.NODO_MAX_H == 36
    limite = timedelta(hours=vigia.NODO_MAX_H)
    assert hoy < limite and hoy > timedelta(hours=26) and luego < timedelta(hours=26)
    assert re.search(r"^NODO_MAX_H = 36\b.*CER-2", (cb.RAIZ / "app/bot/vigia.py").read_text(), re.M)

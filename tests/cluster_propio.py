"""Un Postgres DESECHABLE para las pruebas que crean roles o leen el registro del servidor: el rol de la base de las pruebas (la CI
y el servidor de pruebas) solo crea bases. `initdb` en una carpeta temporal, sin red (un socket en esa carpeta) y sin tocar el
Postgres de la maquina; al acabar se para y se borra. Un cluster por proceso de pytest y de quien lo pida.

Si aqui no hay `initdb`, en la CI es un FALLO que lo dice (nunca un salto: esas pruebas son las que ven un permiso que falta);
fuera de la CI, un salto.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

SUPER = "banco"
AJUSTES = {"listen_addresses": "", "fsync": "off", "full_page_writes": "off", "max_connections": "30", "shared_buffers": "64MB",
           "timezone": "UTC", "autovacuum": "off"}


def binarios() -> Path | None:
    """La carpeta con initdb y pg_ctl: la del PATH o la mas nueva de Debian."""
    if (p := shutil.which("initdb")) is not None:
        return Path(p).resolve().parent
    hay = [p.parent for p in Path("/usr/lib/postgresql").glob("*/bin/initdb") if p.parent.parent.name.isdigit()]
    return max(hay, key=lambda p: int(p.parent.name), default=None)


def sin_initdb() -> None:
    que = "no hay initdb en esta maquina: las pruebas de roles no pueden correr (falta el paquete postgresql)"
    if os.environ.get("GITHUB_ACTIONS") == "true":
        pytest.fail(que, pytrace=False)
    pytest.skip(que)


class Cluster:
    def __init__(self, carpeta: Path, bin_: Path):
        self.carpeta, self.bin, self.log = carpeta, bin_, carpeta / "servidor.log"

    def dsn(self, base: str = "postgres", usuario: str = SUPER) -> str:
        return f"postgresql:///{base}?host={self.carpeta}&user={usuario}"

    def arranca(self) -> None:
        orden = [self.bin / "initdb", "-D", self.carpeta / "datos", "-U", SUPER, "-A", "trust", "-E", "UTF8", "--locale=C.UTF-8", "--no-sync"]
        r = subprocess.run(orden, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-800:]
        with (self.carpeta / "datos" / "postgresql.auto.conf").open("a", encoding="utf-8") as f:
            f.writelines(f"{k} = '{v}'\n" for k, v in (AJUSTES | {"unix_socket_directories": str(self.carpeta)}).items())
        # la salida al fichero y no a una tuberia: el servidor la hereda y no se cerraria nunca
        r = subprocess.run([self.bin / "pg_ctl", "-D", self.carpeta / "datos", "-w", "-t", "60", "-l", self.log, "start"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        assert r.returncode == 0, self.log.read_text(encoding="utf-8")[-800:]

    def para(self) -> None:
        subprocess.run([self.bin / "pg_ctl", "-D", self.carpeta / "datos", "-m", "immediate", "-w", "stop"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)

    def psql(self, base: str, usuario: str, fichero: Path) -> None:
        """Un fichero SQL como lo aplica el despliegue: psql, ON_ERROR_STOP y los topes de deploy-coinalyze (apply_schema)."""
        r = subprocess.run([self.bin / "psql", "-h", self.carpeta, "-U", usuario, "-d", base, "-v", "ON_ERROR_STOP=1", "-q", "-f", fichero],
                           capture_output=True, text=True, timeout=300,
                           env={"PATH": "/usr/bin:/bin", "PGOPTIONS": "-c lock_timeout=15s -c statement_timeout=300s"})
        assert r.returncode == 0, r.stderr[-1500:]


@pytest.fixture(scope="module")
def cluster() -> Iterator[Cluster]:
    b = binarios()
    if b is None:
        sin_initdb()
    with tempfile.TemporaryDirectory(prefix="pg-", ignore_cleanup_errors=True) as d:  # corta: la ruta de un socket no pasa de 107
        c = Cluster(Path(d), b)
        try:
            c.arranca()
            yield c
        finally:
            c.para()

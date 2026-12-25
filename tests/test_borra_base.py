"""F2 borra-base · las pruebas que tiran su base no caen si un proceso del servidor esta en la base.

CI del PR #354: `DROP DATABASE ... WITH (FORCE)` dio InsufficientPrivilegeError («permission denied to
terminate process») en la limpieza, con la prueba ya pasada: un autovacuum en la base recien cargada, que
el rol de pruebas (sin superusuario) no puede terminar. Con un execute de mentira:
  (1) tres negativas y luego el DROP pasa: _borra borra y no falla;
  (2) negativas siempre: _borra no falla, avisa con el nombre de la base sobrante y espera 10 s como mucho;
  (3) borra-base-2: lo mismo que (1) en cada sitio que tiraba su base con FORCE a secas (la copia por proceso
      de conftest, su _borra y las limpiezas de test_rol_lectura, test_datos_data_gap y test_duenos_tabla_2 y _3);
  (4) ningun fichero de tests/ tira una base con FORCE por su cuenta: solo borra_base (test_k01b_archivo va de superusuario).
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import conftest
import pytest
import test_cinta_checks_postgres as cinta
import test_datos_data_gap
import test_duenos_tabla_2
import test_duenos_tabla_3
import test_rol_lectura


class _Adm:
    def __init__(self, negativas: int) -> None:
        self.negativas, self.ordenes, self.borradas, self.cerrada = negativas, [], [], False

    async def execute(self, sql: str) -> str:
        self.ordenes.append(sql)
        if sql.startswith("DROP DATABASE"):
            if self.negativas > 0:
                self.negativas -= 1
                raise asyncpg.InsufficientPrivilegeError("permission denied to terminate process")
            self.borradas.append(sql.split()[4].strip('"'))
        return "OK"

    async def close(self) -> None:
        self.cerrada = True


@pytest.fixture
def adm(monkeypatch):
    esperas: list[float] = []

    async def _duerme(s: float) -> None:
        esperas.append(s)

    def _monta(negativas: int) -> _Adm:
        a = _Adm(negativas)

        async def _conecta(*_a, **_k):
            return a

        monkeypatch.setenv("TEST_DATABASE_URL", "postgresql:///nadie?host=/var/run/postgresql")
        monkeypatch.setattr(asyncpg, "connect", _conecta)
        monkeypatch.setattr(asyncio, "sleep", _duerme)
        return a

    return _monta, esperas


async def test_tres_negativas_y_borra(adm):
    monta, esperas = adm
    a = monta(3)
    await cinta._borra("cinta_chk_x")
    assert len(a.ordenes) == 4 and a.cerrada
    assert all(o.startswith('DROP DATABASE IF EXISTS "cinta_chk_x"') for o in a.ordenes)
    assert any(not o.endswith("WITH (FORCE)") for o in a.ordenes)  # el DROP a secas cancela el autovacuum
    assert sum(esperas) <= 10


async def test_negativas_siempre_avisa_y_no_tumba(adm):
    monta, esperas = adm
    a = monta(10**6)
    with pytest.warns(UserWarning, match="cinta_chk_y") as avisos:
        await cinta._borra("cinta_chk_y")
    assert "sobrante" in str(avisos[0].message) and "InsufficientPrivilegeError" in str(avisos[0].message)
    assert 1 < len(a.ordenes) <= 20 and a.cerrada
    assert 0 < sum(esperas) <= 10


async def test_copia_por_proceso_tres_negativas(adm):
    monta, _ = adm
    a = monta(3)
    await conftest._copia("postgresql:///origen?host=/x", "origen", "origen_gw0")
    assert a.borradas == ["origen_gw0"] and a.cerrada
    assert a.ordenes[-1] == 'CREATE DATABASE "origen_gw0" TEMPLATE "origen"'


async def test_borra_de_conftest_tres_negativas(adm):
    monta, _ = adm
    a = monta(3)
    await conftest._borra("postgresql:///origen?host=/x", "origen_gw0")
    assert a.borradas == ["origen_gw0"] and a.cerrada


def test_nadie_mas_tira_una_base_con_force():
    aqui = Path(__file__).resolve().parent
    con = {p.name for p in aqui.glob("*.py") if re.search(r"DROP DATABASE[^\n]*WITH \(FORCE\)", p.read_text(encoding="utf-8"))}
    assert con - {Path(__file__).name} == {"borra_base.py", "test_k01b_archivo.py"}


def _fixture_entera(fixture, *pide) -> None:
    """Prepara, entrega y limpia: la limpieza que lance cae aqui."""
    g = fixture._get_wrapped_function()(*pide)
    next(g)
    with pytest.raises(StopIteration):
        next(g)


@pytest.mark.parametrize("modulo", [test_datos_data_gap, test_duenos_tabla_2, test_duenos_tabla_3], ids=lambda m: m.__name__)
def test_limpieza_de_dos_bases_tres_negativas(adm, modulo):
    monta, _ = adm
    a = monta(3)
    _fixture_entera(modulo.bases)
    creadas = [o.split()[2] for o in a.ordenes if o.startswith("CREATE DATABASE")]
    assert len(creadas) == 2 and a.borradas == creadas


def test_limpieza_de_rol_lectura_tres_negativas(adm):
    monta, _ = adm
    a = monta(3)
    _fixture_entera(test_rol_lectura.banco, SimpleNamespace(dsn=lambda: "postgresql:///origen?host=/x"))
    creada = next(o.split()[2] for o in a.ordenes if o.startswith("CREATE DATABASE"))
    assert a.borradas == [creada]
    assert sum(o.startswith("DROP ROLE") for o in a.ordenes) == 2  # la base ya no esta: sus duenos se borran

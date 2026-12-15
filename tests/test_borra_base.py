"""F2 borra-base · el _borra de test_cinta_checks_postgres no cae si un proceso del servidor esta en la base.

CI del PR #354: `DROP DATABASE ... WITH (FORCE)` dio InsufficientPrivilegeError («permission denied to
terminate process») en la limpieza, con la prueba ya pasada: un autovacuum en la base recien cargada, que
el rol de pruebas (sin superusuario) no puede terminar. Con un execute de mentira:
  (1) tres negativas y luego el DROP pasa: _borra borra y no falla;
  (2) negativas siempre: _borra no falla, avisa con el nombre de la base sobrante y espera 10 s como mucho.
"""

from __future__ import annotations

import asyncio

import asyncpg
import pytest
import test_cinta_checks_postgres as cinta


class _Adm:
    def __init__(self, negativas: int) -> None:
        self.negativas, self.ordenes, self.cerrada = negativas, [], False

    async def execute(self, sql: str) -> str:
        self.ordenes.append(sql)
        if len(self.ordenes) <= self.negativas:
            raise asyncpg.InsufficientPrivilegeError("permission denied to terminate process")
        return "DROP DATABASE"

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

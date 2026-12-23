"""L39-Q · un despliegue sin confirmar no registra su version del codigo: si se deshace, el release anterior no se queda en `sin_reglamento`."""

from __future__ import annotations

import json
import time

import pytest

from app.entradas import codigo as C
from app.entradas import servicio as S

MIO, OTRO = "a" * 40, "b" * 40


@pytest.mark.parametrize(("release", "dice", "hace", "espera"), [
    (MIO, OTRO, 0, OTRO), (MIO, MIO, 0, None), (MIO, OTRO, S._TOPE_SIN_CONFIRMAR_S, None),  # sin confirmar, confirmado, tope
    ("repo", OTRO, 0, None), (MIO, None, 0, None)])  # un arbol que no es un release; sin fichero
def test_cuando_se_espera(tmp_path, monkeypatch, release, dice, hace, espera):
    f = tmp_path / "deployment.json"
    if dice:
        f.write_text(json.dumps({"commit": dice}), encoding="utf-8")
    monkeypatch.setattr(S, "_CONFIRMADO", f)
    monkeypatch.setattr(S, "_ARRANQUE", time.monotonic() - hace)
    monkeypatch.setattr(C, "RAIZ", tmp_path / release)
    assert S.sin_confirmar() == espera


async def test_sin_confirmar_no_se_registra_nada_y_se_apunta(monkeypatch):
    escrito = []

    class Conn:
        async def fetchval(self, *_a):
            return None

        async def close(self):
            pass

    async def conecta(**_k):
        return Conn()

    async def latir(_conn, **k):
        escrito.append(k["estado"])

    async def registra(*_a, **_k):
        raise AssertionError("ha registrado la version nueva")

    monkeypatch.setattr(S.asyncpg, "connect", conecta)
    monkeypatch.setattr(S.G, "latir", latir)
    monkeypatch.setattr(S.G, "registrar_reglamento", registra)
    monkeypatch.setattr(S, "sin_confirmar", lambda: OTRO)
    await S._pasada_async(type("A", (), {"pg_dsn": ""})())
    assert escrito == ["sin_confirmar"]  # no es «ok»: la pasada siguiente recupera su vela

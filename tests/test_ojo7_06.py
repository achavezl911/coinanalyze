"""OJO-7 · 06 · un X-Internal-Token con un byte que no es ASCII no da 403: da 500 (hmac.compare_digest no compara texto con acentos).

La cabecera de verdad la pone nginx y la API solo escucha en 127.0.0.1: lo ve un proceso de la propia maquina, o la API entera si el token
del fichero de entorno lleva una letra asi. Con el middleware y el token de verdad de app/api.py, sin base."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import api


@pytest.fixture
def pide(monkeypatch):
    def con(token: str, cabecera: bytes) -> int:
        monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN=token, API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
        cliente = TestClient(api.app, raise_server_exceptions=False, client=("127.0.0.1", 5000), base_url="http://127.0.0.1")
        return cliente.get("/api/no-existe", headers=[(b"X-Internal-Token", cabecera)]).status_code
    return con


def test_control_un_token_malo_en_ascii(pide):
    assert (pide("bueno", b"malo"), pide("bueno", b"bueno")) == (403, 404)


def test_un_token_malo_con_un_acento(pide):
    assert pide("bueno", "año".encode("latin-1")) == 403


def test_el_token_bueno_con_un_acento(pide):
    assert pide("contraseña", "contraseña".encode()) == 404

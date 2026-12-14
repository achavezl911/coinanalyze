import json
import logging
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

import app.config as config
from app import daily_agg, orderflow
from app.config import (
    BYBIT_SYMBOL_MAP,
    DEFAULT_MARKET_CATALOG,
    FUTURES_PAIR_MAP,
    LARGE_TRADE_THRESHOLD_MAP,
    PAIR_SYMBOL_MAP,
    SPOT_HISTORY_MAP,
    SPOT_PAIR_MAP,
    SUPPORTED_SYMBOLS,
    WHALE_THRESHOLD_MAP,
    WS_SYMBOL_MAP,
    Settings,
    load_market_catalog,
    resolve_market_catalog_path,
    resolve_project_root,
)


def test_n2_retenciones_por_defecto(monkeypatch):
    monkeypatch.delenv("HTF_DATA_RETENTION_DAYS", raising=False)
    monkeypatch.delenv("ORDERFLOW_CELL_HOUR_RETENTION_DAYS", raising=False)
    s = Settings(_env_file=None)
    assert (s.HTF_DATA_RETENTION_DAYS, s.ORDERFLOW_CELL_HOUR_RETENTION_DAYS) == (1500, 400)


def test_n2_limite_de_retencion_horaria():
    assert Settings(ORDERFLOW_CELL_HOUR_RETENTION_DAYS=3650).ORDERFLOW_CELL_HOUR_RETENTION_DAYS == 3650
    with pytest.raises(ValidationError, match="ORDERFLOW_CELL_HOUR_RETENTION_DAYS"):
        Settings(ORDERFLOW_CELL_HOUR_RETENTION_DAYS=3651)


@pytest.mark.parametrize("proceso,variable,valor", [
    (daily_agg, "HTF_DATA_RETENTION_DAYS", None),
    (daily_agg, "HTF_DATA_RETENTION_DAYS", 400),
    (orderflow, "ORDERFLOW_CELL_HOUR_RETENTION_DAYS", None),
    (orderflow, "ORDERFLOW_CELL_HOUR_RETENTION_DAYS", 400),
    (orderflow, "ORDERFLOW_CELL_HOUR_RETENTION_DAYS", 180),
])
async def test_n2_retencion_efectiva_al_arrancar(monkeypatch, caplog, proceso, variable, valor):
    if valor is None:
        monkeypatch.delenv(variable, raising=False)
    else:
        monkeypatch.setenv(variable, str(valor))
    monkeypatch.setattr(proceso, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(proceso, "configure_logging", Mock())
    monkeypatch.setattr(proceso, "Guardian", Mock())
    monkeypatch.setattr(proceso, "_corre", AsyncMock())
    with caplog.at_level(logging.INFO, logger=proceso.LOGGER.name):
        await proceso.run()
    clave = variable.lower() + "="
    efectivo = valor if valor is not None else Settings.model_fields[variable].default
    assert [m for m in caplog.messages if m.startswith(clave)] == [f"{clave}{efectivo}"]


def test_csv_settings_parsing():
    settings = Settings(
        SYMBOLS="BTCUSDT_PERP.A,ETHUSDT_PERP.A",
        TRUSTED_HOSTS="127.0.0.1,localhost",
    )
    assert settings.SYMBOLS == ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A")
    assert settings.TRUSTED_HOSTS == ("127.0.0.1", "localhost")


def test_security_settings_parse_cidrs_and_sslmode():
    settings = Settings(
        API_INTERNAL_ALLOWED_CIDRS='["127.0.0.1/32","10.10.100.0/28"]',
        PG_SSLMODE="require",
    )
    assert settings.API_INTERNAL_ALLOWED_CIDRS == ("127.0.0.1/32", "10.10.100.0/28")
    assert settings.pg_dsn.endswith("sslmode=require")


def test_default_symbol_maps_are_generated_from_single_catalog():
    assert tuple(item.symbol for item in DEFAULT_MARKET_CATALOG) == SUPPORTED_SYMBOLS
    for item in DEFAULT_MARKET_CATALOG:
        assert WS_SYMBOL_MAP[item.symbol] == item.base_asset
        assert BYBIT_SYMBOL_MAP[item.symbol] == item.bybit_oi_symbol
        assert SPOT_PAIR_MAP[item.base_asset] == item.spot_pair
        assert SPOT_HISTORY_MAP[item.symbol] == item.spot_history_symbol
        assert FUTURES_PAIR_MAP[item.symbol] == item.futures_pair
        assert PAIR_SYMBOL_MAP[item.futures_pair] == item.symbol
        assert WHALE_THRESHOLD_MAP[item.base_asset] == item.whale_threshold_usd
        assert LARGE_TRADE_THRESHOLD_MAP[item.symbol] == item.large_trade_threshold_usd


def test_versioned_catalog_can_extend_with_fourth_asset(tmp_path):
    path = tmp_path / "symbols.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "mode": "extend",
                "symbols": [
                    {
                        "symbol": "XRPUSDT_PERP.A",
                        "base_asset": "XRP",
                        "futures_pair": "XRPUSDT",
                        "bybit_oi_symbol": "XRPUSDT.6",
                        "spot_pair": "XRPUSDT",
                        "spot_history_symbol": "XRPUSD.A",
                        "whale_threshold_usd": 100_000.0,
                        "large_trade_threshold_usd": 50_000.0,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    catalog = load_market_catalog(path)

    assert len(catalog) == 4
    assert catalog[-1].base_asset == "XRP"


def test_versioned_catalog_auto_detection_is_independent_of_working_directory(
    tmp_path,
    monkeypatch,
):
    project_root = tmp_path / "project"
    catalog_path = project_root / "config" / "market_symbols.json"
    catalog_path.parent.mkdir(parents=True)
    catalog_path.write_text('{"version":1,"symbols":[]}', encoding="utf-8")
    unrelated_cwd = tmp_path / "elsewhere"
    unrelated_cwd.mkdir()
    monkeypatch.setattr(config, "_PROJECT_ROOT", project_root)
    monkeypatch.chdir(unrelated_cwd)

    assert Path(resolve_market_catalog_path()) == catalog_path


def test_installed_package_uses_stable_deployment_root_for_catalog(tmp_path):
    installed_module = tmp_path / "venv" / "site-packages" / "app" / "config.py"
    deployment_root = tmp_path / "deployment"

    assert resolve_project_root(installed_module, deployment_root) == deployment_root


def test_invalid_shard_settings_are_rejected():
    with pytest.raises(ValueError, match="less than"):
        Settings(COLLECTOR_SHARD_INDEX=2, COLLECTOR_SHARD_COUNT=2)

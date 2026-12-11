"""Unit tests for Monitoring configuration, exposure warnings, planning, and wizard."""

from __future__ import annotations

import pytest

from serversetup.config import (
    MonitoringConfig,
    ServerConfig,
    is_loopback_listen_host,
    load_config_dict,
    parse_listen_address,
)
from serversetup.detector import SystemInfo
from serversetup.engine import build_plan
from serversetup.exceptions import ConfigurationError
from serversetup.modules.monitoring import MonitoringModule
from serversetup.validation import validate_config


def test_parse_listen_address_and_loopback_detection() -> None:
    assert parse_listen_address("127.0.0.1:9100") == ("127.0.0.1", 9100)
    assert parse_listen_address("[::1]:9100") == ("[::1]", 9100)
    assert parse_listen_address("0.0.0.0:9100") == ("0.0.0.0", 9100)
    assert is_loopback_listen_host("127.0.0.1") is True
    assert is_loopback_listen_host("[::1]") is True
    assert is_loopback_listen_host("localhost") is True
    assert is_loopback_listen_host("0.0.0.0") is False
    assert is_loopback_listen_host("10.0.0.5") is False


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"version": "1", "monitoring": {"enabled": True, "node_exporter_listen_address": "bad"}},
        {
            "version": "1",
            "monitoring": {"enabled": True, "node_exporter_listen_address": "127.0.0.1:99999"},
        },
        {"version": "1", "monitoring": {"enabled": True, "journald_max_use": "500MB"}},
    ],
)
def test_monitoring_invalid_fields_rejected(bad_payload: dict) -> None:
    with pytest.raises(ConfigurationError):
        load_config_dict(bad_payload)


def test_monitoring_non_loopback_emits_security_warning() -> None:
    cfg = ServerConfig(
        monitoring=MonitoringConfig(
            enabled=True,
            install_node_exporter=True,
            node_exporter_listen_address="0.0.0.0:9100",
        )
    )
    report = validate_config(cfg)
    assert report.is_valid is True
    assert any("non-loopback" in w for w in report.warnings)


def test_monitoring_loopback_has_no_exposure_warning() -> None:
    cfg = ServerConfig(
        monitoring=MonitoringConfig(
            enabled=True,
            install_node_exporter=True,
            node_exporter_listen_address="127.0.0.1:9100",
            journald_max_use="500M",
            install_cli_tools=True,
        )
    )
    report = validate_config(cfg)
    assert report.is_valid is True
    assert not any("non-loopback" in w for w in report.warnings)

    items = build_plan(cfg, only_modules=["monitoring"])
    assert len(items) == 3


def test_monitoring_wizard_flow(
    supported_system_root: SystemInfo, make_scripted_ui: callable
) -> None:
    cfg = ServerConfig()
    ui = make_scripted_ui(
        [
            True,  # install node_exporter
            "custom",
            "10.0.0.5:9100",
            True,  # configure journald cap
            "1G",
            True,  # install cli tools
        ]
    )
    MonitoringModule().configure(cfg, ui, supported_system_root)
    assert cfg.monitoring.enabled is True
    assert cfg.monitoring.node_exporter_listen_address == "10.0.0.5:9100"
    assert cfg.monitoring.journald_max_use == "1G"
    assert cfg.monitoring.install_cli_tools is True

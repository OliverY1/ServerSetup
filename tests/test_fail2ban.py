"""Unit tests for Fail2ban configuration, validation, planning, and wizard module."""

from __future__ import annotations

import pytest

from serversetup.config import Fail2banConfig, ServerConfig, SSHConfig, load_config_dict
from serversetup.detector import SystemInfo
from serversetup.engine import build_plan
from serversetup.exceptions import ConfigurationError
from serversetup.modules.fail2ban import Fail2banModule
from serversetup.validation import validate_config


def test_fail2ban_config_defaults_and_ansible_vars() -> None:
    cfg = ServerConfig(
        ssh=SSHConfig(enabled=True, port=2222),
        fail2ban=Fail2banConfig(
            enabled=True,
            bantime="2h",
            findtime="15m",
            maxretry=4,
            ignore_ips=["127.0.0.1/8", "::1", "203.0.113.5"],
        ),
    )
    assert "fail2ban" in cfg.enabled_modules()
    vars_dict = cfg.to_ansible_vars()
    assert vars_dict["serversetup_fail2ban_enabled"] is True
    assert vars_dict["serversetup_fail2ban"]["ssh_port"] == 2222
    assert vars_dict["serversetup_fail2ban"]["bantime"] == "2h"
    assert vars_dict["serversetup_fail2ban"]["maxretry"] == 4
    assert "203.0.113.5" in vars_dict["serversetup_fail2ban"]["ignore_ips"]


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"version": "1", "fail2ban": {"enabled": True, "bantime": "forever"}},
        {"version": "1", "fail2ban": {"enabled": True, "maxretry": 0}},
        {"version": "1", "fail2ban": {"enabled": True, "ignore_ips": ["not-an-ip"]}},
    ],
)
def test_fail2ban_invalid_fields_rejected(bad_payload: dict) -> None:
    with pytest.raises(ConfigurationError):
        load_config_dict(bad_payload)


def test_fail2ban_validation_note_when_ssh_disabled(supported_system_root: SystemInfo) -> None:
    cfg = ServerConfig(fail2ban=Fail2banConfig(enabled=True, enable_sshd_jail=True))
    report = validate_config(cfg, system_info=supported_system_root)
    assert report.is_valid is True
    assert any("Fail2ban SSH jail will monitor port 22/tcp" in n for n in report.notes)


def test_fail2ban_plan_and_wizard_flow(
    supported_system_root: SystemInfo, make_scripted_ui: callable
) -> None:
    cfg = ServerConfig(ssh=SSHConfig(enabled=True, port=2200))
    ui = make_scripted_ui(
        [
            True,  # enable sshd jail
            "custom",
            "6h",  # custom bantime
            "3",  # maxretry
            True,  # add trusted IPs
            "198.51.100.10, 10.0.0.0/8",
        ]
    )
    mod = Fail2banModule()
    mod.configure(cfg, ui, supported_system_root)

    assert cfg.fail2ban.enabled is True
    assert cfg.fail2ban.bantime == "6h"
    assert cfg.fail2ban.maxretry == 3
    assert "198.51.100.10" in cfg.fail2ban.ignore_ips
    assert "10.0.0.0/8" in cfg.fail2ban.ignore_ips

    items = build_plan(cfg, only_modules=["fail2ban"])
    assert len(items) == 2
    assert any("port=2200" in details for _, _, details in items)

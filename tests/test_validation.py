"""Unit tests for security safeguards and cross-module configuration validation."""

from __future__ import annotations

import pytest

from serversetup.config import (
    DockerConfig,
    FirewallConfig,
    ServerConfig,
    SSHConfig,
    UpdatesConfig,
    UserSpec,
    load_config_dict,
)
from serversetup.detector import SSHInspection, SystemInfo
from serversetup.exceptions import ConfigurationError, SafetyViolationError
from serversetup.validation import assert_safe_config, validate_config


def test_valid_full_config_passes(
    sample_config: ServerConfig, supported_system_root: SystemInfo
) -> None:
    report = validate_config(
        sample_config,
        system_info=supported_system_root,
        strict_runtime=True,
    )
    assert report.is_valid is True
    # Docker group root-equivalent warning should be emitted
    assert any("root-equivalent" in w for w in report.warnings)


def test_ssh_both_auth_methods_disabled_fails() -> None:
    cfg = ServerConfig(
        ssh=SSHConfig(
            enabled=True,
            pubkey_authentication=False,
            password_authentication=False,
        )
    )
    report = validate_config(cfg, strict_runtime=False)
    assert report.is_valid is False
    assert any("both public key" in e.lower() for e in report.errors)


def test_ssh_password_disabled_without_keys_blocked_in_strict_mode(
    supported_system_root: SystemInfo,
) -> None:
    no_key_host = SystemInfo(**supported_system_root.__dict__)
    no_key_host.ssh_inspection = SSHInspection(authorized_keys_found=False)

    cfg = ServerConfig(
        ssh=SSHConfig(
            enabled=True,
            pubkey_authentication=True,
            password_authentication=False,
            allow_password_disable_without_key_check=False,
        )
    )
    # Offline non-strict produces a warning
    offline_report = validate_config(cfg, strict_runtime=False)
    assert offline_report.is_valid is True
    assert any("password authentication" in w.lower() for w in offline_report.warnings)

    # Strict runtime blocks execution
    with pytest.raises(SafetyViolationError, match="password authentication"):
        assert_safe_config(cfg, system_info=no_key_host, strict_runtime=True)


def test_ssh_password_disabled_allowed_when_risk_explicitly_accepted(
    supported_system_root: SystemInfo,
) -> None:
    no_key_host = SystemInfo(**supported_system_root.__dict__)
    no_key_host.ssh_inspection = SSHInspection(authorized_keys_found=False)

    cfg = ServerConfig(
        ssh=SSHConfig(
            enabled=True,
            pubkey_authentication=True,
            password_authentication=False,
            allow_password_disable_without_key_check=True,
        )
    )
    report = assert_safe_config(cfg, system_info=no_key_host, strict_runtime=True)
    assert report.is_valid is True
    assert any("allow_password_disable_without_key_check" in w for w in report.warnings)


def test_firewall_blocking_ssh_port_rejected() -> None:
    cfg = ServerConfig(
        ssh=SSHConfig(enabled=True, port=2222),
        firewall=FirewallConfig(
            enabled=True,
            default_incoming="deny",
            allow_ssh=False,
            allowed_ports=[80, 443],
        ),
    )
    with pytest.raises(SafetyViolationError, match="2222/tcp"):
        assert_safe_config(cfg, strict_runtime=False)


def test_firewall_allowing_ssh_via_custom_port_passes() -> None:
    cfg = ServerConfig(
        ssh=SSHConfig(enabled=True, port=2222),
        firewall=FirewallConfig(
            enabled=True,
            default_incoming="deny",
            allow_ssh=False,
            allowed_ports=[2222, 443],
        ),
    )
    report = validate_config(cfg, strict_runtime=False)
    assert report.is_valid is True


def test_duplicate_users_rejected(sample_pubkey: str) -> None:
    cfg = ServerConfig(
        users=[
            UserSpec(username="ops", ssh_authorized_keys=[sample_pubkey]),
            UserSpec(username="ops", sudo=True),
        ]
    )
    report = validate_config(cfg)
    assert report.is_valid is False
    assert any("Duplicate user" in e for e in report.errors)


def test_invalid_field_values_rejected() -> None:
    with pytest.raises(ConfigurationError):
        load_config_dict({"version": "1", "system": {"hostname": "-bad host!"}})

    with pytest.raises(ConfigurationError):
        load_config_dict({"version": "1", "system": {"timezone": "Mars/Olympus_Mons"}})

    with pytest.raises(ConfigurationError):
        load_config_dict({"version": "1", "users": [{"username": "root", "sudo": True}]})

    with pytest.raises(ConfigurationError):
        load_config_dict(
            {
                "version": "1",
                "users": [{"username": "admin", "ssh_authorized_keys": ["not-a-valid-key"]}],
            }
        )


def test_updates_auto_reboot_warning_and_docker_user_note() -> None:
    cfg = ServerConfig(
        docker=DockerConfig(enabled=True, docker_users=["existingadmin"]),
        updates=UpdatesConfig(enabled=True, automatic_security_updates=True, automatic_reboot=True),
    )
    report = validate_config(cfg)
    assert report.is_valid is True
    assert any("Automatic reboots" in w for w in report.warnings)
    assert any("existingadmin" in n for n in report.notes)

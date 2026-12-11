"""Unit tests for configuration schema, YAML I/O, secret rejection, and profiles."""

from __future__ import annotations

from pathlib import Path

import pytest

from serversetup.config import (
    ServerConfig,
    dump_config_yaml,
    list_profiles,
    load_config_dict,
    load_config_file,
    load_profile,
    parse_port_spec,
    save_config_file,
)
from serversetup.exceptions import ConfigurationError, SecretDetectedError


def test_spec_section_8_example_yaml_loads_cleanly(tmp_path: Path) -> None:
    yaml_text = """
version: "1"

system:
  hostname: my-server
  timezone: Europe/Stockholm

ssh:
  enabled: true
  password_authentication: false
  permit_root_login: false

firewall:
  enabled: true
  allowed_ports:
    - 22
    - 80
    - 443

docker:
  enabled: true

users:
  - username: admin
    sudo: true

updates:
  automatic_security_updates: true
"""
    cfg_file = tmp_path / "example.yml"
    cfg_file.write_text(yaml_text, encoding="utf-8")

    cfg = load_config_file(cfg_file)
    assert cfg.version == "1"
    assert cfg.system.enabled is True
    assert cfg.system.hostname == "my-server"
    assert cfg.system.timezone == "Europe/Stockholm"
    assert cfg.ssh.enabled is True
    assert cfg.ssh.password_authentication is False
    assert cfg.ssh.permit_root_login_value == "no"
    assert cfg.firewall.enabled is True
    assert cfg.firewall.allowed_ports == [22, 80, 443]
    assert cfg.docker.enabled is True
    assert len(cfg.users) == 1
    assert cfg.users[0].username == "admin"
    assert cfg.users[0].sudo is True
    assert cfg.updates.enabled is True
    assert cfg.updates.automatic_security_updates is True


def test_export_and_import_roundtrip(sample_config: ServerConfig, tmp_path: Path) -> None:
    out_file = tmp_path / "exported.yml"
    save_config_file(sample_config, out_file)

    reloaded = load_config_file(out_file)
    assert reloaded == sample_config


def test_unknown_field_rejected() -> None:
    with pytest.raises(ConfigurationError, match="validation failed"):
        load_config_dict({"version": "1", "unknown_section": {"foo": "bar"}})


def test_unsupported_schema_version_rejected() -> None:
    with pytest.raises(ConfigurationError, match="Unsupported configuration schema version"):
        load_config_dict({"version": "99"})


@pytest.mark.parametrize(
    "payload",
    [
        {"version": "1", "users": [{"username": "admin", "password": "secret"}]},
        {"version": "1", "ssh": {"enabled": True, "private_key": "abc"}},
        {"version": "1", "api_key": "xyz"},
        {
            "version": "1",
            "users": [
                {
                    "username": "admin",
                    "ssh_authorized_keys": [
                        "-----BEGIN OPENSSH PRIVATE KEY-----\n"
                        "fakekey\n"
                        "-----END OPENSSH PRIVATE KEY-----"
                    ],
                }
            ],
        },
    ],
)
def test_secrets_rejected_on_load(payload: dict) -> None:
    with pytest.raises(SecretDetectedError):
        load_config_dict(payload)


def test_all_builtin_profiles_load_cleanly() -> None:
    profiles = list_profiles()
    assert {"minimal", "web-server", "docker-host", "hardened-server"}.issubset(set(profiles))
    for name in profiles:
        cfg = load_profile(name)
        assert cfg.version == "1"
        assert "PRIVATE KEY" not in dump_config_yaml(cfg)


def test_unknown_profile_raises() -> None:
    with pytest.raises(ConfigurationError, match="Unknown profile"):
        load_profile("nonexistent-profile")


def test_parse_port_spec_variants() -> None:
    assert parse_port_spec(22) == (22, "tcp")
    assert parse_port_spec("443") == (443, "tcp")
    assert parse_port_spec("51820/UDP") == (51820, "udp")
    with pytest.raises(ValueError):
        parse_port_spec(0)
    with pytest.raises(ValueError):
        parse_port_spec(70000)
    with pytest.raises(ValueError):
        parse_port_spec("22; rm -rf /")
    with pytest.raises(ValueError):
        parse_port_spec(True)  # type: ignore[arg-type]


def test_to_ansible_vars_structure(sample_config: ServerConfig) -> None:
    vars_dict = sample_config.to_ansible_vars(active_ssh_port=2222)
    assert vars_dict["serversetup_ssh_enabled"] is True
    assert vars_dict["serversetup_firewall_enabled"] is True
    # Active SSH session port preserved ahead of other rules
    fw_rules = vars_dict["serversetup_firewall"]["rules"]
    ports = [(r["port"], r["proto"]) for r in fw_rules]
    assert ports[0] == ("22", "tcp")
    assert ("2222", "tcp") in ports
    assert ("80", "tcp") in ports
    assert ("443", "tcp") in ports
    assert ("51820", "udp") in ports


def test_missing_or_empty_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_config_file(tmp_path / "missing.yml")

    empty = tmp_path / "empty.yml"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="empty"):
        load_config_file(empty)

    bad_yaml = tmp_path / "bad.yml"
    bad_yaml.write_text("ssh: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Invalid YAML"):
        load_config_file(bad_yaml)

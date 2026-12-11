"""Unit tests for Automated Restic Backups configuration, secret guards, and wizard."""

from __future__ import annotations

from pathlib import Path

import pytest

from serversetup.config import BackupsConfig, ServerConfig, load_config_dict
from serversetup.detector import SystemInfo
from serversetup.engine import build_plan
from serversetup.exceptions import ConfigurationError, SecretDetectedError
from serversetup.modules.backups import BackupsModule
from serversetup.validation import validate_config


def test_backups_valid_local_and_sftp_repositories() -> None:
    local_cfg = load_config_dict(
        {
            "version": "1",
            "backups": {
                "enabled": True,
                "source_paths": ["/etc", "/var/www"],
                "repository": "/var/backups/restic",
                "password_file": "/etc/serversetup/restic-password",
                "schedule": "daily",
            },
        }
    )
    assert "backups" in local_cfg.enabled_modules()
    assert local_cfg.backups.source_paths == ["/etc", "/var/www"]

    sftp_cfg = load_config_dict(
        {
            "version": "1",
            "backups": {
                "enabled": True,
                "repository": "sftp:backup@backup.example.com:/srv/restic",
            },
        }
    )
    assert sftp_cfg.backups.repository == "sftp:backup@backup.example.com:/srv/restic"


@pytest.mark.parametrize(
    "secret_payload",
    [
        {
            "version": "1",
            "backups": {
                "enabled": True,
                "repository": "s3:https://user:secretpass@s3.example.com/bucket",
            },
        },
        {
            "version": "1",
            "backups": {
                "enabled": True,
                "restic_password": "inline-password",
            },
        },
        {
            "version": "1",
            "backups": {
                "enabled": True,
                "aws_secret_access_key": "supersecret",
            },
        },
    ],
)
def test_backups_rejects_inline_secrets(secret_payload: dict) -> None:
    with pytest.raises(SecretDetectedError):
        load_config_dict(secret_payload)


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"version": "1", "backups": {"enabled": True, "source_paths": ["/"]}},
        {"version": "1", "backups": {"enabled": True, "source_paths": ["/etc/../root"]}},
        {"version": "1", "backups": {"enabled": True, "repository": "relative/path"}},
        {"version": "1", "backups": {"enabled": True, "password_file": "relative.txt"}},
    ],
)
def test_backups_rejects_invalid_paths(bad_payload: dict) -> None:
    with pytest.raises(ConfigurationError):
        load_config_dict(bad_payload)


def test_backups_validation_requires_repository_and_checks_password_file(
    supported_system_root: SystemInfo, tmp_path: Path
) -> None:
    missing_repo = ServerConfig(backups=BackupsConfig(enabled=True, repository=None))
    rep = validate_config(missing_repo)
    assert rep.is_valid is False
    assert any("backups.repository" in e for e in rep.errors)

    missing_pw_cfg = ServerConfig(
        backups=BackupsConfig(
            enabled=True,
            repository="/var/backups/restic",
            password_file=str(tmp_path / "missing-password"),
        )
    )
    strict_rep = validate_config(
        missing_pw_cfg,
        system_info=supported_system_root,
        strict_runtime=True,
    )
    assert strict_rep.is_valid is True
    assert any("does not exist yet" in w for w in strict_rep.warnings)


def test_backups_wizard_and_plan(
    supported_system_root: SystemInfo, make_scripted_ui: callable
) -> None:
    cfg = ServerConfig()
    ui = make_scripted_ui(
        [
            "/etc, /srv/app",
            "/var/backups/restic",
            "/etc/serversetup/restic-password",
            "weekly",
        ]
    )
    BackupsModule().configure(cfg, ui, supported_system_root)
    assert cfg.backups.enabled is True
    assert cfg.backups.source_paths == ["/etc", "/srv/app"]
    assert cfg.backups.repository == "/var/backups/restic"
    assert cfg.backups.schedule == "weekly"

    items = build_plan(cfg, only_modules=["backups"])
    assert len(items) == 2
    assert any("schedule=weekly" in details for _, _, details in items)

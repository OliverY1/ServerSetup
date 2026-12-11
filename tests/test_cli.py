"""End-to-end CLI command tests using mocked system boundaries."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from serversetup import __version__
from serversetup.cli import main
from serversetup.config import load_config_file
from serversetup.detector import SystemInfo
from serversetup.executor import ExecutionResult


def test_cli_version_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["--no-color", "version"])
    out = capsys.readouterr().out
    assert rc == 0
    assert f"ServerSetup v{__version__}" in out


def test_cli_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["--no-color", "--version"])
    out = capsys.readouterr().out
    assert rc == 0
    assert __version__ in out


def test_cli_detect_supported_json(
    supported_system_root: SystemInfo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("serversetup.cli.detect_system", lambda **kw: supported_system_root)
    rc = main(["--no-color", "detect", "--json", "--offline"])
    out = capsys.readouterr().out
    assert rc == 0
    payload = json.loads(out)
    assert payload["os_id"] == "debian"
    assert payload["is_supported"] is True


def test_cli_detect_unsupported_returns_exit_2(
    unsupported_system: SystemInfo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("serversetup.cli.detect_system", lambda **kw: unsupported_system)
    rc = main(["--no-color", "detect", "--offline"])
    assert rc == 2


def test_cli_export_profile_and_validate_and_plan(tmp_path: Path) -> None:
    out_file = tmp_path / "server-config.yml"
    assert main(["--no-color", "export", "--profile", "web-server", "--output", str(out_file)]) == 0
    assert out_file.is_file()

    cfg = load_config_file(out_file)
    assert cfg.firewall.allow_http is True
    assert cfg.firewall.allow_https is True

    assert main(["--no-color", "validate", "--config", str(out_file)]) == 0
    assert main(["--no-color", "plan", "--config", str(out_file)]) == 0


def test_cli_export_template(tmp_path: Path) -> None:
    out_file = tmp_path / "template.yml"
    assert main(["--no-color", "export", "--template", "-o", str(out_file)]) == 0
    cfg = load_config_file(out_file)
    assert cfg.version == "1"


def test_cli_validate_rejects_secrets(tmp_path: Path) -> None:
    bad_file = tmp_path / "secret.yml"
    bad_file.write_text(
        'version: "1"\nusers:\n  - username: admin\n    password: supersecret\n',
        encoding="utf-8",
    )
    rc = main(["--no-color", "validate", "--config", str(bad_file)])
    assert rc == 4


def test_cli_apply_blocks_unsupported_os(
    unsupported_system: SystemInfo,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_file = tmp_path / "cfg.yml"
    main(["--no-color", "export", "--profile", "minimal", "-o", str(cfg_file)])
    monkeypatch.setattr("serversetup.cli.detect_system", lambda **kw: unsupported_system)

    rc = main(["--no-color", "apply", "--config", str(cfg_file), "--yes"])
    assert rc == 2


def test_cli_apply_blocks_missing_privileges(
    supported_system_nonroot: SystemInfo,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_file = tmp_path / "cfg.yml"
    main(["--no-color", "export", "--profile", "minimal", "-o", str(cfg_file)])
    monkeypatch.setattr("serversetup.cli.detect_system", lambda **kw: supported_system_nonroot)

    rc = main(["--no-color", "apply", "--config", str(cfg_file), "--yes"])
    assert rc == 3


def test_cli_apply_succeeds_with_mocked_ansible(
    supported_system_root: SystemInfo,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_file = tmp_path / "cfg.yml"
    main(["--no-color", "export", "--profile", "minimal", "-o", str(cfg_file)])
    monkeypatch.setattr("serversetup.cli.detect_system", lambda **kw: supported_system_root)

    fake_result = ExecutionResult(
        success=True,
        return_code=0,
        check_mode=True,
        command=["ansible-playbook", "--check"],
        duration_seconds=0.8,
        stdout="",
        stderr="",
        task_counts={"ok": 8, "changed": 2, "failed": 0},
    )
    monkeypatch.setattr(
        "serversetup.engine.AnsibleExecutor.execute", MagicMock(return_value=fake_result)
    )

    rc = main(["--no-color", "apply", "--config", str(cfg_file), "--check"])
    assert rc == 0

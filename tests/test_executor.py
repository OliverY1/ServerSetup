"""Unit tests for AnsibleExecutor command generation, temp security, and recap parsing."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from serversetup.config import ServerConfig
from serversetup.exceptions import ConfigurationError, ExecutionError
from serversetup.executor import AnsibleExecutor, parse_play_recap, validate_tags


def test_parse_play_recap_extracts_counts() -> None:
    output = (
        "PLAY RECAP *****************************************************\n"
        "localhost : ok=12   changed=4    unreachable=0    failed=0    "
        "skipped=3    rescued=0    ignored=0\n"
    )
    counts = parse_play_recap(output)
    assert counts == {
        "ok": 12,
        "changed": 4,
        "unreachable": 0,
        "failed": 0,
        "skipped": 3,
        "rescued": 0,
        "ignored": 0,
    }


def test_validate_tags_accepts_valid_and_rejects_invalid() -> None:
    assert validate_tags(["ssh,firewall", "docker"]) == ["ssh", "firewall", "docker"]
    with pytest.raises(ConfigurationError, match="Unknown module tag"):
        validate_tags(["ssh", "invalid_role"])


def test_build_command_flags_and_no_shell(tmp_path: Path) -> None:
    executor = AnsibleExecutor(ansible_playbook_path="/usr/bin/ansible-playbook")
    vars_file = tmp_path / "vars.yml"
    cmd = executor.build_command(
        vars_file,
        check_mode=True,
        diff=True,
        tags=["ssh", "firewall"],
        verbose=True,
    )
    assert cmd[0] == "/usr/bin/ansible-playbook"
    assert "--check" in cmd
    assert "--diff" in cmd
    assert "--tags" in cmd
    assert "ssh,firewall" in cmd
    assert "-v" in cmd
    assert f"@{vars_file}" in cmd


def test_build_command_missing_ansible_raises(tmp_path: Path) -> None:
    executor = AnsibleExecutor(ansible_playbook_path=None)
    executor.ansible_playbook_path = None
    with pytest.raises(ExecutionError, match="ansible-playbook"):
        executor.build_command(tmp_path / "vars.yml")


def test_execute_uses_0600_temp_file_no_shell_and_cleans_up(
    sample_config: ServerConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: dict[str, object] = {}

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        observed["cmd"] = cmd
        observed["shell"] = kwargs.get("shell")
        # Extract vars file path and verify restrictive permissions while running
        vars_arg = next(a for a in cmd if a.startswith("@"))
        vars_path = Path(vars_arg[1:])
        observed["vars_path"] = vars_path
        observed["vars_exists_during_run"] = vars_path.is_file()
        observed["vars_mode"] = stat.S_IMODE(os.stat(vars_path).st_mode)
        observed["dir_mode"] = stat.S_IMODE(os.stat(vars_path.parent).st_mode)

        proc = MagicMock()
        proc.stdout = iter(
            [
                "TASK [Gathering Facts] ***\n",
                "ok: [localhost]\n",
                "PLAY RECAP ***\n",
                "localhost : ok=5 changed=2 unreachable=0 failed=0 skipped=1 rescued=0 ignored=0\n",
            ]
        )
        proc.communicate.return_value = ("", "")
        proc.returncode = 0
        return proc

    monkeypatch.setattr("serversetup.executor.subprocess.Popen", fake_popen)

    executor = AnsibleExecutor(ansible_playbook_path="/usr/bin/ansible-playbook")
    result = executor.execute(sample_config, check_mode=True)

    assert result.success is True
    assert result.check_mode is True
    assert result.task_counts["ok"] == 5
    assert result.task_counts["changed"] == 2
    assert observed["shell"] is False
    assert observed["vars_exists_during_run"] is True
    assert observed["vars_mode"] == 0o600
    assert observed["dir_mode"] == 0o700
    # Temp directory and file MUST be deleted after execution
    assert not Path(str(observed["vars_path"])).exists()
    assert not Path(str(observed["vars_path"])).parent.exists()


def test_execute_handles_nonzero_exit_cleanly(
    sample_config: ServerConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        proc = MagicMock()
        proc.stdout = iter(["fatal: [localhost]: FAILED!\n"])
        proc.communicate.return_value = ("", "boom")
        proc.returncode = 2
        return proc

    monkeypatch.setattr("serversetup.executor.subprocess.Popen", fake_popen)
    executor = AnsibleExecutor(ansible_playbook_path="/usr/bin/ansible-playbook")
    result = executor.execute(sample_config)
    assert result.success is False
    assert result.return_code == 2
    assert result.error_message is not None

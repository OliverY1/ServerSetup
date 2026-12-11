"""Unit tests for ExecutionEngine, static planning, and prerequisite checks."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from serversetup.config import ServerConfig
from serversetup.detector import SystemInfo
from serversetup.engine import ExecutionEngine, build_plan, check_execution_prerequisites
from serversetup.exceptions import CompatibilityError, ExecutionError, PrivilegeError
from serversetup.executor import ExecutionResult
from serversetup.terminal import TerminalUI


def test_build_plan_includes_all_enabled_modules(sample_config: ServerConfig) -> None:
    items = build_plan(sample_config, active_ssh_port=22)
    modules_seen = {mod for mod, _, _ in items}
    assert modules_seen == {
        "system",
        "users",
        "ssh",
        "firewall",
        "fail2ban",
        "docker",
        "updates",
        "monitoring",
        "backups",
    }


def test_build_plan_filtered_with_only(sample_config: ServerConfig) -> None:
    items = build_plan(sample_config, only_modules=["ssh", "firewall"])
    modules_seen = {mod for mod, _, _ in items}
    assert modules_seen == {"ssh", "firewall"}


def test_build_plan_empty_config() -> None:
    items = build_plan(ServerConfig())
    assert len(items) == 1
    assert items[0][0] == "none"


def test_prerequisites_reject_unsupported_os(unsupported_system: SystemInfo) -> None:
    with pytest.raises(CompatibilityError):
        check_execution_prerequisites(unsupported_system)


def test_prerequisites_reject_nonroot(supported_system_nonroot: SystemInfo) -> None:
    with pytest.raises(PrivilegeError, match="Root privileges"):
        check_execution_prerequisites(supported_system_nonroot)


def test_prerequisites_reject_missing_ansible(supported_system_root: SystemInfo) -> None:
    no_ansible = SystemInfo(**supported_system_root.__dict__)
    no_ansible.ansible_available = False
    with pytest.raises(ExecutionError, match="ansible-playbook"):
        check_execution_prerequisites(no_ansible)


def test_execution_engine_runs_executor_and_summarizes(
    sample_config: ServerConfig,
    supported_system_root: SystemInfo,
    test_ui: TerminalUI,
) -> None:
    mock_executor = MagicMock()
    mock_executor.execute.return_value = ExecutionResult(
        success=True,
        return_code=0,
        check_mode=False,
        command=["ansible-playbook"],
        duration_seconds=1.25,
        stdout="",
        stderr="",
        task_counts={"ok": 10, "changed": 3, "failed": 0},
    )
    engine = ExecutionEngine(test_ui, executor=mock_executor)
    res = engine.run(sample_config, supported_system_root, check_mode=False)
    assert res.success is True
    mock_executor.execute.assert_called_once()
    rendered = test_ui.console.export_text()
    assert "SUCCEEDED" in rendered
    assert "Rollback notice" in rendered

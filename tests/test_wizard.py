"""Unit tests for the interactive wizard navigation and module flows."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from serversetup.config import load_config_file
from serversetup.detector import SSHInspection, SystemInfo
from serversetup.exceptions import UserCancelledError
from serversetup.terminal import TerminalUI
from serversetup.wizard import ConfigurationWizard


class ScriptedUI(TerminalUI):
    """Deterministic test double for TerminalUI prompts."""

    def __init__(self, answers: list[Any]) -> None:
        super().__init__(no_color=True)
        self._answers: Iterator[Any] = iter(answers)

    def _next(self) -> Any:
        try:
            return next(self._answers)
        except StopIteration as exc:
            raise AssertionError("ScriptedUI ran out of scripted answers.") from exc

    def ask_select(self, message: str, choices: Any, *, default: Any = None) -> Any:
        return self._next()

    def ask_confirm(self, message: str, *, default: bool = True) -> bool:
        return bool(self._next())

    def ask_text(self, message: str, *, default: str = "", validate: Any = None) -> str:
        val = str(self._next())
        if validate is not None:
            res = validate(val)
            assert res is True, f"Scripted input '{val}' failed validation: {res}"
        return val

    def ask_checkbox(self, message: str, choices: Any) -> list[Any]:
        return list(self._next())


def test_wizard_full_flow_with_back_details_save_and_exit(
    supported_system_root: SystemInfo,
    tmp_path: Path,
) -> None:
    save_file = tmp_path / "wizard-out.yml"
    answers = [
        # Starting point: fresh
        "fresh",
        # Step 1 (system): learn more -> configure
        "details",
        "configure",
        True,  # change hostname
        "app-01",  # hostname
        "UTC",  # timezone
        False,  # locale
        True,  # apt update
        False,  # apt upgrade
        # Step 2 (users): go back -> step 1 keep -> step 2 skip
        "back",
        "keep",
        "skip",
        # Step 3 (ssh): configure
        "configure",
        True,  # pubkey auth
        False,  # disable password auth? No
        False,  # permit root login = no
        False,  # change port? No
        # Step 4 (firewall): configure
        "configure",
        "deny",  # default incoming
        True,  # allow HTTP
        True,  # allow HTTPS
        False,  # custom ports
        # Step 5 (docker): skip
        "skip",
        # Step 6 (updates): configure
        "configure",
        "1",  # interval days
        True,  # autoremove
        False,  # auto reboot
        # Review loop: preview -> save -> exit
        "preview",
        "save",
        str(save_file),
        "exit",
    ]
    ui = ScriptedUI(answers)
    wizard = ConfigurationWizard(ui, supported_system_root)
    result = wizard.run()

    assert result.action == "exit"
    assert result.saved_path == save_file
    assert save_file.is_file()

    saved_cfg = load_config_file(save_file)
    assert saved_cfg.system.hostname == "app-01"
    assert saved_cfg.ssh.enabled is True
    assert saved_cfg.ssh.password_authentication is True
    assert saved_cfg.firewall.enabled is True
    assert saved_cfg.firewall.allow_http is True
    assert saved_cfg.firewall.allow_https is True
    assert saved_cfg.docker.enabled is False
    assert saved_cfg.updates.automatic_security_updates is True


def test_wizard_cancel_raises_safely(supported_system_root: SystemInfo) -> None:
    ui = ScriptedUI(["fresh", "cancel"])
    wizard = ConfigurationWizard(ui, supported_system_root)
    with pytest.raises(UserCancelledError):
        wizard.run()


def test_wizard_ssh_lockout_guard_keeps_password_when_no_keys(
    supported_system_root: SystemInfo,
) -> None:
    no_keys_sys = SystemInfo(**supported_system_root.__dict__)
    no_keys_sys.ssh_inspection = SSHInspection(authorized_keys_found=False)

    answers = [
        "fresh",
        "skip",  # system
        "skip",  # users
        "configure",  # ssh
        True,  # pubkey auth
        True,  # wants to disable password auth
        "keep",  # chooses recommended "keep password auth" after warning
        False,  # root login no
        False,  # change port no
        "skip",  # firewall
        "skip",  # docker
        "skip",  # updates
        "exit",  # review exit
    ]
    ui = ScriptedUI(answers)
    result = ConfigurationWizard(ui, no_keys_sys).run()
    assert result.config.ssh.enabled is True
    assert result.config.ssh.password_authentication is True
    assert result.config.ssh.allow_password_disable_without_key_check is False


def test_wizard_users_docker_and_custom_ports(
    supported_system_root: SystemInfo,
    sample_pubkey: str,
    tmp_path: Path,
) -> None:
    pub_file = tmp_path / "id_ed25519.pub"
    pub_file.write_text(sample_pubkey + "\n", encoding="utf-8")

    answers = [
        "fresh",
        "skip",  # system
        # users: configure one user with pubkey loaded from file
        "configure",
        "deploy",
        True,  # sudo
        "adm,www-data",
        True,  # add SSH key
        "Load from a local .pub file path",
        str(pub_file),
        False,  # another key? No
        False,  # another user? No
        # ssh: configure with password disabled (verified key exists in users!) + custom port
        "configure",
        True,  # pubkey auth
        True,  # disable password auth (now safe because deploy has key!)
        "prohibit-password",
        True,  # change port
        "2222",
        # firewall: configure with custom ports
        "configure",
        "deny",
        False,  # http
        True,  # https
        True,  # custom ports
        "8080/tcp, 51820/udp",
        # docker: configure and add deploy user
        "configure",
        True,  # compose
        True,  # enable service
        True,  # add users to docker group
        ["deploy"],  # checkbox selection
        "",  # no extra users
        # updates: skip
        "skip",
        # review: apply -> confirm yes
        "apply",
        True,
    ]
    ui = ScriptedUI(answers)
    result = ConfigurationWizard(ui, supported_system_root).run()

    assert result.action == "apply"
    assert len(result.config.users) == 1
    assert result.config.users[0].username == "deploy"
    assert result.config.users[0].groups == ["adm", "www-data"]
    assert result.config.users[0].ssh_authorized_keys == [sample_pubkey]
    assert result.config.ssh.port == 2222
    assert result.config.ssh.password_authentication is False
    assert result.config.ssh.permit_root_login == "prohibit-password"
    assert result.config.firewall.allowed_ports == [8080, "51820/udp"]
    assert result.config.docker.enabled is True
    assert result.config.docker.docker_users == ["deploy"]

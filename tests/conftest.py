"""Shared pytest fixtures for ServerSetup test suite."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from rich.console import Console

from serversetup.config import (
    BackupsConfig,
    DockerConfig,
    Fail2banConfig,
    FirewallConfig,
    MonitoringConfig,
    ServerConfig,
    SSHConfig,
    SystemConfig,
    UpdatesConfig,
    UserSpec,
)
from serversetup.detector import SSHInspection, SystemInfo
from serversetup.terminal import TerminalUI

SAMPLE_PUBKEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl "
    "admin@example.com"
)


@pytest.fixture
def sample_pubkey() -> str:
    return SAMPLE_PUBKEY


@pytest.fixture
def supported_system_root() -> SystemInfo:
    return SystemInfo(
        os_id="debian",
        os_name="Debian GNU/Linux",
        os_version="13",
        os_codename="trixie",
        pretty_name="Debian GNU/Linux 13 (trixie)",
        architecture="x86_64",
        package_manager="apt",
        is_root=True,
        has_sudo=True,
        ansible_available=True,
        ansible_version="2.18.0",
        ansible_playbook_path="/usr/bin/ansible-playbook",
        internet_connected=True,
        is_supported=True,
        compatibility_reason="Supported (Debian 13 (Trixie))",
        hostname="test-server",
        timezone="UTC",
        ufw_installed=False,
        docker_installed=False,
        ssh_inspection=SSHInspection(
            sshd_installed=True,
            sshd_config_exists=True,
            active_ssh_connection=True,
            active_ssh_port=22,
            configured_port=22,
            authorized_keys_found=True,
            authorized_keys_paths=["/root/.ssh/authorized_keys"],
        ),
    )


@pytest.fixture
def supported_system_nonroot(supported_system_root: SystemInfo) -> SystemInfo:
    info = SystemInfo(**supported_system_root.__dict__)
    info.is_root = False
    return info


@pytest.fixture
def unsupported_system() -> SystemInfo:
    return SystemInfo(
        os_id="fedora",
        os_name="Fedora Linux",
        os_version="40",
        os_codename="",
        pretty_name="Fedora Linux 40",
        architecture="x86_64",
        package_manager=None,
        is_root=True,
        has_sudo=True,
        ansible_available=True,
        ansible_version="2.18.0",
        ansible_playbook_path="/usr/bin/ansible-playbook",
        internet_connected=True,
        is_supported=False,
        compatibility_reason="Unsupported operating system 'fedora 40'.",
        hostname="fedora-box",
        timezone="UTC",
        ufw_installed=False,
        docker_installed=False,
        ssh_inspection=SSHInspection(),
    )


@pytest.fixture
def sample_config() -> ServerConfig:
    return ServerConfig(
        version="1",
        system=SystemConfig(
            enabled=True,
            hostname="web-01",
            timezone="Europe/Stockholm",
            locale="en_US.UTF-8",
            update_package_index=True,
            upgrade_packages=False,
            configure_swap=False,
            apply_sysctl_hardening=True,
        ),
        ssh=SSHConfig(
            enabled=True,
            port=22,
            pubkey_authentication=True,
            password_authentication=False,
            permit_root_login=False,
        ),
        firewall=FirewallConfig(
            enabled=True,
            default_incoming="deny",
            default_outgoing="allow",
            allow_ssh=True,
            allow_http=True,
            allow_https=True,
            allowed_ports=[8080, "51820/udp"],
        ),
        fail2ban=Fail2banConfig(
            enabled=True,
            bantime="1h",
            maxretry=5,
        ),
        docker=DockerConfig(
            enabled=True,
            install_compose_plugin=True,
            enable_service=True,
            docker_users=["admin"],
        ),
        users=[
            UserSpec(
                username="admin",
                sudo=True,
                groups=["adm"],
                ssh_authorized_keys=[SAMPLE_PUBKEY],
            )
        ],
        updates=UpdatesConfig(
            enabled=True,
            automatic_security_updates=True,
            automatic_reboot=False,
        ),
        monitoring=MonitoringConfig(
            enabled=True,
            install_node_exporter=True,
            node_exporter_listen_address="127.0.0.1:9100",
            journald_max_use="500M",
        ),
        backups=BackupsConfig(
            enabled=True,
            source_paths=["/etc", "/home"],
            repository="/var/backups/restic",
            password_file="/etc/serversetup/restic-password",
            schedule="daily",
        ),
    )


@pytest.fixture
def test_ui() -> TerminalUI:
    console = Console(record=True, no_color=True, width=100)
    return TerminalUI(no_color=True, console=console)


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


@pytest.fixture
def make_scripted_ui() -> Callable[[list[Any]], ScriptedUI]:
    return ScriptedUI

"""Shared pytest fixtures for ServerSetup test suite."""

from __future__ import annotations

import pytest
from rich.console import Console

from serversetup.config import (
    DockerConfig,
    FirewallConfig,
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
    )


@pytest.fixture
def test_ui() -> TerminalUI:
    console = Console(record=True, no_color=True, width=100)
    return TerminalUI(no_color=True, console=console)

"""Interactive configuration modules for ServerSetup."""

from __future__ import annotations

from serversetup.modules.base import ConfigModule
from serversetup.modules.docker import DockerModule
from serversetup.modules.firewall import FirewallModule
from serversetup.modules.ssh import SSHModule
from serversetup.modules.system import SystemModule
from serversetup.modules.updates import UpdatesModule
from serversetup.modules.users import UsersModule


def get_default_modules() -> list[ConfigModule]:
    """Return the ordered list of configuration modules for the wizard."""
    return [
        SystemModule(),
        UsersModule(),
        SSHModule(),
        FirewallModule(),
        DockerModule(),
        UpdatesModule(),
    ]


__all__ = [
    "ConfigModule",
    "DockerModule",
    "FirewallModule",
    "SSHModule",
    "SystemModule",
    "UpdatesModule",
    "UsersModule",
    "get_default_modules",
]

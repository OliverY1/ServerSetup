"""Interactive configuration modules for ServerSetup."""

from __future__ import annotations

from serversetup.modules.backups import BackupsModule
from serversetup.modules.base import ConfigModule
from serversetup.modules.docker import DockerModule
from serversetup.modules.fail2ban import Fail2banModule
from serversetup.modules.firewall import FirewallModule
from serversetup.modules.monitoring import MonitoringModule
from serversetup.modules.ssh import SSHModule
from serversetup.modules.system import SystemModule
from serversetup.modules.updates import UpdatesModule
from serversetup.modules.users import UsersModule


def get_default_modules() -> list[ConfigModule]:
    """Return the ordered list of all ServerSetup configuration modules."""
    return [
        SystemModule(),
        UsersModule(),
        SSHModule(),
        FirewallModule(),
        Fail2banModule(),
        DockerModule(),
        UpdatesModule(),
        MonitoringModule(),
        BackupsModule(),
    ]


def get_core_modules() -> list[ConfigModule]:
    """Return the core baseline modules prompted sequentially in the wizard."""
    return [mod for mod in get_default_modules() if mod.is_core]


def get_extra_modules() -> list[ConfigModule]:
    """Return optional extra modules offered via the wizard extras picker."""
    return [mod for mod in get_default_modules() if not mod.is_core]


__all__ = [
    "BackupsModule",
    "ConfigModule",
    "DockerModule",
    "Fail2banModule",
    "FirewallModule",
    "MonitoringModule",
    "SSHModule",
    "SystemModule",
    "UpdatesModule",
    "UsersModule",
    "get_core_modules",
    "get_default_modules",
    "get_extra_modules",
]

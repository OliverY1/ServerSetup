"""Base interface for interactive ServerSetup configuration modules."""

from __future__ import annotations

from abc import ABC, abstractmethod

from serversetup.config import ServerConfig
from serversetup.detector import SystemInfo
from serversetup.terminal import TerminalUI


class ConfigModule(ABC):
    """Abstract base class for an interactive configuration module."""

    key: str
    title: str
    prompt_question: str
    short_description: str
    detailed_description: str
    is_core: bool = True

    @abstractmethod
    def is_enabled(self, config: ServerConfig) -> bool:
        """Return True if this module currently has configuration enabled."""

    @abstractmethod
    def disable(self, config: ServerConfig) -> None:
        """Disable this module in `config` without touching the host system."""

    def disabled_summary(self) -> str:
        """Return summary text shown when this module is disabled."""
        return "No changes"

    @abstractmethod
    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        """Return a concise single-line summary for the configuration review table."""

    @abstractmethod
    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        """Return static (module, action, details) rows for `serversetup plan`."""

    @abstractmethod
    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        """Guide the user one question at a time to configure this module."""

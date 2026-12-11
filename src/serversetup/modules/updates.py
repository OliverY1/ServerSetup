"""Automatic Security Updates configuration module."""

from __future__ import annotations

from serversetup.config import ServerConfig
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI


def _validate_days_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned.isdigit():
        return "Enter a whole number of days between 1 and 30."
    days = int(cleaned)
    if not 1 <= days <= 30:
        return "Interval must be between 1 and 30 days."
    return True


class UpdatesModule(ConfigModule):
    """Interactive module for configuring unattended-upgrades security updates."""

    key = "updates"
    title = "Automatic Security Updates"
    prompt_question = "Would you like to enable automatic security updates?"
    is_core = True
    short_description = (
        "Install and configure unattended-upgrades to apply OS security patches "
        "automatically while avoiding unexpected reboots."
    )
    detailed_description = (
        "Configures Debian/Ubuntu unattended-upgrades cleanly:\n"
        "  • Installs unattended-upgrades and apt-listchanges.\n"
        "  • Enables automated security origin patching on a configurable daily schedule.\n"
        "  • Disables automatic reboots by default so production workloads are not "
        "interrupted unexpectedly.\n"
        "  • Optionally cleans unused package dependencies and old cached packages."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return config.updates.enabled and config.updates.automatic_security_updates

    def disable(self, config: ServerConfig) -> None:
        config.updates.enabled = False
        config.updates.automatic_security_updates = False

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        return (
            f"security updates every {config.updates.unattended_upgrade_interval}d, "
            f"auto-reboot={'yes' if config.updates.automatic_reboot else 'no'}"
        )

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        return [
            (self.key, "Install unattended-upgrades", "unattended-upgrades, apt-listchanges"),
            (
                self.key,
                "Configure security updates",
                f"interval={config.updates.unattended_upgrade_interval}d, "
                f"auto-reboot={'yes' if config.updates.automatic_reboot else 'no'}, "
                f"autoremove={'yes' if config.updates.remove_unused_dependencies else 'no'}",
            ),
        ]

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        config.updates.enabled = True
        config.updates.automatic_security_updates = True

        interval_str = ui.ask_text(
            "How often should security updates run (in days, 1-30)?",
            default=str(config.updates.unattended_upgrade_interval),
            validate=_validate_days_input,
        ).strip()
        interval = int(interval_str)
        config.updates.update_package_lists_interval = interval
        config.updates.unattended_upgrade_interval = interval

        config.updates.remove_unused_dependencies = ui.ask_confirm(
            "Automatically remove unused package dependencies after updates?",
            default=config.updates.remove_unused_dependencies,
        )

        config.updates.automatic_reboot = ui.ask_confirm(
            "Allow automatic reboots when kernel/security updates require one? "
            "(No is recommended to prevent unexpected downtime)",
            default=False,
        )

"""Basic System Configuration module."""

from __future__ import annotations

from zoneinfo import available_timezones

from serversetup.config import HOSTNAME_LABEL_RE, LOCALE_RE, ServerConfig
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI

COMMON_TIMEZONES = [
    "UTC",
    "Europe/Stockholm",
    "Europe/London",
    "Europe/Berlin",
    "America/New_York",
    "America/Chicago",
    "America/Los_Angeles",
    "Asia/Tokyo",
    "Australia/Sydney",
    "Enter custom IANA timezone...",
    "Keep current timezone",
]


def _validate_hostname_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return "Hostname cannot be empty."
    if len(cleaned) > 253:
        return "Hostname must be 253 characters or fewer."
    for label in cleaned.split("."):
        if not HOSTNAME_LABEL_RE.match(label):
            return (
                "Use letters, digits, hyphens, and dots only (e.g. web-01 or server.example.com)."
            )
    return True


def _validate_timezone_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return "Timezone cannot be empty."
    tz_set = available_timezones()
    if tz_set and cleaned not in tz_set:
        return f"Unknown IANA timezone '{cleaned}'. Example: UTC or Europe/Stockholm."
    return True


def _validate_locale_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return True
    if not LOCALE_RE.match(cleaned):
        return "Invalid locale format. Example: en_US.UTF-8."
    return True


class SystemModule(ConfigModule):
    """Interactive module for hostname, timezone, locale, and APT maintenance."""

    key = "system"
    title = "Basic System Configuration"
    prompt_question = (
        "Would you like to configure basic system settings (hostname, timezone, updates)?"
    )
    is_core = True
    short_description = (
        "Configure the server hostname, timezone, locale, and whether to refresh "
        "APT package indexes or upgrade installed packages."
    )
    detailed_description = (
        "Sets foundational Linux system settings without overwriting existing values "
        "unless you request changes:\n"
        "  • Hostname: Configures the machine name via systemd/hostname.\n"
        "  • Timezone: Sets the system timezone using IANA names (e.g. UTC).\n"
        "  • Locale: Generates and configures the requested UTF-8 system locale.\n"
        "  • Package index: Refreshes APT metadata (apt-get update).\n"
        "  • Package upgrade: Optionally applies available safe package upgrades.\n"
        "  • Swap & sysctl: Optionally creates a swapfile and applies conservative "
        "kernel/network hardening."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return config.system.enabled

    def disable(self, config: ServerConfig) -> None:
        config.system.enabled = False

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        parts = []
        if config.system.hostname:
            parts.append(f"hostname={config.system.hostname}")
        if config.system.timezone:
            parts.append(f"timezone={config.system.timezone}")
        if config.system.locale:
            parts.append(f"locale={config.system.locale}")
        parts.append(f"apt-update={'yes' if config.system.update_package_index else 'no'}")
        parts.append(f"apt-upgrade={'yes' if config.system.upgrade_packages else 'no'}")
        if config.system.configure_swap:
            parts.append(f"swap={config.system.swap_size_mb}MiB")
        if config.system.apply_sysctl_hardening:
            parts.append("sysctl=hardened")
        return ", ".join(parts)

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        items: list[tuple[str, str, str]] = []
        if config.system.hostname:
            items.append((self.key, "Set hostname", config.system.hostname))
        if config.system.timezone:
            items.append((self.key, "Set timezone", config.system.timezone))
        if config.system.locale:
            items.append((self.key, "Configure locale", config.system.locale))
        if config.system.update_package_index:
            items.append((self.key, "Update APT cache", "apt-get update (idempotent)"))
        if config.system.upgrade_packages:
            items.append((self.key, "Upgrade packages", "apt-get safe upgrade"))
        if config.system.configure_swap:
            items.append(
                (
                    self.key,
                    "Configure swapfile",
                    f"/swapfile ({config.system.swap_size_mb} MiB, only if no swap active)",
                )
            )
        if config.system.apply_sysctl_hardening:
            items.append(
                (
                    self.key,
                    "Apply sysctl hardening",
                    "/etc/sysctl.d/99-serversetup.conf (conservative network/kernel baseline)",
                )
            )
        return items

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        config.system.enabled = True

        current_host = config.system.hostname or system_info.hostname
        if ui.ask_confirm(
            f"Change system hostname? (current: {current_host})",
            default=bool(config.system.hostname),
        ):
            config.system.hostname = ui.ask_text(
                "Enter the new hostname:",
                default=current_host,
                validate=_validate_hostname_input,
            ).strip()
        else:
            config.system.hostname = None

        current_tz = config.system.timezone or system_info.timezone or "UTC"
        tz_choice = ui.ask_select(
            f"Select system timezone (current: {current_tz}):",
            choices=COMMON_TIMEZONES,
            default=current_tz if current_tz in COMMON_TIMEZONES else "Keep current timezone",
        )
        if tz_choice == "Keep current timezone":
            config.system.timezone = None
        elif tz_choice == "Enter custom IANA timezone...":
            config.system.timezone = ui.ask_text(
                "Enter IANA timezone (e.g. Europe/Paris):",
                default=current_tz,
                validate=_validate_timezone_input,
            ).strip()
        else:
            config.system.timezone = tz_choice

        if ui.ask_confirm(
            "Configure system locale (e.g. en_US.UTF-8)?",
            default=bool(config.system.locale),
        ):
            locale_val = ui.ask_text(
                "Enter locale (leave blank to keep current):",
                default=config.system.locale or "en_US.UTF-8",
                validate=_validate_locale_input,
            ).strip()
            config.system.locale = locale_val or None
        else:
            config.system.locale = None

        config.system.update_package_index = ui.ask_confirm(
            "Update APT package indexes before applying changes?",
            default=config.system.update_package_index,
        )
        config.system.upgrade_packages = ui.ask_confirm(
            "Upgrade installed packages during setup? (may restart services)",
            default=config.system.upgrade_packages,
        )

        if ui.ask_confirm(
            "Configure optional swapfile or kernel sysctl hardening?",
            default=(config.system.configure_swap or config.system.apply_sysctl_hardening),
        ):
            config.system.configure_swap = ui.ask_confirm(
                "Create a swapfile if no swap is currently active? (useful for small VPS hosts)",
                default=config.system.configure_swap,
            )
            if config.system.configure_swap:
                size_str = ui.ask_text(
                    "Swapfile size in MiB (256-32768):",
                    default=str(config.system.swap_size_mb),
                    validate=lambda v: (
                        True
                        if v.strip().isdigit() and 256 <= int(v.strip()) <= 32768
                        else "Enter an integer between 256 and 32768 MiB."
                    ),
                ).strip()
                config.system.swap_size_mb = int(size_str)

            config.system.apply_sysctl_hardening = ui.ask_confirm(
                "Apply conservative kernel/network sysctl hardening "
                "(/etc/sysctl.d/99-serversetup.conf)?",
                default=config.system.apply_sysctl_hardening,
            )
        else:
            config.system.configure_swap = False
            config.system.apply_sysctl_hardening = False

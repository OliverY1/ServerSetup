"""Fail2ban intrusion prevention configuration module."""

from __future__ import annotations

import ipaddress

import questionary

from serversetup.config import DURATION_RE, ServerConfig
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI


def _validate_duration(value: str) -> bool | str:
    cleaned = value.strip().lower()
    if not cleaned or not DURATION_RE.match(cleaned):
        return "Enter a duration like '10m', '1h', '24h', or seconds (e.g. '3600')."
    return True


def _validate_maxretry(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned.isdigit() or not 1 <= int(cleaned) <= 20:
        return "Enter a whole number between 1 and 20."
    return True


def _validate_ignore_ips(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return True
    for raw in cleaned.split(","):
        token = raw.strip()
        if not token:
            continue
        try:
            ipaddress.ip_network(token, strict=False)
        except ValueError:
            return f"Invalid IP address or CIDR '{token}'."
    return True


class Fail2banModule(ConfigModule):
    """Interactive module for configuring Fail2ban SSH brute-force protection."""

    key = "fail2ban"
    title = "Fail2ban Intrusion Prevention"
    prompt_question = "Would you like to configure Fail2ban brute-force protection?"
    is_core = False
    short_description = (
        "Install and configure Fail2ban using the systemd journal backend to "
        "automatically ban repeated failed SSH login attempts."
    )
    detailed_description = (
        "Protects SSH and other services against automated brute-force attacks:\n"
        "  • Installs fail2ban and python3-systemd for Debian 12/13 & Ubuntu 22.04/24.04.\n"
        "  • Deploys a managed jail drop-in (/etc/fail2ban/jail.d/10-serversetup.local).\n"
        "  • Automatically monitors your configured SSH port (including custom ports).\n"
        "  • Always preserves loopback (127.0.0.1/8, ::1) and any trusted management IPs "
        "in ignoreip."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return config.fail2ban.enabled

    def disable(self, config: ServerConfig) -> None:
        config.fail2ban.enabled = False

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        f2b_port = config.effective_ssh_port(active_ssh_port)
        return (
            f"sshd_jail={'on' if config.fail2ban.enable_sshd_jail else 'off'} "
            f"(port={f2b_port}), bantime={config.fail2ban.bantime}, "
            f"maxretry={config.fail2ban.maxretry}"
        )

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        f2b_port = config.effective_ssh_port(active_ssh_port)
        return [
            (self.key, "Install fail2ban", "fail2ban + python3-systemd"),
            (
                self.key,
                "Deploy jail configuration",
                f"/etc/fail2ban/jail.d/10-serversetup.local "
                f"(port={f2b_port}, bantime={config.fail2ban.bantime}, "
                f"maxretry={config.fail2ban.maxretry}, validated with fail2ban-client -t)",
            ),
        ]

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        config.fail2ban.enabled = True
        ssh_port = config.effective_ssh_port(system_info.ssh_inspection.active_ssh_port)
        ui.info(f"Fail2ban SSH jail will monitor TCP port {ssh_port} via systemd journald.")

        config.fail2ban.enable_sshd_jail = ui.ask_confirm(
            f"Enable the SSH brute-force protection jail (port {ssh_port})?",
            default=config.fail2ban.enable_sshd_jail,
        )

        ban_choice = ui.ask_select(
            "Select ban duration for repeated failed logins:",
            choices=[
                questionary.Choice("1 hour (Recommended)", value="1h"),
                questionary.Choice("10 minutes (Testing / gentle)", value="10m"),
                questionary.Choice("24 hours (Strict)", value="24h"),
                questionary.Choice("Enter custom duration...", value="custom"),
            ],
            default=config.fail2ban.bantime
            if config.fail2ban.bantime in ("1h", "10m", "24h")
            else "1h",
        )
        if ban_choice == "custom":
            config.fail2ban.bantime = (
                ui.ask_text(
                    "Enter ban duration (e.g. 30m, 6h, 7d):",
                    default=config.fail2ban.bantime,
                    validate=_validate_duration,
                )
                .strip()
                .lower()
            )
        else:
            config.fail2ban.bantime = ban_choice

        retry_str = ui.ask_text(
            "Maximum failed attempts before banning (1-20):",
            default=str(config.fail2ban.maxretry),
            validate=_validate_maxretry,
        ).strip()
        config.fail2ban.maxretry = int(retry_str)

        extra_default = ", ".join(
            ip for ip in config.fail2ban.ignore_ips if ip not in ("127.0.0.1/8", "::1")
        )
        if ui.ask_confirm(
            "Add trusted static IP addresses or CIDRs to Fail2ban ignoreip?",
            default=bool(extra_default),
        ):
            raw_ips = ui.ask_text(
                "Enter trusted IPs/CIDRs separated by commas (e.g. 203.0.113.5, 10.0.0.0/8):",
                default=extra_default,
                validate=_validate_ignore_ips,
            ).strip()
            ips = ["127.0.0.1/8", "::1"]
            for token in raw_ips.split(","):
                cleaned = token.strip()
                if cleaned and cleaned not in ips:
                    ips.append(cleaned)
            config.fail2ban.ignore_ips = ips
        else:
            config.fail2ban.ignore_ips = ["127.0.0.1/8", "::1"]

"""Firewall (UFW) configuration module."""

from __future__ import annotations

import questionary

from serversetup.config import ServerConfig, parse_port_spec
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI


def _validate_custom_ports_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return True
    for raw in cleaned.split(","):
        token = raw.strip()
        if not token:
            continue
        try:
            parse_port_spec(token)
        except ValueError as exc:
            return str(exc)
    return True


class FirewallModule(ConfigModule):
    """Interactive module for configuring UFW with strict SSH preservation."""

    key = "firewall"
    title = "Firewall (UFW)"
    prompt_question = "Would you like to configure a firewall (UFW)?"
    is_core = True
    short_description = (
        "Install and enable UFW with a deny-by-default incoming policy while "
        "guaranteeing that SSH access remains allowed before activation."
    )
    detailed_description = (
        "Configures the Uncomplicated Firewall (UFW) on Debian and Ubuntu:\n"
        "  • Installs UFW if it is not already present.\n"
        "  • Adds the SSH allow rule FIRST before setting default deny or enabling UFW.\n"
        "  • Preserves any active SSH session port if you are changing the SSH port.\n"
        "  • Optionally opens HTTP (80), HTTPS (443), and custom TCP/UDP ports.\n"
        "  • Displays the resulting firewall rules after execution."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return config.firewall.enabled

    def disable(self, config: ServerConfig) -> None:
        config.firewall.enabled = False

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        rules = config.firewall.effective_rules(
            ssh_port=config.effective_ssh_port(active_ssh_port),
            active_ssh_port=active_ssh_port,
        )
        ports_str = ", ".join(f"{r['port']}/{r['proto']}" for r in rules) or "none"
        return (
            f"in={config.firewall.default_incoming}, out={config.firewall.default_outgoing}, "
            f"allow=[{ports_str}]"
        )

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        ssh_port = config.effective_ssh_port(active_ssh_port)
        rules = config.firewall.effective_rules(
            ssh_port=ssh_port,
            active_ssh_port=active_ssh_port,
        )
        rules_text = ", ".join(f"{r['port']}/{r['proto']}" for r in rules) or "none"
        return [
            (self.key, "Install & backup UFW", "ufw package + /etc/ufw backups"),
            (self.key, "Allow ports BEFORE enable", rules_text),
            (
                self.key,
                "Set default policies & enable",
                f"incoming={config.firewall.default_incoming}, "
                f"outgoing={config.firewall.default_outgoing}",
            ),
        ]

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        config.firewall.enabled = True
        active_ssh_port = system_info.ssh_inspection.active_ssh_port
        ssh_port = config.effective_ssh_port(active_ssh_port)

        port_msg = f"SSH port {ssh_port}/tcp will be allowed BEFORE enabling UFW."
        if active_ssh_port and active_ssh_port != ssh_port:
            port_msg += (
                f"\nYour active SSH session port ({active_ssh_port}/tcp) will also remain allowed."
            )
        ui.show_notice_panel("SSH Connectivity Safeguard", port_msg, style="green")

        config.firewall.allow_ssh = True
        config.firewall.default_incoming = ui.ask_select(
            "Select default incoming traffic policy:",
            choices=[
                questionary.Choice(
                    "deny — Drop unsolicited incoming connections (Recommended)", value="deny"
                ),
                questionary.Choice(
                    "reject — Actively reject unsolicited connections", value="reject"
                ),
            ],
            default=config.firewall.default_incoming
            if config.firewall.default_incoming in ("deny", "reject")
            else "deny",
        )
        config.firewall.default_outgoing = "allow"

        config.firewall.allow_http = ui.ask_confirm(
            "Allow incoming HTTP traffic (port 80/tcp)?",
            default=config.firewall.allow_http,
        )
        config.firewall.allow_https = ui.ask_confirm(
            "Allow incoming HTTPS traffic (port 443/tcp)?",
            default=config.firewall.allow_https,
        )

        existing_custom = ", ".join(str(p) for p in config.firewall.allowed_ports)
        if ui.ask_confirm(
            "Allow additional custom ports?",
            default=bool(config.firewall.allowed_ports),
        ):
            raw_ports = ui.ask_text(
                "Enter custom ports separated by commas (e.g. 8080/tcp, 51820/udp):",
                default=existing_custom,
                validate=_validate_custom_ports_input,
            ).strip()
            parsed: list[int | str] = []
            for token in raw_ports.split(","):
                item = token.strip()
                if not item:
                    continue
                port_num, proto = parse_port_spec(item)
                parsed.append(port_num if proto == "tcp" else f"{port_num}/{proto}")
            config.firewall.allowed_ports = parsed
        else:
            config.firewall.allowed_ports = []

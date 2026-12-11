"""Monitoring and observability configuration module."""

from __future__ import annotations

import questionary

from serversetup.config import (
    SIZE_UNIT_RE,
    ServerConfig,
    is_loopback_listen_host,
    parse_listen_address,
)
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI


def _validate_listen_input(value: str) -> bool | str:
    try:
        parse_listen_address(value)
    except ValueError as exc:
        return str(exc)
    return True


def _validate_journald_size(value: str) -> bool | str:
    cleaned = value.strip().upper()
    if not cleaned:
        return True
    if not SIZE_UNIT_RE.match(cleaned):
        return "Enter a systemd size such as '200M', '500M', or '1G'."
    return True


class MonitoringModule(ConfigModule):
    """Interactive module for node_exporter, journald caps, and local diagnostic tools."""

    key = "monitoring"
    title = "Monitoring and Observability"
    prompt_question = "Would you like to install monitoring tools?"
    is_core = False
    short_description = (
        "Install Prometheus node_exporter (loopback-only by default), cap systemd "
        "journal disk usage, and optionally install lightweight diagnostic CLI tools."
    )
    detailed_description = (
        "Provides low-overhead server observability using official distribution packages:\n"
        "  • Prometheus node_exporter: Bound to 127.0.0.1:9100 by default so metrics are "
        "never exposed unauthenticated to the public internet.\n"
        "  • systemd-journald retention cap: Prevents system logs from filling root disk.\n"
        "  • Optional CLI tools: Installs htop, iotop, ncdu, and sysstat for live debugging."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return config.monitoring.enabled

    def disable(self, config: ServerConfig) -> None:
        config.monitoring.enabled = False

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        mon_parts = []
        if config.monitoring.install_node_exporter:
            mon_parts.append(f"node_exporter={config.monitoring.node_exporter_listen_address}")
        if config.monitoring.journald_max_use:
            mon_parts.append(f"journald={config.monitoring.journald_max_use}")
        if config.monitoring.install_cli_tools:
            mon_parts.append("cli-tools=yes")
        return ", ".join(mon_parts) or "Configured"

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        items: list[tuple[str, str, str]] = []
        if config.monitoring.install_node_exporter:
            items.append(
                (
                    self.key,
                    "Install node_exporter",
                    f"prometheus-node-exporter listening on "
                    f"{config.monitoring.node_exporter_listen_address}",
                )
            )
        if config.monitoring.journald_max_use:
            items.append(
                (
                    self.key,
                    "Cap journald disk usage",
                    f"/etc/systemd/journald.conf.d/10-serversetup.conf "
                    f"(SystemMaxUse={config.monitoring.journald_max_use})",
                )
            )
        if config.monitoring.install_cli_tools:
            items.append((self.key, "Install diagnostic tools", "htop, iotop, ncdu, sysstat"))
        return items

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        config.monitoring.enabled = True

        config.monitoring.install_node_exporter = ui.ask_confirm(
            "Install Prometheus node_exporter (bound to 127.0.0.1:9100 by default)?",
            default=config.monitoring.install_node_exporter,
        )

        if config.monitoring.install_node_exporter:
            bind_choice = ui.ask_select(
                "Select listen address for Prometheus node_exporter:",
                choices=[
                    questionary.Choice(
                        "127.0.0.1:9100 — Loopback only (Recommended; scrape via SSH/VPN/proxy)",
                        value="127.0.0.1:9100",
                    ),
                    questionary.Choice("Custom host:port...", value="custom"),
                ],
                default="127.0.0.1:9100"
                if config.monitoring.node_exporter_listen_address == "127.0.0.1:9100"
                else "custom",
            )
            if bind_choice == "custom":
                addr = ui.ask_text(
                    "Enter node_exporter listen address (e.g. 127.0.0.1:9100 or 10.0.0.5:9100):",
                    default=config.monitoring.node_exporter_listen_address,
                    validate=_validate_listen_input,
                ).strip()
                host, port = parse_listen_address(addr)
                config.monitoring.node_exporter_listen_address = f"{host}:{port}"
                if not is_loopback_listen_host(host):
                    ui.warning(
                        "node_exporter has no built-in authentication. Restrict access with "
                        "UFW or a private network."
                    )
            else:
                config.monitoring.node_exporter_listen_address = "127.0.0.1:9100"

        if ui.ask_confirm(
            "Configure a systemd-journald disk usage limit (e.g. 500M)?",
            default=bool(config.monitoring.journald_max_use),
        ):
            size_val = (
                ui.ask_text(
                    "Maximum journald disk usage (e.g. 200M, 500M, 1G):",
                    default=config.monitoring.journald_max_use or "500M",
                    validate=_validate_journald_size,
                )
                .strip()
                .upper()
            )
            config.monitoring.journald_max_use = size_val or None
        else:
            config.monitoring.journald_max_use = None

        config.monitoring.install_cli_tools = ui.ask_confirm(
            "Install lightweight diagnostic CLI tools (htop, iotop, ncdu, sysstat)?",
            default=config.monitoring.install_cli_tools,
        )

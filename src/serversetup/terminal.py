"""Rich terminal rendering and safe Questionary prompt helpers."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from typing import Any

import questionary
from prompt_toolkit.styles import Style
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from serversetup import __version__
from serversetup.config import ServerConfig, dump_config_yaml
from serversetup.detector import SystemInfo
from serversetup.exceptions import UserCancelledError
from serversetup.validation import ValidationReport

PROMPT_STYLE = Style.from_dict(
    {
        "qmark": "fg:#00afaf bold",
        "question": "bold",
        "answer": "fg:#00af5f bold",
        "pointer": "fg:#00afaf bold",
        "highlighted": "fg:#00afaf bold",
        "selected": "fg:#00af5f",
        "instruction": "fg:#808080",
    }
)


class TerminalUI:
    """Consistent, accessible terminal interface built on Rich and Questionary."""

    def __init__(self, *, no_color: bool = False, console: Console | None = None) -> None:
        env_no_color = bool(os.environ.get("NO_COLOR"))
        self.no_color = no_color or env_no_color
        self.console = console or Console(no_color=self.no_color, highlight=False)
        self._q_style = None if self.no_color else PROMPT_STYLE

    def blank_line(self) -> None:
        self.console.print()

    def info(self, message: str) -> None:
        self.console.print(f"[cyan]\\[i][/cyan] {message}")

    def success(self, message: str) -> None:
        self.console.print(f"[green]\\[OK][/green] {message}")

    def warning(self, message: str) -> None:
        self.console.print(f"[yellow]\\[WARN][/yellow] {message}")

    def error(self, message: str) -> None:
        self.console.print(f"[bold red]\\[ERROR][/bold red] {message}")

    def show_welcome(self, system_info: SystemInfo) -> None:
        """Render the ServerSetup welcome banner with detected host summary."""
        lines = Text()
        lines.append("SERVERSETUP\n", style="bold cyan")
        lines.append("Interactive Linux Server Configuration\n\n", style="bold")
        lines.append(f"Version: {__version__}\n\n", style="dim")
        lines.append(f"Detected system: {system_info.display_os}\n")
        lines.append(f"Architecture: {system_info.architecture}\n")
        if system_info.is_supported:
            lines.append("Compatibility: Supported\n", style="green")
        else:
            lines.append("Compatibility: Unsupported (planning/export only)\n", style="yellow")
        lines.append("\nLet's configure your server.")

        self.console.print(
            Panel(
                lines,
                border_style="cyan",
                box=box.ROUNDED,
                padding=(1, 2),
            )
        )
        self.blank_line()

    def show_module_header(
        self,
        step: int,
        total: int,
        title: str,
        description: str,
    ) -> None:
        """Render a clear step banner for a configuration module."""
        header = Text()
        header.append(f"Step {step} of {total} — ", style="dim")
        header.append(title, style="bold cyan")
        self.console.print(
            Panel(
                description,
                title=header,
                title_align="left",
                border_style="blue",
                box=box.ROUNDED,
                padding=(0, 2),
            )
        )

    def show_module_details(self, title: str, details: str) -> None:
        """Render an expanded explanation panel when requested by the user."""
        self.console.print(
            Panel(
                details.strip(),
                title=f"Details — {title}",
                title_align="left",
                border_style="dim",
                box=box.SIMPLE,
                padding=(0, 2),
            )
        )

    def show_notice_panel(self, title: str, body: str, *, style: str = "yellow") -> None:
        """Render an attention panel for security notices or critical warnings."""
        self.console.print(
            Panel(
                body.strip(),
                title=title,
                title_align="left",
                border_style=style,
                box=box.ROUNDED,
                padding=(0, 2),
            )
        )

    def show_system_info(self, info: SystemInfo) -> None:
        """Render full OS and environment detection table for `serversetup detect`."""
        table = Table(
            title="System Detection Report",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("Property", style="bold")
        table.add_column("Value")
        table.add_column("Status")

        compat_status = (
            "[green]SUPPORTED[/green]" if info.is_supported else "[red]UNSUPPORTED[/red]"
        )
        pkg_status = "[green]OK[/green]" if info.package_manager == "apt" else "[red]MISSING[/red]"
        priv_status = (
            "[green]ROOT[/green]"
            if info.is_root
            else (
                "[yellow]NON-ROOT (sudo available)[/yellow]"
                if info.has_sudo
                else "[red]NON-ROOT[/red]"
            )
        )
        ansible_status = (
            f"[green]OK ({info.ansible_version or 'detected'})[/green]"
            if info.ansible_available
            else "[red]NOT FOUND[/red]"
        )
        if info.internet_connected is True:
            net_val, net_status = "Reachable", "[green]OK[/green]"
        elif info.internet_connected is False:
            net_val, net_status = "Unreachable", "[yellow]OFFLINE[/yellow]"
        else:
            net_val, net_status = "Not checked", "[dim]SKIPPED[/dim]"

        table.add_row("Distribution", info.pretty_name, compat_status)
        table.add_row(
            "OS ID / Version", f"{info.os_id} {info.os_version} ({info.os_codename or 'n/a'})", ""
        )
        table.add_row("Architecture", info.architecture, "[green]OK[/green]")
        table.add_row("Hostname", info.hostname, "")
        table.add_row("Timezone", info.timezone or "Unknown", "")
        table.add_row("Package Manager", info.package_manager or "None detected", pkg_status)
        table.add_row("Privileges", "root" if info.is_root else "non-root user", priv_status)
        table.add_row("Ansible", info.ansible_playbook_path or "Not found", ansible_status)
        table.add_row("Internet Connectivity", net_val, net_status)
        table.add_row(
            "SSH Server (sshd)",
            "Installed" if info.ssh_inspection.sshd_installed else "Not detected",
            "",
        )
        table.add_row(
            "SSH Authorized Keys",
            f"Found ({len(info.ssh_inspection.authorized_keys_paths)} file(s))"
            if info.ssh_inspection.authorized_keys_found
            else "None detected",
            "[green]FOUND[/green]"
            if info.ssh_inspection.authorized_keys_found
            else "[yellow]NONE[/yellow]",
        )
        table.add_row("UFW Firewall", "Installed" if info.ufw_installed else "Not installed", "")
        table.add_row("Docker", "Installed" if info.docker_installed else "Not installed", "")

        self.console.print(table)
        if not info.is_supported:
            self.blank_line()
            self.warning(info.compatibility_reason)

    def show_validation_report(self, report: ValidationReport) -> None:
        """Display validation errors, warnings, and operational notes."""
        for err in report.errors:
            self.error(err)
        for warn in report.warnings:
            self.warning(warn)
        for note in report.notes:
            self.info(note)

    def show_config_summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> None:
        """Render a clean tabular summary of all configured modules."""
        table = Table(
            title="Configuration Review",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("Module", style="bold")
        table.add_column("Status")
        table.add_column("Summary")

        # System
        if config.system.enabled:
            parts = []
            if config.system.hostname:
                parts.append(f"hostname={config.system.hostname}")
            if config.system.timezone:
                parts.append(f"timezone={config.system.timezone}")
            if config.system.locale:
                parts.append(f"locale={config.system.locale}")
            parts.append(f"apt-update={'yes' if config.system.update_package_index else 'no'}")
            parts.append(f"apt-upgrade={'yes' if config.system.upgrade_packages else 'no'}")
            table.add_row("Basic System", "[green]Enabled[/green]", ", ".join(parts))
        else:
            table.add_row("Basic System", "[dim]Skipped[/dim]", "No changes")

        # Users
        if config.users:
            user_desc = ", ".join(
                f"{u.username} ({'sudo' if u.sudo else 'standard'}, "
                f"{len(u.ssh_authorized_keys)} key(s))"
                for u in config.users
            )
            table.add_row("Users & Permissions", "[green]Enabled[/green]", user_desc)
        else:
            table.add_row("Users & Permissions", "[dim]Skipped[/dim]", "No users managed")

        # SSH
        if config.ssh.enabled:
            pubkey_str = "on" if config.ssh.pubkey_authentication else "off"
            pw_str = "on" if config.ssh.password_authentication else "off"
            ssh_desc = (
                f"port={config.ssh.port}, pubkey={pubkey_str}, "
                f"password_auth={pw_str}, "
                f"root_login={config.ssh.permit_root_login_value}"
            )
            table.add_row("SSH Security", "[green]Enabled[/green]", ssh_desc)
        else:
            table.add_row("SSH Security", "[dim]Skipped[/dim]", "No changes")

        # Firewall
        if config.firewall.enabled:
            rules = config.firewall.effective_rules(
                ssh_port=config.effective_ssh_port(active_ssh_port),
                active_ssh_port=active_ssh_port,
            )
            ports_str = ", ".join(f"{r['port']}/{r['proto']}" for r in rules) or "none"
            fw_desc = (
                f"in={config.firewall.default_incoming}, out={config.firewall.default_outgoing}, "
                f"allow=[{ports_str}]"
            )
            table.add_row("Firewall (UFW)", "[green]Enabled[/green]", fw_desc)
        else:
            table.add_row("Firewall (UFW)", "[dim]Skipped[/dim]", "No changes")

        # Docker
        if config.docker.enabled:
            dk_parts = [
                f"compose={'yes' if config.docker.install_compose_plugin else 'no'}",
                f"service={'enabled' if config.docker.enable_service else 'disabled'}",
            ]
            if config.docker.docker_users:
                dk_parts.append(f"users={','.join(config.docker.docker_users)}")
            table.add_row("Docker", "[green]Enabled[/green]", ", ".join(dk_parts))
        else:
            table.add_row("Docker", "[dim]Skipped[/dim]", "No changes")

        # Updates
        if config.updates.enabled and config.updates.automatic_security_updates:
            upd_desc = (
                f"security updates every {config.updates.unattended_upgrade_interval}d, "
                f"auto-reboot={'yes' if config.updates.automatic_reboot else 'no'}"
            )
            table.add_row("Automatic Updates", "[green]Enabled[/green]", upd_desc)
        else:
            table.add_row("Automatic Updates", "[dim]Skipped[/dim]", "No changes")

        self.console.print(table)

    def show_yaml_preview(self, config: ServerConfig) -> None:
        """Render a syntax-highlighted YAML preview of the configuration."""
        yaml_str = dump_config_yaml(config, include_header=False)
        if self.no_color:
            self.console.print(Panel(yaml_str, title="YAML Preview", box=box.ROUNDED))
        else:
            syntax = Syntax(yaml_str, "yaml", theme="ansi_dark", line_numbers=False)
            self.console.print(
                Panel(syntax, title="YAML Preview", border_style="cyan", box=box.ROUNDED)
            )

    def show_plan(self, plan_items: list[tuple[str, str, str]]) -> None:
        """Render the static configuration plan table."""
        table = Table(
            title="Planned Configuration Actions (Static Plan — No System Changes Made)",
            box=box.ROUNDED,
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("Module", style="bold")
        table.add_column("Action")
        table.add_column("Target / Details")

        for module_name, action, details in plan_items:
            table.add_row(module_name, action, details)

        self.console.print(table)

    def ask_select(
        self,
        message: str,
        choices: Sequence[str | questionary.Choice],
        *,
        default: Any = None,
    ) -> Any:
        """Ask a single-choice Questionary prompt with safe cancellation."""
        try:
            answer = questionary.select(
                message,
                choices=list(choices),
                default=default,
                style=self._q_style,
                qmark="?",
            ).ask()
        except (KeyboardInterrupt, EOFError) as exc:
            raise UserCancelledError("Cancelled by user.") from exc
        if answer is None:
            raise UserCancelledError("Cancelled by user.")
        return answer

    def ask_confirm(self, message: str, *, default: bool = True) -> bool:
        """Ask a yes/no Questionary confirmation prompt."""
        try:
            answer = questionary.confirm(
                message,
                default=default,
                style=self._q_style,
                qmark="?",
            ).ask()
        except (KeyboardInterrupt, EOFError) as exc:
            raise UserCancelledError("Cancelled by user.") from exc
        if answer is None:
            raise UserCancelledError("Cancelled by user.")
        return bool(answer)

    def ask_text(
        self,
        message: str,
        *,
        default: str = "",
        validate: Callable[[str], bool | str] | None = None,
    ) -> str:
        """Ask a free-text Questionary prompt with optional validation."""
        try:
            answer = questionary.text(
                message,
                default=default,
                validate=validate,
                style=self._q_style,
                qmark="?",
            ).ask()
        except (KeyboardInterrupt, EOFError) as exc:
            raise UserCancelledError("Cancelled by user.") from exc
        if answer is None:
            raise UserCancelledError("Cancelled by user.")
        return str(answer)

    def ask_checkbox(
        self,
        message: str,
        choices: Sequence[str | questionary.Choice],
    ) -> list[Any]:
        """Ask a multi-select Questionary checkbox prompt."""
        try:
            answer = questionary.checkbox(
                message,
                choices=list(choices),
                style=self._q_style,
                qmark="?",
            ).ask()
        except (KeyboardInterrupt, EOFError) as exc:
            raise UserCancelledError("Cancelled by user.") from exc
        if answer is None:
            raise UserCancelledError("Cancelled by user.")
        return list(answer)

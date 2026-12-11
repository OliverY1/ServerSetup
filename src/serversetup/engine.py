"""Configuration planning, pre-flight checks, and execution orchestration."""

from __future__ import annotations

import re

from rich import box
from rich.table import Table

from serversetup.config import ServerConfig
from serversetup.detector import SystemInfo
from serversetup.exceptions import CompatibilityError, ExecutionError, PrivilegeError
from serversetup.executor import AnsibleExecutor, ExecutionResult, validate_tags
from serversetup.modules import get_default_modules
from serversetup.terminal import TerminalUI
from serversetup.validation import assert_safe_config

TASK_HEADER_RE = re.compile(r"^TASK\s+\[(.+?)\]\s+\*+$")


def build_plan(
    config: ServerConfig,
    *,
    active_ssh_port: int | None = None,
    only_modules: list[str] | None = None,
) -> list[tuple[str, str, str]]:
    """Produce a static plan describing intended changes without modifying the host."""
    selected = set(validate_tags(only_modules)) if only_modules else None
    items: list[tuple[str, str, str]] = []

    for mod in get_default_modules():
        if selected is not None and mod.key not in selected:
            continue
        if mod.is_enabled(config):
            items.extend(mod.plan_items(config, active_ssh_port=active_ssh_port))

    if not items:
        items.append(("none", "No actions planned", "No modules are enabled for this plan."))

    return items


def check_execution_prerequisites(
    system_info: SystemInfo,
    *,
    require_root: bool = True,
) -> None:
    """Enforce OS compatibility, root privileges, and Ansible availability before running."""
    if not system_info.is_supported:
        raise CompatibilityError(system_info.compatibility_reason)

    if require_root and not system_info.is_root:
        hint = "Re-run with sudo (e.g. 'sudo serversetup apply --config <file>')."
        raise PrivilegeError(
            f"Root privileges are required to execute system configuration. {hint}"
        )

    if not system_info.ansible_available:
        raise ExecutionError(
            "Ansible ('ansible-playbook') was not found on this system. "
            "Install ansible-core or reinstall ServerSetup."
        )


def render_execution_summary(ui: TerminalUI, result: ExecutionResult) -> None:
    """Render a structured summary table after Ansible finishes."""
    mode_label = "Ansible Check Mode (Dry Run)" if result.check_mode else "Configuration Execution"
    status_text = "[green]SUCCEEDED[/green]" if result.success else "[bold red]FAILED[/bold red]"

    table = Table(
        title=f"{mode_label} Summary",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
    )
    table.add_column("Metric", style="bold")
    table.add_column("Value")

    table.add_row("Outcome", status_text)
    table.add_row("Exit Code", str(result.return_code))
    table.add_row("Duration", f"{result.duration_seconds:.2f}s")
    if result.task_counts:
        counts_str = ", ".join(f"{k}={v}" for k, v in result.task_counts.items())
        table.add_row("Ansible Tasks", counts_str)
    if not result.check_mode:
        table.add_row("Config Backups", "/var/backups/serversetup (mode 0700)")

    ui.console.print(table)

    if result.check_mode:
        ui.info(
            "Note: Ansible check mode simulates supported tasks, but does not guarantee zero "
            "side effects across all system tools. Review task results carefully."
        )
    elif result.success:
        ui.info(
            "Rollback notice: Configuration file backups are stored in /var/backups/serversetup, "
            "but restoring config files does not reverse package installations, created users, "
            "or active service state."
        )


class ExecutionEngine:
    """Orchestrates pre-flight checks, validation, and Ansible execution."""

    def __init__(
        self,
        ui: TerminalUI,
        *,
        executor: AnsibleExecutor | None = None,
    ) -> None:
        self.ui = ui
        self.executor = executor

    def run(
        self,
        config: ServerConfig,
        system_info: SystemInfo,
        *,
        check_mode: bool = False,
        tags: list[str] | None = None,
        verbose: bool = False,
    ) -> ExecutionResult:
        """Validate prerequisites and execute the Ansible playbook with live task updates."""
        check_execution_prerequisites(system_info, require_root=True)
        report = assert_safe_config(config, system_info=system_info, strict_runtime=True)
        if report.warnings or report.notes:
            self.ui.show_validation_report(report)
            self.ui.blank_line()

        if system_info.internet_connected is False and (
            config.docker.enabled
            or config.firewall.enabled
            or config.updates.enabled
            or config.system.update_package_index
        ):
            self.ui.warning(
                "Internet connectivity check reported offline. Package installation tasks "
                "may fail if packages are not cached locally."
            )

        executor = self.executor or AnsibleExecutor(
            ansible_playbook_path=system_info.ansible_playbook_path,
            no_color=self.ui.no_color,
        )

        active_ssh_port = system_info.ssh_inspection.active_ssh_port
        mode_desc = (
            "Running Ansible check mode..."
            if check_mode
            else "Applying server configuration via Ansible..."
        )
        self.ui.info(mode_desc)

        def _handle_line(line: str) -> None:
            if verbose:
                self.ui.console.print(line)
                return
            stripped = line.strip()
            match = TASK_HEADER_RE.match(stripped)
            if match:
                self.ui.console.print(f"  [cyan]>[/cyan] {match.group(1)}")
            elif stripped.startswith(("changed:", "fatal:", "failed:", "ok: [localhost] =>")):
                if stripped.startswith(("fatal:", "failed:")):
                    self.ui.console.print(f"    [red]{stripped}[/red]")
                elif stripped.startswith("changed:"):
                    self.ui.console.print(f"    [yellow]{stripped}[/yellow]")

        result = executor.execute(
            config,
            active_ssh_port=active_ssh_port,
            check_mode=check_mode,
            diff=check_mode or verbose,
            tags=tags,
            verbose=verbose,
            on_output_line=_handle_line,
        )

        self.ui.blank_line()
        render_execution_summary(self.ui, result)

        if not result.success:
            if not verbose and result.stderr.strip():
                self.ui.error(result.stderr.strip())
            raise ExecutionError(result.error_message or "Ansible execution failed.")

        return result

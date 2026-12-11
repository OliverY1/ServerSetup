"""Configuration planning, pre-flight checks, and execution orchestration."""

from __future__ import annotations

import re

from rich import box
from rich.table import Table

from serversetup.config import ServerConfig
from serversetup.detector import SystemInfo
from serversetup.exceptions import CompatibilityError, ExecutionError, PrivilegeError
from serversetup.executor import AnsibleExecutor, ExecutionResult, validate_tags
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

    def _included(mod_key: str) -> bool:
        return selected is None or mod_key in selected

    items: list[tuple[str, str, str]] = []

    if config.system.enabled and _included("system"):
        if config.system.hostname:
            items.append(("system", "Set hostname", config.system.hostname))
        if config.system.timezone:
            items.append(("system", "Set timezone", config.system.timezone))
        if config.system.locale:
            items.append(("system", "Configure locale", config.system.locale))
        if config.system.update_package_index:
            items.append(("system", "Update APT cache", "apt-get update (idempotent)"))
        if config.system.upgrade_packages:
            items.append(("system", "Upgrade packages", "apt-get safe upgrade"))

    if config.users and _included("users"):
        all_groups = sorted({grp for u in config.users for grp in u.groups})
        if all_groups:
            items.append(("users", "Ensure groups", ", ".join(all_groups)))
        for user in config.users:
            perms = "sudo" if user.sudo else "standard"
            key_mode = (
                "replace authorized_keys"
                if user.overwrite_authorized_keys
                else "append authorized_keys (preserve existing)"
            )
            detail = f"{user.username} ({perms}, shell={user.shell}"
            if user.ssh_authorized_keys:
                detail += f", {len(user.ssh_authorized_keys)} SSH key(s), {key_mode}"
            detail += ")"
            items.append(("users", "Ensure user account", detail))

    if config.ssh.enabled and _included("ssh"):
        items.append(
            (
                "ssh",
                "Backup & deploy drop-in",
                "/etc/ssh/sshd_config.d/10-serversetup.conf (validated with sshd -t)",
            )
        )
        pubkey_flag = "yes" if config.ssh.pubkey_authentication else "no"
        pw_flag = "yes" if config.ssh.password_authentication else "no"
        items.append(
            (
                "ssh",
                "Enforce SSH policy",
                f"Port={config.ssh.port}, PubkeyAuth={pubkey_flag}, "
                f"PasswordAuth={pw_flag}, "
                f"PermitRootLogin={config.ssh.permit_root_login_value}",
            )
        )

    if config.firewall.enabled and _included("firewall"):
        ssh_port = config.effective_ssh_port(active_ssh_port)
        rules = config.firewall.effective_rules(
            ssh_port=ssh_port,
            active_ssh_port=active_ssh_port,
        )
        rules_text = ", ".join(f"{r['port']}/{r['proto']}" for r in rules) or "none"
        items.append(("firewall", "Install & backup UFW", "ufw package + /etc/ufw backups"))
        items.append(
            (
                "firewall",
                "Allow ports BEFORE enable",
                rules_text,
            )
        )
        items.append(
            (
                "firewall",
                "Set default policies & enable",
                f"incoming={config.firewall.default_incoming}, "
                f"outgoing={config.firewall.default_outgoing}",
            )
        )

    if config.docker.enabled and _included("docker"):
        pkgs = "docker-ce, docker-ce-cli, containerd.io, docker-buildx-plugin"
        if config.docker.install_compose_plugin:
            pkgs += ", docker-compose-plugin"
        items.append(
            (
                "docker",
                "Configure official Docker repo",
                "Verify GPG key & configure deb822 repository",
            )
        )
        items.append(("docker", "Install Docker Engine", pkgs))
        if config.docker.enable_service:
            items.append(
                ("docker", "Enable Docker service", "systemd docker.service enabled & started")
            )
        if config.docker.docker_users:
            items.append(
                (
                    "docker",
                    "Add users to docker group",
                    f"{', '.join(config.docker.docker_users)} (root-equivalent privilege)",
                )
            )

    if (
        config.updates.enabled
        and config.updates.automatic_security_updates
        and _included("updates")
    ):
        items.append(
            ("updates", "Install unattended-upgrades", "unattended-upgrades, apt-listchanges")
        )
        items.append(
            (
                "updates",
                "Configure security updates",
                f"interval={config.updates.unattended_upgrade_interval}d, "
                f"auto-reboot={'yes' if config.updates.automatic_reboot else 'no'}, "
                f"autoremove={'yes' if config.updates.remove_unused_dependencies else 'no'}",
            )
        )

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

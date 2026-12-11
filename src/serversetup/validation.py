"""Cross-module security and operational validation for ServerSetup configurations."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from serversetup.config import (
    ServerConfig,
    is_loopback_listen_host,
    parse_listen_address,
    parse_port_spec,
)
from serversetup.exceptions import SafetyViolationError

if TYPE_CHECKING:
    from serversetup.detector import SystemInfo


@dataclass
class ValidationReport:
    """Structured result of validating a ServerConfig."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        """Return True when no blocking validation errors exist."""
        return len(self.errors) == 0


def _has_configured_ssh_keys(config: ServerConfig) -> bool:
    """Return True if at least one configured user includes an SSH public key."""
    return any(bool(user.ssh_authorized_keys) for user in config.users)


def _firewall_allows_port(config: ServerConfig, port: int) -> bool:
    """Return True if firewall configuration explicitly permits TCP traffic on `port`."""
    if config.firewall.allow_ssh and port == config.effective_ssh_port():
        return True
    for entry in config.firewall.allowed_ports:
        port_num, proto = parse_port_spec(entry)
        if port_num == port and proto == "tcp":
            return True
    return False


def validate_config(
    config: ServerConfig,
    *,
    system_info: SystemInfo | None = None,
    strict_runtime: bool = False,
) -> ValidationReport:
    """Validate cross-module security invariants and operational safeguards.

    Args:
        config: Parsed ServerConfig instance.
        system_info: Optional inspected SystemInfo of the target host.
        strict_runtime: When True (e.g. before applying changes), enforce host-verified
            SSH key availability before allowing password authentication to be disabled.
    """
    report = ValidationReport()

    # 1. Duplicate usernames check
    seen_users: set[str] = set()
    for user in config.users:
        if user.username in seen_users:
            report.errors.append(f"Duplicate user definition for '{user.username}' in users list.")
        seen_users.add(user.username)
        if user.overwrite_authorized_keys:
            report.warnings.append(
                f"User '{user.username}' has overwrite_authorized_keys=true. "
                "Existing authorized SSH keys for this user will be replaced."
            )

    # 2. SSH security and anti-lockout safeguards
    if config.ssh.enabled:
        if not config.ssh.pubkey_authentication and not config.ssh.password_authentication:
            report.errors.append(
                "SSH configuration disables both public key authentication and password "
                "authentication, which would lock out all SSH access."
            )

        if not config.ssh.password_authentication:
            has_config_keys = _has_configured_ssh_keys(config)
            has_host_keys = bool(
                system_info
                and system_info.ssh_inspection
                and system_info.ssh_inspection.authorized_keys_found
            )
            risk_accepted = config.ssh.allow_password_disable_without_key_check

            if not (has_config_keys or has_host_keys or risk_accepted):
                msg = (
                    "SSH password authentication is set to disabled, but no SSH public keys "
                    "were found in this configuration or verified on the host. Add an SSH "
                    "public key under 'users', install an authorized key on the server first, "
                    "or explicitly set 'ssh.allow_password_disable_without_key_check: true' "
                    "if you accept the lockout risk."
                )
                if strict_runtime:
                    report.errors.append(msg)
                else:
                    report.warnings.append(msg)
            elif risk_accepted and not (has_config_keys or has_host_keys):
                report.warnings.append(
                    "SSH password authentication will be disabled without verified SSH keys "
                    "because 'allow_password_disable_without_key_check' is enabled. Ensure "
                    "console or key access is available before closing your current session."
                )

        if config.ssh.port != 22:
            report.notes.append(
                f"SSH port is configured as {config.ssh.port}. After applying, test "
                f"connectivity on port {config.ssh.port} in a second terminal before closing "
                "your current session."
            )

    # 3. Firewall connectivity and anti-lockout safeguards
    if config.firewall.enabled:
        active_ssh_port = (
            system_info.ssh_inspection.active_ssh_port
            if system_info and system_info.ssh_inspection
            else None
        )
        target_ssh_port = config.effective_ssh_port(active_ssh_port)

        if config.firewall.default_incoming in ("deny", "reject"):
            if not config.firewall.allow_ssh and not _firewall_allows_port(config, target_ssh_port):
                report.errors.append(
                    f"Firewall safety violation: default incoming policy is "
                    f"'{config.firewall.default_incoming}' and SSH port {target_ssh_port}/tcp "
                    "is not allowed. Enable 'firewall.allow_ssh: true' or add port "
                    f"{target_ssh_port} to 'firewall.allowed_ports' to prevent lockout."
                )

            if (
                active_ssh_port
                and active_ssh_port != target_ssh_port
                and not config.firewall.allow_ssh
                and not _firewall_allows_port(config, active_ssh_port)
            ):
                report.errors.append(
                    f"Firewall safety violation: your active SSH session uses port "
                    f"{active_ssh_port}/tcp, which is not permitted by the firewall rules."
                )

        if config.firewall.default_incoming == "allow":
            report.warnings.append(
                "Firewall default incoming policy is set to 'allow'. "
                "Consider setting 'default_incoming: deny' for stronger protection."
            )

    # 4. Fail2ban operational notes
    if config.fail2ban.enabled and config.fail2ban.enable_sshd_jail:
        active_ssh_port = (
            system_info.ssh_inspection.active_ssh_port
            if system_info and system_info.ssh_inspection
            else None
        )
        monitored_port = config.effective_ssh_port(active_ssh_port)
        if not config.ssh.enabled:
            report.notes.append(
                f"Fail2ban SSH jail will monitor port {monitored_port}/tcp using systemd journald."
            )

    # 5. Docker security advisories and user references
    if config.docker.enabled and config.docker.docker_users:
        report.warnings.append(
            "Docker group membership grants root-equivalent privileges on the host "
            f"(assigned to: {', '.join(config.docker.docker_users)}). Only add trusted "
            "administrative accounts."
        )
        configured_usernames = {user.username for user in config.users}
        for docker_user in config.docker.docker_users:
            if docker_user not in configured_usernames:
                report.notes.append(
                    f"Docker user '{docker_user}' is not created in the 'users' section; "
                    "it must already exist on the target server."
                )

    # 6. Updates reboot advisory
    if config.updates.enabled and config.updates.automatic_reboot:
        report.warnings.append(
            "Automatic reboots after security updates are enabled. This can interrupt "
            "running services without manual intervention."
        )

    # 7. Monitoring exposure check
    if config.monitoring.enabled and config.monitoring.install_node_exporter:
        listen_host, _ = parse_listen_address(config.monitoring.node_exporter_listen_address)
        if not is_loopback_listen_host(listen_host):
            report.warnings.append(
                f"Prometheus node_exporter is configured to listen on "
                f"'{config.monitoring.node_exporter_listen_address}' (non-loopback). "
                "node_exporter has no built-in authentication; restrict access via firewall "
                "or reverse proxy, or bind to 127.0.0.1:9100."
            )

    # 8. Automated backups safety checks
    if config.backups.enabled:
        if not config.backups.repository:
            report.errors.append(
                "Backups module is enabled, but 'backups.repository' is not configured."
            )
        if not config.backups.source_paths:
            report.errors.append("Backups module is enabled, but 'backups.source_paths' is empty.")
        if strict_runtime and not Path(config.backups.password_file).is_file():
            report.warnings.append(
                f"Backup password file '{config.backups.password_file}' does not exist yet on "
                "this host. Create it (chmod 600, owned by root) and initialize the Restic "
                "repository before the scheduled timer runs."
            )
        elif not strict_runtime:
            report.notes.append(
                f"Backup passphrase must be stored on the server at "
                f"'{config.backups.password_file}' (mode 0600, root:root); ServerSetup never "
                "stores backup passphrases in YAML."
            )

    # 9. System hardening notes
    if config.system.enabled and config.system.apply_sysctl_hardening:
        report.notes.append(
            "Conservative kernel/network sysctl hardening will be deployed to "
            "/etc/sysctl.d/99-serversetup.conf."
        )

    # 10. Warn if nothing is enabled
    if not config.enabled_modules():
        report.warnings.append(
            "No configuration modules are enabled. Applying this configuration will make "
            "no changes."
        )

    return report


def assert_safe_config(
    config: ServerConfig,
    *,
    system_info: SystemInfo | None = None,
    strict_runtime: bool = False,
) -> ValidationReport:
    """Validate configuration and raise SafetyViolationError if blocking errors exist."""
    report = validate_config(
        config,
        system_info=system_info,
        strict_runtime=strict_runtime,
    )
    if not report.is_valid:
        details = "\n".join(f"  - {err}" for err in report.errors)
        raise SafetyViolationError(f"Configuration failed safety validation:\n{details}")
    return report

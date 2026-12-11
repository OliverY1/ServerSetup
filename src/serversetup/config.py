"""Configuration schema, YAML serialization, and profile loading for ServerSetup."""

from __future__ import annotations

import ipaddress
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Literal
from zoneinfo import available_timezones

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from serversetup import CONFIG_SCHEMA_VERSION, __version__
from serversetup.exceptions import ConfigurationError, SecretDetectedError
from serversetup.paths import get_profiles_dir

HOSTNAME_LABEL_RE = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")
USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
GROUPNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
LOCALE_RE = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?(\.[A-Za-z0-9-]+)?(@[a-zA-Z0-9]+)?$")
TIMEZONE_FALLBACK_RE = re.compile(r"^[A-Za-z0-9_+.-]+(/[A-Za-z0-9_+.-]+)*$")
SHELL_RE = re.compile(r"^/[a-zA-Z0-9._/-]+$")
PORT_SPEC_RE = re.compile(r"^(\d{1,5})(?:/(tcp|udp))?$", re.IGNORECASE)
DURATION_RE = re.compile(r"^\d+[smhdw]?$")
SIZE_UNIT_RE = re.compile(r"^\d+[KMGTP]?$")
SAFE_ABS_PATH_RE = re.compile(r"^/[A-Za-z0-9._@+-]+(?:/[A-Za-z0-9._@+-]+)*$")
BACKUP_URI_SCHEME_RE = re.compile(r"^(sftp|s3|rest|rclone|b2|azure|gs):[^\s;`$()|&<>]+$")
URI_INLINE_CREDS_RE = re.compile(r"://[^/@\s]+:[^/@\s]+@")
IPV4_OR_HOST_PORT_RE = re.compile(r"^(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+):(\d{1,5})$")

ALLOWED_SSH_KEY_PREFIXES = (
    "ssh-ed25519 ",
    "ssh-rsa ",
    "ecdsa-sha2-nistp256 ",
    "ecdsa-sha2-nistp384 ",
    "ecdsa-sha2-nistp521 ",
    "sk-ssh-ed25519@openssh.com ",
    "sk-ecdsa-sha2-nistp256@openssh.com ",
)

FORBIDDEN_SECRET_KEYS = frozenset(
    {
        "password",
        "passwd",
        "passphrase",
        "private_key",
        "ssh_private_key",
        "secret",
        "secrets",
        "token",
        "api_key",
        "apikey",
        "credential",
        "credentials",
        "sudo_password",
        "become_password",
        "restic_password",
        "backup_password",
        "aws_secret_access_key",
        "s3_secret_key",
    }
)

PRIVATE_KEY_MARKER_RE = re.compile(r"-----BEGIN\s+[A-Z0-9 ]*PRIVATE KEY-----")


def _check_no_secrets(data: Any, path: str = "") -> None:
    """Reject any dictionary or string containing forbidden secrets or private keys."""
    if isinstance(data, dict):
        for key, value in data.items():
            key_str = str(key).strip().lower()
            full_path = f"{path}.{key}" if path else str(key)
            if key_str in FORBIDDEN_SECRET_KEYS:
                raise SecretDetectedError(
                    f"Forbidden secret field '{full_path}' detected in configuration. "
                    "ServerSetup never stores passwords, private SSH keys, or credentials "
                    "in configuration files."
                )
            _check_no_secrets(value, full_path)
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            _check_no_secrets(item, f"{path}[{idx}]")
    elif isinstance(data, str):
        if PRIVATE_KEY_MARKER_RE.search(data):
            raise SecretDetectedError(
                f"Private key material detected at '{path or 'root'}'. "
                "Only SSH public keys are permitted in configuration files."
            )
        if URI_INLINE_CREDS_RE.search(data):
            raise SecretDetectedError(
                f"Inline credentials detected in URI at '{path or 'root'}'. "
                "Store credentials in a root-owned (0600) file on the server instead."
            )


def parse_port_spec(spec: int | str) -> tuple[int, str]:
    """Parse and validate a firewall port specification into (port, protocol)."""
    if isinstance(spec, bool):
        raise ValueError("Port must be an integer or '<port>/<tcp|udp>' string, not a boolean.")

    if isinstance(spec, int):
        if not 1 <= spec <= 65535:
            raise ValueError(f"Port {spec} out of valid range (1-65535).")
        return spec, "tcp"

    text = str(spec).strip()
    match = PORT_SPEC_RE.match(text)
    if not match:
        raise ValueError(
            f"Invalid port specification '{spec}'. Use an integer (e.g. 443) "
            "or '<port>/<tcp|udp>' (e.g. '8080/tcp')."
        )
    port_num = int(match.group(1))
    proto = (match.group(2) or "tcp").lower()
    if not 1 <= port_num <= 65535:
        raise ValueError(f"Port {port_num} out of valid range (1-65535).")
    return port_num, proto


def parse_listen_address(value: str) -> tuple[str, int]:
    """Parse and validate a host:port listen address (IPv4, bracketed IPv6, or localhost)."""
    cleaned = value.strip()
    match = IPV4_OR_HOST_PORT_RE.match(cleaned)
    if not match:
        raise ValueError(
            f"Invalid listen address '{value}'. Expected '<host>:<port>' such as "
            "'127.0.0.1:9100' or '[::1]:9100'."
        )
    host, port_str = match.group(1), match.group(2)
    port = int(port_str)
    if not 1 <= port <= 65535:
        raise ValueError(f"Listen port {port} out of valid range (1-65535).")
    if host.startswith("[") and host.endswith("]"):
        ipaddress.IPv6Address(host[1:-1])
    elif host != "localhost":
        try:
            ipaddress.IPv4Address(host)
        except ValueError as exc:
            raise ValueError(
                f"Listen host '{host}' must be a valid IPv4 address, bracketed IPv6 address, "
                "or 'localhost'."
            ) from exc
    return host, port


def is_loopback_listen_host(host: str) -> bool:
    """Return True if a listen host string refers strictly to loopback."""
    stripped = host.strip().lower()
    if stripped == "localhost":
        return True
    raw_ip = stripped[1:-1] if stripped.startswith("[") and stripped.endswith("]") else stripped
    try:
        return ipaddress.ip_address(raw_ip).is_loopback
    except ValueError:
        return False


class SystemConfig(BaseModel):
    """Basic Linux system configuration settings."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    hostname: str | None = None
    timezone: str | None = None
    locale: str | None = None
    update_package_index: bool = True
    upgrade_packages: bool = False
    configure_swap: bool = False
    swap_size_mb: int = Field(default=2048, ge=256, le=32768)
    apply_sysctl_hardening: bool = False

    @model_validator(mode="before")
    @classmethod
    def _infer_enabled(cls, data: Any) -> Any:
        if isinstance(data, dict) and "enabled" not in data:
            has_settings = (
                any(data.get(field) is not None for field in ("hostname", "timezone", "locale"))
                or bool(data.get("upgrade_packages"))
                or bool(data.get("configure_swap"))
                or bool(data.get("apply_sysctl_hardening"))
            )
            if has_settings:
                data = dict(data)
                data["enabled"] = True
        return data

    @field_validator("hostname")
    @classmethod
    def _validate_hostname(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > 253:
            raise ValueError("Hostname must be 253 characters or fewer.")
        labels = cleaned.split(".")
        for label in labels:
            if not HOSTNAME_LABEL_RE.match(label):
                raise ValueError(
                    f"Invalid hostname '{cleaned}'. Use letters, digits, hyphens, and dots only."
                )
        return cleaned

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if ".." in cleaned or cleaned.startswith("/"):
            raise ValueError(f"Invalid timezone '{cleaned}'.")
        tz_set = available_timezones()
        if tz_set:
            if cleaned not in tz_set:
                raise ValueError(
                    f"Unknown IANA timezone '{cleaned}'. Example: 'UTC' or 'Europe/Stockholm'."
                )
        elif not TIMEZONE_FALLBACK_RE.match(cleaned):
            raise ValueError(f"Invalid timezone format '{cleaned}'.")
        return cleaned

    @field_validator("locale")
    @classmethod
    def _validate_locale(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not LOCALE_RE.match(cleaned):
            raise ValueError(f"Invalid locale '{cleaned}'. Example: 'en_US.UTF-8'.")
        return cleaned


class SSHConfig(BaseModel):
    """SSH daemon hardening and access configuration."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    port: int = Field(default=22, ge=1, le=65535)
    pubkey_authentication: bool = True
    password_authentication: bool = True
    permit_root_login: bool | Literal["no", "prohibit-password", "yes"] = False
    max_auth_tries: int = Field(default=3, ge=1, le=10)
    x11_forwarding: bool = False
    allow_password_disable_without_key_check: bool = False

    @property
    def permit_root_login_value(self) -> str:
        """Return the canonical sshd_config PermitRootLogin directive value."""
        if isinstance(self.permit_root_login, bool):
            return "yes" if self.permit_root_login else "no"
        return self.permit_root_login


class FirewallConfig(BaseModel):
    """UFW firewall policy and allowed port rules."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    default_incoming: Literal["deny", "reject", "allow"] = "deny"
    default_outgoing: Literal["allow", "deny", "reject"] = "allow"
    allow_ssh: bool = True
    allow_http: bool = False
    allow_https: bool = False
    allowed_ports: list[int | str] = Field(default_factory=list)

    @field_validator("allowed_ports")
    @classmethod
    def _validate_allowed_ports(cls, value: list[int | str]) -> list[int | str]:
        normalized: list[int | str] = []
        seen: set[tuple[int, str]] = set()
        for item in value:
            port_num, proto = parse_port_spec(item)
            key = (port_num, proto)
            if key not in seen:
                seen.add(key)
                normalized.append(port_num if proto == "tcp" else f"{port_num}/{proto}")
        return normalized

    def effective_rules(
        self, ssh_port: int = 22, active_ssh_port: int | None = None
    ) -> list[dict[str, str]]:
        """Build ordered, deduplicated UFW port rules with SSH ports always first."""
        rules: list[dict[str, str]] = []
        seen: set[tuple[int, str]] = set()

        def _add(port: int, proto: str, comment: str) -> None:
            key = (port, proto)
            if key not in seen:
                seen.add(key)
                rules.append({"port": str(port), "proto": proto, "comment": comment})

        if self.allow_ssh:
            _add(ssh_port, "tcp", "ServerSetup SSH")
            if active_ssh_port and active_ssh_port != ssh_port:
                _add(active_ssh_port, "tcp", "ServerSetup Active SSH Session")

        if self.allow_http:
            _add(80, "tcp", "ServerSetup HTTP")
        if self.allow_https:
            _add(443, "tcp", "ServerSetup HTTPS")

        for item in self.allowed_ports:
            port_num, proto = parse_port_spec(item)
            _add(port_num, proto, "ServerSetup Custom Port")

        return rules


class Fail2banConfig(BaseModel):
    """Fail2ban intrusion prevention settings."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    bantime: str = "1h"
    findtime: str = "10m"
    maxretry: int = Field(default=5, ge=1, le=20)
    ignore_ips: list[str] = Field(default_factory=lambda: ["127.0.0.1/8", "::1"])
    enable_sshd_jail: bool = True

    @field_validator("bantime", "findtime")
    @classmethod
    def _validate_duration(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not DURATION_RE.match(cleaned):
            raise ValueError(
                f"Invalid duration '{value}'. Use seconds or s/m/h/d/w suffix (e.g. '10m', '1h')."
            )
        return cleaned

    @field_validator("ignore_ips")
    @classmethod
    def _validate_ignore_ips(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in value:
            token = raw.strip()
            if not token:
                continue
            try:
                ipaddress.ip_network(token, strict=False)
            except ValueError as exc:
                raise ValueError(
                    f"Invalid IP address or CIDR '{token}' in fail2ban.ignore_ips."
                ) from exc
            if token not in seen:
                seen.add(token)
                cleaned.append(token)
        return cleaned


class DockerConfig(BaseModel):
    """Docker Engine and Compose installation settings."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    install_compose_plugin: bool = True
    enable_service: bool = True
    docker_users: list[str] = Field(default_factory=list)

    @field_validator("docker_users")
    @classmethod
    def _validate_docker_users(cls, value: list[str]) -> list[str]:
        cleaned_list: list[str] = []
        seen: set[str] = set()
        for raw in value:
            name = raw.strip()
            if name == "root":
                raise ValueError("Do not add 'root' to docker_users; root already has full access.")
            if not USERNAME_RE.match(name):
                raise ValueError(
                    f"Invalid Linux username '{name}' in docker.docker_users. "
                    "Must match ^[a-z_][a-z0-9_-]{0,31}$."
                )
            if name not in seen:
                seen.add(name)
                cleaned_list.append(name)
        return cleaned_list


class UserSpec(BaseModel):
    """Specification for an administrative or standard Linux user account."""

    model_config = ConfigDict(extra="forbid")

    username: str
    sudo: bool = False
    groups: list[str] = Field(default_factory=list)
    shell: str = "/bin/bash"
    ssh_authorized_keys: list[str] = Field(default_factory=list)
    create_home: bool = True
    overwrite_authorized_keys: bool = False

    @field_validator("username")
    @classmethod
    def _validate_username(cls, value: str) -> str:
        name = value.strip()
        if name == "root":
            raise ValueError("Managing the 'root' account via users is not permitted.")
        if not USERNAME_RE.match(name):
            raise ValueError(
                f"Invalid Linux username '{name}'. Must match ^[a-z_][a-z0-9_-]{{0,31}}$."
            )
        return name

    @field_validator("groups")
    @classmethod
    def _validate_groups(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in value:
            grp = raw.strip()
            if not GROUPNAME_RE.match(grp):
                raise ValueError(f"Invalid Linux group name '{grp}'.")
            if grp not in seen:
                seen.add(grp)
                cleaned.append(grp)
        return cleaned

    @field_validator("shell")
    @classmethod
    def _validate_shell(cls, value: str) -> str:
        cleaned = value.strip()
        if ".." in cleaned or not SHELL_RE.match(cleaned):
            raise ValueError(f"Invalid login shell path '{cleaned}'.")
        return cleaned

    @field_validator("ssh_authorized_keys")
    @classmethod
    def _validate_ssh_keys(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            key = raw.strip()
            if not key:
                continue
            if PRIVATE_KEY_MARKER_RE.search(key):
                raise ValueError("Private SSH key detected. Only SSH public keys may be provided.")
            if "\n" in key or "\r" in key:
                raise ValueError("SSH authorized keys must be single-line public key strings.")
            if not any(key.startswith(prefix) for prefix in ALLOWED_SSH_KEY_PREFIXES):
                raise ValueError(
                    "Unsupported or invalid SSH public key format. "
                    "Expected an OpenSSH public key (e.g. 'ssh-ed25519 AAAA...')."
                )
            parts = key.split()
            if len(parts) < 2 or len(parts[1]) < 32:
                raise ValueError("SSH public key appears incomplete or malformed.")
            cleaned.append(key)
        return cleaned


class UpdatesConfig(BaseModel):
    """Automatic security updates configuration (unattended-upgrades)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    automatic_security_updates: bool = False
    update_package_lists_interval: int = Field(default=1, ge=1, le=30)
    unattended_upgrade_interval: int = Field(default=1, ge=1, le=30)
    autoclean_interval: int = Field(default=7, ge=0, le=90)
    automatic_reboot: bool = False
    remove_unused_dependencies: bool = True

    @model_validator(mode="before")
    @classmethod
    def _infer_enabled(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = dict(data)
            if "enabled" not in data and data.get("automatic_security_updates"):
                data["enabled"] = True
            if data.get("enabled") and "automatic_security_updates" not in data:
                data["automatic_security_updates"] = True
        return data


class MonitoringConfig(BaseModel):
    """Host monitoring, Prometheus node_exporter, and journald retention settings."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    install_node_exporter: bool = True
    node_exporter_listen_address: str = "127.0.0.1:9100"
    journald_max_use: str | None = "500M"
    install_cli_tools: bool = False

    @field_validator("node_exporter_listen_address")
    @classmethod
    def _validate_listen_address(cls, value: str) -> str:
        host, port = parse_listen_address(value)
        return f"{host}:{port}"

    @field_validator("journald_max_use")
    @classmethod
    def _validate_journald_max_use(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            return None
        if not SIZE_UNIT_RE.match(cleaned):
            raise ValueError(
                f"Invalid journald_max_use '{value}'. Use a size such as '200M' or '1G'."
            )
        return cleaned


class BackupsConfig(BaseModel):
    """Automated Restic backup configuration (strictly secret-free)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    tool: Literal["restic"] = "restic"
    source_paths: list[str] = Field(default_factory=lambda: ["/etc", "/home"])
    repository: str | None = None
    password_file: str = "/etc/serversetup/restic-password"  # noqa: S105  # file path, not secret
    schedule: Literal["daily", "weekly", "hourly"] = "daily"
    retention_daily: int = Field(default=7, ge=1, le=90)
    retention_weekly: int = Field(default=4, ge=0, le=52)
    retention_monthly: int = Field(default=6, ge=0, le=36)

    @field_validator("source_paths")
    @classmethod
    def _validate_source_paths(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in value:
            path = raw.strip().rstrip("/")
            if not path:
                raise ValueError("Do not back up '/' directly; specify directories like '/etc'.")
            if ".." in path or not SAFE_ABS_PATH_RE.match(path):
                raise ValueError(
                    f"Invalid backup source path '{raw}'. Use clean absolute paths without '..'."
                )
            if path not in seen:
                seen.add(path)
                cleaned.append(path)
        return cleaned

    @field_validator("repository")
    @classmethod
    def _validate_repository(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if URI_INLINE_CREDS_RE.search(cleaned):
            raise ValueError(
                "Repository URI must not include inline credentials (user:pass@). "
                "Store credentials in a root-owned 0600 file on the server."
            )
        if ".." in cleaned:
            raise ValueError("Repository path must not contain '..'.")
        if SAFE_ABS_PATH_RE.match(cleaned) or BACKUP_URI_SCHEME_RE.match(cleaned):
            return cleaned
        raise ValueError(
            f"Invalid backup repository '{cleaned}'. Provide an absolute local path "
            "(e.g. '/var/backups/restic') or a Restic URI (e.g. 'sftp:backup@host:/srv/repo')."
        )

    @field_validator("password_file")
    @classmethod
    def _validate_password_file(cls, value: str) -> str:
        cleaned = value.strip()
        if ".." in cleaned or not SAFE_ABS_PATH_RE.match(cleaned):
            raise ValueError(
                f"Invalid password_file path '{value}'. Use a clean absolute path such as "
                "'/etc/serversetup/restic-password'."
            )
        return cleaned


class ServerConfig(BaseModel):
    """Top-level validated ServerSetup configuration."""

    model_config = ConfigDict(extra="forbid")

    version: Literal["1"] = CONFIG_SCHEMA_VERSION
    system: SystemConfig = Field(default_factory=SystemConfig)
    ssh: SSHConfig = Field(default_factory=SSHConfig)
    firewall: FirewallConfig = Field(default_factory=FirewallConfig)
    fail2ban: Fail2banConfig = Field(default_factory=Fail2banConfig)
    docker: DockerConfig = Field(default_factory=DockerConfig)
    users: list[UserSpec] = Field(default_factory=list)
    updates: UpdatesConfig = Field(default_factory=UpdatesConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)
    backups: BackupsConfig = Field(default_factory=BackupsConfig)

    def enabled_modules(self) -> list[str]:
        """Return the ordered list of enabled module identifiers."""
        enabled: list[str] = []
        if self.system.enabled:
            enabled.append("system")
        if self.users:
            enabled.append("users")
        if self.ssh.enabled:
            enabled.append("ssh")
        if self.firewall.enabled:
            enabled.append("firewall")
        if self.fail2ban.enabled:
            enabled.append("fail2ban")
        if self.docker.enabled:
            enabled.append("docker")
        if self.updates.enabled and self.updates.automatic_security_updates:
            enabled.append("updates")
        if self.monitoring.enabled:
            enabled.append("monitoring")
        if self.backups.enabled:
            enabled.append("backups")
        return enabled

    def effective_ssh_port(self, active_ssh_port: int | None = None) -> int:
        """Return the SSH port that will be active after configuration."""
        if self.ssh.enabled:
            return self.ssh.port
        return active_ssh_port or 22

    def to_ansible_vars(self, active_ssh_port: int | None = None) -> dict[str, Any]:
        """Serialize configuration into Ansible extra-vars for site.yml."""
        ssh_port = self.effective_ssh_port(active_ssh_port)
        all_groups = sorted({grp for user in self.users for grp in user.groups})
        return {
            "serversetup_version": __version__,
            "serversetup_backup_root": "/var/backups/serversetup",
            # Module enablement flags
            "serversetup_system_enabled": self.system.enabled,
            "serversetup_users_enabled": bool(self.users),
            "serversetup_ssh_enabled": self.ssh.enabled,
            "serversetup_firewall_enabled": self.firewall.enabled,
            "serversetup_fail2ban_enabled": self.fail2ban.enabled,
            "serversetup_docker_enabled": self.docker.enabled,
            "serversetup_updates_enabled": (
                self.updates.enabled and self.updates.automatic_security_updates
            ),
            "serversetup_monitoring_enabled": self.monitoring.enabled,
            "serversetup_backups_enabled": self.backups.enabled,
            # System role variables
            "serversetup_system": {
                "hostname": self.system.hostname or "",
                "timezone": self.system.timezone or "",
                "locale": self.system.locale or "",
                "update_package_index": self.system.update_package_index,
                "upgrade_packages": self.system.upgrade_packages,
                "configure_swap": self.system.configure_swap,
                "swap_size_mb": self.system.swap_size_mb,
                "apply_sysctl_hardening": self.system.apply_sysctl_hardening,
            },
            # Users role variables
            "serversetup_groups": all_groups,
            "serversetup_users": [
                {
                    "username": user.username,
                    "sudo": user.sudo,
                    "groups": user.groups,
                    "shell": user.shell,
                    "ssh_authorized_keys": user.ssh_authorized_keys,
                    "create_home": user.create_home,
                    "overwrite_authorized_keys": user.overwrite_authorized_keys,
                }
                for user in self.users
            ],
            # SSH role variables
            "serversetup_ssh": {
                "port": self.ssh.port,
                "pubkey_authentication": self.ssh.pubkey_authentication,
                "password_authentication": self.ssh.password_authentication,
                "permit_root_login": self.ssh.permit_root_login_value,
                "max_auth_tries": self.ssh.max_auth_tries,
                "x11_forwarding": self.ssh.x11_forwarding,
                "allow_password_disable_without_key_check": (
                    self.ssh.allow_password_disable_without_key_check
                ),
            },
            # Firewall role variables
            "serversetup_firewall": {
                "default_incoming": self.firewall.default_incoming,
                "default_outgoing": self.firewall.default_outgoing,
                "allow_ssh": self.firewall.allow_ssh,
                "ssh_port": ssh_port,
                "active_ssh_port": active_ssh_port or ssh_port,
                "rules": self.firewall.effective_rules(
                    ssh_port=ssh_port,
                    active_ssh_port=active_ssh_port,
                ),
            },
            # Fail2ban role variables
            "serversetup_fail2ban": {
                "bantime": self.fail2ban.bantime,
                "findtime": self.fail2ban.findtime,
                "maxretry": self.fail2ban.maxretry,
                "ignore_ips": self.fail2ban.ignore_ips,
                "enable_sshd_jail": self.fail2ban.enable_sshd_jail,
                "ssh_port": ssh_port,
            },
            # Docker role variables
            "serversetup_docker": {
                "install_compose_plugin": self.docker.install_compose_plugin,
                "enable_service": self.docker.enable_service,
                "docker_users": self.docker.docker_users,
            },
            # Updates role variables
            "serversetup_updates": {
                "automatic_security_updates": self.updates.automatic_security_updates,
                "update_package_lists_interval": self.updates.update_package_lists_interval,
                "unattended_upgrade_interval": self.updates.unattended_upgrade_interval,
                "autoclean_interval": self.updates.autoclean_interval,
                "automatic_reboot": self.updates.automatic_reboot,
                "remove_unused_dependencies": self.updates.remove_unused_dependencies,
            },
            # Monitoring role variables
            "serversetup_monitoring": {
                "install_node_exporter": self.monitoring.install_node_exporter,
                "node_exporter_listen_address": self.monitoring.node_exporter_listen_address,
                "journald_max_use": self.monitoring.journald_max_use or "",
                "install_cli_tools": self.monitoring.install_cli_tools,
            },
            # Backups role variables
            "serversetup_backups": {
                "tool": self.backups.tool,
                "source_paths": self.backups.source_paths,
                "repository": self.backups.repository or "",
                "password_file": self.backups.password_file,
                "schedule": self.backups.schedule,
                "retention_daily": self.backups.retention_daily,
                "retention_weekly": self.backups.retention_weekly,
                "retention_monthly": self.backups.retention_monthly,
            },
        }

    def to_clean_dict(self) -> dict[str, Any]:
        """Convert to a clean, YAML-friendly dictionary with zero secrets."""
        raw = self.model_dump(mode="python")
        _check_no_secrets(raw)
        return raw


def load_config_dict(data: Any) -> ServerConfig:
    """Validate and construct a ServerConfig from a parsed dictionary."""
    if not isinstance(data, dict):
        raise ConfigurationError("Configuration must be a YAML mapping (key-value object).")

    _check_no_secrets(data)

    raw_version = data.get("version")
    if raw_version is not None and str(raw_version) != CONFIG_SCHEMA_VERSION:
        raise ConfigurationError(
            f"Unsupported configuration schema version '{raw_version}'. "
            f"Supported version: '{CONFIG_SCHEMA_VERSION}'."
        )
    if isinstance(raw_version, int):
        data = dict(data)
        data["version"] = str(raw_version)

    try:
        return ServerConfig.model_validate(data)
    except ValidationError as exc:
        messages = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err["loc"])
            messages.append(f"  - {loc or 'root'}: {err['msg']}")
        raise ConfigurationError(
            "Configuration validation failed:\n" + "\n".join(messages)
        ) from exc


def load_config_file(path: Path | str) -> ServerConfig:
    """Safely load and validate a ServerSetup YAML configuration file."""
    file_path = Path(path)
    if not file_path.exists():
        raise ConfigurationError(f"Configuration file not found: {file_path}")
    if not file_path.is_file():
        raise ConfigurationError(f"Configuration path is not a regular file: {file_path}")

    try:
        content = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigurationError(f"Unable to read configuration file '{file_path}': {exc}") from exc

    try:
        parsed = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML syntax in '{file_path}': {exc}") from exc

    if parsed is None:
        raise ConfigurationError(f"Configuration file '{file_path}' is empty.")

    return load_config_dict(parsed)


def dump_config_yaml(
    config: ServerConfig,
    *,
    include_header: bool = True,
    header_comment: str | None = None,
) -> str:
    """Serialize a ServerConfig into clean, deterministic YAML without secrets."""
    payload = config.to_clean_dict()
    rendered = yaml.safe_dump(
        payload,
        sort_keys=False,
        default_flow_style=False,
        allow_unicode=False,
        indent=2,
    )
    if not include_header:
        return rendered

    header = header_comment or (
        f"# ServerSetup v{__version__} Configuration\n"
        "# Review this file before applying with: serversetup apply --config <file>\n"
        "# Security notice: Never store passwords or private SSH keys in this file.\n"
    )
    if not header.endswith("\n"):
        header += "\n"
    return header + "\n" + rendered


def save_config_file(
    config: ServerConfig,
    path: Path | str,
    *,
    header_comment: str | None = None,
    mode: int = 0o644,
) -> Path:
    """Atomically write a validated ServerConfig to a YAML file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    yaml_text = dump_config_yaml(config, include_header=True, header_comment=header_comment)

    fd, tmp_name = tempfile.mkstemp(prefix=".serversetup-", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(yaml_text)
        os.chmod(tmp_path, mode)
        tmp_path.replace(target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return target


def list_profiles() -> list[str]:
    """Return available built-in configuration profile names."""
    profiles_dir = get_profiles_dir()
    return sorted(p.stem for p in profiles_dir.glob("*.yml") if p.is_file())


def load_profile(name: str) -> ServerConfig:
    """Load a built-in configuration profile by name (e.g. 'minimal')."""
    safe_name = name.strip().lower()
    if "/" in safe_name or "\\" in safe_name or ".." in safe_name:
        raise ConfigurationError(f"Invalid profile name: '{name}'.")
    profiles_dir = get_profiles_dir()
    profile_path = profiles_dir / f"{safe_name}.yml"
    if not profile_path.is_file():
        available = ", ".join(list_profiles()) or "none"
        raise ConfigurationError(f"Unknown profile '{name}'. Available profiles: {available}.")
    return load_config_file(profile_path)

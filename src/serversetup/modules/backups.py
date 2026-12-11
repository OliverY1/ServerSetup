"""Automated Restic backups configuration module."""

from __future__ import annotations

import questionary

from serversetup.config import (
    BACKUP_URI_SCHEME_RE,
    SAFE_ABS_PATH_RE,
    URI_INLINE_CREDS_RE,
    ServerConfig,
)
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI


def _validate_source_paths_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return "Provide at least one directory path (e.g. /etc, /home)."
    paths = [p.strip().rstrip("/") for p in cleaned.split(",") if p.strip()]
    if not paths:
        return "Provide at least one directory path."
    for path in paths:
        if not path:
            return "Do not back up '/' directly; specify directories like '/etc'."
        if ".." in path or not SAFE_ABS_PATH_RE.match(path):
            return f"Invalid path '{path}'. Use clean absolute paths without '..'."
    return True


def _validate_repository_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return "Backup repository path or URI is required."
    if URI_INLINE_CREDS_RE.search(cleaned):
        return "Never include inline credentials (user:pass@) in repository URIs."
    if ".." in cleaned:
        return "Repository path must not contain '..'."
    if SAFE_ABS_PATH_RE.match(cleaned) or BACKUP_URI_SCHEME_RE.match(cleaned):
        return True
    return (
        "Provide an absolute local path (e.g. /var/backups/restic) or a Restic URI "
        "(e.g. sftp:backup@host:/srv/repo)."
    )


def _validate_password_file_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned or ".." in cleaned or not SAFE_ABS_PATH_RE.match(cleaned):
        return "Enter a clean absolute path (e.g. /etc/serversetup/restic-password)."
    return True


class BackupsModule(ConfigModule):
    """Interactive module for configuring scheduled, secret-free Restic backups."""

    key = "backups"
    title = "Automated Backups (Restic)"
    prompt_question = "Would you like to configure automated backups (Restic)?"
    is_core = False
    short_description = (
        "Install Restic and configure a hardened systemd timer for encrypted, "
        "deduplicated backups while keeping passphrases strictly out of YAML."
    )
    detailed_description = (
        "Configures automated Restic backups with strict secret separation:\n"
        "  • Installs restic from Debian/Ubuntu repositories.\n"
        "  • Deploys /usr/local/sbin/serversetup-backup and a systemd timer.\n"
        "  • Applies automated snapshot retention (daily/weekly/monthly).\n"
        "  • Security: ServerSetup never stores backup passphrases or cloud keys in YAML. "
        "You provide only the path to a root-owned (0600) password file on the server."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return config.backups.enabled

    def disable(self, config: ServerConfig) -> None:
        config.backups.enabled = False

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        return (
            f"restic ({config.backups.schedule}) -> {config.backups.repository or 'unset'}, "
            f"paths={','.join(config.backups.source_paths)}"
        )

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        return [
            (self.key, "Install Restic", "restic + /etc/serversetup (0700)"),
            (
                self.key,
                "Deploy backup script & timer",
                f"schedule={config.backups.schedule}, repo={config.backups.repository}, "
                f"password_file={config.backups.password_file}",
            ),
        ]

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        config.backups.enabled = True

        ui.show_notice_panel(
            "Secret-Free Backup Policy",
            "ServerSetup never stores backup passwords or cloud secret keys in YAML files. "
            "After applying, create the root-owned (chmod 600) password file on the server "
            "and initialize the Restic repository before the first scheduled run.",
            style="cyan",
        )

        default_sources = ", ".join(config.backups.source_paths or ["/etc", "/home"])
        raw_sources = ui.ask_text(
            "Directories to back up (comma-separated absolute paths):",
            default=default_sources,
            validate=_validate_source_paths_input,
        ).strip()
        config.backups.source_paths = [
            p.strip().rstrip("/") for p in raw_sources.split(",") if p.strip()
        ]

        config.backups.repository = ui.ask_text(
            "Restic repository path or URI (e.g. /var/backups/restic or sftp:backup@host:/repo):",
            default=config.backups.repository or "/var/backups/restic",
            validate=_validate_repository_input,
        ).strip()

        config.backups.password_file = ui.ask_text(
            "Path on server for root-owned (0600) Restic password file:",
            default=config.backups.password_file,
            validate=_validate_password_file_input,
        ).strip()

        config.backups.schedule = ui.ask_select(
            "Select backup schedule:",
            choices=[
                questionary.Choice("Daily (Recommended)", value="daily"),
                questionary.Choice("Weekly", value="weekly"),
                questionary.Choice("Hourly", value="hourly"),
            ],
            default=config.backups.schedule,
        )

"""Users and Permissions configuration module."""

from __future__ import annotations

from pathlib import Path

from serversetup.config import (
    ALLOWED_SSH_KEY_PREFIXES,
    GROUPNAME_RE,
    PRIVATE_KEY_MARKER_RE,
    USERNAME_RE,
    ServerConfig,
    UserSpec,
)
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI


def _validate_username_input(existing: set[str]) -> callable:
    def _validator(value: str) -> bool | str:
        name = value.strip()
        if not name:
            return "Username cannot be empty."
        if name == "root":
            return "Do not manage 'root' here; create a dedicated administrative user instead."
        if not USERNAME_RE.match(name):
            return "Use lowercase letters, digits, '_' or '-', starting with a letter or '_'."
        if name in existing:
            return f"User '{name}' is already in the configuration."
        return True

    return _validator


def _validate_groups_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return True
    for raw in cleaned.split(","):
        grp = raw.strip()
        if grp and not GROUPNAME_RE.match(grp):
            return f"Invalid group name '{grp}'."
    return True


def _validate_public_key(value: str) -> bool | str:
    key = value.strip()
    if not key:
        return "SSH public key cannot be empty."
    if PRIVATE_KEY_MARKER_RE.search(key):
        return "Private key detected! Provide only an SSH PUBLIC key (e.g. ~/.ssh/id_ed25519.pub)."
    if "\n" in key or "\r" in key:
        return "Provide a single-line SSH public key."
    if not any(key.startswith(prefix) for prefix in ALLOWED_SSH_KEY_PREFIXES):
        return "Key must start with a valid OpenSSH type such as 'ssh-ed25519 ' or 'ssh-rsa '."
    parts = key.split()
    if len(parts) < 2 or len(parts[1]) < 32:
        return "SSH public key appears incomplete."
    return True


class UsersModule(ConfigModule):
    """Interactive module for creating Linux users, groups, sudo access, and SSH keys."""

    key = "users"
    title = "Users and Permissions"
    prompt_question = "Would you like to create or configure Linux users?"
    is_core = True
    short_description = (
        "Create administrative or standard user accounts, configure sudo access, "
        "assign groups, and install SSH public keys safely."
    )
    detailed_description = (
        "Using a dedicated administrative user instead of logging in directly as root "
        "improves auditability and reduces accidental damage:\n"
        "  • Accounts are created with home directories and secure permissions.\n"
        "  • Sudo privileges are granted via the 'sudo' group and validated drop-in rules.\n"
        "  • SSH public keys are appended to ~/.ssh/authorized_keys without overwriting "
        "existing keys.\n"
        "  • Passwords and private SSH keys are never collected or stored in YAML."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return bool(config.users)

    def disable(self, config: ServerConfig) -> None:
        config.users = []

    def disabled_summary(self) -> str:
        return "No users managed"

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        return ", ".join(
            f"{u.username} ({'sudo' if u.sudo else 'standard'}, "
            f"{len(u.ssh_authorized_keys)} key(s))"
            for u in config.users
        )

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        items: list[tuple[str, str, str]] = []
        all_groups = sorted({grp for u in config.users for grp in u.groups})
        if all_groups:
            items.append((self.key, "Ensure groups", ", ".join(all_groups)))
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
            items.append((self.key, "Ensure user account", detail))
        return items

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        if config.users:
            existing_names = ", ".join(u.username for u in config.users)
            action = ui.ask_select(
                f"Existing configured users: {existing_names}. What would you like to do?",
                choices=[
                    "Keep existing users and add another",
                    "Keep existing users as-is",
                    "Replace user list from scratch",
                ],
            )
            if action == "Keep existing users as-is":
                return
            if action == "Replace user list from scratch":
                config.users = []

        while True:
            existing_usernames = {u.username for u in config.users}
            username = ui.ask_text(
                "Enter username to create/configure:",
                default="admin" if "admin" not in existing_usernames else "",
                validate=_validate_username_input(existing_usernames),
            ).strip()

            sudo = ui.ask_confirm(
                f"Grant sudo (administrative) privileges to '{username}'?",
                default=True,
            )

            groups_raw = ui.ask_text(
                f"Additional groups for '{username}' (comma-separated, leave blank for none):",
                default="",
                validate=_validate_groups_input,
            ).strip()
            groups = [g.strip() for g in groups_raw.split(",") if g.strip()]

            ssh_keys: list[str] = []
            if ui.ask_confirm(
                f"Add an SSH public key for '{username}'? (recommended before disabling passwords)",
                default=True,
            ):
                ssh_keys = self._collect_ssh_keys(ui, username)

            config.users.append(
                UserSpec(  # noqa: S604  # login shell path, not subprocess shell=True
                    username=username,
                    sudo=sudo,
                    groups=groups,
                    shell="/bin/bash",
                    ssh_authorized_keys=ssh_keys,
                    create_home=True,
                    overwrite_authorized_keys=False,
                )
            )
            ui.success(
                f"Added user '{username}' (existing SSH keys on the server will be preserved)."
            )

            if not ui.ask_confirm("Would you like to add another user?", default=False):
                break

    def _collect_ssh_keys(self, ui: TerminalUI, username: str) -> list[str]:
        keys: list[str] = []
        while True:
            method = ui.ask_select(
                f"How would you like to provide an SSH public key for '{username}'?",
                choices=[
                    "Paste SSH public key directly",
                    "Load from a local .pub file path",
                    "Skip adding SSH key",
                ],
            )
            if method == "Skip adding SSH key":
                break
            if method == "Paste SSH public key directly":
                key = ui.ask_text(
                    "Paste SSH public key (e.g. ssh-ed25519 AAAA...):",
                    validate=_validate_public_key,
                ).strip()
                keys.append(key)
            else:
                path_str = ui.ask_text(
                    "Path to SSH public key file (e.g. ~/.ssh/id_ed25519.pub):"
                ).strip()
                pub_path = Path(path_str).expanduser()
                if not pub_path.is_file():
                    ui.warning(f"File not found: {pub_path}")
                    continue
                content = pub_path.read_text(encoding="utf-8", errors="ignore").strip()
                first_line = next(
                    (
                        line.strip()
                        for line in content.splitlines()
                        if line.strip() and not line.strip().startswith("#")
                    ),
                    "",
                )
                validation = _validate_public_key(first_line)
                if validation is not True:
                    ui.warning(str(validation))
                    continue
                keys.append(first_line)
                ui.success(f"Loaded public key from {pub_path}.")

            if not ui.ask_confirm(f"Add another SSH public key for '{username}'?", default=False):
                break
        return keys

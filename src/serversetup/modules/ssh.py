"""SSH Security configuration module."""

from __future__ import annotations

import questionary

from serversetup.config import ServerConfig
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI


def _validate_port_input(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned.isdigit():
        return "Enter a numeric TCP port between 1 and 65535."
    port = int(cleaned)
    if not 1 <= port <= 65535:
        return "Port must be between 1 and 65535."
    return True


class SSHModule(ConfigModule):
    """Interactive module for hardening OpenSSH daemon settings safely."""

    key = "ssh"
    title = "SSH Security"
    prompt_question = "Would you like to configure SSH security?"
    is_core = True
    short_description = (
        "Harden SSH access using a dedicated drop-in file while validating sshd "
        "configuration before restarting and guarding against accidental lockout."
    )
    detailed_description = (
        "Applies best-practice OpenSSH hardening without blindly overwriting "
        "/etc/ssh/sshd_config:\n"
        "  • Writes a managed drop-in file (/etc/ssh/sshd_config.d/99-serversetup.conf).\n"
        "  • Backs up existing SSH configuration files before modifying them.\n"
        "  • Validates syntax with 'sshd -t' before restarting the SSH service.\n"
        "  • Refuses to disable password authentication unless valid SSH key access "
        "is verified or you explicitly accept the documented access risk."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return config.ssh.enabled

    def disable(self, config: ServerConfig) -> None:
        config.ssh.enabled = False

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        pubkey_str = "on" if config.ssh.pubkey_authentication else "off"
        pw_str = "on" if config.ssh.password_authentication else "off"
        return (
            f"port={config.ssh.port}, pubkey={pubkey_str}, "
            f"password_auth={pw_str}, "
            f"root_login={config.ssh.permit_root_login_value}"
        )

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        pubkey_flag = "yes" if config.ssh.pubkey_authentication else "no"
        pw_flag = "yes" if config.ssh.password_authentication else "no"
        return [
            (
                self.key,
                "Backup & deploy drop-in",
                "/etc/ssh/sshd_config.d/10-serversetup.conf (validated with sshd -t)",
            ),
            (
                self.key,
                "Enforce SSH policy",
                f"Port={config.ssh.port}, PubkeyAuth={pubkey_flag}, "
                f"PasswordAuth={pw_flag}, "
                f"PermitRootLogin={config.ssh.permit_root_login_value}",
            ),
        ]

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        config.ssh.enabled = True
        ssh_state = system_info.ssh_inspection

        # Show inspected SSH summary before asking questions
        has_config_keys = any(bool(u.ssh_authorized_keys) for u in config.users)
        has_host_keys = ssh_state.authorized_keys_found
        key_summary = (
            f"Detected SSH port: {ssh_state.active_ssh_port or ssh_state.configured_port}\n"
            f"Existing authorized_keys on host: {'Yes' if has_host_keys else 'None detected'}\n"
            f"SSH keys configured in ServerSetup users: {'Yes' if has_config_keys else 'No'}"
        )
        ui.show_notice_panel("Current SSH Inspection", key_summary, style="cyan")

        config.ssh.pubkey_authentication = ui.ask_confirm(
            "Enable SSH public key authentication?",
            default=config.ssh.pubkey_authentication,
        )

        # Password authentication safeguard
        if config.ssh.pubkey_authentication:
            wants_disable_pw = ui.ask_confirm(
                "Disable SSH password authentication? (recommended when SSH keys are in place)",
                default=(has_config_keys or has_host_keys),
            )
            if wants_disable_pw:
                if has_config_keys or has_host_keys:
                    config.ssh.password_authentication = False
                    config.ssh.allow_password_disable_without_key_check = False
                else:
                    ui.show_notice_panel(
                        "SSH Lockout Warning",
                        "No SSH public keys were found on this host or in the users you "
                        "configured. Disabling password authentication without verified SSH "
                        "key access can permanently lock you out of remote SSH access.",
                        style="red",
                    )
                    choice = ui.ask_select(
                        "How would you like to proceed with SSH password authentication?",
                        choices=[
                            questionary.Choice(
                                "Keep password authentication enabled (Recommended)",
                                value="keep",
                            ),
                            questionary.Choice(
                                "Disable password auth anyway (I accept the lockout risk)",
                                value="force",
                            ),
                        ],
                    )
                    if choice == "force":
                        config.ssh.password_authentication = False
                        config.ssh.allow_password_disable_without_key_check = True
                    else:
                        config.ssh.password_authentication = True
                        config.ssh.allow_password_disable_without_key_check = False
            else:
                config.ssh.password_authentication = True
                config.ssh.allow_password_disable_without_key_check = False
        else:
            ui.warning(
                "Public key authentication is disabled; keeping password authentication "
                "enabled to prevent SSH lockout."
            )
            config.ssh.password_authentication = True
            config.ssh.allow_password_disable_without_key_check = False

        root_policy = ui.ask_select(
            "Select root SSH login policy:",
            choices=[
                questionary.Choice("Disable root login (Recommended)", value=False),
                questionary.Choice(
                    "Allow root login with SSH keys only (prohibit-password)",
                    value="prohibit-password",
                ),
                questionary.Choice("Allow root login with password (Not recommended)", value=True),
            ],
            default=config.ssh.permit_root_login,
        )
        config.ssh.permit_root_login = root_policy

        default_port = config.ssh.port or ssh_state.active_ssh_port or ssh_state.configured_port
        if ui.ask_confirm(
            f"Change SSH port? (current target: {default_port})",
            default=(config.ssh.port != 22),
        ):
            port_str = ui.ask_text(
                "Enter new SSH TCP port (1-65535):",
                default=str(default_port),
                validate=_validate_port_input,
            ).strip()
            config.ssh.port = int(port_str)
            if config.ssh.port != 22:
                ui.warning(
                    f"After applying, verify SSH login on port {config.ssh.port} in a new "
                    "terminal before closing your existing session."
                )
        else:
            config.ssh.port = default_port

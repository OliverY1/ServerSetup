"""Docker Engine and Compose configuration module."""

from __future__ import annotations

from serversetup.config import USERNAME_RE, ServerConfig
from serversetup.detector import SystemInfo
from serversetup.modules.base import ConfigModule
from serversetup.terminal import TerminalUI


def _validate_extra_users(value: str) -> bool | str:
    cleaned = value.strip()
    if not cleaned:
        return True
    for raw in cleaned.split(","):
        name = raw.strip()
        if not name:
            continue
        if name == "root":
            return "Do not add 'root' to docker users."
        if not USERNAME_RE.match(name):
            return f"Invalid Linux username '{name}'."
    return True


class DockerModule(ConfigModule):
    """Interactive module for installing Docker Engine via official repositories."""

    key = "docker"
    title = "Docker"
    prompt_question = "Would you like to install Docker Engine?"
    is_core = False
    short_description = (
        "Install Docker Engine and Docker Compose from Docker's official signed "
        "APT repository, enable the service, and verify the installation."
    )
    detailed_description = (
        "Installs Docker cleanly using Docker's official Debian/Ubuntu repository:\n"
        "  • Downloads and verifies Docker's official GPG signing key.\n"
        "  • Configures an authenticated deb822 APT repository source.\n"
        "  • Installs docker-ce, docker-ce-cli, containerd.io, and optionally "
        "docker-compose-plugin.\n"
        "  • Enables and starts the docker systemd service.\n"
        "  • Security warning: adding a user to the 'docker' group effectively grants "
        "root-level privileges on the host."
    )

    def is_enabled(self, config: ServerConfig) -> bool:
        return config.docker.enabled

    def disable(self, config: ServerConfig) -> None:
        config.docker.enabled = False

    def summary(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> str:
        dk_parts = [
            f"compose={'yes' if config.docker.install_compose_plugin else 'no'}",
            f"service={'enabled' if config.docker.enable_service else 'disabled'}",
        ]
        if config.docker.docker_users:
            dk_parts.append(f"users={','.join(config.docker.docker_users)}")
        return ", ".join(dk_parts)

    def plan_items(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
    ) -> list[tuple[str, str, str]]:
        pkgs = "docker-ce, docker-ce-cli, containerd.io, docker-buildx-plugin"
        if config.docker.install_compose_plugin:
            pkgs += ", docker-compose-plugin"
        items: list[tuple[str, str, str]] = [
            (
                self.key,
                "Configure official Docker repo",
                "Verify GPG key & configure deb822 repository",
            ),
            (self.key, "Install Docker Engine", pkgs),
        ]
        if config.docker.enable_service:
            items.append(
                (self.key, "Enable Docker service", "systemd docker.service enabled & started")
            )
        if config.docker.docker_users:
            items.append(
                (
                    self.key,
                    "Add users to docker group",
                    f"{', '.join(config.docker.docker_users)} (root-equivalent privilege)",
                )
            )
        return items

    def configure(
        self,
        config: ServerConfig,
        ui: TerminalUI,
        system_info: SystemInfo,
    ) -> None:
        config.docker.enabled = True

        config.docker.install_compose_plugin = ui.ask_confirm(
            "Install the Docker Compose plugin (docker compose)?",
            default=config.docker.install_compose_plugin,
        )
        config.docker.enable_service = ui.ask_confirm(
            "Enable and start the Docker service automatically on boot?",
            default=config.docker.enable_service,
        )

        ui.show_notice_panel(
            "Docker Group Privilege Notice",
            "Adding a Linux user to the 'docker' group allows running containers without "
            "sudo, which effectively grants root-level privileges on the host system. "
            "Only add trusted administrative accounts.",
            style="yellow",
        )

        selected_users: list[str] = []
        if ui.ask_confirm(
            "Add one or more users to the 'docker' group?",
            default=bool(config.docker.docker_users),
        ):
            configured_users = [u.username for u in config.users]
            if configured_users:
                selected_users.extend(
                    ui.ask_checkbox(
                        "Select configured users to add to the 'docker' group:",
                        choices=configured_users,
                    )
                )

            extra_raw = ui.ask_text(
                "Additional existing usernames for the 'docker' group "
                "(comma-separated, leave blank for none):",
                default=",".join(
                    u for u in config.docker.docker_users if u not in configured_users
                ),
                validate=_validate_extra_users,
            ).strip()
            for token in extra_raw.split(","):
                name = token.strip()
                if name and name not in selected_users:
                    selected_users.append(name)

        config.docker.docker_users = selected_users

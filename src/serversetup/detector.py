"""Operating system, environment, and SSH/firewall state detection."""

from __future__ import annotations

import contextlib
import os
import platform
import pwd
import re
import shutil
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

SUPPORTED_OS: dict[tuple[str, str], str] = {
    ("debian", "12"): "Debian 12 (Bookworm)",
    ("debian", "13"): "Debian 13 (Trixie)",
    ("ubuntu", "22.04"): "Ubuntu 22.04 LTS (Jammy)",
    ("ubuntu", "24.04"): "Ubuntu 24.04 LTS (Noble)",
}


@dataclass
class SSHInspection:
    """Snapshot of the current host SSH daemon and authorized key state."""

    sshd_installed: bool = False
    sshd_config_exists: bool = False
    active_ssh_connection: bool = False
    active_ssh_port: int | None = None
    configured_port: int = 22
    password_auth_setting: str | None = None
    root_login_setting: str | None = None
    authorized_keys_found: bool = False
    authorized_keys_paths: list[str] = field(default_factory=list)


@dataclass
class SystemInfo:
    """Detected operating system and runtime environment details."""

    os_id: str
    os_name: str
    os_version: str
    os_codename: str
    pretty_name: str
    architecture: str
    package_manager: str | None
    is_root: bool
    has_sudo: bool
    ansible_available: bool
    ansible_version: str | None
    ansible_playbook_path: str | None
    internet_connected: bool | None
    is_supported: bool
    compatibility_reason: str
    hostname: str
    timezone: str | None
    ufw_installed: bool
    docker_installed: bool
    ssh_inspection: SSHInspection = field(default_factory=SSHInspection)

    @property
    def display_os(self) -> str:
        """Human-friendly OS display string for the terminal header."""
        if self.os_id == "debian" and self.os_version:
            return f"Debian {self.os_version}"
        if self.os_id == "ubuntu" and self.os_version:
            return (
                f"Ubuntu {self.os_version} LTS"
                if self.is_supported
                else f"Ubuntu {self.os_version}"
            )
        return self.pretty_name or f"{self.os_name} {self.os_version}".strip() or "Unknown Linux"

    def to_dict(self) -> dict[str, object]:
        """Serialize SystemInfo into a JSON-compatible dictionary."""
        return asdict(self)


def parse_os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    """Parse key=value pairs from an /etc/os-release file safely."""
    data: dict[str, str] = {}
    if not path.is_file():
        return data

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return data

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw_val = stripped.split("=", 1)
        val = raw_val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        data[key.strip()] = val
    return data


def evaluate_os_support(
    os_id: str,
    os_version: str,
    package_manager: str | None,
) -> tuple[bool, str]:
    """Determine whether the detected OS is officially supported by ServerSetup v0.1.0."""
    norm_id = os_id.strip().lower()
    norm_version = os_version.strip()

    # Debian sometimes reports minor versions (e.g. 12.6); normalize to major version.
    lookup_version = (
        norm_version.split(".", 1)[0] if norm_id == "debian" and norm_version else norm_version
    )

    if (norm_id, lookup_version) not in SUPPORTED_OS:
        supported_list = ", ".join(SUPPORTED_OS.values())
        detected = f"{os_id or 'unknown'} {os_version or 'unknown'}".strip()
        return (
            False,
            f"Unsupported operating system '{detected}'. "
            f"ServerSetup v0.1.0 supports: {supported_list}.",
        )

    if package_manager != "apt":
        return (
            False,
            "Required package manager 'apt' (apt-get) was not found on this system.",
        )

    return True, f"Supported ({SUPPORTED_OS[(norm_id, lookup_version)]})"


def find_ansible_playbook() -> str | None:
    """Locate the ansible-playbook executable, preferring the active Python environment."""
    candidates = [
        Path(sys.executable).parent / "ansible-playbook",
        Path(sys.prefix) / "bin" / "ansible-playbook",
    ]
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("ansible-playbook")


def detect_ansible_version(ansible_playbook_path: str | None) -> str | None:
    """Inspect the installed ansible-core version string."""
    if not ansible_playbook_path:
        return None
    try:
        proc = subprocess.run(
            [ansible_playbook_path, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if proc.returncode != 0 or not proc.stdout:
        return None
    first_line = proc.stdout.splitlines()[0].strip()
    match = re.search(r"core\s+([0-9]+\.[0-9]+(?:\.[0-9]+)?)", first_line)
    if match:
        return match.group(1)
    return first_line


def check_internet_connectivity(timeout: float = 2.0) -> bool:
    """Check whether package repositories are reachable over HTTPS (port 443)."""
    endpoints = (
        ("deb.debian.org", 443),
        ("archive.ubuntu.com", 443),
    )
    for host, port in endpoints:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def detect_timezone(timezone_file: Path = Path("/etc/timezone")) -> str | None:
    """Read the host's configured IANA timezone if available."""
    if timezone_file.is_file():
        try:
            content = timezone_file.read_text(encoding="utf-8").strip()
            if content:
                return content
        except OSError:
            pass

    localtime = Path("/etc/localtime")
    if localtime.is_symlink():
        try:
            resolved = str(localtime.resolve())
            marker = "/zoneinfo/"
            if marker in resolved:
                return resolved.split(marker, 1)[1]
        except OSError:
            pass
    return None


def _parse_sshd_directives(paths: list[Path]) -> dict[str, str]:
    """Read effective SSH directives from sshd_config and drop-ins (first match wins)."""
    directives: dict[str, str] = {}
    for cfg_path in paths:
        if not cfg_path.is_file():
            continue
        try:
            lines = cfg_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            key, val = parts[0].lower(), parts[1].strip()
            if key not in directives:
                directives[key] = val
    return directives


def _find_authorized_keys(extra_homes: list[Path] | None = None) -> list[str]:
    """Check accessible user home directories for non-empty SSH authorized_keys files."""
    candidates: list[Path] = []

    if extra_homes is not None:
        candidates.extend(extra_homes)
    else:
        for env_user in (os.environ.get("SUDO_USER"), os.environ.get("USER")):
            if env_user:
                with contextlib.suppress(KeyError):
                    candidates.append(Path(pwd.getpwnam(env_user).pw_dir))
        candidates.append(Path.home())
        candidates.append(Path("/root"))

        home_base = Path("/home")
        if home_base.is_dir():
            try:
                for child in sorted(home_base.iterdir()):
                    if child.is_dir():
                        candidates.append(child)
            except OSError:
                pass

    found: list[str] = []
    seen: set[Path] = set()
    for home_dir in candidates:
        key_file = home_dir / ".ssh" / "authorized_keys"
        if key_file in seen:
            continue
        seen.add(key_file)
        try:
            if key_file.is_file():
                text = key_file.read_text(encoding="utf-8", errors="ignore")
                has_key = any(
                    line.strip() and not line.strip().startswith("#") for line in text.splitlines()
                )
                if has_key:
                    found.append(str(key_file))
        except OSError:
            continue
    return found


def inspect_ssh_state(
    sshd_config_path: Path = Path("/etc/ssh/sshd_config"),
    sshd_dropin_dir: Path = Path("/etc/ssh/sshd_config.d"),
    env: dict[str, str] | None = None,
    extra_homes: list[Path] | None = None,
) -> SSHInspection:
    """Inspect existing SSH daemon configuration, active connection, and authorized keys."""
    environment = env if env is not None else dict(os.environ)
    sshd_bin = shutil.which("sshd") or (
        "/usr/sbin/sshd" if Path("/usr/sbin/sshd").is_file() else None
    )

    active_conn = bool(environment.get("SSH_CONNECTION") or environment.get("SSH_CLIENT"))
    active_port: int | None = None
    ssh_conn = environment.get("SSH_CONNECTION", "").strip()
    if ssh_conn:
        # Format: "<client_ip> <client_port> <server_ip> <server_port>"
        parts = ssh_conn.split()
        if len(parts) >= 4 and parts[3].isdigit():
            active_port = int(parts[3])

    config_files: list[Path] = []
    if sshd_dropin_dir.is_dir():
        with contextlib.suppress(OSError):
            config_files.extend(sorted(sshd_dropin_dir.glob("*.conf")))
    config_files.append(sshd_config_path)

    directives = _parse_sshd_directives(config_files)
    configured_port = 22
    if "port" in directives and directives["port"].isdigit():
        configured_port = int(directives["port"])

    authorized_paths = _find_authorized_keys(extra_homes=extra_homes)

    return SSHInspection(
        sshd_installed=sshd_bin is not None,
        sshd_config_exists=sshd_config_path.is_file(),
        active_ssh_connection=active_conn,
        active_ssh_port=active_port,
        configured_port=configured_port,
        password_auth_setting=directives.get("passwordauthentication"),
        root_login_setting=directives.get("permitrootlogin"),
        authorized_keys_found=bool(authorized_paths),
        authorized_keys_paths=authorized_paths,
    )


def detect_system(
    *,
    os_release_path: Path = Path("/etc/os-release"),
    check_internet: bool = True,
) -> SystemInfo:
    """Detect operating system, tooling, privileges, and security-relevant host state."""
    release = parse_os_release(os_release_path)
    os_id = release.get("ID", "unknown").lower()
    os_name = release.get("NAME", "Unknown Linux")
    os_version = release.get("VERSION_ID", "")
    os_codename = release.get("VERSION_CODENAME", "")
    pretty_name = release.get("PRETTY_NAME", f"{os_name} {os_version}".strip())

    architecture = platform.machine() or "unknown"
    package_manager = "apt" if shutil.which("apt-get") else None
    is_root = os.geteuid() == 0 if hasattr(os, "geteuid") else False
    has_sudo = shutil.which("sudo") is not None

    ansible_path = find_ansible_playbook()
    ansible_version = detect_ansible_version(ansible_path)

    internet = check_internet_connectivity() if check_internet else None
    is_supported, reason = evaluate_os_support(os_id, os_version, package_manager)

    ufw_installed = bool(shutil.which("ufw") or Path("/usr/sbin/ufw").is_file())
    docker_installed = bool(shutil.which("docker"))
    ssh_state = inspect_ssh_state()

    return SystemInfo(
        os_id=os_id,
        os_name=os_name,
        os_version=os_version,
        os_codename=os_codename,
        pretty_name=pretty_name,
        architecture=architecture,
        package_manager=package_manager,
        is_root=is_root,
        has_sudo=has_sudo,
        ansible_available=ansible_path is not None,
        ansible_version=ansible_version,
        ansible_playbook_path=ansible_path,
        internet_connected=internet,
        is_supported=is_supported,
        compatibility_reason=reason,
        hostname=socket.gethostname(),
        timezone=detect_timezone(),
        ufw_installed=ufw_installed,
        docker_installed=docker_installed,
        ssh_inspection=ssh_state,
    )

"""Safe Ansible subprocess execution with secure temporary variable handling."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from serversetup.config import ServerConfig
from serversetup.detector import find_ansible_playbook
from serversetup.exceptions import ConfigurationError, ExecutionError
from serversetup.paths import get_ansible_dir


def get_valid_tags() -> frozenset[str]:
    """Return valid Ansible role tags derived from registered modules."""
    from serversetup.modules import get_default_modules

    return frozenset(mod.key for mod in get_default_modules())


RECAP_RE = re.compile(
    r"ok=(\d+)\s+changed=(\d+)\s+unreachable=(\d+)\s+failed=(\d+)\s+"
    r"skipped=(\d+)\s+rescued=(\d+)\s+ignored=(\d+)"
)


@dataclass
class ExecutionResult:
    """Result of executing the ServerSetup Ansible playbook."""

    success: bool
    return_code: int
    check_mode: bool
    command: list[str]
    duration_seconds: float
    stdout: str
    stderr: str
    task_counts: dict[str, int] = field(default_factory=dict)
    error_message: str | None = None


def parse_play_recap(output: str) -> dict[str, int]:
    """Extract task counters from Ansible's PLAY RECAP summary."""
    matches = RECAP_RE.findall(output)
    if not matches:
        return {}
    ok, changed, unreachable, failed, skipped, rescued, ignored = matches[-1]
    return {
        "ok": int(ok),
        "changed": int(changed),
        "unreachable": int(unreachable),
        "failed": int(failed),
        "skipped": int(skipped),
        "rescued": int(rescued),
        "ignored": int(ignored),
    }


def validate_tags(tags: list[str] | None) -> list[str]:
    """Validate optional module filter tags against allowed ServerSetup roles."""
    if not tags:
        return []
    valid_tags = get_valid_tags()
    cleaned: list[str] = []
    for raw in tags:
        for token in raw.split(","):
            tag = token.strip().lower()
            if not tag:
                continue
            if tag not in valid_tags:
                allowed = ", ".join(sorted(valid_tags))
                raise ConfigurationError(f"Unknown module tag '{tag}'. Valid modules: {allowed}.")
            if tag not in cleaned:
                cleaned.append(tag)
    return cleaned


class AnsibleExecutor:
    """Constructs and safely executes ansible-playbook commands without shell=True."""

    def __init__(
        self,
        *,
        ansible_dir: Path | None = None,
        ansible_playbook_path: str | None = None,
        no_color: bool = False,
    ) -> None:
        self.ansible_dir = ansible_dir or get_ansible_dir()
        self.ansible_playbook_path = ansible_playbook_path or find_ansible_playbook()
        self.no_color = no_color

    @property
    def playbook_path(self) -> Path:
        return self.ansible_dir / "playbooks" / "site.yml"

    @property
    def config_path(self) -> Path:
        return self.ansible_dir / "ansible.cfg"

    @property
    def inventory_path(self) -> Path:
        return self.ansible_dir / "inventory" / "localhost.yml"

    @property
    def roles_path(self) -> Path:
        return self.ansible_dir / "roles"

    def build_command(
        self,
        vars_file: Path,
        *,
        check_mode: bool = False,
        diff: bool = False,
        tags: list[str] | None = None,
        verbose: bool = False,
    ) -> list[str]:
        """Build the exact argv list for ansible-playbook execution."""
        if not self.ansible_playbook_path:
            raise ExecutionError(
                "Could not find 'ansible-playbook' executable. "
                "Install ansible-core or reinstall serversetup."
            )
        if not self.playbook_path.is_file():
            raise ExecutionError(f"Ansible playbook not found at {self.playbook_path}.")

        validated_tags = validate_tags(tags)
        cmd: list[str] = [
            self.ansible_playbook_path,
            "-i",
            str(self.inventory_path),
            str(self.playbook_path),
            "-e",
            f"@{vars_file}",
        ]
        if check_mode:
            cmd.append("--check")
        if diff:
            cmd.append("--diff")
        if validated_tags:
            cmd.extend(["--tags", ",".join(validated_tags)])
        if verbose:
            cmd.append("-v")
        return cmd

    def build_env(self) -> dict[str, str]:
        """Build a clean environment for the Ansible subprocess."""
        env = dict(os.environ)
        env["ANSIBLE_CONFIG"] = str(self.config_path)
        env["ANSIBLE_ROLES_PATH"] = str(self.roles_path)
        env["ANSIBLE_NOCOLOR"] = "1" if self.no_color else "0"
        env["ANSIBLE_RETRY_FILES_ENABLED"] = "0"
        env.setdefault("PYTHONWARNINGS", "ignore::DeprecationWarning:cryptography")
        return env

    def execute(
        self,
        config: ServerConfig,
        *,
        active_ssh_port: int | None = None,
        check_mode: bool = False,
        diff: bool = False,
        tags: list[str] | None = None,
        verbose: bool = False,
        on_output_line: Callable[[str], None] | None = None,
    ) -> ExecutionResult:
        """Write extra-vars securely (0600), run Ansible, and always clean up temp files."""
        ansible_vars = config.to_ansible_vars(active_ssh_port=active_ssh_port)
        tmp_dir = Path(tempfile.mkdtemp(prefix="serversetup-run-"))
        os.chmod(tmp_dir, 0o700)
        vars_file = tmp_dir / "vars.yml"

        start_time = time.monotonic()
        stdout_lines: list[str] = []
        stderr_text = ""

        try:
            fd = os.open(vars_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                yaml.safe_dump(ansible_vars, handle, sort_keys=False)

            cmd = self.build_command(
                vars_file,
                check_mode=check_mode,
                diff=diff,
                tags=tags,
                verbose=verbose,
            )
            env = self.build_env()

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                cwd=str(self.ansible_dir),
                shell=False,
            )

            assert proc.stdout is not None
            for line in proc.stdout:
                stdout_lines.append(line)
                if on_output_line is not None:
                    on_output_line(line.rstrip("\n"))

            _, stderr_remaining = proc.communicate()
            stderr_text = stderr_remaining or ""
            return_code = proc.returncode
        except OSError as exc:
            raise ExecutionError(f"Failed to launch ansible-playbook: {exc}") from exc
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        duration = round(time.monotonic() - start_time, 2)
        full_stdout = "".join(stdout_lines)
        counts = parse_play_recap(full_stdout)
        success = return_code == 0

        sanitized_cmd = [f"@{Path(arg[1:]).name}" if arg.startswith("@") else arg for arg in cmd]

        error_msg: str | None = None
        if not success:
            error_msg = (
                f"Ansible execution exited with status {return_code}. "
                "Inspect the task output above for the failing step."
            )

        return ExecutionResult(
            success=success,
            return_code=return_code,
            check_mode=check_mode,
            command=sanitized_cmd,
            duration_seconds=duration,
            stdout=full_stdout,
            stderr=stderr_text,
            task_counts=counts,
            error_message=error_msg,
        )

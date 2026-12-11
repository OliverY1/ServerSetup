"""Asset path resolution for both editable/source installs and built wheels."""

from __future__ import annotations

import importlib.resources
from pathlib import Path


def _repo_root() -> Path:
    """Return the repository root when running from a source checkout."""
    return Path(__file__).resolve().parents[2]


def get_ansible_dir() -> Path:
    """Locate the bundled Ansible directory (wheel data or repository root)."""
    try:
        pkg_data = Path(str(importlib.resources.files("serversetup") / "data" / "ansible"))
        if (pkg_data / "playbooks" / "site.yml").is_file():
            return pkg_data
    except (ModuleNotFoundError, TypeError):
        pass

    repo_ansible = _repo_root() / "ansible"
    if (repo_ansible / "playbooks" / "site.yml").is_file():
        return repo_ansible

    raise FileNotFoundError(
        "Could not locate ServerSetup Ansible playbooks. "
        "Reinstall serversetup or verify package integrity."
    )


def get_profiles_dir() -> Path:
    """Locate the bundled configuration profiles directory."""
    try:
        pkg_data = Path(str(importlib.resources.files("serversetup") / "data" / "profiles"))
        if pkg_data.is_dir():
            return pkg_data
    except (ModuleNotFoundError, TypeError):
        pass

    repo_profiles = _repo_root() / "profiles"
    if repo_profiles.is_dir():
        return repo_profiles

    raise FileNotFoundError("Could not locate ServerSetup configuration profiles directory.")

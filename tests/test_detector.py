"""Unit tests for OS detection, environment probing, and SSH inspection."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from serversetup.detector import (
    detect_ansible_version,
    detect_system,
    evaluate_os_support,
    inspect_ssh_state,
    parse_os_release,
)


@pytest.mark.parametrize(
    ("os_id", "version", "expected_supported"),
    [
        ("debian", "12", True),
        ("debian", "12.6", True),
        ("debian", "13", True),
        ("ubuntu", "22.04", True),
        ("ubuntu", "24.04", True),
        ("debian", "11", False),
        ("ubuntu", "20.04", False),
        ("ubuntu", "24.10", False),
        ("linuxmint", "22.3", False),
        ("centos", "9", False),
        ("alpine", "3.20", False),
        ("", "", False),
    ],
)
def test_evaluate_os_support_matrix(os_id: str, version: str, expected_supported: bool) -> None:
    supported, reason = evaluate_os_support(os_id, version, "apt")
    assert supported is expected_supported
    assert reason


def test_evaluate_os_support_requires_apt() -> None:
    supported, reason = evaluate_os_support("debian", "12", None)
    assert supported is False
    assert "apt" in reason.lower()


def test_parse_os_release_valid_file(tmp_path: Path) -> None:
    os_release = tmp_path / "os-release"
    os_release.write_text(
        'NAME="Debian GNU/Linux"\n'
        'VERSION_ID="13"\n'
        "ID=debian\n"
        "VERSION_CODENAME=trixie\n"
        'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\n',
        encoding="utf-8",
    )
    parsed = parse_os_release(os_release)
    assert parsed["ID"] == "debian"
    assert parsed["VERSION_ID"] == "13"
    assert parsed["VERSION_CODENAME"] == "trixie"


def test_parse_os_release_missing_file(tmp_path: Path) -> None:
    assert parse_os_release(tmp_path / "does-not-exist") == {}


def test_inspect_ssh_state_reads_dropin_and_active_port(tmp_path: Path) -> None:
    dropin_dir = tmp_path / "sshd_config.d"
    dropin_dir.mkdir()
    (dropin_dir / "10-serversetup.conf").write_text(
        "Port 2222\nPasswordAuthentication no\nPermitRootLogin no\n",
        encoding="utf-8",
    )
    main_cfg = tmp_path / "sshd_config"
    main_cfg.write_text("Port 22\nPasswordAuthentication yes\n", encoding="utf-8")

    fake_home = tmp_path / "home" / "admin"
    (fake_home / ".ssh").mkdir(parents=True)
    (fake_home / ".ssh" / "authorized_keys").write_text(
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl test\n",
        encoding="utf-8",
    )

    state = inspect_ssh_state(
        sshd_config_path=main_cfg,
        sshd_dropin_dir=dropin_dir,
        env={"SSH_CONNECTION": "192.0.2.10 54321 198.51.100.5 2222"},
        extra_homes=[fake_home],
    )
    assert state.sshd_config_exists is True
    assert state.active_ssh_connection is True
    assert state.active_ssh_port == 2222
    assert state.configured_port == 2222
    assert state.password_auth_setting == "no"
    assert state.root_login_setting == "no"
    assert state.authorized_keys_found is True
    assert len(state.authorized_keys_paths) == 1


def test_detect_ansible_version_parses_core(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_res = MagicMock(
        returncode=0, stdout="ansible-playbook [core 2.18.3]\n  config file = None\n"
    )
    monkeypatch.setattr("serversetup.detector.subprocess.run", lambda *a, **kw: mock_res)
    assert detect_ansible_version("/usr/bin/ansible-playbook") == "2.18.3"


def test_detect_system_ubuntu_2404(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    os_release = tmp_path / "os-release"
    os_release.write_text(
        'NAME="Ubuntu"\n'
        'VERSION_ID="24.04"\n'
        "ID=ubuntu\n"
        "VERSION_CODENAME=noble\n"
        'PRETTY_NAME="Ubuntu 24.04.1 LTS"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("serversetup.detector.shutil.which", lambda cmd: f"/usr/bin/{cmd}")
    info = detect_system(os_release_path=os_release, check_internet=False)
    assert info.os_id == "ubuntu"
    assert info.os_version == "24.04"
    assert info.is_supported is True
    assert info.display_os == "Ubuntu 24.04 LTS"
    assert info.internet_connected is None

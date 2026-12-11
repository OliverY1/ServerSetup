# ServerSetup

**Interactive terminal-based Linux server configuration tool powered by Ansible.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776ab.svg)](https://www.python.org/)
[![Version 0.2.1](https://img.shields.io/badge/Version-0.2.1-00afaf.svg)](CHANGELOG.md)

ServerSetup makes configuring a fresh Debian or Ubuntu Linux server simple, repeatable, and safe. Launch `serversetup`, step through a concise 5-part core baseline plus an optional extras picker, review and save the validated YAML, and let Ansible apply the changes idempotently.

---

## Supported Operating Systems

| Distribution | Version | Status |
| ------------ | ------- | ------ |
| Debian | 12 (Bookworm) | Supported |
| Debian | 13 (Trixie) | Supported |
| Ubuntu | 22.04 LTS (Jammy) | Supported |
| Ubuntu | 24.04 LTS (Noble) | Supported |

Commands that do not modify the host (`detect`, `validate`, `plan`, `export`, `version`, `--help`) also run on any workstation to author and validate YAML configurations.

---

## Features

- **Streamlined two-tier wizard**:
  1. **Core Baseline (5 steps)**: System settings, Users & `sudo`, SSH hardening, UFW firewall, and Automatic Security Updates.
  2. **Optional Extras picker**: Single multi-select prompt for **Fail2ban**, **Docker**, **Monitoring** (`node_exporter` + `journald` cap), and **Automated Backups** (`restic`).
- **Zero changes while prompting**: Preview YAML, save, edit, or cancel safely before anything runs.
- **Zero external Ansible Galaxy dependencies**: All nine roles use exclusively `ansible.builtin` modules (`system`, `users`, `ssh`, `firewall`, `fail2ban`, `docker`, `updates`, `monitoring`, `backups`).
- **Strict Pydantic v2 YAML validation** (`version: "1"`, `extra="forbid"`) with automatic secret rejection and anti-lockout guards.
- **Built-in starter profiles**: `minimal`, `web-server`, `docker-host`, and `hardened-server`.

---

## Installation

Install prerequisites on Debian or Ubuntu (`python3-apt` is required for `ansible.builtin.apt` when ServerSetup runs inside a `pipx` or `venv` environment):

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-apt pipx
```

Install with `pipx` (recommended):

```bash
pipx install .
```

When running with `sudo`:

```bash
sudo "$(command -v serversetup)"
```

For development:

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

---

## CLI Usage

```bash
# Interactive wizard (or seed from a profile / existing file)
sudo "$(command -v serversetup)"
serversetup configure --profile hardened-server --no-apply
serversetup configure --resume server-config.yml

# Check OS compatibility and host state
serversetup detect
serversetup detect --json

# Export, validate, preview, and apply YAML configurations
serversetup export --profile web-server --output server-config.yml
serversetup validate --config server-config.yml
serversetup plan --config server-config.yml
sudo serversetup apply --config server-config.yml --check
sudo serversetup apply --config server-config.yml

# Apply only specific modules
sudo serversetup apply --config server-config.yml --only ssh,firewall
```

Use `--no-color` (or `NO_COLOR=1`) for monochrome terminals.

---

## Example Configuration

```yaml
version: "1"

system:
  hostname: my-server
  timezone: Europe/Stockholm

users:
  - username: admin
    sudo: true
    ssh_authorized_keys:
      - "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA... admin@example.com"

ssh:
  enabled: true
  password_authentication: false
  permit_root_login: false

firewall:
  enabled: true
  allowed_ports:
    - 22
    - 80
    - 443

docker:
  enabled: true

updates:
  automatic_security_updates: true
```

See [examples/](examples/) and [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for the complete schema reference.

---

## Architecture & Security Summary

- **Python Control Plane** (`src/serversetup/`): Terminal UI, OS detection, Pydantic validation, static planning, and safe subprocess execution (`shell=False`, `0600` temporary vars file cleaned up in `finally`).
- **Ansible Execution Plane** (`ansible/`): `playbooks/site.yml` targets `localhost` with `/usr/bin/python3` and executes only enabled roles.
- **Anti-lockout safeguards**: Refuses to disable SSH password authentication without verified SSH keys (or explicit risk override), validates `sshd -t` before restarting SSH, and adds SSH allow rules **before** enabling UFW.
- **Secret-free YAML**: Passwords, private keys, tokens, and inline backup credentials (`user:pass@`) are rejected on load and export.
- **Check mode vs. static planning**: `serversetup plan` makes zero system calls. `serversetup apply --check` runs `ansible-playbook --check --diff` (best-effort simulation; does not guarantee zero side effects across all utilities).
- **Rollback limitations**: Original config backups are stored in `/var/backups/serversetup` (`0700`), but restoring config files does not reverse installed packages, created users, or active service state.

Read the full security details in [docs/SECURITY.md](docs/SECURITY.md).

---

## Roadmap

- **v0.2.1 (Current)**: Streamlined 5-step core + extras wizard, self-describing module architecture, consolidated docs, and lean CI.
- **v0.3.0 (Planned)**: Remote SSH provisioning (`--target user@host --ssh-port 22 --ssh-key ~/.ssh/id_ed25519`) so fresh servers can be configured directly from a workstation.
- **v1.0.0 (Planned)**: PyPI release (`pipx install serversetup`), signed release artifacts, and frozen `version: "1"` schema contract.

---

## Documentation & Community

- [Configuration Reference](docs/CONFIGURATION.md)
- [Security Model & Precautions](docs/SECURITY.md)
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Security Policy](SECURITY.md)

## Third-Party Dependencies & License

Built with `ansible-core` (GPL-3.0-or-later), `pydantic` (MIT), `PyYAML` (MIT), `questionary` (MIT), and `rich` (MIT).

ServerSetup is released under the [MIT License](LICENSE). Copyright (c) 2026 ServerSetup Contributors.

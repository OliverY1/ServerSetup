# ServerSetup

**Interactive terminal-based Linux server configuration tool powered by Ansible.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776ab.svg)](https://www.python.org/)
[![Version 0.1.0](https://img.shields.io/badge/Version-0.1.0-00afaf.svg)](CHANGELOG.md)

ServerSetup makes configuring a new Debian or Ubuntu Linux server simple, understandable, repeatable, and safe. Launch `serversetup`, answer one clear question at a time, review the generated configuration, save it as clean YAML, and let Ansible apply the changes idempotently.

---

## Why ServerSetup?

Setting up a fresh Linux VPS or bare-metal server usually forces an uncomfortable choice:

- Follow long manual checklists where one typo in `sshd_config` or `ufw` can lock you out, or
- Write and maintain complex Ansible playbooks from scratch just to harden SSH, enable a firewall, create an admin user, install Docker, and enable security updates.

ServerSetup bridges the gap: **a calm, guided terminal utility backed by clean, transparent, auditable Ansible roles**, with no cloud accounts, SaaS lock-in, or unnecessary complexity.

---

## Features

- **Guided one-question-at-a-time wizard** with Back, Skip, Learn More, YAML Preview, Save, and Resume support — zero changes are made while answering questions.
- **Automatic OS & environment detection** (`serversetup detect`) with strict compatibility enforcement.
- **Six modular, idempotent Ansible roles** (zero external Ansible Galaxy dependencies):
  - **Basic System Configuration**: Hostname, IANA timezone, locale, APT index updates, and optional safe upgrades.
  - **Users & Permissions**: Administrative/standard users, custom groups, `sudo` access, and non-destructive SSH `authorized_keys` management.
  - **SSH Security**: Managed `/etc/ssh/sshd_config.d/10-serversetup.conf` drop-in, `sshd -t` validation before restart, and anti-lockout key verification before disabling password authentication.
  - **Firewall (UFW)**: Installs and configures UFW, guarantees SSH port(s) are allowed **before** enabling the firewall, and supports HTTP, HTTPS, and custom TCP/UDP ports.
  - **Docker**: Installs Docker Engine and Docker Compose from Docker's official signed APT repository with GPG verification and explicit root-equivalence privilege warnings for `docker` group members.
  - **Automatic Security Updates**: Configures `unattended-upgrades` for Debian/Ubuntu security patches with automatic reboots disabled by default.
- **Declarative, secret-free YAML configs** validated strictly by Pydantic v2 (`version: "1"`).
- **Starter profiles**: Built-in `minimal`, `web-server`, and `docker-host` profiles.
- **Full CLI workflow**: `configure`, `detect`, `validate`, `plan`, `apply`, `export`, and `version`.

---

## Supported Operating Systems (v0.1.0)

| Distribution | Version | Status |
| ------------ | ------- | ------ |
| Debian | 12 (Bookworm) | Supported |
| Debian | 13 (Trixie) | Supported |
| Ubuntu | 22.04 LTS (Jammy) | Supported |
| Ubuntu | 24.04 LTS (Noble) | Supported |

Unsupported operating systems are explicitly reported by `serversetup detect` and blocked from live execution. You can still use `validate`, `plan`, and `export` on any workstation to prepare YAML configurations.

---

## Terminal Preview

```text
╭───────────────────────────────────────────────────────────╮
│ SERVERSETUP                                               │
│ Interactive Linux Server Configuration                    │
│                                                           │
│ Version: 0.1.0                                            │
│                                                           │
│ Detected system: Debian 13                                │
│ Architecture: x86_64                                      │
│ Compatibility: Supported                                  │
│                                                           │
│ Let's configure your server.                              │
╰───────────────────────────────────────────────────────────╯

╭─ Step 3 of 6 — SSH Security ──────────────────────────────╮
│ Harden SSH access using a dedicated drop-in file while    │
│ validating sshd configuration before restarting and       │
│ guarding against accidental lockout.                      │
╰───────────────────────────────────────────────────────────╯
? Would you like to configure SSH security?
  ❯ Yes — Configure this module
    No / Skip this module
    Learn more about this module
    Go back to previous step
    Cancel wizard safely
```

---

## Installation

Install prerequisites on Debian/Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-apt pipx
```

Install ServerSetup with `pipx` (recommended):

```bash
pipx install .
```

Or install in editable mode for development:

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

For `sudo` usage with `pipx` and full installation details, see [docs/INSTALLATION.md](docs/INSTALLATION.md).

---

## Quick Start

1. **Check system compatibility:**
   ```bash
   serversetup detect
   ```
2. **Launch the interactive wizard:**
   ```bash
   sudo serversetup
   ```
3. **Or export, inspect, dry-run, and apply a YAML configuration:**
   ```bash
   serversetup export --profile web-server --output server-config.yml
   serversetup validate --config server-config.yml
   serversetup plan --config server-config.yml
   sudo serversetup apply --config server-config.yml --check
   sudo serversetup apply --config server-config.yml
   ```

---

## Example Configuration

```yaml
version: "1"

system:
  hostname: my-server
  timezone: Europe/Stockholm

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

users:
  - username: admin
    sudo: true
    ssh_authorized_keys:
      - "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA... admin@example.com"

updates:
  automatic_security_updates: true
```

See [examples/](examples/) and [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for the complete schema reference.

---

## Security Warnings & Operational Precautions

- **Keep a backup SSH session open** whenever modifying SSH settings, changing the SSH port, or enabling UFW for the first time.
- **Never store secrets in YAML**: ServerSetup strictly rejects passwords, private SSH keys, and tokens in configuration files.
- **Docker group equals root**: Adding a user to the `docker` group grants root-equivalent access to the host system. Only add trusted administrative users.
- **Check mode vs. static planning**: `serversetup plan` makes zero system calls. `serversetup apply --check` invokes Ansible check mode (`--check --diff`), which simulates supported tasks but does not guarantee zero side effects across every system utility.
- **Rollback limitations**: Configuration file backups are saved in `/var/backups/serversetup` (`0700`), but restoring backup files does **not** reverse installed packages, created users, or external service state.

Read the full security model in [docs/SECURITY.md](docs/SECURITY.md).

---

## Limitations (v0.1.0)

- Local execution only (`localhost`); remote multi-host inventory management is planned for a future release.
- Officially supports Debian 12/13 and Ubuntu 22.04/24.04 LTS only (RHEL/AlmaLinux/Rocky/Fedora are not supported in v0.1.0).
- Containerized environments without systemd PID 1 or kernel `NET_ADMIN`/netfilter capabilities cannot start systemd services (`ssh`, `docker`) or activate kernel `ufw` rules; full UFW and Docker daemon testing requires a VM or bare-metal host.
- Monitoring tools (Prometheus/node_exporter) and automated backup tools (Restic/Borg) are deferred to v0.2.0.

---

## Roadmap

- **v0.1.0 (Current)**: Guided CLI wizard, OS detection, 6 core Ansible roles (`system`, `users`, `ssh`, `firewall`, `docker`, `updates`), strict YAML validation, profiles, CI, and full documentation.
- **v0.2.0 (Planned)**:
  - Fail2ban / intrusion prevention role
  - Monitoring tools module (`node_exporter` / `netdata` / journald limits)
  - Backup configuration module (Restic / Borgmatic)
  - Remote SSH target support (`--host user@server`)
  - Molecule test scenarios for full systemd VM/container matrix
  - RHEL-family (Rocky / AlmaLinux 9) OS support

---

## Documentation

- [Installation Guide](docs/INSTALLATION.md)
- [CLI Usage Guide](docs/USAGE.md)
- [Configuration Reference](docs/CONFIGURATION.md)
- [Architecture & Design Decisions](docs/ARCHITECTURE.md)
- [Security Model & Precautions](docs/SECURITY.md)
- [Ansible Execution & Roles](docs/ANSIBLE.md)
- [Changelog](CHANGELOG.md)
- [Security Policy](SECURITY.md)

---

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening an issue or pull request.

---

## Third-Party Dependencies

ServerSetup builds on open source projects:

| Package | Purpose | License |
| ------- | ------- | ------- |
| `ansible-core` | Idempotent system configuration engine | GPL-3.0-or-later |
| `pydantic` | Strict configuration schema validation | MIT |
| `PyYAML` | Safe YAML parsing and serialization | MIT |
| `questionary` | Interactive terminal prompts | MIT |
| `rich` | Terminal rendering, tables, and formatting | MIT |

---

## License

ServerSetup is released under the [MIT License](LICENSE).

Copyright (c) 2026 ServerSetup Contributors.

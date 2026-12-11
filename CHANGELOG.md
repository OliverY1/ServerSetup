# Changelog

All notable changes to ServerSetup will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.1] - 2026-12-11

### Changed

- **Streamlined Wizard Flow**: Split the interactive wizard into a concise **5-step Core Baseline** (`system`, `users`, `ssh`, `firewall`, `updates`) followed by a single **Optional Extras** multi-select picker (`fail2ban`, `docker`, `monitoring`, `backups`), plus an optional gate for swapfile/sysctl prompts in `system`.
- **Self-Describing Module Architecture**: Moved `summary()`, `plan_items()`, and `is_core` directly onto `ConfigModule` subclasses, removing duplicated per-module `if` blocks across `terminal.py`, `engine.py`, and `executor.py`.
- **Consolidated Documentation & Leaner CI**: Folded installation, CLI usage, and Ansible execution details into `README.md`, keeping `docs/CONFIGURATION.md` and `docs/SECURITY.md` focused; narrowed the CI container matrix to `debian:12-slim` and `ubuntu:24.04`.

## [0.2.0] - 2026-12-11

### Added

- **Fail2ban Intrusion Prevention** (`fail2ban` module & Ansible role) with `systemd` journal backend and `fail2ban-client -t` validation.
- **Monitoring & Observability** (`monitoring` module & Ansible role) with loopback-first Prometheus `node_exporter` (`127.0.0.1:9100`), `systemd-journald` disk cap, and optional diagnostic CLI tools.
- **Automated Backups** (`backups` module & Ansible role) using `restic` with hardened systemd units and strict secret-free YAML enforcement.
- **Optional Swapfile & Sysctl Hardening** (`system` module & Ansible role).
- Added `profiles/hardened-server.yml`, `examples/hardened-server.yml`, `ansible-lint` CI job, and tag-triggered `.github/workflows/release.yml`.

### Fixed

- Preserved original pre-ServerSetup configuration backups (`force: false` on `/var/backups/serversetup/*.bak` copies) so repeated runs achieve strict `changed=0` idempotency.

## [0.1.0] - 2026-12-11

### Added

- Initial release with guided terminal wizard, OS detection (Debian 12/13, Ubuntu 22.04/24.04 LTS), Pydantic v2 YAML validation, six core Ansible roles (`system`, `users`, `ssh`, `firewall`, `docker`, `updates`), CLI commands, starter profiles, MIT license, and automated tests.

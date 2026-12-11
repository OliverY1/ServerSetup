# Changelog

All notable changes to ServerSetup will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-11

### Added

- Interactive terminal wizard (`serversetup` / `serversetup configure`) built with Rich and Questionary, presenting one question at a time with Back, Skip, Learn More, Preview, Save, and Resume flows.
- Automatic operating system and environment detection (`serversetup detect`) supporting Debian 12, Debian 13, Ubuntu 22.04 LTS, and Ubuntu 24.04 LTS, including architecture, APT availability, root privileges, Ansible version, SSH inspection, and optional internet reachability checks.
- Strictly validated YAML configuration format (`version: "1"`) powered by Pydantic v2 (`extra="forbid"`) with automatic rejection of secrets (passwords, private keys, tokens).
- Six modular, idempotent Ansible roles using `ansible.builtin` modules with zero external Ansible Galaxy collection requirements:
  - `system`: Hostname, IANA timezone, locale, APT index update, and optional safe package upgrade.
  - `users`: Administrative/standard user accounts, custom groups, sudo group membership, and non-destructive SSH `authorized_keys` management.
  - `ssh`: Hardened drop-in configuration (`/etc/ssh/sshd_config.d/10-serversetup.conf`), `sshd -t` pre-restart validation, config backups, and strict anti-lockout verification before disabling password authentication.
  - `firewall`: UFW installation, rule backups, mandatory SSH allow-before-enable ordering, active SSH session port preservation, and custom TCP/UDP port rules.
  - `docker`: Official Docker GPG key and signed `deb822` APT repository setup, Docker Engine + Compose plugin installation, service enablement, installation verification, and explicit root-equivalence warnings for `docker` group membership.
  - `updates`: `unattended-upgrades` configuration for Debian/Ubuntu security origins with automatic reboots disabled by default.
- Complete CLI command suite: `serversetup`, `configure`, `detect`, `validate`, `plan`, `apply`, `export`, and `version`.
- Built-in starter profiles (`minimal`, `web-server`, `docker-host`) and annotated YAML examples.
- Automated unit, CLI, Ansible syntax, wheel packaging, and isolated container integration test workflows via Pytest, Ruff, and GitHub Actions.
- Complete documentation suite covering installation, usage, configuration schema, architecture, security model, and Ansible roles.

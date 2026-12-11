# Installation Guide

ServerSetup is distributed as a standard Python package with a single CLI executable (`serversetup`) and bundled Ansible playbooks and roles. Users do not need to clone the repository or invoke internal Python modules manually.

## Supported Operating Systems

ServerSetup v0.1.0 officially supports:

- **Debian 12** (Bookworm)
- **Debian 13** (Trixie)
- **Ubuntu 22.04 LTS** (Jammy)
- **Ubuntu 24.04 LTS** (Noble)

Commands that do not modify the host (`detect`, `validate`, `plan`, `export`, `version`, `--help`) can also be run on a workstation running another OS to author and verify YAML configurations before deploying them to a supported server.

## Prerequisites

On a target Debian or Ubuntu server, ensure Python 3.11+, `python3-apt`, and `pipx` (or `python3-venv`) are installed:

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-apt pipx
```

> **Why `python3-apt`?** ServerSetup executes Ansible against `localhost` using `/usr/bin/python3` as the managed target interpreter so that `ansible.builtin.apt` can access the distribution's native `python3-apt` bindings even when ServerSetup itself is installed inside an isolated `pipx` virtual environment.

## Recommended Installation (`pipx`)

Install ServerSetup globally into an isolated environment with `pipx`:

```bash
# From a local checkout or release archive
pipx install .

# Or directly from Git
pipx install git+https://github.com/OliverY1/ServerSetup.git@v0.1.0
```

Make sure `~/.local/bin` is on your `PATH` (or run `pipx ensurepath`).

### Running with `sudo` when installed via `pipx`

Because `sudo` often resets `PATH` via `secure_path`, either invoke the full path or install `pipx` globally:

```bash
# Option 1: Invoke your pipx binary with sudo
sudo "$(command -v serversetup)" apply --config server-config.yml

# Option 2: Install globally for all users (including root)
sudo PIPX_HOME=/opt/pipx PIPX_BIN_DIR=/usr/local/bin pipx install .
sudo serversetup apply --config server-config.yml
```

## Development Installation (`venv` + `pip`)

For contributing or testing from source:

```bash
git clone https://github.com/OliverY1/ServerSetup.git
cd ServerSetup
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev]"
```

Run the CLI from the virtual environment:

```bash
.venv/bin/serversetup version
.venv/bin/serversetup detect
```

## How Ansible Is Installed and Managed

ServerSetup declares `ansible-core>=2.16.0,<2.20.0` as a Python package dependency in `pyproject.toml`. When you install ServerSetup via `pipx` or `pip`, `ansible-core` and its `ansible-playbook` executable are installed automatically inside the same isolated Python environment.

- ServerSetup detects `ansible-playbook` in its own Python environment first before falling back to system `PATH`.
- All six ServerSetup Ansible roles rely exclusively on `ansible.builtin` modules. **No external Ansible Galaxy collections are required.**

## Verification

Confirm installation and compatibility:

```bash
serversetup version
serversetup detect
```

## Uninstalling

```bash
pipx uninstall serversetup
```

Note that uninstalling ServerSetup removes only the CLI tool; it does not revert configurations previously applied to the server (such as UFW rules, users, Docker, or SSH settings).

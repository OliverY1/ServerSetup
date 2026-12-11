# Ansible Execution and Role Documentation

ServerSetup delegates all system state mutations to Ansible Core via `ansible/playbooks/site.yml` and six modular, idempotent roles located under `ansible/roles/`.

## Execution Model

When `serversetup apply --config <file>` runs:

1. Python validates the YAML configuration and enforces OS compatibility, root privileges, and safety invariants.
2. `AnsibleExecutor` serializes the validated config into `serversetup_*` extra variables inside a private temporary directory (`0700`) with a `0600` YAML file.
3. `ansible-playbook` is invoked directly (`shell=False`) against `ansible/inventory/localhost.yml` (`connection: local`, `ansible_python_interpreter: /usr/bin/python3`).
4. `site.yml` performs pre-flight assertions (OS distribution/version, `uid == 0`, systemd detection, `/var/backups/serversetup` creation) and runs only the enabled roles.
5. The temporary extra-vars directory is always removed in a `finally` block once Ansible exits.

## Roles Overview

### 1. `system` (`ansible/roles/system/`)
- Sets hostname via `ansible.builtin.hostname` (only if configured).
- Verifies `/usr/share/zoneinfo/<timezone>` exists and sets `/etc/localtime` and `/etc/timezone`.
- Optionally refreshes APT package cache (`cache_valid_time: 3600`).
- Optionally installs `locales`, enables UTF-8 entry in `/etc/locale.gen`, generates the locale if missing, and updates `/etc/default/locale`.
- Optionally runs `apt` safe package upgrade.

### 2. `users` (`ansible/roles/users/`)
- Creates requested custom Linux groups via `ansible.builtin.group`.
- Installs `sudo` package when any configured user requires `sudo: true`.
- Creates/updates user accounts via `ansible.builtin.user` with `append: true` (preserving existing group memberships).
- Ensures `~/.ssh` (`0700`) exists, backs up existing `authorized_keys`, and appends public keys via `ansible.builtin.lineinfile` (`0600`) unless `overwrite_authorized_keys: true` is explicitly set.

### 3. `ssh` (`ansible/roles/ssh/`)
- Installs `openssh-server` if missing.
- Searches `/root` and `/home` for non-empty `authorized_keys` files and **asserts** SSH key access exists (or explicit risk override is enabled) before disabling password authentication.
- Backs up `/etc/ssh/sshd_config` to `/var/backups/serversetup/sshd_config.bak`.
- Ensures `Include /etc/ssh/sshd_config.d/*.conf` is present in `/etc/ssh/sshd_config`.
- Deploys `/etc/ssh/sshd_config.d/10-serversetup.conf` with `validate: "/usr/sbin/sshd -t -f %s"`.
- Handler validates full configuration (`/usr/sbin/sshd -t`) and restarts `ssh` (when systemd is active).

### 4. `firewall` (`ansible/roles/firewall/`)
- Installs `ufw` and backs up `/etc/ufw/user.rules`, `/etc/ufw/user6.rules`, and `/etc/default/ufw`.
- Inspects existing UFW state (`ufw status verbose`, `ufw show added`).
- Adds SSH port allow rule(s) **first** (both target SSH port and active session port if different), followed by configured HTTP/HTTPS/custom port rules.
- Verifies via `ansible.builtin.assert` that the SSH rule is present in `ufw show added` before activating UFW.
- Sets default outgoing and incoming policies only when they differ from current defaults, enables UFW only if inactive, and prints the active ruleset.

### 5. `docker` (`ansible/roles/docker/`)
- Installs `ca-certificates`, `curl`, and `gnupg`.
- Downloads Docker's official GPG signing key to `/etc/apt/keyrings/docker.asc`.
- Configures Docker's signed APT repository using `ansible.builtin.deb822_repository`.
- Installs `docker-ce`, `docker-ce-cli`, `containerd.io`, `docker-buildx-plugin`, and optionally `docker-compose-plugin`.
- Enables/starts `docker.service` when systemd is present.
- Verifies each user in `docker_users` exists via `ansible.builtin.getent` before appending them to the `docker` group.
- Verifies `docker --version` and `docker compose version`.

### 6. `updates` (`ansible/roles/updates/`)
- Installs `unattended-upgrades` and `apt-listchanges`.
- Backs up existing `/etc/apt/apt.conf.d/20auto-upgrades` and `50unattended-upgrades`.
- Renders `/etc/apt/apt.conf.d/20auto-upgrades` and `/etc/apt/apt.conf.d/51serversetup-unattended-upgrades` with Debian or Ubuntu security origins and `Unattended-Upgrade::Automatic-Reboot "false"` by default.
- Validates APT configuration syntax via `/usr/bin/apt-config dump`.

## Running Selective Roles

Use `--only` on `plan` or `apply` to pass Ansible `--tags`:

```bash
sudo serversetup apply --config server-config.yml --only ssh,firewall
```

## Check Mode and Idempotency

- Every role is written to be idempotent: applying the same configuration a second time leaves already-converged resources untouched (`changed=0`).
- Read-only inspection tasks run with `check_mode: false` and `changed_when: false` so `serversetup apply --config <file> --check` can accurately inspect host state before reporting planned changes.
- Note that check mode cannot execute downstream verification commands (like `docker --version` when Docker is not yet installed); those tasks are skipped cleanly in check mode.

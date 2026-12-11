# Security Model and Operational Precautions

ServerSetup configures security-sensitive Linux subsystems. Every layer is designed around **safe defaults**, **defense-in-depth**, and **explicit user control**.

## Core Security Controls

### 1. Input Validation and No Arbitrary Execution
- All YAML configurations are parsed strictly with `yaml.safe_load` and validated by Pydantic v2 models with `extra="forbid"`.
- Hostnames, IANA timezones, locales, POSIX usernames, Linux group names, login shell paths, TCP/UDP port specifications, and OpenSSH public keys are validated against strict allowlists and patterns.
- ServerSetup **never** executes arbitrary shell commands supplied in YAML files and **never** passes `shell=True` to `subprocess`. All subprocess invocations pass explicit `argv` lists.

### 2. Secret Exclusion Policy
- ServerSetup never asks for, accepts, exports, or logs passwords, passphrases, private SSH keys, or API tokens.
- Both `load_config_file` and `dump_config_yaml` scan for forbidden secret field names (`password`, `private_key`, `token`, etc.) and PEM private key headers (`-----BEGIN ... PRIVATE KEY-----`), raising `SecretDetectedError` immediately if detected.
- Temporary Ansible extra-vars files are created inside a `0700` temporary directory with `0600` file permissions and removed unconditionally in a `finally` block.

### 3. SSH Anti-Lockout Safeguards
- ServerSetup never overwrites `/etc/ssh/sshd_config` wholesale; it deploys a managed drop-in at `/etc/ssh/sshd_config.d/10-serversetup.conf` and backs up `/etc/ssh/sshd_config` first.
- Before disabling password authentication (`password_authentication: false`), ServerSetup verifies in **both Python and Ansible** that either:
  1. At least one user in the configuration has a validated SSH public key, **or**
  2. At least one non-empty `authorized_keys` file already exists on the host, **or**
  3. The operator explicitly sets `allow_password_disable_without_key_check: true` after reviewing the lockout warning.
- Both `pubkey_authentication: false` and `password_authentication: false` together are unconditionally rejected.
- OpenSSH configuration is validated via `/usr/sbin/sshd -t` before restarting the SSH service.

### 4. Firewall Anti-Lockout Safeguards
- When UFW is enabled with `default_incoming: deny` or `reject`, ServerSetup verifies in Python that the configured SSH port (and any detected active `SSH_CONNECTION` port) is explicitly allowed.
- Inside the Ansible `firewall` role, SSH allow rules are added **first**, verified via `ufw show added`, and only then are default deny policies and `ufw --force enable` executed.

### 5. Docker Privilege Transparency
- Adding a user to the `docker` group grants **root-equivalent privileges** on the host (any member can mount `/` into a privileged container).
- The interactive wizard displays a dedicated warning before asking about `docker` group membership, and `serversetup validate` emits a prominent warning whenever `docker.docker_users` is non-empty.
- Docker is installed strictly from Docker's official HTTPS repository with GPG key verification (`deb822_repository` + `/etc/apt/keyrings/docker.asc`), never via unverified `curl | sh` scripts.

### 6. Non-Destructive User & SSH Key Handling
- Existing users are never deleted and existing group memberships are preserved (`append: true`).
- Existing `~/.ssh/authorized_keys` entries are preserved by default (`overwrite_authorized_keys: false`).

### 7. Monitoring & Backup Secret Isolation
- Prometheus `node_exporter` binds strictly to `127.0.0.1:9100` by default; non-loopback listen addresses emit an explicit security warning because `node_exporter` provides no built-in authentication.
- Automated Restic backups never store passphrases or cloud credentials in YAML or generated scripts. Any repository URI containing inline credentials (`user:pass@`) or forbidden keys (`restic_password`, `aws_secret_access_key`) is rejected with `SecretDetectedError`. Passphrases are loaded solely at runtime from a root-owned (`0600`) file on the server.

## Configuration Backups and Rollback Limitations

Before modifying key configuration files (`/etc/ssh/sshd_config`, `/etc/ufw/user*.rules`, `/etc/default/ufw`, `/etc/apt/apt.conf.d/*`, and existing `authorized_keys`), ServerSetup copies backups into:

```text
/var/backups/serversetup/   (owner root:root, mode 0700)
```

Ansible's `backup: true` also stores timestamped copies beside modified files where supported.

### Important Rollback Limitations

Restoring backed-up configuration files is **not** a complete system rollback:
- Restoring config files does **not** uninstall APT packages installed during setup (such as `ufw`, `docker-ce`, `unattended-upgrades`, or `openssh-server`).
- Restoring config files does **not** remove newly created Linux user accounts, home directories, or group memberships.
- Restoring config files does **not** automatically reload running daemons, reset active network connections, or revert container/database data created after setup.

For production or critical hosts, take a VM snapshot or filesystem backup before running initial provisioning, and keep a second SSH session open while testing SSH or firewall changes.

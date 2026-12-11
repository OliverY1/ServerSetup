# Configuration Reference

ServerSetup uses declarative YAML files validated strictly by Pydantic v2 (`extra="forbid"`). Unknown keys, invalid values, and any embedded secrets (passwords, private SSH keys, tokens) are rejected before execution.

## Schema Version

Every configuration file specifies a schema version:

```yaml
version: "1"
```

### Versioning and Future Migration Strategy

- `version` is a string major schema identifier (`"1"` in ServerSetup v0.1.0).
- Additive, backward-compatible optional fields remain within version `"1"`.
- Any future breaking schema change (renaming keys, changing defaults with security impact, or restructuring sections) will increment the schema version (e.g., `"2"`).
- Future releases introducing schema `"2"` will ship an explicit `serversetup migrate` converter rather than silently reinterpreting `"1"` files, ensuring existing saved configurations remain predictable and auditable.

---

## Complete Schema Reference

### `system`

Configures basic Linux host properties and APT maintenance. If `system` is provided with fields like `hostname` or `timezone` and `enabled` is omitted, `enabled` is inferred as `true`.

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `enabled` | `bool` | `false` | Enable the `system` Ansible role. |
| `hostname` | `str \| null` | `null` | RFC 1123 hostname (e.g., `web-01` or `srv.example.com`). Existing hostname is preserved when `null`. |
| `timezone` | `str \| null` | `null` | Valid IANA timezone (e.g., `UTC`, `Europe/Stockholm`). Existing timezone is preserved when `null`. |
| `locale` | `str \| null` | `null` | System locale to generate and set (e.g., `en_US.UTF-8`). Existing locale is preserved when `null`. |
| `update_package_index` | `bool` | `true` | Refresh APT package indexes (`apt-get update`, cached for 1 hour). |
| `upgrade_packages` | `bool` | `false` | Run `apt-get` safe upgrade of installed packages. |

---

### `users`

List of user specifications. When empty (`[]`), the `users` role is skipped.

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `username` | `str` | *(required)* | POSIX username matching `^[a-z_][a-z0-9_-]{0,31}$`. `root` is disallowed. |
| `sudo` | `bool` | `false` | Add the user to the `sudo` group (installing `sudo` if absent). |
| `groups` | `list[str]` | `[]` | Additional Linux groups to create (if missing) and append to the user. |
| `shell` | `str` | `"/bin/bash"` | Login shell path (must be an absolute path without `..`). |
| `ssh_authorized_keys` | `list[str]` | `[]` | OpenSSH **public** keys only (`ssh-ed25519`, `ssh-rsa`, `ecdsa-sha2-*`, `sk-*`). Private keys are rejected. |
| `create_home` | `bool` | `true` | Create the user's home directory if missing. |
| `overwrite_authorized_keys` | `bool` | `false` | When `false` (default), public keys are appended so existing keys are never lost. Set `true` only to replace the entire `authorized_keys` file. |

---

### `ssh`

Hardens OpenSSH via a managed drop-in file at `/etc/ssh/sshd_config.d/10-serversetup.conf` without overwriting `/etc/ssh/sshd_config`.

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `enabled` | `bool` | `false` | Enable the `ssh` Ansible role. |
| `port` | `int` | `22` | SSH TCP listening port (`1`–`65535`). |
| `pubkey_authentication` | `bool` | `true` | Enable OpenSSH public key authentication. |
| `password_authentication` | `bool` | `true` | Enable/disable SSH password and keyboard-interactive authentication. |
| `permit_root_login` | `bool \| "no" \| "prohibit-password" \| "yes"` | `false` | Root SSH login policy (`false` maps to `"no"`, `true` maps to `"yes"`). |
| `max_auth_tries` | `int` | `3` | Maximum authentication attempts per connection (`1`–`10`). |
| `x11_forwarding` | `bool` | `false` | Enable/disable X11 forwarding. |
| `allow_password_disable_without_key_check` | `bool` | `false` | Explicit lockout-risk override allowing `password_authentication: false` even when no SSH public keys are found in `users` or on the host. |

---

### `firewall`

Configures UFW (`ufw`) with mandatory SSH connectivity protection.

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `enabled` | `bool` | `false` | Enable the `firewall` Ansible role. |
| `default_incoming` | `"deny" \| "reject" \| "allow"` | `"deny"` | Default incoming UFW policy. |
| `default_outgoing` | `"allow" \| "deny" \| "reject"` | `"allow"` | Default outgoing UFW policy. |
| `allow_ssh` | `bool` | `true` | Always allow the configured SSH port (and active SSH session port if different) before enabling UFW. |
| `allow_http` | `bool` | `false` | Allow TCP port `80`. |
| `allow_https` | `bool` | `false` | Allow TCP port `443`. |
| `allowed_ports` | `list[int \| str]` | `[]` | Additional ports as integers (`8080`, defaults to TCP) or `"<port>/<tcp\|udp>"` (e.g., `"51820/udp"`). |

---

### `docker`

Installs Docker Engine from Docker's official signed APT repository.

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `enabled` | `bool` | `false` | Enable the `docker` Ansible role. |
| `install_compose_plugin` | `bool` | `true` | Also install `docker-compose-plugin` (`docker compose`). |
| `enable_service` | `bool` | `true` | Enable and start `docker.service` when systemd is present. |
| `docker_users` | `list[str]` | `[]` | Existing or newly created non-root users to append to the `docker` group. **Warning:** `docker` group membership grants root-equivalent access on the host. |

---

### `updates`

Installs and configures `unattended-upgrades` for automated OS security patching. If `automatic_security_updates: true` is provided and `enabled` is omitted, `enabled` is inferred as `true`.

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `enabled` | `bool` | `false` | Enable the `updates` Ansible role. |
| `automatic_security_updates` | `bool` | `false` | Enable periodic security updates. |
| `update_package_lists_interval` | `int` | `1` | Interval in days (`1`–`30`) to refresh APT package lists. |
| `unattended_upgrade_interval` | `int` | `1` | Interval in days (`1`–`30`) to install security upgrades. |
| `autoclean_interval` | `int` | `7` | Interval in days (`0`–`90`) to autoclean cached packages. |
| `automatic_reboot` | `bool` | `false` | Whether to automatically reboot when required by security patches. Disabled by default to prevent unexpected downtime. |
| `remove_unused_dependencies` | `bool` | `true` | Remove unused automatically installed dependencies and old kernels. |

---

## Minimal Shorthand Example

ServerSetup supports concise YAML configurations as well as fully explicit ones:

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

updates:
  automatic_security_updates: true
```

## Built-in Profiles

ServerSetup ships three starter profiles in `profiles/` (also bundled inside the installed Python wheel):

- `minimal`: Basic system settings, SSH hardening (preserving password auth until keys are added), UFW allowing SSH, and unattended security updates.
- `web-server`: Extends `minimal` with HTTP (80) and HTTPS (443) allowed in UFW.
- `docker-host`: Extends `web-server` with Docker Engine and Docker Compose enabled.

Export any profile as a starting point:

```bash
serversetup export --profile docker-host --output server-config.yml
```

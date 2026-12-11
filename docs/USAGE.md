# CLI Usage Guide

ServerSetup provides both a guided interactive terminal wizard and non-interactive commands for validating, planning, exporting, and applying YAML server configurations.

## Global Options

```text
serversetup [--no-color] [-V | --version] [COMMAND] [OPTIONS]
```

- `--no-color`: Disable ANSI colors (also automatically respected when the `NO_COLOR` environment variable is set).
- `-V`, `--version`: Display version information and exit.
- `-h`, `--help`: Display help for the root CLI or any subcommand.

---

## Commands

### `serversetup` / `serversetup configure`

Launch the interactive configuration wizard. The wizard asks one question at a time and **never modifies your system while you are answering questions**.

```bash
serversetup
serversetup configure
serversetup configure --profile minimal
serversetup configure --resume server-config.yml
serversetup configure --no-apply --output my-server.yml
```

Options:
- `--resume FILE`, `--config FILE`: Seed the wizard from an existing YAML configuration file.
- `--profile NAME`: Seed the wizard from a built-in profile (`minimal`, `web-server`, `docker-host`).
- `--output FILE`, `-o FILE`: Default file path offered when saving during the review step.
- `--no-apply`: Author and save configurations without offering immediate execution.
- `--offline`: Skip internet reachability probing during startup detection.
- `--verbose`, `-v`: Stream full Ansible output if you choose to apply at the end.

Navigation during the wizard:
- Choose **Learn more about this module** on any step for a detailed operational explanation.
- Choose **Go back to previous step** to revisit earlier answers.
- Choose **No / Skip this module** to leave a subsystem untouched.
- Press `Ctrl+C` or select **Cancel wizard safely** at any point to exit with zero system changes.

---

### `serversetup detect`

Inspect the host operating system, architecture, package manager, privileges, Ansible availability, internet connectivity, SSH state, UFW, and Docker presence.

```bash
serversetup detect
serversetup detect --offline
serversetup detect --json
```

Exit codes:
- `0`: Host operating system is officially supported.
- `2`: Host operating system is unsupported.

---

### `serversetup validate`

Validate a YAML configuration file against the Pydantic schema, secret-exclusion rules, and cross-module safety invariants (SSH lockout and firewall port preservation).

```bash
serversetup validate --config server-config.yml
serversetup validate server-config.yml
serversetup validate --config server-config.yml --strict
```

Options:
- `--config FILE`, `-c FILE` (or positional `FILE`): Path to the YAML configuration file.
- `--strict`: Also enforce target-host runtime checks (such as verifying existing SSH `authorized_keys` files on the local host when `password_authentication: false`).

---

### `serversetup plan`

Display a static plan of all intended actions described by a YAML configuration file without making any system changes.

```bash
serversetup plan --config server-config.yml
serversetup plan --config server-config.yml --only ssh --only firewall
sudo serversetup plan --config server-config.yml --check
```

Options:
- `--config FILE`, `-c FILE` (or positional `FILE`): Configuration file to plan.
- `--only MODULE`: Filter plan to one or more modules (`system`, `users`, `ssh`, `firewall`, `docker`, `updates`). Can be repeated or comma-separated.
- `--check`: After showing the static plan, also invoke Ansible in check mode (`--check --diff`) on the local host (requires root privileges and a supported OS).
- `--verbose`, `-v`: Stream full Ansible output when `--check` is set.

#### Static Plan vs. Ansible Check Mode

- **Static Plan (`serversetup plan`)**: Purely inspects the YAML file and builds a deterministic summary table. Makes zero system calls and works on any OS.
- **Ansible Check Mode (`--check`)**: Runs `ansible-playbook --check --diff` against the local host. While ServerSetup roles are written to support check mode cleanly, check mode is a best-effort simulation and does not guarantee zero side effects across every third-party system utility.

---

### `serversetup apply`

Validate and execute a saved YAML configuration using Ansible.

```bash
sudo serversetup apply --config server-config.yml --check
sudo serversetup apply --config server-config.yml
sudo serversetup apply --config server-config.yml --yes
sudo serversetup apply --config server-config.yml --only ssh,firewall --verbose
```

Options:
- `--config FILE`, `-c FILE` (or positional `FILE`): Configuration file to apply.
- `--check`: Execute Ansible in check mode (`--check --diff`) without live changes.
- `--yes`, `-y`: Skip the interactive confirmation prompt (for automated scripts).
- `--only MODULE`: Restrict execution to selected Ansible role tag(s).
- `--offline`: Skip the pre-flight internet connectivity check.
- `--verbose`, `-v`: Stream full Ansible task output.

---

### `serversetup export`

Export a validated, secret-free YAML configuration file.

```bash
serversetup export --output server-config.yml
serversetup export --profile web-server --output web-config.yml
serversetup export --template --output starter.yml
serversetup export --config existing.yml --output canonical.yml
```

Options:
- `--output FILE`, `-o FILE` (required): Destination YAML file path.
- `--profile NAME`: Export one of the built-in profiles (`minimal`, `web-server`, `docker-host`).
- `--config FILE`, `-c FILE`: Validate and re-export an existing file in canonical formatting.
- `--template`: Export a clean default template.
- If none of `--profile`, `--config`, or `--template` is passed, ServerSetup runs the interactive wizard in export-only mode.

---

### `serversetup version`

Print ServerSetup version, Python version, and detected Ansible Core version.

```bash
serversetup version
```

---

## Exit Codes

| Exit Code | Meaning |
| --------- | ------- |
| `0` | Success |
| `1` | General CLI or runtime error |
| `2` | Unsupported operating system or environment compatibility error |
| `3` | Missing administrative (root) privileges |
| `4` | Configuration parsing, schema validation, or secret detection error |
| `5` | Security or safety violation (e.g., SSH or firewall lockout safeguard) |
| `6` | Ansible execution failure |
| `130` | Safely cancelled by user (`Ctrl+C` or wizard cancel) |

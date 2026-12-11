# Architecture and Design Decisions

ServerSetup is intentionally split into two distinct layers: a **Python control plane** for user interaction, detection, validation, and orchestration, and an **Ansible execution plane** for idempotent Linux system configuration.

```text
+-------------------------------------------------------------------+
|                      Python Control Plane                         |
|                                                                   |
|  CLI (cli.py) ---> Detector (detector.py)                         |
|       |                                                           |
|       +---> Interactive Wizard (wizard.py + modules/*.py)         |
|       |         Uses Rich + Questionary; zero host mutations      |
|       v                                                           |
|  Configuration Schema & Validation (config.py + validation.py)    |
|       |     Pydantic v2 strict schema + secret & lockout guards   |
|       v                                                           |
|  Execution Engine (engine.py) ---> AnsibleExecutor (executor.py)  |
|             Pre-flight checks, 0600 temp vars file, argv Popen    |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|                     Ansible Execution Plane                       |
|                                                                   |
|  ansible/playbooks/site.yml (connection: local, localhost)        |
|    ├── pre_tasks: OS assertion, uid==0 assertion, backup dir      |
|    ├── roles/system                                               |
|    ├── roles/users                                                |
|    ├── roles/ssh       (10-serversetup.conf + sshd -t + handler)  |
|    ├── roles/firewall  (UFW allow SSH before enable)              |
|    ├── roles/docker    (signed GPG key + deb822 repo + verify)    |
|    └── roles/updates   (unattended-upgrades, no auto-reboot)      |
+-------------------------------------------------------------------+
```

## Separation of Responsibilities

### Why Python Handles UX and Validation
- Interactive prompting (`questionary`), structured terminal rendering (`rich`), strict schema validation (`pydantic`), and cross-module safety invariants are far cleaner, more testable, and more expressive in typed Python than in Jinja/Ansible alone.
- Zero host mutations happen while the user navigates the wizard; the entire wizard produces a pure in-memory `ServerConfig` object that can be previewed, validated, exported to YAML, or passed to Ansible.

### Why Ansible Handles System Changes
- Ansible provides battle-tested idempotency, declarative file/package/user/service primitives, template rendering with `validate`, automatic file backups, handlers for service restarts, and `--check --diff` support.
- System configuration logic lives in clean, reusable, independently inspectable roles under `ansible/roles/`.

## Key Design Decisions

1. **Zero External Ansible Galaxy Dependencies**:
   All six roles use exclusively `ansible.builtin` modules (including `ansible.builtin.deb822_repository` for Docker's APT source). Users never have to run `ansible-galaxy collection install` after `pipx install serversetup`.

2. **System Python Interpreter for Local Target Execution**:
   `ansible/inventory/localhost.yml` sets `ansible_python_interpreter: /usr/bin/python3` so `ansible.builtin.apt` uses Debian/Ubuntu's system `python3-apt` bindings even when ServerSetup itself runs inside an isolated `pipx` or `.venv` virtual environment.

3. **Bundled Assets for Both Editable and Wheel Installs**:
   `pyproject.toml` uses Hatchling's `force-include` to bundle `ansible/` and `profiles/` inside `serversetup/data/` when building wheels, while `serversetup.paths` transparently resolves either packaged resources (`importlib.resources`) or the repository root in editable development checkouts.

4. **Defense-in-Depth Safety Checks**:
   Critical invariants — OS support, root privileges, SSH key presence before disabling password authentication, and SSH port presence before enabling UFW — are enforced in **both** Python (`validation.py` / `engine.py`) and Ansible (`assert` tasks in `site.yml`, `roles/ssh`, and `roles/firewall`).

5. **OpenSSH Drop-in Precedence (`10-serversetup.conf`)**:
   OpenSSH applies *first-match-wins* semantics when loading `/etc/ssh/sshd_config.d/*.conf`. Naming the managed drop-in `10-serversetup.conf` ensures ServerSetup's directives take precedence over cloud-init's `50-cloud-init.conf` without overwriting `/etc/ssh/sshd_config`.

6. **Container-Aware Service Handling**:
   `site.yml` checks `/run/systemd/system` so roles can run cleanly in both full systemd Linux hosts and isolated CI containers without crashing on `systemctl` when systemd is not PID 1.

## Project Structure

```text
ServerSetup/
├── src/serversetup/
│   ├── __init__.py       # Package version & schema version
│   ├── cli.py            # Argument parser & subcommand handlers
│   ├── config.py         # Pydantic models, YAML I/O, profile loader
│   ├── detector.py       # OS, privilege, Ansible, network & SSH inspection
│   ├── engine.py         # Static planning, pre-flight checks, orchestration
│   ├── exceptions.py     # Typed exception hierarchy & exit codes
│   ├── executor.py       # Safe subprocess Ansible runner & recap parser
│   ├── paths.py          # Wheel + source asset locator
│   ├── terminal.py       # Rich rendering & Questionary prompt wrappers
│   ├── validation.py     # Cross-module security & lockout validation
│   ├── wizard.py         # Step-by-step interactive wizard
│   └── modules/          # Per-subsystem wizard modules (system..updates)
├── ansible/
│   ├── ansible.cfg
│   ├── inventory/localhost.yml
│   ├── playbooks/site.yml
│   └── roles/{system,users,ssh,firewall,docker,updates}/
├── profiles/             # Built-in starter YAML profiles
├── examples/             # Annotated real-world configuration examples
├── tests/                # Pytest unit and CLI test suite
└── docs/                 # User, architecture, security & Ansible docs
```

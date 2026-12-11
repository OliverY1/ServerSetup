# Contributing to ServerSetup

Thank you for your interest in contributing to ServerSetup. Contributions of bug reports, documentation improvements, Ansible role enhancements, tests, and new features are welcome.

## Code of Conduct

All contributors and community members are expected to abide by the [Code of Conduct](CODE_OF_CONDUCT.md).

## Development Setup

ServerSetup requires Python 3.11+ and uses a standard virtual environment with `pyproject.toml`:

```bash
git clone https://github.com/OliverY1/ServerSetup.git
cd ServerSetup
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev]"
```

## Coding Standards

- **Python**: Follow PEP 8, type-annotate new functions, and keep lines within 100 characters. Format and lint with Ruff:
  ```bash
  .venv/bin/ruff format src tests
  .venv/bin/ruff check src tests
  ```
- **Security**:
  - Never use `shell=True` with user-controlled inputs.
  - Never store or log passwords, private SSH keys, or tokens.
  - Never weaken SSH or firewall anti-lockout safeguards.
  - Back up system files before modifying them in Ansible roles.
- **Ansible**:
  - Prefer `ansible.builtin` modules over `command` or `shell`.
  - Every role must be idempotent (a second run should report `changed=0`).
  - Use handlers for service restarts and validate configurations (e.g., `sshd -t`) before restarting services.
  - Verify syntax with:
    ```bash
    ANSIBLE_CONFIG=ansible/ansible.cfg .venv/bin/ansible-playbook --syntax-check ansible/playbooks/site.yml
    ```

## Running Tests

Run the automated test suite before opening a pull request:

```bash
.venv/bin/pytest --cov=serversetup
.venv/bin/python -m compileall -q src tests
```

Never run destructive system tests directly against your development host. Use mocked system boundaries for unit tests and ephemeral Docker containers or virtual machines for integration tests.

## Submitting Pull Requests

1. Fork the repository and create a descriptive branch from `main` (e.g., `fix/ssh-port-validation` or `feat/fail2ban-role`).
2. Keep pull requests focused on a single concern.
3. Include unit tests for bug fixes and new behavior.
4. Update relevant documentation in `docs/` and `CHANGELOG.md` when behavior changes.
5. Ensure all GitHub Actions CI checks pass.

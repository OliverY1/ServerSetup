# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |

## Reporting a Vulnerability

ServerSetup modifies security-critical Linux server components including OpenSSH, UFW, sudoers/users, Docker, and automatic security updates. We take all security reports seriously.

**Please do not report security vulnerabilities through public GitHub issues.**

Instead, please report them privately using one of the following methods:

1. **GitHub Security Advisories** (preferred): Open a private vulnerability report via the repository's **Security -> Advisories -> Report a vulnerability** page.
2. **Direct Maintainer Contact**: If private advisories are unavailable, open an issue requesting a private security contact channel without disclosing exploit details.

### What to Include

- A clear description of the vulnerability and affected component (Python CLI, validation logic, or specific Ansible role).
- Steps to reproduce or a minimal proof-of-concept configuration.
- Affected operating system(s) and ServerSetup version.
- Potential impact (e.g., privilege escalation, command injection, SSH lockout bypass, secret disclosure).

### Response Timeline

- **Acknowledgement**: Within 72 hours.
- **Initial assessment**: Within 7 days.
- **Fix and coordinated disclosure**: We aim to publish a patched release and advisory as rapidly as practical once a fix is verified.

## Security Design Expectations

For operational precautions, backup locations, and rollback limitations when using ServerSetup, see [docs/SECURITY.md](docs/SECURITY.md).

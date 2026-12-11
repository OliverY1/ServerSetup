"""Custom exception hierarchy for ServerSetup."""

from __future__ import annotations


class ServerSetupError(Exception):
    """Base exception for all ServerSetup errors."""

    exit_code: int = 1


class CompatibilityError(ServerSetupError):
    """Raised when the host operating system or environment is unsupported."""

    exit_code: int = 2


class PrivilegeError(ServerSetupError):
    """Raised when required administrative privileges are missing."""

    exit_code: int = 3


class ConfigurationError(ServerSetupError):
    """Raised when configuration loading, parsing, or validation fails."""

    exit_code: int = 4


class SecretDetectedError(ConfigurationError):
    """Raised when forbidden secrets (passwords, private keys) are found in config."""

    exit_code: int = 4


class SafetyViolationError(ConfigurationError):
    """Raised when a configuration violates SSH or firewall lockout safeguards."""

    exit_code: int = 5


class ExecutionError(ServerSetupError):
    """Raised when Ansible execution fails or cannot be launched."""

    exit_code: int = 6


class UserCancelledError(ServerSetupError):
    """Raised when the user safely cancels an interactive operation."""

    exit_code: int = 130

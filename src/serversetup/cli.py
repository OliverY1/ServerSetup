"""Command-line interface entry point for ServerSetup."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from collections.abc import Sequence
from pathlib import Path

from serversetup import __version__
from serversetup.config import (
    ServerConfig,
    list_profiles,
    load_config_file,
    load_profile,
    save_config_file,
)
from serversetup.detector import detect_system
from serversetup.engine import ExecutionEngine, build_plan
from serversetup.exceptions import (
    ConfigurationError,
    ServerSetupError,
    UserCancelledError,
)
from serversetup.terminal import TerminalUI
from serversetup.validation import validate_config
from serversetup.wizard import ConfigurationWizard


def build_parser() -> argparse.ArgumentParser:
    """Construct the ServerSetup CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="serversetup",
        description=(
            "ServerSetup — Interactive terminal-based Linux server configuration tool "
            "powered by Ansible.\n\n"
            "Running 'serversetup' with no subcommand launches the interactive wizard."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  serversetup                                Launch interactive wizard\n"
            "  serversetup detect                         Check OS compatibility & environment\n"
            "  serversetup export --profile minimal -o server-config.yml\n"
            "  serversetup validate --config server-config.yml\n"
            "  serversetup plan --config server-config.yml\n"
            "  sudo serversetup apply --config server-config.yml --check\n"
            "  sudo serversetup apply --config server-config.yml\n"
        ),
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable colored terminal output (also respects NO_COLOR).",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="store_true",
        help="Display ServerSetup version information and exit.",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    # configure
    p_configure = subparsers.add_parser(
        "configure",
        help="Launch the interactive configuration wizard.",
        description="Launch the step-by-step interactive server configuration wizard.",
    )
    p_configure.add_argument(
        "--resume",
        "--config",
        dest="resume",
        metavar="FILE",
        help="Resume editing an existing YAML configuration file.",
    )
    p_configure.add_argument(
        "--profile",
        metavar="NAME",
        help=f"Seed the wizard from a built-in profile ({', '.join(list_profiles())}).",
    )
    p_configure.add_argument(
        "--output",
        "-o",
        metavar="FILE",
        help="Default output path if you save the configuration during review.",
    )
    p_configure.add_argument(
        "--no-apply",
        action="store_true",
        help="Run in planning/export mode without offering to apply changes immediately.",
    )
    p_configure.add_argument(
        "--offline",
        action="store_true",
        help="Skip internet connectivity check during system detection.",
    )
    p_configure.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show full Ansible output if applying changes.",
    )

    # detect
    p_detect = subparsers.add_parser(
        "detect",
        help="Display operating system information and compatibility status.",
        description="Inspect the host operating system, architecture, privileges, and tooling.",
    )
    p_detect.add_argument(
        "--offline",
        action="store_true",
        help="Skip internet connectivity check.",
    )
    p_detect.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Output system detection report as machine-readable JSON.",
    )

    # validate
    p_validate = subparsers.add_parser(
        "validate",
        help="Validate a YAML configuration file against schema and security rules.",
        description="Validate syntax, schema fields, secret exclusion, and lockout safeguards.",
    )
    p_validate.add_argument(
        "--config",
        "-c",
        dest="config_flag",
        metavar="FILE",
        help="Path to the YAML configuration file to validate.",
    )
    p_validate.add_argument(
        "config_pos",
        nargs="?",
        metavar="FILE",
        help="Optional positional path to the YAML configuration file.",
    )
    p_validate.add_argument(
        "--strict",
        action="store_true",
        help="Enforce target host runtime checks (e.g. host SSH key verification).",
    )

    # plan
    p_plan = subparsers.add_parser(
        "plan",
        help="Display planned changes without applying them.",
        description=(
            "Show a static plan of configuration actions from a YAML file without modifying "
            "the host. Optionally pass --check on a supported host as root to also run "
            "Ansible check mode (best-effort dry run; not guaranteed side-effect free)."
        ),
    )
    p_plan.add_argument(
        "--config",
        "-c",
        dest="config_flag",
        metavar="FILE",
        help="Path to the YAML configuration file.",
    )
    p_plan.add_argument(
        "config_pos",
        nargs="?",
        metavar="FILE",
        help="Optional positional path to the YAML configuration file.",
    )
    p_plan.add_argument(
        "--only",
        dest="only",
        action="append",
        metavar="MODULE",
        help=(
            "Restrict plan to specific module(s): system, users, ssh, firewall, "
            "fail2ban, docker, updates, monitoring, backups."
        ),
    )
    p_plan.add_argument(
        "--check",
        action="store_true",
        help=(
            "Also run Ansible check mode (--check --diff) on this host "
            "(requires root & supported OS)."
        ),
    )
    p_plan.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show full Ansible output when --check is enabled.",
    )

    # apply
    p_apply = subparsers.add_parser(
        "apply",
        help="Apply a saved YAML configuration using Ansible.",
        description="Validate and apply a ServerSetup YAML configuration file via Ansible.",
    )
    p_apply.add_argument(
        "--config",
        "-c",
        dest="config_flag",
        metavar="FILE",
        help="Path to the YAML configuration file.",
    )
    p_apply.add_argument(
        "config_pos",
        nargs="?",
        metavar="FILE",
        help="Optional positional path to the YAML configuration file.",
    )
    p_apply.add_argument(
        "--check",
        action="store_true",
        help="Run Ansible in check mode (--check --diff) rather than making live changes.",
    )
    p_apply.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Skip interactive confirmation prompt before applying.",
    )
    p_apply.add_argument(
        "--only",
        dest="only",
        action="append",
        metavar="MODULE",
        help=(
            "Apply only selected module(s): system, users, ssh, firewall, "
            "fail2ban, docker, updates, monitoring, backups."
        ),
    )
    p_apply.add_argument(
        "--offline",
        action="store_true",
        help="Skip internet connectivity check during pre-flight detection.",
    )
    p_apply.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Stream complete Ansible output.",
    )

    # export
    p_export = subparsers.add_parser(
        "export",
        help="Export a validated configuration to a YAML file.",
        description=(
            "Export a ServerSetup configuration to YAML from a built-in profile, "
            "an existing config, a clean starter template, or the interactive wizard."
        ),
    )
    p_export.add_argument(
        "--output",
        "-o",
        required=True,
        metavar="FILE",
        help="Destination YAML file path (e.g. server-config.yml).",
    )
    export_src = p_export.add_mutually_exclusive_group()
    export_src.add_argument(
        "--profile",
        metavar="NAME",
        help=f"Export a built-in profile ({', '.join(list_profiles())}).",
    )
    export_src.add_argument(
        "--config",
        "-c",
        metavar="FILE",
        help="Validate and re-export an existing configuration file in canonical format.",
    )
    export_src.add_argument(
        "--template",
        action="store_true",
        help="Export a clean default configuration template with safe defaults.",
    )
    p_export.add_argument(
        "--offline",
        action="store_true",
        help="Skip internet connectivity check when launching interactive export.",
    )

    # version
    subparsers.add_parser(
        "version",
        help="Display ServerSetup version and runtime environment information.",
    )

    return parser


def _resolve_config_path(args: argparse.Namespace) -> Path:
    raw = getattr(args, "config_flag", None) or getattr(args, "config_pos", None)
    if not raw:
        raise ConfigurationError("A configuration file path is required. Pass --config <file>.")
    return Path(raw).expanduser()


def _cmd_version(ui: TerminalUI) -> int:
    info = detect_system(check_internet=False)
    ui.console.print(f"ServerSetup v{__version__}")
    ui.console.print(f"Python: {platform.python_version()}")
    ui.console.print(f"Ansible: {info.ansible_version or 'not found'}")
    return 0


def _cmd_detect(ui: TerminalUI, args: argparse.Namespace) -> int:
    info = detect_system(check_internet=not args.offline)
    if args.as_json:
        print(json.dumps(info.to_dict(), indent=2))
        return 0 if info.is_supported else 2
    ui.show_system_info(info)
    return 0 if info.is_supported else 2


def _cmd_validate(ui: TerminalUI, args: argparse.Namespace) -> int:
    cfg_path = _resolve_config_path(args)
    config = load_config_file(cfg_path)
    sys_info = detect_system(check_internet=False) if args.strict else None
    report = validate_config(config, system_info=sys_info, strict_runtime=args.strict)

    ui.show_config_summary(config)
    ui.blank_line()
    ui.show_validation_report(report)

    if not report.is_valid:
        ui.error(f"Validation failed for {cfg_path}.")
        return 5

    ui.success(f"Configuration '{cfg_path}' is valid.")
    return 0


def _cmd_plan(ui: TerminalUI, args: argparse.Namespace) -> int:
    cfg_path = _resolve_config_path(args)
    config = load_config_file(cfg_path)
    info = detect_system(check_internet=False)
    report = validate_config(config, system_info=info, strict_runtime=False)

    plan_items = build_plan(
        config,
        active_ssh_port=info.ssh_inspection.active_ssh_port,
        only_modules=args.only,
    )
    ui.show_plan(plan_items)
    ui.blank_line()
    ui.show_validation_report(report)

    if not report.is_valid:
        return 5

    if args.check:
        ui.blank_line()
        ui.info(
            "Static planning complete. Now launching Ansible check mode (--check --diff) "
            "against this host..."
        )
        engine = ExecutionEngine(ui)
        engine.run(
            config,
            info,
            check_mode=True,
            tags=args.only,
            verbose=args.verbose,
        )
    else:
        ui.info(
            "This is a static configuration plan; no system commands were executed. "
            "Run 'sudo serversetup apply --config <file> --check' for an Ansible check-mode "
            "dry run."
        )
    return 0


def _cmd_apply(ui: TerminalUI, args: argparse.Namespace) -> int:
    cfg_path = _resolve_config_path(args)
    config = load_config_file(cfg_path)
    info = detect_system(check_internet=not args.offline)

    ui.show_config_summary(config, active_ssh_port=info.ssh_inspection.active_ssh_port)
    ui.blank_line()

    if not args.check and not args.yes:
        confirmed = ui.ask_confirm(
            f"Apply configuration from '{cfg_path}' to this server ({info.display_os})?",
            default=False,
        )
        if not confirmed:
            ui.info("Apply cancelled. No system changes were made.")
            return 130

    engine = ExecutionEngine(ui)
    engine.run(
        config,
        info,
        check_mode=args.check,
        tags=args.only,
        verbose=args.verbose,
    )
    return 0


def _cmd_export(ui: TerminalUI, args: argparse.Namespace) -> int:
    output_path = Path(args.output).expanduser()

    if args.profile:
        config = load_profile(args.profile)
    elif args.config:
        config = load_config_file(Path(args.config).expanduser())
    elif args.template:
        config = ServerConfig()
    else:
        info = detect_system(check_internet=not args.offline)
        wizard = ConfigurationWizard(ui, info)
        result = wizard.run(allow_apply=False, default_save_path=output_path)
        config = result.config

    report = validate_config(config, strict_runtime=False)
    saved = save_config_file(config, output_path)
    ui.success(f"Exported validated configuration to {saved}")
    if report.warnings or report.notes:
        ui.show_validation_report(report)
    return 0


def _cmd_configure(ui: TerminalUI, args: argparse.Namespace) -> int:
    initial_config: ServerConfig | None = None
    if getattr(args, "resume", None) and getattr(args, "profile", None):
        raise ConfigurationError("Specify either --resume or --profile, not both.")
    if getattr(args, "resume", None):
        initial_config = load_config_file(Path(args.resume).expanduser())
    elif getattr(args, "profile", None):
        initial_config = load_profile(args.profile)

    offline = bool(getattr(args, "offline", False))
    no_apply = bool(getattr(args, "no_apply", False))
    verbose = bool(getattr(args, "verbose", False))
    default_out = Path(args.output).expanduser() if getattr(args, "output", None) else None

    info = detect_system(check_internet=not offline)
    wizard = ConfigurationWizard(ui, info)
    result = wizard.run(
        initial_config=initial_config,
        allow_apply=not no_apply,
        default_save_path=default_out,
    )

    if result.action in ("apply", "check"):
        engine = ExecutionEngine(ui)
        engine.run(
            result.config,
            info,
            check_mode=(result.action == "check"),
            verbose=verbose,
        )
    else:
        if result.saved_path:
            ui.info(f"Configuration saved at {result.saved_path}. Apply later with:")
            ui.console.print(f"  sudo serversetup apply --config {result.saved_path}")
        else:
            ui.info("Exited without applying changes.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an explicit process exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    ui = TerminalUI(no_color=args.no_color)

    if args.version or args.command == "version":
        return _cmd_version(ui)

    try:
        if args.command is None or args.command == "configure":
            return _cmd_configure(ui, args)
        if args.command == "detect":
            return _cmd_detect(ui, args)
        if args.command == "validate":
            return _cmd_validate(ui, args)
        if args.command == "plan":
            return _cmd_plan(ui, args)
        if args.command == "apply":
            return _cmd_apply(ui, args)
        if args.command == "export":
            return _cmd_export(ui, args)

        parser.print_help()
        return 1
    except UserCancelledError as exc:
        ui.blank_line()
        ui.info(str(exc))
        return exc.exit_code
    except ServerSetupError as exc:
        ui.error(str(exc))
        return exc.exit_code
    except KeyboardInterrupt:
        ui.blank_line()
        ui.info("Interrupted by user. No further actions taken.")
        return 130


if __name__ == "__main__":
    sys.exit(main())

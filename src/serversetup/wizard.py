"""Interactive step-by-step configuration wizard for ServerSetup."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import questionary

from serversetup.config import (
    ServerConfig,
    list_profiles,
    load_config_file,
    load_profile,
    save_config_file,
)
from serversetup.detector import SystemInfo
from serversetup.exceptions import ConfigurationError, UserCancelledError
from serversetup.modules import ConfigModule, get_default_modules
from serversetup.terminal import TerminalUI
from serversetup.validation import validate_config


@dataclass
class WizardResult:
    """Outcome of running the interactive configuration wizard."""

    config: ServerConfig
    action: Literal["apply", "check", "exit"]
    saved_path: Path | None = None


class ConfigurationWizard:
    """Guides users through a 5-step core baseline plus an optional extras picker.

    Never performs any system modifications while gathering answers.
    """

    def __init__(
        self,
        ui: TerminalUI,
        system_info: SystemInfo,
        *,
        modules: list[ConfigModule] | None = None,
    ) -> None:
        self.ui = ui
        self.system_info = system_info
        self.modules = modules if modules is not None else get_default_modules()

    def run(
        self,
        *,
        initial_config: ServerConfig | None = None,
        allow_apply: bool = True,
        default_save_path: Path | None = None,
    ) -> WizardResult:
        """Run the interactive wizard and return the resulting configuration and chosen action."""
        self.ui.show_welcome(self.system_info)

        if not self.system_info.is_supported:
            self.ui.warning(
                f"{self.system_info.compatibility_reason} "
                "You can still build, review, and export a configuration YAML file, "
                "but applying changes is only permitted on supported operating systems."
            )
            self.ui.blank_line()

        config = (
            initial_config.model_copy(deep=True)
            if initial_config
            else self._choose_starting_point()
        )
        self._walk_modules(config)
        return self._review_loop(
            config,
            allow_apply=allow_apply,
            default_save_path=default_save_path,
        )

    def _choose_starting_point(self) -> ServerConfig:
        """Let the user start fresh, load a profile, or resume a saved configuration."""
        profiles = list_profiles()
        choices: list[questionary.Choice] = [
            questionary.Choice("Start from scratch (guided step-by-step)", value="fresh"),
        ]
        if profiles:
            choices.append(
                questionary.Choice(
                    f"Start from a built-in profile ({', '.join(profiles)})",
                    value="profile",
                )
            )
        choices.append(
            questionary.Choice("Resume from an existing YAML configuration file", value="resume")
        )

        mode = self.ui.ask_select("How would you like to begin?", choices=choices)

        if mode == "fresh":
            return ServerConfig()

        if mode == "profile":
            profile_name = self.ui.ask_select(
                "Select a starter profile:",
                choices=profiles,
            )
            cfg = load_profile(profile_name)
            self.ui.success(
                f"Loaded starter profile '{profile_name}'. You can customize each module next."
            )
            self.ui.blank_line()
            return cfg

        while True:
            path_str = self.ui.ask_text(
                "Enter path to existing YAML configuration file:",
                default="server-config.yml",
            ).strip()
            try:
                cfg = load_config_file(Path(path_str).expanduser())
                self.ui.success(f"Loaded configuration from {path_str}.")
                self.ui.blank_line()
                return cfg
            except ConfigurationError as exc:
                self.ui.error(str(exc))
                if not self.ui.ask_confirm("Try another file path?", default=True):
                    return ServerConfig()

    def _walk_modules(self, config: ServerConfig) -> None:
        """Walk core modules sequentially, then offer one optional extras selector."""
        core_modules = [m for m in self.modules if m.is_core]
        extra_modules = [m for m in self.modules if not m.is_core]

        total_core = len(core_modules)
        idx = 0
        while 0 <= idx < total_core:
            module = core_modules[idx]
            self.ui.show_module_header(idx + 1, total_core, module.title, module.short_description)

            while True:
                currently_enabled = module.is_enabled(config)
                choices: list[questionary.Choice] = []

                if currently_enabled:
                    choices.append(
                        questionary.Choice("Keep current settings and continue", value="keep")
                    )
                    choices.append(
                        questionary.Choice("Yes — Configure / edit this module", value="configure")
                    )
                    choices.append(questionary.Choice("Skip — Disable this module", value="skip"))
                else:
                    choices.append(
                        questionary.Choice("Yes — Configure this module", value="configure")
                    )
                    choices.append(questionary.Choice("No / Skip this module", value="skip"))

                choices.append(questionary.Choice("Learn more about this module", value="details"))
                if idx > 0:
                    choices.append(questionary.Choice("Go back to previous step", value="back"))
                choices.append(questionary.Choice("Cancel wizard safely", value="cancel"))

                decision = self.ui.ask_select(module.prompt_question, choices=choices)

                if decision == "details":
                    self.ui.show_module_details(module.title, module.detailed_description)
                    continue
                if decision == "back":
                    idx -= 1
                    self.ui.blank_line()
                    break
                if decision == "cancel":
                    raise UserCancelledError(
                        "Wizard cancelled safely. No system changes were made."
                    )
                if decision == "keep":
                    idx += 1
                    self.ui.blank_line()
                    break
                if decision == "skip":
                    module.disable(config)
                    idx += 1
                    self.ui.blank_line()
                    break
                if decision == "configure":
                    module.configure(config, self.ui, self.system_info)
                    idx += 1
                    self.ui.blank_line()
                    break

        if extra_modules:
            self._configure_extras(config, extra_modules)

    def _configure_extras(
        self,
        config: ServerConfig,
        extra_modules: list[ConfigModule],
    ) -> None:
        """Select and configure optional extra modules via a single checkbox prompt."""
        self.ui.show_notice_panel(
            "Optional Extras",
            "Core server configuration is complete. Select any optional tools you would "
            "like to configure (leave all unchecked to finish).",
            style="cyan",
        )
        selected_keys = set(
            self.ui.ask_checkbox(
                "Select optional modules to configure (Space to toggle, Enter to continue):",
                choices=[
                    questionary.Choice(
                        title=f"{mod.title} — {mod.short_description}",
                        value=mod.key,
                        checked=mod.is_enabled(config),
                    )
                    for mod in extra_modules
                ],
            )
        )
        self.ui.blank_line()

        selected_extras = [mod for mod in extra_modules if mod.key in selected_keys]
        for mod in extra_modules:
            if mod.key not in selected_keys:
                mod.disable(config)

        for pos, mod in enumerate(selected_extras, start=1):
            self.ui.show_module_header(pos, len(selected_extras), mod.title, mod.short_description)
            if mod.is_enabled(config):
                action = self.ui.ask_select(
                    f"'{mod.title}' is already configured. How would you like to proceed?",
                    choices=[
                        questionary.Choice("Keep current settings", value="keep"),
                        questionary.Choice("Edit settings", value="edit"),
                    ],
                )
                if action == "keep":
                    self.ui.blank_line()
                    continue
            mod.configure(config, self.ui, self.system_info)
            self.ui.blank_line()

    def _review_loop(
        self,
        config: ServerConfig,
        *,
        allow_apply: bool,
        default_save_path: Path | None,
    ) -> WizardResult:
        """Present summary, validation findings, YAML preview, save, edit, or apply."""
        saved_path: Path | None = None
        active_ssh_port = self.system_info.ssh_inspection.active_ssh_port

        while True:
            self.ui.show_config_summary(config, active_ssh_port=active_ssh_port)
            self.ui.blank_line()

            report = validate_config(
                config,
                system_info=self.system_info,
                strict_runtime=allow_apply and self.system_info.is_supported,
            )
            self.ui.show_validation_report(report)
            if report.errors or report.warnings or report.notes:
                self.ui.blank_line()

            choices: list[questionary.Choice] = []
            if allow_apply and self.system_info.is_supported and report.is_valid:
                choices.append(
                    questionary.Choice("Apply configuration now (via Ansible)", value="apply")
                )
                choices.append(
                    questionary.Choice(
                        "Run Ansible check mode (dry-run preview)",
                        value="check",
                    )
                )

            choices.extend(
                [
                    questionary.Choice("Save configuration to YAML file", value="save"),
                    questionary.Choice("Preview YAML configuration", value="preview"),
                    questionary.Choice("Go back and edit a module", value="edit"),
                    questionary.Choice("Exit without applying changes", value="exit"),
                ]
            )

            action = self.ui.ask_select("What would you like to do next?", choices=choices)

            if action == "preview":
                self.ui.show_yaml_preview(config)
                self.ui.blank_line()
                continue

            if action == "save":
                suggested = str(saved_path or default_save_path or "server-config.yml")
                dest = self.ui.ask_text("Save configuration to file:", default=suggested).strip()
                if dest:
                    saved_path = save_config_file(config, Path(dest).expanduser())
                    self.ui.success(f"Saved configuration to {saved_path}")
                    self.ui.blank_line()
                continue

            if action == "edit":
                mod_choice = self.ui.ask_select(
                    "Which module would you like to edit?",
                    choices=[questionary.Choice(mod.title, value=mod) for mod in self.modules]
                    + [questionary.Choice("Return to review", value=None)],
                )
                if mod_choice is not None:
                    mod_choice.configure(config, self.ui, self.system_info)
                    self.ui.blank_line()
                continue

            if action == "apply":
                if not self.ui.ask_confirm(
                    "Confirm: apply this configuration to the local server now?",
                    default=False,
                ):
                    self.ui.info("Execution not confirmed; returning to review.")
                    self.ui.blank_line()
                    continue
                return WizardResult(config=config, action="apply", saved_path=saved_path)

            if action == "check":
                return WizardResult(config=config, action="check", saved_path=saved_path)

            return WizardResult(config=config, action="exit", saved_path=saved_path)

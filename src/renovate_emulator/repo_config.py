"""Resolve the raw config of a repository into the options that the emulator models.

Option types are checked first, and a wrong type is an error. Presets are expanded in ``extends``
order, and the file's own options are applied on top of them. Options that are not emulated are
reported as warnings and ignored.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from renovate_emulator.config import ConfigError
from renovate_emulator.global_options import GLOBAL_ONLY_OPTIONS, global_only_warning
from renovate_emulator.matching import (
    match_exact_list,
    match_ignore_path,
    match_regex_or_glob_list,
)
from renovate_emulator.presets import lookup
from renovate_emulator.renovate_version import (
    DEFAULT_RENOVATE_VERSION,
    RenovateVersion,
    check_supported,
)

DEFAULT_IGNORE_PATHS: Final[tuple[str, ...]] = ("**/node_modules/**", "**/bower_components/**")

# Renovate 38.0.0 changed the three matchers below from exact lists to regex-or-glob lists.
_REGEX_AND_GLOB_SINCE: Final = RenovateVersion(38, 0, 0)

_MODELLED_OPTIONS: Final = frozenset({"enabled", "ignoreDeps", "ignorePaths", "packageRules"})
_IGNORED_OPTIONS: Final = frozenset({"$schema", "description"})
_MERGEABLE: Final = frozenset({"ignoreDeps", "packageRules"})
_MATCHERS: Final = ("matchPackageNames", "matchManagers", "matchUpdateTypes")
_RULE_ACTIONS: Final = frozenset({"enabled", "groupName"})


@dataclass(frozen=True)
class PackageRule:
    source: str
    match_package_names: tuple[str, ...] | None = None
    match_managers: tuple[str, ...] | None = None
    match_update_types: tuple[str, ...] | None = None
    enabled: bool | None = None
    group_name: str | None = None

    def to_json(self) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "matchPackageNames": self.match_package_names,
            "matchManagers": self.match_managers,
            "matchUpdateTypes": self.match_update_types,
            "enabled": self.enabled,
            "groupName": self.group_name,
        }
        result: dict[str, Any] = {"source": self.source}
        for key, value in fields.items():
            if value is not None:
                result[key] = list(value) if isinstance(value, tuple) else value
        return result


@dataclass(frozen=True)
class RuleOutcome:
    enabled: bool
    group_name: str | None
    matched: tuple[str, ...]


@dataclass(frozen=True)
class RepoConfig:
    renovate_version: RenovateVersion
    enabled: bool = True
    ignore_deps: tuple[str, ...] = ()
    ignore_paths: tuple[str, ...] = DEFAULT_IGNORE_PATHS
    separate_major_minor: bool = True
    package_rules: tuple[PackageRule, ...] = ()
    presets: tuple[str, ...] = ()

    def is_dep_ignored(self, name: str) -> bool:
        return name in self.ignore_deps

    def is_path_ignored(self, path: str) -> bool:
        return any(match_ignore_path(path, pattern) for pattern in self.ignore_paths)

    def apply_package_rules(
        self, *, package_name: str, manager: str, update_type: str | None = None
    ) -> RuleOutcome:
        """Apply the packageRules to one dependency. Later matching rules override earlier ones.

        A rule that matches on matchUpdateTypes never matches when ``update_type`` is None.
        """
        matches = (
            match_regex_or_glob_list
            if self.renovate_version >= _REGEX_AND_GLOB_SINCE
            else match_exact_list
        )
        enabled = True
        group_name = None
        matched: list[str] = []
        for rule in self.package_rules:
            if rule.match_package_names is not None and not matches(
                package_name, rule.match_package_names
            ):
                continue
            if rule.match_managers is not None and not matches(manager, rule.match_managers):
                continue
            if rule.match_update_types is not None and (
                update_type is None or not matches(update_type, rule.match_update_types)
            ):
                continue
            matched.append(rule.source)
            if rule.enabled is not None:
                enabled = rule.enabled
            if rule.group_name is not None:
                group_name = rule.group_name
        return RuleOutcome(enabled=enabled, group_name=group_name, matched=tuple(matched))

    def to_json(self) -> dict[str, Any]:
        return {
            "renovateVersion": str(self.renovate_version),
            "enabled": self.enabled,
            "presets": list(self.presets),
            "ignoreDeps": list(self.ignore_deps),
            "ignorePaths": list(self.ignore_paths),
            "separateMajorMinor": self.separate_major_minor,
            "packageRules": [rule.to_json() for rule in self.package_rules],
        }


@dataclass
class _Expansion:
    version: RenovateVersion
    presets: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def resolve_config(
    raw: dict[str, Any], renovate_version: RenovateVersion = DEFAULT_RENOVATE_VERSION
) -> tuple[RepoConfig, tuple[str, ...]]:
    """Resolve a raw config for ``renovate_version``, returning the config and its warnings."""
    _validate(raw)
    state = _Expansion(renovate_version)
    state.warnings.extend(check_supported(renovate_version))

    values = _merge(_expand_extends(_as_list(raw.get("extends", [])), state), _own_options(raw))

    for key in raw:
        if key in _MODELLED_OPTIONS | _IGNORED_OPTIONS or key == "extends":
            continue
        # Only top-level keys are checked. Renovate's isFalseGlobal and inherit-config rules are not
        # modelled.
        if key in GLOBAL_ONLY_OPTIONS:
            state.warnings.append(global_only_warning(key))
        else:
            state.warnings.append(f'Option "{key}" is not emulated and was ignored')

    # The source index counts the merged packageRules list. It equals the index in the user's file
    # only while no built-in preset contributes rules. Renovate also rejects a rule that has
    # matchers but no action such as enabled or groupName, and this emulator does not.
    rules = []
    for index, rule in enumerate(values.get("packageRules", [])):
        parsed = _parse_rule(rule, f"packageRules[{index}]", state.warnings)
        if parsed is not None:
            rules.append(parsed)

    repo_config = RepoConfig(
        renovate_version=renovate_version,
        enabled=values.get("enabled", True),
        ignore_deps=tuple(values.get("ignoreDeps", ())),
        ignore_paths=tuple(values.get("ignorePaths", DEFAULT_IGNORE_PATHS)),
        package_rules=tuple(rules),
        presets=tuple(state.presets),
    )
    return repo_config, tuple(dict.fromkeys(state.warnings))


def _expand_extends(names: Sequence[str], state: _Expansion) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for name in names:
        values = _merge(values, _expand_preset(name, state))
    return values


def _expand_preset(name: str, state: _Expansion) -> dict[str, Any]:
    preset, warnings = lookup(name, state.version)
    state.warnings.extend(warnings)
    if preset is None or preset.name in state.presets:
        return {}
    state.presets.append(preset.name)
    values = _expand_extends(preset.extends, state)
    if preset.ignore_paths is not None:
        values = _merge(values, {"ignorePaths": list(preset.ignore_paths)})
    if preset.partial_note is not None:
        state.warnings.append(preset.partial_note)
    return values


def _own_options(raw: dict[str, Any]) -> dict[str, Any]:
    return {key: raw[key] for key in _MODELLED_OPTIONS if key in raw}


def _merge(parent: dict[str, Any], child: dict[str, Any]) -> dict[str, Any]:
    """Combine option values. Mergeable options are concatenated with the parent first."""
    merged = dict(parent)
    for key, value in child.items():
        if key in _MERGEABLE and key in merged:
            merged[key] = [*merged[key], *value]
        else:
            merged[key] = value
    return merged


def _parse_rule(rule: dict[str, Any], source: str, warnings: list[str]) -> PackageRule | None:
    unsupported = [key for key in rule if _is_selector(key) and key not in _MATCHERS]
    if unsupported:
        warnings.append(
            f"{source} uses {', '.join(unsupported)}, which is not emulated; the rule was skipped"
        )
        return None
    for key in rule:
        if not _is_selector(key) and key not in _RULE_ACTIONS:
            warnings.append(f"{source}.{key} is not emulated and was ignored")
    return PackageRule(
        source=source,
        match_package_names=_as_tuple(rule.get("matchPackageNames")),
        match_managers=_as_tuple(rule.get("matchManagers")),
        match_update_types=_as_tuple(rule.get("matchUpdateTypes")),
        enabled=rule.get("enabled"),
        group_name=rule.get("groupName"),
    )


def _is_selector(key: str) -> bool:
    return key.startswith(("match", "exclude"))


def _as_list(value: Any) -> list[str]:
    return [value] if isinstance(value, str) else list(value)


def _as_tuple(value: Any) -> tuple[str, ...] | None:
    if value is None:
        return None
    return (value,) if isinstance(value, str) else tuple(value)


def _validate(raw: dict[str, Any]) -> None:
    if "enabled" in raw:
        _expect_bool(raw["enabled"], "enabled")
    if "extends" in raw:
        _expect_string_or_list(raw["extends"], "extends")
    for key in ("ignoreDeps", "ignorePaths"):
        if key in raw:
            _expect_string_list(raw[key], key)
    if "packageRules" in raw:
        _validate_rules(raw["packageRules"])


def _validate_rules(rules: Any) -> None:
    if not isinstance(rules, list):
        raise ConfigError(f"packageRules must be a list of objects, got {_describe(rules)}")
    for index, rule in enumerate(rules):
        path = f"packageRules[{index}]"
        if not isinstance(rule, dict):
            raise ConfigError(f"{path} must be an object, got {_describe(rule)}")
        selectors = [key for key in rule if _is_selector(key)]
        if not selectors:
            raise ConfigError(f"{path} needs at least one match or exclude option")
        # Only the modelled matchers are type-checked. Other selectors can be of any type in
        # Renovate, such as matchIsBreaking, and the rule is skipped with a warning later.
        for key in selectors:
            if key in _MATCHERS:
                _expect_string_or_list(rule[key], f"{path}.{key}")
        if "enabled" in rule:
            _expect_bool(rule["enabled"], f"{path}.enabled")
        if "groupName" in rule:
            _expect_string(rule["groupName"], f"{path}.groupName")


def _expect_bool(value: Any, path: str) -> None:
    if not isinstance(value, bool):
        raise ConfigError(f"{path} must be a boolean, got {_describe(value)}")


def _expect_string(value: Any, path: str) -> None:
    if not isinstance(value, str):
        raise ConfigError(f"{path} must be a string, got {_describe(value)}")


def _expect_string_list(value: Any, path: str) -> None:
    if not _is_string_list(value):
        raise ConfigError(f"{path} must be a list of strings, got {_describe(value)}")


def _expect_string_or_list(value: Any, path: str) -> None:
    if not isinstance(value, str) and not _is_string_list(value):
        raise ConfigError(f"{path} must be a string or a list of strings, got {_describe(value)}")


def _is_string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _describe(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, str):
        return f"string {json.dumps(value)}"
    if isinstance(value, bool | int | float):
        return f"{'boolean' if isinstance(value, bool) else 'number'} {json.dumps(value)}"
    return "array" if isinstance(value, list) else "object"

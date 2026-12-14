import pytest

from renovate_emulator.config import ConfigError
from renovate_emulator.renovate_version import RenovateVersion
from renovate_emulator.repo_config import PackageRule, RepoConfig, _merge, resolve_config

DEFAULT = RenovateVersion.parse("45.35.2")
BEFORE_MISE = RenovateVersion.parse("44.253.2")
BEFORE_GLOB_MATCHING = RenovateVersion.parse("37.0.0")
GLOB_MATCHING = RenovateVersion.parse("38.0.0")
V35 = RenovateVersion.parse("35.0.0")

LITERAL_DEFAULT_IGNORE_PATHS = ["**/node_modules/**", "**/bower_components/**"]
IGNORE_MODULES_AND_TESTS_BEFORE_MISE = [
    "**/node_modules/**",
    "**/bower_components/**",
    "**/vendor/**",
    "**/examples/**",
    "**/__tests__/**",
    "**/test/**",
    "**/tests/**",
    "**/__fixtures__/**",
]
IGNORE_MODULES_AND_TESTS = [
    *IGNORE_MODULES_AND_TESTS_BEFORE_MISE,
    "**/.mise/locks/**",
    "**/.config/mise/locks/**",
]


def test_defaults_for_empty_config():
    config, warnings = resolve_config({})

    assert config.enabled is True
    assert list(config.ignore_paths) == LITERAL_DEFAULT_IGNORE_PATHS
    assert config.ignore_deps == ()
    assert config.separate_major_minor is True
    assert config.package_rules == ()
    assert config.presets == ()
    assert config.renovate_version == DEFAULT
    assert warnings == ()


def test_default_version_is_latest_verified():
    config, _ = resolve_config({})

    assert str(config.renovate_version) == "45.35.2"


def test_config_recommended_adds_ignore_modules_and_tests_paths():
    config, warnings = resolve_config({"extends": ["config:recommended"]}, DEFAULT)

    assert list(config.ignore_paths) == IGNORE_MODULES_AND_TESTS
    assert config.presets == ("config:recommended", ":ignoreModulesAndTests")
    assert any("config:recommended is only partly emulated" in w for w in warnings)


def test_config_recommended_uses_paths_before_mise_locks_in_older_renovate():
    config, _ = resolve_config({"extends": ["config:recommended"]}, BEFORE_MISE)

    assert list(config.ignore_paths) == IGNORE_MODULES_AND_TESTS_BEFORE_MISE
    assert len(config.ignore_paths) == 8


def test_config_base_at_current_version_is_migrated_with_warning():
    config, warnings = resolve_config({"extends": ["config:base"]}, DEFAULT)

    assert config.presets == ("config:recommended", ":ignoreModulesAndTests")
    assert list(config.ignore_paths) == IGNORE_MODULES_AND_TESTS
    assert any('"config:base" was renamed to "config:recommended"' in w for w in warnings)


def test_config_base_at_35_has_no_migration_warning():
    config, warnings = resolve_config({"extends": ["config:base"]}, V35)

    assert config.presets == ("config:base", ":ignoreModulesAndTests")
    assert list(config.ignore_paths) == IGNORE_MODULES_AND_TESTS_BEFORE_MISE
    assert not any("renamed" in w for w in warnings)
    assert any("config:base is only partly emulated" in w for w in warnings)


def test_config_recommended_is_unknown_at_35_and_is_skipped():
    config, warnings = resolve_config({"extends": ["config:recommended"]}, V35)

    assert config.presets == ()
    assert list(config.ignore_paths) == LITERAL_DEFAULT_IGNORE_PATHS
    assert any(
        'preset "config:recommended" is not emulated for Renovate 35.0.0' in w for w in warnings
    )


@pytest.mark.parametrize("name", ["github>org/repo", "github>org/repo//presets/x", ":label(x)"])
def test_remote_and_parameterised_presets_warn_and_are_skipped(name: str):
    config, warnings = resolve_config({"extends": [name]}, DEFAULT)

    assert config.presets == ()
    assert any(f'preset "{name}"' in w and "skipped" in w for w in warnings)


def test_string_extends_is_accepted():
    config, _ = resolve_config({"extends": ":ignoreModulesAndTests"}, DEFAULT)

    assert config.presets == (":ignoreModulesAndTests",)


def test_repeated_preset_is_applied_once():
    config, _ = resolve_config(
        {"extends": ["config:recommended", ":ignoreModulesAndTests"]}, DEFAULT
    )

    assert config.presets == ("config:recommended", ":ignoreModulesAndTests")
    assert list(config.ignore_paths) == IGNORE_MODULES_AND_TESTS


def test_user_ignore_paths_replace_preset_value():
    config, _ = resolve_config(
        {"extends": ["config:recommended"], "ignorePaths": ["docs/**"]}, DEFAULT
    )

    assert config.ignore_paths == ("docs/**",)


def test_user_ignore_deps_are_applied_when_no_preset_sets_them():
    config, _ = resolve_config({"ignoreDeps": ["foo"]}, DEFAULT)

    assert config.ignore_deps == ("foo",)


def test_merge_concatenates_mergeable_ignore_deps_parent_first():
    assert _merge({"ignoreDeps": ["a"]}, {"ignoreDeps": ["b"]}) == {"ignoreDeps": ["a", "b"]}


def test_merge_concatenates_package_rules_parent_first():
    parent = {"packageRules": [{"matchManagers": ["npm"], "source": "parent"}]}
    child = {"packageRules": [{"matchManagers": ["pip"], "source": "child"}]}

    merged = _merge(parent, child)

    assert [rule["source"] for rule in merged["packageRules"]] == ["parent", "child"]


def test_merge_replaces_non_mergeable_ignore_paths():
    assert _merge({"ignorePaths": ["a/**"]}, {"ignorePaths": ["b/**"]}) == {"ignorePaths": ["b/**"]}


def test_user_package_rules_are_named_by_index():
    config, _ = resolve_config(
        {
            "packageRules": [
                {"matchPackageNames": ["a"], "enabled": False},
            ]
        },
        DEFAULT,
    )

    assert [rule.source for rule in config.package_rules] == ["packageRules[0]"]


def test_is_dep_ignored_is_exact():
    config, _ = resolve_config({"ignoreDeps": ["left-pad"]}, DEFAULT)

    assert config.is_dep_ignored("left-pad")
    assert not config.is_dep_ignored("Left-Pad")
    assert not config.is_dep_ignored("left")


def test_is_path_ignored_uses_default_and_preset_paths():
    config, _ = resolve_config({"extends": ["config:recommended"]}, DEFAULT)

    assert config.is_path_ignored("tests/requirements.txt")
    assert config.is_path_ignored("node_modules/x/index.js")
    assert not config.is_path_ignored("src/app.py")


def test_is_path_ignored_with_defaults_only():
    config, _ = resolve_config({}, DEFAULT)

    assert config.is_path_ignored("node_modules/x/index.js")
    assert not config.is_path_ignored("tests/requirements.txt")


def _rules(*rules: dict) -> dict:
    return {"packageRules": list(rules)}


def test_rule_matchers_are_anded():
    config, _ = resolve_config(
        _rules({"matchPackageNames": ["left-pad"], "matchManagers": ["npm"], "enabled": False}),
        DEFAULT,
    )

    assert config.apply_package_rules(package_name="left-pad", manager="npm").enabled is False
    assert config.apply_package_rules(package_name="left-pad", manager="pip").enabled is True
    assert config.apply_package_rules(package_name="other", manager="npm").enabled is True


def test_match_update_types_never_matches_without_update_type():
    config, _ = resolve_config(_rules({"matchUpdateTypes": ["major"], "enabled": False}), DEFAULT)

    outcome = config.apply_package_rules(package_name="x", manager="npm")

    assert outcome.enabled is True
    assert outcome.matched == ()
    assert (
        config.apply_package_rules(package_name="x", manager="npm", update_type="major").enabled
        is False
    )


def test_negated_package_name_matcher():
    config, _ = resolve_config(
        _rules({"matchPackageNames": ["!/^react/"], "enabled": False}), DEFAULT
    )

    assert config.apply_package_rules(package_name="vue", manager="npm").enabled is False
    assert config.apply_package_rules(package_name="react-dom", manager="npm").enabled is True


def test_glob_matches_at_38_but_not_at_37():
    raw = _rules({"matchPackageNames": ["@scope/*"], "groupName": "scope"})

    old, _ = resolve_config(raw, BEFORE_GLOB_MATCHING)
    new, _ = resolve_config(raw, GLOB_MATCHING)

    assert old.apply_package_rules(package_name="@scope/foo", manager="npm").group_name is None
    assert new.apply_package_rules(package_name="@scope/foo", manager="npm").group_name == "scope"


def test_case_insensitive_name_matches_at_38_but_not_at_37():
    raw = _rules({"matchPackageNames": ["left-pad"], "enabled": False})

    old, _ = resolve_config(raw, BEFORE_GLOB_MATCHING)
    new, _ = resolve_config(raw, GLOB_MATCHING)

    assert old.apply_package_rules(package_name="Left-Pad", manager="npm").enabled is True
    assert new.apply_package_rules(package_name="Left-Pad", manager="npm").enabled is False


def test_later_rule_re_enables_and_later_group_name_wins():
    config, _ = resolve_config(
        _rules(
            {"matchManagers": ["npm"], "enabled": False, "groupName": "first"},
            {"matchPackageNames": ["left-pad"], "enabled": True, "groupName": "second"},
        ),
        DEFAULT,
    )

    outcome = config.apply_package_rules(package_name="left-pad", manager="npm")

    assert outcome.enabled is True
    assert outcome.group_name == "second"
    assert outcome.matched == ("packageRules[0]", "packageRules[1]")


def test_no_matching_rule_leaves_defaults():
    config, _ = resolve_config(_rules({"matchManagers": ["pip"], "enabled": False}), DEFAULT)

    outcome = config.apply_package_rules(package_name="x", manager="npm")

    assert outcome.enabled is True
    assert outcome.group_name is None
    assert outcome.matched == ()


def test_rule_with_unsupported_matcher_is_skipped_with_warning():
    config, warnings = resolve_config(
        _rules({"matchDepTypes": ["devDependencies"], "enabled": False}), DEFAULT
    )

    assert config.package_rules == ()
    assert any("packageRules[0] uses matchDepTypes" in w and "skipped" in w for w in warnings)


def test_rule_with_unsupported_exclude_matcher_is_skipped():
    config, warnings = resolve_config(
        _rules({"matchManagers": ["npm"], "excludePackageNames": ["x"], "enabled": False}),
        DEFAULT,
    )

    assert config.package_rules == ()
    assert any("excludePackageNames" in w for w in warnings)


def test_rule_with_non_string_unsupported_selector_is_skipped_not_rejected():
    config, warnings = resolve_config(
        _rules({"matchPackageNames": ["a"], "matchIsBreaking": True, "enabled": False}), DEFAULT
    )

    assert config.package_rules == ()
    assert any("packageRules[0] uses matchIsBreaking" in w and "skipped" in w for w in warnings)


def test_rule_with_unsupported_action_keeps_supported_parts():
    config, warnings = resolve_config(
        _rules({"matchManagers": ["npm"], "automerge": True, "enabled": False}), DEFAULT
    )

    assert config.package_rules == (
        PackageRule(source="packageRules[0]", match_managers=("npm",), enabled=False),
    )
    assert any("packageRules[0].automerge is not emulated" in w for w in warnings)


def test_top_level_unknown_option_warns_but_schema_and_description_do_not():
    _, warnings = resolve_config({"$schema": "x", "description": "d", "automerge": True}, DEFAULT)

    assert warnings == ('Option "automerge" is not emulated and was ignored',)


def test_separate_major_minor_false_is_not_emulated():
    config, warnings = resolve_config({"separateMajorMinor": False}, DEFAULT)

    assert config.separate_major_minor is True
    assert warnings == ('Option "separateMajorMinor" is not emulated and was ignored',)


def test_to_json_has_camel_case_keys():
    config, _ = resolve_config(
        {"extends": ["config:recommended"], "ignoreDeps": ["foo"], "enabled": False}, DEFAULT
    )

    assert config.to_json() == {
        "renovateVersion": "45.35.2",
        "enabled": False,
        "presets": ["config:recommended", ":ignoreModulesAndTests"],
        "ignoreDeps": ["foo"],
        "ignorePaths": IGNORE_MODULES_AND_TESTS,
        "separateMajorMinor": True,
        "packageRules": [],
    }


def test_repo_config_dataclass_defaults():
    config = RepoConfig(renovate_version=DEFAULT)

    assert config.ignore_paths == ("**/node_modules/**", "**/bower_components/**")
    assert config.package_rules == ()


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ({"ignoreDeps": "foo"}, r"ignoreDeps must be a list of strings, got string \"foo\""),
        ({"ignorePaths": [1]}, r"ignorePaths must be a list of strings, got array"),
        ({"enabled": "yes"}, r"enabled must be a boolean, got string \"yes\""),
        ({"extends": 3}, r"extends must be a string or a list of strings, got number 3"),
        ({"packageRules": {}}, r"packageRules must be a list of objects, got object"),
        (
            {"packageRules": [{"matchManagers": 1, "enabled": False}]},
            r"packageRules\[0\]\.matchManagers must be a string or a list of strings",
        ),
        (
            {"packageRules": [{"enabled": False}]},
            r"packageRules\[0\] needs at least one match or exclude option",
        ),
        ({"packageRules": ["x"]}, r"packageRules\[0\] must be an object, got string \"x\""),
        (
            {"packageRules": [{"matchManagers": ["npm"], "enabled": "no"}]},
            r"packageRules\[0\]\.enabled must be a boolean",
        ),
        (
            {"packageRules": [{"matchManagers": ["npm"], "groupName": 1}]},
            r"packageRules\[0\]\.groupName must be a string",
        ),
    ],
)
def test_invalid_option_type_raises(raw: dict, message: str):
    with pytest.raises(ConfigError, match=message):
        resolve_config(raw, DEFAULT)


def test_unsupported_version_raises():
    with pytest.raises(ConfigError, match=r"34\.0\.0 is not supported"):
        resolve_config({}, RenovateVersion.parse("34.0.0"))


def test_newer_than_verified_version_warns():
    _, warnings = resolve_config({}, RenovateVersion.parse("46.0.0"))

    assert len(warnings) == 1
    assert "46.0.0 is newer than the latest version checked (45.35.2)" in warnings[0]


@pytest.mark.parametrize("key", ["onboarding", "token"])
def test_global_only_option_gets_renovate_warning(key: str):
    _, warnings = resolve_config({key: "x" if key == "token" else False}, DEFAULT)

    assert warnings == (
        f'The "{key}" option is a global option reserved only for Renovate\'s global '
        "configuration and cannot be configured within a repository's config file.",
    )


def test_non_global_unknown_option_still_gets_not_emulated_warning():
    _, warnings = resolve_config({"automerge": True}, DEFAULT)

    assert warnings == ('Option "automerge" is not emulated and was ignored',)

import pytest

from renovate_emulator.matching import (
    is_regex_pattern,
    match_exact_list,
    match_ignore_path,
    match_regex_or_glob,
    match_regex_or_glob_list,
)


@pytest.mark.parametrize(
    ("value", "patterns", "expected"),
    [
        ("left-pad", ["left-pad"], True),
        ("Left-Pad", ["left-pad"], True),
        ("left", ["left-pad"], False),
        ("left-pad", [], False),
        ("left-pad", ["*"], True),
        ("anything", ["*"], True),
    ],
)
def test_exact_names_are_case_insensitive(value: str, patterns: list[str], expected: bool):
    assert match_regex_or_glob_list(value, patterns) is expected


def test_scoped_glob_matches_one_segment():
    assert match_regex_or_glob_list("@scope/foo", ["@scope/*"])
    assert not match_regex_or_glob_list("@scope/foo/bar", ["@scope/*"])
    assert not match_regex_or_glob_list("@other/foo", ["@scope/*"])


def test_single_star_does_not_cross_slash():
    assert not match_regex_or_glob("@scope/foo", "*foo")
    assert match_regex_or_glob("@scope/foo", "*/foo")


def test_double_star_crosses_slash():
    assert match_regex_or_glob("@scope/foo/bar", "@scope/**")


def test_regex_pattern_matches_with_search():
    assert match_regex_or_glob("django-rest", "/^django/")
    assert not match_regex_or_glob("flask-django", "/^django/")


def test_regex_case_insensitive_flag():
    assert match_regex_or_glob("django", "/DJANGO/i")
    assert not match_regex_or_glob("django", "/DJANGO/")


def test_negated_regex_pattern():
    assert not match_regex_or_glob("django-rest", "!/^django/")
    assert match_regex_or_glob("flask", "!/^django/")


def test_negated_glob_pattern():
    assert not match_regex_or_glob("react-dom", "!react*")
    assert match_regex_or_glob("vue", "!react*")


def test_mixed_list_needs_a_positive_match_and_all_negations_to_hold():
    patterns = ["/^react/", "!react-native"]

    assert match_regex_or_glob_list("react-dom", patterns)
    assert not match_regex_or_glob_list("react-native", patterns)
    assert not match_regex_or_glob_list("vue", patterns)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("@scope/foo", True), ("foo", False)],
)
def test_negated_star_matches_like_renovate(value: str, expected: bool):
    # Renovate passes "!*" to minimatch, where "*" does not cross "/".
    assert match_regex_or_glob(value, "!*") is expected
    assert match_regex_or_glob_list(value, ["!*"]) is expected


def test_list_of_only_negations_matches_what_is_not_excluded():
    assert match_regex_or_glob_list("vue", ["!react"])
    assert not match_regex_or_glob_list("react", ["!react"])


def test_empty_list_matches_nothing():
    assert not match_regex_or_glob_list("anything", [])


def test_invalid_regex_falls_back_to_glob():
    # "/[/" is not a valid regex; as a glob it is a literal string.
    assert not match_regex_or_glob("abc", "/[/")
    assert match_regex_or_glob("/[/", "/[/")


def test_is_regex_pattern():
    assert is_regex_pattern("/^django/")
    assert is_regex_pattern("/DJANGO/i")
    assert is_regex_pattern("!/^django/")
    assert not is_regex_pattern("django")
    assert not is_regex_pattern("!django")


def test_exact_list_is_case_sensitive_and_literal():
    assert match_exact_list("left-pad", ["left-pad"])
    assert not match_exact_list("Left-Pad", ["left-pad"])
    assert not match_exact_list("left-pad", ["/^left/"])
    assert not match_exact_list("left-pad", [])


def test_ignore_path_substring_match():
    assert match_ignore_path("packages/vendor/x.py", "vendor")


def test_ignore_path_double_star_matches_top_level_directory():
    assert match_ignore_path("tests/requirements.txt", "**/tests/**")


def test_ignore_path_double_star_matches_nested_directory():
    assert match_ignore_path("src/tests/unit/test_a.py", "**/tests/**")


def test_ignore_path_is_case_sensitive():
    assert not match_ignore_path("Tests/requirements.txt", "**/tests/**")


def test_ignore_path_does_not_match_a_different_directory():
    assert not match_ignore_path("src/testing/a.py", "**/tests/**")

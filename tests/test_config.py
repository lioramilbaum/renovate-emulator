import itertools
import json
from pathlib import Path

import pytest

from renovate_emulator.config import (
    CONFIG_FILE_NAMES,
    ConfigError,
    find_config_files,
    load_config,
    parse_config_text,
)

# Written out literally on purpose: the tests must fail if a name is removed, misspelled or
# reordered in the source, so they must not be derived from CONFIG_FILE_NAMES itself.
EXPECTED_CONFIG_FILE_NAMES = (
    "renovate.json",
    "renovate.jsonc",
    "renovate.json5",
    ".github/renovate.json",
    ".github/renovate.jsonc",
    ".github/renovate.json5",
    ".gitlab/renovate.json",
    ".gitlab/renovate.jsonc",
    ".gitlab/renovate.json5",
    ".renovaterc",
    ".renovaterc.json",
    ".renovaterc.jsonc",
    ".renovaterc.json5",
    "package.json",
)

SIMPLE_CONFIG = '{"extends": ["config:recommended"]}'
PACKAGE_JSON_CONFIG = '{"name": "x", "renovate": {"extends": ["config:recommended"]}}'


def _content_for(name: str) -> str:
    return PACKAGE_JSON_CONFIG if name == "package.json" else SIMPLE_CONFIG


def _write(repo: Path, name: str, text: str) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_expected_names_match_source():
    assert CONFIG_FILE_NAMES == EXPECTED_CONFIG_FILE_NAMES


@pytest.mark.parametrize("name", EXPECTED_CONFIG_FILE_NAMES)
def test_discovers_each_config_file_name(tmp_path: Path, name: str):
    _write(tmp_path, name, _content_for(name))

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.path == name
    assert loaded.config == {"extends": ["config:recommended"]}


@pytest.mark.parametrize(
    ("earlier", "later"),
    list(itertools.pairwise(EXPECTED_CONFIG_FILE_NAMES)),
)
def test_precedence_follows_renovate_order(tmp_path: Path, earlier: str, later: str):
    _write(tmp_path, earlier, _content_for(earlier))
    _write(tmp_path, later, _content_for(later))

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.path == earlier
    assert any(w.startswith(f"Also found {later};") for w in loaded.warnings)


def test_package_json_without_renovate_key_is_not_a_match(tmp_path: Path):
    _write(tmp_path, "package.json", '{"name": "x"}')

    assert find_config_files(tmp_path) == []
    assert load_config(tmp_path) is None


def test_package_json_config_warns_deprecated(tmp_path: Path):
    _write(tmp_path, "package.json", PACKAGE_JSON_CONFIG)

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.config == {"extends": ["config:recommended"]}
    assert any(w.startswith("Config is read from package.json") for w in loaded.warnings)


def test_package_json_renovate_key_must_be_object(tmp_path: Path):
    _write(tmp_path, "package.json", '{"renovate": ["config:recommended"]}')

    with pytest.raises(ConfigError, match=r'"renovate" key in package\.json'):
        load_config(tmp_path)


def test_unparseable_package_json_is_not_a_match_and_warns(tmp_path: Path):
    _write(tmp_path, "package.json", "{not json")
    _write(tmp_path, "renovate.json", SIMPLE_CONFIG)

    assert find_config_files(tmp_path) == ["renovate.json"]
    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.path == "renovate.json"
    assert any(w.startswith("package.json has no usable Renovate config") for w in loaded.warnings)


@pytest.mark.parametrize("name", ["renovate.json5", "renovate.jsonc"])
def test_json5_and_jsonc_allow_comments_and_trailing_commas(tmp_path: Path, name: str):
    _write(tmp_path, name, '// comment\n{extends: ["config:recommended",],}\n')

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.config == {"extends": ["config:recommended"]}
    assert loaded.warnings == ()


def test_strict_json_file_with_comments_falls_back_with_warning(tmp_path: Path):
    _write(tmp_path, "renovate.json", '// comment\n{"extends": ["config:recommended"]}\n')

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.config == {"extends": ["config:recommended"]}
    assert len(loaded.warnings) == 1
    assert "parsed leniently as JSON5" in loaded.warnings[0]


def test_invalid_config_raises(tmp_path: Path):
    _write(tmp_path, "renovate.json", '{"extends": [}')

    with pytest.raises(ConfigError, match=r"renovate\.json"):
        load_config(tmp_path)


def test_empty_config_raises(tmp_path: Path):
    _write(tmp_path, "renovate.json", "  \n")

    with pytest.raises(ConfigError, match="empty"):
        load_config(tmp_path)


def test_non_object_config_raises(tmp_path: Path):
    _write(tmp_path, "renovate.json", "[]")

    with pytest.raises(ConfigError, match="must be a JSON object"):
        load_config(tmp_path)


def test_missing_repo_dir_raises(tmp_path: Path):
    with pytest.raises(ConfigError, match="is not a directory"):
        load_config(tmp_path / "does-not-exist")


def test_no_config_returns_none(tmp_path: Path):
    assert load_config(tmp_path) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ("// note\n{a: 1,}", {"a": 1}),
    ],
)
def test_parse_config_text_returns_data(text: str, expected: dict[str, int]):
    data, _ = parse_config_text(text, "renovate.json5")

    assert data == expected


def test_parse_config_text_warns_on_lenient_json():
    data, warnings = parse_config_text("// note\n{}", "renovate.json")

    assert data == {}
    assert len(warnings) == 1


DEEP_NESTING = "[" * 100000


@pytest.mark.parametrize("name", ["renovate.json", "renovate.json5"])
def test_deeply_nested_config_raises(tmp_path: Path, name: str):
    _write(tmp_path, name, DEEP_NESTING)

    with pytest.raises(ConfigError, match=rf"{name} is nested too deeply"):
        load_config(tmp_path)


def test_deeply_nested_package_json_is_not_a_match(tmp_path: Path):
    _write(tmp_path, "package.json", DEEP_NESTING)

    assert find_config_files(tmp_path) == []
    assert load_config(tmp_path) is None


def test_utf8_bom_config_loads_without_warnings(tmp_path: Path):
    (tmp_path / "renovate.json").write_bytes(b'\xef\xbb\xbf{"extends": ["config:recommended"]}')

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.config == {"extends": ["config:recommended"]}
    assert loaded.warnings == ()


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("renovate.json5", '{"a": NaN}'),
        ("renovate.json5", '{"a": Infinity}'),
        ("renovate.json5", '{"a": -Infinity}'),
        ("renovate.json", '{"a": NaN}'),
        ("renovate.json", '{"a": 1e400}'),
    ],
)
def test_non_finite_number_raises(tmp_path: Path, name: str, text: str):
    _write(tmp_path, name, text)

    with pytest.raises(
        ConfigError, match=rf"{name} contains a NaN, Infinity or out-of-range number"
    ):
        load_config(tmp_path)


BIG_HEX_INTEGER = "0x" + "f" * 5000  # hex parsing has no digit limit, but the decimal form does


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("renovate.json5", '{"a": ' + BIG_HEX_INTEGER + "}"),
        ("renovate.jsonc", '{"a": ' + BIG_HEX_INTEGER + "}"),
        ("renovate.json5", '{"a": -' + BIG_HEX_INTEGER + "}"),
        ("renovate.json", '// comment\n{"a": ' + BIG_HEX_INTEGER + "}"),
    ],
)
def test_hex_integer_too_large_to_print_raises(tmp_path: Path, name: str, text: str):
    _write(tmp_path, name, text)

    with pytest.raises(ConfigError, match=rf"{name} contains an integer that is too large"):
        load_config(tmp_path)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 0xffffffffffffffffffff}', 0xFFFFFFFFFFFFFFFFFFFF),
        ('{"a": ' + "7" * 100 + "}", int("7" * 100)),
    ],
)
def test_large_integer_that_can_be_printed_loads_and_round_trips(
    tmp_path: Path, text: str, expected: int
):
    _write(tmp_path, "renovate.json5", text)

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.config == {"a": expected}
    assert json.loads(json.dumps(loaded.config, allow_nan=False)) == loaded.config


DEEP_VALID_NESTING = '{"a":' * 900 + "1" + "}" * 900


def test_deeply_nested_valid_config_loads(tmp_path: Path):
    _write(tmp_path, "renovate.json", DEEP_VALID_NESTING)

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.warnings == ()


BIG_INTEGER = "9" * 5000  # CPython refuses int(str) conversion above 4300 digits


@pytest.mark.parametrize(
    "text",
    [
        '{"a": ' + BIG_INTEGER + "}",
        '{"a": ' + BIG_INTEGER + ",}",
        '// comment\n{"a": ' + BIG_INTEGER + "}",
    ],
)
def test_integer_over_digit_limit_raises(tmp_path: Path, text: str):
    _write(tmp_path, "renovate.json", text)

    with pytest.raises(ConfigError, match=r"renovate\.json is not valid JSON"):
        load_config(tmp_path)


def test_integer_over_digit_limit_in_package_json_is_not_a_match(tmp_path: Path):
    _write(tmp_path, "package.json", '{"renovate": {}, "x": ' + BIG_INTEGER + "}")

    assert find_config_files(tmp_path) == []
    assert load_config(tmp_path) is None


def test_integer_over_digit_limit_in_package_json_is_skipped_for_renovate_json(tmp_path: Path):
    _write(tmp_path, "package.json", '{"renovate": {}, "x": ' + BIG_INTEGER + "}")
    _write(tmp_path, "renovate.json", SIMPLE_CONFIG)

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.path == "renovate.json"
    assert any(w.startswith("package.json has no usable Renovate config") for w in loaded.warnings)


def test_directory_named_like_config_is_skipped(tmp_path: Path):
    (tmp_path / "renovate.json").mkdir()

    assert load_config(tmp_path) is None


def test_directory_named_like_config_is_skipped_for_lower_priority_file(tmp_path: Path):
    (tmp_path / "renovate.json").mkdir()
    _write(tmp_path, "renovate.json5", SIMPLE_CONFIG)

    loaded = load_config(tmp_path)

    assert loaded is not None
    assert loaded.path == "renovate.json5"


def test_symlinked_config_loads(tmp_path: Path):
    target = tmp_path / "shared.json"
    target.write_text(SIMPLE_CONFIG, encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    try:
        (repo / "renovate.json").symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not supported on this platform")

    loaded = load_config(repo)

    assert loaded is not None
    assert loaded.path == "renovate.json"
    assert loaded.config == {"extends": ["config:recommended"]}


def test_non_utf8_config_raises(tmp_path: Path):
    (tmp_path / "renovate.json").write_bytes(b"\xff\xfe\x00{")

    with pytest.raises(ConfigError, match=r"could not read renovate\.json"):
        load_config(tmp_path)

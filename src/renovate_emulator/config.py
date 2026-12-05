"""Find, parse and validate the Renovate configuration file of a repository.

Renovate uses the first matching file in CONFIG_FILE_NAMES. package.json matches only if it has
a "renovate" key, and an unparseable package.json is skipped with a warning. Any other matching
file that is invalid is an error, even when a lower-priority file is valid.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import json5

CONFIG_FILE_NAMES: Final[tuple[str, ...]] = (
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

PACKAGE_JSON: Final = "package.json"


class ConfigError(Exception):
    """A Renovate config was found but cannot be used."""


@dataclass(frozen=True)
class LoadedConfig:
    path: str
    config: dict[str, Any]
    warnings: tuple[str, ...]


def parse_config_text(text: str, filename: str) -> tuple[Any, list[str]]:
    """Parse the text of a config file and return the data together with any warnings."""
    data, warnings = _parse_text(text, filename)
    _reject_unserialisable_numbers(data, filename)
    return data, warnings


def _parse_text(text: str, filename: str) -> tuple[Any, list[str]]:
    if not text.strip():
        raise ConfigError(f"{filename} is empty")
    if filename.endswith((".json5", ".jsonc")):
        return _parse_json5(text, filename), []
    try:
        return json.loads(text), []
    except json.JSONDecodeError:
        warning = (
            f"{filename} is not valid JSON; parsed leniently as JSON5 (Renovate deprecates this)"
        )
        return _parse_json5(text, filename), [warning]
    except ValueError as exc:
        raise ConfigError(f"{filename} is not valid JSON: {exc}") from exc
    except RecursionError as exc:
        raise ConfigError(f"{filename} is nested too deeply to parse") from exc


def _parse_json5(text: str, filename: str) -> Any:
    try:
        return json5.loads(text)
    except ValueError as exc:
        raise ConfigError(f"{filename} is not valid JSON or JSON5: {exc}") from exc
    except RecursionError as exc:
        raise ConfigError(f"{filename} is nested too deeply to parse") from exc


def _reject_unserialisable_numbers(data: Any, filename: str) -> None:
    """Reject NaN, Infinity and integers too large to print, which cannot be output as JSON.

    Iterative, so deep nesting is safe. Dict keys are always strings in JSON and JSON5, so only
    the values are checked.
    """
    pending = [data]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, float) and not math.isfinite(item):
            raise ConfigError(
                f"{filename} contains a NaN, Infinity or out-of-range number, "
                "which is not valid in a Renovate config"
            )
        elif isinstance(item, int) and not isinstance(item, bool) and _too_large_to_print(item):
            raise ConfigError(f"{filename} contains an integer that is too large")


def _too_large_to_print(number: int) -> bool:
    """Return True if str() refuses the number, as it does beyond the int digit limit."""
    try:
        str(number)
    except ValueError:
        return True
    return False


def find_config_files(repo: Path) -> list[str]:
    """Return the names of the matching config files in ``repo``, in priority order."""
    matches, _ = _scan(repo)
    return matches


def load_config(repo: Path) -> LoadedConfig | None:
    """Load the Renovate config of ``repo``, or return None if it has none."""
    if not repo.is_dir():
        raise ConfigError(f"{repo} is not a directory")
    matches, scan_warnings = _scan(repo)
    if not matches:
        return None

    name = matches[0]
    data, parse_warnings = parse_config_text(_read_text(repo / name), name)
    warnings = list(parse_warnings)
    what = name
    if name == PACKAGE_JSON:
        data = data["renovate"]
        what = f'the "renovate" key in {name}'
        warnings.append(
            f"Config is read from {name}; Renovate deprecates this, use a dedicated config file"
        )
    if not isinstance(data, dict):
        raise ConfigError(f"{what} must be a JSON object")

    warnings.extend(
        f"Also found {other}; ignored because Renovate uses only the first match"
        for other in matches[1:]
    )
    warnings.extend(scan_warnings)
    return LoadedConfig(path=name, config=data, warnings=tuple(warnings))


def _scan(repo: Path) -> tuple[list[str], list[str]]:
    """Return the matching config file names in priority order, and warnings about ignored files."""
    matches: list[str] = []
    warnings: list[str] = []
    for name in CONFIG_FILE_NAMES:
        if not (repo / name).is_file():
            continue
        if name == PACKAGE_JSON:
            try:
                data, _ = parse_config_text(_read_text(repo / name), name)
            except ConfigError as exc:
                warnings.append(f"{name} has no usable Renovate config and was ignored ({exc})")
                continue
            if not (isinstance(data, dict) and "renovate" in data):
                continue
        matches.append(name)
    return matches, warnings


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"could not read {path.name}: {exc}") from exc

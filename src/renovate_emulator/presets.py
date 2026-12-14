"""Built-in Renovate presets that the emulator knows, with the Renovate versions they apply to.

The version boundaries were checked against the renovatebot/renovate source up to the latest
release verified in renovate_version.LATEST_VERIFIED:

- :ignoreModulesAndTests gained ``**/.mise/locks/**`` and ``**/.config/mise/locks/**`` in 44.253.3.
- config:base was renamed to config:recommended in 36.0.0, and config:base is migrated to it.
- config:recommended does not exist before 36.0.0.

Only :ignoreModulesAndTests is emulated from the presets that config:recommended and config:base
extend. Other presets are not fetched or emulated and are skipped with a warning.

:ignoreModulesAndTests also has a nuget override in Renovate, which is not emulated. It was added in
39.0.0 (absent at 38.0.0, present at 39.0.0 and later, checked through 45.35.2). Its ignorePaths
leave out ``**/__tests__/**``, ``**/test/**`` and ``**/tests/**``, so Renovate still scans nuget
files in test directories. This emulator applies the full list to every manager.
"""

from dataclasses import dataclass
from typing import Final

from renovate_emulator.renovate_version import RenovateVersion

_V35: Final = RenovateVersion(35, 0, 0)
_V36: Final = RenovateVersion(36, 0, 0)
_V44_253_3: Final = RenovateVersion(44, 253, 3)

_IGNORE_PATHS_BEFORE_MISE: Final[tuple[str, ...]] = (
    "**/node_modules/**",
    "**/bower_components/**",
    "**/vendor/**",
    "**/examples/**",
    "**/__tests__/**",
    "**/test/**",
    "**/tests/**",
    "**/__fixtures__/**",
)
_IGNORE_PATHS: Final[tuple[str, ...]] = (
    *_IGNORE_PATHS_BEFORE_MISE,
    "**/.mise/locks/**",
    "**/.config/mise/locks/**",
)

_PARTIAL_NOTE: Final = "{} is only partly emulated: only :ignoreModulesAndTests is applied"


@dataclass(frozen=True)
class Preset:
    name: str
    since: RenovateVersion
    until: RenovateVersion | None
    extends: tuple[str, ...] = ()
    ignore_paths: tuple[str, ...] | None = None
    partial_note: str | None = None

    def applies_to(self, version: RenovateVersion) -> bool:
        return self.since <= version and (self.until is None or version < self.until)


BUILTIN_PRESETS: Final[tuple[Preset, ...]] = (
    Preset(
        ":ignoreModulesAndTests",
        since=_V35,
        until=_V44_253_3,
        ignore_paths=_IGNORE_PATHS_BEFORE_MISE,
    ),
    Preset(":ignoreModulesAndTests", since=_V44_253_3, until=None, ignore_paths=_IGNORE_PATHS),
    Preset(
        "config:base",
        since=_V35,
        until=_V36,
        extends=(":ignoreModulesAndTests",),
        partial_note=_PARTIAL_NOTE.format("config:base"),
    ),
    Preset(
        "config:recommended",
        since=_V36,
        until=None,
        extends=(":ignoreModulesAndTests",),
        partial_note=_PARTIAL_NOTE.format("config:recommended"),
    ),
)

# Old name -> (new name, Renovate version from which the old name is migrated).
ALIASES: Final[dict[str, tuple[str, RenovateVersion]]] = {
    "config:base": ("config:recommended", _V36),
}


def lookup(name: str, version: RenovateVersion) -> tuple[Preset | None, list[str]]:
    """Return the preset that ``name`` refers to in ``version``, or None, with any warnings."""
    warnings: list[str] = []
    alias = ALIASES.get(name)
    if alias is not None and version >= alias[1]:
        target, since = alias
        warnings.append(
            f'"{name}" was renamed to "{target}" in Renovate {since}; treated as "{target}"'
        )
        name = target
    for preset in BUILTIN_PRESETS:
        if preset.name == name and preset.applies_to(version):
            return preset, warnings
    if _is_remote(name):
        warnings.append(f'preset "{name}" is remote or third-party and is not fetched; skipped')
    else:
        warnings.append(f'preset "{name}" is not emulated for Renovate {version}; skipped')
    return None, warnings


def _is_remote(name: str) -> bool:
    return ">" in name or name.startswith(("http://", "https://")) or ":" not in name

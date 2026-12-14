"""Renovate versions that the emulator can model, and the range that has been checked."""

import re
from dataclasses import dataclass
from typing import Final

from renovate_emulator.config import ConfigError

_VERSION: Final = re.compile(r"([0-9]+)(?:\.([0-9]+))?(?:\.([0-9]+))?")


@dataclass(frozen=True, order=True)
class RenovateVersion:
    major: int
    minor: int = 0
    patch: int = 0

    @classmethod
    def parse(cls, text: str) -> "RenovateVersion":
        """Parse ``X``, ``X.Y`` or ``X.Y.Z``; missing parts count as zero."""
        match = _VERSION.fullmatch(text.strip())
        if match is None:
            raise ConfigError(f'invalid Renovate version "{text}", expected a form such as 45.35.2')
        major, minor, patch = (int(part) if part is not None else 0 for part in match.groups())
        return cls(major, minor, patch)

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


MIN_SUPPORTED: Final = RenovateVersion(35, 0, 0)
LATEST_VERIFIED: Final = RenovateVersion(45, 35, 2)
DEFAULT_RENOVATE_VERSION: Final = LATEST_VERIFIED


def check_supported(version: RenovateVersion) -> list[str]:
    """Raise if ``version`` is too old to emulate; warn if it is newer than the verified range."""
    if version < MIN_SUPPORTED:
        raise ConfigError(
            f"Renovate {version} is not supported; the oldest supported version is {MIN_SUPPORTED}"
        )
    if version > LATEST_VERIFIED:
        return [
            f"Renovate {version} is newer than the latest version checked ({LATEST_VERIFIED}); "
            "behaviour may differ"
        ]
    return []

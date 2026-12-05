"""Emulate locally what the Renovate dependency-update bot would do for a repository."""

import importlib.metadata

__version__ = importlib.metadata.version("renovate-emulator")

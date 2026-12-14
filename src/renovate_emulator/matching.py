"""Pattern matching that follows Renovate's lib/util/string-match.ts.

From Renovate 38.0.0, matchPackageNames, matchManagers and matchUpdateTypes accept exact names,
globs, /regex/ patterns and "!" negation (match_regex_or_glob_list). Before 38.0.0 they are exact,
case-sensitive lists (match_exact_list). ignorePaths has its own rule (match_ignore_path).

Regexes use Python's re module rather than RE2 or JavaScript regexes. Globs use Python's
glob.translate, which does not expand {a,b} braces.
"""

import functools
import glob
import re
from collections.abc import Sequence
from typing import Final

_REGEX_BODY: Final = re.compile(r"/(.*)/(i?)", re.DOTALL)


def is_regex_pattern(pattern: str) -> bool:
    """Return True for ``/regex/``, ``/regex/i`` and their ``!`` negated forms."""
    return _REGEX_BODY.fullmatch(pattern.removeprefix("!")) is not None


def match_regex_or_glob(value: str, pattern: str) -> bool:
    """Return whether ``value`` matches one pattern; a leading ``!`` negates the result."""
    # "*" alone matches everything. Renovate does not short-circuit "!*": minimatch negates the
    # glob, so "!*" does not match a value that contains "/".
    if pattern == "*":
        return True
    if pattern.startswith("!"):
        return not _matches(value, pattern[1:])
    return _matches(value, pattern)


def match_regex_or_glob_list(value: str, patterns: Sequence[str]) -> bool:
    """Return whether ``value`` matches a list of patterns, as Renovate 38.0.0 and later do.

    An empty list matches nothing. If there are positive patterns, at least one must match. Every
    ``!`` pattern must hold.
    """
    if not patterns:
        return False
    positive = [pattern for pattern in patterns if not pattern.startswith("!")]
    if positive and not any(match_regex_or_glob(value, pattern) for pattern in positive):
        return False
    return all(
        match_regex_or_glob(value, pattern) for pattern in patterns if pattern.startswith("!")
    )


def match_exact_list(value: str, patterns: Sequence[str]) -> bool:
    """Return whether ``value`` is one of ``patterns``, as Renovate before 38.0.0 did."""
    return value in patterns


def match_ignore_path(path: str, pattern: str) -> bool:
    """Return whether an ignorePaths entry matches ``path``: a substring, or a dot-glob match."""
    return pattern in path or _glob_regex(pattern, nocase=False).match(path) is not None


def _matches(value: str, pattern: str) -> bool:
    body = _REGEX_BODY.fullmatch(pattern)
    if body is not None:
        try:
            flags = re.IGNORECASE if body.group(2) else 0
            return re.search(body.group(1), value, flags) is not None
        except re.error:
            pass  # An invalid regex is matched as a glob, as Renovate does.
    return _glob_regex(pattern, nocase=True).match(value) is not None


@functools.cache
def _glob_regex(pattern: str, *, nocase: bool) -> re.Pattern[str]:
    # Dot files match, as minimatch's dot option does. "*" does not cross "/".
    translated = glob.translate(pattern, recursive=True, include_hidden=True, seps="/")
    return re.compile(translated, re.IGNORECASE if nocase else 0)

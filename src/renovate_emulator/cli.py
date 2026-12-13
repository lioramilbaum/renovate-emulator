"""Command-line interface for renovate-emulator."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from renovate_emulator import __version__
from renovate_emulator.config import ConfigError, load_config
from renovate_emulator.fork_mode import (
    ForkModeResult,
    ForkScenario,
    ScenarioError,
    emulate_fork_mode,
    load_scenario,
    scenario_to_json,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="renovate-emulator",
        description="Emulate locally what Renovate would do for a repository.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    config = subparsers.add_parser("config", help="show the Renovate config of a repository")
    config.add_argument(
        "path", nargs="?", default=".", metavar="PATH", help="repository directory (default: .)"
    )
    config.add_argument("--json", action="store_true", help="print the result as JSON")

    fork_mode = subparsers.add_parser(
        "fork-mode", help="show what Renovate's fork mode would do (GitHub, offline)"
    )
    fork_mode.add_argument(
        "scenario", metavar="SCENARIO", help="JSON or JSON5 file describing the fork state"
    )
    fork_mode.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "fork-mode":
        return _run_fork_mode(args)
    return _run_config(args)


def _run_config(args: argparse.Namespace) -> int:
    try:
        loaded = load_config(Path(args.path))
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if loaded is None:
        print(f"No Renovate config found in {args.path}", file=sys.stderr)
        return 1

    # Serialise everything before printing, so a failure cannot leave partial output on stdout.
    try:
        if args.json:
            result = {
                "path": loaded.path,
                "config": loaded.config,
                "warnings": list(loaded.warnings),
            }
            stdout = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
        else:
            config_json = json.dumps(loaded.config, indent=2, sort_keys=True, allow_nan=False)
            stdout = f"Config file: {loaded.path}\n{config_json}"
    except (ValueError, RecursionError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(stdout)
    if not args.json:
        for warning in loaded.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return 0


def _run_fork_mode(args: argparse.Namespace) -> int:
    try:
        scenario, warnings = load_scenario(Path(args.scenario))
    except ScenarioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = emulate_fork_mode(scenario)
    # Serialise everything before printing, so a failure cannot leave partial output on stdout.
    if args.json:
        report = {
            "path": args.scenario,
            "scenario": scenario_to_json(scenario),
            "result": result.to_json(),
            "warnings": list(warnings),
        }
        stdout = json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
    else:
        stdout = _fork_mode_text(scenario, result)

    # Printing can fail to encode a lone surrogate, which JSON5 escapes can produce. Nothing is
    # written when the encoding fails, so the error case leaves stdout empty.
    try:
        print(stdout)
    except UnicodeEncodeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not args.json:
        for warning in warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return 1 if result.action == "stop" else 0


def _fork_mode_text(scenario: ForkScenario, result: ForkModeResult) -> str:
    lines = [
        f"Repository: {scenario.repository}",
        f"Fork name: {result.fork_name}",
        f"Action: {_action_text(scenario, result)}",
    ]
    if result.action != "stop":
        if result.align_default_branch:
            lines.append(
                f'Default branch: align {result.fork} "{result.fork_default_branch}" '
                f'-> "{scenario.default_branch}"'
            )
        else:
            lines.append("Default branch: no change")
        if result.upstream_remote:
            lines.append("Upstream remote: added (forkCreation is on)")
        else:
            lines.append("Upstream remote: not added (forkCreation is off)")
    lines.append(f"Reason: {result.reason}")
    return "\n".join(lines)


def _action_text(scenario: ForkScenario, result: ForkModeResult) -> str:
    if result.action == "use":
        if result.found_in == "forkOrg":
            found = f'found in forkOrg "{scenario.fork_org}"'
        else:
            found = f'found in the token owner\'s account "{scenario.token_owner}"'
        return f"use existing fork {result.fork} ({found})"
    if result.action == "create":
        if scenario.fork_org is not None:
            target = f'in forkOrg "{scenario.fork_org}"'
        else:
            target = f'in the token owner\'s account "{scenario.token_owner}"'
        return f"create fork {result.fork} {target}, then wait 30 seconds"
    assert result.error is not None
    return f'stop with {result.error.name} ("{result.error.value}")'

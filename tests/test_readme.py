import argparse
import re
from pathlib import Path

from renovate_emulator.cli import build_parser

REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"
SOURCE = REPO / "src" / "renovate_emulator"

# cli.py has no figure box of its own: the command nodes stand for it, and it is named in the table.
NOT_IN_FIGURE = {"cli.py"}
NOT_A_MODULE = {"__init__.py", "__main__.py"}


def _architecture_section() -> str:
    text = README.read_text(encoding="utf-8")
    match = re.search(r"^## Architecture\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE)
    assert match, "README.md has no '## Architecture' section"
    return match.group(1)


def _mermaid_block() -> str:
    match = re.search(r"^```mermaid\n(.*?)^```$", _architecture_section(), re.DOTALL | re.MULTILINE)
    assert match, "the Architecture section has no closed mermaid block"
    return match.group(1)


def _named_modules(text: str) -> set[str]:
    return set(re.findall(r"\b[A-Za-z0-9_]+\.py\b", text))


def _source_modules() -> set[str]:
    paths = list(SOURCE.rglob("*.py"))
    names = [path.name for path in paths]
    assert len(set(names)) == len(names), "two modules under src/renovate_emulator share a name"
    return set(names)


def _subcommands() -> dict[str, argparse.ArgumentParser]:
    parser = build_parser()
    actions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    assert len(actions) == 1
    return actions[0].choices


def test_architecture_has_a_mermaid_figure():
    assert _mermaid_block().startswith("flowchart")


def test_every_module_named_in_architecture_exists():
    named = _named_modules(_architecture_section())

    assert named, "the Architecture section names no modules"
    assert named <= _source_modules(), (
        f"Architecture names unknown modules: {sorted(named - _source_modules())}"
    )


def test_every_module_is_in_architecture():
    in_figure = _named_modules(_mermaid_block())
    in_table = _named_modules(_architecture_section())
    modules = _source_modules() - NOT_A_MODULE

    missing_from_figure = sorted(modules - NOT_IN_FIGURE - in_figure)
    assert not missing_from_figure, f"mermaid figure does not show: {missing_from_figure}"
    assert NOT_IN_FIGURE.issubset(in_table), "the table does not name cli.py"


def test_command_nodes_match_the_cli():
    subcommands = _subcommands()
    block = _mermaid_block()
    nodes = re.findall(r'^\s*c_\w+\(\["([^"]+)"\]\)', block, re.MULTILINE)
    ids = set(re.findall(r"^\s*(c_\w+)", block, re.MULTILINE))
    assert nodes, "the mermaid block has no command nodes"
    assert len(nodes) == len(ids), "a command node has a shape this test does not parse"

    for label in nodes:
        if "(planned)" in label:
            assert label.split()[0] not in subcommands, f"{label!r} is built; drop '(planned)'"
            continue
        words = label.split()
        assert words[0] in subcommands, f"{label!r} is not a subcommand of the CLI"
        options = {
            opt for action in subcommands[words[0]]._actions for opt in action.option_strings
        }
        for flag in (w for w in words[1:] if w.startswith("--")):
            assert flag in options, f"{label!r}: {flag} is not an option of {words[0]}"

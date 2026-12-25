"""Intent: agents get one project memory, AGENTS.md, and everything it tells them to use exists.

Claude Code reads CLAUDE.md and other agents read AGENTS.md, so CLAUDE.md only imports AGENTS.md
and the two cannot drift apart. backpass keeps AGENTS.md under its always-loaded budget; a rule
that names a gone file or make target misleads the next session without anyone noticing.
"""

import re
import sys
import tomllib
from pathlib import Path
from shutil import which

from triage_copilot.case import links

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "AGENTS.md"
CLAUDE = ROOT / "CLAUDE.md"

# backpass's default `budgetTokens`, measured with its harness-neutral estimate of 4 bytes per
# token. Every session pays for the whole file, so detail belongs in docs/ with a pointer here.
BUDGET_TOKENS = 5_000
BYTES_PER_TOKEN = 4

COMMENT = re.compile(r"<!--.*?-->", re.S)
HEADING = re.compile(r"#{1,6}(\s.*)?")


def _imports(memory: Path) -> tuple[list[Path], list[str]]:
    """Files a memory file pulls in the way Claude Code reads it, `@path` relative to the file,
    and the lines left once comments, headings and blank lines are set aside."""
    lines = [
        line.strip() for line in COMMENT.sub("", memory.read_text(encoding="utf-8")).split("\n")
    ]
    body = [line for line in lines if line and not HEADING.fullmatch(line)]
    return [(memory.parent / line[1:]).resolve() for line in body if line.startswith("@")], body


def _project_name() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]


def _make_targets(text: str) -> set[str]:
    return set(re.findall(r"`make ([\w-]+)`", text))


def _makefile_rules() -> set[str]:
    # Read rather than run: `make` is not installed everywhere the suite runs.
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    return {t for line in re.findall(r"^([^\s#:=][^:=]*):(?!=)", text, re.M) for t in line.split()}


def _uv_scripts(text: str) -> set[str]:
    return set(re.findall(r"`uv run ([\w-]+)[^`]*`", text))


def _paths(text: str) -> set[str]:
    """Repository paths inside backticks: words whose first part is a top-level folder or file."""
    tops = {p.name for p in ROOT.iterdir()} - {".git"}
    words = (w for code in re.findall(r"`([^`\n]+)`", text) for w in code.split())
    return {w.rstrip(".,;:") for w in words if w.split("/")[0] in tops and "/" in w}


def test_claude_md_is_only_an_import_of_agents_md():
    imported, body = _imports(CLAUDE)
    assert imported == [AGENTS.resolve()], f"CLAUDE.md imports {imported}, not AGENTS.md"
    assert body == ["@AGENTS.md"], f"CLAUDE.md holds more than the import: {body}"


def test_agents_md_opens_by_naming_the_project():
    first = AGENTS.read_text(encoding="utf-8").split("\n", 1)[0]
    assert first.startswith(f"# {_project_name()} "), f"AGENTS.md opens with {first!r}"


def test_agents_md_fits_the_always_loaded_budget():
    tokens = len(AGENTS.read_bytes()) / BYTES_PER_TOKEN
    assert tokens <= BUDGET_TOKENS, f"AGENTS.md is about {tokens:.0f} tokens, over {BUDGET_TOKENS}"


def test_every_make_target_script_and_path_agents_md_names_exists():
    text = AGENTS.read_text(encoding="utf-8")
    targets, scripts, paths = _make_targets(text), _uv_scripts(text), _paths(text)
    assert targets | scripts | paths, "found nothing to check in AGENTS.md's backticks"
    missing = [f"make {t}" for t in sorted(targets - _makefile_rules())]
    # `uv run` finds the project's own scripts and its tools in the environment running this test.
    missing += [
        f"uv run {s}" for s in sorted(scripts) if not which(s, path=Path(sys.executable).parent)
    ]
    missing += [p for p in sorted(paths) if not (ROOT / p).exists()]
    assert not missing, f"AGENTS.md names what the repository does not have: {missing}"


def test_agents_md_relative_links_resolve():
    assert links.broken(AGENTS) == []

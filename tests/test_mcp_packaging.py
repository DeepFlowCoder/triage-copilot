"""Packaging of the MCP server for Claude Code and Gemini CLI (goal: one-step install, both
manifests valid, the server lists its three tools from a clean checkout)."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {"classify_complaint", "search_cases", "draft_reply"}


def load(rel):
    return json.loads((ROOT / rel).read_text())


def frontmatter(path):
    m = re.match(r"---\n(.*?)\n---\n", path.read_text(), re.S)
    assert m, f"{path} has no frontmatter"
    return dict(line.split(": ", 1) for line in m.group(1).splitlines())


def test_claude_marketplace_lists_a_plugin_whose_source_has_a_manifest():
    market = load(".claude-plugin/marketplace.json")
    assert market["name"] and market["owner"]["name"]
    (entry,) = market["plugins"]
    assert entry["source"] == "./"
    plugin = load(".claude-plugin/plugin.json")
    assert plugin["name"] == entry["name"]
    assert (ROOT / plugin["skills"]).is_dir()


def test_both_installs_start_the_same_server_the_package_exposes():
    scripts = (ROOT / "pyproject.toml").read_text()
    assert 'triage-mcp = "triage_copilot.agent.mcp_server:main"' in scripts
    claude = load(".claude-plugin/plugin.json")["mcpServers"]["triage-copilot"]
    gemini = load("gemini-extension.json")["mcpServers"]["triage-copilot"]
    assert claude["command"] == gemini["command"] == "uv"
    assert claude["args"][-1] == gemini["args"][-1] == "triage-mcp"
    assert "${CLAUDE_PLUGIN_ROOT}" in claude["args"]
    assert "${extensionPath}" in gemini["args"]


def test_gemini_extension_follows_the_documented_shape():
    ext = load("gemini-extension.json")
    assert re.fullmatch(r"[a-z0-9-]+", ext["name"])
    assert ext["version"] and ext["description"]
    assert (ROOT / ext["contextFileName"]).is_file()
    assert "trust" not in ext["mcpServers"]["triage-copilot"]
    assert all({"name", "description", "envVar"} <= s.keys() for s in ext["settings"])
    keys = {s["envVar"] for s in ext["settings"] if s.get("sensitive")}
    assert keys == {"GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"}


def test_the_skill_names_the_three_tools_and_is_found_by_both_clients():
    skill = ROOT / "skills" / "triage-complaint" / "SKILL.md"
    meta = frontmatter(skill)
    assert meta["name"] == skill.parent.name
    body = skill.read_text()
    assert all(tool in body for tool in TOOLS)
    assert "Use when" in meta["description"]


@pytest.mark.skipif(shutil.which("claude") is None, reason="claude CLI not installed")
def test_claude_validates_the_marketplace_and_the_plugin():
    for target in (".", "./.claude-plugin/plugin.json"):
        done = subprocess.run(
            ["claude", "plugin", "validate", target],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize(
    "rel, root_var",
    [
        (".claude-plugin/plugin.json", "${CLAUDE_PLUGIN_ROOT}"),
        ("gemini-extension.json", "${extensionPath}"),
    ],
)
def test_the_manifest_command_starts_a_server_that_lists_the_three_tools(rel, root_var, tmp_path):
    spec = load(rel)["mcpServers"]["triage-copilot"]
    args = [a.replace(root_var, str(ROOT)) for a in spec["args"]]
    env = {
        **os.environ,
        # Reuse the interpreter running the tests so the check needs no network.
        "UV_PROJECT_ENVIRONMENT": sys.prefix,
        "UV_OFFLINE": "1",
        "TRIAGE_MCP_CACHE": str(tmp_path),
    }
    params = StdioServerParameters(command=spec["command"], args=args, env=env)

    async def go():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return (await session.list_tools()).tools

    tools = asyncio.run(asyncio.wait_for(go(), 120))
    assert {t.name for t in tools} == TOOLS
    assert all(t.annotations.read_only_hint for t in tools)

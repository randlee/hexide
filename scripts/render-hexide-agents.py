#!/usr/bin/env python3
"""Render the hexide plugin's agents from their sc-compose templates.

    python3 scripts/render-hexide-agents.py          # rewrite the committed agents
    python3 scripts/render-hexide-agents.py --check  # exit 1 if a committed agent differs

The version is the hexide plugin's version in .claude-plugin/marketplace.json; each agent's template and
output path come from plugins/hexide/agents/registry.yaml.
Needs the sc-compose CLI on PATH.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins/hexide"
SCRIPT = Path(__file__).resolve().relative_to(REPO).as_posix()


def version() -> str:
    """The hexide plugin's version in the marketplace file, the one place it is set."""
    plugins = json.loads((REPO / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))["plugins"]
    return next(p["version"] for p in plugins if p["name"] == PLUGIN.name)


def agents() -> dict:
    """{name: {path, template}} from the registry's agents block."""
    found, current, inside = {}, None, False
    for line in (PLUGIN / "agents/registry.yaml").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith(" "):
            inside, current = line == "agents:", None
        elif inside and (m := re.match(r"^  ([a-z-]+):$", line)):
            current = found.setdefault(m.group(1), {})
        elif current is not None and (m := re.match(r"^    (path|template): (\S+)$", line)):
            current[m.group(1)] = m.group(2)
    return found


def render(name: str) -> str:
    """The agent as committed: the sc-compose render plus a frontmatter line naming its source."""
    agent = agents()[name]
    done = subprocess.run(["sc-compose", "render", "--root", str(PLUGIN), "--file", str(REPO / agent["template"]),
                           "--var", f"version={version()}"], capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"{name}: sc-compose failed\n{done.stderr}")
    front, sep, rest = done.stdout.removeprefix("---\n").partition("\n---\n")
    if not done.stdout.startswith("---\n") or not sep:
        raise RuntimeError(f"{name}: rendered agent has no frontmatter")
    return f"---\n{front}\ngenerated: from {agent['template']} by {SCRIPT}; do not edit\n---\n{rest}"


def main() -> int:
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check:
        print(__doc__, file=sys.stderr)
        return 2
    drifted = []
    for name, agent in agents().items():
        target, text = REPO / agent["path"], render(name)
        if check:
            if not target.is_file() or target.read_text(encoding="utf-8") != text:
                drifted.append(agent["path"])
        else:
            target.write_text(text, encoding="utf-8")
            print(agent["path"])
    for path in drifted:
        print(f"out of date: {path} (run python3 {SCRIPT})", file=sys.stderr)
    return 1 if drifted else 0


if __name__ == "__main__":
    sys.exit(main())

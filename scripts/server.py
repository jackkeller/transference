#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=2"]
# ///
"""MCP server for the pack, over stdio.

Usage: scripts/server.py [pack-dir]   (default: $TRANSFERENCE_HOME, else ~/.transference)

get_profile    returns the included layers as markdown
propose_entry  adds an inferred entry to the review queue; it is never
               served until the owner confirms it by hand
"""

import re
import sys
from datetime import date
from pathlib import Path

from mcp.server.mcpserver import MCPServer

import export
import validate

ROOT = validate.pack_dir(*sys.argv[1:2])
MAX_STATEMENT = 300
# Proposals come from whatever the calling assistant has read, so the queue is capped.
MAX_PENDING = 50

mcp = MCPServer("transference")


def layer_files():
    pack = validate.read_pack(ROOT / "pack.yaml")
    names = pack.get("include", []) + pack.get("exclude", [])
    return pack, {Path(n).stem: ROOT / n for n in names if (ROOT / n).is_file()}


def insert(lines, layer, block):
    """Insert block at the end of the `## layer` section, adding the section if absent."""
    start = next((i for i, l in enumerate(lines)
                  if l.startswith("## ") and l[3:].strip().lower() == layer), None)
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        return lines + ["", f"## {layer}", ""] + block
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return lines[:end] + [""] + block + lines[end:]


@mcp.tool()
def get_profile(scope: str = "all") -> str:
    """Return the owner's profile: who they are, how they want responses shaped, their
    defaults, and mistakes to avoid. Call this once at the start of a session and follow it.
    scope is "all", "personal" or "work"."""
    if scope not in ("all", "personal", "work"):
        return 'Error: scope must be "all", "personal" or "work".'
    return export.render_markdown(*export.load(ROOT, scope))


@mcp.tool()
def propose_entry(statement: str, layer: str, scope: str, origin: str) -> str:
    """Propose one new fact about the owner, learned in this session, for them to review.
    It goes into a review queue and is not part of the profile until they confirm it.
    statement: one sentence, such as "Prefers prose over bullet lists".
    layer: "identity", "style", "leanings" or "corrections".
    scope: "personal" or "work".
    origin: a short lowercase name for the assistant proposing it, such as "claude"."""
    pack, layers = layer_files()
    statement = statement.strip()
    if not statement or "\n" in statement or "\r" in statement:
        return "Error: statement must be a single non-empty line."
    if len(statement) > MAX_STATEMENT:
        return f"Error: statement is over {MAX_STATEMENT} characters."
    if layer not in layers:
        return f"Error: layer must be one of {', '.join(sorted(layers))}."
    if scope not in validate.SCOPES:
        return 'Error: scope must be "personal" or "work".'
    if not validate.ORIGIN.match(origin):
        return "Error: origin must be a short lowercase name."

    queue = ROOT / pack["review_queue"]
    known = [s for path in (*layers.values(), queue) for s in export.read_layer(path, "all")[1]]
    if statement.lower() in (s.lower() for s in known):
        return "Already recorded; nothing added."
    if len(export.read_layer(queue, "all")[1]) >= MAX_PENDING:
        return f"Error: the review queue already holds {MAX_PENDING} entries awaiting review."

    block = [f"- {statement}", f"  scope: {scope}", "  source: inferred",
             f"  origin: {origin}", f"  seen: {date.today():%Y-%m}"]
    before = queue.read_text()
    queue.write_text("\n".join(insert(before.splitlines(), layer, block)) + "\n")
    validate.errors.clear()
    validate.check_entries(queue, "inferred", set(layers))
    if validate.errors:
        queue.write_text(before)
        return "Error: the entry would make the review queue invalid; nothing added."
    return "Added to the review queue. The owner must confirm it before it joins the profile."


if __name__ == "__main__":
    mcp.run()

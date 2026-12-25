"""Render the pack's included layers for a target assistant.

Usage: transference export [pack-dir] [--target agents|cursor|chatgpt]
                         [--scope all|personal|work] [--limit N] [--out FILE]

agents   plain markdown for CLAUDE.md, AGENTS.md or any system prompt
cursor   the same with rule frontmatter, for .cursor/rules/<name>.mdc
chatgpt  the two custom-instruction fields, each cut to --limit characters
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from . import validate

# Which chatgpt field each layer feeds, in priority order within the field.
ABOUT = ("identity",)
RESPOND = ("style", "corrections", "leanings")
CHATGPT_FIELDS = (("What should ChatGPT know about you?", ABOUT),
                  ("How should ChatGPT respond?", RESPOND))
CURSOR_FRONTMATTER = "---\ndescription: Profile of the person you are working with\nalwaysApply: true\n---\n\n"


def check(root):
    """Return the validator's complaints about the pack, or None if it is valid."""
    result = subprocess.run([sys.executable, "-m", "transference.validate", str(root)],
                            capture_output=True, encoding="utf-8",
                            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return result.stderr if result.returncode else None


def read_layer(path, scope):
    """Return (title, statements) for a layer, keeping entries in scope."""
    title, entries = path.stem.capitalize(), []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("- "):
            entries.append([line[2:].strip(), None])
        elif entries and (m := re.match(r"^  scope:\s*(\w+)", line)):
            entries[-1][1] = m[1]
    return title, [s for s, entry_scope in entries if scope in ("all", entry_scope)]


def read_project(path, scope):
    """Return a project file's text, or None if it is out of scope."""
    text = path.read_text(encoding="utf-8").strip()
    m = re.search(r"^scope:\s*(\w+)", text, re.M)
    return text if scope == "all" or (m and m[1] == scope) else None


def load(root, scope):
    pack = validate.read_pack(root / "pack.yaml")
    layers, projects = {}, []
    for name in pack.get("include", []):
        path = root / name
        if path.is_dir():
            for f in sorted(path.glob("*.md")):
                if not f.name.startswith("_") and (text := read_project(f, scope)):
                    projects.append(text)
        elif path.is_file():
            layers[path.stem] = read_layer(path, scope)
    return layers, projects


def render_markdown(layers, projects):
    out = ["# About the person you are working with", "",
           "They wrote this profile themselves. Follow it."]
    for title, statements in layers.values():
        if statements:
            out += ["", f"## {title}", ""] + [f"- {s}" for s in statements]
    for text in projects:
        out += ["", re.sub(r"^# ", "## Project: ", text, count=1)]
    return "\n".join(out) + "\n"


def fit(statements, limit):
    """Return the leading statements that fit in limit characters, and the rest."""
    kept, used = [], 0
    for i, s in enumerate(statements):
        used += len(s) + 3  # "- " and a newline
        if used > limit:
            return kept, statements[i:]
        kept.append(s)
    return kept, []


def chatgpt_fields(layers, limit):
    """Return (heading, kept, dropped) for each custom-instruction field."""
    fields = []
    for heading, names in CHATGPT_FIELDS:
        statements = [s for n in names if n in layers for s in layers[n][1]]
        fields.append((heading, *fit(statements, limit)))
    return fields


def render_chatgpt(layers, limit):
    out = []
    for heading, kept, dropped in chatgpt_fields(layers, limit):
        statements = kept + dropped
        if dropped:
            print(f"{heading} {len(dropped)} of {len(statements)} entries did not fit "
                  f"in {limit} characters; first dropped: {dropped[0]!r}", file=sys.stderr)
        out += [f"=== {heading} ===", ""] + [f"- {s}" for s in kept] + [""]
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pack", nargs="?")
    parser.add_argument("--target", choices=("agents", "cursor", "chatgpt"), default="agents")
    parser.add_argument("--scope", choices=("all", "personal", "work"), default="all")
    parser.add_argument("--limit", type=int, default=1500,
                        help="characters per chatgpt field (default 1500)")
    parser.add_argument("--out", help="write here instead of stdout")
    args = parser.parse_args()

    root = validate.pack_dir(args.pack)
    if problems := check(root):
        print(problems + "pack is not valid; nothing exported", file=sys.stderr)
        return 1

    layers, projects = load(root, args.scope)
    if args.target == "chatgpt":
        text = render_chatgpt(layers, args.limit)
    else:
        text = render_markdown(layers, projects)
        if args.target == "cursor":
            text = CURSOR_FRONTMATTER + text
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

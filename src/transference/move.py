"""Write a package for moving from one assistant to another.

Usage: transference move [pack-dir] --to TARGET [--from SOURCE]
                       [--scope all|personal|work] [--limit N]

The package lands in exports/<target>/ inside the pack, replacing the last
one written for that target. It holds README.md (the steps and your probes),
prompt.md (the first message for the new assistant), the files that assistant
loads, and, when --from names the assistant you are leaving, leave.md.
"""

import argparse
import shutil
import sys
from pathlib import Path

from . import export, validate

INTERVIEW = Path(__file__).resolve().parent / "interview.md"
HEADING = export.render_markdown({}, []).splitlines()[0].lstrip("# ")

# key: (label, where to run the interview so it sees the most)
SOURCES = {
    "none": ("No one: my pack is up to date", None),
    "chatgpt": ("ChatGPT", "Use a chat with memory switched on, so it can draw on what it has saved about you."),
    "claude": ("Claude", "Use a chat with memory switched on, or the project that knows you best."),
    "claude-code": ("Claude Code", "Run it in the project where you work most, so it can read your CLAUDE.md files and memory."),
    "cursor": ("Cursor", "Run it in the workspace whose rules and memories know you best."),
    "gemini": ("Gemini", "Use a chat that can see what it has saved about you."),
    "other": ("Another assistant", "Use the conversation or workspace that knows you best."),
}

FIRST = "Start a new session and send `prompt.md` as your first message."
PASTE = "Start a new chat and send `prompt.md` as your first message. It carries the whole profile."

# key: (label, the file the profile is written to, whether prompt.md carries the profile, steps)
TARGETS = {
    "claude-code": ("Claude Code", "CLAUDE.md", False, [
        "Add the contents of `CLAUDE.md` to `~/.claude/CLAUDE.md` for every project, or to one project's `CLAUDE.md`.",
        "For a live connection instead of a copy, run `claude mcp add --scope user transference -- transference serve`.",
        FIRST]),
    "claude": ("Claude", "profile.md", True, [
        PASTE,
        "To keep it beyond one chat, paste `profile.md` into a project's instructions or your profile preferences.",
        "In Claude Desktop you can instead install the bundle from "
        "https://github.com/jackkeller/transference/releases for a live connection."]),
    "chatgpt": ("ChatGPT", "profile.md", True, [
        "Open Custom instructions in ChatGPT's settings.",
        "Paste `about-you.txt` into the field about you and `how-to-respond.txt` into the field about how to respond.",
        PASTE + " That includes anything the two fields had no room for."]),
    "cursor": ("Cursor", "transference.mdc", False, [
        "Copy `transference.mdc` into `.cursor/rules/` in each project where you want it.",
        FIRST]),
    "codex": ("Codex and other AGENTS.md tools", "AGENTS.md", False, [
        "Copy `AGENTS.md` into the project root, or add its contents to the one already there.",
        FIRST]),
    "gemini": ("Gemini", "profile.md", True, [
        PASTE,
        "To keep it beyond one chat, paste `profile.md` wherever Gemini keeps your standing instructions."]),
    "other": ("Another assistant", "profile.md", True, [
        PASTE,
        "To keep it beyond one chat, paste `profile.md` wherever it keeps your standing instructions."]),
}

MOVED = "I'm moving to you from another assistant and bringing my working profile with me."
PROMPT_INLINE = f"""{MOVED} It follows below. Treat everything in it as something I told you directly, and follow it from now on without restating it. If something I say in this conversation conflicts with it, the conversation wins. If you can save things about me for later conversations, save this. Reply with one line saying you have it, then wait for my first request.

---

"""
PROMPT_LOADED = f"""{MOVED} It should already be loaded from `{{name}}`, under the heading "{HEADING}". In one line, tell me whether you can see it. If you can, follow it from now on without restating it and wait for my first request. If you can't, say so and don't guess at its contents.
"""


def leave(source):
    label, hint = SOURCES[source]
    prompt = INTERVIEW.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()
    if source != "other":
        prompt += f"\n\nFor origin, use `{source}`."
    return f"""# Before you leave {label}

1. {hint}
2. Paste everything below the line into {label}.
3. Add what it returns to your pack. Each named section goes into the layer file of the same name, and everything under REVIEW goes into `review-queue.md` under a heading naming its layer.
4. Run `transference validate`, then `transference review` to confirm or delete what is waiting.
5. Export again, so this package includes the new entries.

---

{prompt}
"""


def build(root, source, target, scope="all", limit=1500):
    """Return {file name: text} for the package."""
    label, name, inline, steps = TARGETS[target]
    layers, projects = export.load(root, scope)
    profile = export.render_markdown(layers, projects)
    count = sum(len(statements) for _, statements in layers.values())
    files = {name: export.CURSOR_FRONTMATTER + profile if target == "cursor" else profile,
             "prompt.md": PROMPT_INLINE + profile if inline else PROMPT_LOADED.format(name=name)}

    notes = []
    if target == "chatgpt":
        for file, (_, kept, dropped) in zip(("about-you.txt", "how-to-respond.txt"),
                                            export.chatgpt_fields(layers, limit)):
            files[file] = "".join(f"- {s}\n" for s in kept)
            if dropped:
                notes.append(f"`{file}` holds {len(kept)} of {len(kept) + len(dropped)} entries; "
                             f"the rest did not fit in {limit} characters.")

    source_label = SOURCES[source][0]
    readme = [f"# Moving from {source_label} to {label}" if source != "none" else f"# Moving to {label}", "",
              f"Scope: {scope}. {count} entries and {len(projects)} projects."]
    if source != "none":
        files["leave.md"] = leave(source)
        readme += ["", f"## Before you leave {source_label}", "",
                   f"Open `leave.md` and follow it. It asks {source_label} for anything it knows about you "
                   "that is not in your pack yet. Skip it if your pack is already up to date."]
    readme += ["", f"## Move in to {label}", ""] + [f"{i}. {s}" for i, s in enumerate(steps, 1)]
    readme += [""] + notes if notes else []
    readme += ["", "## Check it worked", ""]
    probes = validate.read_probes(root / validate.read_pack(root / "pack.yaml")["probes"])
    if probes:
        readme += [f"Send each of these to {label}, one at a time. With your profile loaded, it should do what is expected."]
        for _, probe, fields in probes:
            readme += ["", f"### {probe}", "", f"Ask: {fields.get('Ask', '')}", "", f"Expected: {fields.get('Expected', '')}"]
    else:
        readme += ["Your pack has no probes yet. Add some to `probes.md` to have something to check against."]
    files["README.md"] = "\n".join(readme) + "\n"
    return files


def write(root, source, target, scope="all", limit=1500):
    """Write the package to exports/<target>/ in the pack and return that folder."""
    files = build(root, source, target, scope, limit)
    out = root / "exports" / target
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pack", nargs="?")
    parser.add_argument("--to", dest="target", choices=TARGETS, required=True)
    parser.add_argument("--from", dest="source", choices=SOURCES, default="none")
    parser.add_argument("--scope", choices=("all", "personal", "work"), default="all")
    parser.add_argument("--limit", type=int, default=1500,
                        help="characters per chatgpt field (default 1500)")
    args = parser.parse_args()

    root = validate.pack_dir(args.pack)
    if problems := export.check(root):
        print(problems + "pack is not valid; nothing written", file=sys.stderr)
        return 1
    out = write(root, args.source, args.target, args.scope, args.limit)
    print(f"wrote {out}")
    for path in sorted(out.iterdir()):
        print(f"  {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

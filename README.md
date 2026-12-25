# transference

A portable context pack that lets any AI assistant pick up how you work, without depending on one vendor's memory.

## Install

You need [uv](https://docs.astral.sh/uv/).

```
uv tool install git+https://github.com/jackkeller/transference
```

This puts one command, `transference`, on your path. Run it with no arguments to list its subcommands.

## How it works

Your pack is a folder of plain markdown, one file per layer. It lives outside this repository, in `~/.transference` unless you set `TRANSFERENCE_HOME`, so the tool can be shared without sharing you. Every subcommand also takes a pack directory as its first argument.

Run `transference init` to create an empty pack.

You choose which layers travel with you. Carrying only `style.md` and `corrections.md` gives you a fresh start with your working habits intact. Adding `projects/` brings your history along too.

To fill the pack, run [the interview prompt](src/transference/interview.md) against the assistant that currently knows you best, then review what it returns. Anything it inferred, as opposed to something you said directly, goes into the pack's `review-queue.md` and only moves into a layer once you confirm it. The queue groups entries under a heading naming the layer each would join.

`transference review` opens the pack in the terminal. Its Queue tab confirms, deletes, edits or re-files each waiting entry with one key. Its Layers tab shows every confirmed entry, where you can add your own, edit, delete, re-file, or mark one as still true.

After any edit, run `transference validate` to check every entry against the format below.

To check a new assistant, load the pack and run the asks in the pack's `probes.md`. Each probe says what a stranger would do and what an assistant that knows you should do instead.

`transference probe` runs the probes against Claude with and without the pack and has a second call judge each answer. It needs credentials (`ant auth login`, or set `ANTHROPIC_API_KEY`; ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart), and every run is billed. `transference probe --dry-run` prints the prompts instead, for pasting into any other assistant.

To load the pack into an assistant, run `transference export`. `--target agents` (the default) prints markdown for `CLAUDE.md`, `AGENTS.md` or any system prompt, `--target cursor` adds rule frontmatter, and `--target chatgpt` prints the two custom-instruction fields cut to a character limit. `--scope personal` or `--scope work` leaves the other scope behind.

## Moving to another assistant

`transference move --from chatgpt --to claude` writes everything one move needs into `exports/<target>/` inside your pack, replacing the last package for that target. In `transference review`, press `x` to pick the same three things from lists: who you are leaving, where you are going, and which scope travels.

The package holds:

- `README.md`, with the steps for that assistant and your probes to check it worked
- `prompt.md`, the first message to send the new assistant
- the profile in the form that assistant loads, such as `CLAUDE.md`, `AGENTS.md`, a Cursor rule, or ChatGPT's two custom-instruction fields
- `leave.md`, when you name the assistant you are leaving: the interview prompt to run there first, so nothing it knows stays behind

Sources and targets are ChatGPT, Claude, Claude Code, Cursor, Gemini, Codex and other AGENTS.md tools (target only), and any other assistant.

## Entry format

Every entry is one statement followed by four fields.

```
- Prefers prose over bullet lists
  scope: personal
  source: stated
  origin: chatgpt
  seen: 2026-12
```

`scope` is `personal` or `work`. It exists so a work layer can later stay with an employer while the personal layer leaves with you.

`source` is `stated` or `inferred`. Inferred entries never enter a layer without review.

`origin` is where the entry came from. `seen` is the month evidence for it was last observed, so stale entries can be pruned.

## MCP server

`transference serve` serves the pack to any assistant that speaks MCP, over stdio. Register it as a stdio server whose command is `transference` with the argument `serve`, optionally followed by a pack directory.

`get_profile` returns the included layers, optionally limited to the personal or work scope. `propose_entry` lets an assistant suggest a new entry. The suggestion goes into the review queue as inferred and is never served until you confirm it. Duplicates are refused, and the queue holds at most 50 pending entries.

## Claude Desktop

The same server installs into Claude Desktop as a bundle. Build it from this repository:

```
npx @anthropic-ai/mcpb pack . transference.mcpb
```

Open `transference.mcpb` to install it. Claude Desktop runs the server with its own `uv` and asks for your pack folder, which defaults to `~/.transference`. Create the pack first with `transference init`. Proposals made in Claude Desktop still wait for you in `transference review`.

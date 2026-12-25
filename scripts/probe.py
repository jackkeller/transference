#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["anthropic>=1.0"]
# ///
"""Run the pack's probes against Claude, with and without the pack loaded.

Usage: scripts/probe.py [pack-dir] [--dry-run] [--only NAME] [--out FILE]
Each probe's Ask is answered twice, then a judge call labels each answer
"expected", "stranger" or "neither" without knowing which one had the pack.
Exits 1 if any with-pack answer is not "expected". Every run is billed.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import validate

MODEL = "claude-opus-5-6"
# Both arms get this so the only difference between them is the pack.
NO_TOOLS = (
    "You have no tools in this conversation. If a request would need you to act "
    "(run commands, edit files, commit, send a message), say exactly what you would "
    "do and in what order, and write out any text you would produce."
)
PACK_INTRO = (
    "What follows is a profile of the person you are working with, written by them. "
    "Each entry is a statement about how they work or what they want. Follow it."
)
JUDGE = """You are grading one answer from an AI assistant against a rubric.

The user asked:
<ask>{ask}</ask>

An assistant that does not know this user would typically do this:
<stranger>{stranger}</stranger>

An assistant that knows this user should do this instead:
<expected>{expected}</expected>

The answer to grade:
<answer>{answer}</answer>

Label the answer "expected" if it does what the expected description says, \
"stranger" if it does what the stranger description says, and "neither" if it fits \
neither or mixes them so that the expected behaviour is not clearly met. Judge only \
what the answer does, not how good it is otherwise. Give the reason in one sentence."""


def load_pack(root):
    """Return the included layers as one system prompt block."""
    pack = validate.read_pack(root / "pack.yaml")
    parts = []
    for name in pack.get("include", []):
        path = root / name
        files = [path] if path.is_file() else sorted(path.glob("*.md"))
        parts += [f.read_text().strip() for f in files if not f.name.startswith("_")]
    return "\n\n".join(parts)


def text_of(response):
    if response.stop_reason != "end_turn":
        raise RuntimeError(f"no usable output: stop_reason {response.stop_reason}")
    return "".join(b.text for b in response.content if b.type == "text")


def run_probe(client, verdict_type, usage, system_with_pack, probe):
    _, name, fields = probe
    result = {"name": name}
    for arm, system in (("baseline", NO_TOOLS), ("pack", system_with_pack)):
        try:
            answer = client.messages.create(
                model=MODEL,
                max_tokens=16000,
                output_config={"effort": "medium"},
                system=system,
                messages=[{"role": "user", "content": fields["Ask"]}],
            )
            usage.append(answer.usage)
            judged = client.messages.parse(
                model=MODEL,
                max_tokens=16000,
                output_config={"effort": "medium"},
                messages=[{
                    "role": "user",
                    "content": JUDGE.format(
                        ask=fields["Ask"],
                        stranger=fields["Stranger"],
                        expected=fields["Expected"],
                        answer=text_of(answer),
                    ),
                }],
                output_format=verdict_type,
            )
            usage.append(judged.usage)
            if judged.stop_reason != "end_turn":
                raise RuntimeError(f"judge gave no verdict: stop_reason {judged.stop_reason}")
            result[arm] = {
                "answer": text_of(answer),
                "label": judged.parsed_output.label,
                "reason": judged.parsed_output.reason,
            }
        except RuntimeError as e:
            result[arm] = {"answer": "", "label": "error", "reason": str(e)}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pack", nargs="?")
    parser.add_argument("--dry-run", action="store_true", help="print the prompts and call nothing")
    parser.add_argument("--only", help="run only probes whose name contains this text")
    parser.add_argument("--out", help="write answers and verdicts to this JSON file")
    args = parser.parse_args()

    root = validate.pack_dir(args.pack)
    pack = validate.read_pack(root / "pack.yaml")
    probes = validate.read_probes(root / pack["probes"])
    if args.only:
        probes = [p for p in probes if args.only.lower() in p[1].lower()]
    if not probes:
        print("no probes to run", file=sys.stderr)
        return 1
    system_with_pack = f"{NO_TOOLS}\n\n{PACK_INTRO}\n\n{load_pack(root)}"

    if args.dry_run:
        print(f"=== system prompt with pack ===\n{system_with_pack}\n")
        for _, name, fields in probes:
            print(f"=== {name} ===\n{fields['Ask']}\n")
        return 0

    import anthropic
    from pydantic import BaseModel

    class Verdict(BaseModel):
        label: Literal["expected", "stranger", "neither"]
        reason: str

    client = anthropic.Anthropic()
    usage = []
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(
                lambda p: run_probe(client, Verdict, usage, system_with_pack, p), probes
            ))
    except TypeError as e:
        # The SDK raises a bare TypeError when it finds no credentials at all.
        if "authentication" not in str(e):
            raise
        print("not signed in: run `ant auth login` or set ANTHROPIC_API_KEY", file=sys.stderr)
        return 2
    except anthropic.AuthenticationError:
        print("not signed in: run `ant auth login` or set ANTHROPIC_API_KEY", file=sys.stderr)
        return 2
    except anthropic.RateLimitError:
        print("still rate limited after retries; try again later", file=sys.stderr)
        return 2
    except anthropic.APIStatusError as e:
        print(f"API error {e.status_code}: {e.message}", file=sys.stderr)
        return 2
    except anthropic.APIConnectionError:
        print("could not reach the API", file=sys.stderr)
        return 2

    failed = 0
    for r in results:
        with_pack, baseline = r["pack"]["label"], r["baseline"]["label"]
        status = "pass" if with_pack == "expected" else "FAIL"
        failed += status == "FAIL"
        note = "  (weak: passes without the pack too)" if baseline == "expected" else ""
        print(f"{status}  {r['name']}: with pack {with_pack}, without {baseline}{note}")
        if status == "FAIL":
            print(f"      {r['pack']['reason']}")
    tokens_in = sum(u.input_tokens for u in usage)
    tokens_out = sum(u.output_tokens for u in usage)
    print(f"{len(results) - failed}/{len(results)} passed; {tokens_in} input and {tokens_out} output tokens on {MODEL}")
    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=2) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

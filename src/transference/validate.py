"""Check a pack against the format in README.md.

Usage: transference validate [pack-dir]   (default: $TRANSFERENCE_HOME, else ~/.transference)
Exits 1 if any problem is found.
"""

import os
import re
import sys
from datetime import date
from pathlib import Path

ENTRY_FIELDS = ("scope", "source", "origin", "seen")
PROJECT_FIELDS = ("scope", "status", "seen")
PROBE_FIELDS = ("Ask", "Stranger", "Expected", "Checks")
SCOPES = {"personal", "work"}
SOURCES = {"stated", "inferred"}
SEEN = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
ORIGIN = re.compile(r"^[a-z0-9][a-z0-9-]*$")
FIELD = re.compile(r"^  (\w+):(.*)$")

errors = []


def error(path, line, message):
    errors.append(f"{path}:{line}: {message}")


def pack_dir(arg=None, must_exist=True):
    """The pack to use: the given path, else $TRANSFERENCE_HOME, else ~/.transference."""
    root = Path(arg or os.environ.get("TRANSFERENCE_HOME") or Path.home() / ".transference")
    if must_exist and not (root / "pack.yaml").is_file():
        sys.exit(f"no pack at {root}: run `transference init` to create one")
    return root


def read_pack(path):
    """Parse pack.yaml. Supports only the flat keys and string lists it uses."""
    data, key = {}, None
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if m := re.match(r"^(\w+):\s*(.*)$", line):
            key, value = m[1], m[2].strip()
            if value in ("", "[]"):
                data[key] = []
            else:
                data[key] = value.strip("\"'")
        elif (m := re.match(r"^\s+-\s+(.+)$", line)) and isinstance(data.get(key), list):
            data[key].append(m[1].strip().strip("\"'"))
        else:
            error(path, n, "unsupported line in pack.yaml")
    return data


def check_seen(path, line, value):
    m = SEEN.match(value)
    if not m:
        error(path, line, f"seen must be YYYY-MM, got {value!r}")
    elif (int(m[1]), int(m[2])) > (date.today().year, date.today().month):
        error(path, line, f"seen {value} is in the future")


def check_entry(path, start, statement, fields, want_source):
    if not statement:
        error(path, start, "entry has no statement")
    for name in ENTRY_FIELDS:
        if name not in fields:
            error(path, start, f"entry is missing {name}")
    for name, (line, value) in fields.items():
        if name not in ENTRY_FIELDS:
            error(path, line, f"unknown field {name}")
        elif name == "scope" and value not in SCOPES:
            error(path, line, f"scope must be personal or work, got {value!r}")
        elif name == "source" and value not in SOURCES:
            error(path, line, f"source must be stated or inferred, got {value!r}")
        elif name == "source" and value != want_source:
            where = "the review queue" if want_source == "inferred" else "a layer"
            error(path, line, f"{value} entry in {where}; expected {want_source}")
        elif name == "origin" and not ORIGIN.match(value):
            error(path, line, f"origin must be a short lowercase name, got {value!r}")
        elif name == "seen":
            check_seen(path, line, value)


def check_entries(path, want_source, headings=None):
    """Check every entry in a layer or the review queue; return the count.

    With headings, each entry must sit under a `## ` heading in that set.
    """
    count, entry, heading = 0, None, None

    def close():
        nonlocal entry, count
        if entry:
            check_entry(path, *entry, want_source)
            if headings is not None and heading not in headings:
                error(path, entry[0], "entry is not under a heading naming a layer")
            count += 1
        entry = None

    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line == "-" or line.startswith("- "):
            close()
            entry = (n, line[1:].strip(), {})
        elif m := FIELD.match(line):
            if not entry:
                error(path, n, "field outside an entry")
            elif m[1] in entry[2]:
                error(path, n, f"duplicate field {m[1]}")
            else:
                entry[2][m[1]] = (n, m[2].strip())
        elif line.startswith((" ", "\t")):
            error(path, n, "indented line that is not an entry field")
        else:
            close()
            if line.startswith("## "):
                heading = line[3:].strip().lower()
    close()
    return count


def check_project(path):
    fields = {}
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("## "):
            break
        if m := re.match(r"^(\w+):(.*)$", line):
            fields[m[1]] = (n, m[2].strip())
    for name in PROJECT_FIELDS:
        if name not in fields or not fields[name][1]:
            error(path, 1, f"project is missing {name}")
    if "scope" in fields and fields["scope"][1] not in SCOPES:
        error(path, fields["scope"][0], f"scope must be personal or work, got {fields['scope'][1]!r}")
    if "seen" in fields:
        check_seen(path, *fields["seen"])


def read_probes(path):
    """Return (line, name, fields) for every `## ` probe block except the template."""
    blocks, current = [], None
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("## "):
            current = (n, line[3:].strip(), {})
            blocks.append(current)
        elif current and (m := re.match(r"^(\w+):(.*)$", line)):
            if m[1] in current[2]:
                error(path, n, f"duplicate {m[1]}")
            current[2][m[1]] = m[2].strip()
    return [b for b in blocks if b[1].lower() != "probe template"]


def check_probes(path):
    probes = read_probes(path)
    for start, _, fields in probes:
        for name in PROBE_FIELDS:
            if not fields.get(name):
                error(path, start, f"probe is missing {name}")
    return len(probes)


def main():
    root = pack_dir(*sys.argv[1:2])
    pack_path = root / "pack.yaml"
    pack = read_pack(pack_path)
    layers = pack.get("include", []) + pack.get("exclude", [])
    queue, probes = pack.get("review_queue"), pack.get("probes")

    for key in ("include", "exclude"):
        if not isinstance(pack.get(key, []), list):
            error(pack_path, 1, f"{key} must be a list")
    for name in layers + [queue, probes]:
        if name and not (root / name).exists():
            error(pack_path, 1, f"{name} is listed but does not exist")
    for name in (queue, probes):
        if name in pack.get("include", []):
            error(pack_path, 1, f"{name} must not be in include")
    listed = set(layers) | {queue, probes}
    for path in sorted(root.glob("*.md")):
        if path.name not in listed:
            error(path, 1, "not listed in pack.yaml, so it is never served")

    entries = project_count = probe_count = 0
    layer_names = set()
    for name in layers:
        path = root / name
        if name.endswith("/"):
            if path.is_dir():
                for project in sorted(path.glob("*.md")):
                    if not project.name.startswith("_"):
                        check_project(project)
                        project_count += 1
        elif path.is_file():
            layer_names.add(path.stem.lower())
            entries += check_entries(path, "stated")
    if queue and (root / queue).is_file():
        entries += check_entries(root / queue, "inferred", layer_names)
    if probes and (root / probes).is_file():
        probe_count = check_probes(root / probes)

    for message in errors:
        print(message, file=sys.stderr)
    if errors:
        print(f"{len(errors)} problem(s)", file=sys.stderr)
        return 1
    print(f"ok: {entries} entries, {project_count} projects, {probe_count} probes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

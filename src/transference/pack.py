"""Read and write a pack's entries: the confirmed layers and the review queue."""

from datetime import date
from pathlib import Path

from . import validate


def this_month():
    return f"{date.today():%Y-%m}"


class Pack:
    """Every entry in memory; each change is written to disk at once.

    `stated` holds the confirmed entries of all layers, kept in layer order.
    `queue` holds the inferred entries awaiting review. Every entry is a dict
    with statement, scope, origin, seen and the layer it belongs to.
    """

    def __init__(self, root):
        cfg = validate.read_pack(root / "pack.yaml")
        names = cfg.get("include", []) + cfg.get("exclude", [])
        self.paths = {Path(n).stem: root / n for n in names if (root / n).is_file()}
        self.queue_path = root / cfg["review_queue"]
        self.headers, self.stated = {}, []
        for layer, path in self.paths.items():
            self.headers[layer], entries = self._read(path)
            for e in entries:
                e["layer"] = layer
            self.stated += entries
        self.queue_header, self.queue = self._read(self.queue_path)

    @staticmethod
    def _read(path):
        lines = path.read_text(encoding="utf-8").splitlines()
        start = next((i for i, l in enumerate(lines) if l.startswith(("## ", "- "))), len(lines))
        entries, layer = [], None
        for line in lines[start:]:
            if line.startswith("## "):
                layer = line[3:].strip().lower()
            elif line.startswith("- "):
                entries.append({"layer": layer, "statement": line[2:].strip()})
            elif entries and (m := validate.FIELD.match(line)):
                entries[-1][m[1]] = m[2].strip()
        return "\n".join(lines[:start]).rstrip("\n"), entries

    @staticmethod
    def _block(entry, source):
        return "\n".join([f"- {entry['statement']}", f"  scope: {entry['scope']}",
                          f"  source: {source}", f"  origin: {entry['origin']}",
                          f"  seen: {entry['seen']}"])

    def _save_layer(self, layer):
        blocks = [self._block(e, "stated") for e in self.stated if e["layer"] == layer]
        self.paths[layer].write_text("\n\n".join([self.headers[layer]] + blocks) + "\n", encoding="utf-8")

    def _save_queue(self):
        out = [self.queue_header]
        for layer in dict.fromkeys(e["layer"] for e in self.queue):
            out.append(f"## {layer}")
            out += [self._block(e, "inferred") for e in self.queue if e["layer"] == layer]
        self.queue_path.write_text("\n\n".join(out) + "\n", encoding="utf-8")

    def _save(self, entry, *layers):
        if any(entry is e for e in self.queue):
            self._save_queue()
        else:
            order = list(self.paths)
            self.stated.sort(key=lambda e: order.index(e["layer"]))
            for layer in {entry["layer"], *layers}:
                self._save_layer(layer)

    def add(self, statement, layer, scope="personal"):
        """Add an entry the owner typed themselves, so it is stated from the start."""
        entry = {"layer": layer, "statement": statement, "scope": scope,
                 "origin": "self", "seen": this_month()}
        self.stated.append(entry)
        self._save(entry)
        return entry

    def confirm(self, entry):
        self.queue[:] = [e for e in self.queue if e is not entry]
        entry["seen"] = this_month()
        self.stated.append(entry)
        self._save_queue()
        self._save(entry)

    def delete(self, entry):
        if any(entry is e for e in self.queue):
            self.queue[:] = [e for e in self.queue if e is not entry]
            self._save_queue()
        else:
            self.stated[:] = [e for e in self.stated if e is not entry]
            self._save_layer(entry["layer"])

    def edit(self, entry, statement):
        entry["statement"] = statement
        self._save(entry)

    def switch_scope(self, entry):
        entry["scope"] = "work" if entry["scope"] == "personal" else "personal"
        self._save(entry)

    def next_layer(self, entry):
        names, old = list(self.paths), entry["layer"]
        entry["layer"] = names[(names.index(old) + 1) % len(names)]
        self._save(entry, old)

    def still_true(self, entry):
        entry["seen"] = this_month()
        self._save(entry)

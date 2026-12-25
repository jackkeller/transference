"""The `transference` command: one subcommand per module."""

import importlib
import sys

COMMANDS = {
    "init": ("init", "create an empty pack"),
    "review": ("review", "build and review the pack in the terminal"),
    "validate": ("validate", "check the pack against the format"),
    "export": ("export", "print the pack for an assistant to load"),
    "move": ("move", "write a package for moving to another assistant"),
    "probe": ("probe", "test whether an assistant knows you"),
    "serve": ("server", "serve the pack over MCP"),
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print("Usage: transference <command> [pack-dir] [options]\n", file=sys.stderr)
        for name, (_, summary) in COMMANDS.items():
            print(f"  {name:<10}{summary}", file=sys.stderr)
        return 2
    # Windows encodes redirected output in its legacy code page unless told otherwise.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    command = sys.argv.pop(1)
    sys.argv[0] = f"transference {command}"
    # Imported only now: server reads its pack directory from sys.argv on import.
    return importlib.import_module(f".{COMMANDS[command][0]}", __package__).main()

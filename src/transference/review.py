"""Terminal screen for building and reviewing the pack.

Usage: transference review [pack-dir]   (default: $TRANSFERENCE_HOME, else ~/.transference)

Two tabs: Queue (entries awaiting review) and Layers (confirmed entries).
1 / 2  switch tab          a  add a new entry of your own
e  edit the statement      d  delete
s  switch scope            l  move to the next layer
c  confirm (Queue)         t  still true: refresh the seen month (Layers)
x  export a package for moving to another assistant
q  quit
Every action is written to disk at once.
"""

import sys

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Header, Input, OptionList, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option

from . import export, move, validate
from .pack import Pack


class TextScreen(ModalScreen):
    """One-line text prompt. Dismisses with the text, or None on Escape."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    DEFAULT_CSS = "TextScreen { align: center middle; } TextScreen Input { width: 90%; }"

    def __init__(self, value="", placeholder=""):
        super().__init__()
        self.value, self.placeholder = value, placeholder

    def compose(self) -> ComposeResult:
        yield Input(value=self.value, placeholder=self.placeholder)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip() or None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmScreen(ModalScreen):
    """Yes/no question. Dismisses with True only on y."""

    BINDINGS = [Binding("y", "answer(True)", "Yes"), Binding("n,escape", "answer(False)", "No")]
    DEFAULT_CSS = """
    ConfirmScreen { align: center middle; }
    ConfirmScreen Static { width: auto; padding: 1 3; border: solid $error; background: $surface; }
    """

    def __init__(self, question):
        super().__init__()
        self.question = question

    def compose(self) -> ComposeResult:
        yield Static(f"{self.question}  (y / n)")

    def action_answer(self, yes: bool) -> None:
        self.dismiss(yes)


class ChoiceScreen(ModalScreen):
    """Pick one of {key: label}. Dismisses with the key, or None on Escape."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    DEFAULT_CSS = """
    ChoiceScreen { align: center middle; }
    ChoiceScreen OptionList { width: 60; height: auto; max-height: 80%; border: solid $primary; }
    """

    def __init__(self, title, choices):
        super().__init__()
        self.heading, self.choices = title, choices

    def compose(self) -> ComposeResult:
        options = OptionList(*(Option(label, id=key) for key, label in self.choices.items()))
        options.border_title = self.heading
        yield options

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)

    def action_cancel(self) -> None:
        self.dismiss(None)


SCOPES = {"all": "Everything", "personal": "Personal only", "work": "Work only"}


class ReviewApp(App):
    TITLE = "Transference"
    BINDINGS = [
        Binding("1", "tab('queue')", "Queue"),
        Binding("2", "tab('layers')", "Layers"),
        Binding("a", "add", "Add"),
        Binding("c", "confirm", "Confirm"),
        Binding("t", "still_true", "Still true"),
        Binding("e", "edit", "Edit"),
        Binding("d", "delete", "Delete"),
        Binding("s", "scope", "Scope"),
        Binding("l", "layer", "Next layer"),
        Binding("x", "export", "Export"),
        Binding("q", "quit", "Quit"),
    ]
    DEFAULT_CSS = "#detail { height: auto; max-height: 8; padding: 1 2; border-top: solid $primary; }"

    def __init__(self, root):
        super().__init__()
        self.root, self.pack = root, Pack(root)

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="queue" if self.pack.queue else "layers"):
            with TabPane("Queue", id="queue"):
                yield DataTable(id="queue-table", cursor_type="row", zebra_stripes=True)
            with TabPane("Layers", id="layers"):
                yield DataTable(id="layers-table", cursor_type="row", zebra_stripes=True)
        yield Static(id="detail")
        yield Footer()

    def on_mount(self) -> None:
        for table in self.query(DataTable):
            table.add_columns("Layer", "Scope", "Origin", "Seen", "Statement")
        self.refresh_tables()
        self.table().focus()

    # Which list and table the active tab shows.

    def view(self):
        return self.query_one(TabbedContent).active

    def entries(self, view=None):
        return self.pack.queue if (view or self.view()) == "queue" else self.pack.stated

    def table(self, view=None):
        return self.query_one(f"#{view or self.view()}-table", DataTable)

    def current(self):
        row, entries = self.table().cursor_row, self.entries()
        return entries[row] if 0 <= row < len(entries) else None

    def check_action(self, action, parameters):
        if action == "confirm":
            return self.view() == "queue"
        if action == "still_true":
            return self.view() == "layers"
        return True

    def refresh_tables(self, select=None):
        """Redraw both tabs, putting the cursor on `select` or back where it was."""
        for view in ("queue", "layers"):
            table, entries = self.table(view), self.entries(view)
            row = table.cursor_row
            if select is not None and view == self.view():
                row = next((i for i, e in enumerate(entries) if e is select), row)
            table.clear()
            for e in entries:
                table.add_row(e["layer"], e["scope"], e["origin"], e["seen"], e["statement"])
            if entries:
                table.move_cursor(row=max(0, min(row, len(entries) - 1)))
        self.sub_title = f"{len(self.pack.queue)} waiting, {len(self.pack.stated)} confirmed"
        self.show_detail()
        # Highlight events queued while the rows were added arrive after this.
        self.call_after_refresh(self.show_detail)

    def show_detail(self, row=None):
        entries = self.entries()
        row = self.table().cursor_row if row is None else row
        if 0 <= row < len(entries):
            text = entries[row]["statement"]
        elif self.view() == "queue":
            text = "The review queue is empty. Press 2 for your confirmed entries, or a to add one."
        else:
            text = "No confirmed entries yet. Press a to add one."
        self.query_one("#detail", Static).update(text)

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.data_table is self.table():
            self.show_detail(event.cursor_row)

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        self.table().focus()
        self.show_detail()
        self.refresh_bindings()

    def action_tab(self, view: str) -> None:
        self.query_one(TabbedContent).active = view

    def apply(self, change):
        if (entry := self.current()) is not None:
            change(entry)
            self.refresh_tables(entry)

    def action_confirm(self) -> None:
        self.apply(self.pack.confirm)

    def action_still_true(self) -> None:
        self.apply(self.pack.still_true)

    def action_scope(self) -> None:
        self.apply(self.pack.switch_scope)

    def action_layer(self) -> None:
        self.apply(self.pack.next_layer)

    def action_delete(self) -> None:
        if (entry := self.current()) is None:
            return
        if self.view() == "queue":
            self.apply(self.pack.delete)
            return

        def done(yes):
            if yes:
                self.pack.delete(entry)
                self.refresh_tables()

        self.push_screen(ConfirmScreen("Delete this confirmed entry?"), done)

    def action_edit(self) -> None:
        if (entry := self.current()) is None:
            return

        def done(statement):
            if statement:
                self.pack.edit(entry, statement)
                self.refresh_tables(entry)

        self.push_screen(TextScreen(entry["statement"]), done)

    def action_add(self) -> None:
        current = self.current()
        layer = current["layer"] if current else next(iter(self.pack.paths))

        def done(statement):
            if statement:
                entry = self.pack.add(statement, layer)
                self.action_tab("layers")
                self.refresh_tables(entry)

        self.push_screen(
            TextScreen(placeholder=f"New entry for {layer} (personal). Use l and s afterwards to re-file it."),
            done,
        )

    def action_export(self) -> None:
        """Ask who is being left, where to, and which scope, then write the package."""
        picked = []
        questions = [("Leaving:", {k: v[0] for k, v in move.SOURCES.items()}),
                     ("Exporting to:", {k: v[0] for k, v in move.TARGETS.items()}),
                     ("Scope:", SCOPES)]

        def step():
            if len(picked) < len(questions):
                self.push_screen(ChoiceScreen(*questions[len(picked)]), answered)
            elif export.check(self.root):
                self.notify("The pack is not valid; run transference validate.", severity="error")
            else:
                self.notify(f"Wrote {move.write(self.root, *picked)}", timeout=15)

        def answered(answer):
            if answer is not None:
                picked.append(answer)
                step()

        step()


def main():
    ReviewApp(validate.pack_dir(*sys.argv[1:2])).run()


if __name__ == "__main__":
    main()

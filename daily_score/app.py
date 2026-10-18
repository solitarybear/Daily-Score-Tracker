from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from daily_score import APP_ID, APP_NAME
from daily_score.data.repository import Repository
from daily_score.ui.window import DailyScoreWindow


class DailyScoreApplication(Adw.Application):
    def __init__(self, args: argparse.Namespace) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.args = args
        self.repo: Repository | None = None
        self.window: DailyScoreWindow | None = None
        self.failed = False
        self._tempdir: tempfile.TemporaryDirectory | None = None
        self.connect("shutdown", self._on_shutdown)

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        display = Gdk.Display.get_default()
        if display:
            css_path = Path(__file__).parent / "ui" / "style.css"
            provider = Gtk.CssProvider()
            provider.connect("parsing-error", self._on_css_error)
            provider.load_from_path(str(css_path))
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            icon_theme = Gtk.IconTheme.get_for_display(display)
            icon_theme.add_search_path(str(Path(__file__).parent.parent / "assets"))
        Gtk.Window.set_default_icon_name(APP_ID)
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_args: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Primary>q"])
        self.set_accels_for_action("win.dashboard", ["<Primary>1"])
        self.set_accels_for_action("win.analytics", ["<Primary>2"])
        self.set_accels_for_action("win.history", ["<Primary>3"])
        self.set_accels_for_action("win.settings", ["<Primary>comma"])
        self.set_accels_for_action("win.prev-day", ["<Primary>Left"])
        self.set_accels_for_action("win.next-day", ["<Primary>Right"])
        self.set_accels_for_action("win.today", ["<Primary>t"])

    def _on_css_error(self, _provider, section, error) -> None:
        print(f"CSS warning: {error.message}", file=sys.stderr)

    def do_activate(self) -> None:
        if self.window:
            self.window.present()
            return
        db_path = self.args.db
        if self.args.smoke_test and not db_path:
            self._tempdir = tempfile.TemporaryDirectory(
                prefix="daily-score-smoke-"
            )
            db_path = str(Path(self._tempdir.name) / "smoke.db")
        try:
            self.repo = Repository(db_path)
        except Exception as error:
            self.failed = True
            self._show_startup_error(str(error))
            return
        self.window = DailyScoreWindow(self, self.repo)
        self.window.present()
        if self.args.smoke_test:
            GLib.timeout_add(1800, self._finish_smoke_test)

    def _show_startup_error(self, message: str) -> None:
        window = Adw.ApplicationWindow(application=self)
        window.set_title(APP_NAME)
        window.set_default_size(620, 360)
        page = Adw.StatusPage()
        page.set_icon_name("dialog-error-symbolic")
        page.set_title("Could not start Daily Score Tracker")
        page.set_description(message)
        button = Gtk.Button(label="Quit")
        button.add_css_class("suggested-action")
        button.connect("clicked", lambda _button: self.quit())
        page.set_child(button)
        window.set_content(page)
        window.present()
        self.window = None
        if self.args.smoke_test:
            GLib.timeout_add(800, self._finish_smoke_test)

    def _finish_smoke_test(self) -> bool:
        if not self.failed:
            print("SMOKE TEST OK")
        self.quit()
        return False

    def _on_shutdown(self, *_args) -> None:
        if self.repo:
            self.repo.close()
            self.repo = None
        if self._tempdir:
            self._tempdir.cleanup()
            self._tempdir = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="daily-score-tracker")
    parser.add_argument("--db", help="Use a specific SQLite database file")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Open the window briefly and exit",
    )
    args, _unknown = parser.parse_known_args(argv)
    application = DailyScoreApplication(args)
    status = application.run([sys.argv[0]])
    if application.failed:
        return 1
    return status

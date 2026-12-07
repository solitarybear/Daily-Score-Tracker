from __future__ import annotations

from datetime import timedelta

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

from daily_score import APP_ID, APP_NAME
from daily_score.data.repository import Repository
from daily_score.ui.analytics_view import AnalyticsView
from daily_score.ui.dashboard import DashboardView
from daily_score.ui.history_view import HistoryView
from daily_score.ui.settings_view import SettingsWindow


class DailyScoreWindow(Adw.ApplicationWindow):
    def __init__(self, application, repo: Repository) -> None:
        super().__init__(application=application)
        self.repo = repo
        self.set_title(APP_NAME)
        self.set_default_size(1240, 880)
        self.set_size_request(820, 620)
        self._settings_window: SettingsWindow | None = None

        self.toasts = Adw.ToastOverlay()
        toolbar = Adw.ToolbarView()
        self.header = Adw.HeaderBar()
        toolbar.add_top_bar(self.header)
        self.stack = Adw.ViewStack()
        toolbar.set_content(self.stack)
        self.toasts.set_child(toolbar)
        self.set_content(self.toasts)

        self.dashboard = DashboardView(
            repo,
            self.toast,
            self.open_settings,
            lambda: self.stack.set_visible_child_name("analytics"),
        )
        self.analytics = AnalyticsView(repo, self.toast)
        self.history = HistoryView(repo, self.open_date, self.toast)
        self.stack.add_titled_with_icon(
            self.dashboard, "dashboard", "Dashboard", "go-home-symbolic"
        )
        self.stack.add_titled_with_icon(
            self.analytics, "analytics", "Analytics", "x-office-spreadsheet-symbolic"
        )
        self.stack.add_titled_with_icon(
            self.history, "history", "History", "document-open-recent-symbolic"
        )

        switcher = Adw.ViewSwitcher()
        switcher.set_stack(self.stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        self.header.set_title_widget(switcher)
        menu = Gio.Menu()
        menu.append("Settings", "win.settings")
        menu.append("Keyboard shortcuts", "win.shortcuts")
        menu.append("About", "win.about")
        menu.append("Quit", "app.quit")
        menu_button = Gtk.MenuButton()
        menu_button.set_icon_name("open-menu-symbolic")
        menu_button.set_tooltip_text("Main menu")
        menu_button.set_menu_model(menu)
        self.header.pack_end(menu_button)

        self._create_actions()
        self.stack.connect("notify::visible-child", self._on_view_changed)
        self.connect("close-request", self._on_close_request)
        theme = self.repo.get_preference("theme", "system")
        self.apply_theme(theme)

    def _create_actions(self) -> None:
        for name, callback in (
            ("settings", self.open_settings),
            ("about", self.open_about),
            ("shortcuts", self.open_shortcuts),
            ("dashboard", lambda: self.stack.set_visible_child_name("dashboard")),
            ("analytics", lambda: self.stack.set_visible_child_name("analytics")),
            ("history", lambda: self.stack.set_visible_child_name("history")),
            ("prev-day", lambda: self.dashboard.change_date(
                self.dashboard.current_date - timedelta(days=1)
            )),
            ("next-day", lambda: self.dashboard.change_date(
                self.dashboard.current_date + timedelta(days=1)
            )),
            ("today", self.dashboard.reset_to_today),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _param, fn=callback: fn())
            self.add_action(action)

    def toast(self, message: str) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(4)
        self.toasts.add_toast(toast)

    def open_settings(self) -> None:
        if self._settings_window:
            self._settings_window.present()
            return
        self._settings_window = SettingsWindow(
            self,
            self.repo,
            self.refresh_after_config_change,
            self.apply_theme,
        )
        self._settings_window.connect("close-request", self._on_settings_closed)
        self._settings_window.present()

    def _on_settings_closed(self, *_args) -> bool:
        self._settings_window = None
        return False

    def open_date(self, value) -> None:
        self.dashboard.change_date(value)
        self.stack.set_visible_child_name("dashboard")
        adjustment = self.dashboard.scroller.get_vadjustment()
        if adjustment:
            adjustment.set_value(0)

    def refresh_after_config_change(self) -> None:
        self.dashboard.refresh_after_config_change()
        self.analytics.refresh_after_config_change()
        self.history.refresh()

    def apply_theme(self, name: str) -> None:
        manager = Adw.StyleManager.get_default()
        if name == "light":
            manager.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        elif name == "dark":
            manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        else:
            manager.set_color_scheme(Adw.ColorScheme.DEFAULT)
        for view in (self.dashboard, self.analytics, self.history):
            update = getattr(view, "update_theme", None)
            if update:
                update()

    def _on_view_changed(self, *_args) -> None:
        name = self.stack.get_visible_child_name()
        if name == "analytics":
            self.analytics.refresh()
        elif name == "history":
            self.history.refresh()

    def open_shortcuts(self) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_title("Keyboard shortcuts")
        dialog.set_body(
            "Ctrl+1  Dashboard\n"
            "Ctrl+2  Analytics\n"
            "Ctrl+3  History\n"
            "Ctrl+,  Settings\n"
            "Ctrl+Left  Previous day\n"
            "Ctrl+Right  Next day\n"
            "Ctrl+T  Today\n"
            "Ctrl+Q  Quit"
        )
        dialog.add_response("close", "Close")
        dialog.set_default_response("close")
        dialog.present(self)

    def open_about(self) -> None:
        from daily_score import APP_VERSION

        about = Adw.AboutWindow(
            application_name=APP_NAME,
            application_icon=APP_ID,
            version=APP_VERSION,
            developer_name="Aman Agarwal",
            comments=(
                "A private, offline daily score tracker with configurable scoring, "
                "historical analytics, and local backups."
            ),
        )
        about.set_transient_for(self)
        about.present()

    def _on_close_request(self, *_args) -> bool:
        if self._settings_window:
            self._settings_window.close()
            self._settings_window = None
        return False

    def update_theme(self) -> None:
        self.apply_theme(self.repo.get_preference("theme", "system"))

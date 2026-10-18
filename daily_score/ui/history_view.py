from __future__ import annotations

from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from daily_score.core.dates import (
    format_display_date,
    logical_date,
    parse_display_date,
)
from daily_score.data.repository import Repository
from daily_score.ui.charts import Heatmap
from daily_score.ui.widgets import badge, empty_state


class HistoryView(Gtk.Box):
    def __init__(self, repo: Repository, on_open_date, toast) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.repo = repo
        self._on_open_date = on_open_date
        self._toast = toast

        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.append(scroller)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(1180)
        clamp.set_tightening_threshold(860)
        clamp.set_margin_top(22)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(22)
        clamp.set_margin_end(22)
        scroller.set_child(clamp)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp.set_child(self.content)

        title = Gtk.Label(label="History", xalign=0)
        title.add_css_class("hero-date")
        subtitle = Gtk.Label(
            label="Open any saved day to correct it. Blank heatmap cells mean no record, not a zero score.",
            xalign=0,
            wrap=True,
        )
        subtitle.add_css_class("dim-label")
        self.content.append(title)
        self.content.append(subtitle)

        open_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        open_card.add_css_class("card")
        open_card.add_css_class("filter-card")
        self._date_entry = Gtk.Entry()
        self._date_entry.set_placeholder_text("Date")
        self._date_entry.set_hexpand(True)
        open_button = Gtk.Button(label="Open date")
        open_button.add_css_class("suggested-action")
        open_card.append(self._date_entry)
        open_card.append(open_button)
        self.content.append(open_card)
        open_button.connect("clicked", lambda _button: self._open_typed_date())
        self._date_entry.connect("activate", lambda _entry: self._open_typed_date())

        heatmap_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        heatmap_card.add_css_class("card")
        heatmap_card.add_css_class("chart-card")
        heading = Gtk.Label(label="Score heatmap", xalign=0)
        heading.add_css_class("chart-title")
        heatmap_card.append(heading)
        self.heatmap = Heatmap(weeks=18, on_select=self._on_open_date)
        heatmap_card.append(self.heatmap)
        legend = Gtk.Label(
            label="Low score  ·  high score  ·  amber = incomplete  ·  empty = no record",
            xalign=0,
        )
        legend.add_css_class("dim-label")
        legend.add_css_class("heatmap-legend")
        heatmap_card.append(legend)
        self.content.append(heatmap_card)

        recent_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        recent_card.add_css_class("card")
        recent_heading = Gtk.Label(label="Recent saved days", xalign=0)
        recent_heading.add_css_class("chart-title")
        recent_card.append(recent_heading)
        self._recent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        recent_card.append(self._recent_box)
        self.content.append(recent_card)
        self.refresh()

    def _open_typed_date(self) -> None:
        config = self.repo.active_config()
        try:
            value = parse_display_date(
                self._date_entry.get_text(), config.date_format
            )
        except ValueError as error:
            self._toast(str(error))
            return
        self._on_open_date(value)

    def update_theme(self) -> None:
        self.heatmap.queue_draw()

    def refresh(self) -> None:
        config = self.repo.active_config()
        today = logical_date(boundary=config.day_boundary)
        self._date_entry.set_placeholder_text(
            f"Date ({config.date_format})"
        )
        entries = self.repo.all_entries()
        self.heatmap.set_data({entry.entry_date: entry for entry in entries}, today)
        while self._recent_box.get_first_child():
            self._recent_box.remove(self._recent_box.get_first_child())
        recent = list(reversed(entries[-60:]))
        if not recent:
            self._recent_box.append(
                empty_state(
                    "document-open-recent-symbolic",
                    "No saved days yet",
                    "Use the dashboard to log today. Saved days will appear here.",
                )
            )
            return
        for entry in recent:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("activity-row")
            date_label = Gtk.Label(
                label=f"{entry.entry_date.strftime('%a')}, "
                f"{format_display_date(entry.entry_date, config.date_format)}",
                xalign=0,
            )
            date_label.set_hexpand(True)
            score_label = Gtk.Label(label=f"{entry.score.total:.1f}")
            score_label.add_css_class("section-score")
            row.append(date_label)
            row.append(score_label)
            row.append(
                badge(
                    "Complete" if entry.score.complete else "Incomplete",
                    "complete" if entry.score.complete else "incomplete",
                )
            )
            if entry.notes:
                note = Gtk.Label(label=entry.notes)
                note.add_css_class("dim-label")
                note.add_css_class("muted-small")
                note.set_ellipsize(Pango.EllipsizeMode.END)
                note.set_max_width_chars(32)
                row.append(note)
            open_button = Gtk.Button(label="Open")
            open_button.add_css_class("flat")
            open_button.connect(
                "clicked",
                lambda _button, entry_date=entry.entry_date: self._on_open_date(
                    entry_date
                ),
            )
            row.append(open_button)
            self._recent_box.append(row)

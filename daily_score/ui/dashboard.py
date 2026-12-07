from __future__ import annotations

from datetime import date, datetime, timedelta

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk, Pango

from daily_score.core.dates import format_display_date, logical_date
from daily_score.core.models import ActivityValue, AppConfig
from daily_score.core.scoring import DailyScore, SectionScore, score_day
from daily_score.data.repository import Repository
from daily_score.ui.charts import ScoreRing
from daily_score.ui.widgets import SectionCard, TaskQueue, badge

_UNSET = object()


class DashboardView(Gtk.Box):
    def __init__(
        self,
        repo: Repository,
        toast,
        on_open_settings,
        on_open_analytics,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.repo = repo
        self._toast = toast
        self._on_open_settings = on_open_settings
        self._on_open_analytics = on_open_analytics
        self.current_date = date.today()
        self.config: AppConfig = repo.active_config()
        self.config_version_id = repo.active_config_id()
        self.values: dict[str, ActivityValue] = {}
        self.notes = ""
        self.score: DailyScore | None = None
        self.has_entry = False
        self.section_cards: dict[str, SectionCard] = {}
        self._calendar_guard = False

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_vexpand(True)
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.append(self.scroller)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(1180)
        clamp.set_tightening_threshold(860)
        clamp.set_margin_top(22)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(22)
        clamp.set_margin_end(22)
        self.scroller.set_child(clamp)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp.set_child(self.content)

        self._build_date_bar()
        self._build_hero()
        self._build_sections_area()
        self.reset_to_today()

    def _build_date_bar(self) -> None:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("filter-card")
        bar.add_css_class("card")
        self._prev_button = Gtk.Button()
        self._prev_button.set_icon_name("go-previous-symbolic")
        self._prev_button.set_tooltip_text("Previous day")
        self._today_button = Gtk.Button(label="Today")
        self._next_button = Gtk.Button()
        self._next_button.set_icon_name("go-next-symbolic")
        self._next_button.set_tooltip_text("Next day")
        self._date_label = Gtk.Label(label="")
        self._date_label.add_css_class("hero-date")
        self._date_label.set_xalign(0)
        self._date_label.set_hexpand(True)
        self._date_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._version_label = Gtk.Label(label="")
        self._version_label.add_css_class("dim-label")
        self._version_label.add_css_class("muted-small")
        self._version_label.set_xalign(0)
        self._version_label.set_ellipsize(Pango.EllipsizeMode.END)

        date_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        date_box.set_hexpand(True)
        date_box.append(self._date_label)
        date_box.append(self._version_label)

        self._calendar = Gtk.Calendar()
        self._calendar.connect("day-selected", self._on_calendar_day)
        popover = Gtk.Popover()
        popover.set_child(self._calendar)
        self._calendar_button = Gtk.MenuButton()
        self._calendar_button.set_icon_name("x-office-calendar-symbolic")
        self._calendar_button.set_tooltip_text("Choose a date")
        self._calendar_button.set_popover(popover)
        settings_button = Gtk.Button()
        settings_button.set_icon_name("emblem-system-symbolic")
        settings_button.set_tooltip_text("Edit scoring")
        settings_button.add_css_class("flat")
        settings_button.connect("clicked", lambda _button: self._on_open_settings())

        bar.append(self._prev_button)
        bar.append(date_box)
        bar.append(self._today_button)
        bar.append(self._next_button)
        bar.append(self._calendar_button)
        bar.append(settings_button)
        self.content.append(bar)

        self._prev_button.connect(
            "clicked", lambda _button: self.change_date(self.current_date - timedelta(days=1))
        )
        self._next_button.connect(
            "clicked", lambda _button: self.change_date(self.current_date + timedelta(days=1))
        )
        self._today_button.connect("clicked", lambda _button: self.reset_to_today())

    def _build_hero(self) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
        card.add_css_class("card")
        card.add_css_class("hero-card")
        self.ring = ScoreRing(176)
        card.append(self.ring)

        context = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        context.set_hexpand(True)
        heading = Gtk.Label(label="TODAY'S SCORE", xalign=0)
        heading.add_css_class("dim-label")
        heading.add_css_class("hero-heading")
        context.append(heading)

        badge_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._badge_slot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        badge_row.append(self._badge_slot)
        self._save_label = Gtk.Label(label="")
        self._save_label.add_css_class("dim-label")
        self._save_label.add_css_class("muted-small")
        badge_row.append(self._save_label)
        context.append(badge_row)

        self._earned_label = Gtk.Label(label="", xalign=0)
        self._earned_label.add_css_class("hero-score-context")
        self._earned_label.set_wrap(True)
        context.append(self._earned_label)

        self._remaining_label = Gtk.Label(label="", xalign=0)
        self._remaining_label.add_css_class("dim-label")
        self._remaining_label.set_wrap(True)
        context.append(self._remaining_label)

        self._notes_entry = Gtk.Entry()
        self._notes_entry.set_placeholder_text("Notes for this day")
        self._notes_entry.set_tooltip_text("Press Enter or leave the field to save")
        self._notes_entry.connect("activate", self._save_notes)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _controller: self._save_notes())
        self._notes_entry.add_controller(focus)
        context.append(self._notes_entry)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        analytics = Gtk.Button(label="View analytics")
        analytics.connect("clicked", lambda _button: self._on_open_analytics())
        edit = Gtk.Button(label="Edit scoring")
        edit.connect("clicked", lambda _button: self._on_open_settings())
        actions.append(analytics)
        actions.append(edit)
        context.append(actions)

        card.append(context)
        self.content.append(card)

    def _build_sections_area(self) -> None:
        self._sections_flow = Gtk.FlowBox()
        self._sections_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._sections_flow.set_homogeneous(False)
        self._sections_flow.set_max_children_per_line(2)
        self._sections_flow.set_min_children_per_line(1)
        self._sections_flow.set_column_spacing(14)
        self._sections_flow.set_row_spacing(14)
        self._sections_flow.set_valign(Gtk.Align.START)
        self.content.append(self._sections_flow)

    def reset_to_today(self) -> None:
        self.config = self.repo.active_config()
        self.current_date = logical_date(boundary=self.config.day_boundary)
        self.reload()

    def change_date(self, value: date) -> None:
        self.current_date = value
        self.reload()

    def reload(self) -> None:
        entry = self.repo.get_entry(self.current_date)
        self.has_entry = entry is not None
        if entry:
            self.config_version_id = entry.config_version_id
            self.config = (
                self.repo.config_for_version(entry.config_version_id)
                or self.repo.active_config()
            )
            self.values = self.repo.values_for_date(self.current_date)
            self.notes = entry.notes
            self.score = entry.score
        else:
            self.config_version_id, self.config = self.repo.config_for_date(
                self.current_date
            )
            self.values = {}
            self.notes = ""
            self.score = score_day(self.current_date, self.config, {}, "")
        self.has_entry = entry is not None
        self._refresh_date_controls()
        self._refresh_hero()
        self._rebuild_sections()

    def _refresh_date_controls(self) -> None:
        self._date_label.set_text(
            f"{self.current_date.strftime('%A')}, "
            f"{format_display_date(self.current_date, self.config.date_format)}"
        )
        version = self.repo.config_version(self.config_version_id)
        version_text = f"Scoring version #{self.config_version_id}"
        if version and version.label:
            version_text += f" · {version.label}"
        self._version_label.set_text(version_text)
        self._calendar_guard = True
        self._calendar.select_day(
            GLib.DateTime.new_local(
                self.current_date.year,
                self.current_date.month,
                self.current_date.day,
                0,
                0,
                0,
            )
        )
        self._calendar_guard = False
        today = logical_date(boundary=self.config.day_boundary)
        self._today_button.set_sensitive(self.current_date != today)

    def _on_calendar_day(self, _calendar) -> None:
        if self._calendar_guard:
            return
        selected = self._calendar.get_date()
        self.change_date(
            date(selected.get_year(), selected.get_month(), selected.get_day_of_month())
        )

    def _refresh_hero(self) -> None:
        score = self.score or score_day(self.current_date, self.config, {}, "")
        has_data = bool(self.values)
        self.ring.set_score(score.total, has_data, score.complete)
        while self._badge_slot.get_first_child():
            self._badge_slot.remove(self._badge_slot.get_first_child())
        if not has_data:
            self._badge_slot.append(badge("Not logged", "neutral"))
        elif score.complete:
            self._badge_slot.append(badge("Complete", "complete"))
        else:
            self._badge_slot.append(badge("Incomplete", "incomplete"))
        self._earned_label.set_text(
            f"{score.earned:.1f} of {score.available:g} available points"
            if score.available > 0
            else "No activities are available for this day"
        )
        if score.available <= 0:
            self._remaining_label.set_text(
                "Enable activities in Settings → Scoring to start scoring."
            )
        elif score.complete:
            self._remaining_label.set_text("All scheduled activities are logged.")
        elif not has_data:
            self._remaining_label.set_text(
                "Nothing logged yet. The ring stays blank until you record an activity."
            )
        else:
            self._remaining_label.set_text(
                f"{score.missing_points:g} points are not logged yet. "
                "The displayed score is provisional."
            )
        if score.available < 100:
            self._remaining_label.set_tooltip_text(
                "Available points are below 100 because some sections or activities "
                "are disabled or not scheduled. The score is scaled to 100."
            )
        else:
            self._remaining_label.set_tooltip_text(None)
        self._notes_entry.set_text(self.notes)
        self._save_label.set_text("")

    def _rebuild_sections(self) -> None:
        while self._sections_flow.get_first_child():
            self._sections_flow.remove(self._sections_flow.get_first_child())
        self.section_cards = {}
        section_scores = {
            section.section_id: section
            for section in (self.score.sections if self.score else [])
        }
        tasks = self.repo.list_tasks()
        for section in self.config.sections:
            if not section.enabled:
                continue
            footer = None
            if section.role == "obligations":
                footer = TaskQueue(
                    tasks,
                    on_add=self._on_add_task,
                    on_complete=self._on_complete_task,
                    on_delete=self._on_delete_task,
                )
            card = SectionCard(
                section,
                section_scores.get(section.id),
                self.values,
                self._on_binary,
                self._on_numeric,
                self._on_sleep,
                self._on_note,
                footer_widget=footer,
            )
            card.set_hexpand(True)
            card.set_valign(Gtk.Align.START)
            self.section_cards[section.id] = card
            self._sections_flow.append(card)

    def _on_binary(self, activity_id: str, completed: bool | None) -> None:
        self._update_value(activity_id, completed=completed)

    def _on_numeric(self, activity_id: str, value: float | None) -> None:
        self._update_value(activity_id, value=value)

    def _on_sleep(self, activity_id: str, value: float | None, meta: dict) -> None:
        self._update_value(activity_id, value=value, meta=meta)

    def _on_note(self, activity_id: str, note: str) -> None:
        self._update_value(activity_id, note=note)

    def _update_value(
        self,
        activity_id: str,
        completed= _UNSET,
        value= _UNSET,
        note= _UNSET,
        meta= _UNSET,
    ) -> None:
        current = self.values.get(activity_id) or ActivityValue()
        new_value = ActivityValue(
            completed=current.completed,
            value=current.value,
            note=current.note,
            meta=dict(current.meta),
        )
        if completed is not _UNSET:
            new_value.completed = completed
        if value is not _UNSET:
            new_value.value = value
        if note is not _UNSET:
            new_value.note = note
        if meta is not _UNSET:
            new_value.meta = dict(meta)
        if (
            new_value.completed is None
            and new_value.value is None
            and not new_value.note
            and not new_value.meta
        ):
            self.values.pop(activity_id, None)
        else:
            self.values[activity_id] = new_value
        self._save()

    def _save(self) -> None:
        try:
            self.score = self.repo.save_day(
                self.current_date, self.values, self.notes
            )
        except Exception as error:
            self._toast(f"Could not save: {error}")
            self.reload()
            return
        self.has_entry = True
        self._refresh_hero()
        section_scores = {
            section.section_id: section
            for section in self.score.sections
        }
        for section_id, card in self.section_cards.items():
            card.update_score(section_scores.get(section_id))
        self._save_label.set_text(
            f"Saved {datetime.now().strftime('%H:%M:%S')}"
        )

    def _save_notes(self) -> None:
        notes = self._notes_entry.get_text().strip()
        if notes == self.notes and self.has_entry:
            return
        self.notes = notes
        self._save()

    def _on_add_task(self, title: str) -> None:
        try:
            self.repo.add_task(title)
        except Exception as error:
            self._toast(f"Could not add task: {error}")
            return
        self.reload()

    def _on_complete_task(self, task_id: int) -> None:
        try:
            result = self.repo.complete_task(task_id, self.current_date)
        except Exception as error:
            self._toast(f"Could not complete task: {error}")
            return
        if result:
            self._toast("Obligation task completed for this day")
        self.reload()

    def _on_delete_task(self, task_id: int) -> None:
        try:
            self.repo.delete_task(task_id)
        except Exception as error:
            self._toast(f"Could not delete task: {error}")
            return
        self.reload()

    def refresh_after_config_change(self) -> None:
        self.reset_to_today()

    def update_theme(self) -> None:
        self.ring.queue_draw()

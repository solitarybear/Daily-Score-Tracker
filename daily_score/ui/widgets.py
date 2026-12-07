from __future__ import annotations

import math
import re
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk, Pango

from daily_score.core.dates import format_duration, sleep_minutes
from daily_score.core.models import Activity, ActivityValue, Section
from daily_score.core.scoring import ActivityScore, SectionScore, STATUS_MISSING


class ColorDot(Gtk.DrawingArea):
    def __init__(self, color: str, size: int = 12) -> None:
        super().__init__()
        self._color = color
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)

    def _draw(self, _area, ctx: cairo.Context, width: int, height: int) -> None:
        rgba = Gdk.RGBA()
        if not rgba.parse(self._color or "#3584e4"):
            rgba.parse("#3584e4")
        ctx.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
        ctx.arc(width / 2, height / 2, min(width, height) / 2 - 1, 0, 2 * math.pi)
        ctx.fill()


def badge(text: str, kind: str = "") -> Gtk.Label:
    label = Gtk.Label(label=text)
    label.add_css_class("badge")
    if kind:
        label.add_css_class(f"badge-{kind}")
    return label


def parse_duration_text(text: str) -> float | None:
    value = (text or "").strip().lower()
    if not value:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return float(value)
    if re.fullmatch(r"\d+:\d{1,2}", value):
        hours, minutes = value.split(":", 1)
        return int(hours) * 60 + int(minutes)
    total = 0.0
    matched = False
    for amount, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|m|min|mins|minute|minutes)", value):
        matched = True
        number = float(amount)
        if unit.startswith("h"):
            total += number * 60
        else:
            total += number
    if matched:
        return total
    raise ValueError("Use formats like 2h 30m, 2:30, or 150")


class BinaryInput(Gtk.Box):
    def __init__(self, callback: Callable[[bool | None], None]) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self._callback = callback
        self._guard = False
        self._done = Gtk.ToggleButton()
        self._done.set_icon_name("object-select-symbolic")
        self._done.set_tooltip_text("Mark as done")
        self._done.add_css_class("flat")
        self._done.add_css_class("binary-done")
        self._not_done = Gtk.ToggleButton()
        self._not_done.set_icon_name("window-close-symbolic")
        self._not_done.set_tooltip_text("Mark as not done")
        self._not_done.add_css_class("flat")
        self._not_done.add_css_class("binary-not-done")
        self.append(self._done)
        self.append(self._not_done)
        self._done.connect("toggled", self._on_done)
        self._not_done.connect("toggled", self._on_not_done)

    def _on_done(self, button: Gtk.ToggleButton) -> None:
        if self._guard:
            return
        self._guard = True
        if button.get_active():
            self._not_done.set_active(False)
            result: bool | None = True
        else:
            result = None
        self._guard = False
        self._callback(result)

    def _on_not_done(self, button: Gtk.ToggleButton) -> None:
        if self._guard:
            return
        self._guard = True
        if button.get_active():
            self._done.set_active(False)
            result: bool | None = False
        else:
            result = None
        self._guard = False
        self._callback(result)

    def set_value(self, value: bool | None) -> None:
        self._guard = True
        self._done.set_active(value is True)
        self._not_done.set_active(value is False)
        self._guard = False


class NumericInput(Gtk.Box):
    def __init__(
        self,
        target: float | None,
        unit: str,
        callback: Callable[[float | None], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._callback = callback
        self._guard = False
        self.entry = Gtk.Entry()
        self.entry.set_width_chars(5)
        self.entry.set_max_width_chars(7)
        self.entry.set_placeholder_text("—")
        self.entry.set_alignment(1.0)
        self.entry.set_tooltip_text("Enter a value and press Enter")
        self.append(self.entry)
        if target is not None:
            suffix = f"/ {target:g} {unit}".strip()
        else:
            suffix = unit
        label = Gtk.Label(label=suffix)
        label.add_css_class("dim-label")
        label.add_css_class("target-label")
        self.append(label)
        self.entry.connect("activate", self._commit)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _controller: self._commit())
        self.entry.add_controller(focus)

    def _commit(self, *_args) -> None:
        if self._guard:
            return
        text = self.entry.get_text().strip()
        if not text:
            self.entry.remove_css_class("error")
            self._callback(None)
            return
        try:
            value = float(text)
        except ValueError:
            self.entry.add_css_class("error")
            self.entry.set_tooltip_text("Enter a number")
            return
        self.entry.remove_css_class("error")
        value = max(0.0, value)
        if value.is_integer():
            self.entry.set_text(str(int(value)))
        else:
            self.entry.set_text(f"{value:g}")
        self._callback(value)

    def set_value(self, value: float | None) -> None:
        self._guard = True
        self.entry.set_text("" if value is None else f"{value:g}")
        self._guard = False


class DurationInput(Gtk.Box):
    def __init__(
        self,
        target: float | None,
        callback: Callable[[float | None], None],
        target_label: str | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._callback = callback
        self._guard = False
        self.entry = Gtk.Entry()
        self.entry.set_width_chars(8)
        self.entry.set_max_width_chars(10)
        self.entry.set_placeholder_text("—")
        self.entry.set_alignment(1.0)
        self.entry.set_tooltip_text("Examples: 2h 30m, 2:30, or 150 minutes")
        self.append(self.entry)
        label = Gtk.Label(label=target_label or "minutes")
        label.add_css_class("dim-label")
        label.add_css_class("target-label")
        self.append(label)
        self._target = target
        self.entry.connect("activate", self._commit)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _controller: self._commit())
        self.entry.add_controller(focus)

    def _commit(self, *_args) -> None:
        if self._guard:
            return
        text = self.entry.get_text().strip()
        if not text:
            self.entry.remove_css_class("error")
            self._callback(None)
            return
        try:
            value = parse_duration_text(text)
        except ValueError:
            self.entry.add_css_class("error")
            self.entry.set_tooltip_text("Use formats like 2h 30m, 2:30, or 150")
            return
        self.entry.remove_css_class("error")
        if value is not None:
            self.entry.set_text(format_duration(value))
        self._callback(value)

    def set_value(self, value: float | None) -> None:
        self._guard = True
        self.entry.set_text("" if value is None else format_duration(value))
        self._guard = False


class SleepInput(Gtk.Box):
    def __init__(
        self,
        target: float | None,
        callback: Callable[[float | None, dict], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self._callback = callback
        self._guard = False
        self.bedtime = Gtk.Entry()
        self.bedtime.set_width_chars(6)
        self.bedtime.set_max_width_chars(6)
        self.bedtime.set_placeholder_text("23:00")
        self.bedtime.set_tooltip_text("Bedtime (HH:MM)")
        self.wake = Gtk.Entry()
        self.wake.set_width_chars(6)
        self.wake.set_max_width_chars(6)
        self.wake.set_placeholder_text("07:00")
        self.wake.set_tooltip_text("Wake time (HH:MM)")
        self.duration = Gtk.Label(label="—")
        self.duration.add_css_class("dim-label")
        self.duration.add_css_class("target-label")
        self.append(self.bedtime)
        self.append(self.wake)
        self.append(self.duration)
        if target:
            target_label = Gtk.Label(label=f"target {format_duration(target)}")
            target_label.add_css_class("dim-label")
            target_label.add_css_class("target-label")
            self.append(target_label)
        for entry in (self.bedtime, self.wake):
            entry.connect("activate", self._commit)
            focus = Gtk.EventControllerFocus()
            focus.connect("leave", lambda _controller: self._commit())
            entry.add_controller(focus)

    def _commit(self, *_args) -> None:
        if self._guard:
            return
        bedtime = self.bedtime.get_text().strip()
        wake = self.wake.get_text().strip()
        if not bedtime and not wake:
            self.bedtime.remove_css_class("error")
            self.wake.remove_css_class("error")
            self.duration.set_text("—")
            self._callback(None, {})
            return
        if not bedtime or not wake:
            self.bedtime.add_css_class("error")
            self.wake.add_css_class("error")
            return
        try:
            minutes = sleep_minutes(bedtime, wake)
        except ValueError:
            self.bedtime.add_css_class("error")
            self.wake.add_css_class("error")
            self.duration.set_text("—")
            return
        self.bedtime.remove_css_class("error")
        self.wake.remove_css_class("error")
        self.duration.set_text(format_duration(minutes))
        self._callback(minutes, {"bedtime": bedtime, "wake": wake})

    def set_value(self, value: float | None, meta: dict | None = None) -> None:
        self._guard = True
        meta = meta or {}
        self.bedtime.set_text(str(meta.get("bedtime", "")))
        self.wake.set_text(str(meta.get("wake", "")))
        if value is not None:
            self.duration.set_text(format_duration(value))
        else:
            self.duration.set_text("—")
        self._guard = False


class NoteButton(Gtk.MenuButton):
    def __init__(self, callback: Callable[[str], None], note: str = "") -> None:
        super().__init__()
        self._callback = callback
        self.set_icon_name("document-edit-symbolic")
        self.add_css_class("flat")
        self.set_tooltip_text("Add or edit a note")
        self._note = note
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(10)
        box.set_margin_end(10)
        self._entry = Gtk.Entry()
        self._entry.set_placeholder_text("Activity note")
        self._entry.set_width_chars(24)
        self._entry.set_text(note)
        save = Gtk.Button(label="Save note")
        save.add_css_class("suggested-action")
        box.append(self._entry)
        box.append(save)
        popover = Gtk.Popover()
        popover.set_child(box)
        self.set_popover(popover)
        save.connect("clicked", self._save)
        self._entry.connect("activate", self._save)
        self._update_class()

    def _save(self, *_args) -> None:
        self._note = self._entry.get_text().strip()
        self._callback(self._note)
        self._update_class()
        popover = self.get_popover()
        if popover:
            popover.popdown()

    def _update_class(self) -> None:
        if self._note:
            self.add_css_class("note-active")
        else:
            self.remove_css_class("note-active")

    def set_value(self, note: str) -> None:
        self._note = note
        self._entry.set_text(note)
        self._update_class()


class ActivityRow(Gtk.Box):
    def __init__(
        self,
        section: Section,
        activity: Activity,
        value: ActivityValue,
        score: ActivityScore | None,
        on_binary,
        on_numeric,
        on_sleep,
        on_note,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.add_css_class("activity-row")
        self.activity_id = activity.id
        self._points_label = Gtk.Label()
        self._points_label.add_css_class("points")
        self._points_label.set_xalign(1.0)
        self._points_label.set_width_chars(8)
        self._score = score

        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_hexpand(True)
        name = Gtk.Label(label=activity.name, xalign=0)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.add_css_class("activity-name")
        if activity.description:
            name.set_tooltip_text(activity.description)
        text.append(name)
        detail = self._detail_text(activity)
        if detail:
            detail_label = Gtk.Label(label=detail, xalign=0)
            detail_label.add_css_class("dim-label")
            detail_label.add_css_class("activity-detail")
            detail_label.set_ellipsize(Pango.EllipsizeMode.END)
            text.append(detail_label)
        self.append(text)

        self._note = NoteButton(lambda note: on_note(activity.id, note), value.note)
        self.append(self._note)

        if score and score.status in ("disabled", "not_scheduled"):
            status = Gtk.Label(label="Disabled" if score.status == "disabled" else "Not today")
            status.add_css_class("dim-label")
            status.add_css_class("target-label")
            self.append(status)
        else:
            if activity.method == "binary":
                self.input = BinaryInput(
                    lambda completed: on_binary(activity.id, completed)
                )
                self.input.set_value(value.completed)
            elif activity.input_kind == "sleep":
                self.input = SleepInput(
                    activity.target,
                    lambda minutes, meta: on_sleep(activity.id, minutes, meta),
                )
                self.input.set_value(value.value, value.meta)
            elif activity.method == "duration":
                self.input = DurationInput(
                    activity.target,
                    lambda minutes: on_numeric(activity.id, minutes),
                )
                self.input.set_value(value.value)
            else:
                self.input = NumericInput(
                    activity.target,
                    activity.unit,
                    lambda numeric: on_numeric(activity.id, numeric),
                )
                self.input.set_value(value.value)
            self.append(self.input)
            if (
                activity.method == "obligation"
                and value.completed is True
            ):
                task_badge = badge("task done", "complete")
                task_badge.set_tooltip_text(
                    "A queued obligation was completed for this day"
                )
                self.append(task_badge)

        self.append(self._points_label)
        self.update_score(score)

    def _detail_text(self, activity: Activity) -> str:
        if activity.method == "binary":
            return ""
        if activity.method == "proportional":
            return f"Target {activity.target:g} {activity.unit}".strip()
        if activity.method == "duration":
            interval = ""
            if activity.full_credit_min is not None or activity.full_credit_max is not None:
                low = format_duration(activity.full_credit_min) if activity.full_credit_min is not None else "—"
                high = format_duration(activity.full_credit_max) if activity.full_credit_max is not None else "—"
                interval = f" · full credit {low}–{high}"
            target = format_duration(activity.target) if activity.target else "—"
            return f"Target {target}{interval}"
        if activity.method == "obligation":
            return "Queued task or at least one hour"
        return ""

    def update_score(self, score: ActivityScore | None) -> None:
        self._score = score
        if score is None:
            self._points_label.set_text("")
            return
        if score.status in ("disabled", "not_scheduled"):
            self._points_label.set_text("")
        elif score.status == STATUS_MISSING:
            self._points_label.set_text(f"— / {score.available:g}")
            self.add_css_class("missing")
        else:
            self._points_label.set_text(f"{round(score.earned, 1):g} / {score.available:g}")
            self.remove_css_class("missing")


class SectionCard(Gtk.Box):
    def __init__(
        self,
        section: Section,
        section_score: SectionScore | None,
        values: dict[str, ActivityValue],
        on_binary,
        on_numeric,
        on_sleep,
        on_note,
        footer_widget: Gtk.Widget | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add_css_class("card")
        self.add_css_class("section-card")
        self._rows: dict[str, ActivityRow] = {}
        self._section = section
        self._footer: Gtk.Label | None = None
        self._progress = Gtk.ProgressBar()
        self._progress.add_css_class("section-progress")
        self._score_label = Gtk.Label()
        self._score_label.add_css_class("section-score")
        self._score_label.set_xalign(1.0)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.append(ColorDot(section.color, 12))
        title = Gtk.Label(label=section.name, xalign=0)
        title.add_css_class("section-title")
        title.set_hexpand(True)
        header.append(title)
        header.append(self._score_label)
        self.append(header)
        self.append(self._progress)

        if not section.enabled:
            disabled = Gtk.Label(label="This section is disabled.", xalign=0)
            disabled.add_css_class("dim-label")
            self.append(disabled)
        else:
            scores = {
                item.activity_id: item
                for item in (section_score.activities if section_score else [])
            }
            visible = 0
            for activity in section.activities:
                if not activity.enabled:
                    continue
                row_score = scores.get(activity.id)
                if row_score and row_score.status == "not_scheduled":
                    continue
                row = ActivityRow(
                    section,
                    activity,
                    values.get(activity.id) or ActivityValue(),
                    row_score,
                    on_binary,
                    on_numeric,
                    on_sleep,
                    on_note,
                )
                self._rows[activity.id] = row
                self.append(row)
                visible += 1
            if visible == 0:
                empty = Gtk.Label(label="No activities are scheduled today.", xalign=0)
                empty.add_css_class("dim-label")
                self.append(empty)

        self._footer = self._make_footer(section, section_score)
        if self._footer:
            self.append(self._footer)
        if footer_widget:
            self.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
            self.append(footer_widget)
        self.update_score(section_score)

    def _make_footer(
        self, section: Section, section_score: SectionScore | None
    ) -> Gtk.Label | None:
        metric = {
            "study": ("study_minutes", "Focused"),
            "sleep": ("sleep_minutes", "Sleep"),
            "exercise": ("exercise_reps", "Repetitions"),
        }.get(section.role)
        if not metric:
            return None
        metric_name, label_text = metric
        target = sum(
            float(activity.target or 0)
            for activity in section.activities
            if activity.metric == metric_name and activity.enabled
        )
        if target <= 0:
            return None
        actual = None
        if section_score:
            values = []
            activity_by_id = {activity.id: activity for activity in section.activities}
            for item in section_score.activities:
                activity = activity_by_id.get(item.activity_id)
                if (
                    activity
                    and activity.metric == metric_name
                    and item.status == "recorded"
                    and item.actual is not None
                ):
                    values.append(float(item.actual))
            actual = sum(values) if values else None
        if section.role == "exercise":
            text = (
                f"{label_text}: {actual:g} / {target:g} reps"
                if actual is not None
                else f"{label_text}: not recorded / {target:g} reps"
            )
        else:
            text = (
                f"{label_text}: {format_duration(actual)} / {format_duration(target)}"
                if actual is not None
                else f"{label_text}: not recorded / {format_duration(target)}"
            )
        label = Gtk.Label(label=text, xalign=0)
        label.add_css_class("section-footer")
        return label

    def update_score(self, section_score: SectionScore | None) -> None:
        if not section_score:
            self._score_label.set_text("—")
            self._progress.set_fraction(0)
            return
        if section_score.available <= 0:
            self._score_label.set_text("—")
            self._progress.set_fraction(0)
        else:
            self._score_label.set_text(
                f"{section_score.earned:.1f} / {section_score.available:g}"
            )
            self._progress.set_fraction(
                max(0.0, min(1.0, section_score.earned / section_score.available))
            )
            if section_score.earned >= section_score.available - 0.001:
                self._progress.add_css_class("complete")
            else:
                self._progress.remove_css_class("complete")
        scores = {item.activity_id: item for item in section_score.activities}
        for activity_id, row in self._rows.items():
            row.update_score(scores.get(activity_id))
        if self._footer:
            new_footer = self._make_footer(self._section, section_score)
            if new_footer:
                self._footer.set_text(new_footer.get_text())


class TaskQueue(Gtk.Box):
    def __init__(
        self,
        tasks,
        on_add,
        on_complete,
        on_delete,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        title = Gtk.Label(label="Obligation queue", xalign=0)
        title.add_css_class("subsection-title")
        self.append(title)
        hint = Gtk.Label(
            label="Completing a task awards the obligation points once for the selected day.",
            xalign=0,
            wrap=True,
        )
        hint.add_css_class("dim-label")
        hint.add_css_class("activity-detail")
        self.append(hint)
        if not tasks:
            empty = Gtk.Label(label="No queued tasks.", xalign=0)
            empty.add_css_class("dim-label")
            self.append(empty)
        for task in tasks:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            title_label = Gtk.Label(label=task.title, xalign=0)
            title_label.set_hexpand(True)
            title_label.set_ellipsize(Pango.EllipsizeMode.END)
            row.append(title_label)
            done = Gtk.Button()
            done.set_icon_name("object-select-symbolic")
            done.add_css_class("flat")
            done.set_tooltip_text("Complete this task for the selected day")
            delete = Gtk.Button()
            delete.set_icon_name("user-trash-symbolic")
            delete.add_css_class("flat")
            delete.set_tooltip_text("Delete queued task")
            row.append(done)
            row.append(delete)
            self.append(row)
            done.connect("clicked", lambda _button, task_id=task.id: on_complete(task_id))
            delete.connect(
                "clicked", lambda _button, task_id=task.id: on_delete(task_id)
            )
        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._entry = Gtk.Entry()
        self._entry.set_placeholder_text("Add a queued task")
        self._entry.set_hexpand(True)
        add = Gtk.Button()
        add.set_icon_name("list-add-symbolic")
        add.add_css_class("flat")
        add.set_tooltip_text("Add task")
        add_row.append(self._entry)
        add_row.append(add)
        self.append(add_row)
        add.connect("clicked", lambda _button: self._add(on_add))
        self._entry.connect("activate", lambda _entry: self._add(on_add))

    def _add(self, on_add) -> None:
        title = self._entry.get_text().strip()
        if title:
            on_add(title)
            self._entry.set_text("")


class SummaryTile(Gtk.Box):
    def __init__(self, title: str, value: str = "—", subtitle: str = "") -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.add_css_class("card")
        self.add_css_class("summary-tile")
        heading = Gtk.Label(label=title, xalign=0)
        heading.add_css_class("dim-label")
        heading.add_css_class("summary-title")
        self._value = Gtk.Label(label=value, xalign=0)
        self._value.add_css_class("summary-value")
        self._subtitle = Gtk.Label(label=subtitle, xalign=0)
        self._subtitle.add_css_class("dim-label")
        self._subtitle.add_css_class("summary-subtitle")
        self._subtitle.set_wrap(True)
        self.append(heading)
        self.append(self._value)
        self.append(self._subtitle)

    def set_value(self, value: str, subtitle: str | None = None) -> None:
        self._value.set_text(value)
        if subtitle is not None:
            self._subtitle.set_text(subtitle)


class ProgressRow(Gtk.Box):
    def __init__(self, name: str, value: float, detail: str) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._name = Gtk.Label(label=name, xalign=0)
        self._name.set_hexpand(True)
        self._name.set_ellipsize(Pango.EllipsizeMode.END)
        self._detail = Gtk.Label(label=detail, xalign=1)
        self._detail.add_css_class("dim-label")
        self._detail.add_css_class("target-label")
        header.append(self._name)
        header.append(self._detail)
        self.append(header)
        self._bar = Gtk.ProgressBar()
        self._bar.set_fraction(max(0.0, min(1.0, value)))
        self._bar.add_css_class("thin-progress")
        self.append(self._bar)


def empty_state(icon: str, title: str, description: str) -> Adw.StatusPage:
    page = Adw.StatusPage()
    page.set_icon_name(icon)
    page.set_title(title)
    page.set_description(description)
    page.set_vexpand(True)
    return page

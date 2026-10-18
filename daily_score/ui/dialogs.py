from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from daily_score.core.ids import unique_id
from daily_score.core.models import Activity, Section

METHOD_LABELS = ["Binary", "Percentage of target", "Duration target", "Obligation"]
METHOD_VALUES = ["binary", "proportional", "duration", "obligation"]
INPUT_LABELS = [
    "Done / not done",
    "Repetitions",
    "Minutes",
    "Bedtime and wake time",
    "Obligation",
]
INPUT_VALUES = ["toggle", "reps", "minutes", "sleep", "obligation"]
DAY_LABELS = ["M", "T", "W", "T", "F", "S", "S"]


def _select_index(values: list[str], value: str) -> int:
    try:
        return values.index(value)
    except ValueError:
        return 0


class ActivityEditorDialog(Adw.Window):
    def __init__(
        self,
        parent,
        section: Section,
        activity: Activity,
        is_new: bool,
        existing_ids: set[str],
        callback: Callable[[Activity], None],
    ) -> None:
        super().__init__()
        self.section = section
        self.activity = activity
        self.is_new = is_new
        self.existing_ids = existing_ids
        self.callback = callback
        self._guard = False
        self.set_title("Add activity" if is_new else "Edit activity")
        self.set_modal(True)
        self.set_transient_for(parent)
        self.set_default_size(720, 760)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        cancel = Gtk.Button(label="Cancel")
        save = Gtk.Button(label="Save activity")
        save.add_css_class("suggested-action")
        header.pack_start(cancel)
        header.pack_end(save)
        toolbar.add_top_bar(header)
        self.set_content(toolbar)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.banner = Adw.Banner()
        self.banner.set_revealed(False)
        content.append(self.banner)
        page = Adw.PreferencesPage()
        content.append(page)
        toolbar.set_content(content)

        details = Adw.PreferencesGroup(title=f"Activity in {section.name}")
        self.name_row = Adw.EntryRow(title="Name")
        self.name_row.set_text(activity.name)
        self.description_row = Adw.EntryRow(title="Description")
        self.description_row.set_text(activity.description)
        details.add(self.name_row)
        details.add(self.description_row)
        page.add(details)

        scoring = Adw.PreferencesGroup(title="Scoring")
        self.method_row = Adw.ComboRow(title="Method")
        self.method_row.set_model(Gtk.StringList.new(METHOD_LABELS))
        self.method_row.set_selected(_select_index(METHOD_VALUES, activity.method))
        self.input_row = Adw.ComboRow(title="Input")
        self.input_row.set_model(Gtk.StringList.new(INPUT_LABELS))
        self.input_row.set_selected(_select_index(INPUT_VALUES, activity.input_kind))
        self.points_row = Adw.SpinRow.new_with_range(0, 1000, 1)
        self.points_row.set_digits(2)
        self.points_row.set_title("Maximum points")
        self.points_row.set_value(float(activity.points))
        self.target_row = Adw.SpinRow.new_with_range(0, 100000, 1)
        self.target_row.set_digits(2)
        self.target_row.set_title("Target")
        self.target_row.set_subtitle(
            "Minutes for duration, repetitions for percentage scoring"
        )
        self.target_row.set_value(float(activity.target or 0))
        self.unit_row = Adw.EntryRow(title="Unit")
        self.unit_row.set_text(activity.unit)
        self.metric_row = Adw.EntryRow(title="Analytics metric (optional)")
        self.metric_row.set_text(activity.metric)
        self.minimum_row = Adw.SpinRow.new_with_range(0, 100000, 1)
        self.minimum_row.set_digits(2)
        self.minimum_row.set_title("Full-credit minimum")
        self.minimum_row.set_subtitle("Minutes; 0 disables the interval")
        self.minimum_row.set_value(float(activity.full_credit_min or 0))
        self.maximum_row = Adw.SpinRow.new_with_range(0, 100000, 1)
        self.maximum_row.set_digits(2)
        self.maximum_row.set_title("Full-credit maximum")
        self.maximum_row.set_subtitle("Minutes; 0 disables the interval")
        self.maximum_row.set_value(float(activity.full_credit_max or 0))
        for row in (
            self.method_row,
            self.input_row,
            self.points_row,
            self.target_row,
            self.unit_row,
            self.metric_row,
            self.minimum_row,
            self.maximum_row,
        ):
            scoring.add(row)
        page.add(scoring)

        schedule_group = Adw.PreferencesGroup(title="Schedule and availability")
        schedule_row = Adw.ActionRow(title="Days")
        schedule_row.set_subtitle("Choose at least one day")
        days_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        self.day_buttons: list[Gtk.ToggleButton] = []
        for index, label in enumerate(DAY_LABELS):
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("flat")
            button.set_active(index in activity.schedule)
            self.day_buttons.append(button)
            days_box.append(button)
        schedule_row.add_suffix(days_box)
        self.enabled_row = Adw.SwitchRow(title="Enabled")
        self.enabled_row.set_active(activity.enabled)
        schedule_group.add(schedule_row)
        schedule_group.add(self.enabled_row)
        page.add(schedule_group)

        cancel.connect("clicked", lambda _button: self.close())
        save.connect("clicked", lambda _button: self._save())
        self.method_row.connect("notify::selected", self._on_method_changed)
        self.input_row.connect("notify::selected", lambda *_args: self._update_rows())
        self._update_rows()

    def _on_method_changed(self, *_args) -> None:
        if self._guard:
            return
        method = METHOD_VALUES[self.method_row.get_selected()]
        if method == "binary":
            self.input_row.set_selected(0)
        elif method == "proportional":
            self.input_row.set_selected(1)
        elif method == "duration":
            if INPUT_VALUES[self.input_row.get_selected()] != "sleep":
                self.input_row.set_selected(2)
        else:
            self.input_row.set_selected(4)
        self._update_rows()

    def _update_rows(self) -> None:
        method = METHOD_VALUES[self.method_row.get_selected()]
        input_kind = INPUT_VALUES[self.input_row.get_selected()]
        self.target_row.set_sensitive(method != "binary")
        self.minimum_row.set_sensitive(method == "duration")
        self.maximum_row.set_sensitive(method == "duration")
        if method == "duration":
            self.target_row.set_subtitle(
                "Minutes; use bedtime/wake input for automatic duration"
            )
        elif method == "proportional":
            self.target_row.set_subtitle(
                "Repetitions or minutes, depending on the input type"
            )
        elif method == "obligation":
            self.target_row.set_subtitle(
                "Minutes required for full obligation credit"
            )
        if input_kind == "sleep" and method != "duration":
            self.input_row.set_selected(2)

    def _save(self) -> None:
        name = self.name_row.get_text().strip()
        if not name:
            self._error("Activity name is required.")
            return
        method = METHOD_VALUES[self.method_row.get_selected()]
        input_kind = INPUT_VALUES[self.input_row.get_selected()]
        points = float(self.points_row.get_value())
        target_value = float(self.target_row.get_value())
        target = target_value if target_value > 0 else None
        minimum_value = float(self.minimum_row.get_value())
        maximum_value = float(self.maximum_row.get_value())
        minimum = minimum_value if minimum_value > 0 else None
        maximum = maximum_value if maximum_value > 0 else None
        schedule = [
            index
            for index, button in enumerate(self.day_buttons)
            if button.get_active()
        ]
        if not schedule:
            self._error("Choose at least one scheduled day.")
            return
        if method != "binary" and (target is None or target <= 0):
            self._error("A target greater than zero is required for this method.")
            return
        if method == "binary" and input_kind != "toggle":
            self._error("Binary activities must use the done / not done input.")
            return
        if method == "proportional" and input_kind not in ("reps", "minutes"):
            self._error("Percentage scoring needs repetitions or minutes.")
            return
        if method == "duration" and input_kind not in ("minutes", "sleep"):
            self._error("Duration scoring needs minutes or sleep times.")
            return
        if method == "obligation" and input_kind != "obligation":
            self._error("Obligation scoring needs the obligation input.")
            return
        if minimum is not None and maximum is not None and minimum > maximum:
            self._error("Full-credit minimum cannot exceed the maximum.")
            return
        if not self.activity.id:
            activity_id = unique_id(name, self.existing_ids, "activity")
        else:
            activity_id = self.activity.id
        activity = Activity(
            id=activity_id,
            name=name,
            description=self.description_row.get_text().strip(),
            method=method,
            points=points,
            target=target,
            unit=self.unit_row.get_text().strip(),
            input_kind=input_kind,
            full_credit_min=minimum,
            full_credit_max=maximum,
            schedule=schedule,
            enabled=self.enabled_row.get_active(),
            metric=self.metric_row.get_text().strip(),
            extra=dict(self.activity.extra),
        )
        self.callback(activity)
        self.close()

    def _error(self, message: str) -> None:
        self.banner.set_title(message)
        self.banner.set_revealed(True)

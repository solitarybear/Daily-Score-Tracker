from __future__ import annotations

from datetime import date
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from daily_score import APP_NAME, APP_VERSION
from daily_score.core.dates import (
    format_display_date,
    logical_date,
)
from daily_score.core.ids import unique_id
from daily_score.core.models import (
    DATE_FORMATS,
    TIME_FORMATS,
    UNITS,
    Activity,
    AppConfig,
    Section,
)
from daily_score.core.scoring import score_day
from daily_score.core.validation import validate_config
from daily_score.data.backup import (
    backup_database,
    export_csv,
    export_json,
    restore_database,
)
from daily_score.data.repository import Repository
from daily_score.ui.dialogs import ActivityEditorDialog
from daily_score.ui.widgets import ColorDot, badge

SECTION_COLORS = [
    "#3584e4",
    "#9141ac",
    "#e66100",
    "#26a269",
    "#e5a50a",
    "#c061cb",
    "#5e5c64",
    "#c01c28",
]

METHOD_NAMES = {
    "binary": "Binary",
    "proportional": "Percentage",
    "duration": "Duration",
    "obligation": "Obligation",
}


class SettingsWindow(Adw.Window):
    def __init__(
        self,
        parent,
        repo: Repository,
        on_config_changed,
        on_theme_changed,
    ) -> None:
        super().__init__()
        self.repo = repo
        self._on_config_changed = on_config_changed
        self._theme_callback = on_theme_changed
        self.draft = repo.active_config().clone()
        self._guard = False
        self.set_title("Settings")
        self.set_transient_for(parent)
        self.set_modal(False)
        self.set_default_size(1040, 840)
        self.set_size_request(820, 620)

        self.stack = Adw.ViewStack()
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        switcher = Adw.ViewSwitcher()
        switcher.set_stack(self.stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        header.pack_start(switcher)
        self.save_button = Gtk.Button(label="Publish changes")
        self.save_button.add_css_class("suggested-action")
        reset_button = Gtk.Button(label="Reset")
        reset_button.add_css_class("flat")
        header.pack_end(self.save_button)
        header.pack_end(reset_button)
        toolbar.add_top_bar(header)
        toolbar.set_content(self.stack)
        self.toasts = Adw.ToastOverlay()
        self.toasts.set_child(toolbar)
        self.set_content(self.toasts)

        self.general_page, self.general_box = self._make_page(
            "General", "general", "emblem-system-symbolic"
        )
        self.scoring_page, self.scoring_box = self._make_page(
            "Scoring", "scoring", "view-list-bullet-symbolic"
        )
        self.data_page, self.data_box = self._make_page(
            "Data", "data", "drive-harddisk-symbolic"
        )
        self.about_page, self.about_box = self._make_page(
            "About", "about", "help-about-symbolic"
        )
        self._build_general()
        self._build_scoring()
        self._build_data()
        self._build_about()
        self._refresh_all()

        self.save_button.connect("clicked", lambda _button: self._publish())
        reset_button.connect("clicked", lambda _button: self._reset())

    def _make_page(self, title: str, name: str, icon: str):
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(1080)
        clamp.set_tightening_threshold(820)
        clamp.set_margin_top(22)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(22)
        clamp.set_margin_end(22)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        clamp.set_child(box)
        scroller.set_child(clamp)
        self.stack.add_titled_with_icon(scroller, name, title, icon)
        return scroller, box

    def _toast(self, message: str) -> None:
        self.toasts.add_toast(Adw.Toast.new(message))

    def _alert(self, title: str, body: str) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_title(title)
        dialog.set_body(body)
        dialog.add_response("close", "Close")
        dialog.present(self)

    def _confirm(self, title: str, body: str, callback, destructive: bool = False) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_title(title)
        dialog.set_body(body)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("confirm", "Continue")
        dialog.set_response_appearance(
            "confirm",
            Adw.ResponseAppearance.DESTRUCTIVE
            if destructive
            else Adw.ResponseAppearance.SUGGESTED,
        )
        dialog.set_default_response("cancel")

        def on_response(dialog, result) -> None:
            try:
                response = dialog.choose_finish(result)
            except GLib.Error:
                return
            if response == "confirm":
                callback()

        dialog.choose(self, None, on_response)

    def _build_general(self) -> None:
        intro = Gtk.Label(
            label="General settings apply to the whole app. Publish changes to create a new scoring version.",
            xalign=0,
            wrap=True,
        )
        intro.add_css_class("dim-label")
        self.general_box.append(intro)

        group = Adw.PreferencesGroup(title="Day and display")
        self.boundary_row = Adw.EntryRow(title="Day starts at")
        self.boundary_row.set_text(self.draft.day_boundary)
        self.date_format_row = Adw.ComboRow(title="Date format")
        self.date_format_row.set_model(Gtk.StringList.new(list(DATE_FORMATS)))
        self.time_format_row = Adw.ComboRow(title="Time format")
        self.time_format_row.set_model(Gtk.StringList.new(list(TIME_FORMATS)))
        self.units_row = Adw.ComboRow(title="Units")
        self.units_row.set_model(Gtk.StringList.new(list(UNITS)))
        self.theme_row = Adw.ComboRow(title="Theme")
        self.theme_row.set_model(
            Gtk.StringList.new(["Follow system", "Light", "Dark"])
        )
        for row in (
            self.boundary_row,
            self.date_format_row,
            self.time_format_row,
            self.units_row,
            self.theme_row,
        ):
            group.add(row)
        self.general_box.append(group)

        note = Gtk.Label(
            label="The scoring day can start after midnight, for example 04:00. "
            "Date and unit preferences are stored with each scoring version.",
            xalign=0,
            wrap=True,
        )
        note.add_css_class("dim-label")
        note.add_css_class("muted-small")
        self.general_box.append(note)

        self.boundary_row.connect("changed", self._on_boundary_changed)
        self.date_format_row.connect(
            "notify::selected", self._on_date_format_changed
        )
        self.time_format_row.connect(
            "notify::selected", self._on_time_format_changed
        )
        self.units_row.connect("notify::selected", self._on_units_changed)
        self.theme_row.connect("notify::selected", self._on_theme_changed)
        theme = self.repo.get_preference("theme", "system")
        self.theme_row.set_selected({"system": 0, "light": 1, "dark": 2}.get(theme, 0))

    def _on_boundary_changed(self, *_args) -> None:
        if self._guard:
            return
        self.draft.day_boundary = self.boundary_row.get_text().strip()

    def _on_date_format_changed(self, *_args) -> None:
        if self._guard:
            return
        index = self.date_format_row.get_selected()
        self.draft.date_format = list(DATE_FORMATS)[index]

    def _on_time_format_changed(self, *_args) -> None:
        if self._guard:
            return
        index = self.time_format_row.get_selected()
        self.draft.time_format = TIME_FORMATS[index]

    def _on_units_changed(self, *_args) -> None:
        if self._guard:
            return
        index = self.units_row.get_selected()
        self.draft.units = UNITS[index]

    def _on_theme_changed(self, *_args) -> None:
        index = self.theme_row.get_selected()
        name = ["system", "light", "dark"][index]
        self.repo.set_preference("theme", name)
        self._theme_callback(name)

    def _build_scoring(self) -> None:
        intro = Gtk.Label(
            label="Section weights must total 100. Activity points must match their section weight. "
            "Use Scale weights or Distribute points to rebalance explicitly; nothing is normalized automatically.",
            xalign=0,
            wrap=True,
        )
        intro.add_css_class("dim-label")
        self.scoring_box.append(intro)

        budget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        budget.add_css_class("card")
        budget.add_css_class("settings-card")
        budget_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        budget_title = Gtk.Label(label="Weight budget", xalign=0)
        budget_title.add_css_class("settings-card-title")
        budget_title.set_hexpand(True)
        self.weight_total = Gtk.Label(label="")
        self.weight_total.add_css_class("weight-total")
        budget_header.append(budget_title)
        budget_header.append(self.weight_total)
        budget.append(budget_header)
        self.weight_bar = Gtk.ProgressBar()
        self.weight_bar.add_css_class("thin-progress")
        budget.append(self.weight_bar)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        add_section = Gtk.Button(label="Add section")
        add_section.add_css_class("flat")
        add_section.connect("clicked", lambda _button: self._add_section())
        scale = Gtk.Button(label="Scale weights to 100")
        scale.add_css_class("flat")
        scale.connect("clicked", lambda _button: self._scale_weights())
        actions.append(add_section)
        actions.append(scale)
        budget.append(actions)
        self.scoring_box.append(budget)

        self.validation_card = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=3
        )
        self.validation_card.add_css_class("card")
        self.validation_card.add_css_class("settings-card")
        self.validation_label = Gtk.Label(xalign=0, wrap=True)
        self.validation_card.append(self.validation_label)
        self.scoring_box.append(self.validation_card)

        self.sections_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._allocation_labels = {}
        self.scoring_box.append(self.sections_box)
        self._refresh_scoring()

    def _add_section(self) -> None:
        existing = {section.id for section in self.draft.sections}
        section = Section(
            id=unique_id("new_section", existing, "section"),
            name="New section",
            weight=0,
            color=SECTION_COLORS[len(self.draft.sections) % len(SECTION_COLORS)],
            activities=[],
        )
        self.draft.sections.append(section)
        self._refresh_scoring()
        self._toast("Section added. Set its weight and add activities.")

    def _scale_weights(self) -> None:
        total = self.draft.total_weight()
        if abs(total - 100.0) <= 0.01:
            self._toast("Section weights already total 100.")
            return

        def apply() -> None:
            source_total = self.draft.total_weight()
            if source_total <= 0:
                share = 100.0 / max(1, len(self.draft.sections))
                for section in self.draft.sections:
                    section.weight = share
            else:
                factor = 100.0 / source_total
                for section in self.draft.sections:
                    old_weight = section.weight
                    new_weight = round(old_weight * factor, 2)
                    if old_weight > 0 and section.activities:
                        for activity in section.activities:
                            activity.points = round(activity.points * factor, 2)
                    elif section.activities:
                        self._distribute_section_points(section, new_weight)
                    section.weight = new_weight
            difference = round(100.0 - self.draft.total_weight(), 2)
            if self.draft.sections:
                self.draft.sections[-1].weight = round(
                    self.draft.sections[-1].weight + difference, 2
                )
            for section in self.draft.sections:
                if section.activities:
                    activity_difference = round(
                        section.weight
                        - sum(activity.points for activity in section.activities),
                        2,
                    )
                    section.activities[-1].points = round(
                        section.activities[-1].points + activity_difference, 2
                    )
            self._refresh_scoring()

        self._confirm(
            "Scale weights to 100?",
            "Section weights and activity points will be scaled proportionally so the total is 100.",
            apply,
        )

    def _refresh_scoring(self) -> None:
        if hasattr(self, "_allocation_labels"):
            self._allocation_labels.clear()
        while self.sections_box.get_first_child():
            self.sections_box.remove(self.sections_box.get_first_child())
        for section in self.draft.sections:
            self.sections_box.append(self._build_section_card(section))
        self._refresh_validation()

    def _build_section_card(self, section: Section) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.add_css_class("card")
        card.add_css_class("settings-card")
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.append(ColorDot(section.color, 12))
        color_button = Gtk.ColorButton()
        color_button.set_use_alpha(False)
        rgba = Gdk.RGBA()
        rgba.parse(section.color)
        color_button.set_rgba(rgba)
        color_button.set_tooltip_text("Section color")
        color_button.add_css_class("flat")
        header.append(color_button)

        name_entry = Gtk.Entry()
        name_entry.set_text(section.name)
        name_entry.set_width_chars(18)
        name_entry.set_hexpand(True)
        name_entry.set_tooltip_text("Section name")
        header.append(name_entry)

        weight_spin = Gtk.SpinButton.new_with_range(0, 100, 0.5)
        weight_spin.set_digits(2)
        weight_spin.set_value(section.weight)
        weight_spin.set_tooltip_text("Section weight")
        header.append(weight_spin)

        enabled = Gtk.Switch()
        enabled.set_active(section.enabled)
        enabled.set_tooltip_text("Enable or disable this section")
        header.append(enabled)

        up = Gtk.Button()
        up.set_icon_name("go-up-symbolic")
        up.add_css_class("flat")
        up.set_tooltip_text("Move section up")
        down = Gtk.Button()
        down.set_icon_name("go-down-symbolic")
        down.add_css_class("flat")
        down.set_tooltip_text("Move section down")
        delete = Gtk.Button()
        delete.set_icon_name("user-trash-symbolic")
        delete.add_css_class("flat")
        delete.set_tooltip_text("Delete section")
        header.append(up)
        header.append(down)
        header.append(delete)
        card.append(header)

        allocation = Gtk.Label(xalign=0)
        allocation.add_css_class("muted-small")
        self._allocation_labels[section.id] = allocation
        card.append(allocation)

        activity_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card.append(activity_box)
        if not section.activities:
            empty = Gtk.Label(label="No activities yet.", xalign=0)
            empty.add_css_class("dim-label")
            activity_box.append(empty)
        for activity in section.activities:
            activity_box.append(
                self._build_activity_row(section, activity)
            )

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        add_activity = Gtk.Button(label="Add activity")
        add_activity.add_css_class("flat")
        distribute = Gtk.Button(label="Distribute points")
        distribute.add_css_class("flat")
        footer.append(add_activity)
        footer.append(distribute)
        card.append(footer)

        def update_allocation() -> None:
            allocated = section.allocated_points()
            allocation.set_text(
                f"Allocated {allocated:g} / {section.weight:g} points"
            )
            if abs(allocated - section.weight) <= 0.01:
                allocation.remove_css_class("entry-error")
            else:
                allocation.add_css_class("entry-error")
            self._refresh_validation()

        name_entry.connect(
            "changed",
            lambda entry: self._set_section_name(section, entry.get_text()),
        )
        weight_spin.connect(
            "value-changed",
            lambda spin: self._set_section_weight(section, spin.get_value(), update_allocation),
        )
        enabled.connect(
            "notify::active",
            lambda switch, _param: self._set_section_enabled(
                section, switch.get_active()
            ),
        )
        color_button.connect(
            "color-set",
            lambda button: self._set_section_color(section, button),
        )
        up.connect(
            "clicked", lambda _button: self._move_section(section, -1)
        )
        down.connect(
            "clicked", lambda _button: self._move_section(section, 1)
        )
        delete.connect(
            "clicked", lambda _button: self._delete_section(section)
        )
        add_activity.connect(
            "clicked", lambda _button: self._add_activity(section)
        )
        distribute.connect(
            "clicked", lambda _button: self._distribute_dialog(section)
        )
        update_allocation()
        return card

    def _build_activity_row(self, section: Section, activity: Activity) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.add_css_class("activity-row")
        name = Gtk.Label(label=activity.name, xalign=0)
        name.set_hexpand(True)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.set_tooltip_text(activity.description or activity.name)
        method = Gtk.Label(label=METHOD_NAMES.get(activity.method, activity.method))
        method.add_css_class("dim-label")
        method.add_css_class("muted-small")
        points = Gtk.SpinButton.new_with_range(0, 1000, 0.5)
        points.set_digits(2)
        points.set_value(activity.points)
        points.set_tooltip_text("Activity points")
        points.set_width_chars(5)
        edit = Gtk.Button()
        edit.set_icon_name("document-edit-symbolic")
        edit.add_css_class("flat")
        edit.set_tooltip_text("Edit activity")
        up = Gtk.Button()
        up.set_icon_name("go-up-symbolic")
        up.add_css_class("flat")
        up.set_tooltip_text("Move activity up")
        down = Gtk.Button()
        down.set_icon_name("go-down-symbolic")
        down.add_css_class("flat")
        down.set_tooltip_text("Move activity down")
        delete = Gtk.Button()
        delete.set_icon_name("user-trash-symbolic")
        delete.add_css_class("flat")
        delete.set_tooltip_text("Delete activity")
        row.append(name)
        row.append(method)
        row.append(points)
        row.append(edit)
        row.append(up)
        row.append(down)
        row.append(delete)
        if not activity.enabled:
            row.append(badge("Disabled", "neutral"))
        points.connect(
            "value-changed",
            lambda spin: self._set_activity_points(
                section, activity, spin.get_value()
            ),
        )
        edit.connect(
            "clicked", lambda _button: self._edit_activity(section, activity)
        )
        up.connect(
            "clicked", lambda _button: self._move_activity(section, activity, -1)
        )
        down.connect(
            "clicked", lambda _button: self._move_activity(section, activity, 1)
        )
        delete.connect(
            "clicked", lambda _button: self._delete_activity(section, activity)
        )
        return row

    def _set_section_name(self, section: Section, name: str) -> None:
        section.name = name

    def _set_section_weight(self, section: Section, weight: float, update) -> None:
        section.weight = round(weight, 2)
        update()

    def _set_section_enabled(self, section: Section, enabled: bool) -> None:
        section.enabled = enabled
        self._refresh_validation()

    def _set_section_color(self, section: Section, button: Gtk.ColorButton) -> None:
        rgba = button.get_rgba()
        section.color = "#{:02x}{:02x}{:02x}".format(
            round(rgba.red * 255),
            round(rgba.green * 255),
            round(rgba.blue * 255),
        )

    def _set_activity_points(
        self, section: Section, activity: Activity, points: float
    ) -> None:
        activity.points = round(points, 2)
        label = self._allocation_labels.get(section.id)
        if label:
            allocated = section.allocated_points()
            label.set_text(f"Allocated {allocated:g} / {section.weight:g} points")
            if abs(allocated - section.weight) <= 0.01:
                label.remove_css_class("entry-error")
            else:
                label.add_css_class("entry-error")
        self._refresh_validation()

    def _move_section(self, section: Section, offset: int) -> None:
        index = self.draft.sections.index(section)
        target = index + offset
        if 0 <= target < len(self.draft.sections):
            self.draft.sections[index], self.draft.sections[target] = (
                self.draft.sections[target],
                self.draft.sections[index],
            )
            self._refresh_scoring()

    def _move_activity(self, section: Section, activity: Activity, offset: int) -> None:
        index = section.activities.index(activity)
        target = index + offset
        if 0 <= target < len(section.activities):
            section.activities[index], section.activities[target] = (
                section.activities[target],
                section.activities[index],
            )
            self._refresh_scoring()

    def _delete_section(self, section: Section) -> None:
        def remove() -> None:
            self.draft.sections.remove(section)
            self._refresh_scoring()

        self._confirm(
            "Delete section?",
            f"Delete '{section.name}' from the scoring configuration? "
            "Past days keep their saved scoring version.",
            remove,
            destructive=True,
        )

    def _delete_activity(self, section: Section, activity: Activity) -> None:
        def remove() -> None:
            section.activities.remove(activity)
            self._refresh_scoring()

        self._confirm(
            "Delete activity?",
            f"Delete '{activity.name}' from '{section.name}'? "
            "Past days keep their saved scoring version.",
            remove,
            destructive=True,
        )

    def _add_activity(self, section: Section) -> None:
        existing = {item.id for item in self._all_activities()}
        placeholder = Activity(
            id="",
            name="",
            method="binary",
            points=0,
            schedule=[0, 1, 2, 3, 4, 5, 6],
        )
        dialog = ActivityEditorDialog(
            self,
            section,
            placeholder,
            True,
            existing,
            lambda activity: self._activity_saved(section, activity, None),
        )
        dialog.present()

    def _edit_activity(self, section: Section, activity: Activity) -> None:
        existing = {item.id for item in self._all_activities()}
        dialog = ActivityEditorDialog(
            self,
            section,
            Activity.from_dict(activity.to_dict()),
            False,
            existing,
            lambda updated: self._activity_saved(section, updated, activity),
        )
        dialog.present()

    def _activity_saved(
        self,
        section: Section,
        activity: Activity,
        existing: Activity | None,
    ) -> None:
        if existing is None:
            section.activities.append(activity)
        else:
            index = section.activities.index(existing)
            section.activities[index] = activity
        self._refresh_scoring()
        self._toast("Activity saved. Review the section allocation before publishing.")

    def _all_activities(self):
        return [activity for _, activity in self.draft.all_activities()]

    def _distribute_dialog(self, section: Section) -> None:
        if not section.activities:
            self._toast("Add at least one activity first.")
            return

        def apply() -> None:
            self._distribute_section_points(section, section.weight)
            self._refresh_scoring()

        self._confirm(
            "Distribute section points?",
            f"Distribute {section.weight:g} points across the activities in '{section.name}'? "
            "Duration and percentage activities are weighted by their targets; binary activities share the remainder equally.",
            apply,
        )

    def _distribute_section_points(self, section: Section, total_points: float) -> None:
        activities = section.activities
        if not activities:
            return
        target_values = [
            float(activity.target or 0)
            if activity.method in ("proportional", "duration", "obligation")
            else 0.0
            for activity in activities
        ]
        if sum(target_values) <= 0:
            target_values = [1.0 for _ in activities]
        total_target = sum(target_values)
        raw = [
            total_points * (target / total_target) for target in target_values
        ]
        rounded = [round(value, 2) for value in raw]
        difference = round(total_points - sum(rounded), 2)
        rounded[-1] = round(rounded[-1] + difference, 2)
        for activity, points in zip(activities, rounded, strict=True):
            activity.points = max(0.0, points)

    def _refresh_validation(self) -> None:
        total = self.draft.total_weight()
        self.weight_total.set_text(f"{total:g} / 100")
        self.weight_total.remove_css_class("valid")
        self.weight_total.remove_css_class("invalid")
        self.weight_total.add_css_class(
            "valid" if abs(total - 100.0) <= 0.01 else "invalid"
        )
        self.weight_bar.set_fraction(max(0.0, min(1.0, total / 100.0)))
        issues = validate_config(self.draft)
        errors = [issue for issue in issues if issue.is_error]
        warnings = [issue for issue in issues if not issue.is_error]
        if not errors:
            text = "Configuration is valid. Section weights total 100."
            if warnings:
                text += "\n" + "\n".join(
                    f"Warning: {issue.message}" for issue in warnings[:3]
                )
            self.validation_label.set_text(text)
            self.validation_label.remove_css_class("entry-error")
            self.validation_label.add_css_class("weight-total")
            self.validation_label.add_css_class("valid")
        else:
            lines = [f"• {issue.message}" for issue in errors[:8]]
            if len(errors) > 8:
                lines.append(f"• …and {len(errors) - 8} more errors")
            self.validation_label.set_text("\n".join(lines))
            self.validation_label.remove_css_class("weight-total")
            self.validation_label.remove_css_class("valid")
            self.validation_label.add_css_class("entry-error")

    def _build_data(self) -> None:
        intro = Gtk.Label(
            label="All data is stored locally. Backups are complete SQLite copies; JSON and CSV are portable exports.",
            xalign=0,
            wrap=True,
        )
        intro.add_css_class("dim-label")
        self.data_box.append(intro)

        storage = Adw.PreferencesGroup(title="Storage")
        path_row = Adw.ActionRow(title="Database location")
        path_row.set_subtitle(str(self.repo.db_path))
        open_folder = Gtk.Button(label="Open folder")
        open_folder.add_css_class("flat")
        open_folder.connect("clicked", lambda _button: self._open_data_folder())
        path_row.add_suffix(open_folder)
        storage.add(path_row)
        self.data_box.append(storage)

        backup_group = Adw.PreferencesGroup(title="Backup and export")
        backup_row = Adw.ActionRow(title="Back up database")
        backup_row.set_subtitle("A restorable copy of every record and scoring version")
        backup_button = Gtk.Button(label="Back up")
        backup_button.add_css_class("flat")
        backup_button.connect("clicked", lambda _button: self._backup())
        backup_row.add_suffix(backup_button)
        restore_row = Adw.ActionRow(title="Restore database")
        restore_row.set_subtitle("Validate and replace data; a safety backup is created first")
        restore_button = Gtk.Button(label="Restore")
        restore_button.add_css_class("flat")
        restore_button.connect("clicked", lambda _button: self._restore())
        restore_row.add_suffix(restore_button)
        json_row = Adw.ActionRow(title="Export JSON")
        json_row.set_subtitle("Scoring versions, daily entries, values, and tasks")
        json_button = Gtk.Button(label="Export")
        json_button.add_css_class("flat")
        json_button.connect("clicked", lambda _button: self._export_json())
        json_row.add_suffix(json_button)
        csv_row = Adw.ActionRow(title="Export CSV")
        csv_row.set_subtitle("Daily score summary for spreadsheets")
        csv_button = Gtk.Button(label="Export")
        csv_button.add_css_class("flat")
        csv_button.connect("clicked", lambda _button: self._export_csv())
        csv_row.add_suffix(csv_button)
        for row in (backup_row, restore_row, json_row, csv_row):
            backup_group.add(row)
        self.data_box.append(backup_group)

        history_group = Adw.PreferencesGroup(title="Scoring history")
        self.history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.data_box.append(self.history_box)
        recalc_row = Adw.ActionRow(
            title="Recalculate all history",
            subtitle="Apply the active scoring version to every saved day",
        )
        recalc_button = Gtk.Button(label="Recalculate")
        recalc_button.add_css_class("destructive-action")
        recalc_button.connect("clicked", lambda _button: self._recalculate_history())
        recalc_row.add_suffix(recalc_button)
        history_group.add(recalc_row)
        self.data_box.append(history_group)

        warning = Gtk.Label(
            label="Recalculation changes historical scores. Without it, saved days keep the scoring version they were recorded with.",
            xalign=0,
            wrap=True,
        )
        warning.add_css_class("dim-label")
        warning.add_css_class("muted-small")
        self.data_box.append(warning)

    def _build_about(self) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("card")
        card.add_css_class("settings-card")
        title = Gtk.Label(label=APP_NAME, xalign=0)
        title.add_css_class("hero-date")
        version = Gtk.Label(label=f"Version {APP_VERSION}", xalign=0)
        version.add_css_class("dim-label")
        description = Gtk.Label(
            label="A private, offline daily score tracker with configurable scoring, "
            "historical analytics, and local backups.",
            xalign=0,
            wrap=True,
        )
        stack = Gtk.Label(
            label="Python 3 · GTK4 · libadwaita · SQLite · Cairo",
            xalign=0,
            wrap=True,
        )
        stack.add_css_class("dim-label")
        data = Gtk.Label(
            label=f"Data: {self.repo.db_path}",
            xalign=0,
            wrap=True,
        )
        data.add_css_class("muted-small")
        privacy = Gtk.Label(
            label="No account, cloud service, telemetry, or network dependency.",
            xalign=0,
            wrap=True,
        )
        privacy.add_css_class("dim-label")
        card.append(title)
        card.append(version)
        card.append(description)
        card.append(stack)
        card.append(data)
        card.append(privacy)
        self.about_box.append(card)
        scoring_note = Gtk.Label(
            label="Default scoring: Study & Work 60, Sleep 12, Exercise 8, Discipline 7, "
            "Diet 5, Family Calls 5, Obligations 3. "
            "Everything is editable in the Scoring tab.",
            xalign=0,
            wrap=True,
        )
        scoring_note.add_css_class("dim-label")
        scoring_note.add_css_class("muted-small")
        self.about_box.append(scoring_note)

    def _open_data_folder(self) -> None:
        try:
            Gio.AppInfo.launch_default_for_uri(self.repo.db_path.parent.as_uri(), None)
        except GLib.Error as error:
            self._toast(f"Could not open the folder: {error.message}")

    def _file_dialog(self, title: str, initial_name: str, mode: str, callback) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(title)
        if mode == "save":
            if initial_name:
                dialog.set_initial_name(initial_name)
            dialog.save(self, None, callback)
        else:
            dialog.open(self, None, callback)

    def _save_path(self, dialog, result, suffix: str) -> Path | None:
        try:
            file = dialog.save_finish(result)
        except GLib.Error:
            return None
        path_text = file.get_path()
        if not path_text:
            return None
        path = Path(path_text)
        if not path.suffix:
            path = path.with_suffix(suffix)
        return path

    def _open_path(self, dialog, result) -> Path | None:
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return None
        path_text = file.get_path()
        return Path(path_text) if path_text else None

    def _backup(self) -> None:
        stamp = date.today().strftime("%Y%m%d")
        self._file_dialog(
            "Back up Daily Score Tracker",
            f"daily-score-backup-{stamp}.db",
            "save",
            self._backup_selected,
        )

    def _backup_selected(self, dialog, result) -> None:
        path = self._save_path(dialog, result, ".db")
        if not path:
            return
        try:
            backup_database(self.repo, path)
        except Exception as error:
            self._alert("Backup failed", str(error))
            return
        self._toast(f"Backup saved to {path}")

    def _restore(self) -> None:
        self._file_dialog(
            "Restore Daily Score Tracker database",
            "",
            "open",
            self._restore_selected,
        )

    def _restore_selected(self, dialog, result) -> None:
        path = self._open_path(dialog, result)
        if not path:
            return

        def apply() -> None:
            try:
                safety = restore_database(self.repo, path)
            except Exception as error:
                self._alert("Restore failed", str(error))
                return
            self.draft = self.repo.active_config().clone()
            self._refresh_all()
            self._on_config_changed()
            self._toast(f"Database restored. Safety backup: {safety}")

        self._confirm(
            "Restore this database?",
            "This replaces all current records and scoring versions. "
            "A safety backup of the current database will be created first.",
            apply,
            destructive=True,
        )

    def _export_json(self) -> None:
        stamp = date.today().strftime("%Y%m%d")
        self._file_dialog(
            "Export scores as JSON",
            f"daily-scores-{stamp}.json",
            "save",
            self._export_json_selected,
        )

    def _export_json_selected(self, dialog, result) -> None:
        path = self._save_path(dialog, result, ".json")
        if not path:
            return
        try:
            export_json(self.repo, path)
        except Exception as error:
            self._alert("Export failed", str(error))
            return
        self._toast(f"JSON exported to {path}")

    def _export_csv(self) -> None:
        stamp = date.today().strftime("%Y%m%d")
        self._file_dialog(
            "Export scores as CSV",
            f"daily-scores-{stamp}.csv",
            "save",
            self._export_csv_selected,
        )

    def _export_csv_selected(self, dialog, result) -> None:
        path = self._save_path(dialog, result, ".csv")
        if not path:
            return
        try:
            export_csv(self.repo, path)
        except Exception as error:
            self._alert("Export failed", str(error))
            return
        self._toast(f"CSV exported to {path}")

    def _recalculate_history(self) -> None:
        def apply() -> None:
            try:
                count = self.repo.recalculate_all()
            except Exception as error:
                self._alert("Recalculation failed", str(error))
                return
            self._on_config_changed()
            self._toast(f"Recalculated {count} saved days with the active scoring version.")

        self._confirm(
            "Recalculate all history?",
            "Every saved day will be rescored using the active scoring version. "
            "This intentionally changes historical scores.",
            apply,
            destructive=True,
        )

    def _refresh_history(self) -> None:
        if not hasattr(self, "history_box"):
            return
        while self.history_box.get_first_child():
            self.history_box.remove(self.history_box.get_first_child())
        for version in self.repo.config_history()[:10]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.add_css_class("activity-row")
            label = Gtk.Label(
                label=f"#{version.id} · {version.label} · "
                f"{format_display_date(version.effective_from, self.draft.date_format)}",
                xalign=0,
            )
            label.set_hexpand(True)
            row.append(label)
            if version.is_active:
                row.append(badge("Active", "complete"))
            self.history_box.append(row)

    def _refresh_all(self) -> None:
        self._guard = True
        self.boundary_row.set_text(self.draft.day_boundary)
        self.date_format_row.set_selected(list(DATE_FORMATS).index(self.draft.date_format))
        self.time_format_row.set_selected(list(TIME_FORMATS).index(self.draft.time_format))
        self.units_row.set_selected(list(UNITS).index(self.draft.units))
        self._guard = False
        self._refresh_scoring()
        self._refresh_history()
        self._refresh_save_state()

    def _refresh_save_state(self) -> None:
        self.save_button.set_sensitive(True)

    def _reset(self) -> None:
        if self.draft.to_json() == self.repo.active_config().to_json():
            self._toast("No unpublished changes.")
            return

        def apply() -> None:
            self.draft = self.repo.active_config().clone()
            self._refresh_all()
            self._toast("Unpublished changes discarded.")

        self._confirm(
            "Discard unpublished changes?",
            "The editor will return to the active scoring configuration.",
            apply,
            destructive=True,
        )

    def _publish(self) -> None:
        issues = validate_config(self.draft)
        errors = [issue.message for issue in issues if issue.is_error]
        if errors:
            self._alert(
                "Scoring configuration has errors",
                "\n".join(f"• {message}" for message in errors[:12]),
            )
            return
        active = self.repo.active_config()
        if self.draft.to_json() == active.to_json():
            self._toast("No scoring changes to publish.")
            return
        today = logical_date(boundary=active.day_boundary)
        entry = self.repo.get_entry(today)
        if entry:
            old_config = (
                self.repo.config_for_version(entry.config_version_id) or active
            )
            values = self.repo.values_for_date(today)
            old_score = entry.score
        else:
            old_config = self.repo.config_for_date(today)[1]
            values = {}
            old_score = score_day(today, old_config, values, "")
        new_score = score_day(today, self.draft, values, "")
        body = (
            f"Preview for {format_display_date(today, self.draft.date_format)} "
            f"using today's logged values:\n"
            f"Old score: {old_score.total:.1f} / 100 "
            f"(available {old_score.available:g})\n"
            f"New score: {new_score.total:.1f} / 100 "
            f"(available {new_score.available:g})\n\n"
            "Already-saved days keep their original scoring version. "
            "New entries use this version. Use Data → Recalculate all history "
            "if you want existing days rescored."
        )

        def publish() -> None:
            try:
                self.repo.publish_config(self.draft, "Settings update", today)
            except Exception as error:
                self._alert("Could not publish scoring changes", str(error))
                return
            self.draft = self.repo.active_config().clone()
            self._refresh_all()
            self._on_config_changed()
            self._toast("Scoring changes published as a new version.")

        self._confirm("Publish scoring changes?", body, publish)

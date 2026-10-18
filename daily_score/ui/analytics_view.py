from __future__ import annotations

from datetime import date, timedelta

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from daily_score.analytics.service import AnalyticsService
from daily_score.core.dates import (
    format_display_date,
    format_duration,
    logical_date,
    parse_display_date,
)
from daily_score.data.repository import Repository
from daily_score.ui.charts import ChartPoint, Heatmap, LineChart
from daily_score.ui.widgets import ProgressRow, SummaryTile, empty_state

PRESETS = ["7 days", "30 days", "90 days", "1 year", "All time", "Custom"]


class AnalyticsView(Gtk.Box):
    def __init__(self, repo: Repository, toast) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.repo = repo
        self.service = AnalyticsService(repo)
        self._toast = toast
        self._end = logical_date(boundary=repo.active_config().day_boundary)
        self._start = self._end - timedelta(days=29)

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

        heading = Gtk.Label(label="Analytics", xalign=0)
        heading.add_css_class("hero-date")
        self.content.append(heading)
        subtitle = Gtk.Label(
            label="Averages and trends use complete days only. Missing days are gaps, never zero scores.",
            xalign=0,
            wrap=True,
        )
        subtitle.add_css_class("dim-label")
        self.content.append(subtitle)

        self._build_filters()
        self._build_summary()
        self._build_score_trend()
        self._build_metric_charts()
        self._build_breakdowns()
        self._build_heatmap()
        self.refresh()

    def _build_filters(self) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        card.add_css_class("card")
        card.add_css_class("filter-card")
        preset_label = Gtk.Label(label="Range")
        preset_label.add_css_class("dim-label")
        self.preset = Gtk.DropDown.new_from_strings(PRESETS)
        self.preset.set_selected(1)
        self.preset.connect("notify::selected", self._on_preset)
        self.start_entry = Gtk.Entry()
        self.start_entry.set_placeholder_text("Start")
        self.start_entry.set_width_chars(12)
        self.end_entry = Gtk.Entry()
        self.end_entry.set_placeholder_text("End")
        self.end_entry.set_width_chars(12)
        self.custom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_box.append(self.start_entry)
        self.custom_box.append(Gtk.Label(label="to"))
        self.custom_box.append(self.end_entry)
        self.custom_box.set_visible(False)
        apply_button = Gtk.Button(label="Apply")
        apply_button.connect("clicked", lambda _button: self._apply_custom())
        card.append(preset_label)
        card.append(self.preset)
        card.append(self.custom_box)
        card.append(apply_button)
        self.content.append(card)

    def _build_summary(self) -> None:
        self.summary_flow = Gtk.FlowBox()
        self.summary_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.summary_flow.set_homogeneous(True)
        self.summary_flow.set_max_children_per_line(5)
        self.summary_flow.set_min_children_per_line(1)
        self.summary_flow.set_column_spacing(12)
        self.summary_flow.set_row_spacing(12)
        self.average_tile = SummaryTile("Average score")
        self.best_tile = SummaryTile("Best day")
        self.worst_tile = SummaryTile("Worst day")
        self.days_tile = SummaryTile("Complete days")
        self.compare_tile = SummaryTile("vs previous period")
        for tile in (
            self.average_tile,
            self.best_tile,
            self.worst_tile,
            self.days_tile,
            self.compare_tile,
        ):
            self.summary_flow.append(tile)
        self.content.append(self.summary_flow)

    def _build_score_trend(self) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("card")
        card.add_css_class("chart-card")
        title = Gtk.Label(label="Daily score trend", xalign=0)
        title.add_css_class("chart-title")
        subtitle = Gtk.Label(
            label="Gaps mean no record. Amber points are incomplete entries.",
            xalign=0,
        )
        subtitle.add_css_class("dim-label")
        subtitle.add_css_class("chart-subtitle")
        self.score_chart = LineChart(height=240, fixed_max=100)
        card.append(title)
        card.append(subtitle)
        card.append(self.score_chart)
        self.content.append(card)

    def _metric_card(self, title_text: str, subtitle_text: str, formatter):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("card")
        card.add_css_class("chart-card")
        title = Gtk.Label(label=title_text, xalign=0)
        title.add_css_class("chart-title")
        subtitle = Gtk.Label(label=subtitle_text, xalign=0, wrap=True)
        subtitle.add_css_class("dim-label")
        subtitle.add_css_class("chart-subtitle")
        chart = LineChart(height=200, value_formatter=formatter)
        card.append(title)
        card.append(subtitle)
        card.append(chart)
        return card, chart

    def _build_metric_charts(self) -> None:
        self.metric_flow = Gtk.FlowBox()
        self.metric_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.metric_flow.set_homogeneous(True)
        self.metric_flow.set_max_children_per_line(2)
        self.metric_flow.set_min_children_per_line(1)
        self.metric_flow.set_column_spacing(14)
        self.metric_flow.set_row_spacing(14)
        study_card, self.study_chart = self._metric_card(
            "Study / work",
            "Focused time summed from study activities; dashed line is the target.",
            lambda value: format_duration(value),
        )
        sleep_card, self.sleep_chart = self._metric_card(
            "Sleep duration",
            "Actual sleep duration; dashed line is the configured target.",
            lambda value: format_duration(value),
        )
        exercise_card, self.exercise_chart = self._metric_card(
            "Exercise repetitions",
            "Push-ups and squats combined; dashed line is the target.",
            lambda value: f"{value:.0f}",
        )
        for card in (study_card, sleep_card, exercise_card):
            card.set_hexpand(True)
            self.metric_flow.append(card)
        self.content.append(self.metric_flow)

    def _build_breakdowns(self) -> None:
        grid = Gtk.FlowBox()
        grid.set_selection_mode(Gtk.SelectionMode.NONE)
        grid.set_homogeneous(True)
        grid.set_max_children_per_line(2)
        grid.set_min_children_per_line(1)
        grid.set_column_spacing(14)
        grid.set_row_spacing(14)

        section_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        section_card.add_css_class("card")
        section_card.add_css_class("chart-card")
        section_title = Gtk.Label(label="Section performance", xalign=0)
        section_title.add_css_class("chart-title")
        section_card.append(section_title)
        self.section_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        section_card.append(self.section_box)
        grid.append(section_card)

        averages_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        averages_card.add_css_class("card")
        averages_card.add_css_class("chart-card")
        averages_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        averages_title = Gtk.Label(label="Averages", xalign=0)
        averages_title.add_css_class("chart-title")
        averages_title.set_hexpand(True)
        self.period_mode = Gtk.DropDown.new_from_strings(["Weekly", "Monthly"])
        self.period_mode.connect("notify::selected", lambda *_: self._refresh_periods())
        averages_header.append(averages_title)
        averages_header.append(self.period_mode)
        averages_card.append(averages_header)
        self.period_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        averages_card.append(self.period_box)
        grid.append(averages_card)

        habit_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        habit_card.add_css_class("card")
        habit_card.add_css_class("chart-card")
        habit_title = Gtk.Label(label="Habit completion", xalign=0)
        habit_title.add_css_class("chart-title")
        habit_card.append(habit_title)
        self.habit_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        habit_card.append(self.habit_box)
        grid.append(habit_card)

        correlation_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        correlation_card.add_css_class("card")
        correlation_card.add_css_class("chart-card")
        correlation_title = Gtk.Label(label="Correlations", xalign=0)
        correlation_title.add_css_class("chart-title")
        correlation_card.append(correlation_title)
        self.correlation_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=8
        )
        correlation_card.append(self.correlation_box)
        caveat = Gtk.Label(
            label="Correlation does not establish causation. Small samples can be misleading.",
            xalign=0,
            wrap=True,
        )
        caveat.add_css_class("dim-label")
        caveat.add_css_class("muted-small")
        correlation_card.append(caveat)
        grid.append(correlation_card)

        for card in (
            section_card,
            averages_card,
            habit_card,
            correlation_card,
        ):
            card.set_hexpand(True)
        self.content.append(grid)

    def _build_heatmap(self) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.add_css_class("card")
        card.add_css_class("chart-card")
        title = Gtk.Label(label="Score heatmap", xalign=0)
        title.add_css_class("chart-title")
        self.heatmap = Heatmap(weeks=18)
        card.append(title)
        card.append(self.heatmap)
        legend = Gtk.Label(
            label="Empty cells are unrecorded days, not zero scores.",
            xalign=0,
        )
        legend.add_css_class("dim-label")
        legend.add_css_class("heatmap-legend")
        card.append(legend)
        self.content.append(card)

    def _on_preset(self, *_args) -> None:
        index = self.preset.get_selected()
        self.custom_box.set_visible(index == len(PRESETS) - 1)
        if index == len(PRESETS) - 1:
            config = self.repo.active_config()
            self.start_entry.set_text(
                format_display_date(self._start, config.date_format)
            )
            self.end_entry.set_text(format_display_date(self._end, config.date_format))
            return
        today = logical_date(boundary=self.repo.active_config().day_boundary)
        self._end = today
        days = {0: 7, 1: 30, 2: 90, 3: 365}.get(index)
        if days:
            self._start = self._end - timedelta(days=days - 1)
        else:
            entries = self.repo.all_entries()
            self._start = entries[0].entry_date if entries else self._end - timedelta(days=29)
        self.refresh()

    def _apply_custom(self) -> None:
        config = self.repo.active_config()
        try:
            start = parse_display_date(
                self.start_entry.get_text(), config.date_format
            )
            end = parse_display_date(self.end_entry.get_text(), config.date_format)
        except ValueError as error:
            self._toast(str(error))
            return
        if start > end:
            self._toast("The start date must be before the end date.")
            return
        self._start = start
        self._end = end
        self.refresh()

    def refresh(self) -> None:
        config = self.repo.active_config()
        if self.preset.get_selected() == len(PRESETS) - 1:
            self.start_entry.set_text(
                format_display_date(self._start, config.date_format)
            )
            self.end_entry.set_text(format_display_date(self._end, config.date_format))
        summary = self.service.summary(self._start, self._end)
        self.average_tile.set_value(
            "—" if summary.average is None else f"{summary.average:.1f}",
            f"{summary.complete_days} complete day"
            f"{'' if summary.complete_days == 1 else 's'}",
        )
        self.best_tile.set_value(
            "—"
            if summary.best_day is None
            else f"{summary.best_day.score.total:.1f}",
            ""
            if summary.best_day is None
            else format_display_date(summary.best_day.entry_date, config.date_format),
        )
        self.worst_tile.set_value(
            "—"
            if summary.worst_day is None
            else f"{summary.worst_day.score.total:.1f}",
            ""
            if summary.worst_day is None
            else format_display_date(summary.worst_day.entry_date, config.date_format),
        )
        self.days_tile.set_value(
            str(summary.complete_days),
            f"{summary.incomplete_days} incomplete · {summary.missing_days} missing",
        )
        if summary.delta is None:
            self.compare_tile.set_value("—", "No comparable previous period")
        else:
            sign = "+" if summary.delta > 0 else ""
            self.compare_tile.set_value(
                f"{sign}{summary.delta:.1f}",
                f"Previous average {summary.previous_average:.1f}",
            )

        points = [
            ChartPoint(point.day, point.score, point.complete)
            for point in self.service.score_series(self._start, self._end)
        ]
        self.score_chart.set_data(points, None, 100)

        study = self.service.metric_series(self._start, self._end, "study_minutes")
        sleep = self.service.metric_series(self._start, self._end, "sleep_minutes")
        exercise = self.service.metric_series(
            self._start, self._end, "exercise_reps"
        )
        self.study_chart.set_data(
            [ChartPoint(point.day, point.value, point.complete) for point in study],
            study[-1].target if study else None,
        )
        self.sleep_chart.set_data(
            [ChartPoint(point.day, point.value, point.complete) for point in sleep],
            sleep[-1].target if sleep else None,
        )
        self.exercise_chart.set_data(
            [ChartPoint(point.day, point.value, point.complete) for point in exercise],
            exercise[-1].target if exercise else None,
        )

        self._refresh_sections()
        self._refresh_periods()
        self._refresh_habits()
        self._refresh_correlations()

        entries = self.service.heatmap_entries(
            self._end - timedelta(days=18 * 7 - 1), self._end
        )
        self.heatmap.set_data(entries, self._end)

    def _clear_box(self, box: Gtk.Box) -> None:
        while box.get_first_child():
            box.remove(box.get_first_child())

    def _refresh_sections(self) -> None:
        self._clear_box(self.section_box)
        sections = self.service.section_performance(self._start, self._end)
        if not sections:
            self.section_box.append(
                Gtk.Label(label="No complete days in this range.", xalign=0)
            )
            return
        for section in sections:
            self.section_box.append(
                ProgressRow(
                    section.name,
                    section.ratio,
                    f"{section.ratio * 100:.0f}% · "
                    f"{section.earned:.1f}/{section.available:g} pts · "
                    f"{section.sample_days} days",
                )
            )

    def _refresh_periods(self) -> None:
        self._clear_box(self.period_box)
        if self.period_mode.get_selected() == 0:
            periods = self.service.weekly_averages(self._start, self._end)
        else:
            periods = self.service.monthly_averages(self._start, self._end)
        if not periods:
            self.period_box.append(
                Gtk.Label(label="No complete days in this range.", xalign=0)
            )
            return
        for period in periods[-8:]:
            self.period_box.append(
                ProgressRow(
                    period.label,
                    period.average / 100,
                    f"{period.average:.1f} avg · {period.count} days",
                )
            )

    def _refresh_habits(self) -> None:
        self._clear_box(self.habit_box)
        habits = self.service.habit_completion(self._start, self._end)
        if not habits:
            self.habit_box.append(
                Gtk.Label(label="No binary habit data in this range.", xalign=0)
            )
            return
        for habit in habits[:12]:
            self.habit_box.append(
                ProgressRow(
                    habit.name,
                    habit.ratio,
                    f"{habit.completed}/{habit.recorded} · {habit.ratio * 100:.0f}%",
                )
            )

    def _refresh_correlations(self) -> None:
        self._clear_box(self.correlation_box)
        correlations = self.service.correlations(self._start, self._end)
        for item in correlations:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            label = Gtk.Label(label=item.label, xalign=0)
            label.set_hexpand(True)
            value = Gtk.Label(
                label="—"
                if item.coefficient is None
                else f"r = {item.coefficient:+.2f}"
            )
            value.add_css_class("correlation-value")
            detail = Gtk.Label(label=f"n={item.sample_size}")
            detail.add_css_class("dim-label")
            detail.add_css_class("muted-small")
            row.append(label)
            row.append(value)
            row.append(detail)
            self.correlation_box.append(row)

    def update_theme(self) -> None:
        for chart in (
            self.score_chart,
            self.study_chart,
            self.sleep_chart,
            self.exercise_chart,
        ):
            chart.queue_draw()
        self.heatmap.queue_draw()

    def refresh_after_config_change(self) -> None:
        self._end = logical_date(
            boundary=self.repo.active_config().day_boundary
        )
        self.preset.set_selected(1)
        self.refresh()

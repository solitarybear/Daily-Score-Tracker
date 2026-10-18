from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, Gdk, Gtk, Pango, PangoCairo

from daily_score.core.dates import week_start


@dataclass
class ChartPoint:
    day: date
    value: float | None
    complete: bool = True


def _rgba(value: str, alpha: float = 1.0) -> Gdk.RGBA:
    color = Gdk.RGBA()
    color.parse(value)
    color.alpha = alpha
    return color


class Palette:
    def __init__(self) -> None:
        dark = Adw.StyleManager.get_default().get_dark()
        self.foreground = _rgba("#deddda" if dark else "#2e3436")
        self.muted = _rgba("#deddda" if dark else "#2e3436", 0.55)
        self.grid = _rgba("#deddda" if dark else "#2e3436", 0.12)
        self.accent = _rgba("#78aeed" if dark else "#3584e4")
        self.warning = _rgba("#f5c211" if dark else "#c88800")
        self.success = _rgba("#8ff0a4" if dark else "#26a269")
        self.error = _rgba("#ff7b63" if dark else "#c01c28")
        self.empty = _rgba("#deddda" if dark else "#2e3436", 0.06)
        self.card = _rgba("#242424" if dark else "#ffffff")


def _set_color(ctx: cairo.Context, color: Gdk.RGBA) -> None:
    ctx.set_source_rgba(color.red, color.green, color.blue, color.alpha)


def _text(
    ctx: cairo.Context,
    text: str,
    x: float,
    y: float,
    size: float,
    color: Gdk.RGBA,
    align: str = "left",
    weight: Pango.Weight = Pango.Weight.NORMAL,
) -> None:
    layout = PangoCairo.create_layout(ctx)
    layout.set_text(text, -1)
    description = Pango.FontDescription()
    description.set_family("Sans")
    description.set_absolute_size(size * Pango.SCALE)
    description.set_weight(weight)
    layout.set_font_description(description)
    width, height = layout.get_pixel_size()
    draw_x = x
    if align == "center":
        draw_x = x - width / 2
    elif align == "right":
        draw_x = x - width
    _set_color(ctx, color)
    ctx.move_to(draw_x, y - height / 2)
    PangoCairo.show_layout(ctx, layout)


def _rounded_rect(
    ctx: cairo.Context, x: float, y: float, width: float, height: float, radius: float
) -> None:
    radius = min(radius, width / 2, height / 2)
    ctx.new_sub_path()
    ctx.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
    ctx.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
    ctx.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
    ctx.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def _nice_max(value: float) -> float:
    if value <= 0:
        return 1.0
    exponent = math.floor(math.log10(value))
    fraction = value / (10**exponent)
    if fraction <= 1:
        nice = 1
    elif fraction <= 2:
        nice = 2
    elif fraction <= 2.5:
        nice = 2.5
    elif fraction <= 5:
        nice = 5
    else:
        nice = 10
    return nice * (10**exponent)


class LineChart(Gtk.DrawingArea):
    def __init__(
        self,
        height: int = 220,
        fixed_max: float | None = None,
        value_formatter=None,
    ) -> None:
        super().__init__()
        self.set_content_height(height)
        self.set_hexpand(True)
        self._points: list[ChartPoint] = []
        self._target: float | None = None
        self._fixed_max = fixed_max
        self._formatter = value_formatter or (lambda value: f"{value:g}")
        self._hover = -1
        self.set_draw_func(self._draw)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)
        self.connect("notify::dark", lambda *_: self.queue_draw())

    def set_data(
        self,
        points: list[ChartPoint],
        target: float | None = None,
        fixed_max: float | None = None,
    ) -> None:
        self._points = list(points)
        self._target = target
        if fixed_max is not None:
            self._fixed_max = fixed_max
        self._hover = -1
        self.queue_draw()

    def _geometry(self):
        width = self.get_width()
        height = self.get_height()
        left = 48
        right = 14
        top = 18
        bottom = 30
        return width, height, left, right, top, bottom

    def _plot_rect(self):
        width, _, left, right, top, bottom = self._geometry()
        return left, top, max(1, width - left - right), max(1, self.get_height() - top - bottom)

    def _y_scale(self) -> float:
        if self._fixed_max is not None and self._fixed_max > 0:
            return float(self._fixed_max)
        values = [point.value for point in self._points if point.value is not None]
        if self._target is not None:
            values.append(self._target)
        maximum = max(values, default=1.0)
        return max(1.0, _nice_max(maximum * 1.08))

    def _x_for(self, index: int) -> float:
        x, _, width, _ = self._plot_rect()
        count = len(self._points)
        if count <= 1:
            return x + width / 2
        return x + (index / (count - 1)) * width

    def _y_for(self, value: float, scale: float) -> float:
        _, y, _, height = self._plot_rect()
        return y + height - (value / scale) * height

    def _index_at(self, x: float) -> int:
        if not self._points:
            return -1
        plot_x, _, plot_width, _ = self._plot_rect()
        if x < plot_x - 8 or x > plot_x + plot_width + 8:
            return -1
        ratio = (x - plot_x) / max(1, plot_width)
        index = round(ratio * (len(self._points) - 1))
        return max(0, min(len(self._points) - 1, index))

    def _on_motion(self, _controller, x, y) -> None:
        index = self._index_at(x)
        if index != self._hover:
            self._hover = index
            self.queue_draw()
        if index < 0:
            self.set_tooltip_text(None)
            return
        point = self._points[index]
        if point.value is None:
            text = f"{point.day.strftime('%a, %d %b %Y')}: not recorded"
        else:
            text = (
                f"{point.day.strftime('%a, %d %b %Y')}: "
                f"{self._formatter(point.value)}"
            )
            if not point.complete:
                text += " (incomplete)"
        self.set_tooltip_text(text)

    def _on_leave(self, _controller) -> None:
        self._hover = -1
        self.set_tooltip_text(None)
        self.queue_draw()

    def _draw(self, _area, ctx: cairo.Context, width: int, height: int) -> None:
        palette = Palette()
        plot_x, plot_y, plot_width, plot_height = self._plot_rect()
        scale = self._y_scale()

        ctx.set_line_width(1)
        for step in range(5):
            ratio = step / 4
            y = plot_y + plot_height * ratio
            _set_color(ctx, palette.grid)
            ctx.move_to(plot_x, y)
            ctx.line_to(plot_x + plot_width, y)
            ctx.stroke()
            value = scale * (1 - ratio)
            _text(
                ctx,
                self._formatter(value),
                plot_x - 8,
                y,
                9,
                palette.muted,
                align="right",
            )

        if self._target is not None and self._target <= scale:
            target_y = self._y_for(self._target, scale)
            _set_color(ctx, palette.success)
            ctx.set_line_width(1.4)
            ctx.set_dash([4, 4])
            ctx.move_to(plot_x, target_y)
            ctx.line_to(plot_x + plot_width, target_y)
            ctx.stroke()
            ctx.set_dash([])

        if self._points:
            count = len(self._points)
            label_indices = {0, count - 1}
            if count > 2:
                label_indices.add(count // 2)
            for index in label_indices:
                x = self._x_for(index)
                label = self._points[index].day.strftime("%d %b")
                _text(
                    ctx,
                    label,
                    x,
                    plot_y + plot_height + 17,
                    9,
                    palette.muted,
                    align="center",
                )

        ctx.set_line_width(2.2)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        run: list[tuple[float, float]] = []
        for index, point in enumerate(self._points):
            if point.value is None:
                if len(run) > 1:
                    _draw_run(ctx, run, palette.accent)
                run = []
                continue
            run.append((self._x_for(index), self._y_for(point.value, scale)))
        if len(run) > 1:
            _draw_run(ctx, run, palette.accent)

        for index, point in enumerate(self._points):
            if point.value is None:
                continue
            x = self._x_for(index)
            y = self._y_for(point.value, scale)
            color = palette.accent if point.complete else palette.warning
            _set_color(ctx, color)
            ctx.arc(x, y, 3.2 if len(self._points) < 90 else 2.2, 0, 2 * math.pi)
            if point.complete:
                ctx.fill()
            else:
                ctx.fill()
                _set_color(ctx, palette.card)
                ctx.arc(x, y, 1.2, 0, 2 * math.pi)
                ctx.fill()

        if 0 <= self._hover < len(self._points):
            point = self._points[self._hover]
            x = self._x_for(self._hover)
            _set_color(ctx, palette.muted)
            ctx.set_line_width(1)
            ctx.set_dash([2, 3])
            ctx.move_to(x, plot_y)
            ctx.line_to(x, plot_y + plot_height)
            ctx.stroke()
            ctx.set_dash([])
            if point.value is not None:
                y = self._y_for(point.value, scale)
                _set_color(ctx, palette.accent)
                ctx.arc(x, y, 4.5, 0, 2 * math.pi)
                ctx.stroke()


def _draw_run(
    ctx: cairo.Context, run: list[tuple[float, float]], color: Gdk.RGBA
) -> None:
    _set_color(ctx, color)
    ctx.move_to(*run[0])
    for x, y in run[1:]:
        ctx.line_to(x, y)
    ctx.stroke()


class Heatmap(Gtk.DrawingArea):
    def __init__(self, weeks: int = 16, on_select=None) -> None:
        super().__init__()
        self.weeks = weeks
        self.on_select = on_select
        self._entries = {}
        self._end = date.today()
        self._start = week_start(self._end) - timedelta(days=(weeks - 1) * 7)
        self._hover: date | None = None
        self.set_content_height(162)
        self.set_hexpand(True)
        self.set_draw_func(self._draw)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)
        click = Gtk.GestureClick()
        click.connect("pressed", self._on_click)
        self.add_controller(click)

    def set_data(self, entries: dict, end: date, weeks: int | None = None) -> None:
        if weeks is not None:
            self.weeks = weeks
        self._entries = dict(entries)
        self._end = end
        self._start = week_start(end) - timedelta(days=(self.weeks - 1) * 7)
        self.queue_draw()

    def _layout(self):
        width = self.get_width()
        left = 30
        top = 20
        gap = 3
        cell = max(8.0, min(17.0, (width - left - 4) / self.weeks - gap))
        return left, top, cell, gap

    def _cell_date(self, column: int, row: int) -> date:
        return self._start + timedelta(days=column * 7 + row)

    def _rect_for(self, day: date):
        left, top, cell, gap = self._layout()
        offset = (day - self._start).days
        column, row = divmod(offset, 7)
        x = left + column * (cell + gap)
        y = top + row * (cell + gap)
        return x, y, cell

    def _date_at(self, x: float, y: float) -> date | None:
        left, top, cell, gap = self._layout()
        if x < left or y < top:
            return None
        column = int((x - left) / (cell + gap))
        row = int((y - top) / (cell + gap))
        if column < 0 or column >= self.weeks or row < 0 or row >= 7:
            return None
        day = self._cell_date(column, row)
        if day < self._start or day > self._end:
            return None
        return day

    def _on_motion(self, _controller, x, y) -> None:
        day = self._date_at(x, y)
        if day != self._hover:
            self._hover = day
            self.queue_draw()
        if not day:
            self.set_tooltip_text(None)
            return
        entry = self._entries.get(day)
        if not entry:
            self.set_tooltip_text(f"{day.strftime('%a, %d %b %Y')}: no record")
        else:
            state = "complete" if entry.score.complete else "incomplete"
            self.set_tooltip_text(
                f"{day.strftime('%a, %d %b %Y')}: {entry.score.total:.1f}/100 ({state})"
            )

    def _on_leave(self, _controller) -> None:
        self._hover = None
        self.set_tooltip_text(None)
        self.queue_draw()

    def _on_click(self, _gesture, _presses, _x, _y) -> None:
        if self._hover and self.on_select:
            self.on_select(self._hover)

    def _draw(self, _area, ctx: cairo.Context, width: int, height: int) -> None:
        palette = Palette()
        left, top, cell, gap = self._layout()
        for column in range(self.weeks):
            for row in range(7):
                day = self._cell_date(column, row)
                if day < self._start or day > self._end:
                    continue
                x = left + column * (cell + gap)
                y = top + row * (cell + gap)
                entry = self._entries.get(day)
                if not entry:
                    color = palette.empty
                elif not entry.score.complete:
                    color = palette.warning
                    color.alpha = 0.35 + 0.55 * (entry.score.total / 100)
                else:
                    color = palette.accent
                    color.alpha = 0.18 + 0.82 * (entry.score.total / 100)
                _set_color(ctx, color)
                _rounded_rect(ctx, x, y, cell, cell, 3)
                ctx.fill()
                if day == self._hover:
                    _set_color(ctx, palette.foreground)
                    ctx.set_line_width(1.4)
                    _rounded_rect(ctx, x + 0.7, y + 0.7, cell - 1.4, cell - 1.4, 3)
                    ctx.stroke()

        month_labels: set[tuple[int, int]] = set()
        for column in range(self.weeks):
            for row in range(7):
                day = self._cell_date(column, row)
                if day < self._start or day > self._end:
                    continue
                key = (day.year, day.month)
                if key in month_labels:
                    continue
                month_labels.add(key)
                _text(
                    ctx,
                    day.strftime("%b"),
                    left + column * (cell + gap),
                    top - 8,
                    9,
                    palette.muted,
                )

        for row, label in ((0, "Mon"), (2, "Wed"), (4, "Fri"), (6, "Sun")):
            y = top + row * (cell + gap) + cell / 2
            _text(ctx, label, left - 6, y, 8.5, palette.muted, align="right")


class ScoreRing(Gtk.DrawingArea):
    def __init__(self, size: int = 172) -> None:
        super().__init__()
        self._score = 0.0
        self._has_data = False
        self._complete = False
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)

    def set_score(self, score: float, has_data: bool, complete: bool) -> None:
        self._score = max(0.0, min(100.0, score))
        self._has_data = has_data
        self._complete = complete
        self.queue_draw()

    def _draw(self, _area, ctx: cairo.Context, width: int, height: int) -> None:
        palette = Palette()
        center_x = width / 2
        center_y = height / 2
        radius = min(width, height) / 2 - 12
        line_width = max(10, radius * 0.13)
        ctx.set_line_width(line_width)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        _set_color(ctx, palette.empty)
        ctx.arc(center_x, center_y, radius, 0, 2 * math.pi)
        ctx.stroke()

        if self._has_data:
            ratio = self._score / 100
            color = palette.success if self._complete else palette.accent
            if not self._complete:
                color = palette.warning
            _set_color(ctx, color)
            ctx.arc(
                center_x,
                center_y,
                radius,
                -math.pi / 2,
                -math.pi / 2 + 2 * math.pi * max(0.002, ratio),
            )
            ctx.stroke()

        if self._has_data:
            _text(
                ctx,
                f"{self._score:.1f}",
                center_x,
                center_y - 5,
                30,
                palette.foreground,
                align="center",
                weight=Pango.Weight.BOLD,
            )
        else:
            _text(
                ctx,
                "—",
                center_x,
                center_y - 5,
                32,
                palette.muted,
                align="center",
                weight=Pango.Weight.BOLD,
            )
        _text(
            ctx,
            "out of 100",
            center_x,
            center_y + 24,
            10.5,
            palette.muted,
            align="center",
        )

"""Render README screenshots from a throwaway database filled with demo data.

Usage (needs a display and the GTK packages):

    .venv/bin/python scripts/take_screenshots.py [output_dir] [--light]

Views are rendered with GTK's own renderer, so no screenshot tool or
compositor permission is involved. The real user database is never touched.
"""

from __future__ import annotations

import random
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, GLib, Graphene, Gtk  # noqa: E402

from daily_score.app import DailyScoreApplication, main as _unused  # noqa: E402,F401
from daily_score.core.models import ActivityValue  # noqa: E402
from daily_score.data.repository import Repository  # noqa: E402

DISCIPLINE = [
    "disc_bath", "disc_brush", "disc_mandir", "disc_clothes",
    "disc_dry_fruits", "disc_skincare", "disc_expense",
]
DIET = ["diet_breakfast", "diet_lunch", "diet_snack", "diet_dinner", "diet_milk"]


def demo_values(rng: random.Random, day_index: int) -> dict[str, ActivityValue]:
    """A plausible day: slowly improving study time with ordinary noise."""
    drive = min(1.0, 0.55 + day_index / 120) * rng.uniform(0.7, 1.15)
    sleep = rng.gauss(445, 35)
    bed_h = 23 + rng.choice([0, 0, 0, 1])
    return {
        "study_ml": ActivityValue(value=round(120 * drive * rng.uniform(0.6, 1.1))),
        "study_dsa": ActivityValue(value=round(240 * drive * rng.uniform(0.6, 1.05))),
        "study_project": ActivityValue(value=round(120 * drive * rng.uniform(0.4, 1.2))),
        "sleep_duration": ActivityValue(
            value=round(sleep),
            meta={"bedtime": f"{bed_h % 24:02d}:{rng.choice(['00', '15', '30'])}", "wake": "07:00"},
        ),
        "sleep_on_time": ActivityValue(completed=bed_h == 23),
        "exercise_pushups": ActivityValue(value=rng.choice([0, 20, 30, 30, 40])),
        "exercise_squats": ActivityValue(value=rng.choice([0, 25, 30, 30, 40])),
        **{k: ActivityValue(completed=rng.random() < 0.85) for k in DISCIPLINE},
        **{k: ActivityValue(completed=rng.random() < 0.9) for k in DIET},
        "family_call": ActivityValue(completed=rng.random() < 0.7),
        "obligation_progress": ActivityValue(completed=rng.random() < 0.6),
    }


def seed(db_path: Path, today: date) -> None:
    rng = random.Random(7)
    repo = Repository(db_path)
    days = 75
    for i in range(days):
        day = today - timedelta(days=days - 1 - i)
        if i < days - 3 and rng.random() < 0.06:  # occasional gap, not in the last days
            continue
        values = demo_values(rng, i)
        if day == today:
            # Leave today partially logged so the dashboard shows "Incomplete".
            for key in ("family_call", "obligation_progress", "diet_dinner", "diet_milk"):
                values.pop(key)
        repo.save_day(day, values, "")
    repo.add_task("Submit internship report")
    repo.add_task("Renew library books")
    repo.close()


def render(widget: Gtk.Widget, path: Path) -> None:
    width, height = widget.get_width(), widget.get_height()
    paintable = Gtk.WidgetPaintable.new(widget)
    snapshot = Gtk.Snapshot()
    paintable.snapshot(snapshot, width, height)
    node = snapshot.to_node()
    renderer = widget.get_native().get_renderer()
    texture = renderer.render_texture(node, Graphene.Rect().init(0, 0, width, height))
    texture.save_to_png(str(path))
    print(f"wrote {path}")


def run(out_dir: Path, dark: bool) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.TemporaryDirectory(prefix="daily-score-shots-")
    db_path = Path(tmp.name) / "demo.db"
    seed(db_path, date.today())

    class Args:
        db = str(db_path)
        smoke_test = False

    app = DailyScoreApplication(Args())
    Adw.StyleManager.get_default().set_color_scheme(
        Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT
    )

    def after(ms: int, fn) -> None:
        GLib.timeout_add(ms, lambda: (fn(), False)[1])

    def start() -> None:
        win = app.window
        win.repo.set_preference("theme", "dark" if dark else "light")
        win.update_theme()
        win.set_default_size(1280, 860)
        steps = [
            ("dashboard", lambda: win.stack.set_visible_child_name("dashboard"), win),
            ("analytics", lambda: win.stack.set_visible_child_name("analytics"), win),
            ("history", lambda: win.stack.set_visible_child_name("history"), win),
        ]

        def do_step(i: int) -> None:
            if i == len(steps):
                win.open_settings()
                win._settings_window.stack.set_visible_child_name("scoring")
                after(1200, lambda: (render(win._settings_window, out_dir / "settings.png"), app.quit()))
                return
            name, show, target = steps[i]
            show()
            after(1200, lambda: (render(target, out_dir / f"{name}.png"), do_step(i + 1)))

        after(3000, lambda: do_step(0))

    app.connect("activate", lambda *_a: GLib.idle_add(lambda: (start(), False)[1]))
    status = app.run([sys.argv[0]])
    tmp.cleanup()
    return status


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0]) if args else ROOT / "docs" / "screenshots"
    sys.exit(run(out, dark="--light" not in sys.argv))

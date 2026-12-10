"""Draw an SVG chart from a JSON data file in the documentation's diagram palette.

Usage:
    python toy/chart.py <data.json> [...]

Each data file becomes an SVG of the same name beside it. A data file names its `type`, a `title`
and a `desc` for the SVG's accessible text, and the fields of its type:

- `bars`: horizontal bars, stacked when `series` names more than one part. `rows` holds one
  `label` and one value per series in `values`. `axis` gives the `label`, the `max` and the tick
  `step`, and `prefix`, `suffix` and `decimals` format the total printed after each bar.
- `scatter`: `points`, each a `label`, an `x` and a `y`, and an optional `anchor` of `start` or `end`
  for its label. `x` and `y` each give the axis `label`, `min`, `max`, `step`, and optional
  `prefix`, `suffix` and `decimals` for the tick labels.
- `timeline`: `groups`, each a `label` and `lanes`, each lane a `label` and `spans` with a `start`,
  an `end` and a `kind`. `kinds` maps each kind to its legend label, in legend order. A span of the
  kind `hold` is drawn as a dashed outline over the lane. `axis` gives the `label`, the `max` and
  the tick `step`.

The chart draws its own opaque background, uses only the palette below and never relies on color
alone: every bar carries its total, every point its label, and every kind a legend entry.
"""

import json
import sys
from html import escape
from pathlib import Path

WIDTH = 960
BACKGROUND = "#232434"
NODE = "#2e3045"
OUTLINE = "#4a4c6b"
LINE = "#a3a4b8"
TEXT = "#ececf2"
MUTED = "#a3a4b8"
ACCENT = "#a98ae0"
STRONG = "#5a1e9c"
# Fills for the parts of a stacked bar, in series order.
SERIES = [ACCENT, STRONG, LINE, OUTLINE, TEXT]
# Fill and outline of each timeline kind; `hold` is drawn separately as a dashed outline.
KINDS = {"plan": (NODE, LINE), "release": (ACCENT, ACCENT), "hotfix": (STRONG, ACCENT)}


def number(value, decimals=0, prefix="", suffix=""):
    return f"{prefix}{value:,.{decimals}f}{suffix}"


def text(x, y, label, size=14, fill=MUTED, anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}">{escape(str(label))}</text>'


def frame(spec, height, body):
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-labelledby="t d" font-family="system-ui, sans-serif">',
        f'  <title id="t">{escape(spec["title"])}</title>',
        f'  <desc id="d">{escape(spec["desc"])}</desc>',
        f'  <rect width="{WIDTH}" height="{height}" rx="12" fill="{BACKGROUND}"/>',
        *(f"  {line}" for line in body),
        "</svg>",
        "",
    ])


def ticks(low, high, step):
    values, value = [], low
    while value <= high + 1e-9:
        values.append(value)
        value += step
    return values


def legend(entries, x, y):
    """Draw legend entries in one row from (x, y) and return the drawn elements."""
    body = []
    for label, fill, stroke, dashed in entries:
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        body.append(f'<rect x="{x}" y="{y - 12}" width="14" height="14" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1.5"{dash}/>')
        body.append(text(x + 22, y, label))
        x += 22 + len(label) * 8.4 + 32
    return body


def label_column(entries):
    """Return the plot edge x position after the widest label among (label, font size) entries, with a margin at each side."""
    widest = max((len(label) * 0.6 * size for label, size in entries), default=0)
    return 24 + widest + 16


def bars(spec):
    series = spec["series"]
    axis = spec["axis"]
    left = label_column([(row["label"], 14) for row in spec["rows"]])
    right, top = 860, 32
    row, gap = 24, 16
    if len(series) > 1:
        top += 32
    scale = (right - left) / axis["max"]
    bottom = top + len(spec["rows"]) * (row + gap)
    body = []
    if len(series) > 1:
        body += legend([(label, SERIES[index], SERIES[index], False) for index, label in enumerate(series)], left, 40)
    for value in ticks(0, axis["max"], axis["step"]):
        x = left + value * scale
        body.append(f'<line x1="{x:.1f}" y1="{top - 8}" x2="{x:.1f}" y2="{bottom}" stroke="{OUTLINE}" stroke-width="1"/>')
        body.append(text(x, bottom + 22, number(value, axis.get("tick_decimals", 0), axis.get("prefix", ""), axis.get("suffix", "")), anchor="middle"))
    body.append(text((left + right) / 2, bottom + 50, axis["label"], anchor="middle"))
    for index, item in enumerate(spec["rows"]):
        y = top + index * (row + gap)
        body.append(text(left - 16, y + 17, item["label"], fill=TEXT, anchor="end"))
        x = left
        for part, value in enumerate(item["values"]):
            if value > 0:
                body.append(f'<rect x="{x:.1f}" y="{y}" width="{value * scale:.1f}" height="{row}" fill="{SERIES[part]}"/>')
            x += value * scale
        total = sum(item["values"])
        body.append(text(x + 10, y + 17, number(total, axis.get("decimals", 0), axis.get("prefix", ""), axis.get("suffix", "")), fill=TEXT))
    return frame(spec, bottom + 76, body)


def scatter(spec):
    xs, ys = spec["x"], spec["y"]
    left, right, top, bottom = 96, 900, 32, 432

    def at_x(value):
        return left + (value - xs["min"]) / (xs["max"] - xs["min"]) * (right - left)

    def at_y(value):
        return bottom - (value - ys["min"]) / (ys["max"] - ys["min"]) * (bottom - top)

    body = []
    for value in ticks(xs["min"], xs["max"], xs["step"]):
        body.append(f'<line x1="{at_x(value):.1f}" y1="{top}" x2="{at_x(value):.1f}" y2="{bottom}" stroke="{OUTLINE}" stroke-width="1"/>')
        body.append(text(at_x(value), bottom + 22, number(value, xs.get("decimals", 0), xs.get("prefix", ""), xs.get("suffix", "")), anchor="middle"))
    for value in ticks(ys["min"], ys["max"], ys["step"]):
        body.append(f'<line x1="{left}" y1="{at_y(value):.1f}" x2="{right}" y2="{at_y(value):.1f}" stroke="{OUTLINE}" stroke-width="1"/>')
        body.append(text(left - 12, at_y(value) + 5, number(value, ys.get("decimals", 0), ys.get("prefix", ""), ys.get("suffix", "")), anchor="end"))
    body.append(text((left + right) / 2, bottom + 50, xs["label"], anchor="middle"))
    body.append(f'<text x="24" y="{(top + bottom) / 2:.1f}" font-size="14" fill="{MUTED}" text-anchor="middle" '
                f'transform="rotate(-90 24 {(top + bottom) / 2:.1f})">{escape(ys["label"])}</text>')
    for point in spec["points"]:
        x, y = at_x(point["x"]), at_y(point["y"])
        anchor = point.get("anchor", "start")
        width = len(point["label"]) * 0.6 * 14
        if anchor == "start" and x + 12 + width > right:
            anchor = "end"
        elif anchor == "end" and x - 12 - width < left:
            anchor = "start"
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="{ACCENT}" stroke="{TEXT}" stroke-width="1.5"/>')
        body.append(text(x + (12 if anchor == "start" else -12), y + 5, point["label"], fill=TEXT, anchor=anchor))
    return frame(spec, bottom + 76, body)


def timeline(spec):
    axis = spec["axis"]
    left = label_column(
        [(group["label"], 16) for group in spec["groups"]]
        + [(lane["label"], 14) for group in spec["groups"] for lane in group["lanes"]]
    )
    right = 920
    lane, gap, caption = 24, 10, 36
    scale = (right - left) / axis["max"]
    body, y = [], 24
    spans_top = y
    for group in spec["groups"]:
        body.append(text(24, y + 18, group["label"], size=16))
        y += caption
        for item in group["lanes"]:
            body.append(text(left - 16, y + 17, item["label"], fill=TEXT, anchor="end"))
            body.append(f'<line x1="{left}" y1="{y + lane / 2}" x2="{right}" y2="{y + lane / 2}" stroke="{OUTLINE}" stroke-width="1"/>')
            for span in item["spans"]:
                if span["kind"] == "hold":
                    continue
                fill, stroke = KINDS[span["kind"]]
                body.append(f'<rect x="{left + span["start"] * scale:.1f}" y="{y + 2}" width="{max(2, (span["end"] - span["start"]) * scale):.1f}" '
                            f'height="{lane - 4}" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
            for span in item["spans"]:
                if span["kind"] == "hold":
                    body.append(f'<rect x="{left + span["start"] * scale:.1f}" y="{y - 2}" width="{(span["end"] - span["start"]) * scale:.1f}" '
                                f'height="{lane + 4}" rx="4" fill="none" stroke="{ACCENT}" stroke-width="1.5" stroke-dasharray="5 4"/>')
            y += lane + gap
        y += 8
    bottom = y
    for value in ticks(0, axis["max"], axis["step"]):
        x = left + value * scale
        body.insert(0, f'<line x1="{x:.1f}" y1="{spans_top}" x2="{x:.1f}" y2="{bottom}" stroke="{OUTLINE}" stroke-width="1" stroke-dasharray="2 4"/>')
        body.append(text(x, bottom + 20, number(value), anchor="middle"))
    body.append(text((left + right) / 2, bottom + 46, axis["label"], anchor="middle"))
    entries = []
    for kind, label in spec["kinds"].items():
        fill, stroke = KINDS.get(kind, ("none", ACCENT))
        entries.append((label, fill, stroke, kind == "hold"))
    body += legend(entries, 24, bottom + 82)
    return frame(spec, bottom + 108, body)


DRAW = {"bars": bars, "scatter": scatter, "timeline": timeline}


def validate_spec(spec):
    """Validate one chart spec's axes and series before drawing, naming the spec on a fault."""
    kind = spec.get("type")

    def fail(message):
        raise SystemExit(f"{spec.get('title')!r} ({kind}): {message}")

    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def check_axis(axis, name, low):
        label = "axis" if name == "axis" else f"{name} axis"
        if not number(axis.get("step")) or axis["step"] <= 0:
            fail(f"{label} step must be positive")
        high = axis.get("max")
        if not number(high) or not number(low) or high <= low:
            fail(f"{label} max must exceed its min")

    if kind == "bars":
        series = spec.get("series") or []
        if len(series) > len(SERIES):
            fail(f"has {len(series)} series, and at most {len(SERIES)} are drawn")
        check_axis(spec.get("axis") or {}, "axis", 0)
    elif kind == "scatter":
        check_axis(spec.get("x") or {}, "x", (spec.get("x") or {}).get("min"))
        check_axis(spec.get("y") or {}, "y", (spec.get("y") or {}).get("min"))
    elif kind == "timeline":
        check_axis(spec.get("axis") or {}, "axis", 0)


def main(paths):
    if not paths:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    for name in paths:
        path = Path(name)
        spec = json.loads(path.read_text(encoding="utf-8"))
        if spec.get("type") not in DRAW:
            raise SystemExit(f"{path} has an unknown chart type {spec.get('type')!r}")
        validate_spec(spec)
        target = path.with_suffix(".svg")
        target.write_text(DRAW[spec["type"]](spec), encoding="utf-8")
        print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

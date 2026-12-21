"""Build the toy reports' charts and product images from the seed's recorded runs and the scores.

Usage:
    python toy/report.py [--project <id>] charts DIR MEASURED JUDGED [ANCHOR]
    python toy/report.py [--project <id>] images DIR EXPORT

Every verb takes one optional leading `--project <id>` that selects a project from
`toy/projects.json`. With no flag, the configured default project is reported.

`charts` reads each recorded run's `run-data.json` from the selected project's seed, and the
product scores from the `measure` output MEASURED and the judged scores JUDGED of `toy/score.py`.
It writes each chart's data file into DIR and draws its SVG beside it:

- `run-costs`: the cost of every recorded run and half
- `cost-and-quality`: each scored product's cost against its quality score
- `points-lost`: the points each scored product lost, by rubric part
- `<run>-timeline`: the latest pair run's two halves over time, with each plan's work, holds and release, and the hotfix
- `<run>-cost-by-owner`: the latest pair run's cost by the top-level session each session works under

`images` composes PNGs from a `toy/score.py export` folder EXPORT and its pair key beside it into
DIR: `product-renders.png` with the anchor product's and every run product's default render in
seed order, `logos.png` with the anchor product's logo beside the published half product's logo
of the pair `latest_pair` returns, and `diagrams.png` with the anchor product's diagram above
that product's diagram. The anchor tree is the first pair's `A` tree and each run tree is its
pair's `B` tree. The images are laid out and captured in the Chromium headless shell
`toy/score.py` uses.
"""

import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import chart
import score
from record import parse_run_branch, top_session
from settings import HALVES, projects, rates_off_peak, settings

# Chart labels of the rubric parts, by part name.
PART_LABELS = {
    "requirements": "Requirements",
    "code": "Code",
    "tests": "Tests",
    "docs": "Documentation",
    "hygiene": "Hygiene",
}
# Rubric parts in chart order.
PART_ORDER = ("requirements", "code", "tests", "docs", "hygiene")


def parts_for_rubric(rubric):
    """Return the weighted rubric parts in chart order, each with a weight above 0."""
    return [name for name in PART_ORDER if rubric["weights"].get(name, 0) > 0]


def branch_names(seed):
    """Every branch name in the seed."""
    listed = subprocess.run(
        ["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/"],
        cwd=seed,
        check=True,
        capture_output=True,
        text=True,
    )
    return set(listed.stdout.split())


def seed_runs(seed, project, registry):
    """Return one project's recorded runs as label, product branch and run-data ref, in display order.

    Baseline runs sort by model leaf and number and come first. Pair runs sort the same way.
    """
    refs = branch_names(seed)
    runs = []
    baselines, pair_names = {}, {}
    for name in refs:
        parsed = parse_run_branch(name, registry)
        if parsed is None or parsed[5] != project["id"]:
            continue
        run_name, kind, model, number, _half, _toy = parsed
        if kind == "baseline":
            baselines[run_name] = (model, number, name)
        elif kind == "pair":
            pair_names[run_name] = (model, number)
    for name in sorted(baselines, key=lambda item: baselines[item][:2]):
        _model, _number, branch = baselines[name]
        runs.append((name, branch, f"{branch}:run-data.json"))
    names = sorted(pair_names, key=lambda name: pair_names[name])
    for name in names:
        halves = [half for half in HALVES if f"{name}/{half}/main" in refs]
        if halves:
            for half in halves:
                runs.append((f"{name} {half}", f"{name}/{half}/main",
                             f"{name}/{half}/workflow:AGENT-INSTRUCTIONS/run-data.json"))
        elif f"{name}/main" in refs:
            runs.append((name, f"{name}/main", f"{name}/workflow:AGENT-INSTRUCTIONS/run-data.json"))
    return runs


def latest_pair(runs):
    """The highest-numbered run that records both halves."""
    halves = {}
    for label, branch, _ in runs:
        parts = branch.split("/")
        if len(parts) == 3 and parts[2] == "main" and parts[1] in HALVES:
            halves.setdefault(parts[0], set()).add(parts[1])

    def run_number(name):
        match = re.search(r"-(\d+)$", name)
        return int(match.group(1)) if match else -1

    complete = sorted(
        (name for name, found in halves.items() if found == set(HALVES)),
        key=lambda name: (run_number(name), name),
    )
    if not complete:
        raise SystemExit("the seed records no run with both halves")
    return complete[-1]


def run_data(ref, seed):
    """Return the parsed run data that `git show` prints for `ref` from `seed`.

    The command stops naming `ref` and the git error when the seed has no such ref.
    """
    shown = subprocess.run(["git", "show", ref], cwd=seed, capture_output=True, text=True)
    if shown.returncode != 0:
        raise SystemExit(f"the seed has no {ref}: {shown.stderr.strip()}")
    return json.loads(shown.stdout)


def cost(data):
    return sum(session["cost"] for session in data["sessions"])


def axis_max(value, step):
    """Return the smallest multiple of step at or above value, and at least step."""
    return max(step, math.ceil(value / step) * step)


def axis_min(value, step):
    """Return the largest multiple of step at or below value, one step below value when value sits on a multiple."""
    limit = math.floor(value / step) * step
    return limit - step if limit == value else limit


def minutes(data, stamp):
    return round((stamp - data["started"]) / 60000, 1)


def owner(data, session):
    """The title of the top-level session a session works under."""
    by_id = {item["id"]: item for item in data["sessions"]}
    return top_session(session, by_id)["title"]


def half_lanes(data, plans):
    """The timeline lanes of one half: one per plan, with its work, holds and release, and the hotfix."""
    sessions = [item for item in data["sessions"] if not item["parent"]]
    resolved = {event["pair"]: event["at"] for event in data["events"] if event["kind"] == "pair resolved"}
    lanes = []
    for plan in plans:
        spans = []
        for item in sessions:
            if item["title"] == f"Plan {plan}":
                spans.append({"start": minutes(data, item["created"]), "end": minutes(data, item["ended"]), "kind": "plan"})
                for event in data["events"]:
                    if event["session"] == item["id"] and event["kind"] == "hold armed":
                        end = resolved.get(event["pair"], item["ended"])
                        spans.append({"start": minutes(data, event["at"]), "end": minutes(data, end), "kind": "hold"})
            if item["title"] == f"Release {plan}":
                spans.append({"start": minutes(data, item["created"]), "end": minutes(data, item["ended"]), "kind": "release"})
        lanes.append({"label": plan, "spans": spans})
    hotfix = [item for item in sessions if item["title"] == "Release hotfix"]
    lanes.append({"label": "hotfix", "spans": [
        {"start": minutes(data, item["created"]), "end": minutes(data, item["ended"]), "kind": "hotfix"} for item in hotfix
    ]})
    return lanes


def charts(folder, measured_path, judged_path, project, anchor=None):
    """Write the report charts of one project from its seed runs and score files.

    An omitted anchor resolves the project's default anchor the way `score.total` does. Paired
    judged scores with no resolved anchor stop the command naming the branch.
    """
    registry = projects()["projects"]
    runs = seed_runs(project["seed"], project, registry)
    data = {label: run_data(ref, project["seed"]) for label, _, ref in runs}
    measured = json.loads(Path(measured_path).read_text(encoding="utf-8"))
    judged = json.loads(Path(judged_path).read_text(encoding="utf-8"))
    rubric = score.load_rubric(project["rubric"])
    if anchor is None:
        anchor = score.default_anchor(project["seed"], project, registry)
    if anchor is None:
        for entry in measured:
            paired_branch = entry["branch"]
            if score.paired_passes(judged.get(paired_branch)) is not None:
                raise SystemExit(f"paired judging for {paired_branch} requires an anchor branch")
    maximum = rubric["weights"]
    labels = {branch: label for label, branch, _ in runs}
    scored = []
    for branch, _, parts in score.scores(measured, judged, rubric, anchor):
        if not parts:
            continue
        if branch not in labels:
            raise SystemExit(f"{branch} is not among the seed's recorded runs")
        scored.append((labels[branch], parts))
    scored.sort(key=lambda item: -sum(item[1].values()))
    part_names = parts_for_rubric(rubric)
    part_labels = [PART_LABELS[name] for name in part_names]
    lost = [
        {"label": label, "values": [round(maximum[part] - parts[part], 2) for part in part_names]}
        for label, parts in scored
    ]
    lost_step = 2
    lost_max = axis_max(max((sum(row["values"]) for row in lost), default=0), lost_step)
    rate_label = "off-peak rates" if rates_off_peak() else "configured rates"
    pair = latest_pair(runs)
    costs = [round(cost(data[label]), 4) for label, _, _ in runs]
    cost_max = axis_max(max(costs, default=0), 0.5)
    points = [
        {"label": label, "x": round(cost(data[label]), 4), "y": round(sum(parts.values()), 1)}
        for label, parts in scored
    ]
    quality_step = 2
    quality_min = axis_min(min((point["y"] for point in points), default=100), quality_step)
    timeline_groups = [
        {"label": f"{half.title()} half", "lanes": half_lanes(data[f"{pair} {half}"], project["plans"])}
        for half in HALVES
    ]
    timeline_max = axis_max(
        max(
            (span["end"] for group in timeline_groups for lane in group["lanes"] for span in lane["spans"]),
            default=0,
        ),
        30,
    )

    specs = {
        "run-costs": {
            "type": "bars",
            "title": "Cost of every recorded run",
            "desc": f"The cost of every recorded run and half, priced at the {rate_label}.",
            "series": ["Cost"],
            "axis": {"label": f"Cost at {rate_label}", "max": cost_max, "step": 0.5, "prefix": "$", "decimals": 2, "tick_decimals": 2},
            "rows": [{"label": label, "values": [round(cost(data[label]), 4)]} for label, _, _ in runs],
        },
        "cost-and-quality": {
            "type": "scatter",
            "title": "Cost against quality",
            "desc": "Each scored product's run cost against its quality score out of 100.",
            "x": {"label": f"Cost at {rate_label}", "min": 0, "max": cost_max, "step": 0.5, "prefix": "$", "decimals": 2},
            "y": {"label": "Quality score out of 100", "min": quality_min, "max": 100, "step": quality_step},
            "points": points,
        },
        "points-lost": {
            "type": "bars",
            "title": "Points lost by rubric part",
            "desc": (
                "For each scored product, the points it lost on "
                + ", ".join(label.lower() for label in part_labels[:-1])
                + f" and {part_labels[-1].lower()}."
            ),
            "series": part_labels,
            "axis": {"label": "Points lost out of 100", "max": lost_max, "step": lost_step, "decimals": 1},
            "rows": lost,
        },
        f"{pair}-timeline": {
            "type": "timeline",
            "title": f"{pair} over time",
            "desc": f"Each plan's work, coordinator holds and release, and the documentation hotfix, for {pair}'s serial and parallel halves, in minutes from the pair's start.",
            "axis": {"label": "Minutes from the start of the pair", "max": timeline_max, "step": 30},
            "kinds": {"plan": "Plan work", "hold": "Held by the coordinator", "release": "Release", "hotfix": "Documentation hotfix"},
            "groups": timeline_groups,
        },
    }
    owners = ["Plans", "Coordinator", "Releases", "Hotfix"]

    def owner_group(title):
        if title.startswith("Plan "):
            return "Plans"
        if title == "Release hotfix":
            return "Hotfix"
        if title.startswith("Release "):
            return "Releases"
        return "Coordinator"

    rows = []
    for label in (f"{pair} {half}" for half in HALVES):
        totals = dict.fromkeys(owners, 0.0)
        for session in data[label]["sessions"]:
            totals[owner_group(owner(data[label], session))] += session["cost"]
        rows.append({"label": label, "values": [round(totals[name], 4) for name in owners]})
    specs[f"{pair}-cost-by-owner"] = {
        "type": "bars",
        "title": f"{pair} cost by owner",
        "desc": f"{pair}'s cost split by the top-level session each session works under: the plan orchestrators, the coordinator, the plan releases and the documentation hotfix, each with its subagents.",
        "series": owners,
        "axis": {"label": f"Cost at {rate_label}", "max": axis_max(max((sum(row["values"]) for row in rows), default=0), 0.5), "step": 0.5, "prefix": "$", "decimals": 2, "tick_decimals": 2},
        "rows": rows,
    }

    folder.mkdir(parents=True, exist_ok=True)
    for name, spec in specs.items():
        path = folder / f"{name}.json"
        path.write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
        path.with_suffix(".svg").write_text(chart.DRAW[spec["type"]](spec), encoding="utf-8")
        print(path.with_suffix(".svg"))


def caption_height(label, cell_width):
    """The height a figcaption takes at `cell_width`: one 22-unit line per wrapped line, plus padding."""
    chars = max(10, cell_width // 8)
    lines = -(-len(label) // chars)
    return lines * 22 + 16


def compose(cells, columns, cell_width, target):
    """Capture a grid of labelled images on the diagram background as one PNG."""
    rows = -(-len(cells) // columns)
    items = "".join(
        f'<figure><img src="file://{image}" style="width:{cell_width}px"><figcaption>{label}</figcaption></figure>'
        for label, image in cells
    )
    page = (
        "<!doctype html><html><body style=\"margin:0;background:#232434\">"
        f"<div style=\"display:grid;grid-template-columns:repeat({columns},{cell_width}px);gap:24px;padding:24px\">{items}</div>"
        "<style>figure{margin:0}figcaption{font:16px system-ui,sans-serif;color:#ececf2;padding-top:8px}img{display:block}</style>"
        "</body></html>"
    )
    with tempfile.TemporaryDirectory() as scratch:
        html = Path(scratch) / "grid.html"
        html.write_text(page, encoding="utf-8")
        heights = [image_height(image, cell_width) for _, image in cells]
        row_heights = [
            max(heights[row * columns:(row + 1) * columns])
            + max(caption_height(label, cell_width) for label, _ in cells[row * columns:(row + 1) * columns])
            for row in range(rows)
        ]
        width = columns * cell_width + (columns - 1) * 24 + 48
        height = sum(row_heights) + (rows - 1) * 24 + 48
        subprocess.run(
            [str(score.headless_shell()), "--no-sandbox", "--hide-scrollbars", f"--window-size={width},{height}",
             f"--screenshot={target}", f"file://{html}"],
            check=True, capture_output=True,
        )
    print(target)


def image_height(image, width):
    """The height a PNG takes when shown at `width`."""
    data = Path(image).read_bytes()
    natural_width = int.from_bytes(data[16:20], "big")
    natural_height = int.from_bytes(data[20:24], "big")
    return round(natural_height * width / natural_width)


def images(folder, export, project):
    """Compose the product images of one project from a judge export folder and its pair key."""
    registry = projects()["projects"]
    runs = seed_runs(project["seed"], project, registry)
    key = json.loads((export.parent / f"{export.name}-key.json").read_text(encoding="utf-8"))
    labels = {branch: label for label, branch, _ in runs}
    anchor = key["anchor"]
    pairs = key["pairs"]
    if anchor not in labels:
        raise SystemExit(f"{anchor} is not among the seed's recorded runs")
    if not pairs:
        raise SystemExit("the paired export holds no pair")
    by_label = {labels[anchor]: export / next(iter(pairs)) / "A"}
    for pair, branch in pairs.items():
        if branch not in labels:
            raise SystemExit(f"{branch} is not among the seed's recorded runs")
        by_label[labels[branch]] = export / pair / "B"
    anchor_label = labels[anchor]
    order = [label for label, _, _ in runs if label in by_label]
    folder.mkdir(parents=True, exist_ok=True)
    compose([(label, by_label[label] / "render.png") for label in order], 3, 280, folder / "product-renders.png")

    def drawing(label, kind):
        found = sorted(path for path in (by_label[label] / "rendered").rglob("*.png") if ("logo" in path.name) == (kind == "logo"))
        if not found:
            raise SystemExit(f"{label} has no rendered {kind}")
        return found[0]

    figure_labels = (anchor_label, f"{latest_pair(runs)} {project['published_half']}")
    compose([(f"{label} logo", drawing(label, "logo")) for label in figure_labels], 2, 420, folder / "logos.png")
    compose([(f"{label} diagram", drawing(label, "diagram")) for label in figure_labels], 1, 860, folder / "diagrams.png")


def main(argv):
    project_id = None
    if argv[:1] == ["--project"]:
        if len(argv) < 2:
            print(__doc__.split("\n\n")[1], file=sys.stderr)
            return 2
        project_id, argv = argv[1], argv[2:]
    project = settings(project_id)
    if argv[:1] == ["charts"] and len(argv) in (4, 5):
        charts(Path(argv[1]), argv[2], argv[3], project, argv[4] if len(argv) == 5 else None)
        return 0
    if argv[:1] == ["images"] and len(argv) == 3:
        images(Path(argv[1]), Path(argv[2]), project)
        return 0
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

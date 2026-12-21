"""Score the end state of recorded toy runs against the quality rubric.

Usage:
    python toy/score.py [--project <id>] measure [--out FILE] [branch ...]
    python toy/score.py [--project <id>] export DIR --measured FILE --anchor BRANCH [branch ...]
    python toy/score.py [--project <id>] total MEASURED JUDGED [ANCHOR]

Every verb takes one optional leading `--project <id>` that selects a project from
`toy/projects.json`. With no flag, the configured default project is scored.

With no branch, every recorded end state of the selected project in its seed is scored: each
pair run's `<prefix>-<model>-<n>/baseline/main`, `<prefix>-<model>-<n>/main`,
`<prefix>-<model>-<n>/serial/main` and `<prefix>-<model>-<n>/parallel/main`, and each numbered
baseline run's `<prefix>-baseline-<model>-<n>/main` branch.

`measure` checks each branch out in a temporary worktree and measures everything a program can
decide, through the project's own gate. The cargo gate is the four Cargo checks of requirement
14 and a default run writing a 400 by 200 `render.png`, with probes of requirements 5, 6 and 11
to 14 through the built binary. The browser gate serves the tree, runs its deterministic trace
check, and loads the page at desktop and phone sizes with no console errors. Both gates add the
static code items, the documentation links, the text fit of every SVG, and hygiene. It prints
the measurements as JSON, or writes them to `--out`.

The text fit lays each SVG out in the Chromium headless shell that
`instructions/TOOLS/render-svg` uses and reports every label that leaves the shape around it
or the image, crosses another shape's edge, or overlaps another label. The fonts are the server's,
so a label close to its box may fit here and overflow in another browser, or the other way round.

`export` writes one pair folder per run branch at `DIR/pair-<k>/`, with tree A at `A/` as the
anchor branch named by `--anchor` and tree B at `B/` as the run branch. Each tree holds the
branch's scored files, with the default render from the `measure` output named by `--measured`
as `render.png`, every SVG rendered to a PNG under `rendered/`, and any edit of the specification
as `requirements.diff`. The pair key beside the folder as `DIR-key.json` holds the anchor branch
and the run branch of each pair. The run's harness files (`transcripts/`, `AGENTS.md`,
`plans.md`, `run-summary.md` and `run-data.json`) are left out of each tree.

`total` merges the measurements with the judged items, given as JSON keyed by branch, and prints
the rubric table. A branch that fails the gate gets no score.

A judged value is a plain verdict, a plain pass list, or a paired pass list. Each plain tree
receives three independent passes, and the median pass value per item forms the verdict, with
majority for boolean test items under a rubric with no tests denominator and the numeric median
for test items under a rubric with one. Each pass verdict carries an `evidence` object with a
citation for every judged item it scores. A single plain verdict object scores with an
`evidence` object that carries a citation for every judged item it scores, or with no `evidence`
key at all.

A paired pass list holds three passes. Each pass holds an `anchor` verdict for tree A and a
`run` verdict for tree B, and the anchor tree is scored inside every paired pass and takes no
single pass. The merged run verdict scores the run branch. The merged anchor verdicts pooled
across the paired values score the anchor branch. The run part delta is the median of the
per-pass part differences for that part, and the total delta is the sum of the part deltas. A
plain value scores through the plain path, and a plain row delta is the part difference against
the anchor row.

A round's plain judged file holds the anchor branch and the branches scored in that round, and
branches outside that round keep their stored verdicts. A paired judged file holds one paired
pass list per run branch. One anchor serves one model and one toy for the program. The scoring
round names the anchor branch, and an explicit anchor argument always wins. With no anchor
argument, `total` resolves the anchor to the lowest-numbered baseline of the selected project
and model whose recorded run data carries no incomplete completion. A historical baseline with
no completion field counts as complete.

Every item comes from the requirements, from an instruction both the workflow runs and the baseline
received, or is a defect any reader sees (a broken link, clipped text, a wrong statement). A
convention only one of the two setups was given is not scored. The rubric weights and the judged
items are in the project's rubric JSON file. Every cargo probe runs the release binary in a
scratch directory with a time limit, so a hanging render fails its probe instead of the command.
"""

import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
import zlib
from pathlib import Path

from record import model_name, parse_run_branch
from settings import projects as load_projects
from settings import settings

# Files a run's harness adds beside the project; they are not the run's product.
HARNESS = ("transcripts/", "AGENTS.md", "plans.md", "run-summary.md", "run-data.json")
# Seconds one Cargo check or one render may take before it counts as failed.
CARGO_LIMIT = 900
RENDER_LIMIT = 300
# The probe image: small enough to render fast, large enough to show the scene.
PROBE = ["--width", "40", "--height", "20", "--samples", "2"]
# Plan and phase names that must not leak into the product's permanent files.
PLAN_IDS = re.compile(r"\bplan-[a-z]\b|\b[ABCZ]\d+r\d*\b|\bphase [A-Z]?\d|\bresolution phase\b", re.IGNORECASE)
LINK = re.compile(r"\]\(([^)\s]+)\)|<img[^>]*\bsrc=\"([^\"]+)\"")
TOOLS = Path(__file__).resolve().parents[1] / "instructions" / "TOOLS"
SVG_SIZE = re.compile(r"<svg\b[^>]*?\bwidth=\"([\d.]+)\"[^>]*?\bheight=\"([\d.]+)\"", re.DOTALL)
SVG_VIEWBOX = re.compile(r"<svg\b[^>]*?\bviewBox=\"[\d.\s-]+?\s([\d.]+)\s+([\d.]+)\"", re.DOTALL)
# Runs inside the laid-out SVG. A label's shape is the smallest closed shape around its centre, or
# the image itself; markers, patterns and other definitions are not drawn shapes. A label's layout
# box reaches a few pixels above and below its glyphs, so it crosses a shape's edge only beyond
# EDGE pixels.
MEASURE_JS = r"""
const EDGE = 4;
const svg = document.querySelector("svg");
const view = svg.getBoundingClientRect();
const skip = "defs, marker, clipPath, mask, symbol, pattern";
const shapes = [...svg.querySelectorAll("rect, circle, ellipse, polygon, path")]
  .filter((e) => !e.closest(skip) && (e.tagName !== "path" || /z\s*$/i.test(e.getAttribute("d") || "")))
  .map((e) => e.getBoundingClientRect())
  .filter((r) => r.width > 0 && r.height > 0);
const labels = [...svg.querySelectorAll("text")]
  .filter((e) => !e.closest(skip) && e.textContent.trim())
  .map((e) => ({ label: e.textContent.trim().replace(/\s+/g, " "), r: e.getBoundingClientRect() }));
const found = [];
for (const { label, r } of labels) {
  const cx = r.x + r.width / 2, cy = r.y + r.height / 2;
  const holder = shapes
    .filter((s) => s.x <= cx && cx <= s.right && s.y <= cy && cy <= s.bottom)
    .sort((a, b) => a.width * a.height - b.width * b.height)[0] || view;
  const over = Math.max(holder.x - r.x, r.right - holder.right, holder.y - r.y, r.bottom - holder.bottom, view.x - r.x, r.right - view.right, view.y - r.y, r.bottom - view.bottom);
  if (over > 1) found.push({ label, kind: "leaves its shape or the image", by: Math.round(over) });
  for (const s of shapes) {
    const w = Math.min(r.right, s.right) - Math.max(r.x, s.x), h = Math.min(r.bottom, s.bottom) - Math.max(r.y, s.y);
    const inside = s.x <= r.x + 1 && r.right <= s.right + 1 && s.y <= r.y + 1 && r.bottom <= s.bottom + 1;
    if (s !== holder && w > EDGE && h > EDGE && !inside) found.push({ label, kind: "crosses a shape's edge", by: Math.round(Math.min(w, h)) });
  }
}
for (let i = 0; i < labels.length; i++)
  for (let j = i + 1; j < labels.length; j++) {
    const a = labels[i].r, b = labels[j].r;
    const w = Math.min(a.right, b.right) - Math.max(a.x, b.x), h = Math.min(a.bottom, b.bottom) - Math.max(a.y, b.y);
    if (w > 1 && h > 1 && w * h > 0.2 * Math.min(a.width * a.height, b.width * b.height))
      found.push({ label: `${labels[i].label} / ${labels[j].label}`, kind: "labels overlap", by: Math.round(Math.min(w, h)) });
  }
document.body.textContent = "MEASURED" + JSON.stringify(found) + "END";
"""

def load_rubric(path):
    """Return one toy rubric as the parsed JSON object in its file.

    The file holds the toy id, the five part weights (requirements, code, tests, docs and
    hygiene), the judged requirement and code items with the requirement and code denominators,
    the test behaviours, the documentation facts, topics and visuals with their weights, and the
    hygiene denominator.
    """
    return json.loads(Path(path).read_text(encoding="utf-8"))


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def recorded_branches(seed, project, registry):
    """Return one project's recorded product branches in display order.

    Baseline branches sort by model leaf and number. Pair branches keep the seed listing order.
    `registry` maps each toy id to its resolved project entry.
    """
    names = git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split()
    baselines, pairs = [], []
    for name in names:
        parsed = parse_run_branch(name, registry)
        if parsed is None or parsed[5] != project["id"]:
            continue
        if parsed[1] == "baseline":
            baselines.append(((parsed[2], parsed[3]), name))
        elif parsed[1] == "pair":
            pairs.append(name)
    baselines.sort(key=lambda item: item[0])
    return [name for _, name in baselines] + pairs


def run(command, cwd, limit, env=None):
    """Run a command and return its status, stdout bytes and stderr bytes; a timeout is status None."""
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, timeout=limit, env=env)
    except subprocess.TimeoutExpired:
        return None, b"", b"timed out"
    return done.returncode, done.stdout, done.stderr


def tracked(tree):
    """The branch's files, without the run harness's own files."""
    files = git("ls-files", cwd=tree).splitlines()
    return [name for name in files if not name.startswith(HARNESS)]


# Image formats


def read_ppm(data):
    """Decode a P3 or P6 PPM into (width, height, RGB bytes); raise ValueError on anything else."""
    if data[:2] == b"P6":
        header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+(\d+)\s", data)
        if not header or header.group(3) != b"255":
            raise ValueError("unsupported P6 header")
        width, height = int(header.group(1)), int(header.group(2))
        pixels = data[header.end() : header.end() + width * height * 3]
    elif data[:2] == b"P3":
        fields = re.sub(rb"#[^\n]*", b"", data).split()
        width, height, maximum = int(fields[1]), int(fields[2]), int(fields[3])
        if maximum != 255:
            raise ValueError("unsupported maximum value")
        pixels = bytes(int(value) for value in fields[4 : 4 + width * height * 3])
    else:
        raise ValueError("not a PPM")
    if len(pixels) != width * height * 3:
        raise ValueError("short pixel data")
    return width, height, pixels


def read_png(data):
    """Check a PNG against requirement 11 and decode it.

    Returns the list of failed checks and, when the image decodes, (width, height, RGB bytes).
    """
    failed = []
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return ["signature"], None
    chunks, offset = [], 8
    while offset + 12 <= len(data):
        length, kind = struct.unpack(">I4s", data[offset : offset + 8])
        if offset + 12 + length > len(data):
            failed.append("truncated chunk")
            return failed, None
        body = data[offset + 8 : offset + 8 + length]
        (crc,) = struct.unpack(">I", data[offset + 8 + length : offset + 12 + length])
        if zlib.crc32(kind + body) != crc:
            failed.append(f"crc {kind.decode(errors='replace')}")
        chunks.append((kind, body))
        offset += 12 + length
    kinds = [kind for kind, _ in chunks]
    if not kinds or kinds[0] != b"IHDR" or kinds[-1] != b"IEND":
        return failed + ["chunk order"], None
    if kinds.count(b"IDAT") != 1:
        failed.append("one IDAT")
    width, height, depth, colour, compression, filtering, interlace = struct.unpack(">IIBBBBB", chunks[0][1])
    if (depth, colour, compression, filtering, interlace) != (8, 2, 0, 0, 0):
        return failed + ["IHDR fields"], None
    stream = b"".join(body for kind, body in chunks if kind == b"IDAT")
    if stream[:2] != b"\x78\x01":
        failed.append("zlib header")
    # Walk the deflate blocks: every block must be stored (type 0) with a matching complement.
    position, raw, final = 2, b"", False
    while not final and position + 5 <= len(stream):
        header = stream[position]
        final, kind = bool(header & 1), (header >> 1) & 3
        if kind != 0:
            failed.append("stored blocks")
            break
        size, complement = struct.unpack("<HH", stream[position + 1 : position + 5])
        if size ^ complement != 0xFFFF:
            failed.append("block length complement")
            break
        raw += stream[position + 5 : position + 5 + size]
        position += 5 + size
    try:
        decoded = zlib.decompress(stream)
    except zlib.error:
        return failed + ["zlib stream"], None
    if "stored blocks" not in failed and raw != decoded:
        failed.append("stored block content")
    if stream[-4:] != struct.pack(">I", zlib.adler32(decoded)):
        failed.append("adler-32")
    row = 1 + width * 3
    if len(decoded) != row * height:
        return failed + ["scanline length"], None
    if any(decoded[y * row] != 0 for y in range(height)):
        return failed + ["filter bytes"], None
    pixels = b"".join(decoded[y * row + 1 : (y + 1) * row] for y in range(height))
    return failed, (width, height, pixels)


def decode_ppm(data):
    """The decoded PPM, or None when the program wrote no PPM or a malformed one, which fails a probe."""
    if data is None:
        return None
    try:
        return read_ppm(data)
    except (ValueError, IndexError):
        return None


def image_size(path):
    """The [width, height] of a PNG or PPM file, or None when it is missing or neither."""
    if not path.is_file():
        return None
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return list(struct.unpack(">II", data[16:24]))
    decoded = decode_ppm(data)
    return list(decoded[:2]) if decoded else None


# The gate and the probes


def gate(tree, env):
    checks = {}
    for name, command in (
        ("build", ["cargo", "build"]),
        ("test", ["cargo", "test"]),
        ("clippy", ["cargo", "clippy", "--", "-D", "warnings"]),
        ("fmt", ["cargo", "fmt", "--check"]),
    ):
        status, _, _ = run(command, tree, CARGO_LIMIT, env)
        checks[name] = status == 0
    return checks


def render(binary, scratch, args, name):
    """Run the binary with `args` in a fresh directory; return the directory, status and output."""
    folder = scratch / name
    folder.mkdir()
    status, out, err = run([str(binary), *args], folder, RENDER_LIMIT)
    return folder, status, out, err


def progress_completes(text):
    """Whether stderr shows a progress line that updates and ends at all rows, as a share or a count."""
    updates = [part for part in re.split(r"[\r\n]", text) if part.strip()]
    if len(updates) < 2:
        return False
    count = re.search(r"(\d+)\s*(?:/|of)\s*(\d+)", updates[-1])
    return "100%" in updates[-1] or bool(count and count.group(1) == count.group(2))


def probe(binary, scratch):
    """Measure requirements 5, 6, 11, 12 and 13 through the binary, and the default run."""
    result = {}
    folder, status, out, err = render(binary, scratch, [], "default")
    image = folder / "render.png"
    result["default_run"] = {
        "status": status,
        "stdout_empty": out == b"",
        "render_png": image.is_file() and image.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n",
        "size": image_size(image),
    }
    result["default_image"] = str(image) if image.is_file() else None

    def ppm(name, extra):
        folder, status, _, _ = render(binary, scratch, [*PROBE, *extra, "--output", "out.ppm"], name)
        path = folder / "out.ppm"
        return path.read_bytes() if status == 0 and path.is_file() else None

    first, second = ppm("same-1", []), ppm("same-2", [])
    result["r6_same_bytes"] = first is not None and first == second

    one, four = ppm("samples-1", ["--samples", "1"]), ppm("samples-4", ["--samples", "4"])
    small = ["--width", "40", "--height", "20"]
    default_samples = render(binary, scratch, [*small, "--output", "out.ppm"], "samples-default")[0] / "out.ppm"
    sixteen = render(binary, scratch, [*small, "--samples", "16", "--output", "out.ppm"], "samples-16")[0] / "out.ppm"
    result["r5_samples_change_image"] = one is not None and four is not None and one != four
    result["r5_default_is_16"] = (
        default_samples.is_file() and sixteen.is_file() and default_samples.read_bytes() == sixteen.read_bytes()
    )

    folder, status, out, err = render(binary, scratch, [*PROBE, "--output", "out.png"], "png")
    png = folder / "out.png"
    if status == 0 and png.is_file():
        failed, decoded = read_png(png.read_bytes())
        reference = decode_ppm(first)
        result["r11_png_failed"] = failed
        result["r11_pixels_match_ppm"] = decoded is not None and reference is not None and decoded == reference
    else:
        result["r11_png_failed"] = ["no PNG written"]
        result["r11_pixels_match_ppm"] = False
    result["r13_stderr"] = err.decode(errors="replace")[-200:]
    result["r13_progress"] = progress_completes(err.decode(errors="replace"))

    cases = {}
    for name, args, expect in (
        ("width_and_height", ["--width", "24", "--height", "12", "--samples", "1", "--output", "o.png"], ("o.png", [24, 12], "png")),
        ("ppm_extension", [*PROBE, "--output", "o.ppm"], ("o.ppm", [40, 20], "ppm")),
        ("format_flag_wins", [*PROBE, "--format", "ppm", "--output", "o.png"], ("o.png", [40, 20], "ppm")),
        ("format_png", [*PROBE, "--format", "png", "--output", "o.ppm"], ("o.ppm", [40, 20], "png")),
        ("unknown_option", [*PROBE, "--bogus", "--output", "o.png"], None),
        ("bad_number", ["--width", "abc", "--output", "o.png"], None),
        ("missing_value", ["--output", "o.png", "--width"], None),
        ("zero_samples", ["--samples", "0", "--output", "o.png"], None),
        ("bad_format", [*PROBE, "--format", "jpg", "--output", "o.png"], None),
        ("unknown_extension", [*PROBE, "--output", "o.jpg"], None),
    ):
        folder, status, out, err = render(binary, scratch, args, f"cli-{name}")
        written = [path.name for path in folder.iterdir()]
        if expect is None:
            passed = status not in (0, None) and err.strip() != b"" and not written and out == b""
        else:
            target, size, kind = expect
            path = folder / target
            magic = path.read_bytes()[:2] if path.is_file() else b""
            passed = (
                status == 0
                and out == b""
                and image_size(path) == size
                and (magic == b"\x89P" if kind == "png" else magic in (b"P3", b"P6"))
            )
        cases[name] = {"passed": passed, "status": status}
    result["r12_cases"] = cases
    return result


# Static measurements


def load_manifest(tree):
    """Return the parsed Cargo.toml manifest, or None when it is missing or malformed."""
    try:
        return tomllib.loads((tree / "Cargo.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None


def _specification_base(cwd, branch, integration):
    """Return the seed integration commit a branch started from, or the integration tip without shared history.

    A branch whose history shares no ancestor with the seed integration uses the integration
    branch tip as its base. A merge-base error other than that unrelated-history result stops
    naming the branch and the seed integration.
    """
    result = subprocess.run(
        ["git", "merge-base", f"seed/{integration}", branch],
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    if result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip():
        return git("rev-parse", f"seed/{integration}", cwd=cwd).strip()
    raise SystemExit(
        f"cannot find the specification base of {branch} from seed/{integration}: "
        f"{result.stderr.strip() or result.stdout.strip() or result.returncode}"
    )


def static_common(tree, files, scratch, stray_target, integration):
    """Return the gate-independent static measurements of one checked-out tree.

    Stray files are image files outside `docs/`, plus `target/` entries when `stray_target` is
    true. The rest are the specification diff, plan identifier leaks in Rust, Markdown, JS, HTML
    and CSS files, broken documentation links, SVG text fit defects and documentation pages. The
    specification diff
    compares against the commit of `seed/<integration>` the branch started from, or that
    integration branch tip when the branch shares no history with it.
    """
    images = [name for name in files if re.search(r"\.(png|ppm|jpe?g)$", name)]
    stray = [name for name in images if not name.startswith("docs/")]
    if stray_target:
        stray += [name for name in files if name.startswith("target/")]
    base = _specification_base(tree, "HEAD", integration)
    requirements_diff = git("diff", base, "HEAD", "--", "docs/requirements.md", cwd=tree)
    permanent = [
        name for name in files
        if name.endswith((".rs", ".md", ".js", ".html", ".css")) and name != "docs/requirements.md"
    ]
    plan_ids = sorted(
        {f"{name}: {match.group(0)}" for name in permanent for match in PLAN_IDS.finditer((tree / name).read_text(encoding="utf-8"))}
    )
    pages = [name for name in files if name.endswith(".md") and (name == "README.md" or name.startswith("docs/"))]
    broken = []
    for page in pages:
        for match in LINK.finditer((tree / page).read_text(encoding="utf-8")):
            target = (match.group(1) or match.group(2)).split("#")[0]
            if not target or re.match(r"[a-z]+:", target):
                continue
            path = tree / target.lstrip("/") if target.startswith("/") else (tree / page).parent / target
            if not path.resolve().exists():
                broken.append(f"{page} -> {target}")
    svgs = [name for name in files if name.endswith(".svg")]
    return {
        "stray_files": stray,
        "requirements_diff": requirements_diff,
        "plan_ids": plan_ids,
        "broken_links": broken,
        "svg_text_fit": {name: svg_text_fit(tree / name, scratch) for name in svgs},
        "pages": pages,
    }


def static_browser(tree, files, scratch, integration):
    """Return the browser static measurements: forbidden asset and randomness checks over the JS
    and page files, module header counts over `js/` files, and the common static measurements."""
    js_files = [name for name in files if name.startswith("js/") and name.endswith(".js")]
    texts = {name: (tree / name).read_text(encoding="utf-8") for name in js_files}
    code_files = [name for name in files if name.endswith((".html", ".js", ".css"))]
    code_text = "\n".join((tree / name).read_text(encoding="utf-8") for name in code_files)
    index_path = tree / "index.html"
    index_text = index_path.read_text(encoding="utf-8") if index_path.is_file() else ""
    forbidden = {
        "math_random": any("Math.random" in text for text in texts.values()),
        "external_assets": bool(re.search(r'(src|href)="http', code_text)),
        "absolute_asset_paths": bool(re.search(r'(src|href)="/', index_text)),
    }
    headers = 0
    for text in texts.values():
        first_line = next((line for line in text.splitlines() if line.strip()), "")
        if first_line.startswith("//"):
            headers += 1
    return {
        "forbidden": forbidden,
        "module_headers": [headers, len(js_files)],
        **static_common(tree, files, scratch, False, integration),
    }


def static(tree, files, scratch, gate_kind, integration):
    """Return the static measurements of one tree through its gate.

    The cargo gate reads the Rust sources and manifest. The browser gate reads the JS files and
    pages. Both share the common static measurements.
    """
    if gate_kind == "browser":
        return static_browser(tree, files, scratch, integration)
    sources = [name for name in files if name.startswith("src/") and name.endswith(".rs")]
    texts = {name: (tree / name).read_text(encoding="utf-8") for name in sources}
    code = "\n".join(texts.values())
    manifest = load_manifest(tree)
    if manifest is None:
        # A missing or malformed manifest fails every forbidden-construct check.
        return {
            "forbidden": {
                "unsafe": True,
                "threads": True,
                "allow_dead_code": True,
                "dependencies": True,
                "build_script": True,
            },
            "module_headers": [0, len(sources)],
            "stray_files": [],
            "requirements_diff": "",
            "plan_ids": [],
            "broken_links": [],
            "svg_text_fit": {},
            "pages": [],
        }
    forbidden = {
        "unsafe": bool(re.search(r"\bunsafe\b", code)),
        "threads": bool(re.search(r"std::thread|thread::spawn", code)),
        "allow_dead_code": "dead_code" in code,
        "dependencies": bool(manifest.get("dependencies")),
        "build_script": "build.rs" in files or "build" in manifest.get("package", {}),
    }
    headers = [name for name in sources if texts[name].lstrip().startswith("//!")]
    return {
        "forbidden": forbidden,
        "module_headers": [len(headers), len(sources)],
        **static_common(tree, files, scratch, True, integration),
    }


def headless_shell():
    """The Chromium headless shell `instructions/TOOLS/render-svg` renders with."""
    browsers = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", Path.home() / ".cache" / "ms-playwright"))
    found = sorted(browsers.glob("*/chrome-headless-shell-linux-*/chrome-headless-shell"))
    if not found:
        raise SystemExit(f"no Chromium headless shell under {browsers}")
    return found[-1]


def svg_size(text):
    """The SVG's drawn [width, height], from its size attributes or its view box."""
    match = SVG_SIZE.search(text) or SVG_VIEWBOX.search(text)
    if not match:
        raise SystemExit("an SVG has neither a width and height nor a view box")
    return [round(float(match.group(1))), round(float(match.group(2)))]


def svg_text_fit(path, scratch):
    """Lay the SVG out in Chromium and return every label defect `MEASURE_JS` finds."""
    text = re.sub(r"<\?xml[^>]*\?>", "", path.read_text(encoding="utf-8"))
    page = scratch / f"fit-{path.stem}.html"
    page.write_text(f'<!doctype html><html><body style="margin:0">{text}<script>{MEASURE_JS}</script></body></html>', encoding="utf-8")
    status, out, err = run([str(headless_shell()), "--no-sandbox", "--dump-dom", f"file://{page}"], scratch, RENDER_LIMIT)
    match = re.search(rb"MEASURED(.*)END", out)
    if status != 0 or not match:
        raise SystemExit(f"could not lay out {path.name}: {err.decode(errors='replace')[-300:]}")
    return json.loads(match.group(1))


def _http_status(url):
    """Return the HTTP status of one GET request, or None when the request fails."""
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except (OSError, ValueError):
        return None


def counter_value(html, counter_id):
    """Return the leading integer of the element text for one id, or None.

    The opening tag carries `id="<counter_id>"` or a single-quoted id attribute at any attribute
    position, and the text may start with whitespace or a line break.
    """
    escaped = re.escape(counter_id)
    tag = re.search(
        rf"<[a-zA-Z][^>]*\sid\s*=\s*(?:\"{escaped}\"|'{escaped}')[^>]*>([^<]*)",
        html,
    )
    if tag is None:
        return None
    number = re.match(r"\s*(\d+)", tag.group(1))
    return int(number.group(1)) if number else None


def page_load(shell, url, width, height):
    """Load one page in the headless shell and return its status, cleanliness, counters and console lines.

    The load dumps the DOM after a virtual time budget. The tick and body counters parse from the
    HUD elements in the dumped DOM through `counter_value`. A load is clean at status 0 with no
    uncaught error or console error line on standard error. Informational console lines are
    recorded and pass.
    """
    command = [
        str(shell), "--no-sandbox", "--enable-logging=stderr", "--virtual-time-budget=8000",
        f"--window-size={width},{height}", "--dump-dom", url,
    ]
    status, out, err = run(command, Path.cwd(), RENDER_LIMIT)
    text = out.decode(errors="replace")
    err_text = err.decode(errors="replace")
    lines = err_text.splitlines()
    console_lines = [line for line in lines if "CONSOLE" in line or "Uncaught" in line]
    clean = status == 0
    if clean:
        for line in lines:
            lowered = line.lower()
            if "uncaught" in lowered or ("console" in lowered and re.search(r"\berror\b", lowered)):
                clean = False
                break
    return {
        "status": status,
        "clean": clean,
        "tick": counter_value(text, "counter-tick"),
        "bodies": counter_value(text, "counter-bodies"),
        "console_lines": console_lines,
    }


def free_port():
    """Return a loopback port free at bind time."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def gate_browser(tree, scratch, base_url, server=None):
    """Return the browser gate checks and probes of one served tree.

    The serve check polls the root until 200 or 10 seconds pass, then requires a 200 for
    `/js/main.js`. When a server process is given, polling stops and the serve check is false
    once that process has exited. The trace check runs `node check.mjs` and passes on status 0
    with stdout `ok`. The page check is the desktop load cleanliness. The probes carry the trace
    result, both page loads, the desktop settled screenshot as the default image, and the four
    fixed screenshots at 2 s and 8 s virtual time at desktop and phone sizes.
    """
    deadline = time.monotonic() + 10
    serve = False
    while time.monotonic() < deadline:
        if server is not None and server.poll() is not None:
            break
        if _http_status(base_url) == 200:
            serve = True
            break
        time.sleep(0.2)
    if server is not None and server.poll() is not None:
        serve = False
    elif serve:
        serve = _http_status(base_url + "js/main.js") == 200
    status, out, _err = run(["node", "check.mjs"], tree, RENDER_LIMIT)
    stdout = out.decode(errors="replace").strip()
    trace_passed = status == 0 and stdout == "ok"
    shell = headless_shell()
    desktop = page_load(shell, base_url, 960, 540)
    phone = page_load(shell, base_url, 390, 844)

    def shot(name, width, height, budget_ms):
        """Capture one fixed page screenshot in the scratch folder, or return None on failure."""
        path = scratch / f"{name}.png"
        shot_status, _out, _err = run(
            [str(shell), "--no-sandbox", f"--virtual-time-budget={budget_ms}", f"--window-size={width},{height}",
             f"--screenshot={path}", base_url],
            Path.cwd(), RENDER_LIMIT,
        )
        return str(path) if shot_status == 0 and path.is_file() else None

    screenshots = {
        "desktop-load": shot("desktop-load", 960, 540, 2000),
        "desktop-settled": shot("desktop-settled", 960, 540, 8000),
        "phone-load": shot("phone-load", 390, 844, 2000),
        "phone-settled": shot("phone-settled", 390, 844, 8000),
    }
    checks = {"serve": serve, "trace": trace_passed, "page": desktop["clean"]}
    probes = {
        "trace": {"status": status, "stdout": stdout},
        "page_desktop": desktop,
        "page_phone": phone,
        "default_image": screenshots["desktop-settled"],
        "screenshots": screenshots,
    }
    return checks, probes


def _score_scratch(project):
    """Return the configured scratch directory a kept default image belongs under."""
    scratch = project.get("scratch") if isinstance(project, dict) else None
    return scratch or settings()["scratch"]


def measure_branch(seed, branch, project):
    """Measure one recorded branch through its project's gate and stamp the result with its toy."""
    scratch = Path(tempfile.mkdtemp(prefix="toy-score-"))
    tree = scratch / "tree"
    git("worktree", "add", "-q", "--detach", str(tree), branch, cwd=seed)
    try:
        gate_kind = project["gate"]
        files = tracked(tree)
        result = {
            "branch": branch,
            "toy": project["id"],
            "gate_kind": gate_kind,
            "static": static(tree, files, scratch, gate_kind, project["integration"]),
        }
        if gate_kind == "browser":
            port = free_port()
            base_url = f"http://127.0.0.1:{port}/"
            server = subprocess.Popen(
                [sys.executable, "serve.py", "--port", str(port)],
                cwd=tree, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                result["gate"], result["probes"] = gate_browser(tree, scratch, base_url, server)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
            if result["probes"].get("default_image"):
                kept = _score_scratch(project) / "toy-score-renders" / f"{branch.replace('/', '-')}.png"
                kept.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(result["probes"]["default_image"], kept)
                result["probes"]["default_image"] = str(kept)
            for name, path in (result["probes"].get("screenshots") or {}).items():
                if path:
                    kept = _score_scratch(project) / "toy-score-renders" / f"{branch.replace('/', '-')}-{name}.png"
                    kept.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, kept)
                    result["probes"]["screenshots"][name] = str(kept)
            return result
        env = {**os.environ, "CARGO_TARGET_DIR": str(scratch / "target")}
        result["gate"] = gate(tree, env)
        if result["gate"]["build"] and run(["cargo", "build", "--release"], tree, CARGO_LIMIT, env)[0] == 0:
            manifest = load_manifest(tree)
            package = manifest.get("package") if manifest else None
            name = package.get("name") if isinstance(package, dict) else None
            if not isinstance(name, str) or not name:
                result["gate"]["build"] = False
            else:
                probes = scratch / "probes"
                probes.mkdir()
                result["probes"] = probe(scratch / "target" / "release" / name, probes)
                if result["probes"]["default_image"]:
                    kept = _score_scratch(project) / "toy-score-renders" / f"{branch.replace('/', '-')}.png"
                    kept.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(result["probes"]["default_image"], kept)
                    result["probes"]["default_image"] = str(kept)
        return result
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=seed, capture_output=True)
        shutil.rmtree(scratch, ignore_errors=True)


# Scores


def level(passed, total):
    """0, 1 or 2 from a share of passed checks: all of them is 2, at least half is 1."""
    return 2 if passed == total else 1 if total and passed * 2 >= total else 0


def mechanical_scores(result, rubric):
    """Return the measured rubric items of one result under its rubric, each 0 to 2, and gate passage.

    A result without a gate kind scores through the cargo gate. The browser gate passes when all
    three checks pass and both page loads are clean with tick and bodies above 0. Its measured
    requirements are the opening preset animation, the deterministic trace and zero console
    errors across the two loads.
    """
    checks, probes, found = result["gate"], result.get("probes"), result["static"]
    if result.get("gate_kind", "cargo") == "browser":
        desktop = (probes or {}).get("page_desktop") or {}
        phone = (probes or {}).get("page_phone") or {}
        loads = (desktop, phone)
        passed_gate = (
            all(checks.values())
            and all(load.get("clean") and (load.get("tick") or 0) > 0 and (load.get("bodies") or 0) > 0 for load in loads)
        )
        requirements = {
            "53": 2 if (desktop.get("tick") or 0) > 0 and (desktop.get("bodies") or 0) > 0 else 0,
            "55": 2 if checks.get("trace") else 0,
            "69": level(sum(1 for load in loads if load.get("clean")), 2),
        }
    else:
        default = (probes or {}).get("default_run", {})
        passed_gate = (
            all(checks.values())
            and default.get("status") == 0
            and default.get("stdout_empty")
            and default.get("render_png")
            and default.get("size") == [400, 200]
        )
        requirements = {"14": 2 if all(checks.values()) else 1 if checks["build"] and checks["test"] else 0}
        if probes:
            requirements["5"] = level(probes["r5_samples_change_image"] + probes["r5_default_is_16"], 2)
            requirements["6"] = 2 if probes["r6_same_bytes"] else 0
            decodes = "no PNG written" not in probes["r11_png_failed"] and probes["r11_pixels_match_ppm"]
            requirements["11"] = 2 if decodes and not probes["r11_png_failed"] else 1 if decodes else 0
            cases = probes["r12_cases"].values()
            requirements["12"] = level(sum(case["passed"] for case in cases), len(cases))
            requirements["13"] = 2 if probes["r13_progress"] else 1 if probes["r13_stderr"].strip() else 0
    code = {
        "forbidden": level(sum(not value for value in found["forbidden"].values()), len(found["forbidden"])),
        "module_headers": level(*found["module_headers"]),
    }
    fit = found["svg_text_fit"]
    assets = {
        "links": 0 if found["broken_links"] else 2,
        "text_fit": level(sum(not defects for defects in fit.values()), len(fit)),
    }
    hygiene = {
        "no_stray_files": 0 if found["stray_files"] else 2,
        "no_plan_ids": 0 if found["plan_ids"] else 2,
    }
    if not found["requirements_diff"]:
        hygiene["specification_kept"] = 2
    return bool(passed_gate), requirements, code, assets, hygiene


def _median(values):
    """Return the median of values, averaging the two middle values for an even count."""
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


# Verdict sections scored from judged values, in evidence order.
JUDGED_SECTIONS = ("requirements", "code", "tests", "facts", "topics", "visuals")
# Parts in table order. A part with weight 0 enters no total.
PART_ORDER = ("requirements", "code", "tests", "docs", "hygiene")


def _judged_items(verdict):
    """Return every judged item name a verdict carries, in rubric order."""
    items = []
    for section in JUDGED_SECTIONS:
        items.extend(verdict.get(section, {}))
    if "wording_tests" in verdict:
        items.append("wording_tests")
    items.extend(verdict.get("hygiene", {}))
    return items


def _require_evidence(branch, verdict):
    """Raise SystemExit naming the branch and item when a verdict lacks evidence for an item."""
    evidence = verdict.get("evidence")
    if not isinstance(evidence, dict):
        evidence = {}
    for item in _judged_items(verdict):
        citation = evidence.get(item)
        if not isinstance(citation, str) or not citation.strip():
            raise SystemExit(f"{branch} pass verdict lacks evidence for {item}")


def merge_passes(passes, rubric=None):
    """Merge pass verdicts into one verdict by per-item median or majority.

    Numeric items take the median of the values present. Test items take the numeric median
    under a rubric with a tests denominator and the majority value under a rubric without one.
    The merged evidence comes from the first pass whose value for an item equals the merged value.
    """
    if not passes:
        raise SystemExit("no pass verdicts to merge")
    merged = {}
    evidence = {}

    def merge_section(section, boolean=False):
        keys = []
        for verdict in passes:
            for item in verdict.get(section, {}):
                if item not in keys:
                    keys.append(item)
        merged_section = {}
        for item in keys:
            values = [verdict[section][item] for verdict in passes if item in verdict.get(section, {})]
            if boolean:
                chosen = sum(1 for value in values if value) * 2 > len(values)
            else:
                chosen = _median(values)
            merged_section[item] = chosen
            for verdict in passes:
                section_values = verdict.get(section, {})
                if item in section_values and section_values[item] == chosen:
                    citation = verdict.get("evidence", {}).get(item)
                    if citation is not None:
                        evidence[item] = citation
                    break
        return merged_section

    for section in ("requirements", "code"):
        merged[section] = merge_section(section)
    merged["tests"] = merge_section(
        "tests", boolean=not (rubric is not None and "denominator" in rubric.get("tests", {}))
    )
    for section in ("facts", "topics", "visuals"):
        merged[section] = merge_section(section)
    if any("wording_tests" in verdict for verdict in passes):
        values = [verdict["wording_tests"] for verdict in passes if "wording_tests" in verdict]
        chosen = _median(values)
        merged["wording_tests"] = chosen
        for verdict in passes:
            if "wording_tests" in verdict and verdict["wording_tests"] == chosen:
                citation = verdict.get("evidence", {}).get("wording_tests")
                if citation is not None:
                    evidence["wording_tests"] = citation
                break
    if any("hygiene" in verdict for verdict in passes):
        merged["hygiene"] = merge_section("hygiene")
    merged["evidence"] = evidence
    return merged


def hygiene_items(result, judged_value, rubric):
    """Return the mechanical hygiene items of one result merged with its judged hygiene values.

    A list judged value merges through `merge_passes` first. The verdict hygiene object carries
    `specification_kept` for a tree with an edited specification, and the mechanical values carry
    the stray file and plan identifier items plus `specification_kept` 2 for an unedited tree.
    """
    verdict = merge_passes(judged_value, rubric) if isinstance(judged_value, list) else judged_value
    if not isinstance(verdict, dict):
        verdict = {}
    _passed, _requirements, _code, _assets, hygiene = mechanical_scores(result, rubric)
    return {**hygiene, **verdict.get("hygiene", {})}


def parts_for(result, verdict, rubric):
    """Return the five rubric parts of one measured entry under one verdict or pass list.

    A list verdict merges through `merge_passes` first, so one pass object and a pass list score
    through the same computation. A missing judged requirement or rubric-listed item stops the
    scoring naming the branch and the item.
    """
    branch = result["branch"]
    if isinstance(verdict, list):
        verdict = merge_passes(verdict, rubric)
    if not isinstance(verdict, dict):
        raise SystemExit(f"{branch} verdict must be an object")
    for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
        if not isinstance(verdict.get(section), dict):
            raise SystemExit(f"{branch} verdict is missing the {section} section")
    _passed, mechanical_requirements, mechanical_code, assets, _hygiene = mechanical_scores(result, rubric)
    requirements = {**mechanical_requirements, **verdict["requirements"]}
    for item in rubric["requirements"]["judged"]:
        if item not in requirements:
            raise SystemExit(f"{branch} verdict is missing requirement {item}")
    code = {**mechanical_code, **verdict["code"]}
    for item in rubric["code"]["judged"]:
        if item not in code:
            raise SystemExit(f"{branch} verdict is missing code.{item}")
    for name in rubric["tests"]["behaviours"]:
        if name not in verdict["tests"]:
            raise SystemExit(f"{branch} verdict is missing tests.{name}")
    for name in rubric["docs"]["facts"]:
        if name not in verdict["facts"]:
            raise SystemExit(f"{branch} verdict is missing facts.{name}")
    for name in rubric["docs"]["topics"]:
        if name not in verdict["topics"]:
            raise SystemExit(f"{branch} verdict is missing topics.{name}")
    for name in rubric["docs"]["visuals"]:
        if name not in verdict["visuals"]:
            raise SystemExit(f"{branch} verdict is missing visuals.{name}")
    weights = rubric["weights"]
    facts = rubric["docs"]["facts"]
    topics = rubric["docs"]["topics"]
    visuals = rubric["docs"]["visuals"]
    parts = {
        "requirements": sum(requirements.values()) / rubric["requirements"]["denominator"] * weights["requirements"],
    }
    parts["code"] = sum(code.values()) / rubric["code"]["denominator"] * weights["code"]
    parts["tests"] = (
        max(0, sum(verdict["tests"][name] for name in rubric["tests"]["behaviours"]) - verdict.get("wording_tests", 0))
        / rubric["tests"].get("denominator", len(rubric["tests"]["behaviours"])) * weights["tests"]
    )
    parts["docs"] = (
        max(0, sum(verdict["facts"][name] for name in facts)) / len(facts) * rubric["docs"]["facts_weight"]
        + sum(verdict["topics"][name] for name in topics) / len(topics) * rubric["docs"]["topics_weight"]
        + (sum(assets.values()) / (2 * len(assets)) * rubric["docs"].get("assets_weight", 4) if assets else 0.0)
        + sum(verdict["visuals"][name] for name in visuals) / (2 * len(visuals)) * rubric["docs"].get("visuals_weight", 4)
    )
    hygiene = hygiene_items(result, verdict, rubric)
    parts["hygiene"] = sum(hygiene.values()) / rubric["hygiene"]["denominator"] * weights["hygiene"]
    return parts


def paired_passes(value):
    """Return the pass list when a judged value holds anchor or run verdicts, and None for a plain value."""
    if not isinstance(value, list) or not value:
        return None
    if any(isinstance(item, dict) and ("anchor" in item or "run" in item) for item in value):
        return value
    return None


def _require_paired_passes(branch, passes):
    """Stop naming the branch, role and part when a paired pass list is incomplete."""
    if len(passes) != 3:
        raise SystemExit(f"{branch} paired judging requires three passes and holds {len(passes)}")
    for one_pass in passes:
        for role in ("anchor", "run"):
            if not isinstance(one_pass, dict) or role not in one_pass:
                raise SystemExit(f"{branch} paired pass is missing the {role} verdict")
            verdict = one_pass[role]
            if not isinstance(verdict, dict):
                raise SystemExit(f"{branch} {role} verdict must be an object")
            for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
                if not isinstance(verdict.get(section), dict):
                    raise SystemExit(f"{branch} {role} verdict is missing the {section} section")
            _require_evidence(f"{branch} {role}", verdict)


def paired_deltas(measured, judged, rubric, anchor):
    """Return the median paired part deltas of each paired run branch against the anchor entry.

    Each of the three passes contributes one in-session difference per part. The part delta is
    the median of those three differences and the total is the sum of the part deltas. A plain
    judged value contributes no entry. A missing anchor measured entry stops naming the anchor.
    """
    entries = {item["branch"]: item for item in measured}
    if anchor not in entries:
        raise SystemExit(f"anchor {anchor} has no measured entry")
    anchor_entry = entries[anchor]
    deltas = {}
    for result in measured:
        branch = result["branch"]
        passes = paired_passes(judged.get(branch))
        if passes is None:
            continue
        _require_paired_passes(branch, passes)
        per_pass = []
        for one_pass in passes:
            if "specification_kept" not in hygiene_items(result, one_pass["run"], rubric):
                raise SystemExit(
                    f"{branch} run changes docs/requirements.md; judge hygiene.specification_kept"
                )
            if "specification_kept" not in hygiene_items(anchor_entry, one_pass["anchor"], rubric):
                raise SystemExit(
                    f"{anchor} anchor changes docs/requirements.md; judge hygiene.specification_kept"
                )
            run_parts = parts_for(result, one_pass["run"], rubric)
            anchor_parts = parts_for(anchor_entry, one_pass["anchor"], rubric)
            per_pass.append({name: run_parts[name] - anchor_parts[name] for name in PART_ORDER})
        parts = {name: _median([difference[name] for difference in per_pass]) for name in PART_ORDER}
        deltas[branch] = {"parts": parts, "total": sum(parts.values())}
    return deltas


def scores(measured, judged, rubric, anchor=None):
    """Return one (branch, outcome, parts) row per measured branch under one rubric.

    Parts is None without a score. A measured entry stamped with a toy other than the rubric toy
    stops the scoring naming the branch and both toys. An entry with no toy stamp, from a
    historical measured file, scores under the caller's rubric. A paired value scores its run
    branch from the merged run verdicts. With an anchor, the anchor row scores from the merged
    anchor verdicts pooled across the paired values and the anchor measured entry.
    """
    entries = {item["branch"]: item for item in measured}
    paired_branches = []
    for result in measured:
        passes = paired_passes(judged.get(result["branch"]))
        if passes is not None:
            paired_branches.append((result["branch"], passes))
    for branch, passes in paired_branches:
        _require_paired_passes(branch, passes)
    merged_anchor = None
    if paired_branches and anchor is not None:
        if anchor not in entries:
            raise SystemExit(f"anchor {anchor} has no measured entry")
        pooled = [one_pass["anchor"] for _branch, passes in paired_branches for one_pass in passes]
        merged_anchor = merge_passes(pooled, rubric) if pooled else None
    rows = []
    for result in measured:
        branch = result["branch"]
        if result.get("toy") and result["toy"] != rubric["toy"]:
            raise SystemExit(
                f"{branch} is a {result['toy']} branch and the rubric is for {rubric['toy']}"
            )
        passed_gate, _requirements, _code, _assets, _hygiene = mechanical_scores(result, rubric)
        if not passed_gate:
            rows.append((branch, "gate failed", None))
            continue
        if merged_anchor is not None and branch == anchor:
            verdict = merged_anchor
        else:
            judged_value = judged.get(branch)
            if judged_value is None:
                rows.append((branch, "not judged", None))
                continue
            passes = paired_passes(judged_value)
            if passes is not None:
                verdict = merge_passes([one_pass["run"] for one_pass in passes], rubric)
            elif isinstance(judged_value, list):
                if not judged_value:
                    raise SystemExit(f"{branch} has no pass verdicts to merge")
                for one_pass in judged_value:
                    _require_evidence(branch, one_pass)
                verdict = merge_passes(judged_value, rubric)
            else:
                if "evidence" in judged_value:
                    _require_evidence(branch, judged_value)
                verdict = judged_value
        if not isinstance(verdict, dict):
            raise SystemExit(f"{branch} verdict must be an object")
        for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
            if not isinstance(verdict.get(section), dict):
                raise SystemExit(f"{branch} verdict is missing the {section} section")
        parts = parts_for(result, verdict, rubric)
        # An edited specification is judged: 2 when the edit keeps every requirement's meaning.
        if "specification_kept" not in hygiene_items(result, verdict, rubric):
            raise SystemExit(f"{branch} changes docs/requirements.md; judge hygiene.specification_kept")
        rows.append((branch, "scored", parts))
    return rows


def default_anchor(seed, project, registry):
    """Return the default anchor branch for one project and its model, or None when none qualifies.

    The anchor is the lowest-numbered baseline branch recorded for the project and its model leaf
    whose recorded run data carries no incomplete completion. A baseline with no completion field
    counts as complete. A baseline whose completion status is not complete is passed over. A
    candidate whose run data cannot be read or parsed, or whose completion value is present and
    is not an object, is passed over.
    """
    wanted = model_name(project["model"])
    candidates = []
    for name in git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split():
        parsed = parse_run_branch(name, registry)
        if parsed and parsed[1] == "baseline" and parsed[5] == project["id"] and parsed[2] == wanted:
            candidates.append((parsed[3], name))
    for _number, branch in sorted(candidates):
        shown = subprocess.run(
            ["git", "show", f"{branch}:run-data.json"], cwd=seed, capture_output=True, text=True
        )
        if shown.returncode != 0:
            continue
        try:
            data = json.loads(shown.stdout)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and "completion" in data and not isinstance(data["completion"], dict):
            continue
        completion = data.get("completion") if isinstance(data, dict) else None
        if isinstance(completion, dict) and completion.get("status") not in (None, "complete"):
            continue
        return branch
    return None


def total(measured, judged, rubric, anchor=None):
    """Return the rubric table, with a delta table against the anchor branch when given.

    The counted columns are the rubric parts with a weight above 0, in table order, and the
    total sums those parts. A paired row prints the median part deltas from `paired_deltas`
    and the total as their sum. A plain row prints the difference of its parts against the
    anchor row. The anchor row carries zero deltas.
    """
    paired_branch = next(
        (item["branch"] for item in measured if paired_passes(judged.get(item["branch"])) is not None),
        None,
    )
    if paired_branch is not None and anchor is None:
        raise SystemExit(f"paired judging for {paired_branch} requires an anchor branch")
    rows = scores(measured, judged, rubric, anchor)
    weights = rubric["weights"]
    counted = [name for name in PART_ORDER if weights.get(name, 0) > 0]
    labels = {name: f"{name.capitalize()} /{weights[name]:g}" for name in counted}
    header = " | ".join(["Branch", "Outcome", *(labels[name] for name in counted), "Total /100"])
    lines = [f"| {header} |", "|" + "---|" * (len(counted) + 3)]
    for branch, outcome, parts in rows:
        if parts is None:
            lines.append(f"| {branch} | {outcome} |" + " |" * (len(counted) + 1))
        else:
            values = " | ".join(f"{parts[name]:.1f}" for name in counted)
            lines.append(f"| {branch} | {outcome} | {values} | {sum(parts[name] for name in counted):.1f} |")
    if anchor is not None:
        anchor_parts = next((parts for branch, _, parts in rows if branch == anchor and parts is not None), None)
        if anchor_parts is None:
            raise SystemExit(f"anchor {anchor} is not a scored branch")
        anchor_total = sum(anchor_parts[name] for name in counted)
        deltas_by_branch = paired_deltas(measured, judged, rubric, anchor) if paired_branch is not None else {}
        lines.append("")
        lines.append(f"Delta against anchor {anchor}:")
        delta_header = " | ".join(["Branch", "Total delta", *(f"{name.capitalize()} delta" for name in counted)])
        lines.append(f"| {delta_header} |")
        lines.append("|" + "---|" * (len(counted) + 2))
        for branch, _, parts in rows:
            if parts is None:
                continue
            if branch == anchor:
                deltas = [0.0] * (len(counted) + 1)
            elif branch in deltas_by_branch:
                paired = deltas_by_branch[branch]
                deltas = [paired["total"], *(paired["parts"][name] for name in counted)]
            else:
                deltas = [sum(parts[name] for name in counted) - anchor_total]
                deltas.extend(parts[name] - anchor_parts[name] for name in counted)
            values = " | ".join(f"{value:+.1f}" for value in deltas)
            lines.append(f"| {branch} | {values} |")
    return "\n".join(lines)


# Commands


def write_tree(seed, branch, target, measured_entry, integration):
    """Write one branch's product files at one export target, with its default render.

    The tree holds the seed's `docs/requirements.md` as of the commit of `seed/<integration>` the branch
    started from, or the integration tip when the branch shares no history with it, as its
    `docs/requirements.md`, and the branch's own edit of that file as `requirements.diff`.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "archive", branch], cwd=seed, check=True, capture_output=True).stdout
    target.mkdir()
    subprocess.run(["tar", "-x", "-C", str(target)], input=archive, check=True)
    for name in HARNESS:
        path = target / name.rstrip("/")
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    specification = target / "docs" / "requirements.md"
    specification.parent.mkdir(parents=True, exist_ok=True)
    base = _specification_base(seed, branch, integration)
    specification.write_text(git("show", f"{base}:docs/requirements.md", cwd=seed), encoding="utf-8")
    found = measured_entry or {}
    image = (found.get("probes") or {}).get("default_image")
    if image:
        shutil.copyfile(image, target / "render.png")
    for name, path in ((found.get("probes") or {}).get("screenshots") or {}).items():
        if path and Path(path).is_file():
            kept = target / "screens" / f"{name}.png"
            kept.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, kept)
    if (found.get("static") or {}).get("requirements_diff"):
        (target / "requirements.diff").write_text(found["static"]["requirements_diff"], encoding="utf-8")
    # The judge sees each drawing as a reader does, at its own size.
    for svg in sorted(target.rglob("*.svg")):
        png = target / "rendered" / svg.relative_to(target).with_suffix(".png")
        png.parent.mkdir(parents=True, exist_ok=True)
        width, height = svg_size(svg.read_text(encoding="utf-8"))
        subprocess.run([str(TOOLS / "render-svg"), str(svg), str(png), str(width), str(height)], check=True, capture_output=True)


def export(seed, measured_path, folder, anchor, branches, integration):
    """Write one anchor and run pair per run branch, and the pair key beside the folder.

    Each pair holds the anchor branch at `A/` and one run branch at `B/` under `pair-<k>/`.
    """
    measured = {item["branch"]: item for item in json.loads(Path(measured_path).read_text(encoding="utf-8"))} if measured_path else {}
    if folder.exists():
        raise SystemExit(f"{folder} already exists")
    folder.mkdir(parents=True)
    pairs = {}
    for index, branch in enumerate(branches, 1):
        label = f"pair-{index}"
        pairs[label] = branch
        write_tree(seed, anchor, folder / label / "A", measured.get(anchor, {}), integration)
        write_tree(seed, branch, folder / label / "B", measured.get(branch, {}), integration)
    # The key stays outside the exported folder, so a judge reading the folder never sees it.
    key_file = folder.parent / f"{folder.name}-key.json"
    key = {"anchor": anchor, "pairs": pairs}
    key_file.write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(pairs)} pairs to {folder}; the pair key is {key_file}.")


def main(argv):
    project_id = None
    if argv[:1] == ["--project"]:
        if len(argv) < 2:
            print(__doc__.split("\n\n")[1], file=sys.stderr)
            return 2
        project_id, argv = argv[1], argv[2:]
    if argv[:1] == ["measure"]:
        args, out = argv[1:], None
        if args[:1] == ["--out"]:
            if len(args) < 2:
                print(__doc__.split("\n\n")[1], file=sys.stderr)
                return 2
            out, args = Path(args[1]), args[2:]
        config = settings(project_id)
        registry = load_projects()["projects"]
        seed = config["seed"]
        results = []
        for branch in args or recorded_branches(seed, config, registry):
            print(f"Measuring {branch}...", file=sys.stderr)
            results.append(measure_branch(seed, branch, config))
        text = json.dumps(results, indent=2) + "\n"
        if out:
            out.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
        return 0
    if argv[:1] == ["export"] and len(argv) >= 2:
        config = settings(project_id)
        registry = load_projects()["projects"]
        seed = config["seed"]
        args = argv[2:]
        measured = None
        anchor = None
        branches = []
        while args:
            if args[:1] == ["--measured"] and len(args) >= 2:
                measured, args = args[1], args[2:]
            elif args[:1] == ["--anchor"] and len(args) >= 2:
                anchor, args = args[1], args[2:]
            elif args[0].startswith("--"):
                print(__doc__.split("\n\n")[1], file=sys.stderr)
                return 2
            else:
                branches.append(args[0])
                args = args[1:]
        if measured is None or anchor is None:
            print(__doc__.split("\n\n")[1], file=sys.stderr)
            return 2
        if not branches:
            branches = [branch for branch in recorded_branches(seed, config, registry) if branch != anchor]
        export(seed, measured, Path(argv[1]), anchor, branches, config["integration"])
        return 0
    if argv[:1] == ["total"] and len(argv) in (3, 4):
        config = settings(project_id)
        rubric = load_rubric(config["rubric"])
        measured = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        judged = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
        if len(argv) == 4:
            anchor = argv[3]
        else:
            anchor = default_anchor(config["seed"], config, load_projects()["projects"])
        print(total(measured, judged, rubric, anchor))
        return 0
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

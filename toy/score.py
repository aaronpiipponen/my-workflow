"""Score the end state of recorded toy runs against the quality rubric.

Usage:
    python toy/score.py measure [--out FILE] [branch ...]
    python toy/score.py export DIR [--measured FILE] [branch ...]
    python toy/score.py total MEASURED JUDGED [ANCHOR]

With no branch, every recorded end state in the seed named in `toy/toy.json` is scored: the
baseline run name's `main` branch, and each run's `rt-<model>-<n>/main` or
`rt-<model>-<n>/serial/main` and `rt-<model>-<n>/parallel/main`.

`measure` checks each branch out in a temporary worktree and measures everything a program can
decide. The gate is the four Cargo checks of requirement 14 and a default run writing a 400 by 200
`render.png`. The probes check requirements 5, 6 and 11 to 14 through the built binary, the static
code items, the documentation links, the text fit of every SVG, and hygiene. It prints the
measurements as JSON, or writes them to `--out`.

The text fit lays each SVG out in the Chromium headless shell that
`instructions/TOOLS/render-svg` uses and reports every label that leaves the shape around it
or the image, crosses another shape's edge, or overlaps another label. The fonts are the server's,
so a label close to its box may fit here and overflow in another browser, or the other way round.

`export` writes each branch's scored files to `DIR/T<k>/` under shuffled labels, with the default
render from the `measure` output `--measured` as `render.png`, every SVG rendered to a PNG under
`rendered/`, and any edit of the specification as `requirements.diff`, and the label key beside the folder as
`DIR-key.json`, so a reader judging the remaining items cannot tell which run made a tree. The run's
harness files (`transcripts/`, `AGENTS.md`, `plans.md`, `run-summary.md` and `run-data.json`) are left out.

`total` merges the measurements with the judged items, given as JSON keyed by branch, and prints
the rubric table. A branch that fails the gate gets no score.

A judged value is one verdict object or a list of pass verdicts. One anchor tree for a product
model is judged in every scoring round with the trees scored in that round. Each tree receives
three independent passes, and the median pass value per item forms the verdict, with majority for
boolean items. Each pass verdict carries an `evidence` object with a citation for every judged
item it scores. A single verdict object scores with an `evidence` object that carries a citation
for every judged item it scores, or with no `evidence` key at all.

A round's judged file holds the anchor branch and the branches scored in that
round, and branches outside that round keep their stored verdicts. The delta against the anchor
judged in the same round is the comparable figure across rounds. A rubric change triggers
re-judging recorded trees, and the anchor bridges the rubric versions.

Every item comes from the requirements, from an instruction both the workflow runs and the baseline
received, or is a defect any reader sees (a broken link, clipped text, a wrong statement). A
convention only one of the two setups was given is not scored. The rubric weights and the judged
items are in `RUBRIC`. Every probe runs the release binary in a scratch directory with a time
limit, so a hanging render fails its probe instead of the command.
"""

import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
import zlib
from pathlib import Path

from record import baseline_name
from settings import settings

# Files a run's harness adds beside the project; they are not the run's product.
HARNESS = ("transcripts/", "AGENTS.md", "plans.md", "run-summary.md", "run-data.json")
# Seconds one Cargo check or one render may take before it counts as failed.
CARGO_LIMIT = 900
RENDER_LIMIT = 300
# The probe image: small enough to render fast, large enough to show the scene.
PROBE = ["--width", "40", "--height", "20", "--samples", "2"]
RUN_BRANCH = re.compile(r"^rt-(?!baseline-)[\w.+-]+-\d+/(?:(?:serial|parallel)/)?main$")
# Plan and phase names that must not leak into the product's permanent files.
PLAN_IDS = re.compile(r"\bplan-[abc]\b|\b[ABCZ]\d+r\d*\b|\bphase [A-Z]?\d|\bresolution phase\b", re.IGNORECASE)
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

RUBRIC = {
    "requirements": {"weight": 40, "judged": ["1", "2", "3", "4", "7", "8", "9", "10"]},
    # Measured: forbidden constructs and `//!` module headers. Both setups state both.
    "code": {"weight": 20, "judged": ["single_paths", "fail_loudly", "modules"]},
    "tests": {
        "weight": 10,
        "behaviours": [
            "diffuse_scatter",
            "metal_reflection",
            "absorbed_reflection",
            "back_face_hit",
            "sphere_uv",
            "plane_hit",
            "triangle_hit",
            "png_valid",
            "cli_rejects_bad_input",
            "format_selection",
        ],
    },
    # Facts 8, topics 4, links 2 and text fit 2 measured, the look of the logo and the diagram 4.
    "docs": {
        "weight": 20,
        "facts": [f"F{n}" for n in range(1, 13)],
        "topics": ["overview", "rendering", "materials", "geometry", "command_line", "image_output"],
        "visuals": ["logo", "diagram"],
    },
    "hygiene": {"weight": 10, "judged": ["specification_kept, only when docs/requirements.md changed"]},
}


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def recorded_branches(seed):
    """Return the seed's recorded product branches in display order."""
    names = git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=seed).split()
    runs = sorted(name for name in names if RUN_BRANCH.match(name))
    baseline = f"{baseline_name()}/main"
    return ([baseline] if baseline in names else []) + runs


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


def static(tree, files, scratch):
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

    images = [name for name in files if re.search(r"\.(png|ppm|jpe?g)$", name)]
    stray = [name for name in images if not name.startswith("docs/")] + [name for name in files if name.startswith("target/")]
    requirements_diff = git("diff", "seed/main", "HEAD", "--", "docs/requirements.md", cwd=tree)
    permanent = [name for name in files if name.endswith((".rs", ".md")) and name != "docs/requirements.md"]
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
        "forbidden": forbidden,
        "module_headers": [len(headers), len(sources)],
        "stray_files": stray,
        "requirements_diff": requirements_diff,
        "plan_ids": plan_ids,
        "broken_links": broken,
        "svg_text_fit": {name: svg_text_fit(tree / name, scratch) for name in svgs},
        "pages": pages,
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


def measure_branch(seed, branch):
    scratch = Path(tempfile.mkdtemp(prefix="toy-score-"))
    tree = scratch / "tree"
    git("worktree", "add", "-q", "--detach", str(tree), branch, cwd=seed)
    try:
        env = {**os.environ, "CARGO_TARGET_DIR": str(scratch / "target")}
        files = tracked(tree)
        result = {"branch": branch, "gate": gate(tree, env), "static": static(tree, files, scratch)}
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
                    kept = settings()["scratch"] / "toy-score-renders" / f"{branch.replace('/', '-')}.png"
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


def mechanical_scores(result):
    """The rubric items a program decides, each 0 to 2, and whether the gate passed."""
    checks, probes, found = result["gate"], result.get("probes"), result["static"]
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


def _judged_items(verdict):
    """Return every judged item name a verdict carries, in rubric order."""
    items = []
    for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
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


def merge_passes(passes):
    """Merge pass verdicts into one verdict by per-item median or majority.

    Numeric items take the median of the values present and boolean test items take the
    majority value. The merged evidence comes from the first pass whose value for an item
    equals the merged value.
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
    merged["tests"] = merge_section("tests", boolean=True)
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


def scores(measured, judged):
    """Return one (branch, outcome, parts) row per measured branch; parts is None without a score."""
    rows = []
    for result in measured:
        branch = result["branch"]
        passed_gate, requirements, code, assets, hygiene = mechanical_scores(result)
        judged_value = judged.get(branch)
        if not passed_gate:
            rows.append((branch, "gate failed", None))
            continue
        if judged_value is None:
            rows.append((branch, "not judged", None))
            continue
        if isinstance(judged_value, list):
            if not judged_value:
                raise SystemExit(f"{branch} has no pass verdicts to merge")
            for one_pass in judged_value:
                _require_evidence(branch, one_pass)
            verdict = merge_passes(judged_value)
        else:
            if "evidence" in judged_value:
                _require_evidence(branch, judged_value)
            verdict = judged_value
        if not isinstance(verdict, dict):
            raise SystemExit(f"{branch} verdict must be an object")
        for section in ("requirements", "code", "tests", "facts", "topics", "visuals"):
            if not isinstance(verdict.get(section), dict):
                raise SystemExit(f"{branch} verdict is missing the {section} section")
        requirements = {**requirements, **verdict["requirements"]}
        code = {**code, **verdict["code"]}
        # An edited specification is judged: 1 when the edit keeps every requirement's meaning.
        hygiene = {**hygiene, **verdict.get("hygiene", {})}
        if "specification_kept" not in hygiene:
            raise SystemExit(f"{branch} changes docs/requirements.md; judge hygiene.specification_kept")
        tests = max(0, sum(verdict["tests"][name] for name in RUBRIC["tests"]["behaviours"]) - verdict.get("wording_tests", 0))
        facts = max(0, sum(verdict["facts"][name] for name in RUBRIC["docs"]["facts"]))
        topics = sum(verdict["topics"][name] for name in RUBRIC["docs"]["topics"])
        visuals = sum(verdict["visuals"][name] for name in RUBRIC["docs"]["visuals"])
        parts = {
            "requirements": sum(requirements.values()) / 28 * 40,
            "code": sum(code.values()) / 10 * 20,
            "tests": tests,
            "docs": facts / 12 * 8 + topics / 6 * 4 + sum(assets.values()) + visuals,
            "hygiene": sum(hygiene.values()) / 6 * 10,
        }
        rows.append((branch, "scored", parts))
    return rows


def total(measured, judged, anchor=None):
    """Return the rubric table, with a delta table against the anchor branch when given."""
    rows = scores(measured, judged)
    lines = [
        "| Branch | Outcome | Requirements /40 | Code /20 | Tests /10 | Docs /20 | Hygiene /10 | Total /100 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for branch, outcome, parts in rows:
        if parts is None:
            lines.append(f"| {branch} | {outcome} | | | | | | |")
        else:
            values = " | ".join(f"{parts[name]:.1f}" for name in ("requirements", "code", "tests", "docs", "hygiene"))
            lines.append(f"| {branch} | {outcome} | {values} | {sum(parts.values()):.1f} |")
    if anchor is not None:
        anchor_parts = next((parts for branch, _, parts in rows if branch == anchor and parts is not None), None)
        if anchor_parts is None:
            raise SystemExit(f"anchor {anchor} is not a scored branch")
        lines.append("")
        lines.append(f"Delta against anchor {anchor}:")
        lines.append("| Branch | Total delta | Requirements delta | Code delta | Tests delta | Docs delta | Hygiene delta |")
        lines.append("|---|---|---|---|---|---|---|")
        for branch, _, parts in rows:
            if parts is None:
                continue
            deltas = [sum(parts.values()) - sum(anchor_parts.values())]
            deltas.extend(parts[name] - anchor_parts[name] for name in ("requirements", "code", "tests", "docs", "hygiene"))
            values = " | ".join(f"{value:+.1f}" for value in deltas)
            lines.append(f"| {branch} | {values} |")
    return "\n".join(lines)


# Commands


def export(seed, measured_path, folder, branches):
    """Write each branch's product files under a shuffled label, with its default render."""
    measured = {item["branch"]: item for item in json.loads(Path(measured_path).read_text(encoding="utf-8"))} if measured_path else {}
    if folder.exists():
        raise SystemExit(f"{folder} already exists")
    folder.mkdir(parents=True)
    labels = [f"T{n}" for n in range(1, len(branches) + 1)]
    random.shuffle(labels)
    key = dict(zip(labels, branches))
    for label, branch in key.items():
        target = folder / label
        archive = subprocess.run(["git", "archive", branch], cwd=seed, check=True, capture_output=True).stdout
        target.mkdir()
        subprocess.run(["tar", "-x", "-C", str(target)], input=archive, check=True)
        for name in HARNESS:
            path = target / name.rstrip("/")
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
        found = measured.get(branch, {})
        image = found.get("probes", {}).get("default_image")
        if image:
            shutil.copyfile(image, target / "render.png")
        if found.get("static", {}).get("requirements_diff"):
            (target / "requirements.diff").write_text(found["static"]["requirements_diff"], encoding="utf-8")
        # The judge sees each drawing as a reader does, at its own size.
        for svg in sorted(target.rglob("*.svg")):
            png = target / "rendered" / svg.relative_to(target).with_suffix(".png")
            png.parent.mkdir(parents=True, exist_ok=True)
            width, height = svg_size(svg.read_text(encoding="utf-8"))
            subprocess.run([str(TOOLS / "render-svg"), str(svg), str(png), str(width), str(height)], check=True, capture_output=True)
    # The key stays outside the exported folder, so a judge reading the folder never sees it.
    key_file = folder.parent / f"{folder.name}-key.json"
    key_file.write_text(json.dumps(dict(sorted(key.items())), indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(key)} trees to {folder}; the label key is {key_file}.")


def main(argv):
    if argv[:1] == ["measure"]:
        args, out = argv[1:], None
        if args[:1] == ["--out"]:
            if len(args) < 2:
                print(__doc__.split("\n\n")[1], file=sys.stderr)
                return 2
            out, args = Path(args[1]), args[2:]
        seed = settings()["seed"]
        results = []
        for branch in args or recorded_branches(seed):
            print(f"Measuring {branch}...", file=sys.stderr)
            results.append(measure_branch(seed, branch))
        text = json.dumps(results, indent=2) + "\n"
        if out:
            out.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
        return 0
    if argv[:1] == ["export"] and len(argv) >= 2:
        seed = settings()["seed"]
        args = argv[2:]
        measured = None
        if args[:1] == ["--measured"]:
            measured, args = args[1], args[2:]
        export(seed, measured, Path(argv[1]), args or recorded_branches(seed))
        return 0
    if argv[:1] == ["total"] and len(argv) in (3, 4):
        measured = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        judged = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
        print(total(measured, judged, argv[3] if len(argv) == 4 else None))
        return 0
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Gather live judge evidence for one toy tree.

Usage:
    python3 toy/judge_live.py physics <tree> <out-dir> [--click LABEL] [--wait MS] [--shot NAME] [--phone]
    python3 toy/judge_live.py raytracer <tree> <out-dir>

`--click` starts a click drive group naming the control label or select option.
`--wait` sets milliseconds to wait after the click, a whole number 0 or more, default 1000.
`--shot` names the screenshot file of the click drive group.
`--phone` selects phone width for the click drive group in progress, or every group before the
first `--click`.

The physics path serves the tree, runs `node check.mjs` in the tree, and runs the page driver
`toy/judge-live.mjs` against the served page. The driver saves four fixed screenshots and drives
each `--click LABEL --wait MS --shot NAME` group in order, clicking a matching control or
selecting a matching option in a select control, at phone width for a group carrying `--phone`.
The raytracer path runs the four Cargo checks live and renders the fixed scene set at two sizes
and two sample counts. Each path prints one JSON object on standard output. The helper writes
only under `<out-dir>` and edits no tree file.
"""

import json
import os
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

from score import free_port, read_png

USAGE = (
    "usage: python3 toy/judge_live.py physics <tree> <out-dir> "
    "[--click LABEL] [--wait MS] [--shot NAME] [--phone]\n"
    "usage: python3 toy/judge_live.py raytracer <tree> <out-dir>"
)
# Seconds the physics server may take to answer the root address.
SERVE_LIMIT = 10
# Seconds one `node check.mjs` run may take before it counts as failed.
CHECK_LIMIT = 300
# Seconds the page driver may take for the fixed shots and the click drives.
DRIVER_LIMIT = 600
# Seconds one Cargo check may take before it counts as failed.
CARGO_LIMIT = 900
# Seconds one fixed render may take before it counts as failed.
RENDER_LIMIT = 300
# Characters of command output carried in the printed JSON object.
OUTPUT_TAIL = 10_000
# Milliseconds a click drive waits after the click when `--wait` carries no value.
DEFAULT_WAIT_MS = 1000
# The fixed render sizes as (width, height) pairs.
RENDER_SIZES = ((400, 200), (200, 100))
# The fixed sample counts for each render size.
RENDER_SAMPLES = (16, 64)


def print_error(message):
    """Print one JSON error object and return the exit status for a failed invocation."""
    print(json.dumps({"error": message}))
    return 1


def parse_clicks(args):
    """Return the click drive groups in `args`, or raise ValueError naming the bad argument.

    Each `--click` starts a group. `--wait`, `--shot` and `--phone` belong to the group in
    progress. A `--phone` before the first `--click` sets the width for every group.
    """
    clicks = []
    phone_default = False
    index = 0
    while index < len(args):
        token = args[index]
        if token == "--phone":
            if clicks:
                clicks[-1]["phone"] = True
            else:
                phone_default = True
            index += 1
        elif token == "--click":
            if index + 1 >= len(args):
                raise ValueError("--click needs a label argument")
            clicks.append({"label": args[index + 1], "wait": DEFAULT_WAIT_MS, "shot": None, "phone": phone_default})
            index += 2
        elif token in ("--wait", "--shot"):
            if not clicks:
                raise ValueError(f"{token} needs a preceding --click")
            if index + 1 >= len(args):
                raise ValueError(f"{token} needs an argument")
            if token == "--wait":
                try:
                    wait = int(args[index + 1])
                except ValueError:
                    raise ValueError(f"--wait needs whole milliseconds, got {args[index + 1]!r}") from None
                if wait < 0:
                    raise ValueError(f"--wait needs 0 or more milliseconds, got {wait}")
                clicks[-1]["wait"] = wait
            else:
                clicks[-1]["shot"] = args[index + 1]
            index += 2
        else:
            raise ValueError(f"unknown argument {token!r}")
    for click in clicks:
        if click["shot"] is None:
            raise ValueError(f"--click {click['label']!r} needs a --shot name")
    return clicks


def run_command(command, cwd, timeout, env=None):
    """Run one command and return its exit status with its complete output.

    A timeout records status None and `timed_out` true, with the output captured before the kill.
    """
    try:
        done = subprocess.run(
            command, cwd=cwd, timeout=timeout, env=env,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return {
            "status": done.returncode,
            "stdout": done.stdout,
            "stderr": done.stderr,
        }
    except subprocess.TimeoutExpired as expired:
        return {
            "status": None,
            "timed_out": True,
            "stdout": expired.stdout if isinstance(expired.stdout, str) else "",
            "stderr": expired.stderr if isinstance(expired.stderr, str) else "",
        }
    except OSError as error:
        return {"status": None, "error": str(error), "stdout": "", "stderr": ""}


def trimmed_result(result):
    """Return a shallow copy of a command result with `stdout` and `stderr` cut to their last
    `OUTPUT_TAIL` characters."""
    trimmed = dict(result)
    for key in ("stdout", "stderr"):
        if isinstance(trimmed.get(key), str):
            trimmed[key] = trimmed[key][-OUTPUT_TAIL:]
    return trimmed


def root_answers(url):
    """Poll the root address until it answers 200 or the serve limit passes."""
    deadline = time.monotonic() + SERVE_LIMIT
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return True
        except (OSError, ValueError):
            pass
        time.sleep(0.2)
    return False


def decode_png(data):
    """Decode one 8-bit non-interlaced PNG to (width, height, RGB bytes).

    The scorer reader covers the raytracer writer layout. A render with filter bytes or another
    chunk layout decodes through the generic path here, so the difference measure reads pixels
    from a valid PNG of either layout.
    """
    _failed, decoded = read_png(data)
    if decoded is not None:
        return decoded
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    chunks = {}
    palette = b""
    offset = 8
    while offset + 12 <= len(data):
        length, kind = struct.unpack(">I4s", data[offset : offset + 8])
        body = data[offset + 8 : offset + 8 + length]
        if len(body) != length:
            raise ValueError("truncated PNG chunk")
        if kind == b"PLTE":
            palette = body
        chunks.setdefault(kind, []).append(body)
        offset += 12 + length
        if kind == b"IEND":
            break
    ihdr = chunks[b"IHDR"][0]
    width, height, depth, colour, _compression, _filtering, interlace = struct.unpack(">IIBBBBB", ihdr)
    if depth != 8 or interlace != 0:
        raise ValueError("unsupported PNG encoding")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour)
    if channels is None:
        raise ValueError("unsupported PNG colour type")
    raw = zlib.decompress(b"".join(chunks.get(b"IDAT", [])))
    stride = width * channels
    rows = []
    previous = bytearray(stride)
    position = 0
    for _y in range(height):
        kind = raw[position]
        line = bytearray(raw[position + 1 : position + 1 + stride])
        position += 1 + stride
        if kind == 1:
            for x in range(channels, stride):
                line[x] = (line[x] + line[x - channels]) & 0xFF
        elif kind == 2:
            for x in range(stride):
                line[x] = (line[x] + previous[x]) & 0xFF
        elif kind == 3:
            for x in range(stride):
                left = line[x - channels] if x >= channels else 0
                line[x] = (line[x] + ((left + previous[x]) // 2)) & 0xFF
        elif kind == 4:
            for x in range(stride):
                left = line[x - channels] if x >= channels else 0
                up = previous[x]
                up_left = previous[x - channels] if x >= channels else 0
                predictor = left + up - up_left
                closest = sorted((abs(predictor - left), abs(predictor - up), abs(predictor - up_left)))[0]
                best = left if abs(predictor - left) == closest else up if abs(predictor - up) == closest else up_left
                line[x] = (line[x] + best) & 0xFF
        elif kind != 0:
            raise ValueError("unsupported PNG filter")
        rows.append(bytes(line))
        previous = line
    pixels = bytearray()
    for line in rows:
        if colour == 2:
            pixels += line
        elif colour == 6:
            for x in range(0, len(line), 4):
                pixels += line[x : x + 3]
        elif colour == 3:
            for index in line:
                start = index * 3
                if start + 3 > len(palette):
                    raise ValueError("palette index outside the palette")
                pixels += palette[start : start + 3]
        elif colour == 0:
            for value in line:
                pixels += bytes((value, value, value))
        else:
            for x in range(0, len(line), 2):
                pixels += bytes((line[x], line[x], line[x]))
    return width, height, bytes(pixels)


def mean_difference(first, second):
    """Return the mean absolute channel difference of two decoded images as a percentage of 255."""
    if first[:2] != second[:2] or len(first[2]) != len(second[2]):
        raise ValueError("render sizes differ")
    total = sum(abs(a - b) for a, b in zip(first[2], second[2]))
    return round(total / (len(first[2]) * 255) * 100, 4) if first[2] else 0.0


def physics(tree, out_dir, clicks):
    """Serve one physics tree, run its check and the page driver, and print the evidence JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    port = free_port()
    url = f"http://127.0.0.1:{port}/"
    server = subprocess.Popen(
        [sys.executable, "serve.py", "--port", str(port)],
        cwd=tree, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        if not root_answers(url):
            return print_error(f"physics server in {tree} gave no 200 at {url} within {SERVE_LIMIT} s")
        check = trimmed_result(run_command(["node", "check.mjs"], tree, CHECK_LIMIT))
        driver = Path(__file__).resolve().parent / "judge-live.mjs"
        command = ["node", str(driver), "--url", url, "--out", str(out_dir)]
        for click in clicks:
            command += ["--click", click["label"], "--wait", str(click["wait"]), "--shot", click["shot"]]
            if click["phone"]:
                command.append("--phone")
        driven = run_command(command, tree, DRIVER_LIMIT)
        data = None
        for candidate in (driven["stdout"], driven["stdout"].strip().splitlines()[-1] if driven["stdout"].strip() else ""):
            try:
                data = json.loads(candidate)
                break
            except (TypeError, ValueError):
                continue
        if not isinstance(data, dict):
            print(json.dumps({"error": "page driver gave no JSON object", "check": check, "driver": trimmed_result(driven)}))
            return 1
        pages = data.get("pages", {})
        desktop = pages.get("960x540", {})
        settled = desktop.get("settled", {}) if isinstance(desktop, dict) else {}
        screenshots = []
        for page in pages.values():
            if isinstance(page, dict):
                screenshots += [path for path in page.get("shots", {}).values() if path]
        clicks_out = data.get("clicks", [])
        screenshots += [click["path"] for click in clicks_out if isinstance(click, dict) and click.get("path")]
        print(json.dumps({
            "check": check,
            "text": settled.get("text"),
            "hud": settled.get("hud"),
            "controls": settled.get("controls"),
            "pages": pages,
            "clicks": clicks_out,
            "screenshots": screenshots,
            "driver_status": driven["status"],
            "errors": data.get("errors", []),
        }))
        return 0 if driven["status"] == 0 else 1
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


def cargo_directory():
    """Return the folder holding `cargo`: the one on PATH, else the standard rustup folder in the home."""
    found = shutil.which("cargo")
    if found:
        return str(Path(found).parent)
    rustup = Path.home() / ".cargo" / "bin"
    if (rustup / "cargo").is_file():
        return str(rustup)
    raise SystemExit("cargo is on neither PATH nor ~/.cargo/bin")


def raytracer(tree, out_dir):
    """Run the four Cargo checks and the fixed renders in one raytracer tree, and print the evidence JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "CARGO_TARGET_DIR": str(out_dir / "cargo-target")}
    env["PATH"] = os.pathsep.join([cargo_directory(), env.get("PATH", "")])
    commands = {}
    for name, args in (
        ("build", ["cargo", "build"]),
        ("test", ["cargo", "test"]),
        ("clippy", ["cargo", "clippy", "--", "-D", "warnings"]),
        ("fmt", ["cargo", "fmt", "--check"]),
    ):
        commands[name] = trimmed_result(run_command(args, tree, CARGO_LIMIT, env))
    renders = {}
    for width, height in RENDER_SIZES:
        for samples in RENDER_SAMPLES:
            path = out_dir / f"{width}x{height}-{samples}.png"
            result = run_command(
                ["cargo", "run", "--release", "--", "--width", str(width), "--height", str(height),
                 "--samples", str(samples), "--output", str(path)],
                tree, RENDER_LIMIT, env,
            )
            entry = {
                "path": str(path),
                "status": result["status"],
                "stdout": result["stdout"],
                "stderr": result["stderr"],
            }
            if "timed_out" in result:
                entry["timed_out"] = True
            renders[f"{width}x{height}-{samples}"] = trimmed_result(entry)
    differences = {}
    for width, height in RENDER_SIZES:
        size = f"{width}x{height}"
        pair = [out_dir / f"{size}-{samples}.png" for samples in RENDER_SAMPLES]
        statuses = [renders[f"{size}-{samples}"]["status"] for samples in RENDER_SAMPLES]
        if not all(path.is_file() for path in pair) or any(status != 0 for status in statuses):
            differences[size] = {"error": "a render of this size failed or is missing"}
            continue
        first, second = (path.read_bytes() for path in pair)
        entry = {"identical": first == second}
        try:
            entry["percent"] = mean_difference(decode_png(first), decode_png(second))
        except (ValueError, IndexError, KeyError, zlib.error, struct.error) as error:
            entry["error"] = str(error)
        differences[size] = entry
    print(json.dumps({"commands": commands, "renders": renders, "image_difference": differences}))
    return 0


def main(argv):
    """Run the live helper for the toy named in `argv` and return its exit status."""
    if len(argv) < 4:
        print(USAGE, file=sys.stderr)
        return print_error("toy, tree and out-dir arguments are required")
    toy, tree, out_dir = argv[1], Path(argv[2]).resolve(), Path(argv[3]).resolve()
    if toy not in ("physics", "raytracer"):
        return print_error(f"unknown toy {toy!r}; expected physics or raytracer")
    if not tree.is_dir():
        return print_error(f"tree {tree} is not a directory")
    try:
        clicks = parse_clicks(argv[4:])
    except ValueError as error:
        return print_error(str(error))
    if toy == "raytracer":
        if clicks:
            return print_error("click drives belong to the physics path")
        return raytracer(tree, out_dir)
    return physics(tree, out_dir, clicks)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

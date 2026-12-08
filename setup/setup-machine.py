"""Wire this clone of the workflow repository into OpenCode on this machine.

Usage:
    python setup/setup-machine.py
    python setup/setup-machine.py --check
    python setup/setup-machine.py --plugins off
    python setup/setup-machine.py --plugins on

``--plugins off|on`` runs ``setup/plugins.py``, the standalone switch that turns this repository's
global plugins off and on again.

It does these things and nothing else:

- checks that every plugin directory is checked out (the submodules included), and copies each
  plugin's ``config.example.json`` to ``config.json`` when that file is absent;
- creates the workflow plugin's ``bindings.json`` from its example when absent, because the list of
  governed workspaces is machine state;
- adds the seven local plugin entries to the global ``~/.config/opencode/opencode.json`` if they are
  missing, adds a missing option to an existing entry for a plugin this repository provides, and
  removes a skills entry for this repository's ``skills/``, which the workflow plugin registers
  itself, after backing the file up.

An option a user set is never overwritten, an entry that loads a plugin from another path is never
touched, and a local configuration file is never touched, so the script is safe to run again after an
update. Per-workspace work is separate: run ``setup/setup-workspace.py`` inside the workspace.
"""

import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plugins import GLOBAL_CONFIG, ROOT, switch, write_config  # noqa: E402

PLUGINS = {
    "workflow": {
        "path": ROOT / "plugins" / "workflow",
        "option": "bindings",
        "config": ROOT / "plugins" / "workflow" / "bindings.json",
        "example": ROOT / "plugins" / "workflow" / "bindings.example.json",
    },
    "shadow-orchestrator": {
        "path": ROOT / "plugins" / "shadow-orchestrator",
        "option": "config",
        "config": ROOT / "plugins" / "shadow-orchestrator" / "config.json",
        "example": ROOT / "plugins" / "shadow-orchestrator" / "config.example.json",
    },
    "opencode-keepalive": {
        "path": ROOT / "plugins" / "opencode-keepalive",
        "option": "config",
        "config": ROOT / "plugins" / "opencode-keepalive" / "config.json",
        "example": ROOT / "plugins" / "opencode-keepalive" / "config.example.json",
    },
    "subagent-foreground": {
        "path": ROOT / "plugins" / "subagent-foreground",
    },
    "config-reload": {
        "path": ROOT / "plugins" / "config-reload",
    },
    "coordinator": {
        "path": ROOT / "plugins" / "coordinator",
        "option": "config",
        "config": ROOT / "plugins" / "coordinator" / "config.json",
        "example": ROOT / "plugins" / "coordinator" / "config.example.json",
    },
    "browser": {
        "path": ROOT / "plugins" / "browser",
    },
}

# The browser plugin's Playwright dependency, which its package manager install provides.
PLAYWRIGHT = ROOT / "plugins" / "browser" / "node_modules" / "playwright"
PLAYWRIGHT_INSTALL = "npm install --prefix plugins/browser && npx --prefix plugins/browser playwright install chromium"


def entry(plugin):
    if "option" not in plugin:
        return {"package": str(plugin["path"])}
    return {"package": str(plugin["path"]), "options": {plugin["option"]: str(plugin["config"])}}


def package_of(item):
    """Return the local path a plugin entry names, for both the string and the object form."""
    value = item.get("package") if isinstance(item, dict) else item
    if not isinstance(value, str):
        return None
    return str(Path(os.path.expanduser(value)).resolve())


def main(argv):
    if any(value in ("--help", "-h") for value in argv):
        print(__doc__.strip())
        return 0
    if argv[:1] == ["--plugins"]:
        if len(argv) != 2 or argv[1] not in ("on", "off"):
            print("usage: setup-machine.py --plugins on|off", file=sys.stderr)
            return 2
        return switch(argv[1])
    if argv not in ([], ["--check"]):
        print("usage: setup-machine.py [--check | --plugins on|off]", file=sys.stderr)
        return 2
    checking = argv == ["--check"]
    problems = []

    for name, plugin in PLUGINS.items():
        if not (plugin["path"] / "index.js").exists():
            problems.append(f"{name}: not checked out; run git submodule update --init --recursive")
        elif "config" not in plugin:
            continue
        elif not plugin["config"].exists():
            if checking:
                problems.append(f"{name}: {plugin['config'].relative_to(ROOT)} is missing")
            elif plugin["example"].exists():
                shutil.copyfile(plugin["example"], plugin["config"])
                print(f"created  {plugin['config']}")
            else:
                problems.append(f"{name}: no {plugin['example'].name} to copy from")

    if not PLAYWRIGHT.exists():
        line = f"browser: {PLAYWRIGHT.relative_to(ROOT)} is missing; run {PLAYWRIGHT_INSTALL}"
        if checking:
            problems.append(line)
        else:
            print(f"NEEDS    {line}")

    if checking and not GLOBAL_CONFIG.exists():
        problems.append(f"{GLOBAL_CONFIG} is missing")
    if problems and not checking:
        for problem in problems:
            print(f"NEEDS    {problem}")
        return 1

    # The global configuration is the one file outside the repository. Only add what is missing,
    # keep every option the user set, and back the file up before writing.
    existed = GLOBAL_CONFIG.exists()
    if existed:
        try:
            config = json.loads(GLOBAL_CONFIG.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            line = f"{GLOBAL_CONFIG} is not plain JSON ({error}); edit it by hand"
            problems.append(line)
            for problem in problems:
                print(f"NEEDS    {problem}")
            return 1
    else:
        config = {"$schema": "https://opencode.ai/config.json"}

    # The workflow plugin registers the procedure skills with the shared text they carry. A skills
    # source for the same directory would load them again as bare pointers, so it is removed.
    skills = config.get("skills", [])
    skills_path = str(ROOT / "skills")
    stale_skills = skills_path in skills
    if stale_skills:
        if checking:
            problems.append(f"skills[] lists {skills_path}; the workflow plugin registers those skills")
        else:
            skills.remove(skills_path)
            if not skills:
                del config["skills"]
            print(f"removed  skills[] entry for {skills_path}")

    plugins = config.setdefault("plugins", [])
    present = {package_of(item) for item in plugins if package_of(item)}
    # A plugin loaded from another path can be a package directory or a single .js file, so the
    # name is compared by both its directory name and its stem.
    paths_by_name = {}
    for package in present:
        paths_by_name.setdefault(Path(package).name, set()).add(package)
        paths_by_name.setdefault(Path(package).stem, set()).add(package)
    missing, elsewhere, dead, upgrades = [], [], [], []
    for index, item in enumerate(list(plugins)):
        package = package_of(item)
        name = next((name for name, plugin in PLUGINS.items() if str(plugin["path"].resolve()) == package), None)
        if name is None or "option" not in PLUGINS[name]:
            continue
        option = PLUGINS[name]["option"]
        entry_object = item if isinstance(item, dict) else {"package": item}
        options = entry_object.get("options") or {}
        if option in options:
            continue
        if checking:
            problems.append(f"{name}: plugins[] entry lacks options.{option}; run setup-machine.py to add it")
        else:
            entry_object["options"] = {**options, option: str(PLUGINS[name]["config"])}
            plugins[index] = entry_object
            upgrades.append((name, option))
    for name, plugin in PLUGINS.items():
        if str(plugin["path"].resolve()) in present:
            continue
        # A plugin already loaded from another path would load twice if this one were also added;
        # keep the existing entry and let the operator retire it deliberately. An entry whose path
        # is gone does not work, so it is reported instead of silently counted as healthy.
        candidates = paths_by_name.get(name)
        existing = sorted(path for path in candidates or () if Path(path).exists())
        if existing:
            elsewhere.append(name)
        elif candidates:
            dead.append((name, sorted(candidates)[0]))
        else:
            missing.append(name)

    for name in elsewhere:
        print(f"kept     plugins[] entry for {name} from another path; retire it when you move to this one")
    for name, path in dead:
        line = f"plugins[] entry for {name} points at {path}, which does not exist; fix it by hand"
        if checking:
            problems.append(line)
        else:
            print(f"NEEDS    {line}")
    note = f" ({len(elsewhere)} loading from another path)" if elsewhere else ""
    if not checking:
        print(f"ok       plugins and their local configuration are in place{note}")
        for name, option in upgrades:
            print(f"updated  plugins[] entry for {name} (added options.{option})")

    for name in missing:
        if checking:
            problems.append(f"plugins[] has no entry for {name}")
        else:
            plugins.append(entry(PLUGINS[name]))
            print(f"added    plugins[] entry for {name}")

    if checking:
        for problem in problems:
            print(f"NEEDS    {problem}")
        return 1 if problems else 0

    if dead:
        return 1

    if missing or stale_skills or upgrades:
        write_config(config, GLOBAL_CONFIG, existed)

    print()
    print("Restart the OpenCode service to load a changed plugin list:")
    print("  opencode service restart")
    print()
    print("Then, for each workspace that should use this workflow:")
    print(f"  python {ROOT / 'setup' / 'setup-workspace.py'} /path/to/workspace")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

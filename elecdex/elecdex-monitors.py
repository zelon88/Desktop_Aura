#!/usr/bin/env python3
"""
elecdex-monitors.py: open elecdex on every monitor, each with a profile of its own.

elecdex runs one copy per profile folder, and everything it keeps (settings,
theme, saved layouts, the live layout) is in that folder. So each monitor gets
a folder of its own, and what you change in one window stays in that window.

  SCREENS says which monitor opens which profile. Monitors are counted from
  the left, from 1, the way elecdex's own --monitor=N counts them. The one
  below fits any machine with up to five monitors; a machine's own is in its
  settings (below).
  The profile "elecdex" is elecdex's own (~/.config/elecdex), the one its menu
  entry opens.
  A profile that doesn't exist yet is made from its saved copy (see --save
  below), if it has one. Otherwise it is made from elecdex's own: the same
  settings, theme and saved layouts, starting on the layout SCREENS names. Its
  GitHub, AWS and earthquake notifications are off, so each one pops up once,
  from elecdex's own profile, not once per monitor.
  A profile that is already open is left alone, and so is a monitor that isn't
  connected (elecdex would put that window on the primary monitor, over the
  one already there).
  The windows start from the left, STAGGER_SECONDS apart, so their start-up
  sounds cascade across the monitors.

--save copies each profile's settings, saved layouts and current layout into
its saved copy, in the machine's folder in the Desktop-Aura repo:
machines/<name>/elecdex/profiles (SAVED). Your home folder is written there as
@HOME@ and filled back in when a profile is made from it. Sign-ins and API
keys aren't in these files.

A machine's own settings (SCREENS, STAGGER_SECONDS, ...) are in its folder in
the repo, as machines/<name>/elecdex-monitors.settings.py. setup.sh installs
that file next to this script, as elecdex-monitors.settings.py, and fills in
SAVED. The settings file is Python: NAME = value lines that replace the
constants of the same name.

Nothing restarts on its own: close a window and it stays closed until the next
login, or until you run this again.

Usage
  elecdex-monitors.py           open elecdex on every monitor in SCREENS
  elecdex-monitors.py --login   the same, once the monitor layout has settled
                                (the login autostart entry uses this)
  elecdex-monitors.py --list    print the monitors and what opens on each
  elecdex-monitors.py --save    save each profile's settings and layouts in
                                its saved copy
  --settings FILE               read the machine's settings from FILE
  --saved DIR                   keep the saved copies in DIR
"""

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

# (monitor, profile folder in ~/.config, layout a new profile starts on).
# The layout is a name from elecdex's layout list (standard, network, earth,
# dev, media, desk, ai, cockpit, retro, cloud, blank). It only matters when
# the profile is made: after that, each window keeps the layout you pick in it.
SCREENS = [
    (1, "elecdex", None),  # elecdex's own profile, as it is
    (2, "elecdex-2", "network"),
    (3, "elecdex-3", "earth"),
    (4, "elecdex-4", "cockpit"),
    (5, "elecdex-5", "cloud"),
]

ELECDEX = "/opt/elecdex/elecdex"
# Chromium's switches for every window. --force-color-profile=srgb: show the
# palette as drawn, like the desktop around it. Without it Chromium corrects
# each window for the color primaries in its monitor's EDID, and with several
# monitors a window can start on another monitor's correction and switch when
# it gets focus: washed out on a monitor with a wider gamut than sRGB.
ELECDEX_SWITCHES = ["--force-color-profile=srgb"]
OWN_PROFILE = "elecdex"
CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
HOME = os.path.expanduser("~")
# The saved copies, one folder per profile: the machine's elecdex/profiles in
# the repo. setup.sh fills in its path as it installs this file; the copy in the
# repo has none (None) unless it is given --saved DIR.
SAVED = "@SAVED@"
if SAVED.startswith("@"):
    SAVED = None
SAVED_FILES = ("settings.json", "layouts.json", "layout.json")
HOME_MARK = "@HOME@"  # your home folder, in the saved copies
# What a new profile copies from elecdex's own. Caches, chats, sign-ins and
# saved keys stay behind.
SEED_FILES = ("settings.json", "layouts.json")
SEED_DIRS = ("themes", "plugins")
# Settings turned off in a new profile: (path in settings.json, value).
SEED_SETTINGS = [
    (("github", "incidents", "notify"), False),
    (("aws", "incidents", "notify"), False),
    (("quakes", "notify"), False),
    (("window", "globalShortcut"), False),  # only one window can hold the shortcut
]
SETTLE_SECONDS = 2.0  # --login: the monitors must hold still this long
SETTLE_MAX = 20.0     # but no longer than this
# Seconds from one window's start to the next, from the left, so their start-up
# sounds cascade across the monitors instead of all playing at once.
STAGGER_SECONDS = 0.25

MONITOR_RE = re.compile(r"^\s*\d+:\s+\S+\s+(\d+)/\d+x(\d+)/\d+\+(-?\d+)\+(-?\d+)\s+(\S+)\s*$")


# --- This machine's settings -------------------------------------------------
# Applied here, before any code below is defined, so everything sees them.

def settings_file():
    """(path, given): --settings FILE from the command line, else the file next to this script."""
    args = sys.argv[1:]
    for i, arg in enumerate(args):
        if arg == "--settings" and i + 1 < len(args):
            return args[i + 1], True
        if arg.startswith("--settings="):
            return arg.partition("=")[2], True
    return os.path.splitext(os.path.abspath(__file__))[0] + ".settings.py", False


def load_settings(path, given):
    """Replace the constants above with the ones path sets. Returns path, or None if it doesn't exist."""
    defaults = {name: value for name, value in globals().items() if name.isupper()}
    try:
        with open(path, encoding="utf-8") as f:
            code = compile(f.read(), path, "exec")
    except FileNotFoundError:
        if given:
            sys.exit(f"elecdex-monitors: no settings file at {path}")
        return None
    except (OSError, SyntaxError, ValueError) as e:
        sys.exit(f"elecdex-monitors: can't read the settings in {path}: {e}")
    settings = dict(defaults)
    try:
        exec(code, settings)
    except Exception as e:
        sys.exit(f"elecdex-monitors: the settings in {path} failed: {type(e).__name__}: {e}")
    for name, value in settings.items():
        if name in defaults:
            globals()[name] = value
        elif name.isupper():
            print(f"elecdex-monitors: {path} sets {name}, which isn't a setting: ignored",
                  file=sys.stderr)
    return path


SETTINGS_FILE = load_settings(*settings_file())


def wayland():
    """True in a Wayland session, where elecdex always opens on the primary monitor."""
    return (os.environ.get("XDG_SESSION_TYPE") == "wayland"
            or bool(os.environ.get("WAYLAND_DISPLAY")))


def monitors():
    """[(name, width, height)] from the left (then from the top), or None if unknown."""
    try:
        out = subprocess.run(["xrandr", "--listmonitors"], capture_output=True, text=True,
                             timeout=5, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = []
    for line in out.splitlines():
        match = MONITOR_RE.match(line)
        if match:
            width, height, x, y, name = match.groups()
            found.append((int(x), int(y), name, int(width), int(height)))
    return [(name, width, height) for _, _, name, width, height in sorted(found)] or None


def settled_monitors():
    """The monitors, once the list has stayed the same for SETTLE_SECONDS.

    At login the desktop may still be applying the saved monitor layout.
    """
    deadline = time.monotonic() + SETTLE_MAX
    last, since = monitors(), time.monotonic()
    while time.monotonic() < deadline:
        time.sleep(0.5)
        now = monitors()
        if now != last:
            last, since = now, time.monotonic()
        elif time.monotonic() - since >= SETTLE_SECONDS:
            break
    return last


def profile_dir(profile):
    return os.path.join(CONFIG, profile)


def is_open(profile):
    """True if an elecdex holds this profile.

    elecdex (Chromium) keeps a SingletonLock link in the profile, pointing at
    "host-pid" of the copy that has it open.
    """
    try:
        host, _, pid = os.readlink(os.path.join(profile_dir(profile), "SingletonLock")).rpartition("-")
        exe = os.readlink(f"/proc/{int(pid)}/exe")
    except (OSError, ValueError):
        return False
    return host == socket.gethostname() and exe == os.path.realpath(ELECDEX)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def saved_dir(profile):
    return os.path.join(SAVED, profile)


def has_saved(profile):
    return SAVED is not None and any(os.path.isfile(os.path.join(saved_dir(profile), name))
                                     for name in SAVED_FILES)


def swap_home(node, old, new):
    """node, with every path that starts with the folder old starting with new instead."""
    if isinstance(node, dict):
        return {key: swap_home(value, old, new) for key, value in node.items()}
    if isinstance(node, list):
        return [swap_home(value, old, new) for value in node]
    if isinstance(node, str) and (node == old or node.startswith(old + "/")):
        return new + node[len(old):]
    return node


def active_layout(layouts):
    """The name of the layout a layouts.json has in use, or None."""
    items = layouts.get("items") if isinstance(layouts, dict) else None
    if not isinstance(items, list):
        return None
    return next((item.get("name") for item in items
                 if isinstance(item, dict) and item.get("id") == layouts.get("active")), None)


def read_live_json(path, tries=10):
    """The JSON in a file elecdex may be writing: read it again while it is half written.

    FileNotFoundError if there is no such file, ValueError if it never parses.
    """
    while True:
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except ValueError:
            tries -= 1
            if tries <= 0:
                raise
            time.sleep(0.1)


def save_all():
    """Copy each profile's settings and layouts into its saved copy. False if a file couldn't be read."""
    ok = True
    for monitor, profile, _ in SCREENS:
        source, target = profile_dir(profile), saved_dir(profile)
        if not os.path.isdir(source):
            print(f"monitor {monitor}: {profile} isn't made yet, so there is nothing to save")
            continue
        os.makedirs(target, exist_ok=True)
        layouts = None
        for name in SAVED_FILES:
            copy = os.path.join(target, name)
            try:
                data = read_live_json(os.path.join(source, name))
            except FileNotFoundError:
                if os.path.exists(copy):
                    os.remove(copy)  # the profile doesn't have it any more
                continue
            except (OSError, ValueError) as error:
                print(f"monitor {monitor}: couldn't read {os.path.join(source, name)} ({error}), "
                      f"so its saved copy is unchanged", file=sys.stderr)
                ok = False
                continue
            write_json(copy, swap_home(data, HOME, HOME_MARK))
            if name == "layouts.json":
                layouts = data
        current = active_layout(layouts)
        on = f", on the {current} layout" if current else ""
        print(f"Saved {source} to {target}/ (monitor {monitor}{on})")
    return ok


def restore_saved(profile, target):
    """Write profile's saved copy into the folder target. Returns its current layout, if known."""
    layouts = None
    for name in SAVED_FILES:
        data = read_json(os.path.join(saved_dir(profile), name))
        if data is None:
            continue
        write_json(os.path.join(target, name), swap_home(data, HOME_MARK, HOME))
        if name == "layouts.json":
            layouts = data
    return active_layout(layouts)


def make_profile(profile, layout):
    """Make a profile that is missing. Returns what it did.

    From its saved copy if it has one, else from elecdex's own, starting on layout.
    """
    source, target = profile_dir(OWN_PROFILE), profile_dir(profile)
    os.makedirs(target, mode=0o700)
    if profile != OWN_PROFILE:
        for name in SEED_DIRS:
            if os.path.isdir(os.path.join(source, name)):
                shutil.copytree(os.path.join(source, name), os.path.join(target, name))
    if has_saved(profile):
        current = restore_saved(profile, target)
        on = f", on the {current} layout" if current else ""
        return f"made from its saved copy in {saved_dir(profile)}{on}"

    settings = read_json(os.path.join(source, "settings.json"))
    if isinstance(settings, dict):
        for path, value in SEED_SETTINGS:
            node = settings
            for key in path[:-1]:
                node = node.get(key) if isinstance(node, dict) else None
            if isinstance(node, dict) and path[-1] in node:
                node[path[-1]] = value
        write_json(os.path.join(target, "settings.json"), settings)

    # layouts.json holds the saved layouts and which one is active; layout.json
    # is the live one. Without either, elecdex starts the profile on its own
    # first layout.
    saved = read_json(os.path.join(source, "layouts.json"))
    items = saved.get("items") if isinstance(saved, dict) else None
    if not isinstance(items, list):
        return "made from elecdex's settings (no saved layouts to copy: it starts on the first one)"
    want = (layout or "").casefold()
    pick = next((item for item in items if isinstance(item, dict) and want
                 and want in (str(item.get("name", "")).casefold(),
                              str(item.get("preset", "")).casefold())), None)
    if pick is None or not isinstance(pick.get("tree"), dict):
        shutil.copy2(os.path.join(source, "layouts.json"), os.path.join(target, "layouts.json"))
        if os.path.isfile(os.path.join(source, "layout.json")):
            shutil.copy2(os.path.join(source, "layout.json"), os.path.join(target, "layout.json"))
        missing = f" (no layout named {layout!r})" if layout else ""
        return f"made from elecdex's own profile, starting on its current layout{missing}"
    write_json(os.path.join(target, "layouts.json"), {**saved, "active": pick["id"]})
    write_json(os.path.join(target, "layout.json"), pick["tree"])
    return f"made from elecdex's own profile, starting on the {pick.get('name')} layout"


def launch(monitor, profile):
    """Start elecdex on a monitor (None: wherever it chooses) with a profile."""
    command = [ELECDEX, *ELECDEX_SWITCHES]
    if monitor is not None:
        command.append(f"--monitor={monitor}")
    if profile != OWN_PROFILE:
        command.append(f"--user-data-dir={profile_dir(profile)}")
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def open_all(screens_found):
    if not os.access(ELECDEX, os.X_OK):
        sys.exit(f"elecdex-monitors: elecdex isn't installed at {ELECDEX}")
    screens = SCREENS
    if wayland():
        print("Wayland session: elecdex can't choose a monitor here, so only its own "
              "profile opens, on the primary monitor.")
        screens = [(None, OWN_PROFILE, None)]
    elif screens_found is None:
        print("Couldn't list the monitors (xrandr): opening every profile in SCREENS.")
    last_start = None
    for monitor, profile, layout in screens:
        where = "primary monitor" if monitor is None else f"monitor {monitor}"
        if screens_found is not None and monitor is not None:
            if monitor > len(screens_found):
                print(f"{where}: not connected, so {profile} stays closed")
                continue
            where += f" ({screens_found[monitor - 1][0]})"
        if is_open(profile):
            print(f"{where}: {profile} is already open")
            continue
        # A missing profile is made here; elecdex makes its own if it has no saved copy.
        if not os.path.isdir(profile_dir(profile)) and (profile != OWN_PROFILE or has_saved(profile)):
            print(f"{where}: new profile {profile_dir(profile)}, {make_profile(profile, layout)}")
        if last_start is not None:
            time.sleep(max(0.0, last_start + STAGGER_SECONDS - time.monotonic()))
        last_start = time.monotonic()
        launch(monitor, profile)
        print(f"{where}: opened {profile}", flush=True)


def list_all(screens_found):
    if screens_found is None:
        print("Couldn't list the monitors (xrandr).")
        screens_found = []
    print("Monitors from the left, and the elecdex profile each one opens:")
    wanted = {monitor: (profile, layout) for monitor, profile, layout in SCREENS}
    for number in sorted(set(wanted) | set(range(1, len(screens_found) + 1))):
        if number <= len(screens_found):
            name, width, height = screens_found[number - 1]
            screen = f"{name} {width}x{height}"
        else:
            screen = "not connected"
        if number not in wanted:
            print(f"  {number}  {screen:<20} nothing")
            continue
        profile, layout = wanted[number]
        if is_open(profile):
            state = "open"
        elif os.path.isdir(profile_dir(profile)) or (profile == OWN_PROFILE and not has_saved(profile)):
            state = "closed"
        elif has_saved(profile):
            state = "not made yet; comes from its saved copy"
        else:
            state = f"not made yet; starts on {layout}" if layout else "not made yet"
        print(f"  {number}  {screen:<20} {profile} ({state})  {profile_dir(profile)}")
    if SAVED is None:
        print("Saved copies: none (no folder for them: setup.sh fills it in, or give --saved DIR)")
    else:
        saved = [profile for _, profile, _ in SCREENS if has_saved(profile)]
        print(f"Saved copies in {SAVED}: "
              f"{', '.join(saved) if saved else 'none yet (--save makes them)'}")
    print(f"Settings: {SETTINGS_FILE or 'the defaults (no settings file)'}")
    if wayland():
        print("This is a Wayland session: elecdex opens only on the primary monitor here.")


def main():
    global SAVED
    parser = argparse.ArgumentParser(
        allow_abbrev=False,  # --settings is read before this, by its full name
        description="Open elecdex on every monitor, each with a profile of its own.")
    parser.add_argument("--login", action="store_true",
                        help="wait for the monitor layout to settle first (used at login)")
    parser.add_argument("--list", action="store_true",
                        help="print the monitors and what opens on each, then exit")
    parser.add_argument("--save", action="store_true",
                        help="save each profile's settings and layouts in its saved copy, then exit")
    parser.add_argument("--settings", metavar="FILE",
                        help="the machine's settings (default: elecdex-monitors.settings.py "
                             "next to this script)")
    parser.add_argument("--saved", metavar="DIR",
                        help=f"the folder of saved copies (default: {SAVED or 'none'})")
    args = parser.parse_args()
    if args.saved:
        SAVED = os.path.abspath(args.saved)
    if args.save:
        if SAVED is None:
            sys.exit("elecdex-monitors: no folder for the saved copies: give --saved DIR")
        sys.exit(0 if save_all() else 1)
    if args.list:
        list_all(monitors())
    else:
        open_all(settled_monitors() if args.login else monitors())


if __name__ == "__main__":
    main()

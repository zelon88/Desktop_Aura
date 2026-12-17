#!/usr/bin/env python3
"""
aura-theme.py: Desktop-Aura's design system.

One palette and three fonts, taken from elecdex's theme (TRON by default), for
everything on the desktop: the window frames (Openbox), the panel, menus and
Qt apps (LXQt), the desktop and its wallpapers (pcmanfm-qt), the lock screen
(xscreensaver's unlock dialog), the terminal (qterminal) and the login screen
(SDDM). Firefox and other GTK apps are left alone: Firefox follows the GTK
theme, so that stays as it is.

The wallpapers are drawn here, not downloaded: patterns in the palette (grid,
contour lines, hexagons, circuit traces, halftone dots, flowing lines; see
patterns.py), at each monitor's own resolution, one per monitor, laid out as
one image across the whole desktop.

The machine's logo (LOGO), moved into the palette with its shading kept, is
the login screen's mark by the host name and the menu button; the boot splash
(a Plymouth theme) animates it, turning its gears (logo.py).

Usage
  aura-theme.py --apply [PART ...]  draw the wallpapers, write the themes and
                                    settings, and reload the desktop to show them;
                                    with PARTs, only those (see PARTS below)
  aura-theme.py --restore           put back every settings file --apply changed,
                                    as it was before the first --apply
  aura-theme.py --login DIR         make the login screen theme in DIR (setup.sh
                                    installs it, with sudo)
  aura-theme.py --splash DIR        make the boot splash, a Plymouth theme, in DIR
                                    from LOGO (setup.sh installs it, with sudo);
                                    exits 3 if there's no LOGO
  aura-theme.py --wallpapers DIR    only draw the wallpapers, into DIR
  aura-theme.py --palette           print the palette
  aura-theme.py --patterns          list the wallpaper patterns
  --settings FILE                   settings (default: theme.settings.py next to
                                    this file, else ~/.config/aura-theme.settings.py)

Settings: a settings file sets any UPPER_CASE name below (Python, NAME = value).
setup.sh runs this with the machine's machines/<name>/theme.settings.py.
"""

import argparse
import colorsys
import ctypes
import os
import re
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# ---------------------------------------------------------------------------
# Settings

THEME = "tron"             # the elecdex theme to match: tron, amber, phosphor or white
ACCENT = None              # (hue, saturation %, lightness %) instead of the theme's accent
FONT_DISPLAY = "Chakra Petch"     # headings: window titles, the clock, the login screen
FONT_UI = "Saira Condensed"       # everything else: menus, labels, file names
FONT_MONO = "JetBrains Mono"      # terminals and code
FONT_SIZE = 12             # the UI font's size, in points (it is a condensed face)
MONO_SIZE = 11             # the terminal's
TITLE_SIZE = 10            # window titles'
QT_STYLE = "Fusion"        # the Qt widget style: Fusion follows the palette closely
WALLPAPER = "contour"      # the pattern for monitors WALLPAPERS doesn't name
WALLPAPERS = {}            # {monitor: pattern}, monitors counted from the left
LOGIN_WALLPAPER = "contour"  # the login screen's
WALLPAPER_SEED = 7         # another number draws every pattern differently
PANEL_OPACITY = 0.94       # the panel's background
ANSI_PULL = 0.3            # how far the terminal's colors lean toward the accent, 0 to 1
# The machine's logo, a square PNG (a path relative to the settings file). In
# the palette it is the mark by the host name on the login screen and the menu
# button's icon, and the boot splash animates it. None: elecdex's hexagon, and
# no boot splash.
LOGO = None
# How the logo's colors move into the palette, shading kept: [((hue from, hue
# to), color)], each colored part of the logo by its hues (0-360) and the color
# its plain face becomes: a palette name ("accent"), "#rrggbb", or (name,
# saturation %, lightness %), that color's hue at this saturation and lightness.
LOGO_COLORS = []
LOGO_GROUND = ("s2", 35, 8)    # what the logo's gray background becomes, the same way
# The logo's gears, to turn on the boot splash: one dict each, in the logo's
# pixels (theme/logo.py, Gears, says what goes in one), and how far below
# their faces their sides show (x, y).
LOGO_GEARS = []
LOGO_DEPTH = (0, 24)
SPLASH_SIZE = 288          # the logo on the boot splash, in pixels
# The boot splash's seconds: the logo still, shaking as its gears break free,
# the shaking settling, the colors moving into the palette. Then it turns on.
SPLASH_SECONDS = (0.6, 1.2, 0.6, 0.8)
SPLASH_SPEED = 30          # how fast the gears turn then, in degrees a second
# What --apply changes: openbox (window frames), lxqt (the LXQt theme, Qt
# widgets' palette and font), panel, desktop (wallpaper, icon text), lock
# (xscreensaver's unlock dialog) and terminal (qterminal). Leave a name out to
# leave that part alone.
PARTS = ["openbox", "lxqt", "panel", "desktop", "lock", "terminal"]

DEFAULTS = {name: value for name, value in globals().items() if name.isupper()}
ALL_PARTS = list(PARTS)

# elecdex's own themes (its renderer bundle, Pd): accent as HSL, surfaces from
# darkest to raised, and the status hues.
ELECDEX_THEMES = {
    "tron": {"accent": (183, 22, 74), "s0": "#000000", "s1": "#05080d", "s2": "#0b1118",
             "line": "#262828", "status": {"danger": 0, "warn": 45, "ok": 130, "info": 212}},
    "amber": {"accent": (36, 90, 50), "s0": "#000000", "s1": "#0a0603", "s2": "#160e06",
              "line": "#2b1c0c", "status": {"danger": 4, "warn": 52, "ok": 88, "info": 212}},
    "phosphor": {"accent": (128, 60, 48), "s0": "#000000", "s1": "#020703", "s2": "#061109",
                 "line": "#10281a", "status": {"danger": 8, "warn": 58, "ok": 150, "info": 212}},
    "white": {"accent": (212, 31, 88), "s0": "#0a0b0d", "s1": "#0a0b0d", "s2": "#15181c",
              "line": "#262a30", "status": {"danger": 0, "warn": 45, "ok": 130, "info": 212}},
}

HOME = os.path.expanduser("~")
CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share")
WALLPAPER_DIR = os.path.join(DATA, "desktop-aura", "wallpapers")
FONT_DIR = os.path.join(DATA, "fonts", "desktop-aura")
BACKUP_DIR = os.path.join(HOME, ".local", "state", "desktop-aura", "theme-backup")
NAME = "Desktop-Aura"
# Where the boot splash lives: Plymouth and its initramfs hook expect
# themes/<name>/<name>.plymouth.
SPLASH_FOLDER = "/usr/share/plymouth/themes/desktop-aura"
SETTINGS_DIR = HERE        # the settings file's folder: LOGO is relative to it


def say(message):
    print(f"  {message}", flush=True)


def fail(message):
    sys.exit(f"aura-theme: {message}")


def load_settings(path, given):
    values = dict(DEFAULTS)
    if path and os.path.exists(path):
        namespace = dict(DEFAULTS)
        try:
            with open(path, encoding="utf-8") as f:
                exec(compile(f.read(), path, "exec"), namespace)
        except Exception as e:
            fail(f"the settings in {path} failed: {type(e).__name__}: {e}")
        for name, value in namespace.items():
            if name.isupper():
                if name in DEFAULTS:
                    values[name] = value
                else:
                    say(f"{path} sets {name}, which isn't a setting: ignored")
    elif given:
        fail(f"no settings file at {path}")
    if values["THEME"] not in ELECDEX_THEMES:
        fail(f"THEME is {values['THEME']!r}; elecdex's are {', '.join(ELECDEX_THEMES)}")
    globals().update(values)
    if path and os.path.exists(path):
        globals()["SETTINGS_DIR"] = os.path.dirname(os.path.abspath(path))
    return values


# ---------------------------------------------------------------------------
# The palette

def rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[k:k + 2], 16) for k in (0, 2, 4))


def hexcolor(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def hsl(h, s, l):
    r, g, b = colorsys.hls_to_rgb(h / 360, l / 100, s / 100)
    return (r * 255, g * 255, b * 255)


def mix(a, b, amount):
    """a, moved amount (0..1) of the way to b."""
    return tuple(x + (y - x) * amount for x, y in zip(a, b))


def palette():
    """Every color, by name, as #rrggbb (and a few rgba() forms for style sheets)."""
    theme = ELECDEX_THEMES[THEME]
    h, s, l = ACCENT or theme["accent"]
    s1 = rgb(theme["s1"])
    accent = hsl(h, s, l)
    strong = hsl(h, s, min(100, l + 12))
    status = theme["status"]
    colors = {
        "s0": rgb(theme["s0"]), "s1": s1, "s2": rgb(theme["s2"]), "line": rgb(theme["line"]),
        "accent": accent, "strong": strong,
        # elecdex's translucent tones, laid over s1 so they work where alpha doesn't.
        "muted": mix(s1, accent, 0.5), "accent_dim": mix(s1, accent, 0.35),
        "faint": mix(s1, accent, 0.12), "accent_soft": mix(s1, accent, 0.82),
        "danger": hsl(status["danger"], 80, 60), "warn": hsl(status["warn"], 85, 58),
        "ok": hsl(status["ok"], 60, 52), "info": hsl(status["info"], 85, 66),
    }
    tokens = {name: hexcolor(c) for name, c in colors.items()}
    tokens.update({f"{name}_rgb": "%d,%d,%d" % tuple(round(v) for v in c) for name, c in colors.items()})
    for percent in (10, 14, 30, 50):
        tokens[f"accent_rgba_{percent}"] = "rgba(%d, %d, %d, %d%%)" % (*map(round, accent), percent)
    tokens["s1_rgba_panel"] = "rgba(%d, %d, %d, %d%%)" % (*s1, round(PANEL_OPACITY * 100))
    tokens.update({"THEME_NAME": THEME.upper(), "font_display": FONT_DISPLAY, "font_ui": FONT_UI,
                   "font_mono": FONT_MONO})
    return tokens, colors


def fill(template, tokens):
    def swap(match):
        if match[1] not in tokens:
            raise KeyError(f"no token {match[1]}")
        return tokens[match[1]]
    return re.sub(r"@([A-Za-z0-9_]+)@", swap, template)


def template(name):
    with open(os.path.join(HERE, "templates", name), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# The logo (theme/logo.py does the drawing)

def logo_path():
    """LOGO as an absolute path, or None if there's none."""
    if not LOGO:
        return None
    path = os.path.join(SETTINGS_DIR, os.path.expanduser(LOGO))
    if not os.path.isfile(path):
        fail(f"LOGO is {LOGO!r}, but there's no {path}")
    return path


def logo_color(spec, colors):
    """A LOGO_COLORS color as (hue 0-360, saturation 0-1, lightness 0-1)."""
    def hls_of(name):
        if isinstance(name, str) and name.startswith("#"):
            return colorsys.rgb_to_hls(*(v / 255 for v in rgb(name)))
        if name not in colors:
            fail(f"LOGO_COLORS: no palette color {name!r} (--palette lists them)")
        return colorsys.rgb_to_hls(*(v / 255 for v in colors[name]))
    if isinstance(spec, (tuple, list)):
        name, saturation, lightness = spec
        return hls_of(name)[0] * 360, saturation / 100, lightness / 100
    h, l, s = hls_of(spec)
    return h * 360, s, l


def themed_logo(colors):
    """(the logo as an RGBA array, its Recolor), or (None, None) without LOGO."""
    path = logo_path()
    if not path:
        return None, None
    import logo
    image = logo.load(path)
    if image.shape[0] != image.shape[1]:
        fail(f"the logo {path} isn't square ({image.shape[1]}x{image.shape[0]})")
    parts = [((low, high), logo_color(color, colors)) for (low, high), color in LOGO_COLORS]
    return image, logo.Recolor(image, parts, logo_color(LOGO_GROUND, colors))


def save_logo(path, colors, size):
    """The logo in the palette, size x size, as a PNG at path. False without LOGO."""
    image, recolor = themed_logo(colors)
    if image is None:
        return False
    import logo
    from PIL import Image
    logo.to_image(recolor.logo(image)).resize((size, size), Image.LANCZOS).save(path)
    return True


# ---------------------------------------------------------------------------
# Files: every change to a settings file is backed up first

def backup(path):
    """Keep path's original (or a note that there was none) the first time it changes."""
    relative = os.path.relpath(path, HOME)
    if relative.startswith(".."):
        return
    saved = os.path.join(BACKUP_DIR, relative)
    if os.path.exists(saved) or os.path.exists(saved + ".absent"):
        return
    os.makedirs(os.path.dirname(saved), exist_ok=True)
    if os.path.exists(path):
        shutil.copy2(path, saved)
    else:
        open(saved + ".absent", "w").close()


def write(path, text, keep=True):
    """Write a file (backing up a settings file first, if keep)."""
    if keep:
        backup(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".new", path)


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def ini_set(text, section, values):
    """text (a Qt-style INI file) with values ({key: value, or None to remove})
    set in [section]; everything else kept as it was."""
    lines = text.splitlines()
    start = next((k for k, line in enumerate(lines) if line.strip() == f"[{section}]"), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(f"[{section}]")
        start = len(lines) - 1
    end = next((k for k in range(start + 1, len(lines)) if lines[k].startswith("[")), len(lines))
    body = lines[start + 1:end]
    for key, value in values.items():
        found = [k for k, line in enumerate(body) if line.split("=", 1)[0].strip() == key]
        if value is None:
            body = [line for k, line in enumerate(body) if k not in found]
        elif found:
            body[found[0]] = f"{key}={value}"
        else:
            insert = len(body)
            while insert and not body[insert - 1].strip():
                insert -= 1
            body.insert(insert, f"{key}={value}")
    return "\n".join(lines[:start + 1] + body + lines[end:]) + "\n"


# ---------------------------------------------------------------------------
# The running desktop

def process(name):
    """(pid, argv, environment) of the user's running program called name, or None."""
    try:
        out = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", name], capture_output=True,
                             text=True).stdout.split()
    except OSError:
        return None
    for pid in out:
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = [a.decode() for a in f.read().split(b"\0") if a]
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = dict(e.decode(errors="replace").split("=", 1) for e in f.read().split(b"\0") if b"=" in e)
            return int(pid), argv, env
        except OSError:
            continue
    return None


def desktop_env():
    """The desktop session's environment (DISPLAY, D-Bus, ...), from its session manager."""
    found = process("lxqt-session") or process("openbox")
    env = dict(os.environ)
    if found:
        for key in ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR",
                    "XDG_CURRENT_DESKTOP", "XDG_SESSION_ID", "XDG_CONFIG_DIRS", "XDG_DATA_DIRS"):
            if key in found[2]:
                env[key] = found[2][key]
    return env


def wait_gone(pid, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not os.path.exists(f"/proc/{pid}"):
            return True
        time.sleep(0.1)
    return False


def session_module(env, method, module):
    """Ask lxqt-session to stop or start one of its modules (lxqt-panel.desktop,
    ...), so it stays the session's. False if there's no session to ask."""
    if "DBUS_SESSION_BUS_ADDRESS" not in env:
        return False
    try:
        return subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.lxqt.session",
                               "/LXQtSession", f"org.lxqt.session.{method}", f"string:{module}"],
                              env=env, capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def restart(name, change, quit_argv=None, module=None):
    """Stop a desktop program, make change() while it is down, and start it
    again the way it was started (by lxqt-session, if it is one of the
    session's modules). Programs save their settings as they quit, so the
    change has to come after."""
    found = process(name)
    if not found:
        change()
        return False
    pid, argv, env = found
    if module and session_module(env, "stopModule", module):
        if not wait_gone(pid):
            say(f"{name} didn't stop: its new look shows after the next login")
            change()
            return False
        change()
        session_module(env, "startModule", module)
        return True
    if quit_argv:
        subprocess.run(quit_argv, env=env, capture_output=True, timeout=10)
    else:
        os.kill(pid, signal.SIGTERM)
    if not wait_gone(pid):
        say(f"{name} didn't quit: its new look shows after the next login")
        change()
        return False
    change()
    time.sleep(0.5)
    if not process(name):
        subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, cwd=HOME)
    return True


def monitors():
    """[(x, y, width, height)] of the X screen's monitors, left to right, or []."""
    class MonitorInfo(ctypes.Structure):
        _fields_ = [("name", ctypes.c_ulong), ("primary", ctypes.c_int),
                    ("automatic", ctypes.c_int), ("noutput", ctypes.c_int),
                    ("x", ctypes.c_int), ("y", ctypes.c_int),
                    ("width", ctypes.c_int), ("height", ctypes.c_int),
                    ("mwidth", ctypes.c_int), ("mheight", ctypes.c_int),
                    ("outputs", ctypes.c_void_p)]
    try:
        x11 = ctypes.CDLL("libX11.so.6")
        xrandr = ctypes.CDLL("libXrandr.so.2")
    except OSError:
        return []
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xrandr.XRRGetMonitors.restype = ctypes.POINTER(MonitorInfo)
    xrandr.XRRGetMonitors.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int,
                                      ctypes.POINTER(ctypes.c_int)]
    xrandr.XRRFreeMonitors.argtypes = [ctypes.POINTER(MonitorInfo)]
    display = x11.XOpenDisplay(desktop_env().get("DISPLAY", "").encode() or None)
    if not display:
        return []
    found = []
    try:
        count = ctypes.c_int()
        info = xrandr.XRRGetMonitors(display, x11.XDefaultRootWindow(display), 1, ctypes.byref(count))
        if info:
            found = [(info[k].x, info[k].y, info[k].width, info[k].height) for k in range(count.value)]
            xrandr.XRRFreeMonitors(info)
    finally:
        x11.XCloseDisplay(display)
    return sorted(found)


# ---------------------------------------------------------------------------
# Wallpapers

def pattern_palette(colors):
    return {"bg": colors["s1"], "edge": colors["s0"], "accent": colors["accent"],
            "strong": colors["strong"]}


def draw_wallpapers(colors, folder):
    """Draw each monitor's wallpaper and the one image across all of them.
    Returns the desktop image's path."""
    import patterns
    from PIL import Image
    screens = monitors() or [(0, 0, 1920, 1080)]
    os.makedirs(folder, exist_ok=True)
    for old in os.listdir(folder):
        if old.startswith("monitor-") or old == "desktop.png":
            os.remove(os.path.join(folder, old))
    left, top = min(m[0] for m in screens), min(m[1] for m in screens)
    width = max(m[0] + m[2] for m in screens) - left
    height = max(m[1] + m[3] for m in screens) - top
    desktop = Image.new("RGB", (width, height), colors["s0"])
    for number, (x, y, w, h) in enumerate(screens, 1):
        name = WALLPAPERS.get(number, WALLPAPER)
        image = patterns.render(name, w, h, pattern_palette(colors), WALLPAPER_SEED * 101 + number)
        image.save(os.path.join(folder, f"monitor-{number}-{name}-{w}x{h}.png"))
        desktop.paste(image, (x - left, y - top))
        say(f"monitor {number}: {name}, {w}x{h}")
    path = os.path.join(folder, "desktop.png")
    desktop.save(path)
    return path


# ---------------------------------------------------------------------------
# The parts

XBM = {
    "close": ["X......X", ".X....X.", "..X..X..", "...XX...", "...XX...", "..X..X..", ".X....X.",
              "X......X"],
    "max": ["XXXXXXXX", "XXXXXXXX", "X......X", "X......X", "X......X", "X......X", "X......X",
            "XXXXXXXX"],
    "max_toggled": ["..XXXXXX", "..X....X", "XXXXXX.X", "XXXXXX.X", "X....XXX", "X....X..",
                    "X....X..", "XXXXXX.."],
    "iconify": ["........", "........", "........", "........", "........", "........",
                "XXXXXXXX", "XXXXXXXX"],
    "desk": ["XXX..XXX", "XXX..XXX", "XXX..XXX", "........", "........", "XXX..XXX", "XXX..XXX",
             "XXX..XXX"],
    "shade": ["XXXXXXXX", "XXXXXXXX", "........", "........", "........", "........", "........",
              "........"],
    "bullet": ["X....", "XX...", "XXX..", "XXXX.", "XXX..", "XX...", "X...."],
}


def xbm(name, rows):
    width, height = len(rows[0]), len(rows)
    data = []
    for row in rows:
        for start in range(0, width, 8):
            byte = 0
            for bit, char in enumerate(row[start:start + 8]):
                if char == "X":
                    byte |= 1 << bit
            data.append(f"0x{byte:02x}")
    return (f"#define {name}_width {width}\n#define {name}_height {height}\n"
            f"static unsigned char {name}_bits[] = {{\n   {', '.join(data)} }};\n")


def apply_openbox(tokens):
    folder = os.path.join(DATA, "themes", NAME, "openbox-3")
    os.makedirs(folder, exist_ok=True)
    write(os.path.join(folder, "themerc"), fill(template("themerc"), tokens), keep=False)
    for name, rows in XBM.items():
        write(os.path.join(folder, f"{name}.xbm"), xbm(name, rows), keep=False)
    for name in ("desk_toggled", "shade_toggled"):
        write(os.path.join(folder, f"{name}.xbm"), xbm(name, XBM[name.split("_")[0]]), keep=False)
    rc = os.path.join(CONFIG, "openbox", "lxqt-rc.xml")
    if not os.path.exists(rc):
        rc = os.path.join(CONFIG, "openbox", "rc.xml")
    text = read(rc)
    if not text:
        say(f"no {rc}: the window frames theme is installed but not switched on")
        return
    theme = re.search(r"<theme>.*?</theme>", text, re.S)
    if not theme:
        say(f"{rc} has no <theme> section: left alone")
        return
    block = re.sub(r"<name>[^<]*</name>", f"<name>{NAME}</name>", theme[0], count=1)
    fonts = {"ActiveWindow": (FONT_DISPLAY, TITLE_SIZE, "bold"),
             "InactiveWindow": (FONT_DISPLAY, TITLE_SIZE, "bold"),
             "MenuHeader": (FONT_DISPLAY, FONT_SIZE - 1, "bold"),
             "MenuItem": (FONT_UI, FONT_SIZE, "normal"),
             "ActiveOnScreenDisplay": (FONT_DISPLAY, FONT_SIZE, "bold"),
             "InactiveOnScreenDisplay": (FONT_DISPLAY, FONT_SIZE, "bold")}

    def font(match):
        family, size, weight = fonts[match[1]]
        inner = match[2]
        inner = re.sub(r"<name>[^<]*</name>", f"<name>{family}</name>", inner, count=1)
        inner = re.sub(r"<size>[^<]*</size>", f"<size>{size}</size>", inner, count=1)
        inner = re.sub(r"<weight>[^<]*</weight>", f"<weight>{weight}</weight>", inner, count=1)
        return f'<font place="{match[1]}">{inner}</font>'

    block = re.sub(r'<font place="(%s)">(.*?)</font>' % "|".join(fonts), font, block, flags=re.S)
    write(rc, text[:theme.start()] + block + text[theme.end():])
    found = process("openbox")
    if found:
        subprocess.run(["openbox", "--reconfigure"], env=found[2], capture_output=True, timeout=10)
    say(f"window frames: {NAME} (Openbox), titles in {FONT_DISPLAY}")


COLOR = re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b|rgba?\([^)]*\)|hsva?\([^)]*\)")


def recolor(text, colors):
    """LXQt's dark theme, in the palette: grays become the palette's tinted
    grays (dark to s1, light to the accent), its reds become the accent."""
    s1, accent, strong = colors["s1"], colors["accent"], colors["strong"]

    def parse(token):
        t = token.lower()
        if t.startswith("#"):
            t = t[1:]
            if len(t) == 3:
                t = "".join(c * 2 for c in t)
            return tuple(int(t[k:k + 2], 16) for k in (0, 2, 4)), None
        numbers = [n.strip() for n in t[t.index("(") + 1:-1].split(",")]
        if t.startswith("hsv"):
            h, s, v = (float(n) for n in numbers[:3])
            r, g, b = colorsys.hsv_to_rgb(h / 360, s / 255, v / 255)
            return (r * 255, g * 255, b * 255), None
        alpha = None
        if len(numbers) == 4:
            a = numbers[3]
            alpha = float(a[:-1]) / 100 if a.endswith("%") else float(a)
            alpha = alpha / 255 if alpha > 1 else alpha
        return tuple(float(n) for n in numbers[:3]), alpha

    def swap(match):
        try:
            color, alpha = parse(match[0])
        except ValueError:
            return match[0]
        r, g, b = (v / 255 for v in color)
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        if alpha is not None and alpha < 1 and max(color) <= 60:
            new = s1  # dark veils
        elif alpha is not None and alpha < 1:
            new = accent  # light veils: hover and press highlights
        elif s < 0.15:
            new = mix(s1, strong, l ** 1.2)  # grays
        elif h < 0.1 or h > 0.9:
            new = hsl(colorsys.rgb_to_hls(*(v / 255 for v in accent))[0] * 360, 30, max(12, l * 100))
        else:
            return match[0]  # other hues: leave them
        if alpha is not None:
            return "rgba(%d, %d, %d, %d%%)" % (*map(round, new), round(alpha * 100))
        return hexcolor(new)

    return COLOR.sub(swap, text)


def qt_font(family, size, weight=50):
    return f'"{family},{size},-1,5,{weight},0,0,0,0,0"'


def apply_lxqt(tokens, colors, wallpaper):
    source = "/usr/share/lxqt/themes/dark"
    target = os.path.join(DATA, "lxqt", "themes", NAME)
    if not os.path.isdir(source):
        say(f"no {source} to build the LXQt theme from: skipped")
        return
    before = folder_hash(target)
    if os.path.isdir(target):
        shutil.rmtree(target)
    shutil.copytree(source, target)
    # The menu button: the machine's logo in the palette, else elecdex's hexagon.
    if save_logo(os.path.join(target, "mainmenu.png"), colors, 128):
        button = "mainmenu.png"
    else:
        button = "mainmenu.svg"
        write(os.path.join(target, button), fill(template("mainmenu.svg"), tokens), keep=False)
    overrides = fill(template("lxqt-overrides.qss"), dict(tokens, mainmenu=button))
    for name in os.listdir(target):
        if name.endswith(".qss"):
            path = os.path.join(target, name)
            text = recolor(read(path), colors)
            if name == "lxqt-panel.qss":
                text += "\n" + overrides
            write(path, text, keep=False)
    write(os.path.join(target, "wallpaper.cfg"), f"wallpapers/size=1\nwallpapers/1/file={wallpaper}\n",
          keep=False)
    preview = os.path.join(target, "preview.png")
    if os.path.exists(preview):
        os.remove(preview)

    conf = os.path.join(CONFIG, "lxqt", "lxqt.conf")
    text = read(conf) or "[General]\n__userfile__=true\n"
    text = ini_set(text, "General", {"theme": NAME})
    if before and folder_hash(target) != before:
        # The same theme with new files: LXQt's programs reload it when this changes.
        text = ini_set(text, "General", {"__theme_updated__": str(int(time.time() * 1000))})
    text = ini_set(text, "Palette", {
        "window_color": tokens["s2"], "window_text_color": tokens["accent"],
        "base_color": tokens["s1"], "text_color": tokens["accent"],
        "highlight_color": tokens["accent"], "highlighted_text_color": tokens["s1"],
        "link_color": tokens["info"], "link_visited_color": tokens["strong"]})
    text = ini_set(text, "Qt", {"style": QT_STYLE, "font": qt_font(FONT_UI, FONT_SIZE, 57)})
    write(conf, text)
    say(f"LXQt: theme {NAME}, {QT_STYLE} widgets in the palette, {FONT_UI} {FONT_SIZE}")


def apply_panel(tokens):
    conf = os.path.join(CONFIG, "lxqt", "panel.conf")
    if not os.path.exists(conf):
        return

    def own_colors(text):
        """Whether a panel has colors of its own, which win over the theme's
        (lxqt-panel writes an unset color as an invalid one: spec 0)."""
        for key, value in re.findall(r"^(background-color|font-color|background-image|opacity)=(.*)$",
                                     text, re.M):
            if key == "opacity" and value.strip() != "100":
                return True
            if key.endswith("color") and "\\x43\\0\\xff\\xff" not in value and value.strip():
                return True
            if key == "background-image" and value.strip():
                return True
        return False

    def change():
        text = read(conf)
        for panel in re.findall(r"^\[(panel\d+)\]", text, re.M):
            text = ini_set(text, panel, {"background-color": None, "font-color": None,
                                         "background-image": None, "opacity": None})
        write(conf, text)

    if not own_colors(read(conf)):
        say("panel: in the theme's colors (it follows the LXQt theme)")
        return
    if restart("lxqt-panel", change, module="lxqt-panel.desktop"):
        say("panel: restarted in the theme's colors")
    else:
        say("panel: in the theme's colors from the next login")


def apply_desktop(tokens, wallpaper, redrawn=True):
    conf = os.path.join(CONFIG, "pcmanfm-qt", "lxqt", "settings.conf")

    def changed(text):
        return ini_set(text or "[Desktop]\n", "Desktop", {
            "Wallpaper": wallpaper, "WallpaperMode": "stretch", "PerScreenWallpaper": "false",
            "WallpaperRandomize": "false", "TransformWallpaper": "false",
            "BgColor": tokens["s1"], "FgColor": tokens["accent"], "ShadowColor": "#000000",
            "Font": qt_font(FONT_UI, FONT_SIZE - 1, 57)})

    def change():
        write(conf, changed(read(conf)))

    current = read(conf)
    if not redrawn and current and changed(current) == current:
        say("desktop: wallpaper and settings already in place")
        return

    found = process("pcmanfm-qt")
    windows = ""
    if found:
        try:
            windows = subprocess.run(["wmctrl", "-l"], env=found[2], capture_output=True, text=True,
                                     timeout=5).stdout
        except (OSError, subprocess.TimeoutExpired):
            windows = ""
    # Restarting pcmanfm-qt closes its file manager windows too: not while any are open.
    open_windows = [line for line in windows.splitlines() if _is_pcmanfm_window(line, found)]
    if found and open_windows:
        change()
        say("desktop: wallpaper set; file manager windows are open, so it shows after the next login")
        return
    if restart("pcmanfm-qt", change, quit_argv=["pcmanfm-qt", "--quit"], module="lxqt-desktop.desktop"):
        say(f"desktop: one wallpaper across every monitor ({wallpaper})")
    else:
        say("desktop: wallpaper set for the next login")


def _is_pcmanfm_window(line, found):
    """Whether a wmctrl -l line is a pcmanfm-qt file manager window (not its desktop)."""
    if not found:
        return False
    window = line.split()[0]
    try:
        out = subprocess.run(["xprop", "-id", window, "WM_CLASS", "_NET_WM_WINDOW_TYPE"], env=found[2],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return '"pcmanfm-qt"' in out and "_NET_WM_WINDOW_TYPE_DESKTOP" not in out


def theme_names():
    """xscreensaver's list of unlock dialog themes (for its settings app's
    menu), with Desktop Aura added: its resources go by the name downcased,
    without spaces."""
    names = "Default"
    text = read("/etc/X11/app-defaults/XScreenSaver").replace("\\\n", " ")
    found = re.search(r"^\*themeNames:\s*(.+)$", text, re.M)
    if found:
        names = re.sub(r"\s+", " ", found[1]).strip()
    if "Desktop Aura" not in names:
        names += ", Desktop Aura"
    return names


def lock_resources(tokens):
    return fill(template("xresources"), dict(tokens, theme_names=theme_names()))


def apply_lock(tokens):
    path = os.path.join(HOME, ".Xresources")
    text = read(path)
    block = "! >>> Desktop-Aura theme\n" + lock_resources(tokens) + "! <<< Desktop-Aura theme\n"
    text = re.sub(r"! >>> Desktop-Aura theme\n.*?! <<< Desktop-Aura theme\n", "", text, flags=re.S)
    write(path, (text.rstrip("\n") + "\n\n" if text.strip() else "") + block)
    env = desktop_env()
    subprocess.run(["xrdb", "-merge", path], env=env, capture_output=True, timeout=10)
    conf = os.path.join(HOME, ".xscreensaver")
    text = read(conf)
    if text:
        if re.search(r"^dialogTheme:.*$", text, re.M):
            text = re.sub(r"^dialogTheme:.*$", "dialogTheme:\tdesktopaura", text, flags=re.M)
        else:
            text = text.rstrip("\n") + "\ndialogTheme:\tdesktopaura\n"
        write(conf, text)
        say("lock screen: xscreensaver's unlock dialog in the palette")
    else:
        say("lock screen: no ~/.xscreensaver yet (open xscreensaver-settings once); colors are ready")


def ansi(colors):
    """qtermwidget color sections: base colors leaning ANSI_PULL toward the accent."""
    accent = colors["accent"]
    base = [colors["s2"], colors["danger"], colors["ok"], colors["warn"], colors["info"],
            hsl(285, 55, 70), hsl(186, 60, 60), colors["accent"]]
    out = []
    for k, color in enumerate(base):
        normal = mix(color, accent, ANSI_PULL) if 0 < k < 7 else color
        bright = mix(normal, (255, 255, 255), 0.12) if k else colors["line"]
        for suffix, c in (("", normal), ("Intense", bright)):
            out.append(f"[Color{k}{suffix}]\nColor={round(c[0])},{round(c[1])},{round(c[2])}\n")
    return "\n".join(out)


def apply_terminal(tokens, colors):
    folder = os.path.join(DATA, "qterminal", "color-schemes")
    scheme = fill(template("colorscheme"), dict(tokens, ansi=ansi(colors)))
    write(os.path.join(folder, f"{NAME}.colorscheme"), scheme, keep=False)
    conf = os.path.join(CONFIG, "qterminal.org", "qterminal.ini")
    if process("qterminal"):
        say(f"terminal: color scheme {NAME} installed; qterminal is open, so pick it in its "
            f"Preferences (it saves its own settings as it quits)")
        return
    text = read(conf) or "[General]\n"
    text = ini_set(text, "General", {"colorScheme": NAME, "fontFamily": FONT_MONO,
                                     "fontSize": str(MONO_SIZE)})
    write(conf, text)
    say(f"terminal: qterminal in {NAME} colors, {FONT_MONO} {MONO_SIZE}")


# ---------------------------------------------------------------------------
# The login screen

LOGIN_FONTS = {
    "ChakraPetch-Regular.ttf": "ChakraPetch-Regular.ttf",
    "ChakraPetch-Medium.ttf": "ChakraPetch-Medium.ttf",
    "ChakraPetch-SemiBold.ttf": "ChakraPetch-SemiBold.ttf",
    "SairaCondensed-Regular.ttf": "SairaCondensed-Regular.ttf",
    "SairaCondensed-Medium.ttf": "SairaCondensed-Medium.ttf",
    "SairaCondensed-SemiBold.ttf": "SairaCondensed-SemiBold.ttf",
    "JetBrainsMono[wght].ttf": "JetBrainsMono.ttf",
}


def make_login(folder, tokens, colors):
    import patterns
    os.makedirs(os.path.join(folder, "fonts"), exist_ok=True)
    for name in ("Main.qml", "metadata.desktop"):
        shutil.copy(os.path.join(HERE, "login", name), os.path.join(folder, name))
    image = patterns.render(LOGIN_WALLPAPER, 1920, 1080, pattern_palette(colors), WALLPAPER_SEED * 101)
    image.save(os.path.join(folder, "background.png"))
    image.resize((480, 270)).save(os.path.join(folder, "preview.png"))
    missing = []
    for source, target in LOGIN_FONTS.items():
        path = os.path.join(FONT_DIR, source)
        if os.path.exists(path):
            shutil.copy(path, os.path.join(folder, "fonts", target))
        else:
            missing.append(source)
    if missing:
        say(f"no {', '.join(missing)} in {FONT_DIR}: the login screen uses other fonts "
            f"(./setup.sh --user downloads them)")

    # The mark by the host name: the machine's logo in the palette (else the hexagon).
    mark = "logo.png" if save_logo(os.path.join(folder, "logo.png"), colors, 128) else ""

    def argb(name, alpha):
        return "#%02x%s" % (round(alpha * 255), tokens[name][1:])

    conf = {"background": "background.png", "logo": mark, "s0": tokens["s0"], "s1": tokens["s1"],
            "s2": tokens["s2"], "line": tokens["line"], "accent": tokens["accent"],
            "strong": tokens["strong"], "muted": tokens["muted"], "accentDim": argb("accent", 0.5),
            "accentSoft": tokens["accent_soft"], "panel": argb("s1", 0.86), "danger": tokens["danger"],
            "warn": tokens["warn"], "ok": tokens["ok"]}
    with open(os.path.join(folder, "theme.conf"), "w") as f:
        f.write(f"# Desktop-Aura login screen, {THEME.upper()} palette. Made by theme/aura-theme.py.\n")
        f.write("[General]\n" + "".join(f"{k}={v}\n" for k, v in conf.items()))


def make_splash(folder, tokens, colors):
    """The boot splash, a Plymouth theme, in folder (setup.sh installs it as
    SPLASH_FOLDER). Drawing the frames takes a while, so folder keeps a hash of
    what went into them (.made: the frame count, the frames played once, the
    hash) and they're only drawn again when that changes. False without LOGO."""
    import hashlib
    path = logo_path()
    if not path:
        return False
    still, shake, settle, fade = SPLASH_SECONDS
    made = hashlib.sha256(repr((
        file_hash(path), file_hash(os.path.join(HERE, "logo.py")), LOGO_COLORS, LOGO_GROUND,
        LOGO_GEARS, LOGO_DEPTH, SPLASH_SIZE, SPLASH_SECONDS, SPLASH_SPEED,
        logo_color(LOGO_GROUND, colors), [logo_color(c, colors) for _, c in LOGO_COLORS])).encode()).hexdigest()
    stamp = os.path.join(folder, ".made")
    try:
        count, intro, before = read(stamp).split()
        count, intro = int(count), int(intro)
    except ValueError:
        before = None
    if before == made and all(os.path.exists(os.path.join(folder, f"frame-{k}.png")) for k in range(count)):
        say(f"boot splash: the frames in {folder} are up to date")
    else:
        import logo
        image, recolor = themed_logo(colors)
        gears = None
        if LOGO_GEARS:
            try:
                gears = logo.Gears(image, LOGO_GEARS, LOGO_DEPTH)
            except (KeyError, ValueError) as e:
                fail(f"LOGO_GEARS: {e}")
            if gears.clashes():
                say("LOGO_GEARS: the first two gears' teeth run into each other as they turn: "
                    "check their tooth angles")
        say(f"boot splash: drawing the frames ({SPLASH_SIZE} px)...")
        frames, intro = logo.splash_frames(image, recolor, gears, size=SPLASH_SIZE, still=still, shake=shake,
                                           settle=settle, fade=fade, speed=SPLASH_SPEED)
        count = len(frames)
        os.makedirs(folder, exist_ok=True)
        for old in os.listdir(folder):
            if old.startswith("frame-") or old == ".made":
                os.remove(os.path.join(folder, old))
        for k, frame in enumerate(frames):
            frame.save(os.path.join(folder, f"frame-{k}.png"), optimize=True)
        with open(stamp, "w") as f:
            f.write(f"{count} {intro} {made}\n")
        say(f"boot splash: {count} frames in {folder}, {intro} once and the rest looping")

    def floats(name):
        return ", ".join("%.3f" % (v / 255) for v in rgb(tokens[name]))

    values = {"frames": str(count), "intro": str(intro), "still": str(round(still * 50)),
              "background": floats("s0"), "accent": floats("accent"), "folder": SPLASH_FOLDER}
    for name in ("desktop-aura.script", "desktop-aura.plymouth"):
        with open(os.path.join(HERE, "splash", name), encoding="utf-8") as f:
            text = fill(f.read(), values)
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(text)
    return True


# ---------------------------------------------------------------------------

def restore():
    """Put back every settings file as it was before the first --apply."""
    if not os.path.isdir(BACKUP_DIR):
        say("nothing to restore: --apply hasn't changed anything yet")
        return
    restored = []
    for top, _dirs, files in os.walk(BACKUP_DIR):
        for name in files:
            saved = os.path.join(top, name)
            relative = os.path.relpath(saved, BACKUP_DIR)
            if relative.endswith(".absent"):
                relative = relative[:-len(".absent")]
                restored.append((relative, None))
            else:
                restored.append((relative, saved))

    def put_back(prefixes):
        for relative, saved in restored:
            if not relative.startswith(prefixes):
                continue
            path = os.path.join(HOME, relative)
            if saved is None:
                if os.path.exists(path):
                    os.remove(path)
            else:
                shutil.copy2(saved, path)
            say(f"restored ~/{relative}")

    put_back((".config/lxqt/lxqt.conf", ".config/openbox", ".Xresources", ".xscreensaver",
              ".config/qterminal.org"))
    # The loaded resources still pick the unlock dialog's theme until the next
    # login: pick xscreensaver's own again.
    try:
        subprocess.run(["xrdb", "-merge", "-nocpp"], input="*dialogTheme:\tdefault\n", text=True,
                       env=desktop_env(), capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass
    restart("lxqt-panel", lambda: put_back((".config/lxqt/panel.conf",)), module="lxqt-panel.desktop")
    restart("pcmanfm-qt", lambda: put_back((".config/pcmanfm-qt",)), quit_argv=["pcmanfm-qt", "--quit"],
            module="lxqt-desktop.desktop")
    found = process("openbox")
    if found:
        subprocess.run(["openbox", "--reconfigure"], env=found[2], capture_output=True, timeout=10)
    shutil.rmtree(BACKUP_DIR)
    say("done: the desktop is as it was (log out and back in for anything still in the new look)")


def file_hash(path):
    import hashlib
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def folder_hash(folder):
    """One hash of every file's name and contents in folder, or None if there's no folder."""
    import hashlib
    if not os.path.isdir(folder):
        return None
    digest = hashlib.sha256()
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(root, name)
            digest.update(os.path.relpath(path, folder).encode() + b"\0" + (file_hash(path) or "").encode())
    return digest.hexdigest()


def check_fonts():
    try:
        families = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
    except OSError:
        return
    for family in {FONT_DISPLAY, FONT_UI, FONT_MONO}:
        if family not in families:
            say(f"font {family} isn't installed: ./setup.sh --user downloads it (until then, "
                f"a fallback font shows)")


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Desktop-Aura's design system.")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--apply", nargs="*", metavar="PART", choices=ALL_PARTS,
                      help="draw, write and switch the desktop to it (only the PARTs named, if any)")
    what.add_argument("--restore", action="store_true", help="put back what --apply changed")
    what.add_argument("--login", metavar="DIR", help="make the login screen theme in DIR")
    what.add_argument("--splash", metavar="DIR", help="make the boot splash (a Plymouth theme) in DIR")
    what.add_argument("--wallpapers", metavar="DIR", help="only draw the wallpapers")
    what.add_argument("--palette", action="store_true", help="print the palette")
    what.add_argument("--patterns", action="store_true", help="list the wallpaper patterns")
    parser.add_argument("--settings", metavar="FILE")
    args = parser.parse_args()

    path = args.settings
    if not path:
        here = os.path.join(HERE, "theme.settings.py")
        path = here if os.path.exists(here) else os.path.join(CONFIG, "aura-theme.settings.py")
    load_settings(path, bool(args.settings))
    tokens, colors = palette()

    if args.palette:
        for name in ("s0", "s1", "s2", "line", "accent", "strong", "muted", "accent_dim", "faint",
                     "danger", "warn", "ok", "info"):
            print(f"  {name:<11} {tokens[name]}")
        print(f"  fonts       {FONT_DISPLAY} / {FONT_UI} / {FONT_MONO}")
        return
    if args.patterns:
        import patterns
        for name, about in patterns.PATTERNS.items():
            print(f"  {name:<9} {about}")
        return
    for name in list(WALLPAPERS.values()) + [WALLPAPER, LOGIN_WALLPAPER]:
        import patterns
        if name not in patterns.PATTERNS:
            fail(f"no wallpaper pattern {name!r}: there are {', '.join(patterns.PATTERNS)}")
    if args.restore:
        restore()
        return
    if args.login:
        make_login(args.login, tokens, colors)
        say(f"login screen theme made in {args.login}")
        return
    if args.splash:
        if not make_splash(args.splash, tokens, colors):
            say("no boot splash: the settings have no LOGO")
            sys.exit(3)
        return
    if args.wallpapers:
        draw_wallpapers(colors, args.wallpapers)
        return

    print(f"Desktop-Aura theme: elecdex {THEME.upper()}, accent {tokens['accent']}")
    check_fonts()
    parts = set(args.apply or PARTS)
    wallpaper = os.path.join(WALLPAPER_DIR, "desktop.png")
    before = file_hash(wallpaper)
    if parts & {"lxqt", "desktop"} or not before:
        wallpaper = draw_wallpapers(colors, WALLPAPER_DIR)
    redrawn = file_hash(wallpaper) != before
    if "openbox" in parts:
        apply_openbox(tokens)
    if "lxqt" in parts:
        apply_lxqt(tokens, colors, wallpaper)
    if "panel" in parts:
        apply_panel(tokens)
    if "desktop" in parts:
        apply_desktop(tokens, wallpaper, redrawn)
    if "lock" in parts:
        apply_lock(tokens)
    if "terminal" in parts:
        apply_terminal(tokens, colors)
    say(f"the originals of every settings file changed are in {BACKUP_DIR} "
        f"(--restore puts them back)")


if __name__ == "__main__":
    main()

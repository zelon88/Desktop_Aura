#!/usr/bin/env python3
"""
codestream.py: a screensaver that types out source code.

Two presets set how the code arrives. "machine" (the default): code pours
onto a black screen the way a busy machine prints console output. It comes
out fast and smooth while the machine's (pretend) load is low. When the load
rises it slows down, stalls, and lets the held-back output out in bursts of
whole lines. "human": a person types it into an editor, a key at a time, with
pauses between words and lines, longer ones to think, and now and then a
wrong key, noticed and backspaced. "random" picks either and varies its pace
and looks. Each block of code arrives in plain gray and is syntax-highlighted
in a quick sweep as soon as it is complete: at a blank line, or after
BLOCK_MAX_LINES lines (one, for "human": each line when Enter is pressed).

A small meter in the top right corner shows the pretend load and the speed
(for "human", the typing speed in words a minute).

Looks, all off unless set: THEME colors everything at once (tron, amber,
phosphor, ice, crimson, synthwave; the amber, phosphor and crimson ones in
shades of one color, like old terminals). FRAME puts the code in a box on
part of the screen, with a border around it. TITLE_BAR runs a bar along the
box's top, with a logo, a title, the host, user, date and time, and the
meters. SCANLINES lays an old CRT's scan lines over the box, the border or
both, and BURST rolls a washed-out band down them now and then, as when a
camcorder films a CRT. EFFORT adds a made-up "cognitive effort" bar that
rises, falls and spikes, and ACTIVITY says in words what the developer (or
the machine) is doing.

The code comes from the folders and git repositories named on the command line
(or in SOURCES), mixed together, one file (or a part of a long one) at a time,
in random order. A repository is given as a URL, or as owner/name for GitHub.
It is cloned (only its latest commit) into ~/.cache/desktop-aura/codestream/
the first time, and updated in the background once that copy is older than
REFRESH_DAYS. Nothing runs from the code it shows: files are only read and
colored.

As an xscreensaver hack it draws into the window xscreensaver gives it (the
XSCREENSAVER_WINDOW variable), one copy per monitor, each with its own files;
xscreensaver ends it. setup.sh adds it to xscreensaver's list as "Codestream".
Full-screen (--geometry), any key, click or mouse movement ends it; with --grab
it also takes the keyboard and mouse, so that input goes nowhere else. In a
window, Esc or q closes it.

Usage
  codestream.py [SOURCE ...]                     in a window, to try it out
  codestream.py --geometry WxH+X+Y [SOURCE ...]  full-screen at that spot
  codestream.py --window-id ID [SOURCE ...]      inside another program's window
  codestream.py --list [SOURCE ...]              print the files it would show
  codestream.py --preset human|machine|random    start from that preset
  codestream.py --randomize                      vary the preset at random
  codestream.py --set NAME=VALUE ...             change any setting below
  codestream.py --screen N                       use monitor N's SCREENS entry
  codestream.py --print-settings [...]           print every setting, as resolved
  codestream.py --settings FILE ...              settings from FILE

Settings: a codestream.settings.py next to this file (or --settings FILE) can
set any of the UPPER_CASE names below, in Python. Each setting comes from, in
order, the last one winning: its default here, the preset (PRESET, varied if
RANDOMIZE), the settings file, the file's SCREENS entry for the monitor this
copy is on (counted from the left), then --set. --print-settings shows the
result, with what each setting does. With no SOURCE anywhere it shows the
Desktop-Aura repo it came from.
"""

import argparse
import ast
import base64
import bisect
import collections
import colorsys
import copy
import ctypes
import getpass
import io
import math
import os
import pprint
import queue
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

try:
    from pygments.lexers import find_lexer_class_for_filename, guess_lexer
    from pygments.styles import get_style_by_name
    from pygments.token import Token
    from pygments.util import ClassNotFound
except ImportError:
    sys.exit("codestream: needs Pygments (sudo apt install python3-pygments)")

# setup.sh fills in the Desktop-Aura repo's folder as it installs this file.
# Run from the repo itself, the placeholder is left as it is, so use the
# folder this file is in.
REPO = "@REPO@"
if REPO.startswith("@"):
    REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# What to show: folders, git URLs or GitHub owner/name. The command line's
# SOURCEs replace these; with neither, the Desktop-Aura repo.
SOURCES = []

# Where to start: one of PRESETS (below), or "random" for any of them, varied.
PRESET = "machine"         # "machine", "human" or "random"
RANDOMIZE = False          # vary the preset's pace and looks (RANDOM_RANGES) each time
SEED = None                # a number: the same random choices every time

# Each monitor's own settings, as {monitor: {NAME: value, ...}}. A monitor is its
# number counted from the left, as elecdex counts them, or its output name
# ("DP-1"). An entry can set anything here: PRESET, RANDOMIZE, SOURCES, STYLE, ...
SCREENS = {}

# Looks
STYLE = "monokai"          # the Pygments color style for finished blocks
BACKGROUND = "#000000"
RAW_COLOR = "#8b9a91"      # code that hasn't been highlighted yet
HEADER_COLOR = "#4e5c55"   # the line naming each file, and clone messages
FONT_FAMILY = "DejaVu Sans Mono"
LINES_ON_SCREEN = 62       # sets the font size from the screen's height
LINE_SPACING = 1.17        # a line's height over the font size, for LINES_ON_SCREEN
PADDING = (14, 10)         # around the text, in pixels: (left and right, top and bottom)
HIGHLIGHT = True           # False: the code stays RAW_COLOR, uncolored
SHOW_HEADERS = True        # a line naming each file before it
HEADER_WIDTH = 72          # that line's length, in characters
CURSOR = "block"           # where the text is typed: "block", "blink" or "none"
WINDOW_SIZE = "1280x800"   # without --geometry
SHOW_LOAD = True           # the load meter, top right
METER_LINES = 62           # sets the meters' font size, as LINES_ON_SCREEN sets the code's
METER_SAMPLES = 24         # the load meter's history, in samples
METER_SECONDS = 1.0        # between samples

# Themes: THEME sets the colors above and below (and, for some, STYLE and
# MONOCHROME) all at once. A setting given in the same place as THEME, or
# later, still wins (see "Settings" in the docstring).
THEME = None               # one of THEMES, "random" for any of them, or None: the colors as set
MONOCHROME = False         # finished code in shades of ACCENT_COLOR's hue instead of STYLE's colors
ACCENT_COLOR = "#8b9a91"   # the box's frame, the title bar's text and the effort bar

# The viewer: the code in a box, framed, with a border around it
FRAME = False              # True: the code sits in a framed box; the rest of the screen is border
BOX_SIZE = (94, 92)        # with FRAME: the box's width and height, in % of the screen's
BORDER_BACKGROUND = "#05080d"  # the border's color
BORDER_GRID = True         # with FRAME: a faint grid of dots, and rulers along the box
BORDER_LABELS = True       # with FRAME: the monitor's number, output and size, small, in the border

# An old CRT: dark scan lines, and now and then a washed-out band that rolls
# down the screen, as when a camcorder films a CRT out of sync
SCANLINES = None           # scan lines over the "box", the "border" or "both"; None: none
SCANLINE_GAP = 3           # a scan line every this many pixels
SCANLINE_COLOR = "#000000"  # the scan lines' color
BURST = False              # with SCANLINES: the rolling washed-out band
BURST_EVERY = (3.0, 11.0)  # seconds between bands
BURST_SECONDS = (0.9, 2.4)  # how long one takes to roll across the screen
BURST_HEIGHT = (0.08, 0.3)  # its height, as a share of the screen's
BURST_COLOR = "#575e5e"    # the scan lines' color in the middle of the band

# The title bar, across the top of the box
TITLE_BAR = False          # a bar with a logo, TITLE, TITLE_FIELDS and the meters
TITLE = "codestream"       # its title: {host}, {user}, {monitor} and {output} are filled in
TITLE_LOGO = None          # a picture (PNG, JPEG) at its left: a path, or one relative to the settings file's folder or the repo
TITLE_FIELDS = ("host", "user", "date", "time")  # after the title: any of host, user, monitor, output, date, time
TITLE_TINT = "theme"       # the title's and logo's color: "theme" (ACCENT_COLOR), "#rrggbb", or None (the logo's own)
TITLE_BAR_BACKGROUND = "#0b0f0e"  # the bar's color
DATE_FORMAT = "%Y-%m-%d"   # the date field, as strftime writes it
TIME_FORMAT = "%H:%M:%S"   # the time field, the same way

# Two made-up meters, next to the load meter (in the title bar, or else in the
# strip along the top)
EFFORT = False             # a "cognitive effort" bar that rises, falls and spikes
EFFORT_LABEL = "cognitive effort"  # the bar's name
EFFORT_WIDTH = 14          # the bar's length, in characters
EFFORT_SPIKE_EVERY = 16.0  # seconds between spikes, on average
EFFORT_HOT_COLOR = "#efc139"  # the bar's color above 85 %
ACTIVITY = False           # what the developer (or the machine) is doing, in words, with a spinner
ACTIVITY_SECONDS = (4.0, 10.0)  # how long each lasts, unless what they're doing changes first
# ACTIVITY's words, by what the cadence is doing ("human": reading, thinking,
# typing, fixing a typo; "machine": streaming, line-buffered, stalled). In
# them, {file} is the file being shown and {lang} its language.
ACTIVITIES = {
    "reading": ["Reading {file}", "Reviewing {file}", "Reading the surrounding code",
                "Checking the call sites", "Getting oriented in {file}",
                "Looking for how this was done before"],
    "thinking": ["Weighing the approach", "Tracing the control flow", "Considering edge cases",
                 "Checking assumptions", "Planning the next change", "Reasoning about state",
                 "Thinking through error handling", "Reviewing the data model",
                 "Sketching the interface", "Estimating the impact",
                 "Working out the invariants", "Considering performance"],
    "typing": ["Writing {lang}", "Implementing the change", "Refactoring {file}",
               "Adding error handling", "Writing a helper", "Tightening the logic",
               "Extending {file}", "Documenting as I go", "Cleaning up", "Wiring it together"],
    "fixing a typo": ["Fixing a typo", "Correcting a mistake"],
    "streaming": ["Compiling {file}", "Building", "Running the test suite", "Indexing sources",
                  "Linting the {lang}", "Generating documentation", "Collecting coverage",
                  "Running static analysis", "Packaging the release", "Checking formatting"],
    "line-buffered": ["Running integration tests", "Linking", "Optimizing",
                      "Resolving dependencies", "Building in parallel",
                      "Under load: buffering output"],
    "stalled": ["Waiting on I/O", "Waiting on a lock", "Waiting for a worker",
                "Collecting garbage", "Waiting on the network", "Flushing to disk"],
}

# Pace
CADENCE = "machine"        # how the code comes out: "machine" or "human"
FRAME_MS = 16              # a little over 60 frames a second

# CADENCE "machine": the speed follows a pretend load, from 0 (idle) to 1
# (swamped): LOAD_BASE plus slow waves, and now and then a spike.
FAST_CPS = 1800            # characters a second at load 0
SLOW_CPS = 40              # characters a second at load 1
SPEED_CURVE = 1.3          # above 1, the speed holds up longer as the load rises
JITTER = 0.4               # each frame's speed varies by up to this much
LOAD_BASE = 0.42           # the load the waves swing around
LOAD_WAVES = ((0.26, 41.0), (0.14, 11.3), (0.07, 3.7))  # (height, seconds) of each wave
SPIKE_EVERY = 14.0         # seconds between load spikes, on average
SPIKE_SECONDS = (1.5, 7.0)  # how long a spike lasts
SPIKE_LEVEL = (0.6, 1.0)   # the load during a spike
STALLS_PER_SECOND = 2.5    # at load 1; fewer as the load drops
STALL_SECONDS = (0.08, 0.7)  # how long a stall lasts
LINE_BUFFER_LOAD = 0.55    # above this load, output comes out in whole lines
BUFFER_CHARS = 600         # the most output a stall holds back

# CADENCE "human": a person typing the code into an editor.
TYPING_CPS = 7.0           # keys a second while typing (7 is about 84 words a minute)
TYPING_JITTER = 0.6        # each key's delay varies by up to this much
WORD_PAUSE = (0.0, 0.35)   # seconds after a space or punctuation
LINE_PAUSE = (0.15, 1.2)   # seconds after Enter
BLOCK_PAUSE = (0.8, 3.5)   # seconds before starting the next block
READ_SECONDS = (2.0, 6.0)  # reading a new file before typing it
THINK_EVERY = 30.0         # seconds between longer pauses to think, on average
THINK_SECONDS = (2.0, 8.0)  # how long one lasts
TYPO_RATE = 0.015          # wrong keys, per letter typed
TYPO_AHEAD = (0, 2)        # letters typed past a wrong key before it's noticed
BACKSPACE_CPS = 14.0       # backspacing over a typo, keys a second
AUTO_INDENT = True         # each line's indentation appears at once, as in an editor

# Highlighting
BLOCK_MAX_LINES = 40       # a block without a blank line ends here anyway
SWEEP_LINES = 2            # lines highlighted per frame
KEEP_SCREENS = 2           # text kept, in screens; older lines are dropped

# What to show
MAX_FILE_BYTES = 256 * 1024  # bigger files are skipped
MAX_LINE_CHARS = 1000      # longer lines: minified or data, not worth showing
EXCERPT_LINES = (140, 360)  # files longer than the most show a part this long
TAB_SIZE = 4               # columns a tab takes
SKIP_DIRS = {"node_modules", "vendor", "__pycache__", "build", "dist", "target",
             "venv", "site-packages", "third_party"}
SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.lock",
              "poetry.lock", "composer.lock", "Gemfile.lock", "go.sum"}
SKIP_SUFFIXES = (".min.js", ".min.css", ".map", ".svg", ".lock", ".json", ".csv", ".tsv",
                 ".txt", ".log", ".md", ".markdown", ".rst")  # data and prose, not code
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                     "desktop-aura", "codestream")
REFRESH_DAYS = 7           # update a cloned repository once its copy is this old
GIT_TIMEOUT = 300          # seconds a clone or update may take

# The presets PRESET picks from. Each sets these settings first; the settings
# file, SCREENS and --set come after it. A settings file can add its own:
# PRESETS = dict(PRESETS, mine={...}).
PRESETS = {
    "machine": {"CADENCE": "machine"},
    "human": {"CADENCE": "human", "LINES_ON_SCREEN": 42, "BLOCK_MAX_LINES": 1,
              "SWEEP_LINES": 1, "EXCERPT_LINES": (30, 80), "CURSOR": "blink"},
}

# The themes THEME picks from. Each sets these settings; a settings file can
# add its own: THEMES = dict(THEMES, mine={...}). tron, amber and phosphor are
# elecdex's (and Desktop-Aura's) themes; amber, phosphor and crimson are
# monochrome, like the terminals they're named after.
THEMES = {
    "tron": {"ACCENT_COLOR": "#aecacb", "RAW_COLOR": "#8a9fa1", "HEADER_COLOR": "#5a696c",
             "BACKGROUND": "#000000", "BORDER_BACKGROUND": "#05080d",
             "TITLE_BAR_BACKGROUND": "#0b1118", "BURST_COLOR": "#575e5e",
             "EFFORT_HOT_COLOR": "#efc139", "MONOCHROME": False},
    "amber": {"ACCENT_COLOR": "#f2960d", "RAW_COLOR": "#bd750a", "HEADER_COLOR": "#794b06",
              "BACKGROUND": "#000000", "BORDER_BACKGROUND": "#0a0603",
              "TITLE_BAR_BACKGROUND": "#160e06", "BURST_COLOR": "#68512e",
              "EFFORT_HOT_COLOR": "#ffeb99", "MONOCHROME": True},
    "phosphor": {"ACCENT_COLOR": "#31c445", "RAW_COLOR": "#269935", "HEADER_COLOR": "#186222",
                 "BACKGROUND": "#000000", "BORDER_BACKGROUND": "#020703",
                 "TITLE_BAR_BACKGROUND": "#061109", "BURST_COLOR": "#375c3c",
                 "EFFORT_HOT_COLOR": "#bfffb2", "MONOCHROME": True},
    "ice": {"ACCENT_COLOR": "#79c0ec", "RAW_COLOR": "#5e96b8", "HEADER_COLOR": "#3d6076",
            "BACKGROUND": "#000000", "BORDER_BACKGROUND": "#03070c",
            "TITLE_BAR_BACKGROUND": "#08121c", "BURST_COLOR": "#495b66",
            "EFFORT_HOT_COLOR": "#f5ca47", "MONOCHROME": False, "STYLE": "nord"},
    "crimson": {"ACCENT_COLOR": "#e74051", "RAW_COLOR": "#b5323f", "HEADER_COLOR": "#742029",
                "BACKGROUND": "#000000", "BORDER_BACKGROUND": "#0a0304",
                "TITLE_BAR_BACKGROUND": "#170709", "BURST_COLOR": "#653b3f",
                "EFFORT_HOT_COLOR": "#ffc2a3", "MONOCHROME": True},
    "synthwave": {"ACCENT_COLOR": "#ef61d3", "RAW_COLOR": "#bb4ca5", "HEADER_COLOR": "#783169",
                  "BACKGROUND": "#000000", "BORDER_BACKGROUND": "#0b0312",
                  "TITLE_BAR_BACKGROUND": "#160622", "BURST_COLOR": "#674360",
                  "EFFORT_HOT_COLOR": "#47e4f5", "MONOCHROME": False, "STYLE": "paraiso-dark"},
}

# What RANDOMIZE varies, by CADENCE ("any": both). (low, high) picks a number
# in between; a list picks one of its items.
RANDOM_RANGES = {
    "machine": {"FAST_CPS": (600, 3200), "SLOW_CPS": (15, 120), "JITTER": (0.1, 0.6),
                "LOAD_BASE": (0.2, 0.65), "SPIKE_EVERY": (5.0, 30.0),
                "STALLS_PER_SECOND": (0.5, 5.0), "LINE_BUFFER_LOAD": (0.35, 0.8),
                "LINES_ON_SCREEN": (48, 90), "BLOCK_MAX_LINES": (10, 60)},
    "human": {"TYPING_CPS": (3.5, 11.0), "TYPO_RATE": (0.0, 0.04),
              "THINK_EVERY": (12.0, 60.0), "LINES_ON_SCREEN": (30, 54)},
    "any": {"STYLE": ["monokai", "dracula", "native", "one-dark", "nord", "gruvbox-dark",
                      "github-dark", "solarized-dark", "fruity", "inkpot", "zenburn",
                      "material", "paraiso-dark", "stata-dark"],
            "SHOW_LOAD": [True, True, False],
            "THEME": [None, None, "tron", "amber", "phosphor", "ice", "crimson", "synthwave"],
            "SCANLINES": [None, None, None, "box", "both"], "BURST": [False, True]},
}

# Every setting and its default, in the order above.
DEFAULTS = {name: value for name, value in globals().items() if name.isupper()}

GITHUB_SHORT = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
KEYBOARD = ["1234567890-=", "qwertyuiop[]", "asdfghjkl;'", "zxcvbnm,./"]  # US, for typos


# Inside xscreensaver, quiet: it shows a hack's error output on the screen.
quiet = False
# Characters that fit across the screen, once it is known: file headers are kept within it.
columns = None
# The monitor this copy is on, as (number, output name), and the settings
# file's folder (TITLE_LOGO is looked for there): set by main().
monitor_info = (None, None)
settings_dir = None


def say(message):
    if not quiet:
        print(f"codestream: {message}", file=sys.stderr, flush=True)


def rgb(color):
    """#rrggbb as (r, g, b), each 0 to 255."""
    color = color.lstrip("#")
    return tuple(int(color[k:k + 2], 16) for k in (0, 2, 4))


def hexcolor(values):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in values)


def mix(a, b, amount):
    """Color a (#rrggbb), moved amount (0 to 1) of the way to color b."""
    return hexcolor(x + (y - x) * amount for x, y in zip(rgb(a), rgb(b)))


# ---------------------------------------------------------------------------
# Settings: the defaults above, a preset, the settings file, the monitor's
# SCREENS entry and --set, in that order.

def read_settings_file(path, given):
    """{NAME: value} for each setting the file sets (or changes in place), or
    None if there is no file. The file runs with the defaults already set, so
    it can build on them (SKIP_DIRS | {"docs"})."""
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), path)
    except FileNotFoundError:
        if given:
            sys.exit(f"codestream: no settings file at {path}")
        return None
    except (OSError, SyntaxError, ValueError) as e:
        sys.exit(f"codestream: can't read the settings in {path}: {e}")
    assigned = {node.id for node in ast.walk(tree)
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
    namespace = dict(copy.deepcopy(DEFAULTS), re=re)
    try:
        exec(compile(tree, path, "exec"), namespace)
    except Exception as e:
        sys.exit(f"codestream: the settings in {path} failed: {type(e).__name__}: {e}")
    for name in sorted(assigned):
        if name.isupper() and name not in DEFAULTS:
            say(f"{path} sets {name}, which isn't a setting: ignored")
    return {name: namespace[name] for name in DEFAULTS
            if name in assigned or namespace[name] != DEFAULTS[name]}


def known(settings, where):
    """settings without the names that aren't settings (with a warning)."""
    for name in settings:
        if name not in DEFAULTS:
            say(f"{where} sets {name}, which isn't a setting: ignored")
    return {name: value for name, value in settings.items() if name in DEFAULTS}


def random_value(spec, rng):
    """A random pick from spec: a list's item, or a number between (low, high)."""
    if isinstance(spec, (list, set)):
        return rng.choice(sorted(spec, key=repr))
    low, high = spec
    if isinstance(low, int) and isinstance(high, int):
        return rng.randint(low, high)
    return round(rng.uniform(low, high), 3)


def resolve(file_values, monitor, preset=None, randomize=False, sets=None):
    """Every setting for this copy, as {NAME: value}. monitor is (number, name)
    of the monitor it is on, or (None, None)."""
    file_values = file_values or {}
    screens = file_values.get("SCREENS", DEFAULTS["SCREENS"])
    entry = {}
    for key in monitor:
        if key is not None and key in screens:
            entry.update(known(screens[key], f"SCREENS[{key!r}]"))
    sets = known(sets or {}, "--set")
    layers = (sets, entry, file_values)

    def given(name, default=None):
        for layer in layers:
            if name in layer:
                return layer[name]
        return DEFAULTS[name] if default is None else default

    seed = given("SEED")
    rng = random.Random(None if seed is None else f"{seed}/{monitor[0]}")
    presets = given("PRESETS")
    preset = preset or given("PRESET")
    randomize = randomize or given("RANDOMIZE")
    if preset == "random":
        preset, randomize = rng.choice(sorted(presets)), True
    if preset not in presets:
        sys.exit(f"codestream: no preset {preset!r}; there are: {', '.join(sorted(presets))}, random")
    base = known(presets[preset], f"PRESETS[{preset!r}]")
    if randomize:
        cadence = given("CADENCE", base.get("CADENCE", DEFAULTS["CADENCE"]))
        ranges = given("RANDOM_RANGES")
        for name, spec in {**ranges.get("any", {}), **ranges.get(cadence, {})}.items():
            if name in DEFAULTS:
                base[name] = random_value(spec, rng)
    # A THEME sets its colors where it is given: a layer's own settings beat
    # its theme, and a later layer's beat both.
    themes = given("THEMES")
    values = copy.deepcopy(DEFAULTS)
    for layer in (base, file_values, entry, sets):
        theme = layer.get("THEME")
        if theme == "random":
            theme = rng.choice(sorted(themes))
        if theme is not None:
            if theme not in themes:
                sys.exit(f"codestream: no theme {theme!r}; there are: "
                         f"{', '.join(sorted(themes))}, random")
            values.update(known(themes[theme], f"THEMES[{theme!r}]"))
        values.update(layer)
        if theme is not None:
            values["THEME"] = theme
    values["PRESET"], values["RANDOMIZE"] = preset, randomize
    if values["CADENCE"] not in ("machine", "human"):
        sys.exit(f"codestream: CADENCE is {values['CADENCE']!r}; it can be \"machine\" or \"human\"")
    return values


def setting_notes():
    """{NAME: the comment after it at the top of this file}."""
    notes = {}
    try:
        with open(os.path.abspath(__file__), encoding="utf-8") as f:
            for line in f:
                match = re.match(r"([A-Z][A-Z0-9_]*) = .*?\s#\s+(.*)$", line)
                if match and match[1] in DEFAULTS:
                    notes.setdefault(match[1], match[2].strip())
    except OSError:
        pass
    return notes


def print_settings(values, heading):
    notes = setting_notes()
    print(f"# {heading}")
    for name in DEFAULTS:
        text = f"{name} = {pprint.pformat(values[name], width=88, compact=True, sort_dicts=False)}"
        if name in notes and "\n" not in text:
            text = f"{text:<44}  # {notes[name]}"
        print(text)


def parse_set(text):
    """NAME=VALUE as (NAME, value): a Python value, or else the text itself."""
    name, sep, value = text.partition("=")
    if not sep or not name.strip():
        raise argparse.ArgumentTypeError(f"not NAME=VALUE: {text}")
    try:
        value = ast.literal_eval(value.strip())
    except (ValueError, SyntaxError):
        value = value.strip()
    return name.strip(), value


# ---------------------------------------------------------------------------
# Which monitor a copy is on

def monitors():
    """[(name, x, y, width, height)] of the X screen's monitors, counted from the
    left. Asks X for its monitor list, which (unlike xrandr's queries) doesn't
    make the graphics driver probe its outputs again."""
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
    x11.XGetAtomName.restype = ctypes.c_void_p
    x11.XGetAtomName.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XFree.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xrandr.XRRGetMonitors.restype = ctypes.POINTER(MonitorInfo)
    xrandr.XRRGetMonitors.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int,
                                      ctypes.POINTER(ctypes.c_int)]
    xrandr.XRRFreeMonitors.argtypes = [ctypes.POINTER(MonitorInfo)]
    display = x11.XOpenDisplay(None)
    if not display:
        return []
    found = []
    try:
        count = ctypes.c_int()
        info = xrandr.XRRGetMonitors(display, x11.XDefaultRootWindow(display), 1,
                                     ctypes.byref(count))
        if info:
            for k in range(count.value):
                m = info[k]
                name_ptr = x11.XGetAtomName(display, m.name)
                name = ctypes.string_at(name_ptr).decode() if name_ptr else f"monitor-{k}"
                if name_ptr:
                    x11.XFree(name_ptr)
                found.append((name, m.x, m.y, m.width, m.height))
            xrandr.XRRFreeMonitors(info)
    finally:
        x11.XCloseDisplay(display)
    return sorted(found, key=lambda m: (m[1], m[2]))


def which_monitor(box):
    """(number, name) of the monitor the middle of box (x, y, width, height) is
    on, numbers counted from the left; (None, None) if box is None or off-screen."""
    if box:
        x, y, width, height = box
        middle_x, middle_y = x + width // 2, y + height // 2
        for number, (name, mx, my, mw, mh) in enumerate(monitors(), 1):
            if mx <= middle_x < mx + mw and my <= middle_y < my + mh:
                return number, name
    return None, None


# ---------------------------------------------------------------------------
# Sources: folders and git repositories

def repo_url(source):
    """The git URL for a source, or None if it is a folder."""
    if source.startswith(("https://", "http://", "ssh://", "git://", "git@")):
        return source
    if GITHUB_SHORT.match(source) and not os.path.exists(source):
        return f"https://github.com/{source.removesuffix('.git')}"
    return None


def repo_name(url):
    """owner/name for a repository URL, to label its files with."""
    return re.sub(r"^[a-z]+://[^/]+/|^git@[^:]+:", "", url).removesuffix(".git").strip("/")


def cache_dir(url):
    name = re.sub(r"^[a-z]+://", "", url).removeprefix("git@").removesuffix(".git")
    return os.path.join(CACHE, re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_."))


def git(*args, timeout=GIT_TIMEOUT):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="true", SSH_ASKPASS="true")
    return subprocess.run(["git", *args], env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=timeout)


def clone(url, note):
    """Clone url into the cache, if it isn't there yet. Returns its folder or None."""
    folder = cache_dir(url)
    if os.path.isdir(os.path.join(folder, ".git")):
        return folder
    if not shutil.which("git"):
        note(f"can't clone {url}: git isn't installed")
        return None
    note(f"$ git clone --depth 1 {url}")
    os.makedirs(CACHE, exist_ok=True)
    # xscreensaver starts a copy on each monitor, and they may all clone at
    # once: each into a folder of its own, and the first one done wins.
    partial = f"{folder}.partial-{os.getpid()}"
    shutil.rmtree(partial, ignore_errors=True)
    try:
        done = git("clone", "--quiet", "--depth", "1", "--no-tags", url, partial)
    except subprocess.TimeoutExpired:
        done = None
    if done is None or done.returncode != 0:
        shutil.rmtree(partial, ignore_errors=True)
        why = (done.stderr.strip().splitlines() or ["failed"])[-1] if done else "timed out"
        note(f"git clone: {why}")
        return None
    try:
        os.rename(partial, folder)
    except OSError:
        shutil.rmtree(partial, ignore_errors=True)
        if not os.path.isdir(os.path.join(folder, ".git")):
            note(f"can't put the clone in {folder}")
            return None
    stamp(folder)
    note("done")
    return folder


def stamp(folder):
    with open(f"{folder}.fetched", "w", encoding="utf-8"):
        pass


def refresh(folder):
    """Bring a cloned repository up to date with its latest commit, if it is old."""
    try:
        age = time.time() - os.path.getmtime(f"{folder}.fetched")
    except OSError:
        age = math.inf
    if age < REFRESH_DAYS * 86400:
        return
    try:
        if git("-C", folder, "fetch", "--quiet", "--depth", "1", "origin").returncode == 0:
            git("-C", folder, "reset", "--quiet", "--hard", "FETCH_HEAD")
            stamp(folder)
    except subprocess.TimeoutExpired:
        pass


LEXER_CACHE = {}
SPECIAL_NAMES = None


def special_names():
    """(names, prefixes, suffixes) that Pygments tells apart by more than their
    extension (Makefile, Dockerfile.*, *.html.twig). Any other file name's
    lexer depends only on its extension, so it can be looked up once per
    extension: Pygments takes some 20 ms a lookup."""
    global SPECIAL_NAMES
    if SPECIAL_NAMES is None:
        names, prefixes, suffixes = set(), set(), set()
        try:
            from pygments.lexers._mapping import LEXERS
            for entry in LEXERS.values():
                for pattern in entry[3]:
                    if not any(c in pattern for c in "*?["):
                        names.add(pattern)
                    elif not pattern.startswith("*"):
                        prefixes.add(re.split(r"[*?\[]", pattern)[0])
                    elif pattern.count(".") > 1:
                        tail = re.split(r"[*?\[]", pattern)[-1]
                        if tail.count(".") > 1:
                            suffixes.add(tail)
        except (ImportError, AttributeError, IndexError, TypeError):
            names = None  # no cache
        SPECIAL_NAMES = (names, tuple(prefixes), tuple(suffixes))
    return SPECIAL_NAMES


def lexer_class(path):
    """The Pygments lexer for a file name, or None. Scripts without an extension
    count if they start with #!."""
    name = os.path.basename(path)
    if name in SKIP_NAMES or name.endswith(SKIP_SUFFIXES):
        return None
    names, prefixes, suffixes = special_names()
    extension = os.path.splitext(name)[1]
    plain = (names is not None and extension and name not in names
             and not name.startswith(prefixes) and not name.endswith(suffixes))
    key = extension if plain else name
    if key in LEXER_CACHE:
        cls = LEXER_CACHE[key]
    else:
        try:
            cls = find_lexer_class_for_filename(name)
        except ClassNotFound:
            cls = None
        LEXER_CACHE[key] = cls
    if cls is not None:
        return cls
    if "." not in name:
        try:
            with open(path, "rb") as handle:
                if handle.read(2) == b"#!":
                    return guess_lexer
        except OSError:
            pass
    return None


def source_files(folder, top=None):
    """[(path, label)] for every file worth showing under folder. Labels start
    with top, or the folder's name."""
    top = top or os.path.basename(os.path.normpath(folder))
    found = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(names):
            path = os.path.join(root, name)
            try:
                size = os.stat(path).st_size
            except OSError:
                continue
            if 0 < size <= MAX_FILE_BYTES and not os.path.islink(path) and lexer_class(path):
                found.append((path, os.path.join(top, os.path.relpath(path, folder))))
    return found


# ---------------------------------------------------------------------------
# Reading and coloring a file. A file becomes an Item: a list of runs, each a
# piece of text and how to color it: a (color, bold, italic) style once its
# block is highlighted, or "header" for the dim file-name lines.

class Item:
    def __init__(self, runs, label=None, language=None):
        self.runs = runs
        self.label = label         # the file, as its header names it
        self.language = language   # its lexer's name ("Python")


class Colors:
    """Pygments token types to (color, bold, italic), from STYLE. With tint
    (#rrggbb, for MONOCHROME), every color becomes a shade of tint's hue, as
    light as the style's own color was."""

    def __init__(self, name, tint=None):
        try:
            self.style = get_style_by_name(name)
        except ClassNotFound:
            say(f"no Pygments style {name!r}; using monokai")
            self.style = get_style_by_name("monokai")
        self.tint = None
        if tint:
            hue, _, saturation = colorsys.rgb_to_hls(*(v / 255 for v in rgb(tint)))
            self.tint = (hue, max(0.35, saturation))
        self.default = self.shade("#" + (self.style.style_for_token(Token).get("color") or "f8f8f2"))
        self.cache = {}

    def shade(self, color):
        if not self.tint:
            return color
        r, g, b = (v / 255 for v in rgb(color))
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        return hexcolor(v * 255 for v in colorsys.hls_to_rgb(self.tint[0], 0.3 + 0.55 * luma,
                                                             self.tint[1]))

    def __call__(self, ttype):
        key = self.cache.get(ttype)
        if key is None:
            found = self.style.style_for_token(ttype)
            color = self.shade("#" + found["color"]) if found.get("color") else self.default
            key = self.cache[ttype] = (color, bool(found.get("bold")), bool(found.get("italic")))
        return key


def note_item(message, first=False):
    return Item([(("" if first else "\n") + message + "\n", "header")])


def excerpt(lines, rng):
    """(first, end) line numbers to show from a file of these lines."""
    count = len(lines)
    if count <= EXCERPT_LINES[1]:
        return 0, count
    length = rng.randint(*EXCERPT_LINES)
    first = rng.randrange(0, count - length)
    # Start just after a blank line, and stop at one, where nearby.
    for k in range(first, min(first + 40, count - 1)):
        if not lines[k].strip():
            first = k + 1
            break
    end = min(first + length, count)
    for k in range(end, min(end + 40, count)):
        if not lines[k].strip():
            end = k
            break
    return first, end


def header_line(label, where):
    """The line naming a file: as long as HEADER_WIDTH, and within the screen's
    width, the start of a long path cut short to fit."""
    head, tail = "── ", f"  ({where}) "
    width = HEADER_WIDTH
    if columns:
        width = min(width, columns - 1)
        spare = columns - 1 - len(head) - len(tail) - 4  # 4: the shortest rule
        if len(label) > spare:
            label = "…" + label[-max(1, spare - 1):]
    text = head + label + tail
    return text + "─" * max(4, width - len(text))


def read_item(path, label, colors, rng, first):
    """The Item that shows this file, or None if it isn't readable code."""
    cls = lexer_class(path)
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        return None
    if not cls or not data.strip() or len(data) > MAX_FILE_BYTES or b"\0" in data[:8192]:
        return None
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines(keepends=True)
    if max(len(line) for line in lines) > MAX_LINE_CHARS:
        return None
    try:
        options = {"tabsize": TAB_SIZE, "stripnl": False}
        lexer = guess_lexer(text, **options) if cls is guess_lexer else cls(**options)
    except ClassNotFound:
        return None
    start, end = excerpt(lines, rng)
    where = f"lines {start + 1}-{end} of {len(lines)}" if end - start < len(lines) else f"{len(lines)} lines"
    lead = "" if first else "\n"
    runs = []
    if SHOW_HEADERS:
        runs.append((lead + header_line(label, where) + "\n\n", "header"))
    elif lead:
        runs.append((lead + "\n", "header"))  # a blank line between files
    code_start = len(runs)
    line = 0
    try:
        for ttype, value in lexer.get_tokens(text):
            parts = value.split("\n")
            for k, part in enumerate(parts):
                if k:
                    if start <= line < end:
                        add_run(runs, "\n", colors(ttype))
                    line += 1
                if part and start <= line < end:
                    add_run(runs, part, colors(ttype))
            if line >= end:
                break
    except Exception as error:  # a lexer bug shouldn't stop the show
        say(f"{label}: {error}")
        return None
    return Item(runs, label, lexer.name) if len(runs) > code_start else None


def add_run(runs, text, key):
    if runs and runs[-1][1] == key:
        runs[-1] = (runs[-1][0] + text, key)
    else:
        runs.append((text, key))


def producer(sources, out, rng):
    """Feeds Items into out, forever (a background thread)."""
    colors = Colors(STYLE, ACCENT_COLOR if MONOCHROME else None)
    first = True

    def note(message):
        nonlocal first
        out.put(note_item(message, first))
        first = False

    folders = []
    for source in sources:
        url = repo_url(source)
        if url:
            folder = clone(url, note)
            if folder:
                folders.append((folder, repo_name(url)))
                threading.Thread(target=refresh, args=(folder,), daemon=True).start()
        elif os.path.isdir(source):
            folders.append((source, None))
        else:
            note(f"codestream: no folder {source}")
    # One folder is looked through at a time, so the first file comes out as
    # soon as the first folder has been looked through.
    rng.shuffle(folders)
    files, deck = [], []
    while True:
        if folders:
            found = source_files(*folders.pop())
            files += found
            deck += found
            rng.shuffle(deck)
        if not deck:
            deck = files[:]
            rng.shuffle(deck)
            if not deck:
                note("codestream: no source files to show in " + (", ".join(sources) or "(nothing)"))
                time.sleep(60)
                continue
        path, label = deck.pop()
        item = read_item(path, label, colors, rng, first)
        if item:
            first = False
            out.put(item)


# ---------------------------------------------------------------------------
# Pace

class Machine:
    """CADENCE "machine": how many characters come out each frame. The speed
    follows a pretend machine load that drifts, spikes, and sometimes stalls
    output entirely."""

    def __init__(self, rng):
        self.rng = rng
        self.phase = rng.uniform(0, 1000)
        self.budget = 0.0
        self.stall_until = 0.0
        self.spike_until = 0.0
        self.spike_level = 0.0
        self.next_spike = time.monotonic() + rng.expovariate(1 / max(0.1, SPIKE_EVERY))
        self.last_load = 0.0       # for the meter
        self.state = "streaming"

    def load(self, now):
        t = now + self.phase
        load = LOAD_BASE + sum(height * math.sin(2 * math.pi * t / seconds)
                               for height, seconds in LOAD_WAVES)
        if now >= self.next_spike:
            self.spike_until = now + self.rng.uniform(*SPIKE_SECONDS)
            self.spike_level = self.rng.uniform(*SPIKE_LEVEL)
            self.next_spike = self.spike_until + self.rng.expovariate(1 / max(0.1, SPIKE_EVERY))
        if now < self.spike_until:
            load = max(load, self.spike_level)
        return min(1.0, max(0.0, load))

    def drive(self, screen, now, dt):
        """Print this frame's share of the output. Returns how many characters."""
        count, whole_lines = self.step(now, dt)
        if count and whole_lines:
            fit = screen.through_last_newline(count)
            if fit or count < BUFFER_CHARS - 1:
                self.give_back(count - fit)
                count = fit
        if count:
            screen.emit(count)
        return count

    def meter(self, speed):
        """(level for the bars, 0 to 1; the meter's text) at speed characters a second."""
        return self.last_load, f"load {self.last_load:4.2f}  {speed:5.0f} chars/s  {self.state:<13}"

    def step(self, now, dt):
        """(characters to print now, whether they must end at a line break)."""
        load = self.last_load = self.load(now)
        self.state = "line-buffered" if load > LINE_BUFFER_LOAD else "streaming"
        rate = FAST_CPS * (SLOW_CPS / FAST_CPS) ** (load ** SPEED_CURVE)
        rate *= 1 + self.rng.uniform(-JITTER, JITTER)
        self.budget = min(self.budget + rate * dt, BUFFER_CHARS)
        if now < self.stall_until:
            self.state = "stalled"
            return 0, False
        if self.rng.random() < dt * STALLS_PER_SECOND * load * load:
            low, high = STALL_SECONDS
            self.stall_until = now + self.rng.uniform(low, low + (high - low) * load)
            self.state = "stalled"
            return 0, False
        count = int(self.budget)
        self.budget -= count
        return count, load > LINE_BUFFER_LOAD

    def give_back(self, count):
        self.budget += count


def wrong_key(char, rng):
    """A key next to char on a US keyboard, the one a finger slips to, or None."""
    lower = char.lower()
    for row, keys in enumerate(KEYBOARD):
        col = keys.find(lower)
        if col >= 0:
            break
    else:
        return None
    near = [KEYBOARD[r][c] for r in (row - 1, row, row + 1) if 0 <= r < len(KEYBOARD)
            for c in (col - 1, col, col + 1)
            if (r, c) != (row, col) and 0 <= c < len(KEYBOARD[r]) and KEYBOARD[r][c].isalnum()]
    if not near:
        return None
    wrong = rng.choice(near)
    return wrong.upper() if char.isupper() else wrong


class Typist:
    """CADENCE "human": a person typing the code into an editor. Steady keys,
    a pause after each word and line, longer ones between blocks and to think,
    and now and then a wrong key, noticed a letter or two later and backspaced.
    A new file is read before it is typed; its header line just appears."""

    def __init__(self, rng):
        self.rng = rng
        now = time.monotonic()
        self.next_key = now + 0.5
        self.next_think = now + rng.expovariate(1 / max(0.1, THINK_EVERY))
        self.slips = ""            # a typo's keys still to type
        self.fixing = 0            # characters still to backspace
        self.state = "reading"
        self.level = 0.0

    def key_delay(self):
        jitter = min(0.95, TYPING_JITTER)
        return self.rng.uniform(1 - jitter, 1 + jitter) / max(0.1, TYPING_CPS)

    def drive(self, screen, now, dt):
        """Type the keys that are due by now. Returns how many characters came out."""
        typed = 0
        for _ in range(100):  # a long frame types a few keys, never without end
            if now < self.next_key:
                break
            done, wait = self.press(screen, now)
            if wait is None:  # nothing to type yet: the next file is still loading
                self.next_key = now + 0.1
                break
            typed += done
            self.next_key = max(self.next_key, now - 0.1) + wait
        return typed

    def press(self, screen, now):
        """One key (or a header, or an auto-indent) now: (characters out, seconds
        until the next key), or (0, None) if there is nothing to type."""
        if self.slips:
            screen.typo(self.slips[0])
            self.slips = self.slips[1:]
            self.fixing += 1
            self.state = "typing"
            if self.slips:
                return 0, self.key_delay()
            return 0, self.rng.uniform(0.25, 0.8)  # noticing it
        if self.fixing:
            screen.backspace()
            self.fixing -= 1
            self.state = "fixing a typo"
            if not self.fixing:
                return 0, self.key_delay() * 2  # a beat, then on
            return 0, self.rng.uniform(0.7, 1.3) / max(0.1, BACKSPACE_CPS)
        ahead, kind = screen.peek(80)
        if not ahead:
            return 0, None
        if kind == "header":
            count = screen.run_left()
            screen.emit(count)
            self.state = "reading"
            return count, self.rng.uniform(*READ_SECONDS)
        char = ahead[0]
        if char == "\n":
            rest = ahead[1:]
            indent = len(rest) - len(rest.lstrip(" \t")) if AUTO_INDENT else 0
            screen.emit(1 + indent)
            following = rest[indent:]
            if now >= self.next_think:
                self.state = "thinking"
                wait = self.rng.uniform(*THINK_SECONDS)
                self.next_think = now + wait + self.rng.expovariate(1 / max(0.1, THINK_EVERY))
            elif not following or following.startswith("\n"):
                self.state = "thinking"  # a blank line: the next block
                wait = self.rng.uniform(*BLOCK_PAUSE)
            else:
                self.state = "typing"
                wait = self.rng.uniform(*LINE_PAUSE)
            return 1 + indent, wait
        self.state = "typing"
        if char.isalpha() and self.rng.random() < TYPO_RATE:
            wrong = wrong_key(char, self.rng)
            if wrong:
                more = ahead[1:1 + self.rng.randint(*TYPO_AHEAD)]
                more = more[:next((k for k, c in enumerate(more) if not c.isalnum()), len(more))]
                self.slips = wrong + more
                return self.press(screen, now)
        screen.emit(1)
        wait = self.key_delay()
        if char in " ,;:)]}":
            wait += self.rng.uniform(*WORD_PAUSE)
        return 1, wait

    def meter(self, speed):
        """(level for the bars, 0 to 1; the meter's text) at speed characters a second."""
        self.level = min(1.0, speed / max(0.1, TYPING_CPS * 1.2))
        return self.level, f"{speed * 12:4.0f} wpm  {self.state:<13}"


# ---------------------------------------------------------------------------
# Looks: the made-up meters, the title bar, the viewer's border, scan lines

class Effort:
    """EFFORT, the made-up "cognitive effort": it drifts with what the cadence
    is doing (thinking costs more than typing), rises fast, falls slowly, and
    spikes now and then."""

    LEVELS = {"thinking": 0.72, "reading": 0.55, "fixing a typo": 0.66, "typing": 0.4,
              "streaming": 0.36, "line-buffered": 0.62, "stalled": 0.5}

    def __init__(self, rng):
        self.rng = rng
        self.phase = rng.uniform(0, 1000)
        self.level = 0.3
        self.wander = 0.0
        self.spike_until = 0.0
        self.spike_level = 0.0
        self.next_spike = time.monotonic() + rng.expovariate(1 / max(1.0, EFFORT_SPIKE_EVERY))

    def step(self, now, dt, state):
        t = now + self.phase
        self.wander = 0.96 * self.wander + self.rng.uniform(-0.04, 0.04)
        target = (self.LEVELS.get(state, 0.45) + self.wander
                  + 0.12 * math.sin(2 * math.pi * t / 23.0) + 0.06 * math.sin(2 * math.pi * t / 6.1))
        if now >= self.next_spike:
            self.spike_until = now + self.rng.uniform(0.6, 2.5)
            self.spike_level = self.rng.uniform(0.86, 1.0)
            self.next_spike = self.spike_until + self.rng.expovariate(1 / max(1.0, EFFORT_SPIKE_EVERY))
        if now < self.spike_until:
            target = max(target, self.spike_level)
        rate = 4.0 if target > self.level else 0.9
        self.level += (target - self.level) * (1 - math.exp(-rate * dt))
        self.level = min(1.0, max(0.02, self.level + self.rng.uniform(-0.012, 0.012)))
        return self.level

    @staticmethod
    def bar(level, width):
        """level (0 to 1) as a bar width characters long, in eighths, on a
        faint track."""
        full, part = divmod(round(level * width * 8), 8)
        text = "█" * full + ("▏▎▍▌▋▊▉"[part - 1] if part and full < width else "")
        return text.ljust(width, "░")


class Activity:
    """ACTIVITY: what the developer (or the machine) is doing, from
    ACTIVITIES. A new phrase when what the cadence does changes (held at least
    two seconds, so it doesn't flicker), and a fresh one every
    ACTIVITY_SECONDS."""

    SPINNER = "▖▘▝▗"

    def __init__(self, rng):
        self.rng = rng
        self.state = None
        self.template = None
        self.phrase = ""
        self.until = self.held = 0.0

    def step(self, now, state, label, language):
        phrases = ACTIVITIES.get(state) or []
        if phrases and ((state != self.state and now >= self.held) or now >= self.until):
            usable = [p for p in phrases if p != self.template
                      and (label or "{file}" not in p) and (language or "{lang}" not in p)]
            self.template = self.rng.choice(usable or phrases)
            self.phrase = (self.template.replace("{file}", os.path.basename(label or "the code"))
                           .replace("{lang}", language or "code"))
            self.state = state
            self.until = now + self.rng.uniform(*ACTIVITY_SECONDS)
            self.held = now + 2.0
        return f"{self.SPINNER[int(now * 6) % 4]} {self.phrase}…" if self.phrase else ""


def find_file(path):
    """path, if it is a file: as given (with ~), or relative to the settings
    file's folder or the Desktop-Aura repo. None if it is nowhere."""
    path = os.path.expanduser(str(path))
    places = [""] if os.path.isabs(path) else [settings_dir, REPO]
    for folder in places:
        if folder is not None:
            candidate = os.path.join(folder, path)
            if os.path.isfile(candidate):
                return candidate
    return None


def load_logo(setting, size, tint, background):
    """TITLE_LOGO as a Tk image at most size pixels high, laid on background,
    in shades of tint (#rrggbb) if tint is given. None if it can't be read."""
    path = find_file(setting)
    if not path:
        say(f"TITLE_LOGO: no picture at {setting}")
        return None
    try:
        from PIL import Image, ImageOps
    except ImportError:  # Tk alone: its own size, shrunk by a whole factor, not tinted
        try:
            image = tk.PhotoImage(file=path)
        except tk.TclError as error:
            say(f"TITLE_LOGO: {error}")
            return None
        return image.subsample(max(1, math.ceil(image.height() / max(1, size))))
    try:
        image = Image.open(path).convert("RGBA")
    except (OSError, ValueError) as error:
        say(f"TITLE_LOGO: can't read {path}: {error}")
        return None
    image.thumbnail((size * 6, size), Image.LANCZOS)
    alpha = image.getchannel("A")
    if tint:
        luma = image.convert("L")
        try:
            luma = ImageOps.autocontrast(luma, cutoff=1, mask=alpha)
        except TypeError:  # Pillow before 8.3
            luma = ImageOps.autocontrast(luma, cutoff=1)
        low, high = rgb(background), rgb(tint)
        face = Image.merge("RGB", [luma.point([round(low[c] + (high[c] - low[c]) * (0.22 + 0.78 * v / 255))
                                               for v in range(256)]) for c in range(3)])
    else:
        face = image.convert("RGB")
    picture = Image.composite(face, Image.new("RGB", image.size, background), alpha)
    data = io.BytesIO()
    picture.save(data, "PNG")
    return tk.PhotoImage(data=base64.b64encode(data.getvalue()))


def fill_in(text):
    """TITLE with {host}, {user}, {monitor} and {output} filled in."""
    number, output = monitor_info
    for name, value in (("host", socket.gethostname()), ("user", user_name()),
                        ("monitor", str(number or "?")), ("output", output or "?")):
        text = text.replace("{" + name + "}", value)
    return text


def user_name():
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return "?"


class Status:
    """The load meter and the made-up meters. With TITLE_BAR they sit in a bar
    across the top of the box, with the logo, TITLE and TITLE_FIELDS; without
    it, in a strip along the top, as the load meter alone always has."""

    # TITLE_FIELDS that don't fit are left out in this order, then TITLE is cut short.
    DROP_FIRST = ("date", "output", "monitor", "user", "host", "time")

    def __init__(self, box, font, cadence, rng, width):
        self.cadence = cadence
        self.effort = Effort(rng) if EFFORT else None
        self.activity = Activity(rng) if ACTIVITY else None
        self.last = time.monotonic()
        self.label = self.language = None
        self.clock = []            # [(Label, strftime format)]
        self.shown = {}            # what each Label shows now, so unchanged ones aren't redrawn
        self.load = self.doing = self.bar = self.percent = None
        self.hot = False
        self.logo = None           # Tk drops an image nobody holds on to
        if TITLE_BAR:
            self.title_bar(box, font, width)
        else:
            self.strip(box, font)

    def label_in(self, parent, text="", fg=None, font=None, side="left", anchor="center", **pack):
        label = tk.Label(parent, text=text, fg=fg, bg=parent["bg"], font=font, bd=0,
                         padx=0, pady=0, anchor=anchor)
        label.pack(side=side, **pack)
        return label

    def strip(self, box, font):
        strip = tk.Frame(box, bg=BACKGROUND, bd=0, highlightthickness=0)
        strip.pack(side="top", fill="x", pady=(PADDING[1], 0))
        # The right side is packed first, so a long activity is the one cut short.
        if SHOW_LOAD:
            self.load = self.label_in(strip, fg=HEADER_COLOR, font=font, side="right",
                                      padx=(0, PADDING[0]))
        if self.effort:
            self.effort_widgets(strip, font, EFFORT_LABEL, HEADER_COLOR, gap=" " * 3)
        if self.activity:
            self.doing = self.label_in(strip, fg=HEADER_COLOR, font=font, anchor="w",
                                       fill="x", expand=True, padx=(PADDING[0], 0))

    def title_bar(self, box, font, width):
        bg = TITLE_BAR_BACKGROUND
        tint = ACCENT_COLOR if TITLE_TINT in (None, "theme") else TITLE_TINT
        dim = mix(bg, tint, 0.5)
        bold = tkfont.Font(font=font)
        bold.configure(weight="bold")
        bar = tk.Frame(box, bg=bg, bd=0, highlightthickness=0)
        bar.pack(side="top", fill="x")
        tk.Frame(box, bg=mix(BACKGROUND, ACCENT_COLOR, 0.35), height=1, bd=0,
                 highlightthickness=0).pack(side="top", fill="x")
        two_rows = bool(self.effort or self.activity)
        line = font.metrics("linespace")
        pad = max(3, line // 3)
        room = width - 2 * PADDING[0]
        if TITLE_LOGO:
            size = line * (2 if two_rows else 1) + (pad // 2 if two_rows else 0)
            self.logo = load_logo(TITLE_LOGO, size, None if TITLE_TINT is None else tint, bg)
            if self.logo:
                tk.Label(bar, image=self.logo, bg=bg, bd=0, padx=0, pady=0).pack(
                    side="left", padx=(PADDING[0], 0), pady=pad)
                room -= self.logo.width() + PADDING[0]
        rows = tk.Frame(bar, bg=bg, bd=0, highlightthickness=0)
        rows.pack(side="left", fill="both", expand=True, padx=PADDING[0], pady=pad)
        top = tk.Frame(rows, bg=bg, bd=0, highlightthickness=0)
        top.pack(side="top", fill="x")
        if SHOW_LOAD:
            self.load = self.label_in(top, fg=ACCENT_COLOR, font=font, side="right")
            room -= font.measure(" " * (METER_SAMPLES + 6) + self.cadence.meter(99.0)[1])
        # The first row: TITLE, then the fields, as many as fit.
        number, output = monitor_info
        known_fields = {"host": ("HOST", socket.gethostname()), "user": ("USER", user_name()),
                        "monitor": ("MON", str(number or "?")), "output": ("OUT", output or "?"),
                        "date": ("", None), "time": ("", None)}
        fields = []
        for field in TITLE_FIELDS:
            if field in known_fields:
                fields.append(field)
            else:
                say(f"TITLE_FIELDS: no field {field!r}; there are: {', '.join(known_fields)}")

        def text(field):
            name, value = known_fields[field]
            form = DATE_FORMAT if field == "date" else TIME_FORMAT
            return name, value if value is not None else time.strftime(form), value is None

        def wide(field):
            name, value, _ = text(field)
            return font.measure("  ┊  " + (name + " " if name else "") + value)

        while fields and sum(map(wide, fields)) > room - bold.measure(fill_in(str(TITLE))):
            fields.remove(next(f for f in self.DROP_FIRST + tuple(fields) if f in fields))
        title = fill_in(str(TITLE))
        if bold.measure(title) > room:
            while len(title) > 1 and bold.measure(title + "…") > room:
                title = title[:-1]
            title += "…"
        self.label_in(top, title, tint, bold)
        for field in fields:
            name, value, ticking = text(field)
            self.label_in(top, "  ┊  ", dim, font)
            if name:
                self.label_in(top, name + " ", dim, font)
            label = self.label_in(top, value, tint, font)
            if ticking:
                self.clock.append((label, DATE_FORMAT if field == "date" else TIME_FORMAT))
        if two_rows:
            bottom = tk.Frame(rows, bg=bg, bd=0, highlightthickness=0)
            bottom.pack(side="top", fill="x")
            if self.effort:
                self.effort_widgets(bottom, font, EFFORT_LABEL.upper(), dim, gap="")
            if self.activity:
                self.doing = self.label_in(bottom, fg=RAW_COLOR, font=font, anchor="w",
                                           fill="x", expand=True)
        self.tick_clock()

    def effort_widgets(self, parent, font, name, dim, gap):
        """The effort bar, packed from the right: its name, ▕bar▏, percent."""
        self.percent = self.label_in(parent, fg=ACCENT_COLOR, font=font, side="right")
        self.bar = self.label_in(parent, fg=ACCENT_COLOR, font=font, side="right")
        self.label_in(parent, f"{gap}{name} ", dim, font, side="right")

    def set(self, label, text):
        if label is not None and self.shown.get(label) != text:
            label.configure(text=text)
            self.shown[label] = text

    def show_load(self, text):
        self.set(self.load, text)

    def tick_clock(self):
        for label, form in self.clock:
            self.set(label, time.strftime(form))

    def animate(self, now, item):
        """Called every frame; moves the meters on ten times a second."""
        dt = now - self.last
        if dt < 0.1:
            return
        self.last = now
        if item is not None and item.label:
            self.label, self.language = item.label, item.language
        state = self.cadence.state
        if self.effort:
            level = self.effort.step(now, min(dt, 0.5), state)
            self.set(self.bar, Effort.bar(level, max(4, EFFORT_WIDTH)))
            self.set(self.percent, f" {round(level * 100):3d}%")
            hot = level > 0.85
            if hot != self.hot:
                self.hot = hot
                for label in (self.bar, self.percent):
                    label.configure(fg=EFFORT_HOT_COLOR if hot else ACCENT_COLOR)
        if self.activity:
            self.set(self.doing, self.activity.step(now, state, self.label, self.language))
        self.tick_clock()


class Border:
    """FRAME's border: a canvas under the box, with a faint grid of dots,
    rulers along the box, its outline, corner marks, and the monitor named in
    a corner."""

    GRID = 24  # pixels between dots, and between the rulers' ticks

    def __init__(self, root, width, height, box):
        self.canvas = canvas = tk.Canvas(root, bg=BORDER_BACKGROUND, bd=0, highlightthickness=0,
                                         width=width, height=height)
        canvas.place(x=0, y=0, width=width, height=height)
        bx, by, bw, bh = box
        room = min(bx, by, width - bx - bw, height - by - bh)
        if room < 8:
            return  # too thin a border to draw in
        faint = mix(BORDER_BACKGROUND, ACCENT_COLOR, 0.14)
        dim = mix(BORDER_BACKGROUND, ACCENT_COLOR, 0.4)
        gap = min(5, room // 4)
        x0, y0, x1, y1 = bx - gap, by - gap, bx + bw + gap - 1, by + bh + gap - 1
        step = self.GRID
        if BORDER_GRID:
            for x in range(step // 2, width, step):
                for y in range(step // 2, height, step):
                    if not (x0 - 12 <= x <= x1 + 12 and y0 - 12 <= y <= y1 + 12):
                        canvas.create_line(x, y, x + 1, y, fill=faint)
            ticks = max(2, min(8, room // 3))
            for k, x in enumerate(range(bx, bx + bw, step)):
                length = ticks if k % 5 == 0 else ticks // 2
                canvas.create_line(x, y0 - 3, x, y0 - 3 - length, fill=dim)
                canvas.create_line(x, y1 + 3, x, y1 + 3 + length, fill=dim)
            for k, y in enumerate(range(by, by + bh, step)):
                length = ticks if k % 5 == 0 else ticks // 2
                canvas.create_line(x0 - 3, y, x0 - 3 - length, y, fill=dim)
                canvas.create_line(x1 + 3, y, x1 + 3 + length, y, fill=dim)
        canvas.create_rectangle(x0, y0, x1, y1, outline=dim)
        arm = max(10, min(32, room))
        for cx, cy, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            canvas.create_line(cx, cy + dy * arm, cx, cy, cx + dx * arm, cy,
                               fill=ACCENT_COLOR, width=2, capstyle="projecting")
        if BORDER_LABELS:
            size = max(8, min(round(height / 90), room - gap - 12))
            small = tkfont.Font(root=root, family=FONT_FAMILY, size=-size)
            if small.metrics("linespace") + gap + 10 <= room:
                number, output = monitor_info
                where = " · ".join(part for part in (number and f"MONITOR {number}", output) if part)
                canvas.create_text(x0 + arm + 8, y0 - 6, anchor="sw", font=small, fill=dim,
                                   text=f"// {where or 'CODESTREAM'}")
                canvas.create_text(x1 - arm - 8, y1 + 6, anchor="ne", font=small, fill=dim,
                                   text=f"{width}×{height}  ·  {CADENCE.upper()}")


class Scanlines:
    """SCANLINES: a dark line every SCANLINE_GAP pixels, over the box (as thin
    windows laid on it: Tk draws nothing see-through) and/or the border (as
    lines on its canvas). With BURST, a band that now and then rolls down the
    screen turns them light, washing the picture out."""

    LEVELS = 6  # shades between SCANLINE_COLOR and BURST_COLOR

    def __init__(self, root, border, box, width, height, rng):
        self.rng = rng
        self.border = border
        self.height = height
        bx, by, bw, bh = box
        over_box = SCANLINES in ("box", "both")
        over_border = SCANLINES in ("border", "both") and border is not None
        if SCANLINES not in ("box", "border", "both"):
            say(f"SCANLINES is {SCANLINES!r}; it can be \"box\", \"border\", \"both\" or None")
        self.shades = [mix(SCANLINE_COLOR, BURST_COLOR, k / self.LEVELS)
                       for k in range(self.LEVELS + 1)]
        self.ys, self.lines = [], []  # each line's y, and what draws it
        gap = max(2, int(SCANLINE_GAP))
        for y in range(gap - 1, height, gap):
            parts = []
            if over_border:
                parts.append(border.canvas.create_line(0, y, width, y, fill=SCANLINE_COLOR))
            if over_box and by <= y < by + bh:
                line = tk.Frame(root, bg=SCANLINE_COLOR, bd=0, highlightthickness=0)
                line.place(x=bx, y=y, width=bw, height=1)
                parts.append(line)
            if parts:
                self.ys.append(y)
                self.lines.append(parts)
        self.level = {}               # the lines the band lights now: index -> shade
        self.band = None
        self.next_band = time.monotonic() + rng.uniform(*BURST_EVERY)

    def shade(self, k, level):
        color = self.shades[level]
        for part in self.lines[k]:
            if isinstance(part, int):
                self.border.canvas.itemconfigure(part, fill=color)
            else:
                part.configure(bg=color)

    def roll(self, now):
        """BURST: move the band on, if one is rolling."""
        if not BURST or not self.lines:
            return
        if self.band is None:
            if now < self.next_band:
                return
            self.band = (now, self.rng.uniform(*BURST_SECONDS),
                         max(6, self.rng.uniform(*BURST_HEIGHT) * self.height),
                         self.rng.uniform(0.6, 1.0))
        start, seconds, size, strength = self.band
        progress = (now - start) / seconds
        want = {}
        if progress < 1:
            middle, half = -size / 2 + (self.height + size) * progress, size / 2
            flicker = strength * self.rng.uniform(0.85, 1.0)
            low = bisect.bisect_left(self.ys, middle - half)
            high = bisect.bisect_right(self.ys, middle + half)
            for k in range(low, high):
                d = abs(self.ys[k] - middle) / half
                level = round((1 - d * d) ** 1.5 * flicker * self.LEVELS + self.rng.uniform(-0.7, 0.7))
                if level > 0:
                    want[k] = min(self.LEVELS, level)
        else:
            self.band = None
            self.next_band = now + self.rng.uniform(*BURST_EVERY)
        for k in set(self.level) | set(want):
            level = want.get(k, 0)
            if self.level.get(k, 0) != level:
                self.shade(k, level)
        self.level = want


# ---------------------------------------------------------------------------
# The screen

class Screen:
    def __init__(self, root, items, rng, width, height):
        self.root = root
        self.items = items
        self.cadence = (Typist if CADENCE == "human" else Machine)(rng)
        size = max(8, round(height / max(1, LINES_ON_SCREEN) / LINE_SPACING))
        font = tkfont.Font(root=root, family=FONT_FAMILY, size=-size)
        self.fonts = {(False, False): font}
        for bold, italic in ((True, False), (False, True), (True, True)):
            self.fonts[bold, italic] = tkfont.Font(
                root=root, family=FONT_FAMILY, size=-size,
                weight="bold" if bold else "normal", slant="italic" if italic else "roman")
        # The box the code is in: the whole screen, or with FRAME a part of it,
        # in a border. The font keeps the size LINES_ON_SCREEN gives the screen.
        self.border = None
        box = (0, 0, width, height)
        if FRAME:
            box_width = min(width, max(160, round(width * BOX_SIZE[0] / 100)))
            box_height = min(height, max(120, round(height * BOX_SIZE[1] / 100)))
            box = ((width - box_width) // 2, (height - box_height) // 2, box_width, box_height)
            self.border = Border(root, width, height, box)
        self.box = tk.Frame(root, bg=BACKGROUND, bd=0, highlightthickness=0)
        self.box.place(x=box[0], y=box[1], width=box[2], height=box[3])
        self.max_lines = KEEP_SCREENS * max(10, box[3] // max(1, font.metrics("linespace")))
        self.columns = max(20, (box[2] - 2 * PADDING[0]) // max(1, font.measure("0")))
        self.text = tk.Text(
            self.box, bg=BACKGROUND, fg=RAW_COLOR, font=font, wrap="char", bd=0,
            highlightthickness=0, padx=PADDING[0], pady=PADDING[1], cursor="none",
            takefocus=0, blockcursor=True, insertofftime=0,
            insertbackground=BACKGROUND if CURSOR == "none" else RAW_COLOR,
            insertunfocussed="none" if CURSOR == "none" else "solid",
            exportselection=False, undo=False)
        # Without the Text class's bindings nothing can be typed or selected in it.
        self.text.bindtags((str(self.text), str(root), "all"))
        self.text.tag_configure("raw", foreground=RAW_COLOR, font=font)
        self.text.tag_configure("header", foreground=HEADER_COLOR, font=font)
        self.text.mark_set("block", "1.0")
        self.text.mark_gravity("block", "left")
        self.tags = {}
        self.item = None
        self.run = self.offset = 0
        self.prev_char = "\n"
        self.block_lines = 0
        self.sweeps = []
        self.sweep_count = 0
        self.typos = 0             # typo characters at the end, not from the file
        self.last = time.monotonic()
        self.last_typed = self.last
        self.cursor_on = True
        self.status = None
        if TITLE_BAR or SHOW_LOAD or EFFORT or ACTIVITY:
            meter_size = max(8, round(height / max(1, METER_LINES) / LINE_SPACING))
            meter_font = font if meter_size >= size else tkfont.Font(
                root=root, family=FONT_FAMILY, size=-meter_size)
            # A bar or strip of its own along the top, so the code never runs under it.
            self.status = Status(self.box, meter_font, self.cadence, rng, box[2])
        self.text.pack(fill="both", expand=True)
        # Last, so they lie on top of everything else.
        self.scanlines = Scanlines(root, self.border, box, width, height, rng) if SCANLINES else None
        self.history = collections.deque([0.0] * METER_SAMPLES, maxlen=METER_SAMPLES)
        self.emitted = 0
        self.sampled = self.last
        if CURSOR == "blink":
            root.after(530, self.blink)

    def tag(self, key):
        if key == "header":
            return ("header",)
        name = self.tags.get(key)
        if name is None:
            color, bold, italic = key
            name = self.tags[key] = f"s{len(self.tags)}"
            self.text.tag_configure(name, foreground=color, font=self.fonts[bold, italic])
            self.text.tag_raise("raw")  # unhighlighted text stays plain until its sweep
        return ("raw", name)

    def tick(self):
        now = time.monotonic()
        dt, self.last = min(now - self.last, 0.25), now
        self.emitted += self.cadence.drive(self, now, dt)
        self.sweep()
        if self.status is not None:
            if SHOW_LOAD and now - self.sampled >= METER_SECONDS:
                self.show_meter(now)
            self.status.animate(now, self.item)
        if self.scanlines is not None:
            self.scanlines.roll(now)
        self.root.after(FRAME_MS, self.tick)

    def show_meter(self, now):
        speed = self.emitted / (now - self.sampled)
        self.emitted, self.sampled = 0, now
        level, text = self.cadence.meter(speed)
        self.history.append(min(1.0, max(0.0, level)))
        bars = "".join(" ▁▂▃▄▅▆▇█"[round(level * 8)] for level in self.history)
        self.status.show_load(f"{bars}  {text}")

    def blink(self):
        """CURSOR "blink": on and off like an editor's, but steady while typing."""
        if time.monotonic() - self.last_typed < 0.53:
            self.cursor_on = True
        else:
            self.cursor_on = not self.cursor_on
        self.text.configure(insertbackground=RAW_COLOR if self.cursor_on else BACKGROUND)
        self.root.after(530, self.blink)

    def peek(self, count):
        """(the next count characters, the kind of run the first is in: "header"
        or a style) without taking them. ("", None) while there is nothing yet."""
        if not self.next_item():
            return "", None
        parts, seen = [], 0
        for k in range(self.run, len(self.item.runs)):
            text = self.item.runs[k][0]
            piece = text[self.offset if k == self.run else 0:][:count - seen]
            parts.append(piece)
            seen += len(piece)
            if seen >= count:
                break
        return "".join(parts), self.item.runs[self.run][1]

    def run_left(self):
        """Characters left in the current run."""
        return len(self.item.runs[self.run][0]) - self.offset if self.next_item() else 0

    def typo(self, text):
        """Type text that isn't in the file: a slip, to be backspaced."""
        self.text.insert("end-1c", text, ("raw",))
        self.typos += len(text)
        self.last_typed = time.monotonic()
        self.text.mark_set("insert", "end-1c")
        self.text.see("end-1c")

    def backspace(self):
        if self.typos:
            self.text.delete("end-2c")
            self.typos -= 1
            self.last_typed = time.monotonic()
            self.text.mark_set("insert", "end-1c")

    def next_item(self):
        if self.item is None:
            try:
                self.item = self.items.get_nowait()
            except queue.Empty:
                return False
            self.run = self.offset = 0
        return True

    def through_last_newline(self, count):
        """How many of the next count characters run through the last line
        break among them (0 if there is none)."""
        if not self.next_item():
            return 0
        seen, fit = 0, 0
        for k, (text, _) in enumerate(self.item.runs[self.run:]):
            start = self.offset if k == 0 else 0
            piece = text[start:start + count - seen]
            k = piece.rfind("\n")
            if k >= 0:
                fit = seen + k + 1
            seen += len(piece)
            if seen >= count:
                break
        return fit

    def emit(self, count):
        parts = []
        while count > 0 and self.next_item():
            text, key = self.item.runs[self.run]
            piece = text[self.offset:self.offset + count]
            cut = self.block_end(piece) if key != "header" else None
            if cut is not None:
                piece = piece[:cut]
            parts += [piece, self.tag(key)]
            count -= len(piece)
            self.offset += len(piece)
            self.prev_char = piece[-1]
            self.block_lines += piece.count("\n")
            boundary = cut is not None
            if self.offset >= len(text):
                # A file's header line, and the file's end, end a block too.
                self.run, self.offset = self.run + 1, 0
                boundary = boundary or key == "header"
                if self.run >= len(self.item.runs):
                    self.item = None
                    boundary = True
            if boundary:
                self.insert(parts)
                parts = []
                self.finish_block()
        if parts:
            self.insert(parts)

    def block_end(self, piece):
        """Where in piece the current block ends (after its line break), or None."""
        prev, lines = self.prev_char, self.block_lines
        for k, char in enumerate(piece):
            if char == "\n":
                if prev == "\n" or lines + 1 >= BLOCK_MAX_LINES:
                    return k + 1
                lines += 1
            prev = char
        return None

    def insert(self, parts):
        self.text.insert("end-1c", *parts)
        self.last_typed = time.monotonic()
        self.text.mark_set("insert", "end-1c")
        lines = int(self.text.index("end-1c").split(".")[0])
        if lines > self.max_lines:
            self.text.delete("1.0", f"{lines - self.max_lines + 1}.0")
        self.text.see("end-1c")

    def finish_block(self):
        """Highlight the block that just ended, in a sweep from its top."""
        if HIGHLIGHT and self.text.compare("block", "<", "end-1c"):
            self.sweep_count += 1
            top, bottom = f"sweep{self.sweep_count}", f"sweep{self.sweep_count}end"
            self.text.mark_set(top, "block")
            self.text.mark_set(bottom, "end-1c")
            self.text.mark_gravity(top, "left")
            self.text.mark_gravity(bottom, "left")
            self.sweeps.append((top, bottom))
        self.text.mark_set("block", "end-1c")
        self.block_lines = 0

    def sweep(self):
        for top, bottom in list(self.sweeps):
            below = f"{top} + {SWEEP_LINES} lines linestart"
            if self.text.compare(below, ">=", bottom):
                self.text.tag_remove("raw", top, bottom)
                self.text.mark_unset(top, bottom)
                self.sweeps.remove((top, bottom))
            else:
                self.text.tag_remove("raw", top, below)
                self.text.mark_set(top, below)


# ---------------------------------------------------------------------------

def parse_geometry(text):
    """WxH+X+Y as (width, height, x, y)."""
    match = re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)", text or "")
    if not match:
        raise argparse.ArgumentTypeError(f"not WxH+X+Y: {text}")
    return tuple(int(part) for part in match.groups())


def window_box(window_id):
    """(x, y, width, height) of an X window on the screen, from xwininfo, or None."""
    try:
        out = subprocess.run(["xwininfo", "-id", str(window_id)], capture_output=True,
                             text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = [re.search(rf"^\s*{label}:\s+(-?\d+)", out, re.M)
             for label in ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height")]
    return tuple(int(match[1]) for match in found) if all(found) else None


def take_input(root, tries=30):
    """Grab the keyboard and mouse, so the input that ends the screensaver
    goes nowhere else. Another program may hold them for a moment."""
    try:
        root.grab_set_global()
        root.focus_force()
    except tk.TclError:
        if tries:
            root.after(100, take_input, root, tries - 1)
        else:
            say("couldn't take the keyboard and mouse; another program holds them")


def check_colors(root):
    """Every color setting as #rrggbb (Tk takes names too, like "navy"). Stops
    with a message at one that isn't a color."""
    names = [name for name in DEFAULTS if name.endswith(("_COLOR", "BACKGROUND"))]
    if TITLE_TINT not in (None, "theme"):
        names.append("TITLE_TINT")
    for name in names:
        value = globals()[name]
        try:
            r, g, b = root.winfo_rgb(value)
        except (tk.TclError, TypeError):
            sys.exit(f"codestream: {name} = {value!r} isn't a color")
        globals()[name] = "#%02x%02x%02x" % (r >> 8, g >> 8, b >> 8)


def main():
    global quiet, columns, monitor_info, settings_dir
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="A screensaver that types out source code from folders or git repositories.",
        epilog="Every setting (--print-settings lists them, with what they do) comes from, "
               "the last winning: its default, the preset, the settings file, the file's "
               "SCREENS entry for this monitor, then --set.")
    parser.add_argument("sources", nargs="*", metavar="SOURCE",
                        help="a folder, a git repository URL, or GitHub owner/name "
                             "(default: SOURCES from the settings, else the Desktop-Aura repo)")
    parser.add_argument("--geometry", type=parse_geometry, metavar="WxH+X+Y",
                        help="full-screen at this spot (one monitor) instead of in a window")
    parser.add_argument("--grab", action="store_true",
                        help="with --geometry: take the keyboard and mouse while it runs")
    parser.add_argument("--window-id", metavar="ID",
                        help="draw inside this X window (hex or decimal), as an xscreensaver "
                             "hack does (default: $XSCREENSAVER_WINDOW, if set)")
    parser.add_argument("--list", action="store_true", help="print the files it would show")
    parser.add_argument("--settings", metavar="FILE",
                        help="read the settings from FILE (default: codestream.settings.py "
                             "next to this file)")
    parser.add_argument("--preset", metavar="NAME",
                        help="start from this preset: machine, human, random, or one the "
                             "settings file adds (default: PRESET)")
    parser.add_argument("--randomize", action="store_true",
                        help="vary the preset's pace and looks at random (RANDOM_RANGES)")
    parser.add_argument("--set", type=parse_set, action="append", default=[],
                        metavar="NAME=VALUE",
                        help="change a setting, e.g. --set STYLE=dracula --set TYPING_CPS=9 "
                             "(VALUE is read as Python, else as text); repeat as needed")
    parser.add_argument("--screen", metavar="N",
                        help="use the SCREENS entry of monitor N (counted from the left) or of "
                             "an output name (default: the monitor it is drawn on)")
    parser.add_argument("--print-settings", action="store_true",
                        help="print every setting as this copy would use it, and exit")
    # xscreensaver's own hacks are run with -root; take it, and ignore it.
    args = parser.parse_args([arg for arg in sys.argv[1:] if arg != "-root"])
    window_id = args.window_id
    if window_id is None and not args.geometry:
        window_id = os.environ.get("XSCREENSAVER_WINDOW")
    quiet = bool(window_id) and not args.print_settings

    # Settings: the file's, for the monitor this copy is on.
    if args.settings:
        settings_path = args.settings
    else:
        settings_path = os.path.splitext(os.path.abspath(__file__))[0] + ".settings.py"
    file_values = read_settings_file(settings_path, bool(args.settings))
    settings_dir = os.path.dirname(os.path.abspath(settings_path))
    box = None
    if window_id:
        try:
            window_id = hex(int(window_id, 0))
        except ValueError:
            sys.exit(f"codestream: not a window id: {window_id}")
        box = window_box(int(window_id, 16))
    elif args.geometry:
        width, height, x, y = args.geometry
        box = (x, y, width, height)
    if args.screen:
        number = int(args.screen) if args.screen.isdigit() else None
        names = [m[0] for m in monitors()]
        if number is None:
            monitor = (names.index(args.screen) + 1 if args.screen in names else None, args.screen)
        else:
            monitor = (number, names[number - 1] if 0 < number <= len(names) else None)
    else:
        monitor = which_monitor(box)
    monitor_info = monitor
    values = resolve(file_values, monitor, args.preset, args.randomize, dict(args.set))
    globals().update(values)
    where = ("monitor " + " ".join(str(key) for key in monitor if key is not None)
             if any(key is not None for key in monitor) else "no monitor")
    summary = (f"preset {PRESET}{', randomized' if RANDOMIZE else ''}"
               f"{f', theme {THEME}' if THEME else ''}, {where}")
    if args.print_settings:
        print_settings(values, f"codestream settings: {summary}; file: "
                               f"{settings_path if file_values is not None else '(none)'}")
        return
    sources = [os.path.expanduser(source) for source in args.sources or SOURCES or [REPO]]

    if args.list:
        for source in sources:
            url = repo_url(source)
            folder = clone(url, say) if url else source
            if folder and os.path.isdir(folder):
                for path, label in source_files(folder, url and repo_name(url)):
                    print(f"{label}  [{lexer_class(path).__name__}]")
            else:
                say(f"no folder {source}")
        return

    if file_values is not None:
        say(f"settings: {settings_path}")
    say(summary)
    rng = random.Random()
    embed = {"use": window_id} if window_id else {}
    try:
        root = tk.Tk(className="codestream", **embed)
    except tk.TclError as error:
        sys.exit(f"codestream: can't open the display: {error}")
    check_colors(root)
    root.configure(bg=BORDER_BACKGROUND if FRAME else BACKGROUND)
    started = time.monotonic()

    def done(_event=None):
        # Ignore anything in the first moments: a mouse still settling.
        if time.monotonic() - started > 0.4:
            root.destroy()

    if embed:
        # An embedded Tk window keeps the size its contents ask for, so ask for
        # the whole of the window it is in. xscreensaver ends it with SIGTERM.
        width, height = box[2:] if box else (root.winfo_screenwidth(), root.winfo_screenheight())
        root.configure(width=width, height=height)
        root.pack_propagate(False)
    elif args.geometry:
        width, height, x, y = args.geometry
        root.overrideredirect(True)
        root.geometry(f"{width}x{height}{x:+d}{y:+d}")
        for event in ("<KeyPress>", "<ButtonPress>", "<Motion>"):
            root.bind_all(event, done)

        def keep_on_top():
            root.lift()
            root.after(3000, keep_on_top)
        root.after(3000, keep_on_top)
        if args.grab:
            root.after(150, take_input, root)
    else:
        root.title("codestream")
        root.geometry(WINDOW_SIZE)
        width, height = (int(n) for n in WINDOW_SIZE.split("x"))
        for event in ("<Escape>", "q"):
            root.bind_all(event, lambda _event: root.destroy())
    # Ctrl+C and kill end it at once; the display server clears its window.
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    items = queue.Queue(maxsize=2)
    screen = Screen(root, items, rng, width, height)
    columns = screen.columns
    threading.Thread(target=producer, args=(sources, items, random.Random()), daemon=True).start()
    root.after(FRAME_MS, screen.tick)
    root.mainloop()


if __name__ == "__main__":
    main()

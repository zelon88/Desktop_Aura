#!/usr/bin/env python3
"""
codestream.py: a screensaver that types out source code.

Code pours onto a black screen the way a busy machine prints console output.
It comes out fast and smooth while the machine's (pretend) load is low. When
the load rises it slows down, stalls, and lets the held-back output out in
bursts of whole lines. Each block of code arrives in plain gray and is
syntax-highlighted in a quick sweep as soon as it is complete: at a blank line,
or after BLOCK_MAX_LINES lines.

A small meter in the top right corner shows the pretend load and the speed.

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
  codestream.py --settings FILE ...              settings from FILE

Settings: a codestream.settings.py next to this file (or --settings FILE) can
set any of the UPPER_CASE names below, SOURCES and the colors for a start.
With no SOURCE anywhere it shows the Desktop-Aura repo it came from.
"""

import argparse
import collections
import math
import os
import queue
import random
import re
import shutil
import signal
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

# Looks
STYLE = "monokai"          # the Pygments color style for finished blocks
BACKGROUND = "#000000"
RAW_COLOR = "#8b9a91"      # code that hasn't been highlighted yet
HEADER_COLOR = "#4e5c55"   # the line naming each file, and clone messages
FONT_FAMILY = "DejaVu Sans Mono"
LINES_ON_SCREEN = 62       # sets the font size from the screen's height
WINDOW_SIZE = "1280x800"   # without --geometry
SHOW_LOAD = True           # the load meter in the top right corner
METER_SAMPLES = 24         # its history, in samples
METER_SECONDS = 1.0        # between samples

# Pace. The pretend load runs from 0 (idle) to 1 (swamped).
FRAME_MS = 16              # a little over 60 frames a second
FAST_CPS = 1800            # characters a second at load 0
SLOW_CPS = 40              # characters a second at load 1
JITTER = 0.4               # each frame's speed varies by up to this much
SPIKE_EVERY = 14.0         # seconds between load spikes, on average
SPIKE_SECONDS = (1.5, 7.0)
STALLS_PER_SECOND = 2.5    # at load 1; fewer as the load drops
STALL_SECONDS = (0.08, 0.7)
LINE_BUFFER_LOAD = 0.55    # above this load, output comes out in whole lines
BUFFER_CHARS = 600         # the most output a stall holds back

# Highlighting
BLOCK_MAX_LINES = 40       # a block without a blank line ends here anyway
SWEEP_LINES = 2            # lines highlighted per frame
KEEP_SCREENS = 2           # text kept, in screens; older lines are dropped

# What to show
MAX_FILE_BYTES = 256 * 1024
MAX_LINE_CHARS = 1000      # longer lines: minified or data, not worth showing
EXCERPT_LINES = (140, 360)  # files longer than the most show a part this long
SKIP_DIRS = {"node_modules", "vendor", "__pycache__", "build", "dist", "target",
             "venv", "site-packages", "third_party"}
SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.lock",
              "poetry.lock", "composer.lock", "Gemfile.lock", "go.sum"}
SKIP_SUFFIXES = (".min.js", ".min.css", ".map", ".svg", ".lock", ".json", ".csv", ".tsv",
                 ".txt", ".log", ".md", ".markdown", ".rst")  # data and prose, not code
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                     "desktop-aura", "codestream")
REFRESH_DAYS = 7
GIT_TIMEOUT = 300

GITHUB_SHORT = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


# Inside xscreensaver, quiet: it shows a hack's error output on the screen.
quiet = False


def say(message):
    if not quiet:
        print(f"codestream: {message}", file=sys.stderr, flush=True)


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
    """Replace the constants above with the ones path sets. Returns path, or None
    if it doesn't exist. The file runs with the constants already set, so it can
    build on them (SKIP_DIRS | {"docs"})."""
    defaults = {name: value for name, value in globals().items() if name.isupper()}
    try:
        with open(path, encoding="utf-8") as f:
            code = compile(f.read(), path, "exec")
    except FileNotFoundError:
        if given:
            sys.exit(f"codestream: no settings file at {path}")
        return None
    except (OSError, SyntaxError, ValueError) as e:
        sys.exit(f"codestream: can't read the settings in {path}: {e}")
    settings = dict(defaults, re=re)
    try:
        exec(code, settings)
    except Exception as e:
        sys.exit(f"codestream: the settings in {path} failed: {type(e).__name__}: {e}")
    for name, value in settings.items():
        if name in defaults:
            globals()[name] = value
        elif name.isupper():
            say(f"{path} sets {name}, which isn't a setting: ignored")
    return path


SETTINGS_FILE = load_settings(*settings_file())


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


def lexer_class(path):
    """The Pygments lexer for a file name, or None. Scripts without an extension
    count if they start with #!."""
    name = os.path.basename(path)
    if name in SKIP_NAMES or name.endswith(SKIP_SUFFIXES):
        return None
    try:
        cls = find_lexer_class_for_filename(name)
    except ClassNotFound:
        cls = None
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
    def __init__(self, runs):
        self.runs = runs


class Colors:
    """Pygments token types to (color, bold, italic), from STYLE."""

    def __init__(self, name):
        try:
            self.style = get_style_by_name(name)
        except ClassNotFound:
            say(f"no Pygments style {name!r}; using monokai")
            self.style = get_style_by_name("monokai")
        self.default = "#" + (self.style.style_for_token(Token).get("color") or "f8f8f2")
        self.cache = {}

    def __call__(self, ttype):
        key = self.cache.get(ttype)
        if key is None:
            found = self.style.style_for_token(ttype)
            color = "#" + found["color"] if found.get("color") else self.default
            key = self.cache[ttype] = (color, bool(found.get("bold")), bool(found.get("italic")))
        return key


def note_item(message, first=False):
    return Item([("" if first else "\n") + message + "\n", "header"])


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
        options = {"tabsize": 4, "stripnl": False}
        lexer = guess_lexer(text, **options) if cls is guess_lexer else cls(**options)
    except ClassNotFound:
        return None
    start, end = excerpt(lines, rng)
    where = f"lines {start + 1}-{end} of {len(lines)}" if end - start < len(lines) else f"{len(lines)} lines"
    header = f"── {label}  ({where}) "
    runs = [(("" if first else "\n") + header + "─" * max(4, 72 - len(header)) + "\n\n", "header")]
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
    return Item(runs) if len(runs) > 1 else None


def add_run(runs, text, key):
    if runs and runs[-1][1] == key:
        runs[-1] = (runs[-1][0] + text, key)
    else:
        runs.append((text, key))


def producer(sources, out, rng):
    """Feeds Items into out, forever (a background thread)."""
    colors = Colors(STYLE)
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
    deck = []
    while True:
        if not deck:
            deck = [entry for folder, top in folders for entry in source_files(folder, top)]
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

class Cadence:
    """How many characters come out each frame: the speed follows a pretend
    machine load that drifts, spikes, and sometimes stalls output entirely."""

    def __init__(self, rng):
        self.rng = rng
        self.phase = rng.uniform(0, 1000)
        self.budget = 0.0
        self.stall_until = 0.0
        self.spike_until = 0.0
        self.spike_level = 0.0
        self.next_spike = time.monotonic() + rng.expovariate(1 / SPIKE_EVERY)
        self.last_load = 0.0       # for the meter
        self.state = "streaming"

    def load(self, now):
        t = now + self.phase
        load = (0.42 + 0.26 * math.sin(2 * math.pi * t / 41)
                + 0.14 * math.sin(2 * math.pi * t / 11.3)
                + 0.07 * math.sin(2 * math.pi * t / 3.7))
        if now >= self.next_spike:
            self.spike_until = now + self.rng.uniform(*SPIKE_SECONDS)
            self.spike_level = self.rng.uniform(0.6, 1.0)
            self.next_spike = self.spike_until + self.rng.expovariate(1 / SPIKE_EVERY)
        if now < self.spike_until:
            load = max(load, self.spike_level)
        return min(1.0, max(0.0, load))

    def step(self, now, dt):
        """(characters to print now, whether they must end at a line break)."""
        load = self.last_load = self.load(now)
        self.state = "line-buffered" if load > LINE_BUFFER_LOAD else "streaming"
        rate = FAST_CPS * (SLOW_CPS / FAST_CPS) ** (load ** 1.3)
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


# ---------------------------------------------------------------------------
# The screen

class Screen:
    def __init__(self, root, items, rng, height):
        self.root = root
        self.items = items
        self.cadence = Cadence(rng)
        size = max(8, round(height / LINES_ON_SCREEN / 1.17))
        font = tkfont.Font(root=root, family=FONT_FAMILY, size=-size)
        self.fonts = {(False, False): font}
        for bold, italic in ((True, False), (False, True), (True, True)):
            self.fonts[bold, italic] = tkfont.Font(
                root=root, family=FONT_FAMILY, size=-size,
                weight="bold" if bold else "normal", slant="italic" if italic else "roman")
        self.max_lines = KEEP_SCREENS * max(10, height // max(1, font.metrics("linespace")))
        self.text = tk.Text(
            root, bg=BACKGROUND, fg=RAW_COLOR, font=font, wrap="char", bd=0,
            highlightthickness=0, padx=14, pady=10, cursor="none", takefocus=0,
            blockcursor=True, insertbackground=RAW_COLOR, insertofftime=0,
            insertunfocussed="solid", exportselection=False, undo=False)
        self.text.pack(fill="both", expand=True)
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
        self.last = time.monotonic()
        self.meter = None
        if SHOW_LOAD:
            self.meter = tk.Label(root, bg=BACKGROUND, fg=HEADER_COLOR, font=font, bd=0,
                                  padx=6, pady=0, anchor="e")
            self.meter.place(relx=1.0, x=-14, y=10, anchor="ne")
        self.history = collections.deque([0.0] * METER_SAMPLES, maxlen=METER_SAMPLES)
        self.emitted = 0
        self.sampled = self.last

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
        count, whole_lines = self.cadence.step(now, dt)
        if count:
            if whole_lines:
                fit = self.through_last_newline(count)
                if fit or count < BUFFER_CHARS - 1:
                    self.cadence.give_back(count - fit)
                    count = fit
            if count:
                self.emit(count)
                self.emitted += count
        self.sweep()
        if self.meter is not None and now - self.sampled >= METER_SECONDS:
            self.show_meter(now)
        self.root.after(FRAME_MS, self.tick)

    def show_meter(self, now):
        load = self.cadence.last_load
        self.history.append(load)
        speed = self.emitted / (now - self.sampled)
        self.emitted, self.sampled = 0, now
        bars = "".join(" ▁▂▃▄▅▆▇█"[round(level * 8)] for level in self.history)
        self.meter.configure(
            text=f"{bars}  load {load:4.2f}  {speed:5.0f} chars/s  {self.cadence.state:<13}")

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
        self.text.mark_set("insert", "end-1c")
        lines = int(self.text.index("end-1c").split(".")[0])
        if lines > self.max_lines:
            self.text.delete("1.0", f"{lines - self.max_lines + 1}.0")
        self.text.see("end-1c")

    def finish_block(self):
        """Highlight the block that just ended, in a sweep from its top."""
        if self.text.compare("block", "<", "end-1c"):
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


def window_size(window_id):
    """(width, height) of an X window, from xwininfo, or None."""
    try:
        out = subprocess.run(["xwininfo", "-id", str(window_id)], capture_output=True,
                             text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    width = re.search(r"^\s*Width: (\d+)", out, re.M)
    height = re.search(r"^\s*Height: (\d+)", out, re.M)
    return (int(width[1]), int(height[1])) if width and height else None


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


def main():
    global quiet
    parser = argparse.ArgumentParser(
        allow_abbrev=False,  # --settings is read before this, by its full name
        description="A screensaver that types out source code from folders or git repositories.")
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
    # xscreensaver's own hacks are run with -root; take it, and ignore it.
    args = parser.parse_args([arg for arg in sys.argv[1:] if arg != "-root"])
    sources = [os.path.expanduser(source) for source in args.sources or SOURCES or [REPO]]
    window_id = args.window_id
    if window_id is None and not args.geometry:
        window_id = os.environ.get("XSCREENSAVER_WINDOW")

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

    quiet = bool(window_id)
    if SETTINGS_FILE:
        say(f"settings: {SETTINGS_FILE}")
    rng = random.Random()
    embed = {}
    if window_id:
        try:
            embed["use"] = hex(int(window_id, 0))
        except ValueError:
            sys.exit(f"codestream: not a window id: {window_id}")
    try:
        root = tk.Tk(className="codestream", **embed)
    except tk.TclError as error:
        sys.exit(f"codestream: can't open the display: {error}")
    root.configure(bg=BACKGROUND)
    started = time.monotonic()

    def done(_event=None):
        # Ignore anything in the first moments: a mouse still settling.
        if time.monotonic() - started > 0.4:
            root.destroy()

    if embed:
        # An embedded Tk window keeps the size its contents ask for, so ask for
        # the whole of the window it is in. xscreensaver ends it with SIGTERM.
        width, height = (window_size(int(embed["use"], 16))
                         or (root.winfo_screenwidth(), root.winfo_screenheight()))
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
        height = int(WINDOW_SIZE.split("x")[1])
        for event in ("<Escape>", "q"):
            root.bind_all(event, lambda _event: root.destroy())
    # Ctrl+C and kill end it at once; the display server clears its window.
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    items = queue.Queue(maxsize=2)
    threading.Thread(target=producer, args=(sources, items, random.Random()), daemon=True).start()
    screen = Screen(root, items, rng, height)
    root.after(FRAME_MS, screen.tick)
    root.mainloop()


if __name__ == "__main__":
    main()

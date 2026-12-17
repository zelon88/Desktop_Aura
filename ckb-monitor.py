#!/usr/bin/env python3
"""
ckb-monitor.py: Desktop-Aura's lights. Live system meters on a Corsair keyboard,
drawn by ckb-next's Pipe animation, and temperature colors on the case lighting
that OpenRGB drives.

Keyboard meters
  Each meter is a bar of whole keys: every key up to the value is fully lit,
  the rest are off, and the whole bar shifts green > yellow > orange > red with
  the value. A key comes on once the value passes the middle of its share of
  the scale and goes out a little below it, so a value sitting on the edge
  doesn't flicker. Values glide (quick to rise, slower to fall).

  The I/O keys (Ins ... PgDn and the arrows) are single keys, one per signal,
  like a drive's activity light: fully lit while there is activity and for
  IO_HOLD seconds after, dark otherwise. A lit key's color shifts green > red
  with the rate, on a log scale (IO_SCALE).

  F1 ... F12            CPU usage          one key per 1/12 of all cores
  ~ and Backspace       CPU bookends       always on in the CPU bar's color;
                                           Backspace blinks while the CPU is pegged
  1 ... 0               memory used        pulses at 90%+ or while swapping
  Ins Home PgUp         NVMe drives        read, write, read + write (all NVMe drives)
  Del End PgDn          other disks        read, write, read + write (SATA, USB, SD, virtio)
  Up / Down             data in/out of RAM read from disk / written to disk (files and swap)
  Left                  major page faults  a program had to wait for a page from disk
  Right                 page allocations   lit above 256 MiB/s; at idle, a rare blink
  numpad                GPU usage          fills from the bottom row up; with several
                                           GPUs, the busiest one
  Stop Prev Play Next   microphones        a violet level bar for the loudest mic,
                                           measured above its own background noise
  Esc                   heartbeat          beats faster and redder with CPU load;
                                           dark when the script stops, frozen if it hangs

  The mic bar listens to every microphone through PipeWire (pw-record), and
  notices one plugged in or removed within MIC_RESCAN seconds. Sound is only
  measured, never kept. --no-mic leaves the microphones alone.

  On start every meter sweeps up and back down once, a quick check that all the
  keys light. --test lights each key in turn and prints its name.

Case lighting (OpenRGB)
  Each light takes the green > red color of a temperature: CPU, GPU (the
  hottest, with several), memory or case. A light at or past the red end of its
  scale (TEMP_SCALE) pulses, and keeps pulsing TEMP_ALERT_HOLD seconds after.
  RGB_LAYOUT says which light shows what. It comes from the machine's settings
  (below); without them it is empty, and every light is left alone. A strip
  can be split into bands, one per metric, or show all four as one gradient,
  sorted from the hottest at one end to the coolest at the other.
  Memory and case need a sensor the kernel can read. With no DIMM sensor the
  memory light shows memory use instead; with no case sensor (on a board whose
  sensor chip needs a driver the kernel doesn't have, such as it87) the case
  light follows the hottest NVMe drive.
  --temps shows what was picked.
  OpenRGB has to be running with its SDK server on (openrgb --server, or Start
  Server on its SDK Server tab). Until it is, the keyboard carries on alone and
  OpenRGB is tried again every few seconds. Stopping leaves the lights as they
  were.

Setup and layering
  In ckb-next, add a Pipe animation to the mode (fifonum 0 = /tmp/ckbpipe000)
  and give it the keys above. A key with nothing to show is transparent, so you
  see what is under the Pipe layer: the key's color in the Lighting tab (black =
  off) and any animation listed above Pipe. ckb-next draws its animation list
  from the top down, so later entries cover earlier ones.

Usage
  ckb-monitor.py                run
  ckb-monitor.py --no-rgb       run, keyboard only
  ckb-monitor.py --no-mic       run, without listening to the microphones
  ckb-monitor.py --test         light each key in turn and print its name
  ckb-monitor.py --temps        print the temperatures and where they come from
  ckb-monitor.py --rgb-list     print OpenRGB's devices and zones, and what each shows
  ckb-monitor.py --pipe PATH    use another Pipe FIFO
  ckb-monitor.py --settings FILE  read this machine's settings from FILE
  ckb-monitor.py --dry-run      print keyboard frames instead of sending them
  ckb-monitor.py --dry-run --once   print a single frame of current values

Settings
  Colors, speeds, scales and the case-lighting layout are constants below, set
  for any machine. A machine's own values (its lights, its sensors, its
  temperature scales) live in its folder in the Desktop-Aura repo, as
  machines/<name>/ckb-monitor.settings.py. setup.sh installs that file next to
  this script, as ckb-monitor.settings.py, and it is read at start: Python,
  NAME = value lines that replace the constants of the same name.
"""

import argparse
import array
import fcntl
import glob
import json
import math
import os
import re
import select
import signal
import socket
import stat
import struct
import subprocess
import sys
import termios
import threading
import time
from dataclasses import dataclass

PIPE_PATH = "/tmp/ckbpipe000"
FRAME_HZ = 30   # ckb-next's default animation frame rate
SAMPLE_HZ = 5   # how often system counters are read

# --- Layout (ckb-next key names) -------------------------------------------
# A meter fills its segments in order. A segment is one key, or several keys
# that light together (a numpad row).

CPU_SEGMENTS = [[f"f{i}"] for i in range(1, 13)]
CPU_CAPS = ("grave", "bspace")  # (always on, always on + blinks when pegged)
CPU_BLINK_PCT = 95.0            # "pegged": a fully loaded machine rarely reads 100.0
RAM_SEGMENTS = [[key] for key in "1234567890"]
IO_KEYS = [  # (key, what it shows: a Metrics field); one activity light each
    ("ins", "nvme_read"), ("home", "nvme_write"), ("pgup", "nvme_io"),
    ("del", "disk_read"), ("end", "disk_write"), ("pgdn", "disk_io"),
    ("up", "page_in"), ("down", "page_out"), ("left", "major_faults"), ("right", "mem_alloc"),
]
GPU_SEGMENTS = [  # numpad rows, bottom to top; tall keys light with their lower row
    ["num0", "numdot", "numenter"],
    ["num1", "num2", "num3"],
    ["num4", "num5", "num6", "numplus"],
    ["num7", "num8", "num9"],
    ["numlock", "numslash", "numstar", "numminus"],
]
MIC_SEGMENTS = [["stop"], ["prev"], ["play"], ["next"]]
HEARTBEAT_KEY = "esc"  # None turns the heartbeat off

# --- Color -------------------------------------------------------------------

TRANSPARENT = "00000000"
SEVERITY = [  # (level 0-1, (r, g, b)); every meter's color follows its level
    (0.0, (0, 255, 0)),
    (0.5, (255, 200, 0)),
    (0.75, (255, 90, 0)),
    (1.0, (255, 0, 0)),
]
TEST_COLOR = (0, 255, 0)
MIC_COLOR = (180, 0, 255)  # violet: a sound level, not a load

# --- Scale -------------------------------------------------------------------

# I/O keys: (lit above, knee, full) in the field's unit. A key is lit while its
# rate is above the first number (0: any activity at all). Its color follows
# the rate on a log scale: roughly linear below knee, red at full.
NVME_SCALE = (0.0, 1.0, 7000.0)  # MiB/s; one 980 PRO reads ~7000
DISK_SCALE = (0.0, 1.0, 1000.0)  # MiB/s; RAID array high end, USB disks ~120
IO_SCALE = {  # the other I/O keys; the NVMe and disk keys use the two above
    "page_in": (0.0, 1.0, 2000.0),         # MiB/s
    "page_out": (0.0, 1.0, 2000.0),        # MiB/s
    "major_faults": (0.0, 10.0, 5000.0),   # per second
    "mem_alloc": (256.0, 1024.0, 4096.0),  # MiB/s; idle here: median ~25, peaks ~300
}
# Microphones: a mic's level is how far it is above its own background noise,
# so it lights when someone speaks into it, whatever its gain.
MIC_GATE_DB = 6.0     # dB above the background where the bar starts...
MIC_RANGE_DB = 30.0   # ...and how many more fill it
MIC_FLOOR_RISE = 0.5  # dB/s the background estimate creeps up; it drops at once
RAM_ALERT_PCT = 90.0
SWAP_ALERT_SECONDS = 3.0  # keep the RAM alert this long after the last swapping

# --- Motion ------------------------------------------------------------------

# (rise, fall) time constants in seconds
CPU_MOTION = (0.12, 0.45)
RAM_MOTION = (0.3, 0.6)
IO_MOTION = (0.05, 0.7)  # an I/O key's color
GPU_MOTION = (0.15, 0.5)
MIC_MOTION = (0.03, 0.25)
IO_HOLD = 0.3  # seconds an I/O key stays lit after its activity stops

# A key comes on this share of a key past the middle of its step, and goes out
# the same share below it.
STEP_HYSTERESIS = 0.15
ALERT_HZ = 1.5      # keyboard alert pulse rate (the RAM bar)
BLINK_HZ = 2.0      # pegged-CPU blink rate
ALERT_MIN = 0.25    # alert pulse dimmest point
INTRO_SECONDS = 1.2           # start-up sweep; 0 skips it
HEARTBEAT_PERIOD = (2.4, 0.7)  # seconds per beat at idle and at full CPU
HEARTBEAT_ALPHA = 0.6
KEY_TEST_STEP = 0.35  # seconds per key in --test

# --- Case lighting (OpenRGB) -------------------------------------------------

OPENRGB_HOST, OPENRGB_PORT = "127.0.0.1", 6742
RGB_HZ = 10           # color updates per second, at most; unchanged colors aren't re-sent
RGB_RESEND = 5.0      # seconds; send the colors anyway this often
RGB_RETRY = 5.0       # seconds between attempts to reach OpenRGB
RGB_BRIGHTNESS = 1.0  # 0-1, scales every color sent to OpenRGB
TEMP_HZ = 1           # temperature reads per second
TEMP_MOTION = 2.0     # seconds; how quickly a light follows its temperature
TEMP_ALERT_HZ = 1.1   # pulse rate of a light at or past the red end of its scale
TEMP_ALERT_HOLD = 3.0  # seconds a light keeps pulsing after its last reading that hot
UNKNOWN_COLOR = (24, 24, 24)  # a light whose metric can't be read
OFF = (0, 0, 0)

# Which light shows what. Device and zone names are OpenRGB's (--rgb-list prints
# them); zone "*" means every zone of the device. One metric colors the whole
# zone. Several split it into equal bands, first metric at the first LED.
# HOT_FIRST or HOT_LAST blends all four into one gradient, sorted by how hot
# each is: the hottest at the zone's first LED (HOT_FIRST) or its last LED
# (HOT_LAST), the coolest at the other end. A fourth item repeats the bands or
# the gradient every that many LEDs. Later lines win where two cover the same
# LED. Metrics: cpu, gpu, mem, case. Example lines:
#     ("AMD Wraith Prism", "*", "cpu"),
#     ("X570 AORUS ULTRA", "D_LED1", BANDS),
#     ("X570 AORUS ULTRA", "D_LED2", HOT_FIRST, 30),
# Lights differ from machine to machine, so this is empty here and filled in by
# the machine's settings file.
BANDS = ("cpu", "gpu", "mem", "case")
HOT_FIRST, HOT_LAST = "hot-first", "hot-last"
RGB_LAYOUT = []

# Temperature (°C) at the green and the red end of each metric's scale. A
# machine's settings can set its own, such as the highest readings it reaches
# under full load.
TEMP_SCALE = {
    "cpu": (40.0, 85.0),   # Ryzen Tdie / Intel package
    "gpu": (35.0, 85.0),
    "mem": (30.0, 70.0),   # DIMM sensor
    "case": (25.0, 50.0),  # board sensor
    "nvme": (30.0, 70.0),  # case stand-in: the hottest NVMe drive
}
# Pick a sensor by hand: metric -> (hwmon chip, label), as --temps names them.
# A driver that gives no labels (it87) names a sensor "tempN"; `sensors` shows
# the board's names for them.
SENSOR_OVERRIDES = {}
CPU_SENSORS = [  # first one present wins
    ("k10temp", "Tdie"), ("zenpower", "Tdie"), ("k10temp", "Tctl"),
    ("coretemp", "Package id 0"), ("cpu_thermal", "temp1"),
]
DIMM_CHIPS = ("jc42", "spd5118")
CASE_LABEL_RE = re.compile(r"system|systin|ambient|case|motherboard", re.I)
NOT_CASE_CHIP_RE = re.compile(  # chips whose sensors never measure the case air
    r"k10temp|zenpower|coretemp|cpu_thermal|amdgpu|nouveau|nvme|drivetemp|jc42|spd5118"
    r"|acpitz|iwlwifi.*")

# --- Sources -----------------------------------------------------------------

NVME_RE = re.compile(r"nvme\d+n\d+")
OTHER_DISK_RE = re.compile(r"sd[a-z]+|vd[a-z]+|hd[a-z]+|mmcblk\d+")  # whole disks, not partitions
SECTOR_BYTES = 512  # /proc/diskstats always counts 512-byte sectors
PAGE_BYTES = os.sysconf("SC_PAGE_SIZE")
MIB = 1024 * 1024

MIC_RATE = 16000     # samples per second asked of PipeWire
MIC_CHUNK = 0.05     # seconds of sound per level reading
MIC_RESCAN = 5.0     # seconds between looks for microphones plugged in or removed
MIC_STALE = 0.5      # seconds; a mic with no newer reading counts as silent
PW_RECORD = ["pw-record", "-P", '{ application.name = "Desktop-Aura" media.name = "mic meter" }',
             "--format", "s16", "--channels", "1", "--latency", "50ms"]  # + --rate MIC_RATE

NVIDIA_SMI = [  # every NVIDIA GPU, one line each per loop
    "nvidia-smi", "--query-gpu=index,utilization.gpu,temperature.gpu",
    "--format=csv,noheader,nounits", "--loop-ms=250",
]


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
    """Replace the constants above with the ones path sets. Returns path, or None if it doesn't exist.

    The file runs with the constants already set, so it can build on them
    ({**TEMP_SCALE, "cpu": ...}, BANDS, HOT_FIRST).
    """
    defaults = {name: value for name, value in globals().items() if name.isupper()}
    try:
        with open(path, encoding="utf-8") as f:
            code = compile(f.read(), path, "exec")
    except FileNotFoundError:
        if given:
            sys.exit(f"ckb-monitor: no settings file at {path}")
        return None
    except (OSError, SyntaxError, ValueError) as e:
        sys.exit(f"ckb-monitor: can't read the settings in {path}: {e}")
    settings = dict(defaults, re=re)
    try:
        exec(code, settings)
    except Exception as e:
        sys.exit(f"ckb-monitor: the settings in {path} failed: {type(e).__name__}: {e}")
    for name, value in settings.items():
        if name in defaults:
            # A dict (TEMP_SCALE, IO_SCALE, ...) needs only the entries it changes.
            if isinstance(defaults[name], dict) and isinstance(value, dict):
                value = {**defaults[name], **value}
            globals()[name] = value
        elif name.isupper():
            print(f"ckb-monitor: {path} sets {name}, which isn't a setting: ignored",
                  file=sys.stderr)
    return path


SETTINGS_FILE = load_settings(*settings_file())
# The NVMe and disk keys use NVME_SCALE and DISK_SCALE, unless IO_SCALE names them.
IO_SCALE = {**{f"nvme_{kind}": NVME_SCALE for kind in ("read", "write", "io")},
            **{f"disk_{kind}": DISK_SCALE for kind in ("read", "write", "io")}, **IO_SCALE}


# --- Helpers -----------------------------------------------------------------

def clamp(value, lo=0.0, hi=1.0):
    return max(lo, min(hi, value))


def rgba(color, alpha=1.0):
    """Format a Pipe color as RRGGBBAA. Zero alpha is always 00000000."""
    a = round(clamp(alpha) * 255)
    if a == 0:
        return TRANSPARENT
    r, g, b = (round(clamp(c, 0, 255)) for c in color)
    return f"{r:02x}{g:02x}{b:02x}{a:02x}"


def gradient(stops, ratio):
    """Interpolate through [(position 0-1, (r, g, b)), ...] at ratio."""
    ratio = clamp(ratio)
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if ratio <= p1:
            t = (ratio - p0) / (p1 - p0)
            return tuple(a + (b - a) * t for a, b in zip(c0, c1))
    return stops[-1][1]


def severity(level):
    return gradient(SEVERITY, level)


def log_level(rate, knee, full):
    """Map a rate to 0-1 on a log scale: roughly linear below knee, 1 at full."""
    if rate <= 0:
        return 0.0
    return clamp(math.log1p(rate / knee) / math.log1p(full / knee))


def alert_gain(now, hz=ALERT_HZ):
    """Brightness of an alert pulse at time now, ALERT_MIN to 1."""
    wave = 0.5 + 0.5 * math.cos(2 * math.pi * hz * now)
    return ALERT_MIN + (1.0 - ALERT_MIN) * wave


def to_float(text):
    try:
        return float(text)
    except ValueError:  # "[N/A]", "[Not Supported]"
        return None


# --- System readers ----------------------------------------------------------

def read_cpu_times():
    """Return (idle, total) jiffies from the first line of /proc/stat."""
    with open("/proc/stat") as f:
        # user nice system idle iowait irq softirq steal. The guest columns
        # after these are already counted in user and nice, so leave them out.
        fields = [int(x) for x in f.readline().split()[1:9]]
    return fields[3] + fields[4], sum(fields)


def read_ram_percent():
    mem = {}
    with open("/proc/meminfo") as f:
        for line in f:
            name, value = line.split()[:2]
            mem[name.rstrip(":")] = int(value)
    total = mem["MemTotal"]
    return clamp((total - mem["MemAvailable"]) / total * 100.0, 0.0, 100.0)


def read_vmstat():
    """Return cumulative counters: pgalloc (pages allocated, all zones),
    pgpgin / pgpgout (KiB read from / written to disk), pgmajfault (major
    faults) and swapped (pages swapped in + out)."""
    counts = dict.fromkeys(("pgalloc", "pgpgin", "pgpgout", "pgmajfault", "swapped"), 0)
    with open("/proc/vmstat") as f:
        for line in f:
            name, value = line.split()
            if name.startswith("pgalloc_"):
                counts["pgalloc"] += int(value)
            elif name in ("pswpin", "pswpout"):
                counts["swapped"] += int(value)
            elif name in counts:
                counts[name] = int(value)
    return counts


def read_diskstats():
    """Return cumulative bytes: (NVMe read, NVMe written, other read, other written)."""
    totals = [0, 0, 0, 0]
    with open("/proc/diskstats") as f:
        for line in f:
            parts = line.split()
            if len(parts) < 14:
                continue
            if NVME_RE.fullmatch(parts[2]):
                first = 0
            elif OTHER_DISK_RE.fullmatch(parts[2]):
                first = 2
            else:  # partitions, dm-*, md*, loop*, zram*: already counted via their disk
                continue
            totals[first] += int(parts[5]) * SECTOR_BYTES
            totals[first + 1] += int(parts[9]) * SECTOR_BYTES
    return tuple(totals)


# --- GPU readers: read() is busy %, temp() is °C; None if unknown -----------
# With more than one GPU, read() is the busiest one and temp() the hottest.

def read_temp(path):
    """A hwmon temperature input in °C, or None."""
    try:
        with open(path) as f:
            return int(f.read()) / 1000.0
    except (OSError, ValueError):
        return None


class AmdGpuReader:
    def __init__(self, device):
        self.path = os.path.join(device, "gpu_busy_percent")
        temps = sorted(glob.glob(os.path.join(device, "hwmon", "hwmon*", "temp1_input")))
        self.temp_path = temps[0] if temps else None  # temp1 is "edge"

    def read(self):
        try:
            with open(self.path) as f:
                return float(f.read())
        except (OSError, ValueError):
            return None

    def temp(self):
        return read_temp(self.temp_path) if self.temp_path else None

    def close(self):
        pass


def highest(values):
    """The largest value that isn't None, or None."""
    known = [v for v in values if v is not None]
    return max(known) if known else None


class NvidiaReader:
    """Keeps one `nvidia-smi --loop-ms` process running and holds each GPU's latest line.

    Much cheaper than starting nvidia-smi on every sample, which also showed up on
    the CPU meter. A sample older than STALE_AFTER counts as unknown.
    """

    STALE_AFTER = 3.0    # seconds
    RESTART_DELAY = 5.0  # seconds before restarting nvidia-smi if it exits

    def __init__(self):
        # GPU index -> (monotonic time, busy %, °C); each entry replaced in one assignment
        self._samples = {}
        self._proc = None
        self._running = True
        threading.Thread(target=self._run, name="nvidia-smi", daemon=True).start()

    def _run(self):
        while self._running:
            try:
                self._proc = subprocess.Popen(
                    NVIDIA_SMI, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                for line in self._proc.stdout:
                    fields = line.split(",")
                    if len(fields) == 3:
                        index, busy, temp = (field.strip() for field in fields)
                        self._samples[index] = (time.monotonic(), to_float(busy), to_float(temp))
                self._proc.wait()
            except OSError:
                pass
            if self._running:
                time.sleep(self.RESTART_DELAY)

    def _fresh(self):
        now = time.monotonic()
        return [(busy, temp) for stamp, busy, temp in list(self._samples.values())
                if now - stamp <= self.STALE_AFTER]

    def read(self):
        return highest(busy for busy, _ in self._fresh())

    def temp(self):
        return highest(temp for _, temp in self._fresh())

    def close(self):
        self._running = False
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self._proc.kill()


class NoGpuReader:
    def read(self):
        return None

    def temp(self):
        return None

    def close(self):
        pass


class GpuReaders:
    """Several GPU readers as one: the busiest GPU's load, the hottest GPU's temperature."""

    def __init__(self, readers):
        self.readers = readers

    def read(self):
        return highest(reader.read() for reader in self.readers)

    def temp(self):
        return highest(reader.temp() for reader in self.readers)

    def close(self):
        for reader in self.readers:
            reader.close()


def open_gpu_reader():
    """Find every GPU: amdgpu ones through sysfs, NVIDIA ones through nvidia-smi.
    Returns (reader, what was found, in words)."""
    readers, found = [], []
    for card in sorted(glob.glob("/sys/class/drm/card*")):
        device = os.path.join(card, "device")
        if re.fullmatch(r"card\d+", os.path.basename(card)) and \
                os.path.exists(os.path.join(device, "gpu_busy_percent")):
            readers.append(AmdGpuReader(device))
            found.append(f"amdgpu ({device})")
    try:
        listed = subprocess.run(NVIDIA_SMI[:-1], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, timeout=5, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        listed = ""
    nvidia = sum(1 for line in listed.splitlines() if line.strip())
    if nvidia:
        readers.append(NvidiaReader())
        found.append("nvidia-smi" + (f" ({nvidia} GPUs)" if nvidia > 1 else ""))
    if not readers:
        return NoGpuReader(), "none (numpad stays dark)"
    if len(found) > 1 or nvidia > 1:
        found.append("busiest on the numpad, hottest for the GPU light")
    return (readers[0] if len(readers) == 1 else GpuReaders(readers)), "; ".join(found)


# --- Microphones -------------------------------------------------------------

class Microphones:
    """Listens to every microphone PipeWire has, one pw-record each, and keeps
    each one's level (0-1) above its own background noise. level() is the
    loudest. Microphones plugged in or removed are noticed within MIC_RESCAN
    seconds. Nothing is kept: each chunk of sound becomes one number.
    """

    def __init__(self):
        self._levels = {}  # node name -> (monotonic time, level); entries replaced whole
        self._procs = {}   # node name -> pw-record process
        self._stop = threading.Event()
        threading.Thread(target=self._watch, name="microphones", daemon=True).start()

    @staticmethod
    def sources():
        """The node name of every audio input PipeWire has, or None if it can't be asked."""
        try:
            dump = subprocess.run(["pw-dump"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  timeout=5, check=True).stdout
            objects = json.loads(dump)
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        names = set()
        for obj in objects:
            props = (obj.get("info") or {}).get("props") or {}
            if props.get("media.class") == "Audio/Source" and props.get("node.name"):
                names.add(props["node.name"])
        return names

    def _watch(self):
        warned, reported = False, None
        while not self._stop.is_set():
            names = self.sources()
            if names is None:
                if not warned:
                    print("ckb-monitor: can't list microphones yet (is PipeWire running? pw-dump "
                          f"comes with it); trying every {MIC_RESCAN:.0f} s.", file=sys.stderr, flush=True)
                    warned = True
            else:
                if names != reported:
                    print("ckb-monitor: microphones: " + (", ".join(sorted(names)) or "none") + ".",
                          file=sys.stderr, flush=True)
                    reported = names
                for name, proc in list(self._procs.items()):
                    if name not in names or proc.poll() is not None:
                        self._end(name)
                for name in sorted(names - set(self._procs)):
                    if self._stop.is_set():
                        break
                    try:
                        proc = subprocess.Popen(PW_RECORD + ["--rate", str(MIC_RATE), "--target", name, "-"],
                                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                    except OSError:
                        continue
                    self._procs[name] = proc
                    threading.Thread(target=self._listen, args=(name, proc),
                                     name=f"mic {name}", daemon=True).start()
            self._stop.wait(MIC_RESCAN)

    def _listen(self, name, proc):
        size = int(MIC_RATE * MIC_CHUNK) * 2  # 16-bit samples
        floor = None
        while True:
            data = proc.stdout.read(size)
            if len(data) < 2:
                break
            samples = array.array("h", data[:len(data) // 2 * 2])
            rms = math.sqrt(sum(x * x for x in samples) / len(samples)) / 32768
            if rms <= 1e-5:
                # Digital silence: a muted mic, or one starting up. It says nothing
                # about the room, so it mustn't pull the noise floor down (which
                # would light the keys for a minute once the mic is back).
                self._levels[name] = (time.monotonic(), 0.0)
                continue
            db = 20 * math.log10(rms)
            floor = db if floor is None else min(db, floor + MIC_FLOOR_RISE * MIC_CHUNK)
            self._levels[name] = (time.monotonic(),
                                  clamp((db - floor - MIC_GATE_DB) / MIC_RANGE_DB))
        self._levels.pop(name, None)

    def _end(self, name):
        proc = self._procs.pop(name, None)
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()

    def level(self):
        now = time.monotonic()
        return max((level for stamp, level in list(self._levels.values())
                    if now - stamp <= MIC_STALE), default=0.0)

    def close(self):
        self._stop.set()
        for name in list(self._procs):
            self._end(name)


class NoMicrophones:
    def level(self):
        return 0.0

    def close(self):
        pass


# --- Sampling ----------------------------------------------------------------

@dataclass
class Metrics:
    cpu: float           # % busy
    ram: float           # % used
    nvme_read: float     # MiB/s, all NVMe drives
    nvme_write: float    # MiB/s
    nvme_io: float       # MiB/s read + written
    disk_read: float     # MiB/s, all other disks
    disk_write: float    # MiB/s
    disk_io: float       # MiB/s read + written
    page_in: float       # MiB/s read from disk into memory
    page_out: float      # MiB/s written from memory to disk
    major_faults: float  # per second
    mem_alloc: float     # MiB/s of pages allocated
    swapping: bool       # pages swapped in or out since the last sample
    gpu: float | None    # % busy, None if unknown


class Sampler:
    """Turns the kernel's cumulative counters into rates between calls."""

    def __init__(self, gpu):
        self.gpu = gpu
        self.prev = (time.monotonic(), read_cpu_times(), read_vmstat(), read_diskstats())

    def sample(self):
        now, cpu, vm, disk = time.monotonic(), read_cpu_times(), read_vmstat(), read_diskstats()
        then, prev_cpu, prev_vm, prev_disk = self.prev
        self.prev = (now, cpu, vm, disk)
        dt = max(now - then, 1e-3)

        def per_second(new, old):
            return max(0, new - old) / dt

        def vm_rate(name):
            return per_second(vm[name], prev_vm[name])

        nvme_r, nvme_w, disk_r, disk_w = (
            per_second(new, old) / MIB for new, old in zip(disk, prev_disk))
        idle, total = cpu[0] - prev_cpu[0], cpu[1] - prev_cpu[1]
        return Metrics(
            cpu=clamp((1.0 - idle / total) * 100.0, 0.0, 100.0) if total > 0 else 0.0,
            ram=read_ram_percent(),
            nvme_read=nvme_r, nvme_write=nvme_w, nvme_io=nvme_r + nvme_w,
            disk_read=disk_r, disk_write=disk_w, disk_io=disk_r + disk_w,
            page_in=vm_rate("pgpgin") / 1024,  # KiB/s to MiB/s
            page_out=vm_rate("pgpgout") / 1024,
            major_faults=vm_rate("pgmajfault"),
            mem_alloc=vm_rate("pgalloc") * PAGE_BYTES / MIB,
            swapping=vm["swapped"] > prev_vm["swapped"],
            gpu=self.gpu.read(),
        )


# --- Display -----------------------------------------------------------------

class Meter:
    """A bar of whole keys."""

    def __init__(self, name, segments, motion, value=None, live=None, color=None,
                 caps=(None, None), blink_at=None):
        """value: Metrics -> level (0-1) to show, read SAMPLE_HZ times a second.
        live: instead of value, () -> level, read every frame.
        color: (r, g, b) of the lit keys; None shifts green > red with the level.
        caps: (start key, end key), lit in the bar's color at every level.
        blink_at: level (0-1) at and above which the end cap blinks."""
        self.name = name
        self.segments = segments
        self.rise, self.fall = motion
        self.value = value
        self.live = live
        self.color = color
        self.start_cap, self.end_cap = caps
        self.blink_at = blink_at
        self.level = 0.0  # what is displayed, 0-1
        self.lit = 0      # segments lit, counted from the first
        self.alert = False

    def keys(self):
        bar = [key for segment in self.segments for key in segment]
        return [k for k in (self.start_cap, *bar, self.end_cap) if k]

    def target(self, m):
        return clamp(self.live() if self.live else self.value(m))

    def update(self, target, dt):
        """Glide the displayed level toward target."""
        tau = self.rise if target > self.level else self.fall
        self.level = target + (self.level - target) * math.exp(-dt / tau)
        self._step()

    def jump(self, level):
        self.level = level
        self._step()

    def _step(self):
        """Count the lit segments, with STEP_HYSTERESIS around each step's middle."""
        fill = self.level * len(self.segments)
        while self.lit < len(self.segments) and fill >= self.lit + 0.5 + STEP_HYSTERESIS:
            self.lit += 1
        while self.lit > 0 and fill < self.lit - 0.5 - STEP_HYSTERESIS:
            self.lit -= 1

    def render(self, now):
        color = self.color or severity(self.level)
        gain = alert_gain(now) if self.alert else 1.0
        on = rgba(color, gain)
        frame = [(key, on if i < self.lit else TRANSPARENT)
                 for i, segment in enumerate(self.segments) for key in segment]
        if self.start_cap:
            frame.append((self.start_cap, on))
        if self.end_cap:
            blinking = self.blink_at is not None and self.level >= self.blink_at
            lit = not blinking or (now * BLINK_HZ) % 1.0 < 0.5
            frame.append((self.end_cap, on if lit else TRANSPARENT))
        return frame


class ActivityLight:
    """One key, like a drive's activity light: fully lit while its rate is above
    its threshold and for IO_HOLD seconds after, otherwise dark. Its color shows
    the rate."""

    def __init__(self, key, field):
        self.name = field
        self.key = key
        self.field = field
        threshold, self.knee, self.full = IO_SCALE[field]
        self.on_level = log_level(threshold, self.knee, self.full)
        self.rise, self.fall = IO_MOTION
        self.level = 0.0  # drives the color, 0-1
        self.hold = 0.0   # seconds left to stay lit
        self.live = None

    def keys(self):
        return [self.key]

    def target(self, m):
        return log_level(getattr(m, self.field), self.knee, self.full)

    def update(self, target, dt):
        """Glide the color toward target; stay lit while target is above the threshold."""
        self.hold = IO_HOLD if target > self.on_level else max(0.0, self.hold - dt)
        tau = self.rise if target > self.level else self.fall
        self.level = target + (self.level - target) * math.exp(-dt / tau)

    def jump(self, level):
        self.level = level
        self.hold = IO_HOLD if level > self.on_level else 0.0

    def render(self, _now):
        return [(self.key, rgba(severity(self.level)) if self.hold > 0 else TRANSPARENT)]


class Heartbeat:
    """A lub-dub on one key. Faster and redder as CPU load rises."""

    def __init__(self, key):
        self.key = key
        self.phase = 0.0

    def render(self, dt, load):
        if not self.key:
            return []
        idle_period, busy_period = HEARTBEAT_PERIOD
        self.phase = (self.phase + dt / (idle_period + (busy_period - idle_period) * load)) % 1.0
        p = self.phase
        beat = math.exp(-((p - 0.08) / 0.04) ** 2) + 0.6 * math.exp(-((p - 0.26) / 0.05) ** 2)
        return [(self.key, rgba(severity(load), HEARTBEAT_ALPHA * clamp(beat)))]


def make_meters(mics=None):
    """Every keyboard meter: the bars, the mic bar, then the I/O keys."""
    mics = mics or NoMicrophones()
    return [
        Meter("cpu", CPU_SEGMENTS, CPU_MOTION, lambda m: m.cpu / 100.0,
              caps=CPU_CAPS, blink_at=CPU_BLINK_PCT / 100.0),
        Meter("memory", RAM_SEGMENTS, RAM_MOTION, lambda m: m.ram / 100.0),
        Meter("gpu", GPU_SEGMENTS, GPU_MOTION, lambda m: (m.gpu or 0.0) / 100.0),
        Meter("mic", MIC_SEGMENTS, MIC_MOTION, live=mics.level, color=MIC_COLOR),
        *(ActivityLight(key, field) for key, field in IO_KEYS),
    ]


def format_frame(keys):
    # One "rgb" command per line. The Pipe plugin expects exactly one space
    # between key:color pairs and nothing else on the line: anything before the
    # first pair (such as a global "rgb 00000000 ...") gets glued to the first
    # key's name and that key is silently dropped.
    return "rgb " + " ".join(f"{key}:{color}" for key, color in keys) + "\n"


CLEAR_FRAME = "rgb 00000000\n"  # every Pipe key transparent


# --- Output ------------------------------------------------------------------

class PipeWriter:
    """Sends frames to the Pipe animation's FIFO without ever blocking.

    The FIFO is reopened for every frame, non-blocking. If ckb-next isn't running,
    the Pipe animation isn't active, or the FIFO was recreated, that frame is
    dropped and the next one tries again.

    The plugin reads at most 4095 bytes per animation frame, and if a read ends
    mid-line it throws away everything after the cut. So a frame is skipped while
    the previous one is still unread: the backlog never exceeds one frame (~650
    bytes), every read holds whole lines, and the clear sent on exit always lands.
    Each frame is a full snapshot, so a skipped one loses nothing.
    """

    def __init__(self, path):
        self.path = path
        self.connected = None  # unknown until the first send

    def send(self, line):
        ok = self._write(line.encode(), skip_if_backlogged=True)
        if ok != self.connected:
            if ok:
                print(f"Sending to {self.path}.", file=sys.stderr)
            else:
                print(f"Waiting for {self.path}: is ckb-next running with the Pipe "
                      "animation active in this mode?", file=sys.stderr)
            self.connected = ok
        return ok

    def clear(self):
        """Make every Pipe key transparent. Returns False if nothing was listening."""
        return self._write(CLEAR_FRAME.encode())

    def _write(self, data, skip_if_backlogged=False):
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:  # ENOENT: no FIFO; ENXIO: nothing reading it
            return False
        try:
            if not stat.S_ISFIFO(os.fstat(fd).st_mode):
                return False
            if skip_if_backlogged:
                unread = struct.unpack("i", fcntl.ioctl(fd, termios.FIONREAD, b"\0" * 4))[0]
                if unread:
                    return True  # reader is alive, just behind: skip this frame
            os.write(fd, data)
            return True
        except OSError:  # EAGAIN: FIFO full; EPIPE: reader went away
            return False
        finally:
            os.close(fd)


class StdoutWriter:
    def send(self, line):
        sys.stdout.write(line)
        sys.stdout.flush()
        return True

    def clear(self):
        return True


# --- Temperatures ------------------------------------------------------------

METRICS = ("cpu", "gpu", "mem", "case")


def hwmon_temps():
    """[(chip, label, path)] for every temperature input under /sys/class/hwmon."""
    found = []
    for hwmon in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        try:
            with open(os.path.join(hwmon, "name")) as f:
                chip = f.read().strip()
        except OSError:
            continue
        for path in sorted(glob.glob(os.path.join(hwmon, "temp*_input"))):
            base = path[:-len("_input")]
            try:
                with open(base + "_label") as f:
                    label = f.read().strip()
            except OSError:
                label = os.path.basename(base)
            found.append((chip, label, path))
    return found


def temp_level(celsius, scale):
    cool, hot = TEMP_SCALE[scale]
    return clamp((celsius - cool) / (hot - cool))


class Thermals:
    """Picks a sensor for each metric once, then reads levels (0-1) from them."""

    def __init__(self, gpu, gpu_source):
        self.gpu = gpu
        temps = hwmon_temps()

        def pick(test):
            return [(chip, label, path) for chip, label, path in temps if test(chip, label)]

        def override(metric):
            """The sensor SENSOR_OVERRIDES picks for metric, or None to pick one."""
            if metric not in SENSOR_OVERRIDES:
                return None
            chip, label = SENSOR_OVERRIDES[metric]
            found = pick(lambda c, l: c == chip and l == label)
            if not found:
                print(f"ckb-monitor: SENSOR_OVERRIDES: no sensor ({chip!r}, {label!r}) for {metric}, "
                      "so one is picked as usual (--temps lists the sensors)", file=sys.stderr)
                return None
            return found

        for metric, value in list(SENSOR_OVERRIDES.items()):
            if metric not in ("cpu", "mem", "case"):
                print(f"ckb-monitor: SENSOR_OVERRIDES: {metric!r} ignored (only cpu, mem and "
                      "case take a sensor; the GPU's comes from its driver)", file=sys.stderr)
                SENSOR_OVERRIDES.pop(metric)
            elif not (isinstance(value, (tuple, list)) and len(value) == 2):
                print(f"ckb-monitor: SENSOR_OVERRIDES: {metric!r} ignored: it needs "
                      "(chip, label)", file=sys.stderr)
                SENSOR_OVERRIDES.pop(metric)

        # metric -> (scale, [(chip, label, path)], what it is); an empty list is no sensor
        self.sources = {}
        cpu = override("cpu")
        if cpu is None:
            for want in CPU_SENSORS:
                cpu = pick(lambda c, l: (c, l) == want)[:1]
                if cpu:
                    break
        self.sources["cpu"] = ("cpu", cpu, "nothing (no CPU sensor found)")

        mem = override("mem")
        if mem is None:
            mem = pick(lambda c, l: c in DIMM_CHIPS)
        self.sources["mem"] = ("mem", mem, "memory use (no DIMM sensor)")

        case = override("case")
        if case is None:
            case = pick(lambda c, l: CASE_LABEL_RE.search(l)
                        and not NOT_CASE_CHIP_RE.fullmatch(c))[:1]
        if case:
            self.sources["case"] = ("case", case, "")
        else:
            nvme = pick(lambda c, l: c == "nvme" and l == "Composite")
            self.sources["case"] = ("nvme", nvme, "nothing (no case sensor found)")
        self.gpu_source = gpu_source

    def describe(self, metric):
        """Where a metric's reading comes from, in words."""
        if metric == "gpu":
            return self.gpu_source
        scale, sensors, missing = self.sources[metric]
        if not sensors:
            return missing
        where = ", ".join(f"{chip} {label}" for chip, label, _ in sensors)
        return "hottest NVMe drive (no case sensor)" if scale == "nvme" else where

    def read(self):
        """{metric: (level 0-1 or None if unknown, reading as text)}"""
        out = {}
        for metric in METRICS:
            if metric == "gpu":
                celsius, scale = self.gpu.temp(), "gpu"
            else:
                scale, sensors, _ = self.sources[metric]
                values = [t for t in (read_temp(path) for _, _, path in sensors) if t is not None]
                celsius = max(values) if values else None
            if celsius is not None:
                out[metric] = (temp_level(celsius, scale), f"{celsius:.0f}°C")
            elif metric == "mem":
                used = read_ram_percent()
                out[metric] = (used / 100.0, f"{used:.0f}% used")
            else:
                out[metric] = (None, "unknown")
        return out


# --- OpenRGB SDK client ------------------------------------------------------

class OpenRGBError(Exception):
    pass


@dataclass
class RgbDevice:
    index: int     # the server's device index, used as its ID
    name: str
    zones: list    # [(zone name, first LED, LED count)]
    colors: list   # [(r, g, b)] per LED, as OpenRGB had them


class _Unpacker:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, fmt):
        values = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += struct.calcsize(fmt)
        return values[0] if len(values) == 1 else values

    def skip(self, size):
        self.pos += size

    def string(self):
        size = self.take("<H")  # includes the trailing NUL
        text = self.data[self.pos:self.pos + size].split(b"\0", 1)[0]
        self.pos += size
        return text.decode(errors="replace")


def parse_controller(index, data, protocol):
    """Read the parts of an RGBController description that setting colors needs."""
    u = _Unpacker(data)
    u.skip(4 + 4)                 # data size, device type
    name = u.string()
    if protocol >= 1:
        u.string()                # vendor
    for _ in range(4):
        u.string()                # description, version, serial, location
    mode_count = u.take("<H")
    u.skip(4)                     # active mode
    for _ in range(mode_count):
        u.string()                # name
        u.skip(4 + 4 + 8)         # value, flags, speed min/max
        if protocol >= 3:
            u.skip(8)             # brightness min/max
        u.skip(8 + 4)             # colors min/max, speed
        if protocol >= 3:
            u.skip(4)             # brightness
        u.skip(4 + 4)             # direction, color mode
        u.skip(4 * u.take("<H"))  # mode colors
    zones, first = [], 0
    for _ in range(u.take("<H")):
        zone_name = u.string()
        u.skip(4 + 4 + 4)         # type, LEDs min/max
        count = u.take("<I")
        u.skip(u.take("<H"))      # matrix map
        if protocol >= 4:
            for _ in range(u.take("<H")):
                u.string()        # segment name
                u.skip(4 + 4 + 4) # type, start, count
        zones.append((zone_name, first, count))
        first += count
    for _ in range(u.take("<H")):
        u.string()                # LED name
        u.skip(4)                 # LED value
    colors = []
    for _ in range(u.take("<H")):
        value = u.take("<I")
        colors.append((value & 0xFF, value >> 8 & 0xFF, value >> 16 & 0xFF))
    return RgbDevice(index, name, zones, colors)


class OpenRGB:
    """Just enough of OpenRGB's SDK protocol to list devices and set their colors.

    Speaks protocol 4 (OpenRGB 0.9 and later accept it): devices are addressed by
    index, and nothing is acknowledged, so setting colors is a single write.
    """

    PROTOCOL = 4
    HEADER = struct.Struct("<4sIII")  # magic, device, packet ID, payload size
    MAGIC = b"ORGB"
    REQUEST_CONTROLLER_COUNT = 0
    REQUEST_CONTROLLER_DATA = 1
    REQUEST_PROTOCOL_VERSION = 40
    SET_CLIENT_NAME = 50
    DEVICE_LIST_UPDATED = 100
    UPDATE_LEDS = 1050
    SET_CUSTOM_MODE = 1100

    def __init__(self, host=OPENRGB_HOST, port=OPENRGB_PORT, name="Desktop-Aura"):
        self.devices_changed = False
        self.sock = socket.create_connection((host, port), timeout=2.0)
        try:
            self._send(self.REQUEST_PROTOCOL_VERSION, struct.pack("<I", self.PROTOCOL))
            server = struct.unpack("<I", self._reply(self.REQUEST_PROTOCOL_VERSION)[:4])[0]
            self.protocol = min(self.PROTOCOL, server)
            self._send(self.SET_CLIENT_NAME, name.encode() + b"\0")
        except BaseException:
            self.sock.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.sock.close()

    def devices(self):
        self._send(self.REQUEST_CONTROLLER_COUNT)
        count = struct.unpack("<I", self._reply(self.REQUEST_CONTROLLER_COUNT)[:4])[0]
        found = []
        for index in range(count):
            version = struct.pack("<I", self.protocol) if self.protocol >= 1 else b""
            self._send(self.REQUEST_CONTROLLER_DATA, version, device=index)
            data = self._reply(self.REQUEST_CONTROLLER_DATA, device=index)
            found.append(parse_controller(index, data, self.protocol))
        return found

    def set_custom_mode(self, index):
        """Switch a device to its Direct (per-LED) mode."""
        self._send(self.SET_CUSTOM_MODE, device=index)

    def update_leds(self, index, colors):
        packed = [r | g << 8 | b << 16 for r, g, b in colors]
        body = struct.pack(f"<H{len(packed)}I", len(packed), *packed)
        self._send(self.UPDATE_LEDS, struct.pack("<I", 4 + len(body)) + body, device=index)

    def poll(self):
        """Take in anything the server sent unasked. Raises if it hung up."""
        while select.select([self.sock], [], [], 0)[0]:
            self._note(*self._recv())

    def _send(self, packet, payload=b"", device=0):
        self.sock.sendall(self.HEADER.pack(self.MAGIC, device, packet, len(payload)) + payload)

    def _recv(self):
        magic, device, packet, size = self.HEADER.unpack(self._read(self.HEADER.size))
        if magic != self.MAGIC:
            raise OpenRGBError("unexpected data from the server")
        return device, packet, self._read(size)

    def _read(self, size):
        data = b""
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                raise OpenRGBError("the server closed the connection")
            data += chunk
        return data

    def _reply(self, packet, device=0):
        while True:
            got_device, got_packet, payload = self._recv()
            if (got_device, got_packet) == (device, packet):
                return payload
            self._note(got_device, got_packet, payload)

    def _note(self, _device, packet, _payload):
        if packet == self.DEVICE_LIST_UPDATED:  # rescan: indexes may have moved
            self.devices_changed = True


# --- Case lighting -----------------------------------------------------------

def led_shows(show, i, span):
    """What LED i of a zone shows, for a RGB_LAYOUT item that repeats every span LEDs.

    A metric name, or for a gradient (HOT_FIRST or HOT_LAST, position), where
    position runs from 0 at the gradient's hot end to 1 at its cool end.
    """
    i %= span
    if show in (HOT_FIRST, HOT_LAST):
        position = i / (span - 1) if span > 1 else 0.0
        return (show, position if show == HOT_FIRST else 1.0 - position)
    metrics = (show,) if isinstance(show, str) else tuple(show)
    return metrics[min(len(metrics) - 1, i * len(metrics) // span)]


def describe_shows(shows):
    """An LED's led_shows() value in words, for --rgb-list."""
    if isinstance(shows, str):
        return shows
    return "gradient, hottest at the " + ("first" if shows[0] == HOT_FIRST else "last") + " LED"


def layout_problems(layout=RGB_LAYOUT):
    """What is wrong with RGB_LAYOUT's lines, in words ([] if nothing)."""
    problems = []
    for entry in layout:
        where = f"RGB_LAYOUT line {entry!r}"
        if not isinstance(entry, (tuple, list)) or len(entry) not in (3, 4):
            problems.append(f"{where}: needs a device, a zone and what it shows, and "
                            "maybe a number of LEDs to repeat every")
            continue
        device_name, zone_name, show = entry[:3]
        if not (isinstance(device_name, str) and isinstance(zone_name, str)):
            problems.append(f"{where}: the device and zone are names, in quotes")
        if show in (HOT_FIRST, HOT_LAST):
            pass
        elif isinstance(show, str):
            if show not in METRICS:
                problems.append(f"{where}: {show!r} isn't one of {', '.join(METRICS)}, "
                                "HOT_FIRST or HOT_LAST")
        elif (not isinstance(show, (tuple, list)) or not show
              or any(metric not in METRICS for metric in show)):
            problems.append(f"{where}: shows a metric ({', '.join(METRICS)}), several "
                            "of them, HOT_FIRST or HOT_LAST")
        if len(entry) == 4 and not (isinstance(entry[3], int) and entry[3] > 0):
            problems.append(f"{where}: its fourth item is a number of LEDs")
    return problems


def plan_lights(devices, layout=RGB_LAYOUT):
    """Work out what each LED shows.

    Returns ({device index: [(LED index, led_shows() value)]},
             [layout lines that matched nothing]).
    """
    plans, unmatched = {}, []
    for entry in layout:
        device_name, zone_name, show = entry[:3]
        period = entry[3] if len(entry) > 3 else None
        matched = False
        for device in devices:
            if device.name.casefold() != device_name.casefold():
                continue
            for name, first, count in device.zones:
                if zone_name != "*" and name.casefold() != zone_name.casefold():
                    continue
                matched = True
                span = period or count
                plans.setdefault(device.index, []).extend(
                    (first + i, led_shows(show, i, span)) for i in range(count))
        if not matched:
            unmatched.append(f"{device_name} / {zone_name}")
    return plans, unmatched


def shade(level, alert, now):
    """The (r, g, b) a light shows for a level, with the alert pulse if hot."""
    gain = RGB_BRIGHTNESS * (alert_gain(now, TEMP_ALERT_HZ) if alert else 1.0)
    return tuple(round(clamp(c * gain, 0, 255)) for c in severity(level))


def gradient_shade(stops, position, now):
    """The (r, g, b) at a position along a temperature gradient, 0 = hot end, 1 = cool end.

    stops is [(level, alert)] for each metric that can be read, hottest first;
    they sit evenly from end to end, and the level is blended between them.
    Each stretch pulses with the metric nearest it.
    """
    if not stops:
        return UNKNOWN_COLOR
    x = position * (len(stops) - 1)
    j = min(int(x), len(stops) - 1)
    k = min(j + 1, len(stops) - 1)
    level = stops[j][0] + (stops[k][0] - stops[j][0]) * (x - j)
    return shade(level, stops[round(x)][1], now)


class RgbOutput:
    """Colors OpenRGB devices by temperature.

    Runs in its own thread, so a missing or slow OpenRGB never holds up the
    keyboard. Reconnects on its own, and starts over when OpenRGB rescans.
    """

    UNMATCHED_GRACE = 10.0  # seconds the device list must hold before a miss is reported

    def __init__(self, thermals):
        self.thermals = thermals
        self._stop = threading.Event()
        self._said = None
        self._warned = set()
        self._thread = threading.Thread(target=self._run, name="openrgb", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2.0)

    def _say(self, message):
        if message != self._said:
            print(message, file=sys.stderr, flush=True)
            self._said = message

    def _run(self):
        while not self._stop.is_set():
            try:
                with OpenRGB() as client:
                    if self._drive(client):
                        continue  # device list changed: reconnect right away
            except (OSError, OpenRGBError) as e:
                self._say(f"OpenRGB: no connection to {OPENRGB_HOST}:{OPENRGB_PORT} ({e}). "
                          f"Is it running with its SDK server on? Retrying every {RGB_RETRY:g} s.")
            except Exception as e:  # any failure here must leave the keyboard running
                self._say(f"OpenRGB: stopped by {type(e).__name__}: {e}. "
                          f"Retrying every {RGB_RETRY:g} s.")
            self._stop.wait(RGB_RETRY)

    def _drive(self, client):
        """Light the devices until stopped. Returns True if they need re-planning."""
        devices = {d.index: d for d in client.devices()}
        plans, unmatched = plan_lights(devices.values())
        if devices:
            lit = ", ".join(sorted({devices[i].name for i in plans})) or "none of RGB_LAYOUT's lights"
            self._say(f"OpenRGB: connected; lighting {lit}.")
        else:
            self._say("OpenRGB: connected; no devices yet (still detecting?).")
        for index in plans:
            client.set_custom_mode(index)

        levels = dict.fromkeys(METRICS, 0.0)
        hot_until = dict.fromkeys(METRICS, 0.0)  # pulse until then (TEMP_ALERT_HOLD)
        readings, sent = {}, {}
        start = last = time.monotonic()
        next_read = start + INTRO_SECONDS
        while not self._stop.is_set():
            client.poll()
            if client.devices_changed:
                return True
            now = time.monotonic()
            # OpenRGB lists devices as it detects them, so only report a layout
            # line that matches nothing once the list has stopped changing.
            if devices and now - start >= self.UNMATCHED_GRACE:
                for line in set(unmatched) - self._warned:
                    print(f"OpenRGB: RGB_LAYOUT names {line}, which OpenRGB doesn't have "
                          "(--rgb-list shows what it does).", file=sys.stderr, flush=True)
                    self._warned.add(line)
            dt, last = now - last, now
            intro = now - start
            if intro >= INTRO_SECONDS and now >= next_read:
                readings = self.thermals.read()
                next_read = now + 1.0 / TEMP_HZ
                for metric, (level, _) in readings.items():
                    if level is not None and level >= 1.0:
                        hot_until[metric] = now + TEMP_ALERT_HOLD

            # Start-up sweep, like the keyboard's: every light rises to red and
            # back, and a gradient fills from its hot end, which shows which end
            # of the strip that is.
            sweep = math.sin(math.pi * intro / INTRO_SECONDS) if intro < INTRO_SECONDS else None
            shades, stops = {}, []  # stops: (level, alert) per readable metric, for gradients
            for metric in METRICS:
                target = readings.get(metric, (0.0, ""))[0]
                if sweep is not None:
                    levels[metric] = sweep
                    shades[metric] = shade(sweep, False, now)
                elif target is None:
                    shades[metric] = UNKNOWN_COLOR
                else:
                    levels[metric] = target + (levels[metric] - target) * math.exp(-dt / TEMP_MOTION)
                    hot = now < hot_until[metric]
                    shades[metric] = shade(levels[metric], hot, now)
                    stops.append((levels[metric], hot))
            stops.sort(key=lambda stop: stop[0], reverse=True)

            for index, assignments in plans.items():
                colors = list(devices[index].colors)  # LEDs not in the layout keep theirs
                for led, shows in assignments:
                    if isinstance(shows, str):
                        colors[led] = shades[shows]
                    elif sweep is not None:
                        colors[led] = shade(sweep, False, now) if shows[1] <= sweep else OFF
                    else:
                        colors[led] = gradient_shade(stops, shows[1], now)
                previous, when = sent.get(index, (None, 0.0))
                if colors != previous or now - when >= RGB_RESEND:
                    client.update_leds(index, colors)
                    sent[index] = (colors, now)
            self._stop.wait(1.0 / RGB_HZ)
        return False


# --- Modes -------------------------------------------------------------------

def run(writer, gpu, mics):
    sampler = Sampler(gpu)
    meters = make_meters(mics)
    ram_meter = next(meter for meter in meters if meter.name == "memory")
    heartbeat = Heartbeat(HEARTBEAT_KEY)
    targets = [0.0] * len(meters)
    cpu_load = 0.0
    swap_alert_until = 0.0

    start = last = time.monotonic()
    next_frame = start
    next_sample = start + 1.0 / SAMPLE_HZ
    while True:
        next_frame += 1.0 / FRAME_HZ
        time.sleep(max(0.0, next_frame - time.monotonic()))
        now = time.monotonic()
        if now - next_frame > 1.0:  # fell far behind (suspend, stall): resync
            next_frame = now
        dt, last = now - last, now

        if now >= next_sample:
            next_sample = max(next_sample + 1.0 / SAMPLE_HZ, now)
            m = sampler.sample()
            targets = [meter.target(m) for meter in meters]
            cpu_load = m.cpu / 100.0
            if m.swapping:
                swap_alert_until = now + SWAP_ALERT_SECONDS
            ram_meter.alert = m.ram >= RAM_ALERT_PCT or now < swap_alert_until

        intro = now - start
        for meter, target in zip(meters, targets):
            if intro < INTRO_SECONDS:
                meter.jump(math.sin(math.pi * intro / INTRO_SECONDS))
            else:
                meter.update(meter.live() if meter.live else target, dt)

        frame = [kv for meter in meters for kv in meter.render(now)]
        frame += heartbeat.render(dt, cpu_load)
        writer.send(format_frame(frame))


def run_once(writer, gpu):
    sampler = Sampler(gpu)
    time.sleep(1.0 / SAMPLE_HZ)
    meters = make_meters()
    m = sampler.sample()
    for meter in meters:
        meter.jump(meter.target(m))
    now = time.monotonic()
    writer.send(format_frame([kv for meter in meters for kv in meter.render(now)]))


def run_key_test(writer):
    keys = [(meter.name, key) for meter in make_meters() for key in meter.keys()]
    if HEARTBEAT_KEY:
        keys.append(("heartbeat", HEARTBEAT_KEY))
    print("Lighting each key in turn. Any key that stays dark isn't in the Pipe "
          "animation's key list, or is covered by an animation listed below Pipe.")
    for name, key in keys:
        print(f"  {name:<12} {key}", flush=True)
        writer.send(format_frame(
            [(other, rgba(TEST_COLOR) if other == key else TRANSPARENT) for _, other in keys]))
        time.sleep(KEY_TEST_STEP)


def run_temps(thermals):
    deadline = time.monotonic() + 2.0  # give nvidia-smi a moment for its first line
    while thermals.gpu.temp() is None and time.monotonic() < deadline:
        time.sleep(0.1)
    for metric, (level, reading) in thermals.read().items():
        shown = "-" if level is None else f"{level:4.0%}"
        print(f"  {metric:<5} {reading:>9}  level {shown:>4}   {thermals.describe(metric)}")


def run_rgb_list():
    problems = layout_problems()
    for problem in problems:
        print(f"ckb-monitor: {problem}", file=sys.stderr)
    if problems:
        sys.exit(f"Fix RGB_LAYOUT in {SETTINGS_FILE or 'ckb-monitor.py'} first.")
    with OpenRGB() as client:
        devices = client.devices()
    plans, unmatched = plan_lights(devices)
    for device in devices:
        print(f"{device.name}  (device {device.index})")
        shows = dict(plans.get(device.index, []))
        for name, first, count in device.zones:
            metrics = [describe_shows(shows[led]) for led in range(first, first + count)
                       if led in shows]
            # collapse runs: cpu cpu gpu gpu -> cpu gpu
            runs = [m for i, m in enumerate(metrics) if i == 0 or m != metrics[i - 1]]
            what = " ".join(runs) if runs else "-"
            if len(metrics) < count and runs:
                what += f" (LEDs {first}-{first + count - 1}, partly)"
            print(f"    {name:<20} {count:>4} LEDs   {what}")
    for line in unmatched:
        print(f"Not found: {line} (in RGB_LAYOUT)")
    if not RGB_LAYOUT:
        print("RGB_LAYOUT is empty, so ckb-monitor lights none of these.")
    print(f"RGB_LAYOUT from: {SETTINGS_FILE or 'the defaults (no settings file)'}")


def exit_on_signal(signum, _frame):
    raise SystemExit(128 + signum)


def main():
    parser = argparse.ArgumentParser(
        allow_abbrev=False,  # --settings is read before this, by its full name
        description="Live system meters on a Corsair keyboard via ckb-next's Pipe "
                    "animation, and temperature colors on OpenRGB devices.")
    parser.add_argument("--pipe", default=PIPE_PATH,
                        help=f"Pipe animation FIFO (default: {PIPE_PATH})")
    parser.add_argument("--settings", metavar="FILE",
                        help="this machine's settings (default: ckb-monitor.settings.py "
                             "next to this script)")
    parser.add_argument("--no-rgb", action="store_true",
                        help="leave OpenRGB alone: keyboard only")
    parser.add_argument("--no-mic", action="store_true",
                        help="don't listen to the microphones: the mic keys stay dark")
    parser.add_argument("--test", action="store_true",
                        help="light each key in turn and print its name, then exit")
    parser.add_argument("--temps", action="store_true",
                        help="print the temperatures and where they come from, then exit")
    parser.add_argument("--rgb-list", action="store_true",
                        help="print OpenRGB's devices and zones and what each shows, then exit")
    parser.add_argument("--dry-run", action="store_true",
                        help="print keyboard frames to stdout instead of sending them")
    parser.add_argument("--once", action="store_true",
                        help="send a single keyboard frame of current values, then exit")
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, exit_on_signal)
    signal.signal(signal.SIGHUP, exit_on_signal)

    if args.rgb_list:
        try:
            run_rgb_list()
        except (OSError, OpenRGBError) as e:
            sys.exit(f"Can't reach OpenRGB at {OPENRGB_HOST}:{OPENRGB_PORT} ({e}). "
                     "Is it running with its SDK server on?")
        return

    writer = StdoutWriter() if args.dry_run else PipeWriter(args.pipe)
    gpu, rgb, mics = NoGpuReader(), None, NoMicrophones()
    try:
        if args.test:
            run_key_test(writer)
            return
        gpu, gpu_source = open_gpu_reader()
        if args.temps:
            run_temps(Thermals(gpu, gpu_source))
            return
        if args.once:
            run_once(writer, gpu)
            return
        print(f"ckb-monitor: settings: {SETTINGS_FILE or 'the defaults (no settings file)'}.",
              file=sys.stderr)
        print(f"ckb-monitor: GPU source: {gpu_source}. Ctrl+C to stop.", file=sys.stderr)
        if not RGB_LAYOUT and not args.no_rgb and not args.dry_run:
            print("ckb-monitor: RGB_LAYOUT is empty, so the case lighting is off.",
                  file=sys.stderr)
        elif not args.no_rgb and not args.dry_run and layout_problems():
            for problem in layout_problems():
                print(f"ckb-monitor: {problem}", file=sys.stderr)
            print("ckb-monitor: so the case lighting is off until RGB_LAYOUT is fixed.",
                  file=sys.stderr)
        elif not args.no_rgb and not args.dry_run:
            thermals = Thermals(gpu, gpu_source)
            print("ckb-monitor: temperatures: " + "; ".join(
                f"{metric}: {thermals.describe(metric)}" for metric in METRICS) + ".",
                file=sys.stderr)
            rgb = RgbOutput(thermals)
            rgb.start()
        if not args.no_mic:
            mics = Microphones()
        run(writer, gpu, mics)
    except KeyboardInterrupt:
        pass
    finally:
        if rgb:
            rgb.stop()
        mics.close()
        gpu.close()
        if not args.once and not args.dry_run and not args.temps:
            cleared = writer.clear()
            print("Stopped" + ("; Pipe keys cleared." if cleared else "."), file=sys.stderr)


if __name__ == "__main__":
    main()

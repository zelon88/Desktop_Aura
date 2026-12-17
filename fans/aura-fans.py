#!/usr/bin/env python3
"""
aura-fans: Desktop-Aura's fan control.

Sets the motherboard's fan speeds, and an NVIDIA card's own fans, from
temperature curves: each fan follows one or more sensors (CPU, GPU, case,
chipset, ...), each through its own curve, and runs at the highest speed any
of them asks for. That lets the case fans speed up for a hot GPU, which the
BIOS can't see, and the GPU's fan keep it cooler than the card's own curve.

It runs as root, as the Desktop-Aura-fans system service, with its settings
in /etc/desktop-aura/fans.settings.py (setup.sh installs the machine's
machines/<name>/fans.settings.py there). When it stops, for any reason, the
fans go back to the BIOS's own control, and a card's fans to the card's: the
service runs `--restore` after it.

Safety
  - A sensor that can't be read for SENSOR_GRACE seconds runs the fans that
    follow it at FAILSAFE_PERCENT (unless the sensor is "optional"). A
    card's fan whose own sensor (one on its chip) can't be read runs flat
    out even then: the card isn't answering.
  - A fan marked "optional" (a card whose driver may not be loaded) is left
    out when its chip isn't there at start, and the others are controlled
    as usual; any other missing fan keeps the controller from starting.
  - At a sensor's PANIC temperature every fan runs flat out, until it is
    PANIC_RELEASE degrees under it and PANIC_HOLD seconds have passed.
  - No fan goes below its "min", or below what --calibrate measured it needs
    to keep turning, plus a margin.
  - A fan that stops turning while it should spin is run flat out and logged.
  - Fans speed up fast and slow down gently, so they don't hunt. A fan can
    have its own pace ("lag", "rise", "fall"), but a panic, a failsafe or a
    stall skips its lag and speeds it up at RISE_PER_SECOND at least.
  - If the BIOS takes a fan back (after a suspend, say), it is taken again.

Usage
  aura-fans.py --status          each fan's speed now and what the curves ask
                                 for (no root needed)
  aura-fans.py --dry-run         run the control loop, printing instead of
                                 setting anything (no root needed)
  aura-fans.py                   run the control loop (root; the service does)
  aura-fans.py --restore         give the fans back to the BIOS and the card (root)
  aura-fans.py --calibrate [FAN ...]
                                 measure how slow each fan can turn (root; stop
                                 the service first). Takes about 90 s a fan.
  aura-fans.py --check           check the settings and find every sensor and fan
  --settings FILE                settings (default: /etc/desktop-aura/fans.settings.py,
                                 else fans.settings.py next to this file)
  --sysfs DIR                    read hwmon devices from DIR, not /sys/class/hwmon
                                 (for tests)

The settings file holds NAME = value lines, Python literals only (it is read,
never run, since this runs as root). Any UPPER_CASE name below can be set.
"""

import argparse
import ast
import collections
import copy
import ctypes
import fcntl
import glob
import json
import os
import signal
import socket
import sys
import time

# ---------------------------------------------------------------------------
# Settings

INTERVAL = 1.0             # seconds between readings
RISE_SMOOTHING = 2.0       # seconds a temperature takes to catch up with a rise (a 1 s spike barely counts)
FALL_SMOOTHING = 6.0       # seconds it takes to follow a fall
RISE_PER_SECOND = 25.0     # the most a fan speeds up, in percent a second
FALL_PER_SECOND = 2.0      # the most a fan slows down, in percent a second
FAILSAFE_PERCENT = 100     # for a fan that follows a sensor that can't be read
SENSOR_GRACE = 10.0        # seconds a sensor may fail before that happens
MIN_MARGIN = 8             # percent above the calibrated stopping point, at least
STALL_SECONDS = 15.0       # a fan reading 0 RPM this long while it should turn has stalled
REFRESH_SECONDS = 30.0     # write every fan's speed again this often, even unchanged

# Where each temperature comes from, by a name the fans use. A sensor is
#   {"chip": hwmon name, "label": its tempN_label}   e.g. k10temp's "Tdie"
#   {"chip": hwmon name, "input": "tempN"}
#   {"nvidia": True}                                  the hottest NVIDIA GPU
# plus, optionally, "optional": True (fans ignore it while it can't be read,
# instead of running flat out) and "offset": degrees added to the reading.
SENSORS = {
    "cpu": {"chip": "k10temp", "label": "Tdie"},
}

# Above these temperatures (°C), by sensor, every fan runs at 100%.
PANIC = {"cpu": 90}
PANIC_RELEASE = 4          # °C under its PANIC line a sensor must fall before the panic ends
PANIC_HOLD = 20.0          # seconds, at least, that a panic keeps every fan flat out

# The fans: {name: fan}. A fan is
#   {"chip": hwmon name, "pwm": N,          its pwmN (and fanN for its speed): a
#                                           board's header, or a card's fan its
#                                           driver shows the same way (nouveau, amdgpu)
#    "curves": {sensor: [(°C, percent), ...]},
#    "min": percent, "max": percent,        optional, default 20 and 100
#    "lag": seconds,                        optional: follow the curves this late
#    "rise": %/s, "fall": %/s,              optional: its own RISE_PER_SECOND and
#                                           FALL_PER_SECOND (a slow rise is a spool-up)
#    "optional": True}                      optional: left out, not an error,
#                                           when its chip is missing at start
# or, for an NVIDIA card's own fans (all of them, at one speed; the driver
# sets the lowest speed allowed, and the card's own curve takes them back
# whenever the controller stops):
#   {"nvidia": N, "curves": ..., "min": ..., "max": ...}   N: the GPU's index, 0 for the first
# A curve is straight lines between its points, flat beyond the ends; the fan
# runs at the highest of its curves.
FANS = {}

STATE_DIR = "/run/desktop-aura-fans"            # what the fans were set to before
CALIBRATION_FILE = "/var/lib/desktop-aura/fans-calibration.json"
SETTINGS_FILE = "/etc/desktop-aura/fans.settings.py"

DEFAULTS = {name: value for name, value in globals().items() if name.isupper()}

HWMON = "/sys/class/hwmon"
SERVICE = "Desktop-Aura-fans"
FULL, MANUAL, AUTOMATIC = 0, 1, 2   # it87's pwmN_enable: full speed, set by hand, the chip's curve
CARD_DRIVERS = ("nouveau", "amdgpu", "radeon")  # hwmon chips that belong to a graphics card's driver
NVML_FAN_POLICY_MANUAL = 1


def say(message):
    print(message, flush=True)


def fail(message):
    print(f"aura-fans: {message}", file=sys.stderr, flush=True)
    sys.exit(1)


def read_settings(path):
    """{NAME: value} from a settings file of NAME = literal lines."""
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), path)
    except OSError as e:
        fail(f"can't read {path}: {e.strerror}")
    except SyntaxError as e:
        fail(f"{path}, line {e.lineno}: {e.msg}")
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # a docstring
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            fail(f"{path}, line {node.lineno}: only NAME = value lines are allowed")
        name = node.targets[0].id
        if name not in DEFAULTS:
            fail(f"{path}, line {node.lineno}: {name} isn't a setting")
        try:
            values[name] = ast.literal_eval(node.value)
        except ValueError:
            fail(f"{path}, line {node.lineno}: {name} must be a plain value "
                 "(numbers, text, lists, dicts), not an expression")
    return values


def check_settings(settings):
    """Problems with the fans and sensors settings, as text, or []."""
    problems = []
    sensors, fans = settings["SENSORS"], settings["FANS"]
    for name, spec in sensors.items():
        if not isinstance(spec, dict) or not (("chip" in spec and ("label" in spec or "input" in spec))
                                              or spec.get("nvidia")):
            problems.append(f"sensor {name}: needs chip and label or input, or nvidia")
    for name, fan in fans.items():
        nvidia = isinstance(fan, dict) and "nvidia" in fan
        if nvidia and (not isinstance(fan["nvidia"], int) or isinstance(fan["nvidia"], bool) or fan["nvidia"] < 0):
            problems.append(f"fan {name}: nvidia is the GPU's index, a number (0 for the first)")
            continue
        if not nvidia and (not isinstance(fan, dict) or "chip" not in fan or not isinstance(fan.get("pwm"), int)):
            problems.append(f"fan {name}: needs chip and pwm (a number), or nvidia")
            continue
        curves = fan.get("curves") or {}
        if not curves:
            problems.append(f"fan {name}: has no curves")
        for sensor, points in curves.items():
            if sensor not in sensors:
                problems.append(f"fan {name}: follows {sensor}, which isn't in SENSORS")
            try:
                points = [(float(t), float(p)) for t, p in points]
            except (TypeError, ValueError):
                problems.append(f"fan {name}: the {sensor} curve must be (°C, percent) pairs")
                continue
            if not points or any(b[0] <= a[0] for a, b in zip(points, points[1:])):
                problems.append(f"fan {name}: the {sensor} curve's temperatures must rise")
            if any(not 0 <= p <= 100 for _, p in points):
                problems.append(f"fan {name}: the {sensor} curve's percentages must be 0-100")
        for key, low, what in (("lag", 0, "seconds, 0 or more"), ("rise", 0.1, "percent a second, 0.1 or more"),
                               ("fall", 0.1, "percent a second, 0.1 or more")):
            value = fan.get(key, low)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < low:
                problems.append(f"fan {name}: {key} must be a number of {what}")
        if not 0 <= fan.get("min", 20) <= fan.get("max", 100) <= 100:
            problems.append(f"fan {name}: needs 0 <= min <= max <= 100")
    for name in settings["PANIC"]:
        if name not in sensors:
            problems.append(f"PANIC names {name}, which isn't in SENSORS")
    return problems


def curve(points, temp):
    """The percent a curve gives at temp."""
    points = [(float(t), float(p)) for t, p in points]
    if temp <= points[0][0]:
        return points[0][1]
    for (t0, p0), (t1, p1) in zip(points, points[1:]):
        if temp <= t1:
            return p0 + (p1 - p0) * (temp - t0) / (t1 - t0)
    return points[-1][1]


# ---------------------------------------------------------------------------
# Hardware

def find_chip(name, sysfs):
    """The hwmon folder whose name is name, or None."""
    for folder in sorted(glob.glob(os.path.join(sysfs, "hwmon*"))):
        try:
            with open(os.path.join(folder, "name")) as f:
                if f.read().strip() == name:
                    return folder
        except OSError:
            pass
    return None


def read_number(path):
    with open(path) as f:
        return int(f.read().strip())


def write_number(path, value):
    with open(path, "w") as f:
        f.write(f"{int(value)}\n")


def hand_back(pwm, enable, value=None):
    """Put a fan's control (pwm, its sysfs path) back in mode enable, with
    speed value if there is one. it87 refuses a speed (EBUSY) while the chip's
    automatic control has the fan, so the speed goes in only in manual mode,
    before the switch."""
    try:
        current = read_number(pwm + "_enable")
    except (OSError, ValueError):
        current = None
    if value is not None and (current == MANUAL or enable == MANUAL):
        if current != MANUAL:
            write_number(pwm + "_enable", MANUAL)
            current = MANUAL
        write_number(pwm, value)
    if current != enable:
        write_number(pwm + "_enable", enable)


class Nvidia:
    """The hottest NVIDIA GPU's temperature, through NVML (the driver's own library)."""

    def __init__(self):
        self.lib = None
        self.handles = []
        self.retry_at = 0.0

    def start(self):
        if self.lib is not None or time.monotonic() < self.retry_at:
            return self.lib is not None
        self.retry_at = time.monotonic() + 30
        try:
            lib = ctypes.CDLL("libnvidia-ml.so.1")
            if lib.nvmlInit_v2() != 0:
                return False
            count = ctypes.c_uint()
            if lib.nvmlDeviceGetCount_v2(ctypes.byref(count)) != 0:
                return False
            handles = []
            for k in range(count.value):
                handle = ctypes.c_void_p()
                if lib.nvmlDeviceGetHandleByIndex_v2(k, ctypes.byref(handle)) == 0:
                    handles.append(handle)
        except (OSError, AttributeError):
            return False
        self.lib, self.handles = lib, handles
        return True

    def handle(self, index):
        if not self.start() or index >= len(self.handles):
            return None
        return self.handles[index]

    def error(self, code):
        self.lib.nvmlErrorString.restype = ctypes.c_char_p
        return (self.lib.nvmlErrorString(code) or b"error %d" % code).decode()

    def fan_count(self, handle):
        count = ctypes.c_uint()
        if self.lib.nvmlDeviceGetNumFans(handle, ctypes.byref(count)) != 0:
            return 0
        return count.value

    def default_fans(self, index):
        """Give GPU index's fans back to the card's own curve. "" or why not."""
        handle = self.handle(index)
        if handle is None:
            return "no NVML (the NVIDIA driver)"
        for k in range(self.fan_count(handle)):
            code = self.lib.nvmlDeviceSetDefaultFanSpeed_v2(handle, k)
            if code != 0:
                return self.error(code)
        return ""

    def temperature(self):
        if not self.start():
            return None
        temps = []
        for handle in self.handles:
            temp = ctypes.c_uint()
            if self.lib.nvmlDeviceGetTemperature(handle, 0, ctypes.byref(temp)) == 0:
                temps.append(float(temp.value))
        if not temps:
            self.lib = None  # start over next time: the driver may have reloaded
            return None
        return max(temps)


class Sensor:
    def __init__(self, name, spec, sysfs, nvidia):
        self.name = name
        self.spec = spec
        self.sysfs = sysfs
        self.nvidia = nvidia
        self.optional = bool(spec.get("optional"))
        self.offset = float(spec.get("offset", 0))
        self.path = None
        self.value = None          # smoothed, °C
        self.raw = None
        self.failed_since = None
        self.reported = False      # its failure has been logged

    def where(self):
        if self.spec.get("nvidia"):
            return "NVIDIA GPU (NVML)"
        return f"{self.spec['chip']} {self.spec.get('label') or self.spec.get('input')}"

    def locate(self):
        """The tempN_input file, found again if the device has moved."""
        if self.path and os.path.exists(self.path):
            return self.path
        self.path = None
        folder = find_chip(self.spec["chip"], self.sysfs)
        if not folder:
            return None
        if "input" in self.spec:
            path = os.path.join(folder, f"{self.spec['input']}_input")
            self.path = path if os.path.exists(path) else None
            return self.path
        for label in sorted(glob.glob(os.path.join(folder, "temp*_label"))):
            try:
                with open(label) as f:
                    if f.read().strip() == self.spec["label"]:
                        self.path = label[:-len("_label")] + "_input"
                        return self.path
            except OSError:
                pass
        return None

    def read_raw(self):
        """°C now, or None."""
        if self.spec.get("nvidia"):
            temp = self.nvidia.temperature()
        else:
            path = self.locate()
            try:
                temp = read_number(path) / 1000 if path else None
            except (OSError, ValueError):
                self.path, temp = None, None
        if temp is None or not -20 < temp < 150:
            return None
        return temp + self.offset

    def update(self, now, dt):
        self.raw = self.read_raw()
        if self.raw is None:
            if self.failed_since is None:
                self.failed_since = now
            return
        self.failed_since = None
        if self.value is None:
            self.value = self.raw
        else:
            # Rises are followed faster than falls, so a moment's idle doesn't
            # slow the fans that a load just sped up.
            seconds = RISE_SMOOTHING if self.raw > self.value else FALL_SMOOTHING
            weight = 1.0 if seconds <= 0 else min(1.0, dt / seconds)
            self.value += (self.raw - self.value) * weight

    def failed(self, now):
        """Whether it has been unreadable past the grace period."""
        return self.failed_since is not None and now - self.failed_since >= SENSOR_GRACE


class Fan:
    def __init__(self, name, spec, sysfs, calibration):
        self.name = name
        self.spec = spec
        self.sysfs = sysfs
        self.curves = spec["curves"]
        self.minimum = float(spec.get("min", 20))
        self.maximum = float(spec.get("max", 100))
        stops = calibration.get(name, {}).get("stops_below")
        # [(percent, rpm)] from --calibrate, highest first: to tell how fast
        # the BIOS is running it, since its speed register means nothing then.
        self.rpm_table = calibration.get(name, {}).get("rpm") or []
        if stops is not None:
            self.minimum = max(self.minimum, min(100.0, float(stops) + MIN_MARGIN))
        self.folder = None
        self.duty = None           # percent, as last set
        self.written_at = 0.0
        self.original = None       # (enable, pwm) before we took it
        self.spinning_seen = False
        self.stalled_since = None
        self.stalled = False
        self.reason = ""
        # Its pace: the curves' answer lag seconds late, followed up and down
        # at these rates. A panic, a failsafe or a stall (urgent) skips both.
        self.lag = float(spec.get("lag", 0))
        self.rise = float(spec.get("rise", RISE_PER_SECOND))
        self.fall = float(spec.get("fall", FALL_PER_SECOND))
        self.past = collections.deque()   # (time, percent, why): the curves' recent answers
        self.urgent = False
        if spec.get("chip") in CARD_DRIVERS:
            # A card's driver reports the speed it set, even on its own curve.
            self.mode_names = {**Fan.mode_names, AUTOMATIC: f"{spec['chip']} driver's curve"}
            self.estimates = False

    mode_names = {FULL: "full speed", MANUAL: "set by hand", AUTOMATIC: "BIOS curve"}
    estimates = True          # current_percent() guesses from the RPM when not set by hand

    def where(self):
        return f"{self.spec['chip']} pwm{self.spec['pwm']}"

    def problem(self):
        """Why it can't be controlled, or ""."""
        if not self.locate():
            return f"no {self.spec['chip']} sensor chip"
        if not os.path.exists(self.pwm_path("_enable")):
            return f"{self.spec['chip']} has no pwm{self.spec['pwm']}"
        return ""

    def locate(self):
        if self.folder and os.path.exists(self.pwm_path()):
            return self.folder
        self.folder = find_chip(self.spec["chip"], self.sysfs)
        return self.folder

    @property
    def scale(self):
        """The register's full-speed value: 255, or pwmN_max where the driver
        has one (nouveau counts 0-100)."""
        try:
            return read_number(self.pwm_path("_max")) if self.locate() else 255
        except (OSError, ValueError):
            return 255

    def register(self, percent):
        return round(percent * self.scale / 100)

    def floor(self):
        """The lowest percent its driver sets (nouveau's pwmN_min: it raises
        anything below to that), or 0."""
        try:
            return read_number(self.pwm_path("_min")) * 100 / self.scale if self.locate() else 0
        except (OSError, ValueError):
            return 0

    def pwm_path(self, suffix=""):
        return os.path.join(self.folder or "", f"pwm{self.spec['pwm']}{suffix}")

    def rpm(self):
        if not self.locate():
            return None
        try:
            return read_number(os.path.join(self.folder, f"fan{self.spec.get('fan', self.spec['pwm'])}_input"))
        except (OSError, ValueError):
            return None

    def mode(self):
        try:
            return read_number(self.pwm_path("_enable")) if self.locate() else None
        except (OSError, ValueError):
            return None

    def current_percent(self):
        """The speed it runs at, in percent. Under the BIOS's control the speed
        register isn't what the fan gets, so it is estimated from the RPM with
        the calibration (None without one)."""
        if self.estimates and self.mode() not in (MANUAL, None):
            return self.percent_for_rpm(self.rpm())
        try:
            return read_number(self.pwm_path()) * 100 / self.scale if self.locate() else None
        except (OSError, ValueError):
            return None

    def percent_for_rpm(self, rpm):
        table = sorted((float(p), float(r)) for p, r in self.rpm_table if r > 0)
        if rpm is None or len(table) < 2:
            return None
        if rpm <= table[0][1]:
            return table[0][0]
        for (p0, r0), (p1, r1) in zip(table, table[1:]):
            if rpm <= r1:
                return p0 + (p1 - p0) * (rpm - r0) / max(1.0, r1 - r0)
        return 100.0

    def target(self, sensors, now, panic):
        """(percent the curves ask for, why), lag seconds late. A panic, a
        failsafe or a stall is never late: self.urgent says it is one."""
        self.urgent = True
        if panic:
            return 100.0, panic
        wanted, why = 0.0, ""
        for sensor_name, points in self.curves.items():
            sensor = sensors[sensor_name]
            own = "chip" in self.spec and sensor.spec.get("chip") == self.spec["chip"]
            if sensor.failed(now) and (own or not sensor.optional):
                return float(FAILSAFE_PERCENT), f"{sensor_name} unreadable"
            if sensor.value is None:
                continue
            percent = curve(points, sensor.value)
            if percent >= wanted:
                wanted, why = percent, f"{sensor_name} {sensor.value:.0f}°C"
        if self.stalled:
            return 100.0, "stalled"
        self.urgent = False
        return self.trail(now, min(self.maximum, max(self.minimum, wanted)), why)

    def trail(self, now, percent, why):
        """The curves' answer as it was lag seconds ago: the newest one that
        old (at first, the oldest there is)."""
        if self.lag <= 0:
            return percent, why
        self.past.append((now, percent, why))
        while len(self.past) > 1 and self.past[1][0] <= now - self.lag:
            self.past.popleft()
        _, percent, why = self.past[0]
        return percent, f"{why}, {self.lag:g} s behind" if why else why

    def take(self):
        """Switch to manual control, remembering how it was."""
        if not self.locate():
            raise OSError(f"no {self.spec['chip']}")
        self.original = (read_number(self.pwm_path("_enable")), read_number(self.pwm_path()))
        if self.original[0] != MANUAL:
            write_number(self.pwm_path("_enable"), MANUAL)

    def set(self, percent, now):
        """Write percent if it changed (or is due a refresh); take the fan back
        if something switched it out of manual mode."""
        if not self.locate():
            return
        value, full = self.register(percent), self.scale
        mode = self.mode()
        # it87 reports a fan set by hand to 255 as "full speed" (mode 0) on
        # some chips: that is still ours, though leaving 255 needs manual mode.
        at_full = mode == FULL and self.duty is not None and self.register(self.duty) >= full
        if mode != MANUAL and not at_full:
            say(f"{self.name}: was switched to mode {mode}; taking it back")
            write_number(self.pwm_path("_enable"), MANUAL)
            self.written_at = 0.0
        elif at_full and value < full:
            write_number(self.pwm_path("_enable"), MANUAL)
        if self.duty is None or self.register(self.duty) != value or now - self.written_at >= REFRESH_SECONDS:
            write_number(self.pwm_path(), value)
            self.written_at = now
        self.duty = percent

    def restore(self):
        if self.original and self.locate():
            enable, pwm = self.original
            hand_back(self.pwm_path(), enable, pwm)

    def watch_stall(self, now):
        """Flag a fan that stopped turning though it should be."""
        rpm = self.rpm()
        if rpm is None:
            return
        if rpm > 0:
            self.spinning_seen = True
            if self.stalled:
                say(f"{self.name}: turning again ({rpm} RPM)")
            self.stalled_since, self.stalled = None, False
            return
        if not self.spinning_seen or (self.duty or 0) < self.minimum:
            return
        if self.stalled_since is None:
            self.stalled_since = now
        elif not self.stalled and now - self.stalled_since >= STALL_SECONDS:
            self.stalled = True
            say(f"{self.name}: 0 RPM for {STALL_SECONDS:.0f} s at {self.duty:.0f}%: stalled? Running it flat out")


class FanSpeedInfo(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint), ("fan", ctypes.c_uint), ("speed", ctypes.c_uint)]


class NvidiaFan(Fan):
    """An NVIDIA card's own fans, through NVML, all at one speed. Setting them
    needs root and a driver that allows it (GeForce cards do, from 520 on);
    when it can't, the fans are left to the card. The card's own curve takes
    them back when the controller stops (restore, or --restore)."""

    mode_names = {MANUAL: "set by hand", AUTOMATIC: "card's curve"}
    estimates = False

    def __init__(self, name, spec, nvidia):
        super().__init__(name, spec, "", {})
        self.nvidia = nvidia
        self.index = spec["nvidia"]
        self.count = 0
        self.broken = ""          # why it couldn't be set: then it stays the card's
        self.seen_manual = False  # the driver has reported it as set by hand

    def where(self):
        return f"NVIDIA GPU {self.index}"

    def problem(self):
        if self.broken:
            return self.broken
        if self.nvidia.handle(self.index) is None:
            return f"no {self.where()} (NVML, the NVIDIA driver's library, can't see it)"
        if not self.locate():
            return f"{self.where()} reports no fans"
        return ""

    def locate(self):
        handle = self.nvidia.handle(self.index)
        if handle is None or self.broken:
            return None
        if not self.count:
            self.count = self.nvidia.fan_count(handle)
            if not self.count:
                return None
            low, high = ctypes.c_uint(), ctypes.c_uint()
            if self.nvidia.lib.nvmlDeviceGetMinMaxFanSpeed(handle, ctypes.byref(low), ctypes.byref(high)) == 0:
                self.minimum = max(self.minimum, float(low.value))
                self.maximum = min(self.maximum, float(high.value))
        return handle

    def rpm(self):
        """The slowest of its fans, so one that stops shows."""
        handle = self.locate()
        if handle is None:
            return None
        speeds = []
        for k in range(self.count):
            info = FanSpeedInfo(ctypes.sizeof(FanSpeedInfo) | (1 << 24), k, 0)
            try:
                if self.nvidia.lib.nvmlDeviceGetFanSpeedRPM(handle, ctypes.byref(info)) == 0:
                    speeds.append(info.speed)
            except AttributeError:  # a driver before 555
                return None
        return min(speeds) if speeds else None

    def mode(self):
        handle = self.locate()
        policy = ctypes.c_uint()
        if handle is None or self.nvidia.lib.nvmlDeviceGetFanControlPolicy_v2(handle, 0, ctypes.byref(policy)) != 0:
            return None
        return MANUAL if policy.value == NVML_FAN_POLICY_MANUAL else AUTOMATIC

    def current_percent(self):
        handle = self.locate()
        speed = ctypes.c_uint()
        if handle is None or self.nvidia.lib.nvmlDeviceGetFanSpeed_v2(handle, 0, ctypes.byref(speed)) != 0:
            return None
        return float(speed.value)

    def target(self, sensors, now, panic):
        # Its sensor is the card's own: unreadable, even if "optional" for the
        # case fans, means the card isn't answering, so run it flat out.
        for sensor_name in self.curves:
            if sensors[sensor_name].failed(now):
                self.urgent = True
                return float(FAILSAFE_PERCENT), f"{sensor_name} unreadable"
        return super().target(sensors, now, panic)

    def take(self):
        pass  # nothing to remember: the card's own curve is where it goes back to

    def set(self, percent, now):
        handle = self.locate()
        if handle is None:
            return
        value = int(round(min(self.maximum, max(self.minimum, percent))))
        if self.seen_manual and self.mode() == AUTOMATIC:
            say(f"{self.name}: back on the card's own curve; taking it again")
            self.seen_manual, self.written_at = False, 0.0
        if self.duty is None or round(self.duty) != value or now - self.written_at >= REFRESH_SECONDS:
            for k in range(self.count):
                code = self.nvidia.lib.nvmlDeviceSetFanSpeed_v2(handle, k, value)
                if code != 0:
                    why = self.nvidia.error(code)
                    self.restore()
                    self.broken, self.duty = f"the driver won't set its speed: {why}", None
                    say(f"{self.name}: {self.broken}. Leaving it to the card's own curve")
                    return
            self.written_at = now
            self.seen_manual = self.seen_manual or self.mode() == MANUAL
        self.duty = percent

    def restore(self):
        if self.count and not self.broken:
            problem = self.nvidia.default_fans(self.index)
            if problem:
                say(f"{self.name}: couldn't give it back to the card: {problem}")


# ---------------------------------------------------------------------------
# The control loop

def notify(message):
    """Tell systemd (Type=notify): READY=1, WATCHDOG=1, STOPPING=1."""
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(message.encode(), address)
    except OSError:
        pass


def load_calibration():
    try:
        with open(CALIBRATION_FILE) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def build(sysfs):
    nvidia = Nvidia()
    sensors = {name: Sensor(name, spec, sysfs, nvidia) for name, spec in SENSORS.items()}
    calibration = load_calibration()
    fans = [NvidiaFan(name, spec, nvidia) if "nvidia" in spec else Fan(name, spec, sysfs, calibration)
            for name, spec in FANS.items()]
    return sensors, fans


def panic_reason(sensors, margin=0):
    for name, limit in PANIC.items():
        value = sensors[name].raw
        if value is not None and value >= limit - margin:
            return f"{name} {value:.0f}°C >= {limit}°C"
    return ""


class Panic:
    """Every fan flat out once a sensor reaches its PANIC line, until it is
    PANIC_RELEASE degrees under it and PANIC_HOLD seconds have passed, so a
    temperature sitting on the line doesn't flap the fans."""

    def __init__(self):
        self.reason, self.since = "", 0.0

    def update(self, sensors, now):
        tripped = panic_reason(sensors)
        if tripped and not self.reason:
            self.reason, self.since = tripped, now
            say(f"PANIC: {tripped}: every fan flat out")
        elif self.reason and not panic_reason(sensors, PANIC_RELEASE) and now - self.since >= PANIC_HOLD:
            say(f"panic over after {now - self.since:.0f} s: back to the curves")
            self.reason = ""
        return self.reason


def slew(current, target, dt, rise=None, fall=None):
    """current moved toward target by at most rise (up) or fall (down)
    percent a second."""
    if current is None:
        return target
    if target > current:
        return min(target, current + (RISE_PER_SECOND if rise is None else rise) * dt)
    return max(target, current - (FALL_PER_SECOND if fall is None else fall) * dt)


def save_state(fans):
    os.makedirs(STATE_DIR, exist_ok=True)
    state = {fan.name: {"chip": fan.spec["chip"], "pwm": fan.spec["pwm"],
                        "enable": fan.original[0], "value": fan.original[1]}
             for fan in fans if fan.original}
    path = os.path.join(STATE_DIR, "state.json")
    with open(path + ".new", "w") as f:
        json.dump(state, f)
    os.replace(path + ".new", path)


def write_status(sensors, fans, now):
    status = {"time": time.time(),
              "sensors": {s.name: s.value for s in sensors.values()},
              "fans": {fan.name: {"percent": fan.duty, "rpm": fan.rpm(), "reason": fan.reason}
                       for fan in fans}}
    path = os.path.join(STATE_DIR, "status.json")
    try:
        with open(path + ".new", "w") as f:
            json.dump(status, f)
        os.chmod(path + ".new", 0o644)
        os.replace(path + ".new", path)
    except OSError:
        pass


def take_lock():
    """An exclusive lock while the fans are under control: one controller at a time."""
    os.makedirs(STATE_DIR, exist_ok=True)
    handle = open(os.path.join(STATE_DIR, "lock"), "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fail(f"the fans are already under control (the {SERVICE} service?); stop it first: "
             f"sudo systemctl stop {SERVICE}")
    return handle


def run(sysfs, dry_run):
    sensors, fans = build(sysfs)
    stopping = []
    signal.signal(signal.SIGTERM, lambda *_: stopping.append(1))
    signal.signal(signal.SIGINT, lambda *_: stopping.append(1))
    lock = None
    if not dry_run:
        lock = take_lock()
        deadline = time.monotonic() + 30  # the sensor drivers may still be loading at boot
        while True:
            missing = [fan for fan in fans if "chip" in fan.spec and not fan.locate()]
            if not missing:
                break
            needed = sorted({fan.spec["chip"] for fan in missing if not fan.spec.get("optional")})
            if stopping or (needed and time.monotonic() > deadline):
                fail(f"no {', '.join(needed or sorted({f.spec['chip'] for f in missing}))} sensor chip: "
                     "the fans stay under the BIOS's control")
            if not needed and time.monotonic() > deadline:
                for fan in missing:
                    say(f"{fan.name}: no {fan.spec['chip']} (its driver isn't loaded?): left out, it is optional")
                fans = [fan for fan in fans if fan not in missing]
                break
            time.sleep(1)
    try:
        if not dry_run:
            for fan in fans:
                fan.take()
            save_state(fans)
            say("controlling " + ", ".join(f"{f.name} (min {f.minimum:.0f}%)" for f in fans))
        notify("READY=1")
        last = time.monotonic()
        last_print = 0.0
        panic_state = Panic()
        while not stopping:
            now = time.monotonic()
            dt, last = max(0.001, now - last), now
            for sensor in sensors.values():
                sensor.update(now, dt)
                if sensor.failed(now) and not sensor.reported:
                    sensor.reported = True
                    own = [fan.name for fan in fans if sensor.name in fan.curves
                           and "chip" in fan.spec and fan.spec["chip"] == sensor.spec.get("chip")]
                    if not sensor.optional:
                        then = f"; its fans run at {FAILSAFE_PERCENT}%"
                    elif own:
                        then = f"; {', '.join(own)}, on the same card, at {FAILSAFE_PERCENT}%"
                    else:
                        then = ""
                    say(f"{sensor.name} ({sensor.where()}): can't be read{then}")
                elif sensor.reported and sensor.failed_since is None:
                    sensor.reported = False
                    say(f"{sensor.name}: readable again")
            panic = panic_state.update(sensors, now)
            for fan in fans:
                target, fan.reason = fan.target(sensors, now, panic)
                rise = max(fan.rise, RISE_PER_SECOND) if fan.urgent else fan.rise
                duty = slew(fan.duty, target, dt, rise, fan.fall)
                if dry_run:
                    fan.duty = duty
                else:
                    fan.set(duty, now)
                    fan.watch_stall(now)
            if not dry_run:
                write_status(sensors, fans, now)
            if dry_run and now - last_print >= 5:
                last_print = now
                temps = "  ".join(f"{s.name} {s.value:.1f}" if s.value is not None else f"{s.name} ?"
                                  for s in sensors.values())
                say(f"[{temps}]  " + "  ".join(f"{fan.name} {fan.duty:.0f}% ({fan.reason})"
                                               for fan in fans))
            notify("WATCHDOG=1")
            time.sleep(max(0.05, INTERVAL - (time.monotonic() - now)))
    finally:
        notify("STOPPING=1")
        if not dry_run:
            for fan in fans:
                try:
                    fan.restore()
                except OSError as e:
                    say(f"{fan.name}: couldn't give it back to the BIOS: {e}")
            say("fans back under the BIOS's control" +
                (", and the card's" if any(isinstance(fan, NvidiaFan) for fan in fans) else ""))
        if lock:
            lock.close()


def restore(sysfs):
    """Put each fan back as it was before the controller took it (or, without
    a record, under the chip's automatic control)."""
    try:
        with open(os.path.join(STATE_DIR, "state.json")) as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    nvidia = Nvidia()
    for name, spec in FANS.items():
        if "nvidia" in spec:
            problem = nvidia.default_fans(spec["nvidia"])
            if problem:
                say(f"{name}: couldn't give it back to the card: {problem}")
            continue
        saved = state.get(name, {})
        folder = find_chip(spec["chip"], sysfs)
        if not folder:
            continue
        pwm = os.path.join(folder, f"pwm{spec['pwm']}")
        try:
            hand_back(pwm, saved.get("enable", AUTOMATIC), saved.get("value"))
        except OSError as e:
            say(f"{name}: {e}")
    say("fans back under the BIOS's control")


# ---------------------------------------------------------------------------
# Status, checks and calibration

def status(sysfs):
    sensors, fans = build(sysfs)
    now = time.monotonic()
    for sensor in sensors.values():
        sensor.update(now, 0)
        if sensor.raw is None:
            sensor.failed_since = now - SENSOR_GRACE  # show what the controller would do
    panic = panic_reason(sensors)
    print("Sensors")
    for sensor in sensors.values():
        value = f"{sensor.raw:5.1f} °C" if sensor.raw is not None else "  unreadable"
        print(f"  {sensor.name:<10} {value}   {sensor.where()}")
    try:
        with open(os.path.join(STATE_DIR, "status.json")) as f:
            live = json.load(f)
        if time.time() - live.get("time", 0) > 10:
            live = None
    except (OSError, ValueError):
        live = None
    print()
    print(f"  {'Fan':<10} {'RPM':>6}  {'now':>4}  {'curves':>6}  {'min':>4}  mode")
    for fan in fans:
        problem = fan.problem()
        if problem:
            print(f"  {fan.name:<10} ({problem})")
            continue
        target, why = fan.target(sensors, now, panic)
        rpm, current, mode = fan.rpm(), fan.current_percent(), fan.mode()
        shown = "?" if current is None else f"{'~' if mode != MANUAL and fan.estimates else ''}{current:.0f}%"
        print(f"  {fan.name:<10} {rpm if rpm is not None else '?':>6}  "
              f"{shown:>4}  {target:>5.0f}%  "
              f"{fan.minimum:>3.0f}%  {fan.mode_names.get(mode, mode)}   {why}")
    print()
    if live:
        print(f"The {SERVICE} service is controlling them.")
    elif any(fan.mode() == MANUAL for fan in fans if fan.locate()):
        print("Some are set by hand, but the controller isn't running.")
    else:
        print(f"The BIOS controls them (the {SERVICE} service isn't running).")
    if panic:
        print(f"PANIC: {panic}: every fan would run at 100%")


def check(sysfs, settings_path):
    problems = check_settings({name: globals()[name] for name in DEFAULTS})
    sensors, fans = build(sysfs)
    for sensor in sensors.values():
        if sensor.read_raw() is None:
            note = " (optional)" if sensor.optional else ""
            problems.append(f"sensor {sensor.name}{note}: can't read {sensor.where()}")
    for fan in fans:
        problem = fan.problem()
        if problem:
            note = " (optional)" if fan.spec.get("optional") else ""
            problems.append(f"fan {fan.name}{note}: {problem}")
    hard = [p for p in problems if "(optional)" not in p]
    for problem in problems:
        print(f"  {problem}")
    print(f"{settings_path}: " + ("ok" if not hard else f"{len(hard)} problem(s)"))
    return 0 if not hard else 1


def calibrate(sysfs, names):
    """Step each fan down from 100% and back up, and record where it stops."""
    sensors, fans = build(sysfs)
    if names:
        unknown = set(names) - {fan.name for fan in fans}
        if unknown:
            fail(f"no fan named {', '.join(sorted(unknown))} in FANS")
        fans = [fan for fan in fans if fan.name in names]
    for fan in fans:
        if isinstance(fan, NvidiaFan):
            say(f"{fan.name}: skipped: the driver knows the card's fan range")
    fans = [fan for fan in fans if not isinstance(fan, NvidiaFan)]
    lock = take_lock()
    stopping = []
    signal.signal(signal.SIGTERM, lambda *_: stopping.append(1))
    signal.signal(signal.SIGINT, lambda *_: stopping.append(1))
    results = load_calibration()

    def hold(fan, percent, seconds):
        """Run fan at percent for seconds; its RPM at the end. Stops early,
        and raises, if something gets too hot or the user interrupts."""
        write_number(fan.pwm_path(), fan.register(percent))
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(0.5)
            for sensor in sensors.values():
                sensor.update(time.monotonic(), 0.5)
            reason = panic_reason(sensors)
            hot = [s for s in sensors.values() if s.name == "cpu" and s.raw and s.raw >= 75]
            if reason or hot or stopping:
                raise RuntimeError(reason or (f"cpu {hot[0].raw:.0f}°C" if hot else "interrupted"))
        return fan.rpm() or 0

    try:
        for fan in fans:
            if not fan.locate():
                say(f"{fan.name}: no {fan.spec['chip']}: skipped")
                continue
            fan.take()
            say(f"{fan.name}: measuring (about 90 s)")
            try:
                top = hold(fan, 100, 8)
                if top == 0:
                    say(f"  {fan.name}: 0 RPM at 100%: nothing to measure (no fan, or no speed signal)")
                    results[fan.name] = {"max_rpm": 0}
                    continue
                table, stops_below = [(100, top)], None
                floor = fan.floor()
                for percent in (p for p in (80, 60, 50, 40, 35, 30, 25, 20, 15, 10, 5, 0) if p >= floor):
                    rpm = hold(fan, percent, 5)
                    table.append((percent, rpm))
                    if rpm == 0:
                        stops_below = table[-2][0]
                        break
                starts_at = None
                if stops_below is not None:
                    for percent in range(table[-1][0], 101, 5):
                        if hold(fan, percent, 5) > 0:
                            starts_at = percent
                            break
                say("  " + "  ".join(f"{p}%: {r}" for p, r in table))
                if stops_below is None:
                    lowest = f"{table[-1][0]}%, its driver's floor" if floor else "0%"
                    say(f"  {fan.name}: keeps turning down to {lowest} ({table[-1][1]} RPM)")
                else:
                    say(f"  {fan.name}: stops below {stops_below}%, starts again at {starts_at}%")
                results[fan.name] = {"max_rpm": top, "rpm": table,
                                     "stops_below": stops_below if stops_below is not None else 0,
                                     "starts_at": starts_at}
            finally:
                fan.restore()
    except RuntimeError as e:
        say(f"stopped: {e}; every fan is back under the BIOS's control")
        return 1
    finally:
        for fan in fans:
            try:
                fan.restore()
            except OSError:
                pass
        lock.close()
    os.makedirs(os.path.dirname(CALIBRATION_FILE), exist_ok=True)
    with open(CALIBRATION_FILE, "w") as f:
        json.dump(results, f, indent=1)
    say(f"saved to {CALIBRATION_FILE}: the controller keeps each fan {MIN_MARGIN}% above where it stopped.")
    say(f"Restart the controller to use it: sudo systemctl restart {SERVICE}")
    return 0


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Desktop-Aura's fan control.")
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--status", action="store_true", help="show each fan and what the curves ask for")
    what.add_argument("--dry-run", action="store_true", help="run the loop without setting anything")
    what.add_argument("--restore", action="store_true", help="give the fans back to the BIOS")
    what.add_argument("--calibrate", nargs="*", metavar="FAN", help="measure how slow each fan can turn")
    what.add_argument("--check", action="store_true", help="check the settings and hardware")
    parser.add_argument("--settings", metavar="FILE")
    parser.add_argument("--sysfs", metavar="DIR", default=HWMON, help=argparse.SUPPRESS)
    args = parser.parse_args()

    path = args.settings
    if not path:
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fans.settings.py")
        path = SETTINGS_FILE if os.path.exists(SETTINGS_FILE) else here
    values = copy.deepcopy(DEFAULTS)
    values.update(read_settings(path))
    globals().update(values)
    problems = check_settings(values)
    if problems and not args.check:
        fail(f"{path}:\n  " + "\n  ".join(problems))

    if args.status:
        status(args.sysfs)
    elif args.check:
        sys.exit(check(args.sysfs, path))
    elif args.restore:
        restore(args.sysfs)
    elif args.calibrate is not None:
        if os.geteuid() != 0 and args.sysfs == HWMON:
            fail("calibrating sets the fans: run it with sudo")
        sys.exit(calibrate(args.sysfs, args.calibrate))
    else:
        if not args.dry_run and os.geteuid() != 0 and args.sysfs == HWMON:
            fail("setting the fans needs root; --status and --dry-run don't")
        if not FANS:
            fail(f"{path} names no FANS")
        run(args.sysfs, args.dry_run)


if __name__ == "__main__":
    main()

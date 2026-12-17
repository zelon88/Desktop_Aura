#!/usr/bin/env python3
"""
fan-test.py: a stress test that shows Desktop-Aura's fan control at work.

It loads the CPU (matrix math on every thread) and the NVIDIA GPU (a CUDA
kernel of fused multiply-adds) in phases, and shows, full-screen in the
terminal, every temperature the fans follow, the speed the controller sets
each fan to, the RPM it gets, and why. Every second goes to a CSV in
~/.cache/desktop-aura/fan-test/, and a verdict comes at the end.

Phases (about 11 minutes; --quick runs a quarter of each):
  idle       where everything sits at rest
  CPU 25%    four threads busy: the CPU fans lift off their minimum
  CPU 100%   every thread: the CPU fans climb, the case fans join in
  CPU + GPU  everything at once
  GPU only   the CPU fans fall back, but the case fans hold for the GPU
  cool-down  the fans come down gently, without hunting

The GPU load is eased to hold the GPU at GPU_TARGET and the CPU load paused
at HOLD, under the panic lines, so every phase runs. The load stops at once if
any sensor reaches its STOP_AT line, if the fan service stops, or on q, Esc or
Ctrl+C. It runs as
your user; the Desktop-Aura-fans service does the fan control, and this only
watches it (/run/desktop-aura-fans/status.json) and the sensors.

With --watch it is a fan monitor instead: the same view, no load, no phases
and no log, for as long as it is open, whether the service runs or not.

Usage
  fans/fan-test.py               run it (waits for the fan service if it isn't running)
  fans/fan-test.py --quick       a 3-minute version
  fans/fan-test.py --no-gpu      CPU only
  fans/fan-test.py --watch       the fan monitor: no load
  --settings FILE                the fan settings (default: the service's)
"""

import argparse
import copy
import csv
import ctypes
import importlib.util
import math
import os
import select
import signal
import shutil
import subprocess
import sys
import termios
import time
import tty

HERE = os.path.dirname(os.path.abspath(__file__))

# Stop the load at these temperatures (°C), well before anything throttles.
STOP_AT = {"cpu": 90, "gpu": 88, "vrm": 105, "chipset": 90}
# Hold the CPU load below these: pause it at the first number, go on at the second.
HOLD = {"cpu": (86, 82)}
# Ease the GPU load to hold the GPU here, under its panic line, so every phase
# runs. A GPU's temperature follows its load within a second or two (a GTX
# 1660 Ti jumps 6-7°C), too fast to pause and resume, so the load is throttled
# smoothly instead: GPU_GAIN of load per °C, each second, and halved at GPU_CUT.
GPU_TARGET, GPU_CUT, GPU_GAIN = 83, 86, 0.02

PHASES = [
    # (title, seconds, CPU threads (None: all), GPU, what it shows)
    ("IDLE", 40, 0, False,
     "Everything at rest: the fans sit at their minimum, or wherever the curves put them at idle."),
    ("CPU 25%", 60, 4, False,
     "Four threads busy. The CPU fans should lift off their minimum as Tdie rises."),
    ("CPU 100%", 180, None, False,
     "Every thread on AVX2 matrix math. The CPU fans climb with Tdie, and the case fans join in "
     "once the CPU passes 50°C."),
    ("CPU + GPU", 150, None, True,
     "Everything at once. Each fan takes the highest speed any of its sensors asks for. "
     "Watch for the panic line."),
    ("GPU ONLY", 90, 0, True,
     "CPU off, GPU on. The CPU fans fall back, but the case fans hold up: they follow the GPU too, "
     "which the BIOS can't do."),
    ("COOL-DOWN", 120, 0, False,
     "Load off. Temperatures fall, and the fans follow them down gently (2% a second at most), "
     "without hunting."),
]

LOG_DIR = os.path.join(os.path.expanduser("~"), ".cache", "desktop-aura", "fan-test")
FPS = 12

# The Desktop-Aura palette (elecdex TRON)
ACCENT, STRONG, MUTED, DIM, LINE = (174, 202, 203), (211, 226, 227), (90, 105, 108), (64, 76, 80), (38, 44, 46)
DANGER, WARN, OK, INFO = (235, 71, 71), (239, 193, 57), (59, 206, 84), (95, 163, 242)
SPARK = "▁▂▃▄▅▆▇█"

BIG = {
    "0": ["█▀█", "█ █", "▀▀▀"], "1": ["▀█ ", " █ ", "▀▀▀"], "2": ["▀▀█", "█▀▀", "▀▀▀"],
    "3": ["▀▀█", " ▀█", "▀▀▀"], "4": ["█ █", "▀▀█", "  ▀"], "5": ["█▀▀", "▀▀█", "▀▀▀"],
    "6": ["█▀▀", "█▀█", "▀▀▀"], "7": ["▀▀█", "  █", "  ▀"], "8": ["█▀█", "█▀█", "▀▀▀"],
    "9": ["█▀█", "▀▀█", "▀▀▀"], ":": [" ", "▀", "▀"], " ": [" ", " ", " "], "-": ["   ", "▀▀▀", "   "],
    "%": ["▀ ▄▀", " ▄▀ ", "▀  ▀"], "°": ["█▀█", "▀▀▀", "   "],
}

# A two-bladed rotor, a quarter turn in four frames
ROTOR = [[" │ ", " ● ", " │ "], ["  ╱", " ● ", "╱  "], ["   ", "─●─", "   "], ["╲  ", " ● ", "  ╲"]]


# ---------------------------------------------------------------------------
# The GPU load: a CUDA kernel through the driver API (no toolkit needed)

PTX = r"""
.version 6.0
.target sm_52
.address_size 64

.visible .entry burn(.param .u64 out, .param .u32 iters)
{
    .reg .pred %p;
    .reg .b32 %r<7>;
    .reg .f32 %f<12>;
    .reg .b64 %rd<4>;

    ld.param.u64 %rd1, [out];
    ld.param.u32 %r1, [iters];
    mov.u32 %r2, %ctaid.x;
    mov.u32 %r3, %ntid.x;
    mov.u32 %r4, %tid.x;
    mad.lo.s32 %r5, %r2, %r3, %r4;
    cvt.rn.f32.s32 %f1, %r5;
    mov.f32 %f9, 0f3A800000;
    mul.f32 %f1, %f1, %f9;
    mov.f32 %f10, 0f3F7FFFFE;
    mov.f32 %f11, 0f3A83126F;
    add.f32 %f2, %f1, 0f3F800000;
    add.f32 %f3, %f1, 0f40000000;
    add.f32 %f4, %f1, 0f40400000;
    add.f32 %f5, %f1, 0f40800000;
    add.f32 %f6, %f1, 0f40A00000;
    add.f32 %f7, %f1, 0f40C00000;
    add.f32 %f8, %f1, 0f40E00000;
    mov.u32 %r6, 0;
LOOP:
    fma.rn.f32 %f1, %f1, %f10, %f11;
    fma.rn.f32 %f2, %f2, %f10, %f11;
    fma.rn.f32 %f3, %f3, %f10, %f11;
    fma.rn.f32 %f4, %f4, %f10, %f11;
    fma.rn.f32 %f5, %f5, %f10, %f11;
    fma.rn.f32 %f6, %f6, %f10, %f11;
    fma.rn.f32 %f7, %f7, %f10, %f11;
    fma.rn.f32 %f8, %f8, %f10, %f11;
    fma.rn.f32 %f1, %f1, %f10, %f11;
    fma.rn.f32 %f2, %f2, %f10, %f11;
    fma.rn.f32 %f3, %f3, %f10, %f11;
    fma.rn.f32 %f4, %f4, %f10, %f11;
    fma.rn.f32 %f5, %f5, %f10, %f11;
    fma.rn.f32 %f6, %f6, %f10, %f11;
    fma.rn.f32 %f7, %f7, %f10, %f11;
    fma.rn.f32 %f8, %f8, %f10, %f11;
    add.s32 %r6, %r6, 1;
    setp.lt.s32 %p, %r6, %r1;
    @%p bra LOOP;
    add.f32 %f1, %f1, %f2;
    add.f32 %f3, %f3, %f4;
    add.f32 %f5, %f5, %f6;
    add.f32 %f7, %f7, %f8;
    add.f32 %f1, %f1, %f3;
    add.f32 %f5, %f5, %f7;
    add.f32 %f1, %f1, %f5;
    mul.wide.s32 %rd2, %r5, 4;
    add.s64 %rd3, %rd1, %rd2;
    st.global.f32 [%rd3], %f1;
    ret;
}
"""


def die_with_parent():
    """Have the kernel kill this process if the one that started it goes away
    (SIGKILL: it may be paused, and a paused process doesn't act on SIGTERM)."""
    try:
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        pass


def gpu_burn(duty_file):
    """Run the CUDA kernel, each launch about 6 ms (so the desktop, drawn by
    the same GPU, still gets its turns), for the share of each 100 ms that
    duty_file says (0 to 1), until killed."""
    die_with_parent()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    cuda = ctypes.CDLL("libcuda.so.1")

    def check(result, what):
        if result != 0:
            sys.exit(f"gpu-burn: {what} failed ({result})")

    check(cuda.cuInit(0), "cuInit")
    device, ctx, module, function = ctypes.c_int(), ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    check(cuda.cuDeviceGet(ctypes.byref(device), 0), "cuDeviceGet")
    name = ctypes.create_string_buffer(100)
    cuda.cuDeviceGetName(name, 100, device)
    sms = ctypes.c_int()
    cuda.cuDeviceGetAttribute(ctypes.byref(sms), 16, device)  # MULTIPROCESSOR_COUNT
    check(cuda.cuCtxCreate_v2(ctypes.byref(ctx), 0, device), "cuCtxCreate")
    check(cuda.cuModuleLoadData(ctypes.byref(module), PTX.encode() + b"\0"), "cuModuleLoadData")
    check(cuda.cuModuleGetFunction(ctypes.byref(function), module, b"burn"), "cuModuleGetFunction")
    blocks, threads = max(1, sms.value) * 8, 256
    buffer = ctypes.c_uint64()
    check(cuda.cuMemAlloc_v2(ctypes.byref(buffer), blocks * threads * 4), "cuMemAlloc")
    iters = ctypes.c_uint32(500)
    args = (ctypes.c_void_p * 2)(ctypes.cast(ctypes.byref(buffer), ctypes.c_void_p),
                                 ctypes.cast(ctypes.byref(iters), ctypes.c_void_p))
    print(f"gpu-burn: {name.value.decode()}, {sms.value} SMs, {blocks}x{threads} threads", file=sys.stderr,
          flush=True)
    duty, read_at = 1.0, 0.0
    while True:
        window = time.perf_counter()
        if window - read_at >= 0.25:
            read_at = window
            try:
                with open(duty_file) as f:
                    duty = max(0.0, min(1.0, float(f.read())))
            except (OSError, ValueError, TypeError):
                duty = 1.0
        while time.perf_counter() - window < 0.1 * duty:
            start = time.perf_counter()
            check(cuda.cuLaunchKernel(function, blocks, 1, 1, threads, 1, 1, 0, None, args, None), "launch")
            check(cuda.cuCtxSynchronize(), "synchronize")
            took = time.perf_counter() - start
            if took > 0:  # aim for 6 ms a launch
                iters.value = max(50, min(2_000_000, int(iters.value * (0.006 / took) ** 0.5)))
        rest = 0.1 - (time.perf_counter() - window)
        if rest > 0:
            time.sleep(rest)


CPU_WORKER = """
import os, signal, ctypes, numpy as np
ctypes.CDLL(None).prctl(1, signal.SIGKILL)
os.nice(10)
a = np.random.default_rng().random((768, 768)); b = a.T.copy(); c = np.empty_like(a)
while True:
    np.matmul(a, b, out=c)
"""


class Load:
    """The CPU workers and the GPU burner, started and stopped as phases ask."""

    def __init__(self, log, dry=False):
        self.dry = dry
        self.paused = {"cpu": False, "gpu": False}
        self.pauses = {"cpu": 0, "gpu": 0}
        self.gpu_duty = 1.0
        self.duty_file = os.path.join(LOG_DIR, f".gpu-duty-{os.getpid()}")
        self.cpu = []
        self.gpu = None
        self.gpu_error = ""
        self.log = log

    def set(self, cpu_threads, gpu):
        if self.dry:
            return
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
        while len(self.cpu) > cpu_threads:
            self.cpu.pop().kill()
        while len(self.cpu) < cpu_threads:
            self.cpu.append(subprocess.Popen([sys.executable, "-I", "-c", CPU_WORKER], env=env,
                                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL))
        if gpu and (self.gpu is None or self.gpu.poll() is not None) and not self.gpu_error:
            self.write_duty(self.gpu_duty)
            self.gpu = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__),
                                         "--gpu-burn", self.duty_file],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=self.log)
        elif not gpu and self.gpu is not None:
            self.gpu.kill()
            self.gpu = None
        if not self.cpu:
            self.paused["cpu"] = False
        if self.gpu is None:
            self.paused["gpu"] = False

    def write_duty(self, duty):
        self.gpu_duty = duty
        try:
            with open(self.duty_file + ".new", "w") as f:
                f.write(f"{duty:.3f}")
            os.replace(self.duty_file + ".new", self.duty_file)
        except OSError:
            pass

    def regulate_gpu(self, temperature):
        """Ease the GPU load to hold GPU_TARGET. True when it first eases off."""
        if self.gpu is None or temperature is None:
            return False
        before = self.gpu_duty
        if temperature >= GPU_CUT:
            duty = before * 0.5
        else:
            duty = before + GPU_GAIN * (GPU_TARGET - temperature)
        duty = max(0.05, min(1.0, duty))
        if abs(duty - before) >= 0.005:
            self.write_duty(duty)
        return before >= 1.0 and duty < 1.0

    def hold(self, which, temperature):
        """Pause the CPU or GPU load above HOLD's first number, go on below its
        second. True when it has just paused."""
        if temperature is None or which not in HOLD:
            return False
        high, low = HOLD[which]
        processes = self.cpu if which == "cpu" else [self.gpu] if self.gpu else []
        if not processes:
            return False
        if not self.paused[which] and temperature >= high:
            for process in processes:
                process.send_signal(signal.SIGSTOP)
            self.paused[which] = True
            self.pauses[which] += 1
            return True
        if self.paused[which] and temperature <= low:
            for process in processes:
                process.send_signal(signal.SIGCONT)
            self.paused[which] = False
        return False

    def check_gpu(self):
        if self.gpu is not None and self.gpu.poll() is not None:
            self.gpu_error = f"the GPU load stopped (exit {self.gpu.returncode})"
            self.gpu = None
            return self.gpu_error
        return ""

    def stop(self):
        self.set(0, False)
        for path in (self.duty_file, self.duty_file + ".new"):
            try:
                os.remove(path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Readings

class Nvml:
    """GPU load, power, its own fan and clock, through NVML."""

    def __init__(self):
        self.handle = None
        try:
            self.lib = ctypes.CDLL("libnvidia-ml.so.1")
            if self.lib.nvmlInit_v2() == 0:
                handle = ctypes.c_void_p()
                if self.lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) == 0:
                    self.handle = handle
        except OSError:
            pass

    def read(self):
        if not self.handle:
            return {}
        class Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]
        util, value = Util(), ctypes.c_uint()
        out = {}
        if self.lib.nvmlDeviceGetUtilizationRates(self.handle, ctypes.byref(util)) == 0:
            out["util"] = util.gpu
        if self.lib.nvmlDeviceGetPowerUsage(self.handle, ctypes.byref(value)) == 0:
            out["watts"] = value.value / 1000
        if self.lib.nvmlDeviceGetFanSpeed(self.handle, ctypes.byref(value)) == 0:
            out["fan"] = value.value
        if self.lib.nvmlDeviceGetClockInfo(self.handle, 0, ctypes.byref(value)) == 0:
            out["mhz"] = value.value
        return out


class CpuUse:
    def __init__(self):
        self.last = self.sample()

    @staticmethod
    def sample():
        cores = {}
        with open("/proc/stat") as f:
            for line in f:
                if line.startswith("cpu") and line[3].isdigit():
                    name, *numbers = line.split()
                    numbers = [int(n) for n in numbers]
                    cores[name] = (sum(numbers), numbers[3] + numbers[4])
        return cores

    def read(self):
        now = self.sample()
        busy = []
        for name in sorted(now, key=lambda n: int(n[3:])):
            total, idle = now[name]
            total0, idle0 = self.last.get(name, (total, idle))
            busy.append(0.0 if total == total0 else 100 * (1 - (idle - idle0) / (total - total0)))
        self.last = now
        return busy


def cpu_mhz():
    values = []
    for path in os.listdir("/sys/devices/system/cpu"):
        try:
            with open(f"/sys/devices/system/cpu/{path}/cpufreq/scaling_cur_freq") as f:
                values.append(int(f.read()) / 1000)
        except (OSError, ValueError):
            pass
    return sum(values) / len(values) if values else None


def load_aura_fans(settings):
    spec = importlib.util.spec_from_file_location("aura_fans", os.path.join(HERE, "aura-fans.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = settings or (module.SETTINGS_FILE if os.path.exists(module.SETTINGS_FILE)
                        else os.path.join(HERE, "fans.settings.py"))
    values = copy.deepcopy(module.DEFAULTS)
    values.update(module.read_settings(path))
    vars(module).update(values)
    return module, path


def controller_status(af):
    try:
        import json
        with open(os.path.join(af.STATE_DIR, "status.json")) as f:
            status = json.load(f)
        if time.time() - status.get("time", 0) <= 10:
            return status
    except (OSError, ValueError):
        pass
    return None


# ---------------------------------------------------------------------------
# Drawing

def fg(color):
    return "\033[38;2;%d;%d;%dm" % color


def bold(text):
    return f"\033[1m{text}\033[22m"


RESET = "\033[0m"


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def heat(fraction):
    """accent -> ok -> warn -> danger as fraction goes 0 -> 1."""
    if fraction < 0.5:
        return mix(ACCENT, OK, fraction / 0.5)
    if fraction < 0.8:
        return mix(OK, WARN, (fraction - 0.5) / 0.3)
    return mix(WARN, DANGER, (fraction - 0.8) / 0.2)


class Line:
    """A line of colored text that knows its visible width."""

    def __init__(self):
        self.parts, self.width = [], 0

    def add(self, text, color=None):
        self.parts.append((fg(color) if color else "") + text + (RESET if color else ""))
        self.width += len(text)
        return self

    def join(self, other):
        self.parts.extend(other.parts)
        self.width += other.width
        return self

    def pad(self, width):
        if self.width < width:
            self.parts.append(" " * (width - self.width))
            self.width = width
        return self

    def __str__(self):
        return "".join(self.parts)


def big(text, color):
    rows = ["", "", ""]
    for ch in text:
        glyph = BIG.get(ch, BIG[" "])
        for k in range(3):
            rows[k] += glyph[k] + " "
    return [Line().add(row, color) for row in rows]


def spark(values, width, low, high):
    values = values[-width:]
    out = ""
    for v in values:
        if v is None:
            out += " "
        else:
            k = int((v - low) / max(1e-9, high - low) * (len(SPARK) - 1) + 0.5)
            out += SPARK[max(0, min(len(SPARK) - 1, k))]
    return out.rjust(width)


def bar(fraction, width, color, marks=()):
    """A bar of width cells, filled to fraction, with marks [(fraction, char, color)]."""
    cells = [("█", color) if k < round(fraction * width) else ("░", LINE) for k in range(width)]
    for where, char, mark_color in marks:
        k = max(0, min(width - 1, round(where * width) - (1 if where >= 1 else 0)))
        cells[k] = (char, mark_color)
    line = Line()
    for char, color in cells:
        line.add(char, color)
    return line


def wrap(text, width):
    lines, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line] if line else lines


# ---------------------------------------------------------------------------

class Show:
    def __init__(self, args):
        self.watch = args.watch      # the fan monitor: no load, no phases, no log
        self.af, self.settings_path = load_aura_fans(args.settings)
        self.sensors, self.fans = self.af.build(self.af.HWMON)
        self.nvml = Nvml()
        self.cpu_use = CpuUse()
        scale = 0.25 if args.quick else 1.0
        self.phases = [] if self.watch else [(t, max(10, round(s * scale)), c, g and not args.no_gpu, d)
                                             for t, s, c, g, d in PHASES]
        self.threads = os.cpu_count() or 4
        if self.watch:
            self.csv_path, self.log_file = None, open(os.devnull, "w")
        else:
            os.makedirs(LOG_DIR, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            self.csv_path = os.path.join(LOG_DIR, f"{stamp}.csv")
            self.log_file = open(os.path.join(LOG_DIR, f"{stamp}.log"), "w")
        self.load = Load(self.log_file, dry=args.dry or self.watch)
        self.fan_now = {}           # fan: (percent, rpm, reason), each second
        self.card_fan = any(isinstance(f, self.af.NvidiaFan) for f in self.fans)
        self.history = {name: [] for name in list(self.sensors) + [f.name for f in self.fans]}
        self.duty_history = {f.name: [] for f in self.fans}
        self.events = []
        self.reasons = {}
        self.pending = {}           # fan: (driver, samples it has held)
        self.eased = False          # the GPU load has been eased off to hold GPU_TARGET
        self.panic = ""
        self.samples = []          # (t, phase, {sensor: raw}, {fan: (percent, rpm, reason)})
        self.stopped = ""          # why the load was stopped early
        self.started = None
        self.phase_index = -1
        self.phase_start = 0.0
        self.peaks = {}
        self.max_rpm = {f.name: max([r for _, r in f.rpm_table] or [3000]) for f in self.fans}
        self.gpu = {}
        self.busy = []
        self.mhz = None
        self.status = None

    def event(self, text, color=ACCENT):
        if self.watch:
            stamp = time.strftime("%H:%M")
        else:
            stamp = "--:--" if self.started is None else time.strftime("%M:%S", time.gmtime(time.monotonic() - self.started))
        self.events.append((stamp, text, color))
        print(f"{stamp} {text}", file=self.log_file, flush=True)

    # -- the test --------------------------------------------------------

    @property
    def live(self):
        """Past the wait for the service: peaks and events count."""
        return self.watch or self.phase_index >= 0

    def sample(self, now, dt):
        for sensor in self.sensors.values():
            sensor.update(now, dt)
        self.status = controller_status(self.af)
        self.gpu = self.nvml.read()
        self.busy = self.cpu_use.read()
        self.mhz = cpu_mhz()
        raw = {name: s.raw for name, s in self.sensors.items()}
        fans = {}
        for fan in self.fans:
            live = (self.status or {}).get("fans", {}).get(fan.name)
            if live is not None:
                fans[fan.name] = (live.get("percent"), fan.rpm(), live.get("reason", ""))
            else:  # the monitor, with the service stopped: what the BIOS or the card runs it at
                mode = fan.mode()
                fans[fan.name] = (fan.current_percent(), fan.rpm(),
                                  "" if mode is None else f"the {fan.mode_names.get(mode, mode)}")
        self.fan_now = fans
        for name, value in raw.items():
            self.history[name].append(value)
            if value is not None and self.live:
                self.peaks[name] = max(self.peaks.get(name, value), value)
        for name, (percent, rpm, reason) in fans.items():
            self.history[name].append(rpm)
            self.duty_history[name].append(percent)
            if self.status is not None:
                self.watch_reason(name, reason)
        if 0 <= self.phase_index < len(self.phases):  # not once the test is over and the results show
            self.samples.append((now - self.started, self.phases[self.phase_index][0], raw, fans))
            self.write_csv(now - self.started, raw, fans)

    def watch_reason(self, name, reason):
        old = self.reasons.get(name)
        self.reasons[name] = reason
        if ">=" in reason:
            if not self.panic:
                self.panic = reason
                self.event(f"PANIC  {reason}: every fan flat out", DANGER)
            return
        if self.panic and old and ">=" in old and all(">=" not in r for r in self.reasons.values()):
            self.event(f"panic over: back to the curves", OK)
            self.panic = ""
        if "unreadable" in reason or "stalled" in reason:
            if reason != old:
                self.event(f"{name}: {reason}", WARN)
            return
        # Which sensor drives the fan: reported once it has held for 5 s, so
        # two sensors asking about the same speed don't flicker.
        driver = reason.split(" ")[0] if reason else ""
        shown = self.pending.get(name, ("", 0, ""))
        if driver == shown[0]:
            self.pending[name] = (driver, shown[1] + 1, shown[2])
        else:
            self.pending[name] = (driver, 1, shown[2])
        driver, held, announced = self.pending[name]
        if driver and held == 5 and driver != announced:
            if announced and self.live:
                self.event(f"{name} now follows the {driver.upper()} ({reason.split(' ', 1)[1]})", INFO)
            self.pending[name] = (driver, held, driver)

    def write_csv(self, t, raw, fans):
        new = not os.path.exists(self.csv_path)
        with open(self.csv_path, "a", newline="") as f:
            out = csv.writer(f)
            if new:
                out.writerow(["seconds", "phase"] + list(raw) +
                             [f"{n}_{k}" for n in fans for k in ("percent", "rpm", "reason")] +
                             ["cpu_busy", "cpu_mhz", "gpu_util", "gpu_watts", "gpu_own_fan"])
            row = [f"{t:.1f}", self.phases[self.phase_index][0]]
            row += ["" if v is None else f"{v:.1f}" for v in raw.values()]
            for percent, rpm, reason in fans.values():
                row += ["" if percent is None else f"{percent:.1f}", "" if rpm is None else rpm, reason]
            busy = sum(self.busy) / len(self.busy) if self.busy else 0
            row += [f"{busy:.0f}", f"{self.mhz or 0:.0f}", self.gpu.get("util", ""),
                    f"{self.gpu['watts']:.0f}" if "watts" in self.gpu else "", self.gpu.get("fan", "")]
            out.writerow(row)

    def safety(self):
        for name, limit in STOP_AT.items():
            sensor = self.sensors.get(name)
            if sensor and sensor.raw is not None and sensor.raw >= limit:
                return f"{name} reached {sensor.raw:.0f}°C (the stop line is {limit}°C)"
        if self.status is None:
            return "the fan service stopped: the BIOS has the fans"
        return ""

    def next_phase(self, now):
        self.phase_index += 1
        self.phase_start = now
        if self.phase_index >= len(self.phases):
            return False
        title, seconds, threads, gpu, _ = self.phases[self.phase_index]
        if self.stopped:
            threads, gpu = 0, False
        threads = self.threads if threads is None else threads
        self.load.set(threads, gpu)
        what = []
        if threads:
            what.append(f"{threads} CPU thread{'s' * (threads > 1)}")
        if gpu:
            what.append("the GPU")
        self.event(f"▶ {title}: " + (" + ".join(what) if what else "no load"), STRONG)
        return True

    # -- drawing ---------------------------------------------------------

    def frame(self, now, width, height):
        lines = []
        tick = now
        # Title
        elapsed = 0 if self.started is None else now - self.started
        title = Line().add(" ⬡ ", ACCENT).add("DESKTOP-AURA", STRONG).add("  ·  ", DIM)
        title.add("FAN MONITOR" if self.watch else "FAN TEST", ACCENT)
        right = f"{time.strftime('%H:%M:%S', time.gmtime(elapsed))} {'open' if self.watch else 'elapsed'}  ·  q quits "
        lines.append(title.pad(width - len(right)).add(right, MUTED))
        # Timeline (the monitor: who sets the fans)
        total = sum(p[1] for p in self.phases)
        line = Line().add(" ")
        inner = width - 2
        if self.watch:
            if self.status is not None:
                line.add("● ", OK).add(f"the Desktop-Aura-fans service sets {len(self.fans)} fans", STRONG)
                line.add(f"  ·  {self.settings_path}", MUTED)
            else:
                line.add("○ ", WARN).add("the BIOS" + (" and the card set" if self.card_fan else " sets") + " the fans", STRONG)
                line.add("  ·  the Desktop-Aura-fans service isn't running", MUTED)
        for k, (t, seconds, *_rest) in enumerate(self.phases):
            cells = max(len(t) + 2, round(seconds / total * inner))
            if k == len(self.phases) - 1:
                cells = max(1, inner - line.width + 1)
            label = f" {t} ".center(cells, "─")
            if k < self.phase_index:
                line.add(label, MUTED)
            elif k == self.phase_index:
                done = int((now - self.phase_start) / seconds * cells)
                line.add(label[:done], STRONG).add(label[done:], ACCENT)
            else:
                line.add(label, DIM)
        lines.append(line)
        lines.append(Line())

        # Big readouts
        cpu = self.sensors.get("cpu")
        gpu = self.sensors.get("gpu")
        def temp_text(sensor):
            return f"{sensor.raw:.0f}°" if sensor and sensor.raw is not None else "--"
        def temp_color(name, sensor):
            limit = self.af.PANIC.get(name, 90)
            return heat(((sensor.raw or 30) - 30) / max(1, limit - 30)) if sensor else MUTED
        total_rpm = sum((f.rpm() or 0) for f in self.fans)
        if self.watch:
            countdown, phase_title = time.strftime("%H:%M"), "TIME"
        elif self.phase_index < 0:
            countdown, phase_title = "--:--", "WAITING"
        elif self.phase_index >= len(self.phases):
            countdown, phase_title = "00:00", "DONE"
        else:
            left = max(0, self.phases[self.phase_index][1] - (now - self.phase_start))
            countdown, phase_title = time.strftime("%M:%S", time.gmtime(left)), self.phases[self.phase_index][0]
        blocks = [("CPU  Tdie", big(temp_text(cpu), temp_color("cpu", cpu))),
                  ("GPU", big(temp_text(gpu), temp_color("gpu", gpu))),
                  ("ALL FANS  RPM", big(f"{total_rpm}", STRONG)),
                  (phase_title, big(countdown, ACCENT))]
        column = max(22, (width - 2) // len(blocks))
        for row in range(3):
            line = Line().add(" ")
            for k, (_, glyph) in enumerate(blocks):
                line.join(glyph[row]).pad(1 + column * (k + 1))
            lines.append(line)
        line = Line().add(" ")
        for k, (label, _) in enumerate(blocks):
            line.add(label, MUTED).pad(1 + column * (k + 1))
        lines.append(line)
        if self.panic and int(tick * 2) % 2 == 0:
            lines.append(Line().add(f" ▲ PANIC  {self.panic}: every fan at 100% ".center(width, "━"), DANGER))
        elif self.stopped:
            lines.append(Line().add(f" ■ LOAD STOPPED: {self.stopped} ".center(width, "━"), WARN))
        else:
            lines.append(Line())

        # Temperatures
        lines.append(Line().add(" TEMPERATURES ", ACCENT).add("─" * (width - 15), LINE))
        spark_width = max(10, min(60, width - 72))
        for name, sensor in self.sensors.items():
            limit = self.af.PANIC.get(name, 100)
            value = sensor.raw
            color = heat(((value or 30) - 30) / max(1, limit - 30))
            line = Line().add(f"  {name.upper():<8}", ACCENT)
            line.add(f"{value:5.1f}°C" if value is not None else "   --  ", STRONG if value is not None else MUTED)
            line.add("  ")
            fraction = 0 if value is None else (value - 25) / max(1, limit - 25)
            line.join(bar(fraction, 28, color, [(1.0, "┃", DANGER)]))
            line.add(f" {limit}°C panic", DIM).pad(62)
            peak = self.peaks.get(name)
            line.add(f"peak {peak:3.0f}°   " if peak is not None else " " * 12, MUTED)
            line.add(spark(self.history[name], spark_width, 25, limit), color)
            lines.append(line)
        lines.append(Line())

        # Fans
        lines.append(Line().add(" FANS ", ACCENT).add("─" * (width - 7), LINE))
        for fan in self.fans:
            percent, _, reason = self.fan_now.get(fan.name, (None, None, ""))
            rpm = fan.rpm() or 0
            # The rotor turns in proportion to the RPM
            turns = getattr(fan, "_angle", 0.0) + rpm / 260 / FPS
            fan._angle = turns
            rotor = ROTOR[int(turns) % 4]
            duty_color = heat(((percent or 0) - 20) / 80)
            rotor_color = mix(DIM, duty_color, 0.4 + 0.6 * min(1, rpm / max(1, self.max_rpm[fan.name])))
            for row in range(3):
                line = Line().add("   ").add(rotor[row], rotor_color).add("   ")
                if row == 0:
                    line.add(f"{fan.name:<10}", STRONG).add(f"{rpm:>5} RPM  ", ACCENT)
                    # the minimum, marked where the bar hasn't reached
                    marks = [(fan.minimum / 100, "┃", MUTED)] if (percent or 0) < fan.minimum else []
                    line.join(bar((percent or 0) / 100, 30, duty_color, marks))
                    line.add(f" {percent:5.1f}%" if percent is not None else "    --", STRONG)
                    driver = reason or "—"
                    color = DANGER if ">=" in driver else WARN if ("unread" in driver or "stall" in driver) else INFO
                    line.add("   follows ", MUTED).add(driver, color)
                elif row == 1:
                    line.add(" " * 21)
                    line.add(spark(self.duty_history[fan.name], 30, 0, 100), duty_color)
                    line.add("  speed set", DIM)
                elif row == 2:
                    line.add(" " * 21)
                    line.add(spark(self.history[fan.name], 30, 0, self.max_rpm[fan.name]), ACCENT)
                    line.add(f"  RPM (max {self.max_rpm[fan.name]})", DIM)
                lines.append(line)
        lines.append(Line())

        # Load
        lines.append(Line().add(" LOAD ", ACCENT).add("─" * (width - 7), LINE))
        line = Line().add("  CPU  ", ACCENT)
        for busy in self.busy:
            line.add(SPARK[min(7, int(busy / 100 * 7.99))], heat(busy / 100))
        average = sum(self.busy) / len(self.busy) if self.busy else 0
        line.add(f"  {average:3.0f}% of {len(self.busy)} threads", STRONG)
        if self.mhz:
            line.add(f"  ·  {self.mhz / 1000:.2f} GHz", MUTED)
        if self.load.paused["cpu"]:
            line.add("  HELD", WARN)
        line.add("      GPU  ", ACCENT)
        if self.gpu:
            line.add(f"{self.gpu.get('util', 0):3d}%", STRONG)
            if "watts" in self.gpu:
                line.add(f"  ·  {self.gpu['watts']:.0f} W", MUTED)
            if "mhz" in self.gpu:
                line.add(f"  ·  {self.gpu['mhz']} MHz", MUTED)
            if "fan" in self.gpu and not self.card_fan:
                line.add(f"  ·  its own fan {self.gpu['fan']}%", MUTED)
            if self.load.gpu is not None and self.load.gpu_duty < 1.0:
                line.add(f"  ·  LOAD EASED to {self.load.gpu_duty:.0%} to hold {GPU_TARGET}°C", WARN)
        else:
            line.add("no NVML", MUTED)
        lines.append(line)
        lines.append(Line())

        # What this phase shows, and events
        if 0 <= self.phase_index < len(self.phases):
            for text in wrap(self.phases[self.phase_index][4], width - 4)[:2]:
                lines.append(Line().add("  " + text, STRONG))
        elif self.watch:
            lines.append(Line().add("  Live, no load: `aura fans test` runs the stress test.", MUTED))
        elif self.phase_index < 0:
            lines.append(Line().add("  Waiting for the Desktop-Aura-fans service: sudo systemctl start Desktop-Aura-fans",
                                    WARN))
        lines.append(Line())
        lines.append(Line().add(" EVENTS ", ACCENT).add("─" * (width - 9), LINE))
        room = max(1, height - len(lines) - 1)
        for stamp, text, color in self.events[-room:]:
            lines.append(Line().add(f"  {stamp}  ", DIM).add(text[:width - 12], color))
        lines.append(Line().add("  Also watch the keyboard's meters, the case lights and elecdex.", DIM)
                     if len(lines) < height else Line())
        return lines[:height]

    def summary_lines(self, width):
        out = [Line().add(" RESULTS ", ACCENT).add("─" * (width - 10), LINE)]
        if not self.samples:
            return out + [Line().add("  no samples", MUTED)]
        idle = [s for s in self.samples if s[1] == self.phases[0][0]]
        loaded = [s for s in self.samples if s[1] in ("CPU 100%", "CPU + GPU")]
        verdicts = []
        for fan in self.fans:
            def values(rows, k):
                return [r[3][fan.name][k] for r in rows if r[3][fan.name][k] is not None]

            def asked(rows):
                """What the fan's curves asked for, row by row, from the temperatures then."""
                out = []
                for row in rows:
                    wants = [self.af.curve(points, row[2][name]) for name, points in fan.curves.items()
                             if row[2].get(name) is not None]
                    if wants:
                        out.append(min(fan.maximum, max(fan.minimum, max(wants))))
                return out
            idle_duty, load_duty = values(idle, 0), values(loaded, 0)
            idle_rpm, load_rpm = values(idle, 1), values(loaded, 1)
            all_duty = values(self.samples, 0)
            low = min(all_duty) if all_duty else 0
            high = max(all_duty) if all_duty else 0
            idle_ask, load_ask = asked(idle), asked(loaded)
            # The load only reaches some sensors (the chipset barely warms, and
            # the GTX 670 gets none of it): a fan whose curves never asked for
            # more had nothing to follow, so it passes as long as it held.
            called = bool(idle_ask and load_ask and max(load_ask) >= sum(idle_ask) / len(idle_ask) + 10)
            rose = bool(load_duty and idle_duty and max(load_duty) >= (sum(idle_duty) / len(idle_duty)) + 10)
            followed = bool(load_rpm and idle_rpm and max(load_rpm) > max(idle_rpm) * 1.1)
            ok = (rose and followed) if called else True
            verdicts.append(ok)
            mark, color = ("  ✔ ", OK) if ok and called else ("  – ", MUTED) if ok else ("  ✖ ", DANGER)
            line = Line().add(mark, color).add(f"{fan.name:<10}", STRONG)
            line.add(f"speed {low:3.0f}% → {high:3.0f}%   ", ACCENT)
            line.add(f"RPM {min(values(self.samples, 1) or [0]):>5} → {max(values(self.samples, 1) or [0]):>5}", ACCENT)
            if not called:
                peaks = ", ".join(f"{name} {max(r[2][name] for r in loaded if r[2].get(name) is not None):.0f}°C"
                                  for name in fan.curves
                                  if any(r[2].get(name) is not None for r in loaded))
                why = f"   the load didn't warm what it follows ({peaks or 'no readings'}): nothing to follow"
            elif ok:
                why = "   rose with the load and the RPM followed"
            else:
                why = "   didn't rise with the load" if not rose else "   the RPM didn't follow the speed"
            line.add(why, MUTED)
            out.append(line)
        peaks = "   ".join(f"{name} {value:.0f}°C" for name, value in self.peaks.items())
        out.append(Line().add("  peaks:  " + peaks, MUTED))
        out.append(Line().add(f"  log: {self.csv_path}", DIM))
        good = all(verdicts) and not self.stopped
        out.append(Line().add("  FAN CONTROL WORKS: every fan followed its curves." if good else
                              f"  CHECK: {self.stopped or 'a fan did not follow its curves'}", OK if good else WARN))
        return out


def run(args):
    show = Show(args)
    out = sys.stdout
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd) if os.isatty(fd) else None
    quitting = []
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda *_: quitting.append(1))
    out.write(f"\033]0;Desktop-Aura fan {'monitor' if show.watch else 'test'}\007\033[?1049h\033[?25l")
    if saved:
        tty.setcbreak(fd)
    last_sample = 0.0
    finished = False
    try:
        while not quitting:
            now = time.monotonic()
            if now - last_sample >= 1.0:
                show.sample(now, now - last_sample if last_sample else 1.0)
                last_sample = now
                if show.watch:
                    if show.started is None:
                        show.started, show.served = now, show.status is not None
                        show.event("watching: " + ("the fan service is running" if show.served
                                                   else "the BIOS has the fans (the fan service isn't running)"),
                                   OK if show.served else WARN)
                    elif show.served != (show.status is not None):
                        show.served = show.status is not None
                        show.event("the fan service started" if show.served else
                                   "the fan service stopped: the BIOS has the fans", OK if show.served else WARN)
                elif show.phase_index < 0 and show.status is not None:
                    show.started = now
                    show.event(f"the fan service is running ({show.settings_path})", OK)
                    show.next_phase(now)
                elif 0 <= show.phase_index < len(show.phases):
                    gpu_sensor = show.sensors.get("gpu")
                    if show.load.regulate_gpu(gpu_sensor.raw if gpu_sensor else None) and not show.eased:
                        show.eased = True
                        show.event(f"GPU at {GPU_TARGET}°C: easing its load to hold it there, under the "
                                   f"{show.af.PANIC.get('gpu', '?')}°C panic line", WARN)
                    for which in ("cpu",):
                        sensor = show.sensors.get(which)
                        if show.load.hold(which, sensor.raw if sensor else None) and show.load.pauses[which] == 1:
                            high, low = HOLD[which]
                            show.event(f"{which.upper()} at {high}°C: pausing its load until {low}°C, to stay under "
                                       f"the {show.af.PANIC.get(which, '?')}°C panic line", WARN)
                    problem = show.load.check_gpu()
                    if problem:
                        show.event(problem + " (see the .log next to the CSV)", WARN)
                    if not show.stopped:
                        reason = show.safety()
                        if reason:
                            show.stopped = reason
                            show.load.set(0, False)
                            show.event(f"LOAD STOPPED: {reason}", WARN)
                            # straight to the cool-down
                            show.phase_index = len(show.phases) - 2
                            show.next_phase(now)
                    if now - show.phase_start >= show.phases[show.phase_index][1]:
                        if not show.next_phase(now):
                            show.load.stop()
                            finished = True
                            show.event("done", OK)
            width, height = shutil.get_terminal_size((160, 50))
            lines = show.frame(now, width, height - (0 if not finished else 0))
            if finished:
                summary = show.summary_lines(width)
                lines = lines[:max(0, height - len(summary))] + summary
            out.write("\033[H" + "\n".join(str(line) + "\033[K" for line in lines) + "\033[J")
            out.flush()
            if saved and select.select([sys.stdin], [], [], 1 / FPS)[0]:
                key = os.read(fd, 16)
                if key in (b"q", b"Q", b"\x1b", b"\x03"):
                    break
            elif not saved:
                time.sleep(1 / FPS)
    finally:
        show.load.stop()
        out.write("\033[?25h\033[?1049l")
        out.flush()
        if saved:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        if not show.watch:
            for line in show.summary_lines(shutil.get_terminal_size((160, 50)).columns):
                print(line)
        print(RESET, end="")
        show.log_file.close()


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="A stress test that shows the fan control at work.")
    parser.add_argument("--quick", action="store_true", help="a 3-minute version")
    parser.add_argument("--no-gpu", action="store_true", help="CPU load only")
    parser.add_argument("--watch", action="store_true", help="the fan monitor: the same view, no load")
    parser.add_argument("--settings", metavar="FILE", help="the fan settings (default: the service's)")
    parser.add_argument("--gpu-burn", metavar="DUTY_FILE", help=argparse.SUPPRESS)
    parser.add_argument("--dry", action="store_true", help=argparse.SUPPRESS)  # no load: to test the display
    args = parser.parse_args()
    if args.gpu_burn:
        gpu_burn(args.gpu_burn)
        return
    run(args)


if __name__ == "__main__":
    main()

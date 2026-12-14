#!/usr/bin/env python3
"""
ckb-monitor.py: live system meters on a Corsair keyboard, drawn by ckb-next's
Pipe animation.

Meters
  Each meter is a bar: more keys light as the value rises, and the whole bar
  shifts green > yellow > orange > red with it. The leading key fades in between
  steps and every meter glides (quick to rise, slower to fall), so nothing jumps.

  F1 ... F12            CPU usage          peak marker shows the recent high
  ~ and Backspace       CPU bookends       always on in the CPU bar's color;
                                           Backspace blinks while the CPU is pegged
  1 ... 0               memory used        pulses at 90%+ or while swapping
  PrtScn ScrLk Pause    memory I/O         page allocation rate, log scale
  Ins Home PgUp         NVMe I/O           all NVMe drives, read + write, log scale
  Del End PgDn          other disk I/O     SATA, USB, SD and virtio disks, log scale
  numpad                GPU usage          fills from the bottom row up, peak marker
  Esc                   heartbeat          beats faster and redder with CPU load,
                                           and freezes if the script dies

  A log-scale meter shows small activity as a dim first key and fills at the
  *_FULL rate below. A peak marker is a dimmer key that holds the recent high
  for a second, then falls back to the bar.
  On start every meter sweeps up and back down once, a quick check that all the
  keys light. --test lights each key in turn and prints its name.

Setup and layering
  In ckb-next, add a Pipe animation to the mode (fifonum 0 = /tmp/ckbpipe000)
  and give it the keys above. A key with nothing to show is transparent, so you
  see what is under the Pipe layer: the key's color in the Lighting tab (black =
  off) and any animation listed above Pipe. ckb-next draws its animation list
  from the top down, so later entries cover earlier ones.

Usage
  ckb-monitor.py                run
  ckb-monitor.py --test         light each key in turn and print its name
  ckb-monitor.py --pipe PATH    use another Pipe FIFO
  ckb-monitor.py --dry-run      print frames instead of sending them
  ckb-monitor.py --dry-run --once   print a single frame of current values

Colors, speeds and full-scale points are constants below.
"""

import argparse
import fcntl
import glob
import math
import os
import re
import signal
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
MEM_IO_SEGMENTS = [["prtscn"], ["scroll"], ["pause"]]
NVME_SEGMENTS = [["ins"], ["home"], ["pgup"]]
DISK_SEGMENTS = [["del"], ["end"], ["pgdn"]]
GPU_SEGMENTS = [  # numpad rows, bottom to top; tall keys light with their lower row
    ["num0", "numdot", "numenter"],
    ["num1", "num2", "num3"],
    ["num4", "num5", "num6", "numplus"],
    ["num7", "num8", "num9"],
    ["numlock", "numslash", "numstar", "numminus"],
]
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

# --- Scale -------------------------------------------------------------------

MEM_IO_KNEE, MEM_IO_FULL = 64.0, 4096.0  # MiB/s; idle desktops allocate ~50-150
NVME_KNEE, NVME_FULL = 1.0, 7000.0       # MiB/s; one 980 PRO reads ~7000
DISK_KNEE, DISK_FULL = 1.0, 1000.0       # MiB/s; RAID array high end, USB disks ~120
RAM_ALERT_PCT = 90.0
SWAP_ALERT_SECONDS = 3.0  # keep the RAM alert this long after the last swapping

# --- Motion ------------------------------------------------------------------

# (rise, fall) time constants in seconds
CPU_MOTION = (0.12, 0.45)
RAM_MOTION = (0.3, 0.6)
IO_MOTION = (0.05, 0.7)
GPU_MOTION = (0.15, 0.5)

PEAK_HOLD = 1.0     # seconds a peak marker stays put
PEAK_FALL = 0.5     # then it falls this share of full scale per second
PEAK_ALPHA = 0.55   # peak marker brightness
FADE_GAMMA = 2.0    # leading-key fade curve: LEDs look brighter than their value
ALERT_HZ = 1.5      # alert pulse rate
BLINK_HZ = 2.0      # pegged-CPU blink rate
ALERT_MIN = 0.25    # alert pulse dimmest point
INTRO_SECONDS = 1.2           # start-up sweep; 0 skips it
HEARTBEAT_PERIOD = (2.4, 0.7)  # seconds per beat at idle and at full CPU
HEARTBEAT_ALPHA = 0.6
KEY_TEST_STEP = 0.35  # seconds per key in --test

# --- Sources -----------------------------------------------------------------

NVME_RE = re.compile(r"nvme\d+n\d+")
OTHER_DISK_RE = re.compile(r"sd[a-z]+|vd[a-z]+|hd[a-z]+|mmcblk\d+")  # whole disks, not partitions
SECTOR_BYTES = 512  # /proc/diskstats always counts 512-byte sectors
PAGE_BYTES = os.sysconf("SC_PAGE_SIZE")
MIB = 1024 * 1024

NVIDIA_SMI = [
    "nvidia-smi", "--id=0", "--query-gpu=utilization.gpu",
    "--format=csv,noheader,nounits", "--loop-ms=250",
]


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
    """Return cumulative (pages allocated, pages swapped in + out)."""
    allocated = swapped = 0
    with open("/proc/vmstat") as f:
        for line in f:
            name, value = line.split()
            if name.startswith("pgalloc_"):
                allocated += int(value)
            elif name in ("pswpin", "pswpout"):
                swapped += int(value)
    return allocated, swapped


def read_diskstats():
    """Return cumulative bytes read + written: (NVMe, other disks)."""
    nvme = other = 0
    with open("/proc/diskstats") as f:
        for line in f:
            parts = line.split()
            if len(parts) < 14:
                continue
            moved = (int(parts[5]) + int(parts[9])) * SECTOR_BYTES
            if NVME_RE.fullmatch(parts[2]):
                nvme += moved
            elif OTHER_DISK_RE.fullmatch(parts[2]):
                other += moved
            # partitions, dm-*, md*, loop*, zram*: already counted via their disk
    return nvme, other


# --- GPU readers: read() returns busy %, or None if unknown ------------------

class AmdGpuReader:
    def __init__(self, device):
        self.path = os.path.join(device, "gpu_busy_percent")

    def read(self):
        try:
            with open(self.path) as f:
                return float(f.read())
        except (OSError, ValueError):
            return None

    def close(self):
        pass


class NvidiaReader:
    """Keeps one `nvidia-smi --loop-ms` process running and holds its latest line.

    Much cheaper than starting nvidia-smi on every sample, which also showed up on
    the CPU meter. A sample older than STALE_AFTER counts as unknown.
    """

    STALE_AFTER = 3.0    # seconds
    RESTART_DELAY = 5.0  # seconds before restarting nvidia-smi if it exits

    def __init__(self):
        self._sample = (0.0, None)  # (monotonic time, busy %), replaced in one assignment
        self._proc = None
        self._running = True
        threading.Thread(target=self._run, name="nvidia-smi", daemon=True).start()

    def _run(self):
        while self._running:
            try:
                self._proc = subprocess.Popen(
                    NVIDIA_SMI, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                for line in self._proc.stdout:
                    try:
                        self._sample = (time.monotonic(), float(line))
                    except ValueError:  # "[N/A]" or an unexpected line
                        pass
                self._proc.wait()
            except OSError:
                pass
            if self._running:
                time.sleep(self.RESTART_DELAY)

    def read(self):
        stamp, busy = self._sample
        return busy if time.monotonic() - stamp <= self.STALE_AFTER else None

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

    def close(self):
        pass


def open_gpu_reader():
    """Pick a GPU source: amdgpu sysfs first, then nvidia-smi."""
    for card in sorted(glob.glob("/sys/class/drm/card*")):
        device = os.path.join(card, "device")
        if re.fullmatch(r"card\d+", os.path.basename(card)) and \
                os.path.exists(os.path.join(device, "gpu_busy_percent")):
            return AmdGpuReader(device), f"amdgpu ({device})"
    try:
        subprocess.run(NVIDIA_SMI[:-1], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return NoGpuReader(), "none (numpad stays dark)"
    return NvidiaReader(), "nvidia-smi"


# --- Sampling ----------------------------------------------------------------

@dataclass
class Metrics:
    cpu: float          # % busy
    ram: float          # % used
    mem_io: float       # MiB/s of pages allocated
    nvme_io: float      # MiB/s read + written
    disk_io: float      # MiB/s read + written
    swapping: bool      # pages swapped in or out since the last sample
    gpu: float | None   # % busy, None if unknown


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

        idle, total = cpu[0] - prev_cpu[0], cpu[1] - prev_cpu[1]
        return Metrics(
            cpu=clamp((1.0 - idle / total) * 100.0, 0.0, 100.0) if total > 0 else 0.0,
            ram=read_ram_percent(),
            mem_io=max(0, vm[0] - prev_vm[0]) * PAGE_BYTES / MIB / dt,
            nvme_io=max(0, disk[0] - prev_disk[0]) / MIB / dt,
            disk_io=max(0, disk[1] - prev_disk[1]) / MIB / dt,
            swapping=vm[1] > prev_vm[1],
            gpu=self.gpu.read(),
        )


# --- Display -----------------------------------------------------------------

class Meter:
    def __init__(self, name, segments, motion, peak_marker=False, caps=(None, None),
                 blink_at=None):
        """caps: (start key, end key), lit in the bar's color at every level.
        blink_at: level (0-1) at and above which the end cap blinks."""
        self.name = name
        self.segments = segments
        self.rise, self.fall = motion
        self.peak_marker = peak_marker
        self.start_cap, self.end_cap = caps
        self.blink_at = blink_at
        self.level = 0.0  # what is displayed, 0-1
        self.peak = 0.0
        self.peak_until = 0.0
        self.alert = False

    def keys(self):
        bar = [key for segment in self.segments for key in segment]
        return [k for k in (self.start_cap, *bar, self.end_cap) if k]

    def update(self, target, dt, now):
        """Glide the displayed level toward target."""
        tau = self.rise if target > self.level else self.fall
        self.level = target + (self.level - target) * math.exp(-dt / tau)
        if self.level >= self.peak:
            self.peak, self.peak_until = self.level, now + PEAK_HOLD
        elif now >= self.peak_until:
            self.peak = max(self.level, self.peak - PEAK_FALL * dt)

    def jump(self, level):
        self.level = self.peak = level
        self.peak_until = 0.0

    def render(self, now):
        n = len(self.segments)
        fill = self.level * n
        color = severity(self.level)
        gain = 1.0
        if self.alert:
            wave = 0.5 + 0.5 * math.cos(2 * math.pi * ALERT_HZ * now)
            gain = ALERT_MIN + (1.0 - ALERT_MIN) * wave
        # The peak marker only shows in a segment the bar doesn't reach.
        peak_segment = math.ceil(self.peak * n) - 1 if self.peak_marker else -1
        frame = []
        for i, segment in enumerate(self.segments):
            alpha, seg_color = clamp(fill - i) ** FADE_GAMMA, color
            if i == peak_segment and i >= math.ceil(fill):
                alpha, seg_color = PEAK_ALPHA, severity(self.peak)
            value = rgba(seg_color, alpha * gain)
            frame += [(key, value) for key in segment]
        if self.start_cap:
            frame.append((self.start_cap, rgba(color, gain)))
        if self.end_cap:
            blinking = self.blink_at is not None and self.level >= self.blink_at
            lit = not blinking or (now * BLINK_HZ) % 1.0 < 0.5
            frame.append((self.end_cap, rgba(color, gain) if lit else TRANSPARENT))
        return frame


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


def make_meters():
    return [
        Meter("cpu", CPU_SEGMENTS, CPU_MOTION, peak_marker=True, caps=CPU_CAPS,
              blink_at=CPU_BLINK_PCT / 100.0),
        Meter("memory", RAM_SEGMENTS, RAM_MOTION),
        Meter("memory io", MEM_IO_SEGMENTS, IO_MOTION),
        Meter("nvme io", NVME_SEGMENTS, IO_MOTION),
        Meter("disk io", DISK_SEGMENTS, IO_MOTION),
        Meter("gpu", GPU_SEGMENTS, GPU_MOTION, peak_marker=True),
    ]


def target_levels(m):
    """Levels (0-1) for make_meters()' meters, in the same order."""
    return [
        m.cpu / 100.0,
        m.ram / 100.0,
        log_level(m.mem_io, MEM_IO_KNEE, MEM_IO_FULL),
        log_level(m.nvme_io, NVME_KNEE, NVME_FULL),
        log_level(m.disk_io, DISK_KNEE, DISK_FULL),
        (m.gpu or 0.0) / 100.0,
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


# --- Modes -------------------------------------------------------------------

def run(writer, gpu):
    sampler = Sampler(gpu)
    meters = make_meters()
    ram_meter = meters[1]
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
            targets = target_levels(m)
            cpu_load = m.cpu / 100.0
            if m.swapping:
                swap_alert_until = now + SWAP_ALERT_SECONDS
            ram_meter.alert = m.ram >= RAM_ALERT_PCT or now < swap_alert_until

        intro = now - start
        for meter, target in zip(meters, targets):
            if intro < INTRO_SECONDS:
                meter.jump(math.sin(math.pi * intro / INTRO_SECONDS))
            else:
                meter.update(target, dt, now)

        frame = [kv for meter in meters for kv in meter.render(now)]
        frame += heartbeat.render(dt, cpu_load)
        writer.send(format_frame(frame))


def run_once(writer, gpu):
    sampler = Sampler(gpu)
    time.sleep(1.0 / SAMPLE_HZ)
    meters = make_meters()
    for meter, level in zip(meters, target_levels(sampler.sample())):
        meter.jump(level)
    now = time.monotonic()
    writer.send(format_frame([kv for meter in meters for kv in meter.render(now)]))


def run_key_test(writer):
    keys = [(meter.name, key) for meter in make_meters() for key in meter.keys()]
    if HEARTBEAT_KEY:
        keys.append(("heartbeat", HEARTBEAT_KEY))
    print("Lighting each key in turn. Any key that stays dark isn't in the Pipe "
          "animation's key list, or is covered by an animation listed below Pipe.")
    for name, key in keys:
        print(f"  {name:<10} {key}", flush=True)
        writer.send(format_frame(
            [(other, rgba(TEST_COLOR) if other == key else TRANSPARENT) for _, other in keys]))
        time.sleep(KEY_TEST_STEP)


def exit_on_signal(signum, _frame):
    raise SystemExit(128 + signum)


def main():
    parser = argparse.ArgumentParser(
        description="Live system meters on a Corsair keyboard via ckb-next's Pipe animation.")
    parser.add_argument("--pipe", default=PIPE_PATH,
                        help=f"Pipe animation FIFO (default: {PIPE_PATH})")
    parser.add_argument("--test", action="store_true",
                        help="light each key in turn and print its name, then exit")
    parser.add_argument("--dry-run", action="store_true",
                        help="print frames to stdout instead of sending them")
    parser.add_argument("--once", action="store_true",
                        help="send a single frame of current values, then exit")
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, exit_on_signal)
    signal.signal(signal.SIGHUP, exit_on_signal)

    writer = StdoutWriter() if args.dry_run else PipeWriter(args.pipe)
    gpu = NoGpuReader()
    try:
        if args.test:
            run_key_test(writer)
            return
        gpu, gpu_source = open_gpu_reader()
        if args.once:
            run_once(writer, gpu)
            return
        print(f"ckb-monitor: GPU source: {gpu_source}. Ctrl+C to stop.", file=sys.stderr)
        run(writer, gpu)
    except KeyboardInterrupt:
        pass
    finally:
        gpu.close()
        if not args.once and not args.dry_run:
            cleared = writer.clear()
            print("Stopped" + ("; Pipe keys cleared." if cleared else "."), file=sys.stderr)


if __name__ == "__main__":
    main()

<div align="center">

<img src="app/desktop-aura.svg" width="112" alt="Desktop-Aura's mark: a pale cyan hexagon frame, softly glowing, around a lit hexagon core, on a dark navy tile">

# Desktop-Aura

**Your computer's vital signs, everywhere you look.**

![Lubuntu / Ubuntu 24.04](https://img.shields.io/badge/Lubuntu%20%2F%20Ubuntu-24.04-E95420?logo=ubuntu&logoColor=white)
![X11](https://img.shields.io/badge/session-X11-555555)
![Python 3](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![one setup script](https://img.shields.io/badge/setup-one%20script-4EAA25?logo=gnubash&logoColor=white)

<img src="docs/keyboard.svg" width="100%" alt="A full-size keyboard lit by Desktop-Aura: F1 to F7 yellow for CPU, 1 to 4 green for memory, the bottom of the numpad green for the GPU, Ins, PgUp, End and PgDn lit for disk activity, Esc red for the heartbeat, and two media keys violet for the microphone level. Across the top: the profile switch and the two logo lights in ckb-next's rainbow shimmer, the brightness, Windows lock and mute buttons, and the volume roller">

</div>

Desktop-Aura turns a Corsair RGB keyboard into a live system monitor, colors
the case lighting by temperature, sets the fan speeds from the CPU, GPU and
case temperatures, opens the [elecdex](https://github.com/kurouna/elecdex)
sci-fi terminal on every monitor, dresses the whole desktop (boot splash,
login screen, windows, panel, wallpapers, lock screen, terminal) in elecdex's
colors and fonts, and, when you walk away, fills the screens with source code typed out
like a machine under load. Everything starts at boot or login on Lubuntu /
Ubuntu 24.04, one script, `setup.sh`, installs it all on a fresh machine, and
one command, `aura` (also in the applications menu), switches each part on
and off, edits its settings, and watches and tests the fans.

The repo has two layers. Everything outside [`machines/`](machines/) is the
same on every machine. Each machine has a folder there of its own, with its
lights, sensors, monitors and saved profiles: [`machines/PuterVIIII`](machines/PuterVIIII/)
is the one this was written on, and a new machine starts from
`machines/template`. See [machines](#machines).

| Piece | What it does | Starts | How |
|---|---|---|---|
| `ckb-next-daemon` | Corsair keyboard driver | at boot | system service, from the ckb-next install |
| `it87` | motherboard sensor driver, for boards with an ITE sensor chip | at boot | kernel module built by DKMS, loaded by `/etc/modules-load.d/it87.conf`; only on machines that ask for it |
| `aura-fans.py` | fan control: each fan follows temperature curves, the case fans the GPU too | at boot | `Desktop-Aura-fans.service` (system service, as root); only on machines that ask for it |
| `ckb-next` | keyboard lighting app, in the system tray | at login, once the tray is up | `~/.config/autostart/ckb-next.autostart.desktop` |
| `OpenRGB` | drives the motherboard and cooler lighting; its SDK server takes colors from `ckb-monitor` | at login, in the tray once it is up | `~/.config/autostart/desktop-aura-openrgb.desktop` |
| `ckb-monitor.py` | draws the keyboard meters through ckb-next's Pipe animation, and sends temperature colors to OpenRGB | at login | `Desktop-Aura.service` (systemd user service) |
| `elecdex` | sci-fi terminal and system monitor, one window per monitor | at login | `~/.config/autostart/elecdex.desktop`, which runs `elecdex-monitors.py` |
| `codestream.py` | screensaver: types out source code at the pace of a pretend machine load or of a person typing, and highlights each block once it is done | when xscreensaver starts it | *Codestream* in xscreensaver's list |
| `aura-theme.py` | the look: one palette and three fonts, from elecdex, across the desktop | nothing runs: it writes themes and settings | run by `setup.sh` |
| `aura` | the switchboard: every part on or off, its settings, the fan monitor and stress test | when you run it | `~/.local/bin/aura`, and *Desktop-Aura* in the applications menu |

**Nothing restarts on its own.** Kill any of them and it stays dead until the
next boot or login, or until you start it yourself. If OpenRGB isn't running,
`ckb-monitor` keeps the keyboard going and checks for OpenRGB every few seconds.
If the fan control stops, for any reason, the fans go back to the BIOS.

### How it fits together

```mermaid
flowchart LR
    sys["/proc and /sys<br/>CPU, memory, disks, temperatures"] --> mon
    gpu["nvidia-smi or amdgpu<br/>GPU load and temperature"] --> mon
    pw["PipeWire<br/>every microphone"] --> mon
    mon(["ckb-monitor.py<br/>Desktop-Aura.service"])
    mon -- "/tmp/ckbpipe000" --> ckb["ckb-next<br/>Pipe animation"] --> kbd["keyboard meters"]
    mon -- "SDK, port 6742" --> orgb["OpenRGB"] --> case["case lighting"]
    launch(["elecdex-monitors.py<br/>at login"]) --> ex["elecdex<br/>a window per monitor"]
    xs["xscreensaver"] --> cs(["codestream.py<br/>a copy per monitor"])
    sys --> fans(["aura-fans.py<br/>Desktop-Aura-fans.service"]) --> hdr["fan headers"]
    gpu --> fans
    settings[("machines/NAME<br/>settings and profiles")] -. "setup.sh" .-> mon & launch & cs & fans
    settings -. "setup.sh runs aura-theme.py" .-> look["boot splash, login screen, windows,<br/>panel, wallpapers, lock screen, terminal"]
```

### Quick start

```bash
git clone https://github.com/zelon88/Desktop_Aura.git Desktop-Aura
cd Desktop-Aura
./setup.sh
```

On a new computer it makes `machines/<hostname>` from the template and runs
on the defaults. Fill in that folder's settings, run `./setup.sh --user`, and
once everything looks right, `./setup.sh --save-profile` and commit the
folder. From then on, `aura` does the day-to-day: `aura status`, `aura off
lights`, `aura config fans`. [Install](#install) has every step.

**Contents:** [What it needs](#what-it-needs) ·
[The keyboard](#the-keyboard) · [The case lighting](#the-case-lighting) ·
[elecdex on every monitor](#elecdex-on-every-monitor) ·
[The screensaver](#the-screensaver) · [Fan control](#fan-control) ·
[The look](#the-look) · [The switchboard: aura](#the-switchboard-aura) ·
[Machines](#machines) ·
[Desktop tools](#desktop-tools) · [Install](#install) ·
[Day to day](#day-to-day) · [Troubleshooting](#troubleshooting) ·
[Files](#files) · [Credits](#credits) · [License](#license)

## What it needs

- **Lubuntu or Ubuntu 24.04**, on amd64 for the OpenRGB packages. The login
  entries wait for the LXQt panel's tray; elecdex can only pick a monitor in an
  X11 session.
- **A Corsair keyboard that ckb-next supports.** The meters use full-size key
  names (F-keys, numpad, media keys). The profile set-up is for the K70 RGB
  MK.2 and leaves other models alone. It knows the US layout's keys: on
  another layout, a key the US one doesn't have keeps its own base color.
- **Lights that OpenRGB can drive**, for the case lighting. `RGB_LAYOUT`, in
  the machine's settings, says which light shows what; until it is filled in,
  the case lighting is off.
- **An NVIDIA GPU with its driver (`nvidia-smi`) or an AMD GPU (`amdgpu`)**, for
  the GPU meter and temperature. Without either, the numpad stays dark and the
  GPU lights stay dim gray. Several GPUs work too, of either kind: the numpad
  shows the busiest one and the GPU lights the hottest.
- **PipeWire** (Ubuntu's sound server since 22.10), for the microphone keys.
- **xscreensaver**, for the screensaver (Lubuntu's own). Without it,
  codestream still runs in a window.

## The keyboard

The picture at the top is one moment: CPU at 58%, memory at 40%, the GPU's
bottom two rows, NVMe and disk activity, a heartbeat, and a mic level, over
the faint white every key rests at. The keyboard is a K70 RGB MK.2, top strip
included: the profile switch and the logo shimmer through ckb-next's rainbow,
and the brightness, Windows lock and mute buttons keep their own indicators.

Each meter is a bar of whole keys. Every key up to the value is fully lit and
the rest are off, so the bar adds up from its first key, and the whole bar
shifts green → yellow → orange → red with the value. A key comes on once the
value passes the middle of its share of the scale and goes out a little below
that, so a value sitting on the edge doesn't flicker. Values glide: quick to
rise, slower to fall.

The I/O keys (Ins … PgDn and the arrows) are single keys, one per signal, like
a drive's activity light: fully lit while there is activity and for a moment
after (`IO_HOLD`), dark otherwise. A lit key's color shifts green → red with the
rate, on a log scale.

| Keys | Shows | Notes |
|---|---|---|
| F1 … F12 | CPU usage | each key is 1/12 of all cores together |
| ~ and Backspace | CPU bookends | always on in the CPU bar's color; Backspace blinks while the CPU is pegged (95%+) |
| 1 … 0 | memory used | pulses at 90%+ or while the system is swapping |
| Ins, Home, PgUp | NVMe drives | read, write, read + write; all NVMe drives together |
| Del, End, PgDn | other disks | read, write, read + write; SATA, USB, SD and virtio disks |
| ↑, ↓ | data in and out of RAM | everything read from disk into RAM, and written from RAM to disk: files and swap alike, so they follow the disk keys (swapping makes the memory bar pulse) |
| ← | major page faults | a program had to wait for a page to come from disk |
| → | page allocations | lit above 256 MiB/s; at idle it only blinks now and then |
| numpad | GPU usage | fills from the bottom row up |
| Esc | heartbeat | beats faster and redder with CPU load; goes dark with every meter when `ckb-monitor` stops, and freezes if it hangs |
| Stop, Prev, Play, Next | microphones | a violet level bar for whichever mic is loudest ([below](#the-microphone-keys)) |
| every other key | faint white | the keys' base color, under everything else ([below](#the-ckb-next-profile)) |
| profile switch, logo | rainbow | ckb-next's Shimmer animation, not a meter |
| brightness, Windows lock, Mute | their indicators | ckb-next lights them to show the brightness level, the Windows key lock and the mute state; the volume roller has no light |

When it starts, every meter sweeps up and back down once, which is also a quick
check that every key lights. Colors, speeds and full-scale points are constants
at the top of `ckb-monitor.py`; a machine's settings can change any of them.

F1 comes on at about 5% CPU and goes out below 3%, so on a busy desktop it is
lit nearly all the time. That is real load: on
[PuterVIIII](machines/PuterVIIII/), elecdex alone keeps the CPU above 8%, one
F-key's worth.

### The ckb-next profile

ckb-next keeps its profiles in `~/.config/ckb-next/ckb-next.conf`, an INI file
it rewrites as it quits. `setup.sh` makes the profile in use **Desktop-Aura**,
with **Main** as its mode, and keeps both first and current.
`ckb-next/aura-profile.py` does the work while ckb-next is closed. The first
time, it also cleans the profile up:

- it renames ckb-next's *Demo* profile to Desktop-Aura
- it removes Demo's other modes (*Music*, *Breathing*, *Trippy*), so the
  profile switch key can't leave the meters behind. Modes you made are kept.
- it sets every key's base color to a 7% white (`#121212`), except the
  brightness, Windows lock and Mute buttons, which are left to their
  indicators
- it makes the Spectrum layer's black background transparent, so it no longer
  hides the base color on the letter keys

After that, `setup.sh` only checks that Desktop-Aura is still first and current
and that the media keys are in the Pipe animation (for the [microphone
keys](#the-microphone-keys)), so changes you make in ckb-next stay. It also
removes the Mic layer that earlier versions put on the media keys.

ckb-next stacks lighting in layers, from the bottom up:

1. the base color of each key: the color swatch in the Lighting tab
2. the mode's animations, in list order: each entry covers the ones above it

Every animation in Main is see-through wherever it has nothing to show, so the
base color is the background on every key:

| # | Animation | Keys | |
|---|---|---|---|
| 1 | Shimmer (Ripple) | logo lights, profile switch | |
| 2 | Spectrum (Monitor) (Music Visualization) | letters | bars over the base color |
| 3 | Pipe | the meter keys | `ckb-monitor`; keys it isn't using are transparent |
| 4 | Type lighting (Gradient) | all | flashes the key you press |

- **Brighter or dimmer background:** in the Lighting tab, select all keys (or
  just some) and pick a color: `#121212` is 7%, `#262626` is 15%, black turns
  it off. The Brightness menu next to it dims everything, meters included.
- **Setting the meters up by hand:** add a **Pipe** animation to the mode
  (leave `fifonum` at 0) and give it every key in the keyboard table.

### The microphone keys

Stop, Prev, Play and Next are a level bar for your microphones, in violet: the
louder you speak, the more keys light, from Stop. `ckb-monitor` listens to
every microphone PipeWire has (a USB mic and the motherboard's mic jack, say)
and shows whichever is loudest, so it doesn't matter which one you speak into
or which is the default input. A mic plugged in or removed is noticed within
5 seconds.

Each mic is measured against its own background noise, which `ckb-monitor`
keeps track of: about 11 dB above it lights Stop, and about 33 dB lights all
four. So the keys stay dark in a quiet room whatever the mic's gain, and a fan
the mic always hears doesn't keep them lit. Sound that is much louder than the
background, such as game audio from speakers next to the mic, does light them.
`MIC_GATE_DB` and `MIC_RANGE_DB` in `ckb-monitor.py` set those two points.

The sound is only measured, 20 times a second, and is never stored or sent
anywhere. Volume controls list the streams as Desktop-Aura's *mic meter*. To
turn it off, start `ckb-monitor` with `--no-mic` ([day to day](#day-to-day)).

Earlier versions used ckb-next's music visualizer for these keys. It lays the
spectrum across the whole keyboard, so the top row only lit at full volume,
and it heard only the default input.

## The case lighting

Each light takes the green → red color of a temperature. Once it reaches the
red end of its scale it pulses, about once a second, until 3 seconds after it
drops below.

Which light shows what is `RGB_LAYOUT`, in the machine's
`ckb-monitor.settings.py` ([machines](#machines)). Each line names an OpenRGB
device and zone (`"*"` for every zone of the device) and what it shows:

- **one metric** (`"cpu"`, `"gpu"`, `"mem"` or `"case"`) colors the whole zone
- **several** split a strip into equal bands, the first at its first LED
  (`BANDS` is all four)
- **`HOT_FIRST` or `HOT_LAST`** shows all four as one gradient, sorted by how
  hot each is: the hottest at the strip's first LED (`HOT_FIRST`) or its last
  (`HOT_LAST`), blended in between. A reading that can't be read (no GPU, say)
  drops out, and the part of the strip nearest a reading at the red end of its
  scale pulses. At start-up the strip fills from its hot end, which shows which
  end that is.
- **a fourth item**, a number, repeats the bands or gradient every that many
  LEDs, for a header OpenRGB sizes longer than the strip on it

`ckb-monitor.py --rgb-list` prints OpenRGB's devices and zones next to what
each one shows. A device that `RGB_LAYOUT` names is switched to Direct mode,
and its LEDs that `RGB_LAYOUT` doesn't mention keep the colors they had when
`ckb-monitor` connected: their own effects stop. Devices it doesn't name are
left alone. A mistake in `RGB_LAYOUT` (a metric that doesn't exist, a line
that is too short) is named in the log, and the case lighting stays off until
it is fixed.
[`machines/PuterVIIII`](machines/PuterVIIII/) has a worked example: a
motherboard, a cooler, a strip in bands and a front panel strip as a gradient.

| Metric | Read from, first found | Green at | Red at |
|---|---|---|---|
| CPU | `k10temp` or `zenpower` (AMD), `coretemp` (Intel), `cpu_thermal` | 40 °C | 85 °C |
| GPU | `nvidia-smi` or `amdgpu`: the hottest GPU | 35 °C | 85 °C |
| memory | a DIMM sensor (`jc42`, `spd5118`); without one, memory use (0–100%) | 30 °C | 70 °C |
| case | a board sensor labeled as the case air (System, SYSTIN, Ambient, Case, Motherboard); without one, the hottest NVMe drive (30–70 °C) | 25 °C | 50 °C |

`TEMP_SCALE` holds both ends of each scale, and `SENSOR_OVERRIDES` picks a
sensor by hand; one that isn't there is reported in the log, and the sensor is
picked as usual. Both are best set in the machine's settings: the red ends to
the highest readings the machine reaches under full load, so that at its
hottest the lights are red and pulsing. `ckb-monitor.py --temps` shows what
each light reads and from where.

OpenRGB's own effects and its Hardware Sync plugin set colors too. Leave them
off for the lights in `RGB_LAYOUT`, or the two will take turns.

### OpenRGB at login

OpenRGB starts at login in the tray, with its SDK server on, once the panel's
tray is up. As it opens, and again when the computer wakes from sleep, it loads
the **Desktop-Aura** profile: every light in Direct mode and dim gray until
`ckb-monitor` colors it a few seconds later. Without the profile, some lights
show their own effects until then.

- OpenRGB made the profile itself (`openrgb --mode direct --color 181818
  --save-profile Desktop-Aura`), so it fits the devices on the machine. It is
  in `~/.config/OpenRGB/profiles/`. To make it again, quit OpenRGB, delete it
  and rerun `setup.sh`.
- To see or change when it loads: OpenRGB's Settings › Profiles, *Load Profile
  on Open* and *Load Profile on Resume*.
- OpenRGB's own *Start at Login* setting stays off. Its entry can't wait for
  the tray, and OpenRGB rewrites it every time it starts, so Desktop-Aura uses
  an entry of its own. Turning OpenRGB's on as well starts it twice.

### The it87 sensor driver

On boards with an ITE sensor chip, as most Gigabyte boards have, Desktop-Aura
can install the out-of-tree [it87](https://github.com/frankcrawford/it87)
driver, which supports more ITE chips and boards than the kernel's own `it87`.
`it87/` holds a copy of it at upstream commit `894c410`, with one change:
kernel 6.8 doesn't let modules use `device_is_bound()`, so `compat.h` supplies
a stand-in. The copy leaves out upstream's 32 MB of chip datasheets.

On a machine whose `machine.conf` has `IT87=yes`, `setup.sh` (not `--user`:
this part needs sudo):

- builds and installs it with DKMS, as version `v2.0-28-g894c410-aura1`, in
  place of the kernel's own `it87` and of any other version in DKMS, and loads
  it
- loads it at every boot (`/etc/modules-load.d/it87.conf`)
- installs the board's sensor names for `sensors`
  (`/etc/sensors.d/gigabyte-it87.conf`), on Gigabyte boards the driver
  identifies. The driver itself names nothing, so `ckb-monitor.py --temps`
  calls a sensor `it8688_4008090b temp1`, say, and `SENSOR_OVERRIDES` picks it
  by that name.

`sudo sensors-detect` names a board's sensor chip. DKMS builds the driver
again for each new kernel whose headers are installed. If the case light falls
back to the NVMe drives after a kernel update, install that kernel's headers
(`sudo apt install linux-headers-$(uname -r)`) and rerun `./setup.sh`. After
changing anything in `it87/`, raise the number at the end of `IT87_VERSION` in
`setup.sh`, so DKMS builds it again.

## elecdex on every monitor

elecdex allows one window per profile, and a profile (settings, theme, saved
layouts, the current layout) lives in a folder of its own. So
`elecdex-monitors.py` opens one elecdex per monitor, each with its own folder.
`SCREENS`, in the machine's `elecdex-monitors.settings.py`, says which: a
monitor (counted from the left, the way elecdex's own `--monitor=N` counts
them), a profile folder, and the layout a new profile starts on. Without it:

| Monitor (from the left) | Profile | Starts on |
|---|---|---|
| 1 | `~/.config/elecdex`, elecdex's own | whatever it was on |
| 2 | `~/.config/elecdex-2` | the *network* layout |
| 3 | `~/.config/elecdex-3` | the *earth* layout |
| 4 | `~/.config/elecdex-4` | the *cockpit* layout |
| 5 | `~/.config/elecdex-5` | the *cloud* layout |

The windows open from the left, a quarter of a second apart
(`STAGGER_SECONDS`), so their start-up sounds cascade across the monitors.

- **Separate windows:** pick a layout or theme in one window and the others
  don't change. Opening elecdex from the menu brings up the window with
  elecdex's own profile.
- **Saved copies:** `./setup.sh --save-profile` copies each monitor's
  settings, saved layouts and current layout into the machine's
  `elecdex/profiles/`; commit them to keep them (`~/.config/elecdex-monitors.py
  --save` saves only elecdex). A profile that is missing, on a new machine or
  because you deleted its folder, is made from its saved copy, elecdex's own
  included. Your home folder is written as `@HOME@` in them and filled back
  in. Sign-ins and API keys aren't in them. The installed launcher reads them
  from the repo, so run `./setup.sh --user` again if you move the repo.
- **New profiles** without a saved copy start as a copy of elecdex's own
  settings, theme and saved layouts. Sign-ins and API keys aren't copied:
  enter them again in the window that needs them. The GitHub, AWS and
  earthquake notifications are off in the copies, so each alert pops up once,
  not once per window.
- **Which monitor gets what:** edit `SCREENS` in the machine's
  `elecdex-monitors.settings.py` and run `./setup.sh --user`. The layout only
  matters when a profile without a saved copy is first made. To put a profile
  back the way it was saved, close its window, delete its folder and run
  `~/.config/elecdex-monitors.py`. Without a saved copy, that starts it over.
- **Missing monitors** are skipped. Otherwise elecdex would put that window on
  top of the one on the primary monitor.
- **The same colors on every monitor:** the windows start with Chromium's
  `--force-color-profile=srgb` (`ELECDEX_SWITCHES`), so elecdex shows its
  palette as drawn, like the desktop around it. Without it, Chromium corrects
  each window for the color primaries in its monitor's EDID; a monitor with a
  wider gamut than sRGB gets paler colors, and a window can start with
  another monitor's correction and switch when it gets focus. A window open
  before the change keeps the old way until it is closed and opened again.
- `~/.config/elecdex-monitors.py --list` shows the monitors, which profiles
  are open and which have saved copies.
- In a Wayland session elecdex can't choose a monitor, so only its own profile
  opens there.

## The screensaver

<img src="docs/codestream.webp" width="100%" alt="codestream typing out its own source: highlighted Python above, the block in progress in plain gray, and a load meter in the corner">

`Screensavers/codestream.py` fills the screen with source code, typed out
either of two ways:

- **Machine coding** (preset `machine`, the default) prints the code the way a
  busy machine prints console output. While its pretend load is low the code
  pours out fast and smooth. As the load climbs it slows down, stalls, and lets
  held-back output out in bursts of whole lines. The meter in the corner shows
  the load over the last 24 seconds, the speed, and whether the output is
  streaming, line-buffered or stalled.
- **Human coding** (preset `human`) is a person typing it into an editor:
  steady keys, a pause after each word and line, longer ones between blocks
  and to think, a new file read before it is typed, and now and then a wrong
  key, noticed a letter or two later and backspaced. The meter shows words a
  minute and what they're doing.

Either way the code arrives in plain gray and is syntax-highlighted in a quick
sweep once each block (or, typed by hand, each line) is complete. Preset
`random` picks one of the two and varies its pace and colors, a little
differently each time.

<img src="docs/codestream-viewer.webp" width="100%" alt="codestream in its viewer: the code in a framed box, a title bar with a logo, the host, user, date and time, a cognitive effort bar and what the developer is doing, under CRT scan lines with a washed-out band rolling down">

Its looks can be switched on one by one (all are off unless set):

- **Themes** (`THEME`): `tron`, `amber`, `phosphor`, `ice`, `crimson`,
  `synthwave`, or `random`. A theme sets every color at once. `amber`,
  `phosphor` and `crimson` are monochrome: the highlighting comes out in
  shades of the one color, like an old terminal. `THEMES` holds them, and a
  settings file can add its own.
- **The viewer** (`FRAME`): the code in a box on part of the screen
  (`BOX_SIZE`, its width and height in % of the screen's), with a border
  around it: a faint dot grid, rulers, corner marks, and the monitor's name.
- **The title bar** (`TITLE_BAR`) along the box's top: a logo (`TITLE_LOGO`,
  any PNG or JPEG), a title (`TITLE`), the host, user, date and time
  (`TITLE_FIELDS`), and the meters. `TITLE_TINT` colors the title and the
  logo: `"theme"` (the theme's accent), any `#rrggbb`, or `None` to keep the
  logo's own colors.
- **An old CRT** (`SCANLINES`): dark scan lines over the `"box"`, the
  `"border"` or `"both"`. With `BURST`, a washed-out band rolls down them now
  and then, as when a camcorder films a CRT out of sync.
- **Two made-up meters:** `EFFORT`, a "cognitive effort" bar that rises,
  falls and spikes (higher while the developer thinks than while they type),
  and `ACTIVITY`, what the developer or the machine is doing, in plain words:
  "Tracing the control flow", "Reviewing upload.php", "Waiting on I/O".
  `ACTIVITIES` holds the phrases.

- **What it shows:** `SOURCES`, in the machine's `codestream.settings.py`:
  folders, git URLs, or GitHub `owner/name`, mixed together, one file (or a
  part of a long one) at a time. Repositories are cloned (latest commit only)
  into `~/.cache/desktop-aura/codestream/` and updated once a week. Without
  `SOURCES`, it shows this repo. Nothing in them is run: files are only read
  and colored. Lockfiles, minified files, data and prose (`.json`, `.md`,
  `.txt`, …), hidden folders and files over 256 KB are skipped.
- **In xscreensaver:** `setup.sh` adds it to xscreensaver's list as
  *Codestream*, once, and leaves your choice alone. To use it, open
  `xscreensaver-settings`, set *Mode* to *Only One Screen Saver* and pick
  Codestream. Each monitor gets a copy of its own, showing different files.
- **In a window:** `~/.config/codestream.py` (Esc or q closes it).
  `--geometry 1920x1080+0+0` runs it full-screen at that spot, and `--list`
  prints the files it would show.
- **Settings:** every number and choice in it is a setting, the constants at
  the top of `codestream.py`. `~/.config/codestream.py --print-settings` lists
  them all with what each does. Each copy takes, the last winning:
  1. the setting's default;
  2. the preset (`PRESET`): `machine`, `human` or `random`, varied at random
     too if `RANDOMIZE` is on (`RANDOM_RANGES` says how far);
  3. the machine's `codestream.settings.py`;
  4. its entry in that file's `SCREENS`, for the monitor the copy is on,
     counted from the left as elecdex counts them (or by output name, `"DP-1"`).
     That's how each monitor gets a different show;
  5. the command line: `--preset human`, `--randomize`, `--set STYLE=dracula`
     (any setting, repeatable), `--screen 3` (that monitor's entry).

  `--screen 3 --print-settings` shows what monitor 3 gets. `machines/template`
  and `machines/PuterVIIII` have examples.

It draws with Tk, so it needs no 3D graphics, and it takes about a tenth of one
CPU core per monitor.

## Fan control

`fans/aura-fans.py` sets the motherboard's fan speeds itself, so the case
fans can speed up for a hot GPU, which the BIOS can't see, and an NVIDIA
card's own fan too. It runs at boot as the `Desktop-Aura-fans` system
service, as root, on machines whose `machine.conf` has `FANS=yes`.

Each fan in the machine's `fans.settings.py` follows one or more sensors, each
through its own curve of (temperature, percent) points, and runs at the
highest speed any of them asks for. On PuterVIIII the CPU fans follow the CPU;
the two case fans follow the CPU, both GPUs, the air in the case and the
VRMs; the chipset fan follows the chipset; the GTX 1660 Ti's own fan follows
the GTX 1660 Ti, through the NVIDIA driver; and the GTX 670's, through
nouveau, follows both cards. The 670 only drives monitors, so its fans are
the 1660 Ti's echo, tuned for sound more than air: when the 1660 Ti gets to
work they wait 3 seconds, spool up to full over about 9, and wind down over
about a minute once it's done, like a turbine:

```python
"SYS_FAN1": {"chip": "it8688_4008090b", "pwm": 2, "min": 25, "curves": {
    "cpu":  [(50, 25), (70, 50), (80, 80)],
    "gpu":  [(50, 25), (65, 45), (75, 70), (83, 100)],
    "case": [(38, 25), (44, 55), (50, 100)],
    "vrm":  [(75, 25), (95, 100)]}},
"GPU_FAN":  {"nvidia": 0, "min": 30, "curves": {
    "gpu":  [(50, 30), (60, 40), (70, 60), (76, 85), (80, 100)]}},
"GPU2_FAN": {"chip": "nouveau", "pwm": 1, "min": 25, "optional": True,
             "lag": 3, "rise": 8, "fall": 1.2, "curves": {
    "gpu2":   [(50, 27), (65, 40), (75, 60), (82, 85), (87, 100)],
    "gpu":    [(68, 27), (74, 100)]}},
```

A fan is a header on the board (`chip`, the sensor chip's hwmon name, and
`pwm`, its number), or a card's fan that its driver shows the same way
(nouveau and amdgpu do: `chip` is `nouveau` or `amdgpu`), or, with
`"nvidia": N`, the fans of NVIDIA GPU N, set through the driver's NVML
library. The card's own curve on PuterVIIII's GTX 1660 Ti ran its fan at
only 66-70% at 84-88 °C, so a long load reached the 87 °C panic line; this
curve has it flat out by 80 °C. A fan can keep its own pace: `"lag"` follows
the curves that many seconds late, and `"rise"` and `"fall"` (percent a
second) replace the speeds every fan speeds up and slows down at. A fan
marked `"optional": True` is left out
when its chip isn't there as the service starts (a card whose driver isn't
loaded, say), and the other fans are controlled as usual; any other missing
fan keeps the service from starting, so the BIOS keeps every fan.

It errs toward cooling:

- **When it stops, for any reason, the fans go back to the BIOS**, and a
  card's fans to the card. The service runs `--restore` after it, even
  after a crash or a `kill -9`. If the NVIDIA driver won't let it set a
  card's fan, that fan stays the card's, and the log says why.
- A sensor it can't read for 10 seconds runs its fans at full speed (unless
  the sensor is marked optional, like the GPU's, whose driver can be
  reloaded). A card's own fan runs at full speed when its card's sensor
  can't be read, optional or not: the card isn't answering.
- At a sensor's `PANIC` temperature, every fan runs flat out, until the
  sensor is 4 °C under it and 20 seconds have passed (`PANIC_RELEASE`,
  `PANIC_HOLD`), so a temperature sitting on the line doesn't flap them.
- A fan that stops turning while it should spin runs flat out, and the log
  says so.
- No fan goes below its `min`, or below the slowest speed `--calibrate`
  measured it keeps turning at, plus a margin.
- Fans speed up fast and slow down gently, so they don't hunt. A fan with
  its own pace (a lag, a slow spool-up) drops it for a panic, a failsafe or
  a stall: those speed it up at once.
- If the BIOS takes a fan back (after a suspend, say), it is taken again.

```bash
fans/aura-fans.py --status                          # each fan: RPM, speed, what each curve asks, and why (no sudo)
systemctl status Desktop-Aura-fans                  # is it running?
journalctl -u Desktop-Aura-fans -f                  # its log
sudo systemctl stop Desktop-Aura-fans               # the BIOS takes the fans back
```

`fans/fan-test.py` shows it all at work: an 11-minute stress test (all CPU
threads on matrix math, then the NVIDIA GPU on a CUDA kernel, then both,
then the GPU alone, then a cool-down) on a full-screen view of every
temperature, each fan's speed, RPM and the sensor driving it, with a
verdict at the end (a fan passes if it sped up when its curves asked it to;
one whose sensors the load never warmed, like the chipset's, is marked –
with nothing to follow) and a CSV of every second in
`~/.cache/desktop-aura/fan-test/`. It holds the load just under the panic
lines (it eases the GPU load to hold the GPU at 83 °C, `GPU_TARGET`, and
pauses the CPU load at `HOLD`), stops it outright at `STOP_AT`, and stops it if the fan
service does; q stops it at any time. `--quick` runs a 3-minute version,
`--no-gpu` the CPU only. `--watch` is the same view as a fan monitor: no
load, no log, live for as long as it is open, whether the service runs or
not.

`--calibrate` measures how slow each fan can turn: stop the service, run
`sudo fans/aura-fans.py --calibrate`, and start it again. It takes about 90
seconds a fan, stops early if the CPU passes 75 °C, and saves what it found in
`/var/lib/desktop-aura/fans-calibration.json`. `--dry-run` runs the control
loop without setting anything, and `--check` checks the settings against the
hardware. Every number in the controller (smoothing, how fast fans speed up
and slow down, the margins) is a setting, listed at the top of
`aura-fans.py`.

## The look

<img src="docs/look.webp" width="100%" alt="The desktop in elecdex's TRON theme: a circuit-trace wallpaper in dark teal-gray, a terminal listing the palette and the wallpaper patterns, the main menu, and the panel with a hexagon menu button, all in the same palette and fonts">

`theme/aura-theme.py` takes elecdex's theme (its colors and its three fonts:
Chakra Petch for headings, Saira Condensed for everything else, JetBrains Mono
for code) and applies it across the desktop:

| Part | What changes |
|---|---|
| boot splash | a Plymouth theme of its own, `desktop-aura`: the machine's logo, animated (see [below](#the-logo-and-the-boot-splash)) |
| login screen | an SDDM theme of its own, `desktop-aura`: the machine's logo by the host name, the clock, the sign-in panel and the power buttons on the primary monitor, the wallpaper on the rest |
| window frames | an Openbox theme, `Desktop-Aura`: flat, dark, a thin accent line around the active window, titles in Chakra Petch |
| panel, menus, notifications, the runner | an LXQt theme, `Desktop-Aura`: LXQt's dark theme recolored, plus the panel's graphs in the palette and the machine's logo as the menu button (a hexagon without one) |
| Qt apps | the Fusion style in the palette, and Saira Condensed |
| wallpapers | drawn in the palette, not downloaded: one pattern per monitor at its own resolution, laid out as one image across them all |
| lock screen | xscreensaver's unlock dialog, in the palette and fonts |
| terminal | a qterminal color scheme, `Desktop-Aura`, and JetBrains Mono |
| screensaver | codestream's own colors and font, in PuterVIIII's `codestream.settings.py` |

Firefox and the other GTK apps keep their own theme.

The machine's `theme.settings.py` picks elecdex's theme (`THEME`: `tron`,
`amber`, `phosphor` or `white`), the fonts, each monitor's wallpaper, and the
machine's logo. The patterns are `grid`, `contour`, `hex`, `circuit`,
`halftone` and `flow`, one for every monitor (`WALLPAPER`) or one per monitor
(`WALLPAPERS`); PuterVIIII has the login screen's circuit traces on all five,
each drawn for its own size. `./setup.sh --user` applies it after a change, or:

```bash
theme/aura-theme.py --apply --settings machines/NAME/theme.settings.py              # all of it
theme/aura-theme.py --apply terminal lock --settings machines/NAME/theme.settings.py  # only those parts
theme/aura-theme.py --restore      # the look you had before
theme/aura-theme.py --palette      # the colors
```

The panel and the desktop restart for a moment to take the change. The first
`--apply` keeps the original of every settings file it changes, in
`~/.local/state/desktop-aura/theme-backup/`, and `--restore` puts them back.
`PARTS`, in the settings, leaves parts alone.

### The logo and the boot splash

<img src="docs/splash.webp" width="320" alt="The boot splash: the HonestRepair gears logo, green and blue on slate, holds still, shakes as its two gears break free and spin up, settles, turns pale cyan and teal on navy, and keeps turning">

A machine's logo (`LOGO` in its `theme.settings.py`: a square PNG, kept in
the machine's folder) is moved into the palette with its shading kept: each
colored part, picked by its hues, takes a palette color (`LOGO_COLORS`) as
light or dark as it was against that part's plain face, and the gray behind
takes another (`LOGO_GROUND`). That logo is the mark by the host name on the
login screen and the panel's menu button.

The boot splash (`aura on splash`) animates it, from the moment Plymouth
starts until the login screen takes over: the logo in its own colors, still
for a moment; then shaking, as its gears shudder, break free and spin up; the
shaking settling; the colors moving into the palette; and the gears turning
on until the login screen. Shutting down or restarting shows the turning
gears straight away. Messages (a disk check) and a password prompt, if
anything asks, show below the logo.

For that, `theme/logo.py` draws the gears' teeth again for every angle. A
gear's rings and hole look the same however far it has turned, so the logo's
own pixels stay there; the teeth are drawn as straight-sided teeth with their
faces lit from the same side at every angle, their sides showing below them
(`LOGO_DEPTH`), and the logo's bevel, outline and shadow. `LOGO_GEARS` gives
each gear's center, radii, tooth count and tooth width, and the angle of one
tooth, measured on the logo; gears with the same tooth count turn at the same
speed, the second one the other way, and the splash warns if their teeth
would run into each other. The splash's frames are drawn once (about 40
seconds) into `~/.cache/desktop-aura/splash/` and only again when the logo or
its settings change: 86 frames at 25 a second, the last 20 a seamless loop of
one tooth's turn. `SPLASH_SIZE`, `SPLASH_SECONDS` and `SPLASH_SPEED` set its
size, its timing and the gears' speed.

Plymouth waits for the graphics drivers before it shows anything. On
PuterVIIII they load 5.4 seconds into the boot and the login screen takes
over at 7.0, too soon for the whole animation, so its `machine.conf` has
`SPLASH_EARLY=yes`: the kernel option `plymouth.use-simpledrm` (in
`/etc/default/grub.d/desktop-aura-splash.cfg`) has Plymouth start at once on
the screen the BIOS uses, and spread to every monitor when the drivers load.
The BIOS's own logo, before that, is the board's and can't be animated.

## The switchboard: aura

`aura` is Desktop-Aura in one place. `setup.sh` links it into
`~/.local/bin`, and adds **Desktop-Aura** to the applications menu (System
Tools), which opens its menu in a terminal. Run alone, it shows the same menu:

```
 ⬡ DESKTOP-AURA  ·  machines/PuterVIIII

  ●  Lights        on   meters running · ckb-next and OpenRGB up
  ●  elecdex       on   5 windows open · opens at login
  ●  Screensaver   on   Codestream after 10 min
  ●  Fans          on   7 fans · cpu 56°  gpu 57°
  ●  Look          on   applied
  ●  Login screen  on   SDDM theme desktop-aura
  ●  Boot splash   on   desktop-aura · from the BIOS's screen
  ●  it87 driver   on   loaded

  1-8 a part   w fan monitor   t fan stress test
  m the switches (machine.conf)   s run setup   q quit
```

Or give it a command:

```bash
aura status               # every part: switched on or off, and what it is doing now
aura off screensaver      # switch a part off, and undo it
aura on screensaver       # switch it on, and install or update it
aura config fans          # edit this machine's fan curves, check them, apply them
aura config machine       # edit the switches themselves, then apply what changed
aura fans watch           # the fan monitor
aura fans test --quick    # the fan stress test, in 3 minutes
aura log fans             # follow a part's log (lights, fans)
aura theme palette        # elecdex's palette, in color
aura setup                # run setup.sh (aura setup --help)
```

| Part | Switch | On | Off |
|---|---|---|---|
| `lights` | `LIGHTS` | the keyboard meters and case lighting (`ckb-monitor`), with ckb-next and OpenRGB started at login | the `Desktop-Aura` user service stopped and disabled; ckb-next and OpenRGB keep running |
| `elecdex` | `ELECDEX` | elecdex on every monitor at login | it no longer opens at login; the windows open now stay |
| `screensaver` | `SCREENSAVER` | codestream in xscreensaver's list | xscreensaver blanks the screen instead; `on` puts its mode back |
| `fans` | `FANS` | the `Desktop-Aura-fans` service | the service stopped and disabled: the BIOS has the fans again (sudo) |
| `look` | `LOOK` | the TRON look on the desktop | `aura-theme.py --restore`: every file it changed, as it was |
| `login` | `LOGIN` | the login screen theme | SDDM's own theme (sudo) |
| `splash` | `SPLASH` | the [boot splash](#the-logo-and-the-boot-splash), in the initramfs; with `SPLASH_EARLY=yes`, from the BIOS's screen on | the splash from before, and the kernel option gone (sudo) |
| `it87` | `IT87` | the it87 driver, built by DKMS | `setup.sh` leaves it out; an installed driver stays (`it87/dkms-remove.sh`) |

The switches are lines in the machine's `machine.conf` (`FANS=yes`), so
they are committed with the rest of its folder, and `./setup.sh` installs
the parts that are on and skips the rest. `aura on PART` runs `./setup.sh
--only PART`. The parts that need root (fans, the login screen, the boot
splash, it87) ask
for your password in the terminal. `aura config` opens the machine's
settings file for the part in `$EDITOR` (nano if unset), copying it from
`machines/template` first if the machine has none, checks fan settings
against the hardware before they go anywhere, and offers to apply the
change.

## Machines

Each machine's folder, `machines/<name>`, holds what belongs to it alone
([`machines/README.md`](machines/README.md) has the details):

| File | What it is |
|---|---|
| `machine.conf` | its switchboard: each part on or off (`LIGHTS`, `ELECDEX`, `SCREENSAVER`, `FANS`, `LOOK`, `LOGIN`, `SPLASH`, `IT87`), whether the boot splash starts on the BIOS's screen (`SPLASH_EARLY`), more apt packages (`EXTRA_PACKAGES`), and a command the fan test's GPU load runs under (`GPU_WRAPPER`) |
| `ckb-monitor.settings.py` | its case lights (`RGB_LAYOUT`), temperature scales and sensors: any `ckb-monitor.py` constant |
| `elecdex-monitors.settings.py` | which monitor opens which elecdex profile (`SCREENS`) |
| `codestream.settings.py` | what the screensaver shows (`SOURCES`), its preset, colors and pace, and each monitor's own (`SCREENS`) |
| `fans.settings.py` | its fans and their temperature curves (`FANS`), sensors and panic temperatures, if `machine.conf` has `FANS=yes` |
| `theme.settings.py` | its look: elecdex's theme (`THEME`), fonts, each monitor's wallpaper pattern (`WALLPAPER`, `WALLPAPERS`), and its logo and the logo's gears (`LOGO`, `LOGO_GEARS`) |
| `ckb-next/`, `openrgb/`, `elecdex/profiles/` | the profiles `./setup.sh --save-profile` saved from it |

The settings files are Python: `NAME = value` lines that replace the constants
of the same name at the top of the script. `setup.sh` installs them next to the
scripts in `~/.config`, except the fan settings, which go to
`/etc/desktop-aura/` (the fan control runs as root, so its file holds plain
values only and is read, never run).

`setup.sh` uses the folder named after the computer (its hostname), unless
`--machine NAME` picked another, which it then keeps using. On a computer with
no folder yet, it makes one as a copy of `machines/template` and carries on
with the defaults: no case lighting and no it87 driver until the settings say
so, and a screensaver that shows this repo. Fill them in, save your profiles into the folder and commit it. A fork's
machines go here too, next to the others.

## Desktop tools

`setup.sh` also installs a few tools that make a machine like this easier to
look after. Nothing in Desktop-Aura needs them:

| Tool | For |
|---|---|
| `timeshift` | system snapshots: take one before a driver or kernel change |
| `smartmontools`, `nvme-cli` | disk health: `sudo smartctl -a /dev/sda`, `sudo nvme smart-log /dev/nvme0` |
| `ddcutil` | monitor settings over the cable: `ddcutil detect` lists the monitors, `ddcutil --display 1 setvcp 10 70` sets one's brightness to 70 |
| `wmctrl`, `xdotool` | moving, resizing and focusing windows from scripts |
| `shellcheck` | finds mistakes in shell scripts |

A machine's `EXTRA_PACKAGES`, in its `machine.conf`, adds more.

## Install

```bash
git clone https://github.com/zelon88/Desktop_Aura.git Desktop-Aura
cd Desktop-Aura
./setup.sh
```

Run it as your own user, from a terminal in your desktop session. It asks for
sudo when it needs it and skips anything already done, so it is safe to rerun.
In order, it:

1. picks the [machine's folder](#machines), making it from `machines/template`
   if it is new, and reads its `machine.conf`, whose
   [switches](#the-switchboard-aura) say which parts below it installs: a
   part that is off is skipped
2. installs with apt: ckb-next's build dependencies, DKMS, lm-sensors,
   pulseaudio-utils (elecdex runs its `pactl` and `parec`), Tk, Pygments and
   `xwininfo` (the screensaver), the [desktop tools](#desktop-tools), and the
   machine's `EXTRA_PACKAGES`
3. **it87** (`IT87=yes`): builds and installs the [it87 sensor
   driver](#the-it87-sensor-driver) with DKMS, loads it now and at every boot,
   and installs the board's sensor names
4. **fans** (`FANS=yes`): installs the [fan control](#fan-control): checks its
   settings against the hardware, installs it, and enables and starts
   `Desktop-Aura-fans.service`
5. **lights** (`LIGHTS=yes`):
   - builds and installs [ckb-next](https://github.com/ckb-next/ckb-next)
     0.6.2 from source, unless that version or newer is already installed
   - enables `ckb-next-daemon` at boot, with a drop-in
     (`/etc/systemd/system/ckb-next-daemon.service.d/desktop-aura.conf`) that
     turns off its automatic restart
   - downloads and installs [OpenRGB](https://openrgb.org) 1.1 with its
     Effects and Hardware Sync plugins, and the hidapi build it needs, from
     OpenRGB's Codeberg releases (each file checked against a SHA-256 kept in
     `setup.sh`), unless they are installed
   - installs the ckb-next profile saved in the machine's folder, but only if
     you don't have one yet
   - makes your ckb-next profile [Desktop-Aura › Main](#the-ckb-next-profile),
     cleaning it up the first time. ckb-next is closed for this (it saves your
     profile as it quits), your profile is backed up next to itself, and
     ckb-next is started again.
   - installs OpenRGB's settings and zone layout saved in the machine's
     folder, but only the files you don't have yet; has OpenRGB make the
     [Desktop-Aura profile](#openrgb-at-login) if it doesn't exist, and sets
     OpenRGB to load it when it opens and after sleep. OpenRGB has to be
     closed for this part: if it is running, `setup.sh` says so and leaves it
     for the next run.
   - sets ckb-next and OpenRGB (with its SDK server on) to start at login once
     the tray is up, and starts them now if they aren't running
   - installs `ckb-monitor.py` and the machine's settings for it to
     `~/.config/`, and enables `Desktop-Aura.service`
6. **elecdex** (`ELECDEX=yes`): downloads and installs elecdex 0.1.13 from its
   GitHub releases, unless that version or newer is installed; sets it to open
   on every monitor at login, with the machine's `SCREENS`; and opens it on
   any monitor that doesn't have it
7. **screensaver** (`SCREENSAVER=yes`): installs the
   [screensaver](#the-screensaver) and the machine's settings for it to
   `~/.config/`, and adds it to xscreensaver's list
8. **look** (`LOOK=yes`): downloads elecdex's three fonts (Chakra Petch, Saira
   Condensed, JetBrains Mono) from Google Fonts' repository, checked against
   SHA-256 sums kept in `setup.sh`, into `~/.local/share/fonts/desktop-aura/`,
   and applies [the look](#the-look) from the machine's `theme.settings.py`
9. **login** (`LOGIN=yes`): installs the matching login screen as the SDDM
   theme `desktop-aura` and makes it SDDM's theme
10. **splash** (`SPLASH=yes`): draws the [boot splash](#the-logo-and-the-boot-splash)
    from the machine's logo (if `theme.settings.py` has one), installs it as
    the Plymouth theme `desktop-aura`, makes it the boot splash and rebuilds
    the initramfs; with `SPLASH_EARLY=yes`, adds `plymouth.use-simpledrm` to
    the kernel's options and runs `update-grub`
11. links [`aura`](#the-switchboard-aura) into `~/.local/bin`, adds it to the
    applications menu, and shows `aura status`

| Option | Does |
|---|---|
| `--user` | only the steps that need no sudo: the lights' profiles, autostart and `ckb-monitor`, elecdex's autostart, the screensaver, the look and `aura`. Use it after a `git pull`, or after editing a script or the machine's settings. |
| `--only PART` | only one part (`it87`, `fans`, `lights`, `elecdex`, `screensaver`, `look`, `login`, `splash`), if its switch is on, with sudo where it needs it. `aura on PART` and `aura config PART` run this. |
| `--profile` | replaces your ckb-next profile and OpenRGB settings with the ones saved in the machine's folder (yours are backed up next to them). ckb-next is closed and restarted for it; quit OpenRGB first. |
| `--save-profile` | copies your current ckb-next profile, OpenRGB settings and each monitor's elecdex settings and layouts into the machine's folder, so you can commit them |
| `--machine NAME` | uses `machines/NAME` from now on, on this computer; combines with the others |

## Day to day

`aura` covers most of it: `aura status`, `aura on`/`off PART`, `aura config
PART`, `aura log PART`, `aura fans watch`. Underneath:

```bash
systemctl --user status Desktop-Aura      # is it running?
journalctl --user -u Desktop-Aura -f      # its log
systemctl --user stop Desktop-Aura        # stop (clears its keys; case lights keep their last colors)
systemctl --user start Desktop-Aura       # start again
systemctl --user disable Desktop-Aura     # don't start at login
```

- **Check every key:** stop the service, then run `~/.config/ckb-monitor.py --test`.
  It lights each key in turn and prints its name.
- **See the temperatures:** `~/.config/ckb-monitor.py --temps`
- **See the case lights:** `~/.config/ckb-monitor.py --rgb-list` (OpenRGB has to
  be running)
- **Keyboard only:** add `--no-rgb` to `ExecStart` in
  `~/.config/systemd/user/Desktop-Aura.service`, then
  `systemctl --user daemon-reload && systemctl --user restart Desktop-Aura`.
  `--no-mic` there leaves the microphones alone.
- **Change the case lighting, scales or sensors for this machine:** edit its
  `ckb-monitor.settings.py`, then run `./setup.sh --user`. For every machine,
  edit `ckb-monitor.py` instead.
- **Keep lighting or elecdex changes:** run `./setup.sh --save-profile` and
  commit the machine's folder.
- **Reopen elecdex windows you closed:** `~/.config/elecdex-monitors.py`. It
  opens only the ones that are closed.
- **Watch the screensaver:** `~/.config/codestream.py` in a window, or
  `xscreensaver-command -activate` to start xscreensaver now.
- **See the fans:** `aura fans watch` (live) or `aura fans status`.
- **Change the look:** `aura config look` (edit the machine's
  `theme.settings.py` and apply it). `aura off look` goes back to the look
  you had.
- **Stop autostarting ckb-next, OpenRGB or elecdex:** delete its file in
  `~/.config/autostart/`. For ckb-next you can also untick "Start ckb-next at
  login" in its settings.

## Troubleshooting

- **A key stays dark:** run `--test` (above). If a key doesn't light there,
  either it isn't in the Pipe animation's key list, or an animation listed
  below Pipe covers it.
- **Nothing lights, and the log says "Waiting for /tmp/ckbpipe000":** ckb-next
  isn't running, or the current mode has no Pipe animation.
- **The meters went dark and Esc stopped beating:** `ckb-monitor` has stopped
  (its log says why). Run `systemctl --user start Desktop-Aura`. If they froze
  lit instead, it hung: `systemctl --user restart Desktop-Aura`.
- **The profile is still called Demo:** `setup.sh` hasn't run since this
  version. Run `./setup.sh --user`, and check that it prints "renamed
  Desktop-Aura".
- **The case lights don't change, and the log says "RGB_LAYOUT is empty":**
  the machine's settings don't name any lights yet ([the case
  lighting](#the-case-lighting)).
- **The case lights don't change, and the log says "OpenRGB: no connection":**
  OpenRGB isn't running, or its SDK server is off. Start it with
  `openrgb --startminimized --server`, or press Start Server on its SDK Server
  tab.
- **A case light shows the wrong thing, or stays dark:** run `--rgb-list`. The
  log also names any `RGB_LAYOUT` line whose device or zone OpenRGB doesn't have.
- **The log says a settings file "sets X, which isn't a setting":** a typo in
  the machine's settings; the line is ignored until it is fixed.
- **The media keys never light:** check that the mic isn't muted, in your
  sound settings or on the mic itself, and that `wpctl status` lists it under
  Sources. If the log says "can't list microphones", `ckb-monitor` can't reach
  PipeWire. See [the microphone keys](#the-microphone-keys).
- **`--temps` says the case comes from the "hottest NVMe drive":** no board
  sensor is labeled as the case. If the board has an ITE chip, the it87 driver
  may be missing: `lsmod | grep it87` shows whether it is loaded, and
  `dkms status it87` whether it is built for the running kernel ([the it87
  sensor driver](#the-it87-sensor-driver)). Otherwise, pick the sensor in
  `SENSOR_OVERRIDES`.
- **ckb-next's tray icon is missing after login:** turning "Start ckb-next at
  login" off and back on in ckb-next rewrites its autostart file without the
  line that makes it wait for the tray. Run `./setup.sh --user` to put it back.
- **An elecdex window opens on the wrong monitor:** run
  `~/.config/elecdex-monitors.py --list` to see how the monitors are numbered,
  then fix `SCREENS` ([above](#elecdex-on-every-monitor)). If it only happens at
  login, the desktop was still arranging the monitors: the launcher waits for
  them to hold still for 2 seconds (`SETTLE_SECONDS`), which you can raise.
- **An elecdex window looks washed out, or changes when you click it:** it
  was opened before the launcher forced sRGB ([above](#elecdex-on-every-monitor)),
  or by something else. Close it and run `~/.config/elecdex-monitors.py`,
  which opens it again on its monitor.
- **OpenRGB starts twice at login:** OpenRGB's own Start at Login setting is
  on as well. Turn one off; `setup.sh` steps aside when OpenRGB's own is on.
- **Codestream isn't in xscreensaver's list:** `setup.sh` only adds it to an
  existing `~/.xscreensaver`. Open `xscreensaver-settings` once, which makes
  that file, then run `./setup.sh --user`.
- **The screensaver shows a "git clone:" line:** that repository couldn't be
  cloned (no network, a private repository, or a typo in `SOURCES`). The other
  sources still show, and it tries again the next time it starts.
- **`setup.sh` uses the wrong machine's folder:** its first step names the
  folder. `./setup.sh --machine NAME` picks the right one.
- **The fans run flat out:** a sensor can't be read, a fan stopped turning, or
  a temperature passed its `PANIC` line. `journalctl -u Desktop-Aura-fans`
  says which; `fans/aura-fans.py --status` shows each fan's reason.
- **The fan control won't start, and says a fan or sensor wasn't found:** the
  sensor driver isn't loaded (`lsmod | grep it87`), or a name in
  `fans.settings.py` doesn't match. `fans/aura-fans.py --check` lists what it
  finds.
- **A program's text is in another font:** the fonts aren't installed yet, or
  the program doesn't follow the desktop's font. `fc-list | grep -i chakra`
  shows whether they are; `./setup.sh --user` installs them.
- **The old look is back after an update:** some programs rewrite their
  settings. `./setup.sh --user` applies the look again.

## Files

| File | Installed to |
|---|---|
| `ckb-monitor.py` | `~/.config/ckb-monitor.py` |
| `systemd/Desktop-Aura.service` | `~/.config/systemd/user/` |
| `systemd/ckb-next-daemon.conf` | `/etc/systemd/system/ckb-next-daemon.service.d/desktop-aura.conf` |
| `autostart/ckb-next.autostart.desktop` | `~/.config/autostart/` (only if missing; otherwise the tray line is appended) |
| `autostart/desktop-aura-openrgb.desktop` | `~/.config/autostart/` (unless OpenRGB's own Start at Login is on) |
| `autostart/elecdex.desktop` | `~/.config/autostart/`, with your home folder filled in |
| `elecdex/elecdex-monitors.py` | `~/.config/elecdex-monitors.py`, with the path of the machine's `elecdex/profiles/` filled in |
| `Screensavers/codestream.py` | `~/.config/codestream.py`, with the repo's path filled in, and a line in `~/.xscreensaver`'s program list |
| `ckb-next/aura-profile.py` | not installed: `setup.sh` runs it to set up the Desktop-Aura profile |
| `openrgb/aura-openrgb.py` | not installed: `setup.sh` runs it to have OpenRGB load the Desktop-Aura profile |
| `it87/` (the driver's source) | `/usr/src/it87-v2.0-28-g894c410-aura1/`, which DKMS builds into the kernel's modules (`IT87=yes` only) |
| `it87/Sensors configs/Gigabyte/` | not installed: `setup.sh` runs its `install-sensorsd.sh` to make `/etc/sensors.d/gigabyte-it87.conf` |
| `fans/aura-fans.py` | `/usr/local/libexec/desktop-aura-fans` (`FANS=yes` only) |
| `systemd/Desktop-Aura-fans.service` | `/etc/systemd/system/` (`FANS=yes` only) |
| `theme/aura-theme.py`, `theme/patterns.py`, `theme/templates/` | not installed: `setup.sh` runs it, and it writes `~/.local/share/themes/Desktop-Aura/` (Openbox), `~/.local/share/lxqt/themes/Desktop-Aura/`, `~/.local/share/qterminal/color-schemes/`, `~/.local/share/desktop-aura/wallpapers/`, and settings in `~/.config/lxqt/`, `~/.config/openbox/`, `~/.config/pcmanfm-qt/`, `~/.config/qterminal.org/`, `~/.Xresources` and `~/.xscreensaver` |
| `theme/login/` | `/usr/share/sddm/themes/desktop-aura/`, with the palette, a wallpaper, the logo and the fonts added; `/etc/sddm.conf.d/30-desktop-aura.conf` makes it SDDM's theme |
| `theme/logo.py`, `theme/splash/` | `/usr/share/plymouth/themes/desktop-aura/` (`SPLASH=yes` only): the script with its numbers filled in and the frames, drawn into `~/.cache/desktop-aura/splash/` first; the `default.plymouth` alternative points at it, and the initramfs holds a copy |
| (`SPLASH_EARLY=yes`) | `/etc/default/grub.d/desktop-aura-splash.cfg`, then `update-grub` |
| the fonts | `~/.local/share/fonts/desktop-aura/`, downloaded by `setup.sh` |
| `machines/<name>/machine.conf` | not installed: `setup.sh` and `aura` read it |
| `machines/<name>/ckb-monitor.settings.py` | `~/.config/ckb-monitor.settings.py` |
| `machines/<name>/elecdex-monitors.settings.py` | `~/.config/elecdex-monitors.settings.py` |
| `machines/<name>/codestream.settings.py` | `~/.config/codestream.settings.py` |
| `machines/<name>/fans.settings.py` | `/etc/desktop-aura/fans.settings.py` (`FANS=yes` only) |
| `machines/<name>/theme.settings.py` | not installed: `setup.sh` runs `aura-theme.py` with it |
| `machines/<name>/ckb-next/ckb-next.conf` | `~/.config/ckb-next/` (only if missing, or with `--profile`) |
| `machines/<name>/openrgb/OpenRGB.json`, `Configuration.json` | `~/.config/OpenRGB/` (only if missing, or with `--profile`) |
| `machines/<name>/elecdex/profiles/` | not installed: the launcher makes a missing elecdex profile from its saved copy here |
| `machines/template/` | not installed: a new machine's folder starts as a copy of it |
| `aura` | `~/.local/bin/aura`, a link to it |
| `app/desktop-aura.desktop` | `~/.local/share/applications/`, with the repo's path filled in |
| `app/desktop-aura.svg` | `~/.local/share/icons/hicolor/scalable/apps/`: Desktop-Aura's mark, also the one at the top of this page |
| `fans/fan-test.py` | not installed: `aura fans test` and `aura fans watch` run it from the repo |
| `docs/` | not installed: the pictures in this README |
| `LICENSE` | not installed: the GPL-3.0, which covers everything here but `it87/` |

A machine's `ckb-next/ckb-next.conf` is keyed by the keyboard's serial number,
so it applies to the same keyboard on any machine. That serial is visible to
anyone who can see this repo, and so are the motherboard controller's serial
and USB location in `openrgb/Configuration.json`, the web pages in the elecdex
layouts (`elecdex/profiles/`), the screensaver's `SOURCES` and the machine's
name.

## Credits

[ckb-next](https://github.com/ckb-next/ckb-next) (GPL-2.0) drives the keyboard,
[OpenRGB](https://codeberg.org/OpenRGB/OpenRGB) (GPL-2.0) drives the case
lighting, and [elecdex](https://github.com/kurouna/elecdex) (GPL-3.0) is by
kurouna. All three are downloaded from their own projects by `setup.sh`, not
stored here. The [it87](https://github.com/frankcrawford/it87) driver (GPL-2.0)
reads the board's sensors; `it87/` is a copy of it, with its license in
`it87/COPYING`. [Pygments](https://pygments.org) (BSD-2-Clause) colors the
screensaver's code, and [XScreenSaver](https://www.jwz.org/xscreensaver/) by
Jamie Zawinski runs it; both come from Ubuntu's packages. The look's colors are
elecdex's, and its fonts are [Chakra Petch](https://fonts.google.com/specimen/Chakra+Petch)
by Cadson Demak, [Saira](https://fonts.google.com/specimen/Saira+Condensed) by
Omnibus-Type and [JetBrains Mono](https://www.jetbrains.com/lp/mono/) by
JetBrains, all three under the SIL Open Font License and downloaded by
`setup.sh` from Google Fonts' repository, not stored here.

## License

Desktop-Aura is free software under the
[GNU General Public License, version 3](LICENSE) (GPL-3.0). The copy of the
it87 driver in `it87/` keeps its own license, GPL-2.0-or-later
(`it87/COPYING`).

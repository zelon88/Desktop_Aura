# Desktop-Aura

Turns a Corsair RGB keyboard into a live system monitor, colors the case
lighting by temperature, and opens the [elecdex](https://github.com/kurouna/elecdex)
sci-fi terminal on every monitor. Everything starts at boot or login on
Lubuntu / Ubuntu 24.04, and one script, `setup.sh`, installs it all on a fresh
machine.

| Piece | What it does | Starts | How |
|---|---|---|---|
| `ckb-next-daemon` | Corsair keyboard driver | at boot | system service, from the ckb-next install |
| `ckb-next` | keyboard lighting app, in the system tray | at login, once the tray is up | `~/.config/autostart/ckb-next.autostart.desktop` |
| `OpenRGB` | drives the motherboard and cooler lighting; its SDK server takes colors from `ckb-monitor` | at login, in the tray once it is up | `~/.config/autostart/desktop-aura-openrgb.desktop` |
| `ckb-monitor.py` | draws the keyboard meters through ckb-next's Pipe animation, and sends temperature colors to OpenRGB | at login | `Desktop-Aura.service` (systemd user service) |
| `elecdex` | sci-fi terminal and system monitor, one window per monitor | at login | `~/.config/autostart/elecdex.desktop`, which runs `elecdex-monitors.py` |

**Nothing restarts on its own.** Kill any of them and it stays dead until the
next boot or login, or until you start it yourself. If OpenRGB isn't running,
`ckb-monitor` keeps the keyboard going and checks for OpenRGB every few seconds.

**Contents:** [What it needs](#what-it-needs) ·
[The keyboard](#the-keyboard) · [The case lighting](#the-case-lighting) ·
[elecdex on every monitor](#elecdex-on-every-monitor) · [Install](#install) ·
[Day to day](#day-to-day) · [Troubleshooting](#troubleshooting) ·
[Files](#files) · [Credits](#credits)

## What it needs

- **Lubuntu or Ubuntu 24.04**, on amd64 for the OpenRGB packages. The login
  entries wait for the LXQt panel's tray; elecdex can only pick a monitor in an
  X11 session.
- **A Corsair keyboard that ckb-next supports.** The meters use full-size key
  names (F-keys, numpad, media keys). The profile set-up is for the K70 RGB
  MK.2 (US) and leaves other keyboards alone.
- **Lights that OpenRGB can drive**, for the case lighting. `RGB_LAYOUT` in
  `ckb-monitor.py` names this machine's: a Gigabyte X570 AORUS ULTRA and an AMD
  Wraith Prism. Change it for yours.
- **An NVIDIA GPU with its driver (`nvidia-smi`) or an AMD GPU (`amdgpu`)**, for
  the GPU meter and temperature. Without either, the numpad stays dark and the
  GPU lights stay dim gray.

## The keyboard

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
| ↑, ↓ | memory paging | page-in (disk to RAM), page-out (RAM to disk) |
| ← | major page faults | a program had to wait for a page to come from disk |
| → | page allocations | lit above 256 MiB/s; at idle it only blinks now and then |
| numpad | GPU usage | fills from the bottom row up |
| Esc | heartbeat | beats faster and redder with CPU load; freezes if `ckb-monitor` dies |
| Stop, Prev, Play, Next | microphone | a little spectrum in violet, bass on Stop to treble on Next ([below](#the-microphone-keys)) |
| every other key | faint white | the keys' base color, under everything else ([below](#the-ckb-next-profile)) |

When it starts, every meter sweeps up and back down once, which is also a quick
check that every key lights. Colors, speeds and full-scale points are constants
at the top of `ckb-monitor.py`.

F1 comes on at about 5% CPU and goes out below 3%, so on a busy desktop it is
lit nearly all the time. That is real load: three elecdex windows alone keep
this machine above 8%, one F-key's worth.

### The ckb-next profile

ckb-next keeps its profiles in `~/.config/ckb-next/ckb-next.conf`, an INI file
it rewrites as it quits. `setup.sh` makes the profile in use **Desktop-Aura**,
with **Main** as its mode, and keeps both first and current.
`ckb-next/aura-profile.py` does the work while ckb-next is closed. The first
time, it also cleans the profile up:

- it renames ckb-next's *Demo* profile to Desktop-Aura
- it removes Demo's other modes (*Music*, *Breathing*, *Trippy*), so the
  profile switch key can't leave the meters behind. Modes you made are kept.
- it sets every key's base color to a 7% white (`#121212`)
- it makes the Spectrum layer's black background transparent, so it no longer
  hides the base color on the letter keys

After that, `setup.sh` only checks that Desktop-Aura is still first and current
and that the Mic layer is there, so changes you make in ckb-next stay.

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
| 4 | **Mic (Music Visualization)** | Stop, Prev, Play, Next | added by Desktop-Aura: follows the microphone |
| 5 | Type lighting (Gradient) | all | flashes the key you press |

- **Brighter or dimmer background:** in the Lighting tab, select all keys (or
  just some) and pick a color: `#121212` is 7%, `#262626` is 15%, black turns
  it off. The Brightness menu next to it dims everything, meters included.
- **Setting the meters up by hand:** add a **Pipe** animation to the mode
  (leave `fifonum` at 0) and give it every key in the keyboard table.
- **Removing the Mic layer:** `setup.sh` puts it back if it is missing. To keep
  it gone, delete it and don't rerun `setup.sh`, or remove that part of
  `ckb-next/aura-profile.py`.

### The microphone keys

*Mic* listens to the default input device, which is the microphone jack unless
you choose another in your sound settings. Each key is one band of the
spectrum, bass on Stop to treble on Next, and lights violet for a moment when
its band is loud. With nothing plugged in, or in silence, the base color shows.
In its settings:

- **Sensitivity** (20 here): lower lights the keys at quieter sounds.
- **Single colour**: all four glow together with the volume instead.

ckb-next looks up the default input when the animation starts. After you plug
in a USB microphone or change the default input, switch modes and back (or
restart ckb-next) for the keys to follow it.

## The case lighting

Each light takes the green → red color of a temperature and pulses once it
reaches the red end of its scale. The front panel strip shows all four at once,
as a gradient from the hottest at the bottom to the coolest at the top.

| Light (OpenRGB device: zone) | Shows |
|---|---|
| AMD Wraith Prism: logo, fan and ring | CPU |
| X570 AORUS ULTRA: LED_CPU | CPU |
| X570 AORUS ULTRA: PCI-E Accent | GPU |
| X570 AORUS ULTRA: I/O Cover | memory |
| X570 AORUS ULTRA: LED_C1/LED_C2 | case |
| X570 AORUS ULTRA: D_LED1 strip | four bands: CPU · GPU · memory · case |
| X570 AORUS ULTRA: D_LED2, the front panel strip | all four as a gradient, hottest at the bottom ([below](#the-front-panel-gradient)) |

| Metric | Source on this machine | Green at | Red at |
|---|---|---|---|
| CPU | `k10temp` Tdie | 40 °C | 85 °C |
| GPU | `nvidia-smi` | 35 °C | 85 °C |
| memory | memory use | 0% | 100% |
| case | the hottest NVMe drive | 30 °C | 70 °C |

Memory and case aren't real temperatures here, because Linux can't read a
sensor for either on this board:

- **Memory:** a DIMM temperature sensor would sit on the motherboard's SMBus,
  and the `i2c-piix4` driver finds no SMBus adapter. So the memory light shows
  memory use instead, like the 1 … 0 keys.
- **Case:** `gigabyte-wmi` loads but reports no usable sensors, and the kernel's
  `it87` driver isn't loaded. So the case light follows the NVMe drives, which
  sit in the case air (they also warm up under heavy disk use).

If a sensor turns up later, for example after loading a newer `it87` driver,
`ckb-monitor` picks it up by itself the next time it starts: a DIMM sensor
(`jc42`, `spd5118`) for memory, scaled 30–70 °C, or a board sensor labeled
System, SYSTIN, Ambient or Case for the case, scaled 25–50 °C. To choose one by
hand, set `SENSOR_OVERRIDES` in `ckb-monitor.py`. `ckb-monitor.py --temps`
shows what it reads and from where.

`RGB_LAYOUT` in `ckb-monitor.py` says which light shows what, and `--rgb-list`
prints OpenRGB's devices and zones next to what each one shows. LEDs that
`RGB_LAYOUT` doesn't mention are left alone.

OpenRGB's own effects and its Hardware Sync plugin set colors too. Leave them
off for the lights above, or the two will take turns.

### The front panel gradient

The four readings are sorted by level, hottest first, and spread evenly up the
strip: the hottest at the bottom, the coolest at the top, blended in between.
A light that can't be read (no GPU, say) drops out. The part of the strip
nearest a reading at the red end of its scale pulses.

- **Which end is the bottom:** `ckb-monitor` puts the hottest reading at the
  strip's first LED (`HOT_FIRST` in the D_LED2 line of `RGB_LAYOUT`). When it
  starts, the strip fills from that end and empties back into it. If it fills
  from the top, change `HOT_FIRST` to `HOT_LAST` and run `./setup.sh --user`.
- **Strip length:** OpenRGB has the D_LED2 header sized to 90 LEDs (three
  30-LED segments), so the gradient repeats every 30 LEDs to fit a 30-LED strip.
  For a strip of another length, change the `30` at the end of that line.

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

## elecdex on every monitor

elecdex allows one window per profile, and a profile (settings, theme, saved
layouts, the current layout) lives in a folder of its own. So
`elecdex-monitors.py` opens one elecdex per monitor, each with its own folder:

| Monitor (from the left) | Profile | Starts on |
|---|---|---|
| 1 | `~/.config/elecdex-left` | the *earth* layout |
| 2 | `~/.config/elecdex`, elecdex's own | whatever it was on |
| 3 | `~/.config/elecdex-right` | the *network* layout |

- **Separate windows:** pick a layout or theme in one window and the others
  don't change. Opening elecdex from the menu brings up the middle one.
- **New profiles** start as a copy of elecdex's own settings, theme and saved
  layouts. Sign-ins and API keys aren't copied: enter them again in the window
  that needs them. The GitHub, AWS and earthquake notifications are off in the
  copies, so each alert pops up once, not three times.
- **Which monitor gets what:** monitors are counted from the left, the way
  elecdex's own `--monitor=N` counts them. Edit `SCREENS` in
  `elecdex/elecdex-monitors.py` and run `./setup.sh --user`. The layout only
  matters when a profile is first made. To start a profile over, close its
  window, delete its folder and run `~/.config/elecdex-monitors.py`.
- **Missing monitors** are skipped. Otherwise elecdex would put that window on
  top of the middle one.
- `~/.config/elecdex-monitors.py --list` shows the monitors and which profiles
  are open.
- In a Wayland session elecdex can't choose a monitor, so only its own profile
  opens there.

## Install

```bash
git clone https://github.com/zelon88/Desktop_Aura.git Desktop-Aura
cd Desktop-Aura
./setup.sh
```

Run it as your own user, from a terminal in your desktop session. It asks for
sudo when it needs it and skips anything already done, so it is safe to rerun.
In order, it:

1. installs ckb-next's build dependencies with apt
2. builds and installs [ckb-next](https://github.com/ckb-next/ckb-next) 0.6.2
   from source, unless that version or newer is already installed
3. enables `ckb-next-daemon` at boot, with a drop-in
   (`/etc/systemd/system/ckb-next-daemon.service.d/desktop-aura.conf`) that
   turns off its automatic restart
4. downloads and installs elecdex 0.1.13 from its GitHub releases, unless that
   version or newer is installed
5. downloads and installs [OpenRGB](https://openrgb.org) 1.1 with its Effects
   and Hardware Sync plugins, and the hidapi build it needs, from OpenRGB's
   Codeberg releases (each file checked against a SHA-256 kept in `setup.sh`),
   unless they are installed
6. installs the ckb-next profile from `ckb-next/ckb-next.conf`, but only if you
   don't have one yet
7. makes your ckb-next profile [Desktop-Aura › Main](#the-ckb-next-profile),
   cleaning it up the first time. ckb-next is closed for this (it saves your
   profile as it quits), your profile is backed up next to itself, and ckb-next
   is started again.
8. installs OpenRGB's settings and zone layout from `openrgb/`, but only the
   files you don't have yet; has OpenRGB make the
   [Desktop-Aura profile](#openrgb-at-login) if it doesn't exist, and sets
   OpenRGB to load it when it opens and after sleep. OpenRGB has to be closed
   for this part: if it is running, `setup.sh` says so and leaves it for the
   next run.
9. sets ckb-next and OpenRGB (with its SDK server on) to start at login once the
   tray is up, and elecdex to open on every monitor at login; starts ckb-next
   and OpenRGB now if they aren't running, and opens elecdex on any monitor that
   doesn't have it
10. installs `ckb-monitor.py` to `~/.config/` and enables `Desktop-Aura.service`

| Option | Does |
|---|---|
| `--user` | only steps 6–10, with no sudo. Use it after a `git pull`, or after editing `ckb-monitor.py` or `elecdex-monitors.py`. |
| `--profile` | replaces your ckb-next profile and OpenRGB settings with the repo's (yours are backed up next to them). ckb-next is closed and restarted for it; quit OpenRGB first. |
| `--save-profile` | copies your current ckb-next profile and OpenRGB settings into the repo, so you can commit them |

## Day to day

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
- **Change the meters or the case lighting:** edit `ckb-monitor.py` here, then
  run `./setup.sh --user`.
- **Keep lighting changes:** run `./setup.sh --save-profile` and commit.
- **Reopen elecdex windows you closed:** `~/.config/elecdex-monitors.py`. It
  opens only the ones that are closed.
- **Stop autostarting ckb-next, OpenRGB or elecdex:** delete its file in
  `~/.config/autostart/`. For ckb-next you can also untick "Start ckb-next at
  login" in its settings.

## Troubleshooting

- **A key stays dark:** run `--test` (above). If a key doesn't light there,
  either it isn't in the Pipe animation's key list, or an animation listed
  below Pipe covers it.
- **Nothing lights, and the log says "Waiting for /tmp/ckbpipe000":** ckb-next
  isn't running, or the current mode has no Pipe animation.
- **The meters froze and Esc stopped beating:** `ckb-monitor` has stopped.
  Run `systemctl --user start Desktop-Aura`.
- **The profile is still called Demo:** `setup.sh` hasn't run since this
  version. Run `./setup.sh --user`, and check that it prints "renamed
  Desktop-Aura".
- **The case lights don't change, and the log says "OpenRGB: no connection":**
  OpenRGB isn't running, or its SDK server is off. Start it with
  `openrgb --startminimized --server`, or press Start Server on its SDK Server
  tab.
- **A case light shows the wrong thing, or stays dark:** run `--rgb-list`. The
  log also names any `RGB_LAYOUT` line whose device or zone OpenRGB doesn't have.
- **The media keys never light:** check that the right input is the default in
  your sound settings and isn't muted, then see [the microphone
  keys](#the-microphone-keys).
- **ckb-next's tray icon is missing after login:** turning "Start ckb-next at
  login" off and back on in ckb-next rewrites its autostart file without the
  line that makes it wait for the tray. Run `./setup.sh --user` to put it back.
- **An elecdex window opens on the wrong monitor:** run
  `~/.config/elecdex-monitors.py --list` to see how the monitors are numbered,
  then fix `SCREENS` ([above](#elecdex-on-every-monitor)). If it only happens at
  login, the desktop was still arranging the monitors: the launcher waits for
  them to hold still for 2 seconds (`SETTLE_SECONDS`), which you can raise.
- **OpenRGB starts twice at login:** OpenRGB's own Start at Login setting is
  on as well. Turn one off; `setup.sh` steps aside when OpenRGB's own is on.

## Files

| File | Installed to |
|---|---|
| `ckb-monitor.py` | `~/.config/ckb-monitor.py` |
| `systemd/Desktop-Aura.service` | `~/.config/systemd/user/` |
| `systemd/ckb-next-daemon.conf` | `/etc/systemd/system/ckb-next-daemon.service.d/desktop-aura.conf` |
| `autostart/ckb-next.autostart.desktop` | `~/.config/autostart/` (only if missing; otherwise the tray line is appended) |
| `autostart/desktop-aura-openrgb.desktop` | `~/.config/autostart/` (unless OpenRGB's own Start at Login is on) |
| `autostart/elecdex.desktop` | `~/.config/autostart/`, with your home folder filled in |
| `elecdex/elecdex-monitors.py` | `~/.config/elecdex-monitors.py` |
| `ckb-next/ckb-next.conf` | `~/.config/ckb-next/` (only if missing, or with `--profile`) |
| `ckb-next/aura-profile.py` | not installed: `setup.sh` runs it to set up the Desktop-Aura profile |
| `openrgb/OpenRGB.json`, `openrgb/Configuration.json` | `~/.config/OpenRGB/` (only if missing, or with `--profile`) |
| `openrgb/aura-openrgb.py` | not installed: `setup.sh` runs it to have OpenRGB load the Desktop-Aura profile |

`ckb-next/ckb-next.conf` is keyed by the keyboard's serial number, so it applies
to the same keyboard on any machine. That serial is visible to anyone who can
see this repo, and so are the motherboard controller's serial and USB location
in `openrgb/Configuration.json`.

## Credits

[ckb-next](https://github.com/ckb-next/ckb-next) (GPL-2.0) drives the keyboard,
[OpenRGB](https://codeberg.org/OpenRGB/OpenRGB) (GPL-2.0) drives the case
lighting, and [elecdex](https://github.com/kurouna/elecdex) (GPL-3.0) is by
kurouna. All three are downloaded from their own projects by `setup.sh`, not
stored here.

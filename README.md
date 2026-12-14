# Desktop-Aura

Turns a Corsair RGB keyboard into a live system monitor, colors the case
lighting by temperature, and runs the [elecdex](https://github.com/kurouna/elecdex)
sci-fi terminal beside them. Everything starts at boot or login on Lubuntu /
Ubuntu 24.04, and one script, `setup.sh`, installs it all on a fresh machine.

| Piece | What it does | Starts | How |
|---|---|---|---|
| `ckb-next-daemon` | Corsair keyboard driver | at boot | system service, from the ckb-next install |
| `ckb-next` | keyboard lighting app, lives in the system tray | at login, once the tray is up | `~/.config/autostart/ckb-next.autostart.desktop` |
| `OpenRGB` | drives the motherboard and cooler lighting; its SDK server takes colors from `ckb-monitor` | at login, in the tray once it is up | `~/.config/autostart/desktop-aura-openrgb.desktop` |
| `ckb-monitor.py` | draws the keyboard meters through ckb-next's Pipe animation, and sends temperature colors to OpenRGB | at login | `Desktop-Aura.service` (systemd user service) |
| `elecdex` | sci-fi terminal and system monitor | at login | `~/.config/autostart/elecdex.desktop` |

**Nothing restarts on its own.** Kill any of them and it stays dead until the
next boot or login, or until you start it yourself. If OpenRGB isn't running,
`ckb-monitor` keeps the keyboard going and quietly checks for OpenRGB every few
seconds.

## The keyboard

Each meter is a bar: more keys light as the value rises, and the whole bar shifts
green → yellow → orange → red with it. Bars glide (quick to rise, slower to
fall), and the next key in line fades in between steps.

| Keys | Shows | Notes |
|---|---|---|
| F1 … F12 | CPU usage | a dimmer peak marker holds the recent high for a second |
| ~ and Backspace | CPU bookends | always on in the CPU bar's color; Backspace blinks while the CPU is pegged (95%+) |
| 1 … 0 | memory used | pulses at 90%+ or while the system is swapping |
| PrtScn, ScrLk, Pause | memory I/O | how fast the kernel hands out memory pages, log scale |
| Ins, Home, PgUp | NVMe I/O | all NVMe drives, read + write, log scale |
| Del, End, PgDn | other disk I/O | SATA, USB, SD and virtio disks, read + write, log scale |
| numpad | GPU usage | fills from the bottom row up, with a peak marker |
| Esc | heartbeat | beats faster and redder with CPU load; freezes if `ckb-monitor` dies |
| Stop, Prev, Play, Next | microphone | a little spectrum, bass on Stop to treble on Next, in violet ([below](#the-microphone-keys)) |
| every key | faint white | a steady 7% white under everything else ([below](#the-layers)) |

When it starts, every meter sweeps up and back down once, which is also a quick
check that every key lights. Colors, speeds and full-scale points are constants
at the top of `ckb-monitor.py`.

## The case lighting

Each light takes the green → red color of a temperature, and pulses once it
reaches the red end of its scale.

| Light (OpenRGB device / zone) | Shows |
|---|---|
| AMD Wraith Prism: logo, fan and ring | CPU |
| X570 AORUS ULTRA: LED_CPU | CPU |
| X570 AORUS ULTRA: PCI-E Accent | GPU |
| X570 AORUS ULTRA: I/O Cover | memory |
| X570 AORUS ULTRA: LED_C1/LED_C2 | case |
| X570 AORUS ULTRA: D_LED1 and D_LED2 strips | four bands, CPU · GPU · memory · case |

| Metric | Source here | Green at | Red at |
|---|---|---|---|
| CPU | `k10temp` Tdie | 40 °C | 85 °C |
| GPU | `nvidia-smi` | 35 °C | 85 °C |
| memory | memory use, 0–100% | | |
| case | the hottest NVMe drive | 30 °C | 70 °C |

Memory and case aren't real temperatures on this machine, because Linux can't
read a sensor for either:

- **Memory:** a DIMM temperature sensor would sit on the motherboard's SMBus,
  and the `i2c-piix4` driver finds no SMBus adapter on this board. So the memory
  light shows memory use instead, like the 1 … 0 keys.
- **Case:** `gigabyte-wmi` loads but reports no usable sensors, and the kernel's
  `it87` driver isn't loaded. So the case light follows the NVMe drives, which
  sit in the case air (they also warm up under heavy disk use).

If a sensor turns up later, for example after loading a newer `it87` driver,
`ckb-monitor` picks it up by itself the next time it starts: a DIMM sensor
(`jc42`, `spd5118`) for memory, or a board sensor labeled System, SYSTIN, Ambient
or Case for the case (scale 25–50 °C, DIMMs 30–70 °C). To choose one by hand,
set `SENSOR_OVERRIDES` in `ckb-monitor.py`. Run `ckb-monitor.py --temps` to see
what it reads and from where.

`RGB_LAYOUT` in `ckb-monitor.py` says which light shows what; `--rgb-list`
prints OpenRGB's devices and zones next to what each one shows. OpenRGB has the
D_LED2 header sized to 90 LEDs (three 30-LED segments), so its bands repeat
every 30 LEDs and a 30-LED strip shows all four wherever it starts. LEDs that
`RGB_LAYOUT` doesn't mention are left alone.

OpenRGB's own effects and its Hardware Sync plugin set colors too. Leave them
off for the lights above, or the two will take turns.

## Install

```bash
git clone <this repo> Desktop-Aura
cd Desktop-Aura
./setup.sh
```

Run it as your own user, from a terminal in your desktop session. It asks for
sudo when it needs it, and skips anything already done, so it is safe to rerun.
It:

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
7. adds the [Desktop-Aura layers](#the-layers) to your ckb-next profile if they
   aren't in it. ckb-next is closed for this (it saves your profile as it
   quits), your profile is backed up next to itself, and ckb-next is started
   again.
8. installs OpenRGB's settings and zone layout from `openrgb/`, but only the
   files you don't have yet
9. sets ckb-next and OpenRGB (with its SDK server on) to start at login once the
   tray is up, and elecdex to start at login; starts ckb-next and OpenRGB now
   if they aren't running
10. installs `ckb-monitor.py` to `~/.config/` and enables `Desktop-Aura.service`

| Option | Does |
|---|---|
| `--user` | only steps 6–10: no sudo. Use after editing `ckb-monitor.py`. |
| `--profile` | replaces your ckb-next profile and OpenRGB settings with the repo's (yours are backed up next to them). ckb-next is closed and restarted for it; quit OpenRGB first. |
| `--save-profile` | copies your current ckb-next profile and OpenRGB settings into the repo, so you can commit them |

For the GPU meter and the GPU temperature you need either an NVIDIA GPU with its
driver (`nvidia-smi`) or an AMD GPU (`amdgpu`). Without either, the numpad stays
dark and the GPU lights stay dim gray.

## Lighting setup in ckb-next

The included profile already has all of this. ckb-next stacks lighting in
layers, from the bottom up:

1. the base color of each key (the color swatch in the Lighting tab)
2. the mode's animations, in list order: each entry covers the ones above it

Keys the meters aren't using are sent fully transparent, so whatever is under
the Pipe layer shows through. To set the meters up by hand, add a **Pipe**
animation to the mode (leave `fifonum` at 0) and give it every key in the
keyboard table.

### The layers

`setup.sh` adds two animations to the first mode of your current profile
(`ckb-next/aura-layers.py` does the work). Their order in the Main mode:

| # | Animation | Keys | |
|---|---|---|---|
| 1 | **Faint white (Gradient)** | all | added by Desktop-Aura: 7% white, under everything |
| 2 | Shimmer (Ripple) | logo lights, profile switch | |
| 3 | Spectrum (Monitor) (Music Visualization) | letters | its background is now transparent, so the faint white shows between bars |
| 4 | Pipe | the meter keys | `ckb-monitor` |
| 5 | **Mic (Music Visualization)** | Stop, Prev, Play, Next | added by Desktop-Aura: follows the microphone |
| 6 | Type lighting (Gradient) | all | flashes the key you press |

- **Brighter or dimmer background:** open *Faint white*, and change both points
  of its color. The opacity slider does nothing on a fully opaque color (a
  ckb-next quirk), so change the color itself: `#121212` is 7%, `#262626` is
  15%, black turns it off.
- `setup.sh` adds a layer only when it is missing, so your edits to these two
  survive reruns. Delete one and the next `setup.sh` puts it back; to keep it
  gone, delete it and then don't rerun `setup.sh`, or remove its step.

### The microphone keys

*Mic* listens to the default input device, which is the microphone jack unless
you choose another in your sound settings. Each key is one band of the spectrum,
bass on Stop to treble on Next, and lights violet for a moment when its band is
loud. With nothing plugged in, or in silence, they stay dark and the faint white
shows. In its settings:

- **Sensitivity** (20 here): lower lights the keys at quieter sounds.
- **Single colour**: all four glow together with the volume instead.

ckb-next looks up the default input when the animation starts, so after you
plug in a USB microphone or change the default input, switch modes and back (or
restart ckb-next) for the keys to follow it.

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
- **See the case lights:** `~/.config/ckb-monitor.py --rgb-list` (OpenRGB has to be running)
- **Keyboard only:** add `--no-rgb` to `ExecStart` in
  `~/.config/systemd/user/Desktop-Aura.service`, then
  `systemctl --user daemon-reload && systemctl --user restart Desktop-Aura`.
- **Change the meters or the case lighting:** edit `ckb-monitor.py` here, then
  run `./setup.sh --user`.
- **Keep lighting changes:** run `./setup.sh --save-profile` and commit.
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
- **OpenRGB starts twice at login:** OpenRGB's own "Start at Login" setting is
  on as well. Turn one off; `setup.sh` steps aside when OpenRGB's own is on.

## Files

| File | Installed to |
|---|---|
| `ckb-monitor.py` | `~/.config/ckb-monitor.py` |
| `systemd/Desktop-Aura.service` | `~/.config/systemd/user/` |
| `systemd/ckb-next-daemon.conf` | `/etc/systemd/system/ckb-next-daemon.service.d/desktop-aura.conf` |
| `autostart/ckb-next.autostart.desktop` | `~/.config/autostart/` (only if missing; otherwise the tray line is appended) |
| `autostart/desktop-aura-openrgb.desktop` | `~/.config/autostart/` (unless OpenRGB's own Start at Login is on) |
| `autostart/elecdex.desktop` | `~/.config/autostart/` |
| `ckb-next/ckb-next.conf` | `~/.config/ckb-next/` (only if missing, or with `--profile`) |
| `ckb-next/aura-layers.py` | not installed: `setup.sh` runs it to add the layers to your profile |
| `openrgb/OpenRGB.json`, `openrgb/Configuration.json` | `~/.config/OpenRGB/` (only if missing, or with `--profile`) |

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

# Desktop-Aura

Turns a Corsair RGB keyboard into a live system monitor, next to the
[elecdex](https://github.com/kurouna/elecdex) sci-fi terminal, and starts it all
at boot and login on Lubuntu / Ubuntu 24.04. One script, `setup.sh`, installs
everything on a fresh machine.

| Piece | What it does | Starts | How |
|---|---|---|---|
| `ckb-next-daemon` | Corsair keyboard driver | at boot | system service, from the ckb-next install |
| `ckb-next` | lighting app, lives in the system tray | at login, once the tray is up | `~/.config/autostart/ckb-next.autostart.desktop` |
| `ckb-monitor.py` | draws the meters below through ckb-next's Pipe animation | at login | `Desktop-Aura.service` (systemd user service) |
| `elecdex` | sci-fi terminal and system monitor | at login | `~/.config/autostart/elecdex.desktop` |

**Nothing restarts on its own.** Kill any of them and it stays dead until the
next boot or login, or until you start it yourself.

## The keyboard

Each meter is a bar: more keys light as the value rises, and the whole bar shifts
green → yellow → orange → red with it. Bars glide (quick to rise, slower to
fall), and the next key in line fades in between steps.

| Keys | Meter | Notes |
|---|---|---|
| F1 … F12 | CPU usage | a dimmer peak marker holds the recent high for a second |
| ~ and Backspace | CPU bookends | always on in the CPU bar's color; Backspace blinks while the CPU is pegged (95%+) |
| 1 … 0 | memory used | pulses at 90%+ or while the system is swapping |
| PrtScn, ScrLk, Pause | memory I/O | how fast the kernel hands out memory pages, log scale |
| Ins, Home, PgUp | NVMe I/O | all NVMe drives, read + write, log scale |
| Del, End, PgDn | other disk I/O | SATA, USB, SD and virtio disks, read + write, log scale |
| numpad | GPU usage | fills from the bottom row up, with a peak marker |
| Esc | heartbeat | beats faster and redder with CPU load; freezes if `ckb-monitor` dies |

When it starts, every meter sweeps up and back down once, which is also a quick
check that every key lights. Colors, speeds and full-scale points are constants
at the top of `ckb-monitor.py`.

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
5. installs the lighting profile from `ckb-next/ckb-next.conf`, but only if you
   don't have one yet
6. sets ckb-next to start at login once the tray is up, and elecdex to start at
   login
7. installs `ckb-monitor.py` to `~/.config/` and enables `Desktop-Aura.service`

| Option | Does |
|---|---|
| `--user` | only steps 5–7: no sudo. Use after editing `ckb-monitor.py`. |
| `--profile` | replaces your ckb-next profile with the repo's (yours is backed up next to it). Quit ckb-next first. |
| `--save-profile` | copies your current ckb-next profile into the repo, so you can commit it |

For the GPU meter you need either an NVIDIA GPU with its driver (`nvidia-smi`)
or an AMD GPU (`amdgpu`). Without either, the numpad stays dark.

## Lighting setup in ckb-next

The included profile already has this. To set it up by hand: in ckb-next, add
a **Pipe** animation to the mode (leave `fifonum` at 0) and give it every key
in the table above.

ckb-next stacks lighting in layers, from the bottom up:

1. the base color of each key (the color swatch in the Lighting tab)
2. the mode's animations, in list order: each entry covers the ones above it

Keys the meters aren't using are sent fully transparent, so whatever is under
the Pipe layer shows through.

### A dim background under everything

The base color is the bottom layer, so it sits under every animation without
any extra setup. It has no opacity setting (there is nothing below it to show
through), so "very dim" just means a very dark color:

1. In ckb-next's **Lighting** tab, pick the mode.
2. Click an empty spot on the keyboard picture so that no key is selected.
3. Click the color swatch. With nothing selected, it selects every key first.
4. Pick your color, then turn its brightness down: set **Val** to about 15–30
   (out of 255), or type a dark value such as `#120a1c` in the **HTML** box.
5. Repeat for each mode you use.

One catch in the included profile: the music visualizer on the letter keys
paints an opaque black background, which hides the base color there. Select the
visualizer, open its settings, and set the **Alpha channel** of its
**Background** color to 0.

## Day to day

```bash
systemctl --user status Desktop-Aura      # is it running?
journalctl --user -u Desktop-Aura -f      # its log
systemctl --user stop Desktop-Aura        # stop (it clears its keys)
systemctl --user start Desktop-Aura       # start again
systemctl --user disable Desktop-Aura     # don't start at login
```

- **Check every key:** stop the service, then run `~/.config/ckb-monitor.py --test`.
  It lights each key in turn and prints its name.
- **Change the meters:** edit `ckb-monitor.py` here, then run `./setup.sh --user`.
- **Keep lighting changes:** run `./setup.sh --save-profile` and commit.
- **Stop autostarting ckb-next or elecdex:** delete its file in `~/.config/autostart/`.
  For ckb-next you can also untick "Start ckb-next at login" in its settings.

## Troubleshooting

- **A key stays dark:** run `--test` (above). If a key doesn't light there,
  either it isn't in the Pipe animation's key list, or an animation listed
  below Pipe covers it.
- **Nothing lights, and the log says "Waiting for /tmp/ckbpipe000":** ckb-next
  isn't running, or the current mode has no Pipe animation.
- **The meters froze and Esc stopped beating:** `ckb-monitor` has stopped.
  Run `systemctl --user start Desktop-Aura`.
- **ckb-next's tray icon is missing after login:** turning "Start ckb-next at
  login" off and back on in ckb-next rewrites its autostart file without the
  line that makes it wait for the tray. Run `./setup.sh --user` to put it back.

## Files

| File | Installed to |
|---|---|
| `ckb-monitor.py` | `~/.config/ckb-monitor.py` |
| `systemd/Desktop-Aura.service` | `~/.config/systemd/user/` |
| `systemd/ckb-next-daemon.conf` | `/etc/systemd/system/ckb-next-daemon.service.d/desktop-aura.conf` |
| `autostart/ckb-next.autostart.desktop` | `~/.config/autostart/` (only if missing; otherwise the tray line is appended) |
| `autostart/elecdex.desktop` | `~/.config/autostart/` |
| `ckb-next/ckb-next.conf` | `~/.config/ckb-next/` (only if missing, or with `--profile`) |

`ckb-next/ckb-next.conf` is keyed by the keyboard's serial number, so it applies
to the same keyboard on any machine. That serial is visible to anyone who can
see this repo.

## Credits

[ckb-next](https://github.com/ckb-next/ckb-next) (GPL-2.0) drives the keyboard,
and [elecdex](https://github.com/kurouna/elecdex) (GPL-3.0) is by kurouna. Both
are downloaded from their own projects by `setup.sh`, not stored here.

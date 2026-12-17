# Machines

Everything outside this folder is the same on every machine. Each folder here
holds what belongs to one machine: the lights it has, its sensors and
temperature scales, which monitor opens which elecdex window, and the profiles
saved from it. A fork keeps its own machines here, next to the others.

| In a machine's folder | What it is | How it is used |
|---|---|---|
| `machine.conf` | the machine's switchboard: each part of Desktop-Aura on or off (`LIGHTS`, `ELECDEX`, `SCREENSAVER`, `FANS`, `LOOK`, `LOGIN`, `IT87`), any more apt packages (`EXTRA_PACKAGES`), and a command the fan test's GPU load runs under (`GPU_WRAPPER`) | read by `setup.sh` and `aura`; `aura on`/`off PART` changes it |
| `ckb-monitor.settings.py` | the case lights (`RGB_LAYOUT`), temperature scales (`TEMP_SCALE`), sensors picked by hand (`SENSOR_OVERRIDES`), and any other `ckb-monitor.py` constant | installed as `~/.config/ckb-monitor.settings.py` |
| `elecdex-monitors.settings.py` | which monitor opens which elecdex profile (`SCREENS`), and any other `elecdex-monitors.py` constant | installed as `~/.config/elecdex-monitors.settings.py` |
| `codestream.settings.py` | what the codestream screensaver shows (`SOURCES`), its colors (`STYLE`) and pace, and any other `codestream.py` constant | installed as `~/.config/codestream.settings.py` |
| `fans.settings.py` | the fans, their temperature curves, the sensors they follow and the panic temperatures, for `fans/aura-fans.py` | installed as `/etc/desktop-aura/fans.settings.py`, with `FANS=yes` |
| `theme.settings.py` | the look: elecdex's theme (`THEME`), the fonts, and each monitor's wallpaper (`WALLPAPERS`), for `theme/aura-theme.py` | applied by `setup.sh` |
| `ckb-next/ckb-next.conf` | the saved ckb-next profile | installed if you have none, or with `--profile` |
| `openrgb/OpenRGB.json`, `openrgb/Configuration.json` | the saved OpenRGB settings and zone layout | installed if you have none, or with `--profile` |
| `elecdex/profiles/<profile>/` | each monitor's saved elecdex settings and layouts | a missing elecdex profile is made from its saved copy |
| `README.md` | notes on the machine, if you want them | read by people |

The settings files are Python: `NAME = value` lines that replace the
constant of the same name at the top of the script. They run with the
script's own values already set, so a line can build on them
(`SKIP_DIRS = SKIP_DIRS | {"docs"}`). A dict, such as `TEMP_SCALE`, needs only
the entries it changes: `TEMP_SCALE = {"cpu": (40.0, 80.0)}` keeps the other
scales. An `UPPER_CASE` name the
script doesn't have is reported and ignored; a file that doesn't run stops
the script with the error.

`fans.settings.py` is the exception: the fan control runs as root, so its
file is read, never run. It holds `NAME = value` lines with plain values only
(numbers, strings, lists, dicts), and a mistake in it stops `setup.sh` before
anything is installed.

## Which folder a computer uses

`setup.sh` uses the folder named after the computer (its hostname), unless
`--machine NAME` picked another. It remembers that choice in `.machine` at
the top of the repo, which isn't committed, so each clone keeps its own.
`./setup.sh --machine <hostname>` goes back to the computer's own folder.

## A new machine

1. Clone the repo and run `./setup.sh`. With no folder for this computer, it
   makes `machines/<hostname>` as a copy of `template/` and carries on with
   the defaults: no case lighting, no it87 driver, no fan control (the BIOS
   keeps the fans), the TRON look with contour wallpapers, elecdex's own profile on
   monitor 1 and new ones on monitors 2 to 5, and a screensaver that shows
   this repo.
2. Fill in the settings. `~/.config/ckb-monitor.py --rgb-list` lists the
   lights OpenRGB has, `--temps` the sensors, and
   `~/.config/elecdex-monitors.py --list` the monitors, and
   `~/.config/codestream.py --list` what the screensaver would show. `PuterVIIII/` is a
   filled-in example. `aura config PART` edits one part's settings and
   applies them; `aura off PART` switches off a part this machine doesn't
   have (no Corsair keyboard: `aura off lights`).
3. Once ckb-next, OpenRGB and elecdex look right, `./setup.sh --save-profile`
   copies their profiles into the folder.
4. Commit the folder.

## What is public

Whatever is in a machine's folder is visible to anyone who can see the repo:
the keyboard's serial number (`ckb-next.conf` is keyed by it), the motherboard
controller's serial and USB location (`openrgb/Configuration.json`), the web
pages in the elecdex layouts, the screensaver's `SOURCES`, and the computer's
name. Sign-ins and API keys
aren't saved, and your home folder is written as `@HOME@`.

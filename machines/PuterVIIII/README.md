# PuterVIIII

The machine Desktop-Aura was written on: Lubuntu 24.04 (X11, LXQt), a Ryzen
CPU on a Gigabyte X570 AORUS ULTRA, an AMD Wraith Prism cooler, a GTX 1660 Ti
(NVIDIA driver) and a GTX 670 (nouveau) driving five monitors, a Corsair K70
RGB MK.2 (US) keyboard, two Samsung 980 PRO NVMe drives and a MegaRAID array.

The two graphics cards have their own repo, [670_Setup](https://github.com/zelon88/670_Setup):
the GTX 670 runs on nouveau, and the GTX 1660 Ti renders the 670's monitors too.

## The case lighting

`ckb-monitor.settings.py` here sets which light shows what:

| Light (OpenRGB device: zone) | Shows |
|---|---|
| AMD Wraith Prism: logo, fan and ring | CPU |
| X570 AORUS ULTRA: LED_CPU | CPU |
| X570 AORUS ULTRA: PCI-E Accent | GPU |
| X570 AORUS ULTRA: I/O Cover | memory |
| X570 AORUS ULTRA: LED_C1/LED_C2 | case |
| X570 AORUS ULTRA: D_LED1 strip | four bands: CPU · GPU · memory · case |
| X570 AORUS ULTRA: D_LED2, the front panel strip | all four as a gradient, hottest at the bottom |

| Metric | Source here | Green at | Red at |
|---|---|---|---|
| CPU | `k10temp` Tdie | 40 °C | 74 °C |
| GPU | `nvidia-smi`: the GTX 1660 Ti (the GTX 670, on nouveau, isn't read) | 35 °C | 88 °C |
| memory | memory use | 0% | 100% |
| case | the board's System 1 sensor, through the it87 driver | 25 °C | 47 °C |

The red ends are the highest readings this machine reached while gaming, with
the GTX 1660 Ti at 100%, so at its hottest the lights are red and pulsing.

- **Memory:** there is no DIMM temperature sensor to read. It would sit on
  the motherboard's SMBus, and the `i2c-piix4` driver finds no SMBus adapter,
  so the memory light shows memory use, like the 1 … 0 keys.
- **Case:** the board's sensor chips, an ITE IT8688E and IT8792E, need the
  it87 driver (`IT87=yes` in `machine.conf`). It gives its sensors no labels,
  so `SENSOR_OVERRIDES` picks System 1 by its driver name,
  `it8688_4008090b temp1`. `sensors` shows the board's names for them once
  `setup.sh` has installed them. Without the driver, the case light follows
  the hottest NVMe drive, scaled 30–54 °C.

### The front panel strip

- **Which end is the bottom:** the gradient puts the hottest reading at the
  strip's first LED (`HOT_FIRST` in the D_LED2 line), which is assumed to be
  at the bottom but not confirmed. When `ckb-monitor` starts, the strip fills
  from that end and empties back into it. If it fills from the top, change
  `HOT_FIRST` to `HOT_LAST` and run `./setup.sh --user`.
- **Length:** OpenRGB has the D_LED2 header sized to 90 LEDs (three 30-LED
  segments), so the gradient repeats every 30 LEDs to fit a 30-LED strip. For
  a strip of another length, change the `30` at the end of that line.

## The keyboard

- **Ins, Home, PgUp** show the two 980 PRO NVMe drives; **Del, End, PgDn** the
  MegaRAID array and the USB disks. One 980 PRO reads about 7000 MiB/s, the
  red end of `NVME_SCALE`.
- **The microphone keys** hear the USB mic and the motherboard's mic jack,
  whichever is louder.
- **F1** is lit nearly all the time: elecdex alone keeps the CPU above 8%,
  one F-key's worth.

## elecdex

`elecdex-monitors.settings.py` here:

| Monitor (from the left) | Profile | Starts on |
|---|---|---|
| 1 | `~/.config/elecdex-left` | the *earth* layout |
| 2 | `~/.config/elecdex-right` | the *network* layout |
| 3 | `~/.config/elecdex`, elecdex's own | whatever it was on |
| 4 | `~/.config/elecdex-4` | the *cockpit* layout |
| 5 | `~/.config/elecdex-5` | the *cloud* layout |

Monitors 1, 4 and 5 are on the GTX 670, and 2 and 3 (3 is the primary) are on
the GTX 1660 Ti. `elecdex-right` is named from when there were three monitors.

## The screensaver

Codestream, after 10 minutes. In `xscreensaver-settings`, *Mode* is set to
*Only One Screen Saver* with Codestream picked. There's no lock and no
power saving, and each of the five monitors gets its own copy.

It shows three of zelon88's projects, [HRProprietary](https://github.com/zelon88/HRProprietary),
[HRConvert2](https://github.com/zelon88/HRConvert2) and
[HRCloud3](https://github.com/zelon88/HRCloud3), as a small software shop
working late (`codestream.settings.py`):

| Monitor | Who | How |
|---|---|---|
| 1, U2211H | the build server | machine coding, lightly loaded: fast and smooth; says what it's doing |
| 2, P2213 | the junior developer, on HRConvert2 | human coding: slow, more typos, long stares; effort and activity meters |
| 3, P2412H | the senior developer, on HRCloud3 | human coding: quick, hardly a typo, bigger type; effort and activity meters |
| 4, P2213 | the test runner | machine coding, swamped: stalls and bursts of whole lines; says what it's doing |
| 5, 1908FP | the wildcard | `random`: a different preset, pace and theme each time, on an old CRT (scan lines, rolling band) |

Each monitor is a workstation's screen, in the TRON theme: the code in a framed
box, and a title bar with the HonestRepair logo in the theme's colors, the
monitor's role ("HONESTREPAIR // TEST RUNNER"), the host, the user, the date
and the time.

## The look

The login screen's circuit traces are the wallpaper on all five monitors
(`theme.settings.py`), each drawn for its own size.

The logo is the HonestRepair Software logo, `HonestRepair_Software_Logo.png`
here: two gears, green and blue, on slate. In the TRON palette the green gear
is a pale accent, halfway to the light gray of the theme's text; the blue one
a deeper accent, a third of the way to its dark gray; and the slate s2's navy.
That is the mark by the host name on the login screen and the menu button.
The logo is HonestRepair's mark, here for this machine's look; Desktop-Aura's
own is the [hexagon](../../README.md).

The boot splash turns its two gears (`LOGO_GEARS`, measured on the 512 px
logo: 15 teeth each, meshing, so the blue one turns the other way at the same
speed). The graphics drivers load 5.4 s into the boot here and the login
screen takes over at 7.0 s, so `SPLASH_EARLY=yes` starts the splash on the
BIOS's monitor at once; it spreads to all five when nouveau and the NVIDIA
driver load. It draws the way Lubuntu's splash did, through kernel
modesetting with no 3D and before X starts, so the GTX 670's trouble with a
second 3D program ([670_Setup](https://github.com/zelon88/670_Setup)) doesn't
come into it.

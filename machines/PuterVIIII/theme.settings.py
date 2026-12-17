# Desktop-Aura's look for PuterVIIII: elecdex's TRON theme across the desktop.
# setup.sh applies it with theme/aura-theme.py; after editing this file, run
# ./setup.sh --user (or theme/aura-theme.py --apply --settings this-file).
# `theme/aura-theme.py --patterns` lists the wallpaper patterns, and
# `theme/aura-theme.py --restore` puts the old look back.

THEME = "tron"             # elecdex's theme on every monitor here

# The wallpapers: the login screen's circuit traces on all five monitors, each
# drawn for its own size, so the desktop and the login screen are one look.
# (One pattern per monitor, counted from the left, also works:
# WALLPAPERS = {1: "contour", 2: "hex", ...}.)
WALLPAPER = "circuit"
LOGIN_WALLPAPER = "circuit"

# The HonestRepair gears logo. In the palette it is the mark by the host name
# on the login screen and the menu button; the boot splash (aura on splash)
# shakes it, spins its gears and turns it into the palette.
LOGO = "HonestRepair_Software_Logo.png"
# The green gear: the accent, halfway to strong's light gray. The blue one: a
# deeper accent, a third of the way to muted's dark gray.
LOGO_COLORS = [((60, 110), ("accent", 22, 80)),
               ((185, 230), ("accent", 28, 46))]
LOGO_GROUND = ("s2", 35, 8)                          # the slate background: s2's navy
# Its two gears, measured on the 512 px logo: 15 teeth each, meshing.
LOGO_GEARS = [
    {"center": (114.4, 19.3), "teeth": 15, "tip": 268.3, "root": 226.0,
     "tip_width": 3.76, "root_width": 8.01, "tooth": 0.64, "side": "#5a8619"},
    {"center": (395.2, 459.5), "teeth": 15, "tip": 262.9, "root": 222.0,
     "tip_width": 3.58, "root_width": 7.90, "tooth": 15.76, "side": "#3a78a8"},
]
LOGO_DEPTH = (-1, 26)

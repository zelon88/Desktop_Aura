# Desktop-Aura's look for this machine (theme/aura-theme.py): elecdex's colors
# and fonts on the window frames, panel, menus, Qt apps, wallpapers, lock
# dialog, terminal and login screen. setup.sh applies it; after editing this
# file, run ./setup.sh --user. `theme/aura-theme.py --restore` puts the old
# look back. Every setting is listed at the top of theme/aura-theme.py.

THEME = "tron"             # elecdex's theme to match: tron, amber, phosphor or white

# The wallpaper pattern (`theme/aura-theme.py --patterns` lists them), for
# every monitor, or per monitor counted from the left: {1: "contour", 2: "hex"}.
WALLPAPER = "contour"
WALLPAPERS = {}
LOGIN_WALLPAPER = "circuit"

# The machine's logo, a square PNG in this folder: in the palette, the mark by
# the host name on the login screen and the menu button; SPLASH=yes in
# machine.conf animates it as the boot splash. Each colored part of it, by its
# hues, takes a palette color (a name, "#rrggbb", or (name, saturation %,
# lightness %)); its gray background takes LOGO_GROUND. A logo with gears can
# turn them on the splash: see machines/PuterVIIII/theme.settings.py.
# LOGO = "logo.png"
# LOGO_COLORS = [((60, 110), "accent"), ((185, 230), ("accent", 36, 50))]

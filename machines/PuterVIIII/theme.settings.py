# Desktop-Aura's look for PuterVIIII: elecdex's TRON theme across the desktop.
# setup.sh applies it with theme/aura-theme.py; after editing this file, run
# ./setup.sh --user (or theme/aura-theme.py --apply --settings this-file).
# `theme/aura-theme.py --patterns` lists the wallpaper patterns, and
# `theme/aura-theme.py --restore` puts the old look back.

THEME = "tron"             # elecdex's theme on every monitor here

# The wallpapers, one pattern per monitor, counted from the left as elecdex
# counts them: mirrored around the primary, so the desktop reads as one piece.
WALLPAPERS = {
    1: "contour",          # DELL U2211H
    2: "hex",              # DELL P2213
    3: "circuit",          # DELL P2412H, the primary, in the middle
    4: "hex",              # DELL P2213
    5: "contour",          # Dell 1908FP
}
LOGIN_WALLPAPER = "circuit"

# codestream settings for this machine: Python, NAME = value lines that replace
# the constants of the same name at the top of Screensavers/codestream.py.
# setup.sh installs this file as ~/.config/codestream.settings.py; after
# editing it, run ./setup.sh --user.
# `~/.config/codestream.py --print-settings` lists every setting and what it
# does; add --screen N to see what monitor N gets.

# What it shows: folders, git URLs, or GitHub owner/name. Repositories are
# cloned (latest commit only) into ~/.cache/desktop-aura/codestream/ and kept
# up to date. Without this, it shows the Desktop-Aura repo.
# `~/.config/codestream.py --list` prints the files it would show.
# SOURCES = [
#     "~/src/my-project",
#     "pallets/flask",
# ]

# How the code comes out: "machine" (a busy machine's output, fast or stalling
# with its load), "human" (a person typing, typos and all) or "random" (either,
# with its pace and colors varied each time).
# PRESET = "human"

# Vary the preset's pace and colors at random each time (RANDOM_RANGES says how far).
# RANDOMIZE = True

# Any Pygments style: python3 -c "import pygments.styles as s; print(*s.get_all_styles())"
# STYLE = "dracula"

# Machine coding: how fast it prints with the machine idle and swamped, in
# characters a second, and the load it swings around (0 to 1).
# FAST_CPS = 1800
# SLOW_CPS = 40
# LOAD_BASE = 0.42

# Human coding: keys a second, and wrong keys per letter.
# TYPING_CPS = 7.0
# TYPO_RATE = 0.015

# The load meter, top right.
# SHOW_LOAD = False

# A theme sets every color at once: "tron", "amber", "phosphor", "ice",
# "crimson", "synthwave", or "random" for any of them. amber, phosphor and
# crimson are monochrome, like old terminals.
# THEME = "phosphor"

# The code in a framed box, BOX_SIZE (its width and height) in % of the
# screen; the rest is a border. Along the box's top, a title bar: a logo, a
# title, the host, user, date and time, and the meters.
# FRAME = True
# BOX_SIZE = (94, 92)
# TITLE_BAR = True
# TITLE = "MY SHOP // {host}"
# TITLE_LOGO = "~/Pictures/logo.png"
# TITLE_TINT = "theme"     # the title's and logo's color: "theme", "#rrggbb", or None (the logo's own)

# An old CRT: scan lines over the "box", the "border" or "both", and now and
# then a washed-out band rolling down the screen.
# SCANLINES = "both"
# BURST = True

# Two made-up meters: a "cognitive effort" bar that rises, falls and spikes,
# and what the developer (or the machine) is doing, in words.
# EFFORT = True
# ACTIVITY = True

# Each monitor's own settings, by its number counted from the left (or its
# output name, "DP-1"). Anything above can go in an entry.
# SCREENS = {
#     1: {"PRESET": "machine", "STYLE": "native"},
#     2: {"PRESET": "human", "SOURCES": ["~/src/my-project"], "TYPING_CPS": 5.0},
#     3: {"PRESET": "random"},
# }

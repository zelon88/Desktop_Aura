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

# The meter in the top right corner.
# SHOW_LOAD = False

# Each monitor's own settings, by its number counted from the left (or its
# output name, "DP-1"). Anything above can go in an entry.
# SCREENS = {
#     1: {"PRESET": "machine", "STYLE": "native"},
#     2: {"PRESET": "human", "SOURCES": ["~/src/my-project"], "TYPING_CPS": 5.0},
#     3: {"PRESET": "random"},
# }

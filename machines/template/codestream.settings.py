# codestream settings for this machine: Python, NAME = value lines that replace
# the constants of the same name at the top of Screensavers/codestream.py.
# setup.sh installs this file as ~/.config/codestream.settings.py; after
# editing it, run ./setup.sh --user.

# What it shows: folders, git URLs, or GitHub owner/name. Repositories are
# cloned (latest commit only) into ~/.cache/desktop-aura/codestream/ and kept
# up to date. Without this, it shows the Desktop-Aura repo.
# `~/.config/codestream.py --list` prints the files it would show.
# SOURCES = [
#     "~/src/my-project",
#     "pallets/flask",
# ]

# Any Pygments style: python3 -c "import pygments.styles as s; print(*s.get_all_styles())"
# STYLE = "dracula"

# How fast it types with the machine idle and swamped, in characters a second.
# FAST_CPS = 1800
# SLOW_CPS = 40

# The load meter in the top right corner.
# SHOW_LOAD = False

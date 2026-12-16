# elecdex-monitors settings for this machine: Python, NAME = value lines that
# replace the constants of the same name at the top of elecdex-monitors.py.
# setup.sh installs this file as ~/.config/elecdex-monitors.settings.py; after
# editing it, run ./setup.sh --user.

# (monitor from the left, profile folder in ~/.config, layout a new profile
# starts on). Without this, monitor 1 opens elecdex's own profile and monitors
# 2 to 5 open elecdex-2 to elecdex-5. `~/.config/elecdex-monitors.py --list`
# shows how the monitors are numbered.
# SCREENS = [
#     (1, "elecdex", None),  # elecdex's own profile, as it is
#     (2, "elecdex-2", "network"),
# ]

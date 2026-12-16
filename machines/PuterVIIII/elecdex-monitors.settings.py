# elecdex-monitors settings for PuterVIIII: Python, NAME = value lines that
# replace the constants of the same name at the top of elecdex-monitors.py.
# setup.sh installs this file as ~/.config/elecdex-monitors.settings.py; after
# editing it, run ./setup.sh --user.

# (monitor from the left, profile folder in ~/.config, layout a new profile
# starts on). The saved copies of these profiles are in elecdex/profiles/ here.
SCREENS = [
    (1, "elecdex-left", "earth"),
    (2, "elecdex-right", "network"),  # its name dates from three monitors
    (3, "elecdex", None),  # elecdex's own profile, as it is
    (4, "elecdex-4", "cockpit"),
    (5, "elecdex-5", "cloud"),
]

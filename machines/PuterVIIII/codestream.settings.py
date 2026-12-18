# codestream settings for PuterVIIII. setup.sh installs this file as
# ~/.config/codestream.settings.py; after editing it, run ./setup.sh --user.
# `~/.config/codestream.py --screen N --print-settings` shows what monitor N gets,
# and `~/.config/codestream.py --screen N` tries it in a window.

# Three of zelon88's projects.
SOURCES = [
    "zelon88/HRProprietary",
    "zelon88/HRConvert2",
    "zelon88/HRCloud3",
]

# Desktop-Aura's look: elecdex's TRON theme (code not yet highlighted in the
# accent's gray-teal, file names dimmer, the frame and title bar in the
# accent), in JetBrains Mono. Each monitor's STYLE below still colors its
# finished code.
THEME = "tron"
FONT_FAMILY = "JetBrains Mono"

# Every monitor is a workstation's screen: the code in a framed box, and a
# title bar with the HonestRepair logo (in the theme's colors), who the
# monitor is (TITLE, below), the host, the user, the date and the time.
FRAME = True
BOX_SIZE = (95, 93)
TITLE_BAR = True
TITLE = "HONESTREPAIR"
TITLE_LOGO = "machines/PuterVIIII/HonestRepair_Software_Logo.png"

# The five monitors, counted from the left as elecdex counts them, as a small
# software shop working late: two developers type in the middle, a build
# server and a test runner work on either side of them, and the small 5:4
# monitor on the far right is a wildcard, different each time. The developers
# show what they're doing and how hard they're thinking (ACTIVITY, EFFORT);
# the machines show what they're doing.
SCREENS = {
    # 1, DELL U2211H: the build server. Lightly loaded, so its output pours
    # out fast and smooth, with only the odd hiccup.
    1: {"PRESET": "machine", "STYLE": "native", "LOAD_BASE": 0.25,
        "SPIKE_EVERY": 40.0, "FAST_CPS": 2400, "LINES_ON_SCREEN": 70,
        "TITLE": "HONESTREPAIR // BUILD SERVER", "ACTIVITY": True},
    # 2, DELL P2213: the junior developer, on HRConvert2. Slow, more typos,
    # and long stares at the screen.
    2: {"PRESET": "human", "SOURCES": ["zelon88/HRConvert2"], "STYLE": "solarized-dark",
        "TYPING_CPS": 4.5, "TYPO_RATE": 0.035, "TYPO_AHEAD": (0, 3),
        "THINK_EVERY": 18.0, "THINK_SECONDS": (4.0, 12.0),
        "TITLE": "HONESTREPAIR // DEV 02 · HRConvert2", "EFFORT": True, "ACTIVITY": True},
    # 3, DELL P2412H, the primary, in the middle: the senior developer, on
    # HRCloud3. Quick and sure, hardly a typo, in bigger type.
    3: {"PRESET": "human", "SOURCES": ["zelon88/HRCloud3"], "STYLE": "monokai",
        "TYPING_CPS": 9.5, "TYPO_RATE": 0.006, "THINK_EVERY": 45.0,
        "LINES_ON_SCREEN": 36,
        "TITLE": "HONESTREPAIR // DEV 01 · HRCloud3", "EFFORT": True, "ACTIVITY": True},
    # 4, DELL P2213: the test runner, swamped. It stalls, then lets its output
    # out in bursts of whole lines.
    4: {"PRESET": "machine", "STYLE": "dracula", "LOAD_BASE": 0.62,
        "SPIKE_EVERY": 6.0, "STALLS_PER_SECOND": 4.0, "LINE_BUFFER_LOAD": 0.45,
        "TITLE": "HONESTREPAIR // TEST RUNNER", "ACTIVITY": True},
    # 5, Dell 1908FP: the wildcard. A random preset, pace and theme each time
    # the screensaver starts, on an old CRT out of sync with the camera.
    5: {"PRESET": "random", "THEME": "random", "SCANLINES": "both", "BURST": True,
        "TITLE": "HONESTREPAIR // WILDCARD", "EFFORT": True, "ACTIVITY": True},
}

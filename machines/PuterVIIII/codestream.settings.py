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

# Desktop-Aura's look (theme/, elecdex's TRON palette): code not yet
# highlighted in the accent's gray-teal, file names dimmer, in JetBrains Mono.
# Each monitor's STYLE below still colors its finished code.
BACKGROUND = "#000000"
RAW_COLOR = "#8a9fa1"
HEADER_COLOR = "#5a696c"
FONT_FAMILY = "JetBrains Mono"

# The five monitors, counted from the left as elecdex counts them, as a small
# software shop working late: two developers type in the middle, a build
# server and a test runner work on either side of them, and the small 5:4
# monitor on the far right is a wildcard, different each time.
SCREENS = {
    # 1, DELL U2211H: the build server. Lightly loaded, so its output pours
    # out fast and smooth, with only the odd hiccup.
    1: {"PRESET": "machine", "STYLE": "native", "LOAD_BASE": 0.25,
        "SPIKE_EVERY": 40.0, "FAST_CPS": 2400, "LINES_ON_SCREEN": 70},
    # 2, DELL P2213: the junior developer, on HRConvert2. Slow, more typos,
    # and long stares at the screen.
    2: {"PRESET": "human", "SOURCES": ["zelon88/HRConvert2"], "STYLE": "solarized-dark",
        "TYPING_CPS": 4.5, "TYPO_RATE": 0.035, "TYPO_AHEAD": (0, 3),
        "THINK_EVERY": 18.0, "THINK_SECONDS": (4.0, 12.0)},
    # 3, DELL P2412H, the primary, in the middle: the senior developer, on
    # HRCloud3. Quick and sure, hardly a typo, in bigger type.
    3: {"PRESET": "human", "SOURCES": ["zelon88/HRCloud3"], "STYLE": "monokai",
        "TYPING_CPS": 9.5, "TYPO_RATE": 0.006, "THINK_EVERY": 45.0,
        "LINES_ON_SCREEN": 36},
    # 4, DELL P2213: the test runner, swamped. It stalls, then lets its output
    # out in bursts of whole lines.
    4: {"PRESET": "machine", "STYLE": "dracula", "LOAD_BASE": 0.62,
        "SPIKE_EVERY": 6.0, "STALLS_PER_SECOND": 4.0, "LINE_BUFFER_LOAD": 0.45},
    # 5, Dell 1908FP: the wildcard. A random preset, pace and colors each time
    # the screensaver starts.
    5: {"PRESET": "random"},
}

#!/usr/bin/env python3
"""
aura-profile.py: make ckb-next's profile the Desktop-Aura profile.

For every K70 MK2 in ckb-next.conf, the profile named Desktop-Aura (or, the
first time, the profile in use, usually ckb-next's Demo) is renamed
Desktop-Aura and made the first and current profile, and its Main mode the
first and current mode. The first time, it is also cleaned up:

  - Demo's other modes (Music, Breathing, Trippy) are removed, so the profile
    switch key can't leave the meters behind. Modes you made are kept.
  - Every key's base color (the swatch in ckb-next's Lighting tab) becomes a
    7% white. The base colors are the background: everything else draws over
    them, and is see-through wherever it has nothing to show.
  - Nothing covers the base colors any more: the Music Visualization layers'
    black backgrounds become transparent, and the Faint white layer that older
    Desktop-Aura versions added is removed.

Every time, the Mic layer goes on the media keys if it isn't there.

After the first time only that is checked, so changes you make in ckb-next
stay. The layers have fixed IDs, so running this again adds nothing twice.

ckb-next keeps its profiles in memory and writes them back when it quits, so
close it first (ckb-next --close) and start it again afterwards. setup.sh does
all of that, and backs the file up first.

Usage
  aura-profile.py [CONF]           make the changes (default CONF:
                                   ~/.config/ckb-next/ckb-next.conf)
  aura-profile.py --check [CONF]   exit 0 if there is nothing to do, 1 if there is
"""

import argparse
import os
import re
import sys
import tempfile

KEYMAP_PREFIX = "K70MK2"
PROFILE_NAME = "Desktop-Aura"
MAIN_MODE = "Main"
DEMO_MODES = ("Music", "Breathing", "Trippy")  # ckb-next's Demo profile, besides Main
BASE_COLOR = "#121212"  # 7% white

FAINT_GUID = "{4570A972-438C-497E-A33F-F6FC8B83CFE3}"  # removed: it covered the base colors
MIC_GUID = "{1F3853BA-766A-4B9F-820A-649296E49E94}"
MVIZ_SCRIPT = ("Music Visualization", "{097D69F0-70B2-48B8-AFE2-25CA1DB0D92C}")

# Every K70 MK2 (US) key with an LED that ckb-next's "select all" picks: the
# Mute, Windows lock and brightness lights are left to their indicators.
ALL_KEYS = [
    "m3", "g11", "profswitch", "stop", "prev", "play", "next",
    "esc", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    "prtscn", "scroll", "pause",
    "grave", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "minus", "equal", "bspace",
    "ins", "home", "pgup", "numlock", "numslash", "numstar", "numminus",
    "tab", "q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "lbrace", "rbrace", "bslash",
    "del", "end", "pgdn", "num7", "num8", "num9", "numplus",
    "caps", "a", "s", "d", "f", "g", "h", "j", "k", "l", "colon", "quote", "enter",
    "num4", "num5", "num6",
    "lshift", "z", "x", "c", "v", "b", "n", "m", "comma", "dot", "slash", "rshift", "up",
    "num1", "num2", "num3", "numenter",
    "lctrl", "lwin", "lalt", "space", "ralt", "rwin", "rmenu", "rctrl",
    "left", "down", "right", "num0", "numdot",
]
MEDIA_KEYS = ["stop", "prev", "play", "next"]

MIC_LAYER = {
    "Name": "Mic (Music Visualization)",
    "Keys": MEDIA_KEYS,
    "script": MVIZ_SCRIPT,
    "Parameters": {
        "default_device": "2",          # the default input (microphone)
        "color": "0:0000c8ff 100:ffb400ff",  # lit keys violet; see-through when quiet
        "bgcolour": "00000000",
        "div_fact": "20.000000",        # one row of keys needs more sensitivity than the default 70
        "norm_f": "7.5", "v_offset": "0", "agc": "1", "singlecol": "0",
        "trigger": "1", "duration": "1", "stop": "-1", "delay": "0",
        "kptrigger": "0", "kpmode": "1", "kpdelay": "0", "kpstop": "-1",
        "kpmodestop": "false", "kprelease": "false",
    },
}


def encode_guid(guid):
    """How QSettings writes a {GUID} group name inside a key."""
    return guid.replace("{", "%7B").replace("}", "%7D")


def guids(text):
    return re.findall(r"\{[0-9A-Fa-f-]+\}", text)


class Section:
    """The [Devices] section of ckb-next.conf as an ordered list of [key, value]."""

    def __init__(self, lines):
        self.items = []
        for line in lines:
            key, sep, value = line.partition("=")
            self.items.append([key, value] if sep else [line, None])

    def lines(self):
        return [key if value is None else f"{key}={value}" for key, value in self.items]

    def get(self, key, default=None):
        return next((value for k, value in self.items if k == key and value is not None), default)

    def set(self, key, value):
        """Change a key, or add it after the last key that shares its group."""
        for item in self.items:
            if item[0] == key and item[1] is not None:
                item[1] = value
                return
        group = key.rpartition("\\")[0] + "\\"
        at = max((i for i, (k, v) in enumerate(self.items) if v is not None and k.startswith(group)),
                 default=None)
        if at is None:
            at = max((i for i, (k, v) in enumerate(self.items) if v is not None), default=-1)
        self.items.insert(at + 1, [key, value])

    def remove_prefix(self, prefix):
        self.items = [item for item in self.items if item[1] is None or not item[0].startswith(prefix)]


def layer_items(prefix, guid, layer):
    """The settings for one animation, as ckb-next would save them."""
    base = f"{prefix}{encode_guid(guid)}\\"
    name, script_guid = layer["script"]
    values = {
        "BlendMode": "Normal",
        "Keys": ", ".join(layer["Keys"]),
        "Name": layer["Name"],
        "Opacity": "1",
        "ScriptGuid": script_guid,
        "ScriptName": name,
        "UseRealNames": "true",
    }
    values.update({f"Parameters\\{k}": v for k, v in layer["Parameters"].items()})
    return [(f"{base}{key}", value) for key, value in sorted(values.items())]


def find_section(lines, name):
    """(first, end) line indexes of an INI section's body."""
    start = lines.index(f"[{name}]") + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
    return start, end


def renumber_modes(section, profile_prefix, order):
    """Keep only the modes in order (old indexes), numbered 0, 1, ... in that order."""
    new_index = {old: new for new, old in enumerate(order)}
    pattern = re.compile(re.escape(profile_prefix) + r"(\d+)(\\.*)$")
    items = []
    for key, value in section.items:
        match = pattern.match(key) if value is not None else None
        if match is None:
            items.append([key, value])
        elif int(match.group(1)) in new_index:
            items.append([f"{profile_prefix}{new_index[int(match.group(1))]}{match.group(2)}", value])
    section.items = items
    section.set(f"{profile_prefix}ModeCount", str(len(order)))


def convert(section, device, profile, changes):
    """First-time clean-up of a profile. Returns the prefix of its Main mode."""
    P = f"{device}\\{encode_guid(profile)}\\"
    old_name = section.get(f"{P}Name", "")
    section.set(f"{P}Name", PROFILE_NAME)
    changes.append(f"{device}: profile {old_name!r} renamed {PROFILE_NAME}")

    count = int(section.get(f"{P}ModeCount", "0") or 0)
    names = [section.get(f"{P}{i}\\Name", "") for i in range(count)]
    current = section.get(f"{P}CurrentMode", "")
    main = next((i for i, n in enumerate(names) if n.strip().casefold() == MAIN_MODE.casefold()),
                next((i for i in range(count) if section.get(f"{P}{i}\\GUID") == current), 0))
    keep = [main] + [i for i in range(count) if i != main and names[i] not in DEMO_MODES]
    dropped = [names[i] for i in range(count) if i not in keep]
    if keep != list(range(count)):
        renumber_modes(section, P, keep)
    if dropped:
        changes.append(f"{device}: removed Demo's modes {', '.join(dropped)}")

    M = f"{P}0\\"
    for key in ALL_KEYS:
        section.set(f"{M}Lighting\\Keys\\{key}", BASE_COLOR)
    changes.append(f"{device}: {names[main] or 'mode 1'}: every key's base color set to {BASE_COLOR}")

    prefix = f"{M}Lighting\\Animations\\"
    order = guids(section.get(f"{prefix}List", ""))
    if FAINT_GUID in order:
        order.remove(FAINT_GUID)
        section.set(f"{prefix}List", ", ".join(order))
        section.remove_prefix(f"{prefix}{encode_guid(FAINT_GUID)}\\")
        changes.append(f"{device}: removed the Faint white layer (the base colors do its job)")
    for guid in order:
        anim = f"{prefix}{encode_guid(guid)}\\"
        if section.get(f"{anim}ScriptName") == MVIZ_SCRIPT[0] \
                and (section.get(f"{anim}Parameters\\bgcolour") or "").lower() == "ff000000":
            section.set(f"{anim}Parameters\\bgcolour", "00000000")
            changes.append(f"{device}: {section.get(f'{anim}Name', guid)}: background made transparent")
    return M


def patch(text):
    """Returns (new text, [what changed]) for a ckb-next.conf's contents."""
    lines = text.split("\n")
    start, end = find_section(lines, "Devices")
    section = Section(lines[start:end])
    changes = []
    devices = sorted({key.partition("\\")[0] for key, value in section.items
                      if value is not None and key.endswith("\\CurrentProfile")})
    for device in devices:
        profiles = guids(section.get(f"{device}\\Profiles", ""))
        current = (guids(section.get(f"{device}\\CurrentProfile", "")) or [None])[0]
        if current is None or not profiles:
            continue
        P = lambda guid: f"{device}\\{encode_guid(guid)}\\"
        if not section.get(f"{P(current)}0\\Lighting\\KeyMap", "").startswith(KEYMAP_PREFIX):
            continue

        ours = next((g for g in profiles if section.get(f"{P(g)}Name") == PROFILE_NAME), None)
        if ours is None:
            ours = current
            main = convert(section, device, ours, changes)
        else:
            main = f"{P(ours)}0\\"

        # Desktop-Aura stays the first and current profile, on its first mode.
        if current != ours or profiles[0] != ours:
            section.set(f"{device}\\CurrentProfile", ours)
            section.set(f"{device}\\Profiles", " ".join([ours] + [g for g in profiles if g != ours]))
            changes.append(f"{device}: {PROFILE_NAME} made the current and first profile")
        main_guid = section.get(f"{main}GUID")
        if main_guid and section.get(f"{P(ours)}CurrentMode") != main_guid:
            section.set(f"{P(ours)}CurrentMode", main_guid)
            changes.append(f"{device}: {section.get(f'{main}Name', 'mode 1')} made the current mode")

        prefix = f"{main}Lighting\\Animations\\"
        order = guids(section.get(f"{prefix}List", ""))
        if MIC_GUID not in order:
            pipes = [i for i, guid in enumerate(order)
                     if section.get(f"{prefix}{encode_guid(guid)}\\ScriptName") == "Pipe"]
            order.insert(pipes[-1] + 1 if pipes else len(order), MIC_GUID)
            section.set(f"{prefix}List", ", ".join(order))
            for key, value in layer_items(prefix, MIC_GUID, MIC_LAYER):
                section.set(key, value)
            changes.append(f"{device}: added {MIC_LAYER['Name']} on {', '.join(MEDIA_KEYS)}")

    lines[start:end] = section.lines()
    return "\n".join(lines), changes


def main():
    parser = argparse.ArgumentParser(description="Make ckb-next's profile the Desktop-Aura profile.")
    parser.add_argument("conf", nargs="?",
                        default=os.path.expanduser("~/.config/ckb-next/ckb-next.conf"),
                        help="the ckb-next settings file (default: %(default)s)")
    parser.add_argument("--check", action="store_true",
                        help="change nothing; exit 1 if there is something to do")
    args = parser.parse_args()

    try:
        with open(args.conf, encoding="utf-8", newline="") as f:
            text = f.read()
    except OSError as e:
        sys.exit(f"Can't read {args.conf}: {e.strerror}")
    try:
        new_text, changes = patch(text)
    except ValueError:
        sys.exit(f"{args.conf} has no [Devices] section: has ckb-next saved a profile yet?")

    if args.check:
        if changes:
            print("Not done yet. Without --check this would make these changes:")
            for change in changes:
                print("  " + change)
        sys.exit(1 if changes else 0)
    if not changes:
        print(f"The {PROFILE_NAME} profile is already set up.")
        return
    directory = os.path.dirname(os.path.abspath(args.conf))
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=directory,
                                     prefix=".ckb-next.conf.", delete=False) as tmp:
        tmp.write(new_text)
    os.chmod(tmp.name, os.stat(args.conf).st_mode & 0o7777)
    os.replace(tmp.name, args.conf)
    for change in changes:
        print(change)


if __name__ == "__main__":
    main()

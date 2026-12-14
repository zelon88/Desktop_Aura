#!/usr/bin/env python3
"""
aura-layers.py: add Desktop-Aura's two lighting layers to a ckb-next profile.

  Faint white (Gradient)       A steady 7% white on every key. It goes first
                               in the animation list, so everything else draws
                               over it.
  Mic (Music Visualization)    The four media keys follow the default input
                               (the microphone), bass on Stop to treble on Next.
                               With nothing plugged in they stay dark.

Each goes into the first mode of the current profile of every K70 MK2 in the
file, unless it is already there. The layers have fixed IDs, so running this
again adds nothing and keeps any changes made to them in ckb-next. When the
faint layer is added, Music Visualization layers with an opaque black
background get a transparent one, so the faint white shows between their bars.

ckb-next keeps its profiles in memory and writes them back when it quits, so
close it first (ckb-next --close) and start it again afterwards. setup.sh does
all of that.

Usage
  aura-layers.py [CONF]           add what is missing (default CONF:
                                  ~/.config/ckb-next/ckb-next.conf)
  aura-layers.py --check [CONF]   exit 0 if nothing is missing, 1 if something is
"""

import argparse
import os
import sys
import tempfile

KEYMAP_PREFIX = "K70MK2"

FAINT_GUID = "{4570A972-438C-497E-A33F-F6FC8B83CFE3}"
MIC_GUID = "{1F3853BA-766A-4B9F-820A-649296E49E94}"
GRADIENT_SCRIPT = ("Gradient", "{54DD2975-E192-457D-BCFC-D912A24E33B4}")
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

FAINT_LAYER = {
    "Name": "Faint white (Gradient)",
    "Keys": ALL_KEYS,
    "script": GRADIENT_SCRIPT,
    "Parameters": {
        # Two identical stops: the same color at every point of the animation.
        # 0x12 is 7% of full brightness. Opaque, because ckb-next ignores a
        # layer's opacity slider for fully opaque colors.
        "color": "0:ff121212 100:ff121212",
        "trigger": "1", "duration": "1", "repeat": "1", "stop": "-1", "delay": "0",
        "kptrigger": "0", "kphold": "0", "kpmode": "0", "kpdelay": "0", "kprepeat": "1",
        "kpstop": "0", "kpmodestop": "false", "kprelease": "false", "randomize": "0",
    },
}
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


def layer_lines(prefix, guid, layer):
    """The settings lines for one animation, as ckb-next would save them."""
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
    return [f"{base}{key}={value}" for key, value in sorted(values.items())]


def find_section(lines, name):
    """(first, end) line indexes of an INI section's body."""
    start = lines.index(f"[{name}]") + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
    return start, end


def patch(text):
    """Returns (new text, [what was added]) for a ckb-next.conf's contents."""
    lines = text.split("\n")
    start, end = find_section(lines, "Devices")
    values = {}
    for i in range(start, end):
        key, sep, value = lines[i].partition("=")
        if sep:
            values[key] = (i, value)

    changes, inserts = [], []  # inserts: (after line index, [lines])
    for key, (_, profile) in sorted(values.items()):
        device, sep, setting = key.partition("\\")
        if not sep or setting != "CurrentProfile":
            continue
        mode = f"{device}\\{encode_guid(profile)}\\0\\"
        keymap = values.get(f"{mode}Lighting\\KeyMap", (None, ""))[1]
        if not keymap.startswith(KEYMAP_PREFIX):
            continue
        prefix = f"{mode}Lighting\\Animations\\"
        list_key = f"{prefix}List"
        list_line, current = values.get(list_key, (None, ""))
        order = [g.strip() for g in current.split(",") if g.strip()]
        added = []

        if FAINT_GUID not in order:
            order.insert(0, FAINT_GUID)
            added.append(layer_lines(prefix, FAINT_GUID, FAINT_LAYER))
            changes.append(f"{device}: added {FAINT_LAYER['Name']} at the bottom of the list")
            for guid in order:
                anim = f"{prefix}{encode_guid(guid)}\\"
                bg_key = f"{anim}Parameters\\bgcolour"
                if values.get(f"{anim}ScriptName", (None, ""))[1] == MVIZ_SCRIPT[0] \
                        and values.get(bg_key, (None, ""))[1].lower() == "ff000000":
                    line = values[bg_key][0]
                    lines[line] = f"{bg_key}=00000000"
                    name = values.get(f"{anim}Name", (None, guid))[1]
                    changes.append(f"{device}: {name}: background made transparent")

        if MIC_GUID not in order:
            pipes = [i for i, guid in enumerate(order) if values.get(
                f"{prefix}{encode_guid(guid)}\\ScriptName", (None, ""))[1] == "Pipe"]
            order.insert(pipes[-1] + 1 if pipes else len(order), MIC_GUID)
            added.append(layer_lines(prefix, MIC_GUID, MIC_LAYER))
            changes.append(f"{device}: added {MIC_LAYER['Name']} on {', '.join(MEDIA_KEYS)}")

        if added:
            new_list = f"{list_key}={', '.join(order)}"
            if list_line is None:
                inserts.append((end - 1, [new_list] + [l for group in added for l in group]))
            else:
                lines[list_line] = new_list
                inserts.append((list_line, [l for group in added for l in group]))

    for after, new in sorted(inserts, reverse=True):
        lines[after + 1:after + 1] = new
    return "\n".join(lines), changes


def main():
    parser = argparse.ArgumentParser(description="Add Desktop-Aura's layers to a ckb-next profile.")
    parser.add_argument("conf", nargs="?",
                        default=os.path.expanduser("~/.config/ckb-next/ckb-next.conf"),
                        help="the ckb-next settings file (default: %(default)s)")
    parser.add_argument("--check", action="store_true",
                        help="change nothing; exit 1 if layers are missing")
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
            print("Not in the profile yet. Without --check this would make these changes:")
            for change in changes:
                print("  " + change)
        sys.exit(1 if changes else 0)
    if not changes:
        print("The Desktop-Aura layers are already in the profile.")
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

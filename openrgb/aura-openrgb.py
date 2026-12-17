#!/usr/bin/env python3
"""
aura-openrgb.py: make OpenRGB load the Desktop-Aura profile when it opens and
when the computer wakes from sleep.

These are OpenRGB's Settings > Profiles > "Load Profile on Open" and "Load
Profile on Resume". The profile puts every light in Direct mode, so the case
lighting is ready for ckb-monitor at login and again after sleep, when some
controllers go back to their own effects. A setting that already loads another
profile is left alone.

OpenRGB keeps its settings in memory and writes them all back whenever one
changes, so quit it first. setup.sh only runs this while OpenRGB is closed.

Usage
  aura-openrgb.py [SETTINGS]          make the changes (default SETTINGS:
                                      ~/.config/OpenRGB/OpenRGB.json)
  aura-openrgb.py --check [SETTINGS]  exit 0 if there is nothing to do, 1 if there is
"""

import argparse
import json
import os
import sys
import tempfile

PROFILE = "Desktop-Aura"
SETTINGS = {  # ProfileManager key: what OpenRGB's settings page calls it
    "open_profile": "Load Profile on Open",
    "resume_profile": "Load Profile on Resume",
}


def patch(settings):
    """Change settings (a dict) in place. Returns [what changed or was left alone]."""
    manager = settings.get("ProfileManager")
    if not isinstance(manager, dict):
        manager = settings["ProfileManager"] = {}
    changes, kept = [], []
    for key, title in SETTINGS.items():
        current = manager.get(key) if isinstance(manager.get(key), dict) else {}
        if current.get("enabled") and current.get("name") == PROFILE:
            continue
        if current.get("enabled") and current.get("name"):
            kept.append(f"{title}: left on your {current['name']} profile")
            continue
        manager[key] = {"enabled": True, "name": PROFILE}
        changes.append(f"{title}: {PROFILE}")
    return changes, kept


def main():
    parser = argparse.ArgumentParser(
        description=f"Make OpenRGB load the {PROFILE} profile when it opens and after sleep.")
    parser.add_argument("settings", nargs="?",
                        default=os.path.expanduser("~/.config/OpenRGB/OpenRGB.json"),
                        help="OpenRGB's settings file (default: %(default)s)")
    parser.add_argument("--check", action="store_true",
                        help="change nothing; exit 0 if OpenRGB loads the profile, 1 if "
                             "there is something to do, 3 if a setting names another profile")
    args = parser.parse_args()

    try:
        with open(args.settings, encoding="utf-8") as f:
            settings = json.load(f)
    except FileNotFoundError:
        settings = {}  # OpenRGB fills in the rest when it starts
    except (OSError, ValueError) as e:
        sys.exit(f"Can't read {args.settings}: {e}")
    if not isinstance(settings, dict):
        sys.exit(f"{args.settings} isn't OpenRGB's settings file")

    changes, kept = patch(settings)
    if args.check:
        sys.exit(1 if changes else 3 if kept else 0)
    for line in kept:
        print(line)
    if not changes:
        return
    directory = os.path.dirname(os.path.abspath(args.settings))
    os.makedirs(directory, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory,
                                     prefix=".OpenRGB.json.", delete=False) as tmp:
        json.dump(settings, tmp, indent=4, ensure_ascii=False)  # as OpenRGB writes it
    if os.path.exists(args.settings):
        os.chmod(tmp.name, os.stat(args.settings).st_mode & 0o7777)
    else:
        os.chmod(tmp.name, 0o664)
    os.replace(tmp.name, args.settings)
    for line in changes:
        print(line)


if __name__ == "__main__":
    main()

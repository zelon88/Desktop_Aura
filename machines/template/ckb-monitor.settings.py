# ckb-monitor settings for this machine: Python, NAME = value lines that
# replace the constants of the same name at the top of ckb-monitor.py. Any of
# them can go here; these are the ones that differ from machine to machine.
# setup.sh installs this file as ~/.config/ckb-monitor.settings.py; after
# editing it, run ./setup.sh --user. machines/PuterVIIII has a filled-in one.

# Which light shows what. Until this is filled in, the case lighting is off.
# `~/.config/ckb-monitor.py --rgb-list` prints OpenRGB's devices and zones
# (OpenRGB has to be running, with its SDK server on). The format is described
# above RGB_LAYOUT in ckb-monitor.py.
# RGB_LAYOUT = [
#     ("AMD Wraith Prism", "*", "cpu"),       # every zone of a device
#     ("X570 AORUS ULTRA", "D_LED1", BANDS),  # one zone, in four bands
# ]

# Temperature (°C) at the green and the red end of each light's scale. Name
# only the ones to change; the others keep ckb-monitor.py's.
# TEMP_SCALE = {"cpu": (40.0, 80.0), "gpu": (35.0, 83.0)}

# A sensor picked by hand: metric -> (hwmon chip, label), as
# `~/.config/ckb-monitor.py --temps` names them.
# SENSOR_OVERRIDES = {"case": ("nct6798", "SYSTIN")}

# ckb-monitor settings for PuterVIIII: Python, NAME = value lines that replace
# the constants of the same name at the top of ckb-monitor.py. setup.sh
# installs this file as ~/.config/ckb-monitor.settings.py; after editing it, run
# ./setup.sh --user.

# Which light shows what: a Gigabyte X570 AORUS ULTRA and an AMD Wraith Prism.
# The format is described above RGB_LAYOUT in ckb-monitor.py.
RGB_LAYOUT = [
    ("AMD Wraith Prism", "*", "cpu"),
    ("X570 AORUS ULTRA", "LED_CPU", "cpu"),
    ("X570 AORUS ULTRA", "PCI-E Accent", "gpu"),
    ("X570 AORUS ULTRA", "I/O Cover", "mem"),
    ("X570 AORUS ULTRA", "LED_C1/LED_C2", "case"),
    ("X570 AORUS ULTRA", "D_LED1", BANDS),
    # The front panel strip: a gradient, hottest at the bottom. That takes
    # HOT_FIRST if the strip's first LED is at the bottom, HOT_LAST if it is at
    # the top; at start-up the strip fills from its hot end, which shows which
    # one it is. OpenRGB has this header sized to 90 LEDs (three 30-LED
    # segments), so the gradient repeats every 30 to fit a 30-LED strip.
    ("X570 AORUS ULTRA", "D_LED2", HOT_FIRST, 30),
]

# The red ends are what this machine reached gaming on 2026-12-15 (GTX 1660 Ti
# at 100%), so at its hottest the lights are red and pulsing.
TEMP_SCALE = {
    "cpu": (40.0, 74.0),   # Ryzen Tdie
    "gpu": (35.0, 88.0),
    "mem": (30.0, 70.0),   # DIMM sensor (this machine has none: memory use)
    "case": (25.0, 47.0),  # the board's System 1 sensor
    "nvme": (30.0, 54.0),  # case stand-in: the hottest NVMe drive
}

# The case is the board's System 1 sensor, on its IT8688E chip. The it87
# driver (IT87=yes in machine.conf) gives no labels, so it is "temp1".
SENSOR_OVERRIDES = {
    "case": ("it8688_4008090b", "temp1"),
}

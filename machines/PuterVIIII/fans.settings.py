# Fan control for PuterVIIII (GIGABYTE X570 AORUS ULTRA, Ryzen 7 2700X with a
# Wraith Prism, GTX 1660 Ti and GTX 670, whose own fans it sets too). setup.sh installs this file as
# /etc/desktop-aura/fans.settings.py and restarts the Desktop-Aura-fans service.
# Only plain values here (numbers, text, lists, dicts): the controller runs as
# root, so it reads this file and never runs it.
#
# See what it would do now, without root:
#     fans/aura-fans.py --settings machines/PuterVIIII/fans.settings.py --status
# Measure how slow each fan can turn (the controller then keeps each a little
# above that), once, with the service stopped:
#     sudo systemctl stop Desktop-Aura-fans
#     sudo /usr/local/libexec/desktop-aura-fans --calibrate
#     sudo systemctl start Desktop-Aura-fans

SENSORS = {
    # The CPU's own reading. Tdie, not Tctl: a 2700X's Tctl reads 10 °C high.
    "cpu": {"chip": "k10temp", "label": "Tdie"},
    # The GTX 1660 Ti, through the NVIDIA driver. Optional: if the driver
    # can't be asked, the case fans go on following the rest (the card's
    # own fans still cool it).
    "gpu": {"nvidia": True, "optional": True},
    # The GTX 670 (gpu2; gpu is the 1660 Ti), through nouveau (the NVIDIA
    # driver doesn't drive it).
    # Optional: in a boot without nouveau the case fans go on without it.
    "gpu2": {"chip": "nouveau", "input": "temp1", "optional": True},
    # The board's sensors (names from `sensors`, Gigabyte's labels).
    "case": {"chip": "it8688_4008090b", "input": "temp1"},      # System 1
    "vrm": {"chip": "it8688_4008090b", "input": "temp5"},       # VRM MOS
    "chipset": {"chip": "it8688_4008090b", "input": "temp6"},   # PCH (the X570 chipset)
}

# Every fan runs flat out above any of these (°C).
PANIC = {"cpu": 82, "gpu": 87, "gpu2": 88, "vrm": 100, "chipset": 85, "case": 55}

# The fan headers (pwmN = fanN on the IT8688E). The IT8792E's three headers
# (SYS_FAN4, SYS_FAN5_PUMP, SYS_FAN6_PUMP) have nothing plugged in.
FANS = {
    # The Wraith Prism. Quiet at the desktop, ramping hard past 70 °C.
    "CPU_FAN": {"chip": "it8688_4008090b", "pwm": 1, "min": 30,
                "curves": {"cpu": [(45, 30), (60, 40), (70, 60), (78, 85), (82, 100)]}},
    "CPU_OPT": {"chip": "it8688_4008090b", "pwm": 5, "min": 30,
                "curves": {"cpu": [(45, 30), (60, 40), (70, 60), (78, 85), (82, 100)]}},
    # The case fans: whichever of the CPU, the GPUs, the case air and the VRM
    # needs the most air. A hot GPU speeds them up; the BIOS can't see either.
    "SYS_FAN1": {"chip": "it8688_4008090b", "pwm": 2, "min": 25,
                 "curves": {"cpu": [(50, 25), (70, 50), (80, 80)],
                            "gpu": [(50, 25), (65, 45), (75, 70), (83, 100)],
                            "gpu2": [(55, 25), (70, 45), (80, 70), (87, 100)],
                            "case": [(38, 25), (44, 55), (50, 100)],
                            "vrm": [(75, 25), (95, 100)]}},
    "SYS_FAN2": {"chip": "it8688_4008090b", "pwm": 3, "min": 25,
                 "curves": {"cpu": [(50, 25), (70, 50), (80, 80)],
                            "gpu": [(50, 25), (65, 45), (75, 70), (83, 100)],
                            "gpu2": [(55, 25), (70, 45), (80, 70), (87, 100)],
                            "case": [(38, 25), (44, 55), (50, 100)],
                            "vrm": [(75, 25), (95, 100)]}},
    # The chipset's own small fan: it follows the chipset alone. It whines
    # when fast, and the BIOS keeps it near 18% at a 52°C chipset, so it
    # starts there (calibrated: it turns down to 10%).
    "PCH_FAN": {"chip": "it8688_4008090b", "pwm": 4, "min": 15,
                "curves": {"chipset": [(52, 18), (60, 35), (68, 65), (75, 100)]}},
    # The GTX 1660 Ti's own fan. Its card runs it at about 45% at the desktop
    # but only 66-70% at 84-88 °C, so a long game reached the 87 °C panic
    # line; this curve is full by 80 °C. The driver allows 27-100%.
    "GPU_FAN": {"nvidia": 0, "min": 30,
                "curves": {"gpu": [(50, 30), (60, 40), (70, 60), (76, 85), (80, 100)]}},
    # The GTX 670's own fans, through nouveau, which allows 20-100%. The 670
    # only drives monitors, so its fans are the 1660 Ti's echo, tuned for
    # sound more than air: once the 1660 Ti is clearly working (68 °C and
    # up) they wait 3 s (lag), spool up to full over about 9 s (rise, %/s),
    # and when the work is done they wind down over about a minute (fall),
    # like a turbine. 100% is about 4,400 RPM.
    # Their own curve still guards the 670 itself: 27% (what nouveau's curve
    # gave it, 930 RPM) on the desktop, full by 87 °C, under nouveau's own
    # boost to 100% at 90 °C. A panic or a failsafe skips the lag and the
    # spool-up. Optional: left out in a boot without nouveau. With nouveau
    # but no temperature from it, the fans run flat out; without the
    # 1660 Ti's, they follow their own card alone.
    "GPU2_FAN": {"chip": "nouveau", "pwm": 1, "min": 25, "optional": True,
                 "lag": 3, "rise": 8, "fall": 1.2,
                 "curves": {"gpu2": [(50, 27), (65, 40), (75, 60), (82, 85), (87, 100)],
                            "gpu": [(68, 27), (74, 100)]}},
}

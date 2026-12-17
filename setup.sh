#!/usr/bin/env bash
# Desktop-Aura setup: installs ckb-next (built from source), OpenRGB, elecdex,
# the it87 sensor driver (DKMS, where the machine wants it) and ckb-monitor
# (keyboard meters and temperature-colored case lighting), sets up the
# Desktop-Aura profiles in ckb-next and OpenRGB, and makes everything start at
# boot or login.
# Everything outside machines/ is the same on every machine. What belongs to one
# machine (its lights, sensors, monitors and saved profiles) is in its folder,
# machines/<name>, named after the computer unless --machine says otherwise. A
# new machine's folder starts as a copy of machines/template.
# Each part (the keyboard and case lights, elecdex, the screensaver, fan
# control, the look, the login screen, the boot splash, the it87 driver) is
# switched on or off in the machine's machine.conf; the aura command switches
# them and runs this.
# Safe to rerun: finished steps are skipped, and sudo is only used when a
# system-wide change is actually needed. See README.md.
set -euo pipefail

CKB_NEXT_VERSION="0.6.2"
ELECDEX_VERSION="0.1.13"
CKB_NEXT_GIT="https://github.com/ckb-next/ckb-next.git"
ELECDEX_RELEASES="https://github.com/kurouna/elecdex/releases/download"

# OpenRGB, its plugins and the hidapi build it needs, from OpenRGB's Codeberg
# releases: Debian bookworm builds, which install on Ubuntu 24.04. amd64 only.
# Each line: package, URL, SHA-256.
OPENRGB_VERSION="1.1.0"
CODEBERG="https://codeberg.org/OpenRGB"
OPENRGB_DEBS=(
    "libhidapi-hotplug-hidraw0 $CODEBERG/hidapi-hotplug/releases/download/hidapi-hotplug-0.15.0/libhidapi-hotplug-hidraw0_0.15.0-1_bookworm_amd64.deb d0de851e65fac5943fb64a65f6098d3087fec164fbdfcdf9705a3aeee7205ebd"
    "libhidapi-hotplug-libusb0 $CODEBERG/hidapi-hotplug/releases/download/hidapi-hotplug-0.15.0/libhidapi-hotplug-libusb0_0.15.0-1_bookworm_amd64.deb bbb50b314332b9f47fb91f630725e0005fb4338daef9426240d9c273f7f96dac"
    "openrgb $CODEBERG/OpenRGB/releases/download/release_1.1/openrgb_1.1_amd64_bookworm_8e16de2.deb c97c28deb7e5ed3336f5483ce1e4b708326165d1a0655d53c6d9941301617417"
    "openrgb-plugin-effects $CODEBERG/OpenRGBEffectsPlugin/releases/download/release_1.1/OpenRGBEffectsPlugin_1.1_Bookworm_amd64_f211d08.deb dd8053faece72a61daabee5a70f1927cb345992f2b5fbac3033a1e336c8bea08"
    "openrgb-plugin-hardware-sync $CODEBERG/OpenRGBHardwareSyncPlugin/releases/download/release_1.0/OpenRGBHardwareSyncPlugin_1.0_Bookworm_amd64_d999417.deb bbe13d2269e26e262a11d2924c2a3e5653aeb1264fb8142ff0b189d4aa7f05bf"
)

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG="$HOME/.config"
# ckb-next and OpenRGB keep their files under $XDG_CONFIG_HOME when it is set.
APP_CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
MONITOR="$CONFIG/ckb-monitor.py"
MONITOR_SETTINGS="$CONFIG/ckb-monitor.settings.py"
SERVICE="Desktop-Aura.service"
CKB_CONF="$APP_CONFIG/ckb-next/ckb-next.conf"
CKB_AUTOSTART="$CONFIG/autostart/ckb-next.autostart.desktop"
OPENRGB_CONFIG="$APP_CONFIG/OpenRGB"
OPENRGB_FILES=(OpenRGB.json Configuration.json)  # settings, device and zone layout
OPENRGB_PROFILE="Desktop-Aura"
OPENRGB_PROFILE_COLOR="181818"  # dim gray, ckb-monitor's "no reading" color
OPENRGB_AUTOSTART="$CONFIG/autostart/desktop-aura-openrgb.desktop"
ELECDEX_LAUNCHER="$CONFIG/elecdex-monitors.py"
ELECDEX_SETTINGS="$CONFIG/elecdex-monitors.settings.py"
ELECDEX_AUTOSTART="$CONFIG/autostart/elecdex.desktop"
CODESTREAM="$CONFIG/codestream.py"
CODESTREAM_SETTINGS="$CONFIG/codestream.settings.py"
XSCREENSAVER_CONF="$HOME/.xscreensaver"
DAEMON_DROPIN="/etc/systemd/system/ckb-next-daemon.service.d/desktop-aura.conf"

# The it87 driver in it87/: upstream's version, plus "-aura" and a number to
# raise whenever this repo's copy changes, so DKMS rebuilds it.
IT87_VERSION="v2.0-28-g894c410-aura1"
IT87_MODULES_LOAD="/etc/modules-load.d/it87.conf"
IT87_SENSORS_D="/etc/sensors.d/gigabyte-it87.conf"

# The design system (theme/aura-theme.py): elecdex's fonts, downloaded from
# Google Fonts' repository at a fixed commit and checked against these SHA-256
# sums (all three are under the SIL Open Font License), and the login screen.
FONTS_URL="https://raw.githubusercontent.com/google/fonts/214da10a99e5a6d390cb7465c4bd217f4d3f41ce/ofl"
FONT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/fonts/desktop-aura"
FONTS=(
    "chakrapetch/ChakraPetch-Regular.ttf 98fcd638baa5c81ff0316b7538ce330ee3b23b1302726de3526d5933a8ecf986"
    "chakrapetch/ChakraPetch-Medium.ttf d480f4f97405fac3600652e2e14fd0b14339031c0af4da11582994878f04d919"
    "chakrapetch/ChakraPetch-SemiBold.ttf 45264de3204ddbd5fb3e14a2402acd5c630d16650ae5fc221d2c52da46a6734b"
    "chakrapetch/ChakraPetch-Bold.ttf 65fbf76d95651697275e19db4d717c0e95a789ddd3476478b05292104db278a0"
    "chakrapetch/OFL.txt 13831d02389d917d22fcfa6c79f98f8acbf61d230add0e73a4d4dc5f3bfb9e56"
    "sairacondensed/SairaCondensed-Regular.ttf 8f26edd9f227794818b66f936037dc35bd22674b287087d5d19a93d554d9a6f6"
    "sairacondensed/SairaCondensed-Medium.ttf a02d8fe45b8b7d952cb0dd341683b02ddc1b55dbd0ed89d9d438868be614b66f"
    "sairacondensed/SairaCondensed-SemiBold.ttf 30f8ed4d078211003a9715c80c51ce031bab5c9a17e8771182e4c4599205634b"
    "sairacondensed/SairaCondensed-Bold.ttf 560297e4bccfb8c6e643095e716b5ea2ea9d7289801ddd79ab901698ffb0dee6"
    "sairacondensed/OFL.txt 0e2ccc5da1dd979f08ba82bca2fb61592506a1e58d3cbfc26d904f0db71bd812"
    "jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf 48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda"
    "jetbrainsmono/JetBrainsMono-Italic%5Bwght%5D.ttf 85ae2a5cd3f56baf1ce1c21a851322c58e3d8fbe8e8ad4a4d090a820dd7fe558"
    "jetbrainsmono/OFL.txt b2fe5e8987594e9ffd1d2ca52a2f5d73eb8335243893c5d6254b5ad69269591d"
)
LOGIN_THEME="/usr/share/sddm/themes/desktop-aura"
LOGIN_CONF="/etc/sddm.conf.d/30-desktop-aura.conf"
# The boot splash (theme/aura-theme.py --splash): a Plymouth theme made from
# the machine's logo, first into SPLASH_CACHE (its frames take a while to
# draw), and the kernel option that starts it on the BIOS's screen at once.
SPLASH_THEME="/usr/share/plymouth/themes/desktop-aura"
SPLASH_FILE="$SPLASH_THEME/desktop-aura.plymouth"
SPLASH_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/desktop-aura/splash"
SPLASH_GRUB="/etc/default/grub.d/desktop-aura-splash.cfg"

# Fan control (fans/aura-fans.py), a system service run as root, so its files
# are root's: the script, the machine's curves, and the unit.
FANS_SERVICE="Desktop-Aura-fans.service"
FANS_BIN="/usr/local/libexec/desktop-aura-fans"
FANS_SETTINGS="/etc/desktop-aura/fans.settings.py"
FANS_UNIT="/etc/systemd/system/$FANS_SERVICE"

# ckb-next's build dependencies on Ubuntu 24.04, plus what this script uses;
# pulseaudio-utils: elecdex runs its pactl and parec for sound; python3-tk,
# python3-pygments and x11-utils (xwininfo): the codestream screensaver;
# python3-numpy, python3-pil and python3-scipy: the theme's wallpapers, logo
# and boot splash.
PACKAGES=(build-essential cmake git pkg-config curl python3 dkms lm-sensors
          libudev-dev qtbase5-dev zlib1g-dev libpulse-dev libquazip5-dev
          libqt5x11extras5-dev libxcb-screensaver0-dev libxcb-ewmh-dev libxcb1-dev
          qttools5-dev libdbusmenu-qt5-dev pulseaudio-utils
          python3-tk python3-pygments x11-utils
          python3-numpy python3-pil python3-scipy)
# Desktop tools that come with it, though nothing here needs them: timeshift
# (system snapshots: take one before a driver or kernel change), smartmontools
# and nvme-cli (disk health), ddcutil (monitor controls over DDC/CI), wmctrl and
# xdotool (window control from scripts), shellcheck (checks shell scripts).
TOOLS=(timeshift smartmontools nvme-cli ddcutil wmctrl xdotool shellcheck)

# One folder per machine. pick_machine sets MACHINE, MACHINE_DIR and
# ELECDEX_SAVED (each monitor's saved elecdex settings and layouts).
MACHINES="$REPO/machines"
MACHINE_TEMPLATE="$MACHINES/template"
# The folder this computer uses when --machine picked one not named after it.
# Not in git: each clone remembers its own.
MACHINE_CHOICE="$REPO/.machine"
MACHINE_ARG=""
MACHINE=""
MACHINE_DIR=""
ELECDEX_SAVED=""
# The parts of Desktop-Aura, each switched on or off in the machine's
# machine.conf (aura on/off PART changes the switch and the part with it).
PARTS=(it87 fans lights elecdex screensaver look login splash)
# Set by the machine's machine.conf; these apply without one. (The switches
# are read as ${!switch}, which shellcheck can't follow.)
# shellcheck disable=SC2034
{
    IT87=no
    FANS=no
    LIGHTS=yes
    ELECDEX=yes
    SCREENSAVER=yes
    LOOK=yes
    LOGIN=yes
    SPLASH=no
    SPLASH_EARLY=no
}
EXTRA_PACKAGES=()

# The aura command (a link to ./aura) and its entry in the applications menu.
AURA_BIN="$HOME/.local/bin/aura"
AURA_ENTRY="$HOME/.local/share/applications/desktop-aura.desktop"
AURA_ICON="$HOME/.local/share/icons/hicolor/scalable/apps/desktop-aura.svg"
# What aura keeps between runs: xscreensaver's mode before `aura off screensaver`.
AURA_STATE="$HOME/.local/state/desktop-aura"

MODE=all
ONLY=""
REPLACE_PROFILE=0

usage() {
    cat <<EOF
Usage: ./setup.sh [option]...

  (no option)      install or update everything
  --user           only the per-user parts, no sudo: ckb-monitor, the
                   $SERVICE user service, the ckb-next and OpenRGB profiles
                   and settings, the elecdex launcher, the login autostart
                   entries and the codestream screensaver
  --profile        also replace your ckb-next profile and OpenRGB settings with
                   the ones saved in the machine's folder (yours are backed up
                   first; ckb-next is closed and restarted, OpenRGB must be quit
                   beforehand)
  --save-profile   copy your current ckb-next profile, OpenRGB settings and
                   each monitor's elecdex settings and layouts into the
                   machine's folder
  --machine NAME   use machines/NAME (made from machines/template if it is
                   new), and keep using it. Without this: the folder named
                   last time, or else the one named after this computer
                   ($(hostname_short)).
  --only PART      install or update one part, if machine.conf has it on:
                   ${PARTS[*]}
                   (aura on PART switches it on and runs this)
  -h, --help       show this help
EOF
}

hostname_short() { printf '%s\n' "${HOSTNAME%%.*}"; }
step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
note() { printf '    %s\n' "$*"; }
die()  { printf 'setup.sh: %s\n' "$*" >&2; exit 1; }

# Version of an installed .deb package, or nothing if it isn't installed.
deb_version() {
    dpkg-query -W -f='${Status} ${Version}\n' "$1" 2>/dev/null |
        awk '$1 == "install" && $3 == "installed" { print $4 }'
}

# True if version $1 is set and at least $2.
at_least() {
    [[ -n "$1" ]] && dpkg --compare-versions "$1" ge "$2"
}

# Copy a file aside, next to itself, before it is replaced or changed.
backup() {
    local copy
    copy="$1.before-desktop-aura-$(date +%Y%m%d-%H%M%S)"
    cp -p "$1" "$copy"
    note "backed up $1 to $copy"
}

# Download URL $1 to file $2. Codeberg cuts transfers off after about 45
# seconds, and a slow one doesn't finish in that time, so pick up where the
# last attempt stopped until the file is complete.
fetch() {
    local tries=0
    until curl -fL --proto '=https' --http1.1 -C - --progress-bar -o "$2" "$1"; do
        ((++tries < 20)) || die "couldn't download $1"
        note "connection dropped; resuming"
        sleep 1
    done
}

# The machine's folder: --machine NAME, else the one named last time
# (.machine), else this computer's name. A new one starts as a copy of
# machines/template. Its machine.conf is read here.
pick_machine() {
    local host remembered=""
    host="$(hostname_short)"
    [[ -f "$MACHINE_CHOICE" ]] && remembered="$(<"$MACHINE_CHOICE")"
    MACHINE="${MACHINE_ARG:-${remembered:-$host}}"
    [[ "$MACHINE" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] ||
        die "\"$MACHINE\" can't name a machine folder: use letters, digits, dots, dashes and underscores"
    [[ "$MACHINE" != template ]] ||
        die "machines/template is where new machines start from: pick another name"
    MACHINE_DIR="$MACHINES/$MACHINE"
    ELECDEX_SAVED="$MACHINE_DIR/elecdex/profiles"
    if [[ -n "$MACHINE_ARG" ]]; then
        if [[ "$MACHINE_ARG" == "$host" ]]; then
            rm -f "$MACHINE_CHOICE"
        else
            printf '%s\n' "$MACHINE_ARG" > "$MACHINE_CHOICE"
        fi
    fi

    step "Machine: $MACHINE"
    if [[ -d "$MACHINE_DIR" ]]; then
        note "settings and saved profiles from machines/$MACHINE"
    else
        cp -R "$MACHINE_TEMPLATE" "$MACHINE_DIR"
        note "new machine: made machines/$MACHINE from machines/template. Fill in its"
        note "settings, save your profiles into it (./setup.sh --save-profile), and commit it."
    fi
    [[ "$MACHINE" == "$host" ]] ||
        note "(this computer is $host: ./setup.sh --machine $host switches to its own folder)"
    if [[ -f "$MACHINE_DIR/machine.conf" ]]; then
        # shellcheck source=/dev/null
        source "$MACHINE_DIR/machine.conf"
    fi
    local part switch
    for part in "${PARTS[@]}"; do
        switch="${part^^}"
        [[ "${!switch}" == yes || "${!switch}" == no ]] ||
            die "machines/$MACHINE/machine.conf: $switch is \"${!switch}\"; it has to be yes or no"
    done
}

# Install a machine's settings file for one of the scripts, or remove the
# installed one if the machine has none, so the script's defaults apply.
install_settings() {
    if [[ -f "$1" ]]; then
        install -D -m 644 "$1" "$2"
    else
        rm -f "$2"
    fi
}

install_packages() {
    step "Packages"
    local missing=() pkg
    for pkg in "${PACKAGES[@]}" "${TOOLS[@]}" "${EXTRA_PACKAGES[@]}"; do
        [[ -n "$(deb_version "$pkg")" ]] || missing+=("$pkg")
    done
    if ((${#missing[@]} == 0)); then
        note "all installed"
        return
    fi
    note "installing: ${missing[*]}"
    sudo apt-get update
    sudo apt-get install -y "${missing[@]}"
}

install_ckb_next() {
    step "ckb-next $CKB_NEXT_VERSION"
    local have=""
    if command -v ckb-next-daemon >/dev/null; then
        have="$(ckb-next-daemon --version 2>/dev/null | awk '{ print $2 }')"
    fi
    if at_least "$have" "$CKB_NEXT_VERSION"; then
        note "ckb-next $have is installed"
        return
    fi
    local src
    src="$(mktemp -d)"
    note "building from $CKB_NEXT_GIT (tag v$CKB_NEXT_VERSION) in $src"
    git clone --quiet --depth 1 --branch "v$CKB_NEXT_VERSION" "$CKB_NEXT_GIT" "$src"
    # Same options as ckb-next's own quickinstall script. SAFE_INSTALL stops a
    # running daemon and GUI for the install.
    cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release \
        -DSAFE_INSTALL=ON -DSAFE_UNINSTALL=ON
    cmake --build "$src/build" -j "$(nproc)"
    sudo cmake --build "$src/build" --target install
    rm -rf "$src" 2>/dev/null || note "left build files in $src"
}

setup_daemon() {
    step "ckb-next-daemon (starts at boot)"
    if cmp -s "$REPO/systemd/ckb-next-daemon.conf" "$DAEMON_DROPIN"; then
        note "no-restart drop-in in place"
    else
        sudo install -D -m 644 "$REPO/systemd/ckb-next-daemon.conf" "$DAEMON_DROPIN"
        sudo systemctl daemon-reload
        note "installed $DAEMON_DROPIN: if you kill the daemon, it stays dead"
    fi
    if systemctl is-enabled --quiet ckb-next-daemon && systemctl is-active --quiet ckb-next-daemon; then
        note "enabled and running"
    else
        sudo systemctl enable --now ckb-next-daemon
        note "enabled and started"
    fi
}

install_elecdex() {
    step "elecdex $ELECDEX_VERSION"
    local have
    have="$(deb_version elecdex)"
    if at_least "$have" "$ELECDEX_VERSION"; then
        note "elecdex $have is installed"
        return
    fi
    local arch dir
    arch="$(dpkg --print-architecture)"
    [[ "$arch" == amd64 || "$arch" == arm64 ]] || die "elecdex has no .deb for $arch"
    dir="$(mktemp -d)"
    chmod 755 "$dir"  # apt reads the file as its own unprivileged user
    fetch "$ELECDEX_RELEASES/v$ELECDEX_VERSION/elecdex-linux-$arch-$ELECDEX_VERSION.deb" \
        "$dir/elecdex.deb"
    sudo apt-get install -y "$dir/elecdex.deb"
    rm -rf "$dir"
}

install_openrgb() {
    step "OpenRGB $OPENRGB_VERSION and its plugins"
    local entry pkg url sum file dir files=() wanted=()
    for entry in "${OPENRGB_DEBS[@]}"; do
        read -r pkg url sum <<<"$entry"
        if [[ "$pkg" == openrgb ]]; then
            at_least "$(deb_version openrgb)" "$OPENRGB_VERSION" && continue
        elif [[ -n "$(deb_version "$pkg")" ]]; then
            continue
        fi
        wanted+=("$entry")
    done
    if ((${#wanted[@]} == 0)); then
        note "OpenRGB $(deb_version openrgb) and its plugins are installed"
        return
    fi
    [[ "$(dpkg --print-architecture)" == amd64 ]] ||
        die "the OpenRGB packages here are for amd64: install OpenRGB yourself, then rerun"
    dir="$(mktemp -d)"
    chmod 755 "$dir"  # apt reads the files as its own unprivileged user
    for entry in "${wanted[@]}"; do
        read -r pkg url sum <<<"$entry"
        file="$dir/${url##*/}"
        note "downloading ${url##*/}"
        fetch "$url" "$file"
        echo "$sum  $file" | sha256sum --check --quiet - || die "${url##*/} doesn't match its checksum"
        files+=("$file")
    done
    sudo apt-get install -y "${files[@]}"
    rm -rf "$dir"
}

# The it87 driver reads the board's sensor chips (the "case" light's System 1
# sensor). DKMS builds it for the running kernel and rebuilds it for new ones
# whose headers are installed.
install_it87() {
    step "it87 sensor driver $IT87_VERSION (DKMS)"
    local kernel src other loaded names
    kernel="$(uname -r)"
    src="/usr/src/it87-$IT87_VERSION"
    if [[ -z "$(deb_version "linux-headers-$kernel")" ]]; then
        note "installing the kernel headers DKMS builds against"
        sudo apt-get install -y "linux-headers-$kernel"
    fi
    if dkms status -m it87 -v "$IT87_VERSION" -k "$kernel" 2>/dev/null | grep -q ': installed'; then
        note "built and installed for $kernel"
    else
        # Any other it87 in DKMS (an older one from here, or one installed by
        # hand) would fight this one over the module.
        for other in $(dkms status -m it87 2>/dev/null | sed -n 's|^it87/\([^,:]*\)[,:].*|\1|p' | sort -u); do
            [[ "$other" == "$IT87_VERSION" ]] && continue
            note "removing it87 $other from DKMS"
            sudo dkms remove -m it87 -v "$other" --all
            sudo rm -rf "/usr/src/it87-$other"
        done
        # What the driver's own `make dkms` does, with this repo's version.
        if [[ -z "$(dkms status -m it87 -v "$IT87_VERSION" 2>/dev/null)" ]]; then
            sudo rm -rf "$src"
            sudo install -D -m 644 -t "$src" "$REPO"/it87/{dkms.conf,Makefile,compat.h,it87.c}
            sudo sed -i "s/^PACKAGE_VERSION=.*/PACKAGE_VERSION=\"$IT87_VERSION\"/" "$src/dkms.conf"
            echo "$IT87_VERSION" | sudo tee "$src/VERSION" >/dev/null
            sudo dkms add -m it87 -v "$IT87_VERSION"
        fi
        sudo dkms build -m it87 -v "$IT87_VERSION" -k "$kernel"
        sudo dkms install --force -m it87 -v "$IT87_VERSION" -k "$kernel"
        note "built and installed for $kernel"
    fi

    loaded="$(cat /sys/module/it87/version 2>/dev/null || true)"
    if [[ "$loaded" != "$IT87_VERSION" ]]; then
        if [[ -n "$loaded" ]] && ! sudo modprobe -r it87; then
            note "it87 $loaded is in use and stays loaded; $IT87_VERSION loads at the next boot"
        elif sudo modprobe it87; then
            note "loaded"
        else
            note "it87 didn't load; the kernel log says why: sudo dmesg | grep -i it87"
        fi
    fi
    if [[ "$(cat "$IT87_MODULES_LOAD" 2>/dev/null)" != it87 ]]; then
        echo it87 | sudo tee "$IT87_MODULES_LOAD" >/dev/null
        note "loads at boot ($IT87_MODULES_LOAD)"
    else
        note "loads at boot"
    fi

    # Names for the board's sensors in `sensors` (System 1, VRM MOS, PCH, ...),
    # for Gigabyte boards the driver identifies.
    names="$(mktemp -d)"
    if sh "$REPO/it87/Sensors configs/Gigabyte/install-sensorsd.sh" --dest "$names" >/dev/null 2>&1 &&
            [[ -f "$names/gigabyte-it87.conf" ]]; then
        if cmp -s "$names/gigabyte-it87.conf" "$IT87_SENSORS_D"; then
            note "sensor names in place"
        else
            sudo install -D -m 644 "$names/gigabyte-it87.conf" "$IT87_SENSORS_D"
            note "installed sensor names: $IT87_SENSORS_D"
        fi
    else
        note "no Gigabyte sensor names for this board: skipped"
    fi
    rm -rf "$names"
}

# elecdex's fonts, for the theme: into ~/.local/share/fonts/desktop-aura.
install_fonts() {
    step "fonts: Chakra Petch, Saira Condensed, JetBrains Mono"
    local entry path sum file tmp fetched=0
    mkdir -p "$FONT_DIR"
    for entry in "${FONTS[@]}"; do
        read -r path sum <<<"$entry"
        file="${path##*/}"
        file="${file//%5B/[}"
        file="${file//%5D/]}"
        [[ "$file" != OFL.txt ]] || file="${path%%/*}-OFL.txt"
        if [[ -f "$FONT_DIR/$file" ]] && sha256sum "$FONT_DIR/$file" | grep -q "^$sum "; then
            continue
        fi
        tmp="$(mktemp)"
        fetch "$FONTS_URL/$path" "$tmp"
        if ! sha256sum "$tmp" | grep -q "^$sum "; then
            rm -f "$tmp"
            die "$file didn't match its checksum: not installed"
        fi
        install -m 644 "$tmp" "$FONT_DIR/$file"
        rm -f "$tmp"
        fetched=1
    done
    if ((fetched)); then
        fc-cache -f "$FONT_DIR" >/dev/null
        note "installed in $FONT_DIR"
    else
        note "in place"
    fi
}

# The design system: the machine's theme.settings.py, applied to the desktop
# (window frames, panel, Qt apps, wallpapers, lock dialog, terminal).
install_theme() {
    step "theme: elecdex's look across the desktop"
    local settings="$MACHINE_DIR/theme.settings.py"
    if [[ ! -f "$settings" ]]; then
        note "skipped: machines/$MACHINE has no theme.settings.py (machines/template has one to copy)"
        return
    fi
    python3 -I "$REPO/theme/aura-theme.py" --apply --settings "$settings"
}

# The login screen, in the same look: a SDDM theme made from the machine's
# theme settings, in $LOGIN_THEME.
install_login_theme() {
    step "login screen (SDDM theme desktop-aura)"
    local settings="$MACHINE_DIR/theme.settings.py" made
    if [[ ! -f "$settings" ]]; then
        note "skipped: machines/$MACHINE has no theme.settings.py"
        return
    fi
    if [[ ! -d /usr/share/sddm/themes ]]; then
        note "skipped: SDDM isn't installed"
        return
    fi
    made="$(mktemp -d)"
    python3 -I "$REPO/theme/aura-theme.py" --login "$made/desktop-aura" --settings "$settings" >/dev/null
    if diff -rq "$made/desktop-aura" "$LOGIN_THEME" >/dev/null 2>&1; then
        note "up to date"
    else
        sudo rm -rf "$LOGIN_THEME"
        sudo cp -R "$made/desktop-aura" "$LOGIN_THEME"
        sudo chown -R root:root "$LOGIN_THEME"
        sudo chmod -R u=rwX,go=rX "$LOGIN_THEME"
        note "installed $LOGIN_THEME"
    fi
    rm -rf "$made"
    if ! grep -qs '^Current=desktop-aura$' "$LOGIN_CONF"; then
        printf '[Theme]\nCurrent=desktop-aura\n' | sudo tee "$LOGIN_CONF" >/dev/null
        note "SDDM uses it from the next login screen ($LOGIN_CONF; delete it for the old one)"
    fi
}

# The boot splash: the machine's logo, animated (a Plymouth theme made from its
# theme settings' LOGO), made the boot splash and put in the initramfs, where
# Plymouth starts. With SPLASH_EARLY=yes, the kernel option that starts it on
# the BIOS's screen at once, instead of once the graphics drivers load.
install_splash() {
    step "boot splash (Plymouth theme desktop-aura)"
    local settings="$MACHINE_DIR/theme.settings.py" plugins code=0 rebuild=0
    if [[ ! -f "$settings" ]]; then
        note "skipped: machines/$MACHINE has no theme.settings.py"
        return
    fi
    plugins="$(plymouth --get-splash-plugin-path 2>/dev/null || true)"
    if [[ -z "$plugins" || ! -e "$plugins/script.so" ]]; then
        note "skipped: Plymouth (with its script plugin) isn't installed"
        return
    fi
    python3 -I "$REPO/theme/aura-theme.py" --splash "$SPLASH_CACHE" --settings "$settings" || code=$?
    if ((code == 3)); then
        note "skipped: machines/$MACHINE/theme.settings.py has no LOGO"
        return
    fi
    ((code == 0)) || die "theme/aura-theme.py --splash failed (exit $code)"
    if diff -rq "$SPLASH_CACHE" "$SPLASH_THEME" >/dev/null 2>&1; then
        note "up to date"
    else
        sudo rm -rf "$SPLASH_THEME"
        sudo cp -R "$SPLASH_CACHE" "$SPLASH_THEME"
        sudo chown -R root:root "$SPLASH_THEME"
        sudo chmod -R u=rwX,go=rX "$SPLASH_THEME"
        note "installed $SPLASH_THEME"
        rebuild=1
    fi
    if [[ "$(update-alternatives --query default.plymouth 2>/dev/null | sed -n 's/^Value: //p')" != "$SPLASH_FILE" ]]; then
        sudo update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth \
            "$SPLASH_FILE" 100 >/dev/null
        sudo update-alternatives --set default.plymouth "$SPLASH_FILE" >/dev/null
        note "the boot splash is desktop-aura now (aura off splash puts the old one back)"
        rebuild=1
    fi
    if ((rebuild)); then
        note "rebuilding the initramfs, where the splash starts (a minute or so)"
        sudo update-initramfs -u
    fi
    splash_early
}

# SPLASH_EARLY: Plymouth starts drawing on the firmware's framebuffer (the
# BIOS's screen, through simpledrm) right away, and moves to every monitor once
# the graphics drivers load. Without it, it waits for the drivers.
splash_early() {
    # (grub-mkconfig expands $GRUB_CMDLINE_LINUX_DEFAULT when it reads the file.)
    # shellcheck disable=SC2016
    local want='GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT plymouth.use-simpledrm"'
    if [[ "$SPLASH_EARLY" == yes ]]; then
        if grep -qsxF "$want" "$SPLASH_GRUB"; then
            return
        fi
        if ! command -v update-grub >/dev/null; then
            note "SPLASH_EARLY: no update-grub here (not GRUB?): add plymouth.use-simpledrm to the kernel's options yourself"
            return
        fi
        printf '%s\n' "# Desktop-Aura (setup.sh, SPLASH_EARLY=yes in machine.conf): start the boot" \
            "# splash on the BIOS's screen at once, not when the graphics drivers load." "$want" |
            sudo tee "$SPLASH_GRUB" >/dev/null
        sudo update-grub
        note "from the next boot, the splash starts on the BIOS's screen ($SPLASH_GRUB)"
    elif [[ -f "$SPLASH_GRUB" ]]; then
        sudo rm -f "$SPLASH_GRUB"
        sudo update-grub
        note "from the next boot, the splash waits for the graphics drivers again"
    fi
}

# Fan control: the controller, the machine's curves (checked against the
# hardware first) and the Desktop-Aura-fans service, which runs from boot.
install_fans() {
    step "fan control ($FANS_SERVICE)"
    local settings="$MACHINE_DIR/fans.settings.py" changed=0 pair src dst mode
    if [[ ! -f "$settings" ]]; then
        note "skipped: machines/$MACHINE has no fans.settings.py"
        return
    fi
    if ! python3 -I "$REPO/fans/aura-fans.py" --settings "$settings" --check; then
        note "not installed: fix the settings above (the fans stay as they are)"
        return
    fi
    for pair in "$REPO/fans/aura-fans.py|$FANS_BIN|755" "$settings|$FANS_SETTINGS|644" \
                "$REPO/systemd/$FANS_SERVICE|$FANS_UNIT|644"; do
        IFS='|' read -r src dst mode <<<"$pair"
        if ! cmp -s "$src" "$dst"; then
            sudo install -D -m "$mode" "$src" "$dst"
            changed=1
        fi
    done
    if ((changed)); then
        sudo systemctl daemon-reload
    fi
    if ! systemctl is-enabled --quiet "$FANS_SERVICE" 2>/dev/null; then
        sudo systemctl enable "$FANS_SERVICE"
    fi
    if ! systemctl is-active --quiet "$FANS_SERVICE"; then
        sudo systemctl start "$FANS_SERVICE"
        note "started: the fans follow machines/$MACHINE/fans.settings.py"
    elif ((changed)); then
        sudo systemctl restart "$FANS_SERVICE"
        note "restarted with the new curves"
    else
        note "running, curves up to date"
    fi
    sleep 3
    python3 -I "$FANS_BIN" --status 2>&1 | sed 's/^/    /' || true
    note "Stopping it gives the fans back to the BIOS: sudo systemctl stop $FANS_SERVICE"
    if [[ ! -f /var/lib/desktop-aura/fans-calibration.json ]]; then
        note "Not calibrated yet (the controller keeps every fan at its \"min\" or more)."
        note "To measure how slow each fan can turn, once (about 90 s a fan):"
        note "  sudo systemctl stop $FANS_SERVICE && sudo $FANS_BIN --calibrate; sudo systemctl start $FANS_SERVICE"
    fi
}

# ckb-next keeps its profiles in memory and writes them back as it quits, so it
# has to be closed while its file is changed. start_ckb_next starts it again.
close_ckb_next() {
    pgrep -x ckb-next >/dev/null || return 0
    note "closing ckb-next (it saves your profile as it quits, and is started again below)"
    ckb-next --close >/dev/null 2>&1 || true
    for _ in $(seq 50); do
        pgrep -x ckb-next >/dev/null || return 0
        sleep 0.2
    done
    die "ckb-next didn't quit. Quit it from its tray icon, then run setup.sh again"
}

install_profile() {
    step "ckb-next lighting profile"
    local saved="$MACHINE_DIR/ckb-next/ckb-next.conf"
    if [[ -f "$CKB_CONF" ]] && ((!REPLACE_PROFILE)); then
        note "keeping your current profile (--profile replaces it with the one in machines/$MACHINE)"
        return
    fi
    if [[ ! -f "$saved" ]]; then
        if [[ -f "$CKB_CONF" ]]; then
            note "machines/$MACHINE has no saved ckb-next profile, so yours stays"
        else
            note "machines/$MACHINE has no saved ckb-next profile: ckb-next makes its own as it starts"
        fi
        return
    fi
    if [[ -f "$CKB_CONF" ]]; then
        close_ckb_next
        backup "$CKB_CONF"
    fi
    install -D -m 644 "$saved" "$CKB_CONF"
    note "installed $CKB_CONF from machines/$MACHINE"
}

# The profile in use becomes Desktop-Aura > Main, the first and current
# profile and mode; the first time, it is also cleaned up (ckb-next/aura-profile.py
# says how). Later runs only check that, so your changes in ckb-next stay.
install_ckb_profile() {
    step "ckb-next profile: Desktop-Aura > Main"
    if [[ ! -f "$CKB_CONF" ]]; then
        note "no ckb-next profile yet: skipped. Once ckb-next has made one, run ./setup.sh --user again."
        return
    fi
    if python3 -I "$REPO/ckb-next/aura-profile.py" --check "$CKB_CONF" >/dev/null; then
        note "already set up"
        return
    fi
    close_ckb_next
    backup "$CKB_CONF"
    python3 -I "$REPO/ckb-next/aura-profile.py" "$CKB_CONF" | sed 's/^/    /'
}

# OpenRGB keeps its settings in memory and writes them all back when one
# changes, so its settings and profiles are only changed while it is closed.
install_openrgb_config() {
    step "OpenRGB settings, zone layout and the $OPENRGB_PROFILE profile"
    local file running=0
    pgrep -x openrgb >/dev/null && running=1
    for file in "${OPENRGB_FILES[@]}"; do
        if [[ -f "$OPENRGB_CONFIG/$file" ]] && ((!REPLACE_PROFILE)); then
            note "keeping your $file"
            continue
        fi
        if [[ ! -f "$MACHINE_DIR/openrgb/$file" ]]; then
            if [[ -f "$OPENRGB_CONFIG/$file" ]]; then
                note "machines/$MACHINE has no saved $file, so yours stays"
            else
                note "machines/$MACHINE has no saved $file: OpenRGB makes its own"
            fi
            continue
        fi
        [[ -f "$OPENRGB_CONFIG/$file" ]] && backup "$OPENRGB_CONFIG/$file"
        install -D -m 644 "$MACHINE_DIR/openrgb/$file" "$OPENRGB_CONFIG/$file"
        note "installed $OPENRGB_CONFIG/$file from machines/$MACHINE"
    done

    # The profile: every light in Direct mode, dim gray until ckb-monitor
    # colors it. OpenRGB saves it itself, so it matches this machine's devices.
    local profile="$OPENRGB_CONFIG/profiles/$OPENRGB_PROFILE.json"
    if [[ -f "$profile" ]]; then
        note "keeping your $OPENRGB_PROFILE profile"
    elif ((running)); then
        note "OpenRGB is running, so the $OPENRGB_PROFILE profile wasn't made: quit it"
        note "(tray icon > Quit) and run setup.sh again"
    elif ! command -v openrgb >/dev/null; then
        note "OpenRGB isn't installed: no $OPENRGB_PROFILE profile"
    elif openrgb --noautoconnect --mode direct --color "$OPENRGB_PROFILE_COLOR" \
            --save-profile "$OPENRGB_PROFILE" >/dev/null 2>&1 && [[ -f "$profile" ]]; then
        note "made the $OPENRGB_PROFILE profile: every light in Direct mode, dim gray"
    else
        note "OpenRGB couldn't make the $OPENRGB_PROFILE profile; its log is in $OPENRGB_CONFIG/logs"
    fi

    # Load it when OpenRGB opens and after sleep (openrgb/aura-openrgb.py).
    local check=0
    python3 -I "$REPO/openrgb/aura-openrgb.py" --check "$OPENRGB_CONFIG/OpenRGB.json" || check=$?
    if ((check == 0)); then
        note "OpenRGB loads the $OPENRGB_PROFILE profile when it opens and after sleep"
    elif ((check == 3)); then
        # Your own choice of profile: it only says so, and changes nothing.
        python3 -I "$REPO/openrgb/aura-openrgb.py" "$OPENRGB_CONFIG/OpenRGB.json" | sed 's/^/    /'
    elif ((running)); then
        note "OpenRGB is running, so it wasn't set to load the $OPENRGB_PROFILE profile: quit it"
        note "(tray icon > Quit) and run setup.sh again"
    else
        python3 -I "$REPO/openrgb/aura-openrgb.py" "$OPENRGB_CONFIG/OpenRGB.json" | sed 's/^/    /'
    fi
}

install_monitor() {
    step "ckb-monitor, run at login by the $SERVICE user service"
    install -D -m 755 "$REPO/ckb-monitor.py" "$MONITOR"
    install_settings "$MACHINE_DIR/ckb-monitor.settings.py" "$MONITOR_SETTINGS"
    install -D -m 644 "$REPO/systemd/$SERVICE" "$CONFIG/systemd/user/$SERVICE"
    systemctl --user daemon-reload
    systemctl --user enable --quiet "$SERVICE"
    if [[ -f "$MONITOR_SETTINGS" ]]; then
        note "installed $MONITOR, with machines/$MACHINE's settings, and enabled $SERVICE"
    else
        note "installed $MONITOR (machines/$MACHINE has no settings for it) and enabled $SERVICE"
    fi

    # A copy started by hand would fight the service over the keyboard.
    local service_pid others
    service_pid="$(systemctl --user show -p MainPID --value "$SERVICE")"
    others="$(pgrep -f 'python[0-9.]* .*ckb[-_]monitor[^ ]*\.py' | grep -vx "$service_pid" || true)"
    if [[ -n "$others" ]]; then
        note "not starting it yet: ckb-monitor is already running outside the service"
        note "(PID ${others//$'\n'/ }). Stop that copy, then: systemctl --user start $SERVICE"
    else
        systemctl --user restart "$SERVICE"
        note "running. Logs: journalctl --user -u $SERVICE"
    fi
}

install_lights_autostart() {
    step "Login autostart: ckb-next and OpenRGB, once the tray is up"
    mkdir -p "$CONFIG/autostart"
    # ckb-next owns its autostart file and replaces it whenever its start differs
    # from the copy built into ckb-next, so the tray line is only ever appended.
    # The file is read-only, so write a new one and swap it in.
    if [[ ! -f "$CKB_AUTOSTART" ]]; then
        install -m 644 "$REPO/autostart/ckb-next.autostart.desktop" "$CKB_AUTOSTART"
        note "installed $CKB_AUTOSTART"
    elif grep -q '^X-LXQt-Need-Tray=' "$CKB_AUTOSTART"; then
        note "ckb-next: already set to wait for the tray"
    else
        local tmp="$CKB_AUTOSTART.desktop-aura.tmp"
        {
            cat "$CKB_AUTOSTART"
            [[ -z "$(tail -c 1 "$CKB_AUTOSTART")" ]] || echo
            echo 'X-LXQt-Need-Tray=true'
        } > "$tmp"
        mv -f "$tmp" "$CKB_AUTOSTART"
        note "ckb-next: now waits for the tray at login"
    fi
    # OpenRGB deletes its own OpenRGB.desktop at start-up unless its "Start at
    # Login" setting is on, so Desktop-Aura's entry has a name of its own.
    if [[ -f "$CONFIG/autostart/OpenRGB.desktop" ]]; then
        rm -f "$OPENRGB_AUTOSTART"
        note "OpenRGB: its own Start at Login is on, so that starts it"
        grep -q -- '--server' "$CONFIG/autostart/OpenRGB.desktop" ||
            note "add --server to its Custom Arguments (Settings > Start at Login) for the case lighting"
    else
        install -m 644 "$REPO/autostart/desktop-aura-openrgb.desktop" "$OPENRGB_AUTOSTART"
        note "OpenRGB: starts in the tray at login, with its SDK server on"
    fi
}

install_elecdex_autostart() {
    step "Login autostart: elecdex on every monitor"
    mkdir -p "$CONFIG/autostart"
    install_elecdex_launcher
    # The autostart entry needs the launcher's full path, so @HOME@ is filled in.
    local entry
    entry="$(<"$REPO/autostart/elecdex.desktop")"
    printf '%s\n' "${entry//@HOME@/"$HOME"}" > "$ELECDEX_AUTOSTART"
    chmod 644 "$ELECDEX_AUTOSTART"
    note "elecdex: opens on every monitor at login, each with its own profile"
    note "(which monitor gets which: SCREENS in machines/$MACHINE/elecdex-monitors.settings.py)"
}

# elecdex-monitors.py opens elecdex on each monitor with a profile of its own,
# and makes a missing profile from its saved copy in the machine's folder, so
# the path of the saved copies is filled in as it is installed. The machine's
# settings (SCREENS) go next to it.
install_elecdex_launcher() {
    local launcher
    launcher="$(<"$REPO/elecdex/elecdex-monitors.py")"
    printf '%s\n' "${launcher//@SAVED@/"$ELECDEX_SAVED"}" > "$ELECDEX_LAUNCHER"
    chmod 755 "$ELECDEX_LAUNCHER"
    install_settings "$MACHINE_DIR/elecdex-monitors.settings.py" "$ELECDEX_SETTINGS"
}

# codestream, a screensaver. It is installed with the repo's path filled in
# (it shows this repo when its settings name no SOURCES), its settings go next
# to it, and it is added to xscreensaver's list once, at the end, so the
# position of the screensaver already picked there stays the same.
install_screensaver() {
    step "codestream screensaver"
    local script entry
    script="$(<"$REPO/Screensavers/codestream.py")"
    mkdir -p "$(dirname "$CODESTREAM")"
    printf '%s\n' "${script//@REPO@/"$REPO"}" > "$CODESTREAM"
    chmod 755 "$CODESTREAM"
    install_settings "$MACHINE_DIR/codestream.settings.py" "$CODESTREAM_SETTINGS"
    if [[ -f "$CODESTREAM_SETTINGS" ]]; then
        note "installed $CODESTREAM, with machines/$MACHINE's settings"
    else
        note "installed $CODESTREAM (machines/$MACHINE has no settings for it: it shows this repo)"
    fi
    note "try it in a window: $CODESTREAM   (Esc closes it)"

    if [[ ! -f "$XSCREENSAVER_CONF" ]]; then
        note "no $XSCREENSAVER_CONF: if you use xscreensaver, open its settings once"
        note "(xscreensaver-settings), then run ./setup.sh --user again"
        return
    fi
    restore_screensaver_mode
    if grep -qF "$CODESTREAM" "$XSCREENSAVER_CONF"; then
        note "xscreensaver lists it already, as Codestream"
        return
    fi
    if ! grep -q '^programs:' "$XSCREENSAVER_CONF"; then
        note "$XSCREENSAVER_CONF has no programs: list, so it isn't added there"
        return
    fi
    backup "$XSCREENSAVER_CONF"
    # The list's lines end in a backslash; the first line that doesn't ends it.
    # (The entry goes through the environment: awk -v would turn its \n into
    # a line break.)
    # shellcheck disable=SC1003  # the backslashes are the entry's own
    entry="$(printf '\t\t\t\t"Codestream"  python3 -I %s\t    \\n\\' "$CODESTREAM")"
    ENTRY="$entry" awk '
        /^programs:/ { list = 1 }
        list && !/\\$/ { print ENVIRON["ENTRY"]; list = 0 }
        { print }
    ' "$XSCREENSAVER_CONF" > "$XSCREENSAVER_CONF.new"
    mv "$XSCREENSAVER_CONF.new" "$XSCREENSAVER_CONF"
    note "added to xscreensaver as Codestream: to use it, open xscreensaver-settings,"
    note "set Mode to \"Only One Screen Saver\" and pick Codestream"
}

# `aura off screensaver` sets xscreensaver to blank the screen and keeps the
# mode and screensaver it had in $AURA_STATE/xscreensaver-mode; this puts them
# back. (xscreensaver rereads its file when it changes.)
restore_screensaver_mode() {
    local saved="$AURA_STATE/xscreensaver-mode" mode selected
    [[ -f "$saved" ]] || return 0
    read -r mode selected < "$saved"
    if [[ "$mode" =~ ^[a-z]+$ && "$selected" =~ ^-?[0-9]+$ ]] && grep -q '^mode:' "$XSCREENSAVER_CONF"; then
        backup "$XSCREENSAVER_CONF"
        sed -i -e "s/^mode:.*/mode:\t\t$mode/" -e "s/^selected:.*/selected:\t$selected/" "$XSCREENSAVER_CONF"
        note "xscreensaver: back to mode \"$mode\", as before aura off screensaver"
    fi
    rm -f "$saved"
}

# aura: the command (a link to this repo's ./aura, so it is always current)
# and its entry in the applications menu, which opens it in a terminal.
install_app() {
    step "aura: Desktop-Aura's switchboard (the aura command and the menu entry)"
    mkdir -p "$(dirname "$AURA_BIN")"
    ln -sfn "$REPO/aura" "$AURA_BIN"
    install -D -m 644 "$REPO/app/desktop-aura.svg" "$AURA_ICON"
    local entry
    entry="$(<"$REPO/app/desktop-aura.desktop")"
    mkdir -p "$(dirname "$AURA_ENTRY")"
    printf '%s\n' "${entry//@REPO@/"$REPO"}" > "$AURA_ENTRY"
    chmod 644 "$AURA_ENTRY"
    note "aura status · aura on/off PART · aura config PART · aura fans watch/test · aura help"
    note "or Desktop-Aura in the applications menu (System Tools)"
}

start_ckb_next() {
    if pgrep -x ckb-next >/dev/null; then
        return
    fi
    if [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] && command -v ckb-next >/dev/null; then
        setsid -f ckb-next --background >/dev/null 2>&1 </dev/null
        note "started ckb-next in the tray"
    fi
}

start_openrgb() {
    if pgrep -x openrgb >/dev/null; then
        if ! (exec 3<>/dev/tcp/127.0.0.1/6742) 2>/dev/null; then
            note "OpenRGB is running without its SDK server, which the case lighting needs:"
            note "turn it on (SDK Server tab > Start Server) or restart OpenRGB"
        fi
        return
    fi
    if [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] && command -v openrgb >/dev/null; then
        setsid -f openrgb --startminimized --server >/dev/null 2>&1 </dev/null
        note "started OpenRGB in the tray with its SDK server on"
    fi
}

# Opens elecdex on each monitor that doesn't have it yet. A window that is
# already open is left alone.
start_elecdex() {
    if [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" && -x /opt/elecdex/elecdex ]]; then
        "$ELECDEX_LAUNCHER" | sed 's/^/    /' ||
            note "couldn't open elecdex on every monitor: run $ELECDEX_LAUNCHER to see why"
    fi
}

save_profile() {
    step "Saving your profiles in machines/$MACHINE"
    if [[ -f "$CKB_CONF" ]]; then
        install -D -m 644 "$CKB_CONF" "$MACHINE_DIR/ckb-next/ckb-next.conf"
        note "saved $CKB_CONF to machines/$MACHINE/ckb-next/"
    else
        note "no ckb-next profile at $CKB_CONF to save"
    fi
    local file settings=()
    for file in "${OPENRGB_FILES[@]}"; do
        if [[ -f "$OPENRGB_CONFIG/$file" ]]; then
            install -D -m 644 "$OPENRGB_CONFIG/$file" "$MACHINE_DIR/openrgb/$file"
            note "saved $OPENRGB_CONFIG/$file to machines/$MACHINE/openrgb/"
        fi
    done
    [[ -f "$MACHINE_DIR/elecdex-monitors.settings.py" ]] &&
        settings=(--settings "$MACHINE_DIR/elecdex-monitors.settings.py")
    if ! python3 -I "$REPO/elecdex/elecdex-monitors.py" --save "${settings[@]}" \
            --saved "$ELECDEX_SAVED" | sed 's/^/    /'; then
        note "some elecdex files couldn't be read (above); their saved copies are unchanged"
    fi
    note "Commit machines/$MACHINE to keep them."
}

# Each part's steps. In --user mode, the ones that need sudo to install are
# left out (run ./setup.sh without --user for them).
part_it87() {
    if [[ "$MODE" == all ]]; then
        install_it87
    else
        step "it87 sensor driver"
        note "needs sudo: run ./setup.sh without --user (or aura on it87)"
    fi
}
part_fans() {
    if [[ "$MODE" == all ]]; then
        install_fans
    else
        step "fan control ($FANS_SERVICE)"
        note "needs sudo: run ./setup.sh without --user (or aura on fans)"
    fi
}
part_lights() {
    if [[ "$MODE" == all ]]; then
        install_ckb_next
        setup_daemon
        install_openrgb
    fi
    install_profile
    install_ckb_profile
    install_openrgb_config
    install_lights_autostart
    start_ckb_next
    start_openrgb
    install_monitor
}
part_elecdex() {
    if [[ "$MODE" == all ]]; then
        install_elecdex
    fi
    install_elecdex_autostart
    start_elecdex
}
part_screensaver() { install_screensaver; }
part_look() {
    install_fonts
    install_theme
}
part_login() {
    if [[ "$MODE" == all ]]; then
        install_fonts
        install_login_theme
    else
        step "login screen (SDDM theme desktop-aura)"
        note "needs sudo: run ./setup.sh without --user (or aura on login)"
    fi
}

part_splash() {
    if [[ "$MODE" == all ]]; then
        install_splash
    else
        step "boot splash (Plymouth theme desktop-aura)"
        note "needs sudo: run ./setup.sh without --user (or aura on splash)"
    fi
}

# A part's steps if machine.conf has it on.
run_part() {
    local part="$1" switch="${1^^}"
    if [[ "${!switch}" == yes ]]; then
        "part_$part"
    else
        step "$part: off"
        note "$switch=no in machines/$MACHINE/machine.conf: aura on $part turns it on"
        note "(if it is still on from before, aura off $part turns it off)"
    fi
}

main() {
    while (($#)); do
        case "$1" in
            --user) MODE=user ;;
            --profile) REPLACE_PROFILE=1 ;;
            --save-profile) MODE=save ;;
            --machine)
                (($# > 1)) || { usage >&2; return 2; }
                MACHINE_ARG="$2"
                shift
                ;;
            --machine=*) MACHINE_ARG="${1#--machine=}" ;;
            --only)
                (($# > 1)) || { usage >&2; return 2; }
                ONLY="$2"
                shift
                ;;
            --only=*) ONLY="${1#--only=}" ;;
            -h|--help) usage; return 0 ;;
            *) usage >&2; return 2 ;;
        esac
        shift
    done
    ((EUID != 0)) || die "run this as your own user, not root; it asks for sudo when needed"
    if [[ -n "$ONLY" ]] && ! printf '%s\n' "${PARTS[@]}" | grep -qxF -- "$ONLY"; then
        die "--only: no part named \"$ONLY\" (the parts: ${PARTS[*]})"
    fi

    pick_machine
    if [[ "$MODE" == save ]]; then
        save_profile
        return
    fi
    if ((REPLACE_PROFILE)) && pgrep -x openrgb >/dev/null; then
        die "quit OpenRGB first (tray icon > Quit): --profile replaces its settings files"
    fi

    if [[ -n "$ONLY" ]]; then
        run_part "$ONLY"
        install_app
        return
    fi
    if [[ "$MODE" == all ]]; then
        install_packages
    fi
    local part
    for part in "${PARTS[@]}"; do
        run_part "$part"
    done
    install_app

    step "Done: machines/$MACHINE"
    python3 -I "$REPO/aura" status || true
    note "None of them restart on their own: kill one and it stays dead."
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi

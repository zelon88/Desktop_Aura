#!/usr/bin/env bash
# Desktop-Aura setup: installs ckb-next (built from source), OpenRGB, elecdex
# and ckb-monitor (keyboard meters and temperature-colored case lighting), adds
# the Desktop-Aura layers to your ckb-next profile, and makes everything start
# at boot or login.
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
MONITOR="$CONFIG/ckb-monitor.py"
SERVICE="Desktop-Aura.service"
CKB_CONF="$CONFIG/ckb-next/ckb-next.conf"
CKB_AUTOSTART="$CONFIG/autostart/ckb-next.autostart.desktop"
OPENRGB_CONFIG="$CONFIG/OpenRGB"
OPENRGB_FILES=(OpenRGB.json Configuration.json)  # settings, device and zone layout
OPENRGB_AUTOSTART="$CONFIG/autostart/desktop-aura-openrgb.desktop"
DAEMON_DROPIN="/etc/systemd/system/ckb-next-daemon.service.d/desktop-aura.conf"

# ckb-next's build dependencies on Ubuntu 24.04, plus what this script uses
PACKAGES=(build-essential cmake git pkg-config curl python3
          libudev-dev qtbase5-dev zlib1g-dev libpulse-dev libquazip5-dev
          libqt5x11extras5-dev libxcb-screensaver0-dev libxcb-ewmh-dev libxcb1-dev
          qttools5-dev libdbusmenu-qt5-dev)

REPLACE_PROFILE=0

usage() {
    cat <<EOF
Usage: ./setup.sh [option]

  (no option)      install or update everything
  --user           only the per-user parts, no sudo: ckb-monitor, the
                   $SERVICE user service, the profile layers, the OpenRGB
                   settings and the login autostart entries
  --profile        also replace your ckb-next profile and OpenRGB settings with
                   the ones in this repo (yours are backed up first; ckb-next
                   is closed and restarted, OpenRGB must be quit beforehand)
  --save-profile   copy your current ckb-next profile and OpenRGB settings into
                   this repo
  -h, --help       show this help
EOF
}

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

install_packages() {
    step "Packages"
    local missing=() pkg
    for pkg in "${PACKAGES[@]}"; do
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

# ckb-next keeps its profiles in memory and writes them back as it quits, so it
# has to be closed while its file is changed. start_ckb_next starts it again.
close_ckb_next() {
    pgrep -x ckb-next >/dev/null || return 0
    note "closing ckb-next (it saves your profile as it quits, and is started again below)"
    ckb-next --close >/dev/null 2>&1 || true
    local i
    for i in $(seq 50); do
        pgrep -x ckb-next >/dev/null || return 0
        sleep 0.2
    done
    die "ckb-next didn't quit. Quit it from its tray icon, then run setup.sh again"
}

install_profile() {
    step "ckb-next lighting profile"
    if [[ -f "$CKB_CONF" ]] && ((!REPLACE_PROFILE)); then
        note "keeping your current profile (--profile replaces it with this repo's)"
        return
    fi
    if [[ -f "$CKB_CONF" ]]; then
        close_ckb_next
        backup "$CKB_CONF"
    fi
    install -D -m 644 "$REPO/ckb-next/ckb-next.conf" "$CKB_CONF"
    note "installed $CKB_CONF"
}

install_layers() {
    step "ckb-next layers: faint white under everything, mic on the media keys"
    if [[ ! -f "$CKB_CONF" ]]; then
        note "no ckb-next profile yet: skipped"
        return
    fi
    if python3 -I "$REPO/ckb-next/aura-layers.py" --check "$CKB_CONF" >/dev/null; then
        note "already in your profile"
        return
    fi
    close_ckb_next
    backup "$CKB_CONF"
    python3 -I "$REPO/ckb-next/aura-layers.py" "$CKB_CONF" | sed 's/^/    /'
}

install_openrgb_config() {
    step "OpenRGB settings and zone layout"
    local file
    for file in "${OPENRGB_FILES[@]}"; do
        if [[ -f "$OPENRGB_CONFIG/$file" ]] && ((!REPLACE_PROFILE)); then
            note "keeping your $file"
            continue
        fi
        [[ -f "$OPENRGB_CONFIG/$file" ]] && backup "$OPENRGB_CONFIG/$file"
        install -D -m 644 "$REPO/openrgb/$file" "$OPENRGB_CONFIG/$file"
        note "installed $OPENRGB_CONFIG/$file"
    done
}

install_monitor() {
    step "ckb-monitor, run at login by the $SERVICE user service"
    install -D -m 755 "$REPO/ckb-monitor.py" "$MONITOR"
    install -D -m 644 "$REPO/systemd/$SERVICE" "$CONFIG/systemd/user/$SERVICE"
    systemctl --user daemon-reload
    systemctl --user enable --quiet "$SERVICE"
    note "installed $MONITOR and enabled $SERVICE"

    # A copy started by hand would fight the service over the keyboard.
    local service_pid others
    service_pid="$(systemctl --user show -p MainPID --value "$SERVICE")"
    others="$(pgrep -f 'python[0-9.]* .*ckb[-_]monitor[^ ]*\.py' | grep -vx "$service_pid" || true)"
    if [[ -n "$others" ]]; then
        note "not starting it yet: ckb-monitor is already running outside the service"
        note "(PID $(echo $others)). Stop that copy, then: systemctl --user start $SERVICE"
    else
        systemctl --user restart "$SERVICE"
        note "running. Logs: journalctl --user -u $SERVICE"
    fi
}

install_autostart() {
    step "Login autostart: ckb-next and OpenRGB (once the tray is up), elecdex"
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
    install -m 644 "$REPO/autostart/elecdex.desktop" "$CONFIG/autostart/elecdex.desktop"
    note "elecdex: starts at login"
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

save_profile() {
    [[ -f "$CKB_CONF" ]] || die "no ckb-next profile at $CKB_CONF"
    install -D -m 644 "$CKB_CONF" "$REPO/ckb-next/ckb-next.conf"
    echo "Saved $CKB_CONF to $REPO/ckb-next/"
    local file
    for file in "${OPENRGB_FILES[@]}"; do
        if [[ -f "$OPENRGB_CONFIG/$file" ]]; then
            install -D -m 644 "$OPENRGB_CONFIG/$file" "$REPO/openrgb/$file"
            echo "Saved $OPENRGB_CONFIG/$file to $REPO/openrgb/"
        fi
    done
    echo "Commit them to keep them."
}

main() {
    local mode=all
    while (($#)); do
        case "$1" in
            --user) mode=user ;;
            --profile) REPLACE_PROFILE=1 ;;
            --save-profile) mode=save ;;
            -h|--help) usage; return 0 ;;
            *) usage >&2; return 2 ;;
        esac
        shift
    done
    ((EUID != 0)) || die "run this as your own user, not root; it asks for sudo when needed"

    if [[ "$mode" == save ]]; then
        save_profile
        return
    fi
    if ((REPLACE_PROFILE)) && pgrep -x openrgb >/dev/null; then
        die "quit OpenRGB first (tray icon > Quit): --profile replaces its settings files"
    fi

    if [[ "$mode" == all ]]; then
        install_packages
        install_ckb_next
        setup_daemon
        install_elecdex
        install_openrgb
    fi
    install_profile
    install_layers
    install_openrgb_config
    install_autostart
    start_ckb_next
    start_openrgb
    install_monitor

    step "Done"
    note "At boot:  ckb-next-daemon"
    note "At login: ckb-next and OpenRGB (tray), elecdex,"
    note "          $SERVICE (keyboard meters and case lighting)"
    note "None of them restart on their own: kill one and it stays dead."
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi

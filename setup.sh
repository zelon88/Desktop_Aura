#!/usr/bin/env bash
# Desktop-Aura setup: installs ckb-next (built from source), elecdex and the
# ckb-monitor keyboard meters, and makes them start at boot or login.
# Safe to rerun: finished steps are skipped, and sudo is only used when a
# system-wide change is actually needed. See README.md.
set -euo pipefail

CKB_NEXT_VERSION="0.6.2"
ELECDEX_VERSION="0.1.13"
CKB_NEXT_GIT="https://github.com/ckb-next/ckb-next.git"
ELECDEX_RELEASES="https://github.com/kurouna/elecdex/releases/download"

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG="$HOME/.config"
MONITOR="$CONFIG/ckb-monitor.py"
SERVICE="Desktop-Aura.service"
CKB_CONF="$CONFIG/ckb-next/ckb-next.conf"
CKB_AUTOSTART="$CONFIG/autostart/ckb-next.autostart.desktop"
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
                   $SERVICE user service and the login autostart entries
  --profile        also replace your ckb-next lighting profile with the one in
                   this repo (yours is backed up first; quit ckb-next before)
  --save-profile   copy your current ckb-next lighting profile into this repo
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
    curl -fL --proto '=https' --progress-bar -o "$dir/elecdex.deb" \
        "$ELECDEX_RELEASES/v$ELECDEX_VERSION/elecdex-linux-$arch-$ELECDEX_VERSION.deb"
    sudo apt-get install -y "$dir/elecdex.deb"
    rm -rf "$dir"
}

install_profile() {
    step "ckb-next lighting profile"
    if [[ -f "$CKB_CONF" ]] && ((!REPLACE_PROFILE)); then
        note "keeping your current profile (--profile replaces it with this repo's)"
        return
    fi
    if [[ -f "$CKB_CONF" ]]; then
        local backup
        backup="$CKB_CONF.before-desktop-aura-$(date +%Y%m%d-%H%M%S)"
        cp -p "$CKB_CONF" "$backup"
        note "backed up your profile to $backup"
    fi
    install -D -m 644 "$REPO/ckb-next/ckb-next.conf" "$CKB_CONF"
    note "installed $CKB_CONF"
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
    step "Login autostart: ckb-next (once the tray is up) and elecdex"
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

save_profile() {
    [[ -f "$CKB_CONF" ]] || die "no ckb-next profile at $CKB_CONF"
    install -D -m 644 "$CKB_CONF" "$REPO/ckb-next/ckb-next.conf"
    echo "Saved $CKB_CONF to $REPO/ckb-next/ckb-next.conf. Commit it to keep it."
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
    if ((REPLACE_PROFILE)) && pgrep -x ckb-next >/dev/null; then
        die "quit ckb-next first (tray icon > Quit): it saves its own copy of the profile on exit"
    fi

    if [[ "$mode" == all ]]; then
        install_packages
        install_ckb_next
        setup_daemon
        install_elecdex
    fi
    install_profile
    install_autostart
    start_ckb_next
    install_monitor

    step "Done"
    note "At boot:  ckb-next-daemon"
    note "At login: ckb-next (tray), elecdex, $SERVICE (keyboard meters)"
    note "None of them restart on their own: kill one and it stays dead."
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi

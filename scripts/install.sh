#!/bin/sh
# Install Electron from a release, or build and install current main.
set -eu

die() { printf 'VoiceStudio: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
usage() {
    cat <<'HELP'
VoiceStudio Electron installer (Linux)

  curl -fsSL https://voicestudio.sh/install | sh
  curl -fsSL https://voicestudio.sh/install | sh -s -- --version X.Y.Z
  curl -fsSL https://voicestudio.sh/install | sh -s -- --main

  --version VERSION  Install a published Electron version (optional v prefix)
  --main, --source   Clone main, build Electron, and install the desktop app
  --binary          Install a release (default)
  --uninstall       Remove the installed app, preserving all user data
  --help            Show this help

Release installs require curl and a SHA-256 tool. Main builds also require
Git, Node.js 22+, Bun, Rust/Cargo, uv, and native build dependencies (see README).
The installer preserves settings, models, and projects. Quit VoiceStudio first.
Versions without Electron artifacts are not supported; Tauri is archived.
HELP
}

MODE=binary
VS_VERSION=
UNINSTALL=0
INSTALL_OPTION=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --main|--source) MODE=main; INSTALL_OPTION=1 ;;
        --binary) MODE=binary; INSTALL_OPTION=1 ;;
        --uninstall) UNINSTALL=1 ;;
        --version)
            [ "$#" -ge 2 ] || die '--version requires a value'
            VS_VERSION=${2#v}; INSTALL_OPTION=1; shift ;;
        --help|-h) usage; exit 0 ;;
        *) die "Unknown option: $1 (see --help)" ;;
    esac
    shift
done
[ "$UNINSTALL-$INSTALL_OPTION" != 1-1 ] || die '--uninstall cannot be combined with installation options'
[ "$MODE" != main ] || [ -z "$VS_VERSION" ] || die '--main cannot be combined with --version'
valid_version() {
    # Versions are used in URLs and filenames; reject paths and shell syntax.
    printf '%s\n' "$1" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[A-Za-z0-9]+([.-][A-Za-z0-9]+)*)?$'
}
[ -z "$VS_VERSION" ] || valid_version "$VS_VERSION" || die 'Invalid version; use X.Y.Z or X.Y.Z-prerelease'
[ "$(uname -s)" = Linux ] || die 'This build supports Linux only.'
OS=linux
if [ -n "${VOICESTUDIO_INSTALL_DIR:-}" ]; then
    case "$VOICESTUDIO_INSTALL_DIR" in /*) ;; *) die 'Install directory must be absolute';; esac
    [ -d "$VOICESTUDIO_INSTALL_DIR" ] && [ -w "$VOICESTUDIO_INSTALL_DIR" ] || die 'Custom install directory must exist and be writable.'
fi
require_closed() {
    if have pgrep && { pgrep -x VoiceStudio >/dev/null 2>&1 || pgrep -f '(^|/)voicestudio-(electron|desktop)([[:space:]]|$)' >/dev/null 2>&1; }; then
        die 'Quit VoiceStudio completely, then run this command again. No app files were changed.'
    fi
}
require_closed
if [ "$UNINSTALL" = 1 ]; then
    # Move only the named application into a recoverable sibling directory.
    # Never traverse data locations or delete shared model caches.
    remove_app() {
        target=$1
        [ -e "$target" ] || [ -L "$target" ] || return 0
        [ ! -L "$target" ] || die "Refusing symlink: $target"
        [ -f "$target" ] || die "Not an AppImage file: $target"
        recovery=$(mktemp -d "$(dirname "$target")/.voicestudio-uninstalled.XXXXXXXX")
        mv "$target" "$recovery/" || die "Could not remove $target; check permissions."
        command_path="$HOME/.local/bin/voicestudio"
        if [ -L "$command_path" ]; then
            command_target=$(readlink "$command_path")
            if [ "$command_target" = "$target" ]; then
                rm "$command_path"
            fi
        fi
        printf 'Uninstalled: %s\nRecoverable copy: %s\n' "$target" "$recovery"
    }
    printf 'Quit VoiceStudio before uninstalling.\n'
    if [ -n "${VOICESTUDIO_INSTALL_DIR:-}" ]; then
        case "$VOICESTUDIO_INSTALL_DIR" in /*) ;; *) die 'Install directory must be absolute';; esac
        remove_app "$VOICESTUDIO_INSTALL_DIR/VoiceStudio"
    else
        remove_app "$HOME/.local/bin/VoiceStudio"
    fi
    printf 'Uninstall complete. Settings, models and projects are preserved.\n'
    exit 0
fi
have curl || die 'Install curl, then retry.'
case "$(uname -m)" in
    arm64|aarch64) ARCH=arm64 ;;
    x86_64|amd64) ARCH=x64 ;;
    *) die 'Unsupported processor architecture.' ;;
esac
[ "$ARCH" != arm64 ] || die 'Linux arm64 Electron packages are not supported yet.'

WORK=$(mktemp -d "${TMPDIR:-/tmp}/voicestudio-install.XXXXXXXX")
STAGED=
DEST=
cleanup() {
    if [ -n "$STAGED" ] && [ -d "$STAGED" ]; then rm -rf "$STAGED"; fi
    rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
download() { curl --proto '=https' --proto-redir '=https' --connect-timeout 30 --max-time 1800 -fLsS --retry 3 "$1" -o "$2"; }

check_command_target() {
    KEEP_COMMAND=0
    command_path="$HOME/.local/bin/voicestudio"
    if [ -e "$command_path" ] || [ -L "$command_path" ]; then
        if [ -f "$command_path" ] && grep -q 'from voicestudio_cli.__main__ import main' "$command_path"; then
            # On a case-insensitive filesystem the app would overwrite this command.
            [ ! "$command_path" -ef "$1" ] ||
                die "$command_path is the voicestudio command installed with pip or uv, and this filesystem cannot keep it beside the app (names differ only by case). Set VOICESTUDIO_INSTALL_DIR to another directory. No app files were changed."
            KEEP_COMMAND=1
            return
        fi
        # Case-insensitive filesystem: the command already is this app (see install_command).
        [ ! "$command_path" -ef "$1" ] || return 0
        [ -L "$command_path" ] && [ "$(readlink "$command_path")" = "$1" ] ||
            die "Existing command $command_path belongs to another installation. Preserve/migrate it with the CLI installer before installing here. No app files were changed."
    fi
}

install_command() {
    [ "${KEEP_COMMAND:-0}" != 1 ] || return 0
    command_path="$HOME/.local/bin/voicestudio"
    mkdir -p "$HOME/.local/bin"
    # The installer owns only this symlink; the command implementation lives in the package.
    # On a case-insensitive filesystem (such as casefolded ext4)
    # ~/.local/bin/voicestudio IS ~/.local/bin/VoiceStudio: the AppImage, whose
    # entry point is this command. Linking there would replace the app with a
    # link to itself.
    [ "$command_path" -ef "$1" ] || ln -sf "$1" "$command_path"
    # Bash login shells read the first of .bash_profile, .bash_login and
    # .profile, and many .bash_profile files never source .bashrc. Configure
    # the existing Bash login files too; creating one would hide .profile.
    for profile in "$HOME/.profile" "$HOME/.bash_profile" "$HOME/.bash_login" "$HOME/.bashrc" "$HOME/.zshrc"; do
        case "$profile" in
            */.bash_profile|*/.bash_login) [ -f "$profile" ] || continue ;;
        esac
        if ! grep -q '^# VoiceStudio terminal command$' "$profile" 2>/dev/null; then
            cat >> "$profile" <<'COMMAND_PATH'

# VoiceStudio terminal command
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) export PATH="$HOME/.local/bin:$PATH" ;;
esac
COMMAND_PATH
        fi
    done
    mkdir -p "$HOME/.config/fish/conf.d"
    printf '%s\n' 'fish_add_path --path "$HOME/.local/bin"' > "$HOME/.config/fish/conf.d/voicestudio.fish"
    printf 'Installed command: %s\n' "$command_path"
}

install_app() {
    require_closed
    DEST_DIR=${VOICESTUDIO_INSTALL_DIR:-"$HOME/.local/bin"}
    mkdir -p "$DEST_DIR"
    DEST="$DEST_DIR/VoiceStudio"
    check_command_target "$DEST"
    STAGED=$(mktemp -d "$DEST_DIR/.voicestudio-install.XXXXXXXX")
    cp "$1" "$STAGED/VoiceStudio"
    chmod +x "$STAGED/VoiceStudio"
    mv -f "$STAGED/VoiceStudio" "$DEST"
    install_command "$DEST"
    printf 'Installed Electron: %s\n' "$DEST"
    printf 'Open VoiceStudio to configure its local backend and choose models. Existing data is preserved.\n'
}

if [ "$MODE" = main ]; then
    for tool in git node bun cargo uv; do have "$tool" || die "Main builds require $tool; see the source-build prerequisites in README."; done
    for tool in readelf zsyncmake; do have "$tool" || die "Linux main builds require $tool; install binutils and zsync (see docs/install/script.md)."; done
    node -e 'if (Number(process.versions.node.split(".")[0]) < 22) process.exit(1)' || die 'Node.js 22 or newer is required.'
    printf 'Building and installing Electron from main (this may take several minutes).\n'
    # Never pull into, reset, or build from an existing user checkout.
    git clone --depth 1 --branch main --single-branch https://github.com/debpalash/VoiceStudio.git "$WORK/source"
    (
        cd "$WORK/source"
        printf 'Source commit: '; git rev-parse HEAD
        bun install --frozen-lockfile
        # Packaging includes the backend and builds its Rust native helper.
        # Backend setup is performed by the installed app on first launch.
        cd electron
        bun run build
        bun run build:web
        node tests/packaging-contract.mjs
        # Invoke the builder directly: bun appends flags to the last command
        # in a chained package script, not necessarily to electron-builder.
        bun run electron-builder --config electron-builder.config.mjs --publish never --"$OS" --"$ARCH"
        node scripts/embed-appimage-update.mjs
        node tests/update-package-contract.mjs
    )
    VS_VERSION=$(node -p 'require(process.argv[1]).version' "$WORK/source/package.json")
    valid_version "$VS_VERSION" || die 'Invalid version in source checkout.'
    PACKAGE_DIR="$WORK/source/electron/release"
else
    RELEASES=https://github.com/debpalash/VoiceStudio/releases
    if [ -z "$VS_VERSION" ]; then
        # latest.json is the frozen Tauri feed. Resolve the release tag instead.
        URL=$(curl --proto '=https' --proto-redir '=https' --connect-timeout 30 --max-time 60 -fLsS --retry 3 -o /dev/null -w '%{url_effective}' "$RELEASES/latest")
        case "$URL" in "$RELEASES/tag/v"*) VS_VERSION=${URL##*/v} ;; *) die 'Could not resolve the latest release tag.' ;; esac
        valid_version "$VS_VERSION" || die 'Invalid latest release version.'
    fi
    PACKAGE_DIR="$WORK"
fi
# Releases up to v0.5.7-beta.3 named their packages VoiceStudio-Electron-*;
# keep pinned installs of those versions working.
case "$VS_VERSION" in
    0.[0-4].*|0.5.[0-6]|0.5.[0-6]-*|0.5.7-beta.[1-3]) ASSET_PREFIX=VoiceStudio-Electron ;;
    *) ASSET_PREFIX=VoiceStudio ;;
esac
ASSET="$ASSET_PREFIX-$VS_VERSION-linux-x64.AppImage"
PACKAGE="$PACKAGE_DIR/$ASSET"
if [ "$MODE" = binary ]; then
    BASE="$RELEASES/download/v$VS_VERSION"
    printf 'Downloading %s\n' "$ASSET"
    download "$BASE/$ASSET" "$PACKAGE" || die "No downloadable Electron package for v$VS_VERSION ($OS/$ARCH). Check the release; legacy Tauri versions are not installed."
    download "$BASE/SHA256SUMS.txt" "$WORK/SHA256SUMS.txt" || die 'Published checksums are unavailable; refusing to install.'
    EXPECTED=$(awk -v asset="$ASSET" '$2 == asset {print $1}' "$WORK/SHA256SUMS.txt")
    printf '%s\n' "$EXPECTED" | grep -Eq '^[a-fA-F0-9]{64}$' || die 'Missing, duplicate, or invalid checksum entry.'
    if have shasum; then ACTUAL=$(shasum -a 256 "$PACKAGE" | awk '{print $1}');
    elif have sha256sum; then ACTUAL=$(sha256sum "$PACKAGE" | awk '{print $1}');
    else die 'A SHA-256 tool (shasum or sha256sum) is required; refusing to install.'; fi
    [ "$(printf '%s' "$EXPECTED" | tr 'A-F' 'a-f')" = "$ACTUAL" ] || die 'Checksum mismatch; refusing to install.'
    printf 'Checksum verified.\n'
fi
[ -f "$PACKAGE" ] || die "Expected Electron package not found: $PACKAGE"
install_app "$PACKAGE"

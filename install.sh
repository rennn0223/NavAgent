#!/usr/bin/env bash
# NavAgent demo installer: one virtual environment under your home directory, two commands
# (navagent-chat, navagent-doctor). No sudo, no system packages, no model weights, no services,
# no usage data. Read it before running it; see README "安裝" and REPRODUCE.md.
#
#   ./install.sh [--dry-run] [--yes] [--prefix DIR] [--bin-dir DIR] [--ref TAG] [--source DIR|URL]
#                [--python PATH] [--with-ros] [--uninstall]
set -euo pipefail

REPO_URL="https://github.com/rennn0223/NavAgent"
NAVAGENT_REF="navagent-2.5.1"
MIN_PY_MINOR=10
NAV2_VERSION="1.3.14"
MARKER=".navagent-install-sh"

PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}/navagent"
BIN_DIR="$HOME/.local/bin"
REF="$NAVAGENT_REF"
SOURCE=""
PYTHON=""
DRY_RUN=0
ASSUME_YES=0
WITH_ROS=0
UNINSTALL=0
COMMANDS=(navagent-chat navagent-doctor)

say() { printf '%s\n' "$*"; }
die() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<EOF
NavAgent demo installer: one virtual environment under your home directory and two commands
(navagent-chat, navagent-doctor). No sudo, no system packages, no model weights, no services, no usage data.

Options:
  --dry-run        list what would be done and exit
  --yes            do not ask before installing
  --prefix DIR     install location (default: $PREFIX)
  --bin-dir DIR    where the two commands are linked (default: $BIN_DIR)
  --ref TAG        release tag to install (default: $NAVAGENT_REF)
  --source SRC     install from a local checkout or an archive URL instead of the tag
  --python PATH    Python 3.$MIN_PY_MINOR+ to build the environment with (default: python3)
  --with-ros       after installing, only CHECK for ROS 2 Jazzy and Nav2; installs nothing for ROS
  --uninstall      remove the environment and the two command links (conversation logs are kept)
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        --yes|-y) ASSUME_YES=1 ;;
        --prefix) [ $# -ge 2 ] || die "--prefix needs a directory"; PREFIX="$2"; shift ;;
        --bin-dir) [ $# -ge 2 ] || die "--bin-dir needs a directory"; BIN_DIR="$2"; shift ;;
        --ref) [ $# -ge 2 ] || die "--ref needs a tag"; REF="$2"; shift ;;
        --source) [ $# -ge 2 ] || die "--source needs a path or URL"; SOURCE="$2"; shift ;;
        --python) [ $# -ge 2 ] || die "--python needs a path"; PYTHON="$2"; shift ;;
        --with-ros) WITH_ROS=1 ;;
        --uninstall) UNINSTALL=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
done

case "$(uname -s)" in
    Linux) OS=Linux ;;
    Darwin) OS=macOS ;;
    *) die "unsupported system '$(uname -s)': only Linux and macOS are supported (macOS not yet verified)" ;;
esac
if [ "$(id -u)" -eq 0 ]; then
    die "do not run as root or with sudo: everything goes into your own home directory"
fi

VENV="$PREFIX/venv"

ros_check() {
    say ""
    say "ROS 2 / Nav2 check (nothing is installed):"
    local missing=0 pkg found prefix ver
    if [ "${ROS_DISTRO:-}" = "jazzy" ]; then
        say "  [ok]      ROS_DISTRO=jazzy"
    else
        say "  [missing] ROS 2 Jazzy environment (ROS_DISTRO='${ROS_DISTRO:-}'; source /opt/ros/jazzy/setup.bash)"
        missing=1
    fi
    if command -v ros2 >/dev/null 2>&1; then
        say "  [ok]      ros2 command"
    else
        say "  [missing] ros2 command"
        missing=1
    fi
    for pkg in nav2_bringup nav2_msgs nav2_amcl nav2_controller nav2_planner nav2_bt_navigator; do
        found=0
        IFS=: read -r -a prefixes <<< "${AMENT_PREFIX_PATH:-}"
        for prefix in "${prefixes[@]}"; do
            if [ -n "$prefix" ] && [ -d "$prefix/share/$pkg" ]; then
                found=1
                break
            fi
        done
        if [ "$found" -eq 1 ]; then
            ver="$(sed -n 's:.*<version>\(.*\)</version>.*:\1:p' "$prefix/share/$pkg/package.xml" 2>/dev/null | head -n 1)"
            if [ "$ver" = "$NAV2_VERSION" ]; then
                say "  [ok]      $pkg $ver"
            else
                say "  [differs] $pkg ${ver:-unknown} (the experiments used $NAV2_VERSION)"
                missing=1
            fi
        else
            say "  [missing] $pkg"
            missing=1
        fi
    done
    say "  Isaac Sim, the Office scene and the robot assets are never checked or installed here."
    if [ "$missing" -ne 0 ]; then
        say "  Missing or different items above: see REPRODUCE.md section 3 ($REPO_URL/blob/$REF/REPRODUCE.md)."
    fi
}

if [ "$UNINSTALL" -eq 1 ]; then
    say "NavAgent uninstall plan:"
    say "  remove environment   $VENV (only if it holds the marker $MARKER this script leaves)"
    for c in "${COMMANDS[@]}"; do
        say "  remove link          $BIN_DIR/$c (only if it points into $VENV)"
    done
    say "  keep                 conversation logs (${XDG_STATE_HOME:-$HOME/.local/state}/navagent; delete by hand if unwanted)"
    if [ "$DRY_RUN" -eq 1 ]; then
        say "(dry run: nothing removed)"
        exit 0
    fi
    if [ -d "$VENV" ] && [ ! -f "$VENV/$MARKER" ]; then
        say "left $VENV: it has no $MARKER file, so this script did not install it. Nothing was removed."
        say "If it really is a NavAgent environment you no longer need, delete it by hand."
        exit 1
    fi
    for c in "${COMMANDS[@]}"; do
        link="$BIN_DIR/$c"
        if [ -L "$link" ]; then
            case "$(readlink "$link")" in
                "$VENV"/*) rm -f "$link"; say "removed $link" ;;
                *) say "left $link (not ours)" ;;
            esac
        fi
    done
    if [ -d "$VENV" ]; then
        rm -rf "$VENV"
        say "removed $VENV"
    else
        say "nothing at $VENV"
    fi
    rmdir "$PREFIX" 2>/dev/null || true
    say "uninstalled."
    exit 0
fi

if [ -z "$PYTHON" ]; then
    PYTHON="$(command -v python3 || true)"
fi
[ -n "$PYTHON" ] || die "python3 not found: install Python 3.$MIN_PY_MINOR or newer first"
PY_OK="$("$PYTHON" -c "import sys; print(int(sys.version_info >= (3, $MIN_PY_MINOR)))" 2>/dev/null || echo 0)"
[ "$PY_OK" = "1" ] || die "$PYTHON is older than 3.$MIN_PY_MINOR"
"$PYTHON" -c "import venv, ensurepip" 2>/dev/null \
    || die "$PYTHON cannot create virtual environments (Debian/Ubuntu: the python3-venv package is missing; this script does not install system packages)"
PY_VER="$("$PYTHON" -c 'import platform; print(platform.python_version())')"

if [ -n "$SOURCE" ]; then
    PKG="$SOURCE"
else
    PKG="$REPO_URL/archive/refs/tags/$REF.tar.gz"
fi

say "NavAgent demo installer ($OS, Python $PY_VER at $PYTHON)"
say "Plan:"
say "  1. create virtual environment   $VENV"
say "  2. install the navagent package from"
say "                                  $PKG"
say "     (only the Python standard library is needed; pip fetches setuptools to build it)"
for c in "${COMMANDS[@]}"; do
    say "  3. link command                 $BIN_DIR/$c -> $VENV/bin/$c"
done
if [ "$WITH_ROS" -eq 1 ]; then
    say "  4. check (not install) ROS 2 Jazzy and Nav2"
fi
say "Not done: sudo, system packages, model weights, starting services, usage data."
say "Optional, set up separately: an OpenAI-compatible model endpoint (rule mode needs none); simulation: REPRODUCE.md."

if [ "$DRY_RUN" -eq 1 ]; then
    say "(dry run: nothing changed)"
    exit 0
fi
if [ -e "$VENV" ]; then
    die "$VENV already exists: run with --uninstall first"
fi
for c in "${COMMANDS[@]}"; do
    if [ -e "$BIN_DIR/$c" ] || [ -L "$BIN_DIR/$c" ]; then
        die "$BIN_DIR/$c already exists: remove it or use --bin-dir"
    fi
done
if [ "$ASSUME_YES" -eq 0 ] && [ -t 0 ]; then
    printf 'Continue? [y/N] '
    read -r answer
    case "$answer" in
        y|Y|yes) ;;
        *) say "nothing changed."; exit 0 ;;
    esac
fi

LINKED=()
cleanup() {
    local status=$?
    if [ "$status" -ne 0 ]; then
        for l in "${LINKED[@]+"${LINKED[@]}"}"; do
            rm -f "$l"
        done
        if [ -d "$VENV" ] && [ -f "$VENV/.navagent-installing" ]; then
            rm -rf "$VENV"
        fi
        rmdir "$PREFIX" 2>/dev/null || true
        printf 'install.sh: failed; nothing was left behind.\n' >&2
    fi
}
trap cleanup EXIT

mkdir -p "$PREFIX"
say "creating the environment..."
mkdir "$VENV"
touch "$VENV/.navagent-installing"
"$PYTHON" -m venv "$VENV"
say "installing the package..."
PIP_NO_CACHE_DIR=1 "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check --no-input --no-cache-dir "$PKG"
for c in "${COMMANDS[@]}"; do
    [ -x "$VENV/bin/$c" ] || die "the package did not provide $c"
done
mkdir -p "$BIN_DIR"
for c in "${COMMANDS[@]}"; do
    ln -s "$VENV/bin/$c" "$BIN_DIR/$c"
    LINKED+=("$BIN_DIR/$c")
done
printf 'installed by NavAgent install.sh (%s); --uninstall removes this environment only while this file exists\n' \
    "${SOURCE:-$REF}" > "$VENV/$MARKER"
rm -f "$VENV/.navagent-installing"
say "installed: $(printf '%s ' "${COMMANDS[@]}")in $BIN_DIR"
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) say "note: $BIN_DIR is not on your PATH; add it, or run $VENV/bin/navagent-chat directly" ;;
esac
say "try it first (no model needed, rule mode):"
say "    navagent-chat --backend mock --model rules"
say "then connect a language model (any OpenAI-compatible endpoint; navagent-doctor checks it):"
say "    navagent-chat --backend mock --endpoint <URL> --model <name>"
if [ "$WITH_ROS" -eq 1 ]; then
    ros_check
fi

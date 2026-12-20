#!/usr/bin/env bash
# NavAgent demo installer: one virtual environment under your home directory, two commands
# (navagent-chat, navagent-doctor). No sudo, no system packages, no model weights, no services,
# no usage data. Read it before running it; see README "安裝" and REPRODUCE.md.
#
#   ./install.sh [--dry-run] [--yes] [--prefix DIR] [--bin-dir DIR] [--ref TAG] [--source DIR|URL]
#                [--python PATH] [--no-uv] [--with-ros] [--uninstall]
#
# Which Python builds the environment (first match wins; the plan's first line names the source):
#   1. --python PATH, which must be Python 3.10 or newer (otherwise the script stops);
#   2. the first of python3, python3.13, python3.12, python3.11, python3.10 on PATH that is 3.10+;
#   3. if uv is on PATH: uv python find --no-python-downloads ">=3.10";
#   4. if uv is on PATH: a standalone Python 3.12 downloaded by uv into uv's own folder, listed as
#      step 0 of the plan and run only after you confirm (never in --dry-run). No sudo; the system
#      Python is not touched; --uninstall does not remove it (uv python uninstall 3.12 does).
#   --no-uv turns off 3 and 4. With none of them the script stops and says what to do; it never
#   installs uv or Python itself.
set -euo pipefail

REPO_URL="https://github.com/rennn0223/NavAgent"
NAVAGENT_REF="navagent-2.5.3"
MIN_PY_MINOR=10
NAV2_VERSION="1.3.14"
MARKER=".navagent-install-sh"
UV_PY_VERSION="3.12"

PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}/navagent"
BIN_DIR="$HOME/.local/bin"
REF="$NAVAGENT_REF"
SOURCE=""
PYTHON=""
NO_UV=0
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
  --python PATH    Python 3.$MIN_PY_MINOR+ to build the environment with (default: the first of
                   python3, python3.13 ... python3.10 on PATH that is new enough; then uv, see below)
  --no-uv          never use uv: neither to find a Python nor to download one
  --with-ros       after installing, only CHECK for ROS 2 Jazzy and Nav2; installs nothing for ROS
  --uninstall      remove the environment and the two command links (conversation logs are kept)

If no Python 3.$MIN_PY_MINOR+ is found and uv is on PATH, the script asks uv for one
(uv python find); if uv has none either, the plan gets a step 0 that downloads a standalone
Python $UV_PY_VERSION with uv into uv's own folder (no sudo, system Python untouched), run only after
you confirm. --uninstall does not remove that Python; uv python uninstall $UV_PY_VERSION does.
This script never installs uv or Python itself.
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
        --no-uv) NO_UV=1 ;;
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
    if [ -f "$VENV/$MARKER" ]; then
        marker_text="$(<"$VENV/$MARKER")"
        case "$marker_text" in
            *"downloaded by uv"*)
                say "  keep                 the Python $UV_PY_VERSION that uv downloaded for it (remove it with: uv python uninstall $UV_PY_VERSION)" ;;
        esac
    fi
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

py_probe() {
    "$1" -c "import sys, platform; print(platform.python_version(), int(sys.version_info >= (3, $MIN_PY_MINOR)))" 2>/dev/null || true
}

py_new_enough() {
    case "$(py_probe "$1")" in
        *" 1") return 0 ;;
        *) return 1 ;;
    esac
}

no_python_help() {
    local py3 probe
    {
        say "install.sh: no Python 3.$MIN_PY_MINOR or newer was found."
        py3="$(command -v python3 || true)"
        if [ -z "$py3" ]; then
            say "  There is no python3 on PATH."
        else
            probe="$(py_probe "$py3")"
            if [ -z "$probe" ]; then
                say "  python3 is $py3, and it did not run as Python."
            else
                say "  python3 is $py3 (Python ${probe% *}), which is older than 3.$MIN_PY_MINOR."
            fi
        fi
        say "  Also tried on PATH: python3.13 python3.12 python3.11 python3.10 (missing or older than 3.$MIN_PY_MINOR)."
        if [ "$NO_UV" -eq 1 ]; then
            say "  uv: not used (--no-uv)."
        else
            say "  uv: not on PATH."
        fi
        say "Two ways forward:"
        if [ "$NO_UV" -eq 1 ]; then
            say "  a. install uv, then run this script again without --no-uv; uv finds or downloads a Python $UV_PY_VERSION"
        else
            say "  a. install uv, then run this script again; uv finds or downloads a Python $UV_PY_VERSION"
        fi
        say "     (no sudo; it goes into uv's own folder and does not touch the system Python):"
        if [ "$OS" = "macOS" ]; then
            say "       brew install uv"
            say "     or the official installer:"
            say "       curl -LsSf https://astral.sh/uv/install.sh | sh"
        else
            say "       curl -LsSf https://astral.sh/uv/install.sh | sh"
        fi
        say "  b. install Python 3.$MIN_PY_MINOR or newer yourself and name it:"
        say "       bash install.sh --python /path/to/python3.12"
        say "This script does not install uv or Python for you."
    } >&2
}

PY_SOURCE=""
UV=""
UV_DOWNLOAD=0
if [ -n "$PYTHON" ]; then
    given="$PYTHON"
    case "$given" in
        */*) ;;
        *) PYTHON="$(command -v "$given" || true)" ;;
    esac
    if [ -z "$PYTHON" ] || [ ! -f "$PYTHON" ] || [ ! -x "$PYTHON" ]; then
        die "--python $given: not an executable file"
    fi
    probe="$(py_probe "$PYTHON")"
    case "$probe" in
        *" 1") ;;
        "") die "--python $given: it did not run as Python" ;;
        *) die "--python $given is Python ${probe% *}, older than 3.$MIN_PY_MINOR" ;;
    esac
    PY_SOURCE="given with --python"
else
    for name in python3 python3.13 python3.12 python3.11 python3.10; do
        cand="$(command -v "$name" || true)"
        if [ -n "$cand" ] && py_new_enough "$cand"; then
            PYTHON="$cand"
            PY_SOURCE="found on PATH as $name"
            break
        fi
    done
fi
if [ -z "$PYTHON" ] && [ "$NO_UV" -eq 0 ]; then
    UV="$(command -v uv || true)"
    if [ -n "$UV" ]; then
        cand="$("$UV" --no-cache python find --no-python-downloads ">=3.$MIN_PY_MINOR" 2>/dev/null || true)"
        if [ -n "$cand" ] && py_new_enough "$cand"; then
            PYTHON="$cand"
            PY_SOURCE="found by uv ($UV python find)"
        else
            UV_DOWNLOAD=1
            PY_SOURCE="to be downloaded by uv ($UV), step 0"
        fi
    fi
fi
if [ -z "$PYTHON" ] && [ "$UV_DOWNLOAD" -eq 0 ]; then
    no_python_help
    exit 1
fi
if [ -n "$PYTHON" ]; then
    "$PYTHON" -c "import venv, ensurepip" 2>/dev/null \
        || die "$PYTHON cannot create virtual environments (Debian/Ubuntu: the python3-venv package is missing; this script does not install system packages)"
    PY_VER="$("$PYTHON" -c 'import platform; print(platform.python_version())')"
fi

if [ -n "$SOURCE" ]; then
    PKG="$SOURCE"
else
    PKG="$REPO_URL/archive/refs/tags/$REF.tar.gz"
fi

say "NavAgent demo installer ($OS)"
say "Plan:"
if [ "$UV_DOWNLOAD" -eq 1 ]; then
    say "  Python source: $PY_SOURCE"
    UV_DIR="$("$UV" --no-cache python dir 2>/dev/null || true)"
    say "  0. download Python $UV_PY_VERSION with uv:  $UV --no-cache python install --no-bin $UV_PY_VERSION"
    say "     a standalone Python kept in uv's own folder${UV_DIR:+ ($UV_DIR)}; no sudo; the system Python is not touched"
    say "     install.sh --uninstall does not remove it; remove it with: uv python uninstall $UV_PY_VERSION"
else
    say "  Python source: $PY_SOURCE; Python $PY_VER at $PYTHON"
fi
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

if [ "$UV_DOWNLOAD" -eq 1 ]; then
    say "downloading Python $UV_PY_VERSION with uv..."
    "$UV" --no-cache python install --no-bin "$UV_PY_VERSION" \
        || die "uv python install --no-bin $UV_PY_VERSION failed (an old uv may not know --no-bin: update uv and run again); nothing else was changed"
    PYTHON="$("$UV" --no-cache python find --no-python-downloads "$UV_PY_VERSION" 2>/dev/null || true)"
    UV_LEFT="the Python $UV_PY_VERSION uv downloaded stays; remove it with: uv python uninstall $UV_PY_VERSION"
    [ -n "$PYTHON" ] || die "uv python find $UV_PY_VERSION found nothing after the download; $UV_LEFT"
    py_new_enough "$PYTHON" || die "$PYTHON from uv is not Python 3.$MIN_PY_MINOR+; $UV_LEFT"
    "$PYTHON" -c "import venv, ensurepip" 2>/dev/null || die "$PYTHON from uv cannot create virtual environments; $UV_LEFT"
    PY_VER="$("$PYTHON" -c 'import platform; print(platform.python_version())')"
    PY_SOURCE="downloaded by uv ($UV python install --no-bin $UV_PY_VERSION)"
    say "using Python $PY_VER at $PYTHON"
fi

path_hint() {
    local rc line
    case "${SHELL##*/}" in
        zsh) rc=".zshrc" ;;
        bash)
            if [ "$OS" = "macOS" ]; then rc=".bash_profile"; else rc=".bashrc"; fi ;;
        *) rc="" ;;
    esac
    local shown_dir="$BIN_DIR"
    case "$BIN_DIR" in
        "$HOME"/*) shown_dir="\$HOME/${BIN_DIR#"$HOME"/}" ;;
    esac
    line="export PATH=\"$shown_dir:\$PATH\""
    say "note: $BIN_DIR is not on your PATH, so the two commands are not found yet."
    say "  for this terminal, now:"
    say "    $line"
    if [ -n "$rc" ]; then
        say "  for new terminals too (adds one line to ~/$rc):"
        say "    echo '$line' >> ~/$rc"
    else
        say "  for new terminals too: add this line to your shell's startup file:"
        say "    $line"
    fi
    say "  This script does not change your shell settings; after --uninstall remove that line by hand."
    say "  Or run the commands with their full path: $VENV/bin/navagent-chat"
}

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
        if [ "$UV_DOWNLOAD" -eq 1 ]; then
            printf 'install.sh: failed; nothing was left behind except the Python %s uv downloaded (remove it with: uv python uninstall %s).\n' "$UV_PY_VERSION" "$UV_PY_VERSION" >&2
        else
            printf 'install.sh: failed; nothing was left behind.\n' >&2
        fi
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
{
    printf 'installed by NavAgent install.sh (%s); --uninstall removes this environment only while this file exists\n' "${SOURCE:-$REF}"
    printf 'python: %s (%s)\n' "$PYTHON" "$PY_SOURCE"
    if [ "$UV_DOWNLOAD" -eq 1 ]; then
        printf 'that Python was downloaded by uv; remove it with: uv python uninstall %s\n' "$UV_PY_VERSION"
    fi
} > "$VENV/$MARKER"
rm -f "$VENV/.navagent-installing"
say "installed: $(printf '%s ' "${COMMANDS[@]}")in $BIN_DIR"
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) path_hint ;;
esac
say "try it first (no model needed, rule mode):"
say "    navagent-chat --backend mock --model rules"
say "then connect a language model (any OpenAI-compatible endpoint; navagent-doctor checks it):"
say "    navagent-chat --backend mock --endpoint <URL> --model <name>"
if [ "$WITH_ROS" -eq 1 ]; then
    ros_check
fi

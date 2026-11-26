#!/bin/bash
# install.sh - installs (or updates) ClipAsk on this Mac and starts it.
#
# First time on a Mac, paste this into Terminal:
#
#     curl -sL dhrruwa.github.io/clipask | sh
#
# (That short address is a GitHub Pages site that runs this file; see
# docs/index.html. The long form also works:
#     curl -fsSL https://raw.githubusercontent.com/dhrruwa/clipask/main/install.sh | bash )
#
# For a fully offline setup (no API key: the AI runs on this Mac), use:
#
#     curl -sL dhrruwa.github.io/clipask/offline | sh
#
# That also installs the free Ollama app and its AI model (about 5 GB), and
# switches ClipAsk to offline mode. (It runs this file with CLIPASK_OFFLINE=1.)
#
# After that, open a new Terminal window and just type:  clipask
#
# What it does, step by step:
#   1. Checks this is a Mac with Apple's Command Line Tools (they include
#      Python 3 and git).
#   2. Downloads ClipAsk from GitHub into ~/.clipask, or updates it if it's
#      already there. (No internet? It keeps using the version it has.)
#   3. Creates ClipAsk's private Python environment and installs its
#      libraries. This only happens the first time or when they change.
#   Offline setup only: installs Ollama, downloads its AI model and
#      switches ClipAsk to offline mode.
#   4. Adds the short `clipask` command to your shell (once).
#   5. Asks for your API key if this Mac doesn't have one saved yet, and
#      saves it in the Keychain.
#   6. Starts ClipAsk in the background, so it keeps running after you
#      close Terminal. A copy that's already running is stopped first.
#
# Settings: CLIPASK_OFFLINE=1 (offline setup, see above), CLIPASK_MODEL
# (which offline model). For testing: CLIPASK_DIR (install folder),
# CLIPASK_REPO (where to download from), CLIPASK_NO_START=1 (set up but don't
# start).

set -euo pipefail

REPO_URL="${CLIPASK_REPO:-https://github.com/dhrruwa/clipask.git}"
INSTALL_DIR="${CLIPASK_DIR:-$HOME/.clipask}"
OFFLINE_MODEL="${CLIPASK_MODEL:-qwen2.5-coder:7b}"

say() { printf '\033[1m==> %s\033[0m\n' "$1"; }
fail() { printf '\033[31mClipAsk: %s\033[0m\n' "$1" >&2; exit 1; }

# 1. A Mac with the Command Line Tools.
[ "$(uname)" = "Darwin" ] || fail "ClipAsk only runs on macOS."
if ! xcode-select -p >/dev/null 2>&1; then
    xcode-select --install >/dev/null 2>&1 || true
    fail "Apple's Command Line Tools are needed. Click Install in the window that just opened, wait for it to finish, then run this command again."
fi

# 2. Download or update ClipAsk.
if [ -d "$INSTALL_DIR/.git" ]; then
    say "Updating ClipAsk in $INSTALL_DIR"
    git -C "$INSTALL_DIR" pull --ff-only --quiet \
        || echo "    Couldn't update (offline?). Using the version already installed."
else
    say "Downloading ClipAsk to $INSTALL_DIR"
    git clone --quiet "$REPO_URL" "$INSTALL_DIR"
fi
cd "$INSTALL_DIR"

# 3. Python environment and libraries.
#
# We always use Apple's Python from the Command Line Tools (/usr/bin/python3),
# not whichever `python3` comes first on this Mac. Other Pythons (Homebrew,
# pyenv, python.org) differ from Mac to Mac, and some can't build ClipAsk's
# environment; Apple's is the same everywhere and is what ClipAsk is tested on.
PYTHON=/usr/bin/python3

# An earlier failed attempt can leave a half-made environment without a
# working pip. If so, delete it and start again.
if [ -d .venv ] && ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    say "Removing an unfinished Python environment from an earlier attempt"
    rm -rf .venv
fi
if [ ! -d .venv ]; then
    say "Creating ClipAsk's Python environment"
    "$PYTHON" -m venv .venv || fail "Couldn't create a Python environment with $PYTHON."
fi
# A copy of requirements.txt is kept in .venv after installing, so we only
# run pip again when the list of libraries has changed.
if ! cmp -s requirements.txt .venv/installed-requirements.txt; then
    say "Installing libraries (the first time takes a minute or two)"
    .venv/bin/python -m pip install --quiet --upgrade pip
    .venv/bin/python -m pip install --quiet -r requirements.txt
    cp requirements.txt .venv/installed-requirements.txt
fi

# Offline setup: Ollama, its AI model, and ClipAsk's offline mode.
if [ "${CLIPASK_OFFLINE:-}" = "1" ]; then
    # Ollama's own `ollama` command, from the app if it isn't on the PATH.
    find_ollama() {
        command -v ollama 2>/dev/null && return
        for app in /Applications/Ollama.app "$HOME/Applications/Ollama.app"; do
            [ -x "$app/Contents/Resources/ollama" ] && echo "$app/Contents/Resources/ollama" && return
        done
        return 0
    }

    # The model needs about 5 GB of disk space, and works best with 16 GB of memory.
    free_gb=$(df -g "$HOME" | awk 'NR==2 {print $4}')
    [ "${free_gb:-0}" -ge 6 ] || fail "The offline AI needs about 6 GB of free disk space; this Mac has ${free_gb} GB."
    memory_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
    [ "$memory_gb" -ge 8 ] || echo "    Note: this Mac has ${memory_gb} GB of memory; the offline AI may be slow."

    OLLAMA=$(find_ollama)
    if [ -z "$OLLAMA" ]; then
        say "Installing Ollama (the free app that runs AI on this Mac)"
        download=$(mktemp -d)
        curl -fsSL -o "$download/Ollama.zip" https://ollama.com/download/Ollama-darwin.zip \
            || fail "Couldn't download Ollama. Check your internet connection and try again."
        ditto -x -k "$download/Ollama.zip" "$download"
        # Only install it if it's really Ollama's app, checked and approved by Apple.
        codesign --verify --deep --strict "$download/Ollama.app" && spctl --assess --type execute "$download/Ollama.app" \
            || fail "The downloaded Ollama app failed Apple's security check, so it wasn't installed."
        apps_folder=/Applications
        [ -w "$apps_folder" ] || { apps_folder="$HOME/Applications"; mkdir -p "$apps_folder"; }
        ditto "$download/Ollama.app" "$apps_folder/Ollama.app"
        rm -rf "$download"
        OLLAMA=$(find_ollama)
    fi

    # Ollama answers on this Mac at localhost:11434 once its app is open.
    if ! curl -s -m 2 http://localhost:11434/api/version >/dev/null; then
        say "Starting Ollama"
        open -a Ollama 2>/dev/null || ("$OLLAMA" serve >/dev/null 2>&1 &)
        for _ in $(seq 1 60); do
            curl -s -m 2 http://localhost:11434/api/version >/dev/null && break
            sleep 1
        done
        curl -s -m 2 http://localhost:11434/api/version >/dev/null || fail "Ollama didn't start. Open the Ollama app, then run this command again."
    fi

    if "$OLLAMA" list | awk 'NR>1 {print $1}' | grep -qx "$OFFLINE_MODEL"; then
        echo "    The offline AI model ($OFFLINE_MODEL) is already downloaded."
    else
        say "Downloading the offline AI model $OFFLINE_MODEL (about 5 GB, this takes a while)"
        "$OLLAMA" pull "$OFFLINE_MODEL" || fail "Couldn't download the AI model. Run this command again to continue where it stopped."
    fi
    .venv/bin/python app.py --use-offline "$OFFLINE_MODEL" 2>/dev/null
fi

# 4. The `clipask` command: an alias in your shell's settings file.
case "$(basename "${SHELL:-zsh}")" in
    bash) SHELL_FILE="$HOME/.bash_profile" ;;
    *) SHELL_FILE="$HOME/.zshrc" ;;
esac
if ! grep -q "alias clipask=" "$SHELL_FILE" 2>/dev/null; then
    say "Adding the 'clipask' command to $SHELL_FILE"
    {
        echo ""
        echo "# ClipAsk: type 'clipask' to update and start it"
        echo "alias clipask='bash \"$INSTALL_DIR/install.sh\"'"
    } >> "$SHELL_FILE"
fi

# 5. API key: asked for once per Mac, if none is saved in its Keychain yet.
# With `curl ... | sh`, the script itself arrives on standard input, so the
# question is asked on the Terminal directly (/dev/tty). Without a Terminal
# (e.g. in automated tests) this step is skipped.
if ( : < /dev/tty ) 2>/dev/null; then
    .venv/bin/python app.py --ask-api-key < /dev/tty 2>/dev/null || true
fi

# 6. Start it.
if [ "${CLIPASK_NO_START:-}" = "1" ]; then
    say "Set up finished (not starting, because CLIPASK_NO_START=1)"
    exit 0
fi
say "Starting ClipAsk"
.venv/bin/python app.py --background

cat <<'EOF'

ClipAsk is in the menu bar (top right of the screen).

First time on this Mac:
  1. System Settings → Privacy & Security → Input Monitoring: turn on Terminal.
  2. Same under Accessibility: turn on Terminal.
  3. Open a new Terminal window and type:  clipask   (restarts it with the permissions)
  4. If you skipped the API key: menu bar → ClipAsk → API Keys → "Google Gemini…".
     (Offline mode needs no key; switch AI any time with ClipAsk → Provider.)

From now on, type  clipask  in any new Terminal window to update and restart it.
EOF

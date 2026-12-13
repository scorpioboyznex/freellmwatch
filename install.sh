#!/bin/sh
# freellmwatch installer — https://github.com/bangdodonbotak-art/freellmwatch
#
# Installs the `freellmwatch` command (single-file Python, stdlib only)
# into ~/.local/bin. No sudo, no dependencies, idempotent: re-running
# simply updates to the latest version.
#
#   curl -fsSL https://raw.githubusercontent.com/bangdodonbotak-art/freellmwatch/main/install.sh | sh
#
# Override the install location with FREELLMWATCH_INSTALL_DIR=/some/dir.

set -eu

REPO_RAW="https://raw.githubusercontent.com/bangdodonbotak-art/freellmwatch/main"
INSTALL_DIR="${FREELLMWATCH_INSTALL_DIR:-$HOME/.local/bin}"
TARGET="$INSTALL_DIR/freellmwatch"

if ! command -v python3 >/dev/null 2>&1; then
    echo "error: python3 not found. Install Python 3 first (https://www.python.org/downloads/)." >&2
    exit 1
fi

mkdir -p "$INSTALL_DIR"

# Local mode: running from inside a clone.
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd || echo "")
LOCAL_SRC=""
if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/freellmwatch.py" ]; then
    LOCAL_SRC="$SCRIPT_DIR/freellmwatch.py"
elif [ -f "./freellmwatch.py" ]; then
    LOCAL_SRC="./freellmwatch.py"
fi

TMP_FILE=$(mktemp "${TMPDIR:-/tmp}/freellmwatch.XXXXXX")
trap 'rm -f "$TMP_FILE"' EXIT INT TERM

if [ -n "$LOCAL_SRC" ]; then
    echo "Installing freellmwatch from local file: $LOCAL_SRC"
    cp "$LOCAL_SRC" "$TMP_FILE"
else
    echo "Downloading freellmwatch from $REPO_RAW/freellmwatch.py ..."
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$REPO_RAW/freellmwatch.py" -o "$TMP_FILE"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$TMP_FILE" "$REPO_RAW/freellmwatch.py"
    else
        echo "error: need curl or wget to download freellmwatch." >&2
        exit 1
    fi
fi

# Sanity check: refuse to install something that isn't freellmwatch.
if ! grep -q "freellmwatch" "$TMP_FILE" || ! head -1 "$TMP_FILE" | grep -q "python3"; then
    echo "error: downloaded file does not look like freellmwatch.py — aborting." >&2
    exit 1
fi

mv "$TMP_FILE" "$TARGET"
trap - EXIT INT TERM
chmod +x "$TARGET"

VERSION=$("$TARGET" --version 2>/dev/null || echo "freellmwatch (version check failed)")
echo "✓ Installed: $TARGET"
echo "  $VERSION"

case ":$PATH:" in
    *":$INSTALL_DIR:"*)
        echo ""
        echo "Try it:"
        echo "  freellmwatch demo      # see it with sample data"
        echo "  freellmwatch status    # BlockRun + Kilo work with zero signup"
        echo "  freellmwatch init      # guided setup to your first key"
        ;;
    *)
        echo ""
        echo "⚠ $INSTALL_DIR is not in your PATH yet. Add it:"
        echo ""
        echo "  echo 'export PATH=\"$INSTALL_DIR:\$PATH\"' >> ~/.bashrc   # bash"
        echo "  echo 'export PATH=\"$INSTALL_DIR:\$PATH\"' >> ~/.zshrc    # zsh"
        echo ""
        echo "Then restart your terminal (or run: export PATH=\"$INSTALL_DIR:\$PATH\")"
        echo "and try:  freellmwatch demo"
        ;;
esac

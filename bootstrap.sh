#!/bin/sh
# Install super-jenius on a fresh Mac or Linux.
# From the internet:
#   curl -fsSL https://raw.githubusercontent.com/lmfor/super-jenius/main/bootstrap.sh | sh
# From a folder you already have (a clone or the zip):
#   ./bootstrap.sh

set -eu

echo "super-jenius bootstrap"

if ! command -v curl >/dev/null 2>&1; then
  echo "curl is not installed. Install curl, then run this again." >&2
  exit 1
fi

# uv's installer drops a file that puts ~/.local/bin on PATH for this shell.
if [ -f "$HOME/.local/bin/env" ]; then
  # shellcheck disable=SC1090
  . "$HOME/.local/bin/env"
fi
export PATH="$HOME/.local/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv (the Python installer super-jenius uses)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  if [ -f "$HOME/.local/bin/env" ]; then
    # shellcheck disable=SC1090
    . "$HOME/.local/bin/env"
  fi
  export PATH="$HOME/.local/bin:$PATH"
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv installed, but it is not on PATH yet." >&2
  echo "Open a new terminal, or run:  export PATH=\"\$HOME/.local/bin:\$PATH\"" >&2
  exit 1
fi

SOURCE=""
if [ -n "${SUPER_JENIUS_SOURCE:-}" ] && [ -f "${SUPER_JENIUS_SOURCE}/pyproject.toml" ]; then
  SOURCE=$SUPER_JENIUS_SOURCE
elif [ -n "$0" ] && [ -f "$0" ]; then
  DIR=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
  if [ -f "$DIR/pyproject.toml" ]; then
    SOURCE=$DIR
  fi
fi

echo "Using uv $(uv --version)"
if [ -n "$SOURCE" ]; then
  echo "Installing from $SOURCE"
  uv tool install --force "$SOURCE"
else
  echo "Installing from https://github.com/lmfor/super-jenius"
  uv tool install --force "git+https://github.com/lmfor/super-jenius.git"
fi

echo
echo "Installed."
echo "If 'sleuth' is not found, run this in the same terminal:"
echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
echo
echo "Then:"
echo "  sleuth doctor"
echo "  sleuth demo"
echo "  foreman doctor"
echo "  foreman demo"
echo "  sleuth enrich --demo-csv"

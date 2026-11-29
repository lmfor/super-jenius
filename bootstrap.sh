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

# One visible keys file. Never overwrite it: a re-run must keep keys already typed.
if ! sleuth keys --no-edit; then
  echo "Could not create $HOME/super-jenius-keys.env. Run: sleuth keys" >&2
  exit 1
fi
if ! sleuth search --no-edit; then
  echo "Could not create $HOME/super-jenius-search.yaml. Run: sleuth search" >&2
  exit 1
fi

PATH_LINE='export PATH="$HOME/.local/bin:$PATH"'
rc_file=""
case "${SHELL:-}" in
  */zsh) rc_file="$HOME/.zshrc" ;;
  */bash) rc_file="$HOME/.bashrc" ;;
esac

rc_status="unknown"
if [ -n "$rc_file" ]; then
  if [ -f "$rc_file" ] && grep -q '\.local/bin' "$rc_file"; then
    rc_status="already"
  else
    touch "$rc_file"
    printf '\n# super-jenius: uv installs sleuth and foreman here\n%s\n' "$PATH_LINE" >> "$rc_file"
    rc_status="added"
  fi
fi

echo
echo "============================================================"
echo "Installed. sleuth and foreman are in ~/.local/bin."
echo
echo "Paste this once in THIS terminal if the commands are not found:"
echo
echo "    export PATH=\"\$HOME/.local/bin:\$PATH\""
echo
if [ "$rc_status" = "added" ]; then
  echo "That line was also added to $rc_file, so a new terminal can find them."
elif [ "$rc_status" = "already" ]; then
  echo "$rc_file already puts ~/.local/bin on PATH."
else
  echo "Add that line to your shell startup file (~/.zshrc on a Mac) so a new terminal can find them."
fi
echo "============================================================"
echo
echo "Keys file (blank until you fill it in):"
echo "  $HOME/super-jenius-keys.env"
echo "Requirements file (edit the numbers, not the code):"
echo "  $HOME/super-jenius-search.yaml"
echo
echo "Open a new terminal window, then:"
echo "  sleuth demo"
echo "  foreman demo"
echo "  sleuth keys"
echo "  sleuth search"

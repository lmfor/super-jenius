#!/bin/sh
# Same installer as bootstrap.sh. Kept so `./setup.sh` works if you already have the folder.
set -eu
DIR=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
exec "$DIR/bootstrap.sh"

#!/bin/sh
set -eu

OUTPUT_DIR="${OUTPUT_DIR:-/app/outputs}"
APP_USER="${APP_USER:-appuser}"
APP_GROUP="${APP_GROUP:-appuser}"

mkdir -p "$OUTPUT_DIR"

if [ "$(id -u)" = "0" ]; then
  chown -R "$APP_USER:$APP_GROUP" "$OUTPUT_DIR"
  exec gosu "$APP_USER" "$@"
fi

exec "$@"

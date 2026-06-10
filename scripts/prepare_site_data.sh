#!/usr/bin/env bash
# Run this after analysis scripts to copy data into the site folder.
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$SCRIPT_DIR/.."

mkdir -p "$ROOT/site/data"
cp -r "$ROOT/data/processed/." "$ROOT/site/data/"
echo "Copied data/processed/ → site/data/"
ls "$ROOT/site/data/"

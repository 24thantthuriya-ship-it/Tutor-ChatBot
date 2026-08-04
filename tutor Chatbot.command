#!/bin/bash
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is required. Install Python 3, then run this file again."
  read -r -p "Press Enter to close..."
  exit 1
fi

PYTHONDONTWRITEBYTECODE=1 python3 -B server.py

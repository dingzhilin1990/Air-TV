#!/bin/bash
# Air-TV 便捷启动（macOS / Linux / Git Bash）
# 用法: ./scripts/airtv.sh scan --profile profiles/letv-f55.json
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR" || exit 1
exec python -m airtv "$@"

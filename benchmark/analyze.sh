#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 summary.py
python3 pairs_summary.py
python3 large_summary.py

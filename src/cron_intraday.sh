#!/bin/bash
cd "$(dirname "$0")" || exit 1
exec 9>/tmp/gielda_intraday.lock; flock -n 9 || exit 0
python3 intraday.py

#!/bin/sh
set -eu

python3 -m pip install -r requirements.txt
exec python3 main.py

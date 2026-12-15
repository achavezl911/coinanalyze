#!/bin/sh
exec python3 -I "$(dirname "$(readlink -f "$0")")/K130-duenos.py" "$@"

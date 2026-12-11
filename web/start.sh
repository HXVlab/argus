#!/bin/bash
# Nasluch na adresie z ARGUS_HOST (domyslnie 127.0.0.1). Nie ustawiaj 0.0.0.0: narzedzie nie ma logowania.
cd "$(dirname "$0")" || exit 1
exec python3 -m uvicorn app:app --host "${ARGUS_HOST:-127.0.0.1}" --port "${ARGUS_PORT:-8793}"

#!/bin/bash
# Co 30 min w godzinach sesji: nowe komunikaty ESPI/EBI.
cd "$(dirname "$0")" || exit 1
exec 9>/tmp/gielda_komunikaty.lock; flock -n 9 || exit 0
python3 gpw_espi.py list 60 && python3 gpw_espi.py nc 60 && python3 gpw_espi.py detail 60 && python3 klasyfikuj.py > /dev/null && python3 wyciag.py

#!/bin/bash
# Codzienna aktualizacja po sesji GPW (pn-pt): wolumen+transakcje, notowania z archiwum, komunikaty, odczyty kursow.
cd "$(dirname "$0")" || exit 1
exec 9>/tmp/gielda_po_sesji.lock; flock -n 9 || { echo "$(date) poprzedni przebieg trwa"; exit 0; }
echo "=== $(date) po sesji"
python3 sesja_xls.py
python3 notowania.py 5
python3 indeksy.py 6
python3 gpw_espi.py list 200
python3 gpw_espi.py detail 200
echo "=== koniec $(date)"
cd $(dirname $0)/../web && /usr/bin/python3 ai_portfele.py >> ../dane/ai_portfele.log 2>&1
cd "$(dirname "$0")" && /usr/bin/python3 klasyfikuj.py >> ../dane/klasyfikuj.log 2>&1
cd "$(dirname "$0")" && /usr/bin/python3 nc.py dzien >> ../dane/nc.log 2>&1
cd "$(dirname "$0")" && /usr/bin/python3 spolka_dnia.py >> ../dane/spolka_dnia.log 2>&1
cd "$(dirname "$0")" && /usr/bin/python3 makro.py >> ../dane/makro.log 2>&1
cd "$(dirname "$0")" && /usr/bin/python3 makro2.py >> ../dane/makro.log 2>&1
cd "$(dirname "$0")" && /usr/bin/python3 wyciag.py >> ../dane/wyciag_run.log 2>&1
cd "$(dirname "$0")" && /usr/bin/python3 podsumowanie.py >> ../dane/podsumowanie.log 2>&1
# Badanie zdarzen ESPI/EBI raz na ~30 dni (krok 8 planu 9.12.2026), wynik w dane/wyniki/zdarzenia_e1.json
[ -z "$(find ../dane/wyniki/zdarzenia_e1.json -mtime -30 2>/dev/null)" ] && cd "$(dirname "$0")" && /usr/bin/python3 badanie_zdarzen.py >> ../dane/zdarzenia.log 2>&1
# Raporty okresowe: przeliczane codziennie (kilka sekund), bo lista nadchodzacych terminow zalezy od daty
cd "$(dirname "$0")" && /usr/bin/python3 badanie_raportow.py >> ../dane/zdarzenia.log 2>&1
cd "$(dirname "$0")" && /usr/bin/python3 badanie_insiderow.py >> ../dane/zdarzenia.log 2>&1

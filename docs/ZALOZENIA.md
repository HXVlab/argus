# Założenia projektu Giełda (propozycja z 7.12.2026, do akceptacji)

## A. Zasady ogólne
1. Narzędzie informacyjne i symulator. Żadnych rekomendacji "kup/sprzedaj" w interfejsie. Ranking i reguły pokazują fakty z uzasadnieniem (np. "obrót rośnie 3 miesiące z rzędu"), z stałą adnotacją "nie rekomendacja".
2. Tylko źródła pierwotne: GPW (komunikaty, notowania), KRS, później sprawozdania ESEF/KNF. Bez scrapowania agregatorów. Przed publicznym uruchomieniem konsultacja prawna (licencja danych GPW, art. 267 kk, przepisy o rekomendacjach).
3. Nic nie publikujemy na zewnątrz bez zgody autora. Do tego czasu działa lokalnie (127.0.0.1:8793).
4. AI tylko do czytania i klasyfikowania komunikatów oraz streszczeń. Liczby (kursy, wyniki) liczy kod, nie model.

## B. Dane (czego brakuje)
1. Historia notowań: sprawdzić, jak daleko wstecz sięga archiwum GPW. Cel: min. 3 lata. Korekty o dywidendy i splity (bez nich backtesty kłamią).
2. Indeksy WIG, WIG20, mWIG40, sWIG80 (archiwum type=1) jako punkt odniesienia dla portfela i reguł.
3. Sprawozdania finansowe (przychody, zysk, aktywa, zadłużenie) z ESEF/komunikatów okresowych. To baza pod wskaźniki i ranking.
4. Transakcje insiderów (MAR art. 19): parser z PDF (kto, ile, po ile, kupno/sprzedaż).
5. Dywidendy: kalendarz (dzień dywidendy, wypłaty, kwota) z komunikatów.
6. Kalendarz wydarzeń: WZA, publikacje raportów, wypłaty.
7. KRS per spółka: zarząd, kapitał, zmiany.
8. "Liczba transakcji": GPW jej nie podaje publicznie w naszych źródłach. Zakładamy: pokazujemy obrót i (gdy jest) wolumen z odczytów; liczby transakcji nie obiecujemy.
9. Wolumen w sztukach: z archiwum nie ma. Zakładamy dzienny odczyt (cron po sesji, ok. 17:30) i budowę własnej historii wolumenu od dziś.
10. Aktualizacja: cron codziennie po sesji (notowania + komunikaty), komunikaty co 10 min w sesji. Monitoring błędów, ponawianie brakujących kart.
11. Jakość danych: kontrola luk, duplikatów, rozjazdów kursów; oznaczenie "n/d" zamiast zgadywania.

## C. Symulator (założenia wykonania)
1. Prowizja 0,30%, min. 3 zł, ustawiana per portfel. Wykonanie po bid/ask z odczytu co 30 s w sesji pn-pt 9:00-17:05.
2. Brak: świąt giełdowych (dodać kalendarz sesji GPW), kroków ceny/tików, fixingu otwarcia i zamknięcia, kolejki zleceń, płynności (zlecenie większe niż obrót wykona się w całości, to optymistyczne). Założenie: dodać limit wykonania do 10% dziennego wolumenu/obrotu i częściowe realizacje.
3. Podatek Belki 19% od zysków i podatek od dywidend 19%: symulator pokazuje wynik przed i po podatku. Domyślnie po podatku jako osobna linia.
4. Dywidendy: gotówka wpływa do portfela w dniu wypłaty, kurs spada w dniu ex-dividend (to już widać w notowaniach, ale trzeba doliczyć gotówkę).
5. Splity/scalenia: korygować ilość akcji w portfelu.
6. Brak krótkiej sprzedaży, dźwigni i instrumentów pochodnych. Tylko akcje GPW Główny Rynek (NewConnect osobno, później).
7. Wiele portfeli (równoległe strategie) i reset portfela. Teraz UI pokazuje pierwszy.
8. Wycena portfela po zamknięciu każdej sesji (krzywa kapitału) i porównanie do WIG.
9. Statystyki: zwrot, maks. obsunięcie, zmienność, współczynnik Sharpe'a, trafność decyzji, średni zysk/strata, wynik per powód decyzji.
10. Zlecenia wygasające, e-mail/powiadomienie o wykonaniu (opcjonalnie, później).
11. Eksport CSV dziennika i historii.

## D. Analiza i "typowanie"
1. Najpierw ekran filtrów (screener): obrót, trend, wskaźniki, zdarzenia z komunikatów. Każdy wynik z listą powodów.
2. Strategie na start (proste i znane, do porównania z WIG): momentum 6-12M, wartość (niskie C/Z + C/WK), dywidendowa, jakość (zyskowność, zadłużenie), zdarzeniowa (skup akcji, insiderzy kupują), kombinacja.
3. Backtest: testy na historii z kosztami, bez zaglądania w przyszłość, z podziałem na okres uczący i testowy. Wyniki uczciwie: pokazujemy też, że przeszłość nie gwarantuje.
4. AI: klasyfikacja komunikatów (dobra/zła/neutralna informacja z uzasadnieniem), streszczenia, wykrywanie nietypowych zdarzeń. Decyzję podejmuje user, wpisuje powód do dziennika, a po czasie system ocenia trafność.
5. Alerty: nowy komunikat danej kategorii dla spółek z obserwowanej listy, przebicie poziomu kursu.
6. Lista obserwowanych i notatki do spółek.

## E. Interfejs
1. Strona główna: ranking ruchów, największy obrót, ostatnie ważne komunikaty, skrót portfela.
2. Porównanie spółek (2-4 na jednym wykresie, znormalizowane do 100).
3. Wykres świecowy z wolumenem, średnimi i wskaźnikami (RSI, MACD) opcjonalnie.
4. Widok mobilny.
5. Konta/użytkownicy dopiero przy publikacji (teraz jeden lokalny użytkownik).

## F. Technika
1. SQLite + kopie zapasowe codziennie (dane/gielda.db), WAL włączony.
2. Testy parserów na zapisanych próbkach (GPW zmienia HTML).
3. Limity zapytań do GPW: 1,5 s przerwy, identyfikowalny User-Agent, brak równoległości.
4. Logi i widok statusu zbierania danych w interfejsie.

## Proponowana kolejność
1. Dokończyć zbieranie, naprawić brakujące karty, cron dzienny.
2. Indeksy + porównanie portfela z WIG, kalendarz sesji, statystyki portfela, podatek.
3. Dywidendy i splity (korekta historii).
4. Sprawozdania finansowe i wskaźniki.
5. Insiderzy z komunikatów.
6. Screener i backtesty 4-5 reguł.
7. AI do klasyfikacji komunikatów.

---
## Decyzje autora z 7.12 (nadpisują powyższe tam, gdzie są sprzeczne)
- Narzędzie PRYWATNE, nie udostępniane. Bez zastrzeżeń "nie rekomendacja" w interfejsie, pełna dowolność. Przewidywania i rekomendacje dozwolone, ale oparte na SYMULACJACH WARIANTÓW (scenariusze, nie jedna prognoza).
- AI nie tylko czyta komunikaty, ale też UKŁADA strategie (reguł nie da się zrobić na sztywno). Liczby liczy kod.
- Wolumen i liczba transakcji: WYCIĄGNIĘTE z dziennego pliku GPW (notowania ciągłe, akcje Głównego Rynku, 369 spółek). GPW daje tylko plik z ostatniej sesji, więc historię budujemy od dziś codziennym uruchomieniem src/sesja_xls.py (tabela daily). Wstecz tylko obrót z archiwum.
- Podatek: jak na typowym koncie maklerskim: 19% od zysku rocznego, FIFO, prowizje w koszcie, straty rozliczane w roku i przenoszone 5 lat (do 50% rocznie). Dywidendy: 19% u źródła. Uwaga: biuro maklerskie nie pobiera podatku od zysków z akcji, wystawia PIT-8C, a user rozlicza PIT-38. Symulator pokaże "podatek należny" jako rezerwę i wynik po podatku.
- Zakres: Główny Rynek + NewConnect (osobne źródło danych, do znalezienia), kontrakty terminowe i opcje jako późniejszy moduł (osobny silnik: depozyt, mnożnik, wygasanie). Pliki dzienne GPW istnieją też dla futures/opcji/ETF.

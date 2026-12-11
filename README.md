# Argus

**Giełda bez emocji. Liczby zamiast "gorących tipów".**

Argus to narzędzie, które sprawdza polskie spółki (GPW i NewConnect), gra wirtualnymi kontami według z góry ustalonych zasad i **rozlicza własne rekomendacje po fakcie**: czy faktycznie pobiły indeks, czy tylko miały szczęście.

> **To nie jest rekomendacja inwestycyjna ani doradztwo.** Projekt prywatny, konta wirtualne, wyniki symulacji nie gwarantują niczego w przyszłości.

## English summary

**Argus: stock-market research without the emotion.** A research toolkit for the Polish market (Warsaw Stock Exchange and NewConnect). It simulates a brokerage account with realistic costs (orders, tranches, stop-loss, commissions, tax), backtests strategies on a history that **includes delisted companies**, compares every strategy with a **random-portfolio twin**, studies how prices react to ESPI/EBI filings (abnormal returns, clustered errors, FDR correction) and **scores its own recommendations after the fact** against the index. Negative results are published too.

- Stack: Python, FastAPI, SQLite, vanilla JS. No data is included: you collect your own (see *Uruchomienie*); respect the data sources' terms.
- The system recommends, the human decides. Nothing trades by itself.
- Docs are in Polish for now. **Not investment advice.**

## Skąd ten projekt

Granie w ciemno. Raz wygrana, raz przegrana. Wiszenie na haku miesiącami, żeby "odzyskać swoje". Łapanie spadających noży, bo na forum ktoś pisał, że to okazja. Emocje ulicy, wpisy, posty i naganiacze, którym trudno się oprzeć, nawet gdy człowiek wie, jak to działa.

Argus powstał, żeby to przerwać. Zasady ustala się **przed** transakcją, koszty liczy się uczciwie, a każdą rekomendację można po tygodniu, miesiącu i kwartale sprawdzić na tle indeksu. Narzędzie podpowiada, **człowiek decyduje**. Nic nie handluje samo.

## Czym różni się od typowego screenera

- **Przyznaje się do porażek.** W repozytorium są wyniki, które *nie* wyszły: stop-lossy zjadające zwrot, trailing stop bez efektu, hamulec bessy, który nic nie dał, parser komunikatów mylący się w ok. 20% liczb. Większość projektów pokazuje tylko to, co wyszło.
- **Pyta, czy strategia jest lepsza od przypadku.** Każde konto ma "bliźniaka losowego": 25 losowych portfeli z tymi samymi zasadami, płynnością i rytmem zmian.
- **Nie oszukuje przeżywalnością.** Backtest zawiera spółki, które zniknęły z giełdy.
- **Liczy realne koszty:** prowizja z minimum, spread zależny od płynności, podatek, dywidendy, splity.
- **Czyta komunikaty ESPI/EBI.** Skaner wyciąga fakty: transakcje insiderów, dywidendy, skupy akcji, umowy.
- **Rozlicza rekomendacje po fakcie** (po 5, 10, 20 i 60 sesjach względem WIG), a konta demo mają skrót kontrolny dnia, który utrudnia przepisywanie historii.

## Jak to wygląda

*Źródło danych na zrzutach: GPW (Giełda Papierów Wartościowych w Warszawie), dane opóźnione o ok. 15 minut, prezentowane w celach edukacyjnych i badawczych. Zrzuty pochodzą z działającego Argusa po zebraniu własnych danych (repozytorium samych danych nie zawiera, instrukcja niżej).*

**Konta demo** działają jak prawdziwe konto maklerskie: bilet zlecenia, plany wejścia w transzach, stop loss, prowizje, rekomendacje systemu "do decyzji" (człowiek akceptuje albo odrzuca) i profil inwestora dla każdego konta.

![Konta demo](docs/img/konta-demo.png)

**Wykres konta** z linią WIG przeliczoną na budżet i bliźniakiem losowym (mediana i pasmo 10-90% z 25 losowych portfeli). Nad nim karta backtestu z zastrzeżeniem, że wyniki są zawyżone i nie są obietnicą.

![Wykres konta demo](docs/img/konto-demo-wykres.png)

**Badanie zdarzeń:** co robi kurs po komunikatach ESPI/EBI (nadwyżka ponad rynek, statystyka t, ocena wiarygodności) na ponad 155 tys. komunikatów.

![Badanie zdarzeń](docs/img/badanie-zdarzen.png)

**Laboratorium strategii:** backtest z kosztami, podziałem na okres uczący i testowy oraz wynikiem po podatku. Pokazuje także strategie, które przegrywają z indeksem.

![Laboratorium strategii](docs/img/laboratorium.png)

**Screener** z filtrami (momentum, dywidendy, insiderzy kupują, skup akcji, wyniki r/r, ocena 0-100) i wyszukiwaniem opisanym własnymi słowami.

![Screener](docs/img/screener.png)

**Karta spółki** z wykresem świecowym, wskaźnikami (SMA, EMA, Bollinger, RSI, MACD), skalą logarytmiczną, korektą o operacje i zdarzeniami.

![Karta spółki](docs/img/spolka-wykres.png)

**Indeksy GPW i mapa rynku** (kafelek = spółka, wielkość wg kapitalizacji, kolor = zmiana kursu sesji).

![Indeksy GPW](docs/img/indeksy.png)

![Mapa rynku](docs/img/mapa-rynku.png)

## Co jest w środku

- **Backtest z firmami wycofanymi** (`src/backtest.py`, `src/karta_strategii.py`): bez błędu przeżywalności, koszty zależne od płynności.
- **Silnik reguł konta** (`src/backtest_konta.py`): te same reguły, które działają na kontach demo (wejście w transzach, stop, cel zysku), liczone wstecz po cenach dziennych.
- **Bliźniak losowy** (`web/bliznieta.py`): 25 losowych portfeli o tych samych zasadach, płynności i rytmie zmian. Odpowiada na pytanie, czy strategia jest lepsza od przypadku.
- **Badanie zdarzeń** (`src/badanie_zdarzen.py`, `badanie_raportow.py`, `badanie_insiderow.py`): ponadnormalna stopa zwrotu względem rynku, błędy standardowe z klastrowaniem, korekta FDR.
- **Symulator konta** (`web/portfel.py`): zlecenia limit i stop, transze, prowizje (domyślnie 0,39%, min. 5 zł), dywidendy, podatek, skróty kontrolne (łańcuch sha256 dnia).
- **Radar i rekomendacje** (`web/radar.py`, `web/rekom.py`): ranking spółek z wagami ustalonymi z góry, rekomendacje z decyzją użytkownika i oceną po 5/10/20/60 sesjach względem WIG.
- **Skaner komunikatów** (panel Argus): czyta komunikat ESPI i wyciąga fakty (insiderzy, dywidendy, skupy, umowy).

## Uczciwe wyniki (w tym negatywne)

Wszystko to symulacje i testy na historii 2018-2026. Wagi radaru są częściowo dopasowane do danych historycznych (in-sample), więc liczby są zawyżone.

- **Stop i cel zysku obniżają wynik.** CAGR kont wg reguł: 10 tys. 23,0% (bez stopu i celu 35,8%), 100 tys. 12,7% (18,2%), 500 tys. 6,3% (16,8%); WIG ok. 14,0%. Sztywne limity zjadają dużą część zwrotu.
- **Trailing stop nie pomógł.**
- **Hamulec reżimu rynku** (WIG poniżej średniej 200 dni) obniżył CAGR (10 tys.: 23,0% do 19,6%) za niewielkie zmniejszenie obsunięcia (-31% do -27%). Nie zalecany.
- **Raporty okresowe:** po publikacji widać dryf ujemny (około -1,1% w 20 sesji, t ok. -4), a spółki z lepszym wynikiem rosną przed raportem. Dla płynnych spółek efekt był nieistotny.
- **Parser komunikatów się myli.** Audyt ręczny próbek: początkowo kategoria zła w 16% i kierunek zły w 28% przypadków; po poprawkach 2% i 5%, ale liczby podane błędnie w ok. 20%, a parser wyników finansowych w kolejnej próbie miał 39% błędów (głównie znak straty i okres). Dlatego liczby z parsera wymagają ostrożności.
- **Test wielkości zakupów insiderów** czeka na dane (potrzeba co najmniej 200 transakcji).

## Powiązane projekty HXVlab

- [**backtest-sanity**](https://github.com/HXVlab/backtest-sanity): mała biblioteka (NumPy) i skill do Claude Code, które sprawdzają, czy strategia bije przypadek: bliźniak losowy, koszty, podział uczący/testowy, przeżywalność. Ta sama metoda, której Argus używa do oceny własnych kont.

## Podobne projekty

Argus nie jest pierwszym projektem o polskiej giełdzie. Inne repozytoria skupiają się głównie na pobieraniu danych lub alertach o komunikatach; Argus dokłada warstwę oceny strategii i rekomendacji.

- [pawelkn/gpw-reports](https://github.com/pawelkn/gpw-reports): skaner komunikatów ESPI/EBI po słowach kluczowych z powiadomieniem e-mail.
- [wegar-2/pyespiebipapapi](https://wegar-2.github.io/pyespiebipapapi): interfejs do komunikatów ESPI/EBI z serwisu PAP.
- [wegar-2/pystooq](https://github.com/wegar-2/pystooq), [AlbertRtk/marketools](https://github.com/AlbertRtk/marketools): pobieranie notowań dziennych.
- [Kurdzik/gpw-app](https://github.com/Kurdzik/gpw-app): aplikacja do analizy cen z GPW.

Zanim użyjesz któregokolwiek źródła danych, sprawdź jego warunki korzystania.

## Ograniczenia

- Dane GPW z darmowych źródeł są opóźnione o około 15 minut. Argus nie nadaje się do handlu śróddziennego.
- Repozytorium **nie zawiera danych** (baz, komunikatów, notowań). GPW wymaga umowy licencyjnej od podmiotów udostępniających dane giełdowe, także opóźnione. Każdy zbiera dane sam, na własną odpowiedzialność, i przestrzega warunków wybranych źródeł (nie rekomendujemy żadnego konkretnego dostawcy).
- Wbudowane są kolektory GPW i NewConnect. Moduły `historia`, `rekomendacje`, `makro_live`, `poczta` to atrapy: podłącz własne źródło.
- Brak uwierzytelniania: narzędzie ma działać lokalnie (domyślnie `127.0.0.1`), nie wystawiaj go do internetu.

## Uruchomienie

```bash
pip install -r requirements.txt        # potrzebny też pdftotext (poppler-utils)
python3 src/init_db.py                 # puste bazy (sam schemat)
# uruchom kolektory z src/ (gpw_espi.py, notowania.py, intraday.py ...), aby zebrać dane
bash web/start.sh                      # http://127.0.0.1:8793
```

Zmienne: `ARGUS_HOST`, `ARGUS_PORT`, `ARGUS_URL` (adres w powiadomieniach).

## Licencja

MIT (plik LICENSE). Logotypy Argusa wygenerowane przez AI.

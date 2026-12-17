---
name: gpw-skaner
description: >-
  Skaner wykresów GPW i NewConnect. Przegląda setki spółek z Giełdy Papierów
  Wartościowych w Warszawie i szuka setupów: wybić z opening range w trakcie
  sesji oraz, przed sesją, wybić ponad 20-sesyjne maksimum, flag wzrostowych,
  powrotów nad średnią 20-sesyjną i wyprzedania (RSI). Buduje listę akcji GPW
  i NewConnect z Yahoo Finance (tickery .WA), toleruje brakujące świece
  5-minutowe (rzadki handel na GPW) i zapisuje gpw/watchlista.json dla
  gpw-wejscie. Użyj, gdy użytkownik mówi "przeskanuj GPW", "skan giełdy",
  "co wybija na GPW", "wybicia z opening range", "przeskanuj NewConnect",
  "flagi na GPW", "wyprzedane spółki", "zbuduj watchlistę", "co dziś
  obserwować na warszawskiej giełdzie", "scan the Warsaw stock exchange", albo
  na początku dnia handlowego przed /gpw-wejscie.
argument-hint: "[spolki | dzienny | orb] [--o HH:MM] [--rynek GPW|NC]"
---

# gpw-skaner

Pierwszy krok transakcji dziennej na GPW. Skaner czyta setki darmowych
wykresów i wypisuje te, które spełniają regułę. Nic więcej. Skan to lista
wykresów spełniających regułę, a nie lista spółek do kupienia, a setup na
wykresie nie jest prognozą. Większość osób grających w day trading traci
pieniądze; skaner tego nie zmienia.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla (tu leży ten SKILL.md).

```bash
python3 "${CLAUDE_SKILL_DIR}/skaner.py" spolki                         # sprawdź listę spółek -> gpw/spolki.txt
python3 "${CLAUDE_SKILL_DIR}/skaner.py" spolki --odkryj                # przeszukaj wszystkie 3-znakowe tickery
python3 "${CLAUDE_SKILL_DIR}/skaner.py" dzienny                        # przed sesją -> gpw/watchlista.json
python3 "${CLAUDE_SKILL_DIR}/skaner.py" dzienny --symbole CDR,PKN,KGH
python3 "${CLAUDE_SKILL_DIR}/skaner.py" orb                            # po 9:20 -> gpw/watchlista.json
python3 "${CLAUDE_SKILL_DIR}/skaner.py" orb --rynek NC                 # tylko NewConnect
python3 "${CLAUDE_SKILL_DIR}/skaner.py" orb --o 16:20                  # przegląd dnia po sesji
```

Flagi: `--symbole`, `--watchlista PLIK`, `--rynek wszystkie|GPW|NC`,
`--limit N`, `--min-cena 1`, `--pokaz N`, `--json`, `--bez-zapisu`,
`--teraz "2026-12-16 10:15"` (czas warszawski), `--offline PLIK` (nagranie
odpowiedzi Yahoo), `--nagraj PLIK`, `--komunikaty PLIK` (domyślnie
`gpw/komunikaty.txt`, `-` = stdin), `--komunikaty-dni 5`. Dzienny: `--min-obrot 500000` (zł).
ORB: `--or-minut 15`, `--min-pokrycie 0.6`, `--max-potwierdzen 100`.
Kod wyjścia 0, gdy są trafienia, 1 gdy ich nie ma albo skan się nie udał.

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| `spolki.txt` (w tym folderze) | lista startowa: `TICKER\|Nazwa\|RYNEK`, zbudowana z Yahoo |
| `gpw/spolki.txt` | odświeżona lista po `spolki`; ma pierwszeństwo przed listą startową |
| `gpw/watchlista.json` | wynik `dzienny` i `orb`: `mode`, `as_of`, `counts`, `hits[]`; gpw-wejscie czyta `hits[].symbol` |
| `gpw/config.json` | `no_entries_after` (domyślnie 16:20) dla `orb` |
| `gpw/komunikaty.txt` | lista komunikatów ESPI/EBI wklejona przez użytkownika; czytana, jeśli istnieje |
| `komunikaty-aliasy.txt` (w tym folderze) | `NAZWA Z KOMUNIKATU\|TICKER` dla skrótów typu ORANGEPL, MENNICA |

## Lista spółek

Yahoo Finance notuje akcje z GPW z końcówką `.WA` (CDR.WA, PKN.WA). Rynek
rozpoznaje po kodzie w krótkiej nazwie: `C.XWAR` to rynek główny (GPW),
`C.XNCO` to NewConnect (NC). Część spółek nie ma kodu (np. ALE, "ALLEGRO.EU
SA"); dostają rynek `?` i są w skanie `--rynek wszystkie`. ETF-y,
certyfikaty i obligacje odpadają. `spolki --odkryj` sprawdza każdy ticker z
trzech znaków A-Z i 0-9 (46 656 tickerów); zwykłe `spolki` tylko potwierdza
obecną listę. Spółka, której Yahoo nie zna, nie wejdzie do skanu.

## Skan dzienny (przed sesją)

Zamknięcia dzienne z 3 miesięcy, 20 tickerów na zapytanie. Płynność z
metadanych Yahoo: cena co najmniej `--min-cena` i obrót ostatniej sesji
(cena x wolumen) co najmniej `--min-obrot` (500 000 zł). Setupy z zamknięć:

| setup | reguła |
| --- | --- |
| `wybicie_20d` | ostatnie zamknięcie wyżej niż każde z 20 poprzednich |
| `flaga` | +10% w 10 sesjach przed ostatnimi 5, potem 5 zamknięć w przedziale 5% |
| `powrot_nad_sr20` | poprzednie zamknięcie pod średnią 20-sesyjną, ostatnie nad nią |
| `wyprzedanie` | RSI 14 (Wildera) poniżej 30 |
| `odbicie` | RSI 14 wczoraj poniżej 30, dziś zamknięcie wyżej |

Uruchamiaj przed 9:00 albo po 17:05. W trakcie sesji dzisiejsza świeca jest
pomijana, a wolumen w metadanych to tylko część dnia.

## Skan wybić z opening range (w trakcie sesji)

Opening range to pierwsze 15 minut notowań ciągłych: świece 9:00, 9:05 i
9:10. Wybicie to pierwsza zamknięta świeca 5-minutowa po range, której
zamknięcie jest powyżej maksimum range.

1. Etap 1, wszystkie spółki: zamknięcia świec 5-minutowych z dzisiaj.
   Kandydat to wykres, na którym zamknięcie po range było co najmniej równe
   najwyższemu zamknięciu w range (warunek konieczny, więc nic nie ginie).
2. Etap 2, kandydaci: prawdziwe maksima i minima z wykresu v8, najpierw
   najbardziej obracane spółki, najwyżej `--max-potwierdzen` (100). Gdy
   kandydatów jest więcej, wynik jest oznaczony jako CZĘŚCIOWY.

Na GPW w wielu 5-minutówkach nie ma ani jednej transakcji, więc brak świecy
to nie błąd. Wykres się liczy, gdy ma świece w co najmniej 60% slotów od
9:00 do chwili skanu i choć jedną w range. Rzadziej handlowane spółki (dużo
z NewConnect) odpadają jako "rzadki handel": na nich stop może się wykonać
daleko od planu. Przed 9:20, w dzień bez sesji i po `no_entries_after`
(16:20) skaner tylko mówi dlaczego i nic nie zapisuje. Kalendarz GPW
(święta, Wielki Piątek, Boże Ciało, 24 i 31 grudnia) liczy sam.

## Komunikaty ESPI/EBI

Gdy użytkownik wklei listę komunikatów (wiersze `DD.MM.RRRR GG:MMSPÓŁKA:
tytuł`, tak jak kopiują się z serwisów z komunikatami), zapisz ją bez zmian
do `gpw/komunikaty.txt` i uruchom skan ponownie. Skaner:

- przypisuje komunikat do spółki po nazwie (bez ogonków, kropek i "S.A.");
  gdy nazwa pasuje do kilku spółek, pomija ją i liczy jako "bez jednoznacznej
  spółki" (lista w `komunikaty.nazwy_niedopasowane` w watchliście; częste
  skróty dopisz do `komunikaty-aliasy.txt`),
- bierze komunikaty z ostatnich `--komunikaty-dni` (5) dni i dopisuje je do
  trafień jako `hits[].komunikaty` (`czas`, `spolka`, `tytul`, `po_sesji`),
- oznacza PO SESJI komunikat opublikowany od 17:00 sesji, z której są ceny
  setupu: tej informacji nie ma jeszcze w cenie, więc otwarcie może być daleko
  od wczorajszego zamknięcia,
- ostrzega, gdy najnowszy komunikat na liście jest sprzed zamknięcia sesji
  (lista może być nieaktualna).

Skaner nie ocenia treści komunikatu. Nie mów, że komunikat jest dobry albo
zły dla kursu; podaj datę, godzinę i tytuł.

## Kroki

1. Raz na jakiś czas: `skaner.py spolki` (albo `spolki --odkryj`, kilka minut).
2. Przed sesją: `skaner.py dzienny`. Podaj liczby (pobrane, niepłynne,
   przeskanowane, trafienia) i kilka pierwszych trafień według setupu.
3. Po 9:20 (często ok. 10:00): `skaner.py orb`. Podaj, ile używalnych
   wykresów wybiło i o której, i że późniejsze wybicie jest bliżej obecnej ceny.
4. Użytkownik wybiera jedną spółkę. Przekaż ją dalej: `/gpw-wejscie TICKER`.
   Nigdy nie wybieraj za niego.

## Przykład: sesja 16.12.2026

25 spółek z WIG20 i okolic, stan na 16:20 (nagranie w
`tests/nagrania/orb-2026-12-16.json.gz`):

```
Pobrano 23 z 25 wykresów; 0 z rzadkim handlem (mniej niż 60% świec), 0 poniżej 1,00 zł; używalnych 23; kandydatów 18, potwierdzonych 18.
11 z 18 sprawdzonych wykresów zamknęło świecę nad maksimum opening range do 16:20:
   9:25  KRU   GPW    322,00 zł  range 320,00-321,90  +0,03% nad
  ...
  10:35  PKN   GPW    114,48 zł  range 113,30-114,30  +0,16% nad
```

## Zasady

- Powiedz, co przeskanowano: ile spółek, ile wykresów przyszło, ile było
  używalnych i z której godziny są dane.
- Mów "spełnia regułę", nigdy "do kupienia", "pewniak" ani "dobra transakcja".
- Nigdy nie podawaj zysku ani stopy zwrotu.
- Trafienie się starzeje, gdy cena pójdzie dalej. Przed działaniem skanuj ponownie.

## Czego nigdy nie robi

Nie składa, nie wymiarowuje i nie sprawdza zleceń, nie mówi, co kupić, nie
nazywa danych bieżącymi i nie obiecuje, że setup działa.

## Bezpieczeństwo

- Edukacja i narzędzia, nie porada inwestycyjna.
- Dane z Yahoo są darmowe, nieoficjalne i opóźnione. Przed decyzją sprawdź
  cenę u swojego brokera.
- Żaden skill gpw-* nie składa zleceń.

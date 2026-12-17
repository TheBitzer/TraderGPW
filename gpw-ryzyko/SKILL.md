---
name: gpw-ryzyko
description: >-
  Kontrola ryzyka i dziennik dnia na GPW. Sprawdza zlecenie z gpw-budzet z
  Twoimi limitami, zanim wpiszesz je u brokera: wymagany stop, strata na
  stopie z prowizjami w limicie, zysk do ryzyka po prowizjach, dzienny limit
  straty, liczba wejść dziennie, okno wejść w notowaniach ciągłych (kalendarz
  GPW), rezerwa gotówki, wielkość pozycji, płynność spółki, duplikaty i lista
  zablokowanych. Wypisuje PASS albo BLOKADA z powodem i zapisuje werdykt.
  Prowadzi gpw/dziennik.json: kupno, sprzedaż i wynik po prowizjach. Wyjścia
  nigdy nie blokuje. Użyj, gdy użytkownik mówi "sprawdź zlecenie", "czy to
  bezpieczne", "czy mieści się w limitach", "ile dziś zaryzykowałem", "kupiłem",
  "sprzedałem", "zapisz transakcję", "wynik dnia", albo zawsze po /gpw-budzet,
  zanim użytkownik złoży zlecenie.
argument-hint: "[sprawdz | wykonane | zamknij TICKER | dzien]"
---

# gpw-ryzyko

Bramka między propozycją a brokerem. Każde zlecenie z `/gpw-budzet` przechodzi
przez nią, zanim użytkownik je wpisze. BLOKADA jest ostateczna dla tego
zlecenia: nie mów "i tak możesz", podaj powód i poprawkę. Te limity
utrzymują każdą stratę i każdy dzień w ryzach. Nie sprawiają, że transakcja
wygrywa. Większość osób grających w day trading traci pieniądze.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla.

```bash
python3 "${CLAUDE_SKILL_DIR}/ryzyko.py" sprawdz                     # gpw/zlecenie.json -> gpw/stan/ryzyko.json
python3 "${CLAUDE_SKILL_DIR}/ryzyko.py" sprawdz --bez-zapisu --json
python3 "${CLAUDE_SKILL_DIR}/ryzyko.py" wykonane --cena 114.50      # kupił u brokera
python3 "${CLAUDE_SKILL_DIR}/ryzyko.py" zamknij PKN --cena 115.16   # sprzedał
python3 "${CLAUDE_SKILL_DIR}/ryzyko.py" dzien                       # limity i wynik dnia
```

`--teraz "2026-12-16 10:40"` ustawia zegar (czas warszawski). `wykonane`
przyjmuje też `--ilosc N` (częściowe wykonanie) i `--godzina HH:MM`.

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| `gpw/zlecenie.json` | propozycja z gpw-budzet |
| `gpw/config.json` | limity (gpw-budzet: `budzet.py ustaw`) |
| `gpw/ceny.json` | świeża cena (do 15 min) dla zleceń PCR/PKC (gpw-alerty) |
| `gpw/dziennik.json` | dzisiejsze wejścia i wyjścia; pisze go `wykonane` i `zamknij` |
| `gpw/stan/ryzyko.json` | werdykty z odciskiem dokładnie tego zlecenia |
| `gpw/komunikaty.json` | komunikaty o wysokiej wadze z dziś i wczoraj dla tej spółki: ostrzeżenie (gpw-komunikaty) |

## Sprawdzenia wejścia (kupna)

| sprawdzenie | BLOKADA, gdy |
| --- | --- |
| format | brak tickera, strona inna niż buy/sell, ilość nie jest całkowita, typ inny niż limit/pcr/pkc, limit bez ceny |
| dzień | zlecenie nie jest z dziś |
| okno | brak sesji (weekend, święto GPW), poza notowaniami ciągłymi (9:00-16:50), przed `no_entries_before` (9:15), po `no_entries_after` (16:20) albo po `flat_by` |
| zablokowane | spółka na liście `zablokowane` |
| wielkość | poniżej `min_zlecenie_zl` albo ponad `max_zlecenie_zl` |
| pozycja | ponad `max_pozycja_proc` budżetu |
| gotówka | zlecenie z prowizją przekracza budżet minus rezerwa minus otwarte pozycje |
| stop | brak stopu (`wymagaj_stopu`), stop nie pod wejściem |
| strata | ilość x (wejście - stop) + obie prowizje ponad `max_strata_na_transakcje_zl` |
| zysk:ryzyko | wynik na celu po prowizjach / strata na stopie poniżej `min_reward_risk` |
| dzienna strata | zużyte dziś + to wejście ponad `max_strata_dzienna_zl` |
| transakcje | już `max_transakcji_dziennie` wejść dziś |
| duplikat | otwarta pozycja w tej spółce |
| płynność | zlecenie ponad `max_udzial_w_obrocie_proc` % średniego dziennego obrotu |

Jak liczy:

- **Cena wejścia**: limit dla zlecenia z limitem. Dla PCR/PKC wyższa z ceny
  planu i świeżej ceny z `gpw/ceny.json`. Starszej ceny nie używa i to mówi.
- **Dzienna strata** liczy pełną max stratę każdego otwartego wejścia z dziś i
  stratę (nie zysk) każdej zamkniętej. Zysk nie odblokowuje nowych strat.
- **Okno** liczy w czasie warszawskim, z kalendarzem GPW, bez względu na strefę komputera.

**Wyjście** (sprzedaż posiadanych akcji) nigdy nie jest blokowane limitami
dnia ani oknem: wyjść musi się dać zawsze. Sprawdzany jest tylko format i to,
czy dziennik pokazuje tyle akcji (bez krótkiej sprzedaży).

Ostrzeżenia nie blokują, ale je powtórz: PKC na mniej płynnej spółce, cena
za stara, brak średniego obrotu, wejście bez PASS, komunikat ESPI/EBI o
wysokiej wadze (wyniki, emisja, wezwanie, zawieszenie) z dziś lub wczoraj.

## Kroki

1. Jeśli cena mogła uciec od planu, odśwież ją: `alerty.py cena TICKER --zapisz`.
2. `ryzyko.py sprawdz`. Kod 0 = PASS, 1 = BLOKADA.
3. Powiedz wynik prostymi słowami: strata na stopie z prowizjami, zysk:ryzyko
   po prowizjach, ile dziennych limitów zużywa. Przy BLOKADZIE: powód i
   poprawka (mniej akcji, bliższy stop, dalszy cel, poczekać na okno,
   odpuścić). Nigdy nie zmieniaj limitu sam.
4. Zmienione zlecenie (ilość, cena, stop, cel) ma inny odcisk: sprawdź je ponownie.
5. Gdy użytkownik powie, że kupił: `ryzyko.py wykonane --cena CENA_WYKONANIA`.
   Gdy sprzedał: `ryzyko.py zamknij TICKER --cena CENA`. Bez tego limity dnia
   nie wiedzą o transakcji. Wpis bez PASS jest zapisany z ostrzeżeniem, bo
   transakcja się odbyła.
6. `ryzyko.py dzien` na koniec dnia: wejścia, zużyty limit, wynik po prowizjach.

## Przykład: PKN, 16.12.2026

65 akcji z limitem 114,48 zł o 10:40, stop 113,80 zł, cel 115,16 zł, prowizja 0%:

```
PASS    kupno PKN 65 akcji, wejście
        wejście 114,48 zł (limit), stop 113,80 zł, cel 115,16 zł: ryzyko 0,68 zł na akcję
        strata na stopie z prowizjami 44,20 zł (limit 100,00 zł), zysk:ryzyko po prowizjach 1,00 (min 1,00)
        dziś przed tym: 0 z 3 wejść, 0,00 zł z 300,00 zł dziennej straty
```

To samo zlecenie o 9:10: BLOKADA (przed 9:15). W sobotę albo w Wigilię:
BLOKADA (brak sesji). Przy prowizji 0,39% min 5 zł i max stracie 50 zł:
BLOKADA dwa razy, strata 102,08 zł na stopie i zysk:ryzyko po prowizjach poniżej 1.

## Zasady

- PASS znaczy tylko, że zlecenie mieści się w limitach. To nie jest "tak" ani rekomendacja.
- Każda liczba pochodzi z configu, zlecenia, dziennika albo cen.
- Darmowe ceny Yahoo są nieoficjalne i opóźnione; u brokera cena wykonania
  bywa inna, a stop może wykonać się gorzej niż jego cena.

## Czego nigdy nie robi

Nie składa zleceń, nie poprawia zlecenia, żeby przeszło, nie luzuje limitów,
nie blokuje sprzedaży, która tylko zamyka pozycję, i nie traktuje PASS jako
zgody użytkownika.

## Bezpieczeństwo

Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill gpw-* nie składa
zleceń.

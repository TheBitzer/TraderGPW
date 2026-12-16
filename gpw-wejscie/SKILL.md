---
name: gpw-wejscie
description: >-
  Moment wejścia na GPW. Obserwuje setup świeca po świecy i mówi, kiedy
  wejść: buduje opening range z pierwszych 15 minut sesji (9:00-9:15) i daje
  sygnał na pierwszej ZAMKNIĘTEJ świecy 5-minutowej (albo 1-minutowej) z
  zamknięciem nad maksimum range albo nad podanym poziomem, z opcjonalnym
  warunkiem wolumenu. Mówi CZEKA (i ile brakuje), SYGNAŁ (godzina i cena),
  WYGASŁ albo BRAK DANYCH, zna kalendarz GPW i zapisuje gpw/wejscie.json dla
  gpw-wyjscie. Tylko pozycje długie. Nigdy nie składa zlecenia. Użyj, gdy
  użytkownik mówi "kiedy wejść w CDR", "obserwuj PKN", "czy KGH wybił",
  "sygnał wejścia", "czy przebił opening range", "sprawdź watchlistę GPW",
  "tell me when to get in" (dla spółki z GPW), albo po /gpw-skaner, przed
  /gpw-wyjscie.
argument-hint: "[TICKER] [--setup orb|poziom] [--interwal 5m|1m]"
---

# gpw-wejscie

Zamienia setup w jedną chwilę: świecę, która go potwierdza. Czyta świece
1- albo 5-minutowe i czeka, aż każda się zamknie. Cena, która w połowie
świecy wychodzi nad maksimum, to nie wejście. Świeca, która ZAMYKA się nad
nim, to wejście. Wtedy podaje godzinę i cenę, zapisuje je dla planu wyjścia
i kończy. Niczego nie kupuje.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla.

```bash
python3 "${CLAUDE_SKILL_DIR}/wejscie.py" sprawdz CDR                   # range 15 min, świece 5-minutowe
python3 "${CLAUDE_SKILL_DIR}/wejscie.py" sprawdz CDR --zapisz          # i zapisz gpw/wejscie.json
python3 "${CLAUDE_SKILL_DIR}/wejscie.py" sprawdz CDR --setup poziom --poziom 300
python3 "${CLAUDE_SKILL_DIR}/wejscie.py" sprawdz PKN --interwal 1m --min-wolumen-x 1.5
python3 "${CLAUDE_SKILL_DIR}/wejscie.py" obserwuj PKN --do 16:20       # linia na zamkniętą świecę, stop na sygnale
python3 "${CLAUDE_SKILL_DIR}/wejscie.py" watchlista                    # każde trafienie z gpw/watchlista.json
```

Inne flagi: `--or-minut 15`, `--json`, `--teraz "2026-12-16 10:15"` (czas
warszawski), `--offline PLIK` (nagranie Yahoo; `obserwuj` odtwarza wtedy
dzień bez czekania), `--nagraj PLIK`.

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| `gpw/watchlista.json` | trafienia skanera (`hits[].symbol`), dla `watchlista` |
| `gpw/config.json` | `no_entries_before` (09:15) i `no_entries_after` (16:20), czas warszawski; opcjonalny |
| Yahoo, wykres `CDR.WA` | dzisiejsze świece, darmowe i nieoficjalne, mogą się spóźniać |
| `gpw/wejscie.json` | z `sprawdz --zapisz` albo przy sygnale w `obserwuj`: ticker, setup, status, godzina, świeca, cena, poziom, opening range, waluta PLN |

## Reguła

- **Opening range (orb).** Maksimum i minimum pierwszych 15 minut notowań
  ciągłych: świece 9:00, 9:05 i 9:10. Aukcja otwarcia (8:30-9:00) wchodzi w
  świecę 9:00. Poziom do pokonania to maksimum range.
- **Poziom.** Cena podana przez użytkownika, np. 20-sesyjne maksimum ze skanera.
- **Sygnał** to pierwsza zamknięta świeca po range z zamknięciem POWYŻEJ
  poziomu. Knot nad poziomem to nie sygnał. Zamknięcie równe poziomowi też nie.
- **Godzina** to koniec świecy (świeca 10:30 zamyka się o 10:35), cena to jej
  zamknięcie.
- **Liczą się tylko zamknięte świece.** Brak świecy oznacza 5 minut bez
  transakcji: na GPW to normalne i nie przerywa obserwacji.
- **Wolumen, jeśli chcesz.** `--min-wolumen-x 1.5` wymaga, by świeca sygnału
  miała 1,5 raza średni wolumen świec z range. Świeca 9:00 zawiera aukcję
  otwarcia, więc 1,0 to już wysoka poprzeczka.
- **Godziny.** Bez wejść przed 9:15 i po 16:20 (config). Notowania ciągłe
  kończą się o 16:50, potem aukcja zamknięcia.
- **Co mówi.** CZEKA (i jak daleko jest ostatnie zamknięcie), SYGNAŁ, WYGASŁ
  albo BRAK DANYCH. Przed 9:00: przed sesją. Przed 9:15: range się tworzy.
  Weekendy i święta GPW: brak sesji i data następnej.

## Kroki

1. Weź ticker od użytkownika albo uruchom `wejscie.py watchlista` po `/gpw-skaner`.
2. `wejscie.py sprawdz TICKER`. Podaj stan w jednej linii.
3. Żeby czekać na sygnał, uruchom w tle `wejscie.py obserwuj TICKER --do 16:20`
   albo `sprawdz TICKER --zapisz` co 5 minut przez `/loop`. `obserwuj` budzi
   się tuż po zamknięciu każdej świecy, wypisuje jedną linię i kończy kodem 0
   przy sygnale (zapisuje `gpw/wejscie.json`) albo 1 przy wygaśnięciu.
4. Przy sygnale podaj godzinę i cenę i to, że nic nie zostało złożone. Jeśli
   sygnał jest starszy niż jedna świeca, powiedz to: spóźnione wejście to inna
   transakcja.
5. Przekaż dalej do `/gpw-wyjscie`, żeby ustalić stop i cel PRZED zakupem.

## Przykład: PKN, 16.12.2026

Opening range 113,30-114,30 zł. Świeca 10:30 zamyka się na 114,48 zł:

```
PKN  2026-12-16 10:36  wybicie z opening range (15 min), świece 5-minutowe (Yahoo, darmowe, mogą się spóźniać)
Opening range 9:00-9:15: maksimum 114,30 zł, minimum 113,30 zł (3 z 3 świec).
SYGNAŁ 10:35 przy 114,48 zł: świeca 10:30 zamknęła się nad maksimum range 114,30 zł (+0,16%).
To moment na wejście, jeśli bierzesz tę transakcję. Nic nie zostało złożone.
```

## Zasady

- Świeca po świecy, na darmowych świecach Yahoo. Są nieoficjalne i mogą się
  spóźniać. Powiedz to, gdy liczy się minuta.
- Sygnał to informacja, a nie zlecenie ani obietnica.
- Tylko pozycje długie.
- Jeden sygnał na setup dziennie: pierwsze zamknięcie powyżej.
- Nigdy nie ogłaszaj sygnału wcześniej, bo świeca "zaraz zamknie się wyżej".

## Czego nigdy nie robi

Nie składa zleceń, nie wymiarowuje pozycji, nie ustala stopu (to
`/gpw-wyjscie`), nie przesuwa poziomu po fakcie i nie liczy niezamkniętej świecy.

## Bezpieczeństwo

Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill gpw-* nie składa
zleceń; zlecenie składasz sam u swojego brokera.

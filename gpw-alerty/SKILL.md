---
name: gpw-alerty
description: >-
  Alerty cenowe i zegar GPW. Dzwoni, gdy cena dotknie stopu, celu albo
  poziomu, gdy spółka ruszy o X% od wczorajszego zamknięcia, o wybranej
  godzinie (np. "zamknij do 16:45") i na początek notowań ciągłych o 9:00.
  Z planu gpw-wyjscie robi trzy alerty naraz: stop, cel i zamknięcie. Sprawdza
  minimum i maksimum każdej świecy 5-minutowej od wejścia, więc nie przegapi
  dotknięcia między sprawdzeniami. Każdy alert dzwoni raz dziennie. Zna fazy
  sesji GPW (aukcje, notowania ciągłe, dogrywka) i święta. Zapisuje
  gpw/ceny.json dla budżetu i ryzyka. Użyj, gdy użytkownik mówi "daj znać,
  gdy PKN dojdzie do", "pilnuj mojego stopu", "pilnuj transakcji", "przypomnij
  o zamknięciu", "czy giełda jest otwarta", "kiedy sesja", "jaka jest cena",
  albo zaraz po /gpw-wyjscie.
argument-hint: "[zegar | dodaj | sprawdz | cena TICKER]"
---

# gpw-alerty

Pilnuje liczb, żeby użytkownik nie musiał patrzeć w wykres. Alert to
informacja, nigdy zlecenie: gdy dzwoni stop, ten skill niczego nie sprzedaje.
Stop powinien leżeć u brokera jako zlecenie stop loss; alert mówi, co się
stało i kiedy pora zamknąć pozycję.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla.

```bash
python3 "${CLAUDE_SKILL_DIR}/alerty.py" zegar                         # faza sesji GPW, następna sesja
python3 "${CLAUDE_SKILL_DIR}/alerty.py" dodaj --z-planu               # stop, cel, zamknij do z gpw/plan.json
python3 "${CLAUDE_SKILL_DIR}/alerty.py" dodaj --symbol PKN --ponizej 113.80
python3 "${CLAUDE_SKILL_DIR}/alerty.py" dodaj --symbol PKN --powyzej 116
python3 "${CLAUDE_SKILL_DIR}/alerty.py" dodaj --symbol KGH --proc 3 --kierunek dol
python3 "${CLAUDE_SKILL_DIR}/alerty.py" dodaj --o 16:45 --etykieta "zamknij pozycje"
python3 "${CLAUDE_SKILL_DIR}/alerty.py" dodaj --dzwonek
python3 "${CLAUDE_SKILL_DIR}/alerty.py" sprawdz --zapisz-ceny         # kod 0 = coś zadzwoniło
python3 "${CLAUDE_SKILL_DIR}/alerty.py" cena PKN CDR --zapisz         # -> gpw/ceny.json
python3 "${CLAUDE_SKILL_DIR}/alerty.py" lista
python3 "${CLAUDE_SKILL_DIR}/alerty.py" reset pkn-plan-stop
python3 "${CLAUDE_SKILL_DIR}/alerty.py" usun pkn-plan-stop
```

`--teraz "2026-12-16 12:00"` ustawia zegar (czas warszawski), `--offline
PLIK` czyta nagranie Yahoo zamiast sieci. Przy `dodaj`: `--data RRRR-MM-DD`
(tylko ten dzień), `--od HH:MM` (licz świece od tej godziny; domyślnie od
chwili dodania).

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| `gpw/plan.json` | plan z gpw-wyjscie, dla `dodaj --z-planu` |
| `gpw/alerty.json` | reguły |
| `gpw/stan/alerty.json` | które reguły już zadzwoniły i kiedy |
| `gpw/ceny.json` | ostatnie ceny z czasem notowania, dla gpw-budzet i gpw-ryzyko |
| Yahoo | dzisiejszy wykres 5-minutowy każdej spółki z reguł |

## Rodzaje reguł

| reguła | dzwoni, gdy |
| --- | --- |
| `stop` / `ponizej` | minimum świecy od godziny `od` dotknie ceny |
| `cel` / `powyzej` | maksimum świecy od godziny `od` dotknie ceny |
| `proc` | cena odeszła o `pct` procent od wczorajszego zamknięcia (opcjonalnie tylko w górę albo w dół) |
| `godzina` | w dzień sesji minęła godzina `at` |
| `dzwonek` | w dzień sesji trwa sesja (od 9:00) |

Każda reguła dzwoni najwyżej raz dziennie; `reset ID` uzbraja ją ponownie.
Reguły z planu mają datę planu i godzinę wejścia jako `od`, więc ruch sprzed
wejścia (np. minimum opening range) ich nie uruchamia, a wczorajszy stop nie
dzwoni dziś.

## Zegar GPW

Fazy w czasie warszawskim: przed sesją (do 8:30), faza przed otwarciem z
aukcją otwarcia o 9:00 (8:30-9:00), notowania ciągłe (9:00-16:50), faza
przed zamknięciem z aukcją zamknięcia o 17:00 (16:50-17:00), dogrywka po
cenie zamknięcia (17:00-17:05), po sesji. Bez sesji: weekendy i święta GPW
(1 i 6 stycznia, Wielki Piątek, Poniedziałek Wielkanocny, 1 i 3 maja, Boże
Ciało, 15 sierpnia, 1 i 11 listopada, 24, 25, 26 i 31 grudnia), liczone dla
każdego roku. Czas letni liczony w narzędziu, bez względu na strefę komputera.

## Kroki

1. Zaraz po `/gpw-wyjscie` uruchom `dodaj --z-planu`. Potwierdź użytkownikowi
   trzy alerty: stop, cel i godzinę zamknięcia.
2. Gdy pozycja jest otwarta, uruchamiaj `sprawdz --zapisz-ceny` co kilka minut
   (`/loop 5m` albo zadanie zaplanowane). Każde sprawdzenie pobiera tylko spółki
   z dzisiejszych reguł.
3. Każdy alert podaj w jednej linii. STOP: jeśli stop leżał u brokera, pozycja
   prawdopodobnie jest sprzedana; niech użytkownik sprawdzi rachunek i zapisze
   wynik (`ryzyko.py zamknij`). CEL: decyzja o sprzedaży należy do niego, jeśli
   nie miał zlecenia z limitem. "Zamknij": sprzedać przed 16:50. Nigdy nie
   działaj za niego.

## Przykład: PKN, 16.12.2026

Plan: wejście 114,48 zł o 10:35, stop 113,80 zł, cel 115,16 zł, zamknij do 16:45.

```
11:00  Nic nie zadzwoniło. Reguł na dziś: 3; PKN 114,58 zł (11:00).
12:00  ALERT PKN CEL 115,16 zł: świeca 11:35 doszła do 115,22 zł (teraz 115,58 zł). ...
16:46  ALERT Jest 16:46 (alert na 16:45): zamknij pozycję PKN, z zyskiem czy stratą. ...
```

Cel dzwoni raz, mimo że sprawdzenie było dopiero o 12:00: liczy się świeca
11:35. Minimum PKN przed wejściem to 113,30 zł, ale stop od 10:35 nie zadzwonił.

## Zasady

- Alert to fakt o cenie albo zegarze. Podawaj go jak fakt.
- Nigdy nie nazywaj ceny bieżącą: darmowe ceny Yahoo są opóźnione i nieoficjalne.
- Potwierdzaj każdą nową regułę: spółka, rodzaj, poziom, dzień.

## Czego nigdy nie robi

Nie składa, nie anuluje i nie zmienia zleceń, nie mówi, że cena jest na żywo,
i nie przewiduje, dokąd pójdzie cena.

## Bezpieczeństwo

Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill gpw-* nie składa
zleceń.

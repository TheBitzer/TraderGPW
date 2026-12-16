---
name: gpw-wehikul
description: >-
  Wehikuł czasu dla GPW. Odtwarza każdy możliwy przebieg transakcji, zanim
  zaryzykujesz złotówkę: 10 000 symulowanych sesji plus każdą minioną sesję,
  w której setup dał sygnał. Bierze plan z gpw-wyjscie (wejście, stop, cel),
  buduje resztę dnia 10 000 razy ze świec 5-minutowych tej samej spółki z
  ostatnich ok. 60 dni (brakujące świece GPW wypełnia płasko) i sprawdza tę
  samą regułę na każdej minionej sesji. Podaje szanse: najpierw cel, najpierw
  stop albo nic do zamknięcia, cenę na koniec, średnie R, historię i jeden
  uczciwy werdykt. Użyj, gdy użytkownik mówi "uruchom wehikuł czasu",
  "odtwórz tę transakcję", "jakie są szanse", "zasymuluj transakcję", "monte
  carlo", "backtest tego setupu", "jak często dochodzi do celu", "czy to rzut
  monetą", albo po /gpw-wyjscie.
argument-hint: "[--do HH:MM] [--ziarno N]"
---

# gpw-wehikul

Wehikuł czasu stoi między planem a pieniędzmi. `/gpw-wyjscie` ustalił
wejście, stop i cel. Zanim cokolwiek zostanie zlecone, ten skill zadaje jedno
pytanie: jeśli dzisiejszy dzień potoczy się jak ostatnie 60 dni tej spółki, jak
często plan najpierw dojdzie do celu, najpierw do stopu, albo do żadnego z nich?
Odpowiada 10 000 przebiegami i prawdziwym wynikiem tej samej reguły na każdej
minionej sesji. To symulacja ze świec tej spółki, a nie prognoza.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla.

```bash
python3 "${CLAUDE_SKILL_DIR}/wehikul.py" uruchom                       # gpw/plan.json, 10 000 przebiegów, ziarno 19
python3 "${CLAUDE_SKILL_DIR}/wehikul.py" uruchom --zapisz              # i zapisz gpw/wehikul.json
python3 "${CLAUDE_SKILL_DIR}/wehikul.py" uruchom --do 16:50            # do końca notowań ciągłych zamiast flat_by
python3 "${CLAUDE_SKILL_DIR}/wehikul.py" uruchom --symbol PKN --data 2026-12-16 --wejscie 114.48 \
    --stop 113.80 --cel 115.16 --czas 10:35
```

Inne flagi: `--przebiegi N`, `--ziarno N` (19), `--okno N` (2 świece),
`--min-pokrycie 0.8`, `--json`, `--offline PLIK`, `--nagraj PLIK`.

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| `gpw/plan.json` | plan z gpw-wyjscie: ticker, data, wejście, godzina/świeca wejścia, stop i reguła, cel i R, flat by |
| Yahoo | jedno zapytanie: 60 dni świec 5-minutowych (`range=60d&interval=5m`) |
| `gpw/wehikul.json` | z `--zapisz`: plan, wyniki symulacji, historia, werdykt |

## Jak to działa

1. **Pula.** Sesje sprzed dnia planu, które mają świece w co najmniej 80% z
   94 slotów notowań ciągłych (9:00-16:50). Na GPW brak świecy to 5 minut bez
   transakcji, więc slot dostaje płaską świecę po ostatniej cenie. Sesje z
   rzadszym handlem odpadają (liczba jest w raporcie). Każda świeca zamienia
   się w cztery stosunki do zamknięcia świecy przed nią.
2. **Jeden przebieg.** Start od ceny wejścia. Dla każdej pozostałej świecy
   losuje minioną świecę z tej samej pory dnia (plus minus 2 świece) i skaluje
   ją do bieżącej ceny. Najpierw sprawdza stop, potem cel; świeca, która
   dotyka obu, liczy się jako stop.
3. **10 000 przebiegów** dają szanse: najpierw cel, najpierw stop, żadne
   (pozycja otwarta o `--do`, domyślnie flat_by planu, 16:45) oraz "na
   plusie" (cel albo cena nad wejściem o `--do`). R = +R celu przy celu, -1
   przy stopie, inaczej odległość od wejścia przez ryzyko. Luka przez stop
   liczy się tu jako -1R; prawdziwe wykonanie bywa gorsze.
4. **Historia.** Ta sama reguła (ten sam range, reguła stopu i R celu) na
   każdej sesji z puli. To, co naprawdę się stało.
5. **Werdykt** porównuje udział celu wśród przebiegów, które dotknęły jednej
   ze stron, z progiem opłacalności 1/(1+R): 50% przy 1R, 33% przy 2R.
   Mniej niż 5 punktów od progu: "Blisko rzutu monetą" (1R) albo "Blisko progu
   opłacalności". 5-15 punktów: "Lekko w stronę...". 15 i więcej: "Wyraźnie
   w stronę...". Pod spodem uwaga, gdy ponad 40% przebiegów nie dotknęło
   niczego, i gdy średnie R przeczy przewadze.

**Ziarno.** Losowanie z `random.Random(19)`. Ten sam plan, te same dane i to
samo ziarno dają te same liczby na każdym komputerze. Podawaj ziarno przy
każdym wyniku.

Odmawia, gdy sesji z wystarczającym handlem jest mniej niż 20 (spółka ma za
rzadki handel na rzetelną symulację), gdy świecy wejścia nie ma w siatce
albo plan nie ma sensu (stop nad wejściem).

## Kroki

1. Upewnij się, że `gpw/plan.json` to dzisiejszy plan z `/gpw-wyjscie`.
2. `wehikul.py uruchom --zapisz`.
3. Podaj po kolei: cztery szanse, medianę i zakres 5-95% ceny na koniec,
   średnie R, linię historii, potem werdykt i linie pod nim, tak jak je
   wypisał. Podaj ziarno.
4. Gdy werdykt to rzut monetą albo próg opłacalności, powiedz to wprost. Gdy
   historia i symulacja się nie zgadzają, też to powiedz.
5. Raz powiedz, że to symulacja z ostatnich ok. 60 dni, a nie prognoza:
   wyniki finansowe, newsy, wstrzymanie obrotu czy widełki mogą zrobić to,
   czego te dni nie widziały.

## Przykład: PKN, 16.12.2026

Wejście 114,48 zł o 10:35, stop 113,80 zł (środek range), cel 115,16 zł (1R):

```
10 000 przebiegów reszty sesji, 10:35-16:45 (74 świece 5-minutowe), ziarno 19, pula z 59 sesji.
  najpierw cel     41,3%
  najpierw stop    58,2%
  żadne            0,5%
Historia: ta sama reguła na 59 prawdziwych sesjach dała sygnał 34 razy: cel 13, stop 17, żadne 4.
Lekko w stronę stopu: ...
```

## Zasady

- Każda liczba pochodzi z uruchomienia. Nigdy nie zaokrąglaj rzutu monetą do przewagi.
- Werdykt i linie pod nim powtarzaj, nie przepisuj. Nie oceniaj planu 2R
  samym porównaniem "cel vs stop": werdykt już uwzględnia R celu.
- Symulowane szanse to nie prognozy ani obietnice.
- Darmowe dane Yahoo są nieoficjalne i mogą się spóźniać.
- Jeden plan na uruchomienie. Zmienione wejście, stop, cel albo data to nowe uruchomienie.

## Czego nigdy nie robi

Nie składa zleceń, nie wymiarowuje pozycji, nie zmienia planu i nie nazywa
wyniku pewnikiem. Nie używa niezamkniętej świecy ani dzisiejszych świec w puli.

## Bezpieczeństwo

Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill gpw-* nie składa
zleceń.

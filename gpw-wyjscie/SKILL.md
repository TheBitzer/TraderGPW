---
name: gpw-wyjscie
description: >-
  Plan wyjścia na GPW. Ustala stop i cel PRZED wejściem, żeby było wiadomo,
  kiedy wyjść. Czyta sygnał z gpw-wejscie (albo cenę od użytkownika), stawia
  stop w środku opening range (albo na minimum range, Twojej cenie, procencie
  pod wejściem albo wielokrotności ATR), zaokrągla go w dół do grosza i
  ustawia cel na 2R (albo 1R, albo Twoją cenę). Odmawia stopu na lub nad
  wejściem, celu na lub pod wejściem i stopu zbyt ciasnego na spread GPW.
  Zamknięcie do 16:45, przed aukcją zamknięcia. Zapisuje gpw/plan.json dla
  gpw-wehikul. Tylko pozycje długie. Użyj, gdy użytkownik mówi "gdzie
  postawić stop", "ustaw stop i cel", "plan wyjścia", "kiedy wyjść", "stop
  loss na PKN", "ile wynosi R", "zysk do ryzyka", albo zaraz po sygnale z
  /gpw-wejscie, przed /gpw-wehikul.
argument-hint: "[--stop or-mid|or-min|cena:X|proc:X|atr:K] [--cel 2R|1R|cena:X]"
---

# gpw-wyjscie

Plan wyjścia decyduje, jak transakcja się skończy, zanim się zacznie. Stop
to miejsce, w którym setup przestał działać. Cel to miejsce, w którym bierzesz
to, po co przyszedłeś. Oba ustalasz PRZED wejściem i zapisujesz, żeby nikt nie
musiał decydować w środku szybkiego ruchu. Stop to plan, a nie gwarancja:
luka cenowa albo szybki rynek mogą go wykonać gorzej.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla.

```bash
python3 "${CLAUDE_SKILL_DIR}/wyjscie.py" plan                          # z gpw/wejscie.json: środek range, cel 2R
python3 "${CLAUDE_SKILL_DIR}/wyjscie.py" plan --stop or-mid --cel 1R --zapisz
python3 "${CLAUDE_SKILL_DIR}/wyjscie.py" plan --stop atr:1.5           # potrzebuje świec sesji (Yahoo)
python3 "${CLAUDE_SKILL_DIR}/wyjscie.py" plan --symbol PKN --wejscie 114.48 --or-max 114.30 --or-min 113.30 --czas 10:35
python3 "${CLAUDE_SKILL_DIR}/wyjscie.py" pokaz                         # obecny gpw/plan.json
```

Inne flagi: `--z PLIK` (sygnał wejścia), `--data`, `--setup orb|poziom`,
`--json`, `--offline PLIK` (nagranie dla stopu ATR).

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| `gpw/wejscie.json` | sygnał z gpw-wejscie: ticker, cena, godzina, świeca, opening range |
| `gpw/config.json` | `flat_by` (16:45) i `min_reward_risk` (1,0: tu tylko uwaga) |
| Yahoo | tylko dla stopu `atr:K`: świece sesji do świecy wejścia |
| `gpw/plan.json` | z `--zapisz`: wejście, stop i reguła, cel i jego R, ryzyko na akcję, zysk:ryzyko, flat by, waluta PLN |

## Stopy i cele

| stop | gdzie |
| --- | --- |
| `or-mid` | środek opening range (domyślny dla wybicia z range) |
| `or-min` | minimum opening range: szerszy, więc mniej akcji przy tej samej stracie |
| `cena:X` | Twoja cena |
| `proc:X` | X procent pod wejściem |
| `atr:K` | K razy 14-świecowy ATR pod wejściem, ze świec sesji do świecy wejścia; mniej świec = średnia ze wszystkich i uwaga |

Setup `poziom` nie ma opening range, więc wymaga stopu podanego wprost.

- **Zaokrąglenia.** Stop w dół do grosza (dalej od wejścia), cel do
  najbliższego grosza. Ryzyko = wejście minus stop, cel = wejście + R x ryzyko.
  Krok notowań na GPW zależy od ceny i płynności spółki: broker może wymagać
  innej końcówki ceny. Popraw ją wtedy na DALSZĄ od wejścia dla stopu.
- **Odmowa, z powodem.** Stop na lub nad wejściem. Cel na lub pod wejściem.
  Ryzyko poniżej 0,1% ceny (zwykły spread na GPW wybije taki stop). Sygnał,
  który jeszcze nie wystąpił (chyba że podasz `--wejscie`). Wejście o 16:45
  lub później.
- **Zamknij do.** 16:45 (`flat_by` w configu): przed aukcją zamknięcia o 16:50.
  Z zyskiem czy stratą, bez trzymania pozycji na noc.

## Kroki

1. Uruchom zaraz po sygnale z `/gpw-wejscie`. Przed sygnałem `--wejscie CENA`
   pozwala planować z wyprzedzeniem.
2. Dla wybicia z range użyj domyślnego stopu, chyba że użytkownik chce inny.
   Setup `poziom` potrzebuje stopu: zapytaj.
3. `wyjscie.py plan --zapisz`. Przeczytaj wejście, stop i regułę, cel, ryzyko
   na akcję, zysk:ryzyko i godzinę zamknięcia.
4. Przy odmowie podaj powód i poprawkę (szerszy stop, dalszy cel). Niczego
   nie luzuj sam.
5. Raz powiedz, że stop to plan, a nie gwarancja.
6. Przekaż dalej do `/gpw-wehikul`, żeby odtworzyć plan 10 000 razy.

## Przykład: PKN, 16.12.2026

Wejście 114,48 zł o 10:35, opening range 113,30-114,30 zł. `wyjscie.py plan
--cel 1R --zapisz`:

```
Plan wyjścia: PKN, kupno, 2026-12-16, wybicie z opening range
  Wejście        114,48 zł o 10:35
  Stop           113,80 zł  środek opening range: (114,30 + 113,30) / 2 = 113,800, w dół do grosza
  Cel            115,16 zł  1R (1 razy ryzyko)
  Ryzyko/akcję   0,68 zł (0,59% ceny wejścia)
  Zysk:ryzyko    1,00
  Zamknij do     16:45, z zyskiem czy stratą: bez pozycji na noc
```

## Zasady

- Stop i cel ustalasz przed wejściem, nigdy po.
- Nigdy nie odsuwaj stopu dalej od wejścia, gdy pozycja jest otwarta.
- Tylko liczby: wejście, stop, cel, ryzyko na akcję, zysk:ryzyko. Bez zysków
  i stóp zwrotu.
- Cel 1R to nie prognoza, że cena tam dojdzie.

## Czego nigdy nie robi

Nie składa zleceń, nie wymiarowuje pozycji, nie poszerza stopu, żeby plan
przeszedł, i nie nazywa stopu gwarancją.

## Bezpieczeństwo

Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill gpw-* nie składa
zleceń.

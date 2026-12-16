---
name: gpw-budzet
description: >-
  Budżet i wielkość pozycji na GPW. Liczy, ile akcji kupić, żeby strata na
  stopie RAZEM Z PROWIZJAMI (kupno i sprzedaż, procent z minimum w złotówkach)
  zmieściła się w Twoim limicie. Czyta plan z gpw-wyjscie, bierze najmniejszą z
  pięciu granic (max strata, pozycja, max zlecenie, gotówka ponad rezerwę,
  płynność spółki), mówi, która zdecydowała, i odmawia, gdy po prowizjach
  zysk do ryzyka spada pod Twoje minimum. Zapisuje gpw/zlecenie.json i pisze,
  co wpisać u brokera. Nic nie składa. Użyj, gdy użytkownik mówi "ile akcji
  kupić", "policz pozycję", "mam 10 000 zł", "chcę ryzykować 100 zł na
  transakcję", "jaka prowizja", "ustaw moje limity", "czy prowizja się
  opłaca", albo po /gpw-wyjscie, przed /gpw-ryzyko.
argument-hint: "[ustaw | oblicz | pokaz] [--limit X | --pcr]"
---

# gpw-budzet

Zamienia plan ("kup PKN po 114,48 zł, stop 113,80 zł") w liczbę akcji
("65 akcji"), w zasadach, które użytkownik ustawia raz. O wielkości decyduje
stop: im dalej stop, tym mniej akcji. Na GPW decyduje też prowizja: przy
typowej stawce 0,39% z minimum kilku złotych krótki ruch na celu może nie
pokryć dwóch prowizji. Skill to liczy i mówi wprost. Pisze tylko propozycję.
`/gpw-ryzyko` ją sprawdza, a zlecenie u brokera składa sam użytkownik.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla.

```bash
python3 "${CLAUDE_SKILL_DIR}/budzet.py" ustaw --budzet 10000 --max-strata 100 --prowizja 0.39 --prowizja-min 5
python3 "${CLAUDE_SKILL_DIR}/budzet.py" ustaw                    # pokaż obecne limity
python3 "${CLAUDE_SKILL_DIR}/budzet.py" oblicz                   # gpw/plan.json + gpw/config.json
python3 "${CLAUDE_SKILL_DIR}/budzet.py" oblicz --zapisz          # -> gpw/zlecenie.json
python3 "${CLAUDE_SKILL_DIR}/budzet.py" oblicz --limit 114.60    # zlecenie z limitem 114,60 zł
python3 "${CLAUDE_SKILL_DIR}/budzet.py" oblicz --pcr             # zlecenie PCR (po cenie rynkowej)
python3 "${CLAUDE_SKILL_DIR}/budzet.py" pokaz
```

Inne flagi: `--bez-plynnosci` (bez zapytania do Yahoo o obroty), `--json`,
`--teraz "2026-12-16 10:40"` (czas warszawski), `--offline PLIK`. Plan z
innego dnia jest odrzucany: zrób nowy w `/gpw-wyjscie`.

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| `gpw/config.json` | limity (wzór: `config.example.json` w tym folderze); `ustaw` dopisuje do niego |
| `gpw/plan.json` | wejście, stop, cel, flat by (gpw-wyjscie) |
| `gpw/ceny.json` | opcjonalnie, dla `--pcr`: świeża cena (do 15 min) wyższa niż w planie podnosi ryzyko (gpw-alerty) |
| `gpw/dziennik.json` | opcjonalnie: otwarte dziś pozycje zmniejszają wolną gotówkę (gpw-ryzyko) |
| Yahoo | 2 miesiące świec dziennych: średni obrót z 20 sesji, dla granicy płynności |
| `gpw/zlecenie.json` | z `--zapisz`: propozycja zlecenia z kosztami i granicami |

## Krok 1: limity, raz

Jeśli `gpw/config.json` nie ma budżetu albo max straty, zapytaj użytkownika
prostymi słowami o każdą wartość i zapisz je przez `ustaw`:

- **budżet** (`--budzet`): pieniądze na ten cel. Tylko takie, które może stracić.
- **max strata na transakcję** (`--max-strata`): ile najwyżej może stracić jedna
  transakcja, jeśli stop wykona się na stopie, z prowizjami.
- **prowizja** (`--prowizja`, `--prowizja-min`): stawka z tabeli opłat jego
  brokera, procent i minimum w złotówkach. Domyślnie 0,39% i 5 zł, ale zawsze
  zapytaj o jego stawkę. Konto z zerową prowizją to `--prowizja 0 --prowizja-min 0`.
- Reszta ma rozsądne wartości domyślne: rezerwa gotówki 10%, pozycja do 75%
  budżetu, zlecenie 100-8000 zł, dzienna strata 300 zł, 3 wejścia dziennie,
  zysk:ryzyko po prowizjach co najmniej 1, zlecenie do 5% średniego dziennego
  obrotu spółki, wejścia 9:15-16:20, zamknięcie do 16:45. `--zablokuj CDR,PKN`
  dopisuje spółki, których użytkownik nie chce handlować.

## Krok 2: policz

```bash
python3 "${CLAUDE_SKILL_DIR}/budzet.py" oblicz --zapisz
```

Całe akcje. Ilość to najmniejsza z granic:

| granica | akcje |
| --- | --- |
| max strata | największe q, przy którym q x (wejście - stop) + prowizja kupna + prowizja sprzedaży na stopie mieści się w limicie |
| pozycja | budżet x max_pozycja_proc / wejście |
| max zlecenie | max_zlecenie_zl / wejście |
| gotówka | (budżet - rezerwa - otwarte dziś pozycje) / wejście, z prowizją kupna |
| płynność | max_udzial_w_obrocie_proc % średniego dziennego obrotu z 20 sesji / wejście |

Cena wejścia: domyślnie zlecenie z limitem na cenie z planu. `--limit X` to
inny limit. `--pcr` (po cenie rynkowej) liczy od wyższej z ceny planu i
świeżej ceny z `gpw/ceny.json`: cena, która uciekła w górę, to większa strata
na tym samym stopie.

Odmawia, bez zapisu, gdy: wychodzi 0 akcji, zlecenie jest poniżej minimum,
**zysk do ryzyka po prowizjach** jest poniżej minimum, stop nie jest pod
wejściem, cel nie jest nad wejściem, plan jest z innego dnia, spółka jest
zablokowana. Podaj powód w jednym zdaniu i co można zmienić. Limitów nie
zmieniaj sam.

## Krok 3: pokaż użytkownikowi

Pokaż granice, która zdecydowała, ilość, wartość, stratę na stopie z
prowizjami, wynik na celu po prowizjach i **próg prowizji** (cena, powyżej
której sprzedaż pokrywa obie prowizje). Potem cztery kroki do wpisania u
brokera, które wypisuje narzędzie: kupno z limitem, stop loss z limitem
aktywacji, cel (OCO, jeśli broker pozwala, inaczej alert) i zamknięcie do
16:45. Raz powiedz, że stop to zlecenie, a nie gwarancja. Dalej `/gpw-ryzyko`.

## Przykład: PKN, 16.12.2026

Wejście 114,48 zł, stop 113,80 zł, cel 115,16 zł (1R). Budżet 10 000 zł, max
strata 100 zł.

Prowizja 0,39%, min 5 zł: 63 akcje (decyduje max strata). Na stopie strata
98,94 zł (42,84 zł ruchu + 28,13 zł + 27,97 zł prowizji). Na celu wynik
**-13,59 zł**: cel 1R nie pokrywa dwóch prowizji. Próg prowizji to 115,37 zł,
wyżej niż cel. ODMOWA.

Prowizja 0%: 65 akcji (decyduje pozycja, 75% budżetu), 7 441,20 zł. Na stopie
-44,20 zł, na celu +44,20 zł, zysk:ryzyko 1,00. Średni obrót PKN to ok. 175 mln
zł dziennie, więc płynność nie ogranicza.

## Zasady

- Tylko propozycje. Ten skill nie łączy się z brokerem.
- Nie licz pieniędzy, o których użytkownik nie powiedział, że są na to.
  Zapytaj o budżet, max stratę i prowizję.
- Każda liczba pochodzi z configu, planu, cen albo Yahoo. Nic nie jest zgadywane.
- Bez prognoz: nie mów, ile transakcja zarobi. Cel to plan, nie prognoza.
- Wynik nie uwzględnia podatku od zysków kapitałowych (19%), rozliczanego rocznie.

## Czego nigdy nie robi

Nie składa, nie zatwierdza i nie planuje zleceń, nie podnosi limitu sam, nie
przysuwa stopu, żeby zmieścić więcej akcji, i nie liczy krótkiej sprzedaży,
dźwigni ani instrumentów pochodnych.

## Bezpieczeństwo

Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill gpw-* nie składa
zleceń: zlecenie wpisujesz sam u swojego brokera.

---
name: gpw-komunikaty
description: >-
  Komunikaty ESPI/EBI spółek z GPW i NewConnect, wklejane ręcznie. Użytkownik
  kopiuje komunikaty (np. ze strony espiebi.pap.pl) i wkleja je do czatu albo
  pliku; skill rozdziela je, przypisuje spółkę po nazwie albo tickerze,
  rozpoznaje rodzaj (wyniki, dywidenda, emisja akcji, wezwanie, znacząca
  umowa, zmiana akcjonariatu, zawieszenie obrotu, upadłość, zarząd, walne),
  nadaje wagę i oznacza te, które dotyczą watchlisty, planu, alertów albo
  otwartej pozycji. Zapisuje gpw/komunikaty.json; gpw-ryzyko ostrzega przy
  wejściu w spółkę z ważnym komunikatem. Nie pobiera nic z sieci. Użyj, gdy
  użytkownik wkleja komunikaty albo mówi "komunikaty ESPI", "raporty bieżące",
  "co opublikowała spółka", "czy PKN miał dziś komunikat", "sprawdź newsy",
  "wklejam komunikaty", albo przed /gpw-wejscie.
argument-hint: "[wklej | lista | sprawdz TICKER]"
---

# gpw-komunikaty

Komunikat ESPI (rynek główny) albo EBI (NewConnect) potrafi w minutę zmienić
kurs: wyniki, wezwanie, emisja akcji, zawieszenie obrotu. Ten skill nie
pobiera komunikatów sam: strony z komunikatami, które sprawdziłem
(espiebi.pap.pl, kanał RSS bankier.pl), blokują automaty, a skill tego nie
obchodzi. Użytkownik kopiuje komunikaty w przeglądarce i wkleja je, a skill je
porządkuje i łączy z tym, co użytkownik obserwuje i trzyma.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla.

```bash
python3 "${CLAUDE_SKILL_DIR}/komunikaty.py" wklej --plik gpw/wklejka.txt
python3 "${CLAUDE_SKILL_DIR}/komunikaty.py" wklej --symbol PKN --plik gpw/wklejka.txt   # wszystko o jednej spółce
python3 "${CLAUDE_SKILL_DIR}/komunikaty.py" lista                     # dzisiejsze, najważniejsze najpierw
python3 "${CLAUDE_SKILL_DIR}/komunikaty.py" lista --wszystkie --symbol CDR
python3 "${CLAUDE_SKILL_DIR}/komunikaty.py" lista --min-waga 3 --json
python3 "${CLAUDE_SKILL_DIR}/komunikaty.py" sprawdz PKN               # dziś i wczoraj (--dni N)
```

`wklej` czyta też ze standardowego wejścia. `--teraz "2026-12-17 09:10"`
ustawia zegar (czas warszawski), `--baza PLIK` zmienia plik z komunikatami.

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| tekst wklejony przez użytkownika | komunikaty |
| `gpw-skaner/spolki.txt` (albo `gpw/spolki.txt`) | nazwy spółek do rozpoznawania |
| `aliasy.txt` tu i `gpw/aliasy.txt` | `TICKER\|nazwa z komunikatu`, gdy nazwy się różnią |
| `gpw/watchlista.json`, `gpw/plan.json`, `gpw/alerty.json`, `gpw/dziennik.json` | co oznaczyć jako "Twoje" |
| `gpw/komunikaty.json` | wszystkie wklejone komunikaty, bez powtórzeń |

## Jak czyta wklejkę

- **Lista z espiebi.pap.pl** (zaznaczona i skopiowana z przeglądarki): linia
  z samą datą (`16.12.2026`), potem bloki `* ESPI` albo `* EBI`, godzina,
  numer raportu (`88/2026`) i `[SPÓŁKA - tytuł](link)` albo sam tekst
  `SPÓŁKA - tytuł`. Menu i nagłówki strony są pomijane. Link zostaje zapisany.
- **Inny tekst**: linia zaczynająca się datą (`17.12.2026 08:31` albo
  `2026-12-17`) zaczyna komunikat, linie bez daty pod nią są jego dalszym
  ciągiem; tekst w ogóle bez dat: każda linia to komunikat z dzisiejszą datą.
- **Spółka**, po kolei: alias; ticker w nawiasie `(PKN)` albo na początku
  `PKN:`; nazwa równa tickerowi (`PHN S.A.`); pełna nazwa z listy spółek bez
  polskich znaków i form prawnych, także bez "Grupa" na początku (`KETY` = Grupa
  Kęty); jednoznaczny początek nazwy (`MONNARI TRADE`). Gdy pasuje kilka spółek,
  rozstrzyga rynek: ESPI = rynek główny, EBI = NewConnect (`MENNICA` w ESPI =
  MNC, nie MNS). Gdy dalej nie wiadomo, spółka zostaje `?`.
- Ten sam komunikat wklejony drugi raz nie jest dodawany (rozpoznaje po linku).

## Rodzaje i wagi

Rodzaj to pierwsze dopasowanie słów kluczowych z tytułu, w tej kolejności:

| waga | rodzaje |
| --- | --- |
| WYSOKA (!!) | zawieszenie obrotu, upadłość/restrukturyzacja, wezwanie, emisja akcji, prognoza wyników, wyniki finansowe |
| średnia (!) | połączenie/przejęcie, dywidenda, skup akcji własnych, akcjonariat i transakcje insiderów (art. 69, art. 19 MAR), spór/wyrok, umowa/przetarg/aneks |
| niska | obligacje, umowa z audytorem, kredyt/finansowanie, terminy raportów, walne zgromadzenie/statut, zarząd/rada nadzorcza, inne |

Obligacje są sprawdzane przed emisją akcji ("emisja obligacji" to nie
rozwodnienie), a podwyższenie kapitału spółki zależnej nie liczy się jako
emisja. To dopasowanie słów, nie ocena, czy komunikat jest dobry czy zły dla kursu.

## Kroki

1. Poproś użytkownika, żeby otworzył espiebi.pap.pl, zaznaczył listę
   komunikatów (albo całą stronę, Ctrl+A), skopiował i wkleił w czacie bez
   poprawiania. Zapisz tekst do
   `gpw/wklejka.txt` i uruchom `wklej --plik gpw/wklejka.txt`.
2. Podaj najpierw komunikaty oznaczone jako Twoje (OTWARTA POZYCJA, plan,
   watchlista), potem resztę o wysokiej wadze. Przy każdym: spółka, godzina, rodzaj, tytuł.
3. Nierozpoznane spółki: zapytaj, który to ticker, i dopisz alias do
   `gpw/aliasy.txt` albo wklej je ponownie z `--symbol`.
4. Przed `/gpw-wejscie` na spółce: `sprawdz TICKER`. Brak wyniku znaczy tylko,
   że nic nie wklejono, nie że spółka nic nie opublikowała. Powiedz to.
5. Gdy komunikat o wysokiej wadze dotyczy otwartej pozycji: powiedz to od razu
   i zaproponuj przeczytanie pełnego komunikatu. Decyzja o wyjściu jest użytkownika.

## Przykład: prawdziwa lista z espiebi.pap.pl, 16-17.12.2026

30 komunikatów, wszystkie spółki rozpoznane. Najważniejsze na górze:

```
Wklejono 30 komunikatów: 30 nowych, 0 już było w gpw/komunikaty.json.
!! 2026-12-16 21:09  KTY   WYSOKA   prognoza    Prognoza wybranych, skonsolidowanych wyników finansowych i operacyjnych na rok 2027
 ! 2026-12-16 17:07  MNC   średnia  akcjonariat Zawiadomienie o transakcjach w trybie art. 19 MAR
 ! 2026-12-16 18:37  MRC   średnia  polaczenie  Drugie zawiadomienie akcjonariuszy Mercator Medical S.A. o zamiarze transgranicznego ...
 ! 2026-12-16 22:02  DBE   średnia  spor        Nieprawomocny wyrok w sporze z Deutsche Bahn
   2026-12-16 19:08  PHN   niska    obligacje   Podsumowanie subskrypcji i emisja obligacji serii G
```

Gdy spółka jest na watchliście, w planie, w alertach albo masz otwartą
pozycję, linia kończy się np. `<- OTWARTA POZYCJA`, a pod listą jest `UWAGA`.
Potem `ryzyko.py sprawdz` dla zlecenia na KTY dopisze ostrzeżenie o prognozie
(ostrzeżenie, nie blokada).

## Zasady

- Powtarzaj tytuł tak, jak go wklejono. Nie streszczaj komunikatu, którego treści nie widziałeś.
- Rodzaj i waga to dopasowanie słów, nie ocena. Nigdy nie mów, że komunikat jest "pozytywny" na podstawie samego tytułu.
- Nie zgaduj spółki: nierozpoznana zostaje `?`, dopóki użytkownik nie potwierdzi.

## Czego nigdy nie robi

Nie pobiera komunikatów z sieci, nie obchodzi zabezpieczeń stron, nie składa
zleceń i nie przewiduje reakcji kursu.

## Bezpieczeństwo

Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill gpw-* nie składa
zleceń.

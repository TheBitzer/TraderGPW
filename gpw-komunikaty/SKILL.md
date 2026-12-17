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

- Linia zaczynająca się datą (`17.12.2026 08:31` albo `2026-12-17`) zaczyna
  komunikat; linie bez daty pod nią są jego dalszym ciągiem. Tekst w ogóle bez
  dat: każda linia to komunikat z dzisiejszą datą.
- **Spółka**: ticker w nawiasie `(PKN)` albo na początku `PKN:`; inaczej nazwa
  z listy spółek, bez polskich znaków i form prawnych (S.A., Spółka Akcyjna, SE);
  gdy pełna nazwa nie pasuje, jej jednoznaczny początek ("CD Projekt" dla "CD
  Projekt Red"); aliasy mają pierwszeństwo. Nierozpoznane dostają `?`.
- **ESPI/EBI**: ze słowa w tekście, inaczej z rynku spółki. **Numer** raportu:
  "nr 87/2026" albo "(87/2026)".
- Ten sam komunikat wklejony drugi raz nie jest dodawany.

## Rodzaje i wagi

| waga | rodzaje |
| --- | --- |
| WYSOKA (!!) | zawieszenie obrotu, upadłość/restrukturyzacja, wezwanie, emisja akcji, wyniki finansowe |
| średnia (!) | prognoza, dywidenda, skup akcji własnych, umowa/kontrakt, zmiana akcjonariatu |
| niska | terminy raportów, walne zgromadzenie, zarząd/rada nadzorcza, inne |

Rodzaj to pierwsze dopasowanie słów kluczowych z tytułu, w tej kolejności.
To nie jest ocena, czy komunikat jest dobry czy zły dla kursu.

## Kroki

1. Poproś użytkownika, żeby skopiował komunikaty (np. listę z espiebi.pap.pl,
   z datą, nazwą spółki i tytułem) i wkleił je w czacie. Zapisz tekst do
   `gpw/wklejka.txt` i uruchom `wklej --plik gpw/wklejka.txt`.
2. Podaj najpierw komunikaty oznaczone jako Twoje (OTWARTA POZYCJA, plan,
   watchlista), potem resztę o wysokiej wadze. Przy każdym: spółka, godzina, rodzaj, tytuł.
3. Nierozpoznane spółki: zapytaj, który to ticker, i dopisz alias do
   `gpw/aliasy.txt` albo wklej je ponownie z `--symbol`.
4. Przed `/gpw-wejscie` na spółce: `sprawdz TICKER`. Brak wyniku znaczy tylko,
   że nic nie wklejono, nie że spółka nic nie opublikowała. Powiedz to.
5. Gdy komunikat o wysokiej wadze dotyczy otwartej pozycji: powiedz to od razu
   i zaproponuj przeczytanie pełnego komunikatu. Decyzja o wyjściu jest użytkownika.

## Przykład

Wklejka z 17.12.2026 (watchlista CDR i KGH, otwarta pozycja PKN):

```
!! 2026-12-17  8:12  CDR   WYSOKA   wyniki      ESPI CD PROJEKT SPÓŁKA AKCYJNA Raport bieżący nr 41/2026 Szacunkowe wyniki ...  <- watchlista
 ! 2026-12-17  8:31  PKN   średnia  umowa       ESPI ORLEN SPÓŁKA AKCYJNA Raport bieżący nr 87/2026 Zawarcie znaczącej umowy ...  <- OTWARTA POZYCJA
   2026-12-16 18:40  KGH   niska    wladze      ESPI KGHM POLSKA MIEDŹ SPÓŁKA AKCYJNA Raport bieżący nr 30/2026 Powołanie członka Zarządu  <- watchlista
UWAGA PKN (OTWARTA POZYCJA): umowa, kontrakt, średnia.
UWAGA CDR (watchlista): wyniki finansowe, wysoka.
```

Potem `ryzyko.py sprawdz` dla zlecenia na CDR dopisze ostrzeżenie o
komunikacie z wynikami (ostrzeżenie, nie blokada).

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

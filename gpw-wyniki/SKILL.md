---
name: gpw-wyniki
description: >-
  Wyniki kwartalne spółek z GPW i NewConnect. Pokazuje 5 ostatnich kwartałów
  z Yahoo Finance (przychody, zysk operacyjny, EBITDA, zysk netto, przepływy
  operacyjne, gotówka, dług, kapitał własny), zmianę rok do roku, marżę, zysk z
  12 miesięcy, C/Z i C/WK, a także najpóźniejszy termin następnego raportu
  okresowego według przepisów (60 dni / półrocze 3 miesiące na rynku głównym,
  45 dni na NewConnect). Ostrzega, gdy raport jest w ciągu 14 dni (dzień
  raportu to ryzyko luki) i gdy Yahoo jeszcze nie ma raportu, którego termin
  minął. Użyj, gdy użytkownik mówi "wyniki PKN", "jakie wyniki miał CD
  Projekt", "zysk netto", "C/Z", "wskaźniki", "kiedy raport kwartalny", "czy
  spółka ma wkrótce wyniki", "sprawdź raporty z watchlisty", albo przed
  /gpw-wejscie na spółce ze skanera.
argument-hint: "[pokaz TICKER | lista]"
---

# gpw-wyniki

Liczby ze sprawozdań, bez prognoz. Day trader potrzebuje z nich głównie
dwóch rzeczy: czy spółka nie publikuje raportu w dniu transakcji (wtedy kurs
potrafi otworzyć się luką ponad stopem) i jak duża i rentowna jest firma, w
którą wchodzi. Wynik kwartalny nie mówi, dokąd pójdzie kurs dziś.

`${CLAUDE_SKILL_DIR}` poniżej to folder tego skilla.

```bash
python3 "${CLAUDE_SKILL_DIR}/wyniki.py" pokaz CDR                  # tabela kwartałów, wskaźniki, termin raportu
python3 "${CLAUDE_SKILL_DIR}/wyniki.py" pokaz PKN --json
python3 "${CLAUDE_SKILL_DIR}/wyniki.py" lista --watchlista         # spółki z gpw/watchlista.json
python3 "${CLAUDE_SKILL_DIR}/wyniki.py" lista --symbole PKN,CDR,KGH --zapisz
```

Inne flagi: `--zapisz [PLIK]` (domyślnie `gpw/wyniki.json`), `--teraz
"2026-12-16 18:00"` (czas warszawski), `--offline PLIK`, `--nagraj PLIK`.

## Co czyta i zapisuje

| plik | co |
| --- | --- |
| Yahoo, fundamentals-timeseries | ok. 5 ostatnich kwartałów i 4 lata zysku netto; nieoficjalne |
| Yahoo, wykres dzienny | ostatni kurs i rynek (GPW albo NewConnect) |
| `gpw/watchlista.json` | trafienia skanera, dla `lista --watchlista` |
| `gpw/wyniki.json` | z `--zapisz`: wszystko, co policzono, na spółkę |

## Jak liczy

- **r/r**: ostatni kwartał wobec tego samego kwartału rok wcześniej (przychody,
  zysk operacyjny, EBITDA, zysk netto). Zmiana liczona od wartości bezwzględnej
  bazy, więc ze straty do zysku wychodzi plus.
- **Zysk z 12 miesięcy**: wartość Yahoo dla ostatniego kwartału, a gdy jej nie
  ma, suma 4 ostatnich kwartałów.
- **C/Z** = kapitalizacja / zysk netto z 12 miesięcy (brak, gdy strata).
  **C/WK** = kapitalizacja / kapitał własny. Kapitalizacja = kurs x liczba akcji z
  ostatniego bilansu.
- **Termin następnego raportu** (najpóźniejszy, z przepisów; dokładną datę
  spółka podaje w raporcie bieżącym na początku roku):

| okres | rynek główny GPW | NewConnect |
| --- | --- | --- |
| I i III kwartał | 60 dni | 45 dni |
| II kwartał | raport półroczny, 3 miesiące | 45 dni |
| IV kwartał | 60 dni albo raport roczny do 4 miesięcy | 45 dni; roczny do 5 miesięcy |

Uwagi, które wypisuje: raport w ciągu 14 dni; termin minął, a Yahoo nie ma
nowego kwartału (dane mogą być nieaktualne); strata netto; ujemne przepływy
operacyjne; strata z 12 miesięcy.

## Kroki

1. Dla jednej spółki: `wyniki.py pokaz TICKER`. Podaj ostatni kwartał i jego
   datę, r/r zysku i przychodów, C/Z, C/WK, termin następnego raportu i każdą uwagę.
2. Przed sesją, po `/gpw-skaner`: `wyniki.py lista --watchlista`. Wskaż spółki z
   "RAPORT WKRÓTCE" i "dane nieaktualne?".
3. Gdy raport może wypaść dziś albo jutro, powiedz to wprost przy planie
   wejścia: stop nie chroni przed luką na otwarciu.

## Przykład: 16.12.2026

```
      ostatni       zysk netto       r/r       C/Z     C/WK  następny raport
PKN   2026-09      5,58 mld zł   +160,9%       8,3     0,91  2027-03-01
CDR   2026-06    142,91 mln zł   +107,3%      44,2     8,23  2026-11-29  dane nieaktualne?
4MB   2026-06    94,38 tys. zł    -38,8%      22,6     2,11  2026-11-14  dane nieaktualne?
```

CD Projekt: Yahoo ma II kw. 2026, a raport za III kw. musiał wyjść do
29.11.2026. Sprawdź go u źródła, zanim oprzesz się na tych liczbach.

## Zasady

- Każda liczba pochodzi z Yahoo; podawaj kwartał, którego dotyczy.
- Nigdy nie wyciągaj z wyników wniosku o jutrzejszym kursie. Niski C/Z to nie "tanio do kupienia".
- Termin z przepisów to najpóźniejsza data, nie zapowiedź spółki.
- Dla banków i ubezpieczycieli część pozycji (EBITDA, przychody) ma inne znaczenie albo jej brak.

## Czego nigdy nie robi

Nie prognozuje wyników ani kursu, nie wystawia rekomendacji i nie nazywa
danych Yahoo oficjalnym sprawozdaniem.

## Bezpieczeństwo

Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill gpw-* nie składa
zleceń.

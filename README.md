# TraderGPW

Skille Claude Code do transakcji dziennych na **GPW i NewConnect**. To
przeróbka [day-trader-skill](https://github.com/jakeschincariol/day-trader-skill)
(rynek USA) na warszawską giełdę: godziny sesji 9:00-17:00, kalendarz świąt GPW,
tickery `.WA` w Yahoo Finance, złotówki i rzadszy handel na mniejszych spółkach.

> Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill nie składa zleceń.
> Tylko pozycje długie. Większość osób grających w day trading traci pieniądze.

## Skille

| skill | co robi | zapisuje |
| --- | --- | --- |
| `gpw-skaner` | lista spółek GPW/NC, skan dzienny (wybicie 20 sesji, flaga, powrót nad średnią, wyprzedanie) i skan wybić z opening range | `gpw/watchlista.json` |
| `gpw-wejscie` | obserwuje spółkę świeca po świecy i mówi CZEKA / SYGNAŁ / WYGASŁ | `gpw/wejscie.json` |
| `gpw-wyjscie` | stop i cel przed wejściem, zamknięcie do 16:45 | `gpw/plan.json` |
| `gpw-wehikul` | 10 000 symulowanych sesji plus historia tej samej reguły, uczciwy werdykt | `gpw/wehikul.json` |
| `gpw-budzet` | ile akcji kupić: strata na stopie z prowizjami w Twoim limicie, pięć granic, propozycja zlecenia | `gpw/zlecenie.json` |
| `gpw-ryzyko` | PASS albo BLOKADA dla zlecenia (limity dnia, okno sesji, płynność) i dziennik z wynikiem po prowizjach | `gpw/dziennik.json` |
| `gpw-alerty` | stop, cel, godzina zamknięcia, ruch o X%, zegar sesji GPW; ceny dla budżetu i ryzyka | `gpw/ceny.json` |
| `gpw-wyniki` | wyniki kwartalne, r/r, C/Z, C/WK i najpóźniejszy termin następnego raportu | `gpw/wyniki.json` |
| `gpw-komunikaty` | komunikaty ESPI/EBI wklejane ręcznie: spółka, rodzaj, waga, powiązanie z Twoimi pozycjami | `gpw/komunikaty.json` |

Etap 1: skaner, wejście, wyjście, wehikuł. Etap 2: budżet, ryzyko, alerty. Etap 3: wyniki i komunikaty.

Przepływ: `/gpw-skaner` → `/gpw-wyniki` i `/gpw-komunikaty` (czy raport albo komunikat nie wypada dziś) → wybierasz spółkę → `/gpw-wejscie TICKER` → sygnał →
`/gpw-wyjscie` → `/gpw-wehikul` → `/gpw-budzet` → `/gpw-ryzyko` → decyzję i
zlecenie podejmujesz sam u brokera → `/gpw-alerty` pilnuje stopu, celu i
godziny zamknięcia → `ryzyko.py zamknij` zapisuje wynik.

Przed pierwszym użyciem ustaw limity: `budzet.py ustaw --budzet KWOTA
--max-strata KWOTA --prowizja PROCENT --prowizja-min ZŁ` (stawka z tabeli
opłat Twojego brokera).

## Instalacja

Skopiuj foldery `gpw-*` do `.claude/skills/` w swoim projekcie (albo do
`~/.claude/skills/`):

```bash
git clone https://github.com/TheBitzer/TraderGPW.git
```

```bash
mkdir -p .claude/skills && cp -r TraderGPW/gpw-* .claude/skills/
```

Potrzebny jest tylko Python 3.9+ (biblioteka standardowa) i dostęp do
`query1.finance.yahoo.com` oraz `query2.finance.yahoo.com`. Pliki robocze
lądują w folderze `gpw/` w katalogu, w którym pracujesz. Ustawienia godzin
i limity są w `gpw/config.json` (wzór: `gpw-budzet/config.example.json`).

## Dane i ograniczenia

- **Yahoo Finance** jest darmowe i nieoficjalne: dane mogą się spóźniać albo
  zniknąć. Przed decyzją sprawdź cenę u brokera.
- **Brakujące świece.** Na GPW w wielu 5-minutówkach nie ma transakcji, nawet
  na płynnych spółkach. Skille traktują to jako normę: skaner wymaga pokrycia
  60% slotów, wehikuł 80% i wypełnia luki płasko.
- **NewConnect** to w większości spółki z rzadkim handlem i szerokim spreadem.
  Stop może się wykonać daleko od planu. Skaner odrzuca je jako "rzadki handel".
- **Krok notowań** zależy od ceny i płynności spółki. Stop i cel są liczone z
  dokładnością do grosza; broker może wymagać innej końcówki ceny.
- **Lista spółek** (`gpw-skaner/spolki.txt`, 700 akcji na 16.12.2026) jest
  zbudowana przez sprawdzenie w Yahoo wszystkich 3-znakowych tickerów.
  Odświeżysz ją przez `skaner.py spolki --odkryj`.
- **Prowizje** zmieniają rachunek na GPW. Przy 0,39% z minimum 5 zł kupno i
  sprzedaż kosztują razem ok. 0,8% wartości pozycji: krótki ruch do celu 1R
  (np. 0,6%) daje stratę nawet na celu. gpw-budzet i gpw-ryzyko liczą zysk do
  ryzyka po prowizjach i odmawiają takich transakcji.
- **Broker:** u wielu brokerów nie da się mieć jednocześnie stopu i zlecenia
  na cel na tych samych akcjach (chyba że oferuje OCO). Wtedy stop trzymaj u
  brokera, a cel pilnuj alertem.
- **Podatek** od zysków kapitałowych (19%) nie jest liczony w wynikach.
- **Sesja:** notowania ciągłe 9:00-16:50, aukcja zamknięcia 16:50-17:00,
  dogrywka do 17:05. Kalendarz świąt GPW (Wielki Piątek, Boże Ciało, 24 i 31
  grudnia...) jest wbudowany i sprawdzony z 5 latami notowań.

## Testy

```bash
python3 -m unittest discover -s tests
```

Testy działają offline na nagraniach odpowiedzi Yahoo z sesji 16.12.2026
(`tests/nagrania/`). Każdy folder skilla ma własną kopię `rynek.py`; test
pilnuje, żeby kopie były identyczne.

## Źródło komunikatów

Komunikaty ESPI/EBI są wklejane ręcznie. Strony z komunikatami, które
sprawdziłem (espiebi.pap.pl, kanał RSS bankier.pl), odpowiadają automatom
stroną zabezpieczającą (Incapsula, Cloudflare) zamiast danych; skille tego
nie obchodzą. Automatyczne pobieranie wymagałoby źródła z API (np. płatnego
serwisu danych).

## Licencja

MIT. Projekt na podstawie day-trader-skill (c) 2026 Jake Schincariol.

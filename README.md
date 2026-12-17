# TraderGPW

Skille Claude Code do transakcji dziennych na **GPW i NewConnect**. To
przeróbka [day-trader-skill](https://github.com/jakeschincariol/day-trader-skill)
(rynek USA) na warszawską giełdę: godziny sesji 9:00-17:00, kalendarz świąt GPW,
tickery `.WA` w Yahoo Finance, złotówki i rzadszy handel na mniejszych spółkach.

> Edukacja i narzędzia, nie porada inwestycyjna. Żaden skill nie składa zleceń.
> Tylko pozycje długie. Większość osób grających w day trading traci pieniądze.

## Etap 1: skille

| skill | co robi | zapisuje |
| --- | --- | --- |
| `gpw-skaner` | lista spółek GPW/NC, skan dzienny (wybicie 20 sesji, flaga, powrót nad średnią, wyprzedanie) i skan wybić z opening range | `gpw/watchlista.json` |
| `gpw-wejscie` | obserwuje spółkę świeca po świecy i mówi CZEKA / SYGNAŁ / WYGASŁ | `gpw/wejscie.json` |
| `gpw-wyjscie` | stop i cel przed wejściem, zamknięcie do 16:45 | `gpw/plan.json` |
| `gpw-wehikul` | 10 000 symulowanych sesji plus historia tej samej reguły, uczciwy werdykt | `gpw/wehikul.json` |

Przepływ: `/gpw-skaner` → wybierasz spółkę → `/gpw-wejscie TICKER` → sygnał →
`/gpw-wyjscie` → `/gpw-wehikul` → decyzję i zlecenie podejmujesz sam u brokera.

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
możesz nadpisać w `gpw/config.json` (wzór: `gpw-skaner/config.example.json`).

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

## Dalej

- **Etap 2:** budżet, wielkość pozycji i limity ryzyka w złotówkach, z prowizją
  brokera; alerty cenowe.
- **Etap 3:** komunikaty ESPI/EBI pobierane automatycznie (np. espiebi.pap.pl) i
  wyniki kwartalne. Już teraz skaner czyta listę komunikatów wklejoną do
  `gpw/komunikaty.txt` i dopisuje je do trafień.

## Licencja

MIT. Projekt na podstawie day-trader-skill (c) 2026 Jake Schincariol.

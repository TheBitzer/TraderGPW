#!/usr/bin/env python3
"""Plan wyjścia (gpw-wyjscie): stop i cel ustalone PRZED wejściem.
Tylko pozycje długie. Nigdy nie składa zlecenia.

    python3 wyjscie.py plan                              # z gpw/wejscie.json: stop = środek range, cel 2R
    python3 wyjscie.py plan --stop or-min --cel 1R --zapisz
    python3 wyjscie.py plan --stop atr:1.5               # potrzebuje świec sesji (Yahoo albo --offline)
    python3 wyjscie.py plan --symbol CDR --wejscie 300.5 --or-max 299 --or-min 295 --czas 10:05
    python3 wyjscie.py pokaz                             # obecny gpw/plan.json

Stop:
  or-mid    środek opening range (domyślny dla wybicia z range)
  or-min    minimum opening range (szerszy, więc mniej akcji przy tym samym ryzyku)
  cena:X    Twoja cena
  proc:X    X procent pod wejściem
  atr:K     K razy 14-świecowy ATR pod wejściem, ze świec sesji do świecy wejścia
Cel: 2R (domyślnie), 1R, 1.5R ... albo cena:X. R = wejście minus stop.

Stop zaokrąglany W DÓŁ do grosza (dalej od wejścia), cel do najbliższego
grosza. Krok notowań na GPW zależy od ceny i płynności spółki (tabela ESMA):
broker może wymagać innej końcówki, np. 0,05 zł przy droższych akcjach.

Odmowa, z powodem: stop na lub nad wejściem, cel na lub pod wejściem, ryzyko
mniejsze niż 0,1% ceny (zwykły spread na GPW wybije taki stop), wejście
bez sygnału (chyba że podasz --wejscie), wejście o flat_by lub później.
Flat by: 16:45 (gpw/config.json "flat_by"), czyli przed aukcją zamknięcia
o 16:50. Bez trzymania pozycji na noc.

Zapis: gpw/plan.json dla gpw-wehikul (i przyszłych: budżet, ryzyko, alerty).
"""

import argparse
import datetime
import decimal
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rynek as R  # noqa: E402

MIN_RYZYKO_PROC = 0.1


class WyjscieError(Exception):
    pass


def w_dol(x):
    return float(decimal.Decimal(str(x)).quantize(decimal.Decimal("0.01"), rounding=decimal.ROUND_FLOOR))


def do_grosza(x):
    return float(decimal.Decimal(repr(round(x, 6))).quantize(decimal.Decimal("0.01"), rounding=decimal.ROUND_HALF_UP))


def atr(bars, n=14):
    """Średni True Range (prosta średnia z ostatnich n świec; mniej świec = wszystkie)."""
    tr = []
    for i, b in enumerate(bars):
        if i == 0:
            tr.append(b["h"] - b["l"])
        else:
            pc = bars[i - 1]["c"]
            tr.append(max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)))
    ost = tr[-n:]
    return (sum(ost) / len(ost)) if ost else None, len(ost)


def parsuj_cel(tekst):
    t = str(tekst).strip().lower()
    m = re.match(r"^(\d+(?:[.,]\d+)?)r$", t)
    if m:
        r = float(m.group(1).replace(",", "."))
        if r <= 0:
            raise WyjscieError("cel w R musi być powyżej 0")
        return "r", r
    if t.startswith("cena:"):
        return "cena", float(t[5:].replace(",", "."))
    raise WyjscieError("--cel to np. 2R, 1R, 1.5R albo cena:310.50, a nie %r" % tekst)


def policz(wejscie, stop_regula, cel_regula, orr=None, swiece=None, setup="orb"):
    """Czysta funkcja: (stop, opis stopu, cel, opis celu, R celu)."""
    s = str(stop_regula).strip().lower()
    if s in ("or-mid", "or-min"):
        if not orr:
            raise WyjscieError("stop %s potrzebuje opening range (setup poziom: podaj --stop cena:X)" % s)
        if s == "or-mid":
            surowy = (orr["high"] + orr["low"]) / 2.0
            opis_s = "środek opening range: (%s + %s) / 2 = %s, w dół do grosza" % (
                R.liczba(orr["high"]), R.liczba(orr["low"]), R.liczba(surowy, 3))
        else:
            surowy = orr["low"]
            opis_s = "minimum opening range"
    elif s.startswith("cena:"):
        surowy = float(s[5:].replace(",", "."))
        opis_s = "Twoja cena"
    elif s.startswith("proc:"):
        p = float(s[5:].replace(",", "."))
        if p <= 0:
            raise WyjscieError("proc:X musi być powyżej 0")
        surowy = wejscie * (1 - p / 100.0)
        opis_s = "%s%% pod wejściem" % R.liczba(p, 2).rstrip("0").rstrip(",")
    elif s.startswith("atr:"):
        k = float(s[4:].replace(",", "."))
        if not swiece:
            raise WyjscieError("stop atr:K potrzebuje świec sesji do świecy wejścia")
        a, n = atr(swiece)
        surowy = wejscie - k * a
        opis_s = "%s x ATR (%s z %d świec) pod wejściem%s" % (
            R.liczba(k, 2).rstrip("0").rstrip(","), R.liczba(a, 3), n,
            "" if n >= 14 else "; tylko %d świec od otwarcia, średnia ze wszystkich" % n)
    else:
        raise WyjscieError("--stop to or-mid, or-min, cena:X, proc:X albo atr:K, a nie %r" % stop_regula)
    stop = w_dol(surowy)
    if stop >= wejscie:
        raise WyjscieError("stop %s jest na lub nad wejściem %s: to nie jest stop dla kupna" % (
            R.zl(stop), R.zl(wejscie)))
    ryzyko = wejscie - stop
    if ryzyko < wejscie * MIN_RYZYKO_PROC / 100.0:
        raise WyjscieError("ryzyko %s to mniej niż %s%% ceny: zwykły spread na GPW wybije taki stop. "
                           "Ustaw szerszy stop." % (R.zl(ryzyko), R.liczba(MIN_RYZYKO_PROC, 1)))
    rodzaj, wart = parsuj_cel(cel_regula)
    if rodzaj == "r":
        cel = do_grosza(wejscie + wart * ryzyko)
        opis_c = "%sR (%s razy ryzyko)" % (R.liczba(wart, 2).rstrip("0").rstrip(","),
                                           R.liczba(wart, 2).rstrip("0").rstrip(","))
    else:
        cel = do_grosza(wart)
        opis_c = "Twoja cena"
    if cel <= wejscie:
        raise WyjscieError("cel %s jest na lub pod wejściem %s" % (R.zl(cel), R.zl(wejscie)))
    return stop, opis_s, cel, opis_c, (cel - wejscie) / ryzyko


def cmd_plan(a):
    cfg = R.czytaj_config(a.config)
    wej = None
    if a.wejscie is None:
        if not os.path.exists(a.z):
            raise WyjscieError("brak %s: uruchom /gpw-wejscie (sprawdz TICKER --zapisz) albo podaj --wejscie" % a.z)
        wej = R.czytaj_json(a.z)
        if wej.get("status") != "triggered":
            raise WyjscieError("%s nie ma sygnału (status %s). Poczekaj na sygnał albo podaj --wejscie CENA, "
                               "by planować z wyprzedzeniem." % (a.z, wej.get("status")))
        sym, cena, dzien = wej["symbol"], float(wej["price"]), wej["date"]
        czas, slot, setup = wej.get("time"), wej.get("bar_index"), wej.get("setup", "orb")
        orr = wej.get("opening_range")
    else:
        if os.path.exists(a.z) and not a.symbol:
            wej = R.czytaj_json(a.z)
        sym = R.normalizuj(a.symbol or (wej or {}).get("symbol") or "")
        cena = float(a.wejscie)
        teraz = R.do_warszawy(R.parsuj_teraz(a.teraz))
        dzien = a.data or (wej or {}).get("date") or teraz.date().isoformat()
        czas = a.czas or (wej or {}).get("time")
        slot = None
        setup = a.setup or (wej or {}).get("setup", "orb")
        orr = (wej or {}).get("opening_range")
        if a.or_max is not None and a.or_min is not None:
            orr = {"high": a.or_max, "low": a.or_min, "minutes": 15}
    if czas and slot is None:
        t = R.parsuj_hhmm(czas, "--czas")
        slot = R.slot_na_godzine(t) - 1
    stop_reg = a.stop or ("or-mid" if setup == "orb" else None)
    if not stop_reg:
        raise WyjscieError("setup poziom nie ma opening range: podaj --stop (cena:X, proc:X albo atr:K)")
    swiece = None
    if stop_reg.startswith("atr:"):
        d = datetime.date.fromisoformat(dzien)
        ch = R.wykres(sym, "1d" if a.offline or d == R.do_warszawy(R.utc_teraz()).date() else "60d", "5m")
        sesja = R.swiece_sesji(ch["bars"], d)
        swiece = [sesja[k] for k in sorted(sesja) if slot is None or k <= slot]
    stop, opis_s, cel, opis_c, rr = policz(cena, stop_reg, a.cel, orr, swiece, setup)
    flat = R.parsuj_hhmm(cfg["flat_by"], "flat_by")
    if czas and R.parsuj_hhmm(czas, "czas") >= flat:
        raise WyjscieError("wejście o %s jest o flat_by (%s) lub później: za późno na transakcję dzienną" % (
            czas, R.gg(flat)))
    ryzyko = round(cena - stop, 2)
    plan = {"created_by": "gpw-wyjscie", "symbol": sym, "date": dzien, "side": "buy", "setup": setup,
            "entry": cena, "entry_time": czas, "entry_bar": slot, "stop": stop, "stop_rule": stop_reg,
            "target": cel, "target_r": round(rr, 4), "target_rule": a.cel, "risk_per_share": ryzyko,
            "risk_pct": round(100.0 * ryzyko / cena, 3), "reward_risk": round(rr, 2), "flat_by": R.gg(flat),
            "opening_range": orr, "currency": "PLN", "min_reward_risk_config": cfg.get("min_reward_risk")}
    if a.zapisz:
        R.zapisz_json(a.zapisz, plan)
    if a.json:
        print(json.dumps(plan, indent=2, ensure_ascii=False))
        return 0
    wypisz(plan, opis_s, opis_c)
    if plan["reward_risk"] < float(cfg.get("min_reward_risk") or 0):
        print("Uwaga: zysk do ryzyka %s jest poniżej Twojego minimum %s." % (
            R.liczba(plan["reward_risk"]), R.liczba(float(cfg["min_reward_risk"]))))
    print("Stop to plan, a nie gwarancja: przy luce cenowej albo szybkim rynku zlecenie może się wykonać gorzej.")
    if a.zapisz:
        print("Zapisano %s. Dalej: /gpw-wehikul, czyli 10 000 symulacji tego planu." % a.zapisz)
    return 0


def wypisz(p, opis_s=None, opis_c=None):
    print("Plan wyjścia: %s, kupno, %s, %s" % (p["symbol"], p["date"],
                                              "wybicie z opening range" if p["setup"] == "orb" else "setup poziom"))
    print("  Wejście        %s%s" % (R.zl(p["entry"]), " o %s" % p["entry_time"] if p.get("entry_time") else ""))
    print("  Stop           %s  %s" % (R.zl(p["stop"]), opis_s or p["stop_rule"]))
    print("  Cel            %s  %s" % (R.zl(p["target"]), opis_c or p["target_rule"]))
    print("  Ryzyko/akcję   %s (%s ceny wejścia)" % (R.zl(p["risk_per_share"]), R.proc(p["risk_pct"], False)))
    print("  Zysk:ryzyko    %s" % R.liczba(p["reward_risk"]))
    print("  Zamknij do     %s, z zyskiem czy stratą: bez pozycji na noc" % p["flat_by"])


def cmd_pokaz(a):
    if not os.path.exists(a.plik):
        raise WyjscieError("brak planu %s: uruchom wyjscie.py plan --zapisz" % a.plik)
    p = R.czytaj_json(a.plik)
    if a.json:
        print(json.dumps(p, indent=2, ensure_ascii=False))
    else:
        wypisz(p)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Plan wyjścia (gpw-wyjscie).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan", help="ustal stop i cel")
    p.add_argument("--z", default="gpw/wejscie.json", help="plik z sygnałem wejścia")
    p.add_argument("--stop", help="or-mid, or-min, cena:X, proc:X, atr:K")
    p.add_argument("--cel", default="2R")
    p.add_argument("--symbol")
    p.add_argument("--wejscie", type=float, help="cena wejścia (zamiast sygnału z pliku)")
    p.add_argument("--czas", help="godzina wejścia HH:MM")
    p.add_argument("--data", help="dzień sesji RRRR-MM-DD")
    p.add_argument("--or-max", type=float)
    p.add_argument("--or-min", type=float)
    p.add_argument("--setup", choices=["orb", "poziom"])
    p.add_argument("--teraz")
    p.add_argument("--offline", metavar="PLIK")
    p.add_argument("--config", default="gpw/config.json")
    p.add_argument("--zapisz", nargs="?", const="gpw/plan.json", metavar="PLIK")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("pokaz", help="pokaż zapisany plan")
    p.add_argument("--plik", default="gpw/plan.json")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        if getattr(a, "offline", None):
            R.odtwarzaj(a.offline)
        return {"plan": cmd_plan, "pokaz": cmd_pokaz}[a.cmd](a)
    except (R.RynekError, WyjscieError) as e:
        print("wyjscie.py: %s" % e, file=sys.stderr)
        return 1
    finally:
        R.resetuj_offline()


if __name__ == "__main__":
    sys.exit(main())

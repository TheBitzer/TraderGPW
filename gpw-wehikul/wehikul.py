#!/usr/bin/env python3
"""Wehikuł czasu (gpw-wehikul): odtwarza plan transakcji 10 000 razy, zanim
zaryzykujesz złotówkę, i sprawdza tę samą regułę na każdej minionej sesji.

    python3 wehikul.py uruchom                         # gpw/plan.json, 10 000 przebiegów, ziarno 19
    python3 wehikul.py uruchom --zapisz                # i zapisz gpw/wehikul.json
    python3 wehikul.py uruchom --do 16:45              # koniec każdego przebiegu o tej godzinie
    python3 wehikul.py uruchom --symbol CDR --data 2026-12-16 --wejscie 300.5 \\
        --stop 297 --cel 307.5 --czas 10:05

Jak to działa (algorytm wersji amerykańskiej, dopasowany do GPW):
  1. Jedno zapytanie: 60 dni świec 5-minutowych z Yahoo. Zostają sesje przed
     dniem planu, które mają świece w co najmniej --min-pokrycie (80%) z 94
     slotów notowań ciągłych 9:00-16:50. Brak świecy = brak transakcji przez
     5 minut, więc taki slot dostaje płaską świecę po ostatniej cenie.
  2. Pula: dla każdego slotu 1..93 świeca z każdej minionej sesji jako
     stosunki (otwarcie, maks., min., zamknięcie) do zamknięcia świecy przed nią.
  3. Przebieg startuje od ceny wejścia i idzie przez resztę sesji. Dla świecy i
     losuje slot j = i +/- --okno (2), potem jedną minioną świecę z puli[j],
     i skaluje ją do bieżącej ceny. Stop sprawdzany przed celem: świeca, która
     dotyka obu, liczy się jako stop (ostrożnie).
  4. Wyniki: cel albo stop (co pierwsze), albo "żadne", gdy pozycja jest
     otwarta o --do (domyślnie flat_by z planu, inaczej 16:50).
     "na plusie" = cel albo cena nad wejściem o --do.
     R = R celu przy celu, -1 przy stopie, inaczej (cena o --do - wejście) / ryzyko.
     Luka przez stop liczy się tu jako -1R; prawdziwe wykonanie bywa gorsze.
  5. Historia: reguła planu (ten sam opening range, reguła stopu i R celu) na
     każdej minionej sesji z puli. To, co naprawdę się stało, a nie symulacja.

Werdykt patrzy na przebiegi, które dotknęły celu albo stopu, i porównuje udział
celu z progiem opłacalności 1 / (1 + R): 50% przy 1R, 33% przy 2R, 25% przy 3R.
Różnica w punktach procentowych:
  poniżej 5     "Blisko rzutu monetą" (1R) / "Blisko progu opłacalności" (inne R)
  5 do 15       "Lekko w stronę celu" / "Lekko w stronę stopu"
  15 i więcej   "Wyraźnie w stronę celu" / "Wyraźnie w stronę stopu"
Pod spodem: uwaga, gdy ponad 40% przebiegów nie dotknęło niczego, i średnie R,
gdy jego znak przeczy przewadze.

To symulacja z ostatnich ok. 60 dni spółki, a nie prognoza: wyniki, newsy,
wstrzymanie obrotu czy widełki mogą zrobić to, czego te dni nie widziały.
Ten sam plan, te same dane i to samo --ziarno dają te same liczby.
"""

import argparse
import datetime
import json
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rynek as R  # noqa: E402

MIN_SESJI = 20


class WehikulError(Exception):
    pass


def sesje(bars, przed, min_pokrycie):
    """[(dzień, [94 świece])] pełnych sesji przed dniem `przed`, luki wypełnione płasko.
    Zwraca też liczbę odrzuconych (rzadki handel)."""
    out, odrzucone = [], 0
    for d in R.dni_w_danych(bars):
        if d >= przed or not R.dzien_sesji(d)[0]:
            continue
        s = R.swiece_sesji(bars, d)
        if len(s) < min_pokrycie * R.SLOTY:
            odrzucone += 1
            continue
        pierwsza = s[min(s)]
        cena = pierwsza["o"]
        D = []
        for i in range(R.SLOTY):
            b = s.get(i)
            if b is None:
                D.append({"o": cena, "h": cena, "l": cena, "c": cena, "v": 0})
            else:
                D.append({"o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"]})
                cena = b["c"]
        out.append((d, D))
    return out, odrzucone


def pula(ses):
    p = [[] for _ in range(R.SLOTY)]
    for _, D in ses:
        for i in range(1, R.SLOTY):
            pc = D[i - 1]["c"]
            p[i].append((D[i]["o"] / pc, D[i]["h"] / pc, D[i]["l"] / pc, D[i]["c"] / pc))
    return p


def pct(a, q):
    return a[min(len(a) - 1, int(q * len(a)))]


def symuluj(p, wejscie, stop, cel, k, ost, przebiegi=10000, ziarno=19, okno=2):
    ryzyko = wejscie - stop
    r_celu = round((cel - wejscie) / ryzyko, 4)
    rng = random.Random(ziarno)
    wybierz = rng.choice

    def slot(i):
        return i if okno == 0 else min(R.SLOTY - 1, max(1, i + rng.randint(-okno, okno)))

    wyniki, zamk = [], []
    for _ in range(przebiegi):
        c, wynik = wejscie, None
        for i in range(k + 1, ost + 1):
            o, h, l, cc = wybierz(p[slot(i)])
            if wynik is None:
                if c * l <= stop:
                    wynik = "stop"
                elif c * h >= cel:
                    wynik = "cel"
            c = c * cc
        wyniki.append(wynik or "zadne")
        zamk.append(c)
    n = float(przebiegi)
    licz = {x: wyniki.count(x) for x in ("cel", "stop", "zadne")}
    plus = sum(1 for w, c in zip(wyniki, zamk) if w == "cel" or (w == "zadne" and c > wejscie))
    Rs = [r_celu if w == "cel" else -1.0 if w == "stop" else (c - wejscie) / ryzyko for w, c in zip(wyniki, zamk)]
    srt = sorted(zamk)
    return {"replays": przebiegi, "seed": ziarno, "window": okno, "bars_left": ost - k,
            "p_target": round(licz["cel"] / n, 4), "p_stop": round(licz["stop"] / n, 4),
            "p_neither": round(licz["zadne"] / n, 4), "p_green": round(plus / n, 4),
            "median_close": round(pct(srt, 0.5), 2), "p5_close": round(pct(srt, 0.05), 2),
            "p95_close": round(pct(srt, 0.95), 2), "avg_R": round(statistics.mean(Rs), 3), "r_at_target": r_celu}


def w_dol(x):
    return int(round(x * 100, 4) // 1) / 100.0


def historia(ses, regula, ost):
    n = regula["or_minutes"] // 5
    transakcje = []
    for d, D in ses:
        oh, ol = max(b["h"] for b in D[:n]), min(b["l"] for b in D[:n])
        kk = next((i for i in range(n, ost + 1) if D[i]["c"] > oh), None)
        if kk is None:
            continue
        e = round(D[kk]["c"], 2)
        if regula["stop_rule"] == "or_mid":
            s = w_dol((oh + ol) / 2)
        elif regula["stop_rule"] == "or_low":
            s = w_dol(ol)
        else:
            s = w_dol(e * (1 - regula["stop_pct"] / 100.0))
        ryz = e - s
        if ryz <= 0:
            continue
        t = round(e + regula["target_r"] * ryz, 2)
        wynik = None
        for b in D[kk + 1:ost + 1]:
            if b["l"] <= s:
                wynik = "stop"
                break
            if b["h"] >= t:
                wynik = "cel"
                break
        cl = D[ost]["c"]
        r = regula["target_r"] if wynik == "cel" else -1.0 if wynik == "stop" else (cl - e) / ryz
        transakcje.append({"date": d.isoformat(), "time": R.gg(R.godzina_slotu(kk + 1)), "entry": e, "stop": s,
                           "target": t, "outcome": wynik or "zadne", "R": round(r, 2)})
    return {"sessions": len(ses), "triggered": len(transakcje),
            "target": sum(1 for x in transakcje if x["outcome"] == "cel"),
            "stop": sum(1 for x in transakcje if x["outcome"] == "stop"),
            "neither": sum(1 for x in transakcje if x["outcome"] == "zadne"),
            "avg_R": round(statistics.mean(x["R"] for x in transakcje), 3) if transakcje else None,
            "rule": regula, "trades": transakcje}


def przewaga(mc):
    pt, ps = mc["p_target"], mc["p_stop"]
    if pt + ps <= 0:
        return None
    r = mc.get("r_at_target") or 1.0
    udzial, prog = pt / (pt + ps), 1.0 / (1.0 + r)
    return udzial - prog, udzial, prog


def werdykt(mc):
    p = przewaga(mc)
    if p is None:
        return "Żaden przebieg nie dotknął celu ani stopu do %s: decyduje cena o tej godzinie." % mc["until"]
    gap, udzial, prog = p
    pkt = abs(gap) * 100
    jeden = abs((mc.get("r_at_target") or 1.0) - 1.0) < 0.05
    if pkt < 5:
        glowa = "Blisko rzutu monetą" if jeden else "Blisko progu opłacalności"
    else:
        glowa = ("Lekko" if pkt < 15 else "Wyraźnie") + (" w stronę celu" if gap > 0 else " w stronę stopu")
    return "%s: najpierw cel %s, najpierw stop %s (cel w %s przebiegów, które dotknęły jednej ze stron; " \
           "próg opłacalności przy %sR to %s)." % (
               glowa, R.proc(mc["p_target"] * 100, False, 1), R.proc(mc["p_stop"] * 100, False, 1),
               R.proc(udzial * 100, False, 1), R.liczba(mc["r_at_target"], 2), R.proc(prog * 100, False, 1))


def uwagi(mc):
    out = []
    if mc["p_neither"] > 0.40:
        out.append("%s przebiegów nie dotknęło niczego do %s; o nich decyduje cena o tej godzinie." % (
            R.proc(mc["p_neither"] * 100, False, 1), mc["until"]))
    p = przewaga(mc)
    if p and abs(p[0]) * 100 >= 5 and (p[0] > 0) != (mc["avg_R"] > 0):
        out.append("Średnie R %s ma przeciwny znak niż przewaga: przeważają przebiegi bez rozstrzygnięcia." %
                   R.liczba(mc["avg_R"], 3))
    return out


def regula_historii(plan):
    if plan.get("setup", "orb") != "orb":
        return None
    sr = str(plan.get("stop_rule") or "")
    regula = {"or_minutes": int((plan.get("opening_range") or {}).get("minutes") or 15),
              "target_r": round(float(plan["target_r"]), 4)}
    if sr == "or-mid":
        regula["stop_rule"] = "or_mid"
    elif sr == "or-min":
        regula["stop_rule"] = "or_low"
    else:
        regula["stop_rule"] = "pct"
        regula["stop_pct"] = round(100.0 * (plan["entry"] - plan["stop"]) / plan["entry"], 4)
    return regula


def wczytaj_plan(a):
    if a.symbol:
        brak = [n for n, v in (("--wejscie", a.wejscie), ("--stop", a.stop), ("--cel", a.cel), ("--czas", a.czas))
                if v is None]
        if brak:
            raise WehikulError("z --symbol podaj też %s" % ", ".join(brak))
        e, s, t = float(a.wejscie), float(a.stop), float(a.cel)
        if not s < e < t:
            raise WehikulError("kupno wymaga stop < wejście < cel")
        return {"symbol": R.normalizuj(a.symbol), "date": a.data or R.do_warszawy(R.utc_teraz()).date().isoformat(),
                "entry": e, "stop": s, "target": t, "target_r": (t - e) / (e - s), "entry_time": a.czas,
                "setup": "orb", "stop_rule": "pct", "opening_range": {"minutes": 15}, "flat_by": None}
    if not os.path.exists(a.plan):
        raise WehikulError("brak planu %s: uruchom /gpw-wyjscie (plan --zapisz) albo podaj --symbol ..." % a.plan)
    p = R.czytaj_json(a.plan)
    for k in ("symbol", "date", "entry", "stop", "target"):
        if p.get(k) in (None, ""):
            raise WehikulError("plan %s nie ma pola %s" % (a.plan, k))
    if not p["stop"] < p["entry"] < p["target"]:
        raise WehikulError("plan wymaga stop < wejście < cel")
    p.setdefault("target_r", (p["target"] - p["entry"]) / (p["entry"] - p["stop"]))
    return p


def uruchom(ch, plan, przebiegi=10000, ziarno=19, okno=2, do=None, min_pokrycie=0.8):
    dzien = datetime.date.fromisoformat(plan["date"])
    if plan.get("entry_bar") is not None:
        k = int(plan["entry_bar"])
    elif plan.get("entry_time"):
        k = R.slot_na_godzine(R.parsuj_hhmm(plan["entry_time"], "entry_time")) - 1
    else:
        raise WehikulError("plan potrzebuje entry_time (koniec świecy wejścia) albo entry_bar")
    do_t = R.parsuj_hhmm(do or plan.get("flat_by") or R.gg(R.KONIEC_CIAGLYCH), "--do")
    if do_t > R.KONIEC_CIAGLYCH:
        do_t = R.KONIEC_CIAGLYCH
    ost = R.slot_na_godzine(do_t) - 1
    if not 0 <= k < ost:
        raise WehikulError("wejście musi zamknąć się między 9:05 a %s, by zostały świece do odtworzenia" %
                           R.gg(do_t))
    ses, odrz = sesje(ch["bars"], dzien, min_pokrycie)
    if len(ses) < MIN_SESJI:
        raise WehikulError("tylko %d sesji z wystarczającym handlem przed %s (potrzeba %d; %d odrzuconych). "
                           "Spółka ma zbyt rzadki handel na rzetelną symulację." % (len(ses), dzien, MIN_SESJI, odrz))
    mc = symuluj(pula(ses), plan["entry"], plan["stop"], plan["target"], k, ost, przebiegi, ziarno, okno)
    mc["until"] = R.gg(do_t)
    reg = regula_historii(plan)
    hist = historia(ses, reg, ost) if reg else None
    return {"created_by": "gpw-wehikul", "plan": {k2: plan.get(k2) for k2 in (
        "symbol", "date", "entry", "stop", "target", "entry_time", "stop_rule")}, "entry_bar": k,
        "sessions_used": len(ses), "sessions_rejected": odrz, "first_session": ses[0][0].isoformat(),
        "last_session": ses[-1][0].isoformat(), "mc": mc, "history": hist, "verdict": werdykt(mc),
        "notes": uwagi(mc)}


def raport(doc):
    p, mc, h = doc["plan"], doc["mc"], doc["history"]
    od = R.gg(R.godzina_slotu(doc["entry_bar"] + 1))
    print("%s, %s: wejście %s o %s, stop %s, cel %s." % (p["symbol"], p["date"], R.zl(p["entry"]), od,
                                                       R.zl(p["stop"]), R.zl(p["target"])))
    print("%s przebiegów reszty sesji, %s-%s (%d %s 5-minutowych), ziarno %d, pula z %d sesji (%s - %s)." % (
        R.liczba(mc["replays"], 0), od, mc["until"], mc["bars_left"],
        R.odmiana(mc["bars_left"], "świeca", "świece", "świec"), mc["seed"], doc["sessions_used"],
        doc["first_session"], doc["last_session"]))
    print("  najpierw cel     %s" % R.proc(mc["p_target"] * 100, False, 1))
    print("  najpierw stop    %s" % R.proc(mc["p_stop"] * 100, False, 1))
    print("  żadne            %s   pozycja wciąż otwarta o %s" % (R.proc(mc["p_neither"] * 100, False, 1),
                                                                 mc["until"]))
    print("  na plusie        %s   cel albo cena nad wejściem o %s" % (R.proc(mc["p_green"] * 100, False, 1),
                                                                      mc["until"]))
    print("  Cena o %s: mediana %s, 90%% przebiegów między %s a %s." % (
        mc["until"], R.zl(mc["median_close"]), R.zl(mc["p5_close"]), R.zl(mc["p95_close"])))
    print("  Średnie R: %s" % ("+" if mc["avg_R"] >= 0 else "") + R.liczba(mc["avg_R"], 3))
    if h:
        if h["triggered"]:
            print("Historia: ta sama reguła na %d prawdziwych sesjach dała sygnał %d razy: cel %d, stop %d, "
                  "żadne %d. Średnie R %s." % (h["sessions"], h["triggered"], h["target"], h["stop"], h["neither"],
                                              R.liczba(h["avg_R"], 3)))
        else:
            print("Historia: ta sama reguła na %d prawdziwych sesjach ani razu nie dała sygnału." % h["sessions"])
    print(doc["verdict"])
    for u in doc["notes"]:
        print(u)
    if doc["sessions_rejected"]:
        print("Pominięto %d sesji z rzadkim handlem." % doc["sessions_rejected"])
    print("To symulacja z ostatnich ok. 60 dni, a nie prognoza. Dalej: wielkość pozycji (Etap 2).")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Wehikuł czasu (gpw-wehikul).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("uruchom", help="odtwórz plan 10 000 razy")
    p.add_argument("--plan", default="gpw/plan.json")
    p.add_argument("--symbol")
    p.add_argument("--data")
    p.add_argument("--wejscie", type=float)
    p.add_argument("--stop", type=float)
    p.add_argument("--cel", type=float)
    p.add_argument("--czas", help="koniec świecy wejścia HH:MM")
    p.add_argument("--przebiegi", type=int, default=10000)
    p.add_argument("--ziarno", type=int, default=19)
    p.add_argument("--okno", type=int, default=2)
    p.add_argument("--do", help="koniec przebiegu HH:MM (domyślnie flat_by planu albo 16:50)")
    p.add_argument("--min-pokrycie", type=float, default=0.8)
    p.add_argument("--offline", metavar="PLIK")
    p.add_argument("--nagraj", metavar="PLIK")
    p.add_argument("--zapisz", nargs="?", const="gpw/wehikul.json", metavar="PLIK")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        if a.offline:
            R.odtwarzaj(a.offline)
        elif a.nagraj:
            R.nagrywaj()
        if a.przebiegi < 100:
            raise WehikulError("--przebiegi co najmniej 100")
        plan = wczytaj_plan(a)
        ch = R.wykres(plan["symbol"], "60d", "5m")
        doc = uruchom(ch, plan, a.przebiegi, a.ziarno, a.okno, a.do, a.min_pokrycie)
        if a.zapisz:
            R.zapisz_json(a.zapisz, doc)
        if a.json:
            print(json.dumps(doc, indent=2, ensure_ascii=False))
        else:
            raport(doc)
            if a.zapisz:
                print("Zapisano %s." % a.zapisz)
        if a.nagraj:
            R.zapisz_nagranie(a.nagraj)
        return 0
    except (R.RynekError, WehikulError) as e:
        print("wehikul.py: %s" % e, file=sys.stderr)
        return 1
    finally:
        R.resetuj_offline()


if __name__ == "__main__":
    sys.exit(main())

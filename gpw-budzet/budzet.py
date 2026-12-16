#!/usr/bin/env python3
"""Budżet (gpw-budzet): ile akcji kupić, żeby strata na stopie RAZEM Z
PROWIZJAMI zmieściła się w Twoim limicie. Pisze propozycję zlecenia do
wpisania u brokera. Nigdy nie składa zlecenia.

    python3 budzet.py ustaw --budzet 10000 --max-strata 100 --prowizja 0.39 --prowizja-min 5
    python3 budzet.py oblicz                        # gpw/plan.json + gpw/config.json
    python3 budzet.py oblicz --zapisz               # -> gpw/zlecenie.json
    python3 budzet.py oblicz --limit 114.60         # zlecenie z limitem 114,60 zł
    python3 budzet.py oblicz --pcr                  # zlecenie PCR (po cenie rynkowej)
    python3 budzet.py pokaz                         # obecny gpw/zlecenie.json

Wielkość to najmniejsza z pięciu granic:
  strata    największa liczba akcji, przy której ilość x (wejście - stop)
            + prowizja kupna + prowizja sprzedaży na stopie <= max strata
  pozycja   budżet x max_pozycja_proc / wejście
  zlecenie  max_zlecenie_zl / wejście
  gotówka   (budżet - rezerwa - otwarte pozycje z dziennika) / wejście, z prowizją kupna
  płynność  max_udzial_w_obrocie_proc % średniego dziennego obrotu z 20 sesji / wejście

Odmawia (bez zapisu), gdy: wychodzi 0 akcji, zlecenie jest poniżej minimum,
zysk do ryzyka PO PROWIZJACH jest poniżej min_reward_risk, stop nie jest pod
wejściem, cel nie jest nad wejściem, plan jest z innego dnia, spółka jest na
liście zablokowanych.
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rynek as R  # noqa: E402

DOMYSLNE = dict(R.DOMYSLNE, **{
    "budzet": None,
    "rezerwa_gotowki_proc": 10,
    "max_pozycja_proc": 75,
    "max_zlecenie_zl": 8000,
    "min_zlecenie_zl": 100,
    "max_strata_na_transakcje_zl": None,
    "max_strata_dzienna_zl": 300,
    "max_transakcji_dziennie": 3,
    "wymagaj_stopu": True,
    "prowizja_proc": 0.39,
    "prowizja_min_zl": 5.0,
    "max_udzial_w_obrocie_proc": 5,
    "zablokowane": [],
})
SWIEZOSC_MIN = 15
SESJE_OBROTU = 20

USTAWIENIA = [  # flaga, klucz, typ, opis
    ("--budzet", "budzet", float, "pieniądze na ten cel, zł"),
    ("--max-strata", "max_strata_na_transakcje_zl", float, "największa strata na jednej transakcji z prowizjami, zł"),
    ("--max-strata-dzienna", "max_strata_dzienna_zl", float, "największa strata w ciągu dnia, zł"),
    ("--max-transakcji", "max_transakcji_dziennie", int, "wejść dziennie"),
    ("--rezerwa", "rezerwa_gotowki_proc", float, "procent budżetu zawsze w gotówce"),
    ("--max-pozycja", "max_pozycja_proc", float, "największa pozycja, procent budżetu"),
    ("--max-zlecenie", "max_zlecenie_zl", float, "największe zlecenie, zł"),
    ("--min-zlecenie", "min_zlecenie_zl", float, "najmniejsze zlecenie, zł"),
    ("--prowizja", "prowizja_proc", float, "prowizja maklerska, procent wartości zlecenia"),
    ("--prowizja-min", "prowizja_min_zl", float, "minimalna prowizja, zł"),
    ("--min-rr", "min_reward_risk", float, "minimalny zysk do ryzyka po prowizjach"),
    ("--max-udzial", "max_udzial_w_obrocie_proc", float, "zlecenie najwyżej taki procent średniego dziennego obrotu"),
    ("--bez-wejsc-przed", "no_entries_before", str, "HH:MM"),
    ("--bez-wejsc-po", "no_entries_after", str, "HH:MM"),
    ("--zamknij-do", "flat_by", str, "HH:MM"),
]


class BudzetError(Exception):
    pass


def akcje(n):
    return "%d %s" % (n, R.odmiana(n, "akcja", "akcje", "akcji"))


def config(sciezka):
    return R.czytaj_config(sciezka, DOMYSLNE)


def wymagane(cfg, sciezka):
    brak = [k for k in ("budzet", "max_strata_na_transakcje_zl") if not cfg.get(k)]
    if brak:
        raise BudzetError("w %s brakuje %s. Ustaw je: budzet.py ustaw --budzet KWOTA --max-strata KWOTA "
                          "(tylko pieniądze, które możesz stracić)" % (sciezka, " i ".join(brak)))


# ---------------------------------------------------------------- liczenie

def koszty(q, wejscie, stop, cel, cfg):
    """Strata na stopie i wynik na celu dla q akcji, z prowizjami w obie strony."""
    pk = R.prowizja(q * wejscie, cfg)
    ps = R.prowizja(q * stop, cfg)
    pc = R.prowizja(q * cel, cfg)
    strata = R.r2(q * (wejscie - stop) + pk + ps)
    zysk = R.r2(q * (cel - wejscie) - pk - pc)
    return {"prowizja_kupno": pk, "prowizja_stop": ps, "prowizja_cel": pc, "max_strata": strata,
            "wynik_na_celu": zysk, "rr_netto": round(zysk / strata, 2) if strata > 0 else None}


def granica_straty(wejscie, stop, cfg, limit):
    """Największe q, przy którym strata z prowizjami <= limit."""
    jedna = (wejscie - stop) + (wejscie + stop) * float(cfg.get("prowizja_proc") or 0) / 100.0
    q = int(limit // jedna) if jedna > 0 else 0
    while q > 0 and koszty(q, wejscie, stop, stop, cfg)["max_strata"] > limit:
        q -= 1
    return q


def granica_gotowki(wejscie, dostepne, cfg):
    q = int(dostepne // wejscie) if wejscie > 0 else 0
    while q > 0 and q * wejscie + R.prowizja(q * wejscie, cfg) > dostepne:
        q -= 1
    return max(q, 0)


def rozmiar(wejscie, stop, cel, cfg, otwarte=0.0, obrot=None):
    """Czysta funkcja: granice, decydująca granica, ilość i koszty."""
    budzet = float(cfg["budzet"])
    rezerwa = budzet * float(cfg.get("rezerwa_gotowki_proc") or 0) / 100.0
    dostepne = max(budzet - rezerwa - otwarte, 0.0)
    granice = [
        ("strata", granica_straty(wejscie, stop, cfg, float(cfg["max_strata_na_transakcje_zl"])),
         "max strata %s z prowizjami" % R.zl(float(cfg["max_strata_na_transakcje_zl"]))),
        ("pozycja", int(budzet * float(cfg.get("max_pozycja_proc") or 100) / 100.0 // wejscie),
         "%s%% budżetu = %s" % (R.liczba(float(cfg.get("max_pozycja_proc") or 100), 0),
                                 R.zl(budzet * float(cfg.get("max_pozycja_proc") or 100) / 100.0))),
        ("zlecenie", int(float(cfg.get("max_zlecenie_zl") or 1e12) // wejscie),
         "max zlecenie %s" % R.zl(float(cfg.get("max_zlecenie_zl") or 0)) if cfg.get("max_zlecenie_zl") else "bez limitu"),
        ("gotowka", granica_gotowki(wejscie, dostepne, cfg),
         "%s wolne (budżet %s - rezerwa %s%s)" % (R.zl(dostepne), R.zl(budzet), R.zl(rezerwa),
                                                    " - otwarte %s" % R.zl(otwarte) if otwarte else "")),
    ]
    if obrot:
        udz = float(cfg.get("max_udzial_w_obrocie_proc") or 0)
        if udz > 0:
            granice.append(("plynnosc", int(obrot * udz / 100.0 // wejscie),
                            "%s%% średniego obrotu %s z %d sesji" % (R.liczba(udz, 0), R.zl(obrot, 0), SESJE_OBROTU)))
    q = min(g[1] for g in granice)
    decyduje = [g[0] for g in granice if g[1] == q][0]
    out = {"qty": q, "decyduje": decyduje,
           "granice": [{"nazwa": n, "akcje": v, "opis": o} for n, v, o in granice],
           "dostepne": R.r2(dostepne), "wartosc": R.r2(q * wejscie)}
    if q > 0:
        out.update(koszty(q, wejscie, stop, cel, cfg))
    # ile cena musi wzrosnąć, by pokryć same prowizje (kupno + sprzedaż)
    pk = R.prowizja(max(q, 1) * wejscie, cfg)
    out["prog_prowizji"] = R.r2(wejscie + (pk + R.prowizja(max(q, 1) * wejscie, cfg)) / max(q, 1))
    return out


def sredni_obrot(sym, teraz_lok):
    """Średni dzienny obrót (cena x wolumen) z ostatnich 20 zamkniętych sesji."""
    ch = R.wykres(sym, "2mo", "1d")
    dni = []
    for b in ch["bars"]:
        d = R.do_warszawy(R.utc_z(b["t"])).date()
        if d > teraz_lok.date() or (d == teraz_lok.date() and teraz_lok.time() < R.DOGRYWKA_KONIEC):
            continue
        dni.append(b["c"] * b["v"])
    dni = dni[-SESJE_OBROTU:]
    return (sum(dni) / len(dni)) if dni else None


def swieza_cena(sciezka, sym, teraz):
    if not os.path.exists(sciezka):
        return None, None
    doc = R.czytaj_json(sciezka)
    w = (doc.get("ceny") or {}).get(sym)
    if not w or not w.get("czas"):
        return None, None
    czas = datetime.datetime.strptime(w["czas"], "%Y-%m-%dT%H:%M:%SZ")
    wiek = (teraz - czas).total_seconds() / 60.0
    return (float(w["cena"]), wiek) if 0 <= wiek <= SWIEZOSC_MIN else (None, wiek)


def otwarte_pozycje(sciezka, dzien):
    if not os.path.exists(sciezka):
        return 0.0
    doc = R.czytaj_json(sciezka)
    return sum(t["qty"] * t["entry"] for t in doc.get("transakcje", [])
               if t.get("status") == "otwarta" and t.get("date") == dzien)


# ---------------------------------------------------------------- komendy

def cmd_ustaw(a):
    doc = R.czytaj_json(a.config) if os.path.exists(a.config) else {}
    zmiany = []
    for flaga, klucz, typ, _ in USTAWIENIA:
        v = getattr(a, klucz)
        if v is None:
            continue
        if typ is str:
            R.parsuj_hhmm(v, flaga)
        elif v < 0:
            raise BudzetError("%s nie może być ujemne" % flaga)
        doc[klucz] = v
        zmiany.append(klucz)
    if a.zablokuj:
        doc["zablokowane"] = sorted(set(doc.get("zablokowane", [])) | {R.normalizuj(s) for s in a.zablokuj.split(",")})
        zmiany.append("zablokowane")
    if a.odblokuj:
        doc["zablokowane"] = sorted(set(doc.get("zablokowane", [])) - {R.normalizuj(s) for s in a.odblokuj.split(",")})
        zmiany.append("zablokowane")
    if zmiany:
        R.zapisz_json(a.config, doc)
    cfg = config(a.config)
    print("Ustawienia w %s%s:" % (a.config, " (zmienione: %s)" % ", ".join(zmiany) if zmiany else ""))
    for flaga, klucz, _, opis in USTAWIENIA:
        v = cfg.get(klucz)
        print("  %-27s %-10s %s" % (klucz, "-" if v is None else v, opis))
    print("  %-27s %s" % ("zablokowane", ", ".join(cfg.get("zablokowane") or []) or "-"))
    return 0


def cmd_oblicz(a):
    cfg = config(a.config)
    wymagane(cfg, a.config)
    if not os.path.exists(a.plan):
        raise BudzetError("brak planu %s: najpierw /gpw-wyjscie (wyjscie.py plan --zapisz)" % a.plan)
    plan = R.czytaj_json(a.plan)
    sym = plan["symbol"]
    teraz = R.parsuj_teraz(a.teraz)
    lok = R.do_warszawy(teraz)
    if plan.get("side", "buy") != "buy":
        raise BudzetError("tylko pozycje długie (kupno); plan mówi %s" % plan.get("side"))
    if plan["date"] != lok.date().isoformat():
        raise BudzetError("plan jest z %s, a dziś jest %s: zrób nowy plan w /gpw-wyjscie" % (plan["date"], lok.date()))
    if sym in (cfg.get("zablokowane") or []):
        raise BudzetError("%s jest na Twojej liście zablokowanych" % sym)
    stop, cel = float(plan["stop"]), float(plan["target"])
    uwagi = []
    if a.limit is not None:
        typ, wejscie, skad = "limit", float(a.limit if a.limit != "plan" else plan["entry"]), "limit"
    elif a.pcr:
        typ, wejscie, skad = "pcr", float(plan["entry"]), "wejście z planu"
        c, wiek = swieza_cena(a.ceny, sym, teraz)
        if c is not None and c > wejscie:
            wejscie, skad = c, "świeża cena z %s (%d min), wyższa niż w planie" % (a.ceny, round(wiek))
        elif c is None and wiek is not None:
            uwagi.append("Cena w %s ma %d min, więc nie jest użyta (limit %d min)." % (a.ceny, round(wiek), SWIEZOSC_MIN))
    else:
        typ, wejscie, skad = "limit", float(plan["entry"]), "limit na cenie wejścia z planu"
    if stop >= wejscie:
        raise BudzetError("stop %s nie jest pod wejściem %s" % (R.zl(stop), R.zl(wejscie)))
    if cel <= wejscie:
        raise BudzetError("cel %s nie jest nad wejściem %s: ruch już się wydarzył" % (R.zl(cel), R.zl(wejscie)))
    obrot = None
    if not a.bez_plynnosci and float(cfg.get("max_udzial_w_obrocie_proc") or 0) > 0:
        try:
            obrot = sredni_obrot(sym, lok)
        except R.RynekError as e:
            uwagi.append("Bez granicy płynności: %s." % e)
    otwarte = otwarte_pozycje(a.dziennik, plan["date"])
    w = rozmiar(wejscie, stop, cel, cfg, otwarte, obrot)
    q = w["qty"]
    odmowa = None
    if q <= 0:
        odmowa = "0 akcji: granica %s nie pozwala kupić ani jednej" % w["decyduje"]
    elif w["wartosc"] < float(cfg.get("min_zlecenie_zl") or 0):
        odmowa = "zlecenie %s jest poniżej Twojego minimum %s" % (R.zl(w["wartosc"]), R.zl(float(cfg["min_zlecenie_zl"])))
    elif w["rr_netto"] is None or w["rr_netto"] < float(cfg.get("min_reward_risk") or 0):
        odmowa = ("po prowizjach zysk do ryzyka to %s (minimum %s): na celu zostaje %s, a strata na stopie to %s"
                  % (R.liczba(w["rr_netto"] or 0), R.liczba(float(cfg["min_reward_risk"])),
                     R.zl(w["wynik_na_celu"]), R.zl(w["max_strata"])))
    doc = {"created_by": "gpw-budzet", "symbol": sym, "date": plan["date"], "side": "buy", "qty": q, "type": typ,
           "limit_price": R.r2(wejscie) if typ == "limit" else None, "entry_basis": skad, "entry": R.r2(wejscie),
           "stop": stop, "target": cel, "flat_by": plan.get("flat_by"), "setup": plan.get("setup"),
           "entry_time": plan.get("entry_time"), "currency": "PLN", "wartosc": w["wartosc"],
           "decyduje": w["decyduje"], "granice": w["granice"], "sredni_obrot": R.r2(obrot) if obrot else None,
           "prowizja_proc": cfg.get("prowizja_proc"), "prowizja_min_zl": cfg.get("prowizja_min_zl"),
           "prog_prowizji": w["prog_prowizji"]}
    for k in ("prowizja_kupno", "prowizja_stop", "prowizja_cel", "max_strata", "wynik_na_celu", "rr_netto"):
        doc[k] = w.get(k)
    if odmowa:
        doc["odmowa"] = odmowa
    if a.json:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
    else:
        wypisz(doc, uwagi)
    if odmowa:
        return 1
    if a.zapisz:
        R.zapisz_json(a.zapisz, doc)
        print("Zapisano %s. Dalej: /gpw-ryzyko sprawdzi je z Twoimi limitami." % a.zapisz)
    return 0


NAZWY = {"strata": "max strata", "pozycja": "pozycja", "zlecenie": "max zlecenie", "gotowka": "gotówka",
         "plynnosc": "płynność"}


def wypisz(z, uwagi=()):
    print("Budżet: %s, kupno, %s (%s)" % (z["symbol"], z["date"], z["entry_basis"]))
    print("  Wejście %s, stop %s, cel %s; ryzyko %s na akcję" % (
        R.zl(z["entry"]), R.zl(z["stop"]), R.zl(z["target"]), R.zl(z["entry"] - z["stop"])))
    print("  Prowizja %s%%, min %s" % (R.liczba(float(z["prowizja_proc"] or 0)), R.zl(float(z["prowizja_min_zl"] or 0))))
    for g in z["granice"]:
        print("  %-13s %6d  %s%s" % (NAZWY[g["nazwa"]], g["akcje"], g["opis"],
                                     "  <- decyduje" if g["nazwa"] == z["decyduje"] else ""))
    if z["qty"] > 0:
        print("  Ilość         %s za %s" % (akcje(z["qty"]), R.zl(z["wartosc"])))
        print("  Na stopie     strata %s = %s x %s + prowizje %s i %s" % (
            R.zl(z["max_strata"]), z["qty"], R.liczba(z["entry"] - z["stop"]),
            R.zl(z["prowizja_kupno"]), R.zl(z["prowizja_stop"])))
        print("  Na celu       wynik %s po prowizjach %s i %s; zysk:ryzyko po prowizjach %s" % (
            R.zl(z["wynik_na_celu"]), R.zl(z["prowizja_kupno"]), R.zl(z["prowizja_cel"]),
            R.liczba(z["rr_netto"]) if z["rr_netto"] is not None else "-"))
        print("  Próg prowizji %s: dopiero powyżej tej ceny sprzedaż pokrywa obie prowizje" % R.zl(z["prog_prowizji"]))
    for u in uwagi:
        print("Uwaga: " + u)
    if z.get("odmowa"):
        print("ODMOWA: %s. Nic nie zapisano." % z["odmowa"])
        print("Co możesz zrobić: dalszy cel albo bliższy stop w /gpw-wyjscie, niższa prowizja u brokera, "
              "albo odpuścić tę transakcję. Limitów nie zmieniam za Ciebie.")
        return
    print("Do wpisania u brokera (sam, ręcznie):")
    if z["type"] == "limit":
        print("  1. Kupno %s %s z limitem %s." % (akcje(z["qty"]), z["symbol"], R.zl(z["limit_price"])))
    else:
        print("  1. Kupno %s %s, zlecenie PCR (po cenie rynkowej): cena wykonania może być wyższa." % (
            akcje(z["qty"]), z["symbol"]))
    print("  2. Po wykonaniu: sprzedaż %s z limitem aktywacji (stop loss) %s." % (akcje(z["qty"]), R.zl(z["stop"])))
    print("  3. Cel %s: zlecenie z limitem, jeśli broker pozwala mieć je razem ze stopem (np. OCO);"
          " inaczej trzymaj stop u brokera, a cel pilnuj alertem (/gpw-alerty)." % R.zl(z["target"]))
    print("  4. Zamknij pozycję do %s, z zyskiem czy stratą." % (z.get("flat_by") or "16:45"))
    print("Stop to zlecenie, a nie gwarancja: przy luce albo szybkim rynku wykona się gorzej. Nic nie zostało złożone.")


def cmd_pokaz(a):
    if not os.path.exists(a.plik):
        raise BudzetError("brak %s: uruchom budzet.py oblicz --zapisz" % a.plik)
    z = R.czytaj_json(a.plik)
    if a.json:
        print(json.dumps(z, indent=2, ensure_ascii=False))
    else:
        wypisz(z)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Budżet i wielkość pozycji (gpw-budzet).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("ustaw", help="zapisz swoje limity w gpw/config.json")
    for flaga, klucz, typ, opis in USTAWIENIA:
        p.add_argument(flaga, dest=klucz, type=typ, help=opis)
    p.add_argument("--zablokuj", help="tickery, których nigdy nie handlujesz, po przecinku")
    p.add_argument("--odblokuj")
    p.add_argument("--config", default="gpw/config.json")
    p = sub.add_parser("oblicz", help="ile akcji kupić według planu")
    p.add_argument("--plan", default="gpw/plan.json")
    p.add_argument("--limit", nargs="?", const="plan", help="zlecenie z limitem (domyślnie na cenie wejścia z planu)")
    p.add_argument("--pcr", action="store_true", help="zlecenie PCR (po cenie rynkowej)")
    p.add_argument("--ceny", default="gpw/ceny.json")
    p.add_argument("--dziennik", default="gpw/dziennik.json")
    p.add_argument("--bez-plynnosci", action="store_true", help="bez granicy płynności (bez sieci)")
    p.add_argument("--teraz")
    p.add_argument("--offline", metavar="PLIK")
    p.add_argument("--nagraj", metavar="PLIK")
    p.add_argument("--config", default="gpw/config.json")
    p.add_argument("--zapisz", nargs="?", const="gpw/zlecenie.json", metavar="PLIK")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("pokaz", help="pokaż zapisane zlecenie")
    p.add_argument("--plik", default="gpw/zlecenie.json")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    if getattr(a, "pcr", False) and a.limit is not None:
        print("budzet.py: wybierz --limit albo --pcr, nie oba", file=sys.stderr)
        return 1
    try:
        if getattr(a, "offline", None):
            R.odtwarzaj(a.offline)
        elif getattr(a, "nagraj", None):
            R.nagrywaj()
        kod = {"ustaw": cmd_ustaw, "oblicz": cmd_oblicz, "pokaz": cmd_pokaz}[a.cmd](a)
        if getattr(a, "nagraj", None):
            R.zapisz_nagranie(a.nagraj)
        return kod
    except (R.RynekError, BudzetError, ValueError) as e:
        print("budzet.py: %s" % e, file=sys.stderr)
        return 1
    finally:
        R.resetuj_offline()


if __name__ == "__main__":
    sys.exit(main())

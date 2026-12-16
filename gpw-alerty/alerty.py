#!/usr/bin/env python3
"""Alerty (gpw-alerty): dzwoni, gdy cena dotknie stopu, celu albo poziomu,
gdy minie godzina zamknięcia pozycji albo gdy zaczyna się sesja GPW. Każdy
alert dzwoni raz dziennie. Zapisuje gpw/ceny.json dla budżetu i ryzyka.
Alert to informacja, nigdy zlecenie.

    python3 alerty.py zegar                                 # faza sesji GPW teraz
    python3 alerty.py dodaj --z-planu                       # stop, cel i "zamknij do" z gpw/plan.json
    python3 alerty.py dodaj --symbol PKN --ponizej 113.80
    python3 alerty.py dodaj --symbol PKN --powyzej 116
    python3 alerty.py dodaj --symbol KGH --proc 3            # ruch o 3% od wczorajszego zamknięcia
    python3 alerty.py dodaj --o 16:45 --etykieta "zamknij pozycje"
    python3 alerty.py dodaj --dzwonek                       # początek notowań ciągłych o 9:00
    python3 alerty.py sprawdz                               # kod 0 = coś zadzwoniło
    python3 alerty.py cena PKN CDR --zapisz                 # -> gpw/ceny.json
    python3 alerty.py lista | reset ID | usun ID

Cena: wykres 5-minutowy Yahoo (darmowy, nieoficjalny, opóźniony). Stop i
poziomy "poniżej" sprawdza na minimum każdej zamkniętej świecy od chwili
dodania alertu (przy planie: od godziny wejścia), cel i "powyżej" na
maksimum. Dotknięcie między dwoma sprawdzeniami też jest wykryte.
"""

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rynek as R  # noqa: E402

CENOWE = ("stop", "cel", "ponizej", "powyzej")
W_DOL = ("stop", "ponizej")


class AlertyError(Exception):
    pass


# ---------------------------------------------------------------- dane

def notowanie(sym, teraz):
    """Ostatnia cena do chwili teraz i dzisiejsze świece (zamknięte)."""
    ch = R.wykres(sym, "1d", "5m")
    lok = R.do_warszawy(teraz)
    swiece = R.swiece_sesji(ch["bars"], lok.date())
    zamkniete = [b for _, b in sorted(swiece.items()) if b["end"] <= lok]
    cena, czas = None, None
    mt, mp = ch["meta"].get("regularMarketTime"), ch["meta"].get("regularMarketPrice")
    if mt and mp and R.utc_z(mt) <= teraz and R.do_warszawy(R.utc_z(mt)).date() == lok.date():
        cena, czas = float(mp), R.utc_z(mt)
    if zamkniete and (czas is None or R.z_warszawy(zamkniete[-1]["end"]) > czas):
        cena, czas = zamkniete[-1]["c"], R.z_warszawy(zamkniete[-1]["end"])
    return {"symbol": ch["symbol"], "cena": cena, "czas": czas, "swiece": zamkniete,
            "poprzednie": ch["prev_close"]}


# ---------------------------------------------------------------- reguły

def czytaj_reguly(sciezka):
    return R.czytaj_json(sciezka).get("rules", []) if os.path.exists(sciezka) else []


def opis(r):
    t = r["type"]
    if t in CENOWE:
        nazwa = {"stop": "stop", "cel": "cel", "ponizej": "poniżej", "powyzej": "powyżej"}[t]
        s = "%s %s %s" % (r["symbol"], nazwa, R.zl(r["price"]))
    elif t == "proc":
        kier = {"gora": " w górę", "dol": " w dół"}.get(r.get("kierunek"), "")
        s = "%s ruch o %s%s od wczorajszego zamknięcia" % (r["symbol"], R.proc(r["pct"], False, 1), kier)
    elif t == "godzina":
        s = "o %s: %s" % (r["at"], r.get("label") or "przypomnienie")
    else:
        s = "dzwonek: początek notowań ciągłych o 9:00"
    if r.get("date"):
        s += " (tylko %s%s)" % (r["date"], ", od %s" % r["od"] if r.get("od") else "")
    elif r.get("od"):
        s += " (od %s)" % r["od"]
    return s


def dodaj_regule(reguly, r):
    reguly[:] = [x for x in reguly if x["id"] != r["id"]] + [r]
    return r


def slug(*czesci):
    return re.sub(r"[^a-z0-9.]+", "-", "-".join(str(c) for c in czesci if c is not None).lower()).strip("-")


def cmd_dodaj(a):
    teraz = R.parsuj_teraz(a.teraz)
    lok = R.do_warszawy(teraz)
    reguly = czytaj_reguly(a.alerty)
    nowe = []
    od_teraz = lok.strftime("%H:%M")
    if a.z_planu:
        if not os.path.exists(a.z_planu):
            raise AlertyError("brak planu %s: najpierw /gpw-wyjscie" % a.z_planu)
        p = R.czytaj_json(a.z_planu)
        s, d, od = p["symbol"], p["date"], p.get("entry_time")
        nowe.append(dodaj_regule(reguly, {"id": slug(s, "plan-stop"), "symbol": s, "type": "stop", "price": p["stop"],
                                          "date": d, "od": od, "note": "stop z planu: %s" % p.get("stop_rule")}))
        nowe.append(dodaj_regule(reguly, {"id": slug(s, "plan-cel"), "symbol": s, "type": "cel", "price": p["target"],
                                          "date": d, "od": od, "note": "cel z planu: %s" % p.get("target_rule")}))
        nowe.append(dodaj_regule(reguly, {"id": slug(s, "zamknij-do"), "symbol": s, "type": "godzina",
                                          "at": p.get("flat_by") or "16:45", "date": d,
                                          "label": "zamknij pozycję %s, z zyskiem czy stratą" % s}))
    ceny = [(k, getattr(a, k)) for k in CENOWE if getattr(a, k) is not None]
    if len(ceny) > 1:
        raise AlertyError("jeden poziom na raz: --stop, --cel, --ponizej albo --powyzej")
    if ceny or a.proc is not None:
        if not a.symbol:
            raise AlertyError("alert cenowy potrzebuje --symbol")
        s = R.normalizuj(a.symbol)
        if ceny:
            t, v = ceny[0]
            if v <= 0:
                raise AlertyError("cena musi być powyżej 0")
            nowe.append(dodaj_regule(reguly, {"id": slug(s, t, v), "symbol": s, "type": t, "price": v, "date": a.data,
                                              "od": a.od or (od_teraz if not a.data or a.data == str(lok.date()) else None)}))
        else:
            if a.proc <= 0:
                raise AlertyError("--proc musi być powyżej 0")
            nowe.append(dodaj_regule(reguly, {"id": slug(s, "proc", a.proc, a.kierunek), "symbol": s, "type": "proc",
                                              "pct": a.proc, "kierunek": a.kierunek, "date": a.data}))
    if a.o:
        R.parsuj_hhmm(a.o, "--o")
        sym = R.normalizuj(a.symbol) if a.symbol else None
        nowe.append(dodaj_regule(reguly, {"id": slug(sym, "godzina", a.o), "symbol": sym, "type": "godzina", "at": a.o,
                                          "label": a.etykieta or "przypomnienie", "date": a.data}))
    if a.dzwonek:
        nowe.append(dodaj_regule(reguly, {"id": "dzwonek", "type": "dzwonek"}))
    if not nowe:
        raise AlertyError("nic do dodania: podaj --z-planu, --symbol z poziomem, --proc, --o albo --dzwonek")
    R.zapisz_json(a.alerty, {"rules": reguly})
    for r in nowe:
        print("Dodano %-22s %s" % (r["id"], opis(r)))
    print("Reguł w %s: %d. Sprawdzaj: alerty.py sprawdz (co kilka minut, np. /loop 5m)." % (a.alerty, len(reguly)))
    return 0


# ---------------------------------------------------------------- sprawdzanie

def ocen(r, n, lok, dzien):
    """Czysta funkcja: (dzwoni, komunikat) dla jednej reguły."""
    t = r["type"]
    jest, _ = R.dzien_sesji(lok.date())
    if t == "dzwonek":
        if jest and lok.time() >= R.OTWARCIE and lok.time() < R.DOGRYWKA_KONIEC:
            return True, "Sesja GPW trwa: notowania ciągłe od 9:00 (teraz %s)." % R.gg(lok.time())
        return False, None
    if t == "godzina":
        at = R.parsuj_hhmm(r["at"], "at")
        if jest and lok.time() >= at:
            msg = "Jest %s (alert na %s): %s." % (R.gg(lok.time()), r["at"], r.get("label") or "przypomnienie")
            if "zamknij" in (r.get("label") or "") and r.get("symbol"):
                msg += (" Jeśli %s jest jeszcze otwarte, sprzedaj je u brokera i zapisz: "
                        "ryzyko.py zamknij %s --cena X. Notowania ciągłe kończą się o 16:50." % (r["symbol"], r["symbol"]))
            return True, msg
        return False, None
    if n is None or n.get("cena") is None:
        return False, None
    if t == "proc":
        if not n.get("poprzednie"):
            return False, None
        zm = 100.0 * (n["cena"] / n["poprzednie"] - 1)
        kier = r.get("kierunek")
        if abs(zm) >= r["pct"] and (kier is None or (kier == "gora") == (zm > 0)):
            return True, "%s %s od wczorajszego zamknięcia %s: teraz %s." % (
                r["symbol"], R.proc(zm, True, 2), R.zl(n["poprzednie"]), R.zl(n["cena"]))
        return False, None
    od = R.parsuj_hhmm(r["od"], "od") if r.get("od") else R.OTWARCIE
    poziom = float(r["price"])
    for b in n["swiece"]:
        if b["end"].time() <= od:
            continue
        if (t in W_DOL and b["l"] <= poziom) or (t not in W_DOL and b["h"] >= poziom):
            ekstr = b["l"] if t in W_DOL else b["h"]
            nazwa = {"stop": "STOP", "cel": "CEL", "ponizej": "poniżej", "powyzej": "powyżej"}[t]
            msg = "%s %s %s: świeca %s doszła do %s (teraz %s)." % (
                r["symbol"], nazwa, R.zl(poziom), R.gg(b["local"].time()), R.zl(ekstr), R.zl(n["cena"]))
            if t == "stop":
                msg += (" Jeśli stop leży u brokera, pozycja prawdopodobnie jest już sprzedana: sprawdź rachunek "
                        "i zapisz wynik (ryzyko.py zamknij %s --cena X)." % r["symbol"])
            elif t == "cel":
                msg += (" Cel z planu: jeśli nie masz zlecenia z limitem na cel, decyzja o sprzedaży jest Twoja; "
                        "zapisz ją przez ryzyko.py zamknij %s --cena X." % r["symbol"])
            return True, msg
    return False, None


def cmd_sprawdz(a):
    teraz = R.parsuj_teraz(a.teraz)
    lok = R.do_warszawy(teraz)
    dzien = lok.date().isoformat()
    reguly = [r for r in czytaj_reguly(a.alerty) if not r.get("date") or r["date"] == dzien]
    stan = R.czytaj_json(a.stan) if os.path.exists(a.stan) else {}
    zadzwonily = stan.get("rang", {})
    faza, opis_fazy = R.faza_sesji(lok)
    print("GPW %s (czas warszawski): %s." % (lok.strftime("%Y-%m-%d %H:%M"), opis_fazy))
    if not reguly:
        print("Brak reguł na dziś w %s." % a.alerty)
        return 1
    notowania, bledy = {}, []
    if faza != "brak_sesji" and faza != "przed":
        for s in sorted({r["symbol"] for r in reguly if r["type"] in CENOWE + ("proc",)}):
            try:
                notowania[s] = notowanie(s, teraz)
            except R.RynekError as e:
                bledy.append("%s: %s" % (s, e))
    dzwoni = []
    for r in reguly:
        if zadzwonily.get(r["id"], {}).get("date") == dzien:
            continue
        tak, msg = ocen(r, notowania.get(r.get("symbol")), lok, dzien)
        if tak:
            dzwoni.append((r, msg))
            zadzwonily[r["id"]] = {"date": dzien, "czas": R.iso(teraz), "msg": msg}
    for r, msg in dzwoni:
        print("ALERT " + msg)
    if not dzwoni:
        ceny = ", ".join("%s %s (%s)" % (s, R.zl(n["cena"]), R.gg(R.do_warszawy(n["czas"]).time()))
                         for s, n in sorted(notowania.items()) if n.get("cena") is not None)
        print("Nic nie zadzwoniło. Reguł na dziś: %d%s." % (len(reguly), "; " + ceny if ceny else ""))
    for b in bledy:
        print("Uwaga: brak ceny dla " + b)
    if notowania:
        print("Ceny z Yahoo są darmowe, nieoficjalne i opóźnione. Alert to informacja, nie zlecenie.")
    if dzwoni and not a.bez_zapisu:
        R.zapisz_json(a.stan, {"rang": zadzwonily})
    if notowania and a.zapisz_ceny:
        zapisz_ceny(a.ceny, notowania, teraz)
    return 0 if dzwoni else 1


def zapisz_ceny(sciezka, notowania, teraz):
    doc = R.czytaj_json(sciezka) if os.path.exists(sciezka) else {}
    ceny = doc.get("ceny", {})
    for s, n in notowania.items():
        if n.get("cena") is not None:
            ceny[s] = {"cena": n["cena"], "czas": R.iso(n["czas"]), "poprzednie_zamkniecie": n.get("poprzednie")}
    R.zapisz_json(sciezka, {"as_of": R.iso(teraz), "ceny": ceny, "zrodlo": "Yahoo, świece 5-minutowe, opóźnione"})


def cmd_cena(a):
    teraz = R.parsuj_teraz(a.teraz)
    notowania = {}
    for s in a.symbole:
        n = notowanie(R.normalizuj(s), teraz)
        if n["cena"] is None:
            print("%-5s brak dzisiejszej ceny (przed sesją albo bez transakcji)" % n["symbol"])
            continue
        notowania[n["symbol"]] = n
        zm = " (%s od wczoraj %s)" % (R.proc(100.0 * (n["cena"] / n["poprzednie"] - 1)), R.zl(n["poprzednie"])) \
            if n.get("poprzednie") else ""
        print("%-5s %s o %s%s" % (n["symbol"], R.zl(n["cena"]), R.gg(R.do_warszawy(n["czas"]).time()), zm))
    if notowania and a.zapisz:
        zapisz_ceny(a.ceny, notowania, teraz)
        print("Zapisano %s." % a.ceny)
    print("Ceny z Yahoo są darmowe, nieoficjalne i opóźnione. U brokera cena może być inna.")
    return 0 if notowania else 1


def cmd_zegar(a):
    lok = R.do_warszawy(R.parsuj_teraz(a.teraz))
    faza, opis_fazy = R.faza_sesji(lok)
    print("GPW %s: %s." % (lok.strftime("%Y-%m-%d %H:%M"), opis_fazy))
    jest, powod = R.dzien_sesji(lok.date())
    if faza in ("brak_sesji", "po") or (faza == "dogrywka"):
        nast = R.nastepna_sesja(lok.date())
        print("Następna sesja: %s, notowania ciągłe od 9:00." % nast)
    elif faza in ("przed", "aukcja_otwarcia"):
        print("Dziś sesja: notowania ciągłe 9:00-16:50, aukcja zamknięcia 17:00, dogrywka do 17:05.")
    return 0 if faza == "ciagle" else 1


def cmd_lista(a):
    reguly = czytaj_reguly(a.alerty)
    stan = (R.czytaj_json(a.stan) if os.path.exists(a.stan) else {}).get("rang", {})
    if not reguly:
        print("Brak reguł w %s." % a.alerty)
        return 1
    for r in reguly:
        z = stan.get(r["id"])
        print("%-22s %s%s" % (r["id"], opis(r), "  [zadzwonił %s]" % z["date"] if z else ""))
    return 0


def cmd_reset(a, usun=False):
    reguly = czytaj_reguly(a.alerty)
    if a.id not in {r["id"] for r in reguly}:
        raise AlertyError("nie ma reguły %s (zobacz: alerty.py lista)" % a.id)
    stan = R.czytaj_json(a.stan) if os.path.exists(a.stan) else {"rang": {}}
    stan.get("rang", {}).pop(a.id, None)
    R.zapisz_json(a.stan, stan)
    if usun:
        R.zapisz_json(a.alerty, {"rules": [r for r in reguly if r["id"] != a.id]})
        print("Usunięto %s." % a.id)
    else:
        print("%s znowu czeka i może zadzwonić ponownie." % a.id)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Alerty cenowe i zegar GPW (gpw-alerty).")
    sub = ap.add_subparsers(dest="cmd")

    def wspolne(p):
        p.add_argument("--alerty", default="gpw/alerty.json")
        p.add_argument("--stan", default="gpw/stan/alerty.json")
        p.add_argument("--teraz")

    p = sub.add_parser("zegar", help="faza sesji GPW")
    p.add_argument("--teraz")
    p = sub.add_parser("dodaj", help="dodaj alert")
    wspolne(p)
    p.add_argument("--z-planu", nargs="?", const="gpw/plan.json", metavar="PLIK")
    p.add_argument("--symbol")
    for k in CENOWE:
        p.add_argument("--" + k, type=float)
    p.add_argument("--proc", type=float)
    p.add_argument("--kierunek", choices=["gora", "dol"])
    p.add_argument("--o", help="godzina HH:MM")
    p.add_argument("--etykieta")
    p.add_argument("--dzwonek", action="store_true")
    p.add_argument("--data", help="tylko w ten dzień RRRR-MM-DD")
    p.add_argument("--od", help="licz świece od HH:MM")
    p = sub.add_parser("sprawdz", help="sprawdź reguły")
    wspolne(p)
    p.add_argument("--ceny", default="gpw/ceny.json")
    p.add_argument("--zapisz-ceny", action="store_true", help="zapisz pobrane ceny w gpw/ceny.json")
    p.add_argument("--bez-zapisu", action="store_true")
    p.add_argument("--offline", metavar="PLIK")
    p = sub.add_parser("cena", help="ostatnia cena")
    p.add_argument("symbole", nargs="+")
    p.add_argument("--ceny", default="gpw/ceny.json")
    p.add_argument("--zapisz", action="store_true")
    p.add_argument("--teraz")
    p.add_argument("--offline", metavar="PLIK")
    p = sub.add_parser("lista", help="pokaż reguły")
    wspolne(p)
    for nazwa in ("reset", "usun"):
        p = sub.add_parser(nazwa, help="uzbrój ponownie" if nazwa == "reset" else "usuń regułę")
        wspolne(p)
        p.add_argument("id")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        if getattr(a, "offline", None):
            R.odtwarzaj(a.offline)
        return {"zegar": cmd_zegar, "dodaj": cmd_dodaj, "sprawdz": cmd_sprawdz, "cena": cmd_cena, "lista": cmd_lista,
                "reset": cmd_reset, "usun": lambda x: cmd_reset(x, usun=True)}[a.cmd](a)
    except (R.RynekError, AlertyError) as e:
        print("alerty.py: %s" % e, file=sys.stderr)
        return 1
    finally:
        R.resetuj_offline()


if __name__ == "__main__":
    sys.exit(main())

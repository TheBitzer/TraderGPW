#!/usr/bin/env python3
"""Wyniki (gpw-wyniki): wyniki kwartalne spółki z GPW/NewConnect z Yahoo
Finance, zmiana rok do roku, C/Z i C/WK oraz najpóźniejszy termin
następnego raportu okresowego. Tylko liczby ze sprawozdań; żadnych prognoz.

    python3 wyniki.py pokaz CDR                     # ostatnie kwartały CD Projektu
    python3 wyniki.py pokaz PKN --json
    python3 wyniki.py lista --watchlista            # spółki z gpw/watchlista.json, po jednej linii
    python3 wyniki.py lista --symbole PKN,CDR,KGH --zapisz

Źródło: nieoficjalne zapytanie Yahoo fundamentals-timeseries (ok. 5 ostatnich
kwartałów i 4 lata). Yahoo dopisuje raporty z opóźnieniem: gdy termin
następnego raportu już minął, narzędzie mówi, że dane mogą być nieaktualne.

Terminy (najpóźniejsze, według przepisów; dokładne daty spółka podaje w
raporcie bieżącym na początku roku):
  rynek główny GPW  I kw. i III kw.: 60 dni po kwartale; półrocze: 3 miesiące;
                    rok: 4 miesiące (za IV kw. raport kwartalny w 60 dni,
                    chyba że raport roczny wyjdzie w 80 dni)
  NewConnect        każdy kwartał: 45 dni po kwartale; rok: 5 miesięcy
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rynek as R  # noqa: E402

POLA = [  # klucz, typy Yahoo (pierwszy niepusty), etykieta
    ("przychody", ("quarterlyOperatingRevenue", "quarterlyTotalRevenue"), "Przychody"),
    ("zysk_operacyjny", ("quarterlyOperatingIncome",), "Zysk operacyjny"),
    ("ebitda", ("quarterlyNormalizedEBITDA", "quarterlyEBITDA"), "EBITDA"),
    ("zysk_netto", ("quarterlyNetIncomeCommonStockholders", "quarterlyNetIncome"), "Zysk netto"),
    ("przeplywy", ("quarterlyOperatingCashFlow",), "Przepływy operacyjne"),
    ("gotowka", ("quarterlyCashAndCashEquivalents",), "Gotówka"),
    ("dlug", ("quarterlyTotalDebt",), "Dług"),
    ("kapital", ("quarterlyStockholdersEquity",), "Kapitał własny"),
    ("akcje", ("quarterlyOrdinarySharesNumber",), "Liczba akcji"),
]
ROCZNE = ("annualNetIncome", "annualOperatingRevenue", "trailingNetIncome")
OKRES = (1577836800, 1893456000)   # 2020-01-01 .. 2030-01-01: stała ścieżka zapytania


class WynikiError(Exception):
    pass


def sciezka(sym):
    typy = [t for _, ts, _ in POLA for t in ts] + list(ROCZNE)
    return "/ws/fundamentals-timeseries/v1/finance/timeseries/%s?type=%s&period1=%d&period2=%d" % (
        R.yahoo(sym), ",".join(typy), OKRES[0], OKRES[1])


def parsuj(tekst, sym):
    """Odpowiedź Yahoo -> {typ: {data: wartość}}."""
    try:
        wyniki = json.loads(tekst)["timeseries"]["result"] or []
    except (ValueError, KeyError, TypeError):
        raise WynikiError("Yahoo zwróciło coś nieoczekiwanego dla wyników %s" % sym)
    out = {}
    for r in wyniki:
        typ = ((r.get("meta") or {}).get("type") or [None])[0]
        for x in r.get(typ) or []:
            if x and x.get("reportedValue") and x.get("asOfDate"):
                out.setdefault(typ, {})[x["asOfDate"]] = float(x["reportedValue"]["raw"])
    return out


def rynek_z_meta(meta):
    for tok in str(meta.get("shortName") or "").split():
        if tok == "C.XNCO":
            return "NC"
        if tok == "C.XWAR":
            return "GPW"
    return "GPW"


# ---------------------------------------------------------------- terminy

def koniec_kwartalu(d):
    m = ((d.month - 1) // 3 + 1) * 3
    nast = datetime.date(d.year + (m == 12), m % 12 + 1, 1)
    return nast - datetime.timedelta(days=1)


def nastepny_kwartal(koniec):
    return koniec_kwartalu(koniec + datetime.timedelta(days=1))


def dodaj_miesiace(koniec_miesiaca, n):
    """Ostatni dzień miesiąca n miesięcy po danym końcu miesiąca (30.06 + 3 = 30.09)."""
    m = koniec_miesiaca.month - 1 + n + 1
    pierwszy = datetime.date(koniec_miesiaca.year + m // 12, m % 12 + 1, 1)
    return pierwszy - datetime.timedelta(days=1)


def termin(koniec, rynek):
    """Najpóźniejszy termin raportu za okres kończący się w dniu koniec: (data, opis)."""
    if rynek == "NC":
        if koniec.month == 12:
            return koniec + datetime.timedelta(days=45), "raport za IV kwartał (45 dni); roczny do %s" % (
                dodaj_miesiace(koniec, 5))
        return koniec + datetime.timedelta(days=45), "raport kwartalny (45 dni po kwartale)"
    if koniec.month == 6:
        return dodaj_miesiace(koniec, 3), "raport półroczny (3 miesiące po półroczu)"
    if koniec.month == 12:
        return koniec + datetime.timedelta(days=60), "raport za IV kwartał (60 dni) albo roczny do %s" % (
            dodaj_miesiace(koniec, 4))
    return koniec + datetime.timedelta(days=60), "raport kwartalny (60 dni po kwartale)"


# ---------------------------------------------------------------- analiza

def analiza(dane, cena, rynek, dzis):
    """Czysta funkcja: kwartały, zmiany, wskaźniki, terminy i uwagi."""
    pola = {}
    for klucz, typy, _ in POLA:
        for t in typy:
            if dane.get(t):
                pola[klucz] = dane[t]
                break
        else:
            pola[klucz] = {}
    daty = sorted({d for k in ("przychody", "zysk_netto", "zysk_operacyjny") for d in pola[k]})
    if not daty:
        raise WynikiError("Yahoo nie ma wyników kwartalnych tej spółki")
    kw = [{"koniec": d, **{k: pola[k].get(d) for k, _, _ in POLA}} for d in daty]
    ost = kw[-1]
    rok_temu = (datetime.date.fromisoformat(ost["koniec"]) - datetime.timedelta(days=365))
    porown = [k for k in kw if abs((datetime.date.fromisoformat(k["koniec"]) - rok_temu).days) <= 5]
    rr = {}
    if porown:
        p = porown[0]
        for k in ("przychody", "zysk_operacyjny", "ebitda", "zysk_netto"):
            if ost.get(k) is not None and p.get(k) not in (None, 0):
                rr[k] = round(100.0 * (ost[k] - p[k]) / abs(p[k]), 1)
    # zysk netto z 12 miesięcy
    ttm, skad = None, None
    t = dane.get("trailingNetIncome") or {}
    if ost["koniec"] in t:
        ttm, skad = t[ost["koniec"]], "dane Yahoo"
    elif len(kw) >= 4 and all(k.get("zysk_netto") is not None for k in kw[-4:]):
        ttm, skad = sum(k["zysk_netto"] for k in kw[-4:]), "suma 4 ostatnich kwartałów"
    akcje = next((k["akcje"] for k in reversed(kw) if k.get("akcje")), None)
    kapital = next((k["kapital"] for k in reversed(kw) if k.get("kapital")), None)
    wsk = {"zysk_12m": ttm, "zysk_12m_zrodlo": skad, "akcje": akcje, "cena": cena}
    if cena and akcje:
        wsk["kapitalizacja"] = cena * akcje
        if ttm is not None:
            wsk["zysk_na_akcje"] = ttm / akcje
            wsk["cz"] = round(cena * akcje / ttm, 1) if ttm > 0 else None
        if kapital:
            wsk["cwk"] = round(cena * akcje / kapital, 2) if kapital > 0 else None
    # terminy
    koniec = datetime.date.fromisoformat(ost["koniec"])
    nast = nastepny_kwartal(koniec)
    t_nast, opis_nast = termin(nast, rynek)
    t_ost, _ = termin(koniec, rynek)
    uwagi = []
    if dzis > t_nast:
        uwagi.append("Termin raportu za okres do %s minął %s, a Yahoo go jeszcze nie ma: dane mogą być nieaktualne. "
                     "Sprawdź raport na stronie spółki albo w ESPI/EBI." % (nast, t_nast))
    elif 0 <= (t_nast - dzis).days <= 14:
        uwagi.append("Raport za okres do %s najpóźniej %s, czyli w ciągu %d dni: w dzień raportu kurs może skakać "
                     "(luka na otwarciu, wstrzymane stopy). Sprawdź dokładną datę w ESPI/EBI." % (
                         nast, t_nast, (t_nast - dzis).days))
    if ost.get("zysk_netto") is not None and ost["zysk_netto"] < 0:
        uwagi.append("Ostatni kwartał ze stratą netto.")
    if ost.get("przeplywy") is not None and ost["przeplywy"] < 0:
        uwagi.append("Ujemne przepływy operacyjne w ostatnim kwartale.")
    if ttm is not None and ttm <= 0:
        uwagi.append("Strata z 12 miesięcy: C/Z nie ma sensu.")
    roczne = {d: v for d, v in sorted((dane.get("annualNetIncome") or {}).items())}
    return {"kwartaly": kw, "ostatni": ost["koniec"], "rr": rr, "porownanie": porown[0]["koniec"] if porown else None,
            "wskazniki": wsk, "roczny_zysk_netto": roczne, "nastepny_okres": str(nast), "termin": str(t_nast),
            "termin_opis": opis_nast, "termin_ostatniego": str(t_ost), "uwagi": uwagi}


# ---------------------------------------------------------------- wydruk

def kwota(x):
    """1 234 567 890 -> '1,23 mld zł'."""
    if x is None:
        return "-"
    a = abs(x)
    for prog, nazwa in ((1e9, "mld"), (1e6, "mln"), (1e3, "tys.")):
        if a >= prog:
            return "%s %s zł" % (R.liczba(x / prog, 2), nazwa)
    return R.zl(x)


def kwartal(data):
    d = datetime.date.fromisoformat(data)
    return "%s kw. %d" % (("I", "II", "III", "IV")[(d.month - 1) // 3], d.year)


def pobierz(sym, dzis):
    sym = R.normalizuj(sym)
    dane = parsuj(R.yahoo_get(sciezka(sym)), sym)
    cena, rynek = None, "GPW"
    try:
        ch = R.wykres(sym, "5d", "1d")
        cena = ch["meta"].get("regularMarketPrice")
        rynek = rynek_z_meta(ch["meta"])
    except R.RynekError:
        pass
    a = analiza(dane, cena, rynek, dzis)
    a.update(symbol=sym, rynek=rynek, waluta="PLN", zrodlo="Yahoo fundamentals-timeseries (nieoficjalne)")
    return a


def wypisz(a):
    w = a["wskazniki"]
    print("%s (%s): wyniki kwartalne z Yahoo, ostatni %s (koniec %s)" % (
        a["symbol"], "NewConnect" if a["rynek"] == "NC" else "rynek główny GPW", kwartal(a["ostatni"]), a["ostatni"]))
    kw = a["kwartaly"][-5:]
    print("  %-22s" % "" + "".join("%16s" % kwartal(k["koniec"]) for k in kw) + "%10s" % "r/r")
    for klucz, _, etyk in POLA:
        if klucz == "akcje" or all(k.get(klucz) is None for k in kw):
            continue
        rr = a["rr"].get(klucz)
        print("  %-22s" % etyk + "".join("%16s" % kwota(k.get(klucz)) for k in kw) +
              "%10s" % (R.proc(rr, True, 1) if rr is not None else ""))
    o = kw[-1]
    if o.get("przychody") and o.get("zysk_netto") is not None:
        print("  Marża netto ostatniego kwartału: %s" % R.proc(100.0 * o["zysk_netto"] / o["przychody"], False, 1))
    if w.get("zysk_12m") is not None:
        print("  Zysk netto z 12 miesięcy: %s (%s)" % (kwota(w["zysk_12m"]), w["zysk_12m_zrodlo"]))
    if w.get("cena"):
        cz = R.liczba(w["cz"], 1) if w.get("cz") else "brak (strata)" if w.get("zysk_12m") is not None else "-"
        print("  Kurs %s, kapitalizacja %s, C/Z %s, C/WK %s" % (
            R.zl(w["cena"]), kwota(w.get("kapitalizacja")), cz,
            R.liczba(w["cwk"]) if w.get("cwk") else "-"))
    if a["roczny_zysk_netto"]:
        print("  Zysk netto roczny: " + ", ".join("%s %s" % (d[:4], kwota(v)) for d, v in a["roczny_zysk_netto"].items()))
    print("  Następny raport: okres do %s, najpóźniej %s, %s." % (a["nastepny_okres"], a["termin"], a["termin_opis"]))
    for u in a["uwagi"]:
        print("  Uwaga: " + u)
    print("Dane z Yahoo są nieoficjalne i mogą odbiegać od sprawozdania; r/r to porównanie z tym samym kwartałem "
          "rok wcześniej. To liczby z przeszłości, nie prognoza kursu.")


def cmd_pokaz(a):
    dzis = R.do_warszawy(R.parsuj_teraz(a.teraz)).date()
    w = pobierz(a.symbol, dzis)
    if a.json:
        print(json.dumps(w, indent=2, ensure_ascii=False))
    else:
        wypisz(w)
    if a.zapisz:
        doc = R.czytaj_json(a.zapisz) if os.path.exists(a.zapisz) else {}
        doc.setdefault("spolki", {})[w["symbol"]] = w
        doc["as_of"] = str(dzis)
        R.zapisz_json(a.zapisz, doc)
    return 0


def cmd_lista(a):
    dzis = R.do_warszawy(R.parsuj_teraz(a.teraz)).date()
    if a.symbole:
        syms = [s for s in a.symbole.split(",") if s.strip()]
    else:
        if not os.path.exists(a.watchlista):
            raise WynikiError("brak %s: podaj --symbole albo uruchom /gpw-skaner" % a.watchlista)
        syms = [h["symbol"] for h in R.czytaj_json(a.watchlista).get("hits", [])]
    if not syms:
        raise WynikiError("pusta lista spółek")
    doc, bledy = {}, []
    print("%-5s %-9s %14s %9s %9s %8s  %s" % ("", "ostatni", "zysk netto", "r/r", "C/Z", "C/WK", "następny raport"))
    for s in syms:
        try:
            w = pobierz(s, dzis)
        except (R.RynekError, WynikiError) as e:
            bledy.append("%s: %s" % (R.normalizuj(s) if R.TICKER.match(s.strip().upper()) else s, e))
            continue
        doc[w["symbol"]] = w
        rr = w["rr"].get("zysk_netto")
        flaga = ""
        if any(u.startswith("Termin raportu") for u in w["uwagi"]):
            flaga = "  dane nieaktualne?"
        elif any(u.startswith("Raport za okres") for u in w["uwagi"]):
            flaga = "  RAPORT WKRÓTCE"
        print("%-5s %-9s %14s %9s %9s %8s  %s%s" % (
            w["symbol"], w["ostatni"][:7], kwota(w["kwartaly"][-1].get("zysk_netto")),
            R.proc(rr, True, 1) if rr is not None else "-",
            R.liczba(w["wskazniki"]["cz"], 1) if w["wskazniki"].get("cz") else "-",
            R.liczba(w["wskazniki"]["cwk"]) if w["wskazniki"].get("cwk") else "-", w["termin"], flaga))
    for b in bledy:
        print("Brak wyników: " + b)
    if a.zapisz and doc:
        R.zapisz_json(a.zapisz, {"as_of": str(dzis), "spolki": doc})
        print("Zapisano %s." % a.zapisz)
    print("Terminy to najpóźniejsze daty z przepisów, nie zapowiedzi spółek. Dane Yahoo, nieoficjalne.")
    return 0 if doc else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Wyniki kwartalne spółek GPW (gpw-wyniki).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("pokaz", help="wyniki jednej spółki")
    p.add_argument("symbol")
    p.add_argument("--json", action="store_true")
    p.add_argument("--zapisz", nargs="?", const="gpw/wyniki.json", metavar="PLIK")
    p = sub.add_parser("lista", help="po jednej linii na spółkę")
    p.add_argument("--symbole")
    p.add_argument("--watchlista", default="gpw/watchlista.json")
    p.add_argument("--zapisz", nargs="?", const="gpw/wyniki.json", metavar="PLIK")
    for p in sub.choices.values():
        p.add_argument("--teraz")
        p.add_argument("--offline", metavar="PLIK")
        p.add_argument("--nagraj", metavar="PLIK")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        if a.offline:
            R.odtwarzaj(a.offline)
        elif a.nagraj:
            R.nagrywaj()
        kod = {"pokaz": cmd_pokaz, "lista": cmd_lista}[a.cmd](a)
        if a.nagraj:
            R.zapisz_nagranie(a.nagraj)
        return kod
    except (R.RynekError, WynikiError) as e:
        print("wyniki.py: %s" % e, file=sys.stderr)
        return 1
    finally:
        R.resetuj_offline()


if __name__ == "__main__":
    sys.exit(main())

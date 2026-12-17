#!/usr/bin/env python3
"""Ryzyko (gpw-ryzyko): sprawdza zlecenie z gpw-budzet z Twoimi limitami
i prowadzi dziennik dnia (wejścia, wyjścia, wynik po prowizjach). Wypisuje
PASS albo BLOKADA z powodem. Nigdy nie składa zlecenia.

    python3 ryzyko.py sprawdz                         # gpw/zlecenie.json -> gpw/stan/ryzyko.json
    python3 ryzyko.py sprawdz --bez-zapisu --json
    python3 ryzyko.py wykonane --cena 114.50          # kupiłeś u brokera: wpis do gpw/dziennik.json
    python3 ryzyko.py zamknij PKN --cena 115.16       # sprzedałeś: wynik po prowizjach
    python3 ryzyko.py dzien                           # dzisiejsze limity: ile zużyte, ile zostało

Wejście (kupno) blokują: zły format, plan z innego dnia, brak sesji albo
poza oknem wejść (notowania ciągłe, no_entries_before..no_entries_after,
przed flat_by), spółka zablokowana, zlecenie poniżej minimum lub ponad
maksimum, pozycja ponad max_pozycja_proc budżetu, brak gotówki ponad
rezerwę, brak stopu albo stop nie pod wejściem, strata na stopie z
prowizjami ponad max strata, zysk:ryzyko po prowizjach pod minimum, dzienny
limit straty, limit wejść dziennie, już otwarta pozycja w tej spółce,
zlecenie ponad max_udzial_w_obrocie_proc średniego obrotu.

Wyjście (sprzedaż posiadanych akcji) nigdy nie jest blokowane limitami:
sprawdzany jest tylko format i to, czy masz tyle akcji.

Dzienny limit liczy pełną max stratę każdego otwartego wejścia z dziś plus
stratę (nie zysk) każdej zamkniętej transakcji z dziś.
"""

import argparse
import datetime
import hashlib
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
TYPY = ("limit", "pcr", "pkc")


class RyzykoError(Exception):
    pass


def akcje(n):
    return "%d %s" % (n, R.odmiana(n, "akcja", "akcje", "akcji"))


def odcisk(z):
    """Odcisk dokładnie tego zlecenia: zmiana czegokolwiek = nowe sprawdzenie."""
    pola = {k: z.get(k) for k in ("symbol", "date", "side", "qty", "type", "limit_price", "stop", "target")}
    return hashlib.sha256(json.dumps(pola, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- dziennik

def czytaj_dziennik(sciezka):
    if not os.path.exists(sciezka):
        return {"transakcje": []}
    doc = R.czytaj_json(sciezka)
    doc.setdefault("transakcje", [])
    return doc


def stan_dnia(dziennik, dzien):
    dzis = [t for t in dziennik["transakcje"] if t.get("date") == dzien]
    otwarte = [t for t in dzis if t.get("status") == "otwarta"]
    zamkniete = [t for t in dzis if t.get("status") == "zamknieta"]
    zuzyte = sum(t["max_loss"] for t in otwarte) + sum(max(0.0, -t["wynik_netto"]) for t in zamkniete)
    return {"wejscia": len(dzis), "otwarte": otwarte, "zamkniete": zamkniete,
            "zuzyta_strata": R.r2(zuzyte), "wynik_netto": R.r2(sum(t["wynik_netto"] for t in zamkniete)),
            "zaangazowane": R.r2(sum(t["qty"] * t["entry"] for t in otwarte))}


def strata_na_stopie(q, wejscie, stop, cfg):
    pk = R.prowizja(q * wejscie, cfg)
    return R.r2(q * (wejscie - stop) + pk + R.prowizja(q * stop, cfg)), pk


def swieza_cena(sciezka, sym, teraz):
    if not os.path.exists(sciezka):
        return None, None
    w = (R.czytaj_json(sciezka).get("ceny") or {}).get(sym)
    if not w or not w.get("czas"):
        return None, None
    wiek = (teraz - datetime.datetime.strptime(w["czas"], "%Y-%m-%dT%H:%M:%SZ")).total_seconds() / 60.0
    return (float(w["cena"]), wiek) if 0 <= wiek <= SWIEZOSC_MIN else (None, wiek)


# ---------------------------------------------------------------- sprawdzenie

def sprawdz(z, cfg, dziennik, teraz, cena=None, wiek_ceny=None):
    """Czysta funkcja: (wynik PASS/BLOKADA, powody, ostrzeżenia, liczby)."""
    lok = R.do_warszawy(teraz)
    dzien = lok.date().isoformat()
    blok, ostrz, liczby = [], [], {}
    sym = str(z.get("symbol") or "")
    q = z.get("qty")
    # format
    if not R.TICKER.match(sym):
        blok.append("format: brak poprawnego tickera")
    if z.get("side") not in ("buy", "sell"):
        blok.append("format: strona musi być buy albo sell")
    if not isinstance(q, int) or isinstance(q, bool) or q <= 0:
        blok.append("format: ilość musi być całkowitą liczbą akcji powyżej 0")
    if z.get("type") not in TYPY:
        blok.append("format: typ zlecenia musi być limit, pcr albo pkc")
    elif z["type"] == "limit" and not (z.get("limit_price") or 0) > 0:
        blok.append("format: zlecenie z limitem bez ceny limitu")
    if blok:
        return "BLOKADA", blok, ostrz, liczby
    stan = stan_dnia(dziennik, dzien)
    if z["side"] == "sell":
        mam = sum(t["qty"] for t in stan["otwarte"] if t["symbol"] == sym)
        if q > mam:
            blok.append("krótka sprzedaż: sprzedajesz %s, a dziennik pokazuje %s" % (akcje(q), akcje(mam)))
        else:
            ostrz.append("wyjście: limity dnia nie blokują sprzedaży posiadanych akcji")
        return ("BLOKADA" if blok else "PASS"), blok, ostrz, liczby
    if z["type"] == "pkc":
        ostrz.append("PKC na mniej płynnej spółce może się wykonać daleko od ostatniej ceny; limit jest bezpieczniejszy")
    # cena, od której liczymy ryzyko
    if z["type"] == "limit":
        wejscie, skad = float(z["limit_price"]), "limit"
    else:
        wejscie, skad = float(z.get("entry") or 0), "wejście z planu"
        if cena is not None and cena > wejscie:
            wejscie, skad = cena, "świeża cena (%d min), wyższa niż w planie" % round(wiek_ceny)
        elif cena is None and wiek_ceny is not None:
            ostrz.append("cena z gpw/ceny.json ma %d min, więc nie jest użyta" % round(wiek_ceny))
    budzet = float(cfg["budzet"])
    wartosc = q * wejscie
    stop, cel = z.get("stop"), z.get("target")
    liczby.update(wejscie=R.r2(wejscie), skad=skad, wartosc=R.r2(wartosc), stan=stan)
    # dzień i okno
    if z.get("date") != dzien:
        blok.append("dzień: zlecenie jest z %s, a dziś jest %s" % (z.get("date"), dzien))
    faza, opis = R.faza_sesji(lok)
    od = R.parsuj_hhmm(cfg["no_entries_before"], "no_entries_before") if cfg.get("no_entries_before") else None
    do = R.parsuj_hhmm(cfg["no_entries_after"], "no_entries_after") if cfg.get("no_entries_after") else None
    flat = R.parsuj_hhmm(cfg["flat_by"], "flat_by") if cfg.get("flat_by") else None
    if faza != "ciagle":
        blok.append("okno: teraz %s, %s; wejścia tylko w notowaniach ciągłych" % (R.gg(lok.time()), opis))
    elif od and lok.time() < od:
        blok.append("okno: przed %s nie wchodzisz (teraz %s)" % (R.gg(od), R.gg(lok.time())))
    elif do and lok.time() > do:
        blok.append("okno: po %s nie wchodzisz (teraz %s)" % (R.gg(do), R.gg(lok.time())))
    elif flat and lok.time() >= flat:
        blok.append("okno: po %s pozycja ma być już zamknięta" % R.gg(flat))
    if sym in (cfg.get("zablokowane") or []):
        blok.append("zablokowane: %s jest na Twojej liście" % sym)
    # wielkość i gotówka
    mn, mx = float(cfg.get("min_zlecenie_zl") or 0), cfg.get("max_zlecenie_zl")
    if wartosc < mn:
        blok.append("wielkość: %s to mniej niż minimum %s" % (R.zl(wartosc), R.zl(mn)))
    if mx and wartosc > float(mx):
        blok.append("wielkość: %s to więcej niż max zlecenie %s" % (R.zl(wartosc), R.zl(float(mx))))
    mp = budzet * float(cfg.get("max_pozycja_proc") or 100) / 100.0
    if wartosc > mp:
        blok.append("pozycja: %s to więcej niż %s%% budżetu (%s)" % (
            R.zl(wartosc), R.liczba(float(cfg["max_pozycja_proc"]), 0), R.zl(mp)))
    wolne = budzet * (1 - float(cfg.get("rezerwa_gotowki_proc") or 0) / 100.0) - stan["zaangazowane"]
    pk = R.prowizja(wartosc, cfg)
    if wartosc + pk > wolne:
        blok.append("gotówka: zlecenie z prowizją %s, a ponad rezerwę zostaje %s" % (R.zl(wartosc + pk), R.zl(wolne)))
    # stop, strata, zysk:ryzyko
    if stop is None:
        if cfg.get("wymagaj_stopu", True):
            blok.append("stop: brak stopu, a wymagasz go przy każdym wejściu")
        return ("BLOKADA" if blok else "PASS"), blok, ostrz, liczby
    stop = float(stop)
    if stop >= wejscie:
        blok.append("stop: %s nie jest pod wejściem %s" % (R.zl(stop), R.zl(wejscie)))
        return "BLOKADA", blok, ostrz, liczby
    strata, pk = strata_na_stopie(q, wejscie, stop, cfg)
    limit = float(cfg["max_strata_na_transakcje_zl"])
    liczby.update(strata=strata, ryzyko_akcji=R.r2(wejscie - stop))
    if strata > limit:
        blok.append("strata: %s x %s + prowizje = %s na stopie, ponad Twój limit %s" % (
            q, R.liczba(wejscie - stop), R.zl(strata), R.zl(limit)))
    if cel is not None:
        cel = float(cel)
        wynik = R.r2(q * (cel - wejscie) - pk - R.prowizja(q * cel, cfg))
        rr = round(wynik / strata, 2) if strata > 0 else 0
        liczby.update(wynik_na_celu=wynik, rr_netto=rr)
        if rr < float(cfg.get("min_reward_risk") or 0):
            blok.append("zysk:ryzyko: po prowizjach %s (na celu %s), minimum %s" % (
                R.liczba(rr), R.zl(wynik), R.liczba(float(cfg["min_reward_risk"]))))
    else:
        ostrz.append("brak celu: zysk:ryzyko nie sprawdzony")
    # limity dnia
    dz = float(cfg.get("max_strata_dzienna_zl") or 0)
    if dz and stan["zuzyta_strata"] + strata > dz:
        blok.append("dzienna strata: zużyte %s + to wejście %s = %s, limit %s" % (
            R.zl(stan["zuzyta_strata"]), R.zl(strata), R.zl(stan["zuzyta_strata"] + strata), R.zl(dz)))
    mt = cfg.get("max_transakcji_dziennie")
    if mt and stan["wejscia"] >= int(mt):
        blok.append("transakcje: już %d z %d wejść dziś" % (stan["wejscia"], int(mt)))
    if any(t["symbol"] == sym for t in stan["otwarte"]):
        blok.append("duplikat: masz już otwartą pozycję w %s" % sym)
    # płynność
    obrot, udz = z.get("sredni_obrot"), float(cfg.get("max_udzial_w_obrocie_proc") or 0)
    if udz > 0:
        if obrot:
            if wartosc > obrot * udz / 100.0:
                blok.append("płynność: %s to więcej niż %s%% średniego dziennego obrotu %s" % (
                    R.zl(wartosc), R.liczba(udz, 0), R.zl(obrot, 0)))
        else:
            ostrz.append("brak średniego obrotu w zleceniu: płynność nie sprawdzona")
    return ("BLOKADA" if blok else "PASS"), blok, ostrz, liczby


def komunikaty_spolki(sciezka, sym, dzien):
    """Ostrzeżenia z gpw/komunikaty.json (gpw-komunikaty): waga wysoka z dziś lub wczoraj."""
    if not sym or not os.path.exists(sciezka):
        return []
    try:
        ks = R.czytaj_json(sciezka).get("komunikaty", [])
    except R.RynekError:
        return []
    od = (dzien - datetime.timedelta(days=1)).isoformat()
    return ["komunikat %s %s: %s (%s); kurs może skakać, stop nie chroni przed luką" % (
        k["date"], k.get("godzina") or "", k.get("opis") or k.get("rodzaj"), k.get("tytul", "")[:80])
        for k in ks if k.get("symbol") == sym and k.get("waga") == 3 and od <= k.get("date", "") <= dzien.isoformat()]


# ---------------------------------------------------------------- komendy

def cfg_z(a):
    cfg = R.czytaj_config(a.config, DOMYSLNE)
    if not cfg.get("budzet") or not cfg.get("max_strata_na_transakcje_zl"):
        raise RyzykoError("brak budżetu albo max straty w %s: ustaw je przez /gpw-budzet (budzet.py ustaw)" % a.config)
    return cfg


def cmd_sprawdz(a):
    cfg = cfg_z(a)
    if not os.path.exists(a.plik):
        raise RyzykoError("brak zlecenia %s: najpierw /gpw-budzet (budzet.py oblicz --zapisz)" % a.plik)
    z = R.czytaj_json(a.plik)
    teraz = R.parsuj_teraz(a.teraz)
    lok = R.do_warszawy(teraz)
    dziennik = czytaj_dziennik(a.dziennik)
    cena, wiek = swieza_cena(a.ceny, z.get("symbol"), teraz)
    wynik, blok, ostrz, liczby = sprawdz(z, cfg, dziennik, teraz, cena, wiek)
    if z.get("side") == "buy":
        ostrz.extend(komunikaty_spolki(a.komunikaty, z.get("symbol"), lok.date()))
    werdykt = {"odcisk": odcisk(z), "symbol": z.get("symbol"), "side": z.get("side"), "qty": z.get("qty"),
               "wynik": wynik, "powody": blok, "ostrzezenia": ostrz, "czas": R.iso(teraz),
               "date": lok.date().isoformat()}
    if not a.bez_zapisu:
        stan = R.czytaj_json(a.stan) if os.path.exists(a.stan) else {}
        lista = [w for w in stan.get("werdykty", []) if w.get("date") == werdykt["date"]]
        lista.append(werdykt)
        R.zapisz_json(a.stan, {"werdykty": lista})
    if a.json:
        print(json.dumps(dict(werdykt, liczby={k: v for k, v in liczby.items() if k != "stan"}),
                         indent=2, ensure_ascii=False))
        return 0 if wynik == "PASS" else 1
    st = liczby.get("stan") or stan_dnia(dziennik, lok.date().isoformat())
    print("%-7s %s %s %s, %s" % (wynik, "kupno" if z.get("side") == "buy" else "sprzedaż", z.get("symbol"),
                                  akcje(z["qty"]) if isinstance(z.get("qty"), int) else "?",
                                  "wejście" if z.get("side") == "buy" else "wyjście"))
    if "strata" in liczby:
        print("        wejście %s (%s), stop %s, cel %s: ryzyko %s na akcję" % (
            R.zl(liczby["wejscie"]), liczby["skad"], R.zl(float(z["stop"])),
            R.zl(float(z["target"])) if z.get("target") is not None else "-", R.zl(liczby["ryzyko_akcji"])))
        print("        strata na stopie z prowizjami %s (limit %s), zysk:ryzyko po prowizjach %s (min %s)" % (
            R.zl(liczby["strata"]), R.zl(float(cfg["max_strata_na_transakcje_zl"])),
            R.liczba(liczby["rr_netto"]) if "rr_netto" in liczby else "-", R.liczba(float(cfg["min_reward_risk"]))))
        print("        dziś przed tym: %d z %s wejść, %s z %s dziennej straty" % (
            st["wejscia"], cfg.get("max_transakcji_dziennie"), R.zl(st["zuzyta_strata"]),
            R.zl(float(cfg.get("max_strata_dzienna_zl") or 0))))
    for b in blok:
        print("      - " + b)
    for o in ostrz:
        print("      uwaga: " + o)
    print("Sprawdzono %s (czas warszawski)%s." % (lok.strftime("%Y-%m-%d %H:%M"),
                                                 "" if a.bez_zapisu else ", werdykt zapisany w %s" % a.stan))
    if wynik == "PASS":
        print("PASS znaczy tylko, że zlecenie mieści się w Twoich limitach. To nie jest rekomendacja. "
              "Decyzja i zlecenie u brokera są Twoje.")
    else:
        print("Co możesz zrobić: mniej akcji (/gpw-budzet), bliższy stop lub dalszy cel (/gpw-wyjscie), "
              "poczekać na okno albo odpuścić. Limitów nie zmieniam za Ciebie.")
    return 0 if wynik == "PASS" else 1


def cmd_wykonane(a):
    cfg = cfg_z(a)
    z = R.czytaj_json(a.plik)
    if z.get("side") != "buy":
        raise RyzykoError("wykonane zapisuje kupno; sprzedaż zapisz przez: ryzyko.py zamknij TICKER --cena X")
    teraz = R.parsuj_teraz(a.teraz)
    lok = R.do_warszawy(teraz)
    dzien = lok.date().isoformat()
    stan = R.czytaj_json(a.stan) if os.path.exists(a.stan) else {}
    pass_ = any(w.get("odcisk") == odcisk(z) and w.get("wynik") == "PASS" and w.get("date") == dzien
                for w in stan.get("werdykty", []))
    q = a.ilosc or z["qty"]
    cena = a.cena or z.get("limit_price") or z["entry"]
    strata, pk = strata_na_stopie(q, cena, float(z["stop"]), cfg)
    dz = czytaj_dziennik(a.dziennik)
    nr = 1 + sum(1 for t in dz["transakcje"] if t.get("date") == dzien and t.get("symbol") == z["symbol"])
    t = {"id": "%s-%s-%d" % (dzien, z["symbol"], nr), "date": dzien, "symbol": z["symbol"], "qty": q,
         "entry": R.r2(cena), "entry_time": a.godzina or lok.strftime("%H:%M"), "stop": z["stop"],
         "target": z.get("target"), "max_loss": strata, "prowizja_kupno": pk, "status": "otwarta",
         "sprawdzone": pass_, "odcisk": odcisk(z)}
    dz["transakcje"].append(t)
    R.zapisz_json(a.dziennik, dz)
    print("Zapisano w %s: kupno %s %s po %s o %s. Strata na stopie %s z prowizjami." % (
        a.dziennik, akcje(q), z["symbol"], R.zl(cena), t["entry_time"], R.zl(strata)))
    if not pass_:
        print("Uwaga: to zlecenie nie ma dziś PASS z ryzyko.py sprawdz. Wpis jest w dzienniku, bo transakcja "
              "się odbyła, ale wejście ominęło sprawdzenie limitów.")
    if q != z["qty"]:
        print("Uwaga: wykonano %s zamiast %s." % (akcje(q), akcje(z["qty"])))
    return 0


def cmd_zamknij(a):
    cfg = cfg_z(a)
    sym = R.normalizuj(a.symbol)
    teraz = R.parsuj_teraz(a.teraz)
    lok = R.do_warszawy(teraz)
    dz = czytaj_dziennik(a.dziennik)
    otw = [t for t in dz["transakcje"] if t["symbol"] == sym and t.get("status") == "otwarta"]
    if not otw:
        raise RyzykoError("dziennik nie ma otwartej pozycji w %s" % sym)
    t = otw[-1]
    ps = R.prowizja(t["qty"] * a.cena, cfg)
    t.update(status="zamknieta", exit=R.r2(a.cena), exit_time=a.godzina or lok.strftime("%H:%M"), prowizja_sprzedaz=ps,
             wynik_netto=R.r2(t["qty"] * (a.cena - t["entry"]) - t["prowizja_kupno"] - ps))
    R.zapisz_json(a.dziennik, dz)
    print("Zamknięto %s: %s po %s o %s. Wynik po prowizjach (%s + %s): %s." % (
        t["id"], akcje(t["qty"]), R.zl(a.cena), t["exit_time"], R.zl(t["prowizja_kupno"]), R.zl(ps),
        R.zl(t["wynik_netto"])))
    print("Wynik nie uwzględnia podatku od zysków kapitałowych (19%), rozliczanego rocznie.")
    return 0


def cmd_dzien(a):
    cfg = cfg_z(a)
    lok = R.do_warszawy(R.parsuj_teraz(a.teraz))
    st = stan_dnia(czytaj_dziennik(a.dziennik), lok.date().isoformat())
    dz = float(cfg.get("max_strata_dzienna_zl") or 0)
    if a.json:
        print(json.dumps(dict(st, limit_dzienny=dz, limit_wejsc=cfg.get("max_transakcji_dziennie")),
                         indent=2, ensure_ascii=False))
        return 0
    print("Dzień %s: %d z %s wejść, zużyte %s z %s dziennej straty (zostaje %s)." % (
        lok.date(), st["wejscia"], cfg.get("max_transakcji_dziennie"), R.zl(st["zuzyta_strata"]), R.zl(dz),
        R.zl(max(dz - st["zuzyta_strata"], 0))))
    for t in st["otwarte"]:
        print("  otwarta   %s  %s po %s o %s, stop %s, cel %s, max strata %s" % (
            t["symbol"], akcje(t["qty"]), R.zl(t["entry"]), t["entry_time"], R.zl(float(t["stop"])),
            R.zl(float(t["target"])) if t.get("target") else "-", R.zl(t["max_loss"])))
    for t in st["zamkniete"]:
        print("  zamknięta %s  %s: %s -> %s, wynik po prowizjach %s" % (
            t["symbol"], akcje(t["qty"]), R.zl(t["entry"]), R.zl(t["exit"]), R.zl(t["wynik_netto"])))
    if st["zamkniete"]:
        print("Wynik dnia po prowizjach: %s (przed podatkiem)." % R.zl(st["wynik_netto"]))
    if st["otwarte"]:
        print("Otwarte pozycje zamknij do %s." % cfg.get("flat_by"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ryzyko i dziennik dnia (gpw-ryzyko).")
    sub = ap.add_subparsers(dest="cmd")

    def wspolne(p):
        p.add_argument("--config", default="gpw/config.json")
        p.add_argument("--dziennik", default="gpw/dziennik.json")
        p.add_argument("--teraz")

    p = sub.add_parser("sprawdz", help="sprawdź zlecenie z limitami")
    wspolne(p)
    p.add_argument("--plik", default="gpw/zlecenie.json")
    p.add_argument("--ceny", default="gpw/ceny.json")
    p.add_argument("--stan", default="gpw/stan/ryzyko.json")
    p.add_argument("--komunikaty", default="gpw/komunikaty.json")
    p.add_argument("--bez-zapisu", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("wykonane", help="zapisz kupno, które złożyłeś u brokera")
    wspolne(p)
    p.add_argument("--plik", default="gpw/zlecenie.json")
    p.add_argument("--stan", default="gpw/stan/ryzyko.json")
    p.add_argument("--cena", type=float, help="cena wykonania (domyślnie limit z zlecenia)")
    p.add_argument("--ilosc", type=int)
    p.add_argument("--godzina", help="HH:MM")
    p = sub.add_parser("zamknij", help="zapisz sprzedaż i wynik")
    wspolne(p)
    p.add_argument("symbol")
    p.add_argument("--cena", type=float, required=True)
    p.add_argument("--godzina", help="HH:MM")
    p = sub.add_parser("dzien", help="dzisiejsze limity i wynik")
    wspolne(p)
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"sprawdz": cmd_sprawdz, "wykonane": cmd_wykonane, "zamknij": cmd_zamknij, "dzien": cmd_dzien}[a.cmd](a)
    except (R.RynekError, RyzykoError) as e:
        print("ryzyko.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

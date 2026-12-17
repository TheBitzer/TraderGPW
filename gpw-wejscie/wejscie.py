#!/usr/bin/env python3
"""Moment wejścia (gpw-wejscie): obserwuje setup świeca po świecy i mówi,
kiedy wejść. Tylko pozycje długie. Nigdy nie składa zlecenia.

    python3 wejscie.py sprawdz CDR                      # wybicie z opening range, świece 5-minutowe
    python3 wejscie.py sprawdz CDR --zapisz              # i zapisz gpw/wejscie.json
    python3 wejscie.py sprawdz CDR --setup poziom --poziom 300
    python3 wejscie.py obserwuj CDR --do 16:20           # jedna linia na zamkniętą świecę
    python3 wejscie.py watchlista                        # każde trafienie z gpw/watchlista.json

Setupy:
  orb     opening range to maksimum i minimum pierwszych --or-minut (15)
          notowań ciągłych: świece 9:00, 9:05, 9:10. Sygnał to pierwsza
          ZAMKNIĘTA świeca po range, której zamknięcie jest powyżej maksimum.
          Knot ponad maksimum to nie sygnał.
  poziom  pierwsza zamknięta świeca z zamknięciem powyżej --poziom.
  --min-wolumen-x X  świeca sygnału musi mieć co najmniej X razy średni
          wolumen świec z range (świeca 9:00 zawiera aukcję otwarcia).

Czas sygnału to koniec świecy (świeca 9:40 zamyka się o 9:45), cena to jej
zamknięcie. Świeca liczy się dopiero po zamknięciu. Brak świecy w slocie
oznacza, że przez 5 minut nie było transakcji: na GPW to normalne.

Statusy: SYGNAŁ, CZEKA (przed otwarciem, range się tworzy albo brak
zamknięcia nad poziomem), WYGASŁ (brak sygnału do no_entries_after), BRAK
DANYCH (dziś nie ma sesji albo Yahoo nie dało świec).

gpw/config.json (opcjonalny): "no_entries_before" (09:15) i
"no_entries_after" (16:20), czas warszawski.

Dane: darmowe świece Yahoo (nieoficjalne, mogą się spóźniać), np.
https://query2.finance.yahoo.com/v8/finance/chart/CDR.WA?range=1d&interval=5m
--offline PLIK czyta nagranie, --nagraj PLIK je zapisuje, --teraz przypina zegar.
Kody wyjścia: sprawdz/obserwuj 0 = sygnał, 1 = cokolwiek innego.
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rynek as R  # noqa: E402

GRACE = 2
SETTLE = 60
INTERWALY = {"5m": 300, "1m": 60}


class WejscieError(Exception):
    pass


def zakres_dla(dzien, dzis, interwal):
    wstecz = (dzis - dzien).days
    if wstecz <= 0:
        return "1d"
    if wstecz <= 6:
        return "5d"
    if interwal == "1m":
        raise WejscieError("Yahoo trzyma świece 1-minutowe ok. tygodnia: użyj --interwal 5m dla %s" % dzien)
    if wstecz <= 58:
        return "60d"
    raise WejscieError("Yahoo trzyma świece 5-minutowe ok. 60 dni: %s jest za daleko" % dzien)


def pobierz(sym, interwal, dzien, dzis=None):
    """Świece dnia `dzien`. Przy nagraniu (--offline) dzień nagrania to 'dziś'."""
    if dzis is None:
        dzis = dzien if R._ODTWARZANIE is not None else R.do_warszawy(R.utc_teraz()).date()
    dzis = max(dzis, dzien)
    ch = R.wykres(sym, zakres_dla(dzien, dzis, interwal), interwal)
    g = ch["meta"].get("dataGranularity")
    if g and g != interwal:
        raise WejscieError("%s ma świece %s, nie %s" % (sym, g, interwal))
    return ch


def ocen(ch, teraz_utc, setup="orb", or_minut=15, interwal="5m", poziom=None, min_wolumen_x=None, cfg=None):
    """Czysta funkcja: stan setupu o teraz_utc ze świec jednej sesji."""
    cfg = cfg or dict(R.DOMYSLNE)
    krok = INTERWALY[interwal]
    if or_minut <= 0 or (or_minut * 60) % krok:
        raise WejscieError("--or-minut musi być pełną liczbą świec %s" % interwal)
    if setup == "poziom" and poziom is None:
        raise WejscieError("--setup poziom wymaga --poziom CENA")
    n_or = or_minut * 60 // krok
    lok = R.do_warszawy(teraz_utc)
    dzien = lok.date()
    res = {"symbol": ch["symbol"], "setup": setup, "side": "buy", "date": dzien.isoformat(), "interval": interwal,
           "or_minutes": or_minut, "now": lok.strftime("%Y-%m-%d %H:%M:%S"), "status": "waiting", "phase": "",
           "reason": "", "opening_range": None, "level": None, "trigger": None, "last": None, "forming": None,
           "min_volume_x": min_wolumen_x, "prev_close": ch.get("prev_close"), "_bars": []}
    dt = ch.get("data_time")
    ok, why = R.dzien_sesji(dzien)
    if not ok:
        nast = R.nastepna_sesja(dzien)
        res.update(status="no-data", phase="closed", reason="dziś nie ma sesji na GPW (%s)" % why,
                   next_open=nast.isoformat() + " 09:00" if nast else None)
        return res
    start = R.start_sesji(dzien)
    koniec = R.koniec_ciaglych(dzien)
    przed = datetime.datetime.combine(dzien, R.parsuj_hhmm(cfg["no_entries_before"], "no_entries_before"))
    cutoff = datetime.datetime.combine(dzien, R.parsuj_hhmm(cfg["no_entries_after"], "no_entries_after"))
    cutoff = min(cutoff, koniec)
    or_koniec = start + datetime.timedelta(minutes=or_minut)
    res.update(no_entries_before=R.gg(przed.time()), no_entries_after=R.gg(cutoff.time()))

    sesja = R.swiece_sesji(ch["bars"], dzien, krok)
    bars, pending = [], None
    teraz_ts = R.ts_z(teraz_utc)
    top = max(sesja) if sesja else -1
    for slot in sorted(sesja):
        b = sesja[slot]
        end_ts = b["t"] + krok
        if end_ts <= teraz_ts:
            if dt is None or dt >= end_ts or slot < top or teraz_ts >= end_ts + SETTLE:
                bars.append(b)
            else:
                pending = b
                res["forming"] = {"bar_start": R.gg(b["local"].time()), "closes": R.gg(b["end"].time()),
                                  "price": R.r2(b["c"])}
        elif b["local"] <= lok:
            res["forming"] = {"bar_start": R.gg(b["local"].time()), "closes": R.gg(b["end"].time()),
                              "price": R.r2(b["c"])}
    res["_bars"] = bars
    res["bars_closed"] = len(bars)

    if lok < start:
        res.update(phase="pre-open", reason="sesja zaczyna się o 9:00%s" % (
            ", range %d-minutowy jest gotowy o %s" % (or_minut, R.gg(or_koniec.time())) if setup == "orb" else ""))
        return res
    or_bars = [b for b in bars if b["slot"] < n_or]
    sr_wol = (sum(b["v"] for b in or_bars) / float(len(or_bars))) if or_bars else None
    if or_bars:
        res["opening_range"] = {"high": R.r2(max(b["h"] for b in or_bars)), "low": R.r2(min(b["l"] for b in or_bars)),
                                "minutes": or_minut, "bars": len(or_bars), "of": n_or,
                                "complete": lok >= or_koniec, "avg_volume": int(round(sr_wol))}
    if setup == "orb":
        if lok < or_koniec:
            res.update(phase="forming", reason="zamknięte %d z %d świec range; range jest gotowy o %s" % (
                len(or_bars), n_or, R.gg(or_koniec.time())))
            return res
        if not or_bars:
            res.update(status="no-data", phase="open",
                       reason="w opening range nie było żadnej transakcji (zbyt rzadki handel)")
            return res
        lvl = max(b["h"] for b in or_bars)
    else:
        lvl = float(poziom)
    res["level"] = R.r2(lvl)

    pierwszy = n_or if setup == "orb" else 0
    trig, cienkie = None, []
    for b in bars:
        if b["slot"] < pierwszy or b["end"] < przed or b["end"] > cutoff:
            continue
        if b["c"] > lvl:
            vx = (b["v"] / sr_wol) if sr_wol else None
            if min_wolumen_x and (vx is None or vx < min_wolumen_x):
                cienkie.append(b)
                continue
            trig = b
            break
    ost = bars[-1] if bars else None
    if ost:
        res["last"] = {"bar_start": R.gg(ost["local"].time()), "close": R.r2(ost["c"]),
                       "vs_level_pct": R.r2(100.0 * (ost["c"] / lvl - 1))}
    if trig:
        vx = (trig["v"] / sr_wol) if sr_wol else None
        res.update(status="triggered", phase="open" if lok < koniec else "after-close",
                   reason="świeca %s zamknęła się nad %s" % (R.gg(trig["local"].time()),
                                                            "maksimum range" if setup == "orb" else "poziomem"))
        res["trigger"] = {"time": R.gg(trig["end"].time()), "bar_start": R.gg(trig["local"].time()),
                          "bar_index": trig["slot"], "price": R.r2(trig["c"]), "volume": trig["v"],
                          "volume_x": R.r2(vx), "pct_over": R.r2(100.0 * (trig["c"] / lvl - 1))}
        res["minutes_since"] = int((lok - trig["end"]).total_seconds() // 60)
        return res
    if not bars:
        res.update(status="no-data", phase="open", reason="Yahoo nie dało jeszcze świec za %s" % dzien.isoformat())
        return res
    co = "maksimum range %s" % R.zl(lvl) if setup == "orb" else "poziomu %s" % R.zl(lvl)
    if lok >= cutoff and not (pending and pending["end"] <= cutoff):
        res.update(status="expired", phase="after-close" if lok >= koniec else "after-cutoff",
                   reason="brak zamknięcia powyżej %s do %s, ostatniej chwili na nowe wejście" % (
                       co, R.gg(cutoff.time())))
        return res
    res["phase"] = "open"
    if ost["c"] > lvl and ost in cienkie:
        res["reason"] = "świeca %s zamknęła się wyżej (%s), ale przy %sx wolumenu range, poniżej Twoich %sx" % (
            R.gg(ost["local"].time()), R.zl(ost["c"]), R.liczba(ost["v"] / sr_wol if sr_wol else 0),
            R.liczba(min_wolumen_x))
    elif ost["c"] > lvl and ost["end"] < przed:
        res["reason"] = "świeca %s zamknęła się wyżej (%s), ale przed %s nie wchodzimy (config)" % (
            R.gg(ost["local"].time()), R.zl(ost["c"]), R.gg(przed.time()))
    else:
        gap = lvl - ost["c"]
        res["reason"] = "ostatnie zamknięcie %s (świeca %s), %s %s %s (%s)" % (
            R.zl(ost["c"]), R.gg(ost["local"].time()), R.zl(abs(gap)), "pod" if gap >= 0 else "nad",
            "maksimum range %s" % R.zl(lvl) if setup == "orb" else "poziomem %s" % R.zl(lvl),
            R.proc(100.0 * (ost["c"] / lvl - 1)))
    return res


def publiczne(res):
    return {k: v for k, v in res.items() if not k.startswith("_")}


def dokument(res, teraz_utc):
    """gpw/wejscie.json dla gpw-wyjscie."""
    t = res.get("trigger") or {}
    orr = res.get("opening_range")
    return {"created_by": "gpw-wejscie", "symbol": res["symbol"], "setup": res["setup"], "side": "buy",
            "date": res["date"], "status": res["status"], "time": t.get("time"), "bar_start": t.get("bar_start"),
            "bar_index": t.get("bar_index"), "price": t.get("price"), "level": res.get("level"),
            "interval": res["interval"],
            "opening_range": {"high": orr["high"], "low": orr["low"], "minutes": orr["minutes"]} if orr else None,
            "currency": "PLN", "source": "yahoo", "checked_at": R.iso(teraz_utc), "reason": res.get("reason")}


ETYKIETA = {"triggered": "SYGNAŁ", "waiting": "CZEKA", "expired": "WYGASŁ", "no-data": "BRAK DANYCH"}
FAZA = {"pre-open": "PRZED SESJĄ", "forming": "RANGE SIĘ TWORZY", "closed": "BRAK SESJI"}


def opis(res):
    kiedy = datetime.datetime.strptime(res["now"], "%Y-%m-%d %H:%M:%S")
    nazwa = ("wybicie z opening range (%d min)" % res["or_minutes"] if res["setup"] == "orb"
             else "zamknięcie nad %s" % R.zl(res["level"] or 0))
    out = ["%s  %s %s  %s, świece %s (Yahoo, darmowe, mogą się spóźniać)" % (
        res["symbol"], kiedy.strftime("%Y-%m-%d"), kiedy.strftime("%H:%M"), nazwa,
        "5-minutowe" if res["interval"] == "5m" else "1-minutowe")]
    orr = res.get("opening_range")
    if orr:
        koniec = datetime.datetime.combine(kiedy.date(), R.OTWARCIE) + datetime.timedelta(minutes=orr["minutes"])
        out.append("Opening range 9:00-%s: maksimum %s, minimum %s (%d z %d świec%s)." % (
            R.gg(koniec.time()), R.zl(orr["high"]), R.zl(orr["low"]), orr["bars"], orr["of"],
            "" if orr["complete"] else ", jeszcze się tworzy"))
    t = res.get("trigger")
    if t:
        out.append("SYGNAŁ %s przy %s: świeca %s zamknęła się nad %s %s (%s)." % (
            t["time"], R.zl(t["price"]), t["bar_start"],
            "maksimum range" if res["setup"] == "orb" else "poziomem", R.zl(res["level"]), R.proc(t["pct_over"])))
        krok = INTERWALY[res["interval"]] // 60
        if res.get("minutes_since", 0) > krok and res.get("last"):
            out.append("To było %d min temu; ostatnie zamknięcie %s (świeca %s). Spóźnione wejście to inna "
                       "transakcja: cena, odległość stopu i szanse już się zmieniły." % (
                           res["minutes_since"], R.zl(res["last"]["close"]), res["last"]["bar_start"]))
            out.append("Nic nie zostało złożone.")
        else:
            out.append("To moment na wejście, jeśli bierzesz tę transakcję. Nic nie zostało złożone.")
        out.append("Dalej: ustal stop i cel PRZED zakupem: /gpw-wyjscie (wyjscie.py plan).")
        return out
    etk = FAZA.get(res["phase"]) or ETYKIETA.get(res["status"], res["status"])
    out.append("%s  %s." % (etk, res["reason"]))
    f = res.get("forming")
    if f and res["status"] == "waiting" and res["phase"] in ("open", "forming"):
        out.append("Świeca %s jeszcze się tworzy (na razie %s, zamyka się o %s); liczy się dopiero po zamknięciu." % (
            f["bar_start"], R.zl(f["price"]), f["closes"]))
    if res["status"] == "expired":
        out.append("Dziś bez wejścia na tym setupie. Nic nie zostało złożone.")
    if res.get("next_open"):
        out.append("Następna sesja: %s." % res["next_open"])
    return out


def linia_swiecy(b, res):
    orr = res.get("opening_range") or {}
    lvl = res.get("level")
    t = res.get("trigger")
    n_or = orr.get("of") or 0
    if res["setup"] == "orb" and b["slot"] < n_or:
        uwaga = "range się tworzy"
        if orr.get("complete") and b["slot"] == max(x["slot"] for x in res["_bars"] if x["slot"] < n_or):
            uwaga = "range gotowy: maksimum %s, minimum %s" % (R.zl(orr["high"]), R.zl(orr["low"]))
    elif t and t["bar_index"] == b["slot"]:
        uwaga = "SYGNAŁ: zamknięcie nad %s (%s). Wchodzisz teraz, jeśli bierzesz: %s, %s" % (
            R.zl(lvl), R.proc(t["pct_over"]), t["time"], R.zl(t["price"]))
    elif lvl is None:
        uwaga = ""
    elif b["c"] > lvl:
        uwaga = "nad %s" % R.zl(lvl)
    else:
        uwaga = "%s pod %s" % (R.zl(lvl - b["c"]), R.zl(lvl))
    return "%5s  zamknięcie %s  %s" % (R.gg(b["local"].time()), R.zl(b["c"]), uwaga)


class ZegarSym(object):
    def __init__(self, start):
        self.t = start

    def teraz(self):
        return self.t

    def spij(self, s):
        self.t += datetime.timedelta(seconds=max(1, int(round(s))))


def petla(dostawca, zegar, spij, wypisz, opcje, co=30, do=None, max_bledow=5, przy_sygnale=None):
    """Czyta świece aż do sygnału (0), wygaśnięcia, końca sesji albo --do (1)."""
    krok = INTERWALY[opcje.get("interwal", "5m")]
    wypisane, bledy, pierwszy, nastepny = -1, 0, True, None
    przed_sesja = False
    while True:
        teraz = zegar()
        if nastepny is not None and teraz < nastepny:
            spij(max(1, min(co, (nastepny - teraz).total_seconds())))
            continue
        lok = R.do_warszawy(teraz)
        dzien = lok.date()
        if not R.dzien_sesji(dzien)[0]:
            wypisz("%s: dziś nie ma sesji (%s). Nie ma czego obserwować." % (dzien, R.dzien_sesji(dzien)[1]))
            return 1, None
        start, koniec = R.start_sesji(dzien), R.koniec_ciaglych(dzien)
        if lok < start + datetime.timedelta(seconds=krok):
            if not przed_sesja:
                wypisz("%s  obserwuję od zamknięcia pierwszej świecy o %s." % (
                    lok.strftime("%H:%M"), R.gg((start + datetime.timedelta(seconds=krok)).time())))
                przed_sesja = True
            nastepny = R.z_warszawy(start) + datetime.timedelta(seconds=krok + GRACE)
            continue
        try:
            ch = dostawca(teraz)
            bledy = 0
        except (R.RynekError, WejscieError) as e:
            bledy += 1
            wypisz("%s  nie udało się pobrać świec: %s" % (lok.strftime("%H:%M:%S"), e))
            if bledy >= max_bledow:
                wypisz("Kończę po %d nieudanych próbach z rzędu." % bledy)
                return 1, None
            nastepny = teraz + datetime.timedelta(seconds=co)
            continue
        res = ocen(ch, teraz, **{k: v for k, v in opcje.items()})
        bars = res["_bars"]
        if pierwszy:
            linie = opis(res)
            wypisz(linie[0])
            if len(linie) > 1 and linie[1].startswith("Opening range"):
                wypisz(linie[1])
            if bars and not res.get("trigger"):
                wypisz(linia_swiecy(bars[-1], res))
            wypisane = bars[-1]["slot"] if bars else -1
            pierwszy = False
            swiezy = True
        else:
            swiezy = False
            for b in bars:
                if b["slot"] > wypisane:
                    wypisz(linia_swiecy(b, res))
                    wypisane = b["slot"]
        if res["status"] == "triggered":
            for linia in opis(res)[1:]:
                if linia.startswith("Opening range") or (linia.startswith("SYGNAŁ") and not swiezy):
                    continue
                wypisz(linia)
            if przy_sygnale:
                przy_sygnale(res, teraz)
            return 0, res
        if res["status"] in ("expired", "no-data") and res["phase"] != "open" or lok >= koniec:
            wypisz("WYGASŁ  %s." % (res["reason"] or "sesja skończyła się bez sygnału"))
            return 1, res
        if do and lok >= do:
            wypisz("Zatrzymano o --do %s bez sygnału. %s." % (R.gg(do.time()), res["reason"]))
            return 1, res
        slot = int((lok - start).total_seconds()) // krok
        nast = start + datetime.timedelta(seconds=(slot + 1) * krok + GRACE)
        czekaj = (nast - lok).total_seconds()
        cut = datetime.datetime.combine(dzien, R.parsuj_hhmm(res.get("no_entries_after") or "16:20", "cutoff"))
        for granica in (do, cut, koniec):
            if granica and granica > lok:
                czekaj = min(czekaj, (granica - lok).total_seconds() + GRACE)
        nastepny = teraz + datetime.timedelta(seconds=max(1, czekaj))


def _opcje(a, cfg):
    if a.setup == "orb" and a.poziom is not None:
        raise WejscieError("--poziom jest dla --setup poziom (w orb poziomem jest maksimum range)")
    if a.poziom is not None and a.poziom <= 0:
        raise WejscieError("--poziom musi być ceną powyżej 0")
    if a.min_wolumen_x is not None and a.min_wolumen_x <= 0:
        raise WejscieError("--min-wolumen-x musi być powyżej 0")
    return {"setup": a.setup, "or_minut": a.or_minut, "interwal": a.interwal, "poziom": a.poziom,
            "min_wolumen_x": a.min_wolumen_x, "cfg": cfg}


def _klucze(o):
    return {"setup": o["setup"], "or_minut": o["or_minut"], "interwal": o["interwal"], "poziom": o["poziom"],
            "min_wolumen_x": o["min_wolumen_x"], "cfg": o["cfg"]}


def cmd_sprawdz(a):
    cfg = R.czytaj_config(a.config)
    o = _opcje(a, cfg)
    sym = R.normalizuj(a.symbol)
    teraz = R.parsuj_teraz(a.teraz)
    ch = pobierz(sym, a.interwal, R.do_warszawy(teraz).date())
    res = ocen(ch, teraz, **_klucze(o))
    if a.zapisz:
        R.zapisz_json(a.zapisz, dokument(res, teraz))
    if a.json:
        print(json.dumps(publiczne(res), indent=2, ensure_ascii=False))
    else:
        for linia in opis(res):
            print(linia)
        if a.zapisz:
            print("Zapisano %s (status %s)." % (a.zapisz, ETYKIETA[res["status"]]))
    return 0 if res["status"] == "triggered" else 1


def cmd_obserwuj(a):
    cfg = R.czytaj_config(a.config)
    o = _opcje(a, cfg)
    sym = R.normalizuj(a.symbol)
    if a.teraz or a.offline:
        start = R.parsuj_teraz(a.teraz) if a.teraz else R.utc_teraz()
        zegar = ZegarSym(start)
        teraz_f, spij_f = zegar.teraz, zegar.spij
    else:
        teraz_f, spij_f = R.utc_teraz, R._spij
    def dostawca(teraz):
        return pobierz(sym, a.interwal, R.do_warszawy(teraz).date())

    do = None
    if a.do:
        do = datetime.datetime.combine(R.do_warszawy(teraz_f()).date(), R.parsuj_hhmm(a.do, "--do"))

    def przy_sygnale(res, teraz):
        R.zapisz_json(a.out, dokument(res, teraz))
        print("Zapisano %s." % a.out, flush=True)

    kod, _ = petla(dostawca, teraz_f, spij_f, lambda s: print(s, flush=True), _klucze(o), co=a.co, do=do,
                   przy_sygnale=przy_sygnale)
    return kod


def cmd_watchlista(a):
    cfg = R.czytaj_config(a.config)
    o = _opcje(a, cfg)
    if not os.path.exists(a.watchlista):
        raise WejscieError("brak watchlisty %s: uruchom najpierw /gpw-skaner" % a.watchlista)
    hity = [h for h in (R.czytaj_json(a.watchlista).get("hits") or []) if h.get("symbol")]
    if not hity:
        raise WejscieError("watchlista %s jest pusta" % a.watchlista)
    teraz = R.parsuj_teraz(a.teraz)
    d = R.do_warszawy(teraz).date()
    wiersze = []
    for i, h in enumerate(hity):
        sym = R.normalizuj(h["symbol"])
        try:
            if i and R._ODTWARZANIE is None:
                R._spij(0.5)
            wiersze.append((sym, ocen(pobierz(sym, a.interwal, d), teraz, **_klucze(o)), None))
        except (R.RynekError, WejscieError) as e:
            wiersze.append((sym, None, str(e)))
    if a.json:
        print(json.dumps([{"symbol": s, "result": publiczne(r) if r else None, "error": e} for s, r, e in wiersze],
                         indent=2, ensure_ascii=False))
    else:
        print("%-6s %-12s %-6s %-14s %-14s %-14s %s" % ("TICKER", "STATUS", "GODZ.", "CENA", "POZIOM", "OSTATNIE",
                                                        "WZGL. POZIOMU"))
        for s, r, e in wiersze:
            if e:
                print("%-6s błąd: %s" % (s, e))
                continue
            t, ost = r.get("trigger") or {}, r.get("last") or {}
            print("%-6s %-12s %-6s %-14s %-14s %-14s %s" % (
                s, ETYKIETA.get(r["status"], r["status"]), t.get("time") or "-", R.zl(t["price"]) if t else "-",
                R.zl(r["level"]) if r.get("level") is not None else "-", R.zl(ost["close"]) if ost else "-",
                R.proc(ost["vs_level_pct"]) if ost.get("vs_level_pct") is not None else "-"))
        n = sum(1 for _, r, _ in wiersze if r and r["status"] == "triggered")
        print("%d z %d z sygnałem. Wybierz jedną: wejscie.py sprawdz TICKER --zapisz, potem /gpw-wyjscie." % (
            n, len(wiersze)))
        print("Darmowe świece Yahoo, nieoficjalne i mogą się spóźniać. Nic nie zostało złożone.")
    return 0 if any(r and r["status"] == "triggered" for _, r, _ in wiersze) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Moment wejścia (gpw-wejscie).")
    sub = ap.add_subparsers(dest="cmd")

    def wspolne(p):
        p.add_argument("--setup", choices=["orb", "poziom"], default="orb")
        p.add_argument("--or-minut", type=int, default=15)
        p.add_argument("--interwal", choices=["5m", "1m"], default="5m")
        p.add_argument("--poziom", type=float)
        p.add_argument("--min-wolumen-x", type=float)
        p.add_argument("--teraz", help='czas warszawski, np. "2026-12-16 10:15"')
        p.add_argument("--offline", metavar="PLIK")
        p.add_argument("--nagraj", metavar="PLIK")
        p.add_argument("--config", default="gpw/config.json")

    p = sub.add_parser("sprawdz", help="stan setupu teraz")
    p.add_argument("symbol")
    wspolne(p)
    p.add_argument("--zapisz", nargs="?", const="gpw/wejscie.json", metavar="PLIK")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("obserwuj", help="świeca po świecy aż do sygnału albo wygaśnięcia")
    p.add_argument("symbol")
    wspolne(p)
    p.add_argument("--co", type=float, default=30, help="sekundy między próbami, gdy Yahoo się spóźnia")
    p.add_argument("--do", help="zatrzymaj o HH:MM (czas warszawski)")
    p.add_argument("--out", default="gpw/wejscie.json")
    p = sub.add_parser("watchlista", help="sprawdź każde trafienie z gpw/watchlista.json")
    wspolne(p)
    p.add_argument("--watchlista", default="gpw/watchlista.json")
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
        kod = {"sprawdz": cmd_sprawdz, "obserwuj": cmd_obserwuj, "watchlista": cmd_watchlista}[a.cmd](a)
        if a.nagraj:
            R.zapisz_nagranie(a.nagraj)
        return kod
    except (R.RynekError, WejscieError) as e:
        print("wejscie.py: %s" % e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("wejscie.py: przerwano.", file=sys.stderr)
        return 1
    finally:
        R.resetuj_offline()


if __name__ == "__main__":
    sys.exit(main())

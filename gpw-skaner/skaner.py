#!/usr/bin/env python3
"""Skaner wykresów GPW (gpw-skaner). Tylko biblioteka standardowa.

    python3 skaner.py spolki                      # odśwież listę spółek -> gpw/spolki.txt
    python3 skaner.py spolki --odkryj             # przeszukaj wszystkie 3-znakowe tickery (ok. 20 min)
    python3 skaner.py dzienny                     # przed sesją: wybicia, flagi, wyprzedanie
    python3 skaner.py dzienny --symbole CDR,PKN,KGH
    python3 skaner.py orb                         # po 9:20: wybicia z opening range
    python3 skaner.py orb --o 10:00 --rynek NC    # tylko NewConnect, stan na 10:00

Lista spółek (spolki): gpw/spolki.txt, a gdy jej brak, spolki.txt z tego
folderu. Wiersz: TICKER|Nazwa|RYNEK, gdzie RYNEK to GPW (rynek główny, MIC
XWAR), NC (NewConnect, MIC XNCO) albo ? (Yahoo nie podało rynku, np. ALE). Zostają tylko
akcje notowane w PLN; ETF-y, certyfikaty i obligacje odpadają.
  spolki             sprawdza obecną listę w Yahoo (ok. 50 zapytań po 20 tickerów)
  spolki --odkryj    sprawdza każdy ticker z trzech znaków A-Z i 0-9 (46 656
                     tickerów, 2 333 zapytania z przerwą): użyj raz na jakiś czas

dzienny: zamknięcia dzienne z 3 miesięcy (Yahoo spark, 20 tickerów na zapytanie).
Płynność z metadanych: obrót ostatniej sesji (cena x wolumen) co najmniej
--min-obrot (domyślnie 500 000 zł) i cena co najmniej --min-cena (1 zł).
Setupy liczone z zamknięć, jak w wersji amerykańskiej:
  wybicie_20d      ostatnie zamknięcie wyżej niż każde z 20 poprzednich
  flaga            +10% w 10 sesjach przed ostatnimi 5, potem 5 zamknięć w 5% przedziale
  powrot_nad_sr20  poprzednie zamknięcie pod średnią 20-sesyjną, ostatnie nad nią
  wyprzedanie      RSI 14 (Wildera) poniżej 30
  odbicie          RSI 14 wczoraj poniżej 30, dziś zamknięcie wyżej
Uruchamiaj przed sesją albo po 17:05: w trakcie sesji dzisiejsza świeca jest
pominięta, a wolumen to tylko część dnia.

orb: opening range to pierwsze --or-minut (15) sesji: świece 9:00, 9:05, 9:10.
Wybicie to pierwsza ZAMKNIĘTA świeca 5-minutowa po range, która zamknie się
powyżej maksimum range. Etap 1: zamknięcia z spark dla wszystkich; kandydat
to wykres, na którym zamknięcie po range było >= najwyższemu zamknięciu w
range. Etap 2: prawdziwe maksima i minima z wykresu v8 dla najbardziej
obracanych kandydatów (--max-potwierdzen 100; 0 = wszystkich).
Na GPW w wielu 5-minutówkach nie ma transakcji, więc brak świecy to nie błąd:
wykres się liczy, gdy ma świece w co najmniej --min-pokrycie (60%) slotów
od 9:00 do chwili skanu, w tym choć jedną w range. Mniej = zbyt rzadki handel.
Po no_entries_after (16:20 w gpw/config.json) nie skanuje: nowe wejścia już
nie mają sensu. --o HH:MM przycina zegar (np. przegląd dnia po sesji).

Komunikaty ESPI/EBI (dzienny i orb): lista skopiowana z serwisu z komunikatami, wiersze
"DD.MM.RRRR GG:MMSPÓŁKA: tytuł", w gpw/komunikaty.txt (albo --komunikaty PLIK, '-' = stdin).
Skaner przypisuje je do spółek po nazwie (komunikaty-aliasy.txt dla skrótów typu ORANGEPL),
bierze te z ostatnich --komunikaty-dni (5) i dopisuje do trafień hits[].komunikaty; PO SESJI
znaczy opublikowany od 17:00 sesji, z której są ceny setupu. Nie ocenia treści komunikatów.

Zapis: gpw/watchlista.json (mode, as_of, scanned, hits[].symbol ...), który
czytają gpw-wejscie i (w przyszłości) newsy.
Kody wyjścia: 0 = są trafienia, 1 = brak trafień albo błąd.
--offline PLIK czyta nagranie odpowiedzi Yahoo, --nagraj PLIK je zapisuje.
"""

import argparse
import datetime
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rynek as R  # noqa: E402

SPARK_MAX = 20
PAUZA = 0.3
TU = os.path.dirname(os.path.abspath(__file__))
LISTA_SKILLA = os.path.join(TU, "spolki.txt")
KOM_DOMYSLNY = "gpw/komunikaty.txt"
KOM_ALIASY = os.path.join(TU, "komunikaty-aliasy.txt")
MIC = {"XWAR": "GPW", "XNCO": "NC"}


class SkanerError(Exception):
    pass


# ---------------------------------------------------------------- Yahoo spark

def sciezka_spark(symbole, zakres, interwal):
    return "/v7/finance/spark?symbols=%s&range=%s&interval=%s" % (
        ",".join(R.yahoo(s) for s in symbole), zakres, interwal)


def seria(res):
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0] or {}
    t = res.get("timestamp") or []
    n = len(t)

    def kol(k):
        v = q.get(k)
        return list(v) + [None] * (n - len(v)) if isinstance(v, list) else None
    return {"t": list(t), "c": kol("close") or [None] * n, "h": kol("high"), "l": kol("low"),
            "v": kol("volume"), "meta": res.get("meta") or {}}


def parsuj_spark(tekst):
    """Spark -> {TICKER: seria}. Nieznanych tickerów Yahoo po prostu nie zwraca."""
    doc = json.loads(tekst) if isinstance(tekst, str) else tekst
    sp = (doc or {}).get("spark") if isinstance(doc, dict) else None
    if not isinstance(sp, dict):
        raise SkanerError("odpowiedź spark z Yahoo ma nieznany kształt")
    out = {}
    for item in sp.get("result") or []:
        resp = item.get("response") or []
        if not resp:
            continue
        ys = str(item.get("symbol") or (resp[0].get("meta") or {}).get("symbol") or "").upper()
        if ys.endswith(".WA"):
            out[ys[:-3]] = seria(resp[0])
    err = sp.get("error")
    if err and not out and str(err.get("code")) != "Not Found":   # 404 = żaden ticker z paczki nie istnieje
        raise SkanerError("Yahoo spark: %s" % (err.get("description") or err.get("code") or err))
    return out


def postep(a, tekst):
    if a is not None and not getattr(a, "json", False):
        print("  " + tekst, file=sys.stderr, flush=True)


def pobierz_spark(symbole, zakres, interwal, a=None, pauza=PAUZA):
    """{TICKER: seria} w paczkach po 20; nieudane paczki liczone w 'bledy'."""
    dane, bledy = {}, 0
    paczki = [symbole[i:i + SPARK_MAX] for i in range(0, len(symbole), SPARK_MAX)]
    for i, p in enumerate(paczki):
        if i and pauza and R._ODTWARZANIE is None:
            R._spij(pauza)
        try:
            dane.update(parsuj_spark(R.yahoo_get(sciezka_spark(p, zakres, interwal))))
        except (R.RynekError, SkanerError, ValueError):
            bledy += 1
        if (i + 1) % 50 == 0:
            postep(a, "spark: %d z %d zapytań" % (i + 1, len(paczki)))
    return dane, bledy


# ---------------------------------------------------------------- lista spółek

def klasyfikuj(meta):
    """Metadane Yahoo -> 'GPW', 'NC', '?' (akcja z Warszawy, ale Yahoo nie podało
    rynku, np. ALE: 'ALLEGRO.EU SA') albo None (nie akcja w PLN z Warszawy)."""
    if meta.get("instrumentType") != "EQUITY" or meta.get("currency") != "PLN":
        return None
    if meta.get("exchangeName") not in (None, "WSE"):
        return None
    for tok in str(meta.get("shortName") or "").split():
        if tok.startswith("C.") and tok[2:] in MIC:
            return MIC[tok[2:]]
        if tok.startswith("C.") or tok.startswith("B."):
            return None                    # inny segment (np. C.WETP = ETF-y, obligacje)
    return "?"


def czytaj_liste(sciezka):
    """[(TICKER, nazwa, rynek)] z pliku TICKER|Nazwa|RYNEK (# = komentarz)."""
    out = []
    with open(sciezka, encoding="utf-8") as fh:
        for w in fh:
            w = w.strip()
            if not w or w.startswith("#"):
                continue
            p = w.split("|")
            out.append((p[0].strip().upper(), p[1].strip() if len(p) > 1 else "",
                        p[2].strip().upper() if len(p) > 2 else ""))
    return out


def domyslna_lista(a):
    for p in (a.spolki, LISTA_SKILLA):
        if p and os.path.exists(p):
            return p
    raise SkanerError("brak listy spółek: uruchom najpierw skaner.py spolki")


def wszystkie_trojki():
    zn = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    return [a + b + c for a in zn for b in zn for c in zn]


def cmd_spolki(a):
    if a.odkryj:
        kandydaci = wszystkie_trojki()
        postep(a, "sprawdzam %d tickerów (%d zapytań)..." % (len(kandydaci), -(-len(kandydaci) // SPARK_MAX)))
    else:
        kandydaci = [t for t, _, _ in czytaj_liste(domyslna_lista(a))]
    dane, bledy = pobierz_spark(kandydaci, "5d", "1d", a)
    wiersze, odrzucone = [], 0
    for t in sorted(dane):
        m = dane[t]["meta"]
        rk = klasyfikuj(m)
        if not rk:
            odrzucone += 1
            continue
        nazwa = str(m.get("longName") or m.get("shortName") or t).replace("|", "/").strip()
        wiersze.append((t, nazwa, rk))
    if not wiersze:
        raise SkanerError("Yahoo nie zwróciło żadnej akcji z GPW (%d nieudanych zapytań)" % bledy)
    if not a.bez_zapisu:
        d = os.path.dirname(a.zapisz)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.zapisz, "w", encoding="utf-8") as fh:
            fh.write("# Spółki GPW i NewConnect według Yahoo Finance, %s. TICKER|Nazwa|RYNEK\n" %
                     R.do_warszawy(R.utc_teraz()).strftime("%Y-%m-%d %H:%M"))
            for w in wiersze:
                fh.write("|".join(w) + "\n")
    n_gpw = sum(1 for w in wiersze if w[2] == "GPW")
    n_nc = sum(1 for w in wiersze if w[2] == "NC")
    print("Sprawdzono %s tickerów, Yahoo zna %s z nich." % (R.liczba(len(kandydaci), 0), R.liczba(len(dane), 0)))
    print("Zostało %d akcji: %d z rynku głównego GPW, %d z NewConnect i %d bez podanego rynku (odrzucone %d: "
          "ETF-y, certyfikaty, obligacje, inne waluty)." % (len(wiersze), n_gpw, n_nc, len(wiersze) - n_gpw - n_nc,
                                                             odrzucone))
    if bledy:
        print("Uwaga: %d zapytań się nie udało, lista może być niepełna." % bledy)
    if not a.bez_zapisu:
        print("Zapisano %s." % a.zapisz)
    return 0


def wybierz_symbole(a):
    """[(TICKER, rynek)] z --symbole, --watchlista albo listy spółek, filtrowane --rynek."""
    if a.symbole:
        return [(R.normalizuj(s), "") for s in a.symbole.split(",") if s.strip()]
    if a.watchlista:
        doc = R.czytaj_json(a.watchlista)
        return [(R.normalizuj(h["symbol"]), h.get("rynek", "")) for h in doc.get("hits") or [] if h.get("symbol")]
    out = [(t, rk) for t, _, rk in czytaj_liste(domyslna_lista(a))]
    if a.rynek != "wszystkie":
        out = [x for x in out if x[1] == a.rynek]
    if a.limit:
        out = out[:a.limit]
    return out


# ---------------------------------------------------------------- dzienny

def rsi(c, n=14):
    if len(c) < n + 1:
        return None
    g = [max(0.0, c[i] - c[i - 1]) for i in range(1, len(c))]
    s = [max(0.0, c[i - 1] - c[i]) for i in range(1, len(c))]
    ag, al = sum(g[:n]) / n, sum(s[:n]) / n
    for i in range(n, len(g)):
        ag = (ag * (n - 1) + g[i]) / n
        al = (al * (n - 1) + s[i]) / n
    return 100 - 100 / (1 + ag / al) if al else 100.0


def zamkniecia_dzienne(s, teraz_utc):
    """[(data, zamknięcie)] pełnych sesji: dzisiejsza dopiero po 17:05."""
    lok = R.do_warszawy(teraz_utc)
    dzis = lok.date()
    dzis_koniec = not R.dzien_sesji(dzis)[0] or lok.time() >= datetime.time(17, 5)
    out = {}
    for ts, c in zip(s["t"], s["c"]):
        if c is None:
            continue
        d = R.do_warszawy(R.utc_z(ts)).date()
        if d > dzis or (d == dzis and not dzis_koniec):
            continue
        out[d] = float(c)
    # Yahoo bywa, że dla ostatniej sesji daje świecę dzienną z close=null, a cenę
    # zamknięcia trzyma tylko w meta (regularMarketPrice/regularMarketTime). Uzupełnij
    # wtedy brakujący dzień, ale tylko po zakończonej sesji i bez nadpisywania danych.
    m = s.get("meta") or {}
    cena, czas = m.get("regularMarketPrice"), m.get("regularMarketTime")
    if cena and czas:
        d = R.do_warszawy(R.utc_z(czas)).date()
        if d not in out and R.dzien_sesji(d)[0] and (d < dzis or (d == dzis and dzis_koniec)) \
                and (not out or d > max(out)):
            out[d] = float(cena)
    return sorted(out.items())


NAZWY = {"wybicie_20d": "wybicie ponad 20-sesyjne maksimum zamknięć", "flaga": "flaga wzrostowa",
         "powrot_nad_sr20": "powrót nad średnią 20-sesyjną", "wyprzedanie": "wyprzedanie (RSI < 30)",
         "odbicie": "odbicie po wyprzedaniu"}


def setupy(c):
    ost = c[-1]
    max20 = max(c[-21:-1])
    sr20 = sum(c[-20:]) / 20.0
    sr20_wcz = sum(c[-21:-1]) / 20.0
    wzrost = c[-6] / c[-16] - 1
    zakres5 = (max(c[-5:]) - min(c[-5:])) / ost
    r, r_wcz = rsi(c), rsi(c[:-1])
    tagi = []
    if ost > max20:
        tagi.append("wybicie_20d")
    if wzrost > 0.10 and zakres5 < 0.05:
        tagi.append("flaga")
    if c[-2] < sr20_wcz and ost > sr20:
        tagi.append("powrot_nad_sr20")
    if r is not None and r < 30:
        tagi.append("wyprzedanie")
    if r_wcz is not None and r_wcz < 30 and ost > c[-2]:
        tagi.append("odbicie")
    return tagi, {"rsi": r, "max20": max20, "sr20": sr20}


def skan_dzienny(dane, symbole, teraz_utc, min_cena, min_obrot):
    hity, daty = [], {}
    licz = {"zadane": len(symbole), "pobrane": 0, "niepłynne": 0, "krótkie": 0, "przeskanowane": 0}
    for t, rk in symbole:
        s = dane.get(t)
        if not s:
            continue
        licz["pobrane"] += 1
        m = s["meta"]
        cena = m.get("regularMarketPrice") or 0
        obrot = cena * (m.get("regularMarketVolume") or 0)
        if cena < min_cena or obrot < min_obrot:
            licz["niepłynne"] += 1
            continue
        zd = zamkniecia_dzienne(s, teraz_utc)
        if len(zd) < 30:
            licz["krótkie"] += 1
            continue
        licz["przeskanowane"] += 1
        c = [x for _, x in zd]
        daty[zd[-1][0]] = daty.get(zd[-1][0], 0) + 1
        tagi, liczby = setupy(c)
        if tagi:
            hity.append({"symbol": t, "rynek": rk or klasyfikuj(m) or "", "setups": tagi, "close": R.r2(c[-1]),
                         "date": zd[-1][0].isoformat(), "rsi": R.r2(liczby["rsi"]), "max20": R.r2(liczby["max20"]),
                         "sr20": R.r2(liczby["sr20"]), "obrot": int(obrot)})
    hity.sort(key=lambda h: -h["obrot"])
    ostatnia = max(daty, key=daty.get) if daty else None
    return hity, licz, ostatnia


def cmd_dzienny(a):
    teraz = R.parsuj_teraz(a.teraz)
    symbole = wybierz_symbole(a)
    postep(a, "zamknięcia dzienne dla %d spółek (%d zapytań spark)..." % (len(symbole), -(-len(symbole) // SPARK_MAX)))
    dane, bledy = pobierz_spark([t for t, _ in symbole], "3mo", "1d", a)
    hity, licz, ostatnia = skan_dzienny(dane, symbole, teraz, a.min_cena, a.min_obrot)
    kom, info = czytaj_komunikaty(a), None
    if kom is not None:
        ref = koniec_sesji_utc(ostatnia) if ostatnia else teraz
        info = oznacz_komunikaty(hity, kom, indeks_nazw(a), ref, teraz, a.komunikaty_dni)
    doc = {"created_by": "gpw-skaner", "mode": "dzienny", "as_of": R.iso(teraz),
           "last_session": ostatnia.isoformat() if ostatnia else None, "counts": licz, "failed_requests": bledy,
           "hits": hity}
    if info is not None:
        doc["komunikaty"] = info
    if not a.bez_zapisu:
        R.zapisz_json(a.zapisz, doc)
    if a.json:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
        return 0 if hity else 1
    print("Skan dzienny GPW, zamknięcia do sesji %s (Yahoo, darmowe, mogą się spóźniać)." % (ostatnia or "?"))
    print("Pobrano %d z %d spółek; %d poniżej progu płynności (cena %s, obrót %s), %d z krótką historią; "
          "przeskanowano %d." % (licz["pobrane"], licz["zadane"], licz["niepłynne"], R.zl(a.min_cena),
                                 R.zl(a.min_obrot, 0), licz["krótkie"], licz["przeskanowane"]))
    if bledy:
        print("CZĘŚCIOWY: %d zapytań się nie udało." % bledy)
    pokaz_komunikaty_podsumowanie(info, a.komunikaty_dni)
    if not hity:
        print("Żaden wykres nie spełnił reguł.")
        return 1
    print("%d wykresów spełnia co najmniej jedną regułę (od największego obrotu):" % len(hity))
    for h in hity[:a.pokaz]:
        print("  %-5s %-3s %12s  %s" % (h["symbol"], h["rynek"], R.zl(h["close"]),
                                        ", ".join(NAZWY[t] for t in h["setups"])))
        pokaz_komunikaty_hitu(h)
    if len(hity) > a.pokaz:
        print("  ... i %d więcej w %s (--pokaz N)." % (len(hity) - a.pokaz, a.zapisz))
    print("Skan to lista wykresów spełniających regułę, a nie lista spółek do kupienia.")
    return 0


# ---------------------------------------------------------------- komunikaty ESPI/EBI

KOM_WIERSZ = re.compile(r"^\s*(\d{2})\.(\d{2})\.(\d{4})\s*(\d{2}):(\d{2})\s*(.+?):\s+(.+?)\s*$")
KOM_STOP = {"sa", "se", "nv", "ag", "ad", "plc", "spolka", "akcyjna", "asi", "ltd", "limited", "inc", "nyrt",
            "as", "ab", "kft", "w", "restrukturyzacji", "likwidacji", "upadlosci"}


def tokeny_nazwy(nazwa):
    """'KGHM POLSKA MIEDŹ SA' -> ('kghm', 'polska', 'miedz'): bez ogonków, kropek i form prawnych."""
    t = nazwa.lower().replace("ł", "l")
    t = "".join(z for z in unicodedata.normalize("NFKD", t) if not unicodedata.combining(z))
    t = re.sub(r"[^a-z0-9 ]", " ", t.replace(".", ""))
    return tuple(w for w in t.split() if len(w) > 1 and w not in KOM_STOP)


def parsuj_komunikaty(tekst):
    """Lista skopiowana z serwisu ESPI/EBI: 'DD.MM.RRRR GG:MMSPÓŁKA: tytuł' w wierszu.
    -> [{"utc", "spolka", "tytul"}]; wiersze w innym formacie są pomijane."""
    out = []
    for w in tekst.splitlines():
        m = KOM_WIERSZ.match(w)
        if not m:
            continue
        d, mies, rok, g, mi, spolka, tytul = m.groups()
        try:
            lok = datetime.datetime(int(rok), int(mies), int(d), int(g), int(mi))
        except ValueError:
            continue
        out.append({"utc": R.z_warszawy(lok), "spolka": spolka.strip(), "tytul": tytul})
    return out


def _zawiera(krotsze, dluzsze):
    """Każde słowo krótszej nazwy jest słowem dłuższej (albo jego początkiem, od 5 liter: KOGENERA)."""
    return all(any(k == d or (len(k) >= 5 and d.startswith(k)) for d in dluzsze) for k in krotsze)


def czytaj_aliasy(sciezka=KOM_ALIASY):
    """{tokeny nazwy: TICKER} z pliku NAZWA|TICKER (# = komentarz)."""
    out = {}
    if os.path.exists(sciezka):
        with open(sciezka, encoding="utf-8") as fh:
            for w in fh:
                w = w.strip()
                if w and not w.startswith("#") and "|" in w:
                    n, t = w.rsplit("|", 1)
                    out[tokeny_nazwy(n)] = t.strip().upper()
    return out


def dopasuj_spolke(nazwa, indeks, aliasy=None):
    """Ticker spółki z komunikatu albo None. indeks: [(TICKER, tokeny nazwy)].
    Najpierw alias, potem zgodność całej nazwy lub tickera, potem zawieranie z najmniejszą liczbą
    nadmiarowych słów; remis = niejednoznaczne, więc bez przypisania."""
    k = tokeny_nazwy(nazwa)
    if not k:
        return None
    if aliasy and k in aliasy:
        return aliasy[k]
    najl, kto = None, []
    for t, n in indeks:
        if k == n or k == (t.lower(),):
            ocena = 0
        elif n and _zawiera(k, n):
            ocena = 1 + len(n) - len(k)
        elif n and _zawiera(n, k):
            ocena = 1 + len(k) - len(n)
        else:
            continue
        if najl is None or ocena < najl:
            najl, kto = ocena, [t]
        elif ocena == najl:
            kto.append(t)
    return kto[0] if len(kto) == 1 else None


def czytaj_komunikaty(a):
    """Komunikaty z --komunikaty (domyślnie gpw/komunikaty.txt, '-' = stdin) albo None, gdy pliku brak."""
    p = a.komunikaty
    if p == "-":
        return parsuj_komunikaty(sys.stdin.read())
    if not p or not os.path.exists(p):
        if p and p != KOM_DOMYSLNY:
            raise SkanerError("brak pliku komunikatów %s" % p)
        return None
    with open(p, encoding="utf-8") as fh:
        return parsuj_komunikaty(fh.read())


def indeks_nazw(a):
    try:
        return [(t, tokeny_nazwy(n)) for t, n, _ in czytaj_liste(domyslna_lista(a))]
    except SkanerError:
        return []


def oznacz_komunikaty(hity, kom, indeks, ref_utc, teraz_utc, dni):
    """Dopisuje hits[].komunikaty z ostatnich `dni` dni (do teraz). po_sesji = opublikowany od
    ref_utc (17:00, aukcja zamknięcia sesji, z której są ceny setupu), więc nie ma go w tej cenie."""
    od = teraz_utc - datetime.timedelta(days=dni)
    mapa, niedop, aliasy = {}, set(), czytaj_aliasy()
    for k in kom:
        if not (od <= k["utc"] <= teraz_utc):
            continue
        t = dopasuj_spolke(k["spolka"], indeks, aliasy)
        if t:
            mapa.setdefault(t, []).append(k)
        else:
            niedop.add(k["spolka"])
    z = 0
    for h in hity:
        lista = sorted(mapa.get(h["symbol"], []), key=lambda k: k["utc"], reverse=True)
        if lista:
            z += 1
            h["komunikaty"] = [{"czas": R.do_warszawy(k["utc"]).strftime("%Y-%m-%d %H:%M"), "spolka": k["spolka"],
                                "tytul": k["tytul"], "po_sesji": k["utc"] >= ref_utc} for k in lista]
    czasy = [k["utc"] for k in kom]
    return {"wczytane": len(kom), "w_oknie": sum(len(v) for v in mapa.values()),
            "spolki_dopasowane": len(mapa), "spolki_niedopasowane": len(niedop),
            "nazwy_niedopasowane": sorted(niedop), "trafienia_z_komunikatem": z,
            "od": R.do_warszawy(min(czasy)).strftime("%Y-%m-%d %H:%M") if czasy else None,
            "do": R.do_warszawy(max(czasy)).strftime("%Y-%m-%d %H:%M") if czasy else None,
            "najnowszy_przed_ref": bool(czasy) and max(czasy) < ref_utc}


def koniec_sesji_utc(d):
    return R.z_warszawy(datetime.datetime.combine(d, datetime.time(17, 0)))


def pokaz_komunikaty_podsumowanie(info, dni):
    if info is None:
        return
    print("Komunikaty ESPI/EBI: wczytano %d (%s - %s); z ostatnich %d dni przypisano do %d spółek, "
          "%d nazw bez jednoznacznej spółki; trafień z komunikatem: %d." % (
              info["wczytane"], info["od"] or "?", info["do"] or "?", dni, info["spolki_dopasowane"],
              info["spolki_niedopasowane"], info["trafienia_z_komunikatem"]))
    if info["najnowszy_przed_ref"]:
        print("Uwaga: najnowszy komunikat jest sprzed zamknięcia sesji; lista może być nieaktualna.")


def pokaz_komunikaty_hitu(h, ile=2):
    for k in (h.get("komunikaty") or [])[:ile]:
        print("         %s %s%s: %s" % ("ESPI/EBI", k["czas"][8:10] + "." + k["czas"][5:7] + " " + k["czas"][11:],
                                       " (PO SESJI)" if k["po_sesji"] else "", k["tytul"][:110]))
    reszta = len(h.get("komunikaty") or []) - ile
    if reszta > 0:
        print("         ... i %d więcej komunikatów w pliku watchlisty." % reszta)


# ---------------------------------------------------------------- orb

def okno_orb(teraz_utc, o, or_minut, cfg):
    """(dzień, cutoff jako datetime warszawski) albo SkanerError z powodem."""
    lok = R.do_warszawy(teraz_utc)
    dzien = lok.date()
    ok, why = R.dzien_sesji(dzien)
    if not ok:
        raise SkanerError("%s: dziś nie ma sesji na GPW (%s)." % (dzien, why))
    start = R.start_sesji(dzien)
    koniec = R.koniec_ciaglych(dzien)
    granica = datetime.datetime.combine(dzien, R.parsuj_hhmm(cfg["no_entries_after"], "no_entries_after"))
    if o:
        cut = datetime.datetime.combine(dzien, R.parsuj_hhmm(o, "--o"))
        if cut > lok:
            raise SkanerError("--o %s jest w przyszłości (teraz %s)." % (o, lok.strftime("%H:%M")))
    else:
        cut = lok
        if lok > granica:
            raise SkanerError("Po %s nie ma nowych wejść (no_entries_after). Aby przejrzeć dzisiejsze wybicia, "
                              "dodaj --o %s." % (R.gg(granica.time()), R.gg(granica.time())))
    cut = min(cut, koniec)
    pierwsza = start + datetime.timedelta(minutes=or_minut, seconds=R.KROK)
    if cut < pierwsza:
        raise SkanerError("Za wcześnie: range %d-minutowy kończy się o %s, pierwsza świeca po nim zamyka się o %s."
                          % (or_minut, R.gg((start + datetime.timedelta(minutes=or_minut)).time()),
                             R.gg(pierwsza.time())))
    return dzien, cut


def swiece_do(s, dzien, cut):
    """Zamknięte świece sesji do chwili cut: lista dict(slot, c, h, l, v, end)."""
    bars = []
    for i, ts in enumerate(s["t"]):
        c = s["c"][i]
        if c is None:
            continue
        bars.append({"t": ts, "o": c, "c": c, "h": (s["h"] or [None] * len(s["t"]))[i] or c,
                     "l": (s["l"] or [None] * len(s["t"]))[i] or c, "v": (s["v"] or [0] * len(s["t"]))[i] or 0})
    sesja = R.swiece_sesji(bars, dzien)
    return [sesja[k] for k in sorted(sesja) if sesja[k]["end"] <= cut]


def pokrycie(bars, dzien, cut):
    slotow = int((cut - R.start_sesji(dzien)).total_seconds()) // R.KROK
    return (len(bars) / float(slotow)) if slotow else 0.0


def orb_kandydat(bars, n_or):
    rng = [b for b in bars if b["slot"] < n_or]
    po = [b for b in bars if b["slot"] >= n_or]
    return bool(rng) and any(b["c"] >= max(x["c"] for x in rng) for b in po)


def orb_hit(bars, n_or):
    rng = [b for b in bars if b["slot"] < n_or]
    if not rng:
        return None
    hi, lo = max(b["h"] for b in rng), min(b["l"] for b in rng)
    for b in bars:
        if b["slot"] >= n_or and b["c"] > hi:
            return {"price": R.r2(b["c"]), "at": R.gg(b["end"].time()), "bar_start": R.gg(b["local"].time()),
                    "bar_index": b["slot"], "or_high": R.r2(hi), "or_low": R.r2(lo),
                    "pct_over": R.r2(100.0 * (b["c"] / hi - 1))}
    return None


def skan_orb(etap1, symbole, dzien, cut, or_minut, min_pokrycie, min_cena, potwierdz, max_potw):
    """etap1 = {T: seria z zamknięciami}; potwierdz(T) -> seria z H/L.
    Zwraca (hity, liczniki)."""
    n_or = or_minut * 60 // R.KROK
    licz = {"zadane": len(symbole), "pobrane": 0, "rzadki_handel": 0, "tanie": 0, "uzywalne": 0,
            "kandydaci": 0, "potwierdzone": 0, "pominiete": 0, "bledy_v8": 0}
    kand = []
    rynki = dict(symbole)
    for t, _ in symbole:
        s = etap1.get(t)
        if not s:
            continue
        licz["pobrane"] += 1
        bars = swiece_do(s, dzien, cut)
        if not bars or pokrycie(bars, dzien, cut) < min_pokrycie or not any(b["slot"] < n_or for b in bars):
            licz["rzadki_handel"] += 1
            continue
        if bars[-1]["c"] < min_cena:
            licz["tanie"] += 1
            continue
        licz["uzywalne"] += 1
        if orb_kandydat(bars, n_or):
            obrot = bars[-1]["c"] * (s["meta"].get("regularMarketVolume") or 0)
            kand.append((obrot, t, rynki.get(t) or klasyfikuj(s["meta"]) or ""))
    licz["kandydaci"] = len(kand)
    kand.sort(key=lambda x: -x[0])
    if max_potw and len(kand) > max_potw:
        licz["pominiete"] = len(kand) - max_potw
        kand = kand[:max_potw]
    hity = []
    for obrot, t, rk in kand:
        try:
            s2 = potwierdz(t)
        except (R.RynekError, SkanerError):
            licz["bledy_v8"] += 1
            continue
        licz["potwierdzone"] += 1
        h = orb_hit(swiece_do(s2, dzien, cut), n_or)
        if h:
            h.update(symbol=t, rynek=rk, obrot=int(obrot))
            hity.append(h)
    hity.sort(key=lambda h: (h["bar_index"], h["symbol"]))
    return hity, licz


def cmd_orb(a):
    cfg = R.czytaj_config(a.config)
    teraz = R.parsuj_teraz(a.teraz)
    dzien, cut = okno_orb(teraz, a.o, a.or_minut, cfg)
    symbole = wybierz_symbole(a)
    postep(a, "etap 1: zamknięcia 5-minutowe dla %d spółek (%d zapytań spark)..." % (
        len(symbole), -(-len(symbole) // SPARK_MAX)))
    etap1, bledy = pobierz_spark([t for t, _ in symbole], "1d", "5m", a)
    licznik = [0]

    def potwierdz(t):
        if licznik[0] and R._ODTWARZANIE is None:
            R._spij(PAUZA)
        licznik[0] += 1
        if licznik[0] % 50 == 0:
            postep(a, "etap 2: %d wykresów v8" % licznik[0])
        txt = R.yahoo_get(R.sciezka_wykresu(t, "1d", "5m"))
        d = json.loads(txt)
        res = ((d.get("chart") or {}).get("result") or [None])[0]
        if not res:
            raise SkanerError("brak wykresu %s" % t)
        return seria(res)

    hity, licz = skan_orb(etap1, symbole, dzien, cut, a.or_minut, a.min_pokrycie, a.min_cena, potwierdz,
                          a.max_potwierdzen)
    kom, info = czytaj_komunikaty(a), None
    if kom is not None:
        ref = koniec_sesji_utc(R.poprzednie_sesje(dzien, 1)[0])
        info = oznacz_komunikaty(hity, kom, indeks_nazw(a), ref, R.z_warszawy(cut), a.komunikaty_dni)
    doc = {"created_by": "gpw-skaner", "mode": "orb", "as_of": R.iso(R.z_warszawy(cut)),
           "date": dzien.isoformat(), "or_minutes": a.or_minut, "counts": licz, "failed_requests": bledy,
           "hits": hity}
    if info is not None:
        doc["komunikaty"] = info
    if not a.bez_zapisu:
        R.zapisz_json(a.zapisz, doc)
    if a.json:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
        return 0 if hity else 1
    print("Skan wybić z opening range, GPW, %s %s: range %d-minutowy (9:00-%s), świece 5-minutowe, Yahoo." % (
        dzien.isoformat(), R.gg(cut.time()), a.or_minut,
        R.gg((R.start_sesji(dzien) + datetime.timedelta(minutes=a.or_minut)).time())))
    print("Pobrano %d z %d wykresów; %d z rzadkim handlem (mniej niż %d%% świec), %d poniżej %s; "
          "używalnych %d; kandydatów %d, potwierdzonych %d." % (
              licz["pobrane"], licz["zadane"], licz["rzadki_handel"], round(a.min_pokrycie * 100), licz["tanie"],
              R.zl(a.min_cena), licz["uzywalne"], licz["kandydaci"], licz["potwierdzone"]))
    if licz["pominiete"]:
        print("CZĘŚCIOWY: %d kandydatów nie sprawdzono (tylko %d najbardziej obracanych; --max-potwierdzen 0 "
              "sprawdza wszystkich)." % (licz["pominiete"], a.max_potwierdzen))
    if bledy or licz["bledy_v8"]:
        print("CZĘŚCIOWY: %d zapytań spark i %d wykresów v8 się nie udało." % (bledy, licz["bledy_v8"]))
    pokaz_komunikaty_podsumowanie(info, a.komunikaty_dni)
    if not hity:
        print("Żaden wykres nie zamknął świecy nad swoim opening range do %s." % R.gg(cut.time()))
        return 1
    print("%d z %d sprawdzonych wykresów zamknęło świecę nad maksimum opening range do %s:" % (
        len(hity), licz["potwierdzone"], R.gg(cut.time())))
    for h in hity[:a.pokaz]:
        print("  %5s  %-5s %-3s %12s  range %s-%s  %s nad" % (
            h["at"], h["symbol"], h["rynek"], R.zl(h["price"]), R.liczba(h["or_low"]), R.liczba(h["or_high"]),
            R.proc(h["pct_over"])))
        pokaz_komunikaty_hitu(h)
    if len(hity) > a.pokaz:
        print("  ... i %d więcej w %s (--pokaz N)." % (len(hity) - a.pokaz, a.zapisz))
    print("Późniejsze wybicie jest bliżej obecnej ceny. Skan to lista wykresów spełniających regułę, "
          "a nie lista spółek do kupienia.")
    print("Dalej: wybierz jedną spółkę, potem /gpw-wejscie TICKER.")
    return 0


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="Skaner wykresów GPW (gpw-skaner).")
    sub = ap.add_subparsers(dest="cmd")

    def wspolne(p, zapis):
        p.add_argument("--teraz", help='udawaj, że jest ten czas warszawski, np. "2026-12-16 10:15"')
        p.add_argument("--offline", metavar="PLIK", help="nagranie odpowiedzi Yahoo zamiast sieci")
        p.add_argument("--nagraj", metavar="PLIK", help="zapisz odpowiedzi Yahoo do pliku (.json.gz)")
        p.add_argument("--zapisz", default=zapis)
        p.add_argument("--bez-zapisu", action="store_true")
        p.add_argument("--json", action="store_true")
        p.add_argument("--spolki", default="gpw/spolki.txt", help="lista spółek (domyślnie gpw/spolki.txt)")
        p.add_argument("--config", default="gpw/config.json")

    def wybor(p):
        p.add_argument("--symbole", help="CDR,PKN,KGH zamiast listy spółek")
        p.add_argument("--watchlista", help="tickery z pliku watchlisty")
        p.add_argument("--rynek", choices=["wszystkie", "GPW", "NC"], default="wszystkie")
        p.add_argument("--limit", type=int, help="tylko pierwsze N spółek z listy")
        p.add_argument("--min-cena", type=float, default=1.0)
        p.add_argument("--pokaz", type=int, default=40)
        p.add_argument("--komunikaty", default=KOM_DOMYSLNY, metavar="PLIK",
                       help="lista komunikatów ESPI/EBI skopiowana z serwisu ('-' = stdin; domyślnie %s, "
                            "jeśli istnieje)" % KOM_DOMYSLNY)
        p.add_argument("--komunikaty-dni", type=int, default=5, help="komunikaty z ostatnich N dni (5)")

    p = sub.add_parser("spolki", help="odśwież listę spółek GPW i NewConnect")
    wspolne(p, "gpw/spolki.txt")
    p.add_argument("--odkryj", action="store_true", help="sprawdź wszystkie trzyznakowe tickery")
    p = sub.add_parser("dzienny", help="skan zamknięć dziennych (przed sesją)")
    wspolne(p, "gpw/watchlista.json")
    wybor(p)
    p.add_argument("--min-obrot", type=float, default=500000.0, help="minimalny obrót ostatniej sesji w zł")
    p = sub.add_parser("orb", help="wybicia z opening range (w trakcie sesji)")
    wspolne(p, "gpw/watchlista.json")
    wybor(p)
    p.add_argument("--o", help="przytnij zegar do HH:MM (czas warszawski)")
    p.add_argument("--or-minut", type=int, default=15)
    p.add_argument("--min-pokrycie", type=float, default=0.6, help="udział slotów ze świecą (0-1)")
    p.add_argument("--max-potwierdzen", type=int, default=100)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        if a.offline:
            R.odtwarzaj(a.offline)
        elif a.nagraj:
            R.nagrywaj()
        if a.cmd != "spolki" and (a.or_minut if a.cmd == "orb" else 15) * 60 % R.KROK:
            raise SkanerError("--or-minut musi być wielokrotnością 5")
        kod = {"spolki": cmd_spolki, "dzienny": cmd_dzienny, "orb": cmd_orb}[a.cmd](a)
        if a.nagraj:
            R.zapisz_nagranie(a.nagraj)
        return kod
    except (R.RynekError, SkanerError) as e:
        print("skaner.py: %s" % e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("skaner.py: przerwano.", file=sys.stderr)
        return 1
    finally:
        R.resetuj_offline()


if __name__ == "__main__":
    sys.exit(main())

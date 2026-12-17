#!/usr/bin/env python3
"""Komunikaty (gpw-komunikaty): porządkuje komunikaty ESPI/EBI wklejone przez
użytkownika (np. skopiowane z espiebi.pap.pl). Przypisuje spółkę, rozpoznaje
rodzaj (wyniki, dywidenda, emisja, wezwanie, umowa, zawieszenie obrotu ...),
nadaje wagę i oznacza to, co dotyczy Twojej watchlisty, planu, alertów albo
otwartej pozycji. Nic nie pobiera z sieci.

    python3 komunikaty.py wklej < tekst.txt            # tekst ze schowka albo pliku
    python3 komunikaty.py wklej --plik tekst.txt
    python3 komunikaty.py wklej --symbol PKN < jeden.txt   # wszystko dla jednej spółki
    python3 komunikaty.py lista                         # dzisiejsze, najważniejsze najpierw
    python3 komunikaty.py lista --wszystkie --symbol CDR
    python3 komunikaty.py sprawdz PKN                   # przed wejściem: czy coś dziś było

Jeden komunikat = linia zaczynająca się datą (17.12.2026 albo 2026-12-17,
z godziną albo bez), z liniami pod nią, które daty nie mają. Tekst bez dat:
każda niepusta linia to osobny komunikat z dzisiejszą datą.

Spółkę rozpoznaje po: ticker w nawiasie "(PKN)", "PKN:" albo "PKN |" na
początku; nazwie z listy spółek (bez polskich znaków i "S.A."); aliasie z
pliku aliasy.txt w tym folderze albo gpw/aliasy.txt (TICKER|nazwa).
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rynek as R  # noqa: E402

TU = os.path.dirname(os.path.abspath(__file__))

RODZAJE = [  # rodzaj, waga, wzorzec (na tytule bez polskich znaków, małe litery), opis; pierwsze dopasowanie wygrywa
    ("zawieszenie", 3, r"zawiesz\w* obrot|wstrzym\w* obrot|wyklucz\w* (akcji |instrument\w* )?z obrotu|zawieszeni\w* notowa",
     "zawieszenie lub wstrzymanie obrotu"),
    ("upadlosc", 3, r"upadlos|restrukturyzac|sanacj|niewyplacaln|uklad\w* z wierzyciel|konwersj\w* wierzytelnosci",
     "upadłość lub restrukturyzacja"),
    ("wezwanie", 3, r"wezwani\w* do (zapisywania|sprzedazy)|wezwani\w* na (sprzedaz|akcje)|przymusow\w* wykup|squeeze",
     "wezwanie, przymusowy wykup"),
    ("strategia", 3, r"opcji strategiczn|strategic (options|review)|przeglad\w* strategiczn|strategi\w* (rozwoju|grupy|spolki|na lata)",
     "strategia, przegląd opcji strategicznych"),
    ("harmonogram", 1, r"harmonogram|terminy? przekazywania|termin\w* publikacji raport|daty? przekazywania|events calendar"
                       r"|kalendarz\w* (raport|wydarzen)", "terminy raportów"),
    ("obligacje", 1, r"obligacj|obligatariusz|\bbonds?\b", "obligacje"),
    ("emisja", 3, r"emisj\w* akcji|akcj\w* nowej emisji|podwyzszeni\w* kapitalu(?! (zakladowego )?(w )?spolk\w* zalezn)"
                  r"|ofert\w* publiczn\w* (akcji|nowych)|ofercie publicznej akcji|budowani\w* ksiegi popytu|book ?building|\babb\b|prawa poboru"
                  r"|subskrypcj\w* akcji|zapis\w* na akcje|capital increase", "emisja akcji, rozwodnienie"),
    ("nowe_akcje", 2, r"(dopuszczeni|wprowadzeni|rejestracj)\w*.{0,80}akcji|akcji .{0,40}(dopuszczeni|wprowadzeni|rejestracj)"
                      r"|wprowadzeni\w* .{0,60}do obrotu|warrant", "nowe akcje w obrocie"),
    ("dywidenda", 2, r"dywiden|przeznaczeni\w* zysku|podzial\w* zysku|wyplat\w* zaliczk|dividend", "dywidenda"),
    ("prognoza", 3, r"prognoz|expects to exceed|guidance", "prognoza wyników"),
    ("badania", 3, r"badani\w* (klinicz|fazy)|\bfaz[aey] (i|ii|iii)\b|skutecznosci|clinical", "wyniki badań klinicznych"),
    ("sprzedaz", 2, r"raport\w* miesieczn|monthly report|przychod\w* .{0,40}(za |w )(\d{1,2}\.20\d\d|styczen|stycz|lut|marz|kwie"
                    r"|maj|czerw|lip|sierp|wrzes|pazdziern|listopad|grud)|dane dotyczace sprzedazy|wynik\w* sprzedazy",
     "sprzedaż miesięczna"),
    ("wyniki", 3, r"raport\w* (kwartaln|polroczn|roczn|okresow)|skonsolidowan\w* raport|wynik\w* finansow"
                  r"|szacunkow\w*.{0,40}(wynik|zysk|przychod|ebitda)|wstepn\w* wynik|\b(qsr|psr|sa-q|sa-p|sa-r|sa-qsr|sa-psr|sa-rs?)\b"
                  r"|\bq[1-4] ?20\d\d\b|\b[ivx]+ kwarta\w* 20\d\d|zysk\w* netto|underlying profit", "wyniki finansowe"),
    ("polaczenie", 2, r"polaczeni\w* (z |spolek|transgraniczn)|zamiarze polaczenia|zamiar\w* polaczenia|transgraniczn\w* polaczeni"
                      r"|przejeci\w* spolki|fuzj|podzial\w* spolki|\boffer settlement\b", "połączenie, przejęcie"),
    ("skup", 2, r"skup\w* akcji wlasn|nabyci\w* akcji wlasn|odkup\w*.{0,30}akcji wlasn|treasury shares|zaproszeni\w* do skladania"
                r" ofert sprzedazy|nabywani\w* akcji w drodze", "skup akcji własnych"),
    ("regulator", 2, r"komisji nadzoru finansowego|\bknf\b|uokik|prezesa urzedu|\brating", "decyzja regulatora, rating"),
    ("spor", 2, r"wyrok|pozew|pozw|powodztw|spor\w* (z |sadow)|arbitraz|ugod|postepowani\w* (sadow|administracyjn|arbitraz)",
     "spór, wyrok, ugoda"),
    ("walne", 1, r"waln\w* zgromadzeni|\b(wza|nwza?|zwza?)\b|uchwal|statut|5% (glosow|of (total )?votes)|general meeting"
                 r"|resolutions|pytani\w* akcjonariusz|dobrych praktyk", "walne zgromadzenie, statut"),
    ("akcjonariat", 2, r"art\.? ?69|art\.? ?19\b|596/2014|\bmar\b|zawiadomieni\w*.{0,60}(akcjonariusz|akcji)|zmian\w* (stanu )?posiadania"
                       r"|liczb\w* glosow|udzial\w* w glosach|transakcj\w* (na akcjach|dotyczac\w* .{0,30}akcji)|obowiazki zarzadcze"
                       r"|nabyci\w* akcji|zbyci\w* akcji|zawiadomieni\w* (od |powszechn|o przekrocz)|notification from|art\.? ?70",
     "akcjonariat, transakcje insiderów"),
    ("premiera", 2, r"premier\w* gry|daty premiery|data premiery|karty gry|sprzedazy gry|wczesnego dostepu|playstation|xbox"
                    r"|nintendo|steam", "premiera produktu, gry"),
    ("audytor", 1, r"audytorsk|bieglego rewidenta|badani\w* sprawozdan", "umowa z audytorem"),
    ("finansowanie", 1, r"kredyt|finansowani|pozyczk|linii? gwarancyjn", "kredyt, finansowanie"),
    ("umowa", 2, r"znaczac\w* umow|umow\w*|kontrakt|zamowieni|zlecen\w*|significant order|porozumieni|list\w* intencyjn|przetarg"
                 r"|wybor\w* oferty|aneks|wspolprac|polecen\w* rozpoczecia|sprzedaz\w* urzadzen|inwestycj", "umowa, kontrakt, inwestycja"),
    ("wladze", 1, r"zarzad|rad\w* nadzorcz|odwolani|powolani|rezygnacj|organow|board of directors", "zarząd, rada nadzorcza"),
]
FUNDUSZ = re.compile(r"\b(FIZ|FIZ ?AN|SFIO|FIO|ETF|NFIZW|TFI|PORTFELOWY)\b|FUNDUSZ\w* INWESTYCYJN", re.I)
WAGI = {3: "WYSOKA", 2: "średnia", 1: "niska"}
FORMY = r"\b(spolka akcyjna|spolka europejska|spolka z ograniczona odpowiedzialnoscia|sp\.? z o\.? ?o\.?|s\.? ?a\.?|s\.? ?e\.?|asi|plc|n\.? ?v\.?|ag|ltd|w restrukturyzacji|w upadlosci|w likwidacji)\b"
DATA = re.compile(r"^\s*(?:(\d{1,2})[./-](\d{1,2})[./-](\d{4})|(\d{4})-(\d{2})-(\d{2}))(?:[ ,T]+(\d{1,2}):(\d{2})(?::\d{2})?)?")


class KomunikatyError(Exception):
    pass


def bez_ogonkow(s):
    s = s.replace("ł", "l").replace("Ł", "L")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s):
    s = bez_ogonkow(s).lower()
    s = re.sub(r"[^\w.\- ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_nazwa(s):
    s = re.sub(FORMY, " ", norm(s))
    return re.sub(r"\s+", " ", re.sub(r"[.\-]", " ", s)).strip()


# ---------------------------------------------------------------- spółki

def czytaj_spolki(sciezki):
    spolki = {}
    for p in sciezki:
        if p and os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                for w in fh:
                    w = w.strip()
                    if w and not w.startswith("#") and "|" in w:
                        cz = w.split("|")
                        spolki.setdefault(cz[0].strip().upper(), cz[1].strip() if len(cz) > 1 else "")
            if spolki:
                break
    return spolki


def czytaj_aliasy(sciezki):
    out = []
    for p in sciezki:
        if p and os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                for w in fh:
                    w = w.strip()
                    if w and not w.startswith("#") and "|" in w:
                        t, n = w.split("|", 1)
                        out.append((t.strip().upper(), n.strip()))
    return out


class Rozpoznawacz:
    """Nazwa w tekście -> ticker. Aliasy; pełna nazwa (też bez "Grupa" na
    początku); nazwa równa tickerowi ("PHN S.A."); początek nazwy, jeśli
    jednoznaczny. Gdy kilka spółek pasuje, rozstrzyga rynek (ESPI = rynek
    główny, EBI = NewConnect), a jeśli nie rozstrzyga, nie zgaduje."""

    def __init__(self, spolki, aliasy=(), rynki=None):
        self.spolki = spolki
        self.rynki = rynki or {}
        pelne = {}
        for t, n in spolki.items():
            k = norm_nazwa(n)
            for wariant in {k, re.sub(r"^grupa ", "", k)}:
                if wariant:
                    pelne.setdefault(wariant, set()).add(t)
        skroty = {}
        for k, ts in pelne.items():
            slowa = k.split()
            for i in range(len(slowa) - 1, 0, -1):
                s = " ".join(slowa[:i])
                if i >= 2 or len(s) >= 5:
                    skroty.setdefault(s, set()).update(ts)
        self.wzorce = [(norm_nazwa(n), {t}, 3) for t, n in aliasy]
        self.wzorce += [(k, ts, 2) for k, ts in pelne.items() if len(k) >= 3]
        self.wzorce += [(k, ts, 1) for k, ts in skroty.items() if k not in pelne]
        self.wzorce.sort(key=lambda w: (-w[2], -len(w[0])))
        self.pelne_nazwy = {t: norm_nazwa(n) for t, n in spolki.items()}

    def _jeden(self, ts, rynek):
        if len(ts) > 1 and rynek:
            ts = {t for t in ts if self.rynki.get(t) == rynek}
        return next(iter(ts)) if len(ts) == 1 else None

    def ticker_nazwy(self, nazwa, rynek=None):
        """Nazwa emitenta z pola ESPI/EBI (np. "INTERCARS", "FASING", "Grupa Kęty
        S.A.", "SIGNIUS/SIGNIUS Spółka Akcyjna") -> ticker. Porównuje całą nazwę,
        nie szuka jej fragmentów w środku, więc "POLSKI HOLDING ROZWOJU" nie
        trafi w Polski Holding Nieruchomości. Fundusze (FIZ, ETF) pomija."""
        nazwa = nazwa.split("/")[0]
        if FUNDUSZ.search(nazwa):
            return None, None
        m = re.search(r"\(([A-Z0-9]{2,5})\)", nazwa)
        if m and m.group(1) in self.spolki:
            return m.group(1), "ticker"
        n = norm_nazwa(nazwa)
        for wz, ts, rodz in self.wzorce:
            if rodz == 3 and wz == n:
                return next(iter(ts)), "alias"
        if n.upper().replace(" ", "") in self.spolki:
            return n.upper().replace(" ", ""), "ticker"
        for wz, ts, rodz in self.wzorce:
            if rodz == 2 and wz == n:
                t = self._jeden(ts, rynek)
                if t:
                    return t, "nazwa"
        c = n.replace(" ", "")
        if len(c) >= 4:
            ts = set()
            for t, p in self.pelne_nazwy.items():
                for w in (p, re.sub(r"^grupa ", "", p)):
                    if w.replace(" ", "").startswith(c):
                        ts.add(t)
            t = self._jeden(ts, rynek)
            if t:
                return t, "początek nazwy"
        for w in dict.fromkeys([n, re.sub(r"^grupa ", "", n)]):  # "GRUPA FORTE" -> Fabryki Mebli FORTE
            if len(w.replace(" ", "")) >= 5:
                wz = re.compile(r"(^| )%s" % re.escape(w))
                t = self._jeden({t for t, p in self.pelne_nazwy.items() if wz.search(p)}, rynek)
                if t:
                    return t, "słowo z nazwy"
        return None, None

    def ticker(self, tekst, rynek=None):
        m = re.search(r"\(([A-Z0-9]{2,5})\)|^\s*([A-Z0-9]{2,5})\s*[:|]", tekst)
        if m:
            t = m.group(1) or m.group(2)
            if t in self.spolki:
                return t, "ticker"
        n = norm_nazwa(tekst)
        if n.upper() in self.spolki:
            return n.upper(), "ticker"
        n = " %s " % n
        for wz, ts, rodz in self.wzorce:
            if " %s " % wz not in n:
                continue
            if len(ts) > 1 and rynek:
                ts = {t for t in ts if self.rynki.get(t) == rynek}
            if len(ts) == 1:
                return next(iter(ts)), {3: "alias", 2: "nazwa", 1: "część nazwy"}[rodz]
        return None, None


# ---------------------------------------------------------------- parsowanie

LINK = re.compile(r"^\s*\[(.+)\]\((https?://[^)\s]+)\)\s*$")
BLOK = re.compile(r"^\s*[*\-•·]?\s*(ESPI|EBI)\s*$", re.I)
SAMA_DATA = re.compile(r"^\s*(?:(\d{1,2})\.(\d{1,2})\.(\d{4})|(\d{4})-(\d{2})-(\d{2}))\s*$")
SAMA_GODZINA = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*$")
SAM_NUMER = re.compile(r"^\s*(\d{1,4}/20\d\d)\s*$")


def tytul_z_linku(w):
    """'[Spółka - tytuł](url)' albo 'Spółka - tytuł' -> (nazwa, tytuł, url)."""
    m = LINK.match(w)
    tekst, url = (m.group(1), m.group(2)) if m else (w.strip(), None)
    tekst = re.sub(r"\s+", " ", tekst).strip()
    if " - " in tekst:
        nazwa, tytul = tekst.split(" - ", 1)
        return nazwa.strip(), tytul.strip(), url
    return None, tekst, url


def rozdziel_espiebi(linie, dzis):
    """Lista ze strony espiebi.pap.pl: linia z datą, potem bloki
    '* ESPI' / godzina / numer / [Spółka - tytuł](link)."""
    out, d, k = [], dzis, None
    for w in linie:
        if not w.strip():
            continue
        m = SAMA_DATA.match(w)
        if m:
            if m.group(1):
                d = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            else:                                 # wyszukiwarka espiebi: 2026-06-18
                d = datetime.date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
            k = None
            continue
        m = BLOK.match(w)
        if m:
            k = {"date": d, "godzina": None, "system": m.group(1).upper(), "numer": None, "nazwa": None,
                 "tytul": None, "url": None}
            out.append(k)
            continue
        if k is None:
            continue                              # nagłówki i menu strony
        if k["godzina"] is None and SAMA_GODZINA.match(w):
            g = SAMA_GODZINA.match(w)
            k["godzina"] = "%d:%s" % (int(g.group(1)), g.group(2))
        elif k["numer"] is None and SAM_NUMER.match(w):
            k["numer"] = SAM_NUMER.match(w).group(1)
        elif k["tytul"] is None and re.match(r"^\s*[-–—]+\s*$", w):
            continue                              # raport okresowy bez numeru: "--"
        elif k["tytul"] is None:
            k["nazwa"], k["tytul"], k["url"] = tytul_z_linku(w)
        else:
            k["tytul"] = (k["tytul"] + " " + w.strip()).strip()
    return [k for k in out if k["tytul"]]


def rozdziel(tekst, dzis):
    """Tekst -> [{date, godzina, system, numer, nazwa, tytul, url}]."""
    linie = [w.rstrip() for w in tekst.replace("\r", "").split("\n")]
    if any(BLOK.match(w) for w in linie):
        return rozdziel_espiebi(linie, dzis)
    wpisy = []
    if not any(DATA.match(w) for w in linie):
        wpisy = [[dzis, None, w] for w in linie if w.strip()]
    else:
        biezacy = None
        for w in linie:
            m = DATA.match(w)
            if m:
                if m.group(1):
                    d = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                else:
                    d = datetime.date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
                g = "%d:%s" % (int(m.group(7)), m.group(8)) if m.group(7) else None
                biezacy = [d, g, w[m.end():].strip(" \t-|;,")]
                wpisy.append(biezacy)
            elif w.strip():
                if biezacy:
                    biezacy[2] = (biezacy[2] + " " + w.strip()).strip()
                else:
                    wpisy.append([dzis, None, w.strip()])
    out = []
    for d, g, t in wpisy:
        t = re.sub(r"\s+", " ", t).strip()
        if not t:
            continue
        m = re.search(r"\[(.+)\]\((https?://[^)\s]+)\)", t)
        url = m.group(2) if m else None
        if m:
            t = (t[:m.start()] + m.group(1) + t[m.end():]).strip()
        out.append({"date": d, "godzina": g, "system": None, "numer": None, "nazwa": None, "tytul": t, "url": url})
    return out


def klasyfikuj(tekst):
    # "PKP Cargo S.A. w restrukturyzacji" to status w nazwie, nie nowa restrukturyzacja
    n = re.sub(r"\b(w likwidacji )?w (restrukturyzacji|likwidacji)\b", " ", norm(tekst))
    for rodzaj, waga, wz, opis in RODZAJE:
        if re.search(wz, n):
            return rodzaj, waga, opis
    return "inne", 1, "inny komunikat"


def system(tekst, rynek):
    t = " %s " % bez_ogonkow(tekst).upper()
    if re.search(r"\bEBI\b", t):
        return "EBI"
    if re.search(r"\bESPI\b", t):
        return "ESPI"
    return "EBI" if rynek == "NC" else "ESPI" if rynek == "GPW" else None


def numer(tekst):
    m = re.search(r"\b(?:nr|numer)\.?\s*(\d{1,4}\s*/\s*20\d\d)|\((\d{1,4}/20\d\d)\)", tekst, re.I)
    return re.sub(r"\s", "", m.group(1) or m.group(2)) if m else None


def przetworz(tekst, dzis, rozp, rynki=None, symbol=None):
    out = []
    for w in rozdziel(tekst, dzis):
        pelny = ("%s - %s" % (w["nazwa"], w["tytul"])) if w["nazwa"] else w["tytul"]
        if symbol:
            t, skad = symbol, "podany"
        else:
            hint = {"ESPI": "GPW", "EBI": "NC"}.get(w["system"])
            if w["nazwa"]:
                t, skad = rozp.ticker_nazwy(w["nazwa"], hint)
            else:
                t, skad = rozp.ticker(pelny, hint)
        rodzaj, waga, opis = klasyfikuj(w["tytul"] if w["nazwa"] else pelny)
        rynek = (rynki or {}).get(t)
        k = {"date": w["date"].isoformat(), "godzina": w["godzina"], "symbol": t,
             "spolka": w["nazwa"] or (rozp.spolki.get(t) if t else None), "rozpoznano": skad,
             "system": w["system"] or system(pelny, rynek), "numer": w["numer"] or numer(pelny),
             "tytul": w["tytul"][:300] if w["nazwa"] else pelny[:300], "url": w["url"],
             "rodzaj": rodzaj, "opis": opis, "waga": waga}
        if not t and FUNDUSZ.search(w["nazwa"] or ""):
            k["emitent"] = "fundusz"
        if k["numer"] and k["godzina"]:
            klucz = "%s|%s|%s|%s" % (k["date"], k["godzina"], k["numer"], norm_nazwa((w["nazwa"] or pelny)[:40]))
        else:
            klucz = "%s|%s|%s" % (k["date"], t, norm(pelny))
        k["id"] = hashlib.sha1(klucz.encode()).hexdigest()[:12]
        out.append(k)
    return out


# ---------------------------------------------------------------- powiązania

def moje_spolki(katalog="gpw"):
    """{ticker: [dlaczego]} z watchlisty, planu, alertów i otwartych pozycji."""
    out = {}

    def dodaj(t, why):
        if t:
            out.setdefault(t, [])
            if why not in out[t]:
                out[t].append(why)

    def czytaj(nazwa):
        p = os.path.join(katalog, nazwa)
        try:
            return R.czytaj_json(p) if os.path.exists(p) else {}
        except R.RynekError:
            return {}

    for h in czytaj("watchlista.json").get("hits", []):
        dodaj(h.get("symbol"), "watchlista")
    dodaj(czytaj("plan.json").get("symbol"), "plan")
    for r in czytaj("alerty.json").get("rules", []):
        dodaj(r.get("symbol"), "alert")
    for t in czytaj("dziennik.json").get("transakcje", []):
        if t.get("status") == "otwarta":
            dodaj(t.get("symbol"), "OTWARTA POZYCJA")
    return out


def linia(k, moje):
    why = moje.get(k["symbol"]) or []
    znak = "!!" if k["waga"] == 3 else " !" if k["waga"] == 2 else "  "
    return "%s %s %5s  %-5s %-8s %-11s %s%s" % (
        znak, k["date"], k["godzina"] or "", k["symbol"] or ("FUND" if k.get("emitent") == "fundusz" else "?"), WAGI[k["waga"]], k["rodzaj"], k["tytul"][:110],
        "  <- %s" % ", ".join(why) if why else "")


# ---------------------------------------------------------------- komendy

def zrodla_spolek(a):
    return [a.spolki, "gpw/spolki.txt", os.path.join(TU, "spolki.txt"),
            os.path.join(TU, "..", "gpw-skaner", "spolki.txt")]


def wczytaj_rozpoznawacz(a):
    sc = [p for p in zrodla_spolek(a) if p and os.path.exists(p)]
    spolki = czytaj_spolki(sc)
    rynki = {}
    if sc:
        with open(sc[0], encoding="utf-8") as fh:
            for w in fh:
                cz = w.strip().split("|")
                if len(cz) >= 3 and not w.startswith("#"):
                    rynki[cz[0].strip().upper()] = cz[2].strip()
    aliasy = czytaj_aliasy([os.path.join(TU, "aliasy.txt"), "gpw/aliasy.txt"])
    return Rozpoznawacz(spolki, aliasy, rynki), rynki, bool(spolki)


def czytaj_baze(p):
    return R.czytaj_json(p) if os.path.exists(p) else {"komunikaty": []}


def cmd_wklej(a):
    dzis = R.do_warszawy(R.parsuj_teraz(a.teraz)).date()
    if a.plik:
        with open(a.plik, encoding="utf-8") as fh:
            tekst = fh.read()
    else:
        tekst = sys.stdin.read()
    if not tekst.strip():
        raise KomunikatyError("pusty tekst: wklej komunikaty (np. skopiowane z espiebi.pap.pl)")
    rozp, rynki, jest_lista = wczytaj_rozpoznawacz(a)
    sym = R.normalizuj(a.symbol) if a.symbol else None
    nowe = przetworz(tekst, dzis, rozp, rynki, sym)
    baza = czytaj_baze(a.baza)
    znane = {k["id"] for k in baza["komunikaty"]}
    dodane = []
    for k in nowe:  # także duplikaty w samej wklejce
        if k["id"] not in znane:
            znane.add(k["id"])
            dodane.append(k)
    for k in dodane:
        k["dodano"] = R.iso(R.parsuj_teraz(a.teraz))
    baza["komunikaty"].extend(dodane)
    R.zapisz_json(a.baza, baza)
    moje = moje_spolki()
    print("Wklejono %d %s: %d %s, %d już było w %s." % (
        len(nowe), R.odmiana(len(nowe), "komunikat", "komunikaty", "komunikatów"), len(dodane),
        R.odmiana(len(dodane), "nowy", "nowe", "nowych"), len(nowe) - len(dodane), a.baza))
    if len(nowe) - len(dodane) and len(baza["komunikaty"]) == len(dodane):
        print("(pominięte to powtórki w samej wklejce)")
    fundusze = [k for k in dodane if k.get("emitent") == "fundusz"]
    reszta = [k for k in dodane if k.get("emitent") != "fundusz"]
    pokaz = reszta
    if len(reszta) > a.pokaz and not a.wszystkie:
        pokaz = [k for k in reszta if k["waga"] == 3 or k["symbol"] in moje]
    for k in sorted(pokaz, key=lambda k: (-k["waga"], k["date"], k["godzina"] or "")):
        print(linia(k, moje))
    if len(pokaz) < len(reszta):
        licz = {}
        for k in reszta:
            licz[k["rodzaj"]] = licz.get(k["rodzaj"], 0) + 1
        print("Pokazano %d o wysokiej wadze albo Twoich spółek z %d; reszta według rodzaju: %s. "
              "Wszystkie: komunikaty.py lista --wszystkie (albo wklej --wszystkie)." % (
                  len(pokaz), len(reszta), ", ".join("%s %d" % kv for kv in sorted(licz.items(), key=lambda kv: -kv[1]))))
    if fundusze:
        print("Komunikaty funduszy (ETF, FIZ): %d, oznaczone FUND i pominięte w tej liście." % len(fundusze))
    nieznane = [k for k in reszta if not k["symbol"]]
    if nieznane:
        nazwy = sorted({k.get("spolka") or "?" for k in nieznane})
        print("Bez rozpoznanej spółki: %d (%s%s). To mogą być emitenci samych obligacji albo spółki spoza listy; "
              "jeśli to akcja, dopisz alias TICKER|nazwa do gpw/aliasy.txt." % (
                  len(nieznane), ", ".join(nazwy[:12]), ", ..." if len(nazwy) > 12 else ""))
    if not jest_lista:
        print("Uwaga: brak listy spółek (gpw-skaner/spolki.txt), więc rozpoznaję tylko tickery i aliasy.")
    wazne = [k for k in dodane if k["symbol"] in moje and k["waga"] >= 2]
    for k in sorted(wazne, key=lambda k: -k["waga"]):
        print("UWAGA %s (%s): %s, %s." % (k["symbol"], ", ".join(moje[k["symbol"]]), k["opis"], WAGI[k["waga"]].lower()))
    print("Rodzaj i waga to dopasowanie słów w tytule, nie ocena treści. Przeczytaj pełny komunikat u źródła.")
    return 0


def cmd_lista(a):
    dzis = R.do_warszawy(R.parsuj_teraz(a.teraz)).date().isoformat()
    ks = czytaj_baze(a.baza)["komunikaty"]
    if not a.wszystkie:
        ks = [k for k in ks if k["date"] == dzis]
    if a.symbol:
        ks = [k for k in ks if k["symbol"] == R.normalizuj(a.symbol)]
    ks = [k for k in ks if k["waga"] >= a.min_waga]
    if a.json:
        print(json.dumps(ks, indent=2, ensure_ascii=False))
        return 0 if ks else 1
    if not ks:
        print("Brak komunikatów%s%s w %s." % ("" if a.wszystkie else " z %s" % dzis,
                                             " dla %s" % a.symbol.upper() if a.symbol else "", a.baza))
        return 1
    moje = moje_spolki()
    for k in sorted(ks, key=lambda k: (-k["waga"], k["date"], k["godzina"] or "")):
        print(linia(k, moje))
    return 0


def cmd_sprawdz(a):
    sym = R.normalizuj(a.symbol)
    lok = R.do_warszawy(R.parsuj_teraz(a.teraz))
    od = (lok.date() - datetime.timedelta(days=a.dni)).isoformat()
    ks = [k for k in czytaj_baze(a.baza)["komunikaty"] if k["symbol"] == sym and k["date"] >= od]
    if not ks:
        print("%s: brak wklejonych komunikatów od %s. To znaczy tylko, że nic nie wklejono, "
              "a nie że spółka nic nie opublikowała." % (sym, od))
        return 1
    for k in sorted(ks, key=lambda k: (k["date"], k["godzina"] or "")):
        print(linia(k, {}))
    naj = max(k["waga"] for k in ks)
    if naj == 3:
        print("Komunikat o wysokiej wadze: kurs może dziś skakać, mieć luki albo obrót może być wstrzymany. "
              "Stop nie chroni przed luką. Przeczytaj komunikat, zanim wejdziesz.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Komunikaty ESPI/EBI wklejane ręcznie (gpw-komunikaty).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("wklej", help="dodaj komunikaty z tekstu (stdin albo --plik)")
    p.add_argument("--plik")
    p.add_argument("--symbol", help="wszystkie komunikaty z tekstu dotyczą tej spółki")
    p.add_argument("--spolki", help="lista spółek TICKER|Nazwa|RYNEK")
    p.add_argument("--pokaz", type=int, default=40, help="powyżej tylu nowych pokaż tylko ważne i Twoje")
    p.add_argument("--wszystkie", action="store_true", help="pokaż wszystkie nowe komunikaty")
    p = sub.add_parser("lista", help="pokaż komunikaty")
    p.add_argument("--wszystkie", action="store_true", help="nie tylko dzisiejsze")
    p.add_argument("--symbol")
    p.add_argument("--min-waga", type=int, default=1, choices=[1, 2, 3])
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("sprawdz", help="komunikaty jednej spółki z ostatnich dni")
    p.add_argument("symbol")
    p.add_argument("--dni", type=int, default=1, help="ile dni wstecz (domyślnie dziś i wczoraj)")
    for p in sub.choices.values():
        p.add_argument("--baza", default="gpw/komunikaty.json")
        p.add_argument("--teraz")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"wklej": cmd_wklej, "lista": cmd_lista, "sprawdz": cmd_sprawdz}[a.cmd](a)
    except (R.RynekError, KomunikatyError, ValueError, OSError) as e:
        print("komunikaty.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

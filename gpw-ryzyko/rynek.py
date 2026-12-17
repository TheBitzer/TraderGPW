"""Wspólny moduł rynku GPW dla skilli gpw-*. Tylko biblioteka standardowa.

Ten sam plik leży w każdym folderze gpw-* (każdy skill działa samodzielnie);
test tests/test_rynek.py pilnuje, żeby kopie były identyczne.

Czas: Warszawa (CET zimą, CEST latem; zmiana w ostatnią niedzielę marca i
października o 1:00 UTC). Liczony tutaj, bez plików stref czasowych.

Sesja (notowania ciągłe akcji, rynek główny i NewConnect):
  8:30-9:00   aukcja otwarcia (Yahoo nie daje tu świec)
  9:00-16:50  notowania ciągłe: 94 świece 5-minutowe, sloty 0..93
  16:50-17:00 aukcja zamknięcia (fixing; Yahoo wkłada jego wolumen do świecy 16:55)
  17:00-17:05 dogrywka po cenie zamknięcia
Skille liczą tylko notowania ciągłe. Kurs zamknięcia (fixing) bywa inny niż
ostatnia transakcja z 16:50.

Dni bez sesji: soboty, niedziele i święta z zasady GPW, sprawdzonej na
notowaniach z lat 2022-2026: 1 i 6 stycznia, Wielki Piątek, Poniedziałek
Wielkanocny, 1 i 3 maja, Boże Ciało, 15 sierpnia, 1 i 11 listopada, 24, 25,
26 i 31 grudnia. GPW może dodać dzień wolny: sprawdź kalendarz na gpw.pl.

Dane: darmowe, nieoficjalne wykresy Yahoo (query2, a przy 429/5xx query1).
Ticker GPW to trzy znaki, np. CDR; Yahoo dopisuje .WA (CDR.WA).
"""

import datetime
import gzip
import json
import math
import os
import re
import time
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (compatible; tradergpw/1.0; +https://github.com/TheBitzer/TraderGPW)"
HOSTS = ("query2", "query1")
BACKOFF = 5.0
EPOCH = datetime.datetime(1970, 1, 1)

OTWARCIE = datetime.time(9, 0)
KONIEC_CIAGLYCH = datetime.time(16, 50)
ZAMKNIECIE = datetime.time(17, 0)
KROK = 300                      # sekundy w świecy 5-minutowej
SLOTY = 94                      # świece notowań ciągłych 9:00-16:50

DOMYSLNE = {
    "no_entries_before": "09:15",
    "no_entries_after": "16:20",
    "flat_by": "16:45",
    "min_reward_risk": 1.0,
}


class RynekError(Exception):
    pass


# ---------------------------------------------------------------- czas

def _ostatnia_niedziela(rok, miesiac):
    d = datetime.date(rok, miesiac + 1, 1) - datetime.timedelta(days=1) if miesiac < 12 else datetime.date(rok, 12, 31)
    return d - datetime.timedelta(days=(d.weekday() + 1) % 7)


def przesuniecie(utc):
    """Godziny od UTC dla Warszawy: +2 latem, +1 zimą (zasada UE)."""
    y = utc.year
    start = datetime.datetime.combine(_ostatnia_niedziela(y, 3), datetime.time(1, 0))
    koniec = datetime.datetime.combine(_ostatnia_niedziela(y, 10), datetime.time(1, 0))
    n = utc.replace(tzinfo=None)
    return 2 if start <= n < koniec else 1


def do_warszawy(utc):
    return utc.replace(tzinfo=None) + datetime.timedelta(hours=przesuniecie(utc))


def z_warszawy(lokalny):
    for off in (2, 1):
        utc = lokalny - datetime.timedelta(hours=off)
        if przesuniecie(utc) == off:
            return utc
    return lokalny - datetime.timedelta(hours=1)


def utc_teraz():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)


def utc_z(ts):
    return EPOCH + datetime.timedelta(seconds=int(ts))


def ts_z(utc):
    return int((utc.replace(tzinfo=None) - EPOCH).total_seconds())


def iso(utc):
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def parsuj_teraz(tekst):
    """--teraz -> UTC. "2026-12-16 10:15" (albo samo 10:15 = dziś) to czas
    warszawski; końcówka Z lub przesunięcie czyni go bezwzględnym."""
    if not tekst:
        return utc_teraz()
    t = tekst.strip()
    if re.match(r"^\d{1,2}:\d{2}$", t):
        t = "%s %s" % (do_warszawy(utc_teraz()).date().isoformat(), t.zfill(5))
    t = re.sub(r"^(\d{4}-\d{2}-\d{2})[ T](\d):", r"\1 0\2:", t)
    t = t.replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(t)
    except ValueError:
        raise RynekError('--teraz chce czasu warszawskiego, np. "2026-12-16 10:15"')
    if dt.tzinfo is None:
        return z_warszawy(dt)
    return (dt - dt.utcoffset()).replace(tzinfo=None)


def parsuj_hhmm(tekst, co):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(tekst))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise RynekError("%s chce godziny jak 16:20, a nie %r" % (co, tekst))
    return datetime.time(int(m.group(1)), int(m.group(2)))


def gg(t):
    """9:15, 16:50: godzina do zdań."""
    return "%d:%02d" % (t.hour, t.minute)


# ---------------------------------------------------------------- kalendarz

def wielkanoc(rok):
    """Niedziela Wielkanocna (algorytm Meeusa/Jonesa/Butchera)."""
    a, b, c = rok % 19, rok // 100, rok % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    miesiac = (h + l - 7 * m + 114) // 31
    dzien = (h + l - 7 * m + 114) % 31 + 1
    return datetime.date(rok, miesiac, dzien)


def swieta(rok):
    """{data: nazwa} dni bez sesji na GPW w danym roku (poza weekendami)."""
    w = wielkanoc(rok)
    stale = {(1, 1): "Nowy Rok", (1, 6): "Trzech Króli", (5, 1): "Święto Pracy",
             (5, 3): "Święto Konstytucji 3 Maja", (8, 15): "Wniebowzięcie NMP",
             (11, 1): "Wszystkich Świętych", (11, 11): "Święto Niepodległości",
             (12, 24): "Wigilia", (12, 25): "Boże Narodzenie", (12, 26): "drugi dzień Świąt",
             (12, 31): "Sylwester (GPW nie pracuje)"}
    out = {datetime.date(rok, m, d): n for (m, d), n in stale.items()}
    out[w - datetime.timedelta(days=2)] = "Wielki Piątek"
    out[w + datetime.timedelta(days=1)] = "Poniedziałek Wielkanocny"
    out[w + datetime.timedelta(days=60)] = "Boże Ciało"
    return out


def dzien_sesji(d):
    """(czy_jest_sesja, powód)."""
    if d.weekday() >= 5:
        return False, "weekend"
    nazwa = swieta(d.year).get(d)
    if nazwa:
        return False, "święto: " + nazwa
    return True, ""


def nastepna_sesja(d):
    n = d + datetime.timedelta(days=1)
    for _ in range(15):
        if dzien_sesji(n)[0]:
            return n
        n += datetime.timedelta(days=1)
    return None


def poprzednie_sesje(d, ile):
    out, n = [], d
    while len(out) < ile:
        n -= datetime.timedelta(days=1)
        if dzien_sesji(n)[0]:
            out.append(n)
    return out


def start_sesji(d):
    return datetime.datetime.combine(d, OTWARCIE)


def koniec_ciaglych(d):
    return datetime.datetime.combine(d, KONIEC_CIAGLYCH)


def slot_na_godzine(t):
    """9:00 -> 0, 9:05 -> 1 ... (pełne 5 minut od otwarcia)."""
    m = (t.hour * 60 + t.minute) - (OTWARCIE.hour * 60 + OTWARCIE.minute)
    return m * 60 // KROK


def godzina_slotu(slot):
    m = OTWARCIE.hour * 60 + OTWARCIE.minute + slot * KROK // 60
    return datetime.time(m // 60, m % 60)


# ---------------------------------------------------------------- tickery

TICKER = re.compile(r"^[A-Z0-9]{2,5}$")


def normalizuj(sym):
    """'cdr', 'CDR.WA' -> 'CDR'."""
    s = str(sym).strip().upper()
    if s.endswith(".WA"):
        s = s[:-3]
    if not TICKER.match(s):
        raise RynekError("%r nie wygląda jak ticker GPW (np. CDR, PKN, 11B)" % sym)
    return s


def yahoo(sym):
    return normalizuj(sym) + ".WA"


# ---------------------------------------------------------------- Yahoo

def _otworz(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _spij(s):
    time.sleep(s)


_ODTWARZANIE = None   # {ścieżka: odpowiedź} z --offline
_NAGRANIE = None      # {ścieżka: odpowiedź} dla --nagraj


def yahoo_get(sciezka):
    """GET z Yahoo: najpierw query2, query1 gdy query2 da 429 lub 5xx.
    Na 429 jedna ponowna próba po BACKOFF sekundach. Z --offline czyta
    nagranie zamiast sieci; z --nagraj zapamiętuje odpowiedź."""
    if _ODTWARZANIE is not None:
        if sciezka not in _ODTWARZANIE:
            raise RynekError("nagranie nie ma odpowiedzi na %s" % sciezka)
        return _ODTWARZANIE[sciezka]
    tekst = _pobierz(sciezka)
    if _NAGRANIE is not None:
        _NAGRANIE[sciezka] = tekst
    return tekst


def _pobierz(sciezka):
    ostatni = "brak odpowiedzi"
    for host in HOSTS:
        url = "https://%s.finance.yahoo.com%s" % (host, sciezka)
        for proba in (0, 1):
            try:
                return _otworz(url)
            except urllib.error.HTTPError as e:
                kod, tresc = e.code, None
                try:
                    if kod == 404:
                        tresc = e.read().decode("utf-8", "replace")
                except Exception:
                    tresc = None
                finally:
                    e.close()
                if kod == 404:
                    if tresc:
                        return tresc
                    raise RynekError("Yahoo nie ma wykresu pod %s (HTTP 404)" % url.split("?")[0])
                ostatni = "HTTP %d" % kod
                if kod == 429 and proba == 0:
                    _spij(BACKOFF)
                    continue
                if kod == 429 or kod >= 500:
                    break
                raise RynekError("Yahoo odpowiedziało HTTP %d dla %s" % (kod, url.split("?")[0]))
            except urllib.error.URLError as e:
                ostatni = "brak połączenia: %s" % (e.reason,)
                break
            except OSError as e:
                ostatni = "błąd sieci: %s" % (e,)
                break
    raise RynekError("Yahoo nie odpowiada (%s na query2 i query1): spróbuj za minutę" % ostatni)


def sciezka_wykresu(sym, zakres, interwal="5m"):
    return "/v8/finance/chart/%s?range=%s&interval=%s" % (yahoo(sym), zakres, interwal)


def parsuj_wykres(tekst, sym):
    """JSON wykresu v8 -> {symbol, meta, bars, prev_close, data_time}.
    Świece z pustym zamknięciem (brak transakcji) są pomijane."""
    try:
        dane = json.loads(tekst) if isinstance(tekst, str) else tekst
        res = dane["chart"]["result"]
    except (ValueError, KeyError, TypeError):
        raise RynekError("Yahoo zwróciło coś nieoczekiwanego dla %s" % sym)
    if not res:
        err = (dane.get("chart") or {}).get("error") or {}
        raise RynekError("Yahoo nie ma danych dla %s: %s" % (sym, err.get("description") or "nieznany ticker"))
    r = res[0] or {}
    meta = r.get("meta") or {}
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0] or {}

    def w(klucz, i):
        arr = q.get(klucz) or []
        return arr[i] if i < len(arr) else None

    bars = []
    for i, t in enumerate(r.get("timestamp") or []):
        c = w("close", i)
        if t is None or c is None:
            continue
        o, h, lo = w("open", i), w("high", i), w("low", i)
        bars.append({"t": int(t), "o": float(c if o is None else o), "h": float(c if h is None else h),
                     "l": float(c if lo is None else lo), "c": float(c), "v": int(w("volume", i) or 0)})
    s = str(meta.get("symbol") or yahoo(sym)).upper()
    return {"symbol": s[:-3] if s.endswith(".WA") else s, "meta": meta, "bars": bars,
            "prev_close": meta.get("previousClose") or meta.get("chartPreviousClose"),
            "data_time": meta.get("regularMarketTime")}


def czytaj_tekst(sciezka):
    if sciezka.endswith(".gz"):
        with gzip.open(sciezka, "rt", encoding="utf-8") as fh:
            return fh.read()
    with open(sciezka, encoding="utf-8") as fh:
        return fh.read()


def odtwarzaj(sciezka):
    """--offline PLIK: odpowiedzi Yahoo z nagrania (.json lub .json.gz,
    słownik {ścieżka zapytania: odpowiedź}) zamiast sieci."""
    global _ODTWARZANIE
    try:
        _ODTWARZANIE = json.loads(czytaj_tekst(sciezka))
    except OSError:
        raise RynekError("brak pliku nagrania %s" % sciezka)
    except ValueError as e:
        raise RynekError("%s to nie jest nagranie Yahoo: %s" % (sciezka, e))
    if not isinstance(_ODTWARZANIE, dict):
        raise RynekError("%s to nie jest nagranie Yahoo (chcę słownika ścieżka -> odpowiedź)" % sciezka)


def nagrywaj():
    """--nagraj PLIK: zapamiętuj każdą odpowiedź Yahoo, by zapisać ją na koniec."""
    global _NAGRANIE
    _NAGRANIE = {}


def zapisz_nagranie(sciezka):
    if _NAGRANIE is None:
        return
    d = os.path.dirname(sciezka)
    if d:
        os.makedirs(d, exist_ok=True)
    tekst = json.dumps(_NAGRANIE, separators=(",", ":"))
    if sciezka.endswith(".gz"):
        with gzip.open(sciezka, "wt", encoding="utf-8") as fh:
            fh.write(tekst)
    else:
        with open(sciezka, "w", encoding="utf-8") as fh:
            fh.write(tekst)


def resetuj_offline():
    global _ODTWARZANIE, _NAGRANIE
    _ODTWARZANIE = _NAGRANIE = None


def wykres(sym, zakres="1d", interwal="5m"):
    sym = normalizuj(sym)
    ch = parsuj_wykres(yahoo_get(sciezka_wykresu(sym, zakres, interwal)), sym)
    if ch["symbol"] != sym:
        raise RynekError("Yahoo zwróciło %s zamiast %s" % (ch["symbol"], sym))
    return ch


def swiece_sesji(bars, dzien, krok=KROK):
    """{slot: świeca} notowań ciągłych 9:00-16:50 danego dnia. Świeca ma
    dodatkowo 'local' (start, czas warszawski), 'end' i 'slot'. Brak świecy
    w slocie = brak transakcji w tych 5 minutach."""
    start = start_sesji(dzien)
    koniec = koniec_ciaglych(dzien)
    out = {}
    for b in bars:
        if b["t"] % krok:
            continue                       # bieżący tick Yahoo (np. 10:49:45) to nie świeca
        lok = do_warszawy(utc_z(b["t"]))
        if lok.date() != dzien or not (start <= lok < koniec):
            continue
        slot = int((lok - start).total_seconds()) // krok
        out[slot] = dict(b, local=lok, end=lok + datetime.timedelta(seconds=krok), slot=slot)
    return out


def dni_w_danych(bars):
    return sorted({do_warszawy(utc_z(b["t"])).date() for b in bars})


# ---------------------------------------------------------------- sesja i koszty

AUKCJA_OTWARCIA = datetime.time(8, 30)
DOGRYWKA_KONIEC = datetime.time(17, 5)


def faza_sesji(lokalny):
    """Faza notowań GPW o danej godzinie warszawskiej: (kod, opis)."""
    d, t = lokalny.date(), lokalny.time()
    jest, powod = dzien_sesji(d)
    if not jest:
        return "brak_sesji", "brak sesji (%s)" % powod
    if t < AUKCJA_OTWARCIA:
        return "przed", "przed sesją (zapisy na aukcję otwarcia od 8:30)"
    if t < OTWARCIE:
        return "aukcja_otwarcia", "faza przed otwarciem, aukcja otwarcia o 9:00"
    if t < KONIEC_CIAGLYCH:
        return "ciagle", "notowania ciągłe (do 16:50)"
    if t < ZAMKNIECIE:
        return "aukcja_zamkniecia", "faza przed zamknięciem, aukcja zamknięcia o 17:00"
    if t < DOGRYWKA_KONIEC:
        return "dogrywka", "dogrywka po cenie zamknięcia (do 17:05)"
    return "po", "po sesji"


def prowizja(wartosc, cfg):
    """Prowizja maklerska od zlecenia o danej wartości: procent z minimum,
    w górę do grosza (ostrożnie). cfg: prowizja_proc, prowizja_min_zl."""
    if wartosc <= 0:
        return 0.0
    p = float(cfg.get("prowizja_proc") or 0) * wartosc / 100.0
    p = max(p, float(cfg.get("prowizja_min_zl") or 0))
    return math.ceil(round(p * 100, 6)) / 100.0


# ---------------------------------------------------------------- pliki i liczby

def czytaj_config(sciezka, domyslne=None):
    cfg = dict(DOMYSLNE if domyslne is None else domyslne)
    if sciezka and os.path.exists(sciezka):
        try:
            with open(sciezka, encoding="utf-8") as fh:
                doc = json.load(fh)
        except ValueError as e:
            raise RynekError("%s to nie jest poprawny JSON: %s" % (sciezka, e))
        for k in list(cfg):
            if doc.get(k) not in (None, ""):
                cfg[k] = doc[k]
        for k, v in doc.items():
            cfg.setdefault(k, v)
    return cfg


def czytaj_json(sciezka):
    try:
        with open(sciezka, encoding="utf-8") as fh:
            return json.load(fh)
    except OSError:
        raise RynekError("brak pliku %s" % sciezka)
    except ValueError as e:
        raise RynekError("%s to nie jest poprawny JSON: %s" % (sciezka, e))


def zapisz_json(sciezka, doc):
    d = os.path.dirname(sciezka)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(sciezka, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def r2(x):
    return None if x is None else round(float(x), 2) + 0.0


def liczba(x, miejsca=2):
    """1234.5 -> '1 234,50' (polski zapis)."""
    s = "{:,.{p}f}".format(float(x), p=miejsca)
    return s.replace(",", " ").replace(".", ",")


def odmiana(n, jeden, kilka, wiele):
    """1 świeca, 2 świece, 5 świec, 22 świece, 12 świec."""
    n = abs(int(n))
    if n == 1:
        return jeden
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return kilka
    return wiele


def zl(x, miejsca=2):
    return liczba(x, miejsca) + " zł"


def proc(x, znak=True, miejsca=2):
    s = ("%+.*f" if znak else "%.*f") % (miejsca, x)
    return s.replace(".", ",") + "%"

"""Etap 3: wyniki kwartalne z nagrań odpowiedzi Yahoo (2026-12-16, bez sieci)."""
import contextlib
import datetime
import io
import json
import os
import shutil
import tempfile
import unittest

from _zaladuj import nagranie, zaladuj

W = zaladuj("gpw-wyniki", "wyniki.py")
D = datetime.date.fromisoformat


def uruchom(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        kod = W.main(argv)
    return kod, out.getvalue(), err.getvalue()


class Terminy(unittest.TestCase):
    def test_rynek_glowny(self):
        self.assertEqual(W.termin(D("2026-03-31"), "GPW")[0], D("2026-05-30"))
        self.assertEqual(W.termin(D("2026-06-30"), "GPW")[0], D("2026-09-30"))
        self.assertEqual(W.termin(D("2026-09-30"), "GPW")[0], D("2026-11-29"))
        d, opis = W.termin(D("2026-12-31"), "GPW")
        self.assertEqual(d, D("2027-03-01"))
        self.assertIn("2027-04-30", opis)

    def test_newconnect(self):
        self.assertEqual(W.termin(D("2026-06-30"), "NC")[0], D("2026-08-14"))
        self.assertIn("2027-05-31", W.termin(D("2026-12-31"), "NC")[1])

    def test_kwartaly(self):
        self.assertEqual(W.nastepny_kwartal(D("2026-09-30")), D("2026-12-31"))
        self.assertEqual(W.nastepny_kwartal(D("2026-12-31")), D("2027-03-31"))
        self.assertEqual(W.kwartal("2026-06-30"), "II kw. 2026")
        self.assertEqual(W.kwota(1234567890), "1,23 mld zł")
        self.assertEqual(W.kwota(-94380), "-94,38 tys. zł")


class Wyniki(unittest.TestCase):
    def setUp(self):
        self.stary = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self.stary)
        shutil.rmtree(self.tmp)

    def test_pkn(self):
        kod, out, _ = uruchom(["pokaz", "PKN", "--teraz", "2026-12-16 18:00", "--json",
                               "--offline", nagranie("wyniki-PKN.json.gz")])
        self.assertEqual(kod, 0)
        a = json.loads(out)
        self.assertEqual((a["ostatni"], a["porownanie"], a["rynek"]), ("2026-09-30", "2025-09-30", "GPW"))
        self.assertEqual(a["rr"]["zysk_netto"], 160.9)
        self.assertEqual(a["rr"]["przychody"], 31.1)
        self.assertEqual((a["wskazniki"]["cz"], a["wskazniki"]["cwk"]), (8.3, 0.91))
        self.assertEqual((a["nastepny_okres"], a["termin"]), ("2026-12-31", "2027-03-01"))
        self.assertEqual(a["uwagi"], [])

    def test_cdr_dane_nieaktualne(self):
        kod, out, _ = uruchom(["pokaz", "CDR", "--teraz", "2026-12-16 18:00",
                               "--offline", nagranie("wyniki-CDR.json.gz")])
        self.assertEqual(kod, 0)
        self.assertIn("II kw. 2026", out)
        self.assertIn("C/Z 44,2", out)
        self.assertIn("minął 2026-11-29", out)

    def test_raport_wkrotce(self):
        # ten sam CDR, gdyby był 20 listopada: raport za III kw. najpóźniej 29.11, za 9 dni
        _, out, _ = uruchom(["pokaz", "CDR", "--teraz", "2026-11-20 18:00", "--json",
                             "--offline", nagranie("wyniki-CDR.json.gz")])
        uwagi = json.loads(out)["uwagi"]
        self.assertTrue(any("w ciągu 9 dni" in u for u in uwagi), uwagi)

    def test_lista(self):
        kod, out, _ = uruchom(["lista", "--symbole", "PKN,CDR,PKO,KGH,ALE,4MB,XYZQ", "--teraz", "2026-12-16 18:00",
                               "--zapisz", "--offline", nagranie("wyniki-lista.json.gz")])
        self.assertEqual(kod, 0)
        with open("gpw/wyniki.json", encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(sorted(doc["spolki"]), ["4MB", "ALE", "CDR", "KGH", "PKN", "PKO"])
        self.assertEqual(doc["spolki"]["4MB"]["rynek"], "NC")
        self.assertEqual(doc["spolki"]["4MB"]["termin"], "2026-11-14")
        self.assertIn("Brak wyników: XYZQ", out)

    def test_strata(self):
        dane = {"quarterlyOperatingRevenue": {"2026-06-30": 100.0, "2025-06-30": 120.0},
                "quarterlyNetIncome": {"2026-06-30": -10.0, "2025-06-30": 5.0},
                "quarterlyOrdinarySharesNumber": {"2026-06-30": 10.0}}
        a = W.analiza(dane, 3.0, "NC", D("2026-07-01"))
        self.assertEqual(a["rr"], {"przychody": -16.7, "zysk_netto": -300.0})
        self.assertIn("Ostatni kwartał ze stratą netto.", a["uwagi"])
        self.assertIsNone(a["wskazniki"]["zysk_12m"])


if __name__ == "__main__":
    unittest.main()


K = zaladuj("gpw-komunikaty", "komunikaty.py")
Y = zaladuj("gpw-ryzyko", "ryzyko.py")


def uruchom_mod(mod, argv, wejscie=None):
    import sys
    out, err = io.StringIO(), io.StringIO()
    stary = sys.stdin
    if wejscie is not None:
        sys.stdin = io.StringIO(wejscie)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            kod = mod.main(argv)
    finally:
        sys.stdin = stary
    return kod, out.getvalue(), err.getvalue()


class Komunikaty(unittest.TestCase):
    def setUp(self):
        self.stary = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)
        os.makedirs("gpw")
        with open("gpw/watchlista.json", "w") as fh:
            json.dump({"hits": [{"symbol": "CDR"}, {"symbol": "KGH"}]}, fh)
        with open("gpw/dziennik.json", "w") as fh:
            json.dump({"transakcje": [{"symbol": "PKN", "status": "otwarta", "date": "2026-12-17"}]}, fh)

    def tearDown(self):
        os.chdir(self.stary)
        shutil.rmtree(self.tmp)

    def wklej(self, teraz="2026-12-17 09:10"):
        return uruchom_mod(K, ["wklej", "--plik", nagranie("espi-wklejka.txt"), "--teraz", teraz])

    def test_wklejka_espiebi(self):
        kod, out, _ = self.wklej()
        self.assertEqual(kod, 0)
        with open("gpw/komunikaty.json", encoding="utf-8") as fh:
            ks = json.load(fh)["komunikaty"]
        got = [(k["symbol"], k["rodzaj"], k["waga"], k["system"], k["numer"], k["godzina"]) for k in ks]
        self.assertEqual(got, [
            ("PKN", "umowa", 2, "ESPI", "87/2026", "8:31"),
            ("CDR", "wyniki", 3, "ESPI", "41/2026", "8:12"),
            ("KGH", "wladze", 1, "ESPI", "30/2026", "18:40"),
            ("4MB", "akcjonariat", 2, "EBI", "12/2026", "17:55"),
            ("PKO", "dywidenda", 2, "ESPI", "55/2026", "9:02"),
            (None, "zawieszenie", 3, "ESPI", "3/2026", "7:59"),
        ])
        self.assertIn("Powołanie członka Zarządu", ks[2]["tytul"])     # linia pod datą dołączona
        self.assertIn("UWAGA PKN (OTWARTA POZYCJA)", out)
        self.assertIn("UWAGA CDR (watchlista): wyniki finansowe", out)
        self.assertIn("Bez rozpoznanej spółki: 1", out)
        _, out, _ = self.wklej("2026-12-17 09:20")
        self.assertIn("0 nowych, 6 już było", out)

    def test_bez_dat_i_symbol(self):
        _, out, _ = uruchom_mod(K, ["wklej", "--teraz", "2026-12-17 10:00"],
                                "Zarząd Dino Polska informuje o skupie akcji własnych\n"
                                "LPP: wypłata zaliczki na poczet dywidendy\n")
        self.assertIn("2 nowe", out)
        self.assertRegex(out, r"DNP +średnia +skup")
        self.assertRegex(out, r"LPP +średnia +dywidenda")
        uruchom_mod(K, ["wklej", "--symbol", "ale", "--teraz", "2026-12-17 10:00"], "Ogłoszenie wezwania do zapisywania się na sprzedaż akcji\n")
        kod, out, _ = uruchom_mod(K, ["sprawdz", "ALE", "--teraz", "2026-12-17 11:00"])
        self.assertEqual(kod, 0)
        self.assertIn("wezwanie", out)
        self.assertIn("Stop nie chroni przed luką", out)
        kod, out, _ = uruchom_mod(K, ["sprawdz", "KGH", "--teraz", "2026-12-17 11:00"])
        self.assertEqual(kod, 1)
        self.assertIn("nic nie wklejono", out)

    def test_lista(self):
        self.wklej()
        kod, out, _ = uruchom_mod(K, ["lista", "--teraz", "2026-12-17 12:00", "--min-waga", "2", "--json"])
        ks = json.loads(out)
        self.assertEqual([k["symbol"] for k in ks], ["PKN", "CDR", "PKO", None])     # tylko dzisiejsze, waga >= 2

    def test_ryzyko_ostrzega(self):
        self.wklej()
        u = Y.komunikaty_spolki("gpw/komunikaty.json", "CDR", D("2026-12-17"))
        self.assertEqual(len(u), 1)
        self.assertIn("wyniki finansowe", u[0])
        self.assertEqual(Y.komunikaty_spolki("gpw/komunikaty.json", "PKN", D("2026-12-17")), [])   # waga średnia
        self.assertEqual(Y.komunikaty_spolki("gpw/komunikaty.json", "CDR", D("2026-12-19")), [])   # za stary

    def test_prawdziwa_wklejka_espiebi(self):
        # skopiowane przez użytkownika ze strony espiebi.pap.pl 17.12.2026
        kod, out, _ = uruchom_mod(K, ["wklej", "--plik", nagranie("espiebi-2026-12-17.txt"),
                                      "--teraz", "2026-12-17 08:00"])
        self.assertEqual(kod, 0)
        self.assertIn("Wklejono 30 komunikatów: 30 nowych", out)
        self.assertNotIn("Bez rozpoznanej spółki", out)
        with open("gpw/komunikaty.json", encoding="utf-8") as fh:
            ks = json.load(fh)["komunikaty"]
        self.assertEqual([(k["symbol"], k["rodzaj"]) for k in ks], [
            ("EMP", "akcjonariat"), ("LET", "umowa"), ("DVL", "umowa"), ("DBE", "spor"), ("TAR", "akcjonariat"),
            ("KTY", "prognoza"), ("FHB", "umowa"), ("FHB", "wladze"), ("ATC", "umowa"), ("PGM", "akcjonariat"),
            ("MON", "umowa"), ("PGM", "akcjonariat"), ("MON", "skup"), ("ING", "finansowanie"), ("ATT", "walne"),
            ("PHN", "obligacje"), ("PHN", "obligacje"), ("TRK", "finansowanie"), ("MLM", "audytor"),
            ("MRC", "polaczenie"), ("CWA", "walne"), ("CAV", "obligacje"), ("DVL", "obligacje"),
            ("CFS", "finansowanie"), ("DOM", "obligacje"), ("IDM", "umowa"), ("GOB", "finansowanie"),
            ("BFT", "akcjonariat"), ("VOT", "walne"), ("MNC", "akcjonariat")])
        pierwszy, mlm = ks[0], ks[18]
        self.assertEqual((pierwszy["date"], pierwszy["godzina"], pierwszy["numer"], pierwszy["system"]),
                         ("2026-12-17", "0:06", "24/2026", "ESPI"))
        self.assertEqual(pierwszy["url"], "https://espiebi.pap.pl/node/744860")
        self.assertEqual(pierwszy["spolka"], "Emplocity S.A.")
        self.assertEqual((mlm["system"], mlm["date"]), ("EBI", "2026-12-16"))
        self.assertTrue(mlm["tytul"].startswith("Podpisanie przez emitenta"))

    def test_wklejka_tekstowa_espiebi(self):
        # zwykły tekst (bez linków) skopiowany ze strony espiebi.pap.pl, wycinek z 600 komunikatów 10-17.12.2026
        kod, out, _ = uruchom_mod(K, ["wklej", "--plik", nagranie("espiebi-tekst-2026-12.txt"),
                                      "--teraz", "2026-12-17 08:00"])
        self.assertEqual(kod, 0)
        self.assertIn("Wklejono 20 komunikatów: 20 nowych", out)
        self.assertIn("Komunikaty funduszy (ETF, FIZ): 1", out)
        with open("gpw/komunikaty.json", encoding="utf-8") as fh:
            ks = json.load(fh)["komunikaty"]
        para = {(k["spolka"], k["symbol"] or ("FUND" if k.get("emitent") == "fundusz" else None), k["rodzaj"]) for k in ks}
        for oczekiwane in [
                ("INTERCARS", "CAR", "akcjonariat"),            # art. 19 MAR, nazwa bez spacji
                ("KOGENERA", "KGN", "wladze"),                   # początek nazwy
                ("ŚNIEZKA", "SKA", "akcjonariat"),
                ("ECHO", "ECH", "walne"),
                ("FASING", "FSG", "inne"),
                ("MENNICA", "MNC", "akcjonariat"),
                ("PGE POLSKA GRUPA ENERGETYCZNA S.A.", "PGE", "akcjonariat"),
                ("PKP CARGO S.A. W RESTRUKTURYZACJI", "PKP", "walne"),
                ("AMREST", "EAT", "dywidenda"),                  # dywidenda, choć w tytule są "wyniki"
                ("RYVU THERAPEUTICS S.A.", "RVU", "badania"),
                ("PZU ETF GOLD PORTFELOWY FIZ", "FUND", "inne"),
                ("PKO BANK HIPOTECZNY S.A.", None, "harmonogram"),  # emitent samych obligacji
                ("POLSKI HOLDING ROZWOJU S.A.", None, "umowa"),     # nie Polski Holding Nieruchomości
                ("Dark Point Games SA", None, "audytor")]:          # nie Games Operators
            self.assertIn(oczekiwane, para)
        # ta sama wklejka drugi raz nic nie dodaje
        kod, out, _ = uruchom_mod(K, ["wklej", "--plik", nagranie("espiebi-tekst-2026-12.txt"),
                                      "--teraz", "2026-12-17 08:05"])
        self.assertIn("0 nowych, 20 już było", out)

    def test_duza_wklejka_pokazuje_wazne(self):
        bloki = "\n".join("ESPI\n10:%02d\n%d/2026\nBUMECH S.A. - Zmiany w Radzie Nadzorczej %d" % (i, i, i)
                          for i in range(45))
        tekst = "16.12.2026\n" + bloki + "\nESPI\n11:00\n99/2026\nBUMECH S.A. - Wezwanie do zapisywania się na sprzedaż akcji\n"
        with open("wkl.txt", "w", encoding="utf-8") as fh:
            fh.write(tekst)
        kod, out, _ = uruchom_mod(K, ["wklej", "--plik", "wkl.txt", "--teraz", "2026-12-17 08:00"])
        self.assertEqual(kod, 0)
        self.assertIn("Wklejono 46 komunikatów: 46 nowych", out)
        self.assertIn("Pokazano 1 o wysokiej wadze", out)
        self.assertIn("wladze 45", out)

    def test_rodzaje_z_duzej_wklejki(self):
        for tytul, rodzaj in [
                ("Zawiadomienie w trybie art. 69 ustawy o ofercie publicznej", "akcjonariat"),
                ("Zmiana terminów zapisów w ofercie publicznej akcji serii G", "emisja"),
                ("Oddelegowanie Członka Rady Nadzorczej do czasowego wykonywania czynności Prezesa Zarządu "
                 "PKP Cargo S.A. w restrukturyzacji", "wladze"),
                ("Złożenie wniosku o restrukturyzację", "upadlosc"),
                ("Informacja poufna - decyzja Zarządu w sprawie planowanego przeznaczenia zysku netto za 2026 rok",
                 "dywidenda"),
                ("Informacja o szacunkowych skonsolidowanych przychodach ze sprzedaży w listopadzie 2026 roku", "sprzedaz"),
                ("Daty przekazywania raportów okresowych w 2027 r.", "harmonogram"),
                ("Skonsolidowany raport półroczny PSr", "wyniki")]:
            self.assertEqual(K.klasyfikuj(tytul)[0], rodzaj, tytul)

    def test_raport_bez_numeru(self):
        # raporty okresowe mają zamiast numeru "--"
        ks = K.rozdziel("10.12.2026\n\n    ESPI\n    17:09\n    -- \n    GRUPA FORTE S.A. - Skonsolidowany raport półroczny PSr\n",
                        datetime.date(2026, 12, 17))
        self.assertEqual(len(ks), 1)
        self.assertEqual((ks[0]["numer"], ks[0]["nazwa"], ks[0]["tytul"]),
                         (None, "GRUPA FORTE S.A.", "Skonsolidowany raport półroczny PSr"))
        r = K.Rozpoznawacz({"FTE": "Fabryki Mebli FORTE S.A."})
        self.assertEqual(r.ticker_nazwy("GRUPA FORTE S.A.")[0], "FTE")

    def test_archiwum_spolki_z_wyszukiwarki(self):
        # wyszukiwarka espiebi dla jednej spółki: daty jako 2026-06-18, nagłówek "Data od:"
        kod, out, _ = uruchom_mod(K, ["wklej", "--plik", nagranie("espiebi-kety-archiwum.txt"),
                                      "--teraz", "2026-12-17 08:00"])
        self.assertEqual(kod, 0)
        self.assertIn("Wklejono 30 komunikatów: 30 nowych", out)
        with open("gpw/komunikaty.json", encoding="utf-8") as fh:
            ks = json.load(fh)["komunikaty"]
        self.assertEqual({k["symbol"] for k in ks}, {"KTY"})
        self.assertEqual((ks[0]["date"], ks[0]["godzina"], ks[0]["rodzaj"]), ("2026-06-18", "17:42", "dywidenda"))
        self.assertEqual(ks[-1]["date"], "2024-11-14")
        strategia = [k for k in ks if k["rodzaj"] == "strategia"]
        self.assertEqual([(k["date"], k["numer"]) for k in strategia], [("2025-04-22", "12/2025")])
        self.assertEqual(sum(k["rodzaj"] == "akcjonariat" for k in ks), 13)

    def test_rozpoznawanie_nazw(self):
        r = K.Rozpoznawacz({"CDR": "CD Projekt Red S.A.", "PKO": "Powszechna Kasa Oszczednosci Bank Polski Spólka Akcyjna",
                            "PEO": "Bank Polska Kasa Opieki S.A.", "ALE": "Allegro.eu S.A."}, [("XYZ", "Inna Nazwa SE")])
        self.assertEqual(r.ticker("CD PROJEKT SPÓŁKA AKCYJNA wyniki")[0], "CDR")
        self.assertEqual(r.ticker("BANK POLSKA KASA OPIEKI SPÓŁKA AKCYJNA")[0], "PEO")
        self.assertEqual(r.ticker("ALLEGRO.EU SOCIÉTÉ ANONYME")[0], "ALE")
        self.assertEqual(r.ticker("INNA NAZWA SE ogłasza")[0], "XYZ")
        self.assertEqual(r.ticker("Zupełnie Obca Firma")[0], None)
        r = K.Rozpoznawacz({"MNC": "Mennica Polska S.A.", "MNS": "Mennica Skarbowa S.A.", "KTY": "Grupa Kety S.A.",
                            "PHN": "Polski Holding Nieruchomosci S.A."}, rynki={"MNC": "GPW", "MNS": "NC"})
        self.assertEqual(r.ticker("MENNICA")[0], None)                 # dwie Mennice: bez zgadywania
        self.assertEqual(r.ticker("MENNICA", "GPW")[0], "MNC")         # ESPI = rynek główny
        self.assertEqual(r.ticker("KETY")[0], "KTY")
        self.assertEqual(r.ticker("PHN S.A.")[0], "PHN")

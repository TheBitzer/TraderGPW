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

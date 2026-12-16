"""Etap 2: budżet, ryzyko i alerty. Bez sieci: płynność i ceny z nagrań sesji 2026-12-16."""
import contextlib
import datetime
import io
import json
import os
import shutil
import tempfile
import unittest

from _zaladuj import nagranie, zaladuj

R = zaladuj("gpw-skaner", "rynek.py")
B = zaladuj("gpw-budzet", "budzet.py")
Y = zaladuj("gpw-ryzyko", "ryzyko.py")
A = zaladuj("gpw-alerty", "alerty.py")

PLAN = {"created_by": "gpw-wyjscie", "symbol": "PKN", "date": "2026-12-16", "side": "buy", "setup": "orb",
        "entry": 114.48, "entry_time": "10:35", "entry_bar": 19, "stop": 113.8, "stop_rule": "or_mid",
        "target": 115.16, "target_r": 1.0, "target_rule": "1R", "risk_per_share": 0.68, "flat_by": "16:45",
        "currency": "PLN"}
CFG = {"budzet": 10000, "max_strata_na_transakcje_zl": 100}
DZIEN = nagranie("pkn-1d-5m.json.gz")
OBROT = nagranie("pkn-2mo-1d.json.gz")


def uruchom(mod, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        kod = mod.main(argv)
    return kod, out.getvalue(), err.getvalue()


def pisz(sciezka, doc):
    os.makedirs(os.path.dirname(sciezka), exist_ok=True)
    with open(sciezka, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def czytaj(sciezka):
    with open(sciezka, encoding="utf-8") as fh:
        return json.load(fh)


class WKatalogu(unittest.TestCase):
    def setUp(self):
        self.stary = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)
        pisz("gpw/plan.json", PLAN)

    def tearDown(self):
        os.chdir(self.stary)
        shutil.rmtree(self.tmp)

    def config(self, **zmiany):
        pisz("gpw/config.json", dict(CFG, **zmiany))


class Rynek(unittest.TestCase):
    def test_prowizja(self):
        cfg = {"prowizja_proc": 0.39, "prowizja_min_zl": 5}
        self.assertEqual(R.prowizja(7212.24, cfg), 28.13)     # 28,1277 w górę do grosza
        self.assertEqual(R.prowizja(500, cfg), 5.0)           # minimum
        self.assertEqual(R.prowizja(0, cfg), 0.0)
        self.assertEqual(R.prowizja(1000, {"prowizja_proc": 0, "prowizja_min_zl": 0}), 0.0)

    def test_fazy_sesji(self):
        f = lambda t: R.faza_sesji(datetime.datetime.fromisoformat(t))[0]
        self.assertEqual(f("2026-12-16 08:10"), "przed")
        self.assertEqual(f("2026-12-16 08:45"), "aukcja_otwarcia")
        self.assertEqual(f("2026-12-16 09:00"), "ciagle")
        self.assertEqual(f("2026-12-16 16:55"), "aukcja_zamkniecia")
        self.assertEqual(f("2026-12-16 17:02"), "dogrywka")
        self.assertEqual(f("2026-12-16 17:30"), "po")
        self.assertEqual(f("2026-12-19 10:00"), "brak_sesji")   # sobota
        self.assertEqual(f("2026-12-24 10:00"), "brak_sesji")   # Wigilia

    def test_teraz_bez_zera(self):
        self.assertEqual(R.parsuj_teraz("2026-12-16 9:10"), R.parsuj_teraz("2026-12-16 09:10"))


class Budzet(WKatalogu):
    def test_bez_ustawien_odmawia(self):
        kod, _, err = uruchom(B, ["oblicz", "--teraz", "2026-12-16 10:40", "--bez-plynnosci"])
        self.assertEqual(kod, 1)
        self.assertIn("budzet.py ustaw", err)

    def test_prowizja_zjada_cel_1r(self):
        uruchom(B, ["ustaw", "--budzet", "10000", "--max-strata", "100"])
        kod, out, _ = uruchom(B, ["oblicz", "--teraz", "2026-12-16 10:40", "--bez-plynnosci", "--zapisz"])
        self.assertEqual(kod, 1)
        self.assertIn("ODMOWA", out)
        self.assertFalse(os.path.exists("gpw/zlecenie.json"))
        _, out, _ = uruchom(B, ["oblicz", "--teraz", "2026-12-16 10:40", "--bez-plynnosci", "--json"])
        z = json.loads(out)
        self.assertEqual((z["qty"], z["decyduje"], z["max_strata"]), (63, "strata", 98.94))
        self.assertEqual((z["prowizja_kupno"], z["prowizja_stop"], z["wynik_na_celu"]), (28.13, 27.97, -13.59))
        self.assertEqual(z["prog_prowizji"], 115.37)

    def test_bez_prowizji_z_plynnoscia(self):
        self.config(prowizja_proc=0, prowizja_min_zl=0)
        kod, out, _ = uruchom(B, ["oblicz", "--teraz", "2026-12-16 10:40", "--offline", OBROT, "--zapisz"])
        self.assertEqual(kod, 0, out)
        z = czytaj("gpw/zlecenie.json")
        self.assertEqual((z["qty"], z["decyduje"], z["type"], z["limit_price"]), (65, "pozycja", "limit", 114.48))
        self.assertEqual(z["max_strata"], 44.2)
        self.assertEqual(z["rr_netto"], 1.0)
        self.assertEqual(round(z["sredni_obrot"]), 175547178)
        g = {x["nazwa"]: x["akcje"] for x in z["granice"]}
        self.assertEqual(g, {"strata": 147, "pozycja": 65, "zlecenie": 69, "gotowka": 78, "plynnosc": 76671})

    def test_plynnosc_decyduje(self):
        self.config(prowizja_proc=0, prowizja_min_zl=0, max_udzial_w_obrocie_proc=0.001)
        _, out, _ = uruchom(B, ["oblicz", "--teraz", "2026-12-16 10:40", "--offline", OBROT, "--json"])
        z = json.loads(out)
        self.assertEqual((z["decyduje"], z["qty"]), ("plynnosc", 15))

    def test_plan_z_innego_dnia(self):
        self.config()
        kod, _, err = uruchom(B, ["oblicz", "--teraz", "2026-12-17 10:40", "--bez-plynnosci"])
        self.assertEqual(kod, 1)
        self.assertIn("nowy plan", err)

    def test_pcr_ze_swieza_cena(self):
        self.config(prowizja_proc=0, prowizja_min_zl=0, min_reward_risk=0)
        pisz("gpw/ceny.json", {"ceny": {"PKN": {"cena": 114.9, "czas": "2026-12-16T09:38:00Z"}}})
        _, out, _ = uruchom(B, ["oblicz", "--teraz", "2026-12-16 10:40", "--pcr", "--bez-plynnosci", "--json"])
        z = json.loads(out)
        self.assertEqual((z["entry"], z["type"]), (114.9, "pcr"))
        self.assertEqual(z["granice"][0]["akcje"], 90)      # 100 / (114,90 - 113,80)

    def test_zablokowana_spolka(self):
        self.config()
        uruchom(B, ["ustaw", "--zablokuj", "pkn,cdr"])
        self.assertEqual(czytaj("gpw/config.json")["zablokowane"], ["CDR", "PKN"])
        kod, _, err = uruchom(B, ["oblicz", "--teraz", "2026-12-16 10:40", "--bez-plynnosci"])
        self.assertEqual(kod, 1)
        self.assertIn("zablokowanych", err)


class Ryzyko(WKatalogu):
    def zlecenie(self, **cfg):
        self.config(prowizja_proc=0, prowizja_min_zl=0, **cfg)
        kod, out, _ = uruchom(B, ["oblicz", "--teraz", "2026-12-16 10:40", "--offline", OBROT, "--zapisz"])
        self.assertEqual(kod, 0, out)

    def test_pass_i_odcisk(self):
        self.zlecenie()
        kod, out, _ = uruchom(Y, ["sprawdz", "--teraz", "2026-12-16 10:40"])
        self.assertEqual(kod, 0, out)
        self.assertTrue(out.startswith("PASS"))
        w = czytaj("gpw/stan/ryzyko.json")["werdykty"][0]
        self.assertEqual((w["wynik"], w["odcisk"]), ("PASS", Y.odcisk(czytaj("gpw/zlecenie.json"))))

    def test_okno_i_dzien(self):
        self.zlecenie()
        for teraz, powod in (("2026-12-16 09:10", "przed 9:15"), ("2026-12-16 16:30", "po 16:20"),
                             ("2026-12-16 17:30", "po sesji"), ("2026-12-19 10:10", "weekend")):
            kod, out, _ = uruchom(Y, ["sprawdz", "--teraz", teraz, "--bez-zapisu"])
            self.assertEqual(kod, 1)
            self.assertIn(powod, out)

    def test_strata_i_rr_z_prowizja(self):
        self.zlecenie()
        self.config(prowizja_proc=0.39, prowizja_min_zl=5, max_strata_na_transakcje_zl=50)
        kod, out, _ = uruchom(Y, ["sprawdz", "--teraz", "2026-12-16 10:40", "--bez-zapisu", "--json"])
        w = json.loads(out)
        self.assertEqual(kod, 1)
        self.assertTrue(any(p.startswith("strata:") for p in w["powody"]))
        self.assertTrue(any(p.startswith("zysk:ryzyko:") for p in w["powody"]))
        self.assertEqual(w["liczby"]["strata"], 102.08)    # 65 x 0,68 + 29,03 + 28,85

    def test_dziennik_i_limity_dnia(self):
        self.zlecenie(max_strata_dzienna_zl=80)
        uruchom(Y, ["sprawdz", "--teraz", "2026-12-16 10:40"])
        kod, out, _ = uruchom(Y, ["wykonane", "--teraz", "2026-12-16 10:41"])
        self.assertEqual(kod, 0)
        self.assertNotIn("ominęło", out)
        t = czytaj("gpw/dziennik.json")["transakcje"][0]
        self.assertEqual((t["id"], t["qty"], t["max_loss"], t["sprawdzone"]), ("2026-12-16-PKN-1", 65, 44.2, True))
        kod, out, _ = uruchom(Y, ["sprawdz", "--teraz", "2026-12-16 10:45", "--bez-zapisu", "--json"])
        powody = json.loads(out)["powody"]
        self.assertTrue(any(p.startswith("duplikat") for p in powody))
        self.assertTrue(any(p.startswith("dzienna strata") for p in powody))
        self.assertTrue(any(p.startswith("gotówka") for p in powody))
        # sprzedaż posiadanych akcji przechodzi zawsze, nawet po sesji
        pisz("gpw/sprzedaz.json", {"symbol": "PKN", "date": "2026-12-16", "side": "sell", "qty": 65, "type": "pkc"})
        kod, _, _ = uruchom(Y, ["sprawdz", "--plik", "gpw/sprzedaz.json", "--teraz", "2026-12-16 17:30",
                                "--bez-zapisu"])
        self.assertEqual(kod, 0)
        pisz("gpw/sprzedaz.json", {"symbol": "PKN", "date": "2026-12-16", "side": "sell", "qty": 66, "type": "pkc"})
        kod, _, _ = uruchom(Y, ["sprawdz", "--plik", "gpw/sprzedaz.json", "--teraz", "2026-12-16 11:00",
                                "--bez-zapisu"])
        self.assertEqual(kod, 1)
        # zamknięcie z prowizją 0,39% min 5 zł
        self.config(prowizja_proc=0.39, prowizja_min_zl=5, max_strata_dzienna_zl=80)
        uruchom(Y, ["zamknij", "PKN", "--cena", "113.80", "--teraz", "2026-12-16 11:30"])
        t = czytaj("gpw/dziennik.json")["transakcje"][0]
        self.assertEqual((t["status"], t["prowizja_sprzedaz"], t["wynik_netto"]), ("zamknieta", 28.85, -73.05))
        _, out, _ = uruchom(Y, ["dzien", "--teraz", "2026-12-16 11:31", "--json"])
        d = json.loads(out)
        self.assertEqual((d["wejscia"], d["zuzyta_strata"], d["wynik_netto"]), (1, 73.05, -73.05))

    def test_wykonane_bez_pass(self):
        self.zlecenie()
        _, out, _ = uruchom(Y, ["wykonane", "--teraz", "2026-12-16 10:41", "--cena", "114.6"])
        self.assertIn("ominęło", out)
        self.assertFalse(czytaj("gpw/dziennik.json")["transakcje"][0]["sprawdzone"])


class Alerty(WKatalogu):
    def sprawdz(self, godzina):
        return uruchom(A, ["sprawdz", "--teraz", "2026-12-16 " + godzina, "--offline", DZIEN, "--zapisz-ceny"])

    def test_plan_na_sesji_pkn(self):
        uruchom(A, ["dodaj", "--z-planu", "--teraz", "2026-12-16 10:40"])
        ids = [r["id"] for r in czytaj("gpw/alerty.json")["rules"]]
        self.assertEqual(ids, ["pkn-plan-stop", "pkn-plan-cel", "pkn-zamknij-do"])
        kod, out, _ = self.sprawdz("11:00")
        self.assertEqual(kod, 1)
        self.assertIn("PKN 114,58 zł (11:00)", out)
        kod, out, _ = self.sprawdz("12:00")
        self.assertEqual(kod, 0)
        self.assertIn("PKN CEL 115,16 zł: świeca 11:35 doszła do 115,22 zł", out)
        kod, out, _ = self.sprawdz("12:05")             # dzwoni raz
        self.assertEqual(kod, 1)
        kod, out, _ = self.sprawdz("16:46")
        self.assertEqual(kod, 0)
        self.assertIn("zamknij pozycję PKN", out)
        c = czytaj("gpw/ceny.json")["ceny"]["PKN"]
        self.assertEqual(c["poprzednie_zamkniecie"], 114.3)

    def test_licza_sie_swiece_od_godziny_od(self):
        # minimum PKN przed 10:35 to 113,30 zł, po 10:35 już tylko 114,24 zł
        uruchom(A, ["dodaj", "--symbol", "PKN", "--ponizej", "113.5", "--od", "09:00", "--data", "2026-12-16"])
        uruchom(A, ["dodaj", "--symbol", "PKN", "--stop", "113.8", "--od", "10:35", "--data", "2026-12-16"])
        _, out, _ = self.sprawdz("16:46")
        self.assertIn("PKN poniżej 113,50 zł", out)
        self.assertNotIn("STOP", out)

    def test_proc_i_reset(self):
        uruchom(A, ["dodaj", "--symbol", "PKN", "--proc", "2", "--kierunek", "gora"])
        kod, out, _ = self.sprawdz("14:00")
        self.assertEqual(kod, 0)
        self.assertIn("+2,10% od wczorajszego zamknięcia", out)
        kod, _, _ = self.sprawdz("14:05")
        self.assertEqual(kod, 1)
        uruchom(A, ["reset", "pkn-proc-2.0-gora"])
        kod, _, _ = self.sprawdz("14:05")
        self.assertEqual(kod, 0)

    def test_zegar_i_swieto(self):
        kod, out, _ = uruchom(A, ["zegar", "--teraz", "2026-12-24 10:00"])
        self.assertEqual(kod, 1)
        self.assertIn("Wigilia", out)
        self.assertIn("2026-12-28", out)
        uruchom(A, ["dodaj", "--dzwonek"])
        kod, _, _ = uruchom(A, ["sprawdz", "--teraz", "2026-12-24 10:00"])
        self.assertEqual(kod, 1)
        kod, out, _ = uruchom(A, ["sprawdz", "--teraz", "2026-12-16 09:01"])
        self.assertEqual(kod, 0)


if __name__ == "__main__":
    unittest.main()

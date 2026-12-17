"""Testy na nagraniach prawdziwych odpowiedzi Yahoo z sesji 2026-12-16 (bez sieci)."""
import contextlib
import datetime
import io
import json
import os
import shutil
import tempfile
import unittest

from _zaladuj import nagranie, zaladuj

S = zaladuj("gpw-skaner", "skaner.py")
W = zaladuj("gpw-wejscie", "wejscie.py")
X = zaladuj("gpw-wyjscie", "wyjscie.py")
H = zaladuj("gpw-wehikul", "wehikul.py")


def czytaj(sciezka):
    with open(sciezka, encoding="utf-8") as fh:
        return json.load(fh)


def pisz(sciezka, doc):
    with open(sciezka, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def uruchom(mod, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        kod = mod.main(argv)
    return kod, out.getvalue(), err.getvalue()


class WKatalogu(unittest.TestCase):
    def setUp(self):
        self.stary = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)

    def tearDown(self):
        os.chdir(self.stary)
        shutil.rmtree(self.tmp)


class Skaner(WKatalogu):
    W20 = "ALE,ALR,BDX,CCC,CDR,CPS,DNP,JSW,KGH,KRU,KTY,LPP,MBK,OPL,PCO,PEO,PGE,PKN,PKO,PZU,SPL,ZAB,XTB,ACP,BHW"

    def test_orb_na_nagraniu(self):
        kod, out, _ = uruchom(S, ["orb", "--symbole", self.W20, "--teraz", "2026-12-16 18:00", "--o", "16:20",
                                  "--offline", nagranie("orb-2026-12-16.json.gz")])
        self.assertEqual(kod, 0)
        doc = czytaj("gpw/watchlista.json")
        self.assertEqual(doc["counts"]["pobrane"], 23)
        self.assertEqual(len(doc["hits"]), 11)
        pierwszy = doc["hits"][0]
        self.assertEqual((pierwszy["symbol"], pierwszy["at"], pierwszy["price"]), ("KRU", "9:25", 322.0))
        pkn = [h for h in doc["hits"] if h["symbol"] == "PKN"][0]
        self.assertEqual((pkn["at"], pkn["price"], pkn["or_high"], pkn["or_low"]), ("10:35", 114.48, 114.3, 113.3))
        self.assertIn("11 z 18 sprawdzonych", out)

    def test_orb_przycina_zegar(self):
        kod, _, _ = uruchom(S, ["orb", "--symbole", self.W20, "--teraz", "2026-12-16 18:00", "--o", "10:00",
                                "--offline", nagranie("orb-2026-12-16.json.gz"), "--json"])
        doc = czytaj("gpw/watchlista.json")
        self.assertEqual([h["symbol"] for h in doc["hits"]], ["KRU", "ALE", "BDX", "JSW"])

    def test_orb_odmawia_poza_oknem(self):
        for teraz, fraza in (("2026-12-19 10:00", "weekend"), ("2026-12-16 09:10", "Za wcześnie"),
                             ("2026-12-16 16:30", "Po 16:20"), ("2026-12-24 10:00", "Wigilia")):
            kod, _, err = uruchom(S, ["orb", "--symbole", "PKN", "--teraz", teraz])
            self.assertEqual(kod, 1)
            self.assertIn(fraza, err)

    def test_dzienny_na_nagraniu(self):
        kod, out, _ = uruchom(S, ["dzienny", "--symbole", self.W20, "--teraz", "2026-12-16 18:00",
                                  "--offline", nagranie("dzienny-2026-12-16.json.gz")])
        self.assertEqual(kod, 0)
        doc = czytaj("gpw/watchlista.json")
        tagi = {h["symbol"]: h["setups"] for h in doc["hits"]}
        self.assertEqual(tagi["KGH"], ["flaga"])
        self.assertEqual(tagi["PGE"], ["powrot_nad_sr20"])
        self.assertIn("wyprzedanie", tagi["PKO"])
        self.assertEqual(doc["last_session"], "2026-12-16")

    def test_dzienny_w_trakcie_sesji_pomija_dzisiejsza_swiece(self):
        uruchom(S, ["dzienny", "--symbole", self.W20, "--teraz", "2026-12-16 12:00",
                    "--offline", nagranie("dzienny-2026-12-16.json.gz")])
        self.assertEqual(czytaj("gpw/watchlista.json")["last_session"], "2026-12-15")

    def test_dzienny_uzupelnia_puste_zamkniecie_z_meta(self):
        # Yahoo 17.12.2026 rano: świeca 16.12 z close=null, cena tylko w meta.
        t = [1796889600, 1796976000, 1797235200, 1797321600, 1797408000]
        s = {"t": t, "c": [117.7, 112.74, 116.3, 114.3, None],
             "meta": {"regularMarketPrice": 116.06, "regularMarketTime": 1797437030}}
        rano = S.R.parsuj_teraz("2026-12-17 08:05")
        zd = S.zamkniecia_dzienne(s, rano)
        self.assertEqual(zd[-1][0].isoformat(), "2026-12-16")
        self.assertEqual(zd[-1][1], 116.06)
        # W trakcie sesji 16.12 meta to cena bieżąca, nie zamknięcie: bez uzupełnienia.
        s["meta"]["regularMarketTime"] = 1797417000
        w_trakcie = S.R.parsuj_teraz("2026-12-16 12:00")
        self.assertEqual(S.zamkniecia_dzienne(s, w_trakcie)[-1][0].isoformat(), "2026-12-15")

    KOMUNIKATY = (
        "    17.12.2026 07:10Zabka: Ogłoszenie o zwołaniu Nadzwyczajnego Walnego Zgromadzenia Zabka Group\n"
        "    16.12.2026 21:09KETY: Prognoza wybranych, skonsolidowanych wyników na rok 2027\n"
        "    16.12.2026 15:29KGHM POLSKA MIEDŹ SA: Główne założenia Budżetu na rok 2027\n"
        "    16.12.2026 14:09PGE POLSKA GRUPA ENERGETYCZNA S.A.: Informacja o transakcjach w trybie art. 19 MAR\n"
        "    04.12.2026 13:15PKO BANK POLSKI S.A.: Daty przekazywania raportów okresowych w 2027 r.\n"
        "    16.12.2026 16:45MENNICA: Zamówienie znacznej wartości\n"
        "    16.12.2026 16:00ENERGY S.A.: Zawarcie umowy\n"
        "śmieci bez daty\n")

    def test_dopasowanie_nazw_z_komunikatow(self):
        idx = [(t, S.tokeny_nazwy(n)) for t, n, _ in S.czytaj_liste(S.LISTA_SKILLA)]
        al = S.czytaj_aliasy()
        for nazwa, t in [("Zabka", "ZAB"), ("KETY", "KTY"), ("KOGENERA", "KGN"), ("BUMECH S.A.", "BMC"),
                         ("BUMECH DEFENSE PARTNERS S.A.", "BDF"), ("KGHM POLSKA MIEDŹ SA", "KGH"),
                         ("cyber_Folks S.A.", "CBF"), ("PKP CARGO S.A. W RESTRUKTURYZACJI", "PKP"),
                         ("ORLEN S.A.", "PKN"), ("PKO BANK POLSKI S.A.", "PKO"), ("MENNICA", "MNC"),
                         ("ENERGY S.A.", None)]:
            self.assertEqual(S.dopasuj_spolke(nazwa, idx, al), t, nazwa)

    def test_dzienny_z_komunikatami(self):
        os.makedirs("gpw")
        with open("gpw/komunikaty.txt", "w", encoding="utf-8") as fh:
            fh.write(self.KOMUNIKATY)
        kod, out, _ = uruchom(S, ["dzienny", "--symbole", self.W20, "--teraz", "2026-12-17 08:05",
                                  "--offline", nagranie("dzienny-2026-12-16.json.gz")])
        self.assertEqual(kod, 0)
        doc = czytaj("gpw/watchlista.json")
        self.assertEqual(doc["komunikaty"]["wczytane"], 7)
        hity = {h["symbol"]: h for h in doc["hits"]}
        kty = hity["KTY"]["komunikaty"]
        self.assertEqual((kty[0]["czas"], kty[0]["po_sesji"]), ("2026-12-16 21:09", True))
        self.assertFalse(hity["KGH"]["komunikaty"][0]["po_sesji"])
        self.assertNotIn("komunikaty", hity["PKO"])          # starszy niż 5 dni
        self.assertIn("(PO SESJI): Prognoza", out)

    def test_bez_pliku_komunikatow_bez_zmian(self):
        uruchom(S, ["dzienny", "--symbole", self.W20, "--teraz", "2026-12-16 18:00",
                    "--offline", nagranie("dzienny-2026-12-16.json.gz")])
        self.assertNotIn("komunikaty", czytaj("gpw/watchlista.json"))

    def test_setupy_na_zamknieciach(self):
        c = [100.0] * 30 + [101.0]
        self.assertIn("wybicie_20d", S.setupy(c)[0])
        spadki = [100.0 - i for i in range(30)]
        self.assertIn("wyprzedanie", S.setupy(spadki)[0])

    def test_klasyfikacja_rynku(self):
        k = S.klasyfikuj
        self.assertEqual(k({"instrumentType": "EQUITY", "currency": "PLN", "shortName": "CDR C.XWAR PLN"}), "GPW")
        self.assertEqual(k({"instrumentType": "EQUITY", "currency": "PLN", "shortName": "ABC C.XNCO PLN"}), "NC")
        self.assertEqual(k({"instrumentType": "EQUITY", "currency": "PLN", "shortName": "ALLEGRO.EU SA"}), "?")
        self.assertIsNone(k({"instrumentType": "ETF", "currency": "PLN", "shortName": "ETFBW20TR C.WETP PLN"}))
        self.assertIsNone(k({"instrumentType": "EQUITY", "currency": "EUR", "shortName": "X C.XWAR EUR"}))


class Wejscie(WKatalogu):
    def stan(self, sym, teraz, *dod):
        kod, out, _ = uruchom(W, ["sprawdz", sym, "--offline", nagranie("%s-1d-5m.json.gz" % sym.lower()),
                                  "--teraz", "2026-12-16 " + teraz, "--json"] + list(dod))
        return kod, json.loads(out)

    def test_przebieg_dnia_pkn(self):
        self.assertEqual(self.stan("PKN", "08:50")[1]["phase"], "pre-open")
        self.assertEqual(self.stan("PKN", "09:10")[1]["phase"], "forming")
        kod, r = self.stan("PKN", "10:34")
        self.assertEqual((kod, r["status"], r["last"]["close"]), (1, "waiting", 114.26))
        kod, r = self.stan("PKN", "10:36")
        self.assertEqual(kod, 0)
        self.assertEqual(r["opening_range"], {"high": 114.3, "low": 113.3, "minutes": 15, "bars": 3, "of": 3,
                                              "complete": True, "avg_volume": r["opening_range"]["avg_volume"]})
        self.assertEqual((r["trigger"]["time"], r["trigger"]["bar_index"], r["trigger"]["price"]),
                         ("10:35", 18, 114.48))

    def test_cdr_wygasa_po_16_20(self):
        self.assertEqual(self.stan("CDR", "16:00")[1]["status"], "waiting")
        r = self.stan("CDR", "16:25")[1]
        self.assertEqual(r["status"], "expired")
        self.assertIn("16:20", r["reason"])

    def test_poziom(self):
        kod, r = self.stan("CDR", "16:00", "--setup", "poziom", "--poziom", "299")
        self.assertEqual((kod, r["status"], r["level"]), (0, "triggered", 299.0))
        self.assertGreater(r["trigger"]["price"], 299.0)

    def test_obserwuj_na_symulowanym_zegarze(self):
        kod, out, _ = uruchom(W, ["obserwuj", "PKN", "--offline", nagranie("pkn-1d-5m.json.gz"),
                                  "--teraz", "2026-12-16 08:55", "--out", "gpw/wejscie.json"])
        self.assertEqual(kod, 0)
        self.assertIn("SYGNAŁ: zamknięcie nad 114,30 zł", out)
        doc = czytaj("gpw/wejscie.json")
        self.assertEqual((doc["status"], doc["time"], doc["price"], doc["currency"]),
                         ("triggered", "10:35", 114.48, "PLN"))

    def test_weekend(self):
        ch = {"symbol": "PKN", "bars": [], "prev_close": None, "data_time": None}
        r = W.ocen(ch, datetime.datetime(2026, 12, 19, 10, 0))
        self.assertEqual((r["status"], r["next_open"]), ("no-data", "2026-12-21 09:00"))


class Wyjscie(WKatalogu):
    ORR = {"high": 114.3, "low": 113.3, "minutes": 15}

    def test_srodek_range_i_1r(self):
        stop, _, cel, _, rr = X.policz(114.48, "or-mid", "1R", self.ORR)
        self.assertEqual((stop, cel, round(rr, 2)), (113.8, 115.16, 1.0))

    def test_domyslne_2r_i_minimum(self):
        stop, _, cel, _, _ = X.policz(114.48, "or-min", "2R", self.ORR)
        self.assertEqual((stop, cel), (113.3, 116.84))

    def test_odmowy(self):
        for stop, cel, fraza in (("cena:115", "2R", "nad wejściem"), ("cena:114.40", "2R", "spread"),
                                 ("or-mid", "cena:114", "pod wejściem"), ("xyz", "2R", "--stop")):
            with self.assertRaises(X.WyjscieError) as e:
                X.policz(114.48, stop, cel, self.ORR)
            self.assertIn(fraza, str(e.exception))

    def test_plan_z_pliku_wejscia(self):
        os.makedirs("gpw")
        pisz("gpw/wejscie.json", {"symbol": "PKN", "status": "triggered", "price": 114.48, "date": "2026-12-16",
                                  "time": "10:35", "bar_index": 18, "setup": "orb", "opening_range": self.ORR})
        kod, out, _ = uruchom(X, ["plan", "--cel", "1R", "--zapisz"])
        self.assertEqual(kod, 0)
        p = czytaj("gpw/plan.json")
        self.assertEqual((p["stop"], p["target"], p["risk_per_share"], p["flat_by"], p["entry_bar"]),
                         (113.8, 115.16, 0.68, "16:45", 18))
        self.assertIn("Stop to plan, a nie gwarancja", out)

    def test_atr_ze_swiec_sesji(self):
        os.makedirs("gpw")
        pisz("gpw/wejscie.json", {"symbol": "PKN", "status": "triggered", "price": 114.48, "date": "2026-12-16", "time": "10:35",
                   "bar_index": 18, "setup": "orb", "opening_range": self.ORR})
        kod, out, _ = uruchom(X, ["plan", "--stop", "atr:1.5", "--offline", nagranie("pkn-1d-5m.json.gz"), "--json"])
        self.assertEqual(kod, 0)
        self.assertEqual(json.loads(out)["stop"], 114.0)


class Wehikul(WKatalogu):
    PLAN = {"symbol": "PKN", "date": "2026-12-16", "entry": 114.48, "stop": 113.8, "target": 115.16,
            "target_r": 1.0, "entry_time": "10:35", "entry_bar": 18, "setup": "orb", "stop_rule": "or-mid",
            "opening_range": {"high": 114.3, "low": 113.3, "minutes": 15}, "flat_by": "16:45"}

    def test_pkn_10000_przebiegow(self):
        os.makedirs("gpw")
        pisz("gpw/plan.json", self.PLAN)
        kod, out, _ = uruchom(H, ["uruchom", "--offline", nagranie("pkn-60d-5m.json.gz"), "--json"])
        self.assertEqual(kod, 0)
        d = json.loads(out)
        mc, h = d["mc"], d["history"]
        self.assertEqual((d["sessions_used"], mc["until"], mc["bars_left"], mc["seed"]), (59, "16:45", 74, 19))
        self.assertEqual((mc["p_target"], mc["p_stop"], mc["p_neither"]), (0.4132, 0.5819, 0.0049))
        self.assertEqual((h["triggered"], h["target"], h["stop"], h["neither"]), (34, 13, 17, 4))
        self.assertTrue(d["verdict"].startswith("Lekko w stronę stopu"))

    def test_powtarzalne_z_tym_samym_ziarnem(self):
        os.makedirs("gpw")
        pisz("gpw/plan.json", self.PLAN)
        a = json.loads(uruchom(H, ["uruchom", "--offline", nagranie("pkn-60d-5m.json.gz"), "--json",
                                   "--przebiegi", "2000"])[1])["mc"]
        b = json.loads(uruchom(H, ["uruchom", "--offline", nagranie("pkn-60d-5m.json.gz"), "--json",
                                   "--przebiegi", "2000"])[1])["mc"]
        c = json.loads(uruchom(H, ["uruchom", "--offline", nagranie("pkn-60d-5m.json.gz"), "--json",
                                   "--przebiegi", "2000", "--ziarno", "7"])[1])["mc"]
        self.assertEqual(a, b)
        self.assertNotEqual(a["p_target"], c["p_target"])

    def test_werdykt_progi(self):
        mc = {"p_target": 0.30, "p_stop": 0.26, "p_neither": 0.44, "avg_R": 0.03, "r_at_target": 1.0, "until": "16:45"}
        self.assertTrue(H.werdykt(mc).startswith("Blisko rzutu monetą"))
        mc2 = dict(mc, p_target=0.24, p_stop=0.505, r_at_target=2.0)
        self.assertTrue(H.werdykt(mc2).startswith("Blisko progu opłacalności"))
        mc3 = dict(mc, p_target=0.6, p_stop=0.2)
        self.assertTrue(H.werdykt(mc3).startswith("Wyraźnie w stronę celu"))
        self.assertEqual(len(H.uwagi(mc)), 1)

    def test_za_malo_sesji(self):
        ch = {"bars": []}
        with self.assertRaises(H.WehikulError):
            H.uruchom(ch, dict(self.PLAN))


if __name__ == "__main__":
    unittest.main()

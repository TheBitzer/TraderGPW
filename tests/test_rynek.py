import datetime
import filecmp
import os
import unittest

from _zaladuj import KORZEN, SKILLE, zaladuj

R = zaladuj("gpw-skaner", "rynek.py")

# Dni robocze bez sesji, odczytane z notowań PKO.WA (Yahoo, 2021-12-16 .. 2026-12-16).
BEZ_SESJI = """2021-12-24 2021-12-31 2022-01-06 2022-04-15 2022-04-18 2022-05-03 2022-06-16 2022-08-15
2022-11-01 2022-11-11 2022-12-26 2023-01-06 2023-04-07 2023-04-10 2023-05-01 2023-05-03 2023-06-08
2023-08-15 2023-11-01 2023-12-25 2023-12-26 2024-01-01 2024-03-29 2024-04-01 2024-05-01 2024-05-03
2024-05-30 2024-08-15 2024-11-01 2024-11-11 2024-12-24 2024-12-25 2024-12-26 2024-12-31 2025-01-01
2025-01-06 2025-04-18 2025-04-21 2025-05-01 2025-06-19 2025-08-15 2025-11-11 2025-12-24 2025-12-25
2025-12-26 2025-12-31 2026-01-01 2026-01-06 2026-04-03 2026-04-06 2026-05-01 2026-06-04 2026-11-11""".split()


class Kopie(unittest.TestCase):
    def test_rynek_identyczny_we_wszystkich_skillach(self):
        wzor = os.path.join(KORZEN, "gpw-skaner", "rynek.py")
        for s in SKILLE[1:]:
            self.assertTrue(filecmp.cmp(wzor, os.path.join(KORZEN, s, "rynek.py"), shallow=False),
                            "%s/rynek.py różni się od gpw-skaner/rynek.py" % s)


class Kalendarz(unittest.TestCase):
    def test_zgodny_z_prawdziwymi_notowaniami(self):
        d, koniec = datetime.date(2021, 12, 16), datetime.date(2026, 12, 16)
        wyliczone = []
        while d <= koniec:
            if d.weekday() < 5 and not R.dzien_sesji(d)[0]:
                wyliczone.append(d.isoformat())
            d += datetime.timedelta(days=1)
        self.assertEqual(wyliczone, BEZ_SESJI)

    def test_wielkanoc(self):
        self.assertEqual(R.wielkanoc(2026), datetime.date(2026, 4, 5))
        self.assertEqual(R.wielkanoc(2027), datetime.date(2027, 3, 28))

    def test_reszta_2026_i_2027(self):
        for d in ("2026-12-24", "2026-12-25", "2026-12-31", "2027-03-26", "2027-03-29", "2027-05-03",
                  "2027-05-27", "2027-11-01", "2027-11-11"):
            self.assertFalse(R.dzien_sesji(datetime.date.fromisoformat(d))[0], d)
        self.assertTrue(R.dzien_sesji(datetime.date(2026, 12, 28))[0])
        self.assertEqual(R.nastepna_sesja(datetime.date(2026, 12, 23)), datetime.date(2026, 12, 28))


class Czas(unittest.TestCase):
    def test_zmiana_czasu(self):
        self.assertEqual(R.przesuniecie(datetime.datetime(2026, 3, 29, 0, 59)), 1)
        self.assertEqual(R.przesuniecie(datetime.datetime(2026, 3, 29, 1, 0)), 2)
        self.assertEqual(R.przesuniecie(datetime.datetime(2026, 10, 25, 0, 59)), 2)
        self.assertEqual(R.przesuniecie(datetime.datetime(2026, 10, 25, 1, 0)), 1)

    def test_teraz_to_warszawa(self):
        self.assertEqual(R.parsuj_teraz("2026-12-16 10:15"), datetime.datetime(2026, 12, 16, 9, 15))
        self.assertEqual(R.parsuj_teraz("2026-07-01 10:15"), datetime.datetime(2026, 7, 1, 8, 15))

    def test_sloty(self):
        self.assertEqual(R.slot_na_godzine(datetime.time(9, 0)), 0)
        self.assertEqual(R.slot_na_godzine(datetime.time(16, 50)), 94)
        self.assertEqual(R.godzina_slotu(93), datetime.time(16, 45))


class Drobne(unittest.TestCase):
    def test_tickery(self):
        self.assertEqual(R.normalizuj("cdr.wa"), "CDR")
        self.assertEqual(R.yahoo("11b"), "11B.WA")
        with self.assertRaises(R.RynekError):
            R.normalizuj("CD R")

    def test_liczby_po_polsku(self):
        self.assertEqual(R.zl(31060), "31 060,00 zł")
        self.assertEqual(R.proc(-1.2345), "-1,23%")
        self.assertEqual([R.odmiana(n, "świeca", "świece", "świec") for n in (1, 2, 5, 12, 22, 74)],
                         ["świeca", "świece", "świec", "świec", "świece", "świece"])


if __name__ == "__main__":
    unittest.main()

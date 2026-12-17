"""Ładuje skrypty skilli jako moduły (każdy folder gpw-* ma własną kopię rynek.py)."""
import importlib.util
import os
import sys

KORZEN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAGRANIA = os.path.join(KORZEN, "tests", "nagrania")
SKILLE = ("gpw-skaner", "gpw-wejscie", "gpw-wyjscie", "gpw-wehikul", "gpw-budzet", "gpw-ryzyko", "gpw-alerty",
          "gpw-wyniki", "gpw-komunikaty")


def zaladuj(folder, plik):
    sciezka = os.path.join(KORZEN, folder, plik)
    sys.path.insert(0, os.path.join(KORZEN, folder))
    spec = importlib.util.spec_from_file_location(plik[:-3] + "_" + folder.replace("-", "_"), sciezka)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def nagranie(nazwa):
    return os.path.join(NAGRANIA, nazwa)

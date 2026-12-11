"""Public Suffix List: dominio registrabile (eTLD+1) per i nodi sconosciuti (criterio 12)."""

import fnmatch
import importlib.resources
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10: tomli sta fra le dipendenze di sviluppo
    import tomli as tomllib

from ryzhuk_os.public_suffix import PublicSuffixList, registrable_domain

ROOT = Path(__file__).resolve().parents[1]
DAT = "data_files/public_suffix_list.dat"


class RegistrableDomainTest(unittest.TestCase):
    def test_casi_del_criterio_12(self):
        self.assertEqual(registrable_domain("a.b.example.co.uk"), "example.co.uk")
        self.assertEqual(registrable_domain("x.example.com"), "example.com")

    def test_tunnel_non_compare_solo_sezione_icann(self):
        self.assertEqual(registrable_domain("abc.ngrok-free.app"), "ngrok-free.app")
        self.assertEqual(registrable_domain("x.y.trycloudflare.com"), "trycloudflare.com")

    def test_url_completo_senza_percorso_ne_porta(self):
        url = "https://User:pw@API.Example.co.uk:8443/bot123:SECRET/send?x=1#f"
        self.assertEqual(registrable_domain(url), "example.co.uk")
        self.assertEqual(registrable_domain("example.com."), "example.com")

    def test_valori_vuoti_ip_e_host_senza_punto(self):
        for valore in (
            "",
            "   ",
            None,
            "localhost",
            "127.0.0.1",
            "http://10.0.0.1:80/x",
            "[::1]",
            "http://[::1]:8080/",
            "com",
            "co.uk",
            ".",
            "a..b",
        ):
            with self.subTest(valore=valore):
                self.assertEqual(registrable_domain(valore), "")

    def test_host_non_valido_o_tipo_sbagliato(self):
        for valore in (123, b"example.com", "exa mple.com", "http://"):
            with self.subTest(valore=valore):
                self.assertEqual(registrable_domain(valore), "")

    def test_regole_jolly_ed_eccezioni(self):
        psl = PublicSuffixList.from_text("com\n*.ck\n!www.ck\n// commento\n\nuk\nco.uk\n")
        self.assertEqual(psl.registrable_domain("a.b.foo.ck"), "b.foo.ck")
        self.assertEqual(psl.registrable_domain("foo.ck"), "")
        self.assertEqual(psl.registrable_domain("a.www.ck"), "www.ck")
        self.assertEqual(psl.registrable_domain("x.y.co.uk"), "y.co.uk")
        self.assertEqual(psl.registrable_domain("x.y.zz"), "y.zz")

    def test_si_ferma_alla_sezione_privata(self):
        testo = "app\n// ===END ICANN DOMAINS===\n// ===BEGIN PRIVATE DOMAINS===\nngrok-free.app\n"
        psl = PublicSuffixList.from_text(testo)
        self.assertEqual(psl.registrable_domain("abc.ngrok-free.app"), "ngrok-free.app")

    def test_nomi_internazionali_in_punycode(self):
        self.assertEqual(registrable_domain("www.example.xn--p1ai"), "example.xn--p1ai")
        self.assertEqual(registrable_domain("www.пример.рф"), "xn--e1afmkfd.xn--p1ai")


class DataFileTest(unittest.TestCase):
    def test_file_nel_pacchetto(self):
        risorsa = importlib.resources.files("ryzhuk_os") / DAT
        testo = risorsa.read_text(encoding="utf-8")
        self.assertTrue("===BEGIN PRIVATE DOMAINS===" in testo)
        self.assertTrue("publicsuffix.org" in testo, "publicsuffix.org")

    def test_glob_package_data_comprende_il_file(self):
        meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        globs = meta["tool"]["setuptools"]["package-data"]["ryzhuk_os"]
        self.assertIn("data_files/*.dat", globs)
        self.assertTrue(any(fnmatch.fnmatch(DAT, g) for g in globs))

    def test_notizia_di_terze_parti(self):
        testo = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        self.assertTrue("Public Suffix List" in testo, "Public Suffix List")
        self.assertTrue("MPL-2.0" in testo, "MPL-2.0")
        self.assertTrue("publicsuffix.org" in testo, "publicsuffix.org")

    def test_parser_porta_l_intestazione(self):
        sorgente = (ROOT / "ryzhuk_os" / "public_suffix.py").read_text(encoding="utf-8")
        self.assertTrue(sorgente.startswith("# Adattato da tldextract"))


if __name__ == "__main__":
    unittest.main()

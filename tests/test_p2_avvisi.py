"""Prove P2 (funzioni pure): soglie degli avvisi, durate, plurali, griglia dei riquadri, movimento ridotto.

Non richiedono tmux né display. Richiede PySide6 (per importare app/organizer_qt.py).

    python3 -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
os.environ.setdefault("ORGANIZER_HOME", tempfile.mkdtemp(prefix="organizer-p2-"))
sys.path[:0] = [str(REPO), str(REPO / "app")]

import organizer_qt as qt  # noqa: E402


class LivelloSessione(unittest.TestCase):
    def sessione(self, stato, minuti=0):
        return {"stato": stato, "attesa_min": minuti}

    def test_soglie_attesa(self):
        casi = {0: 0, 4: 0, 5: 1, 9: 1, 10: 2, 19: 2, 20: 3, 99: 3}
        for minuti, livello in casi.items():
            with self.subTest(minuti=minuti):
                self.assertEqual(qt.livello_sessione(self.sessione("attesa", minuti)), livello)

    def test_lavoro_e_morta(self):
        self.assertEqual(qt.livello_sessione(self.sessione("lavoro", 60)), 0)
        self.assertEqual(qt.livello_sessione({"stato": "morta"}), 4)

    def test_attesa_senza_minuti_non_allerta(self):
        self.assertEqual(qt.livello_sessione({"stato": "attesa"}), 0)


class FormattaDurata(unittest.TestCase):
    UNITA = {"d": "g", "h": "h", "min": "min"}

    def test_casi(self):
        casi = {0: "0 min", 25: "25 min", 60: "1 h 0 min", 1440: "1 g 0 h 0 min",
                3704: "2 g 13 h 44 min", 1500: "1 g 1 h 0 min"}
        for minuti, atteso in casi.items():
            with self.subTest(minuti=minuti):
                self.assertEqual(qt.formatta_durata(minuti, self.UNITA), atteso)

    def test_numero_con_spazi(self):
        self.assertEqual(qt.formatta_numero(3704), "3 704")
        self.assertEqual(qt.formatta_numero(12), "12")


class Plurali(unittest.TestCase):
    def test_suffissi(self):
        casi = [
            ("it", 1, "_one"), ("it", 2, ""), ("en", 1, "_one"), ("en", 0, ""),
            ("ru", 1, "_one"), ("ru", 2, "_few"), ("ru", 5, ""), ("ru", 11, ""), ("ru", 22, "_few"),
            ("ar", 1, ""), ("ar", 2, "_two"), ("ar", 5, "_few"), ("ar", 11, ""),
            ("zh", 1, ""), ("ja", 3, ""), ("hi", 1, "_one"),
        ]
        for lingua, n, atteso in casi:
            with self.subTest(lingua=lingua, n=n):
                self.assertEqual(qt.suffisso_plurale(lingua, n), atteso)


class Griglia(unittest.TestCase):
    def test_layout_senza_celle_vuote(self):
        casi = {1: [1], 2: [2], 3: [2, 1], 5: [2, 2, 1], 7: [3, 2, 2], 8: [3, 3, 2], 0: []}
        for n, atteso in casi.items():
            with self.subTest(n=n):
                self.assertEqual(qt.layout_righe(n), atteso)
                self.assertEqual(sum(qt.layout_righe(n)), n)

    def test_riquadro_solo_prende_tutta_la_riga(self):
        g = qt.geometria(3, 1000, 600)
        ultimo = g["riquadri"][2]
        self.assertEqual(ultimo["x"], 0)
        self.assertEqual(ultimo["w"], 1000)

    def test_riquadri_non_si_sovrappongono(self):
        for n in (1, 2, 3, 5, 7, 8):
            with self.subTest(n=n):
                g = qt.geometria(n, 1200, 800)
                self.assertEqual(len(g["riquadri"]), n)
                for a in g["riquadri"]:
                    for b in g["riquadri"]:
                        if a is b:
                            continue
                        sopra = a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]
                        a_sx = a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"]
                        self.assertTrue(sopra or a_sx, f"riquadri sovrapposti: {a} {b}")

    def test_altezza_minima_e_scorrimento(self):
        g = qt.geometria(8, 1000, 300)   # 3 righe in 300 px: sotto il minimo, il muro scorre
        self.assertGreater(g["altezza"], 300)
        for r in g["riquadri"]:
            self.assertGreaterEqual(r["h"], qt.ALTEZZA_MINIMA_RIQUADRO)

    def test_vuoto(self):
        self.assertEqual(qt.geometria(0, 1000, 600), {"riquadri": [], "altezza": 0})


class MovimentoRidotto(unittest.TestCase):
    def test_variabile_d_ambiente_ha_precedenza(self):
        with mock.patch.dict(os.environ, {"ORGANIZER_RIDUCI_MOVIMENTO": "1"}):
            self.assertTrue(qt.riduci_movimento())
        with mock.patch.dict(os.environ, {"ORGANIZER_RIDUCI_MOVIMENTO": "0"}):
            self.assertFalse(qt.riduci_movimento())

    def test_gsettings_false_riduce(self):
        env = {k: v for k, v in os.environ.items() if k != "ORGANIZER_RIDUCI_MOVIMENTO"}
        risposta = mock.Mock(returncode=0, stdout="false\n")
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(qt.subprocess, "run", return_value=risposta):
            self.assertTrue(qt.riduci_movimento())

    def test_gsettings_assente_non_riduce(self):
        env = {k: v for k, v in os.environ.items() if k != "ORGANIZER_RIDUCI_MOVIMENTO"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(qt.subprocess, "run", side_effect=OSError):
            self.assertFalse(qt.riduci_movimento())


if __name__ == "__main__":
    unittest.main()

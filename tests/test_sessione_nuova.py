"""Prove del dialogo «+ Sessione»: nome scritto a mano e cartella in più forme.

Ambiente isolato: socket tmux di prova e ~/dev temporanea. Le sessioni vere non si toccano.

    python3 -m unittest discover -s tests -p "test_sessione*.py" -v
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="organizer-nuova-"))
SOCK = f"org-nuova-{os.getpid()}"
CASA = TMP / "casa"
(CASA / "dev" / "ADER" / "BASIC").mkdir(parents=True)
(CASA / "Scaricati").mkdir()

if SOCK == "organizer":
    raise SystemExit("socket di prova uguale a quello reale")

sys.path[:0] = [str(REPO), str(REPO / "app")]
import organizer as org  # noqa: E402

# Il nome del file viene dopo test_p0: quello deve importare organizer per primo, con il suo ambiente.
# Il modulo è condiviso fra i file di test: qui si cambiano solo i suoi valori, poi si ripristinano.
# Non si tocca os.environ, che i test P0 usano per i processi figli: lo script tmux parte da un involucro
# che gli passa il socket di prova e un comando finto al posto di Claude.
INVOLUCRO = TMP / "organizer-tmux-prova.sh"
INVOLUCRO.write_text(f'#!/bin/bash\nORGANIZER_SOCK={SOCK} CLAUDE_CMD="sleep 300" exec {REPO / "organizer-tmux.sh"} "$@"\n')
INVOLUCRO.chmod(0o755)
VALORI = {"ROOT": CASA / "dev", "TMUX_SOCK": SOCK, "SCRIPT": INVOLUCRO}


def cartelle_vive():
    r = org.tmux("list-sessions", "-F", "#{session_name}|#{pane_current_path}")
    return dict(x.split("|", 1) for x in r.stdout.splitlines() if x)


class NomeDaTesto(unittest.TestCase):
    def test_spazi_accenti_e_segni(self):
        self.assertEqual(org.nome_da_testo("Gestione documentale"), "Gestione-documentale")
        self.assertEqual(org.nome_da_testo("  città più bella "), "citta-piu-bella")
        self.assertEqual(org.nome_da_testo("a/b.c:d"), "a-b-c-d")
        self.assertEqual(org.nome_da_testo("ok_nome-1"), "ok_nome-1")

    def test_niente_di_valido(self):
        self.assertEqual(org.nome_da_testo("???"), "")
        self.assertEqual(org.nome_da_testo(""), "")

    def test_sempre_accettato_da_nome_re(self):
        for t in ("Gestione documentale", "x" * 80, "-- a --", "è" * 50 + " fine"):
            self.assertRegex(org.nome_da_testo(t), org.NOME_RE)


class NuovaSessione(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._salvati = {k: getattr(org, k) for k in VALORI}
        for k, v in VALORI.items():
            setattr(org, k, v)
        cls._casa = mock.patch.object(org.Path, "home", return_value=CASA)
        cls._casa.start()

    @classmethod
    def tearDownClass(cls):
        org.tmux("kill-server")
        cls._casa.stop()
        for k, v in cls._salvati.items():
            setattr(org, k, v)
        shutil.rmtree(TMP, ignore_errors=True)

    def tearDown(self):
        org.tmux("kill-server")

    def test_cartella_vuota_parte_in_dev(self):
        org.nuova_sessione("vuota", "", esterna=False)
        self.assertEqual(cartelle_vive()["vuota"], str(CASA / "dev"))

    def test_cartella_in_tre_forme(self):
        for nome, testo in (("rel", "ADER/BASIC"), ("tilde", "~/dev/ADER/BASIC"),
                            ("intera", str(CASA / "dev" / "ADER" / "BASIC"))):
            org.nuova_sessione(nome, testo, esterna=False)
            self.assertEqual(cartelle_vive()[nome], str(CASA / "dev" / "ADER" / "BASIC"), testo)

    def test_fuori_da_dev_rifiutata(self):
        for testo in ("/etc", "~/Scaricati", "../Scaricati", "~"):
            with self.assertRaisesRegex(ValueError, "dentro ~/dev", msg=testo):
                org.nuova_sessione("fuori", testo, esterna=False)
        self.assertEqual(cartelle_vive(), {})

    def test_cartella_che_non_esiste(self):
        with self.assertRaisesRegex(ValueError, "NonEsiste non esiste"):
            org.nuova_sessione("manca", "NonEsiste", esterna=False)

    def test_nome_con_spazio_rifiutato_se_non_convertito(self):
        with self.assertRaisesRegex(ValueError, "nome non valido"):
            org.nuova_sessione("con spazio", "", esterna=False)


class UltimaCartella(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="organizer-ultima-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        (self.base / "dev" / "GestionaleV3").mkdir(parents=True)
        p = mock.patch.object(org, "ROOT", self.base / "dev")
        p.start()
        self.addCleanup(p.stop)
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        self.con.executescript(org.SCHEMA_TERMINALI)
        self.addCleanup(self.con.close)

    def usa(self, nome, cartella, quando):
        self.con.execute("INSERT INTO terminali VALUES (?,?,?,?)", (nome, str(cartella), "sid", quando))

    def test_nessun_terminale(self):
        self.assertEqual(org.ultima_cartella(self.con), "")

    def test_la_piu_recente_valida(self):
        dev = self.base / "dev"
        (dev / "ADER").mkdir()
        self.usa("a", dev / "ADER", "2026-12-01 10:00:00")
        self.usa("b", dev / "GestionaleV3", "2026-12-02 10:00:00")
        # più recenti, ma da saltare: cartella sparita, fuori da ~/dev, ~/dev stessa
        self.usa("c", dev / "Sparita", "2026-12-03 10:00:00")
        self.usa("d", self.base, "2026-12-04 10:00:00")
        self.usa("e", dev, "2026-12-05 10:00:00")
        self.assertEqual(org.ultima_cartella(self.con), "GestionaleV3")


if __name__ == "__main__":
    unittest.main()

"""Prove P3: elenco delle sessioni aperte, scrittura atomica, riapertura una per una.

Ambiente isolato: socket tmux di prova, cartella dati temporanea. Le sessioni vere non si toccano.
Il riavvio del PC non si può simulare qui: si simula con la morte del server tmux (socket sparito).

    python3 -m unittest discover -s tests -p "test_p3*.py" -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="organizer-p3-"))
SOCK = f"org-p3-{os.getpid()}"
DATI = TMP / "dati"
CASA = TMP / "casa"
CWD = TMP / "dev" / "progetto"
CASA.mkdir()
CWD.mkdir(parents=True)
DATI.mkdir()

if SOCK == "organizer":
    raise SystemExit("socket di prova uguale a quello reale")

sys.path[:0] = [str(REPO), str(REPO / "app")]
import organizer as org  # noqa: E402

# Il modulo è condiviso fra i file di test: qui si cambiano solo i suoi percorsi, poi si ripristinano.
# Non si tocca os.environ, che i test P0 usano per i processi figli.
PERCORSI = {"BASE": DATI, "DB": DATI / "organizer.db", "ELENCO_APERTE_FILE": DATI / "sessioni_aperte.json",
            "TMUX_SOCK": SOCK, "CLAUDE_CMD": "sleep 3600"}


def tmux(*args):
    return subprocess.run(["tmux", "-L", SOCK, *args], capture_output=True, text=True)


def nuova(nome):
    tmux("new-session", "-d", "-s", nome, "-c", str(CWD), "sleep 3600")


def registra_terminale(nome, sid):
    con = org.connetti()
    con.execute("INSERT OR REPLACE INTO terminali (nome, cartella, claude_session) VALUES (?,?,?)",
                (nome, str(CWD), sid))
    con.commit()
    con.close()


class ElencoAperte(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._salvati = {k: getattr(org, k) for k in PERCORSI}
        for k, v in PERCORSI.items():
            setattr(org, k, v)
        tmux("kill-server")

    @classmethod
    def tearDownClass(cls):
        for k, v in cls._salvati.items():
            setattr(org, k, v)
        tmux("kill-server")

    def setUp(self):
        tmux("kill-server")
        if org.ELENCO_APERTE_FILE.exists():
            org.ELENCO_APERTE_FILE.unlink()
        self.con = org.connetti()

    def tearDown(self):
        self.con.close()
        tmux("kill-server")

    def test_scrittura_atomica_senza_file_temporanei(self):
        org.scrivi_atomico(DATI / "prova.json", '{"a": 1}')
        self.assertEqual(json.loads((DATI / "prova.json").read_text(encoding="utf-8")), {"a": 1})
        self.assertEqual([p.name for p in DATI.glob("prova.json*") if p.name != "prova.json"], [])

    def test_salvataggio_elenco_e_nessuna_scrittura_se_invariato(self):
        nuova("ader")
        nuova("basic")
        self.assertTrue(org.aggiorna_elenco_aperte(self.con, [{"nome": "ader", "cartella": str(CWD)},
                                                              {"nome": "basic", "cartella": str(CWD)}]))
        self.assertEqual([d["nome"] for d in org.leggi_elenco_aperte()], ["ader", "basic"])
        self.assertFalse(org.aggiorna_elenco_aperte(self.con, [{"nome": "ader", "cartella": str(CWD)},
                                                               {"nome": "basic", "cartella": str(CWD)}]))

    def test_tmux_non_risponde_lascia_l_elenco_com_e(self):
        nuova("ader")
        org.aggiorna_elenco_aperte(self.con, [{"nome": "ader", "cartella": str(CWD)}])
        prima = org.ELENCO_APERTE_FILE.read_text(encoding="utf-8")
        tmux("kill-server")                           # riavvio simulato: il socket sparisce
        self.assertFalse(org.aggiorna_elenco_aperte(self.con, []))
        self.assertEqual(org.ELENCO_APERTE_FILE.read_text(encoding="utf-8"), prima)
        self.assertEqual([d["nome"] for d in org.da_riaprire()], ["ader"])

    def test_sessione_sparita_con_server_vivo_esce_dall_elenco(self):
        nuova("ader")
        nuova("basic")
        org.aggiorna_elenco_aperte(self.con, [{"nome": "ader", "cartella": str(CWD)},
                                              {"nome": "basic", "cartella": str(CWD)}])
        tmux("kill-session", "-t", "basic")          # chiusa mentre tmux risponde ancora
        nuova("t07")
        org.aggiorna_elenco_aperte(self.con, [{"nome": "ader", "cartella": str(CWD)},
                                              {"nome": "t07", "cartella": str(CWD)}])
        self.assertEqual([d["nome"] for d in org.leggi_elenco_aperte()], ["ader", "t07"])

    def test_chiusura_volontaria_non_si_riapre(self):
        nuova("ader")
        nuova("basic")
        org.aggiorna_elenco_aperte(self.con, [{"nome": "ader", "cartella": str(CWD)},
                                              {"nome": "basic", "cartella": str(CWD)}])
        org.dimentica_aperta("basic")
        self.assertEqual([d["nome"] for d in org.leggi_elenco_aperte()], ["ader"])

    def test_riavvio_riapre_una_sessione_per_volta_senza_duplicati(self):
        registra_terminale("ader", "sid-ader-1111")
        registra_terminale("basic", "sid-basic-2222")
        nuova("ader")
        nuova("basic")
        org.aggiorna_elenco_aperte(self.con, [{"nome": "ader", "cartella": str(CWD)},
                                              {"nome": "basic", "cartella": str(CWD)}])
        tmux("kill-server")                           # riavvio simulato
        self.assertEqual(sorted(d["nome"] for d in org.da_riaprire()), ["ader", "basic"])
        # prima riapertura: solo ader
        self.assertTrue(org.ripristina("ader"))
        self.assertEqual([d["nome"] for d in org.da_riaprire()], ["basic"])
        # seconda riapertura della stessa sessione: rifiutata, nessun duplicato
        with self.assertRaises(ValueError):
            org.ripristina("ader")
        self.assertEqual(len([t for t in org.sessioni_tmux() if t["nome"] == "ader"]), 1)
        # la sessione riaperta non deve restare in attesa di riapertura
        self.assertNotIn("ader", [d["nome"] for d in org.da_riaprire()])

    def test_file_rotto_non_viene_sovrascritto_in_lettura(self):
        org.ELENCO_APERTE_FILE.write_text("{non è json", encoding="utf-8")
        self.assertEqual(org.leggi_elenco_aperte(), [])
        self.assertEqual(org.ELENCO_APERTE_FILE.read_text(encoding="utf-8"), "{non è json")


if __name__ == "__main__":
    unittest.main()

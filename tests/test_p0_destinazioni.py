"""Prove P0: ogni riassunto e ogni /clear vanno alla conversazione giusta, e solo dopo verifica.

Ambiente isolato: socket tmux di prova, HOME e cartella dati temporanee. Le sessioni vere
(socket «organizer») non vengono toccate. Richiede tmux e PySide6.

    python3 -m unittest discover -s tests -v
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
TMP = Path(tempfile.mkdtemp(prefix="organizer-p0-"))
SOCK = f"org-p0-{os.getpid()}"
DATI = TMP / "dati"
CASA = TMP / "casa"
CASA.mkdir()
CWD = TMP / "dev" / "progetto"                 # una sola cartella per tutte le sessioni di prova
CWD.mkdir(parents=True)

if SOCK == "organizer":                         # difesa: le sessioni vere non si toccano mai
    raise SystemExit("socket di prova uguale a quello reale")

os.environ.update({"HOME": str(CASA), "ORGANIZER_HOME": str(DATI), "ORGANIZER_SOCK": SOCK,
                   "LANG": "it_IT.UTF-8", "XDG_CONFIG_HOME": str(CASA / ".config")})
sys.path[:0] = [str(REPO), str(REPO / "app")]
import organizer as org  # noqa: E402
import organizer_qt as qt  # noqa: E402

ORG_PY = str(REPO / "organizer.py")
ANCORA = "organizer"                            # sessione-cruscotto: esclusa dal muro


def tmux(*args):
    return subprocess.run(["tmux", "-L", SOCK, *args], capture_output=True, text=True)


def pane_di(nome):
    return tmux("display-message", "-p", "-t", f"={nome}:", "#{pane_id}").stdout.strip()


def schermo(nome):
    return tmux("capture-pane", "-p", "-t", f"={nome}:", "-S", "-200").stdout


def nuova_sessione(nome, cartella=CWD, finestra=None):
    args = ["new-session", "-d", "-s", nome, "-c", str(cartella)]
    if finestra:
        args += ["-n", finestra]
    tmux(*args, "sleep 3600")


def hook(nome, evento, sid, trascrizione=None):
    """Chiama davvero «organizer.py hook» per la sessione indicata, come fa Claude Code."""
    server_pid = tmux("display-message", "-p", "#{pid}").stdout.strip()
    socket = tmux("display-message", "-p", "#{socket_path}").stdout.strip()
    env = dict(os.environ, TMUX_PANE=pane_di(nome), TMUX=f"{socket},{server_pid},0")
    payload = {"session_id": sid, "cwd": str(CWD), "prompt": evento,
               "transcript_path": str(trascrizione) if trascrizione else ""}
    r = subprocess.run([sys.executable, ORG_PY, "hook", evento], input=json.dumps(payload),
                       capture_output=True, text=True, env=env, timeout=30)
    if r.returncode != 0:
        raise AssertionError(r.stderr)


def trascrizione(sid, messaggi):
    """Scrive una trascrizione Claude finta nella HOME di prova. messaggi: lista di (ruolo, testo)."""
    cartella = CASA / ".claude" / "projects" / "-prova"
    cartella.mkdir(parents=True, exist_ok=True)
    percorso = cartella / f"{sid}.jsonl"
    righe = []
    for ruolo, testo in messaggi:
        if ruolo == "user":
            righe.append({"type": "user", "message": {"role": "user", "content": testo}})
        else:
            righe.append({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "text", "text": testo}]}})
    percorso.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in righe) + "\n", encoding="utf-8")
    return percorso


def azioni():
    if not org.REGISTRO_AZIONI.exists():
        return []
    return [json.loads(r) for r in org.REGISTRO_AZIONI.read_text(encoding="utf-8").splitlines() if r]


SID_A = "aaaaaaaa-1111-2222-3333-444444444444"
SID_B = "bbbbbbbb-1111-2222-3333-444444444444"
SID_A2 = "aaaaaaaa-9999-2222-3333-444444444444"
SID_E = "eeeeeeee-1111-2222-3333-444444444444"


class P0(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmux("kill-server")
        tmux("new-session", "-d", "-s", ANCORA, "-c", str(CWD), "sleep 3600")

    @classmethod
    def tearDownClass(cls):
        tmux("kill-server")
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        for riga in tmux("list-sessions", "-F", "#{session_name}").stdout.split():
            if riga != ANCORA:
                tmux("kill-session", "-t", f"={riga}")
        for f in DATI.glob("organizer.db*"):
            f.unlink()
        shutil.rmtree(DATI / "riassunti", ignore_errors=True)
        (DATI / "azioni.jsonl").unlink(missing_ok=True)
        DATI.mkdir(parents=True, exist_ok=True)
        self.m = qt.Muro()

    def _prompt(self):
        return self.m._t("prompt_riassunto")

    # 1 ----------------------------------------------------------------------------------------
    def test_contenitori_interni_e_sessioni_reali(self):
        nuova_sessione("scheda-Gestionale")                       # sessione reale con nome scheda-*
        nuova_sessione("scheda-vecchia", finestra="muro")         # contenitore creato prima del contrassegno
        nuova_sessione("t01")
        tmux("set-option", "-t", "t01", "@organizer_interno", "1")  # contenitore marcato
        nomi = {t["nome"] for t in org.sessioni_tmux()}
        self.assertIn("scheda-Gestionale", nomi)
        self.assertNotIn("scheda-vecchia", nomi)
        self.assertNotIn("t01", nomi)
        self.assertNotIn(ANCORA, nomi)

    # 2 ----------------------------------------------------------------------------------------
    def test_stato_viene_dalla_conversazione_del_terminale(self):
        nuova_sessione("alfa")
        nuova_sessione("beta")
        hook("alfa", "UserPromptSubmit", SID_A)
        hook("alfa", "Stop", SID_A)
        hook("beta", "UserPromptSubmit", SID_B)                    # stessa cartella, altra conversazione
        con = org.connetti()
        dati = {s["nome"]: s for s in org.stato_completo(con)["sessioni"]}
        self.assertEqual(dati["alfa"]["stato"], "finita")
        self.assertEqual(dati["beta"]["stato"], "lavoro")
        self.assertEqual(dati["alfa"]["sessione"], SID_A)
        self.assertEqual(dati["beta"]["sessione"], SID_B)

    # 3 ----------------------------------------------------------------------------------------
    def test_sessione_senza_conversazione_e_sconosciuta_e_non_riceve_nulla(self):
        nuova_sessione("delta")                                    # nessun hook: nessuna associazione
        self.m.tick()
        self.assertEqual(self.m._dati["delta"]["stato"], "sconosciuto")
        self.m.riassumiEReset("delta")
        self.assertNotIn(self._prompt()[:20], schermo("delta"))
        self.assertNotIn("/clear", schermo("delta"))
        self.assertNotIn("delta", self.m._pendenti)

    # 4 — il caso che ha inviato /clear a una sessione reale -----------------------------------
    def test_fine_di_un_altro_terminale_nella_stessa_cartella_non_manda_clear(self):
        nuova_sessione("alfa")
        nuova_sessione("beta")
        hook("alfa", "UserPromptSubmit", SID_A)
        hook("alfa", "Stop", SID_A)
        hook("beta", "UserPromptSubmit", SID_B)
        self.m.tick()
        self.m.riassumiEReset("alfa")
        self.assertIn("alfa", self.m._pendenti)
        hook("beta", "Stop", SID_B)                                # finisce un'altra conversazione
        self.m.tick()
        time.sleep(0.3)
        self.assertIn("alfa", self.m._pendenti)                    # ancora in attesa del suo turno
        self.assertNotIn("/clear", schermo("alfa"))

    # 5 ----------------------------------------------------------------------------------------
    def test_reset_solo_dopo_riassunto_verificato_e_salvato(self):
        nuova_sessione("alfa")
        hook("alfa", "UserPromptSubmit", SID_A)
        hook("alfa", "Stop", SID_A)
        self.m.tick()
        self.m.riassumiEReset("alfa")
        self.assertIn(self._prompt()[:25], schermo("alfa"))
        time.sleep(0.2)
        # il turno di riassunto: la richiesta e la risposta nella trascrizione
        tr = trascrizione(SID_A, [("user", "ciao"), ("assistant", "Ok."),
                                  ("user", self._prompt()), ("assistant", "Stiamo migrando il DB.")])
        hook("alfa", "UserPromptSubmit", SID_A)
        hook("alfa", "Stop", SID_A, tr)
        self.m.tick()
        time.sleep(0.3)
        self.assertNotIn("alfa", self.m._pendenti)
        self.assertIn("/clear", schermo("alfa"))
        salvati = list((DATI / "riassunti").glob("*_alfa_*.md"))
        self.assertEqual(len(salvati), 1)
        self.assertIn("Stiamo migrando il DB.", salvati[0].read_text(encoding="utf-8"))
        esiti = [a["azione"] for a in azioni()]
        self.assertIn("riassunto_richiesto", esiti)
        self.assertIn("reset_inviato", esiti)
        self.assertLess(esiti.index("riassunto_richiesto"), esiti.index("reset_inviato"))

    # 6 ----------------------------------------------------------------------------------------
    def test_riassunto_non_verificato_nessun_clear(self):
        nuova_sessione("alfa")
        hook("alfa", "UserPromptSubmit", SID_A)
        hook("alfa", "Stop", SID_A)
        self.m.tick()
        self.m.riassumiEReset("alfa")
        time.sleep(0.2)
        tr = trascrizione(SID_A, [("user", "un'altra domanda"), ("assistant", "Risposta qualsiasi.")])
        hook("alfa", "UserPromptSubmit", SID_A)
        hook("alfa", "Stop", SID_A, tr)
        qt.SECONDI_ATTESA_TRASCRIZIONE = 0          # niente attesa: il verdetto è subito
        try:
            self.m.tick()
        finally:
            qt.SECONDI_ATTESA_TRASCRIZIONE = 20
        self.assertNotIn("alfa", self.m._pendenti)
        self.assertNotIn("/clear", schermo("alfa"))
        self.assertFalse((DATI / "riassunti").exists() and any((DATI / "riassunti").iterdir()))
        self.assertIn("reset_annullato", [a["azione"] for a in azioni()])

    # 7 ----------------------------------------------------------------------------------------
    def test_cambio_di_conversazione_nello_stesso_terminale_annulla(self):
        nuova_sessione("alfa")
        hook("alfa", "UserPromptSubmit", SID_A)
        hook("alfa", "Stop", SID_A)
        self.m.tick()
        self.m.riassumiEReset("alfa")
        hook("alfa", "UserPromptSubmit", SID_A2)                   # nello stesso pannello, altra conversazione
        hook("alfa", "Stop", SID_A2)
        self.m.tick()
        time.sleep(0.2)
        self.assertNotIn("alfa", self.m._pendenti)
        self.assertNotIn("/clear", schermo("alfa"))

    # 8 ----------------------------------------------------------------------------------------
    def test_doppio_invio_manda_una_sola_richiesta(self):
        nuova_sessione("alfa")
        hook("alfa", "UserPromptSubmit", SID_A)
        hook("alfa", "Stop", SID_A)
        self.m.tick()
        self.m.riassumiEReset("alfa")
        time.sleep(0.2)
        self.m.riassumiEReset("alfa")
        time.sleep(0.2)
        self.assertEqual(schermo("alfa").count("Riassumi in poche righe"), 1)

    # 9 ----------------------------------------------------------------------------------------
    def test_chiusura_esterna_viene_registrata_senza_testo_dei_comandi(self):
        nuova_sessione("beta")
        hook("beta", "UserPromptSubmit", SID_B)
        self.m.tick()
        tmux("kill-session", "-t", "=beta")                        # chiusa fuori dal muro
        self.m.tick()
        registro = azioni()
        esterne = [a for a in registro if a["azione"] == "chiusura_esterna"]
        self.assertEqual(len(esterne), 1)
        self.assertEqual(esterne[0]["sessione"], "beta")
        self.assertEqual(esterne[0]["conversazione"], SID_B)
        testo = org.REGISTRO_AZIONI.read_text(encoding="utf-8")
        self.assertNotIn("Riassumi", testo)
        self.assertNotIn("/clear", testo)

    # 10 ---------------------------------------------------------------------------------------
    def test_chiusura_richiesta_dal_muro_e_registrata_una_sola_volta(self):
        nuova_sessione("gamma")
        hook("gamma", "UserPromptSubmit", SID_B)
        self.m.tick()
        self.m.chiudi("gamma")
        self.m.tick()
        azz = [a["azione"] for a in azioni()]
        self.assertIn("chiusura_richiesta", azz)
        self.assertNotIn("chiusura_esterna", azz)


class ConfermaDialogo(unittest.TestCase):
    """Alla conferma si ricontrolla conversazione e pannello mostrati nel dialogo."""

    def setUp(self):
        for riga in tmux("list-sessions", "-F", "#{session_name}").stdout.split():
            if riga != ANCORA:
                tmux("kill-session", "-t", f"={riga}")
        for f in DATI.glob("organizer.db*"):
            f.unlink()
        (DATI / "azioni.jsonl").unlink(missing_ok=True)
        DATI.mkdir(parents=True, exist_ok=True)
        self.m = qt.Muro()

    def _verifiche(self, nomi):
        """Come il QML: conversazione e pannello delle sessioni mostrate nel dialogo."""
        return json.dumps({n: {"sid": self.m._dati[n]["sessione"], "pannello": self.m._dati[n]["pannello"]}
                           for n in nomi})

    def test_chiusura_non_eseguita_se_la_conversazione_e_cambiata(self):
        nuova_sessione("alfa")
        hook("alfa", "UserPromptSubmit", SID_A)
        self.m.tick()
        v = self._verifiche(["alfa"])
        hook("alfa", "UserPromptSubmit", SID_A2)                   # cambiata dopo il dialogo
        self.m.tick()
        self.m.chiudi("alfa", v)
        self.assertIn("alfa", {t["nome"] for t in org.sessioni_tmux()})
        self.assertIn("conferma_scartata", [a["azione"] for a in azioni()])

    def test_chiusura_eseguita_se_nulla_e_cambiato(self):
        nuova_sessione("alfa")
        hook("alfa", "UserPromptSubmit", SID_A)
        self.m.tick()
        v = self._verifiche(["alfa"])
        self.m.tick()
        self.m.chiudi("alfa", v)
        self.assertNotIn("alfa", {t["nome"] for t in org.sessioni_tmux()})


class Versione(unittest.TestCase):
    def test_versione_da_riga_di_comando_e_nel_muro(self):
        r = subprocess.run([sys.executable, ORG_PY, "versione"], capture_output=True, text=True, env=os.environ)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), f"Organizer {org.VERSIONE} ({org.DATA_VERSIONE})")
        self.assertIn(org.VERSIONE, qt.Muro().versione)


if __name__ == "__main__":
    unittest.main()

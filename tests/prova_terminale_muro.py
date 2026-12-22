"""Prova del terminale dentro il muro (prototipo P1): zoom, digitazione, uscita, nuova sessione.

Eventi sintetici (QTest) in una finestra offscreen, sessioni di prova su socket tmux isolato.
Non tocca il display reale.

    ~/.local/share/organizer-venv/bin/python tests/prova_terminale_muro.py [cartella_uscita]

Serve pyte (nell'ambiente venv). Senza pyte il pannello non si apre e la prova lo segnala.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
USCITA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(os.environ.get("TMPDIR", "/tmp"))
sys.argv = [sys.argv[0], str(USCITA), "1100", "700", "tre"]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prova_visiva as pv  # noqa: E402  (ambiente isolato, sessioni di prova, funzione fine)

from PySide6.QtCore import QMetaObject, QUrl, Qt  # noqa: E402
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeyEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
import organizer_qt as qt  # noqa: E402

ESITI = []


def esito(nome, ok, dettaglio=""):
    ESITI.append((nome, ok))
    print(("OK      " if ok else "FALLITO ") + nome + (f"  [{dettaglio}]" if dettaglio else ""), flush=True)


def tmux(*args):
    return subprocess.run(["tmux", "-L", pv.SOCK, *args], capture_output=True, text=True).stdout.strip()


def main():
    nomi = pv.prepara("tre")
    nome = nomi[1]  # «basic»: sessione di prova, non quella in attesa
    app = QGuiApplication(sys.argv[:1])
    muro = qt.Muro()
    motore = QQmlApplicationEngine()
    motore.rootContext().setContextProperty("muro", muro)
    motore.load(QUrl.fromLocalFile(str(pv.REPO / "app" / "Muro.qml")))
    finestra = motore.rootObjects()[0]
    finestra.resize(1100, 700)
    finestra.show()
    finestra.requestActivate()
    muro.avvia()

    def attendi(condizione, s=6.0):
        fine = time.time() + s
        while time.time() < fine:
            app.processEvents()
            if condizione():
                return True
            time.sleep(0.02)
        app.processEvents()
        return condizione()

    radice = next(i for i in finestra.findChildren(QQuickItem) if i.property("bersaglio") is not None)
    attendi(lambda: nome in (muro.nomi or []))

    # 1. nuova sessione: validazione senza effetti (nome vuoto, nome con spazi)
    e1 = muro.nuovaSessione("", "")
    e2 = muro.nuovaSessione("nome con spazi", "")
    esito("nuova sessione: nome vuoto rifiutato", e1 != "", e1)
    esito("nuova sessione: nome con spazi rifiutato", e2 != "", e2)

    # 2. zoom: il pannello si apre sulla sessione ingrandita
    misura_prima = tmux("display", "-p", "-t", "=" + nome + ":", "#{window_width}x#{window_height}")
    radice.setProperty("ingrandito", nome)
    aperto = attendi(lambda: bool(radice.property("pannelloAttivo")), 6)
    esito("zoom: pannello terminale aperto", aperto,
          "pyte assente o sessione non trovata" if not aperto else nome)
    if not aperto:
        pv.fine(1)

    # 3. digitazione: il focus va al pannello, i tasti arrivano alla sessione tmux
    attendi(lambda: False, 0.3)
    focus = finestra.activeFocusItem()
    esito("focus: il pannello ha il focus", focus is not None and focus.property("focus") is not None)
    def digita(testo):
        """Tasti come li manda una tastiera: un QKeyEvent per carattere, al pannello che ha il focus."""
        for c in testo:
            chiave = Qt.Key_Space if c == " " else ord(c.upper())
            app.sendEvent(focus, QKeyEvent(QEvent.KeyPress, chiave, Qt.NoModifier, c))
            app.sendEvent(focus, QKeyEvent(QEvent.KeyRelease, chiave, Qt.NoModifier, ""))
        app.sendEvent(focus, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, "\r"))
        app.sendEvent(focus, QKeyEvent(QEvent.KeyRelease, Qt.Key_Return, Qt.NoModifier, ""))

    digita("echo hola")
    visto = attendi(lambda: "hola" in (radice.property("righeVive") or ""), 8)
    esito("digitazione: «hola» compare nel pannello", visto)

    # 3b. frecce e tasti speciali: la sessione di prova esegue «sleep», quindi il tty mostra (^[[A) ciò che riceve
    for etichetta, chiave, atteso in (("su", Qt.Key_Up, "^[[A"), ("giù", Qt.Key_Down, "^[[B"),
                                      ("destra", Qt.Key_Right, "^[[C"), ("sinistra", Qt.Key_Left, "^[[D"),
                                      ("Canc", Qt.Key_Delete, "^[[3~"), ("Pag su", Qt.Key_PageUp, "^[[5~"),
                                      ("Pag giù", Qt.Key_PageDown, "^[[6~")):
        app.sendEvent(finestra, QKeyEvent(QEvent.KeyPress, chiave, Qt.NoModifier, ""))
        app.sendEvent(finestra, QKeyEvent(QEvent.KeyRelease, chiave, Qt.NoModifier, ""))
        arrivato = attendi(lambda: atteso in tmux("capture-pane", "-p", "-t", "=" + nome + ":"), 3)
        esito(f"tasto {etichetta}: arriva alla sessione", arrivato, atteso)

    # immagine del muro con il pannello (per controllare il disegno)
    risultato = finestra.contentItem().grabToImage()
    attendi(lambda: False, 0.5)
    risultato.saveToFile(str(USCITA / "terminale_nel_muro.png"))

    # 4. la sessione tmux non cambia dimensione per colpa del pannello
    misura_dopo = tmux("display", "-p", "-t", "=" + nome + ":", "#{window_width}x#{window_height}")
    esito("dimensione sessione invariata", misura_prima == misura_dopo,
          f"prima={misura_prima} dopo={misura_dopo}")

    # 4b. «+ Sessione»: la cartella è già quella della sessione su cui si è
    muro._dati[nome]["relativa"] = "GestionaleV3"
    QMetaObject.invokeMethod(radice, "apriNuova")
    campo = finestra.findChild(QQuickItem, "cartellaNuova")
    esito("nuova sessione: cartella già compilata", campo.property("text") == "GestionaleV3", campo.property("text"))
    radice.setProperty("dialogoNuova", False)

    # 5. uscita dallo zoom: il pannello si chiude, la sessione resta viva
    radice.setProperty("ingrandito", "")
    chiuso = attendi(lambda: not radice.property("pannelloAttivo"), 4)
    esito("uscita: pannello chiuso", chiuso)
    viva = subprocess.run(["tmux", "-L", pv.SOCK, "has-session", "-t", "=" + nome],
                          capture_output=True).returncode == 0
    esito("uscita: la sessione resta viva", viva)

    passati = sum(1 for _, ok in ESITI if ok)
    print(f"\n{passati}/{len(ESITI)} OK", flush=True)
    pv.fine(0 if passati == len(ESITI) else 1)


if __name__ == "__main__":
    main()

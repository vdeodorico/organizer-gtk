"""Prova del terminale dentro il muro (prototipo P1): zoom, digitazione, uscita, nuova sessione.

Eventi sintetici (QTest) in una finestra offscreen, sessioni di prova su socket tmux isolato.
Non tocca il display reale.

    ~/.local/share/organizer-venv/bin/python tests/prova_terminale_muro.py [cartella_uscita]

Serve pyte (nell'ambiente venv). Senza pyte il pannello non si apre e la prova lo segnala.
"""
import os
import re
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

from PySide6.QtCore import QMetaObject, QPoint, QPointF, QUrl, Qt  # noqa: E402
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeyEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
import organizer_qt as qt  # noqa: E402

MENU = """
import os, sys, termios, tty
tty.setraw(0)
n = 0
while True:
    os.write(1, b"\\x1b[H\\x1b[2J\\x1b[?25l")
    for i in range(5):
        os.write(1, (("\\x1b[38;5;153m" if i == n else "") + f"  voce {i}\\x1b[0m\\r\\n").encode())
    k = os.read(0, 1)
    if k == b"\\x1b": k += os.read(0, 2)      # una sequenza alla volta: i tasti veloci arrivano insieme
    if k in (b"\\x1b[A", b"\\x1bOA"): n = max(0, n - 1)
    elif k in (b"\\x1b[B", b"\\x1bOB"): n = min(4, n + 1)
    elif k == b"\\r": break
os.write(1, f"scelta: {n}".encode())
os.read(0, 1)
"""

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
    visto = attendi(lambda: "hola" in "".join(muro.righePannello(nome)), 8)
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

    # 4. il terminale riempie il riquadro: la finestra tmux prende la misura del pannello
    def misura(n=None):
        r = tmux("display", "-p", "-t", "=" + (n or nome) + ":", "#{window_width} #{window_height}").split()
        return tuple(map(int, r)) if len(r) == 2 else (0, 0)
    esito("misura: il terminale riempie la finestra", attendi(lambda: misura()[0] >= 140 and misura()[1] >= 35, 3), misura())
    piccola = misura()
    finestra.resize(1500, 900)
    esito("misura: segue la finestra", attendi(lambda: misura()[0] > piccola[0] and misura()[1] > piccola[1], 4), misura())

    # 4a. menu dove la voce scelta si riconosce solo dal colore, come in Claude Code
    menu = pv.CASA / "menu.py"
    menu.write_text(MENU)
    tmux("new-session", "-d", "-s", "menu", f"{sys.executable} {menu}")
    attendi(lambda: "menu" in muro.nomi, 4)      # nasce una sessione: i riquadri si ricreano
    def premi(chiave, testo="", mod=Qt.NoModifier):
        app.sendEvent(finestra, QKeyEvent(QEvent.KeyPress, chiave, mod, testo))
        app.sendEvent(finestra, QKeyEvent(QEvent.KeyRelease, chiave, mod, ""))
    def riceve(etichetta, n, lettera):
        """Un tasto premuto nella finestra (non mandato al pannello) deve arrivare alla sessione."""
        premi(ord(lettera.upper()), lettera * 1)
        esito("focus: " + etichetta, attendi(lambda: lettera in tmux("capture-pane", "-p", "-t", "=" + n + ":"), 2))
    riceve("resta al terminale quando nasce una sessione", nome, "§")
    radice.setProperty("ingrandito", "menu")
    def scelta():
        righe = [x for x in muro.righePannello("menu") if "voce" in x and "color:#" in x]
        return re.sub("<[^>]+>", "", righe[0]).strip() if len(righe) == 1 else str(len(righe))
    esito("menu: la voce scelta è colorata", attendi(lambda: scelta() == "voce 0", 4), scelta())
    for _ in range(3):
        premi(Qt.Key_Down)
    premi(Qt.Key_Up)
    esito("menu: giù, giù, giù, su", attendi(lambda: scelta() == "voce 2", 3), scelta())
    attendi(lambda: False, 0.2)
    finestra.grabWindow().save(str(USCITA / "menu_nel_muro.png"))
    premi(Qt.Key_Return, "\r")
    esito("menu: Invio sceglie", attendi(lambda: "scelta: 2" in "".join(muro.righePannello("menu")), 3),
          tmux("capture-pane", "-p", "-t", "=menu:").strip()[-12:])

    # 4a-bis. dopo dialoghi e clic i tasti tornano sempre al terminale
    radice.setProperty("ingrandito", nome)
    attendi(lambda: radice.property("pannelloNome") == nome, 3)
    attendi(lambda: False, 0.3)
    QMetaObject.invokeMethod(radice, "apriNuova")
    attendi(lambda: False, 0.1)
    radice.setProperty("dialogoNuova", False)
    attendi(lambda: False, 0.1)
    riceve("torna dopo «+ Sessione» annullata", nome, "à")
    centro = QPoint(finestra.width() // 2, finestra.height() // 2)
    QTest.mouseClick(finestra, Qt.LeftButton, Qt.NoModifier, centro)
    riceve("resta dopo un clic sul terminale", nome, "ç")
    QTest.mouseDClick(finestra, Qt.LeftButton, Qt.NoModifier, centro)
    esito("doppio clic sul terminale: non esce", radice.property("ingrandito") == nome)
    QTest.mouseClick(finestra, Qt.LeftButton, Qt.NoModifier, QPoint(finestra.width() - 26, 62 + 14))
    esito("X del riquadro ingrandito: chiede conferma", radice.property("azione") == "chiudi", radice.property("azione"))
    premi(Qt.Key_Escape)
    attendi(lambda: False, 0.1)
    esito("Esc annulla la chiusura", radice.property("azione") == "")
    riceve("torna dopo la conferma annullata", nome, "ù")
    app.clipboard().setText("uno\ndue")
    premi(Qt.Key_V, "\x16", Qt.ControlModifier | Qt.ShiftModifier)
    esito("Ctrl+Maiusc+V incolla", attendi(lambda: "due" in tmux("capture-pane", "-p", "-t", "=" + nome + ":"), 2))
    muro.scorriPannello(nome, 3)
    modo = lambda: tmux("display", "-p", "-t", "=" + nome + ":", "#{pane_in_mode}")
    indietro = modo()
    riceve("dopo la rotella si torna a scrivere", nome, "°")
    esito("rotella: entra ed esce dallo scorrimento", (indietro, modo()) == ("1", "0"), (indietro, modo()))

    # 4a-ter. selezione con il mouse e copia
    tmux("new-session", "-d", "-s", "testo",
         "printf 'prima riga di testo\\nvedi ~/dev/ADER/file.py qui\\nterza è così\\n'; exec sleep 600")
    attendi(lambda: "testo" in muro.nomi, 4)
    radice.setProperty("ingrandito", "testo")
    attendi(lambda: "terza" in "".join(muro.righePannello("testo")), 4)
    attendi(lambda: False, 0.5)
    vivo = radice.property("pannelloVivo")
    # celle misurate dal disegno, non dal codice che si prova: la riga più larga dello schermo e le righe consecutive
    righe_testo = sorted((i for i in vivo.childItems() if i.metaObject().className().startswith("QQuickText")), key=lambda i: i.y())
    alta = righe_testo[1].y() - righe_testo[0].y()
    larga = righe_testo[0].property("contentWidth") / muro._pannello[1].schermo.columns
    def punto(riga, col):
        return vivo.mapToScene(QPointF(col * larga, (riga + 0.5) * alta)).toPoint()
    def trascina(a, b):
        QTest.mousePress(finestra, Qt.LeftButton, Qt.NoModifier, punto(*a))
        QTest.mouseMove(finestra, punto(*b))
        attendi(lambda: False, 0.05)
        QTest.mouseRelease(finestra, Qt.LeftButton, Qt.NoModifier, punto(*b))
    def copiato():
        app.clipboard().setText("vuoto")
        premi(Qt.Key_C, "\x03", Qt.ControlModifier | Qt.ShiftModifier)
        return app.clipboard().text()
    trascina((0, 6), (0, 10))
    esito("selezione: dentro una riga", copiato() == "riga", repr(app.clipboard().text()))
    trascina((2, 5), (0, 6))
    esito("selezione: più righe, trascinando all'indietro",
          copiato() == "riga di testo\nvedi ~/dev/ADER/file.py qui\nterza", repr(app.clipboard().text()))
    attendi(lambda: False, 0.2)
    finestra.grabWindow().save(str(USCITA / "selezione.png"))
    esito("selezione: Ctrl+Maiusc+C non interrompe", "testo" in tmux("list-sessions", "-F", "#{session_name}"))
    attendi(lambda: False, 0.6)
    QTest.mouseClick(finestra, Qt.LeftButton, Qt.NoModifier, punto(1, 10.5))
    QTest.mouseDClick(finestra, Qt.LeftButton, Qt.NoModifier, punto(1, 10.5))
    esito("doppio clic: percorso intero", copiato() == "~/dev/ADER/file.py", repr(app.clipboard().text()))
    QTest.mousePress(finestra, Qt.LeftButton, Qt.NoModifier, punto(1, 10.5))
    QTest.mouseRelease(finestra, Qt.LeftButton, Qt.NoModifier, punto(1, 10.5))
    esito("triplo clic: riga intera", copiato() == "vedi ~/dev/ADER/file.py qui", repr(app.clipboard().text()))
    attendi(lambda: False, 0.6)
    QTest.mouseClick(finestra, Qt.LeftButton, Qt.NoModifier, punto(4, 3))
    esito("un clic semplice toglie la selezione", copiato() == "vuoto")
    riceve("resta al terminale dopo la selezione", "testo", "ç")
    radice.setProperty("ingrandito", nome)
    attendi(lambda: radice.property("pannelloNome") == nome, 3)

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
    esito("uscita: la sessione torna alla misura di prima", attendi(
        lambda: tmux("display", "-p", "-t", "=" + nome + ":", "#{window_width}x#{window_height}") == misura_prima, 2), misura_prima)
    esito("uscita: niente «manual» lasciato", "manual" not in tmux("show", "-w", "-t", "=" + nome + ":"))
    viva = subprocess.run(["tmux", "-L", pv.SOCK, "has-session", "-t", "=" + nome],
                          capture_output=True).returncode == 0
    esito("uscita: la sessione resta viva", viva)

    # 6. una sola sessione: è subito un terminale
    for n in list(muro.nomi):
        if n != nome:
            tmux("kill-session", "-t", "=" + n)
    esito("una sola sessione: terminale aperto da solo",
          attendi(lambda: radice.property("ingrandito") == nome and bool(radice.property("pannelloAttivo")), 5))
    tmux("kill-session", "-t", "=" + nome)

    passati = sum(1 for _, ok in ESITI if ok)
    print(f"\n{passati}/{len(ESITI)} OK", flush=True)
    pv.fine(0 if passati == len(ESITI) else 1)


if __name__ == "__main__":
    main()

"""Prototipo P1: un pannello del muro è un client tmux collegato a un PTY.

L'output del client passa da pyte, che tiene lo schermo virtuale; i tasti vanno al PTY, quindi a tmux.
Finché il pannello è aperto la finestra della sessione prende la sua misura (il terminale riempie il riquadro);
alla chiusura torna alla misura di prima. Chiudere il pannello chiude solo il client: la sessione resta viva.

Dipendenza: pyte (LGPL-3.0, pura Python). Senza pyte il modulo si importa ma PannelloTmux non parte.
"""
import fcntl
import html
import os
import pty
import signal
import struct
import subprocess
import termios
import threading
import time

try:
    import pyte
except ImportError:          # il muro resta utilizzabile senza il prototipo
    pyte = None


# nomi dei colori di pyte (il giallo si chiama «brown»); gli altri colori arrivano già come esadecimali
COLORI = {"black": "#2c313b", "red": "#f07178", "green": "#8fd18a", "brown": "#e6c07b", "blue": "#6fb3ff",
          "magenta": "#d79bf0", "cyan": "#6fd3d8", "white": "#d5dae2",
          "brightblack": "#7d8696", "brightred": "#ff8f95", "brightgreen": "#a9e6a3", "brightbrown": "#ffd98a",
          "brightblue": "#9accff", "brightmagenta": "#e8b8ff", "brightcyan": "#96ecf0", "brightwhite": "#ffffff"}
TESTO, SFONDO = "#c9d1dc", "#0f1116"


def _colore(nome, base):
    if nome == "default":
        return base
    if nome in COLORI:
        return COLORI[nome]
    return "#" + nome if len(nome) == 6 and all(c in "0123456789abcdefABCDEF" for c in nome) else base


def _stile(c, cursore):
    testo, sfondo = _colore(c.fg, TESTO), _colore(c.bg, SFONDO)
    if bool(c.reverse) != cursore:
        testo, sfondo = sfondo, testo
    css = "" if testo == TESTO else f"color:{testo};"
    if sfondo != SFONDO:
        css += f"background-color:{sfondo};"
    if c.bold:
        css += "font-weight:bold;"
    if c.italics:
        css += "font-style:italic;"
    if c.underscore:
        css += "text-decoration:underline;"
    return css


class PannelloTmux:
    def __init__(self, socket_tmux, sessione, colonne=100, righe=30, tmux_bin="tmux"):
        if pyte is None:
            raise RuntimeError("pyte non installato (pip install pyte)")
        self.sessione = sessione
        self.schermo = pyte.Screen(colonne, righe)
        self._flusso = pyte.ByteStream(self.schermo)
        self._cond = threading.Condition()
        self._tmux = tmux_bin
        self._sock = socket_tmux
        self._bersaglio = f"={sessione}:"
        self._versione, self._html = 0, (-1, [])
        self._in_scorrimento = False
        self._misura_prima = self._leggi_misura()
        # senza un valore proprio la finestra segue il client: toglie anche un «manual» rimasto dalle versioni vecchie
        self._tmux_cmd("set-window-option", "-u", "-t", self._bersaglio, "window-size")
        self._master, slave = pty.openpty()
        self._misura_pty(colonne, righe)
        self._proc = subprocess.Popen(
            [tmux_bin, "-L", socket_tmux, "attach-session", "-t", f"={sessione}"],
            stdin=slave, stdout=slave, stderr=slave, start_new_session=True, close_fds=True,
            env={**os.environ, "TERM": "xterm-256color"})
        os.close(slave)
        self._chiuso = False
        self._lettore = threading.Thread(target=self._leggi, daemon=True)
        self._lettore.start()

    def _leggi(self):
        while True:
            try:
                dati = os.read(self._master, 65536)
            except OSError:
                break
            if not dati:
                break
            with self._cond:
                self._flusso.feed(dati)
                self._versione += 1
                self._cond.notify_all()
        with self._cond:
            self._chiuso = True
            self._cond.notify_all()

    def scrivi(self, testo):
        """Invia testo come digitato (i tasti speciali sono sequenze, es. '\\r' per Invio)."""
        if self._in_scorrimento:            # si stava leggendo indietro: si torna in fondo, dove si scrive
            self._in_scorrimento = False
            self._tmux_cmd("send-keys", "-X", "-t", self._bersaglio, "cancel")
            if testo == "\x1b":
                return                      # Esc chiude lo scorrimento, non interrompe Claude
        dati = testo.encode("utf-8")
        while dati:
            dati = dati[os.write(self._master, dati):]

    def incolla(self, testo):
        """Incolla come un terminale (bracketed paste): gli a capo non diventano Invio."""
        testo = testo.replace("\x1b", "").replace("\r\n", "\n").replace("\n", "\r")
        if testo:
            self.scrivi("\x1b[200~" + testo + "\x1b[201~")

    def scorri(self, righe):
        """Rotella: righe > 0 va indietro nella storia, < 0 torna verso il fondo."""
        if righe > 0:
            self._tmux_cmd("copy-mode", "-e", "-t", self._bersaglio)
            self._in_scorrimento = True
        elif not self._in_scorrimento:
            return
        self._tmux_cmd("send-keys", "-X", "-N", str(abs(righe)), "-t", self._bersaglio,
                       "scroll-up" if righe > 0 else "scroll-down")
        r = self._tmux_cmd("display-message", "-p", "-t", self._bersaglio, "#{pane_in_mode}")
        self._in_scorrimento = r.stdout.strip() == "1"

    def righe_html(self):
        """Schermo come HTML, una stringa per riga: colori, inverso e cursore, così la voce scelta si vede."""
        with self._cond:
            if self._html[0] == self._versione:
                return self._html[1]
            schermo, uscita = self.schermo, []
            cursore = None if schermo.cursor.hidden else (schermo.cursor.y, schermo.cursor.x)
            for y in range(schermo.lines):
                riga, pezzi, css, testo = schermo.buffer[y], [], None, ""
                for x in range(schermo.columns):
                    c = riga[x]
                    if c.data == "":                # seconda metà di un carattere largo
                        continue
                    nuovo = _stile(c, cursore == (y, x))
                    if nuovo != css:
                        pezzi.append((css, testo))
                        css, testo = nuovo, ""
                    testo += c.data
                pezzi.append((css, testo))
                uscita.append('<span style="white-space:pre">' + "".join(
                    f'<span style="{k}">{html.escape(v)}</span>' if k else html.escape(v)
                    for k, v in pezzi if v) + "</span>")
            self._html = (self._versione, uscita)
            return uscita

    def righe(self):
        """Schermo come testo, una stringa per riga. Il cursore è un blocco ▌ dove c'è uno spazio."""
        with self._cond:
            righe = list(self.schermo.display)
            cy, cx = self.schermo.cursor.y, self.schermo.cursor.x
            if 0 <= cy < len(righe) and 0 <= cx < len(righe[cy]) and righe[cy][cx] == " ":
                righe[cy] = righe[cy][:cx] + "▌" + righe[cy][cx + 1:]
            return righe

    def testo(self, r1, c1, r2, c2):
        """Testo fra due celle (c2 esclusa), come lo copia un terminale: senza spazi in coda, e una riga che
        arriva fino al bordo prosegue nella successiva senza a capo (le cornici no)."""
        with self._cond:
            colonne, uscita = self.schermo.columns, ""
            for y in range(max(0, r1), min(r2, self.schermo.lines - 1) + 1):
                riga = self.schermo.buffer[y]
                da, a = (c1 if y == r1 else 0), (min(c2, colonne) if y == r2 else colonne)
                pezzo = "".join(riga[x].data for x in range(max(0, da), a))
                bordo = riga[colonne - 1].data
                continua = y < r2 and bordo != " " and not "\u2500" <= (bordo or "x") <= "\u259f"
                uscita += pezzo if continua else pezzo.rstrip() + ("\n" if y < r2 else "")
            return uscita

    def parola(self, r, c):
        """Colonne [inizio, fine) della parola sotto la cella; percorsi e indirizzi restano interi."""
        with self._cond:
            if not (0 <= r < self.schermo.lines and 0 <= c < self.schermo.columns):
                return [c, c]
            riga = self.schermo.buffer[r]
            dentro = lambda x: riga[x].data == "" or riga[x].data.isalnum() or riga[x].data in "_-./~:@%+#?&="
            if not dentro(c):
                return [c, c + 1]
            a = b = c
            while a > 0 and dentro(a - 1):
                a -= 1
            while b < self.schermo.columns and dentro(b):
                b += 1
            return [a, b]

    def ridimensiona(self, colonne, righe):
        """Cambia la misura del client: tmux adatta la finestra e il programma si ridisegna."""
        with self._cond:
            if (self.schermo.columns, self.schermo.lines) == (colonne, righe):
                return
            self.schermo.resize(righe, colonne)
            self._versione += 1
            self._misura_pty(colonne, righe)
        if self._proc.poll() is None:
            self._proc.send_signal(signal.SIGWINCH)   # il PTY non è il suo terminale di controllo: va avvisato

    def _misura_pty(self, colonne, righe):
        fcntl.ioctl(self._master, termios.TIOCSWINSZ, struct.pack("HHHH", righe, colonne, 0, 0))

    def attendi(self, testo, timeout=5.0):
        """Aspetta che «testo» compaia sullo schermo. Ritorna True/False, senza bloccare oltre timeout."""
        fine = time.monotonic() + timeout
        with self._cond:
            while True:
                if any(testo in riga for riga in self.schermo.display):
                    return True
                resta = fine - time.monotonic()
                if resta <= 0 or self._chiuso:
                    return False
                self._cond.wait(resta)

    def _tmux_cmd(self, *args):
        return subprocess.run([self._tmux, "-L", self._sock, *args], capture_output=True, text=True, timeout=5)

    def _leggi_misura(self):
        r = self._tmux_cmd("display-message", "-p", "-t", self._bersaglio, "#{window_width} #{window_height}")
        misura = r.stdout.split()
        return misura if r.returncode == 0 and len(misura) == 2 else None

    def _ripristina_misura(self):
        """Riporta la finestra alla misura di prima; poi torna a seguire gli eventuali altri terminali collegati."""
        if self._in_scorrimento:
            self._tmux_cmd("send-keys", "-X", "-t", self._bersaglio, "cancel")
        if self._misura_prima:
            self._tmux_cmd("resize-window", "-t", self._bersaglio, "-x", self._misura_prima[0], "-y", self._misura_prima[1])
        self._tmux_cmd("set-window-option", "-u", "-t", self._bersaglio, "window-size")

    def chiudi(self):
        """Chiude solo il client collegato: la sessione resta viva e torna alla misura di prima."""
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        try:
            self._ripristina_misura()
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            os.close(self._master)
        except OSError:
            pass

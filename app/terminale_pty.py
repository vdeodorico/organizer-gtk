"""Prototipo P1: un pannello del muro è un client tmux collegato a un PTY.

L'output del client passa da pyte, che tiene lo schermo virtuale; i tasti vanno al PTY, quindi a tmux.
Il client è avviato con «attach-session -f ignore-size»: non cambia la dimensione della sessione
(la sessione reale resta com'è, anche se il pannello è più piccolo). Chiudere il pannello chiude solo
il client: la sessione tmux resta viva.

Dipendenza: pyte (LGPL-3.0, pura Python). Senza pyte il modulo si importa ma PannelloTmux non parte.
"""
import fcntl
import os
import pty
import struct
import subprocess
import termios
import threading
import time

try:
    import pyte
except ImportError:          # il muro resta utilizzabile senza il prototipo
    pyte = None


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
        # Il client attaccato, anche con ignore-size, fa perdere una riga alla finestra e tmux non la recupera
        # da sola: per la durata del pannello la finestra va in «manual», e alla chiusura torna com'era.
        self._prima = self._opzione_locale()
        self._imposta_manuale()
        self._master, slave = pty.openpty()
        self._proc = subprocess.Popen(
            [tmux_bin, "-L", socket_tmux, "attach-session", "-f", "ignore-size", "-t", f"={sessione}"],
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
                self._cond.notify_all()
        with self._cond:
            self._chiuso = True
            self._cond.notify_all()

    def scrivi(self, testo):
        """Invia testo come digitato (i tasti speciali sono sequenze, es. '\\r' per Invio)."""
        os.write(self._master, testo.encode("utf-8"))

    def righe(self):
        """Schermo come testo, una stringa per riga. Il cursore è un blocco ▌ dove c'è uno spazio."""
        with self._cond:
            righe = list(self.schermo.display)
            cy, cx = self.schermo.cursor.y, self.schermo.cursor.x
            if 0 <= cy < len(righe) and 0 <= cx < len(righe[cy]) and righe[cy][cx] == " ":
                righe[cy] = righe[cy][:cx] + "▌" + righe[cy][cx + 1:]
            return righe

    def ridimensiona(self, colonne, righe):
        """Cambia solo la dimensione dello schermo virtuale e del PTY del client: la sessione tmux non cambia
        (il client è avviato con ignore-size)."""
        with self._cond:
            self.schermo.resize(righe, colonne)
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

    def _opzione_locale(self):
        """Valore di window-size impostato sulla finestra stessa (vuoto se eredita il valore globale)."""
        r = self._tmux_cmd("show-options", "-w", "-t", self._bersaglio, "window-size")
        return r.stdout.strip() if r.returncode == 0 else ""

    def _imposta_manuale(self):
        self._tmux_cmd("set-window-option", "-t", self._bersaglio, "window-size", "manual")

    def _ripristina_opzione(self):
        if self._prima:
            valore = self._prima.split(None, 1)[-1].strip('"')
            self._tmux_cmd("set-window-option", "-t", self._bersaglio, "window-size", valore)
        else:
            self._tmux_cmd("set-window-option", "-u", "-t", self._bersaglio, "window-size")

    def chiudi(self):
        """Chiude solo il client collegato: la sessione tmux non viene toccata (nemmeno la sua dimensione)."""
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        try:
            self._ripristina_opzione()
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            os.close(self._master)
        except OSError:
            pass

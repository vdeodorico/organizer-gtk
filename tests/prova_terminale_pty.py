"""Misura P1: latenza di digitazione con pannelli tmux collegati a PTY (prototipo app/terminale_pty.py).

Socket tmux isolato, sessioni di prova con bash. Per ogni numero di pannelli (3, 10, 20, 50) si collega
un pannello a ciascuna sessione, poi si inviano sonde a pannelli a turno: il tempo è quello fra
l'invio di un carattere e la sua comparsa sullo schermo virtuale (pyte). Non misura la finestra Qt.

    python3 tests/prova_terminale_pty.py [quante_sonde_per_pannello]
"""
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "app")]
import terminale_pty  # noqa: E402

SOCK = f"org-p1-{os.getpid()}"
SONDE = int(sys.argv[1]) if len(sys.argv) > 1 else 20
CARTELLA = Path(os.environ.get("TMPDIR", "/tmp")) / f"organizer-p1-{os.getpid()}"


def tmux(*args):
    return subprocess.run(["tmux", "-L", SOCK, *args], capture_output=True, text=True)


def p95(valori):
    v = sorted(valori)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]


def misura(n):
    tmux("kill-server")
    CARTELLA.mkdir(parents=True, exist_ok=True)
    nomi = [f"p{i:02d}" for i in range(n)]
    for nome in nomi:
        tmux("new-session", "-d", "-s", nome, "-c", str(CARTELLA), "-x", "100", "-y", "30",
             "bash --norc -i")
    time.sleep(0.8)
    pannelli = [terminale_pty.PannelloTmux(SOCK, nome) for nome in nomi]
    try:
        for p in pannelli:
            p.attendi("$", timeout=5)
        tempi, mancate = [], 0
        for k in range(SONDE):
            for i, p in enumerate(pannelli):
                marca = f"q{k:03d}x{i:02d}"
                t0 = time.perf_counter()
                p.scrivi(marca)
                ok = p.attendi(marca, timeout=2.0)
                if ok:
                    tempi.append((time.perf_counter() - t0) * 1000)
                else:
                    mancate += 1
                p.scrivi("\x15")          # Ctrl+U: cancella la riga, il prompt torna pulito
                p.attendi("$", timeout=1)
        return tempi, mancate
    finally:
        for p in pannelli:
            p.chiudi()
        tmux("kill-server")


def main():
    if terminale_pty.pyte is None:
        print("pyte non installato: prova non eseguita")
        return 2
    if not shutil.which("tmux"):
        print("tmux non trovato")
        return 2
    print(f"sonde per pannello: {SONDE}")
    print(f"{'pannelli':>9} {'sonde':>6} {'mediana ms':>11} {'p95 ms':>8} {'max ms':>8} {'mancate':>8}")
    esito = 0
    for n in (3, 10, 20, 50):
        tempi, mancate = misura(n)
        if not tempi:
            print(f"{n:>9} nessuna sonda riuscita")
            esito = 1
            continue
        print(f"{n:>9} {len(tempi):>6} {statistics.median(tempi):>11.1f} {p95(tempi):>8.1f} "
              f"{max(tempi):>8.1f} {mancate:>8}")
    shutil.rmtree(CARTELLA, ignore_errors=True)
    return esito


if __name__ == "__main__":
    sys.exit(main())

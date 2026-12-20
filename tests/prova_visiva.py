"""Prova visiva del muro: dati fittizi su un socket tmux di prova e uno screenshot a una dimensione.

Non fa parte dei test automatici (serve uno schermo o QT_QPA_PLATFORM=offscreen). Esempio:

    QT_QPA_PLATFORM=offscreen python3 tests/prova_visiva.py /percorso/uscita 1100 700 [sessioni]

Le sessioni di prova sono: ader (in attesa da 25 min), basic (in lavoro), t07 (riga di output lunga)
e, se si chiede «sette» o «cinque» come terzo argomento, altre sessioni per provare le griglie.
Ambiente isolato: HOME, dati e socket tmux di prova. Il socket reale «organizer» non viene toccato.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
USCITA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir())
LARGHEZZA = int(sys.argv[2]) if len(sys.argv) > 2 else 1100
ALTEZZA = int(sys.argv[3]) if len(sys.argv) > 3 else 700
INSIEME = sys.argv[4] if len(sys.argv) > 4 else "tre"

TMP = Path(tempfile.mkdtemp(prefix="organizer-visivo-"))
SOCK = f"org-visivo-{os.getpid()}"
DATI, CASA = TMP / "dati", TMP / "casa"
CASA.mkdir()
DATI.mkdir()
CWD = TMP / "dev" / "progetto"
CWD.mkdir(parents=True)
if SOCK == "organizer":
    raise SystemExit("socket di prova uguale a quello reale")

os.environ.update({"HOME": str(CASA), "ORGANIZER_HOME": str(DATI), "ORGANIZER_SOCK": SOCK,
                   "LANG": "it_IT.UTF-8", "XDG_CONFIG_HOME": str(CASA / ".config")})
sys.path[:0] = [str(REPO), str(REPO / "app")]
import organizer as org  # noqa: E402

ORG_PY = str(REPO / "organizer.py")


def tmux(*args):
    return subprocess.run(["tmux", "-L", SOCK, *args], capture_output=True, text=True)


def pane_di(nome):
    return tmux("display-message", "-p", "-t", f"={nome}:", "#{pane_id}").stdout.strip()


def hook(nome, evento, sid):
    server_pid = tmux("display-message", "-p", "#{pid}").stdout.strip()
    socket = tmux("display-message", "-p", "#{socket_path}").stdout.strip()
    env = dict(os.environ, TMUX_PANE=pane_di(nome), TMUX=f"{socket},{server_pid},0")
    payload = {"session_id": sid, "cwd": str(CWD), "prompt": evento, "transcript_path": ""}
    r = subprocess.run([sys.executable, ORG_PY, "hook", evento], input=json.dumps(payload),
                       capture_output=True, text=True, env=env, timeout=30)
    if r.returncode != 0:
        raise SystemExit(r.stderr)


def nuova(nome, gruppo_cwd=CWD):
    tmux("new-session", "-d", "-s", nome, "-c", str(gruppo_cwd), "sleep 3600")


NOMI = {"tre": ["ader", "basic", "t07"],
        "cinque": ["ader", "basic", "t07", "delta", "eco"],
        "sette": ["ader", "basic", "t07", "delta", "eco", "fox", "gamma"]}


def prepara(insieme="tre"):
    """Crea le sessioni di prova, lo stato (una in attesa da 25 minuti) e i gruppi. Ritorna i nomi."""
    nomi = NOMI[insieme]
    for n in nomi:
        nuova(n)
    time.sleep(0.5)
    for i, n in enumerate(nomi):
        hook(n, "UserPromptSubmit", f"sid-prova-{i:04d}-aaaa-bbbb-cccc-000000000000")
    hook("ader", "Notification", "sid-prova-0000-aaaa-bbbb-cccc-000000000000")
    # la richiesta di Ader risale a 25 minuti fa: l'attesa è di 25 minuti
    con = sqlite3.connect(DATI / "organizer.db")
    con.execute("UPDATE eventi SET ts = datetime('now','localtime','-25 minutes') WHERE evento='Notification'")
    con.commit()
    con.close()
    if "t07" in nomi:
        lunga = "output di prova " + "parola-lunga-senza-spazi-" * 6
        tmux("send-keys", "-t", "=t07:", "-l", f"echo {lunga}")
        tmux("send-keys", "-t", "=t07:", "Enter")
    gruppi = {"Clienti": [n for n in ["ader", "basic"] if n in nomi], "Lavori": [n for n in ["t07"] if n in nomi]}
    (DATI / "schede.json").write_text(json.dumps(gruppi, ensure_ascii=False))
    return nomi


def fine(codice):
    """Chiude il server tmux di prova (os._exit salta il finally) e termina."""
    subprocess.run(["tmux", "-L", SOCK, "kill-server"], capture_output=True)
    os._exit(codice)


def main():
    nomi = prepara(INSIEME)

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    import organizer_qt as qt  # noqa: E402

    app = QGuiApplication(sys.argv[:1])
    muro = qt.Muro()
    motore = QQmlApplicationEngine()
    motore.rootContext().setContextProperty("muro", muro)
    motore.load(QUrl.fromLocalFile(str(REPO / "app" / "Muro.qml")))
    finestra = motore.rootObjects()[0]   # la Window di Muro.qml
    radice = finestra
    radice.setWidth(LARGHEZZA)
    radice.setHeight(ALTEZZA)
    muro.avvia()
    scadenza = time.time() + 3
    while time.time() < scadenza:
        app.processEvents()
        time.sleep(0.02)
    USCITA.mkdir(parents=True, exist_ok=True)
    nome_file = USCITA / f"muro_{LARGHEZZA}x{ALTEZZA}_{INSIEME}_scala{os.environ.get('QT_SCALE_FACTOR', '1')}.png"
    from PySide6.QtQuick import QQuickItem
    attesa = radice.findChild(QQuickItem).grabToImage()   # il primo elemento: il Rectangle radice
    fatto = []
    attesa.ready.connect(lambda: fatto.append(attesa.image().save(str(nome_file))))
    scadenza = time.time() + 5
    while not fatto and time.time() < scadenza:
        app.processEvents()
        time.sleep(0.02)
    if not fatto:
        raise SystemExit("schermata non salvata")
    geo = muro.geometria(len(nomi), LARGHEZZA - 24, ALTEZZA - 146)
    print("schermata:", nome_file)
    print("riquadri:", [(round(r["x"]), round(r["y"]), round(r["w"]), round(r["h"])) for r in geo["riquadri"]])
    sys.stdout.flush()
    fine(0)   # niente smontaggio: il muro resta vivo fino all'uscita, come nell'app


if __name__ == "__main__":
    try:
        main()
    finally:
        subprocess.run(["tmux", "-L", SOCK, "kill-server"], capture_output=True)

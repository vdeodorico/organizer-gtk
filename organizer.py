#!/usr/bin/env python3
"""Organizer delle sessioni Claude Code, con storico in un unico file SQLite (organizer.db).

  organizer.py hook <evento>   chiamato dagli hook di Claude Code (JSON su stdin)
  organizer.py server          lavagna web (LAN/Tailscale), protetta da token
  organizer.py stats           statistiche da terminale
  organizer.py versione        versione installata
"""
import json
import os
import re
import shlex
import secrets
import sqlite3
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = Path(os.environ.get("ORGANIZER_HOME") or Path(__file__).resolve().parent)
DB = BASE / "organizer.db"
TOKEN_FILE = BASE / ".token"
PORTA = 8787

# Versione mostrata in tutte le interfacce e dal comando «organizer.py versione».
# Va aumentata a ogni PR che cambia il comportamento.
VERSIONE = "0.2.8"
DATA_VERSIONE = "2026-12-22"

SCHEMA = """
CREATE TABLE IF NOT EXISTS eventi (
    id          INTEGER PRIMARY KEY,
    ts          TEXT NOT NULL,           -- 'YYYY-MM-DD HH:MM:SS' ora locale
    session_id  TEXT NOT NULL,
    progetto    TEXT,
    cwd         TEXT,
    evento      TEXT NOT NULL,           -- hook Claude: UserPromptSubmit, Notification, Stop
    stato       TEXT NOT NULL,           -- lavoro | attesa | finita
    messaggio   TEXT,
    pid         INTEGER                  -- pid del processo claude (per capire se è morta)
);
CREATE INDEX IF NOT EXISTS idx_eventi_sessione ON eventi(session_id, id);
CREATE INDEX IF NOT EXISTS idx_eventi_ts ON eventi(ts);
CREATE TABLE IF NOT EXISTS consumi (
    session_id      TEXT PRIMARY KEY,    -- una riga per sessione, aggiornata a ogni turno
    progetto        TEXT,
    modello         TEXT,
    aggiornato      TEXT,
    turni           INTEGER,             -- risposte di Claude nella sessione
    input_tokens    INTEGER,
    cache_scrittura INTEGER,
    cache_lettura   INTEGER,
    output_tokens   INTEGER,
    contesto_ultimo INTEGER              -- token di contesto all'ultimo turno (dimensione attuale)
);
"""


SCHEMA_TERMINALI = """
CREATE TABLE IF NOT EXISTS terminali (
    nome            TEXT PRIMARY KEY,    -- nome della sessione tmux
    cartella        TEXT,
    claude_session  TEXT,                -- id della sessione Claude, per --resume
    aggiornato      TEXT                 -- ultimo evento ricevuto
);
"""


SCHEMA_PIANI = """
CREATE TABLE IF NOT EXISTS piani (
    id        INTEGER PRIMARY KEY,
    progetto  TEXT NOT NULL,              -- nome della cartella (come in consumi)
    ts        TEXT NOT NULL,              -- quando è finito il turno
    sessione  TEXT,                       -- sessione tmux, se nota
    testo     TEXT NOT NULL             -- riassunto breve dell'ultimo turno con modifiche
);
CREATE INDEX IF NOT EXISTS idx_piani_progetto ON piani(progetto, id);
"""


def connetti():
    con = sqlite3.connect(DB, timeout=10)  # attende se più hook scrivono insieme
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    con.executescript(SCHEMA_TERMINALI)
    con.executescript(SCHEMA_PIANI)
    return con


def notifica(titolo, testo):
    env = dict(os.environ)
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{os.getuid()}/bus")
    try:
        subprocess.run(["notify-send", "-a", "Claude", titolo, testo[:200]],
                       env=env, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


EVENTI_STATO = {
    "UserPromptSubmit": "lavoro",   # l'utente ha scritto: la sessione lavora
    "Notification": "attesa",       # Claude chiede qualcosa / un permesso
    "Stop": "finita",               # turno concluso
}


def leggi_consumi(percorso):
    """Somma l'uso di token dalla trascrizione della sessione, contando una volta per messaggio."""
    usi = {}
    modello = ""
    try:
        righe = Path(percorso).read_text(errors="ignore").splitlines()
    except OSError:
        return None
    for riga in righe:
        try:
            r = json.loads(riga)
        except json.JSONDecodeError:
            continue
        m = r.get("message") or {}
        if r.get("type") != "assistant" or not m.get("usage"):
            continue
        usi[m.get("id", id(m))] = m["usage"]  # l'ultimo blocco vale per ogni messaggio
        modello = m.get("model", modello)
    if not usi:
        return None
    u = list(usi.values())
    somma = lambda k: sum(x.get(k, 0) or 0 for x in u)
    ultimo = u[-1]
    contesto = (ultimo.get("input_tokens", 0) or 0) + (ultimo.get("cache_read_input_tokens", 0) or 0) \
        + (ultimo.get("cache_creation_input_tokens", 0) or 0)
    return {
        "modello": modello, "turni": len(u),
        "input_tokens": somma("input_tokens"),
        "cache_scrittura": somma("cache_creation_input_tokens"),
        "cache_lettura": somma("cache_read_input_tokens"),
        "output_tokens": somma("output_tokens"),
        "contesto_ultimo": contesto,
    }


def registra_consumi(con, session_id, progetto, percorso):
    c = leggi_consumi(percorso) if percorso else None
    if not c:
        return
    con.execute(
        """INSERT INTO consumi (session_id, progetto, modello, aggiornato, turni, input_tokens,
               cache_scrittura, cache_lettura, output_tokens, contesto_ultimo)
           VALUES (?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(session_id) DO UPDATE SET progetto=excluded.progetto, modello=excluded.modello,
               aggiornato=excluded.aggiornato, turni=excluded.turni, input_tokens=excluded.input_tokens,
               cache_scrittura=excluded.cache_scrittura, cache_lettura=excluded.cache_lettura,
               output_tokens=excluded.output_tokens, contesto_ultimo=excluded.contesto_ultimo""",
        (session_id, progetto, c["modello"], time.strftime("%Y-%m-%d %H:%M:%S"), c["turni"],
         c["input_tokens"], c["cache_scrittura"], c["cache_lettura"], c["output_tokens"],
         c["contesto_ultimo"]),
    )


def _salva_terminale(con, payload, cwd, session_id):
    """Ricorda in quale terminale tmux gira questa sessione, per ripristinarla dopo un riavvio."""
    pane = os.environ.get("TMUX_PANE")
    if not pane or session_id.startswith("sconosciuta-"):
        return
    r = subprocess.run(["tmux", "display", "-p", "-t", pane, "#{session_name}"],
                       capture_output=True, text=True)
    nome = r.stdout.strip()
    if r.returncode != 0 or not NOME_RE.match(nome):
        return
    con.execute(
        "INSERT INTO terminali (nome, cartella, claude_session, aggiornato) VALUES (?,?,?,?)"
        " ON CONFLICT(nome) DO UPDATE SET cartella=excluded.cartella,"
        " claude_session=excluded.claude_session, aggiornato=excluded.aggiornato",
        (nome, cwd, session_id, time.strftime("%Y-%m-%d %H:%M:%S")))


STRUMENTI_MODIFICA = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def _ultimo_turno(percorso):
    """Ultimo testo di Claude e nomi degli strumenti usati nell'ultimo turno (dal file della trascrizione)."""
    if not percorso or not os.path.isfile(percorso):
        return "", set()
    try:
        righe = Path(percorso).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return "", set()
    testo, strumenti = "", set()
    for riga in reversed(righe[-2000:]):
        try:
            d = json.loads(riga)
        except json.JSONDecodeError:
            continue
        tipo = d.get("type")
        contenuto = (d.get("message") or {}).get("content")
        if tipo == "user":
            if isinstance(contenuto, str) or (isinstance(contenuto, list) and any(
                    isinstance(b, dict) and b.get("type") == "text" for b in contenuto)):
                break                      # messaggio dell'utente: inizio del turno
            continue
        if tipo != "assistant" or not isinstance(contenuto, list):
            continue
        for b in contenuto:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                strumenti.add(b.get("name", ""))
            elif b.get("type") == "text" and not testo:
                testo = (b.get("text") or "").strip()   # il primo incontrato è l'ultimo in ordine di tempo
    return testo, strumenti


def registra_piano(con, progetto, session_id, percorso):
    """Riga di piano per progetto: solo dopo i turni in cui Claude ha modificato file."""
    testo, strumenti = _ultimo_turno(percorso)
    if not testo or not (strumenti & STRUMENTI_MODIFICA):
        return
    breve = re.sub(r"\s+", " ", testo)[:300]
    ultimo = con.execute("SELECT testo FROM piani WHERE progetto=? ORDER BY id DESC LIMIT 1",
                         (progetto,)).fetchone()
    if ultimo and ultimo["testo"] == breve:
        return
    con.execute("INSERT INTO piani (progetto, ts, sessione, testo) VALUES (?,?,?,?)",
                (progetto, time.strftime("%Y-%m-%d %H:%M:%S"), session_id, breve))
    con.execute("DELETE FROM piani WHERE progetto=? AND id NOT IN"
                " (SELECT id FROM piani WHERE progetto=? ORDER BY id DESC LIMIT 40)", (progetto, progetto))


def hook(evento):
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        payload = {}
    session_id = payload.get("session_id") or f"sconosciuta-{os.getpid()}"
    cwd = payload.get("cwd", "")
    progetto = Path(cwd).name if cwd else "?"
    stato = EVENTI_STATO.get(evento, "lavoro")
    if evento == "Notification":
        messaggio = payload.get("message", "Richiede la tua attenzione")
        notifica(f"Claude · {progetto}: serve te", messaggio)
    elif evento == "Stop":
        messaggio = "Turno concluso"
    else:
        messaggio = (payload.get("prompt") or evento)[:300]

    con = connetti()
    with con:
        _salva_terminale(con, payload, cwd, session_id)
        con.execute(
            "INSERT INTO eventi (ts, session_id, progetto, cwd, evento, stato, messaggio, pid)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (time.strftime("%Y-%m-%d %H:%M:%S"), session_id, progetto, cwd,
             evento, stato, messaggio, os.getppid()),
        )
        if evento == "Stop":
            registra_consumi(con, session_id, progetto, payload.get("transcript_path"))
            registra_piano(con, progetto, session_id, payload.get("transcript_path"))
    con.close()
    return 0


def _relativa(cartella):
    """Cartella come percorso relativo a ~/dev (None se fuori da lì)."""
    if not cartella:
        return None
    try:
        p = Path(cartella).resolve()
    except OSError:
        return None
    if p == ROOT:
        return ""
    return p.relative_to(ROOT).as_posix() if ROOT in p.parents else None


def sessioni_attuali(con):
    """Ultimo evento di ogni sessione, con controllo che il processo sia ancora vivo."""
    righe = con.execute("""
        SELECT e.* FROM eventi e
        JOIN (SELECT session_id, MAX(id) AS mid FROM eventi GROUP BY session_id) m
          ON e.id = m.mid
    """).fetchall()
    out = []
    for r in righe:
        d = dict(r)
        vivo = bool(d["pid"]) and Path(f"/proc/{d['pid']}").exists()
        d["vivo"] = vivo
        d["aggiornato"] = d["ts"]
        d["ultimo_messaggio"] = d["messaggio"]
        d["stato_visibile"] = d["stato"] if vivo or d["stato"] == "finita" else "morta"
        out.append(d)
    ordine = {"attesa": 0, "morta": 1, "lavoro": 2, "finita": 3}
    out.sort(key=lambda d: (ordine.get(d["stato_visibile"], 9), d["ts"]))
    for d in out:
        d["stato"] = d["stato_visibile"]
    return out


def statistiche(con):
    per_progetto = [dict(r) for r in con.execute("""
        SELECT progetto,
               COUNT(DISTINCT session_id)                              AS sessioni,
               SUM(evento = 'Notification')                            AS richieste_attenzione,
               SUM(evento = 'Stop')                                    AS turni_conclusi,
               SUM(evento = 'UserPromptSubmit')                        AS messaggi_inviati,
               MAX(ts)                                                 AS ultima_attivita
        FROM eventi GROUP BY progetto ORDER BY turni_conclusi DESC
    """)]
    per_giorno = [dict(r) for r in con.execute("""
        SELECT substr(ts,1,10) AS giorno,
               SUM(evento = 'UserPromptSubmit') AS messaggi,
               SUM(evento = 'Notification')     AS richieste_attenzione,
               SUM(evento = 'Stop')             AS turni_conclusi
        FROM eventi GROUP BY giorno ORDER BY giorno DESC LIMIT 30
    """)]
    storico = [dict(r) for r in con.execute("""
        SELECT ts, progetto, evento, stato, messaggio FROM eventi ORDER BY id DESC LIMIT 200
    """)]
    totali = dict(con.execute("""
        SELECT COUNT(*) AS eventi, COUNT(DISTINCT session_id) AS sessioni,
               COUNT(DISTINCT progetto) AS progetti FROM eventi
    """).fetchone())
    consumi = [dict(r) for r in con.execute("""
        SELECT progetto, modello, turni, input_tokens, cache_scrittura, cache_lettura,
               output_tokens, contesto_ultimo, aggiornato, session_id
        FROM consumi ORDER BY contesto_ultimo DESC
    """)]
    consigli = consiglia(consumi)
    return {"totali": totali, "per_progetto": per_progetto,
            "per_giorno": per_giorno, "storico": storico,
            "consumi": consumi, "consigli": consigli}


def consiglia(consumi):
    """Regole semplici e leggibili: quando resettare, quando cambiare modello."""
    out = []
    for c in consumi:
        nome = c["progetto"] or c["session_id"]
        ctx = c["contesto_ultimo"] or 0
        if ctx > 150_000:
            out.append(f"{nome}: il contesto è di {ctx//1000}k token. Ogni turno rilegge tutto: "
                       "conviene /compact o una sessione nuova per il prossimo compito.")
        elif c["turni"] and c["turni"] > 80 and ctx > 80_000:
            out.append(f"{nome}: {c['turni']} risposte e contesto {ctx//1000}k. "
                       "Se hai cambiato argomento, /clear.")
        if c["modello"] and "opus" in c["modello"] and c["output_tokens"] and c["output_tokens"] < 20_000:
            out.append(f"{nome}: uso di Opus con poca produzione ({c['output_tokens']} output). "
                       "Per lavori ripetitivi o di lettura basta Sonnet.")
    return out or ["Nessun consiglio: i consumi sono nella norma."]


def stampa_statistiche():
    con = connetti()
    s = statistiche(con)
    con.close()
    print(f"Eventi: {s['totali']['eventi']}  Sessioni: {s['totali']['sessioni']}"
          f"  Progetti: {s['totali']['progetti']}\n")
    print(f"{'progetto':<20}{'sess':>6}{'attenz':>8}{'turni':>7}{'msg':>6}  ultima attività")
    for p in s["per_progetto"]:
        print(f"{str(p['progetto']):<20}{p['sessioni']:>6}{p['richieste_attenzione']:>8}"
              f"{p['turni_conclusi']:>7}{p['messaggi_inviati']:>6}  {p['ultima_attivita']}")


ROOT = Path.home() / "dev"                  # le sole cartelle che si possono avviare
SCRIPT = BASE / "organizer-tmux.sh"
SCHEDE_FILE = BASE / "schede.json"
TITOLI_FILE = BASE / "titoli.json"
TMUX_SOCK = os.environ.get("ORGANIZER_SOCK", "organizer")
CLAUDE_CMD = os.environ.get("CLAUDE_CMD", "claude")
NOME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
ORA_LIMITE_RESET_TOKEN = 150_000


def tmux(*args, timeout=10):
    return subprocess.run(["tmux", "-L", TMUX_SOCK, *args],
                          capture_output=True, text=True, timeout=timeout)


def e_contenitore(nome, finestra, contrassegno):
    """Contenitori interni del cruscotto, non sessioni Claude.

    I contenitori creati da organizer-tmux.sh hanno il contrassegno @organizer_interno=1.
    Quelli creati prima del contrassegno si riconoscono dalla sola finestra «muro».
    Una sessione reale con un nome scheda-* resta visibile."""
    if nome == "organizer" or contrassegno == "1":
        return True
    return nome.startswith("scheda-") and finestra == "muro"


def sessioni_tmux():
    """Sessioni Claude vive nel socket organizer (escluso il cruscotto e i contenitori delle schede)."""
    r = tmux("list-sessions", "-F",
             "#{session_name}|#{session_activity}|#{window_name}|#{@organizer_interno}|#{pane_current_path}")
    out = []
    if r.returncode != 0:
        return out
    for riga in r.stdout.splitlines():
        nome, att, finestra, contrassegno, cartella = (riga.split("|", 4) + ["", "", "", "", ""])[:5]
        if e_contenitore(nome, finestra, contrassegno):
            continue
        out.append({"nome": nome, "attivita": int(att or 0), "cartella": cartella,
                    "pannello": pannello_di(nome), "anteprima": anteprima(nome, 300)})
    return out


def pannello_di(nome):
    """Identificatore del pannello attivo della sessione (es. %3), o "" se non si legge."""
    r = tmux("display-message", "-p", "-t", "=" + nome + ":", "#{pane_id}")
    return r.stdout.strip() if r.returncode == 0 else ""


def anteprima(nome, righe=40):
    """Ultime righe non vuote del terminale della sessione, come appaiono a schermo."""
    r = tmux("capture-pane", "-p", "-J", "-t", nome, "-S", f"-{righe * 3}")
    if r.returncode != 0:
        return []
    testo = [x.rstrip() for x in r.stdout.splitlines()]
    while testo and not testo[-1].strip():
        testo.pop()
    return testo[-righe:]


def stato_completo(con):
    """Una scheda per ogni sessione tmux, con stato, consumi e icone di reset/inattività."""
    adesso = time.time()
    sessioni = []
    cartelle_tmux = set()
    for t in sessioni_tmux():
        cartelle_tmux.add(t["cartella"])
        # lo stato viene dalla conversazione registrata per questo terminale, non dalla cartella:
        # due conversazioni nella stessa cartella non si scambiano più gli eventi
        term = con.execute("SELECT claude_session FROM terminali WHERE nome=?", (t["nome"],)).fetchone()
        sid = term["claude_session"] if term else None
        ev = con.execute(
            "SELECT id, ts, stato, messaggio FROM eventi WHERE session_id=? ORDER BY id DESC LIMIT 1",
            (sid,)).fetchone() if sid else None
        progetto = Path(t["cartella"]).name if t["cartella"] else t["nome"]
        cons = con.execute(
            "SELECT modello, turni, contesto_ultimo, output_tokens FROM consumi WHERE progetto=?"
            " ORDER BY aggiornato DESC LIMIT 1", (progetto,)).fetchone()
        inattiva_min = int((adesso - t["attivita"]) / 60)
        if not sid:
            stato = "sconosciuto"          # nessuna conversazione associata: non si sa a chi si scrive
        else:
            stato = ev["stato"] if ev else "lavoro"
        icone = []
        if stato == "attesa":
            icone.append("attesa")                 # lampeggia: serve una tua risposta
        if cons and (cons["contesto_ultimo"] or 0) > ORA_LIMITE_RESET_TOKEN:
            icone.append("reset")                  # contesto grande: conviene /compact o nuova sessione
        if stato == "finita" and inattiva_min > 120:
            icone.append("ferma")                  # nessuna attività da oltre 2 ore
        # da quanti minuti aspetta una risposta (0 se non sta aspettando)
        attesa_min = 0
        if stato == "attesa" and ev:
            try:
                inizio = time.mktime(time.strptime(ev["ts"], "%Y-%m-%d %H:%M:%S"))
                attesa_min = max(0, int((adesso - inizio) / 60))
            except (TypeError, ValueError):
                attesa_min = 0
        sessioni.append({
            "nome": t["nome"], "sessione": sid, "pannello": t["pannello"],
            "evento_id": ev["id"] if ev else None,
            "cartella": t["cartella"], "progetto": progetto,
            "relativa": _relativa(t["cartella"]),
            "attesa_min": attesa_min,
            "stato": stato, "messaggio": ev["messaggio"] if ev else "avviata ora",
            "ultimo_evento": ev["ts"] if ev else None,
            "inattiva_min": inattiva_min, "icone": icone,
            "modello": cons["modello"] if cons else None,
            "turni": cons["turni"] if cons else None,
            "contesto": cons["contesto_ultimo"] if cons else None,
            "anteprima": t["anteprima"],
        })
    # sessioni non più in tmux: solo lo storico (morte o chiuse)
    fuori = []
    for d in sessioni_attuali(con):
        if d["cwd"] in cartelle_tmux:
            continue
        if d["stato"] in ("attesa", "lavoro"):
            d["stato"] = "morta"
        fuori.append(d)
    titoli = leggi_titoli()
    for d in sessioni:
        d["titolo"] = titoli.get(d["nome"], "")
    attive = {t["nome"] for t in sessioni_tmux()}
    da_ripristinare = [dict(r, relativa=_relativa(r["cartella"])) for r in con.execute(
        "SELECT nome, cartella, claude_session, aggiornato FROM terminali"
        " WHERE claude_session IS NOT NULL ORDER BY aggiornato DESC") if r["nome"] not in attive]
    return {"sessioni": sessioni, "fuori_tmux": fuori, "da_ripristinare": da_ripristinare}


def leggi_schede():
    if SCHEDE_FILE.exists():
        try:
            return json.loads(SCHEDE_FILE.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def leggi_titoli():
    if TITOLI_FILE.exists():
        try:
            return json.loads(TITOLI_FILE.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def salva_titolo(nome, titolo):
    if not NOME_RE.match(nome):
        raise ValueError("nome sessione non valido")
    titolo = re.sub(r"[\x00-\x1f]", "", titolo or "").strip()[:60]
    dati = leggi_titoli()
    if titolo:
        dati[nome] = titolo
    else:
        dati.pop(nome, None)
    TITOLI_FILE.write_text(json.dumps(dati, ensure_ascii=False, indent=2))


def salva_schede(dati):
    for nome, sess in dati.items():
        if not NOME_RE.match(nome) or not all(NOME_RE.match(x) for x in sess):
            raise ValueError(f"nome non valido: {nome}")
    SCHEDE_FILE.write_text(json.dumps(dati, ensure_ascii=False, indent=2))


def elenco_cartelle(rel):
    base = (ROOT / rel).resolve()
    if base != ROOT and ROOT not in base.parents:
        raise ValueError("fuori da ~/dev")
    if not base.is_dir():
        raise ValueError("non è una cartella")

    def rel_di(p):
        return "" if p == ROOT else p.relative_to(ROOT).as_posix()

    dirs = sorted(p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith("."))
    return {"percorso": rel_di(base),
            "genitore": None if base == ROOT else rel_di(base.parent),
            "cartelle": dirs}


def nome_da_testo(testo):
    """Dal nome scritto a mano al nome di sessione: spazi e segni diventano «-», gli accenti si tolgono.
    «Gestione documentale» -> «Gestione-documentale». Ritorna "" se non resta niente di valido."""
    import unicodedata
    piano = unicodedata.normalize("NFKD", testo or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9_-]+", "-", piano).strip("-")[:40].strip("-")


def cartella_da_testo(testo):
    """Accetta «ADER», «~/dev/ADER» e «/home/.../dev/ADER»: ritorna sempre il percorso relativo a ~/dev."""
    testo = (testo or "").strip()
    if testo == "~" or testo.startswith("~/"):
        testo = str(Path.home()) + testo[1:]
    return testo


def ultima_cartella(con):
    """Cartella (relativa a ~/dev) del terminale usato per ultimo; "" se non ce n'è una che esista ancora."""
    for riga in con.execute("SELECT cartella FROM terminali ORDER BY aggiornato DESC"):
        rel = _relativa(riga["cartella"])
        if rel and (ROOT / rel).is_dir():
            return rel
    return ""


def nuova_sessione(nome, rel, esterna=True):
    """Crea la sessione tmux. esterna=True apre anche una finestra di terminale; l'app la mostra da sé."""
    if not NOME_RE.match(nome):
        raise ValueError("nome non valido (lettere, cifre, - e _)")
    rel = cartella_da_testo(rel)
    cartella = (ROOT / rel).resolve()
    if cartella != ROOT and ROOT not in cartella.parents:
        raise ValueError("la cartella deve stare dentro ~/dev: scrivi solo il nome, per esempio ADER")
    if not cartella.is_dir():
        raise ValueError(f"la cartella {cartella} non esiste")
    if tmux("has-session", "-t", nome).returncode == 0:
        raise ValueError("esiste già una sessione con questo nome")
    r = subprocess.run([str(SCRIPT), "nuova", nome, str(cartella)],
                       capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        raise ValueError(r.stderr.strip() or "avvio fallito")
    if not esterna:
        return
    try:
        apri_sessione(nome)   # così la sessione compare subito sullo schermo
    except (OSError, subprocess.SubprocessError, ValueError):
        pass                  # la sessione c'è comunque: si apre dal pulsante sulla card


def ripristina(nome):
    """Riapre un terminale salvato: nella sua cartella, riprende la sessione Claude."""
    if not NOME_RE.match(nome or ""):
        raise ValueError("nome non valido")
    con = connetti()
    riga = con.execute("SELECT cartella, claude_session FROM terminali WHERE nome=?", (nome,)).fetchone()
    if not riga or not riga["claude_session"]:
        raise ValueError(f"nessun terminale salvato chiamato {nome}")
    if any(t["nome"] == nome for t in sessioni_tmux()):
        raise ValueError(f"{nome} è già aperto")
    cartella = riga["cartella"]
    if not cartella or not os.path.isdir(cartella):
        raise ValueError(f"cartella non trovata: {cartella}")
    cmd = f"{CLAUDE_CMD} --resume {shlex.quote(riga['claude_session'])}"
    subprocess.run(["tmux", "-L", TMUX_SOCK, "new-session", "-d", "-s", nome, "-c", cartella,
                    "-x", "200", "-y", "50", f"bash -lc {shlex.quote(cmd + '; exec bash')}"],
                   check=True, capture_output=True, text=True)
    return True


def ripristina_tutte():
    ripristinati, errori = [], []
    for d in stato_completo(connetti())["da_ripristinare"]:
        try:
            ripristina(d["nome"])
            ripristinati.append(d["nome"])
        except ValueError as e:
            errori.append(str(e))
    return ripristinati, errori


# ---- elenco delle sessioni aperte (P3): sopravvive al riavvio, si riapre sessione per sessione ----
# Regole: il file cambia solo quando tmux risponde (riavvio, socket sparito o server fermato lo lasciano
# com'è). Una sessione sparita mentre il server risponde, o chiusa dal muro, esce dall'elenco.
ELENCO_APERTE_FILE = BASE / "sessioni_aperte.json"


def scrivi_atomico(percorso, testo):
    """Scrive su un file temporaneo nella stessa cartella e poi lo rinomina: niente file a metà."""
    percorso = Path(percorso)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    tmp = percorso.with_name(f"{percorso.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(testo)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, percorso)


def nomi_vivi():
    """Nomi delle sessioni nel socket, oppure None se tmux non risponde."""
    r = tmux("list-sessions", "-F", "#{session_name}")
    if r.returncode != 0:
        return None
    return [riga for riga in r.stdout.splitlines() if NOME_RE.match(riga)]


def leggi_elenco_aperte():
    """Le sessioni dell'ultimo salvataggio valido. File mancante o rotto: elenco vuoto, il file non si tocca."""
    try:
        dati = json.loads(ELENCO_APERTE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(dati, dict) or not isinstance(dati.get("sessioni"), list):
        return []
    return [d for d in dati["sessioni"] if isinstance(d, dict) and NOME_RE.match(str(d.get("nome", "")))]


def _scrivi_elenco(sessioni):
    testo = json.dumps({"versione": 1, "sessioni": sessioni}, ensure_ascii=False, indent=2)
    if ELENCO_APERTE_FILE.exists() and ELENCO_APERTE_FILE.read_text(encoding="utf-8") == testo:
        return False
    scrivi_atomico(ELENCO_APERTE_FILE, testo)
    return True


def aggiorna_elenco_aperte(con, sessioni):
    """Chiamata a ogni giro del muro con le sessioni viste da stato_completo.
    Ritorna True se ha scritto il file; False se tmux non risponde (il file resta com'è)."""
    vivi = nomi_vivi()
    if vivi is None:
        return False
    per_nome = {d["nome"]: d for d in sessioni if d.get("nome") in vivi}
    nuovo = []
    for nome in vivi:
        d = per_nome.get(nome, {})
        term = con.execute("SELECT claude_session FROM terminali WHERE nome=?", (nome,)).fetchone()
        nuovo.append({"nome": nome, "cartella": d.get("cartella") or "",
                      "claude_session": term["claude_session"] if term else None})
    return _scrivi_elenco(sorted(nuovo, key=lambda d: d["nome"]))


def dimentica_aperta(nome):
    """Chiusura volontaria dal muro: la sessione esce dall'elenco, così non si riapre da sola."""
    restanti = [d for d in leggi_elenco_aperte() if d["nome"] != nome]
    _scrivi_elenco(restanti)


def da_riaprire():
    """Sessioni salvate che oggi non sono vive: da riaprire una per una, mai tutte insieme."""
    vivi = nomi_vivi() or []          # tmux spento (riavvio): nessuna sessione è viva
    return [d for d in leggi_elenco_aperte() if d["nome"] not in vivi]


def progetti(con):
    """Un progetto per cartella: i suoi terminali (aperti o da ripristinare) e il piano recente."""
    attive = {t["nome"] for t in sessioni_tmux()}
    per = {}
    for r in con.execute("SELECT nome, cartella, claude_session, aggiornato FROM terminali"
                         " WHERE cartella IS NOT NULL ORDER BY aggiornato DESC"):
        nome_p = Path(r["cartella"]).name
        p = per.setdefault(nome_p, {"nome": nome_p, "cartella": r["cartella"],
                                    "relativa": _relativa(r["cartella"]),
                                    "ultimo": r["aggiornato"], "terminali": []})
        p["terminali"].append({"nome": r["nome"], "aperto": r["nome"] in attive,
                               "ripristinabile": bool(r["claude_session"])})
    for p in per.values():
        p["piano"] = [dict(x) for x in con.execute(
            "SELECT ts, testo FROM piani WHERE progetto=? ORDER BY id DESC LIMIT 8", (p["nome"],))]
    return sorted(per.values(), key=lambda p: p["ultimo"] or "", reverse=True)


def apri_progetto(nome):
    """Riapre i terminali chiusi del progetto e ne fa una scheda con tutti i suoi terminali."""
    progetto = next((p for p in progetti(connetti()) if p["nome"] == nome), None)
    if not progetto:
        raise ValueError("progetto non trovato")
    riaperti, errori = [], []
    for t in progetto["terminali"]:
        if not t["aperto"] and t["ripristinabile"]:
            try:
                ripristina(t["nome"])
                riaperti.append(t["nome"])
            except (ValueError, subprocess.SubprocessError) as e:
                errori.append(str(e))
    membri = [t["nome"] for t in progetto["terminali"] if t["aperto"] or t["nome"] in riaperti]
    scheda = re.sub(r"[^A-Za-z0-9_-]", "-", nome)[:40] or "progetto"
    dati = leggi_schede()
    dati[scheda] = membri
    salva_schede(dati)
    return {"scheda": scheda, "sessioni": membri, "riaperti": riaperti, "errori": errori}


RIASSUNTI_DIR = BASE / "riassunti"           # riassunti salvati prima di ogni /clear (locali, non nel repo)
REGISTRO_AZIONI = BASE / "azioni.jsonl"      # data, azione, sessione, conferma ed esito: mai il testo dei comandi


def trascrizione_di(sid):
    """File della trascrizione di una conversazione Claude, o None se non si trova."""
    if not sid or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", sid):
        return None
    for p in (Path.home() / ".claude" / "projects").glob(f"*/{sid}.jsonl"):
        return p
    return None


def riassunto_del_turno(percorso, richiesta):
    """Testo della risposta di Claude alla richiesta data, o "" se non è possibile dimostrarlo.

    Vale solo se l'ultimo messaggio dell'utente nella trascrizione contiene la richiesta:
    così un riassunto non può essere attribuito a un turno diverso."""
    if not percorso or not richiesta:
        return ""
    try:
        righe = Path(percorso).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return ""
    blocchi = []                                # dal più recente al più vecchio
    for riga in reversed(righe[-4000:]):
        try:
            d = json.loads(riga)
        except json.JSONDecodeError:
            continue
        tipo = d.get("type")
        contenuto = (d.get("message") or {}).get("content")
        if tipo == "user":
            if isinstance(contenuto, str):
                testo_utente = contenuto
            elif isinstance(contenuto, list):
                testo_utente = " ".join(b.get("text", "") for b in contenuto
                                        if isinstance(b, dict) and b.get("type") == "text")
            else:
                continue
            if not testo_utente.strip():
                continue                        # risultato di uno strumento, non un messaggio
            if richiesta not in testo_utente:
                return ""                       # il turno più recente è di un'altra richiesta
            return "\n".join(reversed(blocchi)).strip()
        if tipo == "assistant" and isinstance(contenuto, list):
            for b in reversed(contenuto):
                if isinstance(b, dict) and b.get("type") == "text" and (b.get("text") or "").strip():
                    blocchi.append(b["text"].strip())
    return ""


def salva_riassunto(nome, sid, testo):
    """Scrive il riassunto in riassunti/ prima del /clear. Solleva OSError se non riesce."""
    RIASSUNTI_DIR.mkdir(parents=True, exist_ok=True)
    stampa = time.strftime("%Y%m%d-%H%M%S")
    percorso = RIASSUNTI_DIR / f"{stampa}_{nome}_{sid[:8]}.md"
    tmp = percorso.with_suffix(".md.tmp")
    tmp.write_text(f"# Riassunto «{nome}» · {time.strftime('%Y-%m-%d %H:%M')}\n\n{testo}\n", encoding="utf-8")
    tmp.replace(percorso)
    return percorso


def registra_azione(azione, nome, sid=None, conferma="", esito=""):
    """Una riga per azione sulle sessioni. Non contiene il testo dei comandi inviati."""
    riga = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "azione": azione, "sessione": nome,
            "conversazione": sid or "", "conferma": conferma, "esito": esito}
    try:
        with open(REGISTRO_AZIONI, "a", encoding="utf-8") as f:
            f.write(json.dumps(riga, ensure_ascii=False) + "\n")
    except OSError as e:
        print("registro azioni non scritto:", e, file=sys.stderr)


def chiudi_sessione(nome):
    if nome not in {t["nome"] for t in sessioni_tmux()}:
        raise ValueError("sessione non trovata")
    tmux("kill-session", "-t", nome)
    dimentica_aperta(nome)


TASTI_SPECIALI = {"Enter", "BSpace", "Up", "Down", "Left", "Right", "Tab", "Escape", "Home", "End",
                  "DC", "PageUp", "PageDown"}




def apri_sessione(nome):
    """Apre una finestra del terminale collegata alla sessione tmux."""
    if nome not in {t["nome"] for t in sessioni_tmux()}:
        raise ValueError("sessione non trovata")
    comando = f"tmux -L organizer attach -t {shlex.quote(nome)}; exec bash"
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":0")
    subprocess.Popen(["gnome-terminal", "--geometry=220x60", "--", "bash", "-lc", comando], env=env,
                     start_new_session=True)


def _nome_libero(base):
    """Un nome di sessione valido e non ancora usato, derivato dal nome della cartella."""
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", base).strip("-")[:30] or "sessione"
    nome, n = base, 1
    while tmux("has-session", "-t", nome).returncode == 0:
        n += 1
        nome = f"{base}-{n}"
    return nome


def _dentro_dev(cartella):
    p = Path(cartella).resolve()
    if p != ROOT and ROOT not in p.parents:
        raise ValueError("cartella fuori da ~/dev")
    if not p.is_dir():
        raise ValueError("cartella non trovata")
    return p


def apri_in_cartella(cartella, esterna=False):
    """Nuova sessione Claude nella cartella di un progetto. Di default resta nell'app (niente finestra esterna)."""
    p = _dentro_dev(cartella)
    nome = _nome_libero(p.name)
    nuova_sessione(nome, str(p.relative_to(ROOT)), esterna=esterna)
    return nome


def apri_terminale(cartella=None):
    """Una finestra di terminale normale (bash, senza tmux) nella cartella indicata, o in home."""
    casa = Path.home()
    p = Path(cartella).resolve() if cartella else casa
    if p != casa and casa not in p.parents:
        raise ValueError("cartella fuori dalla home")
    if not p.is_dir():
        raise ValueError("cartella non trovata")
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":0")
    subprocess.Popen(["gnome-terminal", f"--working-directory={p}"], env=env, start_new_session=True)


def apri_scheda(nome):
    schede = leggi_schede()
    if nome not in schede:
        raise ValueError("scheda inesistente")
    presenti = {t["nome"] for t in sessioni_tmux()}
    sess = [s for s in schede[nome] if s in presenti]
    if not sess:
        raise ValueError("Nessuna sessione attiva in questa scheda: "
                         "assegnale delle sessioni con «Scegli sessioni».")
    comando = f"{shlex.quote(str(SCRIPT))} scheda {shlex.quote(nome)} " + \
        " ".join(shlex.quote(s) for s in sess) + "; exec bash"
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":0")
    subprocess.Popen(["gnome-terminal", "--full-screen", "--", "bash", "-lc", comando], env=env,
                     start_new_session=True)
    return len(sess)


class Handler(BaseHTTPRequestHandler):
    token = ""

    def _ok(self, corpo, tipo):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, codice, dati):
        corpo = json.dumps(dati, ensure_ascii=False, default=str).encode()
        self.send_response(codice)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

    def _autorizzato(self, q):
        return q.get("t", [""])[0] == self.token

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if not self._autorizzato(q):
            self.send_error(403, "Token mancante o errato")
            return
        if url.path == "/":
            self._ok((BASE / "index.html").read_bytes(), "text/html; charset=utf-8")
            return
        con = connetti()
        try:
            if url.path == "/api/stato":
                self._json(200, stato_completo(con))
            elif url.path == "/api/statistiche":
                self._json(200, statistiche(con))
            elif url.path == "/api/schede":
                self._json(200, leggi_schede())
            elif url.path == "/api/progetti":
                self._json(200, {"progetti": progetti(con)})
            elif url.path == "/api/cartelle":
                self._json(200, elenco_cartelle(q.get("p", [""])[0]))
            else:
                self.send_error(404)
        except ValueError as e:
            self._json(400, {"errore": str(e)})
        finally:
            con.close()

    def do_POST(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if not self._autorizzato(q):
            self.send_error(403)
            return
        dati = self._corpo()
        try:
            if url.path == "/api/nuova":
                nuova_sessione(dati.get("nome", ""), dati.get("cartella", ""))
                self._json(200, {"ok": True})
            elif url.path == "/api/chiudi":
                chiudi_sessione(dati.get("nome", ""))
                self._json(200, {"ok": True})
            elif url.path == "/api/schede":
                salva_schede(dati)
                self._json(200, {"ok": True})
            elif url.path == "/api/ripristina":
                ripristina(dati.get("nome", ""))
                self._json(200, {"ok": True})
            elif url.path == "/api/ripristina-tutte":
                ok, errori = ripristina_tutte()
                self._json(200, {"ok": True, "ripristinati": ok, "errori": errori})
            elif url.path == "/api/titolo":
                salva_titolo(dati.get("nome", ""), dati.get("titolo", ""))
                self._json(200, {"ok": True})
            elif url.path == "/api/apri-sessione":
                apri_sessione(dati.get("nome", ""))
                self._json(200, {"ok": True})
            elif url.path == "/api/apri-progetto":
                self._json(200, apri_progetto(dati.get("nome", "")))
            elif url.path == "/api/apri-scheda":
                n = apri_scheda(dati.get("nome", ""))
                self._json(200, {"ok": True, "sessioni": n})
            else:
                self.send_error(404)
        except ValueError as e:
            self._json(400, {"errore": str(e)})
        except (OSError, subprocess.SubprocessError) as e:
            self._json(500, {"errore": str(e)})

    def log_message(self, *args):
        pass


def server():
    connetti().close()  # crea il database se manca
    if TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text().strip()
    else:
        token = secrets.token_urlsafe(24)
        TOKEN_FILE.write_text(token)
        TOKEN_FILE.chmod(0o600)
    Handler.token = token
    srv = ThreadingHTTPServer(("0.0.0.0", PORTA), Handler)
    print(f"Lavagna su porta {PORTA} (token in {TOKEN_FILE})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    comando = sys.argv[1] if len(sys.argv) > 1 else ""
    if comando == "hook":
        sys.exit(hook(sys.argv[2] if len(sys.argv) > 2 else "?"))
    elif comando == "server":
        server()
    elif comando == "stats":
        stampa_statistiche()
    elif comando == "versione":
        print(f"Organizer {VERSIONE} ({DATA_VERSIONE})")
    else:
        print(__doc__)
        sys.exit(2)
